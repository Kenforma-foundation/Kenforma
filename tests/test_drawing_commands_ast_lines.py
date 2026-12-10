"""Drawing source edits count lines the way ``ast`` does.

QA2 FU on #4561: ``str.splitlines`` also breaks on form feed, U+2028
and other separators, so a page break or a pasted separator before
``d.units`` made Units… splice the wrong line and leave the old
assignment behind. Inserted verbs had the same shift and could land
inside the previous call. Plain tier, no Qt. Hardware is UNVERIFIED.
"""

from __future__ import annotations

import ast

import pytest

from kenforma.drawing import DimUnits
from kenforma.drawing.commands import (
    SourceEdit, _ast_lines, apply_edit, build, drawing_verbs,
)

HEAD = """\
from kenforma.drawing import Drawing, Sheet
d = Drawing(sheet=Sheet.B())
"""

SEPARATORS = ['\f', '\u2028', '\v', '\x1c', '\u2029']


def _units(source, **options):
    verb = next(row for row in drawing_verbs() if row.id == 'units')
    got = verb.emit(source, **options)
    assert isinstance(got, SourceEdit), got
    return got.text


def _units_lines(text):
    return [line for line in text.split('\n') if line.startswith('d.units')]


@pytest.mark.parametrize('sep', SEPARATORS, ids=repr)
def test_units_replace_after_a_separator_in_a_comment(sep):
    source = HEAD + f'# page{sep}break\n' + 'd.units = None  # metric\n'
    text = _units(source, primary='inch')
    assert _units_lines(text) == [
        "d.units = _DimUnits(primary='inch')  # metric"], text
    assert f'# page{sep}break\n' in text
    assert build(text).units == DimUnits(primary='inch')


@pytest.mark.parametrize('sep', ['\f', '\u2028'], ids=repr)
def test_units_replace_multiline_after_a_separator(sep):
    source = HEAD + (
        f'# a{sep}b{sep}c\n'
        'from kenforma.drawing import DimUnits as _DimUnits\n'
        'd.units = _DimUnits(\n'
        "    primary='inch',\n"
        ')  # customer drawing\n')
    text = _units(source, primary='mm')
    assert _units_lines(text) == [
        "d.units = _DimUnits(primary='mm')  # customer drawing"], text
    assert "primary='inch'" not in text
    assert build(text).units == DimUnits(primary='mm')


def test_units_replace_after_a_form_feed_page_break_line():
    source = HEAD + '\f\n' + 'd.units = None\n'
    text = _units(source, primary='inch')
    assert _units_lines(text) == ["d.units = _DimUnits(primary='inch')"], text
    assert '\f\n' in text
    assert build(text).units == DimUnits(primary='inch')


@pytest.mark.parametrize('sep', ['\f', '\u2028'], ids=repr)
def test_inserted_verb_lands_after_the_call_not_inside_it(sep):
    source = HEAD + (
        f'# page{sep}break\n'
        'd.annotate(\n'
        "    'x',\n"
        ')\n'
        "d.export('a.pdf')\n")
    got = apply_edit(source, "d.revise('B')\n", summary='s')
    assert isinstance(got, SourceEdit), got
    lines = got.text.split('\n')
    assert lines[got.call_line - 1] == "d.revise('B')", got.text
    tree = ast.parse(got.text)
    annotate = next(
        n for n in tree.body
        if isinstance(n, ast.Expr) and n.value.func.attr == 'annotate')
    assert len(annotate.value.args) == 1
    revise = [n for n in tree.body
              if isinstance(n, ast.Expr) and n.value.func.attr == 'revise']
    assert [n.lineno for n in revise] == [got.call_line]


@pytest.mark.parametrize('source', [
    '',
    'a = 1\n',
    'a = 1',
    'a = 1\r\nb = 2\r\n',
    'a = 1\rb = 2\r',
    '# x\fy\u2028z\nb = 2\n',
    '\f\n\nb = 2\n',
])
def test_ast_lines_match_ast_numbering(source):
    lines = _ast_lines(source)
    assert ''.join(lines) == source
    tree = ast.parse(source)
    for node in tree.body:
        assert lines[node.lineno - 1].lstrip().startswith(
            ast.get_source_segment(source, node).split('\n')[0][:5])
