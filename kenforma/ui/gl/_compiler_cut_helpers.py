"""Small geometry helpers for SDF compiler cuts, revolves, and off-XY circles.

Zero eager OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from typing import Callable, Sequence


def blind_cut_span(
    plane_offset: float,
    depth: float,
    sign: float,
    symmetric: bool,
) -> tuple[float, float]:
    """Return ``(center, height)`` along the cut normal preserving blind depth.

    One-sided cuts extend ONLY the entry/start face by a tiny scaled epsilon
    ``entry_eps = min(2.0e-5, abs(depth) * 1e-3)`` and shift the center toward
    the entry plane by ``0.5 * entry_eps`` so the blind floor at
    ``plane_offset + sign * depth`` stays at its exact nominal coordinate.
    Symmetric cuts extend both ends by ``entry_eps`` around ``plane_offset``.
    """
    d = float(depth)
    entry_eps = min(2.0e-5, abs(d) * 1e-3)
    if symmetric:
        return float(plane_offset), d + 2.0 * entry_eps
    center = float(plane_offset) + float(sign) * (0.5 * d - 0.5 * entry_eps)
    return center, d + entry_eps


def extend_cut_revolve_axis_pts(
    pts: Sequence[tuple[float, float]],
    *,
    axis_eps: float = 1.0e-6,
    axis_pad: float = 1.0e-3,
) -> list[tuple[float, float]]:
    """Pad ``r = 0`` revolution-axis edges of a ``cut_revolve`` into ``r < 0``.

    When a revolved cut profile has an edge lying on the revolution axis
    ``r = 0``, the 2D polygon SDF evaluates to ``0.0`` right along the bore
    centerline ``(0, 0, z)``, leaving a zero-value seam after
    ``sdf_subtract(d_body, d_cut)``. Detouring each axis-collinear segment
    ``(0, z_a) -> (0, z_b)`` through ``(-axis_pad, z_a) -> (-axis_pad, z_b)``
    makes the 2D cut polygon strictly negative along the empty bore axis while
    keeping flat caps and conical tips at their exact nominal ``z``.
    """
    n = len(pts)
    if n < 3:
        return list(pts)
    out: list[tuple[float, float]] = []
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        out.append(a)
        if (
            a[0] <= axis_eps
            and b[0] <= axis_eps
            and abs(a[1] - b[1]) > axis_eps
        ):
            out.append((-axis_pad, a[1]))
            out.append((-axis_pad, b[1]))
    return out


def circle_extrude_glsl(
    circ,
    plane_name: str,
    center_along_normal: float,
    depth: float,
    yz_call: Callable[[object, float, float], str],
) -> str:
    """Emit axis-aligned cylinder GLSL for a single circle on XY, XZ, or YZ."""
    plane = (plane_name or 'XY').replace('_plane', '').upper()
    cx = float(circ.center.x)
    cy = float(circ.center.y)
    r = float(circ.radius)
    c_n = float(center_along_normal)
    d = float(depth)
    if plane == 'XZ':
        return (
            f"sdf_cylinder("
            f"p - vec3({cx:.6f}, {c_n:.6f}, {cy:.6f}), "
            f"{r:.6f}, {d:.6f})"
        )
    if plane == 'YZ':
        return yz_call(circ, c_n, d)
    return (
        f"sdf_cylinder_z("
        f"p - vec3({cx:.6f}, {cy:.6f}, {c_n:.6f}), "
        f"{r:.6f}, {d:.6f})"
    )
