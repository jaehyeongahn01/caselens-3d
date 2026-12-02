"""Pre-deploy fixes: s3 cache is what the server reads, no guessable session outside local, idle eviction of sessions."""
import asyncio, json, os, time
import pytest
from fastapi.testclient import TestClient
from caselens_config import load_settings
from caselens_rag import embed
from caselens_server import hub as hubmod
from caselens_server.server import create_app
from test_backend_models import arun

HOST = "http://app.example.test"
SID = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
CMD = {"name": "set_camera_view", "args": {"view": "top"}}


def aws_settings(tmp_path, **extra):
    env = {"CASELENS_ENV": "aws", "CASELENS_STORAGE_BACKEND": "s3", "CASELENS_S3_BUCKET": "b",
           "CASELENS_S3_PREFIX": "p/", "CASELENS_CACHE_DIR": str(tmp_path / "cache")}
    env.update(extra)
    return load_settings(env)


# ---- 1. the s3 cache is used
def test_s3_backend_serves_viewer_assets_and_cases_from_the_cache(tmp_path):
    s = aws_settings(tmp_path)
    (s.viewer_asset_dir).mkdir(parents=True)
    (s.viewer_asset_dir / "cases.js").write_text('window.NP_CASES=["C"];window.NP_CASE_INDEX={"C": {"patient_id": "P"}};')
    (s.viewer_asset_dir / "C.js").write_text("window.X=1;")
    web = tmp_path / "web"; web.mkdir(); (web / "index.html").write_text("<html></html>")
    c = TestClient(create_app(8000, web, settings=s), base_url=HOST)
    assert c.get("/data/C.js").text == "window.X=1;"
    assert c.get("/index.html").status_code == 200
    assert [x["case_id"] for x in c.get("/api/cases").json()] == ["C"]


def test_local_backend_still_serves_data_from_web_dir(tmp_path):
    web = tmp_path / "web"; (web / "data").mkdir(parents=True)
    (web / "data" / "cases.js").write_text('window.NP_CASE_INDEX={"L": {}};')
    c = TestClient(create_app(8000, web, settings=load_settings({})), base_url="http://127.0.0.1:8000")
    assert [x["case_id"] for x in c.get("/api/cases").json()] == ["L"]


def test_embedder_uses_the_cached_snapshot_offline(tmp_path, monkeypatch):
    s = aws_settings(tmp_path)
    snap = s.model_cache_dir / "multilingual-e5-small"
    snap.mkdir(parents=True); (snap / "config.json").write_text("{}")
    for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        monkeypatch.delenv(k, raising=False)
    assert embed.resolve_model(settings=s) == str(snap)
    assert os.environ["HF_HUB_OFFLINE"] == "1" and os.environ["TRANSFORMERS_OFFLINE"] == "1"
    monkeypatch.delenv("HF_HUB_OFFLINE"); monkeypatch.delenv("TRANSFORMERS_OFFLINE")


def test_embedder_fails_clearly_when_the_snapshot_is_missing_and_local_is_unchanged(tmp_path):
    with pytest.raises(FileNotFoundError, match="sync"):
        embed.resolve_model(settings=aws_settings(tmp_path))
    assert embed.resolve_model(settings=load_settings({})) == "intfloat/multilingual-e5-small"


def test_s3_paths_for_rag_docs_metadata_and_models_are_inside_the_cache(tmp_path):
    s = aws_settings(tmp_path)
    cache = s.cache_dir
    for p in (s.rag_index_dir, s.docs_dir, s.data_root, s.viewer_asset_dir, s.model_cache_dir):
        assert cache in p.parents, p


def test_default_sync_covers_what_the_server_reads():
    from caselens_storage.sync import DEFAULT_SUBSETS
    assert {"viewer-assets", "case-metadata", "rag-documents", "rag-index", "models", "segmentation-masks"} <= set(DEFAULT_SUBSETS)


# ---- 2. no guessable session outside local
def test_non_local_rejects_missing_default_and_short_session_ids(tmp_path):
    c = TestClient(create_app(8000, tmp_path, settings=aws_settings(tmp_path)), base_url=HOST)
    assert c.get("/api/viewer/poll").status_code == 400                               # no header: no shared 'default' session
    assert c.get("/api/viewer/poll", headers={"X-CaseLens-Session": "default"}).status_code == 400
    assert c.get("/api/viewer/poll", headers={"X-CaseLens-Session": "abc"}).status_code == 400
    assert c.post("/api/agent/chat", json={"message": "q", "mode": "plain"}).status_code == 400
    assert c.get("/api/viewer/poll", headers={"X-CaseLens-Session": SID}).status_code == 204
    assert "default" not in c.app.state.hubs.hubs


def test_non_local_websocket_hello_needs_a_random_session_id(tmp_path):
    c = TestClient(create_app(8000, tmp_path, settings=aws_settings(tmp_path)), base_url=HOST)
    h = {"origin": HOST, "host": "app.example.test"}
    for sid in (None, "default", "short"):
        with c.websocket_connect("/ws/viewer", headers=h) as ws:
            ws.send_text(json.dumps({"type": "hello", "viewer_id": "v", "session_id": sid, "state": {}}))
            with pytest.raises(Exception):
                ws.receive_text()
    assert c.app.state.hubs.hubs == {}
    with c.websocket_connect("/ws/viewer", headers=h) as ws:
        ws.send_text(json.dumps({"type": "hello", "viewer_id": "v", "session_id": SID, "state": {}}))
        time.sleep(0.2)
        assert SID in c.app.state.hubs.hubs


def test_local_keeps_the_single_session_fallback(tmp_path):
    c = TestClient(create_app(8000, tmp_path, settings=load_settings({})), base_url="http://127.0.0.1:8000")
    assert c.get("/api/viewer/poll").status_code == 204
    assert "default" in c.app.state.hubs.hubs
    assert hubmod.session_ok("default", True) and not hubmod.session_ok("default", False)


# ---- 3. idle eviction instead of refusing new sessions
def test_full_registry_evicts_the_oldest_idle_session():
    async def go():
        reg = hubmod.HubRegistry(max_sessions=3)
        a = reg.get_or_create("a" * 16); await asyncio.sleep(0.01)
        b = reg.get_or_create("b" * 16); await asyncio.sleep(0.01)
        c = reg.get_or_create("c" * 16); await asyncio.sleep(0.01)
        b.poll_seen = time.monotonic() + 100                       # b is connected; a is the oldest idle one
        reg.get_or_create("d" * 16)
        assert set(reg.hubs) == {"b" * 16, "c" * 16, "d" * 16}
    arun(go())


def test_one_client_flooding_sessions_cannot_block_a_new_viewer():
    async def go():
        reg = hubmod.HubRegistry(max_sessions=4)
        for i in range(50):
            reg.get_or_create(f"{i:016d}")
        assert len(reg.hubs) == 4
        assert reg.get_or_create("n" * 16).session_id == "n" * 16
        assert len(reg.hubs) == 4 and "n" * 16 in reg.hubs
    arun(go())


def test_eviction_of_a_connected_session_closes_its_socket_and_fails_commands():
    class WS:
        closed = None
        async def close(self, code=1000): self.closed = code
        async def send_json(self, m): pass
    async def go():
        reg = hubmod.HubRegistry(max_sessions=1)
        h = reg.get_or_create("x" * 16); ws = WS(); await h.attach(ws, "v", {})
        task = asyncio.ensure_future(h.send_command("set_camera_view", {"view": "top"}, timeout=2))
        await asyncio.sleep(0.05)
        reg.get_or_create("y" * 16)
        with pytest.raises(hubmod.ViewerGone):
            await task
        await asyncio.sleep(0.05)
        assert ws.closed == 1013 and "x" * 16 not in reg.hubs
    arun(go())
# ---- landing route
def _root_client(tmp_path, landing=True):
    web = tmp_path / "web"; web.mkdir()
    (web / "index.html").write_text("<html>WORKSPACE</html>")
    if landing: (web / "landing.html").write_text("<html>LANDING</html>")
    return TestClient(create_app(8000, web, settings=load_settings({})), base_url="http://127.0.0.1:8000")
def test_root_serves_landing_without_query_and_workspace_with_case_or_adv(tmp_path):
    c = _root_client(tmp_path)
    assert "LANDING" in c.get("/").text
    assert "LANDING" in c.get("/?utm=x").text
    assert "WORKSPACE" in c.get("/?case=ReMIND-013_pre").text
    assert "WORKSPACE" in c.get("/?adv=1").text
    assert "WORKSPACE" in c.get("/index.html").text and "LANDING" in c.get("/landing.html").text
    assert c.get("/").headers["X-CaseLens-Backend"] == "1"
def test_root_falls_back_to_index_without_landing(tmp_path):
    c = _root_client(tmp_path, landing=False)
    assert "WORKSPACE" in c.get("/").text
