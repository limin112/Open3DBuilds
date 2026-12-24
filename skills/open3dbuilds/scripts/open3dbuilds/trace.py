"""Recover the build history of a part from ordinary CadQuery code.

A fluent chain already remembers its parents. Each solid operation only needs a label, which a thin
wrapper adds. Designs need no extra calls, and a design runs the same with or without tracing.
"""

import functools
import inspect
import math
from dataclasses import dataclass, field

import cadquery as cq
import numpy as np

# Operations worth a frame, with the arguments a reader would want to see.
SHOWN = {
    "box": {"length": "x", "width": "y", "height": "z"},
    "cylinder": {"radius": "r", "height": "h"},
    "sphere": {"radius": "r"},
    "wedge": {},
    "extrude": {"until": "h"},
    "twistExtrude": {"distance": "h", "angleDegrees": "deg"},
    "revolve": {"angleDegrees": "deg"},
    "loft": {},
    "sweep": {},
    "text": {"txt": "text", "distance": "h"},
    "union": {},
    "cut": {},
    "intersect": {},
    "cutBlind": {"until": "h"},
    "cutThruAll": {},
    "hole": {"diameter": "d", "depth": "h"},
    "cboreHole": {"diameter": "d", "cboreDiameter": "head", "cboreDepth": "h"},
    "cskHole": {"diameter": "d", "cskDiameter": "head"},
    "fillet": {"radius": "r"},
    "chamfer": {"length": "r"},
    "shell": {"thickness": "t"},
    "split": {},
    "mirror": {},
}
MOVES = ("translate", "rotate", "rotateAboutCenter")
# These act once per selected edge or point.
COUNTED = ("fillet", "chamfer", "hole", "cboreHole", "cskHole")
_depth = 0


@dataclass
class Stage:
    """A solid after one operation, and the later moves that bring it to its final place."""

    op: str
    solid: object
    info: dict = field(default_factory=dict)
    matrix: object = None


def _number(value):
    return round(float(value), 4) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _describe(name, signature, workplane, args, kwargs):
    try:
        given = signature.bind(workplane, *args, **kwargs).arguments
    except TypeError:
        return {}
    info = {}
    for argument, short in SHOWN[name].items():
        value = given.get(argument)
        value = value[:40] if isinstance(value, str) and short == "text" else _number(value)
        if value is not None:
            info[short] = value
    if name in COUNTED and len(workplane.objects) > 1:
        info["n"] = len(workplane.objects)
    return info


def _move(name, signature, workplane, args, kwargs):
    _, *values = signature.bind(workplane, *args, **kwargs).arguments.values()
    if name == "translate":
        matrix = np.eye(4)
        matrix[:3, 3] = cq.Vector(*values).toTuple()
        return matrix
    if name == "rotate":
        start, end, degrees = values
    else:
        axis_end, degrees = values
        start = workplane.findSolid().Center()
        end = start.add(cq.Vector(axis_end))
    start, end = cq.Vector(start), cq.Vector(end)
    axis = np.array((end - start).toTuple())
    axis = axis / np.linalg.norm(axis)
    pivot, angle = np.array(start.toTuple()), math.radians(degrees)
    x, y, z = axis
    skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    turn = np.eye(3) + math.sin(angle) * skew + (1 - math.cos(angle)) * skew @ skew
    matrix = np.eye(4)
    matrix[:3, :3], matrix[:3, 3] = turn, pivot - turn @ pivot
    return matrix


def _wrap(name):
    original = getattr(cq.Workplane, name)
    signature = inspect.signature(original)

    @functools.wraps(original)
    def traced(self, *args, **kwargs):
        global _depth
        _depth += 1
        try:
            result = original(self, *args, **kwargs)
        finally:
            _depth -= 1
        # box() calls union() internally. Only the call written in the design counts.
        if _depth == 0 and isinstance(result, cq.Workplane) and result is not self:
            try:
                if name in MOVES:
                    result._open3dbuilds = (name, None, _move(name, signature, self, args, kwargs))
                else:
                    result._open3dbuilds = (name, _describe(name, signature, self, args, kwargs), None)
            except Exception:  # A label must never break a design.
                result._open3dbuilds = (name, {}, None)
        return result

    traced._open3dbuilds = original
    return traced


def install():
    for name in (*SHOWN, *MOVES):
        method = getattr(cq.Workplane, name, None)
        if method is not None and not hasattr(method, "_open3dbuilds"):
            setattr(cq.Workplane, name, _wrap(name))


def _solid(workplane):
    solids = [s for v in workplane.vals() if isinstance(v, cq.Shape) for s in v.Solids()]
    return solids[0] if len(solids) == 1 else cq.Compound.makeCompound(solids) if solids else None


def history(shape):
    """Stages from first to last. Anything without a readable chain becomes a single stage."""
    if not isinstance(shape, cq.Workplane):
        return []
    stages, matrix, node = [], None, shape
    while node is not None:
        label = getattr(node, "_open3dbuilds", None)
        if label:
            name, info, move = label
            if move is not None:
                matrix = move if matrix is None else matrix @ move
            else:
                solid = _solid(node)
                if solid is not None:
                    stages.append(Stage(name, solid, dict(info or {}), matrix))
        node = node.parent
    return stages[::-1]


def condense(stages, limit):
    """Merge runs of the same operation when a part has more stages than anyone would watch."""
    if len(stages) <= limit:
        return stages
    runs = []
    for stage in stages:
        if runs and runs[-1][-1].op == stage.op:
            runs[-1].append(stage)
        else:
            runs.append([stage])
    # Give long runs several frames, short ones exactly one.
    spare = max(0, limit - len(runs))
    longest = sum(len(run) - 1 for run in runs) or 1
    result = []
    for run in runs:
        frames = min(len(run), 1 + spare * (len(run) - 1) // longest)
        for part in np.array_split(np.arange(len(run)), frames):
            last = run[part[-1]]
            count = sum(run[i].info.get("n", 1) for i in part)
            info = last.info if len(part) == 1 else {k: v for k, v in last.info.items() if k == "r"}
            result.append(
                Stage(last.op, last.solid, {**info, **({"n": count} if count > 1 else {})}, last.matrix)
            )
    while len(result) > limit:
        # Alternating operations never form runs. Keep the first, the last and an even spread.
        keep = np.unique(np.linspace(0, len(result) - 1, limit).round().astype(int))
        result = [result[i] for i in keep]
    return result
