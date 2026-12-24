"""The CAD engine's own Python environment, apart from everything else on the computer.

It is created once in the user's cache folder, from the exact versions in requirements.txt. After that
no command needs the network or writes outside the project, so agents can work inside a sandbox.
Standard library only, Python 3.9 or later.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .live import Live, locked, read_json, running, write_private

SCRIPTS = Path(__file__).resolve().parents[1]
CORE = SCRIPTS / "requirements.txt"
STUDIES = SCRIPTS / "requirements-studies.txt"
UNUSED = 30 * 24 * 3600
HELP = (
    "It needs the network once. In a sandbox, run the setup command with network access and with "
    "permission to write to {}"
)


def cache():
    base = os.environ.get("OPEN3DBUILDS_CACHE")
    return Path(base) if base else Path.home() / ".cache" / "open3dbuilds"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def folder():
    return cache() / f"engine-{digest(CORE)}"


def ready(studies=False):
    """The interpreter that runs the engine, or None while something is missing."""
    own = os.environ.get("OPEN3DBUILDS_PYTHON")
    if own:
        return own
    home = folder()
    python = home / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    state = read_json(home / "ready.json")
    if not state or not python.exists() or (studies and state.get("studies") != digest(STUDIES)):
        return None
    try:
        os.utime(str(home / "ready.json"))
    except OSError:
        pass  # read-only in a sandbox
    return str(python)


def find(name, *places):
    found = shutil.which(name)
    return found or next((str(p) for p in (Path.home() / n for n in places) if p.is_file()), None)


def call(command):
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        lines = [line.strip() for line in done.stderr.splitlines() if line.strip()]
        lines = [line for line in lines if not line.startswith("Using Python")]
        reason = " ".join(lines[-6:]).rstrip(".")[:600] or f"{Path(command[0]).name} failed"
        raise ValueError(f"The CAD engine could not be installed: {reason}. {HELP.format(cache())}")
    return done.stdout


def install(studies=False, tell=lambda name: None):
    """Create or complete the environment. An interrupted run is repaired by the next one."""
    try:
        cache().mkdir(parents=True, exist_ok=True)
        with locked(cache() / "setup.lock", 1800, "Another setup is still running"):
            python = ready(studies)
            return python or create(studies, tell)
    except PermissionError as exc:
        raise ValueError(
            f"The CAD engine could not be installed: {exc}. {HELP.format(cache())}"
        ) from exc


def create(studies, tell):
    home = folder()
    state = read_json(home / "ready.json")
    python = home / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    uv = find("uv", ".local/bin/uv", ".cargo/bin/uv")
    pinned = None if uv else find("python3.12")
    if not uv and not pinned:
        raise ValueError(
            "The CAD engine needs uv or Python 3.12. Install uv from https://docs.astral.sh/uv/ and run "
            "this again"
        )
    tell("download")
    if not state or not python.exists():
        state = {}
        if home.exists():
            shutil.rmtree(str(home))
        call([uv, "venv", "--python", "3.12", str(home)] if uv else [pinned, "-m", "venv", str(home)])
    base = (
        [uv, "pip", "install", "--python", str(python)] if uv else [str(python), "-m", "pip", "install"]
    )
    for file, wanted in ((CORE, not state), (STUDIES, studies)):
        if wanted:
            call([*base, "--require-hashes", "-r", str(file)])
    # The first start is slow on macOS and Windows, where the system checks every new library.
    tell("check")
    call([str(python), str(SCRIPTS / "engine.py"), "warm"])
    if studies:
        state["studies"] = digest(STUDIES)
    write_private(home / "ready.json", {**state, "made": time.strftime("%Y-%m-%d")})
    for old in cache().glob("engine-*"):
        marker = old / "ready.json"
        if old != home and marker.is_file() and time.time() - marker.stat().st_mtime > UNUSED:
            shutil.rmtree(str(old), ignore_errors=True)
    return str(python)


# In the background, so that the canvas can open and the design can be written meanwhile -----------


def setup(project=None, studies=False):
    """What the setup command does. With a project, its canvas shows the progress."""
    live = Live(project) if project else None

    def tell(name, **data):
        if live:
            live.emit("engine", name=name, **data)

    began = time.time()
    if ready(studies):
        return {"engine": "ready", "python": ready(studies)}
    try:
        python = install(studies, tell)
    except ValueError as exc:
        tell("failed", message=str(exc))
        raise
    tell("ready", seconds=round(time.time() - began))
    return {"engine": "ready", "python": python, "seconds": round(time.time() - began)}


def begin(project, studies=False):
    """Start the setup on its own, unless it is done or running. Survives the end of this command."""
    if ready(studies) or busy():
        return None
    try:
        cache().mkdir(parents=True, exist_ok=True)
        arguments = ["setup", *(["--studies"] if studies else []), *([str(project)] if project else [])]
        with open(str(cache() / "setup.log"), "wb") as log:
            return detached([str(SCRIPTS / "cli.py"), *arguments], log)
    except OSError as exc:
        raise ValueError(
            f"The CAD engine could not be installed: {exc}. {HELP.format(cache())}"
        ) from exc


def busy():
    try:
        return running(int((cache() / "setup.lock").read_text() or 0))
    except (OSError, ValueError):
        return False


def wait(project, studies=False, patience=90):
    """The interpreter, once it is there. Gives up before the time limit agents set for a command."""
    deadline = time.time() + patience
    child, tried = None, False
    while True:
        alive = busy() or (child and child.poll() is None)
        python = ready(studies)
        if python:
            return python
        if not alive and tried:
            log = (cache() / "setup.log").read_text(encoding="utf-8", errors="replace").strip()
            raise ValueError(
                log[-900:].replace("open3dbuilds: ", "") or "The CAD engine could not be installed"
            )
        if not alive:
            child, tried = begin(project, studies), True
            print("Installing the CAD engine. This happens once.", file=sys.stderr)
        if time.time() > deadline:
            raise ValueError(
                "The CAD engine is still being installed in the background. This happens only once. Run "
                "the same command again in a minute"
            )
        time.sleep(0.3)


def detached(arguments, log):
    """A process that outlives this command and its terminal."""
    options = {"start_new_session": True}
    if os.name == "nt":
        options = {"creationflags": 0x00000208}  # detached, new process group
    return subprocess.Popen(
        [sys.executable, *arguments],
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=log,
        close_fds=True,
        **options,
    )


def describe(started=None):
    """For status and open."""
    if ready():
        return "ready"
    if started or busy():
        return "being installed in the background, once, usually 1 to 3 minutes"
    return "not installed yet"


if __name__ == "__main__":
    print(json.dumps({"cache": str(cache()), "engine": describe()}))
