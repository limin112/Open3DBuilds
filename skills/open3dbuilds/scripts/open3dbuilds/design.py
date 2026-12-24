"""Project API. Geometry and linear distances are in mm. Z is up."""

import itertools
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import cadquery as cq
import numpy as np
import trimesh

from .live import guess_language


def scalar(x, key="number"):
    if isinstance(x, bool) or not isinstance(x, (float, int, np.number)) or not math.isfinite(x):
        raise ValueError(f"{key} must be a finite number")
    return float(x)


def vec(x, n=3):
    if len(x) != n:
        raise ValueError(f"Expected {n} coordinates")
    return [scalar(v) for v in x]


def uid(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,60}", name):
        raise ValueError(f"Use a short ASCII identifier, starting with a letter: {name!r}")
    return name


def normal(x):
    x = np.array(vec(x))
    if np.linalg.norm(x) < 1e-9:
        raise ValueError("Axis cannot be zero")
    return (x / np.linalg.norm(x)).tolist()


def solid(shape):
    if isinstance(shape, cq.Workplane):
        values = shape.vals()
        if len(values) != 1:
            raise ValueError(f"Expected one shape per instance, found {len(values)}")
        shape = values[0]
    if isinstance(shape, trimesh.Trimesh):
        return shape.copy()
    count = len(shape.Solids()) if isinstance(shape, cq.Shape) and not shape.isNull() else 0
    if count != 1:
        raise ValueError(
            f"Each part must be exactly one solid or one mesh, found {count}"
            + (
                ". A union that does not touch or a cut through the body leaves loose pieces"
                * (count > 1)
            )
        )
    return shape.Solids()[0]


@dataclass
class Part:
    id: str
    shape: object
    label: str
    color: str
    material: str
    process: str
    density: float
    explode: list
    print_rot: list
    note: str
    metallic: float
    roughness: float
    weighed: bool = True  # nobody named the density of a bought part
    motion: dict = field(default_factory=dict)
    mesh: object = None
    info: dict = field(default_factory=dict)


def driver_spec(label, span, unit, seconds, loop, samples, description):
    if (
        scalar(span) <= 0
        or scalar(seconds) <= 0
        or not isinstance(samples, int)
        or not 2 <= samples <= 181
    ):
        raise ValueError("Use a positive stroke, time and 2–181 integer samples")
    return {
        "label": label,
        "span": span,
        "unit": unit,
        "seconds": seconds,
        "loop": bool(loop),
        "description": description,
    }


def movement(slide=(0, 0, 0), axis=(0, 0, 1), pivot=(0, 0, 0), degrees=0):
    return {"slide": vec(slide), "axis": normal(axis), "pivot": vec(pivot), "degrees": scalar(degrees)}


def path_motion(poses, axis=(0, 0, 1), pivot=(0, 0, 0)):
    """Piecewise linear angles and offsets in world space. Cases begin assembled."""
    frames = [vec(p, 5) for p in poses]
    if (
        not 2 <= len(frames) <= 181
        or frames[0] != [0.0] * 5
        or frames[-1][0] != 1
        or any(a[0] >= b[0] for a, b in itertools.pairwise(frames))
    ):
        raise ValueError("Supply 2–181 increasing [t,deg,dx,dy,dz] frames, from all zeros to t=1")
    return {"axis": normal(axis), "pivot": vec(pivot), "frames": frames}


class Scenario:
    """Independent test of the same assembled geometry."""

    def __init__(self, label, span=100, *, unit="%", seconds=6, loop=False, samples=17, description=""):
        self.driver = driver_spec(label, span, unit, seconds, loop, samples, description)
        self.motions = {}
        self.samples = samples

    def move(self, key, **kwargs):
        self.motions[key] = movement(**kwargs)

    def track(self, key, poses, **kwargs):
        self.motions[key] = path_motion(poses, **kwargs)


def validate_motion(driver, motions, parts):
    if not motions or not driver or not any(parts[k].process != "reference" for k in motions):
        raise ValueError("A drive or scenario requires motion for at least one physical part")
    for k, m in motions.items():
        if k not in parts:
            raise ValueError(f"Unknown moving part {k}")
        deg, *end = m["frames"][-1][1:] if "frames" in m else [m["degrees"], *m["slide"]]
        if driver["loop"] and (abs(math.remainder(deg, 360)) > 1e-8 or any(abs(v) > 1e-8 for v in end)):
            raise ValueError(
                f"{k}: a loop has to end where it began, but this part ends at {deg:g}°"
                + (f", shifted by {end}" if any(end) else "")
                + ". Let the drive run until every part has made whole turns, or leave out loop=True"
            )


class Design:
    def __init__(self, root: Path, settings: dict, recorder=None, preview=False):
        self.root = root
        self.settings = settings
        self.recorder = recorder
        self.preview = preview
        self.sketched = {e.get("part"): None for e in settings.get("sketches", [])}
        self.lang = None
        self.title, self.summary = "Untitled", ""
        self.bed = None
        self.gap = 5.0
        self.params, self.parts = {}, {}
        self.steps, self.checks, self.notes, self.supplies = [], [], [], []
        self.studies = []
        self.clearances = []
        self.printing = {}
        self.driver = {}
        self.scenes = []
        self.spin_settings = None
        self.obstacle = None  # why this could not be published yet
        self.samples = 9
        self.view = [0.86, -1.35, 1.05]
        self.tolerance = 0.055
        self.angle = 0.13

    @property
    def language(self):
        """The language the design is written in, unless d.lang says otherwise."""
        return self.lang or guess_language(self.title, *(p.label for p in self.parts.values()))

    def t(self, zh, en):
        return zh if self.language == "zh" else en

    def param(self, key, default, low, high, *, label=None, unit="mm", step=0.1, integer=False):
        uid(key)
        if key in self.params:
            raise ValueError(f"Duplicate parameter {key}")
        # A value set by hand wins. Otherwise a new default in the code takes effect right away.
        pinned = self.settings.get("pinned")
        saved = self.settings.get("params", {})
        v = scalar(saved.get(key, default) if pinned is None or key in pinned else default, key)
        if not scalar(low) <= v <= scalar(high) or (integer and v != int(v)) or scalar(step) <= 0:
            raise ValueError(
                f"{label or key} = {v:g} outside {low} – {high} {unit}"
                + (" (integer required)" if integer else "")
            )
        v = int(v) if integer else v
        self.params[key] = {
            "value": v,
            "default": default,
            "min": low,
            "max": high,
            "step": 1 if integer else step,
            "label": label or key,
            "unit": unit,
            "integer": integer,
        }
        return v

    def part(
        self,
        key,
        shape,
        *,
        label=None,
        color="#4e8c89",
        material=None,
        process="print",
        density=None,
        explode=(0, 0, 0),
        print_rot=(0, 0, 0),
        note="",
        metallic=0.06,
        roughness=0.44,
    ):
        uid(key)
        if key.lower() in (s.lower() for s in self.parts):
            raise ValueError(f"Duplicate part {key}")
        if not re.fullmatch(r"#[\da-fA-F]{6}", color) or process not in (
            "print",
            "cut",
            "buy",
            "reference",
        ):
            raise ValueError(f"{key}: invalid color or fabrication process")
        if material is None:
            material = "PLA" if process == "print" else ""
        if (
            (density is not None and scalar(density) <= 0)
            or not 0 <= scalar(metallic) <= 1
            or not 0 <= scalar(roughness) <= 1
        ):
            raise ValueError(f"{key}: check density, metalness and roughness")
        try:
            body = solid(shape)
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from exc
        self.parts[key] = Part(
            key,
            body,
            label or key,
            color,
            material,
            process,
            1.24 if density is None else density,
            vec(explode),
            vec(print_rot),
            note,
            metallic,
            roughness,
            weighed=density is not None or process == "print",
        )
        if key in self.sketched:
            self.sketched[key] = shape
        elif self.recorder:
            self.recorder.heading(self)
            self.recorder.part(self.parts[key], shape)
        return self.parts[key]

    def check(self, label, value, *, minimum=None, maximum=None, unit="mm", note=""):
        value = scalar(value)
        if minimum is None and maximum is None:
            raise ValueError("A design check needs a bound")
        ok = (minimum is None or value >= scalar(minimum) - 1e-8) and (
            maximum is None or value <= scalar(maximum) + 1e-8
        )
        self.checks.append(
            {
                "label": label,
                "value": value,
                "min": minimum,
                "max": maximum,
                "unit": unit,
                "ok": ok,
                "note": note,
            }
        )
        if not ok and not self.preview:
            bounds = [
                f"≥ {minimum:g}" if minimum is not None else "",
                f"≤ {maximum:g}" if maximum is not None else "",
            ]
            wanted = " and ".join(filter(None, bounds))
            raise ValueError(f"{label} = {value:g} {unit}, expected {wanted}. {note}".strip())

    def clearance(self, first, second, minimum, *, label=None, maximum=None):
        """Minimum distance in the assembled position, evaluated AFTER all sketch edits."""
        self.clearances.append((first, second, minimum, maximum, label))

    def print_setup(self, key, *, walls=3, infill=20, layer=0.2):
        if (
            self.parts[key].process != "print"
            or type(walls) is not int
            or not 1 <= walls <= 100
            or not 0 <= scalar(infill) <= 100
            or not 0.01 <= scalar(layer) <= 2
        ):
            raise ValueError("Check wall count, infill percent, layer height and print process")
        self.printing[key] = {"walls": walls, "infill": infill, "layer": layer}

    def step(self, text, *part_ids):
        self.steps.append({"text": text, "parts": list(part_ids)})

    def drive(self, label, span, *, unit="°", seconds=6, loop=False, samples=9, description=""):
        self.driver = driver_spec(label, span, unit, seconds, loop, samples, description)
        self.samples = samples

    def move(self, key, **kwargs):
        self.parts[key].motion = movement(**kwargs)

    def track(self, key, poses, **kwargs):
        self.parts[key].motion = path_motion(poses, **kwargs)

    def scenario(self, *args, **kwargs):
        scene = Scenario(*args, **kwargs)
        self.scenes.append(scene)
        return scene

    def spin(self, *, impulse, damping):
        """Single generalized coordinate. Angular impulse N m s, viscous drag N m s/rad."""
        if scalar(impulse) <= 0 or scalar(damping) <= 0:
            raise ValueError("Use positive angular impulse and damping")
        self.spin_settings = {"impulse": impulse, "damping": damping}

    def stress(self, key, *, fixed, loaded, force, young, poisson=0.33, size=3, label=None):
        """Extremal planar patches like '-x' or ['+z', [xmin,ymin,zmin],[xmax,ymax,zmax]]."""
        self.studies.append(
            {
                "id": key,
                "fixed": fixed,
                "loaded": loaded,
                "force": vec(force),
                "young": scalar(young),
                "poisson": scalar(poisson),
                "size": scalar(size),
                "label": label or self.parts[key].label,
            }
        )

    def input(self, name):
        base = (self.root / "inputs").resolve()
        p = (base / name).resolve()
        if not p.is_relative_to(base) or not p.is_file():
            raise ValueError(f"Input missing or outside inputs/: {name}")
        return p

    def consistent(self):
        """Do the steps and motions fit the parts? Raises what is wrong."""
        if not self.parts:
            raise ValueError("No parts defined in design.py")
        for step in self.steps:
            for key in step["parts"]:
                if key not in self.parts:
                    raise ValueError(f"Unknown part in step: {key}")
        if any(bool(p.motion) for p in self.parts.values()) != bool(self.driver):
            raise ValueError("Use drive() and move() together")
        if self.driver:
            validate_motion(
                self.driver, {k: p.motion for k, p in self.parts.items() if p.motion}, self.parts
            )
        elif self.scenes or self.spin_settings:
            raise ValueError("Define a primary drive before using scenario() or spin()")
        for scene in self.scenes:
            validate_motion(scene.driver, scene.motions, self.parts)

    def finish(self):
        self.consistent()
        self.settings["pinned"] = self.pinned()
        from .printers import configure

        self.machine = configure(self.settings, self.bed)
        self.bed = vec(self.machine["bed"])
        self.view = normal(self.view)
        if min(self.bed) <= 0 or scalar(self.gap) < 0 or min(self.tolerance, self.angle) <= 0:
            raise ValueError("Invalid bed, gap or mesh tolerance")
        self.settings.update(params={k: v["value"] for k, v in self.params.items()}, bed=self.bed)
        colors = self.settings.get("colors", {})
        for key, col in colors.items():
            if not isinstance(col, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", col):
                raise ValueError(f"Invalid color for {key}")
            self.parts[key].color = col
        limit = self.settings.get("colorLimit", 0)
        if not isinstance(limit, int) or not 0 <= limit <= 64:
            raise ValueError("Use colorLimit = 0 (unlimited) or 1 to 64")
        allowed = self.settings.get("printIds")
        if allowed is not None and (
            not isinstance(allowed, list)
            or not allowed
            or any(k not in self.parts or self.parts[k].process != "print" for k in allowed)
        ):
            raise ValueError("Choose one or more printable parts or null for all")
        self.apply_sketches()
        self.check_clearances()

    def finish_preview(self):
        """The useful half of finish() for a design that is still being written."""
        from .printers import configure

        try:
            self.consistent()
        except ValueError as exc:
            self.obstacle = str(exc)
        self.apply_sketches()
        self.clearances = [c for c in self.clearances if c[0] in self.parts and c[1] in self.parts]
        self.check_clearances()
        self.machine = configure(dict(self.settings), self.bed)

    def pinned(self):
        """Parameters set by hand to something other than the default in the code."""
        return sorted(k for k, v in self.params.items() if v["value"] != v["default"])

    def apply_sketches(self):
        for edit in self.settings.get("sketches", []):
            if edit["part"] in self.parts or not self.preview:
                self.apply_sketch(edit)
        for key, source in self.sketched.items():
            if self.recorder and key in self.parts:
                self.recorder.part(self.parts[key], source)

    def check_clearances(self):
        for a, b, lo, hi, label in self.clearances:
            sa, sb = self.parts[a].shape, self.parts[b].shape
            if not isinstance(sa, cq.Shape) or not isinstance(sb, cq.Shape):
                raise TypeError("clearance() requires CAD solids")
            self.check(
                label or f"{a} ↔ {b}",
                sa.distance(sb),
                minimum=lo,
                maximum=hi,
                note=self.t(
                    "装配状态下两个零件之间的最短距离。",
                    "Shortest distance between the two parts as assembled.",
                ),
            )

    def apply_sketch(self, e):
        """Editable closed polyline, circle or rectangle in a principal projection."""
        p = self.parts[e["part"]]
        if isinstance(p.shape, trimesh.Trimesh):
            raise TypeError("Sketches require a CAD solid")
        plane = e["plane"]
        if plane not in ("XY", "XZ", "YZ") or e["op"] not in ("cut", "add"):
            raise ValueError("Choose XY, XZ or YZ and add or cut")
        depth = scalar(e["depth"])
        if abs(depth) < 0.01:
            raise ValueError("Extrusion must have nonzero depth")
        wp = cq.Workplane(plane).workplane(offset=scalar(e["offset"]))
        pts = [tuple(vec(q, 2)) for q in e["points"]]
        if e["kind"] == "circle" and len(pts) == 2:
            wp = wp.center(*pts[0]).circle(math.dist(*pts))
        elif e["kind"] == "rect" and len(pts) == 2:
            (x, y), (a, b) = pts
            wp = wp.center((x + a) / 2, (y + b) / 2).rect(abs(x - a), abs(y - b))
        elif e["kind"] == "polygon" and 3 <= len(pts) <= 128:
            from shapely.geometry import Polygon

            poly = Polygon(pts)
            if not poly.is_valid or poly.area < 1e-6:
                raise ValueError("Invalid sketch polygon")
            wp = wp.polyline(pts).close()
        else:
            raise ValueError("Invalid sketch")
        tool = wp.extrude(depth).val()
        old = p.shape.Volume()
        p.shape = solid((p.shape.cut(tool) if e["op"] == "cut" else p.shape.fuse(tool)).clean())
        if abs(old - p.shape.Volume()) < 1e-6:
            raise ValueError(f"{p.label}: sketch has no effect, check its plane, offset and depth")
