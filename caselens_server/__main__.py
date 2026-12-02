"""python -m caselens_server [--port 8000]: serves the viewer and the API (127.0.0.1 unless CASELENS_HOST says otherwise)."""
import argparse

import uvicorn

from caselens_config import get_settings

from .server import create_app


def main():
    s = get_settings()
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=s.port)
    ap.add_argument("--host", default=s.host)
    a = ap.parse_args()
    uvicorn.run(create_app(a.port, settings=s), host=a.host, port=a.port, log_level=s.log_level)


if __name__ == "__main__":
    main()
