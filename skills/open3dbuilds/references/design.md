# design.py

One file with a function `build(d)`. It runs from top to bottom at every `step` and `build`, on Python 3.12 with CadQuery 2.8, trimesh, numpy and shapely. Lengths are in mm, angles in degrees, densities in g/cm³. Z points up. Data files belong in `inputs/`.

- [Text and language](#text-and-language)
- [Parameters](#parameters)
- [Parts](#parts)
- [Checks](#checks)
- [Printing hints and instructions](#printing-hints-and-instructions)
- [What the canvas shows](#what-the-canvas-shows)
- [Examples to start from](#examples-to-start-from)
- [When something fails](#when-something-fails)

## Text and language

`d.title` and `d.summary` name the design. `d.lang = "zh"` or `"en"` sets the language of the documents. Without it the title and the labels decide.

## Parameters

```python
def build(d):
    wall = d.param("wall", 2.4, 1.2, 5, label="Wall", step=0.2)
    count = d.param("hooks", 3, 1, 8, label="Hooks", unit="", integer=True)
```

`d.param(key, default, low, high, label=None, unit="mm", step=0.1, integer=False)` returns the current number and puts a slider on the canvas. Keys are short ASCII names. Choose limits inside which the model still builds, and derive dependent dimensions in the code. `open3dbuilds try PROJECT --limits` builds the model at both ends of every slider and lists what fails there. `open3dbuilds try PROJECT --set wall=1.2` tries a certain value. Both show and store nothing.

A value that the person set, or that you set with `step --set wall=3`, is stored in `settings.json` and wins over the default. `pinned` in the output lists these. A parameter that nobody touched follows its default in the code.

## Parts

```python
import cadquery as cq


def build(d):
    ring = cq.Workplane("XY").circle(9).circle(4.2).extrude(7)
    d.part("ring", ring, label="Spacer", color="#247572", material="PETG", density=1.27)
```

| Argument | Meaning |
| --- | --- |
| `key` | Short ASCII ID, one per physical piece. Keep it stable, because notes and settings refer to it. |
| `shape` | A Workplane with one solid, a CadQuery solid, or one closed `trimesh.Trimesh`, in its assembled position. |
| `label`, `color` | Name and `#rrggbb` color on the canvas and in the documents. |
| `material`, `density` | Any name, and the density for the weight. Printed parts are PLA (1.24) if you say nothing, other parts have no material and no weight then. |
| `process` | See below. The default is `print`. |
| `print_rot` | Rotation about X, then Y, then Z that puts the part on the bed, for example `(180, 0, 0)`. |
| `explode` | Offset at full separation in the studio, for example `(0, 0, 40)`. |
| `note` | One line for the parts list, for example how to clean it up. |
| `metallic`, `roughness` | Appearance, both from 0 to 1. |

| Process | Use it for | Files |
| --- | --- | --- |
| `print` | Printed parts | STL per part, 3MF per plate, STEP |
| `cut` | Sheet parts with one constant outline. After `print_rot` the sheet lies flat | A4 template at 1:1, SVG, DXF, STEP |
| `buy` | Screws, bearings, magnets, tubes | Parts list. Counts in the collision check |
| `reference` | The desk, phone or wall it must fit | Only visible. **Not** in the collision check, so add a clearance |

## Checks

```python
import cadquery as cq


def build(d):
    gap = d.param("gap", 0.25, 0.1, 0.6, label="Gap per side", step=0.05)
    pin = cq.Workplane("XY").circle(3).extrude(20)
    hub = cq.Workplane("XY").circle(8).circle(3 + gap).extrude(12)
    d.part("pin", pin, label="Pin", color="#d56437")
    d.part("hub", hub, label="Hub", color="#247572")
    d.check("Wall of the hub", 8 - 3 - gap, minimum=1.6)
    d.clearance("pin", "hub", 0.15, label="Pin in hub", maximum=0.4)
```

- `d.check(label, value, minimum=None, maximum=None, unit="mm", note="")` states a requirement. During `step` a failed check is only shown. `build` stops.
- `d.clearance(a, b, minimum, label=None, maximum=None)` measures the shortest distance between two CAD solids in the assembled position. It covers all of their faces, so two parts that also touch somewhere give 0. Check the gap by its dimensions then.
- Overlaps between all parts are always checked. You do not need to ask for that.

## Printing hints and instructions

- `d.print_setup("hub", walls=4, infill=30, layer=0.2)` suggests settings for one part. They go into the parts list, the instructions and, where the slicer reads them, the 3MF file.
- `d.step("Press the pin into the hub.", "pin", "hub")` adds an assembly step and names its parts. Include tools, glue, screws and the order.
- `d.notes` and `d.supplies` are lists of lines: assumptions and limits, and what to buy.
- `d.bed = [220, 220, 250]` sets a printer size in the code. `build --printer` is usually better. `d.gap = 5` is the space between parts on a plate.

Build text from the parameters (`f"Drill {bore:g} mm"`), so that it stays right when they change.

## What the canvas shows

One picture for each of these operations: `box cylinder sphere wedge extrude twistExtrude revolve loft sweep text union cut intersect cutBlind cutThruAll hole cboreHole cskHole fillet chamfer shell split mirror`. Moves (`translate`, `rotate`) are applied without a picture of their own.

- The chain of the Workplane that you pass to `d.part` counts. A body made separately and joined with `union` or `cut` shows up as that one operation. So make small helpers separately, but keep the main body in one chain.
- `.val()`, `cq.Solid` functions and trimesh shapes have no chain. The part then appears in one go.
- More than 24 operations in one part are grouped. Holes made with `pushPoints(...).hole(...)` are one operation, a loop of single cuts is many.
- If you change something early in a part, the canvas shows it as one edit: removed material flashes red, new material green.
- Unchanged parts cost nothing. Small steps stay fast in large designs.

Settings for special cases: `d.view = [0.86, -1.35, 1.05]` is the first direction of view in the studio, from the model to the camera. `d.tolerance = 0.055` (mm) and `d.angle = 0.13` (rad) control how finely curves are divided for STL and 3MF. Lower them for tiny features.

## Examples to start from

`open3dbuilds init PROJECT --example NAME` copies one into a folder without a `design.py`. They are also good to read, in `assets/examples/`.

| Name | Shows |
| --- | --- |
| `starter` | One plate with a hole, parameters and a check |
| `slide` | Sliding fits, an insert that can be removed |
| `gears` | Two involute gears with ratio, spin and a disassembly path |
| `yoke` | Printed and sheet parts, crank and slider with a computed path |
| `spindle` | Bought roll on a removable axle, with the room needed to pull it out |
| `rack` | Flat sheet parts with 1:1 templates |
| `flexure` | A bending part with a strength estimate |
| `fitcheck` | Gauge for finding the right gap on a printer |

## When something fails

| Message | Usual cause |
| --- | --- |
| The radius is too large … | `fillet` or `chamfer` larger than half the shortest edge or wall. Round before you cut small features, select fewer edges |
| One selected edge is only … | A sliver, for example a cut that ends 0.2 mm before an edge. Move the cut, or select edges without it, for example `.edges(">Z and |Y")` |
| exactly one solid … found 2 | A union that does not touch, or a cut that splits the part. Let bodies overlap by a small amount |
| the surface of this part is not closed | An outline that crosses itself, or two bodies that meet only along an edge. `build` would refuse it, and overlaps could not be found |
| build would stop here: … (a warning) | A loop that does not end where it began, a step or motion for a part that does not exist |
| No pending wires | `extrude` without a closed outline. End `polyline` with `.close()` |
| This chain has no solid yet | `cut`, `hole` or `fillet` before anything was extruded |
| outside *low* – *high* | A stored value no longer fits the limits. Widen them or use `step --set` |
| A hole goes the wrong way or misses | `hole` and `cutBlind` start at the selected face and go into the part. Check `centerOption`, which is `ProjectedOrigin` by default. `"CenterOfBoundBox"` takes the middle of the face |

If selecting faces gets fragile, position the tool body with plain coordinates and `cut` it. That survives parameter changes better than long selector chains.
