# Security

## What runs on your computer

- **`design.py` is a program.** `step` and `build` run it with your rights, like any other Python file. Open only projects you trust, or read the file first. The same is true for changes an agent makes on the basis of text from others.
- **The canvas server** listens on 127.0.0.1 only. Its address contains a random part that is stored for the current user only, in `.live/server.json`. Requests with a foreign `Host` or `Origin` are refused, and the pages load nothing from the internet. It can start the `step` and `build` commands of this skill for its own project and nothing else. It ends two hours after the last use.
- **Notes from the canvas** are passed to the agent as feedback on the design. `SKILL.md` tells the agent that a note never authorizes printing, purchases, deleting files or running other programs.
- **Imported files** (STEP, STL, OBJ, 3MF, SVG, DXF) are read as data. XML with external entities and oversized archives is refused.
- **The setup** downloads packages from the Python Package Index. Every version is fixed with checksums in `requirements.txt`. They go into their own folder, `~/.cache/open3dbuilds`.

Open3DBuilds sends nothing anywhere. It does not start slicers or printers on its own.

Replay files and published packages contain your design. Replays also contain all notes. Check them before you share them.

## Report a problem

Please use "Report a vulnerability" on the Security page of this repository instead of a public issue. Describe the steps and the version, and allow some days for an answer.
