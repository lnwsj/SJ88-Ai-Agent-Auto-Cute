"""`main()`: CLI entry point dispatching to the command handlers."""
from __future__ import annotations

import sys

from .config_builder import build_config
from .handlers import _cmd_audition, _cmd_compliance, _cmd_doctor, _cmd_list, _cmd_verify
from .handlers_cache import _cmd_restyle_patch
from .handlers_jobs import (
    _cmd_batch, _cmd_clip_highlights, _cmd_draft, _cmd_render, _cmd_watch,
)
from .parser import _build_parser, _explicit_flags, COMMANDS


def main() -> int:
    """CLI entry point: parse the flags, then dispatch to the command handlers."""

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    argv = sys.argv[1:]
    if argv and argv[0] not in COMMANDS and argv[0].startswith("-"):
        argv = ["render", *argv]
    elif not argv:
        argv = ["render"]

    args = _build_parser().parse_args(argv)
    explicit = _explicit_flags(argv)

    if args.list_voices or args.list_covers or args.list_styles:
        return _cmd_list(args)
    if args.command == "compliance":
        return _cmd_compliance(args)
    if args.command == "doctor":
        return _cmd_doctor(args)
    if args.command == "audition":
        return _cmd_audition(args)
    if args.command == "verify":
        return _cmd_verify(args)
    if args.command in ("restyle", "patch"):
        return _cmd_restyle_patch(args, explicit)

    cfg = build_config(args, explicit)

    if args.command == "clip-highlights":
        return _cmd_clip_highlights(args, cfg)
    if args.command == "watch":
        return _cmd_watch(args, cfg)
    if args.command == "batch":
        return _cmd_batch(args, cfg)
    if args.command == "draft":
        return _cmd_draft(args, cfg)
    return _cmd_render(args, cfg)
