"""
tests/test_k1_fillet_ordering_conflict.py
=========================================
Two rules about where a rounding goes, and they contradict each other.

Full write-up and measurements in
``docs/k1-fillet-ordering-2026-09-09.md``; reproduce with
``spikes/k1_fillet_ordering_probe.py``.

* ``kenforma/build_order.py`` warns unless a rounding comes **last**.
* ``kenforma/ui/gl/compiler.py`` refused a rounding that did not
  **immediately follow its host feature**.

On any part whose rounded feature is followed by something else, no
position satisfied both — and the two positions build **different
solids** (69.554 mm³ apart on the bracket), so this was not two
spellings of one rule.

**Resolved 2026-09-09, and this file now says how.** The doc offered
three answers; the one taken is a fourth, and it is narrower than any of
them.

The viewport's adjacency rule was defending one real case and only one.
The viewport applies a rounding to the host's own primitive and unions
everything else on afterwards, so it rounds first and cuts second where
the kernel cuts first and rounds second. Those two disagree **exactly
where a later feature meets the seam being rounded, and nowhere else.**
Adjacency was a position test standing in for a geometry question.

So the compiler now finds its host by name anywhere earlier in the tree
and refuses only when something between them actually reaches the seam:
within the rounding's own radius of the host's cap edge, in Z and in XY.
A hole through the middle of a plate does not, which is why the
bracket's edge break may come last — the viewport accepts it — while
a cut through the edge is still refused, which is what adjacency was
there for.

``_check_rounding_is_last`` warns when a feature after the rounding
reaches the same seam, and not otherwise. On this bracket the holes
sit 14.29 mm clear of the plate edge and the edge break is 1.6 mm, so
writing the fillet before the holes does not warn, and writing it last
does not either. A break large enough to reach the holes warns again.
The two orders are still different solids (the measurement below),
because a whole-face fillet run *after* the holes also rounds the hole
rims.

**What this file is for now.** It pins the resolution from both sides,
so that a later change to either tier that reopens the gap is caught
here rather than in a viewport that quietly disagrees with the STEP file
it exports from the same tree.
"""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

DOC = 'docs/k1-fillet-ordering-2026-09-09.md'

WIDTH, HEIGHT, THICK = 6.0 * inch, 4.0 * inch, 0.25 * inch
HOLE_DIA, HOLE_EDGE = 0.375 * inch, 0.75 * inch
EDGE_BREAK = 0.0625 * inch


def bracket(fillet_position):
    """The bracket's own shape, with its edge break in one of two places."""
    part = Part(units=UnitSystem('inch', 'degree'), name='bracket',
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='flange_profile')
    def flange(sk):
        sk.polyline([(0 * inch, 0 * inch), (WIDTH, 0 * inch),
                     (WIDTH, HEIGHT), (0 * inch, HEIGHT)])
        return sk

    part.extrude(flange, depth=THICK, name='Boss1')

    def edge_break():
        part.fillet(part.named_face('Boss1.top'), radius=EDGE_BREAK,
                    name='EdgeBreak')

    if fillet_position == 'after_host':
        edge_break()

    bolt_plane = part.offset_plane(part.XY_plane, offset=THICK)

    @part.sketch(bolt_plane, name='hole_profile')
    def hole(sk):
        sk.circle(sk.point(HOLE_EDGE, HOLE_EDGE), radius=HOLE_DIA / 2.0,
                  name='BoltHole')
        return sk

    cut = part.cut_extrude(hole, depth=THICK, name='Cut1')
    part.pattern_linear(cut, direction='+X',
                        spacing=(WIDTH - 2.0 * HOLE_EDGE) / 3,
                        count=4, name='HolePattern')

    if fillet_position == 'last':
        edge_break()
    return part


class TestTheTwoRulesAgreeAgain:

    def test_build_order_warns_only_when_a_later_hole_reaches_the_seam(self):
        """The positional rule warned for any later hole. The seam rule
        does not: these holes sit 14.29 mm off the edge and the break
        is 1.6 mm. A break of 16 mm reaches them, and warns.
        """
        from kenforma.build_order import check_build_order

        warnings = check_build_order(bracket('after_host'))
        assert not any('Rounding belongs last' in w for w in warnings), (
            f'a hole clear of the seam was warned about; see {DOC}')
        assert warnings == []

        reached = bracket('after_host')
        reached.get_feature('EdgeBreak').params['radius_si'] = 0.016
        warnings = check_build_order(reached)
        assert any('Rounding belongs last' in w and 'Cut1' in w
                   for w in warnings), (
            f'a fillet that reaches the later holes did not warn; see {DOC}')

    def test_and_is_satisfied_when_it_is_last(self):
        from kenforma.build_order import check_build_order

        assert check_build_order(bracket('last')) == []

    def test_the_viewport_now_takes_it_last(self):
        """The change. It used to refuse with 'does not immediately
        follow'; the edge break is 1.5875 mm and the holes are 19.05 mm
        from the plate edge, so nothing between the fillet and its host
        comes near the seam."""
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        glsl = GlslSdfCompiler().compile(bracket('last'))
        assert 'sdf_round_intersect' in glsl

    def test_it_still_refuses_a_feature_that_reaches_the_seam(self):
        """The case adjacency was really protecting, kept. A rounding
        big enough to reach the holes is refused, and the message names
        the feature and the distance rather than the position."""
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        part = bracket('last')
        for f in part.features:
            if f.kind in ('fillet', 'chamfer'):
                f.params['radius_si'] = 0.030      # 30 mm, past the holes
                break
        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        assert any(item[0] == 'EdgeBreak' and item[2] == 'seam'
                   for item in compiler.last_undrawn)
        assert 'sdf_round_intersect' not in glsl

    def test_and_is_satisfied_when_it_is_next_to_its_host(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        glsl = GlslSdfCompiler().compile(bracket('after_host'))
        assert 'sdf_round_intersect' in glsl

    def test_so_a_position_satisfies_both(self):
        """Both written positions build in both tiers when the holes
        miss the seam.

        'last' is the order Andrew's rule asks for once a later feature
        would reach the edge. 'after_host' is also quiet here, because
        these holes do not."""
        from kenforma.build_order import check_build_order
        from kenforma.export.step import FeatureBuildError
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        workable = []
        for position in ('after_host', 'last'):
            part = bracket(position)
            if check_build_order(part):
                continue
            try:
                GlslSdfCompiler().compile(part)
            except FeatureBuildError:
                continue
            workable.append(position)

        assert workable == ['after_host', 'last'], (
            f'a written rounding and a last rounding must both build '
            f'({workable}); the resolution recorded in {DOC} and in this '
            f'file\'s docstring has been undone on one side')


@pytest.mark.occ
class TestTheTwoOrdersAreDifferentSolids:
    """The measurement that removes the easy way out.

    If the two orders built the same solid, either rule could be relaxed
    and nothing would be at stake. They do not, so each rule is
    defending a real answer to "which part did the user mean?".
    """

    def _volume(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export.step import FeatureEvaluator

        shape, _solids = FeatureEvaluator(part).evaluate()
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return props.Mass()

    def test_round_then_drill_is_not_drill_then_round(self):
        first = self._volume(bracket('after_host'))
        last = self._volume(bracket('last'))

        assert first == pytest.approx(96239.280714, abs=1e-3)
        assert last == pytest.approx(96169.726351, abs=1e-3)
        assert abs(first - last) == pytest.approx(69.554363, abs=1e-3)

    def test_both_remove_material_from_the_plain_bracket(self):
        """Neither order is doing something obviously wrong — they are
        both plausible parts, which is the difficulty."""
        plain = self._volume(bracket(None))

        assert plain == pytest.approx(96512.488223, abs=1e-3)
        for position in ('after_host', 'last'):
            assert self._volume(bracket(position)) < plain
