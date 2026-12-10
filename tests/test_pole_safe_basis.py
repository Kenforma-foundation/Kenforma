"""
tests/test_pole_safe_basis.py
=============================
One look-at basis, shared by ``camera_ray``, ``culling._basis`` and
the fragment shader.

Away from the poles the helper must reproduce the old per-site
formulas. At the poles those formulas disagreed; both call sites now
follow :func:`kenforma.gpu.view_basis.pole_safe_basis`, including
when eye and target only become a pure axis after float32 rounding.

Nothing here needs a display. The shader check reads source.
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu.culling import _basis as culling_basis
from kenforma.gpu.face_pick import camera_ray
from kenforma.gpu.view_basis import (
    POLE_PARALLEL_EPS,
    _basis_without_pole_fallback,
    pole_safe_basis,
)

_Y = np.array([0.0, 1.0, 0.0])
_Z = np.array([0.0, 0.0, 1.0])

_SHADERS = (
    Path(__file__).resolve().parents[1]
    / 'kenforma' / 'ui' / 'gl' / 'shaders.py'
)


def _old_culling_basis(eye, target):
    """The Z-up cross the shared helper is checked against.

    Reference is +Z, then +Y, then +X. The name is historical.
    """
    eye = np.asarray(eye, dtype=np.float64)
    tgt = np.asarray(target, dtype=np.float64)
    fwd = tgt - eye
    n = float(np.linalg.norm(fwd))
    fwd = fwd / n if n > 1e-12 else np.array([0.0, 0.0, -1.0])
    right = np.cross(fwd, _Z)
    n = float(np.linalg.norm(right))
    if n <= 1e-9:
        right = np.cross(fwd, _Y)
        n = float(np.linalg.norm(right))
        if n <= 1e-9:
            right = np.cross(fwd, np.array([1.0, 0.0, 0.0]))
            n = float(np.linalg.norm(right))
    right = right / n
    up = np.cross(right, fwd)
    return fwd, right, up


def _old_camera_ray_basis(eye, target):
    """Off-pole ``camera_ray`` basis: cross the look with world +Z."""
    eye = np.asarray(eye, dtype=np.float64)
    tgt = np.asarray(target, dtype=np.float64)
    fwd = tgt - eye
    n = float(np.linalg.norm(fwd))
    fwd = fwd / n
    right = np.cross(fwd, _Z)
    rn = float(np.linalg.norm(right))
    if rn < 1e-12:
        right = np.array([1.0, 0.0, 0.0])
    else:
        right = right / rn
    up = np.cross(right, fwd)
    return fwd, right, up


def _assert_orthonormal(fwd, right, up, atol=1e-9):
    assert np.isfinite(fwd).all()
    assert np.isfinite(right).all()
    assert np.isfinite(up).all()
    assert abs(float(np.linalg.norm(fwd)) - 1.0) <= atol
    assert abs(float(np.linalg.norm(right)) - 1.0) <= atol
    assert abs(float(np.linalg.norm(up)) - 1.0) <= atol
    assert abs(float(np.dot(fwd, right))) <= atol
    assert abs(float(np.dot(fwd, up))) <= atol
    assert abs(float(np.dot(right, up))) <= atol
    np.testing.assert_allclose(up, np.cross(right, fwd), atol=atol)
    # Camera frame (right, up, -forward) is right-handed.
    det = float(np.linalg.det(np.column_stack((right, up, -fwd))))
    assert abs(det - 1.0) <= atol


def _rays_match_culling(eye, target, atol=1e-6):
    """``camera_ray`` directions are the culling basis, to ``atol``."""
    fwd, right, up = culling_basis(eye, target)
    _assert_orthonormal(fwd, right, up)
    w, h = 800, 600
    fov = 45.0
    scale = math.tan(math.radians(fov * 0.5))
    for px, py in ((400.0, 300.0), (520.0, 300.0), (400.0, 420.0),
                   (20.0, 40.0)):
        uv_x = (px - w * 0.5) / h
        uv_y = (py - h * 0.5) / h
        expect = fwd + scale * (uv_x * right + uv_y * up)
        expect = expect / np.linalg.norm(expect)
        _origin, got = camera_ray(px, py, w, h, eye, target, fov)
        assert np.isfinite(got).all()
        np.testing.assert_allclose(got, expect, atol=atol)


def _collapsed_pair(axis, sign):
    """Eye/target whose lateral offset exists only before float32.

    At 4096 the float32 ulp is 1/2048. A 1e-4 lateral shift rounds
    away, so the float32 look is exactly ``sign`` along ``axis``.
    The float64 look is not.
    """
    base = np.float64(4096.0)
    lateral = np.float64(1.0e-4)
    eye = np.full(3, base, dtype=np.float64)
    delta = np.full(3, lateral, dtype=np.float64)
    delta[axis] = np.float64(sign)
    target = eye + delta
    eye32 = eye.astype(np.float32).astype(np.float64)
    tgt32 = target.astype(np.float32).astype(np.float64)
    for i in range(3):
        assert eye[i] != target[i]
        if i == axis:
            assert eye32[i] != tgt32[i]
        else:
            assert eye32[i] == tgt32[i]
    return eye, target


def _off_pole_directions():
    """Float32-exact directions, none near world +Z.

    Four by five by four integer/half steps, with the near-vertical
    ones dropped. That is a grid of about fifty or more.
    """
    directions = []
    for x in (-2.0, -1.0, 1.0, 2.0):
        for y in (-1.0, -0.5, 0.0, 0.5, 1.0):
            for z in (-2.0, -1.0, 1.0, 2.0):
                v = np.array([x, y, z], dtype=np.float64)
                unit = v / np.linalg.norm(v)
                if float(np.linalg.norm(np.cross(unit, _Z))) < 0.35:
                    continue
                directions.append(v)
    return directions


class TestPoles:
    """Exact axes, and the same axes after float32 rounding."""

    @pytest.mark.parametrize('target', [
        (0.0, 0.0, 1.0),
        (0.0, 0.0, -1.0),
        (0.0, 1.0, 0.0),
        (0.0, -1.0, 0.0),
    ])
    def test_exact_axis_is_finite_and_both_sites_agree(self, target):
        eye = (0.0, 0.0, 0.0)
        fwd, right, up = pole_safe_basis(eye, target)
        _assert_orthonormal(fwd, right, up)
        np.testing.assert_allclose(fwd, target, atol=1e-12)
        _rays_match_culling(eye, target, atol=1e-6)
        routed = culling_basis(eye, target)
        for got, want in zip((fwd, right, up), routed):
            np.testing.assert_allclose(got, want, atol=1e-12)

    @pytest.mark.parametrize('axis,sign', [
        (2, 1.0),
        (2, -1.0),
        (1, 1.0),
        (1, -1.0),
    ])
    def test_float32_collapsed_offset_stays_finite(self, axis, sign):
        eye, target = _collapsed_pair(axis, sign)
        fwd, right, up = pole_safe_basis(eye, target)
        _assert_orthonormal(fwd, right, up)
        expect = np.zeros(3)
        expect[axis] = sign
        np.testing.assert_allclose(fwd, expect, atol=1e-6)
        _rays_match_culling(eye, target, atol=1e-6)

    def test_exact_z_pole_matches_the_plus_y_fallback(self):
        """Looking along ±Z uses the +Y fallback, then the basis agrees."""
        eye = (0.0, 0.0, 0.0)
        for sign in (1.0, -1.0):
            target = (0.0, 0.0, sign)
            got = pole_safe_basis(eye, target)
            old = _old_culling_basis(eye, target)
            for g, w in zip(got, old):
                np.testing.assert_allclose(g, w, atol=1e-12)
            _assert_orthonormal(*got)

    def test_forward_parallel_to_z_uses_plus_y(self):
        """Fallback order: caller's up, then +Z, then +Y.

        With ``up = +Z`` and forward along +Z, the first two
        references are parallel to forward, so right is
        ``normalize(cross(forward, +Y))``.
        """
        fwd, right, up = pole_safe_basis(
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0), up=(0.0, 0.0, 1.0))
        _assert_orthonormal(fwd, right, up)
        np.testing.assert_allclose(right, (-1.0, 0.0, 0.0), atol=1e-12)
        np.testing.assert_allclose(up, (0.0, 1.0, 0.0), atol=1e-12)

        fwd, right, up = pole_safe_basis(
            (0.0, 0.0, 0.0), (0.0, 0.0, -1.0), up=(0.0, 0.0, 1.0))
        _assert_orthonormal(fwd, right, up)
        np.testing.assert_allclose(right, (1.0, 0.0, 0.0), atol=1e-12)


class TestOffPoleUnchanged:
    def test_grid_matches_the_old_per_site_bases(self):
        directions = _off_pole_directions()
        assert len(directions) >= 50
        eye = np.array([4.0, -2.0, 8.0], dtype=np.float64)
        # The eye is already a float32 value, so the helper's rounding
        # is a no-op and the comparison is the old arithmetic.
        assert np.array_equal(eye, eye.astype(np.float32).astype(np.float64))
        for direction in directions:
            assert np.array_equal(
                direction, direction.astype(np.float32).astype(np.float64))
            target = eye + direction
            got = pole_safe_basis(eye, target)
            for old in (_old_culling_basis(eye, target),
                        _old_camera_ray_basis(eye, target)):
                for g, w in zip(got, old):
                    np.testing.assert_allclose(g, w, atol=1e-12)
            routed = culling_basis(eye, target)
            for g, w in zip(got, routed):
                np.testing.assert_allclose(g, w, atol=1e-12)
            _rays_match_culling(eye, target, atol=1e-12)


class TestShaderParity:
    def test_shader_uses_the_helper_threshold_and_order(self):
        text = _SHADERS.read_text(encoding='utf-8')
        marker = 'kenforma.gpu.view_basis.pole_safe_basis'
        start = text.find(marker)
        assert start != -1, 'shader does not name pole_safe_basis'
        end = text.find('vec3 rd', start)
        assert end != -1
        block = text[start:end]

        token = format(POLE_PARALLEL_EPS, '.0e').replace('e-0', 'e-')
        assert token == '1e-9'
        assert POLE_PARALLEL_EPS == 1e-9
        assert re.search(
            rf'length\s*\(\s*right\s*\)\s*<\s*{re.escape(token)}',
            block,
        ), block

        y = r'vec3\s*\(\s*0\.0\s*,\s*1\.0\s*,\s*0\.0\s*\)'
        x = r'vec3\s*\(\s*1\.0\s*,\s*0\.0\s*,\s*0\.0\s*\)'
        primary = re.search(r'cross\s*\(\s*fwd\s*,\s*refUp\s*\)', block)
        assert primary, block
        crosses = [
            (m.group(0), m.start())
            for m in re.finditer(rf'cross\s*\(\s*fwd\s*,\s*(?:{y}|{x})\s*\)', block)
        ]
        assert len(crosses) == 2, crosses
        # fallback +Y, then +X when forward is parallel to +Y.
        assert re.search(y, crosses[0][0])
        assert re.search(x, crosses[1][0])
        assert primary.start() < crosses[0][1] < crosses[1][1]
        assert 'uCamUp' in block
        assert re.search(r'fallback', block, re.IGNORECASE)
        assert 'parallel to +Y' in block


class TestNegativeControl:
    def test_without_the_fallback_the_pole_is_nan(self):
        eye, target = _collapsed_pair(2, 1.0)
        fwd, right, up = pole_safe_basis(eye, target)
        _assert_orthonormal(fwd, right, up)
        with np.errstate(invalid='ignore', divide='ignore'):
            _bad_fwd, bad_right, bad_up = _basis_without_pole_fallback(
                eye, target)
        assert not np.isfinite(bad_right).all()
        assert not np.isfinite(bad_up).all()

        with np.errstate(invalid='ignore', divide='ignore'):
            _bad_fwd, bad_right, bad_up = _basis_without_pole_fallback(
                (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        assert not np.isfinite(bad_right).all()
        assert not np.isfinite(bad_up).all()
