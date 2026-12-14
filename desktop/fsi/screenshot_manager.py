"""Captures avant / apres trade (reelles, produites par MetaTrader 5)."""
from __future__ import annotations

import logging
from typing import Optional

from .database import Database, export_snapshot
from .models import Signal

log = logging.getLogger("fsi.shots")


class ScreenshotManager:
    def __init__(self, bridge, db: Database, settings, paths):
        self.bridge, self.db, self.s, self.paths = bridge, db, settings, paths

    def capture(self, sig: Signal, phase: str) -> bool:
        """Retourne True si la capture MT5 reelle a ete obtenue. Sinon le signal est marque incomplet."""
        if not self.s.screenshots_enabled:
            return False
        dest = (self.paths.before if phase == "before" else self.paths.after) / f"{sig.id}.png"
        ok, msg = self.bridge.draw_and_capture(sig, phase, dest)
        if ok:
            if phase == "before":
                sig.before_shot = str(dest)
            else:
                sig.after_shot = str(dest)
            sig.documented = bool(sig.before_shot)
            self.db.add_event(sig.id, f"Capture {phase} enregistrée")
        else:
            sig.documented = bool(sig.before_shot) if phase == "after" else False
            self.db.add_event(sig.id, f"Capture {phase} ÉCHOUÉE : {msg}")
            self.db.log_error("screenshot", f"{sig.id} {phase}: {msg}")
            log.warning("capture %s %s : %s", sig.id, phase, msg)
        self.db.save_signal(sig)
        export_snapshot(sig, self.paths.active, self.paths.completed)
        return ok
