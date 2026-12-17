import asyncio
from collections import deque
import concurrent.futures
import http.server
import io
import json
import os
from pathlib import Path
import queue
import socket
import socketserver
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
import webbrowser

import numpy as np
import sounddevice as sd

try:
    import webview
except Exception:
    webview = None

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

try:
    import speech_recognition as sr
except Exception:
    sr = None


APP_TITLE = "VoiceBridge Studio Pro — مترجم هم‌زمان صوتی ترکمنی ↔ فارسی"
CONFIG_PATH = Path.home() / ".voicebridge_studio_pro.json"
DEBUG_LOG_PATH = Path.home() / ".voicebridge_studio_pro_debug.log"

try:
    socket.setdefaulttimeout(15)
except Exception:
    pass

EDGE_TTS_VOICES = [
    {"id": "tr-TR-EmelNeural", "label": "Emel (زن - ترکمنی/ترکی)"},
    {"id": "tr-TR-AhmetNeural", "label": "Ahmet (مرد - ترکمنی/ترکی)"},
    {"id": "az-AZ-BanuNeural", "label": "Banu (زن - آذری/ترک)"},
    {"id": "az-AZ-BabekNeural", "label": "Babek (مرد - آذری/ترک)"},
]

PERSIAN_VOICES = ["fa-IR-DilaraNeural", "fa-IR-FaridNeural"]

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)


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


def show_error_dialog(title: str, message: str) -> None:
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)
    except Exception:
        print(f"{title}: {message}", file=sys.stderr)


def _candidate_roots() -> list[Path]:
    roots: list[Path] = []
    try:
        if getattr(sys, "_MEIPASS", None):
            roots.append(Path(sys._MEIPASS))
    except Exception:
        pass
    try:
        if getattr(sys, "frozen", False):
            roots.append(Path(sys.executable).resolve().parent)
    except Exception:
        pass
    roots.append(Path(__file__).resolve().parent)

    seen, out = set(), []
    for r in roots:
        try:
            key = str(r.resolve())
        except Exception:
            key = str(r)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def find_web_dir() -> Path | None:
    for root in _candidate_roots():
        for sub in ("web", "."):
            try:
                d = (root / sub).resolve()
                if (d / "index.html").is_file():
                    return d
            except Exception:
                continue
    return None


def load_config() -> dict:
    defaults = {
        "edge_voice": "tr-TR-EmelNeural",
        "tts_rate": "+0%",
        "proxy_url": "",
        "use_env_proxy": True,
        "silence_threshold": 0.004,
        "silence_hang": 1.35,
        "max_utterance_sec": 18.0,
        "pause_mic_during_tts": False,
        "play_fa_tts": True,
    }
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k in defaults:
                    if k in data:
                        defaults[k] = data[k]
        except Exception as e:
            log_exception("load_config", e)

    try:
        defaults["silence_threshold"] = max(0.001, min(0.05, float(defaults.get("silence_threshold", 0.004))))
    except Exception:
        defaults["silence_threshold"] = 0.004
    return defaults


def save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        log_exception("save_config", e)


def get_default_input_samplerate() -> int:
    try:
        dev_in = sd.default.device[0] if isinstance(sd.default.device, (list, tuple)) else None
        info = sd.query_devices(dev_in if dev_in is not None else None)
        sr_val = int(round(float(info.get("default_samplerate", 48000))))
        return max(8000, min(96000, sr_val))
    except Exception:
        return 48000


def resample_audio(audio: np.ndarray, orig_sr: int, target_sr: int = 16000) -> np.ndarray:
    if audio.size == 0:
        return audio
    if orig_sr == target_sr or orig_sr <= 0 or audio.size < 2:
        return audio.astype(np.float32)
    duration = audio.size / float(orig_sr)
    n_out = max(1, int(round(duration * target_sr)))
    x_old = np.linspace(0.0, 1.0, audio.size, dtype=np.float64)
    x_new = np.linspace(0.0, 1.0, n_out, dtype=np.float64)
    return np.interp(x_new, x_old, audio.astype(np.float64)).astype(np.float32)


def build_opener(cfg: dict):
    proxy_url = (cfg.get("proxy_url") or "").strip()
    use_env = bool(cfg.get("use_env_proxy", True))

    if proxy_url:
        if proxy_url.lower().startswith("socks"):
            return urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if "://" not in proxy_url:
            proxy_url = "http://" + proxy_url
        handlers = {"http": proxy_url, "https": proxy_url}
        return urllib.request.build_opener(urllib.request.ProxyHandler(handlers))

    if use_env:
        env_https = (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "").strip()
        env_http = (os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy") or "").strip()
        if env_https.lower().startswith("socks") or env_http.lower().startswith("socks"):
            return urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return urllib.request.build_opener(urllib.request.ProxyHandler())

    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_request(method: str, url: str, cfg: dict, timeout: int = 20):
    opener = build_opener(cfg)
    req = urllib.request.Request(
        url=url,
        headers={
            "User-Agent": BROWSER_USER_AGENT,
            "Accept": "*/*",
            "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
        },
        method=method,
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw) if raw else {}
            except Exception:
                return resp.status, raw
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.reason}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"خطای شبکه/پروکسی: {e.reason}") from e
    except socket.timeout:
        raise RuntimeError("تایم‌اوت اتصال")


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


def turkmen_to_natural_phonetics(text: str) -> str:
    out = []
    for ch in text:
        if ch == "Ý":
            out.append("Y")
        elif ch == "ý":
            out.append("y")
        elif ch == "Ä":
            out.append("E")
        elif ch == "ä":
            out.append("e")
        elif ch == "Ň":
            out.append("N")
        elif ch == "ň":
            out.append("ng")
        elif ch == "Ž":
            out.append("J")
        elif ch == "ž":
            out.append("j")
        elif ch == "W":
            out.append("V")
        elif ch == "w":
            out.append("v")
        elif ch == "Y":
            out.append("I")
        elif ch == "y":
            out.append("ı")
        else:
            out.append(ch)
    return "".join(out)


def free_transcribe(cfg: dict, wav_bytes: bytes, source_lang: str) -> str:
    if sr is None:
        raise RuntimeError("کتابخانه SpeechRecognition نصب نیست؛ requirements.txt را بررسی کن.")

    tmp_wav = os.path.join(tempfile.gettempdir(), f"vb_stt_{uuid.uuid4().hex[:8]}.wav")
    try:
        with open(tmp_wav, "wb") as f:
            f.write(wav_bytes)

        recognizer = sr.Recognizer()
        recognizer.operation_timeout = 15
        with sr.AudioFile(tmp_wav) as source:
            audio = recognizer.record(source)

        if source_lang == "fa":
            langs = ["fa-IR"]
        else:
            langs = ["tk-TM", "tr-TR", "az-AZ"]

        last_err = None
        for lang in langs:
            try:
                text = recognizer.recognize_google(audio, language=lang)
                text = (text or "").strip()
                if text:
                    return text
            except Exception as e:
                last_err = e
        raise RuntimeError(f"تشخیص صدا انجام نشد: {last_err}")
    finally:
        try:
            os.remove(tmp_wav)
        except Exception:
            pass


def free_translate_text(cfg: dict, text: str, direction: str) -> str:
    sl, tl = ("tk", "fa") if direction == "tk_to_fa" else ("fa", "tk")

    try:
        q = urllib.parse.quote(text)
        url = (
            f"https://translate.googleapis.com/translate_a/single"
            f"?client=gtx&sl={sl}&tl={tl}&dt=t&q={q}"
        )
        _, data = http_request("GET", url, cfg, timeout=15)
        segments = data[0] if isinstance(data, list) and data else []
        out = "".join(
            seg[0] for seg in segments if isinstance(seg, list) and seg and isinstance(seg[0], str)
        ).strip()
        if out:
            return out
    except Exception as e:
        log_exception("free_translate_google_failed", e)

    try:
        q = urllib.parse.quote(text)
        url = f"https://api.mymemory.translated.net/get?q={q}&langpair={sl}|{tl}"
        _, data = http_request("GET", url, cfg, timeout=15)
        if isinstance(data, dict):
            out = ((data.get("responseData") or {}).get("translatedText") or "").strip()
            if out:
                return out
    except Exception as e:
        log_exception("free_translate_mymemory_failed", e)

    raise RuntimeError("ترجمه رایگان در دسترس نیست (اتصال اینترنت را بررسی کن).")


class AudioPlayer:
    def __init__(self):
        self._lock = threading.Lock()

    def play_samples(self, samples: np.ndarray, samplerate: int):
        if samples is None or samples.size == 0:
            return
        with self._lock:
            try:
                sd.play(samples, samplerate=samplerate, device=None, blocking=True)
            except Exception as e:
                log_exception("AudioPlayer.play_samples", e)
                try:
                    time.sleep(0.1)
                    sd.play(samples, samplerate=samplerate, device=None, blocking=True)
                except Exception as e2:
                    log_exception("AudioPlayer.play_samples_retry", e2)


class VoiceBridgeEngine:
    def __init__(self):
        self.cfg = load_config()
        self.player = AudioPlayer()
        self.events = queue.Queue()

        self.live_mode = None
        self.rec_stream = None
        self._active_input_sr = 48000
        self._paused_for_tts = False

        self._pre_roll = deque(maxlen=12)
        self._utterance_frames = []
        self._is_speaking = False
        self._silence_started_at = None
        self._speech_started_at = None

        self._seg_queue = queue.Queue()
        self._worker_thread = threading.Thread(target=self._segment_worker, daemon=True)
        self._worker_thread.start()

    def emit(self, kind: str, payload):
        self.events.put({"kind": kind, "payload": payload, "ts": time.time()})

    def drain_events(self) -> list[dict]:
        items = []
        while len(items) < 60:
            try:
                items.append(self.events.get_nowait())
            except queue.Empty:
                break
        return items

    def get_initial_state(self) -> dict:
        return {
            "cfg": self.cfg,
            "edge_voices": EDGE_TTS_VOICES,
            "live_mode": self.live_mode,
        }

    def update_config(self, new_cfg: dict) -> dict:
        for k, v in new_cfg.items():
            if k in self.cfg:
                self.cfg[k] = v
        try:
            self.cfg["silence_hang"] = max(0.5, min(3.0, float(self.cfg.get("silence_hang", 1.35))))
        except Exception:
            self.cfg["silence_hang"] = 1.35
        try:
            self.cfg["max_utterance_sec"] = max(6.0, min(35.0, float(self.cfg.get("max_utterance_sec", 18.0))))
        except Exception:
            self.cfg["max_utterance_sec"] = 18.0
        save_config(self.cfg)
        self.emit("status", {"text": "✓ تنظیمات ذخیره شد"})
        return {"ok": True, "cfg": self.cfg}

    def _open_input_stream(self, mode: str):
        self._close_input_stream()
        native_sr = get_default_input_samplerate()
        self._active_input_sr = native_sr

        rms_thresh = float(self.cfg.get("silence_threshold", 0.004))
        hang_sec = float(self.cfg.get("silence_hang", 1.35))
        max_sec = float(self.cfg.get("max_utterance_sec", 18.0))

        self._pre_roll.clear()
        self._utterance_frames = []
        self._is_speaking = False
        self._silence_started_at = None
        self._speech_started_at = None

        def _cb(indata, frames, time_info, status):
            if self.live_mode != mode or self._paused_for_tts:
                return
            frame_copy = np.array(indata, dtype=np.float32, copy=True)
            rms = float(np.sqrt(np.mean(np.square(frame_copy)) + 1e-12))
            pct = min(100, int(rms * 900))
            self.emit("level", pct)

            now = time.time()
            if not self._is_speaking:
                self._pre_roll.append(frame_copy)
                if rms >= rms_thresh:
                    self._is_speaking = True
                    self._speech_started_at = now
                    self._silence_started_at = None
                    self._utterance_frames = list(self._pre_roll)
                    self._pre_roll.clear()
            else:
                self._utterance_frames.append(frame_copy)
                speech_len = now - (self._speech_started_at or now)

                if rms >= rms_thresh:
                    self._silence_started_at = None
                else:
                    if self._silence_started_at is None:
                        self._silence_started_at = now

                ended_by_silence = (
                    self._silence_started_at is not None
                    and (now - self._silence_started_at >= hang_sec)
                )
                ended_by_max = speech_len >= max_sec

                if ended_by_silence or ended_by_max:
                    chunk = self._utterance_frames
                    self._utterance_frames = []
                    self._is_speaking = False
                    self._silence_started_at = None
                    self._speech_started_at = None
                    if speech_len >= 0.35 and chunk:
                        self._seg_queue.put((mode, chunk, native_sr))

        blocksize = max(512, int(native_sr * 0.05))
        stream = sd.InputStream(
            samplerate=native_sr,
            channels=1,
            dtype="float32",
            device=None,
            blocksize=blocksize,
            callback=_cb,
        )
        stream.start()
        return stream, f"System Default ({native_sr} Hz)"

    def _close_input_stream(self):
        try:
            if self.rec_stream:
                self.rec_stream.stop()
                self.rec_stream.close()
        except Exception:
            pass
        self.rec_stream = None

    def toggle_live(self, mode: str) -> dict:
        if self.live_mode == mode:
            return self.stop_live()
        if self.live_mode is not None:
            self.stop_live()
        return self.start_live(mode)

    def start_live(self, mode: str) -> dict:
        self.live_mode = mode
        self._paused_for_tts = False
        try:
            self.rec_stream, active_mic = self._open_input_stream(mode)
            self.emit("live_state", {"mode": mode, "mic": active_mic})
            return {"ok": True, "mode": mode, "mic": active_mic}
        except Exception as e:
            log_exception("start_live", e)
            self.stop_live()
            self.emit("error", f"میکروفون پیش‌فرض باز نشد: {e}")
            return {"ok": False, "error": str(e)}

    def stop_live(self) -> dict:
        if self._is_speaking and len(self._utterance_frames) >= 7 and self.live_mode:
            self._seg_queue.put((self.live_mode, list(self._utterance_frames), self._active_input_sr))
        self.live_mode = None
        self._utterance_frames = []
        self._is_speaking = False
        self._paused_for_tts = False
        self._close_input_stream()
        self.emit("live_state", {"mode": None, "mic": ""})
        self.emit("level", 0)
        return {"ok": True, "mode": None}

    def _segment_worker(self):
        while True:
            item = self._seg_queue.get()
            try:
                if not item:
                    continue
                mode, frames, native_sr = item
                audio = np.concatenate(frames, axis=0).reshape(-1)
                audio_16k = resample_audio(audio, int(native_sr), 16000)
                wav_bytes = numpy_to_wav_bytes(audio_16k, 16000)

                src_lang = "tk" if mode == "tk_to_fa" else "fa"
                src_text = free_transcribe(self.cfg, wav_bytes, src_lang)
                tr_text = free_translate_text(self.cfg, src_text, mode)

                if mode == "tk_to_fa":
                    self.emit("tk_sub", {"source": src_text, "translated": tr_text, "engine": "Free"})
                    if bool(self.cfg.get("play_fa_tts", True)) and tr_text.strip():
                        self._speak_persian(tr_text)
                else:
                    self.emit("fa_tk_line", {"source": src_text, "translated": tr_text, "engine": "Free"})
                    if tr_text.strip():
                        self._speak_turkmen(tr_text)
            except Exception as e:
                log_exception("_segment_worker", e)
                self.emit("error", str(e))
            finally:
                self._seg_queue.task_done()

    def send_quick_text(self, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            return {"ok": False}

        def _worker():
            try:
                tk_text = free_translate_text(self.cfg, text, "fa_to_tk")
                self.emit("fa_tk_line", {"source": text, "translated": tk_text, "engine": "Free"})
                self._speak_turkmen(tk_text)
            except Exception as e:
                log_exception("send_quick_text", e)
                self.emit("error", str(e))

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def replay_turkmen(self, tk_text: str) -> dict:
        tk_text = (tk_text or "").strip()
        if not tk_text:
            return {"ok": False}
        threading.Thread(target=self._speak_turkmen, args=(tk_text,), daemon=True).start()
        return {"ok": True}

    def _edge_tts_to_audio(self, text: str, voice: str, rate: str) -> tuple[np.ndarray, int] | None:
        if edge_tts is None or sf is None:
            return None
        try:
            tmp_mp3 = os.path.join(tempfile.gettempdir(), f"vb_tts_{uuid.uuid4().hex[:8]}.mp3")

            async def _synth():
                comm = edge_tts.Communicate(text, voice, rate=rate)
                await comm.save(tmp_mp3)

            asyncio.run(_synth())
            data, sr_val = sf.read(tmp_mp3, dtype="float32")
            try:
                os.remove(tmp_mp3)
            except Exception:
                pass
            return data, int(sr_val)
        except Exception as e:
            log_exception("edge_tts_synth", e)
            return None

    def _speak_turkmen(self, turkmen_text: str):
        pause_mic = bool(self.cfg.get("pause_mic_during_tts", False))
        if pause_mic:
            self._paused_for_tts = True
        try:
            voice = (self.cfg.get("edge_voice") or "tr-TR-EmelNeural").strip()
            rate = (self.cfg.get("tts_rate") or "+0%").strip()
            phonetic_text = turkmen_to_natural_phonetics(turkmen_text)

            audio = self._edge_tts_to_audio(phonetic_text, voice, rate)
            if audio is not None:
                samples, sr_val = audio
                self.player.play_samples(samples, sr_val)
                return

            if pyttsx3 is not None:
                engine = pyttsx3.init()
                engine.setProperty("rate", 160)
                engine.say(turkmen_text)
                engine.runAndWait()
                engine.stop()
        finally:
            if pause_mic:
                time.sleep(0.15)
                self._paused_for_tts = False

    def _speak_persian(self, fa_text: str):
        pause_mic = bool(self.cfg.get("pause_mic_during_tts", False))
        if pause_mic:
            self._paused_for_tts = True
        try:
            rate = (self.cfg.get("tts_rate") or "+0%").strip()
            for voice in PERSIAN_VOICES:
                audio = self._edge_tts_to_audio(fa_text, voice, rate)
                if audio is not None:
                    samples, sr_val = audio
                    self.player.play_samples(samples, sr_val)
                    return
            if pyttsx3 is not None:
                engine = pyttsx3.init()
                engine.setProperty("rate", 160)
                engine.say(fa_text)
                engine.runAndWait()
                engine.stop()
        finally:
            if pause_mic:
                time.sleep(0.15)
                self._paused_for_tts = False

    def test_connection(self) -> dict:
        results = ["✅ موتور رایگان بدون کلید فعال است"]
        cfg_snapshot = dict(self.cfg)

        def _check_google():
            _, data = http_request(
                "GET",
                "https://translate.googleapis.com/translate_a/single?client=gtx&sl=fa&tl=tk&dt=t&q=سلام",
                cfg_snapshot,
                timeout=10,
            )
            if isinstance(data, list) and data:
                return "✅ Google Translate متصل است"
            return "⚠️ پاسخ غیرمنتظره از سرویس ترجمه"

        def _check_edge():
            if edge_tts is None:
                return "❌ کتابخانه edge-tts نصب نیست"
            audio = self._edge_tts_to_audio("Salam", "tr-TR-EmelNeural", "+0%")
            if audio is not None:
                return "✅ Edge TTS (گوینده ترکمنی) آماده است"
            return "❌ Edge TTS وصل نشد (اینترنت/پروکسی را بررسی کن)"

        def _check_sr():
            if sr is None:
                return "❌ SpeechRecognition نصب نیست"
            return "✅ SpeechRecognition نصب است (Google Speech)"

        ex = concurrent.futures.ThreadPoolExecutor(max_workers=3)
        try:
            f1 = ex.submit(_check_google)
            f2 = ex.submit(_check_edge)
            f3 = ex.submit(_check_sr)
            for f in (f1, f2, f3):
                try:
                    results.append(f.result(timeout=14))
                except Exception as e:
                    results.append(f"❌ خطا: {e}")
        finally:
            ex.shutdown(wait=False)

        return {"ok": True, "message": "\n".join(results)}


class JsApi:
    def __init__(self, engine: VoiceBridgeEngine):
        self.engine = engine

    def get_initial_state(self, *args, **kwargs):
        return self.engine.get_initial_state()

    def poll_events(self, *args, **kwargs):
        return self.engine.drain_events()

    def toggle_live(self, mode="tk_to_fa", *args, **kwargs):
        if isinstance(mode, dict):
            mode = mode.get("mode", "tk_to_fa")
        return self.engine.toggle_live(str(mode))

    def update_config(self, cfg=None, *args, **kwargs):
        if not isinstance(cfg, dict):
            cfg = {}
        return self.engine.update_config(cfg)

    def send_quick_text(self, text="", *args, **kwargs):
        if isinstance(text, dict):
            text = text.get("text", "")
        return self.engine.send_quick_text(str(text or ""))

    def replay_turkmen(self, text="", *args, **kwargs):
        if isinstance(text, dict):
            text = text.get("text", "")
        return self.engine.replay_turkmen(str(text or ""))

    def test_connection(self, *args, **kwargs):
        return self.engine.test_connection()

    def quit(self, *args, **kwargs):
        threading.Thread(target=lambda: (time.sleep(0.2), os._exit(0)), daemon=True).start()
        return {"ok": True}


def start_fallback_server(engine: VoiceBridgeEngine, web_dir: Path) -> int:
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(web_dir), **kwargs)

        def log_message(self, format, *args):
            pass

        def _send_json(self, obj, code=200):
            raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path == "/api/state":
                return self._send_json(engine.get_initial_state())
            if self.path == "/api/events":
                return self._send_json(engine.drain_events())
            if self.path == "/api/test":
                return self._send_json(engine.test_connection())
            return super().do_GET()

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode("utf-8", errors="replace") if length else "{}"
            try:
                payload = json.loads(body) if body else {}
            except Exception:
                payload = {}
            if self.path == "/api/toggle":
                return self._send_json(engine.toggle_live(payload.get("mode", "tk_to_fa")))
            if self.path == "/api/config":
                return self._send_json(engine.update_config(payload))
            if self.path == "/api/quick_text":
                return self._send_json(engine.send_quick_text(payload.get("text", "")))
            if self.path == "/api/replay":
                return self._send_json(engine.replay_turkmen(payload.get("text", "")))
            if self.path == "/api/quit":
                self._send_json({"ok": True})
                threading.Thread(target=lambda: (time.sleep(0.2), os._exit(0)), daemon=True).start()
                return
            return self._send_json({"error": "Not found"}, code=404)

    class ThreadedTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True

    server = ThreadedTCPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return port


def _create_window(api: JsApi, index_file: Path):
    window = webview.create_window(
        APP_TITLE,
        url=index_file.as_uri(),
        js_api=api,
        width=1080,
        height=660,
        min_size=(760, 480),
        resizable=True,
        maximizable=True,
        minimizable=True,
        background_color="#060a16",
    )
    window.events.closed += lambda: api.engine.stop_live()
    return window


def _run_app() -> int:
    log_debug("=" * 60)
    log_debug(f"App starting • Python {sys.version.split()[0]} • frozen={getattr(sys, 'frozen', False)}")

    engine = VoiceBridgeEngine()
    web_dir = find_web_dir()

    if web_dir is None:
        show_error_dialog(
            "VoiceBridge - فایل‌ها پیدا نشد",
            f"فایل index.html پیدا نشد.\nلاگ: {DEBUG_LOG_PATH}",
        )
        return 1

    index_file = web_dir / "index.html"

    if webview is not None:
        api = JsApi(engine)

        # تلاش ۱: WebView2 / EdgeChromium (پنجره‌ی مدرن ویندوز)
        try:
            _create_window(api, index_file)
            log_debug("pywebview: starting with edgechromium...")
            webview.start(gui="edgechromium", debug=False)
            return 0
        except Exception as e:
            log_exception("pywebview_edgechromium", e)

        # تلاش ۲: بک‌اند پیش‌فرض pywebview
        try:
            _create_window(api, index_file)
            log_debug("pywebview: starting with default gui...")
            webview.start(debug=False)
            return 0
        except Exception as e:
            log_exception("pywebview_default", e)

    # تلاش ۳: مرورگر سیستمی (فقط در صورت شکست کامل pywebview)
    log_debug("falling back to browser HTTP server")
    try:
        port = start_fallback_server(engine, web_dir)
        url = f"http://127.0.0.1:{port}/index.html"
        webbrowser.open(url)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        engine.stop_live()
        return 0
    except Exception as e:
        log_exception("fallback_server", e)
        show_error_dialog(
            "VoiceBridge - خطا",
            f"اجرای برنامه با خطا مواجه شد:\n{e}\n\nلاگ: {DEBUG_LOG_PATH}",
        )
        return 1


def main():
    try:
        code = _run_app()
        sys.exit(code)
    except SystemExit:
        raise
    except Exception as e:
        log_exception("main", e)
        show_error_dialog(
            "VoiceBridge - خطای غیرمنتظره",
            f"{e}\n\nلاگ: {DEBUG_LOG_PATH}",
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
