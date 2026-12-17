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


APP_TITLE = "VoiceBridge Studio Pro — مترجم هم‌زمان صوتی ترکمنی ↔ فارسی"
CONFIG_PATH = Path.home() / ".voicebridge_studio_pro.json"
DEBUG_LOG_PATH = Path.home() / ".voicebridge_studio_pro_debug.log"
MAX_LOG_BYTES = 2 * 1024 * 1024
MAX_HISTORY = 20

try:
    socket.setdefaulttimeout(12)
except Exception:
    pass

GROQ_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
]

DEPRECATED_GROQ_MODELS = {
    "qwen/qwen3-32b",
    "mixtral-8x7b-32768",
    "gemma2-9b-it",
    "llama3-70b-8192",
    "llama3-8b-8192",
}

GEMINI_MODELS = [
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-2.5-flash-lite",
]

GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
GEMINI_TTS_VOICES = ["Zephyr", "Sulafat", "Vindemiatrix", "Aoede", "Kore"]

EDGE_TTS_VOICES = [
    {"id": "tr-TR-EmelNeural", "label": "Emel (زن - گرم و طبیعی)"},
    {"id": "tr-TR-AhmetNeural", "label": "Ahmet (مرد - طبیعی و رسا)"},
    {"id": "az-AZ-BanuNeural", "label": "Banu (زن - آذری/ترک)"},
    {"id": "az-AZ-BabekNeural", "label": "Babek (مرد - آذری/ترک)"},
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


def load_config() -> dict:
    defaults = {
        "provider_mode": "hybrid_groq_first",
        "groq_api_key": "",
        "groq_model": GROQ_MODELS[0],
        "groq_whisper_model": "whisper-large-v3-turbo",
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
    }
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update(data)
        except Exception as e:
            log_exception("load_config", e)

    gm = str(defaults.get("groq_model") or "").strip()
    if not gm or gm in DEPRECATED_GROQ_MODELS:
        defaults["groq_model"] = GROQ_MODELS[0]

    wm = str(defaults.get("groq_whisper_model") or "").strip()
    if not wm or "distil" in wm.lower():
        defaults["groq_whisper_model"] = "whisper-large-v3-turbo"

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


def groq_transcribe(cfg: dict, wav_bytes: bytes, source_lang: str) -> str:
    api_key = (cfg.get("groq_api_key") or "").strip()
    if not api_key:
        raise RuntimeError("کلید Groq API وارد نشده است.")
    whisper_model = (cfg.get("groq_whisper_model") or "whisper-large-v3-turbo").strip()

    fields = {
        "model": whisper_model,
        "temperature": "0",
        "response_format": "json",
    }
    if source_lang == "fa":
        fields["language"] = "fa"
        fields["prompt"] = "مکالمه روزمره به زبان فارسی محاوره‌ای."
    else:
        fields["prompt"] = "Türkmençe gepleşik, gündelik gürrüňdeşlik. ä, ö, ü, ý, ž, ş, ç, ň."

    body, content_type = encode_multipart_form(
        fields=fields,
        files={"file": ("speech.wav", wav_bytes, "audio/wav")},
    )
    url = "https://api.groq.com/openai/v1/audio/transcriptions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": content_type,
    }
    _, data = http_request("POST", url, cfg, data=body, headers=headers, timeout=30)
    text = (data.get("text") or "").strip()
    if not text:
        raise RuntimeError("متنی از صدا تشخیص داده نشد.")
    return text


def groq_translate_text(cfg: dict, text: str, direction: str, history: list[str]) -> str:
    api_key = (cfg.get("groq_api_key") or "").strip()
    if not api_key:
        raise RuntimeError("کلید Groq API وارد نشده است.")

    primary_model = (cfg.get("groq_model") or GROQ_MODELS[0]).strip()
    if primary_model in DEPRECATED_GROQ_MODELS:
        primary_model = GROQ_MODELS[0]

    fallback_chain = [primary_model] + [m for m in GROQ_MODELS if m != primary_model]

    ctx_block = ""
    if history:
        ctx_block = "Recent conversation context (for continuity only):\n" + "\n".join(history[-4:]) + "\n\n"

    if direction == "tk_to_fa":
        system_msg = (
            "You are a warm, emotionally expressive simultaneous interpreter from Turkmen to natural spoken Persian. "
            "Translate the user's Turkmen utterance into fluent, everyday conversational Persian that preserves emotion, "
            "tone, and warmth. Output ONLY the Persian translation without quotes, notes, or thinking tags."
        )
    else:
        system_msg = (
            "You are a warm, emotionally expressive simultaneous interpreter from Persian to natural spoken Turkmen. "
            "Translate the user's Persian utterance into natural, everyday Turkmen using standard Latin Turkmen orthography "
            "(ä, ö, ü, ý, ž, ş, ç, ň). Preserve emotion, politeness, and conversational warmth. "
            "Output ONLY the Turkmen translation without quotes, notes, or thinking tags."
        )

    user_msg = f"{ctx_block}Utterance to translate:\n{text}"

    last_err = None
    for model in fallback_chain:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            "temperature": 0.25,
            "max_tokens": 1024,
        }
        try:
            _, data = http_json_request(
                "POST",
                "https://api.groq.com/openai/v1/chat/completions",
                cfg,
                payload=payload,
                extra_headers={"Authorization": f"Bearer {api_key}"},
                timeout=30,
            )
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError("پاسخ خالی از Groq.")
            out = ((choices[0].get("message") or {}).get("content") or "").strip()
            if "</think>" in out:
                out = out.split("</think>", 1)[1].strip()
            if out:
                return out
        except RuntimeError as e:
            last_err = e
            msg = str(e)
            low = msg.lower()
            if "403" in low:
                raise
            if any(k in low for k in ("429", "rate", "404", "400", "decommission", "model", "access denied")):
                log_debug(f"Groq model {model} failed ({msg}), trying next fallback...")
                continue
            raise
    raise last_err or RuntimeError("خطا در ترجمه با Groq.")


def fetch_gemini_models(cfg: dict) -> list[str]:
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("ابتدا کلید Gemini API را وارد کن.")
    q = urllib.parse.urlencode({"key": api_key})
    models = []
    for api_ver in ("v1beta", "v1"):
        url = f"https://generativelanguage.googleapis.com/{api_ver}/models?{q}"
        try:
            _, data = http_json_request("GET", url, cfg, timeout=12)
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
    preferred = [m for m in GEMINI_MODELS if m in models]
    rest = [m for m in models if m not in preferred]
    return preferred + rest


def gemini_generate(cfg: dict, prompt: str, wav_bytes: bytes | None = None) -> str:
    api_key = (cfg.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("کلید Gemini API تنظیم نشده است.")

    model = (cfg.get("model") or "gemini-2.5-flash").strip()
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
            "temperature": 0.25,
            "maxOutputTokens": 1024,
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
        "Turkmen pronunciation and human emotion. Output speech only:\n"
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
            "groq_models": GROQ_MODELS,
            "gemini_models": GEMINI_MODELS,
            "edge_voices": EDGE_TTS_VOICES,
            "gemini_voices": GEMINI_TTS_VOICES,
            "live_mode": self.live_mode,
        }

    def update_config(self, new_cfg: dict) -> dict:
        for k, v in new_cfg.items():
            if k in self.cfg:
                self.cfg[k] = v
        gm = str(self.cfg.get("groq_model") or "").strip()
        if gm in DEPRECATED_GROQ_MODELS or not gm:
            self.cfg["groq_model"] = GROQ_MODELS[0]
        try:
            self.cfg["silence_hang"] = max(0.5, min(3.0, float(self.cfg.get("silence_hang", 1.35))))
        except Exception:
            self.cfg["silence_hang"] = 1.35
        try:
            self.cfg["max_utterance_sec"] = max(6.0, min(35.0, float(self.cfg.get("max_utterance_sec", 18.0))))
        except Exception:
            self.cfg["max_utterance_sec"] = 18.0
        save_config(self.cfg)
        self.emit("status", {"text": "✓ تنظیمات ذخیره شد", "engine": self.cfg.get("provider_mode")})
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

    def _translate_audio_with_fallback(self, mode: str, wav_bytes: bytes) -> tuple[str, str, str]:
        provider_mode = self.cfg.get("provider_mode", "hybrid_groq_first")
        has_groq = bool((self.cfg.get("groq_api_key") or "").strip())
        has_gemini = bool((self.cfg.get("api_key") or "").strip())

        def _run_groq():
            src_lang = "tk" if mode == "tk_to_fa" else "fa"
            src_text = groq_transcribe(self.cfg, wav_bytes, src_lang)
            hist = self._history_tk_fa if mode == "tk_to_fa" else self._history_fa_tk
            tr_text = groq_translate_text(self.cfg, src_text, mode, hist)
            hist.append(f"{src_text} -> {tr_text}")
            if len(hist) > MAX_HISTORY:
                del hist[:-MAX_HISTORY]
            return src_text, tr_text, "Groq"

        def _run_gemini():
            if mode == "tk_to_fa":
                prompt = (
                    "Listen to this Turkmen speech and translate it directly into natural, warm, "
                    "conversational Persian. Output ONLY the Persian translation without any extra words."
                )
            else:
                prompt = (
                    "Listen to this Persian speech and translate it directly into natural, warm, everyday Turkmen "
                    "(using standard Latin Turkmen orthography: ä, ö, ü, ý, ž, ş, ç, ň). "
                    "Output ONLY the Turkmen translation without any explanation."
                )
            tr_text = gemini_generate(self.cfg, prompt, wav_bytes=wav_bytes)
            return "", tr_text, "Gemini"

        if provider_mode == "groq_only":
            return _run_groq()
        if provider_mode == "gemini_only":
            return _run_gemini()

        if has_groq:
            try:
                return _run_groq()
            except Exception as e:
                log_exception("groq_primary_failed", e)
                if has_gemini:
                    self.emit("status", {"text": "سوییچ خودکار روی Gemini...", "engine": "Gemini"})
                    return _run_gemini()
                raise
        elif has_gemini:
            return _run_gemini()
        else:
            raise RuntimeError("لطفاً در تنظیمات حداقل یک کلید Groq API یا Gemini API وارد کنید.")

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
                src_text, tr_text, engine_used = self._translate_audio_with_fallback(mode, wav_bytes)

                if mode == "tk_to_fa":
                    self.emit("tk_sub", {
                        "source": src_text,
                        "translated": tr_text,
                        "engine": engine_used,
                    })
                else:
                    self.emit("fa_tk_line", {
                        "source": src_text,
                        "translated": tr_text,
                        "engine": engine_used,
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
                provider_mode = self.cfg.get("provider_mode", "hybrid_groq_first")
                has_groq = bool((self.cfg.get("groq_api_key") or "").strip())
                has_gemini = bool((self.cfg.get("api_key") or "").strip())

                if provider_mode != "gemini_only" and has_groq:
                    try:
                        tk_text = groq_translate_text(self.cfg, text, "fa_to_tk", self._history_fa_tk)
                        self._history_fa_tk.append(f"{text} -> {tk_text}")
                        if len(self._history_fa_tk) > MAX_HISTORY:
                            del self._history_fa_tk[:-MAX_HISTORY]
                        engine = "Groq"
                    except Exception as e:
                        if has_gemini and provider_mode != "groq_only":
                            tk_text = gemini_generate(
                                self.cfg,
                                "Translate this Persian sentence into natural everyday Turkmen "
                                "(Latin Turkmen script: ä, ö, ü, ý, ž, ş, ç, ň). Output ONLY the Turkmen text:\n"
                                f"{text}",
                            )
                            engine = "Gemini"
                        else:
                            raise e
                elif has_gemini:
                    tk_text = gemini_generate(
                        self.cfg,
                        "Translate this Persian sentence into natural everyday Turkmen "
                        "(Latin Turkmen script: ä, ö, ü, ý, ž, ş, ç, ň). Output ONLY the Turkmen text:\n"
                        f"{text}",
                    )
                    engine = "Gemini"
                else:
                    raise RuntimeError("کلید Groq یا Gemini در تنظیمات وارد نشده است.")

                self.emit("fa_tk_line", {"source": text, "translated": tk_text, "engine": engine})
                self._speak_turkmen(tk_text, mode="fa_to_tk")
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
        groq_key = (self.cfg.get("groq_api_key") or "").strip()
        gem_key = (self.cfg.get("api_key") or "").strip()
        cfg_snapshot = dict(self.cfg)

        def _check_groq():
            _, data = http_json_request(
                "GET",
                "https://api.groq.com/openai/v1/models",
                cfg_snapshot,
                extra_headers={"Authorization": f"Bearer {groq_key}"},
                timeout=8,
            )
            return len(data.get("data") or [])

        def _check_gemini():
            q = urllib.parse.urlencode({"key": gem_key})
            url = f"https://generativelanguage.googleapis.com/v1beta/models?{q}"
            _, data = http_json_request("GET", url, cfg_snapshot, timeout=8)
            return len(data.get("models") or [])

        ex = concurrent.futures.ThreadPoolExecutor(max_workers=2)
        try:
            futures = {}
            if groq_key:
                futures["groq"] = ex.submit(_check_groq)
            if gem_key:
                futures["gemini"] = ex.submit(_check_gemini)

            done = set()
            if futures:
                done, _ = concurrent.futures.wait(
                    list(futures.values()),
                    timeout=12,
                    return_when=concurrent.futures.ALL_COMPLETED,
                )

            if "groq" in futures:
                f = futures["groq"]
                if f in done:
                    try:
                        cnt = f.result()
                        results.append(f"✅ Groq متصل است ({cnt} مدل آماده)")
                    except Exception as e:
                        msg = str(e)
                        if "403" in msg:
                            results.append("❌ Groq: HTTP 403 (IP/VPN مسدود شده — سرور VPN را عوض کن یا از Gemini استفاده کن)")
                        else:
                            results.append(f"❌ خطای Groq: {msg}")
                else:
                    results.append("❌ Groq: تایم‌اوت شد (اتصال / VPN / پروکسی را بررسی کنید)")
            else:
                results.append("⚠️ کلید Groq وارد نشده است")

            if "gemini" in futures:
                f = futures["gemini"]
                if f in done:
                    try:
                        cnt = f.result()
                        results.append(f"✅ Gemini متصل است ({cnt} مدل)")
                    except Exception as e:
                        results.append(f"❌ خطای Gemini: {e}")
                else:
                    results.append("❌ Gemini: تایم‌اوت شد (اتصال / VPN / پروکسی را بررسی کنید)")
            else:
                results.append("ℹ️ کلید Gemini وارد نشده (اختیاری)")
        finally:
            ex.shutdown(wait=False)

        return {"ok": True, "message": "\n".join(results)}

    def fetch_gemini_models_list(self) -> dict:
        try:
            models = fetch_gemini_models(self.cfg)
            return {"ok": True, "models": models}
        except Exception as e:
            return {"ok": False, "error": str(e)}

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