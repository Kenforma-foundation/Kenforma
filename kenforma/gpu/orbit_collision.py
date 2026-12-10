"""
kenforma.gpu.orbit_collision
============================
World-space CPU-SDF ray for orbit-camera collision.

Native parts have no tessellated mesh in the viewport. The field is
the renderer's own shader, evaluated on the CPU through
:func:`kenforma.gpu.glsl_eval.compile_part_field`, with each placed
instance's world transform applied. AABBs are a broad-phase lower
bound only — never a hit.

:class:`CollisionScene` is built from ``(part, world_T, name)`` bodies.
:func:`viewport_scene` is the host hook l27_02 will call; this module
does not import Qt or OpenGL.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Callable, Iterable
from weakref import WeakKeyDictionary

import numpy as np

from kenforma.gpu import glsl_eval
from kenforma.gpu.face_highlight import is_rigid


_LOG = logging.getLogger(__name__)

_N_SAMPLES = 64
_FIELD_LIPSCHITZ = 1.5
_REFINE_ROUNDS = 8
_BISECT_STEPS = 24
_GRAZE_M = 1e-4
#: Confirmed solid. A face graze is |d| ~ 1e-15, not a hit.
_INTERIOR_M = 1e-9
_SPHERE_PAD_M = 1e-3
_SPHERE_SCALE = 1.05
_EMPTY_D = 1e9
#: P11 per-orbit sample cap. Cast leaves one sample for the caller's
#: eye check so an orbit stays at or under this number.
_SAMPLE_BUDGET = 4096

_SCENE_CACHE: WeakKeyDictionary = WeakKeyDictionary()


@dataclass(frozen=True)
class RayHit:
    """One march of a target → eye ray against the covered solids."""

    start_inside: bool
    t_exit: float | None
    t_entry: float | None
    exhausted: bool
    #: True when this cast hit the P11 sample cap. Not a clear ray:
    #: leftover unproven intervals are hunted for an interior, and the
    #: camera holds the previous standoff when none is found.
    capped: bool = False


@dataclass
class _Body:
    name: str
    field: Callable
    inv_T: np.ndarray
    cull: bool
    center: np.ndarray | None
    radius: float


def _as_T(world_T) -> np.ndarray:
    T = np.asarray(world_T, dtype=np.float64)
    if T.shape != (4, 4) or not np.all(np.isfinite(T)):
        raise ValueError('world_T')
    return np.array(T, dtype=np.float64, copy=True)


def _transform_points(inv_T: np.ndarray, pts: np.ndarray) -> np.ndarray:
    """Apply a 4×4 to (N, 3) points."""
    r = inv_T[:3, :3]
    t = inv_T[:3, 3]
    return pts @ r.T + t


def _aabb_corners(lo: np.ndarray, hi: np.ndarray) -> np.ndarray:
    xs = (float(lo[0]), float(hi[0]))
    ys = (float(lo[1]), float(hi[1]))
    zs = (float(lo[2]), float(hi[2]))
    return np.array([(x, y, z) for x in xs for y in ys for z in zs],
                    dtype=np.float64)


def _bbox_brackets_field(field_fn, lo, hi) -> bool:
    """True when the (inflated) AABB corners are outside the solid."""
    pad = _SPHERE_PAD_M
    inflated_lo = np.asarray(lo, dtype=np.float64) - pad
    inflated_hi = np.asarray(hi, dtype=np.float64) + pad
    corners = _aabb_corners(inflated_lo, inflated_hi)
    try:
        d = np.asarray(field_fn(corners), dtype=np.float64).reshape(-1)
    except Exception:
        return False
    if d.size != 8 or not np.all(np.isfinite(d)):
        return False
    return bool(np.min(d) >= 0.0)


def _world_sphere(lo, hi, world_T: np.ndarray) -> tuple[np.ndarray, float]:
    lo = np.asarray(lo, dtype=np.float64).reshape(3)
    hi = np.asarray(hi, dtype=np.float64).reshape(3)
    centre_local = 0.5 * (lo + hi)
    half = 0.5 * (hi - lo)
    radius = float(np.linalg.norm(half)) * _SPHERE_SCALE + _SPHERE_PAD_M
    centre_h = world_T @ np.array(
        [centre_local[0], centre_local[1], centre_local[2], 1.0],
        dtype=np.float64,
    )
    return centre_h[:3].copy(), radius


class CollisionScene:
    """Covered solids as a world-space SDF, plus the bodies that are not."""

    def __init__(self):
        self.covered: tuple[str, ...] = ()
        self.uncovered: tuple[tuple[str, str], ...] = ()
        self.field_calls = 0
        self.samples = 0
        self.budget_caps = 0
        self._bodies: list[_Body] = []
        self._part_cache: dict = {}

    @classmethod
    def from_bodies(cls, bodies: Iterable) -> 'CollisionScene':
        """Compile each distinct ``id(part)`` once; skip non-rigid / failed.

        ``bodies`` is an iterable of ``(part, world_T 4×4, name)``. A body
        whose transform fails :func:`is_rigid`, or whose compile raises,
        is listed on :attr:`uncovered` and is not replaced by a box.
        """
        scene = cls()
        cache: dict[int, tuple[object, Callable]] = {}
        covered: list[str] = []
        uncovered: list[tuple[str, str]] = []
        built: list[_Body] = []
        logged: set[int] = set()

        for item in bodies:
            try:
                part, world_T, name = item
            except (TypeError, ValueError):
                continue
            name = str(name)
            if part is None:
                uncovered.append((name, 'no-part'))
                continue
            try:
                T = _as_T(world_T)
            except (TypeError, ValueError):
                uncovered.append((name, 'bad-transform'))
                continue
            if not is_rigid(T):
                uncovered.append((name, 'non-rigid'))
                continue
            pid = id(part)
            if pid not in cache:
                try:
                    field_fn = glsl_eval.compile_part_field(part)
                except Exception as exc:
                    reason = type(exc).__name__
                    if pid not in logged:
                        logged.add(pid)
                        _LOG.debug(
                            'orbit collision: body %r uncovered (%s): %s',
                            name, reason, exc,
                        )
                    uncovered.append((name, reason))
                    continue
                cache[pid] = (part, field_fn)
            field_fn = cache[pid][1]
            try:
                inv_T = np.linalg.inv(T)
            except np.linalg.LinAlgError:
                uncovered.append((name, 'singular-transform'))
                continue

            cull = False
            center = None
            radius = 0.0
            try:
                lo, hi = part.bbox_si()
                if _bbox_brackets_field(field_fn, lo, hi):
                    center, radius = _world_sphere(lo, hi, T)
                    if math.isfinite(radius) and radius > 0.0:
                        cull = True
            except Exception:
                cull = False

            built.append(_Body(
                name=name,
                field=field_fn,
                inv_T=inv_T,
                cull=cull,
                center=center,
                radius=float(radius),
            ))
            covered.append(name)

        scene._bodies = built
        scene._part_cache = cache
        scene.covered = tuple(covered)
        scene.uncovered = tuple(uncovered)
        return scene

    def field(self, points) -> np.ndarray:
        """World signed distance in metres, shape ``(N,)`` for ``(N, 3)``."""
        pts = np.asarray(points, dtype=np.float64)
        if pts.size == 0:
            self.field_calls += 1
            return np.zeros((0,), dtype=np.float64)
        if pts.ndim == 1:
            pts = pts.reshape(1, 3)
        flat = np.ascontiguousarray(pts.reshape(-1, 3), dtype=np.float64)
        n = int(flat.shape[0])
        self.field_calls += 1
        self.samples += n
        if n == 0 or not self._bodies:
            return np.full(n, _EMPTY_D, dtype=np.float64)

        acc = np.full(n, np.inf, dtype=np.float64)
        for body in self._bodies:
            if body.cull and body.center is not None:
                dist_c = np.linalg.norm(flat - body.center, axis=1)
                far = dist_c > body.radius
                vals = dist_c - body.radius
                need = ~far
                if np.any(need):
                    local = _transform_points(body.inv_T, flat[need])
                    d_loc = np.asarray(
                        body.field(local), dtype=np.float64).reshape(-1)
                    vals = np.array(vals, dtype=np.float64, copy=True)
                    vals[need] = d_loc
                acc = np.minimum(acc, vals)
            else:
                local = _transform_points(body.inv_T, flat)
                d_loc = np.asarray(
                    body.field(local), dtype=np.float64).reshape(-1)
                acc = np.minimum(acc, d_loc)
        acc = np.where(np.isfinite(acc), acc, _EMPTY_D)
        return acc.reshape(n)

    def cast(self, origin, direction, t_max, *, t_start) -> RayHit:
        """Interval-march ``origin + t * direction`` on ``[t_start, t_max]``.

        ``t_start`` is epsilon past the orbit target so a pivot inside
        or on a solid is skipped. A hit is a strict sign change into a
        confirmed interior (``d < 0``, not zero or ``-0.0``), or a
        sample that is already interior. Zero and graze (including CSG
        ``-0.0`` on a through-bore end disk) are not hits. A Lipschitz
        bound that proves no ``d < 0`` discards the interval even when
        it is close. Probes are capped at the P11 sample budget. A cap
        is not a clear ray: leftover unproven intervals are sampled
        for an interior (thin-wall first) and ``capped`` is set so the
        camera can hold the previous standoff.
        """
        origin = np.asarray(origin, dtype=np.float64).reshape(3)
        direction = np.asarray(direction, dtype=np.float64).reshape(3)
        length = float(np.linalg.norm(direction))
        if (not np.all(np.isfinite(origin))
                or not np.all(np.isfinite(direction))
                or not math.isfinite(length) or length < 1e-15):
            return RayHit(False, None, None, False)
        direction = direction / length
        t0 = float(t_start)
        t_max = float(t_max)
        if not math.isfinite(t0) or not math.isfinite(t_max):
            return RayHit(False, None, None, False)
        if t_max <= t0:
            d0 = float(self.field(origin + direction * t0).reshape(-1)[0])
            inside = _is_interior(d0)
            return RayHit(inside, None, None, inside)

        start_samples = self.samples
        capped = False

        ts = np.linspace(t0, t_max, _N_SAMPLES)
        ds = self.field(origin + ts[:, None] * direction).reshape(-1)
        start_inside = _is_interior(float(ds[0]))

        sign_change: list[tuple[float, float, float, float]] = []
        unproven: list[tuple[float, float, float, float]] = []
        for i in range(_N_SAMPLES - 1):
            a = float(ts[i])
            b = float(ts[i + 1])
            da = float(ds[i])
            db = float(ds[i + 1])
            _classify_interval(a, b, da, db, sign_change, unproven)

        for _ in range(_REFINE_ROUNDS):
            if not unproven:
                break
            used = self.samples - start_samples
            if _cast_over_budget(used):
                capped = True
                break
            mids, counts = _refine_probe_times(unproven)
            if _cast_over_budget(used, int(mids.size)):
                capped = True
                break
            d_mids = self.field(
                origin + mids[:, None] * direction).reshape(-1)
            nxt: list[tuple[float, float, float, float]] = []
            offset = 0
            for (a, b, da, db), n in zip(unproven, counts):
                samples = [
                    (float(mids[offset + j]), float(d_mids[offset + j]))
                    for j in range(n)
                ]
                offset += n
                prev_t, prev_d = a, da
                for tm, dm in samples:
                    _classify_interval(
                        prev_t, tm, prev_d, dm, sign_change, nxt)
                    prev_t, prev_d = tm, dm
                _classify_interval(prev_t, b, prev_d, db, sign_change, nxt)
            unproven = nxt

        used = self.samples - start_samples
        n_confirm = 5 * len(unproven)
        if unproven and _cast_over_budget(used, n_confirm):
            capped = True
        elif unproven:
            _confirm_interior_crossings(
                self, origin, direction, unproven, sign_change)

        has_entry = any(
            (not _is_interior(iv[2])) and _is_interior(iv[3])
            for iv in sign_change
        )
        if unproven and not has_entry:
            # Cap (or a confirm that was too coarse) is not a clear
            # ray. Spend what is left on leftover intervals, smallest
            # overlapping body first, so a thin rib past a long graze
            # is not dropped.
            before = len(sign_change)
            _hunt_interiors(
                self, origin, direction, unproven, sign_change,
                start_samples)
            if capped and len(sign_change) == before:
                _LOG.debug(
                    'orbit collision: sample budget cap with no interior '
                    '(used %s of %s)',
                    self.samples - start_samples, _SAMPLE_BUDGET,
                )

        used = self.samples - start_samples
        n_bisect = _BISECT_STEPS * len(sign_change)
        if sign_change and _cast_over_budget(used, n_bisect):
            capped = True
            crossings = [
                (0.5 * (iv[0] + iv[1]), not _is_interior(iv[2]))
                for iv in sign_change
            ]
        else:
            crossings = _bisect_crossings(
                self, origin, direction, sign_change)
        if capped:
            self.budget_caps += 1
            _LOG.debug(
                'orbit collision: sample budget cap (used %s of %s)',
                self.samples - start_samples, _SAMPLE_BUDGET,
            )
        crossings.extend(_unproven_hits(unproven))
        crossings.sort(key=lambda item: item[0])

        t_exit = None
        t_entry = None
        exhausted = False
        if start_inside:
            for t, is_entry in crossings:
                if not is_entry:
                    t_exit = float(t)
                    break
            if t_exit is None:
                exhausted = True
        after = t0 if t_exit is None else t_exit
        after = max(t0, after)
        for t, is_entry in crossings:
            if is_entry and t > after:
                t_entry = float(t)
                break
        return RayHit(start_inside, t_exit, t_entry, exhausted, capped)


def _is_interior(d) -> bool:
    """Confirmed solid. Zero, -0.0, and a numerical face graze are not."""
    return float(d) < -_INTERIOR_M


def _unproven_hits(unproven):
    """Zero/graze leftovers are not hits (CSG open-end disks)."""
    return []


def _cast_over_budget(used, needed=0) -> bool:
    """True when this probe would put the orbit over the P11 sample cap."""
    return used + needed + 1 > _SAMPLE_BUDGET


def _classify_interval(a, b, da, db, sign_change, unproven) -> None:
    width = b - a
    if width <= 0.0 or not math.isfinite(width):
        return
    if _is_interior(da) != _is_interior(db):
        sign_change.append((a, b, da, db))
        return
    if abs(da) + abs(db) > _FIELD_LIPSCHITZ * width:
        return
    unproven.append((a, b, da, db))


def _refine_probe_times(unproven):
    """Midpoint, plus a |d|/L step from a close end so thin features resolve."""
    times: list[float] = []
    counts: list[int] = []
    for a, b, da, db in unproven:
        pts = {0.5 * (a + b)}
        width = b - a
        if (min(abs(da), abs(db)) <= _GRAZE_M
                or min(abs(da), abs(db)) < width):
            ta = a + abs(da) / _FIELD_LIPSCHITZ
            tb = b - abs(db) / _FIELD_LIPSCHITZ
            if a < ta < b:
                pts.add(ta)
            if a < tb < b:
                pts.add(tb)
        ordered = sorted(pts)
        counts.append(len(ordered))
        times.extend(ordered)
    return np.asarray(times, dtype=np.float64), counts


def _segment_hits_sphere(origin, direction, t_a, t_b, center, radius) -> bool:
    oc = center - origin
    t_c = float(np.dot(oc, direction))
    t_c = min(max(t_c, t_a), t_b)
    delta = origin + t_c * direction - center
    return float(np.dot(delta, delta)) <= radius * radius


def _eval_body_ts(scene, body, origin, direction, ts) -> np.ndarray:
    """One body's field at many ``t``, one ``field_calls`` increment."""
    ts = np.asarray(ts, dtype=np.float64).reshape(-1)
    if ts.size == 0:
        return ts
    pts = origin.reshape(1, 3) + ts[:, None] * direction.reshape(1, 3)
    local = _transform_points(body.inv_T, pts)
    d = np.asarray(body.field(local), dtype=np.float64).reshape(-1)
    scene.field_calls += 1
    scene.samples += int(ts.size)
    return d


def _hunt_interiors(
        scene, origin, direction, unproven, sign_change,
        start_samples) -> None:
    """Sphere-trace leftover intervals per body, smallest sphere first.

    Combined-field refine sticks on a long graze (``d ≈ 0``) and can
    exhaust the P11 cap before a later thin rib is sampled. Tracing
    each overlapping body on its own field ignores the graze. A graze
    of that same body (both ends ~0, not interior) is not crawled.
    """
    if not unproven or not scene._bodies:
        return
    origin = np.asarray(origin, dtype=np.float64).reshape(3)
    direction = np.asarray(direction, dtype=np.float64).reshape(3)

    def _radius_key(body):
        if body.center is None or not math.isfinite(body.radius):
            return math.inf
        return float(body.radius)

    for body in sorted(scene._bodies, key=_radius_key):
        if body.center is not None and math.isfinite(body.radius):
            candidates = [
                iv for iv in unproven
                if _segment_hits_sphere(
                    origin, direction, iv[0], iv[1],
                    body.center, body.radius)
            ]
        else:
            candidates = list(unproven)
        if not candidates:
            continue
        used = scene.samples - start_samples
        n_ends = 2 * len(candidates)
        if _cast_over_budget(used, n_ends):
            fit = (_SAMPLE_BUDGET - used - 1) // 2
            if fit <= 0:
                continue
            candidates = candidates[:fit]
            n_ends = 2 * len(candidates)
        end_ts = np.array(
            [t for iv in candidates for t in (iv[0], iv[1])],
            dtype=np.float64,
        )
        end_d = _eval_body_ts(scene, body, origin, direction, end_ts)
        for i, (a, b, da, db) in enumerate(candidates):
            d_a = float(end_d[2 * i])
            d_b = float(end_d[2 * i + 1])
            if _is_interior(d_a):
                if not _is_interior(da):
                    sign_change.append((a, a, da, d_a))
                return
            if (not _is_interior(d_b)
                    and abs(d_a) <= _GRAZE_M and abs(d_b) <= _GRAZE_M):
                continue
            t = float(a)
            d_prev = d_a
            t_end = float(b)
            while t < t_end:
                if _cast_over_budget(scene.samples - start_samples, 1):
                    return
                step = max(d_prev / _FIELD_LIPSCHITZ, 1e-6)
                t_next = t + step
                if t_next >= t_end:
                    if _is_interior(d_b) and not _is_interior(d_prev):
                        sign_change.append((t, t_end, d_prev, d_b))
                        return
                    break
                d_next = float(_eval_body_ts(
                    scene, body, origin, direction, [t_next])[0])
                if _is_interior(d_next):
                    if not _is_interior(d_prev):
                        sign_change.append((t, t_next, d_prev, d_next))
                    return
                t, d_prev = t_next, d_next


def _confirm_interior_crossings(
        scene, origin, direction, unproven, sign_change) -> None:
    """Sample leftover near-surface intervals for a confirmed interior."""
    if not unproven:
        return
    n_probe = 5
    times: list[float] = []
    owners: list[tuple[float, float, float, float]] = []
    for a, b, da, db in unproven:
        for k in range(1, n_probe + 1):
            times.append(a + (b - a) * k / (n_probe + 1))
            owners.append((a, b, da, db))
    d_pts = scene.field(
        origin + np.asarray(times, dtype=np.float64)[:, None] * direction,
    ).reshape(-1)
    for (a, b, da, db), t, d in zip(owners, times, d_pts):
        d = float(d)
        t = float(t)
        if not _is_interior(d):
            continue
        if not _is_interior(da):
            sign_change.append((a, t, da, d))
        if not _is_interior(db):
            sign_change.append((t, b, d, db))


def _bisect_crossings(scene, origin, direction, intervals):
    if not intervals:
        return []
    a = np.array([iv[0] for iv in intervals], dtype=np.float64)
    b = np.array([iv[1] for iv in intervals], dtype=np.float64)
    da = np.array([iv[2] for iv in intervals], dtype=np.float64)
    entry = np.array(
        [not _is_interior(iv[2]) for iv in intervals], dtype=bool)
    for _ in range(_BISECT_STEPS):
        m = 0.5 * (a + b)
        dm = scene.field(origin + m[:, None] * direction).reshape(-1)
        go_left = (dm < 0.0) != (da < 0.0)
        b = np.where(go_left, m, b)
        a = np.where(go_left, a, m)
        da = np.where(go_left, da, dm)
    t = 0.5 * (a + b)
    return [(float(t[i]), bool(entry[i])) for i in range(t.shape[0])]


def _transform_key_bytes(T) -> bytes:
    return np.asarray(T, dtype=np.float64).tobytes()


def viewport_scene(host) -> CollisionScene | None:
    """The collision scene for a viewport host, cached per host + pose.

    Assembly: every non-None entry of ``host._assembly_instances`` with
    :meth:`GlslSdfCompiler._effective_world_transform`. Part document:
    ``host._part_ref`` with :func:`compose_part_pose`. Neither: None.
    """
    if host is None:
        return None
    instances = getattr(host, '_assembly_instances', None)
    part_ref = getattr(host, '_part_ref', None)

    bodies: list[tuple[object, np.ndarray, str]] = []
    xform_key: list[bytes] = []

    if instances is not None:
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        for inst in instances:
            if inst is None:
                continue
            T = GlslSdfCompiler._effective_world_transform(inst)
            xform_key.append(_transform_key_bytes(T))
            bodies.append((
                getattr(inst, 'part', None),
                T,
                str(getattr(inst, 'name', '')),
            ))
    elif part_ref is not None:
        from kenforma.ui.gl.compiler import compose_part_pose
        T = compose_part_pose(np.eye(4), part_ref)
        xform_key.append(_transform_key_bytes(T))
        name = str(getattr(part_ref, 'name', 'part') or 'part')
        bodies.append((part_ref, T, name))
    else:
        return None

    glsl = getattr(host, '_sdf_glsl', None)
    key = (id(glsl), tuple(xform_key))
    cached = _SCENE_CACHE.get(host)
    if cached is not None and cached[0] == key:
        return cached[1]
    scene = CollisionScene.from_bodies(bodies)
    _SCENE_CACHE[host] = (key, scene)
    return scene
