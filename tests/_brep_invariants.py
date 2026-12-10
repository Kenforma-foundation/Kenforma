"""Reusable B-Rep topological validity and invariant harness (Layer 2).

Exports :func:`assert_valid_brep_solid` to verify that an OpenCASCADE
``TopoDS_Shape`` is a valid, watertight, 2-manifold, outwardly oriented
solid with consistent Euler-Poincare topology and strictly positive
volume and surface area.

All ``OCC.Core`` imports are deferred inside :func:`_load_occ` so
plain-tier ``pytest`` collection never fails when ``pythonocc-core`` is
not installed.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace
from typing import Any


@dataclass(frozen=True)
class BRepInvariantReport:
    """Topological and geometric summary for a validated B-Rep solid."""

    solids: int
    shells: int
    faces: int
    edges: int
    vertices: int
    rings: int
    euler_characteristic: int
    genus: int
    volume_mm3: float
    surface_area_mm2: float


def occ_available() -> bool:
    """Return True when ``pythonocc-core`` can be imported."""
    try:
        import OCC.Core.BRepCheck  # noqa: F401
        return True
    except ImportError:
        return False


def _load_occ() -> SimpleNamespace:
    """Lazily import required OpenCASCADE symbols."""
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepCheck import (
            BRepCheck_Analyzer,
            BRepCheck_NoError,
            BRepCheck_Shell,
        )
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
        from OCC.Core.TopAbs import (
            TopAbs_EDGE,
            TopAbs_FACE,
            TopAbs_SHELL,
            TopAbs_SOLID,
            TopAbs_VERTEX,
            TopAbs_WIRE,
        )
        from OCC.Core.TopExp import TopExp_Explorer, topexp
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import (
            TopTools_IndexedDataMapOfShapeListOfShape,
            TopTools_IndexedMapOfShape,
        )
    except ImportError as exc:
        raise RuntimeError(
            'pythonocc-core is required for B-Rep invariant checks.'
        ) from exc

    return SimpleNamespace(
        BRep_Tool=BRep_Tool,
        BRepCheck_Analyzer=BRepCheck_Analyzer,
        BRepCheck_NoError=BRepCheck_NoError,
        BRepCheck_Shell=BRepCheck_Shell,
        brepgprop=brepgprop,
        GProp_GProps=GProp_GProps,
        ShapeAnalysis_FreeBounds=ShapeAnalysis_FreeBounds,
        TopAbs_EDGE=TopAbs_EDGE,
        TopAbs_FACE=TopAbs_FACE,
        TopAbs_SHELL=TopAbs_SHELL,
        TopAbs_SOLID=TopAbs_SOLID,
        TopAbs_VERTEX=TopAbs_VERTEX,
        TopAbs_WIRE=TopAbs_WIRE,
        TopExp_Explorer=TopExp_Explorer,
        topexp=topexp,
        topods=topods,
        IndexedDataMap=TopTools_IndexedDataMapOfShapeListOfShape,
        IndexedMap=TopTools_IndexedMapOfShape,
    )


def _unique_subshapes(occ: SimpleNamespace, shape: Any, shape_type: Any) -> list[Any]:
    seen = occ.IndexedMap()
    walk = occ.TopExp_Explorer(shape, shape_type)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return [seen.FindKey(i) for i in range(1, seen.Size() + 1)]


def _free_boundary_edge_count(occ: SimpleNamespace, shape: Any) -> int:
    bounds = occ.ShapeAnalysis_FreeBounds(shape)
    closed = len(_unique_subshapes(occ, bounds.GetClosedWires(), occ.TopAbs_EDGE))
    opened = len(_unique_subshapes(occ, bounds.GetOpenWires(), occ.TopAbs_EDGE))
    return closed + opened


def _check_shell_manifold(occ: SimpleNamespace, shell: Any) -> list[str]:
    """Verify every non-degenerated edge on ``shell`` has 2-manifold incidence."""
    ancestors = occ.IndexedDataMap()
    occ.topexp.MapShapesAndAncestors(shell, occ.TopAbs_EDGE, occ.TopAbs_FACE, ancestors)
    bad_free = 0
    bad_non_manifold = 0
    for idx in range(1, ancestors.Size() + 1):
        edge = occ.topods.Edge(ancestors.FindKey(idx))
        if occ.BRep_Tool.Degenerated(edge):
            continue
        faces = ancestors.FindFromIndex(idx)
        n_faces = int(faces.Size())
        if n_faces == 2:
            continue
        if n_faces == 1:
            if occ.BRep_Tool.IsClosed(edge, occ.topods.Face(faces.First())):
                continue
            bad_free += 1
        else:
            bad_non_manifold += 1

    issues: list[str] = []
    if bad_free:
        issues.append(f'{bad_free} free edge(s) with <2 incident faces')
    if bad_non_manifold:
        issues.append(f'{bad_non_manifold} non-manifold edge(s) with >2 incident faces')
    return issues


def _shell_euler_stats(
    occ: SimpleNamespace, shell: Any
) -> tuple[int, int, int, int, int]:
    """Return ``(V, E_nondeg, F, R, chi)`` where ``chi = V - E + F - R``."""
    vertices = len(_unique_subshapes(occ, shell, occ.TopAbs_VERTEX))
    edges_all = _unique_subshapes(occ, shell, occ.TopAbs_EDGE)
    edges = sum(
        1 for e in edges_all if not occ.BRep_Tool.Degenerated(occ.topods.Edge(e))
    )
    faces = len(_unique_subshapes(occ, shell, occ.TopAbs_FACE))
    wires = len(_unique_subshapes(occ, shell, occ.TopAbs_WIRE))
    rings = wires - faces
    return vertices, edges, faces, rings, vertices - edges + faces - rings


def _gprop_mass(occ: SimpleNamespace, shape: Any, *, volume: bool) -> float:
    props = occ.GProp_GProps()
    if volume:
        occ.brepgprop.VolumeProperties(shape, props)
    else:
        occ.brepgprop.SurfaceProperties(shape, props)
    return float(props.Mass())


def assert_valid_brep_solid(
    shape: Any,
    *,
    check_euler: bool = True,
    min_volume_mm3: float = 0.0,
) -> BRepInvariantReport:
    """Assert that ``shape`` satisfies all Layer-2 B-Rep solid invariants.

    Verifies BRepCheck validity, watertightness (zero free boundary edges),
    solid/shell presence and outward orientation, 2-manifold edge incidence,
    per-shell Euler-Poincare topology ``V - E + F - R = 2*(1 - g)`` (when
    ``check_euler=True``), and strictly positive volume and surface area.
    """
    if shape is None or shape.IsNull():
        raise AssertionError('B-Rep invariant failure: shape is None or null.')

    occ = _load_occ()
    violations: list[str] = []

    if not bool(occ.BRepCheck_Analyzer(shape).IsValid()):
        violations.append('BRepCheck_Analyzer reported shape invalid')

    free_edges = _free_boundary_edge_count(occ, shape)
    if free_edges > 0:
        violations.append(
            f'shape is not watertight: {free_edges} free boundary edge(s) '
            '(ShapeAnalysis_FreeBounds)'
        )

    solids = _unique_subshapes(occ, shape, occ.TopAbs_SOLID)
    if not solids:
        violations.append('shape contains no solid (TopAbs_SOLID)')

    shells = _unique_subshapes(occ, shape, occ.TopAbs_SHELL)
    if not shells:
        violations.append('shape contains no shell (TopAbs_SHELL)')

    no_err = int(occ.BRepCheck_NoError)
    total_v = total_e = total_f = total_r = total_chi = total_genus = 0

    for idx, raw_shell in enumerate(shells):
        shell = occ.topods.Shell(raw_shell)
        checker = occ.BRepCheck_Shell(shell)
        closed_status = int(checker.Closed(False))
        if closed_status != no_err:
            violations.append(
                f'shell[{idx}] is not closed (BRepCheck_Shell.Closed={closed_status})'
            )
        orient_status = int(checker.Orientation(False))
        if orient_status != no_err:
            violations.append(
                f'shell[{idx}] invalid orientation '
                f'(BRepCheck_Shell.Orientation={orient_status})'
            )
        for issue in _check_shell_manifold(occ, shell):
            violations.append(f'shell[{idx}] non-2-manifold: {issue}')

        v_cnt, e_cnt, f_cnt, r_cnt, chi = _shell_euler_stats(occ, shell)
        total_v += v_cnt
        total_e += e_cnt
        total_f += f_cnt
        total_r += r_cnt
        total_chi += chi
        if check_euler:
            if r_cnt < 0:
                violations.append(f'shell[{idx}] Euler invalid: wires < faces (R={r_cnt})')
            elif chi % 2 != 0 or chi > 2:
                violations.append(
                    f'shell[{idx}] Euler-Poincare violation: '
                    f'V={v_cnt}, E={e_cnt}, F={f_cnt}, R={r_cnt} -> chi={chi}'
                )
            else:
                total_genus += (2 - chi) // 2

    volume = _gprop_mass(occ, shape, volume=True)
    area = _gprop_mass(occ, shape, volume=False)
    min_vol = max(0.0, float(min_volume_mm3))
    if not math.isfinite(volume) or volume <= min_vol:
        violations.append(
            f'solid volume {volume:.6g} mm^3 must exceed {min_vol:.6g} mm^3 '
            '(negative volume indicates inward orientation)'
        )
    for idx, solid in enumerate(solids):
        solid_vol = _gprop_mass(occ, solid, volume=True)
        if not math.isfinite(solid_vol) or solid_vol <= 0.0:
            violations.append(
                f'solid[{idx}] non-positive signed volume {solid_vol:.6g} mm^3'
            )
    if not math.isfinite(area) or area <= 0.0:
        violations.append(f'surface area {area:.6g} mm^2 must be strictly positive')

    if violations:
        details = '\n  - '.join(violations)
        raise AssertionError(
            f'B-Rep solid invariant check failed ({len(violations)} issue(s)):\n'
            f'  - {details}'
        )

    return BRepInvariantReport(
        solids=len(solids),
        shells=len(shells),
        faces=total_f,
        edges=total_e,
        vertices=total_v,
        rings=total_r,
        euler_characteristic=total_chi,
        genus=total_genus,
        volume_mm3=volume,
        surface_area_mm2=area,
    )
