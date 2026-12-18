import html
import math
import random
import sys
import threading

from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QFont, QPolygonF, QShortcut, QKeySequence,
    QRadialGradient, QLinearGradient, QBrush, QPainterPath, QIcon, QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QTextEdit, QScrollArea, QComboBox, QLineEdit,
    QSlider, QCheckBox, QTabWidget, QFrame, QSizePolicy, QMessageBox,
)

from engine import (
    VoiceBridgeEngine, EDGE_TTS_VOICES,
    list_input_devices, list_output_devices,
)


# ============================================================
# پالت رنگی حرفه‌ای مترجم (آبی / فیروزه‌ای / زمردی) — مثل Google Translate & DeepL
# ============================================================
QSS = """
* {
    font-family: "Vazirmatn", "Segoe UI", "Tahoma", sans-serif;
}
QMainWindow, QWidget#root {
    background: #071020;
    color: #e8f1fa;
}
QFrame[isPanel="true"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 rgba(17, 34, 61, 235), stop:1 rgba(10, 22, 44, 240));
    border: 1px solid rgba(56, 189, 248, 0.22);
    border-radius: 14px;
}
QFrame[isPanel="true"]:hover {
    border: 1px solid rgba(56, 189, 248, 0.45);
}
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0ea5e9, stop:1 #0284c7);
    color: white;
    border: none;
    border-radius: 10px;
    padding: 9px 18px;
    font-weight: 800;
    font-size: 13px;
}
QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #38bdf8, stop:1 #0ea5e9); }
QPushButton:pressed { background: #0369a1; padding-top: 11px; }
QPushButton[kind="cyan"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22d3ee, stop:1 #0891b2);
    border: 1px solid rgba(165, 243, 252, 0.55);
}
QPushButton[kind="cyan"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #67e8f9, stop:1 #22d3ee);
    border: 1px solid rgba(207, 250, 254, 0.8);
}
QPushButton[kind="cyan"]:pressed { background: #0e7490; padding-top: 11px; }
QPushButton[kind="green"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #10b981, stop:1 #059669);
}
QPushButton[kind="green"]:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #34d399, stop:1 #10b981); }
QPushButton[kind="danger"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ef4444, stop:1 #b91c1c);
}
QPushButton[kind="danger"]:hover { background: #f87171; }
QPushButton[kind="ghost"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #2d3e5c, stop:1 #1e2c46);
    color: #cbd5e1;
}
QPushButton[kind="ghost"]:hover { background: #3b4f74; }
QTextEdit {
    background: rgba(5, 13, 28, 240);
    color: #e8f1fa;
    border: 1px solid rgba(56, 189, 248, 0.18);
    border-radius: 10px;
    padding: 10px;
    font-size: 13px;
}
QComboBox, QLineEdit {
    background: rgba(5, 13, 28, 245);
    color: #e8f1fa;
    border: 1px solid rgba(56, 189, 248, 0.28);
    border-radius: 9px;
    padding: 8px 10px;
    font-size: 13px;
}
QComboBox:focus, QLineEdit:focus { border: 1px solid #38bdf8; }
QComboBox QAbstractItemView {
    background: #0b1a2e;
    color: #e8f1fa;
    border: 1px solid rgba(56, 189, 248, 0.55);
    selection-background-color: #14365a;
    selection-color: #7dd3fc;
    outline: none;
}
QTabBar::tab {
    background: rgba(10, 22, 44, 200);
    color: #94a3b8;
    padding: 9px 18px;
    border-radius: 9px;
    margin: 2px;
    font-weight: 700;
    font-size: 13px;
}
QTabBar::tab:selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0ea5e9, stop:1 #0369a1);
    color: white;
}
QTabBar::tab:hover:!selected { color: #e8f1fa; }
QTabWidget::pane { border: none; top: -2px; }
QScrollArea { border: none; background: transparent; }
QLabel { color: #cbd5e1; font-size: 13px; }
QSlider::groove:horizontal {
    height: 8px; background: #0b1a2e; border-radius: 4px;
    border: 1px solid rgba(56, 189, 248, 0.2);
}
QSlider::handle:horizontal {
    background: qradialgradient(cx:0.4, cy:0.3, radius:0.8, stop:0 #7dd3fc, stop:1 #0284c7);
    width: 18px; height: 18px; margin: -6px 0; border-radius: 9px;
    border: 1px solid #bae6fd;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0ea5e9, stop:1 #10b981);
    border-radius: 4px;
}
QCheckBox { color: #cbd5e1; spacing: 8px; }
QCheckBox::indicator {
    width: 18px; height: 18px;
    background: #05101f; border: 1px solid #475569; border-radius: 4px;
}
QCheckBox::indicator:checked {
    background: #0ea5e9; border-color: #38bdf8;
}
QScrollBar:vertical {
    background: rgba(5, 13, 28, 200); width: 10px; border-radius: 5px; margin: 0;
}
QScrollBar::handle:vertical {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0ea5e9, stop:1 #10b981);
    border-radius: 5px; min-height: 30px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
"""

BTN_CYAN = "cyan"
BTN_DANGER = "danger"


def make_app_icon() -> QIcon:
    """لوگوی ساده‌ی «کره‌ی نئونی» که به‌جای آیکون پیش‌فرض Qt روی نوار وظیفه/عنوان پنجره نشان داده می‌شود."""
    size = 128
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    rg = QRadialGradient(size * 0.42, size * 0.38, size * 0.62)
    rg.setColorAt(0.0, QColor(125, 211, 252))
    rg.setColorAt(0.55, QColor(14, 165, 233))
    rg.setColorAt(1.0, QColor(3, 55, 90))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(rg))
    p.drawEllipse(QRectF(6, 6, size - 12, size - 12))

    p.setPen(QPen(QColor(16, 185, 129, 200), 3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(14, 14, size - 28, size - 28), 30 * 16, 120 * 16)
    p.drawArc(QRectF(14, 14, size - 28, size - 28), 210 * 16, 120 * 16)

    p.end()
    return QIcon(pix)


def style_panel(widget: QFrame):
    widget.setProperty("isPanel", "true")


def style_btn(btn: QPushButton, kind: str):
    btn.setProperty("kind", kind)
    btn.style().unpolish(btn)
    btn.style().polish(btn)


# ============================================================
# پس‌زمینه سه‌بعدی (گرید پرسپکتیو + گوی‌های نئونی شناور)
# ============================================================
class Background3D(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(45)
        self._orbs = [
            {"x": 0.86, "y": 0.08, "r": 0.16, "color": QColor(14, 165, 233), "phase": 0.0},
            {"x": 0.08, "y": 0.92, "r": 0.18, "color": QColor(16, 185, 129), "phase": 2.1},
            {"x": 0.52, "y": 0.48, "r": 0.22, "color": QColor(56, 189, 248), "phase": 4.0},
        ]

    def _tick(self):
        self._t += 0.05
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        # پایه‌ی آسمانی
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, QColor(7, 16, 32))
        grad.setColorAt(0.55, QColor(4, 10, 22))
        grad.setColorAt(1.0, QColor(2, 6, 14))
        p.fillRect(0, 0, w, h, grad)

        # گوی‌های نئونی 3D شناور
        for orb in self._orbs:
            cx = w * orb["x"] + math.sin(self._t + orb["phase"]) * 22
            cy = h * orb["y"] + math.cos(self._t * 0.7 + orb["phase"]) * 18
            rad = min(w, h) * orb["r"]
            rg = QRadialGradient(cx, cy, rad)
            c = orb["color"]
            rg.setColorAt(0.0, QColor(c.red(), c.green(), c.blue(), 90))
            rg.setColorAt(0.5, QColor(c.red(), c.green(), c.blue(), 35))
            rg.setColorAt(1.0, QColor(c.red(), c.green(), c.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(rg))
            p.drawEllipse(QPointF(cx, cy), rad, rad)

        # گرید پرسپکتیو (کف سه‌بعدی)
        horizon_y = int(h * 0.62)
        p.setPen(QPen(QColor(56, 189, 248, 30), 1))
        for i in range(0, 18):
            y = horizon_y + int((h - horizon_y) * (i / 18.0) ** 1.7)
            p.drawLine(0, y, w, y)

        vp_x = w // 2
        vp_y = horizon_y - int(h * 0.15)
        for i in range(-10, 11):
            x_bottom = vp_x + i * (w // 10)
            p.drawLine(vp_x, vp_y, x_bottom, h)

        # درخشش افق
        hg = QLinearGradient(0, horizon_y - 30, 0, horizon_y + 10)
        hg.setColorAt(0, QColor(56, 189, 248, 0))
        hg.setColorAt(0.5, QColor(56, 189, 248, 60))
        hg.setColorAt(1, QColor(56, 189, 248, 0))
        p.fillRect(0, horizon_y - 30, w, 40, hg)


# ============================================================
# اکولایزر سه‌بعدی (نوار صدا)
# ============================================================
class EqualizerWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(88)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.level = 0
        self.live = False
        self.bar_heights = [0.08] * 26
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self._timer.start(33)

    def set_level(self, level):
        self.level = level

    def set_live(self, live):
        self.live = live

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()

        # کف شیشه‌ای
        p.setPen(QPen(QColor(56, 189, 248, 45), 1))
        floor_y = h - 10
        p.drawLine(0, floor_y, w, floor_y)

        norm = max(0.08, min(1, self.level / 100.0)) if self.live else 0.06
        center = 13
        gap = 6
        bar_w = max(8, int((w - gap * 27) / 26))
        depth_x, depth_y = 5, 4

        for i in range(26):
            dist = abs(i - center) / center
            jitter = 0.78 + random.random() * 0.38 if self.live and self.level > 3 else 1
            target = max(0.08, min(1, norm * (1 - 0.52 * dist) * jitter))
            self.bar_heights[i] += (target - self.bar_heights[i]) * 0.35
            bh = max(6, int((floor_y - 6) * self.bar_heights[i]))
            x = gap + i * (bar_w + gap)
            y = floor_y - bh

            if self.live and self.bar_heights[i] > 0.1:
                # طیف آبی → فیروزه‌ای → زمردی
                t = i / 25.0
                r = int(14 + (16 - 14) * t)
                g = int(165 + (185 - 165) * t)
                b = int(233 + (129 - 233) * t)
                fc = QColor(r, g, b)
                tc = QColor(min(255, r + 60), min(255, g + 40), min(255, b + 20))
                sc = QColor(max(0, r - 10), max(0, g - 60), max(0, b - 70))
            else:
                fc, tc, sc = QColor("#1e293b"), QColor("#334155"), QColor("#0f172a")

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(sc)
            p.drawPolygon(QPolygonF([
                QPointF(x + bar_w, y),
                QPointF(x + bar_w + depth_x, y - depth_y),
                QPointF(x + bar_w + depth_x, y + bh - depth_y),
                QPointF(x + bar_w, y + bh),
            ]))
            p.setBrush(tc)
            p.drawPolygon(QPolygonF([
                QPointF(x, y),
                QPointF(x + depth_x, y - depth_y),
                QPointF(x + bar_w + depth_x, y - depth_y),
                QPointF(x + bar_w, y),
            ]))
            p.setBrush(fc)
            p.drawRect(x, y, bar_w, bh)


# ============================================================
# دیاگرام شماتیک کنترل پنل صدا
# ============================================================
class WinSoundDiagram(QWidget):
    def __init__(self, mode="playback"):
        super().__init__()
        self.mode = mode
        self.setMinimumHeight(230)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        accent = QColor("#38bdf8") if self.mode == "playback" else QColor("#10b981")

        p.setBrush(QColor("#0a1a2e"))
        p.setPen(QPen(accent, 1.5))
        p.drawRoundedRect(0, 0, w - 1, h - 1, 12, 12)

        p.setPen(QColor("#f8fafc"))
        p.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        p.drawText(20, 26, "Sound")
        p.setPen(QPen(QColor("#1e293b"), 2))
        p.drawLine(0, 40, w, 40)

        tab_names = ["Playback", "Recording", "Sounds"]
        cur = 0 if self.mode == "playback" else 1
        x = 18
        for i, name in enumerate(tab_names):
            if i == cur:
                p.setBrush(QColor("#14365a"))
                p.setPen(QPen(accent, 1))
            else:
                p.setBrush(QColor("#0f1e33"))
                p.setPen(QPen(QColor("#334155"), 1))
            p.drawRoundedRect(x, 48, 90, 26, 4, 4)
            p.setPen(accent if i == cur else QColor("#94a3b8"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold if i == cur else QFont.Weight.Normal))
            p.drawText(x + 15, 66, name)
            x += 96

        p.setBrush(QColor("#050d1c"))
        p.setPen(QPen(QColor("#334155"), 1))
        p.drawRoundedRect(18, 84, 340, 118, 8, 8)

        p.setBrush(QColor("#102a43"))
        p.setPen(QPen(QColor("#10b981"), 1.5))
        p.drawRoundedRect(26, 92, 324, 48, 6, 6)
        p.setPen(QColor("#f8fafc"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        name1 = "VoiceMeeter Input" if self.mode == "playback" else "VoiceMeeter Output (B1)"
        p.drawText(72, 112, name1)
        p.setPen(QColor("#34d399"))
        p.setFont(QFont("Segoe UI", 8))
        sub1 = "✓ Default Device — میکروفون برنامه‌ی تماس (فقط صدای ترجمه)" if self.mode == "recording" else "✓ Default Device — خروجی صدای برنامه‌ی تماس"
        p.drawText(72, 130, sub1)
        p.setBrush(QColor("#10b981"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(322, 114, 18, 18)
        p.setPen(QColor("#fff"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        p.drawText(328, 128, "✓")

        p.setBrush(QColor("#0b1829"))
        p.setPen(QPen(QColor("#334155"), 1))
        p.drawRoundedRect(26, 148, 324, 48, 6, 6)
        p.setPen(QColor("#e2e8f0"))
        p.setFont(QFont("Segoe UI", 10))
        name2 = "Headphones (گوش شما)" if self.mode == "playback" else "Stereo Mix (پشتیبان)"
        p.drawText(72, 168, name2)
        p.setPen(QColor("#94a3b8"))
        p.setFont(QFont("Segoe UI", 8))
        sub2 = "شنیدن صدای ترجمه" if self.mode == "playback" else "در صورت نبود VoiceMeeter"
        p.drawText(72, 186, sub2)

        p.setBrush(QColor("#1e2c46"))
        p.setPen(QPen(QColor("#475569"), 1))
        p.drawRoundedRect(380, 104, 120, 30, 6, 6)
        p.setPen(QColor("#e2e8f0"))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(405, 124, "Set Default")
        p.setBrush(QColor("#1e2c46"))
        p.setPen(QPen(QColor("#475569"), 1))
        p.drawRoundedRect(380, 144, 120, 30, 6, 6)
        p.drawText(418, 164, "Properties")

        p.setBrush(QColor("#1e2c46"))
        p.setPen(QPen(QColor("#475569"), 1))
        p.drawRoundedRect(w - 200, h - 40, 80, 26, 6, 6)
        p.drawText(w - 178, h - 22, "OK")
        p.drawRoundedRect(w - 110, h - 40, 80, 26, 6, 6)
        p.drawText(w - 88, h - 22, "Cancel")


# ============================================================
# پنجره اصلی
# ============================================================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("VoiceBridge Studio Pro — مترجم هم‌زمان صوتی ترکمنی ↔ فارسی")
        self.resize(1240, 840)
        self.setMinimumSize(960, 640)
        self.engine = VoiceBridgeEngine()
        self._build_ui()
        self._connect_signals()
        self._load_state()

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)

        # پس‌زمینه 3D زیر همه چیز
        self.bg3d = Background3D(root)
        self.bg3d.lower()
        self.bg3d.setGeometry(0, 0, self.width(), self.height())

        main = QVBoxLayout(root)
        main.setContentsMargins(16, 14, 16, 14)
        main.setSpacing(10)

        # --- هدر ---
        header = QFrame()
        style_panel(header)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(18, 12, 18, 12)
        brand_wrap = QVBoxLayout()
        title = QLabel("🌐 VoiceBridge Studio Pro")
        title.setStyleSheet(
            "color: #38bdf8; font-size: 21px; font-weight: 900; "
            "letter-spacing: 0.5px;"
        )
        subtitle = QLabel("مترجم هم‌زمان صوتی ترکمنی ↔ فارسی • موتور رایگان هوش مصنوعی")
        subtitle.setStyleSheet("color: #94a3b8; font-size: 11px;")
        brand_wrap.addWidget(title)
        brand_wrap.addWidget(subtitle)
        hl.addLayout(brand_wrap)
        hl.addStretch()
        self.status_label = QLabel("آماده • F4 یا F5 برای شروع")
        self.status_label.setStyleSheet(
            "color: #7dd3fc; font-weight: 700; font-size: 12px; "
            "background: rgba(56, 189, 248, 0.12); "
            "border: 1px solid rgba(56, 189, 248, 0.35); "
            "border-radius: 999px; padding: 6px 14px;"
        )
        hl.addWidget(self.status_label)
        main.addWidget(header)

        # --- بنر ---
        banner = QLabel("✨ سلام فرشته جان، این اپلیکیشن با عشق تقدیم به تو ✨")
        banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        banner.setStyleSheet("""
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 rgba(236, 72, 153, 0.10),
                stop:0.5 rgba(14, 165, 233, 0.16),
                stop:1 rgba(236, 72, 153, 0.10));
            color: #fbcfe8;
            border: 1px solid rgba(236, 72, 153, 0.35);
            border-radius: 12px;
            padding: 8px;
            font-size: 13px;
            font-weight: 800;
            letter-spacing: 0.3px;
        """)
        main.addWidget(banner)

        # --- نوار صدا 3D ---
        viz_frame = QFrame()
        style_panel(viz_frame)
        vl = QVBoxLayout(viz_frame)
        vl.setContentsMargins(16, 10, 16, 10)
        viz_hdr = QHBoxLayout()
        viz_lbl = QLabel("🎚️ نوار صدای سه‌بعدی")
        viz_lbl.setStyleSheet("color: #e0f2fe; font-weight: 800;")
        self.viz_mode_badge = QLabel("حالت آماده")
        self.viz_mode_badge.setStyleSheet("color: #94a3b8; font-size: 11px;")
        self.viz_percent = QLabel("0%")
        self.viz_percent.setStyleSheet(
            "color: #34d399; font-weight: 800; font-family: Consolas; font-size: 13px;"
        )
        viz_hdr.addWidget(viz_lbl)
        viz_hdr.addWidget(self.viz_mode_badge)
        viz_hdr.addStretch()
        viz_hdr.addWidget(self.viz_percent)
        vl.addLayout(viz_hdr)
        self.equalizer = EqualizerWidget()
        vl.addWidget(self.equalizer)
        main.addWidget(viz_frame)

        # --- تب‌ها ---
        tabs = QTabWidget()
        tabs.addTab(self._build_room_tab(), "🎙️ اتاق مکالمه")
        tabs.addTab(self._build_settings_tab(), "⚙️ تنظیمات")
        tabs.addTab(self._build_help_tab(), "📘 راهنما و صدا")
        main.addWidget(tabs, 1)

    # -------------------- اتاق مکالمه --------------------
    def _build_room_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 8, 0, 0)
        grid = QGridLayout()
        grid.setSpacing(12)

        # کارت ترکمنی → فارسی
        tk_frame = QFrame()
        style_panel(tk_frame)
        tl = QVBoxLayout(tk_frame)
        tl.setContentsMargins(16, 14, 16, 14)
        th = QHBoxLayout()
        th.addWidget(QLabel("⬅ ترکمنی ⟵ ترجمه فارسی"))
        th.addStretch()
        self.btn_clear_tk = QPushButton("پاک کردن")
        style_btn(self.btn_clear_tk, "ghost")
        self.btn_clear_tk.clicked.connect(lambda: self.tk_feed.clear())
        th.addWidget(self.btn_clear_tk)
        tl.addLayout(th)
        self.tk_feed = QTextEdit()
        self.tk_feed.setReadOnly(True)
        self.tk_feed.setStyleSheet("QTextEdit { border-left: 4px solid #0ea5e9; }")
        tl.addWidget(self.tk_feed)
        grid.addWidget(tk_frame, 0, 0)

        # کارت فارسی → ترکمنی
        fa_frame = QFrame()
        style_panel(fa_frame)
        fl = QVBoxLayout(fa_frame)
        fl.setContentsMargins(16, 14, 16, 14)
        fh = QHBoxLayout()
        fh.addWidget(QLabel("⬅ فارسی ⟵ ترجمه ترکمنی"))
        fh.addStretch()
        self.btn_clear_fa = QPushButton("پاک کردن")
        style_btn(self.btn_clear_fa, "ghost")
        self.btn_clear_fa.clicked.connect(lambda: self.fa_feed.clear())
        fh.addWidget(self.btn_clear_fa)
        fl.addLayout(fh)
        self.fa_feed = QTextEdit()
        self.fa_feed.setReadOnly(True)
        self.fa_feed.setStyleSheet("QTextEdit { border-left: 4px solid #10b981; }")
        fl.addWidget(self.fa_feed)
        ql = QHBoxLayout()
        self.quick_input = QLineEdit()
        self.quick_input.setPlaceholderText("پیام فارسی فوری بنویسید و Enter بزنید...")
        self.quick_input.returnPressed.connect(self._send_quick)
        btn_q = QPushButton("ارسال و پخش 🔊")
        style_btn(btn_q, "green")
        btn_q.clicked.connect(self._send_quick)
        ql.addWidget(self.quick_input)
        ql.addWidget(btn_q)
        fl.addLayout(ql)
        grid.addWidget(fa_frame, 0, 1)

        # دکمه‌ی اصلی روشن/خاموش
        control = QFrame()
        style_panel(control)
        cl = QHBoxLayout(control)
        cl.setContentsMargins(16, 12, 16, 12)
        self.btn_live = QPushButton("🎧 شروع مکالمه زنده (F4)")
        style_btn(self.btn_live, BTN_CYAN)
        self.btn_live.setMinimumHeight(52)
        self.btn_live.clicked.connect(lambda: self.engine.toggle_live())
        info = QLabel("🎯 با یک کلیک، برنامه صدای VoiceMeeter را گوش می‌دهد، زبان را خودکار تشخیص می‌دهد (فارسی یا ترکمنی) و ترجمه می‌کند.")
        info.setStyleSheet("color: #94a3b8; font-size: 12px;")
        info.setWordWrap(True)
        cl.addWidget(self.btn_live, 1)
        cl.addWidget(info, 2)

        v.addLayout(grid, 1)
        v.addWidget(control)
        return page

    def _send_quick(self):
        txt = self.quick_input.text().strip()
        if not txt:
            return
        self.quick_input.clear()
        self.engine.update_config(self._read_config())
        self.engine.send_quick_text(txt)

    # -------------------- تنظیمات --------------------
    def _build_settings_tab(self):
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; } "
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 8, 0, 8)
        v.setSpacing(12)

        info = QLabel(
            "✅ موتور محلی/آفلاین فعال است. تشخیص گفتار با Whisper و ترجمه با NLLB-200 "
            "کاملاً روی سیستم خودت اجرا می‌شود (بدون نیاز به اینترنت)، و گوینده با Edge TTS "
            "(نیاز به اینترنت) یا pyttsx3 آفلاین پخش می‌شود."
        )
        info.setWordWrap(True)
        info.setStyleSheet("""
            background: rgba(14, 165, 233, 0.12);
            border: 1px solid rgba(56, 189, 248, 0.4);
            border-radius: 10px;
            padding: 10px;
            color: #cffafe;
        """)
        v.addWidget(info)

        # گروه دستگاه‌های صدا
        audio_group = QFrame()
        style_panel(audio_group)
        al = QVBoxLayout(audio_group)
        al.setContentsMargins(16, 14, 16, 14)
        al.setSpacing(10)
        al.addWidget(QLabel("🎧 دستگاه‌های صدا"))

        al.addWidget(QLabel("میکروفون ورودی (برای VoiceMeeter: «VoiceMeeter Aux Output» را انتخاب کن):"))
        self.combo_mic = QComboBox()
        for idx, label in list_input_devices():
            self.combo_mic.addItem(label, idx)
        al.addWidget(self.combo_mic)

        al.addWidget(QLabel("خروجی پخش TTS (برای VoiceMeeter: «VoiceMeeter Aux Input» را انتخاب کن):"))
        self.combo_spk = QComboBox()
        for idx, label in list_output_devices():
            self.combo_spk.addItem(label, idx)
        al.addWidget(self.combo_spk)

        btn_refresh = QPushButton("🔄 تازه‌سازی دستگاه‌ها")
        style_btn(btn_refresh, "ghost")
        btn_refresh.clicked.connect(self._refresh_devices)
        al.addWidget(btn_refresh)
        v.addWidget(audio_group)

        # گروه گوینده
        voice_group = QFrame()
        style_panel(voice_group)
        vl = QVBoxLayout(voice_group)
        vl.setContentsMargins(16, 14, 16, 14)
        vl.setSpacing(10)
        vl.addWidget(QLabel("🔊 گوینده طبیعی و شبکه"))
        vl.addWidget(QLabel("گوینده ترکمنی (Edge TTS):"))
        self.combo_voice = QComboBox()
        for vid, label in EDGE_TTS_VOICES:
            self.combo_voice.addItem(label, vid)
        vl.addWidget(self.combo_voice)
        vl.addWidget(QLabel("سرعت گفتار:"))
        self.combo_rate = QComboBox()
        for rid, label in [("-10%", "کمی آرام‌تر (-10%)"), ("+0%", "عادی (0%)"), ("+10%", "کمی تندتر (+10%)")]:
            self.combo_rate.addItem(label, rid)
        vl.addWidget(self.combo_rate)
        vl.addWidget(QLabel("پروکسی HTTP (اختیاری):"))
        self.proxy_input = QLineEdit()
        self.proxy_input.setPlaceholderText("مثلاً http://127.0.0.1:10809")
        vl.addWidget(self.proxy_input)
        self.chk_env_proxy = QCheckBox("استفاده از پروکسی سیستم")
        self.chk_env_proxy.setChecked(True)
        vl.addWidget(self.chk_env_proxy)
        v.addWidget(voice_group)

        # گروه VAD
        vad_group = QFrame()
        style_panel(vad_group)
        vadl = QVBoxLayout(vad_group)
        vadl.setContentsMargins(16, 14, 16, 14)
        vadl.setSpacing(10)
        vadl.addWidget(QLabel("🎚️ تشخیص هوشمند پایان جمله"))
        self.lbl_hang = QLabel("زمان مکث پایان جمله: 1.35 ثانیه")
        vadl.addWidget(self.lbl_hang)
        self.slider_hang = QSlider(Qt.Orientation.Horizontal)
        self.slider_hang.setRange(60, 250)
        self.slider_hang.setValue(135)
        self.slider_hang.valueChanged.connect(
            lambda val: self.lbl_hang.setText(f"زمان مکث پایان جمله: {val/100:.2f} ثانیه")
        )
        vadl.addWidget(self.slider_hang)

        self.lbl_max = QLabel("حداکثر طول هر قطعه: 18 ثانیه")
        vadl.addWidget(self.lbl_max)
        self.slider_max = QSlider(Qt.Orientation.Horizontal)
        self.slider_max.setRange(8, 30)
        self.slider_max.setValue(18)
        self.slider_max.valueChanged.connect(
            lambda val: self.lbl_max.setText(f"حداکثر طول هر قطعه: {val} ثانیه")
        )
        vadl.addWidget(self.slider_max)

        self.chk_pause = QCheckBox("مکث موقت میکروفون حین پخش صدا")
        vadl.addWidget(self.chk_pause)
        v.addWidget(vad_group)

        btn_row = QHBoxLayout()
        btn_save = QPushButton("💾 ذخیره تنظیمات")
        style_btn(btn_save, "green")
        btn_save.clicked.connect(self._save_config)
        btn_test = QPushButton("🩺 تست سرویس‌ها و میکروفون")
        style_btn(btn_test, BTN_CYAN)
        btn_test.clicked.connect(self._test_connection)
        btn_row.addWidget(btn_save)
        btn_row.addStretch()
        btn_row.addWidget(btn_test)
        v.addLayout(btn_row)
        v.addStretch()

        scroll.setWidget(inner)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        return page

    def _refresh_devices(self):
        self.combo_mic.clear()
        for idx, label in list_input_devices():
            self.combo_mic.addItem(label, idx)
        self.combo_spk.clear()
        for idx, label in list_output_devices():
            self.combo_spk.addItem(label, idx)
        self.status_label.setText("✓ دستگاه‌ها تازه شدند")

    # -------------------- راهنما --------------------
    def _build_help_tab(self):
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; } "
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 8, 0, 8)
        v.setSpacing(12)

        def add_paragraph(text):
            lbl = QLabel(text)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: #e2e8f0; font-size: 13px; padding: 4px;")
            v.addWidget(lbl)

        def add_diagram(title, mode):
            box = QFrame()
            style_panel(box)
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 10, 10, 10)
            t = QLabel(title)
            t.setStyleSheet("color: #94a3b8; font-weight: 700;")
            bl.addWidget(t)
            bl.addWidget(WinSoundDiagram(mode=mode))
            v.addWidget(box)

        title = QLabel("📘 راهنمای VoiceMeeter Banana (مسیر دوطرفه)")
        title.setStyleSheet("color: #38bdf8; font-size: 16px; font-weight: 900; padding: 6px 0;")
        v.addWidget(title)

        add_paragraph(
            "۱) نصب: نسخه‌ی Banana از vb-audio.com را نصب و ویندوز را ری‌استارت کن. به Virtual "
            "Cable جداگانه نیازی نیست؛ Banana خودش دو «کابل مجازی» مستقل دارد: یکی فقط برای "
            "فرستادن صدای ترجمه‌شده به طرف مقابل (باس B1)، یکی فقط برای شنیدن ترکیب صدای خودت و "
            "طرف مقابل توسط VoiceBridge (باس B2). این جدایی از ایجاد اکو/تداخل جلوگیری می‌کند."
        )

        add_paragraph(
            "۲) تنظیمات داخل VoiceMeeter:\n"
            "• Hardware Input 1 (میکروفون هدست تو) → فقط B2 را فعال کن\n"
            "• Virtual Input 1 (از برنامه‌ی تماس می‌آید) → B2 را فعال کن، و اگر می‌خوای صدای اصلی "
            "طرف مقابل را هم بشنوی، A1 را هم فعال کن\n"
            "• Virtual Input 2 (خروجی ترجمه‌ی VoiceBridge) → B1 را فعال کن، و اگر خواستی خودت هم "
            "ترجمه را بشنوی، A1 را هم فعال کن"
        )

        add_paragraph(
            "۳) در برنامه‌ی تماس تصویری (واتس‌اپ/تلگرام/زوم/دیسکورد و...):\n"
            "• خروجی صدا (Speaker) → «VoiceMeeter Input (VB-Audio VoiceMeeter VAIO)»\n"
            "• میکروفون (Microphone) → «VoiceMeeter Output (VB-Audio VoiceMeeter VAIO)» — این "
            "باس فقط حامل صدای ترجمه‌شده است، نه صدای خام تو\n"
            "اگر برنامه‌ی تماس چنین تنظیماتی نداشت، به‌جایش در ویندوز (mmsys.cpl) این دو را "
            "پیش‌فرض سیستم کن."
        )

        add_diagram("🖼️ نمای شماتیک تب Playback (پخش)", "playback")
        add_diagram("🖼️ نمای شماتیک تب Recording (ضبط)", "recording")

        add_paragraph(
            "۴) در تب «تنظیمات» همین برنامه:\n"
            "• «میکروفون ورودی» → «VoiceMeeter Aux Output (VB-Audio VoiceMeeter AUX VAIO)»\n"
            "• «خروجی پخش TTS» → «VoiceMeeter Aux Input (VB-Audio VoiceMeeter AUX VAIO)»\n"
            "• دکمه‌ی «شروع مکالمه زنده (F4)» را بزن؛ زبان هر جمله خودکار تشخیص داده می‌شود "
            "(فارسی ↔ ترکمنی/ترکی) و بر همین اساس ترجمه+پخش انجام می‌شود"
        )

        add_paragraph(
            "۵) چرا ترجمه انجام نمی‌شود؟\n"
            "• اگر در «تست سرویس‌ها» سطح میکروفون صفر بود، یعنی مسیر B2 در VoiceMeeter درست وصل "
            "نشده — نوارهای Hardware Input 1 و Virtual Input 1 را بررسی کن\n"
            "• اگر طرف مقابل چیزی نمی‌شنود، دکمه‌ی B1 زیر «Virtual Input 2» را بررسی کن و مطمئن "
            "شو میکروفون برنامه‌ی تماس واقعاً روی «VoiceMeeter Output» تنظیم شده"
        )

        add_paragraph(
            "۶) با این چیدمان، صدای ترجمه‌شده هیچ‌وقت وارد باس B2 نمی‌شود، پس خودِ VoiceBridge "
            "صدای خودش را دوباره نمی‌شنود و اکو/حلقه‌ی صوتی پیش نمی‌آید — جدا بودن دو کابل مجازی "
            "همین را تضمین می‌کند (مکانیزم خاموش‌کردن موقت میکروفون حین پخش هم به‌عنوان محافظ اضافه فعال است)."
        )

        add_paragraph(
            "۷) کلیدهای میانبر: F4 = شروع/توقف مکالمه زنده، Ctrl+Q = خروج."
        )
        v.addStretch()

        scroll.setWidget(inner)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        return page

    # -------------------- سیگنال‌ها --------------------
    def _connect_signals(self):
        self.engine.level_changed.connect(self._on_level)
        self.engine.live_state_changed.connect(self._on_live_state)
        self.engine.tk_sub.connect(self._on_tk_sub)
        self.engine.fa_tk_line.connect(self._on_fa_tk)
        self.engine.status_msg.connect(lambda m: self.status_label.setText(m))
        self.engine.error_msg.connect(self._on_error)

        sc_f4 = QShortcut(QKeySequence("F4"), self)
        sc_f4.activated.connect(lambda: self.engine.toggle_live())
        sc_quit = QShortcut(QKeySequence("Ctrl+Q"), self)
        sc_quit.activated.connect(self.close)

    def _on_level(self, level):
        self.equalizer.set_level(level)
        self.viz_percent.setText(f"{level}%")

    def _on_live_state(self, state):
        live = state.get("live", False)
        mic = state.get("mic", "")
        self.equalizer.set_live(live)

        if live:
            self.btn_live.setText("⏹ توقف مکالمه زنده (F4)")
            style_btn(self.btn_live, BTN_DANGER)
            self.status_label.setText(f"زنده • {mic or 'میکروفون'}")
            self.viz_mode_badge.setText(f"شنیدن زنده روی {mic or 'Default'} • تشخیص خودکار زبان")
        else:
            self.btn_live.setText("🎧 شروع مکالمه زنده (F4)")
            style_btn(self.btn_live, BTN_CYAN)
            self.status_label.setText("آماده • F4 برای شروع")
            self.viz_mode_badge.setText("حالت آماده")
            self.viz_percent.setText("0%")

    def _on_tk_sub(self, payload):
        src = html.escape(payload.get("source", ""))
        tr = html.escape(payload.get("translated", ""))
        engine = html.escape(payload.get("engine", "AI Free"))
        html_block = (
            '<div style="background: rgba(14, 165, 233, 0.12); '
            'padding: 10px; border-radius: 10px; margin: 4px 0; '
            'border-left: 3px solid #38bdf8;">'
            f'<div style="color:#94a3b8; font-size:11px;">{src}</div>'
            f'<div style="color:#f8fafc; font-size:14px; font-weight:600; margin-top:4px;">{tr}</div>'
            f'<div style="color:#7dd3fc; font-size:10px; margin-top:4px;">{engine}</div>'
            '</div>'
        )
        self.tk_feed.append(html_block)
        sb = self.tk_feed.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_fa_tk(self, payload):
        src = html.escape(payload.get("source", ""))
        tr = html.escape(payload.get("translated", ""))
        engine = html.escape(payload.get("engine", "AI Free"))
        html_block = (
            '<div style="background: rgba(16, 185, 129, 0.12); '
            'padding: 10px; border-radius: 10px; margin: 4px 0; '
            'border-left: 3px solid #10b981;">'
            f'<div style="color:#94a3b8; font-size:11px;">{src}</div>'
            f'<div style="color:#86efac; font-size:14px; font-weight:600; margin-top:4px;">{tr}</div>'
            f'<div style="color:#34d399; font-size:10px; margin-top:4px;">{engine}</div>'
            '</div>'
        )
        self.fa_feed.append(html_block)
        sb = self.fa_feed.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_error(self, msg):
        self.status_label.setText(f"⚠️ {msg[:80]}")

    def _read_config(self):
        return {
            "edge_voice": self.combo_voice.currentData() or "tr-TR-EmelNeural",
            "tts_rate": self.combo_rate.currentData() or "+0%",
            "proxy_url": self.proxy_input.text().strip(),
            "use_env_proxy": self.chk_env_proxy.isChecked(),
            "silence_hang": self.slider_hang.value() / 100.0,
            "max_utterance_sec": float(self.slider_max.value()),
            "pause_mic_during_tts": self.chk_pause.isChecked(),
            "mic_device": self.combo_mic.currentData() if self.combo_mic.currentData() is not None else -1,
            "spk_device": self.combo_spk.currentData() if self.combo_spk.currentData() is not None else -1,
        }

    def _save_config(self):
        self.engine.update_config(self._read_config())

    def _test_connection(self):
        self.engine.update_config(self._read_config())
        self.status_label.setText("⏳ در حال تست...")

        def _work():
            try:
                msg = self.engine.test_connection()
                self._show_test_result(msg)
            except Exception as e:
                self._show_test_result(f"❌ خطای تست: {e}")

        threading.Thread(target=_work, daemon=True).start()

    def _show_test_result(self, msg):
        self.status_label.setText("✓ تست انجام شد")
        QMessageBox.information(self, "نتیجه تست سرویس‌ها", msg)

    def _load_state(self):
        c = self.engine.cfg
        idx = self.combo_voice.findData(c.get("edge_voice", "tr-TR-EmelNeural"))
        if idx >= 0:
            self.combo_voice.setCurrentIndex(idx)
        idx = self.combo_rate.findData(c.get("tts_rate", "+0%"))
        if idx >= 0:
            self.combo_rate.setCurrentIndex(idx)
        idx = self.combo_mic.findData(int(c.get("mic_device", -1)))
        if idx >= 0:
            self.combo_mic.setCurrentIndex(idx)
        idx = self.combo_spk.findData(int(c.get("spk_device", -1)))
        if idx >= 0:
            self.combo_spk.setCurrentIndex(idx)
        self.proxy_input.setText(c.get("proxy_url", ""))
        self.chk_env_proxy.setChecked(c.get("use_env_proxy", True))
        try:
            self.slider_hang.setValue(int(float(c.get("silence_hang", 1.35)) * 100))
        except Exception:
            pass
        try:
            self.slider_max.setValue(int(float(c.get("max_utterance_sec", 18))))
        except Exception:
            pass
        self.chk_pause.setChecked(c.get("pause_mic_during_tts", False))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "bg3d"):
            self.bg3d.setGeometry(0, 0, self.width(), self.height())

    def closeEvent(self, event):
        try:
            self.engine.stop_live()
        except Exception:
            pass
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    icon = make_app_icon()
    app.setWindowIcon(icon)
    win = MainWindow()
    win.setWindowIcon(icon)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
