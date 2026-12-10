"""
tests/test_pattern_instance_edge.py
===================================
``part.pattern('P').instance(i).edge('wall.edge_0')`` — the edge half
of the typed pattern-instance accessor.

``.face(role)`` already papers over instance 0 keeping the patterned
feature's own names. The edge identifier is that name plus
``.edge_<N>``, so a caller looping instances who assembled the string
by hand needed the same special case, one suffix down. This file
asserts the addressing, not the B-rep: that lives in
``tests/test_pattern_instance_occ_edge.py``.

**Not a second lookup.** ``.edge`` resolves the face the same way
``.face`` does and then names ``edge_<N>`` on it. A skipped instance
still says it was skipped. A role with no ``.edge_<N>`` is a
``ValueError`` — that is a face role, and guessing which of a
cylinder's edges was meant is the failure this exists to not have.

Pure Python for the addressing. Edge enumeration needs OpenCASCADE
and is not this file's job; without it ``.edge`` still returns a
``NamedEdge`` handle so the identifier is available, and
``.occ_edge`` / ``.frame`` return ``None``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner

sys.path.insert(0, str(Path(__file__).parent))
from test_pattern_2d_names_every_instance import plate   # noqa: E402
from test_pattern_instance_accessor import ring          # noqa: E402


REPO_ROOT = Path(__file__).parent.parent
EXAMPLES = REPO_ROOT / 'examples'


@pytest.fixture(scope='module')
def bracket():
    return KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part


class TestInstanceZeroIsNotSpecialToACaller:
    """The same asymmetry ``.face`` papers over, one suffix down."""

    def test_instance_zero_keeps_the_seed_identifier(self):
        edge = plate(count=3, count_2=2).pattern('Grid').instance(0).edge(
            'wall.edge_0')
        assert edge.identifier == 'Hole.wall.edge_0'
        assert edge.index == 0
        assert edge.parent_face.identifier == 'Hole.wall'

    def test_a_namespaced_instance_uses_the_pattern_prefix(self):
        edge = plate(count=3, count_2=2).pattern('Grid').instance(2).edge(
            'wall.edge_0')
        assert edge.identifier == 'Grid.instance_2.Hole.wall.edge_0'
        assert edge.parent_face.identifier == 'Grid.instance_2.Hole.wall'

    def test_every_instance_answers_the_same_role(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        identifiers = [
            pattern.instance(i).edge('wall.edge_0').identifier
            for i in range(6)
        ]
        assert identifiers == [
            'Hole.wall.edge_0',
            'Grid.instance_1.Hole.wall.edge_0',
            'Grid.instance_2.Hole.wall.edge_0',
            'Grid.instance_3.Hole.wall.edge_0',
            'Grid.instance_4.Hole.wall.edge_0',
            'Grid.instance_5.Hole.wall.edge_0',
        ]

    def test_the_six_edges_are_six_different_edges(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        identifiers = {
            pattern.instance(i).edge('wall.edge_0').identifier
            for i in range(6)
        }
        assert len(identifiers) == 6

    def test_a_qualified_face_role_works_too(self):
        inst = plate(count=3, count_2=2).pattern('Grid').instance(2)
        assert inst.edge('Hole.wall.edge_0') == inst.edge('wall.edge_0')

    def test_the_bracket_seed_is_cut1_not_a_namespaced_zero(self, bracket):
        edge = bracket.pattern('HolePattern').instance(0).edge('wall.edge_0')
        assert edge.identifier == 'Cut1.wall.edge_0'

    def test_the_bracket_copy_is_namespaced(self, bracket):
        edge = bracket.pattern('HolePattern').instance(2).edge('wall.edge_0')
        assert edge.identifier == 'HolePattern.instance_2.Cut1.wall.edge_0'


class TestTheRoleHasToNameAnEdge:
    """``'wall'`` is a face role. Guessing an index is a lie."""

    @pytest.mark.parametrize('role', [
        pytest.param('wall', id='face-role-only'),
        pytest.param('wall.edge', id='suffix-without-number'),
        pytest.param('.edge_0', id='no-face-part'),
        pytest.param('', id='empty'),
        pytest.param('wall.edge_x', id='non-integer'),
        pytest.param('wall.edge_-1', id='negative'),
    ])
    def test_a_role_that_is_not_an_edge_role_raises_value_error(self, role):
        with pytest.raises(ValueError, match='Not an edge role'):
            plate().pattern('Grid').instance(0).edge(role)

    def test_the_message_shows_the_shape_it_wanted(self):
        with pytest.raises(ValueError, match=r"<face-role>\.edge_<N>"):
            plate().pattern('Grid').instance(0).edge('wall')


class TestASkippedInstanceStillSaysItWasSkipped:
    def test_asking_for_an_edge_names_the_skip_list(self):
        with pytest.raises(KeyError) as caught:
            ring(skip=[1, 3]).pattern('Ring').instance(1).edge('wall.edge_0')
        assert 'skip list' in str(caught.value)

    def test_occ_edge_is_the_same_refusal(self):
        with pytest.raises(KeyError) as caught:
            ring(skip=[1, 3]).pattern('Ring').instance(3).occ_edge(
                'wall.edge_0')
        assert 'skip list' in str(caught.value)


class TestTheHandleDegradesWhenEdgesCannotBeEnumerated:
    """Without a bound edge the identifier is still honest.

    ``Part.named_edge`` raises ``RuntimeError`` here so a fillet cannot
    build empty. The pattern accessor is addressing: the handle exists,
    and ``occ_edge`` / ``frame`` return ``None``.
    """

    def test_occ_edge_and_frame_agree_about_absence(self):
        edge = plate().pattern('Grid').instance(0).edge('wall.edge_0')
        occ = edge.occ_edge()
        frame = edge.frame()
        if occ is None:
            assert frame is None
        else:
            # OCC tier: the handle is the enumerated edge.
            assert frame is None or frame.kind in ('line', 'circle')
