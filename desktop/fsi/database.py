"""Stockage SQLite persistant (signaux, analyses, evenements, erreurs, backtests) + sauvegardes."""
from __future__ import annotations

import json
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

from .models import FINAL_STATUSES, OPEN_STATUSES, Signal

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
  id TEXT PRIMARY KEY, symbol TEXT NOT NULL, direction TEXT NOT NULL, entry_type TEXT,
  entry REAL, sl REAL, tp REAL, tps TEXT, rr REAL, score REAL, timeframes TEXT, strategies TEXT,
  rationale TEXT, invalidation TEXT, status TEXT NOT NULL, created_at TEXT, created_bar TEXT,
  expires_at TEXT, triggered_at TEXT, closed_at TEXT, fill_price REAL, exit_price REAL,
  result_points REAL, result_r REAL, outcome_note TEXT, before_shot TEXT, after_shot TEXT,
  documented INTEGER DEFAULT 0, execution TEXT, spread_points REAL, point REAL, digits INTEGER,
  chart_tf TEXT, analysis TEXT
);
CREATE INDEX IF NOT EXISTS idx_signals_status ON signals(status);
CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, signal_id TEXT, ts TEXT, text TEXT);
CREATE INDEX IF NOT EXISTS idx_events_signal ON events(signal_id);
CREATE TABLE IF NOT EXISTS analyses (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, symbol TEXT, direction TEXT, score REAL,
  published INTEGER, reason TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS errors (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, source TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS backtests (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, name TEXT, params TEXT, result TEXT);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


class Database:
    def __init__(self, path: Path, backup_dir: Optional[Path] = None):
        self.path = Path(path)
        self.backup_dir = Path(backup_dir) if backup_dir else self.path.parent / "Backups"
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # --- signaux -------------------------------------------------------
    def save_signal(self, s: Signal) -> None:
        row = s.to_row()
        cols = ",".join(row)
        marks = ",".join(":" + k for k in row)
        with self._lock:
            self._conn.execute(f"INSERT OR REPLACE INTO signals ({cols}) VALUES ({marks})", row)
            self._conn.commit()

    def get_signal(self, sid: str) -> Optional[Signal]:
        with self._lock:
            r = self._conn.execute("SELECT * FROM signals WHERE id=?", (sid,)).fetchone()
        return Signal.from_row(r) if r else None

    def open_signals(self) -> list[Signal]:
        q = ",".join("?" * len(OPEN_STATUSES))
        with self._lock:
            rows = self._conn.execute(f"SELECT * FROM signals WHERE status IN ({q}) ORDER BY created_at DESC", tuple(OPEN_STATUSES)).fetchall()
        return [Signal.from_row(r) for r in rows]

    def history(self, limit: int = 500) -> list[Signal]:
        q = ",".join("?" * len(FINAL_STATUSES))
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM signals WHERE status IN ({q}) ORDER BY closed_at DESC, created_at DESC LIMIT ?",
                (*FINAL_STATUSES, limit),
            ).fetchall()
        return [Signal.from_row(r) for r in rows]

    def recent_signals(self, symbol: str, since_iso: str) -> list[Signal]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM signals WHERE symbol=? AND created_at>=?", (symbol, since_iso)).fetchall()
        return [Signal.from_row(r) for r in rows]

    # --- evenements / analyses / erreurs ---------------------------------
    def add_event(self, signal_id: str, text: str) -> None:
        with self._lock:
            self._conn.execute("INSERT INTO events (signal_id, ts, text) VALUES (?,?,?)", (signal_id, now_iso(), text))
            self._conn.commit()

    def events(self, signal_id: str) -> list[tuple[str, str]]:
        with self._lock:
            rows = self._conn.execute("SELECT ts, text FROM events WHERE signal_id=? ORDER BY id", (signal_id,)).fetchall()
        return [(r["ts"], r["text"]) for r in rows]

    def log_analysis(self, symbol: str, direction: str, score: float, published: bool, reason: str, detail: dict | None = None) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO analyses (ts, symbol, direction, score, published, reason, detail) VALUES (?,?,?,?,?,?,?)",
                (now_iso(), symbol, direction, score, int(published), reason, json.dumps(detail or {}, ensure_ascii=False, default=str)),
            )
            self._conn.commit()

    def log_error(self, source: str, message: str) -> None:
        with self._lock:
            self._conn.execute("INSERT INTO errors (ts, source, message) VALUES (?,?,?)", (now_iso(), source, message[:2000]))
            self._conn.commit()

    def save_backtest(self, name: str, params: dict, result: dict) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO backtests (ts, name, params, result) VALUES (?,?,?,?)",
                (now_iso(), name, json.dumps(params, default=str), json.dumps(result, default=str)),
            )
            self._conn.commit()

    def backtests(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM backtests ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    def count(self, table: str) -> int:
        assert table in {"signals", "events", "analyses", "errors", "backtests"}
        with self._lock:
            return self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    # --- sauvegardes -----------------------------------------------------
    def backup(self, keep: int = 20) -> Path:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        dest = self.backup_dir / f"fsi_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
        with self._lock:
            target = sqlite3.connect(str(dest))
            try:
                self._conn.backup(target)
            finally:
                target.close()
        files = sorted(self.backup_dir.glob("fsi_*.db"))
        for old in files[:-keep] if keep > 0 else []:
            try:
                old.unlink()
            except OSError:
                pass
        return dest

    def last_backup_age_hours(self) -> Optional[float]:
        files = sorted(self.backup_dir.glob("fsi_*.db")) if self.backup_dir.exists() else []
        if not files:
            return None
        return (datetime.now().timestamp() - files[-1].stat().st_mtime) / 3600.0


def export_snapshot(signal: Signal, active_dir: Path, completed_dir: Path) -> None:
    """Ecrit l'instantane JSON du signal dans Signals/Active ou Signals/Completed."""
    name = f"{signal.id}.json"
    target_dir, other_dir = (active_dir, completed_dir) if signal.is_open else (completed_dir, active_dir)
    try:
        (target_dir / name).write_text(json.dumps(signal.to_row(), indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        stale = other_dir / name
        if stale.exists():
            stale.unlink()
    except OSError:
        pass
