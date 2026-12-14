"""Price Action : swings, structure de marche, S/R, bougies, cassure/retest, figures chartistes."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd


@dataclass
class Swing:
    idx: int
    time: pd.Timestamp
    price: float
    kind: str  # "H" | "L"


def find_swings(df: pd.DataFrame, left: int = 3, right: int = 3) -> list[Swing]:
    """Swings confirmes uniquement (right bougies cloturees apres le pivot) => pas de repaint."""
    n = len(df)
    if n < left + right + 1:
        return []
    h, l = df["high"], df["low"]
    lmax = h.shift(1).rolling(left).max()
    rmax = h[::-1].shift(1).rolling(right).max()[::-1]
    lmin = l.shift(1).rolling(left).min()
    rmin = l[::-1].shift(1).rolling(right).min()[::-1]
    is_h = (h >= lmax) & (h > rmax)
    is_l = (l <= lmin) & (l < rmin)
    out: list[Swing] = []
    times = df["time"].values
    for i in np.flatnonzero((is_h | is_l).values):
        if is_h.iloc[i]:
            out.append(Swing(int(i), pd.Timestamp(times[i]), float(h.iloc[i]), "H"))
        if is_l.iloc[i]:
            out.append(Swing(int(i), pd.Timestamp(times[i]), float(l.iloc[i]), "L"))
    out.sort(key=lambda s: (s.idx, s.kind))
    return out


def market_structure(swings: list[Swing]) -> dict:
    """Etiquette HH/HL/LH/LL et tendance (+1 haussier, -1 baissier, 0 range)."""
    highs = [s for s in swings if s.kind == "H"][-4:]
    lows = [s for s in swings if s.kind == "L"][-4:]
    labels: list[str] = []
    for seq, up, dn in ((highs, "HH", "LH"), (lows, "HL", "LL")):
        for a, b in zip(seq, seq[1:]):
            labels.append(up if b.price > a.price else dn)
    h_up = len(highs) >= 2 and highs[-1].price > highs[-2].price
    l_up = len(lows) >= 2 and lows[-1].price > lows[-2].price
    h_dn = len(highs) >= 2 and highs[-1].price < highs[-2].price
    l_dn = len(lows) >= 2 and lows[-1].price < lows[-2].price
    trend = 1 if (h_up and l_up) else -1 if (h_dn and l_dn) else 0
    return {
        "trend": trend,
        "labels": labels,
        "last_high": highs[-1] if highs else None,
        "last_low": lows[-1] if lows else None,
    }


def support_resistance(swings: list[Swing], atr_v: float, max_levels: int = 12) -> list[dict]:
    """Regroupe les swings proches (<0.3 ATR) en niveaux ; touches = force du niveau."""
    if atr_v <= 0 or not swings:
        return []
    pts = sorted(((s.price, s.idx) for s in swings))
    clusters: list[list[tuple[float, int]]] = []
    for p in pts:
        if clusters and abs(p[0] - np.mean([x[0] for x in clusters[-1]])) <= 0.3 * atr_v:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    levels = [{"price": float(np.mean([x[0] for x in c])), "touches": len(c), "last_idx": max(x[1] for x in c)} for c in clusters]
    levels.sort(key=lambda x: (-x["touches"], -x["last_idx"]))
    return levels[:max_levels]


def candle_patterns(df: pd.DataFrame, atr_v: float, lookback: int = 3) -> dict:
    """Pin bar / engulfing / rejection sur les `lookback` dernieres bougies CLOTUREES."""
    res = {"bull": [], "bear": []}
    n = len(df)
    for k in range(max(1, n - lookback), n):
        o, h, l, c = (float(df[x].iloc[k]) for x in ("open", "high", "low", "close"))
        po, pc = float(df["open"].iloc[k - 1]), float(df["close"].iloc[k - 1])
        rng = h - l
        if rng <= 0 or rng < 0.3 * atr_v:
            continue
        body = abs(c - o)
        up_w, lo_w = h - max(o, c), min(o, c) - l
        age = n - 1 - k
        if lo_w >= 2 * body and lo_w >= 0.6 * rng:
            res["bull"].append(("pin_bar", age))
        if up_w >= 2 * body and up_w >= 0.6 * rng:
            res["bear"].append(("pin_bar", age))
        if c > o and pc < po and c >= po and o <= pc and body > abs(pc - po):
            res["bull"].append(("engulfing", age))
        if c < o and pc > po and c <= po and o >= pc and body > abs(pc - po):
            res["bear"].append(("engulfing", age))
        if lo_w >= 0.5 * rng and c > (h + l) / 2 and ("pin_bar", age) not in res["bull"]:
            res["bull"].append(("rejection", age))
        if up_w >= 0.5 * rng and c < (h + l) / 2 and ("pin_bar", age) not in res["bear"]:
            res["bear"].append(("rejection", age))
    return res


def breakout_retest(df: pd.DataFrame, levels: list[dict], atr_v: float, window: int = 20) -> dict:
    """Cassure cloturee d'un niveau puis retest qui tient (+1 haussier / -1 baissier) ; fakeout = meche + reintegration."""
    out = {"retest": 0, "fakeout": 0, "level": None}
    if len(df) < window + 2 or atr_v <= 0:
        return out
    tail = df.tail(window)
    close, high, low = tail["close"].values, tail["high"].values, tail["low"].values
    last_c = close[-1]
    for lv in levels:
        p = lv["price"]
        above = close > p
        # cassure haussiere : fermetures sous le niveau puis au-dessus, retest par le haut
        if above[-1] and (~above[:-3]).any() and above[-3:].all() and abs(low[-3:].min() - p) <= 0.35 * atr_v and last_c > p:
            out.update(retest=1, level=p)
            break
        if (not above[-1]) and above[:-3].any() and (~above[-3:]).all() and abs(high[-3:].max() - p) <= 0.35 * atr_v:
            out.update(retest=-1, level=p)
            break
    for lv in levels:
        p = lv["price"]
        for k in range(1, 4):
            if high[-k] > p + 0.05 * atr_v and close[-k] < p and close[-1] < p:
                out.update(fakeout=-1, level=p)
            if low[-k] < p - 0.05 * atr_v and close[-k] > p and close[-1] > p:
                out.update(fakeout=1, level=p)
    return out


def chart_patterns(swings: list[Swing], df: pd.DataFrame, atr_v: float) -> list[dict]:
    """Double top/bottom, epaule-tete (et inverse), triangles, canaux, drapeaux (detection geometrique prudente)."""
    res: list[dict] = []
    if atr_v <= 0:
        return res
    highs = [s for s in swings if s.kind == "H"]
    lows = [s for s in swings if s.kind == "L"]
    last_close = float(df["close"].iloc[-1])
    if len(highs) >= 2:
        a, b = highs[-2], highs[-1]
        valley = [s for s in lows if a.idx < s.idx < b.idx]
        if valley and abs(a.price - b.price) <= 0.25 * atr_v and (a.price - min(v.price for v in valley)) >= 1.0 * atr_v:
            neck = min(v.price for v in valley)
            res.append({"name": "Double Top", "bias": -1, "level": neck, "confirmed": last_close < neck})
    if len(lows) >= 2:
        a, b = lows[-2], lows[-1]
        peak = [s for s in highs if a.idx < s.idx < b.idx]
        if peak and abs(a.price - b.price) <= 0.25 * atr_v and (max(p.price for p in peak) - a.price) >= 1.0 * atr_v:
            neck = max(p.price for p in peak)
            res.append({"name": "Double Bottom", "bias": 1, "level": neck, "confirmed": last_close > neck})
    if len(highs) >= 3:
        l, hd, r = highs[-3:]
        if hd.price > l.price and hd.price > r.price and abs(l.price - r.price) <= 0.5 * atr_v and hd.price - max(l.price, r.price) >= 0.6 * atr_v:
            v = [s.price for s in lows if l.idx < s.idx < r.idx]
            if len(v) >= 2:
                neck = float(np.mean(sorted(v)[:2]))
                res.append({"name": "Head and Shoulders", "bias": -1, "level": neck, "confirmed": last_close < neck})
    if len(lows) >= 3:
        l, hd, r = lows[-3:]
        if hd.price < l.price and hd.price < r.price and abs(l.price - r.price) <= 0.5 * atr_v and min(l.price, r.price) - hd.price >= 0.6 * atr_v:
            v = [s.price for s in highs if l.idx < s.idx < r.idx]
            if len(v) >= 2:
                neck = float(np.mean(sorted(v)[-2:]))
                res.append({"name": "Inverse Head and Shoulders", "bias": 1, "level": neck, "confirmed": last_close > neck})
    if len(highs) >= 3 and len(lows) >= 3:
        hx = np.array([s.idx for s in highs[-3:]], float)
        hy = np.array([s.price for s in highs[-3:]], float)
        lx = np.array([s.idx for s in lows[-3:]], float)
        ly = np.array([s.price for s in lows[-3:]], float)
        sh, sl_ = np.polyfit(hx, hy, 1)[0], np.polyfit(lx, ly, 1)[0]
        thr = 0.01 * atr_v
        if sh < -thr and sl_ > thr:
            res.append({"name": "Triangle symetrique", "bias": 0, "level": None, "confirmed": False})
        elif abs(sh) <= thr and sl_ > thr:
            res.append({"name": "Triangle ascendant", "bias": 1, "level": float(hy.mean()), "confirmed": last_close > hy.max()})
        elif abs(sl_) <= thr and sh < -thr:
            res.append({"name": "Triangle descendant", "bias": -1, "level": float(ly.mean()), "confirmed": last_close < ly.min()})
        elif abs(sh - sl_) <= 0.3 * max(abs(sh), abs(sl_), thr) and abs(sh) > thr:
            bias = 1 if sh > 0 else -1
            res.append({"name": "Canal haussier" if bias > 0 else "Canal baissier", "bias": bias, "level": None, "confirmed": False})
    # Drapeau : impulsion >= 3 ATR sur 8 bougies puis consolidation etroite < 1.5 ATR sur 6 bougies
    if len(df) > 20:
        imp = float(df["close"].iloc[-7]) - float(df["close"].iloc[-15])
        cons = float(df["high"].tail(6).max() - df["low"].tail(6).min())
        if abs(imp) >= 3 * atr_v and cons <= 1.5 * atr_v:
            res.append({"name": "Drapeau", "bias": 1 if imp > 0 else -1, "level": None, "confirmed": False})
    return res
