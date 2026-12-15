import json
import os
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

import numpy as np
import sounddevice as sd

try:
    import pyttsx3
except Exception:
    pyttsx3 = None


CONFIG_PATH = Path.home() / ".voicebridge_studio.json"
DEBUG_LOG_PATH = Path.home() / ".voicebridge_studio_debug.log"
DEFAULT_MODELS = [
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
]


def log_debug(msg: str) -> None:
    """هر پیام رو با زمان دقیق تو یه فایل لاگ کنار کانفیگ ذخیره می‌کنه.
    برای دیباگ، همیشه این فایل رو بعد از هر تست چک کن:
    %USERPROFILE%\\.voicebridge_studio_debug.log
    """
    try:
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n"
        with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def log_exception(context: str, exc: Exception) -> None:
    import traceback
    tb = traceback.format_exc()
    log_debug(f"EXCEPTION in {context}: {exc!r}\n{tb}")


def load_config() -> dict:
    defaults = {
        "api_key": "",
        "model": "gemini-4-hydrogen",
        "proxy_url": "",
        "use_env_proxy": True,
        "mic_device": "",
        "spk_device": "",
        "auto_speak_turkmen": True,
        "sample_rate": 16000,
        "record_seconds": 6,
    }
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update(data)
        except Exception:
            pass
    return defaults


def save_config(cfg: dict) -> None:
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def list_audio_devices():
    inputs = []
    outputs = []
    try:
        devs = sd.query_devices()
        for idx, d in enumerate(devs):
            name = str(d.get("name", f"Device {idx}")).strip()
            label = f"{idx}: {name}"
            if d.get("max_input_channels", 0) > 0:
                inputs.append(label)
            if d.get("max_output_channels", 0) > 0:
                outputs.append(label)
    except Exception:
        pass
    return inputs, outputs


def parse_device_index(label: str):
    if not label or ":" not in label:
        return None
    try:
        return int(label.split(":", 1)[0].strip())
    except Exception:
        return None


def build_opener(cfg: dict):
    proxy_url = (cfg.get("proxy_url") or "").strip()
    use_env = bool(cfg.get("use_env_proxy", True))

    if proxy_url:
        lower = proxy_url.lower()
        if lower.startswith("socks"):
            raise RuntimeError(
                "پروکسی SOCKS در این بیلد بدون کتابخانهٔ اضافه پشتیبانی نمی‌شود؛ "
                "پورت HTTP (مثل http://127.0.0.1:10809) بگذار یا حالت TUN را روشن کن."
            )
        if "://" not in proxy_url:
            proxy_url = "http://" + proxy_url
        handlers = {
            "http": proxy_url,
            "https": proxy_url,
        }
        log_debug(f"build_opener: استفاده از پروکسی دستی (از تنظیمات برنامه) = {proxy_url}")
        return urllib.request.build_opener(urllib.request.ProxyHandler(handlers))

    if use_env:
        env_https = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
        env_http = os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy") or ""
        if env_https.lower().startswith("socks") or env_http.lower().startswith("socks"):
            raise RuntimeError(
                "متغیر محیطی SOCKS تشخیص داده شد؛ برای اتصال مستقیم از حالت TUN یا HTTP Proxy استفاده کن."
            )
        log_debug(
            "build_opener: حالت env_proxy فعال است. "
            f"HTTPS_PROXY={env_https!r} HTTP_PROXY={env_http!r} "
            "(اگر این دو مقدار خالی نیستند ولی چیزی روی آن پورت گوش نمی‌دهد، "
            "دقیقاً همین باعث خطای 'actively refused' می‌شود)"
        )
        return urllib.request.build_opener(urllib.request.ProxyHandler())

    log_debug("build_opener: اتصال مستقیم، بدون هیچ پروکسی (proxy_url خالی و use_env_proxy خاموش است)")
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_json_request(method: str, url: str, cfg: dict, payload: dict | None = None, timeout: int = 45):
    log_debug(f"http_json_request: {method} {url}")
    try:
        opener = build_opener(cfg)
    except Exception as e:
        log_exception("build_opener", e)
        raise

    data = None
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(url=url, data=data, headers=headers, method=method)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            log_debug(f"http_json_request: پاسخ موفق، status={resp.status}")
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
                msg = err.get("message", "")
                status = err.get("status", "")
                detail = f"{status}: {msg}".strip(": ")
        except Exception:
            pass
        log_debug(f"http_json_request: HTTPError {e.code} detail={detail!r} url={url}")
        raise RuntimeError(f"HTTP Error {e.code}: {detail or e.reason}") from e
    except urllib.error.URLError as e:
        log_exception("http_json_request (URLError)", e)
        raise RuntimeError(
            f"خطای شبکه/پروکسی: {e.reason} — جزئیات کامل در فایل لاگ ذخیره شد:\n{DEBUG_LOG_PATH}"
        ) from e
    except Exception as e:
        log_exception("http_json_request (نامشخص)", e)
        raise RuntimeError(f"خطای غیرمنتظره: {e!r} — جزئیات در فایل لاگ: {DEBUG_LOG_PATH}") from e


def fetch_gemini_models(cfg: dict) -> list[str]:
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("ابتدا کلید Gemini API را وارد کن.")
    q = urllib.parse.urlencode({"key": api_key})
    models = []
    for api_ver in ("v1beta", "v1"):
        url = f"https://generativelanguage.googleapis.com/{api_ver}/models?{q}"
        try:
            _, data = http_json_request("GET", url, cfg, timeout=25)
            for m in data.get("models", []):
                methods = m.get("supportedGenerationMethods") or []
                if "generateContent" in methods:
                    name = str(m.get("name", "")).replace("models/", "").strip()
                    if name and name not in models:
                        models.append(name)
        except Exception:
            continue
    if not models:
        raise RuntimeError("مدلی با قابلیت generateContent پیدا نشد؛ کلید یا اتصال را چک کن.")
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
        import base64
        parts.append({
            "inline_data": {
                "mime_type": "audio/wav",
                "data": base64.b64encode(wav_bytes).decode("ascii"),
            }
        })

    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.2},
    }

    q = urllib.parse.urlencode({"key": api_key})
    last_err = None
    for api_ver in ("v1beta", "v1"):
        url = f"https://generativelanguage.googleapis.com/{api_ver}/models/{urllib.parse.quote(model)}:generateContent?{q}"
        try:
            _, data = http_json_request("POST", url, cfg, payload=payload, timeout=60)
            candidates = data.get("candidates") or []
            if not candidates:
                raise RuntimeError("پاسخ خالی از Gemini دریافت شد.")
            c_parts = (candidates[0].get("content") or {}).get("parts") or []
            texts = [p.get("text", "") for p in c_parts if isinstance(p, dict) and p.get("text")]
            out = "\n".join(texts).strip()
            if not out:
                raise RuntimeError("متن ترجمه در پاسخ Gemini یافت نشد.")
            return out
        except RuntimeError as e:
            last_err = e
            if "404" in str(e) and api_ver == "v1beta":
                continue
            raise
    raise last_err or RuntimeError("خطای نامشخص در ارتباط با Gemini.")


def numpy_to_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    import io
    import wave

    clipped = np.clip(audio, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def speak_text_async(text: str, on_error=None):
    def _worker():
        if pyttsx3 is None:
            return
        try:
            engine = pyttsx3.init()
            engine.say(text)
            engine.runAndWait()
            engine.stop()
        except Exception as e:
            if on_error:
                on_error(str(e))
    threading.Thread(target=_worker, daemon=True).start()


class VoiceBridgeApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("VoiceBridge Studio — ترکمنی ↔ فارسی")
        self.root.geometry("1080x680")
        self.root.configure(bg="#0b1020")

        self.cfg = load_config()
        self.ui_queue = queue.Queue()
        self.recording = False
        self.rec_frames = []
        self.rec_stream = None
        self.rec_started_at = 0.0

        self._build_ui()
        self._load_cfg_to_ui()
        self.root.bind("<F4>", lambda _e: self.toggle_record())
        self.root.after(120, self._drain_queue)

    def _build_ui(self):
        top = tk.Frame(self.root, bg="#0b1020", padx=16, pady=10)
        top.pack(fill="x")

        tk.Label(
            top,
            text="VoiceBridge Studio",
            fg="#3b82f6",
            bg="#0b1020",
            font=("Segoe UI", 20, "bold"),
        ).pack(side="left")

        self.status_lbl = tk.Label(
            top,
            text="(F4) آماده",
            fg="#cbd5e1",
            bg="#1e293b",
            padx=12,
            pady=4,
            font=("Segoe UI", 10, "bold"),
        )
        self.status_lbl.pack(side="right")

        tk.Label(
            self.root,
            text="سلام فرشته جان این اپلیکیشن تقدیم به تو امیدوارم موفق شی",
            fg="#facc15",
            bg="#0b1020",
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="e", padx=16, pady=(0, 6))

        style = ttk.Style()
        style.theme_use("default")
        style.configure("TNotebook", background="#0b1020", borderwidth=0)
        style.configure("TNotebook.Tab", background="#1e293b", foreground="#e2e8f0", padding=[14, 8])
        style.map("TNotebook.Tab", background=[("selected", "#334155")])

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True, padx=14, pady=8)

        self.tab_room = tk.Frame(self.nb, bg="#0b1020", padx=10, pady=10)
        self.tab_settings = tk.Frame(self.nb, bg="#0b1020", padx=16, pady=14)
        self.tab_help = tk.Frame(self.nb, bg="#0b1020", padx=16, pady=14)

        self.nb.add(self.tab_room, text="اتاق مکالمه و زیرنویس")
        self.nb.add(self.tab_settings, text="تنظیمات و Gemini")
        self.nb.add(self.tab_help, text="راهنمای مبتدی")

        self._build_room_tab()
        self._build_settings_tab()
        self._build_help_tab()

    def _build_room_tab(self):
        box_in = tk.LabelFrame(
            self.tab_room,
            text=" دریافت صدای ترکمنی ← زیرنویس فارسی ",
            fg="#38bdf8",
            bg="#0f172a",
            font=("Segoe UI", 11, "bold"),
            padx=10,
            pady=8,
        )
        box_in.pack(fill="both", expand=True, pady=(0, 10))

        bar = tk.Frame(box_in, bg="#0f172a")
        bar.pack(fill="x", pady=(0, 6))

        self.level_lbl = tk.Label(bar, text="%سطح صدا: 0", fg="#94a3b8", bg="#0f172a", font=("Segoe UI", 10))
        self.level_lbl.pack(side="left")

        self.btn_rec = tk.Button(
            bar,
            text="(F4) شروع ضبط صدای ترکمنی",
            bg="#16a34a",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=14,
            pady=6,
            command=self.toggle_record,
        )
        self.btn_rec.pack(side="right")

        tk.Button(
            bar,
            text="پاک کردن زیرنویس",
            bg="#334155",
            fg="#e2e8f0",
            font=("Segoe UI", 10),
            relief="flat",
            padx=12,
            pady=6,
            command=self.clear_transcript,
        ).pack(side="right", padx=(0, 8))

        self.txt_transcript = tk.Text(
            box_in,
            height=8,
            bg="#050814",
            fg="#e2e8f0",
            insertbackground="white",
            font=("Segoe UI", 11),
            relief="flat",
            wrap="word",
        )
        self.txt_transcript.pack(fill="both", expand=True)
        self.txt_transcript.insert("1.0", "...زیرنویس فارسی صحبت‌های طرف مقابل اینجا نمایش داده می‌شود\n")

        box_out = tk.LabelFrame(
            self.tab_room,
            text=" صحبت شما (فارسی) ← ترجمه ترکمنی و پخش ",
            fg="#facc15",
            bg="#0f172a",
            font=("Segoe UI", 11, "bold"),
            padx=10,
            pady=8,
        )
        box_out.pack(fill="both", expand=True)

        self.txt_fa_input = tk.Text(
            box_out,
            height=4,
            bg="#050814",
            fg="#f8fafc",
            insertbackground="white",
            font=("Segoe UI", 11),
            relief="flat",
            wrap="word",
        )
        self.txt_fa_input.pack(fill="x", pady=(0, 8))
        self.txt_fa_input.insert("1.0", "سلام، چطورید؟")

        btn_row = tk.Frame(box_out, bg="#0f172a")
        btn_row.pack(fill="x", pady=(0, 6))

        tk.Button(
            btn_row,
            text="ترجمه به ترکمنی و پخش",
            bg="#0284c7",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=14,
            pady=6,
            command=self.translate_fa_to_tk,
        ).pack(side="right")

        self.txt_tk_out = tk.Text(
            box_out,
            height=3,
            bg="#050814",
            fg="#4ade80",
            font=("Segoe UI", 11, "bold"),
            relief="flat",
            wrap="word",
        )
        self.txt_tk_out.pack(fill="both", expand=True)

    def _build_settings_tab(self):
        inputs, outputs = list_audio_devices()
        grid = tk.Frame(self.tab_settings, bg="#0b1020")
        grid.pack(fill="x")

        def add_row(r, label):
            tk.Label(grid, text=label, fg="#e2e8f0", bg="#0b1020", font=("Segoe UI", 10, "bold")).grid(
                row=r, column=1, sticky="e", padx=(10, 0), pady=6
            )

        add_row(0, "کلید Gemini API:")
        self.ent_api_key = tk.Entry(grid, width=58, show="*", bg="#0f172a", fg="white", insertbackground="white")
        self.ent_api_key.grid(row=0, column=0, sticky="w", pady=6)

        add_row(1, "مدل Gemini:")
        model_row = tk.Frame(grid, bg="#0b1020")
        model_row.grid(row=1, column=0, sticky="w", pady=6)
        self.cmb_model = ttk.Combobox(model_row, values=DEFAULT_MODELS, width=36)
        self.cmb_model.pack(side="left")
        tk.Button(
            model_row,
            text="دریافت لیست مدل‌ها",
            bg="#334155",
            fg="white",
            relief="flat",
            padx=10,
            pady=3,
            command=self.refresh_models_async,
        ).pack(side="left", padx=(8, 0))

        add_row(2, "پروکسی HTTP (اختیاری):")
        self.ent_proxy = tk.Entry(
            grid,
            width=58,
            bg="#0f172a",
            fg="white",
            insertbackground="white",
        )
        self.ent_proxy.grid(row=2, column=0, sticky="w", pady=6)

        self.var_env_proxy = tk.BooleanVar(value=True)
        tk.Checkbutton(
            grid,
            text="استفاده از پروکسی سیستم / متغیرهای محیطی (HTTPS_PROXY)",
            variable=self.var_env_proxy,
            bg="#0b1020",
            fg="#cbd5e1",
            selectcolor="#0f172a",
            activebackground="#0b1020",
        ).grid(row=3, column=0, sticky="w", pady=4)

        tk.Button(
            grid,
            text="تست اتصال سریع (برای دیباگ)",
            bg="#7c3aed",
            fg="white",
            relief="flat",
            padx=10,
            pady=3,
            command=lambda: self.run_connection_test(),
        ).grid(row=3, column=1, sticky="w", padx=(10, 0))

        add_row(4, "میکروفون (ورودی):")
        self.cmb_mic = ttk.Combobox(grid, values=inputs, width=55)
        self.cmb_mic.grid(row=4, column=0, sticky="w", pady=6)

        add_row(5, "اسپیکر / خروجی:")
        self.cmb_spk = ttk.Combobox(grid, values=outputs, width=55)
        self.cmb_spk.grid(row=5, column=0, sticky="w", pady=6)

        self.var_auto_speak = tk.BooleanVar(value=True)
        tk.Checkbutton(
            grid,
            text="پخش صوتی خودکار ترجمه ترکمنی",
            variable=self.var_auto_speak,
            bg="#0b1020",
            fg="#cbd5e1",
            selectcolor="#0f172a",
            activebackground="#0b1020",
        ).grid(row=6, column=0, sticky="w", pady=4)

        btns = tk.Frame(self.tab_settings, bg="#0b1020")
        btns.pack(fill="x", pady=14)

        tk.Button(
            btns,
            text="ذخیره تنظیمات",
            bg="#16a34a",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=16,
            pady=8,
            command=self.save_settings_ui,
        ).pack(side="right")

        tk.Button(
            btns,
            text="تازه‌سازی لیست صدا",
            bg="#334155",
            fg="white",
            font=("Segoe UI", 10),
            relief="flat",
            padx=12,
            pady=8,
            command=self.refresh_audio_devices,
        ).pack(side="right", padx=(0, 8))

    def _build_help_tab(self):
        msg = (
            "1. کلید Gemini API را از Google AI Studio بساز و در تب تنظیمات ذخیره کن.\n"
            "2. روی «دریافت لیست مدل‌ها» بزن تا مدل فعالِ همان کلید انتخاب شود.\n"
            "3. اگر VPN روی حالت TUN است کادر پروکسی را خالی بگذار؛ اگر پورت HTTP داری "
            "مثلاً http://127.0.0.1:10809 وارد کن.\n"
            "4. برای ضبط صدای ترکمنی از F4 استفاده کن."
        )
        tk.Label(
            self.tab_help,
            text=msg,
            justify="right",
            fg="#e2e8f0",
            bg="#0b1020",
            font=("Segoe UI", 11),
        ).pack(anchor="e")

    def _load_cfg_to_ui(self):
        self.ent_api_key.delete(0, "end")
        self.ent_api_key.insert(0, self.cfg.get("api_key", ""))

        model = self.cfg.get("model", "gemini-4-hydrogen")
        vals = list(self.cmb_model["values"])
        if model and model not in vals:
            vals.insert(0, model)
            self.cmb_model["values"] = vals
        self.cmb_model.set(model)

        self.ent_proxy.delete(0, "end")
        self.ent_proxy.insert(0, self.cfg.get("proxy_url", ""))
        self.var_env_proxy.set(bool(self.cfg.get("use_env_proxy", True)))
        self.var_auto_speak.set(bool(self.cfg.get("auto_speak_turkmen", True)))

        if self.cfg.get("mic_device"):
            self.cmb_mic.set(self.cfg["mic_device"])
        elif self.cmb_mic["values"]:
            self.cmb_mic.set(self.cmb_mic["values"][0])

        if self.cfg.get("spk_device"):
            self.cmb_spk.set(self.cfg["spk_device"])
        elif self.cmb_spk["values"]:
            self.cmb_spk.set(self.cmb_spk["values"][0])

    def refresh_audio_devices(self):
        inputs, outputs = list_audio_devices()
        self.cmb_mic["values"] = inputs
        self.cmb_spk["values"] = outputs
        if inputs and not self.cmb_mic.get():
            self.cmb_mic.set(inputs[0])
        if outputs and not self.cmb_spk.get():
            self.cmb_spk.set(outputs[0])

    def save_settings_ui(self):
        self.cfg["api_key"] = self.ent_api_key.get().strip()
        self.cfg["model"] = self.cmb_model.get().strip() or "gemini-4-hydrogen"
        self.cfg["proxy_url"] = self.ent_proxy.get().strip()
        self.cfg["use_env_proxy"] = bool(self.var_env_proxy.get())
        self.cfg["mic_device"] = self.cmb_mic.get().strip()
        self.cfg["spk_device"] = self.cmb_spk.get().strip()
        self.cfg["auto_speak_turkmen"] = bool(self.var_auto_speak.get())
        save_config(self.cfg)
        self.status_lbl.config(text="تنظیمات ذخیره شد")

    def run_connection_test(self):
        self.save_settings_ui()
        self.status_lbl.config(text="در حال تست اتصال...")

        def _worker():
            proxy_url = (self.cfg.get("proxy_url") or "").strip()
            use_env = bool(self.cfg.get("use_env_proxy", True))
            env_https = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "(خالی)"
            env_http = os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy") or "(خالی)"

            info = (
                f"پروکسی دستی تنظیمات برنامه: {proxy_url or '(خالی)'}\n"
                f"استفاده از پروکسی محیطی فعال: {use_env}\n"
                f"HTTPS_PROXY سیستم: {env_https}\n"
                f"HTTP_PROXY سیستم: {env_http}"
            )
            log_debug(f"run_connection_test: {info}")

            try:
                models = fetch_gemini_models(self.cfg)
                msg = f"✅ اتصال موفق! {len(models)} مدل دریافت شد.\n\n{info}"
            except Exception as e:
                msg = (
                    f"❌ اتصال ناموفق:\n{e}\n\n{info}\n\n"
                    f"جزئیات کامل و traceback در فایل لاگ ذخیره شد:\n{DEBUG_LOG_PATH}"
                )
            self.ui_queue.put(("status_err", "تست اتصال انجام شد (جزئیات در پاپ‌آپ)"))
            self.ui_queue.put(("show_popup", msg))

        threading.Thread(target=_worker, daemon=True).start()

    def refresh_models_async(self):
        self.save_settings_ui()
        self.status_lbl.config(text="در حال دریافت لیست مدل‌ها...")

        def _worker():
            try:
                models = fetch_gemini_models(self.cfg)
                self.ui_queue.put(("models_ok", models))
            except Exception as e:
                self.ui_queue.put(("status_err", str(e)))

        threading.Thread(target=_worker, daemon=True).start()

    def clear_transcript(self):
        self.txt_transcript.delete("1.0", "end")

    def toggle_record(self):
        if not self.recording:
            self.start_record()
        else:
            self.stop_record_and_translate()

    def start_record(self):
        self.save_settings_ui()
        sr = int(self.cfg.get("sample_rate", 16000))
        dev_idx = parse_device_index(self.cfg.get("mic_device", ""))
        self.rec_frames = []
        self.recording = True
        self.rec_started_at = time.time()
        self.btn_rec.config(text="(F4) توقف و ترجمه", bg="#dc2626")
        self.status_lbl.config(text="در حال ضبط...")

        def _cb(indata, frames, time_info, status):
            if self.recording:
                self.rec_frames.append(indata.copy())
                rms = float(np.sqrt(np.mean(np.square(indata))))
                pct = min(100, int(rms * 400))
                self.ui_queue.put(("level", pct))

        try:
            self.rec_stream = sd.InputStream(
                samplerate=sr,
                channels=1,
                dtype="float32",
                device=dev_idx,
                callback=_cb,
            )
            self.rec_stream.start()
        except Exception as e:
            self.recording = False
            self.btn_rec.config(text="(F4) شروع ضبط صدای ترکمنی", bg="#16a34a")
            self.append_transcript(f"[خطای میکروفون]: {e}")

    def stop_record_and_translate(self):
        self.recording = False
        self.btn_rec.config(text="(F4) شروع ضبط صدای ترکمنی", bg="#16a34a")
        try:
            if self.rec_stream:
                self.rec_stream.stop()
                self.rec_stream.close()
        except Exception:
            pass
        self.rec_stream = None

        if not self.rec_frames:
            self.status_lbl.config(text="(F4) آماده")
            return

        audio = np.concatenate(self.rec_frames, axis=0).reshape(-1)
        sr = int(self.cfg.get("sample_rate", 16000))
        wav_bytes = numpy_to_wav_bytes(audio, sr)
        self.status_lbl.config(text="در حال ترجمه صوت...")

        def _worker():
            try:
                prompt = (
                    "این فایل صوتی به زبان ترکمنی است. آن را دقیقاً به فارسی روان ترجمه کن "
                    "و فقط ترجمهٔ فارسی را بدون توضیح اضافه بنویس."
                )
                out = gemini_generate(self.cfg, prompt, wav_bytes=wav_bytes)
                self.ui_queue.put(("transcript", f"[ترکمنی ← فارسی]: {out}"))
                self.ui_queue.put(("status_ok", "(F4) آماده"))
            except Exception as e:
                self.ui_queue.put(("transcript", f"[خطای ارتباط با Gemini]: {e}"))
                self.ui_queue.put(("status_err", "خطا در ارتباط"))

        threading.Thread(target=_worker, daemon=True).start()

    def translate_fa_to_tk(self):
        text = self.txt_fa_input.get("1.0", "end").strip()
        if not text:
            return
        self.save_settings_ui()
        self.status_lbl.config(text="در حال ترجمه...")

        def _worker():
            try:
                prompt = (
                    "متن فارسی زیر را به زبان ترکمنی روان و طبیعی ترجمه کن "
                    "و فقط ترجمهٔ ترکمنی را بدون توضیح اضافه بنویس:\n" + text
                )
                out = gemini_generate(self.cfg, prompt)
                self.ui_queue.put(("tk_out", out))
                self.ui_queue.put(("status_ok", "(F4) آماده"))
                if self.cfg.get("auto_speak_turkmen", True):
                    speak_text_async(out, on_error=lambda err: self.ui_queue.put(("status_err", err)))
            except Exception as e:
                self.ui_queue.put(("tk_out", f"[خطای ارتباط با Gemini]: {e}"))
                self.ui_queue.put(("status_err", "خطا در ارتباط"))

        threading.Thread(target=_worker, daemon=True).start()

    def append_transcript(self, line: str):
        self.txt_transcript.insert("end", line + "\n")
        self.txt_transcript.see("end")

    def _drain_queue(self):
        while True:
            try:
                kind, payload = self.ui_queue.get_nowait()
            except queue.Empty:
                break

            if kind == "level":
                self.level_lbl.config(text=f"%سطح صدا: {payload}")
            elif kind == "transcript":
                self.append_transcript(payload)
            elif kind == "tk_out":
                self.txt_tk_out.delete("1.0", "end")
                self.txt_tk_out.insert("1.0", payload)
            elif kind == "models_ok":
                self.cmb_model["values"] = payload
                if payload and self.cmb_model.get() not in payload:
                    self.cmb_model.set(payload[0])
                self.cfg["model"] = self.cmb_model.get()
                save_config(self.cfg)
                self.status_lbl.config(text=f"{len(payload)} مدل دریافت شد")
            elif kind == "status_ok":
                self.status_lbl.config(text=payload)
            elif kind == "status_err":
                self.status_lbl.config(text=payload[:60])
            elif kind == "show_popup":
                messagebox.showinfo("نتیجه تست اتصال", payload)

        self.root.after(120, self._drain_queue)


def main():
    root = tk.Tk()
    VoiceBridgeApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()