"""Minimal single-solid project. All dimensions in mm."""

import cadquery as cq


def build(d):
    d.title = "Rounded tag"
    d.summary = (
        "A blank tag in one piece. The corners stay clear of the hole, and the front has room for text."
    )
    w = d.param("width", 64, 40, 110, label="Length")
    h = d.param("height", 28, 20, 60, label="Width")
    t = d.param("thickness", 3, 1.6, 8, label="Thickness")
    bore = d.param("hole", 5, 2, 10, label="Hole diameter")
    inset = 8
    d.check("Hole edge to end of the plate", inset - bore / 2, minimum=2.4)
    plate = (
        cq.Workplane("XY")
        .box(w, h, t, centered=(True, True, False))
        .edges("|Z")
        .fillet(min(8, h / 2 - 1))
    )
    plate = plate.faces(">Z").workplane().center(-w / 2 + inset, 0).hole(bore)
    plate = plate.faces(">Z or <Z").edges().chamfer(0.38)
    d.part(
        "tag", plate, label="Tag", color="#D56437", note="Lay flat. Check the outline of the hole first."
    )
    d.step("Slice the tag lying flat and check the first layer around the hole and the edge.", "tag")
    d.step("Remove burrs from the hole after cooling and try your ring.", "tag")
