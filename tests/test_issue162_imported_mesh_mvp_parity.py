"""Tests for Issue #162: Exact 3D->NDC parity between SDF raymarcher and look_at_mvp."""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.gl.camera import OrbitCamera, screen_up
from kenforma.ui.gl.imported_mesh import look_at_mvp
from kenforma.ui.gl.loft_fallback import sdf_match_mvp
from kenforma.ui.viewcube import home_angles


def _sdf_raymarcher_ndc(
    camera: OrbitCamera,
    point_m: np.ndarray,
    width: int,
    height: int,
) -> tuple[float, float]:
    """Exact fragment-shader projection from ``shaders.py:1122-1152``.

    ``uv = (gl_FragCoord.xy - res * 0.5) / res.y``
    ``rd = normalize(fwd + tan(fov / 2) * (uv.x * right + uv.y * up))``
    """
    eye = np.asarray(camera.position(), dtype=np.float64)
    target = np.asarray(camera.target, dtype=np.float64)
    ref_up = screen_up(camera) or (0.0, 0.0, 1.0)
    fwd, right, up = pole_safe_basis(eye, target, ref_up)

    rel = np.asarray(point_m, dtype=np.float64) - eye
    z_along = float(np.dot(rel, fwd))
    assert z_along > 0.0, f'point {point_m} is behind camera'

    fov_tan = math.tan(math.radians(float(camera.fov) * 0.5))
    uv_x = float(np.dot(rel, right)) / (z_along * fov_tan)
    uv_y = float(np.dot(rel, up)) / (z_along * fov_tan)

    frag_x = uv_x * float(height) + 0.5 * float(width)
    frag_y = uv_y * float(height) + 0.5 * float(height)
    ndc_x = 2.0 * frag_x / float(width) - 1.0
    ndc_y = 2.0 * frag_y / float(height) - 1.0
    return ndc_x, ndc_y


def _mvp_ndc(mvp: np.ndarray, point_m: np.ndarray) -> tuple[float, float]:
    clip = mvp.astype(np.float64) @ np.array(
        [float(point_m[0]), float(point_m[1]), float(point_m[2]), 1.0],
        dtype=np.float64,
    )
    assert clip[3] > 0.0, f'clip.w <= 0 ({clip[3]}) for point {point_m}'
    return float(clip[0] / clip[3]), float(clip[1] / clip[3])


# Concept4_SubDBody bbox corners + centre + PlanetaryHub7075 sample points (SI metres)
_SAMPLE_POINTS_M = [
    np.array([-1.034, -1.091, 0.430]),
    np.array([4.485, 1.091, 1.441]),
    np.array([4.485, -1.091, 0.430]),
    np.array([-1.034, 1.091, 1.441]),
    np.array([1.725, 0.000, 0.935]),   # Concept4 body centre
    np.array([0.000, 0.850, 0.380]),   # Front-left PlanetaryHub7075
    np.array([3.200, -0.850, 0.380]),  # Rear-right PlanetaryHub7075
]


@pytest.mark.parametrize(
    'azimuth,elevation',
    [
        home_angles(),         # Default home iso
        (0.0, 0.0),            # Front (+X/-Y)
        (90.0, 0.0),           # Right
        (0.0, 89.9),           # Top (near +Z pole)
        (0.0, -89.9),          # Bottom (near -Z pole)
        (137.5, 28.0),         # Arbitrary oblique orbit
        (-62.0, -18.5),        # Underside orbit
    ],
)
@pytest.mark.parametrize(
    'width,height',
    [
        (1280, 720),           # Landscape 16:9
        (692, 818),            # Portrait (editor pane open)
        (1000, 1000),          # Square
    ],
)
@pytest.mark.parametrize('fov', [35.0, 45.0, 60.0])
def test_look_at_mvp_matches_sdf_raymarcher_ndc(
    azimuth: float,
    elevation: float,
    width: int,
    height: int,
    fov: float,
) -> None:
    """Every 3D world point projects to the exact same NDC (< 1e-5) as the SDF shader."""
    cam = OrbitCamera()
    cam.azimuth = float(azimuth)
    cam.elevation = float(elevation)
    cam.fov = float(fov)
    cam.fit((-1.034, -1.091, 0.430), (4.485, 1.091, 1.441), margin=2.2)

    mvp = look_at_mvp(cam, width, height)
    assert mvp.shape == (4, 4)
    assert mvp.dtype == np.float32
    assert mvp.flags['C_CONTIGUOUS']

    max_err = 0.0
    for pt in _SAMPLE_POINTS_M:
        sx, sy = _sdf_raymarcher_ndc(cam, pt, width, height)
        mx, my = _mvp_ndc(mvp, pt)
        err = max(abs(sx - mx), abs(sy - my))
        max_err = max(max_err, err)

    assert max_err < 1e-5, (
        f'NDC mismatch {max_err:.3e} >= 1e-5 for az={azimuth}, el={elevation}, '
        f'{width}x{height}, fov={fov}'
    )


def test_look_at_mvp_agrees_with_sdf_match_mvp_on_ndc_xy() -> None:
    """``look_at_mvp`` and ``loft_fallback.sdf_match_mvp`` produce identical NDC (x, y)."""
    cam = OrbitCamera()
    cam.azimuth, cam.elevation = home_angles()
    cam.fit((-1.034, -1.091, 0.430), (4.485, 1.091, 1.441), margin=2.2)

    mvp_imp = look_at_mvp(cam, 1440, 900)
    mvp_loft = sdf_match_mvp(cam, 1440, 900)

    for pt in _SAMPLE_POINTS_M:
        ix, iy = _mvp_ndc(mvp_imp, pt)
        lx, ly = _mvp_ndc(mvp_loft, pt)
        assert abs(ix - lx) < 1e-6
        assert abs(iy - ly) < 1e-6


def test_look_at_mvp_world_z_up_points_upward_on_screen() -> None:
    """Regression guard: moving +Z in world space must increase NDC Y (Z-up, not Y-up)."""
    cam = OrbitCamera()
    cam.azimuth, cam.elevation = home_angles()
    cam.target = np.array([0.0, 0.0, 0.0], dtype=np.float64)
    cam.distance = 2.0

    mvp = look_at_mvp(cam, 1280, 720)
    _x0, y0 = _mvp_ndc(mvp, np.array([0.0, 0.0, 0.0]))
    _x1, y1 = _mvp_ndc(mvp, np.array([0.0, 0.0, 0.5]))
    assert y1 > y0 + 0.1, f'World +Z did not project upward on screen: y0={y0}, y1={y1}'
