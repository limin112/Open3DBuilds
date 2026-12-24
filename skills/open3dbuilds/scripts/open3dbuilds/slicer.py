"""Optional, local-only slicer smoke test. Never starts a print or delivers toolpaths."""

import hashlib
import json
import math
import os
import re
import subprocess
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .printers import bundled, catalog, printer_id


def first(value):
    return next(iter(value), None) if isinstance(value, list) else value


@cache
def records(root, vendor, kind):
    directory = root / vendor / kind
    found = {}
    for path in sorted(directory.rglob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if data.get("type") == kind and data.get("name"):
            found[data["name"]] = data
    return found


@cache
def resolve(root, vendor, kind, name, stack=()):
    if name in stack or len(stack) > 32:
        raise ValueError(f"Cyclic or excessive profile inheritance at {name}")
    raw = records(root, vendor, kind).get(name)
    if not raw:
        if kind == "filament" and vendor != "OrcaFilamentLibrary":
            return resolve(root, "OrcaFilamentLibrary", kind, name, stack)
        raise KeyError(name)
    base = raw.get("inherits")
    obj = dict(resolve(root, vendor, kind, base, (*stack, name))) if base else {}
    for child in raw.get("include", []):
        values = resolve(root, vendor, kind, child, (*stack, name))
        obj.update(
            {
                k: v
                for k, v in values.items()
                if k not in ("name", "type", "instantiation", "from", "inherits", "include")
            }
        )
    obj.update(raw)
    obj.pop("inherits", None)
    obj.pop("include", None)
    return obj


def vendor_for(key):
    item = catalog()[key]
    return "BBL" if item["brand"] == "Bambu Lab" else item["brand"]


def named_profile(root, key, nozzle):
    vendor = vendor_for(key)
    name = catalog()[key]["name"]
    matches = []
    for n, item in records(root, vendor, "machine").items():
        if str(item.get("instantiation", "")).lower() != "true":
            continue
        try:
            m = resolve(root, vendor, "machine", n)
        except KeyError:
            continue
        if (
            m.get("printer_model") != name
            or float(str(first(m.get("nozzle_diameter")) or 0).split(",")[0]) != nozzle
        ):
            continue
        matches.append(m)
    if not matches:
        raise ValueError(f"No matching machine in plain JSON profiles for {name} / {nozzle:g} mm")
    for exact in (f"{name} {nozzle:g} nozzle", f"{name} ({nozzle:g} nozzle)"):
        for m in matches:
            if m["name"] == exact:
                return m
    if len(matches) > 1:
        raise ValueError(
            f"Multiple machine profiles for {name}. Select the exact variant in your slicer."
        )
    return matches[0]


def active_filament(profile):
    """Ignore disabled/dummy tool slots even when their material type is PLA."""

    def values(key):
        result = []
        v = profile.get(key, [])
        for item in v if isinstance(v, list) else [v]:
            result.extend(float(raw) for raw in re.split(r"[,;]", str(item)))
        return result

    try:
        flow = values("filament_flow_ratio")
        nozzle = values("nozzle_temperature")
        initial = values("nozzle_temperature_initial_layer")
        low = values("nozzle_temperature_range_low")
        high = values("nozzle_temperature_range_high")
    except (ValueError, TypeError):
        return False
    if not (flow and nozzle and initial) or re.search(
        r"\b(disabled|désactivé|inactive)\b", profile.get("name", ""), re.IGNORECASE
    ):
        return False
    if not all(math.isfinite(x) and x > 0 for x in flow + nozzle + initial):
        return False
    return (not low or min(nozzle + initial) >= min(low)) and (
        not high or max(nozzle + initial) <= max(high)
    )


def preset(root, key, nozzle=0.4, material="PLA"):
    """Only use a declared default or a profile explicitly listing this printer."""
    vendor = vendor_for(key)
    m = named_profile(root, key, nozzle)

    def compatible(kind):
        for n, item in records(root, vendor, kind).items():
            if str(item.get("instantiation", "")).lower() != "true":
                continue
            if m["name"] not in (item.get("compatible_printers") or []):
                continue
            try:
                yield resolve(root, vendor, kind, n)
            except KeyError:
                continue

    def default(kind, setting):
        names = m.get(setting) or []
        if isinstance(names, str):
            names = names.split(";")
        for raw in names:
            for n in raw.split(";"):
                if not n.strip():
                    continue
                try:
                    v = resolve(root, vendor, kind, n.strip())
                except KeyError:
                    continue
                if v.get("compatible_printers") and m["name"] not in v["compatible_printers"]:
                    continue
                yield v

    def match(f):
        return active_filament(f) and str(first(f.get("filament_type"))).upper() in (
            {"PLA", "PLA BASIC"} if material == "PLA" else {material}
        )

    p = next(default("process", "default_print_profile"), None)
    if not p:
        p = min(
            compatible("process"),
            key=lambda q: (
                abs(float(q.get("layer_height", 10)) - 0.2),
                "standard" not in q["name"].lower(),
                q["name"],
            ),
            default=None,
        )
    f = next((a for a in default("filament", "default_filament_profile") if match(a)), None)
    if not f:
        f = min(
            (q for q in compatible("filament") if match(q)),
            key=lambda q: ("generic" not in q["name"].lower(), len(q["name"]), q["name"]),
            default=None,
        )
    if not p or not f:
        raise ValueError(
            f"No declared {'process' if not p else material + ' filament'} profile for {m['name']}"
        )
    return tuple(dict(v) for v in (m, p, f))


def overrides(p, opts):
    if "walls" in opts:
        p["wall_loops"] = str(opts["walls"])
    if "infill" in opts:
        p["sparse_infill_density"] = f"{opts['infill']:g}%"
    if "layer" in opts:
        p["layer_height"] = str(opts["layer"])


def run_slice(binary, engine, profiles, source, expected, options=None):
    """Use only trusted local applications and manufacturer profiles. No post-processors."""
    m, p, f = map(dict, profiles)
    if not active_filament(f):
        raise ValueError(
            "Inactive or inconsistent filament profile. Select an active preset in the slicer."
        )
    overrides(p, options or {})
    with TemporaryDirectory(prefix="builds-slice-") as tmp:
        work = Path(tmp)
        (work / "data").mkdir()
        (work / "home").mkdir()
        for name, obj in (("machine", m), ("print", p), ("filament", f)):
            for field in list(obj):
                if "post_process" in field:
                    obj.pop(field)
            (work / (name + ".json")).write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        target = work / "plate.3mf"
        target.write_bytes(source.read_bytes())
        row = {
            "printer": m["name"],
            "process": p["name"],
            "filament": f["name"],
            "file": source.name,
            "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
            "ok": False,
        }
        args = [
            str(binary),
            "--debug",
            "3",
            "--datadir",
            str(work / "data"),
            "--load-settings",
            "machine.json;print.json",
            "--load-filaments",
            "filament.json",
            "--arrange",
            "0",
            "--orient",
            "0",
            "--slice",
            "0",
            "--outputdir",
            str(work),
            "--export-3mf",
            "sliced.3mf",
        ]
        if engine == "orca":
            args.extend(["--strict", "--export-statistics"])
        args.append(str(target))
        env = {
            **os.environ,
            "HOME": str(work / "home"),
            "XDG_CONFIG_HOME": str(work / "home"),
            "USERPROFILE": str(work / "home"),
            "APPDATA": str(work / "home"),
            "LOCALAPPDATA": str(work / "home"),
        }
        try:
            proc = subprocess.run(
                args,
                check=False,
                env=env,
                cwd=work,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=300,
            )
        except subprocess.TimeoutExpired:
            return dict(row, error="Slicer timed out")
        row["exit"] = proc.returncode
        if proc.returncode:
            log = proc.stdout.decode("utf-8", errors="replace")
            if (work / "00000.log").is_file():
                log += "\n" + (work / "00000.log").read_text(encoding="utf-8", errors="replace")
            signals = (
                "unprintable area",
                "too close to",
                "outside the",
                "partly inside",
                "critical slicing warning",
                "slicing failed",
                "not compatible",
                "cannot slice",
                "invalid parameter",
                "error when",
                "error code",
                "failed to load",
                "exceeds the",
                "is not supported",
                "failed to parse",
                "slicing error",
            )
            lines = [s for s in log.splitlines() if any(x in s.lower() for x in signals)]
            safe = next(
                (s.strip()[:340] for s in reversed(lines) if "/" not in s and "\\" not in s),
                "Inspect the plate in the slicer. Check profile compatibility, keep-outs and support.",
            )
            return dict(row, error=safe)
        output = work / "plate_1.gcode"
        if not output.is_file():
            return dict(row, error="Missing text toolpath")
        config = {}
        layers = 0
        paths = 0
        # Header/footer fields only. G-code is discarded with the temporary directory.
        with output.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                if line.startswith(("; CHANGE_LAYER", ";LAYER_CHANGE")):
                    layers += 1
                if line.startswith(("G1 X", "G1 Y", "G2 X", "G3 X")) and re.search(
                    r" E(?:[1-9]\d*|0?\.\d*[1-9])", line
                ):
                    paths += 1
                if line.startswith("; ") and " = " in line:
                    k, _, value = line[2:].partition(" = ")
                    if k in (
                        "printer_model",
                        "nozzle_diameter",
                        "filament_type",
                        "layer_height",
                        "sparse_infill_density",
                        "wall_loops",
                        "enable_support",
                    ):
                        config[k] = value.strip()
        row.update(settings=config, extrusions=paths, layers=layers)
        if paths < 1 or layers < 1 or m.get("printer_model") != config.get("printer_model"):
            return dict(row, error="Missing layers, deposition moves, or matching printer ID")
        try:
            actual_nozzle = float(str(first(m["nozzle_diameter"])).split(",")[0])
            if float(re.split(r"[,;]", config["nozzle_diameter"])[0]) != actual_nozzle or float(
                config["layer_height"]
            ) != float(p["layer_height"]):
                return dict(row, error="Nozzle or layer mismatch")
            if re.split(r"[,;]", config["filament_type"])[0].strip('"') != first(f["filament_type"]):
                return dict(row, error="Filament mismatch")
            for option, k in (("infill", "sparse_infill_density"), ("walls", "wall_loops")):
                if option in (options or {}) and float(config[k].strip("%")) != float(options[option]):
                    return dict(row, error="Process override mismatch")
        except (ValueError, KeyError, TypeError):
            return dict(row, error="Missing or invalid effective slicer settings")
        if engine == "orca":
            stat = work / "plate_1.statistics.json"
            if not stat.is_file():
                return dict(row, error="Missing OrcaSlicer statistics")
            data = json.loads(stat.read_text(encoding="utf-8"))
            actual = [v["name"] for v in data["objects"] if v["volume"] > 0]
            if sorted(actual) != sorted(expected) or data["summary"]["layer_count"] < 1:
                return dict(row, error="Part list changed or a zero-volume object was dropped")
            row.update(parts=actual, grams=data["summary"]["weight"])
        return dict(row, ok=True)


def check(project, key, engine, binary, root):
    from . import pipeline as pipe

    pipe.verify(project)
    saved = pipe.versions(project)[-1] / "files"
    report = pipe.read_json(saved / "report.json")
    if not report["beds"]:
        raise ValueError("No printed objects")
    if report["settings"] != pipe.saved_settings(project) or report["sourceHash"] != pipe.fingerprint(
        project
    ):
        raise ValueError("Rebuild changed files before checking the latest plates")
    original = report.get("machine", {}).get("id")
    key = printer_id(key or original)
    if key not in catalog() or not (original == key or original == "common" and key in bundled()):
        raise ValueError(
            "Select a listed printer with --printer for a common layout. Rebuild other layouts for the requested printer first."
        )
    binary, root = binary.expanduser().resolve(strict=True), root.expanduser().resolve(strict=True)
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise ValueError("Supply the trusted slicer executable")
    if not root.is_dir():
        raise ValueError(
            "Supply resources/profiles with plain JSON machine, process and filament subfolders"
        )
    rows = []
    for i in range(1, report["beds"] + 1):
        jobs = [v for v in report["parts"] if v.get("bed") == i]
        source = saved / f"plate-{i:02d}.3mf"
        with ZipFile(source) as z:
            tree = ET.fromstring(z.read("3D/3dmodel.model"))
            if sorted(o.get("name") for o in tree.findall(".//{*}object")) != sorted(
                a["id"] for a in jobs
            ):
                raise ValueError("Plate contents differ from the manifest")
        chosen = preset(root, key, report["machine"]["nozzle"], jobs[0]["material"].upper())
        rows.append(
            run_slice(
                binary,
                engine,
                chosen,
                source,
                [q["id"] for q in jobs],
                report["settings"].get("sliceOverrides"),
            )
        )
    return {
        "ok": all(r["ok"] for r in rows),
        "engine": engine,
        "printer": key,
        "version": report["version"],
        "plates": rows,
        "scope": "Single-filament software test using the declared process and any explicit overrides. Check supports, adhesion and tolerances separately. No hardware test.",
    }
