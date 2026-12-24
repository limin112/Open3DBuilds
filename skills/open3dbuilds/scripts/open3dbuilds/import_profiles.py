"""Read bed sizes, origins, keep-outs and nozzles from the profiles of a slicer installed on this computer.

The result goes to the user's own configuration folder. It is never written into the skill, because
slicer profile collections carry their own licenses. No machine G-code or settings are read.
"""

import json
import math
import re
from functools import cache

from shapely import Polygon, box
from shapely.ops import unary_union

from .printers import bundled, compact, user_catalog


def read(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def points(seq):
    if isinstance(seq, str):
        seq = [seq]
    return [
        tuple(float(v) for v in pair.strip().lower().split("x"))
        for item in seq
        for pair in item.split(",")
        if pair.strip()
    ]


def excluded(seq):
    p = points(seq)
    if len(p) < 3:
        return []
    if len(p) % 4 == 0:
        polys = [Polygon(p[i : i + 4]) for i in range(0, len(p), 4)]
        if all(poly.is_valid and poly.equals(poly.envelope) for poly in polys):
            return polys
    # Some vendors describe a border using a ring with holes or repeated edges.
    raw = Polygon(p)
    region = raw if raw.is_valid else raw.buffer(0)
    if region.is_empty:
        raise ValueError("Unresolved exclusion data")
    return [region]


def clean_mm(v):
    return int(v) if int(v) == v else round(v, 5)


def geometry(data):
    polygons = [Polygon(points(q["printable_area"])) for q in data]
    area = polygons[0]
    for p in polygons[1:]:
        if not p.equals(area):
            area = area.intersection(p)
    if not area.is_valid or area.area < 1:
        raise ValueError("Unresolved printable area")
    bounds = area.bounds
    cuts = [p.intersection(area) for q in data for p in excluded(q.get("bed_exclude_area") or [])]
    cuts = [c for c in cuts if c.area > 1e-5]
    union = unary_union(cuts)
    usable = area.difference(union)
    guarded = any(not p.equals(area) for p in polygons) or any(
        q["printable_height"] != data[0]["printable_height"] for q in data
    )
    if not area.equals(area.envelope) or any(not q.equals(q.envelope) for q in cuts):
        # A centered inscribed rectangle conservatively covers round and nonstandard beds.
        x0, y0, x1, y1 = bounds
        cx = (x0 + x1) / 2
        cy = (y0 + y1) / 2
        lo, hi = 0.0, 1.0
        for _ in range(35):
            r = (lo + hi) / 2
            dx = (x1 - x0) * r / 2
            dy = (y1 - y0) * r / 2
            if usable.covers(box(cx - dx, cy - dy, cx + dx, cy + dy)):
                lo = r
            else:
                hi = r
        dx = math.floor((x1 - x0) * lo * 50) / 100
        dy = math.floor((y1 - y0) * lo * 50) / 100
        bounds = (cx - dx, cy - dy, cx + dx, cy + dy)
        if min(dx, dy) < 5:
            raise ValueError("No usable central rectangle")
        cuts = []
        guarded = True
    x, y, mx, my = bounds
    rects = sorted({tuple(clean_mm(v - o) for v, o in zip(q.bounds, [x, y, x, y])) for q in cuts})
    # Eliminate nested blocks without introducing a wider usable region.
    rects = [a for a in rects if not any(a != b and box(*b).covers(box(*a)) for b in rects)]
    safe = box(*bounds).difference(
        unary_union([box(x + a, y + b, x + c, y + d) for a, b, c, d in rects])
    )
    if safe.difference(usable).area > 0.001 or safe.area < 100:
        raise ValueError("Unsafe envelope")
    z = min(float(q["printable_height"]) for q in data)
    diam = sorted(
        {
            float(s)
            for q in data
            for t in (
                q["nozzle_diameter"]
                if isinstance(q["nozzle_diameter"], list)
                else [q["nozzle_diameter"]]
            )
            for s in str(t).split(",")
        }
    )
    if not diam or not 0 < min(diam) <= max(diam) <= 5:
        raise ValueError("Invalid nozzle data")
    machine = {"bed": list(map(clean_mm, (mx - x, my - y, z))), "nozzles": diam}
    if rects:
        machine["exclude"] = rects
    if x or y:
        machine["origin"] = list(map(clean_mm, (x, y)))
    if guarded:
        machine["limited"] = True
    return machine


def read_tree(root):
    known = {compact(m["name"]): key for key, m in bundled().items()}
    catalog = {}
    skipped = []
    for index in sorted(root.glob("*.json")):
        vendor = index.stem
        listing = read(index)
        if not listing.get("machine_model_list"):
            continue
        base = root / vendor
        records = {}
        for path in sorted((base / "machine").rglob("*.json")):
            item = read(path)
            if item.get("type") == "machine":
                records[item["name"]] = item

        @cache
        def resolve(name, records=records):
            q = records[name]
            obj = resolve(q["inherits"]).copy() if q.get("inherits") else {}
            for k in q.get("include", []):
                obj.update(resolve(k))
            obj.update(q)
            return obj

        candidates = {}
        for key, entry in records.items():
            if str(entry.get("instantiation", "")).lower() != "true":
                continue
            obj = resolve(key)
            candidates.setdefault(obj.get("printer_model"), []).append(obj)
        for ref in listing["machine_model_list"]:
            name = ref["name"]
            desc = read(base / ref["sub_path"])
            if re.search(r"babybelt|felix food|idex.*(?:copy|mirror) mode", name, re.IGNORECASE):
                skipped.append((name, "special process or duplicated axes"))
                continue
            if (
                desc.get("machine_tech", "FFF") not in ("FFF", "FDM")
                or name.startswith("Generic ")
                or "belt printer" in name.lower()
            ):
                skipped.append((name, "non-FFF or generic"))
                continue
            devices = candidates.get(name, [])
            if not devices:
                skipped.append((name, "no matching machine"))
                continue
            try:
                g = geometry(devices)
            except (ValueError, KeyError, TypeError) as err:
                skipped.append((name, str(err)))
                continue
            ident = known.get(
                compact(name),
                re.sub("[^a-z0-9]+", "-", name.lower().replace("+", "-plus")).strip("-"),
            )
            if ident in catalog or not ident:
                skipped.append((name, "duplicate id"))
                continue
            catalog[ident] = {"name": name, "brand": "Bambu Lab" if vendor == "BBL" else vendor, **g}
    if not catalog:
        raise ValueError(
            f"No printer profiles found in {root}. Point at the folder with one JSON per vendor."
        )
    return dict(sorted(catalog.items())), skipped


def import_printers(root, label=None):
    root = root.expanduser().resolve()
    machines, skipped = read_tree(root)
    target = user_catalog()
    target.parent.mkdir(parents=True, exist_ok=True)
    data = {"source": label or f"imported from {root}", "machines": machines}
    target.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    return {
        "saved": str(target),
        "models": len(machines),
        "brands": len({m["brand"] for m in machines.values()}),
        "skipped": [f"{name}: {why}" for name, why in skipped],
    }
