"""Interface Windows PySide6 minimaliste : Positions, Historique, Paramètres. Aucun graphique de trading."""
from __future__ import annotations

import html
import os
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal as QtSignal
from PySide6.QtGui import QColor, QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .config import save_settings
from .ea_installer import install_ea
from .models import OPEN_STATUSES, Signal

STYLE = """
* { font-family: "Segoe UI"; color: #dce7ec; font-size: 13px; }
QMainWindow, QDialog, QWidget#root { background: #070c0f; }
QFrame#top { background: #090f12; border-bottom: 1px solid #192229; }
QFrame#side { background: #080d10; border-right: 1px solid #192229; }
QLabel#brand { color: #f3f8f9; font-size: 14px; font-weight: 700; letter-spacing: 2px; }
QLabel#subbrand { color: #34c7d2; font-size: 9px; font-weight: 700; letter-spacing: 3px; }
QLabel#title { color: #f1f6f7; font-size: 26px; font-weight: 650; }
QLabel#eyebrow { color: #31bdc9; font-size: 9px; font-weight: 700; letter-spacing: 2px; }
QLabel#muted { color: #65747c; }
QLabel#tiny { color: #57656c; font-size: 10px; }
QLabel#ok { color: #52d273; }
QLabel#warn { color: #e6ad54; }
QLabel#bad { color: #f0706a; }
QPushButton { background: #10181d; border: 1px solid #263139; border-radius: 7px; padding: 9px 14px; }
QPushButton:hover { background: #152128; border-color: #3b4d55; }
QPushButton#nav { text-align: left; color: #75848b; border-color: transparent; padding: 12px; }
QPushButton#nav:checked { color: #e0ecef; background: #102126; border-left: 2px solid #35ccd7; }
QPushButton#primary { color: #8be4e9; background: #10363b; border-color: #277b84; font-weight: 600; }
QPushButton#danger { color: #f48b84; border-color: #57302f; }
QFrame#card { background: #0c1317; border: 1px solid #1c282e; border-radius: 10px; }
QFrame#metric { background: #0b1216; border: 1px solid #1c282e; border-radius: 8px; }
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { padding: 4px; }
QListWidget::item:selected { background: transparent; }
QLineEdit, QComboBox, QSpinBox { background: #0d1519; border: 1px solid #28343a; border-radius: 6px; padding: 8px; }
QSlider::groove:horizontal { height: 3px; background: #28343a; border-radius: 2px; }
QSlider::handle:horizontal { width: 15px; margin: -6px 0; background: #38d1dc; border-radius: 7px; }
QScrollArea { border: none; background: transparent; }
"""


def label(text: str, name: str = "") -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(True)
    return w


def money(v: float, digits: int) -> str:
    return f"{v:.{digits}f}"


class SignalCard(QFrame):
    clicked = QtSignal(str)

    def __init__(self, s: Signal):
        super().__init__()
        self.sid = s.id
        self.setObjectName("card")
        self.setCursor(Qt.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        left = QVBoxLayout()
        head = QHBoxLayout()
        pair = QLabel(s.symbol)
        pair.setStyleSheet("font-size:16px;font-weight:700;color:#f3f7f8")
        side = QLabel(s.direction)
        side.setStyleSheet(
            f"font-size:10px;font-weight:700;color:{'#56d977' if s.direction == 'BUY' else '#f27972'};"
            f"background:{'#102a1a' if s.direction == 'BUY' else '#2c1717'};padding:4px 7px;border-radius:4px"
        )
        head.addWidget(pair)
        head.addWidget(side)
        head.addStretch()
        left.addLayout(head)
        left.addWidget(label(f"{s.entry_type}  •  {s.created_at.replace('T', ' ')}", "tiny"))
        lay.addLayout(left, 2)
        for title, value, color in (
            ("ENTRY", money(s.entry, s.digits), "#cbd9dd"),
            ("SL", money(s.sl, s.digits), "#ed7670"),
            ("TP", money(s.tp, s.digits), "#57d579"),
            ("R/R", f"{s.rr:.2f}", "#cbd9dd"),
            ("SCORE", f"{s.score:.0f}", "#40d4de"),
        ):
            box = QVBoxLayout()
            box.addWidget(label(title, "tiny"))
            v = QLabel(value)
            v.setStyleSheet(f"font-family:Consolas;font-weight:600;color:{color}")
            box.addWidget(v)
            lay.addLayout(box, 1)
        stat = QVBoxLayout()
        stat.addWidget(label("STATUT", "tiny"))
        stat.addWidget(QLabel(s.status))
        lay.addLayout(stat, 2)

    def mousePressEvent(self, event):
        self.clicked.emit(self.sid)
        super().mousePressEvent(event)


class SignalDetail(QDialog):
    def __init__(self, s: Signal, db, engine, parent=None):
        super().__init__(parent)
        self.s, self.db, self.engine = s, db, engine
        self.setWindowTitle(f"{s.symbol} {s.direction} — {s.id}")
        self.resize(980, 720)
        self.setStyleSheet(STYLE)
        root = QVBoxLayout(self)
        head = QHBoxLayout()
        head.addWidget(label(f"{s.symbol}  {s.direction}", "title"))
        head.addStretch()
        score = QLabel(f"{s.score:.0f}/100")
        score.setStyleSheet("color:#42d5df;font:700 18px Consolas")
        head.addWidget(score)
        root.addLayout(head)
        root.addWidget(label(f"{s.status}  •  {s.entry_type}  •  R/R {s.rr:.2f}", "muted"))
        row = QHBoxLayout()
        for k, v, c in (
            ("ENTRY", money(s.entry, s.digits), "#d7e3e6"),
            ("STOP LOSS", money(s.sl, s.digits), "#f17670"),
            ("TAKE PROFIT", money(s.tp, s.digits), "#55d577"),
            ("RÉSULTAT", f"{s.result_r:+.2f}R" if s.result_r is not None else "—", "#43cfda"),
        ):
            f = QFrame()
            f.setObjectName("metric")
            vl = QVBoxLayout(f)
            vl.addWidget(label(k, "tiny"))
            x = QLabel(v)
            x.setStyleSheet(f"font:600 16px Consolas;color:{c}")
            vl.addWidget(x)
            row.addWidget(f)
        root.addLayout(row)
        split = QHBoxLayout()
        shot = QLabel()
        shot.setAlignment(Qt.AlignCenter)
        shot.setMinimumSize(540, 330)
        shot.setStyleSheet("background:#05080a;border:1px solid #1d292f;border-radius:8px;color:#55656d")
        path = s.after_shot if s.after_shot and Path(s.after_shot).exists() else s.before_shot
        if path and Path(path).exists():
            pix = QPixmap(path)
            shot.setPixmap(pix.scaled(620, 400, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            shot.setText("Capture MT5 indisponible\nLe signal est marqué comme incomplet.")
        split.addWidget(shot, 3)
        info = QVBoxLayout()
        info.addWidget(label("JUSTIFICATION", "eyebrow"))
        info.addWidget(label(s.rationale, "muted"))
        info.addWidget(label("STRATÉGIES", "eyebrow"))
        info.addWidget(label("  •  ".join(s.strategies), "muted"))
        info.addWidget(label("INVALIDATION", "eyebrow"))
        info.addWidget(label(s.invalidation, "muted"))
        info.addWidget(label("ÉVOLUTION", "eyebrow"))
        for ts, text in db.events(s.id):
            info.addWidget(label(f"{ts.replace('T', ' ')}  {text}", "tiny"))
        info.addStretch()
        split.addLayout(info, 2)
        root.addLayout(split, 1)
        actions = QHBoxLayout()
        if not s.before_shot:
            b = QPushButton("Réessayer la capture avant")
            b.clicked.connect(lambda: engine.retry_capture(s.id, "before"))
            actions.addWidget(b)
        if s.is_open:
            cancel = QPushButton("Annuler ce signal")
            cancel.setObjectName("danger")
            cancel.clicked.connect(self._cancel)
            actions.addWidget(cancel)
        actions.addStretch()
        close = QPushButton("Fermer")
        close.clicked.connect(self.accept)
        actions.addWidget(close)
        root.addLayout(actions)

    def _cancel(self):
        if QMessageBox.question(self, "Confirmation", "Annuler ce signal théorique ?") == QMessageBox.Yes:
            self.engine.monitor.cancel(self.s.id)
            self.accept()


class SettingsDialog(QDialog):
    def __init__(self, paths, settings, engine, parent=None):
        super().__init__(parent)
        self.paths, self.s, self.engine = paths, settings, engine
        self.setWindowTitle("Paramètres — Forex Signal Intelligence")
        self.resize(560, 600)
        self.setStyleSheet(STYLE)
        root = QVBoxLayout(self)
        root.addWidget(label("PARAMÈTRES ESSENTIELS", "eyebrow"))
        root.addWidget(label("Configuration", "title"))
        form = QFormLayout()
        terminal_row = QHBoxLayout()
        self.terminal = QLineEdit(settings.terminal_path)
        self.terminal.setPlaceholderText("Détection automatique")
        browse = QPushButton("Parcourir")
        browse.clicked.connect(self._browse)
        terminal_row.addWidget(self.terminal, 1)
        terminal_row.addWidget(browse)
        form.addRow("Terminal MT5", terminal_row)
        self.score = QSlider(Qt.Horizontal)
        self.score.setRange(65, 95)
        self.score.setValue(int(settings.publish_threshold))
        self.score_value = QLabel(str(self.score.value()))
        self.score.valueChanged.connect(lambda v: self.score_value.setText(f"{v}/100"))
        sr = QHBoxLayout()
        sr.addWidget(self.score, 1)
        sr.addWidget(self.score_value)
        form.addRow("Seuil de publication", sr)
        self.rr = QComboBox()
        self.rr.addItems(["2.0", "2.5", "3.0"])
        self.rr.setCurrentText(str(settings.min_rr))
        form.addRow("Risk/Reward minimum", self.rr)
        self.max_signals = QSpinBox()
        self.max_signals.setRange(1, 20)
        self.max_signals.setValue(settings.max_active_signals)
        form.addRow("Signaux actifs maximum", self.max_signals)
        self.exclude = QLineEdit(", ".join(settings.excluded_symbols))
        self.exclude.setPlaceholderText("ex. EURTRY, USDZAR")
        form.addRow("Instruments exclus", self.exclude)
        self.exotics = QCheckBox("Inclure les paires exotiques")
        self.exotics.setChecked(settings.include_exotics)
        form.addRow("", self.exotics)
        self.shots = QCheckBox("Captures MT5 avant et après")
        self.shots.setChecked(settings.screenshots_enabled)
        form.addRow("", self.shots)
        root.addLayout(form)
        ea = QPushButton("Installer / mettre à jour FSI_Bridge dans MT5")
        ea.clicked.connect(self._install_ea)
        root.addWidget(ea)
        rep = QPushButton("Copier le rapport de diagnostic")
        rep.setToolTip("Copie l'état complet (MT5, EA, analyse, erreurs) dans le presse-papiers.")
        rep.clicked.connect(self._copy_report)
        root.addWidget(rep)
        test = QPushButton("Tester les tracés sur MT5")
        test.setToolTip("Dessine une zone, un SL et un TP de TEST sur EURUSD M15 pour vérifier que l'EA fonctionne.")
        test.clicked.connect(self._test_draw)
        root.addWidget(test)
        note = label(
            "Sécurité : lecture seule. Aucun identifiant ni mot de passe n'est demandé ou stocké. "
            "L'application ne contient aucun appel d'ouverture, modification ou fermeture d'ordre.",
            "muted",
        )
        root.addWidget(note)
        root.addStretch()
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("Annuler")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Enregistrer")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        row.addWidget(cancel)
        row.addWidget(save)
        root.addLayout(row)

    def _browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "Sélectionner terminal64.exe", "", "MetaTrader 5 (terminal64.exe)")
        if p:
            self.terminal.setText(p)

    def _save(self):
        self.s.terminal_path = self.terminal.text().strip()
        self.s.publish_threshold = float(self.score.value())
        self.s.min_rr = float(self.rr.currentText())
        self.s.max_active_signals = self.max_signals.value()
        self.s.excluded_symbols = [x.strip() for x in self.exclude.text().split(",") if x.strip()]
        self.s.include_exotics = self.exotics.isChecked()
        self.s.screenshots_enabled = self.shots.isChecked()
        save_settings(self.paths, self.s)
        self.engine.scanner.analyzer.s = self.s
        QMessageBox.information(self, "Enregistré", "Les paramètres sont enregistrés. Le chemin MT5 sera appliqué au prochain démarrage.")
        self.accept()

    def _copy_report(self):
        text = self.engine.report()
        QApplication.clipboard().setText(text)
        (self.paths.logs / "rapport.txt").write_text(text, encoding="utf-8")
        QMessageBox.information(self, "Rapport copié", "Le rapport est dans le presse-papiers (et dans Logs\\rapport.txt).\n\n" + text[:900])

    def _test_draw(self):
        self.engine.request_draw_test()
        QMessageBox.information(self, "Test des tracés", "Test envoyé. Le résultat s'affiche dans quelques secondes.")

    def _install_ea(self):
        ok, msg = install_ea(self.engine.conn)
        (QMessageBox.information if ok else QMessageBox.warning)(self, "FSI_Bridge", msg)


class MainWindow(QMainWindow):
    def __init__(self, paths, settings, db, engine):
        super().__init__()
        self.paths, self.s, self.db, self.engine = paths, settings, db, engine
        self.setWindowTitle("Forex Signal Intelligence")
        self.resize(1260, 790)
        self.setMinimumSize(980, 640)
        self.setStyleSheet(STYLE)
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._top())
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(self._side())
        self.stack = QStackedWidget()
        self.pos_page, self.pos_list = self._page("SIGNAL DESK", "Positions", "Opportunités validées par le moteur de confluence.")
        self.hist_page, self.hist_list = self._page("ARCHIVES", "Historique", "Signaux terminés et résultats documentés.")
        self.stack.addWidget(self.pos_page)
        self.stack.addWidget(self.hist_page)
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll)
        self.timer.start(700)
        self._tick = 0
        self._refresh()

    def _top(self):
        f = QFrame()
        f.setObjectName("top")
        f.setFixedHeight(72)
        h = QHBoxLayout(f)
        h.setContentsMargins(26, 0, 22, 0)
        mark = QLabel("▥")
        mark.setStyleSheet("color:#39d2dd;font:700 28px Consolas")
        h.addWidget(mark)
        b = QVBoxLayout()
        b.setSpacing(0)
        b.addWidget(label("FOREX SIGNAL", "brand"))
        b.addWidget(label("INTELLIGENCE", "subbrand"))
        h.addLayout(b)
        h.addStretch()
        self.connection = QLabel("●  INITIALISATION")
        self.connection.setObjectName("warn")
        h.addWidget(self.connection)
        settings = QPushButton("⚙")
        settings.setFixedWidth(44)
        settings.clicked.connect(self._settings)
        h.addWidget(settings)
        return f

    def _side(self):
        f = QFrame()
        f.setObjectName("side")
        f.setFixedWidth(220)
        v = QVBoxLayout(f)
        v.setContentsMargins(16, 24, 16, 18)
        self.pos_btn = QPushButton("  ◉   Positions")
        self.hist_btn = QPushButton("  ◷   Historique")
        for b in (self.pos_btn, self.hist_btn):
            b.setObjectName("nav")
            b.setCheckable(True)
            v.addWidget(b)
        self.pos_btn.setChecked(True)
        self.pos_btn.clicked.connect(lambda: self._view(0))
        self.hist_btn.clicked.connect(lambda: self._view(1))
        v.addStretch()
        self.side_status = label("Base locale\nEn attente", "tiny")
        v.addWidget(self.side_status)
        force = QPushButton("Analyser maintenant")
        force.clicked.connect(self.engine.force_cycle.set)
        v.addWidget(force)
        return f

    def _page(self, eyebrow, title, subtitle):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(42, 38, 42, 35)
        lay.addWidget(label(eyebrow, "eyebrow"))
        lay.addWidget(label(title, "title"))
        lay.addWidget(label(subtitle, "muted"))
        summary = QFrame()
        summary.setObjectName("metric")
        sh = QHBoxLayout(summary)
        active, pending, cycle, threshold = QLabel("Actives\n0"), QLabel("En attente\n0"), QLabel("Dernière analyse\n—"), QLabel(f"Seuil\n{self.s.publish_threshold:.0f}/100")
        best = QLabel("Meilleure confluence\n—")
        for w in (active, pending, cycle, best, threshold):
            sh.addWidget(w)
        summary._labels = (active, pending, cycle, threshold, best)  # type: ignore[attr-defined]
        lay.addWidget(summary)
        diag = label("", "tiny")
        lay.addWidget(diag)
        page._diag = diag  # type: ignore[attr-defined]
        lst = QListWidget()
        lay.addWidget(lst, 1)
        page._summary = summary  # type: ignore[attr-defined]
        return page, lst

    def _view(self, idx):
        self.stack.setCurrentIndex(idx)
        self.pos_btn.setChecked(idx == 0)
        self.hist_btn.setChecked(idx == 1)

    def _poll(self):
        refresh = False
        while True:
            try:
                ev = self.engine.events.get_nowait()
            except Exception:
                break
            if ev[0] in {"signal", "cycle"}:
                refresh = True
            if ev[0] == "status":
                self._status(ev[1])
            if ev[0] == "ea_install" and "déjà" not in ev[2]:
                (QMessageBox.information if ev[1] else QMessageBox.warning)(self, "Expert Advisor FSI_Bridge", ev[2])
            if ev[0] == "draw_test":
                (QMessageBox.information if ev[1] else QMessageBox.warning)(self, "Test des tracés MT5", ev[2])
        self._tick += 1
        if refresh or self._tick % 7 == 0:  # filet de securite : rafraichit aussi toutes les ~5 s meme sans evenement
            self._refresh()

    def _status(self, st):
        if st["mt5"]:
            txt = "●  MT5 CONNECTÉ" if st["ea"] else "●  MT5 CONNECTÉ — EA ABSENT"
            self.connection.setText(txt)
            self.connection.setObjectName("ok" if st["ea"] else "warn")
        else:
            self.connection.setText("●  MT5 NON CONNECTÉ")
            self.connection.setObjectName("bad")
        self.connection.style().unpolish(self.connection)
        self.connection.style().polish(self.connection)
        for page in (self.pos_page, self.hist_page):
            page._diag.setText(st.get("diag") or st.get("message") or "")  # type: ignore[attr-defined]
        self.side_status.setText(
            f"Base locale  •  {self.db.count('signals')} signaux\n"
            f"Symboles Forex  •  {st['symbols']}\n"
            f"Analyse  •  {st['next_cycle'] or 'après connexion'}"
        )

    def _refresh(self):
        opens, hist = self.db.open_signals(), self.db.history()
        self._fill(self.pos_list, opens)
        self._fill(self.hist_list, hist)
        st = self.engine.get_status()
        for page in (self.pos_page, self.hist_page):
            a, p, c, th, bst = page._summary._labels  # type: ignore[attr-defined]
            a.setText(f"Positions actives\n{sum(s.status == 'POSITION ACTIVE' for s in opens)}")
            p.setText(f"En attente\n{sum(s.status == 'EN ATTENTE' for s in opens)}")
            c.setText(f"Dernière analyse\n{st['last_cycle'] or '—'}")
            b = st.get("best")
            bst.setText(f"Meilleure confluence\n{b[0]} {b[1]:.0f}/100" if b and b[1] else "Meilleure confluence\n—")
            th.setText(f"Seuil minimum\n{self.s.publish_threshold:.0f}/100")

    def _fill(self, lst, signals):
        lst.clear()
        if not signals:
            it = QListWidgetItem("Aucun signal à afficher. L'application ne crée aucune donnée fictive.")
            it.setForeground(QColor("#58676e"))
            it.setTextAlignment(Qt.AlignCenter)
            it.setSizeHint(it.sizeHint().expandedTo(it.sizeHint()))
            lst.addItem(it)
            return
        for s in signals:
            it = QListWidgetItem()
            card = SignalCard(s)
            card.clicked.connect(self._detail)
            it.setSizeHint(card.sizeHint())
            lst.addItem(it)
            lst.setItemWidget(it, card)

    def _detail(self, sid):
        s = self.db.get_signal(sid)
        if s:
            SignalDetail(s, self.db, self.engine, self).exec()
            self._refresh()

    def _settings(self):
        SettingsDialog(self.paths, self.s, self.engine, self).exec()
        self._refresh()

    def closeEvent(self, event):
        self.timer.stop()
        self.engine.stop()
        self.db.backup(self.s.backup_keep)
        self.db.close()
        event.accept()
