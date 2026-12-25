# -*- mode: python ; coding: utf-8 -*-
import os
import shutil
import runpy
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = Path.cwd()
browser_assets = runpy.run_path(str(root / "mariana" / "browser_assets.py"))
BROWSER_SURFACE_ASSETS = browser_assets["BROWSER_SURFACE_ASSETS"]
desktop_layout_resources = browser_assets["desktop_layout_resources"]
XTERM_ASSETS = browser_assets["XTERM_ASSETS"]
xterm_resources = browser_assets["xterm_resources"]

terminal_stage = root / "build" / "mariana-xterm-assets"
terminal_stage.mkdir(parents=True, exist_ok=True)
datas = [
    *collect_data_files("holidays"),
    (str(root / "desktop" / "culture_sources.json"), "desktop"),
    *[(str(root / "web" / "player" / name), "web/player")
      for name in ("studio-desk.js", "studio-desk.css", "command-input.js", "command-input.css", "effect-studio.js", "effect-worklet.js", "strudel-pattern.js", "companion.html", "programme.js", "region.js", "device.css", "companion.js", "companion.css", "companion-flow.js", "video-filters.js",
                   "forward-graph.js", "companion-console.js", "companion-console.css", "companion-home.js", "companion-home.css",
                   "companion-collections.js", "companion-collections.css", "companion-similar.js", "companion-similar.css",
                   "companion-explore.js", "companion-explore.css", "platform.js", "player.css", "share-link.html", "snap-share.html", "public-share.js")],
    (str(root / "version.json"), "."),
    *[(str(root / "mariana" / name), "mariana")
      for name in ("command_grammar_core.json", "command_grammar_studio.json", "effect_plugin.py")],
    (str(root / "mariana" / "tone_bank.json"), "mariana"),
    (str(root / "mariana" / "video_filters.json"), "mariana"),
    (str(root / "mariana" / "pulse_presets.json"), "mariana"),
    (str(root / "mariana" / "theme_presets.json"), "mariana"),
    (str(root / "mariana" / "connection_providers.json"), "mariana"),
    (str(root / "settings" / "system.toml"), "settings"),
    (str(root / "settings" / "settings.yml.default"), "settings"),
    (str(root / "lib.lib"), "."),
    (str(root / "user" / "user_data.yml"), "user"),
    (str(root / "res"), "res"),
    (str(root / "tools" / "render_strudel.mjs"), "tools"),
    (str(root / "tools" / "manifest.json"), "tools"),
    (str(root / "tools" / "bootstrap-manifest.json"), "tools"),
]

datas += [(str(root / "web" / "player" / name), "web/player") for name in BROWSER_SURFACE_ASSETS]
datas += [(str(path), str(path.parent.relative_to(root)))
          for _name, path, _mime in desktop_layout_resources(root)]
for name, (relative, _mime) in XTERM_ASSETS.items():
    source = xterm_resources(root) / relative
    if source.is_file():
        target = terminal_stage / name
        shutil.copyfile(source, target)
        datas.append((str(target), "web/player/terminal-xterm"))

a = Analysis(
    [str(root / "main.py")],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        *collect_submodules("holidays"),
        "sounddevice",
        "yt_dlp",
        "watchdog.observers",
        "pypresence",
        "beta.YT_query",
        "beta.IPrint",
        "beta.podcasts",
        "lyrics_provider.get_lyrics",
    ] + (["comtypes", "pycaw.pycaw", "rtmidi"] if os.name == "nt" else []),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pedalboard"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="mariana-cli",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
)
