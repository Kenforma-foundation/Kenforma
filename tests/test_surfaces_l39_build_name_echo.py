"""l39_420: build-time surface refusals echo a bounded surface name.

#4431 UXC LOW (pre-existing): the build-time formatters in
``kenforma/export/_step/surfaces.py`` put a raw surface, tool, sketch or
new-surface name into the refusal, so a 200-character name made a
250-character message. Those fields now go through ``_name_echo`` (40
characters, cut with U+2026), as the API-time refusals in
``kenforma/part/surfaces.py`` already do. A short name echoes unchanged.
A non-str name at the four ``if not`` guards (``None``) is not passed to
``_name_echo``; the sentence matches main (``{x!r}`` of the raw value).

Not in this write set: the ``{name}`` field (it is quoted by the template,
so it needs a non-repr cut) and the ``old=`` / ``face=`` / ``edge=`` ids
(the #4431 MED: the cut must keep the ``.top`` / ``.e3`` suffix).
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.part import Material, Part  # noqa: E402
from kenforma.part.surfaces import (  # noqa: E402
    SURFACE_NAME_ECHO_MAX, _name_echo,
)
from kenforma.units import UnitSystem, degree, mm  # noqa: E402

LONG = 'W' * 200
LONG_C = 'C' * 200


def _part():
    return Part(name='sheet', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum())


def _evaluate(part):
    from kenforma.export.step import FeatureEvaluator
    return FeatureEvaluator(part, posed=False).evaluate()


def _s():
    import kenforma.part.surfaces as s
    return s


def _wall(part, name):
    @part.sketch(part.XY_plane, name='edge')
    def edge(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm)],
                    closed=False, name='span')
        return sk
    return part.surface_extrude(edge, depth=10 * mm, name=name)


def _cutter(part, name, x=50):
    plane = part.offset_plane(part.YZ_plane, x * mm)

    @part.sketch(plane, name='cut')
    def outline(sk):
        h = 40 * mm
        sk.polyline([(-h, -h), (h, -h), (h, h), (-h, h)])
        return sk
    return part.planar_surface(outline, name=name)


def _circle_tool(part, name):
    @part.sketch(part.YZ_plane, name='circ')
    def circ(sk):
        sk.circle(sk.point(0 * mm, 5 * mm), 5 * mm)
        return sk
    return part.surface_extrude(circ, depth=10 * mm, name=name)


def _keep(x):
    return (x * mm, 0 * mm, 5 * mm)


def _refusal(fn):
    with pytest.raises(Exception) as exc:
        fn()
    return str(exc.value)


def test_long_echo_is_bounded():
    echo = repr(_name_echo(LONG))
    assert len(echo) == SURFACE_NAME_ECHO_MAX + 2
    assert echo.endswith("\u2026'")


@pytest.mark.parametrize('wall, cutter', [
    (LONG, 'Cutter'), ('Wall', LONG_C), (LONG, LONG_C)])
def test_trim_no_intersect_bounds_surf_and_tool(wall, cutter):
    part = _part()
    w = _wall(part, wall)
    c = _cutter(part, cutter)
    msg = _refusal(lambda: (part.surface_trim(w, c, keep=_keep(5),
                                              name='Trim'),
                            _evaluate(part)))
    assert msg == _s().TRIM_NO_INTERSECT.format(
        name='Trim', surf=_name_echo(wall), tool=_name_echo(cutter))
    assert LONG not in msg and LONG_C not in msg
    if wall == 'Wall':
        assert "'Wall'" in msg
    if cutter == 'Cutter':
        assert "'Cutter'" in msg


def test_trim_nonplanar_tool_bounds_tool():
    part = _part()
    w = _wall(part, 'Wall')
    c = _circle_tool(part, LONG)
    msg = _refusal(lambda: (part.surface_trim(w, c, keep=_keep(5),
                                              name='Trim'),
                            _evaluate(part)))
    assert msg == _s().TRIM_NONPLANAR_TOOL.format(
        name='Trim', tool=_name_echo(LONG))
    assert LONG not in msg and '\u2026' in msg


@pytest.mark.parametrize('sketch', ['edge', LONG])
def test_planar_surface_open_bounds_sketch(sketch):
    from kenforma.export.step import FeatureBuildError
    part = _part()

    @part.sketch(part.XY_plane, name=sketch)
    def edge(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm)],
                    closed=False, name='span')
        return sk
    part.planar_surface(edge, name='Cap')
    with pytest.raises(FeatureBuildError) as exc:
        _evaluate(part)
    msg = str(exc.value)
    assert msg == _s().PLANAR_SURFACE_OPEN.format(
        name='Cap', sketch=_name_echo(sketch))
    assert (LONG in msg) is False


def test_replace_no_intersect_bounds_new():
    part = _part()

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk
    part.extrude(outline, depth=10 * mm, name='Boss')

    @part.sketch(part.XZ_plane, name='away_sk')
    def away(sk):
        sk.polyline([(0 * mm, 20 * mm), (10 * mm, 20 * mm)],
                    closed=False, name='away_pl')
        return sk
    cutter = part.surface_extrude(away, depth=10 * mm, direction='+Y',
                                  name=LONG)
    msg = _refusal(lambda: (part.replace_face('Boss.top', cutter,
                                              name='Miss'),
                            _evaluate(part)))
    assert msg == _s().REPLACE_NO_INTERSECT.format(
        name='Miss', old='Boss.top', new=_name_echo(LONG))
    assert LONG not in msg and "'Boss.top'" in msg


def _tube(part, name):
    @part.sketch(part.XY_plane, name='tube')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk
    return part.surface_extrude(outline, depth=20 * mm, name=name)


@pytest.mark.parametrize('wall', ['Wall', LONG])
def test_extend_stale_bounds_surface(wall):
    from kenforma.export._step.errors import FeatureBuildError
    part = _part()
    w = _wall(part, wall)
    node = part.surface_extend(w, [f'{wall}.side_0.edge_0'], 5 * mm,
                               name='Ext')
    node.params['n_faces'] = 2
    with pytest.raises(FeatureBuildError) as caught:
        _evaluate(part)
    msg = str(caught.value)
    assert msg == _s().EXTEND_STALE.format(
        name='Ext', got=1, surface=_name_echo(wall), want=2)
    assert LONG not in msg


def test_extend_shared_edge_bounds_surface():
    part = _part()
    w = _tube(part, LONG)
    ident = f'{LONG}.side_0.edge_0'
    msg = _refusal(lambda: (part.surface_extend(w, [ident], 5 * mm,
                                                name='Ext'),
                            _evaluate(part)))
    assert msg == _s().EXTEND_SHARED_EDGE.format(
        name='Ext', edge=ident, surface=_name_echo(LONG))
    assert '\u2026' in msg


def test_trim_tool_none_matches_main():
    from kenforma.export._step.errors import FeatureBuildError
    part = _part()
    w = _wall(part, 'Wall')
    c = _cutter(part, 'Cutter', x=10)
    node = part.surface_trim(w, c, keep=_keep(5), name='Trim')
    node.params['trim_tool'] = None
    with pytest.raises(FeatureBuildError) as caught:
        _evaluate(part)
    assert str(caught.value) == _s().TRIM_NO_TOOL.format(
        name='Trim', tool=None)


def test_trim_surface_none_matches_main():
    from kenforma.export._step.errors import FeatureBuildError
    part = _part()
    w = _wall(part, 'Wall')
    c = _cutter(part, 'Cutter', x=10)
    node = part.surface_trim(w, c, keep=_keep(5), name='Trim')
    node.params['surface'] = None
    with pytest.raises(FeatureBuildError) as caught:
        _evaluate(part)
    assert str(caught.value) == _s().TRIM_NO_SURFACE.format(
        name='Trim', surface=None)


def test_extend_surface_none_matches_main():
    from kenforma.export._step.errors import FeatureBuildError
    part = _part()
    w = _wall(part, 'Wall')
    node = part.surface_extend(w, ['Wall.side_0.edge_0'], 5 * mm,
                               name='Ext')
    node.params['surface'] = None
    with pytest.raises(FeatureBuildError) as caught:
        _evaluate(part)
    assert str(caught.value) == _s().EXTEND_NO_SURFACE.format(
        name='Ext', surface=None)


def test_replace_surface_none_matches_main():
    from kenforma.export._step.errors import FeatureBuildError
    part = _part()

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk
    part.extrude(outline, depth=10 * mm, name='Boss')

    @part.sketch(part.XZ_plane, name='away_sk')
    def away(sk):
        sk.polyline([(0 * mm, 20 * mm), (10 * mm, 20 * mm)],
                    closed=False, name='away_pl')
        return sk
    cutter = part.surface_extrude(away, depth=10 * mm, direction='+Y',
                                  name='Cutter')
    node = part.replace_face('Boss.top', cutter, name='Miss')
    node.params['surface'] = None
    with pytest.raises(FeatureBuildError) as caught:
        _evaluate(part)
    assert str(caught.value) == _s().REPLACE_NO_SURFACE.format(
        name='Miss', surface=None)
