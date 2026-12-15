import base64
import io
import json
import os
import threading
import urllib.request
import wave
import tkinter as tk
from tkinter import ttk, messagebox

import numpy as np
import sounddevice as sd

try:
    import pyttsx3
    HAS_TTS = True
except Exception:
    HAS_TTS = False

DEDICATION_TEXT = "سلام فرشته جان این اپلیکیشن تقدیم به تو امیدوارم موف شی"

GUIDE_TEXT = """راهنمای فوق‌ساده (مخصوص کسی که با کامپیوتر کار نکرده):

مرحله ۱ — وارد کردن کلید:
• روی تب «تنظیمات و Gemini» بزن.
• کلید Gemini API را در کادر بگذار و «ذخیره تنظیمات» را بزن.

مرحله ۲ — تنظیم صدا (بدون نیاز به دستکاری ویندوز):
• «تنظیم خودکار پیشنهادی» را بزن تا میکروفون و اسپیکر خودکار انتخاب شوند.

مرحله ۳ — وقتی طرف مقابل ترکمنی حرف می‌زند:
• دکمه «شروع ضبط صدای ترکمنی» را بزن (یا کلید F4 را فشار بده).
• وقتی حرفش تمام شد، «توقف و ترجمه به فارسی» را بزن تا زیرنویس فارسی در کادر بیاید.

مرحله ۴ — وقتی می‌خواهی جواب بدهی:
• جمله فارسی را بنویس و «ترجمه به ترکمنی و پخش» را بزن.

نکته مهم برای تماس:
• اگر در تماس آنلاین/تلفنی هستید، برای جلوگیری از اکو، فقط در نوبتِ صحبت خودتان پخش را روشن نگه دارید."""


class VoiceBridgeStudio:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("VoiceBridge Studio — ترکمنی ↔ فارسی")
        self.root.geometry("940x720")
        self.root.minsize(800, 620)
        self.root.configure(bg="#0b1120")

        self.config_path = os.path.join(os.path.expanduser("~"), ".voicebridge_studio.json")
        self.cfg = self.load_config()

        self.recording = False
        self.frames = []
        self.sample_rate = 16000
        self.stream = None

        self.setup_styles()
        self.build_ui()
        self.refresh_devices()
        self.root.bind("<F4>", lambda e: self.toggle_record())

    def load_config(self):
        cfg = {
            "api_key": os.environ.get("GEMINI_API_KEY", ""),
            "mic_name": "",
            "spk_name": "",
            "tts_enabled": True,
            "model": "gemini-2.5-flash",
        }
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    cfg.update(json.load(f))
            except Exception:
                pass
        return cfg

    def save_config(self):
        self.cfg["api_key"] = self.api_key_var.get().strip()
        self.cfg["mic_name"] = self.mic_combo.get()
        self.cfg["spk_name"] = self.spk_combo.get()
        self.cfg["tts_enabled"] = self.tts_var.get()
        self.cfg["model"] = self.model_combo.get().strip() or "gemini-2.5-flash"
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
            messagebox.showinfo("ذخیره شد", "تنظیمات با موفقیت ذخیره شد.")
        except Exception as e:
            messagebox.showerror("خطا", f"ذخیره نشد: {e}")

    def setup_styles(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background="#0b1120", borderwidth=0)
        style.configure(
            "TNotebook.Tab",
            background="#1e293b",
            foreground="#cbd5e1",
            padding=[16, 10],
            font=("Tahoma", 10, "bold"),
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", "#0ea5e9")],
            foreground=[("selected", "#ffffff")],
        )

    def build_ui(self):
        top = tk.Frame(self.root, bg="#111827", padx=20, pady=14)
        top.pack(fill="x")

        title_row = tk.Frame(top, bg="#111827")
        title_row.pack(fill="x")

        tk.Label(
            title_row,
            text="VoiceBridge Studio",
            bg="#111827",
            fg="#38bdf8",
            font=("Tahoma", 19, "bold"),
        ).pack(side="left")

        self.badge_lbl = tk.Label(
            title_row,
            text="آماده (F4)",
            bg="#1e293b",
            fg="#86efac",
            font=("Tahoma", 9, "bold"),
            padx=10,
            pady=4,
        )
        self.badge_lbl.pack(side="right")

        tk.Label(
            top,
            text=DEDICATION_TEXT,
            bg="#111827",
            fg="#fde68a",
            font=("Tahoma", 12, "bold"),
            anchor="e",
        ).pack(fill="x", pady=(8, 0))

        notebook = ttk.Notebook(self.root)
        notebook.pack(fill="both", expand=True, padx=14, pady=12)

        self.tab_live = tk.Frame(notebook, bg="#0b1120")
        self.tab_settings = tk.Frame(notebook, bg="#0b1120")
        self.tab_guide = tk.Frame(notebook, bg="#0b1120")

        notebook.add(self.tab_live, text="اتاق مکالمه و زیرنویس")
        notebook.add(self.tab_settings, text="تنظیمات و Gemini")
        notebook.add(self.tab_guide, text="راهنمای مبتدی")

        self.build_live_tab()
        self.build_settings_tab()
        self.build_guide_tab()

    def build_live_tab(self):
        p = self.tab_live

        c1 = tk.LabelFrame(
            p,
            text=" ۱. دریافت صدای ترکمنی ← زیرنویس فارسی ",
            bg="#111827",
            fg="#7dd3fc",
            font=("Tahoma", 11, "bold"),
            padx=14,
            pady=10,
        )
        c1.pack(fill="both", expand=True, padx=8, pady=8)

        bar1 = tk.Frame(c1, bg="#111827")
        bar1.pack(fill="x", pady=(0, 8))

        self.btn_rec = tk.Button(
            bar1,
            text="شروع ضبط صدای ترکمنی (F4)",
            bg="#16a34a",
            fg="white",
            font=("Tahoma", 10, "bold"),
            relief="flat",
            padx=16,
            pady=8,
            command=self.toggle_record,
        )
        self.btn_rec.pack(side="right")

        tk.Button(
            bar1,
            text="پاک کردن زیرنویس",
            bg="#334155",
            fg="white",
            font=("Tahoma", 9),
            relief="flat",
            padx=10,
            pady=8,
            command=lambda: self.sub_box.delete("1.0", "end"),
        ).pack(side="right", padx=8)

        self.level_lbl = tk.Label(bar1, text="سطح صدا: خاموش", bg="#111827", fg="#94a3b8", font=("Tahoma", 9))
        self.level_lbl.pack(side="left")

        self.sub_box = tk.Text(
            c1,
            height=8,
            bg="#020617",
            fg="#f8fafc",
            font=("Tahoma", 12),
            wrap="word",
            relief="flat",
            padx=12,
            pady=10,
        )
        self.sub_box.pack(fill="both", expand=True)
        self.sub_box.insert("end", "زیرنویس فارسی صحبت‌های طرف مقابل اینجا نمایش داده می‌شود...\n")

        c2 = tk.LabelFrame(
            p,
            text=" ۲. صحبت شما (فارسی) ← ترجمه ترکمنی و پخش ",
            bg="#111827",
            fg="#fde047",
            font=("Tahoma", 11, "bold"),
            padx=14,
            pady=10,
        )
        c2.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.fa_box = tk.Text(
            c2,
            height=3,
            bg="#020617",
            fg="#ffffff",
            font=("Tahoma", 11),
            wrap="word",
            relief="flat",
            padx=12,
            pady=8,
        )
        self.fa_box.pack(fill="x", pady=(0, 8))
        self.fa_box.insert("end", "سلام، چطورید؟")

        bar2 = tk.Frame(c2, bg="#111827")
        bar2.pack(fill="x", pady=(0, 8))

        tk.Button(
            bar2,
            text="ترجمه به ترکمنی و پخش",
            bg="#0284c7",
            fg="white",
            font=("Tahoma", 10, "bold"),
            relief="flat",
            padx=16,
            pady=8,
            command=self.translate_fa_to_tk,
        ).pack(side="right")

        self.tk_box = tk.Text(
            c2,
            height=3,
            bg="#0b1324",
            fg="#86efac",
            font=("Tahoma", 12, "bold"),
            wrap="word",
            relief="flat",
            padx=12,
            pady=8,
        )
        self.tk_box.pack(fill="both", expand=True)

    def build_settings_tab(self):
        p = self.tab_settings
        box = tk.Frame(p, bg="#111827", padx=20, pady=20)
        box.pack(fill="both", expand=True, padx=10, pady=10)

        rows = [
            ("کلید Gemini API:", 0),
            ("مدل Gemini:", 1),
            ("میکروفون (ورودی):", 2),
            ("اسپیکر / هندزفری (خروجی):", 3),
        ]
        for label, r in rows:
            tk.Label(box, text=label, bg="#111827", fg="#e2e8f0", font=("Tahoma", 10, "bold")).grid(
                row=r, column=1, sticky="e", pady=10
            )

        self.api_key_var = tk.StringVar(value=self.cfg.get("api_key", ""))
        tk.Entry(box, textvariable=self.api_key_var, width=50, show="*", bg="#020617", fg="white", font=("Consolas", 10)).grid(
            row=0, column=0, sticky="w", padx=10
        )

        self.model_combo = ttk.Combobox(box, width=47, values=["gemini-2.5-flash", "gemini-2.5-pro"])
        self.model_combo.set(self.cfg.get("model", "gemini-2.5-flash"))
        self.model_combo.grid(row=1, column=0, sticky="w", padx=10)

        self.mic_combo = ttk.Combobox(box, width=47, state="readonly")
        self.mic_combo.grid(row=2, column=0, sticky="w", padx=10)

        self.spk_combo = ttk.Combobox(box, width=47, state="readonly")
        self.spk_combo.grid(row=3, column=0, sticky="w", padx=10)

        self.tts_var = tk.BooleanVar(value=self.cfg.get("tts_enabled", True))
        tk.Checkbutton(
            box,
            text="پخش صوتی خودکار ترجمه ترکمنی",
            variable=self.tts_var,
            bg="#111827",
            fg="#e2e8f0",
            selectcolor="#0b1120",
            font=("Tahoma", 10),
        ).grid(row=4, column=0, sticky="w", padx=10, pady=10)

        btns = tk.Frame(box, bg="#111827")
        btns.grid(row=5, column=0, columnspan=2, sticky="e", pady=16)

        tk.Button(btns, text="تنظیم خودکار پیشنهادی", bg="#475569", fg="white", font=("Tahoma", 10), relief="flat", padx=12, pady=8, command=self.auto_detect).pack(side="right", padx=6)
        tk.Button(btns, text="ذخیره تنظیمات", bg="#16a34a", fg="white", font=("Tahoma", 10, "bold"), relief="flat", padx=16, pady=8, command=self.save_config).pack(side="right")

    def build_guide_tab(self):
        txt = tk.Text(self.tab_guide, bg="#111827", fg="#f8fafc", font=("Tahoma", 11), wrap="word", padx=20, pady=20, relief="flat")
        txt.pack(fill="both", expand=True, padx=10, pady=10)
        txt.insert("end", GUIDE_TEXT)
        txt.configure(state="disabled")

    def set_badge(self, text, color="#86efac"):
        self.badge_lbl.config(text=text, fg=color)

    def refresh_devices(self):
        try:
            devs = sd.query_devices()
            inputs = [d["name"] for d in devs if d["max_input_channels"] > 0]
            outputs = [d["name"] for d in devs if d["max_output_channels"] > 0]
            self.mic_combo["values"] = inputs
            self.spk_combo["values"] = outputs
            self.auto_detect(silent=True)
        except Exception:
            pass

    def auto_detect(self, silent=False):
        inputs = list(self.mic_combo["values"])
        outputs = list(self.spk_combo["values"])
        if inputs:
            m = self.cfg.get("mic_name", "")
            self.mic_combo.set(m if m in inputs else inputs[0])
        if outputs:
            s = self.cfg.get("spk_name", "")
            self.spk_combo.set(s if s in outputs else outputs[0])
        if not silent:
            messagebox.showinfo("تنظیم خودکار", "میکروفون و اسپیکر پیش‌فرض انتخاب شدند.")

    def get_device_index(self, name, kind="input"):
        if not name:
            return None
        try:
            for idx, d in enumerate(sd.query_devices()):
                if d["name"] == name:
                    if kind == "input" and d["max_input_channels"] > 0:
                        return idx
                    if kind == "output" and d["max_output_channels"] > 0:
                        return idx
        except Exception:
            pass
        return None

    def gemini_request(self, parts):
        api_key = self.api_key_var.get().strip()
        if not api_key:
            return "[خطا: کلید Gemini API در تب تنظیمات وارد نشده است]"
        model = self.model_combo.get().strip() or "gemini-2.5-flash"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {"contents": [{"parts": parts}]}
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception as e:
            return f"[خطای ارتباط با Gemini: {e}]"

    def toggle_record(self):
        if not self.recording:
            self.frames = []
            self.recording = True
            self.btn_rec.config(text="توقف و ترجمه به فارسی (F4)", bg="#dc2626")
            self.set_badge("در حال ضبط...", "#fde047")

            mic_idx = self.get_device_index(self.mic_combo.get(), "input")

            def cb(indata, frames, time_info, status):
                if self.recording:
                    self.frames.append(indata.copy())
                    rms = float(np.sqrt(np.mean(indata.astype(np.float32) ** 2))) / 32768.0
                    self.root.after(0, lambda v=rms: self.level_lbl.config(text=f"سطح صدا: {min(100, int(v * 400))}%"))

            try:
                self.stream = sd.InputStream(device=mic_idx, channels=1, samplerate=self.sample_rate, dtype="int16", callback=cb)
                self.stream.start()
            except Exception as e:
                self.recording = False
                self.btn_rec.config(text="شروع ضبط صدای ترکمنی (F4)", bg="#16a34a")
                self.set_badge("خطای صدا", "#fca5a5")
                messagebox.showerror("خطای میکروفون", f"ضبط شروع نشد: {e}")
        else:
            self.recording = False
            self.btn_rec.config(text="شروع ضبط صدای ترکمنی (F4)", bg="#16a34a")
            self.set_badge("در حال ترجمه...", "#7dd3fc")
            try:
                if self.stream:
                    self.stream.stop()
                    self.stream.close()
            except Exception:
                pass

            wav_bytes = self.frames_to_wav(self.frames)
            threading.Thread(target=self.transcribe_audio_worker, args=(wav_bytes,), daemon=True).start()

    def frames_to_wav(self, frames):
        if not frames:
            return b""
        audio = np.concatenate(frames, axis=0)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(audio.tobytes())
        return buf.getvalue()

    def transcribe_audio_worker(self, wav_bytes: bytes):
        if not wav_bytes:
            self.root.after(0, lambda: (self.sub_box.insert("end", "[صدایی ضبط نشد]\n"), self.set_badge("آماده (F4)", "#86efac")))
            return

        b64_audio = base64.b64encode(wav_bytes).decode("ascii")
        parts = [
            {"text": "این صدای ترکمنی را دقیقاً گوش بده و فقط زیرنویس فارسی روان و دقیق آن را بنویس."},
            {"inline_data": {"mime_type": "audio/wav", "data": b64_audio}},
        ]
        result = self.gemini_request(parts)

        def done():
            self.sub_box.insert("end", f"ترکمنی ← فارسی: {result}\n")
            self.sub_box.see("end")
            self.set_badge("آماده (F4)", "#86efac")

        self.root.after(0, done)

    def translate_fa_to_tk(self):
        fa_text = self.fa_box.get("1.0", "end").strip()
        if not fa_text:
            return
        self.set_badge("در حال ترجمه...", "#fde047")

        def worker():
            prompt = f"Translate this Persian sentence into natural Turkmen. Output ONLY the Turkmen translation:\n{fa_text}"
            tk_text = self.gemini_request([{"text": prompt}])

            def update_ui():
                self.tk_box.delete("1.0", "end")
                self.tk_box.insert("end", tk_text)
                self.set_badge("آماده (F4)", "#86efac")

            self.root.after(0, update_ui)

            if self.tts_var.get() and HAS_TTS and not tk_text.startswith("[خطا"):
                try:
                    engine = pyttsx3.init()
                    engine.say(tk_text)
                    engine.runAndWait()
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()


def main():
    root = tk.Tk()
    VoiceBridgeStudio(root)
    root.mainloop()


if __name__ == "__main__":
    main()
