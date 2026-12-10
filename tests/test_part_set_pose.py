"""Part.set_pose — one rigid placement, not a feature."""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm, second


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


def test_identity_is_eye():
    part = _block()
    ret = part.set_pose(0 * mm, 0 * mm, 0 * mm)
    assert ret is part
    np.testing.assert_allclose(part._pose, np.eye(4), atol=1e-12)


def test_pure_translation():
    part = _block()
    part.set_pose(12 * mm, -4 * mm, 8 * mm)
    np.testing.assert_allclose(part._pose[:3, 3], (0.012, -0.004, 0.008), atol=1e-12)
    np.testing.assert_allclose(part._pose[:3, :3], np.eye(3), atol=1e-12)


def test_pure_rotation_about_z():
    part = _block()
    part.set_pose(0 * mm, 0 * mm, 0 * mm, rz=90 * degree)
    np.testing.assert_allclose(part._pose[:3, 3], (0.0, 0.0, 0.0), atol=1e-12)
    np.testing.assert_allclose(
        part._pose[:3, :3],
        [[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]],
        atol=1e-12,
    )


def test_composition_is_rotation_then_translation():
    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=90 * degree)
    p = np.array([0.020, 0.0, 0.0])
    world = part._pose[:3, :3] @ p + part._pose[:3, 3]
    np.testing.assert_allclose(world, (0.012, 0.020, 0.0), atol=1e-12)
    from types import SimpleNamespace

    from kenforma.ui.gl.compiler import instance_world_transform

    T_inst = np.eye(4)
    T_inst[1, 3] = 0.040
    inst = SimpleNamespace(part=part, transform=T_inst)
    np.testing.assert_allclose(
        instance_world_transform(inst), T_inst @ part._pose, atol=1e-12
    )


def test_non_rigid_scale_raises_feature_build_error():
    from kenforma.export.step import FeatureBuildError
    from kenforma.part import RIGID_POSE_REFUSAL

    part = _block()
    before = np.array(part._pose, copy=True)
    scaled = np.eye(4)
    scaled[0, 0] = 2.0
    with pytest.raises(FeatureBuildError) as excinfo:
        part.set_pose(scaled)
    assert str(excinfo.value) == RIGID_POSE_REFUSAL
    np.testing.assert_array_equal(part._pose, before)


def test_non_rigid_shear_raises_feature_build_error():
    from kenforma.export.step import FeatureBuildError
    from kenforma.part import RIGID_POSE_REFUSAL

    part = _block()
    before = np.array(part._pose, copy=True)
    shear = np.eye(4)
    shear[0, 1] = 0.5
    with pytest.raises(FeatureBuildError) as excinfo:
        part.set_pose(shear)
    assert str(excinfo.value) == RIGID_POSE_REFUSAL
    np.testing.assert_array_equal(part._pose, before)


def _assert_matrix_refusal_leaves_pose_and_undo(matrix, message):
    from kenforma.export.step import FeatureBuildError

    part = _block()
    part.set_pose(3 * mm, 0 * mm, 0 * mm)
    before = np.array(part._pose, copy=True)
    with pytest.raises(FeatureBuildError) as excinfo:
        part.set_pose(matrix)
    assert str(excinfo.value) == message
    np.testing.assert_array_equal(part._pose, before)
    assert part.undo() is True
    np.testing.assert_allclose(part._pose, np.eye(4), atol=1e-12)


def test_nan_rotation_raises_feature_build_error():
    from kenforma.part import POSE_FINITE_REFUSAL

    T = np.eye(4)
    T[0, 1] = float("nan")
    _assert_matrix_refusal_leaves_pose_and_undo(T, POSE_FINITE_REFUSAL)
    assert POSE_FINITE_REFUSAL == "Part.set_pose transform must be finite."


def test_inf_translation_raises_feature_build_error():
    from kenforma.part import POSE_FINITE_REFUSAL

    T = np.eye(4)
    T[0, 3] = float("inf")
    _assert_matrix_refusal_leaves_pose_and_undo(T, POSE_FINITE_REFUSAL)


def test_reflection_raises_feature_build_error():
    from kenforma.part import RIGID_POSE_REFUSAL

    T = np.diag([-1.0, 1.0, 1.0, 1.0])
    _assert_matrix_refusal_leaves_pose_and_undo(T, RIGID_POSE_REFUSAL)


def test_bad_last_row_raises_feature_build_error():
    from kenforma.part import RIGID_POSE_REFUSAL

    T = np.eye(4)
    T[3] = [0.0, 0.0, 1e-3, 1.0]
    _assert_matrix_refusal_leaves_pose_and_undo(T, RIGID_POSE_REFUSAL)


def test_translation_over_1km_raises_feature_build_error():
    from kenforma.part import POSE_TRANSLATION_REFUSAL

    T = np.eye(4)
    T[0, 3] = 1001.0
    _assert_matrix_refusal_leaves_pose_and_undo(T, POSE_TRANSLATION_REFUSAL)


def test_six_arg_translation_over_1km_raises_feature_build_error():
    from kenforma.export.step import FeatureBuildError
    from kenforma.part import POSE_TRANSLATION_REFUSAL

    part = _block()
    part.set_pose(3 * mm, 0 * mm, 0 * mm)
    before = np.array(part._pose, copy=True)
    with pytest.raises(FeatureBuildError) as excinfo:
        part.set_pose(1001 * 1000 * mm, 0 * mm, 0 * mm)
    assert str(excinfo.value) == POSE_TRANSLATION_REFUSAL
    np.testing.assert_array_equal(part._pose, before)
    assert part.undo() is True
    np.testing.assert_allclose(part._pose, np.eye(4), atol=1e-12)


def test_near_identity_snaps_to_exact_eye():
    part = _block()
    T = np.eye(4)
    T[0, 0] = 1.0 - 1e-13
    part.set_pose(T)
    np.testing.assert_array_equal(part._pose, np.eye(4))
    part.set_pose(0 * mm, 0 * mm, 0 * mm, rz=360 * degree)
    np.testing.assert_array_equal(part._pose, np.eye(4))


def test_three_axis_rotation_is_rx_ry_rz_not_rz_ry_rx():
    rx, ry, rz = (math.radians(30), math.radians(45), math.radians(60))
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    Rx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]])
    Ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]])
    Rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]])
    want = Rx @ Ry @ Rz
    other = Rz @ Ry @ Rx
    part = _block()
    part.set_pose(
        12 * mm, -4 * mm, 8 * mm,
        rx=30 * degree, ry=45 * degree, rz=60 * degree,
    )
    np.testing.assert_allclose(part._pose[:3, :3], want, atol=1e-12)
    assert not np.allclose(part._pose[:3, :3], other, atol=1e-6)


def test_rigid_matrix_form_is_accepted():
    part = _block()
    T = np.eye(4)
    T[0, 3] = 0.012
    c = math.cos(math.radians(15))
    s = math.sin(math.radians(15))
    T[:3, :3] = [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]]
    part.set_pose(T)
    np.testing.assert_allclose(part._pose, T, atol=1e-12)


def test_save_load_round_trip(tmp_path):
    from kenforma.runner import KenformaRunner

    src = tmp_path / "posed.kenforma"
    src.write_text(
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, degree, mm\n"
        "part = Part(name='block', units=UnitSystem(length=mm, angle=degree),\n"
        "            material=Material.aluminum(), registry=ColorRegistry())\n"
        "@part.sketch(part.XY_plane, name='outline')\n"
        "def outline(sk):\n"
        "    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),\n"
        "                 (20 * mm, 10 * mm), (0 * mm, 10 * mm)], name='outline')\n"
        "    return sk\n"
        "part.extrude(outline, depth=5 * mm, name='Boss1')\n"
        "part.set_pose(12.0 * mm, 0.0 * mm, 4.0 * mm, "
        "0.0 * degree, 0.0 * degree, 15.0 * degree)\n"
    , encoding='utf-8')
    first = KenformaRunner().run(str(src))
    assert first.success and first.part is not None
    copy = tmp_path / "posed_reload.kenforma"
    copy.write_text(src.read_text(encoding='utf-8'), encoding='utf-8')
    second = KenformaRunner().run(str(copy))
    assert second.success and second.part is not None
    np.testing.assert_allclose(second.part._pose, first.part._pose, atol=1e-12)
    np.testing.assert_allclose(first.part._pose[:3, 3], (0.012, 0.0, 0.004), atol=1e-12)


def test_set_pose_is_one_undo_step():
    part = _block()
    identity = np.array(part._pose, copy=True)
    part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    assert part.undo() is True
    np.testing.assert_allclose(part._pose, identity, atol=1e-12)
    assert part.redo() is True
    np.testing.assert_allclose(part._pose[:3, 3], (0.012, 0.0, 0.0), atol=1e-12)


def test_set_pose_stores_the_six_vector():
    part = _block()
    ret = part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    assert ret is part
    np.testing.assert_allclose(part._pose[:3, 3], (0.012, 0.0, 0.0), atol=1e-12)
    expected = np.array(
        [
            [math.cos(math.radians(15)), -math.sin(math.radians(15)), 0.0],
            [math.sin(math.radians(15)), math.cos(math.radians(15)), 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    np.testing.assert_allclose(part._pose[:3, :3], expected, atol=1e-12)


def test_a_second_call_replaces():
    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm)
    part.set_pose(0 * mm, 4 * mm, 0 * mm)
    np.testing.assert_allclose(part._pose[:3, 3], (0.0, 0.004, 0.0), atol=1e-12)


def test_omitted_rotations_are_zero():
    part = _block()
    part.set_pose(1 * mm, 2 * mm, 3 * mm)
    np.testing.assert_allclose(part._pose[:3, :3], np.eye(3), atol=1e-12)


def test_snapshot_undo_restores_pose():
    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm)
    assert part.undo() is True
    np.testing.assert_allclose(part._pose, np.eye(4), atol=1e-12)
    assert part.redo() is True
    np.testing.assert_allclose(part._pose[:3, 3], (0.012, 0.0, 0.0), atol=1e-12)


def test_independent_copy_copies_pose_and_does_not_share():
    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm)
    clone = part.independent_copy()
    np.testing.assert_allclose(clone._pose, part._pose, atol=1e-12)
    clone._pose[:3, 3] = (0.0, 0.0, 0.0)
    np.testing.assert_allclose(part._pose[:3, 3], (0.012, 0.0, 0.0), atol=1e-12)


def test_geometry_hash_of_posed_block_equals_unposed_twin():
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    unposed = _block()
    assert posed.geometry_hash == unposed.geometry_hash
    assert posed.name == "block"
    assert posed.name == unposed.name


def test_non_quantity_translation():
    part = _block()
    before = np.array(part._pose, copy=True)
    with pytest.raises(TypeError) as excinfo:
        part.set_pose(1.0, 0 * mm, 0 * mm)
    assert str(excinfo.value) == (
        "Part.set_pose(tx=...) requires a length Quantity (e.g. 1.0 * mm), got float."
    )
    np.testing.assert_array_equal(part._pose, before)


def test_non_length_quantity_translation():
    part = _block()
    before = np.array(part._pose, copy=True)
    with pytest.raises(TypeError) as excinfo:
        part.set_pose(1.0 * second, 0 * mm, 0 * mm)
    assert str(excinfo.value) == (
        "Part.set_pose(tx=...) requires a length Quantity "
        "(e.g. 1.0 * mm); got a Quantity with non-length dimensionality."
    )
    np.testing.assert_array_equal(part._pose, before)


def test_angle_wording_uses_part_set_pose_rx():
    part = _block()
    before = np.array(part._pose, copy=True)
    with pytest.raises(TypeError) as excinfo:
        part.set_pose(0 * mm, 0 * mm, 0 * mm, rx=1.0)
    assert str(excinfo.value) == (
        "Part.set_pose(rx) requires an angle Quantity (e.g. 90 * degree), got float."
    )
    np.testing.assert_array_equal(part._pose, before)


def test_non_finite_translation_leaves_pose():
    part = _block()
    part.set_pose(3 * mm, 0 * mm, 0 * mm)
    before = np.array(part._pose, copy=True)
    with pytest.raises(ValueError) as excinfo:
        part.set_pose(float("nan") * mm, 0 * mm, 0 * mm)
    assert str(excinfo.value) == ("Part.set_pose(tx=...) must be finite, got nan mm.")
    np.testing.assert_array_equal(part._pose, before)


def test_brep_reuse_key_no_argument_equals_posed_true():
    from kenforma.geometry.brep_cache import brep_reuse_key

    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm)
    bare = brep_reuse_key(part)
    explicit = brep_reuse_key(part, posed=True)
    unposed = brep_reuse_key(part, posed=False)
    assert bare == explicit
    assert "|pose=" in bare
    assert "|pose=" not in unposed
    identity = _block()
    assert "|pose=" not in brep_reuse_key(identity)
    assert brep_reuse_key(identity) == brep_reuse_key(identity, posed=False)


def test_brep_reuse_key_pose_token_rounds_to_documented_decimals():
    from kenforma.geometry.brep_cache import (
        POSE_REUSE_DECIMALS,
        _pose_reuse_token,
        brep_reuse_key,
    )

    assert POSE_REUSE_DECIMALS == 12
    a = _block()
    b = _block()
    a.set_pose(12 * mm, 0 * mm, 0 * mm)
    b.set_pose(12 * mm, 0 * mm, 0 * mm)
    assert brep_reuse_key(a) == brep_reuse_key(b)
    token = _pose_reuse_token(a._pose)
    assert token == ','.join(
        repr(round(float(a._pose[row, col]), POSE_REUSE_DECIMALS))
        for row in range(3) for col in range(4)
    )
    assert token in brep_reuse_key(a)

    close = _block()
    close.set_pose(12 * mm, 0 * mm, 0 * mm)
    close._pose = np.array(close._pose, dtype=np.float64, copy=True)
    close._pose[0, 3] += 10.0 ** (-(POSE_REUSE_DECIMALS + 1))
    assert brep_reuse_key(close) == brep_reuse_key(a)

    different = _block()
    different.set_pose(12 * mm, 0 * mm, 0 * mm)
    different._pose = np.array(different._pose, dtype=np.float64, copy=True)
    different._pose[0, 3] += 10.0 ** (-(POSE_REUSE_DECIMALS - 1))
    assert brep_reuse_key(different) != brep_reuse_key(a)


def test_three_view_layout_of_posed_block_equals_unposed_twin():
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.sheet import Sheet

    posed = _block()
    posed.set_pose(0 * mm, 0 * mm, 0 * mm, rz=90 * degree)
    unposed = _block()
    posed_views = Drawing(sheet=Sheet.B()).standard_layout("three_view", part=posed)
    unposed_views = Drawing(sheet=Sheet.B()).standard_layout(
        "three_view", part=unposed
    )
    assert len(posed_views) == len(unposed_views) == 3
    for pv, uv in zip(posed_views, unposed_views):
        assert pv.projection == uv.projection
        np.testing.assert_allclose(pv.pos, uv.pos, atol=1e-9)
        assert pv.scale == uv.scale


def test_pose_expected_attrs_maps_cone_sphere_and_torus():
    from kenforma.geometry.face_frame import _pose_expected_attrs

    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=90 * degree)

    cone = _pose_expected_attrs(
        part,
        {
            "kind": "cone",
            "apex": (10.0, 0.0, 0.0),
            "axis": (1.0, 0.0, 0.0),
            "half_angle": 0.5,
        },
    )
    np.testing.assert_allclose(cone["apex"], (12.0, 10.0, 0.0), atol=1e-9)
    np.testing.assert_allclose(cone["axis"], (0.0, 1.0, 0.0), atol=1e-9)
    assert cone["half_angle"] == 0.5
    assert cone["kind"] == "cone"

    sphere = _pose_expected_attrs(
        part,
        {"kind": "sphere", "center": (0.0, 0.0, 5.0), "radius": 3.0},
    )
    np.testing.assert_allclose(sphere["center"], (12.0, 0.0, 5.0), atol=1e-9)
    assert sphere["radius"] == 3.0

    torus = _pose_expected_attrs(
        part,
        {
            "kind": "torus",
            "center": (0.0, 5.0, 0.0),
            "axis": (0.0, 0.0, 1.0),
            "major_radius": 4.0,
            "minor_radius": 1.0,
        },
    )
    np.testing.assert_allclose(torus["center"], (7.0, 0.0, 0.0), atol=1e-9)
    np.testing.assert_allclose(torus["axis"], (0.0, 0.0, 1.0), atol=1e-9)
    assert torus["major_radius"] == 4.0
    assert torus["minor_radius"] == 1.0


def test_inspect_and_query_bbox_stay_part_local():
    from kenforma.ai._inspect import inspect_part
    from kenforma.ai._tools import _query_bbox

    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm, rz=90 * degree)
    unposed = _block()
    state = inspect_part(posed)
    twin = inspect_part(unposed)
    assert state.bbox_min_si == twin.bbox_min_si
    assert state.bbox_max_si == twin.bbox_max_si
    assert state.aabb_volume_si == twin.aabb_volume_si
    assert _query_bbox(posed) == _query_bbox(unposed)
    posed_box = posed.bbox_si()
    assert posed_box != posed._unposed_bbox_si()


def test_pose_property_returns_a_copy():
    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm)
    got = part.pose
    got[0, 3] = 0.0
    np.testing.assert_allclose(part._pose[0, 3], 0.012, atol=1e-12)
    assert part.pose is not part._pose


def _count_signature(glsl: str, name: str) -> int:
    return glsl.count(f"float {name}(vec3 p)")


def test_wrap_sdf_scene_is_idempotent_and_handles_empty():
    from kenforma.ui.gl.compiler import (
        EMPTY_SCENE_GLSL,
        wrap_sdf_scene_with_part_pose,
    )

    wrapped = wrap_sdf_scene_with_part_pose(EMPTY_SCENE_GLSL)
    assert _count_signature(wrapped, "sdf_scene") == 1
    assert _count_signature(wrapped, "sdf_scene_unposed") == 1
    assert wrapped.count("uPartPoseInv") == 2
    assert "uniform mat4 uPartPoseInv = mat4(1.0);" in wrapped
    again = wrap_sdf_scene_with_part_pose(wrapped)
    assert again == wrapped


def test_wrap_sdf_scene_without_signature_stays_unwrapped():
    from kenforma.ui.gl.compiler import wrap_sdf_scene_with_part_pose

    raw = "float other(vec3 p) { return 1e9; }\n"
    with pytest.warns(UserWarning, match="no sdf_scene signature"):
        assert wrap_sdf_scene_with_part_pose(raw) == raw


def test_part_pose_inverse_matches_inv_pose_and_pending():
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui.triad_commit import _apply_pending
    from kenforma.ui.triad_session import TriadSession

    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._part_ref = part
    view._triad_session = None
    want = np.linalg.inv(np.asarray(part._pose, dtype=np.float64))
    got = KenformaGLViewport._part_pose_inverse(view)
    np.testing.assert_allclose(got, want.astype(np.float32), atol=1e-6)

    session = TriadSession(
        name="part",
        origin=(0.0, 0.0, 0.0),
        kind="body",
        translate_mm=(5.0, 0.0, 0.0),
        rotate_deg=10.0,
        rotate_axis="z",
    )
    view._triad_session = session
    pending = _apply_pending(
        part._pose,
        session.translate_mm,
        session.rotate_deg,
        session.rotate_axis,
        rotation=session.pending_rotation,
    )
    want_pending = np.linalg.inv(pending)
    got_pending = KenformaGLViewport._part_pose_inverse(view)
    np.testing.assert_allclose(got_pending, want_pending.astype(np.float32), atol=1e-6)


def test_compile_assembly_row_is_inverse_of_instance_times_part_pose():
    from types import SimpleNamespace

    from kenforma.ui.gl.compiler import GlslSdfCompiler

    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    T_inst = np.eye(4)
    T_inst[0, 3] = 0.050
    inst = SimpleNamespace(part=part, transform=T_inst, _initial_transform=None)
    compiler = GlslSdfCompiler()
    compiler.compile_assembly(SimpleNamespace(instances=[inst], name="a"))
    T = T_inst @ np.asarray(part._pose, dtype=float)
    inv = np.linalg.inv(T)
    row = compiler.last_instance_transforms[0]
    np.testing.assert_allclose(row[0], inv[:3, :3], atol=1e-9)
    np.testing.assert_allclose(row[1], inv[:3, 3], atol=1e-9)
    posed_box = compiler._part_world_bbox(part, T)
    jobs = compiler._world_bboxes_for_instances([(0, part, T)])
    assert jobs[0][1].min == posed_box.min
    assert jobs[0][1].max == posed_box.max
    unposed_box = compiler._part_world_bbox(part, T_inst)
    assert posed_box.min != unposed_box.min


def test_instance_tiers_traces_posed_box_when_unposed_is_off_screen():
    from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE, select_tiers
    from kenforma.ui.gl.camera import OrbitCamera, screen_up
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.compiler import instance_world_transform
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from types import SimpleNamespace

    part = _block()
    part.set_pose(2000 * mm, 0 * mm, 0 * mm)
    inst = SimpleNamespace(part=part, transform=np.eye(4), _initial_transform=None)
    compiler = GlslSdfCompiler()
    posed_bb = compiler._part_world_bbox(part, instance_world_transform(inst))
    unposed_bb = compiler._part_world_bbox(part, np.eye(4))
    posed = (tuple(posed_bb.min), tuple(posed_bb.max))
    unposed = (tuple(unposed_bb.min), tuple(unposed_bb.max))

    cam = OrbitCamera()
    cam.azimuth = 0.0
    cam.elevation = 0.0
    cam.distance = 2.0
    cam.target = np.array([2.01, 0.005, 0.0025])
    cam.fov = 20.0
    width, height = 800, 600
    pos = cam.position()
    up = screen_up(cam) or (0.0, 0.0, 1.0)
    assert select_tiers([unposed], pos, cam.target, float(cam.fov), width, height, up=up) == [
        TIER_SKIP
    ]
    assert select_tiers([posed], pos, cam.target, float(cam.fov), width, height, up=up) == [
        TIER_TRACE
    ]
    stub = SimpleNamespace(
        _assembly_bounds=[posed],
        _lod_skip_instances=None,
        _lod_live_ids=None,
        _brick_cache=None,
        _camera=cam,
    )
    assert KenformaGLViewport.instance_tiers(stub, width, height) == [TIER_TRACE]


def test_face_resolver_uses_instance_times_part_pose():
    from kenforma.gpu.face_pick import FaceResolver, world_to_local
    from kenforma.ui.gl.viewport import instance_pick_transform
    from types import SimpleNamespace

    unposed = _block()
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    T_inst = np.eye(4)
    T_inst[1, 3] = 0.040
    inst = SimpleNamespace(part=posed, transform=T_inst)
    p_local = np.array([0.010, 0.005, 0.005])
    site = instance_pick_transform(inst)
    world = (site @ np.append(p_local, 1.0))[:3]
    posed_id, _ = FaceResolver(posed).resolve(world_to_local(world, site))
    unposed_id, _ = FaceResolver(unposed).resolve(p_local)
    assert posed_id == unposed_id
    assert posed_id is not None


def test_edge_resolver_uses_instance_times_part_pose():
    pytest.importorskip("OCC.Core.BRepBuilderAPI")
    from kenforma.gpu.edge_pick import EdgeResolver
    from kenforma.gpu.face_pick import world_to_local
    from kenforma.ui.gl.viewport import instance_pick_transform
    from types import SimpleNamespace

    unposed = _block()
    posed = _block()
    posed.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    T_inst = np.eye(4)
    T_inst[0, 3] = 0.030
    inst = SimpleNamespace(part=posed, transform=T_inst)
    p_local = np.array([0.010, 0.000, 0.000])
    site = instance_pick_transform(inst)
    world = (site @ np.append(p_local, 1.0))[:3]
    posed_id, _ = EdgeResolver(posed).resolve(
        tuple(float(v) for v in world_to_local(world, site))
    )
    unposed_id, _ = EdgeResolver(unposed).resolve(tuple(float(v) for v in p_local))
    assert unposed_id is not None
    assert posed_id == unposed_id


def test_instance_pick_transform_equals_effective_world_transform():
    from types import SimpleNamespace

    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.viewport import instance_pick_transform

    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    T_init = np.eye(4)
    T_init[0, 3] = 0.050
    inst = SimpleNamespace(
        part=part, transform=np.eye(4), _initial_transform=T_init,
    )
    pick = instance_pick_transform(inst)
    draw = GlslSdfCompiler._effective_world_transform(inst)
    np.testing.assert_allclose(pick, draw, atol=1e-12)
    assert not np.allclose(pick, part._pose, atol=1e-9)
    compiler = GlslSdfCompiler()
    compiler.compile_assembly(SimpleNamespace(instances=[inst], name="a"))
    inv = np.linalg.inv(draw)
    row = compiler.last_instance_transforms[0]
    np.testing.assert_allclose(row[0], inv[:3, :3], atol=1e-9)
    np.testing.assert_allclose(row[1], inv[:3, 3], atol=1e-9)


def test_scene_bounds_and_fit_use_posed_bbox():
    from kenforma.ui.gl.viewport import KenformaGLViewport

    part = _block()
    part.set_pose(2000 * mm, 0 * mm, 0 * mm)
    posed = part.bbox_si()
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._part_ref = part
    view._assembly_instances = []
    view._assembly_materials = None
    bounds = KenformaGLViewport.scene_bounds(view)
    assert bounds is not None
    np.testing.assert_allclose(bounds[0], posed[0], atol=1e-12)
    np.testing.assert_allclose(bounds[1], posed[1], atol=1e-12)
    assert bounds[0][0] == pytest.approx(2.0, abs=1e-9)

    fitted = []

    class _Cam:
        def fit(self, lo, hi, **_kwargs):
            fitted.append((tuple(lo), tuple(hi)))
            self.target = np.array(
                [(lo[i] + hi[i]) * 0.5 for i in range(3)], dtype=float)

    view._camera = _Cam()
    view.update = lambda: None
    assert KenformaGLViewport.fit_scene(view) is True
    assert fitted
    lo, hi = fitted[0]
    centre_x = 0.5 * (lo[0] + hi[0])
    assert centre_x == pytest.approx(2.010, abs=1e-6)


def test_shared_overlay_mesh_keeps_each_instance_pose():
    from kenforma.geometry.step_tessellate import (
        TessellationMesh,
        _apply_overlay_pose,
    )

    mesh = TessellationMesh(
        feature_name="Body",
        positions=[(0.0, 0.0, 0.0), (0.020, 0.0, 0.0)],
        indices=[(0, 1, 0)],
        normals=[(0.0, 0.0, 1.0)],
        bbox_si=((0.0, 0.0, 0.0), (0.020, 0.0, 0.0)),
    )
    original = list(mesh.positions)
    part_a = _block()
    part_a.set_pose(12 * mm, 0 * mm, 0 * mm)
    part_b = _block()
    part_b.set_pose(0 * mm, 8 * mm, 0 * mm)
    meshes_a = _apply_overlay_pose(part_a, [mesh])
    meshes_b = _apply_overlay_pose(part_b, [mesh])
    assert mesh.positions == original
    assert getattr(mesh, "_overlay_pose_applied", None) is None
    assert meshes_a[0] is not mesh
    assert meshes_b[0] is not mesh
    assert meshes_a[0] is not meshes_b[0]
    np.testing.assert_allclose(meshes_a[0].positions[0], (0.012, 0.0, 0.0), atol=1e-12)
    np.testing.assert_allclose(meshes_b[0].positions[0], (0.0, 0.008, 0.0), atol=1e-12)


def test_face_world_entries_uses_instance_name_map():
    from types import SimpleNamespace

    from kenforma.ui.box_select import face_aabb_si, world_aabb
    from kenforma.ui.gl.compiler import compose_part_pose
    from kenforma.ui.gl.viewport import KenformaGLViewport

    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm)
    T_a = np.eye(4)
    T_a[1, 3] = 0.040
    T_b = np.eye(4)
    T_b[2, 3] = 0.080
    inst_a = SimpleNamespace(
        name="left", part=part, transform=T_a, _initial_transform=None,
    )
    inst_b = SimpleNamespace(
        name="right", part=part, transform=T_b, _initial_transform=None,
    )
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._assembly_instances = [inst_a, inst_b]
    view._part_ref = part
    assert KenformaGLViewport._instance_named(view, "right") is inst_b
    assert view._instance_name_map[2]["left"] is inst_a
    entries_a = KenformaGLViewport._face_world_entries(view, part, "left", None)
    entries_b = KenformaGLViewport._face_world_entries(view, part, "right", None)
    top_a = next(row for row in entries_a if row[1] == "Boss1.top")
    top_b = next(row for row in entries_b if row[1] == "Boss1.top")
    lo, hi = face_aabb_si(part, "Boss1.top")
    want_a = world_aabb(lo, hi, compose_part_pose(T_a, part))
    want_b = world_aabb(lo, hi, compose_part_pose(T_b, part))
    np.testing.assert_allclose(top_a[3], want_a, atol=1e-9)
    np.testing.assert_allclose(top_b[3], want_b, atol=1e-9)
    assert not np.allclose(top_a[3], top_b[3], atol=1e-9)


def test_posed_part_face_world_aabb_matches_once():
    from kenforma.ui.box_select import face_aabb_si, world_aabb
    from kenforma.ui.gl.compiler import compose_part_pose
    from kenforma.ui.gl.viewport import KenformaGLViewport

    part = _block()
    part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._assembly_instances = []
    view._part_ref = part
    entries = KenformaGLViewport._face_world_entries(view, part, None, None)
    top = next(row for row in entries if row[1] == "Boss1.top")
    T = compose_part_pose(None, part)
    lo, hi = face_aabb_si(part, "Boss1.top")
    want = world_aabb(lo, hi, T)
    np.testing.assert_allclose(top[3], want, atol=1e-9)
    unposed = world_aabb(lo, hi, np.eye(4))
    assert not np.allclose(top[3], unposed, atol=1e-9)


def test_part_document_instance_tiers_are_empty():
    from types import SimpleNamespace

    from kenforma.ui.gl.viewport import KenformaGLViewport

    stub = SimpleNamespace(
        _assembly_bounds=None,
        _lod_skip_instances=None,
        _lod_live_ids=None,
        _brick_cache=None,
        _camera=None,
    )
    assert KenformaGLViewport.instance_tiers(stub, 800, 600) == []
