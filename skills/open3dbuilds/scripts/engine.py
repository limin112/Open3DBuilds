#!/usr/bin/env python3
"""The CAD engine. cli.py runs it inside the environment described in requirements.txt.

It executes design.py, so only run projects you trust.
"""

import argparse
import importlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path
from types import ModuleType


def numbers(pairs):
    values = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator:
            raise ValueError(f"Use KEY=NUMBER, not {pair!r}")
        values[key.strip()] = float(value)
    return values


class Later(ModuleType):
    """Stands in for a package until something really uses it."""

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        sys.modules.pop(self.__name__, None)
        return getattr(importlib.import_module(self.__name__), name)


def warm(pipe):
    """Load everything once. Systems that check new libraries do it now and not during the first design."""
    with tempfile.TemporaryDirectory() as folder:
        shutil.copyfile(pipe.ROOT / "assets/examples/starter.py", Path(folder) / "design.py")
        report = pipe.build(Path(folder))
    for name in ("gmsh", "skfem"):
        if importlib.util.find_spec(name):
            importlib.import_module(name)
    return {"volume": round(sum(p["volume"] for p in report["parts"]), 3)}


def parse(argv):
    parser = argparse.ArgumentParser(prog="open3dbuilds", description=__doc__)
    parser.add_argument("--debug", action="store_true")
    cmd = parser.add_subparsers(dest="cmd", required=True)
    init = cmd.add_parser("init", help="Create a project from a STEP, STL, OBJ, 3MF, SVG or DXF file")
    init.add_argument("--from-file", type=Path, required=True, metavar="FILE")
    cmd.add_parser("warm", help="Build a small part once to check the installation")
    create = cmd.add_parser("build", help="Create a new revision from a trusted project")
    create.add_argument("--set", action="append", default=[], metavar="KEY=NUMBER")
    machine = create.add_mutually_exclusive_group()
    machine.add_argument("--bed", nargs=3, type=float)
    machine.add_argument(
        "--printer",
        help="Model ID, group ID from printers --groups, common for all listed models, or custom",
    )
    create.add_argument("--nozzle", type=float, help="Nozzle diameter in mm for preflight")
    create.add_argument(
        "--embed-settings",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Embed supported per-part print hints in 3MF (default on for new builds)",
    )
    create.add_argument("--walls", type=int, help="Wall loops for all printed parts")
    create.add_argument("--infill", type=float, help="Sparse infill percent")
    create.add_argument("--layer", type=float, help="Layer height in mm")
    create.add_argument(
        "--default-slicing",
        action="store_true",
        help="Clear global overrides and use design suggestions",
    )
    create.add_argument("--margin", type=float, help="Minimum bed-edge clearance in mm, default 9")
    create.add_argument("--reserve", type=float, help="Extra margin per side of each part, in mm")
    create.add_argument(
        "--exclude",
        nargs=4,
        action="append",
        type=float,
        metavar=("X1", "Y1", "X2", "Y2"),
        help="Additional keep-out from bottom left in mm; repeat to replace the custom list",
    )
    create.add_argument(
        "--clear-exclusions",
        action="store_true",
        help="Clear extra user keep-outs. Built-in exclusions remain.",
    )
    create.add_argument(
        "--assembled",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Keep relative positions of flat, coplanar printed parts",
    )
    mono = create.add_mutually_exclusive_group()
    mono.add_argument(
        "--single-color", metavar="#RRGGBB", help="Ignore design colors on printed plates only"
    )
    mono.add_argument("--design-colors", action="store_true", help="Restore original colors on plates")
    create.add_argument(
        "--color-limit",
        type=int,
        help="Maximum colors per plate, 1 for a single color, 0 for unlimited",
    )
    create.add_argument("--color", action="append", default=[], metavar="PART=#RRGGBB")
    create.add_argument(
        "--only", nargs="+", help="Print these part IDs, or 'all'. Keeps full CAD and BOM."
    )
    create.add_argument("--reset", action="store_true", help="Start from design defaults")
    create.add_argument("--changes", type=Path, help="Apply a viewer changes.json")
    create.add_argument("--from-stdin", action="store_true", help=argparse.SUPPRESS)
    preview = cmd.add_parser("step", help="Run design.py and show the result on the canvas")
    trial = cmd.add_parser("try", help="Run design.py without showing or storing anything")
    trial.add_argument("--limits", action="store_true", help="Also try both ends of every parameter")
    for p in (preview, trial):
        p.add_argument("--set", action="append", default=[], metavar="KEY=NUMBER")
    cmd.add_parser("history", help="List revision metadata")
    restore = cmd.add_parser(
        "restore", help="Branch a revision to a new directory or reuse compatible parameters"
    )
    verify = cmd.add_parser("verify", help="Reopen exported files and check the archive")
    inspect = cmd.add_parser("inspect", help="Read dimensions from existing CAD or mesh data")
    inspect.add_argument("file", type=Path)
    for key in ("thickness", "width", "scale"):
        for sub in (inspect, init):
            sub.add_argument("--" + key, type=float, default=1 if key == "scale" else None)
    test = cmd.add_parser("selftest", help="Run disposable end-to-end checks")
    test.add_argument(
        "--full",
        action="store_true",
        help="Also rebuild all demos and compare elasticity against reference cases",
    )
    listing = cmd.add_parser("printers", help="List printer IDs and effective volumes")
    listing.add_argument("query", nargs="?", default="")
    listing.add_argument(
        "--groups", action="store_true", help="Show families of similar models and their exact IDs"
    )
    listing.add_argument("--full", action="store_true", help="Show nozzles, keep-out areas and sources")
    importer = cmd.add_parser(
        "import-printers", help="Add the models of a slicer on this computer to your own printer list"
    )
    importer.add_argument("profiles", type=Path, help="Its resources/profiles folder")
    importer.add_argument("--label", help="Where the data came from, for example 'OrcaSlicer 2.5.4'")
    check = cmd.add_parser(
        "check-printers", help="Test geometric layout of the latest revision across standard beds"
    )
    check.add_argument("--all", action="store_true", help="Use the extended catalogue")
    slicing = cmd.add_parser(
        "slice-check",
        help="Run a trusted local OrcaSlicer or Bambu Studio on verified plates without printing",
    )
    slicing.add_argument("--engine", choices=("orca", "bambu"), default="orca")
    slicing.add_argument("--binary", type=Path, required=True)
    slicing.add_argument(
        "--profiles", type=Path, required=True, help="Matching resources/profiles JSON directory"
    )
    slicing.add_argument("--printer", help="Required core model id when testing a common layout")
    for name, p in cmd.choices.items():
        if name not in ("inspect", "selftest", "printers", "import-printers", "warm"):
            p.add_argument("project", type=Path)
    restore.add_argument("version")
    restore.add_argument("--to", type=Path)
    verify.add_argument("--version")
    return parser.parse_args(argv)


def main(argv):
    args = parse(argv)
    # Compiled files of the large CAD packages save about a second per run. Keep them out of the skill.
    home = os.environ.get("OPEN3DBUILDS_CACHE") or Path.home() / ".cache" / "open3dbuilds"
    sys.pycache_prefix = str(Path(home) / "pycache")
    # CadQuery loads all of VTK, although only its own display needs that. Saves a second per run.
    sys.modules.setdefault("vtk", Later("vtk"))
    from open3dbuilds import pipeline as pipe

    try:
        if args.cmd == "printers":
            from open3dbuilds.printers import lookup

            found = lookup(args.query, args.groups)
            if args.full:
                return found
            return {
                key: " · ".join(
                    [q["name"], "{:g} × {:g} × {:g} mm".format(*q["bed"]), *q.get("models", [])]
                )
                for key, q in found.items()
            }
        if args.cmd == "import-printers":
            from open3dbuilds.import_profiles import import_printers

            return import_printers(args.profiles, args.label)
        if args.cmd == "warm":
            return warm(pipe)
        if args.cmd == "selftest":
            from open3dbuilds.selftest import run

            return run(args.full)
        if args.cmd == "inspect":
            from open3dbuilds.imports import inspect_file

            return inspect_file(args.file, scale=args.scale, width=args.width, thickness=args.thickness)
        project = args.project.resolve()
        if args.cmd == "slice-check":
            from open3dbuilds.slicer import check as slice_check

            return slice_check(project, args.printer, args.engine, args.binary, args.profiles)
        if args.cmd == "check-printers":
            from open3dbuilds.printers import fit_report

            pipe.verify(project)
            r = pipe.read_json(pipe.versions(project)[-1] / "files/report.json")
            return fit_report(r, args.all)
        if args.cmd == "init":
            from open3dbuilds.imports import init_file

            return init_file(
                project, args.from_file, scale=args.scale, thickness=args.thickness, width=args.width
            )
        if args.cmd == "history":
            return pipe.summary(project)
        if args.cmd == "verify":
            return pipe.verify(project, args.version)
        if args.cmd in ("step", "try"):
            from open3dbuilds.step import attempt, step

            patch = {"params": numbers(args.set)} if args.set else None
            return step(project, patch) if args.cmd == "step" else attempt(project, patch, args.limits)
        if args.cmd == "restore":
            if args.to:
                old = next((p for p in pipe.versions(project) if p.name == args.version), None)
                if not old:
                    raise ValueError("Unknown version")
                pipe.verify(project, args.version)
                shutil.copytree(old / "files/source", args.to)
                return {"restored": args.version, "project": str(args.to.resolve())}
            result = pipe.build(project, restore=args.version)
        if args.cmd == "build":
            req = (
                json.load(sys.stdin)
                if args.from_stdin
                else pipe.read_json(args.changes)
                if args.changes
                else {}
            )
            if req and not req.get("base"):
                raise ValueError("A change request needs the base revision")
            patch = req.get("changes", {})
            if args.set:
                patch["params"] = {**patch.get("params", {}), **numbers(args.set)}
            if args.bed:
                patch.update(bed=args.bed, printer="custom")
            if args.printer:
                from open3dbuilds.printers import printer_id

                patch["printer"] = printer_id(args.printer)
            if args.embed_settings is not None:
                patch["embedSettings"] = args.embed_settings
            for argument in ("nozzle", "reserve", "margin", "assembled"):
                value = getattr(args, argument)
                if value is not None:
                    patch[argument] = value
            overrides = {
                k: getattr(args, k) for k in ("walls", "infill", "layer") if getattr(args, k) is not None
            }
            if overrides or args.default_slicing:
                current = (
                    {}
                    if args.reset or args.default_slicing
                    else patch.get(
                        "sliceOverrides", pipe.saved_settings(project).get("sliceOverrides", {})
                    )
                )
                patch["sliceOverrides"] = {**current, **overrides}
            if args.exclude or args.clear_exclusions:
                patch["keepouts"] = args.exclude or []
            if args.single_color or args.design_colors:
                patch["singleColor"] = args.single_color
            if args.color_limit is not None:
                patch["colorLimit"] = args.color_limit
            if args.only:
                patch["printIds"] = None if args.only == ["all"] else args.only
            if args.color:
                overrides = {} if args.reset else pipe.saved_settings(project).get("colors", {})
                overrides.update(patch.get("colors", {}))
                overrides.update(s.split("=", 1) for s in args.color)
                patch["colors"] = overrides
            if req.get("comments"):
                print(
                    "Review the point comments separately. They are not automatic geometry edits.",
                    file=sys.stderr,
                )
            result = pipe.build(
                project, patch, base=req.get("base"), restore=req.get("restore"), reset=args.reset
            )
        return {
            "version": result["version"],
            "view": str(project / "index.html"),
            "kit": str(project / "versions" / result["version"] / "kit.zip"),
            "parts": len([p for p in result["parts"] if p["process"] != "reference"]),
            "plates": result["beds"],
            "machine": result["machine"]["name"] if result["beds"] else None,
            "pinned": {k: result["params"][k]["value"] for k in result["settings"].get("pinned", [])},
            "printWarnings": result["printWarnings"],
            "interference": result["interference"],
            "scenarios": [
                dict(label=q["driver"]["label"], **q["interference"]) for q in result["scenes"]
            ],
            "studies": result["studies"],
        }
    except Exception as exc:
        if args.debug:
            traceback.print_exc()
        raise SystemExit(f"{type(exc).__name__}: {exc}") from exc


if __name__ == "__main__":
    result = main(sys.argv[1:])
    if result is not None:
        print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))
        if isinstance(result, dict) and result.get("ok") is False:
            sys.exit(1)
