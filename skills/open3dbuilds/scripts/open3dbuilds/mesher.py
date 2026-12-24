"""Display meshes with exact surface normals and the real edges of the solid.

The canvas draws what the CAD kernel knows, so a fillet looks smooth, a corner looks sharp, and seams
of round faces stay invisible.
"""

import hashlib
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

MAGIC = b"BAM1"


@dataclass
class Display:
    points: np.ndarray
    normals: np.ndarray
    faces: np.ndarray
    edges: np.ndarray

    def shell(self):
        """Welded points and faces, closed if the solid was."""
        points, faces, _ = weld(self.points[self.faces])
        return points, faces

    def moved(self, matrix):
        if matrix is None:
            return self
        turn = matrix[:3, :3]
        return Display(
            self.points @ turn.T + matrix[:3, 3], self.normals @ turn.T, self.faces, self.edges
        )

    def pack(self):
        """Little-endian: magic, 3 counts, positions f32, normals i16, faces u32, edge pairs u32."""
        points = np.ascontiguousarray(self.points, dtype="<f4")
        normals = np.ascontiguousarray(np.clip(np.rint(self.normals * 32767), -32767, 32767), "<i2")
        body = b"".join(
            (
                MAGIC,
                struct.pack("<3I", len(points), len(self.faces), len(self.edges)),
                points.tobytes(),
                normals.tobytes(),
                b"\0" * (-normals.nbytes % 4),
                np.ascontiguousarray(self.faces, dtype="<u4").tobytes(),
                np.ascontiguousarray(self.edges, dtype="<u4").tobytes(),
            )
        )
        return hashlib.sha256(body).hexdigest()[:20], body


def unpack(body):
    count, faces, edges = struct.unpack_from("<3I", body, 4)
    if body[:4] != MAGIC:
        raise ValueError("Unknown mesh format")
    at = 16
    points = np.frombuffer(body, "<f4", 3 * count, at).reshape(-1, 3)
    at += 12 * count
    normals = np.frombuffer(body, "<i2", 3 * count, at).reshape(-1, 3) / 32767
    at += 6 * count + (-6 * count % 4)
    tri = np.frombuffer(body, "<u4", 3 * faces, at).reshape(-1, 3)
    pairs = np.frombuffer(body, "<u4", 2 * edges, at + 12 * faces).reshape(-1, 2)
    return Display(points, normals, tri, pairs)


def triangles(shape, tolerance, angle):
    """Triangle corners and the index of the CAD face behind each triangle."""
    from cadquery import Shape
    from OCP.BRep import BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.StlAPI import StlAPI_Writer
    from OCP.TopLoc import TopLoc_Location

    # Once a solid carries a mesh, the kernel measures the mesh. A design that checks its own size would
    # then get other numbers with a canvas than without, so the mesh goes onto a copy.
    shape = Shape.cast(BRepBuilderAPI_Copy(shape.wrapped, False, False).Shape())
    BRepMesh_IncrementalMesh(shape.wrapped, tolerance, False, angle, True)
    # Reading nodes one by one from Python is slow. The STL writer visits faces in the same order.
    writer = StlAPI_Writer()
    writer.ASCIIMode = False
    with TemporaryDirectory(prefix="open3dbuilds-") as folder:
        path = Path(folder) / "body.stl"
        writer.Write(shape.wrapped, str(path))
        layout = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("extra", "<u2")])
        corners = np.fromfile(path, layout, offset=84)["corners"].astype(float)
    patches = [BRep_Tool.Triangulation_s(f.wrapped, TopLoc_Location()) for f in shape.Faces()]
    counts = [p.NbTriangles() if p is not None else 0 for p in patches]
    if not len(corners) or sum(counts) != len(corners):
        raise ValueError("The solid could not be triangulated")
    return corners, np.repeat(np.arange(len(counts)), counts)


def weld(corners):
    """One shell with shared vertices, for shading and boolean operations."""
    flat_list = corners.reshape(-1, 3)
    _, first, inverse = np.unique(np.round(flat_list, 5), axis=0, return_index=True, return_inverse=True)
    faces = inverse.reshape(-1, 3)
    solid = (faces != np.roll(faces, 1, axis=1)).all(axis=1)
    return flat_list[first], faces[solid], solid


def shade(points, faces, patch=None, crease=8):
    """Split vertices along sharp edges only. Within one CAD face the surface is always smooth."""
    corners = points[faces]
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    normal = np.divide(normal, length, out=np.zeros_like(normal), where=length > 0)
    count = len(faces)
    # Every triangle side, as (triangle, corner at its start, corner at its end), paired by vertices.
    tri = np.tile(np.arange(count), 3)
    start, end = np.repeat([0, 1, 2], count), np.repeat([1, 2, 0], count)
    pair = np.sort(np.stack((faces[tri, start], faces[tri, end]), axis=1), axis=1)
    order = np.lexsort((pair[:, 1], pair[:, 0]))
    same = (pair[order[1:]] == pair[order[:-1]]).all(axis=1)
    one, two = order[:-1][same], order[1:][same]
    bend = np.einsum("ij,ij->i", normal[tri[one]], normal[tri[two]])
    smooth = bend > math.cos(math.radians(crease))
    if patch is not None:
        smooth |= patch[tri[one]] == patch[tri[two]]
    paired = np.zeros(len(order), bool)
    paired[one] = paired[two] = True
    sharp = np.concatenate((one[~smooth], np.flatnonzero(~paired)))
    # Corners joined across smooth edges form one vertex with an averaged normal.
    one, two = one[smooth], two[smooth]
    ends = []
    for a, b in ((start, end), (end, start)):
        # Neighbours run along a shared edge in opposite directions.
        turned = faces[tri[one], a[one]] == faces[tri[two], b[two]]
        other = np.where(turned, b[two], a[two])
        ends.append((3 * tri[one] + a[one], 3 * tri[two] + other))
    left = np.concatenate([e[0] for e in ends])
    right = np.concatenate([e[1] for e in ends])
    links = coo_matrix((np.ones(len(left), bool), (left, right)), shape=(3 * count, 3 * count))
    total, group = connected_components(links, directed=False)
    sides = corners[:, [1, 2, 0]] - corners
    sides /= np.maximum(np.linalg.norm(sides, axis=2, keepdims=True), 1e-12)
    wide = np.arccos(np.clip(-np.einsum("ijk,ijk->ij", sides, sides[:, [2, 0, 1]]), -1, 1))
    normals = np.zeros((total, 3))
    np.add.at(normals, group, (normal[:, None] * wide[:, :, None]).reshape(-1, 3))
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    vertices = np.zeros((total, 3))
    vertices[group] = corners.reshape(-1, 3)
    edges = np.stack((group[3 * tri[sharp] + start[sharp]], group[3 * tri[sharp] + end[sharp]]), axis=1)
    return Display(vertices, normals, group.reshape(-1, 3), edges)


def tessellate(shape, tolerance=0.055, angle=0.13):
    """Display mesh of a CAD solid."""
    corners, patch = triangles(shape, tolerance, angle)
    points, faces, solid = weld(corners)
    return shade(points, faces, patch[solid])


def from_mesh(mesh, crease=25):
    """Scans and imported triangles. Smooth below the crease angle, sharp above it."""
    return shade(np.asarray(mesh.vertices, float), np.asarray(mesh.faces), crease=crease)


def flat(corners):
    """Overlays such as removed material. Every triangle keeps its own normal."""
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]).astype(float)
    size = np.linalg.norm(normal, axis=1, keepdims=True)
    normal = np.divide(normal, size, out=np.zeros_like(normal), where=size > 0)
    return Display(
        corners.reshape(-1, 3),
        np.repeat(normal, 3, axis=0),
        np.arange(3 * len(corners)).reshape(-1, 3),
        np.zeros((0, 2), int),
    )
