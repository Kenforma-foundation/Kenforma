"""
tests/test_sweep_general.py
===========================
Plain-tier contract for TJ-T6 general sweep.

The solid is phase 2. These tests lock the math, the stored keys, the
pipe-shell flags, and the sentences in
``docs/design/tj-t6-general-sweep.md``. They do not read that file.
"""

from __future__ import annotations

import ast
import inspect
import math
from pathlib import Path

import pytest

from kenforma.export.step import FeatureBuildError, SweepNoVolume
from kenforma.geometry.face import FaceStatus
from kenforma.geometry.hashing import (
    GEOMETRY_HASH_VERSION,
    _REFERENCE_KEYS,
    face_geometry_hash,
    geometry_hash_components,
    part_geometry_hash,
)
from kenforma.geometry.sweep_path import (
    ASSEMBLY_REFUSAL,
    AUXILIARY_REFUSED,
    BINORMAL_FINITE,
    BINORMAL_REFUSED,
    BINORMAL_REQUIRED,
    BUILD_CURVE3D_CONTINUITY,
    BUILD_CURVE3D_MAX_DEGREE,
    BUILD_CURVE3D_TOLERANCE,
    COPLANAR_CIRCLE_VOLUME_MM3,
    EMPTY_FIELD,
    END_RADIUS_SAME,
    FEATURES_SOLID_ORDER,
    HAND_VALUE,
    HELIX_AXIS,
    HELIX_CURVE,
    HELIX_KIND,
    HELIX_LENGTH,
    HELIX_MIN_M,
    HELIX_NORMAL_VOLUME_MM3,
    HELIX_NORMAL_VOLUME_TOL_MM3,
    ORIENTATION_DEGENERATE_DOT,
    ORIENTATION_SAMPLE_CAP,
    HELIX_POSITIVE,
    HELIX_TYPE,
    PALETTE_DESCRIPTION,
    PALETTE_KEYWORDS,
    PALETTE_STEM,
    PALETTE_TITLE,
    PARALLEL_BINORMAL,
    PATH_CLOSED,
    PATH_NONFINITE,
    PATH_REVERSAL,
    PATH_SHORT,
    PLANE_NORMAL_FINITE,
    TANGENT_FINITE,
    POINT_GAP_M,
    POINT_REPEAT,
    POLYLINE_SQUARE_MM,
    SAMPLE_COUNT,
    SCALE_FINITE,
    SCALE_POSITIVE,
    SCALE_TYPE,
    STATUS_FAR,
    STATUS_HOLE,
    STATUS_NO_VOLUME,
    STATUS_NOT_CLOSED,
    STATUS_SELF,
    STATUS_TWIST_LAW,
    SWEEP_VOLUME_EPS_MM3,
    TWIST_F0,
    TWIST_F0_EPS,
    TWIST_FINITE,
    TWIST_MULTI_EDGE,
    TWIST_RAD_TYPE,
    conical_start_tangent,
    cos_gamma_xz,
    encode_scale,
    encode_twist_rad,
    extension_params,
    far_from_path_message,
    guide_spine_correction,
    has_hole_message,
    helix_feature_params,
    helix_length,
    helix_point,
    helix_start_tangent,
    normalise_binormal,
    no_volume_reason,
    not_closed_message,
    orientation_postcheck_samples,
    path_length,
    pipe_shell_builder,
    pipe_shell_plan,
    profile_has_circle,
    polyline_fixture_volume_mm3,
    POLYLINE_PATH_MM,
    binormal_check_tangents,
    refuse_twist_on_multi_edge,
    spine_edge_count,
    refuse_binormal_on_planar_arc,
    refuse_parallel_binormal,
    round_hash_float,
    scale_law_name,
    section_correction,
    self_intersection_message,
    sweep_notice,
    taper_length,
    twist_samples,
    validate_helix,
    validate_polyline,
    xz_helix_volume,
)
from kenforma.part import Material, Part
from kenforma.part.feature_names import lookup_sketch
from kenforma.ui.primary_chrome import (
    PRIMARY_TOOLBAR,
    PRIMARY_TOOLBAR_LIMIT,
    primary_keys,
)
from kenforma.units import UnitSystem, degree, inch, mm

REPO = Path(__file__).resolve().parents[1]
# Straight circle sweep 'Stub', first pinned on this PR. The loft
# reducer's ``_REDUCER_PARAM_HASH`` (sha256:dffe02ed…) lives in
# test_loft_guides_sweep_spine and is #2649's pin, not this one.
STRAIGHT_SWEEP_HASH = (
    'sha256:cb808e6f7c245330b524d9cf2611bc55225f49815d23f58fc7012e0135403398'
)
LEGACY_SPINE_KEYS = (
    'hollow', 'r_end', 'r_start', 'sketch_end', 'sketch_start', 'spine',
    'z_offset',
)
LEGACY_STRAIGHT_KEYS = (
    'hollow', 'length_si', 'r_end', 'r_start', 'sketch_end', 'sketch_start',
    'z_offset',
)


class _Node:
    def __init__(self, name, kind, params):
        self.name = name
        self.kind = kind
        self.params = dict(params)
        self.suppressed = False


class _Face:
    def __init__(self, identifier, created_by):
        self.identifier = identifier
        self.alias = None
        self.status = FaceStatus.ACTIVE
        self.created_by = created_by
        self.provenance = ()


class _Registry:
    def __init__(self, faces):
        self._faces = list(faces)

    def all_faces(self):
        return list(self._faces)


class _HashPart:
    def __init__(self, features, faces):
        self._features = list(features)
        self._face_registry = _Registry(faces)
        self._rollback_index = None


def _lateral(helix_params):
    helix = _Node('Coil', 'helix', helix_params)
    sweep_params = extension_params(
        'helix', profile_has_circle=False, path_feature='Coil')
    sweep_params['sketch_start'] = 'profile'
    sweep = _Node('CoilSweep', 'sweep', sweep_params)
    face = _Face('CoilSweep.lateral', 'CoilSweep')
    part = _HashPart([helix, sweep], [face])
    return face_geometry_hash(face, part)


# ── A. Orientation follows the path kind ─────────────────────────────────────


def test_orientation_defaults():
    """No spine and a sketch spine omit the key. Helix and polyline store one."""
    straight = pipe_shell_plan(
        'straight', profile_has_circle=False)
    sketch = pipe_shell_plan(
        'sketch', profile_has_circle=False)
    assert straight.store_orientation is None
    assert sketch.store_orientation is None
    assert straight.frame == 'frenet'
    assert sketch.frame == 'frenet'
    assert straight.set_mode_explicit is True
    assert sketch.set_mode_explicit is True

    helix = pipe_shell_plan(
        'helix', profile_has_circle=False)
    polyline = pipe_shell_plan(
        'polyline', profile_has_circle=False)
    assert helix.store_orientation == 'binormal'
    assert helix.store_binormal == 'axis'
    assert helix.frame == 'binormal'
    assert polyline.store_orientation == 'corrected_frenet'
    assert polyline.frame == 'corrected_frenet'

    explicit = pipe_shell_plan(
        'sketch', profile_has_circle=False, orientation='corrected_frenet')
    assert explicit.store_orientation == 'corrected_frenet'

    legacy = pipe_shell_plan(
        'sketch', profile_has_circle=True)
    assert legacy.legacy == 'circle_block'
    assert legacy.store_orientation is None
    assert extension_params(
        'sketch', profile_has_circle=True) == {}
    assert extension_params(
        'sketch', profile_has_circle=False) == {}


def test_helix_default_binormal_is_the_axis():
    stored = extension_params(
        'helix', profile_has_circle=False, path_feature='Coil')
    assert stored['orientation'] == 'binormal'
    assert stored['binormal'] == normalise_binormal(HELIX_AXIS)
    assert HELIX_AXIS == (0.0, 0.0, 1.0)


def _tilt_from_z(degrees: float) -> tuple[float, float, float]:
    """A unit-ish tangent ``degrees`` off +Z, in the XZ plane."""
    rad = math.radians(degrees)
    return (math.sin(rad), 0.0, math.cos(rad))


def test_binormal_rules():
    with pytest.raises(ValueError, match=BINORMAL_REQUIRED):
        pipe_shell_plan('sketch', profile_has_circle=False,
                        orientation='binormal')
    with pytest.raises(ValueError, match=BINORMAL_REFUSED):
        pipe_shell_plan('polyline', profile_has_circle=False,
                        binormal=(0.0, 0.0, 1.0))
    # Omitted orientation on a helix resolves to binormal and accepts it.
    # Every other resolved mode refuses binormal=.
    accepted = pipe_shell_plan(
        'helix', profile_has_circle=False, binormal=(0.0, 0.0, 1.0))
    assert accepted.store_orientation == 'binormal'
    assert accepted.store_binormal == 'given'
    with pytest.raises(ValueError, match=BINORMAL_REFUSED):
        pipe_shell_plan(
            'helix', profile_has_circle=False, orientation='frenet',
            binormal=(0.0, 0.0, 1.0))
    with pytest.raises(ValueError, match=BINORMAL_REFUSED):
        pipe_shell_plan(
            'sketch', profile_has_circle=False, binormal=(0.0, 0.0, 1.0))
    given = pipe_shell_plan(
        'helix', profile_has_circle=False, orientation='binormal',
        binormal=(0.0, 1.0, 0.0))
    assert given.store_binormal == 'given'
    with pytest.raises(ValueError, match=AUXILIARY_REFUSED):
        pipe_shell_plan(
            'helix', profile_has_circle=False, orientation='auxiliary')
    # Under 1° is parallel. Exactly 1° is not. A safe list of 33
    # stations still fails when one edge endpoint is parallel.
    with pytest.raises(ValueError, match=PARALLEL_BINORMAL) as parallel:
        refuse_parallel_binormal((0.0, 0.0, 1.0), [(0.0, 0.0, 2.0)])
    assert str(parallel.value) == PARALLEL_BINORMAL
    with pytest.raises(ValueError, match=PARALLEL_BINORMAL):
        refuse_parallel_binormal((0.0, 0.0, 1.0), [_tilt_from_z(0.5)])
    refuse_parallel_binormal((0.0, 0.0, 1.0), [_tilt_from_z(1.0)])
    stations = [_tilt_from_z(30.0)] * SAMPLE_COUNT
    refuse_parallel_binormal((0.0, 0.0, 1.0), stations)
    with pytest.raises(ValueError, match=PARALLEL_BINORMAL):
        refuse_parallel_binormal(
            (0.0, 0.0, 1.0), stations + [(0.0, 0.0, 1.0)])
    # A binormal in the arc's plane meets some tangent of a full turn.
    with pytest.raises(ValueError, match=PARALLEL_BINORMAL) as planar:
        refuse_binormal_on_planar_arc((1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
    assert str(planar.value) == PARALLEL_BINORMAL
    refuse_binormal_on_planar_arc((0.0, 0.0, 1.0), (0.0, 0.0, 1.0))
    refuse_parallel_binormal((1.0, 0.0, 0.0), [(0.0, 0.0, 1.0)])


def test_binormal_check_tangents_runs_at_part_sweep():
    """Review C N20: NaN/inf tangents and Part.sweep-time parallel refuse."""
    with pytest.raises(ValueError) as finite:
        binormal_check_tangents((0.0, 0.0, 1.0), [(float('nan'), 0.0, 1.0)])
    assert str(finite.value) == TANGENT_FINITE
    with pytest.raises(ValueError) as inf:
        binormal_check_tangents((0.0, 0.0, 1.0), [(0.0, float('inf'), 1.0)])
    assert str(inf.value) == TANGENT_FINITE
    with pytest.raises(ValueError) as plane:
        binormal_check_tangents(
            (1.0, 0.0, 0.0), [(0.0, 1.0, 0.0)],
            plane_normal=(float('nan'), 0.0, 0.0))
    assert str(plane.value) == PLANE_NORMAL_FINITE
    with pytest.raises(ValueError) as parallel:
        binormal_check_tangents((0.0, 0.0, 1.0), [(0.0, 0.0, 2.0)])
    assert str(parallel.value) == PARALLEL_BINORMAL

    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='n20',
        material=Material.aluminum(),
    )
    helix = part.helix(
        radius=20 * mm, pitch=15 * mm, turns=2.0, name='Coil')

    @part.sketch(part.XZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (15 * mm, -5 * mm),
            (25 * mm, -5 * mm),
            (25 * mm, 5 * mm),
            (15 * mm, 5 * mm),
        ], name='outline')
        return sk

    tangent = (0.0, 20.0, 15.0 / (2.0 * math.pi))
    with pytest.raises(ValueError) as refused:
        part.sweep(
            square, path_feature=helix, orientation='binormal',
            binormal=tangent, name='CoilSweep')
    assert str(refused.value) == PARALLEL_BINORMAL


def test_polyline_twist_is_refused_at_part_sweep():
    """Review B1: multi-edge polyline + twist is a named sentence."""
    assert spine_edge_count(path_kind='helix') == 1
    assert spine_edge_count(path_kind='straight') == 1
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='b1',
        material=Material.aluminum(),
    )
    points = tuple(
        tuple(coord * mm for coord in point) for point in POLYLINE_PATH_MM)
    path = part.polyline_path(points, name='Path')
    assert spine_edge_count(path_kind='polyline', path_node=path) == 3
    with pytest.raises(ValueError) as refused:
        refuse_twist_on_multi_edge(path_kind='polyline', path_node=path)
    assert str(refused.value) == TWIST_MULTI_EDGE

    @part.sketch(part.XZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (15 * mm, -5 * mm),
            (25 * mm, -5 * mm),
            (25 * mm, 5 * mm),
            (15 * mm, 5 * mm),
        ], name='outline')
        return sk

    with pytest.raises(ValueError) as via:
        part.sweep(
            square, path_feature=path, twist_rad=math.radians(45.0),
            name='Rail')
    assert str(via.value) == TWIST_MULTI_EDGE


def test_make_pipe_shell_refuses_aux_without_wire():
    """OCC review: dead aux→base fallback must raise, not drop twist."""
    from kenforma.export.step import FeatureEvaluator

    plan = pipe_shell_plan(
        'polyline', profile_has_circle=False, twist=True)
    assert plan.frame == 'aux'
    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    node = type('N', (), {'name': 'Rail'})()
    with pytest.raises(FeatureBuildError) as refused:
        ev._make_pipe_shell(
            None, None, plan, {}, node, aux=None, correction=True)
    assert str(refused.value) == TWIST_MULTI_EDGE


def test_construction_line_does_not_count_as_a_twist_edge():
    """A construction line is not a path edge. Twist stays legal."""
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='cl_twist',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(40 * mm, 0 * mm)
        sk.line(a, b, name='leg')
        c = sk.point(0 * mm, 10 * mm)
        guide = sk.line(a, c, name='guide')
        sk.construction(guide, name='CL')
        return sk

    @part.sketch(part.YZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (-4 * mm, -4 * mm),
            (4 * mm, -4 * mm),
            (4 * mm, 4 * mm),
            (-4 * mm, 4 * mm),
        ], name='outline')
        return sk

    node = part.sweep(
        square, spine=path, twist_rad=math.radians(15.0), name='Along')
    assert node.params.get('twist_rad') is not None
    spine_sk = lookup_sketch(part, 'path').params['sketch']
    assert spine_edge_count(path_kind='sketch', spine_sk=spine_sk) == 1


def test_line_arc_twist_is_refused_at_part_sweep():
    """KR-A S1: a line + arc spine is two edges. Twist is refused here."""
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='la_twist',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(40 * mm, 0 * mm)
        sk.line(a, b, name='leg')
        c = sk.point(40 * mm, 20 * mm)
        sk.arc(c, radius=20 * mm, start_angle=-90 * degree,
               sweep_angle=90 * degree, name='elbow')
        return sk

    @part.sketch(part.YZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (-4 * mm, -4 * mm),
            (4 * mm, -4 * mm),
            (4 * mm, 4 * mm),
            (-4 * mm, 4 * mm),
        ], name='outline')
        return sk

    with pytest.raises(ValueError) as refused:
        part.sweep(
            square, spine=path, twist_rad=math.radians(30.0), name='Loop')
    assert str(refused.value) == TWIST_MULTI_EDGE


def test_one_arc_twist_is_legal_at_part_sweep():
    """KR-A S1 / KR-B S3: a single-arc spine may carry twist."""
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='arc_twist',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='path')
    def path(sk):
        c = sk.point(0 * mm, 0 * mm)
        sk.arc(c, radius=20 * mm, start_angle=0 * degree,
               sweep_angle=90 * degree, name='elbow')
        return sk

    @part.sketch(part.YZ_plane, name='square')
    def square(sk):
        sk.polyline([
            (16 * mm, -4 * mm),
            (24 * mm, -4 * mm),
            (24 * mm, 4 * mm),
            (16 * mm, 4 * mm),
        ], name='outline')
        return sk

    node = part.sweep(
        square, spine=path, twist_rad=math.radians(15.0), name='Along')
    assert node.params.get('twist_rad') is not None
    spine_sk = lookup_sketch(part, 'path').params['sketch']
    assert spine_edge_count(path_kind='sketch', spine_sk=spine_sk) == 1


def test_orientation_twist_matrix():
    """Base frame by path kind. Twist replaces SetMode with the aux spine."""
    rows = (
        ('straight', False, None, 'frenet', None, False, True),
        ('sketch', False, None, 'frenet', None, False, True),
        ('helix', False, None, 'binormal', 'axis', False, False),
        ('polyline', False, None, 'corrected_frenet', None, False, True),
        ('helix', True, None, 'aux', 'axis', False, False),
        ('polyline', True, None, 'aux', None, False, True),
        ('sketch', True, 'frenet', 'aux', None, False, True),
    )
    for path, twist, explicit, frame, binormal, contact, correction in rows:
        plan = pipe_shell_plan(
            path, profile_has_circle=False, orientation=explicit,
            twist=twist)
        assert plan.frame == frame
        assert plan.store_binormal == binormal
        assert plan.add_contact is contact
        assert plan.add_correction is correction
        assert plan.set_mode_explicit is True
        if twist:
            assert plan.aux_curvilinear_equivalence is False
            assert plan.aux_contact == 'no_contact'
            assert plan.base_frame == (
                'frenet' if path in ('straight', 'sketch')
                else 'binormal' if path == 'helix'
                else 'corrected_frenet'
            )
        else:
            assert plan.aux_curvilinear_equivalence is None
    polyline = pipe_shell_plan(
        'polyline', profile_has_circle=False)
    assert polyline.transition == 'right_corner'
    twisted_polyline = pipe_shell_plan(
        'polyline', profile_has_circle=False, twist=True)
    assert twisted_polyline.frame == 'aux'
    assert twisted_polyline.transition == 'right_corner'
    assert pipe_shell_plan(
        'helix', profile_has_circle=False,
    ).transition is None


def test_explicit_setmode_false_for_corrected_frenet():
    """OCC's default trihedron is corrected Frenet. The plan names it."""
    plan = pipe_shell_plan(
        'helix', profile_has_circle=False, orientation='corrected_frenet')
    assert plan.frame == 'corrected_frenet'
    assert plan.set_mode_explicit is True
    assert plan.store_orientation == 'corrected_frenet'
    assert plan.add_contact is False
    assert plan.add_correction is True


# ── B. Correction follows the stored frame. Volume is area × L ──────────────


def test_polyline_volume_is_area_times_length():
    """Corrected Frenet, contact off. The gate is the path-length formula."""
    area = POLYLINE_SQUARE_MM ** 2
    length = path_length((
        (0.0, 0.0, 0.0),
        (40.0, 0.0, 15.0),
        (40.0, 30.0, 40.0),
        (10.0, 30.0, 70.0),
    ))
    volume = polyline_fixture_volume_mm3()
    assert volume == pytest.approx(area * length, rel=0)
    assert volume == pytest.approx(7948.651, abs=0.01)
    plan = pipe_shell_plan(
        'polyline', profile_has_circle=False)
    assert (plan.add_contact, plan.add_correction) == (False, True)
    assert plan.add_correction is section_correction('corrected_frenet')


def test_volume_at_or_under_the_epsilon_is_refused():
    """``sweep_path`` returns the sentence. Phase 2 raises SweepNoVolume.

    The check is ``not (volume > 1e-6 mm³)``, before BRepAlgoAPI_Check,
    so a NaN is refused. A collapsed solid of 3.7e-13 mm³ is noise and
    is refused. A real solid, including the P3 circle once correction
    is on, is not.
    """
    assert SWEEP_VOLUME_EPS_MM3 == 1e-6
    assert no_volume_reason('Plate', COPLANAR_CIRCLE_VOLUME_MM3) is None
    assert no_volume_reason('Plate', polyline_fixture_volume_mm3()) is None
    sentence = "'Plate': the sweep produced a solid with no volume."
    assert no_volume_reason('Plate', 3.7e-13) == sentence
    assert no_volume_reason('Plate', 0.0) == sentence
    assert no_volume_reason('Plate', SWEEP_VOLUME_EPS_MM3) == sentence
    assert no_volume_reason('Plate', -1.0) == sentence
    assert no_volume_reason('Plate', float('nan')) == sentence
    assert no_volume_reason(
        'Plate', SWEEP_VOLUME_EPS_MM3 + 1e-9) is None
    assert issubclass(SweepNoVolume, FeatureBuildError)
    assert STATUS_NO_VOLUME == 'The sweep produced a solid with no volume.'
    source = (REPO / 'kenforma' / 'geometry' / 'sweep_path.py').read_text(encoding='utf-8')
    assert 'kenforma.export' not in source
    assert 'import SweepNoVolume' not in source


def test_a_tilted_section_on_the_default_helix_keeps_correction_off():
    """Default helix frame is the axis binormal, so correction is off.

    An XZ square then stays at area · cos γ · L. On a Frenet frame
    correction is on, and that is the frame that leaves a perpendicular
    section where it is. The helper derives the flag. It is not stored.
    """
    plan = pipe_shell_plan(
        'helix', profile_has_circle=False)
    assert plan.store_orientation == 'binormal'
    assert (plan.add_contact, plan.add_correction) == (False, False)
    assert plan.add_correction is section_correction('binormal')
    area = 10.0 * 10.0
    assert xz_helix_volume(area, 20.0, 15.0, 2.0) == pytest.approx(
        25132.75, abs=0.01)
    normal = area * helix_length(20.0, 15.0, 2.0)
    assert normal == pytest.approx(
        HELIX_NORMAL_VOLUME_MM3, abs=HELIX_NORMAL_VOLUME_TOL_MM3)


def test_circle_block_add_flags_stay_on_the_placement_fix():
    """#2649 owns this Add line: contact off, correction on. T6 only reads it.

    #2685 moved the ``MakePipeShell`` call out of ``_sweep_along_spine``
    into the module-level ``_pipe_shell``. The circle block calls it
    once and makes no ``Add`` or ``SetMode`` call of its own.
    """
    from kenforma.geometry.format_spec import step_export_paths
    functions = {}
    for path in step_export_paths():
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in (
                    '_sweep_along_spine', '_pipe_shell'):
                functions.setdefault(node.name, []).append(node)
    assert len(functions.get('_sweep_along_spine', [])) == 1
    assert len(functions.get('_pipe_shell', [])) == 1

    def calls(function):
        adds, modes, helpers = [], [], []
        for node in ast.walk(function):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id == '_pipe_shell':
                helpers.append(node)
            elif isinstance(node.func, ast.Attribute):
                if node.func.attr == 'Add':
                    adds.append(tuple(node.args))
                elif node.func.attr == 'SetMode':
                    modes.append(tuple(node.args))
        return adds, modes, helpers

    block_adds, block_modes, block_helpers = calls(
        functions['_sweep_along_spine'][0])
    assert block_adds == [] and block_modes == []
    assert len(block_helpers) == 1
    adds, modes, _ = calls(functions['_pipe_shell'][0])
    assert len(adds) == 1
    assert len(modes) == 1
    contact, correction = adds[0][1], adds[0][2]
    assert isinstance(contact, ast.Constant) and contact.value is False
    assert isinstance(correction, ast.Constant) and correction.value is True
    assert isinstance(modes[0][0], ast.Constant) and modes[0][0].value is True
    legacy = pipe_shell_plan(
        'sketch', profile_has_circle=True)
    assert legacy.legacy == 'circle_block'
    assert (legacy.add_contact, legacy.add_correction) == (False, True)


# ── C. Stored keys ───────────────────────────────────────────────────────────


def test_key_encodings():
    from decimal import Decimal

    assert SAMPLE_COUNT == 33
    angle = math.radians(60.0)
    assert encode_twist_rad(angle) == round_hash_float(angle)
    assert encode_twist_rad(Decimal('0.5')) == round_hash_float(0.5)
    with pytest.raises(TypeError, match=TWIST_RAD_TYPE):
        encode_twist_rad(object())
    with pytest.raises(TypeError, match=TWIST_RAD_TYPE):
        encode_twist_rad(True)
    with pytest.raises(TypeError, match=TWIST_RAD_TYPE):
        encode_twist_rad(1 * mm)
    with pytest.raises(ValueError, match=TWIST_FINITE):
        encode_twist_rad(float('nan'))
    with pytest.raises(ValueError, match=TWIST_FINITE):
        encode_twist_rad(float('inf'))
    try:
        import numpy as np
    except ImportError:
        np = None
    if np is not None:
        assert encode_twist_rad(np.float64(0.25)) == round_hash_float(0.25)

    law = twist_samples(lambda u: angle * u * u)
    assert len(law) == 33
    assert law[0] == 0.0
    assert law[32] == round_hash_float(angle)
    assert law[16] == round_hash_float(angle * 0.25)

    linear = encode_scale((1.0, 2.0))
    assert linear == (1.0, 2.0)
    assert scale_law_name((1.0, 2.0)) == 'Law_Linear'
    samples = encode_scale(lambda u: 1.0 + u)
    assert len(samples) == 33
    assert scale_law_name(lambda u: 1.0 + u) == 'Law_Interpol'
    assert normalise_binormal((0.0, 0.0, 5.0)) == (0.0, 0.0, 1.0)

    stored = extension_params(
        'helix',
        twist_rad=angle,
        scale=(1.0, 2.0),
        path_feature='Coil',
        profile_has_circle=False,
    )
    assert set(stored) == {
        'orientation', 'binormal', 'twist_rad', 'scale', 'path_feature',
    }
    assert stored['path_feature'] == 'Coil'
    assert stored['scale'] == (1.0, 2.0)
    assert 'spine' not in stored


def test_hash_version_stays_1_and_path_feature_is_the_reference():
    assert GEOMETRY_HASH_VERSION == 1
    assert 'path_feature' in _REFERENCE_KEYS
    assert 'spine' not in _REFERENCE_KEYS
    assert 'path' not in _REFERENCE_KEYS


def test_circle_sweep_hashes():
    from tests.test_loft_guides_sweep_spine import (
        _ELBOW_PARAM_HASH,
        _REDUCER_PARAM_HASH,
        elbow,
    )

    part = elbow()
    node = part._feature_index['Elbow']
    assert part_geometry_hash(part) == _ELBOW_PARAM_HASH
    assert STRAIGHT_SWEEP_HASH != _REDUCER_PARAM_HASH
    assert tuple(sorted(node.params)) == LEGACY_SPINE_KEYS

    straight = Part(units=UnitSystem(length=inch, angle=degree),
                    name='straight', material=Material.aluminum())

    @straight.sketch(straight.XY_plane, name='large')
    def large(sk):
        origin = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(origin, radius=1 * inch, name='outer')
        return sk

    @straight.sketch(straight.XY_plane, name='small')
    def small(sk):
        origin = sk.point(0 * inch, 0 * inch, name='O')
        sk.circle(origin, radius=0.5 * inch, name='outer')
        return sk

    node = straight.sweep(large, small, length=2 * inch, name='Stub')
    assert part_geometry_hash(straight) == STRAIGHT_SWEEP_HASH
    assert tuple(sorted(node.params)) == LEGACY_STRAIGHT_KEYS

    chain = Part(units=UnitSystem(length=mm, angle=degree),
                 name='chain', material=Material.aluminum())

    @chain.sketch(chain.XY_plane, name='path')
    def path(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(40 * mm, 0 * mm, name='b')
        c = sk.point(40 * mm, 30 * mm, name='c')
        sk.line(a, b, name='l0')
        sk.line(b, c, name='l1')
        return sk

    @chain.sketch(chain.XZ_plane, name='profile')
    def profile(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=4 * mm, name='pipe')
        return sk

    node = chain.sweep(profile, spine=path, name='Pipe')
    assert tuple(sorted(node.params)) == LEGACY_SPINE_KEYS

    taper = Part(units=UnitSystem(length=mm, angle=degree),
                 name='taper', material=Material.aluminum())

    @taper.sketch(taper.XY_plane, name='path')
    def spine(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(80 * mm, 0 * mm, name='b')
        sk.line(a, b, name='l0')
        return sk

    @taper.sketch(taper.XZ_plane, name='start')
    def start(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='c')
        return sk

    @taper.sketch(taper.XZ_plane, name='end')
    def end(sk):
        origin = sk.point(80 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=5 * mm, name='c')
        return sk

    node = taper.sweep(start, end, spine=spine, name='Taper')
    assert tuple(sorted(node.params)) == LEGACY_SPINE_KEYS
    assert 'orientation' not in node.params
    assert 'path_feature' not in node.params


def test_sweep_faces_are_top_bottom_and_lateral():
    """Item 10. ``propagate_sweep`` registers these three names."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='caps', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=4 * mm, name='pipe')
        return sk

    sketch = disc()
    part.sweep(sketch, sketch, length=20 * mm, name='Stub')
    names = {face.identifier for face in part._face_registry.all_faces()}
    assert 'Stub.top' in names
    assert 'Stub.bottom' in names
    assert 'Stub.lateral' in names


def test_path_feature_moves_lateral():
    base = {'radius_si': 0.02, 'pitch_si': 0.015, 'turns': 2.0, 'hand': 'right'}
    edited = dict(base, pitch_si=0.016)
    assert _lateral(base) != _lateral(edited)
    assert _lateral(base) == _lateral(dict(base))


def test_a_sketch_spine_radius_change_does_not_move_the_face_hash():
    """``spine`` stays off ``_REFERENCE_KEYS``. The arc radius can change."""
    from tests.test_loft_guides_sweep_spine import elbow

    first = elbow()
    second = Part(units=UnitSystem(length=inch, angle=degree),
                  name='elbow_probe', material=Material.aluminum())

    @second.sketch(second.XY_plane, name='path')
    def path(sk):
        origin = sk.point(0 * inch, 0 * inch, name='C')
        sk.arc(origin, radius=1.5 * inch, start_angle=0 * degree,
               sweep_angle=90 * degree, name='spine')
        return sk

    @second.sketch(second.XZ_plane, name='profile')
    def profile(sk):
        origin = sk.point(1 * inch, 0 * inch, name='O')
        sk.circle(origin, radius=0.25 * inch, name='pipe')
        return sk

    second.sweep(profile, spine=path, name='Elbow')
    assert (geometry_hash_components(first)['faces']['Elbow.lateral']
            == geometry_hash_components(second)['faces']['Elbow.lateral'])


# ── D. Twist ─────────────────────────────────────────────────────────────────


def test_twist_samples_are_arc_length_and_start_at_zero():
    angle = math.radians(60.0)
    samples = twist_samples(lambda u: angle * u)
    assert samples[0] == 0.0
    assert samples[16] == round_hash_float(angle * 0.5)
    assert samples[32] == round_hash_float(angle)
    with pytest.raises(ValueError, match=TWIST_F0):
        twist_samples(lambda u: angle * u + 0.1)
    assert abs(float(TWIST_F0_EPS)) == 1e-9
    # A value inside the epsilon is stored, and the callable is not.
    tiny = twist_samples(lambda u: 1e-12 + angle * u)
    assert tiny[0] == round_hash_float(1e-12)


def test_helix_twist_plan():
    """Twist keeps the binormal frame's correction. It does not flip it."""
    bare = pipe_shell_plan('helix', profile_has_circle=False)
    plan = pipe_shell_plan(
        'helix', profile_has_circle=False, twist=True)
    assert plan.frame == 'aux'
    assert plan.base_frame == 'binormal'
    assert plan.store_binormal == 'axis'
    assert plan.aux_curvilinear_equivalence is False
    assert plan.aux_contact == 'no_contact'
    assert (plan.add_contact, plan.add_correction) == (False, False)
    assert plan.add_correction is bare.add_correction
    assert plan.set_mode_explicit is True


def test_twist_and_scale_plan():
    """SetLaw gets the Frenet correction explicitly. OCC's default is off."""
    plan = pipe_shell_plan(
        'straight', profile_has_circle=False, twist=True, scale='linear')
    assert plan.frame == 'aux'
    assert plan.scale_law == 'Law_Linear'
    assert plan.add_contact is None
    assert plan.add_correction is None
    assert plan.law_contact is False
    assert plan.law_correction is True
    assert plan.law_correction is section_correction('frenet')
    assert plan.aux_curvilinear_equivalence is False
    stored = extension_params(
        'sketch', profile_has_circle=False, twist_rad=math.pi / 2,
        scale=(1.0, 2.0))
    again = extension_params(
        'sketch', profile_has_circle=False, twist_rad=math.pi / 2,
        scale=(1.0, 2.0))
    assert stored == again
    assert stored['twist_rad'] == round_hash_float(math.pi / 2)
    assert stored['scale'] == (1.0, 2.0)
    assert 'orientation' not in stored
    # Zero twist and unit scale write nothing, so they hash as absent.
    omitted = extension_params(
        'sketch', profile_has_circle=False, twist_rad=0.0, scale=(1.0, 1.0))
    assert omitted == {}
    assert 'twist_rad' not in omitted
    assert 'scale' not in omitted
    zero_law = extension_params(
        'polyline', profile_has_circle=False, path_feature='Path',
        twist_law=lambda u: 0.0, scale=lambda u: 1.0)
    assert 'twist_law' not in zero_law
    assert 'scale' not in zero_law
    # A real twist does not change the derived correction.
    bare = pipe_shell_plan('sketch', profile_has_circle=False)
    twisted = pipe_shell_plan('sketch', profile_has_circle=False, twist=True)
    assert bare.add_correction is True
    assert twisted.add_correction is bare.add_correction


# ── E. Helix ─────────────────────────────────────────────────────────────────


def test_helix_length_and_hand():
    length = helix_length(20.0, 15.0, 2.0)
    assert length == pytest.approx(253.11157256627342, rel=1e-12)
    assert helix_point(20.0, 15.0, 'right', 0.0) == pytest.approx((20.0, 0.0, 0.0))
    assert helix_point(20.0, 15.0, 'right', math.pi / 2) == pytest.approx(
        (0.0, 20.0, 3.75))
    assert helix_point(20.0, 15.0, 'left', math.pi / 2) == pytest.approx(
        (0.0, -20.0, 3.75))
    assert helix_point(20.0, 15.0, 'right', 4.0 * math.pi) == pytest.approx(
        (20.0, 0.0, 30.0))
    with pytest.raises(ValueError, match=HAND_VALUE):
        validate_helix(20.0, 15.0, 2.0, 'cw')
    with pytest.raises(ValueError, match=HELIX_POSITIVE):
        validate_helix(0.0, 15.0, 2.0, 'right')
    with pytest.raises(ValueError, match=HELIX_POSITIVE):
        validate_helix(20.0, 15.0, 2.0, 'right', end_radius=0.0)


def test_xz_volume_is_area_cos_gamma_l():
    area = 100.0
    volume = xz_helix_volume(area, 20.0, 15.0, 2.0)
    assert volume == pytest.approx(25132.7412, rel=1e-6)
    assert volume == pytest.approx(
        area * cos_gamma_xz(20.0, 15.0) * helix_length(20.0, 15.0, 2.0),
        rel=0,
    )
    assert volume < area * helix_length(20.0, 15.0, 2.0)


def test_conical_helix_length_matches_the_integral():
    """R0=20, R1=10, pitch=15, N=2. Simpson, 64 steps. The cone UV is exact."""
    length = taper_length(20.0, 10.0, 15.0, 2.0, intervals=64)
    assert length == pytest.approx(191.230337414, rel=1e-9)


def test_buildcurve3d_pin():
    assert (BUILD_CURVE3D_TOLERANCE, BUILD_CURVE3D_CONTINUITY,
            BUILD_CURVE3D_MAX_DEGREE) == (1e-7, 'C2', 14)


def test_conical_start_tangent_has_a_radial_component():
    """``(R1−R0)/(2π N)`` per radian. Left-hand flips only Y.

    ``helix_start_tangent`` is the constant-radius case, radial component 0.
    """
    tangent = conical_start_tangent(20.0, 10.0, 15.0, 2.0, 'right')
    radial = (10.0 - 20.0) / (2.0 * math.pi * 2.0)
    assert tangent == pytest.approx((
        radial, 20.0, 15.0 / (2.0 * math.pi),
    ))
    left = conical_start_tangent(20.0, 10.0, 15.0, 2.0, 'left')
    assert left == pytest.approx((radial, -20.0, 15.0 / (2.0 * math.pi)))
    constant = helix_start_tangent(20.0, 15.0, 'right')
    assert constant == pytest.approx((0.0, 20.0, 15.0 / (2.0 * math.pi)))
    with pytest.raises(ValueError, match=END_RADIUS_SAME) as same:
        conical_start_tangent(20.0, 20.0, 15.0, 2.0, 'right')
    assert str(same.value) == END_RADIUS_SAME


def test_degenerate_paths_and_scales_are_refused():
    """Each rule has one sentence. The cone refuses an equal end radius."""
    name = 'Path'
    close = POINT_GAP_M * 0.5
    with pytest.raises(ValueError, match='the path repeats a point') as repeated:
        validate_polyline(((0.0, 0.0, 0.0), (close, 0.0, 0.0)), name=name)
    assert str(repeated.value) == POINT_REPEAT.format(name=name)
    validate_polyline(((0.0, 0.0, 0.0), (1e-6, 0.0, 0.0)), name=name)

    with pytest.raises(ValueError, match='the path reverses on itself') as reversal:
        validate_polyline(
            ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.1, 0.0, 0.0)),
            name=name,
        )
    assert str(reversal.value) == PATH_REVERSAL.format(name=name)
    # 178° is outside the 1° band around a reversal. 179.5° is inside.
    # The second leg is that heading, not a point built by 1 − cos.
    def _turn(degrees: float):
        heading = math.radians(degrees)
        return (
            (0.0, 0.0, 0.0),
            (1.0, 0.0, 0.0),
            (1.0 + math.cos(heading), math.sin(heading), 0.0),
        )

    validate_polyline(_turn(178.0), name=name)
    with pytest.raises(ValueError, match='the path reverses on itself'):
        validate_polyline(_turn(179.5), name=name)

    with pytest.raises(ValueError) as short:
        validate_polyline(((0.0, 0.0, 0.0),), name=name)
    assert str(short.value) == PATH_SHORT.format(name=name)
    with pytest.raises(ValueError) as empty:
        validate_polyline((), name=name)
    assert str(empty.value) == PATH_SHORT.format(name=name)
    part = Part(units=UnitSystem(length=mm, angle=degree), name='short_path')
    with pytest.raises(ValueError) as one:
        part.polyline_path([(0 * mm, 0 * mm, 0 * mm)], name='Short')
    assert str(one.value) == PATH_SHORT.format(name='Short')

    with pytest.raises(ValueError, match='a closed sweep path is refused') as closed:
        validate_polyline(
            ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 0.0, 0.0)),
            name=name,
        )
    assert str(closed.value) == PATH_CLOSED.format(name=name)

    with pytest.raises(ValueError, match=END_RADIUS_SAME) as equal:
        helix_feature_params(0.02, 0.015, 2.0, 'right', end_radius=0.02)
    assert str(equal.value) == END_RADIUS_SAME
    with pytest.raises(ValueError, match=END_RADIUS_SAME) as nearly:
        validate_helix(
            0.02, 0.015, 2.0, 'right', end_radius=0.0200000000000001)
    assert str(nearly.value) == END_RADIUS_SAME
    with pytest.raises(ValueError, match=END_RADIUS_SAME):
        helix_feature_params(
            0.02, 0.015, 2.0, 'right', end_radius=0.0200000000000001)
    with pytest.raises(ValueError, match=END_RADIUS_SAME):
        validate_helix(20.0, 15.0, 2.0, 'right', end_radius=20.0)
    stored = helix_feature_params(0.02, 0.015, 2.0, 'right', end_radius=0.01)
    assert stored['end_radius_si'] == round_hash_float(0.01)

    with pytest.raises(ValueError, match=SCALE_POSITIVE) as scale:
        encode_scale((0.0, 2.0))
    assert str(scale.value) == SCALE_POSITIVE
    with pytest.raises(ValueError, match=SCALE_POSITIVE):
        encode_scale((-1.0, 1.0))
    with pytest.raises(ValueError, match=SCALE_FINITE) as non_finite:
        encode_scale((float('nan'), 1.0))
    assert str(non_finite.value) == SCALE_FINITE
    with pytest.raises(ValueError, match=SCALE_FINITE):
        encode_scale((float('inf'), 1.0))
    with pytest.raises(TypeError, match=SCALE_TYPE) as scale_type:
        encode_scale((True, 1.0))
    assert str(scale_type.value) == SCALE_TYPE


def test_end_radius_relative_band_is_not_exact_equality():
    """Inside 1e-9 relative is refused. Clearly outside is accepted.

    The stored floats differ, so a check that only compares them with
    ``==`` would accept the inside pair.
    """
    radius = 0.02
    inside = radius * (1.0 + 0.9e-9)
    outside = radius * (1.0 + 1.1e-9)
    assert round_hash_float(radius) != round_hash_float(inside)
    assert round_hash_float(radius) != round_hash_float(outside)
    for start, end in ((radius, inside), (inside, radius)):
        with pytest.raises(ValueError, match=END_RADIUS_SAME) as refused:
            validate_helix(start, 0.015, 2.0, 'right', end_radius=end)
        assert str(refused.value) == END_RADIUS_SAME
    for start, end in ((radius, outside), (outside, radius)):
        stored = helix_feature_params(
            start, 0.015, 2.0, 'right', end_radius=end)
        assert stored['radius_si'] != stored['end_radius_si']


def test_helix_lengths_have_a_floor_and_reject_bools():
    """``HELIX_MIN_M`` is the point gap, above OCC confusion. ``True`` is not 1."""
    assert HELIX_MIN_M == POINT_GAP_M == 1e-7
    assert HELIX_LENGTH == (
        'Helix radius, pitch, and end radius must be at least 1e-7 m.'
    )
    for kwargs in (
        {'radius': 1e-15},
        {'pitch': 1e-15},
        {'end_radius': 1e-15},
        {'radius': 5e-324},
        {'radius': HELIX_MIN_M * 0.5},
    ):
        arguments = dict(radius=0.02, pitch=0.015, turns=2.0, hand='right')
        arguments.update(kwargs)
        with pytest.raises(ValueError, match=HELIX_LENGTH) as tiny:
            validate_helix(**arguments)
        assert str(tiny.value) == HELIX_LENGTH
    accepted = helix_feature_params(HELIX_MIN_M, HELIX_MIN_M, 1.0, 'right')
    assert accepted['radius_si'] == round_hash_float(HELIX_MIN_M)
    assert accepted['turns'] == 1.0
    assert helix_length(HELIX_MIN_M, HELIX_MIN_M, 1.0) >= HELIX_MIN_M
    for kwargs in (
        {'radius': True},
        {'pitch': True},
        {'turns': True},
        {'end_radius': True},
    ):
        arguments = dict(radius=0.02, pitch=0.015, turns=2.0, hand='right')
        arguments.update(kwargs)
        with pytest.raises(TypeError, match=HELIX_TYPE) as boolean:
            validate_helix(**arguments)
        assert str(boolean.value) == HELIX_TYPE


def test_a_helix_shorter_than_the_point_gap_is_refused():
    """Curve length ``turns * hypot(2π R, pitch)`` has the metre floor.

    ``turns`` itself has no floor. ``1e-15`` turns on R = 0.02 m and
    pitch = 0.015 m is about 1.3e-16 m. OCC 7.9 and 8.0.1 build that
    edge without complaint.
    """
    assert HELIX_CURVE == 'Helix length must be at least 1e-7 m.'
    short = helix_length(0.02, 0.015, 1e-15)
    assert short < HELIX_MIN_M
    assert short == pytest.approx(1.266e-16, rel=0.01)
    for turns in (1e-15, 1e-300):
        with pytest.raises(ValueError, match=HELIX_CURVE) as refused:
            validate_helix(0.02, 0.015, turns, 'right')
        assert str(refused.value) == HELIX_CURVE
    # Turns under the metre floor is still legal when the curve is not.
    validate_helix(10.0, 0.015, 1e-8, 'right')
    assert helix_length(10.0, 0.015, 1e-8) >= HELIX_MIN_M
    stored = helix_feature_params(10.0, 0.015, 1e-8, 'right')
    assert stored['turns'] == 1e-8


def test_a_non_number_helix_names_its_type():
    """The bool sentence stays on bools. A string names ``str``."""
    assert HELIX_KIND.format(kind='str') == (
        'Helix radius, pitch, turns, and end radius must be numbers, not str.'
    )
    with pytest.raises(TypeError) as text:
        validate_helix('coil', 0.015, 2.0, 'right')
    assert str(text.value) == (
        'Helix radius, pitch, turns, and end radius must be numbers, not str.'
    )
    with pytest.raises(TypeError) as missing:
        validate_helix(0.02, None, 2.0, 'right')
    assert str(missing.value) == (
        'Helix radius, pitch, turns, and end radius must be numbers, '
        'not NoneType.'
    )
    with pytest.raises(TypeError) as boolean:
        validate_helix(True, 0.015, 2.0, 'right')
    assert str(boolean.value) == HELIX_TYPE


def test_a_huge_binormal_normalises_without_overflow():
    """``math.hypot`` keeps (1e200, 1e200, 0) a unit vector.

    Squaring those components overflows, and the stored triple was
    (0, 0, 0).
    """
    expected = normalise_binormal((1.0, 1.0, 0.0))
    assert expected != (0.0, 0.0, 0.0)
    assert normalise_binormal((1e200, 1e200, 0.0)) == expected
    stored = extension_params(
        'helix', profile_has_circle=False, path_feature='Coil',
        binormal=(1e200, 1e200, 0.0),
    )
    assert stored['binormal'] == expected
    assert GEOMETRY_HASH_VERSION == 1


def test_non_finite_path_binormal_and_twist_are_sweep_errors():
    """NaN and inf get a sweep sentence. They do not reach the hasher."""
    name = 'Path'
    for bad in (float('nan'), float('inf')):
        with pytest.raises(ValueError, match='non-finite') as path:
            validate_polyline(
                ((0.0, 0.0, 0.0), (bad, 0.0, 0.0), (1.0, 1.0, 1.0)),
                name=name,
            )
        assert str(path.value) == PATH_NONFINITE.format(name=name)
        with pytest.raises(ValueError, match=BINORMAL_FINITE) as parallel:
            refuse_parallel_binormal((bad, 0.0, 1.0), [(1.0, 0.0, 0.0)])
        assert str(parallel.value) == BINORMAL_FINITE
        with pytest.raises(ValueError, match=BINORMAL_FINITE) as planar:
            refuse_binormal_on_planar_arc((bad, 0.0, 1.0), (0.0, 0.0, 1.0))
        assert str(planar.value) == BINORMAL_FINITE
        with pytest.raises(ValueError, match=BINORMAL_FINITE) as normalised:
            normalise_binormal((bad, 0.0, 1.0))
        assert str(normalised.value) == BINORMAL_FINITE
        with pytest.raises(ValueError, match=BINORMAL_FINITE) as stored:
            extension_params(
                'helix', profile_has_circle=False, path_feature='Coil',
                binormal=(bad, 0.0, 1.0),
            )
        assert str(stored.value) == BINORMAL_FINITE
        with pytest.raises(ValueError, match=TWIST_FINITE) as law:
            twist_samples(lambda _u, value=bad: value)
        assert str(law.value) == TWIST_FINITE
        with pytest.raises(ValueError, match=TWIST_FINITE) as via:
            extension_params(
                'sketch', profile_has_circle=False,
                twist_law=lambda _u, value=bad: value,
            )
        assert str(via.value) == TWIST_FINITE
    with pytest.raises(ValueError, match=TWIST_FINITE) as midway:
        twist_samples(lambda u: 0.0 if u == 0.0 else float('inf'))
    assert str(midway.value) == TWIST_FINITE


def test_circle_beside_a_polyline_stays_a_straight_cone():
    """Straight uses ``circles[0]``. Other edge types never count as a circle."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='section', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='mixed')
    def mixed(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='c')
        sk.polyline(
            [(0 * mm, 0 * mm), (4 * mm, 0 * mm), (4 * mm, 4 * mm)],
            name='pl',
        )
        return sk

    @part.sketch(part.XY_plane, name='poly')
    def poly(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (4 * mm, 0 * mm), (4 * mm, 4 * mm)],
            name='pl',
        )
        return sk

    @part.sketch(part.XY_plane, name='roundish')
    def roundish(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.ellipse(origin, 10 * mm, 10 * mm, name='e')
        sk.arc(origin, radius=10 * mm, sweep_angle=360 * degree, name='a')
        return sk

    @part.sketch(part.XY_plane, name='one')
    def one(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='c')
        return sk

    @part.sketch(part.XY_plane, name='two')
    def two(sk):
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(origin, radius=10 * mm, name='outer')
        sk.circle(origin, radius=8 * mm, name='inner')
        return sk

    mixed_sketch = mixed()
    poly_sketch = poly()
    round_sketch = roundish()
    one_sketch = one()
    two_sketch = two()
    assert mixed_sketch._polylines
    has = profile_has_circle(mixed_sketch, 'straight')
    assert has is True
    cone = pipe_shell_plan('straight', profile_has_circle=has)
    assert cone.legacy == 'cone'
    assert extension_params('straight', profile_has_circle=has) == {}
    assert profile_has_circle(mixed_sketch, 'sketch') is True
    poly_has = profile_has_circle(poly_sketch, 'straight')
    assert poly_has is False
    plain = pipe_shell_plan('straight', profile_has_circle=poly_has)
    assert plain.legacy is None
    assert profile_has_circle(round_sketch, 'straight') is False
    assert profile_has_circle(round_sketch, 'sketch') is False
    one_has = profile_has_circle(one_sketch, 'sketch')
    assert one_has is True
    block = pipe_shell_plan('sketch', profile_has_circle=one_has)
    assert block.legacy == 'circle_block'
    assert extension_params('sketch', profile_has_circle=one_has) == {}
    assert profile_has_circle(two_sketch, 'sketch') is False
    assert profile_has_circle(two_sketch, 'straight') is True
    assert profile_has_circle(one_sketch, 'helix') is False
    assert profile_has_circle(one_sketch, 'polyline') is False


# ── F. Errors ────────────────────────────────────────────────────────────────


def test_error_sentences():
    assert not_closed_message('Coil') == (
        "'Coil': the sweep profile is not closed."
    )
    assert far_from_path_message('Coil') == (
        "'Coil': the profile face is farther than 0.0001 m from the path start."
    )
    assert self_intersection_message('Coil') == (
        "'Coil': the sweep intersects itself."
    )
    assert has_hole_message('Coil') == "'Coil': the sweep profile has a hole."
    assert '45' not in far_from_path_message('Coil')
    assert STATUS_NOT_CLOSED == (
        'The sweep profile is not closed. Close the sketch, then sweep.'
    )
    assert STATUS_FAR == (
        'The profile is farther than 0.0001 m from the path start. '
        'Move it onto the path, then sweep.'
    )
    assert STATUS_SELF == 'The sweep intersects itself.'
    assert STATUS_HOLE == (
        'The sweep profile has a hole. Remove the inner profile, then sweep.'
    )


def test_cut_sweep_stays_circular():
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='bore', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0 * mm, 0 * mm, name='a')
        b = sk.point(10 * mm, 0 * mm, name='b')
        c = sk.point(10 * mm, 10 * mm, name='c')
        d = sk.point(0 * mm, 10 * mm, name='d')
        sk.line(a, b, name='l0')
        sk.line(b, c, name='l1')
        sk.line(c, d, name='l2')
        sk.line(d, a, name='l3')
        return sk

    sketch = profile()
    with pytest.raises(ValueError, match='no circle'):
        part.cut_sweep(sketch, sketch, length=20 * mm, name='Bore')


def test_curve_profile_still_refused():
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='curve', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='wave')
    def wave(sk):
        sk.curve_points(
            [(0 * mm, 0 * mm), (10 * mm, 4 * mm), (20 * mm, 0 * mm)],
            name='c',
        )
        return sk

    sketch = wave()
    with pytest.raises(ValueError, match="only boundary is open curve_points 'c'"):
        part._require_profile(sketch, _method='Part.sweep', _arg_name='sketch_start')
    with pytest.raises(ValueError):
        part.sweep(wave, wave, length=10 * mm, name='Nope')


# ── G. Shared helper flags ───────────────────────────────────────────────────


def test_correction_false_reaches_the_builder():
    """A caller passes correction=False. The builder receives that False.

    A straight non-circle derives Frenet, which is True. The override
    is not a hash key: extension_params does not take it, and the
    circle block refuses it so #2649's Add line stays.
    """
    signature = inspect.signature(pipe_shell_builder)
    for name in ('contact', 'correction'):
        assert signature.parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
        assert signature.parameters[name].default is inspect.Parameter.empty
    derived = pipe_shell_plan('straight', profile_has_circle=False)
    assert derived.add_correction is True
    forced = pipe_shell_plan(
        'straight', profile_has_circle=False, correction=False)
    assert forced.add_correction is False
    assert pipe_shell_builder(
        contact=forced.add_contact, correction=forced.add_correction,
    ) == (False, False)
    scaled = pipe_shell_plan(
        'straight', profile_has_circle=False, scale='linear', correction=False)
    assert scaled.law_correction is False
    assert pipe_shell_builder(
        contact=scaled.law_contact, correction=scaled.law_correction,
    ) == (False, False)
    guide = pipe_shell_builder(
        contact=False, correction=guide_spine_correction())
    assert guide == (False, False)
    assert 'correction' not in inspect.signature(extension_params).parameters
    with pytest.raises(TypeError):
        pipe_shell_builder(contact=False)
    with pytest.raises(TypeError, match='correction must be True or False'):
        pipe_shell_plan('polyline', profile_has_circle=False, correction=1)
    with pytest.raises(ValueError, match='circle block'):
        pipe_shell_plan('sketch', profile_has_circle=True, correction=False)


def test_orientation_postcheck_samples_the_right_angles():
    """O2: at most four samples, and the ±90° points from the tilt axis."""
    assert ORIENTATION_SAMPLE_CAP == 4
    # KR-B B1: refuse only a collapsed profile, not a 60° tilt.
    assert ORIENTATION_DEGENERATE_DOT == 1e-6
    assert ORIENTATION_DEGENERATE_DOT < 0.5
    level = orientation_postcheck_samples(0.0)
    assert level == (-90.0, 90.0, 0.0, 180.0)
    assert len(level) <= ORIENTATION_SAMPLE_CAP
    assert -90.0 in level and 90.0 in level
    tilted = orientation_postcheck_samples(20.0)
    assert len(tilted) == ORIENTATION_SAMPLE_CAP
    assert tilted[0] == pytest.approx(-70.0)
    assert tilted[1] == pytest.approx(110.0)
    assert set(tilted) == {-70.0, 110.0, 20.0, -160.0}
    # ±90° survive a wrap. Axis 90° puts them at 0° and 180°.
    wrapped = orientation_postcheck_samples(90.0)
    assert len(wrapped) == ORIENTATION_SAMPLE_CAP
    assert 0.0 in wrapped and 180.0 in wrapped
    assert orientation_postcheck_samples(360.0) == level
    with pytest.raises(ValueError, match='finite'):
        orientation_postcheck_samples(float('nan'))


def test_general_sweeps_pass_add_flags_explicitly():
    """Correction is the stored frame. Binormal is off. Frenet is on."""
    with pytest.raises(TypeError):
        pipe_shell_plan('polyline')
    expected = {
        'straight': True,
        'sketch': True,
        'helix': False,
        'polyline': True,
    }
    for path, correction in expected.items():
        plan = pipe_shell_plan(path, profile_has_circle=False)
        twisted = pipe_shell_plan(path, profile_has_circle=False, twist=True)
        scaled = pipe_shell_plan(
            path, profile_has_circle=False, scale='linear')
        assert plan.legacy is None
        assert plan.set_mode_explicit is True
        assert (plan.add_contact, plan.add_correction) == (False, correction)
        assert twisted.add_correction is correction
        assert scaled.add_correction is None
        assert scaled.law_contact is False
        assert scaled.law_correction is correction
    assert guide_spine_correction() is False
    cone = pipe_shell_plan('straight', profile_has_circle=True)
    assert cone.legacy == 'cone'
    assert cone.set_mode_explicit is False
    assert cone.add_correction is None


# ── H. UI sentences and the toolbar cap ──────────────────────────────────────


def test_sweep_not_on_primary_toolbar():
    assert 'sweep' not in primary_keys()
    assert len(PRIMARY_TOOLBAR) == PRIMARY_TOOLBAR_LIMIT


def test_ui_sentences():
    assert PALETTE_TITLE == 'Sweep…'
    assert PALETTE_STEM == 'Sweep'
    assert PALETTE_DESCRIPTION == (
        'Sweep a closed profile along a sketch path, a helix, or a 3D polyline.'
    )
    assert PALETTE_KEYWORDS == (
        'helix', 'twist', 'spine', 'orientation', 'path', 'pipe', 'spring', 'coil',
    )
    assert ASSEMBLY_REFUSAL == (
        'Sweeps belong on a part. Open the part, then place one.'
    )
    assert STATUS_TWIST_LAW == (
        'This sweep uses a twist law written in code. Edit the script.'
    )
    assert FEATURES_SOLID_ORDER == (
        'Extrude', 'Rib…', 'Sweep…', 'Hole', 'Fillet', 'Chamfer', 'Draft',
        'Shell',
    )
    assert FEATURES_SOLID_ORDER[0] == 'Extrude'
    assert FEATURES_SOLID_ORDER[1] == 'Rib…'
    assert FEATURES_SOLID_ORDER[2] == 'Sweep…'
    assert FEATURES_SOLID_ORDER[3] == 'Hole'


# ── GPU notice, shared with T2 ───────────────────────────────────────────────


def test_viewport_notice_and_empty_field():
    assert sweep_notice('Coil') == (
        "Sweep 'Coil' built, but the 3D view can't draw it yet."
    )
    assert EMPTY_FIELD == 1e9
    assert 'TJ-T6' not in sweep_notice('Coil')


# ── OCC geometry. Plain tests above do not claim these volumes. ──────────────


def _pipe_volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _helix_spine():
    """R20 / pitch 15 / 2 turns. Cylinder UV, then BuildCurve3d."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepLib import breplib
    from OCC.Core.GCE2d import GCE2d_MakeSegment
    from OCC.Core.Geom import Geom_CylindricalSurface
    from OCC.Core.GeomAbs import GeomAbs_C2
    from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pnt, gp_Pnt2d

    radius, pitch, turns = 20.0, 15.0, 2.0
    surface = Geom_CylindricalSurface(
        gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), radius)
    theta = 2.0 * math.pi * turns
    segment = GCE2d_MakeSegment(
        gp_Pnt2d(0, 0), gp_Pnt2d(theta, pitch * turns)).Value()
    edge = BRepBuilderAPI_MakeEdge(segment, surface).Edge()
    breplib.BuildCurve3d(
        edge, BUILD_CURVE3D_TOLERANCE, GeomAbs_C2, BUILD_CURVE3D_MAX_DEGREE)
    return BRepBuilderAPI_MakeWire(edge).Wire()


def _square_wire(corners):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    polygon = BRepBuilderAPI_MakePolygon()
    for point in corners:
        polygon.Add(gp_Pnt(*point))
    polygon.Close()
    return polygon.Wire()


def _normal_plane_square():
    """10 mm square in the true normal plane at the helix start."""
    radius, pitch = 20.0, 15.0
    tangent = (0.0, radius, pitch / (2.0 * math.pi))
    length = math.sqrt(sum(component * component for component in tangent))
    tangent_hat = tuple(component / length for component in tangent)
    radial = (1.0, 0.0, 0.0)
    second = (
        tangent_hat[1] * radial[2] - tangent_hat[2] * radial[1],
        tangent_hat[2] * radial[0] - tangent_hat[0] * radial[2],
        tangent_hat[0] * radial[1] - tangent_hat[1] * radial[0],
    )
    centre = (20.0, 0.0, 0.0)
    half = 5.0
    corners = []
    for sign_radial, sign_second in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        corners.append(tuple(
            centre[index]
            + half * sign_radial * radial[index]
            + half * sign_second * second[index]
            for index in range(3)
        ))
    return corners


def _sweep_shape(spine, profile, *, correction, aux=None, mode='binormal'):
    """MakePipeShell. ``correction`` goes through ``pipe_shell_builder``."""
    from OCC.Core.BRepFill import BRepFill_NoContact
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    from OCC.Core.gp import gp_Dir

    maker = BRepOffsetAPI_MakePipeShell(spine)
    if aux is not None:
        maker.SetMode(aux, False, BRepFill_NoContact)
    elif mode == 'binormal':
        maker.SetMode(gp_Dir(0.0, 0.0, 1.0))
    elif mode == 'frenet':
        maker.SetMode(True)
    elif mode == 'corrected_frenet':
        maker.SetMode(False)
    else:
        raise AssertionError(mode)
    contact, flag = pipe_shell_builder(contact=False, correction=correction)
    maker.Add(profile, contact, flag)
    maker.Build()
    maker.MakeSolid()
    return maker.Shape()


def _sweep_volume(spine, profile, *, correction, aux=None, mode='binormal'):
    shape = _sweep_shape(
        spine, profile, correction=correction, aux=aux, mode=mode)
    _assert_valid_solid(shape)
    return _pipe_volume(shape)


def _assert_valid_solid(shape):
    """BRepCheck valid, positive volume, outward face normals."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Check
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_IN, TopAbs_OUT, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt

    assert BRepCheck_Analyzer(shape).IsValid()
    assert BRepAlgoAPI_Check(shape).IsValid()
    volume = _pipe_volume(shape)
    assert volume > SWEEP_VOLUME_EPS_MM3
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    checked = 0
    while explorer.More():
        face = topods.Face(explorer.Current())
        surface = BRepAdaptor_Surface(face)
        u = 0.5 * (surface.FirstUParameter() + surface.LastUParameter())
        v = 0.5 * (surface.FirstVParameter() + surface.LastVParameter())
        props = BRepLProp_SLProps(surface, u, v, 1, 1e-6)
        assert props.IsNormalDefined()
        normal = props.Normal()
        if face.Orientation() == TopAbs_REVERSED:
            normal.Reverse()
        point = props.Value()
        step = 0.2
        outside = gp_Pnt(
            point.X() + step * normal.X(),
            point.Y() + step * normal.Y(),
            point.Z() + step * normal.Z(),
        )
        inside = gp_Pnt(
            point.X() - step * normal.X(),
            point.Y() - step * normal.Y(),
            point.Z() - step * normal.Z(),
        )
        classifier = BRepClass3d_SolidClassifier(shape)
        classifier.Perform(outside, 1e-6)
        assert classifier.State() == TopAbs_OUT
        classifier.Perform(inside, 1e-6)
        assert classifier.State() == TopAbs_IN
        checked += 1
        explorer.Next()
    assert checked > 0


def _twist_auxiliary(spine_turns=2.0):
    """90° auxiliary, 3 mm off the helix, in the normal plane."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.GeomAPI import GeomAPI_Interpolate
    from OCC.Core.TColgp import TColgp_HArray1OfPnt
    from OCC.Core.gp import gp_Pnt

    radius, pitch, turns = 20.0, 15.0, spine_turns
    points = TColgp_HArray1OfPnt(1, SAMPLE_COUNT)
    for index in range(SAMPLE_COUNT):
        fraction = index / (SAMPLE_COUNT - 1)
        theta = 2.0 * math.pi * turns * fraction
        point = (
            radius * math.cos(theta),
            radius * math.sin(theta),
            pitch * turns * fraction,
        )
        tangent = (
            -radius * math.sin(theta),
            radius * math.cos(theta),
            pitch / (2.0 * math.pi),
        )
        tangent_length = math.sqrt(sum(c * c for c in tangent))
        tangent_hat = tuple(c / tangent_length for c in tangent)
        z_dot = tangent_hat[2]
        up = (
            -z_dot * tangent_hat[0],
            -z_dot * tangent_hat[1],
            1.0 - z_dot * tangent_hat[2],
        )
        up_length = math.sqrt(sum(c * c for c in up))
        up = tuple(c / up_length for c in up)
        side = (
            tangent_hat[1] * up[2] - tangent_hat[2] * up[1],
            tangent_hat[2] * up[0] - tangent_hat[0] * up[2],
            tangent_hat[0] * up[1] - tangent_hat[1] * up[0],
        )
        phi = (math.pi / 2.0) * fraction
        direction = tuple(
            math.cos(phi) * up[axis] + math.sin(phi) * side[axis]
            for axis in range(3)
        )
        offset = tuple(point[axis] + 3.0 * direction[axis] for axis in range(3))
        points.SetValue(index + 1, gp_Pnt(*offset))
    interpolate = GeomAPI_Interpolate(points, False, 1e-7)
    interpolate.Perform()
    edge = BRepBuilderAPI_MakeEdge(interpolate.Curve()).Edge()
    return BRepBuilderAPI_MakeWire(edge).Wire()


@pytest.mark.occ
def test_binormal_helix_keeps_a_normal_square_at_area_times_length():
    """Correction off. On, the same square tilts to area · cos γ · L.

    Tolerance 0.05 mm³ covers OCC's 25311.137 and area · L = 25311.157.
    Probed on OCCT 7.9 and 8.0.1.
    """
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    plan = pipe_shell_plan('helix', profile_has_circle=False)
    assert plan.add_correction is False
    spine = _helix_spine()
    profile = _square_wire(_normal_plane_square())
    kept = _sweep_volume(spine, profile, correction=False)
    tilted = _sweep_volume(spine, profile, correction=True)
    assert kept == pytest.approx(
        HELIX_NORMAL_VOLUME_MM3, abs=HELIX_NORMAL_VOLUME_TOL_MM3)
    assert tilted == pytest.approx(25132.72, abs=0.05)
    twisted = _sweep_volume(
        spine, profile, correction=plan.add_correction, aux=_twist_auxiliary())
    assert twisted == pytest.approx(
        HELIX_NORMAL_VOLUME_MM3, abs=HELIX_NORMAL_VOLUME_TOL_MM3)
    assert twisted == pytest.approx(kept, abs=0.05)


def _radial_rectangle():
    """10×4 rectangle in the normal plane. The long axis is radial."""
    radius, pitch = 20.0, 15.0
    tangent = (0.0, radius, pitch / (2.0 * math.pi))
    length = math.sqrt(sum(component * component for component in tangent))
    tangent_hat = tuple(component / length for component in tangent)
    radial = (1.0, 0.0, 0.0)
    second = (
        tangent_hat[1] * radial[2] - tangent_hat[2] * radial[1],
        tangent_hat[2] * radial[0] - tangent_hat[0] * radial[2],
        tangent_hat[0] * radial[1] - tangent_hat[1] * radial[0],
    )
    centre = (20.0, 0.0, 0.0)
    corners = []
    for sign_radial, sign_second in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        corners.append(tuple(
            centre[index]
            + 5.0 * sign_radial * radial[index]
            + 2.0 * sign_second * second[index]
            for index in range(3)
        ))
    return corners


def _angle_deg(left, right) -> float:
    """Unsigned angle between two directions, in degrees, in ``[0, 90]``."""
    left_length = math.sqrt(sum(component * component for component in left))
    right_length = math.sqrt(sum(component * component for component in right))
    cosine = abs(sum(
        left[index] * right[index] for index in range(3)
    )) / (left_length * right_length)
    cosine = min(1.0, max(0.0, cosine))
    return math.degrees(math.acos(cosine))


def _end_cap_pose(shape):
    """End-cap normal and the long-edge direction, nearest (20, 0, 30)."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    best = None
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = topods.Face(explorer.Current())
        surface = BRepAdaptor_Surface(face)
        if surface.GetType() == GeomAbs_Plane:
            props = GProp_GProps()
            brepgprop.SurfaceProperties(face, props)
            centre = props.CentreOfMass()
            distance = math.sqrt(
                (centre.X() - 20.0) ** 2
                + centre.Y() ** 2
                + (centre.Z() - 30.0) ** 2
            )
            if best is None or distance < best[0]:
                best = (distance, face)
        explorer.Next()
    assert best is not None
    face = best[1]
    surface = BRepAdaptor_Surface(face)
    direction = surface.Plane().Axis().Direction()
    normal = (direction.X(), direction.Y(), direction.Z())
    if face.Orientation() == TopAbs_REVERSED:
        normal = tuple(-component for component in normal)
    longest = 0.0
    long_axis = None
    edges = TopExp_Explorer(face, TopAbs_EDGE)
    while edges.More():
        edge = topods.Edge(edges.Current())
        curve = BRepAdaptor_Curve(edge)
        start = curve.Value(curve.FirstParameter())
        end = curve.Value(curve.LastParameter())
        delta = (
            end.X() - start.X(),
            end.Y() - start.Y(),
            end.Z() - start.Z(),
        )
        length = math.sqrt(sum(component * component for component in delta))
        if length > longest:
            longest = length
            long_axis = delta
        edges.Next()
    assert long_axis is not None
    assert longest == pytest.approx(10.0, abs=0.05)
    return normal, long_axis


@pytest.mark.occ
def test_helix_rectangle_orientation():
    """10×4 rectangle on the default helix. Long axis stays radial.

    Binormal with correction off: end long axis vs radial 0°, cap
    normal parallel to the tangent. Corrected Frenet rotates the long
    axis by 88.217°. Both solids are BRepCheck-valid, have positive
    volume, and outward normals.
    """
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    plan = pipe_shell_plan('helix', profile_has_circle=False)
    assert plan.add_correction is False
    spine = _helix_spine()
    profile = _square_wire(_radial_rectangle())
    # End tangent after two turns is the start tangent: (0, R, pitch/2π).
    tangent = (0.0, 20.0, 15.0 / (2.0 * math.pi))
    radial = (1.0, 0.0, 0.0)
    kept = _sweep_shape(
        spine, profile, correction=plan.add_correction, mode='binormal')
    _assert_valid_solid(kept)
    kept_normal, kept_long = _end_cap_pose(kept)
    assert _angle_deg(kept_long, radial) == pytest.approx(0.0, abs=0.05)
    assert _angle_deg(kept_normal, tangent) == pytest.approx(0.0, abs=0.05)
    spun = _sweep_shape(
        spine, profile,
        correction=section_correction('corrected_frenet'),
        mode='corrected_frenet')
    _assert_valid_solid(spun)
    spun_normal, spun_long = _end_cap_pose(spun)
    assert _angle_deg(spun_long, radial) == pytest.approx(88.217, abs=0.05)
    assert _angle_deg(spun_normal, tangent) == pytest.approx(0.0, abs=0.05)


def _xz_square():
    """10 mm square on the XZ plane, centred on the helix start."""
    return (
        (15.0, 0.0, -5.0),
        (25.0, 0.0, -5.0),
        (25.0, 0.0, 5.0),
        (15.0, 0.0, 5.0),
    )


@pytest.mark.occ
def test_xz_square_with_twist_stays_tilted_on_the_binormal():
    """The normal-plane square does not react to correction under aux.

    This XZ square does. Derived correction off stays near 25132.78.
    Correction on lifts it to the normal-plane value, 25311.17.
    Probed on OCCT 7.9 and 8.0.1.
    """
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    plan = pipe_shell_plan('helix', profile_has_circle=False, twist=True)
    assert plan.add_correction is False
    spine = _helix_spine()
    profile = _square_wire(_xz_square())
    aux = _twist_auxiliary()
    tilted = _sweep_volume(
        spine, profile, correction=plan.add_correction, aux=aux)
    corrected = _sweep_volume(spine, profile, correction=True, aux=aux)
    assert tilted == pytest.approx(25132.78, abs=0.05)
    assert corrected == pytest.approx(25311.17, abs=0.05)


@pytest.mark.occ
def test_scale_law_passes_correction_explicitly():
    """SetLaw's own default is correction off: volume 0. Explicit True is 4000.

    10 mm square in the path's plane, 40 mm line, Law_Linear 1→1.
    The straight frame is Frenet, so the plan's law flag is True.
    """
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    from OCC.Core.Law import Law_Linear
    from OCC.Core.gp import gp_Pnt

    plan = pipe_shell_plan(
        'straight', profile_has_circle=False, scale='linear')
    assert plan.law_contact is False
    assert plan.law_correction is True
    assert plan.add_correction is None
    line = BRepBuilderAPI_MakeEdge(gp_Pnt(0, 0, 0), gp_Pnt(40, 0, 0)).Edge()
    spine = BRepBuilderAPI_MakeWire(line).Wire()
    profile = _square_wire((
        (-5.0, -5.0, 0.0),
        (5.0, -5.0, 0.0),
        (5.0, 5.0, 0.0),
        (-5.0, 5.0, 0.0),
    ))
    law = Law_Linear()
    law.Set(0.0, 1.0, 1.0, 1.0)

    def measured(contact, correction):
        maker = BRepOffsetAPI_MakePipeShell(spine)
        maker.SetMode(True)
        pair = pipe_shell_builder(contact=contact, correction=correction)
        maker.SetLaw(profile, law, pair[0], pair[1])
        maker.Build()
        maker.MakeSolid()
        return maker.Shape()

    empty = measured(False, False)
    assert _pipe_volume(empty) == pytest.approx(0.0, abs=1e-6)
    solid = measured(plan.law_contact, plan.law_correction)
    _assert_valid_solid(solid)
    assert _pipe_volume(solid) == pytest.approx(4000.0, abs=0.01)
