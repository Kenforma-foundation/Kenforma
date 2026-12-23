"""Regression tests for Issue #225: smooth SDF shader normalEpsilon and hitTolerance."""

from __future__ import annotations

import math
import subprocess
import sys

from kenforma.ui.gl import shaders


def _pixel_footprint(t: float, fov_deg: float = 45.0, res_y: float = 900.0) -> float:
    return t * math.tan(math.radians(fov_deg * 0.5)) / max(res_y, 1.0)


def _normal_epsilon(t: float, fov_deg: float = 45.0, res_y: float = 900.0) -> float:
    px = _pixel_footprint(t, fov_deg=fov_deg, res_y=res_y)
    return min(max(px * 0.75, 1e-5), 2.5e-4)


def _hit_tolerance_clipped(t: float, fov_deg: float = 45.0, res_y: float = 900.0) -> float:
    eps = 5e-5
    legacy = eps * (1.0 + t * 0.05)
    px = _pixel_footprint(t, fov_deg=fov_deg, res_y=res_y)
    return min(max(px * 0.75, 1e-6), legacy)


def test_shader_normal_epsilon_eliminates_20x_step_jump():
    """normalEpsilon(t) must be a continuous pixel-footprint clamp, never a 20x jump at px == EPS."""
    src = shaders._FRAG_TEMPLATE
    body = src.split('float normalEpsilon(float t)', 1)[1].split('\n}', 1)[0]
    assert 'return 0.0005' not in body
    assert 'if (px >= EPS)' not in body
    assert 'clamp(px * 0.75, 1e-5, 2.5e-4)' in body


def test_shader_hit_tolerance_is_continuous_and_preserves_unclipped_guard():
    """hitTolerance(t) preserves unclipped fast-return and clamps smoothly under section cuts."""
    src = shaders._FRAG_TEMPLATE
    body = src.split('float hitTolerance(float t)', 1)[1].split('\n}', 1)[0]
    assert body.index('if (uClipEnabled == 0) return legacy;') < body.index('float px = pixelFootprint(t);')
    assert 'if (px >= EPS)' not in body
    assert 'clamp(px * 0.75, 1e-6, legacy)' in body


def test_shader_calc_normal_guards_zero_gradient():
    """calcNormal() avoids normalize(vec3(0.0)) NaN tears on degenerate seam taps."""
    src = shaders._FRAG_TEMPLATE
    body = src.split('vec3 calcNormal(vec3 p, float t)', 1)[1].split('\n}', 1)[0]
    assert 'length(g)' in body
    assert '1e-12' in body


def test_precision_ramps_are_continuous_across_zoom_sweep():
    """Across 1 mm..10 m camera distances, normalEpsilon and clipped hitTolerance have no step jumps."""
    ts = [1e-3 * (10.0 ** (4.0 * i / 999.0)) for i in range(1000)]
    ne = [_normal_epsilon(t) for t in ts]
    ht = [_hit_tolerance_clipped(t) for t in ts]

    assert ne[0] == 1e-5
    assert ne[-1] == 2.5e-4
    assert ht[0] == 1e-6
    for i in range(len(ts) - 1):
        assert ne[i + 1] >= ne[i] - 1e-15
        assert ht[i + 1] >= ht[i] - 1e-15
        # Smooth ramp: adjacent log-spaced distances (1% apart) never jump > 5%
        assert ne[i + 1] / ne[i] <= 1.05
        assert ht[i + 1] / ht[i] <= 1.05

    # Specifically at px ~= EPS (0.05 mm), normalEpsilon stays sub-pixel (~0.0375 mm), not 0.5 mm
    t_cross = 5e-5 * 900.0 / math.tan(math.radians(22.5))
    assert _normal_epsilon(t_cross * 0.99) < 4.0e-5
    assert _normal_epsilon(t_cross * 1.01) < 4.0e-5


def test_zero_occ_import_hygiene_shaders():
    """Importing kenforma.ui.gl.shaders must not eagerly import OCC."""
    code = (
        "import sys, kenforma.ui.gl.shaders; "
        "bad = [m for m in sys.modules if m.startswith('OCC')]; "
        "assert not bad, f'Forbidden eager OCC imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
