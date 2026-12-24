"""The canvas server: one project, this computer only, nothing but the standard library.

It shows what is in PROJECT/.live and writes the person's feedback back into it. The only programs it
can start are this skill's own step and build commands for this project.
"""

import hashlib
import json
import math
import os
import queue
import re
import secrets
import select
import socket
import socketserver
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from .live import MESH_NAME, Live, dumps, read_json, releases, remove, running, swap, write_private

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "scripts" / "cli.py"
PAGE = ROOT / "assets" / "canvas"
ASSETS = {
    **{name: PAGE / name for name in ("canvas.css", "words.js", "world.js", "canvas.js")},
    "engine.js": ROOT / "assets" / "viewer" / "viewer.min.js",
}
# Not from the system, because Windows computers often have other types in their registry.
TYPES = {".css": "text/css", ".js": "text/javascript"}
IDLE = 2 * 3600  # seconds without a viewer or an event before the server ends itself
POLL = 0.1
STRICT = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)
INLINE = STRICT.replace("script-src 'self'", "script-src 'unsafe-inline'")


class Canvas:
    """What the request threads share."""

    def __init__(self, project):
        self.live = Live(project)
        self.project = self.live.project
        self.lock = threading.RLock()
        self.jobs = queue.Queue()
        self.clients = 0
        self.seen = time.time()
        self.closing = threading.Event()
        files = [PAGE / "index.html", *ASSETS.values()]
        self.page = hashlib.sha256(b"".join(p.read_bytes() for p in files)).hexdigest()[:12]

    def connected(self, change):
        with self.lock:
            self.clients += change
            self.seen = time.time()
            write_private(self.live.root / "viewers.json", {"viewers": self.clients, "pid": os.getpid()})

    def presence(self):
        """Is an agent waiting for feedback right now, and which of its commands is running?"""
        waiting = read_json(self.live.root / "listening.json") or {}
        busy = read_json(self.live.root / "busy.json") or {}
        return {
            "listening": waiting.get("until", 0) > time.time() and running(waiting.get("pid")),
            "busy": busy.get("kind") if running(busy.get("pid")) else None,
        }

    # Feedback --------------------------------------------------------------------------------

    def note(self, **data):
        with self.lock:
            key = f"n{1 + len(self.live.inbox(everything=True))}"
            if data["kind"] == "param":
                # A slider that moves again before the agent looked updates its message.
                for unread in self.live.inbox():
                    if unread.get("key") == data["key"]:
                        key, data["was"] = unread["id"], unread["was"]
            self.live.emit("note", id=key, **data)
        return key

    def last(self, kind):
        return next(iter([*self.live.events(kind)][-1:]), {})

    # Work requested on the canvas --------------------------------------------------------------

    def request(self, kind, values=None, notes=()):
        """Put a run into the queue. Until all of them are done, a mark keeps the agent's runs waiting."""
        with self.lock:
            (self.live.root / "pending").touch()
            for note in notes:
                self.note(**note)
            self.jobs.put((kind, values or {}))

    def run(self, *arguments, body=None):
        return subprocess.run(
            [sys.executable, str(CLI), *arguments],
            input=body,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )

    def work(self):
        """Runs one after another. Several slider moves in a row become one run."""
        while not self.closing.is_set():
            try:
                kind, values = self.jobs.get(timeout=1)
            except queue.Empty:
                continue
            while kind == "step":
                try:
                    following, more = self.jobs.get_nowait()
                except queue.Empty:
                    break
                if following != "step":
                    self.jobs.put((following, more))
                    break
                values = {**values, **more}
            pairs = [f"--set={k}={v!r}" for k, v in values.items()]
            done = self.run(kind, str(self.project), *pairs, "--by", "user")
            if kind == "build" and done.returncode:
                # The person cannot repair the design. The agent can, but it would not notice.
                problem = self.last("run.end").get("error", {}).get("message") or done.stderr.strip()
                self.note(
                    kind="build",
                    text=f"They pressed Publish on the canvas. It failed: {problem[-2000:]}",
                )
            with self.lock:
                if self.jobs.empty():
                    remove(self.live.root / "pending")

    def watch(self):
        """End with the project, on request, or after a long time without anyone around."""
        round_ = 0
        while not self.closing.wait(0.2):
            if (self.live.root / "stop").exists() or not self.live.active:
                break
            round_ += 1
            if round_ % 15:
                continue
            self.live.heal()
            quiet = max(self.seen, self.live.log.stat().st_mtime)
            if not self.clients and time.time() - quiet > IDLE:
                break
        self.closing.set()


def number(value, low=-1e6, high=1e6):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Expected a number")
    if not low <= value <= high:
        raise ValueError(f"Expected a number from {low} to {high}")
    return value


def handler(canvas, token):
    prefix = f"/{token}/"

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version, sys_version = "Open3DBuilds", ""

        def log_message(self, *args):
            return

        # Answers ---------------------------------------------------------------------------

        def reply(self, code, data, mime="application/json", policy=STRICT, **headers):
            if not isinstance(data, bytes):
                data = dumps(data).encode("utf-8")
            self.send_response(code)
            text = mime.startswith("text/") or mime.endswith(("json", "javascript"))
            self.send_header("Content-Type", mime + ("; charset=utf-8" if text else ""))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", headers.pop("cache", "no-store"))
            self.send_header("Content-Security-Policy", policy)
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            for key, value in headers.items():
                self.send_header(key.replace("_", "-"), value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def local(self):
            """Only pages on this computer. Stops other sites that point a domain at 127.0.0.1."""
            host = self.headers.get("Host", "")
            return bool(re.fullmatch(r"(127\.0\.0\.1|localhost|\[::1\])(:\d+)?", host))

        def handle_one_request(self):
            try:
                super().handle_one_request()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                self.close_connection = True

        # Reading ---------------------------------------------------------------------------

        def do_GET(self):
            url = urlsplit(self.path)
            if not self.local() or not url.path.startswith(prefix):
                return self.reply(404, {"error": "Unknown address"})
            name = url.path[len(prefix) :]
            if name == "":
                page = (PAGE / "index.html").read_bytes()
                return self.reply(200, page, "text/html")
            if name.startswith("app/") and name[4:] in ASSETS:
                path = ASSETS[name[4:]]
                return self.reply(200, path.read_bytes(), TYPES[path.suffix])
            if name.startswith("mesh/") and MESH_NAME.fullmatch(name[5:]):
                path = canvas.live.meshes / (name[5:] + ".bin")
                if path.is_file():
                    return self.reply(
                        200,
                        path.read_bytes(),
                        "application/octet-stream",
                        cache="private, max-age=31536000, immutable",
                    )
            if name == "events":
                return self.stream(parse_qs(url.query))
            if name == "ping":
                return self.reply(
                    200, {"app": "open3dbuilds", "pid": os.getpid(), "viewers": canvas.clients}
                )
            published = releases(canvas.project)
            if published and name == "studio/":
                page = (published[-1] / "index.html").read_bytes()
                live = b'data-live="1"'
                return self.reply(200, page.replace(b'data-live="0"', live, 1), "text/html", INLINE)
            if name == "studio/history":
                return self.reply(200, history(published))
            if published and name.startswith("file/"):
                return self.download(published[-1], name[5:])
            return self.reply(404, {"error": "Unknown address"})

        def download(self, version, name):
            report = read_json(version / "files" / "report.json", {})
            if name == "kit.zip":
                path = version / name
            elif name in report.get("files", {}):
                path = version / "files" / name
            else:
                return self.reply(404, {"error": "No such file in this version"})
            title = re.sub(r"[^\w .-]+", "", report.get("title", "")).strip() or canvas.project.name
            label = quote(f"{title} {version.name} {path.name}")
            return self.reply(
                200,
                path.read_bytes(),
                "application/octet-stream",
                Content_Disposition=f"attachment; filename*=UTF-8''{label}",
            )

        def left(self):
            """The browser closed its end. Writing to it would show that only much later."""
            waiting, _, _ = select.select([self.connection], [], [], 0)
            return bool(waiting) and not self.connection.recv(1, socket.MSG_PEEK)

        def stream(self, query):
            """Server-sent events: everything so far, a ready mark, then whatever comes next."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

            def send(data, kind=None, key=None):
                head = (f"id: {key}\n" if key else "") + (f"event: {kind}\n" if kind else "")
                self.wfile.write(f"{head}data: {data}\n\n".encode())

            def first():
                with open(str(canvas.live.log), "rb") as log:
                    return log.readline()

            opening = first()  # names the session, so it changes when the canvas is cleared
            session = (canvas.live.session() or {}).get("id")
            # A browser that lost the connection says how far it got.
            resumed = (self.headers.get("Last-Event-ID") or query.get("after", [""])[0]).rpartition("-")
            if resumed[0] and resumed[0] != session:
                return send("{}", "reset")
            after = int(resumed[2]) if resumed[0] and resumed[2].isdigit() else -1
            canvas.connected(1)
            try:
                with open(str(canvas.live.log), "rb") as log:
                    count, ready, presence, beat = 0, False, None, time.monotonic()
                    while not canvas.closing.is_set() and not self.left():
                        lines, at = [], log.tell()
                        for line in log:
                            if not line.endswith(b"\n"):
                                break
                            lines.append(line)
                            at += len(line)
                        log.seek(at)
                        if canvas.live.active and (
                            canvas.live.log.stat().st_size < at or (lines and first() != opening)
                        ):
                            return send("{}", "reset")
                        for line in lines:
                            if count > after:
                                send(line.decode("utf-8").strip(), key=f"{session}-{count}")
                            count += 1
                        if not ready:
                            send(
                                dumps({"events": count, "now": time.time(), "page": canvas.page}),
                                "ready",
                            )
                            ready = True
                        now = canvas.presence()
                        if now != presence:
                            send(dumps(now), "presence")
                            presence = now
                        if time.monotonic() - beat > 10:
                            self.wfile.write(b": still here\n\n")
                            beat = time.monotonic()
                        self.wfile.flush()
                        canvas.closing.wait(POLL)
            finally:
                canvas.connected(-1)

        # Writing ---------------------------------------------------------------------------

        def do_POST(self):
            url = urlsplit(self.path)
            name = url.path[len(prefix) :] if url.path.startswith(prefix) else None
            limit = 16_000_000 if name == "shot" else 262_144
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if not self.local() or self.headers.get("Origin") != "http://" + self.headers.get(
                "Host", ""
            ):
                self.close_connection = True
                return self.reply(403, {"error": "Requests must come from the canvas page"})
            if not 1 <= length <= limit:
                self.close_connection = True
                return self.reply(413, {"error": "Request empty or too large"})
            body = self.rfile.read(length)
            try:
                if name == "shot":
                    return self.shot(parse_qs(url.query).get("id", [""])[0], body)
                data = json.loads(body.decode("utf-8"))
                if not isinstance(data, dict):
                    raise TypeError("Expected an object")
                action = {
                    "note": self.note,
                    "param": self.param,
                    "build": self.build,
                    "studio/rebuild": self.rebuild,
                }.get(name)
                return action(data) if action else self.reply(404, {"error": "Unknown address"})
            except (ValueError, TypeError, KeyError) as exc:
                return self.reply(400, {"error": str(exc)})

        def note(self, data):
            text = data.get("text")
            if not isinstance(text, str) or not 1 <= len(text.strip()) <= 4000:
                raise ValueError("Write something first, at most 4000 characters")
            extra = {}
            if data.get("part") is not None:
                if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,60}", str(data["part"])):
                    raise ValueError("Unknown part")
                extra["part"] = data["part"]
                extra["label"] = str(data.get("label") or data["part"])[:120]
                for key in ("point", "normal"):
                    if data.get(key) is not None:
                        extra[key] = [round(number(v), 3) for v in data[key]][:3]
            return self.reply(200, {"id": canvas.note(kind="note", text=text.strip(), **extra)})

        def param(self, data):
            known = canvas.last("params").get("items", {})
            changes, notes = {}, []
            for key, value in data["values"].items():
                if key not in known:
                    raise ValueError(f"Unknown parameter {key}")
                spec = known[key]
                number(value, spec["min"], spec["max"])
                if value != spec["value"]:
                    changes[key] = int(value) if spec["integer"] else value
                    notes.append(
                        {
                            "kind": "param",
                            "key": key,
                            "label": spec["label"],
                            "value": value,
                            "was": spec["value"],
                        }
                    )
            if changes:
                canvas.request("step", changes, notes)
            return self.reply(200, {"changed": list(changes)})

        def build(self, data):
            canvas.request("build")
            return self.reply(200, {"ok": True})

        def rebuild(self, data):
            """Edits made in the studio, applied to the exact version they were made on."""
            if not isinstance(data.get("base"), str) or not data["base"]:
                raise ValueError("Missing base version")
            done = canvas.run(
                "build", str(canvas.project), "--from-stdin", "--by", "user", body=dumps(data)
            )
            if done.returncode:
                return self.reply(422, {"error": done.stderr.strip()[-800:] or "The build failed"})
            return self.reply(200, {"ok": True})

        def shot(self, key, body):
            wanted = any(e.get("id") == key for e in canvas.live.events("look"))
            if not wanted or not re.fullmatch(r"[0-9a-f]{8}", key) or body[:8] != b"\x89PNG\r\n\x1a\n":
                raise ValueError("Unexpected picture")
            folder = canvas.live.root / "shots"
            folder.mkdir(exist_ok=True)
            part = folder / (key + ".part")
            part.write_bytes(body)
            swap(part, folder / (key + ".png"))
            return self.reply(200, {"ok": True})

    return Handler


def history(published):
    rows = []
    for version in published:
        report = read_json(version / "files" / "report.json", {})
        rows.append(
            {
                "version": version.name,
                **{k: report.get(k) for k in ("title", "revision", "sourceHash", "time", "settings")},
            }
        )
    return rows


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows, two programs could then use the same port

    def server_bind(self):
        """HTTPServer also looks up the name of its address. On some Macs that takes over ten seconds."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def serve(project, port=0):
    """Run until closed. Keeps its address across restarts so that an open tab reconnects."""
    canvas = Canvas(project)
    file = canvas.live.root / "server.json"
    before = read_json(file) or {}
    token = before.get("token") or secrets.token_urlsafe(18)
    made = handler(canvas, token)
    try:
        server = Server(("127.0.0.1", port or before.get("port", 0)), made)
    except OSError:
        if port:
            raise
        server = Server(("127.0.0.1", 0), made)
    for mark in ("stop", "pending"):
        remove(canvas.live.root / mark)
    address = f"http://127.0.0.1:{server.server_port}/{token}/"
    write_private(file, {"pid": os.getpid(), "port": server.server_port, "token": token, "url": address})
    write_private(canvas.live.root / "viewers.json", {"viewers": 0, "pid": os.getpid()})
    for job in (canvas.work, canvas.watch):
        threading.Thread(target=job, daemon=True).start()
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
    try:
        while not canvas.closing.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    canvas.closing.set()
    server.shutdown()
    server.server_close()
    for name in ("stop", "viewers.json"):
        remove(canvas.live.root / name)
    # Port and token stay, so that the same address works after the next open.
    if canvas.live.active:
        write_private(file, {"pid": None, "port": server.server_port, "token": token, "url": address})
