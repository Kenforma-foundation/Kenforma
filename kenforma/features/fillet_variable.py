"""
kenforma.features.fillet_variable
=================================
Self-registering plugin for ``kind='fillet_variable'`` (Monolith Burn-Down Wave 20).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def fillet_variable(
    self,
    edge=None,
    radii=None,
    name: Optional[str] = None,
    *,
    propagate_tangent: bool = False,
    chord_width=None,
    fillet_shape: str = 'rational',
) -> 'FeatureNode':
    """Round one named edge (or its G1 tangent chain) with a variable radius or chord-width law."""
    from kenforma.part import FeatureNode
    from kenforma.part._fillet_variable import (
        FILLET_SHAPE_INVALID,
        KIND,
        NEEDS_RADII,
        NEEDS_RADII_OR_CHORD,
        PREFIX,
        VALID_FILLET_SHAPES,
        parse_chord_width,
        parse_radii,
        refuse_live_geometry,
        resolve_edge,
    )

    if fillet_shape not in VALID_FILLET_SHAPES:
        raise ValueError(FILLET_SHAPE_INVALID)
    if radii is None and chord_width is None:
        raise TypeError(NEEDS_RADII)
    if radii is not None and chord_width is not None:
        raise TypeError(NEEDS_RADII_OR_CHORD)

    ident = resolve_edge(self, edge)
    is_chord = chord_width is not None
    stations = (
        parse_chord_width(self, chord_width)
        if is_chord
        else parse_radii(self, radii)
    )
    refuse_live_geometry(
        self,
        ident,
        stations,
        propagate_tangent=propagate_tangent,
        is_chord_width=is_chord,
    )

    params = {
        'selector': ident,
        'selectors': [ident],
        'selector_kind': 'edge',
        'whole_face': False,
        'radii': stations,
    }
    if propagate_tangent:
        params['propagate_tangent'] = True
    if is_chord:
        params['is_chord_width'] = True
    if fillet_shape != 'rational':
        params['fillet_shape'] = fillet_shape
    node = FeatureNode(
        name=name or self._auto_name(PREFIX),
        kind=KIND,
        params=params,
    )
    return self._register_feature(node)


def propagate_fillet_variable_plugin(reg, node, part):
    """Propagate named faces for ``kind='fillet_variable'``."""
    from kenforma.geometry._propagation import propagate_rounding

    return propagate_rounding(reg, node, part)


def eval_fillet_variable(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='fillet_variable'``."""
    return evaluator._apply_rounding(node, params, current_solid)


FILLET_VARIABLE_SPEC = register_feature(FeatureSpec(
    kind='fillet_variable',
    part_method='fillet_variable',
    part_builder=fillet_variable,
    propagate=propagate_fillet_variable_plugin,
    occ_eval='kenforma.features.fillet_variable:eval_fillet_variable',
    format_spec_shipped=True,
    modifies_faces=True,
))
