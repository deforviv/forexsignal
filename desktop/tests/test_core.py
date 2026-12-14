from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from fsi.config import Paths
from fsi.database import Database
from fsi.models import Signal, SymbolSpec
from fsi.mt5_chart_manager import build_obj_line
from fsi.mt5_connector import parse_forex_symbol
from fsi.price_action import find_swings, market_structure
from fsi.risk_engine import round_to_tick, validate_levels
from fsi.smart_money import fair_value_gaps
from fsi.technical_analysis import add_indicators
from fsi.trade_monitor import new_state, simulate


def bars(values, spread=10, start="2025-01-01"):
    values = np.asarray(values, float)
    return pd.DataFrame(
        {
            "time": pd.date_range(start, periods=len(values), freq="min"),
            "open": values,
            "high": values + 0.0005,
            "low": values - 0.0005,
            "close": values + np.where(np.arange(len(values)) % 2, -0.0001, 0.0001),
            "tick_volume": np.arange(len(values)) + 100,
            "spread": spread,
            "real_volume": 0,
        }
    )


def test_symbol_parser_excludes_metals_crypto_and_accepts_suffixes():
    assert parse_forex_symbol("EURUSD") == "EURUSD"
    assert parse_forex_symbol("m.EURUSD.pro") == "EURUSD"
    assert parse_forex_symbol("GBPJPYi") == "GBPJPY"
    assert parse_forex_symbol("XAUUSD") is None
    assert parse_forex_symbol("BTCUSD") is None


def test_indicators_do_not_modify_source_and_have_expected_columns():
    d = bars(np.linspace(1.05, 1.15, 250))
    original = list(d.columns)
    out = add_indicators(d)
    assert list(d.columns) == original
    assert {"ema20", "ema200", "rsi", "macd_hist", "adx", "atr", "bb_up", "vwap"} <= set(out.columns)
    assert out["ema20"].iloc[-1] > out["ema200"].iloc[-1]
    assert out["rsi"].iloc[-1] > 50


def test_swings_are_confirmed_and_structure_bullish():
    vals = [1, 2, 3, 2, 1.5, 2.5, 4, 3, 2, 3.5, 5, 4]
    d = bars(np.array(vals) / 100 + 1)
    sw = find_swings(d, 1, 1)
    st = market_structure(sw)
    assert len(sw) >= 4
    assert st["last_high"].price > 1


def test_fvg_detected_and_price_rounding():
    d = bars([1.0000, 1.0002, 1.0020, 1.0022, 1.0024])
    d.loc[0, "high"] = 1.0003
    d.loc[2, "low"] = 1.0015
    gaps = fair_value_gaps(d, 0.001)
    assert any(z.direction == 1 and z.low == 1.0003 for z in gaps)
    spec = SymbolSpec("EURUSD", "EURUSD", 5, 0.00001, 0.00001)
    assert round_to_tick(1.123456, spec) == 1.12346
    assert validate_levels("BUY", 1.1, 1.09, 1.12, spec, 10, 0.006, 2)[0]


def test_database_persists_signal_and_events(tmp_path):
    p = Paths(tmp_path / "home")
    db = Database(p.db_file, p.backups)
    s = Signal("id1", "EURUSD", "BUY", "ZONE", 1.1, 1.09, 1.12, created_at="2025-01-01T00:00:00")
    db.save_signal(s)
    db.add_event(s.id, "créé")
    assert db.get_signal("id1").entry == 1.1
    assert db.events("id1")[0][1] == "créé"
    backup = db.backup()
    assert backup.exists()
    db.close()
    db2 = Database(p.db_file, p.backups)
    assert db2.get_signal("id1").symbol == "EURUSD"
    db2.close()


def test_pending_buy_requires_entry_before_tp():
    d = pd.DataFrame(
        {
            "time": pd.date_range("2025-01-01", periods=2, freq="min"),
            "open": [1.11, 1.12],
            "high": [1.12, 1.13],
            "low": [1.105, 1.115],  # entry 1.10 jamais atteinte
            "close": [1.115, 1.125],
            "spread": [10, 10],
        }
    )
    st = new_state("2024-12-31T23:59:00", False, 1.10, "BUY", 0.00001, 0)
    out = simulate("BUY", "ZONE", 1.10, 1.09, 1.12, 0.00001, d, st)
    assert out["outcome"] == "INVALIDATED"
    assert not out["triggered"]


def test_entry_then_sl_and_tp_same_m1_is_indeterminate():
    d = pd.DataFrame(
        {
            "time": [pd.Timestamp("2025-01-01 00:00")],
            "open": [1.101],
            "high": [1.121],
            "low": [1.089],
            "close": [1.11],
            "spread": [10],
        }
    )
    st = new_state("2024-12-31T23:59:00", False, 1.10, "BUY", 0.00001, 0)
    out = simulate("BUY", "ZONE", 1.10, 1.09, 1.12, 0.00001, d, st)
    assert out["outcome"] == "INDETERMINATE"


def test_market_buy_wins_only_after_real_entry():
    d = pd.DataFrame(
        {
            "time": pd.date_range("2025-01-01", periods=2, freq="min"),
            "open": [1.101, 1.115],
            "high": [1.11, 1.121],
            "low": [1.10, 1.114],
            "close": [1.105, 1.12],
            "spread": [10, 10],
        }
    )
    st = new_state("2024-12-31T23:59:00", True, 1.101, "BUY", 0.00001, 0)
    out = simulate("BUY", "MARKET", 1.101, 1.09, 1.12, 0.00001, d, st)
    assert out["outcome"] == "TP"
    assert out["fill"] == 1.101


def test_bridge_line_has_bgr_and_epoch():
    line = build_obj_line(
        {"kind": "HLINE", "key": "sl", "t1": "2025-01-01", "p1": 1.0, "t2": "2025-01-02", "p2": 1.0, "color": "FF0000", "label": "SL"}
    )
    assert line.startswith("OBJ=HLINE|sl|")
    assert "|255|SL" in line  # rouge RGB devient clrRed BGR entier 255 en MQL5
