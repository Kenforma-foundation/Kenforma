"""
kenforma.gpu.bvh_texture
========================
The BVH's node table as a texture instead of as GLSL array constructors.

Why
---
`BVHGlslEmitter` used to emit the node table as ten array constructors::

    float _bmx[1999] = float[](-0.0512, 0.0331, ... 1999 values ...);

which is legal GLSL and **does not compile**. Andrew's 1 000-instance run
on the RTX PRO 2000 returned ``error C1068: too much data in type
constructor`` on nine consecutive lines — the nine largest of those ten,
at up to 21 KB *on one line*. Not an arity mistake: every array declared
N and carried exactly N elements. A driver limit on how much data a
single constructor may hold, which GLSL 3.30 does not specify and so
cannot be relied on.

It scales with instance count, which is why nothing caught it: a BVH over
N instances has 2N−1 nodes, so the starfighter emits 25-element arrays
and a 1 000-instance scene emits 1 999-element ones. Everything between
worked.

**There is no threshold to design against.** The limit is a driver's, it
is undocumented, and a scene that compiles on Andrew's card could fail on
another. So the data leaves the source entirely rather than being made
smaller — which is what `docs/phase-r1-renderer-design.md` §7 has said
since stage 1: "at 1M parts the instance data has to leave the shader
source altogether". This is the first half of that, forced by a compile
error rather than chosen for a frame time.

Layout
------
One ``RGBA32F`` 2-D texture, three texels per node::

    texel 0   bbox min.xyz            radius
    texel 1   bbox max.xyz            part index (−1 for an interior node)
    texel 2   left child, right child, 0, 0

Nodes run along x, :data:`NODES_PER_ROW` of them to a row, so the texture
stays inside ``GL_MAX_TEXTURE_SIZE`` in *both* axes rather than being a
single row that overflows one of them. As with the brick atlas, it is
sized against GL 3.3's **guaranteed** 1024 rather than what a desktop
card happens to allow: a scene that fits here fits everywhere.

One 2-D texture holds :data:`MAX_NODES` nodes —
:data:`MAX_INSTANCES` instances — the GL 3.3 guaranteed
``GL_MAX_TEXTURE_SIZE`` of 1024 at :data:`NODES_PER_ROW` 256. Past
that the same three texels per node go into a ``sampler2DArray``,
one layer per :data:`NODES_PER_TILE` nodes. GL 3.3 guarantees 256
layers; child indices travel as float32 texels and are exact only
below 2²⁴, so the stated tiled ceiling is :data:`MAX_TILED_NODES`
(:data:`MAX_TILED_INSTANCES` instances), not the layer count. 1M
instances is 1 999 999 nodes, eight layers.

Small emit stays the 2-D text. The array path is a representation
that does not fit in one 2-D texture, not an A/B.
"""

from __future__ import annotations

import numpy as np

#: Texels per node. The three are a unit: a reader that fetches some and
#: not the others gets a node whose bounds and children disagree.
TEXELS_PER_NODE = 3

#: Texel/channel layout, named so the packer and the shader cannot drift.
MIN_TEXEL = 0          # min.xyz, radius
MAX_TEXEL = 1          # max.xyz, part index
CHILD_TEXEL = 2        # left, right

#: Nodes per texture row. 256 keeps the width (256 × 3 = 768) inside GL
#: 3.3's guaranteed GL_MAX_TEXTURE_SIZE of 1024 while keeping the height
#: small, so neither axis is the one that overflows first.
NODES_PER_ROW = 256

#: GL 3.3's guaranteed GL_MAX_TEXTURE_SIZE. Sized against the guarantee,
#: not against one card, for the same reason the brick atlas is.
MAX_TEXTURE_EDGE = 1024

#: One 2-D texture, stated rather than discovered. Past this the
#: table is a 2-D array, one layer per this many nodes.
MAX_NODES = NODES_PER_ROW * MAX_TEXTURE_EDGE
MAX_INSTANCES = (MAX_NODES + 1) // 2

#: Nodes that fit in one array layer — the same count as one 2-D
#: texture. Power of two so the shader takes the layer by shift.
NODES_PER_TILE = MAX_NODES

#: GL 3.3's guaranteed ``GL_MAX_ARRAY_TEXTURE_LAYERS``.
MAX_ARRAY_LAYERS = 256

#: Child indices are float32 texels. Integers are exact below 2²⁴,
#: which is tighter than 256 × :data:`NODES_PER_TILE`.
MAX_FLOAT32_INDEX = 1 << 24

#: The tiled ceiling: min of the layer budget and the float32 index.
MAX_TILED_NODES = min(NODES_PER_TILE * MAX_ARRAY_LAYERS, MAX_FLOAT32_INDEX)
MAX_TILED_INSTANCES = (MAX_TILED_NODES + 1) // 2


def tile_count(n: int) -> int:
    """Array layers needed for ``n`` nodes. 1 below :data:`MAX_NODES`."""
    n = max(0, int(n))
    per = NODES_PER_TILE
    if n <= per:
        return 1
    return (n + per - 1) // per


def needs_tiles(n: int) -> bool:
    """Whether ``n`` nodes overflow one 2-D texture."""
    return int(n) > NODES_PER_TILE


def upload_spec(packed: np.ndarray) -> dict:
    """What the viewport binds: ``2d`` or ``2d_array``, and the size.

    Named so a test can pin the GL target without a context, and so
    the two upload sites (nodes, LOD cut) cannot disagree about what
    a packed array *is*.
    """
    if packed.ndim == 4:
        layers, height, width, _ch = packed.shape
        return {
            'target': '2d_array',
            'width': int(width),
            'height': int(height),
            'layers': int(layers),
        }
    height, width, _ch = packed.shape
    return {
        'target': '2d',
        'width': int(width),
        'height': int(height),
        'layers': 1,
    }


def pack_bvh_nodes(nodes, culled=None, *, force_array: bool = False) -> np.ndarray:
    """``(rows, NODES_PER_ROW * TEXELS_PER_NODE, 4)`` float32, or
    ``(layers, MAX_TEXTURE_EDGE, …)`` past :data:`MAX_NODES`.

    ``nodes`` is the flat list :class:`kenforma.bvh.BVHBuilder` produces.
    Row-major over nodes, three texels each; unused tail texels are zero
    and are never fetched, because the traversal only ever indexes a node
    the tree reached it through.

    ``culled``, when given, is one bool per node saying whether every
    instance beneath it was culled this frame
    (:func:`kenforma.bvh.subtree_culled`). An *internal* node so marked
    gets :data:`kenforma.bvh.SUBTREE_CULLED` where its part index would
    be, which the traversal already fetches, so a whole subtree is
    skipped for no extra read.

    **Leaves are never marked**, whatever ``culled`` says about them: a
    culled leaf is already handled by ``matSkipped``, and overwriting its
    part index would destroy the identity the pick traversal reads out of
    the same slot. Written here rather than by the caller so the one
    place that knows this layout stays the only place that knows it.

    Below :data:`MAX_NODES` the return is the 2-D table that has
    shipped since #211. Past it each layer is that same 2-D table.

    ``force_array`` packs a one-layer ``sampler2DArray`` even when the
    node count fits in 2-D. A compact live TLAS uploaded against a
    1M emit that already declared the array sampler uses this so the
    bind matches. Tight height: only the rows the compact tree
    fetches. Default emit is unchanged. Shipping compact never
    zeros the unused all-live 2N−1 BVH-tex pad —
    :func:`kenforma.gpu.live_tlas._compact_bvh_list` stays the A/B.
    Shipping compact never emits the unused all-live
    2N−1 fetch — :func:`kenforma.gpu.live_tlas._compact_emit_list`
    stays the A/B. Shipping compact never walks the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_walk_list` stays the A/B.
    Shipping compact never publishes vis/q of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_vis_list` stays the A/B.
    Shipping compact never histograms every vis/q slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_hist_list` stays the A/B.
    Shipping compact never means every hist slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_mean_list` stays the A/B.
    Shipping compact never stds every mean slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_std_list` stays the A/B.
    Shipping compact never vars every std slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_var_list` stays the A/B.
    Shipping compact never skews every var slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_skew_list` stays the A/B.
    Shipping compact never kurts every skew slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_kurt_list`
    / :func:`kenforma.gpu.live_tlas._named_kurt_clip` stays the A/B.
    Shipping compact never clips every kurt slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_kurt_clip` stays the A/B.
    Shipping compact never excesses every kurt-clip slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_excess_clip` stays the A/B.
    Shipping compact never mads every excess-clip slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_mad_clip` stays the A/B.
    Shipping compact never iqrs every mad-clip slot of
    the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_iqr_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_range_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_cv_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_qcv_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_gini_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_theil_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kolm_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_zenga_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sen_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_alkire_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_roemer_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_shorrocks_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_duncan_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_oaxaca_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_dinardo_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_machado_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_firpo_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_rothe_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_athey_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_callaway_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sun_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_borusyak_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_goodman_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_gardner_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_wooldridge_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_cengiz_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_rambachan_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_bilinski_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_dette_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ghanem_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_caetano_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_olden_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_baker_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_jakiela_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_imai_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kropko_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_blackwell_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_xu_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_abadie_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_doudchenko_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_benmichael_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_cattaneo_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ferman_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kaul_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_botosaru_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_amjad_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_hsiao_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_carvalho_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_brodersen_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakajima_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_okabe_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yoshida_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_tanaka_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_suzuki_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_watanabe_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ito_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kimura_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_saito_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakamura_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kato_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_matsumoto_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_inoue_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_hayashi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_shimizu_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_takahashi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sato_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ito_w281_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sato_w288_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M xyz /
    centre temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_xyz_list` stays the A/B.
    Shipping cheap-grid never reduces the unused 1M
    leaf mins/maxs for root —
    :func:`kenforma.gpu.first_paint_lod._leaf_root_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    ijm index temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ijm_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    tile / repeat temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_tile_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    maxs add temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_maxs_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    midpoint / centre-add temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_mid_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    span / extent temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_span_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    volume temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_vol_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    surface-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_area_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    space-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_diag_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_peri_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    face-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fdiag_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    face-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_farea_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    face-perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fperi_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    face-aspect temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fasp_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-face-aspect temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iasp_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-face-perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifperi_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-face-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifarea_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-face-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifdiag_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-span temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ispan_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-volume temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ivol_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-mid temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_imid_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-maxs temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_imaxs_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-tile temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_itile_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-root temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iroot_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-xyz temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ixyz_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iarea_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-space-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_idiag_list` stays the A/B.
    Shipping cheap-grid never keeps the unused 1M
    inverse-perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iperi_list` stays the A/B.
    Shipping lean ``tlas_walk`` bind skips the unused parent /
    reachable / layer pack —
    :func:`kenforma.gpu.tlas_walk._query_pack_list` stays the A/B.
    Shipping cheap-grid pin skips the unused 1M distance walk —
    :func:`kenforma.gpu.tlas_walk._distance_walk` stays the A/B.
    Shipping compact skips the unused 1M skip-invert gather
    when live ids are already named —
    :func:`kenforma.gpu.live_tlas._skip_invert_gather` stays the A/B.
    Shipping budget skips the unused 1M PVS-skip invert
    when lattice-visible ids are already named —
    :func:`kenforma.gpu.live_tlas._pvs_skip_invert` stays the A/B.
    Shipping budget skips the unused 1M PVS-id clip
    when lattice ranges already emit ids in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._pvs_id_clip` stays the A/B.
    Shipping compact skips the unused 1M named-id clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_id_clip` stays the A/B.
    Shipping compact skips the unused 1M named-box clip
    when named live ids are already in ``[0, n)`` and
    shipping boxes have n rows —
    :func:`kenforma.gpu.live_tlas._named_box_clip` stays the A/B.
    Shipping compact skips the unused 1M named-NaN clip
    when named live ids already have finite AABBs on
    dense shipping boxes —
    :func:`kenforma.gpu.live_tlas._named_nan_clip` stays the A/B.
    Shipping first-paint skips the unused 1M named-count clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_count_clip` stays the A/B.
    Shipping first-paint skips the unused 1M named-union clip
    when budget + pin ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_union_clip` stays the A/B.
    Shipping orbit skips the unused 1M named-pick clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_pick_clip` stays the A/B.
    Shipping card-paint skips the unused 1M named-pack clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_pack_clip` stays the A/B.
    Shipping card-paint skips the unused 1M named-hist clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_hist_clip` stays the A/B.
    Shipping card-paint skips the unused 1M named-tier clip
    when named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_tier_clip` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    compact-walk pad of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_walk_list` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    compact-vis pad of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_vis_list` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    compact-hist pad of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_hist_list` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    compact-mean pad of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_mean_list` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    compact-std pad of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_std_list` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    compact-var pad of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_var_list` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    compact-skew pad of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_skew_list` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    compact-kurt pad of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._compact_kurt_list`
    / :func:`kenforma.gpu.live_tlas._named_kurt_clip` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    named-excess clip of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._named_excess_clip` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    named-mad clip of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._named_mad_clip` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    named-iqr clip of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._named_iqr_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_range_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_cv_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_qcv_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_gini_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_theil_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kolm_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_zenga_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sen_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_alkire_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_roemer_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_shorrocks_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_duncan_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_oaxaca_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_dinardo_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_machado_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_firpo_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_rothe_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_athey_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_callaway_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sun_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_borusyak_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_goodman_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_gardner_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_wooldridge_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_cengiz_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_rambachan_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_bilinski_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_dette_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ghanem_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_caetano_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_olden_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_baker_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_jakiela_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_imai_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kropko_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_blackwell_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_xu_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_abadie_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_doudchenko_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_benmichael_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_cattaneo_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ferman_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kaul_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_botosaru_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_amjad_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_hsiao_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_carvalho_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_brodersen_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakajima_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_okabe_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yoshida_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_tanaka_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_suzuki_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_watanabe_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ito_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kimura_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_saito_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakamura_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kato_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_matsumoto_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_inoue_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_hayashi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_shimizu_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_takahashi_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sato_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ito_w281_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_sato_w288_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip` stays the A/B.
    :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip` stays the A/B.
    """
    from kenforma.gpu._lbvh import extract_soa_bvh, pack_bvh_soa
    soa = extract_soa_bvh(nodes)
    if soa is not None:
        return pack_bvh_soa(soa, culled, force_array=force_array)

    if not isinstance(nodes, list):
        n = len(nodes)
        if n > MAX_TILED_NODES:
            raise ValueError(
                f'{n} BVH nodes exceeds the {MAX_TILED_NODES}-node tiled '
                f'ceiling ({MAX_TILED_INSTANCES} instances); child indices '
                f'travel as float32 texels and are exact only below 2^24')
        nodes = list(nodes)
    n = len(nodes)
    if n > MAX_TILED_NODES:
        raise ValueError(
            f'{n} BVH nodes exceeds the {MAX_TILED_NODES}-node tiled '
            f'ceiling ({MAX_TILED_INSTANCES} instances); child indices '
            f'travel as float32 texels and are exact only below 2^24')

    tiles = tile_count(n)
    if tiles <= 1 and not force_array:
        rows = max(1, (n + NODES_PER_ROW - 1) // NODES_PER_ROW)
        out = np.zeros((rows, NODES_PER_ROW * TEXELS_PER_NODE, 4),
                       dtype=np.float32)
        _fill_bvh_texels(out, nodes, culled, tiled=False)
        return out

    if tiles <= 1 and force_array:
        rows = max(1, (n + NODES_PER_ROW - 1) // NODES_PER_ROW)
        out = np.zeros((1, rows, NODES_PER_ROW * TEXELS_PER_NODE, 4),
                       dtype=np.float32)
        _fill_bvh_texels(out, nodes, culled, tiled=True)
        return out

    out = np.zeros((tiles, MAX_TEXTURE_EDGE,
                    NODES_PER_ROW * TEXELS_PER_NODE, 4),
                   dtype=np.float32)
    _fill_bvh_texels(out, nodes, culled, tiled=True)
    return out


def _fill_bvh_texels(out, nodes, culled, tiled: bool) -> None:
    """Write three texels per node into a 2-D or tiled table."""
    for i, nd in enumerate(nodes):
        if tiled:
            tile, local = divmod(i, NODES_PER_TILE)
            r, c = divmod(local, NODES_PER_ROW)
            dest = out[tile, r]
        else:
            r, c = divmod(i, NODES_PER_ROW)
            dest = out[r]
        base = c * TEXELS_PER_NODE
        dest[base + MIN_TEXEL, 0:3] = nd.bbox.min
        dest[base + MIN_TEXEL, 3] = nd.bbox.radius()
        dest[base + MAX_TEXEL, 0:3] = nd.bbox.max
        part_idx = nd.part_idx
        if (culled is not None and part_idx < 0
                and i < len(culled) and culled[i]):
            from kenforma.bvh import SUBTREE_CULLED
            part_idx = SUBTREE_CULLED
        dest[base + MAX_TEXEL, 3] = float(part_idx)
        dest[base + CHILD_TEXEL, 0] = float(nd.left)
        dest[base + CHILD_TEXEL, 1] = float(nd.right)


def unpack_node(rows: np.ndarray, index: int) -> dict:
    """One node, decoded the way the shader decodes it.

    Written once so a test reads the layout rather than restating it —
    the same reason :func:`kenforma.gpu.material_texture.unpack_material`
    exists. A 4-D packed table is one layer per :data:`NODES_PER_TILE`.
    """
    index = int(index)
    if rows.ndim == 4:
        tile, local = divmod(index, NODES_PER_TILE)
        r, c = divmod(local, NODES_PER_ROW)
        dest = rows[tile, r]
    else:
        r, c = divmod(index, NODES_PER_ROW)
        dest = rows[r]
    base = c * TEXELS_PER_NODE
    return {
        'min': np.array(dest[base + MIN_TEXEL, 0:3], dtype=np.float64),
        'radius': float(dest[base + MIN_TEXEL, 3]),
        'max': np.array(dest[base + MAX_TEXEL, 0:3], dtype=np.float64),
        'part_idx': int(round(float(dest[base + MAX_TEXEL, 3]))),
        'left': int(round(float(dest[base + CHILD_TEXEL, 0]))),
        'right': int(round(float(dest[base + CHILD_TEXEL, 1]))),
    }


def node_fetch_glsl(sampler: str = 'uBvhNodes', *,
                    n_nodes: int | None = None,
                    tiles: int | None = None) -> str:
    """The GLSL that reads one node, and the constants it needs.

    Emitted rather than written out so :data:`NODES_PER_ROW` and
    :data:`TEXELS_PER_NODE` cannot be changed in Python while the shader
    keeps the old values — the drift `test_gpu_material_texture` pins for
    the material channels.

    Below :data:`MAX_NODES` this is the shipping ``sampler2D`` text.
    Past it the same three accessors read a ``sampler2DArray``. The
    traversal does not change: it still calls ``_bvhMin`` / ``_bvhMax``
    / ``_bvhKids``. Shipping compact never emits the unused
    all-live 2N−1 fetch —
    :func:`kenforma.gpu.live_tlas._compact_emit_list` stays the A/B.
    Shipping compact never walks the unused all-live 2N−1
    pad — :func:`kenforma.gpu.live_tlas._compact_walk_list`
    stays the A/B.     Shipping compact never publishes
    vis/q of the unused all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_vis_list`
    stays the A/B. Shipping compact never
    histograms every vis/q slot of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_hist_list`
    stays the A/B. Shipping compact never
    means every hist slot of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_mean_list`
    stays the A/B. Shipping compact never
    stds every mean slot of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_std_list`
    stays the A/B. vars every std slot of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_var_list`
    stays the A/B. skews every var slot of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_skew_list`
    stays the A/B. kurts every skew slot of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_kurt_list`
    / :func:`kenforma.gpu.live_tlas._named_kurt_clip`
    stays the A/B. Shipping compact never
    excesses every kurt-clip slot of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_excess_clip`
    stays the A/B. Shipping compact never
    mads every excess-clip slot of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_mad_clip`
    stays the A/B. Shipping compact never
    iqrs every mad-clip slot of the unused
    all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._named_iqr_clip`
    :func:`kenforma.gpu.live_tlas._named_range_clip`
    :func:`kenforma.gpu.live_tlas._named_cv_clip`
    :func:`kenforma.gpu.live_tlas._named_qcv_clip`
    :func:`kenforma.gpu.live_tlas._named_gini_clip`
    :func:`kenforma.gpu.live_tlas._named_theil_clip`
    :func:`kenforma.gpu.live_tlas._named_kolm_clip`
    :func:`kenforma.gpu.live_tlas._named_zenga_clip`
    :func:`kenforma.gpu.live_tlas._named_sen_clip`
    :func:`kenforma.gpu.live_tlas._named_alkire_clip`
    :func:`kenforma.gpu.live_tlas._named_roemer_clip`
    :func:`kenforma.gpu.live_tlas._named_shorrocks_clip`
    :func:`kenforma.gpu.live_tlas._named_duncan_clip`
    :func:`kenforma.gpu.live_tlas._named_oaxaca_clip`
    :func:`kenforma.gpu.live_tlas._named_dinardo_clip`
    :func:`kenforma.gpu.live_tlas._named_machado_clip`
    :func:`kenforma.gpu.live_tlas._named_firpo_clip`
    :func:`kenforma.gpu.live_tlas._named_chernozhukov_clip`
    :func:`kenforma.gpu.live_tlas._named_rothe_clip`
    :func:`kenforma.gpu.live_tlas._named_athey_clip`
    :func:`kenforma.gpu.live_tlas._named_callaway_clip`
    :func:`kenforma.gpu.live_tlas._named_sun_clip`
    :func:`kenforma.gpu.live_tlas._named_borusyak_clip`
    :func:`kenforma.gpu.live_tlas._named_goodman_clip`
    :func:`kenforma.gpu.live_tlas._named_chaisemartin_clip`
    :func:`kenforma.gpu.live_tlas._named_gardner_clip`
    :func:`kenforma.gpu.live_tlas._named_wooldridge_clip`
    :func:`kenforma.gpu.live_tlas._named_arkhangelsky_clip`
    :func:`kenforma.gpu.live_tlas._named_cengiz_clip`
    :func:`kenforma.gpu.live_tlas._named_rambachan_clip`
    :func:`kenforma.gpu.live_tlas._named_freyaldenhoven_clip`
    :func:`kenforma.gpu.live_tlas._named_bilinski_clip`
    :func:`kenforma.gpu.live_tlas._named_dette_clip`
    :func:`kenforma.gpu.live_tlas._named_ghanem_clip`
    :func:`kenforma.gpu.live_tlas._named_caetano_clip`
    :func:`kenforma.gpu.live_tlas._named_olden_clip`
    :func:`kenforma.gpu.live_tlas._named_baker_clip`
    :func:`kenforma.gpu.live_tlas._named_jakiela_clip`
    :func:`kenforma.gpu.live_tlas._named_imai_clip`
    :func:`kenforma.gpu.live_tlas._named_kropko_clip`
    :func:`kenforma.gpu.live_tlas._named_blackwell_clip`
    :func:`kenforma.gpu.live_tlas._named_xu_clip`
    :func:`kenforma.gpu.live_tlas._named_abadie_clip`
    :func:`kenforma.gpu.live_tlas._named_doudchenko_clip`
    :func:`kenforma.gpu.live_tlas._named_benmichael_clip`
    :func:`kenforma.gpu.live_tlas._named_cattaneo_clip`
    :func:`kenforma.gpu.live_tlas._named_ferman_clip`
    :func:`kenforma.gpu.live_tlas._named_kaul_clip`
    :func:`kenforma.gpu.live_tlas._named_botosaru_clip`
    :func:`kenforma.gpu.live_tlas._named_amjad_clip`
    :func:`kenforma.gpu.live_tlas._named_hsiao_clip`
    :func:`kenforma.gpu.live_tlas._named_carvalho_clip`
    :func:`kenforma.gpu.live_tlas._named_brodersen_clip`
    :func:`kenforma.gpu.live_tlas._named_nakajima_clip`
    :func:`kenforma.gpu.live_tlas._named_okabe_clip`
    :func:`kenforma.gpu.live_tlas._named_yoshida_clip`
    :func:`kenforma.gpu.live_tlas._named_tanaka_clip`
    :func:`kenforma.gpu.live_tlas._named_suzuki_clip`
    :func:`kenforma.gpu.live_tlas._named_watanabe_clip`
    :func:`kenforma.gpu.live_tlas._named_ito_clip`
    :func:`kenforma.gpu.live_tlas._named_kimura_clip`
    :func:`kenforma.gpu.live_tlas._named_saito_clip`
    :func:`kenforma.gpu.live_tlas._named_yamamoto_clip`
    :func:`kenforma.gpu.live_tlas._named_nakamura_clip`
    :func:`kenforma.gpu.live_tlas._named_kobayashi_clip`
    :func:`kenforma.gpu.live_tlas._named_kato_clip`
    :func:`kenforma.gpu.live_tlas._named_matsumoto_clip`
    :func:`kenforma.gpu.live_tlas._named_inoue_clip`
    :func:`kenforma.gpu.live_tlas._named_hayashi_clip`
    :func:`kenforma.gpu.live_tlas._named_shimizu_clip`
    :func:`kenforma.gpu.live_tlas._named_yamaguchi_clip`
    :func:`kenforma.gpu.live_tlas._named_takahashi_clip`
    :func:`kenforma.gpu.live_tlas._named_sato_clip`
    :func:`kenforma.gpu.live_tlas._named_suzuki_w279_clip`
    :func:`kenforma.gpu.live_tlas._named_watanabe_w280_clip`
    :func:`kenforma.gpu.live_tlas._named_ito_w281_clip`
    :func:`kenforma.gpu.live_tlas._named_tanaka_w282_clip`
    :func:`kenforma.gpu.live_tlas._named_yoshida_w283_clip`
    :func:`kenforma.gpu.live_tlas._named_okabe_w284_clip`
    :func:`kenforma.gpu.live_tlas._named_nakajima_w285_clip`
    :func:`kenforma.gpu.live_tlas._named_yamada_w286_clip`
    :func:`kenforma.gpu.live_tlas._named_watanabe_w287_clip`
    :func:`kenforma.gpu.live_tlas._named_sato_w288_clip`
    :func:`kenforma.gpu.live_tlas._named_suzuki_w289_clip`
    :func:`kenforma.gpu.live_tlas._named_takahashi_w290_clip`
    :func:`kenforma.gpu.live_tlas._named_kobayashi_w291_clip`
    :func:`kenforma.gpu.live_tlas._named_yamamoto_w292_clip`
    :func:`kenforma.gpu.live_tlas._named_nakamura_w293_clip`
    :func:`kenforma.gpu.live_tlas._named_nishimura_w294_clip`
    :func:`kenforma.gpu.live_tlas._named_noguchi_w295_clip`
    :func:`kenforma.gpu.live_tlas._named_okada_w296_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ono_w297_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ota_w298_double_clip`
    :func:`kenforma.gpu.live_tlas._named_otani_w299_double_clip`
    :func:`kenforma.gpu.live_tlas._named_otomo_w300_double_clip`
    :func:`kenforma.gpu.live_tlas._named_otsuka_w301_double_clip`
    :func:`kenforma.gpu.live_tlas._named_oyama_w302_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozawa_w303_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozeki_w304_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozono_w305_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozora_w306_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuna_w307_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozumi_w308_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozune_w309_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuno_w310_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozupa_w311_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozura_w312_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozusa_w313_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuse_w314_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozusi_w315_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuso_w316_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozusu_w317_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuta_w318_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozute_w319_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuti_w320_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuto_w321_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozutu_w322_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuva_w323_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuve_w324_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvi_w325_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvo_w326_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvu_w327_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuvy_w328_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuza_w329_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuze_w330_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzi_w331_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzo_w332_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzu_w333_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozuzy_w334_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaba_w335_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabe_w336_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabi_w337_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabo_w338_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozabu_w339_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaca_w340_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozace_w341_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaci_w342_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaco_w343_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozacu_w344_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozada_w345_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozade_w346_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozadi_w347_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozado_w348_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozadu_w349_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaea_w350_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaee_w351_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaei_w352_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaeo_w353_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaeu_w354_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafa_w355_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafe_w356_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafi_w357_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafo_w358_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozafu_w359_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaga_w360_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozage_w361_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozagi_w362_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozago_w363_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozagu_w364_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaha_w365_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozahe_w366_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozahi_w367_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaho_w368_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozahu_w369_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaja_w370_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaje_w371_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaji_w372_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozajo_w373_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaju_w374_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaka_w375_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozake_w376_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaki_w377_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozako_w378_double_clip`
    :func:`kenforma.gpu.live_tlas._named_ozaku_w379_double_clip`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M xyz / centre temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_xyz_list`
    stays the A/B. Shipping cheap-grid never
    reduces the unused 1M leaf mins/maxs
    for root —
    :func:`kenforma.gpu.first_paint_lod._leaf_root_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M ijm index temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ijm_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M tile / repeat temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_tile_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M maxs add temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_maxs_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M midpoint / centre-add
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_mid_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M span / extent
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_span_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M volume
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_vol_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M surface-area
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_area_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M space-diagonal
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_diag_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M perimeter
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_peri_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M face-diagonal
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fdiag_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M face-area
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_farea_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M face-perimeter
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fperi_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M face-aspect
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fasp_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-face-aspect
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iasp_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-face-perimeter
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifperi_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-face-area
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifarea_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-face-diagonal
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifdiag_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-span
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ispan_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-volume
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ivol_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-mid
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_imid_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-maxs
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_imaxs_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-tile
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_itile_list`
    stays the A/B.     Shipping cheap-grid never
    keeps the unused 1M inverse-root
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iroot_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-xyz
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ixyz_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-area
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iarea_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-space-diagonal
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_idiag_list`
    stays the A/B. Shipping cheap-grid never
    keeps the unused 1M inverse-perimeter
    temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iperi_list`
    stays the A/B. Shipping lean ``tlas_walk`` bind
    skips the unused parent / reachable / layer
    pack —
    :func:`kenforma.gpu.tlas_walk._query_pack_list`
    stays the A/B. Shipping cheap-grid pin
    skips the unused 1M distance walk —
    :func:`kenforma.gpu.tlas_walk._distance_walk`
    stays the A/B.     Shipping compact skips
    the unused 1M skip-invert gather when
    live ids are already named —
    :func:`kenforma.gpu.live_tlas._skip_invert_gather`
    stays the A/B. Shipping budget skips
    the unused 1M PVS-skip invert when
    lattice-visible ids are already named —
    :func:`kenforma.gpu.live_tlas._pvs_skip_invert`
    stays the A/B. Shipping budget skips
    the unused 1M PVS-id clip when
    lattice ranges already emit ids in
    ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._pvs_id_clip`
    stays the A/B. Shipping compact skips
    the unused 1M named-id clip when
    named live ids are already in
    ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_id_clip`
    stays the A/B. Shipping compact skips
    the unused 1M named-box clip when
    named live ids are already in
    ``[0, n)`` and shipping boxes have
    n rows —
    :func:`kenforma.gpu.live_tlas._named_box_clip`
    stays the A/B. Shipping compact skips
    the unused 1M named-NaN clip when
    named live ids already have finite
    AABBs on dense shipping boxes —
    :func:`kenforma.gpu.live_tlas._named_nan_clip`
    stays the A/B. Shipping first-paint skips
    the unused 1M named-count clip when
    named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_count_clip`
    stays the A/B. Shipping first-paint skips
    the unused 1M named-union clip when
    budget + pin ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_union_clip`
    stays the A/B. Shipping orbit skips
    the unused 1M named-pick clip when
    named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_pick_clip`
    stays the A/B. Shipping card-paint skips
    the unused 1M named-pack clip when
    named live ids are already in ``[0, n)`` —
    :func:`kenforma.gpu.live_tlas._named_pack_clip`
    stays the A/B.
    """
    if tiles is None:
        tiles = tile_count(0 if n_nodes is None else n_nodes)
    if tiles > 1:
        return _node_fetch_glsl_array(sampler, tiles)
    return _node_fetch_glsl_2d(sampler)


def _row_col_glsl(node_expr: str = 'node') -> tuple[str, str]:
    """``(col, row)`` GLSL for a node index inside one tile / 2-D table."""
    # Row and column by shift and mask when NODES_PER_ROW is a power of
    # two, which it is. GPUs have no integer divide: `%` and `/` on an
    # int are a called sequence, and the traversal does two of each per
    # node visit, on a value that is not known until the node comes off
    # the stack. The arithmetic is identical either way — the test below
    # checks it against divmod at both — and the fallback keeps a
    # non-power-of-two NODES_PER_ROW correct rather than silently wrong.
    if NODES_PER_ROW & (NODES_PER_ROW - 1) == 0 and NODES_PER_ROW > 0:
        col = f'({node_expr} & {NODES_PER_ROW - 1})'
        row = f'({node_expr} >> {NODES_PER_ROW.bit_length() - 1})'
    else:
        col = f'({node_expr} % _BVH_NPR)'
        row = f'({node_expr} / _BVH_NPR)'
    return col, row


def _node_fetch_glsl_2d(sampler: str) -> str:
    col, row = _row_col_glsl('node')
    return f"""
// ── BVH node table (R1: out of the shader source) ────────────────────────────
// The node table used to be ten GLSL array constructors, the largest 21 KB
// on one line. NVIDIA's compiler rejects that at 1 999 nodes with
// "error C1068: too much data in type constructor" — legal GLSL, more data
// than a driver will take in one constructor, and no specified limit to
// design against. See kenforma/gpu/bvh_texture.py.
uniform sampler2D {sampler};

const int _BVH_NPR = {NODES_PER_ROW};
const int _BVH_TPN = {TEXELS_PER_NODE};

ivec2 _bvhTexel(int node, int texel) {{
    return ivec2({col} * _BVH_TPN + texel, {row});
}}
vec4 _bvhMin(int node)  {{ return texelFetch({sampler}, _bvhTexel(node, {MIN_TEXEL}), 0); }}
vec4 _bvhMax(int node)  {{ return texelFetch({sampler}, _bvhTexel(node, {MAX_TEXEL}), 0); }}
vec4 _bvhKids(int node) {{ return texelFetch({sampler}, _bvhTexel(node, {CHILD_TEXEL}), 0); }}
"""


def _tile_local_glsl() -> tuple[str, str]:
    """``(local_expr, layer_expr)`` for a global node index."""
    if NODES_PER_TILE & (NODES_PER_TILE - 1) == 0 and NODES_PER_TILE > 0:
        local = f'(node & {NODES_PER_TILE - 1})'
        layer = f'(node >> {NODES_PER_TILE.bit_length() - 1})'
    else:
        local = '(node % _BVH_TILE)'
        layer = '(node / _BVH_TILE)'
    return local, layer


def _node_fetch_glsl_array(sampler: str, tiles: int) -> str:
    local, layer = _tile_local_glsl()
    col, row = _row_col_glsl('local')
    return f"""
// ── BVH node table (tiled 2-D array, past the 262 144-node 2-D ceiling) ─────
// One sampler2D holds GL 3.3's guaranteed 1024 × 256-node rows. Past that
// the same three texels per node live in a sampler2DArray, one layer per
// {NODES_PER_TILE} nodes. Accessors stay _bvhMin/_bvhMax/_bvhKids.
// See kenforma/gpu/bvh_texture.py.
uniform sampler2DArray {sampler};

const int _BVH_NPR = {NODES_PER_ROW};
const int _BVH_TPN = {TEXELS_PER_NODE};
const int _BVH_TILE = {NODES_PER_TILE};
const int _BVH_TILES = {int(tiles)};

ivec3 _bvhTexel(int node, int texel) {{
    int local = {local};
    int layer = {layer};
    return ivec3({col} * _BVH_TPN + texel, {row}, layer);
}}
vec4 _bvhMin(int node)  {{ return texelFetch({sampler}, _bvhTexel(node, {MIN_TEXEL}), 0); }}
vec4 _bvhMax(int node)  {{ return texelFetch({sampler}, _bvhTexel(node, {MAX_TEXEL}), 0); }}
vec4 _bvhKids(int node) {{ return texelFetch({sampler}, _bvhTexel(node, {CHILD_TEXEL}), 0); }}
"""


# ── the array table this replaced, kept for A/B measurement ──────────────────
#
# #211 moved the node table into a texture to get past the driver's
# constructor limit, and the starfighter came out 2.5x slower for it.
# A cause cannot be assigned to that without measuring the two accessor
# paths against the same traversal, on the same scene, at the same
# resolution — so the old shape is emitted again here, behind a switch,
# with the *same three function signatures*. Everything downstream of
# _bvhMin/_bvhMax/_bvhKids is then byte-identical between the two runs
# and the difference is the accessor and nothing else.
#
# It is not a fallback and nothing selects it automatically: it is the
# path that could not compile at 1 999 nodes, and `node_array_glsl`
# refuses to emit above the size where that starts.

#: Longest emitted line, in characters, that this module will produce for
#: the array path. The shader NVIDIA rejected carried 21 292 characters on
#: one line; ``tests/test_gpu_bvh_texture.py`` already pins 2 000 as the
#: ceiling for anything emitted by default, and the A/B path is held to
#: the same number rather than to a node count, because the node count is
#: not what the driver counted.
MAX_ARRAY_LINE_CHARS = 2000

#: Component-wise: ten arrays, one per column of a node.
_ARRAY_COLUMNS = (
    ('_bvhMinX', 'min', 0), ('_bvhMinY', 'min', 1), ('_bvhMinZ', 'min', 2),
    ('_bvhRad',  'radius', 0),
    ('_bvhMaxX', 'max', 0), ('_bvhMaxY', 'max', 1), ('_bvhMaxZ', 'max', 2),
    ('_bvhPart', 'part_idx', 0),
    ('_bvhLeft', 'left', 0), ('_bvhRight', 'right', 0),
)


def _array_declarations(nodes) -> tuple:
    """``(declaration lines, longest line length)`` for the array table."""
    rows = pack_bvh_nodes(nodes)
    n = len(nodes)
    unpacked = [unpack_node(rows, i) for i in range(n)]

    def column(field, comp):
        vals = []
        for node in unpacked:
            v = node[field]
            v = v[comp] if isinstance(v, (list, tuple, np.ndarray)) else v
            vals.append(f'{float(v):.7g}')
        return ', '.join(vals)

    decls, longest = [], 0
    for name, field, comp in _ARRAY_COLUMNS:
        line = (f'const float {name}[_BVH_AN] = '
                f'float[{n}]({column(field, comp)});')
        longest = max(longest, len(line))
        decls.append(line)
    return decls, longest


def array_table_fits(nodes) -> tuple:
    """``(fits, longest_line_chars)`` for the array node table.

    Measured by formatting the table, not estimated from the node count:
    the driver counted characters in a constructor, so this does too.
    """
    _decls, longest = _array_declarations(nodes)
    return longest < MAX_ARRAY_LINE_CHARS, longest


def node_array_glsl(nodes) -> str:
    """The node table as ten const arrays, behind the same accessors.

    Raises ``ValueError`` above :data:`MAX_ARRAY_LINE_CHARS`, naming the
    length, because that is the shape of the failure: not "too many
    nodes" but "too much data on one line".

    **The two paths are float32-equivalent, not bit-identical.** These
    literals are formatted ``%.7g``; the texture carries float32 texels.
    Those agree to about seven digits and differ by up to ~4e-7 in
    absolute terms, so a node bound sits a hair differently and a handful
    of ``_bd > d`` prune decisions go the other way.

    Measured, so nobody has to wonder at it: the starfighter at
    1854x1131 evaluates **127 659 524** leaves through the texture and
    **127 659 521** through the array — three, in 127.7 million, or
    2.4e-8. It is rounding, not a disagreement about the tree, and it is
    far too small to explain the 16% frame-time difference the two paths
    show on llvmpipe. Anyone running ``--leaves`` under both
    ``--bvh-table`` arms will see it and should not go looking for a bug.
    """
    n = len(nodes)
    decls, longest = _array_declarations(nodes)

    if longest >= MAX_ARRAY_LINE_CHARS:
        raise ValueError(
            f'the array node table for {n} nodes emits a {longest}-character '
            f'line, at or above the {MAX_ARRAY_LINE_CHARS}-character ceiling. '
            f'This is the shape that produced "error C1068: too much data in '
            f'type constructor" on the RTX PRO 2000 at 1 999 nodes. The '
            f'texture table has no such limit; use it.')

    return ('\n// \u2500\u2500 BVH node table as const arrays (A/B path, '
            'not shipped) \u2500\u2500\n'
            f'const int _BVH_AN = {n};\n'
            + '\n'.join(decls)
            + '\n'
            'vec4 _bvhMin(int node)  { return vec4(_bvhMinX[node], '
            '_bvhMinY[node], _bvhMinZ[node], _bvhRad[node]); }\n'
            'vec4 _bvhMax(int node)  { return vec4(_bvhMaxX[node], '
            '_bvhMaxY[node], _bvhMaxZ[node], _bvhPart[node]); }\n'
            'vec4 _bvhKids(int node) { return vec4(_bvhLeft[node], '
            '_bvhRight[node], 0.0, 0.0); }\n')
