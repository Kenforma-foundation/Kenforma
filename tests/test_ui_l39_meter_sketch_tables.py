"""l39_424: a bare ``import meter`` sketch reads overlays and DXF in metres.

#4429 UXC FU: ``sketch_constraint._M_PER_UNIT`` and
``dxf_import_source._M_PER_UNIT`` had ``'m'`` (the ``meter as m`` alias)
but not ``'meter'``. In a bare ``from kenforma.units import meter`` file
the overlay points had no uv (Fillet / Offset could not find them), the
radius warning read ``R 25 meter`` for a 0.025 m radius, and a 25 mm
DXF line imported as ``25.0 * meter`` (1000x too long).
"""
from __future__ import annotations

import math

import ezdxf
import pytest

from kenforma.runner import KenformaRunner
from kenforma.sketch import SketchLine
from kenforma.ui.dxf_import_source import (
    _qty, dxf_import_edits, pick_in_metres,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayPoint, _radius_unit_label, overlay_entities,
)
from kenforma.ui.sketch_on_plane import place_on_standard

HEADERS = {
    'meter': 'from kenforma.units import meter, degree',
    'm': 'from kenforma.units import meter as m, degree',
}


def _sketch(unit):
    return (
        HEADERS[unit] + "\n"
        "from kenforma.part import Part\n\n"
        "part = Part(name='plate')\n\n"
        "@part.sketch(part.XY_plane)\n"
        "def sketch(sk):\n"
        f"    A = sk.point(0.0 * {unit}, 0.0 * {unit}, name='A')\n"
        f"    B = sk.point(0.05 * {unit}, 0.0 * {unit}, name='B')\n"
        f"    C1 = sk.circle(B, 0.02 * {unit}, name='C1')\n"
        "    return sk\n")


def _part(unit):
    return (
        HEADERS[unit] + "\n"
        "from kenforma.part import Part\n\n"
        "part = Part(name='plate')\n\n"
        "@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        "    return sk\n")


def _close(a, b):
    return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-15)


@pytest.mark.parametrize('unit', ['meter', 'm'])
def test_meter_overlay_points_have_si_uv(unit):
    ents = overlay_entities(_sketch(unit), place_on_standard('xy'))
    assert not isinstance(ents, Refusal), ents
    by = {getattr(e, 'name', ''): e for e in ents}
    b = by['B']
    assert isinstance(b, OverlayPoint)
    assert b.uv is not None and _close(b.uv[0], 0.05) and _close(b.uv[1], 0)
    c = by['C1']
    assert isinstance(c, OverlayCircle)
    assert c.radius is not None and _close(c.radius, 0.02)
    assert c.center_uv is not None and _close(c.center_uv[0], 0.05)


@pytest.mark.parametrize('metres, unit, want', [
    (0.025, 'meter', 'R 0.025 m'),
    (0.025, 'm', 'R 0.025 m'),
    (0.025, 'mm', 'R 25 mm'),
    (25e-6, 'um', 'R 25 \u00b5m'),
    (0.0254, 'inch', 'R 1 in'),
])
def test_radius_label_in_a_meter_file(metres, unit, want):
    assert _radius_unit_label(metres, unit) == want


def test_dxf_literal_and_pick_are_metres():
    assert _qty(0.025, 'meter') == '0.025 * meter'
    assert _qty(0.025, 'm') == '0.025 * m'
    assert _qty(0.025, 'mm') == '25.0 * mm'
    assert _qty(25e-6, 'um') == '25.0 * um'
    x, y = pick_in_metres(0.025, 0.05, 'meter')
    assert _close(x, 0.025) and _close(y, 0.05)
    x, y = pick_in_metres(25, 50, 'mm')
    assert _close(x, 0.025) and _close(y, 0.05)


@pytest.mark.parametrize('unit', ['meter', 'm'])
def test_dxf_import_into_meter_sketch_builds_metres(tmp_path, unit):
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4  # millimetres
    doc.modelspace().add_line((0, 0), (25, 0))
    path = tmp_path / 'in.dxf'
    doc.saveas(path)
    got = dxf_import_edits(_part(unit), 'profile', path, units='mm',
                           layer=None)
    assert not isinstance(got, Refusal), got
    assert f'0.025 * {unit}' in got.text, got.text
    assert f'25.0 * {unit}' not in got.text
    result = KenformaRunner(build_idle_sketches=True).run_source(got.text)
    assert result.success, result.errors
    sketch = next(s for (f, _p), s in result.idle_sketches.items()
                  if f == 'profile')
    lines = [e for e in sketch.entities if isinstance(e, SketchLine)]
    assert len(lines) == 1
    a, b = lines[0].start, lines[0].end
    length = math.hypot(float(b.x) - float(a.x), float(b.y) - float(a.y))
    assert _close(length, 0.025), length
