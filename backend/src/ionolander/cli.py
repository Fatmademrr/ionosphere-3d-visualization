"""Command line entry point (``ionolander`` / ``python -m ionolander``).

Sub-commands register themselves with :func:`register_command`; D2 adds ``ingest``.
"""

from __future__ import annotations

import argparse
import importlib
import logging
from collections.abc import Callable, Sequence

Command = Callable[[argparse.Namespace], int]

_COMMANDS: dict[str, tuple[Callable[[argparse.ArgumentParser], None], Command]] = {}
_COMMAND_MODULES = ("ionolander.ingest.cli", "ionolander.processing.cli", "ionolander.api.cli")


def register_command(
    name: str, configure: Callable[[argparse.ArgumentParser], None], run: Command
) -> None:
    _COMMANDS[name] = (configure, run)


def _load_command_modules() -> None:
    for module in _COMMAND_MODULES:
        try:
            importlib.import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name != module:
                raise


def main(argv: Sequence[str] | None = None) -> int:
    _load_command_modules()
    parser = argparse.ArgumentParser(prog="ionolander", description="IONOLANDER tools")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, (configure, _run) in sorted(_COMMANDS.items()):
        configure(sub.add_parser(name))
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )
    return _COMMANDS[args.command][1](args)
