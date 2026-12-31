"""Command-line helpers: `python -m research_bridge send` and `pack <run>`."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from research_bridge._sender import pack_run, send_pending


def main(argv: Sequence[str] | None = None) -> int:
    """Run the research_bridge CLI."""
    parser = argparse.ArgumentParser(prog="python -m research_bridge")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("send", help="Send all waiting run files to the server.")

    pack_parser = sub.add_parser("pack", help="Pack one run folder into a .rbrun file.")
    pack_parser.add_argument("run", help="Run ID or path to the run folder.")
    pack_parser.add_argument("-o", "--output", type=Path, default=None, help="Output file path.")

    args = parser.parse_args(argv)
    if args.command == "send":
        sent = send_pending()
        print(f"Sent {sent} run(s).")  # noqa: T201
        return 0
    if args.command == "pack":
        output = pack_run(args.run, output=args.output)
        print(f"Packed {output}.")  # noqa: T201
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
