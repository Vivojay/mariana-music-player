"""Run on an empty virtual X display. Compare queued file, native prompt, PCM and actual Tk pixels."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image


class ClockedOutput:
    def __init__(self, *, samplerate, channels, callback, blocksize, **unused):
        self.period = blocksize / samplerate
        self.buffer = np.zeros((blocksize, channels), np.float32)
        self.callback = callback
        self.stopped = threading.Event()
        self.worker = threading.Thread(target=self.capture, daemon=True)

    def start(self):
        self.worker.start()

    def capture(self):
        deadline = time.monotonic()
        while not self.stopped.is_set():
            self.callback(self.buffer, len(self.buffer), None, None)
            pcm.append(self.buffer[:, 0].copy())
            deadline += self.period
            self.stopped.wait(max(0, deadline - time.monotonic()))

    def stop(self):
        self.stopped.set()
        if self.worker.is_alive():
            self.worker.join(2)

    close = stop


pcm = deque(maxlen=40)
tones = {"Amber": 440, "Forest": 660, "Ocean": 880}
colors = {"Amber": "red", "Forest": "green", "Ocean": "blue"}


def tone(rate):
    if len(pcm) < 8:
        return 0
    segment = np.concatenate(list(pcm)[-8:])
    if np.max(abs(segment)) < .001:
        return 0
    return round(np.argmax(abs(np.fft.rfft(segment * np.hanning(len(segment))))) * rate / len(segment), 1)


def picture():
    raw = subprocess.check_output(["import", "-window", "root", "-resize", "64x48!", "ppm:-"], timeout=5)
    rgb = np.asarray(Image.open(BytesIO(raw)).convert("RGB")).astype(float)
    counts = []
    for i in range(3):
        channel = rgb[:, :, i]
        counts.append(np.count_nonzero((channel > 60) & (channel > 1.8 * rgb[:, :, (i + 1) % 3])
                                       & (channel > 1.8 * rgb[:, :, (i + 2) % 3])))
    color = ("Amber", "Forest", "Ocean")[np.argmax(counts)] if max(counts) > 100 else None
    return color, int(np.count_nonzero(rgb.min(axis=2) > 190))


def fixtures(folder):
    for name, color in colors.items():
        source = f"color=c={color}:s=320x180:r=25:d=35,drawbox=x=10:y=10:w=80:h=80:c=white:t=fill:enable='lt(mod(t,1),0.5)'"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", source,
                        "-f", "lavfi", "-i", f"sine=frequency={tones[name]}:duration=35:sample_rate=48000",
                        "-c:v", "libx264", "-threads", "1", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", str(folder / (name + ".mp4"))], check=True)


def verify(app, profile, files, indexed):
    from mariana.output_devices import OutputDeviceInfo

    controller = app.vas.controller
    controller.output_factory = ClockedOutput
    controller.output_device_provider = lambda: OutputDeviceInfo("capture", "Capture", None, "Capture", "test")
    app.visible = True
    results = []

    def expect(command, name):
        deadline = time.monotonic() + 12
        matches = []
        while time.monotonic() < deadline:
            snap, row = controller.snapshot(), app.QUEUE.current()
            label = re.sub(r"\x1b\[[0-9;]*m", "", app.prompt_text())
            color, white = picture()
            freq = tone(app.SAMPLE_RATE)
            if (row and snap.media and name in row.media.original_uri and name in snap.media.original_uri
                    and name in label.splitlines()[0] and "Q " in label and color == name and abs(freq - tones[name]) < 12):
                matches.append(white)
                if len(matches) >= 5 and max(matches) - min(matches) > 15:
                    results.append({"command": command, "track": name, "tone_hz": freq,
                                    "prompt": label.splitlines()[0], "color": color, "motion": True})
                    return
            time.sleep(.12)
        raise AssertionError(f"{command!r} expected {name}, last tone {freq}, picture {color}, prompt {label!r}")

    try:
        if indexed:
            app.LIBRARY.library_file = profile / "qa-roots"
            app.LIBRARY.library_file.write_text(str(files))
            app.LIBRARY.scan("changed")
        for name in ("Amber", "Ocean", "Forest"):
            app.process(f'queue add "{files / (name + ".mp4")}"')
        app.process("queue jump 1")
        app.process("video open")
        expect("queue jump 1", "Amber")
        for command, name in (("next", "Amber"), (".next", "Ocean"), ("prev", "Ocean"), (".prev", "Amber"),
                              ("queue next 2", "Forest"), ("queue previous", "Ocean"), ("queue next 7", "Forest")):
            app.process(command)
            expect(command, name)
        app.process("p")
        app.process("region current start 5")
        app.process("restart")
        time.sleep(.4)
        snap = controller.snapshot()
        assert snap.state.value == "paused" and abs(snap.position - 5) < .15 and tone(app.SAMPLE_RATE) == 0
        app.process("reset")
        snap = controller.snapshot()
        assert snap.state.value == "paused" and abs(snap.position) < .15
        app.process("..")
        expect("..", "Forest")
        assert controller.snapshot().position >= 5
        app.process("crossfade off")
        app.process("autonext on")
        app.process("queue jump 1")
        app.process("seek 34")
        expect("automatic completion", "Ocean")
    finally:
        app.CLI_VIDEO.close()
        controller.close()
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--indexed", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    repo = args.repo.resolve(strict=True)
    os.chdir(repo)
    sys.path.insert(0, str(repo))
    with tempfile.TemporaryDirectory(prefix="mariana-av-test-") as tmp:
        profile = Path(tmp) / "profile"
        profile.mkdir()
        os.environ["MARIANA_DATA_DIR"] = str(profile)
        files = Path(tmp) / "media"
        files.mkdir()
        fixtures(files)
        import main
        evidence = verify(main, profile, files, args.indexed)
        output.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        print(f"{len(evidence)} audio, picture, prompt and queue checks passed.")
