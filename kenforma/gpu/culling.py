"""
kenforma.gpu.culling
====================
Which instances can affect the image, and how large each one is on
screen. R1 stage 2's CPU half.

What this is for
----------------
Stage 0 measured the assembly frame: 87.0% of primary rays hit nothing
and each still marched ~20 steps through the whole scene. Stage 1 made a
far leaf cost its box distance instead of its SDF. This removes the
instances that cannot contribute at all, and sizes the ones that can, so
a later stage can give a two-pixel part a cheaper representation than a
two-hundred-pixel one.

Culling has to be conservative or it deletes geometry
-----------------------------------------------------
An instance is skipped only when it provably cannot affect any pixel.
"Outside the view frustum" is not that test, because the shader's
``sdf_scene`` is read by more than the primary ray:

    calcNormal      at the hit point — inside the frustum by construction
    calcAO          up to 0.085 m from a visible surface
    softShadow      up to 1.5 m from a visible surface, toward the light
    marchThroughTransparent   along the primary ray

``TIER_SKIP`` is therefore a *primary-ray* cull. The host still stamps
it on instances outside the (optionally padded) frustum so the camera
march keeps its skip, and the BVH node-cull marker still stops a fully
off-screen subtree on that march. ``calcAO`` and ``softShadow`` set
``_cullPrimary = 0`` and walk the same tree with the frustum skip
off, so a caster just outside the view still darkens a visible
surface. ``_lodSkip`` (PVS + 4 px pixel floor) stays on for every
ray — that is the large-N cost lever, not a frustum bit. Product
hide is a different path: ``matHidden`` and the CPU ``hidden``
mask apply to every ray, and the BVH rebuild drops hidden leaves.

A shared-scene pad (:data:`SHADOW_REACH_M` on :func:`frustum_planes`)
remains for callers that still feed one skip bit to every reader of
``sdf_scene``. Shipping shadow and AO do not need that pad: they ignore
frustum skip. Growing the frustum toward the key light would also keep
casters, but it would force primary rays to evaluate them. The split is
the simpler exact rule.

The pad number is still a property of the shader's ``tmax``, and a test
pins the two together, because any remaining shared-scene caller has to
move with the march.

The projection is not a textbook one
------------------------------------
``uFov`` is not the vertical field of view. The fragment shader builds
its ray as::

    uv  = (gl_FragCoord.xy - uResolution * 0.5) / uResolution.y
    rd  = normalize(fwd + tan(uFov/2) * (uv.x * right + uv.y * up))

so ``uv.y`` runs to ±0.5 and ``uv.x`` to ±aspect/2. The visible half
angle vertically is ``atan(0.5 * tan(uFov/2))``, not ``uFov/2`` — a
factor of two that has already cost this seat one wrong test. Everything
here derives from the same expression, and the tests check it against
``kenforma.gpu.face_pick.camera_ray``, which mirrors the shader.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.gpu.view_basis import pole_safe_basis

#: Instance tiers. Stage 2 had two; stage 3 adds the brick grid without
#: renumbering either, because the tier travels in the material texture
#: and a renumber would silently reinterpret every row in flight.
#:
#: TIER_SKIP keeps the value 1 for that reason even though 0 and 1 read
#: naturally as "no" and "yes": the shader's ``matSkipped`` tests for
#: this value exactly, so a tier added above it is not mistaken for it.
TIER_TRACE = 0
TIER_SKIP = 1
#: Sampled from a sparse brick grid instead of traced analytically — the
#: mid tier of §3's table, Andrew's Q1. The representation and the
#: selection rule are in :mod:`kenforma.gpu.brick_grid`; only the number
#: lives here, with the tiers it has to stay distinct from.
TIER_BRICK = 2

#: How far the shadow march reaches from a visible surface, in metres.
#: The shader's own tmax: `softShadow(p + n*0.002, lKeyDir, 0.01, 1.5, ...)`
#: in kenforma/ui/gl/shaders.py. A test pins the two together.
SHADOW_REACH_M = 1.5

#: How far AO samples reach: `0.005 + 0.08 * i/5` for i in 1..5. Smaller
#: than the shadow reach, so the shadow pad covers it; kept because it is
#: the other reader of sdf_scene away from the hit point.
AO_REACH_M = 0.085

#: Key-light direction in ``shadeHit`` before it is normalised.
#: ``vec3(2.0, 3.0, 1.5)`` — a test pins the two together.
KEY_LIGHT_DIR = (2.0, 3.0, 1.5)

#: An instance smaller than this on screen contributes less than a pixel
#: of silhouette and is a candidate for a cheaper representation. Stage 2
#: only measures it; nothing acts on it until stage 3.
SUBPIXEL_RADIUS_PX = 0.5


def _basis(cam_pos, cam_target, up=None):
    """(forward, right, up) — :func:`pole_safe_basis`, same handedness.

    A look shorter than ``1e-12`` in float64, or one that vanishes
    once eye and target are float32, still resolves to looking down
    ``-Z``. That is the historical coincident-camera result, so a
    cull does not raise. Every other pose, including the pole, is
    the shared helper.

    ``up`` None is world +Z. A sketch passes the camera's
    derived up so the cull matches the picture.
    """
    reference = (0.0, 0.0, 1.0) if up is None else up
    eye = np.asarray(cam_pos, dtype=np.float64)
    tgt = np.asarray(cam_target, dtype=np.float64)
    if float(np.linalg.norm(tgt - eye)) <= 1e-12:
        return pole_safe_basis((0.0, 0.0, 0.0), (0.0, 0.0, -1.0), reference)
    try:
        return pole_safe_basis(cam_pos, cam_target, reference)
    except ValueError as exc:
        if 'coincide' not in str(exc):
            raise
        return pole_safe_basis((0.0, 0.0, 0.0), (0.0, 0.0, -1.0), reference)


def frustum_planes(cam_pos, cam_target, fov_deg: float,
                   width: int, height: int,
                   near: float = 0.0, far: float = 20.0,
                   pad_m: float = SHADOW_REACH_M, up=None):
    """Six inward-facing planes as ``(normal, offset)`` pairs.

    A point ``p`` is inside when ``dot(normal, p) + offset >= 0`` for all
    six. ``pad_m`` moves every plane outward by that many metres, which
    is what keeps an off-screen shadow caster in the scene.

    ``far`` defaults to the shader's ``MAX_DIST``: a ray that has gone
    that far has already given up.
    """
    eye = np.asarray(cam_pos, dtype=np.float64)
    fwd, right, up_axis = _basis(cam_pos, cam_target, up)

    # The shader's scale factor, and the uv extents it is multiplied by.
    k = math.tan(math.radians(fov_deg) / 2.0)
    half_y = 0.5                                  # uv.y runs to ±0.5
    half_x = 0.5 * (width / height if height else 1.0)

    planes = []

    def add(normal, point):
        nrm = np.asarray(normal, dtype=np.float64)
        ln = np.linalg.norm(nrm)
        if ln < 1e-12:
            return
        nrm = nrm / ln
        # Offset chosen so dot(n, point) + offset == 0, then relaxed by
        # the pad so the half-space grows outward.
        planes.append((nrm, float(-np.dot(nrm, point) + pad_m)))

    add(fwd, eye + fwd * near)
    add(-fwd, eye + fwd * far)

    # Each side plane contains the eye and the two rays bounding that
    # edge. The edge direction is the shader's own, so the plane is the
    # shader's frustum and not an approximation of it.
    for sx, sy, axis in ((+1, 0, 'x'), (-1, 0, 'x'), (0, +1, 'y'), (0, -1, 'y')):
        edge = fwd + k * (sx * half_x * right + sy * half_y * up_axis)
        # Inward normal: perpendicular to the edge, pointing towards the
        # axis the edge bounds.
        if axis == 'x':
            tangent = up_axis
        else:
            tangent = right
        normal = np.cross(edge, tangent)
        # Orient it so the view centre is inside.
        if np.dot(normal, fwd) < 0:
            normal = -normal
        add(normal, eye)

    return planes


def aabb_visible(planes, bbox_min, bbox_max) -> bool:
    """Conservative: True unless the box lies wholly outside a plane.

    The test uses the box corner *farthest along* each plane normal, so a
    box straddling a plane is kept. False negatives would delete
    geometry; false positives only cost a little work.
    """
    lo = np.asarray(bbox_min, dtype=np.float64)
    hi = np.asarray(bbox_max, dtype=np.float64)
    for normal, offset in planes:
        # The corner most likely to be inside this half-space.
        corner = np.where(normal >= 0, hi, lo)
        if float(np.dot(normal, corner)) + offset < 0.0:
            return False
    return True


def projected_radius_px(bbox_min, bbox_max, cam_pos, fov_deg: float,
                        height_px: int) -> float:
    """Screen radius in pixels of the box's bounding sphere.

    The pixel scale comes from the same expression the shader uses: one
    unit of ``uv`` is ``height_px`` pixels, and a world offset ``r`` at
    distance ``d`` maps to ``r / (d * tan(uFov/2))`` of uv.

    A box containing the camera returns infinity — it fills the screen,
    and no tier below "trace it" is right for it.
    """
    lo = np.asarray(bbox_min, dtype=np.float64)
    hi = np.asarray(bbox_max, dtype=np.float64)
    centre = (lo + hi) * 0.5
    radius = float(np.linalg.norm(hi - lo)) * 0.5

    eye = np.asarray(cam_pos, dtype=np.float64)
    dist = float(np.linalg.norm(centre - eye))
    if dist <= radius:
        return float('inf')

    k = math.tan(math.radians(fov_deg) / 2.0)
    if k <= 0:
        return float('inf')
    return (radius / (dist * k)) * float(height_px)


def select_tiers(bounds, cam_pos, cam_target, fov_deg: float,
                 width: int, height: int,
                 near: float = 0.0, far: float = 20.0,
                 pad_m: float = SHADOW_REACH_M, up=None) -> list:
    """One tier per instance, in instance order.

    ``bounds`` is a sequence of ``(bbox_min, bbox_max)``, or None for an
    instance with no geometry — which is skipped, since it has nothing to
    contribute.

    Stage 2 assigns TIER_TRACE or TIER_SKIP only. The screen radius is
    computed and returned by :func:`tier_report` for the stages that will
    use it, but nothing is downgraded on size yet: a cheaper
    representation to downgrade *to* is stage 3.

    ``TIER_SKIP`` here is what primary rays omit. Shadow and AO keep
    those instances in the traversal set; see the module docstring.
    """
    valid_idx = []
    lo_rows = []
    hi_rows = []
    n = 0
    for i, entry in enumerate(bounds):
        n = i + 1
        if entry is not None:
            valid_idx.append(i)
            lo_rows.append(entry[0])
            hi_rows.append(entry[1])
    if n == 0:
        return []
    planes = frustum_planes(cam_pos, cam_target, fov_deg, width, height,
                            near, far, pad_m, up)
    if not valid_idx:
        return [TIER_SKIP] * n
    if not planes:
        if len(valid_idx) == n:
            return [TIER_TRACE] * n
        tiers = [TIER_SKIP] * n
        for i in valid_idx:
            tiers[i] = TIER_TRACE
        return tiers

    # Batched (M, 3) frustum test with bit-exact parity to aabb_visible():
    # for each inward plane, pick the box corner farthest along its normal
    # and reject only when dot(normal, corner) + offset < 0.0 (NaN stays
    # visible, matching scalar `< 0.0` semantics).
    lo = np.asarray(lo_rows, dtype=np.float64)
    hi = np.asarray(hi_rows, dtype=np.float64)
    visible = np.ones(len(valid_idx), dtype=bool)
    for normal, offset in planes:
        nx = float(normal[0])
        ny = float(normal[1])
        nz = float(normal[2])
        cx = hi[:, 0] if nx >= 0.0 else lo[:, 0]
        cy = hi[:, 1] if ny >= 0.0 else lo[:, 1]
        cz = hi[:, 2] if nz >= 0.0 else lo[:, 2]
        dots = cx * nx + cy * ny + cz * nz + offset
        visible &= ~(dots < 0.0)

    if len(valid_idx) == n:
        return [TIER_TRACE if v else TIER_SKIP for v in visible.tolist()]
    tiers = [TIER_SKIP] * n
    for i, v in zip(valid_idx, visible.tolist()):
        if v:
            tiers[i] = TIER_TRACE
    return tiers


def tier_report(bounds, cam_pos, cam_target, fov_deg: float,
                width: int, height: int, **kw) -> dict:
    """Tiers plus the numbers a benchmark should print.

    Separate from :func:`select_tiers` because the per-frame path should
    not pay for statistics it does not use.
    """
    tiers = select_tiers(bounds, cam_pos, cam_target, fov_deg,
                         width, height, **kw)
    radii = [
        (projected_radius_px(lo, hi, cam_pos, fov_deg, height)
         if entry is not None else 0.0)
        for entry, (lo, hi) in (
            (e, e if e is not None else ((0, 0, 0), (0, 0, 0)))
            for e in bounds)
    ]
    visible = [r for t, r in zip(tiers, radii) if t == TIER_TRACE]
    return {
        'tiers':      tiers,
        'radii_px':   radii,
        'n':          len(tiers),
        'n_traced':   sum(1 for t in tiers if t == TIER_TRACE),
        'n_skipped':  sum(1 for t in tiers if t == TIER_SKIP),
        'n_subpixel': sum(1 for r in visible if r < SUBPIXEL_RADIUS_PX),
        'max_radius_px': max(visible) if visible else 0.0,
    }
