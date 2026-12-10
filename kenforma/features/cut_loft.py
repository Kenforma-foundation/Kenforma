"""
kenforma.features.cut_loft
==========================
Self-registering plugin for ``Part.cut_loft`` (Monolith Burn-Down Wave 19).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def cut_loft(
    self,
    *sketches,
    name: Optional[str] = None,
    guides=None,
    smooth=None,
    continuity=None,
    max_degree=None,
    parametrisation=None,
    connectors=None,
    centerline=None,
) -> 'FeatureNode':
    """Subtract a lofted solid from the current body.

    Same arguments as ``loft()``. Registers as ``kind='loft'`` with
    ``hollow=True``.
    """
    prev = getattr(self, '_cut_loft_pending', False)
    self._cut_loft_pending = True
    try:
        node = self.loft(
            *sketches,
            name=name,
            guides=guides,
            smooth=smooth,
            continuity=continuity,
            max_degree=max_degree,
            parametrisation=parametrisation,
            connectors=connectors,
            centerline=centerline,
        )
    finally:
        self._cut_loft_pending = prev
    node.kind = 'loft'
    return node


CUT_LOFT_SPEC = register_feature(FeatureSpec(
    kind='cut_loft',
    part_method='cut_loft',
    part_builder=cut_loft,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
