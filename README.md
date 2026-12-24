<p align="center"><img src="skills/open3dbuilds/assets/icon.svg" width="72" alt=""></p>
<h1 align="center">Open3DBuilds</h1>
<p align="center">Your agent designs the part. You watch it being built, and point at what should change.</p>
<p align="center"><b>English</b> · <a href="README.zh-CN.md">简体中文</a></p>

![A gear pair is built step by step on the canvas, then a note on the knob makes it taller](docs/images/demo.gif)

<p align="center">Video to download: <a href="docs/video/usage-30s.zh-en.mp4?raw=true">30 seconds, English and Chinese captions</a> · <a href="docs/video/usage.zh.mp4?raw=true">97 seconds, Chinese captions</a></p>

Open3DBuilds is a skill for coding agents such as Claude Code and Codex. You describe something you want to 3D print. The agent writes a parametric CAD model, and a canvas in your browser shows every operation while it works: a plate grows, a hole is drilled, an edge is rounded.

- **Watch it grow.** Parts appear one operation at a time. Your view of the model never jumps, and the timeline takes you back to any step.
- **Point at it.** Click the model and write "rounder here". The agent gets your words with the part and the exact position. If it is waiting for you, it starts right away.
- **Move a parameter.** The model is rebuilt in seconds, without asking the agent.
- **See problems early.** Overlapping parts turn red. Fits, wall thickness and printer limits are checked at every step.
- **Print it.** You get arranged plates as 3MF, STL, STEP for other CAD programs, 1:1 templates for sheet parts, a parts list and assembly steps.
- **Keep it.** Everything runs on your computer and stays in a normal folder: readable CadQuery code, open formats, numbered versions. No account.

## Install

You need Python 3.9 or later, [uv](https://docs.astral.sh/uv/) or Python 3.12, and a current browser. The first design installs the CAD engine in the background. This takes a few minutes and 1.4 GB, once.

**Claude Code**

```
claude plugin marketplace add limin112/Open3DBuilds
claude plugin install open3dbuilds@open3dbuilds
```

**Codex and other agents that read skills**

```
git clone https://github.com/limin112/Open3DBuilds
mkdir -p ~/.agents/skills
cp -R Open3DBuilds/skills/open3dbuilds ~/.agents/skills/
```

For Claude Code without the plugin, copy the same folder to `~/.claude/skills/`.

## Use it

Tell your agent what you need. Real dimensions and the name of your printer help.

> Design a hook that clamps onto my 25 mm desk edge and holds a backpack. I have a Bambu P1S.

> Here is a photo of a broken battery cover, next to a ruler. Make a new one.

> Turn bracket.step into a version for M5 screws, and make it 10 mm longer.

The canvas opens on its own, and a line at the top says what the agent is doing. Write notes at any time. The agent reads them at its next step.

![A note on the crank knob](docs/images/note.png)

When the design is finished, **Publish** runs all checks and exports the files. **Studio** opens the published version. There you can measure, cut sections, play motions and arrange the plates for another printer. The same page is in your project folder as `index.html` and works offline.

![Print plates](docs/images/plates.png)

### Without an agent

The commands work by hand too:

```sh
alias open3dbuilds="python3 $PWD/skills/open3dbuilds/scripts/cli.py"
open3dbuilds open ~/gears --title "Gears"
open3dbuilds init ~/gears --example gears
open3dbuilds step ~/gears
```

Change `~/gears/design.py` and run `step` again.

## How it works

```mermaid
flowchart LR
    agent([Agent]) -- writes --> design[design.py]
    agent -- step, build --> engine[CAD engine]
    design --> engine
    engine -- operations and checks --> live[(.live folder)]
    live --> canvas([Canvas in the browser])
    canvas -- notes and parameters --> live
    live -- notes --> agent
```

The engine runs the design with [CadQuery](https://github.com/CadQuery/cadquery) and reads the history of each part from the code. Only what changed is sent to the canvas. Everything between engine and canvas is one folder with a log and mesh files, described in [docs/protocol.md](docs/protocol.md). Other programs can write it as well.

| | |
| --- | --- |
| [SKILL.md](skills/open3dbuilds/SKILL.md) | What the agent reads |
| [references/design.md](skills/open3dbuilds/references/design.md) | Everything `design.py` can do |
| [references/printers.md](skills/open3dbuilds/references/printers.md) | 28 printers and how to add yours |

## Limits

- The checks are geometric. They find collisions, closed gaps and parts that do not fit the printer. They do not prove that something is strong enough or that a fit feels right. Print a test piece.
- It does not slice, and it does not talk to printers. You open the 3MF file in your slicer.
- It is made for parts with dimensions, not for figures and organic shapes.
- So far it has been used on macOS only. There, the tests pass in Chromium, Firefox and WebKit, the engine of Safari. On Linux and Windows, the automatic tests pass in Chromium, but nobody has reported using it there yet. Please tell us how it goes.
- `design.py` is a program and runs with your rights. Read projects from others before you open them. See [SECURITY.md](SECURITY.md).

## Related projects

- [agentcad](https://github.com/jdilla1277/agentcad): command line CAD and MCP server for agents, with a viewer and pinned comments.
- [text-to-cad](https://github.com/earthtojake/text-to-cad): a popular set of skills for designing physical products with agents.
- [build123d-mcp](https://github.com/pzfreo/build123d-mcp): build123d as an MCP server.
- [OCP CAD Viewer](https://github.com/bernhard-42/vscode-ocp-cad-viewer): the viewer to use if you write CadQuery or build123d yourself.

## Contribute

Test reports from other systems, printers and slicers are the most useful help right now. [CONTRIBUTING.md](CONTRIBUTING.md) explains how to run the tests and where things are.

Open3DBuilds is an independent project. It is not affiliated with Anthropic, OpenAI or any maker of printers.

[Apache License 2.0](LICENSE). Software from others is listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
