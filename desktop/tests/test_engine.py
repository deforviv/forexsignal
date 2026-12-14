import queue
import time

from fsi.config import Paths, Settings
from fsi.database import Database
from fsi.engine import Engine

from synth import FakeProvider


def test_engine_threads_run_a_cycle_publish_and_stop_cleanly(tmp_path):
    paths = Paths(tmp_path / "home")
    db = Database(paths.db_file, paths.backups)
    s = Settings()
    s.publish_threshold = 0.0
    s.screenshots_enabled = True  # pas d'EA : la capture doit echouer proprement sans bloquer
    s.bridge_timeout_seconds = 1
    fp = FakeProvider(("EURUSD", "GBPUSD"), n=160000, suffix="c")
    fp.cursor = 150000
    e = Engine(paths, s, db)
    e.conn = e.bridge.conn = e.monitor.provider = e.scanner.provider = fp
    e.start()
    kinds, deadline = set(), time.time() + 60
    while time.time() < deadline and "cycle" not in kinds:
        try:
            kinds.add(e.events.get(timeout=1)[0])
        except queue.Empty:
            pass
    st = e.get_status()
    assert "cycle" in kinds and st["mt5"] and st["symbols"] == 2 and st["last_cycle"]
    t0 = time.time()
    e.stop()
    assert time.time() - t0 < 15  # arret propre
    assert db.count("errors") <= 3  # uniquement d'eventuels echecs de capture (EA absent)
    db.close()
