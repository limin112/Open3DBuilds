"""The documentation is part of the product: agents do exactly what it says."""

import json
import re
import shlex
import subprocess
import sys

import pytest
from conftest import ROOT, SKILL

PAGES = sorted(
    p
    for p in [
        *SKILL.glob("*.md"),
        *(SKILL / "references").glob("*.md"),
        *ROOT.glob("*.md"),
        *(ROOT / "docs").glob("*.md"),
    ]
)
IDS = [str(p.relative_to(ROOT)) for p in PAGES]


def blocks(path, kind):
    """Code blocks of one language, with the line they start in."""
    text = path.read_text(encoding="utf-8")
    for found in re.finditer(rf"^```{kind}\n(.*?)^```", text, re.M | re.S):
        yield text[: found.start()].count("\n") + 2, found.group(1)


def anchor(title):
    """The way GitHub names a heading."""
    title = re.sub(r"[`*]|\[([^]]*)\]\([^)]*\)", r"\1", title).strip().lower()
    return re.sub(r"[^\w\- ]", "", title).replace(" ", "-")


def test_skill_header():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    _, head, body = text.split("---\n", 2)
    fields = dict(re.findall(r"^(\w[\w-]*): *(.*)$", head, re.M))
    assert fields["name"] == SKILL.name == "open3dbuilds"
    description = json.loads(fields["description"])
    assert 200 < len(description) <= 1024 and "<" not in description
    assert len(json.loads(fields["compatibility"])) <= 500
    assert body.count("\n") < 300, "details belong in references/"


@pytest.mark.parametrize("page", PAGES, ids=IDS)
def test_links(page):
    text = re.sub(r"^```.*?^```", "", page.read_text(encoding="utf-8"), flags=re.M | re.S)
    for target in re.findall(r"\]\(([^)\s]+)\)|(?:src|href)=\"([^\"]+)\"", text):
        target = "".join(target)
        if re.match(r"(https?|mailto):", target):
            continue
        name, _, part = target.partition("#")
        name = name.replace("?raw=true", "")  # GitHub then sends the file instead of a page about it
        path = (page.parent / name).resolve() if name else page
        assert path.exists(), f"{page.name} links to {target}"
        if part:
            titles = re.findall(r"^#+ +(.*)$", path.read_text(encoding="utf-8"), re.M)
            assert part in [anchor(t) for t in titles], f"{page.name} links to {target}"


@pytest.mark.parametrize("page", PAGES, ids=IDS)
def test_commands(page):
    """Every command line in the documentation is accepted by the program."""
    sys.path.insert(0, str(SKILL / "scripts"))
    import cli

    commands = [
        (page.name, line, text.strip())
        for line, block in blocks(page, "sh")
        for text in block.replace("\\\n", " ").splitlines()
        if text.startswith("open3dbuilds ")
    ]
    engine = []
    for _, _, text in commands:
        words = shlex.split(text)[1:]
        parsed = cli.parse(words)  # exits with an error for unknown options
        if parsed.command in cli.DIRECT:
            engine.append(words)
    if engine:
        pytest.importorskip("cadquery")
        code = "import json, sys, engine\nfor words in json.load(sys.stdin): engine.parse(words)"
        done = subprocess.run(
            [sys.executable, "-B", "-c", code],
            input=json.dumps(engine),
            text=True,
            capture_output=True,
            cwd=SKILL / "scripts",
            check=False,
        )
        assert done.returncode == 0, done.stderr[-600:]


@pytest.mark.parametrize("page", PAGES, ids=IDS)
def test_json(page):
    for line, block in blocks(page, "json"):
        for text in block.splitlines() if block.startswith('{"') else [block]:
            try:
                json.loads(text)
            except ValueError as error:
                pytest.fail(f"{page.name}:{line} {error}")


DESIGNS = [
    pytest.param(code, id=f"{page.stem}-line-{line}")
    for page in PAGES
    for line, code in blocks(page, "python")
    if "def build(d)" in code
]


@pytest.mark.parametrize("code", DESIGNS)
def test_designs(desk, code):
    """Every example builds without a complaint."""
    cq = pytest.importorskip("cadquery")
    if ".stress(" in code:
        pytest.importorskip("gmsh")
    if "d.part(" not in code:
        code += "    d.part('body', cq.Workplane().box(10, 10, wall))\n"
        code = "import cadquery as cq\n" + code
    if "plate.step" in code:
        (desk.folder / "inputs").mkdir()
        plate = cq.Workplane().box(40, 60, 4).pushPoints([(0, 22), (0, -22)]).hole(4.5)
        cq.exporters.export(plate, str(desk.folder / "inputs/plate.step"))
    desk.design(code)
    answer = desk("step")
    assert not answer["checks"]["failed"] and not {"overlaps", "warnings"} & set(answer), answer
    assert desk("build")["interference"]["maxOverlap"] <= 0.0001
