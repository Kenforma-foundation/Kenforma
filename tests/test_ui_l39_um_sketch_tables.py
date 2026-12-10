"""l39_414: micrometre sketch tables read and write µm, not millimetres.

Before this, four ``kenforma/ui`` unit tables lacked ``'um'`` and fell
back to millimetres: overlay points in a µm sketch had no uv (Fillet and
Offset refused), a radius warning read ``R 0.025 um``, a DXF import into
a µm sketch wrote ``0.025 * um`` for a 25 µm line, and Sketch Pattern /
Conic read a typed 25 as 25 mm and opened with a 10 / 20 µm default.
"""
from __future__ import annotations

import math

import ezdxf
import pytest

from kenforma.runner import KenformaRunner
from kenforma.sketch import SketchLine
from kenforma.ui import product_conic as conic
from kenforma.ui import product_sketch_pattern as pattern
from kenforma.ui.dxf_import_source import (
    _qty, dxf_import_edits, pick_in_metres,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, _radius_unit_label,
    overlay_entities,
)
from kenforma.ui.sketch_on_plane import place_on_standard

UM_SKETCH = '''\
from kenforma.units import um, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * um, 0.0 * um, name='A')
    B = sk.point(50.0 * um, 0.0 * um, name='B')
    L1 = sk.line(A, B, name='L1')
    C1 = sk.circle(B, 20.0 * um, name='C1')
    return sk
'''

UM_PART = (
    "from kenforma.units import um, degree\n"
    "from kenforma.part import Part\n\n"
    "part = Part(name='plate')\n\n"
    "@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    return sk\n"
)

TOL = 1e-12


def _close(a, b):
    return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=TOL)


# --- sketch_constraint ------------------------------------------------------

def test_um_overlay_points_have_si_uv():
    ents = overlay_entities(UM_SKETCH, place_on_standard('xy'))
    assert not isinstance(ents, Refusal), ents
    by = {getattr(e, 'name', ''): e for e in ents}
    b = by['B']
    assert isinstance(b, OverlayPoint)
    assert b.uv is not None and _close(b.uv[0], 50e-6) and _close(b.uv[1], 0)
    line = by['L1']
    assert isinstance(line, OverlayLine)
    assert line.end_uv is not None and _close(line.end_uv[0], 50e-6)
    circle = by['C1']
    assert isinstance(circle, OverlayCircle)
    assert circle.radius is not None and _close(circle.radius, 20e-6)
    assert circle.center_uv is not None and _close(circle.center_uv[0], 50e-6)


@pytest.mark.parametrize('metres, unit, want', [
    (25e-6, 'um', 'R 25 \u00b5m'),
    (0.025, 'mm', 'R 25 mm'),
    (0.0254, 'inch', 'R 1 in'),
    (0.25, 'cm', 'R 25 cm'),
])
def test_radius_label_names_the_file_unit(metres, unit, want):
    assert _radius_unit_label(metres, unit) == want


# --- dxf_import_source ------------------------------------------------------

def test_dxf_literal_and_pick_are_micrometres():
    assert _qty(25e-6, 'um') == '25.0 * um'
    assert _qty(0.025, 'mm') == '25.0 * mm'
    x, y = pick_in_metres(25, 50, 'um')
    assert _close(x, 25e-6) and _close(y, 50e-6)
    x, y = pick_in_metres(25, 50, 'mm')
    assert _close(x, 0.025) and _close(y, 0.05)


def test_dxf_import_into_um_sketch_writes_um_lengths(tmp_path):
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4  # millimetres
    doc.modelspace().add_line((0, 0), (0.025, 0))
    path = tmp_path / 'in.dxf'
    doc.saveas(path)
    got = dxf_import_edits(UM_PART, 'profile', path, units='mm', layer=None)
    assert not isinstance(got, Refusal), got
    assert '25.0 * um' in got.text, got.text
    assert '0.025 * um' not in got.text
    result = KenformaRunner(build_idle_sketches=True).run_source(got.text)
    assert result.success, result.errors
    sketch = next(s for (f, _p), s in result.idle_sketches.items()
                  if f == 'profile')
    lines = [e for e in sketch.entities if isinstance(e, SketchLine)]
    assert len(lines) == 1
    a, b = lines[0].start, lines[0].end
    length = math.hypot(float(b.x) - float(a.x), float(b.y) - float(a.y))
    assert _close(length, 25e-6), length


# --- product_sketch_pattern -------------------------------------------------

def test_pattern_spacing_typed_25_is_25_um():
    value, note = pattern.parse_spacing('25', 'um')
    assert note == '' and _close(value, 25e-6)
    value, note = pattern.parse_spacing('25', 'mm')
    assert note == '' and _close(value, 0.025)


def test_pattern_default_spacing_is_the_mm_default_in_um():
    assert pattern.default_spacing_text('um') == '10000'
    si = pattern.default_spacing_value('um') * pattern.si_per_unit('um')
    mm = pattern.default_spacing_value('mm') * pattern.si_per_unit('mm')
    assert _close(si, mm)


@pytest.mark.parametrize('unit, want', [
    ('um', '\u00b5m'), ('mm', 'mm'), ('inch', 'in'), ('cm', 'cm')])
def test_pattern_label(unit, want):
    assert pattern.unit_label(unit) == want


def test_pattern_unit_hint_names_um():
    _value, note = pattern.parse_spacing('25 um', 'um')
    assert '\u00b5m' in note and '25' in note


# --- product_conic ----------------------------------------------------------

def test_conic_typed_25_is_25_um_and_round_trips():
    value, note = conic.parse_length('25', 'Start X', 'um')
    assert note == '' and _close(value, 25e-6)
    assert conic.format_length(25e-6, 'um') == '25'
    assert conic.format_length(0.025, 'mm') == '25'


def test_conic_default_span_is_the_mm_default_in_um():
    si = conic.default_span('um') * conic.si_per_unit('um')
    mm = conic.default_span('mm') * conic.si_per_unit('mm')
    assert _close(si, mm)


@pytest.mark.parametrize('unit, want', [
    ('um', '\u00b5m'), ('mm', 'mm'), ('inch', 'in'), ('cm', 'cm')])
def test_conic_label(unit, want):
    assert conic.unit_label(unit) == want
