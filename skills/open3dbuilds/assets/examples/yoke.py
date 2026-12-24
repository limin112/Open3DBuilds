"""Desktop reciprocating mechanism. One cut base and five printed parts, in assembly coordinates."""

from math import cos, pi, sin

import cadquery as cq


def block(x, y, z, a, b, h):
    return cq.Workplane("XY", origin=(x, y, z)).box(a, b, h, centered=(True, True, False))


def build(d):
    d.title = "Scotch yoke"
    d.summary = "Turn the crank pin and the bar slides back and forth between two guides. The pin moves up and down in the slot, one full stroke per turn."
    d.view = [0.35, -1.1, 1.8]
    d.tolerance = 0.03
    t = d.param("base", 4, 3, 6, label="Measured base thickness", step=0.1)
    radius = d.param("radius", 16, 12, 18, label="Crank radius", step=0.5)
    gap = d.param("gap", 0.4, 0.25, 0.75, label="Gap of moving parts per side", step=0.05)
    fit = d.param("fit", 0.2, 0.12, 0.45, label="Mortise allowance per side", step=0.02)
    z = t + 7.3
    stroke = 2 * radius
    n = 72
    error = radius * (2 * pi / n) ** 2 / 8
    d.check("Stroke of the bar", stroke, minimum=24, maximum=36)
    d.check(
        "Smallest slot gap after interpolation",
        gap - error,
        minimum=0.21,
        note="Reduced by the largest error of the interpolated cosine.",
    )
    d.check("Bar end beyond the outer guide face", 68 - radius - 47, minimum=3)
    d.check("Smallest gap, slot frame to guides", 35 - radius - 9, minimum=6)
    d.check("Space above the center shaft", z - (t + 6.4), minimum=0.7)
    base = block(0, 0, 0, 180, 80, t).edges("|Z").fillet(13)
    base = base.cut(cq.Workplane("XY", origin=(0, 0, -1)).circle(3 + fit).extrude(t + 2))
    for side in (-1, 1):
        x = side * 41
        base = base.cut(block(x, 0, -1, 9 + 2 * fit, 17 + 2 * fit, t + 2))
        for sign in (-1, 1):
            relief = cq.Workplane("XY", origin=(side * 60, sign * 26, -1)).slot2D(33, 5).extrude(t + 2)
            base = base.cut(relief)
    d.part(
        "bed",
        base,
        label="Base with mortises",
        material="Birch plywood",
        density=0.65,
        color="#E3BB87",
        process="cut",
        explode=(0, 0, -25),
        note="Cut the center hole, mortises and slots first, then the outline. Print templates at 100%.",
    )
    post = (
        cq.Workplane("XY", origin=(0, 0, 0.2))
        .circle(3)
        .extrude(t + 6.2)
        .faces(">Z")
        .edges()
        .chamfer(0.35)
    )
    d.part("axle", post, label="Center shaft", color="#F3E2BE", explode=(0, 0, 32))
    # Cam and eccentric pin form a single solid. The flat wheel rests directly on stock.
    disk = cq.Workplane("XY", origin=(0, 0, t)).circle(28).circle(3 + gap).extrude(6)
    for i in range(1, 8):
        phi = i * pi / 4
        disk = disk.cut(
            cq.Workplane("XY", origin=(18 * cos(phi), 18 * sin(phi), t - 1)).circle(4.1).extrude(8)
        )
    peg = (
        cq.Workplane("XY", origin=(radius, 0, t + 5))
        .circle(3)
        .extrude(13)
        .faces(">Z")
        .edges()
        .fillet(0.7)
    )
    disk = disk.union(peg)
    d.part(
        "cam",
        disk,
        label="Crank disk with pin",
        color="#DF572F",
        explode=(0, 0, 18),
        note="Disk on the bed, pin up. Check first layer spread in the bore.",
    )
    # Slide is offset by r at t=0, with a slot extending across the diameter of travel.
    slider = block(radius, 0, z, 136, 12, 5).edges("|Z").fillet(4)
    rim = block(radius, 0, z, 18, stroke + 20, 5).edges("|Z").fillet(8.5)
    slit = (
        cq.Workplane("XY", origin=(radius, 0, z - 1))
        .slot2D(stroke + 2 * (3 + gap) + 1.6, 2 * (3 + gap), 90)
        .extrude(7)
    )
    slider = slider.union(rim).cut(slit)
    for side in (-1, 1):
        slider = slider.cut(
            cq.Workplane("XY", origin=(radius + side * 61, 0, z - 1)).circle(2.65).extrude(7)
        )
    d.part(
        "bar",
        slider,
        label="Slotted bar",
        color="#146562",
        explode=(0, 0, 54),
        note="The round holes at both ends mark the stroke.",
    )
    for i, side in enumerate((-1, 1)):
        x = side * 41
        guide = block(x, 0, t, 12, 24, 15.5).edges("|X and >Z").fillet(2.8)
        guide = guide.union(block(x, 0, 0.2, 9, 17, t + 0.1))
        guide = guide.cut(block(x, 0, z - gap, 15, 12 + 2 * gap, 5 + 2 * gap))
        d.part(
            f"guide{i}",
            guide,
            label=("Left guide", "Right guide")[i],
            color="#294356",
            print_rot=(0, 90, 0),
            explode=(side * 36, 0, 54),
            note="Print with the square hole upright. Check its corners and the tenons.",
        )
        d.clearance("bar", f"guide{i}", gap - 0.002, label="Guide " + str(i + 1) + " clearance")
    d.clearance("cam", "bar", gap - 0.002, label="Clearance, crank pin to slot")
    d.clearance("cam", "axle", gap - 0.002, label="Clearance, disk to shaft")
    for k in ("axle", "cam", "bar", "guide0", "guide1"):
        d.print_setup(k, walls=4, infill=40, layer=0.2)
    d.drive("Crank angle", 360, loop=True, seconds=7, samples=145)
    d.move("cam", degrees=360)
    frames = [(i / n, 0, radius * (cos(2 * pi * i / n) - 1), 0, 0) for i in range(n + 1)]
    d.track("bar", frames)
    remove = d.scenario(
        "Lift off",
        seconds=4,
        samples=17,
        description="Try this before gluing. Lift the bar together with both guides, then pull off the crank disk.",
    )
    for k in ("guide0", "guide1", "bar"):
        remove.track(k, [(0, 0, 0, 0, 0), (0.5, 0, 0, 0, 38), (1, 0, 0, 0, 38)])
    remove.track("cam", [(0, 0, 0, 0, 0), (0.5, 0, 0, 0, 0), (1, 0, 0, 0, 14)])
    d.notes = [
        f"Crank radius {radius:g} mm, stroke {stroke:g} mm. The cosine path uses 72 segments with a position error below {error:.4f} mm.",
        "Slow desktop demonstrator. Turn the orange pin by hand and keep fingers away from the slot. The disk rests on the base and nothing locks the shaft, so do not turn it over.",
        "Gaps are checked in the centered position. Sagging, misaligned guides, real shrinkage and friction are not simulated.",
    ]
    d.supplies = [
        f"Flat plywood, {t:g} mm thick, finished size 180 × 80 mm.",
        "Filament and a glue that suits it. Keep test pieces and fine sandpaper at hand.",
    ]
    d.step(
        "Cut the shaft hole and the guide mortises into an offcut. Check the fit, the clearance and the kerf compensation.",
        "bed",
        "axle",
        "guide0",
    )
    d.step(
        "Dry-fit the center shaft with its lower end slightly inside the base. Put the crank disk on, pin up, and turn it slowly by itself to feel for tight spots.",
        "bed",
        "axle",
        "cam",
    )
    d.step(
        "Slide the guides onto both ends of the bar, tenons down. Turn the crank pin to the far right, align it with the slot, and press both guides into their mortises together.",
        "bar",
        "guide0",
        "guide1",
        "cam",
    )
    d.step(
        f"Turn one round. The bar should travel about {stroke:g} mm. Remove any tight spots, take it apart, then glue only the lower shaft end and the guide tenons. Keep glue out of the moving parts and check again after curing.",
        "bar",
        "guide0",
        "guide1",
        "axle",
    )
