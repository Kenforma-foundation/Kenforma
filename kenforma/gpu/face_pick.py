"""
kenforma.gpu.face_pick
======================
Turning a picked pixel into ``(instance name, named face)``.

The shape of the problem
------------------------
Picking already resolves an instance: the fragment shader writes the
instance index into the red byte of a 1x1 scissored render and
``KenformaGLViewport.pick_at`` reads it back. Faces are the gap U1's
point-and-click mates hang on (docs/phase-u1-direct-manipulation-outline.md,
items 1 and 2).

What the GPU adds, and why it is only two bytes
-----------------------------------------------
The pick pixel is RGBA8 and only the red byte was used; green and blue
were written as zero. So the face channel costs no second render target,
no second pass and no extra bandwidth — it is two bytes that were already
being written and thrown away. Past 65 535 instances the same RGBA8
pixel carries a 24-bit id (green is the high byte) so N ≫ 65k can be
addressed; face-pick depth at that size is 8 bits. A 32-bit buffer
would be a product call and is not taken here.

Those two bytes carry **the ray distance to the hit**, not a face ID. That
is the one real design decision here, and it goes against the obvious
reading of "a face-ID channel", so it is worth saying why:

  * A face ID in the buffer means the *shader* must decide which face was
    hit, which means compiling every ACTIVE face's plane, cylinder and
    cone geometry into GLSL and testing against it there. That is a few
    hundred lines of geometry code in a language this project cannot run
    a single line of in CI — no GPU in the cloud tier. It would ship
    untested.
  * The depth is one line of GLSL. Everything downstream — reconstructing
    the hit point, transforming it into the instance's local frame,
    matching it against the named faces — is ordinary Python, tested
    offscreen on real parts, which is what the brief asks for.

Both designs put the same answer on screen. This one puts the part that
can be wrong where it can be tested.

Precision
---------
16 bits over the full MAX_DIST = 20 m ray would quantise to 0.3 mm, which
is coarse next to a 6.35 mm plate seen edge-on. So the scale is a uniform
the viewport sets from the camera distance rather than the shader's far
plane; at the framing distances ``OrbitCamera.fit`` produces that is tens
of microns. A saturated code (0xFFFF) means the hit was beyond the encoded
range and is reported as "no face" rather than a confidently wrong one.

Units
-----
The GLSL scene and ``PartInstance.transform`` are in **metres**.
``expected_attrs`` reports in **millimetres**. Everything here works in
metres and converts at the one boundary where mm arrive.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

from kenforma.gpu.view_basis import pole_safe_basis

# The payload the viewport puts on the wire. It was defined here, with a
# note saying it should become an import of kenforma/ui/picking.py the
# moment that file existed — it is the UI seat's interface, and two
# declarations of one wire format is how they drift. That file has landed
# (PR #121) with the same two fields, so this is the promised swap.
#
# gpu importing from ui is a layering inversion, and worth it here: the
# alternative is a second copy of someone else's contract. The module is
# deliberately free of Qt and OpenGL — its own docstring says so — so it
# costs this one nothing.
from kenforma.ui.picking import FacePick

__all__ = ['FacePick']

#: The pick pixel stays RGBA8. A 32-bit attachment would be a product
#: call (extra bandwidth, a different FBO); this seat does not guess
#: that. Small scenes keep the shipping 16-bit pack. Past it the extra
#: eight id bits steal the depth high byte, so a 1M-ladder id still
#: fits and face-pick depth at that size is 8 bits rather than 16.
#:
#: 16-bit (N ≤ 65 535 instances, last index 65 534):
#:     red = id low, alpha = id mid, green/blue = 16-bit depth.
#:     Miss is red 255 / alpha 255 = 65 535. Usable 0..65 534.
#:
#: 24-bit (N > 65 535):
#:     red = id low, alpha = id mid, green = id high, blue = 8-bit depth.
#:     Miss is red/green/alpha 255 = 16 777 215. Usable 0..16 777 214.
#:
#: 16 777 214 is one under the float32-exact 2²⁴ the tiled material /
#: transform tables already refuse at — same id, one reserved miss.
PICK_ID_BITS_SMALL = 16
PICK_ID_BITS_WIDE = 24

#: Last instance index the 16-bit pack can name. 65 535 is the miss.
PICK_ID_SMALL_MAX = (1 << PICK_ID_BITS_SMALL) - 2  # 65534

#: Last instance index the 24-bit pack can name. 16 777 215 is the miss.
MAX_PICKABLE_INSTANCES = (1 << PICK_ID_BITS_WIDE) - 2  # 16777214

#: 16-bit miss sentinel. Kept as :data:`MISS_ID` so every shipping
#: reader still names the same constant.
MISS_ID = (1 << PICK_ID_BITS_SMALL) - 1  # 65535
MISS_ID_WIDE = (1 << PICK_ID_BITS_WIDE) - 1  # 16777215

#: How many instances the 16-bit pack can tell apart (indices
#: 0..:data:`PICK_ID_SMALL_MAX`). One past this, index 65 535 would
#: wear the miss sentinel and the shader writes the 24-bit pack.
PICK_ID_SMALL_COUNT = PICK_ID_SMALL_MAX + 1  # 65535

#: Retained: the red byte of the 16-bit miss sentinel. Reading red
#: alone is no longer enough to detect a miss — instance 255 also has
#: red 255 — so nothing should test against this without alpha.
MISS_BYTE = 255

#: Full-scale value of the 16-bit depth packed into (green, blue).
DEPTH_FULL_SCALE = 65535

#: Full-scale value of the 8-bit depth packed into blue on the
#: 24-bit path. Face pick at N ≫ 65k is 8-bit; instance identity is not.
DEPTH_FULL_SCALE_WIDE = 255


def needs_wide_pick_id(n_instances: int) -> bool:
    """Whether ``n`` instances overflow the 16-bit pack.

    65 535 instances still fit: their last index is 65 534. The next
    one would be index 65 535, which is the 16-bit miss.
    """
    return int(n_instances) > PICK_ID_SMALL_COUNT


def pick_id_bits_for_count(n_instances: int) -> int:
    """16 or 24, matching the shader branch on ``uNumInstances``.

    Refuses past :data:`MAX_PICKABLE_INSTANCES` rather than wrapping
    onto the miss sentinel — the silent fold the 8-bit and 16-bit
    ceilings both were.
    """
    n = int(n_instances)
    last = n - 1 if n > 0 else 0
    if n > MAX_PICKABLE_INSTANCES + 1 or last > MAX_PICKABLE_INSTANCES:
        raise ValueError(
            f'{n} instances exceeds the {MAX_PICKABLE_INSTANCES}-'
            f'instance pick-id ceiling; the RGBA8 pick pixel carries a '
            f'24-bit id (0..{MAX_PICKABLE_INSTANCES}) and reserves '
            f'{MISS_ID_WIDE} as miss')
    return PICK_ID_BITS_WIDE if needs_wide_pick_id(n) else PICK_ID_BITS_SMALL


def miss_id_for_bits(bits: int) -> int:
    """The reserved miss id for a 16- or 24-bit pack."""
    bits = int(bits)
    if bits == PICK_ID_BITS_SMALL:
        return MISS_ID
    if bits == PICK_ID_BITS_WIDE:
        return MISS_ID_WIDE
    raise ValueError(f'pick id bits must be 16 or 24, not {bits}')


def decode_instance_id(rgba: Sequence[int],
                       bits: int = PICK_ID_BITS_SMALL) -> int:
    """The instance id in a pick pixel.

    16-bit (default, small-scene path): red low, alpha high. 24-bit:
    red low, alpha mid, green high. One function so the two readers
    — ``pick_at`` for the part and ``pick_face_at`` for the face —
    cannot drift apart; the dpr bug and the 8-instance ceiling were
    both two call sites computing the same thing separately.
    """
    bits = int(bits)
    lo = int(rgba[0])
    mid = int(rgba[3])
    if bits == PICK_ID_BITS_SMALL:
        return (mid << 8) | lo
    if bits == PICK_ID_BITS_WIDE:
        return (int(rgba[1]) << 16) | (mid << 8) | lo
    raise ValueError(f'pick id bits must be 16 or 24, not {bits}')


def encode_instance_id(instance_id: int,
                       bits: int = PICK_ID_BITS_SMALL) -> tuple:
    """Id bytes — the shader's arithmetic, in Python.

    16-bit (default): ``(red, alpha)``. 24-bit: ``(red, green, alpha)``.
    An id past the pack's usable range raises rather than wrapping
    onto another instance or the miss sentinel.
    """
    v = int(instance_id)
    bits = int(bits)
    if bits == PICK_ID_BITS_SMALL:
        if v < 0 or v > PICK_ID_SMALL_MAX:
            raise ValueError(
                f'instance id {v} exceeds the {PICK_ID_SMALL_MAX}-'
                f'instance 16-bit pick pack; use bits=24 for '
                f'0..{MAX_PICKABLE_INSTANCES}')
        return v & 0xFF, (v >> 8) & 0xFF
    if bits == PICK_ID_BITS_WIDE:
        if v < 0 or v > MAX_PICKABLE_INSTANCES:
            raise ValueError(
                f'instance id {v} exceeds the {MAX_PICKABLE_INSTANCES}-'
                f'instance pick-id ceiling; the RGBA8 pixel reserves '
                f'{MISS_ID_WIDE} as miss')
        return v & 0xFF, (v >> 16) & 0xFF, (v >> 8) & 0xFF
    raise ValueError(f'pick id bits must be 16 or 24, not {bits}')

#: expected_attrs speaks millimetres; the scene is metres.
MM_PER_M = 1000.0

#: How far a reconstructed hit point may sit from a face and still be
#: called that face, in metres. 0.1 mm is the UI seat's number, from
#: interface A of the U1 outline: "nearest face whose plane contains the
#: point within 0.1 mm ... two candidates inside that window is a refusal,
#: not a coin toss". Stated there so it is not invented twice, so it is
#: taken rather than re-derived. It remains comfortably larger than the
#: depth quantisation at normal framing (tens of microns).
DEFAULT_TOLERANCE_M = 1.0e-4

#: Shade, debug mode 4, and the pick hop share this cutoff. A body
#: below it is transparent. ``kTransparentAlpha`` in the fragment
#: shader is the same literal; tests check the two cannot drift.
TRANSPARENT_ALPHA = 0.999


def packed_depth_step_m(t_scale: float, depth_bits: int) -> float:
    """One packed-depth quantum, in metres along the ray.

    The 16-bit depth pack (small scenes) quantises ``t_scale`` into
    65535 steps. The 8-bit pack (24-bit instance ids) uses 255. C1 and
    E1 both go through :func:`along_ray_tolerance_m`, which takes the
    max of this step and :data:`DEFAULT_TOLERANCE_M`.
    """
    bits = int(depth_bits)
    if bits == 16:
        denom = 65535.0
    elif bits == 8:
        denom = 255.0
    else:
        raise ValueError(
            f'depth pack must be 16 or 8 bits, not {depth_bits}')
    return float(t_scale) / denom


def along_ray_tolerance_m(t_scale: float, depth_bits: int) -> float:
    """The window C1 and E1 share, in metres along the ray from the eye.

    ``max(DEFAULT_TOLERANCE_M, one packed-depth step)``. On the 8-bit
    pack the step is coarser than 0.1 mm, so a comparison that used
    only the 0.1 mm face tolerance would reject every edge sample.
    """
    return max(DEFAULT_TOLERANCE_M, packed_depth_step_m(t_scale, depth_bits))


def along_ray_matches(t_a, t_b, t_scale: float, depth_bits: int) -> bool:
    """True when two along-ray distances from the eye agree.

    Both arguments are metres along the same ray, not a 3-D gap.
    C1 passes the hit distance and the clip-plane distance. E1 passes
    the edge sample's distance and the pick buffer's distance.
    """
    if t_a is None or t_b is None:
        return False
    try:
        delta = abs(float(t_a) - float(t_b))
    except (TypeError, ValueError):
        return False
    return delta <= along_ray_tolerance_m(t_scale, depth_bits)


def plane_along_ray(origin, direction, plane):
    """Metres along ``direction`` from ``origin`` to the clip plane.

    ``plane`` is ``(nx, ny, nz, offset)`` with a unit normal, the same
    tuple ``set_clip_plane`` stores. None when the ray is parallel to
    the plane. The kept half-space is ``dot(p, n) <= offset``.
    """
    try:
        ox, oy, oz = (float(v) for v in origin)
        dx, dy, dz = (float(v) for v in direction)
        nx, ny, nz, offset = (float(v) for v in plane)
    except (TypeError, ValueError):
        return None
    denom = dx * nx + dy * ny + dz * nz
    if abs(denom) < 1e-12:
        return None
    return (offset - (ox * nx + oy * ny + oz * nz)) / denom


@dataclass(frozen=True)
class PickResult:
    """The viewport's own richer result, which is not what goes on the
    wire.

    ``FacePick`` carries the two fields the UI asked for. This carries
    what the diagnostics and the tests need as well — most importantly
    ``reason``, which says why a click that hit an instance resolved no
    face, so a refusal can be explained rather than merely reported.
    """
    instance_index: int
    instance_name:  Optional[str] = None
    face:           Optional[str] = None
    point:          Optional[tuple] = None     # world metres
    distance_m:     Optional[float] = None     # ray distance to the hit
    reason:         Optional[str] = None       # why face is None
    edge:           Optional[str] = None       # <face>.edge_<N> from the solid

    @property
    def hit(self) -> bool:
        return self.instance_index >= 0

    def as_signal_payload(self):
        """What ``faceSelected`` emits: a ``FacePick``, or None.

        None when no face resolved — the outline defines the signal as
        ``FacePick | SurfacePick | None``, and says ``partSelected`` keeps
        its shape. So an instance whose face could not be named is still
        reported, by the signal that already reports instances; this one
        stays quiet rather than inventing a half-answer. Nothing that
        pick_at did regresses.
        """
        if self.instance_name is None or self.face is None:
            return None
        return FacePick(instance_name=self.instance_name,
                        face_identifier=self.face,
                        point=self.point)


# ── the two bytes ────────────────────────────────────────────────────────────

def decode_pick_pixel(rgba: Sequence[int], t_scale: float,
                      bits: int = PICK_ID_BITS_SMALL) -> tuple:
    """``(instance_index, distance_m, reason)`` from one RGBA8 pick pixel.

    ``instance_index`` is -1 on a miss. ``distance_m`` is None when the
    depth code is saturated, which means the hit was farther than the
    encoded range and its position cannot be trusted.

    ``bits`` is 16 for the shipping small-scene pack (16-bit depth in
    green/blue) and 24 past 65 535 instances (8-bit depth in blue).
    """
    bits = int(bits)
    idx = decode_instance_id(rgba, bits=bits)
    if idx == miss_id_for_bits(bits):
        return -1, None, 'ray hit nothing'

    if bits == PICK_ID_BITS_WIDE:
        code = int(rgba[2])
        scale = DEPTH_FULL_SCALE_WIDE
    else:
        code = (int(rgba[1]) << 8) | int(rgba[2])
        scale = DEPTH_FULL_SCALE
    if code >= scale:
        return idx, None, 'hit beyond the encoded depth range'
    if code == 0:
        return idx, None, 'no depth was written for this pixel'
    return idx, (code / scale) * float(t_scale), None


def _iter_rgba_pixels(rgba):
    """Yield ``(x, y, (r, g, b, a))`` from a pick-buffer rectangle.

    Accepts an ``(H, W, 4)`` array, an ``(N, 4)`` array, or an
    iterable of 4-int rows. Flat rows report ``(0, 0)``.
    """
    try:
        import numpy as _np
        arr = _np.asarray(rgba, dtype=_np.uint8)
    except (TypeError, ValueError):
        arr = None
    if arr is not None and arr.ndim == 3 and arr.shape[-1] >= 4:
        height, width = int(arr.shape[0]), int(arr.shape[1])
        for y in range(height):
            for x in range(width):
                pix = arr[y, x]
                yield x, y, (int(pix[0]), int(pix[1]), int(pix[2]), int(pix[3]))
        return
    if arr is not None and arr.ndim == 2 and arr.shape[-1] >= 4:
        for row in arr:
            yield 0, 0, (int(row[0]), int(row[1]), int(row[2]), int(row[3]))
        return
    for row in rgba:
        yield 0, 0, (int(row[0]), int(row[1]), int(row[2]), int(row[3]))


def instance_ids_from_rgba(rgba, bits: int = PICK_ID_BITS_SMALL) -> frozenset:
    """Unique instance ids in a pick-buffer rectangle, minus the miss."""
    miss = miss_id_for_bits(bits)
    ids = set()
    for _x, _y, pixel in _iter_rgba_pixels(rgba):
        idx = decode_instance_id(pixel, bits=bits)
        if idx != miss:
            ids.add(idx)
    return frozenset(ids)


def unique_pick_hits(rgba, t_scale: float,
                     bits: int = PICK_ID_BITS_SMALL) -> list:
    """Unique ``(instance_index, distance_m, x, y)`` from pick pixels.

    One row per ``(instance, depth_code)``. ``x``/``y`` are the first
    pixel of that pair, in the buffer's own coordinates (origin at
    the region's bottom-left). Saturated or missing depth is skipped
    — the instance still counts in :func:`instance_ids_from_rgba`.
    """
    seen = set()
    out = []
    for x, y, pixel in _iter_rgba_pixels(rgba):
        idx, distance, _reason = decode_pick_pixel(pixel, t_scale, bits=bits)
        if idx < 0 or distance is None:
            continue
        if int(bits) == PICK_ID_BITS_WIDE:
            code = int(pixel[2])
        else:
            code = (int(pixel[1]) << 8) | int(pixel[2])
        key = (idx, code)
        if key in seen:
            continue
        seen.add(key)
        out.append((idx, float(distance), int(x), int(y)))
    return out


def encode_pick_pixel(instance_id: int, distance_m: float, t_scale: float,
                      bits: int = PICK_ID_BITS_SMALL) -> tuple:
    """One RGBA8 pick pixel — the shader's write, in Python."""
    bits = int(bits)
    if bits == PICK_ID_BITS_SMALL:
        r, a = encode_instance_id(instance_id, bits=bits)
        g, b = encode_depth(distance_m, t_scale, bits=bits)
        return int(r), int(g), int(b), int(a)
    if bits == PICK_ID_BITS_WIDE:
        r, g, a = encode_instance_id(instance_id, bits=bits)
        (b,) = encode_depth(distance_m, t_scale, bits=bits)
        return int(r), int(g), int(b), int(a)
    raise ValueError(f'pick id bits must be 16 or 24, not {bits}')


def encode_depth(distance_m: float, t_scale: float,
                 bits: int = PICK_ID_BITS_SMALL) -> tuple:
    """Depth bytes — the shader's arithmetic, in Python.

    16-bit (default): ``(green, blue)``. 24-bit: ``(blue,)`` — one
    byte, because green is the id high byte on that path.
    """
    bits = int(bits)
    if bits == PICK_ID_BITS_WIDE:
        scale = DEPTH_FULL_SCALE_WIDE
    elif bits == PICK_ID_BITS_SMALL:
        scale = DEPTH_FULL_SCALE
    else:
        raise ValueError(f'pick id bits must be 16 or 24, not {bits}')
    if t_scale <= 0:
        return (0,) if bits == PICK_ID_BITS_WIDE else (0, 0)
    code = int(round(max(0.0, min(1.0, distance_m / t_scale)) * scale))
    code = max(0, min(scale, code))
    if bits == PICK_ID_BITS_WIDE:
        return (code & 0xFF,)
    return (code >> 8) & 0xFF, code & 0xFF


# ── the ray ──────────────────────────────────────────────────────────────────

def camera_ray(px: float, py: float, width: int, height: int,
               cam_pos, cam_target, fov_deg: float, up=None) -> tuple:
    """``(origin, direction)`` for a framebuffer pixel.

    Mirrors the fragment shader's main()::

        uv  = (gl_FragCoord.xy - uResolution * 0.5) / uResolution.y
        fwd, right, up = pole_safe_basis(pos, target)  # float32 eye/target
        rd  = normalize(fwd + tan(fov/2) * (uv.x*right + uv.y*up))

    The basis is :func:`kenforma.gpu.view_basis.pole_safe_basis`, the
    same helper ``culling._basis`` and the shader mirror use. The
    origin stays the caller's position; only the direction is built
    from the float32-rounded look.

    ``px``/``py`` are in the GL convention — origin bottom-left, and
    gl_FragCoord sits at pixel centres, so callers pass x+0.5.

    ``up`` is the screen-up vector. None keeps this camera's basis
    default. Callers that share the viewport picture pass the same
    vector the shader uploads.
    """
    ro = np.asarray(cam_pos, dtype=np.float64)

    uv_x = (px - width * 0.5) / height
    uv_y = (py - height * 0.5) / height

    if up is None:
        fwd, right, up = pole_safe_basis(cam_pos, cam_target)
    else:
        fwd, right, up = pole_safe_basis(cam_pos, cam_target, up)

    scale = math.tan(math.radians(fov_deg * 0.5))
    rd = fwd + scale * (uv_x * right + uv_y * up)
    return ro, rd / np.linalg.norm(rd)


def world_to_local(point_world, transform) -> np.ndarray:
    """A world point in an instance's local frame. ``transform`` is the
    4x4 local->world that PartInstance carries."""
    inv = np.linalg.inv(np.asarray(transform, dtype=np.float64))
    p = np.asarray(point_world, dtype=np.float64)
    return (inv @ np.array([p[0], p[1], p[2], 1.0]))[:3]


# ── matching a point to a named face ─────────────────────────────────────────

#: Test-only counter for the dense-part BVH CI gate. Single-threaded;
#: resolve is not on a worker pool. Reset in tests; not a public API.
_distance_to_face_calls = 0


def _distance_to_face(attrs: dict, p_mm: np.ndarray) -> Optional[float]:
    """Distance in mm from a local point to the surface an
    ``expected_attrs`` dict describes, or None if it describes nothing
    placeable.

    Only the surface is considered, not its extent: expected_attrs
    predicts an infinite plane or an infinite cylinder, not a trimmed
    face. That is why the caller takes the nearest match rather than the
    first, and why a tolerance is needed at all.
    """
    global _distance_to_face_calls
    _distance_to_face_calls += 1
    kind = attrs.get('kind')

    if kind == 'plane':
        nrm = attrs.get('normal')
        pt = attrs.get('point') or attrs.get('location')
        if nrm is None or pt is None:
            return None
        nrm = np.asarray(nrm, dtype=np.float64)
        nn = np.linalg.norm(nrm)
        if nn == 0:
            return None
        return abs(float(np.dot(p_mm - np.asarray(pt, dtype=np.float64),
                                nrm / nn)))

    if kind == 'cylinder':
        axis = attrs.get('axis')
        pt = attrs.get('point') or attrs.get('location')
        radius = attrs.get('radius')
        if axis is None or pt is None or radius is None:
            return None
        axis = np.asarray(axis, dtype=np.float64)
        an = np.linalg.norm(axis)
        if an == 0:
            return None
        axis = axis / an
        d = p_mm - np.asarray(pt, dtype=np.float64)
        along = float(np.dot(d, axis))
        radial = float(np.linalg.norm(d - along * axis))
        return abs(radial - float(radius))

    if kind == 'cone':
        # A cone arrives as apex + axis + half_angle — no radius, and no
        # 'point'. Reading it like a cylinder silently matches nothing,
        # which on the starfighter would quietly lose 15 of 177 faces.
        axis = attrs.get('axis')
        apex = attrs.get('apex')
        half_angle = attrs.get('half_angle')
        if axis is None or apex is None or half_angle is None:
            return None
        axis = np.asarray(axis, dtype=np.float64)
        an = np.linalg.norm(axis)
        if an == 0:
            return None
        axis = axis / an
        d = p_mm - np.asarray(apex, dtype=np.float64)
        along = float(np.dot(d, axis))
        radial = float(np.linalg.norm(d - along * axis))
        # In the (along, radial) half-plane the surface is the ray from the
        # apex with direction (cos t, sin t), so the perpendicular distance
        # is the 2-D point-to-line distance from that origin.
        t = float(half_angle)
        return abs(radial * math.cos(t) - along * math.sin(t))

    # 'nonexistent' (e.g. a through-cut bottom) and 'unknown' are not
    # placeable, and must not be matched to anything.
    return None


class FaceResolver:
    """Matches local points to a part's ACTIVE named faces.

    The per-face ``expected_attrs`` derivation walks the feature tree, so
    it is done once per part and cached: a pick is a mouse click and must
    not re-derive 177 faces to answer it.
    """

    def __init__(self, part, tolerance_m: float = DEFAULT_TOLERANCE_M,
                 *, use_bvh: Optional[bool] = None):
        self._part = part
        self._tolerance_m = float(tolerance_m)
        self._tolerance_mm = self._tolerance_m * MM_PER_M
        self._use_bvh = use_bvh
        self._faces = None            # built on first use
        self._face_map = None
        self._bvh = None
        self._token = None
        self._key = None

    def _refresh(self):
        """Rebuild faces / BVH only when the registry token (then key) moves."""
        token = getattr(self._part, 'face_registry_token', None)
        if self._faces is not None and token == self._token:
            return
        if self._faces is not None and token != self._token:
            from kenforma.gpu.feature_bvh import invalidation_key
            key = invalidation_key(self._part)
            if key == self._key:
                self._token = token
                return
            self._faces = None
            self._face_map = None
            self._bvh = None
            self._key = key
        self._ensure()
        if self._key is None:
            from kenforma.gpu.feature_bvh import invalidation_key
            self._key = invalidation_key(self._part)
        self._token = token

    def _ensure(self):
        if self._faces is not None:
            return
        from kenforma.drawing.binding.expected import expected_attrs
        built = []
        for face in self._part.named_faces():      # ACTIVE only, by contract
            try:
                attrs = expected_attrs(face, self._part)
            except Exception:
                # A face whose geometry cannot be predicted is not a
                # reason to fail a click.
                continue
            if attrs.get('kind') in (None, 'unknown', 'nonexistent'):
                continue
            built.append((face.identifier, attrs))
        self._faces = built
        self._face_map = {ident: attrs for ident, attrs in built}
        from kenforma.gpu.feature_bvh import (
            FEATURE_BVH_MIN_LEAVES, FeatureBvh, publishing_leaf_count)
        n_leaves = publishing_leaf_count(self._part)
        if self._use_bvh is False:
            want = False
        elif self._use_bvh is True:
            want = n_leaves >= 1
        else:
            want = n_leaves >= FEATURE_BVH_MIN_LEAVES
        if want:
            self._bvh = FeatureBvh(
                self._part,
                placeable_ids=[ident for ident, _ in built],
                tolerance_m=self._tolerance_m,
            )
        else:
            self._bvh = None

    @property
    def placeable_face_count(self) -> int:
        self._refresh()
        return len(self._faces)

    @property
    def uses_feature_bvh(self) -> bool:
        self._refresh()
        return self._bvh is not None

    @property
    def feature_bvh(self):
        self._refresh()
        return self._bvh

    @property
    def invalidation_key(self):
        self._refresh()
        return self._key

    def resolve(self, local_point_m) -> tuple:
        """``(identifier, reason)`` for a point in local metres.

        Returns the *nearest* face within tolerance. Nearest rather than
        first because expected_attrs describes unbounded surfaces: a point
        on the top of a plate is exactly on the top plane and 6.35 mm from
        the bottom one, so distance is what separates them, and the first
        match in registry order would be arbitrary.
        """
        self._refresh()
        if not self._faces:
            return None, 'part has no placeable ACTIVE named faces'

        p_mm = np.asarray(local_point_m, dtype=np.float64) * MM_PER_M
        if self._bvh is not None:
            candidates = self._bvh.collect(local_point_m)
            faces = ((ident, self._face_map[ident]) for ident in candidates
                     if ident in self._face_map)
        else:
            faces = self._faces
        scored = []
        for identifier, attrs in faces:
            d = _distance_to_face(attrs, p_mm)
            if d is not None:
                scored.append((d, identifier))
        if not scored:
            return None, 'no named face could be placed'

        scored.sort()
        best_d, best = scored[0]
        if best_d > self._tolerance_mm:
            return None, (f'nearest named face {best!r} is {best_d:.3f} mm '
                          f'away, over the {self._tolerance_mm:.3f} mm '
                          f'tolerance')

        # More than one face within tolerance means the feature tree does
        # not distinguish them — a revolve can predict two coaxial faces
        # with identical point, axis, radius and extent, as
        # starfighter_fuselage's Hull.lateral and Hull.lateral_2 do. Naming
        # one of them would be a coin toss recorded in the user's source
        # file as a mate. The U1 outline already lists "two faces on the
        # same instance" among the things to refuse; this is that case
        # arriving from below.
        tied = [ident for d, ident in scored if d <= self._tolerance_mm]
        if len(tied) > 1:
            return None, ('ambiguous: ' + ', '.join(sorted(tied)) +
                          ' are indistinguishable from the feature tree '
                          'at this point')
        return best, None
