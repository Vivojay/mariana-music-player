"""Observe capture *state*, never record samples. Only affect local programme output."""
from __future__ import annotations

import ctypes as c
import json
import shutil
import subprocess
import sys
import threading
import uuid
from contextlib import ExitStack

import numpy as np


def _windows():
    if sys.platform != "win32":
        raise OSError("WASAPI capture detection requires Windows.")
    # WASAPI, eCapture only. Use the public COM interfaces without a pywin32 dependency.
    ole = c.OleDLL("ole32")
    ole.CoInitializeEx(None, 0)  # MTA on this worker
    ptr, uint = c.c_void_p, c.c_uint32

    def guid(text):
        return c.create_string_buffer(uuid.UUID(text).bytes_le)

    def call(obj, slot, *args):
        address = c.cast(obj, c.POINTER(c.POINTER(ptr)))[0][slot]
        invoke = c.WINFUNCTYPE(c.c_long, ptr, *(type(arg) for arg in args))(address)
        code = invoke(obj, *args)
        if code < 0:
            raise OSError("Capture state unavailable")

    def child(stack, obj, slot, *args):
        result = ptr()
        call(obj, slot, *args, c.pointer(result))
        if not result:
            raise OSError("Missing capture interface")
        stack.callback(call, result, 2)
        return result

    def count(obj):
        n = uint()
        call(obj, 3, c.pointer(n))
        return range(n.value)

    try:
        with ExitStack() as root:
            devices = ptr()
            ole.CoCreateInstance(guid("bcde0395-e52f-467c-8e3d-c4579291692e"), None, 1,
                                 guid("a95664d2-9614-4f35-a746-de8db63617e6"), c.byref(devices))
            root.callback(call, devices, 2)
            inputs = child(root, devices, 3, uint(1), uint(1))
            manager_id = guid("77aa99a0-1bd6-484f-8bc7-2c654c9a9b6f")
            failed = False
            for i in count(inputs):
                try:
                    with ExitStack() as stack:
                        device = child(stack, inputs, 4, uint(i))
                        manager = child(stack, device, 3, c.cast(manager_id, ptr), uint(1), ptr())
                        sessions = child(stack, manager, 5)
                        for j in count(sessions):
                            session = child(stack, sessions, 4, uint(j))
                            state = uint()
                            call(session, 3, c.pointer(state))
                            if state.value == 1:
                                return True
                except OSError:
                    failed = True
            if failed:
                raise OSError("Some inputs unavailable")
            return False
    finally:
        ole.CoUninitialize()


def _mac():
    # macOS 14.2+ process list. DeviceIsRunningSomewhere also counts playback.
    core = c.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    uint = c.c_uint32

    def prop(obj, selector):
        address = (uint * 3)(int.from_bytes(selector, "big"), int.from_bytes(b"glob", "big"), 0)
        size = uint()
        if core.AudioObjectGetPropertyDataSize(obj, address, 0, None, c.byref(size)) or size.value > 1048576:
            raise OSError("Capture state unavailable")
        values = (uint * (size.value // 4))()
        if size.value % 4 or core.AudioObjectGetPropertyData(obj, address, 0, None, c.byref(size), values):
            raise OSError("Capture state unavailable")
        return values

    for pid in prop(1, b"prs#"):
        try:
            if any(prop(pid, b"piri")):
                return True
        except OSError:  # a process can exit between calls
            continue
    return False


def _linux():
    tool = shutil.which("pactl")
    if not tool:
        raise OSError("Install pactl for PulseAudio or PipeWire")
    result = subprocess.run([tool, "--format=json", "list", "sources"], capture_output=True,
                            check=True, timeout=1)
    return any(item.get("state") == "RUNNING" and not item.get("name", "").endswith(".monitor")
               and item.get("properties", {}).get("device.class") != "monitor"
               for item in json.loads(result.stdout))


class MicDuck:
    def __init__(self, probe=None):
        self.probe = probe or {"win32": _windows, "darwin": _mac, "linux": _linux}.get(sys.platform)
        self.enabled = True
        self.state = "waiting for playback"
        self.active = False
        self.level = 1.
        self.stop = threading.Event()
        self.thread = None
        self.lock = threading.Lock()

    def start(self):
        with self.lock:
            if not self.probe:
                self.state = "system capture detection unavailable"
            elif not self.thread and not self.stop.is_set():
                self.thread = threading.Thread(target=self._poll, daemon=True, name="Mariana input activity")
                self.thread.start()

    def _poll(self):
        while not self.stop.is_set():
            delay = .22
            if self.enabled:
                try:
                    self.active = bool(self.probe and self.probe())
                    self.state = "input active" if self.active else "input idle"
                except Exception:
                    self.active, self.state, delay = False, "capture status unavailable", 4.
            self.stop.wait(delay)

    def close(self):
        self.stop.set()
        self.enabled = False
        if self.thread:
            self.thread.join(timeout=1.3)

    def command(self, args):
        action = " ".join(args).casefold() or "status"
        if action == "off":
            self.enabled = self.active = False
        elif action in {"on", "status"}:
            if action == "on":
                self.enabled = True
            if self.enabled:
                self.start()
        else:
            return "duck on | off | status · This session only. No microphone audio is captured."
        return ("Mic ducking on · " + self.state + " · 25% local volume" if self.enabled else "Mic ducking off")

    def apply(self, outdata, frames, rate):
        # Ramps are sample-continuous across callbacks, including reversals mid-fade.
        target = .25 if self.enabled and self.active else 1.
        if self.level == target == 1. or not frames:
            return
        block = (outdata if isinstance(outdata, np.ndarray) else
                 np.frombuffer(outdata, dtype=np.float32, count=frames * 2).reshape(frames, 2))
        if self.level == target:
            block *= target
            return
        step = .75 / (rate * (.14 if target < self.level else .48))
        delta = np.minimum(np.arange(1, frames+1, dtype=np.float32)*step, abs(target-self.level))
        gain = self.level + (delta if target > self.level else -delta)
        self.level = target if abs(target-self.level) <= step*frames else float(gain[-1])
        block *= gain[:, None]
