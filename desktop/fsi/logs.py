"""Journalisation rotative."""
from __future__ import annotations

import logging
import sys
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
    if sys.stderr is not None:  # pythonw / exe fenetre : pas de console
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)
    _configured = True
    return root
