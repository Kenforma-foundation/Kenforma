"""First-class ``Part.subd_hull(...)`` mixin for native watertight Sub-D crease hulls.

Accepts ``pint`` Quantity tuples (e.g. ``(100*mm, 0*mm, 0*mm)``) or plain float
coordinates (interpreted in SI meters), executes exact semi-sharp Creased
Catmull-Clark subdivision, and registers a ``subd_hull`` ``FeatureNode`` on the
Part so downstream OCC STEP export, GLB export, and DFM / weld-distortion
analyses work out of the box.

Zero eager OCC, PyQt6, or OpenGL imports.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np

from kenforma.geometry.subd_crease import (
    SubDMeshResult,
    subdivide_creased_catmull_clark,
)
from kenforma.part._part_models import FeatureNode, FeatureStatus


def _coord_to_meters(val: Any) -> float:
    """Convert a pint Quantity length or plain float (SI meters) to float meters."""
    if hasattr(val, 'to') and hasattr(val, 'magnitude'):
        return float(val.to('meter').magnitude)
    return float(val)


def _normalize_vertices_si(vertices: Sequence[Sequence[Any]] | np.ndarray) -> np.ndarray:
    """Normalize vertex coordinates (pint Quantities or float meters) to (N, 3) float64 meters."""
    if isinstance(vertices, np.ndarray) and np.issubdtype(vertices.dtype, np.number):
        arr = np.asarray(vertices, dtype=np.float64)
        if arr.ndim != 2 or arr.shape[1] != 3:
            raise ValueError(f'vertices must have shape (N, 3), got {arr.shape}')
        return arr

    rows: list[tuple[float, float, float]] = []
    for pt in vertices:
        if len(pt) != 3:
            raise ValueError(f'Each vertex must have 3 coordinates, got {len(pt)}')
        rows.append((_coord_to_meters(pt[0]), _coord_to_meters(pt[1]), _coord_to_meters(pt[2])))
    if len(rows) < 3:
        raise ValueError('subd_hull requires at least 3 vertices')
    return np.asarray(rows, dtype=np.float64)


class PartSubdMixin:
    """Mixin adding ``Part.subd_hull(...)`` to ``kenforma.part.Part``."""

    def subd_hull(
        self,
        vertices: Sequence[Sequence[Any]] | np.ndarray,
        faces: Sequence[Sequence[int]],
        edge_creases: Mapping[tuple[int, int], float] | Sequence[tuple[int, int, float]] | None = None,
        subdivisions: int = 2,
        symmetry_plane: str | None = None,
        to_brep: bool = True,
        name: str = 'SubDHull',
    ) -> FeatureNode:
        """Create and register a watertight Creased Catmull-Clark Sub-D hull feature.

        Parameters
        ----------
        vertices:
            Sequence of ``(x, y, z)`` points as ``pint`` length Quantities or
            plain float coordinates in SI meters.
        faces:
            Polygon face index tuples (quads, triangles, or n-gons).
        edge_creases:
            Optional mapping ``{(u, v): weight}`` or sequence ``[(u, v, weight)]``
            with crease weights in ``[0.0, 1.0]`` (``1.0`` sharp, ``0.0`` smooth,
            ``0 < w < 1`` semi-sharp).
        subdivisions:
            Number of Catmull-Clark refinement levels (default ``2``).
        symmetry_plane:
            Optional centerline mirror plane: ``"XZ"``, ``"XY"``, ``"YZ"``, or ``None``.
        to_brep:
            When ``True`` (default), OCC evaluation sews the limit patches into
            a watertight ``TopoDS_Solid``; when ``False``, returns the sewn shell.
        name:
            Feature name registered in the part's feature tree.
        """
        verts_si = _normalize_vertices_si(vertices)
        face_tuples = tuple(tuple(int(i) for i in f) for f in faces)
        subd_result: SubDMeshResult = subdivide_creased_catmull_clark(
            verts_si,
            face_tuples,
            edge_creases=edge_creases,
            subdivisions=int(subdivisions),
            symmetry_plane=symmetry_plane,
        )

        feat_name = str(name) if name else self._next_auto_name('SubDHull')
        node = FeatureNode(
            name=feat_name,
            kind='subd_hull',
            params={
                'vertices': tuple(tuple(float(c) for c in row) for row in verts_si),
                'faces': face_tuples,
                'edge_creases': dict(subd_result.edge_creases),
                'subdivisions': int(subdivisions),
                'symmetry_plane': symmetry_plane,
                'to_brep': bool(to_brep),
                'subd_result': subd_result,
                'bbox_si': (subd_result.bbox_min, subd_result.bbox_max),
                'is_watertight': subd_result.is_watertight,
                'patch_count': len(subd_result.quad_patches),
            },
            status=FeatureStatus.COMPUTED,
        )
        return self._register_feature(node)


__all__ = ['PartSubdMixin']
