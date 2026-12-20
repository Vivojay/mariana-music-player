"""Serialize slow studio work without taking ownership of terminal input."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from time import monotonic


@dataclass
class _Question:
    text: str
    answered: threading.Event = field(default_factory=threading.Event)
    reading: bool = False
    answer: str | None = None


class SetupCancelled(Exception):
    """Stop a setup worker and publish cancellation on both Studio panels."""


PHASES = ("discovery", "install", "launch", "connect", "stage", "midi", "control", "feedback")


class StudioJob:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = "idle"
        self.message = ""
        self.thread: threading.Thread | None = None
        self.question: _Question | None = None
        self._cancellable = False
        self._stop_requested = False
        self._phase = ""
        self._started = 0.0

    def public_status(self):
        """Read a consistent snapshot without probing a bridge or waiting for an installer."""
        with self.lock:
            running = self.state == "running"
            waiting = self.question is not None and not self.question.answered.is_set()
            return {"state": "waiting" if waiting else self.state,
                    "phase": self._phase if running and self._phase in PHASES else None,
                    "seconds": max(0, int(monotonic() - self._started)) if running else 0,
                    "stopping": running and self._stop_requested}

    def activity(self):
        """Expose only fixed phase names. Progress strings and questions belong to the host."""
        with self.lock:
            if self.question is not None and not self.question.answered.is_set():
                return {"setup": "waiting"}
            if self.state != "running":
                return {}
            if not self._phase:
                return {"stopping": True} if self._stop_requested else {}
            return {"setup": "running", "phase": self._phase,
                    "seconds": max(0, int(monotonic() - self._started)), "stopping": self._stop_requested}

    def phase(self, name):
        if name not in PHASES:
            raise ValueError("Unknown Studio phase.")
        with self.lock:
            if self.thread is threading.current_thread() and self.state == "running":
                self._phase = name

    def checkpoint(self):
        """A setup worker opts in to cancellation at safe boundaries only."""
        with self.lock:
            if self.thread is threading.current_thread() and self.state == "running":
                self._cancellable = True
                if self._stop_requested:
                    raise SetupCancelled

    def active(self):
        with self.lock:
            return self.state == "running"

    def status(self, *, private=False):
        with self.lock:
            if private and self.state == "running" and self._stop_requested:
                return "Cancellation requested. Waiting for the current step to finish."
            if self.question is not None and not self.question.answered.is_set():
                if private:
                    return "Waiting for a host decision. Use dj mixxx continue or dj mixxx cancel."
                return "waiting"
            if private and self.state == "running" and self._phase:
                elapsed = max(0, int(monotonic() - self._started))
                detail = f" · {self.message}" if self.message else ""
                return f"Mixxx running · {self._phase} · {elapsed} s{detail}"
            return self.message if private and self.message else self.state

    def progress(self, message):
        with self.lock:
            self.message = str(message)[:500]

    def ask(self, text: str, *, timeout: float = 600) -> str:
        """Park the worker. Only an explicit native command may supply an answer."""
        question = _Question(text)
        with self.lock:
            if self.thread is not threading.current_thread() or self.question is not None:
                raise RuntimeError("Only the active setup worker can request a decision.")
            if self._stop_requested:
                raise SetupCancelled
            self.question = question
        question.answered.wait(timeout)
        with self.lock:
            self.question = None
            if question.answer is None:
                raise SetupCancelled
            self.message = ""
            return question.answer

    def respond(self, read=None) -> str:
        with self.lock:
            q = self.question
            if q is None or q.answered.is_set():
                if read is None and self.state == "running" and self._cancellable:
                    self._stop_requested = True
                    return "Cancellation requested. Check dj mixxx jobs."
                return "No setup question pending. Check dj mixxx jobs."
            if q.reading and read is not None:
                return "Another host prompt is open."
            q.reading = True
        # The command thread can wait for the user without locking the worker or the controller.
        try:
            answer = read(q.text) if read is not None else None
        except (KeyboardInterrupt, EOFError, OSError):
            answer = None
        except Exception:
            # A terminal adapter failure must not leave this question locked
            # for its entire timeout. Never reopen a question already cancelled.
            with self.lock:
                if self.question is q and not q.answered.is_set():
                    q.reading = False
            raise
        with self.lock:
            if self.question is not q or q.answered.is_set():
                return "Setup question expired. Check dj mixxx jobs."
            if answer is None:
                self._stop_requested = True
            q.answer = answer
            q.answered.set()
        return "Decision sent. Check dj mixxx jobs." if answer is not None else "Setup cancelled."

    def start(self, work, *, grace=0.04, cancellable=False):
        finished = threading.Event()
        errors = []
        result: list[str] = []

        def runner():
            try:
                message = str(work())
                state = "finished"
            except SetupCancelled:
                message = "Setup cancelled or a decision expired. Check installed components before retrying."
                state = "cancelled"
            except Exception as error:
                errors.append(error)
                message = str(error) if isinstance(error, ValueError) else "Setup failed. Check the host configuration."
                state = "failed"
            with self.lock:
                self.state, self.message = state, message
                result.append(message or state)
                finished.set()

        with self.lock:
            if self.state == "running":
                return "Already running."
            # Publish cancellation support before the worker can run its first checkpoint.
            self._cancellable = cancellable
            self._stop_requested = False
            self._phase, self._started = "", monotonic()
            self.message, self.state = "", "running"
            self.thread = threading.Thread(target=runner, daemon=True, name="mariana-studio")
            try:
                self.thread.start()
            except RuntimeError:
                self.state = "failed"
                raise
        if grace > 0 and finished.wait(grace):
            if errors:
                raise errors[0]
            return result[0]
        return "Running in the background. Check dj mixxx jobs for progress and host decisions."


mixxx = StudioJob()
