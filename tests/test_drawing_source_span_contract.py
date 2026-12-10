"""
tests/test_drawing_source_span_contract.py
==========================================
Edge contracts for ``kenforma.drawing.commands.source_span``.

``source_span`` is already shipped. Existing
``tests/test_drawing_commands.py`` covers the happy plain-text round
trip and equivalent view/dimension hit boxes. This module pins the
remaining diagnostics and coordinate rules:

* exact view and annotation count-mismatch sentences, both directions
* hit-box index bounds at -1 and at the live count
* unrecognized-item TypeError
* SyntaxError wrapping that keeps the parser's msg/lineno
* UTF-8 byte columns (not Unicode code points) and CRLF segments

No new public API. Production ``kenforma/drawing/commands.py`` and
``tests/test_drawing_commands.py`` are not edited. Fixtures are copied
minimally from the established drawing-command tests rather than
imported from that module. Messages are independent literals, not the
production f-strings.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.commands import SourceSpan, build, source_span


# ── Fixtures copied from tests/test_drawing_commands.py ──────────────────────

SPAN_SOURCE = """\
from kenforma.drawing import Drawing, Sheet, OrthographicView, LinearDimension


class _Part:
    pass


part = _Part()
d = Drawing(sheet=Sheet.B())
top = d.view(OrthographicView(
    part=part,
    projection='top',
    pos=(200, 160),
))
d.annotate(LinearDimension(
    from_=top.endpoint(part, at='centroid'),
    to_=top.endpoint(part, at='centroid'),
    pos=(200, 220),
))
"""

VIEW_STMT = """\
top = d.view(OrthographicView(
    part=part,
    projection='top',
    pos=(200, 160),
))"""

ANN_STMT = """\
d.annotate(LinearDimension(
    from_=top.endpoint(part, at='centroid'),
    to_=top.endpoint(part, at='centroid'),
    pos=(200, 220),
))"""

FRONT_VIEW_STMT = """\
front = d.view(OrthographicView(
    part=part,
    projection='front',
    pos=(200, 80),
))"""

SECOND_ANN_STMT = """\
d.annotate(LinearDimension(
    from_=top.endpoint(part, at='centroid'),
    to_=top.endpoint(part, at='centroid'),
    pos=(200, 240),
))"""

HEADER = """\
from kenforma.drawing import Drawing, Sheet, OrthographicView, LinearDimension


class _Part:
    pass


part = _Part()
d = Drawing(sheet=Sheet.B())
"""

KEEP_COMMENT = '# keep this comment'

ONE_VIEW_SOURCE = HEADER + KEEP_COMMENT + '\n' + VIEW_STMT + '\n'
TWO_VIEW_SOURCE = ONE_VIEW_SOURCE + FRONT_VIEW_STMT + '\n'

ONE_ANN_SOURCE = HEADER + KEEP_COMMENT + '\n' + VIEW_STMT + '\n' + ANN_STMT + '\n'
TWO_ANN_SOURCE = ONE_ANN_SOURCE + SECOND_ANN_STMT + '\n'

SHEET2_VIEW_STMT = """\
sheet2.view(OrthographicView(
    part=part,
    projection='front',
    pos=(200, 80),
))"""

SHEET2_ANN_STMT = """\
sheet2.annotate(LinearDimension(
    from_=top.endpoint(part, at='centroid'),
    to_=top.endpoint(part, at='centroid'),
    pos=(200, 80),
))"""

MULTI_SHEET_SOURCE = (
    HEADER
    + VIEW_STMT
    + '\n'
    + 'sheet2 = d.add_sheet()\n'
    + SHEET2_VIEW_STMT
    + '\n'
    + 'top = d.views[0]\n'
    + ANN_STMT
    + '\n'
    + SHEET2_ANN_STMT
    + '\n'
)

# Non-ASCII prefix on the same physical line as the view call. ``α`` is
# two UTF-8 bytes and one Unicode code point; the test below pins that
# ``ast`` column is the byte length.
UNICODE_PREFIX = 'α = None; '
UNICODE_COMMENT = '# keep μ comment'
UNICODE_SOURCE = (
    HEADER
    + UNICODE_COMMENT
    + '\n'
    + UNICODE_PREFIX
    + VIEW_STMT
    + '\n'
    + ANN_STMT
    + '\n'
)

UNRECOGNIZED_ITEM_MESSAGE = (
    'source_span needs a view, a dimension, or a hit-test box '
    'from view_at or dimension_at.'
)


class _ViewHit:
    """Production-shaped ``view_at`` box: sheet rectangle plus index."""

    def __init__(self, index):
        self.index = index
        self.x_min = self.y_min = 0.0
        self.x_max = self.y_max = 1.0


class _DimensionHit:
    """Production-shaped ``dimension_at`` box: text position plus index."""

    def __init__(self, index):
        self.index = index
        self.text_pos = (0.0, 0.0)


class _IndexOnly:
    def __init__(self, index):
        self.index = index


class _RectNoIndex:
    x_min = y_min = 0.0
    x_max = y_max = 1.0


# ── Independent oracles (not ast.get_source_segment / source_span) ───────────

def _physical_lines(source: str) -> list[tuple[str, str]]:
    """``(content, newline)`` pairs. ``newline`` is ``''``, ``\\n``, or ``\\r\\n``."""
    lines = []
    index = 0
    length = len(source)
    while index < length:
        cursor = index
        while cursor < length and source[cursor] not in '\r\n':
            cursor += 1
        content = source[index:cursor]
        if (cursor < length and source[cursor] == '\r'
                and cursor + 1 < length and source[cursor + 1] == '\n'):
            newline = '\r\n'
            cursor += 2
        elif cursor < length:
            newline = source[cursor]
            cursor += 1
        else:
            newline = ''
        lines.append((content, newline))
        index = cursor
    return lines


def _utf8_slice(text: str, start: int, end: int | None = None) -> str:
    raw = text.encode('utf-8')
    if end is None:
        return raw[start:].decode('utf-8')
    return raw[start:end].decode('utf-8')


def _source_slice(source: str, start_line: int, end_line: int,
                  start_col: int, end_col: int) -> str:
    """Slice ``source`` by 1-based lines and UTF-8 byte columns.

    Newline bytes stay as they were in ``source``. Columns are offsets
    into the line content, the same convention CPython ``ast`` uses.
    """
    rows = _physical_lines(source)
    if start_line == end_line:
        content, _newline = rows[start_line - 1]
        return _utf8_slice(content, start_col, end_col)
    chunks = [_utf8_slice(rows[start_line - 1][0], start_col)
              + rows[start_line - 1][1]]
    for row in rows[start_line:end_line - 1]:
        chunks.append(row[0] + row[1])
    chunks.append(_utf8_slice(rows[end_line - 1][0], 0, end_col))
    return ''.join(chunks)


def _stmt_in_source(source: str, stmt: str) -> str:
    """``stmt`` with the newline convention ``source`` actually uses."""
    crlf = stmt.replace('\n', '\r\n')
    if crlf in source:
        return crlf
    if stmt in source:
        return stmt
    raise AssertionError(f'statement not found in source: {stmt!r}')


def _expected_span(source: str, stmt: str, *, prefix: str = ''):
    """Independent start/end line/column and exact text of ``stmt``.

    ``prefix`` shares the statement's first physical line but is not
    part of the call. Columns are UTF-8 byte lengths of that prefix and
    of the last line of ``stmt`` — not ``len()`` in code points, and not
    ``ast.get_source_segment``.
    """
    appearing = _stmt_in_source(source, stmt)
    needle = prefix + appearing
    at = source.index(needle)
    start_line = source[:at].count('\n') + 1
    start_col = len(prefix.encode('utf-8'))
    end_line = start_line + appearing.count('\n')
    end_col = len(appearing.splitlines()[-1].encode('utf-8'))
    return start_line, end_line, start_col, end_col, appearing


def _capture(drawing, source: str) -> dict:
    sheets = tuple(getattr(drawing, 'sheets', None) or (drawing,))
    return {
        'source': source,
        'source_bytes': bytes(source.encode('utf-8')),
        'drawing_id': id(drawing),
        'views_id': id(drawing.views),
        'annotations_id': id(drawing.annotations),
        'views': tuple(drawing.views),
        'annotations': tuple(drawing.annotations),
        'view_ids': tuple(id(item) for item in drawing.views),
        'annotation_ids': tuple(id(item) for item in drawing.annotations),
        'sheets': tuple(
            (id(sheet), tuple(sheet.views), tuple(sheet.annotations))
            for sheet in sheets
        ),
        'n_sheets': len(sheets),
    }


def _assert_unchanged(drawing, source: str, before: dict) -> None:
    after = _capture(drawing, source)
    assert after['source'] == before['source']
    assert after['source_bytes'] == before['source_bytes']
    assert after['drawing_id'] == before['drawing_id']
    assert after['views_id'] == before['views_id']
    assert after['annotations_id'] == before['annotations_id']
    assert after['views'] == before['views']
    assert after['annotations'] == before['annotations']
    assert after['view_ids'] == before['view_ids']
    assert after['annotation_ids'] == before['annotation_ids']
    assert after['sheets'] == before['sheets']
    assert after['n_sheets'] == before['n_sheets']
    for item, item_id in zip(drawing.views, before['view_ids']):
        assert id(item) == item_id
        assert item is drawing.views[drawing.views.index(item)]
    for item, item_id in zip(drawing.annotations, before['annotation_ids']):
        assert id(item) == item_id


def _assert_span_fields(span, *, start_line, end_line, start_col, end_col,
                        text):
    assert type(span) is SourceSpan
    assert span.start_line == start_line
    assert span.end_line == end_line
    assert span.start_col == start_col
    assert span.end_col == end_col
    assert span.text == text


def _assert_exact(exc_type, message, call, drawing, source):
    before = _capture(drawing, source)
    with pytest.raises(exc_type) as caught:
        call()
    assert type(caught.value) is exc_type
    assert str(caught.value) == message
    _assert_unchanged(drawing, source, before)
    return caught.value


def _view_mismatch_message(n_source: int, n_drawing: int) -> str:
    return (
        f'view count in the source ({n_source}) does not match '
        f'the drawing ({n_drawing}).'
    )


def _annotation_mismatch_message(n_source: int, n_drawing: int) -> str:
    return (
        f'annotation count in the source ({n_source}) does not match '
        f'the drawing ({n_drawing}).'
    )


def _bounds_message(kind: str, index: int, n: int) -> str:
    return f'no {kind} {index} in a drawing with {n}.'


# ── Count mismatch ───────────────────────────────────────────────────────────

def test_view_count_mismatch_is_exact_and_nonmutating():
    one = build(ONE_VIEW_SOURCE)
    two = build(TWO_VIEW_SOURCE)
    assert len(one.views) == 1
    assert len(two.views) == 2

    source_heavy = _view_mismatch_message(2, 1)
    drawing_heavy = _view_mismatch_message(1, 2)

    _assert_exact(
        ValueError, source_heavy,
        lambda: source_span(TWO_VIEW_SOURCE, one, one.views[0]),
        one, TWO_VIEW_SOURCE,
    )
    _assert_exact(
        ValueError, source_heavy,
        lambda: source_span(TWO_VIEW_SOURCE, one, _ViewHit(0)),
        one, TWO_VIEW_SOURCE,
    )
    _assert_exact(
        ValueError, drawing_heavy,
        lambda: source_span(ONE_VIEW_SOURCE, two, two.views[0]),
        two, ONE_VIEW_SOURCE,
    )
    _assert_exact(
        ValueError, drawing_heavy,
        lambda: source_span(ONE_VIEW_SOURCE, two, two.views[1]),
        two, ONE_VIEW_SOURCE,
    )
    _assert_exact(
        ValueError, drawing_heavy,
        lambda: source_span(ONE_VIEW_SOURCE, two, _ViewHit(0)),
        two, ONE_VIEW_SOURCE,
    )
    assert KEEP_COMMENT in ONE_VIEW_SOURCE
    assert KEEP_COMMENT in TWO_VIEW_SOURCE
    assert KEEP_COMMENT in _capture(one, ONE_VIEW_SOURCE)['source']
    assert KEEP_COMMENT in _capture(two, TWO_VIEW_SOURCE)['source']


def test_annotation_count_mismatch_is_exact_and_nonmutating():
    one = build(ONE_ANN_SOURCE)
    two = build(TWO_ANN_SOURCE)
    assert len(one.annotations) == 1
    assert len(two.annotations) == 2

    source_heavy = _annotation_mismatch_message(2, 1)
    drawing_heavy = _annotation_mismatch_message(1, 2)

    _assert_exact(
        ValueError, source_heavy,
        lambda: source_span(TWO_ANN_SOURCE, one, one.annotations[0]),
        one, TWO_ANN_SOURCE,
    )
    _assert_exact(
        ValueError, source_heavy,
        lambda: source_span(TWO_ANN_SOURCE, one, _DimensionHit(0)),
        one, TWO_ANN_SOURCE,
    )
    _assert_exact(
        ValueError, drawing_heavy,
        lambda: source_span(ONE_ANN_SOURCE, two, two.annotations[0]),
        two, ONE_ANN_SOURCE,
    )
    _assert_exact(
        ValueError, drawing_heavy,
        lambda: source_span(ONE_ANN_SOURCE, two, two.annotations[1]),
        two, ONE_ANN_SOURCE,
    )
    _assert_exact(
        ValueError, drawing_heavy,
        lambda: source_span(ONE_ANN_SOURCE, two, _DimensionHit(0)),
        two, ONE_ANN_SOURCE,
    )
    assert KEEP_COMMENT in ONE_ANN_SOURCE
    assert KEEP_COMMENT in TWO_ANN_SOURCE


# ── Bounds and unrecognized items ────────────────────────────────────────────

def test_hit_index_bounds_exact():
    drawing = build(SPAN_SOURCE)
    n_views = len(drawing.views)
    n_annotations = len(drawing.annotations)
    assert n_views == 1
    assert n_annotations == 1

    _assert_exact(
        IndexError, _bounds_message('view', -1, n_views),
        lambda: source_span(SPAN_SOURCE, drawing, _ViewHit(-1)),
        drawing, SPAN_SOURCE,
    )
    _assert_exact(
        IndexError, _bounds_message('view', n_views, n_views),
        lambda: source_span(SPAN_SOURCE, drawing, _ViewHit(n_views)),
        drawing, SPAN_SOURCE,
    )
    _assert_exact(
        IndexError, _bounds_message('annotation', -1, n_annotations),
        lambda: source_span(SPAN_SOURCE, drawing, _DimensionHit(-1)),
        drawing, SPAN_SOURCE,
    )
    _assert_exact(
        IndexError, _bounds_message('annotation', n_annotations, n_annotations),
        lambda: source_span(SPAN_SOURCE, drawing, _DimensionHit(n_annotations)),
        drawing, SPAN_SOURCE,
    )


def test_unrecognized_item_exact():
    drawing = build(SPAN_SOURCE)
    targets = (
        object(),
        'view',
        0,
        None,
        _IndexOnly(0),
        _RectNoIndex(),
    )
    for item in targets:
        _assert_exact(
            TypeError, UNRECOGNIZED_ITEM_MESSAGE,
            lambda item=item: source_span(SPAN_SOURCE, drawing, item),
            drawing, SPAN_SOURCE,
        )


# ── Syntax wrapper ───────────────────────────────────────────────────────────

def test_syntax_error_wrapper_preserves_cause():
    drawing = build(SPAN_SOURCE)
    bad = SPAN_SOURCE + KEEP_COMMENT + '\nbroken = d.view(\n'
    expected_lineno = bad[:bad.index('broken = d.view(')].count('\n') + 1
    before = _capture(drawing, bad)
    with pytest.raises(ValueError) as caught:
        source_span(bad, drawing, drawing.views[0])
    err = caught.value
    cause = err.__cause__
    assert type(err) is ValueError
    assert type(cause) is SyntaxError
    assert err.__cause__ is cause
    assert cause.lineno == expected_lineno
    assert str(err) == (
        f'{cause.msg} on line {cause.lineno} of this drawing.'
    )
    assert str(err).endswith(
        f' on line {expected_lineno} of this drawing.'
    )
    _assert_unchanged(drawing, bad, before)
    assert KEEP_COMMENT in bad


# ── Coordinates: UTF-8 bytes, multiline, CRLF ────────────────────────────────

def test_unicode_prefix_and_multiline_offsets():
    prefix_codepoints = len(UNICODE_PREFIX)
    prefix_bytes = len(UNICODE_PREFIX.encode('utf-8'))
    assert prefix_codepoints == 10
    assert prefix_bytes == 11
    assert prefix_bytes != prefix_codepoints

    drawing = build(UNICODE_SOURCE)
    before = _capture(drawing, UNICODE_SOURCE)

    view_line, view_end, view_col, view_end_col, view_text = _expected_span(
        UNICODE_SOURCE, VIEW_STMT, prefix=UNICODE_PREFIX,
    )
    ann_line, ann_end, ann_col, ann_end_col, ann_text = _expected_span(
        UNICODE_SOURCE, ANN_STMT,
    )
    assert view_col == prefix_bytes
    assert view_col != prefix_codepoints
    assert view_end > view_line
    assert ann_end > ann_line
    assert view_text == VIEW_STMT
    assert ann_text == ANN_STMT
    assert view_text == _source_slice(
        UNICODE_SOURCE, view_line, view_end, view_col, view_end_col,
    )
    assert ann_text == _source_slice(
        UNICODE_SOURCE, ann_line, ann_end, ann_col, ann_end_col,
    )

    view_span = source_span(UNICODE_SOURCE, drawing, drawing.views[0])
    view_hit = source_span(UNICODE_SOURCE, drawing, _ViewHit(0))
    ann_span = source_span(UNICODE_SOURCE, drawing, drawing.annotations[0])
    ann_hit = source_span(UNICODE_SOURCE, drawing, _DimensionHit(0))

    _assert_span_fields(
        view_span,
        start_line=view_line, end_line=view_end,
        start_col=view_col, end_col=view_end_col, text=view_text,
    )
    _assert_span_fields(
        view_hit,
        start_line=view_line, end_line=view_end,
        start_col=view_col, end_col=view_end_col, text=view_text,
    )
    _assert_span_fields(
        ann_span,
        start_line=ann_line, end_line=ann_end,
        start_col=ann_col, end_col=ann_end_col, text=ann_text,
    )
    _assert_span_fields(
        ann_hit,
        start_line=ann_line, end_line=ann_end,
        start_col=ann_col, end_col=ann_end_col, text=ann_text,
    )
    assert view_span == view_hit
    assert ann_span == ann_hit
    _assert_unchanged(drawing, UNICODE_SOURCE, before)
    assert UNICODE_COMMENT in UNICODE_SOURCE
    assert UNICODE_SOURCE[UNICODE_SOURCE.index(UNICODE_COMMENT):].startswith(
        UNICODE_COMMENT,
    )
    assert UNICODE_PREFIX in UNICODE_SOURCE


def test_crlf_source_segment():
    lf_source = HEADER + KEEP_COMMENT + '\n' + VIEW_STMT + '\n' + ANN_STMT + '\n'
    source = lf_source.replace('\n', '\r\n')
    assert '\r\n' in source
    assert source.encode('utf-8').count(b'\r\n') == lf_source.count('\n')

    drawing = build(source)
    before = _capture(drawing, source)

    view_line, view_end, view_col, view_end_col, view_text = _expected_span(
        source, VIEW_STMT,
    )
    ann_line, ann_end, ann_col, ann_end_col, ann_text = _expected_span(
        source, ANN_STMT,
    )
    assert view_text == VIEW_STMT.replace('\n', '\r\n')
    assert ann_text == ANN_STMT.replace('\n', '\r\n')
    assert '\r\n' in view_text
    assert '\r\n' in ann_text
    assert view_text == _source_slice(
        source, view_line, view_end, view_col, view_end_col,
    )
    assert ann_text == _source_slice(
        source, ann_line, ann_end, ann_col, ann_end_col,
    )

    view_span = source_span(source, drawing, drawing.views[0])
    view_hit = source_span(source, drawing, _ViewHit(0))
    ann_span = source_span(source, drawing, drawing.annotations[0])
    ann_hit = source_span(source, drawing, _DimensionHit(0))

    _assert_span_fields(
        view_span,
        start_line=view_line, end_line=view_end,
        start_col=view_col, end_col=view_end_col, text=view_text,
    )
    _assert_span_fields(
        view_hit,
        start_line=view_line, end_line=view_end,
        start_col=view_col, end_col=view_end_col, text=view_text,
    )
    _assert_span_fields(
        ann_span,
        start_line=ann_line, end_line=ann_end,
        start_col=ann_col, end_col=ann_end_col, text=ann_text,
    )
    _assert_span_fields(
        ann_hit,
        start_line=ann_line, end_line=ann_end,
        start_col=ann_col, end_col=ann_end_col, text=ann_text,
    )
    assert view_span == view_hit
    assert ann_span == ann_hit
    _assert_unchanged(drawing, source, before)
    assert KEEP_COMMENT in source
    assert b'\r\n' in source.encode('utf-8')


# ── Identity / hit-box equivalence, including a second sheet ─────────────────

def test_normal_identity_and_hit_equivalence():
    drawing = build(SPAN_SOURCE)
    before = _capture(drawing, SPAN_SOURCE)

    view_line, view_end, view_col, view_end_col, view_text = _expected_span(
        SPAN_SOURCE, VIEW_STMT,
    )
    ann_line, ann_end, ann_col, ann_end_col, ann_text = _expected_span(
        SPAN_SOURCE, ANN_STMT,
    )
    assert view_text == VIEW_STMT
    assert ann_text == ANN_STMT

    live_view = source_span(SPAN_SOURCE, drawing, drawing.views[0])
    hit_view = source_span(SPAN_SOURCE, drawing, _ViewHit(0))
    live_ann = source_span(SPAN_SOURCE, drawing, drawing.annotations[0])
    hit_ann = source_span(SPAN_SOURCE, drawing, _DimensionHit(0))

    _assert_span_fields(
        live_view,
        start_line=view_line, end_line=view_end,
        start_col=view_col, end_col=view_end_col, text=view_text,
    )
    _assert_span_fields(
        hit_view,
        start_line=view_line, end_line=view_end,
        start_col=view_col, end_col=view_end_col, text=view_text,
    )
    _assert_span_fields(
        live_ann,
        start_line=ann_line, end_line=ann_end,
        start_col=ann_col, end_col=ann_end_col, text=ann_text,
    )
    _assert_span_fields(
        hit_ann,
        start_line=ann_line, end_line=ann_end,
        start_col=ann_col, end_col=ann_end_col, text=ann_text,
    )
    assert live_view == hit_view
    assert live_ann == hit_ann
    _assert_unchanged(drawing, SPAN_SOURCE, before)

    multi = build(MULTI_SHEET_SOURCE)
    multi_before = _capture(multi, MULTI_SHEET_SOURCE)
    assert len(multi.sheets) == 2
    assert len(multi.views) == 1
    assert len(multi.sheets[1].views) == 1
    assert len(multi.annotations) == 1
    assert len(multi.sheets[1].annotations) == 1

    sheet1_view = source_span(MULTI_SHEET_SOURCE, multi, multi.views[0])
    sheet2_view = source_span(
        MULTI_SHEET_SOURCE, multi, multi.sheets[1].views[0],
    )
    sheet1_ann = source_span(MULTI_SHEET_SOURCE, multi, multi.annotations[0])
    sheet2_ann = source_span(
        MULTI_SHEET_SOURCE, multi, multi.sheets[1].annotations[0],
    )
    hit_sheet1_view = source_span(MULTI_SHEET_SOURCE, multi, _ViewHit(0))
    hit_sheet1_ann = source_span(MULTI_SHEET_SOURCE, multi, _DimensionHit(0))

    v1_line, v1_end, v1_col, v1_end_col, v1_text = _expected_span(
        MULTI_SHEET_SOURCE, VIEW_STMT,
    )
    v2_line, v2_end, v2_col, v2_end_col, v2_text = _expected_span(
        MULTI_SHEET_SOURCE, SHEET2_VIEW_STMT,
    )
    a1_line, a1_end, a1_col, a1_end_col, a1_text = _expected_span(
        MULTI_SHEET_SOURCE, ANN_STMT,
    )
    a2_line, a2_end, a2_col, a2_end_col, a2_text = _expected_span(
        MULTI_SHEET_SOURCE, SHEET2_ANN_STMT,
    )

    _assert_span_fields(
        sheet1_view,
        start_line=v1_line, end_line=v1_end,
        start_col=v1_col, end_col=v1_end_col, text=v1_text,
    )
    _assert_span_fields(
        sheet2_view,
        start_line=v2_line, end_line=v2_end,
        start_col=v2_col, end_col=v2_end_col, text=v2_text,
    )
    _assert_span_fields(
        sheet1_ann,
        start_line=a1_line, end_line=a1_end,
        start_col=a1_col, end_col=a1_end_col, text=a1_text,
    )
    _assert_span_fields(
        sheet2_ann,
        start_line=a2_line, end_line=a2_end,
        start_col=a2_col, end_col=a2_end_col, text=a2_text,
    )
    _assert_span_fields(
        hit_sheet1_view,
        start_line=v1_line, end_line=v1_end,
        start_col=v1_col, end_col=v1_end_col, text=v1_text,
    )
    _assert_span_fields(
        hit_sheet1_ann,
        start_line=a1_line, end_line=a1_end,
        start_col=a1_col, end_col=a1_end_col, text=a1_text,
    )
    assert sheet1_view == hit_sheet1_view
    assert sheet1_ann == hit_sheet1_ann
    assert sheet2_view.text == SHEET2_VIEW_STMT
    assert sheet2_ann.text == SHEET2_ANN_STMT
    assert sheet2_view != sheet1_view
    assert sheet2_ann != sheet1_ann
    # Hit boxes remain sheet-1 indices; second-sheet identity is the
    # concatenated live object. This does not invent hit-box sheet-2
    # semantics.
    _assert_unchanged(multi, MULTI_SHEET_SOURCE, multi_before)
