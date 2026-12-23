"""Interactive-only line editing, isolated from playback and Electron input."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable

from prompt_toolkit import ANSI, PromptSession
from prompt_toolkit.application import get_app
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.completion import CompleteEvent, Completer, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.filters import is_searching
from prompt_toolkit.input import Input
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.key_binding.bindings.named_commands import get_by_name
from prompt_toolkit.output import Output
from prompt_toolkit.patch_stdout import patch_stdout
from prompt_toolkit.styles import Style

from mariana.command_assist import Suggestion, ValueProvider, command_corrections, command_suggestions
from mariana.command_parser import CommandSyntaxError, split_command
from mariana.commands import is_search_command
from mariana.terminal_history import SessionHistory

COMMAND_COMPLETION_STYLE = Style.from_dict({
    "completion-menu": "bg:#141925 #eef2f9",
    "completion-menu.completion": "bg:#141925 #eef2f9",
    "completion-menu.completion.current": "bg:#1b3138 #85e6cc bold noreverse",
    "completion-menu.meta.completion": "bg:#141925 #b5c0d2",
    "completion-menu.meta.completion.current": "bg:#1b3138 #d2efe8 noreverse",
    "completion-menu scrollbar.background": "bg:#1d2635",
    "completion-menu scrollbar.button": "bg:#566378",
    "bottom-toolbar": "bg:#141925 #b5c0d2 noreverse",
})


def _windows_word_erase_key(input: Input) -> str:
    # Both encodings become the same Backspace key in the editor, but retain
    # their original data. Legacy console records reverse the VT byte mapping.
    # The win32 reader module is resolved at runtime so prompts keep working
    # wherever prompt_toolkit ships a different console backend.
    from prompt_toolkit.input import win32 as win32_backend

    win32_input = getattr(win32_backend, 'Win32Input', ())
    console_reader = getattr(win32_backend, 'ConsoleInputReader', ())
    reader = getattr(input, 'console_input_reader', None)
    if isinstance(input, win32_input) and isinstance(reader, console_reader):
        return "\x7f"
    return "\x08"


class _MenuCompletion(Completion):
    mariana_choice: Suggestion


class CommandCompleter(Completer):
    """One editor behavior for CLI, Electron PTY and the TUI command line."""

    def __init__(self, value_provider: ValueProvider | None = None, *, history=None):
        self.history = history
        self.value_provider = value_provider
        self.offered_for: str | None = None
        self.declined_for: str | None = None
        self.corrections: tuple[Suggestion, ...] = ()

    def choices(self, document):
        if document.text == self.offered_for:
            return self.corrections
        choices = command_suggestions(document.text, document.cursor_position, value_provider=self.value_provider)
        if self.history is not None:
            recent = self.history.suggestions(document.text, document.cursor_position)
            seen = {choice.apply(document.text)[0].casefold() for choice in choices}
            choices = (*choices, *(c for c in recent if c.apply(document.text)[0].casefold() not in seen))
        return choices or command_corrections(document.text)

    def get_completions(self, document: Document, complete_event: CompleteEvent) -> Iterable[Completion]:
        for choice in self.choices(document):
            line, _ = choice.apply(document.text)
            # The menu's preview supports edits to the left of the caret.
            # Tab also handles edits replacing a suffix under the caret.
            right = document.text_after_cursor
            if choice.start > document.cursor_position or (right and not line.endswith(right)):
                continue
            end = len(line) - len(right)
            meta = ("Did you mean " + choice.label + "? Tab to edit · Esc to keep text"
                    if choice.kind == "correction" else choice.summary)
            candidate = _MenuCompletion(line[choice.start:end], start_position=choice.start - document.cursor_position,
                                   display=choice.label, display_meta=meta)
            candidate.mariana_choice = choice
            yield candidate

    def accept(self, buffer: Buffer):
        state = buffer.complete_state
        original = state.original_document if state else buffer.document
        selected = getattr(state.current_completion, "mariana_choice", None) if state else None
        if selected is None:
            selected = next(iter(self.choices(original)), None)
        if selected is not None:
            buffer.cancel_completion()
            line, cursor = selected.apply(original.text)
            buffer.document = Document(line, cursor)
        self.offered_for = self.declined_for = None

    def previous(self, buffer: Buffer):
        if buffer.complete_state:
            buffer.complete_previous()
        else:
            buffer.start_completion(select_last=True)

    def dismiss(self, buffer: Buffer):
        buffer.cancel_completion()
        self.declined_for = buffer.text
        self.offered_for = None

    def offer(self, buffer: Buffer) -> bool:
        """Enter offers a repair. Tab edits, Escape keeps the original available."""
        state = buffer.complete_state
        selected = getattr(state.current_completion, "mariana_choice", None) if state else None
        if selected is not None and selected.kind == "correction":
            self.accept(buffer)
            return True
        if buffer.text == self.declined_for:
            self.declined_for = None
            return False
        choices = command_corrections(buffer.text)
        if not choices:
            self.offered_for = None
            return False
        buffer.cancel_completion()
        self.offered_for, self.corrections = buffer.text, choices
        buffer.start_completion()
        return True

    def notice(self, text):
        if self.offered_for == text and self.corrections:
            names = ", ".join(row.label for row in self.corrections)
            return f"Did you mean {names}?  Tab to edit · Esc to keep your text"
        command, _, query = text.lstrip().partition(" ")
        if self.value_provider is not None and query.strip() and is_search_command(command):
            try:
                tokens = split_command(text)
            except CommandSyntaxError:
                return ""
            results = tuple(self.value_provider("find-preview", "", tuple(tokens)))
            if results:
                return "Matches · " + "  │  ".join(results)
        return ""


class CommandRecall:
    """Walk one snapshot per excursion so other windows cannot shift the cursor."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.entries = ()
        self.offset = 0
        self.draft = None
        self.owner = None

    def move(self, buffer, older):
        if self.offset and (buffer is not self.owner or buffer.text != self.entries[-self.offset]):
            # Treat an edited result as the next draft, leaving stored text unchanged.
            self.reset()
        if not self.offset:
            if not older:
                return False
            self.entries = tuple(buffer.history.get_strings())
            if not self.entries:
                return False
            self.draft, self.owner = buffer.document, buffer
        buffer.cancel_completion()
        self.offset = min(len(self.entries), self.offset + (1 if older else -1))
        if self.offset:
            text = self.entries[-self.offset]
            buffer.document = Document(text, len(text))
        else:
            buffer.document = self.draft
            self.reset()
        return True


def command_key_bindings(completer: CommandCompleter) -> KeyBindings:
    bindings = KeyBindings()
    recall = CommandRecall()

    @bindings.add("up", filter=~is_searching)
    @bindings.add("down", filter=~is_searching)
    def navigate(event: KeyPressEvent) -> None:
        buffer = event.current_buffer
        older = event.key_sequence[-1].key == "up"
        # Leave an explicitly selected completion or correction menu navigable.
        menu = buffer.complete_state
        if menu and (menu.current_completion or completer.offered_for == buffer.text):
            (buffer.complete_previous if older else buffer.complete_next)()
        elif recall.move(buffer, older):
            completer.offered_for = completer.declined_for = None
        elif menu and not older:
            buffer.complete_next()

    if sys.platform == "win32":
        @bindings.add("backspace")
        def erase_backwards(event: KeyPressEvent) -> None:
            command = ("backward-kill-word" if event.data == _windows_word_erase_key(event.app.input)
                       else "backward-delete-char")
            get_by_name(command).call(event)

    @bindings.add("tab")
    def accept_completion(event: KeyPressEvent) -> None:
        completer.accept(event.current_buffer)

    @bindings.add("s-tab")
    def previous_completion(event: KeyPressEvent) -> None:
        completer.previous(event.current_buffer)

    @bindings.add("enter")
    def submit(event: KeyPressEvent) -> None:
        if os.environ.get("MARIANA_DESKTOP") == "1" or not completer.offer(event.current_buffer):
            recall.reset()
            event.current_buffer.validate_and_handle()

    @bindings.add("escape")
    def dismiss_completion(event: KeyPressEvent) -> None:
        completer.dismiss(event.current_buffer)

    return bindings


class TerminalCommandReader:
    def __init__(self, *, input: Input | None = None, output: Output | None = None, value_provider=None) -> None:
        history = SessionHistory()
        completer = CommandCompleter(value_provider, history=history)
        bindings = command_key_bindings(completer)
        self.session: PromptSession[str] = PromptSession(
            completer=completer, key_bindings=bindings, history=history,
            complete_while_typing=True, reserve_space_for_menu=4,
            style=COMMAND_COMPLETION_STYLE,
            bottom_toolbar=lambda: completer.notice(get_app().current_buffer.text),
            enable_system_prompt=False, enable_suspend=False, enable_open_in_editor=False,
            mouse_support=False, input=input, output=output,
        )

    def read(self, prompt: str) -> str:
        # Route background messages around the active input line. The library
        # restores stdout and terminal mode on Enter, EOF, and interruption.
        with patch_stdout(raw=True):
            return self.session.prompt(ANSI(prompt))
