"""Journalisation rotative."""
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

_configured = False


def setup_logging(log_dir, level=logging.INFO) -> logging.Logger:
    global _configured
    root = logging.getLogger("fsi")
    if _configured:
        return root
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    fh = RotatingFileHandler(str(log_dir / "fsi.log"), maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(sh)
    _configured = True
    return root
