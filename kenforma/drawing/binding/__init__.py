"""
kenforma.drawing.binding
========================
Face-binding by attribute matching (Phase D3 Thread A, Option Y-min).

The drawing pipeline needs to map each ``NamedFace`` (kenforma's
geometric identifier vocabulary, e.g. ``Boss1.top``, ``Cut1.wall``)
to a concrete OCC ``TopoDS_Face`` so that HLR projection results
can be attributed back to the named entity for dimension anchoring.

The Phase D2 / Commit 3.6 strategy was positional pairing of
``face_registry.active_faces()`` against
``TopExp_Explorer(compound, TopAbs_FACE)``. That works on simple
parts but drifts on anything with patterns (different traversal
orders) and on parts where D1 emits a NamedFace that has no
corresponding OCC face (through-cut bottoms).

This subpackage replaces positional pairing with **attribute
matching**:

  1. ``expected.expected_attrs(named_face, part)`` — derive what
     surface kind + key geometric parameters the NamedFace SHOULD
     have, by reading the part's feature tree (extrude direction,
     cut depth, pattern offset, etc.)

  2. ``occ_attrs.occ_face_attrs(occ_face)`` — extract the actual
     surface kind + parameters from each OCC face via
     ``BRepAdaptor_Surface``.

  3. ``solid_probe.refine_cut_floors(...)`` — for callers holding the
     built solid, ask OCC whether each predicted cut floor has material
     behind it. Step 1 works from the feature tree and can only apply a
     sufficient test for a cut breaking through; this is the complete
     one, and it only ever removes a prediction.

  4. ``match.assign_matches(...)`` — score every (NamedFace, OCC
     face) pair and assign each NamedFace to its best confident
     winner. Confidence thresholds reject best-of-bad and ambiguous
     pairings.

NamedFaces that don't find a confident match are simply omitted
from the binding. The SVG backend's existing graceful-degradation
machinery (Phase D2 Commit 3.6 closeout) turns these into warnings
and SVG comments at render time. ``diagnose.classify_unbound(...)``
says which gate rejected each of them, which is where
``docs/face-binding-status.md`` §3's ranking of the remaining gaps
comes from.

See ``docs/phase-d3-drawings-design.md`` §A1.
"""

from kenforma.drawing.binding.diagnose import (
    CATEGORIES,
    UnboundPrediction,
    classify_unbound,
)
from kenforma.drawing.binding.expected import expected_attrs
from kenforma.drawing.binding.history_bind import (
    PartFaceBindingResult,
    bind_part_faces_with_history,
)
from kenforma.drawing.binding.solid_probe import refine_cut_floors
from kenforma.drawing.binding.match import (
    assign_matches,
    assign_matches_multi,
    score_match,
    ABS_THRESHOLD,
    GAP_THRESHOLD,
)

__all__ = [
    'expected_attrs',
    'classify_unbound',
    'refine_cut_floors',
    'UnboundPrediction',
    'CATEGORIES',
    'assign_matches',
    'assign_matches_multi',
    'bind_part_faces_with_history',
    'PartFaceBindingResult',
    'score_match',
    'ABS_THRESHOLD',
    'GAP_THRESHOLD',
]
