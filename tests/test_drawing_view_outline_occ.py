"""
tests/test_drawing_view_outline_occ.py
======================================
#3972: a side view of a cylinder must keep both silhouette generators
in ``visible_outline``, and a cross-drilled hole must still produce
hidden edges.

On OCCT 7.9 and 8.0 the 2D ``OutLineVCompound`` / ``OutLineHCompound``
extractors omit generators that exist only as 3D HLR result edges.
``_polylines_for_category`` therefore also reads ``In3d=True`` and
projects those curves through the view's projector.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core not available; HLR outline tests skipped.',
    ),
]

from kenforma.color import ColorRegistry
from kenforma.drawing import OrthographicView
from kenforma.drawing.view._hidden_line import (
    _polyline_key,
    _undirected_polyline_keys,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


CYL_DIA = 50.0
CYL_RAD = CYL_DIA / 2.0
CYL_HEIGHT = 200.0
HOLE_DIA = 10.0


def _cylinder_with_cross_hole():
    """Ø50 × 200 mm cylinder, Ø10 cross-drilled through the side.

    The revolve sketch sits on YZ so the seam is at +Y (front/back in
    the front view), not on a silhouette. Both side generators are
    then true outlines rather than one outline and one sharp seam.
    """
    part = Part(
        name='cyl',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    rad = CYL_RAD * mm
    height = CYL_HEIGHT * mm
    zero = 0.0 * mm

    @part.sketch(part.YZ_plane)
    def profile(sk):
        sk.polyline(
            [(zero, zero), (rad, zero), (rad, height), (zero, height)],
            name='rect',
        )
        return sk

    part.revolve(profile, axis=part.axis.Z, angle=360 * degree, name='Cyl')
    hole_plane = part.offset_plane(part.YZ_plane, offset=rad)
    part.hole(
        plane=hole_plane,
        center=(zero, 100.0 * mm),
        kind='simple',
        size=HOLE_DIA * mm,
        through=True,
        name='CrossHole',
    )
    return part


def _revolved_tube():
    """Ø50 OD / Ø30 ID × 200 mm tube, revolved on YZ (seam off the
    front-view silhouettes)."""
    part = Part(
        name='tube',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    outer = CYL_RAD * mm
    inner = 15.0 * mm
    height = CYL_HEIGHT * mm
    zero = 0.0 * mm

    @part.sketch(part.YZ_plane)
    def wall(sk):
        sk.polyline(
            [(inner, zero), (outer, zero), (outer, height), (inner, height)],
            name='wall',
        )
        return sk

    part.revolve(wall, axis=part.axis.Z, angle=360 * degree, name='Tube')
    return part


def _vertical_outline_xs(data, *, min_span=50.0, x_tol=2.0):
    """Mean x of near-vertical visible-outline polylines at least
    ``min_span`` mm tall."""
    xs = []
    for poly in data.visible_outline:
        if len(poly) < 2:
            continue
        px = [p[0] for p in poly]
        py = [p[1] for p in poly]
        if max(py) - min(py) < min_span:
            continue
        if max(px) - min(px) > x_tol:
            continue
        xs.append(0.5 * (min(px) + max(px)))
    return xs


def test_cylinder_side_view_keeps_both_silhouette_generators():
    """Issue #3972 minimal repro: side view of Ø50 × 200 with a Ø10
    cross-hole. Both outline generators, and hidden edges from the
    hole / far-side rims."""
    view = OrthographicView(
        _cylinder_with_cross_hole(), projection='front', pos=(0.0, 0.0),
    )
    data = view.hidden_line_data()
    assert len(data.visible_outline) >= 2, (
        f'visible_outline={len(data.visible_outline)} '
        f'(sharp={len(data.visible_sharp)} hidden={len(data.hidden_sharp)}). '
        f'A cylinder side view must draw both generators.'
    )
    assert len(data.hidden_sharp) > 0, (
        'cross-drilled hole / far-side rims produced no hidden edges'
    )
    xs = _vertical_outline_xs(data)
    assert any(abs(x - CYL_RAD) < 1.0 for x in xs), xs
    assert any(abs(x + CYL_RAD) < 1.0 for x in xs), xs


def _undirected_key_set(polylines):
    keys = set()
    for pl in polylines:
        keys.update(_undirected_polyline_keys(pl))
    return keys


def test_forced_empty_2d_outline_matches_projected_silhouette_and_does_not_duplicate_sharp(
        monkeypatch):
    """Safety net: when 2D ``OutLineVCompound`` / ``OutLineHCompound``
    are empty, 3D fallback recovers the projected generators and
    must not re-emit end-circles already in sharp.

    ``OutLineVCompound3d`` can include those end-circles; they belong
    in ``visible_sharp``, not ``visible_outline``. Same for the
    hidden 3D outline vs ``hidden_sharp``.
    """
    from OCC.Core.HLRBRep import HLRBRep_HLRToShape

    part = _cylinder_with_cross_hole()
    view_2d = OrthographicView(part, projection='front', pos=(0.0, 0.0))
    data_2d = view_2d.hidden_line_data()

    monkeypatch.setattr(
        HLRBRep_HLRToShape, 'OutLineVCompound',
        lambda self, *args, **kwargs: None,
    )
    monkeypatch.setattr(
        HLRBRep_HLRToShape, 'OutLineHCompound',
        lambda self, *args, **kwargs: None,
    )
    view = OrthographicView(part, projection='front', pos=(0.0, 0.0))
    data = view.hidden_line_data()
    assert len(data.visible_outline) >= 2, (
        f'3D silhouette fallback produced visible_outline='
        f'{len(data.visible_outline)}; expected both generators'
    )
    xs = _vertical_outline_xs(data)
    assert any(abs(x - CYL_RAD) < 1.0 for x in xs), xs
    assert any(abs(x + CYL_RAD) < 1.0 for x in xs), xs
    assert _undirected_key_set(data.visible_outline) == _undirected_key_set(
        data_2d.visible_outline
    ), (
        'fallback outlines must match the 2D projected silhouettes, '
        f'got {[_polyline_key(p) for p in data.visible_outline]} vs '
        f'{[_polyline_key(p) for p in data_2d.visible_outline]}'
    )
    assert _undirected_key_set(data.visible_outline).isdisjoint(
        _undirected_key_set(data.visible_sharp)
    ), (
        'OutLineV fallback duplicated a visible_sharp polyline: '
        f'outline={[_polyline_key(p) for p in data.visible_outline]} '
        f'sharp={[_polyline_key(p) for p in data.visible_sharp]}'
    )
    # OutLineH fallback vs HCompound: a reverse/copy of an already-
    # extracted hidden_sharp edge must not re-enter hidden_sharp.
    hcompound_keys = _undirected_key_set(data_2d.hidden_sharp)
    hcompound_directed = {_polyline_key(p) for p in data_2d.hidden_sharp}
    for pl in data.hidden_sharp:
        if _polyline_key(pl) in hcompound_directed:
            continue
        assert _undirected_polyline_keys(pl).isdisjoint(hcompound_keys), (
            'OutLineH fallback duplicated a hidden_sharp polyline: '
            f'{_polyline_key(pl)}'
        )
    assert len(data.hidden_sharp) > 0


def test_revolved_tube_side_view_keeps_silhouette_outlines():
    """A hollow revolved tube is the tubular-assembly case: both
    outer generators must be outlines, not only the end circles."""
    view = OrthographicView(
        _revolved_tube(), projection='front', pos=(0.0, 0.0),
    )
    data = view.hidden_line_data()
    assert len(data.visible_outline) >= 2, (
        f'tube visible_outline={len(data.visible_outline)} '
        f'(sharp={len(data.visible_sharp)} hidden={len(data.hidden_sharp)})'
    )
    xs = _vertical_outline_xs(data)
    assert any(abs(x - CYL_RAD) < 1.0 for x in xs), xs
    assert any(abs(x + CYL_RAD) < 1.0 for x in xs), xs
    assert len(data.hidden_sharp) > 0
