"""Fournisseur de donnees SYNTHETIQUES (marche aleatoire a regimes) - uniquement pour tester la plomberie, jamais livre comme donnees de marche."""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from fsi.models import SymbolSpec, TF_MINUTES


def make_m1(n=60000, seed=1, start="2024-01-01", base=1.10, point=0.00001, vol=0.00018):
    rng = np.random.default_rng(seed)
    drift = np.zeros(n)
    i = 0
    while i < n:  # regimes de tendance / range de 300 a 3000 minutes
        L = int(rng.integers(300, 3000))
        drift[i:i + L] = rng.choice([-1, 0, 1], p=[0.35, 0.3, 0.35]) * vol * 0.12
        i += L
    noise = rng.normal(0, vol, n)
    close = np.empty(n)
    x = base
    for k in range(n):  # retour a la moyenne : des impulsions suivies de repliements dans les zones
        x += drift[k] + noise[k] - 0.0003 * (x - base) / base * 1.0
        close[k] = x
    open_ = np.concatenate([[base], close[:-1]])
    wick = np.abs(rng.normal(0, vol * 0.6, (n, 2)))
    high = np.maximum(open_, close) + wick[:, 0]
    low = np.minimum(open_, close) - wick[:, 1]
    t = pd.date_range(start, periods=n, freq="min")
    keep = ~((t.dayofweek == 5) | ((t.dayofweek == 4) & (t.hour >= 22)) | ((t.dayofweek == 6) & (t.hour < 22)))
    df = pd.DataFrame({"time": t, "open": open_, "high": high, "low": low, "close": close,
                       "tick_volume": rng.integers(20, 200, n), "spread": rng.integers(6, 10, n), "real_volume": 0})
    return df[keep].reset_index(drop=True)


def resample(m1: pd.DataFrame, tf: str) -> pd.DataFrame:
    if tf == "M1":
        return m1.copy()
    r = m1.set_index("time").resample(f"{TF_MINUTES[tf]}min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "tick_volume": "sum", "spread": "last", "real_volume": "sum"})
    return r.dropna(subset=["open"]).reset_index()


class FakeProvider:
    """Implemente l'interface du connecteur. `cursor` = nombre de bougies M1 deja 'connues' (la derniere est en formation)."""

    def __init__(self, symbols=("EURUSD", "GBPUSD", "USDJPY"), n=60000, cursor=None, suffix=""):
        self.m1 = {s: make_m1(n, seed=i + 3, base=1.1 if "JPY" not in s else 150.0, vol=0.00012 if "JPY" not in s else 0.012) for i, s in enumerate(symbols)}
        self.specs = [SymbolSpec(s + suffix, s, 5 if "JPY" not in s else 3, 0.00001 if "JPY" not in s else 0.001,
                                 0.00001 if "JPY" not in s else 0.001, stops_level=0) for s in symbols]
        self.cursor = cursor or n - 10
        self.cache = {}
        self.connected = True
        self.positions_list = []

    last_error = ""
    def account_info(self): return {"login": 1, "server": "JustMarkets-Demo", "currency": "USD", "leverage": 500}
    def terminal_info(self): return {}
    def shutdown(self): self.connected = False
    def ensure_connected(self): return self.connected
    def is_connected(self): return self.connected
    def market_open(self): return True
    def ensure_visible(self, name): return True
    def symbols(self, include_exotics=False, excluded=None): return list(self.specs)
    def positions(self): return self.positions_list

    def _m1(self, symbol):
        key = symbol.rstrip("c")[:6]
        return self.m1[key].iloc[: self.cursor]

    def rates(self, symbol, tf, count):
        key = (symbol, tf, self.cursor)
        if key not in self.cache:
            if len(self.cache) > 16:  # evite l'explosion memoire : on ne garde que le curseur courant
                self.cache.clear()
            m1 = self._m1(symbol)
            self.cache[key] = resample(m1, tf)
        return self.cache[key].tail(count).reset_index(drop=True)

    def rates_range(self, symbol, tf, start, end):
        m1 = self._m1(symbol)
        df = resample(m1, tf)
        return df[(df["time"] >= pd.Timestamp(start)) & (df["time"] <= pd.Timestamp(end))].reset_index(drop=True)

    def tick(self, symbol):
        m1 = self._m1(symbol)
        last = m1.iloc[-1]
        return {"bid": float(last["close"]), "ask": float(last["close"]) + float(last["spread"]) * 0.00001, "time": pd.Timestamp(last["time"]).to_pydatetime()}

    def server_now(self):
        return pd.Timestamp(self._m1(self.specs[0].name).iloc[-1]["time"]).to_pydatetime()


def fake_ea(root: Path, stop, fail=False):
    """Double de l'EA MQL5 : meme protocole fichier (heartbeat, cmd/*.cmd -> res/*.res, PNG)."""
    common = root / "common" / "Files" / "FSI"
    shots = root / "data" / "MQL5" / "Files" / "FSI" / "shots"
    (common / "cmd").mkdir(parents=True, exist_ok=True)
    (common / "res").mkdir(parents=True, exist_ok=True)
    shots.mkdir(parents=True, exist_ok=True)
    while not stop.is_set():
        (common / "heartbeat.txt").write_text("ok|1.20|0|seen=0|last=-")
        for f in (common / "cmd").glob("*.cmd"):
            kv = dict(line.split("=", 1) for line in f.read_text().splitlines() if "=" in line and not line.startswith("OBJ="))
            objs = [line for line in f.read_text().splitlines() if line.startswith("OBJ=")]
            f.unlink()
            if kv.get("CMD") == "DRAW" and not fail:
                assert objs and all(len(o[4:].split("|")) == 8 for o in objs)
                if kv.get("SHOT"):  # le vrai EA ne prend une capture que si SHOT est renseigne
                    name = Path(kv["SHOT"].replace("\\", "/")).name
                    (shots / name).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 6000)
                (common / "res" / f"{kv['RID']}.res").write_text("OK|" + kv["SHOT"])
            else:
                (common / "res" / f"{kv['RID']}.res").write_text("ERR|simule" if kv.get("CMD") == "DRAW" else "OK|pong")
        time.sleep(0.05)


