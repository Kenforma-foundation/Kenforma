"""
tests/test_ui_alias_place.py
============================
The Name-this-face payload. Cloud tier, no Qt.

The dialog (or a test) fills an ``AliasPlacement``;
``alias_emit`` turns it into a ``part.rename_face`` insertion.
What is here is the record and its refusals — a named face is
required, and the alias is a legal user name.
"""

from __future__ import annotations

import pytest

from kenforma.ui.alias_place import (
    DUPLICATE_ALIAS, AliasPlacement, duplicate_alias_message,
    normalize_alias, suggest_alias,
)


class TestTheRecord:

    def test_it_keeps_a_named_face_and_alias(self):
        got = AliasPlacement(face='Boss.top', alias='mounting_face')
        assert got.face == 'Boss.top'
        assert got.alias == 'mounting_face'

    def test_it_defaults_to_the_camel_case_handle(self):
        got = AliasPlacement(face='Box.top')
        assert got.alias == 'BoxTop'

    def test_it_strips_whitespace(self):
        got = AliasPlacement(face='  Box.top  ', alias='  seat  ')
        assert got.face == 'Box.top'
        assert got.alias == 'seat'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AliasPlacement(face='', alias='seat')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AliasPlacement(face='   ')

    def test_empty_alias_without_a_suggestable_face(self):
        with pytest.raises(ValueError, match='alias'):
            AliasPlacement(face='1bad.top', alias='')

    def test_a_dot_is_not_an_alias(self):
        with pytest.raises(ValueError, match='underscore'):
            AliasPlacement(face='Box.top', alias='Box.top')

    def test_a_reserved_identifier_is_not_an_alias(self):
        with pytest.raises(ValueError, match='reserved'):
            AliasPlacement(face='Box.top', alias='extrude_0.top')

    def test_a_duplicate_alias_refuses_with_a_stable_string(self):
        with pytest.raises(ValueError, match=r"already written") as caught:
            AliasPlacement(
                face='Box.bottom', alias='top',
                taken={'top': 'Box.top'})
        assert str(caught.value) == DUPLICATE_ALIAS.format(
            alias='top', owner='Box.top')
        assert str(caught.value) == duplicate_alias_message('top', 'Box.top')
        assert 'clear that rename_face first' in str(caught.value)

    def test_a_name_list_still_refuses_with_the_same_string(self):
        with pytest.raises(ValueError) as caught:
            AliasPlacement(face='Box.bottom', alias='top', taken=('top',))
        assert str(caught.value) == duplicate_alias_message('top')

    def test_a_face_may_keep_its_own_alias(self):
        got = AliasPlacement(
            face='Box.top', alias='top', taken=('seat', 'bore'))
        assert got.alias == 'top'


class TestSuggest:

    def test_box_top_is_box_top(self):
        assert suggest_alias('Box.top') == 'BoxTop'

    def test_boss_one_top(self):
        assert suggest_alias('Boss1.top') == 'Boss1Top'

    def test_empty_stays_empty(self):
        assert suggest_alias('') == ''


class TestNormalize:

    def test_legal(self):
        assert normalize_alias('WingRoot') == 'WingRoot'

    def test_leading_digit(self):
        with pytest.raises(ValueError, match='letter'):
            normalize_alias('1bad')

    def test_taken_is_the_duplicate_sentence(self):
        with pytest.raises(ValueError) as caught:
            normalize_alias(
                'bore', taken={'bore': 'Hole.wall', 'top': 'Box.top'})
        assert str(caught.value) == DUPLICATE_ALIAS.format(
            alias='bore', owner='Hole.wall')
        assert str(caught.value) == duplicate_alias_message(
            'bore', 'Hole.wall')
