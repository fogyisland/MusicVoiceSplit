"""服务启动入口：python -m musicsplit_server"""

from __future__ import annotations

import argparse
import sys

from .config import ServerConfig


def main() -> int:
    parser = argparse.ArgumentParser(description="MusicSplit 人声/伴奏分离服务")
    parser.add_argument("--host", default=None, help="监听地址，默认 0.0.0.0")
    parser.add_argument("--port", type=int, default=None, help="监听端口，默认 8710")
    parser.add_argument("--reload", action="store_true", help="开发模式热重载")
    args = parser.parse_args()

    config = ServerConfig.from_env()
    if args.host:
        config.host = args.host
    if args.port:
        config.port = args.port

    try:
        import uvicorn
    except ImportError:
        print("缺少 uvicorn，请先执行: pip install -r requirements.txt", file=sys.stderr)
        return 1

    from .app import create_app

    app = create_app(config)
    uvicorn.run(app, host=config.host, port=config.port, log_level="info", reload=args.reload)
    return 0


if __name__ == "__main__":
    sys.exit(main())