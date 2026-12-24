"""Installing the CAD engine, with a stand-in for uv. Nothing is downloaded here."""

import json
import os
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a shell script")

UV = """#!{python}
import json, os, sys, time
from pathlib import Path
log = Path(os.environ["OPEN3DBUILDS_CACHE"]) / "calls.txt"
with log.open("a") as stream: stream.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1] == "venv":
    folder = Path(sys.argv[-1]) / "bin"
    folder.mkdir(parents=True)
    python = folder / "python"
    python.write_text("#!/bin/sh\\necho '{{\\"ok\\": true, \\"parts\\": {{\\"new\\": [\\"tag\\"]}}}}'\\n")
    python.chmod(0o755)
else:
    time.sleep(float(os.environ.get("SLOW", 0)))
    if os.environ.get("BROKEN"):
        sys.exit("Using Python 3.12\\nerror: Could not connect.")
"""


@pytest.fixture
def new(make_desk, tmp_path):
    """A computer that has uv but never ran this skill."""
    (tmp_path / "bin").mkdir()
    uv = tmp_path / "bin" / "uv"
    uv.write_text(UV.format(python=sys.executable))
    uv.chmod(0o755)
    path = f"{tmp_path / 'bin'}{os.pathsep}/usr/bin{os.pathsep}/bin"
    desk = make_desk(OPEN3DBUILDS_CACHE=str(tmp_path / "cache"), PATH=path, HOME=str(tmp_path))
    del desk.env["OPEN3DBUILDS_PYTHON"]
    desk.cache = tmp_path / "cache"
    desk.calls = lambda: (desk.cache / "calls.txt").read_text().splitlines()
    desk.design("def build(d): pass\n")
    return desk


def test_opening_the_canvas_starts_the_setup(new, until):
    answer = new("open", "--no-browser")
    assert "installed in the background" in answer["engine"]
    until(lambda: new("status")["engine"] == "ready", 20)
    stages = [e["name"] for e in new.events("engine")]
    assert stages == ["download", "check", "ready"], "the canvas shows the progress"
    assert new("open", "--no-browser")["engine"] == "ready"
    assert len([c for c in new.calls() if c.startswith("venv")]) == 1


def test_packages_are_pinned_by_hash(new):
    assert new("step")["parts"] == {"new": ["tag"]}
    (install,) = [c for c in new.calls() if c.startswith("pip install")]
    assert "--require-hashes" in install and install.endswith("scripts/requirements.txt")
    new("step")
    assert len(new.calls()) == 2, "the second run uses what is there"


def test_strength_studies_are_added_on_demand(new):
    new("step")
    new.design("def build(d):\n    d.stress('arm', fixed='<X', loaded='>X', force=3)\n")
    new("step")
    assert new.calls()[-1].endswith("scripts/requirements-studies.txt") and len(new.calls()) == 3
    new("step")
    assert len(new.calls()) == 3


def test_an_interrupted_setup_is_repaired(new):
    (new.cache).mkdir()
    new("step")
    (engine,) = new.cache.glob("engine-*")
    (engine / "ready.json").unlink()
    (engine / "half-written").write_text("x")
    assert new("step")["ok"] and not (engine / "half-written").exists()


def test_a_failed_setup_says_why(new):
    new.env["BROKEN"] = "1"
    new.live.create()
    problem = new("step", fails=True)["error"]["message"]
    assert (
        "error: Could not connect. It needs the network once" in problem
        and "Using Python" not in problem
    )
    assert [e["name"] for e in new.events("engine")] == ["download", "failed"]
    del new.env["BROKEN"]
    assert new("step")["ok"], "the next attempt starts over"


def test_commands_end_before_agents_lose_patience(new, monkeypatch, tmp_path):
    """The setup goes on in the background and the command says to try again."""
    from open3dbuilds import environment

    for key in ("OPEN3DBUILDS_CACHE", "PATH", "HOME"):
        monkeypatch.setenv(key, new.env[key])
    monkeypatch.delenv("OPEN3DBUILDS_PYTHON", raising=False)
    monkeypatch.setenv("SLOW", "3")
    with pytest.raises(ValueError, match="again in a minute"):
        environment.wait(new.folder, patience=1)
    assert environment.busy()
    assert environment.wait(new.folder, patience=20) == environment.ready()


def test_no_installer_at_all(new, tmp_path):
    (tmp_path / "bin" / "uv").unlink()
    new.env["PATH"] = str(tmp_path / "bin")
    assert "Install uv from https://docs.astral.sh/uv/" in new("step", fails=True)["error"]["message"]


def test_the_setup_command(new):
    assert new.live.create() and new("setup")["engine"] == "ready"
    assert [e["name"] for e in new.events("engine")][-1] == "ready"
    assert json.loads(next(new.cache.glob("engine-*/ready.json")).read_text())["made"]
