"""Shared helpers. Every test works in its own temporary project and closes the canvas it opened."""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.dont_write_bytecode = True  # keep the skill folder clean
ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "open3dbuilds"
CLI = SKILL / "scripts" / "cli.py"
sys.path.insert(0, str(SKILL / "scripts"))

from open3dbuilds.live import Live  # noqa: E402


def pytest_terminal_summary(terminalreporter):
    """On GitHub, show each failure next to the pull request. Logs are only visible after signing in."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    for report in [r for kind in ("failed", "error") for r in terminalreporter.stats.get(kind, [])][:9]:
        text = report.longreprtext[-3000:]
        for sign, code in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
            text = text.replace(sign, code)
        print(f"\n::error file={report.location[0]},title={report.nodeid.split('::')[-1]}::{text}")


class Failed(Exception):
    """A command that ended with an error. str() is what the agent would read."""


class Desk:
    """One project folder and the commands an agent runs in it."""

    def __init__(self, folder, env):
        self.folder = folder
        self.env = {**os.environ, "PYTHONIOENCODING": "utf-8", **env}
        self.live = Live(folder)

    def start(self, command, *rest):
        return subprocess.Popen(
            [sys.executable, str(CLI), command, str(self.folder), *map(str, rest)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=self.env,
        )

    def raw(self, command, *rest):
        child = self.start(command, *rest)
        out, err = child.communicate(timeout=180)
        return child.returncode, out, err

    def __call__(self, command, *rest, fails=False):
        """The JSON answer. With fails=True, the answer of a command that is expected to fail."""
        code, out, err = self.raw(command, *rest)
        if bool(code) != fails:
            raise Failed(f"{command} ended with {code}\n{out[-2000:]}\n{err[-2000:]}")
        try:
            return json.loads(out)
        except ValueError:
            if fails:
                return err.strip()
            raise

    def design(self, text):
        (self.folder / "design.py").write_text(text, encoding="utf-8")

    def events(self, *kinds):
        return list(self.live.events(*kinds))


@pytest.fixture
def make_desk(tmp_path):
    desks = []

    def make(name="desk", **env):
        folder = tmp_path / name
        folder.mkdir(exist_ok=True)
        # The interpreter of the tests also runs the engine, unless the test says otherwise.
        desks.append(Desk(folder, {"OPEN3DBUILDS_PYTHON": sys.executable, **env}))
        return desks[-1]

    yield make
    for desk in desks:
        if (desk.live.root / "server.json").is_file():
            desk.raw("close")


@pytest.fixture
def desk(make_desk):
    return make_desk()


class Reply:
    def __init__(self, status, headers, body):
        self.status, self.headers, self.body = status, headers, body

    @property
    def json(self):
        return json.loads(self.body)


@pytest.fixture
def http():
    def call(url, data=None, **headers):
        """One request. Data makes it a POST that claims to come from the canvas page."""
        headers = {k.replace("_", "-"): v for k, v in headers.items()}
        if data is not None:
            data = data if isinstance(data, bytes) else json.dumps(data).encode()
            headers.setdefault("Origin", url[: url.index("/", 8)])
        request = urllib.request.Request(url, data, {k: v for k, v in headers.items() if v is not None})
        try:
            with urllib.request.urlopen(request, timeout=10) as reply:
                return Reply(reply.status, reply.headers, reply.read())
        except urllib.error.HTTPError as error:
            return Reply(error.code, error.headers, error.read())

    return call


def until(check, seconds=10, every=0.05):
    """Wait for something that another process does."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = check()
        if found:
            return found
        time.sleep(every)
    raise AssertionError(f"Still waiting after {seconds} s: {check}")


@pytest.fixture(name="until")
def until_fixture():
    return until
