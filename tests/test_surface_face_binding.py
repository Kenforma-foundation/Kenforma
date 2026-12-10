"""``<Body>.side_<i>`` on a multi-face surface body is the i-th OCC face.

Option 2: the evaluated body's own face order, re-read every build.
Nothing is saved. Drawings still score surface faces as kind
``unknown``. Pins are literal bbox and area.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from kenforma.part import (
    AmbiguousFeatureName, DuplicateFeatureNameWarning, Material, Part,
)
from kenforma.units import UnitSystem, degree, mm


@dataclass(frozen=True)
class _Named:
    identifier: str
    created_by: str


def _part() -> Part:
    return Part(
        name='sheet',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _tube(part, *, name='Wall', sketch='tube'):
    """10 x 10 mm square tube, 20 mm along +Z, centred on the origin."""

    @part.sketch(part.XY_plane, name=sketch)
    def outline(sk):
        sk.polyline([
            (-5 * mm, -5 * mm), (5 * mm, -5 * mm),
            (5 * mm, 5 * mm), (-5 * mm, 5 * mm),
        ])
        return sk
    return part.surface_extrude(outline, depth=20 * mm, name=name)


def _wall(part, *, name='Wall', sketch='edge'):
    """Open line (0,0)-(10,0) on XY swept 10 mm along +Z: the y = 0 plane."""

    @part.sketch(part.XY_plane, name=sketch)
    def edge(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm)],
            closed=False, name='span')
        return sk
    return part.surface_extrude(edge, depth=10 * mm, name=name)


def _cutter(part, *, x=2, name='Cutter', sketch='cut', size=40):
    """Planar surface in the plane x = ``x`` mm, large enough to cut."""
    plane = part.offset_plane(part.YZ_plane, x * mm)

    @part.sketch(plane, name=sketch)
    def outline(sk):
        h = size * mm
        sk.polyline([(-h, -h), (h, -h), (h, h), (-h, h)])
        return sk
    return part.planar_surface(outline, name=name)


def _revolve_cup(part, *, name='Cup', sketch='cup'):
    """Profile (5,10),(0,10),(0,0),(5,0) about Y: two discs and a cylinder."""

    @part.sketch(part.XY_plane, name=sketch)
    def profile(sk):
        sk.polyline([
            (5 * mm, 10 * mm), (0 * mm, 10 * mm),
            (0 * mm, 0 * mm), (5 * mm, 0 * mm),
        ])
        return sk
    return part.surface_revolve(profile, axis='Y', name=name)


def _occ_ready() -> bool:
    try:
        import OCC  # noqa: F401
    except ImportError:
        return False
    return True


def _bodies(part):
    from kenforma.export.step import FeatureEvaluator
    ev = FeatureEvaluator(part, posed=False)
    compound, shapes = ev.evaluate()
    return compound, shapes, dict(getattr(ev, '_surface_bodies', None) or {})


def _area_mm2(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.SurfaceProperties(shape, props)
    return props.Mass()


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    box = Bnd_Box()
    box.SetGap(0.0)
    brepbndlib.Add(shape, box, False)
    return box.Get()


def _valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return BRepCheck_Analyzer(shape).IsValid()


def _assert_bbox(shape, want, *, abs_tol=1e-4):
    got = _bbox(shape)
    for value, expected in zip(got, want):
        assert value == pytest.approx(expected, abs=abs_tol)


@pytest.fixture(autouse=True)
def _isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))


@pytest.mark.occ
@pytest.mark.skipif(not _occ_ready(), reason='pythonocc-core is not installed')
class TestSurfaceFaceBindsByEvaluatorOrder:

    @pytest.mark.parametrize('index, bbox', [
        (0, (-5.0, -4.0, 0.0, 5.0, -4.0, 20.0)),
        (1, (4.0, -5.0, 0.0, 4.0, 5.0, 20.0)),
        (2, (-5.0, 4.0, 0.0, 5.0, 4.0, 20.0)),
        (3, (-4.0, -5.0, 0.0, -4.0, 5.0, 20.0)),
    ])
    def test_tube_side_offset(self, index, bbox):
        part = _part()
        _tube(part)
        part.surface_offset(f'Wall.side_{index}', 1 * mm, name='Off')
        shifted = _bodies(part)[2]['Off']
        assert shifted is not None and _valid(shifted)
        assert _area_mm2(shifted) == pytest.approx(200.0, abs=1e-4)
        _assert_bbox(shifted, bbox)

    @pytest.mark.parametrize('index, bbox, area', [
        (0, (-4.0, -5.0, 0.0, -4.0, 5.0, 20.0), 200.0),
        (1, (-5.0, -4.0, 0.0, 2.0, -4.0, 20.0), 140.0),
        (2, (-5.0, 4.0, 0.0, 2.0, 4.0, 20.0), 140.0),
    ])
    def test_trim_side_offset(self, index, bbox, area):
        part = _part()
        wall = _tube(part)
        cutter = _cutter(part)
        part.surface_trim(
            wall, cutter, keep=(-5 * mm, 0 * mm, 10 * mm), name='Trim')
        part.surface_offset(f'Trim.side_{index}', 1 * mm, name='Off')
        shifted = _bodies(part)[2]['Off']
        assert shifted is not None and _valid(shifted)
        assert _area_mm2(shifted) == pytest.approx(area, abs=1e-4)
        _assert_bbox(shifted, bbox)

    @pytest.mark.parametrize('index, y', [(0, 11.0), (1, 1.0)])
    def test_revolve_disc_offset(self, index, y):
        part = _part()
        _revolve_cup(part)
        part.surface_offset(f'Cup.side_{index}', 1 * mm, name='Off')
        shifted = _bodies(part)[2]['Off']
        assert shifted is not None and _valid(shifted)
        xmin, ymin, zmin, xmax, ymax, zmax = _bbox(shifted)
        assert (ymin, ymax) == pytest.approx((y, y), abs=1e-4)
        assert (xmin, xmax) == pytest.approx((-5.0, 5.0), abs=1e-4)
        assert (zmin, zmax) == pytest.approx((-5.0, 5.0), abs=1e-4)

    def test_a_one_face_wall_binds_as_before(self):
        part = _part()
        _wall(part)
        part.surface_offset('Wall.side_0', 1 * mm, name='Off')
        shifted = _bodies(part)[2]['Off']
        assert shifted is not None and _valid(shifted)
        assert _area_mm2(shifted) == pytest.approx(100.0, abs=1e-4)
        _assert_bbox(shifted, (0.0, 1.0, 0.0, 10.0, 1.0, 10.0), abs_tol=1e-6)

    def test_the_same_tube_binds_side_2_twice(self):
        bboxes = []
        for _ in range(2):
            part = _part()
            _tube(part)
            part.surface_offset('Wall.side_2', 1 * mm, name='Off')
            shifted = _bodies(part)[2]['Off']
            assert _area_mm2(shifted) == pytest.approx(200.0, abs=1e-4)
            bboxes.append(_bbox(shifted))
        assert bboxes[0] == pytest.approx(bboxes[1], abs=1e-4)
        for value, want in zip(
                bboxes[0], (-5.0, 4.0, 0.0, 5.0, 4.0, 20.0)):
            assert value == pytest.approx(want, abs=1e-4)

    def test_side_4_on_the_tube_is_refused_at_the_call(self):
        part = _part()
        _tube(part)
        before = [node.name for node in part.features]
        with pytest.raises(KeyError):
            part.surface_offset('Wall.side_4', 1 * mm, name='Off')
        assert [node.name for node in part.features] == before
        assert 'Off' not in [node.name for node in part.features]

    @pytest.mark.parametrize('ident', ['Wall.side_2'])
    def test_a_duplicate_host_is_refused_at_the_call(self, ident):
        part = _part()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DuplicateFeatureNameWarning)
            _tube(part, name='Wall', sketch='tube_a')
            _tube(part, name='Wall', sketch='tube_b')
        before = [node.name for node in part.features]
        with pytest.raises(ValueError) as caught:
            part.surface_offset(ident, 1 * mm, name='Off')
        assert type(caught.value) is ValueError
        assert not isinstance(caught.value, AmbiguousFeatureName)
        assert 'could not identify' in str(caught.value)
        assert ident in str(caught.value)
        assert [node.name for node in part.features] == before
        assert 'Off' not in [node.name for node in part.features]

    def test_a_kind_outside_side_ordered_kinds_uses_the_matcher(
            self, monkeypatch):
        from kenforma.export._step import surfaces as module
        from kenforma.export.step import FeatureEvaluator

        part = _part()
        _wall(part, name='A', sketch='a')
        plane = part.offset_plane(part.XY_plane, 50 * mm)

        @part.sketch(plane, name='b')
        def edge(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (10 * mm, 0 * mm)],
                closed=False, name='span')
            return sk

        part.surface_extrude(edge, depth=10 * mm, name='B')
        part.knit(['A', 'B'], name='Sewn')
        assert part.get_feature('Sewn').kind not in module._SIDE_ORDERED_KINDS

        called = []
        real = FeatureEvaluator._matched_faces_on

        def spy(self, shape, named, node, ft):
            called.append(getattr(named, 'identifier', None))
            return real(self, shape, named, node, ft)

        monkeypatch.setattr(FeatureEvaluator, '_matched_faces_on', spy)
        ev = FeatureEvaluator(part, posed=False)
        ev.evaluate()
        sewn = (getattr(ev, '_surface_bodies', None) or {})['Sewn']
        assert module._count_faces(sewn) >= 2
        named = _Named('Sewn.side_0', 'Sewn')
        node = SimpleNamespace(name='Probe', kind='surface_offset')
        from kenforma.export._step.errors import FeatureBuildError
        with pytest.raises(FeatureBuildError, match='could not identify'):
            module._faces_on(ev, node, named, sewn)
        assert called == ['Sewn.side_0']


class TestSideIndexGuards:

    def test_duplicate_host_is_none_not_ambiguous(self):
        from kenforma.export._step.surfaces import _side_index

        part = _part()
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DuplicateFeatureNameWarning)
            _tube(part, name='Wall', sketch='tube_a')
            _tube(part, name='Wall', sketch='tube_b')
        ev = SimpleNamespace(_part=part)
        named = SimpleNamespace(identifier='Wall.side_2', created_by='Wall')
        assert _side_index(ev, named) is None
        # l39_372: an occ_ stem names one occurrence, so it is indexed.
        named = SimpleNamespace(
            identifier='Wall.occ_2.side_2', created_by='Wall')
        assert _side_index(ev, named) == 2

    def test_a_kind_outside_side_ordered_kinds_is_not_indexed(self):
        from kenforma.export._step.surfaces import (
            _SIDE_ORDERED_KINDS, _side_index,
        )

        part = _part()
        _wall(part, name='A', sketch='a')
        part.knit(['A'], name='Sewn')
        assert 'knit' not in _SIDE_ORDERED_KINDS
        ev = SimpleNamespace(_part=part)
        named = SimpleNamespace(identifier='Sewn.side_0', created_by='Sewn')
        assert _side_index(ev, named) is None
