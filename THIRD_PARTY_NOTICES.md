# Software and data from others

Open3DBuilds is licensed under the [Apache License 2.0](LICENSE). This page lists what comes from other projects.

## Included in this repository

`skills/open3dbuilds/assets/viewer/viewer.min.js` is a bundle of three libraries. Their license texts are in [NOTICE.txt](skills/open3dbuilds/assets/viewer/NOTICE.txt) next to it, and in every page that Open3DBuilds writes.

| Library | Version | License |
| --- | --- | --- |
| [three.js](https://github.com/mrdoob/three.js) | 0.180.0 | MIT |
| [cannon-es](https://github.com/pmndrs/cannon-es) | 0.20.0 | MIT |
| [fflate](https://github.com/101arrowz/fflate) | 0.8.2 | MIT |

[CONTRIBUTING.md](CONTRIBUTING.md#the-bundled-libraries) explains how to rebuild the file and compare it.

## Installed on the first use

These packages are not part of this repository. The setup downloads them from the Python Package Index to the computer of the person who uses the skill. `skills/open3dbuilds/scripts/requirements.txt` has the complete list with versions and checksums. The most important ones:

| Package | License |
| --- | --- |
| [CadQuery](https://github.com/CadQuery/cadquery), [cadquery-ocp](https://github.com/CadQuery/ocp-build-system) | Apache-2.0 |
| [Open CASCADE Technology](https://dev.opencascade.org), inside cadquery-ocp | LGPL-2.1 with exception |
| [CasADi](https://web.casadi.org), [NLopt](https://github.com/stevengj/nlopt), used by CadQuery | LGPL |
| [VTK](https://vtk.org), used by CadQuery | BSD-3-Clause |
| [trimesh](https://github.com/mikedh/trimesh), [ezdxf](https://github.com/mozman/ezdxf), [svgelements](https://github.com/meerk40t/svgelements) | MIT |
| [Manifold](https://github.com/elalish/manifold) | Apache-2.0 |
| [NumPy](https://numpy.org), [SciPy](https://scipy.org), [Shapely](https://github.com/shapely/shapely), [ReportLab](https://www.reportlab.com) | BSD |

**[Gmsh](https://gmsh.info) is licensed under the GPL, version 2 or later.** Open3DBuilds installs it, together with [scikit-fem](https://github.com/kinnala/scikit-fem) (BSD), only when a design asks for a strength estimate or when someone runs `setup --studies` or `selftest --full`. Nothing else uses it.

## Printer data

`skills/open3dbuilds/assets/printers.json` holds build volumes that were collected by hand from the public pages of the manufacturers. Each entry links to its page. It contains no data from slicer profiles. `import-printers` can read the profiles of a slicer on the user's own computer. The result stays in the user's configuration folder.

3MF files can carry walls, infill and layer height for each part. The names of these fields are those that Bambu Studio, OrcaSlicer and PrusaSlicer read, so that the files work with them. No code from these programs is included.

## Names

Product and company names belong to their owners and are used only to say what works with what. This project is not connected to any printer manufacturer, slicer project, Anthropic or OpenAI.
