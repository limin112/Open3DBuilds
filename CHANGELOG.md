# Changes

## 0.1.3, 25 December 2026

- Without a graphics card, as in virtual machines and over remote desktops, the canvas and the Studio page draw a simpler picture without shadows. It appears almost three times as fast, and clicks no longer wait for seconds.
- The videos in the README can be downloaded with one click. GitHub does not show them.

## 0.1.2, 25 December 2026

- The canvas says what the agent is doing, with a clock: at the top and above the box for notes. Agents name their work with `step --next` or `doing`. Before, the page only said "Waiting for the next step" while they were thinking.
- When someone presses "Publish" and it fails, the agent gets a note about it.
- `step` reports a part whose surface is not closed, and warns about motions and steps that would stop `build`. Before, such a part also escaped the search for overlaps without a word.
- Fixed: `build` refused some parts with rounded shapes that meet at a shallow angle.
- Fixed: on Macs with slow name lookups, the canvas could not start.
- An open canvas loads the new page after an update of the skill.

## 0.1.1, 24 December 2026

- Fixed: a translucent part, such as the phone on a stand, flickered where it touches another part.
- Fixed: the canvas lost its print plates after a new version in which they had not changed.
- Fixed on Windows: events could get lost when several commands wrote at once, and files that another program was reading could not be replaced. Two canvases can no longer use the same port.
- Two videos in the README.

## 0.1.0, 24 December 2026

First public version.

- Canvas that shows a design operation by operation while an agent writes it, with timeline, notes on the model, parameters, checks, motions and print plates. English and Chinese.
- Notes reach the agent at its next step or wake it up while it waits.
- Studio page for every published version, also as a file that works offline.
- Export to STEP, STL, 3MF, GLB, DXF, SVG, PDF templates, parts list and assembly steps.
- 28 printers with build volumes from their manufacturers.
- Replay files, eight example designs, and a documented format for other programs.
