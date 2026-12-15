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
        """Dessine les analyses sur MT5 (toujours) puis prend la capture reelle si elle est activee.
        Retourne True si tout ce qui etait demande a reussi. Sinon le signal est marque incomplet."""
        want = self.s.screenshots_enabled
        dest = (self.paths.before if phase == "before" else self.paths.after) / f"{sig.id}.png"
        ok, msg, drew = self.bridge.draw_and_capture(sig, phase, dest, want)
        if drew:
            sig.analysis["drawn"] = True
        if ok and want:
            if phase == "before":
                sig.before_shot = str(dest)
            else:
                sig.after_shot = str(dest)
            sig.documented = bool(sig.before_shot)
            self.db.add_event(sig.id, f"Tracés MT5 + capture {phase} enregistrés")
        elif ok:
            self.db.add_event(sig.id, f"Tracés {phase} envoyés à MT5 (captures désactivées)")
        else:
            if phase == "before":
                sig.documented = False
            self.db.add_event(sig.id, f"{'Capture' if want else 'Tracés'} {phase} ÉCHOUÉE : {msg}")
            self.db.log_error("screenshot", f"{sig.id} {phase}: {msg}")
            log.warning("tracé/capture %s %s : %s", sig.id, phase, msg)
        self.db.save_signal(sig)
        export_snapshot(sig, self.paths.active, self.paths.completed)
        return ok
