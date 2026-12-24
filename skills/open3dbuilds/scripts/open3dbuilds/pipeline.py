"""Build in a staging directory, publish only a complete revision."""

import base64
import hashlib
import html
import json
import os
import re
import runpy
import shutil
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from . import __version__
from .live import Live, locked
from .printers import menu, presets, updated

ROOT = Path(__file__).resolve().parents[2]
VIEWER = ROOT / "assets" / "viewer"


def dumps(data, pretty=False):
    return json.dumps(
        data,
        ensure_ascii=False,
        allow_nan=False,
        indent=2 if pretty else None,
        separators=None if pretty else (",", ":"),
    )


def write_json(path, data):
    path.write_text(dumps(data, True) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def versions(project):
    return sorted(
        (
            v
            for v in (project / "versions").glob("v*")
            if re.fullmatch(r"v\d{3,}", v.name) and (v / "files/report.json").is_file()
        ),
        key=lambda v: int(v.name[1:]),
    )


def summary(project):
    return [
        dict(
            version=v.name, **{k: r[k] for k in ("title", "revision", "sourceHash", "time", "settings")}
        )
        for v in versions(project)
        for r in [read_json(v / "files/report.json")]
    ]


def source_files(project):
    src = project / "design.py"
    if not src.is_file() or src.is_symlink():
        raise ValueError(f"Expected a regular design.py in {project}")
    yield src
    inputs = project / "inputs"
    if inputs.is_symlink():
        raise ValueError("inputs/ cannot be a symlink")
    if inputs.is_dir():
        for item in sorted(inputs.rglob("*")):
            if item.is_symlink():
                raise ValueError(f"Remove symlinks from inputs/: {item.name}")
            if item.is_file() and not any(
                name.startswith(".") for name in item.relative_to(inputs).parts
            ):
                yield item


def fingerprint(project):
    h = hashlib.sha256()
    for path in source_files(project):
        h.update(path.relative_to(project).as_posix().encode() + b"\0")
        h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def copy_source(project, folder):
    for path in source_files(project):
        dest = folder / path.relative_to(project)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)


def saved_settings(project):
    path = project / "settings.json"
    return read_json(path) if path.exists() else {}


def merge(settings, patch):
    if any(
        k
        not in (
            "params",
            "bed",
            "sketches",
            "colors",
            "colorLimit",
            "printIds",
            "printer",
            "nozzle",
            "reserve",
            "margin",
            "sliceOverrides",
            "embedSettings",
            "keepouts",
            "assembled",
            "singleColor",
        )
        for k in patch
    ):
        raise ValueError("Unknown change request field")
    if not isinstance(patch.get("params", {}), dict) or not isinstance(patch.get("sketches", []), list):
        raise TypeError("Invalid parameter or sketch data")
    params = patch.get("params", {})
    merged = {**updated(settings, patch), "params": {**settings.get("params", {}), **params}}
    if "pinned" in settings:
        merged["pinned"] = sorted({*settings["pinned"], *params})
    return merged


def encode_array(x, kind="<f4"):
    import numpy as np

    return base64.b64encode(np.ascontiguousarray(x, dtype=kind).tobytes()).decode("ascii")


def page(d, report, fields, work):
    meshes = {
        p.id: {"vertices": encode_array(p.mesh.vertices), "faces": encode_array(p.mesh.faces, "<u4")}
        for p in d.parts.values()
    }
    fields = [
        {
            k: (
                encode_array(value, "<u4" if k == "faces" else "<f4")
                if hasattr(value, "dtype")
                else value
            )
            for k, value in f.items()
        }
        for f in fields
    ]
    raw = dumps(
        {
            "report": report,
            "meshes": meshes,
            "fields": fields,
            "machines": presets() if report["beds"] else {},
            "printerGroups": menu() if report["beds"] else [],
        }
    ).replace("<", r"\u003c")
    template = (VIEWER / "shell.html").read_text(encoding="utf-8")
    code = (VIEWER / "viewer.min.js").read_text(encoding="utf-8")
    licenses = (VIEWER / "NOTICE.txt").read_text(encoding="utf-8")
    assets = {
        "APP": (VIEWER / "layout.js").read_text(encoding="utf-8")
        + "\n"
        + (VIEWER / "printers.js").read_text(encoding="utf-8")
        + "\n"
        + (VIEWER / "viewer.js").read_text(encoding="utf-8"),
        "LANG": "zh-CN" if d.language == "zh" else "en",
        "TITLE": html.escape(d.title),
        "DATA": raw,
        "ZIP": base64.b64encode((work / "kit.zip").read_bytes()).decode(),
        "JS": code.replace("</script", r"<\/script"),
        "LICENSE": html.escape(licenses),
        "CSS": (VIEWER / "style.css").read_text(encoding="utf-8"),
    }
    rendered = re.sub(r"@@([A-Z]+)@@", lambda m: assets[m.group(1)], template)
    (work / "index.html").write_text(rendered, encoding="utf-8")


def known(d, asked):
    unknown = sorted(set(asked) - d.params.keys())
    if unknown:
        raise ValueError(f"Unknown parameter(s): {', '.join(unknown)}. This design has {list(d.params)}")


def render(source, work, version, settings, parent, asked=()):
    import numpy as np

    from . import trace
    from .design import Design
    from .exports import documentation, manufacturing
    from .geometry import Interference, inspect_motion, lay_out, prepare, spin_model
    from .recorder import Recorder

    live = Live(source)
    recorder = None
    if live.active:
        trace.install()
        recorder = Recorder(live, settings.get("colors"))

    def stage(name):
        live.emit("stage", name=name)

    def sweep(scene=None):
        try:
            return inspect_motion(d, scene)
        except Interference as exc:
            if recorder:
                recorder.collision(d, exc, scene.driver["label"] if scene else None)
            raise

    files = work / "files"
    files.mkdir()
    snapshot = files / "source"
    copy_source(source, snapshot)
    key = fingerprint(snapshot)
    d = Design(snapshot, settings, recorder)
    stage("design")
    try:
        module = runpy.run_path(str(snapshot / "design.py"))
        module["build"](d)
        known(d, asked)
        d.finish()
    finally:
        # Also after an error, so that the canvas shows the check that stopped the build.
        if recorder:
            recorder.finish(complete=hasattr(d, "machine"))
            recorder.announce(d)
    write_json(snapshot / "settings.json", d.settings)
    stage("mesh")
    prepare(d)
    stage("fit")
    check = sweep()
    scenes = []
    for scene in d.scenes:
        try:
            result = sweep(scene)
        except ValueError as exc:
            raise ValueError(f"{scene.driver['label']}: {exc}") from exc
        scenes.append({"driver": scene.driver, "motions": scene.motions, "interference": result})
    if d.spin_settings:
        d.driver["spin"] = spin_model(d)
    stage("plates")
    beds = lay_out(d)
    if recorder:
        recorder.plates(d, beds)
    stage("files")
    manufacturing(files, d, beds)
    studies = []
    fields = []
    if d.studies:
        from .stress import solve

        stage("stress")
        for i, case in enumerate(d.studies, 1):
            p = d.parts[case["id"]]
            if not p.info["cad"] or p.process not in ("print", "cut"):
                raise ValueError("FEA needs a manufactured CAD part")
            outcome, data = solve(files / "parts" / (p.id + ".step"), case, p.info["volume"])
            studies.append(outcome)
            fields.append(data)
            np.savez_compressed(files / f"study-{i:02d}.npz", **data)
    boxes = np.array([p.mesh.bounds for p in d.parts.values() if p.process != "reference"])
    bounds = np.stack((boxes[:, 0].min(axis=0), boxes[:, 1].max(axis=0)))
    report = {
        "schema": 1,
        "engineVersion": __version__,
        "machine": d.machine,
        "printWarnings": d.warnings,
        "version": version,
        "revision": uuid.uuid4().hex[:16],
        "sourceHash": key,
        "parent": parent,
        "time": datetime.now(UTC).isoformat(timespec="seconds"),
        "lang": d.language,
        "title": d.title,
        "summary": d.summary,
        "bed": d.bed,
        "beds": beds,
        "gap": d.gap,
        "settings": d.settings,
        "params": d.params,
        "steps": d.steps,
        "notes": d.notes,
        "supplies": d.supplies,
        "checks": d.checks,
        "studies": studies,
        "interference": check,
        "view": d.view,
        "bounds": bounds.tolist(),
        "size": (bounds[1] - bounds[0]).tolist(),
        "driver": d.driver,
        "scenes": scenes,
        "tolerance": d.tolerance,
        "angle": d.angle,
        "parts": [p.info for p in d.parts.values()],
    }
    documentation(files, d, report)
    report["files"] = {
        f.relative_to(files).as_posix(): {
            "bytes": f.stat().st_size,
            "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
        }
        for f in sorted(files.rglob("*"))
        if f.is_file()
    }
    write_json(files / "report.json", report)
    with ZipFile(work / "kit.zip", "w", ZIP_DEFLATED) as archive:
        for path in sorted(files.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(files).as_posix())
    page(d, report, fields, work)
    return report


def build(project, patch=None, *, base=None, restore=None, reset=False):
    project = project.resolve()
    if not (project / "design.py").is_file():
        raise ValueError("Create a project with init first")
    versions_dir = project / "versions"
    versions_dir.mkdir(exist_ok=True)
    with locked(versions_dir / ".building", 0, "Another build is running"):
        # Left behind by a build that was killed. Nothing in there was published.
        for stale in versions_dir.glob(".stage-*"):
            shutil.rmtree(stale, ignore_errors=True)
        old = versions(project)
        last = read_json(old[-1] / "files/report.json") if old else {}
        # A kit contains one revision next to source/, without the working history.
        if not old and base and project.name == "source" and (project.parent / "report.json").is_file():
            last = read_json(project.parent / "report.json")
        parent = last.get("revision")
        # A newly chosen directory must not silently swallow unrelated files.
        for alias in ("index.html", "kit.zip"):
            file = project / alias
            if file.is_symlink() or (file.exists() and (not old or not file.is_file())):
                raise ValueError(f"Unmanaged project output: {alias}. Use a new project directory.")
        if base is not None and (
            base != parent
            or fingerprint(project) != last.get("sourceHash")
            or saved_settings(project) != last.get("settings")
        ):
            zh = last.get("lang") == "zh"
            raise ValueError(
                "工程在打开这个页面之后又有改动。请先在画布上发布新版本，再刷新页面。"
                if zh
                else "The project changed after this page was opened. Publish a new version, then reload"
            )
        version = f"v{int(last['version'][1:]) + 1 if last else 1:03d}"
        settings = {} if reset else saved_settings(project)
        if restore is not None:
            prior = next((v for v in old if v.name == restore), None)
            if prior is None:
                raise ValueError("Unknown version")
            prior = read_json(prior / "files/report.json")
            if prior["sourceHash"] != fingerprint(project):
                raise ValueError(
                    "The source code changed since then. Use restore --to to copy that version to a new folder"
                )
            settings = prior["settings"]
        before = fingerprint(project)
        before_settings = saved_settings(project)
        with tempfile.TemporaryDirectory(prefix=".stage-", dir=versions_dir) as tmp:
            tmp = Path(tmp)
            staging = tmp / "staging"
            staging.mkdir()
            patch = patch or {}
            report = render(
                project, staging, version, merge(settings, patch), parent, patch.get("params", ())
            )
            if (
                before != fingerprint(project)
                or before != report["sourceHash"]
                or before_settings != saved_settings(project)
            ):
                raise ValueError("Source changed during build. Run again.")
            for alias in ("index.html", "kit.zip"):
                shutil.copyfile(staging / alias, tmp / alias)
            write_json(tmp / "settings.json", report["settings"])
            staging.rename(versions_dir / version)
            os.replace(tmp / "settings.json", project / "settings.json")
            os.replace(tmp / "kit.zip", project / "kit.zip")
            os.replace(tmp / "index.html", project / "index.html")
        Live(project).emit(
            "release",
            version=report["version"],
            parts=len([p for p in report["parts"] if p["process"] != "reference"]),
            plates=report["beds"],
            machine={k: report["machine"][k] for k in ("id", "name")} if report["beds"] else None,
            size=[round(x, 2) for x in report["size"]],
            interference=report["interference"],
            warnings=report["printWarnings"],
            files=[
                name for name in report["files"] if re.fullmatch(r"plate-\d+\.3mf|assembly\.step", name)
            ],
        )
        return report


def verify(project, version=None):
    """Checksums, package consistency, dimensional and volume round trips."""
    import numpy as np
    import trimesh

    from .imports import read_shapes

    old = versions(project)
    v = next((p for p in reversed(old) if version in (None, p.name)), None)
    if not v:
        raise ValueError("No such version")
    folder = v / "files"
    report = read_json(folder / "report.json")
    parts = [p for p in report["parts"] if p["process"] != "reference"]

    def need(ok, msg):
        if not ok:
            raise ValueError("Verification failed: " + msg)

    data_html = (v / "index.html").read_bytes()
    archive = (v / "kit.zip").read_bytes()
    embedded = re.search(
        b'<script id="archive" type="application/octet-stream">([^<]+)</script>', data_html
    )
    need(embedded and base64.b64decode(embedded.group(1), validate=True) == archive, "embedded kit")
    payload = re.search(b'<script id="project" type="application/json">([^<]+)</script>', data_html)
    need(payload and json.loads(payload.group(1))["report"] == report, "embedded model revision")
    if v == old[-1]:
        need((project / "index.html").read_bytes() == data_html, "stale project viewer")
        if (project / "kit.zip").exists() or report.get("engineVersion"):
            need((project / "kit.zip").read_bytes() == archive, "stale project kit")
    need(fingerprint(folder / "source") == report["sourceHash"], "source fingerprint")
    with ZipFile(v / "kit.zip") as z:
        need(len(set(z.namelist())) == len(z.namelist()), "duplicate archive entries")
        need(set(z.namelist()) == set(report["files"]) | {"report.json"}, "archive entries")
        for name in z.namelist():
            path = (folder / name).resolve()
            need(path.is_relative_to(folder.resolve()), name)
            data = path.read_bytes()
            need(z.read(name) == data, name + " archive mismatch")
            if name != "report.json":
                need(hashlib.sha256(data).hexdigest() == report["files"][name]["sha256"], name)
    for p in parts:
        path = folder / "parts" / p["id"]
        if p["cad"] and p["process"] != "buy":
            (body,) = read_shapes(str(path) + ".step")
            need(
                body.isValid() and np.isclose(body.Volume(), p["volume"], rtol=2e-5, atol=0.001),
                p["id"] + " STEP",
            )
        if p["process"] == "print":
            m = trimesh.load_mesh(str(path) + ".stl")
            need(
                m.is_volume
                and np.allclose(m.extents, p["stock"], atol=0.002)
                and np.isclose(m.volume, p["volume"], rtol=0.0201),
                p["id"] + " STL",
            )
        if p["process"] == "cut":
            import ezdxf

            doc = ezdxf.readfile(str(path) + ".dxf")
            from defusedxml import ElementTree as xml

            w, h, t = p["stock"]
            entities = list(doc.modelspace())
            need(doc.units == 4 and entities and all(e.closed for e in entities), p["id"] + " DXF")
            root = xml.parse(str(path) + ".svg").getroot()
            poly = root.findall("{*}polygon")
            need(
                len(poly) == len(entities)
                and all(
                    root.get(k, "").endswith("mm") and abs(float(root.get(k)[:-2]) - v) < 0.001
                    for k, v in [("width", w), ("height", h)]
                ),
                p["id"] + " SVG scale",
            )
            area = 0
            for idx, (el, ring) in enumerate(zip(entities, poly)):
                xy = np.array(el.get_points("xy"))
                svg = np.array([[float(c) for c in s.split(",")] for s in ring.get("points").split()])
                svg[:, 1] = h - svg[:, 1]
                need(np.allclose(xy, svg, atol=2e-5), p["id"] + " SVG/DXF paths")
                x, y = xy.T
                area += (1 if idx == 0 else -1) * abs(float(x @ np.roll(y, -1) - y @ np.roll(x, -1))) / 2
            need(np.isclose(area * t, p["volume"], rtol=0.0201), p["id"] + " cut area")
            pdf = path.with_suffix(".pdf").read_bytes()
            need(pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"), p["id"] + " PDF")
    if all(p["cad"] for p in parts):
        bodies = read_shapes(folder / "assembly.step")
        need(len(bodies) == len(parts) and all(b.isValid() for b in bodies), "STEP solids")
        need(
            np.allclose(
                sorted(b.Volume() for b in bodies),
                sorted(p["volume"] for p in parts),
                atol=0.001,
                rtol=2e-5,
            ),
            "STEP volumes",
        )
    for i in range(1, report["beds"] + 1):
        models = read_shapes(folder / f"plate-{i:02d}.3mf")
        expected = [p for p in parts if p.get("bed") == i]
        need(len(models) == len(expected) and all(m.is_volume for m in models), "3MF bodies")
        need(
            np.allclose(
                sorted(m.volume for m in models), sorted(p["volume"] for p in expected), rtol=0.0201
            ),
            "3MF volumes",
        )
        from defusedxml import ElementTree as xml

        with ZipFile(folder / f"plate-{i:02d}.3mf") as z:
            root = xml.fromstring(z.read("3D/3dmodel.model"), forbid_dtd=True)
            if "embedSettings" in report["settings"]:
                from .plate_config import verify_hints

                verify_hints(
                    z,
                    root,
                    expected,
                    report["settings"]["nozzle"],
                    report["settings"]["embedSettings"],
                    need,
                )
        objects = root.findall(".//{*}object")
        bases = root.findall(".//{*}base")
        colors = [base.attrib["displaycolor"] for base in bases]
        need([o.attrib["name"] for o in objects] == [p["id"] for p in expected], "3MF names")
        need(
            [colors[int(o.attrib["pindex"])] for o in objects]
            == [p.get("plateColor", p["color"]).upper() + "FF" for p in expected],
            "3MF colors",
        )
        limit = report["settings"].get("colorLimit", 0)
        need(not limit or len(set(colors)) <= limit, "3MF color limit")
        need(len({p["material"] for p in expected}) == 1, "3MF mixed materials")
        gap = report.get("gap", 0)
        machine = report.get("machine", {})
        lower = np.array(machine.get("origin", [0, 0]))
        edge = machine.get("margin", gap) + machine.get("reserve", 0)
        clearance = max(gap, machine.get("margin", gap)) + machine.get("reserve", 0)
        spacing = gap + 2 * machine.get("reserve", 0)
        for j, m in enumerate(models):
            xyz = m.bounds - np.r_[lower, 0]
            for x1, y1, x2, y2 in machine.get("exclude", []):
                need(
                    xyz[1, 0] <= x1 - clearance + 0.001
                    or xyz[0, 0] >= x2 + clearance - 0.001
                    or xyz[1, 1] <= y1 - clearance + 0.001
                    or xyz[0, 1] >= y2 + clearance - 0.001,
                    "3MF exclusion area",
                )
            need(
                abs(m.bounds[0, 2]) < 0.001
                and (xyz[0, :2] >= edge - 0.001).all()
                and (xyz[1] <= np.array(report["bed"]) - [edge, edge, 0] + 0.001).all(),
                "3MF bed bounds",
            )
            if report["settings"].get("assembled") and len(models) > 1:
                need(
                    all(p["placement"] == expected[0]["placement"] for p in expected),
                    "3MF common transform",
                )
                continue
            for other in models[:j]:
                overlap = np.minimum(m.bounds[1, :2], other.bounds[1, :2]) - np.maximum(
                    m.bounds[0, :2], other.bounds[0, :2]
                )
                need(min(overlap) <= -spacing + 0.001, "3MF plate spacing")
    ids = report["settings"].get("printIds")
    need(
        {p["id"] for p in parts if p.get("bed")}
        == {p["id"] for p in parts if p["process"] == "print" and (ids is None or p["id"] in ids)},
        "3MF selection",
    )
    scene = trimesh.load_scene(folder / "model.glb")
    need(
        len(scene.geometry) == len(parts)
        and np.allclose(scene.extents * 1000, np.array(report["size"])[[0, 2, 1]], atol=0.005),
        "GLB units",
    )
    return {
        "verified": v.name,
        "parts": len(parts),
        "files": len(report["files"]) + 1,
        "beds": report["beds"],
    }
