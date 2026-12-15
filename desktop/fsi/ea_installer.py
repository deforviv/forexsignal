"""Installation de l'Expert Advisor dans le terminal MT5 et compilation via MetaEditor."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    return base / relative


def compile_summary(log_path: Path) -> str:
    """Resume du journal MetaEditor (UTF-16 en general) : ligne « Result » + erreurs eventuelles."""
    try:
        raw = log_path.read_bytes()
    except OSError:
        return "journal de compilation introuvable"
    for enc in ("utf-16", "utf-8", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    keep = [l for l in lines if "error" in l.lower() or l.lower().startswith("result")]
    return "\n".join(keep[:8]) or "journal vide"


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
    dest.with_suffix(".ex5").unlink(missing_ok=True)  # jamais de binaire perime : si la compilation echoue on le voit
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
            return False, (f"EA copié dans {dest_dir} mais la compilation a échoué :\n{compile_summary(dest_dir / 'compile.log')}\n\n"
                           "Solution manuelle : MT5 → F4 (MetaEditor) → ouvrir FSI_Bridge.mq5 → F7 (Compiler).")
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, f"EA copié dans {dest_dir}, mais MetaEditor n'a pas pu le compiler : {exc}"
    return True, (
        f"EA copié dans {dest_dir}. Redémarrez MT5, compilez FSI_Bridge dans MetaEditor, "
        "attachez-le à un graphique et activez Algo Trading."
    )


def ensure_installed(connector) -> tuple[bool, str]:
    """Installe/compile l'EA automatiquement s'il est absent ou obsolete (compare au fichier livre avec l'application)."""
    data_path = connector.terminal_info().get("data_path")
    if not data_path:
        return False, "Chemin de données MT5 indisponible"
    src = resource_path("mql5/FSI_Bridge.mq5")
    dest = Path(data_path) / "MQL5" / "Experts" / "ForexSignalIntelligence" / "FSI_Bridge.mq5"
    try:
        ex5 = dest.with_suffix(".ex5")
        if dest.exists() and ex5.exists() and dest.read_bytes() == src.read_bytes() and ex5.stat().st_mtime >= dest.stat().st_mtime:
            return True, "EA FSI_Bridge déjà installé et à jour"
    except OSError:
        pass
    return install_ea(connector)
