"""
kenforma.features.thicken
=========================
Self-registering plugin for ``kind='thicken'`` (Monolith Burn-Down Wave 3).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def thicken(
    self,
    target,
    thickness,
    *,
    side: str = 'one',
    flip: bool = False,
    thickness2=None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Thicken a planar sketch or a named planar face into a solid.

    A sketch is a sheet: the profile is swept along the sketch
    normal by ``thickness``. A named face of the current solid
    is thickened the same way and fused (added material).
    ``side`` is ``'one'`` (default, along the face / sketch
    normal), ``'midplane'`` (total thickness T, split T/2 each
    side), or ``'both'`` (T on the first side, T2 on the
    second). ``thickness2`` is T2 and defaults to T.
    ``flip`` reverses the first-side direction.

        part.thicken(profile, 2 * mm, name='Plate')
        part.thicken('Boss.top', 2 * mm, name='Coat')
        part.thicken(profile, 2 * mm, side='both',
                     thickness2=3 * mm, name='Wall')

    A named face of an existing solid may only add material
    outward (``side='one'``, ``flip=False``). Flip, midplane,
    or both on that face is refused — use ``offset_face`` to
    move a face inward. A sketch or open sheet keeps every
    side. ``thickness2`` is only used when ``side='both'``.
    A non-planar face is refused at export. Zero or a negative
    thickness is refused here.
    """
    from kenforma.part import FeatureNode
    from kenforma.part.face_ops import (
        FACE_THICKEN_OUTWARD_ONLY,
        MIN_THICKNESS_SI,
        NONPOSITIVE_THICKNESS,
        NONPOSITIVE_THICKNESS2,
        NO_TARGET,
        THICKNESS2_REQUIRES_BOTH,
        TOO_THIN,
        TOO_THIN2,
        collect_face_ids,
        normalize_thicken_side,
        target_is_sketch,
    )

    thicken_side = normalize_thicken_side(side)
    thickness_si = self._to_si_length(
        thickness, _method='Part.thicken', _arg_name='thickness')
    if (thickness_si is None or not math.isfinite(thickness_si)
            or float(thickness_si) <= 0.0):
        raise ValueError(NONPOSITIVE_THICKNESS)
    if float(thickness_si) < MIN_THICKNESS_SI:
        raise ValueError(TOO_THIN)

    thickness2_si = None
    if thickness2 is not None:
        if thicken_side != 'both':
            raise ValueError(THICKNESS2_REQUIRES_BOTH)
        thickness2_si = self._to_si_length(
            thickness2, _method='Part.thicken',
            _arg_name='thickness2')
        if (thickness2_si is None or not math.isfinite(thickness2_si)
                or float(thickness2_si) <= 0.0):
            raise ValueError(NONPOSITIVE_THICKNESS2)
        if float(thickness2_si) < MIN_THICKNESS_SI:
            raise ValueError(TOO_THIN2)

    params = {
        'thickness_si': float(thickness_si),
        'side': thicken_side,
        'flip': bool(flip),
    }
    if thicken_side == 'both':
        params['thickness2_si'] = (
            float(thickness2_si) if thickness2_si is not None
            else float(thickness_si)
        )
    if target_is_sketch(target):
        feature_name = self._name_planar_feature(
            name, 'Thicken', target,
            refs=(target,), verb='thicken')
        sk = self._require_profile(
            self._resolve_sketch(target),
            _method='Part.thicken', _arg_name='sketch')
        params['sketch'] = sk.name if sk else 'unknown'
    else:
        if target is None:
            raise TypeError(NO_TARGET)
        if bool(flip) or thicken_side in ('midplane', 'both'):
            raise ValueError(FACE_THICKEN_OUTWARD_ONLY.format(
                name=name or 'Thicken'))
        ids = collect_face_ids(self, target, method='thicken')
        feature_name = name or self._auto_name('Thicken')
        params['faces'] = ids
    node = FeatureNode(
        name=feature_name,
        kind='thicken',
        params=params,
    )
    return self._register_feature(node)


def propagate_thicken(reg, node, part):
    """Thicken of a sketch names like an extrude; a face coat too.

    A sketch sheet becomes ``.top`` / ``.bottom`` / ``.side_<i>``
    (or ``.lateral``). A named-face thicken adds the same names on
    the new slab and marks the host face INTERIOR — it is welded
    inside the fuse.
    """
    from kenforma.geometry._propagation import (
        _add,
        _resolve_sketch_n_sides,
        _retire,
        _stem,
    )

    _add(reg, f'{_stem(node)}.top', node.name)
    _add(reg, f'{_stem(node)}.bottom', node.name)
    n_sides = _resolve_sketch_n_sides(node, part)
    if n_sides is not None:
        for i in range(n_sides):
            _add(reg, f'{_stem(node)}.side_{i}', node.name)
    else:
        _add(reg, f'{_stem(node)}.lateral', node.name)
    for ident in (node.params or {}).get('faces') or ():
        _retire(reg, ident, node.name)


THICKEN_SPEC = register_feature(FeatureSpec(
    kind='thicken',
    part_method='thicken',
    part_builder=thicken,
    propagate=propagate_thicken,
    occ_eval='kenforma.export._step.face_ops:build_thicken',
    format_spec_shipped=True,
    modifies_faces=True,
))
