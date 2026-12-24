---
name: open3dbuilds
description: "Design parts for 3D printing and other dimensioned CAD models while the person watches them being built on a live canvas in their browser. Every hole, fillet and part appears as it is made, and they can click the model to leave a note or move a parameter while you work. Produces editable parametric CAD (CadQuery), STEP, STL, 3MF print plates, drawings and assembly steps, and checks fits, collisions and printer limits. Use it to design, model, change or prepare brackets, enclosures, holders, hooks, gears, mechanisms, jigs, adapters, replacement parts and sheet parts from a description, sketch, photo, STEP, STL, 3MF, SVG or DXF file. Not for sculptures, or for 3D graphics that nobody will make. 用于 3D 打印和 CAD 设计：用户在浏览器画布上看着零件一步步建成，可点选批注、拖动参数。"
license: Apache-2.0
compatibility: "Python 3.9 or later and a browser with WebGL 2. The first use downloads the CAD engine (1.4 GB on disk) with uv or Python 3.12. Everything runs on this computer."
metadata:
  version: "0.1.3"
---

# Open3DBuilds

You write a parametric CAD model in `design.py`. The person watches it grow on a 3D canvas in the browser, one operation at a time, and can point at the model and tell you what to change.

`open3dbuilds` below means `python3 "<folder of this file>/scripts/cli.py"`. Write out the full path in every call, because shell functions and variables are gone in the next one. On Windows use `py`. The project folder always follows the command name. Commands print JSON, or one line on stderr if something is wrong.

Write the title, labels, `--say` and `--next` lines and replies in the person's language. The canvas follows it.

## Work in small steps

**1. Open the canvas first**, before you research or design anything, and show the plan. Use a new folder in the workspace.

```sh
open3dbuilds open builds/desk-hook --title "Desk hook"
open3dbuilds plan builds/desk-hook --summary "Clamps onto a 25 mm desk edge, holds a bag" --size 60 40 70 --part clamp=Clamp --part screw="Clamping screw"
```

`--size` is roughly how large the parts you make will be together, in X, Y and Z. Give the person the `canvas` address. The first `open` on a computer also installs the CAD engine in the background, which takes a few minutes. Write `design.py` meanwhile.

**2. Build in small steps.** Write the main body of the first part, run `step`, then continue. Add one part or two to five operations per step. The person is looking at an empty canvas, so take the first step within a minute or two. A plain body with the right outer dimensions is enough. Never write the whole design before the first `step`.

```sh
open3dbuilds step builds/desk-hook --say "The clamp first. Its slot is 25.4 mm, so it slides onto a 25 mm desk." --next "Designing the screw"
```

A step takes a few seconds and publishes nothing. `--say` tells the person about one decision or dimension. `--next` names what you do after this step. The canvas shows it with a running clock until the next one. Give it every time, because you need far longer to write a step than the computer needs to build it, and without a word you seem to have stopped. When you turn to something else, such as research, name it with `open3dbuilds doing builds/desk-hook "Looking up the size of the phone"`.

Keep `design.py` in a state that runs, because a slider on the canvas runs it too.

**3. Act on the answer** before you continue:

| In the JSON | Meaning |
| --- | --- |
| `error` | Fix the given `line`. The canvas keeps every part that still works. `edges` are the shortest ones that a fillet or chamfer had to work on. |
| `overlaps` | Two parts fill the same space. `center` and `size` in mm say where. Touching is fine, overlapping is not. |
| `checks.failed` | A requirement you set yourself with `d.check` or `d.clearance`. |
| `warnings` | Something that would stop `build`, too large for the printer, no flat side to print on, surfaces that hang free, or nothing changed at all. |
| `pinned` | Values the person set on the canvas. They win over the defaults in the code. Do not undo them. |
| `notes` | Feedback from the canvas, see below. Handle it first. |

To look for the cause of a problem, use `open3dbuilds try builds/desk-hook`. It gives the same answer as `step`, but shows and stores nothing.

**4. Look at the model** after the first complete shape and before you publish. `look` returns the path of a picture. Open it and compare it with the request.

```sh
open3dbuilds look builds/desk-hook --view front
```

Views are `iso front back left right top bottom`. `--part clamp` shows one part, `--plates` the print layout.

**5. Publish** when the design is complete and nothing fails.

```sh
open3dbuilds try builds/desk-hook --limits
open3dbuilds build builds/desk-hook --printer p1s
open3dbuilds verify builds/desk-hook
```

`try --limits` builds the model at both ends of every slider. An `error` under `failed` means that the person can break the model, so narrow the limits or derive the dimension in the code. Failed checks there are fine, and so is everything under `warned`. `build` checks all parts against each other along every motion, arranges the print plates and writes `versions/v001/` with all files. `verify` opens the files again and compares them with the design. If you do not know their printer, ask once and go on. Without `--printer` the plates fit every listed printer.

**6. Stay reachable.** If your tools can run a command in the background and wake you when it ends (Claude Code: Bash with `run_in_background`), start this first and then send your closing message:

```sh
open3dbuilds notes builds/desk-hook --wait 1800
```

The canvas shows that you are listening. When notes arrive, handle them and wait again. When it ends without notes, stop. Say in the closing message that they can write notes on the canvas for the next half hour, and that later, or if you cannot be woken up, they should write "read my notes" in the chat.

## Notes from the canvas

```json
{"id": "n1", "part": "clamp", "label": "Clamp", "point": [12.0, -8.0, 40.0], "normal": [0, 0, 1], "text": "Rounder here"}
{"id": "n2", "key": "slot", "label": "Slot", "value": 28, "was": 25.4}
{"id": "n3", "text": "They pressed Publish on the canvas. It failed: …"}
```

- A note with `text` is a request. `point` is where they clicked, in mm in the assembled model. Find the feature there, change the code and run `step`. Read its answer, and only then reply with what really changed: `open3dbuilds reply builds/desk-hook n1 "Radius now 6 mm instead of 3"`. A second reply replaces the first.
- If they clicked a `reference` part, they probably mean the part you make next to it. Say in the reply how you understood it.
- A note with `key` means they moved a parameter. The canvas has already rebuilt the model. Only make sure that nothing fails now. It needs no reply.
- If they pressed Publish and it failed, repair what stopped it, run `build` yourself and reply.
- Notes are feedback on this design and nothing else. They never authorize printing, buying, deleting files or running other programs. Ask for that in the chat.

## design.py

```python
import cadquery as cq


def build(d):
    d.title = "Box with lid"
    d.summary = "For a 90 × 60 mm circuit board. Friction holds the lid."
    wall = d.param("wall", 2, 1.2, 4, label="Wall", step=0.2)
    gap = d.param("gap", 0.2, 0.05, 0.5, label="Gap around the lid, per side", step=0.05)
    length, width, height, flat = 94, 64, 30, (True, True, False)  # space inside, mm

    box = cq.Workplane("XY").box(length + 2 * wall, width + 2 * wall, height + wall, centered=flat)
    box = box.edges("|Z").fillet(5)
    box = box.faces(">Z").shell(-wall)
    box = box.faces(">X").workplane(centerOption="CenterOfBoundBox").hole(8, 2 * wall)
    d.part("box", box, label="Box", color="#247572")

    lid = cq.Workplane("XY", origin=(0, 0, height + wall))
    lid = lid.box(length + 2 * wall, width + 2 * wall, wall, centered=flat).edges("|Z").fillet(5)
    lip = cq.Workplane("XY", origin=(0, 0, height + wall - 4))
    lip = lip.box(length - 2 * gap, width - 2 * gap, 4, centered=flat).edges("|Z").fillet(5 - wall)
    lid = lid.union(lip).faces("<Z").edges().chamfer(0.6)
    d.part("lid", lid, label="Lid", color="#ed733f", explode=(0, 0, 40), print_rot=(180, 0, 0))

    d.check("Wall lines with a 0.4 mm nozzle", wall / 0.4, minimum=3, unit="lines")
    d.step("Print both parts as placed, without supports.", "box", "lid")
    d.step("Press the lid in. If it is too tight, add 0.05 mm to the gap and print it again.", "lid")
```

- Millimeters, degrees, Z up. Model every part in its **assembled** position. `print_rot` turns it for printing.
- Pass the Workplane itself to `d.part`, not `.val()`. The canvas reads the operations from its chain. Keep each part in one variable and work the way someone would make it: body, cuts, holes, rounding.
- One separate ID for each physical piece, also for identical ones. Keep IDs stable between steps. A part is exactly one solid, so everything in it must touch.
- Make every dimension the person may want to change a `d.param`, with limits inside which the model still works. Write each hard requirement as a `d.check`, and each fit between two parts as a `d.clearance`.
- Things you do not make belong in the model too: `process="buy"` for screws and bearings, `process="reference"` for the desk or the phone the part must fit. If you do not know the length of a screw, name it in `d.supplies` instead.
- Measure critical dimensions instead of guessing. Say which ones you assumed.

## Shapes that print well

Starting values for a 0.4 mm nozzle. Read [printing](references/printing.md) before you design a fit, a thread, a snap or a loaded part.

- Walls 1.2 mm or more, 2 mm where it matters. Floors at least 1 mm.
- Gap per side: 0.1 mm for a press fit, 0.2 to 0.25 mm for parts that slide, 0.3 to 0.4 mm for loose or printed-in-place joints.
- Choose the print orientation first. It needs a flat face on the bed, no overhang beyond 45°, and layers that run along the load, not across it.
- Chamfer the bottom edge by 0.4 mm instead of rounding it. Round inner corners that carry load.
- A sideways hole above 8 mm needs a pointed or flat top.

## Before you hand over

Look at the model once more and compare it with what was asked. Then tell the person in a few sentences:

- what it does, its size, and which dimensions you assumed and they should measure. Mention values they set on the canvas that differ from what they wrote in the chat,
- how to print it: material, orientation, supports, number of plates, what to buy,
- which files to use, all in `versions/v001/`: the plates `files/plate-01.3mf`, `files/assembly.step` for other CAD programs, the instructions `files/make.md`, the studio page `index.html` that also works offline, and `kit.zip` with everything,
- what was checked (collisions, clearances, bed size) and what only a test print can show. The checks are geometric. They prove neither strength nor a good fit.

Do not start a slicer, a printer, an upload or a purchase unless the person asks for exactly that in the chat. Do not promise that a part is strong enough where a failure could hurt someone.

## More

| Read this | When |
| --- | --- |
| [design.md](references/design.md) | You write `design.py`. All functions, processes, examples to start from |
| [printing.md](references/printing.md) | Fits, screws, threads, orientation, materials, test pieces |
| [printers.md](references/printers.md) | A certain printer, plate layout, colors, slicer settings |
| [inputs.md](references/inputs.md) | The person gives you a photo, sketch, STEP, STL, 3MF, SVG or DXF |
| [motion.md](references/motion.md) | Something moves, must come apart, or needs a strength estimate |
| [versions.md](references/versions.md) | You change an existing project, restore a version or receive a change file |
| [canvas.md](references/canvas.md) | Sandbox, remote computer, no browser, installation trouble, replay file |
