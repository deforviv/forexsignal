"""Moteur de backtesting independant : sans look-ahead, avec couts, hors-echantillon et walk-forward.

Principes anti-biais :
- a l'instant t, seules les bougies dont l'heure de CLOTURE <= t sont visibles (aucune donnee future) ;
- le meme `SignalAnalyzer` et la meme `simulate()` que le temps reel sont utilises ;
- aucun parametre n'est optimise automatiquement : le walk-forward ne choisit que le SEUIL de score sur la
  fenetre d'apprentissage (minimum de trades exige) puis l'evalue sur la fenetre suivante, jamais l'inverse.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Callable, Optional

import numpy as np
import pandas as pd

from .models import SymbolSpec, TF_MINUTES
from .risk_engine import result_for
from .signal_engine import MIN_BARS, SignalAnalyzer, WINDOW
from .trade_monitor import new_state, simulate

log = logging.getLogger("fsi.backtest")


@dataclass
class BTParams:
    start: datetime
    end: datetime
    step_minutes: int = 60
    min_score: float = 65.0  # on collecte des 65 : le seuil de publication est applique apres coup
    commission_points: float = 0.0  # cout aller-retour en points
    swap_points_per_day: float = 0.0
    slippage_points: float = 0.0
    use_m1_refine: bool = False


def metrics(trades: list[dict]) -> dict:
    done = [t for t in trades if t.get("r") is not None]
    out = {"trades": len(done), "indeterminate": len([t for t in trades if t.get("r") is None])}
    if not done:
        return {**out, "win_rate": 0.0, "profit_factor": 0.0, "expectancy_r": 0.0, "max_drawdown_r": 0.0, "avg_win_r": 0.0, "avg_loss_r": 0.0, "net_r": 0.0}
    r = np.array([t["r"] for t in done], float)
    wins, losses = r[r > 0], r[r <= 0]
    eq = np.cumsum(r)
    dd = float(np.max(np.maximum.accumulate(np.concatenate([[0.0], eq])) - np.concatenate([[0.0], eq])))
    gl = abs(losses.sum())
    out.update(win_rate=round(len(wins) / len(r) * 100, 1), profit_factor=round(float(wins.sum() / gl), 2) if gl > 0 else float("inf") if wins.sum() > 0 else 0.0,
               expectancy_r=round(float(r.mean()), 3), max_drawdown_r=round(dd, 2),
               avg_win_r=round(float(wins.mean()), 2) if len(wins) else 0.0, avg_loss_r=round(float(losses.mean()), 2) if len(losses) else 0.0,
               net_r=round(float(r.sum()), 2))
    return out


def breakdown(trades: list[dict], key: Callable[[dict], list]) -> dict:
    groups: dict[str, list[dict]] = {}
    for t in trades:
        for k in key(t):
            groups.setdefault(str(k), []).append(t)
    return {k: metrics(v) for k, v in sorted(groups.items())}


def full_report(trades: list[dict]) -> dict:
    return {"overall": metrics(trades), "by_pair": breakdown(trades, lambda t: [t["symbol"]]),
            "by_strategy": breakdown(trades, lambda t: t["strategies"]), "by_timeframe": breakdown(trades, lambda t: [t["chart_tf"]]),
            "by_entry_type": breakdown(trades, lambda t: [t["entry_type"]])}


def out_of_sample(trades: list[dict], threshold: float, split: float = 0.7) -> dict:
    sel = sorted([t for t in trades if t["score"] >= threshold], key=lambda t: t["time"])
    if not sel:
        return {"in_sample": metrics([]), "out_of_sample": metrics([])}
    cut = sel[0]["time"] + (sel[-1]["time"] - sel[0]["time"]) * split
    return {"in_sample": metrics([t for t in sel if t["time"] <= cut]), "out_of_sample": metrics([t for t in sel if t["time"] > cut])}


def walk_forward(trades: list[dict], n_splits: int = 4, thresholds=(75, 80, 85, 90), min_train_trades: int = 10) -> dict:
    """Ancrage croissant : seuil choisi sur [0..i] (expectancy max) puis evalue sur le segment i+1."""
    if not trades:
        return {"folds": [], "oos_overall": metrics([])}
    ts = sorted(t["time"] for t in trades)
    t0, t1 = ts[0], ts[-1]
    edges = [t0 + (t1 - t0) * i / (n_splits + 1) for i in range(n_splits + 2)]
    edges[-1] = t1 + timedelta(seconds=1)
    folds, oos = [], []
    for i in range(1, n_splits + 1):
        train = [t for t in trades if edges[0] <= t["time"] < edges[i]]
        test = [t for t in trades if edges[i] <= t["time"] < edges[i + 1]]
        best, best_exp = None, -1e9
        for th in thresholds:
            m = metrics([t for t in train if t["score"] >= th])
            if m["trades"] >= min_train_trades and m["expectancy_r"] > best_exp:
                best, best_exp = th, m["expectancy_r"]
        if best is None:
            folds.append({"fold": i, "threshold": None, "note": "pas assez de trades d'apprentissage", "test": metrics([])})
            continue
        chosen = [t for t in test if t["score"] >= best]
        oos += chosen
        folds.append({"fold": i, "threshold": best, "train": metrics([t for t in train if t["score"] >= best]), "test": metrics(chosen)})
    return {"folds": folds, "oos_overall": metrics(oos)}


class Backtester:
    def __init__(self, provider, settings):
        self.provider = provider
        self.s = replace(settings)  # copie : le backtest ne modifie jamais les reglages de l'utilisateur
        self.pub_threshold = settings.publish_threshold
        self.analyzer = SignalAnalyzer(self.s)

    def load(self, spec: SymbolSpec, p: BTParams) -> Optional[dict]:
        data = {}
        tfs = ["M5", "M15", "M30", "H1", "H4", "D1"]
        for tf in tfs:
            warm = timedelta(minutes=TF_MINUTES[tf] * WINDOW[tf] * 1.6)
            df = self.provider.rates_range(spec.name, tf, p.start - warm, p.end + timedelta(days=1))
            if df is None or len(df) < MIN_BARS[tf]:
                log.warning("%s %s : historique insuffisant", spec.name, tf)
                return None
            df = df.reset_index(drop=True)
            df["close_time"] = df["time"] + pd.to_timedelta(TF_MINUTES[tf], unit="m")
            data[tf] = df
        if p.use_m1_refine:
            data["M1"] = self.provider.rates_range(spec.name, "M1", p.start, p.end + timedelta(days=1))
        return data

    def run_symbol(self, spec: SymbolSpec, p: BTParams, progress: Optional[Callable[[str], None]] = None) -> list[dict]:
        data = self.load(spec, p)
        if data is None:
            return []
        m5 = data["M5"]
        close_arrays = {tf: data[tf]["close_time"].values for tf in ("M5", "M15", "M30", "H1", "H4", "D1")}
        trades: list[dict] = []
        t = pd.Timestamp(p.start)
        end = pd.Timestamp(p.end)
        busy_until = pd.Timestamp.min
        last_dir_time: dict[str, pd.Timestamp] = {}
        refine = None
        if data.get("M1") is not None:
            m1 = data["M1"]
            refine = lambda a, b: m1[(m1["time"] >= a) & (m1["time"] < b)]  # noqa: E731
        self.analyzer.s.publish_threshold = p.min_score
        while t < end:
            t += pd.Timedelta(minutes=p.step_minutes)
            if t <= busy_until:
                continue
            frames = {}
            for tf, arr in close_arrays.items():
                idx = int(np.searchsorted(arr, np.datetime64(t), side="right"))  # bougies cloturees a t
                lo = max(0, idx - WINDOW[tf])
                frames[tf] = data[tf].iloc[lo:idx].drop(columns=["close_time"]).reset_index(drop=True)
            last = frames["M5"].iloc[-1] if len(frames["M5"]) else None
            if last is None or (t - pd.Timestamp(last["time"])) > pd.Timedelta(minutes=20):
                continue  # marche ferme / trou de donnees
            bid = float(last["close"])
            ask = bid + float(last["spread"]) * spec.point
            try:
                res = self.analyzer.analyze(spec, frames, bid, ask, t.to_pydatetime(), t.to_pydatetime() - timedelta(seconds=1))
            except Exception:  # noqa: BLE001
                log.exception("backtest analyse")
                continue
            sig = res.signal
            if sig is None:
                continue
            if sig.direction in last_dir_time and t - last_dir_time[sig.direction] < pd.Timedelta(hours=self.s.cooldown_hours):
                continue
            st = new_state(str(t - pd.Timedelta(seconds=1)), sig.entry_type == "MARKET", sig.entry, sig.direction, spec.point, p.slippage_points)
            future = m5[m5["time"] >= t].head(int(self.s.max_hold_hours * 12 + 200))
            exp = str(t + pd.Timedelta(hours=self.s.pending_expiry_hours))
            out = simulate(sig.direction, sig.entry_type, sig.entry, sig.sl, sig.tp, spec.point, future, st, p.slippage_points,
                           refine, 5, exp, self.s.max_hold_hours)
            last_dir_time[sig.direction] = t
            if not out["closed"]:
                continue
            if out["outcome"] in ("INVALIDATED", "EXPIRED") and out["exit"] is None:
                busy_until = pd.Timestamp(out["exit_time"])
                continue  # jamais execute : pas un trade
            r = pts = None
            if out["exit"] is not None and out["fill"] is not None and out["outcome"] != "INDETERMINATE":
                pts, r = result_for(sig.direction, out["fill"], out["exit"], sig.entry, sig.sl, spec.point)
                days = max((pd.Timestamp(out["exit_time"]) - pd.Timestamp(out["trigger_time"])).total_seconds() / 86400, 0.0)
                cost = (p.commission_points + p.swap_points_per_day * days) * spec.point / abs(sig.entry - sig.sl)
                r = round(r - cost, 3)
            busy_until = pd.Timestamp(out["exit_time"])
            trades.append({"symbol": spec.pair, "direction": sig.direction, "time": t, "score": sig.score, "r": r, "points": pts,
                           "outcome": out["outcome"], "strategies": sig.strategies, "chart_tf": sig.chart_tf, "entry_type": sig.entry_type,
                           "duration_min": (pd.Timestamp(out["exit_time"]) - t).total_seconds() / 60})
            if progress:
                progress(f"{spec.pair} {t:%Y-%m-%d %H:%M} {sig.direction} score {sig.score} -> {out['outcome']} {r}")
        return trades

    def run(self, specs: list[SymbolSpec], p: BTParams, progress: Optional[Callable[[str], None]] = None) -> dict:
        all_trades: list[dict] = []
        for spec in specs:
            if progress:
                progress(f"Backtest {spec.pair}...")
            all_trades += self.run_symbol(spec, p, progress)
        threshold = max(self.pub_threshold, p.min_score)
        pub = [t for t in all_trades if t["score"] >= threshold]
        rep = {"params": {"start": str(p.start), "end": str(p.end), "step_minutes": p.step_minutes, "commission_points": p.commission_points,
                          "swap_points_per_day": p.swap_points_per_day, "slippage_points": p.slippage_points, "publication_threshold": threshold},
               "at_publication_threshold": full_report(pub), "all_scores_75_plus": full_report(all_trades),
               "out_of_sample": out_of_sample(all_trades, threshold), "walk_forward": walk_forward(all_trades),
               "note": "Le score mesure une confluence technique, pas une probabilité de gain. Ces résultats sont historiques et ne garantissent rien."}
        return rep
