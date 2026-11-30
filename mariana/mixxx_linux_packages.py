"""Mixxx installation using the desktop's system package manager."""
from __future__ import annotations

import os
import platform
import sys
from collections.abc import Callable
from pathlib import Path

from .external_app_setup import ExternalAppError, InstallPlan

# Check the distribution family before searching for executables. A host can
# have another distribution's package tools installed for building images.
_MANAGERS = {
    "APT": (("debian", "ubuntu"), ("apt-get",), ("-y", "--no-remove", "-o", "Dpkg::Use-Pty=0", "install", "mixxx")),
    "DNF": (("fedora", "rhel", "centos"), ("dnf", "dnf5"), ("-y", "install", "mixxx")),
    "pacman": (("arch", "manjaro"), ("pacman",), ("--sync", "--needed", "--noconfirm", "mixxx")),
}


def _manager_names() -> tuple[str, ...]:
    try:
        release = platform.freedesktop_os_release()
    except OSError:
        return tuple(_MANAGERS)
    families = (release.get("ID", ""), *release.get("ID_LIKE", "").split())
    for family in families:
        for manager, (ids, _, _) in _MANAGERS.items():
            if family in ids:
                return (manager,)
    return tuple(_MANAGERS)


def native_package_plan(resolve: Callable[[str], Path | None]) -> tuple[InstallPlan, tuple[str, ...]] | None:
    if Path("/run/ostree-booted").exists():
        # A layered system install may need a reboot. Prefer user Flatpak here.
        return None
    for manager in _manager_names():
        _, names, arguments = _MANAGERS[manager]
        executable = next((path for name in names if (path := resolve(name))), None)
        if executable is None:
            continue
        command = (str(executable), *arguments)
        description = (f"Install the mixxx package from this computer's configured {manager} repositories. "
                       f"{manager} manages the download cache and system installation folders.")
        if sys.platform == "linux" and os.geteuid() == 0:
            return InstallPlan("mixxx", manager, description), command
        if (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and (pkexec := resolve("pkexec")):
            return (InstallPlan("mixxx", manager, description + " Approve the system authentication dialog."),
                    (str(pkexec), "--disable-internal-agent", *command))
        if sudo := resolve("sudo"):
            return (InstallPlan("mixxx", manager, description + " This session needs existing sudo authorization."),
                    (str(sudo), "-n", *command))
        raise ExternalAppError(f"{manager} requires administrator approval. Install Mixxx with the system software manager "
                               "or configure host authorization and retry dj mixxx.")
    return None
