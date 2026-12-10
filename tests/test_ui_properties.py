"""
What Properties says — cloud tier, no Qt.

``kenforma.ui.properties`` builds the rows; the dialog only renders
them. That split is #361 written down as a shape: the Ctrl+? sheet spent
four merges telling users the app made automatic git commits, and
nothing caught it because the only test on that dialog asserted that it
**built**. A dialog whose content is a pure function has its content
asserted, and this file is that assertion.

What the row is for
-------------------
It answers the question the rest of the UI keeps deferring. A face that
refuses a mate, or a section that comes back "not a flat face this can
cut along", is refusing for a reason the kernel already computed and
stored — ``FaceRow.kind``, ``.status``, ``.kind_reason``. Until now that
reasoning surfaced only in a panel tooltip. So the tests below care most
that those three reach the user, and that the module never writes an
explanation of its own where the kernel supplied one.
"""

from __future__ import annotations

from kenforma.ui.properties import (
    as_text, edge_properties, face_properties, instance_properties,
)


class Row:
    """A ``FaceRow``, as much of one as this module reads."""

    def __init__(self, identifier='Plate.top', alias='', kind='planar',
                 feature='Extrude1', status='active', kind_reason=''):
        self.identifier = identifier
        self.alias = alias
        self.kind = kind
        self.feature = feature
        self.status = status
        self.kind_reason = kind_reason


class Instance:
    def __init__(self, name='arm', transparency=1.0, source_path=None,
                 part=None):
        self.name = name
        self.transparency = transparency
        self.source_path = source_path
        self.part = part


class Part:
    def __init__(self, name='Bracket'):
        self.name = name


def value(rows, label):
    return next((v for k, v in rows if k == label), None)


def labels(rows):
    return [k for k, _ in rows]


class TestAFace:

    def test_it_leads_with_the_identifier(self):
        """The thing a user pastes into a .kendraw."""
        rows = face_properties('Plate.top', Row())
        assert rows[0] == ('Face', 'Plate.top')

    def test_the_surface_kind_is_there(self):
        assert value(face_properties('Plate.top', Row()), 'Surface') == 'planar'

    def test_and_the_feature_that_made_it(self):
        assert value(face_properties('Plate.top', Row()),
                     'Created by') == 'Extrude1'

    def test_an_alias_shows_when_set(self):
        rows = face_properties('Plate.top', Row(alias='mounting face'))
        assert value(rows, 'Alias') == 'mounting face'

    def test_and_is_left_out_when_not(self):
        """An empty row is a question the reader has to answer."""
        assert 'Alias' not in labels(face_properties('Plate.top', Row()))

    def test_the_instance_and_part_when_known(self):
        rows = face_properties('Boss.top', Row(),
                               instance_name='arm', part_name='Bracket')
        assert value(rows, 'Instance') == 'arm'
        assert value(rows, 'Part') == 'Bracket'


class TestTheStatusIsExplained:
    """The kernel's vocabulary is accurate and says nothing about
    consequences, which is what someone opening this after a refusal
    needs."""

    def test_removed_says_what_it_means_for_a_mate(self):
        rows = face_properties('Plate.top', Row(status='removed'))
        assert 'would not build' in value(rows, 'Status')

    def test_interior_says_it_is_not_on_the_surface(self):
        rows = face_properties('Plate.top', Row(status='interior'))
        assert 'inside the solid' in value(rows, 'Status')

    def test_active_says_so_plainly(self):
        rows = face_properties('Plate.top', Row(status='active'))
        assert 'finished shape' in value(rows, 'Status')

    def test_an_unknown_status_is_passed_through_unchanged(self):
        """A level this version does not know is still worth showing;
        inventing a meaning for it would be worse than repeating it."""
        rows = face_properties('Plate.top', Row(status='quantum'))
        assert value(rows, 'Status') == 'quantum'


class TestAnUnpredictedSurface:

    def test_the_kernels_own_reason_is_shown(self):
        """Never this module's words. The kernel computed the reason and
        it is the useful half of the answer."""
        rows = face_properties('Blend.side',
                               Row(kind='—', kind_reason='swept profile'))
        assert value(rows, 'Surface') == 'swept profile'

    def test_with_no_reason_it_says_so_rather_than_nothing(self):
        rows = face_properties('Blend.side', Row(kind='—', kind_reason=''))
        assert value(rows, 'Surface') == 'not predicted'

    def test_an_empty_kind_is_treated_the_same_as_a_dash(self):
        rows = face_properties('Blend.side', Row(kind='', kind_reason='why'))
        assert value(rows, 'Surface') == 'why'


class TestAFaceWithNoRow:
    """The ordinary case for an assembly whose panel is listing a
    different part. Not an error."""

    def test_the_identifier_still_shows(self):
        rows = face_properties('Boss.top', None, instance_name='arm')
        assert rows[0] == ('Face', 'Boss.top')
        assert value(rows, 'Instance') == 'arm'

    def test_and_it_says_why_the_rest_is_missing(self):
        """Blank fields would leave the reader to guess whether the face
        has no surface kind or whether nothing looked."""
        rows = face_properties('Boss.top', None)
        assert 'Named faces panel' in value(rows, 'Details')

    def test_it_does_not_invent_a_status(self):
        assert 'Status' not in labels(face_properties('Boss.top', None))


class TestAnEdge:

    def test_it_leads_with_the_identifier(self):
        rows = edge_properties('Plate.top.edge_0')
        assert rows[0] == ('Edge', 'Plate.top.edge_0')

    def test_it_splits_the_parent_face_from_the_spelling(self):
        """Not a topology walk — the identifier already names the face."""
        rows = edge_properties('Handle.side_0.edge_2')
        assert ('Face', 'Handle.side_0') in rows
        assert ('Index', '2') in rows

    def test_the_instance_and_part_when_known(self):
        rows = edge_properties('Boss.top.edge_1',
                               instance_name='arm', part_name='Bracket')
        assert ('Instance', 'arm') in rows
        assert ('Part', 'Bracket') in rows

    def test_a_bare_name_still_shows(self):
        rows = edge_properties('not-an-edge')
        assert rows[0] == ('Edge', 'not-an-edge')
        assert 'Face' not in [k for k, _ in rows]


class TestAnInstance:

    def test_it_names_the_instance_and_its_part(self):
        rows = instance_properties(Instance(part=Part('Bracket')))
        assert rows[0] == ('Instance', 'arm')
        assert value(rows, 'Part') == 'Bracket'

    def test_the_file_it_came_from(self):
        rows = instance_properties(Instance(source_path='/parts/arm.kenforma'))
        assert 'arm.kenforma' in value(rows, 'File')

    def test_no_file_row_when_there_is_no_path(self):
        assert 'File' not in labels(instance_properties(Instance()))

    def test_opaque_says_opaque(self):
        assert value(instance_properties(Instance()), 'Appearance') == 'opaque'

    def test_visibility_says_shown_until_hidden(self):
        assert value(instance_properties(Instance()), 'Visibility') == 'shown'
        hidden = Instance()
        hidden.hidden = True
        assert value(instance_properties(hidden), 'Visibility') == 'hidden'

    def test_and_transparent_carries_the_number(self):
        rows = instance_properties(Instance(transparency=0.4))
        assert 'transparent' in value(rows, 'Appearance')
        assert '0.4' in value(rows, 'Appearance')

    def test_an_explicit_name_wins(self):
        """The window knows the name it looked the instance up by; the
        object's own may be missing."""
        rows = instance_properties(Instance(name=''), name='left_arm')
        assert rows[0] == ('Instance', 'left_arm')


class TestAsText:

    def test_the_values_line_up(self):
        """A properties view exists to be compared with another one."""
        text = as_text([('Face', 'Plate.top'), ('Surface', 'planar')])
        first, second = text.splitlines()
        assert first.index('Plate.top') == second.index('planar')

    def test_every_row_is_a_line(self):
        text = as_text([('a', '1'), ('b', '2'), ('c', '3')])
        assert len(text.splitlines()) == 3

    def test_nothing_is_an_empty_string(self):
        assert as_text([]) == ''
