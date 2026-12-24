"""The canvas server: what it shows, what it accepts and what it keeps out."""

import http.client
import json
import os
import socket
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

import pytest

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


@pytest.fixture
def canvas(desk):
    desk.url = desk("open", "--no-browser", "--title", "Lamp")["canvas"]
    return desk


class Stream:
    """A browser's event stream, read by hand."""

    def __init__(self, url, **headers):
        address = urlsplit(url)
        self.link = http.client.HTTPConnection(address.netloc, timeout=8)
        self.link.request("GET", address.path + "events", headers=headers)
        self.reply = self.link.getresponse()

    def __iter__(self):
        event = {}
        for line in iter(self.reply.readline, b""):
            line = line.decode().rstrip("\n")
            if line:
                key, _, value = line.partition(": ")
                event[key] = value
            elif event:
                yield event.get("event"), json.loads(event["data"]), event.get("id")
                event = {}

    def until(self, wanted):
        found = []
        for kind, data, key in self:
            if kind == wanted or data.get("type") == wanted:
                return data, found
            found.append((data.get("type") or kind, key))
        raise AssertionError(f"The stream ended without {wanted}: {found}")

    def close(self):
        self.reply.close()  # holds the connection open by itself
        self.link.close()


def test_the_page_and_its_files(canvas, http):
    page = http(canvas.url)
    assert page.status == 200 and b"<canvas" in page.body
    policy = page.headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy and "script-src 'self'" in policy
    assert "unsafe-inline" not in policy.split("script-src")[1].split(";")[0]
    for name in ("canvas.css", "words.js", "world.js", "canvas.js", "engine.js"):
        assert http(canvas.url + "app/" + name).status == 200
    assert http(canvas.url + "ping").json["app"] == "open3dbuilds"


@pytest.mark.parametrize(
    "path",
    [
        "app/../canvas.js",
        "app/viewer.js",
        "mesh/../state.json",
        "mesh/" + "0" * 20,
        "file/design.py",
        "x",
    ]
    + [
        "app/%2e%2e/%2e%2e/%2e%2e/scripts/cli.py",
        "studio/",
        ".live/server.json",
        "file/../settings.json",
    ],
)
def test_nothing_else_is_served(canvas, http, path):
    address = urlsplit(canvas.url)
    link = http_raw(address.netloc, "GET", address.path + path)
    assert link == 404


def http_raw(netloc, method, path, body=None, **headers):
    """Without the path clean-up of urllib."""
    link = http.client.HTTPConnection(netloc, timeout=8)
    link.request(method, path, body, headers)
    status = link.getresponse().status
    link.close()
    return status


def test_commands_name_the_address_and_whether_anybody_watches(canvas):
    answer = canvas("say", "Hello")
    assert answer == {"canvas": canvas.url, "watching": False}


def test_the_address_is_a_secret(canvas, http):
    base = canvas.url.rsplit("/", 2)[0]
    assert len(canvas.url.rsplit("/", 2)[1]) >= 24
    for guess in ("/", "/events", "/ping", "/" + "A" * 24 + "/"):
        assert http(base + guess).status == 404
    if os.name != "nt":
        assert (canvas.live.root / "server.json").stat().st_mode & 0o077 == 0


def test_other_sites_cannot_reach_it(canvas, http):
    # A foreign domain that was pointed at this computer.
    assert http(canvas.url, Host="evil.example").status == 404
    note = {"text": "Print it"}
    assert http(canvas.url + "note", note, Host="evil.example").status == 403
    for origin in ("https://evil.example", "null", "http://127.0.0.1:1", None):
        assert http(canvas.url + "note", note, Origin=origin).status == 403, origin
    assert canvas.events("note") == []


def test_notes(canvas, http):
    sent = {
        "text": " Thicker here ",
        "part": "arm",
        "label": "Arm",
        "point": [1, 2.00049, 3],
        "normal": [0, 0, 1],
    }
    assert http(canvas.url + "note", {**sent, "admin": True}).json == {"id": "n1"}
    assert canvas("notes")["notes"] == [
        {
            "id": "n1",
            "part": "arm",
            "label": "Arm",
            "point": [1, 2.0, 3],
            "normal": [0, 0, 1],
            "text": "Thicker here",
            "status": "new",
        }
    ]
    assert canvas("reply", "n1", "Now 4 mm") == {"done": "n1"}
    assert canvas("notes", "--all")["notes"][0]["reply"] == "Now 4 mm"
    assert "No note n9" in canvas("reply", "n9", "?", fails=True)


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"text": "   "},
        {"text": "x" * 4001},
        {"text": 5},
        {"text": "a", "part": "../x"},
        {"text": "a", "part": "arm", "point": ["1", 2, 3]},
        {"text": "a", "part": "arm", "point": 7},
        ["text"],
    ],
)
def test_broken_notes_are_refused(canvas, http, bad):
    answer = http(canvas.url + "note", bad)
    assert answer.status == 400 and answer.json["error"] and canvas.events("note") == []


def test_oversized_and_empty_requests(canvas, http):
    assert http(canvas.url + "note", b"").status == 413
    address = urlsplit(canvas.url)
    huge = {"Origin": f"http://{address.netloc}", "Content-Length": "999999999"}
    assert http_raw(address.netloc, "POST", address.path + "note", None, **huge) == 413
    assert http(canvas.url + "note", b"{broken").status == 400
    assert http(canvas.url + "nothing", {"a": 1}).status == 404


def test_parameters_stay_in_range(canvas, http):
    spec = {"value": 3, "min": 1, "max": 8, "integer": False, "label": "Wall", "unit": "mm"}
    canvas.live.emit(
        "params", items={"wall": spec, "teeth": {**spec, "integer": True, "label": "Teeth"}}
    )
    for values in ({"wall": 99}, {"wall": "4"}, {"wall": True}, {"wall": float("nan")}, {"other": 2}):
        assert http(canvas.url + "param", {"values": values}).status == 400, values
    assert http(canvas.url + "param", {"values": {"wall": 3}}).json == {"changed": []}
    assert canvas.events("note") == []


def test_a_moved_slider_becomes_a_run_and_a_note(canvas, http, until):
    spec = {"value": 3, "min": 1, "max": 8, "integer": False, "label": "Wall", "unit": "mm"}
    canvas.live.emit("params", items={"wall": spec})
    canvas.design("def build(d):\n    d.param('wall', 3, 1, 8)\n")
    assert http(canvas.url + "param", {"values": {"wall": 4.5}}).json == {"changed": ["wall"]}
    pending = canvas.live.root / "pending"
    assert pending.exists(), "from now on the agent waits"
    (run,) = until(lambda: canvas.events("run.start"), 20)
    assert (run["kind"], run["by"]) == ("step", "user")
    until(lambda: canvas.events("run.end") and not pending.exists(), 60)
    (note,) = canvas("notes")["notes"]
    assert (note["key"], note["was"], note["value"]) == ("wall", 3, 4.5)


def test_the_agent_waits_for_moved_sliders(canvas):
    """Otherwise it would publish the values from before the move."""
    canvas.design("def build(d):\n    pass\n")
    pending = canvas.live.root / "pending"
    pending.touch()
    agent = canvas.start("step")
    time.sleep(1.5)
    assert canvas.events("run.start") == []
    canvas.raw("step", "--by", "user")  # the run that belongs to the move
    assert [e["by"] for e in canvas.events("run.start")] == ["user"]
    pending.unlink()
    agent.communicate(timeout=60)
    assert [e["by"] for e in canvas.events("run.start")] == ["user", "agent"]

    # A canvas that was killed in the middle of its work holds nobody up.
    canvas("close")
    pending.touch()
    began = time.monotonic()
    canvas.raw("step")
    assert time.monotonic() - began < 20


def test_a_slider_that_moves_again_is_one_message(canvas, http, until):
    spec = {"value": 3, "min": 1, "max": 8, "integer": False, "label": "Wall", "unit": "mm"}
    canvas.live.emit("params", items={"wall": spec, "arm": spec})
    canvas.design("def build(d):\n    d.param('wall', 3, 1, 8)\n")
    for values in ({"wall": 4}, {"arm": 5}, {"wall": 6}):
        assert http(canvas.url + "param", {"values": values}).status == 200
    found = [(n["id"], n["key"], n["was"], n["value"]) for n in canvas("notes")["notes"]]
    assert found == [("n1", "wall", 3, 6), ("n2", "arm", 3, 5)]
    state = canvas("status")
    assert (state["unreadNotes"], state["openNotes"]) == (0, 0), "a moved slider needs no answer"

    # The agent has seen the first message, so the next move is a new one.
    http(canvas.url + "param", {"values": {"wall": 7}})
    assert [(n["id"], n["value"]) for n in canvas("notes")["notes"]] == [("n3", 7)]
    http(canvas.url + "note", {"text": "Rounder"})
    assert canvas("status")["openNotes"] == 1
    # Moves that arrive during a run are worked off together, so there are fewer runs than moves.
    until(lambda: 1 <= len(canvas.events("run.start")) == len(canvas.events("run.end")), 60)


def test_pictures_only_when_asked_for(canvas, http):
    assert http(canvas.url + "shot?id=01234567", PNG).status == 400
    canvas.live.emit("look", id="01234567", view="iso", plates=False)
    assert http(canvas.url + "shot?id=01234567", b"GIF89a").status == 400
    assert http(canvas.url + "shot?id=../../x", PNG).status == 400
    assert http(canvas.url + "shot?id=01234567", PNG).status == 200
    assert (canvas.live.root / "shots/01234567.png").read_bytes() == PNG


def test_the_stream_replays_and_continues(canvas, until):
    canvas.live.emit("say", text="one")
    stream = Stream(canvas.url)
    ready, before = stream.until("ready")
    assert [kind for kind, _ in before] == ["session", "say"] and ready["events"] == 2
    assert abs(ready["now"] - time.time()) < 5 and len(ready["page"]) == 12
    until(lambda: canvas("status")["viewers"] == 1)
    canvas.live.emit("say", text="two")
    assert stream.until("say")[0]["text"] == "two"
    last = before[-1][1]
    stream.close()
    # A browser that lost the connection names the last event it has seen.
    again = Stream(canvas.url, **{"Last-Event-ID": last})
    assert again.until("ready")[1] == [("say", last.rpartition("-")[0] + "-2")]
    again.close()
    until(lambda: canvas("status")["viewers"] == 0, 3)


def test_the_stream_tells_what_the_agent_is_doing(canvas):
    stream = Stream(canvas.url)
    assert stream.until("presence")[0] == {"listening": False, "busy": None}
    with canvas.live.busy("verify"):
        assert stream.until("presence")[0]["busy"] == "verify"
    assert stream.until("presence")[0]["busy"] is None
    waiting = canvas.start("notes", "--wait", 1)
    assert stream.until("presence")[0]["listening"] is True
    assert stream.until("presence")[0]["listening"] is False
    waiting.communicate(timeout=20)
    stream.close()


def test_the_agent_learns_that_publishing_on_the_canvas_failed(canvas, http, until):
    """The person cannot repair the design, and the agent would not notice."""
    canvas.design("def build(d):\n    raise ValueError('The lid is too thin')\n")
    assert http(canvas.url + "build", {"by": "canvas"}).json == {"ok": True}
    (note,) = until(lambda: canvas.events("note"), 60)
    assert note["kind"] == "build" and canvas("status")["openNotes"] == 1
    assert "They pressed Publish on the canvas. It failed: " in canvas("notes")["notes"][0]["text"]


def test_clearing_the_canvas_reloads_open_pages(canvas):
    for number in range(5):
        canvas.live.emit("say", text=str(number))
    stream = Stream(canvas.url)
    _, before = stream.until("ready")
    # The new log is longer than the old one at once. Its first line still gives it away.
    canvas.live.create(fresh=True, title="Lamp " + "x" * 5000)
    stream.until("reset")
    stream.close()
    stale = Stream(canvas.url, **{"Last-Event-ID": before[-1][1]})
    assert stale.until("reset")[1] == []
    stale.close()


def test_the_address_survives_a_restart(canvas, http, until):
    assert canvas("close") == {"canvas": "closed"}
    assert canvas("status")["canvas"].startswith("closed")
    assert canvas("open", "--no-browser")["canvas"] == canvas.url
    assert http(canvas.url).status == 200
    assert canvas("open", "--no-browser")["session"] == "continued", "a second open joins the first"


def test_a_taken_port_is_reported(make_desk):
    first, second = make_desk("one"), make_desk("two")
    port = urlsplit(first("open", "--no-browser")["canvas"]).port
    assert "could not start" in second("open", "--no-browser", "--port", port, fails=True)


def test_it_starts_without_looking_up_names(monkeypatch):
    """Python does that for the address of every web server, which takes over ten seconds on some Macs."""
    from open3dbuilds.server import Server

    monkeypatch.setattr(socket, "getfqdn", lambda *_: pytest.fail("looked up a name"))
    server = Server(("127.0.0.1", 0), BaseHTTPRequestHandler)
    server.server_close()
    assert server.server_name == "127.0.0.1" and server.server_port > 0


def test_it_ends_with_the_project(canvas, until):
    pid = json.loads((canvas.live.root / "server.json").read_text())["pid"]
    canvas.live.log.unlink()
    from open3dbuilds.live import running

    began = time.monotonic()
    until(lambda: not running(pid), 8)
    assert time.monotonic() - began < 8
