"""Structured stderr logging for SJ88 AutoCute (level via ``AUTOCUTE_LOG_LEVEL``)."""
from __future__ import annotations

import logging
import os
import sys

_CONFIGURED = False


def configure_logging(*, force: bool = False) -> None:
    """Idempotent setup for the ``sj88_autocute`` logger hierarchy."""
    global _CONFIGURED
    if _CONFIGURED and not force:
        return
    level_name = (os.environ.get("AUTOCUTE_LOG_LEVEL") or "INFO").strip().upper() or "INFO"
    level = getattr(logging, level_name, logging.INFO)
    root = logging.getLogger("sj88_autocute")
    root.setLevel(level)
    root.propagate = False
    if not root.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s", datefmt="%H:%M:%S")
        )
        root.addHandler(handler)
    else:
        for handler in root.handlers:
            handler.setLevel(level)
    _CONFIGURED = True


def get_logger(name: str = "sj88_autocute") -> logging.Logger:
    """Return a child logger under ``sj88_autocute.*`` (configures handlers on first use)."""
    configure_logging()
    if name == "sj88_autocute" or name.startswith("sj88_autocute."):
        return logging.getLogger(name)
    return logging.getLogger(f"sj88_autocute.{name}")
