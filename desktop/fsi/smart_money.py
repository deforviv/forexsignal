"""Smart Money Concepts : BOS, CHoCH/MSS, Order Blocks, FVG, liquidite, premium/discount, inducement."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd

from .price_action import Swing


@dataclass
class StructureEvent:
    idx: int
    kind: str  # BOS | CHOCH
    direction: int  # +1 haussier / -1 baissier
    level: float
    swing_idx: int


@dataclass
class Zone:
    kind: str  # OB | FVG
    direction: int
    low: float
    high: float
    idx: int
    time: pd.Timestamp
    touches: int = 0

    @property
    def mid(self) -> float:
        return (self.low + self.high) / 2


def structure_events(df: pd.DataFrame, swings: list[Swing], right: int = 3) -> list[StructureEvent]:
    """BOS (continuation) et CHoCH/MSS (retournement) sur cloture ; un swing n'est connu qu'apres `right` bougies."""
    close = df["close"].values
    events: list[StructureEvent] = []
    trend = 0
    broken: set[int] = set()
    for i in range(len(df)):
        known = [s for s in swings if s.idx + right <= i]
        hs = [s for s in known if s.kind == "H" and s.idx not in broken]
        ls = [s for s in known if s.kind == "L" and s.idx not in broken]
        if hs and close[i] > hs[-1].price:
            s = hs[-1]
            events.append(StructureEvent(i, "BOS" if trend >= 0 else "CHOCH", 1, s.price, s.idx))
            broken.add(s.idx)
            trend = 1
        elif ls and close[i] < ls[-1].price:
            s = ls[-1]
            events.append(StructureEvent(i, "BOS" if trend <= 0 else "CHOCH", -1, s.price, s.idx))
            broken.add(s.idx)
            trend = -1
    return events


def order_blocks(df: pd.DataFrame, events: list[StructureEvent], atr_v: float) -> list[Zone]:
    """OB = derniere bougie de sens oppose avant l'impulsion qui casse la structure. Invalide si cloture au-dela."""
    o, c, h, l = df["open"].values, df["close"].values, df["high"].values, df["low"].values
    zones: list[Zone] = []
    for ev in events:
        start = max(0, ev.swing_idx - 2) if ev.direction > 0 else max(0, ev.swing_idx - 2)
        seg = range(ev.idx - 1, start - 1, -1)
        for k in seg:
            if (ev.direction > 0 and c[k] < o[k]) or (ev.direction < 0 and c[k] > o[k]):
                z = Zone("OB", ev.direction, float(l[k]), float(h[k]), k, pd.Timestamp(df["time"].values[k]))
                if z.high - z.low >= 0.05 * atr_v:
                    zones.append(z)
                break
    live: list[Zone] = []
    for z in zones:
        after_c, after_h, after_l = c[z.idx + 1:], h[z.idx + 1:], l[z.idx + 1:]
        # on ignore les bougies de l'impulsion elle-meme (jusqu'a l'evenement)
        ev_idx = next((e.idx for e in events if e.direction == z.direction and e.idx > z.idx), z.idx + 1)
        a_c, a_h, a_l = c[ev_idx + 1:], h[ev_idx + 1:], l[ev_idx + 1:]
        if z.direction > 0 and (a_c < z.low).any():
            continue
        if z.direction < 0 and (a_c > z.high).any():
            continue
        z.touches = int(((a_l <= z.high) & (a_h >= z.low)).sum())
        live.append(z)
    return live


def fair_value_gaps(df: pd.DataFrame, atr_v: float, max_age: int = 120) -> list[Zone]:
    h, l = df["high"].values, df["low"].values
    n = len(df)
    out: list[Zone] = []
    for i in range(max(2, n - max_age), n):
        if l[i] > h[i - 2] and l[i] - h[i - 2] >= 0.1 * atr_v:
            z = Zone("FVG", 1, float(h[i - 2]), float(l[i]), i - 1, pd.Timestamp(df["time"].values[i - 1]))
            if not (l[i + 1:] <= z.low).any():  # comble totalement => retire
                z.touches = int((l[i + 1:] <= z.high).sum())
                out.append(z)
        if h[i] < l[i - 2] and l[i - 2] - h[i] >= 0.1 * atr_v:
            z = Zone("FVG", -1, float(h[i]), float(l[i - 2]), i - 1, pd.Timestamp(df["time"].values[i - 1]))
            if not (h[i + 1:] >= z.high).any():
                z.touches = int((h[i + 1:] >= z.low).sum())
                out.append(z)
    return out


def liquidity_pools(swings: list[Swing], atr_v: float) -> dict:
    """Equal highs/lows (tolerance 0.1 ATR) + liquidite simple (buy-side au-dessus des highs, sell-side sous les lows)."""
    def cluster(sw: list[Swing]) -> list[dict]:
        res = []
        for a in range(len(sw)):
            for b in range(a + 1, len(sw)):
                if abs(sw[a].price - sw[b].price) <= 0.1 * atr_v:
                    res.append({"price": max(sw[a].price, sw[b].price), "idx": sw[b].idx, "equal": True})
        return res
    highs = [s for s in swings if s.kind == "H"][-12:]
    lows = [s for s in swings if s.kind == "L"][-12:]
    return {
        "bsl": [{"price": s.price, "idx": s.idx, "equal": False} for s in highs],
        "ssl": [{"price": s.price, "idx": s.idx, "equal": False} for s in lows],
        "equal_highs": cluster(highs),
        "equal_lows": cluster(lows),
    }


def liquidity_sweep(df: pd.DataFrame, swings: list[Swing], right: int = 3, lookback: int = 6) -> int:
    """+1 : liquidite vendeuse (sous un low) balayee puis reintegration => biais haussier ; -1 inverse ; 0 aucun."""
    n = len(df)
    h, l, c = df["high"].values, df["low"].values, df["close"].values
    for k in range(n - 1, max(n - 1 - lookback, 1), -1):
        known = [s for s in swings if s.idx + right <= k - 1 and s.idx < k]
        lows = [s for s in known if s.kind == "L"][-6:]
        highs = [s for s in known if s.kind == "H"][-6:]
        for s in reversed(lows):
            if l[k] < s.price and c[k] > s.price:
                return 1
        for s in reversed(highs):
            if h[k] > s.price and c[k] < s.price:
                return -1
    return 0


def premium_discount(swings: list[Swing], price: float) -> dict:
    hs = [s for s in swings if s.kind == "H"]
    ls = [s for s in swings if s.kind == "L"]
    if not hs or not ls:
        return {"zone": "UNKNOWN", "eq": None, "pos": 0.5}
    top, bot = max(s.price for s in hs[-3:]), min(s.price for s in ls[-3:])
    if top <= bot:
        return {"zone": "UNKNOWN", "eq": None, "pos": 0.5}
    pos = (price - bot) / (top - bot)
    return {"zone": "PREMIUM" if pos > 0.5 else "DISCOUNT", "eq": (top + bot) / 2, "pos": float(pos), "top": top, "bot": bot}


def inducement(df: pd.DataFrame, direction: int, lookback: int = 15) -> bool:
    """Mini-liquidite (fractale 1-1) prise par une meche contre la direction avant retour dans le sens du trade."""
    tail = df.tail(lookback + 3).reset_index(drop=True)
    h, l, c = tail["high"].values, tail["low"].values, tail["close"].values
    for i in range(1, len(tail) - 2):
        if direction > 0 and l[i] < l[i - 1] and l[i] < l[i + 1]:
            if (l[i + 2:] < l[i]).any() and c[-1] > l[i]:
                return True
        if direction < 0 and h[i] > h[i - 1] and h[i] > h[i + 1]:
            if (h[i + 2:] > h[i]).any() and c[-1] < h[i]:
                return True
    return False
