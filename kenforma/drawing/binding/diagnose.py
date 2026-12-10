"""
kenforma.drawing.binding.diagnose
=================================
Say *why* a ``NamedFace`` that carries a real prediction did not bind.

``assign_matches`` returns winners and is silent about losers, which is
right for the render path and useless for the question this seat asks
every round: where is the remaining mass, and is it a prediction gap or
a geometry gap? ``docs/face-binding-status.md`` §3 ranks the gaps, and
that ranking used to be assembled by hand from the audit spike's
per-name output. This module derives it instead, so the ranking and the
matcher cannot drift apart.

Every unbound prediction lands in exactly one category, named for the
gate that rejected it:

``no_candidate``
    Nothing in the solid has a compatible surface kind. The predicted
    face does not exist — a registry-versus-evaluator question (§4),
    not a matcher one.
``best_of_bad``
    The best candidate scored above ``ABS_THRESHOLD``. Either the
    prediction's geometry is wrong or the face it describes is absent
    and the scorer is looking at the nearest survivor.
``ambiguous``
    The runner-up sat within ``GAP_THRESHOLD``. The candidates are
    genuinely indistinguishable, and binding one anchors a dimension to
    a coin flip.
``outbid``
    The name cleared both gates and then lost its face in pass two to a
    closer claimant.

``outbid`` is the category with a design question attached, so its
entries also carry ``recoverable``: whether an *unclaimed* candidate
would clear both gates for this name if pass two re-matched the loser.
That is the measurement the handoff note asks for before anyone
replaces the two-pass scheme with a global assignment, and it is an
**upper bound** — a candidate that would pass the gates is not thereby
the right face.
"""

from __future__ import annotations

from dataclasses import dataclass

from kenforma.drawing.binding.match import (
    ABS_THRESHOLD,
    GAP_THRESHOLD,
    _candidates,
    assign_matches_multi,
    score_match,
)


#: Every category ``classify_unbound`` can return, in the order the
#: gates are applied. Tests iterate this rather than repeating strings.
CATEGORIES = ('no_candidate', 'best_of_bad', 'ambiguous', 'outbid')


@dataclass(frozen=True)
class UnboundPrediction:
    """One ``NamedFace`` that predicted a surface and did not bind.

    ``best`` and ``runner_up`` are the two lowest scores over the
    *surfaces* offered to this name (a seam-split group scores once, as
    one surface), so they are the numbers the gates actually saw.
    ``inf`` for either means there was no such candidate.
    """

    identifier: str
    kind: str
    category: str
    best: float
    runner_up: float
    recoverable: bool = False


def classify_unbound(
    named_faces_with_expected: list,
    occ_faces_with_attrs: list,
    *,
    groups: list = None,
    abs_threshold: float = ABS_THRESHOLD,
    gap_threshold: float = GAP_THRESHOLD,
) -> list:
    """Classify every prediction that ``assign_matches_multi`` dropped.

    Takes the same three inputs as the matcher and runs it, so the
    verdicts describe the assignment the render path would get rather
    than a re-derivation of it.

    Names whose prediction is ``unknown`` or ``nonexistent`` are not
    here: they never entered the matcher, and the reason they carry is
    already the answer. This is only about predictions that named a
    real surface and still lost.
    """
    assignments = assign_matches_multi(
        named_faces_with_expected, occ_faces_with_attrs,
        abs_threshold=abs_threshold, gap_threshold=gap_threshold,
        groups=groups,
    )
    candidates = _candidates(occ_faces_with_attrs, groups)

    # A surface is claimed if any of its faces is; the matcher hands
    # back every face of a winning group, so the representative is
    # enough to find the group again.
    index_of = {id(face): i
                for i, (faces, _) in enumerate(candidates)
                for face in faces}
    claimed = {index_of[id(faces[0])] for faces in assignments.values()}

    out = []
    for named_face, expected in named_faces_with_expected:
        if named_face in assignments:
            continue
        kind = expected.get('kind')
        if kind in (None, 'unknown', 'nonexistent'):
            continue

        scores = sorted(
            (score, i)
            for i, (_, attrs) in enumerate(candidates)
            if (score := score_match(expected, attrs)) != float('inf')
        )
        out.append(_verdict(named_face.identifier, kind, scores, claimed,
                            abs_threshold, gap_threshold))
    return out


def _verdict(identifier, kind, scores, claimed, abs_threshold, gap_threshold):
    """The category for one name, applying the gates in the matcher's order."""
    if not scores:
        return UnboundPrediction(identifier, kind, 'no_candidate',
                                 float('inf'), float('inf'))

    best, best_index = scores[0]
    runner_up = scores[1][0] if len(scores) > 1 else float('inf')

    if best > abs_threshold:
        category = 'best_of_bad'
    elif runner_up - best < gap_threshold and runner_up != float('inf'):
        category = 'ambiguous'
    elif best_index in claimed:
        return UnboundPrediction(
            identifier, kind, 'outbid', best, runner_up,
            recoverable=_would_a_free_candidate_bind(
                scores, claimed, abs_threshold, gap_threshold),
        )
    else:
        # Not reachable through the matcher as it stands: a name that
        # clears both gates and whose winner nobody claimed is bound.
        # Kept as a distinct verdict rather than folded into one of the
        # above, so a future change to pass two shows up here instead
        # of being silently miscategorised.
        category = 'unexplained'

    return UnboundPrediction(identifier, kind, category, best, runner_up)


def _would_a_free_candidate_bind(scores, claimed, abs_threshold, gap_threshold):
    """Would this name bind if it re-matched against unclaimed surfaces?

    The gates re-applied to the candidates nobody took. An upper bound
    on what a global (Hungarian) assignment could recover here, not a
    claim that the free candidate is the *right* face — a name that
    lost pass two already preferred a face that was not its own.
    """
    free = [score for score, i in scores if i not in claimed]
    if not free:
        return False
    best = free[0]
    runner_up = free[1] if len(free) > 1 else float('inf')
    if best > abs_threshold:
        return False
    return runner_up - best >= gap_threshold or runner_up == float('inf')
