"""Hover preview for Power Trim and Extend. No Qt."""

from __future__ import annotations

import pytest

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import overlay_entities
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_power_trim import apply_power_trim
from kenforma.ui.sketch_trim import KIND_EXTEND, KIND_TRIM, resolve_trim
from kenforma.ui.sketch_trim_preview import (
    GROW_STROKE_RGBA, GROW_STROKE_WIDTH, PreviewMemo, REMOVE_STROKE_RGBA,
    REMOVE_STROKE_WIDTH, preview_at, preview_pen_style, preview_stroke,
)
from tests.test_ui_sketch_trim import (
    CROSS, CROSS_PLUS_HOLE, LINE_ACROSS_LOOP, SHORT, TWO_CUTS,
)


INCH = 0.0254


def _entities(source):
    return overlay_entities(source, place_on_standard('xy'))


def test_trim_hover_highlights_the_dangling_end():
    entities = _entities(CROSS)
    preview = preview_at(KIND_TRIM, (0.5 * INCH, 0.0), entities)
    assert preview is not None
    assert preview.tool == KIND_TRIM
    assert preview.action == 'remove'
    assert len(preview.spans) == 1
    span = preview.spans[0]
    assert span.kind == 'line'
    assert span.start[0] == pytest.approx(0.0)
    assert span.end[0] == pytest.approx(1.0 * INCH)


def test_trim_hover_highlights_a_middle_span():
    entities = _entities(TWO_CUTS)
    preview = preview_at(KIND_TRIM, (1.5 * INCH, 0.0), entities)
    assert preview is not None
    assert preview.action == 'remove'
    span = preview.spans[0]
    assert span.start[0] == pytest.approx(1.0 * INCH)
    assert span.end[0] == pytest.approx(2.0 * INCH)


def test_extend_hover_highlights_the_growth():
    entities = _entities(SHORT)
    preview = preview_at(KIND_EXTEND, (0.4 * INCH, 0.0), entities)
    assert preview is not None
    assert preview.tool == KIND_EXTEND
    assert preview.action == 'grow'
    span = preview.spans[0]
    assert span.start[0] == pytest.approx(0.5 * INCH)
    assert span.end[0] == pytest.approx(1.0 * INCH)
    rgba, width, dashed = preview_pen_style(preview)
    assert rgba == GROW_STROKE_RGBA
    assert width == GROW_STROKE_WIDTH
    assert dashed is True


def test_trim_hover_miss_and_isolated_line_are_empty():
    entities = _entities(CROSS)
    assert preview_at(KIND_TRIM, (10.0, 10.0), entities) is None


LONE_LINE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    return sk
'''

LONE_CIRCLE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C1 = sk.circle(O, 1.0 * inch)
    return sk
'''


def test_zero_crossing_preview_covers_the_whole_entity():
    lone = _entities(LONE_LINE)
    placed = place_on_standard('xy')
    assert preview_at(KIND_TRIM, (0.5 * INCH, 0.0), lone) is None
    preview = preview_at(
        KIND_TRIM, (0.5 * INCH, 0.0), lone,
        source=LONE_LINE, placed=placed)
    assert preview is not None
    assert preview.action == 'remove'
    assert len(preview.spans) == 1
    span = preview.spans[0]
    assert span.kind == 'line'
    assert span.start[0] == pytest.approx(0.0)
    assert span.end[0] == pytest.approx(1.0 * INCH)
    rgba, _width, dashed = preview_pen_style(preview)
    assert rgba == REMOVE_STROKE_RGBA
    assert dashed is False
    circle = _entities(LONE_CIRCLE)
    circling = preview_at(
        KIND_TRIM, (1.0 * INCH, 0.0), circle,
        source=LONE_CIRCLE, placed=placed)
    assert circling is not None
    assert circling.action == 'remove'
    assert len(circling.spans) == 1
    arc = circling.spans[0]
    assert arc.kind == 'arc'
    assert arc.radius == pytest.approx(1.0 * INCH)
    assert abs(arc.sweep_angle) == pytest.approx(2.0 * 3.141592653589793)
    stroke = preview_stroke(
        ((0.5 * INCH, 0.1 * INCH), (0.5 * INCH, -0.1 * INCH)), lone,
        source=LONE_LINE, placed=placed)
    assert stroke is not None
    assert len(stroke.spans) == 1
    assert stroke.spans[0].start[0] == pytest.approx(0.0)
    assert stroke.spans[0].end[0] == pytest.approx(1.0 * INCH)


def test_power_trim_stroke_previews_each_crossed_end():
    entities = _entities(TWO_CUTS)
    preview = preview_stroke(
        ((0.25 * INCH, 0.1 * INCH), (0.25 * INCH, -0.1 * INCH),
         (0.25 * INCH, -1.2 * INCH), (2.75 * INCH, -1.2 * INCH),
         (2.75 * INCH, 0.1 * INCH)),
        entities)
    assert preview is not None
    assert preview.action == 'remove'
    assert len(preview.spans) == 2
    xs = sorted(span.start[0] for span in preview.spans)
    assert xs[0] == pytest.approx(0.0)
    assert xs[1] == pytest.approx(2.0 * INCH)


def test_remove_pen_is_redder_and_thicker_than_grow():
    entities = _entities(CROSS)
    preview = preview_at(KIND_TRIM, (0.5 * INCH, 0.0), entities)
    rgba, width, dashed = preview_pen_style(preview)
    assert rgba == REMOVE_STROKE_RGBA
    assert width == REMOVE_STROKE_WIDTH
    assert dashed is False
    assert width > GROW_STROKE_WIDTH


def test_stroke_preview_matches_commit():
    entities = _entities(TWO_CUTS)
    samples = (
        (0.5 * INCH, -0.2 * INCH), (0.5 * INCH, 1.2 * INCH),
        (2.5 * INCH, 1.2 * INCH), (2.5 * INCH, -0.2 * INCH),
    )
    preview = preview_stroke(samples, entities)
    assert preview is not None
    removed = sorted(
        (min(span.start[0], span.end[0]), max(span.start[0], span.end[0]))
        for span in preview.spans)
    assert [(round(a / INCH, 4), round(b / INCH, 4)) for a, b in removed] == [
        (0.0, 1.0), (2.0, 3.0)]
    got = apply_power_trim(TWO_CUTS, place_on_standard('xy'), samples)
    kept = [
        tuple(sorted((round(item.start_uv[0] / INCH, 4),
                      round(item.end_uv[0] / INCH, 4))))
        for item in overlay_entities(got.text, place_on_standard('xy'))
        if getattr(item, 'start_uv', None) and abs(item.start_uv[1]) < 1e-6
        and abs(item.end_uv[1]) < 1e-6]
    assert kept == [(1.0, 2.0)]


def test_trim_hover_does_not_recompute_on_the_same_span(monkeypatch):
    entities = _entities(CROSS)
    calls = []
    real = resolve_trim
    monkeypatch.setattr(
        'kenforma.ui.sketch_trim_preview.resolve_trim',
        lambda *a, **k: calls.append(1) or real(*a, **k))
    memo = PreviewMemo()
    for i in range(20):
        got = preview_at(KIND_TRIM, ((0.15 + 0.03 * i) * INCH, 0.0),
                         entities, memo=memo)
        assert got is not None and got.action == 'remove'
    assert len(calls) == 1


def test_trim_hover_over_a_line_in_a_sketch_that_would_refuse_paints_no_remove_preview():
    placed = place_on_standard('xy')
    entities = _entities(LINE_ACROSS_LOOP)
    preview = preview_at(
        KIND_TRIM, (0.5 * INCH, 0.0), entities,
        source=LINE_ACROSS_LOOP, placed=placed)
    assert preview is None
    stroke = preview_stroke(
        ((0.5 * INCH, 0.1 * INCH), (0.5 * INCH, -0.1 * INCH)),
        entities, source=LINE_ACROSS_LOOP, placed=placed)
    assert stroke is None


def test_a_mixed_stroke_with_one_refusal_paints_nothing_and_leaves_the_file_byte_identical():
    placed = place_on_standard('xy')
    samples = (
        (0.5 * INCH, -0.2 * INCH),
        (0.5 * INCH, 0.5 * INCH),
        (4.0 * INCH, 0.5 * INCH),
        (4.0 * INCH, -0.2 * INCH),
    )
    preview = preview_stroke(
        samples, _entities(CROSS_PLUS_HOLE),
        source=CROSS_PLUS_HOLE, placed=placed)
    assert preview is None
    before = CROSS_PLUS_HOLE
    got = apply_power_trim(before, placed, samples)
    assert isinstance(got, Refusal)
    assert got.error_code == 'no_intersection'
    assert got.message == (
        "L3: That line crosses nothing, but Trim can't safely delete it "
        "in this sketch. Use Delete.")
    assert before == CROSS_PLUS_HOLE


# PreviewMemo stayed stale when geometry under the same name changed
# (hw quick 37302371385).
@pytest.mark.quarantine(issue="#3243")
def test_trim_hover_recomputes_when_geometry_under_the_same_name_changes():
    memo = PreviewMemo()
    uv = (0.5 * INCH, 0.0)
    first = preview_at(KIND_TRIM, uv, _entities(CROSS), memo=memo)
    assert first.spans[0].end[0] == pytest.approx(1.0 * INCH)
    shifted = CROSS.replace('1.0 * inch, -1.0', '1.5 * inch, -1.0').replace(
        '1.0 * inch, 1.0', '1.5 * inch, 1.0')
    second = preview_at(KIND_TRIM, uv, _entities(shifted), memo=memo)
    assert second.spans[0].end[0] == pytest.approx(1.5 * INCH)
