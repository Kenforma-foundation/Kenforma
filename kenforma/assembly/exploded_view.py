"""Parametric Assembly Exploded View Engine.

Pure-Python + NumPy (zero OCC/Qt imports) engine for generating and evaluating
deterministic, collision-free exploded assembly views:

- :class:`ExplodeStep`: ordered translation step with strict Pint length validation
  and unit-normalized 3D direction.
- :class:`ExplosionTrail`: 3D leader trail segment from assembled to exploded origin.
- :class:`ExplodedViewResult`: exploded SE(3) transforms (SI metres), trails,
  pairwise AABB separation audit, and JSON-safe ``.to_dict()``.
- :func:`generate_auto_explosion`: deterministic axial/radial auto-explosion that
  guarantees pairwise AABB separation ``>= gap_mm`` at ``progress=1.0``.
- :func:`evaluate_exploded_poses`: smooth SE(3) pose interpolation across
  ``progress in [0.0, 1.0]``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence

import numpy as np
from pint import Quantity

from kenforma.units import mm

__all__ = [
    'ExplodeStep',
    'ExplosionTrail',
    'ExplodedViewResult',
    'generate_auto_explosion',
    'evaluate_exploded_poses',
]


def _require_len_mm(val: Any, name: str) -> float:
    """Validate a Pint length Quantity and return its value in millimetres."""
    if not isinstance(val, Quantity):
        raise TypeError(
            f'{name} must be a length Quantity (e.g. 25.0 * mm), got {type(val).__name__}.'
        )
    if not val.check('[length]'):
        raise TypeError(
            f'{name} must have [length] dimensionality, got {val.dimensionality}.'
        )
    mag = float(val.to('mm').magnitude)
    if not math.isfinite(mag) or mag < 0.0:
        raise ValueError(f'{name} must be finite and >= 0 mm, got {mag!r}.')
    return mag


def _unit_direction(vec: Sequence[float], name: str = 'direction') -> tuple[float, float, float]:
    """Validate and unit-normalize a 3D direction vector."""
    arr = np.asarray(vec, dtype=np.float64)
    if arr.shape != (3,) or not np.isfinite(arr).all():
        raise ValueError(f'{name} must be a finite 3D vector, got {vec!r}.')
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        raise ValueError(f'{name} must be non-zero, got {vec!r}.')
    unit = arr / norm
    return (float(unit[0]), float(unit[1]), float(unit[2]))


def _parse_bbox_mm(
    raw: tuple[Sequence[float], Sequence[float]],
    name: str,
) -> tuple[np.ndarray, np.ndarray]:
    if not isinstance(raw, (tuple, list)) or len(raw) != 2:
        raise ValueError(f'AABB for {name!r} must be a (min_xyz_mm, max_xyz_mm) pair.')
    lo = np.asarray(raw[0], dtype=np.float64)
    hi = np.asarray(raw[1], dtype=np.float64)
    if lo.shape != (3,) or hi.shape != (3,) or not (np.isfinite(lo).all() and np.isfinite(hi).all()):
        raise ValueError(f'AABB corners for {name!r} must be finite 3D vectors.')
    if np.any(hi < lo):
        raise ValueError(f'AABB for {name!r} has max < min.')
    return lo, hi


def _aabb_signed_gap_mm(
    lo_a: np.ndarray,
    hi_a: np.ndarray,
    lo_b: np.ndarray,
    hi_b: np.ndarray,
) -> float:
    """Signed Euclidean gap between two AABBs in mm (>0 separated, <=0 touching/overlapping)."""
    sep = np.maximum(lo_a - hi_b, lo_b - hi_a)
    if np.any(sep > 0.0):
        pos = np.maximum(sep, 0.0)
        return float(np.linalg.norm(pos))
    return float(sep.max())


@dataclass(frozen=True)
class ExplodeStep:
    """One ordered exploded-view translation step for one or more instances."""

    instance_names: tuple[str, ...]
    direction: tuple[float, float, float]
    distance: Quantity
    order: int = 0

    def __post_init__(self) -> None:
        if isinstance(self.instance_names, (str, bytes)):
            names = (str(self.instance_names),)
        else:
            names = tuple(str(n) for n in self.instance_names)
        if not names or any(not n.strip() for n in names):
            raise ValueError('ExplodeStep.instance_names must contain at least one non-empty name.')
        unit_dir = _unit_direction(self.direction, 'direction')
        _require_len_mm(self.distance, 'distance')
        if isinstance(self.order, bool) or not isinstance(self.order, int):
            raise TypeError(f'order must be an integer, got {type(self.order).__name__}.')
        object.__setattr__(self, 'instance_names', names)
        object.__setattr__(self, 'direction', unit_dir)

    @property
    def distance_mm(self) -> float:
        return _require_len_mm(self.distance, 'distance')

    def to_dict(self) -> dict[str, Any]:
        return {
            'instance_names': list(self.instance_names),
            'direction': [round(v, 9) for v in self.direction],
            'distance_mm': round(self.distance_mm, 6),
            'order': self.order,
        }


@dataclass(frozen=True)
class ExplosionTrail:
    """3D leader trail connecting an instance's assembled and exploded positions (mm)."""

    instance_name: str
    start_mm: tuple[float, float, float]
    end_mm: tuple[float, float, float]
    displacement_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'instance_name': self.instance_name,
            'start_mm': [round(v, 6) for v in self.start_mm],
            'end_mm': [round(v, 6) for v in self.end_mm],
            'displacement_mm': round(self.displacement_mm, 6),
        }


@dataclass(frozen=True)
class ExplodedViewResult:
    """Evaluated exploded-view poses, leader trails, and separation metrics."""

    transforms: dict[str, np.ndarray]
    trails: tuple[ExplosionTrail, ...]
    progress: float
    separated_all_pairs: bool
    min_gap_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'progress': round(self.progress, 6),
            'separated_all_pairs': self.separated_all_pairs,
            'min_gap_mm': round(self.min_gap_mm, 6) if math.isfinite(self.min_gap_mm) else None,
            'transforms': {
                name: [[round(float(v), 9) for v in row] for row in mat.tolist()]
                for name, mat in sorted(self.transforms.items())
            },
            'trails': [t.to_dict() for t in self.trails],
        }


def _required_shift_along_dir(
    lo_i: np.ndarray,
    hi_i: np.ndarray,
    lo_j: np.ndarray,
    hi_j: np.ndarray,
    direction: np.ndarray,
    gap_mm: float,
) -> float:
    """Closed-form minimum shift ``s >= 0`` along *direction* so AABB *i* clears *j* by *gap_mm*."""
    if _aabb_signed_gap_mm(lo_i, hi_i, lo_j, hi_j) >= gap_mm:
        return 0.0
    # Choose the axis along which *direction* has the largest magnitude so a
    # single-axis separation of >= gap_mm guarantees Euclidean AABB gap >= gap_mm.
    axis_idx = int(np.argmax(np.abs(direction)))
    d_comp = float(direction[axis_idx])
    if d_comp > 0.0:
        needed = (float(hi_j[axis_idx]) + gap_mm - float(lo_i[axis_idx])) / d_comp
    else:
        needed = (float(lo_j[axis_idx]) - gap_mm - float(hi_i[axis_idx])) / d_comp
    return max(0.0, needed)


def generate_auto_explosion(
    instance_bboxes_mm: Mapping[str, tuple[Sequence[float], Sequence[float]]],
    primary_axis: Sequence[float] = (0.0, 0.0, 1.0),
    gap_mm: float = 20.0,
) -> tuple[ExplodeStep, ...]:
    """Generate deterministic collision-free radial/axial explosion steps from AABBs.

    Guarantees that evaluating the returned steps at ``progress=1.0`` separates
    every pair of instance AABBs by at least ``gap_mm`` (even for concentric,
    stacked, or identically overlapping parts).
    """
    if isinstance(gap_mm, bool) or not isinstance(gap_mm, (int, float)):
        raise TypeError(f'gap_mm must be a non-negative number, got {type(gap_mm).__name__}.')
    gap = float(gap_mm)
    if not math.isfinite(gap) or gap < 0.0:
        raise ValueError(f'gap_mm must be finite and >= 0, got {gap_mm!r}.')

    u = np.asarray(_unit_direction(primary_axis, 'primary_axis'), dtype=np.float64)
    if not instance_bboxes_mm:
        return ()

    parsed: dict[str, tuple[np.ndarray, np.ndarray]] = {
        str(name): _parse_bbox_mm(raw, str(name))
        for name, raw in instance_bboxes_mm.items()
    }
    if len(parsed) == 1:
        return ()

    centers = {name: 0.5 * (lo + hi) for name, (lo, hi) in parsed.items()}
    centroid = np.mean(np.stack(list(centers.values()), axis=0), axis=0)

    def _sort_key(name: str) -> tuple[float, float, str]:
        rel = centers[name] - centroid
        axial = float(np.dot(rel, u))
        radial = float(np.linalg.norm(rel - axial * u))
        return (round(axial, 6), round(radial, 6), name)

    ordered = sorted(parsed.keys(), key=_sort_key)

    placed: list[tuple[np.ndarray, np.ndarray]] = [parsed[ordered[0]]]
    steps: list[ExplodeStep] = []

    for order_idx, name in enumerate(ordered[1:], start=1):
        lo_i, hi_i = parsed[name]
        rel = centers[name] - centroid
        radial_vec = rel - float(np.dot(rel, u)) * u
        radial_norm = float(np.linalg.norm(radial_vec))
        # Blend radial outward component when offset from the primary axis;
        # concentric/coaxial parts explode cleanly along +primary_axis.
        if radial_norm > 1e-6:
            dir_vec = u + 0.5 * (radial_vec / radial_norm)
            dir_vec = dir_vec / float(np.linalg.norm(dir_vec))
        else:
            dir_vec = u

        shift = 0.0
        for lo_j, hi_j in placed:
            req = _required_shift_along_dir(lo_i, hi_i, lo_j, hi_j, dir_vec, gap)
            if req > shift:
                shift = req

        delta = shift * dir_vec
        placed.append((lo_i + delta, hi_i + delta))
        if shift > 1e-9:
            steps.append(
                ExplodeStep(
                    instance_names=(name,),
                    direction=(float(dir_vec[0]), float(dir_vec[1]), float(dir_vec[2])),
                    distance=shift * mm,
                    order=order_idx,
                )
            )

    return tuple(steps)


def evaluate_exploded_poses(
    base_transforms: Mapping[str, Any],
    steps: Sequence[ExplodeStep],
    progress: float = 1.0,
    instance_bboxes_mm: Mapping[str, tuple[Sequence[float], Sequence[float]]] | None = None,
) -> ExplodedViewResult:
    """Interpolate rigid SE(3) transforms and trails for ``progress in [0.0, 1.0]``."""
    if isinstance(progress, bool) or not isinstance(progress, (int, float)):
        raise TypeError(f'progress must be a float in [0.0, 1.0], got {type(progress).__name__}.')
    prog = float(progress)
    if not math.isfinite(prog) or not (0.0 <= prog <= 1.0):
        raise ValueError(f'progress must lie in [0.0, 1.0], got {progress!r}.')

    base: dict[str, np.ndarray] = {}
    for name, mat in base_transforms.items():
        arr = np.asarray(mat, dtype=np.float64)
        if arr.shape != (4, 4) or not np.isfinite(arr).all():
            raise ValueError(f'base_transforms[{name!r}] must be a finite 4x4 matrix.')
        base[str(name)] = arr.copy()

    deltas_mm: dict[str, np.ndarray] = {name: np.zeros(3, dtype=np.float64) for name in base}
    for step in sorted(steps, key=lambda s: s.order):
        if not isinstance(step, ExplodeStep):
            raise TypeError(f'steps entries must be ExplodeStep, got {type(step).__name__}.')
        vec_mm = np.asarray(step.direction, dtype=np.float64) * (step.distance_mm * prog)
        for inst_name in step.instance_names:
            if inst_name not in deltas_mm:
                raise KeyError(f'ExplodeStep references unknown instance {inst_name!r}.')
            deltas_mm[inst_name] = deltas_mm[inst_name] + vec_mm

    parsed_boxes: dict[str, tuple[np.ndarray, np.ndarray]] | None = None
    if instance_bboxes_mm is not None:
        parsed_boxes = {
            str(name): _parse_bbox_mm(raw, str(name))
            for name, raw in instance_bboxes_mm.items()
        }

    out_transforms: dict[str, np.ndarray] = {}
    trails: list[ExplosionTrail] = []
    for name in sorted(base.keys()):
        delta = deltas_mm[name]
        T_out = base[name].copy()
        T_out[:3, 3] = T_out[:3, 3] + delta * 1e-3  # mm -> SI metres
        out_transforms[name] = T_out

        if parsed_boxes is not None and name in parsed_boxes:
            lo_b, hi_b = parsed_boxes[name]
            start = 0.5 * (lo_b + hi_b)
        else:
            start = base[name][:3, 3] * 1000.0
        end = start + delta
        trails.append(
            ExplosionTrail(
                instance_name=name,
                start_mm=(float(start[0]), float(start[1]), float(start[2])),
                end_mm=(float(end[0]), float(end[1]), float(end[2])),
                displacement_mm=float(np.linalg.norm(delta)),
            )
        )

    min_gap = math.inf
    separated = True
    if parsed_boxes is not None:
        box_names = sorted(n for n in parsed_boxes if n in deltas_mm)
        if len(box_names) >= 2:
            exploded_boxes = {
                n: (parsed_boxes[n][0] + deltas_mm[n], parsed_boxes[n][1] + deltas_mm[n])
                for n in box_names
            }
            for i in range(len(box_names)):
                for j in range(i + 1, len(box_names)):
                    lo_a, hi_a = exploded_boxes[box_names[i]]
                    lo_b, hi_b = exploded_boxes[box_names[j]]
                    g = _aabb_signed_gap_mm(lo_a, hi_a, lo_b, hi_b)
                    if g < min_gap:
                        min_gap = g
            separated = min_gap > 0.0

    return ExplodedViewResult(
        transforms=out_transforms,
        trails=tuple(trails),
        progress=prog,
        separated_all_pairs=separated,
        min_gap_mm=min_gap,
    )
