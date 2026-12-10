"""
tests/test_ui_rounding_emit.py
==============================
Writing ``part.fillet`` / ``part.chamfer`` into the .kenforma source.

The viewport is an editor for the file, so the test of Place fillet
is what the file says afterwards. Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast
from types import SimpleNamespace

from kenforma.ui.picking import Refusal
from kenforma.ui.rounding_emit import apply_placement, call_text
from kenforma.ui.rounding_place import RoundingPlacement
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(kind='fillet', edge='Box.top.edge_0', magnitude=2.0)
    defaults.update(kwargs)
    return RoundingPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_part_fillet_on_the_edge(self):
        got = _edit()
        assert "part.fillet('Box.top.edge_0', radius=2.0 * mm, tangent_chain=True)" in got.text
        assert 'Placed fillet 2.0 mm on Box.top.edge_0' in got.summary

    def test_a_two_radius_place_writes_the_pair_without_tangent_chain(self):
        got = _edit(placement=_place(magnitude=1.0, radius_end=3.0))
        assert (
            "part.fillet('Box.top.edge_0', "
            "radius=(1.0 * mm, 3.0 * mm))"
        ) in got.text
        assert 'tangent_chain' not in got.text.split('part.fillet(')[1]

    def test_it_writes_part_fillet_on_the_face(self):
        """Whole-face — every edge of Box.top. The leftover after #802."""
        got = _edit(placement=_place(edge='Box.top', magnitude=2.0))
        assert "part.fillet('Box.top', radius=2.0 * mm, tangent_chain=True)" in got.text
        assert 'Placed fillet 2.0 mm on Box.top' in got.summary
        assert 'edge_' not in got.text.split('part.fillet(')[1].split(')')[0]

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index('part.fillet(')

    def test_a_chamfer_writes_distance(self):
        got = _edit(placement=_place(kind='chamfer', magnitude=0.5))
        assert "part.chamfer('Box.top.edge_0', distance=0.5 * mm)" in got.text
        assert 'Placed chamfer 0.5 mm' in got.summary

    def test_a_second_fillet_follows_the_first(self):
        first = _edit()
        second = _edit(first.text, _place(edge='Box.top.edge_2', magnitude=1.0))
        assert second.text.count('part.fillet(') == 2
        assert second.text.index('edge_0') < second.text.index('edge_2')

    def test_an_inch_file_writes_inch(self):
        source = PART.replace('mm', 'inch')
        got = _edit(source, _place(magnitude=0.0625))
        assert 'radius=0.0625 * inch' in got.text

    def test_a_bare_part_still_gets_the_call(self):
        got = _edit(EMPTY, _place())
        assert 'part.fillet(' in got.text
        assert got.text.index('part = Part') < got.text.index('part.fillet(')

    def test_it_does_not_pin_name(self):
        """The kernel auto-names Fillet1; Edit Feature pins later."""
        got = _edit()
        assert 'name=' not in got.text.split('part.fillet(')[1]


class TestTheCallText:

    def test_fillet_uses_radius(self):
        assert call_text('part', _place(), 'mm') == (
            "part.fillet('Box.top.edge_0', radius=2.0 * mm, tangent_chain=True)")

    def test_call_text_does_not_write_a_non_positive_end_as_a_pair(self):
        """QA A2 #4: ``float(end) > 0.0`` in ``call_text``.

        ``RoundingPlacement`` already refuses 0 and −3 (and that
        refusal was on main). The surviving writer line is the
        two-radius guard: without it, a bypass payload writes
        ``radius=(1.0 * mm, 0.0 * mm)``.
        """
        for end in (0.0, -3.0):
            placement = SimpleNamespace(
                kind='fillet',
                edge='Box.top.edge_0',
                magnitude=1.0,
                radius_end=end,
                tangent_chain=True,
                name='VarRail',
                sets=(),
                distance2=None,
                angle=None,
                flip=False,
            )
            text = call_text('part', placement, 'mm')
            assert 'radius=(' not in text
            assert text == (
                "part.fillet('Box.top.edge_0', radius=1.0 * mm, "
                "tangent_chain=True, name='VarRail')"
            )

    def test_chamfer_uses_distance(self):
        assert call_text('body', _place(kind='chamfer', magnitude=1.0),
                         'mm') == (
            "body.chamfer('Box.top.edge_0', distance=1.0 * mm)")


class TestRefusals:

    def test_no_part(self):
        got = apply_placement('x = 1\n', _place())
        assert isinstance(got, Refusal)
        assert 'no Part' in str(got)

    def test_unparseable(self):
        got = apply_placement('part = Part(\n', _place())
        assert isinstance(got, Refusal)

    def test_none_placement(self):
        got = apply_placement(PART, None)
        assert isinstance(got, Refusal)
        assert 'No face or edge' in str(got)

    def test_a_chamfer_on_a_face_writes_distance(self):
        got = _edit(placement=_place(
            kind='chamfer', edge='Box.top', magnitude=0.5))
        assert "part.chamfer('Box.top', distance=0.5 * mm)" in got.text
