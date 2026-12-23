"""Anonymous listen-only rooms. No controller, filesystem or pairing routes."""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import threading
import time
from collections import deque
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .room_mix import RoomRack
from .toolchain import find_tool_executable

HELP = """live start [--info] [room name]    Publish programme audio over HTTPS
live local [--private] [room name]    Preview on this computer only
live info on|off          Share titles, artist, album, progress and queue neighbours
Public info defaults off. Local preview shares details, including untagged filenames.
live fx on|off            Follow the player rack (default) or send dry audio
live status | live stop   Show the link or end the room
Anyone with the public link can listen and record. Muting speakers does not mute the room.
Share only audio you may broadcast. Requires FFmpeg and, for hosted links, tmole."""
# 48 kHz MPEG-1 Layer III, constant 128 kbps, no bit reservoir or prepended tags.
# Fixed 50-frame responses work with HTTP proxies that buffer a response until EOF.
CHUNK = 384 * 50
WINDOW = 10
SAMPLE_RATE = 48000
FRAME_BYTES = 8
FEED_GRACE = .125
PAGE = b"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Mariana Live</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#f6eee3;background:#141319;font:17px system-ui;
min-height:100svh;display:grid;place-items:center;padding:1rem}
main{width:min(100%,32rem);padding:clamp(1.4rem,6vw,3rem);background:#232128;border-radius:2rem}
strong{display:flex;align-items:center;gap:.6em;font-size:.77rem;letter-spacing:.18em}
strong:before{content:"";width:9px;height:9px;background:#ff8463;border-radius:50%}
figure{position:relative;width:62%;aspect-ratio:1;margin:2rem auto;border-radius:50%;
background:#14131a;box-shadow:10px 10px 0 #bfa4f4}
figure::before{content:"";position:absolute;inset:0;border-radius:50%;
background:radial-gradient(circle at 50% 41%,#302335 0 1.3%,transparent 1.7%),
radial-gradient(circle,#232128 3%,#fc8b66 3% 19%,transparent 19%),
repeating-radial-gradient(circle,#14131ad9 0 3px,#494154a6 4px),
conic-gradient(from 20deg,#17151c,#bb91ff 14%,#17151c 27% 52%,#9476b6 65%,#17151c 78%);
animation:spin 8s linear infinite paused}
body.on figure::before{animation-play-state:running}@keyframes spin{to{transform:rotate(360deg)}}
@media(prefers-reduced-motion:reduce){figure::before{animation:none}}
h1{font-size:clamp(1.8rem,7vw,3.5rem);line-height:1;letter-spacing:-.04em;overflow-wrap:anywhere}
button{color:#151118;background:#c9acff;border:none;border-radius:3rem;width:100%;
padding:1em;font:inherit;font-weight:700}p{color:#d1c9d9}small{display:block;margin-top:1rem}
main{width:min(100%,55rem);display:grid;gap:1.25rem;align-items:center}
section,details{min-width:0}section{width:min(100%,26rem);margin:auto}
details{padding:1.2rem;background:#302b38;border-radius:1.3rem;overflow-wrap:anywhere}
summary{cursor:pointer;font-weight:700;color:#d7beff;padding:.3rem}
summary:focus-visible,button:focus-visible{outline:3px solid #ff996f;outline-offset:3px}
h2{font-size:1.6rem;letter-spacing:-.035em;margin:.5rem 0}
details small{text-transform:uppercase;letter-spacing:.12em;color:#ffae8b;font-size:.72rem}
progress{width:100%;accent-color:#c9acff;height:.55rem;display:block;margin:.7rem 0}
#clock{font-variant-numeric:tabular-nums}details p{margin:.4rem 0}
@media(min-width:46rem){main:has(details:not([hidden])){grid-template-columns:1.1fr 1fr}
main:has(details[hidden]){max-width:32rem}}
</style><main><section><strong>MARIANA &nbsp; / &nbsp; LIVE</strong><figure aria-hidden="true"></figure>
<h1>Listening room</h1><p role="status">Checking the room...</p><button disabled>Tune in</button>
<small>Listen only &middot; No account required</small></section>
<details hidden open><summary>Media info</summary><small id="phase"></small>
<h2 id="title"></h2><p id="artist"></p><p id="album"></p>
<progress aria-label="Track progress" hidden></progress><p id="clock"></p>
<div hidden><small>Previous in queue</small><p id="previous"></p></div>
<div hidden><small>Next in queue</small><p id="next"></p></div></details></main><script src="./listen.js"></script></html>"""
SCRIPT = b"""
const btn=document.querySelector('button'), msg=document.querySelector('p');
let owner=null;
async function get(path, audio=false){
  const r=await fetch('./'+path,{cache:'no-store',credentials:'omit',redirect:'error',
    signal:AbortSignal.timeout(8500)});
  if(!r.ok) throw Object.assign(Error('Offline'),{status:r.status});
  return audio ? r.arrayBuffer() : r.json();
}
const panel=document.querySelector('details');
function clock(s){return Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');}
function display(data){
  if(!panel)return;
  panel.hidden=!data?.title;
  const item=data||{};
  for(const field of ['title','artist','album','previous','next']){
    const el=document.querySelector('#'+field);
    el.textContent=item[field]||'';
    if(field==='previous'||field==='next')el.parentElement.hidden=!item[field];
  }
  document.querySelector('#phase').textContent=[item.state,item.source].filter(Boolean).join(' / ');
  const meter=document.querySelector('progress');
  meter.hidden=!item.duration;
  meter.max=item.duration||1;
  meter.value=Math.min(meter.max,item.position||0);
  document.querySelector('#clock').textContent=item.title?
    clock(item.position||0)+(item.duration?' / '+clock(item.duration):' elapsed'):'';
}
async function info(){
  const state=await get('state');
  document.querySelector('h1').textContent=state.name;
  display(state.media);
  return state;
}
function stop(text){
  if(owner) void owner.close();
  owner=null;document.body.classList.remove('on');btn.textContent='Tune in';msg.textContent=text;
}
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
// Each MP3 contains 50 frames. Keep five frames from both neighbours so
// independent decoders and resamplers have context on either side of the cut.
const PACKET = 384 * 50, GUARD = 384 * 5;
const START_BLOCKS = 3;
async function decodeBlock(ctx, prefix, current, following) {
  const bytes = new Uint8Array(PACKET + 2 * GUARD);
  bytes.set(prefix);
  bytes.set(current, GUARD);
  bytes.set(following.subarray(0, GUARD), GUARD + PACKET);
  const decoded = await ctx.decodeAudioData(bytes.buffer);
  const frames = Math.round(decoded.sampleRate * 1.2);
  const start = decoded.length - Math.round(decoded.sampleRate * .12) - frames;
  if (start < 0 || start > frames) throw Error('Incomplete sound');
  const buffer = ctx.createBuffer(decoded.numberOfChannels, frames, decoded.sampleRate);
  for (let c = 0; c < decoded.numberOfChannels; c++) {
    buffer.copyToChannel(decoded.getChannelData(c).subarray(start, start + frames), c);
  }
  return buffer;
}
async function listen(ctx) {
  await ctx.resume();
  let next = 0, at = 0, failures = 0, prefix = null, current = null;
  const pending = [];
  while (owner === ctx) {
    try {
      if (at > ctx.currentTime + 4.8) { await wait(200); continue; }
      if (!next) {
        const state = await info();
        if (owner !== ctx) return;
        next = Math.max(state.first, state.last - START_BLOCKS - 1);
      }
      const packet = new Uint8Array(await get(next + '.mp3', true));
      if (owner !== ctx) return;
      if (packet.length !== PACKET) throw Error('Incomplete block');
      if (prefix && current) {
        const block = await decodeBlock(ctx, prefix, current, packet);
        if (owner !== ctx) return;
        pending.push(block);
        // Fill the queue once before playing. A late download starts a new
        // continuous run only after the previous queue has actually drained.
        if (at < ctx.currentTime + .025) {
          at = 0;
          msg.textContent = 'Buffering...';
          document.body.classList.remove('on');
        }
        if (at || pending.length >= START_BLOCKS) {
          if (!at) at = ctx.currentTime + .1;
          for (const buffer of pending) {
            const node = ctx.createBufferSource();
            node.buffer = buffer;
            node.connect(ctx.destination);
            node.start(at);
            at += buffer.duration;
          }
          pending.length = 0;
          msg.textContent = 'Listening live';
          document.body.classList.add('on');
        }
      }
      if (current) prefix = current.slice(-GUARD);
      current = packet;
      next++;
      failures = 0;
    } catch (error) {
      if (owner !== ctx) return;
      if (++failures >= 4) { stop('Room ended or unreachable. Try again.'); return; }
      // A transient failure retries the same number. Only an expired window
      // requires getting a new position and discarding stale decoder history.
      if (error.status === 404) {
        current = prefix = null;
        next = at = pending.length = 0;
      }
      if (at <= ctx.currentTime) {
        msg.textContent = 'Reconnecting...';
        document.body.classList.remove('on');
      }
      await wait(250 * failures);
    }
  }
}
btn.onclick=()=>{
  if(owner){stop('Stopped. Tune in to return to live audio.');return;}
  try{
    const ctx=owner=new (window.AudioContext||window.webkitAudioContext)();
    btn.textContent='Stop listening';msg.textContent='Buffering...';
    listen(ctx).catch(()=>{if(ctx===owner)stop('Audio unavailable. Try again.');});
  }catch(e){stop('Try a browser with Web Audio.');}
};
info().then(()=>msg.textContent='Ready to listen').catch(()=>msg.textContent='Room unavailable.')
  .finally(()=>btn.disabled=false);
let reading=false,ended=false;
if(panel)setInterval(async()=>{
  if(ended||reading||document.hidden)return;
  reading=true;
  try{await info();}catch(e){display(null);if(e.status===404)ended=true;}
  finally{reading=false;}
},2400);
addEventListener('pagehide',()=>{stop('Stopped.');display(null);});
"""


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, *args):
        self.slots = threading.BoundedSemaphore(32)
        super().__init__(*args)

    def process_request(self, request, client_address):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()


def _handler(room):
    class Listener(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, *args):
            pass

        def do_GET(self):
            path = urlsplit(self.path).path
            if room.done.is_set() or not path.startswith(room.prefix):
                return self.send_error(404)
            key = path[len(room.prefix):]
            if key == "":
                mime, data = "text/html; charset=utf-8", PAGE
            elif key == "listen.js":
                mime, data = "text/javascript", SCRIPT
            elif key == "state":
                with room.available:
                    state = {"name": room.name, "first": room.seq - len(room.audio) + 1, "last": room.seq}
                if room.info_enabled and room.metadata:
                    state["media"] = room.metadata
                data = json.dumps(state).encode()
                mime = "application/json"
            elif re.fullmatch(r"[1-9][0-9]{0,10}\.mp3", key):
                wanted = int(key[:-4])
                with room.available:
                    # A listener can ask for the next block immediately. Wait
                    # here instead of polling /state between every download.
                    if wanted == room.seq + 1:
                        room.available.wait_for(lambda: room.seq >= wanted or room.done.is_set(), timeout=3)
                    index = room.seq - wanted
                    data = room.audio[-1 - index] if 0 <= index < len(room.audio) else None
                if room.done.is_set():
                    return self.send_error(404)
                if index == -1:
                    return self.send_error(503)
                if data is None:
                    return self.send_error(404)
                mime = "audio/mpeg"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; "
                             "style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

    return Listener


def _kill(process):
    if process is None:
        return
    if process.poll() is None:
        with suppress(OSError, subprocess.TimeoutExpired):
            if os.name == "nt":
                subprocess.run(["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, timeout=4, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.killpg(process.pid, signal.SIGTERM)
        with suppress(OSError, subprocess.TimeoutExpired):
            process.wait(timeout=2)
        if process.poll() is None:
            with suppress(OSError):
                process.kill()
                process.wait()
    for pipe in (process.stdin, process.stdout):
        if pipe:
            with suppress(OSError):
                pipe.close()


def _spawn(args, *, reader=False):
    env = os.environ.copy()
    if reader:
        # Node may prefer ::1, while the room intentionally binds only IPv4 loopback.
        env["NODE_OPTIONS"] = "--dns-result-order=ipv4first"
    return subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL if reader else subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT if reader else subprocess.DEVNULL,
                            start_new_session=os.name != "nt", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


class _Room:
    def __init__(self, name, ring, *, projection=None, source=None, info=False):
        self.projection = projection
        self.info_enabled = info
        self.metadata = {}
        self.rack = RoomRack(source)
        self.fx_enabled = True
        self.name, self.ring = name, ring
        self.done = threading.Event()
        self.available = threading.Condition()
        self.audio = deque(maxlen=WINDOW)
        self.seq = 0
        self.prefix = "/r/" + secrets.token_urlsafe(18) + "/"
        self.encoder: subprocess.Popen | None = None
        self.tunnel: subprocess.Popen | None = None
        self.server: _Server | None = None
        self.url = ""
        self.error = ""
        self.ready = threading.Event()
        self.encoded = threading.Event()
        self.threads = []
        self.serving = False

    def worker(self, target):
        thread = threading.Thread(target=target, daemon=True, name="Mariana Live " + target.__name__)
        thread.start()
        self.threads.append(thread)

    def refresh_info(self):
        while not self.done.is_set():
            try:
                data = self.projection() if self.info_enabled and self.projection else {}
                self.metadata = data if self.info_enabled else {}
            except Exception:
                self.metadata = {}
            self.done.wait(1)

    def feed(self):
        assert self.encoder is not None and self.encoder.stdin is not None
        # The audio device supplies the clock during playback. A callback
        # arriving a few ms late is not a missing 1024-frame audio block.
        # Keep the encoder alive when the device really is idle, including
        # before the first track starts. Account for timer jitter on Windows.
        silence = bytes(int(SAMPLE_RATE * .25) * FRAME_BYTES)
        idle_since = time.monotonic()
        try:
            while not self.done.is_set():
                block = self.ring.read(FEED_GRACE)
                if self.done.is_set():
                    break
                now = time.monotonic()
                if block:
                    idle_since = now
                    self.encoder.stdin.write(self.rack.process(block, self.fx_enabled))
                else:
                    frames = min(len(silence) // FRAME_BYTES, int((now - idle_since) * SAMPLE_RATE))
                    if frames > 0:
                        self.encoder.stdin.write(silence[:frames * FRAME_BYTES])
                        idle_since += frames / SAMPLE_RATE
        except (OSError, ValueError):
            pass

    def collect(self):
        assert self.encoder is not None and self.encoder.stdout is not None
        try:
            while not self.done.is_set():
                block = self.encoder.stdout.read(CHUNK)
                if len(block) != CHUNK or block[:2] != b"\xff\xfb":
                    break
                with self.available:
                    self.seq += 1
                    self.audio.append(block)
                    self.available.notify_all()
                self.encoded.set()
        finally:
            if not self.done.is_set():
                self.error = "Live encoder stopped. Check FFmpeg and libmp3lame."
                self.done.set()
            self.encoded.set()

    def relay(self):
        assert self.tunnel is not None and self.tunnel.stdout is not None
        try:
            for line in self.tunnel.stdout:
                line = re.sub(rb"\x1b\[[0-9;]*m", b"", line)
                match = re.search(rb"https://[a-zA-Z0-9-]+\.tunnelmole\.(?:net|com)(?=[\s/\x1b]|$)", line)
                if match and not self.url:
                    self.url = match[0].decode() + self.prefix
                    self.ready.set()
        finally:
            if not self.done.is_set():
                self.error = "Public relay disconnected. Run live stop and start again."
                self.done.set()
            self.ready.set()

    def open(self, ffmpeg, public):
        origin = os.environ.get("MARIANA_LIVE_ORIGIN", "").rstrip("/") if public else ""
        if origin and not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", origin):
            raise ValueError("Set MARIANA_LIVE_ORIGIN to your HTTPS origin without a path.")
        tunnel = shutil.which("tmole")
        if public and not origin and not tunnel:
            raise ValueError("Install Tunnelmole on the host with npm install -g tunnelmole, or set "
                             "MARIANA_LIVE_ORIGIN for your own reverse proxy. Try live local to preview.")
        port = int(os.environ.get("MARIANA_LIVE_PORT", "48761")) if origin else 0
        if origin and not 1024 <= port <= 65535:
            raise ValueError("Choose a port from 1024 to 65535.")
        self.server = _Server(("127.0.0.1", port), _handler(self))
        self.encoder = _spawn([ffmpeg, "-nostdin", "-loglevel", "error", "-probesize", "32", "-analyzeduration", "0",
                               "-f", "f32le", "-ar", "48000",
                               "-ac", "2", "-i", "pipe:0", "-c:a", "libmp3lame", "-b:a", "128k",
                               "-reservoir", "0", "-id3v2_version", "0", "-write_xing", "0",
                               "-flush_packets", "1", "-f", "mp3", "pipe:1"])
        if self.projection:
            self.worker(self.refresh_info)
        self.worker(self.feed)
        self.worker(self.collect)
        if not self.encoded.wait(8) or self.done.is_set():
            raise ValueError(self.error or "Could not initialize the live encoder.")
        self.worker(self.server.serve_forever)
        self.serving = True
        if public and not origin:
            assert tunnel is not None
            self.tunnel = _spawn([tunnel, str(self.server.server_port)], reader=True)
            self.worker(self.relay)
            if not self.ready.wait(20) or not self.url or self.done.is_set():
                raise ValueError(self.error or "Tunnelmole did not return a public HTTPS address.")
        else:
            self.url = (origin or f"http://127.0.0.1:{self.server.server_port}") + self.prefix

    def close(self):
        self.done.set()
        with self.available:
            self.available.notify_all()
        if self.server:
            if self.serving:
                self.server.shutdown()
            self.server.server_close()
        _kill(self.tunnel)
        _kill(self.encoder)
        for thread in self.threads:
            thread.join(timeout=1)
        with self.available:
            self.audio.clear()


class LiveRooms:
    def __init__(self, configured=None, ring_factory=None, *, projection=None, source=None):
        self.projection = projection
        self.source = source
        self.configured = configured
        self.room: _Room | None = None
        self.lock = threading.RLock()
        self.ring_factory = ring_factory
        self.failure = ""

    def _reap(self, room):
        room.done.wait()
        with self.lock:
            if self.room is room:
                self.failure = room.error
                self.close()

    def offer(self, samples, frames):
        room = self.room
        if room and not room.done.is_set():
            room.ring.write(samples, frames)

    def close(self):
        with self.lock:
            room, self.room = self.room, None
            if room:
                room.close()

    def command(self, args):
        action, *rest = args or ["status"]
        action = action.casefold()
        with self.lock:
            if self.room and self.room.done.is_set():
                error = self.room.error
                self.close()
                if action == "status":
                    return error or "Room ended."
            if action == "stop" and not rest:
                self.close()
                self.failure = ""
                return "Room closed. Listeners may hear a few buffered seconds."
            if action in {"info", "fx"}:
                if rest not in (["on"], ["off"]) or not self.room:
                    raise ValueError(f"Use live {action} on|off with an open room.")
                enabled = rest == ["on"]
                if action == "info":
                    self.room.metadata = {}
                    self.room.info_enabled = enabled
                else:
                    self.room.fx_enabled = enabled
                return f"Listener {action} {rest[0]}. Allow for buffering."
            if action in {"start", "local"}:
                if self.room:
                    raise ValueError("A room is already running. Use live status or live stop.")
                flags = [value for value in rest if value.startswith("--")]
                if len(flags) > 1 or any(flag not in {"--private", "--info"} for flag in flags):
                    raise ValueError("Choose --info or --private.")
                info = "--info" in flags or (not flags and action == "local")
                title = " ".join(word for word in rest if word not in flags).strip() or "Mariana Live"
                if len(title) > 80 or not title.isprintable():
                    raise ValueError("Use a printable room title of up to 80 characters.")
                ffmpeg = find_tool_executable("ffmpeg", self.configured)
                if not ffmpeg:
                    raise ValueError("FFmpeg is required. Run tools setup.")
                factory = self.ring_factory
                if not factory:
                    from .broadcast import ProgramRing
                    factory = ProgramRing
                room = _Room(title, factory(), projection=self.projection, source=self.source, info=info)
                try:
                    room.open(ffmpeg, action == "start")
                except BaseException as exc:
                    room.close()
                    if isinstance(exc, OSError):
                        raise ValueError("Could not start the live server, encoder or relay.") from exc
                    raise
                self.room = room
                self.failure = ""
                threading.Thread(target=self._reap, args=(room,), daemon=True, name="Mariana Live cleanup").start()
            elif action != "status" or rest:
                return HELP
            if not self.room:
                return self.failure or "Live Rooms off. Use live local for a private preview or live start to go public."
            mode = "Public" if self.room.url.startswith("https:") else "Local preview"
            info_mode = "media + queue titles" if self.room.info_enabled else "audio only"
            fx_mode = self.room.rack.warning or ("rack FX" if self.room.fx_enabled else "dry")
            return (f"{mode} · {self.room.name} · {info_mode} · {fx_mode} · programme before speaker volume · live stop to end\n"
                    f"{self.room.url}")
