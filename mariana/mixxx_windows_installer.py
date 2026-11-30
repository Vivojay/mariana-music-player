"""Install the pinned official Mixxx x64 MSI with optional host-selected folders."""
from __future__ import annotations

import hashlib
import os
import platform
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from .package_folders import retain_package

# https://github.com/microsoft/winget-pkgs/blob/master/manifests/m/Mixxx/Mixxx/2.5.6/Mixxx.Mixxx.installer.yaml
_MSI_FILENAME = "mixxx-2.5.6-win64.msi"
_MSI_URL = "https://downloads.mixxx.org/releases/2.5.6/mixxx-2.5.6-win64.msi"
_MSI_SHA256 = "0d1f01a1f5c2e4d4180cd462e60365d0230b405808e7bd2b6625b62a53a29c72"
MSI_FILENAME = _MSI_FILENAME
MSI_SHA256 = _MSI_SHA256
_MAX_BYTES = 160 * 1024 * 1024
_DOWNLOAD_SECONDS = 15 * 60
_PROGRESS_BYTES = 24 * 1024 * 1024


class WindowsInstallerError(RuntimeError):
    """An installer problem suitable for display at the Mariana prompt."""


class MixxxDownloadUnavailable(WindowsInstallerError):
    """The package could not be retrieved and a verified local copy can be offered."""


def _system_installer() -> Path | None:
    if sys.platform != "win32":
        return None
    architecture = os.environ.get("PROCESSOR_ARCHITEW6432") or platform.machine()
    if architecture.casefold() not in {"amd64", "x86_64"}:
        return None
    system_root = Path(os.environ.get("SYSTEMROOT", ""))
    executable = system_root / "System32" / "msiexec.exe"
    return executable if system_root.is_absolute() and executable.is_file() else None


def supports_windows_msi() -> bool:
    return _system_installer() is not None


def _publisher_url(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in {"downloads.mixxx.org", "downloads.mixxx.org:443"}:
        raise WindowsInstallerError("The official Mixxx download changed destination. Installation stopped.")
    return url


class _PublisherRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, _publisher_url(newurl))


def _download(destination: Path, progress: Callable[[str], None]) -> None:
    digest = hashlib.sha256()
    downloaded = 0
    next_progress = _PROGRESS_BYTES
    deadline = time.monotonic() + _DOWNLOAD_SECONDS
    with build_opener(_PublisherRedirect()).open(_MSI_URL, timeout=30) as source:
        _publisher_url(source.geturl())
        if source.status != 200:
            raise WindowsInstallerError("The Mixxx download server did not return the complete installer.")
        with destination.open("xb") as output:
            while block := source.read1(1024 * 1024):
                downloaded += len(block)
                if downloaded > _MAX_BYTES:
                    raise WindowsInstallerError("The Mixxx installation package exceeded its expected size.")
                if time.monotonic() > deadline:
                    raise WindowsInstallerError("The Mixxx download timed out. Try again when your connection is ready.")
                digest.update(block)
                output.write(block)
                if downloaded >= next_progress:
                    progress(f"Downloaded {downloaded // (1024 * 1024)} MiB of the Mixxx installer.")
                    next_progress += _PROGRESS_BYTES
    if digest.hexdigest() != _MSI_SHA256:
        raise WindowsInstallerError("The Mixxx download failed its SHA-256 check. Installation stopped.")


def _stage_retained_msi(source: Path, destination: Path) -> None:
    # The user may choose a shared download folder. Take a private, verified copy for elevation.
    digest = hashlib.sha256()
    remaining = _MAX_BYTES
    before = source.lstat()
    if not stat.S_ISREG(before.st_mode) or getattr(before, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise WindowsInstallerError("The selected Mixxx installer must be an ordinary MSI file.")
    if before.st_size > _MAX_BYTES:
        raise WindowsInstallerError("The Mixxx installer exceeded its expected size.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(source, flags), "rb") as src, destination.open("xb") as dst:
        if not os.path.samestat(before, os.fstat(src.fileno())):
            raise WindowsInstallerError("The Mixxx installer changed before it could be verified.")
        while block := src.read(1024 * 1024):
            remaining -= len(block)
            if remaining < 0:
                raise WindowsInstallerError("The retained Mixxx installer exceeded its expected size.")
            digest.update(block)
            dst.write(block)
    if digest.hexdigest() != _MSI_SHA256:
        raise WindowsInstallerError("The Mixxx installer changed or failed its SHA-256 check. Windows Installer was not started.")


def _winget_msi(root: Path) -> Path:
    packages = []
    for directory, folders, files in os.walk(root):
        parent = Path(directory)
        for name in folders:
            entry = (parent / name).lstat()
            if stat.S_ISLNK(entry.st_mode) or getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise WindowsInstallerError("WinGet returned a linked package directory. Installation stopped.")
        packages.extend(parent / name for name in files if name.casefold().endswith(".msi"))
    if len(packages) != 1:
        raise MixxxDownloadUnavailable("WinGet did not return the single requested Mixxx MSI.")
    return packages[0]


def _fetch_msi(path: Path, progress: Callable[[str], None]) -> None:
    from .external_app_setup import _winget_path

    progress("Downloading the official Mixxx 2.5.6 x64 installer (about 115 MiB).")
    # A failed stream can leave a partial file. Keep it separate from the next source.
    with tempfile.TemporaryDirectory(prefix=".mariana-fetch-", dir=path.parent) as staging:
        work = Path(staging)
        direct = work / _MSI_FILENAME
        try:
            _download(direct, progress)
        except HTTPError as error:
            error.close()
            reason = f"The publisher returned HTTP {error.code}."
            if error.code not in {403, 404, 408, 429, 500, 502, 503, 504}:
                raise WindowsInstallerError(reason) from None
        except URLError as error:
            if isinstance(error.reason, ssl.SSLError):
                raise WindowsInstallerError("Could not verify the publisher's secure connection.") from None
            reason = "The publisher download was unavailable."
        except (TimeoutError, ConnectionError, HTTPException):
            reason = "The publisher download was interrupted."
        else:
            direct.rename(path)
            return

        winget = _winget_path()
        if not winget:
            raise MixxxDownloadUnavailable(f"{reason} WinGet is unavailable.") from None
        progress(f"{reason} Trying the same Mixxx version with WinGet download…")
        target = work / "winget"
        target.mkdir()
        command = [winget, "download", "--id", "Mixxx.Mixxx", "--exact", "--version", "2.5.6",
                   "--architecture", "x64", "--source", "winget", "--skip-dependencies",
                   "--download-directory", str(target), "--accept-source-agreements",
                   "--accept-package-agreements", "--disable-interactivity"]
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=_DOWNLOAD_SECONDS, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise MixxxDownloadUnavailable(f"{reason} WinGet download could not complete.") from None
        code = result.returncode & 0xffffffff
        if code in {0x8A150011, 0x8A15002D, 0x8A15002E, 0x8A15003A}:
            raise WindowsInstallerError(f"WinGet blocked the download on an integrity, security or policy check "
                                        f"(0x{code:08X}). Installation stopped.")
        if code:
            raise MixxxDownloadUnavailable(f"{reason} WinGet download also failed (0x{code:08X}).")
        _stage_retained_msi(_winget_msi(target), path)


def install_windows_msi(
    progress: Callable[[str], None], *, download_dir: Path | None = None, install_dir: Path | None = None,
    local_msi: Path | None = None,
) -> None:
    """Install after host approval. A selected download folder retains the verified MSI."""
    executable = _system_installer()
    if executable is None:
        raise WindowsInstallerError("The verified Mixxx MSI requires Windows x64 with Windows Installer available.")
    for folder in (download_dir, install_dir):
        if folder is not None and (not folder.is_absolute() or any(ord(char) < 32 or char == '"' for char in str(folder))):
            raise WindowsInstallerError("Choose an absolute folder path for Mixxx.")

    if local_msi is not None and (not local_msi.is_absolute() or local_msi.suffix.casefold() != ".msi"):
        raise WindowsInstallerError("Choose an absolute path to the downloaded Mixxx MSI.")
    try:
        if download_dir is not None:
            download_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".mariana-install-", dir=download_dir) as folder:
            package = Path(folder) / _MSI_FILENAME
            if local_msi is not None:
                progress("Verifying the selected Mixxx MSI…")
                _stage_retained_msi(local_msi, package)
            if download_dir is not None:
                def fetch(path: Path) -> None:
                    if local_msi is None:
                        _fetch_msi(path, progress)
                    else:
                        shutil.copyfile(package, path)

                try:
                    retained = retain_package(download_dir, _MSI_FILENAME, _MSI_SHA256, fetch)
                except (ValueError, OSError) as error:
                    raise WindowsInstallerError(f"Could not keep the Mixxx installer in the chosen folder. {error}") from None
                if local_msi is None:
                    _stage_retained_msi(retained, package)
            elif local_msi is None:
                _fetch_msi(package, progress)
            args = [str(executable), "/i", str(package), "/norestart"]
            if install_dir is None:
                progress("Download verified. Complete the Windows Installer dialog and approve Windows' prompt if shown.")
                result = subprocess.run(args, check=False)
            else:
                progress("Download verified. Windows Installer is installing Mixxx in the selected folder. "
                         "Approve Windows' prompt if shown.")
                # Windows Installer's documented syntax puts quotes around the property *value*.
                # subprocess.list2cmdline would quote the whole INSTALL_ROOT=... argument instead.
                command = subprocess.list2cmdline([*args, "/qb"]) + f' INSTALL_ROOT="{install_dir}"'
                result = subprocess.run(command, executable=str(executable), check=False)
    except OSError:
        raise WindowsInstallerError("Windows could not prepare or run the Mixxx installer. Check permissions and free space.") from None
    if result.returncode in (0, 3010, 1641):
        if result.returncode:
            progress("Windows Installer reported a restart condition. Checking whether Mixxx can launch now.")
        return
    if result.returncode == 1602:
        raise WindowsInstallerError("Mixxx installation was cancelled in Windows Installer.")
    if result.returncode == 1618:
        raise WindowsInstallerError("Windows Installer is busy. Finish the other installation and try again.")
    raise WindowsInstallerError(f"Windows Installer could not install Mixxx (code {result.returncode}).")
