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
        "mic_device": -1,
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

        self.live_active = False
        self.rec_stream = None
        self._active_mic_label = ""
        self._active_input_sr = 48000

        self._paused_for_tts = False
        self._tts_mute_until = 0.0
        self._pre_roll = deque(maxlen=12)
        self._utterance_frames = []
        self._is_speaking = False
        self._silence_started_at = None
        self._speech_started_at = None

        self._lock = threading.Lock()
        self._seg_queue = []
        self._seg_event = threading.Event()
        self._worker_thread = threading.Thread(target=self._segment_worker, daemon=True)
        self._worker_thread.start()

        log_debug("=" * 60)
        log_debug("Engine initialized")

    def _input_device_index(self):
        try:
            idx = int(self.cfg.get("mic_device", -1))
            return idx if idx >= 0 else None
        except Exception:
            return None

    def _output_device_index(self):
        try:
            idx = int(self.cfg.get("spk_device", -1))
            return idx if idx >= 0 else None
        except Exception:
            return None

    def _validate_input(self, idx):
        if idx is None:
            return True
        try:
            d = sd.query_devices(idx)
            return d.get("max_input_channels", 0) > 0
        except Exception:
            return False

    def _emit_live_state(self):
        self.live_state_changed.emit({
            "live": self.live_active,
            "mic": self._active_mic_label,
        })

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

    def _open_input_stream(self):
        self._close_input_stream()

        dev_idx = self._input_device_index()
        if not self._validate_input(dev_idx):
            log_debug(f"input device {dev_idx} invalid, fallback to default")
            dev_idx = None

        rms_thresh = float(self.cfg.get("silence_threshold", 0.004))
        hang_sec = float(self.cfg.get("silence_hang", 1.35))
        max_sec = float(self.cfg.get("max_utterance_sec", 18.0))

        self._pre_roll.clear()
        self._utterance_frames = []
        self._is_speaking = False
        self._silence_started_at = None
        self._speech_started_at = None

        native_sr = get_device_samplerate(dev_idx)
        self._active_input_sr = native_sr

        last_level_emit = [0.0]

        def _cb(indata, frames, time_info, status):
            now = time.time()
            if not self.live_active or self._paused_for_tts or now < self._tts_mute_until:
                if now - last_level_emit[0] > 0.1:
                    last_level_emit[0] = now
                    self.level_changed.emit(0)
                return

            frame_copy = np.array(indata, dtype=np.float32, copy=True)
            rms = float(np.sqrt(np.mean(np.square(frame_copy)) + 1e-12))
            pct = min(100, int(rms * 900))

            if now - last_level_emit[0] > 0.05:
                last_level_emit[0] = now
                self.level_changed.emit(pct)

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
                        with self._lock:
                            self._seg_queue.append((chunk, native_sr))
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
                    device=dev_idx,
                    blocksize=blocksize,
                    callback=_cb,
                )
                stream.start()
                self._active_input_sr = sr_try
                dev_name = get_device_name(dev_idx)
                label = f"{dev_name} ({sr_try} Hz)"
                log_debug(f"input stream opened: dev={dev_idx} sr={sr_try} -> {label}")
                return stream, label
            except Exception as e:
                last_err = e
                log_exception(f"open_input(dev={dev_idx}, sr={sr_try})", e)

        if dev_idx is not None:
            log_debug("fallback to default input device")
            try:
                blocksize = max(512, int(48000 * 0.05))
                stream = sd.InputStream(
                    samplerate=48000, channels=1, dtype="float32",
                    device=None, blocksize=blocksize, callback=_cb,
                )
                stream.start()
                self._active_input_sr = 48000
                return stream, "Default (48000 Hz)"
            except Exception as e:
                last_err = e
                log_exception("open_input_fallback", e)

        raise RuntimeError(f"باز کردن میکروفون ناموفق: {last_err}")

    def _close_input_stream(self):
        try:
            if self.rec_stream:
                self.rec_stream.stop()
                self.rec_stream.close()
        except Exception:
            pass
        self.rec_stream = None

    def toggle_live(self):
        if self.live_active:
            self.stop_live()
            return
        self.live_active = True
        self._paused_for_tts = False
        try:
            self.rec_stream, self._active_mic_label = self._open_input_stream()
            log_debug(f"live started: mic={self._active_mic_label}")
            self._emit_live_state()
        except Exception as e:
            log_exception("toggle_live", e)
            self.live_active = False
            self.error_msg.emit(f"میکروفون باز نشد: {e}")
            self._emit_live_state()

    def stop_live(self):
        if self._is_speaking and len(self._utterance_frames) >= 7 and self.live_active:
            with self._lock:
                self._seg_queue.append((list(self._utterance_frames), self._active_input_sr))
            self._seg_event.set()
        self.live_active = False
        self._utterance_frames = []
        self._is_speaking = False
        self._close_input_stream()
        self._active_mic_label = ""
        self._emit_live_state()
        self.level_changed.emit(0)

    def _segment_worker(self):
        while True:
            self._seg_event.wait()
            self._seg_event.clear()
            while True:
                with self._lock:
                    if not self._seg_queue:
                        break
                    item = self._seg_queue.pop(0)
                try:
                    self._process_segment(item)
                except Exception as e:
                    log_exception("segment_worker", e)
                    self.error_msg.emit(str(e))

    def _process_segment(self, item):
        frames, native_sr = item
        if not frames:
            return
        audio = np.concatenate(frames, axis=0).reshape(-1)
        audio_16k = resample_audio(audio, int(native_sr), 16000)

        try:
            lang_kind, src_text, _ = auto_detect_and_transcribe(self.cfg, audio_16k)
        except Exception as e:
            log_exception("auto_detect", e)
            self.error_msg.emit(f"تشخیص صدا: {e}")
            return

        if lang_kind == "fa":
            try:
                tr_text = free_translate_text(self.cfg, src_text, "fa_to_tk")
                self.fa_tk_line.emit({"source": src_text, "translated": tr_text, "engine": "AI Free"})
                if tr_text.strip():
                    self._speak_turkmen(tr_text)
            except Exception as e:
                log_exception("fa_to_tk", e)
                self.error_msg.emit(str(e))
        else:
            try:
                tr_text = free_translate_text(self.cfg, src_text, "tk_to_fa")
                self.tk_sub.emit({"source": src_text, "translated": tr_text, "engine": "AI Free"})
                if self.cfg.get("play_fa_tts", True) and tr_text.strip():
                    self._speak_persian(tr_text)
            except Exception as e:
                log_exception("tk_to_fa", e)
                self.error_msg.emit(str(e))

    def send_quick_text(self, text):
        text = (text or "").strip()
        if not text:
            return

        def _work():
            try:
                tk_text = free_translate_text(self.cfg, text, "fa_to_tk")
                self.fa_tk_line.emit({"source": text, "translated": tk_text, "engine": "AI Free"})
                self._speak_turkmen(tk_text)
            except Exception as e:
                log_exception("quick_text", e)
                self.error_msg.emit(str(e))

        threading.Thread(target=_work, daemon=True).start()

    def replay_turkmen(self, text):
        text = (text or "").strip()
        if not text:
            return
        threading.Thread(target=self._speak_turkmen, args=(text,), daemon=True).start()

    def _play_with_mute_guard(self, samples, sr):
        duration = float(samples.size) / float(max(1, sr))
        self._tts_mute_until = time.time() + duration + 0.4
        dev_idx = self._output_device_index()
        log_debug(f"playing TTS: duration={duration:.2f}s, out_device={dev_idx}")
        self.player.play(samples, sr, device_index=dev_idx)
        self._pre_roll.clear()
        self._utterance_frames = []
        self._is_speaking = False

    def _speak_turkmen(self, text):
        pause_mic = bool(self.cfg.get("pause_mic_during_tts", False))
        if pause_mic:
            self._paused_for_tts = True
        try:
            voice = (self.cfg.get("edge_voice") or "tr-TR-EmelNeural").strip()
            rate = (self.cfg.get("tts_rate") or "+0%").strip()
            phonetic = turkmen_to_natural_phonetics(text)
            audio = edge_tts_to_audio(self.cfg, phonetic, voice, rate)
            if audio is not None:
                samples, sr = audio
                self._play_with_mute_guard(samples, sr)
                return
            if pyttsx3 is not None:
                engine = pyttsx3.init()
                engine.setProperty("rate", 160)
                engine.say(text)
                engine.runAndWait()
                engine.stop()
                self._pre_roll.clear()
                self._utterance_frames = []
                self._is_speaking = False
        finally:
            if pause_mic:
                time.sleep(0.15)
                self._paused_for_tts = False

    def _speak_persian(self, text):
        pause_mic = bool(self.cfg.get("pause_mic_during_tts", False))
        if pause_mic:
            self._paused_for_tts = True
        try:
            rate = (self.cfg.get("tts_rate") or "+0%").strip()
            for voice in PERSIAN_VOICES:
                audio = edge_tts_to_audio(self.cfg, text, voice, rate)
                if audio is not None:
                    samples, sr = audio
                    self._play_with_mute_guard(samples, sr)
                    return
            if pyttsx3 is not None:
                engine = pyttsx3.init()
                engine.setProperty("rate", 160)
                engine.say(text)
                engine.runAndWait()
                engine.stop()
                self._pre_roll.clear()
                self._utterance_frames = []
                self._is_speaking = False
        finally:
            if pause_mic:
                time.sleep(0.15)
                self._paused_for_tts = False

    def test_connection(self):
        import concurrent.futures
        results = ["✅ موتور رایگان بدون کلید فعال است"]

        def _audio():
            try:
                dev_idx = self._input_device_index()
                in_name = get_device_name(dev_idx)
                out_idx = self._output_device_index()
                out_name = get_device_name(out_idx)
                return f"✅ ورودی: {in_name} | خروجی TTS: {out_name}"
            except Exception as e:
                return f"❌ دستگاه صدا: {e}"

        def _mic_live():
            try:
                dev_idx = self._input_device_index()
                native_sr = get_device_samplerate(dev_idx)
                seconds = 0.8
                n = int(native_sr * seconds)
                rec = sd.rec(n, samplerate=native_sr, channels=1, dtype="float32", device=dev_idx)
                sd.wait()
                rms = float(np.sqrt(np.mean(np.square(rec)) + 1e-12))
                pct = min(100, int(rms * 900))
                if pct > 0:
                    return f"✅ میکروفون فعال است (سطح دریافتی: {pct}%)"
                return "⚠️ میکروفون باز شد ولی صدا دریافت نشد (میکروفون یا VoiceMeeter را بررسی کن)"
            except Exception as e:
                return f"❌ تست میکروفون: {e}"

        def _ai_translate():
            try:
                out = pollinations_translate(self.cfg, "سلام", "fa_to_tk")
                return f"✅ هوش مصنوعی رایگان متصل است → {out[:40]}"
            except Exception as e:
                return f"❌ هوش مصنوعی رایگان: {e}"

        def _mymemory():
            try:
                out = mymemory_translate(self.cfg, "سلام", "fa_to_tk")
                return f"✅ MyMemory پشتیبان متصل است → {out[:40]}"
            except Exception as e:
                return f"❌ MyMemory: {e}"

        def _speech():
            try:
                silence = np.zeros(8000, dtype=np.float32)
                pcm16 = (silence * 32767.0).astype("<i2").tobytes()
                url = (
                    "https://www.google.com/speech-api/v2/recognize?client=chromium"
                    f"&lang=fa-IR&key={GOOGLE_SPEECH_KEY}&output=json"
                )
                http_request(
                    "POST", url, self.cfg, data=pcm16,
                    headers={"Content-Type": "audio/l16; rate=16000; channels=1"},
                    timeout=10,
                )
                return "✅ Google Speech (تشخیص صدا) متصل است"
            except Exception as e:
                return f"❌ Google Speech: {e}"

        def _edge():
            if edge_tts is None:
                return "❌ edge-tts نصب نیست"
            audio = edge_tts_to_audio(self.cfg, "Salam", "tr-TR-EmelNeural", "+0%")
            if audio is not None:
                return "✅ Edge TTS آماده است"
            return "❌ Edge TTS وصل نشد"

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            for f in [
                ex.submit(fn)
                for fn in (_audio, _mic_live, _ai_translate, _mymemory, _speech, _edge)
            ]:
                try:
                    results.append(f.result(timeout=20))
                except Exception as e:
                    results.append(f"❌ خطا: {e}")
        return "\n".join(results)
