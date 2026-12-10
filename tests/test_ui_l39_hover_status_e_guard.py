"""l39_425: pin the exponent guard in the sketch hover readout.

#4436 FU (test-only): ``_format_mm`` names a sub-millimetre size in µm
with ``'.3g'``, but below 1e-4 µm ``'.3g'`` switches to exponent form
(``'1e-05'``). The guard falls back to the millimetre readout so the
status never reads ``R 1e-05 µm``. Nothing pinned that guard, so a
mutant that drops it survived the #4436 suite.
"""
from __future__ import annotations

import pytest

from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine
from kenforma.ui.sketch_entity_feedback import hover_status

MU = '\u00b5m'


def _circle(radius):
    return OverlayCircle('C1', 'P', radius=radius, center_uv=(0.0, 0.0))


def _line(length):
    return OverlayLine('L1', 'A', 'B', (0.0, 0.0), (length, 0.0))


@pytest.mark.parametrize('metres', [1e-11, 5e-11, 9.99e-11, 1e-14])
def test_circle_below_the_exponent_threshold_reads_mm(metres):
    got = hover_status(_circle(metres), 'circle')
    assert got == 'Circle C1: R 0.0 mm', got
    assert 'e-' not in got


@pytest.mark.parametrize('metres', [1e-11, 5e-11])
def test_line_below_the_exponent_threshold_reads_mm(metres):
    got = hover_status(_line(metres), 'line')
    assert got == 'Line L1: 0.0 mm', got


@pytest.mark.parametrize('metres, want', [
    (1e-10, f'R 0.0001 {MU}'),
    (4e-10, f'R 0.0004 {MU}'),
])
def test_just_above_the_threshold_still_names_um(metres, want):
    assert hover_status(_circle(metres), 'circle') == f'Circle C1: {want}'


def test_zero_radius_reads_mm():
    assert hover_status(_circle(0.0), 'circle') == 'Circle C1: R 0.0 mm'
