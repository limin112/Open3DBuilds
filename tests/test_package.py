"""What people download: one version everywhere, complete manifests, licenses in both places."""

import json
import re
import struct

import pytest
from conftest import ROOT, SKILL


def read(path):
    return path.read_text(encoding="utf-8")


def test_one_version():
    plugin = json.loads(read(ROOT / ".claude-plugin/plugin.json"))["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", plugin)
    assert f'__version__ = "{plugin}"' in read(SKILL / "scripts/open3dbuilds/__init__.py")
    assert re.search(r'^  version: "(.*)"$', read(SKILL / "SKILL.md"), re.M).group(1) == plugin
    assert re.search(r"^## (\S+?),? ", read(ROOT / "CHANGELOG.md"), re.M).group(1) == plugin


def test_manifests():
    plugin = json.loads(read(ROOT / ".claude-plugin/plugin.json"))
    market = json.loads(read(ROOT / ".claude-plugin/marketplace.json"))
    (entry,) = market["plugins"]
    assert plugin["name"] == entry["name"] == market["name"] == SKILL.name
    assert plugin["description"] == entry["description"]
    assert (ROOT / entry["source"] / "skills" / SKILL.name / "SKILL.md").is_file()


def test_codex_manifest():
    text = read(SKILL / "agents/openai.yaml")
    fields = dict(re.findall(r'^  (\w+): "(.*)"$', text, re.M))
    assert 25 <= len(fields["short_description"]) <= 80
    assert f"${SKILL.name} " in fields["default_prompt"]
    for key in ("icon_small", "icon_large"):
        assert (SKILL / fields[key]).is_file(), fields[key]


@pytest.mark.parametrize("icon", [ROOT / ".claude-plugin/icon.png", SKILL / "assets/icon.png"], ids=str)
def test_icons_are_square(icon):
    head = icon.read_bytes()[:24]
    width, height = struct.unpack(">II", head[16:])
    assert head.startswith(b"\x89PNG") and width == height >= 512


def test_the_skill_folder_carries_its_license():
    """People copy only this folder."""
    assert (SKILL / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()


def test_both_readmes_say_the_same():
    """The same sections, commands and links in both languages."""

    def shape(name):
        text = read(ROOT / name)
        code = [
            re.sub(r'--title "[^"]*"', "--title", body)
            for kind, body in re.findall(r"^```(\w*)\n(.*?)^```$", text, re.M | re.S)
            if kind != "mermaid"
        ]
        links = [t for t in re.findall(r"\]\(([^)]+)\)", text) if not t.startswith("docs/images/")]
        return [len(h) for h in re.findall(r"^(#+) ", text, re.M)], code, links

    english, chinese = shape("README.md"), shape("README.zh-CN.md")
    assert english[:2] == chinese[:2]
    missing = set(english[2]) ^ set(chinese[2])
    assert missing <= {
        "skills/open3dbuilds/SKILL.md",
        "skills/open3dbuilds/references/design.md",
        "skills/open3dbuilds/references/printers.md",
    }


def test_the_workflow_runs_every_test_without_the_engine():
    """A new test file for the standard library has to be added to the workflow and the guide."""
    plain = {"test_protocol.py", "test_server.py", "test_cli.py", "test_setup.py", "test_package.py"}
    for name in (".github/workflows/test.yml", "CONTRIBUTING.md", "ruff.toml"):
        assert plain <= set(re.findall(r"tests/(test_\w+\.py)", read(ROOT / name))), name


def test_nothing_personal_or_unfinished():
    """No paths of the computer it was written on, no leftovers."""
    kinds = {".md", ".py", ".js", ".css", ".html", ".json", ".yaml", ".yml", ".toml", ".mjs", ".txt"}
    for path in ROOT.rglob("*"):
        parts = path.relative_to(ROOT).parts
        if path.suffix not in kinds or {"node_modules", ".git", ".live"} & set(parts):
            continue
        if path.name in ("viewer.min.js", "test_package.py") or not path.is_file():
            continue
        found = re.search(
            r"/Users/(?!you\b|me\b)\w+|/home/(?!you\b|me\b)\w+|\bTODO\b|\bFIXME\b", read(path)
        )
        assert not found, f"{path.relative_to(ROOT)}: {found.group(0)}"
