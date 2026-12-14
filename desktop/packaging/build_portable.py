"""Assemble le paquet Windows x64 AUTONOME depuis Linux ou Windows (sans PyInstaller) :
runtime Python 3.12 Windows (NuGet) + roues win_amd64 + application + lanceur ForexSignalIntelligence.exe (compile avec Zig).
Usage :  python packaging/build_portable.py   ->  release/ForexSignalIntelligence-Windows-x64.zip
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release"
STAGE = OUT / "ForexSignalIntelligence"
PY_URL = "https://www.nuget.org/api/v2/package/python/3.12.8"


def run(cmd, **kw):
    print("+", " ".join(map(str, cmd)))
    subprocess.run(cmd, check=True, **kw)


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    STAGE.mkdir(parents=True)
    pkg = OUT / "python.nupkg"
    req = urllib.request.Request(PY_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=300) as r, open(pkg, "wb") as fh:
        shutil.copyfileobj(r, fh)
    runtime = STAGE / "runtime"
    with zipfile.ZipFile(pkg) as z:
        for name in z.namelist():
            if name.startswith("tools/") and not name.endswith("/"):
                dest = runtime / name[len("tools/"):]
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(z.read(name))
    pkg.unlink()
    for junk in ("Lib/test", "Lib/idlelib", "Lib/turtledemo", "tcl", "Doc", "Scripts", "libs"):
        shutil.rmtree(runtime / junk, ignore_errors=True)
    for f in ("DLLs/_tkinter.pyd", "DLLs/tcl86t.dll", "DLLs/tk86t.dll"):
        (runtime / f).unlink(missing_ok=True)
    site = runtime / "Lib" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    run([sys.executable, "-m", "pip", "install", "--quiet", "--target", str(site), "--platform", "win_amd64", "--python-version", "3.12",
         "--implementation", "cp", "--only-binary=:all:", "-r", str(ROOT / "packaging" / "requirements-portable.txt")])
    app = STAGE / "app"
    shutil.copytree(ROOT / "fsi", app / "fsi", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "mql5", app / "mql5")
    shutil.copy2(ROOT / "main.py", app / "main.py")
    shutil.copy2(ROOT / "README.md", STAGE / "LISEZMOI.md")
    shutil.copy2(ROOT / "mql5" / "FSI_Bridge.mq5", STAGE / "FSI_Bridge.mq5")
    exe = STAGE / "ForexSignalIntelligence.exe"
    run([sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu", "-O2", "-mwindows", "-Wl,--subsystem,windows", "-municode", "-s",
         str(ROOT / "packaging" / "launcher.c"), "-o", str(exe), "-lshell32", "-luser32", "-lkernel32"])
    (STAGE / "Diagnostic.bat").write_text('@echo off\r\ncd /d "%~dp0"\r\n"ForexSignalIntelligence.exe" --diagnostic\r\npause\r\n', encoding="ascii")
    (STAGE / "Creer_raccourci_Bureau.bat").write_text(
        '@echo off\r\npowershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath(\'Desktop\')+\'\\Forex Signal Intelligence.lnk\');'
        '$s.TargetPath=\'%~dp0ForexSignalIntelligence.exe\';$s.WorkingDirectory=\'%~dp0\';$s.Save()"\r\necho Raccourci cree sur le Bureau.\r\npause\r\n', encoding="ascii")
    zpath = OUT / "ForexSignalIntelligence-Windows-x64.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(STAGE.rglob("*")):
            if f.is_file():
                z.write(f, Path("ForexSignalIntelligence") / f.relative_to(STAGE))
    print(f"\nOK : {zpath} ({zpath.stat().st_size / 1e6:.0f} Mo)")


if __name__ == "__main__":
    main()
