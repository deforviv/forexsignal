"""Acces aux donnees de marche : interface abstraite, verification de qualite et fraicheur."""
from __future__ import annotations

from datetime import datetime
from typing import Optional, Protocol

import numpy as np
import pandas as pd

from .models import TF_MINUTES, SymbolSpec


class DataProvider(Protocol):
    def symbols(self) -> list[SymbolSpec]: ...
    def rates(self, symbol: str, tf: str, count: int) -> Optional[pd.DataFrame]: ...
    def rates_range(self, symbol: str, tf: str, start: datetime, end: datetime) -> Optional[pd.DataFrame]: ...
    def tick(self, symbol: str) -> Optional[dict]: ...
    def server_now(self) -> Optional[datetime]: ...


def closed_only(df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    """Retire la derniere bougie (en formation) : toutes les confirmations reposent sur des bougies CLOTUREES."""
    if df is None or len(df) < 2:
        return None
    return df.iloc[:-1].reset_index(drop=True)


def check_quality(df: Optional[pd.DataFrame], tf: str, server_now: Optional[datetime], max_gap_bars: int = 8) -> tuple[bool, str]:
    if df is None or len(df) == 0:
        return False, "aucune donnee"
    if df[["open", "high", "low", "close"]].isna().any().any():
        return False, "valeurs manquantes"
    if (df["high"] < df["low"]).any():
        return False, "bougies incoherentes (high<low)"
    if not df["time"].is_monotonic_increasing:
        return False, "temps non monotone"
    minutes = TF_MINUTES[tf]
    if server_now is not None and tf in ("M1", "M5"):  # les TF superieurs ont des trous legitimes (week-end, ouverture du lundi)
        age_min = (pd.Timestamp(server_now) - pd.Timestamp(df["time"].iloc[-1])).total_seconds() / 60.0
        # fraicheur : derniere bougie cloturee ne doit pas avoir plus de ~ 2 periodes + marge
        limit = max(2 * minutes + 5, 15) if minutes < 1440 else 3 * 1440
        if age_min > limit:
            return False, f"donnees perimees ({age_min:.0f} min)"
    return True, "ok"


def to_server_naive(ts: pd.Timestamp) -> str:
    return pd.Timestamp(ts).strftime("%Y-%m-%dT%H:%M:%S")


def epoch(ts) -> int:
    return int(pd.Timestamp(ts).as_unit("ns").value // 10**9)  # independant de la resolution (pandas 3 : secondes)
