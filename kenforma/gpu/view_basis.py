"""
kenforma.gpu.view_basis
=======================
One pole-safe look-at basis for the raymarcher.

``camera_ray``, ``culling._basis`` and the fragment shader each used
to build right/up from ``(eye, target, up)`` and each guarded the
pole on its own. The three guards did not agree: picking fell back
to ``(1, 0, 0)`` at ``1e-12``, culling crossed with ``+Z`` at
``1e-9``, and the shader mirrored culling. This module is the one
construction.

It lives here, not on ``culling`` or ``face_pick``, so neither
imports the other for a three-vector helper. It does not live on
``kenforma.ui.gl.camera`` either: that module is the orbit
(azimuth, elevation, distance), and the GPU package must not depend
on the UI camera to know which way is right. ``kenforma.gpu.utils``
is the device probe, not view math.

The shader cannot import Python. Its basis block names
:func:`pole_safe_basis` as the source of truth and keeps the same
threshold and the same fallback order.
"""

from __future__ import annotations

import numpy as np

#: ``|cross(forward, reference)|`` below this treats the two as
#: parallel. The fragment shader uses this same constant.
POLE_PARALLEL_EPS = 1e-9

#: Tried in this order once ``up`` itself is parallel to forward.
#: The default ``up`` is world +Z. Then ``+Y``, then ``+X`` if
#: forward is also parallel to ``+Y``.
_FALLBACK_Y = np.array((0.0, 1.0, 0.0), dtype=np.float64)
_FALLBACK_X = np.array((1.0, 0.0, 0.0), dtype=np.float64)

__all__ = ['POLE_PARALLEL_EPS', 'pole_safe_basis']


def _vec3(value, dtype) -> np.ndarray:
    arr = np.asarray(value, dtype=dtype).reshape(-1)
    if arr.size != 3:
        raise ValueError('expected 3 components')
    return arr


def _look_forward(eye, target) -> np.ndarray:
    """Unit ``target - eye`` after rounding both to float32.

    ``glUniform3f`` delivers ``uCamPos`` and ``uCamTarget`` as
    float32. Rounding here, before the subtraction, is what makes a
    Python basis match the one the shader normalizes. The cross
    products themselves stay in float64.
    """
    eye_f = _vec3(eye, np.float32).astype(np.float64)
    tgt_f = _vec3(target, np.float32).astype(np.float64)
    fwd = tgt_f - eye_f
    n = float(np.linalg.norm(fwd))
    if n == 0.0:
        raise ValueError('camera position and target coincide')
    return fwd / n


def _as_direction(vector) -> np.ndarray:
    v = _vec3(vector, np.float64)
    n = float(np.linalg.norm(v))
    if n == 0.0:
        return v
    return v / n


def _complete(forward, reference) -> tuple:
    """``(forward, right, up)`` with ``right = normalize(forward × reference)``.

    ``up = right × forward``. In the camera frame ``(right, up,
    -forward)`` that is a right-handed triad, the same handedness
    the shader and the old per-site bases used. No pole guard: a
    parallel reference yields NaN, which is the negative control.
    """
    right = np.cross(forward, reference)
    right = right / float(np.linalg.norm(right))
    up = np.cross(right, forward)
    return forward, right, up


def pole_safe_basis(eye, target, up=(0.0, 0.0, 1.0)):
    """``(forward, right, up)`` for a look-at.

    ``eye`` and ``target`` are rounded to float32 before ``forward``
    is computed. ``up`` is normalized, so the parallel test is the
    sine of the angle and a non-unit up does not move the threshold.

    Reference axis, in order:

    1. ``up`` (world +Z when the caller omits it).
    2. ``+Y``, when ``|cross(forward, up)| < 1e-9``.
    3. ``+X``, when forward is also parallel to ``+Y``
       (``|cross(forward, +Y)| < 1e-9``).

    ``right = normalize(cross(forward, reference))`` and
    ``up_out = cross(right, forward)``.

    Raises ``ValueError`` when the float32 eye and target coincide.
    """
    forward = _look_forward(eye, target)
    reference = _as_direction(up)
    right = np.cross(forward, reference)
    if float(np.linalg.norm(right)) < POLE_PARALLEL_EPS:
        reference = _FALLBACK_Y
        right = np.cross(forward, reference)
        if float(np.linalg.norm(right)) < POLE_PARALLEL_EPS:
            reference = _FALLBACK_X
    return _complete(forward, reference)


def _basis_without_pole_fallback(eye, target, up=(0.0, 0.0, 1.0)):
    """:func:`pole_safe_basis` with the parallel-axis fallback removed.

    Same float32 eye/target rounding. At a pole
    ``normalize(cross(forward, up))`` divides by zero and right/up
    are NaN. Not a renderer path — the negative control calls it to
    show the fallback is what keeps the pole finite.
    """
    return _complete(_look_forward(eye, target), _as_direction(up))
