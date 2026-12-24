"""Commands that need no CAD engine, and what happens when the engine misbehaves."""

import json
import re
import subprocess
import sys

import pytest
from conftest import CLI, SKILL


@pytest.fixture
def actor(make_desk, tmp_path):
    """A desk whose engine is a small script with a given behaviour."""

    def make(body):
        script = tmp_path / "engine.py"
        script.write_text("import json, os, signal, sys, time\n" + body)
        # cli.py runs [interpreter, engine.py, ...]. This interpreter swaps in the script above.
        if sys.platform == "win32":
            fake = tmp_path / "python.bat"
            fake.write_text(f'@"{sys.executable}" "{script}" %*\n')
        else:
            fake = tmp_path / "python.sh"
            fake.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
            fake.chmod(0o755)
        desk = make_desk(OPEN3DBUILDS_PYTHON=str(fake))
        desk.design("def build(d): pass\n")
        return desk

    return make


def test_a_plan_shows_up_before_any_geometry(desk):
    answer = desk(
        "plan", "--title", "桌面灯", "--size", 80, 60, 40, "--part", "base=底座", "--part", "arm"
    )
    assert answer["planned"] == 2 and answer["canvas"].startswith("closed")
    (plan,) = desk.events("plan")
    assert plan["parts"] == [{"id": "base", "label": "底座"}, {"id": "arm", "label": "arm"}]
    assert plan["size"] == [80, 60, 40] and desk.live.language() == "zh"
    assert "short ASCII id" in desk("plan", "--part", "底座=base", fails=True)


def test_commands_explain_what_is_missing(desk, tmp_path):
    assert "Run open first" in desk("notes", fails=True)
    code, _, err = desk.raw("say")
    assert code == 2 and "text" in err
    desk.folder = tmp_path / "nowhere"
    assert "No such project folder" in desk("status", fails=True)


def test_start_from_an_example(desk):
    desk("open", "--no-browser")
    assert desk("init", "--example", "gears")["example"] == "gears", (
        "open has created the folder already"
    )
    assert "def build(d)" in (desk.folder / "design.py").read_text(encoding="utf-8")
    assert "already has a design.py" in desk("init", fails=True)


def test_say_hands_over_new_notes(desk):
    desk("say", "Starting with the base")
    desk.live.emit("note", id="n1", kind="note", text="Make it round")
    assert desk("say", "Next, the arm")["notes"][0]["text"] == "Make it round"
    assert "notes" not in desk("say", "Now the lid")
    assert [e["text"] for e in desk.events("say")][-1] == "Now the lid"


def test_the_answer_of_a_step(actor):
    desk = actor("print(json.dumps({'ok': True, 'parts': {'new': ['base']}, 'argv': sys.argv[2:]}))")
    desk.live.create()
    desk.live.emit("note", id="n1", kind="note", text="Round")
    answer = desk("step", "--say", "The base", "--set", "wall=3", "--next", "Designing the lid")
    assert answer["argv"] == ["step", str(desk.live.project), "--set=wall=3"]
    assert answer["notes"][0]["id"] == "n1" and answer["ok"] is True
    kinds = [e["type"] for e in desk.events()]
    assert kinds == ["session", "note", "say", "run.start", "run.end", "doing", "note.read"]
    assert desk.events("doing")[0]["text"] == "Designing the lid"
    (end,) = desk.events("run.end")
    assert end["ok"] and end["parts"] == {"new": ["base"]}


def test_a_failed_step_is_reported_on_both_sides(actor):
    desk = actor(
        "print(json.dumps({'ok': False, 'error': {'message': 'Too thin', 'line': 7}})); sys.exit(1)"
    )
    assert desk("step", "--next", "The lid", fails=True)["error"] == {"message": "Too thin", "line": 7}
    assert desk.events("doing") == [], "first this step has to work"
    (end,) = desk.events("run.end")
    assert end["ok"] is False and end["error"]["line"] == 7


@pytest.mark.skipif(sys.platform == "win32", reason="signals")
def test_a_crash_of_the_kernel(actor):
    desk = actor("os.kill(os.getpid(), signal.SIGSEGV)")
    assert "crashed (signal 11)" in desk("step", fails=True)["error"]["message"]
    assert [e["ok"] for e in desk.events("run.end")] == [False]


def test_an_engine_without_an_answer(actor):
    desk = actor("print('half a', end=''); print('disk full', file=sys.stderr); sys.exit(3)")
    assert desk("step", fails=True)["error"]["message"] == "disk full"


def test_two_runs_wait_for_each_other(actor):
    desk = actor("time.sleep(.7); print(json.dumps({'ok': True}))")
    desk.live.create()
    runs = [desk.start("step"), desk.start("step")]
    assert [run.communicate(timeout=30) and run.returncode for run in runs] == [0, 0]
    assert [e["type"] for e in desk.events("run.start", "run.end")] == ["run.start", "run.end"] * 2


def test_an_interrupted_run_does_not_block_the_next(actor, until):
    desk = actor("time.sleep(float(os.environ.get('NAP', 0))); print(json.dumps({'ok': True}))")
    desk.live.create()
    desk.env["NAP"] = "20"
    run = desk.start("step")
    until(lambda: desk.events("run.start"))
    run.kill()
    run.communicate()
    desk.env["NAP"] = "0"
    assert desk("step")["ok"]
    ends = desk.events("run.end")
    assert [e.get("interrupted", False) for e in ends] == [True, False]


def test_a_picture_needs_an_open_page(desk):
    desk("open", "--no-browser")
    assert "No browser shows the canvas" in desk("look", fails=True)


def test_replay_is_one_file_without_links(desk):
    desk.live.create(title="Lamp </script><b>")
    name = desk.live.mesh("a" * 20, b"BAM1" + b"\0" * 40)
    desk.live.emit("op", part="base", op="box", info={}, i=1, of=1, mesh=name)
    desk.live.emit("say", text="</script><script>alert(1)</script>")
    answer = desk("replay", "-o", desk.folder / "out.html")
    page = (desk.folder / "out.html").read_text(encoding="utf-8")
    assert answer["replay"].endswith("out.html")
    data = re.search(r'<script id="replay" type="application/json">(.*?)</script>', page, re.S)
    replay = json.loads(data.group(1))
    assert list(replay["meshes"]) == [name] and "alert(1)" in replay["events"][-1]["text"]
    assert "<script>alert" not in page and "pid" not in data.group(1)
    assert not re.search(r"""(?:src|href)=["'](?!data:|#)""", page.split('<script id="replay"')[0])


def test_every_command_has_help():
    done = subprocess.run([sys.executable, str(CLI), "--help"], capture_output=True, text=True)
    assert done.returncode == 0
    for name in "open plan step say doing notes reply look build verify replay close setup init".split():
        assert re.search(rf"^    {name} ", done.stdout, re.M), name


def test_the_light_commands_stay_light():
    """They run on any Python 3.9 without packages, so nothing heavy may slip in."""
    allowed = {"open3dbuilds", "ctypes"} | set(getattr(sys, "stdlib_module_names", ()))
    for name in (
        "cli.py",
        "open3dbuilds/live.py",
        "open3dbuilds/server.py",
        "open3dbuilds/environment.py",
    ):
        text = (SKILL / "scripts" / name).read_text(encoding="utf-8")
        for module in re.findall(r"^\s*(?:import|from) (\w+)", text, re.M):
            assert module in allowed or sys.version_info < (3, 10), f"{name} imports {module}"
