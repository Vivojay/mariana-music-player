"""Find and run the stable Mixxx Flatpak, or install it from an existing user Flathub remote."""
from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .external_app_setup import InstallPlan


APP_ID = "org.mixxx.Mixxx"
STABLE = f"{APP_ID}//stable"
_FLATHUB_URLS = {"https://dl.flathub.org/repo", "https://flathub.org/repo"}


@dataclass(frozen=True)
class FlatpakMixxx:
    binary: Path

    def command(self, sources: Iterable[Path]) -> list[str]:
        paths = [str(Path(source).resolve()) for source in sources]
        if paths:
            # The document portal makes just the selected tracks available across the sandbox boundary.
            return [str(self.binary), "run", "--file-forwarding", STABLE, "@@", *paths, "@@"]
        return [str(self.binary), "run", STABLE]


def _flatpak_binary() -> Path | None:
    for path in (Path("/usr/bin/flatpak"), Path("/usr/local/bin/flatpak")):
        if path.is_file() and os.access(path, os.X_OK):
            return path
    found = shutil.which("flatpak")
    if found:
        path = Path(found)
        if path.is_absolute() and path.parent.resolve() != Path.cwd():
            return path
    return None


def _query(binary: Path, *args: str) -> str | None:
    """Read local Flatpak configuration/installation information without network access."""
    try:
        result = subprocess.run([str(binary), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"}, timeout=5,
                                encoding="utf-8", errors="replace", check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout if result.returncode == 0 else None


def installed_flatpak_mixxx() -> FlatpakMixxx | None:
    binary = _flatpak_binary()
    if binary is not None:
        ref = _query(binary, "info", "--show-ref", STABLE)
        if ref is not None:
            fields = ref.strip().split("/")
            if len(fields) == 4 and fields[:2] == ["app", APP_ID] and fields[2] and fields[3] == "stable":
                return FlatpakMixxx(binary)
    return None


def flatpak_install_plan() -> tuple[InstallPlan, tuple[str, ...]] | None:
    from .external_app_setup import InstallPlan

    binary = _flatpak_binary()
    if binary is None:
        return None
    remotes = _query(binary, "remotes", "--user", "--columns=name,url,options")
    for row in (remotes or "").splitlines():
        fields = row.split("\t")
        if len(fields) < 2:
            continue
        name, url, *options = fields
        flags = " ".join(options).replace(",", " ").split()
        if (name == "flathub" and url.rstrip("/") in _FLATHUB_URLS
                and not {"disabled", "no-gpg-verify"}.intersection(flags)):
            description = ("Install the stable org.mixxx.Mixxx Flatpak for this user from the configured "
                           "Flathub remote. Mixxx lists this package as currently unmaintained. "
                           "Flatpak manages the download and install locations.")
            return (InstallPlan("mixxx", "Flatpak", description),
                    (str(binary), "install", "--user", "--noninteractive", "--assumeyes", "--app", name, STABLE))
    return None
