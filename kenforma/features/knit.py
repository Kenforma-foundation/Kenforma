"""
kenforma.features.knit
======================
Self-registering plugin for ``kind='knit'`` (Monolith Burn-Down Wave 8).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def knit(
    self,
    surfaces,
    *,
    solid: bool = False,
    tol=None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Sew surface bodies together (``BRepBuilderAPI_Sewing``).

    ``solid=True`` promotes a closed shell to a solid. A gap
    larger than ``tol`` (default 1e-4 mm) is refused. An open
    shell with ``solid=True`` is refused. More than one closed
    shell is refused. A closed shell plus leftover loose faces
    or open sheets is refused.

        part.knit([s1, s2, s3, s4, s5, s6], solid=True, name='Box')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.surfaces import (
        BODY_KIND_SOLID,
        BODY_KIND_SURFACE,
        DEFAULT_KNIT_TOLERANCE_SI,
        KNIT_NO_SURFACE,
        _finite_nonnegative,
        _refuse_bodiless_operand,
        collect_surface_names,
    )

    names = collect_surface_names(self, surfaces)
    preview = name or self._next_auto_name('Knit')
    for surf_name in names:
        _refuse_bodiless_operand(self, KNIT_NO_SURFACE, preview, surf_name)
    if tol is None:
        tol_si = DEFAULT_KNIT_TOLERANCE_SI
    else:
        tol_si = self._to_si_length(
            tol, _method='Part.knit', _arg_name='tol')
        if tol_si is None or not _finite_nonnegative(tol_si):
            raise ValueError(
                'Part.knit(tol=...) must be a non-negative length.'
            )
    feature_name = name or self._auto_name('Knit')
    node = FeatureNode(
        name=feature_name,
        kind='knit',
        params={
            'surfaces': names,
            'solid': bool(solid),
            'tolerance_si': float(tol_si),
            'body_kind': (
                BODY_KIND_SOLID if solid else BODY_KIND_SURFACE
            ),
        },
    )
    return self._register_feature(node)


def propagate_knit(reg, node, part):
    """Knit sews existing surface faces; it does not mint names."""
    return None


KNIT_SPEC = register_feature(FeatureSpec(
    kind='knit',
    part_method='knit',
    part_builder=knit,
    propagate=propagate_knit,
    occ_eval='kenforma.export._step.surfaces:build_knit',
    format_spec_shipped=True,
    modifies_faces=False,
))
