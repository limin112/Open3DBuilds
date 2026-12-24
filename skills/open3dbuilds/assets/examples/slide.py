"""Sliding lid with a retained upper lip, recessed grips and two removable cups."""

import cadquery as cq


def rounded(w, h, t, z, r, x=0, y=0):
    return (
        cq.Workplane("XY", origin=(x, y, z))
        .box(w, h, t, centered=(True, True, False))
        .edges("|Z")
        .fillet(r)
    )


def build(d):
    d.title = "Slide-lid organizer"
    d.summary = "The lid slides out along the long side. Two inner trays lift out whole and keep small things apart."
    w = d.param("length", 124, 84, 194, label="Box length", step=1)
    h = d.param("width", 76, 56, 140, label="Box width", step=1)
    H = d.param("height", 34, 23, 65, label="Total height", step=1)
    gap = d.param("gap", 0.35, 0.18, 0.7, label="Rail gap per side", step=0.05)
    t = d.param("lid", 2.6, 2, 4, label="Lid thickness", step=0.2)
    d.view = [0.8, -1.55, 1.25]
    z = H - 1.8 - t - gap
    body = rounded(w, h, H, 0, 8).edges("<Z").fillet(1.25)
    cavity = rounded(w - 10, h - 10, H, 2.6, 4.6)
    body = body.cut(cavity)
    lid_left = -w / 2 + 3.2
    lid_right = w / 2 - 0.8
    slot_right = w / 2 + 10
    slot_left = lid_left - gap
    channel = rounded(
        slot_right - slot_left,
        h - 5.6 + 2 * gap,
        t + 2 * gap,
        z - gap,
        5.6 + gap,
        (slot_right + slot_left) / 2,
    )
    # Open the upper lip at the exit, while retaining the two long guides.
    exit_cut = cq.Workplane("XY", origin=(w / 2 - 5.25, 0, z - gap)).box(
        12, h - 10, t + 4, centered=(False, True, False)
    )
    # A matching pair of sloped shoulders keeps an unbroken path under the lip.
    # At 45 degrees, required slope offset is sqrt(2) times normal clearance.
    capture = 1.5
    taper = capture + gap
    channel = channel.edges(">Z").chamfer(taper)
    opening = rounded(
        slot_right - slot_left - 2 * taper,
        h - 5.6 - 2 * capture,
        4,
        z + t + gap - 0.1,
        5.6 - capture,
        (slot_right + slot_left) / 2,
    )
    body = body.cut(channel).cut(opening).cut(exit_cut)
    d.part(
        "shell",
        body,
        label="Box with rails",
        color="#295E59",
        explode=(0, 0, -24),
        note="Opening up. Check that the 45° rail slopes connect layer by layer, and leave no support in the grooves.",
    )
    lid = rounded(lid_right - lid_left, h - 5.6, t, z, 5.6, (lid_left + lid_right) / 2)
    bevel = capture + (2**0.5 - 1) * gap
    lid = lid.edges(">Z").chamfer(bevel).edges("<Z").chamfer(0.16)
    # Recessed transverse grip grooves, with a through finger slot as a pull.
    for j in range(5):
        groove = (
            cq.Workplane("XY", origin=(w / 2 - 20 - 3.2 * j, 0, z + t - 0.75))
            .slot2D(h * 0.48, 1.6, 90)
            .extrude(2)
        )
        lid = lid.cut(groove)
    hole = cq.Workplane("XY", origin=(w / 2 - 10, 0, z - 1)).slot2D(h * 0.42, 9, 90).extrude(t + 2)
    lid = lid.cut(hole)
    d.part(
        "lid",
        lid,
        label="Lid with finger grip",
        color="#F4DFB8",
        explode=(23, 0, 42),
        note="Textured side up. Check that the edges do not warp.",
    )
    inner = (w - 10 - 3 * 0.7) / 2
    ht = z - gap - 2.6 - 1
    for i, col in enumerate(("#E26B38", "#85B6A4")):
        side = -1 if i == 0 else 1
        x = side * (inner + 0.7) / 2
        cup = rounded(inner, h - 11.4, ht, 2.6, 4.1, x)
        cup = cup.cut(rounded(inner - 3.6, h - 15, ht, 4.4, 2.3, x))
        notch = cq.Workplane("XZ", origin=(x, 0, 2.6 + ht + 1.6)).circle(7.5).extrude(h, both=True)
        cup = cup.cut(notch)
        d.part(
            "cup" + str(i),
            cup,
            label=("Left tray", "Right tray")[i],
            color=col,
            explode=(side * 19, 0, 10),
        )
    for key in ("shell", "lid", "cup0", "cup1"):
        d.print_setup(key, walls=3, infill=18, layer=0.2)
    d.clearance("shell", "lid", gap - 0.01, label="Shortest distance, lid to rails")
    d.clearance("lid", "cup0", 0.7, label="Shortest distance, lid to left tray")
    d.clearance("lid", "cup1", 0.7, label="Shortest distance, lid to right tray")
    d.check("Height left in the groove", 2 * gap, minimum=0.35)
    d.check("Overlap of the upper lip per side", capture, minimum=1.5)
    d.check("Straight part of the lid edge", t - bevel - 0.16, minimum=0.04)
    d.check("Tray to lid underside", z - 2.6 - ht, minimum=0.7)
    d.check("Gap around the trays", (h - 10 - (h - 11.4)) / 2, minimum=0.45)
    d.check("Outer rail wall", 2.8 - gap, minimum=1.8)
    d.drive("Pull-out distance", w * 0.72, unit="mm", seconds=3.5, samples=13)
    d.move("lid", slide=(w * 0.72, 0, 0))
    pull = d.scenario(
        "Take out the trays",
        seconds=6,
        samples=25,
        description="Pull the lid all the way out, then lift both trays one after the other. Play it backwards to check the assembly order.",
    )
    pull.track("lid", [(0, 0, 0, 0, 0), (0.5, 0, w + 6, 0, 0), (1, 0, w + 6, 0, 0)])
    pull.track(
        "cup0", [(0, 0, 0, 0, 0), (0.5, 0, 0, 0, 0), (0.75, 0, 0, 0, H + 12), (1, 0, 0, 0, H + 12)]
    )
    pull.track("cup1", [(0, 0, 0, 0, 0), (0.75, 0, 0, 0, 0), (1, 0, 0, 0, H + 12)])
    d.notes = [
        "The lid is modeled in the middle of its groove and rests on the lower rail in reality. It comes out completely and has no end stop.",
        "Print about 20 mm of rail and lid edge first. Adjust the gap for shrinkage, first layer spread and the feel of the slide.",
    ]
    d.step(
        "Slice all parts lying flat. Check the overhang under the upper rail and the flatness of the lid first.",
        "shell",
        "lid",
    )
    d.step(
        "Clean the grooves, turn the finger slots of both trays to the front and back, and put them in.",
        "cup0",
        "cup1",
    )
    d.step(
        "Keep the finger grip at the right and push the other end in from right to left. Slide the full length and check that the lid does not touch the trays.",
        "lid",
        "shell",
    )
