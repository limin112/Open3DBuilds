# Shapes, fits and materials for printing

Starting values for filament printers with a 0.4 mm nozzle and 0.2 mm layers. Printers and filaments differ, so test every fit that matters. Resin, powder and belt printers need other rules.

- [Orientation](#orientation)
- [Walls and details](#walls-and-details)
- [Fits](#fits)
- [Screws, nuts and threads](#screws-nuts-and-threads)
- [Snaps and hinges](#snaps-and-hinges)
- [Materials](#materials)
- [The fit gauge](#the-fit-gauge)

## Orientation

Decide it before you model. It decides strength, supports and surface.

- Layers separate easily when pulled apart. Turn a hook, lever or clip so that the load runs along the layers. A hook printed lying on its side is far stronger than one printed upright.
- Give each part one flat face on the bed, large enough to hold it. Tall thin parts need a brim or a wider foot.
- Overhangs up to 45° from vertical print without supports. Replace flatter ones by a chamfer, or split the part.
- Bridges between two supports work up to about 10 mm, with a good printer 20 mm and more.
- Round holes and curves come out best when they stand upright on the bed (axis along Z).
- If no orientation works, split the part and join it with screws, pins or glue. Two easy prints beat one with supports inside.

## Walls and details

| Feature | At least | Better |
| --- | --- | --- |
| Wall | 0.8 mm | 1.2 to 2.4 mm, a multiple of 0.4 |
| Floor, lid | 0.8 mm | 1.2 mm |
| Pin | 3 mm diameter | 5 mm, or a metal pin |
| Rib | 0.8 mm | 60 % of the wall it stands on |
| Text, raised or cut in | 0.6 mm strokes, 0.4 mm deep | bold letters 6 mm high, on the top or a side wall |
| Edge on the bed | chamfer 0.4 mm | makes up for the first layer spreading |

- Vertical holes come out 0.1 to 0.3 mm too small. Add 0.2 mm to the diameter where a pin or bearing must fit, more for small ones. Screw holes from the table below have enough room already. Drill where precision counts.
- Sideways holes up to 8 mm print well. Larger ones need a pointed top (teardrop) or a flat bridge.
- Round inner corners with 1 mm or more where force goes around them. Sharp inner corners are where parts crack.

## Fits

The gap is per side. The hole is larger than the pin by twice this value.

| Fit | Gap per side |
| --- | --- |
| Pressed in, stays | 0.05 to 0.1 mm |
| Snug, by hand | 0.15 mm |
| Slides or turns | 0.2 to 0.25 mm |
| Loose, or long guides | 0.3 to 0.4 mm |
| Printed in place | 0.3 to 0.4 mm, and 0.3 mm in height |

Make the gap a parameter, and write a `d.clearance` or `d.check` for it. For parts that must hold on their own, a snap or a screw is more reliable than a tight fit.

## Screws, nuts and threads

Dimensions in mm. Clearance holes follow ISO 273 (medium), nuts ISO 4032, cap screws ISO 4762.

| Screw | Hole it passes through | Nut across flats × height | Cap screw head |
| --- | --- | --- | --- |
| M2 | 2.4 | 4 × 1.6 | 3.8 × 2 |
| M2.5 | 2.9 | 5 × 2 | 4.5 × 2.5 |
| M3 | 3.4 | 5.5 × 2.4 | 5.5 × 3 |
| M4 | 4.5 | 7 × 3.2 | 7 × 4 |
| M5 | 5.5 | 8 × 4.7 | 8.5 × 5 |
| M6 | 6.6 | 10 × 5.2 | 10 × 6 |
| M8 | 9 | 13 × 6.8 | 13 × 8 |

- Nut pocket: add 0.2 mm to the distance across the flats and 0.3 mm to the height. For a hexagon across the flats use `polygon(6, width / cos(30°))`.
- Threaded inserts hold much better than printed threads. Take the hole size from the data sheet of the insert, and leave 1.6 mm of wall around it.
- Screws cut directly into plastic: hole about 85 % of the thread diameter, at least twice the diameter deep.
- Printed threads work from about M8, with 0.2 mm extra gap. Below that, use inserts or nuts.
- Leave room for the head, the washer and the screwdriver. Model the screw as `process="buy"` to see it.

## Snaps and hinges

- A snap arm bends along the layers, so print it lying down. A good start is 1.6 mm thick, 12 mm long, with a 0.6 to 0.8 mm hook. Longer arms bend more easily.
- PLA breaks after a few bends. PETG or ABS is better for snaps that open often.
- Film hinges only last in TPU or PP. Otherwise use a pin.

**A lid that snaps.** Put a bead in the middle of the long sides and a slightly larger groove into the walls. A bead that runs around the corners does not work, because corners do not give way.

```python
import cadquery as cq


def build(d):
    d.title = "Box with a snap lid"
    bead = d.param("bead", 0.5, 0.3, 0.8, label="How far the beads snap in", step=0.1)
    gap = d.param("gap", 0.2, 0.1, 0.4, label="Gap around the lid, per side", step=0.05)
    length, width, height, flat = 80, 50, 25, (True, True, False)  # space inside, mm
    wall, top = 2.2, height + 2.2

    def rods(radius, size):
        """A rod in the middle of each long side, 3 mm below the edge."""
        y = width / 2 + bead - 1.2
        points = cq.Workplane("YZ").pushPoints([(-y, top - 3), (y, top - 3)])
        return points.circle(radius).extrude(size / 2, both=True)

    box = cq.Workplane("XY").box(length + 2 * wall, width + 2 * wall, top, centered=flat)
    box = box.edges("|Z").fillet(4).faces(">Z").shell(-wall)
    box = box.cut(rods(1.2 + gap, length / 3 + 1))
    d.part("box", box, label="Box", color="#247572", material="PETG", density=1.27)

    lid = cq.Workplane("XY", origin=(0, 0, top))
    lid = lid.box(length + 2 * wall, width + 2 * wall, 2, centered=flat).edges("|Z").fillet(4)
    lip = cq.Workplane("XY", origin=(0, 0, top - 5))
    lip = lip.box(length - 2 * gap, width - 2 * gap, 5, centered=flat).edges("|Z").fillet(2)
    lid = lid.union(lip.faces("<Z or >Z").shell(-1.6)).union(rods(1.2, length / 3))
    d.part(
        "lid", lid, label="Lid", color="#ed733f", material="PETG", density=1.27, print_rot=(180, 0, 0)
    )

    d.check("Wall behind the groove", wall - bead - gap, minimum=1)
```

**A clip that grips.** An arm with length L, width w and thickness t is bent by y at its end:

- Force: E · w · t³ · y / (4 · L³). E is about 1500 MPa for printed PETG and 2700 MPa for PLA, and a fifth less across the layers.
- Strain where the arm begins: 1.5 · t · y / L². Careful limits are 2 % for PETG and 1 % for PLA if the arm only snaps past an edge, and 0.5 % if it stays bent.

Put both into a `d.check`, and call them estimates. Model the clip relaxed, as it is printed. It then overlaps the desk or tube it grips by y. That is fine if that part is a `reference`, because references are not in the collision check.

## Materials

| Material | Good for | Softens at about |
| --- | --- | --- |
| PLA | Models, indoor holders, stiff parts. Not in a car, not under constant load | 55 °C |
| PETG | Everyday parts, a little flexible, tougher than PLA | 75 °C |
| ABS, ASA | Heat. ASA also for sun and rain. Needs an enclosed printer | 95 °C |
| TPU | Feet, seals, grips, protection | flexible |
| Nylon, PC | Wear and high load. Hard to print, keep it dry | 80 to 110 °C |

Plastic gives way slowly under constant load, and printed parts vary. State the assumed load, leave a wide margin, and suggest a test. For food, medical, climbing, electrical or vehicle safety parts, tell the person what a printed part cannot guarantee.

## The fit gauge

If the design depends on a fit, offer this small print first. It shows which gap works on their printer.

```sh
open3dbuilds init builds/fit-gauge --example fitcheck
open3dbuilds build builds/fit-gauge
```

Hold the 68 × 30 mm gauge with its rails toward you and the notch on the left. Start at the loose end on the right. The smallest gap that still moves freely is the one to use.

| Column, from the notch | 1 | 2 | 3 | 4 | 5 |
| --- | --- | --- | --- | --- | --- |
| 6 mm pin, gap per side in mm | 0.15 | 0.20 | 0.28 | 0.35 | 0.45 |
| 6 × 2.6 mm slider, gap per side in mm | 0.20 | 0.25 | 0.35 | 0.45 | 0.55 |

The result is valid for this printer, nozzle, filament and layer height.
