"""Units… keeps a trailing ``# comment`` on the replaced units line.

#4503 Drawings LOW-1: replacing ``d.units = ...`` dropped the comment
after it. Plain tier, no Qt. Hardware is UNVERIFIED.
"""

from __future__ import annotations

import pytest

from kenforma.drawing import DimUnits
from kenforma.drawing.commands import SourceEdit, build, drawing_verbs

BLANK = """\
from kenforma.drawing import Drawing, Sheet
d = Drawing(sheet=Sheet.B())
"""


def _verb():
    return next(row for row in drawing_verbs() if row.id == 'units')


def _emit(source, **options):
    got = _verb().emit(source, **options)
    assert isinstance(got, SourceEdit), got
    return got.text


def _units_lines(text):
    return [line for line in text.splitlines() if line.startswith('d.units')]


@pytest.mark.parametrize('primary, secondary, assign', [
    ('inch', None, "d.units = _DimUnits(primary='inch')"),
    ('mm', 'inch', "d.units = _DimUnits(primary='mm', secondary='inch')"),
    ('sheet', None, 'd.units = None'),
])
def test_trailing_comment_survives_the_replace(primary, secondary, assign):
    source = BLANK + 'd.units = None  # vendor wants metric\n'
    options = {'primary': primary}
    if secondary is not None:
        options['secondary'] = secondary
    text = _emit(source, **options)
    assert _units_lines(text) == [assign + '  # vendor wants metric'], text
    build(text)


def test_comment_on_the_closing_line_of_a_multiline_call():
    source = BLANK + (
        'from kenforma.drawing import DimUnits as _DimUnits\n'
        'd.units = _DimUnits(\n'
        "    primary='inch',\n"
        ')  # customer drawing\n')
    text = _emit(source, primary='mm')
    assert _units_lines(text) == [
        "d.units = _DimUnits(primary='mm')  # customer drawing"], text
    assert "primary='inch'" not in text
    assert build(text).units == DimUnits(primary='mm')


def test_non_ascii_before_the_comment_slices_on_bytes():
    # end_col_offset counts UTF-8 bytes; a char slice would cut the
    # comment short when the value holds a non-ASCII character.
    source = BLANK + "d.units = {'µµ': None}['µµ']  # was µm\n"
    text = _emit(source, primary='inch')
    assert _units_lines(text) == [
        "d.units = _DimUnits(primary='inch')  # was µm"], text


def test_hash_inside_the_value_is_not_a_comment():
    source = BLANK + "d.units = {'#x': None}['#x']\n"
    text = _emit(source, primary='inch')
    assert _units_lines(text) == ["d.units = _DimUnits(primary='inch')"], text


def test_no_comment_and_no_trailing_newline_write_a_bare_line():
    text = _emit(BLANK + 'd.units = None', primary='inch')
    assert _units_lines(text) == ["d.units = _DimUnits(primary='inch')"], text
    assert text.endswith("d.units = _DimUnits(primary='inch')\n")
    crlf = _emit(BLANK + 'd.units = None  # keep\r\n', primary='mm')
    assert "d.units = _DimUnits(primary='mm')  # keep\n" in crlf


def test_toggling_keeps_exactly_one_comment():
    text = BLANK + 'd.units = None  # one\n'
    for primary in ('inch', 'mm', 'sheet', 'inch'):
        text = _emit(text, primary=primary)
    assert text.count('# one') == 1, text
    assert _units_lines(text) == ["d.units = _DimUnits(primary='inch')  # one"]
    assert build(text).units == DimUnits(primary='inch')


def test_lone_semicolon_is_dropped_and_its_comment_kept():
    bare = _emit(BLANK + 'd.units = None;\n', primary='inch')
    assert _units_lines(bare) == ["d.units = _DimUnits(primary='inch')"], bare
    kept = _emit(BLANK + 'd.units = None ;  # c\n', primary='inch')
    assert _units_lines(kept) == [
        "d.units = _DimUnits(primary='inch')  # c"], kept


# #4561 QA2 FU LOW: a comment on the opening line of a multi-line
# ``d.units = _DimUnits(  # note`` was dropped.

MULTI_HEAD = BLANK + 'from kenforma.drawing import DimUnits as _DimUnits\n'


def test_comment_on_the_opening_line_of_a_multiline_call():
    source = MULTI_HEAD + (
        'd.units = _DimUnits(  # customer drawing\n'
        "    primary='inch',\n"
        ')\n')
    text = _emit(source, primary='mm')
    assert _units_lines(text) == [
        "d.units = _DimUnits(primary='mm')  # customer drawing"], text
    assert build(text).units == DimUnits(primary='mm')


def test_opening_argument_and_closing_comments_keep_source_order():
    source = MULTI_HEAD + (
        'd.units = _DimUnits(  # open\n'
        "    primary='inch',  # arg\n"
        ')  # close\n')
    text = _emit(source, primary='mm')
    assert _units_lines(text) == [
        "d.units = _DimUnits(primary='mm')  # open  # arg  # close"], text
    assert text.count('#') == 3
    assert build(text).units == DimUnits(primary='mm')


def test_opening_comment_with_utf8_and_trailing_space():
    source = MULTI_HEAD + (
        'd.units = _DimUnits(\t# é😀  \n'
        "    primary='inch',\n"
        ')\n')
    text = _emit(source, primary='sheet')
    assert _units_lines(text) == ['d.units = None  # é😀'], text
    assert build(text).units is None
