"""Pipe-routing M4: an over-cap axis falls back to main's lattice exactly.

#4606 QA2 N1 (MED): the face +- R fallback in ``route_line`` was only
pinned by one routed scene, so a fallback that dropped the working
bounds, the ``step_si`` fill or the range filter, or kept the
``lo - radius`` planes, left the suite green. These pins rebuild each
axis here, the way main built it before #4606 (0faf150b), and compare
it with every merged axis ``route_line`` builds. ``max_states=1`` stops
the search right after the lattice, so each pin is cheap.
"""

import math

import pytest

import kenforma.routing.router as router
from kenforma.routing import elbow_radius
from kenforma.routing.router import RouteError, route_line

CAP = 400
RADIUS = elbow_radius(2.0) * 0.0254
START, START_DIR = (0.15, 0.15, 0.15), (1, 0, 0)
END, END_DIR = (7.85, 7.85, 3.85), (-1, 0, 0)


def _room(n):
    """The #4606 K1 room: ``n`` 0.12 m boxes in a row, 8 x 8 x 4 m."""
    return [((0.4 + i * (7.0 / n), 6.0, 2.5),
             (0.4 + i * (7.0 / n) + 0.12, 6.6, 3.2)) for i in range(n)]


def _merged(values):
    out = []
    for v in sorted(values):
        if not out or v - out[-1] > 1e-9:
            out.append(v)
    return out


def _reference_axis(k, boxes, *, stub, clearance, step, face_radius):
    """One lattice axis, written from main 0faf150b (plus face +- R)."""
    grown = [(tuple(a - clearance for a in lo), tuple(b + clearance for b in hi))
             for lo, hi in boxes]
    first_min = stub + RADIUS
    mid_min = 2.0 * RADIUS
    base = {START[k], END[k],
            START[k] + START_DIR[k] * first_min,
            END[k] + END_DIR[k] * first_min}
    for lo, hi in grown:
        base.update((lo[k], hi[k]))
    vals = set(base)
    for v in base:
        vals.update((v - mid_min, v + mid_min, v - first_min, v + first_min))
    if face_radius:
        for lo, hi in grown:
            vals.update((lo[k] - RADIUS, hi[k] + RADIUS))
    margin = 2.0 * (stub + 2.0 * RADIUS)
    low, high = min(base) - margin, max(base) + margin
    vals = {v for v in vals if low <= v <= high}
    vals.update((low, high))
    if step is not None:
        count = int(math.floor((high - low) / step))
        vals.update(low + i * step for i in range(count + 1))
    return _merged(vals)


def _expected_merges(boxes, *, stub, clearance, step):
    """The merged axes route_line must build, in order, and the refusal."""
    out = []
    for k in range(3):
        full = _reference_axis(k, boxes, stub=stub, clearance=clearance,
                               step=step, face_radius=True)
        out.append(full)
        if len(full) <= CAP:
            continue
        main = _reference_axis(k, boxes, stub=stub, clearance=clearance,
                               step=step, face_radius=False)
        out.append(main)
        if len(main) > CAP:
            return out, 'lattice'
    return out, 'states'


def _built_axes(monkeypatch, boxes, *, stub, clearance, step):
    seen = []
    real = router._merge

    def spy(values):
        merged = real(values)
        seen.append(list(merged))
        return merged

    monkeypatch.setattr(router, '_merge', spy)
    with pytest.raises(RouteError) as err:
        route_line(START, START_DIR, END, END_DIR, radius_si=RADIUS,
                   obstacles_si=boxes, clearance_si=clearance,
                   stub_si=stub, step_si=step, max_states=1)
    assert err.value.code == 'search_limit'
    which = 'lattice' if 'lattice planes' in str(err.value) else 'states'
    return seen, which


_room_cache = {n: _room(n) for n in (33, 38, 45)}

# (boxes, stub, clearance, step); the fallback fires on x in the first
# eight, stays under the cap in the stub 0 rows, and refuses in the rest.
CASES = [
    (33, 0.05, 0.04, None), (33, 0.1, 0.0, None),
    (33, 0.05, 0.04, 0.25), (33, 0.1, 0.04, 0.5),
    (38, 0.05, 0.0, None), (38, 0.1, 0.04, None),
    (33, 0.05, 0.0, 0.5), (38, 0.05, 0.04, None),
    (33, 0.0, 0.04, None), (33, 0.0, 0.0, 0.25),
    (38, 0.0, 0.04, None),
    (38, 0.05, 0.04, 0.25), (38, 0.0, 0.0, 0.5),
    (45, 0.05, 0.04, None), (45, 0.0, 0.0, None),
]


@pytest.mark.parametrize('n, stub, clearance, step', CASES)
def test_every_merged_axis_equals_main_with_or_without_face_radius(
        monkeypatch, n, stub, clearance, step):
    boxes = _room_cache[n]
    want, refusal = _expected_merges(boxes, stub=stub, clearance=clearance,
                                     step=step)
    got, which = _built_axes(monkeypatch, boxes, stub=stub,
                             clearance=clearance, step=step)
    assert [len(a) for a in got] == [len(a) for a in want]
    for g, w in zip(got, want):
        assert g == pytest.approx(w, abs=1e-12)
    assert which == refusal


def test_cases_cover_fallback_step_and_refusal():
    """Guard: the table above really exercises each branch."""
    fell_back, with_step, refused, under = set(), set(), set(), set()
    for n, stub, clearance, step in CASES:
        want, refusal = _expected_merges(_room_cache[n], stub=stub,
                                         clearance=clearance, step=step)
        if len(want) > 3 or refusal == 'lattice':
            if refusal == 'states':
                fell_back.add((n, stub, clearance, step))
                if step is not None:
                    with_step.add((n, stub, clearance, step))
            else:
                refused.add((n, stub, clearance, step))
        else:
            under.add((n, stub, clearance, step))
    assert len(fell_back) >= 6 and len(with_step) >= 3
    assert len(refused) >= 3 and len(under) >= 3


@pytest.mark.parametrize('n, stub, clearance, step', CASES)
def test_refuses_on_the_lattice_cap_exactly_where_main_did(
        n, stub, clearance, step):
    """Main (0faf150b) refused iff a face-radius-free axis passed the cap."""
    boxes = _room_cache[n]
    main_refused = any(
        len(_reference_axis(k, boxes, stub=stub, clearance=clearance,
                            step=step, face_radius=False)) > CAP
        for k in range(3))
    try:
        route_line(START, START_DIR, END, END_DIR, radius_si=RADIUS,
                   obstacles_si=boxes, clearance_si=clearance, stub_si=stub,
                   step_si=step, max_states=1)
    except RouteError as err:
        assert err.code == 'search_limit'
        assert ('lattice planes' in str(err)) == main_refused
    else:
        pytest.fail('max_states=1 should stop every case')
