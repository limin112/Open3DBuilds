"""Low-cost, single-filament radial-fit and sliding-rail trial. Dimensions in mm."""

import cadquery as cq


def box(x, y, z, w, h, t):
    return cq.Workplane("XY", origin=(x, y, z)).box(w, h, t, centered=(True, True, False))


def build(d):
    d.title = "Fit test · bores and slides"
    d.summary = "A test plate, a round pin and a sliding tongue. Position 1 is at the notched end, and gaps grow towards the other end. Print it on your machine with your material first."
    d.view = [0.27, -1.25, 1.5]
    color = "#267D79"
    # A small edge scallop indicates the narrow end even when the piece is flipped.
    base = box(0, 0, 0, 68, 30, 2.6).edges("|Z").fillet(2)
    base = base.cut(cq.Workplane("XY", origin=(-34, 6, -1)).circle(2.2).extrude(5))
    holes = (0.15, 0.20, 0.28, 0.35, 0.45)
    slides = (0.20, 0.25, 0.35, 0.45, 0.55)
    for i, (radial, gap) in enumerate(zip(holes, slides, strict=True)):
        x = 12.5 * (i - 2)
        base = base.cut(cq.Workplane("XY", origin=(x, 7.5, -1)).circle(3 + radial).extrude(5))
        # A 6 x 2.6 tongue rides in a pair of captured, open-ended guides.
        clear = 2.6 + 2 * gap
        for side in (-1, 1):
            inside = 3 + gap
            # Same 45-degree retaining lips as the sliding-lid project.
            roof = 2.6 + clear
            profile = [
                (inside, 2.6),
                (5.8, 2.6),
                (5.8, roof + 1.6),
                (1.5, roof + 1.6),
                (1.5, roof),
                (inside, roof - 1.5 - gap),
            ]
            rail = (
                cq.Workplane("XZ", origin=(x, -2, 0))
                .polyline([(side * u, v) for u, v in profile])
                .close()
                .extrude(13)
            )
            base = base.union(rail)
    pin = cq.Workplane("XY", origin=(-23, -28, 0)).circle(6).extrude(2.4)
    pin = pin.union(cq.Workplane("XY", origin=(-23, -28, 2.4)).circle(3).extrude(8))
    pin = pin.faces(">Z").edges().chamfer(0.35)
    key = box(10, -28, 0, 30, 6, 2.6).edges(">Z").chamfer(1.5 + (2**0.5 - 1) * 0.35)
    key = key.union(box(27, -28, 0, 9, 12, 2.6).edges("|Z").fillet(2))
    key = key.edges("<Z").chamfer(0.16)
    d.part(
        "gauge",
        base,
        label="Five-step test plate",
        color=color,
        note="Holes and rails face up. The half-round notch on the left marks the tightest end. Check the 45° slopes and leave no support in the rails.",
    )
    d.part(
        "pin",
        pin,
        label="6 mm gauge pin",
        color=color,
        note="Head on the bed. After cooling, try the holes from loose to tight and never force the pin.",
    )
    d.part(
        "tongue",
        key,
        label="6 × 2.6 mm tongue",
        color=color,
        note="Wide side down, slopes up. Slide the narrow end into the openings on the long edge.",
    )
    for k in ("gauge", "pin", "tongue"):
        d.print_setup(k, walls=3, infill=20, layer=0.2)
    d.check("Thinnest rail wall", 5.8 - (3 + max(slides)), minimum=2)
    d.check("Narrowest hole edge", 7.5 - 3 - max(holes), minimum=3)
    d.step(
        "Print all three parts on one plate at full size with the machine, nozzle and filament you will use. Check the paths under the rail lips and the first layer. Remove after cooling.",
        "gauge",
        "pin",
        "tongue",
    )
    d.step(
        "Notch to the left, rails towards you. From left to right the bores leave 0.15, 0.20, 0.28, 0.35 and 0.45 mm on each side. Try the pin from right to left and note the smallest gap that still turns freely.",
        "gauge",
        "pin",
    )
    d.step(
        "The rails leave 0.20, 0.25, 0.35, 0.45 and 0.55 mm on each side. Try the tongue from right to left and note the step that still slides freely after ten strokes. Layer rounding can make neighbouring steps feel alike.",
        "gauge",
        "tongue",
    )
    d.step(
        "Use these gaps as a starting point for new designs. Long rails, gear teeth and press fits need their own test. If everything sticks, check first layer spread, over-extrusion and leftover support.",
        "gauge",
    )
