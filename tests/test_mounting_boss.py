"""
tests/test_mounting_boss.py
===========================
``Part.mounting_boss`` — a hollow boss (optional radial fins) fused onto a
planar face. Re-cut on main from the reviewed boss logic of #3663
(``4820352b``); the vent half is a separate PR.

Authoring refusals (inverted diameters, bare floats, a boss off or
overhanging the face, a non-planar face) are pure Python and leave the
part unchanged, including auto-name counters, the name map, the hash,
bodies, and the feature list. Re-executing the same source rebuilds the
same geometry. OCC solids are a valid B-rep with a sane volume,
centroid, and bbox. Every pin fails on main (no ``Part.mounting_boss``).
"""

from __future__ import annotations

import pickle

import pytest

try:
    import kenforma.geometry.mounting_boss as _FEATURE_MODULE
    from kenforma.geometry.mounting_boss import (
        FINS_NEGATIVE,
        FINS_NOT_INT,
        ID_NOT_SMALLER,
        NO_OCC as BOSS_NO_OCC,
        NO_OUTLINE as BOSS_NO_OUTLINE,
        NONPOSITIVE_HEIGHT,
        NONPOSITIVE_ID,
        NONPOSITIVE_OD,
        NULL_FINS,
        OFF_FACE as BOSS_OFF_FACE,
        OVERHANGING,
        MountingBossBuildError,
        boss_volume_si,
        check_diameters,
        check_fins,
        fin_dims_si,
        require_occ as require_boss_occ,
    )
except ImportError:  # a tree without the feature: every test fails, none errors
    _FEATURE_MODULE = None

    def _missing_fn(*_args, **_kwargs):
        raise AssertionError('kenforma.geometry.mounting_boss is missing on this tree')

    FINS_NEGATIVE = 'missing: FINS_NEGATIVE'
    FINS_NOT_INT = 'missing: FINS_NOT_INT'
    ID_NOT_SMALLER = 'missing: ID_NOT_SMALLER'
    BOSS_NO_OCC = 'missing: NO_OCC'
    BOSS_NO_OUTLINE = 'missing: NO_OUTLINE'
    NONPOSITIVE_HEIGHT = 'missing: NONPOSITIVE_HEIGHT'
    NONPOSITIVE_ID = 'missing: NONPOSITIVE_ID'
    NONPOSITIVE_OD = 'missing: NONPOSITIVE_OD'
    NULL_FINS = 'missing: NULL_FINS'
    BOSS_OFF_FACE = 'missing: OFF_FACE'
    OVERHANGING = 'missing: OVERHANGING'
    MountingBossBuildError = type('MountingBossBuildError', (Exception,), {})
    boss_volume_si = _missing_fn
    check_diameters = _missing_fn
    check_fins = _missing_fn
    fin_dims_si = _missing_fn
    require_boss_occ = _missing_fn

try:
    from kenforma.geometry.mounting_boss import (
        HEIGHT_NOT_NUMBER,
        ID_NOT_NUMBER,
        OD_NOT_NUMBER,
    )
except ImportError:
    OD_NOT_NUMBER = 'missing: OD_NOT_NUMBER'
    ID_NOT_NUMBER = 'missing: ID_NOT_NUMBER'
    HEIGHT_NOT_NUMBER = 'missing: HEIGHT_NOT_NUMBER'
from kenforma.part import Material, Part, _PUBLIC_PART_METHODS
from kenforma.units import UnitSystem, degree, mm


def _need():
    """Fail (not error) on a tree that lacks ``Part.mounting_boss``."""
    assert _FEATURE_MODULE is not None and hasattr(Part, 'mounting_boss'), (
        'Part.mounting_boss is missing on this tree')


def _part(name='fasten'):
    _need()
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _plate(name='Pad', size=40.0, depth=8.0):
    part = _part('plate')

    @part.sketch(part.XY_plane, name='pad')
    def pad(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (size * mm, 0 * mm),
            (size * mm, size * mm),
            (0 * mm, size * mm),
        ], name='pad_outline')
        return sk

    part.extrude(pad, depth=depth * mm, name=name)
    return part



_BOSS_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='plate',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='pad')
def pad(sk):
    sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                 (40 * mm, 40 * mm), (0 * mm, 40 * mm)])
    return sk

part.extrude(pad, depth=8 * mm, name='Pad')
part.mounting_boss(part.named_face('Pad.top'),
                   (20 * mm, 20 * mm), 10 * mm, 5 * mm, 6 * mm,
                   fins=4, name='Boss')
"""

_SOLID_KINDS = frozenset({
    'extrude', 'cut_extrude', 'revolve', 'cut_revolve',
    'sweep', 'cut_sweep', 'loft', 'cut_loft', 'rib', 'boundary',
    'fillet', 'chamfer', 'shell', 'draft', 'thicken',
    'union', 'difference', 'intersection',
    'mounting_boss',
    'mirror', 'pattern_linear', 'pattern_circular',
    'import_step', 'import_iges',
})


def _body_geometry(part):
    """Evaluated solid volume / bbox, or feature-tree boxes if no OCC."""
    names = [f.name for f in part.features if f.kind in _SOLID_KINDS]
    volume = None
    bbox = None
    n_solids = None
    try:
        from kenforma.export.step import FeatureEvaluator

        solids = FeatureEvaluator(part).evaluate()[1]
        if solids:
            measured = _occ_measure(solids[0])
            volume = measured['volume']
            bbox = measured['bbox']
            n_solids = measured['n_solids']
    except Exception:
        boxes = []
        for feat in part.features:
            if feat.kind not in _SOLID_KINDS:
                continue
            box = part.feature_bbox_si(feat)
            if box is not None:
                boxes.append(box)
        if boxes:
            mins = tuple(min(b[0][i] for b in boxes) for i in range(3))
            maxs = tuple(max(b[1][i] for b in boxes) for i in range(3))
            bbox = mins + maxs
    return {
        'names': names,
        'volume': volume,
        'bbox': bbox,
        'n_solids': n_solids,
    }


def _snapshot(part):
    """Bodies (with volume/bbox), name map, hash, counters, features."""
    part._ensure_face_registry()
    return {
        'features': [
            (f.name, f.kind, dict(f.params or {})) for f in part.features
        ],
        'counters': dict(part._counters),
        'hash': part.geometry_hash,
        'name_map': {
            f.identifier: (f.status.value, f.created_by)
            for f in part.all_named_faces()
        },
        'bodies': _body_geometry(part),
    }


def _registry_ids(part, *, active_only=False):
    part._ensure_face_registry()
    faces = (part.named_faces() if active_only
             else part.all_named_faces())
    return {f.identifier: f.status.value for f in faces}


class TestPartMountingBoss:
    def test_it_is_a_public_part_method(self):
        assert 'mounting_boss' in _PUBLIC_PART_METHODS

    def test_it_registers_the_feature(self):
        part = _plate()
        node = part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            name='Boss',
        )
        assert node.kind == 'mounting_boss'
        assert node.name == 'Boss'
        assert node.method == 'mounting_boss'
        assert node.params['face'] == 'Pad.top'
        assert node.params['at_si'] == pytest.approx([0.020, 0.020])
        assert node.params['od_si'] == pytest.approx(0.010)
        assert node.params['id_si'] == pytest.approx(0.005)
        assert node.params['height_si'] == pytest.approx(0.006)
        assert node.params['fins'] == 4
        assert part.get_feature('Boss') is node

    def test_auto_name(self):
        part = _plate()
        node = part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
        )
        assert node.name == 'MountingBoss1'

    def test_named_faces_disclose_every_registry_entry(self):
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            name='Boss',
        )
        ids = _registry_ids(part)
        assert 'Boss.bottom' not in ids
        assert ids['Boss.top'] == 'active'
        assert ids['Boss.lateral'] == 'active'
        assert ids['Boss.bore'] == 'active'
        assert {
            'Pad.top', 'Pad.bottom',
            'Pad.side_0', 'Pad.side_1', 'Pad.side_2', 'Pad.side_3',
            'Boss.top', 'Boss.lateral', 'Boss.bore',
        } == set(ids)

    def test_fins_zero_is_stored(self):
        part = _plate()
        node = part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=0, name='Plain',
        )
        assert node.params['fins'] == 0

    def test_thin_wall_fins_start_at_the_bore(self):
        start, end, half = fin_dims_si(0.010, 0.009)
        assert start == pytest.approx(0.0045)
        assert start >= 0.0045
        assert end > start
        assert half > 0.0


class TestMountingBossRefusals:
    def test_refused_unnamed_call_leaves_state_and_auto_name(self):
        part = _plate()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 12 * mm, 6 * mm,
            )
        assert str(caught.value) == ID_NOT_SMALLER
        assert _snapshot(part) == before
        node = part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
        )
        assert node.name == 'MountingBoss1'

    def test_id_not_smaller_named_leaves_state(self):
        part = _plate()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 10 * mm, 6 * mm,
                name='Nope',
            )
        assert str(caught.value) == ID_NOT_SMALLER
        assert _snapshot(part) == before

    def test_bare_float_is_refused(self):
        part = _plate()
        before = _snapshot(part)
        with pytest.raises(TypeError, match='Quantity'):
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10.0, 5 * mm, 6 * mm, name='Nope',
            )
        assert _snapshot(part) == before

    def test_nonpositive_od(self):
        part = _plate()
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                0 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == NONPOSITIVE_OD

    def test_nonpositive_id(self):
        part = _plate()
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 0 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == NONPOSITIVE_ID

    def test_nonpositive_height(self):
        part = _plate()
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 0 * mm, name='Nope',
            )
        assert str(caught.value) == NONPOSITIVE_HEIGHT

    def test_fins_must_be_an_int(self):
        part = _plate()
        before = _snapshot(part)
        with pytest.raises(TypeError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm,
                fins=4 * mm, name='Nope',
            )
        assert str(caught.value) == FINS_NOT_INT
        assert _snapshot(part) == before

    def test_negative_fins_refused(self):
        part = _plate()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm,
                fins=-1, name='Nope',
            )
        assert str(caught.value) == FINS_NEGATIVE
        assert _snapshot(part) == before

    def test_missing_face(self):
        part = _plate()
        with pytest.raises(TypeError, match='face'):
            part.mounting_boss(
                None, (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )

    def test_off_face_is_refused_and_leaves_state(self):
        part = _plate()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (50 * mm, 50 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == BOSS_OFF_FACE.format(
            name='Nope', face='Pad.top')
        assert _snapshot(part) == before

    def test_overhanging_boss_is_refused_and_leaves_state(self):
        part = _plate()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (38 * mm, 38 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == OVERHANGING.format(
            name='Nope', face='Pad.top')
        assert _snapshot(part) == before

    def test_sub_two_percent_edge_overhang_is_refused(self):
        # OD 10 mm at (35.5, 20) on a 40 mm plate: one circular
        # segment of height 0.5 mm, ~1.87% of the disk. The old
        # 0.98 area ratio accepted that; 1e-6 of disk area refuses.
        part = _plate()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (35.5 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == OVERHANGING.format(
            name='Nope', face='Pad.top')
        assert _snapshot(part) == before

    def test_side_face_uses_the_side_outline_not_the_cap(self):
        _need()
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.mounting_boss import face_uv_frame, world_to_uv

        part = _plate()
        frame = face_uv_frame(part, 'Pad.side_0')
        host = named_face_frame(part, 'Pad.side_0')
        assert frame is not None and host is not None
        cu, cv = world_to_uv(frame, host.point)
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.side_0'),
                (cu * 1000 * mm, (cv + 0.026) * 1000 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) in (
            OVERHANGING.format(name='Nope', face='Pad.side_0'),
            BOSS_OFF_FACE.format(name='Nope', face='Pad.side_0'),
        )
        assert _snapshot(part) == before
        node = part.mounting_boss(
            part.named_face('Pad.side_0'),
            (cu * 1000 * mm, cv * 1000 * mm),
            6 * mm, 3 * mm, 4 * mm, name='SideBoss',
        )
        assert node.kind == 'mounting_boss'

    def test_unresolved_outline_is_refused_and_leaves_state(self, monkeypatch):
        _need()
        from kenforma.geometry import mounting_boss as mb

        part = _plate()
        before = _snapshot(part)
        monkeypatch.setattr(mb, 'face_outline_si', lambda *_a, **_k: None)
        monkeypatch.setattr(mb, '_occ_disk_on_face', lambda *_a, **_k: None)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == BOSS_NO_OUTLINE.format(
            name='Nope', face='Pad.top')
        assert _snapshot(part) == before

    def test_post_cut_face_uses_the_cut_outline(self):
        part = _plate()

        @part.sketch(part.offset_plane(part.XY_plane, offset=8 * mm),
                     name='bore')
        def bore(sk):
            # Small hole under the annulus, not at the boss centre.
            # Centre (20, 20) stays on Pad.top; the OD disk covers
            # this 1.5 mm hole at (22, 22).
            origin = sk.point(22 * mm, 22 * mm, name='C')
            sk.circle(origin, 1.5 * mm, name='hole')
            return sk

        part.cut_extrude(bore, depth=8 * mm, name='Hole')
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == OVERHANGING.format(
            name='Nope', face='Pad.top')
        assert _snapshot(part) == before

    def test_rectangular_notch_under_annulus_is_refused(self):
        part = _plate()

        @part.sketch(part.offset_plane(part.XY_plane, offset=8 * mm),
                     name='notch')
        def notch(sk):
            # Rectangle under the annulus, not at the boss centre.
            sk.polyline([
                (23 * mm, 18 * mm), (27 * mm, 18 * mm),
                (27 * mm, 22 * mm), (23 * mm, 22 * mm),
            ], name='slot')
            return sk

        part.cut_extrude(notch, depth=8 * mm, name='Notch')
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == OVERHANGING.format(
            name='Nope', face='Pad.top')
        assert _snapshot(part) == before

    def test_outer_boundary_notch_under_two_percent_is_refused(self):
        # 40 mm plate with a 1.5 mm bite from the +X edge at
        # y∈[19.25, 20.75], x∈[24.5, 40]. Boss OD 10 at (20, 20):
        # the disk overlaps the bite by ~0.7 mm² ≈ 0.9% of π·5².
        # A 0.98 area ratio accepted that; 1e-6 of disk area refuses.
        part = _part('notched')

        @part.sketch(part.XY_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 19.25 * mm), (24.5 * mm, 19.25 * mm),
                (24.5 * mm, 20.75 * mm), (40 * mm, 20.75 * mm),
                (40 * mm, 40 * mm), (0 * mm, 40 * mm),
            ], name='notched_outline')
            return sk

        part.extrude(pad, depth=8 * mm, name='Pad')
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == OVERHANGING.format(
            name='Nope', face='Pad.top')
        assert _snapshot(part) == before

    def test_disc_host_rim_overhang_and_tangent(self, monkeypatch):
        _need()
        from kenforma.geometry import mounting_boss as mb

        # Pin the disc-host fallback (absolute 1e-12 / 1e-9 m), not
        # the OCC area path which can swallow a 1e-6 m sliver.
        monkeypatch.setattr(mb, '_occ_disk_on_face', lambda *_a, **_k: None)
        part = _part('disc')

        @part.sketch(part.XY_plane, name='disk')
        def disk(sk):
            origin = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(origin, 10 * mm, name='od')
            return sk

        part.extrude(disk, depth=8 * mm, name='Cyl')
        face = part.named_face('Cyl.top')
        inside = part.mounting_boss(
            face, (0 * mm, 0 * mm),
            4 * mm, 2 * mm, 3 * mm, fins=0, name='In',
        )
        assert inside.kind == 'mounting_boss'
        tangent = part.mounting_boss(
            face, (8 * mm, 0 * mm),
            4 * mm, 2 * mm, 3 * mm, fins=0, name='Tan',
        )
        assert tangent.kind == 'mounting_boss'
        before = _snapshot(part)
        # Host r=10 mm, boss r=2 mm; 8.001 mm puts 1e-6 m past the rim.
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                face, (8.001 * mm, 0 * mm),
                4 * mm, 2 * mm, 3 * mm, fins=0, name='Nope',
            )
        assert str(caught.value) == OVERHANGING.format(
            name='Nope', face='Cyl.top')
        assert _snapshot(part) == before

    def test_disk_none_is_refused_and_leaves_state(self, monkeypatch):
        _need()
        from kenforma.geometry import mounting_boss as mb

        part = _plate()
        try:
            if part.named_face('Pad.top').occ_face() is None:
                pytest.skip('pythonocc-core required')
        except Exception:
            pytest.skip('pythonocc-core required')
        before = _snapshot(part)
        monkeypatch.setattr(mb, '_make_disk_face_mm', lambda *_a, **_k: None)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == OVERHANGING.format(
            name='Nope', face='Pad.top')
        assert _snapshot(part) == before

    def test_containment_occ_error_is_refused_and_leaves_state(
            self, monkeypatch):
        _need()
        from kenforma.geometry import mounting_boss as mb

        part = _plate()
        try:
            if part.named_face('Pad.top').occ_face() is None:
                pytest.skip('pythonocc-core required')
        except Exception:
            pytest.skip('pythonocc-core required')
        before = _snapshot(part)

        def _boom(*_a, **_k):
            raise RuntimeError('OCC containment failed')

        monkeypatch.setattr(mb, '_make_disk_face_mm', _boom)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Pad.top'),
                (20 * mm, 20 * mm),
                10 * mm, 5 * mm, 6 * mm, name='Nope',
            )
        assert str(caught.value) == OVERHANGING.format(
            name='Nope', face='Pad.top')
        assert _snapshot(part) == before

    def test_non_planar_face_is_refused_and_leaves_state(self):
        part = _part('cyl')

        @part.sketch(part.XY_plane, name='disk')
        def disk(sk):
            origin = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(origin, 10 * mm, name='od')
            return sk

        part.extrude(disk, depth=8 * mm, name='Cyl')
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.mounting_boss(
                part.named_face('Cyl.lateral'),
                (0 * mm, 0 * mm),
                4 * mm, 2 * mm, 3 * mm, name='Nope',
            )
        from kenforma.geometry.mounting_boss import NOT_PLANAR
        assert str(caught.value) == NOT_PLANAR.format(
            name='Nope', face='Cyl.lateral')
        assert _snapshot(part) == before

    def test_null_fins_are_reported(self):
        _need()
        from kenforma.geometry import mounting_boss as mb
        from kenforma.geometry.mounting_boss import check_fin_geometry

        real = mb.fin_dims_si

        def _null(od_si, id_si):
            return (1.0, 1.0, 0.0)

        mb.fin_dims_si = _null
        try:
            with pytest.raises(ValueError) as caught:
                check_fin_geometry(0.010, 0.005, 4)
            assert str(caught.value) == NULL_FINS
        finally:
            mb.fin_dims_si = real

    def test_no_occ_refusal(self, monkeypatch):
        import builtins
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == 'OCC.Core.BRepPrimAPI' or name.startswith('OCC.'):
                raise ImportError('no occ in this test')
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, '__import__', fake_import)
        with pytest.raises(MountingBossBuildError) as caught:
            require_boss_occ()
        assert str(caught.value) == BOSS_NO_OCC


class TestMountingBossSaveLoad:
    def test_boss_pickle_round_trip_keeps_params(self):
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=4, name='Boss',
        )
        loaded = pickle.loads(pickle.dumps(part))
        node = loaded.get_feature('Boss')
        assert node.kind == 'mounting_boss'
        assert node.params['face'] == 'Pad.top'
        assert node.params['fins'] == 4
        assert node.method == 'mounting_boss'
        assert loaded.geometry_hash == part.geometry_hash

    def test_boss_rebuild_and_compare(self, tmp_path):
        _need()
        from kenforma.geometry.hashing import part_geometry_hash
        from kenforma.units import execute_kenforma_source

        path = tmp_path / 'boss.kenforma'
        path.write_text(_BOSS_SOURCE, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))
        part = first['part']
        node = part.get_feature('Boss')
        assert node.kind == 'mounting_boss'
        again = execute_kenforma_source(path.read_text(encoding='utf-8'))
        node2 = again['part'].get_feature('Boss')
        assert node2.kind == node.kind
        assert dict(node2.params) == dict(node.params)
        assert part_geometry_hash(again['part']) == part_geometry_hash(part)
        assert _registry_ids(again['part']) == _registry_ids(part)
        assert _snapshot(again['part'])['hash'] == _snapshot(part)['hash']

    def test_to_dict_is_json_serialisable_and_carries_the_boss(self):
        import json

        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm, fins=4, name='Boss',
        )
        dumped = part.to_dict()
        loaded = json.loads(json.dumps(dumped))
        assert loaded == dumped
        boss = next(f for f in loaded['features'] if f['kind'] == 'mounting_boss')
        assert boss['name'] == 'Boss'
        assert boss['params']['face'] == 'Pad.top'
        assert boss['params']['at_si'] == '[0.02, 0.02]'
        assert boss['params']['od_si'] == '0.01'
        assert boss['params']['id_si'] == '0.005'
        assert boss['params']['height_si'] == '0.006'
        assert boss['params']['fins'] == '4'

    def test_boss_dump_needs_reader_generation_2(self):
        from kenforma.part import PART_READER_SKETCH3D

        plain = _plate()
        assert 'min_reader' not in plain.to_dict()
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm, name='Boss',
        )
        assert part.to_dict()['min_reader'] == PART_READER_SKETCH3D == 2

    def test_param_edits_move_the_geometry_hash(self):
        from kenforma.geometry.hashing import part_geometry_hash

        base = _plate()
        base.mounting_boss(
            base.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm, fins=4, name='Boss',
        )
        digest = part_geometry_hash(base)
        moved = _plate()
        moved.mounting_boss(
            moved.named_face('Pad.top'),
            (21 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm, fins=4, name='Boss',
        )
        assert part_geometry_hash(moved) != digest
        plain = _plate()
        plain.mounting_boss(
            plain.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm, fins=0, name='Boss',
        )
        assert part_geometry_hash(plain) != digest


class TestMountingBossShippedKind:
    def test_kind_is_shipped_and_built(self):
        from kenforma.features import get_feature
        from kenforma.geometry import mounting_boss
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        from kenforma.geometry.format_spec import (
            SHIPPED_FEATURE_KINDS, is_shipped_feature_kind,
            step_export_source,
        )

        assert is_shipped_feature_kind('mounting_boss')
        assert 'mounting_boss' in SHIPPED_FEATURE_KINDS
        assert 'mounting_boss' not in UNBUILT_FEATURE_KINDS
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('mounting_boss').occ_eval == 'kenforma.features.mounting_boss:eval_mounting_boss'
        assert hasattr(mounting_boss, 'build_mounting_boss_solid')



def _occ_solid(part):
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    solids = evaluator.evaluate()[1]
    assert solids, evaluator.warnings
    return solids[0], evaluator.warnings


def _occ_measure(solid):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    box = Bnd_Box()
    brepbndlib.Add(solid, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    centre = props.CentreOfMass()
    explorer = TopExp_Explorer(solid, TopAbs_SOLID)
    n_solids = 0
    while explorer.More():
        n_solids += 1
        explorer.Next()
    return {
        'volume': props.Mass(),
        'valid': BRepCheck_Analyzer(solid).IsValid(),
        'centroid': (centre.X(), centre.Y(), centre.Z()),
        'bbox': (xmin, ymin, zmin, xmax, ymax, zmax),
        'n_solids': n_solids,
    }


def _point_in_solid(shape, point) -> bool:
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt

    solids = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        solids.append(topods.Solid(explorer.Current()))
        explorer.Next()
    pnt = gp_Pnt(float(point[0]), float(point[1]), float(point[2]))
    for target in solids or (shape,):
        clf = BRepClass3d_SolidClassifier(target)
        clf.Perform(pnt, 1e-7)
        if clf.State() in (TopAbs_IN, TopAbs_ON):
            return True
    return False


@pytest.mark.occ
class TestMountingBossSolid:
    def test_annulus_adds_the_predicted_volume_and_sits_at_at(self):
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=0, name='Boss',
        )
        solid, warnings = _occ_solid(part)
        measured = _occ_measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        plate = 40.0 * 40.0 * 8.0
        boss = boss_volume_si(0.010, 0.005, 0.006) * 1e9
        assert measured['volume'] == pytest.approx(plate + boss, rel=1e-3)
        xmin, ymin, zmin, xmax, ymax, zmax = measured['bbox']
        assert xmin == pytest.approx(0.0, abs=0.2)
        assert ymin == pytest.approx(0.0, abs=0.2)
        assert zmin == pytest.approx(0.0, abs=0.2)
        assert xmax == pytest.approx(40.0, abs=0.2)
        assert ymax == pytest.approx(40.0, abs=0.2)
        assert zmax == pytest.approx(14.0, abs=0.2)
        cx, cy, cz = measured['centroid']
        # Plate (20, 20, 4) plus a boss centred on (20, 20, 11).
        assert cx == pytest.approx(20.0, abs=0.2)
        assert cy == pytest.approx(20.0, abs=0.2)
        assert 4.0 < cz < 6.0
        assert not any('mounting_boss' in w.lower() and 'skip' in w.lower()
                       for w in warnings)

    def test_fins_add_volume(self):
        plain = _plate()
        plain.mounting_boss(
            plain.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=0, name='Plain',
        )
        finned = _plate()
        finned.mounting_boss(
            finned.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=4, name='Finned',
        )
        vol_p = _occ_measure(_occ_solid(plain)[0])
        vol_f = _occ_measure(_occ_solid(finned)[0])
        assert vol_p['valid'] and vol_f['valid']
        assert vol_p['n_solids'] == vol_f['n_solids'] == 1
        # Closed-form protruding fin: radial reach past OD is
        # 0.5·od = 5 mm, width = wall = 2.5 mm, height = 6 mm.
        # The overlap inside the annulus is fused away.
        fin_added = 4.0 * 5.0 * 2.5 * 6.0
        assert (vol_f['volume'] - vol_p['volume']) == pytest.approx(
            fin_added, abs=5.0)

    def test_thin_wall_fins_do_not_enter_the_bore(self):
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 9 * mm, 6 * mm,
            fins=4, name='Thin',
        )
        solid, _warnings = _occ_solid(part)
        measured = _occ_measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        plate = 40.0 * 40.0 * 8.0
        annulus = boss_volume_si(0.010, 0.009, 0.006) * 1e9
        # Fins start at the bore, so they add volume; they must not
        # consume the hole (volume would then drop toward the plate).
        assert measured['volume'] > plate + annulus + 0.5
        # Bore stays clear: centre and a point just under r_id.
        assert not _point_in_solid(solid, (20.0, 20.0, 11.0))
        assert not _point_in_solid(solid, (20.0 + 4.4, 20.0, 11.0))
        assert _point_in_solid(solid, (20.0 + 4.7, 20.0, 11.0))

    def test_rebuild_and_compare_occ_geometry(self, tmp_path):
        _need()
        from kenforma.units import execute_kenforma_source

        path = tmp_path / 'boss.kenforma'
        path.write_text(_BOSS_SOURCE, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))
        again = execute_kenforma_source(path.read_text(encoding='utf-8'))
        a = _occ_measure(_occ_solid(first['part'])[0])
        b = _occ_measure(_occ_solid(again['part'])[0])
        assert a['valid'] and b['valid']
        assert a['n_solids'] == b['n_solids'] == 1
        assert a['volume'] == pytest.approx(b['volume'], rel=1e-9)
        assert a['centroid'] == pytest.approx(b['centroid'], abs=1e-6)
        assert a['bbox'] == pytest.approx(b['bbox'], abs=1e-6)

    def test_boss_on_a_vertical_face_grows_outward(self):
        part = _part('wall')

        @part.sketch(part.XZ_plane, name='pad')
        def pad(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 20 * mm), (0 * mm, 20 * mm),
            ], name='pad_outline')
            return sk

        part.extrude(pad, depth=40 * mm, name='Pad')
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 10 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=0, name='Boss',
        )
        solid, _warnings = _occ_solid(part)
        measured = _occ_measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        xmin, ymin, zmin, xmax, ymax, zmax = measured['bbox']
        # Extrude along +Y; Pad.top is y=40. Outward boss → ymax≈46.
        assert ymax == pytest.approx(46.0, abs=0.3)
        assert ymin == pytest.approx(0.0, abs=0.3)
        cx, cy, cz = measured['centroid']
        assert cy > 20.0
        # Authoring UV at=(20, 10) mm on the XZ face → world x=20, z=10.
        assert cx == pytest.approx(20.0, abs=0.3)
        assert cz == pytest.approx(10.0, abs=0.3)

    def test_boss_on_a_tilted_face_grows_outward(self):
        _need()
        import math

        from kenforma.geometry.mounting_boss import (
            face_uv_frame, resolve_boss_frame, world_to_uv,
        )

        part = _part('wedge')

        @part.sketch(part.YZ_plane, name='wedge')
        def wedge(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm), (0 * mm, 20 * mm),
            ], name='wedge_outline')
            return sk

        part.extrude(wedge, depth=40 * mm, name='Wedge')
        face_id = 'Wedge.side_1'
        frame = face_uv_frame(part, face_id)
        assert frame is not None
        # Midpoint of the hypotenuse in world millimetres.
        foot_mm = (20.0, 20.0, 10.0)
        at_u, at_v = world_to_uv(
            frame, (foot_mm[0] * 0.001, foot_mm[1] * 0.001, foot_mm[2] * 0.001))
        part.mounting_boss(
            part.named_face(face_id),
            (at_u * 1000 * mm, at_v * 1000 * mm),
            6 * mm, 3 * mm, 4 * mm,
            fins=0, name='Boss',
        )
        placed = resolve_boss_frame(part, face_id, (at_u, at_v))
        assert placed is not None
        origin, ax_x, _ax_y, normal = placed
        assert origin[0] * 1000.0 == pytest.approx(foot_mm[0], abs=0.3)
        assert origin[1] * 1000.0 == pytest.approx(foot_mm[1], abs=0.3)
        assert origin[2] * 1000.0 == pytest.approx(foot_mm[2], abs=0.3)
        # Outward normal of the YZ hypotenuse (0,0)–(40,0)–(0,20).
        expected_n = (0.0, 1.0 / math.sqrt(5.0), 2.0 / math.sqrt(5.0))
        assert normal[0] == pytest.approx(expected_n[0], abs=1e-6)
        assert normal[1] == pytest.approx(expected_n[1], abs=1e-6)
        assert normal[2] == pytest.approx(expected_n[2], abs=1e-6)
        solid, _warnings = _occ_solid(part)
        measured = _occ_measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        height = 4.0
        # Mid-wall of the annulus (id=3, od=6), not the bore axis.
        wall = 2.25

        def _mm(along, radial=wall):
            return (
                origin[0] * 1000.0 + normal[0] * along + ax_x[0] * radial,
                origin[1] * 1000.0 + normal[1] * along + ax_x[1] * radial,
                origin[2] * 1000.0 + normal[2] * along + ax_x[2] * radial,
            )

        assert _point_in_solid(solid, _mm(height * 0.5))
        assert _point_in_solid(solid, _mm(height - 0.2))
        assert not _point_in_solid(solid, _mm(height + 2.0))


    def test_build_refuses_a_boss_left_detached_from_the_host(
            self, monkeypatch):
        """A boss that would float free (call-time check bypassed, as a
        later host edit could) is a build refusal, not a second solid."""
        _need()
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry import mounting_boss as mb

        monkeypatch.setattr(mb, 'check_boss_on_face', lambda *a, **k: None)
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (200 * mm, 200 * mm),
            10 * mm, 5 * mm, 6 * mm, fins=0, name='Far',
        )
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert str(caught.value) == mb.DISJOINT.format(name='Far', n=2)


class TestMountingBossStepExport:
    def test_step_export_of_a_boss(self, tmp_path):
        from kenforma.export import export_step

        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=4, name='Boss',
        )
        written = export_step(part, str(tmp_path / 'boss.step'))
        assert written.success, written.errors
        solid, _warnings = _occ_solid(part)
        measured = _occ_measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        ids = _registry_ids(part)
        assert 'Boss.bottom' not in ids
        assert ids['Boss.top'] == 'active'
        assert ids['Boss.lateral'] == 'active'
        assert ids['Boss.bore'] == 'active'


class TestMountingBossFollowUp:
    """#4194 follow-ups that stay off the vent write set (l39_203)."""

    def test_string_od_si_is_refused_with_a_named_code(self):
        def _code(od, ident, height):
            try:
                check_diameters('Boss', od, ident, height)
            except Exception as exc:  # ValueError on the fix, TypeError on main
                return type(exc), str(exc)
            return None, None

        typ, msg = _code('0.01', 0.005, 0.006)
        assert typ is ValueError and msg == OD_NOT_NUMBER, (typ, msg)
        typ, msg = _code(0.010, '0.005', 0.006)
        assert typ is ValueError and msg == ID_NOT_NUMBER, (typ, msg)
        typ, msg = _code(0.010, 0.005, '0.006')
        assert typ is ValueError and msg == HEIGHT_NOT_NUMBER, (typ, msg)
        check_diameters('Boss', 0.010, 0.005, 0.006)

    def test_string_fins_are_refused_with_the_named_code(self):
        with pytest.raises(TypeError) as caught:
            check_fins('4')
        assert str(caught.value) == FINS_NOT_INT
        with pytest.raises(TypeError) as caught:
            check_fins(4.0)
        assert str(caught.value) == FINS_NOT_INT
        assert check_fins(4) == 4

    def test_evaluate_refuses_a_string_od_loudly(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.step import FeatureEvaluator

        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=4, name='Boss',
        )
        part.get_feature('Boss').params['od_si'] = '0.01'
        try:
            FeatureEvaluator(part).evaluate()
            raised = None
        except Exception as exc:
            raised = exc
        assert isinstance(raised, FeatureBuildError), raised
        assert OD_NOT_NUMBER in str(raised)

    def test_evaluate_refuses_string_fins_loudly(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.step import FeatureEvaluator

        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=4, name='Boss',
        )
        part.get_feature('Boss').params['fins'] = '4'
        try:
            FeatureEvaluator(part).evaluate()
            raised = None
        except Exception as exc:
            raised = exc
        assert isinstance(raised, FeatureBuildError), raised
        assert FINS_NOT_INT in str(raised)

    def test_boss_on_pad_bottom_grows_outward(self):
        # N1 / Kernel M4 and M5: a reversed host must be official.
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.bottom'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=4, name='Boss',
        )
        solid, warnings = _occ_solid(part)
        measured = _occ_measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        xmin, ymin, zmin, xmax, ymax, zmax = measured['bbox']
        assert zmin == pytest.approx(-6.0, abs=0.2)
        assert zmax == pytest.approx(8.0, abs=0.2)
        ids = _registry_ids(part)
        assert 'Boss.top' in ids
        assert 'Boss.lateral' in ids
        assert 'Boss.bore' in ids
        assert 'Boss.bottom' not in ids
        # A wall point below the plate is in; the same XY above the
        # plate is not. (The bore axis at (20, 20) is hollow.)
        assert _point_in_solid(solid, (23.5, 20.0, -3.0))
        assert not _point_in_solid(solid, (23.5, 20.0, 11.0))
        assert not any('skip' in w.lower() for w in warnings)

    def test_fin_zero_sits_on_the_authoring_u_axis(self):
        # K2: fin 0 is at angle 0 along +U (the creating-sketch X of Pad).
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=4, name='Boss',
        )
        solid, _warnings = _occ_solid(part)
        # Radial mid-fin at r = 8 mm, mid-height z = 11 mm.
        assert _point_in_solid(solid, (28.0, 20.0, 11.0))
        assert _point_in_solid(solid, (12.0, 20.0, 11.0))
        assert _point_in_solid(solid, (20.0, 28.0, 11.0))
        # 45° between fins, same radius: outside the solid.
        import math
        x = 20.0 + 8.0 * math.cos(math.pi / 4.0)
        y = 20.0 + 8.0 * math.sin(math.pi / 4.0)
        assert not _point_in_solid(solid, (x, y, 11.0))

    def test_mounting_boss_has_no_draft_or_fillet_parameter(self):
        # N4: draft and fillet are not in the specified API.
        import inspect
        names = inspect.signature(Part.mounting_boss).parameters
        assert 'draft' not in names
        assert 'fillet' not in names
        assert 'fins' in names

    def test_unexpected_cylinder_error_is_loud(self, monkeypatch):
        # K4: an unexpected non-OCC exception at the cylinder site
        # must stay loud, not warn-and-skip the boss.
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.step import FeatureEvaluator

        def _boom(*_args, **_kwargs):
            raise AttributeError('x')

        monkeypatch.setattr(_FEATURE_MODULE, '_make_cylinder', _boom)
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=4, name='Boss',
        )
        ev = FeatureEvaluator(part)
        try:
            ev.evaluate()
            raised = None
        except Exception as exc:
            raised = exc
        assert isinstance(raised, FeatureBuildError), (raised, ev.warnings)
        assert 'cylinder failed' in str(raised)
        assert 'AttributeError' in str(raised)
        assert not any('skip' in w.lower() for w in ev.warnings)

    def test_unexpected_fin_error_is_loud(self, monkeypatch):
        # K4: same rule at the fin site.
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.step import FeatureEvaluator

        def _boom(*_args, **_kwargs):
            raise AttributeError('x')

        monkeypatch.setattr(_FEATURE_MODULE, '_make_fin', _boom)
        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=4, name='Boss',
        )
        ev = FeatureEvaluator(part)
        try:
            ev.evaluate()
            raised = None
        except Exception as exc:
            raised = exc
        assert isinstance(raised, FeatureBuildError), (raised, ev.warnings)
        assert 'fin 0 failed' in str(raised)
        assert 'AttributeError' in str(raised)
        assert not any('skip' in w.lower() for w in ev.warnings)

    def test_three_fins_fin_zero_sits_on_the_authoring_u_axis(self):
        # K5: four fins are symmetric under a 90° or 180° turn, so
        # the K2 pin cannot see a phase slip. Three fins put fin 0
        # on +U and leave 180° empty.
        import math

        part = _plate()
        part.mounting_boss(
            part.named_face('Pad.top'),
            (20 * mm, 20 * mm),
            10 * mm, 5 * mm, 6 * mm,
            fins=3, name='Boss',
        )
        solid, _warnings = _occ_solid(part)
        # Radial mid-fin at r = 8 mm, mid-height z = 11 mm.
        assert _point_in_solid(solid, (28.0, 20.0, 11.0))
        assert not _point_in_solid(solid, (12.0, 20.0, 11.0))
        for angle in (2.0 * math.pi / 3.0, 4.0 * math.pi / 3.0):
            x = 20.0 + 8.0 * math.cos(angle)
            y = 20.0 + 8.0 * math.sin(angle)
            assert _point_in_solid(solid, (x, y, 11.0)), angle
        for angle in (math.pi / 3.0, math.pi, 5.0 * math.pi / 3.0):
            x = 20.0 + 8.0 * math.cos(angle)
            y = 20.0 + 8.0 * math.sin(angle)
            assert not _point_in_solid(solid, (x, y, 11.0)), angle

    def test_bool_and_non_plain_numbers_are_refused_with_named_codes(self):
        # K6: bool, numpy scalars, Decimal and Fraction are not
        # Python int/float, so they keep the *_NOT_NUMBER codes.
        # Accepting numbers.Real is out of scope (a behaviour
        # question on #4202's type gate).
        def _code(od, ident, height):
            try:
                check_diameters('Boss', od, ident, height)
            except Exception as exc:
                return type(exc), str(exc)
            return None, None

        typ, msg = _code(True, 0.005, 0.006)
        assert typ is ValueError and msg == OD_NOT_NUMBER, (typ, msg)
        typ, msg = _code(0.010, False, 0.006)
        assert typ is ValueError and msg == ID_NOT_NUMBER, (typ, msg)
        typ, msg = _code(0.010, 0.005, True)
        assert typ is ValueError and msg == HEIGHT_NOT_NUMBER, (typ, msg)
        typ, msg = _code(None, 0.005, 0.006)
        assert typ is ValueError and msg == OD_NOT_NUMBER, (typ, msg)
        numpy = pytest.importorskip('numpy')
        typ, msg = _code(numpy.float64(0.01), 0.005, 0.006)
        assert typ is ValueError and msg == OD_NOT_NUMBER, (typ, msg)
        typ, msg = _code(0.010, numpy.int64(1), 0.006)
        assert typ is ValueError and msg == ID_NOT_NUMBER, (typ, msg)
        from decimal import Decimal
        from fractions import Fraction
        typ, msg = _code(Decimal('0.01'), 0.005, 0.006)
        assert typ is ValueError and msg == OD_NOT_NUMBER, (typ, msg)
        typ, msg = _code(Fraction(1, 100), 0.005, 0.006)
        assert typ is ValueError and msg == OD_NOT_NUMBER, (typ, msg)
        check_diameters('Boss', 0.010, 0.005, 0.006)

    def test_inf_and_nan_are_refused_as_nonpositive(self):
        # K6: inf and nan stay on the NONPOSITIVE_* path (unpinned
        # on main and on #4202).
        import math

        def _code(od, ident, height):
            try:
                check_diameters('Boss', od, ident, height)
            except Exception as exc:
                return type(exc), str(exc)
            return None, None

        typ, msg = _code(math.inf, 0.005, 0.006)
        assert typ is ValueError and msg == NONPOSITIVE_OD, (typ, msg)
        typ, msg = _code(math.nan, 0.005, 0.006)
        assert typ is ValueError and msg == NONPOSITIVE_OD, (typ, msg)
        typ, msg = _code(0.010, -math.inf, 0.006)
        assert typ is ValueError and msg == NONPOSITIVE_ID, (typ, msg)
        typ, msg = _code(0.010, 0.005, math.nan)
        assert typ is ValueError and msg == NONPOSITIVE_HEIGHT, (typ, msg)
