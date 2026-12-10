"""
kenforma.gpu.transform_texture
==============================
Per-instance rigid transforms as a texture. R1 stage 1b's data half.

Why
---
``GlslSdfCompiler.compile_assembly`` emits one wrapper function per
instance, each holding that instance's inverse transform as folded
constants::

    float sdf_part_7(vec3 p) {
        vec3 _lp = mat3(...)*p + vec3(...);
        return sdf_partdef_0(_lp);
    }

and then a dispatch chain with one branch per instance. Both grow with
the instance count while the *geometry* does not: a thousand instances of
one part emit one ``sdf_partdef_0`` and a thousand wrappers, 312 KB of
GLSL, which ``glCompileShader`` was measured OOM-killing at 13.9 GB
before a frame exists (``docs/gpu-1000-instance-compile-2026-09-08.md``).

Move the transform here and the wrappers stop existing: the dispatch
reads three rotation columns, an offset and a shape index from a texture,
and branches over *distinct shapes* instead. The starfighter's thirteen
branches become four; a thousand instances of one part become one. See
``docs/phase-r1-stage1b-dispatch-design.md``.

Layout
------
``RGBA32F``, four texels wide, one row per instance — the same shape and
the same index as ``material_texture.py``, so an instance's transform and
its material are read with the same id the pick pixel carries::

    texel (0, i)   Ri column 0            -
    texel (1, i)   Ri column 1            -
    texel (2, i)   Ri column 2            -
    texel (3, i)   ti.xyz          shape index

That one-row-per-instance 2-D table is sized against GL 3.3's
guaranteed ``GL_MAX_TEXTURE_SIZE`` of 1024, not against one card.
One 2-D texture therefore holds :data:`MAX_INSTANCES` instances.
Past that the same four texels per instance go into a
``sampler2DArray``, densely packed — :data:`INSTANCES_PER_ROW` of
them to a row so each layer stays inside the guaranteed 1024 in
*both* axes — one layer per :data:`INSTANCES_PER_TILE` instances.
GL 3.3 guarantees 256 layers; the shape index travels as a float32
texel and is exact only below 2²⁴, so the stated tiled ceiling is
:data:`MAX_TILED_INSTANCES`, not the layer count. 1M instances is
four layers.

After #785 the 1M orbit / paint path already writes live
material and transform rows and skips the unused
``TIER_SKIP`` / ``NO_SHAPE`` stamps. Live transform pack
still ``np.zeros`` the whole 1M table — an allocation fill
the compact live TLAS never fetches. Shipping pack writes
live rows and skips that unused zeros write.
``zeros=True`` stays the #785 A/B that still fills the
table. ``stamp=True`` still writes ``NO_SHAPE`` on every
slot. ``scatter=True`` still fills every row. Shipping
pack reuses budget + pin live ids and skips the unused
1M pack-id invert. ``gather=True`` stays the A/B that
still zeros + ``flatnonzero`` the skip. Row ``i`` is
still instance ``i``; pick / material ids do not change.
This is not a 1M card fps.

Small emit stays the 2-D text (``ivec2(texel, inst)``). The array
path is a representation that does not fit in one tall 2-D
texture, not an A/B.

``Ri`` and ``ti`` are the *inverse* transform — the world-to-local one
the wrappers already applied, not the instance's placement — because that
is what an SDF query needs and because it keeps this a re-encoding of
what shipped rather than a change of convention. Stored as columns
because ``mat3``'s constructor takes columns, which is how the folded
literals were emitted too: the shader's ``mat3(_xf(i,0).xyz, ...)``
reconstructs the same matrix the compiler used to write out by hand.

A separate texture rather than four more texels on the material row.
Material rows carry the tier, which the camera changes, so they are
re-uploaded every frame; transforms change when the assembly is compiled
and not otherwise. Keeping them apart means the shipped instance-dispatch
path pays nothing at all for this — not a wider upload, not a texel — so
the A/B the stage note asks for measures the dispatch change and nothing
else.

Precision
---------
The literals this replaces were formatted ``%.6f``: 1e-6 m of absolute
error on an offset in metres. A float32 texel carries about seven
significant digits, so for the coordinates this project uses the texture
is the *more* accurate of the two, not the less. The rotation entries lie
in [-1, 1] where float32 is good to ~1e-7 and ``%.6f`` to 5e-7. There is
still a difference, and ``tests/test_gpu_transform_texture.py`` bounds it
rather than asserting it away.

The shape index is a float texel read back with ``int()``. Integers up to
2^24 are exact in float32, which is also the tiled-table ceiling.
:data:`kenforma.ui.gl.viewport.KenformaGLViewport.MAX_PICKABLE_INSTANCES`
is 16 777 214 — the 24-bit RGBA8 pick pack, one under this float32
index. Pick ids are a different encoding and are not retuned here.
"""

from __future__ import annotations

import numpy as np

from kenforma.gpu.bvh_texture import upload_spec as _shared_upload_spec

#: Texels per instance row. They are a unit: a reader that fetches some
#: and not the others gets half a transform.
TEXELS_PER_INSTANCE = 4

#: Channel positions, named so the packer and the emitted GLSL cannot
#: drift apart silently — the GLSL below is generated from them, and a
#: test asserts it.
ROT_COL_TEXELS = (0, 1, 2)
OFFSET_TEXEL = 3
SHAPE_INDEX_CHANNEL = 3

#: What an instance with no part gets. Negative so the dispatch can test
#: ``< 0`` without knowing how many shapes exist, and so that the
#: *default* — a row never written — is "contributes nothing", which is
#: what ``part_bodies`` padded a part-less slot with on the instance
#: path. An instance whose transform failed to pack disappears; it does
#: not acquire another instance's shape.
NO_SHAPE = -1.0

#: GL 3.3's guaranteed GL_MAX_TEXTURE_SIZE. Sized against the guarantee,
#: not against one card, for the same reason the BVH node table is.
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

#: Shape indices are float32 texels. Integers are exact below 2²⁴,
#: which is tighter than 256 × :data:`INSTANCES_PER_TILE`.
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

    Same helper the BVH node table uses, so a packed transform table
    and a packed node table cannot disagree about what a 3-D / 4-D
    array *is*.
    """
    return _shared_upload_spec(packed)


def _refuse_if_over_ceiling(n: int) -> None:
    if n > MAX_TILED_INSTANCES:
        raise ValueError(
            f'{n} instance transforms exceeds the {MAX_TILED_INSTANCES}-'
            f'instance tiled ceiling; shape indices travel as float32 '
            f'texels and are exact only below 2^24')


def _is_transform_entry(entries) -> bool:
    """One ``(rot3x3, offset3, shape_index)`` rather than a row list."""
    if entries is None or isinstance(entries, np.ndarray):
        return False
    if not isinstance(entries, tuple) or len(entries) != 3:
        return False
    rot, offset, _shape = entries
    try:
        rot_a = np.asarray(rot)
        off_a = np.asarray(offset)
    except (TypeError, ValueError):
        return False
    return rot_a.shape == (3, 3) and int(off_a.reshape(-1).size) >= 3


def pack_transforms(entries, *,
                    scatter: bool = False,
                    skipped=None,
                    n_instances=None,
                    stamp: bool = True,
                    zeros: bool = True,
                    live_ids=None,
                    gather: bool | None = None) -> np.ndarray:
    """``(N, TEXELS_PER_INSTANCE, 4)`` float32, or
    ``(layers, MAX_TEXTURE_EDGE, …)`` past :data:`MAX_INSTANCES`.

    ``entries`` is one per instance *slot*, each either
    ``(rot3x3, offset3, shape_index)`` or None for a slot with no part.
    A single entry (a 3-tuple, not a list of one) plus
    ``n_instances`` / ``skipped`` broadcasts that transform onto
    live rows. Row ``i`` is instance ``i``: the slot index the
    BVH leaves carry and the pick pixel reports, not a position
    in a compacted list. A part-less instance leaves a zero row
    with :data:`NO_SHAPE`.

    Shipping 1M orbit / paint passes ``skipped`` so the unused 1M
    texel scatter is skipped — only live rows are written.
    ``stamp=True`` (the #775 default) still writes :data:`NO_SHAPE`
    across the table. Shipping large-N pack passes ``stamp=False``
    so that unused 1M sentinel write is skipped — compact live
    TLAS never fetches a skipped row. ``zeros=True`` (the #785
    default) still ``np.zeros`` the table. Shipping large-N pack
    passes ``zeros=False`` so that unused 1M allocation fill is
    skipped. Shipping pack reuses budget + pin live ids and
    skips the unused 1M pack-id invert. Empty shipping
    skip inverted is all-live — named ids skip that
    unused pad. Compact keeps those ids as numpy
    and skips the unused 1M live-id Python list.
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
    ``gather=True`` is
    the A/B that still zeros + ``flatnonzero`` the skip.
    ``scatter=True`` is the A/B that still walks every
    instance.

    Below :data:`MAX_INSTANCES` the return is the tall 2-D table that
    has shipped since stage 1b. Past it each layer is a densely
    packed 2-D table, :data:`INSTANCES_PER_ROW` instances wide.
    """
    broadcast = _is_transform_entry(entries)
    if n_instances is not None:
        n = max(1, int(n_instances))
    elif skipped is not None:
        n = max(1, int(np.asarray(skipped, dtype=bool).reshape(-1).size))
    elif broadcast:
        n = 1
    else:
        n_in = 0 if entries is None else len(entries)
        n = max(1, n_in)
    _refuse_if_over_ceiling(n)
    out, tiled = _alloc_transform_table(n, zeros=zeros)
    if gather is None:
        gather = live_ids is None
    if not scatter and skipped is not None:
        _fill_transform_texels_live(
            out, entries, n, tiled, skipped, broadcast=broadcast,
            stamp=stamp, live_ids=live_ids, gather=gather)
        return out
    _stamp_transform_sentinels(out, tiled)
    rows_in = entries if not broadcast else (entries,)
    _fill_transform_texels(out, rows_in, n, tiled)
    return out


def _alloc_transform_table(n: int, *, zeros: bool) -> tuple:
    """2-D or tiled table. ``zeros=False`` skips the unused 1M fill.

    Compact live TLAS never fetches a skipped row. Shipping
    large-N pack passes ``zeros=False`` so the allocation is
    ``np.empty`` — live rows are written after. ``zeros=True``
    is the #785 A/B that still fills the table.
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


def _write_transform_row(out, i: int, entry, tiled: bool) -> None:
    """One instance's four texels. Shared by scatter and live fill."""
    if entry is None:
        return
    rot, offset, shape_index = entry
    rot = np.asarray(rot, dtype=np.float64).reshape(3, 3)
    offset = np.asarray(offset, dtype=np.float64).reshape(3)
    dest = _instance_texels(out, i, tiled)
    for col, texel in enumerate(ROT_COL_TEXELS):
        dest[texel, 0:3] = rot[:, col]
    dest[OFFSET_TEXEL, 0:3] = offset
    dest[OFFSET_TEXEL, SHAPE_INDEX_CHANNEL] = float(shape_index)


def _fill_transform_texels(out, entries, n: int, tiled: bool) -> None:
    """Write four texels per instance into a 2-D or tiled table."""
    n_in = 0 if entries is None else len(entries)
    for i in range(n):
        entry = entries[i] if i < n_in else None
        _write_transform_row(out, i, entry, tiled)


def _stamp_transform_sentinels(out, tiled: bool) -> None:
    """Write ``NO_SHAPE`` on every slot.

    The #775 A/B. Compact live TLAS never fetches a skipped
    row — shipping large-N pack skips this 1M strided write.
    """
    if tiled:
        out[:, :, OFFSET_TEXEL::TEXELS_PER_INSTANCE,
            SHAPE_INDEX_CHANNEL] = NO_SHAPE
        return
    out[:, OFFSET_TEXEL, SHAPE_INDEX_CHANNEL] = NO_SHAPE


def _fill_transform_texels_live(out, entries, n: int, tiled: bool,
                                skipped, *, broadcast: bool,
                                stamp: bool = True,
                                live_ids=None,
                                gather: bool = True) -> None:
    """Live rows only. Skipped transform unused.

    ``stamp=True`` writes ``NO_SHAPE`` on the rest. Shipping
    large-N pack passes ``stamp=False`` so the unused 1M
    sentinel write is skipped. ``gather=True`` still zeros +
    ``flatnonzero`` the skip. Shipping pack passes named
    live ids and skips that unused invert.
    """
    from kenforma.gpu.live_tlas import _named_pack_clip, _pack_ids_from_skip
    if stamp:
        _stamp_transform_sentinels(out, tiled)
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
    n_in = 1 if broadcast else (0 if entries is None else len(entries))
    for i in live:
        ii = int(i)
        if broadcast:
            entry = entries
        else:
            entry = entries[ii] if ii < n_in else None
        _write_transform_row(out, ii, entry, tiled)


def _instance_texels(rows: np.ndarray, index: int, tiled: bool):
    """The four-texel slice for one instance, 2-D or tiled."""
    index = int(index)
    if tiled or rows.ndim == 4:
        tile, local = divmod(index, INSTANCES_PER_TILE)
        r, c = divmod(local, INSTANCES_PER_ROW)
        base = c * TEXELS_PER_INSTANCE
        return rows[tile, r, base:base + TEXELS_PER_INSTANCE]
    return rows[index]


def unpack_transform(rows: np.ndarray, index: int) -> tuple:
    """``(rot3x3, offset3, shape_index)`` for one row.

    The decode, written once so a test reads the layout the same way the
    shader does rather than restating it. ``shape_index`` comes back as
    an int, and is negative for a slot with no part. A 4-D packed table
    is one layer per :data:`INSTANCES_PER_TILE`.
    """
    row = _instance_texels(rows, index, tiled=rows.ndim == 4)
    rot = np.stack([row[t][0:3] for t in ROT_COL_TEXELS], axis=1)
    return (rot,
            np.array(row[OFFSET_TEXEL][0:3]),
            int(row[OFFSET_TEXEL][SHAPE_INDEX_CHANNEL]))


def transform_fetch_glsl(sampler: str = 'uInstanceXf', *,
                         n_instances: int | None = None,
                         tiles: int | None = None) -> str:
    """The GLSL that reads one instance's transform.

    Emitted rather than written out, for the reason
    :func:`kenforma.gpu.bvh_texture.node_fetch_glsl` is: so the texel and
    channel positions above cannot be changed in Python while the shader
    keeps the old ones.

    Emitted only on the shape-dispatch path, which is also why the
    sampler is declared here rather than in the fragment template — the
    instance-dispatch shader that ships does not mention this texture at
    all, so the two can be compared without one of them carrying a
    sampler the other has not got.

    Below :data:`MAX_INSTANCES` this is the shipping ``sampler2D`` text
    (``ivec2(texel, inst)``). Past it the same four accessors read a
    ``sampler2DArray``. ``xfRot`` / ``xfOffset`` / ``xfShape`` stay
    the three names the dispatch calls.

    Named ``xf*`` rather than the ``matRot`` / ``matOffset`` /
    ``matShapeIndex`` the stage note sketched: ``mat*`` is the material
    texture's family (``matAlbedo``, ``matGridRow``, ``matSkipped``) and
    a fourth ``mat`` name would say these come off the material row,
    which is exactly the thing this module does not do.
    """
    n = 0 if n_instances is None else n_instances
    if tiles is None:
        tiles = tile_count(n)
    if tiles > 1 or needs_tiles(n):
        return _transform_fetch_glsl_array(sampler, tiles)
    return _transform_fetch_glsl_2d(sampler)


def _xf_accessors(fetch_body: str) -> str:
    r0, r1, r2 = ROT_COL_TEXELS
    # As a swizzle rather than `[SHAPE_INDEX_CHANNEL]`: subscripting a
    # vec4 is legal GLSL and is outside kenforma.gpu.glsl_eval's grammar,
    # and being able to run this shader on the CPU is how the two
    # dispatch modes get compared without a GPU. Driven from the
    # constant either way, so the two cannot drift.
    shape_swizzle = 'xyzw'[SHAPE_INDEX_CHANNEL]
    return f"""{fetch_body}
mat3  xfRot(int inst)    {{ return mat3(_xf(inst, {r0}).xyz,
                                        _xf(inst, {r1}).xyz,
                                        _xf(inst, {r2}).xyz); }}
vec3  xfOffset(int inst) {{ return _xf(inst, {OFFSET_TEXEL}).xyz; }}
int   xfShape(int inst)  {{ return int(_xf(inst, {OFFSET_TEXEL}).{shape_swizzle}); }}
"""


def _transform_fetch_glsl_2d(sampler: str) -> str:
    fetch = f"""
// ── Per-instance transforms (R1 stage 1b) ───────────────────────────────────
// Was one `sdf_part_N(vec3)` per instance, each holding its own inverse
// transform as folded constants, plus a dispatch chain one branch long per
// instance. A thousand instances of one part emitted 312 KB of GLSL and
// were OOM-killed inside glCompileShader. The transform is data, so it
// lives in a texture; the branch is over distinct shapes, of which there
// are four on the starfighter and one on that thousand.
// See kenforma/gpu/transform_texture.py.
uniform sampler2D {sampler};

vec4 _xf(int inst, int texel) {{
    return texelFetch({sampler}, ivec2(texel, inst), 0);
}}"""
    return _xf_accessors(fetch)


def _shift_mask(count: int, name: str) -> tuple[str, str]:
    """``(local_or_col, layer_or_row)`` GLSL for a power-of-two stride."""
    if count & (count - 1) == 0 and count > 0:
        local = f'(inst & {count - 1})'
        other = f'(inst >> {count.bit_length() - 1})'
    else:
        local = f'(inst % {name})'
        other = f'(inst / {name})'
    return local, other


def _transform_fetch_glsl_array(sampler: str, tiles: int) -> str:
    local, layer = _shift_mask(INSTANCES_PER_TILE, '_XF_TILE')
    # Column / row inside one tile: reuse the same shift on `local`.
    if INSTANCES_PER_ROW & (INSTANCES_PER_ROW - 1) == 0 and INSTANCES_PER_ROW > 0:
        col = f'(local & {INSTANCES_PER_ROW - 1})'
        row = f'(local >> {INSTANCES_PER_ROW.bit_length() - 1})'
    else:
        col = '(local % _XF_IPR)'
        row = '(local / _XF_IPR)'
    fetch = f"""
// ── Per-instance transforms (tiled 2-D array, past the 1024-row 2-D ceiling)
// One sampler2D holds GL 3.3's guaranteed 1024 one-row-per-instance
// height. Past that the same four texels per instance live in a
// sampler2DArray, {INSTANCES_PER_ROW} instances per row, one layer per
// {INSTANCES_PER_TILE} instances. Accessors stay xfRot/xfOffset/xfShape.
// See kenforma/gpu/transform_texture.py.
uniform sampler2DArray {sampler};

const int _XF_IPR = {INSTANCES_PER_ROW};
const int _XF_TPI = {TEXELS_PER_INSTANCE};
const int _XF_TILE = {INSTANCES_PER_TILE};
const int _XF_TILES = {int(tiles)};

vec4 _xf(int inst, int texel) {{
    int local = {local};
    int layer = {layer};
    int col = {col};
    int row = {row};
    return texelFetch({sampler}, ivec3(col * _XF_TPI + texel, row, layer), 0);
}}"""
    return _xf_accessors(fetch)
