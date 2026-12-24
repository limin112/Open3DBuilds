"""A test coupon with a rounded slot. Illustrative material values only."""

import cadquery as cq


def build(d):
    d.title = "Flexure · slotted test strip"
    d.summary = "Change thickness, slot length and end load, and compare deflection with stress. The left end is fully fixed, the right end carries an even downward load."
    L = d.param("length", 84, 60, 120, label="Free length", step=1)
    W = d.param("width", 24, 20, 38, label="Strip width", step=1)
    h = d.param("thickness", 5, 3, 9, label="Thickness", step=0.25)
    slot = d.param("slot", 36, 16, 63, label="Slot length", step=1)
    load = d.param("force", 3, 0.5, 8, label="Total end load", unit="N", step=0.5)
    young = d.param("young", 2400, 1200, 4200, label="Assumed elastic modulus", unit="MPa", step=50)
    d.view = [0.45, -1.45, 1.45]
    d.check("Length left beside the slot", (L - slot) / 2, minimum=7)
    d.check("Width on each side of the slot", (W - 10) / 2, minimum=4)
    beam = cq.Workplane("XY").box(L, W, h, centered=(True, True, False))
    beam = beam.faces(">Z").workplane().slot2D(slot, 10).cutThruAll()
    beam = beam.edges("|Z and >X").fillet(4)
    d.part(
        "spring",
        beam,
        label="Slotted cantilever strip",
        color="#147F85",
        note="Lay flat. Note the material direction, the dimensions and the measured loads.",
    )
    d.stress(
        "spring",
        fixed="-x",
        loaded="+x",
        force=(0, 0, -load),
        young=young,
        poisson=0.33,
        size=3.4,
        label="Cantilever bending",
    )
    d.notes = [
        "Material values are assumptions for the demo, not a specific grade or print direction. The model covers the free length only and replaces the clamp with a fixed left face.",
        "A real test needs extra length for the clamp and a new check of the free length. Do not derive a rated load from this.",
    ]
    d.step(
        "Check toolpath direction, layer height and infill in the slicer, and note the measured dimensions of the strip.",
        "spring",
    )
    d.step(
        "Look at the fixed end and the loaded face first. Load a strip with clamping length step by step, compare the trend, and unload at once if anything looks wrong.",
        "spring",
    )
