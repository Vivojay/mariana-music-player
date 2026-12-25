"""Optional, user-scoped hosting helper for the two public Mariana routes."""
from __future__ import annotations

import hashlib
import http.client
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from urllib.request import urlopen

from .paths import runtime_paths

VERSION = "2026.12.2"
ROOT = f"https://github.com/cloudflare/cloudflared/releases/download/{VERSION}/"
# Sizes and SHA-256 from the official release, not from a response at install time.
ASSETS = {
    "cloudflared-darwin-amd64.tgz": (22082726, "f64432dc7b116f78f70853900cc2bb2fd8bc2d9b38acd704b23dcdce2cacfa97"),
    "cloudflared-darwin-arm64.tgz": (20120113, "9a01239dc2fbdb1af4b7ea7230db612069ae2e6a2ca4466ee70e18b04b7156e3"),
    "cloudflared-linux-386": (38100524, "ebd67ce26bd6853563b4c1d54ab08f9a48dae125a5de07fd3274c9e1dccc85a2"),
    "cloudflared-linux-amd64": (40733367, "758796d8fdea3c095a6899865e50a7a80b99d12d63a6e0e881ac14dcb1da51c2"),
    "cloudflared-linux-arm": (37518209, "e175a36a85d351d0eb2078bd1f7b7b1ce65330644ab85ce30849244f4eb60010"),
    "cloudflared-linux-arm64": (38129246, "4dcab96c353485a9b7f3919c2762f2875560553469460c821a696b6f16e2d947"),
    "cloudflared-windows-386.exe": (38506120, "017709a6d7e6bebb1e6691a0e856002a78ba1431531a31495ce85a04c69305b1"),
    "cloudflared-windows-amd64.exe": (56006800, "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"),
}
LIMIT = 128 * 1024 * 1024
ERRORS = (http.client.HTTPException, OSError, ValueError, tarfile.TarError, EOFError, subprocess.SubprocessError)


def _asset(system: str, machine: str) -> str:
    arch = {"x86_64": "amd64", "aarch64": "arm64", "i386": "386", "i686": "386",
            "x86": "386", "armv7l": "arm"}.get(machine.lower(), machine.lower())
    suffix = {"darwin": ".tgz", "windows": ".exe"}.get(system.lower(), "")
    name = f"cloudflared-{system.lower()}-{arch}{suffix}"
    if name not in ASSETS:
        raise ValueError("No packaged cloudflared for this architecture. Install a supported client on PATH.")
    return name


def _fetch(asset: str, target: Path):
    url = ROOT + asset
    size, _ = ASSETS[asset]
    try:
        with urlopen(url, timeout=45) as response:
            if not response.geturl().startswith("https://"):
                raise ValueError("Expected a secure download.")
            with target.open("xb") as stream:
                remaining = size + 1
                while remaining and (chunk := response.read(min(remaining, 262144))):
                    stream.write(chunk)
                    remaining -= len(chunk)
    except (OSError, http.client.HTTPException):
        # Some Windows installations only trust the system certificate store.
        root = os.environ.get("SYSTEMROOT")
        if sys.platform != "win32" or not root:
            raise
        curl = Path(root) / "System32" / "curl.exe"
        subprocess.run([str(curl), "-q", "--fail", "--location", "--proto", "=https", "--proto-redir",
                        "=https", "--max-time", "150", "--max-filesize", str(size), "--output", str(target), url],
                       check=True, timeout=160)


def _payload(asset: str, file: Path) -> bytes:
    size, expected = ASSETS[asset]
    if file.is_symlink() or file.stat().st_size != size:
        raise ValueError("Unexpected cloudflared package size.")
    data = file.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("The cloudflared release checksum did not match.")
    if asset.endswith(".tgz"):
        import io

        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as package:
            for member in package:
                if member.name in {"cloudflared", "./cloudflared"} and member.isfile() and 0 < member.size <= LIMIT:
                    stream = package.extractfile(member)
                    if stream is not None:
                        return stream.read()
            raise ValueError("Expected one cloudflared executable.")
    return data


def _target(asset: str) -> Path:
    return runtime_paths().tools / "public-relay" / VERSION / asset / (
        "cloudflared.exe" if asset.endswith(".exe") else "cloudflared"
    )


def _managed(asset: str) -> str | None:
    path = _target(asset)
    if path.is_symlink() or not path.is_file() or not os.access(path, os.X_OK):
        return None
    archive = path.with_name(asset) if asset.endswith(".tgz") else path
    if archive != path and path.stat().st_size > LIMIT:
        return None
    data = _payload(asset, archive)
    return str(path) if archive == path or path.read_bytes() == data else None


def _probe(path: Path):
    result = subprocess.run([str(path), "--version"], capture_output=True, check=True, timeout=12,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if b"cloudflared version " not in (result.stdout + result.stderr).lower():
        raise ValueError("The installed client failed its version check.")


def install() -> str:
    asset = _asset(platform.system(), platform.machine())
    dest = _target(asset)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as directory:
        archive = Path(directory) / asset
        _fetch(asset, archive)
        data = _payload(asset, archive)
        binary = Path(directory) / dest.name
        binary.write_bytes(data)
        binary.chmod(0o700)
        _probe(binary)
        if asset.endswith(".tgz"):
            archive.replace(dest.with_name(asset))
        binary.replace(dest)
    result = _managed(asset)
    if not result:
        raise ValueError("Could not verify the installed relay client.")
    return result


def client() -> str | None:
    """Use an existing installation or the verified private copy without changing PATH."""
    found = shutil.which("cloudflared")
    if found and Path(found).is_absolute() and Path(found).parent.resolve() != Path.cwd():
        return found
    if sys.platform == "win32":
        for key, folder in (("PROGRAMFILES", "cloudflared"), ("PROGRAMFILES(X86)", "cloudflared"),
                            ("LOCALAPPDATA", "Microsoft/WinGet/Links")):
            base = os.environ.get(key)
            if base and (candidate := Path(base) / folder / "cloudflared.exe").is_file():
                return str(candidate)
    try:
        return _managed(_asset(platform.system(), platform.machine()))
    except ERRORS:
        return None


def offer(*, consent=False, onboarding=False, retry=False, ask=None, report=print) -> bool:
    """Only the interactive host or an explicit local setup request may approve installation."""
    if os.environ.get("MARIANA_RELAY", "auto").strip().lower() not in {"cloudflared", "auto"}:
        return False
    if not consent and (os.environ.get("MARIANA_E2E") == "1" or not sys.stdin or not sys.stdin.isatty()):
        return False
    try:
        found = client()
        if found:
            try:
                _probe(Path(found))
            except ERRORS:
                report("Existing cloudflared failed its version check. Repair it or remove it from PATH.")
                return False
            if consent or retry:
                report("Cloudflare client ready.")
            return True
        marker = runtime_paths().tools / "public-relay" / "deferred"
        if not consent:
            if marker.exists() and not retry and (onboarding or shutil.which("tmole")):
                return False
            prompt = ask or input
            answer = prompt("Install optional cloudflared for public links? Cloudflare can see shared traffic. "
                            "No service or account. [y/N] ")
            if answer.strip().lower() not in {"y", "yes"}:
                if not onboarding:
                    marker.parent.mkdir(parents=True, exist_ok=True)
                    marker.touch()
                report("Skipped. Use tools setup to enable Cloudflare later.")
                return False
        report(f"Installing cloudflared {VERSION} for this Mariana profile…")
        install()
        marker.unlink(missing_ok=True)
        report("Verified Cloudflare client. No public link has been opened by setup.")
        return True
    except ERRORS as exc:
        report(f"Cloudflare setup unavailable ({type(exc).__name__}). Retry with tools setup. "
               "An installed tmole can still serve in automatic mode.")
        return False
