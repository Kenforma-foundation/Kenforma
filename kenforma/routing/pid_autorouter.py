"""Orthogonal/45-deg A* obstacle-avoiding pipe/tube auto-router from P&ID netlist (Sprint 115 Track 1).

Routes 3D pipe/tube runs between P&ID netlist ports while avoiding 3D AABB
keep-out obstacles, minimizing elbows via turn penalties, enforcing minimum
bend radius & optional gravity-drain slope, and generating a spool BOM.

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class KeepoutBox3D:
    """3D axis-aligned obstacle box (mm) that auto-routed pipes must avoid."""

    obstacle_id: str
    min_xyz_mm: tuple[float, float, float]
    max_xyz_mm: tuple[float, float, float]

    def contains_point(self, pt: tuple[float, float, float], pad_mm: float = 0.0) -> bool:
        return (
            self.min_xyz_mm[0] - pad_mm <= pt[0] <= self.max_xyz_mm[0] + pad_mm
            and self.min_xyz_mm[1] - pad_mm <= pt[1] <= self.max_xyz_mm[1] + pad_mm
            and self.min_xyz_mm[2] - pad_mm <= pt[2] <= self.max_xyz_mm[2] + pad_mm
        )


@dataclass(frozen=True)
class PidPipeRunSpec:
    """Single P&ID netlist pipe run to auto-route in 3D."""

    line_id: str
    start_xyz_mm: tuple[float, float, float]
    end_xyz_mm: tuple[float, float, float]
    pipe_od_mm: float = 48.3
    min_bend_radius_mm: float = 75.0
    clearance_mm: float = 15.0
    gravity_slope_pct: float = 0.0
    allow_45_deg: bool = True
    grid_step_mm: float = 50.0
    material: str = 'ss_316l'


@dataclass(frozen=True)
class RoutedPipeRun:
    """Auto-routed 3D pipe polyline, bend count, slope drop & compliance."""

    line_id: str
    waypoints_mm: tuple[tuple[float, float, float], ...]
    total_length_mm: float
    n_bends: int
    n_45_bends: int
    n_90_bends: int
    gravity_drop_mm: float
    obstacle_clear: bool
    bend_spacing_ok: bool


@dataclass(frozen=True)
class PidAutorouteReport:
    """Netlist auto-routing result with spool BOM summary."""

    n_lines: int
    total_pipe_length_mm: float
    total_elbows: int
    all_clear: bool
    runs: tuple[RoutedPipeRun, ...]
    spool_bom: tuple[dict[str, object], ...]


def _grid_neighbors(allow_45: bool) -> list[tuple[int, int, int, float]]:
    dirs: list[tuple[int, int, int, float]] = [
        (1, 0, 0, 1.0), (-1, 0, 0, 1.0),
        (0, 1, 0, 1.0), (0, -1, 0, 1.0),
        (0, 0, 1, 1.0), (0, 0, -1, 1.0),
    ]
    if allow_45:
        s2 = math.sqrt(2.0)
        dirs.extend([
            (1, 1, 0, s2), (1, -1, 0, s2), (-1, 1, 0, s2), (-1, -1, 0, s2),
        ])
    return dirs


def _simplify_collinear(pts: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    if len(pts) <= 2:
        return pts
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = out[-1], pts[i], pts[i + 1]
        v1 = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
        v2 = (p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2])
        l1 = math.sqrt(sum(c * c for c in v1))
        l2 = math.sqrt(sum(c * c for c in v2))
        if l1 < 1e-9 or l2 < 1e-9:
            continue
        dot = sum(v1[k] * v2[k] for k in range(3)) / (l1 * l2)
        if dot < 0.9999:
            out.append(p1)
    out.append(pts[-1])
    return out


def _astar_route(
    spec: PidPipeRunSpec,
    obstacles: Sequence[KeepoutBox3D],
) -> list[tuple[float, float, float]]:
    step = spec.grid_step_mm
    if step <= 0.0:
        raise ValueError('grid_step_mm must be positive')
    pad = 0.5 * spec.pipe_od_mm + spec.clearance_mm

    def _to_grid(p: tuple[float, float, float]) -> tuple[int, int, int]:
        return (round(p[0] / step), round(p[1] / step), round(p[2] / step))

    def _to_world(g: tuple[int, int, int]) -> tuple[float, float, float]:
        return (g[0] * step, g[1] * step, g[2] * step)

    start_g = _to_grid(spec.start_xyz_mm)
    goal_g = _to_grid(spec.end_xyz_mm)
    if start_g == goal_g:
        return [spec.start_xyz_mm, spec.end_xyz_mm]

    # Bounding search box with generous detour margin
    bmin = (
        min(start_g[0], goal_g[0]) - 6,
        min(start_g[1], goal_g[1]) - 6,
        min(start_g[2], goal_g[2]) - 4,
    )
    bmax = (
        max(start_g[0], goal_g[0]) + 6,
        max(start_g[1], goal_g[1]) + 6,
        max(start_g[2], goal_g[2]) + 4,
    )

    def _blocked(g: tuple[int, int, int]) -> bool:
        if g == start_g or g == goal_g:
            return False
        w = _to_world(g)
        return any(obs.contains_point(w, pad_mm=pad) for obs in obstacles)

    neighbors = _grid_neighbors(spec.allow_45_deg)
    # State = (gx, gy, gz, dir_idx) where dir_idx = -1 at start
    start_state = (start_g[0], start_g[1], start_g[2], -1)
    g_cost: dict[tuple[int, int, int, int], float] = {start_state: 0.0}
    parent: dict[tuple[int, int, int, int], tuple[int, int, int, int]] = {}
    pq: list[tuple[float, tuple[int, int, int, int]]] = [(0.0, start_state)]
    goal_state: tuple[int, int, int, int] | None = None

    while pq:
        _, cur = heapq.heappop(pq)
        cx, cy, cz, cdir = cur
        if (cx, cy, cz) == goal_g:
            goal_state = cur
            break
        cur_g = g_cost[cur]
        for d_idx, (dx, dy, dz, d_len) in enumerate(neighbors):
            nx, ny, nz = cx + dx, cy + dy, cz + dz
            if not (bmin[0] <= nx <= bmax[0] and bmin[1] <= ny <= bmax[1] and bmin[2] <= nz <= bmax[2]):
                continue
            if _blocked((nx, ny, nz)):
                continue
            turn_pen = 0.0 if (cdir == -1 or cdir == d_idx) else 0.75
            ng = cur_g + d_len + turn_pen
            nxt = (nx, ny, nz, d_idx)
            if ng < g_cost.get(nxt, float('inf')):
                g_cost[nxt] = ng
                parent[nxt] = cur
                h = math.sqrt((goal_g[0] - nx) ** 2 + (goal_g[1] - ny) ** 2 + (goal_g[2] - nz) ** 2)
                heapq.heappush(pq, (ng + h, nxt))

    if goal_state is None:
        raise RuntimeError(f'No obstacle-free route found for line {spec.line_id!r}')

    chain: list[tuple[float, float, float]] = []
    node: tuple[int, int, int, int] | None = goal_state
    while node is not None:
        chain.append(_to_world((node[0], node[1], node[2])))
        node = parent.get(node)
    chain.reverse()
    chain[0] = spec.start_xyz_mm
    chain[-1] = spec.end_xyz_mm
    return _simplify_collinear(chain)


def autoroute_pid_netlist(
    runs: Sequence[PidPipeRunSpec],
    obstacles: Sequence[KeepoutBox3D] = (),
) -> PidAutorouteReport:
    """Auto-route all P&ID pipe runs around 3D obstacles and compile a spool BOM."""
    if not runs:
        raise ValueError('At least one PidPipeRunSpec is required')

    routed_runs: list[RoutedPipeRun] = []
    bom_rows: list[dict[str, object]] = []

    for spec in runs:
        raw_pts = _astar_route(spec, obstacles)
        # Apply optional gravity-drain slope along cumulative horizontal distance
        pts: list[tuple[float, float, float]] = [raw_pts[0]]
        cum_h = 0.0
        for i in range(1, len(raw_pts)):
            p0, p1 = raw_pts[i - 1], raw_pts[i]
            cum_h += math.hypot(p1[0] - p0[0], p1[1] - p0[1])
            dz_slope = -(spec.gravity_slope_pct / 100.0) * cum_h
            pts.append((p1[0], p1[1], p1[2] + dz_slope))

        tot_len = 0.0
        min_seg = float('inf')
        for i in range(len(pts) - 1):
            seg = math.sqrt(sum((pts[i + 1][k] - pts[i][k]) ** 2 for k in range(3)))
            tot_len += seg
            min_seg = min(min_seg, seg)

        n_45 = n_90 = 0
        for i in range(1, len(pts) - 1):
            v1 = tuple(pts[i][k] - pts[i - 1][k] for k in range(3))
            v2 = tuple(pts[i + 1][k] - pts[i][k] for k in range(3))
            l1 = math.sqrt(sum(c * c for c in v1))
            l2 = math.sqrt(sum(c * c for c in v2))
            dot = max(-1.0, min(1.0, sum(v1[k] * v2[k] for k in range(3)) / max(l1 * l2, 1e-12)))
            ang = math.degrees(math.acos(dot))
            if abs(ang - 45.0) < 15.0:
                n_45 += 1
            elif ang >= 15.0:
                n_90 += 1

        pad = 0.5 * spec.pipe_od_mm + spec.clearance_mm
        clear = all(
            not obs.contains_point(p, pad_mm=pad)
            for p in pts[1:-1]
            for obs in obstacles
        )
        gravity_drop = (spec.gravity_slope_pct / 100.0) * cum_h
        bend_ok = min_seg >= spec.min_bend_radius_mm or (n_45 + n_90) == 0

        routed_runs.append(
            RoutedPipeRun(
                line_id=spec.line_id,
                waypoints_mm=tuple(pts),
                total_length_mm=tot_len,
                n_bends=n_45 + n_90,
                n_45_bends=n_45,
                n_90_bends=n_90,
                gravity_drop_mm=gravity_drop,
                obstacle_clear=clear,
                bend_spacing_ok=bend_ok,
            )
        )
        bom_rows.append({
            'line_id': spec.line_id,
            'material': spec.material,
            'od_mm': spec.pipe_od_mm,
            'pipe_length_mm': round(tot_len, 2),
            'elbows_45': n_45,
            'elbows_90': n_90,
        })

    return PidAutorouteReport(
        n_lines=len(routed_runs),
        total_pipe_length_mm=sum(r.total_length_mm for r in routed_runs),
        total_elbows=sum(r.n_bends for r in routed_runs),
        all_clear=all(r.obstacle_clear for r in routed_runs),
        runs=tuple(routed_runs),
        spool_bom=tuple(bom_rows),
    )
