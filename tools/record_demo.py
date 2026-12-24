"""Record the demo in docs/: a real session with the gears example, driven by an agent's commands.

Needs the CAD engine, playwright with chromium, pillow and ffmpeg. Run it with the engine's interpreter:

    python tools/record_demo.py [en|zh]
"""

import ast
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image
from playwright.sync_api import Error, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "open3dbuilds"
IMAGES = ROOT / "docs" / "images"
SIZE = {"width": 1280, "height": 800}
WORDS = {
    "en": {
        "title": "Counter-rotating gear pair",
        "summary": "Two turns of the small gear make one turn of the large one",
        "says": (
            "The base first. The panel sits in a pocket and hides the glue.",
            "Two gears with 36 and 18 teeth, so the large one turns half as fast.",
            "Pins, washers and a knob to turn it.",
        ),
        "parts": {
            "case": "Rounded base",
            "inlay": "Inlay panel",
            "output": "Driven gear · 36 teeth",
            "input": "Drive gear · 18 teeth",
            "handle": "Crank knob",
        },
        "note": "Taller, I want to hold it with two fingers",
        "reply": "The knob is now 18 mm high instead of 12.",
    },
    "zh": {
        "title": "回转 · 双轮传动仪",
        "summary": "小轮转两圈，大轮转一圈",
        "says": (
            "先做底座。面板嵌进凹槽，遮住胶水。",
            "两个齿轮，36 齿和 18 齿，大轮转速是小轮的一半。",
            "轴销、垫圈和手拨柄。",
        ),
        "parts": {
            "case": "圆角底座",
            "inlay": "内嵌面板",
            "output": "从动轮 · 36 齿",
            "input": "主动轮 · 18 齿",
            "handle": "手拨柄",
        },
        "note": "再高一点，想用两根手指捏住",
        "reply": "拨柄高度从 12 mm 改为 18 mm。",
    },
}
LABELS = {
    "zh": {
        "Rounded base": "圆角底座",
        "Inlay panel": "内嵌面板",
        "Driven gear · 36 teeth": "从动轮 · 36 齿",
        "Drive gear · 18 teeth": "主动轮 · 18 齿",
        '"Washer " + ("A"': '"垫圈 " + ("A"',
        '"Shaft pin " + ("A"': '"轴销 " + ("A"',
        "Crank knob": "手拨柄",
        "Gear thickness": "齿轮厚度",
        "Bore gap per side": "轴孔单边间隙",
        "Tooth thinning per gear": "每轮齿厚减量",
        'label="Module"': 'label="模数"',
        "Smallest gap, large gear to pin": "大轮与轴销最小间隙",
        "Smallest gap, small gear to pin": "小轮与轴销最小间隙",
        "Bore clearance on diameter": "轴孔直径余量",
        "Distance between the shafts": "两轴中心距",
        "Nominal gap, tooth tip to root": "齿顶到齿根间隙",
        "Smallest radial gap, knob to pin head": "拨柄到销帽间隙",
        "Crank angle": "手拨角度",
        "Dry disassembly": "干装拆解",
        "Counter-rotating gear pair": "回转 · 双轮传动仪",
    }
}
CURSOR = """
addEventListener('DOMContentLoaded', () => {
  const c = document.createElement('div');
  c.innerHTML = '<svg width="22" height="26" viewBox="0 0 22 26"><path d="M2 2v18l5-4.5 3.4 7.6 3.6-1.6-3.4-7.4H18Z" fill="#111" stroke="#fff" stroke-width="1.6"/></svg>';
  c.style.cssText = 'position:fixed;left:0;top:0;z-index:99;pointer-events:none;transform:translate(1500px,0)';
  document.body.append(c);
  addEventListener('mousemove', (e) => { c.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; }, true);
});
"""


def stages(text):
    """The design up to the panel, up to the gears, and complete. Cut after whole statements."""
    tree = ast.parse(text)
    build = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "build")
    lines, cuts = text.splitlines(keepends=True), []
    for statement in build.body:
        if ".part(" in ast.get_source_segment(text, statement):
            cuts.append(statement.end_lineno)
    return ["".join(lines[: cuts[i]]) for i in (1, 2)] + [text]


class Film:
    def __init__(self, page, folder):
        self.page, self.folder, self.frames = page, folder, []
        self.speed = 1  # how much faster than real time the film plays, may change at any moment
        self.clock, self.last, self.running = 0, None, True
        self.client = page.context.new_cdp_session(page)
        self.client.on("Page.screencastFrame", self.frame)
        self.client.send("Page.startScreencast", {"format": "png", "everyNthFrame": 1})

    def frame(self, event):
        path = self.folder / f"{len(self.frames):05d}.png"
        path.write_bytes(base64.b64decode(event["data"]))
        now = event["metadata"]["timestamp"]
        self.clock += (now - self.last) / self.speed if self.last else 0
        self.last = now
        self.frames.append((self.clock, path))
        if self.running:
            self.client.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

    def save(self, target, width, rate):
        """Merge frames that are closer than the frame rate, then let ffmpeg pick the colors."""
        self.running = False
        self.client.send("Page.stopScreencast")
        kept = [self.frames[0]]
        for frame in self.frames[1:]:
            if frame[0] - kept[-1][0] >= 0.9 / rate:
                kept.append(frame)
        listing = self.folder / "frames.txt"
        rows = [
            f"file '{path.name}'\nduration {max(0.02, after - at):.3f}\n"
            for (at, path), (after, _) in zip(kept, [*kept[1:], (kept[-1][0] + 2.5, None)])
        ]
        listing.write_text("".join(rows) + f"file '{kept[-1][1].name}'\n")
        graph = (
            f"fps={rate},scale={width}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:"
            "stats_mode=full[p];[b][p]paletteuse=dither=none:diff_mode=rectangle"
        )
        command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", str(listing)]
        subprocess.run([*command, "-filter_complex", graph, str(target)], check=True)
        print(f"{target.name}: {len(kept)} frames, {target.stat().st_size / 1e6:.1f} MB")


def main(lang):
    words = WORDS[lang]
    suffix = "" if lang == "en" else "." + lang
    IMAGES.mkdir(parents=True, exist_ok=True)
    text = (SKILL / "assets/examples/gears.py").read_text(encoding="utf-8")
    for old, new in LABELS.get(lang, {}).items():
        assert old in text, old
        text = text.replace(old, new)
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as playwright:
        project = Path(folder) / "gears"
        env = {**os.environ, "OPEN3DBUILDS_PYTHON": sys.executable}

        def start(name, *rest):
            return subprocess.Popen(
                [sys.executable, str(SKILL / "scripts/cli.py"), name, str(project), *rest],
                stdout=subprocess.PIPE,
                text=True,
                env=env,
            )

        def command(name, *rest, child=None):
            """Run a command while the page keeps moving."""
            child = child or start(name, *rest)
            while page and child.poll() is None:
                page.wait_for_timeout(40)
            out = child.communicate()[0]
            assert child.returncode == 0, out
            return json.loads(out)

        def settle(extra=400):
            page.wait_for_function("() => !queue.length && !pumping && !state.run", timeout=60000)
            page.wait_for_timeout(extra)

        def click(selector):
            box = page.locator(selector).bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=14)
            page.wait_for_timeout(150)
            page.mouse.down()
            page.mouse.up()

        page = None
        address = command("open", "--no-browser", "--title", words["title"], "--lang", lang)["canvas"]
        options = {"args": ["--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"]}
        try:
            browser = playwright.chromium.launch(**options)
        except Error:
            browser = playwright.chromium.launch(executable_path=os.environ["CHROMIUM"], **options)
        page = browser.new_page(viewport=SIZE)
        page.add_init_script(CURSOR)
        page.goto(address)
        page.wait_for_timeout(700)
        frames = Path(folder) / "frames"
        frames.mkdir()
        film = Film(page, frames)
        plan = [f"--part={key}={label}" for key, label in words["parts"].items()]
        command("plan", "--summary", words["summary"], "--size", "126", "88", "28", *plan)
        page.wait_for_timeout(900)
        film.speed = 3
        for design, say in zip(stages(text), words["says"]):
            (project / "design.py").write_text(design, encoding="utf-8")
            command("step", "--say", say)
            settle()
        page.screenshot(path=str(IMAGES / f"canvas{suffix}.png"))

        # The person points at the knob. The agent, who was waiting, answers with a change.
        film.speed = 1.3
        waiting = start("notes", "--wait", "30")
        page.wait_for_function("() => state.listening")
        x, y = page.evaluate("world.project('handle', [47.26, 0, 23])")
        box = page.locator("#world").bounding_box()
        page.mouse.move(box["x"] + x, box["y"] + y, steps=18)
        page.mouse.down()
        page.mouse.up()
        page.wait_for_timeout(300)
        page.keyboard.type(words["note"], delay=32)
        page.wait_for_timeout(350)
        page.screenshot(path=str(IMAGES / f"note{suffix}.png"))
        page.keyboard.press("Enter")
        (note,) = command("notes", child=waiting)["notes"]
        film.speed = 2
        assert note["part"] == "handle", note
        old = "disk(x, 0, z + t, 3.8, 12)"
        assert old in text
        (project / "design.py").write_text(text.replace(old, old.replace("12", "18")), encoding="utf-8")
        command("step")
        settle(200)
        command("reply", note["id"], words["reply"])
        page.wait_for_timeout(900)

        film.speed = 1
        click('#trial [data-act="swing"]')
        page.wait_for_timeout(2600)
        click('#trial [data-act="swing"]')
        film.speed = 2.5
        click('[data-act="build"]')
        page.wait_for_function("() => state.release && !state.run", timeout=90000)
        settle(500)
        film.speed = 1
        click('[data-act="view:plates"]')
        page.wait_for_timeout(2200)
        page.screenshot(path=str(IMAGES / f"plates{suffix}.png"))
        film.save(IMAGES / f"demo{suffix}.gif", 960, 10)
        browser.close()
        page = None
        command("close")
    for path in (IMAGES / f"{name}{suffix}.png" for name in ("canvas", "note", "plates")):
        Image.open(path).convert("RGB").quantize(256, dither=Image.Dither.NONE).save(path, optimize=True)


if __name__ == "__main__":
    began = time.time()
    main(sys.argv[1] if len(sys.argv) > 1 else "en")
    print(f"{time.time() - began:.0f} s")
