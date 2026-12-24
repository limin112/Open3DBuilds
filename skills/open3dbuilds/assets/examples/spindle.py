"""Desktop tape stand. Millimeters, Z up, the axle pulls out along Y. Shown centered in the slots."""

import cadquery as cq


def along_y(y0, y1, z):
    return cq.Workplane("XZ", origin=(0, y1, z)), y1 - y0


def u_slot(radius, y0, y1, z, h):
    """U-shaped cutter, open at the top. z is the center of the bottom arc."""
    w, length = along_y(y0, y1, z)
    return (
        w.moveTo(-radius, h)
        .lineTo(-radius, 0)
        .threePointArc((0, -radius), (radius, 0))
        .lineTo(radius, h)
        .close()
        .extrude(length)
    )


def build(d):
    d.title = "Tape stand with lift-out axle"
    d.summary = "Lift the hollow axle together with the roll, then pull it out sideways. Drag the angle to watch the mark on the roll, and switch to “Lift and swap” to see the exchange path."
    d.gap = 7
    d.angle = 0.085
    d.tolerance = 0.022
    d.view = [0.83, -1.6, 0.82]
    bore = d.param("bore", 38, 36, 40, step=0.1, label="Smallest core diameter")
    od = d.param("outside", 76, 68, 82, step=0.5, label="Largest roll diameter")
    w = d.param("width", 22, 18, 28, step=0.1, label="Roll width")
    long = d.param("length", 94, 90, 100, step=1, label="Base length")
    short = d.param("depth", 59, 54, 65, step=1, label="Base width")
    radial = d.param("radial", 0.45, 0.3, 0.8, step=0.05, label="Radial gap, core to axle, per side")
    side = d.param("side", 1, 0.7, 1.8, step=0.1, label="Gap from roll to side wall, per side")
    bearing = d.param("seat", 0.4, 0.3, 0.7, step=0.05, label="Radial gap, slot to axle, per side")
    end = d.param("end", 0.5, 0.35, 0.8, step=0.05, label="Gap from axle end to rim, per side")
    H = d.param("height", 50, 49, 56, step=0.5, label="Height of the slot arc center")
    t = 5.0
    r = od / 2
    axle = bore / 2 - radial
    seat = axle + bearing
    inside = w / 2 + side
    outer = inside + 9.6
    shoulder = inside + 7
    stop = shoulder - end
    wall = 5.6
    tube = axle - wall
    top = H + 6
    tray_length = short - 21
    lift = 57.0
    d.check("Side wall to base edge", short / 2 - outer, minimum=2.5)
    d.check("Slot bottom to top of the base", H - seat - t, minimum=14)
    d.check("Flat width beside the slot opening", 21.5 - seat, minimum=1.05)
    d.check("Ground clearance of a full roll at rest", H - bearing - radial - r - t, minimum=2.5)
    d.check(
        "Axle support left with the axle at one end",
        7 - 2 * end - 0.55,
        minimum=4.8,
        note="End chamfers are already subtracted.",
    )
    d.check("Gap per side, hollow axle to core", radial, minimum=0.3)
    d.check("Total axial play", 2 * end, minimum=0.7, maximum=1.6)
    d.check("Total side play of the roll", 2 * side, minimum=1.4, maximum=3.6)
    d.check("Inner distance of the rims", 2 * shoulder, minimum=2 * stop + 0.7)
    d.check("Radial cover of the rims over the axle ends", axle - (tube + 0.75) - 0.55, minimum=3.5)
    d.check("Vertical clearance of the lifted roll", H + lift - bearing - radial - r - top, minimum=6)

    base = (
        cq.Workplane("XY")
        .box(long, short, t, centered=(True, True, False))
        .edges("|Z")
        .fillet(10)
        .faces(">Z")
        .edges()
        .fillet(1.35)
        .faces("<Z")
        .edges()
        .chamfer(0.45)
    )
    # Two shallow grooves show where to hold it. The base stays flat where the walls are rounded.
    for s in (-1, 1):
        recess = (
            cq.Workplane("XY", origin=(s * (long / 2 - 7.6), 0, t - 0.95))
            .slot2D(tray_length, 4, 90)
            .extrude(2)
        )
        base = base.cut(recess)
    for s in (-1, 1):
        low, high = sorted((s * inside, s * outer))
        liplo, liphi = sorted((s * (inside - 1), s * shoulder))
        # Both walls narrow smoothly from a 68 mm wide foot to round shoulders.
        p, L = along_y(low, high, 0)
        cheek = (
            p.moveTo(-34, t - 0.5)
            .lineTo(-25.5, H + 2)
            .threePointArc((-24.15, H + 4.83), (-21.5, top))
            .lineTo(21.5, top)
            .threePointArc((24.15, H + 4.83), (25.5, H + 2))
            .lineTo(34, t - 0.5)
            .close()
            .extrude(L)
        )
        cheek = cheek.cut(u_slot(tube + 0.75, low - 1, high + 1, H, 18))
        cheek = cheek.cut(u_slot(seat, liplo, liphi, H, 18))
        base = base.union(cheek)
    # Round the outer edges at the base and keep the inner supporting edges straight.
    roots = [
        e
        for e in base.val().Edges()
        if abs(e.Center().z - t) < 0.01 and abs(abs(e.Center().y) - outer) < 0.01 and e.Length() > 50
    ]
    if len(roots) == 2:
        base = base.newObject(roots).fillet(2.2)
    p, L = along_y(-stop, stop, H)
    shaft = p.circle(axle).circle(tube).extrude(L).faces(">Y or <Y").edges().chamfer(0.55)
    p, L = along_y(-w / 2, w / 2, H)
    roll = p.circle(r).circle(bore / 2).extrude(L)
    # The small color mark only helps the eye. It removes nothing and is never printed.
    tag = cq.Workplane("XZ", origin=(0, -w / 2 - 0.025, H + r - 6.5)).slot2D(9, 2.2, 90).extrude(0.055)
    d.part(
        "saddle",
        base,
        label="One-piece base",
        color="#21625F",
        roughness=0.62,
        note="Wide side on the bed, both U slots up. Clean strings and burrs behind the rims.",
    )
    d.part(
        "axle",
        shaft,
        label="Hollow lift-out axle",
        color="#EF8F31",
        roughness=0.41,
        print_rot=(90, 0, 0),
        explode=(0, 0, lift),
        note=f"Print the bore vertically. Outer {2 * axle:g}, inner {2 * tube:g}, length {2 * stop:g} mm. Both ends chamfered. Remove first layer spread.",
    )
    d.part(
        "roll",
        roll,
        label="Your roll of tape",
        color="#F1DEB3",
        material="Tape on a paper core",
        process="buy",
        density=0.88,
        explode=(0, 0, lift),
        roughness=0.65,
        note="Checked as a full roll with an estimated density. For preview and dimensions only, not printed.",
    )
    d.part(
        "mark",
        tag,
        label="Mark on the roll",
        color="#992500",
        material="Virtual mark",
        process="reference",
        explode=(0, 0, lift),
        note="Only shows the rotation. Not made.",
    )
    for key in ("saddle", "axle"):
        d.print_setup(key, walls=4, infill=20, layer=0.2)
    d.drive("Roll angle", 360, seconds=7, loop=True, samples=73)
    for key in ("roll", "mark"):
        d.move(key, axis=(0, 1, 0), pivot=(0, 0, H), degrees=360)
    d.spin(impulse=0.00065, damping=0.000095)
    swap = d.scenario(
        "Lift and swap",
        seconds=5,
        samples=25,
        description="Lift roll and axle together by 57 mm, then pull the hollow axle to the front. Played backwards it shows how to insert a new roll.",
    )
    for key in ("roll", "mark", "axle"):
        swap.track(
            key,
            [
                (0, 0, 0, 0, 0),
                (0.5, 0, 0, 0, lift),
                (1, 0, 0, -(stop + w / 2 + 16) if key == "axle" else 0, lift),
            ],
        )
    # Measure the finished solids instead of the inputs, so that sketches are covered too.
    bb = base.val().BoundingBox()
    d.check("Measured base length", bb.xlen, maximum=100)
    d.check("Measured base width", bb.ylen, maximum=65)
    bb = roll.val().BoundingBox()
    d.check("Full roll diameter", bb.xlen, minimum=od, maximum=od)
    d.check("Full roll width", bb.ylen, minimum=w, maximum=w)
    d.clearance("roll", "axle", radial - 1e-6, label="Shortest distance, core to axle")
    d.clearance("roll", "saddle", side - 1e-6, label="Shortest distance, roll to base")
    d.clearance("axle", "saddle", min(bearing, end) - 1e-6, label="Shortest distance, axle to base")
    # Check the whole straight lift path with swept shapes: a box for the roll, a U shape for the axle.
    zmin = H - bearing - radial - r
    roll_sweep = cq.Workplane("XY", origin=(0, 0, zmin)).box(
        od, w, lift + od + 2, centered=(True, True, False)
    )
    tube_sweep = u_slot(axle, -stop, stop, H - bearing, lift + axle + 2)
    for label, sweep in (("Roll of tape", roll_sweep), ("Hollow axle", tube_sweep)):
        volume = base.val().intersect(sweep.val()).Volume()
        d.check(label + "Overlap along the lift path", abs(volume), maximum=1e-6, unit="mm³")
    # At rest the axle touches the slots and the core hangs on the axle. Contact is fine, overlap is not.
    loaded_shaft = shaft.val().translate((0, 0, -bearing))
    loaded_roll = roll.val().translate((0, 0, -bearing - radial))
    for label, a, b in (
        ("Axle seat", base.val(), loaded_shaft),
        ("Core", loaded_roll, loaded_shaft),
        ("Roll edge", loaded_roll, base.val()),
    ):
        d.check(label + "Overlap when resting", abs(a.intersect(b).Volume()), maximum=1e-6, unit="mm³")

    d.notes = [
        f"Reference roll: core Ø{bore:g}, outer Ø{od:g}, width {w:g} mm. Distance between the walls {2 * inside:g} mm, slot width {2 * seat:g} mm, rim thickness {outer - shoulder:g} mm.",
        f"Shown centered in the slots. At rest the axle sinks about {bearing:g} mm and the roll another {radial:g} mm. A full roll still clears the base by {zmin - t:g} mm. The rotation is a set angle and does not simulate friction, a shrinking roll or pulling. The orange line only marks the angle.",
        "Suggested: PLA, 0.4 mm nozzle, 0.2 mm layers, 4 walls, 5 top and bottom layers, 20% infill. Slice for your printer. The slots open upwards, so there is no closed bridge. No shrinkage compensation is included, so trust the test print.",
        "For desk use and light pulling. The top is open, and a hard upward pull can lift the axle out. Hold the base and pull level. There is no blade, so do not tear the tape by pulling.",
    ]
    d.supplies = [
        "Calipers and fine sandpaper. No screws, glue or bearings. Add a thin anti-slip pad on smooth desks."
    ]
    d.step(
        f"Measure the narrowest core, any raised core edge and the largest roll diameter. Slice a 4 mm section of the axle, print this ring flat and check that Ø{2 * axle:g} mm turns freely in the core. If it is tight, increase the core gap and rebuild.",
        "axle",
        "roll",
    )
    d.step(
        "Print base and hollow axle as placed in the 3MF, or import the STL files one by one. Remove flash after cooling. Try the axle alone: both ends should reach the slot bottoms and lift out freely. If tight, increase the slot gap and rebuild.",
        "saddle",
        "axle",
    )
    d.step(
        f"Push the axle through the core until about {stop - w / 2:g} mm shows on each side. Hold the roll between the walls and lower both axle ends into the slots at the same time, inside the rims.",
        "roll",
        "axle",
        "saddle",
    )
    d.step(
        "Turn one full round and check that nothing rubs. If the core is oval or its edge sticks out, trim it first, then adjust the parameters to the smallest core and largest width you measured.",
        "roll",
        "axle",
        "saddle",
    )
    d.step(
        f"To change the roll, hold it by its surface and lift roll and axle straight up by about {lift:g} mm. Once the roll clears the walls, pull the hollow axle out sideways. Put a new roll on the axle and lower it back in.",
        "roll",
        "axle",
    )
