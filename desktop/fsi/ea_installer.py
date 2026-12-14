"""Installation de l'Expert Advisor dans le terminal MT5 et compilation via MetaEditor."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return base / relative


def install_ea(connector) -> tuple[bool, str]:
    info = connector.terminal_info()
    data_path = info.get("data_path")
    terminal_path = info.get("path")
    if not data_path:
        return False, "Le chemin de données MT5 n'est pas disponible. Connectez d'abord le terminal."
    source = resource_path("mql5/FSI_Bridge.mq5")
    if not source.exists():
        return False, f"Fichier EA absent du paquet : {source}"
    dest_dir = Path(data_path) / "MQL5" / "Experts" / "ForexSignalIntelligence"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / source.name
    shutil.copy2(source, dest)
    # MetaEditor est généralement à côté de terminal64.exe.
    candidates = []
    if terminal_path:
        terminal = Path(terminal_path)
        # terminal_info().path est généralement le dossier d'installation ; certains builds renvoient l'exécutable.
        td = terminal.parent if terminal.suffix.lower() == ".exe" else terminal
        candidates = [td / "metaeditor64.exe", td / "metaeditor.exe"]
    editor = next((p for p in candidates if p.exists()), None)
    if editor:
        try:
            # MetaEditor exige /compile:"chemin" avec guillemets autour du chemin seul : on construit la ligne de commande a la main.
            cmdline = f'"{editor}" /compile:"{dest}" /log:"{dest_dir / "compile.log"}"'
            subprocess.run(cmdline, capture_output=True, text=True, timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            ex5 = dest.with_suffix(".ex5")
            if ex5.exists():
                return True, (
                    f"EA installé et compilé dans {dest_dir}.\n\n"
                    "Dans MT5 : Navigateur → Expert Advisors → ForexSignalIntelligence → "
                    "glissez FSI_Bridge sur un graphique, puis activez Algo Trading."
                )
            return False, f"EA copié mais compilation non confirmée. Consultez {dest_dir / 'compile.log'}."
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, f"EA copié dans {dest_dir}, mais MetaEditor n'a pas pu le compiler : {exc}"
    return True, (
        f"EA copié dans {dest_dir}. Redémarrez MT5, compilez FSI_Bridge dans MetaEditor, "
        "attachez-le à un graphique et activez Algo Trading."
    )
