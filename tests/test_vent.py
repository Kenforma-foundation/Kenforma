"""
tests/test_vent.py
==================
``Part.vent`` — a framed grille cut through a closed sketch. Re-cut on
main from the reviewed vent logic of #3663 (``4820352b``); it reuses the
mounting-boss module, so it lands after the mounting-boss PR.

Authoring refusals (slats that fill the opening, bare floats, a vent
fully or partly off the face, a pinch-closed concave outline) are pure
Python and leave the part unchanged, including auto-name counters, the
name map, the hash, bodies, and the feature list. Re-executing the same
source rebuilds the same geometry. OCC solids are a valid B-rep with the
predicted removed volume. Every pin fails on main (no ``Part.vent``).
"""

from __future__ import annotations

import pickle

import pytest

try:
    import kenforma.geometry.vent as _FEATURE_MODULE
    from kenforma.geometry.vent import (
        BOUNDARY_TOO_WIDE,
        COUNT_NEGATIVE,
        COUNT_NOT_INT,
        EMPTY_CUT,
        NO_OCC as VENT_NO_OCC,
        NONPOSITIVE_BOUNDARY,
        NONPOSITIVE_DEPTH,
        OFF_FACE as VENT_OFF_FACE,
        PARTLY_OFF,
        SLATS_FILL,
        VentBuildError,
        clip_rect_to_profile,
        hole_volume_si,
        inset_aabb,
        inset_profile,
        require_occ as require_vent_occ,
        sketch_aabb_si,
        sketch_profile_si,
        _inset_polygon,
    )
except ImportError:  # a tree without the feature: every test fails, none errors
    _FEATURE_MODULE = None

    def _missing_fn(*_args, **_kwargs):
        raise AssertionError('kenforma.geometry.vent is missing on this tree')

    BOUNDARY_TOO_WIDE = 'missing: BOUNDARY_TOO_WIDE'
    COUNT_NEGATIVE = 'missing: COUNT_NEGATIVE'
    COUNT_NOT_INT = 'missing: COUNT_NOT_INT'
    EMPTY_CUT = 'missing: EMPTY_CUT'
    VENT_NO_OCC = 'missing: NO_OCC'
    NONPOSITIVE_BOUNDARY = 'missing: NONPOSITIVE_BOUNDARY'
    NONPOSITIVE_DEPTH = 'missing: NONPOSITIVE_DEPTH'
    VENT_OFF_FACE = 'missing: OFF_FACE'
    PARTLY_OFF = 'missing: PARTLY_OFF'
    SLATS_FILL = 'missing: SLATS_FILL'
    VentBuildError = type('VentBuildError', (Exception,), {})
    clip_rect_to_profile = _missing_fn
    hole_volume_si = _missing_fn
    inset_aabb = _missing_fn
    inset_profile = _missing_fn
    require_vent_occ = _missing_fn
    sketch_aabb_si = _missing_fn
    sketch_profile_si = _missing_fn
    _inset_polygon = _missing_fn
try:
    from kenforma.geometry.vent import COLLINEAR_VERTEX, CollinearVertex
except ImportError:
    COLLINEAR_VERTEX = 'missing: COLLINEAR_VERTEX'
    CollinearVertex = type('CollinearVertex', (Exception,), {})
from kenforma.part import Material, Part, _PUBLIC_PART_METHODS
from kenforma.units import UnitSystem, degree, mm


def _need():
    """Fail (not error) on a tree that lacks ``Part.vent``."""
    assert _FEATURE_MODULE is not None and hasattr(Part, 'vent'), (
        'Part.vent is missing on this tree')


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


def _vent_outline(part, name='grille', *, x0=5.0, y0=5.0, size=30.0,
                  plane=None, points=None):
    if plane is None:
        plane = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(plane, name=name)
    def outline(sk):
        if points is None:
            sk.polyline([
                (x0 * mm, y0 * mm),
                ((x0 + size) * mm, y0 * mm),
                ((x0 + size) * mm, (y0 + size) * mm),
                (x0 * mm, (y0 + size) * mm),
            ], name=f'{name}_outline')
        else:
            sk.polyline([
                (x * mm, y * mm) for x, y in points
            ], name=f'{name}_outline')
        return sk
    return outline


_VENT_SOURCE = """\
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
top = part.offset_plane(part.XY_plane, offset=8 * mm)

@part.sketch(top, name='grille')
def grille(sk):
    sk.polyline([(5 * mm, 5 * mm), (35 * mm, 5 * mm),
                 (35 * mm, 35 * mm), (5 * mm, 35 * mm)])
    return sk

part.vent(grille, 2 * mm, 2, 2, 8 * mm, name='Grill')
"""

_SOLID_KINDS = frozenset({
    'extrude', 'cut_extrude', 'revolve', 'cut_revolve',
    'sweep', 'cut_sweep', 'loft', 'cut_loft', 'rib', 'boundary',
    'fillet', 'chamfer', 'shell', 'draft', 'thicken',
    'union', 'difference', 'intersection',
    'mounting_boss', 'vent',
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


class TestPartVent:
    def test_it_is_a_public_part_method(self):
        assert 'vent' in _PUBLIC_PART_METHODS

    def test_it_registers_the_feature(self):
        part = _plate()
        outline = _vent_outline(part)
        node = part.vent(outline, 2 * mm, 2, 2, 8 * mm, name='Grill')
        assert node.kind == 'vent'
        assert node.name == 'Grill'
        assert node.method == 'vent'
        assert node.params['sketch'] == 'grille'
        assert node.params['boundary_si'] == pytest.approx(0.002)
        assert node.params['ribs'] == 2
        assert node.params['spars'] == 2
        assert node.params['depth_si'] == pytest.approx(0.008)
        assert part.get_feature('Grill') is node

    def test_auto_name(self):
        part = _plate()
        outline = _vent_outline(part)
        node = part.vent(outline, 2 * mm, 2, 2, 8 * mm)
        assert node.name == 'Vent1'

    def test_named_faces_disclose_every_registry_entry(self):
        part = _plate()
        outline = _vent_outline(part)
        part.vent(outline, 2 * mm, 2, 2, 8 * mm, name='Grill')
        ids = _registry_ids(part)
        assert 'Grill.bottom' not in ids
        assert ids['Grill.wall'] == 'active'
        assert {
            'Pad.top', 'Pad.bottom',
            'Pad.side_0', 'Pad.side_1', 'Pad.side_2', 'Pad.side_3',
            'Grill.wall',
        } == set(ids)

    def test_clip_dedups_near_coincident_vertices(self):
        import math

        cx, cy, radius = 0.020, 0.020, 0.010
        disc = ('disc', (cx, cy, radius))
        # Square that touches the circle at the axis intercepts — the
        # 0×0 hole of a r=12 / b=2 circle (inset r=10, inner AABB).
        rect = (cx - radius, cy - radius, cx + radius, cy + radius)
        poly = clip_rect_to_profile(rect, disc)
        assert len(poly) >= 3
        edges = [
            math.hypot(poly[i][0] - poly[(i + 1) % len(poly)][0],
                       poly[i][1] - poly[(i + 1) % len(poly)][1])
            for i in range(len(poly))
        ]
        assert min(edges) > 1e-12

    def test_pinch_closed_concave_inset_is_empty(self):
        # Hourglass: 2 mm waist. A 2 mm inset closes the neck.
        ring = [
            (0.0, 0.0), (0.020, 0.0), (0.011, 0.010),
            (0.020, 0.020), (0.0, 0.020), (0.009, 0.010),
        ]
        assert inset_profile(('polygon', ring), 0.002) is None

    def test_chevron_inset_is_empty(self):
        # Arrowhead (0,0),(15,20),(30,0),(15,25) mm, shifted 5 mm onto
        # the plate. A 2 mm or 3 mm inset collapses into the frame
        # (Kernel Review C B1).
        ring = [
            (0.005, 0.005), (0.020, 0.025),
            (0.035, 0.005), (0.020, 0.030),
        ]
        assert inset_profile(('polygon', ring), 0.002) is None
        assert inset_profile(('polygon', ring), 0.003) is None

    def test_dumbbell_neck_inset_is_empty(self):
        # Two 10 mm squares joined by a 3 mm neck. A 2 mm inset
        # pinches the neck (Kernel Review C B1).
        ring = [
            (0.005, 0.005), (0.015, 0.005), (0.015, 0.0085),
            (0.025, 0.0085), (0.025, 0.005), (0.035, 0.005),
            (0.035, 0.015), (0.025, 0.015), (0.025, 0.0115),
            (0.015, 0.0115), (0.015, 0.015), (0.005, 0.015),
        ]
        assert inset_profile(('polygon', ring), 0.002) is None

    def test_clip_of_a_disjoint_rect_is_empty(self):
        disc = ('disc', (0.020, 0.020, 0.010))
        assert clip_rect_to_profile((0.0, 0.0, 0.001, 0.001), disc) == []

    def test_all_holes_clipped_away_is_degenerate(self):
        _need()
        from kenforma.geometry.vent import DEGENERATE, check_grille

        inner = (0.0, 0.0, 0.010, 0.010)
        profile = ('disc', (1.0, 1.0, 0.001))
        with pytest.raises(ValueError) as caught:
            check_grille('Nope', inner, 0, 0, 0.002, profile=profile)
        assert str(caught.value) == DEGENERATE.format(name='Nope')


class TestVentRefusals:
    def test_refused_unnamed_call_leaves_state_and_auto_name(self):
        part = _plate()
        outline = _vent_outline(part, size=10.0)
        outline()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 6 * mm, 2, 2, 8 * mm)
        assert str(caught.value) == BOUNDARY_TOO_WIDE.format(name='Vent1')
        assert _snapshot(part) == before
        good = _vent_outline(part, name='wide', size=30.0)
        node = part.vent(good, 2 * mm, 2, 2, 8 * mm)
        assert node.name == 'Vent1'

    def test_slats_that_fill_the_opening(self):
        part = _plate()
        outline = _vent_outline(part, size=20.0)
        outline()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 4 * mm, 4, 0, 8 * mm, name='Nope')
        assert str(caught.value) == SLATS_FILL.format(name='Nope', arg='ribs')
        assert _snapshot(part) == before

    def test_bare_float_boundary_is_refused(self):
        part = _plate()
        outline = _vent_outline(part)
        before = _snapshot(part)
        with pytest.raises(TypeError, match='Quantity'):
            part.vent(outline, 2.0, 2, 2, 8 * mm, name='Nope')
        assert _snapshot(part) == before

    def test_ribs_must_be_an_int(self):
        part = _plate()
        outline = _vent_outline(part)
        before = _snapshot(part)
        with pytest.raises(TypeError) as caught:
            part.vent(outline, 2 * mm, 2 * mm, 2, 8 * mm, name='Nope')
        assert str(caught.value) == COUNT_NOT_INT.format(arg='ribs')
        assert _snapshot(part) == before

    def test_negative_spars_refused(self):
        part = _plate()
        outline = _vent_outline(part)
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 2, -1, 8 * mm, name='Nope')
        assert str(caught.value) == COUNT_NEGATIVE.format(arg='spars')
        assert _snapshot(part) == before

    def test_nonpositive_boundary(self):
        part = _plate()
        outline = _vent_outline(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 0 * mm, 2, 2, 8 * mm, name='Nope')
        assert str(caught.value) == NONPOSITIVE_BOUNDARY

    def test_nonpositive_depth(self):
        part = _plate()
        outline = _vent_outline(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 2, 2, 0 * mm, name='Nope')
        assert str(caught.value) == NONPOSITIVE_DEPTH

    def test_fully_off_face_is_refused_and_leaves_state(self):
        part = _plate()
        outline = _vent_outline(part, x0=50.0, y0=50.0, size=20.0)
        outline()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 1, 1, 8 * mm, name='Nope')
        assert str(caught.value) == VENT_OFF_FACE.format(name='Nope')
        assert _snapshot(part) == before

    def test_pinch_closed_concave_vent_is_refused_and_leaves_state(self):
        part = _plate()
        outline = _vent_outline(part, name='hour', points=[
            (5.0, 5.0), (25.0, 5.0), (16.0, 15.0),
            (25.0, 25.0), (5.0, 25.0), (14.0, 15.0),
        ])
        outline()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 0, 0, 8 * mm, name='Nope')
        assert str(caught.value) == BOUNDARY_TOO_WIDE.format(name='Nope')
        assert _snapshot(part) == before

    def test_chevron_vent_is_refused_and_leaves_state(self):
        chevron = [
            (5.0, 5.0), (20.0, 25.0), (35.0, 5.0), (20.0, 30.0),
        ]
        for boundary in (2 * mm, 3 * mm):
            part = _plate()
            outline = _vent_outline(part, name='chev', points=chevron)
            outline()
            before = _snapshot(part)
            with pytest.raises(ValueError) as caught:
                part.vent(outline, boundary, 0, 0, 8 * mm, name='Nope')
            assert str(caught.value) == BOUNDARY_TOO_WIDE.format(name='Nope')
            assert _snapshot(part) == before

    def test_dumbbell_vent_is_refused_and_leaves_state(self):
        part = _plate()
        outline = _vent_outline(part, name='barbell', points=[
            (5.0, 5.0), (15.0, 5.0), (15.0, 8.5),
            (25.0, 8.5), (25.0, 5.0), (35.0, 5.0),
            (35.0, 15.0), (25.0, 15.0), (25.0, 11.5),
            (15.0, 11.5), (15.0, 15.0), (5.0, 15.0),
        ])
        outline()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 0, 0, 8 * mm, name='Nope')
        assert str(caught.value) == BOUNDARY_TOO_WIDE.format(name='Nope')
        assert _snapshot(part) == before

    def test_refused_unrun_sketch_does_not_add_the_sketch(self):
        part = _plate()
        outline = _vent_outline(part, x0=50.0, y0=50.0, size=20.0)
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 1, 1, 8 * mm, name='Nope')
        assert str(caught.value) == VENT_OFF_FACE.format(name='Nope')
        assert _snapshot(part) == before
        assert all(f.kind != 'sketch' or f.name != 'grille'
                   for f in part.features)

    def test_partly_off_face_is_refused_and_leaves_state(self):
        part = _plate()
        outline = _vent_outline(part, x0=-5.0, y0=-5.0, size=20.0)
        outline()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 1, 1, 8 * mm, name='Nope')
        assert str(caught.value) == PARTLY_OFF.format(name='Nope')
        assert _snapshot(part) == before

    def test_box_none_is_refused_and_leaves_state(self, monkeypatch):
        _need()
        from kenforma.geometry import vent as vent_mod

        part = _plate()
        outline = _vent_outline(part)
        outline()
        before = _snapshot(part)
        monkeypatch.setattr(vent_mod, 'sketch_aabb_si', lambda _sk: None)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 2, 2, 8 * mm, name='Nope')
        assert str(caught.value) == (
            "'Nope': vent needs a closed sketch profile."
        )
        assert _snapshot(part) == before

    def test_no_occ_refusal(self, monkeypatch):
        import builtins
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == 'OCC.Core.BRepPrimAPI' or name.startswith('OCC.'):
                raise ImportError('no occ in this test')
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, '__import__', fake_import)
        with pytest.raises(VentBuildError) as caught:
            require_vent_occ()
        assert str(caught.value) == VENT_NO_OCC


class TestVentSaveLoad:
    def test_vent_pickle_round_trip_keeps_params(self):
        part = _plate()
        outline = _vent_outline(part)
        part.vent(outline, 2 * mm, 2, 2, 8 * mm, name='Grill')
        loaded = pickle.loads(pickle.dumps(part))
        node = loaded.get_feature('Grill')
        assert node.kind == 'vent'
        assert node.params['ribs'] == 2
        assert node.params['spars'] == 2
        assert node.method == 'vent'
        assert loaded.geometry_hash == part.geometry_hash

    def test_vent_rebuild_and_compare(self, tmp_path):
        _need()
        from kenforma.geometry.hashing import part_geometry_hash
        from kenforma.units import execute_kenforma_source

        path = tmp_path / 'vent.kenforma'
        path.write_text(_VENT_SOURCE, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))
        part = first['part']
        node = part.get_feature('Grill')
        assert node.kind == 'vent'
        again = execute_kenforma_source(path.read_text(encoding='utf-8'))
        node2 = again['part'].get_feature('Grill')
        assert node2.kind == node.kind
        assert dict(node2.params) == dict(node.params)
        assert part_geometry_hash(again['part']) == part_geometry_hash(part)
        assert _registry_ids(again['part']) == _registry_ids(part)
        assert _snapshot(again['part'])['hash'] == _snapshot(part)['hash']

    def test_to_dict_is_json_serialisable_and_carries_the_vent(self):
        import json

        part = _plate()
        outline = _vent_outline(part)
        part.vent(outline, 2 * mm, 2, 2, 8 * mm, name='Grill')
        dumped = part.to_dict()
        loaded = json.loads(json.dumps(dumped))
        assert loaded == dumped
        grill = next(f for f in loaded['features'] if f['kind'] == 'vent')
        assert grill['name'] == 'Grill'
        assert grill['params']['sketch'] == 'grille'
        assert grill['params']['boundary_si'] == '0.002'
        assert grill['params']['ribs'] == '2'
        assert grill['params']['spars'] == '2'
        assert grill['params']['depth_si'] == '0.008'

    def test_vent_dump_needs_reader_generation_2(self):
        from kenforma.part import PART_READER_SKETCH3D

        plain = _plate()
        assert 'min_reader' not in plain.to_dict()
        part = _plate()
        part.vent(_vent_outline(part), 2 * mm, 2, 2, 8 * mm, name='Grill')
        assert part.to_dict()['min_reader'] == PART_READER_SKETCH3D == 2

    def test_param_edits_move_the_geometry_hash(self):
        from kenforma.geometry.hashing import part_geometry_hash

        vent_a = _plate()
        vent_a.vent(_vent_outline(vent_a), 2 * mm, 2, 2, 8 * mm, name='Grill')
        vent_b = _plate()
        vent_b.vent(_vent_outline(vent_b), 2 * mm, 1, 2, 8 * mm, name='Grill')
        assert part_geometry_hash(vent_a) != part_geometry_hash(vent_b)


class TestVentShippedKind:
    def test_kind_is_shipped_and_built(self):
        from kenforma.features import get_feature
        from kenforma.geometry import vent
        from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
        from kenforma.geometry.format_spec import (
            SHIPPED_FEATURE_KINDS, is_shipped_feature_kind,
            step_export_source,
        )

        assert is_shipped_feature_kind('vent')
        assert 'vent' in SHIPPED_FEATURE_KINDS
        assert 'vent' not in UNBUILT_FEATURE_KINDS
        source = step_export_source()
        assert 'plugin_spec.occ_eval' in source
        assert get_feature('vent').occ_eval == 'kenforma.features.vent:eval_vent'
        assert hasattr(vent, 'build_vent_solid')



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
class TestVentSolid:
    def test_grille_removes_the_predicted_volume(self):
        part = _plate()
        outline = _vent_outline(part)
        part.vent(outline, 2 * mm, 2, 2, 8 * mm, name='Grill')
        solid, warnings = _occ_solid(part)
        measured = _occ_measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        plate = 40.0 * 40.0 * 8.0
        live = part.get_feature('grille').params.get('sketch')
        aabb = sketch_aabb_si(live)
        inner = inset_aabb(aabb, 0.002)
        profile = sketch_profile_si(live)
        inset = inset_profile(profile, 0.002)
        cut = hole_volume_si(
            inner, 2, 2, 0.002, 0.008, profile=inset) * 1e9
        assert inner == pytest.approx((0.007, 0.007, 0.033, 0.033))
        # Frame 2 mm, opening 26 mm, two ribs + two spars of 2 mm:
        # gap = (26 − 4) / 3 = 22/3 mm; 9 holes × (22/3)² × 8 mm.
        expected_cut = 9.0 * ((22.0 / 3.0) ** 2) * 8.0
        assert cut == pytest.approx(expected_cut, rel=1e-9)
        assert measured['volume'] == pytest.approx(12800.0 - expected_cut, rel=1e-3)
        assert plate == pytest.approx(12800.0)
        # 2 mm frame: a point 1 mm inside the 30 mm outline stays solid.
        assert _point_in_solid(solid, (6.0, 20.0, 4.0))
        assert _point_in_solid(solid, (20.0, 6.0, 4.0))
        assert _point_in_solid(solid, (34.0, 20.0, 4.0))
        assert _point_in_solid(solid, (20.0, 34.0, 4.0))
        assert not any('vent' in w.lower() and 'skip' in w.lower()
                       for w in warnings)

    def test_l_profile_does_not_cut_outside_the_outline(self):
        part = _plate()
        # L inside the 40 mm plate: the missing corner is (20,20)–(35,35).
        outline = _vent_outline(part, name='ell', points=[
            (5.0, 5.0), (35.0, 5.0), (35.0, 20.0),
            (20.0, 20.0), (20.0, 35.0), (5.0, 35.0),
        ])
        part.vent(outline, 2 * mm, 1, 1, 8 * mm, name='Grill')
        solid, _warnings = _occ_solid(part)
        measured = _occ_measure(solid)
        assert measured['valid']
        plate = 40.0 * 40.0 * 8.0
        # AABB of the L is 30×30; an AABB grille would cut the
        # missing corner. The remaining solid must stay heavier
        # than that over-cut, and lighter than the uncut plate.
        live = part.get_feature('ell').params.get('sketch')
        aabb = sketch_aabb_si(live)
        inner = inset_aabb(aabb, 0.002)
        aabb_cut = hole_volume_si(inner, 1, 1, 0.002, 0.008) * 1e9
        assert measured['volume'] < plate
        assert measured['volume'] > plate - aabb_cut + 50.0
        # The missing corner of the L must still be solid.
        _, _, _, xmax, ymax, _ = measured['bbox']
        assert xmax == pytest.approx(40.0, abs=0.2)
        assert ymax == pytest.approx(40.0, abs=0.2)
        # 2 mm frame at the re-entrant edges (20, 20): a point 1.5 mm
        # inboard of x=20 / y=20 stays solid. A 1 mm inset would cut it.
        assert _point_in_solid(solid, (27.0, 18.5, 4.0))
        assert _point_in_solid(solid, (18.5, 27.0, 4.0))

    def test_rebuild_and_compare_occ_geometry(self, tmp_path):
        _need()
        from kenforma.units import execute_kenforma_source

        path = tmp_path / 'vent.kenforma'
        path.write_text(_VENT_SOURCE, encoding='utf-8')
        first = execute_kenforma_source(path.read_text(encoding='utf-8'))
        again = execute_kenforma_source(path.read_text(encoding='utf-8'))
        a = _occ_measure(_occ_solid(first['part'])[0])
        b = _occ_measure(_occ_solid(again['part'])[0])
        assert a['valid'] and b['valid']
        assert a['n_solids'] == b['n_solids'] == 1
        assert a['volume'] == pytest.approx(b['volume'], rel=1e-9)
        assert a['centroid'] == pytest.approx(b['centroid'], abs=1e-6)
        assert a['bbox'] == pytest.approx(b['bbox'], abs=1e-6)

    def test_circle_vent_zero_and_two_slats_are_valid(self):
        import math

        def _circle(part, name):
            plane = part.offset_plane(part.XY_plane, offset=8 * mm)

            @part.sketch(plane, name=name)
            def disc(sk):
                origin = sk.point(20 * mm, 20 * mm, name='C')
                sk.circle(origin, 12 * mm, name='rim')
                return sk
            return disc

        plate = 40.0 * 40.0 * 8.0
        inset_cut = math.pi * (10.0 ** 2) * 8.0
        for ribs, spars in ((0, 0), (2, 2)):
            part = _plate()
            part.vent(_circle(part, f'disc_{ribs}'), 2 * mm, ribs, spars,
                      8 * mm, name='Grill')
            solid, warnings = _occ_solid(part)
            measured = _occ_measure(solid)
            assert measured['valid']
            assert measured['n_solids'] == 1
            assert measured['volume'] < plate
            assert measured['volume'] > plate - inset_cut - 1.0
            if ribs == 0 and spars == 0:
                assert measured['volume'] == pytest.approx(
                    plate - inset_cut, rel=1e-3, abs=5.0)
            assert not any('vent' in w.lower() and 'skip' in w.lower()
                           for w in warnings)

    def test_empty_cut_is_refused(self):
        from kenforma.export.step import FeatureBuildError

        part = _plate()

        @part.sketch(part.XY_plane, name='below')
        def below(sk):
            sk.polyline([
                (5 * mm, 5 * mm), (35 * mm, 5 * mm),
                (35 * mm, 35 * mm), (5 * mm, 35 * mm),
            ], name='below_outline')
            return sk

        part.vent(below, 2 * mm, 1, 1, 8 * mm, name='Miss')
        with pytest.raises((VentBuildError, FeatureBuildError)) as caught:
            _occ_solid(part)
        assert EMPTY_CUT.format(name='Miss') in str(caught.value)


@pytest.mark.occ
class TestVentStepExport:
    def test_step_export_of_a_vent(self, tmp_path):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export import export_step

        part = _plate()
        outline = _vent_outline(part, x0=5.0, y0=5.0, size=12.0)
        part.vent(outline, 1.5 * mm, 1, 1, 8 * mm, name='Grill')
        written = export_step(part, str(tmp_path / 'vent.step'))
        assert written.success, written.errors
        solid, _warnings = _occ_solid(part)
        measured = _occ_measure(solid)
        assert measured['valid']
        assert measured['n_solids'] == 1
        ids = _registry_ids(part)
        assert 'Grill.bottom' not in ids
        assert ids['Grill.wall'] == 'active'



class TestVentFollowUp:
    """#4200 follow-up pins (l39_204): K6 guards, K5 message, K4 undo.

    The N2 ``vent_<N>`` release-note pin lives in
    ``tests/test_vent_release_notes.py`` so TARGETED_SUBSET does not
    collect this file on the no-OCC ci.yml targeted job.
    """

    def test_collinear_midpoint_is_refused_with_a_named_code(self):
        part = _plate()
        outline = _vent_outline(part, name='mid', points=[
            (5.0, 5.0), (20.0, 5.0), (35.0, 5.0), (35.0, 35.0), (5.0, 35.0),
        ])
        outline()
        before = _snapshot(part)
        try:
            with pytest.raises(ValueError) as caught:
                part.vent(outline, 2 * mm, 0, 0, 8 * mm, name='C')
            assert str(caught.value) == COLLINEAR_VERTEX.format(name='C')
        except AssertionError:
            raise
        except Exception as exc:
            raise AssertionError((type(exc), str(exc))) from exc
        assert _snapshot(part) == before

    def test_dumbbell_at_one_and_a_half_mm_is_refused(self):
        # K6: kills C12 (drop _seg_collinear_overlap). A 3 mm neck at
        # 1.5 mm is exactly 2·boundary; official pins only used 2 mm.
        part = _plate()
        outline = _vent_outline(part, name='barbell', points=[
            (5.0, 5.0), (15.0, 5.0), (15.0, 8.5),
            (25.0, 8.5), (25.0, 5.0), (35.0, 5.0),
            (35.0, 15.0), (25.0, 15.0), (25.0, 11.5),
            (15.0, 11.5), (15.0, 15.0), (5.0, 15.0),
        ])
        outline()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 1.5 * mm, 0, 0, 8 * mm, name='D')
        assert str(caught.value) == BOUNDARY_TOO_WIDE.format(name='D')
        assert _snapshot(part) == before

    @pytest.mark.occ
    def test_chevron_at_one_mm_is_accepted_with_the_exact_volume(self):
        # K6: a 1.0 mm frame on KRC's chevron is a near-collapse accept.
        # Guards over-refusal (C5). ribs=spars=0, depth=8 mm, 40×40×8 plate.
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        chevron = [
            (5.0, 5.0), (20.0, 25.0), (35.0, 5.0), (20.0, 30.0),
        ]
        part = _plate()
        outline = _vent_outline(part, name='chev', points=chevron)
        node = part.vent(outline, 1 * mm, 0, 0, 8 * mm, name='C')
        assert node.kind == 'vent'
        measured = _body_geometry(part)
        assert measured['n_solids'] == 1
        assert measured['volume'] == pytest.approx(12753.650767725083, rel=1e-9)

    def test_c6_notch_ring_is_refused_by_the_reversal_check(self):
        # K6: a fuzz ring that the per-edge reversal check alone refuses.
        # Dropping `if _dot2(src, ins) <= 0.0: return False` (C6) accepts it.
        ring_mm = [
            (-7.969251, 19.04696),
            (-4.050021, 3.032119),
            (-6.833285, -12.175985),
            (2.055785, -19.705816),
            (19.780483, -6.984804),
        ]
        pts = [(x / 1000.0, y / 1000.0) for x, y in ring_mm]
        assert _inset_polygon(pts, 5.27612 / 1000.0) is None

    def test_refused_unrun_sketch_does_not_leave_a_noop_undo(self):
        part = _plate()
        undo_before = len(part._undo_stack)
        redo_before = len(part._redo_stack)
        features_before = [f.name for f in part.features]
        outline = _vent_outline(part, name='late', x0=50.0, y0=50.0, size=20.0)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 1, 1, 8 * mm, name='Nope')
        assert str(caught.value) == VENT_OFF_FACE.format(name='Nope')
        assert [f.name for f in part.features] == features_before
        assert len(part._undo_stack) == undo_before
        assert len(part._redo_stack) == redo_before
        # The next undo must actually roll back the plate, not be a no-op.
        assert part.undo() is True
        assert 'Pad' not in [f.name for f in part.features]

    def test_full_undo_history_still_reports_a_refused_unrun_sketch(self):
        # B1: when the undo cap is full, `!=` on snapshot dicts hits
        # numpy's ambiguous-truth error on the 4x4 pose ndarray.
        part = _plate()
        zero = 0.0 * mm
        for i in range(51):
            part.set_pose((i + 1) * mm, zero, zero)
        undo_before = list(part._undo_stack)
        redo_before = list(part._redo_stack)
        outline = _vent_outline(part, x0=-5.0, y0=-5.0, size=20.0)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 1, 1, 8 * mm)
        assert str(caught.value) == PARTLY_OFF.format(name='Vent1')
        assert len(part._undo_stack) == len(undo_before)
        assert all(a is b for a, b in zip(part._undo_stack, undo_before))
        assert len(part._redo_stack) == len(redo_before)
        assert all(a is b for a, b in zip(part._redo_stack, redo_before))

    def test_refusal_with_nothing_pushed_sends_no_history_notice(self):
        # #4203 OCC LOW-1: the restore guard compared fresh list copies
        # by identity, so it was always true and every refusal fired a
        # history notice even when no snapshot was pushed.
        part = _plate()
        outline = _vent_outline(part, name='barbell', points=[
            (5.0, 5.0), (15.0, 5.0), (15.0, 8.5),
            (25.0, 8.5), (25.0, 5.0), (35.0, 5.0),
            (35.0, 15.0), (25.0, 15.0), (25.0, 11.5),
            (15.0, 11.5), (15.0, 15.0), (5.0, 15.0),
        ])
        outline()
        notices = []
        part._history_changed_hooks.append(lambda: notices.append(1))
        undo_before = list(part._undo_stack)
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 1.5 * mm, 0, 0, 8 * mm, name='D')
        assert str(caught.value) == BOUNDARY_TOO_WIDE.format(name='D')
        assert notices == []
        assert len(part._undo_stack) == len(undo_before)
        assert all(a is b for a, b in zip(part._undo_stack, undo_before))

    def test_refusal_that_pushed_a_snapshot_notifies_after_the_restore(self):
        # The lazy sketch pushes a snapshot before the refusal: the
        # stacks are restored and the last notice sees the restored stack.
        part = _plate()
        outline = _vent_outline(part, name='late', x0=50.0, y0=50.0, size=20.0)
        undo_before = list(part._undo_stack)
        redo_before = list(part._redo_stack)
        seen = []
        part._history_changed_hooks.append(
            lambda: seen.append(len(part._undo_stack)))
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 1, 1, 8 * mm, name='Nope')
        assert str(caught.value) == VENT_OFF_FACE.format(name='Nope')
        assert seen, 'a refusal that pushed a snapshot must notify'
        assert seen[-1] == len(undo_before), seen
        assert len(part._undo_stack) == len(undo_before)
        assert all(a is b for a, b in zip(part._undo_stack, undo_before))
        assert len(part._redo_stack) == len(redo_before)
