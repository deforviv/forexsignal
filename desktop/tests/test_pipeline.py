"""Tests d'integration sur donnees SYNTHETIQUES (plomberie uniquement : aucune donnee de marche reelle n'est simulee comme telle)."""
import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from fsi.broker import detect_broker
from fsi.config import Paths, Settings
from fsi.database import Database
from fsi.market_scanner import MarketScanner
from fsi.models import Signal
from fsi.mt5_chart_manager import ChartBridge
from fsi.risk_engine import rr_ratio
from fsi.screenshot_manager import ScreenshotManager
from fsi.trade_monitor import TradeMonitor

from synth import FakeProvider, fake_ea


@pytest.fixture(scope="module")
def provider():
    return FakeProvider(("EURUSD", "GBPUSD"), n=160000, suffix="c")  # suffixe « c » = compte JustMarkets Standard Cent


def make_env(tmp_path, provider, threshold=0.0):
    paths = Paths(tmp_path / "home")
    db = Database(paths.db_file, paths.backups)
    s = Settings()
    s.publish_threshold = threshold
    s.cooldown_hours = 0
    mon = TradeMonitor(db, provider, s, paths)
    return paths, db, s, mon, MarketScanner(provider, db, s, mon)


def test_full_cycle_publishes_valid_signals_and_persists(tmp_path, provider):
    paths, db, s, mon, scanner = make_env(tmp_path, provider)
    published = []
    for cur in range(100000, 159000, 330):
        provider.cursor = cur
        stats = scanner.run_cycle()
        published += stats["new"]
        if published:
            break
    assert published, "aucun candidat sur les donnees synthetiques : le pipeline serait bloque"
    sig = published[0]
    assert sig.symbol.endswith("c")  # suffixe broker conserve
    assert sig.rr >= 2.0 and abs(rr_ratio(sig.direction, sig.entry, sig.sl, sig.tp) - sig.rr) < 0.02
    if sig.direction == "BUY":
        assert sig.sl < sig.entry < sig.tp
    else:
        assert sig.tp < sig.entry < sig.sl
    assert sig.analysis["draw"] and all(o["key"] for o in sig.analysis["draw"])
    assert sum(sig.analysis["score"]["detail"].values()) == pytest.approx(sig.score, abs=0.2)
    reloaded = db.get_signal(sig.id)
    assert reloaded.entry == sig.entry and reloaded.analysis["sim"]["last_time"]
    assert (paths.active / f"{sig.id}.json").exists()
    assert db.count("errors") == 0
    json.dumps(reloaded.analysis)  # jamais de type numpy non serialisable


def test_monitor_advances_without_error_and_moves_snapshot_when_closed(tmp_path, provider):
    paths, db, s, mon, scanner = make_env(tmp_path, provider)
    for cur in range(100000, 159000, 330):
        provider.cursor = cur
        if scanner.run_cycle()["new"]:
            break
    sid = db.open_signals()[0].id
    provider.cursor = 159990
    for _ in range(3):
        mon.check_all()
    sig = db.get_signal(sid)
    assert db.count("errors") == 0
    if not sig.is_open:
        assert (paths.completed / f"{sid}.json").exists() and not (paths.active / f"{sid}.json").exists()


def test_scanner_respects_duplicate_and_exposure_limits(tmp_path, provider):
    paths, db, s, mon, scanner = make_env(tmp_path, provider)
    s.cooldown_hours = 3
    for cur in range(100000, 159000, 330):
        provider.cursor = cur
        scanner.run_cycle()
    per_symbol = {}
    for sg in db.open_signals():
        per_symbol[sg.symbol] = per_symbol.get(sg.symbol, 0) + 1
    assert all(v == 1 for v in per_symbol.values())  # jamais deux signaux ouverts sur un meme symbole


def test_settings_object_not_mutated_by_threshold_default(tmp_path, provider):
    _, _, s, _, scanner = make_env(tmp_path, provider, threshold=85.0)
    provider.cursor = 150000
    scanner.run_cycle()
    assert s.publish_threshold == 85.0


def test_justmarkets_detection():
    names = ["EURUSDc", "GBPUSDc", "USDJPYc"]
    b = detect_broker({"server": "JustMarkets-Live2"}, names)
    assert b["name"] == "JustMarkets" and b["suffix"] == "c" and "Cent" in b["account_kind"] and not b["demo"]
    assert detect_broker({"server": "JustMarkets-Demo"}, ["EURUSD"])["demo"]
    assert detect_broker({"server": "Other-Live"}, ["EURUSD"])["name"] == "Autre broker"


# --- Pont EA : faux EA qui respecte le protocole fichier -------------------------------------------------
class FakeConn:
    def __init__(self, root: Path):
        self.root = root

    def terminal_info(self):
        return {"common_path": str(self.root / "common"), "data_path": str(self.root / "data")}


def test_bridge_screenshots_before_and_after_with_fake_ea(tmp_path):
    paths = Paths(tmp_path / "home")
    db = Database(paths.db_file, paths.backups)
    s = Settings()
    s.bridge_timeout_seconds = 5
    stop = threading.Event()
    th = threading.Thread(target=fake_ea, args=(tmp_path, stop), daemon=True)
    th.start()
    time.sleep(0.3)
    sig = Signal("EURUSD-1", "EURUSD", "BUY", "ZONE", 1.1, 1.09, 1.12, point=0.00001,
                 analysis={"draw": [{"kind": "HLINE", "key": "sl", "t1": "2025-01-01 00:00", "p1": 1.09, "t2": "2025-01-02 00:00",
                                     "p2": 1.09, "color": "F85149", "label": "SL"}]})
    db.save_signal(sig)
    bridge = ChartBridge(FakeConn(tmp_path), s)
    assert bridge.ea_alive() and bridge.ping()
    shots = ScreenshotManager(bridge, db, s, paths)
    assert shots.capture(sig, "before") and Path(sig.before_shot).exists() and sig.documented
    sig.status, sig.exit_price, sig.result_r = "TP ATTEINT", 1.12, 2.0
    sig.analysis["sim"] = {"trigger_time": "2025-01-01 01:00", "exit_time": "2025-01-01 05:00"}
    sig.fill_price = 1.1
    assert shots.capture(sig, "after") and Path(sig.after_shot).exists()
    stop.set()
    th.join(1)


def test_capture_failure_marks_signal_incomplete(tmp_path):
    paths = Paths(tmp_path / "home")
    db = Database(paths.db_file, paths.backups)
    s = Settings()
    s.bridge_timeout_seconds = 2
    bridge = ChartBridge(FakeConn(tmp_path), s)  # aucun EA : pas de heartbeat
    shots = ScreenshotManager(bridge, db, s, paths)
    sig = Signal("EURUSD-2", "EURUSD", "SELL", "ZONE", 1.1, 1.11, 1.08)
    db.save_signal(sig)
    assert shots.capture(sig, "before") is False
    assert not sig.documented and not sig.before_shot
    assert any("ÉCHOUÉE" in t for _, t in db.events(sig.id))


def test_pipeline_with_second_resolution_timestamps_like_mt5_on_pandas3(tmp_path):
    """MetaTrader5 fournit des epoch en secondes : pandas 3 produit alors datetime64[s] (et non [ns])."""
    fp = FakeProvider(("EURUSD",), n=160000)
    base_rates = fp.rates

    def rates_s(sym, tf, count):
        df = base_rates(sym, tf, count).copy()
        df["time"] = df["time"].astype("datetime64[s]")
        return df

    fp.rates = rates_s
    fp.rates_range_orig = fp.rates_range

    def rr(sym, tf, a, b):
        df = fp.rates_range_orig(sym, tf, a, b).copy()
        df["time"] = df["time"].astype("datetime64[s]")
        return df

    fp.rates_range = rr
    paths, db, s, mon, scanner = make_env(tmp_path, fp)
    n = 0
    for cur in range(100000, 159000, 330):
        fp.cursor = cur
        n += len(scanner.run_cycle()["new"])
        mon.check_all()
    assert n >= 1 and db.count("errors") == 0
    from fsi.market_data import epoch
    assert epoch("2025-01-01") == 1735689600
    assert epoch(__import__("pandas").Timestamp("2025-01-01").as_unit("s")) == 1735689600


def test_bridge_timeout_messages_are_specific(tmp_path):
    """EA vivant (heartbeat) mais : (1) ne lit jamais la commande, (2) lit sans repondre -> messages differents et actionnables."""
    s = Settings()
    s.bridge_timeout_seconds = 1.5
    common = tmp_path / "common" / "Files" / "FSI"
    common.mkdir(parents=True)
    hb = common / "heartbeat.txt"
    hb.write_text("ok|1.10|0|seen=3|last=DRAW EURUSD M15 -> OK")
    bridge = ChartBridge(FakeConn(tmp_path), s)
    ok, msg = bridge.send(["CMD=PING", "ID=x"])
    assert not ok and "ne lit pas les commandes" in msg and "1.10" in msg and "reinstallez" in msg.lower()
    assert not (common / "cmd" / "inbox.cmd").exists()  # pas de commande orpheline

    stop = threading.Event()

    def eat_only():  # lit et supprime la commande sans repondre
        while not stop.is_set():
            hb.write_text("ok|1.20|0|seen=1|last=-")
            f = common / "cmd" / "inbox.cmd"
            if f.exists():
                f.unlink()
            time.sleep(0.05)

    th = threading.Thread(target=eat_only, daemon=True)
    th.start()
    time.sleep(0.2)
    ok, msg = bridge.send(["CMD=PING", "ID=x"])
    stop.set()
    assert not ok and "n'a pas repondu" in msg


def test_commands_are_serialized_through_single_mailbox(tmp_path):
    s = Settings()
    s.bridge_timeout_seconds = 10
    stop = threading.Event()
    th = threading.Thread(target=fake_ea, args=(tmp_path, stop), daemon=True)
    th.start()
    time.sleep(0.3)
    bridge = ChartBridge(FakeConn(tmp_path), s)
    results = []
    ts = [threading.Thread(target=lambda: results.append(bridge.send(["CMD=PING", "ID=p"])[0])) for _ in range(4)]
    [t.start() for t in ts]
    [t.join(20) for t in ts]
    stop.set()
    assert results == [True] * 4
