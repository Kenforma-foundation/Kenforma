"""UI: Close Sketch to Model writes ``sk.close_to_model``."""

from __future__ import annotations

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_close_to_model import (
    ACTION_TEXT, MSG_EMPTY_SELECTION, MSG_NEEDS_PART, MSG_NO_SKETCH_PLANE,
    STATUS_CLOSE, STATUS_CLOSED, WINDOW_TITLE, commit_close_to_model,
)
from kenforma.ui.sketch_draw import (
    SKETCH_TOOLS, TOOL_CLOSE_TO_MODEL, SketchDrawSession,
)
from kenforma.ui.sketch_on_plane import place_on_standard


SRC = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''


class TestLiterals:
    def test_menu_and_status_strings(self):
        assert ACTION_TEXT == 'Close Sketch to &Model'
        assert WINDOW_TITLE == 'Close Sketch to Model'
        assert STATUS_CLOSE == (
            'Close Sketch to Model: select model edges or a face, then '
            'Enter. Esc leaves the tool.')
        assert STATUS_CLOSED == 'Closed sketch to model.'
        assert MSG_EMPTY_SELECTION == (
            'Select a model edge, a face (its outer loop), or a loop first.')
        assert MSG_NO_SKETCH_PLANE == (
            'Close Sketch to Model needs an open sketch on a planar face or '
            'reference plane.')
        assert MSG_NEEDS_PART == 'Close Sketch to Model needs the built part.'


class TestTool:
    def test_registered(self):
        assert TOOL_CLOSE_TO_MODEL == 'close_to_model'
        assert TOOL_CLOSE_TO_MODEL in SKETCH_TOOLS

    def test_session_does_not_draw(self):
        session = SketchDrawSession(tool=TOOL_CLOSE_TO_MODEL)
        assert session.press((0.0, 0.0), (10.0, 10.0)) is None
        assert session.release((0.01, 0.0), (40.0, 10.0)) is None
        assert session.pending is False


class TestWriter:
    def test_writes_close_to_model_call(self):
        part = object()
        got = commit_close_to_model(
            SRC, place_on_standard('xy'),
            ['Pad.top.edge_3'],
            part=part,
        )
        assert not isinstance(got, Refusal), got
        assert "sk.close_to_model(['Pad.top.edge_3'])" in got.text

    def test_empty_selection_is_refused(self):
        got = commit_close_to_model(
            SRC, place_on_standard('xy'), [], part=object())
        assert isinstance(got, Refusal)
        assert got.message == MSG_EMPTY_SELECTION

    def test_missing_part_is_refused(self):
        got = commit_close_to_model(
            SRC, place_on_standard('xy'), ['Pad.top.edge_0'])
        assert isinstance(got, Refusal)
        assert got.message == MSG_NEEDS_PART
