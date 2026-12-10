"""
tests/test_pattern_instance_occ_face.py
=======================================
``part.pattern('P').instance(i).occ_face('wall')`` — the B-rep half of
D1 Commit 5.

``.face(role)`` already papers over the instance-0 / namespaced
asymmetry and hands back a ``NamedFace``. What was still missing is a
typed walk from that role to the bound OCC face (and to the predicted
``FaceFrame``) so a caller looping instances does not assemble
``'P.instance_2.Cut1.wall'`` and then run the binder themselves.

**Not a second match.** ``.occ_face`` / ``.occ_faces`` call
``NamedFace.occ_face`` on the identifier ``.face`` already resolved,
and ``.frame`` calls ``named_face_frame``. The drawings binder's
assignment and the millimetre-to-metre conversion stay the single
answers they already were. This file asserts that identity, and that
each instance claims a *different* cylinder — the failure mode a
hand-built string gets wrong is reading instance 0's face on every
pass.

**Binding baselines are not this file's to move.** Through-cut floors
and plane-phantoms live in
``tests/test_through_cut_floor_baseline.py``. A match that returns
``None`` for a floor the registry still names is success here, not a
reason to reclassify the part.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

import numpy as np

from kenforma.assembly import Assembly
from kenforma.geometry import named_face_frame
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, inch

sys.path.insert(0, str(Path(__file__).parent))
from test_pattern_2d_names_every_instance import plate   # noqa: E402
from test_pattern_instance_accessor import ring          # noqa: E402


REPO_ROOT = Path(__file__).parent.parent
EXAMPLES = REPO_ROOT / 'examples'

HOLE_EDGE_IN = 0.75
HOLE_SPACING_IN = (6.0 - 2.0 * HOLE_EDGE_IN) / 3.0   # bracket
HOLE_DIA_IN = 0.375
M_PER_INCH = 0.0254


@pytest.fixture(scope='module')
def bracket():
    return KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part


# ── Predicted frame (no OCC) ─────────────────────────────────────────────────


class TestInstanceRefFrame:
    """``.frame(role)`` is ``named_face_frame`` after the accessor
    resolved the identifier. Metres, not millimetres — the #113 trap.
    """

    def test_instance_zero_matches_the_seed_identifier(self, bracket):
        pattern = bracket.pattern('HolePattern')
        frame = pattern.instance(0).frame('wall')
        direct = named_face_frame(bracket, 'Cut1.wall')

        assert frame is not None and direct is not None
        assert frame.kind == 'cylinder'
        assert frame.point == pytest.approx(direct.point)
        assert frame.axis == pytest.approx(direct.axis)
        assert frame.radius == pytest.approx(direct.radius)

    def test_a_namespaced_instance_matches_its_string_spelling(self, bracket):
        pattern = bracket.pattern('HolePattern')
        frame = pattern.instance(2).frame('wall')
        direct = named_face_frame(bracket, 'HolePattern.instance_2.Cut1.wall')

        assert frame is not None and direct is not None
        assert frame.point == pytest.approx(direct.point)
        assert frame.radius == pytest.approx(direct.radius)

    def test_each_instance_sits_on_its_own_centre(self, bracket):
        """The special case a hand-built string gets wrong: instance 0
        is ``Cut1.wall``, not ``HolePattern.instance_0.Cut1.wall``. A
        loop that forgets that reads the seed four times."""
        pattern = bracket.pattern('HolePattern')
        xs = [pattern.instance(i).frame('wall').point[0] for i in range(4)]

        expected = [
            (HOLE_EDGE_IN + i * HOLE_SPACING_IN) * M_PER_INCH
            for i in range(4)
        ]
        assert xs == pytest.approx(expected)
        assert len(set(round(x, 9) for x in xs)) == 4

    def test_the_radius_is_in_metres(self, bracket):
        radius = bracket.pattern('HolePattern').instance(3).frame('wall').radius
        assert radius == pytest.approx(HOLE_DIA_IN / 2 * M_PER_INCH)
        assert radius < 0.01, 'looks like millimetres'

    def test_a_2d_grid_cell_is_translated_on_both_axes(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        # Seed hole at (1, 1) in; spacing 2 in on +X and +Y.
        # Flat index 5 is cell (2, 1) — see linear_pattern_cell.
        assert pattern.instance(5).cell == (2, 1)
        x, y, _ = pattern.instance(5).frame('wall').point
        assert x == pytest.approx((1.0 + 2 * 2.0) * M_PER_INCH)
        assert y == pytest.approx((1.0 + 1 * 2.0) * M_PER_INCH)

    def test_a_skipped_instance_still_says_it_was_skipped(self):
        with pytest.raises(KeyError) as caught:
            ring(skip=[1, 3]).pattern('Ring').instance(1).frame('wall')
        assert 'skip list' in str(caught.value)


# ── Component patterns (assembly copies) ─────────────────────────────────────


class TestComponentPatternNamedFace:
    """Feature patterns namespace faces on one solid. Component patterns
    clone a ``PartInstance``; the face name is the same locally and the
    world point moves with the copy. Both sides of "face access across
    pattern instances."
    """

    def test_a_planar_named_face_moves_with_the_copy(self):
        asm = Assembly(
            name='copies',
            units=UnitSystem(length=inch, angle=degree),
            base_path=EXAMPLES,
        )
        seed = asm.insert('bracket.kenforma', name='b')
        pattern = asm.pattern_linear(
            seed, direction='+X', spacing=8 * inch, count=3, name='Brackets',
        )

        # ``PartInstance.face`` is the mate form: a cylinder has no
        # single normal, so the hole wall is ``axis``. The mounting
        # plane is the face a copy still has to name.
        seed_face = pattern.instance(0).face('Boss1.top')
        copy_face = pattern.instance(2).face('Boss1.top')
        assert seed_face.name == copy_face.name == 'Boss1.top'
        np.testing.assert_allclose(seed_face.point_local, copy_face.point_local)
        np.testing.assert_allclose(
            copy_face.point_world - seed_face.point_world,
            [16 * M_PER_INCH, 0.0, 0.0],
            atol=1e-12,
        )


# ── Bound OCC faces ──────────────────────────────────────────────────────────


def _distinct_occ(faces) -> int:
    """How many distinct ``TopoDS_Face`` values, by OCC identity."""
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    for face in faces:
        if face is not None and not seen.Contains(face):
            seen.Add(face)
    return seen.Size()


@pytest.mark.occ
class TestInstanceRefOccFace:
    """Each pattern instance's wall binds to its own cylinder.

    Counts come from the solid via the binder, not from a hardcoded
    four: that is the #302 lesson, and it is why this does not touch
    the through-cut baseline file.
    """

    def _walls(self, part, name):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        return [inst.occ_face('wall') for inst in part.pattern(name).instances()]

    def test_bracket_binds_four_distinct_hole_walls(self, bracket):
        walls = self._walls(bracket, 'HolePattern')
        assert len(walls) == 4
        assert all(w is not None for w in walls)
        assert _distinct_occ(walls) == 4

    def test_the_bound_face_is_the_named_face_s_own_match(self, bracket):
        """Addressing, not a second lookup. If these ever disagree, a
        caller using the accessor and a caller using the identifier
        are dimensioning different holes."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        inst = bracket.pattern('HolePattern').instance(2)
        via_accessor = inst.occ_face('wall')
        via_name = inst.face('wall').occ_face()
        assert via_accessor is not None and via_name is not None
        assert via_accessor.IsSame(via_name)

    def test_instance_zero_is_not_every_instance(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        seed = bracket.pattern('HolePattern').instance(0).occ_face('wall')
        other = bracket.pattern('HolePattern').instance(2).occ_face('wall')
        assert seed is not None and other is not None
        assert not seed.IsSame(other)

    def test_the_bound_face_is_a_cylinder_of_the_hole_radius(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs

        occ = bracket.pattern('HolePattern').instance(1).occ_face('wall')
        assert occ is not None
        attrs = occ_face_attrs(occ)
        assert attrs['kind'] == 'cylinder'
        # occ_face_attrs speaks millimetres; the frame speaks metres.
        frame = bracket.pattern('HolePattern').instance(1).frame('wall')
        assert attrs['radius'] == pytest.approx(frame.radius * 1000.0)

    def test_a_2d_grid_binds_one_cylinder_per_built_instance(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = plate(count=3, count_2=2)
        walls = self._walls(part, 'Grid')
        assert len(walls) == 6
        assert all(w is not None for w in walls)
        assert _distinct_occ(walls) == 6

    def test_a_circular_skip_omits_the_unbuilt_slots(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        part = ring(skip=[1, 3])
        walls = self._walls(part, 'Ring')
        assert len(walls) == 4
        assert all(w is not None for w in walls)
        assert _distinct_occ(walls) == 4

    def test_occ_faces_is_the_group_the_representative_came_from(self, bracket):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        inst = bracket.pattern('HolePattern').instance(0)
        group = inst.occ_faces('wall')
        representative = inst.occ_face('wall')
        assert group
        assert representative is not None
        assert representative.IsSame(group[0])

    def test_a_skipped_instance_is_still_a_skip_list_error(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        with pytest.raises(KeyError) as caught:
            ring(skip=[1, 3]).pattern('Ring').instance(3).occ_face('wall')
        assert 'skip list' in str(caught.value)
