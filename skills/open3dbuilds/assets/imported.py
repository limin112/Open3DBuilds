"""Editable starting point for 'init --from-file'. Verify orientation, fits and tooling."""

import json

from open3dbuilds.imports import read_shapes


def build(d):
    info = json.loads(d.input("import.json").read_text(encoding="utf-8"))
    path = d.input(info["file"])
    scale = info["scale"]
    width = info.get("width")
    thickness = info.get("thickness")
    flat = path.suffix in (".svg", ".dxf")
    if width:
        width = d.param("width", width, width / 20, width * 20, label="Outline width")
    if flat:
        thickness = d.param("thickness", thickness, thickness / 20, thickness * 20, label="Thickness")
    if path.suffix != ".svg":
        scale = d.param(
            "scale", scale, scale / 100, scale * 100, step=0.01, unit="×", label="Uniform scale"
        )
    shapes = read_shapes(path, scale=scale, width=width, thickness=thickness / scale if flat else None)
    d.title = "Imported design · " + path.suffix[1:].upper()
    d.summary = "Placed as in the source file. Measure one known dimension first, then check units, material and direction."
    colors = ["#2D7970", "#E78439", "#E5CC96", "#314956", "#639EBC"]
    for i, shape in enumerate(shapes, 1):
        part = f"part{i:03d}"
        d.part(
            part,
            shape,
            label=f"Part {i}",
            color=colors[(i - 1) % len(colors)],
            process="cut" if flat else "print",
            material="Plywood (assumed)" if flat else "PLA (assumed)",
            density=0.65 if flat else 1.24,
        )
    d.notes = [
        "The original file is part of the package. Check license, visible data and content before sharing.",
        "Process, density and orientation are first guesses. Feature history, assembly relations and machine settings were not recovered.",
    ]
    d.step(
        "Compare scale, hole spacing and part count with the object or drawing. Check outline and kerf, and cut a test piece."
        if flat
        else "Check scale and part count. Set orientation and material for each part, and review overhangs, thin walls and bed contact in the slicer."
    )
