"""
kenforma.features.cut_revolve
=============================
Self-registering plugin for ``Part.cut_revolve`` (Monolith Burn-Down Wave 19).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def cut_revolve(
    self,
    sketch: object,
    name: Optional[str] = None,
    angle: object = None,
    axis: object = None,
    thin: object = None,
    angle2: object = None,
) -> 'FeatureNode':
    """Subtract a revolved profile from the current body.

    Identical to ``revolve()`` but registers as ``hollow=True``.
    """
    if self._lookup_wrapped(sketch) is not None:
        feature_name = name or self._next_auto_name('Revolve')
        self._refuse_wrapped(
            sketch, feature=feature_name, verb='cut_revolve')
    node = self.revolve(
        sketch, name=name, angle=angle, axis=axis,
        thin=thin, angle2=angle2)
    node.params['hollow'] = True
    node.kind = 'revolve'
    return node


CUT_REVOLVE_SPEC = register_feature(FeatureSpec(
    kind='cut_revolve',
    part_method='cut_revolve',
    part_builder=cut_revolve,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
