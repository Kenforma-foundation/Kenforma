"""
kenforma.features.fillet_full_round
===================================
Self-registering plugin for ``Part.fillet_full_round`` (Monolith Burn-Down Wave 12).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.geometry.rounding_select import identifier_of


def _parity_face_id(part, face, *, method: str) -> str:
    """Canonical named-face identifier, or TypeError / KeyError."""
    try:
        raw = identifier_of(face)
    except TypeError as exc:
        raise TypeError(
            f'{method} requires a NamedFace or an identifier '
            f'string, got {type(face).__name__}.'
        ) from exc
    return part.named_face(raw).identifier


def fillet_full_round(self, f1, center, f2, name: str = None):
    """Full-round fillet: consume ``center`` between ``f1`` and ``f2``.

    SolidWorks Full Round. The two side faces stay; the center
    face is replaced by a blend whose radius is half the distance
    between the sides (half the rib thickness when they are
    parallel). ``f1`` and ``f2`` must be planar and parallel.
    The feature is a ``fillet`` node; the evaluator builds the
    cylinder blend on the two center-side seams.
    """
    from kenforma.part import FeatureNode

    side_1 = _parity_face_id(self, f1, method='Part.fillet_full_round')
    mid = _parity_face_id(self, center, method='Part.fillet_full_round')
    side_2 = _parity_face_id(self, f2, method='Part.fillet_full_round')
    node = FeatureNode(
        name=name or self._auto_name('FullRound'),
        kind='fillet',
        params={
            'fillet_kind': 'full_round',
            'f1': side_1,
            'center': mid,
            'f2': side_2,
            'selector': mid,
            'selector_kind': 'full_round',
            'whole_face': False,
        },
    )
    return self._register_feature(node)


FILLET_FULL_ROUND_SPEC = register_feature(FeatureSpec(
    kind='fillet_full_round',
    part_method='fillet_full_round',
    part_builder=fillet_full_round,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=True,
))
