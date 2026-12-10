"""l39_217 Path Mate: the OpenCASCADE edge seam on real solids.

``edge_segments`` is the only OCC call site in the Path Mate adapter
(``kenforma/ui/product_path_mate.py``). The Qt tests stub it; these pin
it on a real 40 mm box (eight corners, twelve straight edges, endpoint
and edge picks) and on an extruded circle, whose curved rim refuses a
path pick instead of being approximated. No Qt.
"""
from __future__ import annotations

import math

import pytest

pytest.importorskip('OCC.Core.BRepAdaptor')

pytestmark = pytest.mark.occ

try:
    from kenforma.ui.product_path_mate import edge_segments, resolve_local_pick
    _API = True
except ImportError:  # pragma: no cover - pre-fix pin
    _API = False

BOX_SRC = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(name='box', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline([(zero, zero), (side, zero), (side, side), (zero, side)],
                name='box_outline')
    return sk

part.extrude(outline, depth=side, name='Box')
'''

DISC_SRC = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(name='disc', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())

@part.sketch(part.XY_plane)
def outline(sk):
    centre = sk.point(0.0 * mm, 0.0 * mm, name='centre')
    sk.circle(centre, 10.0 * mm, name='rim')
    return sk

part.extrude(outline, depth=5.0 * mm, name='Disc')
'''


def _require_api():
    assert _API, 'Path Mate edge seam is missing on this pin'


def _part(source: str):
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run_source(source, '<unsaved>')
    assert result.success, result.errors
    part = getattr(result, 'part', None)
    assert part is not None, 'runner returned no part'
    return part


@pytest.fixture(scope='module')
def box_segments():
    if not _API:
        return ()
    segments, reason = edge_segments(_part(BOX_SRC))
    assert reason == '', reason
    return segments


@pytest.fixture(scope='module')
def disc_segments():
    if not _API:
        return ()
    segments, reason = edge_segments(_part(DISC_SRC))
    assert reason == '', reason
    return segments


def _key(point):
    return tuple(round(float(v), 6) for v in point)


def _length(seg):
    return math.dist(seg.start_mm, seg.end_mm)


class TestBoxEdges:
    def test_twelve_straight_40mm_edges(self, box_segments):
        _require_api()
        geometric = {frozenset((_key(s.start_mm), _key(s.end_mm)))
                     for s in box_segments}
        assert len(geometric) == 12
        assert all(s.straight for s in box_segments)
        assert all(abs(_length(s) - 40.0) < 1e-6 for s in box_segments)

    def test_eight_corners(self, box_segments):
        _require_api()
        corners = {_key(p) for s in box_segments
                   for p in (s.start_mm, s.end_mm)}
        assert corners == {(x, y, z) for x in (0.0, 40.0)
                           for y in (0.0, 40.0) for z in (0.0, 40.0)}

    def test_identifiers_are_edge_names(self, box_segments):
        _require_api()
        assert all('.edge_' in s.identifier for s in box_segments)
        assert len({s.identifier for s in box_segments}) == len(box_segments)

    def test_near_corner_resolves_to_vertex(self, box_segments):
        _require_api()
        kind, value = resolve_local_pick(box_segments, (40.0, 40.0, 39.95))
        assert kind == 'vertex'
        assert _key(value) == (40.0, 40.0, 40.0)

    def test_named_edge_resolves_to_its_endpoints(self, box_segments):
        _require_api()
        top = next(s for s in box_segments
                   if s.start_mm[2] == pytest.approx(40.0)
                   and s.end_mm[2] == pytest.approx(40.0))
        mid = tuple((a + b) / 2.0 for a, b in zip(top.start_mm, top.end_mm))
        kind, value = resolve_local_pick(box_segments, mid, top.identifier)
        assert kind == 'edge'
        assert {_key(value[0]), _key(value[1])} == {
            _key(top.start_mm), _key(top.end_mm)}


class TestCurvedEdge:
    def test_disc_rim_is_not_straight(self, disc_segments):
        _require_api()
        assert any(not s.straight for s in disc_segments)

    def test_curved_pick_refuses(self, disc_segments):
        _require_api()
        rim = next(s for s in disc_segments if not s.straight)
        kind, value = resolve_local_pick(
            disc_segments, (0.0, 10.0, 0.0), rim.identifier)
        assert (kind, value) == ('curved', rim.identifier)
