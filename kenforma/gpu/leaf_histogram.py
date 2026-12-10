"""
kenforma.gpu.leaf_histogram
===========================
Turning a debug-mode framebuffer into leaf SDF evaluations per ray.

Why this exists
---------------
Stage 1's result has two explanations that disagree by a factor of three,
and nothing in the tree distinguishes them.

The box-distance bound made the starfighter **1.33x** faster. A proxy
counted leaf evaluations falling **2.34x**. If leaf evaluation were the
whole frame those two would be the same number, so it is not: taking
the ratios at face value, leaf SDF work is about **25 %** of the frame.
Counting the operations in the emitted GLSL instead says about **70 %**.

Both cannot be right, and the difference decides where stage 1's
deferred half should go — at the leaves, or at the traversal and the
unrolled ``_bvh_dispatch`` chain around them. The hypothesis on record
is warp divergence in that chain, which is invisible to any count of
operations, and #224 showed the same chain is what makes a
1000-instance shader impossible to compile at all.

The proxy is the part to distrust: it counted leaves on the *bounds*,
in Python, not on the geometry the GPU marches. This counts what the
shader actually did.

What is hardware-independent, and what is not
---------------------------------------------
The count is pure shader arithmetic — the same numbers on llvmpipe and
on an RTX. So the **ratio** between two runs settles offscreen, and only
the share of frame *time* needs the card. That is the whole reason this
is worth building here rather than waiting.

What it counts, and does not
----------------------------
Every call to ``_bvh_leaf`` on the primary march: both the ones that
reach a part's SDF and the ones a brick grid answers, because both are
leaf work. Not the traversal that decided to make them, which is the
term being measured against. Not normals, shadows, or the transparent
second march — the primary ray only, matching
:mod:`kenforma.gpu.step_histogram`.

Debug mode 3 reuses this encoding for one pass per readback (primary,
normal, id, AO, shadow, the transparent march, the second shade, or
the all-passes total). ``decode`` and ``summarise`` do not know which
pass it was; the viewport's ``uLeafPass`` does, and it sums ``total``.

A scene below the BVH threshold compiles a flat union with no
``_bvh_leaf`` at all and honestly reports zero; :func:`summarise` says so
rather than reporting a suspiciously clean distribution.

The encoding
------------
Sixteen bits, red low and green high, because a ray can evaluate far
more than 255 leaves: thirteen instances over up to 256 steps is
thousands. Blue carries the hit flag — 255 on a hit — and alpha is 255
everywhere the quad drew, so a pixel the shader missed is detectable
instead of decoding as a ray that did no work.

The GL half is a framebuffer read. Everything that can be wrong about
the interpretation lives here, where it can be tested without a GPU.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

#: Full scale of the 16-bit count. A ray at the ceiling did more leaf
#: evaluations than can be recorded, and is reported rather than
#: silently wrapping — wrapping would turn the busiest rays into the
#: quietest ones, which is the one failure that would invert the answer.
MAX_COUNT = 65535


@dataclass(frozen=True)
class LeafStats:
    """Leaf SDF evaluations per primary ray, over one frame."""
    rays:        int
    hits:        int
    misses:      int
    total:       int                 # every leaf evaluation in the frame
    mean:        float
    median:      int
    p95:         int
    max:         int
    at_cap:      int                 # rays whose count saturated
    hit_mean:    float               # over hits only
    miss_mean:   float               # over misses only
    counts:      np.ndarray = field(repr=False, default=None)
    # Primary-march TLAS node visits for the same frame, when the
    # viewport captured them beside the leaf count. None on a summary
    # built from a leaf framebuffer alone.
    node_visits: int | None = None
    node_visits_at_cap: int = 0

    @property
    def hit_fraction(self) -> float:
        return self.hits / self.rays if self.rays else 0.0

    @property
    def saturated(self) -> bool:
        """Whether any ray hit the ceiling. A summary with this set is
        a lower bound, not a measurement."""
        return self.at_cap > 0


def decode(rgba: np.ndarray) -> np.ndarray:
    """Leaf evaluations, or TLAS node visits, per ray.

    ``rgba`` is the raw debug framebuffer — any shape, as long as the
    last axis is the four bytes. Debug mode 2 and debug mode 5 use
    this same sixteen-bit packing, red low and green high. Mode 5 is
    the node-visit count. Mode 4 is not this packing.
    """
    a = np.asarray(rgba, dtype=np.uint8).reshape(-1, 4)
    return (a[:, 1].astype(np.int32) << 8) | a[:, 0].astype(np.int32)


def encode(count: int) -> tuple:
    """``(red, green)`` for a count — the shader's arithmetic, in Python,
    so the round trip is testable without a GPU. The step histogram
    learned this the hard way: two call sites computing one encoding
    separately is how the eight-instance ceiling and the dpr bug both
    happened."""
    v = max(0, min(int(count), MAX_COUNT))
    return v & 0xFF, (v >> 8) & 0xFF


def summarise(rgba: np.ndarray) -> LeafStats:
    """Full statistics from a debug framebuffer.

    Hits and misses are reported apart because they answer different
    questions. A missing ray's leaf evaluations are entirely wasted work
    — nothing was there — and the box-distance bound is aimed exactly at
    them, so if it is working the miss mean should fall furthest.
    """
    a = np.asarray(rgba, dtype=np.uint8).reshape(-1, 4)
    leaves = decode(a)
    hit = a[:, 2] > 127

    rays = int(leaves.size)
    if rays == 0:
        return LeafStats(0, 0, 0, 0, 0.0, 0, 0, 0, 0, 0.0, 0.0,
                         np.zeros(0, dtype=int))

    def mean_of(mask):
        return float(leaves[mask].mean()) if int(mask.sum()) else 0.0

    return LeafStats(
        rays=rays,
        hits=int(hit.sum()),
        misses=int((~hit).sum()),
        total=int(leaves.sum()),
        mean=float(leaves.mean()),
        median=int(np.median(leaves)),
        p95=int(np.percentile(leaves, 95)),
        max=int(leaves.max()),
        at_cap=int((leaves >= MAX_COUNT).sum()),
        hit_mean=mean_of(hit),
        miss_mean=mean_of(~hit),
        counts=np.bincount(leaves, minlength=1),
    )


def _why_zero() -> str:
    """Why a frame evaluated no leaf at all.

    This used to say "this scene has no BVH" unconditionally, which was
    true when the only way to reach zero was to be below the BVH
    threshold. It is not true any more: ``--bvh-exact-k 0`` substitutes a
    box distance at *every* leaf, and the stage 4 ``--bvh-prune-k``
    experiment never reaches most leaves at all. A zero read as "no BVH"
    when the traversal was in fact running is the same defect the mid
    tier's "0 bricked" had — one number, several unrelated causes, and a
    report that named only one of them.
    """
    try:
        from kenforma.bvh import exact_k, node_prune_k
    except ImportError:
        return ('zero, and the reason cannot be read back from\n'
                '                   this build of kenforma.bvh.\n')
    if node_prune_k() > 0.0:
        return (f'zero: --bvh-prune-k {node_prune_k():g} is on, so\n'
                f'                   whole subtrees were replaced by their\n'
                f'                   boxes and their leaves never reached.\n')
    if exact_k() <= 0.0:
        return (f'zero: K = {exact_k():g}, so every leaf outside its own\n'
                f'                   box took the box distance. The\n'
                f'                   traversal ran; no part was evaluated.\n')
    return ('zero: either this scene has no BVH — below\n'
            '                   the threshold a flat union is emitted —\n'
            '                   or every leaf was farther than K box radii.\n')


def format_report(stats: LeafStats, label: str = '') -> str:
    """A human-readable block."""
    if stats.rays == 0:
        return '  leaf evaluations  no rays\n'
    head = f'  leaf evaluations{(" " + label) if label else ""}\n'
    lines = [
        head,
        f'    per ray        mean {stats.mean:.1f}  median {stats.median}  '
        f'p95 {stats.p95}  max {stats.max}\n',
        f'    hits vs misses mean {stats.hit_mean:.1f} on {stats.hits} hits, '
        f'{stats.miss_mean:.1f} on {stats.misses} misses\n',
        f'    whole frame    {stats.total:,} evaluations over '
        f'{stats.rays:,} rays\n',
    ]
    if stats.node_visits is not None:
        lines.append(
            f'    tlas nodes     {stats.node_visits:,} visits over '
            f'{stats.rays:,} rays\n')
        if stats.node_visits_at_cap:
            lines.append(
                f'    WARNING        {stats.node_visits_at_cap:,} ray(s) '
                f'saturated the {MAX_COUNT} node-visit ceiling;\n'
                f'                   the visit total is a lower bound.\n')
    if stats.total == 0:
        lines.append('    NOTE           ' + _why_zero())
    if stats.saturated:
        lines.append(
            f'    WARNING        {stats.at_cap:,} ray(s) saturated the '
            f'{MAX_COUNT} ceiling;\n'
            f'                   every number above is a lower bound.\n')
    return ''.join(lines)


def compare(before: LeafStats, after: LeafStats) -> str:
    """What changed between two runs, as the ratio stage 1 turns on.

    ``before`` is the run with the substitution off (``--bvh-exact-k
    1e9``), ``after`` the shipped traversal. The ratio is pure shader
    arithmetic and therefore the same on any driver, which is why it can
    be settled without the card.
    """
    if not before.total or not after.total:
        return '  leaf ratio      not computable: one run evaluated none\n'
    ratio = before.total / after.total
    return (f'  leaf ratio      {ratio:.2f}x fewer leaf evaluations with the '
            f'bound on\n'
            f'                  ({before.total:,} -> {after.total:,})\n')
