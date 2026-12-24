# Canvas, installation and special situations

- [First use](#first-use)
- [Sandboxes](#sandboxes)
- [Remote computers and containers](#remote-computers-and-containers)
- [What the person can do](#what-the-person-can-do)
- [Pictures](#pictures)
- [Replay](#replay)
- [Trouble](#trouble)

## First use

`open` starts the installation of the CAD engine in the background. The canvas shows it. Until it is done, `step` waits up to 90 seconds and then asks you to run the same command again. That is not an error in the design.

- With [uv](https://docs.astral.sh/uv/) nothing else is needed. Without uv there must be a `python3.12`.
- The engine goes to `~/.cache/open3dbuilds` (`OPEN3DBUILDS_CACHE` changes that) and touches no other Python installation. Deleting the folder removes it.
- `open3dbuilds setup` installs it ahead of time and waits until it is done.
- `OPEN3DBUILDS_PYTHON` names an interpreter that already has the packages from `scripts/requirements.txt`.
- `open3dbuilds selftest` builds and checks a small project in a temporary folder.

## Sandboxes

`open` needs permission for two things: a server on 127.0.0.1, and on the first use the download. If your shell is sandboxed, request permission for this one command. All other commands only read the skill and the engine and write inside the project folder, so they work without network access.

If `open` is not possible at all, `step`, `build` and `verify` still work, after someone has run `setup` once. Everything is recorded, and `open` or `replay` can show it later.

## Remote computers and containers

The canvas only answers on the computer it runs on. Forward the port:

```sh
open3dbuilds open builds/desk-hook --no-browser --port 8765
```

The person then runs `ssh -L 8765:127.0.0.1:8765 user@host` and opens the address that `open` printed. In editors with port forwarding, forward the port there. Never bind it to a public address and never put the address into public places. Whoever has it can change the design.

Without any way to a browser, send a replay file.

## What the person can do

- Click a part and write a note, or write in the box on the right for general remarks.
- Move a parameter. The canvas rebuilds the model on its own and tells you with a note.
- "Publish" runs the same `build` as you do. `status` shows the last version.
- Play the build, step back in the timeline, hide parts, play the motion, switch to the plates, open the studio.

The line at the top, and the same line above the box for notes, says what you are doing: what you named with `--next` or `doing`, the command that is running, the note you are working on, or that you wait for notes. After five minutes without any command it says so. Then the person cannot know whether you are still there, so name long work with `doing` from time to time.

`open` again on the same project keeps the address and everything on it. `open --fresh` clears the canvas and keeps `design.py` and all versions. `--lang zh` or `--lang en` sets the language of the interface. `close` ends the server. It also ends by itself two hours after the last use. Several projects can be open at once, each has its own address.

## Pictures

`look` needs a browser that shows the canvas, also in a background tab. `"watching": false` in an answer means that nobody has it open. It takes the picture without changing what the person sees. Pictures are 1400 × 1000 PNG files in `.live/shots/`. Reference parts can be cut off by the edge of the picture. `--all` gets them in completely.

Use the numbers from `step` for dimensions. Use pictures for proportions, direction and forgotten details.

## Replay

```sh
open3dbuilds replay builds/desk-hook -o desk-hook.html
```

One HTML file that plays the whole build and then lets people turn the model, without a server or network. It contains the shapes, all notes and all `--say` lines, but not `design.py`. Look through it before you share it.

## Trouble

| Problem | What to do |
| --- | --- |
| "still being installed in the background" | Run the same command again in a minute |
| "could not be installed" | The message has the reason: no network, no Python 3.12, disk full. Fix it, then `open3dbuilds setup` |
| "The canvas server could not start" | The sandbox forbids it, see above. Or the port is taken, leave out `--port` |
| The browser does not open | Give the person the address from `open` |
| "This browser cannot show 3D" | Hardware acceleration is off, or the browser is old |
| No shadows and rough edges | The browser has no graphics card to use, as in virtual machines and over remote desktops. The canvas then draws a simpler picture, so that it stays quick |
| The person sees "The agent has left" | `notes --wait` ended without a note. Any other command shows that you are back |
| "Another run is still working" | The person moved a parameter or published. Wait a moment and repeat |
| "The CAD kernel crashed" | The last operation was too much for the geometry kernel. Undo it and find a simpler way |
| `look` gets no answer | The tab was closed. Run `open` again |
