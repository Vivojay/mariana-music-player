"""Terminal mini player. The UI never opens media or owns playback."""
from __future__ import annotations

import atexit
import contextlib
import json
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

_lock = threading.Lock()
_child = None


def close():
    global _child
    with _lock:
        child, _child = _child, None
    if child is not None and child.poll() is None:
        with contextlib.suppress(OSError):
            child.terminate()
            try:
                child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                child.kill()


def dispatch(message, current, control):
    """Bind every click to the occurrence rendered when the user clicked."""
    if not isinstance(message, dict) or not current.media or not current.session_id:
        return False
    action = message.get("action")
    if message.get("session") != current.session_id or action not in ("play", "pause", "next", "previous", "seek"):
        return False
    args = {"origin": "mini-player", "media_id": current.media.stable_id}
    if action == "seek":
        target = message.get("seconds")
        if isinstance(target, bool) or not isinstance(target, int | float):
            return False
        if not current.duration or not 0 <= target <= current.duration:
            return False
        args["target_seconds"] = target
    return control("playback." + action, args).get("ok") is True


def show(snapshot, control, allowed, blocked, theme):
    global _child
    with _lock:
        if _child is not None and _child.poll() is None:
            return
        args = ["--mariana-mini"] if getattr(sys, "frozen", False) else ["-m", "mariana.mini_widget"]
        child = subprocess.Popen([sys.executable, *args], cwd=Path(__file__).resolve().parents[1],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        reader, writer = child.stdout, child.stdin
        if reader is None or writer is None:
            for pipe in (reader, writer):
                if pipe is not None:
                    with contextlib.suppress(OSError):
                        pipe.close()
            with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                child.kill()
                child.wait(timeout=1)
            raise ValueError("Mini player could not open its control connection.")
        _child = child
    started = threading.Event()
    error = ""

    def receive():
        nonlocal error
        try:
            for line in reader:
                if line.strip() == "ready":
                    started.set()
                elif child is _child and allowed():
                    current = snapshot()
                    if current.media and not blocked(current.media):
                        ok = dispatch(json.loads(line), current, control)
                        error = "" if ok else "Action unavailable"
        except (OSError, ValueError):
            error = "Control unavailable"
        finally:
            reader.close()

    def send():
        try:
            while child is _child and child.poll() is None and allowed():
                snap = snapshot()
                media = snap.media
                if media and blocked(media):
                    return
                state = {"session": snap.session_id, "title": (media.title if media else "") or "Mariana",
                         "playing": snap.state in ("playing", "crossfading"), "time": snap.position,
                         "duration": snap.duration or 0, "error": error, "occasion": theme()}
                writer.write(json.dumps(state) + "\n")
                writer.flush()
                time.sleep(.35)
        except OSError:
            return
        finally:
            with contextlib.suppress(OSError):
                writer.close()

    threading.Thread(target=receive, daemon=True).start()
    threading.Thread(target=send, daemon=True).start()
    if not started.wait(4):
        close()
        raise ValueError("Mini player needs a graphical display and Python Tk.")


def main():
    import tkinter as tk

    root = tk.Tk()
    root.title("Mariana Mini")
    root.geometry("360x152")
    root.minsize(312, 146)
    root.configure(bg="#151920")
    root.attributes("-topmost", True)
    inbox = queue.SimpleQueue()
    state = {}
    drag = []
    title = tk.Label(root, fg="white", bg="#151920", font=("Segoe UI", 11, "bold"), anchor="w")
    title.pack(fill="x", padx=14, pady=(9, 0))
    progress = tk.Scale(root, orient="horizontal", showvalue=False, bg="#151920", troughcolor="#394250",
                        highlightthickness=0, bd=0, sliderlength=16)
    progress.pack(fill="x", padx=14)
    row = tk.Frame(root, bg="#151920")
    row.pack(fill="x", padx=12, pady=4)

    def click(action, *args):
        print(json.dumps({"action": action, "session": args[0] if args else state.get("session"),
                          "seconds": progress.get()}), flush=True)

    def seek(_):
        if drag:
            click("seek", drag.pop())

    def begin_seek(_):
        drag[:] = [state.get("session")]

    progress.bind("<ButtonPress-1>", begin_seek)
    progress.bind("<ButtonRelease-1>", seek)
    progress.bind("<KeyRelease>", lambda _: click("seek"))
    buttons = []
    for label, action in (("Prev", "previous"), ("Play", "play"), ("Next", "next")):
        button = tk.Button(row, text=label, command=lambda name=action: click(name), relief="flat", bd=0,
                           padx=5, pady=5, bg="#30394a", fg="white")
        button.pack(side="left", expand=True, fill="x", padx=2)
        buttons.append(button)
    pin = tk.BooleanVar(value=True)
    tk.Checkbutton(row, text="Pin", variable=pin, command=lambda: root.attributes("-topmost", pin.get()),
                   bg="#151920", fg="white", selectcolor="#283041").pack(side="right")
    note = tk.Label(root, bg="#151920", fg="#b7c6df")
    note.pack()

    def receive():
        try:
            for line in sys.stdin:
                inbox.put(json.loads(line))
        finally:
            inbox.put(None)

    def tick():
        while not inbox.empty():
            data = inbox.get()
            if data is None:
                root.destroy()
                return
            state.update(data)
            title.configure(text=state["title"].replace("\n", " ")[:75])
            if not drag:
                progress.configure(to=state["duration"], state="normal" if state["duration"] else "disabled")
                progress.set(state["time"])
            action = "pause" if state["playing"] else "play"
            buttons[1].configure(text=action.title(), command=lambda name=action: click(name),
                                 bg="#99e7cc" if state["occasion"] else "#9edaff", fg="#101621")
            pos, end = int(state["time"]), int(state["duration"])
            note.configure(text=state["error"] or f"{pos // 60}:{pos % 60:02}  /  {end // 60}:{end % 60:02}")
        root.after(100, tick)

    threading.Thread(target=receive, daemon=True).start()
    root.bind("<Escape>", lambda _: root.destroy())
    print("ready", flush=True)
    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
else:
    atexit.register(close)
