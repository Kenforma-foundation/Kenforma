"""``PartInstance.axis(direction=...)`` refuses a degenerate direction
and unitizes a huge one without overflow (#4214 Kernel review FU,
logged 2026-11-21 14:05 CST).

Before: ``_canonical_direction`` divided by a plain ``np.linalg.norm``.
A zero direction returned NaN with only a RuntimeWarning, and a huge
finite one ([1e200, 1e200, 0]) overflowed the norm to inf and stored a
zero direction. Both reached the solver as an AxisRef. The override now
goes through the same ``_unit_normal`` guard ``face(normal=...)`` uses,
with its own message, ``AXIS_DEGENERATE_DIRECTION``.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pytest

import kenforma.assembly as kasm
from kenforma.assembly import PartInstance
from kenforma.units import UnitSystem

_UNITS = UnitSystem('mm', 'degree')


def _instance(name='p'):
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'),
                        part=None, units=_UNITS)


def test_the_message_names_axis_not_face():
    assert kasm.AXIS_DEGENERATE_DIRECTION == (
        'PartInstance.axis: the direction is degenerate '
        '(zero length or not finite).')
    assert kasm.AXIS_DEGENERATE_DIRECTION != kasm.FACE_DEGENERATE_NORMAL


@pytest.mark.parametrize('direction', [
    [0.0, 0.0, 0.0],
    [0.0, 0.0, np.nan],
    [np.inf, 0.0, 0.0],
    [0.0, -np.inf, 1.0],
    np.full(3, 0.99e-12 / np.sqrt(3.0)),
])
def test_axis_refuses_a_degenerate_direction(direction):
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        with pytest.raises(ValueError) as exc:
            _instance().axis('A', direction=np.array(direction))
    assert str(exc.value) == kasm.AXIS_DEGENERATE_DIRECTION


@pytest.mark.parametrize('direction, expected', [
    ([1e200, 1e200, 0.0], [2 ** -0.5, 2 ** -0.5, 0.0]),
    ([0.0, -1e300, 0.0], [0.0, -1.0, 0.0]),
    ([1e-12, 0.0, 0.0], [1.0, 0.0, 0.0]),
    ([3.0, 4.0, 0.0], [0.6, 0.8, 0.0]),
    ([0.0, 0.0, 2.0], [0.0, 0.0, 1.0]),
])
def test_axis_unitizes_a_valid_direction(direction, expected):
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        ref = _instance().axis('A', direction=np.array(direction))
    np.testing.assert_allclose(ref.direction_local, expected, atol=1e-15)
    assert np.isfinite(ref.direction_local).all()


def test_a_canonical_axis_is_unchanged():
    ref = _instance().axis('Z')
    np.testing.assert_array_equal(ref.direction_local, [0.0, 0.0, 1.0])
    np.testing.assert_array_equal(ref.point_local, [0.0, 0.0, 0.0])


def test_a_canonical_name_with_a_zero_override_still_refuses():
    # The override wins over the name, so 'Z' cannot rescue it.
    with pytest.raises(ValueError) as exc:
        _instance().axis('Z', direction=np.zeros(3))
    assert str(exc.value) == kasm.AXIS_DEGENERATE_DIRECTION


def test_the_unknown_name_wording_is_unchanged():
    with pytest.raises(ValueError, match="Unknown axis name 'Q'"):
        _instance()._canonical_direction('Q', None)
