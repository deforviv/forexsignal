"""Surveillance de toutes les paires Forex : un cycle complet toutes les 5 minutes."""
from __future__ import annotations

import logging
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from .database import Database
from .market_data import check_quality, closed_only
from .models import SymbolSpec, Signal
from .signal_engine import SignalAnalyzer, WINDOW

log = logging.getLogger("fsi.scanner")

FETCH = {"M1": 120, "M5": 700, "M15": 700, "M30": 500, "H1": 500, "H4": 400, "D1": 300}


def currencies_of(pair: str) -> tuple[str, str]:
    return pair[:3], pair[3:6]


class MarketScanner:
    def __init__(self, provider, db: Database, settings, monitor):
        self.provider, self.db, self.s, self.monitor = provider, db, settings, monitor
        self.analyzer = SignalAnalyzer(settings)
        self._logged: dict = {}  # evite d'ecrire la meme ligne d'analyse a chaque passage continu

    def fetch_frames(self, spec: SymbolSpec, server_now: datetime) -> tuple[Optional[dict], str]:
        frames = {}
        for tf, n in FETCH.items():
            df = closed_only(self.provider.rates(spec.name, tf, n))
            ok, why = check_quality(df, tf, server_now)
            if not ok:
                return None, f"{tf}: {why}"
            frames[tf] = df
        return frames, "ok"

    def run_cycle(self) -> dict:
        stats = {"symbols": 0, "analysed": 0, "skipped": 0, "published": 0, "best": None, "new": [], "note": ""}
        if not self.provider.ensure_connected():
            stats["note"] = "MT5 non connecté"
            return stats
        specs = self.provider.symbols(self.s.include_exotics, self.s.excluded_symbols)
        stats["symbols"] = len(specs)
        if not specs:
            stats["note"] = "Aucun symbole Forex détecté sur ce compte"
            return stats
        if not self.provider.market_open():
            stats["note"] = "Marché fermé ou cotations non rafraîchies"
            return stats
        server_now = self.provider.server_now()
        if not specs or server_now is None:
            stats["note"] = "Aucun symbole Forex détecté"
            return stats
        jobs = []
        for spec in specs:
            self.provider.ensure_visible(spec.name)
            tick = self.provider.tick(spec.name)
            frames, why = self.fetch_frames(spec, server_now)
            if tick is None or frames is None:
                stats["skipped"] += 1
                reason = f"données: {why if frames is None else 'tick indisponible'}"
                if self._logged.get(spec.name) != ("data", reason):
                    self._logged[spec.name] = ("data", reason)
                    self.db.log_analysis(spec.name, "-", 0, False, reason)
                continue
            jobs.append((spec, frames, tick))
        # Calculs CPU hors du verrou MT5 : l'acces broker est deja termine
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda j: (j[0], self._analyse(j)), jobs))
        found: list[Signal] = []
        why_not: Counter = Counter()
        for spec, res in results:
            stats["analysed"] += 1
            for r in res.reasons:
                why_not[re.sub(r"\d+(\.\d+)?", "N", re.sub(r"\([^)]*\)", "", re.sub(r"^(BUY|SELL): ", "", r))).strip()] += 1
            key = (res.best_direction, round(res.best_score), bool(res.signal))
            if (res.best_score >= 65 or res.signal) and self._logged.get(spec.name) != key:
                self._logged[spec.name] = key
                self.db.log_analysis(spec.name, res.best_direction, res.best_score, bool(res.signal), "; ".join(res.reasons)[:300],
                                     {"state": res.market_state})
            if stats["best"] is None or res.best_score > stats["best"][1]:
                stats["best"] = (spec.name, res.best_score)
            if res.best_score:
                stats.setdefault("top", []).append((spec.name, res.best_direction, res.best_score))
            if res.signal:
                found.append(res.signal)
        stats["reasons"] = why_not.most_common(4)
        for sig in sorted(found, key=lambda s: -s.score):
            ok, why = self._allowed(sig)
            if not ok:
                self.db.log_analysis(sig.symbol, sig.direction, sig.score, False, f"doublon/limite: {why}")
                continue
            self.monitor.publish(sig)
            stats["new"].append(sig)
            stats["published"] += 1
        return stats

    def _analyse(self, job):
        spec, frames, tick = job
        try:
            created = frames["M1"]["time"].iloc[-1].to_pydatetime()
            return self.analyzer.analyze(spec, frames, tick["bid"], tick["ask"], tick["time"], created)
        except Exception as e:  # noqa: BLE001
            log.exception("analyse %s", spec.name)
            self.db.log_error("analyse", f"{spec.name}: {e}")
            from .signal_engine import Analysis
            return Analysis(reasons=[f"erreur: {e}"])

    def _allowed(self, sig: Signal) -> tuple[bool, str]:
        open_sigs = self.db.open_signals()
        if len(open_sigs) >= self.s.max_active_signals:
            return False, "nombre maximal de signaux actifs atteint"
        if any(o.symbol == sig.symbol for o in open_sigs):
            return False, "signal déjà ouvert sur ce symbole"
        since = (datetime.now(timezone.utc) - timedelta(hours=self.s.cooldown_hours)).strftime("%Y-%m-%dT%H:%M:%S")
        if any(r.direction == sig.direction for r in self.db.recent_signals(sig.symbol, since)):
            return False, "même signal déjà publié récemment (cooldown)"
        pair = sig.analysis.get("pair", sig.symbol[:6])
        exposure: dict[str, int] = {}
        for o in open_sigs:
            for c in currencies_of(o.analysis.get("pair", o.symbol[:6])):
                exposure[c] = exposure.get(c, 0) + 1
        for c in currencies_of(pair):
            if exposure.get(c, 0) >= self.s.max_signals_per_currency:
                return False, f"exposition maximale sur {c}"
        return True, "ok"
