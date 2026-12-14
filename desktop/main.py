"""Point d'entrée Windows / CLI de Forex Signal Intelligence."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from fsi.backtesting import BTParams, Backtester
from fsi.config import Paths, load_settings
from fsi.database import Database
from fsi.engine import Engine, diagnostic
from fsi.logs import setup_logging
from fsi.mt5_connector import MT5Connector


def args():
    p = argparse.ArgumentParser(description="Forex Signal Intelligence — assistant d'analyse MT5 en lecture seule")
    p.add_argument("--diagnostic", action="store_true", help="vérifie MT5, les données et le pont MQL5")
    p.add_argument("--backtest", action="store_true", help="lance un backtest historique puis quitte")
    p.add_argument("--start", help="début du backtest YYYY-MM-DD")
    p.add_argument("--end", help="fin du backtest YYYY-MM-DD")
    p.add_argument("--symbols", help="paires séparées par des virgules (ex. EURUSD,GBPUSD)")
    return p.parse_args()


def run_diagnostic(paths, settings) -> int:
    print("\nFOREX SIGNAL INTELLIGENCE — DIAGNOSTIC\n" + "=" * 52)
    result = diagnostic(paths, settings)
    for name, ok, detail in result:
        print(f"[{'OK' if ok else 'ECHEC'}] {name}: {detail}")
    print("\nUn échec sur 'marché ouvert' est normal le week-end. Tous les autres contrôles doivent être OK.")
    return 0 if all(ok for name, ok, detail in result if "marché ouvert" not in name.lower()) else 2


def run_backtest(paths, settings, db, a) -> int:
    if not a.start or not a.end:
        print("--start et --end sont obligatoires (YYYY-MM-DD)")
        return 2
    conn = MT5Connector(settings.terminal_path)
    if not conn.connect():
        print(conn.last_error)
        return 2
    specs = conn.symbols(settings.include_exotics, settings.excluded_symbols)
    wanted = {x.strip().upper() for x in a.symbols.split(",")} if a.symbols else None
    if wanted:
        specs = [s for s in specs if s.pair in wanted or s.name.upper() in wanted]
    if not specs:
        print("Aucune paire Forex disponible.")
        return 2
    p = BTParams(start=datetime.fromisoformat(a.start), end=datetime.fromisoformat(a.end))
    bt = Backtester(conn, settings)
    report = bt.run(specs, p, print)
    db.save_backtest(f"{a.start}_{a.end}", report["params"], report)
    out = paths.home / f"backtest_{a.start}_{a.end}.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"\nRapport : {out}")
    print(json.dumps(report["at_publication_threshold"]["overall"], indent=2, ensure_ascii=False))
    conn.shutdown()
    return 0


def run_ui(paths, settings, db) -> int:
    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox
    from fsi.ui import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Forex Signal Intelligence")
    app.setOrganizationName("ForexSignalIntelligence")
    lock = QLockFile(str(paths.home / ".instance.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        QMessageBox.warning(None, "Déjà lancé", "Forex Signal Intelligence est déjà en cours d'exécution.")
        return 1
    engine = Engine(paths, settings, db)
    w = MainWindow(paths, settings, db, engine)
    w.show()
    engine.start()
    rc = app.exec()
    lock.unlock()
    return rc


def main() -> int:
    a = args()
    paths = Paths()
    settings = load_settings(paths)
    setup_logging(paths.logs)
    db = Database(paths.db_file, paths.backups)
    if a.diagnostic:
        rc = run_diagnostic(paths, settings)
        db.close()
        return rc
    if a.backtest:
        rc = run_backtest(paths, settings, db, a)
        db.close()
        return rc
    return run_ui(paths, settings, db)


if __name__ == "__main__":
    raise SystemExit(main())
