"""Serve a synthetic playback session to the local browser test over loopback."""
import json
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mariana.command_catalog import serialize_command_catalog  # noqa: E402
from mariana.public_session import PublicSession  # noqa: E402
from mariana.web_session import make_server  # noqa: E402


def main():
    from test_public_session import ASSETS, native

    rows = [(f"Recording {index}", "Artist", "", f"/private/{index}.flac") for index in range(1, 481)]
    cover = (ROOT / "res/mariana-wave.png").read_bytes()

    prefs = {}

    def configure():
        session = native()
        session.library = lambda: rows
        session.listener_delay = {"11223344": 5800}.get
        session.timing_store = SimpleNamespace(get_state=prefs.get, set_state=prefs.__setitem__)
        session.current_cover = lambda key: (cover, "image/png") if key == "test-cover" else None
        return session

    hub = PublicSession(configure, "flow")
    offset = 0
    hub.publish({"occurrence": "first", "media_id": "recording", "title": "Test recording",
                 "display_state": "Playing", "state": "playing", "duration_seconds": 120,
                 "listener_target": {"delay": 1.8, "age": 10, "timingRoom": "r" * 22},
                 "position_seconds": 10, "seekable": True, "source": "url",
                 "audio_downloadable": True, "cover_state": "disabled"})
    with make_server(None, ASSETS, list(serialize_command_catalog()), gateway=hub) as server:
        hub.origin = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(json.dumps(hub.link()), flush=True)
        try:
            for line in sys.stdin:
                request = line.strip()
                if request == "next":
                    item = hub.take()
                    result = None
                    if item:
                        owner, command = item
                        result = [command, owner.lyrics_target, owner.lyrics_ticket]
                        text = "Alternate line" if command == "lyrics pick 2" else "First line"
                        if command.startswith("lyrics offset "):
                            offset = int(command.split()[-1])
                        if owner.control_request and owner.control_request.action == "download-art":
                            hub.publish({**hub.playback, "cover_key": "test-cover", "cover_state": "ready"})
                        owner.lyrics_projection = lambda lyric=text, ms=offset, follow_listener=False, **clock: {
                            "visible": True, "media_id": "recording", "state": "timed",
                            "active": {"text": "Delayed cue" if follow_listener else lyric}, "ticket": 19, "offset_ms": ms,
                            "matches": [{"title": "First version"}, {"title": "Second version"}],
                        }
                        owner.finish("OK", ok=True)
                elif request.startswith(("web approve ", "web permissions ", "web revoke ")):
                    result = hub.terminal(request, lambda _: None)
                else:
                    raise ValueError("Unknown fixture step")
                print(json.dumps(result), flush=True)
        finally:
            hub.close()
            server.shutdown()
            thread.join(3)


if __name__ == "__main__":
    main()
