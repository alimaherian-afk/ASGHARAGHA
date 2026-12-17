import asyncio
import base64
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
import zipfile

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
    from freetrans import SyncTranslator as FreeTranslator
    HAS_FREETRANS = True
except Exception:
    HAS_FREETRANS = False

try:
    import vosk
    HAS_VOSK = True
except Exception:
    HAS_VOSK = False


APP_TITLE = "VoiceBridge Studio Pro — مترجم هم‌زمان صوتی ترکمنی ↔ فارسی"
CONFIG_PATH = Path.home() / ".voicebridge_studio_pro.json"
DEBUG_LOG_PATH = Path.home() / ".voicebridge_studio_pro_debug.log"
MAX_LOG_BYTES = 2 * 1024 * 1024
MAX_HISTORY = 20
VOSK_MODEL_DIR = Path.home() / ".voicebridge_vosk_models"

try:
    socket.setdefaulttimeout(15)
except Exception:
    pass

# مدل‌های Gemini فقط برای TTS نگه داشته شدند (اختیاری)
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
GEMINI_TTS_VOICES = ["Zephyr", "Sulafat", "Vindemiatrix", "Aoede", "Kore"]

EDGE_TTS_VOICES = [
    {"id": "tr-TR-EmelNeural", "label": "Emel (زن - گرم و طبیعی)"},
    {"id": "tr-TR-AhmetNeural", "label": "Ahmet (مرد - طبیعی و رسا)"},
    {"id": "az-AZ-BanuNeural", "label": "Banu (زن - آذری/ترک)"},
    {"id": "az-AZ-BabekNeural", "label": "Babek (مرد - آذری/ترک)"},
    {"id": "fa-IR-DilaraNeural", "label": "دلارا (زن - فارسی)"},
    {"id": "fa-IR-FaridNeural", "label": "فرید (مرد - فارسی)"},
]

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

_SD_LOCK = threading.Lock()
_HOSTAPI_CACHE: dict[int, str] = {}

# ---------- Logging ----------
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


def rotate_log_if_needed() -> None:
    try:
        if DEBUG_LOG_PATH.exists() and DEBUG_LOG_PATH.stat().st_size > MAX_LOG_BYTES:
            old = DEBUG_LOG_PATH.with_suffix(".log.old")
            try:
                if old.exists():
                    old.unlink()
                DEBUG_LOG_PATH.rename(old)
            except Exception:
                DEBUG_LOG_PATH.write_text("", encoding="utf-8")
    except Exception:
        pass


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


# ---------- Config ----------
def load_config() -> dict:
    defaults = {
        "provider_mode": "free_ai",
        "api_key": "",
        "model": "gemini-2.5-flash",
        "tts_mode": "edge_first",
        "edge_voice": "tr-TR-EmelNeural",
        "tts_voice": "Zephyr",
        "tts_rate": "+0%",
        "proxy_url": "",
        "use_env_proxy": True,
        "mic_tk_device": "",
        "spk_tk_device": "",
        "mic_fa_device": "",
        "spk_fa_device": "",
        "sample_rate": 16000,
        "silence_threshold": 0.011,
        "silence_hang": 1.35,
        "max_utterance_sec": 18.0,
        "pause_mic_during_tts": False,
        "vosk_model_fa": "",
        "vosk_model_tr": "",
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
    try:
        tmp = CONFIG_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, CONFIG_PATH)
    except Exception as e:
        log_exception("save_config", e)


# ---------- Audio Devices ----------
def _hostapi_name(idx) -> str:
    if not isinstance(idx, int) or idx < 0:
        return ""
    if idx in _HOSTAPI_CACHE:
        return _HOSTAPI_CACHE[idx]
    try:
        name = str(sd.query_hostapis(idx).get("name", "")).strip()
    except Exception:
        name = ""
    _HOSTAPI_CACHE[idx] = name
    return name


def list_audio_devices():
    inputs = ["Default (سیستم)"]
    outputs = ["Default (سیستم)"]
    try:
        with _SD_LOCK:
            devs = sd.query_devices()
        for idx, d in enumerate(devs):
            name = str(d.get("name", f"Device {idx}")).strip()
            hostapi = _hostapi_name(d.get("hostapi", -1))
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


# ---------- Network ----------
def _has_socks_proxy() -> bool:
    try:
        proxies = urllib.request.getproxies()
    except Exception:
        return False
    for v in proxies.values():
        if isinstance(v, str) and v.strip().lower().startswith("socks"):
            return True
    return False


def build_opener(cfg: dict):
    proxy_url = (cfg.get("proxy_url") or "").strip()
    use_env = bool(cfg.get("use_env_proxy", True))

    if proxy_url:
        if proxy_url.lower().startswith("socks"):
            log_debug("SOCKS proxy_url unsupported in urllib; bypassing proxy")
            return urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if "://" not in proxy_url:
            proxy_url = "http://" + proxy_url
        handlers = {"http": proxy_url, "https": proxy_url}
        return urllib.request.build_opener(urllib.request.ProxyHandler(handlers))

    if use_env:
        if _has_socks_proxy():
            log_debug("SOCKS system/env proxy detected; bypassing to avoid urllib crash")
            return urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return urllib.request.build_opener(urllib.request.ProxyHandler())

    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_request(
    method: str,
    url: str,
    cfg: dict,
    data: bytes | None = None,
    headers: dict | None = None,
    timeout: int = 30,
):
    opener = build_opener(cfg)
    req_headers = {
        "User-Agent": BROWSER_USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url=url, data=data, headers=req_headers, method=method)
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
                if isinstance(err, dict):
                    detail = f"{err.get('status', err.get('type', ''))}: {err.get('message', '')}".strip(": ")
                else:
                    detail = str(err)
        except Exception:
            pass
        if len(detail) > 300:
            detail = detail[:300] + "..."
        log_debug(f"HTTPError {e.code} on {url}: {detail}")
        raise RuntimeError(f"HTTP {e.code}: {detail or e.reason}") from e
    except urllib.error.URLError as e:
        log_exception("http_request:URLError", e)
        raise RuntimeError(f"خطای شبکه/پروکسی: {e.reason}") from e
    except socket.timeout:
        raise RuntimeError("تایم‌اوت اتصال (شبکه/VPN/پروکسی بررسی شود)")


def http_json_request(
    method: str,
    url: str,
    cfg: dict,
    payload: dict | None = None,
    extra_headers: dict | None = None,
    timeout: int = 30,
):
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if extra_headers:
        headers.update(extra_headers)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    return http_request(method, url, cfg, data=data, headers=headers, timeout=timeout)


def encode_multipart_form(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    boundary = f"----VoiceBridgeBoundary{uuid.uuid4().hex}"
    chunks = []
    for k, v in fields.items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
        chunks.append(f"{v}\r\n".encode("utf-8"))
    for k, (filename, content, mime) in files.items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(
            f'Content-Disposition: form-data; name="{k}"; filename="{filename}"\r\n'.encode("utf-8")
        )
        chunks.append(f"Content-Type: {mime}\r\n\r\n".encode("utf-8"))
        chunks.append(content)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(chunks)
    return body, f"multipart/form-data; boundary={boundary}"


def numpy_to_wav_bytes(audio: np.ndarray, sample_rate: int) -> bytes:
    audio = np.nan_to_num(audio, nan=0.0, posinf=1.0, neginf=-1.0)
    clipped = np.clip(audio, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


# ---------- FREE AI TRANSLATION (No API Key) ----------
def translate_text_free(text: str, direction: str) -> str:
    """
    ترجمه رایگان و بدون کلید API.
    direction: "tk_to_fa" یا "fa_to_tk"
    """
    if direction == "tk_to_fa":
        target_lang = "fa"
        source_lang = "tk"
    else:
        target_lang = "tk"
        source_lang = "fa"

    # --- تلاش ۱: freetrans (Google Translate رایگان) ---
    if HAS_FREETRANS:
        try:
            with FreeTranslator() as translator:
                result = translator.translate(text, dest=target_lang)
                if result and getattr(result, "text", None):
                    return result.text
        except Exception as e:
            log_exception("freetrans", e)

    # --- تلاش ۲: MyMemory (رایگان، بدون کلید) ---
    try:
        params = urllib.parse.urlencode({
            "q": text,
            "langpair": f"{source_lang}|{target_lang}",
        })
        url = f"https://api.mymemory.translated.net/get?{params}"
        _, data = http_json_request("GET", url, {}, timeout=15)
        translated = (data.get("responseData") or {}).get("translatedText")
        if translated:
            return translated
    except Exception as e:
        log_exception("mymemory", e)

    # --- تلاش ۳: Google Translate (غیررسمی) ---
    try:
        params = urllib.parse.urlencode({
            "client": "gtx",
            "sl": source_lang,
            "tl": target_lang,
            "dt": "t",
            "q": text,
        })
        url = f"https://translate.googleapis.com/translate_a/single?{params}"
        _, data = http_json_request("GET", url, {}, timeout=15)
        # پاسخ یک لیست تودرتو است
        if isinstance(data, list) and data and isinstance(data[0], list):
            translated = "".join(part[0] for part in data[0] if isinstance(part, list) and part)
            if translated:
                return translated
    except Exception as e:
        log_exception("google_unofficial", e)

    raise RuntimeError("همه‌ی موتورهای ترجمه‌ی رایگان در دسترس نیستند. لطفاً اتصال اینترنت را بررسی کنید.")


# ---------- VOSK OFFLINE SPEECH RECOGNITION ----------
def _ensure_vosk_model(lang: str) -> str | None:
    """
    مدل Vosk را دانلود/بررسی می‌کند.
    lang: "fa" یا "tr"
    """
    if not HAS_VOSK:
        return None
    VOSK_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    model_dir = VOSK_MODEL_DIR / f"vosk-model-small-{lang}"
    if model_dir.exists() and any(model_dir.iterdir()):
        return str(model_dir)

    # مدل‌های کوچک Vosk
    model_urls = {
        "fa": "https://alphacephei.com/vosk/models/vosk-model-small-fa-0.5.zip",
        "tr": "https://alphacephei.com/vosk/models/vosk-model-small-tr-0.3.zip",
    }
    url = model_urls.get(lang)
    if not url:
        return None

    try:
        log_debug(f"Downloading Vosk model for {lang} from {url}")
        tmp_zip = VOSK_MODEL_DIR / f"vosk_{lang}.zip"
        urllib.request.urlretrieve(url, tmp_zip)
        with zipfile.ZipFile(tmp_zip, "r") as zf:
            zf.extractall(VOSK_MODEL_DIR)
        tmp_zip.unlink(missing_ok=True)
        if model_dir.exists():
            return str(model_dir)
    except Exception as e:
        log_exception(f"vosk_download_{lang}", e)
    return None


def vosk_transcribe(wav_bytes: bytes, lang: str) -> str:
    """
    تشخیص گفتار آفلاین با Vosk.
    lang: "fa" یا "tr"
    """
    if not HAS_VOSK:
        raise RuntimeError("Vosk نصب نیست. لطفاً requirements.txt را به‌روزرسانی کنید.")

    model_path = _ensure_vosk_model(lang)
    if not model_path:
        raise RuntimeError(f"مدل Vosk برای زبان {lang} پیدا نشد یا دانلود نشد.")

    try:
        model = vosk.Model(model_path)
        rec = vosk.KaldiRecognizer(model, 16000)
        rec.AcceptWaveform(wav_bytes)
        result = json.loads(rec.FinalResult())
        text = (result.get("text") or "").strip()
        if text:
            return text
        raise RuntimeError("متنی تشخیص داده نشد.")
    except Exception as e:
        log_exception(f"vosk_transcribe_{lang}", e)
        raise RuntimeError(f"خطا در تشخیص گفتار آفلاین: {e}") from e


# ---------- TTS ----------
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


def gemini_tts_pcm(cfg: dict, turkmen_text: str) -> tuple[np.ndarray, int]:
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("کلید Gemini API برای TTS تنظیم نشده است.")

    voice_name = (cfg.get("tts_voice") or "Zephyr").strip()
    tts_prompt = (
        "Read the following text naturally, clearly, and warmly with human emotion. "
        "Output speech only:\n"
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


class AudioPlayer:
    def __init__(self):
        self._lock = threading.Lock()

    @staticmethod
    def _resample(samples: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
        if sr_in == sr_out or len(samples) == 0:
            return samples
        n_out = max(1, int(round(len(samples) * sr_out / sr_in)))
        if samples.ndim == 1:
            x_old = np.linspace(0, 1, num=len(samples), endpoint=False)
            x_new = np.linspace(0, 1, num=n_out, endpoint=False)
            return np.interp(x_new, x_old, samples).astype(np.float32)
        cols = []
        x_old = np.linspace(0, 1, num=samples.shape[0], endpoint=False)
        x_new = np.linspace(0, 1, num=n_out, endpoint=False)
        for ch in range(samples.shape[1]):
            cols.append(np.interp(x_new, x_old, samples[:, ch]).astype(np.float32))
        return np.stack(cols, axis=1)

    def play_samples(self, samples: np.ndarray, samplerate: int, spk_label: str = ""):
        dev_idx = parse_device_index(spk_label)
        samples = np.asarray(samples, dtype=np.float32)
        if samples.ndim > 1:
            samples = samples.reshape(len(samples), -1)
        with self._lock:
            attempts = []
            if dev_idx is not None:
                attempts.append((dev_idx, samplerate))
            attempts.append((None, samplerate))
            attempts.append((None, 44100))
            for dev, sr in attempts:
                try:
                    sd.stop()
                    to_play = samples if sr == samplerate else self._resample(samples, samplerate, sr)
                    sd.play(to_play, samplerate=sr, device=dev, blocking=True)
                    return
                except Exception as e:
                    log_exception(f"AudioPlayer.play(dev={dev}, sr={sr})", e)
            log_debug("AudioPlayer: all playback attempts failed")


class VoiceBridgeEngine:
    def __init__(self):
        self.cfg = load_config()
        self.player = AudioPlayer()
        self.events = queue.Queue()

        self.live_mode = None
        self.rec_stream = None
        self.active_mic_label = ""
        self._active_sr = int(self.cfg.get("sample_rate", 16000))
        self._paused_for_tts = False

        self._utt_lock = threading.Lock()
        self._pre_roll = deque(maxlen=10)
        self._utterance_frames = []
        self._is_speaking = False
        self._silence_started_at = None
        self._speech_started_at = None

        self._history_tk_fa: list[str] = []
        self._history_fa_tk: list[str] = []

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
        inputs, outputs = list_audio_devices()
        return {
            "cfg": self.cfg,
            "inputs": inputs,
            "outputs": outputs,
            "groq_models": ["free_ai"],
            "gemini_models": ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"],
            "edge_voices": EDGE_TTS_VOICES,
            "gemini_voices": GEMINI_TTS_VOICES,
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
        self.emit("status", {"text": "✓ تنظیمات ذخیره شد", "engine": "free_ai"})
        return {"ok": True, "cfg": self.cfg}

    def _open_input_stream(self, mode: str):
        desired_sr = int(self.cfg.get("sample_rate", 16000))
        mic_label = self.cfg.get("mic_tk_device", "") if mode == "tk_to_fa" else self.cfg.get("mic_fa_device", "")
        dev_idx = parse_device_index(mic_label)
        rms_thresh = float(self.cfg.get("silence_threshold", 0.011))
        hang_sec = float(self.cfg.get("silence_hang", 1.35))
        max_sec = float(self.cfg.get("max_utterance_sec", 18.0))

        with self._utt_lock:
            self._pre_roll.clear()
            self._utterance_frames = []
            self._is_speaking = False
            self._silence_started_at = None
            self._speech_started_at = None

        def _cb(indata, frames, time_info, status):
            try:
                if self.live_mode != mode or self._paused_for_tts:
                    return
                frame_copy = indata.copy()
                rms = float(np.sqrt(np.mean(np.square(frame_copy))))
                pct = min(100, int(rms * 440))
                self.emit("level", pct)

                now = time.time()
                with self._utt_lock:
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
                                self._seg_queue.put((mode, chunk, self._active_sr))
            except Exception as e:
                log_exception("audio_callback", e)

        def _try_open(device, sr):
            bs = max(400, int(sr * 0.05))
            stream = sd.InputStream(
                samplerate=sr,
                channels=1,
                dtype="float32",
                device=device,
                blocksize=bs,
                callback=_cb,
            )
            stream.start()
            return stream, sr

        try:
            stream, sr_used = _try_open(dev_idx, desired_sr)
            return stream, (mic_label or "Default (سیستم)"), sr_used
        except Exception as e:
            log_exception(f"_open_input_stream(mode={mode}, dev={dev_idx})", e)

        try:
            stream, sr_used = _try_open(None, desired_sr)
            return stream, "Default (fallback)", sr_used
        except Exception as e:
            log_exception(f"_open_input_stream(default 16k fallback)", e)

        try:
            query_dev = dev_idx if dev_idx is not None else sd.default.device[0]
            info = sd.query_devices(query_dev)
            dev_sr = int(info.get("default_samplerate") or 48000)
        except Exception:
            dev_sr = 48000
        stream, sr_used = _try_open(None, dev_sr)
        return stream, f"Default (fallback {dev_sr}Hz)", sr_used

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
            self.rec_stream, active_mic, active_sr = self._open_input_stream(mode)
            self.active_mic_label = active_mic
            self._active_sr = active_sr
            self.emit("live_state", {"mode": mode, "mic": active_mic})
            return {"ok": True, "mode": mode, "mic": active_mic}
        except Exception as e:
            log_exception("start_live", e)
            self.stop_live()
            self.emit("error", f"میکروفون باز نشد: {e}")
            return {"ok": False, "error": str(e)}

    def stop_live(self) -> dict:
        with self._utt_lock:
            if self._is_speaking and len(self._utterance_frames) >= 7 and self.live_mode:
                self._seg_queue.put((self.live_mode, list(self._utterance_frames), self._active_sr))
            self._utterance_frames = []
            self._is_speaking = False
            self._silence_started_at = None
            self._speech_started_at = None
        self.live_mode = None
        self._paused_for_tts = False
        self._close_input_stream()
        self.emit("live_state", {"mode": None, "mic": ""})
        self.emit("level", 0)
        return {"ok": True, "mode": None}

    def _segment_worker(self):
        while True:
            try:
                mode, frames, sr = self._seg_queue.get()
            except Exception:
                continue
            try:
                if not mode or not frames:
                    continue
                audio = np.concatenate(frames, axis=0).reshape(-1)
                wav_bytes = numpy_to_wav_bytes(audio, sr)

                # --- تشخیص گفتار آفلاین با Vosk ---
                vosk_lang = "fa" if mode == "fa_to_tk" else "tr"
                src_text = vosk_transcribe(wav_bytes, vosk_lang)

                # --- ترجمه رایگان و بدون کلید ---
                tr_text = translate_text_free(src_text, mode)

                if mode == "tk_to_fa":
                    self.emit("tk_sub", {
                        "source": src_text,
                        "translated": tr_text,
                        "engine": "FreeAI",
                    })
                else:
                    self.emit("fa_tk_line", {
                        "source": src_text,
                        "translated": tr_text,
                        "engine": "FreeAI",
                    })
                    self._speak_turkmen(tr_text, mode="fa_to_tk")
            except Exception as e:
                log_exception("_segment_worker", e)
                self.emit("error", str(e))
            finally:
                try:
                    self._seg_queue.task_done()
                except Exception:
                    pass

    def send_quick_text(self, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            return {"ok": False}

        def _worker():
            try:
                tr_text = translate_text_free(text, "fa_to_tk")
                self.emit("fa_tk_line", {"source": text, "translated": tr_text, "engine": "FreeAI"})
                self._speak_turkmen(tr_text, mode="fa_to_tk")
            except Exception as e:
                log_exception("send_quick_text", e)
                self.emit("error", str(e))

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def replay_turkmen(self, tk_text: str) -> dict:
        tk_text = (tk_text or "").strip()
        if not tk_text:
            return {"ok": False}
        threading.Thread(target=self._speak_turkmen, args=(tk_text, "fa_to_tk"), daemon=True).start()
        return {"ok": True}

    def _speak_turkmen(self, turkmen_text: str, mode: str = "fa_to_tk"):
        spk_label = (
            self.cfg.get("spk_fa_device", "")
            if mode == "fa_to_tk"
            else self.cfg.get("spk_tk_device", "")
        )
        pause_mic = bool(self.cfg.get("pause_mic_during_tts", False))
        if pause_mic:
            self._paused_for_tts = True

        try:
            tts_mode = self.cfg.get("tts_mode", "edge_first")
            has_gemini = bool((self.cfg.get("api_key") or "").strip())

            if tts_mode == "gemini_first" and has_gemini:
                try:
                    samples, sr = gemini_tts_pcm(self.cfg, turkmen_text)
                    self.player.play_samples(samples, sr, spk_label)
                    return
                except Exception as e:
                    log_exception("gemini_tts_fallback_to_edge", e)

            if edge_tts is not None and sf is not None:
                try:
                    voice = (self.cfg.get("edge_voice") or "tr-TR-EmelNeural").strip()
                    rate = (self.cfg.get("tts_rate") or "+0%").strip()
                    phonetic_text = turkmen_to_natural_phonetics(turkmen_text)
                    tmp_mp3 = os.path.join(tempfile.gettempdir(), f"vb_tk_{uuid.uuid4().hex[:8]}.mp3")

                    async def _synth():
                        comm = edge_tts.Communicate(phonetic_text, voice, rate=rate)
                        await comm.save(tmp_mp3)

                    asyncio.run(_synth())
                    data, sr = sf.read(tmp_mp3, dtype="float32")
                    try:
                        os.remove(tmp_mp3)
                    except Exception:
                        pass
                    self.player.play_samples(data, sr, spk_label)
                    return
                except Exception as e:
                    log_exception("edge_tts_failed", e)

            if tts_mode == "edge_first" and has_gemini:
                try:
                    samples, sr = gemini_tts_pcm(self.cfg, turkmen_text)
                    self.player.play_samples(samples, sr, spk_label)
                    return
                except Exception as e:
                    log_exception("gemini_tts_secondary_failed", e)

            if pyttsx3 is not None:
                try:
                    engine = pyttsx3.init()
                    engine.setProperty("rate", 160)
                    engine.say(turkmen_text)
                    engine.runAndWait()
                    engine.stop()
                except Exception as e:
                    log_exception("pyttsx3_failed", e)
        finally:
            if pause_mic:
                time.sleep(0.15)
                self._paused_for_tts = False

    def test_connection(self) -> dict:
        results = []
        # تست freetrans
        if HAS_FREETRANS:
            try:
                with FreeTranslator() as translator:
                    res = translator.translate("سلام", dest="fa")
                    if res and getattr(res, "text", None):
                        results.append("✅ freetrans (Google Translate رایگان) متصل است")
                    else:
                        results.append("⚠️ freetrans پاسخ خالی داد")
            except Exception as e:
                results.append(f"❌ freetrans: {e}")
        else:
            results.append("⚠️ freetrans نصب نیست")

        # تست MyMemory
        try:
            params = urllib.parse.urlencode({"q": "hello", "langpair": "en|fa"})
            url = f"https://api.mymemory.translated.net/get?{params}"
            _, data = http_json_request("GET", url, {}, timeout=10)
            if (data.get("responseData") or {}).get("translatedText"):
                results.append("✅ MyMemory (رایگان) متصل است")
            else:
                results.append("⚠️ MyMemory پاسخ خالی داد")
        except Exception as e:
            results.append(f"❌ MyMemory: {e}")

        # تست Vosk
        if HAS_VOSK:
            results.append("✅ Vosk (تشخیص گفتار آفلاین) نصب است")
        else:
            results.append("⚠️ Vosk نصب نیست (تشخیص گفتار آفلاین کار نمی‌کند)")

        return {"ok": True, "message": "\n".join(results)}

    def fetch_gemini_models_list(self) -> dict:
        return {"ok": True, "models": ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"]}

    def refresh_devices(self) -> dict:
        inputs, outputs = list_audio_devices()
        return {"inputs": inputs, "outputs": outputs}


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

    def fetch_gemini_models(self, *args, **kwargs):
        return self.engine.fetch_gemini_models_list()

    def refresh_devices(self, *args, **kwargs):
        return self.engine.refresh_devices()

    def quit(self, *args, **kwargs):
        def _do():
            time.sleep(0.15)
            try:
                self.engine.stop_live()
            except Exception:
                pass
            try:
                sd.stop()
            except Exception:
                pass
            os._exit(0)
        threading.Thread(target=_do, daemon=True).start()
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
            if self.path == "/api/devices":
                return self._send_json(engine.refresh_devices())
            if self.path == "/api/test":
                return self._send_json(engine.test_connection())
            if self.path == "/api/gemini_models":
                return self._send_json(engine.fetch_gemini_models_list())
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
                def _bye():
                    time.sleep(0.15)
                    try:
                        engine.stop_live()
                    except Exception:
                        pass
                    os._exit(0)
                threading.Thread(target=_bye, daemon=True).start()
                return
            return self._send_json({"error": "Not found"}, code=404)

    class ThreadedTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
        daemon_threads = True

    server = ThreadedTCPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return port


def _run_app() -> int:
    rotate_log_if_needed()
    log_debug("=" * 60)
    log_debug(f"App starting • Python {sys.version.split()[0]} • frozen={getattr(sys, 'frozen', False)}")

    engine = VoiceBridgeEngine()
    web_dir = find_web_dir()

    if web_dir is None:
        msg = (
            "فایل‌های رابط کاربری (index.html) پیدا نشد.\n\n"
            f"لاگ: {DEBUG_LOG_PATH}"
        )
        log_debug("web_dir NOT FOUND — aborting")
        show_error_dialog("VoiceBridge - فایل‌ها پیدا نشد", msg)
        return 1

    index_file = web_dir / "index.html"

    if webview is not None:
        try:
            api = JsApi(engine)
            window = webview.create_window(
                APP_TITLE,
                url=index_file.as_uri(),
                js_api=api,
                width=1300,
                height=880,
                min_size=(1024, 720),
                background_color="#060a16",
            )
            window.events.closed += lambda: engine.stop_live()
            webview.start(debug=False)
            return 0
        except Exception as e:
            log_exception("pywebview_start", e)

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
            f"اجرای برنامه با خطا مواجه شد:\n{e}\n\nلاگ: {DEBUG_LOG_PATH}"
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
            f"برنامه با خطای غیرمنتظره بسته شد:\n{e}\n\nلاگ کامل:\n{DEBUG_LOG_PATH}"
        )
        sys.exit(1)


if __name__ == "__main__":
    main()