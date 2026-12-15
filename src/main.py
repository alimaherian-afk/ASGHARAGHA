import ctypes
import sys
import threading
import time
import numpy as np
import sounddevice as sd
from pystray import Icon, Menu, MenuItem
from PIL import Image, ImageDraw


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin():
    params = " ".join(f'"{arg}"' for arg in sys.argv)
    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    sys.exit(0)


class AudioBridge:
    def __init__(self):
        self.mode = "idle"
        self.running = True
        self.sample_rate = 48000
        self.block_size = 1024
        self.gain = 1.35

    def find_device(self, keywords, kind="input"):
        devices = sd.query_devices()
        for idx, dev in enumerate(devices):
            name = dev["name"].lower()
            if kind == "input" and dev["max_input_channels"] > 0:
                if any(k in name for k in keywords):
                    return idx
            if kind == "output" and dev["max_output_channels"] > 0:
                if any(k in name for k in keywords):
                    return idx
        return None

    def audio_worker(self):
        cable_in = self.find_device(["cable input", "vb-cable"], "output")
        default_mic = sd.default.device[0]

        while self.running:
            try:
                if self.mode == "listen_system":
                    time.sleep(0.1)
                elif self.mode == "speak_mic" and cable_in is not None and default_mic is not None:
                    with sd.Stream(
                        samplerate=self.sample_rate,
                        blocksize=self.block_size,
                        device=(default_mic, cable_in),
                        channels=1,
                        dtype="float32",
                    ) as stream:
                        while self.mode == "speak_mic" and self.running:
                            data, _ = stream.read(self.block_size)
                            boosted = np.clip(data * self.gain, -1.0, 1.0)
                            stream.write(boosted)
                else:
                    time.sleep(0.1)
            except Exception:
                time.sleep(0.5)

    def set_mode(self, new_mode):
        self.mode = new_mode


def create_tray_icon(bridge: AudioBridge):
    img = Image.new("RGB", (64, 64), (20, 24, 32))
    draw = ImageDraw.Draw(img)
    draw.ellipse((14, 14, 50, 50), fill=(0, 180, 216))

    def on_listen(icon, item):
        bridge.set_mode("listen_system")

    def on_speak(icon, item):
        bridge.set_mode("speak_mic")

    def on_idle(icon, item):
        bridge.set_mode("idle")

    def on_exit(icon, item):
        bridge.running = False
        icon.stop()

    menu = Menu(
        MenuItem("حالت ۱: شنیدن صدای سیستم/طرف مقابل", on_listen),
        MenuItem("حالت ۲: ارسال صدای من (میکروفون شفاف)", on_speak),
        MenuItem("توقف / بی‌صدا", on_idle),
        MenuItem("خروج", on_exit),
    )
    return Icon("VoiceBridge", img, "Voice Bridge (Admin)", menu)


def main():
    if not is_admin():
        relaunch_as_admin()

    bridge = AudioBridge()
    t = threading.Thread(target=bridge.audio_worker, daemon=True)
    t.start()

    icon = create_tray_icon(bridge)
    icon.run()


if __name__ == "__main__":
    main()
