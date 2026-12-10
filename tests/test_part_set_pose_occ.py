"""OCC proofs for Part.set_pose — posed evaluate, cache, drawings, overlay."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.occ

pytest.importorskip("OCC.Core", reason="pythonocc-core required")

from kenforma.assembly import Assembly
from kenforma.assembly.clash import _placed_solid
from kenforma.color import ColorRegistry
from kenforma.drawing.autodim._catalog import build_feature_catalog
from kenforma.drawing.view.assembly import AssemblyView
from kenforma.drawing.view.detail import DetailView
from kenforma.drawing.view.orthographic import OrthographicView
from kenforma.drawing.view.section import SectionView
from kenforma.export.step import FeatureEvaluator, _bind_active_faces, export_step
from kenforma.geometry.brep_cache import brep_reuse_key, builds, clear, install
from kenforma.geometry.measure import mass_properties
from kenforma.geometry.step_tessellate import tessellate_imported_bodies
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _block(name: str = "block") -> Part:
    part = Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name="outline")
    def outline(sk):
        sk.polyline(
            [
                (0 * mm, 0 * mm),
                (20 * mm, 0 * mm),
                (20 * mm, 10 * mm),
                (0 * mm, 10 * mm),
            ],
            name="outline",
        )
        return sk

    part.extrude(outline, depth=5 * mm, name="Boss1")
    return part


def _centroid_mm(shape) -> np.ndarray:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    centre = props.CentreOfMass()
    return np.array((centre.X(), centre.Y(), centre.Z()), dtype=float)


def _vertex_xyz_mm(shape) -> list[tuple[float, float, float]]:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    points = []
    explorer = TopExp_Explorer(shape, TopAbs_VERTEX)
    while explorer.More():
        vertex = topods.Vertex(explorer.Current())
        pnt = BRep_Tool.Pnt(vertex)
        points.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        explorer.Next()
    return points


def _face_ids(part) -> set[str]:
    return {face.identifier for face in part.named_faces()}


def test_evaluate_moves_centroid_and_vertex_by_translation():
    unposed = _block()
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm)
    u_compound, u_shapes = FeatureEvaluator(unposed).evaluate()
    p_compound, p_shapes = FeatureEvaluator(posed).evaluate()
    assert u_shapes and p_shapes
    u_c = _centroid_mm(u_shapes[0])
    p_c = _centroid_mm(p_shapes[0])
    np.testing.assert_allclose(p_c[0], u_c[0] + 12.0, atol=1e-6)
    np.testing.assert_allclose(p_c[1:], u_c[1:], atol=1e-6)
    props = mass_properties(posed)
    twin = mass_properties(unposed)
    np.testing.assert_allclose(props.centre_of_mass, twin.centre_of_mass, atol=1e-6)
    u_pts = _vertex_xyz_mm(u_shapes[0])
    p_pts = _vertex_xyz_mm(p_shapes[0])
    assert u_pts and p_pts
    moved = {(x + 12.0, y, z) for x, y, z in u_pts}
    got = {(round(x, 6), round(y, 6), round(z, 6)) for x, y, z in p_pts}
    expect = {(round(x, 6), round(y, 6), round(z, 6)) for x, y, z in moved}
    assert got == expect
    assert _face_ids(posed) == _face_ids(unposed)


def _independent_rx_ry_rz(rx_deg, ry_deg, rz_deg):
    rx, ry, rz = (np.radians(rx_deg), np.radians(ry_deg), np.radians(rz_deg))
    cx, sx = np.cos(rx), np.sin(rx)
    cy, sy = np.cos(ry), np.sin(ry)
    cz, sz = np.cos(rz), np.sin(rz)
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]])
    Ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]])
    Rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]])
    return Rx @ Ry @ Rz, Rz @ Ry @ Rx


def test_evaluate_moves_vertices_by_multi_axis_rx_ry_rz():
    from kenforma.export.step import FeatureBuildError

    unposed = _block()
    posed = _block()
    posed.set_pose(
        12 * mm, -4 * mm, 8 * mm,
        rx=30 * degree, ry=45 * degree, rz=60 * degree,
    )
    want_R, other_R = _independent_rx_ry_rz(30.0, 45.0, 60.0)
    np.testing.assert_allclose(posed._pose[:3, :3], want_R, atol=1e-12)
    assert not np.allclose(posed._pose[:3, :3], other_R, atol=1e-6)
    t = np.array([0.012, -0.004, 0.008])
    _, u_shapes = FeatureEvaluator(unposed, posed=False).evaluate()
    _, p_shapes = FeatureEvaluator(posed).evaluate()
    u_pts = _vertex_xyz_mm(u_shapes[0])
    p_pts = _vertex_xyz_mm(p_shapes[0])
    assert u_pts and p_pts
    expect = []
    other = []
    for x, y, z in u_pts:
        local = np.array([x, y, z]) * 0.001
        expect.append(tuple(1000.0 * (want_R @ local + t)))
        other.append(tuple(1000.0 * (other_R @ local + t)))
    got = np.array(sorted(p_pts))
    want = np.array(sorted(expect))
    alt = np.array(sorted(other))
    np.testing.assert_allclose(got, want, atol=1e-6)
    assert not np.allclose(got, alt, atol=1e-3)
    mutated = _block()
    mutated.set_pose(12 * mm, 0 * mm, 0 * mm)
    mutated._pose[0, 0] = float("nan")
    from kenforma.part import POSE_FINITE_REFUSAL
    with pytest.raises(FeatureBuildError) as excinfo:
        FeatureEvaluator(mutated).evaluate()
    assert str(excinfo.value) == POSE_FINITE_REFUSAL


def test_identity_pose_matches_unposed_evaluate_order():
    unposed = _block()
    identity = _block()
    identity.set_pose(0 * mm, 0 * mm, 0 * mm)
    _, u_shapes = FeatureEvaluator(unposed).evaluate()
    _, i_shapes = FeatureEvaluator(identity).evaluate()
    np.testing.assert_allclose(_vertex_xyz_mm(u_shapes[0]), _vertex_xyz_mm(i_shapes[0]), atol=1e-9)
    assert brep_reuse_key(identity) == brep_reuse_key(unposed)
    assert "|pose=" not in (brep_reuse_key(identity) or "")


def test_shared_brep_posed_evaluate_is_not_a_hit():
    clear()
    install()
    unposed = _block()
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm)
    unposed._kenforma_share_brep = True
    posed._kenforma_share_brep = True
    FeatureEvaluator(unposed).evaluate()
    before = builds()
    _, shapes = FeatureEvaluator(posed).evaluate()
    assert builds() == before + 1
    u_c = mass_properties(unposed).centre_of_mass
    p_c = mass_properties(posed).centre_of_mass
    np.testing.assert_allclose(p_c, u_c, atol=1e-6)
    a = type("I", (), {"name": "a", "part": unposed, "transform": np.eye(4)})()
    b = type("I", (), {"name": "b", "part": posed, "transform": np.eye(4)})()
    sa = _placed_solid(a, {})
    sb = _placed_solid(b, {})
    assert not np.allclose(_centroid_mm(sa), _centroid_mm(sb), atol=1e-6)


def test_memo_off_posed_evaluate_is_still_posed(monkeypatch):
    monkeypatch.setenv("KENFORMA_INSERT_MEMO", "0")
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm)
    unposed = _block()
    _, shapes = FeatureEvaluator(posed).evaluate()
    c = _centroid_mm(shapes[0])
    u = _centroid_mm(FeatureEvaluator(unposed).evaluate()[1][0])
    np.testing.assert_allclose(c[0], u[0] + 12.0, atol=1e-6)


def test_step_export_labels_and_pmi_match_unposed_twin(tmp_path):
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm)
    unposed = _block()
    p_compound, p_shapes = FeatureEvaluator(posed).evaluate()
    u_compound, _ = FeatureEvaluator(unposed).evaluate()
    posed_ids = set(_bind_active_faces(p_compound, posed))
    unposed_ids = set(_bind_active_faces(u_compound, unposed))
    assert posed_ids == unposed_ids
    assert p_shapes[0].Location().IsIdentity()
    posed_out = tmp_path / "posed.step"
    unposed_out = tmp_path / "unposed.step"
    p_result = export_step(posed, str(posed_out))
    u_result = export_step(unposed, str(unposed_out))
    assert p_result.success and u_result.success
    p_text = posed_out.read_text(errors="replace", encoding='utf-8')
    u_text = unposed_out.read_text(errors="replace", encoding='utf-8')
    assert p_text.count("GEOMETRIC_TOLERANCE") == u_text.count("GEOMETRIC_TOLERANCE")
    assert "NEXT_ASSEMBLY_USAGE_OCCURRENCE" not in p_text
    assert "ITEM_DEFINED_TRANSFORMATION" not in p_text


def test_posed_step_export_reimport_matches_evaluate_vertices(tmp_path):
    from kenforma.geometry.step_import import read_step_compound

    posed = _block()
    posed.set_pose(12 * mm, -4 * mm, 8 * mm, rz=15 * degree)
    _, shapes = FeatureEvaluator(posed).evaluate()
    assert shapes[0].Location().IsIdentity()
    eval_pts = np.array(sorted(_vertex_xyz_mm(shapes[0])))
    posed_out = tmp_path / "posed.step"
    assert export_step(posed, str(posed_out)).success
    text = posed_out.read_text(errors="replace", encoding='utf-8')
    assert "NEXT_ASSEMBLY_USAGE_OCCURRENCE" not in text
    assert "ITEM_DEFINED_TRANSFORMATION" not in text
    imported, n_roots = read_step_compound(posed_out)
    assert n_roots == 1
    assert imported.Location().IsIdentity()
    got = np.array(sorted(_vertex_xyz_mm(imported)))
    np.testing.assert_allclose(got, eval_pts, atol=1e-6)
    unposed = _block()
    _, u_shapes = FeatureEvaluator(unposed).evaluate()
    u_pts = np.array(sorted(_vertex_xyz_mm(u_shapes[0])))
    assert not np.allclose(got, u_pts, atol=1e-3)


def test_assembly_placed_solid_and_face_ref_compose(tmp_path):
    unposed = _block("host")
    posed = _block("moved")
    posed.set_pose(12 * mm, 0 * mm, 0 * mm)
    T_inst = np.eye(4)
    T_inst[0, 3] = 0.008
    inst_p_stub = type(
        "I",
        (),
        {"name": "p", "part": posed, "transform": T_inst},
    )()
    c0_mm = _centroid_mm(FeatureEvaluator(unposed, posed=False).evaluate()[1][0])
    c0 = np.append(c0_mm * 0.001, 1.0)
    T_pose = np.array(posed._pose, dtype=float)
    expected = (T_inst @ T_pose @ c0)[:3] * 1000.0
    got = _centroid_mm(_placed_solid(inst_p_stub, {}))
    np.testing.assert_allclose(got, expected, atol=1e-6)

    block = (
        "from kenforma.units import UnitSystem, mm, degree\n"
        "from kenforma.part import Part, Material\n"
        "units = UnitSystem('mm', 'degree')\n"
        "part = Part(name='block', units=units, material=Material.aluminum())\n"
        "\n"
        '@part.sketch(part.XY_plane, name="outline")\n'
        "def outline(sk):\n"
        "    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),"
        ' (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name="outline")\n'
        "    return sk\n"
        "\n"
        'part.extrude(outline, depth=5 * mm, name="Boss1")\n'
        "{pose}"
    )
    (tmp_path / "plain.kenforma").write_text(block.format(pose=""), encoding="utf-8")
    (tmp_path / "posed.kenforma").write_text(
        block.format(pose="part.set_pose(12 * mm, 0 * mm, 0 * mm)\n"),
        encoding="utf-8",
    )
    units = UnitSystem(length=mm, angle=degree)
    asm = Assembly(name="rig", units=units, base_path=tmp_path)
    inst_u = asm.insert("plain.kenforma", name="u")
    inst_p = asm.insert("posed.kenforma", name="p")
    inst_u.set_transform(T_inst)
    inst_p.set_transform(T_inst)
    T_pose = np.array(inst_p.part._pose, dtype=float)
    world = inst_p.face("Boss1.top").point_world
    local = inst_p.face("Boss1.top").point_local
    unposed_local = inst_u.face("Boss1.top").point_local
    np.testing.assert_allclose(
        local, (T_pose @ np.append(unposed_local, 1.0))[:3], atol=1e-12
    )
    np.testing.assert_allclose(world, (T_inst @ np.append(local, 1.0))[:3], atol=1e-12)


def test_distance_mate_solves_to_the_posed_face(tmp_path):
    block = (
        "from kenforma.units import UnitSystem, mm, degree\n"
        "from kenforma.part import Part, Material\n"
        "units = UnitSystem('mm', 'degree')\n"
        "part = Part(name='block', units=units, material=Material.aluminum())\n"
        "\n"
        '@part.sketch(part.XY_plane, name="outline")\n'
        "def outline(sk):\n"
        "    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),"
        ' (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name="outline")\n'
        "    return sk\n"
        "\n"
        'part.extrude(outline, depth=5 * mm, name="Boss1")\n'
        "{pose}"
    )
    (tmp_path / "plain.kenforma").write_text(block.format(pose=""), encoding="utf-8")
    (tmp_path / "posed.kenforma").write_text(
        block.format(pose="part.set_pose(12 * mm, 0 * mm, 0 * mm)\n"), encoding="utf-8"
    )
    units = UnitSystem(length=mm, angle=degree)
    asm = Assembly(name="rig", units=units, base_path=tmp_path)
    base = asm.insert("plain.kenforma", name="base")
    free = asm.insert("posed.kenforma", name="free")
    asm.mate_fixed(base)
    asm.mate_distance(base.face("Boss1.top"), free.face("Boss1.bottom"), 10 * mm)
    asm.solve()
    gap = free.face("Boss1.bottom").point_world - base.face("Boss1.top").point_world
    np.testing.assert_allclose(abs(gap[2]), 0.010, atol=1e-6)


def test_d1_front_view_and_autodim_catalog_equal_unposed_twin():
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    unposed = _block()
    posed_view = OrthographicView(part=posed, projection="front", pos=(0, 0))
    unposed_view = OrthographicView(part=unposed, projection="front", pos=(0, 0))
    posed_data = posed_view.hidden_line_data()
    unposed_data = unposed_view.hidden_line_data()
    assert len(posed_data.all_visible()) + len(posed_data.all_hidden()) == (
        len(unposed_data.all_visible()) + len(unposed_data.all_hidden())
    )
    assert posed_data.bbox is not None and unposed_data.bbox is not None
    np.testing.assert_allclose(posed_data.bbox, unposed_data.bbox, atol=1e-9)
    posed_cat = build_feature_catalog(posed)
    unposed_cat = build_feature_catalog(unposed)
    assert len(posed_cat.linear_edges) == len(unposed_cat.linear_edges)
    np.testing.assert_allclose(posed_cat.bbox, unposed_cat.bbox, atol=1e-9)


def test_d1_section_view_of_posed_block_equals_unposed_twin():
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    unposed = _block()
    kwargs = dict(
        projection="front",
        cutting_plane_point=(10.0, 5.0, 2.5),
        cutting_plane_normal=(0.0, 1.0, 0.0),
    )
    posed_sv = SectionView(part=posed, **kwargs)
    unposed_sv = SectionView(part=unposed, **kwargs)
    posed_data = posed_sv.hidden_line_data()
    unposed_data = unposed_sv.hidden_line_data()
    assert posed_data.bbox is not None and unposed_data.bbox is not None
    np.testing.assert_allclose(posed_data.bbox, unposed_data.bbox, atol=1e-9)
    assert len(posed_sv.cut_face_polylines_2d()) == len(
        unposed_sv.cut_face_polylines_2d())


def test_d1_detail_view_of_posed_block_equals_unposed_twin():
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    unposed = _block()
    kwargs = dict(
        projection="front",
        center_3d=(10.0, 5.0, 2.5),
        radius_3d=4.0,
    )
    posed_dv = DetailView(part=posed, **kwargs)
    unposed_dv = DetailView(part=unposed, **kwargs)
    posed_data = posed_dv.hidden_line_data()
    unposed_data = unposed_dv.hidden_line_data()
    assert posed_data.bbox is not None and unposed_data.bbox is not None
    np.testing.assert_allclose(posed_data.bbox, unposed_data.bbox, atol=1e-9)
    assert posed_data.n_polylines() == unposed_data.n_polylines()


def test_d1_assembly_drawing_binds_same_instance_faces(tmp_path):
    block = (
        "from kenforma.units import UnitSystem, mm, degree\n"
        "from kenforma.part import Part, Material\n"
        "units = UnitSystem('mm', 'degree')\n"
        "part = Part(name='block', units=units, material=Material.aluminum())\n"
        "\n"
        '@part.sketch(part.XY_plane, name="outline")\n'
        "def outline(sk):\n"
        "    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),"
        ' (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name="outline")\n'
        "    return sk\n"
        "\n"
        'part.extrude(outline, depth=5 * mm, name="Boss1")\n'
        "{pose}"
    )
    (tmp_path / "plain.kenforma").write_text(block.format(pose=""), encoding="utf-8")
    (tmp_path / "posed.kenforma").write_text(
        block.format(pose="part.set_pose(12 * mm, 0 * mm, 0 * mm)\n"), encoding="utf-8"
    )
    units = UnitSystem(length=mm, angle=degree)
    posed_asm = Assembly(name="posed", units=units, base_path=tmp_path)
    inst = posed_asm.insert("posed.kenforma", name="block")
    folded_asm = Assembly(name="folded", units=units, base_path=tmp_path)
    folded = folded_asm.insert("plain.kenforma", name="block")
    folded.set_pose(12 * mm, 0 * mm, 0 * mm)
    posed_data = AssemblyView(assembly=posed_asm, projection="front", pos=(0, 0)).hidden_line_data()
    folded_data = AssemblyView(
        assembly=folded_asm, projection="front", pos=(0, 0)
    ).hidden_line_data()

    def _ids(data):
        return {getattr(key, "identifier", str(key)) for key in data.face_to_occ_face}

    assert _ids(posed_data) == _ids(folded_data)
    assert posed_data.bbox is not None and folded_data.bbox is not None
    np.testing.assert_allclose(posed_data.bbox, folded_data.bbox, atol=1e-6)
    assert inst.part._pose[0, 3] == pytest.approx(0.012)
    assert np.array_equal(folded.transform[:3, 3], (0.012, 0.0, 0.0))


def test_d2_import_step_overlay_bbox_moves_with_pose(tmp_path):
    native = _block()
    step_path = tmp_path / "body.step"
    result = export_step(native, str(step_path))
    assert result.success
    imported = Part(
        name="imported",
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    imported.import_step(step_path, name="Body")
    before = tessellate_imported_bodies(imported)
    assert before.meshes
    lo0, hi0 = before.meshes[0].bbox_si
    imported.set_pose(12 * mm, 0 * mm, 0 * mm)
    after = tessellate_imported_bodies(imported)
    lo1, hi1 = after.meshes[0].bbox_si
    np.testing.assert_allclose(lo1[0], lo0[0] + 0.012, atol=1e-12)
    np.testing.assert_allclose(hi1[0], hi0[0] + 0.012, atol=1e-12)
    np.testing.assert_allclose(lo1[1:], lo0[1:], atol=1e-12)
    np.testing.assert_allclose(hi1[1:], hi0[1:], atol=1e-12)


def test_posed_stl_vertices_match_posed_step_solid(tmp_path):
    from kenforma.export.stl import export_stl

    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    _, shapes = FeatureEvaluator(posed).evaluate()
    step_pts = np.array(_vertex_xyz_mm(shapes[0]))
    stl_path = tmp_path / "posed.stl"
    result = export_stl(posed, stl_path, deflection=0.5)
    assert result.n_triangles > 0
    coords = []
    raw = stl_path.read_bytes()
    off = 84
    while off + 50 <= len(raw):
        for k in range(3):
            base = off + 12 + k * 12
            coords.append(np.frombuffer(raw[base:base + 12], dtype="<f4"))
        off += 50
    mesh = np.vstack(coords)
    np.testing.assert_allclose(mesh.min(axis=0), step_pts.min(axis=0), atol=1e-3)
    np.testing.assert_allclose(mesh.max(axis=0), step_pts.max(axis=0), atol=1e-3)


def test_posed_import_plus_fillet_overlay_matches_posed_step(tmp_path):
    from kenforma.geometry.step_import import import_has_native_edits

    native = _block()
    step_path = tmp_path / "body.step"
    assert export_step(native, str(step_path)).success
    imported = Part(
        name="imported",
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    imported.import_step(step_path, name="Body")
    planes = [f for f in imported.named_faces() if ".plane_" in f.identifier]
    assert planes
    imported.fillet(planes[-1], radius=1.0 * mm, name="R1")
    assert import_has_native_edits(imported)
    imported.set_pose(12 * mm, 0 * mm, 0 * mm)
    overlay = tessellate_imported_bodies(imported)
    assert overlay.meshes
    lo, hi = overlay.meshes[0].bbox_si
    _, shapes = FeatureEvaluator(imported).evaluate()
    pts = np.array(_vertex_xyz_mm(shapes[0])) * 0.001
    np.testing.assert_allclose(lo, pts.min(axis=0), atol=2e-3)
    np.testing.assert_allclose(hi, pts.max(axis=0), atol=2e-3)


def _probe_block() -> Part:
    part = Part(
        name="block",
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name="outline")
    def outline(sk):
        sk.polyline(
            [
                (0 * mm, 0 * mm),
                (100 * mm, 0 * mm),
                (100 * mm, 10 * mm),
                (0 * mm, 10 * mm),
            ],
            name="outline",
        )
        return sk

    part.extrude(outline, depth=5 * mm, name="Boss1")
    return part


def test_posed_named_faces_bind_like_unposed_twin():
    posed = _probe_block()
    posed.set_pose(12 * mm, -7 * mm, 30 * mm,
                   rx=20 * degree, ry=35 * degree, rz=50 * degree)
    unposed = _probe_block()
    posed_faces = {face.identifier: face for face in posed.named_faces()}
    unposed_faces = {face.identifier: face for face in unposed.named_faces()}
    assert set(posed_faces) == set(unposed_faces)
    assert len(posed_faces) == 6
    for ident, pf in posed_faces.items():
        uf = unposed_faces[ident]
        p_occ = pf.occ_faces()
        u_occ = uf.occ_faces()
        assert len(p_occ) == len(u_occ)
        assert len(p_occ) >= 1
        assert len(pf.edges) == len(uf.edges)


def test_mass_properties_of_posed_probe_equals_unposed_centroid():
    posed = _probe_block()
    posed.set_pose(12 * mm, -7 * mm, 30 * mm,
                   rx=20 * degree, ry=35 * degree, rz=50 * degree)
    unposed = _probe_block()
    props = mass_properties(posed)
    twin = mass_properties(unposed)
    np.testing.assert_allclose(twin.centre_of_mass, (50.0, 5.0, 2.5), atol=1e-4)
    np.testing.assert_allclose(props.centre_of_mass, twin.centre_of_mass, atol=1e-6)


def _countersink_plate() -> Part:
    part = Part(
        name="plate",
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name="disc")
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name="o")
        sk.circle(centre, 30 * mm, name="c")
        return sk

    part.extrude(disc, depth=10 * mm, name="Slab")
    top = part.offset_plane(part.XY_plane, offset=10 * mm)
    part.hole(
        plane=top, center=(0 * mm, 0 * mm),
        kind="countersink", size="M8", through=True,
    )
    return part


def _instance_face_ids(data):
    return {getattr(key, "identifier", str(key)) for key in data.face_to_occ_face}


def test_posed_countersink_step_labels_and_assembly_view_match_twin(tmp_path):
    posed = _countersink_plate()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm, rz=90 * degree)
    unposed = _countersink_plate()
    p_compound, _ = FeatureEvaluator(posed).evaluate()
    u_compound, _ = FeatureEvaluator(unposed).evaluate()
    posed_ids = set(_bind_active_faces(p_compound, posed))
    unposed_ids = set(_bind_active_faces(u_compound, unposed))
    assert posed_ids == unposed_ids
    assert posed_ids
    posed_out = tmp_path / "posed.step"
    unposed_out = tmp_path / "unposed.step"
    p_result = export_step(posed, str(posed_out))
    u_result = export_step(unposed, str(unposed_out))
    assert p_result.success and u_result.success
    p_text = posed_out.read_text(errors="replace", encoding='utf-8')
    u_text = unposed_out.read_text(errors="replace", encoding='utf-8')
    assert p_text.count("GEOMETRIC_TOLERANCE") == u_text.count("GEOMETRIC_TOLERANCE")
    # Writer, not a pose defect: CSink_M81.bore is bound but absent
    # from both STEP files. Compare the labels the exporter writes.
    written = {ident for ident in posed_ids if ident in u_text}
    for ident in written:
        assert ident in p_text

    T = np.eye(4)
    posed_asm = type(
        "A",
        (),
        {"name": "posed", "instances": [
            type("I", (), {"name": "block", "part": posed, "transform": T})(),
        ]},
    )()
    unposed_asm = type(
        "A",
        (),
        {"name": "unposed", "instances": [
            type("I", (), {"name": "block", "part": unposed, "transform": T})(),
        ]},
    )()
    posed_data = AssemblyView(
        assembly=posed_asm, projection="front", pos=(0, 0)
    ).hidden_line_data()
    unposed_data = AssemblyView(
        assembly=unposed_asm, projection="front", pos=(0, 0)
    ).hidden_line_data()
    assert _instance_face_ids(posed_data) == _instance_face_ids(unposed_data)


def _example_part(name: str):
    from kenforma.units import execute_kenforma_source

    source = (Path(__file__).resolve().parents[1]
              / "examples" / f"{name}.kenforma").read_text(encoding='utf-8')
    return execute_kenforma_source(source)["part"]


def test_turbopump_translation_and_oblique_keep_all_78_labels():
    unposed = _example_part("turbopump_impeller")
    u_compound, _ = FeatureEvaluator(unposed).evaluate()
    unposed_ids = set(_bind_active_faces(u_compound, unposed))
    assert len(unposed_ids) == 78

    translated = _example_part("turbopump_impeller")
    translated.set_pose(12 * mm, -7 * mm, 30 * mm)
    t_compound, _ = FeatureEvaluator(translated).evaluate()
    assert set(_bind_active_faces(t_compound, translated)) == unposed_ids

    oblique = _example_part("turbopump_impeller")
    oblique.set_pose(
        12 * mm, -7 * mm, 30 * mm,
        rx=20 * degree, ry=35 * degree, rz=50 * degree,
    )
    o_compound, _ = FeatureEvaluator(oblique).evaluate()
    assert set(_bind_active_faces(o_compound, oblique)) == unposed_ids


def test_nozzle_posed_binds_the_same_130_as_the_twin():
    unposed = _example_part("nozzle")
    posed = _example_part("nozzle")
    posed.set_pose(
        12 * mm, -7 * mm, 30 * mm,
        rx=20 * degree, ry=35 * degree, rz=50 * degree,
    )
    u_ids = set(_bind_active_faces(FeatureEvaluator(unposed).evaluate()[0], unposed))
    p_ids = set(_bind_active_faces(FeatureEvaluator(posed).evaluate()[0], posed))
    assert u_ids == p_ids
    assert len(u_ids) == 130
