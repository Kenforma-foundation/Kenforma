"""
kenforma.features.wrap
======================
Self-registering plugin for ``kind='wrap'`` (Monolith Burn-Down Wave 3).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def wrap(
    self,
    sk,
    face,
    mode='emboss',
    depth=None,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Wrap a closed sketch onto a cylindrical face.

    ``mode`` is ``'emboss'`` (add material) or ``'deboss'``
    (remove material).
    The sketch ``(x, y)`` chart maps to cylinder parametric
    space ``(s, z)`` — arc length and axial distance — and
    the region is offset by ``depth``.

        part.wrap(stamp, 'Boss.lateral', depth=1 * mm)
        part.wrap(
            stamp, 'Boss.lateral', mode='deboss',
            depth=0.5 * mm, name='Stamp')

    A non-cylindrical face, a sketch larger than the
    unwrapped face, and a missing OpenCASCADE install are
    refused at export. Depth, mode, and an open sketch are
    refused here.
    """
    from kenforma.part import FeatureNode
    from kenforma.part.face_ops import collect_face_ids
    from kenforma.part.wrap import (
        MANY_FACES,
        NO_FACE,
        NO_SKETCH,
        NONPOSITIVE_DEPTH,
        OPEN_SKETCH,
        normalize_wrap_mode,
        wrap_sketch_is_open,
    )

    if depth is None and hasattr(mode, 'to'):
        depth = mode
        mode = 'emboss'
    wrap_mode = normalize_wrap_mode(mode)
    if depth is None:
        raise TypeError(
            "Part.wrap(depth=...) requires a length Quantity "
            "(e.g. 1.0 * mm), got NoneType."
        )
    depth_si = self._to_si_length(
        depth, _method='Part.wrap', _arg_name='depth')
    if (depth_si is None or not math.isfinite(depth_si)
            or float(depth_si) <= 0.0):
        raise ValueError(NONPOSITIVE_DEPTH)

    resolved = self._resolve_sketch(sk)
    if resolved is None:
        raise TypeError(NO_SKETCH.format(type_name=type(sk).__name__))
    self._require_profile(
        resolved, _method='Part.wrap', _arg_name='sk')
    if wrap_sketch_is_open(resolved):
        raise ValueError(OPEN_SKETCH)

    if face is None:
        raise TypeError(NO_FACE)
    ids = collect_face_ids(self, face, method='wrap')
    if len(ids) != 1:
        raise ValueError(MANY_FACES)
    feature_name = name or self._auto_name('Wrap')
    node = FeatureNode(
        name=feature_name,
        kind='wrap',
        params={
            'sketch': resolved.name,
            'face': ids[0],
            'faces': ids,
            'mode': wrap_mode,
            'depth_si': float(depth_si),
        },
    )
    return self._register_feature(node)


def propagate_wrap(reg, node, part):
    """Wrap keeps the host cylindrical face; it does not rename it.

    Emboss and deboss raise or cut a patch on that face. The
    identifier stays so a later dimension or fillet still finds
    ``Boss.lateral``. Registered so the kind is handled rather
    than landing in ``reg._skipped_kinds``.
    """
    return None


WRAP_SPEC = register_feature(FeatureSpec(
    kind='wrap',
    part_method='wrap',
    part_builder=wrap,
    propagate=propagate_wrap,
    occ_eval='kenforma.export._step.wrap:build_wrap',
    format_spec_shipped=True,
    modifies_faces=True,
))
