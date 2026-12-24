"""From design.py to shapes on the canvas and files for the workshop."""

import csv
import json
import re
import shutil
import subprocess
import sys
import zipfile

import numpy as np
import pytest
from conftest import CLI, SKILL

cq = pytest.importorskip("cadquery")
trimesh = pytest.importorskip("trimesh")

from open3dbuilds import mesher  # noqa: E402

HEAD = "import cadquery as cq\n\n\ndef build(d):\n    d.title = 'Wall hook'\n"
PLATE = """    t = d.param("wall", 4, 2, 9, label="Plate thickness")
    plate = cq.Workplane("XY").box(40, 60, t, centered=(True, True, False))
    plate = plate.edges("|Z").fillet(6)
    plate = plate.faces(">Z").workplane().pushPoints([(0, 22), (0, -22)]).hole(4.4)
"""
HOOK = """    hook = cq.Workplane("XY").box(10, 12, 30, centered=(True, True, False)).translate((0, 0, {z}))
    hook = hook.edges("|Z").chamfer(1)
    d.part("hook", hook, label="Hook", color="#e8743b")
"""


def plate(extra=""):
    return HEAD + PLATE + extra + '    d.part("plate", plate, label="Plate")\n'


def ops(desk, since=0):
    return [f"{e['part']}:{e['op']}" for e in desk.events("op")][since:]


def test_a_design_grows_operation_by_operation(desk):
    desk.design(plate())
    first = desk("step", "--say", "The plate")
    assert first["ok"] and first["parts"] == {"new": ["plate"]}
    assert first["sizes"]["plate"].startswith("40 × 60 × 4 mm")
    assert ops(desk) == ["plate:box", "plate:fillet", "plate:hole"]

    # A second part: the first one is left alone.
    desk.design(plate() + HOOK.format(z=4))
    second = desk("step")
    assert second["parts"] == {"new": ["hook"], "same": 1} and "overlaps" not in second
    assert ops(desk, 3) == ["hook:box", "hook:chamfer"]

    # One more feature at the end of a part shows only that feature.
    desk.design(
        plate('    plate = plate.faces("<Z").edges("%CIRCLE").chamfer(0.5)\n') + HOOK.format(z=4)
    )
    third = desk("step")
    assert third["parts"] == {"changed": ["plate"], "same": 1} and ops(desk, 5) == ["plate:chamfer"]

    # Nothing new, nothing shown.
    again = desk("step")
    assert again["parts"] == {"same": 2} and len(ops(desk)) == 6 and "warnings" not in again
    # Other code with the same result is worth a word, in case the agent expected a change.
    desk.design((desk.folder / "design.py").read_text(encoding="utf-8") + "    # a comment\n")
    expected = ["No part changed its shape. If you meant to change one, check the code"]
    assert desk("try")["warnings"] == desk("step")["warnings"] == expected
    assert "warnings" not in desk("step")

    desk.design(plate())
    assert desk("step")["parts"] == {"changed": ["plate"], "removed": ["hook"]}
    assert [e["id"] for e in desk.events("part.gone")] == ["hook"]


def test_a_trial_leaves_no_trace(desk):
    desk.design(plate())
    desk("step")
    before = {p: p.read_bytes() for p in desk.folder.rglob("*") if p.is_file()}

    desk.design(plate() + HOOK.format(z=2))
    before[desk.folder / "design.py"] = (desk.folder / "design.py").read_bytes()
    answer = desk("try", "--set", "wall=5")
    assert answer["ok"] and answer["parts"] == {"new": ["hook"], "changed": ["plate"]}
    assert answer["sizes"]["plate"].startswith("40 × 60 × 5 mm")
    (overlap,) = answer["overlaps"]
    assert overlap["mm3"] == pytest.approx(10 * 12 * 3 - 3 * 4 * 0.5, abs=0.5) and "mesh" not in overlap

    desk.design(plate("    plate = plate.edges('|Z').fillet(50)\n"))
    before[desk.folder / "design.py"] = (desk.folder / "design.py").read_bytes()
    assert desk("try", fails=True)["error"]["line"] == 10
    assert {p: p.read_bytes() for p in desk.folder.rglob("*") if p.is_file()} == before


def test_the_limits_of_all_parameters_can_be_tried(desk):
    desk.design(
        plate()
        + "    r = d.param('round', 2, 1, 40, label='Rounding')\n"
        + "    hook = cq.Workplane(origin=(0, 0, 6)).box(30, 20, 4).edges('|Z').fillet(r)\n"
        + "    d.part('hook', hook)\n    d.check('Wall', t, minimum=2.5)\n"
    )
    limits = desk("try", "--limits")["limits"]
    assert limits["tried"] == 4 and "warned" not in limits
    assert [f["set"] for f in limits["failed"]] == ["wall=2", "wall=9", "round=40"]
    low, high, broken = limits["failed"]
    assert low["checks"][0]["label"] == "Wall" and "error" not in low
    assert {high["overlaps"][0]["a"], high["overlaps"][0]["b"]} == {"plate", "hook"}
    assert broken["error"]["code"] == "radius" and broken["error"]["line"] == 12

    desk.design(
        HEAD + "    x = d.param('long', 100, 50, 600)\n    d.part('bar', cq.Workplane().box(x, 20, 4))\n"
    )
    limits = desk("try", "--set", "long=60", "--limits")
    assert "pinned" not in limits, "nobody set this value, it was only tried"
    assert limits["limits"]["failed"] == [] and limits["limits"]["warned"][0]["set"] == "long=600"


def test_a_surface_with_gaps_is_an_error(desk):
    """The build refuses it, and until then its overlaps would go unnoticed."""
    bow = "cq.Workplane().polyline([(0, 0), (20, 0), (0, 10), (20, 10)]).close().extrude(4)"
    desk.design(HEAD + f"    d.part('block', cq.Workplane().box(9, 9, 9))\n    d.part('bow', {bow})\n")
    for command in ("try", "step"):
        answer = desk(command, fails=True)
        assert (answer["error"]["code"], answer["error"]["line"]) == ("open", 7), command
        assert "bow: the surface of this part is not closed" in answer["error"]["message"]
        assert answer["parts"] == {"new": ["block"]}


def test_a_step_names_what_would_stop_the_build(desk):
    wheel = "    d.part('wheel', cq.Workplane().cylinder(4, 10))\n"
    desk.design(HEAD + wheel + "    d.drive('Turn', 90, loop=True)\n    d.move('wheel', degrees=90)\n")
    (warning,) = desk("step")["warnings"]
    assert warning.startswith("build would stop here: wheel: a loop has to end where it began")
    assert "ends at 90°" in desk("build", fails=True)
    desk.design(HEAD + wheel + "    d.step('Put the lid on.', 'lid')\n")
    assert "build would stop here: Unknown part in step: lid" in desk("step")["warnings"]


def test_a_collapsed_triangle_does_not_stop_the_build(monkeypatch, tmp_path):
    """Where two faces almost meet, corners of a triangle can fall together."""
    from open3dbuilds import geometry, mesher
    from open3dbuilds.design import Design

    real = mesher.triangles

    def triangles(*args):
        corners, patch = real(*args)
        thin = corners[:1].copy()
        thin[0, 1] = thin[0, 0]
        return np.concatenate((corners, thin)), np.append(patch, 0)

    monkeypatch.setattr(mesher, "triangles", triangles)
    d = Design(tmp_path, {})
    d.part("box", cq.Workplane().box(9, 9, 9))
    geometry.prepare(d)
    assert d.parts["box"].mesh.is_watertight and d.parts["box"].mesh.volume == pytest.approx(729)


def test_a_failed_chamfer_names_the_sliver(desk):
    desk.design(
        HEAD
        + "    notch = cq.Workplane().box(10, 4, 20).translate((14.8, -8, 0))\n"
        + "    body = cq.Workplane().box(40, 20, 10).cut(notch)\n"
        + "    d.part('body', body.faces('>Z').edges().chamfer(1))\n"
    )
    error = desk("step", fails=True)["error"]
    assert error["code"] == "radius" and error["edges"][0] == {"length": 0.2, "center": [19.9, -10, 5]}
    assert "only 0.2 mm long" in error["hint"]


def test_every_shape_on_the_canvas_is_a_closed_solid(desk):
    desk.design(plate() + HOOK.format(z=4))
    desk("step")
    done = {e["id"]: e for e in desk.events("part") if e["status"] == "done"}
    for event in desk.events("op"):
        shown = mesher.unpack((desk.live.meshes / f"{event['mesh']}.bin").read_bytes())
        mesh = trimesh.Trimesh(shown.points, shown.faces, process=True, merge_norm=True)
        assert mesh.is_watertight and mesh.volume > 0, event
        if event["i"] == event["of"]:
            assert np.isclose(mesh.volume, done[event["part"]]["volume"], rtol=0.01)
    plate_ops = [e for e in desk.events("op") if e["part"] == "plate"]
    assert plate_ops[1]["info"] == {"r": 6.0} or plate_ops[1]["info"]["n"] == 4
    assert plate_ops[2]["info"]["d"] == 4.4 and plate_ops[2]["info"]["n"] == 2


def test_watching_does_not_change_what_a_design_measures(desk):
    """The canvas needs a mesh of every solid. The kernel must not see it."""
    measure = "    size = plate.val().BoundingBox()\n    d.check('Length', size.ylen, minimum=0)\n"
    disc = "    plate = plate.union(cq.Workplane().circle(38).extrude(4))\n"
    values = []
    for watched in (False, True):
        if watched:
            desk("open", "--no-browser")
        desk.design(plate(disc) + measure)
        desk("build")
        files = sorted((desk.folder / "versions").iterdir())[-1] / "files"
        report = json.loads((files / "report.json").read_text(encoding="utf-8"))
        values.append(report["checks"][0]["value"])
    assert values[0] == values[1] == pytest.approx(76, abs=1e-6)


@pytest.mark.parametrize(
    ("change", "after", "text"),
    [
        ("    plate = plate.edges('|Z').fillet(50)\n", 0, "radius is too large"),
        ("    plate = plate.nothing()\n", 0, "nothing"),
        ("    plate = (plate\n", 0, "never closed"),
        ("    d.param('wall', 1, 0, 2)\n", 0, "Duplicate parameter"),
        # The loose piece is noticed where the part is registered, one line further down.
        ("    plate = plate.union(cq.Workplane().box(1, 1, 1).translate((99, 0, 0)))\n", 1, "loose"),
    ],
)
def test_errors_point_to_the_line(desk, change, after, text):
    line = (HEAD + PLATE + change).count("\n") + after
    desk.design(plate(change))
    error = desk("step", fails=True)["error"]
    assert error["line"] == line and text in error["message"] + error.get("hint", ""), error
    (end,) = desk.events("run.end")
    assert end["error"]["line"] == line


def test_parts_before_an_error_stay_visible(desk):
    desk.design(plate() + HOOK.format(z=4))
    desk("step")
    desk.design(plate() + "    raise RuntimeError('unfinished')\n")
    answer = desk("step", fails=True)
    assert answer["error"]["message"] == "unfinished" and answer["parts"] == {"same": 1}
    assert not desk.events("part.gone"), "the hook was not reached, which is not the same as removed"


def test_overlapping_parts_are_found_and_located(desk):
    desk.design(plate() + HOOK.format(z=1))
    answer = desk("step")
    (clash,) = answer["overlaps"]
    assert {clash["a"], clash["b"]} == {"plate", "hook"}
    assert clash["mm3"] == pytest.approx(12 * 10 * 3 - 4 * 0.5 * 3, rel=0.02)
    assert clash["center"] == pytest.approx([0, 0, 2.5], abs=0.05)
    assert desk.events("checks")[-1]["overlaps"][0]["mesh"]
    assert "hook" in desk("build", fails=True), "a build refuses what the canvas shows in red"
    assert not (desk.folder / "versions/v001").exists()


def test_parameters_set_by_hand_win(desk):
    desk.design(plate())
    assert "pinned" not in desk("step")
    assert desk("step", "--set", "wall=6")["pinned"] == {"wall": 6.0}
    assert desk("step")["parts"] == {"same": 1}, "the value stays"
    desk.design(plate().replace('"wall", 4', '"wall", 5'))
    assert desk("step")["parts"] == {"same": 1}, "a new default does not override it"
    assert "pinned" not in desk("step", "--set", "wall=5")
    desk.design(plate().replace('"wall", 4', '"wall", 3'))
    assert "× 3 mm" in desk("step")["sizes"]["plate"], "without a value set by hand the code decides"
    assert "outside 2 – 9 mm" in desk("step", "--set", "wall=20", fails=True)["error"]["message"]
    assert "Unknown parameter" in desk("step", "--set", "wal=3", fails=True)["error"]["message"]
    assert "pinned" not in desk("step"), "a refused value leaves no trace"
    desk("step", "--set", "wall=6")
    assert desk("build")["pinned"] == {"wall": 6.0}, "a build says which values it used"


def test_failed_checks_show_in_a_step_and_stop_a_build(desk):
    desk.design(plate() + "    d.check('Wall', t, minimum=5)\n")
    answer = desk("step")
    assert answer["ok"] and answer["checks"]["failed"] == [
        {"label": "Wall", "value": 4.0, "min": 5, "unit": "mm"}
    ]
    assert "Wall = 4 mm, expected ≥ 5" in desk("build", fails=True)
    assert desk.events("release") == []


def test_printing_problems_show_early(desk):
    desk.design(
        HEAD
        + "    d.part('ball', cq.Workplane().sphere(9))\n    d.part('long', cq.Workplane().box(900, 20, 5))\n"
    )
    ball, long = desk("step")["warnings"]
    assert "ball: no flat side" in ball and "long: 900 × 20 × 5 mm does not fit" in long


def test_only_real_overhangs_get_a_hint(desk):
    lid = "cq.Workplane().box(60, 40, 4).faces('>Z').shell(-1.2)"
    block = "cq.Workplane().box(60, 40, 9)"
    desk.design(
        HEAD
        + f"    d.part('cap', {lid}, print_rot=(180, 0, 0))\n"
        + f"    d.part('cup', {lid})\n"
        + f"    d.part('chamfered', {block}.edges('<Z').chamfer(1))\n"
        + f"    d.part('rounded', {block}.edges('<Z').fillet(1))\n"
        + f"    d.part('sloped', {block}.faces('<Z').workplane().rect(30, 20).cutBlind(-3, taper=40))\n"
        + f"    d.part('drilled', {block}.faces('>X').workplane().hole(6))\n"
        + f"    d.part('window', {block}.cut(cq.Workplane().box(60, 9.5, 5)))\n"
        + f"    d.part('opening', {block}.cut(cq.Workplane().box(60, 14, 5)))\n"
        + f"    d.part('bored', {block}.faces('<Z').workplane().cboreHole(5, 11, 4))\n"
        + f"    d.part('lip', {block}.faces('>Z').workplane().rect(61.6, 41.6).extrude(3))\n"
        + f"    d.part('ledge', {block}.faces('>Z').workplane().rect(66, 40).extrude(3))\n"
    )
    found = dict(w.split(": ", 1) for w in desk("step")["warnings"])
    assert re.fullmatch(r"21\d\d mm² hang free from 2\.8 mm above the bed, .*", found["cap"]), found
    assert found["sloped"].startswith("374 mm² hang free from 3.0 mm"), "only the flat top of the recess"
    # A short bridge holds by itself. The ring of a counterbore and a ledge have nothing to hold on to.
    assert set(found) == {"cap", "sloped", "opening", "bored", "ledge"}


def test_bought_parts_are_not_plastic(desk):
    desk.design(
        plate()
        + "    d.part('screw', cq.Workplane(origin=(12, 0, 4)).circle(2).extrude(9), process='buy')\n"
        + "    d.part('nut', cq.Workplane(origin=(12, 0, 20)).circle(4).extrude(3), process='buy',"
        + " material='Steel', density=7.85)\n"
    )
    desk("step")
    desk("build")
    files = desk.folder / "versions/v001/files"
    make, table = ((files / name).read_text(encoding="utf-8-sig") for name in ("make.md", "bom.csv"))
    assert (
        "(`screw`) × 1 · buy · 4 × 4 × 9 mm" in make
        and "(`nut`) × 1 · buy · Steel · 8 × 8 × 3 mm" in make
    )
    rows = {row.split(",")[0]: row.split(",") for row in table.splitlines()}
    assert rows["screw"][6] == "" and float(rows["nut"][6]) == pytest.approx(1.18, abs=0.02)
    assert rows["plate"][4] == "PLA" and rows["screw"][4] == "", rows


def test_publish_and_verify(desk):
    desk.design(
        plate() + HOOK.format(z=4) + "    d.step('Glue the hook to the plate.', 'hook', 'plate')\n"
    )
    desk("step")
    shown = len(ops(desk))
    built = desk("build", "--printer", "p1s")
    assert (built["version"], built["parts"], built["plates"]) == ("v001", 2, 1)
    assert len(ops(desk)) == shown, "publishing does not play the growth again"
    (release,) = desk.events("release")
    assert release["machine"]["id"] == "p1s" and "plate-01.3mf" in release["files"]
    assert desk("verify")["verified"] == "v001"

    files = desk.folder / "versions/v001/files"
    for name in (
        "assembly.step",
        "model.glb",
        "parts/plate.stl",
        "parts/plate.step",
        "source/design.py",
    ):
        assert (files / name).stat().st_size > 100, name
    rows = list(csv.reader((files / "bom.csv").open(encoding="utf-8-sig")))
    assert rows[0][1] == "Part" and [r[0] for r in rows[1:]] == ["plate", "hook"]
    text = (files / "make.md").read_text(encoding="utf-8")
    assert "1. Glue the hook to the plate." in text and not re.search("[\u3400-\u9fff]", text)

    scene = trimesh.load_scene(files / "plate-01.3mf")
    report = json.loads((files / "report.json").read_text(encoding="utf-8"))
    edge, bed = report["machine"]["margin"], np.array(report["machine"]["bed"])
    assert set(scene.geometry) == {"plate", "hook"}
    for mesh in scene.geometry.values():
        low, high = mesh.bounds
        assert mesh.is_volume and abs(low[2]) < 1e-3
        assert (low[:2] >= edge - 1e-3).all() and (high[:2] <= bed[:2] - edge + 1e-3).all()

    # Any change to a published file is noticed.
    part = files / "parts/hook.stl"
    part.write_bytes(part.read_bytes()[:-50] + b"\0" * 50)
    assert "Verification failed" in desk("verify", fails=True)


def test_every_version_brings_its_plates(desk):
    """The canvas forgets them when a part changes, even if the next version arranges them the same way."""
    desk.design(plate())
    desk("step")
    desk("build")
    desk.design(plate("    d.check('Always fine', 1, minimum=0)\n"))
    desk("step")
    desk("build")
    first, second = desk.events("plates")
    assert first["parts"] == second["parts"]


def test_versions_can_be_restored(desk, tmp_path):
    desk.design(plate())
    desk("open", "--no-browser")
    desk("build")
    desk("build", "--set", "wall=8")
    assert [v["version"] for v in desk("history")] == ["v001", "v002"]
    assert desk("restore", "v001")["version"] == "v003"
    assert json.loads((desk.folder / "settings.json").read_text())["params"]["wall"] == 4
    assert [e["kind"] for e in desk.events("run.start")] == ["build", "build", "restore"]
    copy = tmp_path / "branch"
    desk("restore", "v002", "--to", copy)
    assert json.loads((copy / "settings.json").read_text())["params"]["wall"] == 8


def test_a_killed_build_leaves_nothing_behind(desk):
    import subprocess
    import sys

    desk.design(plate())
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    versions = desk.folder / "versions"
    (versions / ".stage-old").mkdir(parents=True)
    (versions / ".building").write_text(str(gone.pid))
    assert desk("build")["version"] == "v001"
    assert sorted(p.name for p in versions.iterdir()) == ["v001"]


def test_collisions_on_the_way_are_found(desk):
    slider = HEAD + (
        "    rail = cq.Workplane().box(60, 10, 4)\n"
        "    stop = cq.Workplane().box(4, 10, 14).translate((20, 0, 9))\n"
        "    d.part('rail', rail.union(stop))\n"
        "    d.part('car', cq.Workplane().box(10, 8, 8).translate((-20, 0, 6.05)))\n"
        "    d.drive('Travel', {travel}, unit='mm', samples=17)\n"
        "    d.move('car', slide=({travel}, 0, 0))\n"
    )
    desk.design(slider.format(travel=30))
    desk("open", "--no-browser")
    assert desk("build")["interference"]["maxOverlap"] == 0
    desk.design(slider.format(travel=40))
    assert "overlaps" not in desk("step"), "at rest everything is fine"
    assert "car" in desk("build", fails=True)
    (clash,) = desk.events("checks")[-1]["overlaps"]
    assert 0 < clash["at"] <= 1 and clash["center"][0] == pytest.approx(18, abs=1.5)


@pytest.mark.parametrize("name", sorted(p.stem for p in (SKILL / "assets/examples").glob("*.py")))
def test_examples(desk, name):
    text = (SKILL / f"assets/examples/{name}.py").read_text(encoding="utf-8")
    if ".stress(" in text:
        pytest.importorskip("gmsh")
    desk("init", "--example", name)
    first = desk("step")
    assert first["ok"] and "overlaps" not in first and not first["checks"]["failed"]
    assert list(desk("step")["parts"]) == ["same"], "the same code gives the same shapes"
    built = desk("build")
    assert built["interference"]["maxOverlap"] <= 0.05 and desk("verify")["parts"] == built["parts"]
    make = (desk.folder / "versions/v001/files/make.md").read_text(encoding="utf-8")
    assert not re.search("[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]", make)


def test_a_chinese_design_gets_chinese_documents(desk):
    desk.design(plate().replace("Wall hook", "挂钩").replace("'Plate'", "'底板'"))
    desk("step")
    assert desk.events("design")[0]["lang"] == "zh"
    desk("build")
    files = desk.folder / "versions/v001/files"
    make = (files / "make.md").read_text(encoding="utf-8")
    assert "## 打印准备" in make and "## 检查记录" in make
    assert "## 制作与装配" not in make, "a chapter without content is left out"
    assert '<html lang="zh-CN"' in (desk.folder / "index.html").read_text(encoding="utf-8")[:200]


@pytest.mark.parametrize("kind", ["step", "stl", "3mf", "svg", "dxf"])
def test_existing_files_can_be_a_start(desk, tmp_path, kind):
    body = cq.Workplane().box(30, 20, 5).faces(">Z").workplane().hole(6)
    file = tmp_path / f"given.{kind}"
    options = []
    if kind == "svg":
        file.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 30 20"><path fill-rule="evenodd" '
            'd="M0 0H30V20H0Z M12 7H18V13H12Z"/></svg>'
        )
        options = ["--width", 30, "--thickness", 3]
    elif kind == "dxf":
        cq.exporters.exportDXF(
            cq.Workplane().rect(30, 20).circle(3).extrude(1).faces(">Z").wires(), str(file)
        )
        options = ["--thickness", 3]
    elif kind == "3mf":
        cq.exporters.export(body, str(tmp_path / "given.stl"))
        trimesh.load_mesh(tmp_path / "given.stl").export(file)
    else:
        cq.exporters.export(body, str(file))
    desk("open", "--no-browser")
    desk("init", "--from-file", file, *options)
    answer = desk("step")
    assert next(iter(answer["sizes"].values())).startswith("30 × 20 × " + ("3" if options else "5"))
    desk("build")
    assert desk("verify")["parts"] == 1


def test_a_file_can_be_measured(desk, tmp_path):
    """Everything a change needs to know, without a script of one's own."""
    body = "cq.Workplane().box(60, 40, 10).edges('|Z').fillet(5)"
    desk.design(
        HEAD
        + f"    body = {body}.faces('>Z').workplane().center(20, 5).cboreHole(4.5, 8, 4)\n"
        + "    body = body.faces('>Z').workplane(origin=(-15, 0, 0)).circle(3).extrude(6)\n"
        + "    d.part('plate', body.edges('<Z').chamfer(0.5))\n"
    )
    desk("build")
    done = subprocess.run(
        [sys.executable, str(CLI), "inspect", str(desk.folder / "versions/v001/files/assembly.step")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=desk.env,
        check=True,
    )
    (part,) = json.loads(done.stdout)
    assert part["holes"] == [
        "diameter 4.5 mm, (20, 5, -4.5) to (20, 5, 1)",
        "diameter 8 mm, (20, 5, 1) to (20, 5, 5)",
    ]
    assert part["cylinders"] == ["diameter 6 mm, (-15, 0, 5) to (-15, 0, 11)"]
    assert len(part["rounded"]) == 4
    assert part["rounded"][0] == "radius 5 mm, 90° outer, center line (-25, -15, -4.5) to (-25, -15, 5)"
    assert part["flat"] == {
        "-x": "-30",
        "+x": "30",
        "-y": "-20",
        "+y": "20",
        "-z": "-5",
        "+z": "1, 5, 11",
    }


def test_the_printer_table():
    table = json.loads((SKILL / "assets/printers.json").read_text(encoding="utf-8"))
    machines = table["machines"]
    assert len(machines) >= 20
    for key, machine in machines.items():
        assert re.fullmatch(r"[a-z0-9-]+", key) and machine["source"].startswith("https://"), key
        assert len(machine["bed"]) == 3 and all(100 <= v <= 1000 for v in machine["bed"]), key


def test_find_a_printer(desk):
    def printers(*rest):
        command = [sys.executable, str(CLI), "printers", *rest]
        done = subprocess.run(command, capture_output=True, encoding="utf-8", env=desk.env, check=True)
        return json.loads(done.stdout)

    assert printers("a1 mini") == {"a1-mini": "Bambu Lab A1 mini · 180 × 180 × 180 mm"}
    assert "p1s" in printers("--groups")["bambu-256"] and len(printers()) > 25
    assert printers("a1-mini", "--full")["a1-mini"]["source"].startswith("https://")


def test_a_project_can_check_other_printers(desk):
    desk.design(plate())
    desk("build")
    answer = desk("check-printers")
    assert answer["fit"] == answer["checked"] > 0
    assert {"p1s", "a1-mini"} <= {row["id"] for row in answer["results"]}


def test_the_kit_is_complete(desk, tmp_path):
    """Everything needed to continue somewhere else travels in kit.zip."""
    desk.design(plate())
    desk("build")
    with zipfile.ZipFile(desk.folder / "kit.zip") as kit:
        kit.extractall(tmp_path / "kit")
    shutil.copytree(tmp_path / "kit/source", tmp_path / "again")
    desk.folder = tmp_path / "again"
    assert desk("build")["version"] == "v001"
