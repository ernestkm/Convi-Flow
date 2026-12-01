# Developed By Ernest Manamela
"""Command-line entry point: python -m conviflow."""

from __future__ import annotations

import argparse

from .app import check_config, run_service


def main() -> None:
    parser = argparse.ArgumentParser(prog="conviflow")
    parser.add_argument("--config", default="config/convi-flow.example.yaml")
    parser.add_argument("--check-config", action="store_true", help="print a redacted config summary and exit")
    args = parser.parse_args()
    if args.check_config:
        print(check_config(args.config))
        return
    run_service(args.config)


if __name__ == "__main__":
    main()
