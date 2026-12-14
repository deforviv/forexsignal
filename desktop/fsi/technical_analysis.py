"""Indicateurs techniques (EMA, RSI, MACD, ADX, ATR, Bollinger, VWAP) et etat du marche."""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def true_range(df: pd.DataFrame) -> pd.Series:
    pc = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    return true_range(df).ewm(alpha=1 / n, adjust=False).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    out = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    return out.where(dn != 0, 100.0)


def macd(close: pd.Series, fast=12, slow=26, sig=9):
    line = ema(close, fast) - ema(close, slow)
    signal = ema(line, sig)
    return line, signal, line - signal


def adx(df: pd.DataFrame, n: int = 14):
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=df.index)
    minus = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=df.index)
    a = true_range(df).ewm(alpha=1 / n, adjust=False).mean().replace(0, np.nan)
    pdi = 100 * plus.ewm(alpha=1 / n, adjust=False).mean() / a
    mdi = 100 * minus.ewm(alpha=1 / n, adjust=False).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean(), pdi, mdi


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0):
    mid = close.rolling(n).mean()
    sd = close.rolling(n).std(ddof=0)
    return mid, mid + k * sd, mid - k * sd, (2 * k * sd) / mid.replace(0, np.nan)


def vwap(df: pd.DataFrame) -> pd.Series:
    """VWAP de session (reinitialise chaque jour) base sur le volume en ticks - indicatif en Forex."""
    vol = df["tick_volume"].astype(float).replace(0, np.nan).fillna(1.0)
    tp = (df["high"] + df["low"] + df["close"]) / 3
    day = df["time"].dt.floor("D")
    return (tp * vol).groupby(day).cumsum() / vol.groupby(day).cumsum()


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    for n in (20, 50, 100, 200):
        d[f"ema{n}"] = ema(d["close"], n)
    d["rsi"] = rsi(d["close"])
    d["macd"], d["macd_signal"], d["macd_hist"] = macd(d["close"])
    d["adx"], d["pdi"], d["mdi"] = adx(d)
    d["atr"] = atr(d)
    d["bb_mid"], d["bb_up"], d["bb_low"], d["bb_width"] = bollinger(d["close"])
    d["vwap"] = vwap(d)
    return d


def classify_market(ind: pd.DataFrame) -> dict:
    """TREND / RANGE / VOLATILE / LOW_VOL / NO_DIRECTION a partir de ADX, ATR relatif et alignement EMA."""
    last = ind.iloc[-1]
    atr_mean = float(ind["atr"].tail(100).mean())
    ratio = float(last["atr"] / atr_mean) if atr_mean > 0 else 1.0
    adx_v = float(last["adx"]) if not np.isnan(last["adx"]) else 0.0
    stack_up = last["ema20"] > last["ema50"] > last["ema100"]
    stack_dn = last["ema20"] < last["ema50"] < last["ema100"]
    if ratio > 1.8:
        state = "VOLATILE"
    elif ratio < 0.55:
        state = "LOW_VOL"
    elif adx_v >= 22 or ((stack_up or stack_dn) and adx_v >= 18):
        state = "TREND"
    elif adx_v < 16:
        state = "RANGE"
    else:
        state = "NO_DIRECTION"
    return {"state": state, "atr_ratio": ratio, "adx": adx_v}
