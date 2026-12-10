"""``_side_index`` soft lookup and the ``_faces_on`` side guards.

l39_372: #4378 Kernel FU-1 (soft lookup on the face's stem, so
``Wall.occ_2.side_<i>`` binds the second ``Wall`` even when a
later ``Wall`` exists), Kernel NIT-2 (ASCII decimal digits only),
OCC LOW-1 (a multi-face surface_extend result binds
``Ext.side_<i>`` by evaluator order) and OCC LOW-2 (an index past
the body's faces falls back to the matcher). Offscreen.
"""

from __future__ import annotations

import warnings
from types import SimpleNamespace

import pytest

from kenforma.part import AmbiguousFeatureName, DuplicateFeatureNameWarning
from kenforma.part.surfaces import EXTEND_NOT_ON_SURFACE
from kenforma.units import mm
from tests.test_surface_face_binding import (
    _area_mm2,
    _bodies,
    _bbox,
    _cutter,
    _Named,
    _occ_ready,
    _part,
    _tube,
)

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_ready(), reason='pythonocc-core is not installed'),
]


@pytest.fixture(autouse=True)
def _isolated_brep_cache(tmp_path, monkeypatch):
    # pytest keeps the B-rep cache off unless KENFORMA_BREP_CACHE_DIR
    # is set. Point XDG_CACHE_HOME at a temp dir so nothing lands in
    # ~/.cache if a test does enable it.
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    monkeypatch.delenv('KENFORMA_BREP_CACHE_DIR', raising=False)


def _walls(part, zs):
    """10 mm square tubes all named ``Wall``, one per z in ``zs`` (mm)."""
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', DuplicateFeatureNameWarning)
        for i, z in enumerate(zs):
            plane = part.offset_plane(part.XY_plane, z * mm)
            sketch = f'tube_{i}'

            @part.sketch(plane, name=sketch)
            def outline(sk):
                sk.polyline([
                    (-5 * mm, -5 * mm), (5 * mm, -5 * mm),
                    (5 * mm, 5 * mm), (-5 * mm, 5 * mm),
                ])
                return sk
            part.surface_extrude(outline, depth=20 * mm, name='Wall')


def _two_walls(part):
    """Two 10 mm square tubes both named ``Wall``: z 0-20 and z 100-120."""
    _walls(part, (0, 100))


def test_an_occ_stem_binds_its_own_occurrence():
    # Three Walls so occ_2 is not also the last stored body (HIGH-1).
    from kenforma.export._step.surfaces import _count_faces
    part = _part()
    _walls(part, (0, 100, 200))
    part.surface_offset('Wall.occ_2.side_2', 1 * mm, name='Off2')
    part.surface_offset('Wall.occ_3.side_2', 1 * mm, name='Off3')
    compound, _shapes, bodies = _bodies(part)
    assert 'Wall.occ_2' in bodies
    assert 'Wall.occ_3' in bodies
    off2 = bodies['Off2']
    assert _area_mm2(off2) == pytest.approx(200.0, abs=1e-4)
    zmin, zmax = _bbox(off2)[2], _bbox(off2)[5]
    assert zmin == pytest.approx(100.0, abs=1e-4)
    assert zmax == pytest.approx(120.0, abs=1e-4)
    off3 = bodies['Off3']
    assert _area_mm2(off3) == pytest.approx(200.0, abs=1e-4)
    zmin, zmax = _bbox(off3)[2], _bbox(off3)[5]
    assert zmin == pytest.approx(200.0, abs=1e-4)
    assert zmax == pytest.approx(220.0, abs=1e-4)
    # Kernel MED-2: leftover compounding keeps every Wall (4 faces
    # each) plus the two one-face offsets.
    assert _count_faces(compound) == 14


def test_duplicate_surface_bodies_all_remain_in_the_compound():
    # Kernel MED-2: three Walls, no offset — 12 faces, not the last 4.
    from kenforma.export._step.surfaces import _count_faces
    part = _part()
    _walls(part, (0, 100, 200))
    compound, _shapes, bodies = _bodies(part)
    assert set(bodies) >= {'Wall', 'Wall.occ_2', 'Wall.occ_3'}
    assert _count_faces(compound) == 12
    zmin, zmax = _bbox(compound)[2], _bbox(compound)[5]
    assert zmin == pytest.approx(0.0, abs=1e-4)
    assert zmax == pytest.approx(220.0, abs=1e-4)


def _extruded_walls(part):
    return [
        node for node in part.features
        if getattr(node, 'kind', None) == 'surface_extrude'
        and node.name == 'Wall'
    ]


@pytest.mark.parametrize('index, z0, z1, stem', [
    (0, 0.0, 20.0, 'Wall'),
    (1, 100.0, 120.0, 'Wall.occ_2'),
    (2, 200.0, 220.0, 'Wall.occ_3'),
])
def test_knit_handle_binds_that_occurrence(index, z0, z1, stem):
    # HIGH-2: ops on a duplicate record Wall.occ_N. Rank 1
    # still stores and binds the bare stem 'Wall'.
    from kenforma.export._step.surfaces import _count_faces
    part = _part()
    _walls(part, (0, 100, 200))
    walls = _extruded_walls(part)
    assert len(walls) == 3
    part.knit([walls[index]], name='K')
    assert part.get_feature('K').params['surfaces'] == [stem]
    compound, _shapes, bodies = _bodies(part)
    k = bodies['K']
    zmin, zmax = _bbox(k)[2], _bbox(k)[5]
    assert zmin == pytest.approx(z0, abs=1e-4)
    assert zmax == pytest.approx(z1, abs=1e-4)
    leftover = {'Wall', 'Wall.occ_2', 'Wall.occ_3'} - {stem}
    leftover.add('K')
    assert set(bodies) >= leftover
    assert stem not in bodies
    assert _count_faces(compound) == 12


def test_knit_of_an_occ_stem_string_binds_that_occurrence():
    part = _part()
    _walls(part, (0, 100, 200))
    part.knit(['Wall.occ_2'], name='K')
    assert part.get_feature('K').params['surfaces'] == ['Wall.occ_2']
    compound, _shapes, bodies = _bodies(part)
    k = bodies['K']
    zmin, zmax = _bbox(k)[2], _bbox(k)[5]
    assert zmin == pytest.approx(100.0, abs=1e-4)
    assert zmax == pytest.approx(120.0, abs=1e-4)
    assert 'Wall.occ_2' not in bodies
    assert set(bodies) >= {'Wall', 'Wall.occ_3', 'K'}


def test_knit_of_wall3_drops_occ_3_from_export():
    part = _part()
    _walls(part, (0, 100, 200))
    walls = _extruded_walls(part)
    part.knit([walls[2]], name='K')
    compound, _shapes, bodies = _bodies(part)
    k = bodies['K']
    zmin, zmax = _bbox(k)[2], _bbox(k)[5]
    assert zmin == pytest.approx(200.0, abs=1e-4)
    assert zmax == pytest.approx(220.0, abs=1e-4)
    assert 'Wall.occ_3' not in bodies
    assert set(bodies) >= {'Wall', 'Wall.occ_2', 'K'}


@pytest.mark.parametrize('index, z0, z1, gone', [
    (0, 0.0, 20.0, 'Wall'),
    (1, 100.0, 120.0, 'Wall.occ_2'),
    (2, 200.0, 220.0, 'Wall.occ_3'),
])
def test_trim_handle_cuts_that_occurrence(index, z0, z1, gone):
    part = _part()
    _walls(part, (0, 100, 200))
    walls = _extruded_walls(part)
    cutter = _cutter(
        part, name=f'Cut{index}', sketch=f'cut_{index}', size=250)
    z_mid = 0.5 * (z0 + z1)
    part.surface_trim(
        walls[index], cutter,
        keep=(-5 * mm, 0 * mm, z_mid * mm), name=f'T{index}')
    assert part.get_feature(f'T{index}').params['surface'] == gone
    bodies = _bodies(part)[2]
    trimmed = bodies[f'T{index}']
    zmin, zmax = _bbox(trimmed)[2], _bbox(trimmed)[5]
    assert zmin == pytest.approx(z0, abs=1e-4)
    assert zmax == pytest.approx(z1, abs=1e-4)
    assert gone not in bodies
    if gone != 'Wall':
        assert 'Wall' in bodies


@pytest.mark.parametrize('edge', [
    'Wall.occ_2.side_0.edge_1',
    'Wall.occ_3.side_0.edge_1',
])
def test_rank1_extend_refuses_another_occurrence_edge(edge):
    # K-MED-1 / OCC MED-1: created_by is 'Wall' on every occurrence,
    # so Wall.occ_N.side_0.edge_1 must not pass as on host 'Wall'.
    part = _part()
    _walls(part, (0, 100, 200))
    walls = _extruded_walls(part)
    with pytest.raises(ValueError) as caught:
        part.surface_extend(walls[0], [edge], 5 * mm, name='Ext')
    assert str(caught.value) == EXTEND_NOT_ON_SURFACE.format(
        name='Ext', edge=edge, surface='Wall')
    assert type(caught.value) is ValueError
    assert 'Ext' not in [node.name for node in part.features]


def test_unique_name_created_by_fallback_still_matches():
    # No unique-name surface_extend in this tree hits created_by:
    # unique identifiers are ``{name}.side_N``, so the stem equals
    # the surface name and returns True before the fallback. The
    # fallback is the non-occ identifier whose stem differs.
    from kenforma.part.surfaces import named_face_on_surface
    named = SimpleNamespace(identifier='Sheet.face_0', created_by='Wall')
    assert named_face_on_surface(named, 'Wall') is True
    named = SimpleNamespace(identifier='Wall.side_0', created_by='Wall')
    assert named_face_on_surface(named, 'Wall') is True


def test_dropping_occ_return_false_kills_the_refusal_pins(monkeypatch):
    import kenforma.export._step.surfaces as export_surfaces
    import kenforma.part.surfaces as part_surfaces

    def mutant(named, surface_name):
        ident = getattr(named, 'identifier', None)
        if isinstance(ident, str) and ident:
            if '.side_' in ident:
                stem = ident.rsplit('.side_', 1)[0]
            else:
                stem, sep, _rest = ident.rpartition('.')
                stem = stem if sep else ident
            if stem == surface_name:
                return True
        return getattr(named, 'created_by', None) == surface_name

    monkeypatch.setattr(part_surfaces, 'named_face_on_surface', mutant)
    monkeypatch.setattr(export_surfaces, 'named_face_on_surface', mutant)

    def _refused(edge):
        part = _part()
        _walls(part, (0, 100, 200))
        try:
            part.surface_extend(
                _extruded_walls(part)[0], [edge], 5 * mm, name='Ext')
        except ValueError as exc:
            return str(exc) == EXTEND_NOT_ON_SURFACE.format(
                name='Ext', edge=edge, surface='Wall')
        return False

    try:
        assert _refused('Wall.occ_2.side_0.edge_1')
        assert _refused('Wall.occ_3.side_0.edge_1')
    except AssertionError:
        return
    raise AssertionError(
        'mutant dropping occ_N return-False must fail the refusal pins')


@pytest.mark.parametrize('index, edge, z0, z1', [
    (1, 'Wall.occ_2.side_0.edge_1', 95.0, 120.0),
    (2, 'Wall.occ_3.side_0.edge_1', 195.0, 220.0),
])
def test_extend_own_free_edge_grows_that_occurrence(index, edge, z0, z1):
    part = _part()
    _walls(part, (0, 100, 200))
    walls = _extruded_walls(part)
    part.surface_extend(walls[index], [edge], 5 * mm, name='Ext')
    ext = _bodies(part)[2]['Ext']
    zmin, zmax = _bbox(ext)[2], _bbox(ext)[5]
    assert zmin == pytest.approx(z0, abs=1e-4)
    assert zmax == pytest.approx(z1, abs=1e-4)


def test_op_on_wall1_still_binds_the_bare_stem():
    part = _part()
    _walls(part, (0, 100, 200))
    walls = _extruded_walls(part)
    part.knit([walls[0]], name='K')
    assert part.get_feature('K').params['surfaces'] == ['Wall']
    bodies = _bodies(part)[2]
    zmin, zmax = _bbox(bodies['K'])[2], _bbox(bodies['K'])[5]
    assert zmin == pytest.approx(0.0, abs=1e-4)
    assert zmax == pytest.approx(20.0, abs=1e-4)
    assert 'Wall' not in bodies
    assert set(bodies) >= {'Wall.occ_2', 'Wall.occ_3', 'K'}


def test_knit_of_a_bare_duplicate_name_is_refused():
    part = _part()
    _walls(part, (0, 100, 200))
    with pytest.raises(AmbiguousFeatureName):
        part.knit(['Wall'], name='K')


def _bare_name_resolve(part, surface):
    """f76bd1e3 resolve_surface_name: always the bare feature name."""
    if isinstance(surface, str):
        node = part.get_feature(surface)
        return node.name
    part._require_live_feature(surface)
    return surface.name


def test_bare_name_resolve_kills_the_occ_knit_pins(monkeypatch):
    import kenforma.part.surfaces as module
    monkeypatch.setattr(module, 'resolve_surface_name', _bare_name_resolve)

    part3 = _part()
    _walls(part3, (0, 100, 200))
    wall3 = _extruded_walls(part3)[2]
    part3.knit([wall3], name='K3')
    bodies3 = _bodies(part3)[2]
    k3 = bodies3['K3']

    part2 = _part()
    _walls(part2, (0, 100, 200))
    part2.knit(['Wall.occ_2'], name='K2')
    bodies2 = _bodies(part2)[2]
    k2 = bodies2['K2']

    try:
        assert _bbox(k3)[2] == pytest.approx(200.0, abs=1e-4)
        assert _bbox(k3)[5] == pytest.approx(220.0, abs=1e-4)
        assert 'Wall.occ_3' not in bodies3
        assert _bbox(k2)[2] == pytest.approx(100.0, abs=1e-4)
        assert _bbox(k2)[5] == pytest.approx(120.0, abs=1e-4)
    except AssertionError:
        return
    raise AssertionError(
        'mutant resolve_surface_name returning the bare name '
        'must fail the occ knit pins')


def test_bare_name_resolve_kills_the_trim_pins(monkeypatch):
    import kenforma.part.surfaces as module
    monkeypatch.setattr(module, 'resolve_surface_name', _bare_name_resolve)

    def _trim_z(index, z_keep, name):
        part = _part()
        _walls(part, (0, 100, 200))
        cutter = _cutter(
            part, name=f'Cut{name}', sketch=f'cut_{name}', size=250)
        part.surface_trim(
            _extruded_walls(part)[index], cutter,
            keep=(-5 * mm, 0 * mm, z_keep * mm), name=name)
        shape = _bodies(part)[2][name]
        return _bbox(shape)[2], _bbox(shape)[5]

    try:
        zmin3, zmax3 = _trim_z(2, 210.0, 'T3')
        zmin2, zmax2 = _trim_z(1, 110.0, 'T2')
        assert zmin3 == pytest.approx(200.0, abs=1e-4)
        assert zmax3 == pytest.approx(220.0, abs=1e-4)
        assert zmin2 == pytest.approx(100.0, abs=1e-4)
        assert zmax2 == pytest.approx(120.0, abs=1e-4)
    except AssertionError:
        return
    except Exception:
        return
    raise AssertionError(
        'mutant resolve_surface_name returning the bare name '
        'must fail the occ trim pins')


def test_a_bare_duplicate_stem_is_still_refused():
    part = _part()
    _two_walls(part)
    with pytest.raises(ValueError, match='could not identify'):
        part.surface_offset('Wall.side_2', 1 * mm, name='Off')


def test_a_single_wall_side_2_is_unchanged():
    part = _part()
    _tube(part)
    part.surface_offset('Wall.side_2', 1 * mm, name='Off')
    compound, _shapes, bodies = _bodies(part)
    assert 'Wall' in bodies
    assert 'Wall.occ_2' not in bodies
    off = bodies['Off']
    assert _area_mm2(off) == pytest.approx(200.0, abs=1e-4)
    xmin, ymin, zmin, xmax, ymax, zmax = _bbox(off)
    assert (xmin, xmax) == pytest.approx((-5.0, 5.0), abs=1e-4)
    assert (ymin, ymax) == pytest.approx((4.0, 4.0), abs=1e-4)
    assert (zmin, zmax) == pytest.approx((0.0, 20.0), abs=1e-4)
    from kenforma.export._step.surfaces import _count_faces
    assert _count_faces(compound) == 5


def test_created_by_resolution_kills_the_occurrence_pin(monkeypatch):
    # HIGH-1 mutant: cache[created_by] is rank 1 after stem-keying,
    # so Wall.occ_2.side_2 would land at z 0-20, not 100-120.
    from kenforma.export._step import surfaces as module

    def mutant(evaluator, ident, host):
        cache = getattr(evaluator, '_surface_bodies', None) or {}
        if host and host in cache:
            return cache[host]
        return None

    monkeypatch.setattr(module, '_surface_body_for_ident', mutant)
    part = _part()
    _walls(part, (0, 100, 200))
    part.surface_offset('Wall.occ_2.side_2', 1 * mm, name='Off2')
    off2 = _bodies(part)[2]['Off2']
    zmin, zmax = _bbox(off2)[2], _bbox(off2)[5]
    try:
        assert zmin == pytest.approx(100.0, abs=1e-4)
        assert zmax == pytest.approx(120.0, abs=1e-4)
    except AssertionError:
        return
    raise AssertionError(
        'mutant falling back to bare created_by must fail the occ_2 pin')


@pytest.mark.parametrize('digits', ['\u00b2', '\uff12', '1\u0662', ''])
def test_only_ascii_decimal_digits_index(digits):
    from kenforma.export._step.surfaces import _side_index
    part = _part()
    _tube(part)
    ev = SimpleNamespace(_part=part)
    ident = 'Wall.side_' + digits
    named = SimpleNamespace(identifier=ident, created_by='Wall')
    assert _side_index(ev, named) is None


def test_an_occ_stem_reads_its_own_occurrence_kind():
    # The stem, not the bare created_by name, picks the feature: the
    # first 'Wall' is a knit (not side-ordered), the second a tube.
    from kenforma.export._step.surfaces import _side_index
    from tests.test_surface_face_binding import _wall
    part = _part()
    _wall(part, name='A', sketch='a')
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', DuplicateFeatureNameWarning)
        part.knit(['A'], name='Wall')
        _tube(part, name='Wall', sketch='tube_b')
    ev = SimpleNamespace(_part=part)
    named = SimpleNamespace(identifier='Wall.occ_2.side_2', created_by='Wall')
    assert _side_index(ev, named) == 2
    named = SimpleNamespace(identifier='Wall.occ_1.side_0', created_by='Wall')
    assert _side_index(ev, named) is None


def test_a_missing_host_is_none_not_a_raise():
    from kenforma.export._step.surfaces import _side_index
    part = _part()
    _tube(part)
    ev = SimpleNamespace(_part=part)
    named = SimpleNamespace(identifier='Gone.side_1', created_by='Gone')
    assert _side_index(ev, named) is None


def test_a_multi_face_extend_binds_its_side_downstream():
    # OCC LOW-1: drop 'surface_extend' from _SIDE_ORDERED_KINDS and
    # Ext.side_3 no longer binds the one grown (250 mm^2) face.
    part = _part()
    wall = _tube(part)
    part.surface_extend(wall, ['Wall.side_3.edge_2'], 5 * mm, name='Ext')
    part.surface_offset('Ext.side_3', 1 * mm, name='Off')
    _compound, _shapes, bodies = _bodies(part)
    assert _area_mm2(bodies['Off']) == pytest.approx(250.0, abs=1e-4)


def test_an_index_past_the_faces_uses_the_matcher(monkeypatch):
    # OCC LOW-2: without ``index < len(faces)`` this is an IndexError.
    from kenforma.export._step import surfaces as module
    from kenforma.export.step import FeatureEvaluator
    part = _part()
    _tube(part)
    ev = FeatureEvaluator(part, posed=False)
    ev.evaluate()
    wall = (getattr(ev, '_surface_bodies', None) or {})['Wall']
    assert module._count_faces(wall) == 4
    sentinel = object()
    monkeypatch.setattr(
        FeatureEvaluator, '_matched_faces_on',
        lambda self, *a, **k: [sentinel])
    node = SimpleNamespace(name='Probe', kind='surface_offset')
    got = module._faces_on(ev, node, _Named('Wall.side_9', 'Wall'), wall)
    assert got == [sentinel]
