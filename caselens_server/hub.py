"""Per-session viewer connection (WebSocket, or HTTP polling as fallback), id-correlated commands, last-state cache.
A session is one browser tab. HubRegistry maps session id -> Hub so that tabs never see each other's commands or state."""
import asyncio
import re
import time
import uuid
from collections import deque
from typing import Optional
COMMAND_TIMEOUT = 5.0
POLL_ALIVE = 5.0      # a polling viewer counts as connected for this long after its last poll
SESSION_TTL = 60.0    # a session with no connection and no activity for this long is dropped
MAX_SESSIONS = 256
LEGACY_SESSION = "default"   # clients that send no session id (old bridge, curl): usable only with a single viewer
SESSION_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
SECURE_SESSION_RE = re.compile(r"^[A-Za-z0-9_\-]{16,64}$")   # outside local use: random ids only (the bridge sends 32 hex chars)
def session_ok(session_id: Optional[str], allow_legacy: bool) -> bool:
    """Local use accepts any well-formed id and the legacy 'default'. Elsewhere the id must be long (unguessable) and never 'default'."""
    if not isinstance(session_id, str):
        return False
    if allow_legacy:
        return bool(SESSION_RE.match(session_id))
    return session_id != LEGACY_SESSION and bool(SECURE_SESSION_RE.match(session_id))
class NoViewer(Exception):
    pass
class ViewerTimeout(Exception):
    pass
class ViewerGone(Exception):
    pass
class StaleCommand(Exception):
    """The open case of the target panel changed while the command was waiting."""
class NoSuchViewer(Exception):
    """The command targets a panel that is not open (for example `right` in a single layout)."""
    code = "no_such_viewer"
class AmbiguousViewer(Exception):
    """A case id was given as the target but both panels show it: the caller must say left or right."""
    code = "ambiguous_viewer"
SIDES = ("left", "right")
def case_of(state) -> Optional[str]:
    c = (state or {}).get("case")
    return c.get("id") if isinstance(c, dict) and isinstance(c.get("id"), str) else None
def panel_cases(state) -> tuple:
    """(cases, active) of a viewer state. Schema 2 carries a viewers map; an old client (flat schema 1) is one left panel that is active."""
    viewers = state.get("viewers") if isinstance(state, dict) else None
    if isinstance(viewers, dict):
        cases = {s: c for s in SIDES if (c := case_of(viewers.get(s)))}
        act = state.get("active")
        return cases, act if act in cases else ("left" if "left" in cases else next(iter(cases), "left"))
    c = case_of(state)
    return ({"left": c} if c else {}), "left"
def panel_state(state, side: str):
    """The schema-1 state of one panel: out of a schema-2 state, or the state itself when it is already flat."""
    v = state.get("viewers") if isinstance(state, dict) else None
    return (v.get(side) if isinstance(v, dict) else None) or ({} if isinstance(v, dict) else state)
class Hub:
    def __init__(self, session_id: str = LEGACY_SESSION):
        self.session_id = session_id
        self.ws = None
        self.viewer_id: Optional[str] = None
        self.last_state: Optional[dict] = None
        self.case_id: Optional[str] = None            # case of the active panel
        self.cases: dict[str, str] = {}               # panel (left|right) -> case id it shows
        self.active = "left"                          # panel the user used last; an AI command never changes it
        self.seq = 0
        self.pending: dict[str, asyncio.Future] = {}
        self.pending_side: dict[str, str] = {}        # command id -> panel it runs on
        self._queue: deque = deque()          # polling fallback: commands not yet fetched (removed again on timeout)
        self._wake = asyncio.Event()
        self.poll_seen = 0.0
        self.last_active = time.monotonic()
    # --- connection state
    @property
    def ws_connected(self) -> bool:
        return self.ws is not None
    @property
    def poll_connected(self) -> bool:
        return self.ws is None and (time.monotonic() - self.poll_seen) < POLL_ALIVE
    @property
    def connected(self) -> bool:
        return self.ws_connected or self.poll_connected
    @property
    def queued(self) -> int:
        return len(self._queue)
    def touch(self):
        self.last_active = time.monotonic()
    async def attach(self, ws, viewer_id: str, state: dict, case_id: Optional[str] = None):
        """Replaces only this session's previous socket (a reconnect of the same tab)."""
        old, self.ws = self.ws, ws
        self.viewer_id = viewer_id
        self.touch()
        if old is not None and old is not ws:
            self._fail_pending(ViewerGone("replaced by a new viewer connection"))
            try:
                await old.close(code=1000)
            except Exception:
                pass
        self._note_state(state or self.last_state, case_id)
    def detach(self, ws):
        if self.ws is ws:
            self.ws = None
            self.touch()
            self._fail_pending(ViewerGone("viewer disconnected"))
    def evict(self):
        """Dropped from the registry: fail waiting commands and close a live socket so the viewer reconnects."""
        self._fail_pending(ViewerGone("session evicted"))
        ws, self.ws = self.ws, None
        if ws is not None:
            try:
                asyncio.get_running_loop().create_task(ws.close(code=1013))
            except RuntimeError:
                pass
    def _fail_pending(self, exc: Exception):
        for fut in list(self.pending.values()):
            if not fut.done():
                fut.set_exception(exc)
        self.pending.clear()
        self.pending_side.clear()
        self._queue.clear()
    def _fail_side(self, side: str, exc: Exception):
        """Fail only the commands aimed at one panel: a case change in the other panel must not kill them."""
        for cid in [c for c, s in self.pending_side.items() if s == side]:
            fut = self.pending.pop(cid, None)
            self.pending_side.pop(cid, None)
            if fut is not None and not fut.done():
                fut.set_exception(exc)
        self._queue = deque(m for m in self._queue if m.get("viewer") != side)
    def _set_cases(self, cases: dict, active: str):
        old = self.cases
        self.cases, self.active = cases, active
        self.case_id = cases.get(active) or self.case_id
        for side, was in old.items():
            if cases.get(side) != was:          # that panel now shows another case (or was closed)
                self._fail_side(side, StaleCommand("the open case changed"))   # commands issued for the old case must not run on the new one
    def _note_state(self, state: Optional[dict], case_id: Optional[str] = None):
        if state is not None:
            self.last_state = state
        cases, active = panel_cases(state)
        if not cases and case_id is not None:
            cases = {"left": case_id}
        if cases:
            self._set_cases(cases, active)
    def _apply_panel(self, side: str, st: dict):
        """A reply carries one panel's schema-1 state: merge it into the cached schema-2 state."""
        base = self.last_state if isinstance(self.last_state, dict) and isinstance(self.last_state.get("viewers"), dict) else {}
        viewers = {**(base.get("viewers") or {}), side: st}
        new = {k: base[k] for k in ("layout",) if k in base}
        if side == self.active:
            new.update({k: v for k, v in st.items() if k != "schema"})
        elif isinstance(base, dict):
            new.update({k: v for k, v in base.items() if k not in ("viewers", "schema", "layout", "active")})
        new.update(schema=2, active=self.active, viewers=viewers)
        self.last_state = new
        c = case_of(st)
        if c:
            self._set_cases({**self.cases, side: c}, self.active)
    def resolve(self, viewer: str = "active", case_id: Optional[str] = None) -> str:
        """The panel a command runs on. `active` means the panel the user used last, or (with a case id) the one panel showing that case."""
        if viewer == "active":
            if case_id is None:
                return self.active
            hits = [s for s in SIDES if self.cases.get(s) == case_id]
            if not hits:
                raise NoSuchViewer(f"no open panel shows {case_id}")
            if len(hits) > 1:
                raise AmbiguousViewer(f"both panels show {case_id}: say left or right")
            return hits[0]
        if viewer not in self.cases and not (viewer == "left" and not self.cases):
            raise NoSuchViewer(f"there is no {viewer} panel")
        if case_id is not None and self.cases.get(viewer) not in (None, case_id):
            raise StaleCommand("the panel shows another case")
        return viewer
    # --- viewer -> hub
    def on_reply(self, msg: dict) -> bool:
        self.touch()
        fut = self.pending.pop(msg["id"], None)
        self.pending_side.pop(msg["id"], None)
        ok = fut is not None and not fut.done()
        if ok:
            fut.set_result(msg)
        st, side = msg.get("state"), msg.get("viewer")
        if st:
            if side in SIDES and "viewers" not in st:
                self._apply_panel(side, st)
            else:
                self._note_state(st)
        return ok
    def on_state(self, state: dict, case_id: Optional[str] = None):
        self.touch()
        self._note_state(state, case_id)
    # --- polling fallback
    async def poll(self, wait: float = 1.0) -> Optional[dict]:
        self.poll_seen = time.monotonic()
        self.touch()
        self.viewer_id = self.viewer_id or "poll-viewer"
        end = time.monotonic() + wait
        while True:
            now = time.monotonic()
            while self._queue:
                msg = self._queue.popleft()
                age = int((now - msg.pop("_t0")) * 1000)
                if age < msg["ttl_ms"]:
                    return {**msg, "age_ms": age}
            left = end - now
            if left <= 0:
                return None
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=left)
            except asyncio.TimeoutError:
                return None
    # --- hub -> viewer
    async def send_command(self, name: str, args: dict, timeout: float = COMMAND_TIMEOUT, viewer: str = "active", case_id: Optional[str] = None) -> dict:
        if not self.connected:
            raise NoViewer("no viewer is connected")
        side = self.resolve(viewer, case_id)
        cid = uuid.uuid4().hex
        self.seq += 1
        fut = asyncio.get_running_loop().create_future()
        self.pending[cid] = fut
        self.pending_side[cid] = side
        msg = {"type": "command", "id": cid, "name": name, "args": args, "session_id": self.session_id, "viewer": side,
               "case_id": None if name == "load_case" else (self.cases.get(side) or (self.case_id if side == self.active else None)),   # load_case is how the case changes, so it is not case-bound
               "seq": self.seq, "issued_at": time.time(), "ttl_ms": int(timeout * 1000), "age_ms": 0}
        try:
            if self.ws is not None:
                await self.ws.send_json(msg)
            else:
                self._queue.append({**msg, "_t0": time.monotonic()})
                self._wake.set()
            return {**await asyncio.wait_for(fut, timeout=timeout), "viewer": side}
        except asyncio.TimeoutError:
            raise ViewerTimeout("the viewer did not answer in time")
        except (RuntimeError, OSError) as e:      # socket closed while sending
            raise ViewerGone(str(e))
        finally:
            self.pending.pop(cid, None)
            self.pending_side.pop(cid, None)
            self._queue = deque(m for m in self._queue if m["id"] != cid)   # a timed-out command must not be delivered later
class HubRegistry:
    def __init__(self, max_sessions: int = MAX_SESSIONS, ttl: float = SESSION_TTL):
        self.hubs: dict[str, Hub] = {}
        self.max_sessions, self.ttl = max_sessions, ttl
        self._chat_locks: dict[str, asyncio.Lock] = {}
    def sweep(self):
        now = time.monotonic()
        for sid in [s for s, h in self.hubs.items() if not h.connected and now - h.last_active > self.ttl]:
            del self.hubs[sid]
        if len(self._chat_locks) > 1024:
            self._chat_locks = {k: v for k, v in self._chat_locks.items() if v.locked()}
    def get_or_create(self, session_id: str) -> Hub:
        self.sweep()
        hub = self.hubs.get(session_id)
        if hub is None:
            if len(self.hubs) >= self.max_sessions:
                self._evict_oldest()
            hub = self.hubs[session_id] = Hub(session_id)
        hub.touch()
        return hub
    def _evict_oldest(self):
        """Make room for a new session: drop the longest-idle session, disconnected ones first. A new viewer is never refused."""
        victim = min(self.hubs.values(), key=lambda h: (h.connected, h.last_active))
        del self.hubs[victim.session_id]
        victim.evict()
    def connected_hubs(self) -> list:
        self.sweep()
        return [h for h in self.hubs.values() if h.connected]
    def resolve(self, session_id: Optional[str], allow_legacy: bool) -> Optional[Hub]:
        """The hub a REST call talks to. A header must name a connected session. Without a header, only the single
        connected session is used (local use, curl); several sessions or a non-local environment never guess."""
        if session_id:
            hub = self.hubs.get(session_id)
            return hub if hub is not None and hub.connected else None
        live = self.connected_hubs()
        return live[0] if allow_legacy and len(live) == 1 else None
    def chat_lock(self, key: str) -> asyncio.Lock:
        return self._chat_locks.setdefault(key, asyncio.Lock())
