"""Connecteur MetaTrader 5 (lecture seule) : detection, connexion, reconnexion, symboles, bougies, ticks.

Aucun identifiant de compte n'est demande ni stocke : mt5.initialize() sans login se rattache au
terminal DEJA OUVERT et deja connecte a son broker. L'API Python MT5 n'est pas thread-safe : tous
les appels passent par un verrou unique.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import pandas as pd

from .models import CURRENCIES, MAJOR_CURRENCIES, SymbolSpec, TF_MINUTES

log = logging.getLogger("fsi.mt5")

try:  # la bibliotheque officielle n'existe que sous Windows
    import MetaTrader5 as mt5  # type: ignore
except Exception:  # noqa: BLE001
    mt5 = None


def mt5_available() -> bool:
    return mt5 is not None


def find_terminals() -> list[str]:
    """Cherche terminal64.exe : processus ouverts, dossiers standards, MetaQuotes\\Terminal."""
    found: list[str] = []
    for base in filter(None, [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")]):
        try:
            for p in Path(base).glob("*"):
                exe = p / "terminal64.exe"
                if exe.exists():
                    found.append(str(exe))
        except OSError:
            continue
    try:  # terminaux en cours d'execution (WMI via tasklist/wmic indisponible => psutil optionnel)
        import psutil  # type: ignore
        for pr in psutil.process_iter(["name", "exe"]):
            if (pr.info.get("name") or "").lower() == "terminal64.exe" and pr.info.get("exe"):
                found.insert(0, pr.info["exe"])
    except Exception:  # noqa: BLE001
        pass
    seen, out = set(), []
    for f in found:
        if f.lower() not in seen:
            seen.add(f.lower())
            out.append(f)
    return out


def parse_forex_symbol(name: str, include_exotics: bool = False) -> Optional[str]:
    """Retrouve la paire (ex: 'EURUSD') dans un nom broker ('m.EURUSD.pro', 'EURUSDm', 'EURUSD#'...)."""
    pool = CURRENCIES if include_exotics else MAJOR_CURRENCIES
    up = name.upper()
    for i in range(len(up) - 5):
        a, b = up[i:i + 3], up[i + 3:i + 6]
        if a in pool and b in pool and a != b:
            pre, suf = up[:i], up[i + 6:]
            # prefixe/suffixe broker : <= 6 caracteres (ex: "m.", ".pro", "#", "_i")
            if len(pre) <= 6 and len(suf) <= 6:
                return a + b
    return None


_TF = {}
if mt5 is not None:
    _TF = {"M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5, "M15": mt5.TIMEFRAME_M15, "M30": mt5.TIMEFRAME_M30,
           "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4, "D1": mt5.TIMEFRAME_D1}


class MT5Connector:
    def __init__(self, terminal_path: str = ""):
        self.terminal_path = terminal_path
        self._lock = threading.RLock()
        self._connected = False
        self._last_error = ""
        self._offset: Optional[timedelta] = None  # heure serveur - UTC
        self._specs: dict[str, SymbolSpec] = {}

    # --- connexion ---------------------------------------------------------
    @property
    def last_error(self) -> str:
        return self._last_error

    def connect(self) -> bool:
        if mt5 is None:
            self._last_error = "Bibliotheque MetaTrader5 absente (installer 'pip install MetaTrader5' sous Windows)"
            return False
        with self._lock:
            try:
                try:
                    mt5.shutdown()
                except Exception:  # noqa: BLE001
                    pass
                kwargs = {"path": self.terminal_path} if self.terminal_path else {}
                ok = mt5.initialize(**kwargs)
                if not ok and not self.terminal_path:
                    for exe in find_terminals():  # essaie les terminaux detectes un par un
                        if mt5.initialize(path=exe):
                            ok = True
                            break
                if not ok:
                    self._last_error = f"initialize() a echoue : {mt5.last_error()} - ouvrez MetaTrader 5 puis reessayez"
                    self._connected = False
                    return False
                ti = mt5.terminal_info()
                if ti is None or not ti.connected:
                    self._last_error = "Terminal MT5 ouvert mais non connecte au serveur du broker"
                    self._connected = False
                    return False
                self._connected = True
                self._last_error = ""
                self._specs.clear()
                log.info("Connecte a MT5 : %s", ti.path)
                return True
            except Exception as e:  # noqa: BLE001
                self._last_error = f"erreur de connexion : {e}"
                self._connected = False
                return False

    def ensure_connected(self) -> bool:
        """Verifie la connexion et tente la reconnexion (appelee a chaque cycle)."""
        if mt5 is None:
            return False
        with self._lock:
            try:
                ti = mt5.terminal_info() if self._connected else None
                if ti is not None and ti.connected:
                    return True
            except Exception:  # noqa: BLE001
                pass
            return self.connect()

    def shutdown(self) -> None:
        if mt5 is not None:
            with self._lock:
                try:
                    mt5.shutdown()
                finally:
                    self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    def terminal_info(self) -> dict:
        with self._lock:
            ti = mt5.terminal_info() if mt5 and self._connected else None
        if ti is None:
            return {}
        return {"path": ti.path, "data_path": ti.data_path, "common_path": ti.commondata_path, "name": ti.name,
                "connected": ti.connected, "trade_allowed": ti.trade_allowed, "build": ti.build}

    def account_info(self) -> dict:
        """Lecture seule, sans mot de passe : login, serveur, devise, levier uniquement."""
        with self._lock:
            ai = mt5.account_info() if mt5 and self._connected else None
        if ai is None:
            return {}
        return {"login": ai.login, "server": ai.server, "currency": ai.currency, "leverage": ai.leverage, "name": ai.name,
                "trade_mode": ai.trade_mode}

    # --- symboles ----------------------------------------------------------
    def symbols(self, include_exotics: bool = False, excluded: Optional[list] = None) -> list[SymbolSpec]:
        excluded_u = {e.upper() for e in (excluded or [])}
        with self._lock:
            infos = mt5.symbols_get() if mt5 and self._connected else None
        if not infos:
            return []
        best: dict[str, tuple[int, SymbolSpec]] = {}
        for si in infos:
            path = (si.path or "").lower()
            if any(x in path for x in ("crypto", "metal", "indices", "stock", "cfd", "energy", "commod")):
                continue
            pair = parse_forex_symbol(si.name, include_exotics)
            if not pair or si.name.upper() in excluded_u or pair in excluded_u:
                continue
            if si.trade_mode == getattr(mt5, "SYMBOL_TRADE_MODE_DISABLED", 0):
                continue
            spec = SymbolSpec(name=si.name, pair=pair, digits=si.digits, point=si.point,
                              tick_size=si.trade_tick_size or si.point, tick_value=si.trade_tick_value,
                              contract_size=si.trade_contract_size, stops_level=si.trade_stops_level, path=si.path)
            # Priorite : symbole visible dans Market Watch, puis nom le plus proche de la paire nue.
            rank = (0 if si.visible else 10) + abs(len(si.name) - 6)
            if pair not in best or rank < best[pair][0]:
                best[pair] = (rank, spec)
        self._specs = {v[1].name: v[1] for v in best.values()}
        return sorted(self._specs.values(), key=lambda s: s.pair)

    def ensure_visible(self, symbol: str) -> bool:
        with self._lock:
            si = mt5.symbol_info(symbol) if mt5 else None
            if si is None:
                return False
            return True if si.visible else bool(mt5.symbol_select(symbol, True))

    # --- donnees -----------------------------------------------------------
    @staticmethod
    def _to_df(arr) -> Optional[pd.DataFrame]:
        if arr is None or len(arr) == 0:
            return None
        df = pd.DataFrame(arr)
        df["time"] = pd.to_datetime(df["time"], unit="s")
        return df[["time", "open", "high", "low", "close", "tick_volume", "spread", "real_volume"]]

    def rates(self, symbol: str, tf: str, count: int) -> Optional[pd.DataFrame]:
        with self._lock:
            if not (mt5 and self._connected):
                return None
            arr = mt5.copy_rates_from_pos(symbol, _TF[tf], 0, count)
        return self._to_df(arr)

    def rates_range(self, symbol: str, tf: str, start: datetime, end: datetime) -> Optional[pd.DataFrame]:
        with self._lock:
            if not (mt5 and self._connected):
                return None
            arr = mt5.copy_rates_range(symbol, _TF[tf], start, end)
        return self._to_df(arr)

    def tick(self, symbol: str) -> Optional[dict]:
        with self._lock:
            t = mt5.symbol_info_tick(symbol) if mt5 and self._connected else None
        if t is None or t.bid <= 0 or t.ask <= 0:
            return None
        return {"bid": t.bid, "ask": t.ask, "time": datetime.utcfromtimestamp(t.time)}  # heure serveur (naive)

    def server_now(self) -> Optional[datetime]:
        """Heure serveur estimee = dernier tick le plus recent des symboles de reference (None si marche ferme/indisponible)."""
        best = None
        for name in list(self._specs)[:6] or []:
            t = self.tick(name)
            if t and (best is None or t["time"] > best):
                best = t["time"]
        return best

    def market_open(self, max_age_min: float = 15.0) -> bool:
        """Marche considere ouvert si un tick recent existe : on compare au tick le plus recent, pas a l'horloge du PC."""
        ticks = [t["time"] for t in (self.tick(n) for n in list(self._specs)[:8]) if t]
        if not ticks:
            return False
        newest = max(ticks)
        if self._offset is None:  # estime l'ecart serveur/UTC arrondi a la demi-heure
            diff = (newest - datetime.utcnow()).total_seconds()
            self._offset = timedelta(seconds=round(diff / 1800) * 1800)
        local_server = datetime.utcnow() + self._offset
        return (local_server - newest).total_seconds() / 60.0 <= max_age_min

    def positions(self) -> list[dict]:
        """Positions reelles du compte (LECTURE SEULE) pour distinguer signal virtuel / execution reelle."""
        with self._lock:
            ps = mt5.positions_get() if mt5 and self._connected else None
        if not ps:
            return []
        return [{"symbol": p.symbol, "type": "BUY" if p.type == 0 else "SELL", "price_open": p.price_open, "sl": p.sl, "tp": p.tp} for p in ps]
