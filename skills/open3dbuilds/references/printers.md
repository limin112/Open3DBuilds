# Printers and plates

The plate check is geometry. It needs no account, no connection to a printer and no slicer.

- [Choose the printer](#choose-the-printer)
- [Arrange the plates](#arrange-the-plates)
- [What the 3MF files contain](#what-the-3mf-files-contain)
- [More printers](#more-printers)
- [Test with a slicer](#test-with-a-slicer)

## Choose the printer

```sh
open3dbuilds printers bambu
open3dbuilds printers --groups
open3dbuilds build builds/desk-hook --printer p1s --nozzle 0.4
open3dbuilds check-printers builds/desk-hook --all
```

- `printers` lists 28 models with the build volume the manufacturer publishes. `--full` adds nozzles, areas that must stay free and the page the numbers come from. Names in other languages and without spaces work too.
- Without `--printer` the plates fit all of them: 180 × 180 × 180 mm, with the front left corner free. Say so, and publish again when you know the model.
- Groups cover similar models: `bambu-256`, `prusa`, `creality-220`.
- Another printer: `--bed 235 235 250`. For a round bed use the largest rectangle inside it.
- `check-printers` tests the last version on common models, or on all with `--all`. "Does not fit" means that this arrangement found no place in the current orientation. Turn or split the part.
- The choice is stored in `settings.json`. Changing the printer resets the nozzle and extra keep-out areas.
- A selected printer says nothing about its calibration. Never scale a functional part to make it fit.

## Arrange the plates

```sh
open3dbuilds build builds/desk-hook --only clamp --walls 4 --infill 40
open3dbuilds build builds/desk-hook --only all --color-limit 1
open3dbuilds build builds/desk-hook --margin 12 --reserve 3 --exclude 0 0 14 25
open3dbuilds build builds/desk-hook --default-slicing --clear-exclusions --design-colors --color-limit 0
```

| Option | Effect |
| --- | --- |
| `--only ID ...` | Put only these parts on plates, for a test print. `all` returns to everything. All other files stay complete |
| `--color-limit N` | At most N colors on a plate. 1 separates by color, 0 means no limit |
| `--single-color '#RRGGBB'` | One color on all plates. The canvas keeps the design colors, `--design-colors` returns to them |
| `--color ID='#RRGGBB'` | Another color for one part |
| `--walls`, `--infill`, `--layer` | The same print hints for all parts. `--default-slicing` returns to those in `design.py` |
| `--margin` | Free edge of the bed, 9 mm if not set |
| `--reserve` | More space around each part, for a brim |
| `--exclude X1 Y1 X2 Y2` | Area without parts, measured from the front left corner. Repeat it for several areas |
| `--assembled` | Keep parts in their assembled position. Only for flat parts on one level with real gaps |

Options stay in effect for later builds. Parts of different materials never share a plate. The arrangement is a good one, not always the best.

Read `printWarnings` in the answer. "Surfaces face down" counts everything flatter than 45° and does not know about bridges. A person has to look at the slicer preview.

## What the 3MF files contain

Position, geometry in mm, a color for each part, and the print hints from `d.print_setup` or `--walls`, `--infill`, `--layer`. Bambu Studio, OrcaSlicer and PrusaSlicer can read walls and infill per part, the first two also the layer height. `--no-embed-settings` leaves the hints out.

They contain no printer profile, temperature, support or filament slot. The person chooses those in the slicer and checks that the hints arrived.

## More printers

```sh
open3dbuilds import-printers "/Applications/OrcaSlicer.app/Contents/Resources/profiles" --label "OrcaSlicer 2.5.4"
```

This reads bed sizes and nozzles from the profile folder of a slicer that is already on the computer. It does not start the slicer. The list goes to `~/.config/open3dbuilds/printers.json` and never into this skill.

## Test with a slicer

Only when the person asks for exactly this test. A slicer may open windows even when it runs from the command line. Never start one to try things out, never run several, and stop at once when asked.

```sh
open3dbuilds slice-check builds/desk-hook --engine orca --binary "$ORCA" --profiles "$ORCA_PROFILES" --printer p1s
```

`--binary` is the slicer program, `--profiles` its `resources/profiles` folder. `--engine bambu` uses Bambu Studio. The command slices the last plates with default filament profiles, checks that every part produces toolpaths, and throws the result away. It does not install, upload or print anything. A good result is valid for these files and these profiles only.
