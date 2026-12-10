"""
tests/test_vent_refusal_history_pins.py
=======================================
#4203 Kernel review K2/K7 follow-up pins (test-only). ``Part.vent``
refusals must put back the whole history, not only the undo stack:
a non-empty redo stack and both label lists. The collinear refusal
text is pinned as a literal so a wording drift is seen, and a
zero-length (duplicate) vertex and the build-side catch keep the
named collinear message.
"""

from __future__ import annotations

import pytest

import kenforma.geometry.vent as vent_mod
from kenforma.geometry.vent import CollinearVertex, _inset_polygon
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

_COLLINEAR_C = (
    "'C': vent outline has a collinear or zero-length vertex, "
    "so the frame cannot be inset."
)


def _plate():
    part = Part(
        name='plate',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='pad')
    def pad(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ], name='pad_outline')
        return sk

    part.extrude(pad, depth=8 * mm, name='Pad')
    return part


def _outline(part, name, points):
    plane = part.offset_plane(part.XY_plane, offset=8 * mm)

    @part.sketch(plane, name=name)
    def outline(sk):
        sk.polyline([(x * mm, y * mm) for x, y in points],
                    name=f'{name}_outline')
        return sk
    return outline


_SQUARE = [(5.0, 5.0), (35.0, 5.0), (35.0, 35.0), (5.0, 35.0)]
_OFF_FACE = [(50.0, 50.0), (70.0, 50.0), (70.0, 70.0), (50.0, 70.0)]


def _add_pin(part, tag, x0):
    """One labelled undo entry: a 1 mm pin sketch and cut under a group."""
    with part.undo_group(f'add {tag}'):
        @part.sketch(part.XY_plane, name=f'pin_{tag}')
        def pin(sk):
            sk.polyline([
                (x0 * mm, 0 * mm), ((x0 + 1) * mm, 0 * mm),
                ((x0 + 1) * mm, 1 * mm), (x0 * mm, 1 * mm),
            ], name=f'pin_{tag}_outline')
            return sk

        part.extrude(pin, depth=-1 * mm, name=f'Pin{tag}')


def _labelled_history(part):
    """Two labelled entries, then undo: one on undo, one on redo."""
    _add_pin(part, 'A', 2.0)
    _add_pin(part, 'B', 5.0)
    assert part.undo() is True
    assert part.redo_history == ('add B',)
    assert part.undo_history[-1] == 'add A'


class TestVentRefusalHistory:

    def test_lazy_sketch_refusal_restores_redo_stack_and_both_label_lists(self):
        # K2 N9/N11 + K7: the lazy sketch pushes a snapshot (clearing
        # redo) before the off-face refusal; every list must come back.
        part = _plate()
        _labelled_history(part)
        undo_before = list(part._undo_stack)
        redo_before = list(part._redo_stack)
        undo_labels = part.undo_history
        redo_labels = part.redo_history
        outline = _outline(part, 'late', _OFF_FACE)
        with pytest.raises(ValueError):
            part.vent(outline, 2 * mm, 1, 1, 8 * mm, name='Nope')
        assert part.undo_history == undo_labels
        assert part.redo_history == redo_labels
        assert len(part._undo_stack) == len(undo_before)
        assert all(a is b for a, b in zip(part._undo_stack, undo_before))
        assert len(part._redo_stack) == len(redo_before)
        assert all(a is b for a, b in zip(part._redo_stack, redo_before))

    def test_redo_after_a_refusal_replays_the_labelled_entry(self):
        part = _plate()
        _labelled_history(part)
        outline = _outline(part, 'late', _OFF_FACE)
        with pytest.raises(ValueError):
            part.vent(outline, 2 * mm, 1, 1, 8 * mm, name='Nope')
        assert part.redo() is True
        assert part.undo_history[-1] == 'add B'
        assert part.redo_history == ()


class TestVentCollinearMessage:

    def test_collinear_midpoint_message_is_the_literal_text(self):
        # K2 N7: the existing pin formats the constant, so a wording
        # change is invisible to it.
        part = _plate()
        outline = _outline(part, 'mid', [
            (5.0, 5.0), (20.0, 5.0), (35.0, 5.0), (35.0, 35.0), (5.0, 35.0),
        ])
        outline()
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 0, 0, 8 * mm, name='C')
        assert str(caught.value) == _COLLINEAR_C

    def test_duplicate_vertex_is_refused_with_the_collinear_message(self):
        # K2 N1: a zero-length edge must not fall back to the
        # "boundary fills the sketch" message.
        part = _plate()
        outline = _outline(part, 'dup', [
            (5.0, 5.0), (35.0, 5.0), (35.0, 5.0), (35.0, 35.0), (5.0, 35.0),
        ])
        outline()
        with pytest.raises(ValueError) as caught:
            part.vent(outline, 2 * mm, 0, 0, 8 * mm, name='C')
        assert str(caught.value) == _COLLINEAR_C

    def test_inset_polygon_raises_on_a_zero_length_edge(self):
        pts = [(0.0, 0.0), (0.02, 0.0), (0.02, 0.0), (0.02, 0.02), (0.0, 0.02)]
        with pytest.raises(CollinearVertex):
            _inset_polygon(pts, 0.002)

    @pytest.mark.occ
    def test_build_side_collinear_is_a_named_build_error(self, monkeypatch):
        # K2 N3/N4: the evaluator path keeps its own CollinearVertex
        # catch; a bare CollinearVertex must not escape the build.
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export._step.errors import FeatureBuildError
        from kenforma.export.step import FeatureEvaluator

        part = _plate()
        outline = _outline(part, 'sq', _SQUARE)
        part.vent(outline, 2 * mm, 0, 0, 8 * mm, name='C')

        def _collinear(*_args, **_kwargs):
            raise CollinearVertex()

        monkeypatch.setattr(vent_mod, 'inset_profile', _collinear)
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert str(caught.value) == _COLLINEAR_C
