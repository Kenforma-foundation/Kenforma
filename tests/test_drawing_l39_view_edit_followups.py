"""#4323 follow-ups: view-edit prompts, break order and break clashes.

``drawing_context._asks_caller`` decides whether a refused view-edit
verb gets the field prompts. The three verbs (Auxiliary, Break and
Crop view) say what they need in plain words, so ``_asks_caller``
matches one plain-words needle per verb. Nothing pinned those needles
(UI r721 MEDIUM), and a reworded hint would drop the prompts silently
(UI r721 LOW).

``_insert_after`` anchors on ``add_break`` so a second break lands
after the first (QA2 FU-A / Drawings D2). Nothing pinned that either.

Break view used to write a second break that crossed the first one's
direction or overlapped its span; the source then failed the rebuild.
It now refuses before writing, in plain words, with the same rule as
``validate_break``.

#4331 follow-ups: a break whose span is no wider than the drawn gap
(3 sheet mm, so 30 view mm at 1:10) used to write, build, and then fail
at draw time in ``_local_breaks``. The verb now refuses it with the
view's scale and the gap in the copy, reading the scale from source
literals and writing when it cannot be sure (fail open). The checks run
in the order the user fixes them: direction, length, then place. Start
and end use ``validate_break``'s ``_EPS``, every break on the view is
checked for overlap, and a non-string axis in the file no longer raises.
"""
import ast
import inspect

import pytest

from kenforma.drawing.commands import (
    Refusal, SourceEdit, build, drawing_verbs,
)
from kenforma.drawing.view.break_crop import (
    DEFAULT_BREAK_GAP_MM, InvalidBreakError,
)
from kenforma.drawing.view.orthographic import OrthographicView
from kenforma.ui.drawing_context import _field_name, caller_fields
from tests.test_drawing_view_edit_verbs import FIXTURE

TWO_VIEWS = FIXTURE + (
    "side = d.view(_OrthographicView(part=part, projection='right', "
    "pos=(300.0, 150.0)))\n")

ANSWERS = {
    'auxiliary_view': {'face_name': 'Cut1.slope', 'distance': '36'},
    'break_view': {'direction': 'Horizontal break', 'start': '-5',
                   'end': '5'},
    'crop_view': {'x_min': '-20', 'y_min': '-15', 'x_max': '20',
                  'y_max': '15'},
}

CROSS_MESSAGE = (
    'This view already has a vertical break, and a view breaks in one '
    'direction only.')
CROSS_HINT = 'Choose Vertical break, or delete the vertical break first.'


class _ViewHit:
    def __init__(self, index):
        self.index = index
        self.x_min = self.y_min = 0.0
        self.x_max = self.y_max = 1.0


def _verb(verb_id):
    return next(v for v in drawing_verbs() if v.id == verb_id)


def _break(source, target, direction, start, end):
    return _verb('break_view').emit(
        source, target=target, direction=direction, start=start, end=end)


def _breaks(text, view=0):
    return [(b.direction, b.start, b.end)
            for b in build(text).views[view]._breaks]


def _draws(text, expr, direction, start, end, view=0):
    """True when the rebuilt view takes the break and can draw it.

    ``add_break`` runs ``validate_break`` at build; ``_scaled_breaks``
    runs ``_local_breaks`` at the view's ``effective_scale``, the same
    call the draw path makes.
    """
    line = f"{expr}.add_break({direction!r}, {float(start)!r}, {float(end)!r})\n"
    try:
        build(text + line).views[view]._scaled_breaks()
    except InvalidBreakError:
        return False
    return True


def _scaled(sheet="'1:1'", view=None):
    """TWO_VIEWS with another sheet scale and an optional view scale."""
    text = TWO_VIEWS.replace(
        "Sheet.B(scale='1:1')", f"Sheet.B(scale={sheet})")
    if view is not None:
        text = text.replace(
            "projection='front', pos=(180.0, 150.0))",
            f"projection='front', pos=(180.0, 150.0), scale={view})")
    assert text.count(f'scale={sheet}') >= 1
    return text


def _short(ratio, gap):
    return (f"This break is too short to draw at this view's {ratio} scale.",
            f'Type a start and end more than {gap} mm apart.')


def _first_vertical(source=TWO_VIEWS):
    first = _break(source, 'top', 'Vertical break', -10, -5)
    assert isinstance(first, SourceEdit), first
    return first.text


@pytest.mark.parametrize('verb_id', sorted(ANSWERS))
def test_bare_click_asks_every_field_then_edits(verb_id):
    verb = _verb(verb_id)
    refused = verb.emit(FIXTURE, target='top')
    assert isinstance(refused, Refusal), refused
    fields = caller_fields(verb, refused)
    assert [_field_name(f) for f in fields] == list(ANSWERS[verb_id])
    done = verb.emit(FIXTURE, target='top', **ANSWERS[verb_id])
    assert isinstance(done, SourceEdit), done


@pytest.mark.parametrize('verb_id', sorted(ANSWERS))
def test_a_non_caller_refusal_asks_nothing(verb_id):
    verb = _verb(verb_id)
    refusal = Refusal('Break view start must be less than its end.')
    assert caller_fields(verb, refusal) == ()


def test_a_second_break_lands_after_the_first_and_both_build():
    text = _first_vertical(FIXTURE)
    second = _break(text, 'top', 'Vertical break', 2, 6)
    assert isinstance(second, SourceEdit), second
    lines = second.text.splitlines()
    first_at = lines.index("top.add_break('x', -10.0, -5.0)")
    assert lines[first_at + 1] == "top.add_break('x', 2.0, 6.0)"
    ast.parse(second.text)
    assert _breaks(second.text) == [('x', -10.0, -5.0), ('x', 2.0, 6.0)]


def test_a_cross_direction_break_is_refused_before_writing():
    text = _first_vertical()
    refused = _break(text, 'top', 'Horizontal break', 2, 6)
    assert isinstance(refused, Refusal), refused
    assert (refused.message, refused.hint) == (CROSS_MESSAGE, CROSS_HINT)
    assert caller_fields(_verb('break_view'), refused) == ()
    with pytest.raises(InvalidBreakError):
        build(text + "top.add_break('y', 2.0, 6.0)\n")


def test_the_clash_binds_to_the_view_not_to_any_break():
    text = _first_vertical()
    other = _break(text, 'side', 'Horizontal break', 2, 6)
    assert isinstance(other, SourceEdit), other
    assert _breaks(other.text, 1) == [('y', 2.0, 6.0)]
    assert _breaks(other.text, 0) == [('x', -10.0, -5.0)]


def test_a_hit_on_the_view_finds_breaks_written_by_name():
    text = _first_vertical()
    refused = _break(text, _ViewHit(0), 'Horizontal break', 2, 6)
    assert isinstance(refused, Refusal), refused
    assert refused.message == CROSS_MESSAGE
    fine = _break(text, _ViewHit(1), 'Horizontal break', 2, 6)
    assert isinstance(fine, SourceEdit), fine


def test_a_hand_typed_keyword_break_still_counts():
    text = TWO_VIEWS + (
        "top.add_break(direction='x', start=-10.0, end=-5.0, gap=4.0)\n")
    refused = _break(text, 'top', 'Horizontal break', 2, 6)
    assert isinstance(refused, Refusal), refused
    assert refused.message == CROSS_MESSAGE


def test_an_overlapping_break_names_the_span_it_hits():
    text = _first_vertical()
    refused = _break(text, 'top', 'Vertical break', -6, 0)
    assert isinstance(refused, Refusal), refused
    assert (refused.message, refused.hint) == (
        'This break overlaps the break from -10 to -5 mm.',
        'Type a start and end outside -10 to -5 mm.')
    assert caller_fields(_verb('break_view'), refused) == ()


@pytest.mark.parametrize('direction,start,end', [
    ('x', -5, 0), ('x', -20, -10), ('x', -6, 0), ('x', -12, -4),
    ('x', -9, -6), ('x', -30, 30), ('y', 2, 6), ('y', -9, -6),
])
def test_the_verb_refuses_what_validate_break_or_local_breaks_rejects(
        direction, start, end):
    text = _first_vertical()
    emitted = _break(text, 'top', direction, start, end)
    assert isinstance(emitted, SourceEdit) is _draws(
        text, 'top', direction, start, end), emitted


def test_a_break_written_by_index_counts_for_the_named_view():
    text = TWO_VIEWS + "d.views[0].add_break('x', -10.0, -5.0)\n"
    assert _breaks(text) == [('x', -10.0, -5.0)]
    refused = _break(text, 'top', 'Horizontal break', 2, 6)
    assert isinstance(refused, Refusal), refused
    assert refused.message == CROSS_MESSAGE


def test_mirror_copy_horizontal_first():
    first = _break(TWO_VIEWS, 'top', 'Horizontal break', -10, -5)
    refused = _break(first.text, 'top', 'Vertical break', 2, 6)
    assert isinstance(refused, Refusal)
    assert (refused.message, refused.hint) == (
        'This view already has a horizontal break, and a view breaks in one '
        'direction only.',
        'Choose Horizontal break, or delete the horizontal break first.')
    assert caller_fields(_verb('break_view'), refused) == ()


@pytest.mark.parametrize('sheet,view,start,end,draws', [
    ("'1:1'", None, 0, 2, False),
    ("'1:1'", None, 0, 3, False),
    ("'1:1'", None, 0, 3 + 5e-10, False),      # inside the kernel's _EPS
    ("'1:1'", None, 0, 3 + 1e-9, False),       # gap == span - _EPS exactly
    ("'1:1'", None, 0, 3 + 2e-9, True),
    ("'1:1'", None, 0, 4, True),
    ("'1:10'", None, 0, 20, False),
    ("'1:10'", None, 0, 30, False),
    ("'1:10'", None, 0, 31, True),
    ("'2:1'", None, 0, 1.5, False),
    ("'2:1'", None, 0, 1.6, True),
    ("'1:1'", "'1:4'", 0, 12, False),
    ("'1:1'", "'1:4'", 0, 12 + 1e-9, False),
    ("'1:1'", "'1:4'", 0, 13, True),
    ("'1:1'", '0.25', 0, 12, False),
    ("'1:1'", '0.25', 0, 13, True),
    ("'1:10'", "'1:1'", 0, 4, True),
])
def test_a_break_too_short_to_draw_is_refused_at_the_views_scale(
        sheet, view, start, end, draws):
    text = _scaled(sheet, view)
    assert _draws(text, 'top', 'x', start, end) is draws
    emitted = _break(text, 'top', 'Vertical break', start, end)
    assert isinstance(emitted, SourceEdit) is draws, emitted


def test_the_too_short_copy_names_the_scale_and_the_gap():
    verb = _verb('break_view')
    tenth = _break(_scaled("'1:10'"), 'top', 'Vertical break', 0, 20)
    assert (tenth.message, tenth.hint) == _short('1:10', 30)
    one = _break(_scaled(), 'top', 'Horizontal break', 0, 2)
    assert (one.message, one.hint) == _short('1:1', 3)
    numeric = _break(_scaled(view='0.25'), 'top', 'Vertical break', 0, 12)
    assert (numeric.message, numeric.hint) == _short('1:4', 12)
    for refused in (tenth, one, numeric):
        assert caller_fields(verb, refused) == ()


def test_a_positional_view_scale_counts():
    text = TWO_VIEWS + (
        "far = d.view(_OrthographicView(part, 'top', (300.0, 50.0), '1:4'))\n")
    refused = _break(text, 'far', 'Vertical break', 0, 12)
    assert (refused.message, refused.hint) == _short('1:4', 12)
    assert isinstance(_break(text, 'far', 'Vertical break', 0, 13), SourceEdit)


def test_an_auxiliary_view_breaks_at_its_parents_scale():
    aux = "aux = d.auxiliary_view(top, face='Cut1.slope', distance=36.0)\n"
    text = _scaled(view="'1:4'") + aux
    refused = _break(text, 'aux', 'Vertical break', 0, 10)
    assert (refused.message, refused.hint) == _short('1:4', 12)
    assert isinstance(_break(text, 'aux', 'Vertical break', 0, 13), SourceEdit)
    inherits = _scaled("'1:10'") + aux
    refused = _break(inherits, 'aux', 'Vertical break', 0, 20)
    assert (refused.message, refused.hint) == _short('1:10', 30)


@pytest.mark.parametrize('text,target', [
    (TWO_VIEWS.replace("Sheet.B(scale='1:1')", 'Sheet.B(scale=S)').replace(
        'part = _Part()', "part = _Part()\nS = '1:10'"), 'top'),
    (TWO_VIEWS + 'top.scale = 0.1\n', 'top'),
    (TWO_VIEWS + "d.sheet = _replace(d.sheet, scale='1:10')\n", 'top'),
    (TWO_VIEWS + (
        "s2 = d.add_sheet(Sheet.B(scale='1:10'))\n"
        "far = s2.view(_OrthographicView(part=part, projection='top', "
        "pos=(180.0, 150.0)))\n"), 'far'),
    (FIXTURE.replace(
        "top = d.view(_OrthographicView(part=part, projection='front', "
        "pos=(180.0, 150.0)))\n",
        "d.standard_layout('three_view', part)\n"), _ViewHit(0)),
])
def test_the_scale_check_writes_when_the_source_does_not_say(text, target):
    assert text != TWO_VIEWS and text != FIXTURE
    emitted = _break(text, target, 'Vertical break', 0, 2)
    assert isinstance(emitted, SourceEdit), emitted


def test_the_sheet_verb_fails_open_and_the_title_block_verb_does_not():
    sized = _verb('sheet').emit(TWO_VIEWS, size='B', scale='1:10')
    assert 'scale=_sized.scale' in sized.text
    assert isinstance(
        _break(sized.text, 'top', 'Vertical break', 0, 2), SourceEdit)
    titled = _verb('title_block').emit(TWO_VIEWS, title_block='tb.svg')
    assert 'd.sheet = _replace(d.sheet, title_block=' in titled.text
    refused = _break(titled.text, 'top', 'Vertical break', 0, 2)
    assert (refused.message, refused.hint) == _short('1:1', 3)


def test_direction_beats_length_and_length_beats_place():
    text = _first_vertical()
    cross = _break(text, 'top', 'Horizontal break', 0, 2)
    assert (cross.message, cross.hint) == (CROSS_MESSAGE, CROSS_HINT)
    short = _break(text, 'top', 'Vertical break', -7, -5)
    assert (short.message, short.hint) == _short('1:1', 3)


@pytest.mark.parametrize('end,writes', [
    (2 + 1e-12, False), (2 + 1e-9, False), (2 + 2e-9, True),
])
def test_start_and_end_use_the_kernel_tolerance(end, writes):
    text = TWO_VIEWS + 'top.scale = None\n'     # the scale check fails open
    emitted = _break(text, 'top', 'Vertical break', 2, end)
    assert isinstance(emitted, SourceEdit) is writes, emitted
    if not writes:
        assert emitted.message == 'Break view start must be less than its end.'


def test_every_break_on_the_view_is_checked_for_overlap():
    text = TWO_VIEWS + (
        "top.add_break('x', -20.0, -15.0)\n"
        "top.add_break('x', -10.0, -5.0)\n")
    refused = _break(text, 'top', 'Vertical break', -6, 0)
    assert (refused.message, refused.hint) == (
        'This break overlaps the break from -10 to -5 mm.',
        'Type a start and end outside -10 to -5 mm.')


def test_a_list_axis_in_the_file_is_skipped_not_raised():
    text = TWO_VIEWS + "top.add_break(['x'], 1.0, 2.0)\n"
    emitted = _break(text, 'top', 'Vertical break', -10, -5)
    assert isinstance(emitted, SourceEdit), emitted


def test_the_verb_and_the_kernel_share_the_default_gap():
    gap = inspect.signature(OrthographicView.add_break).parameters['gap']
    assert gap.default == DEFAULT_BREAK_GAP_MM
