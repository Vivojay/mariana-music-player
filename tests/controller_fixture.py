"""Serve a synthetic playback session to the local browser test over loopback."""
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from mariana.command_catalog import serialize_command_catalog  # noqa: E402
from mariana.public_session import PublicSession  # noqa: E402
from mariana.web_session import make_server  # noqa: E402


def main():
    from test_public_session import ASSETS, native

    hub = PublicSession(native, "flow")
    hub.publish({"occurrence": "first", "media_id": "recording", "title": "Test recording",
                 "display_state": "Playing", "state": "playing", "duration_seconds": 120,
                 "position_seconds": 10, "seekable": True})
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
                        owner.lyrics_projection = lambda lyric=text: {
                            "visible": True, "media_id": "recording", "state": "timed",
                            "active": {"text": lyric}, "ticket": 19,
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
