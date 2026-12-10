"""
kenforma.features.chamfer
=========================
Self-registering plugin for ``kind='chamfer'`` (Monolith Burn-Down Wave 20).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def chamfer(
    self,
    face=None,
    distance=None,
    name: Optional[str] = None,
    *,
    distance2=None,
    angle=None,
    flip: bool = False,
    later_features_ok: bool = False,
) -> 'FeatureNode':
    """Chamfer a named face, a named edge, or a list of named edges."""
    return self._round_edges_of_face(
        face,
        size=distance,
        name=name,
        kind='chamfer',
        size_arg='distance',
        size_key='distance_si',
        prefix='Chamfer',
        method='Part.chamfer',
        later_features_ok=later_features_ok,
        distance2=distance2,
        angle=angle,
        flip=flip,
        call_frame=inspect.currentframe().f_back,
    )


def propagate_chamfer_plugin(reg, node, part):
    """Propagate named faces for ``kind='chamfer'``."""
    from kenforma.geometry._propagation import propagate_rounding

    return propagate_rounding(reg, node, part)


def eval_chamfer(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='chamfer'``."""
    return evaluator._apply_rounding(node, params, current_solid)


CHAMFER_SPEC = register_feature(FeatureSpec(
    kind='chamfer',
    part_method='chamfer',
    part_builder=chamfer,
    propagate=propagate_chamfer_plugin,
    occ_eval='kenforma.features.chamfer:eval_chamfer',
    format_spec_shipped=True,
    modifies_faces=True,
))
