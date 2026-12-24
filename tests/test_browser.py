"""The canvas as the person sees it. Real commands, a real browser.

TEST_BROWSER=firefox or webkit runs the same tests there, after playwright install firefox webkit.
TEST_GPU=none lets the processor draw, as on the computers of GitHub. Everything then takes longer.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import SKILL
from test_engine import HOOK, plate

pytest.importorskip("cadquery")
sync_api = pytest.importorskip("playwright.sync_api")

CJK = re.compile("[\u3400-\u9fff]")
BROWSER = os.environ.get("TEST_BROWSER", "chromium")
PLAIN = BROWSER == "chromium" and (sys.platform != "darwin" or os.environ.get("TEST_GPU") == "none")
GPU = ["--use-angle=metal", "--enable-gpu"]
if PLAIN:
    GPU = ["--enable-unsafe-swiftshader", *(["--disable-gpu"] if sys.platform == "darwin" else [])]
SLOW = 3 if PLAIN else 1


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as playwright:
        if BROWSER != "chromium":
            browser = getattr(playwright, BROWSER).launch()
            yield browser
            browser.close()
            return
        options = {"args": [*GPU, "--ignore-gpu-blocklist"]}
        try:
            browser = playwright.chromium.launch(**options)
        except sync_api.Error:
            # Another version of Playwright may have left a usable browser.
            caches = (Path.home() / "Library/Caches/ms-playwright", Path.home() / ".cache/ms-playwright")
            names = ("chrome-headless-shell", "headless_shell", "chrome-headless-shell.exe")
            found = [
                p for c in caches for p in c.glob("chromium_headless_shell-*/*/*") if p.name in names
            ]
            if not found:
                pytest.skip("run: playwright install chromium")
            browser = playwright.chromium.launch(executable_path=str(found[-1]), **options)
        yield browser
        browser.close()


@pytest.fixture
def visit(browser):
    """Open a page and fail the test if anything goes wrong inside it."""
    problems, contexts = [], []

    def watch(page):
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: None if local(r.url) else problems.append("network: " + r.url))
        return page

    def local(url):
        return url.startswith(("http://127.0.0.1", "file:", "blob:", "data:"))

    def make(url, script=None, **options):
        size = {"width": 1280, "height": 800}
        options = {"viewport": size, "accept_downloads": True, "locale": "en-US", **options}
        context = browser.new_context(**options)
        context.set_default_timeout(15000 * SLOW)
        contexts.append(context)
        if script:
            context.add_init_script(script)
        page = watch(context.new_page())
        page.goto(url)
        return page

    make.watch, make.problems = watch, problems
    yield make
    for context in contexts:
        context.close()
    assert problems == []


def wait(page, condition, seconds=15, **more):
    """Look twenty times a second. The browser itself would look once per picture, and a slow one draws few."""
    page.wait_for_function(condition, timeout=seconds * SLOW * 1000, polling=50, **more)


def idle(page):
    """All events are shown and no animation runs. A design of 36 operations plays for about 18 s."""
    wait(page, "() => started && !queue.length && !pumping && !state.run", 40)


def spot(page, part, point):
    """Where a point of a part is on the screen."""
    box = page.locator("#world").bounding_box()
    x, y = page.evaluate("([part, point]) => world.project(part, point)", [part, point])
    return box["x"] + x, box["y"] + y


def beside(page, x, y):
    """The note box is on the screen and does not hide the place that was clicked."""
    box, room = page.locator("#popover").bounding_box(), page.locator("#world").bounding_box()
    outside = not (
        box["x"] <= x <= box["x"] + box["width"] and box["y"] <= y <= box["y"] + box["height"]
    )
    return (
        outside
        and box["x"] >= room["x"]
        and box["y"] >= room["y"]
        and box["x"] + box["width"] <= room["x"] + room["width"]
        and box["y"] + box["height"] <= room["y"] + room["height"]
    )


def test_watch_a_design_grow(desk, visit):
    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"])
    assert "The canvas is ready" in page.locator("#empty").inner_text()
    desk("plan", "--size", 40, 60, 34, "--part", "plate=Plate", "--part", "hook=Hook")
    page.locator("#left li.planned").nth(1).wait_for()
    assert "2 parts planned" in page.locator("#empty").inner_text()

    desk.design(plate())
    desk("step", "--say", "The plate comes first.")
    idle(page)
    assert page.locator("#left li.done").count() == 1 and page.locator("#left li.planned").count() == 1
    assert page.locator(".chips button").count() == 3
    assert "The plate comes first." in page.locator("#feed").inner_text()
    assert "40 × 60 × 4 mm" in page.locator("#measure").inner_text()

    # The person turns the model. The next step must not take the view away from them.
    page.mouse.move(600, 400)
    page.mouse.down()
    page.mouse.move(700, 340, steps=6)
    page.mouse.up()
    page.wait_for_timeout(400)
    view = page.evaluate("world.camera.quaternion.toArray().concat(world.camera.zoom)")
    desk.design(plate() + HOOK.format(z=4))
    desk("step")
    idle(page)
    page.wait_for_timeout(300)
    assert page.evaluate("world.camera.quaternion.toArray().concat(world.camera.zoom)") == view
    assert page.locator("#left li.done").count() == 2 and page.locator(".chips button").count() == 5

    # Looking back shows the shapes of that moment, and the way back is one click.
    page.evaluate("send('Longer', { id: 'hook', point: [0, 0, 16], normal: [0, 0, 1] })")
    page.locator("#pins button").wait_for()
    page.locator(".chips button").first.click()
    wait(page, "() => state.cursor === 0 && !world.parts.get('hook')?.group.visible")
    assert page.locator("#state").inner_text() == "Looking back"
    page.locator("#pins button").wait_for(state="hidden")
    page.locator("#timeline .live").click()
    wait(page, "() => state.cursor === null && world.parts.get('hook')?.group.visible")
    page.locator("#pins button").wait_for()


def test_problems_are_shown_where_they_are(desk, visit):
    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"])
    desk.design(plate("    plate = plate.edges('|Z').fillet(50)\n"))
    desk("step", fails=True)
    idle(page)
    assert "Line 10: The fillet or chamfer does not work" in page.locator("#feed .bad").last.inner_text()
    assert "The last step failed" in page.locator("#state").inner_text()

    desk.design(plate() + HOOK.format(z=1))
    desk("step")
    idle(page)
    assert page.locator("#left .parts li.bad").count() == 2
    clash = page.locator('[data-act="hit:0"]')
    assert "Plate" in clash.inner_text() and "Hook" in clash.inner_text()
    clash.click()
    assert page.evaluate("highlighted") == 0

    desk.design(plate() + HOOK.format(z=4))
    desk("step")
    idle(page)
    assert page.locator("#left li.bad").count() == 0
    assert "No overlapping parts" in page.locator("#left").inner_text()


def test_point_at_a_part_and_get_an_answer(desk, visit):
    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"])
    desk.design(plate())
    desk("step")
    idle(page)
    waiting = desk.start("notes", "--wait", 20)
    wait(page, "() => state.listening")
    assert "waiting for your notes" in page.locator("#state").inner_text()
    page.mouse.click(*spot(page, "plate", [12, 0, 4]))
    assert beside(page, *spot(page, "plate", [12, 0, 4]))
    mark = page.locator("#spot").bounding_box()
    middle = (mark["x"] + mark["width"] / 2, mark["y"] + mark["height"] / 2)
    assert middle == pytest.approx(spot(page, "plate", [12, 0, 4]), abs=2)
    page.keyboard.type("Add a lip here")
    page.keyboard.press("Enter")
    page.locator("#spot").wait_for(state="hidden")
    (note,) = json.loads(waiting.communicate(timeout=20 * SLOW)[0])["notes"]
    assert (note["part"], note["label"], note["text"]) == ("plate", "Plate", "Add a lip here")
    assert note["point"] == pytest.approx([12, 0, 4], abs=0.3) and note["normal"] == [0, 0, 1]
    assert page.locator("#pins button").count() == 1
    desk("reply", note["id"], "Added a 2 mm lip")
    page.locator(".answer", has_text="Added a 2 mm lip").wait_for()

    # Without a click on a part it is a general remark. Text is never treated as markup.
    page.locator("#compose textarea").fill("<img src=x onerror=alert(1)> thicker")
    page.locator("#compose button").click()
    page.locator(".bubble", has_text="<img src=x").wait_for()
    assert "part" not in desk("notes")["notes"][0]


def test_change_a_parameter_on_the_canvas(desk, visit):
    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"])
    desk.design(plate())
    desk("step")
    idle(page)
    slider = page.locator("[data-param=wall]")
    slider.focus()
    for _ in range(5):
        page.keyboard.press("ArrowRight")
    wait(page, "() => state.params.wall.value === 4.5 && !state.run", 30)
    idle(page)
    assert "× 4.5 mm" in page.locator("#left li.done").inner_text()
    notes = desk("notes")["notes"]
    assert (notes[0]["key"], notes[0]["was"], notes[-1]["value"]) == ("wall", 4, 4.5)
    assert desk("step")["pinned"] == {"wall": 4.5}


def test_publish_plates_and_download(desk, visit):
    address = desk("open", "--no-browser", "--title", "Gears")["canvas"]
    desk("plan", "--part", "case=Base", "--part", "crank=A crank that became a knob")
    desk("init", "--example", "gears")
    desk("step")
    page = visit(address)
    # The first visit plays the whole build. The button shows how much is left and skips it.
    page.locator("#timeline .live", has_text=re.compile(r"\+\d")).click()
    wait(page, "() => started && !queue.length && !pumping && !instant", 4)
    # On a busy computer the engine leaves out some of the 43 operations.
    assert page.locator(".chips button").count() == page.evaluate("state.frames.length") > 9
    assert page.evaluate("[...world.parts.values()].every((p) => p.mesh)")
    assert page.locator("#timeline .live.on").inner_text() == "Latest"
    assert page.locator("#left li.planned").inner_text().startswith("A crank")
    page.locator('[data-act="build"]').click()
    wait(page, "() => state.release && !state.run", 60)
    idle(page)
    assert page.locator("#left li.planned").count() == 0, "the design is complete without it"
    with page.expect_download() as download:
        page.locator('a[href="file/plate-01.3mf"]').click()
    assert Path(download.value.path()).read_bytes()[:2] == b"PK"
    assert download.value.suggested_filename.endswith("v001 plate-01.3mf")
    page.locator('[data-act="view:plates"]').click()
    page.locator("#measure", has_text="Any listed printer").wait_for()
    page.locator('[data-act="view:assembly"]').click()
    wait(page, "() => !world.plates")
    page.locator('#trial [data-act="swing"]').click()
    wait(page, "() => world.travel > 0.02")
    page.locator('#trial [data-act="swing"]').click()


HIDDEN = """
Object.defineProperty(document, 'hidden', { get: () => true });
window.requestAnimationFrame = () => 0;
"""


@pytest.mark.parametrize("script", [None, HIDDEN], ids=["visible", "background-tab"])
def test_the_agent_can_look(desk, visit, script):
    from PIL import Image, ImageChops

    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"], script)
    desk.design(plate() + HOOK.format(z=4))
    desk("step")
    idle(page)
    pictures = {}
    for name, options in {
        "iso": [],
        "front": ["--view", "front"],
        "hook": ["--part", "hook"],
        "top": ["--view", "top"],
    }.items():
        with Image.open(desk("look", *options)["image"]) as image:
            pictures[name] = image.convert("RGB")
        assert pictures[name].size == (1400, 1000)
        blank = Image.new("RGB", pictures[name].size, pictures[name].getpixel((0, 0)))
        assert ImageChops.difference(pictures[name], blank).getbbox(), f"{name} is empty"
    assert ImageChops.difference(pictures["iso"], pictures["hook"]).getbbox()

    # Reference parts are cut off by the frame unless they are wanted.
    desk.design(plate() + "    d.part('wall', cq.Workplane().box(400, 5, 300), process='reference')\n")
    desk("step")
    idle(page)
    for options, complete in ([], False), (["--all"], True):
        with Image.open(desk("look", "--view", "front", *options)["image"]) as image:
            corner = image.convert("RGB").getpixel((0, 0))
        assert (corner == (255, 255, 255)) == complete, options


def test_old_requests_for_a_picture_are_left_alone(desk, visit):
    address = desk("open", "--no-browser", "--title", "Wall hook")["canvas"]
    desk.design(plate())
    desk("step")
    idle(visit(address))
    desk("look")
    later = visit(address, "const now = Date.now; Date.now = () => now() + 60000")
    idle(later)
    sent = "performance.getEntriesByType('resource').filter((r) => r.name.includes('shot')).length"
    assert later.evaluate(sent) == 0


def test_the_page_says_what_the_agent_does(desk, visit):
    """It thinks far longer than it builds. Without a word, the page looks as if it had stopped."""
    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"])

    def told(text, *more):
        for part in (text, *more):
            page.locator("#state", has_text=part).wait_for()

    told("Making a plan")
    desk("plan", "--part", "plate=Plate")
    told("Designing the first part")
    desk.design(plate())
    desk("step", "--next", "Designing the hook")
    idle(page)
    told("Designing the hook")
    assert "Designing the hook" in page.locator("#now").inner_text()
    clock = "document.querySelector('#state time').textContent"
    wait(page, f"(before) => {clock} !== before", arg=page.evaluate(clock))

    # Commands that draw nothing are named as well.
    trial = desk.start("try", "--limits")
    told("Designing the hook", "Trying something")
    trial.communicate(timeout=60 * SLOW)
    page.locator("#state", has_text="Trying something").wait_for(state="detached")
    desk("look")
    told("Designing the hook", "Checking a picture")

    page.evaluate("send('Rounder', { id: 'plate', point: [0, 0, 4], normal: [0, 0, 1] })")
    page.locator("#pins button").wait_for()
    desk("notes")
    told("Working on your note: Rounder")
    desk("reply", "n1", "Radius now 6 mm")
    told("Preparing the next step")
    desk("doing", "Looking up the head of an M4 screw")
    told("Looking up the head of an M4 screw")

    # No news for a long time. The page does not pretend to know more than that.
    page.evaluate("state.sign -= 400")
    told("No sign of the agent for 6 min")
    waiting = desk.start("notes", "--wait", 2)
    told("The agent is waiting for your notes")
    waiting.communicate(timeout=20 * SLOW)
    told("The agent has left", "Tell the agent where you talk to it")
    desk("say", "Back again")
    told("Looking up the head of an M4 screw")


def test_a_failed_publish_goes_to_the_agent(desk, visit):
    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"])
    desk.design(plate("    d.step('Put the lid on.', 'lid')\n"))
    desk("step")
    idle(page)
    page.locator('[data-act="build"]').click()
    page.locator("#feed .bubble", has_text="Publishing failed").wait_for(timeout=60000 * SLOW)
    page.locator("#state", has_text="Publishing failed").wait_for()
    assert "Unknown part in step: lid" in desk("notes")["notes"][0]["text"]
    page.locator("#state", has_text="Repairing it").wait_for()


def test_an_open_page_follows_an_update_of_the_skill(desk, visit):
    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"])
    wait(page, "() => state.page.length === 12")
    page.evaluate("() => { state.page = 'older'; window.stale = true }")
    desk("close")
    desk("open", "--no-browser")
    wait(
        page,
        "() => !window.stale && typeof started !== 'undefined' && started && state.page.length === 12",
    )
    visit.problems.clear()  # the browser reports the lost connection


def test_come_back_later(desk, visit):
    """A reload and a restart of the server lose nothing."""
    address = desk("open", "--no-browser", "--title", "Wall hook")["canvas"]
    desk.design(plate())
    desk("step")
    page = visit(address)
    idle(page)
    assert page.locator(".chips button").count() == 3
    page.reload()
    wait(page, "() => started && state.frames.length === 3 && !queue.length")
    desk("close")
    page.locator("#state", has_text="Canvas disconnected").wait_for()
    visit.problems.clear()  # the browser reports the lost connection
    desk("step", "--say", "Nobody was watching")
    assert desk("open", "--no-browser")["canvas"] == address
    page.locator("#feed", has_text="Nobody was watching").wait_for()
    assert page.locator("#state", has_text="disconnected").count() == 0
    visit.problems.clear()
    desk("open", "--no-browser", "--fresh", "--title", "Something new")
    page.locator("h1", has_text="Something new").wait_for()
    assert page.locator(".chips button").count() == 0


def test_replay_plays_without_a_server(desk, visit, tmp_path):
    desk.design(plate() + HOOK.format(z=4))
    desk("step", "--say", "Plate and hook")
    desk("build")
    file = tmp_path / "replay.html"
    desk("replay", "-o", file)
    shutil.rmtree(desk.folder)
    desk.folder.mkdir()
    page = visit(file.as_uri())
    page.locator('[data-act="speed"]').click()
    wait(page, "() => !queue.length && !pumping", 30)
    assert page.locator("#left li.done").count() == 2 and page.locator("#compose").is_hidden()
    assert page.locator('[data-act="build"], [data-act="studio"]').count() == 0
    page.locator('[data-act="play"]').click()
    wait(page, "() => playing && state.cursor !== null")
    wait(page, "() => !playing && state.cursor === null")
    page.locator('[data-act="again"]').click()
    wait(page, "() => pumping || queue.length")


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_both_languages_on_a_phone(desk, visit, lang):
    """The design decides, also in a browser with the other language."""
    title = {"en": "Wall hook", "zh": "挂钩"}[lang]
    names = {"en": ("Plate", "Hook"), "zh": ("底板", "钩子")}[lang]
    text = plate() + HOOK.format(z=4) + "    d.check('L', t, minimum=2)\n"
    desk.design(
        text.replace("Wall hook", title)
        .replace("'Plate'", f"'{names[0]}'")
        .replace('"Hook"', f'"{names[1]}"')
    )
    address = desk("open", "--no-browser", "--title", title)["canvas"]
    desk("step")
    desk("build")
    phone = {"viewport": {"width": 390, "height": 844}, "has_touch": True}
    if BROWSER != "firefox":
        phone["is_mobile"] = True
    page = visit(address, locale={"en": "zh-CN", "zh": "en-US"}[lang], **phone)
    idle(page)
    assert page.evaluate("document.documentElement.lang")[:2] == lang
    for tab in ("stage", "left", "right"):
        page.locator(f'[data-act="tab:{tab}"]').click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), tab
        words = page.locator("body").inner_text()
        words += page.locator("#compose textarea").get_attribute("placeholder")
        # The switch to the other language is the only word in that language.
        if lang == "en":
            assert not CJK.search(words.replace("中", "")), tab
        else:
            assert not re.search("Parts|Checks|Latest|Front|Publish|Step|Write", words), tab
    page.locator('[data-act="tab:stage"]').click()
    point = spot(page, "plate", [12, -24, 4])
    page.touchscreen.tap(*point)
    page.locator("#popover textarea").wait_for()
    assert beside(page, *point)


def test_the_studio_and_back(desk, visit):
    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"])
    desk.design(plate() + HOOK.format(z=4))
    desk("build")
    idle(page)
    with page.context.expect_page() as opened:
        page.locator('[data-act="studio"]').click()
    studio = visit.watch(opened.value)
    studio.locator("#version", has_text="v001").wait_for()
    studio.locator('[data-act="tool:pin"]').click()
    box = studio.locator("#world").bounding_box()
    studio.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.55)
    studio.locator("#memo").fill("Round this edge")
    studio.locator('[data-act="addNote"]').click()
    page.locator(".bubble", has_text="Round this edge").wait_for()
    assert desk("notes")["notes"][0]["text"] == "Round this edge"
    studio.locator("#param-wall").fill("3")
    with studio.expect_download():  # notes also travel in a file next to the request
        studio.locator('[data-act="apply"]').click()
    studio.locator("#version", has_text="v002").wait_for(timeout=25000 * SLOW)
    assert json.loads((desk.folder / "settings.json").read_text())["params"]["wall"] == 3
    # The link closes the tab. Do not click it directly, because Firefox reports that as a failed click.
    with studio.expect_event("close"):
        studio.evaluate("setTimeout(() => document.getElementById('back').click(), 50)")
    wait(page, "() => state.release?.version === 'v002'")


@pytest.mark.parametrize("size", [(1360, 850), (390, 844)], ids=["desktop", "phone"])
def test_the_studio_file_works_alone(desk, visit, size):
    desk("init", "--example", "gears")
    desk("build")
    page = visit((desk.folder / "index.html").as_uri(), viewport=dict(zip(("width", "height"), size)))
    for tab in ("design", "try", "make"):
        page.locator(f'[data-act="tab:{tab}"]').click()
        page.wait_for_timeout(250)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), tab
        assert not CJK.search(page.locator("main").inner_text()), tab
    page.locator("#printerFamily").select_option("a1-mini")
    with page.expect_download() as download:
        page.locator('[data-act="savePlates"]').click()
    assert Path(download.value.path()).read_bytes()[:2] == b"PK"
    assert page.locator("#back").is_hidden()
    page.locator("#language").click()
    page.locator('[data-act="tab:make"]', has_text="制作").wait_for()


def test_without_a_graphics_card_the_picture_is_simpler(desk, visit):
    """Shadows and smooth edges would take most of the processor's time, and clicks would have to wait."""
    look = "(r) => [r.shadowMap.enabled, r.getContext().getContextAttributes().antialias]"
    page = visit(desk("open", "--no-browser")["canvas"])
    assert page.evaluate(f"({look})(world.renderer)") == [not PLAIN] * 2
    desk.design(plate())
    desk("build")
    page = visit((desk.folder / "index.html").as_uri())
    assert page.evaluate(f"({look})(renderer)") == [not PLAIN] * 2


def test_a_browser_without_3d_says_so(desk, visit):
    script = "HTMLCanvasElement.prototype.getContext = () => null"
    page = visit(desk("open", "--no-browser", "--title", "Wall hook")["canvas"], script)
    page.locator("#empty", has_text="This browser cannot show 3D").wait_for()
    visit.problems.clear()


def test_the_page_names_are_there():
    """The tests above use names from the page scripts. This keeps the list in one place."""
    text = (SKILL / "assets/canvas/canvas.js").read_text(encoding="utf-8")
    for name in ("const state =", "const queue =", "pumping =", "started =", "const world ="):
        assert name in text


def test_another_program_can_draw(desk, visit):
    """The producer in docs/protocol.md, exactly as printed there."""
    text = (SKILL.parents[1] / "docs/protocol.md").read_text(encoding="utf-8")
    (code,) = re.findall(r"^```python\n(.*?)^```", text, re.M | re.S)
    subprocess.run([sys.executable, "-c", code, str(desk.folder)], check=True)
    page = visit(desk("open", "--no-browser")["canvas"])
    idle(page)
    assert page.locator("h1").inner_text() == "A cube"
    assert "20 × 20 × 20 mm" in page.locator("#left li.done").inner_text()
    page.mouse.click(*spot(page, "cube", [20, 10, 10]))
    page.keyboard.type("Rounder")
    page.keyboard.press("Enter")
    page.locator(".bubble").wait_for()
    (note,) = desk("notes")["notes"]
    assert note["part"] == "cube" and note["normal"] == [1, 0, 0]
