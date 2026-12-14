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


def _tf(tf: str) -> int:
    return getattr(mt5, "TIMEFRAME_" + tf)


def _as_utc(dt: datetime) -> datetime:
    """Les heures des bougies MT5 sont l'heure SERVEUR encodee comme un epoch UTC : on passe donc des datetimes UTC explicites
    (un datetime naif serait interprete avec le fuseau Windows et decalerait toute la requete)."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


MAJORS_FIRST = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "USDCAD", "USDCHF", "NZDUSD", "EURGBP", "EURJPY", "GBPJPY"]


class MT5Connector:
    def __init__(self, terminal_path: str = ""):
        self.terminal_path = terminal_path
        self._lock = threading.RLock()
        self._connected = False
        self._last_error = ""
        self._offset: Optional[timedelta] = None  # heure serveur - UTC
        self._offset_at = 0.0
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
            arr = mt5.copy_rates_from_pos(symbol, _tf(tf), 0, count)
        return self._to_df(arr)

    def rates_range(self, symbol: str, tf: str, start: datetime, end: datetime) -> Optional[pd.DataFrame]:
        with self._lock:
            if not (mt5 and self._connected):
                return None
            arr = mt5.copy_rates_range(symbol, _tf(tf), _as_utc(start), _as_utc(end))
        return self._to_df(arr)

    def tick(self, symbol: str) -> Optional[dict]:
        with self._lock:
            t = mt5.symbol_info_tick(symbol) if mt5 and self._connected else None
        if t is None or t.bid <= 0 or t.ask <= 0:
            return None
        return {"bid": t.bid, "ask": t.ask, "time": datetime.fromtimestamp(t.time, tz=timezone.utc).replace(tzinfo=None)}  # heure serveur (naive)

    def _probe_names(self) -> list[str]:
        """Symboles de reference les plus liquides (les paires exotiques peuvent ne plus coter de plusieurs minutes)."""
        if not self._specs:
            self.symbols()
        by_pair = {sp.pair: n for n, sp in self._specs.items()}
        names = [by_pair[p] for p in MAJORS_FIRST if p in by_pair]
        names += [n for n in self._specs if n not in names]
        return names[:8]

    def _newest_tick(self) -> Optional[datetime]:
        ticks = [t["time"] for t in (self.tick(n) for n in self._probe_names()) if t]
        return max(ticks) if ticks else None

    def server_now(self) -> Optional[datetime]:
        """Heure serveur estimee = tick le plus recent des paires de reference (None si aucune cotation)."""
        return self._newest_tick()

    def _calibrate_offset(self) -> bool:
        """Mesure l'ecart heure serveur - UTC. N'est valide que si le flux est PROUVE vivant (un tick change pendant la mesure) :
        un tick fige (week-end) donnerait un ecart faux."""
        names = self._probe_names()
        first = {n: self.tick(n) for n in names}
        for _ in range(5):
            time.sleep(1.5)
            for n in names:
                t, f = self.tick(n), first.get(n)
                if t and f and t["time"] > f["time"]:
                    diff = (t["time"] - datetime.utcnow()).total_seconds()
                    off = round(diff / 1800) * 1800
                    if -12 * 3600 <= off <= 14 * 3600:
                        self._offset, self._offset_at = timedelta(seconds=off), time.time()
                        log.info("Decalage serveur MT5 calibre : UTC%+.1f h", off / 3600)
                        return True
        return False

    def market_open(self, max_age_min: float = 15.0) -> bool:
        """Marche ouvert si le dernier tick est recent une fois converti en heure serveur (decalage calibre, re-verifie toutes les 6 h)."""
        newest = self._newest_tick()
        if newest is None:
            return False
        if self._offset is None or time.time() - self._offset_at > 6 * 3600:
            if not self._calibrate_offset() and self._offset is None:
                return False  # flux fige ou illisible : on ne suppose rien
        age_min = (datetime.utcnow() + self._offset - newest).total_seconds() / 60.0
        return -5.0 <= age_min <= max_age_min

    def positions(self) -> list[dict]:
        """Positions reelles du compte (LECTURE SEULE) pour distinguer signal virtuel / execution reelle."""
        with self._lock:
            ps = mt5.positions_get() if mt5 and self._connected else None
        if not ps:
            return []
        return [{"symbol": p.symbol, "type": "BUY" if p.type == 0 else "SELL", "price_open": p.price_open, "sl": p.sl, "tp": p.tp} for p in ps]
