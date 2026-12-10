"""Assembly Motion Study Kinematics & Dynamic Swept-Volume Collision Envelopes.

Pure Python + NumPy (zero OCC imports) time-stepped SE(3) kinematic engine:
- :class:`MotorDriver`: ``rotary_rpm``, ``linear_velocity``, ``oscillating``
- :class:`KinematicCoupling`: ``gear``, ``rack_and_pinion``, ``cam_follower``
  (supports multi-stage chains with topological cycle detection)
- :class:`MotionStudyEngine`: computes pose trajectories ``T_i(t_k)``,
  per-component :class:`SweptVolumeEnvelope` across ``[0, T]``, minimum
  pairwise clearance vs. time, and ``first_collision_time_s`` with strict Pint
  time / length / angle / velocity validation.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.assembly.in_context import _assembly_instances, _req_len_m, _req_point_m, _unit_vec

VALID_DRIVER_KINDS = ('rotary_rpm', 'linear_velocity', 'oscillating')
VALID_COUPLING_KINDS = ('gear', 'rack_and_pinion', 'cam_follower')


# ---------------------------------------------------------------------------
# Strict Pint helpers (SI: seconds, metres, radians, m/s)
# ---------------------------------------------------------------------------


def _req_pint(val: Any, unit: str, kind_label: str, example: str, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a {kind_label} Quantity (e.g. {example}), got {type(val).__name__}.')
    try:
        out = float(val.to(unit).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a {kind_label} Quantity: {exc}') from exc
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite.')
    return out


def _req_time_s(val: Any, name: str) -> float:
    return _req_pint(val, 'second', 'time', '2.0 * second', name)


def _req_ang_rad(val: Any, name: str) -> float:
    return _req_pint(val, 'radian', 'angle', '90.0 * degree', name)


def _req_velocity_mps(val: Any, name: str) -> float:
    return _req_pint(val, 'meter / second', 'velocity', '10.0 * mm / second', name)


def _rodrigues_se3(axis: tuple[float, float, float], angle_rad: float, pivot_m: tuple[float, float, float]) -> np.ndarray:
    """Exact 4x4 SE(3) rotation about unit *axis* passing through *pivot_m*."""
    ux, uy, uz = axis
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    t = 1.0 - c
    R = np.array(
        [
            [t * ux * ux + c, t * ux * uy - s * uz, t * ux * uz + s * uy],
            [t * ux * uy + s * uz, t * uy * uy + c, t * uy * uz - s * ux],
            [t * ux * uz - s * uy, t * uy * uz + s * ux, t * uz * uz + c],
        ],
        dtype=np.float64,
    )
    p = np.asarray(pivot_m, dtype=np.float64)
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = R
    T[:3, 3] = p - R @ p
    return T


def _translate_se3(axis: tuple[float, float, float], dist_m: float) -> np.ndarray:
    T = np.eye(4, dtype=np.float64)
    T[:3, 3] = np.asarray(axis, dtype=np.float64) * float(dist_m)
    return T


def _local_bbox_si(inst: Any) -> tuple[np.ndarray, np.ndarray]:
    lo_local: Any = None
    hi_local: Any = None
    local_bbox = getattr(inst, 'local_bbox_si', None)
    if local_bbox is not None:
        lo_local, hi_local = local_bbox() if callable(local_bbox) else local_bbox
    else:
        part = getattr(inst, 'part', None)
        bbox_fn = getattr(part, 'bbox_si', None) if part is not None else None
        if callable(bbox_fn):
            lo_local, hi_local = bbox_fn()
    if lo_local is None or hi_local is None:
        z = np.zeros(3, dtype=np.float64)
        return z, z
    lo = np.asarray(lo_local, dtype=np.float64)
    hi = np.asarray(hi_local, dtype=np.float64)
    if lo.shape != (3,) or hi.shape != (3,) or not (np.isfinite(lo).all() and np.isfinite(hi).all()):
        z = np.zeros(3, dtype=np.float64)
        return z, z
    return lo, hi


def _world_aabb_from_pose(T: np.ndarray, lo_local: np.ndarray, hi_local: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    corners = np.array(
        [[x, y, z, 1.0] for x in (lo_local[0], hi_local[0]) for y in (lo_local[1], hi_local[1]) for z in (lo_local[2], hi_local[2])],
        dtype=np.float64,
    )
    world_pts = (T @ corners.T).T[:, :3]
    return world_pts.min(axis=0), world_pts.max(axis=0)


def _aabb_signed_clearance(lo_a: np.ndarray, hi_a: np.ndarray, lo_b: np.ndarray, hi_b: np.ndarray) -> float:
    """Signed clearance between two AABBs: >0 gap (metres), <=0 negative penetration depth."""
    sep = np.maximum(lo_a - hi_b, lo_b - hi_a)
    if np.any(sep > 0.0):
        pos = np.maximum(sep, 0.0)
        return float(np.linalg.norm(pos))
    # Overlapping on all 3 axes: minimum overlap depth (negative)
    return float(sep.max())


# ---------------------------------------------------------------------------
# Motor Drivers & Kinematic Couplings
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MotorDriver:
    """Time-parameterized kinematic actuator on one assembly instance."""

    instance_name: str
    kind: str
    axis: tuple[float, float, float]
    pivot_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rpm: float = 0.0
    velocity_mps: float = 0.0
    amplitude: float = 0.0
    frequency_hz: float = 0.0
    phase_rad: float = 0.0
    motion_type: str = 'rotary'

    def __post_init__(self) -> None:
        if self.kind not in VALID_DRIVER_KINDS:
            raise ValueError(f'MotorDriver.kind must be one of {VALID_DRIVER_KINDS}, got {self.kind!r}.')

    @classmethod
    def rotary_rpm(
        cls, instance_name: str, rpm: float, *, axis: Sequence[float] = (0.0, 0.0, 1.0), pivot: Sequence[Any] | None = None
    ) -> MotorDriver:
        if isinstance(rpm, bool) or not isinstance(rpm, (int, float)):
            raise TypeError(f'rpm must be a finite number, got {type(rpm).__name__}.')
        if not math.isfinite(float(rpm)):
            raise ValueError('rpm must be finite.')
        piv = (0.0, 0.0, 0.0) if pivot is None else _req_point_m(pivot, 'pivot')
        return cls(instance_name, 'rotary_rpm', _unit_vec(axis, 'axis'), piv, rpm=float(rpm), motion_type='rotary')

    @classmethod
    def linear_velocity(cls, instance_name: str, velocity: Any, *, axis: Sequence[float] = (1.0, 0.0, 0.0)) -> MotorDriver:
        return cls(instance_name, 'linear_velocity', _unit_vec(axis, 'axis'), velocity_mps=_req_velocity_mps(velocity, 'velocity'), motion_type='linear')

    @classmethod
    def oscillating(
        cls, instance_name: str, amplitude: Any, frequency_hz: float, *, axis: Sequence[float] = (0.0, 0.0, 1.0),
        phase: Any | None = None, pivot: Sequence[Any] | None = None,
    ) -> MotorDriver:
        if isinstance(amplitude, (int, float, bool)) or not hasattr(amplitude, 'to'):
            raise TypeError(f'amplitude requires an angle or length Quantity, got {type(amplitude).__name__}.')
        try:
            amp = float(amplitude.to('radian').magnitude)
            mtype = 'rotary'
        except Exception:
            amp = _req_len_m(amplitude, 'amplitude')
            mtype = 'linear'
        if isinstance(frequency_hz, bool) or not isinstance(frequency_hz, (int, float)) or float(frequency_hz) <= 0.0:
            raise ValueError('frequency_hz must be a positive number.')
        ph = 0.0 if phase is None else _req_ang_rad(phase, 'phase')
        piv = (0.0, 0.0, 0.0) if pivot is None else _req_point_m(pivot, 'pivot')
        return cls(
            instance_name, 'oscillating', _unit_vec(axis, 'axis'), piv,
            amplitude=amp, frequency_hz=float(frequency_hz), phase_rad=ph, motion_type=mtype,
        )

    def displacement_at(self, t_s: float) -> float:
        if self.kind == 'rotary_rpm':
            return 2.0 * math.pi * (self.rpm / 60.0) * t_s
        if self.kind == 'linear_velocity':
            return self.velocity_mps * t_s
        return self.amplitude * math.sin(2.0 * math.pi * self.frequency_hz * t_s + self.phase_rad)

    def delta_transform_at(self, t_s: float) -> np.ndarray:
        disp = self.displacement_at(t_s)
        if self.motion_type == 'linear':
            return _translate_se3(self.axis, disp)
        return _rodrigues_se3(self.axis, disp, self.pivot_m)


@dataclass(frozen=True)
class KinematicCoupling:
    """Mechanical coupling mapping driver displacement to driven SE(3) motion."""

    kind: str
    driver_instance: str
    driven_instance: str
    driven_axis: tuple[float, float, float]
    driven_pivot_m: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ratio: float = 1.0
    pitch_radius_m: float = 0.0
    lift_m: float = 0.0
    lobes: int = 1

    def __post_init__(self) -> None:
        if self.kind not in VALID_COUPLING_KINDS:
            raise ValueError(f'KinematicCoupling.kind must be one of {VALID_COUPLING_KINDS}, got {self.kind!r}.')
        if self.driver_instance == self.driven_instance:
            raise ValueError(f'Circular kinematic coupling on {self.driver_instance!r}.')

    @classmethod
    def gear(
        cls, driver_instance: str, driven_instance: str, *, driver_teeth: int, driven_teeth: int,
        axis: Sequence[float] = (0.0, 0.0, 1.0), pivot: Sequence[Any] | None = None, internal: bool = False,
    ) -> KinematicCoupling:
        if int(driver_teeth) <= 0 or int(driven_teeth) <= 0:
            raise ValueError('Gear tooth counts must be positive integers.')
        ratio = (1.0 if internal else -1.0) * (float(driver_teeth) / float(driven_teeth))
        piv = (0.0, 0.0, 0.0) if pivot is None else _req_point_m(pivot, 'pivot')
        return cls('gear', driver_instance, driven_instance, _unit_vec(axis, 'axis'), piv, ratio=ratio)

    @classmethod
    def rack_and_pinion(
        cls, driver_instance: str, driven_instance: str, *, pitch_radius: Any,
        axis: Sequence[float] = (1.0, 0.0, 0.0), direction: float = 1.0,
    ) -> KinematicCoupling:
        r_m = _req_len_m(pitch_radius, 'pitch_radius')
        if r_m <= 0.0:
            raise ValueError('pitch_radius must be > 0.')
        return cls('rack_and_pinion', driver_instance, driven_instance, _unit_vec(axis, 'axis'), pitch_radius_m=r_m * (1.0 if direction >= 0.0 else -1.0))

    @classmethod
    def cam_follower(
        cls, driver_instance: str, driven_instance: str, *, lift: Any, axis: Sequence[float] = (0.0, 0.0, 1.0), lobes: int = 1
    ) -> KinematicCoupling:
        h_m = _req_len_m(lift, 'lift')
        if h_m <= 0.0 or int(lobes) < 1:
            raise ValueError('cam_follower requires lift > 0 and lobes >= 1.')
        return cls('cam_follower', driver_instance, driven_instance, _unit_vec(axis, 'axis'), lift_m=h_m, lobes=int(lobes))

    def driven_displacement(self, driver_disp: float) -> float:
        if self.kind == 'gear':
            return self.ratio * driver_disp
        if self.kind == 'rack_and_pinion':
            return self.pitch_radius_m * driver_disp
        return 0.5 * self.lift_m * (1.0 - math.cos(self.lobes * driver_disp))

    def driven_delta_transform(self, driver_disp: float) -> np.ndarray:
        disp = self.driven_displacement(driver_disp)
        if self.kind == 'gear':
            return _rodrigues_se3(self.driven_axis, disp, self.driven_pivot_m)
        return _translate_se3(self.driven_axis, disp)


# ---------------------------------------------------------------------------
# Swept-Volume Envelopes, Collision Events & MotionStudyEngine
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SweptVolumeEnvelope:
    """Union world AABB swept by one assembly instance over ``[0, T]`` (SI metres)."""

    instance_name: str
    min_corner_m: tuple[float, float, float]
    max_corner_m: tuple[float, float, float]
    size_m: tuple[float, float, float]
    volume_m3: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'instance_name': self.instance_name,
            'min_corner_m': [round(v, 9) for v in self.min_corner_m],
            'max_corner_m': [round(v, 9) for v in self.max_corner_m],
            'size_m': [round(v, 9) for v in self.size_m],
            'volume_m3': round(self.volume_m3, 12),
        }


@dataclass(frozen=True)
class MotionCollisionEvent:
    """Dynamic AABB collision recorded at a motion-study sample time."""

    time_s: float
    instance_a: str
    instance_b: str
    penetration_m: float

    def to_dict(self) -> dict[str, Any]:
        return {'time_s': round(self.time_s, 6), 'instance_a': self.instance_a, 'instance_b': self.instance_b, 'penetration_m': round(self.penetration_m, 9)}


@dataclass(frozen=True)
class MotionTrajectoryResult:
    """Full kinematic trajectory, swept envelopes, and collision report."""

    times_s: tuple[float, ...]
    trajectories: dict[str, tuple[np.ndarray, ...]]
    displacements: dict[str, tuple[float, ...]]
    swept_envelopes: dict[str, SweptVolumeEnvelope]
    min_clearance_vs_time_m: tuple[float, ...]
    min_clearance_m: float
    collisions: tuple[MotionCollisionEvent, ...]
    first_collision_time_s: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_steps': len(self.times_s), 'duration_s': round(self.times_s[-1], 6) if self.times_s else 0.0,
            'min_clearance_m': round(self.min_clearance_m, 9) if math.isfinite(self.min_clearance_m) else None,
            'first_collision_time_s': round(self.first_collision_time_s, 6) if self.first_collision_time_s is not None else None,
            'n_collisions': len(self.collisions),
            'swept_envelopes': {k: v.to_dict() for k, v in self.swept_envelopes.items()},
            'collisions': [c.to_dict() for c in self.collisions],
        }


class MotionStudyEngine:
    """Time-stepped SE(3) kinematic solver with swept-volume & collision analysis."""

    def __init__(self, assembly: Any) -> None:
        self._assembly = assembly
        self._drivers: dict[str, MotorDriver] = {}
        self._couplings: list[KinematicCoupling] = []

    def add_driver(self, driver: MotorDriver) -> MotorDriver:
        self._drivers[driver.instance_name] = driver
        return driver

    def add_coupling(self, coupling: KinematicCoupling) -> KinematicCoupling:
        candidate = [*self._couplings, coupling]
        self._topo_couplings(candidate)
        self._couplings.append(coupling)
        return coupling

    @staticmethod
    def _topo_couplings(couplings: Sequence[KinematicCoupling]) -> list[KinematicCoupling]:
        nodes: set[str] = set()
        adj: dict[str, list[KinematicCoupling]] = {}
        indeg: dict[str, int] = {}
        for c in couplings:
            nodes.update((c.driver_instance, c.driven_instance))
            adj.setdefault(c.driver_instance, []).append(c)
            indeg.setdefault(c.driver_instance, 0)
            indeg[c.driven_instance] = indeg.get(c.driven_instance, 0) + 1
        q = deque(sorted(n for n in nodes if indeg[n] == 0))
        visited = 0
        ordered: list[KinematicCoupling] = []
        while q:
            u = q.popleft()
            visited += 1
            for c in adj.get(u, ()):
                ordered.append(c)
                indeg[c.driven_instance] -= 1
                if indeg[c.driven_instance] == 0:
                    q.append(c.driven_instance)
        if visited != len(nodes):
            raise ValueError('Circular kinematic coupling cycle detected.')
        return ordered

    def run(
        self,
        duration: Any,
        *,
        n_steps: int = 21,
        ignore_pairs: Sequence[tuple[str, str]] = (),
        check_collisions: bool = True,
    ) -> MotionTrajectoryResult:
        """Simulate motion across ``[0, duration]`` without mutating assembly poses."""
        dur_s = _req_time_s(duration, 'duration')
        if dur_s <= 0.0:
            raise ValueError('duration must be > 0.')
        if int(n_steps) < 2:
            raise ValueError('n_steps must be >= 2.')

        instances = [inst for inst in _assembly_instances(self._assembly) if not getattr(inst, 'suppressed', False)]
        names = [inst.name for inst in instances]
        init_T = {inst.name: np.array(inst.transform, dtype=np.float64, copy=True) for inst in instances}
        local_boxes = {inst.name: _local_bbox_si(inst) for inst in instances}
        ordered_couplings = self._topo_couplings(self._couplings)
        ignored = {tuple(sorted((a, b))) for a, b in ignore_pairs}

        times = tuple(float(t) for t in np.linspace(0.0, dur_s, int(n_steps)))
        traj: dict[str, list[np.ndarray]] = {n: [] for n in names}
        disps: dict[str, list[float]] = {n: [] for n in names}
        env_lo: dict[str, np.ndarray] = {}
        env_hi: dict[str, np.ndarray] = {}

        min_clear_series: list[float] = []
        collisions: list[MotionCollisionEvent] = []
        first_coll_t: float | None = None
        prev_pair_clear: dict[tuple[str, str], float] = {}

        for step_idx, t_s in enumerate(times):
            step_disp: dict[str, float] = {n: 0.0 for n in names}
            step_delta: dict[str, np.ndarray] = {n: np.eye(4, dtype=np.float64) for n in names}

            for name, drv in self._drivers.items():
                if name in step_disp:
                    step_disp[name] = drv.displacement_at(t_s)
                    step_delta[name] = drv.delta_transform_at(t_s)

            for cpl in ordered_couplings:
                if cpl.driver_instance in step_disp and cpl.driven_instance in step_disp:
                    d_in = step_disp[cpl.driver_instance]
                    step_disp[cpl.driven_instance] = cpl.driven_displacement(d_in)
                    step_delta[cpl.driven_instance] = cpl.driven_delta_transform(d_in)

            step_aabbs: dict[str, tuple[np.ndarray, np.ndarray]] = {}
            for name in names:
                T_k = step_delta[name] @ init_T[name]
                traj[name].append(T_k)
                disps[name].append(step_disp[name])
                lo, hi = _world_aabb_from_pose(T_k, *local_boxes[name])
                step_aabbs[name] = (lo, hi)
                if name not in env_lo:
                    env_lo[name] = lo.copy()
                    env_hi[name] = hi.copy()
                else:
                    np.minimum(env_lo[name], lo, out=env_lo[name])
                    np.maximum(env_hi[name], hi, out=env_hi[name])

            step_min_c = math.inf
            if check_collisions and len(names) >= 2:
                for i in range(len(names)):
                    for j in range(i + 1, len(names)):
                        a, b = names[i], names[j]
                        pair = (a, b) if a < b else (b, a)
                        if pair in ignored:
                            continue
                        clr = _aabb_signed_clearance(*step_aabbs[a], *step_aabbs[b])
                        step_min_c = min(step_min_c, clr)
                        if clr < -1e-12:
                            collisions.append(MotionCollisionEvent(t_s, pair[0], pair[1], -clr))
                            if first_coll_t is None:
                                prev_c = prev_pair_clear.get(pair)
                                if step_idx > 0 and prev_c is not None and prev_c > 0.0:
                                    t_prev = times[step_idx - 1]
                                    frac = prev_c / (prev_c - clr)
                                    first_coll_t = t_prev + frac * (t_s - t_prev)
                                else:
                                    first_coll_t = t_s
                        prev_pair_clear[pair] = clr
            min_clear_series.append(step_min_c)

        envelopes: dict[str, SweptVolumeEnvelope] = {}
        for name in names:
            lo, hi = env_lo[name], env_hi[name]
            sz = hi - lo
            envelopes[name] = SweptVolumeEnvelope(
                instance_name=name,
                min_corner_m=(float(lo[0]), float(lo[1]), float(lo[2])),
                max_corner_m=(float(hi[0]), float(hi[1]), float(hi[2])),
                size_m=(float(sz[0]), float(sz[1]), float(sz[2])),
                volume_m3=float(max(0.0, sz[0]) * max(0.0, sz[1]) * max(0.0, sz[2])),
            )

        overall_min = min(min_clear_series) if min_clear_series else math.inf
        return MotionTrajectoryResult(
            times_s=times,
            trajectories={k: tuple(v) for k, v in traj.items()},
            displacements={k: tuple(v) for k, v in disps.items()},
            swept_envelopes=envelopes,
            min_clearance_vs_time_m=tuple(min_clear_series),
            min_clearance_m=overall_min,
            collisions=tuple(collisions),
            first_collision_time_s=first_coll_t,
        )
