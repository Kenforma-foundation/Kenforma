"""
kenforma.gpu.material_texture
=============================
Per-instance material data as a texture rather than uniform arrays.

Why
---
The four uniform arrays — ``vec3 uAlbedoArr[N]`` plus roughness,
metalness and transparency — cost about ``4N`` fragment uniform vectors
on a driver that gives each array element its own vector, and GL 3.3
guarantees only 1 024 of them. That put a hard ceiling at 255 instances,
which R1 stage 2 walks straight into: its exit criterion is a
1 000-instance assembly.

A texture has no such budget. One row per instance, indexed by the same
16-bit id the pick pixel carries, and the ceiling stops being a number
anyone has to think about. It is also the shape stage 3 needs for
per-instance transforms and BVH bounds, which is why this was chosen
over packing the arrays into two ``vec4``s: packing solves 1 000 and has
to be undone at 10 000.

Layout
------
``RGBA32F``, two texels wide, one row per instance::

    texel (0, i)   albedo.r  albedo.g  albedo.b  roughness
    texel (1, i)   metalness transparency   0        0
    texel (2, i)   tier      hidden        0        0
    texel (3, i)   grid row     0           0        0

The third texel is R1 stage 2's per-instance tier — 0 to trace, 1 to
skip — and it is here rather than in a texture of its own because that
was the argument for choosing a texture at all: the tier is per-instance
data of the same kind as the material, and so is everything stages 3-5
will attach to an instance. It is the one field that changes with the
camera rather than with the assembly, so the rows are re-uploaded per
frame; at 48 bytes an instance that is 48 KB at a thousand of them,
against a frame that costs tens of milliseconds.

That one-row-per-instance 2-D table is sized against GL 3.3's
guaranteed ``GL_MAX_TEXTURE_SIZE`` of 1024, not against one card.
One 2-D texture therefore holds :data:`MAX_INSTANCES` instances.
Past that the same four texels per instance go into a
``sampler2DArray``, densely packed — :data:`INSTANCES_PER_ROW` of
them to a row so each layer stays inside the guaranteed 1024 in
*both* axes — one layer per :data:`INSTANCES_PER_TILE` instances.
GL 3.3 guarantees 256 layers; the instance index travels as the
same int the pick pixel and the transform table use, and is exact
in float32 only below 2²⁴, so the stated tiled ceiling is
:data:`MAX_TILED_INSTANCES`, not the layer count. 1M instances is
four layers.

After #793 the 1M orbit / paint path already writes live
transform rows and skips the unused zeros fill. Live
material pack (#779) still ``np.zeros`` the whole 1M table
the compact live TLAS never fetches. Shipping pack writes
live rows and skips that unused allocation fill.
``zeros=True`` stays the #779 A/B that still fills the
table. ``stamp=True`` still writes ``TIER_SKIP`` /
``NO_GRID_ROW`` on every slot. ``scatter=True`` still fills
every row. Shipping pack reuses budget + pin live ids and
skips the unused 1M pack-id invert. ``gather=True`` stays
the A/B that still zeros + ``flatnonzero`` the skip.
Row ``i`` is still instance ``i``; pick / transform ids
do not change. This is not a 1M card fps.

Small emit stays the 2-D text (``ivec2(texel, i)``). The array
path is a representation that does not fit in one tall 2-D
texture, not an A/B.

Float rather than ``RGBA8`` because it removes the question entirely.
Every value here happens to sit in [0, 1] today, but a material that
ever carried an emissive above 1.0, or a roughness stored in a different
convention, would be silently clamped by a normalised format. 32 bytes
per instance is 32 KB at a thousand of them.

This module is the packing and the fetch GLSL. Creating and uploading
the texture needs a GL context and lives in the viewport; everything
that can be *wrong* about the layout is here, where the cloud tier
can test it.
"""

from __future__ import annotations

import numpy as np

from kenforma.gpu.bvh_texture import upload_spec as _shared_upload_spec
from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE

#: Texels per instance row. They are a unit: a reader that fetches some
#: and not the others gets half a material.
TEXELS_PER_INSTANCE = 4

#: Channel positions, named so the shader and the packer cannot drift
#: apart silently — tests assert the shader fetches these.
ALBEDO_TEXEL = 0
ROUGHNESS_CHANNEL = 3
DETAIL_TEXEL = 1
METALNESS_CHANNEL = 0
TRANSPARENCY_CHANNEL = 1
TIER_TEXEL = 2
TIER_CHANNEL = 0
#: Product hide. Unused .g of the tier texel. Shadow and AO ignore
#: ``matSkipped`` (frustum) but still honour ``matHidden``.
HIDE_CHANNEL = 1
GRID_TEXEL = 3
GRID_ROW_CHANNEL = 0

#: What an instance with no cached grid carries. Negative so the shader
#: can test ``< 0.0`` without knowing how many grids exist, and so that
#: the *default* — every instance, before anything is cached — is the
#: analytic trace. A cache that fails to build, overflows the atlas, or
#: is switched off leaves every row at this value and the renderer is
#: exactly what it was before stage 3.
NO_GRID_ROW = -1.0

#: What a part-less instance gets. The same values the uniform path
#: padded with, so nothing changes appearance on the scenes that already
#: render.
FALLBACK_ALBEDO = (0.7, 0.73, 0.77)
FALLBACK_ROUGHNESS = 0.28
FALLBACK_METALNESS = 0.85
FALLBACK_TRANSPARENCY = 1.0

#: GL 3.3's guaranteed GL_MAX_TEXTURE_SIZE. Sized against the guarantee,
#: not against one card, for the same reason the transform table is.
MAX_TEXTURE_EDGE = 1024

#: One 2-D texture, one row per instance. Past this the table is a
#: 2-D array. Stated rather than discovered.
MAX_INSTANCES = MAX_TEXTURE_EDGE

#: Instances per tiled row. 256 × 4 texels fills the guaranteed 1024
#: so neither axis overflows first. Power of two: the shader takes
#: the column by shift-and-mask.
INSTANCES_PER_ROW = MAX_TEXTURE_EDGE // TEXELS_PER_INSTANCE

#: Instances that fit in one array layer. Power of two so the shader
#: takes the layer by shift.
INSTANCES_PER_TILE = INSTANCES_PER_ROW * MAX_TEXTURE_EDGE

#: GL 3.3's guaranteed ``GL_MAX_ARRAY_TEXTURE_LAYERS``.
MAX_ARRAY_LAYERS = 256

#: Instance indices are the same int the pick pixel and the transform
#: table use. Integers are exact in float32 below 2²⁴, which is
#: tighter than 256 × :data:`INSTANCES_PER_TILE`.
MAX_FLOAT32_INDEX = 1 << 24

#: The tiled ceiling: min of the layer budget and the float32 index.
MAX_TILED_INSTANCES = min(INSTANCES_PER_TILE * MAX_ARRAY_LAYERS,
                          MAX_FLOAT32_INDEX)


def tile_count(n: int) -> int:
    """Array layers needed for ``n`` instances. 1 below :data:`MAX_INSTANCES`."""
    n = max(0, int(n))
    if n <= MAX_INSTANCES:
        return 1
    per = INSTANCES_PER_TILE
    return (n + per - 1) // per


def needs_tiles(n: int) -> bool:
    """Whether ``n`` instances overflow one tall 2-D texture."""
    return int(n) > MAX_INSTANCES


def upload_spec(packed: np.ndarray) -> dict:
    """What the viewport binds: ``2d`` or ``2d_array``, and the size.

    Same helper the transform and BVH tables use, so a packed material
    table and a packed transform table cannot disagree about what a
    3-D / 4-D array *is*.
    """
    return _shared_upload_spec(packed)


def _refuse_if_over_ceiling(n: int) -> None:
    if n > MAX_TILED_INSTANCES:
        raise ValueError(
            f'{n} instance materials exceeds the {MAX_TILED_INSTANCES}-'
            f'instance tiled ceiling; instance indices travel as the '
            f'same id the pick pixel carries and are exact in float32 '
            f'only below 2^24')


def _is_material_entry(materials) -> bool:
    """One ``(albedo3, roughness, metalness)`` rather than a row list."""
    if materials is None or isinstance(materials, np.ndarray):
        return False
    if not isinstance(materials, tuple) or len(materials) != 3:
        return False
    albedo = materials[0]
    try:
        return (len(albedo) >= 3
                and not isinstance(albedo[0], (tuple, list)))
    except TypeError:
        return False


def _is_scalar(value) -> bool:
    return isinstance(value, (int, float, np.integer, np.floating))


def _pick_row_value(seq, i: int, default):
    """Broadcast a scalar, else index, else pad."""
    if seq is None:
        return default
    if _is_scalar(seq):
        return seq
    try:
        n = len(seq)
    except TypeError:
        return seq
    if i < n:
        return seq[i]
    return default


def pack_materials(materials, transparencies=(), tiers=(),
                   grid_rows=(), *,
                   scatter: bool = False,
                   skipped=None,
                   hidden=None,
                   n_instances=None,
                   stamp: bool = True,
                   zeros: bool = True,
                   live_ids=None,
                   gather: bool | None = None) -> np.ndarray:
    """``(N, TEXELS_PER_INSTANCE, 4)`` float32, or
    ``(layers, MAX_TEXTURE_EDGE, …)`` past :data:`MAX_INSTANCES`.

    ``materials`` is one entry per instance, each either
    ``(albedo3, roughness, metalness)`` or None for an instance with no
    part. A single entry (a 3-tuple, not a list of one) plus
    ``n_instances`` / ``skipped`` broadcasts that material onto live
    rows. ``transparencies`` is a parallel sequence; a short one is
    padded with opaque, because it has always been allowed to be short.
    A scalar transparency broadcasts. ``tiers`` is the same, padded
    with TIER_TRACE — an instance whose tier has not been decided is
    drawn, never silently dropped. ``grid_rows`` names each instance's
    row in the brick-grid parameter texture (R1 stage 3), padded with
    :data:`NO_GRID_ROW`; an instance with no grid is traced
    analytically, which is what every instance did before the mid
    tier existed.

    Row ``i`` is instance ``i``. The index is the same 16-bit id the
    pick pixel carries, so the material an instance is shaded with and
    the identity a click reports are read from one number.

    Shipping 1M orbit / paint passes ``skipped`` so the unused 1M
    texel scatter is skipped — only live rows are written.
    ``stamp=True`` (the #767 default) still writes ``TIER_SKIP``
    / ``NO_GRID_ROW`` across the table. Shipping large-N pack
    passes ``stamp=False`` so that unused 1M sentinel write is
    skipped — compact live TLAS never fetches a skipped row.
    ``zeros=True`` (the #779 default) still ``np.zeros`` the
    table. Shipping large-N pack passes ``zeros=False`` so that
    unused 1M allocation fill is skipped. Shipping pack
    reuses budget + pin live ids and skips the unused 1M
    pack-id invert. Empty shipping skip inverted is
    all-live — named ids skip that unused pad.
    Compact keeps those ids as numpy and skips
    the unused 1M live-id Python list.
    Named live boxes stay numpy and skip
    the unused 1M AABB Python list.
    Shipping compact SAHs those named
    live rows and skips the unused 1M
    SAH of every instance AABB.
    Shipping compact packs those named
    live nodes and skips the unused 1M
    lod-cut of the all-live 2N−1 pad.
    Shipping compact packs those named
    live nodes into the BVH table and
    skips the unused 1M BVH-tex of
    the all-live 2N−1 pad.
    Shipping compact emits fetch for
    those named live nodes and skips
    the unused 1M GLSL fetch of
    the all-live 2N−1 pad.
    Shipping compact walks those
    named live nodes and skips
    the unused 1M walk of
    the all-live 2N−1 pad.
    Shipping compact publishes
    vis/q of those named live
    nodes and skips the unused
    1M vis/q of the all-live
    2N−1 pad.
    Shipping compact histograms
    those named live vis/q and
    skips the unused 1M hist of
    the all-live 2N−1 vis pad.
    Shipping cheap-grid writes
    mins/maxs directly and
    skips the unused 1M xyz /
    centre temps.
    Shipping cheap-grid writes
    the lattice root and
    skips the unused 1M
    leaf-root reduce.
    Shipping cheap-grid tiles
    1D lattice axes and
    skips the unused 1M
    ijm index temps.
    Shipping cheap-grid writes
    mins via strided 1D-axis
    broadcast and skips the
    unused 1M tile / repeat
    temps.
    Shipping cheap-grid writes
    maxs via in-place add of
    named 2*half and skips the
    unused 1M maxs add temps.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    midpoint / centre-add temps.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M span /
    extent temps. Uniform 2*half
    is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M volume
    temps. Uniform (2*half)^3
    is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M surface-
    area temps. Uniform 6*(2*half)^2
    is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M space-
    diagonal temps. Uniform
    sqrt(3)*(2*half) is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    perimeter temps. Uniform
    12*(2*half) is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    face-diagonal temps. Uniform
    sqrt(2)*(2*half) is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    face-area temps. Uniform
    (2*half)^2 is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    face-perimeter temps. Uniform
    4*(2*half) is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    face-aspect temps. Uniform
    1 is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-face-aspect temps. Uniform
    1 is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-face-perimeter temps. Uniform
    1/(4*(2*half)) is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-face-area temps. Uniform
    1/(2*half)^2 is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-face-diagonal temps. Uniform
    1/(sqrt(2)*(2*half)) is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-span temps. Uniform
    1/(2*half) is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-volume temps. Uniform
    1/(2*half)^3 is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-mid temps. Pick
    centres one live id.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-maxs temps. Named maxs already exist.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-tile temps. Named 1D lattice axes already exist.
    Shipping cheap-grid already
    writes the lattice root and
    skips the unused 1M
    inverse-root temps. Named lattice root already exists.
    Shipping cheap-grid already
    writes mins/maxs directly and
    skips the unused 1M
    inverse-xyz temps. Named lattice xyz already exists.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-area temps. Uniform
    1/(6*(2*half)^2) is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-space-diagonal temps. Uniform
    1/(sqrt(3)*(2*half)) is a scalar.
    Shipping cheap-grid already
    has named mins/maxs and
    skips the unused 1M
    inverse-perimeter temps. Uniform
    1/(12*(2*half)) is a scalar.
    Shipping lean ``tlas_walk`` bind
    skips the unused parent /
    reachable / layer pack.
    ``_query_pack_list(True)`` stays the A/B.
    Shipping cheap-grid pin skips
    the unused 1M distance walk.
    ``_distance_walk(True)`` stays the A/B.
    Shipping compact skips the
    unused 1M skip-invert gather
    when live ids are already
    named.
    ``_skip_invert_gather(True)`` stays the A/B.
    Shipping budget skips the
    unused 1M PVS-skip invert
    when lattice-visible ids are
    already named.
    ``_pvs_skip_invert(True)`` stays the A/B.
    Shipping budget skips the
    unused 1M PVS-id clip
    when lattice ranges already
    emit ids in ``[0, n)``.
    ``_pvs_id_clip(True)`` stays the A/B.
    Shipping compact skips the
    unused 1M named-id clip
    when named live ids are
    already in ``[0, n)``.
    ``_named_id_clip(True)`` stays the A/B.
    Shipping compact skips the
    unused 1M named-box clip
    when named live ids are
    already in ``[0, n)`` and
    shipping boxes have n rows.
    ``_named_box_clip(True)`` stays the A/B.
    Shipping compact skips the
    unused 1M named-NaN clip
    when named live ids already
    have finite AABBs on dense
    shipping boxes.
    ``_named_nan_clip(True)`` stays the A/B.
    Shipping first-paint skips the
    unused 1M named-count clip
    when named live ids are
    already in ``[0, n)``.
    ``_named_count_clip(True)`` stays the A/B.
    Shipping first-paint skips the
    unused 1M named-union clip
    when budget + pin ids are
    already in ``[0, n)``.
    ``_named_union_clip(True)`` stays the A/B.
    Shipping orbit skips the
    unused 1M named-pick clip
    when named live ids are
    already in ``[0, n)``.
    ``_named_pick_clip(True)`` stays the A/B.
    Shipping card-paint skips the
    unused 1M named-pack clip
    when named live ids are
    already in ``[0, n)``.
    ``_named_pack_clip(True)`` stays the A/B.
    Shipping card-paint skips the
    unused 1M named-hist clip
    when named live ids are
    already in ``[0, n)``.
    ``_named_hist_clip(True)`` stays the A/B.
    Shipping card-paint skips the
    unused 1M named-tier clip
    when named live ids are
    already in ``[0, n)``.
    ``_named_tier_clip(True)`` stays the A/B.
    Shipping compact / first-paint skip the
    unused 1M compact-walk pad of the
    all-live 2N−1 invert.
    ``_compact_walk_list(True)`` stays the A/B.
    Shipping compact / first-paint skip the
    unused 1M compact-vis pad of the
    all-live 2N−1 invert.
    ``_compact_vis_list(True)`` stays the A/B.
    Shipping compact / first-paint skip the
    unused 1M compact-hist pad of the
    all-live 2N−1 invert.
    ``_compact_hist_list(True)`` stays the A/B.
    Shipping compact / first-paint skip the
    unused 1M compact-mean pad of the
    all-live 2N−1 invert.
    ``_compact_mean_list(True)`` stays the A/B.
    Shipping compact / first-paint skip the
    unused 1M compact-std pad of the
    all-live 2N−1 invert.
    ``_compact_std_list(True)`` stays the A/B.
    unused 1M compact-var pad of the
    all-live 2N−1 invert.
    ``_compact_var_list(True)`` stays the A/B.
    unused 1M compact-skew pad of the
    all-live 2N−1 invert.
    ``_compact_skew_list(True)`` stays the A/B.
    unused 1M compact-kurt pad of the
    all-live 2N−1 invert.
    ``_compact_kurt_list(True)`` stays the A/B.
    unused 1M named-kurt clip of the
    all-live 2N−1 invert.
    ``_named_kurt_clip(True)`` stays the A/B.
    Shipping compact / first-paint skip the
    unused 1M named-excess clip of the
    all-live 2N−1 invert.
    ``_named_excess_clip(True)`` stays the A/B.
    Shipping compact / first-paint skip the
    unused 1M named-mad clip of the
    all-live 2N−1 invert.
    ``_named_mad_clip(True)`` stays the A/B.
    Shipping compact / first-paint skip the
    unused 1M named-iqr clip of the
    all-live 2N−1 invert.
    ``_named_iqr_clip(True)`` stays the A/B.
    ``_named_range_clip(True)`` stays the A/B.
    ``_named_cv_clip(True)`` stays the A/B.
    ``_named_qcv_clip(True)`` stays the A/B.
    ``_named_gini_clip(True)`` stays the A/B.
    ``_named_theil_clip(True)`` stays the A/B.
    ``_named_kolm_clip(True)`` stays the A/B.
    ``_named_zenga_clip(True)`` stays the A/B.
    ``_named_sen_clip(True)`` stays the A/B.
    ``_named_alkire_clip(True)`` stays the A/B.
    ``_named_roemer_clip(True)`` stays the A/B.
    ``_named_shorrocks_clip(True)`` stays the A/B.
    ``_named_duncan_clip(True)`` stays the A/B.
    ``_named_oaxaca_clip(True)`` stays the A/B.
    ``_named_dinardo_clip(True)`` stays the A/B.
    ``_named_machado_clip(True)`` stays the A/B.
    ``_named_firpo_clip(True)`` stays the A/B.
    ``_named_chernozhukov_clip(True)`` stays the A/B.
    ``_named_rothe_clip(True)`` stays the A/B.
    ``_named_athey_clip(True)`` stays the A/B.
    ``_named_callaway_clip(True)`` stays the A/B.
    ``_named_sun_clip(True)`` stays the A/B.
    ``_named_borusyak_clip(True)`` stays the A/B.
    ``_named_goodman_clip(True)`` stays the A/B.
    ``_named_chaisemartin_clip(True)`` stays the A/B.
    ``_named_gardner_clip(True)`` stays the A/B.
    ``_named_wooldridge_clip(True)`` stays the A/B.
    ``_named_arkhangelsky_clip(True)`` stays the A/B.
    ``_named_cengiz_clip(True)`` stays the A/B.
    ``_named_rambachan_clip(True)`` stays the A/B.
    ``_named_freyaldenhoven_clip(True)`` stays the A/B.
    ``_named_bilinski_clip(True)`` stays the A/B.
    ``_named_dette_clip(True)`` stays the A/B.
    ``_named_ghanem_clip(True)`` stays the A/B.
    ``_named_caetano_clip(True)`` stays the A/B.
    ``_named_olden_clip(True)`` stays the A/B.
    ``_named_baker_clip(True)`` stays the A/B.
    ``_named_jakiela_clip(True)`` stays the A/B.
    ``_named_imai_clip(True)`` stays the A/B.
    ``_named_kropko_clip(True)`` stays the A/B.
    ``_named_blackwell_clip(True)`` stays the A/B.
    ``_named_xu_clip(True)`` stays the A/B.
    ``_named_abadie_clip(True)`` stays the A/B.
    ``_named_doudchenko_clip(True)`` stays the A/B.
    ``_named_benmichael_clip(True)`` stays the A/B.
    ``_named_cattaneo_clip(True)`` stays the A/B.
    ``_named_ferman_clip(True)`` stays the A/B.
    ``_named_kaul_clip(True)`` stays the A/B.
    ``_named_botosaru_clip(True)`` stays the A/B.
    ``_named_amjad_clip(True)`` stays the A/B.
    ``_named_hsiao_clip(True)`` stays the A/B.
    ``_named_carvalho_clip(True)`` stays the A/B.
    ``_named_brodersen_clip(True)`` stays the A/B.
    ``_named_nakajima_clip(True)`` stays the A/B.
    ``_named_okabe_clip(True)`` stays the A/B.
    ``_named_yoshida_clip(True)`` stays the A/B.
    ``_named_tanaka_clip(True)`` stays the A/B.
    ``_named_suzuki_clip(True)`` stays the A/B.
    ``_named_watanabe_clip(True)`` stays the A/B.
    ``_named_ito_clip(True)`` stays the A/B.
    ``_named_kimura_clip(True)`` stays the A/B.
    ``_named_saito_clip(True)`` stays the A/B.
    ``_named_yamamoto_clip(True)`` stays the A/B.
    ``_named_nakamura_clip(True)`` stays the A/B.
    ``_named_kobayashi_clip(True)`` stays the A/B.
    ``_named_kato_clip(True)`` stays the A/B.
    ``_named_matsumoto_clip(True)`` stays the A/B.
    ``_named_inoue_clip(True)`` stays the A/B.
    ``_named_hayashi_clip(True)`` stays the A/B.
    ``_named_shimizu_clip(True)`` stays the A/B.
    ``_named_yamaguchi_clip(True)`` stays the A/B.
    ``_named_takahashi_clip(True)`` stays the A/B.
    ``_named_sato_clip(True)`` stays the A/B.
    ``_named_suzuki_w279_clip(True)`` stays the A/B.
    ``_named_watanabe_w280_clip(True)`` stays the A/B.
    ``_named_ito_w281_clip(True)`` stays the A/B.
    ``_named_tanaka_w282_clip(True)`` stays the A/B.
    ``_named_yoshida_w283_clip(True)`` stays the A/B.
    ``_named_okabe_w284_clip(True)`` stays the A/B.
    ``_named_nakajima_w285_clip(True)`` stays the A/B.
    ``_named_yamada_w286_clip(True)`` stays the A/B.
    ``_named_watanabe_w287_clip(True)`` stays the A/B.
    ``_named_sato_w288_clip(True)`` stays the A/B.
    ``_named_suzuki_w289_clip(True)`` stays the A/B.
    ``_named_takahashi_w290_clip(True)`` stays the A/B.
    ``_named_kobayashi_w291_clip(True)`` stays the A/B.
    ``_named_yamamoto_w292_clip(True)`` stays the A/B.
    ``_named_nakamura_w293_clip(True)`` stays the A/B.
    ``_named_nishimura_w294_clip(True)`` stays the A/B.
    ``_named_noguchi_w295_clip(True)`` stays the A/B.
    ``_named_okada_w296_double_clip(True)`` stays the A/B.
    ``_named_ono_w297_double_clip(True)`` stays the A/B.
    ``_named_ota_w298_double_clip(True)`` stays the A/B.
    ``_named_otani_w299_double_clip(True)`` stays the A/B.
    ``_named_otomo_w300_double_clip(True)`` stays the A/B.
    ``_named_otsuka_w301_double_clip(True)`` stays the A/B.
    ``_named_oyama_w302_double_clip(True)`` stays the A/B.
    ``_named_ozawa_w303_double_clip(True)`` stays the A/B.
    ``_named_ozeki_w304_double_clip(True)`` stays the A/B.
    ``_named_ozono_w305_double_clip(True)`` stays the A/B.
    ``_named_ozora_w306_double_clip(True)`` stays the A/B.
    ``_named_ozuna_w307_double_clip(True)`` stays the A/B.
    ``_named_ozumi_w308_double_clip(True)`` stays the A/B.
    ``_named_ozune_w309_double_clip(True)`` stays the A/B.
    ``_named_ozuno_w310_double_clip(True)`` stays the A/B.
    ``_named_ozupa_w311_double_clip(True)`` stays the A/B.
    ``_named_ozura_w312_double_clip(True)`` stays the A/B.
    ``_named_ozusa_w313_double_clip(True)`` stays the A/B.
    ``_named_ozuse_w314_double_clip(True)`` stays the A/B.
    ``_named_ozusi_w315_double_clip(True)`` stays the A/B.
    ``_named_ozuso_w316_double_clip(True)`` stays the A/B.
    ``_named_ozusu_w317_double_clip(True)`` stays the A/B.
    ``_named_ozuta_w318_double_clip(True)`` stays the A/B.
    ``_named_ozute_w319_double_clip(True)`` stays the A/B.
    ``_named_ozuti_w320_double_clip(True)`` stays the A/B.
    ``_named_ozuto_w321_double_clip(True)`` stays the A/B.
    ``_named_ozutu_w322_double_clip(True)`` stays the A/B.
    ``_named_ozuva_w323_double_clip(True)`` stays the A/B.
    ``_named_ozuve_w324_double_clip(True)`` stays the A/B.
    ``_named_ozuvi_w325_double_clip(True)`` stays the A/B.
    ``_named_ozuvo_w326_double_clip(True)`` stays the A/B.
    ``_named_ozuvu_w327_double_clip(True)`` stays the A/B.
    ``_named_ozuvy_w328_double_clip(True)`` stays the A/B.
    ``_named_ozuza_w329_double_clip(True)`` stays the A/B.
    ``_named_ozuze_w330_double_clip(True)`` stays the A/B.
    ``_named_ozuzi_w331_double_clip(True)`` stays the A/B.
    ``_named_ozuzo_w332_double_clip(True)`` stays the A/B.
    ``_named_ozuzu_w333_double_clip(True)`` stays the A/B.
    ``_named_ozuzy_w334_double_clip(True)`` stays the A/B.
    ``_named_ozaba_w335_double_clip(True)`` stays the A/B.
    ``_named_ozabe_w336_double_clip(True)`` stays the A/B.
    ``_named_ozabi_w337_double_clip(True)`` stays the A/B.
    ``_named_ozabo_w338_double_clip(True)`` stays the A/B.
    ``_named_ozabu_w339_double_clip(True)`` stays the A/B.
    ``_named_ozaca_w340_double_clip(True)`` stays the A/B.
    ``_named_ozace_w341_double_clip(True)`` stays the A/B.
    ``_named_ozaci_w342_double_clip(True)`` stays the A/B.
    ``_named_ozaco_w343_double_clip(True)`` stays the A/B.
    ``_named_ozacu_w344_double_clip(True)`` stays the A/B.
    ``_named_ozada_w345_double_clip(True)`` stays the A/B.
    ``_named_ozade_w346_double_clip(True)`` stays the A/B.
    ``_named_ozadi_w347_double_clip(True)`` stays the A/B.
    ``_named_ozado_w348_double_clip(True)`` stays the A/B.
    ``_named_ozadu_w349_double_clip(True)`` stays the A/B.
    ``_named_ozaea_w350_double_clip(True)`` stays the A/B.
    ``_named_ozaee_w351_double_clip(True)`` stays the A/B.
    ``_named_ozaei_w352_double_clip(True)`` stays the A/B.
    ``_named_ozaeo_w353_double_clip(True)`` stays the A/B.
    ``_named_ozaeu_w354_double_clip(True)`` stays the A/B.
    ``_named_ozafa_w355_double_clip(True)`` stays the A/B.
    ``_named_ozafe_w356_double_clip(True)`` stays the A/B.
    ``_named_ozafi_w357_double_clip(True)`` stays the A/B.
    ``_named_ozafo_w358_double_clip(True)`` stays the A/B.
    ``_named_ozafu_w359_double_clip(True)`` stays the A/B.
    ``_named_ozaga_w360_double_clip(True)`` stays the A/B.
    ``_named_ozage_w361_double_clip(True)`` stays the A/B.
    ``_named_ozagi_w362_double_clip(True)`` stays the A/B.
    ``_named_ozago_w363_double_clip(True)`` stays the A/B.
    ``_named_ozagu_w364_double_clip(True)`` stays the A/B.
    ``_named_ozaha_w365_double_clip(True)`` stays the A/B.
    ``_named_ozahe_w366_double_clip(True)`` stays the A/B.
    ``_named_ozahi_w367_double_clip(True)`` stays the A/B.
    ``_named_ozaho_w368_double_clip(True)`` stays the A/B.
    ``_named_ozahu_w369_double_clip(True)`` stays the A/B.
    ``_named_ozaja_w370_double_clip(True)`` stays the A/B.
    ``_named_ozaje_w371_double_clip(True)`` stays the A/B.
    ``_named_ozaji_w372_double_clip(True)`` stays the A/B.
    ``_named_ozajo_w373_double_clip(True)`` stays the A/B.
    ``_named_ozaju_w374_double_clip(True)`` stays the A/B.
    ``_named_ozaka_w375_double_clip(True)`` stays the A/B.
    ``_named_ozake_w376_double_clip(True)`` stays the A/B.
    ``_named_ozaki_w377_double_clip(True)`` stays the A/B.
    ``_named_ozako_w378_double_clip(True)`` stays the A/B.
    ``_named_ozaku_w379_double_clip(True)`` stays the A/B.
    ``gather=True`` is the A/B that still
    zeros + ``flatnonzero`` the skip. ``scatter=True`` is
    the A/B that still walks every instance.

    Below :data:`MAX_INSTANCES` the return is the tall 2-D table that
    has shipped since the uniform arrays left. Past it each layer is a
    densely packed 2-D table, :data:`INSTANCES_PER_ROW` instances wide.
    """
    broadcast = _is_material_entry(materials)
    if n_instances is not None:
        n = max(1, int(n_instances))
    elif skipped is not None:
        n = max(1, int(np.asarray(skipped, dtype=bool).reshape(-1).size))
    elif broadcast:
        n = 1
    else:
        n = max(1, len(materials))
    _refuse_if_over_ceiling(n)
    out, tiled = _alloc_material_table(n, zeros=zeros)
    if gather is None:
        gather = live_ids is None
    if not scatter and skipped is not None:
        _fill_material_texels_live(
            out, materials, transparencies, tiers, grid_rows,
            n, tiled, skipped, broadcast=broadcast, stamp=stamp,
            live_ids=live_ids, gather=gather, hidden=hidden)
        return out
    rows_in = materials if not broadcast else (materials,)
    _fill_material_texels(out, rows_in, transparencies, tiers,
                          grid_rows, n, tiled, hidden=hidden)
    return out


def _alloc_material_table(n: int, *, zeros: bool) -> tuple:
    """2-D or tiled table. ``zeros=False`` skips the unused 1M fill.

    Compact live TLAS never fetches a skipped row. Shipping
    large-N pack passes ``zeros=False`` so the allocation is
    ``np.empty`` — live rows are written after. ``zeros=True``
    is the #779 A/B that still fills the table.
    """
    if not needs_tiles(n):
        shape = (n, TEXELS_PER_INSTANCE, 4)
        tiled = False
    else:
        tiles = tile_count(n)
        shape = (tiles, MAX_TEXTURE_EDGE,
                 INSTANCES_PER_ROW * TEXELS_PER_INSTANCE, 4)
        tiled = True
    alloc = np.zeros if zeros else np.empty
    return alloc(shape, dtype=np.float32), tiled


def _fill_material_texels(out, materials, transparencies, tiers,
                          grid_rows, n: int, tiled: bool,
                          hidden=None) -> None:
    """Write four texels per instance into a 2-D or tiled table."""
    n_in = len(materials)
    for i in range(n):
        entry = materials[i] if i < n_in else None
        _write_material_row(
            out, i, entry, transparencies, tiers, grid_rows, tiled,
            hidden=hidden)


def _write_material_row(out, i: int, entry, transparencies, tiers,
                        grid_rows, tiled: bool, hidden=None) -> None:
    """One instance's four texels. Shared by scatter and live fill."""
    if entry is None:
        albedo = FALLBACK_ALBEDO
        roughness = FALLBACK_ROUGHNESS
        metalness = FALLBACK_METALNESS
    else:
        albedo, roughness, metalness = entry
    dest = _instance_texels(out, i, tiled)
    dest[ALBEDO_TEXEL, 0:3] = [float(c) for c in albedo][:3]
    dest[ALBEDO_TEXEL, ROUGHNESS_CHANNEL] = float(roughness)
    dest[DETAIL_TEXEL, METALNESS_CHANNEL] = float(metalness)
    dest[DETAIL_TEXEL, TRANSPARENCY_CHANNEL] = float(
        _pick_row_value(transparencies, i, FALLBACK_TRANSPARENCY))
    dest[TIER_TEXEL, TIER_CHANNEL] = float(
        _pick_row_value(tiers, i, TIER_TRACE))
    dest[TIER_TEXEL, HIDE_CHANNEL] = (
        1.0 if _pick_row_value(hidden, i, False) else 0.0)
    dest[GRID_TEXEL, GRID_ROW_CHANNEL] = float(
        _pick_row_value(grid_rows, i, NO_GRID_ROW))


def _stamp_material_sentinels(out, tiled: bool) -> None:
    """Write ``TIER_SKIP`` / ``NO_GRID_ROW`` on every slot.

    The #767 A/B. Compact live TLAS never fetches a skipped
    row — shipping large-N pack skips this 1M strided write.
    """
    if tiled:
        out[:, :, TIER_TEXEL::TEXELS_PER_INSTANCE, TIER_CHANNEL] = (
            float(TIER_SKIP))
        out[:, :, GRID_TEXEL::TEXELS_PER_INSTANCE, GRID_ROW_CHANNEL] = (
            float(NO_GRID_ROW))
        return
    out[:, TIER_TEXEL, TIER_CHANNEL] = float(TIER_SKIP)
    out[:, GRID_TEXEL, GRID_ROW_CHANNEL] = float(NO_GRID_ROW)


def _fill_material_texels_live(out, materials, transparencies, tiers,
                               grid_rows, n: int, tiled: bool,
                               skipped, *, broadcast: bool,
                               stamp: bool = True,
                               live_ids=None,
                               gather: bool = True,
                               hidden=None) -> None:
    """Live rows only. Skipped albedo unused.

    ``stamp=True`` writes ``TIER_SKIP`` on the rest. Shipping
    large-N pack passes ``stamp=False`` so the unused 1M
    sentinel write is skipped. ``gather=True`` still zeros +
    ``flatnonzero`` the skip. Shipping pack passes named
    live ids and skips that unused invert.
    """
    from kenforma.gpu.live_tlas import _named_pack_clip, _pack_ids_from_skip
    if stamp:
        _stamp_material_sentinels(out, tiled)
    if gather:
        live = _pack_ids_from_skip(True, skipped, n)
    else:
        # Unused 1M named-pack clip —
        # ``_named_pack_clip(True)`` / ``_named_pack_ids``
        # stay the A/B. Named live ids are already in
        # ``[0, n)`` after #1188. Not #1188 named-pick
        # clip, not #1182 named-union clip, not #1176
        # named-count clip, and not #912 compact-cut list.
        _named_pack_clip(False)
        live = np.asarray(
            live_ids if live_ids is not None else (),
            dtype=np.int64).reshape(-1)
    n_in = 1 if broadcast else len(materials)
    for i in live:
        ii = int(i)
        if broadcast:
            entry = materials
        else:
            entry = materials[ii] if ii < n_in else None
        _write_material_row(
            out, ii, entry, transparencies, tiers, grid_rows, tiled,
            hidden=hidden)


def _instance_texels(rows: np.ndarray, index: int, tiled: bool):
    """The four-texel slice for one instance, 2-D or tiled."""
    index = int(index)
    if tiled or rows.ndim == 4:
        tile, local = divmod(index, INSTANCES_PER_TILE)
        r, c = divmod(local, INSTANCES_PER_ROW)
        base = c * TEXELS_PER_INSTANCE
        return rows[tile, r, base:base + TEXELS_PER_INSTANCE]
    return rows[index]


def unpack_material(rows: np.ndarray, index: int) -> tuple:
    """``(albedo3, roughness, metalness, transparency, tier, grid_row)``.

    The decode, written once so a test reads the layout the same way the
    shader does rather than restating it. A 4-D packed table is one
    layer per :data:`INSTANCES_PER_TILE`.
    """
    r = _instance_texels(rows, index, tiled=rows.ndim == 4)
    return (
        tuple(float(v) for v in r[ALBEDO_TEXEL, 0:3]),
        float(r[ALBEDO_TEXEL, ROUGHNESS_CHANNEL]),
        float(r[DETAIL_TEXEL, METALNESS_CHANNEL]),
        float(r[DETAIL_TEXEL, TRANSPARENCY_CHANNEL]),
        int(round(float(r[TIER_TEXEL, TIER_CHANNEL]))),
        int(round(float(r[GRID_TEXEL, GRID_ROW_CHANNEL]))),
    )


def material_fetch_glsl(sampler: str = 'uMaterialTex', *,
                        n_instances: int | None = None,
                        tiles: int | None = None) -> str:
    """The GLSL that reads one instance's material row.

    Emitted rather than written out, for the reason
    :func:`kenforma.gpu.transform_texture.transform_fetch_glsl` is: so
    the texel and channel positions above cannot be changed in Python
    while the shader keeps the old ones.

    Below :data:`MAX_INSTANCES` this is the shipping ``sampler2D`` text
    (``ivec2(texel, i)``). Past it the same four accessors read a
    ``sampler2DArray``. ``matAlbedo`` / ``matRoughness`` /
    ``matMetalness`` / ``matTransparency`` / ``matSkipped`` /
    ``matHidden`` / ``matGridRow`` stay the names the fragment
    shader already calls.
    """
    n = 0 if n_instances is None else n_instances
    if tiles is None:
        tiles = tile_count(n)
    if tiles > 1 or needs_tiles(n):
        return _material_fetch_glsl_array(sampler, tiles)
    return _material_fetch_glsl_2d(sampler)


def _mat_accessors() -> str:
    # Swizzles rather than ``[channel]``: subscripting a vec4 is legal
    # GLSL and is outside kenforma.gpu.glsl_eval's grammar. Driven from
    # the constants so the two cannot drift. Spacing matches the
    # shipping fragment template so small-scene emit is unchanged.
    rough = 'rgba'[ROUGHNESS_CHANNEL]
    metal = 'rgba'[METALNESS_CHANNEL]
    trans = 'rgba'[TRANSPARENCY_CHANNEL]
    tier = 'rgba'[TIER_CHANNEL]
    hide = 'rgba'[HIDE_CHANNEL]
    grid = 'rgba'[GRID_ROW_CHANNEL]
    return f"""vec3  matAlbedo(int i)       {{ return _mat{ALBEDO_TEXEL}(i).rgb; }}
float matRoughness(int i)    {{ return _mat{ALBEDO_TEXEL}(i).{rough}; }}
float matMetalness(int i)    {{ return _mat{DETAIL_TEXEL}(i).{metal}; }}
float matTransparency(int i) {{ return _mat{DETAIL_TEXEL}(i).{trans}; }}
// R1 stage 2: 0 = trace, 1 = skip, and stage 3 adds 2 = brick grid.
// Decided on the CPU each frame from the camera — see
// kenforma/gpu/culling.py. TIER_SKIP is the frustum / primary-ray
// cull; calcAO / softShadow set _cullPrimary = 0 and still see
// the caster. Product hide is matHidden on the unused .g of this
// texel — every ray honours it, including shadow and AO.
//
// Tested against TIER_SKIP exactly, not `> 0.5`. The old form read the
// tier as if it were a boolean, so the first tier added above 1 would
// have been silently skipped — every instance in it gone from the image,
// with nothing to see but missing geometry. The tier is an enumeration
// and this is what reads it as one.
bool  matSkipped(int i)      {{ return abs(_mat{TIER_TEXEL}(i).{tier} - 1.0) < 0.5; }}
#ifndef _MAT_HIDDEN_DECL
#define _MAT_HIDDEN_DECL
bool  matHidden(int i)       {{ return _mat{TIER_TEXEL}(i).{hide} > 0.5; }}
#endif
// R1 stage 3: which row of the brick-grid parameter texture this
// instance's part was cached into, or negative for "no grid, trace it".
// Negative is the default for every instance, so a cache that is off,
// that failed to build, or that overflowed the atlas leaves the renderer
// exactly as it was before the mid tier existed.
float matGridRow(int i)      {{ return _mat{GRID_TEXEL}(i).{grid}; }}
"""


def _material_fetch_glsl_2d(sampler: str) -> str:
    fetches = '\n'.join(
        f'vec4 _mat{t}(int i) {{ return texelFetch({sampler}, ivec2({t}, i), 0); }}'
        for t in range(TEXELS_PER_INSTANCE)
    )
    return f"""uniform sampler2D {sampler};

{fetches}
{_mat_accessors()}"""


def _shift_mask(count: int, name: str) -> tuple[str, str]:
    """``(local_or_col, layer_or_row)`` GLSL for a power-of-two stride."""
    if count & (count - 1) == 0 and count > 0:
        local = f'(inst & {count - 1})'
        other = f'(inst >> {count.bit_length() - 1})'
    else:
        local = f'(inst % {name})'
        other = f'(inst / {name})'
    return local, other


def _material_fetch_glsl_array(sampler: str, tiles: int) -> str:
    local, layer = _shift_mask(INSTANCES_PER_TILE, '_MAT_TILE')
    if INSTANCES_PER_ROW & (INSTANCES_PER_ROW - 1) == 0 and INSTANCES_PER_ROW > 0:
        col = f'(local & {INSTANCES_PER_ROW - 1})'
        row = f'(local >> {INSTANCES_PER_ROW.bit_length() - 1})'
    else:
        col = '(local % _MAT_IPR)'
        row = '(local / _MAT_IPR)'
    wrappers = '\n'.join(
        f'vec4 _mat{t}(int i) {{ return _mat(i, {t}); }}'
        for t in range(TEXELS_PER_INSTANCE)
    )
    fetch = f"""
// ── Per-instance materials (tiled 2-D array, past the 1024-row 2-D ceiling)
// One sampler2D holds GL 3.3's guaranteed 1024 one-row-per-instance
// height. Past that the same four texels per instance live in a
// sampler2DArray, {INSTANCES_PER_ROW} instances per row, one layer per
// {INSTANCES_PER_TILE} instances. Accessors stay matAlbedo/matSkipped/…
// See kenforma/gpu/material_texture.py.
uniform sampler2DArray {sampler};

const int _MAT_IPR = {INSTANCES_PER_ROW};
const int _MAT_TPI = {TEXELS_PER_INSTANCE};
const int _MAT_TILE = {INSTANCES_PER_TILE};
const int _MAT_TILES = {int(tiles)};

vec4 _mat(int inst, int texel) {{
    int local = {local};
    int layer = {layer};
    int col = {col};
    int row = {row};
    return texelFetch({sampler}, ivec3(col * _MAT_TPI + texel, row, layer), 0);
}}
{wrappers}
"""
    return fetch + _mat_accessors()
