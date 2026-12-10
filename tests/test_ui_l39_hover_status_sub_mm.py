"""l39_419: the sketch hover status names a sub-millimetre size.

#4430 UXC FU: ``hover_status`` formatted every length and radius as
``{metres * 1000:.1f} mm``, so a 25 um circle read ``Circle C1: R 0.0 mm``
and a 40 um line ``Line L1: 0.0 mm``. Below 1 mm the readout now names
micrometres with three significant digits; 1 mm and up is unchanged.
"""
from __future__ import annotations

import pytest

from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_entity_feedback import hover_status
from kenforma.ui.sketch_on_plane import place_on_standard

MU = '\u00b5m'


def _circle(radius):
    return OverlayCircle('C1', 'P', radius=radius, center_uv=(0.0, 0.0))


def _line(length):
    return OverlayLine('L1', 'A', 'B', (0.0, 0.0), (length, 0.0))


@pytest.mark.parametrize('metres, want', [
    (25e-6, f'R 25 {MU}'),
    (0.25e-3, f'R 250 {MU}'),
    (0.5e-6, f'R 0.5 {MU}'),
    (12.5e-6, f'R 12.5 {MU}'),
    (1e-9, f'R 0.001 {MU}'),
    (999e-6, f'R 999 {MU}'),
    (999.6e-6, 'R 1.0 mm'),
    (1e-3, 'R 1.0 mm'),
    (12.34e-3, 'R 12.3 mm'),
    (0.0254, 'R 25.4 mm'),
])
def test_circle_radius_readout(metres, want):
    assert hover_status(_circle(metres), 'circle') == f'Circle C1: {want}'


def test_arc_radius_readout():
    arc = OverlayCircle('A1', 'P', radius=25e-6, center_uv=(0.0, 0.0),
                        kind='arc')
    assert hover_status(arc, 'arc') == f'Arc A1: R 25 {MU}'


@pytest.mark.parametrize('metres, want', [
    (40e-6, f'40 {MU}'),
    (0.0, '0.0 mm'),
    (40e-3, '40.0 mm'),
])
def test_line_length_readout(metres, want):
    assert hover_status(_line(metres), 'line') == f'Line L1: {want}'


def test_a_tiny_circle_in_a_real_mm_file_names_um():
    source = (
        "from kenforma.units import mm, degree\n"
        "from kenforma.part import Part\n\n"
        "part = Part(name='plate')\n\n"
        "@part.sketch(part.XY_plane)\n"
        "def sketch(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    C1 = sk.circle(A, 0.025 * mm, name='C1')\n"
        "    return sk\n")
    ents = overlay_entities(source, place_on_standard('xy'))
    circle = next(e for e in ents if isinstance(e, OverlayCircle))
    assert hover_status(circle, 'circle') == f'Circle C1: R 25 {MU}'
