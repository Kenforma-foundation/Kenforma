"""
tests/test_ui_rounding_place.py
===============================
The Place-fillet / Place-chamfer payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``RoundingPlacement``;
``rounding_emit`` turns it into a ``part.fillet`` / ``part.chamfer``
insertion. What is here is the record and its refusals — a face
handle is the whole-face form, a named edge is the #802 form,
and a zero radius is not a fillet.
"""

from __future__ import annotations

import math

import pytest

from kenforma.ui.rounding_place import ROUNDING_KINDS, RoundingPlacement


class TestTheRecord:

    def test_it_keeps_a_named_edge(self):
        got = RoundingPlacement(
            kind='fillet', edge='Box.top.edge_0', magnitude=2.0)
        assert got.kind == 'fillet'
        assert got.edge == 'Box.top.edge_0'
        assert got.magnitude == pytest.approx(2.0)
        assert got.is_edge
        assert not got.is_whole_face

    def test_a_face_is_the_whole_face_form(self):
        """#802 refused a face handle. The leftover is that call."""
        got = RoundingPlacement(
            kind='fillet', edge='Box.top', magnitude=2.0)
        assert got.edge == 'Box.top'
        assert got.is_whole_face
        assert not got.is_edge

    def test_chamfer_is_the_other_kind(self):
        got = RoundingPlacement(
            kind='chamfer', edge='Box.top.edge_2', magnitude=0.5)
        assert got.kind == 'chamfer'

    def test_kinds_are_the_two_the_kernel_builds(self):
        assert ROUNDING_KINDS == ('fillet', 'chamfer')


class TestRefusals:

    def test_empty_is_not_a_selector(self):
        with pytest.raises(ValueError, match='named face'):
            RoundingPlacement(kind='fillet', edge='', magnitude=2.0)

    def test_zero_magnitude_is_refused(self):
        with pytest.raises(ValueError, match='positive'):
            RoundingPlacement(
                kind='fillet', edge='Box.top.edge_0', magnitude=0.0)

    def test_a_negative_magnitude_is_refused(self):
        with pytest.raises(ValueError, match='positive'):
            RoundingPlacement(
                kind='chamfer', edge='Box.top.edge_0', magnitude=-1.0)

    def test_an_unknown_kind_is_refused(self):
        with pytest.raises(ValueError, match='rounding kind'):
            RoundingPlacement(
                kind='blend', edge='Box.top.edge_0', magnitude=1.0)

    def test_a_non_positive_end_radius_is_refused(self):
        with pytest.raises(ValueError, match='end radius'):
            RoundingPlacement(
                kind='fillet', edge='Box.top.edge_0',
                magnitude=1.0, radius_end=0.0)

    def test_zero_and_negative_end_radii_refuse_with_the_pinned_message(self):
        """QA A2 #4: 0 and negative both refuse; the sentence is pinned."""
        message = 'Fillet end radius needs a positive magnitude.'
        for end in (0.0, -3.0):
            with pytest.raises(ValueError) as caught:
                RoundingPlacement(
                    kind='fillet', edge='Box.top.edge_0',
                    magnitude=1.0, radius_end=end)
            assert str(caught.value) == message

    def test_nan_and_inf_radii_refuse_with_the_pinned_messages(self):
        """Kernel #3020 N1: NaN and inf are not positive magnitudes."""
        start = 'Fillet / chamfer needs a positive magnitude.'
        end = 'Fillet end radius needs a positive magnitude.'
        for bad in (math.nan, math.inf, -math.inf):
            with pytest.raises(ValueError) as caught:
                RoundingPlacement(
                    kind='fillet', edge='Box.top.edge_0', magnitude=bad)
            assert str(caught.value) == start
            with pytest.raises(ValueError) as caught:
                RoundingPlacement(
                    kind='fillet', edge='Box.top.edge_0',
                    magnitude=1.0, radius_end=bad)
            assert str(caught.value) == end
