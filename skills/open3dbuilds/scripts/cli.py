#!/usr/bin/env python3
"""Open3DBuilds: design printable parts with an agent while a canvas shows every step.

Start with `open`, describe the parts with `plan`, then edit design.py and call `step` after each
change. The project folder always comes right after the command. Python 3.9+, no packages needed here.
CAD work runs in its own environment, which uv installs on first use.
"""

import argparse
import base64
import gzip
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from contextlib import nullcontext
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from open3dbuilds import environment  # noqa: E402
from open3dbuilds.live import Live, guess_language, read_json, running  # noqa: E402

ENGINE = HERE / "engine.py"
EXAMPLES = HERE.parent / "assets" / "examples"
VIEWS = ("iso", "front", "back", "left", "right", "top", "bottom")
DIRECT = (
    "build verify history restore inspect printers check-printers import-printers slice-check selftest"
).split()


def show(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


# The CAD engine ----------------------------------------------------------------------------------


def engine(arguments, project=None, body=None):
    """Run engine.py in its own environment. Strength studies need gmsh, which is GPL software, so it
    is installed only when a design asks for one."""
    file = project / "design.py" if project else None
    asks = file and file.is_file() and re.search(r"\.stress\(", file.read_text(encoding="utf-8"))
    python = environment.wait(project, bool(asks) or "--full" in arguments)
    return subprocess.run(
        [python, str(ENGINE), *arguments],
        input=body,
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONUTF8": "1"},  # Windows would use the encoding of its language
        check=False,
    )


def ask(live, kind, arguments, body=None):
    """The answer of an engine command, and what went wrong if anything did."""
    done = engine([kind, str(live.project), *arguments], live.project, body)
    try:
        result = json.loads(done.stdout)
    except ValueError:
        result = None
    problem = result.get("error") if isinstance(result, dict) else None
    if done.returncode and not problem:
        lines = [line for line in done.stderr.strip().splitlines() if line.strip()]
        message = lines[-1] if lines else f"The CAD engine stopped with code {done.returncode}"
        if done.returncode < 0 or done.returncode >= 0xC0000000:
            sign = f"signal {-done.returncode}" if done.returncode < 0 else hex(done.returncode)
            message = f"The CAD kernel crashed ({sign}). Simplify the last change"
        problem = {"message": message[-800:]}
    return result, problem


def tracked(live, kind, arguments, by, body=None):
    """Run the engine between run.start and run.end, whatever happens to it."""
    key = secrets.token_hex(3)
    with live.exclusive(by):
        live.heal()
        live.emit("run.start", run=key, kind=kind, by=by, pid=os.getpid())
        began, result, problem = time.time(), None, {"message": "The run stopped unexpectedly"}
        try:
            result, problem = ask(live, kind, arguments, body)
        except KeyboardInterrupt:
            problem = {"message": "Interrupted"}
        except (OSError, ValueError) as exc:
            problem = {"message": str(exc)}
        finally:
            news = result.get("parts") if kind == "step" and isinstance(result, dict) else None
            live.emit(
                "run.end",
                run=key,
                ok=not problem,
                seconds=round(time.time() - began, 1),
                **({"error": problem} if problem else {}),
                **({"parts": news} if news else {}),
            )
    return result, problem


# The canvas --------------------------------------------------------------------------------------


def server(live):
    """The running server of this project, or None."""
    info = read_json(live.root / "server.json") or {}
    return info if info.get("pid") and running(info["pid"]) else None


def viewers(live):
    info = server(live)
    seen = read_json(live.root / "viewers.json") or {}
    return seen.get("viewers", 0) if info and seen.get("pid") == info["pid"] else 0


def canvas_state(live):
    """Where the canvas is, and whether anybody has it open."""
    info = server(live)
    if not info:
        return {"canvas": "closed, run open to show it"}
    return {"canvas": info["url"], **({} if viewers(live) else {"watching": False})}


def respond(live, result, by="agent"):
    """Every answer to the agent carries the canvas and whatever the person wrote meanwhile."""
    notes = live.collect() if by == "agent" else []
    show({**result, **canvas_state(live), **({"notes": notes} if notes else {})})


def answers(info):
    try:
        with urllib.request.urlopen(info["url"] + "ping", timeout=2) as reply:
            return json.load(reply).get("app") == "open3dbuilds"
    except (OSError, ValueError):
        return False


def open_canvas(args, live):
    created = live.create(
        fresh=args.fresh,
        title=args.title,
        lang=args.lang or (guess_language(args.title) if args.title else None),
    )
    if args.foreground:
        from open3dbuilds.server import serve

        print("The canvas runs until you press Ctrl+C.", file=sys.stderr)
        serve(live.project, args.port)
        return None
    info = server(live)
    if info and args.port and args.port != info["port"]:
        close_canvas(live)
        info = None
    if not info:
        log = live.root / "server.log"
        command = [str(HERE / "cli.py"), "serve", str(live.project), "--port", str(args.port)]
        with open(str(log), "wb") as stream:
            child = environment.detached(command, stream)
        deadline = time.time() + 12
        while time.time() < deadline and child.poll() is None:
            info = server(live)
            # The Python of a virtual environment on Windows starts another one, with its own number.
            if info and (info["pid"] == child.pid or os.name == "nt"):
                break
            time.sleep(0.05)
        else:
            reason = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()
            raise ValueError(
                "The canvas server could not start"
                + (f": {reason[-1]}" if reason else "")
                + ". If this shell is sandboxed, run the open command outside the sandbox. "
                "All other commands work without a network connection"
            )
    installing = environment.begin(live.project)
    watching = viewers(live)
    opened = False
    if not args.no_browser and not watching:
        try:
            opened = webbrowser.open(info["url"])
        except webbrowser.Error:
            opened = False
    return {
        "canvas": info["url"],
        "project": str(live.project),
        "session": "new" if created else "continued",
        "browser": "already open" if watching else "opened" if opened else "open the address by hand",
        "engine": environment.describe(installing),
    }


def close_canvas(live):
    info = server(live)
    if not info:
        return {"canvas": "was not open"}
    (live.root / "stop").touch()
    deadline = time.time() + 6
    while running(info["pid"]) and time.time() < deadline:
        time.sleep(0.1)
    return {"canvas": "still closing" if running(info["pid"]) else "closed"}


def look(live, view, part, plates, everything=False):
    """Ask the open page for a picture, so that the agent can check the shape itself."""
    if not viewers(live):
        raise ValueError("No browser shows the canvas. Run open first")
    key = secrets.token_hex(4)
    data = {"part": part, "plates": plates, "all": everything}
    live.emit("look", id=key, view=view, **{k: v for k, v in data.items() if v})
    path = live.root / "shots" / (key + ".png")
    deadline = time.time() + 20
    while time.time() < deadline:
        if path.is_file():
            return {"image": str(path), "view": view}
        time.sleep(0.1)
    raise ValueError("The canvas did not answer. Is its tab still open?")


def replay(live, target):
    """One HTML file that plays the whole session anywhere, without a server."""
    from open3dbuilds.server import ASSETS, PAGE

    keep = (
        "session",
        "design",
        "plan",
        "say",
        "run.start",
        "run.end",
        "params",
        "op",
        "part",
        "part.gone",
    )
    keep += ("checks", "motion", "plates", "release", "note", "note.read", "note.done")
    events = [{k: v for k, v in e.items() if k not in ("n", "pid")} for e in live.events(*keep)]
    names = set(re.findall(r'"(?:mesh|removed|added)":"([0-9a-f]{20})"', live.log.read_text("utf-8")))
    meshes = {
        name: base64.b64encode(
            gzip.compress((live.meshes / f"{name}.bin").read_bytes(), 9, mtime=0)
        ).decode()
        for name in sorted(names)
        if (live.meshes / f"{name}.bin").is_file()
    }
    page = (PAGE / "index.html").read_text(encoding="utf-8")
    data = json.dumps({"events": events, "meshes": meshes}, ensure_ascii=False, separators=(",", ":"))
    page = page.replace(
        "<!-- replay -->",
        '<script id="replay" type="application/json">' + data.replace("<", "\\u003c") + "</script>",
    )
    for name, path in ASSETS.items():
        text = path.read_text(encoding="utf-8")
        if name.endswith(".css"):
            page = page.replace(f'<link rel="stylesheet" href="app/{name}">', f"<style>{text}</style>")
        else:
            code = text.replace("</script", "<\\/script")
            page = page.replace(f'<script src="app/{name}"></script>', f"<script>{code}</script>")
    if 'src="app/' in page or 'href="app/' in page:
        raise ValueError("The canvas page references a file that the replay does not include")
    target.write_text(page, encoding="utf-8")
    return {"replay": str(target.resolve()), "megabytes": round(target.stat().st_size / 1e6, 1)}


# Commands ----------------------------------------------------------------------------------------


def parse(argv):
    parser = argparse.ArgumentParser(
        prog="open3dbuilds", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(name, text):
        made = commands.add_parser(name, help=text, description=text)
        made.add_argument("project", type=Path)
        return made

    c = command("open", "Open the canvas in the browser. Creates the project folder if needed")
    c.add_argument("--title")
    c.add_argument("--lang", choices=("zh", "en"), help="Interface language, guessed from the title")
    c.add_argument("--fresh", action="store_true", help="Clear the canvas. Keeps design.py and versions")
    c.add_argument("--no-browser", action="store_true")
    c.add_argument("--port", type=int, default=0)
    c.add_argument("--foreground", action="store_true", help="Stay attached until Ctrl+C")

    c = command("plan", "Show what is going to be built before there is any geometry")
    c.add_argument("--title")
    c.add_argument("--summary")
    c.add_argument(
        "--size", nargs=3, type=float, metavar=("X", "Y", "Z"), help="Rough size of what is made, in mm"
    )
    c.add_argument("--part", action="append", default=[], metavar="ID=LABEL")

    c = command("step", "Run design.py and show what changed. Returns sizes, checks and new notes")
    c.add_argument("--say", metavar="TEXT", help="One line for the person watching")
    c.add_argument("--next", metavar="TEXT", help="What you do after this step. The canvas shows it")
    c.add_argument("--set", action="append", default=[], metavar="KEY=NUMBER", help="Change a parameter")
    c.add_argument("--by", default="agent", help=argparse.SUPPRESS)

    c = command("try", "Run design.py like step, but show and store nothing")
    c.add_argument("--set", action="append", default=[], metavar="KEY=NUMBER", help="Try other values")
    c.add_argument(
        "--limits", action="store_true", help="Also build the model at both ends of every parameter"
    )

    c = command("say", "Write one line to the person watching")
    c.add_argument("text")

    c = command("doing", "Name what you are doing now. The canvas shows it until the next step")
    c.add_argument("text")

    c = command("notes", "Read new notes from the canvas")
    c.add_argument("--wait", type=float, default=0, metavar="SECONDS", help="Wait for the next note")
    c.add_argument("--all", action="store_true", help="Include notes that were read before")

    c = command("reply", "Mark a note as done and answer it")
    c.add_argument("note", metavar="NOTE_ID")
    c.add_argument("text")

    c = command("look", "Save a picture of the canvas to check the shape")
    c.add_argument("--view", choices=VIEWS, default="iso")
    c.add_argument("--part", help="Show only this part")
    c.add_argument("--plates", action="store_true", help="Show the print plates")
    c.add_argument("--all", action="store_true", help="Get reference parts completely into the picture")

    command("status", "Canvas address, last run and unread notes")
    command("close", "Close the canvas. The project stays")
    c = command("replay", "Write the whole session as one HTML file that plays without a server")
    c.add_argument("-o", "--output", type=Path)
    c = command("init", "Start from an example, or from a STEP, STL, OBJ, 3MF, SVG or DXF file")
    c.add_argument("--example", choices=sorted(p.stem for p in EXAMPLES.glob("*.py")), default="starter")
    c.add_argument("--from-file", type=Path, metavar="FILE")
    for name in ("--width", "--thickness", "--scale"):
        c.add_argument(name, type=float, help="With --from-file: calibrate the size, in mm")
    c = commands.add_parser(
        "setup", help="Install the CAD engine now. Every other command does it if needed"
    )
    c.add_argument("project", type=Path, nargs="?", help="Show the progress on this canvas")
    c.add_argument("--studies", action="store_true", help="Include the packages for strength studies")
    c = commands.add_parser("serve")  # internal, started by open
    c.add_argument("project", type=Path)
    c.add_argument("--port", type=int, default=0)
    for name, text in (
        ("build", "Run every check and publish a version with STEP, STL, 3MF and drawings"),
        ("verify", "Reopen the published files and compare them with the design"),
        ("history", "List published versions"),
        ("restore", "Go back to a published version, or copy it to a new folder"),
        ("inspect", "Measure a STEP, STL, OBJ, 3MF, SVG or DXF file"),
        ("printers", "List printers and their usable volume"),
        ("check-printers", "Test whether the last version fits other printers"),
        ("import-printers", "Add the printers of a slicer on this computer"),
        ("slice-check", "Slice the plates with a slicer on this computer, on request only"),
        ("selftest", "Test the installation in a temporary folder"),
    ):
        commands.add_parser(name, help=text, add_help=False)
    if argv and argv[0] in DIRECT:
        return argparse.Namespace(command=argv[0], rest=argv[1:])
    return parser.parse_args(argv)


def direct(name, rest):
    """Engine commands take their own options. Those that publish a version show up on the canvas."""
    by = "agent"
    if "--by" in rest:
        at = rest.index("--by")
        by = rest[at + 1]
        rest = rest[:at] + rest[at + 2 :]
    body = sys.stdin.read() if "--from-stdin" in rest else None
    project = Path(rest[0]).resolve() if rest and not rest[0].startswith("-") else None
    live = Live(project) if project and project.is_dir() else None
    publishes = name == "build" or (name == "restore" and "--to" not in rest)
    if publishes and live and live.active and not {"-h", "--help"} & set(rest):
        result, problem = tracked(live, name, rest[1:], by, body)
        if problem:
            raise ValueError(problem["message"])
        respond(live, result, by)
        return 0
    with live.busy(name) if live else nullcontext():
        done = engine([name, *rest], project, body)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.returncode


def start(args, project):
    """A first design.py. The folder may exist already, because open creates it."""
    if (project / "design.py").exists():
        raise ValueError(f"{project} already has a design.py")
    if args.from_file:
        sizes = [(k, getattr(args, k)) for k in ("width", "thickness", "scale")]
        options = [f"--{k}={v!r}" for k, v in sizes if v is not None]
        done = engine(["init", str(project), "--from-file", str(args.from_file.resolve()), *options])
        sys.stdout.write(done.stdout)
        sys.stderr.write(done.stderr)
        return done.returncode
    (project / "inputs").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(str(EXAMPLES / f"{args.example}.py"), str(project / "design.py"))
    show({"design": str(project / "design.py"), "example": args.example})
    return 0


def main(argv):
    args = parse(argv)
    if args.command in DIRECT:
        return direct(args.command, args.rest)
    if args.command == "setup":
        show(environment.setup(args.project, args.studies))
        return 0
    live = Live(args.project)
    if args.command == "init":
        return start(args, live.project)
    if args.command == "open":
        live.project.mkdir(parents=True, exist_ok=True)
        result = open_canvas(args, live)
        if result:
            show(result)
        return 0
    if not live.project.is_dir():
        raise ValueError(f"No such project folder: {live.project}")
    if args.command == "try":
        live.let_through()
        options = [f"--set={pair}" for pair in args.set] + ["--limits"] * args.limits
        with live.busy("try"):
            result, problem = ask(live, "try", options)
        result = result if isinstance(result, dict) else {"ok": False, "error": problem}
        notes = live.collect()
        show({**result, **({"notes": notes} if notes else {})})
        return 0 if result.get("ok") else 1
    if args.command in ("plan", "step", "say", "doing") and not live.active:
        live.create()  # The canvas can be opened later and then shows everything so far.
    if not live.active:
        raise ValueError("This project has no canvas yet. Run open first")
    if args.command == "serve":
        from open3dbuilds.server import serve

        serve(live.project, args.port)
        return 0
    if args.command == "plan":
        parts = []
        for item in args.part:
            key, _, label = item.partition("=")
            if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,60}", key):
                raise ValueError(f"Use --part id=Label with a short ASCII id, not {item!r}")
            parts.append({"id": key, "label": label or key})
        lang = live.language() or guess_language(args.title, args.summary, *(p["label"] for p in parts))
        if not live.language():
            live.emit("session", id=live.session()["id"], lang=lang)
        data = {"title": args.title, "summary": args.summary, "size": args.size, "parts": parts or None}
        live.emit("plan", **{k: v for k, v in data.items() if v is not None})
        respond(live, {"planned": len(parts)})
        return 0
    if args.command in ("say", "doing"):
        live.emit(args.command, text=args.text[:2000])
        respond(live, {})
        return 0
    if args.command == "step":
        if args.say:
            live.emit("say", text=args.say[:2000])
        result, problem = tracked(live, "step", [f"--set={pair}" for pair in args.set], args.by)
        result = result if isinstance(result, dict) else {"ok": False, "error": problem}
        if args.next and result.get("ok"):
            live.emit("doing", text=args.next[:2000])
        respond(live, result, args.by)
        return 0 if result.get("ok") else 1
    if args.command == "notes":
        notes = live.wait(args.wait) if args.wait else live.collect()
        if args.all:
            from open3dbuilds.live import present

            notes = [present(n) for n in live.inbox(everything=True)]
        show({"notes": notes})
        return 0
    if args.command == "reply":
        known = {n["id"] for n in live.inbox(everything=True)}
        if args.note not in known:
            raise ValueError(f"No note {args.note}. Known notes: {', '.join(sorted(known)) or 'none'}")
        live.emit("note.done", ids=[args.note], text=args.text[:2000])
        show({"done": args.note})
        return 0
    if args.command == "look":
        show(look(live, args.view, args.part, args.plates, args.all))
        return 0
    if args.command == "close":
        show(close_canvas(live))
        return 0
    if args.command == "replay":
        show(replay(live, args.output or live.project / "replay.html"))
        return 0
    last = next(iter([*live.events("run.end")][-1:]), None)
    show(
        {
            "project": str(live.project),
            **canvas_state(live),
            "viewers": viewers(live),
            "engine": environment.describe(),
            "lastRun": {k: last[k] for k in ("ok", "seconds", "error") if k in last} if last else None,
            "unreadNotes": len(live.inbox()),
            "openNotes": len(
                [
                    n
                    for n in live.inbox(everything=True)
                    if n["status"] != "done" and n["kind"] != "param"
                ]
            ),
        }
    )
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError) as exc:
        sys.exit(f"open3dbuilds: {exc}")
    except KeyboardInterrupt:
        sys.exit(130)
