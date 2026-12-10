"""
kenforma.features.fillet
========================
Self-registering plugin for ``kind='fillet'`` (Monolith Burn-Down Wave 20).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import inspect
from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def fillet(
    self,
    face=None,
    radius=None,
    name: Optional[str] = None,
    *,
    sets=None,
    tangent_chain=None,
    later_features_ok: bool = False,
    setback=None,
) -> 'FeatureNode':
    """Round a named face, a named edge, or a list of named edges."""
    if setback is not None:
        raise TypeError(
            "Part.fillet cannot apply a vertex setback: OpenCASCADE's "
            "BRepFilletAPI_MakeFillet has no setback-distance API. The "
            "vertex blend, when three filleted edges meet, is computed "
            "from the incoming radii only. See the Later row "
            "Variable/face fillet setbacks."
        )
    return self._round_edges_of_face(
        face,
        size=radius,
        name=name,
        kind='fillet',
        size_arg='radius',
        size_key='radius_si',
        prefix='Fillet',
        method='Part.fillet',
        later_features_ok=later_features_ok,
        sets=sets,
        tangent_chain=tangent_chain,
        call_frame=inspect.currentframe().f_back,
    )


def propagate_fillet_plugin(reg, node, part):
    """Propagate named faces for ``kind='fillet'``."""
    from kenforma.geometry._propagation import propagate_rounding

    return propagate_rounding(reg, node, part)


def eval_fillet(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='fillet'``."""
    return evaluator._apply_rounding(node, params, current_solid)


FILLET_SPEC = register_feature(FeatureSpec(
    kind='fillet',
    part_method='fillet',
    part_builder=fillet,
    propagate=propagate_fillet_plugin,
    occ_eval='kenforma.features.fillet:eval_fillet',
    format_spec_shipped=True,
    modifies_faces=True,
))
