"""
tests/test_pattern_instance_occ_edge.py
=======================================
``part.pattern('P').instance(i).occ_edge('wall.edge_0')`` — the B-rep
half of the named-edge accessor, parallel to #569's face path.

``.edge(role)`` already papers over the instance-0 / namespaced
asymmetry and hands back a ``NamedEdge``. What was still missing is a
typed walk from that role to the bound OCC edge (and to the
``EdgeFrame`` read off that curve) so a caller looping instances does
not assemble ``'P.instance_2.Cut1.wall.edge_0'`` and then walk
``face.edges`` themselves.

**Not a second match.** ``.occ_edge`` calls ``NamedEdge.occ_edge`` on
the identifier ``.edge`` already resolved, and ``.edge(role).frame()``
calls ``edge_frame_from_occ`` on that same handle. The numbering
``NamedFace.edges`` already owns stays the single answer. This file
asserts that identity, and that each instance claims a *different*
rim — the failure mode a hand-built string gets wrong is reading
instance 0's edge on every pass.

**Binding baselines are not this file's to move.** Through-cut floors
and plane-phantoms live in
``tests/test_through_cut_floor_baseline.py``. Boss / vanes INTERIOR
is not this PR. A match that returns ``None`` for a floor the
registry still names is success here, not a reason to reclassify the
part.

Requires pythonocc-core.

Run with:
    pytest tests/test_pattern_instance_occ_edge.py -v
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

HOLE_EDGE_IN = 0.75
HOLE_SPACING_IN = (6.0 - 2.0 * HOLE_EDGE_IN) / 3.0   # bracket
HOLE_DIA_IN = 0.375
M_PER_INCH = 0.0254


pytestmark = pytest.mark.occ


@pytest.fixture(scope='module')
def bracket():
    return KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part


def _circle_edges(inst, role='wall'):
    """The circular rims of ``role``, as ``(NamedEdge, EdgeFrame)``."""
    found = []
    face = inst.face(role)
    for edge in face.edges:
        frame = edge.frame()
        if frame is not None and frame.kind == 'circle':
            found.append((edge, frame))
    return found


def _distinct_occ(shapes) -> int:
    """How many distinct OCC shapes, by OCC identity."""
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    for shape in shapes:
        if shape is not None and not seen.Contains(shape):
            seen.Add(shape)
    return seen.Size()


class TestTheSelectorAgreesWithTheList:
    """``instance.edge(f'{role}.edge_{n}')`` is ``face.edges[n]``."""

    def test_every_edge_of_a_wall_round_trips(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        inst = bracket.pattern('HolePattern').instance(2)
        face = inst.face('wall')
        for index, edge in enumerate(face.edges):
            selected = inst.edge(f'wall.edge_{index}')
            assert selected == edge
            assert selected.identifier == edge.identifier

    def test_occ_edge_is_the_named_edge_s_own_handle(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        inst = bracket.pattern('HolePattern').instance(2)
        via_accessor = inst.occ_edge('wall.edge_0')
        via_name = inst.edge('wall.edge_0').occ_edge()
        via_list = inst.face('wall').edges[0].occ_edge()
        assert via_accessor is not None
        assert via_accessor.IsSame(via_name)
        assert via_accessor.IsSame(via_list)

    def test_named_edge_and_the_accessor_agree(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        inst = bracket.pattern('HolePattern').instance(2)
        via_accessor = inst.edge('wall.edge_0')
        via_selector = bracket.named_edge(
            'HolePattern.instance_2.Cut1.wall.edge_0')
        assert via_accessor == via_selector
        assert via_accessor.occ_edge().IsSame(via_selector.occ_edge())

    def test_one_past_the_end_raises_index_error(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        inst = bracket.pattern('HolePattern').instance(0)
        n = len(inst.face('wall').edges)
        with pytest.raises(IndexError, match=f'has {n} edges'):
            inst.edge(f'wall.edge_{n}')


class TestInstanceRefOccEdge:
    """Each pattern instance's hole rims bind to their own curves."""

    def test_bracket_binds_distinct_rims_per_instance(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        rims = []
        for inst in bracket.pattern('HolePattern').instances():
            circles = _circle_edges(inst)
            assert circles, f'{inst!r} wall has no circular edge'
            rims.append(circles[0][0].occ_edge())
        assert len(rims) == 4
        assert all(r is not None for r in rims)
        assert _distinct_occ(rims) == 4

    def test_instance_zero_is_not_every_instance(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        seed = bracket.pattern('HolePattern').instance(0).occ_edge(
            'wall.edge_0')
        other = bracket.pattern('HolePattern').instance(2).occ_edge(
            'wall.edge_0')
        assert seed is not None and other is not None
        assert not seed.IsSame(other)

    def test_a_2d_grid_binds_one_rim_set_per_built_instance(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        pattern = plate(count=3, count_2=2).pattern('Grid')
        rims = []
        for inst in pattern.instances():
            circles = _circle_edges(inst)
            assert circles
            rims.append(circles[0][0].occ_edge())
        assert len(rims) == 6
        assert _distinct_occ(rims) == 6

    def test_a_circular_skip_omits_the_unbuilt_slots(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        pattern = ring(skip=[1, 3]).pattern('Ring')
        rims = []
        for inst in pattern.instances():
            circles = _circle_edges(inst)
            assert circles
            rims.append(circles[0][0].occ_edge())
        assert len(rims) == 4
        assert _distinct_occ(rims) == 4

    def test_a_skipped_instance_is_still_a_skip_list_error(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        with pytest.raises(KeyError) as caught:
            ring(skip=[1, 3]).pattern('Ring').instance(3).occ_edge(
                'wall.edge_0')
        assert 'skip list' in str(caught.value)


class TestInstanceRefEdgeFrame:
    """``.edge(role).frame()`` is metres, not millimetres — the #113 trap.

    Read off the bound OCC circle, not predicted. The radius still has
    to be the hole's, and each instance still has to sit on its own
    centre — otherwise the accessor is the instance-0 special case
    with extra steps.
    """

    def test_a_hole_rim_is_a_circle_of_the_hole_radius(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        inst = bracket.pattern('HolePattern').instance(1)
        circles = _circle_edges(inst)
        assert circles
        _edge, frame = circles[0]
        assert frame.kind == 'circle'
        assert frame.radius == pytest.approx(HOLE_DIA_IN / 2 * M_PER_INCH)
        assert frame.radius < 0.01, 'looks like millimetres'

    def test_each_instance_sits_on_its_own_centre(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        xs = []
        for i in range(4):
            circles = _circle_edges(
                bracket.pattern('HolePattern').instance(i))
            assert circles
            xs.append(circles[0][1].point[0])

        expected = [
            (HOLE_EDGE_IN + i * HOLE_SPACING_IN) * M_PER_INCH
            for i in range(4)
        ]
        assert xs == pytest.approx(expected)
        assert len(set(round(x, 9) for x in xs)) == 4

    def test_a_planar_edge_is_a_line(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        face = bracket.named_face('Boss1.top')
        lines = [e for e in face.edges
                 if e.frame() is not None and e.frame().kind == 'line']
        assert lines, 'Boss1.top should have straight edges'
        frame = lines[0].frame()
        assert frame.is_line
        assert frame.radius is None
        length = sum(c * c for c in frame.direction) ** 0.5
        assert length == pytest.approx(1.0)

    def test_frame_is_the_occ_edge_s_own_frame(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.geometry import edge_frame_from_occ

        inst = bracket.pattern('HolePattern').instance(0)
        edge = inst.edge('wall.edge_0')
        via_edge = edge.frame()
        via_occ = edge_frame_from_occ(edge.occ_edge())
        if via_edge is None:
            assert via_occ is None
        else:
            assert via_occ is not None
            assert via_edge.kind == via_occ.kind
            assert via_edge.point == pytest.approx(via_occ.point)
            if via_edge.radius is not None:
                assert via_edge.radius == pytest.approx(via_occ.radius)
