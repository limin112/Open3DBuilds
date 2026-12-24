"""Portable regression checks. All model writes stay inside a disposable folder."""

import math
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import cadquery as cq
import numpy as np
import trimesh

from . import pipeline as pipe
from .imports import init_file, read_shapes


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def reject(action, contains):
    try:
        action()
    except ValueError as err:
        if contains.lower() in str(err).lower():
            return
        raise
    raise RuntimeError("Expected rejection: " + contains)


def example(root, name):
    folder = root / name
    folder.mkdir()
    shutil.copyfile(pipe.ROOT / "assets/examples" / (name + ".py"), folder / "design.py")
    return folder


def regression(root):
    from .printers import bundled, common_profile, configure, group_profiles, menu, printer_id
    from .slicer import active_filament

    families = menu()
    require(all(m["source"].startswith("https://") for m in bundled().values()), "printer data source")
    for group in families:
        shared = configure({"printer": group["title"]})
        require(shared["id"] == group["id"], "label to printer")
        for device in group["models"]:
            exact = configure({"printer": device})
            require(
                all(a <= b for a, b in zip(shared["bed"], exact["bed"], strict=True)), "group envelope"
            )
            require(all(box in shared["exclude"] for box in exact["exclude"]), "group keep-out union")
    for machine in bundled().values():
        require(
            all(a <= b for a, b in zip(common_profile()["bed"], machine["bed"], strict=True)),
            "common envelope",
        )
    require(printer_id("拓竹 P1S") == "p1s" and printer_id("Bambu A1 mini") == "a1-mini", "exact alias")
    require(printer_id("X1 Carbon") == "x1c" and printer_id("K1 Max") != "k1", "distinct model names")
    require(printer_id("拓竹 P1") == "bambu-256", "ambiguous series")
    require(configure({"printer": "拓竹 P1"})["bed"] == [256, 256, 250], "Bambu group Z limit")
    require(configure({"printer": "a1"})["exclude"] == [], "A1 has its own profile")
    require(set(group_profiles()) < {g["id"] for g in families}, "single-model families")
    require(configure({"printer": "k1", "nozzle": 0.6})["nozzle"] == 0.6, "unlisted nozzle allowed")
    reject(lambda: printer_id("K1 imaginary"), "unknown printer")

    # Profile screening is data-only. Never invoke external slicers in a self-test.
    default_material = {
        "name": "Test PLA",
        "filament_flow_ratio": ["0.98"],
        "nozzle_temperature": ["210"],
        "nozzle_temperature_initial_layer": ["215"],
        "nozzle_temperature_range_low": ["190"],
        "nozzle_temperature_range_high": ["230"],
    }
    require(active_filament(default_material), "Valid filament rejected")
    for changed in (
        {"name": "Désactivé"},
        {"name": "Disabled"},
        {"filament_flow_ratio": ["0"]},
        {"nozzle_temperature": ["0"]},
        {"nozzle_temperature_initial_layer": ["0"]},
        {"nozzle_temperature": ["210", "0"]},
        {"filament_flow_ratio": ["NaN"]},
        {"nozzle_temperature_initial_layer": ["250"]},
    ):
        require(
            not active_filament({**default_material, **changed}),
            "Disabled or inconsistent preset accepted",
        )
    folder = example(root, "starter")
    a = pipe.build(folder)
    pipe.verify(folder)
    first = (folder / "kit.zip").read_bytes()
    patch = {"params": {"width": 78}, "colors": {"tag": "#0B6D65"}}
    b = pipe.build(folder, patch, base=a["revision"])
    require(b["size"][0] == 78 and b["parent"] == a["revision"], "parametric edit")
    pipe.verify(folder)
    second = (folder / "kit.zip").read_bytes()
    require(first != second, "unchanged kit")
    (folder / "kit.zip").write_bytes(first)
    reject(lambda: pipe.verify(folder), "stale project kit")
    (folder / "kit.zip").write_bytes(second)
    reject(lambda: pipe.build(folder, patch, base=a["revision"]), "changed after this page")
    reject(lambda: pipe.build(folder, {"params": {"width": 1}}), "outside")
    reject(lambda: pipe.build(folder, {"bed": [12, 12, 80]}), "fit bed")
    require(
        len(pipe.versions(folder)) == 2 and (folder / "kit.zip").read_bytes() == second,
        "failed build published",
    )
    # Rebuild from the most recent downloaded kit plus viewer feedback.
    with ZipFile(folder / "kit.zip") as z:
        z.extractall(root / "download")
    replay = root / "download/source"
    sketch = {
        "kind": "circle",
        "op": "cut",
        "plane": "XY",
        "offset": -1,
        "depth": 5,
        "points": [[0, 0], [3, 0]],
        "part": "tag",
    }
    c = pipe.build(replay, {"sketches": [sketch]}, base=b["revision"])
    require(c["version"] == "v003" and c["parent"] == b["revision"], "kit ancestry")
    require(
        math.isclose(b["parts"][0]["volume"] - c["parts"][0]["volume"], 27 * math.pi, rel_tol=1e-7),
        "circular cut",
    )
    pipe.verify(replay)
    restored = pipe.build(folder, restore="v001")
    require(restored["settings"] == a["settings"] and restored["version"] == "v003", "restore")
    pipe.verify(folder)
    pipe.verify(folder, "v001")
    # Test standalone inputs, including a fully mesh-based project.
    project = root / "mesh"
    (project / "inputs").mkdir(parents=True)
    (project / "design.py").write_text(
        "from open3dbuilds.imports import read_shapes\ndef build(d):\n    d.part('block', read_shapes(d.input('box.obj'))[0])\n"
    )
    trimesh.creation.box([10, 8, 2]).export(project / "inputs/box.obj")
    report = pipe.build(project)
    require("assembly.step" not in report["files"], "mesh claimed CAD")
    pipe.verify(project)
    (model,) = read_shapes(project / "inputs/box.obj", scale=2)
    require(np.allclose(model.extents, [20, 16, 4]), "OBJ scaling")
    imported = root / "import"
    path = root / "rim.svg"
    path.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0H50V30H0Z M10 10H20V20H10Z"/></svg>'
    )
    init_file(imported, path, width=100, thickness=3)
    rim = pipe.build(imported)
    require(
        math.isclose(rim["parts"][0]["volume"], (50 * 30 - 10 * 10) * 4 * 3, rel_tol=1e-7),
        "scaled SVG hole",
    )
    pipe.verify(imported)
    # A single brief collision exactly at a waypoint outside the evenly spaced samples.
    toy = root / "motion"
    toy.mkdir()
    (toy / "design.py").write_text("""import cadquery as cq
def build(d):
    box=cq.Workplane('XY').box(6,6,6)
    d.part('a',box)
    d.part('b',box.translate((12,0,0)))
    d.drive('Turn',360,loop=True,samples=3)
    d.move('a',degrees=360)
    d.spin(impulse=1e-7,damping=2e-8)
    demo=d.scenario('Touch',samples=2)
    demo.track('b',[(0,0,0,0,0),(.34,0,-12,0,0),(1,0,0,0,0)])
""")
    reject(lambda: pipe.build(toy), "Touch: Interference")
    src = toy / "design.py"
    src.write_text(src.read_text(encoding="utf-8").replace("-12,0,0", "-2,0,0"), encoding="utf-8")
    d = pipe.build(toy)
    require(d["scenes"][0]["interference"]["samples"] == 3, "untested waypoint")
    expected = (6**3 * 1.24e-6) * (2 * 0.006**2) / 12
    require(math.isclose(d["driver"]["spin"]["inertia"], expected, rel_tol=1e-7), "shaft inertia")
    pipe.verify(toy)
    return {
        "revisions": 3,
        "printerGroups": len(families),
        "kitReplay": c["version"],
        "staleRejected": True,
        "inactivePresetRejected": True,
        "waypointCollisionRejected": True,
        "inertia": d["driver"]["spin"]["inertia"],
        "meshVolume": report["parts"][0]["volume"],
    }


def stress_reference(root):
    from .stress import solve

    file = root / "test.step"
    solid = cq.Workplane("XY").box(80, 16, 6).val()
    solid.exportStep(str(file))
    reference = 48 * 80 / (2400 * 16 * 6)
    case = {
        "young": 2400.0,
        "poisson": 0.0,
        "fixed": "-x",
        "loaded": "+x",
        "size": 5,
        "force": [48.0, 0.0, 0.0],
    }
    r, _ = solve(file, case, solid.Volume())
    require(
        math.isclose(r["displacement"], reference, rel_tol=1e-6)
        and math.isclose(r["peak"], 0.5, rel_tol=1e-5),
        "axial elasticity",
    )
    ref = 3 * 80**3 / (3 * 2400 * (16 * 6**3 / 12))
    beam = []
    for size in (5, 3.2):
        case.update(size=size, force=[0.0, 0.0, -3.0])
        t, _ = solve(file, case, solid.Volume())
        require(
            abs(t["displacement"] / ref - 1) < 0.025, "beam deflection outside engineering comparison"
        )
        beam.append(
            {
                "size": size,
                "displacement": t["displacement"],
                "peak": t["peak"],
                "reaction": t["reaction"],
            }
        )
    return {
        "axialReference": reference,
        "axial": r["displacement"],
        "axialStress": r["peak"],
        "bendingReference": ref,
        "bending": beam,
    }


def full_checks(root):
    examples = {}
    from .printers import CORE, configure, fit_report

    for name in ("gears", "slide", "spindle", "flexure", "rack", "yoke", "fitcheck"):
        p = example(root, name)
        r = pipe.build(p)
        examples[name] = pipe.verify(p)
        if name == "fitcheck":
            together = pipe.build(
                p,
                {
                    "assembled": True,
                    "printer": "p1s",
                    "singleColor": "#196F68",
                    "colorLimit": 1,
                    "keepouts": [[45, 10, 76, 54]],
                    "reserve": 2,
                    "sliceOverrides": {"walls": 4, "infill": 36, "layer": 0.16},
                },
            )
            pipe.verify(p)
            require(together["machine"]["exclude"] == [[0, 0, 18, 28], [45, 10, 76, 54]], "P1S keep-out")
            require(
                all(
                    a["plateColor"] == "#196F68" and a["setup"]["walls"] == 4 for a in together["parts"]
                ),
                "mono & setup override",
            )
            other = pipe.build(
                p, {"printer": "mk4s", "assembled": False, "singleColor": None, "sliceOverrides": {}}
            )
            require(
                "keepouts" not in other["settings"] and other["parts"][0]["setup"]["walls"] == 3,
                "per-printer reset",
            )
            pipe.verify(p)
            reject(lambda: configure({"printer": "p1s", "nozzle": 9}), "nozzle")
            reject(lambda: configure({"printer": "p1s", "keepouts": [[0, 0, 1, 400]]}), "keep-out")
            reject(lambda: configure({"sliceOverrides": {"walls": 1.1}}), "wall count")
            reject(lambda: configure({"margin": -1}), "margin")
            reject(lambda p=p: pipe.build(p, {"bed": [50, 50, 50]}), "fit bed")
        if name == "gears":
            require(r["machine"]["id"] == "common" and r["beds"] == 2, "default protected envelope")
            require(fit_report(r)["fit"] == len(CORE), "core machine coverage")
            reject(lambda p=p: pipe.build(p, {"assembled": True}), "would float")
            for limit, count in ((1, 5), (4, 2)):
                v = pipe.build(p, {"colorLimit": limit})
                require(v["beds"] == count, "color grouping")
                pipe.verify(p)
            two = pipe.build(p, {"printIds": ["input", "output"], "colors": {"input": "#183257"}})
            require(sum("bed" in q for q in two["parts"]) == 2, "plate subset")
            pipe.verify(p)
        if name == "yoke":
            require(
                r["interference"]["samples"] == 145 and "parts/bed.pdf" in r["files"] and r["beds"] == 1,
                "hybrid mechanism checks",
            )
        if name == "rack":
            source = pipe.versions(p)[-1] / "files/parts/rail0"
            (a,) = read_shapes(source.with_suffix(".dxf"), thickness=4)
            (b,) = read_shapes(source.with_suffix(".svg"), width=168, thickness=4)
            require(math.isclose(a.Volume(), b.Volume(), rel_tol=1e-5), "sheet import")
        if name == "spindle":
            item = next(q for q in r["parts"] if q["id"] == "roll")
            spin = r["driver"]["spin"]
            theoretical = item["solidGrams"] / 1000 * (0.038**2 + 0.019**2) / 2
            require(math.isclose(spin["inertia"], theoretical, rel_tol=0.002), "annular shaft inertia")
    return {"examples": examples, "elasticity": stress_reference(root)}


def run(full=False):
    with TemporaryDirectory(prefix="physical-builds-") as temp:
        root = Path(temp)
        result = {"core": regression(root)}
        if full:
            result.update(full_checks(root))
        return {"ok": True, **result}
