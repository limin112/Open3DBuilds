"""Watch a design run and tell the canvas what changed since the last one.

A part that is identical to the previous run costs nothing. New operations at the end of a part are
shown one by one. A change further back in its history is shown as one edit, because replaying ten
operations for a wider hole would hide the change instead of showing it.
"""

import hashlib
import itertools
import time

import cadquery as cq
import numpy as np

from . import mesher
from .geometry import as_manifold
from .live import dumps, read_json, write_private
from .trace import Stage, condense, history

STAGES = 24  # frames per part in one run
PATIENCE = 6.0  # seconds spent on in-between frames per run
TOUCH = 1e-4  # mm³ of overlap that still counts as contact, as in the final build


def signature(stage):
    """Identity of a solid without triangulating it."""
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    solid = stage.solid
    if not isinstance(solid, cq.Shape):
        return hashlib.sha256(solid.vertices.tobytes() + solid.faces.tobytes()).hexdigest()[:16]
    inside, outside = GProp_GProps(), GProp_GProps()
    BRepGProp.VolumeProperties_s(solid.wrapped, inside)
    BRepGProp.SurfaceProperties_s(solid.wrapped, outside)
    points = np.array([inside.CentreOfMass().Coord(), *(v.toTuple() for v in solid.Vertices())])
    if stage.matrix is not None:
        points = points @ stage.matrix[:3, :3].T + stage.matrix[:3, 3]
    # Round before sorting. The kernel's last digits differ between identical runs.
    points = np.round(points, 5) + 0.0
    points = np.concatenate((points[:1], points[1:][np.lexsort(points[1:].T)]))
    counts = f"{inside.Mass():.8g} {outside.Mass():.8g} {len(solid.Faces())} {len(solid.Edges())} "
    return hashlib.sha256(counts.encode() + points.tobytes()).hexdigest()[:16]


def body(display):
    """A solid for boolean work, or None when the surface is not closed."""
    try:
        return as_manifold(*display.shell())
    except ValueError:
        return None


def closed(part, shown):
    """The solid of a finished part. With gaps in its surface it could be neither checked nor printed."""
    solid = body(shown)
    if solid is None or (isinstance(part.shape, cq.Shape) and not part.shape.isValid()):
        raise ValueError(f"{part.id}: the surface of this part is not closed")
    return solid


def overlay(solid):
    """Flat mesh of a boolean result, without the slivers left by different triangulations."""
    pieces = [
        p for p in solid.decompose() if p.volume() > 1e-4 and p.volume() > 0.004 * p.surface_area()
    ]
    if not pieces:
        return None
    meshes = [p.to_mesh() for p in pieces]
    return mesher.flat(
        np.concatenate([np.asarray(m.vert_properties)[:, :3][np.asarray(m.tri_verts)] for m in meshes])
    )


def facts(part, shown):
    return {
        "bounds": [shown.points.min(axis=0).tolist(), shown.points.max(axis=0).tolist()],
        "volume": part.shape.Volume() if isinstance(part.shape, cq.Shape) else float(part.shape.volume),
    }


class Recorder:
    # One quality for every frame. Comparing two different tessellations would show false changes.
    quality = (0.055, 0.13)

    def __init__(self, live, color=None):
        self.live = live
        self.color = color or {}
        self.file = live.root / "state.json"
        state = read_json(self.file, {}) or {}
        self.before = state.get("parts", {})
        self.sent = state.get("sent", {})
        self.now = {}
        self.shapes = {}
        self.news = {"new": [], "changed": [], "same": [], "removed": []}
        self.late = None

    def store(self, display):
        return self.live.mesh(*display.pack())

    # Called by Design.part -------------------------------------------------------------------

    def part(self, part, source):
        if self.late is None:
            self.late = time.monotonic() + PATIENCE
        stages = history(source)
        keys = [signature(s) for s in stages]
        # The registered solid is the authority. Only the way there comes from the chain.
        last = Stage(
            "edit" if stages else "solid" if isinstance(part.shape, cq.Shape) else "import", part.shape
        )
        final = signature(last)
        if keys and keys[-1] == final:
            stages[-1] = Stage(stages[-1].op, part.shape, stages[-1].info)
        else:
            stages.append(last)
            keys.append(final)
        look = {
            "label": part.label,
            "color": self.color.get(part.id, part.color),
            "process": part.process,
            "material": part.material,
        }
        old = self.before.get(part.id)
        shared = 0
        if old:
            shared = sum(
                1 for _ in itertools.takewhile(lambda p: p[0] == p[1], zip(keys, old["stages"]))
            )
            if shared == len(keys) == len(old["stages"]):
                self.now[part.id] = {**old, "look": look}
                self.news["same" if old["look"] == look else "changed"].append(part.id)
                if old["look"] != look:
                    self.live.emit("part", id=part.id, status="done", **look)
                return
        if old and shared < len(old["stages"]):
            frames, last = [Stage("edit", part.shape)], self.load(old["mesh"])
        else:
            frames = condense(stages[shared:], STAGES)
            last = self.display(stages[shared - 1], part) if shared else None
        whole = self.display(frames[-1], part)
        end = closed(part, whole)
        self.live.emit("part", id=part.id, status="building", **look)
        solid = body(last) if last else None
        name = None
        for i, stage in enumerate(frames, 1):
            if i < len(frames) and time.monotonic() > self.late:
                continue
            shown = whole if stage is frames[-1] else self.display(stage, part)
            name = self.store(shown)
            fresh, extra = end if shown is whole else body(shown), {}
            if solid and fresh:
                for key, change in (("removed", solid - fresh), ("added", fresh - solid)):
                    ghost = overlay(change)
                    if ghost is not None:
                        extra[key] = self.store(ghost)
            self.live.emit(
                "op", part=part.id, op=stage.op, info=stage.info, i=i, of=len(frames), mesh=name, **extra
            )
            solid = fresh
        self.shapes[part.id] = solid
        self.now[part.id] = {"stages": keys, "mesh": name, "look": look, **facts(part, whole)}
        self.news["changed" if old else "new"].append(part.id)
        size = np.ptp(whole.points, axis=0)
        self.live.emit(
            "part",
            id=part.id,
            status="done",
            mesh=name,
            size=[round(float(x), 3) for x in size],
            volume=round(self.now[part.id]["volume"], 3),
            **look,
        )

    def display(self, stage, part):
        if not isinstance(stage.solid, cq.Shape):
            return mesher.from_mesh(stage.solid)
        return mesher.tessellate(stage.solid, *self.quality).moved(stage.matrix)

    def load(self, name):
        path = self.live.meshes / (name + ".bin")
        return mesher.unpack(path.read_bytes()) if path.is_file() else None

    # After the design ran --------------------------------------------------------------------

    def finish(self, complete=True):
        """Remember this run. After an error, parts that were never reached stay as they were."""
        if complete:
            gone = [key for key in self.before if key not in self.now]
            for key in gone:
                self.live.emit("part.gone", id=key)
            self.news["removed"] = gone
        else:
            self.now = {**self.before, **self.now}
        self.save()

    def save(self):
        if self.live.active:
            write_private(self.file, {"parts": self.now, "sent": self.sent})

    def tell(self, kind, /, **data):
        """Emit a summary event only when its content changed."""
        key = hashlib.sha256(dumps(data).encode()).hexdigest()[:16]
        if self.sent.get(kind) != key:
            self.sent[kind] = key
            self.live.emit(kind, **data)

    def heading(self, d):
        """Name a new design as soon as its title is known, not after its last part."""
        if "design" not in self.sent and d.title and d.title != "Untitled":
            self.tell("design", title=d.title, summary=d.summary, lang=d.language)

    def announce(self, d):
        """Everything besides the parts themselves. Returns the overlaps between parts at rest."""
        self.tell("design", title=d.title, summary=d.summary, lang=d.language)
        self.tell("params", items=d.params)
        overlaps, pairs = self.clashes()
        self.tell("checks", items=d.checks, overlaps=overlaps, pairs=pairs)
        paths = [(d.driver, {k: p.motion for k, p in d.parts.items() if p.motion})] if d.driver else []
        paths += [(s.driver, s.motions) for s in d.scenes]
        self.tell("motion", paths=[{"driver": a, "motions": b} for a, b in paths])
        self.save()
        return overlaps

    def collision(self, d, hit, path):
        """The build found an overlap somewhere along a motion."""
        self.tell(
            "checks",
            items=d.checks,
            pairs=len(self.now),
            overlaps=[{**self.locate(hit.a, hit.b, hit.volume, hit.common), "at": hit.t, "path": path}],
        )
        self.save()

    def plates(self, d, count):
        origin = np.eye(4)
        origin[:2, 3] = np.negative(d.machine["origin"])
        # Always, because the canvas forgets the plates as soon as a part changes.
        self.live.emit(
            "plates",
            count=count,
            machine={k: d.machine[k] for k in ("id", "name", "bed", "exclude", "margin")},
            parts={
                p.id: {
                    "plate": p.info["bed"],
                    "color": p.info["plateColor"],
                    "matrix": np.round(origin @ np.array(p.info["placement"]), 6).tolist(),
                }
                for p in d.parts.values()
                if p.info.get("bed")
            },
        )
        self.save()

    def solid(self, key):
        if key not in self.shapes:
            shown = self.load(self.now[key]["mesh"])
            self.shapes[key] = body(shown) if shown else None
        return self.shapes[key]

    def clashes(self):
        """Overlapping volume between parts at rest, with a mesh to point at it."""
        found = []
        keys = [k for k, p in self.now.items() if p["look"]["process"] != "reference"]
        for a, b in itertools.combinations(keys, 2):
            low = np.maximum(self.now[a]["bounds"][0], self.now[b]["bounds"][0])
            high = np.minimum(self.now[a]["bounds"][1], self.now[b]["bounds"][1])
            if (high - low < 1e-6).any() or not self.solid(a) or not self.solid(b):
                continue
            common = self.solid(a) ^ self.solid(b)
            if common.volume() > TOUCH:
                found.append(self.locate(a, b, common.volume(), common))
        return sorted(found, key=lambda c: -c["mm3"]), len(keys) * (len(keys) - 1) // 2

    def locate(self, a, b, volume, common):
        box = np.reshape(common.bounding_box(), (2, 3))
        ghost = overlay(common)
        return {
            "a": a,
            "b": b,
            "mm3": float(f"{volume:.4g}"),
            "center": [round(float(x), 2) for x in box.mean(axis=0)],
            "size": [round(float(x), 2) for x in np.ptp(box, axis=0)],
            **({"mesh": self.store(ghost)} if ghost is not None else {}),
        }


class Trial(Recorder):
    """Compares and measures a design like a step, but shows and stores nothing.

    Several runs share one cache, so parts that stay the same are tessellated only once.
    """

    def __init__(self, live, cache):
        super().__init__(live)
        self.cache = cache

    def part(self, part, source):
        last = Stage("trial", part.shape)
        key = signature(last)
        if key not in self.cache:
            shown = self.display(last, part)
            self.cache[key] = shown, closed(part, shown)
        shown, self.shapes[part.id] = self.cache[key]
        self.now[part.id] = {
            "stages": [key],
            "mesh": key,
            "look": {"process": part.process},
            **facts(part, shown),
        }
        old = self.before.get(part.id)
        change = "new" if not old else "same" if old["stages"][-1] == key else "changed"
        self.news[change].append(part.id)

    def load(self, name):
        return self.cache[name][0]

    def finish(self, complete=True):
        if complete:
            self.news["removed"] = [key for key in self.before if key not in self.now]

    def store(self, display):
        return ""

    def save(self):
        pass

    def tell(self, kind, /, **data):
        pass
