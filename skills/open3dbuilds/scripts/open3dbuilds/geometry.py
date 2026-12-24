"""Shared validation for manufacturing, display, and sampled rigid motions."""

import itertools
import math

import manifold3d as md
import numpy as np
import trimesh

from . import mesher

BRIDGE = 10  # mm between two supports that a printer spans without trouble
LEDGE = 1.2  # mm that may stick out over nothing, three lines of a common nozzle


class Interference(ValueError):
    """Two parts share volume at some point of a motion."""

    def __init__(self, a, b, t, volume, common):
        super().__init__(f"Interference: {a} × {b} at {t:.1%} stroke, volume {volume:.6g} mm³")
        self.a, self.b, self.t, self.volume, self.common = a, b, t, volume, common


def matrix(rot=(0, 0, 0), shift=(0, 0, 0)):
    mat = trimesh.transformations.euler_matrix(*np.radians(rot))
    mat[:3, 3] = shift
    return mat


def at(m, t):
    if not m:
        return np.eye(4)
    if "frames" in m:
        f = np.array(m["frames"])
        angle, *shift = [np.interp(t, f[:, 0], v) for v in f.T[1:]]
    else:
        angle = m["degrees"] * t
        shift = np.array(m["slide"]) * t
    mat = trimesh.transformations.rotation_matrix(math.radians(angle), m["axis"], m["pivot"])
    mat[:3, 3] += shift
    return mat


def as_manifold(points, faces):
    """A solid for boolean work. Surfaces with gaps are refused."""
    mesh = md.Mesh(np.ascontiguousarray(points, np.float32), np.ascontiguousarray(faces, np.uint32))
    try:
        result = md.Manifold(mesh)
    except md.ManifoldError as exc:
        raise ValueError(f"The surface is not closed ({exc})") from exc
    if result.status() != md.Error.NoError or result.is_empty():
        raise ValueError(f"The surface is not closed ({result.status()})")
    return result


def prepare(d):
    for p in d.parts.values():
        cad = not isinstance(p.shape, trimesh.Trimesh)
        if cad:
            if not p.shape.isValid() or p.shape.Volume() <= 1e-8:
                raise ValueError(f"{p.id}: invalid CAD solid")
            # The same triangles as on the canvas, so that a step already finds what would stop a build.
            corners, _ = mesher.triangles(p.shape, d.tolerance, d.angle)
            points, faces, _ = mesher.weld(corners)
            mesh = trimesh.Trimesh(points, faces, process=False)
            volume = p.shape.Volume()
            center = p.shape.Center().toTuple()
        else:
            mesh = p.shape.copy()
            volume = float(mesh.volume)
            center = mesh.center_mass.tolist()
        if not np.isfinite(mesh.vertices).all() or not mesh.is_volume or volume <= 1e-8:
            raise ValueError(
                f"{p.id}: mesh must be finite, watertight, consistently wound and have positive volume"
            )
        if mesh.body_count != 1:
            raise ValueError(f"{p.id}: separate disconnected shells into individual parts")
        if not mesh.nondegenerate_faces(height=1e-9).all():
            raise ValueError(f"{p.id}: degenerate triangles, refine geometry or tessellation")
        as_manifold(mesh.vertices, mesh.faces)
        delta = abs(mesh.volume / volume - 1)
        if delta > 0.02:
            raise ValueError(
                f"{p.id}: mesh volume differs from B-rep by {delta:.2%}, refine tessellation"
            )
        p.mesh = mesh
        p.info = {
            "id": p.id,
            "label": p.label,
            "color": p.color,
            "material": p.material,
            "process": p.process,
            "metallic": p.metallic,
            "roughness": p.roughness,
            "explode": p.explode,
            "printRot": p.print_rot,
            "note": p.note,
            "motion": p.motion,
            "volume": volume,
            "solidGrams": volume * p.density / 1000 if p.weighed else None,
            "density": p.density,
            "center": center,
            "bounds": mesh.bounds.tolist(),
            "size": mesh.extents.tolist(),
            "cad": cad,
            "triangles": len(mesh.faces),
            "watertight": bool(mesh.is_watertight),
            "meshVolumeError": float(delta),
        }
    if all(p.process == "reference" for p in d.parts.values()):
        raise ValueError("Provide at least one physical part")


def spin_model(d):
    """Equivalent inertia referred to the input shaft via kinetic energy."""
    if not d.spin_settings:
        return None
    if d.driver["unit"] != "°" or not d.driver["loop"]:
        raise ValueError("spin() requires a looping drive in degrees")
    terms = {}
    for p in d.parts.values():
        m = p.motion
        if not m:
            continue
        if "frames" in m or any(m["slide"]):
            raise ValueError("spin() supports constant ratio rotation about fixed axes")
        if p.process == "reference":
            continue
        axis = np.array(m["axis"])
        offset = p.mesh.center_mass - np.asarray(m["pivot"])
        radial = np.cross(axis, offset)
        # mm^5 times density in g/cm^3 to kg m^2. Apply the parallel-axis theorem.
        moment = (
            (axis @ p.mesh.moment_inertia @ axis + p.mesh.volume * (radial @ radial)) * p.density * 1e-12
        )
        ratio = m["degrees"] / d.driver["span"]
        terms[p.id] = {"moment": float(moment), "ratio": ratio}
    inertia = sum(q["moment"] * q["ratio"] ** 2 for q in terms.values())
    if inertia <= 0 or not math.isfinite(inertia):
        raise ValueError("The moving components need nonzero inertia")
    return dict(
        **d.spin_settings,
        inertia=inertia,
        terms=terms,
        tau=inertia / d.spin_settings["damping"],
        omega=d.spin_settings["impulse"] / inertia,
    )


def inspect_motion(d, scene=None):
    """Boolean volume on the actual tessellations. Skip reference context."""
    ids = [p.id for p in d.parts.values() if p.process != "reference"]
    pairs = list(itertools.combinations(ids, 2))
    bodies = {k: as_manifold(d.parts[k].mesh.vertices, d.parts[k].mesh.faces) for k in ids}
    motions = scene.motions if scene else {k: p.motion for k, p in d.parts.items() if p.motion}
    samples = scene.samples if scene else d.samples if d.driver else 1
    times = {round(t, 14) for t in np.linspace(0, 1, samples)}
    for m in motions.values():
        times.update(round(f[0], 14) for f in m.get("frames", []))
    checks = 0
    maxvol = 0.0
    for t in sorted(times):
        states = {
            k: (b.transform(at(motions[k], t)[:3, :]) if t and k in motions else b)
            for k, b in bodies.items()
        }
        box = {k: np.array(v.bounding_box()).reshape(2, 3) for k, v in states.items()}
        for k, j in pairs:
            if t and motions.get(k) == motions.get(j):
                continue
            checks += 1
            overlap = np.minimum(box[k][1], box[j][1]) - np.maximum(box[k][0], box[j][0])
            if min(overlap) < 1e-6:
                continue
            common = states[k] ^ states[j]
            if common.status() != md.Error.NoError:
                raise ValueError(f"Boolean failed for {k} × {j}, t={t:g}")
            v = max(0.0, common.volume())
            maxvol = max(v, maxvol)
            if v > 1e-4:
                raise Interference(k, j, t, v, common)
    return {
        "pairs": len(pairs),
        "samples": len(times),
        "comparisons": checks,
        "maxOverlap": maxvol,
        "threshold": 1e-4,
    }


def split_spaces(spaces, x, y, w, h):
    # Subdivide every intersected free rectangle. The resulting free rectangles can overlap.
    free = []
    for a, b, u, v in spaces:
        if x >= a + u - 1e-7 or y >= b + v - 1e-7 or x + w <= a + 1e-7 or y + h <= b + 1e-7:
            free.append((a, b, u, v))
            continue
        if x > a + 1e-7:
            free.append((a, b, x - a, v))
        if x + w < a + u - 1e-7:
            free.append((x + w, b, a + u - x - w, v))
        if y > b + 1e-7:
            free.append((a, b, u, y - b))
        if y + h < b + v - 1e-7:
            free.append((a, y + h, u, b + v - y - h))
    return [
        (a, b, u, v)
        for i, (a, b, u, v) in enumerate(free)
        if not any(
            i != j
            and (i > j or (a, b, u, v) != (x, y, w, h))
            and x <= a
            and y <= b
            and x + w >= a + u
            and y + h >= b + v
            for j, (x, y, w, h) in enumerate(free)
        )
    ]


def pack(jobs, bed, gap, limit, blocks=(), reserve=0, margin=9):
    def key(p, n):
        a, b = p["stock"][:2]
        return -(a * b, max(a, b), min(a, b), a + b)[n]

    W, H, Z = bed
    edge = margin + reserve
    spacing = gap + 2 * reserve
    spaces0 = [(edge, edge, W - 2 * edge + spacing, H - 2 * edge + spacing)]
    clearance = max(gap, margin) + reserve
    for x0, y0, x1, y1 in blocks:
        # Occupied boxes extend by 'spacing' to the right and above.
        # Their physical footprint keeps at least 'edge' clearance around every blocked zone.
        spaces0 = split_spaces(
            spaces0,
            x0 + spacing - clearance,
            y0 + spacing - clearance,
            x1 - x0 + 2 * clearance - spacing,
            y1 - y0 + 2 * clearance - spacing,
        )
    best = None
    for order in range(4):
        plates = []
        result = {}
        for p in sorted(jobs, key=lambda o: key(o, order)):
            a, b, h = p["stock"]
            if h > Z + 1e-6:
                raise ValueError(f"{p['id']}: height {h:g} exceeds {Z:g} mm")
            material = p["material"]
            color = p.get("plateColor", p["color"]).upper()
            choice = None
            for index in range(len(plates) + 1):
                if index == len(plates):
                    plates.append([material, set(), list(spaces0)])
                stock, colors, spaces = plates[index]
                if stock != material or (limit and color not in colors and len(colors) >= limit):
                    continue
                for x, y, u, v in spaces:
                    for rot, (w, depth) in enumerate(
                        ((a + spacing, b + spacing), (b + spacing, a + spacing))
                    ):
                        if w > u + 1e-6 or depth > v + 1e-6:
                            continue
                        score = (min(u - w, v - depth), max(u - w, v - depth), y, x, rot)
                        if choice is None or score < choice[0]:
                            choice = (score, x, y, w, depth, rot)
                if choice is not None:
                    break
            if choice is None:
                raise ValueError(
                    f"{p['id']}: {p['stock']} will not fit bed {bed} with {edge:g} mm margin and keep-outs"
                )
            _, x, y, w, depth, rot = choice
            plates[index][2] = split_spaces(spaces, x, y, w, depth)
            colors.add(color)
            result[p["id"]] = (index + 1, x, y, rot)
        quality = (len(plates), sum(len(b[1]) for b in plates))
        if best is None or quality < best[0]:
            best = quality, result
    count = best[0][0]
    by_id = {p["id"]: p for p in jobs}
    # Translate each set as a whole to improve bed adhesion and leave skirt space.
    for index in range(1, count + 1):
        boxes = {}
        for key_id, (n, x, y, rot) in best[1].items():
            if n != index:
                continue
            w, h = by_id[key_id]["stock"][:2]
            if rot:
                w, h = h, w
            boxes[key_id] = (x, y, x + w, y + h)
        dx = (W - min(p[0] for p in boxes.values()) - max(p[2] for p in boxes.values())) / 2
        dy = (H - min(p[1] for p in boxes.values()) - max(p[3] for p in boxes.values())) / 2
        for u, v in ((dx, dy), (dx, 0), (0, dy)):
            if all(
                x2 + u <= a - clearance + 1e-7
                or y2 + v <= b - clearance + 1e-7
                or x + u >= c + clearance - 1e-7
                or y + v >= d + clearance - 1e-7
                for x, y, x2, y2 in boxes.values()
                for a, b, c, d in blocks
            ):
                for key_id in boxes:
                    n, x, y, rot = best[1][key_id]
                    best[1][key_id] = (n, x + u, y + v, rot)
                break
    return count, best[1]


def layout(jobs, settings, gap, machine):
    """Return a plate count and transforms in the slicer's coordinate system."""
    origin = np.array([*machine["origin"], 0])
    limit = settings.get("colorLimit", 0)
    grouped = settings.get("assembled", False) and len(jobs) > 1
    if grouped:
        if len({p["material"] for p in jobs}) != 1:
            raise ValueError("Keeping the assembly together needs a single material")
        if limit and len({p["plateColor"].upper() for p in jobs}) > limit:
            raise ValueError("The assembly has more colors than one plate allows")
        lo = np.min([p["bounds"][0] for p in jobs], axis=0)
        hi = np.max([p["bounds"][1] for p in jobs], axis=0)
        if any(
            abs(p["bounds"][0][2] - lo[2]) > 0.0001 or any(p["printRot"]) or p["contactArea"] < 1e-4
            for p in jobs
        ):
            raise ValueError(
                "Printed as assembled, a part would float, lose its print orientation or lack a flat "
                "base. Arrange the parts one by one"
            )
        packable = [
            {
                **jobs[0],
                "id": "assembly",
                "stock": (hi - lo).tolist(),
                "pose": matrix(shift=-lo).tolist(),
            }
        ]
    else:
        packable = jobs
    count, placements = pack(
        packable, machine["bed"], gap, limit, machine["exclude"], machine["reserve"], machine["margin"]
    )
    poses = {}
    for p in packable:
        index, x, y, rot = placements[p["id"]]
        pose = matrix((0, 0, 90 * rot), origin + [x + rot * p["stock"][1], y, 0]) @ p["pose"]
        for part in jobs if grouped else [p]:
            poses[part["id"]] = (index, pose.tolist())
    return count, poses


def underside(corners):
    """Of triangles as they lie on the bed: the area touching it, the area that hangs free, and the height
    where that begins.

    45° prints without support. Rounded and chamfered edges come out a little flatter in places, so 5° more
    are allowed, and up to 1.5 mm above the bed everything steeper than 25°. The first layer covers what is
    lower than 0.3 mm. Short bridges, such as the top of a sideways screw hole, do not count either.
    """
    height = corners[:, :, 2] - corners[:, :, 2].min()
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    double = np.linalg.norm(cross, axis=1)
    top = height.max(axis=1)
    flat = top < 0.002
    limit = np.where(top < 1.5, math.cos(math.radians(25)), math.cos(math.radians(40)))
    free = (top > 0.3) & (-cross[:, 2] > limit * double) & (double > 0)
    if free.any():
        free &= ~bridged(corners, free)
    start = float(height[free].min()) if free.any() else 0.0
    return float(double[flat].sum() / 2), float(double[free].sum() / 2), start


def bridged(corners, free):
    """Which free triangles belong to surfaces that print well without help.

    Each connected surface is held where a wall goes down from its rim. Every point has to be close to such
    a place, and a rim over nothing must be short, because its outline is printed into the air.
    """
    import shapely
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    mesh = trimesh.Trimesh(corners.reshape(-1, 3), np.arange(len(corners) * 3).reshape(-1, 3))
    pairs, edges = mesh.face_adjacency, mesh.vertices[mesh.face_adjacency_edges]
    both = free[pairs].all(axis=1)
    link = coo_matrix((np.ones(both.sum()), pairs[both].T), shape=(len(free), len(free)))
    group = connected_components(link, directed=False)[1]
    rim = free[pairs[:, 0]] != free[pairs[:, 1]]
    pairs, edges = pairs[rim], edges[rim]
    first = free[pairs[:, 0]]
    surface, wall = np.where(first, *pairs.T), np.where(first, *pairs.T[::-1])
    held = corners[wall, :, 2].mean(axis=1) < edges[:, :, 2].mean(axis=1)
    lines = shapely.linestrings(edges[:, :, :2])
    easy = np.zeros(len(free), bool)
    for key in np.unique(group[free]):
        around = group[surface] == key
        support = shapely.multilinestrings(lines[around & held])
        if support.is_empty:
            continue
        faces = corners[group == key][:, :, :2]
        middle = (faces + np.roll(faces, 1, axis=1)) / 2
        points = np.concatenate((faces, middle, faces.mean(axis=1, keepdims=True)), axis=1)
        reach = shapely.distance(shapely.points(points.reshape(-1, 2)), support).max()
        loose = shapely.line_merge(shapely.multilinestrings(lines[around & ~held]))
        longest = max(shapely.length(shapely.get_parts(loose)), default=0)
        easy[group == key] = reach <= LEDGE or (reach <= BRIDGE / 2 and longest <= BRIDGE)
    return easy


def lay_out(d):
    jobs = []
    ids = d.settings.get("printIds")
    for p in d.parts.values():
        if p.process not in ("print", "cut"):
            continue
        pose = matrix(p.print_rot)
        posed = p.mesh.copy().apply_transform(pose)
        p.info["stock"] = posed.extents.tolist()
        if p.process == "print":
            pose[:3, 3] = -posed.bounds[0]
            p.info["pose"] = pose.tolist()
            defaults = d.printing.get(p.id)
            options = d.settings.get("sliceOverrides", {})
            p.info["designSetup"] = defaults
            p.info["setup"] = (
                {**(defaults or {"walls": 3, "infill": 20, "layer": 0.2}), **options}
                if options
                else defaults
            )
            base, area, start = underside(posed.triangles)
            p.info.update(contactArea=base, overhangArea=area, overhangStart=start)
            if ids is None or p.id in ids:
                jobs.append(p.info)
    from .printers import preflight

    for job in jobs:
        job["plateColor"] = d.settings.get("singleColor") or job["color"]
    count, plan = layout(jobs, d.settings, d.gap, d.machine)
    for key, (index, mat) in plan.items():
        d.parts[key].info.update(bed=index, placement=mat)
    d.warnings = preflight(jobs, d.settings, d.machine, d.t) if jobs else []
    return count
