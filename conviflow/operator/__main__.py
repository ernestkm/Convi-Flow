# Developed By Ernest Manamela
"""Run the Convi-Flow operator API: python -m conviflow.operator"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from .agents import AgentStore
from .api import OperatorApp, serve
from .calls import CallStore
from .providers import ProviderStore


def main() -> None:
    parser = argparse.ArgumentParser(prog="conviflow.operator")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8088)
    parser.add_argument("--data-dir", default="/var/lib/convi-flow")
    args = parser.parse_args()

    if args.host not in {"127.0.0.1", "localhost", "::1"} and not (
        os.environ.get("CONVIFLOW_ADMIN_USER") and os.environ.get("CONVIFLOW_ADMIN_PASSWORD")
    ):
        parser.error(
            "refusing to bind a non-loopback host without "
            "CONVIFLOW_ADMIN_USER and CONVIFLOW_ADMIN_PASSWORD"
        )

    data = Path(args.data_dir)
    app = OperatorApp(
        agents=AgentStore(data / "agents.db"),
        providers=ProviderStore(data / "providers.db"),
        calls=CallStore(data / "calls.db"),
    )
    server = serve(app, args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app.close()


if __name__ == "__main__":
    main()
