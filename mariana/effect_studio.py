"""Controls for live output effects, explicit microphone monitoring, and WAV bounces."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from .effect_packages import SUFFIXES, install_package, resolve_package
from .effects import LIMITS, MAX_LAYERS, PRESETS, EffectChain, EffectLayer, Rack, setting
from .fx_presets import CONTROLS, NOTES, PRESET_GROUPS, control_description, control_value
from .pulse_rack import PulseRack

MAX_RACK_BYTES = 512 * 1024


def _make(layers, rate):
    chain = EffectChain(layers, rate)
    return chain if chain.processors else None


def _saved_layer(name, values, bypass=False):
    if (not isinstance(name, str) or not re.fullmatch("[a-z0-9][a-z0-9-]{0,39}", name)
            or type(bypass) is not bool or not isinstance(values, dict)
            or any(k not in LIMITS or type(v) not in (int, float) for k, v in values.items())):
        raise ValueError("Invalid rack file.")
    rack = Rack()
    for key, value in values.items():
        rack = setting(rack, key, str(value))
    return EffectLayer(name, rack, bypass)


class EffectStudio:
    def __init__(self, engine, ffmpeg, directory, *, notify=None):
        self.engine = engine
        self.ffmpeg = ffmpeg
        self.directory = Path(directory)
        self.plugin_directory = self.directory.parent / "plugins"
        self.layers = (EffectLayer("dry", Rack()),)
        self._undo: deque[tuple[EffectLayer, ...]] = deque(maxlen=16)
        self.mic_processor = None
        self.mic = None
        self.lock = threading.RLock()
        self.pulse = PulseRack(engine, self.directory, notify)

    def pulse_request(self, payload):
        with self.lock:
            return self.pulse.request(payload)

    def _has_pulse(self):
        return getattr(self.engine(), "pulse", None) is not None

    def close(self):
        with self.lock:
            self.pulse.persist()
            stream, self.mic = self.mic, None
            if stream is not None:
                try:
                    stream.abort()
                finally:
                    stream.close()
            self.mic_processor = None

    def restore_processor(self):
        with self.lock:
            self.engine().monitor_effect = _make(self.layers, 48000)
            if self._has_pulse():
                self.pulse.processor()

    @property
    def rack(self):
        return self.layers[0].rack

    def _install(self, layers):
        with self.lock:
            prepared = _make(layers, 48000)
            mic = _make(layers, 48000) if self.mic is not None else None
            self.engine().monitor_effect = prepared
            self.mic_processor = mic
            self.layers = tuple(layers)

    def _mic_start(self):
        if self.mic is not None:
            return
        try:
            import sounddevice as sd
        except (ImportError, OSError) as exc:
            raise ValueError("Microphone monitoring requires sounddevice and PortAudio.") from exc
        self.mic_processor = _make(self.layers, 48000)

        def callback(indata, outdata, frames, timing, status):
            monitor = self.mic_processor
            samples = np.repeat(indata[:, :1], 2, axis=1)
            outdata[:] = (monitor.process(samples) if monitor else samples) * .35

        stream = None
        try:
            stream = sd.Stream(samplerate=48000, dtype="float32", channels=(1, 2),
                               callback=callback, blocksize=512)
            stream.start()
        except Exception as exc:
            if stream is not None:
                stream.close()
            self.mic_processor = None
            raise ValueError("Could not open the default microphone and stereo output at 48 kHz. Check device access and availability.") from exc
        self.mic = stream

    def status(self):
        with self.lock:
            layers = self.layers
            output = self.engine().monitor_effect
            mic = self.mic_processor
            values = ["Output FX · " + ("microphone monitoring" if self.mic is not None else "microphone off")]
            if self._has_pulse():
                values.append(self.pulse.status())
        for index, layer in enumerate(layers, 1):
            settings = ", ".join(f"{k.replace('_', '-')} {control_value(k, v)}" for k, v in asdict(layer.rack).items()
                                 if v != CONTROLS[k][2])
            state = "bypassed" if layer.bypass else settings or "dry"
            values.append(f"{index}. {layer.name}: {state}")
        for label, processor in (("Output", output), ("Mic", mic)):
            if processor is not None and processor.peaks:
                readings = " · ".join(
                    f"{index}: {before:.2f} → {after:.2f}" for index, before, after in processor.peaks
                )
                values.append(f"{label} peaks (1.00 = full scale): {readings}")
            if processor is not None:
                for index, reading, correction in processor.tuning:
                    if reading is None:
                        values.append(f"{label} tuning {index}: waiting for a single voiced note")
                    else:
                        hz, note = reading
                        target = NOTES[note % 12] + str(note // 12 - 1)
                        values.append(f"{label} tuning {index}: {hz:.1f} Hz → {target} ({correction*100:+.0f} cents)")
                for index, stage in processor.processors:
                    if stage.multiband is not None:
                        levels = " / ".join(f"{n:.1f}" for n in stage.multiband.reduction)
                        values.append(f"{label} layer {index} gain reduction (low / mid / high) {levels} dB")
            if processor is not None and processor.fault:
                values.append(f"{label}: an effect faulted and is bypassing its input")
        return "\n".join(values)

    @staticmethod
    def _name(name):
        if (not re.fullmatch("[a-z0-9][a-z0-9-]{0,39}", name)
                or re.fullmatch("con|prn|aux|nul|com[0-9]|lpt[0-9]", name)):
            raise ValueError("Use a rack name of 1–40 lowercase letters, digits or hyphens.")
        return name

    def _read_rack(self, path, name):
        if path.is_symlink() or not path.is_file():
            raise ValueError("Rack unavailable.")
        with path.open("rb") as stream:
            payload = stream.read(MAX_RACK_BYTES + 1)
        if len(payload) > MAX_RACK_BYTES:
            raise ValueError("Invalid rack file. Maximum size is 512 KiB.")
        saved = json.loads(payload.decode("utf-8"))
        if not isinstance(saved, dict):
            raise ValueError("Invalid rack file.")
        if "version" not in saved:
            return [_saved_layer(name, saved)], None
        rows = saved.get("layers")
        if (saved["version"] not in (1, 2) or not isinstance(rows, list) or not 1 <= len(rows) <= MAX_LAYERS
                or any(not isinstance(row, dict) or set(row) != {"name", "rack", "bypass"} for row in rows)):
            raise ValueError("Invalid rack file.")
        pulse = saved.get("pulse") if saved["version"] == 2 else None
        if saved["version"] == 2 and not isinstance(pulse, dict):
            raise ValueError("Invalid Pulse rack.")
        return [_saved_layer(row["name"], row["rack"], row["bypass"]) for row in rows], pulse

    def _bin(self):
        folder = self.directory / "deleted-racks"
        if folder.is_symlink() or folder.resolve() != self.directory.resolve() / folder.name:
            raise ValueError("Unavailable rack archive.")
        return folder

    def rack_index(self):
        """Only project validated names, layer order and bypass flags to the desk."""
        rows = []
        with self.lock:
            for path in sorted(self.directory.glob("*.json")):
                try:
                    name = self._name(path.stem)
                    layers, pulse = self._read_rack(path, name)
                except (OSError, ValueError, RecursionError, OverflowError):
                    continue
                rows.append({"name": name, "layers": [item.name + (" (off)" if item.bypass else "")
                                                       for item in layers], "pulse": pulse is not None})
            removed = sorted({path.name.split(".")[0] for path in self._bin().glob("*.json")
                              if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}\.\d+\.json", path.name)
                              and not path.is_symlink() and path.is_file()})
            return {"saved": rows, "removed": removed, "limit": MAX_LAYERS, "undo": bool(self._undo)}

    def _manage_rack(self, args):
        if args == ["racks"]:
            index = self.rack_index()
            listing = [item["name"] + " · " + " / ".join(item["layers"]) for item in index["saved"]]
            if index["removed"]:
                listing.append("Deleted · " + ", ".join(index["removed"]))
            return "\n".join(listing) or "No saved racks. Use fx save NAME."
        action = args[0]
        if len(args) != (3 if action in {"delete", "rename", "copy"} else 2):
            raise ValueError("Use fx delete NAME confirm, fx rename OLD NEW or fx help.")
        name = self._name(args[1])
        path = self.directory / (name + ".json")
        if action in {"save", "create", "update"}:
            if action == "update" or path.exists():
                self._read_rack(path, name)
            if path.is_symlink():
                raise ValueError("Rack unavailable.")
            self.directory.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.directory) as tmp:
                stage = Path(tmp) / "rack.json"
                payload = {"version": 1, "layers": [asdict(layer) for layer in self.layers]}
                if self._has_pulse():
                    payload.update(version=2, pulse=self.pulse.snapshot())
                stage.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                if action == "create":
                    os.link(stage, path)
                else:
                    stage.replace(path)
            return f"Saved rack {name}"
        if action == "restore":
            candidates = sorted(self._bin().glob(f"{name}.*.json"), reverse=True)
            original = next((p for p in candidates if p.stem.split(".", 1)[1].isdigit()), None)
            if original is None:
                raise ValueError("No deleted rack with that name.")
            self._read_rack(original, name)
            os.link(original, path)
            original.unlink()
            return f"Restored rack {name}"
        layers, pulse = self._read_rack(path, name)
        if action == "inspect":
            return "\n".join(f"{i}. {item.name}" + (" (off)" if item.bypass else "")
                             for i, item in enumerate(layers, 1))
        if action == "load":
            if pulse is not None and not self._has_pulse():
                raise ValueError("Invalid or unsupported Pulse rack.")
            if self._has_pulse():
                self.pulse.load(pulse)
            old = self.layers
            self._install(layers)
            self._undo.append(old)
            return self.status()
        if action == "delete":
            if args[2] != "confirm":
                raise ValueError("Use fx delete NAME confirm.")
            folder = self._bin()
            folder.mkdir(exist_ok=True)
            os.link(path, folder / f"{name}.{time.time_ns()}.json")
            path.unlink()
            return f"Removed rack {name}. Undo with fx restore {name}."
        target = self.directory / (self._name(args[2]) + ".json")
        if action == "rename":
            os.link(path, target)
            path.unlink()
            return f"Renamed rack {name} to {args[2]}"
        with tempfile.TemporaryDirectory(dir=self.directory) as tmp:
            stage = Path(tmp) / "copy.json"
            shutil.copyfile(path, stage)
            os.link(stage, target)
        return f"Copied rack {name} to {args[2]}"

    def _edit_layers(self, args):
        action, *values = args
        with self.lock:
            layers = list(self.layers)
            def index(text):
                try:
                    number = int(text)
                except ValueError:
                    number = 0
                if not 1 <= number <= len(layers):
                    raise ValueError(f"Choose layer 1–{len(layers)}.")
                return number - 1

            if action in {"preset", "add"} and len(values) == 1:
                name = values[0]
                if name not in PRESETS:
                    raise ValueError("Unknown rack preset. Try fx presets.")
                layer = EffectLayer(name, PRESETS[name])
                if action == "preset":
                    layers = [layer]
                elif len(layers) == MAX_LAYERS:
                    raise ValueError(f"A rack supports up to {MAX_LAYERS} layers.")
                else:
                    layers.append(layer)
            elif action == "set" and len(values) in (2, 3):
                key, text, *target = values
                position = index(target[0]) if target else 0
                layer = layers[position]
                layers[position] = replace(layer, rack=setting(layer.rack, key, text))
            elif action == "tune" and len(values) in (2, 3):
                key, scale, *target = values
                position = index(target[0]) if target else 0
                layer = layers[position]
                rack = setting(setting(layer.rack, "tune_key", key), "tune_scale", scale)
                layers[position] = replace(layer, rack=replace(rack, tune=rack.tune or 100))
            elif action == "duplicate" and len(values) == 1:
                position = index(values[0])
                if len(layers) >= MAX_LAYERS:
                    raise ValueError(f"A rack supports up to {MAX_LAYERS} layers.")
                layers.insert(position + 1, layers[position])
            elif action in {"replace", "label"} and len(values) == 2:
                position, name = index(values[0]), self._name(values[1])
                if action == "replace" and name not in PRESETS:
                    raise ValueError("Unknown rack preset. Try fx presets.")
                current = layers[position]
                layers[position] = replace(current, name=name, rack=PRESETS[name] if action == "replace" else current.rack)
            elif action == "remove" and len(values) == 1:
                del layers[index(values[0])]
            elif action == "bypass" and len(values) == 1:
                position = index(values[0])
                layers[position] = replace(layers[position], bypass=not layers[position].bypass)
            elif action == "move" and len(values) == 2:
                source, destination = map(index, values)
                layers.insert(destination, layers.pop(source))
            elif action == "off" and not values:
                layers = []
            else:
                raise ValueError("Unknown rack command. Use fx help.")
            old = self.layers
            self._install(layers or [EffectLayer("dry", Rack())])
            if old != self.layers:
                self._undo.append(old)
            if (action == "off" or args == ["preset", "dry"]) and self._has_pulse():
                self.pulse.off()

    def command(self, args):
        if not args or args in (["status"], ["meters"]):
            return self.status()
        if args[0].casefold() == "pulse":
            with self.lock:
                return self.pulse.command(args[1:])
        if args in (["help"], ["?"]):
            return ("fx presets [FILTER] | fx preset NAME | fx add NAME | fx set CONTROL VALUE [LAYER] | "
                    "fx tune KEY SCALE [LAYER] | fx move FROM TO | fx bypass LAYER | fx remove LAYER | fx meters | fx save/load NAME | "
                    "fx duplicate LAYER | fx replace LAYER PRESET | fx label LAYER NAME | fx undo | fx racks | "
                    "fx inspect NAME | fx create NAME | fx update NAME | fx rename OLD NEW | fx copy OLD NEW | "
                    "fx delete NAME confirm | fx restore NAME | fx off | fx mic on/off | fx tempo RATE INPUT OUTPUT.wav | fx plugins | "
                    "fx plugin PLUGIN_OR_NAME INPUT OUTPUT.wav\nfx plugin install NAME ZIP_OR_HTTPS_URL SHA256\n"
                    "fx controls lists ranges and defaults.\n"
                    "fx pulse help | fx pulse open | fx pulse on/off | fx pulse presets (live time and volume)")
        if args == ["controls"]:
            return "\n".join(map(control_description, CONTROLS)) + "\n" + self.pulse.command(["help"])
        if args == ["plugins"]:
            packages = []
            if self.plugin_directory.is_dir():
                packages = sorted(path.name for path in self.plugin_directory.iterdir()
                                  if resolve_package(self.plugin_directory, path.name))
            return ("Built-in live effect: fx pulse help\nInstalled for this profile: " + (" · ".join(packages) or "none")
                    + "\nUse fx plugin install NAME ZIP_OR_HTTPS_URL SHA256 to add a vendor package. "
                    "Use fx plugin NAME INPUT OUTPUT.wav to render it offline.")
        if len(args) == 5 and args[:2] == ["plugin", "install"]:
            _, _, name, source, digest = args
            install_package(self.plugin_directory, name, source, digest)
            return f"Installed {name} for this profile. Run fx plugin {name} INPUT OUTPUT.wav to render."
        if args[0] == "presets":
            query = " ".join(args[1:]).casefold()
            groups = []
            for group, presets in PRESET_GROUPS.items():
                names = [name for name, settings in presets.items()
                         if query.replace("_", "-") in f"{group} {name} {' '.join(settings)}".casefold().replace("_", "-")]
                if names:
                    groups.append(group + ": " + " · ".join(names))
            saved = sorted(path.stem for path in self.directory.glob("*.json")
                           if path.is_file() and re.fullmatch("[a-z0-9][a-z0-9-]{0,39}", path.stem)
                           and query in path.stem)
            if not query or query in "pulse":
                groups.append("Pulse FX: fx pulse presets [time|volume] [FILTER]")
            if saved:
                groups.append("Saved: " + " · ".join(saved))
            return "\n".join(groups) or "No matching presets."
        if args == ["undo"]:
            with self.lock:
                if not self._undo:
                    raise ValueError("No layer edit to undo.")
                self._install(self._undo[-1])
                self._undo.pop()
                return self.status()
        if args[0] in {"save", "load", "create", "update", "copy", "rename", "delete", "restore", "racks", "inspect"}:
            try:
                with self.lock:
                    return self._manage_rack(args)
            except FileExistsError as exc:
                raise ValueError("Rack name in use. Choose another name.") from exc
            except (OSError, UnicodeError, RecursionError, OverflowError) as exc:
                raise ValueError(f"Cannot {args[0]} this rack.") from exc
        if args[0] in {"off", "preset", "add", "set", "tune", "move", "bypass", "remove", "replace", "duplicate", "label"}:
            self._edit_layers(args)
        elif args == ["mic", "on"]:
            with self.lock:
                self._mic_start()
        elif args == ["mic", "off"]:
            self.close()
        elif len(args) == 4 and args[0] in {"tempo", "plugin"}:
            return self._render(*args)
        else:
            raise ValueError("Unknown sound design command. Use fx help.")
        return self.status()

    def _render(self, kind, value, source, target):
        source, target = Path(source).expanduser().resolve(), Path(target).expanduser().resolve()
        if not source.is_file() or not target.parent.is_dir() or target.suffix.lower() != ".wav":
            raise ValueError("Choose an existing input file and a .wav output in an existing directory.")
        if target.exists():
            raise ValueError("Output already exists. Choose a new WAV filename.")
        environment = None
        if kind == "tempo":
            try:
                speed = float(value)
                if not .5 <= speed <= 2:
                    raise ValueError
            except ValueError:
                raise ValueError("Tempo must be between 0.5 and 2.0.") from None
            args = [self.ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(source),
                    "-map", "0:a:0", "-vn", "-af", f"atempo={speed}", "-c:a", "pcm_s16le"]
        else:
            plugin = resolve_package(self.plugin_directory, value) or Path(value).expanduser().resolve()
            if not plugin.exists() or plugin.suffix.lower() not in SUFFIXES:
                raise ValueError("Choose an installed plug-in name, a .vst3 path, or a macOS .component path.")
            helper, environment = _plugin_host()
            args = [*helper, str(plugin), str(source)]
        try:
            with tempfile.TemporaryDirectory(prefix=".mariana-fx-", dir=target.parent) as work:
                bounced = Path(work) / "bounce.wav"
                completed = subprocess.run([*args, str(bounced)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                           stderr=subprocess.DEVNULL, timeout=600,
                                           cwd=Path(__file__).resolve().parents[1], env=environment,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if completed.returncode or not bounced.is_file() or bounced.stat().st_size <= 44:
                    raise ValueError(f"{kind.title()} render failed. Check that the input format and effect are supported.")
                # Install a complete WAV atomically where hard links are available.
                try:
                    os.link(bounced, target)
                except FileExistsError:
                    raise
                except OSError:
                    with target.open("xb") as out:
                        try:
                            with bounced.open("rb") as data:
                                shutil.copyfileobj(data, out)
                        except BaseException:
                            out.close()
                            target.unlink(missing_ok=True)
                            raise
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Rendering timed out. Try a shorter input.") from exc
        except OSError as exc:
            raise ValueError(f"Could not write the effect render: {exc}") from exc
        return f"Saved {target}"


def _plugin_host():
    configured = os.environ.get("MARIANA_PLUGIN_PYTHON")
    frozen = getattr(sys, "frozen", False)
    if configured:
        python = Path(configured).expanduser().resolve()
        if not python.is_file():
            raise ValueError("Point MARIANA_PLUGIN_PYTHON at an installed Python executable with Pedalboard.")
        runner = Path(__file__).resolve().with_name("effect_plugin.py")
        if not runner.is_file():
            raise ValueError("This build lacks the external plug-in helper. Use a newer build or the source checkout.")
        env = os.environ.copy()
        if frozen:
            original = env.pop("LD_LIBRARY_PATH_ORIG", None)
            if original is not None:
                env["LD_LIBRARY_PATH"] = original
            else:
                env.pop("LD_LIBRARY_PATH", None)
        return [str(python), "-I", str(runner)], env
    if frozen:
        raise ValueError("Plug-in rendering is optional. Set MARIANA_PLUGIN_PYTHON to a Python environment with Pedalboard.")
    if importlib.util.find_spec("pedalboard") is None:
        raise ValueError("Plug-in rendering requires the optional Pedalboard package. See docs/SOUND_DESIGN.md.")
    return [sys.executable, "-m", "mariana.effect_plugin"], None
