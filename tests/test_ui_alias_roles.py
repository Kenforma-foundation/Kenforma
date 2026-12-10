"""
tests/test_ui_alias_roles.py
============================
Geometry-based unique role names for Name-this-face. Cloud tier, no Qt.

16a: a picked face gets SolidWorks-style role chips (``top``,
``bore``, ``side_N``) that are free of aliases already used on
another face. Ambiguous geometry falls back to CamelCase.
"""

from __future__ import annotations

import pytest

from kenforma.ui.alias_place import (
    DUPLICATE_ALIAS, AliasPlacement, duplicate_alias_message, suggest_alias,
)
from kenforma.ui.alias_roles import (
    default_alias, identifier_role, role_from_geometry, suggest_role_aliases,
    taken_face_names, taken_face_owners, unique_role, written_aliases,
)


class TestIdentifierRole:

    def test_box_top(self):
        assert identifier_role('Box.top') == 'top'

    def test_side_index(self):
        assert identifier_role('Pad.side_2') == 'side_2'

    def test_empty(self):
        assert identifier_role('') == ''


class TestRoleFromGeometry:

    def test_top_suffix(self):
        assert role_from_geometry('Box.top') == 'top'

    def test_bottom_suffix(self):
        assert role_from_geometry('Box.bottom') == 'bottom'

    def test_side_suffix(self):
        assert role_from_geometry('Pad.side_0') == 'side_0'

    def test_wall_is_bore(self):
        assert role_from_geometry('Hole.wall') == 'bore'

    def test_bore_suffix(self):
        assert role_from_geometry('Tap.bore') == 'bore'

    def test_indexed_wall_on_a_polygon_is_side(self):
        assert role_from_geometry('Cut.wall_3') == 'side_3'

    def test_indexed_wall_on_a_cylinder_is_bore(self):
        assert role_from_geometry('Cut.wall_0', kind='cylindrical') == 'bore'

    def test_cylinder_kind_without_a_suffix_is_bore(self):
        assert role_from_geometry('Mystery', kind='cylinder') == 'bore'

    def test_planar_plus_z_is_top(self):
        assert role_from_geometry(
            'Mystery', kind='planar', normal=(0.0, 0.0, 1.0)) == 'top'

    def test_planar_without_a_normal_is_ambiguous(self):
        assert role_from_geometry('Mystery', kind='planar') == ''

    def test_fillet_is_ambiguous(self):
        assert role_from_geometry('Boss.top.side_0.fillet') == ''


class TestUniqueRole:

    def test_free_role_stays(self):
        assert unique_role('top', ()) == 'top'

    def test_taken_top_becomes_top_two(self):
        assert unique_role('top', ('top',)) == 'top_2'

    def test_taken_side_walks_the_index(self):
        assert unique_role('side_0', ('side_0', 'side_1')) == 'side_2'

    def test_taken_bore_becomes_bore_two(self):
        assert unique_role('bore', ('bore', 'top')) == 'bore_2'

    def test_empty_stays_empty(self):
        assert unique_role('', ('top',)) == ''


class TestSuggestRoleAliases:

    def test_box_top_is_top(self):
        assert suggest_role_aliases('Box.top') == ('top',)

    def test_taken_top_is_unique(self):
        assert suggest_role_aliases('Lid.top', taken=('top',)) == ('top_2',)

    def test_hole_wall_is_bore(self):
        assert suggest_role_aliases('Hole.wall') == ('bore',)

    def test_side_when_that_index_is_taken(self):
        assert suggest_role_aliases(
            'Pad.side_0', taken=('side_0',)) == ('side_1',)

    def test_ambiguous_geometry_is_empty(self):
        assert suggest_role_aliases('Boss.top.side_0.fillet') == ()


class TestDefaultAlias:

    def test_clear_geometry_is_the_role(self):
        assert default_alias('Box.top') == 'top'

    def test_ambiguous_geometry_is_camel_case(self):
        assert default_alias('Mystery.fillet') == suggest_alias(
            'Mystery.fillet')

    def test_taken_role_is_the_unique_sibling(self):
        assert default_alias('Box.top', taken=('top',)) == 'top_2'


class TestTakenFaceNames:

    def test_rows_skip_the_face_being_named(self):
        rows = (
            type('R', (), {'identifier': 'Box.top', 'alias': 'seat'})(),
            type('R', (), {'identifier': 'Box.bottom', 'alias': 'top'})(),
        )
        assert taken_face_names('Box.top', rows=rows) == ('top',)

    def test_source_rename_face_counts(self):
        source = (
            "from kenforma.part import Part\n"
            "part = Part(name='box')\n"
            "part.rename_face('Box.top', 'top')\n"
        )
        assert written_aliases(source) == ('top',)
        assert taken_face_names('Box.bottom', source=source) == ('top',)
        assert taken_face_names('Box.top', source=source) == ()
        assert taken_face_owners('Box.bottom', source=source) == {
            'top': 'Box.top'}
        assert taken_face_owners('Box.top', source=source) == {}

    def test_row_owners_name_the_face(self):
        rows = (
            type('R', (), {'identifier': 'Box.top', 'alias': 'seat'})(),
            type('R', (), {'identifier': 'Box.bottom', 'alias': 'top'})(),
        )
        assert taken_face_owners('Box.top', rows=rows) == {
            'top': 'Box.bottom'}


class TestDuplicateRefuse:

    def test_placement_refuses_a_taken_role(self):
        with pytest.raises(ValueError) as caught:
            AliasPlacement(
                face='Box.bottom', alias='top',
                taken={'top': 'Box.top'})
        assert str(caught.value) == DUPLICATE_ALIAS.format(
            alias='top', owner='Box.top')
        assert str(caught.value) == duplicate_alias_message('top', 'Box.top')
