"""#3727: a sketch resolver bug propagates; only a lookup miss is a miss.

``pattern_driven._as_sketch`` and ``Part.pattern_fill`` used to wrap
``part._resolve_sketch`` in ``except Exception`` and treat any error as
"not found". A kernel bug in the resolver (``RuntimeError``,
``TypeError``, ...) must now reach the caller; a ``LookupError`` miss
still falls back to the tree lookup by name.
"""

from __future__ import annotations

import sys

import pytest

from kenforma.geometry.pattern_driven import fill_stations
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _part():
    return Part(name='resolver', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum())


def _setup():
    part = _part()

    @part.sketch(part.XY_plane, name='Pad_sk')
    def profile(sk):
        sk.polyline([(0.0 * mm, 0.0 * mm), (5.0 * mm, 0.0 * mm),
                     (5.0 * mm, 5.0 * mm), (0.0 * mm, 5.0 * mm)],
                    name='Pad_outline')
        return sk

    pad = part.extrude(profile, depth=5.0 * mm, name='Pad')

    @part.sketch(part.XY_plane, name='region')
    def region(sk):
        sk.polyline([(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm),
                     (40.0 * mm, 40.0 * mm), (0.0 * mm, 40.0 * mm)],
                    name='box')
        sk.point(10.0 * mm, 10.0 * mm, name='A')
        sk.point(30.0 * mm, 10.0 * mm, name='B')
        return sk

    region()
    return part, pad


def _stub(part, exc):
    calls = []

    def resolve(ref):
        calls.append(ref)
        raise exc

    part._resolve_sketch = resolve
    return calls


BUGS = [RuntimeError('resolver bug'), TypeError('resolver bug'),
        AttributeError('resolver bug')]
MISSES = [LookupError('miss'), KeyError('miss')]


@pytest.mark.parametrize('exc', BUGS, ids=lambda e: type(e).__name__)
def test_pattern_fill_propagates_a_resolver_bug(exc):
    part, pad = _setup()
    calls = _stub(part, exc)
    with pytest.raises(type(exc), match='resolver bug'):
        part.pattern_fill(pad, 'region', spacing=20 * mm, name='Fill')
    assert calls
    assert part.get_feature('Fill') is None


@pytest.mark.parametrize('exc', BUGS, ids=lambda e: type(e).__name__)
def test_fill_stations_propagates_a_resolver_bug(exc):
    part, _pad = _setup()
    _stub(part, exc)
    with pytest.raises(type(exc), match='resolver bug'):
        fill_stations(part, 'region', 0.020)


@pytest.mark.parametrize('exc', BUGS, ids=lambda e: type(e).__name__)
def test_pattern_sketch_propagates_a_resolver_bug(exc):
    part, pad = _setup()
    _stub(part, exc)
    with pytest.raises(type(exc), match='resolver bug'):
        part.pattern_sketch(pad, 'region', name='AtPts')
    assert part.get_feature('AtPts') is None


@pytest.mark.parametrize('exc', BUGS, ids=lambda e: type(e).__name__)
def test_pattern_fill_own_lookup_propagates_a_resolver_bug(exc):
    # The stations pass (the resolver misses there); only the name
    # lookup inside Part.pattern_fill hits the bug, which must surface.
    part, pad = _setup()
    seen = []

    def resolve(ref):
        caller = sys._getframe(1).f_code.co_name
        seen.append(caller)
        if caller == 'pattern_fill':
            raise exc
        raise LookupError(ref)

    part._resolve_sketch = resolve
    with pytest.raises(type(exc), match='resolver bug'):
        part.pattern_fill(pad, 'region', spacing=20 * mm, name='Fill')
    assert 'pattern_fill' in seen
    assert part.get_feature('Fill') is None


@pytest.mark.parametrize('exc', MISSES, ids=lambda e: type(e).__name__)
def test_a_lookup_miss_still_falls_back_to_the_tree(exc):
    part, pad = _setup()
    calls = _stub(part, exc)
    fill = part.pattern_fill(pad, 'region', spacing=20 * mm, name='Fill')
    assert calls
    assert fill.params['sketch'] == 'region'
    assert fill.params['count'] == 9
    assert len(fill_stations(part, 'region', 0.020)) == 9
    pts = part.pattern_sketch(pad, 'region', name='AtPts')
    assert pts.params['points'] == ['A', 'B']
