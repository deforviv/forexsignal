"""Modeles de donnees partages entre tous les modules."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from enum import Enum
from typing import Any, Optional

TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"]
TF_MINUTES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240, "D1": 1440}

# Devises reconnues pour la detection des paires Forex (metaux et cryptos exclus par defaut).
CURRENCIES = {"EUR", "USD", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD", "SEK", "NOK", "DKK", "SGD", "HKD", "MXN", "ZAR", "TRY", "PLN", "CZK", "HUF"}
MAJOR_CURRENCIES = {"EUR", "USD", "GBP", "JPY", "CHF", "AUD", "NZD", "CAD"}


def json_default(o: Any):
    """Convertit les types numpy/pandas en types JSON natifs."""
    if hasattr(o, "item"):
        return o.item()
    if hasattr(o, "isoformat"):
        return o.isoformat()
    return str(o)


class Status(str, Enum):
    PENDING = "EN ATTENTE"
    ENTRY_REACHED = "ENTRÉE ATTEINTE"
    ACTIVE = "POSITION ACTIVE"
    TP = "TP ATTEINT"
    SL = "SL ATTEINT"
    INVALIDATED = "SIGNAL INVALIDÉ"
    EXPIRED = "SIGNAL EXPIRÉ"
    CANCELLED = "ANNULÉ"


OPEN_STATUSES = {Status.PENDING.value, Status.ENTRY_REACHED.value, Status.ACTIVE.value}
FINAL_STATUSES = {Status.TP.value, Status.SL.value, Status.INVALIDATED.value, Status.EXPIRED.value, Status.CANCELLED.value}


@dataclass
class SymbolSpec:
    name: str
    pair: str  # ex: EURUSD (sans prefixe/suffixe broker)
    digits: int
    point: float
    tick_size: float
    tick_value: float = 0.0
    contract_size: float = 100000.0
    stops_level: int = 0
    path: str = ""


@dataclass
class Signal:
    id: str
    symbol: str
    direction: str  # BUY | SELL
    entry_type: str  # MARKET | ZONE | CONDITIONAL
    entry: float
    sl: float
    tp: float
    tps: list = field(default_factory=list)
    rr: float = 0.0
    score: float = 0.0
    timeframes: list = field(default_factory=list)
    strategies: list = field(default_factory=list)
    rationale: str = ""
    invalidation: str = ""
    status: str = Status.PENDING.value
    created_at: str = ""  # horloge locale UTC ISO
    created_bar: str = ""  # derniere bougie M1 cloturee (heure serveur broker) ISO
    expires_at: str = ""  # expiration en heure serveur broker ISO
    triggered_at: str = ""
    closed_at: str = ""
    fill_price: Optional[float] = None
    exit_price: Optional[float] = None
    result_points: Optional[float] = None
    result_r: Optional[float] = None
    outcome_note: str = ""
    before_shot: str = ""
    after_shot: str = ""
    documented: bool = False
    execution: str = "VIRTUEL"  # VIRTUEL | POSITION COMPTE DETECTEE
    spread_points: float = 0.0
    point: float = 0.0
    digits: int = 5
    chart_tf: str = "M15"
    analysis: dict = field(default_factory=dict)

    def to_row(self) -> dict:
        d = asdict(self)
        for k in ("tps", "timeframes", "strategies", "analysis"):
            d[k] = json.dumps(d[k], ensure_ascii=False, default=json_default)
        d["documented"] = int(self.documented)
        return d

    @classmethod
    def from_row(cls, row: Any) -> "Signal":
        d = dict(row)
        names = {f.name for f in fields(cls)}
        d = {k: v for k, v in d.items() if k in names}
        for k in ("tps", "timeframes", "strategies", "analysis"):
            v = d.get(k)
            d[k] = json.loads(v) if isinstance(v, str) and v else ([] if k != "analysis" else {})
        d["documented"] = bool(d.get("documented"))
        return cls(**d)

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES

    @property
    def sign(self) -> int:
        return 1 if self.direction == "BUY" else -1
