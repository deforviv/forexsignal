"""Suivi virtuel des signaux. La meme fonction `simulate` sert au suivi temps reel et au backtesting.

Convention MT5 : les bougies sont en prix BID. Un BUY entre/sort a l'ASK pour l'entree et au BID pour SL/TP ;
un SELL entre au BID et son SL/TP se declenchent sur l'ASK = BID + spread.
Aucune position n'est jamais ouverte, modifiee ou fermee sur le compte.
"""
from __future__ import annotations

import copy
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

import pandas as pd

from .database import Database, export_snapshot, now_iso
from .models import Signal, Status
from .risk_engine import result_for

log = logging.getLogger("fsi.monitor")


def new_state(signal_like_created_bar: str, market: bool, entry: float, direction: str, point: float, slippage: float) -> dict:
    st = {"triggered": False, "fill": None, "trigger_time": None, "closed": False, "outcome": None, "exit": None,
          "exit_time": None, "last_time": signal_like_created_bar, "events": []}
    if market:  # entree immediate : remplie au prix publie, avec slippage adverse eventuel
        adverse = slippage * point
        st.update(triggered=True, fill=entry + adverse if direction == "BUY" else entry - adverse,
                  trigger_time=signal_like_created_bar)
        st["events"].append(f"Entrée au marché à {entry}")
    return st


def _ts(x) -> pd.Timestamp:
    return pd.Timestamp(x)


def simulate(direction: str, entry_type: str, entry: float, sl: float, tp: float, point: float, bars: Optional[pd.DataFrame],
             state: dict, slippage: float = 0.0, refine: Optional[Callable] = None, bar_minutes: int = 1,
             expires: Optional[str] = None, max_hold_hours: Optional[float] = None) -> dict:
    """Fait avancer l'etat du signal sur des bougies CLOTUREES. Retourne l'etat mis a jour (copie)."""
    st = copy.deepcopy(state)
    if bars is None or len(bars) == 0 or st["closed"]:
        return st
    buy = direction == "BUY"
    slip = slippage * point
    limit = entry_type == "ZONE"
    exp_ts = _ts(expires) if expires else None
    for r in bars.itertuples(index=False):
        t = _ts(r.time)
        if st["last_time"] and t <= _ts(st["last_time"]):
            continue
        before = copy.deepcopy(st)
        sp = float(r.spread) * point
        o, h, l, c = float(r.open), float(r.high), float(r.low), float(r.close)
        st["last_time"] = str(t)
        if not st["triggered"]:
            if exp_ts is not None and t >= exp_ts:
                _close(st, "EXPIRED", None, t, "Entrée non atteinte avant l'expiration")
                break
            if buy:
                trig = (l + sp <= entry) if limit else (h + sp >= entry)
                tp_touch, sl_touch = h >= tp, l <= sl
            else:
                trig = (h >= entry) if limit else (l <= entry)
                tp_touch, sl_touch = l + sp <= tp, h + sp >= sl
            if not trig:
                if limit and tp_touch:
                    _close(st, "INVALIDATED", None, t, "Le TP a été atteint avant l'entrée : configuration manquée")
                    break
                if (not limit) and sl_touch:
                    _close(st, "INVALIDATED", None, t, "Le niveau d'invalidation a été touché avant l'entrée")
                    break
                continue
            # --- entree atteinte dans cette bougie
            if limit:
                fill = min(entry, o + sp) if buy else max(entry, o)
            else:
                fill = (max(entry, o + sp) + slip) if buy else (min(entry, o) - slip)
            st.update(triggered=True, fill=fill, trigger_time=str(t))
            st["events"].append(f"Entrée atteinte à {fill} ({t})")
            certain_sl = limit  # ordre limite : un SL touche l'a forcement ete APRES l'entree
            ambiguous = (tp_touch and sl_touch) or (tp_touch and limit) or (sl_touch and not limit)
            if ambiguous:
                st = _resolve_ambiguous(before, direction, entry_type, entry, sl, tp, point, bars, r, slippage, refine, bar_minutes, st, t, expires, max_hold_hours)
                if st["closed"]:
                    break
                continue
            if sl_touch and certain_sl:
                _hit_sl(st, buy, sl, o, sp, slip, t)
                break
            if tp_touch and not limit:
                _close(st, "TP", tp, t, "Take Profit atteint")
                break
            continue
        # --- position active
        if buy:
            sl_hit, tp_hit = l <= sl, h >= tp
        else:
            sl_hit, tp_hit = h + sp >= sl, l + sp <= tp
        if sl_hit and tp_hit:
            st = _resolve_ambiguous(before, direction, entry_type, entry, sl, tp, point, bars, r, slippage, refine, bar_minutes, st, t, expires, max_hold_hours)
            if st["closed"]:
                break
            continue
        if sl_hit:
            _hit_sl(st, buy, sl, o, sp, slip, t)
            break
        if tp_hit:
            _close(st, "TP", tp, t, "Take Profit atteint")
            break
        if max_hold_hours and st["trigger_time"] and (t - _ts(st["trigger_time"])) >= pd.Timedelta(hours=max_hold_hours):
            _close(st, "EXPIRED", c if buy else c + sp, t, "Durée maximale de détention atteinte : sortie théorique au prix de marché")
            break
    return st


def _hit_sl(st, buy, sl, o, sp, slip, t):
    exit_p = (min(sl, o) - slip) if buy else (max(sl, o + sp) + slip)  # gap : sortie au prix d'ouverture
    _close(st, "SL", exit_p, t, "Stop Loss atteint")


def _close(st, outcome, exit_price, t, note):
    st.update(closed=True, outcome=outcome, exit=exit_price, exit_time=str(t))
    st["events"].append(f"{note} ({t})")


def _resolve_ambiguous(before, direction, entry_type, entry, sl, tp, point, bars, row, slippage, refine, bar_minutes, st_now, t, expires, max_hold_hours):
    """SL et TP (ou entree+TP) dans la meme bougie : on affine avec des bougies plus fines, sinon INDETERMINE."""
    if refine is not None and bar_minutes > 1:
        t0 = _ts(t)
        sub = refine(t0, t0 + pd.Timedelta(minutes=bar_minutes))
        if sub is not None and len(sub) > 0:
            st0 = copy.deepcopy(before)
            st0["last_time"] = str(t0 - pd.Timedelta(seconds=1))
            out = simulate(direction, entry_type, entry, sl, tp, point, sub, st0, slippage, None, 1, expires, max_hold_hours)
            out["last_time"] = str(t0)
            return out
    st = copy.deepcopy(st_now)
    _close(st, "INDETERMINATE", None, t, "Résultat indéterminé : niveaux touchés dans la même bougie sans données plus fines")
    return st


class TradeMonitor:
    def __init__(self, db: Database, provider, settings, paths, on_update: Callable[[Signal], None] = None,
                 on_closed: Callable[[Signal], None] = None):
        self.db, self.provider, self.s, self.paths = db, provider, settings, paths
        self.on_update, self.on_closed = on_update or (lambda s: None), on_closed or (lambda s: None)
        self._lock = threading.Lock()

    def publish(self, sig: Signal) -> None:
        """Initialise l'etat de suivi d'un nouveau signal et le persiste."""
        st = new_state(sig.created_bar, sig.entry_type == "MARKET", sig.entry, sig.direction, sig.point, self.s.slippage_points)
        sig.analysis["sim"] = st
        if st["triggered"]:
            sig.fill_price, sig.triggered_at = st["fill"], now_iso()
            sig.status = Status.ACTIVE.value
        self.db.save_signal(sig)
        self.db.add_event(sig.id, f"Signal publié ({sig.entry_type}) score {sig.score}")
        export_snapshot(sig, self.paths.active, self.paths.completed)

    def refine_fn(self, symbol: str):
        def refine(t0, t1):
            return self.provider.rates_range(symbol, "M1", t0.to_pydatetime(), t1.to_pydatetime())
        return refine

    def check_all(self) -> int:
        n = 0
        with self._lock:
            for sig in self.db.open_signals():
                try:
                    n += 1 if self._check(sig) else 0
                except Exception as e:  # noqa: BLE001
                    log.exception("suivi %s", sig.id)
                    self.db.log_error("monitor", f"{sig.id}: {e}")
        return n

    def _check(self, sig: Signal) -> bool:
        st = sig.analysis.get("sim")
        if not st:
            return False
        now = self.provider.server_now()
        if now is None:
            return False  # marche ferme / pas de tick recent : rien a mettre a jour
        since = pd.Timestamp(st["last_time"]).to_pydatetime()
        bars = self.provider.rates_range(sig.symbol, "M1", since, now + timedelta(days=1))
        if bars is None or len(bars) < 2:
            return False
        bars = bars.iloc[:-1]  # derniere bougie en formation : ignoree
        new = simulate(sig.direction, sig.entry_type, sig.entry, sig.sl, sig.tp, sig.point, bars, st, self.s.slippage_points,
                       None, 1, sig.expires_at, self.s.max_hold_hours)
        changed = new != st
        was = sig.status
        sig.analysis["sim"] = new
        self._detect_account_match(sig)
        if new["triggered"] and not st["triggered"]:
            sig.fill_price, sig.triggered_at = new["fill"], now_iso()
            sig.status = Status.ENTRY_REACHED.value
        elif new["triggered"] and sig.status == Status.ENTRY_REACHED.value:
            sig.status = Status.ACTIVE.value
        if new["closed"]:
            self._finalize(sig, new)
        for ev in new["events"][len(st["events"]):]:
            self.db.add_event(sig.id, ev)
        if changed or sig.status != was:
            self.db.save_signal(sig)
            export_snapshot(sig, self.paths.active, self.paths.completed)
            self.on_update(sig)
        if new["closed"]:
            self.on_closed(sig)
        return changed

    def _finalize(self, sig: Signal, st: dict) -> None:
        mapping = {"TP": Status.TP, "SL": Status.SL, "INVALIDATED": Status.INVALIDATED, "EXPIRED": Status.EXPIRED, "INDETERMINATE": Status.INVALIDATED}
        sig.status = mapping[st["outcome"]].value
        sig.closed_at = now_iso()
        sig.outcome_note = st["events"][-1] if st["events"] else ""
        if st["outcome"] == "INDETERMINATE":
            sig.analysis["indeterminate"] = True
        if st["exit"] is not None and st["fill"] is not None:
            sig.exit_price = round(float(st["exit"]), sig.digits)
            sig.result_points, sig.result_r = result_for(sig.direction, st["fill"], st["exit"], sig.entry, sig.sl, sig.point)

    def _detect_account_match(self, sig: Signal) -> None:
        """Lecture seule : signale si l'utilisateur a lui-meme pris une position correspondante sur son compte."""
        try:
            for p in self.provider.positions():
                if p["symbol"] == sig.symbol and p["type"] == sig.direction and abs(p["price_open"] - sig.entry) <= 20 * sig.point * 10:
                    sig.execution = "POSITION COMPTE DETECTEE"
                    return
        except Exception:  # noqa: BLE001
            pass

    def cancel(self, sig_id: str) -> None:
        sig = self.db.get_signal(sig_id)
        if sig and sig.is_open:
            sig.status, sig.closed_at, sig.outcome_note = Status.CANCELLED.value, now_iso(), "Annulé par l'utilisateur"
            self.db.save_signal(sig)
            self.db.add_event(sig.id, "Signal annulé par l'utilisateur")
            export_snapshot(sig, self.paths.active, self.paths.completed)
            self.on_update(sig)
            self.on_closed(sig)
