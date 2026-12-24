"""The live session of one project: an append-only event log plus content-addressed meshes.

Everything the canvas shows comes from files in PROJECT/.live, so the agent's commands never need a
network connection to it, a restarted canvas picks up where it stopped, and any tool can join in by
appending a line. Standard library only, Python 3.9 or later. See docs/protocol.md.
"""

import json
import os
import re
import secrets
import time
from contextlib import contextmanager
from pathlib import Path

FORMAT = 1
MESH_NAME = re.compile(r"[0-9a-f]{20}")
CJK = re.compile(r"[\u3400-\u9fff]")


def dumps(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def patient(action):
    """Windows refuses to replace, delete or open a file for a moment while another process uses it."""
    for attempt in range(40):
        try:
            return action()
        except PermissionError:
            if os.name != "nt" or attempt == 39:
                raise
            time.sleep(0.05)


def read_json(path, default=None):
    try:
        return json.loads(patient(lambda: path.read_text(encoding="utf-8")))
    except (FileNotFoundError, ValueError):
        return default


def swap(temp, path):
    patient(lambda: os.replace(str(temp), str(path)))


def remove(path):
    patient(lambda: path.unlink(missing_ok=True))


def append(path, line):
    """One unbuffered write per line keeps lines whole when several commands write at once."""
    if os.name != "nt":
        with open(str(path), "ab", buffering=0) as stream:
            stream.write(line)
        return
    # In append mode, Python on Windows looks for the end first and writes there afterwards. A file that
    # was opened for appending only (4) does both in one step. 7: others may read, write and delete it.
    import ctypes
    import msvcrt

    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create.restype = ctypes.c_void_p
    handle = create(str(path), 4, 7, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    with os.fdopen(msvcrt.open_osfhandle(handle, os.O_BINARY), "wb", buffering=0) as stream:
        stream.write(line)


def write_private(path, data):
    """Replace a small JSON file in one step, readable by the current user only."""
    temp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(3)}")
    fd = os.open(str(temp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    swap(temp, path)


def running(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel, code = ctypes.WinDLL("kernel32"), ctypes.c_ulong()
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = ctypes.c_void_p(kernel.OpenProcess(0x1000, False, pid))
        # A process that has ended stays known until everybody has closed it. 259: no exit code yet.
        alive = handle and kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == 259
        if handle:
            kernel.CloseHandle(handle)
        return bool(alive)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class Live:
    """Writer and reader for PROJECT/.live. Emitting is a no-op until open() created the folder."""

    def __init__(self, project):
        self.project = Path(project).resolve()
        self.root = self.project / ".live"
        self.log = self.root / "events.jsonl"
        self.meshes = self.root / "mesh"

    @property
    def active(self):
        return self.log.is_file()

    def create(self, fresh=False, **session):
        """Start a session, or join the current one. A fresh start keeps the design and its versions."""
        if self.root.is_symlink():
            raise ValueError(".live cannot be a symlink")
        self.meshes.mkdir(parents=True, exist_ok=True)
        (self.root / ".gitignore").write_text("*\n", encoding="utf-8")
        if fresh or not self.active:
            self.log.write_bytes(b"")
            for path in self.meshes.glob("*.bin"):
                path.unlink()
            (self.root / "state.json").unlink(missing_ok=True)
            self.emit("session", format=FORMAT, id=secrets.token_hex(4), **session)
            return True
        known = {k: v for k, v in session.items() if v is not None}
        if known:
            self.emit("session", format=FORMAT, id=(self.session() or {}).get("id"), **known)
        return False

    def emit(self, kind, /, **data):
        if not self.active:
            return
        line = dumps({"type": kind, "t": round(time.time(), 3), **data}) + "\n"
        append(self.log, line.encode("utf-8"))

    def mesh(self, name, payload):
        """Store a mesh once. Names are content hashes, so a cached copy can never be stale."""
        if not MESH_NAME.fullmatch(name):
            raise ValueError("Invalid mesh name")
        path = self.meshes / (name + ".bin")
        if self.active and not path.exists():
            temp = path.with_suffix(f".{os.getpid()}.{secrets.token_hex(3)}")
            temp.write_bytes(payload)
            swap(temp, path)
        return name

    def events(self, *kinds):
        """Complete lines only. A writer may be halfway through the last one."""
        if not self.active:
            return
        with open(str(self.log), "rb") as stream:
            for number, line in enumerate(stream):
                if not line.endswith(b"\n"):
                    return
                try:
                    event = json.loads(line.decode("utf-8"))
                except ValueError:
                    continue
                if not kinds or event.get("type") in kinds:
                    yield {**event, "n": number}

    def session(self):
        """Later session events refine earlier ones."""
        merged = {}
        for event in self.events("session"):
            merged.update({k: v for k, v in event.items() if v is not None})
        return merged or None

    def language(self, default=None):
        return (self.session() or {}).get("lang") or default

    # Feedback from the person at the canvas -------------------------------------------------

    def inbox(self, everything=False):
        """Messages in order. Unread ones unless everything is requested."""
        found, state = {}, {}
        for event in self.events("note", "note.read", "note.done"):
            if event["type"] == "note":
                found[event["id"]] = event  # the same id again replaces the message
                state.pop(event["id"], None)
            else:
                for key in event["ids"]:
                    state[key] = (event["type"][5:], event.get("text"))
        for note in found.values():
            note["status"], reply = state.get(note["id"], ("new", None))
            if reply:
                note["reply"] = reply
        return [n for n in found.values() if everything or n["status"] == "new"]

    def collect(self):
        """Hand unread messages to the agent and tell the canvas they arrived."""
        notes = self.inbox()
        if notes:
            self.emit("note.read", ids=[n["id"] for n in notes])
        return [present(n) for n in notes]

    def wait(self, seconds):
        """Block until someone writes on the canvas. The canvas shows that the agent is listening."""
        deadline = time.time() + seconds
        with marked(self.root / "listening.json", until=deadline):
            size = -1
            while time.time() < deadline and self.active:
                now = self.log.stat().st_size
                if now != size:
                    size = now
                    if self.inbox():
                        # Several notes are often written in one go. Leave a moment for the next one.
                        time.sleep(1.5)
                        return self.collect()
                time.sleep(0.3)
            return []

    @contextmanager
    def busy(self, kind):
        """Let the canvas tell that a command runs which draws nothing there."""
        if not self.active:
            yield
            return
        with marked(self.root / "busy.json", kind=kind):
            yield

    # One design run at a time ---------------------------------------------------------------

    def heal(self):
        """Close a run whose process was killed, so that the canvas does not wait forever."""
        opened = None
        for event in self.events("run.start", "run.end"):
            opened = event if event["type"] == "run.start" else None
        if opened and not running(opened.get("pid")):
            self.emit("run.end", run=opened["run"], ok=False, interrupted=True)

    def let_through(self, wait=45):
        """Slider moves that wait for their turn go first, or the agent would use the values from before."""
        deadline = time.monotonic() + wait
        while (self.root / "pending").exists() and time.monotonic() < deadline:
            if not running((read_json(self.root / "server.json") or {}).get("pid")):
                return
            time.sleep(0.05)

    @contextmanager
    def exclusive(self, by="agent"):
        """Serialize runs started by the agent and by the canvas. Those of the canvas wait in the background."""
        if not self.active:
            yield
            return
        if by == "agent":
            self.let_through()
        wait = 45 if by == "agent" else 900
        with locked(self.root / "run.lock", wait, "Another run is still working on this project"):
            yield


@contextmanager
def marked(path, **data):
    """A small file that says what this process does at the moment. It is gone afterwards."""
    write_private(path, {"pid": os.getpid(), **data})
    try:
        yield
    finally:
        if (read_json(path) or {}).get("pid") == os.getpid():
            remove(path)


@contextmanager
def locked(path, wait, problem):
    """One process at a time. A lock left behind by a process that was killed does not count."""
    deadline = time.monotonic() + wait
    while True:
        try:
            fd = patient(lambda: os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
            break
        except FileExistsError:
            try:
                holder = int(path.read_text() or 0)
                age = time.time() - path.stat().st_mtime
            except (OSError, ValueError):
                holder, age = 0, 0
            if (holder and not running(holder)) or (not holder and age > 5):
                remove(path)
            elif time.monotonic() > deadline:
                raise ValueError(f"{problem} (process {holder})") from None
            time.sleep(0.1)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(str(os.getpid()))
        yield
    finally:
        remove(path)


def present(note):
    """The part of a note an agent needs, without display details."""
    keep = ("id", "part", "label", "point", "normal", "text", "key", "value", "was", "status", "reply")
    return {k: note[k] for k in keep if note.get(k) not in (None, "")}


def guess_language(*texts):
    """The interface follows the language the design is written in."""
    return "zh" if any(CJK.search(t or "") for t in texts) else "en"


def releases(project):
    """Published versions, oldest first."""
    root = Path(project) / "versions"
    found = [
        p
        for p in (root.glob("v*") if root.is_dir() else ())
        if re.fullmatch(r"v\d{3,}", p.name) and (p / "files/report.json").is_file()
    ]
    return sorted(found, key=lambda p: int(p.name[1:]))
