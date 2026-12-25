"""``ionolander serve``: run the API (and the built client) with uvicorn."""

from __future__ import annotations

import argparse
import logging

from ionolander.cli import register_command

log = logging.getLogger("ionolander.api")


def _configure_serve(parser: argparse.ArgumentParser) -> None:
    parser.description = (
        "Serve the REST API under /api and, if built, the client (frontend/dist) at /."
    )
    parser.add_argument("--host", default="127.0.0.1", help="default 127.0.0.1 (this machine only)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--reload", action="store_true", help="restart on code changes (development)"
    )


def run_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from ionolander.api.app import frontend_dist
    from ionolander.processing.store import Catalogue

    if not Catalogue().entries():
        log.warning(
            "no processed datasets yet: run `ionolander demo --all` (or use the button in the client)"
        )
    client = frontend_dist()
    log.info("API docs: http://%s:%d/api/docs", args.host, args.port)
    log.info(
        "client: %s",
        f"http://{args.host}:{args.port}/" if client else "not built (cd frontend && npm run dev)",
    )
    uvicorn.run(
        "ionolander.api.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="info",
    )
    return 0


register_command("serve", _configure_serve, run_serve)
