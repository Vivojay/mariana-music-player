"""Discover an external application and install its registered package on the native host."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import zipfile
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from . import studio_jobs
from .mixxx_flatpak import FlatpakMixxx, installed_flatpak_mixxx
from .paths import runtime_paths

_DOWNLOAD = "https://mixxx.org/download/"
_INSTALL_LOCK = threading.Lock()
_MSI_DESCRIPTION = ("Download and verify the publisher's Mixxx 2.5.6 x64 MSI (about 115 MiB). "
                    "If the direct download is unavailable, Mariana can try WinGet and accept its source and "
                    "package terms for this download. Windows may ask for administrator approval.")


class ExternalAppError(ValueError):
    """An external application could not be installed or opened."""


class MissingExternalApp(ExternalAppError):
    """A command needs a known external application before it can continue."""

    def __init__(self, app: str) -> None:
        self.app = app
        super().__init__(f"{_name(app)} is required for this command.")


@dataclass(frozen=True)
class InstallPlan:
    app: str
    manager: str
    description: str


def _name(app: str) -> str:
    if app == "mixxx":
        return "Mixxx"
    if app == "rsgain":
        return "rsgain"
    raise ExternalAppError("Automatic setup is unavailable for this application.")


def _executable(candidates: Iterable[Path]) -> Path | None:
    return next((p for p in candidates if p.is_absolute() and p.is_file() and os.access(p, os.X_OK)), None)


def _windows_registered_app() -> Iterator[Path]:
    # A running process keeps its old PATH. Read the newly registered user and machine values.
    if sys.platform != "win32":
        return
    import winreg

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        with suppress(OSError):
            with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\App Paths\mixxx.exe") as key:
                executable, _ = winreg.QueryValueEx(key, "")
            if isinstance(executable, str):
                yield Path(os.path.expandvars(executable.strip('"')))
        location = (r"Environment" if hive == winreg.HKEY_CURRENT_USER
                    else r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")
        with suppress(OSError):
            with winreg.OpenKey(hive, location) as key:
                value, _ = winreg.QueryValueEx(key, "Path")
            if isinstance(value, str):
                for directory in os.path.expandvars(value).split(";"):
                    yield Path(directory.strip('"')) / "mixxx.exe"


def _winget_path() -> str | None:
    roots = []
    if local := os.environ.get("LOCALAPPDATA"):
        roots.append(Path(local) / "Microsoft" / "WindowsApps")
    roots.extend(Path(entry.strip('"')) for entry in os.get_exec_path() if entry)
    cwd = Path.cwd().resolve()
    for root in roots:
        if not root.is_absolute() or root.resolve() == cwd:
            continue
        if found := shutil.which(str(root / "winget.exe")):
            return found
    return None


def _mixxx_locations(system: str) -> Iterator[Path]:
    if system == "Windows":
        for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            value = os.environ.get(key)
            if value:
                yield Path(value) / "Mixxx" / "mixxx.exe"
        if local := os.environ.get("LOCALAPPDATA"):
            yield Path(local) / "Programs" / "Mixxx" / "mixxx.exe"
        yield from _windows_registered_app()
    elif system == "Darwin":
        for root in (Path("/Applications"), Path.home() / "Applications"):
            for filename in ("Mixxx", "mixxx"):
                yield root / "Mixxx.app" / "Contents" / "MacOS" / filename
    elif system == "Linux":
        yield Path("/usr/bin/mixxx")
        yield Path("/usr/local/bin/mixxx")


def _local_folder(directory: Path) -> Path:
    if not directory.is_absolute() or directory.drive.startswith("\\\\") or any(ord(c) < 32 for c in str(directory)):
        raise ExternalAppError("Choose an absolute folder on a local drive.")
    try:
        resolved = directory.resolve()
    except (RuntimeError, OSError) as error:
        raise ExternalAppError("The chosen folder could not be resolved.") from error
    if resolved.drive.startswith("\\\\") or (resolved.exists() and not resolved.is_dir()):
        raise ExternalAppError("Choose a local folder for the package or application.")
    return resolved


def _mixxx_folder_record() -> Path:
    paths = runtime_paths()
    return (paths.profile_root or paths.data) / "tools" / "mixxx-install-dir.txt"


def _custom_mixxx(folder: Path, system: str) -> Path | None:
    if system == "Windows":
        return _executable([folder / "mixxx.exe"])
    if system == "Darwin":
        binary = folder / "Mixxx.app" / "Contents" / "MacOS"
        return _executable([binary / "mixxx", binary / "Mixxx"])
    return None


def _stored_mixxx(system: str) -> Path | None:
    try:
        record = _mixxx_folder_record()
        if not record.is_file() or record.is_symlink():
            return None
        with record.open("rb") as stream:
            value = stream.read(32769)
        if len(value) <= 32768:
            return _custom_mixxx(_local_folder(Path(value.decode("utf-8"))), system)
    except (OSError, ValueError):
        return None
    return None


def _remember_mixxx(folder: Path) -> None:
    record = _mixxx_folder_record()
    record.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=record.parent) as staging:
        pending = Path(staging) / record.name
        pending.write_text(str(folder), encoding="utf-8")
        pending.replace(record)


def find_external_app(app: str) -> Path | FlatpakMixxx | None:
    """Find the native executable or installed Flatpak launcher in the current session."""
    _name(app)
    if app == "rsgain":
        from .toolchain import find_tool_executable

        found = find_tool_executable(app)
        return _executable([Path(found)]) if found else None
    system = platform.system()
    if system in {"Windows", "Darwin"} and (stored := _stored_mixxx(system)):
        return stored
    name = "mixxx.exe" if system == "Windows" else "mixxx"
    found = shutil.which(name)
    if found and (executable := _executable([Path(found)])):
        return executable
    executable = _executable(_mixxx_locations(system))
    if executable is None and system == "Linux":
        return installed_flatpak_mixxx()
    return executable


def _mac_disk_image_plan() -> InstallPlan:
    from .mixxx_macos_installer import MacInstallError, mac_package

    try:
        filename, _ = mac_package()
    except MacInstallError as error:
        raise ExternalAppError(str(error)) from None
    return InstallPlan("mixxx", "Mixxx disk image",
                       f"Download and verify {filename} from the Mixxx publisher and install Mixxx.app. "
                       "The default destination is your home Applications folder.")


def _install_method(app: str) -> tuple[InstallPlan, tuple[str, ...]]:
    _name(app)
    if app == "rsgain":
        from .toolchain import ToolchainError, ToolchainManager, platform_key

        manager = ToolchainManager()
        try:
            key = platform_key()
            if key in manager.bootstrap_manifest()["platforms"]:
                supported = any(app in asset.executables for asset in manager.bootstrap_artifacts(key))
            else:
                supported = app in manager.artifact(key).executables
        except (OSError, ToolchainError):
            supported = False
        finally:
            manager.session.close()
        if supported:
            return (InstallPlan(app, "Mariana media tools", "Install rsgain from Mariana's verified media-tool "
                                "manifest for the current listener."), ())
        raise ExternalAppError("No verified rsgain installer is available for this platform. Install rsgain "
                               "from https://github.com/complexlogic/rsgain/releases and retry the scan.")
    system = platform.system()
    if system == "Windows":
        if winget := _winget_path():
            plan = InstallPlan(app, "WinGet", "Install Mixxx.Mixxx from the WinGet source and accept its "
                               "source and package terms. Windows may ask for administrator approval.")
            return plan, (winget, "install", "--id", "Mixxx.Mixxx", "--exact", "--source", "winget", "--silent",
                          "--accept-source-agreements", "--accept-package-agreements", "--disable-interactivity")
        from .mixxx_windows_installer import supports_windows_msi

        if supports_windows_msi():
            return (InstallPlan(app, "Windows Installer", _MSI_DESCRIPTION), ())
        raise ExternalAppError(f"WinGet is unavailable on this Windows host. Install App Installer or get Mixxx at {_DOWNLOAD}")
    if system == "Darwin":
        path = shutil.which("brew")
        brew = _executable([Path(path)] if path else []) or _executable([Path("/opt/homebrew/bin/brew"), Path("/usr/local/bin/brew")])
        if brew:
            return (InstallPlan(app, "Homebrew", "Install Mixxx using the Homebrew mixxx cask on this Mac."),
                    (str(brew), "install", "--cask", "mixxx"))
        return _mac_disk_image_plan(), ()
    if system == "Linux":
        from .mixxx_flatpak import flatpak_install_plan
        from .mixxx_linux_packages import native_package_plan

        try:
            native = native_package_plan(lambda name: _executable([Path("/usr/bin") / name]))
        except ExternalAppError:
            if alternative := flatpak_install_plan():
                return alternative
            raise
        if native is not None:
            return native
        if alternative := flatpak_install_plan():
            return alternative
    raise ExternalAppError(f"No supported Mixxx installer is available on this host. Get Mixxx at {_DOWNLOAD} and retry dj mixxx.")


def external_app_install_plan(app: str) -> InstallPlan:
    """Describe the exact package source before asking the user for consent."""
    plan, _ = _install_method(app)
    return plan


def folder_options(plan: InstallPlan) -> tuple[bool, bool]:
    """Return support for a custom download folder and a custom installation folder."""
    if plan.manager == "WinGet":
        from .mixxx_windows_installer import supports_windows_msi

        supported = supports_windows_msi()
    else:
        supported = plan.manager in {"Mariana media tools", "Windows Installer", "Homebrew", "Mixxx disk image"}
    return supported, supported


def folder_install_description(plan: InstallPlan, *, download_dir: Path | None = None,
                               install_dir: Path | None = None) -> str:
    if download_dir is None and install_dir is None:
        return plan.description
    if plan.manager in {"WinGet", "Windows Installer"}:
        return _MSI_DESCRIPTION
    if plan.manager == "Homebrew" and download_dir is not None:
        return plan.description + " Homebrew keeps downloaded cask files in its cache subdirectories."
    return plan.description


class _NativeMixxxPackageMissing(ExternalAppError):
    """The native repository has no Mixxx package on this host."""


class _BrewDownloadUnavailable(ExternalAppError):
    """Homebrew could not download its cask."""


def _install_failure(manager: str, code: int, output: str) -> Exception:
    # WinGet may forward an HTTP status as an HRESULT from its default install.
    # Only a retrieval failure leads to the host's verified local MSI prompt.
    if manager == "WinGet" and code & 0xffffffff in {
        0x80190193, 0x80190194, 0x80190198, 0x801901AD, 0x801901F4, 0x801901F6, 0x801901F7, 0x801901F8,
    }:
        from .mixxx_windows_installer import MixxxDownloadUnavailable, supports_windows_msi

        if supports_windows_msi():
            return MixxxDownloadUnavailable(f"WinGet returned HTTP {code & 0xffff} while retrieving Mixxx.")
    if code & 0xffffffff in (1223, 1602, 126, 0x8A150077, 0x8A15010C) or "user cancel" in output:
        return ExternalAppError(f"Installation was cancelled. Run dj mixxx to try again with {manager}.")
    if (manager == "Homebrew" and ("download failed" in output or "failed to download resource" in output)
            and not any(term in output for term in ("checksum", "certificate", "sha-256", "sha256", "signature"))):
        return _BrewDownloadUnavailable("Homebrew could not retrieve its Mixxx package.")
    if manager in {"APT", "DNF", "pacman"}:
        if "a password is required" in output or "authentication" in output or code == 127:
            return ExternalAppError(f"{manager} needs administrator authorization. Approve the desktop authentication "
                                    "request or authorize sudo in your host terminal, then retry dj mixxx.")
        unavailable = {
            "APT": ("unable to locate package mixxx", "package 'mixxx' has no installation candidate"),
            "DNF": ("no match for argument: mixxx", "unable to find a match: mixxx"),
            "pacman": ("target not found: mixxx",),
        }
        if any(line.strip().endswith(unavailable[manager]) for line in output.splitlines()):
            source = {"APT": "the distribution's configured Mixxx package sources",
                      "DNF": "the Fedora RPM Fusion Free repository where applicable",
                      "pacman": "the Arch extra repository where applicable"}[manager]
            return _NativeMixxxPackageMissing(f"{manager} could not find mixxx in this host's configured repositories. "
                                              f"Check {source} and retry dj mixxx.")
    if "could not get lock" in output or "unable to lock database" in output or code & 0xffffffff in (1618, 0x8A150102):
        return ExternalAppError("Another package installation is running. Retry dj mixxx after it finishes.")
    status = f"0x{code & 0xffffffff:08X}" if manager == "WinGet" else str(code)
    return ExternalAppError(f"{manager} could not finish installing Mixxx (exit {status}). Check the package manager and retry dj mixxx.")


def install_reviewed_app(plan: InstallPlan, progress: Callable[[str], None], read: Callable[[str], str | None],
                         locations: dict[str, Path]) -> Path | FlatpakMixxx | None:
    """Keep approved locations and let the host review any alternative source."""
    from .mixxx_macos_installer import DmgDownloadUnavailable, mac_package
    from .mixxx_windows_installer import MSI_FILENAME, MSI_SHA256, MixxxDownloadUnavailable

    try:
        try:
            return install_external_app(plan, progress=progress, **locations)
        except _BrewDownloadUnavailable as error:
            plan = _mac_disk_image_plan()
            progress(str(error))
            answer = read(f"{plan.description} Keep the chosen folders and continue with this source? [y/N] ")
            if answer is None or answer.strip().casefold() not in {"y", "yes"}:
                return None
            return install_external_app(plan, progress=progress, **locations)
    except _NativeMixxxPackageMissing as error:
        from .mixxx_flatpak import flatpak_install_plan

        alternative = flatpak_install_plan()
        if alternative is None:
            raise
        alternative_plan, _ = alternative
        progress(str(error))
        answer = read(f"{alternative_plan.description} Continue with this source? [y/N] ")
        if answer is None or answer.strip().casefold() not in {"y", "yes"}:
            return None
        return install_external_app(alternative_plan, progress=progress, **locations)
    except DmgDownloadUnavailable as error:
        notice = str(error)
        filename, digest = mac_package()
        kind, target = "DMG", "this Mac"
    except MixxxDownloadUnavailable as error:
        notice = str(error)
        filename, digest = MSI_FILENAME, MSI_SHA256
        kind, target = "MSI", "Windows x64"
    # The failed attempt released the installer lock. The host may take time to download the file.
    progress("Waiting for a verified local Mixxx installer at the Mariana terminal.")
    selected = locations.get("download_dir")
    default = selected / filename if selected is not None else None
    instruction = (f"Save it as {default} and press Enter, or paste the full path to the downloaded {kind}."
                   if default is not None else f"Paste the full path to the downloaded {kind}.")
    prompt = (f"{notice}\nFrom {_DOWNLOAD} download {filename} for {target}.\n"
              f"Mariana will verify SHA-256 {digest} before continuing.\n"
              f"{instruction} Type cancel to stop.\nLocal installer > ")
    for _ in range(3):
        answer = read(prompt)
        if answer is None:
            return None
        value = answer.strip()
        if value.casefold() in {"cancel", "n", "no"} or (not value and default is None):
            return None
        if len(value) > 1 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        source = Path(value) if value else default
        if (source is None or not source.is_absolute() or source.drive.startswith("\\\\")
                or not str(source).isprintable() or source.suffix.casefold() != f".{kind.lower()}"):
            prompt = f"Choose a complete local {kind} file path. {instruction} Type cancel to stop.\nLocal installer > "
            continue
        if not source.is_file():
            prompt = f"Mariana could not find that file. {instruction} Type cancel to stop.\nLocal installer > "
            continue
        if kind == "DMG":
            return install_external_app(plan, progress=progress, local_dmg=source, **locations)
        return install_external_app(plan, progress=progress, local_msi=source, **locations)
    raise ExternalAppError(f"Mariana could not find a usable local installer. Save {filename} from "
                           f"{_DOWNLOAD} and run dj mixxx again.")


@contextmanager
def _installer_slot(app: str) -> Iterator[None]:
    """Allow a queued Mixxx worker to cancel while another installer owns the lock."""
    if app != "mixxx" or threading.current_thread() is not studio_jobs.mixxx.thread:
        with _INSTALL_LOCK:
            yield
        return
    studio_jobs.mixxx.checkpoint()
    while not _INSTALL_LOCK.acquire(timeout=0.2):
        studio_jobs.mixxx.checkpoint()
    try:
        studio_jobs.mixxx.checkpoint()
        yield
    finally:
        _INSTALL_LOCK.release()


def install_external_app(plan: InstallPlan, progress: Callable[[str], None], *,
                         download_dir: Path | None = None, install_dir: Path | None = None,
                         local_msi: Path | None = None, local_dmg: Path | None = None) -> Path | FlatpakMixxx:
    """After consent, install the selected registered package and rediscover its executable."""
    with _installer_slot(plan.app):
        custom = download_dir is not None or install_dir is not None
        if not custom and (current := find_external_app(plan.app)):
            return current
        if plan.manager == "Flatpak" and plan.app == "mixxx" and platform.system() == "Linux":
            from .mixxx_flatpak import flatpak_install_plan

            alternative = flatpak_install_plan()
            if alternative is None:
                raise ExternalAppError("The Flatpak source changed. Run dj mixxx again to review setup.")
            verified, command = alternative
        elif plan.manager == "Mixxx disk image" and plan.app == "mixxx" and platform.system() == "Darwin":
            verified, command = _mac_disk_image_plan(), ()
        else:
            verified, command = _install_method(plan.app)
        if plan != verified:
            raise ExternalAppError("The available installer changed. Run the original command again to review it.")
        if custom:
            can_download, can_install = folder_options(plan)
            if (download_dir is not None and not can_download) or (install_dir is not None and not can_install):
                raise ExternalAppError("This installer manages its own folders. Review the default setup to continue.")
            if download_dir is not None:
                download_dir = _local_folder(download_dir)
            if install_dir is not None:
                install_dir = _local_folder(install_dir)
        if local_dmg is not None and (plan.manager != "Mixxx disk image" or not local_dmg.is_absolute()
                                      or local_dmg.suffix.lower() != ".dmg"):
            raise ExternalAppError("Choose an absolute disk image path for the reviewed macOS installer.")
        if local_msi is not None and (plan.app != "mixxx" or plan.manager not in {"Windows Installer", "WinGet"}):
            raise ExternalAppError("A local installer is supported only for Windows Mixxx setup.")
        if plan.app == "rsgain":
            from .toolchain import ToolchainError, ToolchainManager

            progress("Installing rsgain from Mariana's verified media tools…")
            manager = ToolchainManager()
            try:
                if custom:
                    components = manager.install_missing({"rsgain"}, download_dir=download_dir, install_dir=install_dir)
                else:
                    components = manager.install_missing({"rsgain"})
                selected = components.get("rsgain")
            except (OSError, ToolchainError, tarfile.TarError, zipfile.BadZipFile) as error:
                if custom:
                    raise ExternalAppError(f"Could not set up rsgain in the chosen folders. {error}") from None
                raise ExternalAppError("The managed rsgain package could not be downloaded or verified. "
                                       "Check the connection and retry the scan.") from None
            finally:
                manager.session.close()
            if selected and (executable := _executable([Path(selected)])):
                if install_dir is not None and not executable.resolve().is_relative_to(install_dir):
                    raise ExternalAppError("rsgain was missing from the chosen installation folder.")
                return executable
            raise ExternalAppError("The managed rsgain package did not provide an executable.")
        manager_name = "Windows Installer" if (custom or local_msi is not None) and plan.manager == "WinGet" else plan.manager
        # Consent can be withdrawn while a source is being rechecked or another installer holds the lock.
        studio_jobs.mixxx.checkpoint()
        progress(f"Installing Mixxx with {manager_name}. Waiting for the host installer…")
        if manager_name == "Mixxx disk image":
            from .mixxx_macos_installer import DmgDownloadUnavailable, install_disk_image

            install_dir = install_dir if install_dir is not None else Path.home() / "Applications"
            try:
                install_disk_image(progress, download_dir=download_dir, install_dir=install_dir, local_dmg=local_dmg)
            except DmgDownloadUnavailable:
                raise
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                raise ExternalAppError(f"Could not install the Mixxx disk image. {error}") from None
        elif manager_name == "Windows Installer":
            from .mixxx_windows_installer import MixxxDownloadUnavailable, WindowsInstallerError, install_windows_msi

            try:
                if local_msi is not None:
                    install_windows_msi(progress, download_dir=download_dir, install_dir=install_dir, local_msi=local_msi)
                elif custom:
                    install_windows_msi(progress, download_dir=download_dir, install_dir=install_dir)
                else:
                    install_windows_msi(progress)
            except MixxxDownloadUnavailable:
                raise
            except WindowsInstallerError as error:
                raise ExternalAppError(str(error)) from None
        else:
            try:
                if not command:
                    raise ExternalAppError("The selected installer has no command. Run setup again.")
                env = {**os.environ, "LC_ALL": "C"} if manager_name in {"APT", "DNF", "pacman"} else None
                if manager_name == "Homebrew":
                    if download_dir is not None:
                        env = {**os.environ, "HOMEBREW_CACHE": str(download_dir)}
                    if install_dir is not None:
                        command = (*command[:-1], f"--appdir={install_dir}", command[-1])
                with tempfile.TemporaryFile() as log:
                    result = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                            timeout=1800, check=False)
                    # WinGet may report an already-installed edition or a pending system
                    # reboot even when the new executable can be opened immediately.
                    winget_recheck = plan.manager == "WinGet" and (
                        result.returncode & 0xffffffff in (3010, 0x8A150061, 0x8A150109, 0x8A15010D)
                    )
                    if result.returncode and not winget_recheck:
                        log.seek(max(0, log.tell() - 8192))
                        raise _install_failure(plan.manager, result.returncode, log.read().decode(errors="replace").lower())
            except subprocess.TimeoutExpired:
                raise ExternalAppError(f"Timed out waiting for {plan.manager}. Check the system installer before retrying dj mixxx.") from None
            except OSError:
                raise ExternalAppError(f"The {plan.manager} installer could not be started. Check that it is available and retry dj mixxx.") from None
        progress("Checking the new Mixxx executable…")
        if install_dir is not None:
            installed = _custom_mixxx(install_dir, platform.system())
            if installed is None:
                raise ExternalAppError(f"{manager_name} finished, but Mixxx was missing from the chosen installation folder.")
            try:
                _remember_mixxx(install_dir)
            except OSError:
                progress("Mixxx can open now. Mariana could not save its folder for future sessions.")
            return installed
        installed = find_external_app(plan.app)
        if installed is None:
            raise ExternalAppError(f"{manager_name} finished, but Mariana could not locate Mixxx. Check the installation location and retry dj mixxx.")
        return installed
