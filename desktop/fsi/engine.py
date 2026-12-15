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
from .ea_installer import ensure_installed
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
                       "last_cycle": "", "next_cycle": "", "analysing": False, "best": None, "diag": ""}
        self._status_lock = threading.Lock()
        self.force_cycle = threading.Event()
        self._ea_checked = False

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
        """Analyse EN CONTINU : un passage complet, une courte pause, puis le suivant (plus d'attente de 5 minutes).
        Un signal est publie des que les analyses le valident."""
        backoff = 3.0
        while not self._stop.is_set():
            pause = max(1.0, float(self.s.scan_pause_seconds))
            try:
                if not self.conn.ensure_connected():
                    msg = self.conn.last_error or "MetaTrader 5 introuvable"
                    self._set(mt5=False, message=msg, ea=False)
                    self._stop.wait(backoff)
                    backoff = min(backoff * 1.7, 30.0)
                    continue
                backoff = 3.0
                ea = self.bridge.ea_alive()
                self._set(mt5=True, account=self.conn.account_info(), ea=ea, next_cycle="en continu",
                          message="Connecté à MT5 — analyse en continu" + ("" if ea else " — Expert Advisor FSI_Bridge non détecté (tracés et captures indisponibles)"))
                if not self._ea_checked:
                    self._ea_checked = True
                    threading.Thread(target=self._install_ea_bg, name="fsi-ea-install", daemon=True).start()
                stats = self._run_cycle()
                if stats["note"].startswith("Marché"):
                    pause = 20.0  # marche ferme : inutile de solliciter MT5 en boucle
            except Exception as e:  # noqa: BLE001
                log.exception("supervisor")
                self.db.log_error("supervisor", str(e))
                self._set(message=f"Erreur interne : {e}")
                pause = 5.0
            self.force_cycle.wait(pause)
            self.force_cycle.clear()

    def _install_ea_bg(self) -> None:
        """Copie et compile FSI_Bridge dans MT5 en arriere-plan (une fois par session)."""
        try:
            ok, msg = ensure_installed(self.conn)
            log.info("EA : %s", msg.replace("\n", " "))
            if not ok:
                self.db.log_error("ea_install", msg)
            self.events.put(("ea_install", ok, msg))
        except Exception as e:  # noqa: BLE001
            self.db.log_error("ea_install", str(e))

    def _run_cycle(self) -> dict:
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
        reasons = stats.get("reasons") or []
        diag = (f"{stats['analysed']} paires analysées" + (" • rejets : " + " ; ".join(f"{t} ({n})" for t, n in reasons) if reasons else "")) if stats["analysed"] else ""
        self._set(diag=diag, last_cycle=datetime.now().strftime("%H:%M:%S"), symbols=stats["symbols"], best=stats["best"],
                  market_open=not stats["note"].startswith("Marché"), message=stats["note"] or self.status["message"])
        if stats["new"] or stats["note"]:
            self.events.put(("cycle", stats))
        for sig in stats["new"]:
            self.events.put(("signal", sig.id))
            self._captures.put((sig.id, "before", 0))  # tracés MT5 toujours ; capture reelle si activee
        return stats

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
        if sig.status != "ANNULÉ" and sig.analysis.get("drawn"):
            self._captures.put((sig.id, "after", 0))

    def _capture_loop(self) -> None:
        while not self._stop.is_set():
            try:
                sid, phase, attempt = self._captures.get(timeout=1.0)
            except queue.Empty:
                continue
            if sid == "__test__":
                ok, msg = self._draw_test()
                self.events.put(("draw_test", ok, msg))
                continue
            sig = self.db.get_signal(sid)
            if not sig:
                continue
            ok = self.shots.capture(sig, phase)
            if not ok and attempt < 2 and not self._stop.is_set():
                time.sleep(5)
                self._captures.put((sid, phase, attempt + 1))
            self.events.put(("signal", sid))

    def report(self) -> str:
        """Rapport de diagnostic copiable (etat MT5, EA, analyse, derniers incidents)."""
        st = self.get_status()
        info = self.bridge.ea_info() if self.conn.is_connected() else {}
        errs = []
        try:
            with self.db._lock:
                errs = [f"{r['ts']} {r['source']}: {r['message'][:200]}" for r in self.db._conn.execute("SELECT * FROM errors ORDER BY id DESC LIMIT 8")]
        except Exception:  # noqa: BLE001
            pass
        from . import __version__
        lines = [f"Forex Signal Intelligence v{__version__}", f"MT5 connecté : {st['mt5']}  |  compte : {st['account']}",
                 f"Paires Forex : {st['symbols']}  |  marché ouvert : {st['market_open']}  |  dernière analyse : {st['last_cycle'] or '-'}",
                 f"Meilleure confluence : {st['best']}  |  seuil : {self.s.publish_threshold}", f"Diagnostic : {st.get('diag') or '-'}",
                 f"Message : {st['message']}", f"EA : {info}", f"Signaux ouverts : {len(self.db.open_signals())}  |  total : {self.db.count('signals')}",
                 "Dernières erreurs :"] + (errs or ["  aucune"])
        return "\n".join(lines)

    def request_draw_test(self) -> None:
        self._captures.put(("__test__", "test", 0))

    def _draw_test(self) -> tuple[bool, str]:
        """Dessin de verification (clairement etiquete TEST) sur un graphique MT5 : confirme que l'EA, les droits et l'affichage fonctionnent."""
        if not self.conn.is_connected():
            return False, "MT5 n'est pas connecté."
        if not self.bridge.ea_alive():
            return False, ("L'Expert Advisor FSI_Bridge n'est pas actif.\n\n1) Paramètres → « Installer / mettre à jour FSI_Bridge ».\n"
                           "2) MT5 → Navigateur → Expert Advisors → ForexSignalIntelligence → glisser FSI_Bridge sur un graphique.\n"
                           "3) Vérifier le bouton « Algo Trading » (vert) et l'onglet Experts.")
        specs = self.conn.symbols(self.s.include_exotics, self.s.excluded_symbols)
        if not specs:
            return False, "Aucune paire Forex détectée."
        spec = next((x for x in specs if x.pair == "EURUSD"), specs[0])
        df = self.conn.rates(spec.name, "M15", 120)
        if df is None or len(df) < 40:
            return False, f"Pas de bougies M15 pour {spec.name}."
        last = df.iloc[-1]
        price = float(last["close"])
        atr = float((df["high"] - df["low"]).tail(14).mean())
        t_last, t_start = df["time"].iloc[-1], df["time"].iloc[-30]
        t_end = t_last + (t_last - df["time"].iloc[-2]) * 20
        objs = [
            {"kind": "RECT", "key": "zone", "t1": str(t_start), "p1": price + 0.5 * atr, "t2": str(t_end), "p2": price - 0.5 * atr, "color": "58A6FF", "label": "TEST FSI - zone d'entree"},
            {"kind": "HLINE", "key": "sl", "t1": str(t_start), "p1": price - 2 * atr, "t2": str(t_end), "p2": price - 2 * atr, "color": "F85149", "label": "TEST SL"},
            {"kind": "HLINE", "key": "tp1", "t1": str(t_start), "p1": price + 3 * atr, "t2": str(t_end), "p2": price + 3 * atr, "color": "3FB950", "label": "TEST TP"},
            {"kind": "TEXT", "key": "label", "t1": str(t_last), "p1": price + 0.7 * atr, "t2": "", "p2": 0.0, "color": "3FB950", "label": "TEST TRACES FSI (aucun signal)"},
        ]
        ok, msg, _ = self.bridge.draw_objects("FSI-TEST", spec.name, "M15", objs)
        if ok:
            return True, f"Tracés de test envoyés : ouvrez le graphique {spec.name} M15 dans MT5 (objets préfixés FSI_FSI-TEST_)."
        return False, f"Échec : {msg}"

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
