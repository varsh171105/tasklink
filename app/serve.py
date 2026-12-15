"""Start TaskLink on two ports of this computer, both in one process.

- TASKLINK_PORT (8000): the owner's own browser. Never point a tunnel here.
- TASKLINK_PUBLIC_PORT (8001): the only port a tunnel may forward. Every request arriving here is treated
  as someone with a link, whatever headers the tunnel adds or leaves out.

    uv run python -m app.serve [--reload]
"""

import socket
import sys

import uvicorn
from uvicorn.supervisors import ChangeReload

from app.config import get_settings


def _bind(port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))  # loopback only: the tunnel reaches it from this computer
    sock.set_inheritable(True)
    return sock


def main() -> None:
    settings = get_settings()
    reload = "--reload" in sys.argv[1:]
    config = uvicorn.Config("app.main:app", reload=reload, reload_dirs=["app"] if reload else None)
    server = uvicorn.Server(config)
    sockets = [_bind(settings.port), _bind(settings.public_port)]
    print(f"TaskLink: http://127.0.0.1:{settings.port} (you)  |  port {settings.public_port} (tunnel only)")
    try:
        if config.should_reload:
            ChangeReload(config, target=server.run, sockets=sockets).run()
        else:
            server.run(sockets=sockets)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
