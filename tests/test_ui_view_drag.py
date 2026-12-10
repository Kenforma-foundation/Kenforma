"""
U1 item 6 — drag a view on a drawing sheet.

Cloud tier: no Qt, no OpenCASCADE. ``kenforma.ui.view_drag`` is the half
of the gesture that decides *which* view was grabbed and *what text* the
drop writes, so all of that is checkable here and only the mouse is not.

The sweep at the bottom is the one that matters most. Its ancestor —
``mate_emit``'s sweep writing a mate into every shipped assembly —
caught a one-versus-two line shift that put the new call inside the
previous one, on a file no unit test had. Same idea: move every view of
every shipped ``.kendraw`` and check the result is still the file the
author had, plus one number.
"""

import ast
from pathlib import Path

import pytest

from kenforma.ui.picking import Refusal
from kenforma.ui.view_drag import (
    GRAB_PAD_MM,
    PositionEdit,
    ViewBox,
    apply_move,
    constant_name_for,
    format_position,
    sheet_point,
    view_at,
    view_boxes,
)

_DRAWINGS_DIR = Path(__file__).resolve().parents[1] / 'drawings'
DRAWINGS = sorted(
    path for path in _DRAWINGS_DIR.glob('*.kendraw')
    if not path.name.startswith('.'))


# ── Fixtures: sources, not files ──────────────────────────────────────────────

LITERAL_SOURCE = '''\
from kenforma.drawing import Drawing, OrthographicView, Sheet

SHEET_SCALE = '1:1'

d = Drawing(sheet=Sheet.B(scale=SHEET_SCALE))
part = d.load_part(__file__, '../examples/bracket.kenforma')

top = d.view(OrthographicView(
    part       = part,
    projection = 'top',
    pos        = (216, 180),
))
'''

NAMED_SOURCE = '''\
from kenforma.drawing import Drawing, OrthographicView, Sheet

TOP_POS = (216, 180)

d = Drawing(sheet=Sheet.B())
part = d.load_part(__file__, '../examples/bracket.kenforma')

top = d.view(OrthographicView(part=part, projection='top', pos=TOP_POS))
'''


def box(index=0, label='top', x_min=140, y_min=130, x_max=292, y_max=230):
    return ViewBox(index, label, x_min, y_min, x_max, y_max)


def pos_keyword(source, which=0):
    """The ``pos=`` keyword node of the ``which``-th view constructor."""
    tree = ast.parse(source)
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == 'view']
    ctor = calls[which].args[0]
    return next(k for k in ctor.keywords if k.arg == 'pos')


def module_assign(source, name):
    """The single module-scope assignment of ``name``, or None."""
    found = [n for n in ast.parse(source).body
             if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name
                     for t in n.targets)]
    assert len(found) <= 1, f'{name} assigned {len(found)} times'
    return found[0] if found else None


# ── The sheet's own coordinates ───────────────────────────────────────────────

def test_the_svg_is_millimetres_with_y_upside_down():
    """viewBox is 0 0 w h in mm under an outer flip, so only Y moves."""
    assert sheet_point(216.0, 99.4, 279.4) == pytest.approx((216.0, 180.0))


def test_the_flip_is_its_own_inverse():
    x, y = sheet_point(*sheet_point(216.0, 99.4, 279.4), 279.4)
    assert (x, y) == pytest.approx((216.0, 99.4))


# ── Which view was grabbed ────────────────────────────────────────────────────

def test_a_point_inside_a_view_grabs_it():
    assert view_at([box()], 216, 180).label == 'top'


def test_a_point_off_the_view_grabs_nothing():
    assert view_at([box()], 20, 20) is None


def test_the_pad_extends_the_grab_but_not_indefinitely():
    """Dimensions and leaders sit outside the geometry bbox."""
    b = box()
    assert view_at([b], b.x_max + GRAB_PAD_MM - 0.1, 180) is not None
    assert view_at([b], b.x_max + GRAB_PAD_MM + 0.1, 180) is None


def test_the_smaller_of_two_overlapping_views_wins():
    """A detail view sits on top of the view it details; the big one is
    reachable everywhere else, so the small one is what was aimed at."""
    big = ViewBox(0, 'front', 0, 0, 200, 200)
    small = ViewBox(1, 'detail', 90, 90, 110, 110)
    assert view_at([big, small], 100, 100).label == 'detail'
    assert view_at([big, small], 20, 20).label == 'front'


def test_a_tie_goes_to_the_earlier_view_rather_than_to_chance():
    a = ViewBox(0, 'front', 0, 0, 100, 100)
    b = ViewBox(1, 'back', 0, 0, 100, 100)
    assert view_at([a, b], 50, 50).index == 0
    assert view_at([b, a], 50, 50).index == 0


def test_moved_to_translates_the_whole_footprint():
    moved = box().moved_to(100, 100)
    assert moved.centre == (100, 100)
    assert moved.x_max - moved.x_min == box().x_max - box().x_min


# ── Footprints from a drawing ─────────────────────────────────────────────────

class _Bbox:
    def __init__(self, bbox):
        self.bbox = bbox


class _Part:
    def __init__(self, lo=(0., 0., 0.), hi=(0.1524, 0.1016, 0.00635)):
        self._lo, self._hi = lo, hi

    def bbox_si(self):
        return (self._lo, self._hi)


class _View:
    def __init__(self, pos, projection='top', scale=1.0, part=None,
                 hlr=None):
        self.pos = pos
        self.projection = projection
        self.effective_scale = scale
        self.part = part
        self._hidden_line_data = hlr


class _Drawing:
    def __init__(self, views):
        self.views = views


def test_a_rendered_view_is_boxed_from_its_own_hlr_bbox():
    v = _View((216, 180), hlr=_Bbox((-76.2, -50.8, 76.2, 50.8)))
    b, = view_boxes(_Drawing([v]))
    assert b.exact is True
    assert (b.x_min, b.x_max) == (139.8, 292.2)
    assert b.centre == (216, 180)


def test_the_scale_is_applied_to_the_footprint():
    v = _View((100, 100), scale=0.5, hlr=_Bbox((-100., -100., 100., 100.)))
    b, = view_boxes(_Drawing([v]))
    assert (b.x_min, b.x_max) == (50.0, 150.0)


def test_an_unrendered_view_falls_back_to_the_analytic_part_bbox():
    """No OCC anywhere: the same extent auto-layout places views with."""
    v = _View((216, 180), projection='top', part=_Part())
    b, = view_boxes(_Drawing([v]))
    assert b.exact is False
    assert b.x_max - b.x_min == pytest.approx(152.4)   # dx, the top view
    assert b.y_max - b.y_min == pytest.approx(101.6)   # dy


def test_hlr_is_read_but_never_triggered():
    """Computing it is an OpenCASCADE call and this module makes none."""
    class Exploding(_View):
        def hidden_line_data(self):
            raise AssertionError('view_boxes must not run HLR')

    v = Exploding((216, 180), part=_Part())
    assert view_boxes(_Drawing([v]))[0].exact is False


def test_a_view_with_no_extent_gets_no_box_rather_than_an_empty_one():
    """A zero box at the right centre would silently win every tie."""
    assert view_boxes(_Drawing([_View((216, 180))])) == []


# ── The edit: a position that is already named ────────────────────────────────

def test_a_named_position_is_rewritten_in_place():
    edit = apply_move(NAMED_SOURCE, 0, 100.0, 90.0, view_count=1)
    assert isinstance(edit, PositionEdit)
    assert edit.promoted is False
    assert edit.constant_name == 'TOP_POS'
    assert 'TOP_POS = (100.0, 90.0)' in edit.text
    assert 'pos=TOP_POS' in edit.text          # the call site is untouched


def test_rewriting_a_named_position_changes_one_line_and_no_others():
    edit = apply_move(NAMED_SOURCE, 0, 100.0, 90.0, view_count=1)
    before = NAMED_SOURCE.splitlines()
    after = edit.text.splitlines()
    assert len(before) == len(after)
    differing = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    assert differing == [edit.constant_line - 1]


def test_the_constant_line_points_at_the_constant():
    edit = apply_move(NAMED_SOURCE, 0, 100.0, 90.0, view_count=1)
    line = edit.text.splitlines()[edit.constant_line - 1]
    assert line.startswith('TOP_POS =')


# ── The edit: a literal at the call site, promoted ────────────────────────────

def test_a_call_site_literal_is_promoted_to_a_named_constant():
    edit = apply_move(LITERAL_SOURCE, 0, 100.0, 90.0, view_count=1)
    assert isinstance(edit, PositionEdit)
    assert edit.promoted is True
    assert edit.constant_name == 'TOP_POS'
    assert 'TOP_POS = (100.0, 90.0)' in edit.text
    assert '(216, 180)' not in edit.text


def test_the_promoted_call_site_now_names_the_constant():
    edit = apply_move(LITERAL_SOURCE, 0, 100.0, 90.0, view_count=1)
    keyword = pos_keyword(edit.text)
    assert isinstance(keyword.value, ast.Name)
    assert keyword.value.id == 'TOP_POS'


def test_the_constant_lands_after_the_last_module_constant():
    """Beside the numbers the author already edits, not at the end."""
    edit = apply_move(LITERAL_SOURCE, 0, 100.0, 90.0, view_count=1)
    lines = edit.text.splitlines()
    assert lines.index('TOP_POS = (100.0, 90.0)') > \
        lines.index("SHEET_SCALE = '1:1'")
    assert lines.index('TOP_POS = (100.0, 90.0)') < \
        lines.index('top = d.view(OrthographicView(')


def test_the_constant_lands_after_the_imports_when_there_are_none():
    source = LITERAL_SOURCE.replace("SHEET_SCALE = '1:1'\n\n", '')
    edit = apply_move(source, 0, 100.0, 90.0, view_count=1)
    lines = edit.text.splitlines()
    assert lines.index('TOP_POS = (100.0, 90.0)') > \
        lines.index('from kenforma.drawing import Drawing, '
                    'OrthographicView, Sheet')


def test_promotion_is_idempotent_after_the_first_drag():
    """The second drag rewrites a number; it does not promote again."""
    first = apply_move(LITERAL_SOURCE, 0, 100.0, 90.0, view_count=1)
    second = apply_move(first.text, 0, 120.0, 95.0, view_count=1)
    assert second.promoted is False
    assert second.constant_name == 'TOP_POS'
    assert len(second.text.splitlines()) == len(first.text.splitlines())
    assert 'TOP_POS = (120.0, 95.0)' in second.text


def test_a_pos_written_across_several_lines_still_collapses_correctly():
    """The literal spans four lines and the constant is inserted above
    it, so the two edits must not each assume the other did nothing."""
    source = LITERAL_SOURCE.replace(
        '    pos        = (216, 180),\n',
        '    pos        = (\n        216,\n        180,\n    ),\n')
    edit = apply_move(source, 0, 100.0, 90.0, view_count=1)
    assert isinstance(edit, PositionEdit)
    assert edit.text.splitlines()[edit.constant_line - 1] == \
        'TOP_POS = (100.0, 90.0)'
    assert pos_keyword(edit.text).value.id == 'TOP_POS'


def test_a_promoted_name_that_is_taken_gets_a_suffix_rather_than_a_clash():
    source = LITERAL_SOURCE.replace("SHEET_SCALE = '1:1'",
                                    "TOP_POS = 'not a position'")
    edit = apply_move(source, 0, 100.0, 90.0, view_count=1)
    assert edit.constant_name == 'TOP_POS_2'
    assert "TOP_POS = 'not a position'" in edit.text


def test_the_name_comes_from_the_authors_own_variable():
    source = LITERAL_SOURCE.replace('top = d.view(', 'plan_view = d.view(')
    edit = apply_move(source, 0, 100.0, 90.0, view_count=1)
    assert edit.constant_name == 'PLAN_VIEW_POS'


def test_an_unbound_registration_falls_back_to_the_projection():
    """Nothing to name it after but the view's own projection."""
    source = LITERAL_SOURCE.replace('top = d.view(', 'd.view(')
    edit = apply_move(source, 0, 100.0, 90.0, view_count=1, label='top')
    assert edit.constant_name == 'TOP_POS'


def test_a_view_with_no_name_at_all_is_numbered():
    source = LITERAL_SOURCE.replace('top = d.view(', 'd.view(')
    edit = apply_move(source, 0, 100.0, 90.0, view_count=1)
    assert edit.constant_name == 'VIEW_1_POS'


def test_constant_name_for_never_returns_something_unusable():
    assert constant_name_for(None, '', 3, set()) == 'VIEW_4_POS'
    assert constant_name_for('sec A-A', None, 0, set()) == 'SEC_A_A_POS'


# ── Refusals ──────────────────────────────────────────────────────────────────

def refusal(source, *, count=1, index=0, label='top'):
    got = apply_move(source, index, 1.0, 2.0, view_count=count, label=label)
    assert isinstance(got, Refusal), f'expected a refusal, got {got!r}'
    return got


def test_source_that_does_not_parse_is_refused_by_line():
    got = refusal('d = Drawing(\n')
    assert 'line 1' in got.message or 'line 2' in got.message
    assert 'F5' in got.fix


def test_a_sheet_with_more_views_than_the_file_makes_by_hand_is_refused():
    """standard_layout('three_view') makes three views out of one call,
    so no view on screen can be matched to a call in the text."""
    got = refusal(LITERAL_SOURCE, count=3)
    assert '3 views' in got.message and '1 of them' in got.message
    assert 'standard_layout' in got.fix


def test_a_computed_position_is_refused_and_quoted_back():
    source = LITERAL_SOURCE.replace('(216, 180)', '(MARGIN + 40, 180)')
    got = refusal(source)
    assert 'MARGIN + 40' in got.message
    assert 'guess' in got.fix


def test_a_position_from_a_call_is_refused():
    source = LITERAL_SOURCE.replace('(216, 180)', 'centre_of(sheet)')
    got = refusal(source)
    assert 'centre_of(sheet)' in got.message


def test_a_name_assigned_twice_is_refused_naming_both_lines():
    source = NAMED_SOURCE.replace('d = Drawing',
                                  'TOP_POS = (10, 20)\n\nd = Drawing')
    got = refusal(source)
    assert 'more than one line' in got.message
    assert '3' in got.message and '5' in got.message


def test_a_name_this_file_does_not_assign_is_refused():
    source = NAMED_SOURCE.replace('TOP_POS = (216, 180)\n\n', '')
    got = refusal(source)
    assert 'not assigned at module scope' in got.message


def test_a_name_holding_something_other_than_a_pair_is_refused():
    source = NAMED_SOURCE.replace('TOP_POS = (216, 180)',
                                  "TOP_POS = 'over there'")
    got = refusal(source)
    assert 'not a pair of numbers' in got.message
    assert "'over there'" in got.message


def test_a_three_element_position_is_not_a_pair():
    source = NAMED_SOURCE.replace('(216, 180)', '(216, 180, 0)')
    assert isinstance(refusal(source), Refusal)


def test_a_view_with_no_pos_is_refused_with_the_lines_to_paste():
    source = LITERAL_SOURCE.replace('    pos        = (216, 180),\n', '')
    got = refusal(source)
    assert 'no pos=' in got.message
    assert 'TOP_POS = (1.0, 2.0)' in got.fix
    assert 'pos = TOP_POS' in got.fix


def test_a_registration_that_cannot_be_followed_is_refused():
    source = LITERAL_SOURCE.replace(
        'top = d.view(OrthographicView(\n'
        '    part       = part,\n'
        '    projection = \'top\',\n'
        '    pos        = (216, 180),\n'
        '))\n',
        'top = d.view(make_view(part))\n')
    got = refusal(source)
    assert 'cannot follow' in got.message
    assert 'OrthographicView' in got.fix


def test_an_index_past_the_end_is_refused_rather_than_raising():
    got = refusal(LITERAL_SOURCE, index=7, count=1)
    assert 'not in this file' in got.message


def test_a_refusal_writes_nothing():
    """Every refusal above must leave the caller with the original."""
    for source in (LITERAL_SOURCE.replace('(216, 180)', '(A + 1, 2)'),
                   'd = Drawing(\n'):
        got = apply_move(source, 0, 1.0, 2.0, view_count=1)
        assert isinstance(got, Refusal)
        assert not hasattr(got, 'text')


# ── Two views, so the index has to mean something ─────────────────────────────

TWO_VIEWS = '''\
from kenforma.drawing import Drawing, OrthographicView, Sheet

d = Drawing(sheet=Sheet.C())
part = d.load_part(__file__, '../examples/wing.kenforma')

planform = d.view(OrthographicView(part=part, projection='top',
                                   pos=(150, 190)))
section = d.view(OrthographicView(part=part, projection='front',
                                  pos=(150, 90)))
'''


@pytest.mark.parametrize('index,name,other', [
    (0, 'PLANFORM_POS', '(150, 90)'),
    (1, 'SECTION_POS', '(150, 190)'),
])
def test_the_index_selects_the_right_view_and_leaves_the_other_alone(
        index, name, other):
    edit = apply_move(TWO_VIEWS, index, 200.0, 100.0,
                      view_count=2)
    assert edit.constant_name == name
    assert f'{name} = (200.0, 100.0)' in edit.text
    assert other in edit.text          # the view nobody dragged


# ── Formatting ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('x,y,text', [
    (216.0, 180.0, '(216.0, 180.0)'),
    (216.04, 180.06, '(216.0, 180.1)'),
    (-10.0, 0.0, '(-10.0, 0.0)'),
])
def test_a_position_is_written_to_a_tenth_of_a_millimetre(x, y, text):
    assert format_position(x, y) == text


def test_a_negative_literal_still_reads_as_a_pair():
    """The parser keeps the unary minus as its own node."""
    source = NAMED_SOURCE.replace('(216, 180)', '(-10, 180)')
    edit = apply_move(source, 0, 1.0, 2.0, view_count=1)
    assert isinstance(edit, PositionEdit)


# ── The sweep: every view of every shipped drawing ────────────────────────────

def _registration_count(source: str) -> int:
    return sum(
        1 for n in ast.walk(ast.parse(source))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
        and n.func.attr == 'view' and n.args)


@pytest.mark.parametrize('path', DRAWINGS, ids=lambda p: p.stem)
def test_every_view_of_every_shipped_drawing_can_be_moved(path):
    """The ancestor of this test caught a one-versus-two line shift that
    wrote a mate inside the previous call. Nothing here executes the
    drawing — that would need OpenCASCADE — but the file it produces has
    to parse, and the moved view has to read back at the new position."""
    source = path.read_text(encoding='utf-8')
    count = _registration_count(source)
    assert count >= 1, f'{path.name} registers no views'

    for index in range(count):
        edit = apply_move(source, index, 123.0, 45.0,
                          view_count=count)
        assert isinstance(edit, PositionEdit), \
            f'{path.name} view {index}: {edit}'

        ast.parse(edit.text)                       # still a Python file

        keyword = pos_keyword(edit.text, index)
        assert isinstance(keyword.value, ast.Name)
        assign = module_assign(edit.text, keyword.value.id)
        assert assign is not None
        assert ast.literal_eval(assign.value) == (123.0, 45.0)


@pytest.mark.parametrize('path', DRAWINGS, ids=lambda p: p.stem)
def test_moving_a_view_leaves_every_other_line_of_the_file_alone(path):
    """Two lines change at most: the call site and the new constant."""
    source = path.read_text(encoding='utf-8')
    count = _registration_count(source)
    edit = apply_move(source, 0, 123.0, 45.0, view_count=count)

    before = source.splitlines()
    after = edit.text.splitlines()
    assert len(after) - len(before) <= 2        # constant, plus a blank

    kept = [line for line in before if line not in after]
    assert len(kept) <= 1, f'{path.name} lost lines: {kept}'
