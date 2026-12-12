"""Tests for Feature 3: Native Watertight Sub-D Crease Hull (part.subd_hull)."""
from __future__ import annotations

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.subd_crease import (
    check_watertight_manifold,
    subdivide_creased_catmull_clark,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _unit_cube_cage() -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int, int]]]:
    verts = [
        (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0), (1.0, 0.0, 1.0), (1.0, 1.0, 1.0), (0.0, 1.0, 1.0),
    ]
    faces = [
        (0, 3, 2, 1),  # bottom (-Z)
        (4, 5, 6, 7),  # top (+Z)
        (0, 1, 5, 4),  # front (-Y)
        (2, 3, 7, 6),  # back (+Y)
        (1, 2, 6, 5),  # right (+X)
        (3, 0, 4, 7),  # left (-X)
    ]
    return verts, faces


def _all_cube_edges(faces: list[tuple[int, int, int, int]]) -> list[tuple[int, int]]:
    edges: set[tuple[int, int]] = set()
    for f in faces:
        for i in range(4):
            u, v = f[i], f[(i + 1) % 4]
            edges.add((u, v) if u < v else (v, u))
    return sorted(edges)


def _half_wedge_hull_mm():
    """Half-hull (y >= 0, open on y = 0 symmetry plane) with pint mm coordinates."""
    z = 0.0 * mm
    # 8 vertices on y=0 (0..3) and y=40mm (4..7), tapered nose at x=0 and taller tail at x=120mm
    verts = [
        (z, z, z),                  # 0: nose floor centerline
        (120.0 * mm, z, z),         # 1: tail floor centerline
        (110.0 * mm, z, 45.0 * mm), # 2: tail roof centerline
        (20.0 * mm, z, 28.0 * mm),  # 3: nose hood centerline
        (10.0 * mm, 40.0 * mm, 4.0 * mm),   # 4: nose floor flank
        (115.0 * mm, 42.0 * mm, 4.0 * mm),  # 5: tail floor flank
        (105.0 * mm, 32.0 * mm, 40.0 * mm), # 6: tail shoulder flank
        (25.0 * mm, 34.0 * mm, 24.0 * mm),  # 7: nose shoulder flank
    ]
    # 5 outer faces (omitting the y=0 centerline face so XZ mirroring welds watertight!)
    faces = [
        (0, 1, 5, 4),  # floor (-Z)
        (3, 7, 6, 2),  # roof / hood (+Z)
        (4, 5, 6, 7),  # outer flank (+Y)
        (0, 4, 7, 3),  # nose cap (-X)
        (1, 2, 6, 5),  # rear transom (+X)
    ]
    # Sharp press-brake chine (4,5) and beltline (6,7), semi-sharp nose (4,7), smooth roof
    creases = {
        (4, 5): 1.0,
        (6, 7): 1.0,
        (4, 7): 0.5,
        (5, 6): 0.5,
    }
    return verts, faces, creases


def test_creased_catmull_clark_weights_0_05_1():
    verts, faces = _unit_cube_cage()
    edges = _all_cube_edges(faces)

    res_smooth = subdivide_creased_catmull_clark(
        verts, faces, edge_creases={e: 0.0 for e in edges}, subdivisions=2,
    )
    res_semi = subdivide_creased_catmull_clark(
        verts, faces, edge_creases={e: 0.5 for e in edges}, subdivisions=2,
    )
    res_sharp = subdivide_creased_catmull_clark(
        verts, faces, edge_creases={e: 1.0 for e in edges}, subdivisions=2,
    )

    for res in (res_smooth, res_semi, res_sharp):
        assert res.is_watertight
        assert check_watertight_manifold(res.faces)
        assert len(res.faces) == 6 * (4 ** 2)
        assert len(res.quad_patches) == len(res.faces)

    # Sharp crease (1.0) preserves exact cube volume & bounds
    assert res_sharp.signed_volume == pytest.approx(1.0, abs=1e-9)
    assert res_sharp.bbox_min == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert res_sharp.bbox_max == pytest.approx((1.0, 1.0, 1.0), abs=1e-9)

    # Smooth (0.0) shrinks significantly toward sphere; semi-sharp (0.5) is strictly between
    assert 0.35 < res_smooth.signed_volume < 0.70
    assert res_smooth.signed_volume < res_semi.signed_volume < res_sharp.signed_volume


def test_symmetry_plane_xz_welded_centerline():
    verts_mm, faces, creases = _half_wedge_hull_mm()
    verts_m = [[c.to('meter').magnitude for c in pt] for pt in verts_mm]

    res = subdivide_creased_catmull_clark(
        verts_m,
        faces,
        edge_creases=creases,
        subdivisions=2,
        symmetry_plane='XZ',
    )
    assert res.is_watertight
    assert res.signed_volume > 0.0
    assert res.symmetry_plane == 'XZ'
    assert res.bbox_min[1] == pytest.approx(-res.bbox_max[1], abs=1e-9)
    # Welded centerline vertices sit exactly on y == 0
    on_centerline = np.abs(res.vertices[:, 1]) <= 1e-9
    assert int(np.count_nonzero(on_centerline)) >= 8


def test_part_subd_hull_api_quantities_glb_and_analysis(tmp_path):
    part = Part(
        name='subd_aero_hull',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    verts_mm, faces, creases = _half_wedge_hull_mm()
    node = part.subd_hull(
        verts_mm,
        faces,
        edge_creases=creases,
        subdivisions=2,
        symmetry_plane='XZ',
        to_brep=True,
        name='AeroHull',
    )
    assert node.kind == 'subd_hull'
    assert node.name == 'AeroHull'
    assert node.params['is_watertight'] is True
    assert node.params['patch_count'] == 10 * (4 ** 2)

    bb = part.feature_bbox_si(node)
    assert bb is not None
    lo, hi = bb
    assert hi[0] - lo[0] > 0.09
    assert hi[1] - lo[1] > 0.06
    assert hi[2] - lo[2] > 0.03

    glb_path = tmp_path / 'aero_hull.glb'
    glb_res = part.export_glb(glb_path)
    assert glb_path.is_file()
    assert glb_res.glb_bytes[:4] == b'glTF'

    dfm_res = part.analyze('dfm', use_occ=False)
    assert dfm_res is not None
    weld_res = part.analyze('weld_distortion', use_occ=False)
    assert weld_res is not None


@pytest.mark.occ
def test_subd_hull_occ_brep_watertight_step_and_analysis(tmp_path):
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    from kenforma.export import export_step
    from kenforma.export._step.evaluator import FeatureEvaluator

    part = Part(
        name='subd_aero_hull_occ',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    verts_mm, faces, creases = _half_wedge_hull_mm()
    node = part.subd_hull(
        verts_mm,
        faces,
        edge_creases=creases,
        subdivisions=2,
        symmetry_plane='XZ',
        to_brep=True,
        name='AeroHullOCC',
    )

    ev = FeatureEvaluator(part)
    _compound, shapes = ev.evaluate(use_cache=False)
    assert len(shapes) == 1
    solid = shapes[0]

    assert BRepCheck_Analyzer(solid).IsValid()

    # Watertightness: zero free boundary edges
    fb = ShapeAnalysis_FreeBounds(solid)
    open_wires = fb.GetOpenWires()
    closed_wires = fb.GetClosedWires()
    free_edges = 0
    for wire_comp in (open_wires, closed_wires):
        exp = TopExp_Explorer(wire_comp, TopAbs_EDGE)
        while exp.More():
            free_edges += 1
            exp.Next()
    assert free_edges == 0, f'Expected watertight B-Rep solid, found {free_edges} free edges'

    # Volume matches subdivided mesh signed_volume (m^3 -> mm^3)
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    occ_vol_mm3 = float(props.Mass())
    expected_vol_mm3 = float(node.params['subd_result'].signed_volume) * 1e9
    assert occ_vol_mm3 > 1_000.0
    assert occ_vol_mm3 == pytest.approx(expected_vol_mm3, rel=2e-2)

    # STEP export
    step_path = tmp_path / 'aero_hull.step'
    step_res = export_step(part, str(step_path))
    assert step_res.success, step_res.errors
    assert step_path.is_file()
    raw = step_path.read_bytes()
    assert len(raw) > 1024
    assert b'ISO-10303-21;' in raw

    # Live OCC DFM + weld_distortion analysis
    dfm_occ = part.analyze('dfm', use_occ=True)
    assert dfm_occ is not None
    weld_occ = part.analyze('weld_distortion', use_occ=True)
    assert weld_occ is not None
