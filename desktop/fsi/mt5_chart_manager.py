"""Pont Python -> EA MQL5 : dessins sur les graphiques MT5 et captures reelles.

Protocole fichier (pas de socket, pas de WebRequest, compatible tous brokers) :
  <Common>/Files/FSI/cmd/<rid>.cmd   (ecrit par Python, lu puis supprime par l'EA)
  <Common>/Files/FSI/res/<rid>.res   (ecrit par l'EA : "OK|..." ou "ERR|...")
  <Common>/Files/FSI/heartbeat.txt   (ecrit chaque seconde par l'EA)
Les captures sont produites par ChartScreenShot() dans <Data>/MQL5/Files/FSI/shots/.
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

import pandas as pd

from .market_data import epoch
from .models import Signal

log = logging.getLogger("fsi.chart")


def bgr(hex_rgb: str) -> int:
    r, g, b = int(hex_rgb[0:2], 16), int(hex_rgb[2:4], 16), int(hex_rgb[4:6], 16)
    return (b << 16) | (g << 8) | r


def ascii_clean(s: str) -> str:
    return s.encode("ascii", "replace").decode("ascii").replace("|", "/").replace("\n", " ").replace("\r", " ")


def build_obj_line(o: dict) -> str:
    t1 = epoch(o["t1"]) if o.get("t1") else 0
    t2 = epoch(o["t2"]) if o.get("t2") else 0
    return "OBJ=" + "|".join([o["kind"], ascii_clean(str(o["key"])), str(t1), repr(float(o["p1"])), str(t2), repr(float(o["p2"])),
                              str(bgr(o["color"])), ascii_clean(o.get("label", ""))])


def png_ok(path: Path) -> bool:
    try:
        if path.stat().st_size < 4096:
            return False
        with open(path, "rb") as fh:
            return fh.read(8) == b"\x89PNG\r\n\x1a\n"
    except OSError:
        return False


EXPECTED_EA_VERSION = "1.20"


class ChartBridge:
    def __init__(self, connector, settings):
        self.conn, self.s = connector, settings
        self._send_lock = threading.Lock()  # une seule commande a la fois dans la boite aux lettres

    # --- dossiers ------------------------------------------------------------
    def common_dir(self) -> Optional[Path]:
        p = self.conn.terminal_info().get("common_path")
        return Path(p) / "Files" / "FSI" if p else None

    def data_files_dir(self) -> Optional[Path]:
        p = self.conn.terminal_info().get("data_path")
        return Path(p) / "MQL5" / "Files" if p else None

    def ea_info(self) -> dict:
        """Contenu du heartbeat : {'alive', 'version', 'seen', 'last', 'age'} (alive = fichier recent)."""
        c = self.common_dir()
        out = {"alive": False, "version": "", "seen": 0, "last": "", "age": None}
        if not c:
            return out
        hb = c / "heartbeat.txt"
        try:
            txt = hb.read_text(errors="ignore").strip()
            age = time.time() - hb.stat().st_mtime
        except OSError:
            return out
        parts = txt.split("|")
        out["age"] = age
        out["alive"] = txt.startswith("ok") and age <= 8.0
        out["version"] = parts[1] if len(parts) > 1 else ""
        for p in parts[2:]:
            if p.startswith("seen="):
                out["seen"] = int(p[5:] or 0) if p[5:].isdigit() else 0
            elif p.startswith("last="):
                out["last"] = p[5:]
        return out

    def ea_alive(self, max_age: float = 8.0) -> bool:
        return self.ea_info()["alive"]

    # --- envoi de commandes ----------------------------------------------------
    def send(self, lines: list[str], timeout: Optional[float] = None) -> tuple[bool, str]:
        c = self.common_dir()
        if not c:
            return False, "terminal MT5 non connecte"
        if not self.ea_alive():
            return False, "Expert Advisor FSI_Bridge inactif : attachez-le a un graphique MT5 et activez le trading algorithmique"
        with self._send_lock:
            (c / "cmd").mkdir(parents=True, exist_ok=True)
            (c / "res").mkdir(parents=True, exist_ok=True)
            inbox, tmp = c / "cmd" / "inbox.cmd", c / "cmd" / "inbox.tmp"
            wait_until = time.time() + 15
            while inbox.exists() and time.time() < wait_until:  # la commande precedente doit avoir ete lue
                time.sleep(0.1)
            inbox.unlink(missing_ok=True)
            rid = uuid.uuid4().hex[:12]
            res = c / "res" / f"{rid}.res"
            tmp.write_text("\n".join(lines + [f"RID={rid}"]) + "\n", encoding="ascii", errors="replace")
            os.replace(tmp, inbox)  # publication atomique
            deadline = time.time() + (timeout or self.s.bridge_timeout_seconds)
            while time.time() < deadline:
                if res.exists():
                    try:
                        txt = res.read_text(errors="ignore").strip()
                        res.unlink(missing_ok=True)
                    except OSError:
                        time.sleep(0.1)
                        continue
                    return txt.startswith("OK"), txt
                time.sleep(0.1)
            consumed = not inbox.exists()
            inbox.unlink(missing_ok=True)
        return False, self._timeout_message(consumed)

    def _timeout_message(self, consumed: bool) -> str:
        info = self.ea_info()
        ver = info["version"] or "inconnue"
        outdated = ver != EXPECTED_EA_VERSION
        if not consumed:
            why = "L'EA est actif mais ne lit pas les commandes"
        else:
            why = "L'EA a lu la commande mais n'a pas repondu (graphique en cours de chargement ou bloque)"
        hint = (f" Version EA detectee : {ver} (attendue {EXPECTED_EA_VERSION}) - reinstallez FSI_Bridge (Parametres), puis retirez-le "
                "du graphique et rattachez-le." if outdated else
                f" Version EA {ver}. Dernier etat EA : {info['last'] or '?'} (commandes lues : {info['seen']}). Consultez l'onglet Experts de MT5.")
        return "delai depasse : " + why + "." + hint

    def ping(self) -> bool:
        return self.send(["CMD=PING", "ID=ping"], 8)[0]

    # --- dessin / capture --------------------------------------------------------
    def draw_objects(self, sig_id: str, symbol: str, tf: str, objs: list, shot: bool = False, dest: Optional[Path] = None,
                     phase: str = "before") -> tuple[bool, str, bool]:
        """Envoie le plan de dessin a l'EA. Retourne (succes, message, dessin_effectue). La capture est optionnelle et independante du dessin."""
        shot_name = f"{sig_id}_{phase}.png"
        shot_rel = "FSI\\shots\\" + shot_name if shot else ""
        lines = ["CMD=DRAW", f"ID={ascii_clean(sig_id)}", f"SYMBOL={symbol}", f"TF={tf}", f"SHOT={shot_rel}",
                 f"W={self.s.screenshot_width}", f"H={self.s.screenshot_height}"]
        lines += [build_obj_line(o) for o in objs]
        ok, msg = self.send(lines)
        if not ok:
            return False, msg, False
        if not shot:
            return True, "tracés envoyés à MT5", True
        src = (self.data_files_dir() or Path(".")) / "FSI" / "shots" / shot_name
        for _ in range(40):  # le fichier peut apparaitre un court instant apres la reponse
            if png_ok(src):
                break
            time.sleep(0.25)
        if not png_ok(src):
            return False, f"capture introuvable ou invalide : {src}", True
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(src.read_bytes())
        return True, str(dest), True

    def draw_and_capture(self, sig: Signal, phase: str, dest: Path, want_shot: bool = True) -> tuple[bool, str, bool]:
        """phase = 'before' | 'after'. Dessine TOUJOURS ; la capture MT5 reelle n'est prise que si want_shot."""
        objs = list(sig.analysis.get("draw", []))
        if phase == "after":
            objs += self._after_objects(sig)
        return self.draw_objects(sig.id, sig.symbol, sig.chart_tf, objs, want_shot, dest, phase)

    @staticmethod
    def _after_objects(sig: Signal) -> list[dict]:
        """Niveaux initiaux conserves + marqueurs d'entree/sortie et resultat final."""
        st = sig.analysis.get("sim", {})
        out = []
        if st.get("trigger_time") and sig.fill_price:
            out.append({"kind": "MARK", "key": "m_entry", "t1": st["trigger_time"], "p1": sig.fill_price, "t2": "", "p2": 0.0,
                        "color": "58A6FF", "label": "233" if sig.direction == "BUY" else "234"})
        if st.get("exit_time") and sig.exit_price:
            good = sig.status == "TP ATTEINT"
            out.append({"kind": "MARK", "key": "m_exit", "t1": st["exit_time"], "p1": sig.exit_price, "t2": "", "p2": 0.0,
                        "color": "3FB950" if good else "F85149", "label": "252" if good else "251"})
            r = f"{sig.result_r:+.2f}R" if sig.result_r is not None else ""
            out.append({"kind": "TEXT", "key": "result", "t1": st["exit_time"], "p1": sig.exit_price, "t2": "", "p2": 0.0,
                        "color": "3FB950" if good else "F85149", "label": f"{sig.status} {r}"})
        return out

    def clean(self, sig_id: str) -> bool:
        return self.send(["CMD=CLEAN", f"ID={ascii_clean(sig_id)}"], 10)[0]
