"""CaseLens settings. One frozen dataclass built by load_settings(); no side effects at import time.

Precedence: real environment variables > .env file > profile defaults (CASELENS_ENV) > built-in defaults.
With nothing set, the values equal the paths and limits the code used before this module existed.
"""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Tuple

from .envfile import read_env_file

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENVS = ("local", "aws", "hospital")
BACKENDS = ("local", "s3")
DEFAULT_MODEL_ID = "global.anthropic.claude-opus-5-5"
DEFAULT_REGION = "ap-northeast-2"
DEFAULT_EMBEDDING_MODEL = "intfloat/multilingual-e5-small"
# EC2 deployment: the public IP changes when the instance is stopped and started (no Elastic IP):
# update CASELENS_PUBLIC_HOSTS in /etc/caselens/caselens.env and restart the service.
AWS_PUBLIC_HOSTS = ("app.example.test", "ec2-host.example.test")
AWS_CACHE_DIR = "/var/cache/caselens"


class SettingsError(ValueError):
    """Invalid configuration. Raised at start-up so a bad value never falls back silently."""


@dataclass(frozen=True)
class Settings:
    env: str
    storage_backend: str
    s3_bucket: Optional[str]
    s3_prefix: Optional[str]
    s3_region: str
    data_root: Path
    web_dir: Path
    viewer_asset_dir: Path
    cache_dir: Path
    docs_dir: Path
    rag_index_dir: Path
    model_cache_dir: Path
    embedding_model: str
    model_id: str
    aws_region: str
    host: str
    port: int
    public_base_url: str
    public_hosts: Tuple[str, ...]
    allowed_hosts_override: Optional[Tuple[str, ...]]
    allowed_origins_override: Optional[Tuple[str, ...]]
    access_token: Optional[str]
    trust_proxy: bool
    log_level: str
    log_format: str
    feedback_path: Path
    chat_concurrency: int
    daily_chat_limit: int

    def allowed_hosts(self, port: Optional[int] = None) -> frozenset:
        """Accepted Host header values. Localhost always; public hosts with and without :80 (and :port)."""
        if self.allowed_hosts_override is not None:
            return frozenset(self.allowed_hosts_override)
        port = self.port if port is None else port
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        for h in self.public_hosts:
            hosts.update({h, f"{h}:80", f"{h}:{port}"})
        return frozenset(hosts)

    def allowed_origins(self, port: Optional[int] = None) -> frozenset:
        """Accepted Origin header values (browsers omit :80 in Origin; both forms are listed)."""
        if self.allowed_origins_override is not None:
            return frozenset(self.allowed_origins_override)
        port = self.port if port is None else port
        origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        for h in self.public_hosts:
            origins.update({f"http://{h}", f"http://{h}:80", f"http://{h}:{port}"})
        return frozenset(origins)

    @property
    def access_control_enabled(self) -> bool:
        """Access-control hook. Disabled (open to everyone) unless CASELENS_ACCESS_TOKEN is set."""
        return bool(self.access_token)

    def is_authorized(self, headers: Mapping[str, str]) -> bool:
        """True when access control is off, or when the request carries the shared token
        (`Authorization: Bearer <token>` or `X-CaseLens-Token`). Replace this when a login page exists."""
        if not self.access_token:
            return True
        import hmac
        auth = headers.get("authorization") or ""
        supplied = auth[7:].strip() if auth.lower().startswith("bearer ") else headers.get("x-caselens-token", "")
        return hmac.compare_digest(supplied.encode(), self.access_token.encode())


def _get(env: Mapping[str, str], key: str) -> Optional[str]:
    v = env.get(key)
    if v is None:
        return None
    v = v.strip()
    return v or None


def _path(value: str, name: str) -> Path:
    p = Path(value).expanduser()
    return Path(os.path.normpath(p if p.is_absolute() else PROJECT_ROOT / p))


def _int(env, key, default, minimum=0) -> int:
    raw = _get(env, key)
    if raw is None:
        return default
    try:
        n = int(raw)
    except ValueError:
        raise SettingsError(f"{key} must be an integer, got {raw!r}")
    if n < minimum:
        raise SettingsError(f"{key} must be >= {minimum}, got {n}")
    return n


def _bool(env, key, default) -> bool:
    raw = _get(env, key)
    if raw is None:
        return default
    low = raw.lower()
    if low in ("1", "true", "yes", "on"):
        return True
    if low in ("0", "false", "no", "off"):
        return False
    raise SettingsError(f"{key} must be true or false, got {raw!r}")


def _csv(raw: Optional[str]) -> Tuple[str, ...]:
    return tuple(x.strip() for x in raw.split(",") if x.strip()) if raw else ()


def load_settings(env: Optional[Mapping[str, str]] = None, env_file=None) -> Settings:
    """Build Settings. `env` is injected in tests; when None, os.environ plus PROJECT_ROOT/.env (if present) is used."""
    if env is None:
        merged = dict(read_env_file(env_file if env_file is not None else PROJECT_ROOT / ".env"))
        merged.update(os.environ)
        env = merged
    elif env_file is not None:
        merged = dict(read_env_file(env_file))
        merged.update(env)
        env = merged

    profile = (_get(env, "CASELENS_ENV") or "local").lower()
    if profile not in ENVS:
        raise SettingsError(f"CASELENS_ENV must be one of {ENVS}, got {profile!r}")
    backend = (_get(env, "CASELENS_STORAGE_BACKEND") or _get(env, "STORAGE_BACKEND") or "local").lower()
    if backend not in BACKENDS:
        raise SettingsError(f"CASELENS_STORAGE_BACKEND must be one of {BACKENDS}, got {backend!r}")

    aws_region = _get(env, "CASELENS_AWS_REGION") or DEFAULT_REGION
    bucket, prefix = _get(env, "CASELENS_S3_BUCKET"), _get(env, "CASELENS_S3_PREFIX")
    if backend == "s3":
        if not bucket:
            raise SettingsError("CASELENS_S3_BUCKET is required when CASELENS_STORAGE_BACKEND=s3")
        if not prefix:
            raise SettingsError("CASELENS_S3_PREFIX is required when CASELENS_STORAGE_BACKEND=s3")
    if prefix is not None and (not prefix.endswith("/") or prefix.startswith("/") or ".." in prefix.split("/")):
        raise SettingsError(f"CASELENS_S3_PREFIX must end with '/', must not start with '/' and must not contain '..': {prefix!r}")

    web_dir = _path(_get(env, "CASELENS_WEB_DIR") or str(PROJECT_ROOT / "neuropath_web"), "CASELENS_WEB_DIR")
    cache_default = AWS_CACHE_DIR if profile == "aws" else str(PROJECT_ROOT / ".cache" / "caselens")
    cache_dir = _path(_get(env, "CASELENS_CACHE_DIR") or cache_default, "CASELENS_CACHE_DIR")

    # local backend: read the repo layout. s3 backend: the sync command mirrors S3 into the cache with the same layout.
    if backend == "s3":
        data_default, docs_default, viewer_default = cache_dir / "data", cache_dir / "caselens_docs", cache_dir / "viewer-assets"
        models_default, feedback_default = cache_dir / "models", cache_dir / "feedback" / "caselens_feedback.jsonl"
    else:
        data_default, docs_default, viewer_default = PROJECT_ROOT / "data", PROJECT_ROOT / "caselens_docs", web_dir / "data"
        models_default, feedback_default = cache_dir / "models", PROJECT_ROOT / "outputs" / "caselens_feedback.jsonl"
    data_root = _path(_get(env, "CASELENS_DATA_ROOT") or str(data_default), "CASELENS_DATA_ROOT")
    docs_dir = _path(_get(env, "CASELENS_DOCS_DIR") or str(docs_default), "CASELENS_DOCS_DIR")
    viewer_dir = _path(_get(env, "CASELENS_VIEWER_ASSET_DIR") or str(viewer_default), "CASELENS_VIEWER_ASSET_DIR")
    rag_index = _path(_get(env, "CASELENS_RAG_INDEX_DIR") or str(docs_dir / "index"), "CASELENS_RAG_INDEX_DIR")
    model_cache = _path(_get(env, "CASELENS_MODEL_CACHE_DIR") or str(models_default), "CASELENS_MODEL_CACHE_DIR")
    feedback = _path(_get(env, "CASELENS_FEEDBACK_PATH") or str(feedback_default), "CASELENS_FEEDBACK_PATH")

    port = _int(env, "CASELENS_PORT", 8000, 1)
    if port > 65535:
        raise SettingsError(f"CASELENS_PORT out of range: {port}")
    public_hosts = _csv(_get(env, "CASELENS_PUBLIC_HOSTS")) if _get(env, "CASELENS_PUBLIC_HOSTS") is not None \
        else (AWS_PUBLIC_HOSTS if profile == "aws" else ())
    hosts_override, origins_override = _csv(_get(env, "CASELENS_ALLOWED_HOSTS")), _csv(_get(env, "CASELENS_ALLOWED_ORIGINS"))
    log_format = (_get(env, "CASELENS_LOG_FORMAT") or "text").lower()
    if log_format not in ("text", "json"):
        raise SettingsError(f"CASELENS_LOG_FORMAT must be text or json, got {log_format!r}")

    return Settings(
        env=profile, storage_backend=backend, s3_bucket=bucket, s3_prefix=prefix,
        s3_region=_get(env, "CASELENS_S3_REGION") or aws_region,
        data_root=data_root, web_dir=web_dir, viewer_asset_dir=viewer_dir, cache_dir=cache_dir, docs_dir=docs_dir,
        rag_index_dir=rag_index, model_cache_dir=model_cache,
        embedding_model=_get(env, "CASELENS_EMBEDDING_MODEL") or DEFAULT_EMBEDDING_MODEL,
        model_id=_get(env, "CASELENS_MODEL_ID") or DEFAULT_MODEL_ID, aws_region=aws_region,
        host=_get(env, "CASELENS_HOST") or "127.0.0.1", port=port,
        public_base_url=_get(env, "CASELENS_PUBLIC_BASE_URL") or f"http://127.0.0.1:{port}",
        public_hosts=public_hosts,
        allowed_hosts_override=hosts_override or None, allowed_origins_override=origins_override or None,
        access_token=_get(env, "CASELENS_ACCESS_TOKEN"),
        trust_proxy=_bool(env, "CASELENS_TRUST_PROXY", False),
        log_level=(_get(env, "CASELENS_LOG_LEVEL") or "warning").lower(), log_format=log_format,
        feedback_path=feedback,
        chat_concurrency=_int(env, "CASELENS_CHAT_CONCURRENCY", 2, 1),
        daily_chat_limit=_int(env, "CASELENS_DAILY_CHAT_LIMIT", 500, 1),
    )


_cached: Optional[Settings] = None


def get_settings() -> Settings:
    """Process-wide settings (loaded once from os.environ and .env)."""
    global _cached
    if _cached is None:
        _cached = load_settings()
    return _cached
