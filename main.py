import asyncio
import base64
from collections import deque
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
    import soundfile as sf
except Exception:
    sf = None

VOSK_IMPORT_ERR = ""
try:
    import vosk
    HAS_VOSK = True
except Exception as e:
    HAS_VOSK = False
    VOSK_IMPORT_ERR = repr(e)


APP_TITLE = "VoiceBridge Studio Pro — مترجم هم‌زمان صوتی ترکمنی ↔ فارسی"
CONFIG_PATH = Path.home() / ".voicebridge_studio_pro.json"
DEBUG_LOG_PATH = Path.home() / ".voicebridge_studio_pro_debug.log"
VOSK_MODEL_DIR = Path.home() / ".voicebridge_vosk_models"
MAX_LOG_BYTES = 2 * 1024 * 1024

try:
    socket.setdefaulttimeout(15)
except Exception:
    pass

AI_VOICES = [
    {"id": "nova", "label": "نوا (زن - آهنگین، گرم و احساسی)"},
    {"id": "shimmer", "label": "شیمر (زن - نرم و موزیکال)"},
    {"id": "onyx", "label": "اونیکس (مرد - بم و سینمایی)"},
    {"id": "echo", "label": "اکو (مرد - گرم و طبیعی)"},
    {"id": "fable", "label": "فیبل (راوی - داستانی و آهنگین)"},
]

EDGE_TTS_VOICES = [
    {"id": "tr-TR-EmelNeural", "label": "Emel (زن - عصبی، گرم و آهنگین)"},
    {"id": "tr-TR-AhmetNeural", "label": "Ahmet (مرد - عصبی، رسا و طبیعی)"},
    {"id": "az-AZ-BanuNeural", "label": "Banu (زن - آذری/ترک)"},
    {"id": "az-AZ-BabekNeural", "label": "Babek (مرد - آذری/ترک)"},
    {"id": "fa-IR-DilaraNeural", "label": "دلارا (زن فارسی - عصبی)"},
    {"id": "fa-IR-FaridNeural", "label": "فرید (مرد فارسی - عصبی)"},
]

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

_SD_LOCK = threading.Lock()
_HOSTAPI_CACHE: dict[int, str] = {}


def log_debug(msg: str) -> None:
    try:
        with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def log_exception(context: str, exc: BaseException) -> None:
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log_debug(f"EXCEPTION in {context}: {exc!r}\n{tb}")


def rotate_log_if_needed() -> None:
    try:
        if DEBUG_LOG_PATH.exists() and DEBUG_LOG_PATH.stat().st_size > MAX_LOG_BYTES:
            old = DEBUG_LOG_PATH.with_suffix(".log.old")
            if old.exists():
                old.unlink()
            DEBUG_LOG_PATH.rename(old)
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
        key = str(r)
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out


def find_web_dir() -> Path | None:
    for root in _candidate_roots():
        for sub in ("web", "."):
            d = root / sub
            if (d / "index.html").is_file():
                return d
    return None


def load_config() -> dict:
    defaults = {
        "provider_mode": "free_ai",
        "ai_voice": "nova",
        "edge_voice": "tr-TR-EmelNeural",
        "tts_rate": "-5%",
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


def _has_socks_proxy() -> bool:
    try:
        proxies = urllib.request.getproxies()
    except Exception:
        return False
    return any(isinstance(v, str) and v.lower().startswith("socks") for v in proxies.values())


def build_opener(cfg: dict):
    proxy_url = (cfg.get("proxy_url") or "").strip()
    use_env = bool(cfg.get("use_env_proxy", True))
    if proxy_url:
        if proxy_url.lower().startswith("socks"):
            return urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if "://" not in proxy_url:
            proxy_url = "http://" + proxy_url
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url})
        )
    if use_env:
        if _has_socks_proxy():
            return urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return urllib.request.build_opener(urllib.request.ProxyHandler())
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_raw(method: str, url: str, cfg: dict, data: bytes | None = None, headers: dict | None = None, timeout: int = 30):
    opener = build_opener(cfg)
    req_headers = {
        "User-Agent": BROWSER_USER_AGENT,
        "Accept": "*/*",
        "Accept-Language": "fa-IR,fa;q=0.9,en;q=0.8",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url=url, data=data, headers=req_headers, method=method)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {e.code}: {body or e.reason}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"خطای شبکه: {e.reason}") from e
    except socket.timeout:
        raise RuntimeError("تایم‌اوت اتصال")


def http_json(method: str, url: str, cfg: dict, payload: dict | None = None, timeout: int = 30):
    headers = {"Content-Type": "application/json; charset=utf-8", "Accept": "application/json"}
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    _, raw, _ = http_raw(method, url, cfg, data=data, headers=headers, timeout=timeout)
    txt = raw.decode("utf-8", errors="replace")
    return json.loads(txt) if txt else {}


def resample_array(audio: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or len(audio) == 0:
        return audio
    n_out = max(1, int(round(len(audio) * sr_out / sr_in)))
    x_old = np.linspace(0, 1, num=len(audio), endpoint=False)
    x_new = np.linspace(0, 1, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, audio).astype(np.float32)


def _ensure_vosk_model(lang: str) -> str | None:
    if not HAS_VOSK:
        return None
    VOSK_MODEL_DIR.mkdir(parents=True, exist_ok=True)
    specs = {
        "fa": ("vosk-model-small-fa-0.5.zip", "vosk-model-small-fa-0.5"),
        "tr": ("vosk-model-small-tr-0.3.zip", "vosk-model-small-tr-0.3"),
    }
    zip_name, folder_name = specs.get(lang, ("", ""))
    if not zip_name:
        return None
    model_dir = VOSK_MODEL_DIR / folder_name
    if model_dir.exists() and any(model_dir.iterdir()):
        return str(model_dir)

    # maybe already extracted with different suffix
    for cand in VOSK_MODEL_DIR.glob(f"vosk-model-small-{lang}*"):
        if cand.is_dir() and any(cand.iterdir()):
            return str(cand)

    url = f"https://alphacephei.com/vosk/models/{zip_name}"
    try:
        log_debug(f"Downloading Vosk {lang}: {url}")
        tmp_zip = VOSK_MODEL_DIR / f"tmp_{uuid.uuid4().hex[:6]}_{zip_name}"
        req = urllib.request.Request(url, headers={"User-Agent": BROWSER_USER_AGENT})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp_zip, "wb") as f:
            f.write(r.read())
        with zipfile.ZipFile(tmp_zip, "r") as zf:
            zf.extractall(VOSK_MODEL_DIR)
        tmp_zip.unlink(missing_ok=True)
        if model_dir.exists():
            return str(model_dir)
        for cand in VOSK_MODEL_DIR.glob(f"vosk-model-small-{lang}*"):
            if cand.is_dir():
                return str(cand)
    except Exception as e:
        log_exception(f"vosk_download_{lang}", e)
    return None


def vosk_transcribe_pcm(audio: np.ndarray, sample_rate: int, lang: str) -> str:
    if not HAS_VOSK:
        raise RuntimeError(f"کتابخانه Vosk نصب نیست ({VOSK_IMPORT_ERR})")
    model_path = _ensure_vosk_model(lang)
    if not model_path:
        raise RuntimeError(f"مدل آفلاین {lang} دانلود نشد (اینترنت/فیلتر بررسی شود).")
    audio_16k = resample_array(audio, sample_rate, 16000)
    pcm = (np.clip(audio_16k, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
    model = vosk.Model(model_path)
    rec = vosk.KaldiRecognizer(model, 16000)
    rec.AcceptWaveform(pcm)
    result = json.loads(rec.FinalResult())
    text = (result.get("text") or "").strip()
    if not text:
        raise RuntimeError("صدایی تشخیص داده نشد.")
    return text


def translate_text_free(text: str, direction: str, cfg: dict) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    if direction == "tk_to_fa":
        sl, tl = "tk", "fa"
        sys_prompt = (
            "You are a warm, expressive simultaneous interpreter from Turkmen to spoken Persian. "
            "Translate naturally with emotion and conversational warmth. Output ONLY the Persian translation."
        )
    else:
        sl, tl = "fa", "tk"
        sys_prompt = (
            "You are a warm, expressive simultaneous interpreter from Persian to spoken Turkmen "
            "(Latin Turkmen orthography: ä, ö, ü, ý, ž, ş, ç, ň). "
            "Preserve emotion and warmth. Output ONLY the Turkmen translation."
        )

    # 1) Pollinations AI
    try:
        payload = {
            "model": "openai",
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": text},
            ],
            "temperature": 0.3,
        }
        data = http_json("POST", "https://text.pollinations.ai/openai", cfg, payload=payload, timeout=25)
        out = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "").strip()
        if out:
            return out
    except Exception as e:
        log_exception("pollinations_translate", e)

    # 2) Google Translate unofficial
    try:
        q = urllib.parse.urlencode({"client": "gtx", "sl": sl, "tl": tl, "dt": "t", "q": text})
        data = http_json("GET", f"https://translate.googleapis.com/translate_a/single?{q}", cfg, timeout=15)
        if isinstance(data, list) and data and isinstance(data[0], list):
            out = "".join(p[0] for p in data[0] if isinstance(p, list) and p)
            if out:
                return out
    except Exception as e:
        log_exception("google_translate", e)

    # 3) MyMemory
    try:
        q = urllib.parse.urlencode({"q": text, "langpair": f"{sl}|{tl}"})
        data = http_json("GET", f"https://api.mymemory.translated.net/get?{q}", cfg, timeout=15)
        out = (data.get("responseData") or {}).get("translatedText")
        if out:
            return out
    except Exception as e:
        log_exception("mymemory_translate", e)

    raise RuntimeError("ترجمه رایگان در دسترس نیست؛ اتصال اینترنت را بررسی کنید.")


def turkmen_to_natural_phonetics(text: str) -> str:
    table = {
        "Ý": "Y", "ý": "y", "Ä": "E", "ä": "e",
        "Ň": "N", "ň": "ng", "Ž": "J", "ž": "j",
        "W": "V", "w": "v", "Y": "I", "y": "ı",
        "ş": "sh", "Ş": "Sh", "ç": "ch", "Ç": "Ch",
        "ö": "ö", "Ö": "Ö", "ü": "ü", "Ü": "Ü",
    }
    return "".join(table.get(ch, ch) for ch in text)


def edge_tts_pcm(text: str, voice: str, rate: str = "-5%") -> tuple[np.ndarray, int]:
    if edge_tts is None or sf is None:
        raise RuntimeError("Edge TTS یا soundfile در دسترس نیست.")
    phonetic = turkmen_to_natural_phonetics(text)
    tmp_mp3 = os.path.join(tempfile.gettempdir(), f"vb_edge_{uuid.uuid4().hex[:8]}.mp3")

    async def _synth():
        comm = edge_tts.Communicate(phonetic, voice, rate=rate)
        await comm.save(tmp_mp3)

    asyncio.run(_synth())
    data, sr = sf.read(tmp_mp3, dtype="float32")
    try:
        os.remove(tmp_mp3)
    except Exception:
        pass
    if data.size == 0:
        raise RuntimeError("صدای Edge خالی بود.")
    return data, sr


def google_tts_pcm(text: str, target_lang: str = "tr") -> tuple[np.ndarray, int]:
    """TTS رایگان گوگل بدون محدودیت ۴۵ ثانیه، مناسب ایران"""
    if sf is None:
        raise RuntimeError("soundfile نصب نیست.")
    chunks = [text[i:i + 180] for i in range(0, len(text), 180)] or [text]
    all_audio = []
    sr_out = 24000
    for ch in chunks:
        q = urllib.parse.urlencode({
            "ie": "UTF-8",
            "client": "tw-ob",
            "tl": target_lang,
            "q": ch,
        })
        url = f"https://translate.google.com/translate_tts?{q}"
        _, raw, _ = http_raw("GET", url, {}, timeout=20)
        if not raw or len(raw) < 200:
            continue
        data, sr = sf.read(io.BytesIO(raw), dtype="float32")
        if sr != sr_out:
            data = resample_array(data, sr, sr_out)
        all_audio.append(data)
    if not all_audio:
        raise RuntimeError("Google TTS پاسخ صوتی نداد.")
    return np.concatenate(all_audio), sr_out


def synthesize_ai_voice(text: str, voice: str, cfg: dict) -> tuple[np.ndarray, int]:
    prompt = f"Speak in a warm, melodic, human expressive voice: {text}"
    q = urllib.parse.urlencode({"model": "openai-audio", "voice": voice})
    url = f"https://text.pollinations.ai/{urllib.parse.quote(prompt)}?{q}"
    _, raw, _ = http_raw("GET", url, cfg, timeout=45)
    if not raw or len(raw) < 500:
        raise RuntimeError("پاسخ صوتی AI خالی بود.")
    if sf is None:
        raise RuntimeError("soundfile نصب نیست.")
    data, sr = sf.read(io.BytesIO(raw), dtype="float32")
    if data.size == 0:
        raise RuntimeError("صدای AI خالی بود.")
    return data, sr


class AudioPlayer:
    def __init__(self):
        self._lock = threading.Lock()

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
                    to_play = samples if sr == samplerate else resample_array(samples, samplerate, sr)
                    sd.play(to_play, samplerate=sr, device=dev, blocking=True)
                    return
                except Exception as e:
                    log_exception(f"AudioPlayer(dev={dev},sr={sr})", e)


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
        self._seg_queue = queue.Queue()
        threading.Thread(target=self._segment_worker, daemon=True).start()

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
            "inputs": inputs if inputs else ["Default (سیستم)"],
            "outputs": outputs if outputs else ["Default (سیستم)"],
            "ai_voices": AI_VOICES,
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
                self.emit("level", min(100, int(rms * 440)))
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
                        elif self._silence_started_at is None:
                            self._silence_started_at = now
                        ended = (
                            (self._silence_started_at is not None and now - self._silence_started_at >= hang_sec)
                            or speech_len >= max_sec
                        )
                        if ended:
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
            stream = sd.InputStream(samplerate=sr, channels=1, dtype="float32", device=device, blocksize=bs, callback=_cb)
            stream.start()
            return stream, sr

        try:
            st, sr_used = _try_open(dev_idx, desired_sr)
            return st, (mic_label or "Default (سیستم)"), sr_used
        except Exception as e:
            log_exception("open_stream_primary", e)
        try:
            st, sr_used = _try_open(None, desired_sr)
            return st, "Default (fallback)", sr_used
        except Exception as e:
            log_exception("open_stream_default", e)
        st, sr_used = _try_open(None, 44100)
        return st, "Default (44100Hz)", sr_used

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
            self.rec_stream, mic, sr = self._open_input_stream(mode)
            self.active_mic_label = mic
            self._active_sr = sr
            self.emit("live_state", {"mode": mode, "mic": mic})
            return {"ok": True, "mode": mode, "mic": mic}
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
                audio = np.concatenate(frames, axis=0).reshape(-1)
                vosk_lang = "fa" if mode == "fa_to_tk" else "tr"
                src_text = vosk_transcribe_pcm(audio, sr, vosk_lang)
                tr_text = translate_text_free(src_text, mode, self.cfg)

                if mode == "tk_to_fa":
                    self.emit("tk_sub", {"source": src_text, "translated": tr_text, "engine": "AI رایگان"})
                else:
                    self.emit("fa_tk_line", {"source": src_text, "translated": tr_text, "engine": "AI رایگان"})
                    self._speak_text(tr_text, mode="fa_to_tk")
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
                tr_text = translate_text_free(text, "fa_to_tk", self.cfg)
                self.emit("fa_tk_line", {"source": text, "translated": tr_text, "engine": "AI رایگان"})
                self._speak_text(tr_text, mode="fa_to_tk")
            except Exception as e:
                log_exception("send_quick_text", e)
                self.emit("error", str(e))

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def replay_turkmen(self, tk_text: str) -> dict:
        tk_text = (tk_text or "").strip()
        if not tk_text:
            return {"ok": False}
        threading.Thread(target=self._speak_text, args=(tk_text, "fa_to_tk"), daemon=True).start()
        return {"ok": True}

    def _speak_text(self, text: str, mode: str = "fa_to_tk"):
        spk_label = self.cfg.get("spk_fa_device", "") if mode == "fa_to_tk" else self.cfg.get("spk_tk_device", "")
        pause_mic = bool(self.cfg.get("pause_mic_during_tts", False))
        if pause_mic:
            self._paused_for_tts = True
        try:
            # ۱) اولویت اول: Edge TTS عصبی (انسانی و آهنگین، بدون محدودیت)
            try:
                edge_voice = (self.cfg.get("edge_voice") or "tr-TR-EmelNeural").strip()
                rate = (self.cfg.get("tts_rate") or "-5%").strip()
                samples, sr = edge_tts_pcm(text, edge_voice, rate)
                self.player.play_samples(samples, sr, spk_label)
                return
            except Exception as e:
                log_exception("edge_tts_primary_failed", e)

            # ۲) اولویت دوم: Google TTS (طبیعی، بدون سقف ۴۵ ثانیه، سازگار با ایران)
            try:
                lang = "fa" if mode == "tk_to_fa" else "tr"
                samples, sr = google_tts_pcm(text, target_lang=lang)
                self.player.play_samples(samples, sr, spk_label)
                return
            except Exception as e:
                log_exception("google_tts_secondary_failed", e)

            # ۳) اولویت سوم: Pollinations AI Audio (فقط در صورت انتخاب دستی یا عدم محدودیت)
            try:
                voice = (self.cfg.get("ai_voice") or "nova").strip()
                samples, sr = synthesize_ai_voice(text, voice, self.cfg)
                self.player.play_samples(samples, sr, spk_label)
                return
            except Exception as e:
                log_exception("pollinations_audio_failed", e)
                self.emit("status", {"text": "⚠️ هر سه موتور صدا در دسترس نبودند (شبکه/فیلتر را بررسی کنید)"})
        finally:
            if pause_mic:
                time.sleep(0.15)
                self._paused_for_tts = False

    def test_connection(self) -> dict:
        results = []

        try:
            out = translate_text_free("سلام دنیا", "fa_to_tk", self.cfg)
            results.append(f"✅ ترجمه رایگان متصل است ({out[:25]}...)")
        except Exception as e:
            results.append(f"❌ ترجمه رایگان: {e}")

        try:
            samples, sr = edge_tts_pcm("Merhaba", "tr-TR-EmelNeural", "-5%")
            results.append(f"✅ صدای عصبی Edge (آهنگین و انسانی) متصل است ({len(samples)/sr:.1f} ثانیه)")
        except Exception as e:
            results.append(f"❌ صدای عصبی Edge: {e}")

        try:
            samples, sr = google_tts_pcm("Merhaba", "tr")
            results.append(f"✅ صدای پشتیبان Google متصل است ({len(samples)/sr:.1f} ثانیه)")
        except Exception as e:
            results.append(f"⚠️ صدای پشتیبان Google: {e}")

        if HAS_VOSK:
            results.append("✅ کتابخانه Vosk نصب است (تشخیص گفتار آفلاین فعال)")
        else:
            results.append(f"❌ کتابخانه Vosk نصب نیست: {VOSK_IMPORT_ERR}")

        return {"ok": True, "message": "\n".join(results)}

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


def _run_app() -> int:
    rotate_log_if_needed()
    engine = VoiceBridgeEngine()
    web_dir = find_web_dir()
    if web_dir is None:
        show_error_dialog("VoiceBridge", f"index.html پیدا نشد.\n{DEBUG_LOG_PATH}")
        return 1
    index_file = web_dir / "index.html"
    if webview is not None:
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
    webbrowser.open(index_file.as_uri())
    while True:
        time.sleep(1)


if __name__ == "__main__":
    try:
        sys.exit(_run_app())
    except Exception as e:
        log_exception("main", e)
        show_error_dialog("VoiceBridge - خطا", f"{e}\n{DEBUG_LOG_PATH}")
        sys.exit(1)