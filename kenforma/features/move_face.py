"""
kenforma.features.move_face
===========================
Self-registering plugin for ``kind='move_face'`` (Monolith Burn-Down Wave 6).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def move_face(
    self,
    faces,
    translate,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Translate named planar face(s) of the current solid.

    ``translate`` is a world-XYZ triple of length Quantities.
    This slice moves a planar face along its normal only.
    A positive normal component adds material; a negative one
    removes it. An oblique or in-plane vector is refused at
    export (S5).

        part.move_face(
            'Boss.top', (0 * mm, 0 * mm, 2 * mm), name='Raise')
        part.move_face(['Boss.top'], (0 * mm, 0 * mm, -2 * mm))

    A zero or below-minimum vector, a bare float, or an
    unknown face is refused here. A non-planar face is
    refused at export.
    """
    from kenforma.part import FeatureNode
    from kenforma.part.face_ops import (
        MIN_THICKNESS_SI,
        TOO_SMALL_TRANSLATE,
        ZERO_TRANSLATE,
        collect_face_ids,
    )

    label = name or 'MoveFace'
    if isinstance(translate, (list, tuple)) and len(translate) == 3:
        translate_si = tuple(
            self._to_si_length(
                component, _method='Part.move_face',
                _arg_name='translate')
            for component in translate
        )
    else:
        self._to_si_length(
            translate, _method='Part.move_face',
            _arg_name='translate')
        raise TypeError(
            "Part.move_face(translate=...) needs a point of "
            "three length Quantities, got "
            f"{type(translate).__name__}."
        )

    comps = []
    for raw in translate_si:
        if raw is None:
            raise ValueError(ZERO_TRANSLATE.format(name=label))
        component = float(raw)
        if not math.isfinite(component):
            raise ValueError(ZERO_TRANSLATE.format(name=label))
        comps.append(component)
    mag = math.sqrt(sum(c * c for c in comps))
    if mag == 0.0:
        raise ValueError(ZERO_TRANSLATE.format(name=label))
    if mag < MIN_THICKNESS_SI:
        raise ValueError(TOO_SMALL_TRANSLATE.format(name=label))
    translate_si = tuple(comps)

    ids = collect_face_ids(self, faces, method='move_face')
    feature_name = name or self._auto_name('MoveFace')
    node = FeatureNode(
        name=feature_name,
        kind='move_face',
        params={
            'faces': ids,
            'translate_si': [float(c) for c in translate_si],
        },
    )
    return self._register_feature(node)


def propagate_move_face(reg, node, part):
    """Move keeps host names; a cut re-asserts them on the tool face."""
    return list((node.params or {}).get('faces') or ())


MOVE_FACE_SPEC = register_feature(FeatureSpec(
    kind='move_face',
    part_method='move_face',
    part_builder=move_face,
    propagate=propagate_move_face,
    occ_eval='kenforma.export._step.face_ops:build_move_face',
    format_spec_shipped=True,
    modifies_faces=True,
))
