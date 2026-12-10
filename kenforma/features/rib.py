"""
kenforma.features.rib
=====================
Self-registering plugin for ``kind='rib'`` (pilot vertical slice).

Pure Python — zero OCC, PyQt6, or OpenGL imports. Backend hooks
(``occ_eval``, ``sdf_emit``) are resolved lazily by the evaluator and
viewport compiler when needed.
"""

from __future__ import annotations

import math
from typing import Callable, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature


def rib(
    self,
    sketch_or_func: Union[object, Callable],
    thickness,
    *,
    thickness_side: str = 'midplane',
    direction: str = 'parallel',
    flip: bool = False,
    fill_flip: bool = False,
    name: Optional[str] = None,
):
    """Add a rib from an open sketch, fused into the existing body.

    SolidWorks-style: the open profile is thickened (one side,
    both sides, or mid-plane) and extruded parallel or normal to
    the sketch until it meets the bounding faces of the current
    solid. A profile that does not reach a face raises at export
    rather than leaving the solid unchanged.

    Parameters
    ----------
    sketch_or_func : Sketch or callable
        An open profile — a line, an open chain of lines, or an
        open arc. A closed loop is a section; use
        :meth:`extrude`.
    thickness : Quantity
        Rib thickness. ``midplane`` is SolidWorks Both sides:
        this value is the total thickness, split equally about
        the profile. ``both`` is the stored 2T API (T on each
        side). ``one`` puts it all on one side.
    thickness_side : {'one', 'both', 'midplane'}
        Where the thickness sits relative to the profile.
    direction : {'parallel', 'normal'}
        ``parallel`` thickens along the sketch normal and fills
        in the sketch plane (a gusset). ``normal`` thickens in
        the sketch plane and fills along the sketch normal
        (a web).
    flip : bool
        For ``thickness_side='one'``, put the thickness on the
        opposite side. Does not choose the fill direction.
    fill_flip : bool
        When both fill rays miss or hit equally, take the
        opposite fill. Independent of ``flip``.
    name : str, optional
        Feature name. Auto-generated as ``Rib1`` if omitted.
    """
    from kenforma.part import FeatureNode
    from kenforma.part.rib import (
        CLOSED_PROFILE,
        MIN_THICKNESS_SI,
        NONPOSITIVE_THICKNESS,
        TOO_THIN,
        normalize_direction,
        normalize_thickness_side,
        sketch_is_closed_rib_profile,
    )

    side = normalize_thickness_side(thickness_side)
    rib_dir = normalize_direction(direction)
    thickness_si = self._to_si_length(
        thickness, _method='Part.rib', _arg_name='thickness')
    if (thickness_si is None or not math.isfinite(thickness_si)
            or float(thickness_si) <= 0.0):
        raise ValueError(NONPOSITIVE_THICKNESS)
    if float(thickness_si) < MIN_THICKNESS_SI:
        raise ValueError(TOO_THIN)

    feature_name = self._name_planar_feature(
        name, 'Rib', sketch_or_func,
        refs=(sketch_or_func,), verb='rib')
    sk = self._require_profile(
        self._resolve_sketch(sketch_or_func),
        _method='Part.rib', _arg_name='sketch')
    if sketch_is_closed_rib_profile(sk):
        raise ValueError(CLOSED_PROFILE)

    node = FeatureNode(
        name=feature_name,
        kind='rib',
        params={
            'sketch': sk.name if sk else 'unknown',
            'thickness_si': float(thickness_si),
            'thickness_side': side,
            'direction': rib_dir,
            'flip': bool(flip),
            'fill_flip': bool(fill_flip),
        },
    )
    return self._register_feature(node)


def propagate_rib(reg, node, part) -> None:
    """A rib names top, bottom, and one ``side_i`` per profile segment."""
    from kenforma.geometry._propagation import _add, _stem
    from kenforma.part.rib import rib_n_sides

    _add(reg, f'{_stem(node)}.top', node.name)
    _add(reg, f'{_stem(node)}.bottom', node.name)
    for i in range(rib_n_sides(node, part)):
        _add(reg, f'{_stem(node)}.side_{i}', node.name)


RIB_SPEC = register_feature(FeatureSpec(
    kind='rib',
    part_method='rib',
    part_builder=rib,
    propagate=propagate_rib,
    occ_eval='kenforma.export._step.rib:eval_rib',
    sdf_emit='kenforma.ui.gl.compiler:_emit_rib_feature',
    format_spec_shipped=True,
    modifies_faces=False,
))
