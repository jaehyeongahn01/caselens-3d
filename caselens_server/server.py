"""FastAPI app: WebSocket hub for the viewer, REST endpoints, same-origin static viewer. Binds to 127.0.0.1 only."""
import asyncio
import json
import datetime
import logging
import re
import time
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from caselens_config import Settings, get_settings
from .hub import (LEGACY_SESSION, SESSION_RE, AmbiguousViewer, HubRegistry, NoSuchViewer, NoViewer, StaleCommand, ViewerGone, ViewerTimeout,
                  panel_state, session_ok)
from .limits import DailyCap
from .models import (ChatRequest, Command, CommandResult, FeedbackRequest, HelloMessage, LoadCaseRequest, ReplyMessage, StateMessage, to_wire)
from .verify import verify
from .documents import ID_RE as DOC_ID_RE, Registry, format_stats
from .suggestions import suggest

WEB_DIR = get_settings().web_dir
FEEDBACK_PATH = get_settings().feedback_path
PATIENT_RE = re.compile(r"^ReMIND-\d{3}$")
MAX_WS_MESSAGE = 256 * 1024


def allowed_origins(port: int, settings: Optional[Settings] = None) -> set:
    return set((settings or get_settings()).allowed_origins(port))


def create_app(port: int = 8000, web_dir: Path = WEB_DIR, bedrock_client=None, retriever=None, feedback_path: Path = FEEDBACK_PATH, settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="CaseLens 3D backend", docs_url=None, redoc_url=None, openapi_url=None)
    registry = HubRegistry()
    app.state.hubs, app.state.port = registry, port
    app.state.chat_cap = DailyCap(settings.daily_chat_limit)
    app.state.bedrock, app.state.retriever = bedrock_client, retriever
    app.state.patients = None
    app.state.registry = None
    chat_slots = asyncio.Semaphore(settings.chat_concurrency)      # Bedrock load limit across all sessions
    allow_legacy = settings.env == "local"
    origins = allowed_origins(port, settings)
    hosts = set(settings.allowed_hosts(port))

    def guard(request: Request):
        """Browser requests carry Origin; refuse foreign ones. Host must be the loopback name (DNS rebinding)."""
        if request.headers.get("host") not in hosts:
            raise HTTPException(403, "host not allowed")
        origin = request.headers.get("origin")
        if origin is not None and origin not in origins:
            raise HTTPException(403, "origin not allowed")
        if not settings.is_authorized(request.headers):  # access-control hook; always true unless CASELENS_ACCESS_TOKEN is set
            raise HTTPException(401, "access token required")

    @app.middleware("http")
    async def mark(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-CaseLens-Backend"] = "1"
        resp.headers["Cache-Control"] = "no-cache"  # 코드가 바뀌면 브라우저가 옛 파일을 쓰지 않도록 항상 재확인
        return resp

    api = [Depends(guard)]
    def session_of(request: Request) -> Optional[str]:
        sid = request.headers.get("x-caselens-session")
        if sid is not None and not (SESSION_RE.match(sid) and session_ok(sid, allow_legacy)):
            raise HTTPException(400, "invalid session id")
        return sid
    def hub_of(request: Request, strict: bool = True):
        """This request's viewer session. A header names it; without one only a single local viewer is used."""
        hub = registry.resolve(session_of(request), allow_legacy)
        if hub is None and strict:
            raise HTTPException(409, "no viewer is connected")
        return hub

    @app.get("/api/health", dependencies=api)
    async def health(request: Request):
        sid = session_of(request)
        live = [registry.resolve(sid, False)] if sid else registry.connected_hubs()
        live = [h for h in live if h is not None]
        hub = live[0] if len(live) == 1 else None      # transport is only reported for one definite session
        return {"ok": True, "viewer_connected": bool(live), "transport": None if hub is None else ("ws" if hub.ws_connected else "poll")}

    @app.get("/api/cases", dependencies=api)
    async def cases():
        data_dir = settings.viewer_asset_dir if settings.storage_backend == "s3" else web_dir / "data"
        text = (data_dir / "cases.js").read_text(encoding="utf-8")
        marker = "window.NP_CASE_INDEX="
        raw = text[text.index(marker) + len(marker):].strip().rstrip(";")
        index = json.loads(raw)
        return [{"case_id": k, "patient_id": v.get("patient_id"), "timepoint": v.get("timepoint"), "title": v.get("title")}
                for k, v in index.items()]

    @app.get("/api/patient/{patient_id}", dependencies=api)
    async def patient(patient_id: str):
        """Clinical-table values for the case panel (ReMIND XLSX, the same source as the Level 1 fact sheets)."""
        if not PATIENT_RE.match(patient_id):
            raise HTTPException(404, "unknown patient")
        from caselens_rag import facts
        rows = app.state.patients
        if rows is None:
            rows = app.state.patients = await asyncio.to_thread(facts.read_rows)
        r = rows.get(patient_id)
        if r is None:
            raise HTTPException(404, "unknown patient")
        txt = lambda v: None if v is None or str(v).strip() == "" else str(v).strip()
        vol = r.get("Preoperative Tumor Volume")
        age = r.get("Age")
        return {"patient_id": patient_id, "sex": txt(r.get("Sex")), "age": int(age) if isinstance(age, (int, float)) else None,
                "diagnosis": txt(r.get("Histopathology")), "who_grade": txt(r.get("WHO Grade")),
                "tumor_location": txt(r.get("Tumor Location")),
                "preop_volume_ml": round(float(vol), 1) if isinstance(vol, (int, float)) else None}
    @app.get("/api/suggestions/{case_id}", dependencies=api)
    async def suggestions(case_id: str):
        """Three fixed-rule suggested questions for the open case (clinical-table values, no LLM)."""
        m = re.match(r"^(ReMIND-\d{3})_(pre|intra)$", case_id)
        if not m:
            return {"case_id": case_id, "items": suggest(case_id, None)}
        from caselens_rag import facts
        rows = app.state.patients
        if rows is None:
            rows = app.state.patients = await asyncio.to_thread(facts.read_rows)
        return {"case_id": case_id, "items": suggest(case_id, rows.get(m.group(1)))}
    @app.get("/api/document/{citation_id}", dependencies=api)
    async def document(citation_id: str):
        """A registered document or chunk behind a citation. Unknown ids give 404; ids are never used as paths."""
        if not DOC_ID_RE.match(citation_id):
            raise HTTPException(404, "unknown document")
        if app.state.registry is None:
            app.state.registry = await asyncio.to_thread(Registry)
        stats = None
        if citation_id.startswith("IMG-"):
            from caselens_rag.helpers import get_tumor_statistics
            try:
                stats = format_stats(await asyncio.to_thread(get_tumor_statistics, citation_id[4:]))
            except Exception:
                stats = None
        doc = app.state.registry.get(citation_id, stats)
        if doc is None:
            raise HTTPException(404, "unknown document")
        return doc
    @app.post("/api/feedback", dependencies=api)
    async def feedback(req: FeedbackRequest):
        """Append one thumbs up/down record to a local JSONL file. Nothing leaves this machine."""
        rec = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), **req.model_dump()}
        def write():
            feedback_path.parent.mkdir(parents=True, exist_ok=True)
            with feedback_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        await asyncio.to_thread(write)
        return {"ok": True}
    @app.get("/api/viewer/state", dependencies=api)
    async def viewer_state(request: Request):
        hub = hub_of(request)
        if hub.last_state is None:
            raise HTTPException(409, "no viewer is connected")
        return hub.last_state

    async def run(hub, name: str, args: dict, viewer: str = "active", case_id: Optional[str] = None) -> CommandResult:
        if hub is None:
            raise HTTPException(409, "no viewer is connected")
        try:
            reply = await hub.send_command(name, args, viewer=viewer, case_id=case_id)
        except NoViewer:
            raise HTTPException(409, "no viewer is connected")
        except (NoSuchViewer, AmbiguousViewer) as e:
            return CommandResult(ok=False, error={"code": e.code, "message": str(e)}, state=panel_state(hub.last_state or {}, hub.active) or {}, verified=False, mismatches=[])
        except StaleCommand:
            return CommandResult(ok=False, error={"code": "stale_command", "message": "the open case changed"}, state=hub.last_state or {}, verified=False, mismatches=[])
        except ViewerTimeout:
            raise HTTPException(504, "the viewer did not answer in time")
        except ViewerGone:
            raise HTTPException(409, "the viewer disconnected")
        ok = bool(reply.get("ok"))
        side = reply.get("viewer")
        st = panel_state(reply["state"], side)          # verify() reads the target panel's schema-1 state
        mism = verify(name, args, st) if ok else []
        return CommandResult(viewer=side, ok=ok, error=reply.get("error"), state=st, verified=ok and not mism, mismatches=mism)

    @app.post("/api/viewer/command", dependencies=api, response_model=CommandResult)
    async def viewer_command(cmd: Command, request: Request):
        wire = to_wire(cmd)
        return await run(hub_of(request), wire["name"], wire["args"], wire["viewer"])

    @app.post("/api/viewer/load_case", dependencies=api, response_model=CommandResult)
    async def viewer_load_case(req: LoadCaseRequest, request: Request):
        return await run(hub_of(request), "load_case", {"case_id": req.case_id}, req.viewer)

    class HubViewer:
        """What the agent sees of the viewer: the same validated path as POST /api/viewer/command. Bound to one session."""
        def __init__(self, hub):
            self.hub = hub
        async def command(self, name: str, args: dict, viewer: str = "active", case_id: Optional[str] = None) -> dict:
            try:
                return (await run(self.hub, name, args, viewer, case_id)).model_dump()
            except HTTPException as e:
                return {"ok": False, "error": {"code": "viewer_unavailable", "message": str(e.detail)}, "state": (self.hub.last_state if self.hub else None) or {},
                        "verified": False, "mismatches": []}
        async def state(self, viewer: str = "active", case_id: Optional[str] = None):
            """The schema-1 state of the target panel (None when no viewer is connected). Raises NoSuchViewer / AmbiguousViewer."""
            if self.hub is None or not self.hub.connected:
                return None
            return panel_state(self.hub.last_state, self.hub.resolve(viewer, case_id)) if self.hub.last_state else self.hub.last_state
        def panels(self) -> dict:
            """Which case each panel shows and which panel is active (what the server last heard from the viewer)."""
            h = self.hub
            return {"active": h.active, "panels": {s: h.cases.get(s) for s in ("left", "right")}} if h is not None and h.connected else {}
    @app.post("/api/agent/chat", dependencies=api)
    async def agent_chat(req: ChatRequest, request: Request):
        from caselens_agent import agent as ag, config as agcfg
        from caselens_agent.tools import Ctx
        sid = session_of(request)
        if sid is None and not allow_legacy:
            raise HTTPException(400, "session id required")
        hub = registry.resolve(sid, allow_legacy)      # this tab's viewer only; its case is the fallback case
        by_side = {v.id: v.case_id for v in req.viewers}
        case_id = req.case_id or by_side.get(req.active or "left") or (req.viewers[0].case_id if req.viewers else None) or (hub.case_id if hub is not None else None)
        if hub is not None and hub.connected and hub.cases.get(hub.active):
            case_id = hub.cases[hub.active]      # the live viewer decides what is open; the request is only a fallback
        if req.mode == "agent" and not case_id:
            raise HTTPException(409, "no case is open")
        cap = app.state.chat_cap
        if not cap.try_take():
            raise HTTPException(429, cap.message(), headers={"Retry-After": str(cap.seconds_to_reset())})
        lock = registry.chat_lock(sid or LEGACY_SESSION)     # one question at a time per tab; tabs do not block each other
        try:
            if app.state.bedrock is None:
                app.state.bedrock = await asyncio.to_thread(agcfg.make_client)
            if req.mode == "plain":
                async with lock, chat_slots:
                    return await ag.run_plain(app.state.bedrock, req.message, [h.model_dump() for h in req.history])
            if app.state.retriever is None:
                from caselens_rag.retrieve import Retriever
                app.state.retriever = await asyncio.to_thread(Retriever.from_disk)
            try:
                if hub is not None and hub.connected and hub.cases:
                    panels, active = dict(hub.cases), hub.active
                else:      # no live viewer state yet: fall back to what the page sent with the question
                    panels, active = {v.id: v.case_id for v in req.viewers}, req.active or "left"
                ctx = Ctx(case_id=case_id, retriever=app.state.retriever, viewer=HubViewer(hub), panels=panels, active=active)
            except ValueError:
                raise HTTPException(422, "invalid case id")
            async with lock, chat_slots:
                return await ag.run_agent(app.state.bedrock, ctx, req.message, [h.model_dump() for h in req.history])
        except HTTPException:
            raise
        except Exception as e:
            logging.getLogger("caselens.agent").exception("chat failed")
            raise HTTPException(502, f"agent error: {type(e).__name__}")
    # --- polling fallback (the bridge uses it only when the WebSocket cannot connect)
    def poll_hub(request: Request):
        """The polling client's own session (created on first contact). No header means the legacy single session."""
        sid = session_of(request)
        if sid is None and not allow_legacy:
            raise HTTPException(400, "session id required")
        return registry.get_or_create(sid or LEGACY_SESSION)
    @app.get("/api/viewer/poll", dependencies=api)
    async def viewer_poll(request: Request):
        msg = await poll_hub(request).poll()
        return Response(status_code=204) if msg is None else JSONResponse(msg)

    @app.post("/api/viewer/reply", dependencies=api)
    async def viewer_reply(msg: ReplyMessage, request: Request):
        hub = poll_hub(request)        # a reply is accepted only for a command pending in the sender's own session
        if msg.session_id is not None and msg.session_id != hub.session_id:
            raise HTTPException(409, "session mismatch")
        hub.poll_seen = time.monotonic()
        return {"accepted": hub.on_reply(msg.model_dump())}

    @app.post("/api/viewer/state", dependencies=api)
    async def viewer_push_state(msg: StateMessage, request: Request):
        poll_hub(request).on_state(msg.state, msg.case_id)
        return {"ok": True}

    @app.websocket("/ws/viewer")
    async def ws_viewer(ws: WebSocket):
        # The handshake is a plain GET: a browser page on any site can open it, so the Origin check is the gate.
        if ws.headers.get("origin") not in origins or ws.headers.get("host") not in hosts or not settings.is_authorized(ws.headers):
            await ws.close(code=1008)
            return
        await ws.accept()
        attached = False
        hub = None
        try:
            while True:
                raw = await ws.receive_text()
                if len(raw) > MAX_WS_MESSAGE:
                    await ws.close(code=1009)
                    return
                try:
                    data = json.loads(raw)
                    kind = data.get("type") if isinstance(data, dict) else None
                    if kind == "hello":
                        m = HelloMessage.model_validate(data)
                        if m.session_id is None and not allow_legacy or m.session_id is not None and not session_ok(m.session_id, allow_legacy):
                            await ws.close(code=1008)      # no guessable or shared session outside local use
                            return
                        new = registry.get_or_create(m.session_id or LEGACY_SESSION)
                        if hub is not None and hub is not new:     # a socket belongs to one session
                            await ws.close(code=1008)
                            return
                        hub = new
                        await hub.attach(ws, m.viewer_id, m.state, m.case_id)
                        attached = True
                    elif not attached:
                        await ws.close(code=1008)
                        return
                    elif kind == "reply":
                        hub.on_reply(ReplyMessage.model_validate(data).model_dump())
                    elif kind == "state":
                        sm = StateMessage.model_validate(data)
                        hub.on_state(sm.state, sm.case_id)
                except (ValueError, ValidationError):
                    continue          # a malformed message is dropped, the connection stays
        except WebSocketDisconnect:
            pass
        finally:
            if hub is not None:
                hub.detach(ws)

    if settings.storage_backend == "s3":
        # viewer assets come from the synced cache (never from S3 per request); the viewer code stays in web_dir
        app.mount("/data", StaticFiles(directory=str(settings.viewer_asset_dir), check_dir=False), name="viewer-data")
    @app.get("/", include_in_schema=False)
    async def home(request: Request):
        """A bare `/` shows the landing page; `?case=` / `?adv=` links open the workspace directly."""
        q = request.query_params
        landing = Path(web_dir) / "landing.html"
        if "case" in q or "adv" in q or not landing.is_file():
            index = Path(web_dir) / "index.html"
            if not index.is_file():
                raise HTTPException(404, "not found")
            return FileResponse(index)
        return FileResponse(landing)
    app.mount("/", StaticFiles(directory=str(web_dir), html=True), name="viewer")
    return app
