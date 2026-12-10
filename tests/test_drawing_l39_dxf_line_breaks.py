"""
tests/test_drawing_l39_dxf_line_breaks.py
=========================================
L39 #77 (l39_70 follow-up): DXF is the one backend that draws a
multi-line string as one TEXT entity per line, but ``dxf_draw_text``
split only on ``\\n``. A pasted U+2028 / U+2029 line separator was
written on the same line as the literal escape ``\\U+2028`` (what a
naive reader draws, per ``_dxf_helpers``' own note on escapes), NEL
became ``\\x85``, and a lone CR ran two lines together (``A\\rB`` read
back as ``AB``). Every Unicode line break now starts a new line, on R12
and on R2013; plain ``\\n`` text is unchanged.

Writes the DXF and reads it back with ezdxf (no viewer, no grab).

=====  ========================================  =========================================
id     mutant                                    pin
=====  ========================================  =========================================
D1     split on ``\\n`` only (main)              ``test_every_line_break_starts_a_line``,
                                                 ``test_no_escape_is_written``
D2     split on CR / LF only                     ``test_every_line_break_starts_a_line``
                                                 (U+2028, U+2029, NEL, VT, FF rows)
D3     line breaks replaced by a space           ``test_every_line_break_starts_a_line``
D4     line breaks dropped                       ``test_every_line_break_starts_a_line``
=====  ========================================  =========================================
"""

from __future__ import annotations

import pytest

ezdxf = pytest.importorskip('ezdxf', reason='ezdxf required for DXF')

from kenforma.drawing.annotation._dxf_helpers import (  # noqa: E402
    dxf2013_text_encode,
    dxf_draw_text,
)

#: Line breaks ``str.splitlines`` knows, other than ``\n`` and CR LF.
BREAKS = {
    'LS': '\u2028',
    'PS': '\u2029',
    'CR': '\r',
    'NEL': '\x85',
    'VT': '\x0b',
    'FF': '\x0c',
}

SIZE = 3.5


class _Stub:
    """What ``dxf_draw_text`` needs of a backend (as in the lettering test)."""

    def __init__(self, version):
        self.doc = ezdxf.new(version, setup=True)
        self.modelspace = self.doc.modelspace()
        if version != 'R12':
            self.encode_text = dxf2013_text_encode


def _written(tmp_path, version, text):
    backend = _Stub(version)
    dxf_draw_text(backend, 10.0, 20.0, text, size=SIZE, anchor='start')
    out = tmp_path / f'{version}.dxf'
    backend.doc.saveas(str(out))
    doc = ezdxf.readfile(str(out))
    assert not doc.audit().has_errors
    return [(e.dxf.text, round(e.dxf.insert[1], 6))
            for e in doc.modelspace().query('TEXT')]


@pytest.mark.parametrize('version', ['R12', 'R2013'])
@pytest.mark.parametrize('name', sorted(BREAKS))
def test_every_line_break_starts_a_line(tmp_path, version, name):
    rows = _written(tmp_path, version, f'NOTE 1{BREAKS[name]}NOTE 2')
    assert [text for text, _ in rows] == ['NOTE 1', 'NOTE 2']
    assert rows[0][1] - rows[1][1] == pytest.approx(SIZE * 1.4)


@pytest.mark.parametrize('version', ['R12', 'R2013'])
def test_no_escape_is_written(tmp_path, version):
    rows = _written(tmp_path, version,
                    'A\u2028B\u2029C\x85D')
    assert [text for text, _ in rows] == ['A', 'B', 'C', 'D']
    raw = (tmp_path / f'{version}.dxf').read_text(encoding='utf-8', errors='replace')
    assert '\\U+2028' not in raw and '\\U+2029' not in raw


@pytest.mark.parametrize('version', ['R12', 'R2013'])
@pytest.mark.parametrize('text, want', [
    ('A\nB', ['A', 'B']),
    ('A\r\nB', ['A', 'B']),
    ('A\n\nB', ['A', 'B']),
    ('A\n', ['A']),
    ('\u2300.375 THRU', ['%%c.375 THRU']),
])
def test_newline_text_is_unchanged(tmp_path, version, text, want):
    rows = _written(tmp_path, version, text)
    assert [t for t, _ in rows] == want


def test_a_blank_line_still_leaves_its_gap(tmp_path):
    rows = _written(tmp_path, 'R12', 'A\u2028\u2028B')
    assert [t for t, _ in rows] == ['A', 'B']
    assert rows[0][1] - rows[1][1] == pytest.approx(2 * SIZE * 1.4)
