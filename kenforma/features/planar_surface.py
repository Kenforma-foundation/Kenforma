"""
kenforma.features.planar_surface
================================
Self-registering plugin for ``kind='planar_surface'`` (Monolith Burn-Down Wave 7).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING, Union

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode
    from kenforma.sketch import Sketch


def planar_surface(
    self,
    sketch_or_func: Union['Sketch', object],
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Fill a closed planar sketch profile with a flat surface body.

    The profile must be closed and have exactly one outer
    boundary. A loop inside it is a hole in the surface. An open
    chain, a crossing, or a self-crossing loop is refused at build
    with the same error ``extrude`` gives. Two disjoint outer
    loops (or an island inside a hole) are refused at build with
    ``PLANAR_SURFACE_MANY_FACES``. The result is a surface body of
    one face named ``<name>.face``, with no thickness, not a
    solid. Use it to cap an open surface body before
    ``knit(solid=True)``.

        part.planar_surface(outline, name='Cap')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.surfaces import BODY_KIND_SURFACE, NO_PLANAR_SKETCH

    if sketch_or_func is None:
        raise TypeError(NO_PLANAR_SKETCH)
    feature_name = self._name_planar_feature(
        name, 'PlanarSurface', sketch_or_func,
        refs=(sketch_or_func,), verb='planar_surface')
    sk = self._resolve_sketch(sketch_or_func)
    if sk is None:
        raise TypeError(NO_PLANAR_SKETCH)
    self._require_profile(
        sk, _method='Part.planar_surface', _arg_name='sketch')

    node = FeatureNode(
        name=feature_name,
        kind='planar_surface',
        params={
            'sketch': sk.name if sk else 'unknown',
            'body_kind': BODY_KIND_SURFACE,
        },
    )
    return self._register_feature(node)


def propagate_planar_surface(reg, node, part):
    """A planar surface mints one face. The solid keeps its names."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.face', node.name)


PLANAR_SURFACE_SPEC = register_feature(FeatureSpec(
    kind='planar_surface',
    part_method='planar_surface',
    part_builder=planar_surface,
    propagate=propagate_planar_surface,
    occ_eval='kenforma.export._step.surfaces:build_planar_surface',
    format_spec_shipped=True,
    modifies_faces=False,
))
