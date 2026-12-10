"""
tests/test_drawing_named_view_convention.py
==========================================
The named-view convention, pinned by literals.

Andrew's ruling of 2026-09-27: FreeCAD / NX / Fusion Z-up. It is the
2026-09-07 table rotated 180° about world Z, ``(x, y, z) → (−x, −y, z)``.
Z stays up and handedness is kept. ``look`` is the direction from the
eye toward the part, the same sense ``PROJECTION_DIRECTIONS`` stores.

Nothing in this file is built from ``PROJECTION_DIRECTIONS`` or from
``VIEW_UP``. Both the new row and the 2026-09-07 row are written out,
and the property test is that one is the other turned 180° about Z.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.view._hidden_line import screen_right
from kenforma.drawing.view.orthographic import PROJECTION_DIRECTIONS


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _unit(v):
    length = math.sqrt(sum(c * c for c in v))
    return tuple(c / length for c in v)


def _rot180_z(v):
    """``(x, y, z) → (−x, −y, z)``."""
    return (-v[0], -v[1], v[2])


def _screen_up(look):
    """``normalize(screen-right × look)``, the sheet's up."""
    return _unit(_cross(_unit(screen_right(look)), look))


_S3 = math.sqrt(3.0)
_S2 = math.sqrt(2.0)
_S6 = math.sqrt(6.0)

#: 2026-09-27. Float literals, not read from the product table.
NEW = {
    'front':  {'look': (0.0,  1.0,  0.0),
               'right': (1.0,  0.0,  0.0),
               'up':    (0.0,  0.0,  1.0)},
    'back':   {'look': (0.0, -1.0,  0.0),
               'right': (-1.0, 0.0,  0.0),
               'up':    (0.0,  0.0,  1.0)},
    'right':  {'look': (-1.0, 0.0,  0.0),
               'right': (0.0,  1.0,  0.0),
               'up':    (0.0,  0.0,  1.0)},
    'left':   {'look': (1.0,  0.0,  0.0),
               'right': (0.0, -1.0,  0.0),
               'up':    (0.0,  0.0,  1.0)},
    'top':    {'look': (0.0,  0.0, -1.0),
               'right': (1.0,  0.0,  0.0),
               'up':    (0.0,  1.0,  0.0)},
    'bottom': {'look': (0.0,  0.0,  1.0),
               'right': (1.0,  0.0,  0.0),
               'up':    (0.0, -1.0,  0.0)},
    'iso':    {'look': (-1.0 / _S3,  1.0 / _S3, -1.0 / _S3),
               'right': (1.0 / _S2,  1.0 / _S2,  0.0),
               'up':    (-1.0 / _S6, 1.0 / _S6,  2.0 / _S6)},
}

#: 2026-09-07, the table this one replaced. Same literals, not derived.
OLD = {
    'front':  {'look': (0.0, -1.0,  0.0),
               'right': (-1.0, 0.0,  0.0),
               'up':    (0.0,  0.0,  1.0)},
    'back':   {'look': (0.0,  1.0,  0.0),
               'right': (1.0,  0.0,  0.0),
               'up':    (0.0,  0.0,  1.0)},
    'right':  {'look': (1.0,  0.0,  0.0),
               'right': (0.0, -1.0,  0.0),
               'up':    (0.0,  0.0,  1.0)},
    'left':   {'look': (-1.0, 0.0,  0.0),
               'right': (0.0,  1.0,  0.0),
               'up':    (0.0,  0.0,  1.0)},
    'top':    {'look': (0.0,  0.0, -1.0),
               'right': (-1.0, 0.0,  0.0),
               'up':    (0.0, -1.0,  0.0)},
    'bottom': {'look': (0.0,  0.0,  1.0),
               'right': (-1.0, 0.0,  0.0),
               'up':    (0.0,  1.0,  0.0)},
    'iso':    {'look': (1.0 / _S3, -1.0 / _S3, -1.0 / _S3),
               'right': (-1.0 / _S2, -1.0 / _S2, 0.0),
               'up':    (1.0 / _S6, -1.0 / _S6,  2.0 / _S6)},
}

# The stored iso look is (−1,+1,−1)/√3 rounded to 4 d.p., the same
# rounding the 2026-09-07 row used. Axis-aligned rows are exact.
_ISO_ABS = 1e-4


def _drawing_row(name):
    look = tuple(float(c) for c in PROJECTION_DIRECTIONS[name])
    right = _unit(screen_right(look))
    return {'look': look, 'right': right, 'up': _screen_up(look)}


class TestTheNamedViewsAreTheFreeCADTable:
    @pytest.mark.parametrize('name', tuple(NEW))
    def test_look_screen_right_and_screen_up(self, name):
        got = _drawing_row(name)
        tol = _ISO_ABS if name == 'iso' else 0.0
        for key in ('look', 'right', 'up'):
            assert got[key] == pytest.approx(NEW[name][key], abs=tol), (
                f'{name} {key}: drawing side {got[key]}, '
                f'2026-09-27 literal {NEW[name][key]}')


class TestItIsTheOldTableTurned180AboutZ:
    @pytest.mark.parametrize('name', tuple(NEW))
    def test_each_row_is_the_2026_09_07_row_rotated(self, name):
        got = _drawing_row(name)
        tol = _ISO_ABS if name == 'iso' else 0.0
        for key in ('look', 'right', 'up'):
            turned = _rot180_z(OLD[name][key])
            assert got[key] == pytest.approx(turned, abs=tol), (
                f'{name} {key}: drawing side {got[key]} is not the '
                f'2026-09-07 literal {OLD[name][key]} mapped by '
                f'(x, y, z) → (−x, −y, z)')
            # The two literal tables agree with each other, independent
            # of whatever the code currently returns.
            assert NEW[name][key] == pytest.approx(turned, abs=1e-12)


class TestARawLookKeepsItsWorldMeaning:
    """A user ``look_dir`` is not renamed. A look along Z uses the same
    up as the top and bottom rows, including when it is not the unit
    key and when float noise keeps it off the key."""

    def test_an_off_axis_look_still_takes_world_z_as_up(self):
        look = (0.2, 0.3, 0.4)
        # look × +Z = (ly, −lx, 0), written out rather than computed
        # from a helper the product could change.
        assert screen_right(look) == pytest.approx((0.3, -0.2, 0.0))

    def test_plus_z_points_the_same_way_as_the_bottom_row(self):
        # (0, 0, 2) is not the key (0, 0, 1). Bottom's up is (0, −1, 0),
        # so the cross is (2, 0, 0): the same way as the table row.
        assert screen_right((0.0, 0.0, 1.0)) == (1.0, 0.0, 0.0)
        assert screen_right((0.0, 0.0, 2.0)) == (2.0, 0.0, 0.0)

    def test_minus_z_points_the_same_way_as_the_top_row(self):
        # Top's up is (0, +1, 0). (0, 0, −2) × that up is (2, 0, 0).
        assert screen_right((0.0, 0.0, -1.0)) == (1.0, 0.0, 0.0)
        assert screen_right((0.0, 0.0, -2.0)) == (2.0, 0.0, 0.0)

    def test_a_near_axis_look_matches_the_top_row(self):
        # Noise that used to miss VIEW_UP and draw the top view
        # rotated 180°. The direction is the top row's screen-right.
        assert screen_right((1e-12, 0.0, -1.0)) == pytest.approx(
            (1.0, 0.0, 0.0), abs=1e-9)
        assert screen_right((1e-17, 0.0, -0.9999999999999999)) == pytest.approx(
            (1.0, 0.0, 0.0), abs=1e-9)
