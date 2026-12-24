"""Optional small-strain isotropic linear elasticity. N, mm, MPa."""

import numpy as np


def tetrahedra(path, size):
    try:
        import gmsh
        import skfem  # noqa: F401  Used below. Report both at once.
    except ImportError as exc:
        raise ValueError("Strength studies need the packages gmsh and scikit-fem") from exc

    gmsh.initialize([], readConfigFiles=False, interruptible=False)
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.NumThreads", 1)
        gmsh.model.add("part")
        gmsh.model.occ.importShapes(str(path))
        gmsh.model.occ.synchronize()
        if len(gmsh.model.getEntities(3)) != 1:
            raise ValueError("FEA requires a single STEP solid")
        gmsh.option.setNumber("Mesh.MeshSizeMax", size)
        gmsh.option.setNumber("Mesh.MeshSizeMin", size * 0.65)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 12)
        gmsh.model.mesh.generate(3)
        ids, xyz, _ = gmsh.model.mesh.getNodes()
        _, elements = gmsh.model.mesh.getElementsByType(4)
        order = np.argsort(ids)
        return xyz.reshape(-1, 3), order[np.searchsorted(ids[order], elements.reshape(-1, 4))]
    finally:
        gmsh.finalize()


def patch(mesh, selector):
    side = selector if isinstance(selector, str) else selector[0]
    if side not in ("+x", "-x", "+y", "-y", "+z", "-z"):
        raise ValueError("Fixed and loaded faces must be +/-x, +/-y or +/-z")
    axis = "xyz".index(side[1])
    edges = mesh.boundary_facets()
    xyz = mesh.p.T[mesh.facets[:, edges].T]
    val = (np.max if side[0] == "+" else np.min)(mesh.p[axis])
    mask = (abs(xyz[:, :, axis] - val) < 1e-5).all(axis=1)
    if not isinstance(selector, str):
        center = xyz.mean(1)
        mask &= ((center >= selector[1]) & (center <= selector[2])).all(1)
    if not mask.any():
        raise ValueError(f"No triangular faces on patch {selector}. Select a planar extremum.")
    return edges[mask]


def solve(path, case, volume):
    from skfem import (
        Basis,
        ElementTetP2,
        ElementVector,
        FacetBasis,
        LinearForm,
        MeshTet,
        asm,
        condense,
        solve,
    )
    from skfem.helpers import sym_grad
    from skfem.models.elasticity import (
        lame_parameters,
        linear_elasticity,
        linear_stress,
    )
    from skfem.quadrature import get_quadrature
    from skfem.refdom import RefTet

    E, nu, h = case["young"], case["poisson"], case["size"]
    force = np.array(case["force"])
    if not (E > 0 and -1 < nu < 0.499 and h > 0 and np.linalg.norm(force) > 0):
        raise ValueError("Check E, poisson ratio, target size and force")
    if volume / h**3 > 3000:
        raise ValueError("Use a coarser mesh or simplify the part for this workstation solver")
    xyz, cells = tetrahedra(path, h)
    if len(cells) > 20000 or len(cells) < 2:
        raise ValueError(f"{len(cells)} tetrahedra, choose a target size producing 2–20000 elements")
    mesh = MeshTet(xyz.T.copy(), cells.T.copy()).remove_unused_nodes()
    fixed, loaded = patch(mesh, case["fixed"]), patch(mesh, case["loaded"])
    if np.intersect1d(fixed, loaded).size:
        raise ValueError("Fixed and loaded faces overlap")
    element = ElementVector(ElementTetP2())
    basis = Basis(mesh, element, intorder=2)
    if basis.N > 85000:
        raise ValueError("Use a larger target size to limit memory")
    fb = FacetBasis(mesh, element, facets=loaded, intorder=2)
    D = basis.get_dofs(facets=fixed).all()
    area = fb.dx.sum()
    if abs(basis.dx.sum() / volume - 1) > 0.04:
        raise ValueError("Volume mesh deviates by >4% from CAD. Refine the study.")
    lam, mu = lame_parameters(E, nu)
    K = asm(linear_elasticity(lam, mu), basis)

    @LinearForm
    def load(v, w):
        return sum(force[j] * v[j] for j in range(3)) / area

    F = asm(load, fb)
    u = solve(*condense(K, F, D=D))
    residual = K @ u - F
    reactions = np.zeros_like(F)
    reactions[D] = residual[D]
    reaction = [float(reactions[dofs].sum()) for dofs in basis.split_indices()]
    if not np.isfinite(u).all() or np.linalg.norm(force + reaction) > np.linalg.norm(force) * 1e-5:
        raise ValueError("Unbalanced reactions. Review constraints and mesh.")
    # Evaluate one stress tensor at each tetrahedron centroid.
    bc = Basis(mesh, element, quadrature=get_quadrature(RefTet, 1))
    sigma = linear_stress(lam, mu)(sym_grad(bc.interpolate(u))).mean(axis=-1)
    dev = sigma - np.eye(3)[:, :, None] * np.trace(sigma, axis1=0, axis2=1) / 3
    von = np.sqrt(1.5 * np.sum(dev * dev, axis=(0, 1)))
    nodes = mesh.p.T
    surf = mesh.boundary_facets()
    tris = mesh.facets[:, surf].T
    values = von[mesh.f2t[0, surf]]
    disp = u[basis.nodal_dofs].T
    max_disp = np.linalg.norm(u.reshape(-1, 3), axis=1).max()
    result = dict(
        case,
        elements=len(cells),
        dofs=int(basis.N),
        area=float(area),
        reaction=reaction,
        displacement=float(max_disp),
        peak=float(von.max()),
        p95=float(np.percentile(von, 95)),
        volumeError=float(abs(basis.dx.sum() / volume - 1)),
        method="Quadratic tetrahedra / centroid von Mises / linear static",
    )
    data = {
        "vertices": nodes,
        "faces": tris,
        "disp": disp,
        "stress": values,
        "fixedCenter": nodes[mesh.facets[:, fixed]].mean(axis=(0, 1)).tolist(),
        "loadCenter": nodes[mesh.facets[:, loaded]].mean(axis=(0, 1)).tolist(),
    }
    return result, data
