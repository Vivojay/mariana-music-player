"""First-install smoke test for a disposable macOS or Linux desktop runner."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
import wave
from contextlib import suppress
from pathlib import Path
from unittest.mock import patch

import psutil


def write_track(path: Path) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(bytes(48000 * 4))


def run(root: Path, expected_manager: str) -> None:
    import main
    from mariana import dj, studio_jobs
    from mariana.external_app_setup import external_app_install_plan, find_external_app

    if find_external_app("mixxx") is not None:
        raise RuntimeError("This check requires a fresh runner with no existing Mixxx installation.")
    plan = external_app_install_plan("mixxx")
    if plan.manager != expected_manager:
        raise RuntimeError(f"Expected {expected_manager}, but Mariana selected {plan.manager}.")
    files = [root / "Deck A.wav", root / "Deck B.wav"]
    for deck, source in zip(("A", "B"), files, strict=True):
        write_track(source)
        main.process(f'dj load {deck} "{source}"')
    session = main._DJ_SESSION
    if session is None or [session.decks[deck].source for deck in ("A", "B")] != files:
        raise RuntimeError("The native command did not load both WAV files.")

    prompts = []

    def approve(question: str) -> str:
        print(question, flush=True)
        if prompts or not question.startswith("Set up Mixxx\n") or plan.description not in question:
            raise RuntimeError("Unexpected additional setup question. Stopping the check.")
        prompts.append(question)
        return "yes"

    owner = psutil.Process()
    original_children = set(owner.children())
    child = None
    # The hosted Linux job chooses noninteractive sudo for APT. Restore its virtual
    # display when setup resumes the DJ command, so the real Qt program can open.
    display = os.environ.get("MARIANA_ACCEPTANCE_X_DISPLAY")

    original_launch = dj.launch_external_mixxx

    def launch(sources, executable=None):
        if display:
            os.environ["DISPLAY"] = display
        return original_launch(sources, executable)

    job = studio_jobs.mixxx
    if job.active():
        raise RuntimeError("A separate Mixxx job is running. Use a disposable host.")
    try:
        with patch.object(dj, "launch_external_mixxx", launch):
            main.dj_command(["mixxx", "external"], native_terminal=True)
            deadline = time.monotonic() + 1200
            while job.active():
                if time.monotonic() >= deadline:
                    raise RuntimeError("First-install acceptance timed out.")
                if job.status() == "waiting":
                    # Confirm that the same deck session accepts commands during host review.
                    main.dj_command(["status"], native_terminal=True)
                    if main._DJ_SESSION is not session:
                        raise RuntimeError("Setup replaced the DJ session.")
                    job.respond(approve)
                time.sleep(0.1)
            if len(prompts) != 1 or job.status() != "finished":
                raise RuntimeError(f"The first-install command did not complete. {job.status(private=True)}")
        executable = find_external_app("mixxx")
        if not isinstance(executable, Path):
            raise RuntimeError("The newly installed native Mixxx executable was not rediscovered.")
        expected = list(map(str, files))
        deadline = time.monotonic() + 20
        while child is None and time.monotonic() < deadline:
            for candidate in set(owner.children()) - original_children:
                with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                    if Path(candidate.exe()).samefile(executable) and candidate.cmdline()[1:] == expected:
                        child = candidate
                        break
            if child is None:
                time.sleep(0.1)
        if child is None:
            raise RuntimeError("No Mixxx child process received both track paths in deck order.")
        try:
            code = child.wait(timeout=5)
        except psutil.TimeoutExpired:
            pass
        else:
            raise RuntimeError(f"Mixxx exited during startup with code {code}.")
        main.process("dj status")
        if main._DJ_SESSION is not session or [session.decks[deck].source for deck in ("A", "B")] != files:
            raise RuntimeError("Mariana did not retain the original session and decks after launching Mixxx.")
        print(f"PASS {plan.manager}: one approval, live {executable} PID {child.pid}, two paths in A/B order, "
              "original Mariana session active.", flush=True)
    finally:
        if job.active():
            job.respond()
            if job.thread:
                job.thread.join(timeout=6)
        # Also catch early failures after a successful launch. Only affect this
        # process's newly created children with both unique fixture arguments.
        for candidate in set(owner.children()) - original_children:
            with suppress(psutil.NoSuchProcess, psutil.AccessDenied):
                if candidate == child or candidate.cmdline()[1:] == list(map(str, files)):
                    candidate.terminate()
                    try:
                        candidate.wait(timeout=6)
                    except psutil.TimeoutExpired:
                        candidate.kill()
                        candidate.wait(timeout=4)
        session.close()


def cli() -> None:
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--approve-first-install", choices=["APT", "Homebrew"], required=True,
                      help="Install Mixxx with this manager on a fresh disposable runner.")
    options = args.parse_args()
    repository = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(repository))
    with tempfile.TemporaryDirectory(prefix="mariana-mixxx-host-") as temporary:
        root = Path(temporary).resolve()
        os.environ["MARIANA_DATA_DIR"] = str(root / "profile")
        os.environ["MARIANA_RESOURCE_DIR"] = str(repository)
        run(root, options.approve_first_install)


if __name__ == "__main__":
    cli()
