"""Original FX recipes and parameter ranges shared with the portable player."""

NOTES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
SCALES = {
    "chromatic": tuple(range(12)),
    "major": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "harmonic-minor": (0, 2, 3, 5, 7, 8, 11),
    "melodic-minor": (0, 2, 3, 5, 7, 9, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "major-pentatonic": (0, 2, 4, 7, 9),
    "minor-pentatonic": (0, 3, 5, 7, 10),
}
CHOICES = {
    "tune_key": NOTES,
    "tune_scale": tuple(SCALES),
    "preserve_formants": ("off", "on"),
    "band_monitor": ("all", "low", "mid", "high"),
}
CHOICE_ALIASES = {
    "tune_key": {"db": 1, "eb": 3, "gb": 6, "ab": 8, "bb": 10,
                 "cb": 11, "b#": 0, "e#": 5, "fb": 4},
    "tune_scale": {"natural-minor": 2, "aeolian": 2, "ionian": 1},
    "preserve_formants": {"true": 1, "false": 0},
    "band_monitor": {"mix": 0, "bass": 1, "treble": 3},
}
UNITS = {"pitch": "st", "formant": "st", "retune_ms": "ms", "gain": "dB", "pan_rate": "Hz",
         "chorus_rate": "Hz", "chorus_depth": "ms", "delay_time": "ms", "reverb_decay": "s"}

BAND_NAMES = ("low", "mid", "high")
UNITS.update({"low_split": "Hz", "high_split": "Hz", "band_window": "ms", "band_release": "ms",
              "band_knee": "dB", **{f"{band}_{knob}": unit for band in BAND_NAMES
                                   for knob, unit in (("threshold", "dB"), ("ratio", ":1"), ("trim", "dB"))}})

AMOUNTS = (
    "chorus", "delay", "room", "drive", "tremolo", "robot", "deess", "tune",
    "vocoder", "tapestop", "bitcrush", "reverb", "convolve", "noise", "wobble", "loss",
)
# Store defaults with ranges so both engines can read legacy sparse racks.
CONTROLS = {
    **dict.fromkeys(AMOUNTS, (0, 100, 0)),
    "pitch": (-12, 12, 0),
    "formant": (-12, 12, 0),
    "retune_ms": (0, 250, 35),
    **{name: (0, len(choices) - 1, 0) for name, choices in CHOICES.items()},
    "chorus_rate": (.1, 5, .72),
    "chorus_depth": (0, 12, 4),
    "delay_time": (10, 450, 225),
    "delay_repeats": (0, 80, 56),
    "room_size": (25, 210, 100),
    "reverb_decay": (.15, 8, 1.8),
    "convolve_size": (25, 200, 100),
    "balance": (-100, 100, 0),
    "auto_pan": (0, 100, 0),
    "pan_rate": (.05, 12, .5),
    "center_cancel": (0, 100, 0),
    "swap": (0, 100, 0),
    "soft_clip": (0, 100, 0),
    "multiband": (0, 100, 0),
    "low_split": (40, 800, 200),
    "high_split": (1000, 12000, 3000),
    "band_window": (1, 100, 10),
    "band_release": (10, 2000, 150),
    "band_knee": (0, 24, 6),
    **{f"{band}_{knob}": bounds for band in BAND_NAMES for knob, bounds in (
        ("threshold", (-60, 0, -18)), ("ratio", (1, 20, 2)), ("trim", (-24, 12, 0)),
    )},
    "width": (0, 175, 100),
    "mix": (0, 100, 100),
    "gain": (-24, 6, 0),
}

# Original settings. The Room effect uses cross-fed reflections, while
# Convolve applies an independent, synthetic stereo finite impulse response.
PRESET_GROUPS = {
    "Essentials": {
        "dry": {},
        "level-trim": {"gain": -6},
        "mono-check": {"width": 0},
        "side-tame": {"width": 72},
        "wide-stereo": {"width": 135, "gain": -2},
    },
    "Stereo and dynamics": {
        "swap-speakers": {"swap": 100},
        "side-solo": {"center_cancel": 100},
        "backing-bed": {"center_cancel": 75, "room": 12},
        "bias-left": {"balance": -50},
        "bias-right": {"balance": 50},
        "slow-orbit": {"auto_pan": 80, "pan_rate": .18},
        "ping-pong-pan": {"auto_pan": 100, "pan_rate": 2, "delay": 34, "delay_time": 250},
        "rotor": {"auto_pan": 94, "pan_rate": 6.8, "tremolo": 30},
        "soft-peak": {"soft_clip": 90},
        "crushed-bus": {"soft_clip": 98, "drive": 34, "mix": 60},
    },
    "Multiband dynamics": {
        "glue-bus": {"multiband": 72, "mid_ratio": 1.4, "high_ratio": 1.6, "band_knee": 12, "band_release": 260},
        "low-guard": {"multiband": 100, "low_split": 150, "low_threshold": -27, "low_ratio": 5,
                      "mid_ratio": 1, "high_ratio": 1, "band_window": 4},
        "presence-tame": {"multiband": 100, "low_ratio": 1, "mid_threshold": -25, "mid_ratio": 3,
                          "high_ratio": 1, "low_split": 480, "high_split": 4500},
        "bright-tame": {"multiband": 100, "low_ratio": 1, "mid_ratio": 1, "high_threshold": -38,
                        "high_ratio": 6, "high_split": 4600, "band_window": 2, "band_release": 70},
        "parallel-punch": {"multiband": 42, "low_ratio": 4, "mid_ratio": 6, "high_ratio": 3,
                           "low_trim": 3, "mid_trim": 4, "high_trim": 2, "band_window": 18, "band_release": 90},
        "smile-eq": {"multiband": 100, "low_ratio": 1, "mid_ratio": 1, "high_ratio": 1,
                     "low_trim": 2, "mid_trim": -3, "high_trim": 2, "gain": -2},
        "bass-check": {"multiband": 100, "band_monitor": 1, "low_ratio": 1},
        "mid-check": {"multiband": 100, "band_monitor": 2, "mid_ratio": 1},
        "treble-check": {"multiband": 100, "band_monitor": 3, "high_ratio": 1},
    },
    "Rooms and reflections": {
        "vocal-booth": {"deess": 65, "room": 13},
        "cavern": {"room": 85, "delay": 28},
        "close-ambience": {"room": 20, "room_size": 36},
        "small-studio": {"room": 26, "room_size": 55},
        "wooden-room": {"room": 33, "room_size": 75, "width": 87},
        "stairwell": {"room": 48, "room_size": 125, "delay": 12, "delay_time": 90},
        "dark-hall": {"room": 21, "room_size": 150, "reverb": 44, "reverb_decay": 3.4, "loss": 30},
        "bright-hall": {"room": 21, "room_size": 194, "reverb": 49, "reverb_decay": 2.7, "width": 126},
        "modulated-hall": {"reverb": 46, "reverb_decay": 4.8, "chorus": 29, "chorus_rate": .32},
        "tight-chamber": {"room": 19, "reverb": 31, "reverb_decay": .72},
        "bright-plate": {"reverb": 42, "reverb_decay": 1.85, "width": 118, "room_size": 85},
        "cathedral-wash": {"reverb": 61, "reverb_decay": 6.8, "delay": 22, "delay_time": 245, "gain": -3},
        "shutter-room": {"room": 62, "room_size": 47, "tremolo": 40},
        "cabinet-ir": {"convolve": 78, "convolve_size": 27, "loss": 35},
        "tight-ir": {"convolve": 37, "convolve_size": 49},
        "diffuse-ir": {"convolve": 52, "convolve_size": 100},
        "wide-ir": {"convolve": 50, "convolve_size": 141, "width": 132},
        "distant-ir": {"convolve": 63, "convolve_size": 192, "gain": -3},
        "hybrid-space": {"convolve": 26, "convolve_size": 137, "room": 17, "room_size": 175, "reverb": 29},
    },
    "Delay and motion": {
        "choir": {"chorus": 62, "room": 33},
        "subtle-double": {"chorus": 22, "chorus_rate": .38, "chorus_depth": 2},
        "slow-ensemble": {"chorus": 58, "chorus_rate": .27, "chorus_depth": 6},
        "liquid-chorus": {"chorus": 68, "chorus_rate": 1.15, "chorus_depth": 8},
        "radio-double": {"chorus": 38, "chorus_rate": 1.7, "chorus_depth": 2, "width": 80},
        "slapback": {"delay": 43, "delay_time": 82, "delay_repeats": 0},
        "double-slap": {"delay": 35, "delay_time": 115, "delay_repeats": 62},
        "tight-echo": {"delay": 28, "delay_time": 146, "delay_repeats": 38},
        "tape-echo": {"delay": 47, "delay_time": 285, "delay_repeats": 67, "wobble": 17, "loss": 20},
        "dub-echo": {"delay": 61, "delay_time": 392, "delay_repeats": 76, "loss": 33, "gain": -3},
        "washed-echo": {"delay": 47, "delay_time": 338, "delay_repeats": 53, "room": 47, "room_size": 168},
        "gentle-tremolo": {"tremolo": 25, "gain": -1},
        "deep-tremolo": {"tremolo": 80},
        "vibrato": {"wobble": 62, "chorus_depth": 6, "chorus_rate": 1.35},
    },
    "Tape and digital color": {
        "cassette": {"drive": 38, "chorus": 15},
        "bit-sampler": {"bitcrush": 75},
        "oxide-press": {"drive": 14, "loss": 12, "gain": -2},
        "dusty-tape": {"noise": 18, "wobble": 20, "loss": 29, "drive": 13},
        "warped-cassette": {"noise": 24, "wobble": 48, "loss": 30, "width": 82, "drive": 21},
        "worn-portable": {"noise": 33, "wobble": 32, "loss": 57, "width": 25},
        "soft-focus": {"loss": 34, "chorus": 14, "room": 13},
        "late-night-radio": {"loss": 59, "drive": 10, "width": 15, "noise": 9},
        "codec-crumble": {"bitcrush": 57, "loss": 27, "width": 68},
        "pocket-sampler": {"bitcrush": 42, "drive": 21, "width": 88},
        "handheld-game": {"bitcrush": 66, "drive": 10, "width": 0},
        "digital-decay": {"bitcrush": 61, "delay": 21, "delay_time": 320, "loss": 26},
        "saturated-bass": {"drive": 30, "loss": 13, "gain": -6},
        "parallel-grit": {"drive": 76, "bitcrush": 35, "mix": 22},
        "tape-stop": {"tapestop": 76},
    },
    "Voice and special FX": {
        "robot": {"robot": 75, "drive": 10},
        "subvoice": {"pitch": -5, "room": 12},
        "bright-voice": {"pitch": 3, "chorus": 20},
        "chromatic": {"tune": 100, "room": 10},
        "natural-tune": {"tune": 70, "retune_ms": 65, "preserve_formants": 1},
        "hard-tune": {"tune": 100, "retune_ms": 8, "preserve_formants": 1},
        "formant-up": {"formant": 3},
        "formant-down": {"formant": -3},
        "synth-voice": {"vocoder": 95, "chorus": 15},
        "clear-dialogue": {"deess": 43, "width": 85},
        "close-narrator": {"deess": 55, "drive": 4, "width": 65, "gain": -3},
        "whisper-space": {"deess": 35, "convolve": 40, "convolve_size": 120},
        "octave-down": {"pitch": -12, "mix": 52},
        "octave-up": {"pitch": 12, "mix": 38},
        "ghost-double": {"pitch": -3, "delay": 35, "delay_time": 162, "mix": 43},
        "quiet-android": {"robot": 30, "vocoder": 49, "mix": 59},
        "voice-on-wire": {"robot": 14, "drive": 22, "loss": 52, "width": 0},
    },
}


def control_description(key):
    low, high, default = CONTROLS[key]
    label = key.replace("_", "-")
    if key in CHOICES:
        options = CHOICES[key]
        return f"{label}: {' / '.join(options)} (default {options[default]})"
    return f"{label}: {low:g}–{high:g} {UNITS.get(key, '%')} (default {default:g})"


def control_value(key, value):
    if key in CHOICES:
        return CHOICES[key][int(value)]
    return f"{value:g}"
