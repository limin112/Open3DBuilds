"""Printer selection and preflight. Geometry only, no machine control or slicer commands."""

import json
import math
import os
import re
from functools import cache
from pathlib import Path

# Families offered first in the CLI and the workbench. Everything else is one search away.
GROUPS = (
    ("bambu-256", "Bambu Lab A1 / P1 / P2 / X1", ("a1", "p1p", "p1s", "p2s", "x1c", "x1e")),
    ("a1-mini", "Bambu Lab A1 mini", ("a1-mini",)),
    ("prusa", "Prusa MK4S / CORE One", ("mk4s", "core-one")),
    (
        "creality-220",
        "Creality Ender-3 V3 / K1",
        ("ender-3-v3-se", "ender-3-v3-ke", "k1", "k1c", "k1-se"),
    ),
)
CORE = tuple(key for _, _, members in GROUPS for key in members)
HANGING = 15  # mm² of free surface that is worth a hint. printers.js uses the same value


def user_catalog():
    """Models the user imported from their own slicer. Never part of the distributed skill."""
    home = os.environ.get("OPEN3DBUILDS_HOME")
    return (Path(home) if home else Path.home() / ".config/open3dbuilds") / "printers.json"


@cache
def bundled():
    path = Path(__file__).resolve().parents[2] / "assets/printers.json"
    return json.loads(path.read_text(encoding="utf-8"))["machines"]


@cache
def catalog():
    machines = {k: {"nozzles": [], **m} for k, m in bundled().items()}
    extra = user_catalog()
    if extra.is_file():
        data = json.loads(extra.read_text(encoding="utf-8"))
        for key, m in data["machines"].items():
            machines[key] = {"nozzles": [], "source": data.get("source", "imported"), **m}
    return machines


def menu():
    return [{"id": key, "title": title, "models": list(ids)} for key, title, ids in GROUPS]


def shared_profile(title, brand, ids):
    """Conservative intersection in one coordinate system. Never average usable areas."""
    models = [{"nozzles": [], **bundled()[k]} for k in ids]
    if any(m.get("origin", [0, 0]) != [0, 0] for m in models):
        raise ValueError(f"{title} needs an explicit coordinate mapping")
    bed = [min(axis) for axis in zip(*(m["bed"] for m in models), strict=True)]
    # An empty list means the maker's page did not state a full list, so it cannot narrow anything.
    stated = [set(m["nozzles"]) for m in models if m["nozzles"]]
    nozzles = sorted(set.intersection(*stated)) if stated else []
    if stated and not nozzles:
        raise ValueError(f"No shared nozzle setting for {title}")
    blocked = []
    for m in models:
        for x, y, right, top in m.get("exclude", []):
            rect = [max(0, x), max(0, y), min(bed[0], right), min(bed[1], top)]
            if rect[0] < rect[2] and rect[1] < rect[3] and rect not in blocked:
                blocked.append(rect)
    return {
        "name": title,
        "brand": brand,
        "members": list(ids),
        "bed": bed,
        "nozzles": nozzles,
        "exclude": blocked,
        "source": "intersection of the listed models",
    }


@cache
def group_profiles():
    return {
        key: shared_profile(title, bundled()[ids[0]]["brand"], ids)
        for key, title, ids in GROUPS
        if len(ids) > 1
    }


@cache
def common_profile():
    """Fits every bundled model, so an unspecified printer never produces an unprintable plate."""
    profile = shared_profile("Any listed printer", "", tuple(bundled()))
    profile.pop("members")
    return {**profile, "covers": len(bundled())}


def presets():
    return {"common": common_profile(), **group_profiles(), **catalog()}


def compact(value):
    value = re.sub(r"[\s\-_/、，,·]|或", "", value.casefold())
    return (
        value.replace("拓竹", "bambu")
        .replace("bambulab", "bambu")
        .replace("创想三维", "creality")
        .replace("爱乐酷", "elegoo")
    )


def lookup(query="", groups_only=False):
    items = presets()
    if groups_only:
        items = {g["id"]: {**items[g["id"]], "title": g["title"], "models": g["models"]} for g in menu()}
    needle = compact(query)
    return {
        k: info
        for k, info in items.items()
        if any(
            needle in compact(value)
            for value in (
                k,
                info["name"],
                info["brand"],
                info["brand"] + k,
                info.get("title", ""),
                *info.get("models", []),
            )
        )
    }


def hanging(area, start, t=lambda zh, en: en):
    """A hint about surfaces that need a bridge or supports. Small ones print anyway."""
    if area < HANGING:
        return None
    return t(
        f"离床 {start:.1f} mm 起有 {area:.0f} mm² 悬空面，检查桥接和支撑",
        f"{area:.0f} mm² hang free from {start:.1f} mm above the bed, check bridges and supports",
    )


def printer_id(key):
    if not isinstance(key, str):
        raise TypeError("Invalid printer id")
    key = key.strip().lower()
    if key in ("custom", "common") or key in catalog() or key in group_profiles():
        return key
    needle = compact(key)
    if needle in {p + s for p in ("", "bambu") for s in ("p1", "x1", "p1系列", "x1系列", "a1p1x1")}:
        return "bambu-256"
    found = [
        k
        for k, q in presets().items()
        if needle in (compact(k), compact(q["name"]), compact(q["brand"] + k))
    ]
    if not found:
        found = [
            k
            for k, q in catalog().items()
            if needle and needle == compact(q["name"]).removeprefix(compact(q["brand"]))
        ]
    if len(found) != 1:
        raise ValueError(
            f"Unknown printer {key!r}. Use printers to list supported models, or --bed X Y Z."
        )
    return found[0]


def numeric(x):
    return type(x) in (float, int) and math.isfinite(x)


def configure(settings, default_bed=None):
    key = printer_id(
        settings.get("printer", "custom" if "bed" in settings or default_bed is not None else "common")
    )
    if key == "custom":
        size = settings.get("bed", default_bed)
        if (
            not isinstance(size, (list, tuple))
            or len(size) != 3
            or not all(numeric(v) and 1 <= v <= 5000 for v in size)
        ):
            raise ValueError("Custom bed requires X Y Z between 1 and 5000 mm")
        record = {"name": "Custom rectangular bed", "brand": "", "bed": list(size), "nozzles": []}
    else:
        record = presets()[key]
    w, h, _ = record["bed"]
    blocked = settings.get("keepouts", [])
    if not isinstance(blocked, list) or len(blocked) > 24:
        raise ValueError("Use a list of up to 24 extra keep-out rectangles")
    for a in blocked:
        if (
            not isinstance(a, (list, tuple))
            or len(a) != 4
            or not all(numeric(v) for v in a)
            or not (0 <= a[0] < a[2] <= w and 0 <= a[1] < a[3] <= h)
        ):
            raise ValueError(
                f"Invalid keep-out {a}. Use x_min y_min x_max y_max measured from the lower-left of the bed."
            )
    nozzle = settings.get("nozzle")
    options = record["nozzles"]
    if nozzle is None:
        nozzle = 0.4 if not options or 0.4 in options else min(options, key=lambda a: abs(a - 0.4))
    if not numeric(nozzle) or not 0.05 <= nozzle <= 5 or (options and nozzle not in options):
        raise ValueError(f"{record['name']}: nozzle {nozzle} mm not listed. Available {options}")
    margin = settings.get("margin", 9)
    if not numeric(margin) or not 0 <= margin <= 100:
        raise ValueError("Set margin between 0 and 100 mm")
    brim = settings.get("reserve", 0)
    if not numeric(brim) or not 0 <= brim <= 60:
        raise ValueError("Reserve 0–60 mm per side for additional first-layer features")
    overrides = settings.get("sliceOverrides", {})
    if not isinstance(overrides, dict) or set(overrides) - {"walls", "infill", "layer"}:
        raise ValueError("Use only walls, infill and layer in sliceOverrides")
    if "walls" in overrides and (
        type(overrides["walls"]) is not int or not 1 <= overrides["walls"] <= 100
    ):
        raise ValueError("Wall count must be an integer from 1 to 100")
    if "infill" in overrides and (
        not numeric(overrides["infill"]) or not 0 <= overrides["infill"] <= 100
    ):
        raise ValueError("Infill must be between 0 and 100 percent")
    if "layer" in overrides and (not numeric(overrides["layer"]) or not 0.01 <= overrides["layer"] <= 2):
        raise ValueError("Layer height must be 0.01 to 2 mm")
    mono = settings.get("singleColor")
    if mono is not None and (not isinstance(mono, str) or not re.fullmatch("#[0-9A-Fa-f]{6}", mono)):
        raise ValueError("Use #RRGGBB for singleColor, or null to keep design colors")
    if not isinstance(settings.setdefault("embedSettings", True), bool):
        raise TypeError("embedSettings must be boolean")
    if not isinstance(settings.get("assembled", False), bool):
        raise TypeError("assembled must be boolean")
    settings.update(printer=key, bed=record["bed"].copy(), nozzle=nozzle, reserve=brim, margin=margin)
    return {
        **record,
        "id": key,
        "nozzle": nozzle,
        "reserve": brim,
        "margin": margin,
        "exclude": record.get("exclude", []) + blocked,
        "origin": record.get("origin", [0, 0]),
        "source": record.get("source", "manual"),
    }


def updated(previous, patch):
    """A printer change must not silently retain another machine's restrictions."""
    opts = {**previous, **patch}
    if "bed" in patch and "printer" not in patch:
        opts["printer"] = "custom"
    if opts.get("printer") != previous.get("printer"):
        for k in ("nozzle", "keepouts"):
            if k not in patch:
                opts.pop(k, None)
    return opts


def preflight(jobs, settings, machine, t):
    """Hints for the slicer step. t picks the language: t(chinese, english)."""
    warnings = []
    if machine["margin"] + machine["reserve"] < 9:
        warnings.append(
            t(
                "边缘预留不足 9 mm，复查裙边、外扩边缘和切片路径。",
                "The margin is below 9 mm. Check skirt, brim and toolpaths near the edge.",
            )
        )
    if settings.get("assembled"):
        warnings.append(
            t(
                "保持原位会保留件间距离。先确认运动副不会粘连，切片器中禁止自动排布。",
                "Parts keep their assembled gaps. Check that joints will not fuse, and do not auto-arrange.",
            )
        )
    if machine.get("members"):
        warnings.append(
            t(
                "按组内共用范围排盘，切片时请选择具体型号并确认喷嘴。",
                "Plates use the area shared by this printer family. Choose the exact model and nozzle "
                "in your slicer.",
            )
        )
    if machine["id"] == "custom":
        warnings.append(
            t(
                "自定义床面，需按实际机型核对原点、夹具、擦嘴区和有效高度。",
                "Custom bed. Check origin, clips, wipe area and usable height of your machine.",
            )
        )
    if machine.get("limited"):
        warnings.append(
            t(
                "异形床或多种配置共用保守范围，核对实际切片器中的原点与可用区域。",
                "This printer has several setups and uses a cautious shared area. Compare origin and "
                "usable area with your slicer.",
            )
        )
    if settings.get("printIds"):
        warnings.append(
            t(
                "只排入选中件。装配仍需其他零件。",
                "Only the chosen parts are on the plates. The assembly needs the rest.",
            )
        )
    if any(
        len({p.get("plateColor", p["color"]) for p in jobs if p.get("bed") == i}) > 1
        for i in {p.get("bed") for p in jobs}
    ):
        warnings.append(
            t(
                "同盘有多色。确认耗材映射和换料空间，单料机器可选统一用色或每盘一色。",
                "Several colors on one plate. Check filament mapping and purge space, or use one color "
                "per plate.",
            )
        )
    for p in jobs:
        a = p.get("contactArea", 0)
        hints = []
        if a < 1e-4:
            hints.append(
                t(
                    "无可靠首层平面，调整朝向或加支撑",
                    "no flat first layer, turn the part or add supports",
                )
            )
        elif a < 30:
            hints.append(t("首层接触小，复核附着和外扩边缘", "small first layer, consider a brim"))
        if hint := hanging(p.get("overhangArea", 0), p.get("overhangStart", 0), t):
            hints.append(hint)
        if p["stock"][2] > machine["bed"][2] * 0.96:
            hints.append(
                t(
                    "接近机型的标称高度，确认实机可用高度",
                    "close to the rated height, check the real limit",
                )
            )
        if p.get("setup") and p["setup"]["layer"] > machine["nozzle"] * 0.8:
            hints.append(
                t(
                    "建议层高超过喷嘴直径的 80%，已略过该层高，先调整切片配置",
                    "layer height above 80% of the nozzle was left out, adjust it first",
                )
            )
        if hints:
            warnings.append(p["label"] + " · " + t("，", ", ").join(hints))
    return warnings


def fit_report(report, all_models=False):
    from .geometry import layout

    items = catalog()
    rows = []
    for key in items if all_models else CORE:
        cfg = updated(report["settings"], {"printer": key, "keepouts": [], "nozzle": None})
        machine = configure(cfg)
        jobs = [
            {**p, "plateColor": cfg.get("singleColor") or p["color"]}
            for p in report["parts"]
            if p["process"] == "print" and (not cfg.get("printIds") or p["id"] in cfg["printIds"])
        ]
        if not jobs:
            raise ValueError("No printed parts")
        try:
            count, _plan = layout(jobs, cfg, report["gap"], machine)
            rows.append({"id": key, "name": items[key]["name"], "plates": count})
        except ValueError as e:
            rows.append({"id": key, "name": items[key]["name"], "error": str(e)})
    return {
        "version": report["version"],
        "scope": "Geometry only. Default nozzle. No extra custom keep-outs or slicer validation.",
        "checked": len(rows),
        "fit": sum("plates" in row for row in rows),
        "results": rows,
    }
