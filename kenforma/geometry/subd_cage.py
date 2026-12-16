"""Fluent ``SubDCage`` modeling operations with semantic face tagging.

Provides ``inset_faces``, ``extrude_faces``, ``tag_faces``, ``crease_edges``,
and ``subdivide`` so stylists and engineers can build recessed grilles,
headlight pockets, and cleanly bounded glass panes in ~30 lines of Python,
with tags propagated through Catmull-Clark subdivision to GLB and STEP.

Pure Python + NumPy — zero OCC, PyQt6, or OpenGL imports.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import numpy as np

from kenforma.geometry.subd_crease import (
    SubDMeshResult,
    subdivide_creased_catmull_clark,
)


def _canon_edge(u: int, v: int) -> tuple[int, int]:
    return (u, v) if u < v else (v, u)


def _val_to_meters(val: Any, default_scale: float) -> float:
    if hasattr(val, 'to') and hasattr(val, 'magnitude'):
        return float(val.to('meter').magnitude)
    return float(val) * default_scale


def _as_face_id_list(face_ids: int | Sequence[int]) -> list[int]:
    if isinstance(face_ids, (int, np.integer)):
        return [int(face_ids)]
    return [int(i) for i in face_ids]


class SubDCage:
    """Fluent polygonal control cage supporting inset, extrude, crease, and tag ops."""

    def __init__(
        self,
        vertices: Sequence[Sequence[Any]] | np.ndarray,
        faces: Sequence[Sequence[int]],
        edge_creases: Mapping[tuple[int, int], float] | Sequence[tuple[int, int, float]] | None = None,
        face_tags: Mapping[int, str] | None = None,
        *,
        units: str = 'mm',
    ) -> None:
        unit_key = str(units).strip().lower()
        if unit_key in ('mm', 'millimeter', 'millimeters'):
            scale = 1e-3
        elif unit_key in ('m', 'meter', 'meters'):
            scale = 1.0
        else:
            raise ValueError(f"Unsupported units {units!r}; expected 'mm' or 'm'")

        verts: list[np.ndarray] = []
        for pt in vertices:
            if len(pt) != 3:
                raise ValueError(f'Each vertex must have 3 coordinates, got {len(pt)}')
            verts.append(
                np.array(
                    [
                        _val_to_meters(pt[0], scale),
                        _val_to_meters(pt[1], scale),
                        _val_to_meters(pt[2], scale),
                    ],
                    dtype=np.float64,
                )
            )
        if len(verts) < 3:
            raise ValueError('SubDCage requires at least 3 vertices')
        if not faces:
            raise ValueError('SubDCage requires at least 1 face')

        self._verts: list[np.ndarray] = verts
        self._faces: list[tuple[int, ...]] = [tuple(int(i) for i in f) for f in faces]
        self._edge_creases: dict[tuple[int, int], float] = {}
        if edge_creases is not None:
            items = (
                ((int(k[0]), int(k[1]), float(w)) for k, w in edge_creases.items())
                if isinstance(edge_creases, Mapping)
                else ((int(u), int(v), float(w)) for u, v, w in edge_creases)
            )
            for u, v, w in items:
                if u != v and w > 0.0:
                    e = _canon_edge(u, v)
                    self._edge_creases[e] = max(self._edge_creases.get(e, 0.0), min(w, 1.0))

        self._face_tags: dict[int, str] = {}
        if face_tags is not None:
            for fi, tag in face_tags.items():
                if tag is not None:
                    self._face_tags[int(fi)] = str(tag)

        self._last_inset_faces: list[int] = []
        self._last_inset_ring_faces: list[int] = []
        self._last_extruded_faces: list[int] = []

    @classmethod
    def from_box(
        cls,
        lx_mm: float,
        ly_mm: float,
        lz_mm: float,
        *,
        origin_mm: tuple[float, float, float] = (0.0, 0.0, 0.0),
        tag: str | None = None,
    ) -> SubDCage:
        """Create a closed 6-face quad box control cage in millimeters.

        Face order: ``0: -Z (bottom)``, ``1: +Z (top)``, ``2: -Y (front)``,
        ``3: +Y (back)``, ``4: +X (right)``, ``5: -X (left)``.
        """
        ox, oy, oz = (float(origin_mm[0]), float(origin_mm[1]), float(origin_mm[2]))
        verts = [
            (ox, oy, oz),
            (ox + lx_mm, oy, oz),
            (ox + lx_mm, oy + ly_mm, oz),
            (ox, oy + ly_mm, oz),
            (ox, oy, oz + lz_mm),
            (ox + lx_mm, oy, oz + lz_mm),
            (ox + lx_mm, oy + ly_mm, oz + lz_mm),
            (ox, oy + ly_mm, oz + lz_mm),
        ]
        faces = [
            (0, 3, 2, 1),  # 0: bottom (-Z)
            (4, 5, 6, 7),  # 1: top (+Z)
            (0, 1, 5, 4),  # 2: front (-Y)
            (2, 3, 7, 6),  # 3: back (+Y)
            (1, 2, 6, 5),  # 4: right (+X)
            (3, 0, 4, 7),  # 5: left (-X)
        ]
        ftags = {i: str(tag) for i in range(6)} if tag is not None else None
        return cls(verts, faces, face_tags=ftags, units='mm')

    @property
    def vertices_m(self) -> np.ndarray:
        """Return control cage vertices as an ``(N, 3)`` float64 array in SI meters."""
        return np.asarray(self._verts, dtype=np.float64)

    @property
    def faces(self) -> tuple[tuple[int, ...], ...]:
        return tuple(self._faces)

    @property
    def edge_creases(self) -> dict[tuple[int, int], float]:
        return dict(self._edge_creases)

    @property
    def face_tags(self) -> dict[int, str]:
        return dict(self._face_tags)

    @property
    def last_inset_faces(self) -> tuple[int, ...]:
        return tuple(self._last_inset_faces)

    @property
    def last_inset_ring_faces(self) -> tuple[int, ...]:
        return tuple(self._last_inset_ring_faces)

    @property
    def last_extruded_faces(self) -> tuple[int, ...]:
        return tuple(self._last_extruded_faces)

    def faces_with_tag(self, material_tag: str) -> list[int]:
        """Return sorted face indices carrying ``material_tag``."""
        target = str(material_tag)
        return sorted(fi for fi, t in self._face_tags.items() if t == target)

    def _validate_face_ids(self, face_ids: int | Sequence[int]) -> list[int]:
        ids = _as_face_id_list(face_ids)
        n = len(self._faces)
        for fi in ids:
            if fi < 0 or fi >= n:
                raise IndexError(f'Face index {fi} out of range [0, {n - 1}]')
        return ids

    def _face_unit_normal(self, face: tuple[int, ...]) -> np.ndarray:
        pts = [self._verts[i] for i in face]
        acc = np.zeros(3, dtype=np.float64)
        for i in range(1, len(pts) - 1):
            acc += np.cross(pts[i] - pts[0], pts[i + 1] - pts[0])
        nlen = float(np.linalg.norm(acc))
        if nlen <= 1e-12:
            return np.array([0.0, 0.0, 1.0], dtype=np.float64)
        return acc / nlen

    def tag_faces(
        self,
        face_ids: int | Sequence[int],
        material_tag: str = 'glass_lens',
    ) -> SubDCage:
        """Assign semantic ``material_tag`` to every face in ``face_ids``."""
        ids = self._validate_face_ids(face_ids)
        tag = str(material_tag)
        for fi in ids:
            self._face_tags[fi] = tag
        return self

    def crease_edges(
        self,
        edges: Sequence[tuple[int, int]],
        weight: float = 1.0,
    ) -> SubDCage:
        """Set crease sharpness ``weight`` in ``[0.0, 1.0]`` on the given edges."""
        w = min(max(float(weight), 0.0), 1.0)
        for u, v in edges:
            e = _canon_edge(int(u), int(v))
            if w <= 0.0:
                self._edge_creases.pop(e, None)
            else:
                self._edge_creases[e] = w
        return self

    def inset_faces(
        self,
        face_ids: int | Sequence[int],
        distance_mm: Any,
        tag: str | None = None,
        *,
        ring_tag: str | None = None,
        inner_tag: str | None = None,
    ) -> SubDCage:
        """Inset each target face inward by ``distance_mm``, preserving face IDs.

        Each target face ``fi`` becomes the inner inset polygon (so chaining
        ``cage.inset_faces([fi], ..., tag='grille_bezel').extrude_faces([fi], ..., tag='grille_mesh')``
        tags the outer bevel/ring quads with ``'grille_bezel'`` while leaving
        the inner face ready for ``extrude_faces``). Pass explicit ``ring_tag``
        and/or ``inner_tag`` to tag both independently.
        """
        dist_m = _val_to_meters(distance_mm, 1e-3)
        if dist_m <= 0.0:
            raise ValueError(f'inset distance_mm must be > 0, got {distance_mm!r}')
        ids = self._validate_face_ids(face_ids)
        self._last_inset_faces = list(ids)
        self._last_inset_ring_faces = []

        eff_ring_tag = str(ring_tag) if ring_tag is not None else (str(tag) if tag is not None else None)
        eff_inner_tag = str(inner_tag) if inner_tag is not None else None

        for fi in ids:
            face = self._faces[fi]
            k = len(face)
            pts = np.asarray([self._verts[idx] for idx in face], dtype=np.float64)
            centroid = pts.mean(axis=0)
            old_tag = self._face_tags.get(fi)

            inner_ids: list[int] = []
            for p in pts:
                vec = centroid - p
                d = float(np.linalg.norm(vec))
                if d <= 1e-12:
                    new_pt = p.copy()
                else:
                    step = min(dist_m, 0.92 * d)
                    new_pt = p + (vec / d) * step
                inner_ids.append(len(self._verts))
                self._verts.append(new_pt)

            # Inner face replaces fi in-place; surrounding bevel/ring quads are appended
            self._faces[fi] = tuple(inner_ids)
            if eff_inner_tag is not None:
                self._face_tags[fi] = eff_inner_tag

            quad_tag = eff_ring_tag if eff_ring_tag is not None else old_tag
            for i in range(k):
                v0 = face[i]
                v1 = face[(i + 1) % k]
                u0 = inner_ids[i]
                u1 = inner_ids[(i + 1) % k]
                quad_idx = len(self._faces)
                self._faces.append((v0, v1, u1, u0))
                self._last_inset_ring_faces.append(quad_idx)
                if quad_tag is not None:
                    self._face_tags[quad_idx] = quad_tag

        return self

    def extrude_faces(
        self,
        face_ids: int | Sequence[int],
        offset_vec_mm: Sequence[Any] | Any,
        crease: float = 1.0,
        tag: str | None = None,
    ) -> SubDCage:
        """Extrude each target face by ``offset_vec_mm`` (3-vector or scalar normal).

        Each target face ``fi`` becomes the extruded cap face, while ``k``
        side-wall quads are appended. When ``crease > 0.0``, rim, cap, and
        vertical corner edges receive that sharpness weight.
        """
        ids = self._validate_face_ids(face_ids)
        c_weight = min(max(float(crease), 0.0), 1.0)
        is_vec = isinstance(offset_vec_mm, (tuple, list, np.ndarray)) and len(offset_vec_mm) == 3
        if is_vec:
            vec_m = np.array(
                [
                    _val_to_meters(offset_vec_mm[0], 1e-3),
                    _val_to_meters(offset_vec_mm[1], 1e-3),
                    _val_to_meters(offset_vec_mm[2], 1e-3),
                ],
                dtype=np.float64,
            )
            scalar_m = None
        else:
            vec_m = None
            scalar_m = _val_to_meters(offset_vec_mm, 1e-3)

        self._last_extruded_faces = list(ids)

        for fi in ids:
            face = self._faces[fi]
            k = len(face)
            old_tag = self._face_tags.get(fi)
            delta = vec_m if vec_m is not None else self._face_unit_normal(face) * float(scalar_m)

            cap_ids: list[int] = []
            for idx in face:
                cap_ids.append(len(self._verts))
                self._verts.append(self._verts[idx] + delta)

            self._faces[fi] = tuple(cap_ids)
            applied_tag = str(tag) if tag is not None else old_tag
            if applied_tag is not None:
                self._face_tags[fi] = applied_tag

            for i in range(k):
                v0 = face[i]
                v1 = face[(i + 1) % k]
                c0 = cap_ids[i]
                c1 = cap_ids[(i + 1) % k]
                wall_idx = len(self._faces)
                self._faces.append((v0, v1, c1, c0))
                if applied_tag is not None:
                    self._face_tags[wall_idx] = applied_tag
                if c_weight > 0.0:
                    for e in (_canon_edge(v0, v1), _canon_edge(c0, c1), _canon_edge(v0, c0)):
                        self._edge_creases[e] = max(self._edge_creases.get(e, 0.0), c_weight)

        return self

    def subdivide(
        self,
        subdivisions: int = 2,
        symmetry_plane: str | None = None,
    ) -> SubDMeshResult:
        """Run Creased Catmull-Clark subdivision, propagating all face tags."""
        return subdivide_creased_catmull_clark(
            self.vertices_m,
            self._faces,
            edge_creases=self._edge_creases,
            face_tags=self._face_tags,
            subdivisions=int(subdivisions),
            symmetry_plane=symmetry_plane,
        )


__all__ = ['SubDCage']
