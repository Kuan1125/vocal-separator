# -*- coding: utf-8 -*-
"""人聲／伴奏分離工具 — native desktop app (PySide6 / Qt).

No web server, no URL, no open port: the window is Qt, and separation runs inside this
process on a worker thread (core.py), with the models kept loaded between songs.
Only one copy runs at a time (a named local pipe, not a network port): starting it again
brings the open window to the front.

Start: start.bat, or venv\\Scripts\\pythonw.exe native_app.py (the shortcuts made by install.bat do this)
"""
import ctypes
import os
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(HERE)
os.environ["PATH"] = os.pathsep.join([os.path.join(HERE, "bin"), os.path.join(HERE, "venv", "Scripts"),
                                      os.environ.get("PATH", "")])

import i18n  # noqa: E402
from i18n import t  # noqa: E402

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QThread, QTimer, QUrl, Signal  # noqa: E402
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QKeySequence, QPainter, QPen, QShortcut  # noqa: E402
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer  # noqa: E402
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox,  # noqa: E402
                               QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)

ICON = os.path.join(HERE, "app.ico")
LOG_DIR = os.path.join(HERE, "logs")
PIPE_NAME = "AudioSeparatorNative-" + os.environ.get("USERNAME", "user")
APP_ID = "AudioSeparator.Native"
MODES = ["ins", "voc", "both"]
SEP_KEYS = ["roformer", "hp2", "hp5"]
ECHO_KEYS = ["none", "deecho"]
DENOISE_KEYS = ["none", "light", "medium", "strong"]
STEMS = ["orig", "instrumental", "vocals"]
STEM_LABEL_KEY = {"orig": "ui.a_orig", "instrumental": "ui.a_ins", "vocals": "ui.a_voc"}
# auto split by silence: silence = this many dB under the loudest part, cut only at silences >= min_silence s,
# drop segments < min_len s, re-cut segments > max_len s (0 = no limit), keep pad_ms of silence at each end
SPLIT_DEFAULTS = {"thresh_db": -40.0, "min_silence": 0.4, "min_len": 1.0, "max_len": 15.0, "pad_ms": 150}
SEG_COLS = ["seg.col_no", "seg.col_start", "seg.col_end", "seg.col_len", "seg.col_name"]

# ---------------------------------------------------------------- themes
# Every colour of the window lives here; the waveform reads the same table.
THEMES = {
    "light": {
        "bg": "#f4f3f8", "card": "#ffffff", "field": "#ffffff", "text": "#24212b", "sub": "#77727f",
        "border": "#e2dfea", "accent": "#5a4fcf", "accent_hover": "#4b41b8", "accent_text": "#ffffff",
        "soft": "#ecebfb", "progress": "#5a4fcf",
        "wave_bg": "#fafafd", "wave": "#5b5f9e", "wave_mid": "#d9d8e3", "ruler_bg": "#efeef4", "ruler": "#55515e",
        "sel": "#7b8ef0", "seg": "#ffb86b", "seg_on": "#f08a24", "seg_num": "#8a4a0a", "playhead": "#1fa067",
        "sel_a": "#2a6fe0", "sel_b": "#e0463c",
    },
    "dark": {
        "bg": "#16171c", "card": "#202229", "field": "#2a2d36", "text": "#e9e9ee", "sub": "#9a9cab",
        "border": "#33363f", "accent": "#2dd4bf", "accent_hover": "#5eead4", "accent_text": "#0d1f1c",
        "soft": "#1f3a37", "progress": "#2dd4bf",
        "wave_bg": "#191b21", "wave": "#5eead4", "wave_mid": "#2c2f38", "ruler_bg": "#1d1f26", "ruler": "#a5a8b6",
        "sel": "#60a5fa", "seg": "#f59e0b", "seg_on": "#fbbf24", "seg_num": "#fde68a", "playhead": "#f472b6",
        "sel_a": "#60a5fa", "sel_b": "#f87171",
    },
    "sakura": {
        "bg": "#fdf6f9", "card": "#ffffff", "field": "#ffffff", "text": "#3a2a33", "sub": "#9a7f8c",
        "border": "#f1dde6", "accent": "#e2668f", "accent_hover": "#cf5079", "accent_text": "#ffffff",
        "soft": "#fde8f0", "progress": "#e2668f",
        "wave_bg": "#fffafc", "wave": "#c45c86", "wave_mid": "#f3dfe8", "ruler_bg": "#fbeff4", "ruler": "#6e5562",
        "sel": "#9b8cf0", "seg": "#ffc48a", "seg_on": "#f39a3c", "seg_num": "#8a4a0a", "playhead": "#2f9e8f",
        "sel_a": "#6c5ce7", "sel_b": "#e0463c",
    },
}
THEME_KEYS = list(THEMES)
_theme = dict(THEMES["light"])


def C(key, alpha=None):
    """A colour of the current theme (alpha 0-255)."""
    c = QColor(_theme[key])
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def build_qss(th):
    return f"""
QMainWindow, QScrollArea, QScrollArea > QWidget > QWidget#root {{ background:{th['bg']}; }}
QWidget {{ color:{th['text']}; }}
QToolTip {{ background:{th['card']}; color:{th['text']}; border:1px solid {th['border']}; padding:4px; }}
QLabel#title {{ font-size:20px; font-weight:700; }}
QLabel#subtitle, QLabel#hint {{ color:{th['sub']}; }}
QLabel#small {{ color:{th['sub']}; font-size:11px; }}
QLabel#strong {{ font-weight:700; }}
QLabel#section {{ font-size:14px; font-weight:700; padding:2px 0; }}
QFrame#card, QGroupBox {{ background:{th['card']}; border:1px solid {th['border']}; border-radius:12px; }}
QGroupBox {{ margin-top:14px; padding:18px 12px 10px 12px; font-weight:700; }}
QGroupBox::title {{ subcontrol-origin:margin; subcontrol-position:top left; left:14px; top:4px; padding:0 6px;
  background:{th['card']}; color:{th['accent']}; }}
QToolButton#fold {{ border:none; background:transparent; font-weight:700; padding:2px 4px; color:{th['sub']}; }}
QToolButton#fold:hover {{ color:{th['accent']}; }}
QFrame#hero {{ background:{th['card']}; border:2px solid {th['accent']}; border-radius:14px; }}
QLineEdit, QComboBox, QDoubleSpinBox, QPlainTextEdit, QTableWidget {{
  background:{th['field']}; border:1px solid {th['border']}; border-radius:8px; padding:5px 8px;
  selection-background-color:{th['accent']}; selection-color:{th['accent_text']}; }}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {{ border:1px solid {th['accent']}; }}
QComboBox QAbstractItemView {{ background:{th['field']}; border:1px solid {th['border']};
  selection-background-color:{th['soft']}; selection-color:{th['text']}; }}
QPushButton, QToolButton {{ background:{th['field']}; border:1px solid {th['border']}; border-radius:8px;
  padding:6px 14px; }}
QPushButton:hover, QToolButton:hover {{ border-color:{th['accent']}; }}
QPushButton:disabled, QToolButton:disabled, QLabel:disabled, QRadioButton:disabled, QCheckBox:disabled {{
  color:{th['sub']}; }}
QPushButton:disabled {{ background:{th['bg']}; }}
QToolButton:checked {{ background:{th['soft']}; border-color:{th['accent']}; color:{th['accent']}; font-weight:700; }}
QPushButton#primary {{ background:{th['accent']}; color:{th['accent_text']}; border:none; font-weight:700; }}
QPushButton#primary:hover {{ background:{th['accent_hover']}; }}
QPushButton#primary:disabled {{ background:{th['border']}; color:{th['sub']}; }}
QPushButton#big {{ background:{th['accent']}; color:{th['accent_text']}; border:none; font-weight:700;
  font-size:15px; border-radius:10px; padding:8px 22px; }}
QPushButton#big:hover {{ background:{th['accent_hover']}; }}
QPushButton#big:disabled {{ background:{th['border']}; color:{th['sub']}; }}
QToolButton#play {{ border-radius:16px; min-width:32px; max-width:32px; min-height:32px; max-height:32px; padding:0;
  background:{th['soft']}; color:{th['accent']}; border:none; font-size:14px; }}
QToolButton#play:hover {{ background:{th['accent']}; color:{th['accent_text']}; }}
QProgressBar {{ background:{th['field']}; border:1px solid {th['border']}; border-radius:6px; min-height:12px;
  max-height:12px; }}
QProgressBar::chunk {{ background:{th['progress']}; border-radius:5px; }}
QSlider::groove:horizontal {{ height:6px; background:{th['border']}; border-radius:3px; }}
QSlider::sub-page:horizontal {{ background:{th['accent']}; border-radius:3px; }}
QSlider::handle:horizontal {{ background:{th['card']}; border:2px solid {th['accent']}; width:12px; height:12px;
  margin:-5px 0; border-radius:8px; }}
QHeaderView::section {{ background:{th['bg']}; color:{th['sub']}; border:none;
  border-bottom:1px solid {th['border']}; padding:6px; font-weight:700; }}
QTableWidget {{ gridline-color:{th['border']}; padding:0; }}
QTableWidget::item:selected {{ background:{th['soft']}; color:{th['text']}; }}
QRadioButton::indicator:checked, QCheckBox::indicator:checked {{ background:{th['accent']};
  border:2px solid {th['accent']}; }}
QRadioButton::indicator, QCheckBox::indicator {{ width:14px; height:14px; border:2px solid {th['border']};
  background:{th['field']}; }}
QRadioButton::indicator {{ border-radius:9px; }}
QCheckBox::indicator {{ border-radius:4px; }}
QScrollBar:vertical {{ background:transparent; width:10px; margin:0; }}
QScrollBar::handle:vertical {{ background:{th['border']}; border-radius:5px; min-height:30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height:0; width:0; }}
QWidget#page {{ background:{th['bg']}; }}
QStackedWidget, QStackedWidget > QWidget {{ background:{th['bg']}; }}
QFrame#topbar {{ background:{th['card']}; border-bottom:1px solid {th['border']}; }}
QFrame#sidebar {{ background:{th['card']}; border-right:1px solid {th['border']}; }}
QFrame#statusbar {{ background:{th['card']}; border-top:1px solid {th['border']}; }}
QPlainTextEdit#log {{ border:none; border-top:1px solid {th['border']}; border-radius:0;
  font-family:Consolas, monospace; font-size:12px; }}
QListWidget#history {{ background:transparent; border:none; outline:none; }}
QListWidget#history::item {{ padding:8px 10px; border-radius:8px; margin:1px 0; color:{th['text']}; }}
QListWidget#history::item:hover {{ background:{th['bg']}; }}
QListWidget#history::item:selected {{ background:{th['soft']}; color:{th['accent']}; }}
QLabel#songtitle {{ font-size:19px; font-weight:700; }}
QLabel#bigicon {{ font-size:30px; }}
QFrame#rule {{ background:{th['border']}; border:none; }}
QFrame#drop {{ border:2px dashed {th['border']}; border-radius:12px; background:{th['bg']}; }}
QFrame#drop[active="true"] {{ border:2px solid {th['accent']}; background:{th['soft']}; }}
QFrame#soft {{ background:{th['bg']}; border:1px solid {th['border']}; border-radius:12px; }}
QToolButton#seg {{ padding:10px 12px; border-radius:10px; font-size:13px; background:{th['card']}; }}
QToolButton#seg:checked {{ background:{th['accent']}; color:{th['accent_text']}; border-color:{th['accent']}; }}
QToolButton#ms {{ min-width:26px; max-width:26px; min-height:24px; max-height:24px; padding:0; font-weight:700;
  border-radius:6px; }}
QToolButton#ms[kind="m"]:checked {{ background:#e0463c; color:#ffffff; border-color:#e0463c; }}
QToolButton#ms[kind="s"]:checked {{ background:#f2b632; color:#3a2a00; border-color:#f2b632; }}
QToolButton#bigplay {{ border-radius:22px; min-width:44px; max-width:44px; min-height:44px; max-height:44px;
  padding:0; background:{th['accent']}; color:{th['accent_text']}; border:none; font-size:17px; }}
QToolButton#bigplay:hover {{ background:{th['accent_hover']}; }}
QToolButton#bigplay:disabled {{ background:{th['border']}; color:{th['sub']}; }}
QTabWidget::pane {{ border:1px solid {th['border']}; border-radius:12px; background:{th['card']}; top:-1px; }}
QTabWidget > QWidget > QWidget {{ background:{th['card']}; }}
QTabBar::tab {{ background:transparent; padding:8px 18px; margin-right:4px; border:none;
  border-bottom:3px solid transparent; color:{th['sub']}; font-weight:700; font-size:13px; }}
QTabBar::tab:selected {{ color:{th['accent']}; border-bottom:3px solid {th['accent']}; }}
QTabBar::tab:hover {{ color:{th['text']}; }}
QProgressBar#bigbar {{ min-height:16px; max-height:16px; border-radius:8px; }}
QProgressBar#bigbar::chunk {{ border-radius:7px; }}
QPushButton#link {{ border:none; background:transparent; color:{th['accent']}; font-weight:700; padding:4px; }}
QPushButton#link:hover {{ text-decoration:underline; }}
QLabel#files {{ background:{th['bg']}; border:1px solid {th['border']}; border-radius:8px; padding:10px; }}
"""


def _arrow_files(th):
    """Small SVG arrows in the theme's colour for combo boxes and spin boxes (Qt can't tint them)."""
    import tempfile

    d = os.path.join(tempfile.gettempdir(), "audio_separator_ui")
    os.makedirs(d, exist_ok=True)
    out = {}
    for name, pts in (("down", "2,4 6,8 10,4"), ("up", "2,8 6,4 10,8")):
        path = os.path.join(d, f"{name}_{th['sub'].lstrip('#')}.svg")
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12"><polyline points="{pts}" '
                        f'fill="none" stroke="{th["sub"]}" stroke-width="1.8" stroke-linecap="round" '
                        f'stroke-linejoin="round"/></svg>')
        out[name] = path.replace("\\", "/")
    return out


def apply_theme(app, name=None):
    name = name if name in THEMES else i18n.get_setting("theme", "light")
    if name not in THEMES:
        name = "light"
    _theme.clear()
    _theme.update(THEMES[name])
    app.setStyle("Fusion")
    a = _arrow_files(_theme)
    app.setStyleSheet(build_qss(_theme) + f"""
QComboBox::drop-down {{ border:none; width:26px; }}
QComboBox::down-arrow {{ image:url({a['down']}); width:12px; height:12px; }}
QDoubleSpinBox {{ padding-right:24px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ border:none; width:22px; background:transparent; }}
QDoubleSpinBox::up-arrow {{ image:url({a['up']}); width:10px; height:10px; }}
QDoubleSpinBox::down-arrow {{ image:url({a['down']}); width:10px; height:10px; }}
""")
    return name


def _setup_log():
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, "native.log")
    try:
        if os.path.getsize(path) > 2 * 2**20:
            os.replace(path, path + ".old")
    except OSError:
        pass
    f = open(path, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None or not sys.stdout.isatty():
        sys.stdout = f
        sys.stderr = f
    return f


def fmt_t(sec):
    m, s = divmod(max(0.0, sec), 60)
    return f"{int(m)}:{s:05.2f}"


def parse_t(text):
    """'1:23.45', '83.45' or '1:02:03' -> seconds; None if it is not a time."""
    try:
        secs = 0.0
        for x in str(text).strip().replace("：", ":").split(":"):
            secs = secs * 60 + float(x)
        return secs if secs >= 0 else None
    except ValueError:
        return None


# ---------------------------------------------------------------- worker
class Worker(QThread):
    progress = Signal(float, str)
    ok = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.job = None
        self._cancel_early = False

    def run(self):
        import core

        self.job = core.Job(lambda f, s: self.progress.emit(f, s))
        if self._cancel_early:
            self.job.cancel()
        try:
            self.ok.emit(self.fn(self.job))
        except core.Cancelled:
            self.cancelled.emit()
        except core.UserError as e:
            self.failed.emit(str(e))
        except Exception as e:
            if self.job.cancelled:
                self.cancelled.emit()
                return
            traceback.print_exc()
            self.failed.emit(t("nat.unexpected", err=f"{type(e).__name__}: {e}"))

    def cancel(self):
        self._cancel_early = True
        if self.job:
            self.job.cancel()


# ---------------------------------------------------------------- waveform
class Waveform(QWidget):
    selectionChanged = Signal()
    seekRequested = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.env_min = self.env_max = None
        self.block, self.sr, self.dur = 256, 44100, 0.0
        self.view = [0.0, 0.0]
        self.sel = None
        self.playhead = None
        self.segs = []  # [(start, end)] of the segment list, drawn as bands
        self.active = None  # index of the highlighted segment
        self._press = None

    def load(self, path):
        import numpy as np
        import soundfile as sf

        y, sr = sf.read(path, dtype="float32", always_2d=True)
        y = y.mean(axis=1)
        n = len(y) // self.block * self.block
        blocks = y[:n].reshape(-1, self.block) if n else np.zeros((1, self.block), np.float32)
        peak = float(np.max(np.abs(y))) if len(y) else 1.0
        peak = peak or 1.0
        self.env_min, self.env_max = blocks.min(axis=1) / peak, blocks.max(axis=1) / peak
        self.sr, self.dur = sr, len(y) / sr
        self.view = [0.0, self.dur]
        self.sel, self.playhead = None, None
        self.selectionChanged.emit()
        self.update()

    def clear(self):
        self.env_min = self.env_max = None
        self.dur, self.sel, self.playhead = 0.0, None, None
        self.selectionChanged.emit()
        self.update()

    def _t_of(self, x):
        v0, v1 = self.view
        return max(0.0, min(self.dur, v0 + (x / max(1, self.width())) * (v1 - v0)))

    def _x_of(self, tm):
        v0, v1 = self.view
        return (tm - v0) / max(1e-9, v1 - v0) * self.width()

    def set_playhead(self, tm):
        self.playhead = tm
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, C("wave_bg"))
        ruler = 22
        top, bot = 4, h - ruler
        mid, half = (top + bot) / 2, (bot - top) / 2
        if self.env_min is None or self.dur <= 0:
            p.setPen(C("sub"))
            p.drawText(self.rect(), Qt.AlignCenter, t("nat.no_result"))
            return
        v0, v1 = self.view
        for i, (a, b) in enumerate(self.segs):
            if b < v0 or a > v1:
                continue
            on = i == self.active
            xa, xb = self._x_of(a), self._x_of(b)
            p.fillRect(QRectF(xa, top, xb - xa, bot - top), C("seg", 120 if on else 50))
            p.fillRect(QRectF(xa, top, xb - xa, 5), C("seg_on") if on else C("seg"))
            if xb - xa > 16:
                p.setPen(C("seg_num"))
                p.drawText(QPointF(xa + 3, top + 18), str(i + 1))
        if self.sel:
            a, b = self.sel
            p.fillRect(QRectF(self._x_of(a), top, self._x_of(b) - self._x_of(a), bot - top), C("sel", 80))
        bps = self.sr / self.block  # envelope blocks per second
        i0, i1 = int(v0 * bps), max(int(v0 * bps) + 1, int(v1 * bps))
        n = len(self.env_min)
        p.setPen(QPen(C("wave"), 1))
        for x in range(w):
            a = i0 + (i1 - i0) * x // w
            b = max(a + 1, i0 + (i1 - i0) * (x + 1) // w)
            if a >= n:
                break
            lo, hi = float(self.env_min[a:b].min()), float(self.env_max[a:b].max())
            p.drawLine(QPointF(x, mid - hi * half), QPointF(x, mid - lo * half))
        p.setPen(C("wave_mid"))
        p.drawLine(0, int(mid), w, int(mid))
        if self.sel:
            for tm, col in ((self.sel[0], C("sel_a")), (self.sel[1], C("sel_b"))):
                p.setPen(QPen(col, 2))
                p.drawLine(QPointF(self._x_of(tm), top), QPointF(self._x_of(tm), bot))
        if self.playhead is not None and v0 <= self.playhead <= v1:
            p.setPen(QPen(C("playhead"), 2))
            p.drawLine(QPointF(self._x_of(self.playhead), top), QPointF(self._x_of(self.playhead), bot))
        p.fillRect(0, bot, w, ruler, C("ruler_bg"))
        span = max(1e-6, v1 - v0)
        step = next((s for s in (0.1, 0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600) if span / s <= 10), 1200)
        tm = (int(v0 / step) + (1 if v0 % step else 0)) * step
        p.setPen(C("ruler"))
        while tm <= v1:
            x = self._x_of(tm)
            p.drawLine(QPointF(x, bot), QPointF(x, bot + 5))
            p.drawText(QPointF(x + 3, bot + 17), fmt_t(tm))
            tm += step

    def mousePressEvent(self, e):
        if self.dur <= 0 or e.button() != Qt.LeftButton:
            return
        self._press = e.position().x()
        self._press_t = self._t_of(self._press)

    def mouseMoveEvent(self, e):
        if self._press is None:
            return
        if abs(e.position().x() - self._press) >= 3:
            b = self._t_of(e.position().x())
            self.sel = sorted((self._press_t, b))
            self.selectionChanged.emit()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._press is None:
            return
        if abs(e.position().x() - self._press) < 3:
            self.seekRequested.emit(self._press_t)
        self._press = None

    def mouseDoubleClickEvent(self, _e):
        self.view = [0.0, self.dur]
        self.update()

    def show_range(self, a, b):
        """Selects [a, b] and scrolls the view to it when it is off screen (keeps the zoom)."""
        self.sel = [a, b]
        v0, v1 = self.view
        span = v1 - v0
        if b - a > span:
            self.view = [0.0, self.dur]
        elif a < v0 or b > v1:
            c = max(0.0, min(self.dur - span, (a + b) / 2 - span / 2))
            self.view = [c, c + span]
        self.selectionChanged.emit()
        self.update()

    def wheelEvent(self, e):
        if self.dur <= 0:
            return
        v0, v1 = self.view
        c = self._t_of(e.position().x())
        k = 0.8 if e.angleDelta().y() > 0 else 1.25
        span = max(0.2, min(self.dur, (v1 - v0) * k))
        a = max(0.0, min(self.dur - span, c - (c - v0) * span / max(1e-9, v1 - v0)))
        self.view = [a, a + span]
        self.update()


# ---------------------------------------------------------------- player row
class PlayerRow(QWidget):
    started = Signal(object)
    position = Signal(float)

    def __init__(self, key, parent=None):
        super().__init__(parent)
        self.key = key
        self.path = None
        self.stop_at = None
        self.player = QMediaPlayer(self)
        self.out = QAudioOutput(self)
        self.player.setAudioOutput(self.out)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.label.setMinimumWidth(170)
        self.btn = QToolButton()
        self.btn.setText("▶")
        self.btn.setObjectName("play")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 0)
        self.time = QLabel("0:00.00 / 0:00.00")
        self.time.setMinimumWidth(130)
        self.name = QLabel()
        self.name.setObjectName("hint")
        for wdg in (self.label, self.btn, self.slider, self.time):
            lay.addWidget(wdg)
        lay.setStretch(2, 1)
        self.btn.clicked.connect(self.toggle)
        self.slider.sliderMoved.connect(lambda v: self.player.setPosition(v))
        self.player.positionChanged.connect(self._pos)
        self.player.durationChanged.connect(lambda d: (self.slider.setRange(0, d), self._pos(self.player.position())))
        self.player.playbackStateChanged.connect(
            lambda s: self.btn.setText("⏸" if s == QMediaPlayer.PlayingState else "▶"))
        self.set_path(None)

    def set_path(self, path):
        self.player.stop()
        self.player.setSource(QUrl.fromLocalFile(path) if path else QUrl())
        self.path = path
        self.setEnabled(bool(path))
        if not path:
            self.slider.setRange(0, 0)
            self.time.setText("0:00.00 / 0:00.00")

    def toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.stop_at = None
            self.play()

    def play(self):
        self.started.emit(self)
        self.player.play()

    def play_range(self, a, b):
        self.player.setPosition(int(a * 1000))
        self.stop_at = b
        self.play()

    def _pos(self, ms):
        if not self.slider.isSliderDown():
            self.slider.setValue(ms)
        self.time.setText(f"{fmt_t(ms / 1000)} / {fmt_t(self.player.duration() / 1000)}")
        self.position.emit(ms / 1000)
        if self.stop_at is not None and ms / 1000 >= self.stop_at:
            self.stop_at = None
            self.player.pause()


# ---------------------------------------------------------------- history (最近處理的歌)
HISTORY = os.path.join(HERE, "history.json")
HISTORY_MAX = 30


def history_load():
    import json

    try:
        with open(HISTORY, encoding="utf-8") as f:
            data = json.load(f)
        return [h for h in data if isinstance(h, dict) and h.get("out")]
    except (OSError, ValueError):
        return []


def history_save(items):
    import json

    try:
        tmp = HISTORY + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items[:HISTORY_MAX], f, ensure_ascii=False, indent=1)
        os.replace(tmp, HISTORY)
    except OSError:
        traceback.print_exc()


def history_add(res):
    items = [h for h in history_load() if os.path.normcase(h["out"]) != os.path.normcase(res["out"])]
    items.insert(0, {"base": res.get("base", ""), "out": res["out"], "orig": res.get("orig"),
                     "src": res.get("src"), "stems": dict(res.get("stems", {})),
                     "time": time.strftime("%Y-%m-%d %H:%M")})
    history_save(items)
    return items


# ---------------------------------------------------------------- mixer
class MiniWave(QWidget):
    """A small whole-song waveform for one mixer lane; click = jump there."""
    seek = Signal(float)
    BINS = 1200

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(46)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.peaks = None
        self.dur = 0.0
        self.playhead = 0.0
        self.dim = False
        self.empty_text = ""
        self._cache = None

    def load(self, path):
        import numpy as np
        import soundfile as sf

        self.peaks, self.dur, self.playhead = None, 0.0, 0.0
        if path:
            info = sf.info(path)
            n = info.frames
            if n > 0:
                bs = max(1, -(-n // self.BINS))
                pk = [float(np.abs(b).max()) if len(b) else 0.0
                      for b in sf.blocks(path, blocksize=bs, dtype="float32", always_2d=True)]
                a = np.array(pk or [0.0], np.float32)
                self.peaks = a / (float(a.max()) or 1.0)
                self.dur = n / info.samplerate
        self.invalidate()

    def invalidate(self):
        self._cache = None
        self.update()

    def set_playhead(self, sec):
        self.playhead = sec
        self.update()

    def _render(self, w, h):
        from PySide6.QtGui import QPixmap

        pm = QPixmap(max(1, w), max(1, h))
        pm.fill(C("wave_bg"))
        p = QPainter(pm)
        mid, n = h / 2, len(self.peaks)
        p.setPen(QPen(C("sub", 110) if self.dim else C("wave"), 1))
        for x in range(w):
            a = x * n // w
            b = max(a + 1, (x + 1) * n // w)
            v = max(0.5, float(self.peaks[a:b].max()) * (mid - 3))
            p.drawLine(QPointF(x + 0.5, mid - v), QPointF(x + 0.5, mid + v))
        p.end()
        return pm

    def paintEvent(self, _e):
        p = QPainter(self)
        w, h = self.width(), self.height()
        if self.peaks is None:
            p.fillRect(0, 0, w, h, C("wave_bg"))
            p.setPen(C("sub"))
            p.drawText(self.rect(), Qt.AlignCenter, self.empty_text)
            return
        key = (w, h, self.dim, _theme["wave"], _theme["wave_bg"])
        if not self._cache or self._cache[0] != key:
            self._cache = (key, self._render(w, h))
        p.drawPixmap(0, 0, self._cache[1])
        if self.dur > 0:
            x = min(w, self.playhead / self.dur * w)
            p.fillRect(QRectF(0, 0, x, h), C("accent", 30))
            p.setPen(QPen(C("playhead"), 2))
            p.drawLine(QPointF(x, 0), QPointF(x, h))

    def mousePressEvent(self, e):
        if self.dur > 0 and e.button() == Qt.LeftButton:
            self.seek.emit(max(0.0, min(self.dur, e.position().x() / max(1, self.width()) * self.dur)))


class Lane(QWidget):
    """One mixer track: name, M (mute), S (solo), volume, small waveform."""
    changed = Signal()

    def __init__(self, key, parent=None):
        super().__init__(parent)
        self.key = key
        self.path = None
        self.player = QMediaPlayer(self)
        self.out = QAudioOutput(self)
        self.player.setAudioOutput(self.out)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.name = QLabel()
        self.name.setObjectName("strong")
        self.m, self.s = QToolButton(), QToolButton()
        for b, txt in ((self.m, "M"), (self.s, "S")):
            b.setText(txt)
            b.setCheckable(True)
            b.setObjectName("ms")
            b.setProperty("kind", txt.lower())
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(100)
        self.vol.setFixedWidth(90)
        self.wave = MiniWave()
        for wdg in (self.name, self.m, self.s, self.vol):
            lay.addWidget(wdg)
        lay.addWidget(self.wave, 1)
        self.m.toggled.connect(lambda _v: self.changed.emit())
        self.s.toggled.connect(lambda _v: self.changed.emit())
        self.vol.valueChanged.connect(lambda _v: self.changed.emit())

    def set_path(self, path):
        self.player.stop()
        self.player.setSource(QUrl.fromLocalFile(path) if path else QUrl())
        self.path = path
        try:
            self.wave.load(path)
        except Exception:
            traceback.print_exc()
            self.wave.load(None)
        for wdg in (self.m, self.s, self.vol, self.name):
            wdg.setEnabled(bool(path))


class Mixer(QFrame):
    """The three tracks play together on one timeline; mute / solo / volume per track."""
    started = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 12, 16, 14)
        v.setSpacing(8)
        head = QHBoxLayout()
        self.title = QLabel()
        self.title.setObjectName("section")
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        head.addWidget(self.title)
        head.addSpacing(10)
        head.addWidget(self.hint, 1)
        v.addLayout(head)
        tr = QHBoxLayout()
        tr.setSpacing(12)
        self.play_btn = QToolButton()
        self.play_btn.setObjectName("bigplay")
        self.play_btn.setText("▶")
        self.time = QLabel("0:00.00 / 0:00.00")
        self.time.setObjectName("strong")
        self.time.setMinimumWidth(150)
        self.pos = QSlider(Qt.Horizontal)
        self.pos.setRange(0, 0)
        tr.addWidget(self.play_btn)
        tr.addWidget(self.time)
        tr.addWidget(self.pos, 1)
        v.addLayout(tr)
        self.lanes = {k: Lane(k) for k in STEMS}
        for lane in self.lanes.values():
            v.addWidget(lane)
            lane.changed.connect(self._apply_gain)
            lane.wave.seek.connect(self.seek)
            pl = lane.player
            pl.positionChanged.connect(lambda ms, ln=lane: ln is self._master and self._pos(ms))
            pl.durationChanged.connect(lambda d, ln=lane: ln is self._master and self._dur(d))
            pl.playbackStateChanged.connect(lambda s, ln=lane: ln is self._master and self._state(s))
            pl.mediaStatusChanged.connect(lambda s, ln=lane: ln is self._master and self._media(s))
        self._master = None
        self.sync = QTimer(self)
        self.sync.setInterval(300)
        self.sync.timeout.connect(self._resync)
        self.play_btn.clicked.connect(self.toggle)
        self.pos.sliderMoved.connect(lambda ms: self.seek(ms / 1000))
        self.set_paths({})

    def _active(self):
        return [ln for ln in self.lanes.values() if ln.path]

    def set_paths(self, paths):
        self.pause()
        for k, lane in self.lanes.items():
            lane.set_path(paths.get(k))
            lane.s.setChecked(False)
            lane.vol.setValue(100)
        self._master = next((self.lanes[k] for k in ("instrumental", "vocals", "orig") if self.lanes[k].path), None)
        # the original is muted at first, so the play button plays the separated result
        self.lanes["orig"].m.setChecked(self._master is not self.lanes["orig"])
        for k in ("instrumental", "vocals"):
            self.lanes[k].m.setChecked(False)
        self.pos.setRange(0, 0)
        self._apply_gain()
        self._pos(0)
        self.play_btn.setEnabled(bool(self._master))
        self.pos.setEnabled(bool(self._master))

    def playing(self):
        return bool(self._master) and self._master.player.playbackState() == QMediaPlayer.PlayingState

    def toggle(self):
        if self.playing():
            self.pause()
        else:
            self.play()

    def play(self):
        if not self._master:
            return
        self.started.emit()
        ms = self._master.player.position()
        for ln in self._active():
            if ln is not self._master:
                ln.player.setPosition(ms)
            ln.player.play()
        self.sync.start()

    def pause(self):
        self.sync.stop()
        for ln in self._active():
            ln.player.pause()

    def seek(self, sec):
        ms = int(sec * 1000)
        for ln in self._active():
            ln.player.setPosition(ms)
        self._pos(ms)

    def _resync(self):
        if not self.playing():
            self.sync.stop()
            return
        ms = self._master.player.position()
        for ln in self._active():
            if ln is self._master:
                continue
            if ln.player.playbackState() != QMediaPlayer.PlayingState:
                if ms < ln.player.duration():
                    ln.player.setPosition(ms)
                    ln.player.play()
            elif abs(ln.player.position() - ms) > 80:
                ln.player.setPosition(ms)

    def _apply_gain(self):
        solo = any(ln.s.isChecked() for ln in self._active())
        for ln in self.lanes.values():
            on = bool(ln.path) and (ln.s.isChecked() if solo else not ln.m.isChecked())
            ln.out.setVolume(ln.vol.value() / 100 if on else 0.0)
            if ln.wave.dim != (not on):
                ln.wave.dim = not on
                ln.wave.invalidate()

    def _pos(self, ms):
        if not self.pos.isSliderDown():
            self.pos.setValue(ms)
        dur = self._master.player.duration() if self._master else 0
        self.time.setText(f"{fmt_t(ms / 1000)} / {fmt_t(dur / 1000)}")
        for ln in self.lanes.values():
            ln.wave.set_playhead(ms / 1000)

    def _dur(self, d):
        self.pos.setRange(0, d)
        self._pos(self._master.player.position())

    def _state(self, s):
        self.play_btn.setText("⏸" if s == QMediaPlayer.PlayingState else "▶")

    def _media(self, s):
        if s == QMediaPlayer.EndOfMedia:
            self.pause()
            self.seek(0)

    def release(self):
        self.set_paths({})


# ---------------------------------------------------------------- main window
class Tabs(QTabWidget):
    """Tabs whose height follows the open tab (QTabWidget alone is as tall as its tallest tab)."""

    def _fit(self, base, hint):
        w = self.currentWidget()
        if not w:
            return base
        h = self.tabBar().sizeHint().height() + hint(w).height() + 6
        return QSize(base.width(), h)

    def sizeHint(self):
        return self._fit(super().sizeHint(), lambda w: w.sizeHint())

    def minimumSizeHint(self):
        return self._fit(super().minimumSizeHint(), lambda w: w.minimumSizeHint())

    def heightForWidth(self, width):
        w = self.currentWidget()
        if not w:
            return super().heightForWidth(width)
        h = w.heightForWidth(width - 4) if w.hasHeightForWidth() else -1
        return self.tabBar().sizeHint().height() + (h if h > 0 else w.sizeHint().height()) + 6


PAGE_IMPORT, PAGE_WORK, PAGE_RESULT = 0, 1, 2


def _vscroll(widget):
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setFrameShape(QFrame.NoFrame)
    sc.setWidget(widget)
    return sc


def _centered(inner, max_w):
    """inner in the middle of a full-width page, at most max_w wide."""
    page = QWidget()
    page.setObjectName("page")
    h = QHBoxLayout(page)
    h.setContentsMargins(24, 18, 24, 18)
    h.addStretch(1)
    inner.setMaximumWidth(max_w)
    h.addWidget(inner, 12)
    h.addStretch(1)
    return page


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowIcon(QIcon(ICON))
        self.resize(1240, 880)
        self.setAcceptDrops(True)
        self.file = None
        self.result = None
        self.worker = None
        self._busy = False
        self._page_job = False
        self.segs = []  # [[start, end, name]] in seconds
        self._filling = False
        self.history = history_load()

        root = QWidget()
        root.setObjectName("root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- top bar: title, theme, language
        topw = QFrame()
        topw.setObjectName("topbar")
        top = QHBoxLayout(topw)
        top.setContentsMargins(18, 10, 18, 10)
        self.title = QLabel()
        self.title.setObjectName("title")
        self.subtitle = QLabel()
        self.subtitle.setObjectName("subtitle")
        top.addWidget(self.title)
        top.addWidget(self.subtitle)
        top.addStretch(1)
        self.theme_label = QLabel()
        self.theme_label.setObjectName("hint")
        self.theme_combo = QComboBox()
        self.theme_combo.setMinimumWidth(130)
        top.addWidget(self.theme_label)
        top.addWidget(self.theme_combo)
        top.addSpacing(14)
        self.lang_group = QButtonGroup(self)
        for code, label in (("zh-TW", "中文"), ("en", "English")):
            b = QToolButton()
            b.setText(label)
            b.setCheckable(True)
            b.setProperty("lang", code)
            b.setMinimumWidth(72)
            b.setChecked(code == i18n.get_lang())
            self.lang_group.addButton(b)
            top.addWidget(b)
        self.lang_group.buttonClicked.connect(lambda b: self.set_language(b.property("lang")))
        self.theme_combo.currentIndexChanged.connect(lambda _i: self.set_theme(self.theme_combo.currentData()))
        outer.addWidget(topw)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addLayout(body, 1)

        # ---- sidebar: recent songs
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(240)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 14, 12, 12)
        sl.setSpacing(6)
        self.hist_title = QLabel()
        self.hist_title.setObjectName("section")
        self.hist_list = QListWidget()
        self.hist_list.setObjectName("history")
        self.hist_list.setWordWrap(True)
        self.hist_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.hist_empty = QLabel()
        self.hist_empty.setObjectName("hint")
        self.hist_empty.setWordWrap(True)
        self.new_btn = QPushButton()
        sl.addWidget(self.new_btn)
        sl.addSpacing(6)
        sl.addWidget(self.hist_title)
        sl.addWidget(self.hist_empty)
        sl.addWidget(self.hist_list, 1)
        body.addWidget(side)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)

        # ================= page 0: import
        col = QWidget()
        cv = QVBoxLayout(col)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(12)
        self.import_title = QLabel()
        self.import_title.setObjectName("songtitle")
        cv.addWidget(self.import_title)

        self.yt_box = QFrame()  # one source box: link or file
        self.yt_box.setObjectName("hero")
        yl = QVBoxLayout(self.yt_box)
        yl.setContentsMargins(18, 14, 18, 16)
        yl.setSpacing(8)
        self.yt_label = QLabel()
        self.yt_label.setObjectName("strong")
        self.yt_url = QLineEdit()
        self.yt_url.setMinimumHeight(40)
        self.yt_url.setClearButtonEnabled(True)
        fu = self.yt_url.font()
        fu.setPointSize(11)
        self.yt_url.setFont(fu)
        yl.addWidget(self.yt_label)
        yl.addWidget(self.yt_url)
        orr = QHBoxLayout()
        self.or_label = QLabel()
        self.or_label.setObjectName("hint")
        self.or_label.setAlignment(Qt.AlignCenter)
        for i in range(3):
            if i == 1:
                orr.addWidget(self.or_label)
            else:
                ln = QFrame()
                ln.setObjectName("rule")
                ln.setFixedHeight(1)
                orr.addWidget(ln, 1)
        yl.addLayout(orr)
        self.drop_box = QFrame()
        self.drop_box.setObjectName("drop")
        dl = QHBoxLayout(self.drop_box)
        dl.setContentsMargins(14, 12, 14, 12)
        self.drop_icon = QLabel("🎵")
        self.drop_icon.setObjectName("bigicon")
        self.file_label = QLabel()
        self.file_label.setObjectName("strong")
        self.drop_hint = QLabel()
        self.drop_hint.setObjectName("hint")
        self.drop_hint.setWordWrap(True)
        self.open_btn = QPushButton()
        dl.addWidget(self.drop_icon)
        fl = QVBoxLayout()
        fl.addWidget(self.file_label)
        fl.addWidget(self.drop_hint)
        dl.addLayout(fl, 1)
        dl.addWidget(self.open_btn)
        yl.addWidget(self.drop_box)
        cv.addWidget(self.yt_box)

        self.mode_label = QLabel()
        self.mode_label.setObjectName("strong")
        cv.addWidget(self.mode_label)
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_btns = {}
        for k in MODES:
            b = QToolButton()
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setChecked(k == "ins")
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.mode_group.addButton(b)
            self.mode_btns[k] = b
            mode_row.addWidget(b)
        cv.addLayout(mode_row)

        self.adv_btn = QToolButton()
        self.adv_btn.setObjectName("fold")
        self.adv_btn.setCheckable(True)
        cv.addWidget(self.adv_btn, 0, Qt.AlignLeft)
        self.opt_box = QFrame()
        self.opt_box.setObjectName("card")
        ol = QGridLayout(self.opt_box)
        ol.setContentsMargins(16, 12, 16, 12)
        ol.setVerticalSpacing(8)
        self.model_label = QLabel()
        self.model_combo = QComboBox()
        self.extra_label = QLabel()
        self.mp3 = QCheckBox("MP3")
        self.flac = QCheckBox("FLAC")
        self.voc_label = QLabel()
        self.voc_label.setObjectName("hint")
        self.echo_label, self.den_label = QLabel(), QLabel()
        self.echo_combo, self.den_combo = QComboBox(), QComboBox()
        ol.addWidget(self.model_label, 0, 0)
        ol.addWidget(self.model_combo, 0, 1)
        ex = QHBoxLayout()
        ex.setSpacing(12)
        ex.addSpacing(16)
        ex.addWidget(self.extra_label)
        ex.addWidget(self.mp3)
        ex.addWidget(self.flac)
        ex.addStretch(1)
        ol.addLayout(ex, 0, 2, 1, 2)
        ol.addWidget(self.voc_label, 1, 0, 1, 4)
        vr = QHBoxLayout()
        vr.addWidget(self.echo_label)
        vr.addWidget(self.echo_combo)
        vr.addSpacing(20)
        vr.addWidget(self.den_label)
        vr.addWidget(self.den_combo)
        vr.addStretch(1)
        ol.addLayout(vr, 2, 0, 1, 4)
        self.yt_adv_label = QLabel()
        self.yt_adv_label.setObjectName("hint")
        ol.addWidget(self.yt_adv_label, 3, 0, 1, 4)
        self.yt_from, self.yt_to = QLineEdit(), QLineEdit()
        for w_ in (self.yt_from, self.yt_to):
            w_.setMaximumWidth(130)
        self.yt_from_l, self.yt_to_l = QLabel(), QLabel()
        self.yt_dl = QPushButton()
        self.yt_upd = QPushButton()
        r2 = QHBoxLayout()
        for w_ in (self.yt_from_l, self.yt_from, self.yt_to_l, self.yt_to):
            r2.addWidget(w_)
        r2.addStretch(1)
        r2.addWidget(self.yt_dl)
        r2.addWidget(self.yt_upd)
        ol.addLayout(r2, 4, 0, 1, 4)
        ol.setColumnStretch(1, 1)
        self.opt_box.setVisible(False)
        cv.addWidget(self.opt_box)

        self.start_btn = QPushButton()
        self.start_btn.setObjectName("big")
        self.start_btn.setMinimumHeight(54)
        cv.addWidget(self.start_btn)
        self.yt_note = QLabel()
        self.yt_note.setWordWrap(True)
        self.yt_note.setObjectName("small")
        cv.addWidget(self.yt_note)
        self.back_btn = QPushButton()
        self.back_btn.setObjectName("link")
        cv.addWidget(self.back_btn, 0, Qt.AlignRight)
        cv.addStretch(1)
        self.stack.addWidget(_vscroll(_centered(col, 780)))

        # ================= page 1: working
        wk = QWidget()
        wv = QVBoxLayout(wk)
        wv.setSpacing(14)
        wv.addStretch(2)
        self.work_icon = QLabel("🎧")
        self.work_icon.setObjectName("bigicon")
        self.work_icon.setAlignment(Qt.AlignCenter)
        self.work_title = QLabel()
        self.work_title.setObjectName("songtitle")
        self.work_title.setAlignment(Qt.AlignCenter)
        self.work_title.setWordWrap(True)
        self.big_bar = QProgressBar()
        self.big_bar.setObjectName("bigbar")
        self.big_bar.setRange(0, 1000)
        self.big_bar.setTextVisible(False)
        self.big_status = QLabel()
        self.big_status.setAlignment(Qt.AlignCenter)
        self.big_status.setWordWrap(True)
        self.work_hint = QLabel()
        self.work_hint.setObjectName("hint")
        self.work_hint.setAlignment(Qt.AlignCenter)
        self.work_hint.setWordWrap(True)
        self.cancel_big = QPushButton()
        self.cancel_big.setMinimumWidth(160)
        for w_ in (self.work_icon, self.work_title, self.big_bar, self.big_status):
            wv.addWidget(w_)
        wv.addWidget(self.cancel_big, 0, Qt.AlignCenter)
        wv.addWidget(self.work_hint)
        wv.addStretch(3)
        self.stack.addWidget(_centered(wk, 640))

        # ================= page 2: result
        rs = QWidget()
        rv = QVBoxLayout(rs)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(12)
        hd = QHBoxLayout()
        self.song_title = QLabel()
        self.song_title.setObjectName("songtitle")
        self.song_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.open_dir_btn = QPushButton()
        self.next_btn = QPushButton()
        self.next_btn.setObjectName("primary")
        hd.addWidget(self.song_title, 1)
        hd.addWidget(self.open_dir_btn)
        hd.addWidget(self.next_btn)
        rv.addLayout(hd)
        self.mixer = Mixer()
        rv.addWidget(self.mixer)

        self.tabs = Tabs()
        self.tabs.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.tabs.setDocumentMode(False)
        # -- tab: cut clips
        clip = QWidget()
        cl = QVBoxLayout(clip)
        cl.setContentsMargins(14, 12, 14, 14)
        cl.setSpacing(8)
        cr = QHBoxLayout()
        self.track_label = QLabel()
        self.track_combo = QComboBox()
        cr.addWidget(self.track_label)
        cr.addWidget(self.track_combo)
        self.wave_help = QLabel()
        self.wave_help.setObjectName("hint")
        self.wave_help.setWordWrap(True)
        cr.addSpacing(16)
        cr.addWidget(self.wave_help, 1)
        cl.addLayout(cr)
        self.wave = Waveform()
        cl.addWidget(self.wave)
        self.clip_player = PlayerRow("clip")
        cl.addWidget(self.clip_player)
        sr_ = QHBoxLayout()
        self.sel_label = QLabel()
        self.sel_label.setObjectName("strong")
        self.preview_btn = QPushButton()
        self.add_seg_btn = QPushButton()
        self.save_sel_btn = QPushButton()
        sr_.addWidget(self.sel_label, 1)
        for b in (self.preview_btn, self.add_seg_btn, self.save_sel_btn):
            sr_.addWidget(b)
        cl.addLayout(sr_)

        segrow = QHBoxLayout()
        segrow.setSpacing(14)
        left = QVBoxLayout()
        self.seg_title = QLabel()
        self.seg_title.setObjectName("section")
        left.addWidget(self.seg_title)
        self.seg_table = QTableWidget(0, len(SEG_COLS))
        self.seg_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.seg_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.seg_table.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed
                                       | QAbstractItemView.AnyKeyPressed)
        self.seg_table.verticalHeader().setVisible(False)
        self.seg_table.setMinimumHeight(200)
        hh = self.seg_table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Interactive)
        hh.setSectionResizeMode(4, QHeaderView.Stretch)
        left.addWidget(self.seg_table, 1)
        self.seg_help = QLabel()
        self.seg_help.setObjectName("hint")
        self.seg_help.setWordWrap(True)
        left.addWidget(self.seg_help)
        br = QHBoxLayout()
        self.del_seg_btn, self.clear_seg_btn = QPushButton(), QPushButton()
        for b in (self.del_seg_btn, self.clear_seg_btn):
            br.addWidget(b)
        br.addStretch(1)
        left.addLayout(br)
        sv = QHBoxLayout()
        self.save_from_label = QLabel()
        self.save_from = QComboBox()
        self.save_all_btn = QPushButton()
        self.save_all_btn.setObjectName("primary")
        sv.addWidget(self.save_from_label)
        sv.addWidget(self.save_from)
        sv.addWidget(self.save_all_btn)
        sv.addStretch(1)
        left.addLayout(sv)
        segrow.addLayout(left, 3)

        self.auto_box = QFrame()
        self.auto_box.setObjectName("soft")
        ab_l = QVBoxLayout(self.auto_box)
        ab_l.setContentsMargins(14, 12, 14, 12)
        self.auto_title = QLabel()
        self.auto_title.setObjectName("section")
        ab_l.addWidget(self.auto_title)
        self.as_note = QLabel()
        self.as_note.setWordWrap(True)
        self.as_note.setObjectName("small")
        ab_l.addWidget(self.as_note)
        self.as_mode = QComboBox()
        self.as_mode_label = QLabel()
        mr = QHBoxLayout()
        mr.addWidget(self.as_mode_label)
        mr.addWidget(self.as_mode, 1)
        ab_l.addLayout(mr)
        self.auto_btn = QPushButton()
        self.auto_btn.setMinimumHeight(34)
        self.auto_btn.setObjectName("primary")
        ab_l.addWidget(self.auto_btn)
        self.as_fold = QToolButton()
        self.as_fold.setObjectName("fold")
        self.as_fold.setCheckable(True)
        ab_l.addWidget(self.as_fold, 0, Qt.AlignLeft)
        self.as_params = QWidget()
        al = QGridLayout(self.as_params)
        al.setContentsMargins(0, 0, 0, 0)
        d = SPLIT_DEFAULTS
        self.as_db = self._spin(-80, -10, 1, 0, d["thresh_db"], " dB")
        self.as_sil = self._spin(0.05, 5, 0.05, 2, d["min_silence"], " s")
        self.as_min = self._spin(0, 60, 0.1, 1, d["min_len"], " s")
        self.as_max = self._spin(0, 600, 1, 1, d["max_len"], " s")
        self.as_pad = self._spin(0, 1000, 10, 0, d["pad_ms"], " ms")
        self.as_labels = {}
        for r, (k, sp) in enumerate((("db", self.as_db), ("sil", self.as_sil), ("min", self.as_min),
                                     ("max", self.as_max), ("pad", self.as_pad))):
            lb = QLabel()
            self.as_labels[k] = (lb, sp)
            al.addWidget(lb, r, 0)
            al.addWidget(sp, r, 1)
        self.as_reset = QPushButton()
        al.addWidget(self.as_reset, 5, 0, 1, 2, Qt.AlignLeft)
        self.as_params.setVisible(False)
        ab_l.addWidget(self.as_params)
        ab_l.addStretch(1)
        segrow.addWidget(self.auto_box, 2)
        cl.addLayout(segrow)
        self.tabs.addTab(clip, "")

        # -- tab: export / files
        exp = QWidget()
        el = QVBoxLayout(exp)
        el.setContentsMargins(16, 14, 16, 16)
        el.setSpacing(10)
        self.export_help = QLabel()
        self.export_help.setObjectName("hint")
        self.export_help.setWordWrap(True)
        el.addWidget(self.export_help)
        self.export_files = QLabel()
        self.export_files.setWordWrap(True)
        self.export_files.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.export_files.setObjectName("files")
        el.addWidget(self.export_files)
        eb = QHBoxLayout()
        self.exp_dir_btn, self.open_clips_btn, self.open_segs_btn = QPushButton(), QPushButton(), QPushButton()
        self.exp_dir_btn.setObjectName("primary")
        for b in (self.exp_dir_btn, self.open_clips_btn, self.open_segs_btn):
            eb.addWidget(b)
        eb.addStretch(1)
        el.addLayout(eb)
        self.export_more = QLabel()
        self.export_more.setObjectName("small")
        self.export_more.setWordWrap(True)
        el.addWidget(self.export_more)
        el.addStretch(1)
        self.tabs.addTab(exp, "")
        self.tabs.currentChanged.connect(self._tab_sizes)
        rv.addWidget(self.tabs, 0, Qt.AlignTop)
        rv.addStretch(1)
        self.stack.addWidget(_vscroll(_centered(rs, 1400)))

        # ---- log (folds open above the status bar) + status bar
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setFixedHeight(150)
        self.log.setVisible(False)
        outer.addWidget(self.log)
        sb = QFrame()
        sb.setObjectName("statusbar")
        sbl = QHBoxLayout(sb)
        sbl.setContentsMargins(14, 6, 14, 6)
        self.log_label = QToolButton()  # click to show / hide the log
        self.log_label.setObjectName("fold")
        self.log_label.setCheckable(True)
        self.log_label.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.status = QLabel()
        self.status.setObjectName("hint")
        self.status.setMinimumWidth(100)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(200)
        self.cancel_btn = QPushButton()
        self.cancel_btn.setEnabled(False)
        sbl.addWidget(self.log_label)
        sbl.addSpacing(10)
        sbl.addWidget(self.status, 1)
        sbl.addWidget(self.bar)
        sbl.addWidget(self.cancel_btn)
        outer.addWidget(sb)
        self.setCentralWidget(root)

        # ---- signals
        self.log_label.toggled.connect(lambda on: (self.log.setVisible(on), self._log_title()))
        self.adv_btn.toggled.connect(lambda on: (self.opt_box.setVisible(on), self._fold_titles()))
        self.as_fold.toggled.connect(lambda on: (self.as_params.setVisible(on), self._fold_titles()))
        self.start_btn.clicked.connect(self.start)
        self.yt_url.returnPressed.connect(self.start)
        self.yt_url.textEdited.connect(self._url_edited)
        self.yt_dl.clicked.connect(self.yt_download_only)
        self.yt_upd.clicked.connect(self.update_downloader)
        self.open_btn.clicked.connect(self.pick_file)
        self.cancel_btn.clicked.connect(self.cancel_job)
        self.cancel_big.clicked.connect(self.cancel_job)
        self.mode_group.buttonToggled.connect(lambda *_: self._mode_changed())
        self.back_btn.clicked.connect(self.back_to_result)
        self.next_btn.clicked.connect(self.go_import)
        self.new_btn.clicked.connect(self.go_import)
        self.hist_list.itemClicked.connect(self._history_open)
        for b in (self.open_dir_btn, self.exp_dir_btn):
            b.clicked.connect(lambda: self._open(self.result["out"] if self.result else None))
        self.open_clips_btn.clicked.connect(self._open_clips)
        self.open_segs_btn.clicked.connect(self._open_segs)
        self.mixer.started.connect(lambda: self.clip_player.player.pause())
        self.clip_player.started.connect(lambda _p: self.mixer.pause())
        self.clip_player.position.connect(self.wave.set_playhead)
        self.track_combo.currentIndexChanged.connect(self._track_changed)
        self.wave.selectionChanged.connect(self._sel_changed)
        self.wave.seekRequested.connect(self._seek)
        self.preview_btn.clicked.connect(self._preview)
        self.save_sel_btn.clicked.connect(self._save_sel)
        self.add_seg_btn.clicked.connect(self._seg_add)
        self.del_seg_btn.clicked.connect(self._seg_delete)
        self.clear_seg_btn.clicked.connect(self._seg_clear)
        self.save_all_btn.clicked.connect(self._seg_save_all)
        self.auto_btn.clicked.connect(self._auto_split)
        self.as_reset.clicked.connect(self._auto_defaults)
        self.seg_table.cellClicked.connect(lambda r, _c: self._seg_activate(r, play=True))
        self.seg_table.itemSelectionChanged.connect(self._seg_selection)
        self.seg_table.itemChanged.connect(self._seg_edited)
        del_sc = QShortcut(QKeySequence.Delete, self.seg_table)
        del_sc.setContext(Qt.WidgetShortcut)
        del_sc.activated.connect(self._seg_delete)
        space = QShortcut(QKeySequence(Qt.Key_Space), self)
        space.activated.connect(self._space)

        self.retranslate()
        self._mode_changed()
        self._set_busy(False)
        self._history_fill()
        self._tab_sizes(0)
        self._go(PAGE_IMPORT)

    # ---- pages
    def _go(self, page):
        self.stack.setCurrentIndex(page)
        for w_ in (self.bar, self.cancel_btn):  # the working page has its own big bar + cancel button
            w_.setVisible(page != PAGE_WORK)
        self.back_btn.setVisible(page == PAGE_IMPORT and bool(self.result) and not self._busy)

    def go_import(self):
        if self._page_job:
            self._go(PAGE_WORK)
            return
        self.mixer.pause()
        self.clip_player.player.pause()
        self.hist_list.clearSelection()
        self._go(PAGE_IMPORT)
        self.yt_url.setFocus()

    def back_to_result(self):
        if self.result:
            if not self.mixer._master:  # media were let go before a job that was then cancelled
                self._load_media()
            self._go(PAGE_RESULT)

    def _tab_sizes(self, cur):
        # a tab is only as tall as its own content (not as tall as the tallest tab)
        for i in range(self.tabs.count()):
            pol = QSizePolicy.Preferred if i == cur else QSizePolicy.Ignored
            self.tabs.widget(i).setSizePolicy(pol, pol)
        self.tabs.updateGeometry()
        lay = self.tabs.parentWidget().layout() if self.tabs.parentWidget() else None
        if lay:
            lay.invalidate()

    def _space(self):
        if self.stack.currentIndex() == PAGE_RESULT:
            if self.clip_player.player.playbackState() == QMediaPlayer.PlayingState:
                self.clip_player.player.pause()
            else:
                self.mixer.toggle()

    # ---- language / theme
    def set_language(self, code):
        if code != i18n.get_lang():
            i18n.set_lang(code)
            print("language ->", code, flush=True)
        self.retranslate()

    def set_theme(self, name):
        if not name:
            return
        name = apply_theme(QApplication.instance(), name)
        i18n.set_setting("theme", name)
        print("theme ->", name, flush=True)
        self._seg_refresh(select=self.wave.active)  # table text colours come from the theme too
        self.wave.update()
        for ln in self.mixer.lanes.values():
            ln.wave.invalidate()

    @staticmethod
    def _fill_combo(combo, prefix, keys):
        cur = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for k in keys:
            combo.addItem(t(f"{prefix}.{k}"), k)
        i = combo.findData(cur)
        combo.setCurrentIndex(i if i >= 0 else 0)
        combo.blockSignals(False)

    def retranslate(self):
        self.setWindowTitle(t("app.title"))
        self.title.setText("🎵 " + t("app.title"))
        self.subtitle.setText(t("app.subtitle"))
        for b in self.lang_group.buttons():
            b.setChecked(b.property("lang") == i18n.get_lang())
        self.theme_label.setText(t("ui.theme"))
        self.theme_combo.blockSignals(True)
        self._fill_combo(self.theme_combo, "theme", THEME_KEYS)
        self.theme_combo.blockSignals(True)
        cur = self.theme_combo.findData(i18n.get_setting("theme", "light"))
        self.theme_combo.setCurrentIndex(cur if cur >= 0 else 0)
        self.theme_combo.blockSignals(False)
        # sidebar
        self.new_btn.setText(t("nat.new_song"))
        self.hist_title.setText(t("nat.history"))
        self.hist_empty.setText(t("nat.history_empty"))
        # import page
        self.import_title.setText(t("nat.import_title"))
        self.yt_label.setText(t("ui.yt_url"))
        self.yt_url.setPlaceholderText(t("ui.yt_url_ph"))
        self.or_label.setText(t("nat.or"))
        self.open_btn.setText(t("nat.open_file"))
        self._file_text()
        self.drop_hint.setText(t("nat.drop_hint"))
        self.mode_label.setText(t("ui.mode"))
        for k, b in self.mode_btns.items():
            b.setText(t(f"mode.{k}"))
        self.model_label.setText(t("ui.sep_model"))
        self._fill_combo(self.model_combo, "model", SEP_KEYS)
        self.extra_label.setText(t("ui.extra_fmt"))
        self.voc_label.setText(t("ui.voc_adv"))
        self.echo_label.setText(t("ui.echo"))
        self.den_label.setText(t("ui.denoise"))
        self._fill_combo(self.echo_combo, "echo", ECHO_KEYS)
        self._fill_combo(self.den_combo, "denoise", DENOISE_KEYS)
        self.yt_adv_label.setText(t("nat.yt_adv"))
        self.yt_from_l.setText(t("ui.yt_from"))
        self.yt_to_l.setText(t("ui.yt_to"))
        self.yt_from.setPlaceholderText(t("ui.yt_from_ph"))
        self.yt_to.setPlaceholderText(t("ui.yt_to_ph"))
        self.yt_dl.setText(t("ui.yt_dl_only"))
        self.yt_upd.setText(t("ui.yt_update"))
        self.start_btn.setText(t("nat.start"))
        self.yt_note.setText(t("nat.yt_note"))
        self.back_btn.setText(t("nat.back_result"))
        self._fold_titles()
        # working page
        self.work_hint.setText(t("nat.working_hint"))
        self.cancel_big.setText(t("nat.cancel"))
        self.cancel_btn.setText(t("nat.cancel"))
        if not (self.worker and self.worker.isRunning()):
            self.status.setText(t("nat.ready"))
        # result page
        self._song_title()
        self.open_dir_btn.setText(t("ui.open_folder"))
        self.next_btn.setText(t("nat.next_song"))
        self.mixer.title.setText(t("nat.mixer"))
        self.mixer.hint.setText(t("nat.mixer_hint"))
        self.mixer.play_btn.setToolTip(t("nat.play_tip"))
        name_w = max(self.fontMetrics().horizontalAdvance(t(STEM_LABEL_KEY[k])) for k in STEMS) + 24
        for k, ln in self.mixer.lanes.items():
            ln.name.setText(t(STEM_LABEL_KEY[k]))
            ln.name.setFixedWidth(name_w)
            ln.m.setToolTip(t("nat.mute_tip"))
            ln.s.setToolTip(t("nat.solo_tip"))
            ln.vol.setToolTip(t("nat.vol_tip"))
            ln.wave.empty_text = t("nat.lane_none") if k != "orig" else t("nat.no_source")
            ln.wave.update()
        self.tabs.setTabText(0, "✂ " + t("nat.tab_clips"))
        self.tabs.setTabText(1, "💾 " + t("nat.tab_export"))
        self.track_label.setText(t("ui.edit_stem"))
        self._fill_track_combo()
        self.wave_help.setText(t("nat.wave_help"))
        self.clip_player.label.setText(t("nat.clip_player"))
        self.preview_btn.setText(t("ui.preview"))
        self.add_seg_btn.setText(t("seg.add"))
        self.save_sel_btn.setText(t("nat.save_sel"))
        self.seg_title.setText(t("seg.title"))
        self.seg_table.setHorizontalHeaderLabels([t(k) for k in SEG_COLS])
        fm = self.seg_table.fontMetrics()
        for c, sample in enumerate(("888", "88:88.88", "88:88.88", "888.88")):
            head = fm.horizontalAdvance(t(SEG_COLS[c]))
            self.seg_table.horizontalHeader().resizeSection(c, max(fm.horizontalAdvance(sample), head) + 28)
        self.seg_help.setText(t("seg.help"))
        self.del_seg_btn.setText(t("seg.delete"))
        self.clear_seg_btn.setText(t("seg.clear"))
        self.save_from_label.setText(t("seg.save_from"))
        self._fill_save_from()
        self.save_all_btn.setText(t("seg.save_all"))
        self.auto_title.setText(t("seg.auto_title"))
        for k, (lb, sp) in self.as_labels.items():
            lb.setText(t(f"seg.as_{k}"))
            sp.setToolTip(t(f"seg.as_{k}_tip"))
            lb.setToolTip(t(f"seg.as_{k}_tip"))
        self.as_max.setSpecialValueText(t("seg.no_limit"))
        self.as_mode_label.setText(t("seg.as_mode"))
        self._fill_combo(self.as_mode, "seg.as_mode", ["replace", "append"])
        self.auto_btn.setText(t("seg.auto_btn"))
        self.as_reset.setText(t("seg.as_reset"))
        self.as_note.setText(t("seg.auto_note"))
        self.export_help.setText(t("nat.export_help"))
        self.exp_dir_btn.setText(t("ui.open_folder"))
        self.open_clips_btn.setText(t("nat.open_clips"))
        self.open_segs_btn.setText(t("nat.open_segs"))
        self.export_more.setText(t("nat.export_more"))
        self._export_files()
        self._log_title()
        self._sel_changed()
        self._history_fill()
        self.wave.update()

    def _log_title(self):
        self.log_label.setText(("▾ " if self.log_label.isChecked() else "▸ ") + t("nat.log"))

    def _fold_titles(self):
        self.adv_btn.setText(("▾ " if self.adv_btn.isChecked() else "▸ ") + t("nat.advanced"))
        self.as_fold.setText(("▾ " if self.as_fold.isChecked() else "▸ ") + t("nat.as_params"))

    def _song_title(self):
        self.song_title.setText("🎵 " + (self.result["base"] if self.result else ""))

    def _export_files(self):
        if not self.result:
            self.export_files.setText(t("nat.no_result"))
            return
        rows = []
        for k in ("instrumental", "vocals"):
            p = self.result["stems"].get(k)
            if p:
                rows.append(f"<b>{t('stem.' + k)}</b>　{os.path.basename(p)}")
        rows.append(f"<span style='color:{_theme['sub']}'>{self.result['out']}</span>")
        self.export_files.setText("<br>".join(rows))

    # ---- helpers
    def _mode(self):
        return next(k for k, b in self.mode_btns.items() if b.isChecked())

    def _mode_changed(self):
        on = self._mode() in ("voc", "both")
        for w_ in (self.voc_label, self.echo_label, self.echo_combo, self.den_label, self.den_combo):
            w_.setEnabled(on)

    def _say(self, text):
        self.log.appendPlainText(text)

    def _error(self, text):
        self._say("⚠ " + text)
        self.log_label.setChecked(True)  # open the log so the error stays visible
        QMessageBox.warning(self, t("nat.error_title"), text)

    def _set_busy(self, busy):
        self._busy = busy
        for w_ in (self.start_btn, self.yt_dl, self.yt_upd, self.open_btn, self.yt_url, self.opt_box,
                   self.hist_list, self.new_btn, self.next_btn):
            w_.setEnabled(not busy)
        self.cancel_btn.setEnabled(busy)
        self.cancel_big.setEnabled(busy)
        if busy:
            self.bar.setValue(0)
            self.big_bar.setValue(0)
        self.back_btn.setVisible(self.stack.currentIndex() == PAGE_IMPORT and bool(self.result) and not busy)
        self._seg_buttons()

    def _progress(self, f, s):
        self.bar.setValue(int(f * 1000))
        self.big_bar.setValue(int(f * 1000))
        self.status.setText(s)
        self.big_status.setText(s)

    def _open(self, d):
        import core

        d = d or core.OUT_ROOT
        os.makedirs(d, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))
        self._say(t("msg.opened", dir=d))

    def _open_clips(self):
        if self.result:
            self._open(os.path.join(self.result["out"], "clips"))

    def _release_media(self):
        # Windows keeps played files locked; let go of them before outputs are rewritten
        self.mixer.release()
        self.clip_player.set_path(None)
        self.wave.clear()

    def _load_media(self):
        res = self.result
        if not res:
            return
        orig = res.get("orig")
        if not (orig and os.path.exists(orig)):
            orig = res.get("src") if res.get("src") and os.path.exists(res["src"]) else None
        self.mixer.set_paths({"orig": orig, "instrumental": res["stems"].get("instrumental"),
                              "vocals": res["stems"].get("vocals")})
        self._fill_track_combo()
        self._fill_save_from()
        self._track_changed()
        self._seg_refresh()

    # ---- history
    def _history_fill(self):
        if not hasattr(self, "hist_list"):
            return
        self.hist_list.clear()
        cur = os.path.normcase(self.result["out"]) if self.result else None
        for h in self.history:
            it = QListWidgetItem(f"{h.get('base') or os.path.basename(h['out'])}\n{h.get('time', '')}")
            it.setData(Qt.UserRole, h["out"])
            it.setToolTip(h["out"])
            self.hist_list.addItem(it)
            if cur and os.path.normcase(h["out"]) == cur and self.stack.currentIndex() == PAGE_RESULT:
                it.setSelected(True)
        self.hist_empty.setVisible(not self.history)

    def _history_open(self, item):
        if self._busy:
            return
        out = item.data(Qt.UserRole)
        h = next((x for x in self.history if x["out"] == out), None)
        if not h:
            return
        stems = {k: p for k, p in (h.get("stems") or {}).items() if p and os.path.exists(p)}
        if not stems:
            self.history = [x for x in self.history if x["out"] != out]
            history_save(self.history)
            self._history_fill()
            self._error(t("nat.history_missing", name=h.get("base") or out))
            return
        res = {"stems": stems, "orig": h.get("orig"), "src": h.get("src"), "base": h.get("base") or
               os.path.basename(out), "out": out, "log": []}
        self._show_result(res, remember=False)
        self._say(t("nat.history_loaded", name=res["base"]))

    # ---- jobs
    def _run(self, fn, on_ok, page=False, title=""):
        if self.worker and self.worker.isRunning():
            self._error(t("nat.busy"))
            return
        self._page_job = page
        if page:
            self.work_title.setText(t("nat.working", name=title) if title else t("nat.working_short"))
            self.big_status.setText("…")
            self._go(PAGE_WORK)
        self._set_busy(True)
        self.status.setText("…")
        w = Worker(fn, self)
        w.progress.connect(self._progress)
        w.ok.connect(on_ok)
        w.failed.connect(self._error)
        w.failed.connect(lambda _m: (self.status.setText(t("nat.ready")), self._job_back()))
        w.cancelled.connect(lambda: (self._say(t("nat.cancelled")), self.status.setText(t("nat.cancelled")),
                                     self._job_back()))
        w.finished.connect(self._job_finished)
        self.worker = w
        w.start()

    def _job_back(self):
        if self._page_job:
            self._page_job = False
            self._go(PAGE_IMPORT)

    def _job_finished(self):
        self._page_job = False
        self._set_busy(False)

    def cancel_job(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.status.setText(t("nat.cancelling"))
            self.big_status.setText(t("nat.cancelling"))
            self.cancel_btn.setEnabled(False)
            self.cancel_big.setEnabled(False)

    def _sep_args(self):
        extra = [n for n, cb in (("MP3", self.mp3), ("FLAC", self.flac)) if cb.isChecked()]
        return (self._mode(), self.model_combo.currentData(), self.echo_combo.currentData(),
                self.den_combo.currentData(), extra)

    def pick_file(self):
        p, _ = QFileDialog.getOpenFileName(self, t("nat.open_file"), self.file or "", t("nat.file_filter"))
        if p:
            self._set_file(p)

    def _file_text(self):
        self.file_label.setText(os.path.basename(self.file) if self.file else t("nat.no_file"))
        self.drop_box.setProperty("active", bool(self.file))
        self.drop_box.style().unpolish(self.drop_box)
        self.drop_box.style().polish(self.drop_box)

    def _set_file(self, p):
        """A file is the source now (the link box is cleared: one source at a time)."""
        self.file = os.path.normpath(p)
        if self.yt_url.text():
            self.yt_url.clear()
        self._file_text()

    def _url_edited(self, text):
        if text.strip() and self.file:
            self.file = None  # a link is the source now
            self._file_text()

    def start(self):
        if self._busy:
            return
        if self.yt_url.text().strip():
            self.yt_and_separate()
        else:
            self.separate_local()

    def separate_local(self):
        if not self.file:
            self._error(t("nat.pick_source"))
            return
        args = self._sep_args()
        src = self.file
        self._release_media()

        def job_fn(job):
            import core

            res = core.separate(src, *args, job)
            res["src"] = src
            return res

        self._run(job_fn, self._show_result, page=True, title=os.path.basename(src))

    def yt_and_separate(self):
        url, a, b = self.yt_url.text().strip(), self.yt_from.text(), self.yt_to.text()
        args = self._sep_args()
        self._release_media()

        def job_fn(job):
            import core

            job.span = (0.0, 0.3)
            p = core.download_youtube(url, a, b, job)
            job.span = (0.3, 1.0)
            res = core.separate(p, *args, job)
            import soundfile as sf

            res["log"].insert(0, t("yt.downloaded_short", name=os.path.basename(p), dur=fmt_t(sf.info(p).duration)))
            res["src"] = p
            return res

        self._run(job_fn, self._show_result, page=True, title="YouTube")

    def yt_download_only(self):
        url, a, b = self.yt_url.text().strip(), self.yt_from.text(), self.yt_to.text()

        def job_fn(job):
            import core

            return core.download_youtube(url, a, b, job)

        def done(p):
            import soundfile as sf

            self._set_file(p)
            self._go(PAGE_IMPORT)
            self.bar.setValue(1000)
            self.status.setText(t("yt.p_done"))
            self._say(t("nat.downloaded_ready", name=os.path.basename(p), dur=fmt_t(sf.info(p).duration)))

        self._run(job_fn, done, page=True, title="YouTube")

    def update_downloader(self):
        def job_fn(job):
            import core

            job.progress(0.3, t("yt.p_update"))
            return core.update_downloader()

        def done(v):
            self.bar.setValue(1000)
            self.status.setText(t("nat.ready"))
            self._say(t("nat.updated", v=v))
            QMessageBox.information(self, t("app.title"), t("nat.updated", v=v))

        self._run(job_fn, done)

    def _show_result(self, res, remember=True):
        self._page_job = False
        if not (self.result and self.result.get("base") == res.get("base")):
            self.segs = []  # times belong to one song; the same song separated again keeps its list
        self.result = res
        if remember:
            self.history = history_add(res)
        if res.get("src") and os.path.exists(res["src"]):
            self.file = os.path.normpath(res["src"])
            self.yt_url.clear()
            self._file_text()
        self.bar.setValue(1000)
        if res["log"]:
            self.status.setText(res["log"][-1])
            self._say("\n".join(res["log"]))
        self._song_title()
        self._export_files()
        self._load_media()
        self.tabs.setCurrentIndex(0)
        self._go(PAGE_RESULT)
        self._history_fill()

    # ---- clips
    def _fill_track_combo(self):
        keys = [k for k in ("instrumental", "vocals") if self.result and k in self.result["stems"]]
        cur = self.track_combo.currentData()
        self.track_combo.blockSignals(True)
        self.track_combo.clear()
        for k in keys:
            self.track_combo.addItem(t(f"stem.{k}"), k)
        i = self.track_combo.findData(cur)
        self.track_combo.setCurrentIndex(i if i >= 0 else 0)
        self.track_combo.blockSignals(False)

    def _track(self):
        return self.track_combo.currentData()

    def _track_changed(self, *_):
        k = self._track()
        i = self.save_from.findData(k)
        if i >= 0:
            self.save_from.setCurrentIndex(i)
        path = self.result["stems"].get(k) if self.result and k else None
        self.clip_player.set_path(path)
        if path:
            try:
                self.wave.load(path)
            except Exception as e:
                traceback.print_exc()
                self._error(t("nat.unexpected", err=e))
        else:
            self.wave.clear()

    def _sel_changed(self):
        s = self.wave.sel
        ok = bool(s) and s[1] - s[0] >= 0.05
        self.sel_label.setText(t("msg.click_sel", a=fmt_t(s[0]), b=fmt_t(s[1]), len=s[1] - s[0]) if s
                               else t("nat.no_sel"))
        self.preview_btn.setEnabled(ok)
        self.save_sel_btn.setEnabled(ok)
        self._seg_buttons()

    def _seek(self, tm):
        pl = self.clip_player
        if pl.path:
            pl.player.setPosition(int(tm * 1000))
            pl.stop_at = None
            pl.play()

    def _preview(self):
        if self.clip_player.path and self.wave.sel:
            self.clip_player.play_range(*self.wave.sel)

    def _save_sel(self):
        import core

        k = self._track()
        if not (self.result and k and self.wave.sel):
            return
        try:
            p = core.save_clip(self.result["stems"][k], *self.wave.sel, os.path.join(self.result["out"], "clips"),
                               core.safe_name(self.result["base"]) + "_" + k)
            self._say(t("nat.saved_clip", path=p))
            self.status.setText(t("nat.saved_clip", path=os.path.basename(p)))
        except core.UserError as e:
            self._error(str(e))

    # ---- segment list
    @staticmethod
    def _spin(lo, hi, step, dec, val, suffix):
        sp = QDoubleSpinBox()
        sp.setRange(lo, hi)
        sp.setSingleStep(step)
        sp.setDecimals(dec)
        sp.setValue(val)
        sp.setSuffix(suffix)
        sp.setMinimumWidth(110)
        return sp

    def _auto_defaults(self):
        d = SPLIT_DEFAULTS
        for sp, k in ((self.as_db, "thresh_db"), (self.as_sil, "min_silence"), (self.as_min, "min_len"),
                      (self.as_max, "max_len"), (self.as_pad, "pad_ms")):
            sp.setValue(d[k])

    def _fill_save_from(self):
        keys = [k for k in ("vocals", "instrumental") if self.result and k in self.result["stems"]]
        cur = self.save_from.currentData() or self._track()
        self.save_from.blockSignals(True)
        self.save_from.clear()
        for k in keys:
            self.save_from.addItem(t(f"stem.{k}"), k)
        if len(keys) > 1:
            self.save_from.addItem(t("seg.both"), "both")
        i = self.save_from.findData(cur)
        self.save_from.setCurrentIndex(i if i >= 0 else 0)
        self.save_from.blockSignals(False)

    def _seg_buttons(self):
        if not hasattr(self, "seg_table"):
            return
        has_song = bool(self.result) and not self._busy
        s = self.wave.sel
        self.add_seg_btn.setEnabled(has_song and bool(s) and s[1] - s[0] >= 0.05)
        sel_rows = bool(self.seg_table.selectionModel().selectedRows())
        self.del_seg_btn.setEnabled(not self._busy and sel_rows)
        self.clear_seg_btn.setEnabled(not self._busy and bool(self.segs))
        self.save_all_btn.setEnabled(has_song and bool(self.segs))
        self.auto_btn.setEnabled(has_song and bool(self._track()))
        self.open_segs_btn.setEnabled(bool(self.result))
        self.seg_table.setEnabled(not self._busy)

    def _seg_refresh(self, select=None):
        """Rebuilds the table and the waveform bands from self.segs."""
        self._filling = True
        tb = self.seg_table
        tb.setRowCount(len(self.segs))
        for r, (a, b, name) in enumerate(self.segs):
            vals = [str(r + 1), fmt_t(a), fmt_t(b), f"{b - a:.2f}", name]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c in (0, 3):
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                    it.setForeground(C("sub"))
                if c < 4:
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                tb.setItem(r, c, it)
        self._filling = False
        self.wave.segs = [(a, b) for a, b, _n in self.segs]
        if select is not None and 0 <= select < len(self.segs):
            tb.selectRow(select)
            tb.scrollToItem(tb.item(select, 0))
            self.wave.active = select
        elif self.wave.active is not None and self.wave.active >= len(self.segs):
            self.wave.active = None
        self.wave.update()
        self._seg_buttons()

    def _seg_add(self):
        s = self.wave.sel
        if not (self.result and s and s[1] - s[0] >= 0.05):
            return
        a, b = round(s[0], 3), round(s[1], 3)
        self.segs.append([a, b, ""])
        self.segs.sort(key=lambda x: (x[0], x[1]))
        r = next(i for i, x in enumerate(self.segs) if x[0] == a and x[1] == b)
        self._seg_refresh(select=r)
        self._say(t("msg.added", a=fmt_t(a), b=fmt_t(b), n=len(self.segs)))
        self.status.setText(t("msg.added", a=fmt_t(a), b=fmt_t(b), n=len(self.segs)))

    def _seg_selection(self):
        rows = sorted(i.row() for i in self.seg_table.selectionModel().selectedRows())
        if len(rows) == 1:
            self._seg_activate(rows[0], play=False)
        self._seg_buttons()

    def _seg_activate(self, r, play):
        if not 0 <= r < len(self.segs):
            return
        a, b, _n = self.segs[r]
        self.wave.active = r
        if self.wave.dur > 0:
            self.wave.show_range(a, b)
        self.wave.update()
        if play and self.clip_player.path:
            self.clip_player.play_range(a, b)

    def _seg_edited(self, item):
        if self._filling:
            return
        r, c = item.row(), item.column()
        if not 0 <= r < len(self.segs):
            return
        seg = self.segs[r]
        if c == 4:
            seg[2] = item.text().strip()
            return
        v = parse_t(item.text())
        dur = self.wave.dur or float("inf")
        if v is not None:
            v = min(v, dur)
            a, b = (v, seg[1]) if c == 1 else (seg[0], v)
            if b - a >= 0.05:
                seg[0], seg[1] = round(a, 3), round(b, 3)
            else:
                v = None
        if v is None:
            self.status.setText(t("seg.bad_time"))
            self._say("⚠ " + t("seg.bad_time"))
        # rewrite the row (normalised time / length, or the old value back)
        QTimer.singleShot(0, lambda: (self._seg_refresh(select=r), self._seg_activate(r, play=False)))

    def _seg_delete(self):
        rows = sorted({i.row() for i in self.seg_table.selectionModel().selectedRows()}, reverse=True)
        if not rows or self._busy:
            return
        for r in rows:
            a, b, _n = self.segs.pop(r)
            self._say(t("msg.deleted", a=fmt_t(a), b=fmt_t(b)))
        self.wave.active = None
        self._seg_refresh(select=min(rows[-1], len(self.segs) - 1) if self.segs else None)

    def _seg_clear(self):
        if not self.segs:
            return
        if QMessageBox.question(self, t("app.title"), t("seg.clear_q", n=len(self.segs))) != QMessageBox.Yes:
            return
        self.segs = []
        self.wave.active = None
        self._seg_refresh()
        self._say(t("msg.cleared"))

    def _seg_dir(self):
        return os.path.join(self.result["out"], "segments") if self.result else None

    def _open_segs(self):
        if self.result:
            self._open(self._seg_dir())

    def _seg_save_all(self):
        import core

        if not (self.result and self.segs):
            self._error(t("msg.list_empty_hint"))
            return
        sel = self.save_from.currentData()
        keys = [k for k in ("vocals", "instrumental") if k in self.result["stems"]] if sel == "both" else [sel]
        keys = [k for k in keys if k in self.result["stems"]]
        if not keys:
            return
        stems = {k: self.result["stems"][k] for k in keys}
        segs = [list(s) for s in self.segs]
        targets = core.segment_targets(keys, segs, self._seg_dir(), core.safe_name(self.result["base"], "audio"))
        exist = [p for _i, _k, p in targets if os.path.exists(p)]
        if exist and QMessageBox.question(
                self, t("app.title"), t("seg.overwrite_q", n=len(exist), name=os.path.basename(exist[0]))) \
                != QMessageBox.Yes:
            return

        def job_fn(job):
            return core.save_segments(stems, segs, targets, job)

        def done(paths):
            self.bar.setValue(1000)
            msg = t("msg.saved", n=len(paths), dir=os.path.dirname(paths[0]))
            self.status.setText(msg)
            self._say(msg + "\n" + "\n".join("  " + os.path.basename(p) for p in paths))

        self._run(job_fn, done)

    def _auto_split(self):
        k = self._track()
        if not (self.result and k):
            return
        wav = self.result["stems"][k]
        args = (self.as_db.value(), self.as_sil.value(), self.as_min.value(), self.as_max.value(),
                self.as_pad.value())
        append = self.as_mode.currentData() == "append"

        def job_fn(job):
            import core

            return core.auto_split(wav, *args, job)

        def done(found):
            self.bar.setValue(1000)
            new = [[a, b, ""] for a, b in found]
            self.segs = sorted(self.segs + new, key=lambda x: (x[0], x[1])) if append else new
            self.wave.active = None
            self._seg_refresh()
            msg = t("seg.auto_done", n=len(found)) + ("" if not append else " " + t("seg.total", n=len(self.segs)))
            self.status.setText(msg)
            self._say(msg + "  (" + t(f"stem.{k}") + ", " + ", ".join(
                f"{v:g}" for v in args) + ")")
            if not found:
                self._say(t("seg.auto_none"))

        self._run(job_fn, done)

    # ---- drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        for u in e.mimeData().urls():
            if u.isLocalFile() and os.path.isfile(u.toLocalFile()):
                self._set_file(u.toLocalFile())
                if not self._busy:
                    self.go_import()
                break

    # ---- close
    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            if QMessageBox.question(self, t("app.title"), t("nat.close_busy")) != QMessageBox.Yes:
                e.ignore()
                return
            self.worker.cancel()
            self.worker.wait(8000)
        self.mixer.pause()
        self.clip_player.player.stop()
        e.accept()

    def bring_to_front(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()


# ---------------------------------------------------------------- main
def _warm_up():
    """Imports torch + the engine in the background so the first separation starts sooner."""
    try:
        import core

        core.ensure_dirs()
        core.cleanup_old_work()
        core._hook_engine()
    except Exception:
        traceback.print_exc()


def main():
    logf = _setup_log()
    print("=== native app start pid", os.getpid(), time.strftime("%Y-%m-%d %H:%M:%S"), flush=True)
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass
    app = QApplication(sys.argv)
    app.setApplicationName("AudioSeparator")
    app.setWindowIcon(QIcon(ICON))
    app.setFont(QFont("Microsoft JhengHei UI", 10))
    apply_theme(app)  # colours from settings.json ("theme"), default light

    # single instance: if a copy is already running, ask it to show itself and quit
    sock = QLocalSocket()
    sock.connectToServer(PIPE_NAME)
    if sock.waitForConnected(500):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        print("already running; asked it to come to the front", flush=True)
        return 0
    QLocalServer.removeServer(PIPE_NAME)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    server.listen(PIPE_NAME)

    try:
        from winutil import kill_children_with_us, no_console_windows

        job_handle = kill_children_with_us()  # noqa: F841  child processes (ffmpeg, pip) die with us
        no_console_windows()  # pythonw: no console window flashing for yt-dlp's own ffmpeg calls
    except Exception:
        traceback.print_exc()

    win = Main()

    def on_conn():
        c = server.nextPendingConnection()
        if c:
            c.readyRead.connect(lambda: (c.readAll(), win.bring_to_front()))
            QTimer.singleShot(200, win.bring_to_front)

    server.newConnection.connect(on_conn)
    win.show()
    QTimer.singleShot(300, lambda: threading.Thread(target=_warm_up, daemon=True).start())
    rc = app.exec()
    server.close()
    print("window closed, exit", rc, flush=True)
    logf.flush()
    os._exit(rc)  # don't wait for torch / CUDA threads


if __name__ == "__main__":
    sys.exit(main())
