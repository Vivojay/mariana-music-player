"""Generate the bundled Mariana skins from the pinned Mixxx layouts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree as ET


class Theme(NamedTuple):
    folder: str
    title: str
    base: str
    description: str
    palette: dict[str, str]
    defaults: dict[str, int]
    stylesheet: str


THEMES = (
    Theme(
        "MarianaStudio", "Mariana Studio", "Deere",
        "Flat graphite controls, mint selection accents and a focused deck-and-library layout.",
        {
            "#0f0f0f": "#11151a", "#141414": "#13181e", "#1a1a1a": "#1a2027",
            "#1e1e1e": "#20262e", "#1f1f1f": "#20262e", "#222222": "#232a33",
            "#333333": "#343e49", "#444342": "#414c59", "#4b4b4b": "#46515e",
            "#5f5f5f": "#596675", "#006596": "#245f54", "#0080be": "#287267",
            "#0081bd": "#287267", "#00abfd": "#62dcb9", "#d2d2d2": "#dce6ee",
            "#d6d6d6": "#dde7ef",
        },
        {"[Skin],show_spinnies": 0, "[Skin],show_samplers": 0, "[Skin],show_effectrack": 0},
        """
#Mixxx, #SkinContainer { background-color: #151a21; }
#Deck1, #Deck2, #Deck3, #Deck4 { background-color: #20262e; }
#DeckTextRow, #DeckTextRowSmall { background-color: #171d24; }
#LibraryContainer WTrackTableView {
  background-color: #171d24;
  alternate-background-color: #1c232b;
  selection-background-color: #245f54;
  selection-color: #f1fffb;
}
#LibraryContainer WTrackTableView::item:selected {
  background-color: #245f54;
  color: #f1fffb;
}
#LibraryContainer WTrackTableViewHeader::section {
  background-color: #232b35;
  color: #dce6ee;
  border: none;
  border-bottom: 1px solid #414c59;
}
""",
    ),
    Theme(
        "MarianaDreamscape", "Mariana Dreamscape", "Tango",
        "Stacked waveforms and compact decks set in sky blue, lavender and indigo.",
        {
            "#000000": "#11162d", "#0f0f0f": "#1b2144", "#101010": "#1d254a",
            "#151515": "#222d56", "#1a1a1a": "#2b3664", "#1e1e1e": "#273258",
            "#222222": "#303b69", "#252525": "#33416e", "#333333": "#415186",
            "#444444": "#53679d", "#4b4b4b": "#4c6196", "#555555": "#5b70a7",
            "#585858": "#6378ac", "#666666": "#7184b7", "#888888": "#a5b4db",
            "#999999": "#b3c2e7", "#d2d2d2": "#dce9fc", "#eeeeee": "#eff4ff",
            "#006596": "#3e5591", "#078dcd": "#72b6f2", "#ff8f00": "#dba9ff",
            "#ff8800": "#c7b2ff", "#ff9900": "#c7b2ff",
        },
        {"[Tango],stacked_waveforms": 1, "[Skin],show_coverart": 1},
        """
#Mixxx, #SkinContainer { background-color: #252d55; }
#DeckContainer, #DeckContainerMini {
  background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1,
      stop:0 #5379ad, stop:0.45 #4a5190, stop:1 #2c315e);
}
#WaveformContainer1, #WaveformContainer2, #WaveformContainer3, #WaveformContainer4 {
  background-color: #17264a;
  border: 1px solid #6c94c6;
  border-radius: 5px;
}
#MixerBar {
  background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
      stop:0 #6d9acc, stop:0.35 #486492, stop:1 #303e70);
  border-top: 1px solid #a4c9f2;
  border-bottom: 1px solid #252a51;
}
#LibraryContainer WTrackTableView {
  background-color: #1b264b;
  alternate-background-color: #222f55;
  selection-background-color: #545f9a;
  selection-color: #ffffff;
}
#LibraryContainer WTrackTableView::item:selected {
  background-color: #545f9a;
  color: #ffffff;
}
#LibraryContainer WTrackTableViewHeader::section {
  background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1,
      stop:0 #597db0, stop:1 #344674);
  color: #f0f7ff;
  border: 1px solid #6688bc;
}
""",
    ),
)

COLOR = re.compile(r"(?<![\w/])#([a-fA-F0-9]{6}|[a-fA-F0-9]{3})(?![\w-])")
STYLE = re.compile(r'<Style src="skins:[^"]+/style\.qss"[^>]+/>')
LICENSE = "https://creativecommons.org/licenses/by-sa/3.0/"


def recolor(stylesheet: str, palette: dict[str, str]) -> str:
    def substitute(match: re.Match[str]) -> str:
        key = match[1].lower()
        if len(key) == 3:
            key = "".join(channel * 2 for channel in key)
        return palette.get(f"#{key}", match[0])

    # Resolve artwork against the packaged stock skins on every platform.
    stylesheet = stylesheet.replace("url(skin:/../", "url(skins:")
    return COLOR.sub(substitute, stylesheet)


def render(skins: Path, theme: Theme) -> tuple[str, str, str]:
    base = skins / theme.base
    xml = (base / "skin.xml").read_text(encoding="utf-8")
    manifest = ET.fromstring(xml).find("manifest")
    if manifest is None or manifest.findtext("title") != theme.base:
        raise ValueError(f"Unrecognized base skin: {base}")
    author = manifest.findtext("author")
    if not author:
        raise ValueError(f"Missing attribution in {base / 'skin.xml'}")

    style_match = STYLE.search(xml)
    if style_match is None:
        raise ValueError(f"Expected a Mixxx 2.5 style in {base / 'skin.xml'}")
    # Preserve the base skin's platform-specific QSS entries. Mixxx loads
    # the appropriate platform file at runtime.
    base_style = f'src="skins:{theme.base}/style.qss"'
    if not style_match[0].startswith(f"<Style {base_style}"):
        raise ValueError(f"Unexpected stylesheet in {base / 'skin.xml'}")
    themed_style = f'src="skins:{theme.folder}/style.qss"'
    xml = STYLE.sub(lambda match: match[0].replace(base_style, themed_style, 1), xml, count=1)
    qss = (base / "style.qss").read_text(encoding="utf-8")
    style = recolor(qss, theme.palette) + theme.stylesheet
    xml = xml.replace(f"<title>{theme.base}</title>", f"<title>{theme.title}</title>", 1)
    xml = re.sub(r"<description>.*?</description>",
                 f"<description>{theme.description}</description>", xml, count=1, flags=re.DOTALL)
    for key, value in theme.defaults.items():
        setting = re.compile(rf'(config_key="{re.escape(key)}">)\d+(</attribute>)')
        xml = setting.sub(lambda match, value=value: f"{match[1]}{value}{match[2]}", xml, count=1)
    generated = ET.fromstring(xml)
    if generated.findtext("./manifest/title") != theme.title or generated.find("Style") is None:
        raise ValueError(f"Could not register {theme.title}.")
    for key, value in theme.defaults.items():
        if generated.findtext(f"./manifest/attributes/attribute[@config_key='{key}']") != str(value):
            raise ValueError(f"Could not set the default for {key} in {theme.title}.")
    notice = (
        f"{theme.title} is an adaptation of {theme.base} by {author}.\n"
        "Base layout and templates: Mixxx (https://github.com/mixxxdj/mixxx).\n"
        "Changes: palette, element styling, skin title and display defaults.\n"
        f"Skin license: Creative Commons Attribution-ShareAlike 3.0 Unported ({LICENSE}).\n"
    )
    return xml, style, notice


def bundle_skins(skins: Path) -> None:
    for theme in THEMES:
        xml, style, notice = render(skins, theme)
        folder = skins / theme.folder
        folder.mkdir(exist_ok=True)
        (folder / "skin.xml").write_text(xml, encoding="utf-8", newline="\n")
        (folder / "style.qss").write_text(style, encoding="utf-8", newline="\n")
        (folder / "ATTRIBUTION.txt").write_text(notice, encoding="utf-8", newline="\n")
