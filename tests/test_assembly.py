"""
tests/test_assembly.py
======================
Tests for kenforma.assembly:
    Assembly, PartInstance, MateConstraint, MateType,
    FaceRef, AxisRef, transform helpers

Run with:
    pytest tests/test_assembly.py -v
"""

import math
from pathlib import Path

import numpy as np
import pint
import pytest

from kenforma.assembly import (
    Assembly, PartInstance, MateConstraint, MateType,
    FaceRef, AxisRef,
    _rot_x, _rot_y, _rot_z,
)
from kenforma.units import UnitSystem, inch, degree, mm


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def units_inch():
    return UnitSystem(length=inch, angle=degree)

@pytest.fixture
def units_mm():
    return UnitSystem(length=mm, angle=degree)

@pytest.fixture
def examples_dir():
    return Path(__file__).parent.parent / 'examples'

@pytest.fixture
def dummy_instance(units_inch):
    """A PartInstance with no part file — for transform/mate tests."""
    return PartInstance(
        name='test_inst',
        source_path=Path('test.kenforma'),
        part=None,
        units=units_inch,
    )

@pytest.fixture
def assembly_inch(units_inch, examples_dir):
    return Assembly(name='test_asm', units=units_inch,
                    base_path=examples_dir)


# ── Rotation helpers ──────────────────────────────────────────────────────────

class TestRotationHelpers:

    def test_rot_x_identity_at_zero(self):
        R = _rot_x(0.0)
        np.testing.assert_allclose(R, np.eye(3), atol=1e-12)

    def test_rot_x_90(self):
        R = _rot_x(math.pi / 2)
        # [1,0,0] unchanged; [0,1,0] → [0,0,1]
        np.testing.assert_allclose(R @ [1,0,0], [1,0,0], atol=1e-12)
        np.testing.assert_allclose(R @ [0,1,0], [0,0,1], atol=1e-12)

    def test_rot_y_90(self):
        R = _rot_y(math.pi / 2)
        np.testing.assert_allclose(R @ [0,1,0], [0,1,0], atol=1e-12)
        np.testing.assert_allclose(R @ [0,0,1], [1,0,0],  atol=1e-10)

    def test_rot_z_90(self):
        R = _rot_z(math.pi / 2)
        np.testing.assert_allclose(R @ [1,0,0], [0,1,0], atol=1e-12)
        np.testing.assert_allclose(R @ [0,1,0], [-1,0,0], atol=1e-12)

    def test_rot_matrices_are_orthogonal(self):
        for R in (_rot_x(1.2), _rot_y(0.7), _rot_z(2.3)):
            np.testing.assert_allclose(R @ R.T, np.eye(3), atol=1e-12)

    def test_rot_matrices_det_one(self):
        for R in (_rot_x(0.5), _rot_y(1.0), _rot_z(1.5)):
            assert abs(np.linalg.det(R) - 1.0) < 1e-12


# ── PartInstance — transforms ─────────────────────────────────────────────────

class TestPartInstanceTransforms:

    def test_default_transform_is_identity(self, dummy_instance):
        np.testing.assert_array_equal(dummy_instance.transform, np.eye(4))

    def test_fixed_resets_to_identity(self, dummy_instance):
        dummy_instance.translate(1.0*inch, 2.0*inch, 3.0*inch)
        dummy_instance.fixed()
        np.testing.assert_array_equal(dummy_instance.transform, np.eye(4))

    def test_fixed_returns_self(self, dummy_instance):
        result = dummy_instance.fixed()
        assert result is dummy_instance

    def test_translate_xyz(self, dummy_instance):
        dummy_instance.translate(1.0*inch, 0.0*inch, 0.0*inch)  # 1 inch in X
        t = dummy_instance.transform[:3, 3]
        np.testing.assert_allclose(t[0], 0.0254, rtol=1e-6)  # 1 in = 0.0254 m
        np.testing.assert_allclose(t[1], 0.0, atol=1e-12)
        np.testing.assert_allclose(t[2], 0.0, atol=1e-12)

    def test_translate_accumulates(self, dummy_instance):
        dummy_instance.translate(1.0*inch, 0.0*inch, 0.0*inch)
        dummy_instance.translate(0.0*inch, 2.0*inch, 0.0*inch)
        t = dummy_instance.transform[:3, 3]
        np.testing.assert_allclose(t[0], 0.0254,       rtol=1e-6)
        np.testing.assert_allclose(t[1], 2 * 0.0254,   rtol=1e-6)

    def test_translate_returns_self(self, dummy_instance):
        result = dummy_instance.translate(1.0*inch, 0.0*inch, 0.0*inch)
        assert result is dummy_instance

    def test_translate_array_input(self, dummy_instance):
        dummy_instance.translate(np.array([1.0, 2.0, 3.0]) * inch)
        t = dummy_instance.transform[:3, 3]
        np.testing.assert_allclose(t[0], 0.0254,   rtol=1e-6)
        np.testing.assert_allclose(t[1], 2*0.0254,  rtol=1e-6)
        np.testing.assert_allclose(t[2], 3*0.0254,  rtol=1e-6)

    def test_rotate_z_90(self, dummy_instance):
        dummy_instance.rotate_z(90.0*degree)   # 90 degrees
        R = dummy_instance.transform[:3, :3]
        # X-axis should now point in +Y direction
        np.testing.assert_allclose(R @ [1,0,0], [0,1,0], atol=1e-12)

    def test_rotate_x_90(self, dummy_instance):
        dummy_instance.rotate_x(90.0*degree)
        R = dummy_instance.transform[:3, :3]
        np.testing.assert_allclose(R @ [0,1,0], [0,0,1], atol=1e-12)

    def test_rotate_y_90(self, dummy_instance):
        dummy_instance.rotate_y(90.0*degree)
        R = dummy_instance.transform[:3, :3]
        np.testing.assert_allclose(R @ [0,0,1], [1,0,0],  atol=1e-10)

    def test_rotation_preserves_orthogonality(self, dummy_instance):
        dummy_instance.rotate_x(30.0*degree).rotate_y(45.0*degree).rotate_z(60.0*degree)
        R = dummy_instance.transform[:3, :3]
        np.testing.assert_allclose(R @ R.T, np.eye(3), atol=1e-10)

    def test_set_transform_raw(self, dummy_instance):
        T = np.eye(4)
        T[0, 3] = 1.5
        dummy_instance.set_transform(T)
        np.testing.assert_array_equal(dummy_instance.transform, T)

    def test_set_transform_wrong_shape_raises(self, dummy_instance):
        with pytest.raises(ValueError, match='4,4'):
            dummy_instance.set_transform(np.eye(3))

    def test_set_pose_translation_only(self, dummy_instance):
        # Rotation kwargs default to zero radians — no need to pass them
        # explicitly. This was a Phase D fix.
        dummy_instance.set_pose(1.0*inch, 2.0*inch, 3.0*inch)
        t = dummy_instance.transform[:3, 3]
        np.testing.assert_allclose(t[0], 0.0254,   rtol=1e-6)
        np.testing.assert_allclose(t[1], 2*0.0254,  rtol=1e-6)
        np.testing.assert_allclose(t[2], 3*0.0254,  rtol=1e-6)

    def test_set_pose_with_rotation(self, dummy_instance):
        dummy_instance.set_pose(0.0*inch, 0.0*inch, 0.0*inch,
                                rz=90.0*degree)
        R = dummy_instance.transform[:3, :3]
        np.testing.assert_allclose(R @ [1,0,0], [0,1,0], atol=1e-12)

    def test_set_pose_replaces_existing_transform(self, dummy_instance):
        dummy_instance.translate(10.0*inch, 10.0*inch, 10.0*inch)
        dummy_instance.set_pose(1.0*inch, 0.0*inch, 0.0*inch)
        t = dummy_instance.transform[:3, 3]
        np.testing.assert_allclose(t[0], 0.0254, rtol=1e-6)

    def test_set_pose_omitted_rotations_default_to_zero(self, dummy_instance):
        """Regression test for Phase D fix. set_pose without rotation
        kwargs must work under strict-units mode (defaults are None,
        substituted to 0*radian inside the method)."""
        ret = dummy_instance.set_pose(0*inch, 0*inch, 0*inch)
        # Should produce identity transform, not raise.
        np.testing.assert_allclose(ret.transform, np.eye(4), atol=1e-12)

    def test_mm_units_scale(self, units_mm):
        inst = PartInstance('mm_inst', Path('t.kenforma'), None, units_mm)
        inst.translate(1.0*mm, 0.0*mm, 0.0*mm)  # 1 mm
        t = inst.transform[:3, 3]
        np.testing.assert_allclose(t[0], 0.001, rtol=1e-6)  # 1mm = 0.001m


# ── FaceRef / AxisRef ─────────────────────────────────────────────────────────

class TestEntityRefs:

    def test_face_canonical_normals(self, dummy_instance):
        for name, expected in [
            ('+X', [1,0,0]), ('-X', [-1,0,0]),
            ('+Y', [0,1,0]), ('-Y', [0,-1,0]),
            ('+Z', [0,0,1]), ('-Z', [0,0,-1]),
        ]:
            f = dummy_instance.face(name)
            np.testing.assert_allclose(f.normal_local, expected, atol=1e-12)

    def test_a_partless_canonical_face_stays_at_the_origin(self, dummy_instance):
        """No Part, no extent — the origin is the only point available."""
        np.testing.assert_allclose(dummy_instance.face('+Z').point_local,
                                   [0.0, 0.0, 0.0], atol=1e-12)

    def test_face_unknown_name_raises(self, dummy_instance):
        with pytest.raises(ValueError, match="Unknown face"):
            dummy_instance.face('diagonal')

    def test_axis_canonical_directions(self, dummy_instance):
        for name, expected in [
            ('X', [1,0,0]), ('Y', [0,1,0]), ('Z', [0,0,1])
        ]:
            a = dummy_instance.axis(name)
            np.testing.assert_allclose(a.direction_local, expected, atol=1e-12)

    def test_axis_unknown_name_raises(self, dummy_instance):
        with pytest.raises(ValueError, match="Unknown axis"):
            dummy_instance.axis('diagonal')

    def test_face_world_normal_rotated(self, dummy_instance):
        dummy_instance.rotate_z(90.0*degree)
        f = dummy_instance.face('+X')
        # +X local → after 90° rotate_z → should be +Y in world
        np.testing.assert_allclose(f.normal_world, [0,1,0], atol=1e-12)

    def test_axis_world_direction_translated(self, dummy_instance):
        dummy_instance.translate(5.0*inch, 0.0*inch, 0.0*inch)
        a = dummy_instance.axis('Z')
        # Translation doesn't affect direction
        np.testing.assert_allclose(a.direction_world, [0,0,1], atol=1e-12)

    def test_face_custom_normal(self, dummy_instance):
        f = dummy_instance.face('custom', normal=np.array([1,1,0]))
        expected = np.array([1,1,0]) / math.sqrt(2)
        np.testing.assert_allclose(f.normal_local, expected, atol=1e-12)

    def test_axis_custom_direction(self, dummy_instance):
        a = dummy_instance.axis('custom', direction=np.array([1,1,1]))
        expected = np.ones(3) / math.sqrt(3)
        np.testing.assert_allclose(a.direction_local, expected, atol=1e-12)


# ── MateConstraint residuals ──────────────────────────────────────────────────

class TestMateConstraintResiduals:

    def _make_instances(self, units_inch):
        inst_a = PartInstance('a', Path('a.kenforma'), None, units_inch)
        inst_b = PartInstance('b', Path('b.kenforma'), None, units_inch)
        return inst_a, inst_b

    def test_fixed_residual_zero(self, units_inch):
        inst, _ = self._make_instances(units_inch)
        mc = MateConstraint(kind=MateType.FIXED)
        assert mc.residual() == 0.0

    def test_coincident_satisfied_when_faces_coplanar(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        # Both instances at same Z — +Z face of a should be coplanar with -Z of b
        mc = MateConstraint(
            kind=MateType.COINCIDENT,
            entity_a=inst_a.face('+Z'),
            entity_b=inst_b.face('+Z'),
        )
        # Both at origin — residual should be ~0
        assert abs(mc.residual()) < 1e-10

    def test_coincident_violated_when_offset(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        inst_b.translate(0.0*inch, 0.0*inch, 1.0*inch)   # move b up 1 inch
        mc = MateConstraint(
            kind=MateType.COINCIDENT,
            entity_a=inst_a.face('+Z'),
            entity_b=inst_b.face('+Z'),
        )
        # Residual = distance between face planes
        assert abs(mc.residual()) > 0.01

    def test_offset_mate_residual(self, units_inch):
        """A positive offset separates the faces along face a's normal.

        Residual: dot(b.point - a.point, a.normal) - offset. b sits 0.375 in
        along a's +Z normal, so an offset of +0.375 in is satisfied exactly.
        """
        inst_a, inst_b = self._make_instances(units_inch)
        offset_si = 0.375 * 0.0254   # 0.375 in in SI
        inst_b.translate(0.0*inch, 0.0*inch, 0.375*inch)
        mc = MateConstraint(
            kind=MateType.OFFSET,
            entity_a=inst_a.face('+Z'),
            entity_b=inst_b.face('+Z'),
            offset_si=offset_si,
        )
        assert abs(mc.residual()) < 1e-9

    def test_hinge_inactive_when_already_behind(self, units_inch):
        """Already on the feasible side is residual 0 — no invented gap."""
        inst_a, inst_b = self._make_instances(units_inch)
        inst_b.translate(0.0*inch, 0.0*inch, -1.0*inch)
        mc = MateConstraint(
            kind=MateType.HINGE,
            entity_a=inst_a.face('+Z'),
            entity_b=inst_b.face('+Z'),
        )
        assert mc.residual() == pytest.approx(0.0, abs=1e-12)

    def test_hinge_reports_the_gap_when_violated(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        inst_b.translate(0.0*inch, 0.0*inch, 1.0*inch)
        mc = MateConstraint(
            kind=MateType.HINGE,
            entity_a=inst_a.face('+Z'),
            entity_b=inst_b.face('+Z'),
        )
        assert mc.residual() == pytest.approx(1.0 * 0.0254, rel=1e-9)

    def test_midplane_zero_when_origins_share_the_axis(self, units_inch):
        """Part-less faces sit at the origin — midplanes already coincide."""
        inst_a, inst_b = self._make_instances(units_inch)
        mc = MateConstraint(
            kind=MateType.MIDPLANE,
            entity_a=inst_a.face('+X'),
            entity_b=inst_b.face('+X'),
        )
        assert mc.residual() == pytest.approx(0.0, abs=1e-12)

    def test_midplane_reports_the_axis_offset(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        inst_b.translate(2.0*inch, 0.0*inch, 0.0*inch)
        mc = MateConstraint(
            kind=MateType.MIDPLANE,
            entity_a=inst_a.face('+X'),
            entity_b=inst_b.face('+X'),
        )
        assert mc.residual() == pytest.approx(2.0 * 0.0254, rel=1e-9)

    def test_midplane_ignores_span_when_centres_match(self, units_inch):
        """Different extents, same midplane — residual 0; size is not invented."""
        class _Box:
            def __init__(self, half):
                self._half = float(half)

            def bbox_si(self):
                h = self._half
                return np.array([-h, -h, -h]), np.array([h, h, h])

        inst_a = PartInstance('a', Path('a.kenforma'), _Box(0.01), units_inch)
        inst_b = PartInstance('b', Path('b.kenforma'), _Box(0.04), units_inch)
        mc = MateConstraint(
            kind=MateType.MIDPLANE,
            entity_a=inst_a.face('+X'),
            entity_b=inst_b.face('+X'),
        )
        assert mc.residual() == pytest.approx(0.0, abs=1e-12)
        inst_b.translate(1.0*inch, 0.0*inch, 0.0*inch)
        assert mc.residual() == pytest.approx(1.0 * 0.0254, rel=1e-9)

    def test_offset_mate_residual_negative_when_b_behind_a(self, units_inch):
        """b on the far side of a's normal is a negative separation."""
        inst_a, inst_b = self._make_instances(units_inch)
        offset_si = 0.375 * 0.0254
        inst_b.translate(0.0*inch, 0.0*inch, -0.375*inch)
        mc = MateConstraint(
            kind=MateType.OFFSET,
            entity_a=inst_a.face('+Z'),
            entity_b=inst_b.face('+Z'),
            offset_si=-offset_si,
        )
        assert abs(mc.residual()) < 1e-9

    def test_aligned_satisfied_when_parallel(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        mc = MateConstraint(
            kind=MateType.ALIGNED,
            entity_a=inst_a.axis('Z'),
            entity_b=inst_b.axis('Z'),
        )
        assert abs(mc.residual()) < 1e-12

    def test_aligned_violated_when_rotated(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        inst_b.rotate_x(45.0*degree)
        mc = MateConstraint(
            kind=MateType.ALIGNED,
            entity_a=inst_a.axis('Z'),
            entity_b=inst_b.axis('Z'),
        )
        assert mc.residual() > 0.5

    def test_concentric_satisfied_when_coaxial(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        mc = MateConstraint(
            kind=MateType.CONCENTRIC,
            entity_a=inst_a.axis('Z'),
            entity_b=inst_b.axis('Z'),
        )
        assert abs(mc.residual()) < 1e-12

    def test_concentric_violated_when_tilted(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        inst_b.rotate_y(30.0*degree)
        mc = MateConstraint(
            kind=MateType.CONCENTRIC,
            entity_a=inst_a.axis('Z'),
            entity_b=inst_b.axis('Z'),
        )
        assert mc.residual() > 0.3

    def test_angle_mate_90_degrees(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        inst_b.rotate_x(90.0*degree)
        mc = MateConstraint(
            kind=MateType.ANGLE,
            entity_a=inst_a.face('+Z'),
            entity_b=inst_b.face('+Z'),
            angle_rad=math.pi / 2,
        )
        assert abs(mc.residual()) < 1e-10

    def test_angle_mate_0_degrees_coincident(self, units_inch):
        inst_a, inst_b = self._make_instances(units_inch)
        mc = MateConstraint(
            kind=MateType.ANGLE,
            entity_a=inst_a.face('+Z'),
            entity_b=inst_b.face('+Z'),
            angle_rad=0.0,
        )
        assert abs(mc.residual()) < 1e-12


# ── Assembly API ──────────────────────────────────────────────────────────────

class TestAssembly:

    def test_empty_assembly(self, units_inch):
        asm = Assembly('test', units_inch)
        assert asm.n_instances == 0
        assert asm.n_mates == 0
        assert asm.name == 'test'

    def test_insert_adds_instance(self, assembly_inch, examples_dir):
        bracket = assembly_inch.insert('bracket.kenforma', name='b1')
        assert assembly_inch.n_instances == 1
        assert isinstance(bracket, PartInstance)
        assert bracket.name == 'b1'

    def test_insert_auto_name(self, assembly_inch):
        inst = assembly_inch.insert('bracket.kenforma')
        assert 'bracket' in inst.name

    def test_insert_duplicate_name_raises(self, assembly_inch):
        assembly_inch.insert('bracket.kenforma', name='b1')
        with pytest.raises(ValueError, match="already exists"):
            assembly_inch.insert('bracket.kenforma', name='b1')

    def test_insert_two_instances_same_file(self, assembly_inch):
        b1 = assembly_inch.insert('bracket.kenforma', name='b1')
        b2 = assembly_inch.insert('bracket.kenforma', name='b2')
        assert assembly_inch.n_instances == 2
        assert b1 is not b2

    def test_insert_resolves_part(self, assembly_inch):
        bracket = assembly_inch.insert('bracket.kenforma', name='b1')
        assert bracket.part is not None

    def test_mate_coincident(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        mc = assembly_inch.mate_coincident(b.face('+Z'), p.face('-Z'), name='top')
        assert assembly_inch.n_mates == 1
        assert mc.kind == MateType.COINCIDENT
        assert mc.name == 'top'

    def test_mate_concentric(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        mc = assembly_inch.mate_concentric(b.axis('Z'), p.axis('Z'), name='bolt')
        assert mc.kind == MateType.CONCENTRIC

    def test_mate_aligned(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma', name='b1')
        p = assembly_inch.insert('bracket.kenforma', name='b2')
        mc = assembly_inch.mate_aligned(b.axis('X'), p.axis('X'), name='x_aln')
        assert mc.kind == MateType.ALIGNED

    def test_mate_distance(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        mc = assembly_inch.mate_distance(b.face('+Z'), p.face('-Z'),
                                        distance=0.375*inch, name='gap')
        assert mc.kind == MateType.OFFSET
        assert abs(mc.offset_si - 0.375 * 0.0254) < 1e-10

    def test_mate_distance_rejects_bare_float(self, assembly_inch):
        """Strict units: a bare float distance is a TypeError, never metres."""
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        with pytest.raises(TypeError, match='length Quantity'):
            assembly_inch.mate_distance(b.face('+Z'), p.face('-Z'),
                                       distance=4.5, name='bare')
        assert assembly_inch.n_mates == 0

    def test_mate_distance_rejects_non_length_quantity(self, assembly_inch):
        """An angle Quantity has the wrong dimensionality for a distance."""
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        with pytest.raises(pint.DimensionalityError):
            assembly_inch.mate_distance(b.face('+Z'), p.face('-Z'),
                                       distance=4.5*degree, name='angular')
        assert assembly_inch.n_mates == 0

    def test_mate_distance_residual_zero_at_target(self, assembly_inch):
        """The mate is satisfied when the faces sit `distance` apart.

        Residual convention: dot(b.point - a.point, a.normal) - distance.
        With a's normal along +Z and b two inches *above* a, the separation
        is +2 in, so a distance of 2 in solves it exactly.

        Explicit origin points: this test is the residual formula, not
        the bounding-face default ``face('+Z')`` now carries.
        """
        origin = np.zeros(3)
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        p.translate(0.0*inch, 0.0*inch, 2.0*inch)
        mc = assembly_inch.mate_distance(
            b.face('+Z', point=origin), p.face('+Z', point=origin),
            distance=2.0*inch, name='gap')
        assert abs(mc.residual()) < 1e-12

    def test_mate_distance_residual_is_signed_miss(self, assembly_inch):
        """Off target, the residual is the signed overshoot in SI metres."""
        origin = np.zeros(3)
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        p.translate(0.0*inch, 0.0*inch, 2.0*inch)
        mc = assembly_inch.mate_distance(
            b.face('+Z', point=origin), p.face('+Z', point=origin),
            distance=1.5*inch, name='gap')
        assert abs(mc.residual() - 0.5 * 0.0254) < 1e-12

    def test_mate_offset_alias_warns_and_still_works(self, assembly_inch):
        """mate_offset is the pre-2026-09 spelling: deprecated, not broken."""
        origin = np.zeros(3)
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        p.translate(0.0*inch, 0.0*inch, 2.0*inch)

        with pytest.warns(DeprecationWarning, match='mate_distance'):
            mc = assembly_inch.mate_offset(
                b.face('+Z', point=origin), p.face('+Z', point=origin),
                offset=2.0*inch, name='gap')

        # Same mate the new spelling would have built, same sign convention.
        assert mc.kind == MateType.OFFSET
        assert abs(mc.offset_si - 2.0 * 0.0254) < 1e-12
        assert abs(mc.residual()) < 1e-12
        assert assembly_inch.n_mates == 1

    def test_mate_offset_alias_still_enforces_units(self, assembly_inch):
        """The alias forwards to the same strict-unit check."""
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        with pytest.raises(TypeError, match='length Quantity'):
            with pytest.warns(DeprecationWarning):
                assembly_inch.mate_offset(b.face('+Z'), p.face('-Z'),
                                           offset=4.5, name='bare')
        assert assembly_inch.n_mates == 0

    def test_mate_angle(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma', name='b1')
        p = assembly_inch.insert('bracket.kenforma', name='b2')
        mc = assembly_inch.mate_angle(b.face('+Z'), p.face('+Z'),
                                       angle=90.0*degree, name='right')
        assert mc.kind == MateType.ANGLE
        assert abs(mc.angle_rad - math.pi/2) < 1e-10

    def test_mate_hinge(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma', name='b1')
        p = assembly_inch.insert('bracket.kenforma', name='b2')
        mc = assembly_inch.mate_hinge(b.face('+Z'), p.face('+Z'), name='in')
        assert mc.kind == MateType.HINGE
        assert mc.name == 'in'
        # Identity poses: both +Z at the origin plane, already on the
        # boundary (sep == 0), so the hinge is inactive.
        assert mc.residual() == pytest.approx(0.0, abs=1e-12)
        assert mc.offset_si == pytest.approx(0.0)

    def test_mate_hinge_authored_clearance(self, assembly_inch):
        """Positive clearance stores offset = −clearance; not invented."""
        b = assembly_inch.insert('bracket.kenforma', name='b1')
        p = assembly_inch.insert('bracket.kenforma', name='b2')
        mc = assembly_inch.mate_hinge(
            b.face('+Z'), p.face('+Z'), name='in',
            clearance=0.25 * inch,
        )
        assert mc.kind == MateType.HINGE
        assert mc.offset_si == pytest.approx(-0.25 * 0.0254)
        # Identity poses: sep == 0, residual max(0, 0 − (−c)) = c.
        assert mc.residual() == pytest.approx(0.25 * 0.0254, abs=1e-12)
        with pytest.raises(TypeError, match='clearance'):
            assembly_inch.mate_hinge(
                b.face('+Z'), p.face('+Z'), clearance=0.25,
            )

    def test_mate_midplane(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma', name='b1')
        p = assembly_inch.insert('bracket.kenforma', name='b2')
        mc = assembly_inch.mate_midplane(b.face('+X'), p.face('+X'), name='cx')
        assert mc.kind == MateType.MIDPLANE
        assert mc.name == 'cx'
        # Same part, identity poses: midplanes already coincide.
        assert mc.residual() == pytest.approx(0.0, abs=1e-12)
        with pytest.raises(ValueError, match='same canonical axis'):
            assembly_inch.mate_midplane(b.face('+X'), p.face('+Z'))

    def test_mate_perpendicular(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma', name='b1')
        p = assembly_inch.insert('bracket.kenforma', name='b2')
        mc = assembly_inch.mate_perpendicular(
            b.face('+Z'), p.face('+X'), name='right')
        assert mc.kind == MateType.PERPENDICULAR
        assert mc.name == 'right'
        # Identity poses: +Z against +X is already 90°, so |dot| is 0.
        assert abs(mc.residual()) < 1e-12

    def test_mate_fixed(self, assembly_inch):
        b  = assembly_inch.insert('bracket.kenforma', name='b1')
        mc = assembly_inch.mate_fixed(b, name='anchor')
        assert mc.kind == MateType.FIXED
        np.testing.assert_array_equal(b.transform, np.eye(4))

    def test_instances_list(self, assembly_inch):
        assembly_inch.insert('bracket.kenforma',     name='b1')
        assembly_inch.insert('mount_plate.kenforma', name='p1')
        instances = assembly_inch.instances
        assert len(instances) == 2
        # Returns a copy
        instances.append(None)
        assert assembly_inch.n_instances == 2

    def test_mates_list(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma', name='b1')
        p = assembly_inch.insert('bracket.kenforma', name='b2')
        assembly_inch.mate_aligned(b.axis('X'), p.axis('X'))
        mates = assembly_inch.mates
        assert len(mates) == 1

    def test_mate_residuals_dict(self, assembly_inch):
        b = assembly_inch.insert('bracket.kenforma',     name='b1')
        p = assembly_inch.insert('mount_plate.kenforma', name='p1')
        assembly_inch.mate_coincident(b.face('+Z'), p.face('-Z'), name='top')
        residuals = assembly_inch.mate_residuals()
        assert 'top' in residuals
        assert isinstance(residuals['top'], float)

    def test_summary_string(self, assembly_inch):
        assembly_inch.insert('bracket.kenforma', name='b1')
        s = assembly_inch.summary()
        assert 'engine_mount' in s or 'test_asm' in s
        assert 'b1' in s

    def test_to_dict(self, assembly_inch):
        assembly_inch.insert('bracket.kenforma', name='b1')
        d = assembly_inch.to_dict()
        assert d['name'] == 'test_asm'
        assert d['n_instances'] == 1
        assert len(d['instances']) == 1
        assert d['instances'][0]['name'] == 'b1'

    def test_repr(self, units_inch):
        asm = Assembly('test', units_inch)
        r = repr(asm)
        assert 'Assembly' in r
        assert 'test' in r

    def test_classification_default_uncontrolled(self, assembly_inch):
        assembly_inch.insert('bracket.kenforma', name='b1')
        assert assembly_inch.classification == 'UNCONTROLLED'

    def test_errors_on_missing_file(self, units_inch, examples_dir):
        asm = Assembly('t', units_inch, base_path=examples_dir)
        asm.insert('nonexistent_part.kenforma', name='x')
        assert len(asm.errors) > 0
        assert 'nonexistent_part.kenforma' in asm.errors[0]


# ── Runner integration ────────────────────────────────────────────────────────

class TestAssemblyRunnerIntegration:

    def test_runner_detects_assembly(self, examples_dir):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(examples_dir / 'engine_mount.kenforma'))
        assert result.success or len(result.errors) == 0 or \
               result.assembly is not None

    def test_engine_mount_has_two_instances(self, examples_dir):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(examples_dir / 'engine_mount.kenforma'))
        if result.assembly is not None:
            assert result.assembly.n_instances == 2

    def test_engine_mount_has_mates(self, examples_dir):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(examples_dir / 'engine_mount.kenforma'))
        if result.assembly is not None:
            assert result.assembly.n_mates >= 2

    def test_bolt_stack_has_six_instances(self, examples_dir):
        """bolt_stack now has 2 plates + 4 bolts = 6 instances."""
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(examples_dir / 'bolt_stack.kenforma'))
        if result.assembly is not None:
            assert result.assembly.n_instances == 6

    def test_bolt_stack_has_coincident_mate(self, examples_dir):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(examples_dir / 'bolt_stack.kenforma'))
        if result.assembly is not None:
            mate_types = [m.kind for m in result.assembly.mates]
            assert MateType.COINCIDENT in mate_types

    def test_angle_bracket_has_angle_mate(self, examples_dir):
        from kenforma.runner import KenformaRunner
        result = KenformaRunner().run(str(examples_dir / 'angle_bracket.kenforma'))
        if result.assembly is not None:
            mate_types = [m.kind for m in result.assembly.mates]
            assert MateType.ANGLE in mate_types


# ── AssemblyView (non-Qt smoke tests) ────────────────────────────────────────

class TestAssemblyViewData:
    """
    Test the data logic that drives AssemblyView without instantiating Qt.
    The actual Qt widget is tested by running the app manually.
    """

    def test_residual_color_green(self):
        """Residuals < 1e-6 should map to green."""
        from kenforma.ui._assembly_data import residual_color as _residual_color, _GREEN
        assert _residual_color(0.0)    == _GREEN
        assert _residual_color(1e-10)  == _GREEN
        assert _residual_color(-1e-10) == _GREEN

    def test_residual_color_yellow(self):
        from kenforma.ui._assembly_data import residual_color as _residual_color, _YELLOW
        assert _residual_color(1e-5) == _YELLOW
        assert _residual_color(1e-4) == _YELLOW

    def test_residual_color_red(self):
        from kenforma.ui._assembly_data import residual_color as _residual_color, _RED
        assert _residual_color(0.01) == _RED
        assert _residual_color(1.0)  == _RED

    def test_residual_icon_satisfied(self):
        from kenforma.ui._assembly_data import residual_icon as _residual_icon
        assert _residual_icon(0.0)   == '✓'
        assert _residual_icon(1e-10) == '✓'

    def test_residual_icon_close(self):
        from kenforma.ui._assembly_data import residual_icon as _residual_icon
        assert _residual_icon(1e-4) == '~'

    def test_residual_icon_violated(self):
        from kenforma.ui._assembly_data import residual_icon as _residual_icon
        assert _residual_icon(0.01) == '✗'
        assert _residual_icon(1.0)  == '✗'

    def test_fmt_translation_origin(self):
        from kenforma.ui._assembly_data import fmt_translation as _fmt_translation
        import numpy as np
        t = np.zeros(3)
        s = _fmt_translation(t)
        assert '0' in s
        assert 'in' in s

    def test_fmt_translation_offset(self):
        from kenforma.ui._assembly_data import fmt_translation as _fmt_translation
        import numpy as np
        # 0.375 inches = 0.375 * 0.0254 m
        t = np.array([0.0, 0.0, -0.375 * 0.0254])
        s = _fmt_translation(t)
        assert '-0.375' in s or '-3.75e-01' in s or '-.375' in s

    def test_assembly_view_data_with_real_assembly(self, examples_dir):
        """Verify the data pipeline that AssemblyView consumes."""
        from kenforma.runner import KenformaRunner
        r = KenformaRunner().run(str(examples_dir / 'engine_mount.kenforma'))
        assert r.assembly is not None
        asm = r.assembly

        # What the view will display
        assert asm.n_instances == 2
        assert asm.n_mates == 3

        residuals = asm.mate_residuals()
        assert 'flange_to_plate' in residuals
        assert 'x_alignment' in residuals
        assert 'bolt_concentric' in residuals

        # Aligned and concentric should be satisfied after auto-solve
        # (runner now auto-solves assemblies, post-solve residuals ~1e-9)
        assert abs(residuals['x_alignment'])    < 1e-6
        assert abs(residuals['bolt_concentric']) < 1e-6

        # Each instance has a part with sketches for preview
        for inst in asm.instances:
            assert inst.part is not None
            sketch_features = [
                f for f in inst.part.features
                if f.kind == 'sketch' and 'sketch' in f.params
            ]
            assert len(sketch_features) > 0
