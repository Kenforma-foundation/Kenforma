"""
tests/test_ui_shell_place.py
===========================
The Place-shell payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ShellPlacement``;
``shell_emit`` turns it into a ``part.shell`` insertion. What
is here is the record and its refusals — a named face is the
opening, and a zero thickness is not a shell.
"""

from __future__ import annotations

import pytest

from kenforma.ui.shell_place import ShellPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ShellPlacement(face='Box.top', thickness=2.0)
        assert got.face == 'Box.top'
        assert got.thickness == pytest.approx(2.0)


class TestTheOpeningsAndOverrides:

    def test_a_closed_hollow_has_no_opening(self):
        got = ShellPlacement(thickness=2.0)
        assert got.face == ''
        assert got.openings == ()
        assert got.face_thickness == ()

    def test_face_seeds_the_openings_list(self):
        got = ShellPlacement(face='Box.top', thickness=2.0)
        assert got.openings == ('Box.top',)

    def test_overrides_keep_positive_rows(self):
        got = ShellPlacement(
            face='Box.top', thickness=1.0,
            face_thickness=(('Box.bottom', 3.0), ('Box.side_0', 2.0)))
        assert got.face_thickness == (('Box.bottom', 3.0), ('Box.side_0', 2.0))

    def test_overrides_keep_each_row_unit(self):
        got = ShellPlacement(
            face='Box.top', thickness=2.0,
            face_thickness=(('Box.bottom', 0.125, 'inch'),))
        assert got.face_thickness == (('Box.bottom', 0.125, 'inch'),)


class TestRefusals:

    def test_zero_thickness_is_refused(self):
        with pytest.raises(ValueError, match='positive'):
            ShellPlacement(face='Box.top', thickness=0.0)

    def test_a_negative_thickness_is_refused(self):
        with pytest.raises(ValueError, match='positive'):
            ShellPlacement(face='Box.top', thickness=-1.0)
