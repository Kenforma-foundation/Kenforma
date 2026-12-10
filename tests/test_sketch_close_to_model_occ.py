"""OCC: ``sk.close_to_model`` projects named model edges and extrudes."""

from __future__ import annotations

import math
import pickle
import re

import pytest

pytestmark = pytest.mark.occ

from kenforma.export.step import FeatureEvaluator
from kenforma.export import export_step
from kenforma.part import Material, Part
from kenforma.sketch import CloseToModelError
from kenforma.sketch._close_to_model import MSG_STALE, owning_part
from kenforma.units import UnitSystem, degree, mm


def _volume_mm3(part) -> float:
    _compound, shapes = FeatureEvaluator(part).evaluate()
    if not shapes:
        return 0.0
    return FeatureEvaluator._solid_volume(shapes[0])


def _brep_valid(part) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    shape, _ = FeatureEvaluator(part).evaluate()
    assert shape is not None
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _sketch_named(part, name):
    node = next(
        f for f in part._features
        if f.kind == 'sketch' and f.name == name
    )
    return (node.params or {}).get('sketch')


def _register_state(part):
    index = part._feature_index
    return (
        tuple((f.name, f.kind) for f in part._features),
        len(part._undo_stack),
        tuple(index),
        tuple(sorted((getattr(index, '_by_name', {}) or {}).keys())),
        getattr(part, '_face_registry_dirty', None),
        id(getattr(part, '_face_registry_store', None)),
        tuple(
            (id(getattr(f, '_owning_part_ref', None)), type(f.params).__name__)
            for f in part._features
        ),
        tuple(sorted(f.identifier for f in part.named_faces())),
    )


def test_close_to_model_face_closes_and_extrudes(tmp_path):
    part = Part(
        name='closer',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    side = 20.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='pad_outline',
        )
        return sk

    part.extrude(pad_profile, depth=5.0 * mm, name='Pad')
    assert part.named_face('Pad.top').identifier == 'Pad.top'

    @part.sketch(part.plane_from_face('Pad.top'))
    def lid(sk):
        sk.close_to_model(['Pad.top'])
        return sk

    part.extrude(lid, depth=2.0 * mm, name='Lid')
    sketch = _sketch_named(part, 'lid')
    assert getattr(sketch, '_close_to_model_edges', None)
    written = export_step(part, str(tmp_path / 'closer.step'))
    assert written.success, written.errors
    assert _brep_valid(part)
    assert _volume_mm3(part) == pytest.approx(20.0 * 20.0 * 7.0, abs=1e-6)


def test_close_to_model_circle_radius_and_volume(tmp_path):
    part = Part(
        name='round',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    radius = 10.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def boss_profile(sk):
        center = sk.point(zero, zero, name='C')
        sk.circle(center, radius, name='BossCircle')
        return sk

    part.extrude(boss_profile, depth=5.0 * mm, name='Boss')

    @part.sketch(part.plane_from_face('Boss.top'))
    def lid(sk):
        sk.close_to_model(['Boss.top'])
        return sk

    part.extrude(lid, depth=2.0 * mm, name='Lid')
    sketch = _sketch_named(part, 'lid')
    circles = list((getattr(sketch, '_circles', None) or {}).values())
    assert len(circles) == 1
    assert circles[0].radius == pytest.approx(0.010, abs=1e-9)
    written = export_step(part, str(tmp_path / 'round.step'))
    assert written.success, written.errors
    assert _brep_valid(part)
    assert _volume_mm3(part) == pytest.approx(math.pi * 10.0 * 10.0 * 7.0, abs=1e-3)


def test_close_to_model_arc_radius_and_volume(tmp_path):
    part = Part(
        name='sector',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    radius = 10.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def disk(sk):
        origin = sk.point(zero, zero, name='O')
        a = sk.point(-10.0 * mm, zero, name='A')
        b = sk.point(10.0 * mm, zero, name='B')
        sk.line(a, b, name='AB')
        sk.arc(origin, radius, 0.0 * degree, 180.0 * degree, name='ARC')
        return sk

    part.extrude(disk, depth=5.0 * mm, name='Disk')
    top = part.named_face('Disk.top')
    arc_edges = [
        edge for edge in top.edges
        if getattr(edge.frame(), 'kind', None) == 'circle'
    ]
    line_edges = [
        edge for edge in top.edges
        if getattr(edge.frame(), 'kind', None) == 'line'
    ]
    assert arc_edges and line_edges
    arc_ident = arc_edges[0].identifier

    @part.sketch(part.plane_from_face('Disk.top'))
    def cap(sk):
        sk.close_to_model([arc_ident, line_edges[0].identifier])
        return sk

    part.extrude(cap, depth=2.0 * mm, name='Cap')
    sketch = _sketch_named(part, 'cap')
    arcs = list((getattr(sketch, '_arcs', None) or {}).values())
    assert arcs
    assert arcs[0].radius == pytest.approx(0.010, abs=1e-9)
    written = export_step(part, str(tmp_path / 'disk.step'))
    assert written.success, written.errors
    assert _brep_valid(part)
    assert _volume_mm3(part) == pytest.approx(
        (math.pi * 10.0 * 10.0 / 2.0) * 7.0, abs=1e-3)


def _make_pad(side_mm: float, *, name: str):
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    side = side_mm * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='pad_outline',
        )
        return sk

    part.extrude(pad_profile, depth=5.0 * mm, name='Pad')
    return part


def _close_lid(part):
    @part.sketch(part.plane_from_face('Pad.top'))
    def lid(sk):
        sk.close_to_model(['Pad.top'])
        return sk

    part.extrude(lid, depth=2.0 * mm, name='Lid')
    return part


def test_part_pickle_rebuild_keeps_matching_close_to_model():
    original = _close_lid(_make_pad(20.0, name='closer'))
    assert _brep_valid(original)
    volume = _volume_mm3(original)
    loaded = pickle.loads(pickle.dumps(original))
    assert owning_part(_sketch_named(loaded, 'lid')) is loaded
    assert _brep_valid(loaded)
    assert _volume_mm3(loaded) == pytest.approx(volume, abs=1e-6)


def test_part_save_edit_reload_rebuild_refuses_stale_close_to_model():
    """No hand-set ``_part_ref``. Build, save, grow the pad, reload, rebuild."""
    original = _close_lid(_make_pad(20.0, name='closer'))
    saved = pickle.dumps(_sketch_named(original, 'lid'))
    assert owning_part(pickle.loads(saved)) is None

    edited = _make_pad(30.0, name='grown')

    @edited.sketch(edited.plane_from_face('Pad.top'), name='lid')
    def lid_reloaded(sk):
        return pickle.loads(saved)

    before = _register_state(edited)
    with pytest.raises(CloseToModelError, match=re.escape(MSG_STALE)):
        edited.extrude(lid_reloaded, depth=2.0 * mm, name='Lid')
    assert _register_state(edited) == before
    names = [f.name for f in edited._features]
    assert 'lid' not in names
    assert 'Lid' not in names
    assert owning_part(pickle.loads(saved)) is None
