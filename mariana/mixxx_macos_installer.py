"""Install the publisher's pinned Mixxx disk image for the current Mac user."""
from __future__ import annotations

import ctypes
import hashlib
import os
import platform
import shutil
import stat
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from .package_folders import retain_package

# https://mixxx.org/download/ and https://formulae.brew.sh/api/cask/mixxx.json
_PACKAGES = {
    "arm64": ("mixxx-2.5.6-macosarm.dmg", "f724cd8b0048a60963f11694acbffb2438a89c1cf732117559ac3031f8486e27"),
    "x86_64": ("mixxx-2.5.6-macosintel.dmg", "2a4bfc0c5813edd6acdf042b519a8d81f414e44b03490e5a5faee2e28bcaa450"),
}
_MAX_BYTES = 96 * 1024 * 1024


class MacInstallError(ValueError):
    """A disk-image installation could not be completed."""


class DmgDownloadUnavailable(MacInstallError):
    """A network failure for which the user can supply the same verified disk image."""


def mac_package() -> tuple[str, str]:
    try:
        package = _PACKAGES[platform.machine().lower()]
    except KeyError:
        raise MacInstallError("The Mixxx disk image requires an Intel or Apple Silicon Mac.") from None
    version, _, _ = platform.mac_ver()
    if version and int(version.split(".")[0]) < 11:
        raise MacInstallError("Mixxx 2.5.6 requires macOS 11 or later.")
    return package


def _run(*command: str) -> None:
    try:
        subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=300, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        raise MacInstallError(f"macOS could not complete {Path(command[0]).name} ({command[1]}).") from error


def _download(target: Path, filename: str) -> None:
    # Ignore the user's curlrc. Limit transfer size and wall time and retain TLS verification.
    url = f"https://downloads.mixxx.org/releases/2.5.6/{filename}"
    command = ("/usr/bin/curl", "--disable", "--fail", "--silent", "--location", "--proto", "=https",
               "--proto-redir", "=https", "--max-time", "480", "--max-filesize", str(_MAX_BYTES),
               "--output", str(target), url)
    result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, timeout=500, check=False)
    if result.returncode in (5, 6, 7, 18, 22, 28, 52, 55, 56):
        raise DmgDownloadUnavailable("The Mixxx disk image download was unavailable.")
    if result.returncode:
        raise MacInstallError(f"curl could not safely download Mixxx (exit {result.returncode}).")


def _stage(source: Path, target: Path, digest: str) -> None:
    if source.is_symlink() or not source.is_file():
        raise MacInstallError("Choose an ordinary Mixxx disk image file.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(source, flags), "rb") as reader, target.open("xb") as writer:
        info = os.fstat(reader.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_BYTES:
            raise MacInstallError("The selected file is not an expected Mixxx disk image.")
        # Hash the private staged copy that will actually be mounted.
        remaining = _MAX_BYTES
        checksum = hashlib.sha256()
        while chunk := reader.read(1024 * 1024):
            remaining -= len(chunk)
            if remaining < 0:
                raise MacInstallError("The disk image exceeded its expected size.")
            checksum.update(chunk)
            writer.write(chunk)
        if checksum.hexdigest() != digest:
            raise MacInstallError("The Mixxx disk image failed SHA-256 verification.")


def _publish(bundle: Path, destination: Path) -> None:
    # BSD renamex_np with RENAME_EXCL publishes a complete app without replacing a competing install.
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(os.fsencode(bundle), os.fsencode(destination), 4) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(destination))


def _install_image(image: Path, folder: Path) -> None:
    destination = folder / "Mixxx.app"
    folder.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(destination):
        raise MacInstallError(f"A Mixxx.app already exists in {folder}. Choose another application folder.")
    with tempfile.TemporaryDirectory(prefix=".mariana-mixxx-", dir=folder) as staging:
        bundle = Path(staging) / "Mixxx.app"
        # Keep mount outside recursive cleanup and publish only after detaching succeeds.
        mount = Path(tempfile.mkdtemp(prefix="mariana-mixxx-volume-"))
        try:
            _run("/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", str(mount), str(image))
            try:
                _run("/usr/bin/ditto", str(mount / "Mixxx.app"), str(bundle))
                _run("/usr/bin/codesign", "--verify", "--deep", "--strict", str(bundle))
                _run("/usr/sbin/spctl", "--assess", "--type", "execute", str(bundle))
                binary_dir = bundle / "Contents" / "MacOS"
                if not any((binary_dir / name).is_file() and os.access(binary_dir / name, os.X_OK)
                           for name in ("mixxx", "Mixxx")):
                    raise MacInstallError("The disk image did not supply the Mixxx executable.")
            finally:
                _run("/usr/bin/hdiutil", "detach", str(mount))
        finally:
            if not os.path.ismount(mount):
                mount.rmdir()
        _publish(bundle, destination)


def install_disk_image(progress: Callable[[str], None], *, download_dir: Path | None = None,
                       install_dir: Path | None = None, local_dmg: Path | None = None) -> None:
    filename, digest = mac_package()
    with tempfile.TemporaryDirectory(prefix="mariana-mixxx-") as staging:
        scratch = Path(staging)
        package = scratch / filename
        progress(f"Preparing the verified {filename} for this Mac…")

        if local_dmg is not None:
            _stage(local_dmg, package, digest)

        def fetch(target: Path) -> None:
            if local_dmg is None:
                _download(target, filename)
            else:
                shutil.copyfile(package, target)

        if download_dir is not None:
            retained = retain_package(download_dir, filename, digest, fetch)
            if local_dmg is None:
                _stage(retained, package, digest)
        elif local_dmg is None:
            received = scratch / "download.dmg"
            _download(received, filename)
            _stage(received, package, digest)
        progress("Disk image verified. Checking and installing the Mixxx app bundle…")
        _install_image(package, install_dir if install_dir is not None else Path.home() / "Applications")
