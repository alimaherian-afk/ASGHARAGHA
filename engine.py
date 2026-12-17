import asyncio
import json
import os
import socket
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from pathlib import Path

import numpy as np
import sounddevice as sd
from PyQt6.QtCore import QObject, pyqtSignal

try:
    import edge_tts
except Exception:
    edge_tts = None

try:
    import soundfile as sf
except Exception:
    sf = None

try:
    import pyttsx3
except Exception:
    pyttsx3 = None

CONFIG_PATH = Path.home() / ".voicebridge_pyqt.json"
DEBUG_LOG_PATH = Path.home() / ".voicebridge_pyqt_debug.log"
GOOGLE_SPEECH_KEY = "AIzaSyBOti4mM-6x9WDnZIjIeyEU21OpBXqWBgw"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

EDGE_TTS_VOICES = [
    ("tr-TR-EmelNeural", "Emel (زن - ترکمنی/ترکی)"),
    ("tr-TR-AhmetNeural", "Ahmet (مرد - ترکمنی/ترکی)"),
    ("az-AZ-BanuNeural", "Banu (زن - آذری/ترک)"),
    ("az-AZ-BabekNeural", "Babek (مرد - آذری/ترک)"),
]
PERSIAN_VOICES = ["fa-IR-DilaraNeural", "fa-IR-FaridNeural"]

try:
    socket.setdefaulttimeout(15)
except Exception:
    pass


def log_debug(msg):
    try:
        with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def log_exception(ctx, exc):
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    log_debug(f"EXCEPTION in {ctx}: {exc!r}\n{tb}")


def sanitize_url(url):
    parts = urllib.parse.urlsplit(url)

    def _enc(s):
        out = []
        for ch in s:
            if ord(ch) < 128:
                out.append(ch)
            else:
                out.append(urllib.parse.quote(ch, safe=""))
        return "".join(out)

    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, _enc(parts.path), _enc(parts.query), parts.fragment)
    )


def load_config():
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
        "mic_tk_device": -1,
        "mic_fa_device": -1,
        "spk_device": -1,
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
    return defaults


def save_config(cfg):
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log_exception("save_config", e)


def list_input_devices():
    """لیست (index, label) دستگاه‌های ورودی برای کمبوباکس."""
    result = [(-1, "Default (پیش‌فرض ویندوز)")]
    try:
        for i, d in enumerate(sd.query_devices()):
            if d.get("max_input_channels", 0) > 0:
                name = str(d.get("name", f"Device {i}")).strip()
                result.append((i, f"{i}: {name}"))
    except Exception as e:
        log_exception("list_input_devices", e)
    return result


def list_output_devices():
    result = [(-1, "Default (پیش‌فرض ویندوز)")]
    try:
        for i, d in enumerate(sd.query_devices()):
            if d.get("max_output_channels", 0) > 0:
                name = str(d.get("name", f"Device {i}")).strip()
                result.append((i, f"{i}: {name}"))
    except Exception as e:
        log_exception("list_output_devices", e)
    return result


def get_device_name(idx):
    try:
        if idx is None or idx < 0:
            return "Default"
        d = sd.query_devices(idx)
        return str(d.get("name", f"Device {idx}"))
    except Exception:
        return f"Device {idx}"


def get_device_samplerate(idx):
    try:
        info = sd.query_devices(idx if (idx is not None and idx >= 0) else None)
        sr = int(round(float(info.get("default_samplerate", 48000))))
        return max(8000, min(96000, sr))
    except Exception:
        return 48000


def resample_audio(audio, orig_sr, target_sr=16000):
    if audio.size == 0:
        return audio
    if orig_sr == target_sr or orig_sr <= 0 or audio.size < 2:
        return audio.astype(np.float32)
    duration = audio.size / float(orig_sr)
    n_out = max(1, int(round(duration * target_sr)))
    x_old = np.linspace(0.0, 1.0, audio.size, dtype=np.float64)
    x_new = np.linspace(0.0, 1.0, n_out, dtype=np.float64)
    return np.interp(x_new, x_old, audio.astype(np.float64)).astype(np.float32)


def get_effective_http_proxy(cfg):
    proxy_url = (cfg.get("proxy_url") or "").strip()
    if proxy_url:
        if proxy_url.lower().startswith("socks"):
            return None
        if "://" not in proxy_url:
            proxy_url = "http://" + proxy_url
        return proxy_url
    if bool(cfg.get("use_env_proxy", True)):
        env_https = (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "").strip()
        env_http = (os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy") or "").strip()
        val = env_https or env_http
        if val and not val.lower().startswith("socks"):
            return val
    return None


def build_opener(cfg):
    proxy = get_effective_http_proxy(cfg)
    if proxy:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    if bool(cfg.get("use_env_proxy", True)):
        env_https = (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "").strip()
        env_http = (os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy") or "").strip()
        if env_https.lower().startswith("socks") or env_http.lower().startswith("socks"):
            return urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return urllib.request.build_opener(urllib.request.ProxyHandler())
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_request(method, url, cfg, data=None, headers=None, timeout=25):
    url = sanitize_url(url)
    opener = build_opener(cfg)
    req_headers = {
        "User-Agent": BROWSER_UA,
        "Accept": "*/*",
        "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url=url, data=data, headers=req_headers, method=method)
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


def turkmen_to_natural_phonetics(text):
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


def has_persian_chars(text):
    for ch in text:
        o = ord(ch)
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF:
            return True
    return False


def google_speech_stt(cfg, audio_16k, lang):
    pcm16 = (np.clip(audio_16k, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
    url = (
        "https://www.google.com/speech-api/v2/recognize"
        f"?client=chromium&lang={urllib.parse.quote(lang)}"
        f"&key={GOOGLE_SPEECH_KEY}&output=json"
    )
    _, raw = http_request(
        "POST", url, cfg, data=pcm16,
        headers={"Content-Type": "audio/l16; rate=16000; channels=1"},
        timeout=20,
    )
    text_raw = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
    for line in text_raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            continue
        results = obj.get("result") or []
        if results:
            alts = results[0].get("alternative") or []
            if alts and alts[0].get("transcript"):
                out = str(alts[0]["transcript"]).strip()
                try:
                    conf = float(alts[0].get("confidence", 0.65))
                except Exception:
                    conf = 0.65
                if out:
                    return out, conf
    raise RuntimeError("صدایی تشخیص داده نشد")


def free_transcribe(cfg, audio_16k, source_lang):
    langs = ["fa-IR"] if source_lang == "fa" else ["tk-TM", "tr-TR", "az-AZ"]
    last = None
    for lang in langs:
        try:
            return google_speech_stt(cfg, audio_16k, lang)
        except Exception as e:
            last = e
    raise RuntimeError(f"تشخیص صدا انجام نشد: {last}")


def auto_detect_and_transcribe(cfg, audio_16k):
    try:
        fa_text, fa_conf = google_speech_stt(cfg, audio_16k, "fa-IR")
        if fa_text and has_persian_chars(fa_text) and fa_conf >= 0.55:
            return "fa", fa_text, fa_conf
    except Exception:
        pass
    last = None
    for lang in ("tk-TM", "tr-TR", "az-AZ"):
        try:
            tk_text, tk_conf = google_speech_stt(cfg, audio_16k, lang)
            if tk_text:
                return "tk", tk_text, tk_conf
        except Exception as e:
            last = e
    raise RuntimeError(f"تشخیص صدا انجام نشد: {last}")


def pollinations_translate(cfg, text, direction):
    if direction == "tk_to_fa":
        system_prompt = (
            "You are a professional translator. Translate the user's Turkmen text into natural, "
            "fluent everyday Persian. Output ONLY the Persian translation with no quotes, "
            "no explanations, and no extra notes."
        )
    else:
        system_prompt = (
            "You are a professional translator. Translate the user's Persian text into natural everyday Turkmen "
            "using standard Latin Turkmen orthography (ä, ö, ü, ý, ž, ş, ç, ň). "
            "Output ONLY the Turkmen translation with no quotes, no explanations, and no extra notes."
        )

    payload = {
        "model": "openai",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
        "temperature": 0.2,
    }

    data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    _, resp = http_request(
        "POST",
        "https://text.pollinations.ai/openai",
        cfg,
        data=data_bytes,
        headers={"Content-Type": "application/json; charset=utf-8"},
        timeout=30,
    )

    out = ""
    if isinstance(resp, dict):
        choices = resp.get("choices") or []
        if choices:
            msg = choices[0].get("message") or {}
            out = str(msg.get("content") or "").strip()
    elif isinstance(resp, str):
        out = resp.strip()

    if not out:
        raise RuntimeError("پاسخ خالی از هوش مصنوعی رایگان")

    for tag in ("</think>", "Translation:", "ترجمه:"):
        if tag in out:
            out = out.split(tag, 1)[-1].strip()
    return out.strip()


def mymemory_translate(cfg, text, direction):
    sl, tl = ("tk", "fa") if direction == "tk_to_fa" else ("fa", "tk")
    url = (
        "https://api.mymemory.translated.net/get?"
        f"q={urllib.parse.quote(text, safe='')}&langpair={sl}|{tl}"
    )
    _, data = http_request("GET", url, cfg, timeout=20)
    if isinstance(data, dict):
        out = ((data.get("responseData") or {}).get("translatedText") or "").strip()
        if out:
            return out
    raise RuntimeError("پاسخ خالی از MyMemory")


def free_translate_text(cfg, text, direction):
    last_err = None
    try:
        return pollinations_translate(cfg, text, direction)
    except Exception as e:
        last_err = e
        log_exception("pollinations_translate", e)
    try:
        return mymemory_translate(cfg, text, direction)
    except Exception as e:
        last_err = e
        log_exception("mymemory_translate", e)
    raise RuntimeError(f"ترجمه رایگان انجام نشد: {last_err}")


def edge_tts_to_audio(cfg, text, voice, rate):
    if edge_tts is None or sf is None:
        return None
    try:
        tmp_mp3 = os.path.join(tempfile.gettempdir(), f"vb_tts_{uuid.uuid4().hex[:8]}.mp3")
        proxy = get_effective_http_proxy(cfg)

        async def _synth():
            try:
                kwargs = {"rate": rate}
                if proxy:
                    kwargs["proxy"] = proxy
                comm = edge_tts.Communicate(text, voice, **kwargs)
                await comm.save(tmp_mp3)
            except TypeError:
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
        log_exception("edge_tts", e)
        return None


class AudioPlayer:
    def __init__(self):
        self._lock = threading.Lock()

    def play(self, samples, sr, device_index=None):
        if samples is None or samples.size == 0:
            return
        with self._lock:
            try:
                sd.play(samples, samplerate=sr, device=device_index, blocking=True)
            except Exception as e:
                log_exception("AudioPlayer.play", e)
                try:
                    sd.play(samples, samplerate=sr, device=None, blocking=True)
                except Exception as e2:
                    log_exception("AudioPlayer.play_default", e2)


class VoiceBridgeEngine(QObject):
    level_changed = pyqtSignal(int)
    live_state_changed = pyqtSignal(dict)
    tk_sub = pyqtSignal(dict)
    fa_tk_line = pyqtSignal(dict)
    status_msg = pyqtSignal(str)
    error_msg = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.player = AudioPlayer()

        self.active_modes = set()
        self._stream_tk = None
        self._stream_fa = None
        self._stream_shared = None
        self._active_mic_labels = {"tk_to_fa": "", "fa_to_tk": "", "shared": ""}

        self._paused_for_tts = False
        self._tts_mute_until = 0.0
        self._lock = threading.Lock()
        self._seg_queue = []
        self._seg_event = threading.Event()
        self._worker_thread = threading.Thread(target=self._segment_worker, daemon=True)
        self._worker_thread.start()

        log_debug("=" * 60)
        log_debug("Engine initialized")

    # ----------------- Device helpers -----------------
    def _get_device_index(self, mode):
        key = "mic_tk_device" if mode == "tk_to_fa" else "mic_fa_device"
        val = self.cfg.get(key, -1)
        try:
            idx = int(val)
            return idx if idx >= 0 else None
        except Exception:
            return None

    def _validate_input_device(self, idx):
        if idx is None:
            return True
        try:
            d = sd.query_devices(idx)
            return d.get("max_input_channels", 0) > 0
        except Exception:
            return False

    def _validate_output_device(self, idx):
        if idx is None:
            return True
        try:
            d = sd.query_devices(idx)
            return d.get("max_output_channels", 0) > 0
        except Exception:
            return False

    # ----------------- Live state -----------------
    def _emit_live_state(self):
        mic = ""
        if self._stream_shared is not None:
            mic = self._active_mic_labels.get("shared", "")
        elif self._stream_tk is not None:
            mic = self._active_mic_labels.get("tk_to_fa", "")
        elif self._stream_fa is not None:
            mic = self._active_mic_labels.get("fa_to_tk", "")
        self.live_state_changed.emit({
            "tk_to_fa": "tk_to_fa" in self.active_modes,
            "fa_to_tk": "fa_to_tk" in self.active_modes,
            "mic": mic,
        })

    # ----------------- Config -----------------
    def update_config(self, new_cfg):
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
        self.status_msg.emit("✓ تنظیمات ذخیره شد")

    # ----------------- Stream management -----------------
    def _open_stream(self, device_index, mode):
        """mode: 'tk_to_fa' | 'fa_to_tk' | 'shared'"""
        rms_thresh = float(self.cfg.get("silence_threshold", 0.004))
        hang_sec = float(self.cfg.get("silence_hang", 1.35))
        max_sec = float(self.cfg.get("max_utterance_sec", 18.0))

        native_sr = get_device_samplerate(device_index)

        state = {
            "pre_roll": deque(maxlen=12),
            "frames": [],
            "is_speaking": False,
            "silence_started_at": None,
            "speech_started_at": None,
            "native_sr": native_sr,
            "last_level_emit": 0.0,
        }

        def _cb(indata, frames, time_info, status):
            now = time.time()
            if not self.active_modes or self._paused_for_tts or now < self._tts_mute_until:
                if now - state["last_level_emit"] > 0.1:
                    state["last_level_emit"] = now
                    self.level_changed.emit(0)
                return

            frame_copy = np.array(indata, dtype=np.float32, copy=True)
            rms = float(np.sqrt(np.mean(np.square(frame_copy)) + 1e-12))
            pct = min(100, int(rms * 900))

            if now - state["last_level_emit"] > 0.05:
                state["last_level_emit"] = now
                self.level_changed.emit(pct)

            if not state["is_speaking"]:
                state["pre_roll"].append(frame_copy)
                if rms >= rms_thresh:
                    state["is_speaking"] = True
                    state["speech_started_at"] = now
                    state["silence_started_at"] = None
                    state["frames"] = list(state["pre_roll"])
                    state["pre_roll"].clear()
            else:
                state["frames"].append(frame_copy)
                speech_len = now - (state["speech_started_at"] or now)
                if rms >= rms_thresh:
                    state["silence_started_at"] = None
                else:
                    if state["silence_started_at"] is None:
                        state["silence_started_at"] = now
                ended_by_silence = (
                    state["silence_started_at"] is not None
                    and (now - state["silence_started_at"] >= hang_sec)
                )
                ended_by_max = speech_len >= max_sec
                if ended_by_silence or ended_by_max:
                    chunk = state["frames"]
                    state["frames"] = []
                    state["is_speaking"] = False
                    state["silence_started_at"] = None
                    state["speech_started_at"] = None
                    if speech_len >= 0.35 and chunk:
                        with self._lock:
                            self._seg_queue.append((mode, set(self.active_modes), chunk, native_sr))
                        self._seg_event.set()

        attempts = [native_sr, 48000, 16000]
        last_err = None
        for sr_try in attempts:
            try:
                blocksize = max(512, int(sr_try * 0.05))
                stream = sd.InputStream(
                    samplerate=sr_try,
                    channels=1,
                    dtype="float32",
                    device=device_index,
                    blocksize=blocksize,
                    callback=_cb,
                )
                stream.start()
                dev_name = get_device_name(device_index)
                label = f"{dev_name} ({sr_try} Hz)"
                log_debug(f"opened stream mode={mode} dev={device_index} sr={sr_try} -> {label}")
                return stream, label
            except Exception as e:
                last_err = e
                log_exception(f"open_stream(dev={device_index}, sr={sr_try})", e)

        # fallback to default
        if device_index is not None:
            log_debug(f"fallback to default device for mode={mode}")
            return self._open_stream(None, mode)
        raise RuntimeError(f"باز کردن میکروفون ناموفق: {last_err}")

    def _close_stream(self, stream):
        try:
            if stream:
                stream.stop()
                stream.close()
        except Exception:
            pass

    def _close_all_streams(self):
        self._close_stream(self._stream_shared)
        self._close_stream(self._stream_tk)
        self._close_stream(self._stream_fa)
        self._stream_shared = None
        self._stream_tk = None
        self._stream_fa = None
        self._active_mic_labels = {"tk_to_fa": "", "fa_to_tk": "", "shared": ""}

    def _sync_streams(self):
        tk_on = "tk_to_fa" in self.active_modes
        fa_on = "fa_to_tk" in self.active_modes

        if not tk_on and not fa_on:
            self._close_all_streams()
            return

        tk_dev = self._get_device_index("tk_to_fa")
        fa_dev = self._get_device_index("fa_to_tk")

        # Validate
