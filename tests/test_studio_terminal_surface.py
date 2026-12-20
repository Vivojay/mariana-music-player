"""Headless input and rendering checks for local command recall and Flow navigation."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.mouse_events import MouseEventType
from prompt_toolkit.output import DummyOutput

from mariana import terminal_player, terminal_workspace
from mariana.terminal_palette import CommandPalette
from mariana.terminal_workspace import TerminalWorkspace, WorkspaceRow


def text(fragments):
    return "".join(part[1] for part in fragments)


def event(kind, x=0):
    return SimpleNamespace(event_type=MouseEventType[kind], position=SimpleNamespace(x=x))


class NativeSurfaceTests(TestCase):
    def setUp(self):
        self.app = Mock()
        self.size = self.app.output.get_size
        self.size.return_value = Size(rows=34, columns=110)
        self.enterContext(patch.object(terminal_workspace, "get_app", return_value=self.app))
        self.enterContext(patch("mariana.terminal_palette.get_app", return_value=self.app))
        self.commands = []
        self.track = SimpleNamespace(
            title="Moon", artist="Evening", position_seconds=30, duration_seconds=60, live=False, queue_position=1,
            queue_count=4, display_state="Playing", chapter=SimpleNamespace(title="Overture"), seekable=True,
        )
        self.rows = [("Moon", "Library · #1", "play 1", "id"), ("Sun", "Library · #2", "play 2", "id2")]
        self.workspace = TerminalWorkspace(lambda: self.track, lambda: "Vampire", self.commands.append,
                                           library_rows=lambda: self.rows, on_run=self.commands.append)

    def test_palette_history_controls_filter_and_clear_confirmation(self):
        history = Mock(saving=True, error="Storage unavailable")
        history.get_strings.return_value = ["seek 5", "play 2", "play 1", "queue"]
        palette = CommandPalette([WorkspaceRow("Seek", "Reposition", "seek", "Playback")], history, self.commands.append)
        palette.open("Commands")
        self.assertIn("Command palette", text(palette._title()))
        self.assertIn("History", palette._footer())
        self.assertIn("Reposition", palette._detail())
        palette.accept()
        palette.open("History", "PLAY")
        self.assertIn("saved", text(palette._title()))
        self.assertIn("Saving", palette._footer())
        self.assertEqual([r.command for r in palette.results], ["play 1", "play 2"])
        pick = palette._rows()[0][2]
        pick(event("SCROLL_DOWN"))
        self.assertEqual(palette.index, 1)
        pick(event("SCROLL_UP"))
        pick(event("MOUSE_DOWN"))
        pick(event("MOUSE_UP"))
        self.assertEqual(self.commands, ["seek", "play 1"])
        palette.clear()
        self.assertTrue(palette.clear_armed)
        palette.move(2)
        self.assertFalse(palette.clear_armed)
        history.clear.assert_not_called()
        palette.clear()
        history.clear.return_value = False
        palette.clear()
        self.assertIn(history.error, palette._detail())
        history.set_saving.return_value = False
        palette.toggle_save()
        self.assertEqual(palette.notice, history.error)
        history.set_saving.return_value = True
        history.saving = False
        palette.toggle_save()
        self.assertFalse(palette.saving)
        self.assertIn("erased", palette.notice)
        palette.query.text = "no match"
        palette.filter()
        palette.accept()
        self.assertIn("No matches", text(palette._rows()))
        history.clear.return_value = True
        history.get_strings.return_value = []
        palette.clear()
        palette.clear()
        self.assertIn("cleared", palette.notice)
        self.assertIn("start your history", text(palette._rows()))
        self.assertEqual(self.commands, ["seek", "play 1"])

    def test_library_click_keeps_stable_identity_after_rescan(self):
        workspace = self.workspace
        with self.assertRaises(ValueError):
            workspace.switch("Other")
        workspace._toggle_inspector()
        workspace.filter_library("sun")
        self.assertEqual(workspace.matches[0].command, "play 2")
        workspace.filter_library("moon")
        fragments = workspace._list_lines()
        self.assertIn("#1", text(fragments))
        self.assertNotIn("Library ·", text(fragments))
        click = fragments[0][2]
        for kind in ("SCROLL_UP", "SCROLL_DOWN", "MOUSE_DOWN"):
            click(event(kind))
        with patch.object(terminal_workspace.time, "monotonic", return_value=1.2):
            click(event("MOUSE_UP"))
            self.assertFalse(self.commands)
            self.rows[0] = ("Moon", "Library · #3", "play 3", "id")
            click(event("MOUSE_UP"))
        self.assertEqual(self.commands, ["play 3"])
        workspace._toggle_inspector()
        self.assertFalse(workspace.inspector)
        workspace.filter_library("not-found")
        self.assertEqual(workspace._detail(), [])
        workspace.switch("Keys")
        workspace.activate()
        self.assertEqual(self.commands, ["play 3"])
        self.assertIn(workspace.matches[0].detail, text(workspace._footer()))
        workspace.searching = True
        self.assertIn("clear filter", text(workspace._footer()))
        workspace.matches = [WorkspaceRow("Find", "Find", "find", aliases="f")]
        self.assertIn("Aliases", text(workspace._detail()))
        workspace._toggle_inspector()
        self.assertIn("Queue preview", text(workspace._lower_panel()))
        workspace.set_activity("play 3", "Started")
        self.assertIn("Started", text(workspace._lower_panel()))

    def test_deck_live_scrub_and_empty_state(self):
        view = self.workspace
        self.assertEqual(terminal_workspace._clock(None), "–")
        self.assertEqual(terminal_player.clock(None), "–")
        self.assertIn("━" * 12, text(terminal_player.player_lines(self.track, "Sky")))
        fragments = view._deck()
        self.assertIn("Overture", text(fragments))
        scrub = next(row[2] for row in fragments if "━" in row[1])
        scrub(event("MOUSE_DOWN", 200))
        self.assertEqual(self.commands, [])
        scrub(event("MOUSE_UP", 200))
        self.assertEqual(self.commands, ["seek 60.00s"])
        view.switch("Keys")
        self.track.live = True
        self.assertIn("LIVE", text(view._deck()))
        self.assertNotIn("+10s", text(view._deck()))
        self.track.title = self.track.artist = ""
        deck = view._deck()
        self.assertIn("Select a recording", text(deck))
        next(row[2] for row in deck if "F3" in row[1])(event("MOUSE_DOWN"))
        self.assertEqual(view.page, "Keys")

    def test_library_preview_transcript_and_visibility(self):
        for draft in ("find --all", 'find "title"', "f title:name", "f name 30", "play"):
            self.assertIsNone(terminal_player._library_draft(draft))
        self.assertEqual(terminal_player._library_draft(" F  Moon "), "Moon")
        tail = terminal_player._OutputTail(5)
        for fragment in ("", "ab", "cde", "fg"):
            tail.write(fragment)
        self.assertEqual(tail.text(), "cdefg")
        log = terminal_player._Transcript()
        log.reset_view(2)
        log.begin("queue")
        log.write("ok", 2)
        log.clear(1)
        log.write("stale", 1)
        self.assertEqual(log.snapshot(-1)[-1], "ok")
        log.begin("play")
        log.write("a" * (terminal_player._TRANSCRIPT_LIMIT + 2), 2)
        self.assertEqual(log.adjacent(1, -1), 0)
        with create_pipe_input() as pipe:
            self.assertIsNone(terminal_player.run_player(lambda: self.track, {}, self.commands.append,
                              is_visible=lambda: False, input=pipe, output=DummyOutput()))
        self.assertFalse(self.commands)
