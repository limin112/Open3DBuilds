# The live folder

The canvas knows nothing about CadQuery. It shows what is written in one folder, `PROJECT/.live`. Any program that writes this folder can use the canvas: another CAD library, a slicer plugin, a robot simulator.

- [Files](#files)
- [Events](#events)
- [Meshes](#meshes)
- [A minimal producer](#a-minimal-producer)
- [The server](#the-server)

## Files

| Path | Written by | Content |
| --- | --- | --- |
| `events.jsonl` | everyone | The log. One JSON object per line, only ever appended |
| `mesh/<name>.bin` | producer | Shapes, named after the first 20 hex digits of their SHA-256 |
| `state.json` | engine | What the last run looked like, to find out what changed |
| `server.json` | server | Address and process, readable by the current user only |
| `viewers.json` | server | Is a browser open |
| `listening.json`, `busy.json` | commands | Is an agent waiting for notes, or running a command that draws nothing. Gone when it ends |
| `run.lock`, `pending`, `stop` | commands, server | One run at a time, sliders that were moved and go first, request to end the server |
| `shots/` | server | Pictures from `look` |

The folder can be deleted at any time. The design does not depend on it. It contains a `.gitignore` that keeps it out of repositories.

Append each line with a single write, so that lines from several programs stay whole. Readers ignore a last line without a line break, unknown event types and unknown fields.

## Events

Every event has `type` and `t` (Unix time in seconds). Lengths are in mm, Z points up. Part IDs match `[a-zA-Z][a-zA-Z0-9_-]{0,60}`.

### The session

| Type | Fields |
| --- | --- |
| `session` | `format` (1), `id`, `title`, `lang` (`en` or `zh`). Always the first line. Later ones add to it |
| `plan` | `title`, `summary`, `size` [x, y, z], `parts` [{`id`, `label`}] |
| `design` | `title`, `summary`, `lang` |
| `say` | `text`, one line for the person |
| `doing` | `text`, what the agent works on until the next run. Shown with a clock |
| `engine` | `name`: `download`, `check`, `ready` or `failed`, with `seconds` or `message` |

### Runs

| Type | Fields |
| --- | --- |
| `run.start` | `run` (any key), `kind`: `step`, `build` or `restore`, `by`: `agent` or `user`, `pid` |
| `stage` | `name`: `design`, `mesh`, `fit`, `plates`, `files` or `stress` |
| `run.end` | `run`, `ok`, `seconds`, and if there are any `error` {`message`, `line`, `code`}, `parts` {`new`, `changed`, `removed`}, `interrupted` |

### Shapes

| Type | Fields |
| --- | --- |
| `part` | `id`, `status`: `building` or `done`, `label`, `color` (`#rrggbb`), `process`, `material`, when done also `mesh`, `size`, `volume` |
| `op` | `part`, `op` (such as `box`, `hole`, `fillet`), `info` (such as `{"d": 4.5, "n": 2}`), `i` and `of`, `mesh` after the operation, optionally `removed` and `added` with meshes of the difference |
| `part.gone` | `id` |
| `motion` | `paths` [{`driver` {`label`, `span`, `unit`, `seconds`, `loop`}, `motions` {id: motion}}]. A motion is {`axis`, `pivot`, `degrees`, `slide`} or {`axis`, `pivot`, `frames` [[t, degrees, dx, dy, dz]]} |
| `plates` | `count`, `machine` {`id`, `name`, `bed`, `exclude`, `margin`}, `parts` {id: {`plate`, `color`, `matrix` 4 × 4}}. Valid until the next `op` or `part.gone`, so every build sends it |

Each `op` becomes one picture in the timeline. In `info`, `x y z` are lengths, `d r h t` diameter, radius, height and thickness, `deg` an angle, `n` a count.

### Results

| Type | Fields |
| --- | --- |
| `params` | `items` {key: {`label`, `value`, `default`, `min`, `max`, `step`, `unit`, `integer`}} |
| `checks` | `items` [{`label`, `value`, `min`, `max`, `unit`, `ok`, `note`}], `pairs`, `overlaps` [{`a`, `b`, `mm3`, `center`, `size`, `mesh`, `at`, `path`}]. `at` from 0 to 1 is the position along a motion |
| `release` | `version`, `parts`, `plates`, `machine`, `size`, `interference`, `warnings`, `files` |

### Feedback

| Type | Fields |
| --- | --- |
| `note` | `id`, `kind`: `note` with `text` and, after a click on a part, `part`, `label`, `point`, `normal`. Or `param` with `key`, `label`, `value`, `was`. Or `build` with `text`, when publishing on the canvas failed. The same `id` again replaces the message and makes it unread |
| `note.read` | `ids` |
| `note.done` | `ids`, `text` (the answer) |
| `look` | `id`, `view`, `part`, `plates`, `all` (with reference parts). An open page answers with a picture |

## Meshes

One little-endian binary file for each shape. It holds the real edges of the solid, so that round surfaces look round and corners look sharp.

| Bytes | Content |
| --- | --- |
| 4 | `BAM1` |
| 12 | Three `uint32`: number of points P, triangles T, edges E |
| 12 · P | Positions, `float32` x, y, z |
| 6 · P | Normals, `int16` x, y, z, times 32767 |
| 0 or 2 | Zeros up to a multiple of 4 |
| 12 · T | Triangles, three `uint32` point numbers, counterclockwise from outside |
| 8 · E | Edges to draw, two `uint32` point numbers |

Two faces that meet at a sharp edge need their own points there, each with its own normal.

## A minimal producer

This program draws a cube. It needs nothing but Python.

```python
import hashlib, json, struct, sys, time
from itertools import product
from pathlib import Path

live = Path(sys.argv[1]) / ".live"
(live / "mesh").mkdir(parents=True, exist_ok=True)


def emit(kind, **data):
    with open(live / "events.jsonl", "ab", buffering=0) as log:
        log.write((json.dumps({"type": kind, "t": time.time(), **data}) + "\n").encode())


def cube(size):
    points, normals, faces, edges = [], [], [], []
    for axis, side in product(range(3), (0, 1)):
        normal = [0, 0, 0]
        normal[axis] = 32767 if side else -32767
        ring = [(0, 0), (1, 0), (1, 1), (0, 1)]
        first = len(points)
        for u, v in ring if side else ring[::-1]:
            point = [0, 0, 0]
            point[axis], point[(axis + 1) % 3], point[(axis + 2) % 3] = side * size, u * size, v * size
            points.append(point)
            normals.append(normal)
        faces += [(first, first + 1, first + 2), (first, first + 2, first + 3)]
        edges += [(first + i, first + (i + 1) % 4) for i in range(4)]
    flat = lambda rows: [x for row in rows for x in row]
    body = struct.pack("<4s3I", b"BAM1", len(points), len(faces), len(edges))
    body += struct.pack(f"<{3 * len(points)}f", *flat(points))
    body += struct.pack(f"<{3 * len(points)}h", *flat(normals)) + b"\0" * (-6 * len(points) % 4)
    body += struct.pack(f"<{3 * len(faces)}I", *flat(faces)) + struct.pack(
        f"<{2 * len(edges)}I", *flat(edges)
    )
    name = hashlib.sha256(body).hexdigest()[:20]
    (live / "mesh" / f"{name}.bin").write_bytes(body)
    return name


look = {"label": "Cube", "color": "#ed733f", "process": "print", "material": "PLA"}
emit("session", format=1, id="cube", title="A cube", lang="en")
emit("part", id="cube", status="building", **look)
emit("op", part="cube", op="box", info={"x": 20, "y": 20, "z": 20}, i=1, of=1, mesh=cube(20))
emit("part", id="cube", status="done", mesh=cube(20), size=[20, 20, 20], volume=8000, **look)
```

Run it with an empty folder as its argument, then open the canvas on that folder:

```sh
open3dbuilds open cube-folder
```

Parameters and the publish button start `open3dbuilds step` and `open3dbuilds build` in the project folder, which need a `design.py`. Notes work for every producer: read `note` events and answer with `note.done`, or use `open3dbuilds notes` and `open3dbuilds reply`.

## The server

It listens on 127.0.0.1 only. Every address starts with a random path of 24 characters. Requests need a local `Host`, changes also the page's own `Origin`. The pages load nothing from other computers.

| Request | Answer |
| --- | --- |
| `GET /` | The canvas |
| `GET /events` | The log as server-sent events with IDs `<session>-<line>`, then `ready` {`events`, `now`, `page`}, then new lines. Also `presence` {`listening`, `busy`} and `reset`, after which the page reloads. It does that too when `page`, the edition of its files, has changed |
| `GET /mesh/<name>` | A shape, may be cached forever |
| `GET /studio/`, `/studio/history` | The page of the last version, and the list of versions |
| `GET /file/<name>` | A file of the last version |
| `POST /note`, `/param`, `/build` | Feedback and requests from the canvas |
| `POST /studio/rebuild` | Changes from the studio |
| `POST /shot?id=<id>` | The answer to `look` |

The only programs it starts are the `step` and `build` commands of this skill, for this project. A `design.py` is a program that runs with your rights, so open only projects you trust.
