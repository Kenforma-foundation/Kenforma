"""
tests/test_ui_suggest_insert.py
===============================
Accepted Suggest-dimensions snippets land at the natural
``.kendraw`` point — after the last ``d.annotate`` and before
``d.export`` — not at the editor caret.

Pure Python: no Qt, no OpenCASCADE. The panel still emits the
snippet; this is the half that decides where the text goes.
"""

from __future__ import annotations

import ast
import textwrap

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.suggest_insert import apply_snippet


SHEET = textwrap.dedent('''\
    from kenforma.drawing import Drawing, Sheet, OrthographicView
    from kenforma.drawing.annotation import LinearDimension

    d = Drawing(sheet=Sheet.A())
    top = d.view(OrthographicView(part=part, projection='top'))
    d.annotate(LinearDimension(a=top.edge(part.named_face('A')),
                               b=top.edge(part.named_face('B'))))
    d.export('out.svg')
''')

NO_EXPORT = textwrap.dedent('''\
    from kenforma.drawing import Drawing, Sheet, OrthographicView

    d = Drawing(sheet=Sheet.A())
    top = d.view(OrthographicView(part=part, projection='top'))
''')

BARE_EXPORT = textwrap.dedent('''\
    from kenforma.drawing import Drawing
    d = Drawing()
    d.export('out.svg')
''')

DIAMETRAL = textwrap.dedent('''\
    d.annotate(DiametralDimension(
        circle = top.circle(part.named_face('Cut1.wall')),
    ))''')

LINEAR = textwrap.dedent('''\
    d.annotate(LinearDimension(
        a = top.edge(part.named_face('Boss1.side_0')),
        b = top.edge(part.named_face('Boss1.side_2')),
    ))''')

IMPORTS = textwrap.dedent('''\
    from kenforma.drawing.annotation import (
        DiametralDimension,
        LinearDimension,
        BilateralTol,
    )''')


def _edit(source=SHEET, snippet=DIAMETRAL):
    got = apply_snippet(source, snippet)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsBeforeExport:

    def test_it_writes_the_annotate_before_d_export(self):
        got = _edit()
        assert got.text.index('DiametralDimension') < got.text.index(
            'd.export')
        assert 'Inserted DiametralDimension before d.export' in got.summary

    def test_it_sits_after_the_last_existing_annotate(self):
        got = _edit()
        assert got.text.index('LinearDimension') < got.text.index(
            'DiametralDimension')

    def test_it_sits_after_the_last_view_when_there_is_no_annotate(self):
        got = _edit(NO_EXPORT)
        assert got.text.index('d.view') < got.text.index('d.annotate')
        assert 'after the last view' in got.summary

    def test_a_file_with_only_export_still_inserts_before_it(self):
        got = _edit(BARE_EXPORT)
        assert got.text.index('d.annotate') < got.text.index('d.export')

    def test_a_file_without_export_appends_after_the_last_view(self):
        got = _edit(NO_EXPORT)
        assert got.text.rstrip().endswith('))')
        assert 'd.annotate(DiametralDimension' in got.text


class TestRepeatedInsertsGroup:

    def test_a_second_accept_follows_the_first(self):
        first = _edit(SHEET, DIAMETRAL)
        second = _edit(first.text, LINEAR)
        assert second.text.count('d.annotate') == 3
        assert second.text.index('DiametralDimension') < second.text.index(
            'Boss1.side_0')
        assert second.text.index('Boss1.side_0') < second.text.index(
            'd.export')

    def test_they_are_one_block_not_scattered_through_the_file(self):
        """The backlog item: grouping, not a paste at each caret."""
        first = _edit(SHEET, DIAMETRAL)
        second = _edit(first.text, LINEAR)
        between = second.text[
            second.text.index('DiametralDimension'):
            second.text.index('Boss1.side_0')]
        assert 'd.export' not in between
        assert 'd.view' not in between
        assert 'Drawing(' not in between

    def test_the_same_source_always_writes_the_same_place(self):
        """Cursor-independence: the caret is not an input."""
        a = _edit(SHEET, DIAMETRAL)
        b = _edit(SHEET, DIAMETRAL)
        assert a.text == b.text
        assert a.call_line == b.call_line


class TestImportsStayWithTheImports:

    def test_a_new_name_merges_into_the_existing_annotation_import(self):
        got = _edit(SHEET, IMPORTS + '\n\n' + DIAMETRAL)
        assert got.text.count('from kenforma.drawing.annotation import') == 1
        assert 'DiametralDimension' in got.text
        assert 'BilateralTol' in got.text
        assert got.text.index('DiametralDimension') < got.text.index(
            'd = Drawing')
        assert 'Added DiametralDimension' in got.summary

    def test_a_name_already_imported_from_drawing_is_not_repeated(self):
        source = textwrap.dedent('''\
            from kenforma.drawing import Drawing, LinearDimension, BilateralTol
            d = Drawing()
            d.export('out.svg')
        ''')
        got = _edit(source, IMPORTS)
        assert got.text.count('LinearDimension') == 1
        assert 'DiametralDimension' in got.text
        assert 'from kenforma.drawing.annotation import' in got.text

    def test_imports_alone_do_not_land_next_to_export(self):
        source = textwrap.dedent('''\
            from kenforma.drawing import Drawing
            d = Drawing()
            d.export('out.svg')
        ''')
        got = _edit(source, IMPORTS)
        assert got.text.index('DiametralDimension') < got.text.index(
            'd = Drawing')
        assert 'd.annotate' not in got.text


class TestInsertAllSplitsTheBlob:

    def test_imports_and_annotates_each_go_to_their_own_place(self):
        blob = IMPORTS + '\n\n' + DIAMETRAL + '\n\n' + LINEAR
        got = _edit(SHEET, blob)
        assert got.text.index('DiametralDimension') < got.text.index(
            'd = Drawing')
        assert got.text.index('Cut1.wall') < got.text.index('d.export')
        assert got.text.index('Boss1.side_0') < got.text.index('d.export')
        assert got.text.index('d = Drawing') < got.text.index('Cut1.wall')


class TestADrawingNotNamedD:

    def test_the_snippet_is_retargeted(self):
        source = textwrap.dedent('''\
            from kenforma.drawing import Drawing
            sheet = Drawing()
            sheet.export('out.svg')
        ''')
        got = _edit(source, DIAMETRAL)
        assert 'sheet.annotate(DiametralDimension' in got.text
        assert 'd.annotate' not in got.text
        assert got.text.index('sheet.annotate') < got.text.index(
            'sheet.export')
        assert 'before sheet.export' in got.summary


class TestRefusals:

    def test_unparseable_source_is_a_refusal(self):
        got = apply_snippet('d = Drawing(\n', DIAMETRAL)
        assert isinstance(got, Refusal)
        assert 'does not parse' in str(got)

    def test_an_empty_snippet_is_a_refusal(self):
        got = apply_snippet(SHEET, '   \n')
        assert isinstance(got, Refusal)
        assert 'Nothing to insert' in got.message

    def test_it_does_not_touch_the_source_on_a_refusal(self):
        broken = 'd = Drawing(\n'
        apply_snippet(broken, DIAMETRAL)
        assert broken == 'd = Drawing(\n'


class TestTheWrittenFileStillParses:

    def test_insert_all_output_round_trips_through_ast(self):
        blob = IMPORTS + '\n\n' + DIAMETRAL + '\n\n' + LINEAR
        got = _edit(SHEET, blob)
        ast.parse(got.text)

    def test_call_line_points_at_the_new_annotate(self):
        got = _edit()
        line = got.text.split('\n')[got.call_line - 1]
        assert 'd.annotate' in line or 'DiametralDimension' in line
