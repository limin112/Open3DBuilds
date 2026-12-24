# Contributing

Thank you for helping. Reports from Windows, Linux, Safari, and from real prints are especially welcome. Please include your system, browser, printer, and the `design.py` if you can share it.

## Where things are

| Path | Content |
| --- | --- |
| `skills/open3dbuilds/SKILL.md`, `references/` | What the agent reads |
| `skills/open3dbuilds/scripts/cli.py` | All commands. Standard library, Python 3.9 or later |
| `scripts/open3dbuilds/live.py`, `server.py`, `environment.py` | Live folder, canvas server, setup. Standard library as well |
| `scripts/engine.py` and the other modules | The CAD engine. Python 3.12 with the packages in `requirements.txt` |
| `scripts/open3dbuilds/trace.py`, `recorder.py`, `mesher.py` | From CadQuery code to operations on the canvas |
| `assets/canvas/` | The canvas. Plain JavaScript without a build step |
| `assets/viewer/` | The studio page |
| `docs/protocol.md` | The format between engine and canvas |
| `tests/`, `tools/` | Tests, bundling, demo recording |

## Run the tests

The commands and the server need nothing but Python and pytest:

```
python3 -m pip install pytest pytest-xdist
python3 -m pytest -n 4 tests/test_protocol.py tests/test_server.py tests/test_cli.py tests/test_setup.py tests/test_package.py
```

The rest runs in the environment of the CAD engine:

```
PY=$(python3 skills/open3dbuilds/scripts/cli.py setup --studies | python3 -c "import json, sys; print(json.load(sys.stdin)['python'])")
uv pip install --python "$PY" -r tests/requirements.txt
"$PY" -m playwright install chromium
"$PY" -m pytest -n 6 tests
```

All tests together take about one and a half minutes. They work in temporary folders and never start a slicer. After `playwright install firefox webkit`, `TEST_BROWSER=webkit` or `TEST_BROWSER=firefox` runs `tests/test_browser.py` in another browser. `TEST_GPU=none` lets the processor draw, as on GitHub. `tests/test_docs.py` runs every example in the documentation, so keep examples complete.

Format the code before you commit:

```
"$PY" -m ruff format skills tests tools && "$PY" -m ruff check skills tests tools
cd tools && npm ci && npm run format
```

## The bundled libraries

`assets/viewer/viewer.min.js` contains three.js, cannon-es and fflate. `engine.js` lists what is used, `tools/package.json` has the exact versions. `npm run bundle` in `tools/` builds the file, `npm run check` proves that it matches its sources byte for byte.

## Python packages

`requirements.in` lists what the engine needs, `requirements.txt` has every version with checksums. The comment at the top of the `.in` file is the command that updates it. The name of the environment depends on this file, so users get a new environment only when it changes.

## Printers

Add models to `assets/printers.json` with the build volume that the manufacturer publishes, and the address of that page as `source`. Please do not copy values from slicer profiles. They have their own licenses.

## Style

- Write short texts in plain words, for people who do not know CAD terms. Interface texts are in English and Chinese, next to each other in the code: `L('中文', 'English')`.
- Error messages say what happened and what to do next.
- A new option needs a line in the reference, and a test.

## The demo

`tools/record_demo.py en` and `zh` record the pictures in `docs/images` from a real session.
