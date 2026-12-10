"""route_line refuses an over-large lattice with ``search_limit``.

Two checks cap one axis at ``_LATTICE_MAX`` planes: the ``step_si`` fill
count (before the fill) and the merged axis (after it). The merged-axis
refusal names ``step_si`` when one was given, since the fill alone can
pass the cap with no obstacle. Scenes: start (0, 0, 0) heading +X, end
(1, 1, 0) arriving along -Y, radius 0.05 m, so the x axis spans
-0.2..1.2 m (1.4 m) once the bounds margin is added.
"""

import pytest

from kenforma.routing.router import _LATTICE_MAX, RouteError, route_line

R = 0.05
ARGS = ((0.0, 0.0, 0.0), (1, 0, 0), (1.0, 1.0, 0.0), (0, 1, 0))


def _route(**kw):
    return route_line(*ARGS, radius_si=R, **kw)


def _refusal(**kw):
    with pytest.raises(RouteError) as info:
        _route(**kw)
    return info.value


def _row_of_boxes(count):
    """``count`` boxes 1 m apart along x, all well clear of the route."""
    return [((1.0 * i, -3.0, -3.0), (1.0 * i + 0.3, -2.5, -2.5))
            for i in range(count)]


def test_cap_is_four_hundred_planes():
    assert _LATTICE_MAX == 400


def test_step_fill_count_over_the_cap_names_step_si():
    err = _refusal(step_si=0.003)            # floor(1.4 / 0.003) = 466
    assert err.code == 'search_limit'
    assert str(err) == (
        'route_line: step_si 0.003 gives more than 400 lattice planes '
        'on one axis; raise it.')


def test_merged_axis_over_the_cap_from_the_fill_names_step_si():
    # floor(1.4 / 0.0035) = 399 fill planes pass the first check, but the
    # port, exit and leg planes merged in take the axis past 400.
    err = _refusal(step_si=0.0035)
    assert err.code == 'search_limit'
    assert str(err) == (
        'route_line: more than 400 lattice planes on one axis; '
        'raise step_si 0.0035 or use fewer obstacles.')
    assert 'too many obstacles' not in str(err)


def test_merged_axis_over_the_cap_from_obstacles_names_obstacles():
    err = _refusal(obstacles_si=_row_of_boxes(40))
    assert err.code == 'search_limit'
    assert str(err) == (
        'route_line: more than 400 lattice planes on one axis; '
        'too many obstacles for one search.')


@pytest.mark.parametrize('kw', [
    dict(step_si=0.01),
    dict(obstacles_si=_row_of_boxes(30)),
], ids=['coarse_step', 'thirty_boxes'])
def test_under_the_cap_still_routes(kw):
    route = _route(**kw)
    assert route.length_si == pytest.approx(2.1, abs=1e-9)
