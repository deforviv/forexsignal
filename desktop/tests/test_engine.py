import queue
import threading
import time

from fsi.config import Paths, Settings
from fsi.database import Database
from fsi.engine import Engine
from fsi.market_scanner import MarketScanner
from fsi.trade_monitor import TradeMonitor

from synth import FakeProvider, fake_ea


def build(tmp_path, **settings):
    paths = Paths(tmp_path / "home")
    db = Database(paths.db_file, paths.backups)
    s = Settings()
    s.publish_threshold = 0.0
    s.scan_pause_seconds = 1.0
    s.bridge_timeout_seconds = 5
    for k, v in settings.items():
        setattr(s, k, v)
    fp = FakeProvider(("EURUSD", "GBPUSD"), n=160000, suffix="c")
    fp.terminal_info = lambda: {"common_path": str(tmp_path / "common"), "data_path": str(tmp_path / "data")}
    # curseur ou un signal existe (selection par le moteur lui-meme, pas par un jeu de donnees force)
    probe = MarketScanner(fp, db, Settings(publish_threshold=0.0, cooldown_hours=0), TradeMonitor(db, fp, s, paths))
    for cur in range(100000, 159000, 330):
        fp.cursor = cur
        if probe.run_cycle()["new"]:
            break
    for sg in db.open_signals():
        sg.status = "ANNULÉ"
        db.save_signal(sg)
    e = Engine(paths, s, db)
    e.conn = e.bridge.conn = e.monitor.provider = e.scanner.provider = fp
    return e, db, fp


def test_engine_scans_continuously_without_five_minute_wait(tmp_path):
    e, db, fp = build(tmp_path)
    calls = []
    orig = e.scanner.run_cycle
    e.scanner.run_cycle = lambda: (calls.append(time.time()), orig())[1]
    e.start()
    deadline = time.time() + 40
    while time.time() < deadline and len(calls) < 3:
        time.sleep(0.2)
    t0 = time.time()
    e.stop()
    assert len(calls) >= 3, "le moteur doit enchainer les analyses sans attendre 5 minutes"
    assert calls[2] - calls[0] < 30
    assert time.time() - t0 < 15
    db.close()


def test_new_signal_is_visible_immediately_and_drawn_even_if_screenshots_disabled(tmp_path):
    e, db, fp = build(tmp_path, screenshots_enabled=False, cooldown_hours=0)
    stop = threading.Event()
    th = threading.Thread(target=fake_ea, args=(tmp_path, stop), daemon=True)
    th.start()
    time.sleep(0.3)
    e.start()
    deadline = time.time() + 60
    sig = None
    while time.time() < deadline:
        opens = db.open_signals()
        if opens and opens[0].analysis.get("drawn"):
            sig = opens[0]
            break
        time.sleep(0.3)
    e.stop()
    stop.set()
    assert sig is not None, "signal publie mais aucun trace envoye a MT5"
    assert not sig.before_shot  # captures desactivees : pas de PNG, mais les traces sont partis
    assert any("Tracés" in t for _, t in db.events(sig.id))
    db.close()


def test_draw_test_button_roundtrip_with_ea_and_without(tmp_path):
    e, db, fp = build(tmp_path)
    ok, msg = e._draw_test()
    assert not ok and "FSI_Bridge" in msg  # EA absent : message d'aide explicite
    stop = threading.Event()
    th = threading.Thread(target=fake_ea, args=(tmp_path, stop), daemon=True)
    th.start()
    time.sleep(0.3)
    ok, msg = e._draw_test()
    stop.set()
    assert ok and "FSI_FSI-TEST_" in msg
    db.close()
