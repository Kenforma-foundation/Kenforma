"""
tests/test_drawing_dxf_linetypes.py
====================================
A DXF may not name a linetype its own file does not define.

R12 linetypes are *named* at the point of use — an entity carries the
string ``'HIDDEN'``, and the file's ``LTYPE`` table is supposed to say
what that means. Nothing in the format stops the two from disagreeing,
and nothing raises when they do: a reader that cannot resolve the name
falls back to continuous, so hidden geometry comes out solid and
indistinguishable from visible.

That is what shipped. ``_LINETYPE_FOR_CATEGORY`` named ``'HIDDEN'`` for
both hidden categories, above a comment claiming these were the
linetypes ``ezdxf.new(setup=True)`` installs. It installs ``Continuous``,
``CENTER``, ``DASHED``, ``DASHDOT``, ``DOT``, ``PHANTOM`` and
``DIVIDE`` — not ``HIDDEN``. Four of the five shipped sheets carried a
dangling reference: 22 entities on ``bracket_gdt``, 14 on
``coffee_mug``, 12 on ``gusset_weldment``, 55 on ``starfighter_wing``.
``bracket`` has no hidden edges, which is the only reason it was clean.

Why no test caught it
---------------------
The DXF tests asserted the entities a sheet produces — counts, widths,
coordinates, ``$ACADVER`` — all of which were right. The reference was
right too, in the sense of being the string the backend meant to write.
Only the *pair* was wrong, and nothing looked at the pair.

Nor would looking have helped: ezdxf's matplotlib viewer draws a
width-carrying ``POLYLINE`` as a filled band, which cannot be dashed, so
a hidden polyline renders solid there whether or not the linetype
resolves. The one entity that showed the difference was the ``CIRCLE``,
which carries no width. The file is the evidence here, not the picture.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

ezdxf = pytest.importorskip('ezdxf', reason='ezdxf required for the DXF backend')
pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.drawing.backend._styles import DASH_HIDDEN
from kenforma.drawing.backend.dxf import _dxf_pattern

DRAWINGS = Path(__file__).parent.parent / 'drawings'
SHEETS = sorted(
    p.stem for p in DRAWINGS.glob('*.kendraw')
    if not p.name.startswith('.'))


def _export(name, tmp_path):
    from kenforma.drawing._runner import draw_kendraw_file

    out = tmp_path / f'{name}.dxf'
    result = draw_kendraw_file(DRAWINGS / f'{name}.kendraw', out=out,
                               backend='dxf')
    assert result.success, result.errors
    return ezdxf.readfile(str(out))


@pytest.mark.parametrize('name', SHEETS)
def test_every_linetype_named_is_defined(name, tmp_path):
    """The invariant, on every shipped sheet.

    Written as "every name resolves" rather than "HIDDEN exists" so it
    also covers ``CENTER`` and anything a later category adds — the next
    dangling name should fail here without anyone remembering to add a
    case for it.
    """
    doc = _export(name, tmp_path)
    defined = {lt.dxf.name for lt in doc.linetypes}
    dangling = {
        entity.dxf.linetype
        for entity in doc.modelspace()
        if entity.dxf.hasattr('linetype') and entity.dxf.linetype
        and entity.dxf.linetype not in defined
    }
    assert not dangling, (
        f'{name}.dxf names undefined linetype(s) {sorted(dangling)}; '
        f'defined: {sorted(defined)}')


def test_the_hidden_dash_is_the_one_the_other_backends_draw(tmp_path):
    """SVG, PDF and TikZ dash a hidden line from ``_styles``' own
    ``DASH_HIDDEN``. Borrowing ezdxf's ``DASHED`` would have resolved the
    name and drawn a different-length dash than the sheet beside it."""
    doc = _export('coffee_mug', tmp_path)
    pattern = [t.value for t in doc.linetypes.get('HIDDEN').pattern_tags.tags
               if t.code in (40, 49)]
    assert pattern == pytest.approx(_dxf_pattern(DASH_HIDDEN))


def test_the_dash_conversion_matches_the_styles_string():
    """``'2.1 1.05'`` — 2.1 mm on, 1.05 mm off — becomes DXF's
    ``[total, dash, -gap]``. Pinned because the sign convention is the
    part that is easy to get backwards and impossible to see."""
    assert _dxf_pattern('2.1 1.05') == pytest.approx([3.15, 2.1, -1.05])
    assert _dxf_pattern('4 2 1 2') == pytest.approx([9.0, 4.0, -2.0, 1.0, -2.0])
