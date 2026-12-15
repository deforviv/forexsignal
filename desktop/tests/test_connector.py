"""Le module MetaTrader5 (Windows uniquement) est remplace par un double qui enregistre les appels."""
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np

import fsi.mt5_connector as mc


class FakeMT5:
    TIMEFRAME_M1 = 1
    TIMEFRAME_M5 = 5
    SYMBOL_TRADE_MODE_DISABLED = 0

    def __init__(self):
        self.calls = []
        self.t = 1_700_000_000
        self.live = True
        self.names = ["EURUSDc", "GBPUSDc", "XAUUSDc", "BTCUSDc", "USDJPYc"]

    def symbols_get(self):
        return [SimpleNamespace(name=n, path="Forex\\" + n, digits=5, point=1e-5, trade_tick_size=1e-5, trade_tick_value=1.0,
                                trade_contract_size=100000, trade_stops_level=0, trade_mode=4, visible=True) for n in self.names]

    def symbol_info_tick(self, name):
        if self.live:
            self.t += 7200 if False else 1  # le temps avance : flux vivant
        return SimpleNamespace(bid=1.1, ask=1.1001, time=self.t)

    def copy_rates_range(self, symbol, tf, start, end):
        self.calls.append((start, end))
        return np.array([], dtype=[("time", "i8")])


def make(monkeypatch, fake):
    monkeypatch.setattr(mc, "mt5", fake)
    monkeypatch.setattr(mc.time, "sleep", lambda s: None)
    c = mc.MT5Connector()
    c._connected = True
    return c


def test_symbols_keep_only_forex_and_suffix(monkeypatch):
    c = make(monkeypatch, FakeMT5())
    assert [s.name for s in c.symbols()] == ["EURUSDc", "GBPUSDc", "USDJPYc"]


def test_rates_range_always_sends_utc_aware_datetimes(monkeypatch):
    f = FakeMT5()
    c = make(monkeypatch, f)
    c.rates_range("EURUSDc", "M1", datetime(2025, 1, 1), datetime(2025, 1, 2))
    assert all(d.tzinfo is timezone.utc for d in f.calls[0])


def test_market_open_works_on_first_cycle_before_symbols_and_detects_frozen_feed(monkeypatch):
    f = FakeMT5()
    f.t = int(datetime.now(timezone.utc).timestamp()) + 3 * 3600  # serveur UTC+3 (JustMarkets en ete)
    c = make(monkeypatch, f)
    assert c._specs == {}
    assert c.market_open() is True  # le symbole de reference est decouvert automatiquement
    assert round(c._offset.total_seconds() / 3600) == 3
    # week-end : flux fige depuis 40 h, offset deja connu
    f.live = False
    f.t -= 40 * 3600
    assert c.market_open() is False


def test_frozen_feed_never_calibrates(monkeypatch):
    f = FakeMT5()
    f.live = False
    f.t = int(datetime.now(timezone.utc).timestamp()) - 40 * 3600
    c = make(monkeypatch, f)
    assert c.market_open() is False and c._offset is None


def test_ensure_installed_copies_ea_once(tmp_path):
    from fsi.ea_installer import ensure_installed

    class Conn:
        def terminal_info(self):
            return {"data_path": str(tmp_path / "data"), "path": str(tmp_path / "nowhere")}

    ok, msg = ensure_installed(Conn())
    dest = tmp_path / "data" / "MQL5" / "Experts" / "ForexSignalIntelligence" / "FSI_Bridge.mq5"
    assert ok and dest.exists() and "compilez" in msg.lower()  # sans MetaEditor : copie + consigne manuelle
    dest.with_suffix(".ex5").write_bytes(b"x")  # compile
    ok, msg = ensure_installed(Conn())
    assert ok and "à jour" in msg
