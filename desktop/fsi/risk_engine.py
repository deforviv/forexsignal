"""Calcul et validation des niveaux Entry / SL / TP en tenant compte du broker (digits, tick, spread, stops level)."""
from __future__ import annotations

import math

from .models import SymbolSpec


def round_to_tick(price: float, spec: SymbolSpec) -> float:
    tick = spec.tick_size or spec.point or 10 ** -spec.digits
    return round(round(price / tick) * tick, spec.digits)


def to_points(distance: float, spec: SymbolSpec) -> float:
    return distance / spec.point if spec.point else 0.0


def rr_ratio(direction: str, entry: float, sl: float, tp: float) -> float:
    risk = abs(entry - sl)
    if risk <= 0:
        return 0.0
    reward = (tp - entry) if direction == "BUY" else (entry - tp)
    return max(reward, 0.0) / risk


def validate_levels(direction: str, entry: float, sl: float, tp: float, spec: SymbolSpec, spread_points: float,
                    atr_v: float, min_rr: float = 2.0) -> tuple[bool, str]:
    """Retourne (ok, raison). Refuse tout niveau incoherent ou non rentable."""
    vals = (entry, sl, tp)
    if any(v is None or math.isnan(v) or v <= 0 for v in vals):
        return False, "niveaux invalides"
    if direction == "BUY" and not (sl < entry < tp):
        return False, "ordre SL<Entry<TP incoherent pour un BUY"
    if direction == "SELL" and not (tp < entry < sl):
        return False, "ordre TP<Entry<SL incoherent pour un SELL"
    min_dist = max(spec.stops_level, 0) * spec.point
    if abs(entry - sl) < max(min_dist, spread_points * spec.point * 3):
        return False, "Stop Loss trop proche (stops level / spread)"
    if atr_v > 0 and abs(entry - sl) > 3.2 * atr_v:
        return False, "Stop Loss trop eloigne (> 3.2 ATR)"
    if abs(tp - entry) < min_dist:
        return False, "Take Profit trop proche"
    if rr_ratio(direction, entry, sl, tp) < min_rr - 1e-9:
        return False, f"Risk/Reward < {min_rr}"
    return True, "ok"


def result_for(direction: str, fill: float, exit_price: float, entry: float, sl: float, spec_point: float) -> tuple[float, float]:
    """(points, R) ; R rapporte au risque initial planifie |entry-SL|."""
    sign = 1 if direction == "BUY" else -1
    pts = (exit_price - fill) * sign / spec_point if spec_point else 0.0
    risk = abs(entry - sl)
    r = ((exit_price - fill) * sign / risk) if risk > 0 else 0.0
    return round(pts, 1), round(r, 3)
