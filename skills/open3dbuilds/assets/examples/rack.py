"""A dry-assembled divider made of four half-slotted sheet parts."""

import cadquery as cq


def build(d):
    d.title = "Interlocking divider rack"
    d.summary = (
        "Four slotted boards slide into each other and divide a desk or drawer. The bottom is open."
    )
    L = d.param("length", 168, 120, 380, label="Long board length", step=1)
    W = d.param("width", 112, 88, 240, label="Short board length", step=1)
    H = d.param("height", 58, 44, 100, label="Height", step=1)
    t = d.param("thickness", 4, 2, 8, label="Measured board thickness", step=0.1)
    g = d.param("gap", 0.25, 0.08, 0.8, label="Slot allowance", step=0.05)
    d.view = [0.92, -1.5, 1.04]
    slot = t + g
    z = H / 2
    a = L * 0.30
    b = W * 0.29
    for i, s in enumerate((-1, 1)):
        rail = (
            cq.Workplane("XZ", origin=(0, s * b + t / 2, 0))
            .center(0, H / 2)
            .rect(L, H)
            .extrude(t)
            .edges("|Y and >Z")
            .fillet(10)
        )
        for x in (-a, a):
            cutter = cq.Workplane("XY", origin=(x, s * b, z - 0.25)).box(
                slot, t + 2, H, centered=(True, True, False)
            )
            rail = rail.cut(cutter)
        notch = (
            cq.Workplane("XZ", origin=(0, s * b, H)).slot2D(L * 0.37, H * 0.48).extrude(t + 1, both=True)
        )
        rail = rail.cut(notch)
        # small through finger cut-outs
        grip = (
            cq.Workplane("XZ", origin=(0, s * b, H * 0.39))
            .slot2D(L * 0.29, 10)
            .extrude(t + 1, both=True)
        )
        rail = rail.cut(grip)
        d.part(
            "rail" + str(i),
            rail,
            label=("Front long board", "Rear long board")[i],
            process="cut",
            material="Birch plywood",
            density=0.65,
            color="#D7A572",
            explode=(0, s * 18, -12),
            print_rot=(90, 0, 0),
            note="Slots up. Sand the ends and keep the slot bottoms square.",
        )
        upright = (
            cq.Workplane("YZ", origin=(s * a - t / 2, 0, 0))
            .center(0, H / 2)
            .rect(W, H)
            .extrude(t)
            .edges("|X and >Z")
            .fillet(13)
        )
        for y in (-b, b):
            cutter = cq.Workplane("XY", origin=(s * a, y, -1)).box(
                t + 2, slot, z + 1.25, centered=(True, True, False)
            )
            upright = upright.cut(cutter)
        d.part(
            "panel" + str(i),
            upright,
            label=("Left short board", "Right short board")[i],
            process="cut",
            material="Stained plywood",
            density=0.65,
            color="#317675",
            explode=(s * 16, 0, 45),
            print_rot=(0, -90, 0),
            note="Slots down. Fit to the thickness after finishing.",
        )
    d.check("Slot width", slot, minimum=t + 0.08)
    d.check("End gap at both slot bottoms", 0.5, minimum=0.2)
    d.check("Clear width in the middle", 2 * a - t, minimum=60)
    d.drive("Lift apart", H + 10, unit="mm", seconds=3.2, samples=9)
    for i in range(2):
        d.move("panel" + str(i), slide=(0, 0, H + 10))
    d.notes = [
        f"Two boards of each kind. Nominal slot width {slot:.2f} mm. Set kerf compensation for your machine and material.",
        "Gray board of the same thickness works for a trial. Print the PDF at 100% and check the calibration line with a ruler.",
    ]
    d.supplies = [
        "Boards or stiff cardboard of the measured thickness, and two offcuts to test the slots."
    ]
    d.step(
        "Cut a pair of short slots into offcuts, sand them and try the fit. If it is loose or tight, change the slot allowance and export again."
    )
    d.step(
        "Cut the four boards along the outline, inner cutouts first. Remove burrs and place both long boards side by side with the slots up.",
        "rail0",
        "rail1",
    )
    d.step(
        "Turn the short boards with the slots down, align them with the long boards and press down evenly until all four bottom edges are level.",
        "panel0",
        "panel1",
    )
