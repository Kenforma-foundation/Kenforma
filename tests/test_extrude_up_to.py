"""SolidWorks-parity extrude / cut_extrude up-to targets.

Acceptance: up-to planar face, offset from face, up-to vertex,
up-to body. Combo and geometry refusals match the exported
strings exactly. Legacy string ``up_to`` (``'next'``, ``'all'``,
a face name plus a depth) is unchanged.
"""

from __future__ import annotations

import pytest

from kenforma.geometry.face_frame import named_face_frame
from kenforma.part import (
    CUT_EXTRUDE_DEPTH_WITH_UP_TO,
    CUT_EXTRUDE_DRAFT_COLLAPSE,
    CUT_EXTRUDE_FACE_NOT_REACHED,
    CUT_EXTRUDE_MULTIPLE_UP_TO,
    CUT_EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET,
    CUT_EXTRUDE_NONPLANAR_UP_TO_FACE,
    CUT_EXTRUDE_NONPERPENDICULAR_UP_TO_FACE,
    CUT_EXTRUDE_OFFSET_WITHOUT_UP_TO,
    CUT_EXTRUDE_THIN_WITH_UP_TO,
    CUT_EXTRUDE_ZERO_DEPTH,
    EXTRUDE_DEPTH_WITH_UP_TO,
    EXTRUDE_FACE_NOT_REACHED,
    EXTRUDE_MULTIPLE_UP_TO,
    EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET,
    EXTRUDE_NONPLANAR_UP_TO_FACE,
    EXTRUDE_NONPERPENDICULAR_UP_TO_FACE,
    EXTRUDE_OFFSET_WITHOUT_UP_TO,
    EXTRUDE_SYMMETRIC_WITH_UP_TO,
    EXTRUDE_UP_TO_BODY_NEEDS_OCC,
    EXTRUDE_UP_TO_BODY_NONPLANAR,
    EXTRUDE_UP_TO_BODY_NONPERPENDICULAR,
    EXTRUDE_UP_TO_BODY_NOT_SINGLE_PLANE,
    EXTRUDE_UP_TO_BODY_PROFILE_INSIDE,
    Material,
    Part,
)
from kenforma.part._extrude_up_to import length_tol_si
from kenforma.units import UnitSystem, degree, mm

deg = degree


def _part(name='up_to'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _square(part, plane, name, *, x0=0.0, y0=0.0, side=40.0):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline([
            (x0 * mm, y0 * mm),
            ((x0 + side) * mm, y0 * mm),
            ((x0 + side) * mm, (y0 + side) * mm),
            (x0 * mm, (y0 + side) * mm),
        ])
        return sk

    return profile


def _host(part, *, depth_mm=25.0, name='Host'):
    profile = _square(part, part.XY_plane, f'{name}_sk')
    return part.extrude(profile, depth=depth_mm * mm, name=name)


def _boss_on(part, plane, name='BossSk', *, x0=10.0, y0=10.0, side=10.0):
    return _square(part, plane, name, x0=x0, y0=y0, side=side)


def _cylinder_face(part, stem):
    for face in part.named_faces():
        if not face.identifier.startswith(stem + '.'):
            continue
        frame = named_face_frame(part, face.identifier)
        if frame is not None and frame.is_cylinder:
            return face
    raise AssertionError(f'no cylinder face on {stem!r}')


def test_part_face_is_named_face():
    part = _part()
    _host(part)
    named = part.named_face('Host.top')
    assert part.face('Host.top').identifier == named.identifier
    assert part.face(named) is not None
    assert part.face(named).identifier == 'Host.top'


def test_up_to_planar_face_resolves_depth():
    part = _part()
    _host(part, depth_mm=25.0)
    boss = _boss_on(part, part.XY_plane)
    node = part.extrude(
        boss, up_to=part.face('Host.top'), offset=0, name='ToFace')
    assert node.params['up_to'] == 'Host.top'
    assert node.params['offset_si'] == pytest.approx(0.0)
    assert node.params['depth_si'] == pytest.approx(0.025)
    assert node.kind == 'extrude'


def test_offset_from_face_adds_along_direction():
    part = _part()
    _host(part, depth_mm=25.0)
    boss = _boss_on(part, part.XY_plane)
    node = part.extrude(
        boss, up_to=part.face('Host.top'), offset=5.0 * mm, name='Past')
    assert node.params['offset_si'] == pytest.approx(0.005)
    assert node.params['depth_si'] == pytest.approx(0.030)

    short = part.extrude(
        _boss_on(part, part.XY_plane, 'ShortSk', x0=25.0),
        up_to=part.face('Host.top'), offset=-5.0 * mm, name='Short')
    assert short.params['depth_si'] == pytest.approx(0.020)


def test_up_to_vertex_resolves_depth():
    part = _part()
    _host(part, depth_mm=25.0)
    vertex = part.reference_point(face='Host.top', name='V1')
    boss = _boss_on(part, part.XY_plane)
    node = part.extrude(boss, up_to_vertex=vertex, name='ToVertex')
    assert node.params['up_to_vertex'] == 'V1'
    assert node.params['up_to'] is None
    assert node.params['depth_si'] == pytest.approx(0.025)


@pytest.mark.occ
def test_up_to_body_resolves_to_near_face():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for up_to_body')
    part = _part()
    lid_sk = _square(
        part, part.offset_plane(part.XY_plane, offset=40.0 * mm), 'lid_sk')
    lid = part.extrude(lid_sk, depth=10.0 * mm, name='Lid')
    boss = _boss_on(part, part.XY_plane)
    node = part.extrude(boss, up_to_body=lid, name='ToBody')
    assert node.params['up_to_body'] == 'Lid'
    assert node.params['up_to'] is None
    assert node.params['depth_si'] == pytest.approx(0.040)


def test_cut_extrude_up_to_face_shares_the_path():
    part = _part()
    _host(part, depth_mm=25.0)
    hole = _boss_on(
        part, part.plane_from_face('Host.top'), 'hole_sk')
    node = part.cut_extrude(
        hole, up_to=part.face('Host.bottom'), offset=0, name='Through')
    assert node.kind == 'cut_extrude'
    assert node.params['up_to'] == 'Host.bottom'
    assert node.params['depth_si'] == pytest.approx(0.025)
    assert node.params['direction'] == '-Z'


def test_legacy_string_up_to_with_depth_is_unchanged():
    part = _part()
    _host(part)
    hole = _boss_on(part, part.XY_plane)
    node = part.cut_extrude(
        hole, depth=10.0 * mm, up_to='Host.top', name='Legacy')
    assert node.params['up_to'] == 'Host.top'
    assert node.params['depth_si'] == pytest.approx(0.010)
    assert 'offset_si' not in node.params


def test_legacy_up_to_all_without_depth_is_unchanged():
    part = _part()
    _host(part)
    hole = _boss_on(part, part.XY_plane)
    node = part.cut_extrude(hole, up_to='all', name='ThroughAll')
    assert node.params['up_to'] == 'all'
    assert node.params['depth_si'] is None


def test_blind_depth_does_not_grow_up_to_keys():
    part = _part()
    profile = _square(part, part.XY_plane, 'pad_sk')
    node = part.extrude(profile, depth=20.0 * mm, name='Pad')
    assert node.params['depth_si'] == pytest.approx(0.020)
    assert node.params['up_to'] is None
    assert 'up_to_vertex' not in node.params
    assert 'up_to_body' not in node.params
    assert 'offset_si' not in node.params


def test_refuses_face_not_reached_by_extrude_direction():
    part = _part()
    _host(part, depth_mm=25.0)
    above = part.offset_plane(part.XY_plane, offset=40.0 * mm)
    boss = _boss_on(part, above)
    with pytest.raises(ValueError, match=EXTRUDE_FACE_NOT_REACHED) as exc:
        part.extrude(boss, up_to=part.face('Host.top'), name='Miss')
    assert str(exc.value) == EXTRUDE_FACE_NOT_REACHED


def test_refuses_depth_combined_with_up_to():
    part = _part()
    _host(part)
    boss = _boss_on(part, part.XY_plane)
    with pytest.raises(ValueError, match=EXTRUDE_DEPTH_WITH_UP_TO) as exc:
        part.extrude(
            boss, depth=10.0 * mm, up_to=part.face('Host.top'), name='Both')
    assert str(exc.value) == EXTRUDE_DEPTH_WITH_UP_TO


def test_refuses_multiple_up_to_kwargs():
    part = _part()
    _host(part)
    vertex = part.reference_point(face='Host.top', name='V1')
    boss = _boss_on(part, part.XY_plane)
    with pytest.raises(ValueError, match=EXTRUDE_MULTIPLE_UP_TO) as exc:
        part.extrude(
            boss, up_to=part.face('Host.top'), up_to_vertex=vertex,
            name='Many')
    assert str(exc.value) == EXTRUDE_MULTIPLE_UP_TO


def test_refuses_nonplanar_up_to_face():
    part = _part()

    @part.sketch(part.XY_plane, name='cyl_sk')
    def profile(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='c'), 10.0 * mm, name='od')
        return sk

    part.extrude(profile, depth=8.0 * mm, name='Pad')
    side = _cylinder_face(part, 'Pad')
    boss = _boss_on(part, part.XY_plane, 'boss_sk', x0=-5.0, y0=-5.0, side=4.0)
    with pytest.raises(ValueError, match=EXTRUDE_NONPLANAR_UP_TO_FACE) as exc:
        part.extrude(boss, up_to=part.face(side), name='OnCyl')
    assert str(exc.value) == EXTRUDE_NONPLANAR_UP_TO_FACE


def test_refuses_negative_offset_beyond_target():
    part = _part()
    _host(part, depth_mm=25.0)
    boss = _boss_on(part, part.XY_plane)
    with pytest.raises(
            ValueError, match=EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET) as exc:
        part.extrude(
            boss, up_to=part.face('Host.top'), offset=-30.0 * mm,
            name='PastSketch')
    assert str(exc.value) == EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET


def test_combo_refusal_does_not_consume_an_auto_name():
    part = _part()
    _host(part)
    boss = _boss_on(part, part.XY_plane)
    with pytest.raises(ValueError):
        part.extrude(boss, depth=10.0 * mm, up_to=part.face('Host.top'))
    node = part.extrude(boss, depth=10.0 * mm)
    assert node.name == 'Boss1'


def test_cut_extrude_refuses_match_exact_strings():
    part = _part()
    _host(part, depth_mm=25.0)
    hole = _boss_on(
        part, part.plane_from_face('Host.top'), 'cut_sk')
    with pytest.raises(ValueError, match=CUT_EXTRUDE_DEPTH_WITH_UP_TO) as exc:
        part.cut_extrude(
            hole, depth=10.0 * mm, up_to=part.face('Host.bottom'))
    assert str(exc.value) == CUT_EXTRUDE_DEPTH_WITH_UP_TO

    vertex = part.reference_point(face='Host.bottom', name='Vbot')
    with pytest.raises(ValueError, match=CUT_EXTRUDE_MULTIPLE_UP_TO) as exc:
        part.cut_extrude(
            hole, up_to=part.face('Host.bottom'), up_to_vertex=vertex)
    assert str(exc.value) == CUT_EXTRUDE_MULTIPLE_UP_TO

    with pytest.raises(ValueError, match=CUT_EXTRUDE_FACE_NOT_REACHED) as exc:
        part.cut_extrude(hole, up_to=part.face('Host.top'))
    assert str(exc.value) == CUT_EXTRUDE_FACE_NOT_REACHED

    with pytest.raises(
            ValueError,
            match=CUT_EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET) as exc:
        part.cut_extrude(
            hole, up_to=part.face('Host.bottom'), offset=-30.0 * mm)
    assert str(exc.value) == CUT_EXTRUDE_NEGATIVE_OFFSET_BEYOND_TARGET


def test_cut_extrude_refuses_nonplanar_up_to_face():
    part = _part()

    @part.sketch(part.XY_plane, name='cyl_sk')
    def profile(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='c'), 10.0 * mm, name='od')
        return sk

    part.extrude(profile, depth=8.0 * mm, name='Pad')
    side = _cylinder_face(part, 'Pad')
    hole = _boss_on(
        part, part.plane_from_face('Pad.top'), 'cut_cyl_sk',
        x0=-2.0, y0=-2.0, side=2.0)
    with pytest.raises(
            ValueError, match=CUT_EXTRUDE_NONPLANAR_UP_TO_FACE) as exc:
        part.cut_extrude(hole, up_to=part.face(side))
    assert str(exc.value) == CUT_EXTRUDE_NONPLANAR_UP_TO_FACE


def test_length_tol_si_is_scale_aware():
    assert length_tol_si(0.0) == 1e-9
    assert length_tol_si(0.04) == 1e-9
    assert length_tol_si(10.0) == pytest.approx(1e-8)
    assert length_tol_si(1e-12) == 1e-9


def test_coincident_up_to_face_uses_length_tolerance():
    part = _part()
    _host(part, depth_mm=25.0)
    boss = _boss_on(part, part.XY_plane)
    with pytest.raises(ValueError, match=EXTRUDE_FACE_NOT_REACHED) as exc:
        part.extrude(boss, up_to=part.face('Host.bottom'), name='Coincident')
    assert str(exc.value) == EXTRUDE_FACE_NOT_REACHED


def test_near_coincident_up_to_face_uses_length_tolerance():
    part = _part()
    sliver = _square(
        part, part.offset_plane(part.XY_plane, offset=1e-7 * mm), 'sliver_sk')
    part.extrude(sliver, depth=5.0 * mm, name='Sliver')
    boss = _boss_on(part, part.XY_plane)
    with pytest.raises(ValueError, match=EXTRUDE_FACE_NOT_REACHED) as exc:
        part.extrude(
            boss, up_to=part.face('Sliver.bottom'), name='Almost')
    assert str(exc.value) == EXTRUDE_FACE_NOT_REACHED


def test_refuses_non_perpendicular_up_to_face():
    part = _part()
    _host(part, depth_mm=25.0)
    boss = _boss_on(part, part.XY_plane)
    with pytest.raises(
            ValueError, match=EXTRUDE_NONPERPENDICULAR_UP_TO_FACE) as exc:
        part.extrude(boss, up_to=part.face('Host.side_0'), name='Side')
    assert str(exc.value) == EXTRUDE_NONPERPENDICULAR_UP_TO_FACE


def test_cut_extrude_refuses_non_perpendicular_up_to_face():
    part = _part()
    _host(part, depth_mm=25.0)
    hole = _boss_on(
        part, part.plane_from_face('Host.top'), 'cut_side_sk')
    with pytest.raises(
            ValueError,
            match=CUT_EXTRUDE_NONPERPENDICULAR_UP_TO_FACE) as exc:
        part.cut_extrude(hole, up_to=part.face('Host.side_0'))
    assert str(exc.value) == CUT_EXTRUDE_NONPERPENDICULAR_UP_TO_FACE


def test_cut_extrude_refuses_zero_depth():
    part = _part()
    _host(part, depth_mm=25.0)
    hole = _boss_on(
        part, part.plane_from_face('Host.top'), 'zero_sk')
    with pytest.raises(ValueError, match=CUT_EXTRUDE_ZERO_DEPTH) as exc:
        part.cut_extrude(hole, depth=0.0 * mm)
    assert str(exc.value) == CUT_EXTRUDE_ZERO_DEPTH
    node = part.cut_extrude(hole, depth=10.0 * mm)
    assert node.name == 'Cut1'


def test_cut_extrude_up_to_refusal_does_not_consume_an_auto_name():
    part = _part()
    _host(part, depth_mm=25.0)
    hole = _boss_on(
        part, part.plane_from_face('Host.top'), 'cut_sk')
    with pytest.raises(ValueError, match=CUT_EXTRUDE_FACE_NOT_REACHED) as exc:
        part.cut_extrude(hole, up_to=part.face('Host.top'))
    assert str(exc.value) == CUT_EXTRUDE_FACE_NOT_REACHED
    node = part.cut_extrude(hole, depth=10.0 * mm)
    assert node.name == 'Cut1'


def test_cut_extrude_up_to_plus_collapsing_draft_is_refused():
    # 10 mm square, 25 mm up-to throw, inward 50°: tan(50°)·25 ≈ 29.8 mm
    # past the 5 mm half-width, so the far profile inverts.
    part = _part()
    _host(part, depth_mm=25.0)
    hole = _boss_on(
        part, part.plane_from_face('Host.top'), 'cut_sk')
    with pytest.raises(ValueError) as caught:
        part.cut_extrude(
            hole, up_to=part.face('Host.bottom'),
            draft=50 * deg, draft_dir='inward')
    assert str(caught.value) == CUT_EXTRUDE_DRAFT_COLLAPSE
    node = part.cut_extrude(hole, depth=10.0 * mm)
    assert node.name == 'Cut1'


def test_cut_extrude_refuses_thin_combined_with_up_to():
    part = _part()
    _host(part, depth_mm=25.0)
    hole = _boss_on(
        part, part.plane_from_face('Host.top'), 'thin_sk')
    with pytest.raises(ValueError) as caught:
        part.cut_extrude(
            hole, up_to=part.face('Host.bottom'), thin=1.0 * mm)
    assert str(caught.value) == CUT_EXTRUDE_THIN_WITH_UP_TO
    node = part.cut_extrude(hole, depth=10.0 * mm)
    assert node.name == 'Cut1'


def test_up_to_body_refuses_without_occ(monkeypatch):
    monkeypatch.setattr(
        'kenforma.part._extrude_up_to._occ_available', lambda: False)
    part = _part()
    lid_sk = _square(
        part, part.offset_plane(part.XY_plane, offset=40.0 * mm), 'lid_sk')
    lid = part.extrude(lid_sk, depth=10.0 * mm, name='Lid')
    boss = _boss_on(part, part.XY_plane)
    with pytest.raises(ValueError, match=EXTRUDE_UP_TO_BODY_NEEDS_OCC) as exc:
        part.extrude(boss, up_to_body=lid, name='NoOcc')
    assert str(exc.value) == EXTRUDE_UP_TO_BODY_NEEDS_OCC


@pytest.mark.occ
def test_up_to_body_refuses_when_profile_starts_inside():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for up_to_body')
    part = _part()
    host = _host(part, depth_mm=25.0)
    inside = _boss_on(
        part, part.offset_plane(part.XY_plane, offset=10.0 * mm),
        'inside_sk')
    with pytest.raises(
            ValueError, match=EXTRUDE_UP_TO_BODY_PROFILE_INSIDE) as exc:
        part.extrude(inside, up_to_body=host, name='Inside')
    assert str(exc.value) == EXTRUDE_UP_TO_BODY_PROFILE_INSIDE


@pytest.mark.occ
def test_up_to_body_off_origin_target():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for up_to_body')
    part = _part()
    lid_sk = _square(
        part, part.offset_plane(part.XY_plane, offset=40.0 * mm),
        'lid_sk', x0=80.0, y0=80.0, side=40.0)
    lid = part.extrude(lid_sk, depth=10.0 * mm, name='Lid')
    boss = _boss_on(part, part.XY_plane, x0=90.0, y0=90.0, side=10.0)
    node = part.extrude(boss, up_to_body=lid, name='OffOrigin')
    assert node.params['depth_si'] == pytest.approx(0.040)


@pytest.mark.occ
def test_up_to_body_rotated_target():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for up_to_body')
    part = _part()

    @part.sketch(part.XZ_plane, name='wedge_sk')
    def wedge(sk):
        sk.polyline([
            (0.0 * mm, 10.0 * mm),
            (40.0 * mm, 30.0 * mm),
            (40.0 * mm, 40.0 * mm),
            (0.0 * mm, 40.0 * mm),
        ])
        return sk

    wedge_body = part.extrude(wedge, depth=40.0 * mm, name='Wedge')
    boss = _boss_on(part, part.XY_plane, x0=10.0, y0=10.0, side=10.0)
    with pytest.raises(
            ValueError, match=EXTRUDE_UP_TO_BODY_NONPERPENDICULAR) as exc:
        part.extrude(boss, up_to_body=wedge_body, name='ToWedge')
    assert str(exc.value) == EXTRUDE_UP_TO_BODY_NONPERPENDICULAR


@pytest.mark.occ
def test_up_to_body_refuses_curved_target():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for up_to_body')
    part = _part()

    @part.sketch(part.XZ_plane, name='cyl_sk')
    def cyl(sk):
        sk.circle(sk.point(20.0 * mm, 30.0 * mm, name='c'), 10.0 * mm, name='od')
        return sk

    cyl_body = part.extrude(cyl, depth=40.0 * mm, name='Cyl')
    boss = _boss_on(part, part.XY_plane, x0=15.0, y0=10.0, side=10.0)
    with pytest.raises(
            ValueError, match=EXTRUDE_UP_TO_BODY_NONPLANAR) as exc:
        part.extrude(boss, up_to_body=cyl_body, name='ToCyl')
    assert str(exc.value) == EXTRUDE_UP_TO_BODY_NONPLANAR


def test_refuses_offset_without_up_to_target():
    part = _part()
    profile = _square(part, part.XY_plane, 'pad_sk')
    with pytest.raises(ValueError, match=EXTRUDE_OFFSET_WITHOUT_UP_TO) as exc:
        part.extrude(profile, depth=20.0 * mm, offset=5.0 * mm, name='Blind')
    assert str(exc.value) == EXTRUDE_OFFSET_WITHOUT_UP_TO

    _host(part)
    hole = _boss_on(part, part.XY_plane, 'legacy_sk')
    with pytest.raises(
            ValueError, match=CUT_EXTRUDE_OFFSET_WITHOUT_UP_TO) as exc:
        part.cut_extrude(hole, up_to='all', offset=1.0 * mm)
    assert str(exc.value) == CUT_EXTRUDE_OFFSET_WITHOUT_UP_TO


def test_refuses_symmetric_with_up_to_target():
    part = _part()
    _host(part)
    boss = _boss_on(part, part.XY_plane)
    with pytest.raises(ValueError, match=EXTRUDE_SYMMETRIC_WITH_UP_TO) as exc:
        part.extrude(
            boss, up_to=part.face('Host.top'), symmetric=True, name='SymFace')
    assert str(exc.value) == EXTRUDE_SYMMETRIC_WITH_UP_TO

    vertex = part.reference_point(face='Host.top', name='Vsym')
    with pytest.raises(ValueError, match=EXTRUDE_SYMMETRIC_WITH_UP_TO) as exc:
        part.extrude(
            _boss_on(part, part.XY_plane, 'vsk', x0=25.0),
            up_to_vertex=vertex, symmetric=True, name='SymVertex')
    assert str(exc.value) == EXTRUDE_SYMMETRIC_WITH_UP_TO

    lid_sk = _square(
        part, part.offset_plane(part.XY_plane, offset=40.0 * mm), 'lid_sk')
    lid = part.extrude(lid_sk, depth=10.0 * mm, name='Lid')
    with pytest.raises(ValueError, match=EXTRUDE_SYMMETRIC_WITH_UP_TO) as exc:
        part.extrude(
            _boss_on(part, part.XY_plane, 'bsk', x0=25.0),
            up_to_body=lid, symmetric=True, name='SymBody')
    assert str(exc.value) == EXTRUDE_SYMMETRIC_WITH_UP_TO


@pytest.mark.occ
def test_up_to_body_refuses_when_profile_region_overlaps():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for up_to_body')
    part = _part()
    clip_sk = _square(
        part, part.XY_plane, 'clip_sk', x0=0.0, y0=0.0, side=20.0)
    host = part.extrude(clip_sk, depth=25.0 * mm, name='Clip')
    # 20 mm host at (0,0)-(20,20). Profile at z=10 is a 40 mm
    # square from (10,-15) to (50,25): every corner and the
    # centroid sit outside, but the region x=10-20, y=0-20
    # is inside the solid.
    overlap = _square(
        part, part.offset_plane(part.XY_plane, offset=10.0 * mm),
        'overlap_sk', x0=10.0, y0=-15.0, side=40.0)
    with pytest.raises(
            ValueError, match=EXTRUDE_UP_TO_BODY_PROFILE_INSIDE) as exc:
        part.extrude(overlap, up_to_body=host, name='Overlap')
    assert str(exc.value) == EXTRUDE_UP_TO_BODY_PROFILE_INSIDE


@pytest.mark.occ
def test_up_to_body_refuses_stepped_target():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for up_to_body')
    part = _part()

    @part.sketch(part.XZ_plane, name='step_sk')
    def step(sk):
        sk.polyline([
            (0.0 * mm, 40.0 * mm),
            (20.0 * mm, 40.0 * mm),
            (20.0 * mm, 50.0 * mm),
            (40.0 * mm, 50.0 * mm),
            (40.0 * mm, 60.0 * mm),
            (0.0 * mm, 60.0 * mm),
        ])
        return sk

    step_body = part.extrude(step, depth=40.0 * mm, name='Step')
    # x in [5, 35] covers the 40 mm and 50 mm halves.
    boss = _boss_on(part, part.XY_plane, x0=5.0, y0=10.0, side=30.0)
    with pytest.raises(
            ValueError, match=EXTRUDE_UP_TO_BODY_NOT_SINGLE_PLANE) as exc:
        part.extrude(boss, up_to_body=step_body, name='ToStep')
    assert str(exc.value) == EXTRUDE_UP_TO_BODY_NOT_SINGLE_PLANE


@pytest.mark.occ
def test_up_to_body_refuses_flat_plus_slanted_target():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for up_to_body')
    part = _part()

    @part.sketch(part.XZ_plane, name='mix_sk')
    def mixed(sk):
        sk.polyline([
            (0.0 * mm, 40.0 * mm),
            (20.0 * mm, 40.0 * mm),
            (40.0 * mm, 50.0 * mm),
            (40.0 * mm, 60.0 * mm),
            (0.0 * mm, 60.0 * mm),
        ])
        return sk

    mix_body = part.extrude(mixed, depth=40.0 * mm, name='FlatSlant')
    boss = _boss_on(part, part.XY_plane, x0=5.0, y0=10.0, side=30.0)
    with pytest.raises(
            ValueError, match=EXTRUDE_UP_TO_BODY_NONPERPENDICULAR) as exc:
        part.extrude(boss, up_to_body=mix_body, name='ToMix')
    assert str(exc.value) == EXTRUDE_UP_TO_BODY_NONPERPENDICULAR


@pytest.mark.occ
def test_up_to_body_skips_parallel_cylinder_wall():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for up_to_body')
    part = _part()

    @part.sketch(
        part.offset_plane(part.XY_plane, offset=40.0 * mm), name='cyl_pad_sk')
    def pad(sk):
        sk.circle(sk.point(20.0 * mm, 20.0 * mm, name='c'), 15.0 * mm, name='od')
        return sk

    cyl_pad = part.extrude(pad, depth=10.0 * mm, name='CylPad')
    boss = _boss_on(part, part.XY_plane, x0=15.0, y0=15.0, side=10.0)
    node = part.extrude(boss, up_to_body=cyl_pad, name='ToCylPad')
    assert node.params['up_to_body'] == 'CylPad'
    assert node.params['depth_si'] == pytest.approx(0.040)
