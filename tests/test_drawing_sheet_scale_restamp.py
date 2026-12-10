"""Replacing a drawing's sheet rescales the views already on it.

``_attach_view`` stamps the sheet's scale on a view when it is
attached. ``d.sheet = ...`` (the Sheet size & scale verb, or a
hand edit) replaced the sheet without restamping, so the title
block said 1:2 while the part was drawn at 1:1.
"""

from dataclasses import replace

from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.commands import build, drawing_verbs
from kenforma.drawing.view.orthographic import OrthographicView

from tests.test_drawing_view_edit_verbs import FIXTURE


def _verb(verb_id):
    return next(row for row in drawing_verbs() if row.id == verb_id)


def _sheet_verb(source, size, scale):
    return _verb('sheet').emit(source, size=size, scale=scale).text


def _inheriting(drawing):
    return [v for v in drawing.views if v.scale is None]


def test_the_sheet_verb_rescales_a_view_that_inherits_the_sheet_scale():
    drawing = build(_sheet_verb(FIXTURE, 'B', '1:2'))
    assert drawing.sheet.scale_ratio == 0.5
    assert drawing.views[0].effective_scale == 0.5


def test_the_title_block_scale_is_the_drawn_scale_after_the_sheet_verb():
    for scale in ('1:2', '1:10', '2:1', '1:1'):
        drawing = build(_sheet_verb(FIXTURE, 'C', scale))
        assert _inheriting(drawing)
        for view in _inheriting(drawing):
            assert view.effective_scale == drawing.sheet.scale_ratio


def test_a_view_with_its_own_scale_keeps_it():
    text = FIXTURE.replace(
        "pos=(180.0, 150.0))", "pos=(180.0, 150.0), scale='1:4')")
    drawing = build(_sheet_verb(text, 'B', '1:2'))
    view = drawing.views[0]
    assert view.effective_scale == 0.25
    assert view._sheet_scale == 0.5
    assert view._sheet is drawing.sheet


def test_a_title_block_only_replace_keeps_the_scale():
    text = FIXTURE + (
        "from dataclasses import replace as _replace\n"
        "d.sheet = _replace(d.sheet, title_block_slot_overrides={'title': 'X'})\n")
    drawing = build(text)
    assert drawing.views[0].effective_scale == 1.0
    assert drawing.views[0]._sheet is drawing.sheet


def test_replacing_the_sheet_calls_the_view_hook(monkeypatch):
    seen = []
    monkeypatch.setattr(
        OrthographicView, '_on_sheet_scale',
        lambda self: seen.append(self.effective_scale))
    drawing = build(FIXTURE)
    seen.clear()
    drawing.sheet = Sheet.B(scale='1:5')
    assert seen == [0.2]


def test_a_continuation_sheet_restamps_only_its_own_views():
    drawing = build(FIXTURE)
    first = drawing.views[0]
    second = drawing.add_sheet()
    other = second.view(OrthographicView(
        part=first.part, projection='top', pos=(100.0, 100.0)))
    second.sheet = replace(second.sheet, scale='1:5')
    assert other.effective_scale == 0.2
    assert first.effective_scale == 1.0
    drawing.sheet = replace(drawing.sheet, scale='1:2')
    assert first.effective_scale == 0.5
    assert other.effective_scale == 0.2


def test_a_new_drawing_stamps_nothing_until_a_view_is_attached():
    drawing = Drawing(sheet=Sheet.B(scale='1:3'))
    drawing.sheet = Sheet.B(scale='1:4')
    assert drawing.views == []
