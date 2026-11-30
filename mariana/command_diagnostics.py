"""Report a single foreground command failure without exporting paths, input or exception text."""
from __future__ import annotations

import sys
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass
class CommandFailure:
    summary: str = ""
    details: str = ""
    reported: bool = False

    def record(self, error, *, rejected=False):
        self.reported = rejected  # The dispatcher displays a specific explanation for a rejection.
        self.summary = ("Mariana rejected the command. Check the arguments or use help." if rejected
                        else "The command failed in the native player.")
        frames = []
        trace = error.__traceback__ if error is not None else None
        while trace is not None:
            frame = trace.tb_frame
            module = frame.f_globals.get("__name__", "")
            name = frame.f_code.co_name
            if ((module in ("main", "__main__") or module.startswith("mariana."))
                    and all(part.isidentifier() for part in module.split(".")) and name.isidentifier()):
                frames.append(f"{module}.{name} (line {trace.tb_lineno})")
            trace = trace.tb_next
        self.details = "\n".join(frames[-8:])


_active: ContextVar[CommandFailure | None] = ContextVar("mariana_command_failure", default=None)


def record_rejection():
    active = _active.get()
    if active is not None:
        active.record(sys.exception(), rejected=True)


@contextmanager
def capture_command_failure():
    failure = CommandFailure()
    token = _active.set(failure)
    try:
        yield failure
    except EOFError:
        raise
    except Exception as error:
        failure.record(error)
    finally:
        _active.reset(token)
