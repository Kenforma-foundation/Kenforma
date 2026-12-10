"""Drawing source edits keep the file's own line ends.

UI's #4570 review LOW: on a CRLF ``.kendraw``, Units… and every
inserted drawing verb wrote their new lines with bare LF, so the file
ended up with mixed line endings. Inserted and replaced lines now take
the file's first line end (CRLF, CR or LF). Plain tier, no Qt.
Hardware is UNVERIFIED.
"""

from __future__ import annotations

import re

import pytest

from kenforma.drawing import DimUnits
from kenforma.drawing.commands import (
    SourceEdit, apply_edit, build, drawing_verbs, _line_end,
)

HEAD = [
    'from kenforma.drawing import Drawing, Sheet',
    'd = Drawing(sheet=Sheet.B())',
]
EOLS = ['\r\n', '\r', '\n']
_ENDS = re.compile(r'\r\n|\r|\n')


def _src(lines, eol, *, final=True):
    text = eol.join(lines)
    return text + eol if final else text


def _ends(text):
    return set(_ENDS.findall(text))


def _units(source, **options):
    verb = next(row for row in drawing_verbs() if row.id == 'units')
    got = verb.emit(source, **options)
    assert isinstance(got, SourceEdit), got
    return got.text


def _norm(text):
    return _ENDS.sub('\n', text)


@pytest.mark.parametrize('eol', EOLS, ids=repr)
def test_line_end_is_the_first_one(eol):
    assert _line_end(_src(HEAD, eol)) == eol
    assert _line_end('a = 1') == '\n'
    assert _line_end('') == '\n'
    assert _line_end('a = 1\r\nb = 2\n') == '\r\n'


@pytest.mark.parametrize('eol', EOLS, ids=repr)
def test_units_replace_keeps_line_ends(eol):
    source = _src(HEAD + ['d.units = None  # metric'], eol)
    text = _units(source, primary='inch')
    assert _ends(text) == {eol}, repr(text)
    assert "d.units = _DimUnits(primary='inch')  # metric" + eol in text
    assert build(text).units == DimUnits(primary='inch')


@pytest.mark.parametrize('eol', EOLS, ids=repr)
def test_units_replace_multiline_keeps_line_ends(eol):
    source = _src(HEAD + [
        'from kenforma.drawing import DimUnits as _DimUnits',
        'd.units = _DimUnits(  # opening',
        "    primary='inch',",
        ')  # customer drawing',
    ], eol)
    text = _units(source, primary='mm')
    assert _ends(text) == {eol}, repr(text)
    assert "primary='inch'" not in text
    assert build(text).units == DimUnits(primary='mm')


@pytest.mark.parametrize('eol', EOLS, ids=repr)
def test_units_insert_keeps_line_ends(eol):
    source = _src(HEAD + ["d.export('a.pdf')"], eol)
    text = _units(source, primary='inch', secondary='mm')
    assert _ends(text) == {eol}, repr(text)
    assert text.endswith("d.export('a.pdf')" + eol)
    assert build(text).units == DimUnits(primary='inch', secondary='mm')


@pytest.mark.parametrize('eol', EOLS, ids=repr)
@pytest.mark.parametrize('last', [[], ["d.export('a.pdf')"]], ids=['units', 'export'])
def test_units_without_final_newline_keeps_line_ends(eol, last):
    source = _src(HEAD + ['d.units = None'] + last, eol, final=False)
    text = _units(source, primary='inch')
    assert _ends(text) == {eol}, repr(text)
    assert build(text).units == DimUnits(primary='inch')


@pytest.mark.parametrize('eol', EOLS, ids=repr)
def test_inserted_verb_keeps_line_ends(eol):
    source = _src(HEAD + ['d.annotate(', "    'x',", ')', "d.export('a.pdf')"],
                  eol)
    got = apply_edit(source, "d.revise('B')\n", summary='s')
    assert isinstance(got, SourceEdit), got
    assert _ends(got.text) == {eol}, repr(got.text)
    assert got.text.split(eol)[got.call_line - 1] == "d.revise('B')"


@pytest.mark.parametrize('eol', EOLS, ids=repr)
def test_inserted_multiline_block_keeps_line_ends(eol):
    source = _src(HEAD, eol, final=False)
    got = apply_edit(source, "d.revise('B')\nd.revise('C')\n", summary='s')
    assert isinstance(got, SourceEdit), got
    assert _ends(got.text) == {eol}, repr(got.text)
    assert got.text.endswith("d.revise('B')" + eol + "d.revise('C')" + eol)


@pytest.mark.parametrize('eol', ['\r\n', '\r'], ids=repr)
def test_edit_matches_the_lf_edit_line_for_line(eol):
    lines = HEAD + ['d.units = None  # metric', "d.export('a.pdf')"]
    lf = _units(_src(lines, '\n'), primary='inch', secondary='mm')
    other = _units(_src(lines, eol), primary='inch', secondary='mm')
    assert _norm(other) == lf
