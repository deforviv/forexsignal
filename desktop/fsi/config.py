"""Configuration persistante et arborescence locale."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APP_DIR_NAME = "ForexSignalIntelligence"


def default_home() -> Path:
    override = os.environ.get("FSI_HOME")
    if override:
        return Path(override)
    docs = Path(os.path.expanduser("~")) / "Documents"
    return (docs if docs.exists() else Path(os.path.expanduser("~"))) / APP_DIR_NAME


@dataclass
class Settings:
    terminal_path: str = ""  # vide = detection automatique
    publish_threshold: float = 75.0
    settings_version: int = 2
    min_rr: float = 2.0
    scan_pause_seconds: float = 3.0  # pause entre deux analyses : le moteur tourne en continu, sans attendre 5 minutes
    max_active_signals: int = 5
    max_signals_per_currency: int = 2
    pending_expiry_hours: float = 6.0
    max_hold_hours: float = 120.0
    max_spread_atr_ratio: float = 0.25  # JustMarkets Standard : ~1.2 pip sur EURUSD = 15-20 % d'un ATR M15 ; au-dela = spread anormal
    cooldown_hours: float = 3.0
    excluded_symbols: list = field(default_factory=list)
    include_exotics: bool = False
    screenshots_enabled: bool = True
    screenshot_width: int = 1600
    screenshot_height: int = 900
    chart_timeframe: str = "M15"
    slippage_points: float = 0.0
    backup_every_hours: float = 6.0
    backup_keep: int = 20
    bridge_timeout_seconds: float = 45.0


class Paths:
    def __init__(self, home: Path | None = None):
        self.home = Path(home) if home else default_home()
        self.active = self.home / "Signals" / "Active"
        self.completed = self.home / "Signals" / "Completed"
        self.before = self.home / "Screenshots" / "Before"
        self.after = self.home / "Screenshots" / "After"
        self.database_dir = self.home / "Database"
        self.backups = self.database_dir / "Backups"
        self.logs = self.home / "Logs"
        self.db_file = self.database_dir / "fsi.db"
        self.settings_file = self.home / "settings.json"
        for p in (self.active, self.completed, self.before, self.after, self.backups, self.logs):
            p.mkdir(parents=True, exist_ok=True)


def load_settings(paths: Paths) -> Settings:
    s = Settings()
    try:
        data = json.loads(paths.settings_file.read_text(encoding="utf-8"))
        if int(data.get("settings_version", 1)) < 2:
            data.pop("publish_threshold", None)  # ancien seuil 85 devenu inatteignable : on repart du nouveau defaut
        names = {f.name for f in fields(Settings)}
        for k, v in data.items():
            if k in names:
                setattr(s, k, v)
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        # Fichier corrompu : on le conserve pour analyse et on repart des valeurs par defaut.
        try:
            paths.settings_file.replace(paths.settings_file.with_suffix(".corrupt"))
        except OSError:
            pass
    return s


def save_settings(paths: Paths, s: Settings) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(paths.home), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(asdict(s), fh, indent=2, ensure_ascii=False)
    os.replace(tmp, paths.settings_file)
