"""Orchestrateur : connexion, cycles 5 min, suivi, captures, sauvegardes. Independant de l'interface (threads + file d'evenements)."""
from __future__ import annotations

import logging
import queue
import threading
import time
from datetime import datetime, timezone
from typing import Optional

from .config import Paths, Settings
from .database import Database, now_iso
from .market_scanner import MarketScanner
from .broker import detect_broker
from .models import Signal
from .mt5_chart_manager import ChartBridge
from .mt5_connector import MT5Connector, mt5_available
from .screenshot_manager import ScreenshotManager
from .trade_monitor import TradeMonitor

log = logging.getLogger("fsi.engine")


class Engine:
    def __init__(self, paths: Paths, settings: Settings, db: Database):
        self.paths, self.s, self.db = paths, settings, db
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.conn = MT5Connector(settings.terminal_path)
        self.bridge = ChartBridge(self.conn, settings)
        self.shots = ScreenshotManager(self.bridge, db, settings, paths)
        self.monitor = TradeMonitor(db, self.conn, settings, paths, on_update=lambda s: self.events.put(("signal", s.id)),
                                    on_closed=self._on_closed)
        self.scanner = MarketScanner(self.conn, db, settings, self.monitor)
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._captures: "queue.Queue[tuple[str, str, int]]" = queue.Queue()
        self.status = {"mt5": False, "message": "Démarrage…", "ea": False, "account": {}, "symbols": 0, "market_open": False,
                       "last_cycle": "", "next_cycle": "", "analysing": False, "best": None}
        self._status_lock = threading.Lock()
        self.force_cycle = threading.Event()

    # --- cycle de vie ------------------------------------------------------
    def start(self) -> None:
        for target, name in ((self._supervisor, "fsi-scan"), (self._monitor_loop, "fsi-monitor"), (self._capture_loop, "fsi-capture"),
                             (self._housekeeping, "fsi-house")):
            th = threading.Thread(target=target, name=name, daemon=True)
            th.start()
            self._threads.append(th)

    def stop(self) -> None:
        self._stop.set()
        for th in self._threads:
            th.join(timeout=5)
        self.conn.shutdown()

    def _set(self, **kw) -> None:
        with self._status_lock:
            self.status.update(kw)
        self.events.put(("status", dict(self.status)))

    def get_status(self) -> dict:
        with self._status_lock:
            return dict(self.status)

    # --- boucles -----------------------------------------------------------
    def _supervisor(self) -> None:
        backoff = 3.0
        next_run = 0.0
        while not self._stop.is_set():
            try:
                if not self.conn.ensure_connected():
                    msg = self.conn.last_error or "MetaTrader 5 introuvable"
                    self._set(mt5=False, message=msg, ea=False)
                    self._stop.wait(backoff)
                    backoff = min(backoff * 1.7, 30.0)
                    continue
                backoff = 3.0
                ea = self.bridge.ea_alive()
                self._set(mt5=True, account=self.conn.account_info(), ea=ea,
                          message="Connecté à MT5" + ("" if ea else " — Expert Advisor FSI_Bridge non détecté (tracés et captures indisponibles)"))
                now = time.time()
                if now >= next_run or self.force_cycle.is_set():
                    self.force_cycle.clear()
                    self._run_cycle()
                    cs = max(60, int(self.s.cycle_seconds))
                    next_run = (int(time.time() // cs) + 1) * cs + 3  # aligne sur la cloture des bougies M5
                    self._set(next_cycle=datetime.fromtimestamp(next_run).strftime("%H:%M:%S"))
            except Exception as e:  # noqa: BLE001
                log.exception("supervisor")
                self.db.log_error("supervisor", str(e))
                self._set(message=f"Erreur interne : {e}")
            self._stop.wait(2.0)

    def _run_cycle(self) -> None:
        self._set(analysing=True)
        stats = {"symbols": 0, "analysed": 0, "skipped": 0, "published": 0, "best": None, "new": [], "note": ""}
        try:
            stats = self.scanner.run_cycle()
        except Exception as exc:  # noqa: BLE001
            log.exception("cycle d'analyse")
            self.db.log_error("cycle", str(exc))
            stats["note"] = f"Cycle interrompu : {exc}"
        finally:
            self._set(analysing=False)
        self._set(last_cycle=datetime.now().strftime("%H:%M:%S"), symbols=stats["symbols"], best=stats["best"],
                  market_open=not stats["note"].startswith("Marché"), message=stats["note"] or self.status["message"])
        self.events.put(("cycle", stats))
        for sig in stats["new"]:
            self.events.put(("signal", sig.id))
            if self.s.screenshots_enabled:
                self._captures.put((sig.id, "before", 0))

    def _monitor_loop(self) -> None:
        while not self._stop.is_set():
            try:
                if self.conn.is_connected() and self.db.open_signals():
                    self.monitor.check_all()
            except Exception as e:  # noqa: BLE001
                log.exception("monitor")
                self.db.log_error("monitor", str(e))
            self._stop.wait(10.0)

    def _on_closed(self, sig: Signal) -> None:
        self.events.put(("signal", sig.id))
        if self.s.screenshots_enabled and sig.status != "ANNULÉ" and sig.before_shot:
            self._captures.put((sig.id, "after", 0))

    def _capture_loop(self) -> None:
        while not self._stop.is_set():
            try:
                sid, phase, attempt = self._captures.get(timeout=1.0)
            except queue.Empty:
                continue
            sig = self.db.get_signal(sid)
            if not sig:
                continue
            ok = self.shots.capture(sig, phase)
            if not ok and attempt < 2 and not self._stop.is_set():
                time.sleep(5)
                self._captures.put((sid, phase, attempt + 1))
            self.events.put(("signal", sid))

    def retry_capture(self, sid: str, phase: str) -> None:
        self._captures.put((sid, phase, 0))

    def _housekeeping(self) -> None:
        while not self._stop.is_set():
            try:
                age = self.db.last_backup_age_hours()
                if age is None or age >= self.s.backup_every_hours:
                    self.db.backup(self.s.backup_keep)
            except Exception as e:  # noqa: BLE001
                self.db.log_error("backup", str(e))
            self._stop.wait(600.0)


def diagnostic(paths: Paths, settings: Settings) -> list[tuple[str, bool, str]]:
    """Controle bout-en-bout utilisable en ligne de commande : --diagnostic."""
    out: list[tuple[str, bool, str]] = []
    out.append(("Bibliothèque MetaTrader5 (Python)", mt5_available(), "ok" if mt5_available() else "absente : installez-la sous Windows"))
    conn = MT5Connector(settings.terminal_path)
    ok = conn.connect()
    out.append(("Connexion au terminal MT5", ok, "ok" if ok else conn.last_error))
    if not ok:
        return out
    acc = conn.account_info()
    out.append(("Compte (lecture seule)", bool(acc), f"{acc.get('server', '?')} / {acc.get('currency', '?')}" if acc else "indisponible"))
    specs = conn.symbols(settings.include_exotics, settings.excluded_symbols)
    b = detect_broker(acc, [sp.name for sp in specs])
    out.append(("Broker détecté", True, f"{b['name']} — serveur {b['server'] or '?'} — {'démo' if b['demo'] else 'réel'} — {b['account_kind']}"
                                        + (f" (suffixe « {b['suffix']} »)" if b["suffix"] else "")))
    out.append(("Paires Forex détectées", len(specs) > 0, f"{len(specs)} : " + ", ".join(s.name for s in specs[:8]) + ("…" if len(specs) > 8 else "")))
    if specs:
        conn.ensure_visible(specs[0].name)
        df = conn.rates(specs[0].name, "M5", 50)
        out.append((f"Bougies {specs[0].name} M5", df is not None and len(df) > 10, f"{0 if df is None else len(df)} bougies"))
        out.append(("Cotations récentes (marché ouvert)", conn.market_open(), "ok" if conn.market_open() else "marché fermé ou flux inactif"))
    bridge = ChartBridge(conn, settings)
    alive = bridge.ea_alive()
    out.append(("Expert Advisor FSI_Bridge actif", alive, "ok" if alive else "non détecté : attachez FSI_Bridge à un graphique"))
    if alive:
        pong = bridge.ping()
        out.append(("Dialogue Python ⇄ EA", pong, "pong" if pong else "pas de réponse"))
    conn.shutdown()
    return out
