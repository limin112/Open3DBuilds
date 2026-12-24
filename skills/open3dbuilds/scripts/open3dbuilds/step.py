"""Run design.py without publishing a version: quick, forgiving, on the canvas or just as a trial."""

import runpy
import time
import traceback

import numpy as np

from . import trace
from .design import Design
from .geometry import matrix, underside
from .live import Live, write_private
from .pipeline import fingerprint, known, merge, saved_settings
from .printers import hanging
from .recorder import Recorder, Trial

PATIENCE = 90  # seconds for trying the limits, less than most tools allow for one command

HINTS = (
    (
        "radius",
        ("fillet", "chamfer"),
        ("StdFail_NotDone", "Standard_Failure", "command not done", "BRep_API"),
        "The radius is too large for one of the selected edges, or the selection includes edges that "
        "cannot be rounded together. Use a smaller radius or fewer edges.",
    ),
    (
        "shell",
        ("shell",),
        ("StdFail_NotDone", "Standard_Failure", "command not done", "BRep_API"),
        "The wall does not fit the rounded edges. Keep it thinner than the smallest inner radius, or "
        "hollow the body before rounding it.",
    ),
    (
        "profile",
        ("",),
        ("no pending wires",),
        "Draw a closed profile before extruding or cutting.",
    ),
    (
        "empty",
        ("",),
        ("cannot find a solid on the stack", "at least one solid on the stack"),
        "This chain has no solid yet. Start it with box(), extrude() or another operation that makes one.",
    ),
    (
        "open",
        ("",),
        ("is not closed",),
        "Usually an outline crosses itself, or two bodies meet only along an edge. Look at the outlines of "
        "this part, and let bodies overlap by a small amount.",
    ),
    (
        "option",
        ("workplane",),
        ("undefined centeroption",),
        'Use centerOption="CenterOfBoundBox", "CenterOfMass" or "ProjectedOrigin".',
    ),
)


SLIVER = (
    "One selected edge is only {length:g} mm long, see edges. Such slivers appear where faces almost meet, "
    "and a smaller radius does not help. Change the shape there, or leave this edge out."
)


def shortest(exc):
    """The shortest edges that a failed fillet or chamfer had to work on, and where they are."""
    for frame, _ in traceback.walk_tb(exc.__traceback__):
        edges = frame.f_locals.get("edgeList")
        if frame.f_code.co_name in ("fillet", "chamfer") and edges:
            return [
                {
                    "length": float(f"{edge.Length():.3g}"),
                    "center": [round(x, 2) for x in edge.Center().toTuple()],
                }
                for edge in sorted(edges, key=lambda edge: edge.Length())[:3]
            ]
    return []


def explain(exc, path):
    """What went wrong and where in design.py, short enough to act on."""
    line, source = None, ""
    if isinstance(exc, SyntaxError) and exc.filename == str(path):
        line, source, message = exc.lineno, (exc.text or "").strip(), exc.msg
    else:
        hits = [f for f in traceback.extract_tb(exc.__traceback__) if f.filename == str(path)]
        if hits:
            line, source = hits[-1].lineno, (hits[-1].line or "").strip()
        message = str(exc).strip() or type(exc).__name__
    result = {"type": type(exc).__name__, "message": message[:600]}
    if line:
        result.update(line=line, source=source[:200])
    clue = f"{type(exc).__name__} {message}".lower()
    for code, calls, signs, hint in HINTS:
        if any(c in source for c in calls) and any(s.lower() in clue for s in signs):
            result.update(code=code, hint=hint)
            edges = shortest(exc) if code == "radius" else []
            if edges:
                result["edges"] = edges
                if edges[0]["length"] < 1:
                    result["hint"] = SLIVER.format(**edges[0])
            break
    return result


def printability(d, recorder):
    """Cheap warnings for printed parts. The build checks the exact layout."""
    found = []
    edge = 2 * d.machine["margin"]
    width, depth, height = d.machine["bed"]
    printer = "every listed printer" if d.machine["id"] == "common" else d.machine["name"]
    for p in d.parts.values():
        shown = recorder.load(recorder.now[p.id]["mesh"]) if p.process == "print" else None
        if shown is None:
            continue
        points = shown.points @ matrix(p.print_rot)[:3, :3].T
        w, h, z = np.ptp(points, axis=0)
        if z > height or min(w, h) > min(width, depth) - edge or max(w, h) > max(width, depth) - edge:
            found.append(
                f"{p.id}: {w:.0f} × {h:.0f} × {z:.0f} mm does not fit {printer} "
                f"({width:.0f} × {depth:.0f} × {height:.0f} mm, {edge / 2:.0f} mm margin)"
            )
        base, area, start = underside(points[shown.faces])
        if base < 1:
            found.append(f"{p.id}: no flat side on the plate in its print orientation, see print_rot")
        elif hint := hanging(area, start):
            found.append(f"{p.id}: {hint}")
    return found


def examine(project, settings, recorder, asked=()):
    """Run the design once and collect everything there is to say about it."""
    d = Design(project, settings, recorder, preview=True)
    path = project / "design.py"
    if not path.is_file():
        raise ValueError(f"Expected design.py in {project}. Create a project with init first")
    trace.install()
    code = fingerprint(project)
    edited, recorder.sent["code"] = recorder.sent.get("code") != code, code
    error, warnings = None, []
    try:
        module = runpy.run_path(str(path))
        if "build" not in module:
            raise ValueError("design.py needs a function build(d)")
        module["build"](d)
        known(d, asked)
        d.finish_preview()
        warnings = printability(d, recorder)
        if d.obstacle:
            warnings.append(f"build would stop here: {d.obstacle}")
    except (Exception, SystemExit) as exc:
        error = explain(exc, path)
    recorder.finish(complete=error is None)
    overlaps = recorder.announce(d)
    news = recorder.news
    if (
        not error
        and not asked
        and edited
        and news["same"]
        and not (news["new"] or news["changed"] or news["removed"])
    ):
        warnings.append("No part changed its shape. If you meant to change one, check the code")
    result = {
        "ok": error is None,
        **({"error": error} if error else {}),
        "parts": {k: v if k != "same" else len(v) for k, v in news.items() if v},
        "sizes": {
            k: "{} × {} × {} mm, {} cm³".format(
                *(f"{x:.4g}" for x in np.ptp(recorder.now[k]["bounds"], axis=0)),
                f"{recorder.now[k]['volume'] / 1000:.3g}",
            )
            for k in (*news["new"], *news["changed"])
        },
        "checks": {
            "passed": sum(c["ok"] for c in d.checks),
            "failed": [
                {k: c[k] for k in ("label", "value", "min", "max", "unit") if c[k] is not None}
                | {"value": float(f"{c['value']:.6g}")}
                for c in d.checks
                if not c["ok"]
            ],
        },
        "overlaps": [{k: v for k, v in o.items() if k != "mesh"} for o in overlaps],
        "warnings": warnings,
        "pinned": {k: d.params[k]["value"] for k in d.pinned()},
    }
    return d, result


def answer(result, started):
    result["seconds"] = round(time.monotonic() - started, 2)
    return {k: v for k, v in result.items() if v not in ({}, [])}


def step(project, patch=None):
    """Run the design and show on the canvas what changed."""
    started = time.monotonic()
    settings = merge(saved_settings(project), patch or {})
    recorder = Recorder(Live(project), settings.get("colors"))
    d, result = examine(project, settings, recorder, (patch or {}).get("params", ()))
    if patch and result["ok"]:
        write_private(
            project / "settings.json",
            {**settings, "params": {k: v["value"] for k, v in d.params.items()}, "pinned": d.pinned()},
        )
    return answer(result, started)


def attempt(project, patch=None, limits=False):
    """The same answer as step, but nothing appears on the canvas and nothing is stored."""
    started = time.monotonic()
    settings, cache = merge(saved_settings(project), patch or {}), {}

    def run(values, asked=()):
        return examine(project, merge(settings, {"params": values}), Trial(Live(project), cache), asked)

    asked = (patch or {}).get("params", ())
    d, result = run({}, asked)
    # What is only tried was not set by anybody.
    result["pinned"] = {k: v for k, v in result["pinned"].items() if k not in asked}
    if limits and result["ok"]:
        tried, failed, warned, left = 0, [], [], []
        for key, spec in d.params.items():
            for value in (spec["min"], spec["max"]):
                if value == spec["value"]:
                    continue
                name = f"{key}={value:g}"
                if time.monotonic() - started > PATIENCE:
                    left.append(name)
                    continue
                tried += 1
                _, found = run({key: value}, (key,))
                trouble = {
                    "error": found.get("error"),
                    "checks": found["checks"]["failed"],
                    "overlaps": found["overlaps"],
                    "warnings": [w for w in found["warnings"] if w not in result["warnings"]],
                }
                trouble = {k: v for k, v in trouble.items() if v}
                if trouble:
                    (warned if set(trouble) == {"warnings"} else failed).append({"set": name, **trouble})
        more = {"warned": warned, "untested": left}
        result["limits"] = {"tried": tried, "failed": failed, **{k: v for k, v in more.items() if v}}
    return answer(result, started)
