import random
import sys
import threading

from PyQt6.QtCore import Qt, QTimer, QPointF, pyqtSignal
from PyQt6.QtGui import (
    QPainter, QColor, QPen, QFont, QPolygonF, QShortcut, QKeySequence,
)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QLabel, QPushButton, QTextEdit, QScrollArea, QComboBox, QLineEdit,
    QSlider, QCheckBox, QTabWidget, QFrame, QSizePolicy, QMessageBox,
)

from engine import VoiceBridgeEngine, EDGE_TTS_VOICES

# ============================================================
# استایل‌های سراسری (QSS - داخل خود پایتون)
# ============================================================
QSS = """
QMainWindow, QWidget#root {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #081124, stop:0.55 #060a16, stop:1 #03060e);
    color: #f1f5f9;
}
QFrame[isPanel="true"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #131e36, stop:1 #0b1224);
    border: 1px solid rgba(148, 163, 184, 0.2);
    border-radius: 16px;
}
QPushButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #0ea5e9, stop:1 #0284c7);
    color: white;
    border: none;
    border-radius: 10px;
    padding: 8px 16px;
    font-weight: 700;
    font-size: 13px;
}
QPushButton:hover { background: #38bdf8; }
QPushButton:pressed { background: #0369a1; padding-top: 10px; }
QPushButton[kind="purple"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #9333ea, stop:1 #7c3aed);
}
QPushButton[kind="purple"]:hover { background: #a855f7; }
QPushButton[kind="green"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #22c55e, stop:1 #16a34a);
}
QPushButton[kind="green"]:hover { background: #34d399; }
QPushButton[kind="danger"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f87171, stop:1 #dc2626);
}
QPushButton[kind="danger"]:hover { background: #ef4444; }
QPushButton[kind="ghost"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #334155, stop:1 #1e293b);
    color: #e2e8f0;
}
QPushButton[kind="ghost"]:hover { background: #475569; }
QTextEdit {
    background: #050a16;
    color: #f8fafc;
    border: 1px solid rgba(148, 163, 184, 0.2);
    border-radius: 10px;
    padding: 10px;
    font-size: 13px;
}
QComboBox, QLineEdit {
    background: #040914;
    color: #f1f5f9;
    border: 1px solid rgba(148, 163, 184, 0.3);
    border-radius: 9px;
    padding: 7px 10px;
    font-size: 13px;
}
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: none; color: #38bdf8; }
QComboBox QAbstractItemView {
    background: #0b1326;
    color: #e2e8f0;
    border: 1px solid rgba(56, 189, 248, 0.5);
    selection-background-color: #102a43;
    selection-color: #38bdf8;
    outline: none;
}
QTabBar::tab {
    background: #070d1d;
    color: #94a3b8;
    padding: 8px 16px;
    border-radius: 8px;
    margin: 2px;
    font-weight: 700;
    font-size: 13px;
}
QTabBar::tab:selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3b82f6, stop:1 #7c3aed);
    color: white;
}
QTabBar::tab:hover:!selected { color: #f1f5f9; }
QTabWidget::pane { border: none; top: -2px; }
QScrollArea { border: none; background: transparent; }
QLabel { color: #cbd5e1; font-size: 13px; }
QSlider::groove:horizontal {
    height: 8px; background: #0b1428; border-radius: 4px;
}
QSlider::handle:horizontal {
    background: #38bdf8; width: 18px; height: 18px;
    margin: -6px 0; border-radius: 9px;
}
QSlider::sub-page:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0ea5e9, stop:1 #7c3aed);
    border-radius: 4px;
}
QCheckBox { color: #cbd5e1; spacing: 8px; }
QCheckBox::indicator {
    width: 18px; height: 18px;
    background: #040914; border: 1px solid #475569; border-radius: 4px;
}
QCheckBox::indicator:checked { background: #38bdf8; border-color: #38bdf8; }
QScrollBar:vertical {
    background: #040812; width: 10px; border-radius: 5px; margin: 0;
}
QScrollBar::handle:vertical {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #38bdf8, stop:1 #a855f7);
    border-radius: 5px; min-height: 30px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
"""

BTN_CYAN = "kind"
BTN_PURPLE = "purple"
BTN_DANGER = "danger"


def style_panel(widget: QFrame):
    widget.setProperty("isPanel", "true")


def style_btn(btn: QPushButton, kind: str):
    btn.setProperty("kind", kind)
    btn.style().unpolish(btn)
    btn.style().polish(btn)


# ============================================================
# اکولایزر سه‌بعدی (رسم با QPainter، بدون هیچ فایل تصویری)
# ============================================================
class EqualizerWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(85)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.level = 0
        self.tk_live = False
        self.fa_live = False
        self.bar_heights = [0.08] * 24
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.update)
        self._timer.start(33)

    def set_level(self, level):
        self.level = level

    def set_live(self, tk, fa):
        self.tk_live = tk
        self.fa_live = fa

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        floor_y = h - 10
        p.setPen(QPen(QColor(56, 189, 248, 40), 1))
        p.drawLine(0, floor_y, w, floor_y)

        any_live = self.tk_live or self.fa_live
        both_live = self.tk_live and self.fa_live
        norm = max(0.08, min(1, self.level / 100.0)) if any_live else 0.06
        center = 12
        gap = 6
        bar_w = max(8, int((w - gap * 25) / 24))
        depth_x, depth_y = 5, 4

        for i in range(24):
            dist = abs(i - center) / center
            jitter = 0.78 + random.random() * 0.38 if any_live and self.level > 3 else 1
            target = max(0.08, min(1, norm * (1 - 0.52 * dist) * jitter))
            self.bar_heights[i] += (target - self.bar_heights[i]) * 0.35
            bh = max(6, int((floor_y - 6) * self.bar_heights[i]))
            x = gap + i * (bar_w + gap)
            y = floor_y - bh

            if any_live and self.bar_heights[i] > 0.1:
                if both_live:
                    fc = QColor("#0284c7") if i % 2 == 0 else QColor("#7c3aed")
                    tc = QColor("#7dd3fc") if i % 2 == 0 else QColor("#d8b4fe")
                    sc = QColor("#0369a1") if i % 2 == 0 else QColor("#5b21b6")
                elif self.tk_live:
                    fc, tc, sc = QColor("#0284c7"), QColor("#7dd3fc"), QColor("#0369a1")
                else:
                    fc, tc, sc = QColor("#7c3aed"), QColor("#d8b4fe"), QColor("#5b21b6")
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
# دیاگرام شماتیک کنترل پنل صدای ویندوز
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
        accent = QColor("#38bdf8") if self.mode == "playback" else QColor("#a855f7")

        p.setBrush(QColor("#0b1326"))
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
                p.setBrush(QColor("#1e293b"))
                p.setPen(QPen(accent, 1))
            else:
                p.setBrush(QColor("#111827"))
                p.setPen(QPen(QColor("#334155"), 1))
            p.drawRoundedRect(x, 48, 90, 26, 4, 4)
            p.setPen(accent if i == cur else QColor("#94a3b8"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold if i == cur else QFont.Weight.Normal))
            p.drawText(x + 15, 66, name)
            x += 96

        # Device list panel
        p.setBrush(QColor("#060b18"))
        p.setPen(QPen(QColor("#334155"), 1))
        p.drawRoundedRect(18, 84, 340, 118, 8, 8)

        # Default row
        p.setBrush(QColor("#13213e") if self.mode == "playback" else QColor("#211338"))
        p.setPen(QPen(QColor("#22c55e"), 1.5))
        p.drawRoundedRect(26, 92, 324, 48, 6, 6)
        p.setPen(QColor("#f8fafc"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        name1 = "Headphones (Realtek / Headset)" if self.mode == "playback" else "Microphone (Headset / Laptop)"
        p.drawText(72, 112, name1)
        p.setPen(QColor("#86efac") if self.mode == "playback" else QColor("#d8b4fe"))
        p.setFont(QFont("Segoe UI", 8))
        sub1 = "✓ Default Device — پیش‌فرض پخش" if self.mode == "playback" else "✓ Default Device — ورودی میکروفون"
        p.drawText(72, 130, sub1)
        p.setBrush(QColor("#22c55e"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(322, 114, 18, 18)
        p.setPen(QColor("#fff"))
        p.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        p.drawText(328, 128, "✓")

        # Other row
        p.setBrush(QColor("#0b1428"))
        p.setPen(QPen(QColor("#334155"), 1))
        p.drawRoundedRect(26, 148, 324, 48, 6, 6)
        p.setPen(QColor("#e2e8f0"))
        p.setFont(QFont("Segoe UI", 10))
        name2 = "Speakers (Laptop)" if self.mode == "playback" else "Stereo Mix (Realtek)"
        p.drawText(72, 168, name2)
        p.setPen(QColor("#94a3b8"))
        p.setFont(QFont("Segoe UI", 8))
        sub2 = "Ready (اسپیکر لپ‌تاپ)" if self.mode == "playback" else "ضبط صدای خروجی سیستم / ویدیو چت"
        p.drawText(72, 186, sub2)

        # Right buttons
        p.setBrush(QColor("#1e293b"))
        p.setPen(QPen(QColor("#475569"), 1))
        p.drawRoundedRect(380, 104, 120, 30, 6, 6)
        p.setPen(QColor("#e2e8f0"))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(405, 124, "Set Default")

        p.setBrush(QColor("#1e293b"))
        p.setPen(QPen(QColor("#475569"), 1))
        p.drawRoundedRect(380, 144, 120, 30, 6, 6)
        p.drawText(418, 164, "Configure" if self.mode == "playback" else "Properties")

        # OK / Cancel
        p.setBrush(QColor("#1e293b"))
        p.setPen(QPen(QColor("#475569"), 1))
        p.drawRoundedRect(w - 200, h - 40, 80, 26, 6, 6)
        p.drawText(w - 178, h - 22, "OK")
        p.drawRoundedRect(w - 110, h - 40, 80, 26, 6, 6)
        p.drawText(w - 88, h - 22, "Cancel")


# ============================================================
# پنجره اصلی
# ============================================================
class MainWindow(QMainWindow):
    test_result_ready = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("VoiceBridge Studio Pro — مترجم هم‌زمان صوتی ترکمنی ↔ فارسی")
        self.resize(1220, 820)
        self.setMinimumSize(900, 600)
        self.engine = VoiceBridgeEngine()
        self._build_ui()
        self._connect_signals()
        self._load_state()
        self.test_result_ready.connect(self._show_test_result)

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(14, 12, 14, 12)
        main.setSpacing(10)

        # --- Header ---
        header = QFrame()
        style_panel(header)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 10, 16, 10)
        title = QLabel("🎙️ VoiceBridge Studio Pro")
        title.setStyleSheet("color: #38bdf8; font-size: 20px; font-weight: 800;")
        subtitle = QLabel("مترجم هم‌زمان صوتی ترکمنی ↔ فارسی • موتور رایگان بدون کلید")
        subtitle.setStyleSheet("color: #94a3b8; font-size: 11px;")
        hl.addWidget(title)
        hl.addWidget(subtitle)
        hl.addStretch()
        self.status_label = QLabel("آماده • F4 ترکمنی / F5 فارسی")
        self.status_label.setStyleSheet("color: #38bdf8; font-weight: 700;")
        hl.addWidget(self.status_label)
        main.addWidget(header)

        # --- Banner ---
        banner = QLabel("✨ سلام فرشته جان، این اپلیکیشن با عشق تقدیم به تو؛ امیدوارم همیشه بدرخشی ✨")
        banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        banner.setStyleSheet("""
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #17213a, stop:1 #222f52);
            color: #fde047;
            border: 1px solid rgba(253, 224, 71, 0.32);
            border-radius: 10px;
            padding: 6px;
            font-weight: 700;
        """)
        main.addWidget(banner)

        # --- Visualizer ---
        viz_frame = QFrame()
        style_panel(viz_frame)
        vl = QVBoxLayout(viz_frame)
        vl.setContentsMargins(14, 10, 14, 10)
        viz_hdr = QHBoxLayout()
        viz_lbl = QLabel("🎚️ نوار صدای 3D")
        viz_lbl.setStyleSheet("color: #e0f2fe; font-weight: 700;")
        self.viz_mode_badge = QLabel("حالت آماده")
        self.viz_mode_badge.setStyleSheet("color: #94a3b8; font-size: 10px;")
        self.viz_percent = QLabel("0%")
        self.viz_percent.setStyleSheet("color: #38bdf8; font-weight: 800; font-family: Consolas;")
        viz_hdr.addWidget(viz_lbl)
        viz_hdr.addWidget(self.viz_mode_badge)
        viz_hdr.addStretch()
        viz_hdr.addWidget(self.viz_percent)
        vl.addLayout(viz_hdr)
        self.equalizer = EqualizerWidget()
        vl.addWidget(self.equalizer)
        main.addWidget(viz_frame)

        # --- Tabs ---
        tabs = QTabWidget()
        tabs.addTab(self._build_room_tab(), "🎙️ اتاق مکالمه")
        tabs.addTab(self._build_settings_tab(), "⚙️ تنظیمات")
        tabs.addTab(self._build_help_tab(), "📘 راهنما و ساند ویندوز")
        main.addWidget(tabs, 1)

    # ---------------------------------------------------------
    def _build_room_tab(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 8, 0, 0)
        grid = QGridLayout()
        grid.setSpacing(12)

        # Turkmen → Persian
        tk_frame = QFrame()
        style_panel(tk_frame)
        tl = QVBoxLayout(tk_frame)
        tl.setContentsMargins(14, 12, 14, 12)
        th = QHBoxLayout()
        th.addWidget(QLabel("۱ — شنیدن ترکمنی ⟵ فارسی"))
        th.addStretch()
        self.btn_tk = QPushButton("🎧 شروع شنیدن (F4)")
        style_btn(self.btn_tk, BTN_CYAN)
        self.btn_tk.clicked.connect(lambda: self.engine.toggle_live("tk_to_fa"))
        self.btn_clear_tk = QPushButton("پاک کردن")
        style_btn(self.btn_clear_tk, "ghost")
        self.btn_clear_tk.clicked.connect(lambda: self.tk_feed.clear())
        th.addWidget(self.btn_tk)
        th.addWidget(self.btn_clear_tk)
        tl.addLayout(th)
        self.tk_feed = QTextEdit()
        self.tk_feed.setReadOnly(True)
        self.tk_feed.setStyleSheet("QTextEdit { border-left: 4px solid #38bdf8; }")
        tl.addWidget(self.tk_feed)
        grid.addWidget(tk_frame, 0, 0)

        # Persian → Turkmen
        fa_frame = QFrame()
        style_panel(fa_frame)
        fl = QVBoxLayout(fa_frame)
        fl.setContentsMargins(14, 12, 14, 12)
        fh = QHBoxLayout()
        fh.addWidget(QLabel("۲ — صحبت فارسی ⟵ ترکمنی"))
        fh.addStretch()
        self.btn_fa = QPushButton("🎤 شروع صحبت فارسی (F5)")
        style_btn(self.btn_fa, BTN_PURPLE)
        self.btn_fa.clicked.connect(lambda: self.engine.toggle_live("fa_to_tk"))
        self.btn_clear_fa = QPushButton("پاک کردن")
        style_btn(self.btn_clear_fa, "ghost")
        self.btn_clear_fa.clicked.connect(lambda: self.fa_feed.clear())
        fh.addWidget(self.btn_fa)
        fh.addWidget(self.btn_clear_fa)
        fl.addLayout(fh)
        self.fa_feed = QTextEdit()
        self.fa_feed.setReadOnly(True)
        self.fa_feed.setStyleSheet("QTextEdit { border-left: 4px solid #a855f7; }")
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

        v.addLayout(grid, 1)
        return page

    def _send_quick(self):
        txt = self.quick_input.text().strip()
        if not txt:
            return
        self.quick_input.clear()
        self.engine.update_config(self._read_config())
        self.engine.send_quick_text(txt)

    # ---------------------------------------------------------
    def _build_settings_tab(self):
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(0, 8, 0, 8)
        v.setSpacing(12)

        info = QLabel("✅ موتور رایگان بدون کلید فعال است. نیازی به VPN، Groq یا Gemini نیست. برنامه فقط از دستگاه صوتی پیش‌فرض ویندوز استفاده می‌کند.")
        info.setWordWrap(True)
        info.setStyleSheet("""
            background: #10203d;
            border: 1px solid rgba(56, 189, 248, 0.4);
            border-radius: 10px;
            padding: 10px;
            color: #e0f2fe;
        """)
        v.addWidget(info)

        # Voice group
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

        # VAD group
        vad_group = QFrame()
        style_panel(vad_group)
        vadl = QVBoxLayout(vad_group)
        vadl.setContentsMargins(16, 14, 16, 14)
        vadl.setSpacing(10)
        vadl.addWidget(QLabel("🎧 تشخیص هوشمند پایان جمله"))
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

        # Buttons
        btn_row = QHBoxLayout()
        btn_save = QPushButton("💾 ذخیره تنظیمات")
        style_btn(btn_save, "green")
        btn_save.clicked.connect(self._save_config)
        btn_test = QPushButton("🩺 تست سرویس‌های رایگان")
        style_btn(btn_test, "purple")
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

    # ---------------------------------------------------------
    def _build_help_tab(self):
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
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

        title = QLabel("📘 راهنمای کامل تنظیمات صدای ویندوز + ویدیو چت")
        title.setStyleSheet("color: #38bdf8; font-size: 15px; font-weight: 800; padding: 6px 0;")
        v.addWidget(title)

        add_paragraph("۱) باز کردن پنجره Sound: کلیدهای Win + R را بزن، تایپ کن mmsys.cpl و Enter بزن.")
        add_paragraph(
            "۲) تب Playback (پخش / خروجی): هدست یا اسپیکر موردنظر را انتخاب و با راست‌کلیک "
            "«Set as Default Device» کن. برای شنیدن صدای ویدیو چت و ترجمه فارسی، هدست را پیش‌فرض پخش کن."
        )
        add_diagram("🖼️ نمای شماتیک تب Playback (پخش)", "playback")

        add_paragraph(
            "۳) تب Recording (ضبط / ورودی): راست‌کلیک روی فضای خالی → تیک «Show Disabled Devices» "
            "و «Show Disconnected Devices».\n"
            "• برای شنیدن صدای فارسی خودت: Microphone هدست را Default بگذار.\n"
            "• برای شنیدن صدای ترکمن از ویدیو چت: Microphone لپ‌تاپ یا Stereo Mix را Default بگذار."
        )
        add_diagram("🖼️ نمای شماتیک تب Recording (ضبط)", "recording")

        add_paragraph(
            "۴) سناریوی عملی با هندزفری + لپ‌تاپ در ویدیو چت:\n"
            "• برای صحبت خودت (F5): میکروفون هدست را ورودی کن.\n"
            "• برای شنیدن ترکمن (F4): میکروفون لپ‌تاپ یا Stereo Mix را ورودی کن تا صدای تماس را بگیرد.\n"
            "• خروجی پخش پیش‌فرض ویندوز هر جایی باشد که می‌خواهی صدای ترجمه و تماس از آن بیاید."
        )
        add_paragraph(
            "۵) حالت رایگان بدون کلید: نیازی به VPN، Groq یا Gemini نیست. تشخیص صدا با Google Speech، "
            "ترجمه با Google Translate / MyMemory و گوینده با Edge TTS انجام می‌شود."
        )
        add_paragraph(
            "۶) کلیدهای میانبر: F4 شنیدن ترکمنی، F5 صحبت فارسی، Ctrl+Q خروج.\n"
            "برای مکالمه‌ی دوطرفه‌ی هم‌زمان، هر دو دکمه F4 و F5 را روشن کن تا زبان به‌صورت خودکار تشخیص داده شود."
        )
        v.addStretch()

        scroll.setWidget(inner)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        return page

    # ---------------------------------------------------------
    def _connect_signals(self):
        self.engine.level_changed.connect(self._on_level)
        self.engine.live_state_changed.connect(self._on_live_state)
        self.engine.tk_sub.connect(self._on_tk_sub)
        self.engine.fa_tk_line.connect(self._on_fa_tk)
        self.engine.status_msg.connect(lambda m: self.status_label.setText(m))
        self.engine.error_msg.connect(self._on_error)

        QShortcut(QKeySequence("F4"), self, activated=lambda: self.engine.toggle_live("tk_to_fa"))
        QShortcut(QKeySequence("F5"), self, activated=lambda: self.engine.toggle_live("fa_to_tk"))
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.close)

    def _on_level(self, level):
        self.equalizer.set_level(level)
        self.viz_percent.setText(f"{level}%")

    def _on_live_state(self, state):
        tk = state.get("tk_to_fa", False)
        fa = state.get("fa_to_tk", False)
        mic = state.get("mic", "")
        self.equalizer.set_live(tk, fa)

        if tk:
            self.btn_tk.setText("⏹ توقف شنیدن ترکمنی (F4)")
            style_btn(self.btn_tk, BTN_DANGER)
        else:
            self.btn_tk.setText("🎧 شروع شنیدن (F4)")
            style_btn(self.btn_tk, BTN_CYAN)

        if fa:
            self.btn_fa.setText("⏹ توقف صحبت فارسی (F5)")
            style_btn(self.btn_fa, BTN_DANGER)
        else:
            self.btn_fa.setText("🎤 شروع صحبت فارسی (F5)")
            style_btn(self.btn_fa, BTN_PURPLE)

        if tk and fa:
            self.status_label.setText(f"زنده دوطرفه (F4+F5) • {mic or 'Default'}")
            self.viz_mode_badge.setText(f"تشخیص خودکار زبان • {mic or 'Default'}")
        elif tk:
            self.status_label.setText(f"زنده F4: {mic or 'میکروفون پیش‌فرض'}")
            self.viz_mode_badge.setText(f"ترکمنی → فارسی ({mic or 'Default'})")
        elif fa:
            self.status_label.setText(f"زنده F5: {mic or 'میکروفون پیش‌فرض'}")
            self.viz_mode_badge.setText(f"فارسی → ترکمنی ({mic or 'Default'})")
        else:
            self.status_label.setText("آماده • F4 ترکمنی / F5 فارسی")
            self.viz_mode_badge.setText("حالت آماده")
            self.viz_percent.setText("0%")

    def _on_tk_sub(self, payload):
        src = payload.get("source", "")
        tr = payload.get("translated", "")
        engine = payload.get("engine", "Free")
        html = (
            '<div style="background:#101c34; padding:10px; border-radius:10px; margin:4px 0;">'
            f'<div style="color:#94a3b8; font-size:11px;">{src}</div>'
            f'<div style="color:#f8fafc; font-size:14px; font-weight:600; margin-top:4px;">{tr}</div>'
            f'<div style="color:#94a3b8; font-size:10px; margin-top:4px;">{engine}</div>'
            '</div>'
        )
        self.tk_feed.append(html)
        sb = self.tk_feed.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_fa_tk(self, payload):
        src = payload.get("source", "")
        tr = payload.get("translated", "")
        engine = payload.get("engine", "Free")
        html = (
            '<div style="background:#101c34; padding:10px; border-radius:10px; margin:4px 0;">'
            f'<div style="color:#94a3b8; font-size:11px;">{src}</div>'
            f'<div style="color:#86efac; font-size:14px; font-weight:600; margin-top:4px;">{tr}</div>'
            f'<div style="color:#94a3b8; font-size:10px; margin-top:4px;">{engine}</div>'
            '</div>'
        )
        self.fa_feed.append(html)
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
        }

    def _save_config(self):
        self.engine.update_config(self._read_config())

    def _test_connection(self):
        self.engine.update_config(self._read_config())
        self.status_label.setText("⏳ در حال تست...")

        def _work():
            try:
                msg = self.engine.test_connection()
                self.test_result_ready.emit(msg)
            except Exception as e:
                self.test_result_ready.emit(f"❌ خطای تست: {e}")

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

    def closeEvent(self, event):
        try:
            self.engine.stop_live()
        except Exception:
            pass
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
