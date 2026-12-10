"""Auxiliary view, Break view and Crop view verbs, and the index fix.

``d.auxiliary_view(...)`` registers one view and one callout, so the
source catalog counts it in both ``d.views`` and ``d.annotations``.
"""

import ast

import pytest

from kenforma.drawing.commands import (
    Refusal, SourceEdit, SourceSpan, _annotate_nodes, _index_at,
    _span_kind, _view_catalog, _view_nodes, build, drawing_verbs,
)

FIXTURE = """\
from kenforma.drawing import Drawing, Sheet


class _Part:
    def __init__(self):
        self._unposed_bbox_si = self.bbox_si

    def bbox_si(self):
        return ((0.0, 0.0, 0.0), (0.04, 0.03, 0.005))

    def _unposed_bbox_si(self):
        return self.bbox_si()


part = _Part()
d = Drawing(sheet=Sheet.B(scale='1:1'))
from kenforma.drawing.view.orthographic import OrthographicView as _OrthographicView
top = d.view(_OrthographicView(part=part, projection='front', pos=(180.0, 150.0)))
"""

AUX_SOURCE = """\
d.view(OrthographicView(part=p, projection="front", pos=(1.0, 1.0)))
d.auxiliary_view(d.views[0], face="Cut1.slope", distance=36.0)
top = d.view(OrthographicView(part=p, projection="top", pos=(1.0, 1.0)))
d.view(DetailView(part=p, projection="front", pos=(1.0, 1.0),
                  center_3d=(0.0, 0.0, 0.0), radius_3d=1.0))
d.annotate(Note("A"))
"""


class _ViewHit:
    def __init__(self, index):
        self.index = index
        self.x_min = self.y_min = 0.0
        self.x_max = self.y_max = 1.0


class _DimensionHit:
    def __init__(self, index):
        self.index = index
        self.text_pos = (0.0, 0.0)


def _verb(verb_id):
    return next(verb for verb in drawing_verbs() if verb.id == verb_id)


def _added(result):
    assert isinstance(result, SourceEdit), result
    return result.text[len(FIXTURE):]


# ── index fix ────────────────────────────────────────────────────────────────

def test_the_catalog_counts_an_auxiliary_view():
    rows = _view_catalog(ast.parse(AUX_SOURCE))
    assert [row['ctor'] for row in rows] == [
        'OrthographicView', 'AuxiliaryView', 'OrthographicView', 'DetailView']
    assert [row['expr'] for row in rows] == [
        'd.views[0]', 'd.views[1]', 'top', 'd.views[3]']


def test_view_and_annotation_slots_include_the_auxiliary_line():
    tree = ast.parse(AUX_SOURCE)
    assert [node.lineno for node in _view_nodes(tree)] == [1, 2, 3, 4]
    assert [node.lineno for node in _annotate_nodes(tree)] == [2, 6]
    assert _index_at(tree, 4, 'view') == 3
    assert _index_at(tree, 6, 'annotation') == 1


# ── emitted source ───────────────────────────────────────────────────────────

@pytest.mark.parametrize('target, expr', [
    ('top', 'top'),
    (_ViewHit(0), 'd.views[0]'),
])
def test_each_verb_writes_one_line_on_the_chosen_view(target, expr):
    aux = _verb('auxiliary_view').emit(
        FIXTURE, target=target, face_name='Cut1.slope', distance='36')
    assert _added(aux) == (
        f"d.auxiliary_view({expr}, face='Cut1.slope', distance=36.0)\n")
    broken = _verb('break_view').emit(
        FIXTURE, target=target, direction='Vertical break', start='-10', end=10)
    assert _added(broken) == f"{expr}.add_break('x', -10.0, 10.0)\n"
    cropped = _verb('crop_view').emit(
        FIXTURE, target=target, x_min=-20, y_min=-15, x_max=20, y_max='15')
    assert _added(cropped) == (
        f'{expr}.crop(rectangle=(-20.0, -15.0, 20.0, 15.0))\n')


def test_break_direction_combo_maps_to_the_removed_span_axis():
    field = next(
        row for row in _verb('break_view').caller_fields if row.name == 'direction')
    assert field.label == 'Break'
    assert field.choices(None, {}) == ('Vertical break', 'Horizontal break')
    vertical = _verb('break_view').emit(
        FIXTURE, target='top', direction='Vertical break', start=1, end=5)
    assert _added(vertical) == "top.add_break('x', 1.0, 5.0)\n"
    horizontal = _verb('break_view').emit(
        FIXTURE, target='top', direction='Horizontal break', start=1, end=5)
    assert _added(horizontal) == "top.add_break('y', 1.0, 5.0)\n"
    axis = _verb('break_view').emit(
        FIXTURE, target='top', direction='X', start=1, end=5)
    assert _added(axis) == "top.add_break('x', 1.0, 5.0)\n"


def test_break_and_crop_build_onto_the_view():
    broken = _verb('break_view').emit(
        FIXTURE, target='top', direction='y', start=2.0, end=8.0)
    drawing = build(broken.text)
    assert len(drawing.views[0]._breaks) == 1
    cropped = _verb('crop_view').emit(
        FIXTURE, target='top', x_min=0, y_min=0, x_max=30, y_max=20)
    drawing = build(cropped.text)
    assert drawing.views[0]._crop is not None


def _line_span(source, needle):
    for lineno, line in enumerate(source.splitlines(), start=1):
        if needle in line:
            return SourceSpan(
                start_line=lineno, end_line=lineno,
                start_col=0, end_col=len(line), text=line,
            )
    raise AssertionError(needle)


def test_break_on_a_named_aux_view_lands_after_it():
    named = FIXTURE + (
        "aux = d.auxiliary_view(top, face='Cut1.slope', distance=36.0)\n")
    broken = _verb('break_view').emit(
        named, target='aux', direction='x', start=0, end=5)
    assert isinstance(broken, SourceEdit), broken
    aux_at = broken.text.index("aux = d.auxiliary_view")
    break_at = broken.text.index("aux.add_break('x', 0.0, 5.0)")
    assert aux_at < break_at
    ast.parse(broken.text)


def test_crop_on_a_bare_aux_view_hit_lands_after_it():
    bare = FIXTURE + (
        "d.auxiliary_view(top, face='Cut1.slope', distance=36.0)\n")
    cropped = _verb('crop_view').emit(
        bare, target=_ViewHit(1), x_min=-5, y_min=-5, x_max=5, y_max=5)
    assert isinstance(cropped, SourceEdit), cropped
    aux_at = cropped.text.index("d.auxiliary_view(top,")
    crop_at = cropped.text.index(
        'd.views[1].crop(rectangle=(-5.0, -5.0, 5.0, 5.0))')
    assert aux_at < crop_at


def test_a_second_crop_lands_after_the_first_and_wins_at_build():
    first = _verb('crop_view').emit(
        FIXTURE, target='top', x_min=0, y_min=0, x_max=30, y_max=20)
    second = _verb('crop_view').emit(
        first.text, target='top', x_min=-5, y_min=-5, x_max=5, y_max=5)
    assert isinstance(second, SourceEdit), second
    first_line = 'top.crop(rectangle=(0.0, 0.0, 30.0, 20.0))'
    last_line = 'top.crop(rectangle=(-5.0, -5.0, 5.0, 5.0))'
    assert second.text.index(first_line) < second.text.index(last_line)
    drawing = build(second.text)
    crop = drawing.views[0]._crop
    assert (crop.xmin, crop.ymin, crop.xmax, crop.ymax) == (
        -5.0, -5.0, 5.0, 5.0)


def test_a_second_auxiliary_view_keeps_the_earlier_index():
    first = _verb('auxiliary_view').emit(
        FIXTURE, target='top', face_name='Cut1.slope', distance=36)
    second = _verb('auxiliary_view').emit(
        first.text, target='top', face_name='Cut1.slope', distance=40)
    assert isinstance(second, SourceEdit), second
    first_line = (
        "d.auxiliary_view(top, face='Cut1.slope', distance=36.0)")
    last_line = (
        "d.auxiliary_view(top, face='Cut1.slope', distance=40.0)")
    assert second.text.index(first_line) < second.text.index(last_line)
    rows = _view_catalog(ast.parse(second.text))
    assert [row['ctor'] for row in rows] == [
        '_OrthographicView', 'AuxiliaryView', 'AuxiliaryView']
    assert [row['expr'] for row in rows] == [
        'top', 'd.views[1]', 'd.views[2]']


def test_a_source_span_on_an_auxiliary_view_resolves_to_that_view():
    named_line = "aux = d.auxiliary_view(top, face='Cut1.slope', distance=36.0)"
    named = FIXTURE + named_line + '\n'
    assert _span_kind(named_line) == 'view'
    broken = _verb('break_view').emit(
        named, target=_line_span(named, named_line),
        direction='x', start=0, end=5)
    assert isinstance(broken, SourceEdit), broken
    assert "aux.add_break('x', 0.0, 5.0)" in broken.text
    bare_line = "d.auxiliary_view(top, face='Cut1.slope', distance=36.0)"
    bare = FIXTURE + bare_line + '\n'
    assert _span_kind(bare_line) == 'view'
    cropped = _verb('crop_view').emit(
        bare, target=_line_span(bare, bare_line),
        x_min=-5, y_min=-5, x_max=5, y_max=5)
    assert isinstance(cropped, SourceEdit), cropped
    assert 'd.views[1].crop(rectangle=(-5.0, -5.0, 5.0, 5.0))' in cropped.text


# ── refusals ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('verb_id, noun', [
    ('auxiliary_view', 'Auxiliary view'),
    ('break_view', 'Break view'),
    ('crop_view', 'Crop view'),
])
def test_no_view_chosen_refuses_and_greys_on_an_empty_sheet(verb_id, noun):
    verb = _verb(verb_id)
    assert verb.available(None) is not True
    refused = verb.emit(FIXTURE)
    assert isinstance(refused, Refusal)
    assert refused.message == f'{noun} needs a view already on the sheet.'
    on_dimension = verb.emit(FIXTURE, target=_DimensionHit(0))
    assert isinstance(on_dimension, Refusal)
    assert on_dimension.message == f'{noun} needs a view already on the sheet.'


@pytest.mark.parametrize('verb_id, options, message', [
    ('auxiliary_view', dict(face_name='F', distance=0),
     'Auxiliary view distance must be more than 0 mm.'),
    ('auxiliary_view', dict(face_name='  ', distance=36),
     'Auxiliary view needs a face and a distance.'),
    ('break_view', dict(direction='z', start=0, end=1),
     'Break view needs a direction, a start, and an end.'),
    ('break_view', dict(direction='x', start=5, end=5),
     'Break view start must be less than its end.'),
    ('break_view', dict(direction='x', start='nan', end=5),
     'Break view needs a direction, a start, and an end.'),
    ('crop_view', dict(x_min=0, y_min=0, x_max=0, y_max=1),
     'Crop view minimums must be less than its maximums.'),
    ('crop_view', dict(x_min=0, y_min=0, x_max=1, y_max='inf'),
     'Crop view needs Left, Bottom, Right, and Top.'),
])
def test_bad_values_refuse_and_write_nothing(verb_id, options, message):
    refused = _verb(verb_id).emit(FIXTURE, target='top', **options)
    assert isinstance(refused, Refusal), refused
    assert refused.message == message


def test_auxiliary_refuses_a_parent_that_is_not_orthographic():
    source = FIXTURE + (
        'from kenforma.drawing.view.detail import DetailView as _DetailView\n'
        'det = d.view(_DetailView(part=part, projection="front", '
        'pos=(300.0, 160.0), center_3d=(0.0, 0.0, 0.0), radius_3d=5.0))\n'
    )
    refused = _verb('auxiliary_view').emit(
        source, target='det', face_name='F', distance=36)
    assert isinstance(refused, Refusal)
    assert refused.message == (
        'Auxiliary view needs a principal orthographic view as its parent.')
