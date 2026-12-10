"""
kenforma.gpu.pop_metric
=======================
Turning "a part switching tiers with no visible pop" into a number.

The problem with the criterion as written
------------------------------------------
Stage 3's exit is *10 000 instances at ≥30 fps, and a part switching
tiers with no visible pop* (``docs/phase-r1-renderer-design.md`` §7). The
first half is a frame time and settles itself. The second half is an
opinion, and an opinion held by whoever happens to be watching the
screen — which makes it unfalsifiable, unreportable, and impossible to
regress against.

It does not have to be. A pop is a **change in the silhouette**: the set
of pixels the part covers is different before and after the switch, and
the eye is very good at the difference between "covered" and "not" at an
edge. So the measurement is: rasterise the part's silhouette from the
exact field and from the cached one, at the screen size where the switch
happens, and count the pixels that disagree.

Stage 3a already bounded the *cause*. The cached isosurface sits at most
``(√3/2)·h`` outside the true one, one-sided, so
:func:`kenforma.gpu.brick_grid.resolution_for_pixels` chooses ``h`` to
keep that under :data:`kenforma.gpu.brick_grid.POP_BUDGET_PX` of a pixel.
This module checks the *consequence*, on a real part, without trusting
the derivation — which matters because a bound on a displacement is not
the same as a bound on how many pixels move, and a silhouette that is
nearly tangent to the view direction moves many pixels for very little
displacement.

What it found, which reasoning had not
---------------------------------------
On compact shapes — a sphere, a hollow shell, a plate seen face-on — the
resolution :func:`kenforma.gpu.brick_grid.resolution_for_pixels` derives
holds the silhouette to **one pixel of growth and no erosion** at both
ends of the mid band. That is the criterion, met.

On a **thin part seen edge-on** it does not hold, and the number is not
close. The starfighter's wing at an 8-pixel switch radius covers *two*
pixels from that direction — its bounding sphere is large and its
silhouette is a line — and the cached version covers twenty-two. Ten
pixels of displacement, on a part whose budget was half of one.

The mechanism is not a bug in the grid. The inflation is
``(√3/2)·h`` and ``h`` is sized by the part's **largest** extent, so a
150 mm wing 6 mm thick inflates by an amount that is negligible against
its span and large against its thickness. Seen edge-on the span
contributes nothing to the silhouette and the thickness is all of it.

Sizing ``h`` by the smallest extent instead would fix it and is not
affordable: a 25:1 aspect ratio costs 25× the resolution and 15 000× the
memory. **So this is a limit of the mid tier rather than a defect in it**,
and the right response is a tier decision — do not cache a part whose
silhouette can be far smaller than its bounding sphere — rather than a
finer grid. That guard is not implemented here: the threshold wants a
measurement of how common such parts are in a real assembly, and guessing
one would be exactly the kind of reasoning this module exists to replace.

Why it can run here
-------------------
No GPU. The rays are the fragment shader's own —
:func:`kenforma.gpu.face_pick.camera_ray`, which mirrors ``main()`` and
is what ``tests/test_gpu_culling.py`` already validates the frustum
against — and the march is the sphere trace written out. Deliberately not
a second projection convention: ``uFov`` is not the vertical field of
view, that has cost this seat one wrong test already, and the way not to
repeat it is to have exactly one function that builds a ray.

It is a coarse rasteriser and it is meant to be. Silhouette agreement at
the switch is the question; shading, shadows and ambient occlusion are
not, and a full render would only add ways to disagree that have nothing
to do with the tier.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from kenforma.gpu.face_pick import camera_ray

#: Sphere-tracing limits for the silhouette march. Smaller than the
#: shader's 256 because this asks only whether a ray hits, and a ray that
#: has taken this many steps without converging is grazing the surface —
#: it contributes to the *edge*, where both fields are asked the same
#: question and both answer badly.
MAX_STEPS = 128

#: Surface threshold, in units of the scene's own scale. The shader uses
#: an absolute 1e-4 m; here it is relative to the part so the measurement
#: does not change meaning between a bracket and a bolt.
HIT_EPS_REL = 1e-4

#: How far a ray travels before it has missed, in part radii.
MAX_DIST_RADII = 8.0


@dataclass
class PopReport:
    """What the two silhouettes did and did not agree about."""

    size_px: int
    radius_px: float
    covered_exact: int
    covered_cached: int
    disagreeing: int
    #: Pixels the cache covers that the exact field does not. The error
    #: is one-sided by construction (stage 3a), so this should be the
    #: whole of ``disagreeing`` — and if it is not, the inflation is not
    #: one-sided any more and something upstream has changed.
    grown: int
    eroded: int
    #: The furthest any disagreeing pixel sits from the exact silhouette,
    #: in pixels. This is the number "no visible pop" actually means: a
    #: silhouette that moved by less than a pixel is the same silhouette,
    #: however many edge pixels rounded the other way. A count alone
    #: cannot distinguish a uniform sub-pixel dilation from a blob
    #: appearing somewhere else on the part.
    max_displacement_px: float = 0.0

    @property
    def disagreement_fraction(self) -> float:
        """Disagreeing pixels over the exact silhouette's area.

        Against the *part's* area rather than the frame's: a part
        covering 30 pixels in a 4 Mpx frame would score ~0 on any
        frame-relative measure however wrong it was.
        """
        return self.disagreeing / max(1, self.covered_exact)

    @property
    def edge_fraction(self) -> float:
        """Disagreeing pixels over the silhouette's *perimeter*.

        The honest denominator for a silhouette comparison. A disc of
        radius r has ~πr² pixels and ~2πr of edge, so an error of one
        pixel all the way round scores 1.0 here and only 2/r on area —
        which flatters every large part.
        """
        perimeter = 2.0 * math.sqrt(math.pi * max(1, self.covered_exact))
        return self.disagreeing / perimeter


def silhouette(field, radius_m: float, radius_px: float, size_px: int,
               centre=(0.0, 0.0, 0.0), fov_deg: float = 45.0,
               direction=(0.0, 0.0, 1.0)) -> np.ndarray:
    """A boolean coverage mask of ``size_px``², one ray per pixel.

    The camera is placed so the part's bounding sphere projects to
    ``radius_px`` pixels in a frame ``size_px`` tall — the same relation
    :func:`kenforma.gpu.culling.projected_radius_px` reports, inverted,
    so "the switch radius" means the same thing here as it does to the
    tier selector.
    """
    if size_px < 2:
        raise ValueError('size_px must be at least 2')
    if radius_px <= 0 or radius_m <= 0:
        raise ValueError('radius_px and radius_m must be positive')

    k = math.tan(math.radians(fov_deg) * 0.5)
    dist = (radius_m / (radius_px * k)) * size_px
    centre = np.asarray(centre, dtype=np.float64)
    d = np.asarray(direction, dtype=np.float64)
    d = d / np.linalg.norm(d)
    eye = centre - d * dist

    xs = np.arange(size_px) + 0.5
    px, py = np.meshgrid(xs, xs, indexing='xy')
    px = px.ravel()
    py = py.ravel()

    # One ray per pixel, built by the shader's own function so there is
    # no second projection convention to drift.
    origins = np.empty((px.size, 3))
    dirs = np.empty((px.size, 3))
    for i in range(px.size):
        o, r = camera_ray(px[i], py[i], size_px, size_px,
                          eye, centre, fov_deg)
        origins[i] = o
        dirs[i] = r

    t = np.zeros(px.size)
    hit = np.zeros(px.size, dtype=bool)
    live = np.ones(px.size, dtype=bool)
    eps = HIT_EPS_REL * radius_m
    far = MAX_DIST_RADII * radius_m + dist

    for _ in range(MAX_STEPS):
        if not live.any():
            break
        pts = origins[live] + dirs[live] * t[live][:, None]
        d_vals = np.asarray(field(pts), dtype=np.float64)
        idx = np.flatnonzero(live)
        struck = d_vals < eps
        hit[idx[struck]] = True
        t[idx] = t[idx] + np.maximum(d_vals, eps)
        live[idx[struck]] = False
        live[idx[t[idx] > far]] = False

    return hit.reshape(size_px, size_px)


def compare_silhouettes(exact_field, cached_field, radius_m: float,
                        radius_px: float, size_px: int = 96,
                        **kw) -> PopReport:
    """How many pixels the two fields disagree about at that screen size.

    ``exact_field`` is the analytic one the tracer marches;
    ``cached_field`` is whatever the tier would substitute — a
    :func:`kenforma.gpu.brick_grid.sample` closure, or the shader's own
    ``brickFetch`` through
    :func:`kenforma.gpu.brick_shader.field_from_glsl`. Comparing against
    the shader's is the stronger test, since it measures what would
    actually be drawn.
    """
    a = silhouette(exact_field, radius_m, radius_px, size_px, **kw)
    b = silhouette(cached_field, radius_m, radius_px, size_px, **kw)
    grown = int(np.sum(b & ~a))
    eroded = int(np.sum(a & ~b))
    return PopReport(size_px=size_px, radius_px=radius_px,
                     covered_exact=int(a.sum()), covered_cached=int(b.sum()),
                     disagreeing=grown + eroded, grown=grown, eroded=eroded,
                     max_displacement_px=_max_displacement(a, b))


def _max_displacement(a: np.ndarray, b: np.ndarray) -> float:
    """How far the silhouette moved, in pixels.

    For every pixel the two masks disagree about, the distance to the
    nearest pixel they agree is *inside*; the largest of those. A uniform
    sub-pixel dilation scores 1 however much of the perimeter it touches,
    and a blob of cached surface appearing away from the part scores its
    distance — which is the difference the count cannot see.
    """
    from scipy.ndimage import distance_transform_edt

    diff = a ^ b
    if not diff.any():
        return 0.0
    if not a.any():
        # Nothing to be near. Report the frame, which is unambiguous
        # rather than zero — an empty exact silhouette beside a non-empty
        # cached one is the largest possible disagreement.
        return float(max(a.shape))
    # Distance from every pixel to the nearest True in `a`.
    dist = distance_transform_edt(~a)
    return float(np.max(dist[diff]))
