"""Two involute spur gears, printed axles and a friction-free kinematic drive."""

from math import acos, cos, pi, radians, sin, tan

import cadquery as cq


def polar(r, a):
    return r * cos(a), r * sin(a)


def gear(teeth, m, lash, t, phase=0):
    r = m * teeth / 2
    a = radians(20)
    base = r * cos(a)
    root = r - 1.25 * m
    tip = r + m
    pitch = 2 * pi / teeth

    def half(rad):
        b = acos(min(1, base / rad))
        return pi / (2 * teeth) - lash / (2 * r) + tan(a) - a - (tan(b) - b)

    inner = max(base, root)
    path = cq.Workplane("XY").moveTo(*polar(root, phase - half(inner)))
    for i in range(teeth):
        mid = i * pitch + phase
        flank = [inner + (tip - inner) * (j / 7) ** 1.4 for j in range(8)]
        if root < inner - 1e-7:
            path = path.lineTo(*polar(inner, mid - half(inner)))
        path = path.spline([polar(u, mid - half(u)) for u in flank[1:]], includeCurrent=True)
        path = path.threePointArc(polar(tip, mid), polar(tip, mid + half(tip)))
        path = path.spline([polar(u, mid + half(u)) for u in flank[-2::-1]], includeCurrent=True)
        if root < inner - 1e-7:
            path = path.lineTo(*polar(root, mid + half(inner)))
        path = path.threePointArc(polar(root, mid + pitch / 2), polar(root, mid + pitch - half(inner)))
    return path.close().extrude(t)


def disk(x, y, z, r, t):
    return cq.Workplane("XY", origin=(x, y, z)).circle(r).extrude(t)


def slab(w, h, z, t, r):
    return (
        cq.Workplane("XY", origin=(0, 0, z))
        .box(w, h, t, centered=(True, True, False))
        .edges("|Z")
        .fillet(r)
    )


def build(d):
    d.title = "Counter-rotating gear pair"
    d.summary = "Turn the small orange gear and the large teal one runs the other way. Two turns in, one turn out. Take it apart to see shafts, washers and tooth shape."
    d.view = [0.52, -1.38, 1.56]
    m = d.param("module", 2, 1.8, 2.6, label="Module", step=0.1)
    t = d.param("thickness", 6, 4.8, 10, label="Gear thickness", step=0.2)
    gap = d.param("radial", 0.28, 0.16, 0.65, label="Bore gap per side", step=0.02)
    lash = d.param("relief", 0.16, 0.08, 0.24, label="Tooth thinning per gear", step=0.02)
    a, b = 18 * m, 9 * m
    dist = a + b + 0.2
    x1, x2 = -(b + 0.1), a + 0.1
    width, height = 2 * (a + b + m + 7), 2 * (a + m + 6)
    navy, blue, ivory, orange, gold = "#223743", "#188886", "#F1DFC2", "#EF612E", "#F7B642"
    base = slab(width, height, 0, 7, 17).edges(">Z or <Z").fillet(1.35)
    inset = slab(width - 7, height - 7, 5, 3, 14)
    base = base.cut(inset)
    field = slab(width - 7.7, height - 7.7, 5, 1.8, 13.65).edges(">Z").fillet(0.4)
    for x in (x1, x2):
        base = base.cut(disk(x, 0, -1, 3.15, 10))
        field = field.cut(disk(x, 0, 4, 3.45, 5))
    # Two recessed grooves next to the gear pair.
    for side in (-1, 1):
        for j in range(6):
            x = x2 + (j - 2.5) * 4.2
            y = side * (height / 2 - 12)
            mark = (
                cq.Workplane("XY", origin=(x, y, 6.15))
                .slot2D(6 if j % 3 == 0 else 4, 1.5, 90)
                .extrude(2)
            )
            field = field.cut(mark)
    d.part(
        "case",
        base,
        label="Rounded base",
        color=ivory,
        explode=(0, 0, -34),
        note="Open side up. Clean the two locating holes.",
    )
    d.part(
        "inlay",
        field,
        label="Inlay panel",
        color=navy,
        explode=(0, 0, -13),
        note="Side with the grooves up.",
    )
    z = 8.4
    big = gear(36, m, lash, t)
    # Rounded sector windows leave radial spokes and a continuous rim.
    r0, r1 = 10, a - 3.05 * m
    for i in range(6):
        ang = (i + 0.5) * pi / 3
        q = 0.385
        window = (
            cq.Workplane("XY", origin=(0, 0, -1))
            .moveTo(*polar(r0, ang - q))
            .lineTo(*polar(r1, ang - q))
            .threePointArc(polar(r1, ang), polar(r1, ang + q))
            .lineTo(*polar(r0, ang + q))
            .threePointArc(polar(r0, ang), polar(r0, ang - q))
            .close()
            .extrude(t + 2)
            .edges("|Z")
            .fillet(2.35)
        )
        big = big.cut(window)
    big = big.cut(
        cq.Workplane("XY", origin=(0, 0, t - 0.6)).circle(r1 + 1.9).circle(r1 + 1.05).extrude(2)
    )
    small = gear(18, m, lash, t, pi / 18)
    crank_r = b * 0.62
    holes = [polar(crank_r, 2 * pi * i / 6) for i in range(1, 6)]
    small = small.cut(
        cq.Workplane("XY", origin=(0, 0, -1)).pushPoints(holes).circle(1.18 * m).extrude(t + 2)
    )
    small = small.cut(disk(crank_r, 0, -1, 2.2, t + 2))
    for tag, x, s, color, label in (
        ("output", x1, big, blue, "Driven gear · 36 teeth"),
        ("input", x2, small, orange, "Drive gear · 18 teeth"),
    ):
        s = s.cut(disk(0, 0, -1, 3 + gap, t + 2)).translate((x, 0, z))
        d.part(
            tag,
            s,
            label=label,
            color=color,
            explode=(-14 if x < 0 else 14, 0, 18),
            note="Burrs affect the mesh. Clean between the teeth.",
        )
    for i, x in enumerate((x1, x2)):
        side = -1 if i == 0 else 1
        washer = disk(x, 0, 6.8, 6.5, 1.6).cut(disk(x, 0, 6, 3.5, 4))
        d.part(
            f"ring{i}",
            washer,
            label="Washer " + ("A" if i == 0 else "B"),
            color=gold,
            explode=(side * 6, 0, 2),
        )
        top = z + t + 0.45
        shaft = disk(x, 0, 0.3, 3, top - 0.3).union(disk(x, 0, top, 5.9, 2.6))
        shaft = shaft.faces(">Z").edges().chamfer(0.55)
        slot = cq.Workplane("XY", origin=(x, 0, top + 1.6)).polygon(6, 5.1).extrude(2)
        shaft = shaft.cut(slot)
        d.part(
            f"pin{i}",
            shaft,
            label="Shaft pin " + ("A" if i == 0 else "B"),
            color=gold,
            explode=(side * 19, 0, 53),
            print_rot=(180, 0, 0),
            metallic=0.32,
            note="Head down. Check the bridge over the shallow hex socket.",
        )
    x = x2 + crank_r
    knob = disk(x, 0, z + 0.4, 2, t - 0.4).union(disk(x, 0, z + t, 3.8, 12))
    knob = knob.faces(">Z").edges().fillet(1.3)
    d.part(
        "handle",
        knob,
        label="Crank knob",
        color=ivory,
        explode=(23, 0, 43),
        print_rot=(180, 0, 0),
        note="Wide end down. A brim helps.",
    )
    for key in ("input", "output", "case", "inlay", "pin0", "pin1", "ring0", "ring1", "handle"):
        d.print_setup(
            key,
            walls=4 if key in ("input", "output", "pin0", "pin1", "handle") else 3,
            infill=80 if key.startswith("pin") or key == "handle" else 25,
            layer=0.2,
        )
    d.clearance("pin0", "output", min(gap, 0.45) - 0.01, label="Smallest gap, large gear to pin")
    d.clearance("pin1", "input", min(gap, 0.45) - 0.01, label="Smallest gap, small gear to pin")
    d.check("Bore clearance on diameter", 2 * gap, minimum=0.32)
    d.check("Distance between the shafts", dist, minimum=27 * m, maximum=27 * m + 0.4)
    d.check("Nominal gap, tooth tip to root", dist - (a + m) - (b - 1.25 * m), minimum=0.3)
    d.check("Smallest radial gap, knob to pin head", crank_r - 5.9 - 3.8, minimum=0.25)
    d.drive("Crank angle", 720, seconds=12, loop=True, samples=53)
    d.move("output", pivot=(x1, 0, 0), degrees=-360)
    for key in ("input", "handle"):
        d.move(key, pivot=(x2, 0, 0), degrees=720)
    d.spin(impulse=0.000095, damping=0.000012)
    dry = d.scenario(
        "Dry disassembly",
        seconds=6,
        samples=21,
        description="Only before gluing. Pull both pins, then lift gears and knob straight up to check the clearances.",
    )
    for key in ("pin0", "pin1"):
        dry.track(key, [(0, 0, 0, 0, 0), (0.5, 0, 0, 0, 57), (1, 0, 0, 0, 57)])
    for key in ("input", "output", "handle"):
        dry.track(key, [(0, 0, 0, 0, 0), (0.5, 0, 0, 0, 0), (1, 0, 0, 0, 27)])
    d.supplies = ["A little glue that suits the material, and a 0.45 mm temporary spacer."]
    d.notes = [
        "20° pressure angle. Tooth thinning is measured along the pitch circle, curves are fitted to sampled involutes, and the roots are simplified.",
        "Motion follows the tooth ratio. Contact forces and friction are not solved. Print the pins, bores and a few neighbouring teeth first, then the full plates.",
        "Desktop demonstrator with small parts and pinch points.",
    ]
    d.step(
        "Dry-fit the panel, align both holes with the pins, then glue the panel into the base.",
        "case",
        "inlay",
    )
    d.step(
        "Place a washer over each hole. The crank hole of the orange gear faces outwards. Turn one tooth of the large gear into a gap of the small one.",
        "ring0",
        "ring1",
        "input",
        "output",
    )
    d.step(
        "Put a little glue on the bottom end of each pin only. Keep pin head and gear apart with the 0.45 mm spacer, remove it after curing, and check that both gears turn freely.",
        "pin0",
        "pin1",
    )
    d.step(
        "Glue the thin end of the knob into the small hole of the orange gear. Turn two slow rounds, feel for tight spots, and watch the large gear make one round the other way.",
        "handle",
        "input",
        "output",
    )
