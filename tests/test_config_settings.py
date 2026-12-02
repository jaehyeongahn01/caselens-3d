import pytest

from caselens_config import SettingsError, load_settings
from caselens_config.envfile import parse_env_text
from caselens_config.settings import AWS_PUBLIC_HOSTS, PROJECT_ROOT
from caselens_server.server import create_app
from fastapi.testclient import TestClient

EC2_DNS = "ec2-host.example.test"


def test_defaults_equal_previous_hardcoded_values():
    s = load_settings({})
    assert s.storage_backend == "local" and s.env == "local"
    assert s.docs_dir == PROJECT_ROOT / "caselens_docs"
    assert s.data_root == PROJECT_ROOT / "data"
    assert s.web_dir == PROJECT_ROOT / "neuropath_web"
    assert s.rag_index_dir == PROJECT_ROOT / "caselens_docs" / "index"
    assert s.feedback_path == PROJECT_ROOT / "outputs" / "caselens_feedback.jsonl"
    assert (s.model_id, s.aws_region, s.host, s.port) == ("global.anthropic.claude-opus-5-5", "ap-northeast-2", "127.0.0.1", 8000)
    assert s.daily_chat_limit == 500
    assert s.allowed_hosts(8000) == {"127.0.0.1:8000", "localhost:8000"}
    assert s.allowed_origins(8000) == {"http://127.0.0.1:8000", "http://localhost:8000"}
    assert not s.access_control_enabled and s.is_authorized({})


def test_aws_profile_allows_public_ip_and_dns_with_and_without_port_80():
    s = load_settings({"CASELENS_ENV": "aws"})
    assert s.public_hosts == AWS_PUBLIC_HOSTS
    hosts, origins = s.allowed_hosts(8000), s.allowed_origins(8000)
    for h in ("app.example.test", EC2_DNS):
        assert h in hosts and f"{h}:80" in hosts
        assert f"http://{h}" in origins and f"http://{h}:80" in origins
    assert {"localhost:8000", "127.0.0.1:8000"} <= hosts
    assert str(s.cache_dir) == "/var/cache/caselens"


def test_public_hosts_override_and_explicit_lists():
    s = load_settings({"CASELENS_ENV": "aws", "CASELENS_PUBLIC_HOSTS": "other.example.test"})
    assert "other.example.test:80" in s.allowed_hosts(8000) and "app.example.test" not in s.allowed_hosts(8000)
    s = load_settings({"CASELENS_ALLOWED_HOSTS": "a:1, b:2", "CASELENS_ALLOWED_ORIGINS": "http://a:1"})
    assert s.allowed_hosts(8000) == {"a:1", "b:2"} and s.allowed_origins(8000) == {"http://a:1"}


def test_access_token_hook():
    s = load_settings({"CASELENS_ACCESS_TOKEN": "sekret"})
    assert s.access_control_enabled
    assert not s.is_authorized({})
    assert not s.is_authorized({"authorization": "Bearer nope"})
    assert s.is_authorized({"authorization": "Bearer sekret"})
    assert s.is_authorized({"x-caselens-token": "sekret"})


def test_s3_backend_derives_cache_paths_and_validates():
    s = load_settings({"CASELENS_STORAGE_BACKEND": "s3", "CASELENS_S3_BUCKET": "b", "CASELENS_S3_PREFIX": "p/q/",
                       "CASELENS_CACHE_DIR": "/tmp/cl"})
    assert str(s.docs_dir) == "/tmp/cl/caselens_docs" and str(s.viewer_asset_dir) == "/tmp/cl/viewer-assets"
    assert str(s.rag_index_dir) == "/tmp/cl/caselens_docs/index" and s.s3_region == "ap-northeast-2"


@pytest.mark.parametrize("env", [
    {"CASELENS_STORAGE_BACKEND": "ftp"},
    {"CASELENS_ENV": "prod"},
    {"CASELENS_STORAGE_BACKEND": "s3", "CASELENS_S3_PREFIX": "p/"},
    {"CASELENS_STORAGE_BACKEND": "s3", "CASELENS_S3_BUCKET": "b"},
    {"CASELENS_S3_PREFIX": "no-trailing-slash"},
    {"CASELENS_S3_PREFIX": "/abs/"},
    {"CASELENS_S3_PREFIX": "a/../b/"},
    {"CASELENS_PORT": "abc"},
    {"CASELENS_DAILY_CHAT_LIMIT": "0"},
    {"CASELENS_TRUST_PROXY": "maybe"},
])
def test_invalid_settings_fail_loudly(env):
    with pytest.raises(SettingsError):
        load_settings(env)


def test_env_file_parsing_and_precedence(tmp_path):
    assert parse_env_text("# c\nA=1\nB='x y'\nexport C=\"z\"\nD=v # note\n\nbad") == {"A": "1", "B": "x y", "C": "z", "D": "v"}
    f = tmp_path / ".env"
    f.write_text("CASELENS_PORT=9000\nCASELENS_LOG_LEVEL=info\n")
    s = load_settings({"CASELENS_PORT": "9100"}, env_file=f)
    assert s.port == 9100 and s.log_level == "info"  # real environment wins over the file


def test_relative_paths_resolve_from_project_root():
    assert load_settings({"CASELENS_DATA_ROOT": "./data2"}).data_root == PROJECT_ROOT / "data2"


def _client(settings, host="localhost:8000"):
    return TestClient(create_app(port=8000, settings=settings), base_url=f"http://{host}")


def test_server_guard_uses_allow_list_and_token():
    s = load_settings({"CASELENS_ENV": "aws"})
    assert _client(s, "app.example.test").get("/api/health").status_code == 200
    assert _client(s, f"{EC2_DNS}:80").get("/api/health", headers={"origin": f"http://{EC2_DNS}"}).status_code == 200
    assert _client(s, "evil.example").get("/api/health").status_code == 403
    assert _client(load_settings({}), "app.example.test").get("/api/health").status_code == 403
    t = load_settings({"CASELENS_ACCESS_TOKEN": "tok"})
    assert _client(t).get("/api/health").status_code == 401
    assert _client(t).get("/api/health", headers={"authorization": "Bearer tok"}).status_code == 200
