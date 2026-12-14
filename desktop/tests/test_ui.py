import pytest

pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)  # absent ou bibliotheques systeme manquantes (CI Linux)

from PySide6.QtWidgets import QApplication

from fsi.config import Paths, Settings
from fsi.database import Database
from fsi.engine import Engine
from fsi.models import Signal
from fsi.ui import MainWindow, SettingsDialog, SignalDetail


def test_main_window_shows_open_and_history_cards_and_detail(tmp_path):
    app = QApplication.instance() or QApplication([])
    paths = Paths(tmp_path / "home")
    db = Database(paths.db_file, paths.backups)
    s = Settings()
    db.save_signal(Signal("A-1", "EURUSDc", "BUY", "ZONE", 1.1, 1.09, 1.12, rr=2.0, score=88, digits=5, created_at="2025-01-01T10:00:00",
                          rationale="r", invalidation="i", strategies=["Smart Money Concepts"]))
    db.save_signal(Signal("B-1", "GBPUSDc", "SELL", "MARKET", 1.3, 1.31, 1.28, rr=2.0, score=91, digits=5, status="TP ATTEINT",
                          closed_at="2025-01-01T12:00:00", result_r=2.0, created_at="2025-01-01T09:00:00"))
    e = Engine(paths, s, db)
    w = MainWindow(paths, s, db, e)
    assert w.pos_list.count() == 1 and w.hist_list.count() == 1
    assert w.pos_list.itemWidget(w.pos_list.item(0)) is not None
    d = SignalDetail(db.get_signal("A-1"), db, e, w)
    assert "EURUSDc" in d.windowTitle()
    assert SettingsDialog(paths, s, e, w).score.value() == 85
    w.timer.stop()
    db.close()
