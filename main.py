import asyncio
import base64
import io
import json
import os
import queue
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk

import numpy as np
import sounddevice as sd

try:
    import edge_tts
except Exception:
    edge_tts = None

try:
    import pyttsx3
except Exception:
    pyttsx3 = None

try:
    import soundfile as sf
except Exception:
    sf = None


CONFIG_PATH = Path.home() / ".voicebridge_studio.json"
DEBUG_LOG_PATH = Path.home() / ".voicebridge_studio_debug.log"

DEFAULT_MODELS = [
    "gemini-4-hydrogen",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
]

GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
GEMINI_TTS_VOICES = ["Zephyr", "Sulafat", "Vindemiatrix", "Aoede", "Kore"]
EDGE_TTS_TURKMEN_FALLBACK_VOICE = "tr-TR-EmelNeural"


def log_debug(msg: str) -> None:
    try:
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n"
        with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def log_exception(context: str, exc: BaseException) -> None:
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log_debug(f"EXCEPTION in {context}: {exc!r}\n{tb}")


def load_config() -> dict:
    defaults = {
        "api_key": "",
        "model": "gemini-4-hydrogen",
        "tts_voice": "Zephyr",
        "proxy_url": "",
        "use_env_proxy": True,
        # پروفایل F4: شنیدن ترکمنی (پیش‌فرض: میکروفون لپ‌تاپ)
        "mic_tk_device": "",
        "spk_tk_device": "",
        # پروفایل F5: صحبت فارسی و پخش ترکمنی (پیش‌فرض: میکروفون هندزفری + خروجی طرف مقابل)
        "mic_fa_device": "",
        "spk_fa_device": "",
        "auto_speak_turkmen": True,
        "sample_rate": 16000,
        "silence_threshold": 0.012,
        "silence_hang": 0.45,
    }
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update(data)
        except Exception as e:
            log_exception("load_config", e)
    return defaults


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def list_audio_devices():
    inputs = ["Default (سیستم)"]
    outputs = ["Default (سیستم)"]
    try:
        devs = sd.query_devices()
        for idx, d in enumerate(devs):
            name = str(d.get("name", f"Device {idx}")).strip()
            hostapi = ""
            try:
                api_idx = d.get("hostapi", -1)
                if isinstance(api_idx, int) and api_idx >= 0:
                    hostapi = str(sd.query_hostapis(api_idx).get("name", "")).strip()
            except Exception:
                hostapi = ""
            suffix = f" [{hostapi}]" if hostapi else ""
            label = f"{idx}: {name}{suffix}"
            if d.get("max_input_channels", 0) > 0:
                inputs.append(label)
            if d.get("max_output_channels", 0) > 0:
                outputs.append(label)
    except Exception as e:
        log_exception("list_audio_devices", e)
    return inputs, outputs


def parse_device_index(label: str):
    if not label or label.startswith("Default") or ":" not in label:
        return None
    try:
        return int(label.split(":", 1)[0].strip())
    except Exception:
        return None


def build_opener(cfg: dict):
    proxy_url = (cfg.get("proxy_url") or "").strip()
    use_env = bool(cfg.get("use_env_proxy", True))

    if proxy_url:
        if proxy_url.lower().startswith("socks"):
            raise RuntimeError(
                "پروکسی SOCKS مستقیم پشتیبانی نمی‌شود؛ پورت HTTP (مثل http://127.0.0.1:10809) بگذار یا حالت TUN را روشن کن."
            )
        if "://" not in proxy_url:
            proxy_url = "http://" + proxy_url
        handlers = {"http": proxy_url, "https": proxy_url}
        return urllib.request.build_opener(urllib.request.ProxyHandler(handlers))

    if use_env:
        env_https = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
        env_http = os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy") or ""
        if env_https.lower().startswith("socks") or env_http.lower().startswith("socks"):
            raise RuntimeError("متغیر محیطی SOCKS فعال است؛ از حالت TUN یا HTTP Proxy استفاده کن.")
        return urllib.request.build_opener(urllib.request.ProxyHandler())

    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_json_request(method: str, url: str, cfg: dict, payload: dict | None = None, timeout: int = 30):
    opener = build_opener(cfg)
    data = None
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(url=url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace").strip()
        except Exception:
            pass
        detail = body
        try:
            parsed = json.loads(body)
            if isinstance(parsed, dict) and "error" in parsed:
                err = parsed["error"]
                detail = f"{err.get('status', '')}: {err.get('message', '')}".strip(": ")
        except Exception:
            pass
        log_debug(f"HTTPError {e.code}: {detail}")
        raise RuntimeError(f"HTTP Error {e.code}: {detail or e.reason}") from e
    except urllib.error.URLError as e:
        log_exception("http_json_request:URLError", e)
        raise RuntimeError(f"خطای شبکه/پروکسی: {e.reason}") from e


def fetch_gemini_models(cfg: dict) -> list[str]:
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("ابتدا کلید Gemini API را وارد کن.")
    q = urllib.parse.urlencode({"key": api_key})
    models = []
    for api_ver in ("v1beta", "v1"):
        url = f"https://generativelanguage.googleapis.com/{api_ver}/models?{q}"
        try:
            _, data = http_json_request("GET", url, cfg, timeout=20)
            for m in data.get("models", []):
                methods = m.get("supportedGenerationMethods") or []
                if "generateContent" in methods:
                    name = str(m.get("name", "")).replace("models/", "").strip()
                    if name and name not in models:
                        models.append(name)
        except Exception:
            continue
    if not models:
        raise RuntimeError("مدلی با قابلیت generateContent پیدا نشد؛ کلید یا VPN را بررسی کن.")
    return models


def gemini_generate(cfg: dict, prompt: str, wav_bytes: bytes | None = None) -> str:
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("کلید Gemini API تنظیم نشده است.")

    model = (cfg.get("model") or "gemini-4-hydrogen").strip()
    if model.startswith("models/"):
        model = model.split("/", 1)[1]

    parts = [{"text": prompt}]
    if wav_bytes:
        parts.append({
            "inline_data": {
                "mime_type": "audio/wav",
                "data": base64.b64encode(wav_bytes).decode("ascii"),
            }
        })

    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.15,
            "maxOutputTokens": 300,
        },
    }

    q = urllib.parse.urlencode({"key": api_key})
    last_err = None
    for api_ver in ("v1beta", "v1"):
        url = f"https://generativelanguage.googleapis.com/{api_ver}/models/{urllib.parse.quote(model)}:generateContent?{q}"
        try:
            _, data = http_json_request("POST", url, cfg, payload=payload, timeout=35)
            candidates = data.get("candidates") or []
            if not candidates:
                raise RuntimeError("پاسخ خالی از Gemini دریافت شد.")
            c_parts = (candidates[0].get("content") or {}).get("parts") or []
            texts = [p.get("text", "") for p in c_parts if isinstance(p, dict) and p.get("text")]
            out = "\n".join(texts).strip()
            if not out:
                raise RuntimeError("متن ترجمه در پاسخ یافت نشد.")
            return out
        except RuntimeError as e:
            last_err = e
            if "404" in str(e) and api_ver == "v1beta":
                continue
            raise
    raise last_err or RuntimeError("خطا در ارتباط با Gemini.")


def gemini_tts_pcm(cfg: dict, turkmen_text: str) -> tuple[np.ndarray, int]:
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("کلید Gemini API تنظیم نشده است.")

    voice_name = (cfg.get("tts_voice") or "Zephyr").strip()
    tts_prompt = (
        "Read the following Turkmen sentence naturally, clearly, and warmly with authentic "
        "Turkmen pronunciation (not English accent). Output speech only:\n"
        f"{turkmen_text}"
    )

    payload = {
        "contents": [{"role": "user", "parts": [{"text": tts_prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice_name}
                }
            },
        },
    }

    q = urllib.parse.urlencode({"key": api_key})
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_TTS_MODEL}:generateContent?{q}"
    )
    _, data = http_json_request("POST", url, cfg, payload=payload, timeout=30)
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError("پاسخ صوتی از Gemini TTS خالی بود.")
    parts = (candidates[0].get("content") or {}).get("parts") or []
    for p in parts:
        inline = p.get("inlineData") or p.get("inline_data")
        if inline and inline.get("data"):
            pcm_bytes = base64.b64decode(inline["data"])
            samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            return samples, 24000
    raise RuntimeError("داده صوتی در پاسخ Gemini TTS یافت نشد.")


def numpy_to_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    clipped = np.clip(audio, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


class AudioPlayer:
    def __init__(self):
        self._lock = threading.Lock()

    def play_samples(self, samples: np.ndarray, samplerate: int, spk_label: str = ""):
        dev_idx = parse_device_index(spk_label)
        with self._lock:
            try:
                sd.stop()
                sd.play(samples, samplerate=samplerate, device=dev_idx, blocking=True)
            except Exception as e:
                log_exception(f"AudioPlayer.play_samples(device={dev_idx})", e)
                try:
                    sd.stop()
                    sd.play(samples, samplerate=samplerate, blocking=True)
                except Exception as e2:
                    log_exception("AudioPlayer.play_samples(default_fallback)", e2)


class SoundBarWidget(tk.Canvas):
    def __init__(self, parent, bar_count=34, height=34, bg="#070d1c", **kwargs):
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, **kwargs)
        self.bar_count = bar_count
        self.levels = [0.06] * bar_count
        self.active_color = "#22d3ee"
        self.idle_color = "#1e293b"
        self.is_live = False
        self.bind("<Configure>", lambda _e: self.redraw())

    def set_state(self, is_live: bool, color: str = "#22d3ee"):
        self.is_live = is_live
        self.active_color = color
        if not is_live:
            self.levels = [0.06] * self.bar_count
        self.redraw()

    def push_level(self, pct: int):
        norm = max(0.06, min(1.0, pct / 100.0))
        center = self.bar_count // 2
        new_levels = []
        for i in range(self.bar_count):
            dist = abs(i - center) / max(1, center)
            jitter = float(np.random.uniform(0.75, 1.15)) if pct > 4 else 1.0
            val = norm * (1.0 - 0.55 * dist) * jitter
            new_levels.append(max(0.06, min(1.0, val)))
        self.levels = new_levels
        self.redraw()

    def redraw(self):
        self.delete("all")
        w = max(120, self.winfo_width())
        h = max(20, self.winfo_height())
        gap = 4
        bar_w = max(3, (w - gap * (self.bar_count + 1)) / self.bar_count)
        mid_y = h / 2.0

        for i, lv in enumerate(self.levels):
            x1 = gap + i * (bar_w + gap)
            x2 = x1 + bar_w
            half_h = max(2.0, (h - 6) * lv / 2.0)
            y1 = mid_y - half_h
            y2 = mid_y + half_h
            color = self.active_color if (self.is_live and lv > 0.08) else self.idle_color
            self.create_rectangle(x1, y1, x2, y2, fill=color, outline="")


class VoiceBridgeApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("VoiceBridge Studio Pro — مترجم هم‌زمان صوتی ترکمنی ↔ فارسی")
        self.root.geometry("1180x790")
        self.root.minsize(980, 680)
        self.root.configure(bg="#060a16")

        self.cfg = load_config()
        self.ui_queue = queue.Queue()
        self.player = AudioPlayer()

        self.live_mode = None  # None | "tk_to_fa" | "fa_to_tk"
        self.rec_stream = None
        self._utterance_frames = []
        self._is_speaking = False
        self._silence_started_at = None
        self._speech_started_at = None
        self._paused_for_tts = False

        self._pick_fonts()
        self._build_ui()
        self._load_cfg_to_ui()

        self.root.bind("<F4>", lambda _e: self.toggle_live_mode("tk_to_fa"))
        self.root.bind("<F5>", lambda _e: self.toggle_live_mode("fa_to_tk"))
        self.root.after(80, self._drain_queue)

    def _pick_fonts(self):
        available = set(tkfont.families())
        fa_family = "Vazirmatn" if "Vazirmatn" in available else (
            "Tahoma" if "Tahoma" in available else "Segoe UI"
        )
        self.f_title = ("Segoe UI", 21, "bold")
        self.f_dedicate = (fa_family, 11, "bold")
        self.f_sec = (fa_family, 11, "bold")
        self.f_body = (fa_family, 11)
        self.f_btn = (fa_family, 10, "bold")
        self.f_small = (fa_family, 9)

    def _build_ui(self):
        header = tk.Frame(self.root, bg="#0b1224", padx=20, pady=12, highlightbackground="#1e293b", highlightthickness=1)
        header.pack(fill="x", padx=14, pady=(12, 6))

        left_hdr = tk.Frame(header, bg="#0b1224")
        left_hdr.pack(side="left")
        tk.Label(left_hdr, text="VoiceBridge", fg="#38bdf8", bg="#0b1224", font=self.f_title).pack(side="left")
        tk.Label(left_hdr, text=" STUDIO PRO", fg="#a855f7", bg="#0b1224", font=("Segoe UI", 13, "bold")).pack(
            side="left", pady=(6, 0)
        )

        self.status_badge = tk.Label(
            header,
            text="● آماده به کار  |  F4: میکروفون لپ‌تاپ (ترکمنی)   •   F5: میکروفون هندزفری (فارسی)",
            fg="#e2e8f0",
            bg="#172036",
            padx=14,
            pady=6,
            font=self.f_small,
        )
        self.status_badge.pack(side="right")

        banner = tk.Frame(self.root, bg="#131b31", padx=14, pady=6, highlightbackground="#293548", highlightthickness=1)
        banner.pack(fill="x", padx=14, pady=(0, 8))
        tk.Label(
            banner,
            text="✨ سلام فرشته جان، این اپلیکیشن با عشق تقدیم به تو؛ امیدوارم همیشه بدرخشی و موفق باشی ✨",
            fg="#fde047",
            bg="#131b31",
            font=self.f_dedicate,
        ).pack(anchor="center")

        viz_card = tk.Frame(self.root, bg="#0b1224", padx=14, pady=8, highlightbackground="#1e293b", highlightthickness=1)
        viz_card.pack(fill="x", padx=14, pady=(0, 8))

        viz_top = tk.Frame(viz_card, bg="#0b1224")
        viz_top.pack(fill="x", pady=(0, 4))
        self.viz_title = tk.Label(
            viz_top,
            text="نوار صدا (Sound Bar): خاموش",
            fg="#94a3b8",
            bg="#0b1224",
            font=self.f_small,
        )
        self.viz_title.pack(side="right")
        self.level_lbl = tk.Label(viz_top, text="0%", fg="#64748b", bg="#0b1224", font=("Consolas", 9, "bold"))
        self.level_lbl.pack(side="left")

        self.sound_bar = SoundBarWidget(viz_card, bar_count=34, height=34, bg="#070d1c")
        self.sound_bar.pack(fill="x")

        style = ttk.Style()
        style.theme_use("default")
        style.configure("TNotebook", background="#060a16", borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background="#11192e",
            foreground="#cbd5e1",
            padding=[18, 9],
            font=self.f_btn,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#1d4ed8")],
            foreground=[("selected", "#ffffff")],
        )

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=14, pady=(0, 12))

        self.tab_room = tk.Frame(self.nb, bg="#060a16", padx=4, pady=8)
        self.tab_settings = tk.Frame(self.nb, bg="#060a16", padx=14, pady=12)
        self.tab_help = tk.Frame(self.nb, bg="#060a16", padx=14, pady=12)

        self.nb.add(self.tab_room, text="🎙️ اتاق مکالمه هم‌زمان")
        self.nb.add(self.tab_settings, text="⚙️ تنظیمات صدا و Gemini")
        self.nb.add(self.tab_help, text="📘 راهنمای سریع")

        self._build_room_tab()
        self._build_settings_tab()
        self._build_help_tab()

    def _build_room_tab(self):
        card_tk = tk.Frame(self.tab_room, bg="#0b1224", padx=14, pady=10, highlightbackground="#1e3a5f", highlightthickness=1)
        card_tk.pack(fill="both", expand=True, pady=(0, 10))

        bar1 = tk.Frame(card_tk, bg="#0b1224")
        bar1.pack(fill="x", pady=(0, 8))

        tk.Label(
            bar1,
            text="۱. شنیدن ترکمنی (میکروفون لپ‌تاپ) ⟵ زیرنویس فوری فارسی",
            fg="#38bdf8",
            bg="#0b1224",
            font=self.f_sec,
        ).pack(side="right")

        self.btn_live_tk = tk.Button(
            bar1,
            text="🎧 شروع شنیدن ترکمنی (F4)",
            bg="#0284c7",
            fg="white",
            activebackground="#0369a1",
            activeforeground="white",
            font=self.f_btn,
            relief="flat",
            cursor="hand2",
            padx=16,
            pady=6,
            command=lambda: self.toggle_live_mode("tk_to_fa"),
        )
        self.btn_live_tk.pack(side="left")

        tk.Button(
            bar1,
            text="پاک کردن",
            bg="#1e293b",
            fg="#cbd5e1",
            font=self.f_small,
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=6,
            command=lambda: self.txt_transcript.delete("1.0", "end"),
        ).pack(side="left", padx=(8, 0))

        self.txt_transcript = tk.Text(
            card_tk,
            height=7,
            bg="#060b18",
            fg="#f1f5f9",
            insertbackground="white",
            font=self.f_body,
            relief="flat",
            padx=10,
            pady=8,
            wrap="word",
        )
        self.txt_transcript.pack(fill="both", expand=True)
        self.txt_transcript.insert("1.0", "زیرنویس فارسی صحبت‌های طرف مقابل اینجا ظاهر می‌شود...\n")

        card_fa = tk.Frame(self.tab_room, bg="#0b1224", padx=14, pady=10, highlightbackground="#4c1d95", highlightthickness=1)
        card_fa.pack(fill="both", expand=True)

        bar2 = tk.Frame(card_fa, bg="#0b1224")
        bar2.pack(fill="x", pady=(0, 8))

        tk.Label(
            bar2,
            text="۲. صحبت فارسی شما (میکروفون هندزفری) ⟵ ترجمه و پخش ترکمنی برای طرف مقابل",
            fg="#c084fc",
            bg="#0b1224",
            font=self.f_sec,
        ).pack(side="right")

        self.btn_live_fa = tk.Button(
            bar2,
            text="🎤 شروع صحبت فارسی ← پخش ترکمنی (F5)",
            bg="#7c3aed",
            fg="white",
            activebackground="#6d28d9",
            activeforeground="white",
            font=self.f_btn,
            relief="flat",
            cursor="hand2",
            padx=16,
            pady=6,
            command=lambda: self.toggle_live_mode("fa_to_tk"),
        )
        self.btn_live_fa.pack(side="left")

        tk.Button(
            bar2,
            text="پاک کردن",
            bg="#1e293b",
            fg="#cbd5e1",
            font=self.f_small,
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=6,
            command=lambda: self.txt_fa_tk_log.delete("1.0", "end"),
        ).pack(side="left", padx=(8, 0))

        self.txt_fa_tk_log = tk.Text(
            card_fa,
            height=6,
            bg="#060b18",
            fg="#4ade80",
            insertbackground="white",
            font=self.f_body,
            relief="flat",
            padx=10,
            pady=8,
            wrap="word",
        )
        self.txt_fa_tk_log.pack(fill="both", expand=True, pady=(0, 8))
        self.txt_fa_tk_log.insert("1.0", "کافیست F5 را بزنید و با هندزفری فارسی صحبت کنید؛ ترجمه ترکمنی روی خروجی انتخاب‌شده پخش می‌شود...\n")

        quick_bar = tk.Frame(card_fa, bg="#0b1224")
        quick_bar.pack(fill="x")

        self.ent_quick_fa = tk.Entry(
            quick_bar,
            bg="#060b18",
            fg="#f8fafc",
            insertbackground="white",
            font=self.f_body,
            relief="flat",
        )
        self.ent_quick_fa.pack(side="right", fill="x", expand=True, ipady=6, padx=(8, 0))
        self.ent_quick_fa.insert(0, "سلام، حال شما چطور است؟")
        self.ent_quick_fa.bind("<Return>", lambda _e: self.send_quick_text_fa())

        tk.Button(
            quick_bar,
            text="ارسال متنی و پخش 🔊",
            bg="#16a34a",
            fg="white",
            font=self.f_small,
            relief="flat",
            cursor="hand2",
            padx=12,
            pady=6,
            command=self.send_quick_text_fa,
        ).pack(side="left")

    def _build_settings_tab(self):
        inputs, outputs = list_audio_devices()
        card = tk.Frame(self.tab_settings, bg="#0b1224", padx=18, pady=14, highlightbackground="#1e293b", highlightthickness=1)
        card.pack(fill="both", expand=True)

        grid = tk.Frame(card, bg="#0b1224")
        grid.pack(fill="x")

        def add_label(r, text):
            tk.Label(grid, text=text, fg="#e2e8f0", bg="#0b1224", font=self.f_btn).grid(
                row=r, column=1, sticky="e", padx=(14, 0), pady=5
            )

        add_label(0, "کلید Gemini API:")
        self.ent_api_key = tk.Entry(grid, width=56, show="*", bg="#060b18", fg="white", insertbackground="white", relief="flat")
        self.ent_api_key.grid(row=0, column=0, sticky="w", pady=5, ipady=4)

        add_label(1, "مدل ترجمه:")
        m_row = tk.Frame(grid, bg="#0b1224")
        m_row.grid(row=1, column=0, sticky="w", pady=5)
        self.cmb_model = ttk.Combobox(m_row, values=DEFAULT_MODELS, width=34)
        self.cmb_model.pack(side="left")
        tk.Button(
            m_row,
            text="دریافت لیست مدل‌ها",
            bg="#2563eb",
            fg="white",
            font=self.f_small,
            relief="flat",
            padx=10,
            pady=3,
            command=self.refresh_models_async,
        ).pack(side="left", padx=(8, 0))

        add_label(2, "گوینده صوتی ترکمنی:")
        self.cmb_voice = ttk.Combobox(grid, values=GEMINI_TTS_VOICES, width=34)
        self.cmb_voice.grid(row=2, column=0, sticky="w", pady=5)

        add_label(3, "پروکسی HTTP (اختیاری):")
        self.ent_proxy = tk.Entry(grid, width=56, bg="#060b18", fg="white", insertbackground="white", relief="flat")
        self.ent_proxy.grid(row=3, column=0, sticky="w", pady=5, ipady=4)

        self.var_env_proxy = tk.BooleanVar(value=True)
        tk.Checkbutton(
            grid,
            text="استفاده از پروکسی سیستم / متغیرهای محیطی (HTTPS_PROXY)",
            variable=self.var_env_proxy,
            bg="#0b1224",
            fg="#cbd5e1",
            selectcolor="#060b18",
            activebackground="#0b1224",
        ).grid(row=4, column=0, sticky="w", pady=2)

        add_label(5, "F4 — میکروفون ترکمنی (لپ‌تاپ):")
        self.cmb_mic_tk = ttk.Combobox(grid, values=inputs, width=54)
        self.cmb_mic_tk.grid(row=5, column=0, sticky="w", pady=5)

        add_label(6, "F4 — خروجی مانیتورینگ (اختیاری):")
        self.cmb_spk_tk = ttk.Combobox(grid, values=outputs, width=54)
        self.cmb_spk_tk.grid(row=6, column=0, sticky="w", pady=5)

        add_label(7, "F5 — میکروفون فارسی (هندزفری):")
        self.cmb_mic_fa = ttk.Combobox(grid, values=inputs, width=54)
        self.cmb_mic_fa.grid(row=7, column=0, sticky="w", pady=5)

        add_label(8, "F5 — خروجی پخش ترکمنی (به طرف مقابل):")
        self.cmb_spk_fa = ttk.Combobox(grid, values=outputs, width=54)
        self.cmb_spk_fa.grid(row=8, column=0, sticky="w", pady=5)

        add_label(9, "مکث تشخیص پایان جمله (ثانیه):")
        self.cmb_hang = ttk.Combobox(grid, values=["0.35", "0.45", "0.60", "0.80"], width=15)
        self.cmb_hang.grid(row=9, column=0, sticky="w", pady=5)

        btns = tk.Frame(card, bg="#0b1224")
        btns.pack(fill="x", pady=(14, 0))

        tk.Button(
            btns,
            text="💾 ذخیره تنظیمات",
            bg="#16a34a",
            fg="white",
            font=self.f_btn,
            relief="flat",
            padx=18,
            pady=8,
            command=self.save_settings_ui,
        ).pack(side="right")

        tk.Button(
            btns,
            text="🔄 تازه‌سازی دستگاه‌های صدا",
            bg="#334155",
            fg="white",
            font=self.f_small,
            relief="flat",
            padx=12,
            pady=8,
            command=self.refresh_audio_devices,
        ).pack(side="right", padx=(0, 8))

        tk.Button(
            btns,
            text="🩺 تست اتصال سریع",
            bg="#7c3aed",
            fg="white",
            font=self.f_small,
            relief="flat",
            padx=12,
            pady=8,
            command=self.run_connection_test,
        ).pack(side="left")

    def _build_help_tab(self):
        card = tk.Frame(self.tab_help, bg="#0b1224", padx=18, pady=16, highlightbackground="#1e293b", highlightthickness=1)
        card.pack(fill="both", expand=True)
        msg = (
            "• در تب تنظیمات، F4 را روی میکروفون لپ‌تاپ و F5 را روی میکروفون هندزفری بگذار.\n"
            "• برای خروجی F5، همان خروجی‌ای را انتخاب کن که صدای ترجمه باید به طرف مقابل برود.\n"
            "• حین پخش صدای ترجمه، میکروفون موقتاً بسته می‌شود و بلافاصله بعد از پخش دوباره باز می‌گردد.\n"
            "• اگر دستگاهی هم‌زمان در حالت انحصاری ویندوز قفل باشد، برنامه روی Default سقوط می‌کند تا قطع نشود."
        )
        tk.Label(card, text=msg, justify="right", fg="#e2e8f0", bg="#0b1224", font=self.f_body).pack(anchor="e")

    def _load_cfg_to_ui(self):
        self.ent_api_key.delete(0, "end")
        self.ent_api_key.insert(0, self.cfg.get("api_key", ""))

        model = self.cfg.get("model", "gemini-4-hydrogen")
        vals = list(self.cmb_model["values"])
        if model and model not in vals:
            vals.insert(0, model)
            self.cmb_model["values"] = vals
        self.cmb_model.set(model)

        self.cmb_voice.set(self.cfg.get("tts_voice", "Zephyr"))
        self.ent_proxy.delete(0, "end")
        self.ent_proxy.insert(0, self.cfg.get("proxy_url", ""))
        self.var_env_proxy.set(bool(self.cfg.get("use_env_proxy", True)))
        self.cmb_hang.set(str(self.cfg.get("silence_hang", 0.45)))

        def _set_combo(cmb, key):
            val = self.cfg.get(key, "")
            if val:
                cmb.set(val)
            elif cmb["values"]:
                cmb.set(cmb["values"][0])

        _set_combo(self.cmb_mic_tk, "mic_tk_device")
        _set_combo(self.cmb_spk_tk, "spk_tk_device")
        _set_combo(self.cmb_mic_fa, "mic_fa_device")
        _set_combo(self.cmb_spk_fa, "spk_fa_device")

    def refresh_audio_devices(self):
        inputs, outputs = list_audio_devices()
        for cmb in (self.cmb_mic_tk, self.cmb_mic_fa):
            cmb["values"] = inputs
        for cmb in (self.cmb_spk_tk, self.cmb_spk_fa):
            cmb["values"] = outputs

    def save_settings_ui(self):
        self.cfg["api_key"] = self.ent_api_key.get().strip()
        self.cfg["model"] = self.cmb_model.get().strip() or "gemini-4-hydrogen"
        self.cfg["tts_voice"] = self.cmb_voice.get().strip() or "Zephyr"
        self.cfg["proxy_url"] = self.ent_proxy.get().strip()
        self.cfg["use_env_proxy"] = bool(self.var_env_proxy.get())
        self.cfg["mic_tk_device"] = self.cmb_mic_tk.get().strip()
        self.cfg["spk_tk_device"] = self.cmb_spk_tk.get().strip()
        self.cfg["mic_fa_device"] = self.cmb_mic_fa.get().strip()
        self.cfg["spk_fa_device"] = self.cmb_spk_fa.get().strip()
        try:
            self.cfg["silence_hang"] = max(0.25, min(2.0, float(self.cmb_hang.get())))
        except Exception:
            self.cfg["silence_hang"] = 0.45
        save_config(self.cfg)
        self._set_status("✓ تنظیمات ذخیره شد")

    def _set_status(self, text: str):
        self.status_badge.config(text=text)

    def refresh_models_async(self):
        self.save_settings_ui()
        self._set_status("در حال دریافت لیست مدل‌ها...")

        def _worker():
            try:
                models = fetch_gemini_models(self.cfg)
                self.ui_queue.put(("models_ok", models))
            except Exception as e:
                self.ui_queue.put(("status", f"خطا: {e}"))

        threading.Thread(target=_worker, daemon=True).start()

    def run_connection_test(self):
        self.save_settings_ui()
        self._set_status("در حال تست اتصال...")

        def _worker():
            try:
                models = fetch_gemini_models(self.cfg)
                self.ui_queue.put(("popup", f"✅ اتصال برقرار است! {len(models)} مدل فعال یافت شد."))
                self.ui_queue.put(("status", "✅ اتصال موفق"))
            except Exception as e:
                self.ui_queue.put(("popup", f"❌ اتصال ناموفق:\n{e}\n\nلاگ: {DEBUG_LOG_PATH}"))
                self.ui_queue.put(("status", "❌ خطای اتصال"))

        threading.Thread(target=_worker, daemon=True).start()

    def _open_input_stream(self, mode: str):
        sr = int(self.cfg.get("sample_rate", 16000))
        mic_label = self.cfg.get("mic_tk_device", "") if mode == "tk_to_fa" else self.cfg.get("mic_fa_device", "")
        dev_idx = parse_device_index(mic_label)
        rms_thresh = float(self.cfg.get("silence_threshold", 0.012))
        hang_sec = float(self.cfg.get("silence_hang", 0.45))

        def _cb(indata, frames, time_info, status):
            if self.live_mode != mode or self._paused_for_tts:
                return
            rms = float(np.sqrt(np.mean(np.square(indata))))
            pct = min(100, int(rms * 420))
            self.ui_queue.put(("level", pct))

            now = time.time()
            if rms >= rms_thresh:
                if not self._is_speaking:
                    self._is_speaking = True
                    self._speech_started_at = now
                self._silence_started_at = None
                self._utterance_frames.append(indata.copy())
            elif self._is_speaking:
                self._utterance_frames.append(indata.copy())
                if self._silence_started_at is None:
                    self._silence_started_at = now
                elif now - self._silence_started_at >= hang_sec:
                    speech_len = now - (self._speech_started_at or now)
                    chunk = self._utterance_frames
                    self._utterance_frames = []
                    self._is_speaking = False
                    self._silence_started_at = None
                    if speech_len >= 0.30 and chunk:
                        self.ui_queue.put(("segment", (mode, chunk)))

        try:
            stream = sd.InputStream(
                samplerate=sr,
                channels=1,
                dtype="float32",
                device=dev_idx,
                blocksize=800,
                callback=_cb,
            )
            stream.start()
            return stream, mic_label
        except Exception as e:
            log_exception(f"_open_input_stream(mode={mode}, dev={dev_idx})", e)
            stream = sd.InputStream(
                samplerate=sr,
                channels=1,
                dtype="float32",
                device=None,
                blocksize=800,
                callback=_cb,
            )
            stream.start()
            return stream, "Default (fallback)"

    def _close_input_stream(self):
        try:
            if self.rec_stream:
                self.rec_stream.stop()
                self.rec_stream.close()
        except Exception:
            pass
        self.rec_stream = None

    def toggle_live_mode(self, mode: str):
        if self.live_mode == mode:
            self.stop_live_mode()
        else:
            if self.live_mode is not None:
                self.stop_live_mode()
            self.start_live_mode(mode)

    def start_live_mode(self, mode: str):
        self.save_settings_ui()
        self.live_mode = mode
        self._utterance_frames = []
        self._is_speaking = False
        self._silence_started_at = None
        self._speech_started_at = None
        self._paused_for_tts = False

        try:
            self.rec_stream, active_mic = self._open_input_stream(mode)
        except Exception as e:
            log_exception("start_live_mode", e)
            self.stop_live_mode()
            messagebox.showerror("خطای میکروفون", f"میکروفون باز نشد:\n{e}")
            return

        if mode == "tk_to_fa":
            self.btn_live_tk.config(text="⏹ توقف شنیدن ترکمنی (F4)", bg="#dc2626")
            self.sound_bar.set_state(True, "#38bdf8")
            self.viz_title.config(text=f"نوار صدا: ترکمنی روی [{active_mic}]", fg="#38bdf8")
            self._set_status(f"🔴 زنده F4: {active_mic}")
        else:
            self.btn_live_fa.config(text="⏹ توقف صحبت فارسی (F5)", bg="#dc2626")
            self.sound_bar.set_state(True, "#c084fc")
            self.viz_title.config(text=f"نوار صدا: فارسی روی [{active_mic}]", fg="#c084fc")
            self._set_status(f"🔴 زنده F5: {active_mic}")

    def stop_live_mode(self):
        self.live_mode = None
        self._utterance_frames = []
        self._is_speaking = False
        self._paused_for_tts = False
        self._close_input_stream()

        self.btn_live_tk.config(text="🎧 شروع شنیدن ترکمنی (F4)", bg="#0284c7")
        self.btn_live_fa.config(text="🎤 شروع صحبت فارسی ← پخش ترکمنی (F5)", bg="#7c3aed")
        self.sound_bar.set_state(False)
        self.viz_title.config(text="نوار صدا (Sound Bar): خاموش", fg="#94a3b8")
        self.level_lbl.config(text="0%")
        self._set_status("● آماده به کار  |  F4: میکروفون لپ‌تاپ   •   F5: میکروفون هندزفری")

    def _process_audio_segment(self, mode: str, frames: list):
        audio = np.concatenate(frames, axis=0).reshape(-1)
        sr = int(self.cfg.get("sample_rate", 16000))
        wav_bytes = numpy_to_wav_bytes(audio, sr)

        def _worker():
            try:
                if mode == "tk_to_fa":
                    prompt = (
                        "Listen to this Turkmen speech and translate it directly into natural, fluent Persian. "
                        "Output ONLY the Persian translation without any extra words."
                    )
                    fa_text = gemini_generate(self.cfg, prompt, wav_bytes=wav_bytes)
                    self.ui_queue.put(("tk_sub", f"• {fa_text}"))
                else:
                    prompt = (
                        "Listen to this Persian speech and translate it directly into natural, everyday Turkmen "
                        "(using standard Latin Turkmen orthography: ä, ö, ü, ý, ž, ş, ç, ň). "
                        "Output ONLY the Turkmen translation without any explanation."
                    )
                    tk_text = gemini_generate(self.cfg, prompt, wav_bytes=wav_bytes)
                    self.ui_queue.put(("fa_tk_line", f"🔊 {tk_text}"))
                    self._speak_turkmen_blocking(tk_text, mode="fa_to_tk")
            except Exception as e:
                log_exception("_process_audio_segment", e)
                if mode == "tk_to_fa":
                    self.ui_queue.put(("tk_sub", f"[خطا]: {e}"))
                else:
                    self.ui_queue.put(("fa_tk_line", f"[خطا]: {e}"))

        threading.Thread(target=_worker, daemon=True).start()

    def send_quick_text_fa(self):
        text = self.ent_quick_fa.get().strip()
        if not text:
            return
        self.save_settings_ui()
        self.ent_quick_fa.delete(0, "end")

        def _worker():
            try:
                prompt = (
                    "Translate this Persian sentence into natural everyday Turkmen "
                    "(Latin Turkmen script: ä, ö, ü, ý, ž, ş, ç, ň). Output ONLY the Turkmen text:\n"
                    f"{text}"
                )
                tk_text = gemini_generate(self.cfg, prompt)
                self.ui_queue.put(("fa_tk_line", f"شما: {text}\n🔊 ترکمنی: {tk_text}"))
                self._speak_turkmen_blocking(tk_text, mode="fa_to_tk")
            except Exception as e:
                self.ui_queue.put(("fa_tk_line", f"[خطا]: {e}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _speak_turkmen_blocking(self, turkmen_text: str, mode: str = "fa_to_tk"):
        spk_label = (
            self.cfg.get("spk_fa_device", "")
            if mode == "fa_to_tk"
            else self.cfg.get("spk_tk_device", "")
        )
        prev_mode = self.live_mode
        self._paused_for_tts = True
        self._close_input_stream()
        try:
            try:
                samples, sr = gemini_tts_pcm(self.cfg, turkmen_text)
                self.player.play_samples(samples, sr, spk_label)
                return
            except Exception as e:
                log_exception("gemini_tts_pcm_fallback", e)

            if edge_tts is not None and sf is not None:
                try:
                    tmp_mp3 = os.path.join(tempfile.gettempdir(), "vb_tk_out.mp3")

                    async def _synth():
                        comm = edge_tts.Communicate(turkmen_text, EDGE_TTS_TURKMEN_FALLBACK_VOICE, rate="-5%")
                        await comm.save(tmp_mp3)

                    asyncio.run(_synth())
                    data, sr = sf.read(tmp_mp3, dtype="float32")
                    self.player.play_samples(data, sr, spk_label)
                    return
                except Exception as e:
                    log_exception("edge_tts_fallback", e)

            if pyttsx3 is not None:
                engine = pyttsx3.init()
                engine.setProperty("rate", 160)
                engine.say(turkmen_text)
                engine.runAndWait()
                engine.stop()
        finally:
            time.sleep(0.2)
            self._paused_for_tts = False
            if prev_mode is not None and self.live_mode == prev_mode:
                self.ui_queue.put(("reopen_stream", prev_mode))

    def _drain_queue(self):
        while True:
            try:
                kind, payload = self.ui_queue.get_nowait()
            except queue.Empty:
                break

            if kind == "level":
                self.level_lbl.config(text=f"{payload}%")
                self.sound_bar.push_level(payload)
            elif kind == "tk_sub":
                self.txt_transcript.insert("end", payload + "\n")
                self.txt_transcript.see("end")
            elif kind == "fa_tk_line":
                self.txt_fa_tk_log.insert("end", payload + "\n")
                self.txt_fa_tk_log.see("end")
            elif kind == "segment":
                mode, frames = payload
                self._process_audio_segment(mode, frames)
            elif kind == "reopen_stream":
                mode = payload
                if self.live_mode == mode and self.rec_stream is None:
                    try:
                        self.rec_stream, _ = self._open_input_stream(mode)
                    except Exception as e:
                        log_exception("reopen_stream", e)
            elif kind == "models_ok":
                self.cmb_model["values"] = payload
                if payload and self.cmb_model.get() not in payload:
                    self.cmb_model.set(payload[0])
                self.cfg["model"] = self.cmb_model.get()
                save_config(self.cfg)
                self._set_status(f"✓ {len(payload)} مدل دریافت شد")
            elif kind == "status":
                self._set_status(payload)
            elif kind == "popup":
                messagebox.showinfo("نتیجه", payload)

        self.root.after(80, self._drain_queue)


def main():
    root = tk.Tk()
    VoiceBridgeApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()