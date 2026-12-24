# Versions, the studio and changes

A project folder:

```
design.py          the source
inputs/            data files, optional
settings.json      printer, parameters set by hand, colors
index.html         studio page of the last version, works offline
kit.zip            all files of the last version
versions/v001/     every published version with index.html, kit.zip and files/
.live/             what the canvas shows. Can be deleted, the design stays
```

`files/` holds `assembly.step`, `parts/` (STEP and STL, SVG, DXF or PDF), `plate-01.3mf`, `model.glb` (meters, Y up), `bom.csv`, `make.md`, `report.json` and `source/`.

## Continue a project

```sh
open3dbuilds open builds/desk-hook
open3dbuilds status builds/desk-hook
open3dbuilds history builds/desk-hook
```

Read `design.py`, `settings.json` and the last `report.json` before you change anything. Change the parameter or the lines concerned and keep the rest, the IDs and the values the person set. Never delete old versions to hide a failure. Do not run a `design.py` from a stranger before you have read it. It is a program.

## Values

`step --set wall=3` and `build --set wall=3` store a value that wins over the default in the code. To give it back to the code, set it to the default. `build --reset` forgets all stored settings, also the printer.

## Go back

```sh
open3dbuilds restore builds/desk-hook v001
open3dbuilds restore builds/desk-hook v001 --to builds/desk-hook-old
```

The first form publishes the old settings as a new version. It works while `design.py` is still the same. The second copies the old source and settings into a new folder and always works.

## The studio

The person opens it from the canvas after the first `build`, or as the file `index.html`. They can measure, cut sections, play motions, arrange plates for other printers, change parameters, draw simple cuts and additions, and write notes.

- Opened from the canvas, "Apply and rebuild" publishes a new version, and notes reach you like those from the canvas.
- Opened as a file, it cannot change the project. The person exports `changes-v001.json` and gives it to you.

```sh
open3dbuilds build builds/desk-hook --changes changes-v001.json
```

This applies `changes` (parameters, colors, printer, sketches) if the project is still at the version named in `base`. If it moved on, compare the two and make the changes by hand. `comments` in the file are requests in words, with part, position in mm and text. Read them and change the code. The command does not do that.

Sketches are extra bodies that are added or cut after `design.py` ran: XY outlines go along +Z, XZ along −Y, YZ along +X. They keep their position when parameters change, so check them, or better move them into the code and remove them from `settings.json`.

Someone who only has the `kit.zip` can continue from its `source/` folder. Keep `report.json` next to it.
