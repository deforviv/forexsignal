"""Scoring /100 par categories independantes (pas de double comptage).

Le score mesure une qualite de confluence technique et NON une probabilite de gain.
Chaque categorie mesure une information distincte :
  trend (HTF + pile EMA H1) | structure MTF | liquidite | zones | S/R | price action |
  momentum (RSI/MACD/ADX - pas d'EMA, deja dans trend) | volatilite | spread | qualite d'entree/invalidation | R/R
"""
from __future__ import annotations

WEIGHTS = {
    "trend": 15, "structure": 15, "liquidity": 8, "zones": 14, "sr": 7,
    "price_action": 11, "momentum": 8, "volatility": 4, "spread": 3, "entry_quality": 10, "rr": 5,
}
assert sum(WEIGHTS.values()) == 100


def classify(score: float) -> str:
    if score >= 90:
        return "Configuration exceptionnelle"
    if score >= 85:
        return "Configuration de haute qualite"
    if score >= 80:
        return "Configuration solide"
    if score >= 75:
        return "Configuration validee (seuil de publication par defaut)"
    return "Configuration rejetee"


def _align(v: int, d: int, full=1.0, flat=0.4) -> float:
    return full if v == d else flat if v == 0 else 0.0


def score_setup(f: dict, d: int) -> dict:
    """f = faits observes par signal_engine ; d = +1 BUY / -1 SELL. Retourne total + detail par categorie."""
    t = f["trend"]
    trend = (5 * _align(t["H4"], d) + 5 * _align(t["H1"], d) + 3 * _align(t["D1"], d, 1.0, 0.5)) / 13
    trend = 0.13 / 0.15 * trend + (0.02 / 0.15 if f.get("ema_stack_h1") == d else 0.0)
    structure = (3 * _align(t["M30"], d, 1, 0.3) + 5 * (1.0 if f["m15_aligned"] else 0.0)
                 + 5 * (1.0 if f["m5_shift"] else 0.0) + 2 * (1.0 if f["pullback"] else 0.0)) / 15
    liquidity = (4 * f["sweep"] + 2 * f["inducement"] + 2 * (1.0 if f["target_equal"] else 0.5 if f["target_liquidity"] else 0.0)) / 8
    z_touch = f["zone_touches"]
    zone_base = 8 * (1.0 if z_touch == 0 else 0.75 if z_touch == 1 else 0.5)
    zones = (zone_base + 3 * f["second_zone"] + 3 * f["ob_fvg_overlap"]) / 14
    sr = (3.5 * min(f["sr_touches"] / 2.0, 1.0) + 3.5 * (0.0 if f["sr_blocked"] else 1.0)) / 7
    pa = f["pa"]
    candle = 1.0 if (pa["pin"] or pa["engulf"]) else 0.7 if pa["rejection"] else 0.0
    price_action = (6 * candle + 3 * max(pa["retest"], pa["fakeout"]) + 2 * pa["pattern"]) / 11
    m = f["momentum"]
    rsi_ok = (m["rsi"] < 70 and m["rsi"] > 30) and ((m["rsi"] > 45 if d > 0 else m["rsi"] < 55) or m["rsi_turn"])
    macd_ok = (m["macd_hist"] * d > 0) or (m["macd_slope"] * d > 0)
    adx_ok = m["adx"] >= 18 and ((m["pdi"] > m["mdi"]) if d > 0 else (m["mdi"] > m["pdi"]))
    momentum = (2 * rsi_ok + 3 * macd_ok + 3 * adx_ok) / 8
    vol = {"TREND": 1.0, "NO_DIRECTION": 0.5, "RANGE": 0.5, "LOW_VOL": 0.2, "VOLATILE": 0.2}.get(f["market_state"], 0.3)
    sp = f["spread_ratio"]
    spread = 1.0 if sp <= 0.08 else 0.6 if sp <= 0.15 else 0.25 if sp <= 0.25 else 0.0
    eq = (4 * (1.0 if f["confirmed"] else 0.0) + 4 * (1.0 if 0.8 <= f["sl_atr"] <= 2.5 else 0.4 if f["sl_atr"] <= 3.0 else 0.0)
          + 2 * (1.0 if f["zone_position"] else 0.0)) / 10
    rr = f["rr"]
    rr_f = 1.0 if rr >= 3 else 0.8 if rr >= 2.5 else 0.6 if rr >= 2 else 0.0
    fr = {"trend": trend, "structure": structure, "liquidity": liquidity, "zones": zones, "sr": sr,
          "price_action": price_action, "momentum": momentum, "volatility": vol, "spread": spread,
          "entry_quality": eq, "rr": rr_f}
    detail = {k: round(max(0.0, min(1.0, v)) * WEIGHTS[k], 2) for k, v in fr.items()}
    total = round(sum(detail.values()), 1)
    return {"total": total, "detail": detail, "weights": WEIGHTS, "label": classify(total)}
