"""
tests/test_drawing_binding_diagnose_occ.py
===========================================
What the matcher's gates are rejecting, across the shipped examples.

``tests/test_drawing_binding_occ.py`` holds the floors — that each part
keeps binding what it bound. This file holds the other side: that every
name which *didn't* bind is accounted for, and by which gate. §3 of
``docs/face-binding-status.md`` ranks the remaining work from these
numbers, so a change that moves them silently would leave the ranking
describing a tree that no longer exists.

The assertions here are deliberately not a frozen table. A per-part
count of unbound names goes down when this seat does its job and *up*
when the kernel names more faces, so pinning one would fail for the
wrong reason twice a round. What is pinned instead are the three
properties the ranking rests on:

  - every unbound name is accounted for, by exactly one route;
  - no prediction names a surface kind its solid has none of;
  - a global assignment would recover almost nothing, which is the
    measured answer to the handoff note's §2.3.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for face binding')


from kenforma.drawing.binding import (
    CATEGORIES,
    assign_matches_multi,
    classify_unbound,
    expected_attrs,
    refine_cut_floors,
)
from kenforma.drawing.binding.occ_attrs import occ_face_attrs, seam_split_groups
from kenforma.export.step import FeatureEvaluator
from kenforma.units import execute_kenforma_source


REPO_ROOT = Path(__file__).parent.parent

#: Ceiling on what re-matching every pass-two loser could win back.
#:
#: ``assign_matches_multi`` leaves a name unbound rather than handing it
#: its next-best face, on the argument that a name which already
#: preferred someone else's face will prefer a second wrong one. The
#: handoff note recorded that as believed-but-unmeasured, and named the
#: measurement to make first: of the names that lose a face in pass two,
#: how many have a free candidate that would clear both gates?
#:
#: Measured on OCC 7.9 over the 21 building examples: **36 outbid, 1
#: recoverable** (``transparency_shell``'s ``BottomCap.lateral_1``, at a
#: score of 1.0 with no runner-up). One binding out of 614 does not pay
#: for a global assignment, so the two-pass scheme stays.
#:
#: The ceiling is not the measured 1, because this is an upper bound on
#: a design question and not a floor to defend: a couple more would not
#: change the answer. It is here to fail when the number becomes big
#: enough to change it.
GLOBAL_ASSIGNMENT_CEILING = 5


def _diagnose(part_name: str) -> dict:
    """Bind one shipped example and report what happened to every name.

    Returns ``{'bound', 'not_predicted', 'verdicts'}`` — the three
    routes a ``NamedFace`` can take out of the binder, which together
    have to account for the registry.
    """
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    compound, _ = FeatureEvaluator(part).evaluate()

    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()

    occ_with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    named = list(part._face_registry.active_faces())
    # Refined against the solid, because the render path refines: a
    # predicted cut floor with no material behind it is not a face, and
    # a helper that skipped this would be classifying rejections the
    # production pipeline never puts to the matcher.
    predictions = refine_cut_floors(
        [(nf, expected_attrs(nf, part)) for nf in named], compound)
    groups = seam_split_groups(occ_faces)

    assignments = assign_matches_multi(predictions, occ_with_attrs,
                                       groups=groups)
    return {
        'named':         len(named),
        'bound':         len(assignments),
        'not_predicted': sum(1 for _, a in predictions
                             if a.get('kind') in (None, 'unknown',
                                                  'nonexistent')),
        'verdicts':      classify_unbound(predictions, occ_with_attrs,
                                          groups=groups),
        'occ_kinds':     Counter(a['kind'] for _, a in occ_with_attrs),
    }


#: The examples that build. Kept as a literal rather than globbed, so a
#: part that stops building fails here instead of quietly leaving the
#: measurement — the same reason the floor tables are literals.
BUILDING_EXAMPLES = sorted([
    'b165_flange', 'b165_rtj_flange', 'bolt', 'bracket', 'coffee_mug',
    'gearbox_flange', 'm8_hex_bolt', 'mount_plate', 'nozzle',
    'oring_endcap', 'oring_housing', 'oring_piston', 'pipe_reducer',
    'sae_manifold', 'spur_gear', 'tapped_flange', 'transparency_inner',
    'transparency_shell', 'turbine_vane', 'turbopump_impeller',
    'volute_casing',
])


class TestEveryUnboundNameIsAccountedFor:
    @pytest.mark.parametrize('part_name', BUILDING_EXAMPLES)
    def test_the_three_routes_add_up_to_the_registry(self, part_name):
        """bound + never-predicted + rejected-by-a-gate == named.

        The audit prints two separate tables — reasons for names that
        never reached the matcher, verdicts for names that did — and
        §3's ranking reads both as though they partition the registry.
        This is the assertion that they do. A name falling through both
        would be invisible in exactly the document that decides what
        gets worked on next.
        """
        result = _diagnose(part_name)
        assert (result['bound'] + result['not_predicted']
                + len(result['verdicts'])) == result['named']

    @pytest.mark.parametrize('part_name', BUILDING_EXAMPLES)
    def test_no_verdict_is_unexplained(self, part_name):
        """``unexplained`` means a name cleared both gates, was not
        outbid, and still did not bind — which the matcher as written
        cannot produce. It exists so that a change to pass two shows up
        as a failure here rather than as a miscategorised entry."""
        categories = {v.category for v in _diagnose(part_name)['verdicts']}
        assert categories <= set(CATEGORIES), (
            f'{part_name}: {categories - set(CATEGORIES)}')


class TestNoPredictionNamesAnAbsentSurfaceKind:
    @pytest.mark.parametrize('part_name', BUILDING_EXAMPLES)
    def test_every_prediction_has_a_candidate_of_its_own_kind(self, part_name):
        """``no_candidate`` is empty across every shipped part.

        This is a real property of the tree today and worth holding: a
        prediction whose kind nothing in the solid has is a predictor
        bug of the §2.5 shape — the cone half-angle sign error made
        every cone in ``nozzle`` score past the bar, but they were at
        least still cones. A prediction that asks for a torus in a part
        with no torus never even reaches a gate, and would otherwise
        surface only as a name quietly missing from the audit's
        by-gate table.
        """
        absent = [v for v in _diagnose(part_name)['verdicts']
                  if v.category == 'no_candidate']
        assert absent == [], (
            f'{part_name} predicts a surface kind its solid has none of: '
            + ', '.join(f'{v.identifier} ({v.kind})' for v in absent))


class TestTheTwoPassSchemeIsStillTheRightCall:
    def test_a_global_assignment_would_recover_almost_nothing(self):
        """The measurement the handoff note asked for, over every part.

        Not a claim that the recoverable ones are *right*: a free
        candidate that clears both gates is an upper bound on what a
        Hungarian assignment could win, because the name asking for it
        already preferred a face that was not its own. The two-pass
        scheme is defensible while that upper bound is this small, and
        this test is where it stops being defensible if it grows.
        """
        outbid, recoverable = 0, []
        for part_name in BUILDING_EXAMPLES:
            for verdict in _diagnose(part_name)['verdicts']:
                if verdict.category != 'outbid':
                    continue
                outbid += 1
                if verdict.recoverable:
                    recoverable.append(f'{part_name}:{verdict.identifier}')

        assert outbid > 0, 'no losers at all means the probe stopped probing'
        assert len(recoverable) <= GLOBAL_ASSIGNMENT_CEILING, (
            f'{len(recoverable)} of {outbid} pass-two losers could bind '
            f'against an unclaimed surface — enough to reopen the global '
            f'assignment question: {", ".join(sorted(recoverable))}')
