"""
kenforma.features.fillet_faces
==============================
Self-registering plugin for ``Part.fillet_faces`` (Monolith Burn-Down Wave 12).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math

from kenforma.features.registry import FeatureSpec, register_feature


def fillet_faces(self, set1, set2, r, name: str = None):
    """Face-face fillet between two face sets at radius ``r``.

    SolidWorks face fillet. Shared edges between the two sets are
    rounded with the existing constant-radius fillet builder.
    """
    from kenforma.part import FeatureNode
    from kenforma.part.face_ops import collect_face_ids

    faces_1 = collect_face_ids(self, set1, method='fillet_faces')
    faces_2 = collect_face_ids(self, set2, method='fillet_faces')
    radius_si = self._to_si_length(
        r, _arg_name='r', _method='Part.fillet_faces')
    if radius_si is None or not math.isfinite(radius_si) or radius_si <= 0.0:
        raise ValueError(
            f'Part.fillet_faces(r=...) must be positive, got {r}.'
        )
    node = FeatureNode(
        name=name or self._auto_name('FaceFillet'),
        kind='fillet',
        params={
            'fillet_kind': 'faces',
            'set1': list(faces_1),
            'set2': list(faces_2),
            'radius_si': float(radius_si),
            'selector': faces_1[0],
            'selector_kind': 'faces',
            'whole_face': False,
        },
    )
    return self._register_feature(node)


FILLET_FACES_SPEC = register_feature(FeatureSpec(
    kind='fillet_faces',
    part_method='fillet_faces',
    part_builder=fillet_faces,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=True,
))
