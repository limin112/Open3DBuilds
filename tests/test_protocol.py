"""The project folder as the only link between agent, engine and canvas."""

import json
import os
import subprocess
import sys
import threading
import time

import pytest
from open3dbuilds.live import Live, guess_language, locked, present


@pytest.fixture
def live(tmp_path):
    made = Live(tmp_path)
    made.create(title="Lamp", lang="en")
    return made


def test_nothing_is_written_without_a_canvas(tmp_path):
    quiet = Live(tmp_path)
    quiet.emit("say", text="hello")
    assert quiet.mesh("0" * 20, b"x") and not quiet.active
    assert list(tmp_path.iterdir()) == []


def test_later_session_events_refine_earlier_ones(live):
    assert not live.create(title=None, lang=None)
    assert len(list(live.events("session"))) == 1, "joining without news adds no event"
    live.create(lang="zh")
    session = live.session()
    assert (session["title"], session["lang"]) == ("Lamp", "zh")


def test_a_line_that_is_still_being_written_is_left_alone(live):
    live.emit("say", text="one")
    with open(live.log, "ab") as stream:
        stream.write(b'{"type":"say","text":"half')
    assert [e["text"] for e in live.events("say")] == ["one"]
    with open(live.log, "ab") as stream:
        stream.write(b' done"}\nnot json\n')
    assert [e["text"] for e in live.events("say")] == ["one", "half done"]


def test_many_writers_keep_lines_whole(live):
    code = (
        "import sys; sys.path.insert(0, sys.argv[1])\n"
        "from open3dbuilds.live import Live\n"
        "live = Live(sys.argv[2])\n"
        "for i in range(150): live.emit('say', text=sys.argv[3] * 700, i=i)\n"
    )
    scripts = os.path.dirname(os.path.dirname(sys.modules["open3dbuilds.live"].__file__))
    writers = [
        subprocess.Popen([sys.executable, "-c", code, scripts, str(live.project), letter])
        for letter in "abcd"
    ]
    assert [w.wait(30) for w in writers] == [0] * 4
    seen = [(e["text"][0], e["i"]) for e in live.events("say") if len(set(e["text"])) == 1]
    assert sorted(seen) == [(letter, i) for letter in "abcd" for i in range(150)]


def test_notes_are_read_once_and_answered(live):
    live.emit("note", id="n1", kind="note", text="Thicker", part="arm", point=[1, 2, 3], secret="x")
    assert live.collect() == [
        {"id": "n1", "text": "Thicker", "part": "arm", "point": [1, 2, 3], "status": "new"}
    ]
    assert live.collect() == []
    live.emit("note.done", ids=["n1"], text="Now 4 mm")
    (note,) = live.inbox(everything=True)
    assert (note["status"], present(note)["reply"]) == ("done", "Now 4 mm")


def test_waiting_ends_with_the_next_note(live):
    def write():
        time.sleep(0.5)
        assert (live.root / "listening.json").is_file(), "the canvas shows that someone listens"
        live.emit("note", id="n1", kind="note", text="Round the corners")

    writer = threading.Thread(target=write)
    writer.start()
    began = time.monotonic()
    notes = live.wait(20)
    writer.join()
    assert [n["text"] for n in notes] == ["Round the corners"]
    assert time.monotonic() - began < 6 and not (live.root / "listening.json").exists()


def test_waiting_gives_up(live):
    assert live.wait(0.4) == [] and not (live.root / "listening.json").exists()


def test_a_command_that_draws_nothing_is_marked_while_it_runs(live, tmp_path):
    before = sorted(live.root.iterdir())
    with live.busy("try"):
        mark = json.loads((live.root / "busy.json").read_text())
        assert mark == {"pid": os.getpid(), "kind": "try"}
    assert sorted(live.root.iterdir()) == before
    with Live(tmp_path / "elsewhere").busy("try"):
        assert not (tmp_path / "elsewhere").exists(), "without a canvas there is nobody to tell"


def test_a_killed_run_is_closed(live):
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    live.emit("run.start", run="a", kind="step", pid=os.getpid())
    live.heal()
    assert not list(live.events("run.end")), "a run that is still going stays open"
    live.emit("run.start", run="b", kind="step", pid=gone.pid)
    live.heal()
    live.heal()
    assert [(e["run"], e["interrupted"]) for e in live.events("run.end")] == [("b", True)]


def test_locks_exclude_and_survive_a_crash(tmp_path):
    path = tmp_path / "lock"
    with locked(path, 1, "Busy"):
        with pytest.raises(ValueError, match="Busy"), locked(path, 0, "Busy"):
            pass
        assert path.exists(), "a refused attempt leaves the lock of the owner alone"
    assert not path.exists()
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    path.write_text(str(gone.pid))
    with locked(path, 0, "Busy"):
        assert int(path.read_text()) == os.getpid()


def test_a_fresh_start_keeps_the_design(live, tmp_path):
    (tmp_path / "design.py").write_text("x = 1")
    live.mesh("a" * 20, b"mesh")
    before = live.session()["id"]
    assert live.create(fresh=True, title="Lamp")
    assert live.session()["id"] != before and not list(live.meshes.iterdir())
    assert (tmp_path / "design.py").read_text() == "x = 1"


def test_a_linked_folder_is_refused(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    try:
        (tmp_path / ".live").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    except OSError:
        pytest.skip("this system does not allow links")
    with pytest.raises(ValueError, match="symlink"):
        Live(tmp_path).create()


def test_the_log_is_plain_json_lines(live):
    live.emit("say", text="盖子 <b>\u2028")
    lines = live.log.read_text(encoding="utf-8").split("\n")
    assert lines[-1] == "" and all(json.loads(line)["type"] for line in lines[:-1])


def test_languages():
    assert guess_language("Lamp", None) == "en" and guess_language("Lamp", "灯座") == "zh"
