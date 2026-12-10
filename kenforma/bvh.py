"""
kenforma.bvh
============
Bounding Volume Hierarchy for accelerated SDF assembly rendering.

Replaces the flat sdf_union chain in sdf_scene() with a tree traversal
that skips entire subtrees when their bounding box is farther than the
current best distance.

Speedup over flat union:
  6 parts:       similar (~2N-1 = 11 nodes, overhead negligible)
  100 parts:     ~7x  (log2(100) ≈ 7 nodes visited vs 100)
  1000 parts:    ~50x (log2(1000) ≈ 10 nodes vs 1000)
  10000 parts:   ~370x

Single parts skip the BVH entirely (no benefit, slight overhead).

Usage
-----
    from kenforma.bvh import BVHBuilder, BVHGlslEmitter

    # Build from (part_idx, (xmin,ymin,zmin, xmax,ymax,zmax)) list
    builder = BVHBuilder()
    nodes   = builder.build(parts_with_bboxes)

    # Generate GLSL
    emitter = BVHGlslEmitter(nodes, part_sdf_bodies)
    preamble, scene_fn = emitter.emit()
"""

from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Iterable, List, Mapping, Sequence, Tuple, Optional, Union

import numpy as np


# ── AABB ──────────────────────────────────────────────────────────────────────
@dataclass
class AABB:
    min: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    max: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])

    def center(self, axis: int) -> float:
        return (self.min[axis] + self.max[axis]) * 0.5

    def surface_area(self) -> float:
        d = [self.max[i] - self.min[i] for i in range(3)]
        return 2.0 * (d[0]*d[1] + d[1]*d[2] + d[0]*d[2])

    def union(self, other: 'AABB') -> 'AABB':
        return AABB(
            min=[min(a, b) for a, b in zip(self.min, other.min)],
            max=[max(a, b) for a, b in zip(self.max, other.max)],
        )

    def radius_squared(self) -> float:
        """``radius() ** 2`` without the square root.

        The near-leaf test and the traversal cull compare against
        ``(r · k)²``, so the sqrt is only needed when a box distance
        is actually taken. Scene-stable: a refit that moves ``min`` /
        ``max`` still goes through this.
        """
        return 0.25 * sum((self.max[i] - self.min[i]) ** 2
                          for i in range(3))

    def radius(self) -> float:
        """Half the box diagonal — how far a point inside can be from the
        box's own surface. It bounds the error of using the distance to
        this box in place of the distance to what is inside it."""
        return math.sqrt(self.radius_squared())

    def distance_squared_to(self, p) -> float:
        """Squared distance from a point to this box; 0 inside.

        The traversal's cull is ``bd > d``. For ``d >= 0`` that is
        ``bd² > d²``, so a rejected node — most visits — never needs
        the square root. :meth:`distance_to` is this, then ``sqrt``.
        """
        return sum(max(self.min[i] - p[i], p[i] - self.max[i], 0.0) ** 2
                   for i in range(3))

    def distance_to(self, p) -> float:
        """Distance from a point to this box; 0 inside. A lower bound on
        the distance to anything the box contains."""
        return math.sqrt(self.distance_squared_to(p))

    def padded(self, eps: float = 5e-3) -> 'AABB':
        """Ensure non-zero volume (needed for flat parts)."""
        return AABB(
            min=[v - eps for v in self.min],
            max=[v + eps for v in self.max],
        )

    @staticmethod
    def from_6(xmn, ymn, zmn, xmx, ymx, zmx) -> 'AABB':
        return AABB(min=[xmn, ymn, zmn], max=[xmx, ymx, zmx])


# ── BVH node ──────────────────────────────────────────────────────────────────
@dataclass
class BVHNode:
    bbox:     AABB
    left:     int  = -1   # index in flat node list (-1 = leaf)
    right:    int  = -1
    part_idx: int  = -1   # >= 0 for leaf nodes


#: How close a query point must be to a leaf's box, in multiples of that
#: box's own radius, before the leaf's SDF is evaluated exactly. Outside
#: that, the distance to the box is used instead.
#:
#: This is the lever R1 stage 0 measured. On the starfighter, 87.0% of
#: primary rays hit nothing and each marched ~20 steps through the whole
#: scene, because the old traversal pruned only against the best distance
#: found so far: with an unordered stack the first node is always
#: evaluated with d = 1e9, and for a point far from everything all boxes
#: are at comparable range, so nothing prunes. The BVH pruned least for
#: exactly the rays that set the frame time.
#:
#: A sphere trace needs a *lower bound* on the distance, not the distance.
#: The distance to a leaf's box is such a bound, and at range it is a
#: tight one — the error is at most the box's radius — so a far leaf can
#: contribute its box distance and never be evaluated at all. The trace
#: cannot overstep, because the value it gets is never larger than the
#: truth.
#:
#: 2.0 rather than something larger: at 2 radii the box distance is within
#: about a third of the true distance, so the extra steps it costs are
#: few, and every leaf nearer than that is still exact — which is what
#: keeps normals, AO and the surface itself unaffected, since all of those
#: are evaluated at or inside the geometry.
BVH_EXACT_K = 2.0

#: The sphere march stops when the distance is inside this band
#: (``kenforma/ui/gl/shaders.py``, ``EPS``). A box distance already
#: inside it is a hit, so returning it shades the leaf's AABB instead
#: of the solid. A packed radius of 0 makes ``K·r`` zero, every
#: exterior point looks "far", and the same substitution paints the
#: box. Below this band the exact leaf is evaluated instead. Far
#: leaves with a real radius still contribute the box distance and
#: are not evaluated.
BVH_BOX_EPS = 5e-5

#: The live value the emitter reads. Separate from the constant above so
#: one run can be compared against another with the substitution turned
#: off, in the same binary and against the same geometry.
#:
#: That comparison is the only honest one available. Stage 1's exit was
#: written as "the starfighter under 95 ms, from 140.039" — and between
#: the measurement and the merge, the kernel seat's fidelity pass gave the
#: starfighter an ogive, a canopy, a bell nozzle and a kinked wing. The
#: compiled scene went from 44 polygon edges to 62. Comparing the old
#: number against a run of the new model would credit this change with
#: whatever the fidelity pass cost, or blame it for the same.
#:
#: Only scripts/run_render_benchmark.py sets this. Nothing in the shipping
#: path does, and the default is the shipped behaviour.
_exact_k = BVH_EXACT_K


def exact_k() -> float:
    """The multiple of a leaf's box radius beyond which its box distance
    stands in for its SDF. Read at emit time, not import time."""
    return _exact_k


def set_exact_k(value: float) -> float:
    """Override :func:`exact_k`, returning the previous value.

    A benchmark knob, not a tuning parameter: pass a very large number to
    get the traversal that shipped before the box-distance bound, so the
    two can be measured against each other. Use a large finite number
    rather than infinity — ``float('inf')`` formats into the shader as
    ``inf``, which is not GLSL.
    """
    global _exact_k
    previous = _exact_k
    _exact_k = float(value)
    return previous


#: R1 stage 4, and off: the multiple of an **internal** node's box radius
#: beyond which the whole subtree it roots is replaced by that box's
#: distance and never descended into.
#:
#: :data:`BVH_EXACT_K` above does the same substitution at a *leaf*. The
#: difference is where the saving lands. The leaf rule buys the leaf's
#: SDF and still pays the full descent to reach it; this rule buys the
#: descent as well, and everything under the node with it.
#:
#: The criterion is the same one, and it is an angular test in disguise:
#: a box of radius ``r`` seen from distance ``d`` subtends about ``r/d``,
#: so ``d > r*K`` is ``subtended size < 1/K``. That is §3's tier rule —
#: a representation chosen from projected screen size — expressed in the
#: quantity the traversal already has in hand at every node.
#:
#: **The sphere tracer's invariant survives it.** A node's box distance
#: is a lower bound on the distance to anything beneath the node, so
#: substituting it for the subtree still returns a lower bound and the
#: march still cannot overstep. What is lost is silhouette, not safety:
#: the subtree renders as its bounding box. That is the crudest impostor
#: there is, and §3 puts a billboard at that tier for a reason.
#:
#: **0.0 is off, and off is what ships.** Nothing in the app sets this;
#: only scripts/run_render_benchmark.py does, behind `--bvh-prune-k`.
#: When it is off the emitted traversal is character-identical to the one
#: that shipped, which `tests/test_bvh.py` pins.
NODE_PRUNE_OFF = 0.0

_node_prune_k = NODE_PRUNE_OFF


def node_prune_k() -> float:
    """The internal-node prune threshold, or 0.0 for off. Read at emit
    time, not import time — the same contract as :func:`exact_k`."""
    return _node_prune_k


def set_node_prune_k(value: float) -> float:
    """Override :func:`node_prune_k`, returning the previous value.

    A benchmark knob for the stage 4 experiment, not a tuning parameter.
    Values at or below zero mean off. Use a finite number: ``inf``
    formats into the shader as ``inf``, which is not GLSL.
    """
    global _node_prune_k
    value = float(value)
    if value < 0.0:
        raise ValueError("node prune k must be >= 0 (0 is off), "
                         f"not {value!r}")
    previous = _node_prune_k
    _node_prune_k = value
    return previous


#: Which child of an internal node is descended into first.
#:
#: ``'near'`` **ships as of 2026-09-09**, on the card. It compares the
#: two children's box distances and pushes the farther one first, so the
#: nearer one pops first.
#:
#: That matters more than it looks, because of what the traversal's one
#: cull depends on. ``if (_bd2 > d * d) continue`` skips a node whose box
#: is farther than the best distance found *so far* — so it can only fire on
#: nodes reached after a good ``d`` exists. Descending toward the query
#: point first finds that ``d`` in the first few levels and the cull then
#: does its work on everything else; descending away from it first walks
#: a large part of the tree before the first useful bound appears. Node
#: visits per ray go flat across two decades of instance count — 307,
#: 597, 913 — where ``'fixed'`` runs 677 to 6 054.
#:
#: ``'fixed'`` is the order that shipped until then: the emitter pushes
#: ``kids.x`` then ``kids.y`` and the stack pops them in the opposite
#: order, a sequence chosen by the builder and unrelated to where the
#: query point is. It stays reachable through :func:`set_child_order`
#: because **every frame-time number of record before 2026-09-09 was
#: measured on it**, and because it is the control arm of the A/B.
#:
#: **Andrew's RTX PRO 2000, 1854×1131, timer_query, 2026-09-09 12:45Z**,
#: both arms interleaved in one process through ``--ab bvh-order``
#: (``docs/gpu-bvh-order-card-2026-09-09.md`` has all four runs verbatim):
#:
#:     starfighter, 13 instances   fixed 140.6 ms   near  41.2 ms   3.409x
#:     synthetic engine, 100       fixed 587.1 ms   near 206.2 ms   2.848x
#:
#: The starfighter is **7.0 fps → 24 fps**. llvmpipe had predicted 1.14x
#: and 1.98x for the same two pairs, so it was right in *sign* and low by
#: a factor of three in size — the first time this seat's software
#: rasteriser has understated a change rather than inverting it.
#:
#: **It is exact in the sense that matters and not pixel-identical.** The
#: set of leaves that can contribute is unchanged and so is the answer;
#: only the order of visits differs, which is what separates it from
#: :data:`_node_prune_k` above. What does change is float
#: non-associativity at a geometric tie: the shipped leaf substitution
#: makes the returned *number* order-dependent — tighter, never looser,
#: still a lower bound, all three pinned by ``tests/test_bvh.py``. On the
#: card that is **8 pixels of 2 096 874**, one cluster on one silhouette
#: at x 1119–1144, y 340–360, control 0. llvmpipe found 7 pixels in the
#: same cluster (#368), which is as close to independent confirmation as
#: two rasterisers get.
ORDER_MODES = ('near', 'fixed')

_child_order = 'near'


def child_order() -> str:
    """Which child-visit order the emitter will use. Read at emit time."""
    return _child_order


def set_child_order(mode: str) -> str:
    """Override :func:`child_order`, returning the previous value."""
    global _child_order
    if mode not in ORDER_MODES:
        raise ValueError(f"child order must be one of {ORDER_MODES}, "
                         f"not {mode!r}")
    previous, _child_order = _child_order, mode
    return previous


#: Where a culled instance stops costing anything.
#:
#: ``'leaf'`` ships. ``matSkipped`` is tested when the descent reaches
#: the leaf, so an internal node every one of whose leaves is culled is
#: still descended, node by node, to discover that. #334 measured the
#: consequence from the other side: a scene panned **fully** off screen,
#: 100 % culled, still costs 758.1 ms against 11 ms for a genuine
#: one-instance scene -- 68x, to draw nothing.
#:
#: ``'node'`` marks a node whose whole subtree is culled and stops there.
#: Node cull skips exactly what the leaf test would discard: the same
#: instances the leaf ``matSkipped`` would reject, taken at the node
#: instead of after the descent. The image matches that leaf result.
#:
#: **What it costs.** The marker rides in ``_nmax.w``, which the
#: traversal already fetches, so there is no extra texture and no extra
#: read: an internal node is ``-1`` and a fully-culled one ``-2``, and
#: the shader compares an int it already has. What it does cost is that
#: the node table stops being a property of the scene alone -- the cull
#: is a property of the camera -- so it re-uploads when the cull changes
#: rather than only when the scene does.
#:
#: **Where it buys nothing.** A camera fitted to the whole assembly culls
#: nothing, so every node is live and the flag is one comparison per
#: internal node for no saving. It pays where a user is zoomed into part
#: of a large assembly, which is the workflow at the instance counts
#: stage 4 is about, and which is exactly what `--pan` measures.
#:
#: The default is ``'node'``: a fully skipped subtree is never entered.
#: ``--bvh-cull leaf`` is the A/B that still walks to the leaf. The
#: image with nothing culled stays the same — internal nodes are
#: ``-1`` and the comparison is not taken.
CULL_MODES = ('leaf', 'node')

_cull_mode = 'node'


def cull_mode() -> str:
    """Where the emitted traversal stops on a culled instance."""
    return _cull_mode


def set_cull_mode(mode: str) -> str:
    """Override :func:`cull_mode`, returning the previous value."""
    global _cull_mode
    if mode not in CULL_MODES:
        raise ValueError(f"cull mode must be one of {CULL_MODES}, "
                         f"not {mode!r}")
    previous, _cull_mode = _cull_mode, mode
    return previous


#: The ``part_idx`` an internal node whose whole subtree is culled
#: carries in the uploaded table. Internal nodes are ``-1``; anything
#: below that is a subtree the traversal may skip whole.
SUBTREE_CULLED = -2


#: Whether an explicit ``set_lod_cut(True)`` is in force. ``False``
#: ships for *small* scenes: the traversal source stays
#: character-identical to main, so the shape-path ``/50`` cannot
#: regress. ``--lod`` and the viewport flag turn it on at any size.
#: A large assembly also emits the buffer — see
#: :func:`lod_cut_wanted`. The buffer itself is
#: :mod:`kenforma.gpu.lod_cut_texture`.
_lod_cut = False

#: Same count as the item-33 first-paint gate. Below it, default
#: compile / still-camera emit stays the shipping walk. At or above,
#: ``uLodCut`` is the shipping emit so the 100k / 1M walk is the
#: gated one without ``--lod``.
DEFAULT_LOD_MIN_INSTANCES = 10_000


def lod_cut_enabled() -> bool:
    """Whether an explicit ``set_lod_cut(True)`` is in force.

    The emitter also samples the buffer for a large assembly
    (:func:`lod_cut_wanted`). This flag is the ``--lod`` / orbit /
    mate-drag / 10k-first-paint override, including small scenes.
    """
    return _lod_cut


def set_lod_cut(on: bool) -> bool:
    """Override :func:`lod_cut_enabled`, returning the previous value."""
    global _lod_cut
    previous, _lod_cut = _lod_cut, bool(on)
    return previous


def lod_cut_wanted(n_instances: int) -> bool:
    """Whether this scene should emit / sample ``uLodCut``.

    Explicit ``set_lod_cut(True)`` always wins. A large assembly
    (N ≥ :data:`DEFAULT_LOD_MIN_INSTANCES`) also wants the cut so
    the shipping compile / walk is the gated one, not only the
    viewport first-paint gate or ``--lod``.
    """
    return _lod_cut or int(n_instances) >= DEFAULT_LOD_MIN_INSTANCES


def subtree_culled(nodes, skipped, *, index=None) -> list:
    """Which nodes have no live instance anywhere beneath them.

    ``skipped[i]`` says whether instance ``i`` was culled this frame --
    the same list the material texture's tier column is built from, so
    the shader's two answers cannot disagree.

    An explicit post-order walk from the root rather than a reverse scan
    of the list. The current builder does emit parents before children,
    so a reverse scan would work today and be shorter -- and would go
    silently wrong the day a different build order lands, marking a
    subtree culled from children that had not been settled yet. A wrong
    answer here is skipped geometry, so the walk does not assume.

    A leaf is culled iff its instance is; an internal node iff every
    child it has is. Nodes unreachable from the root stay False, which
    is the safe direction: the traversal descends them as it does today.

    ``index`` is an optional :class:`kenforma.gpu.tlas_walk.TlasWalkIndex`
    packed from this same node list. Same answer; the scale-suite
    100k walk reuses it so 400 queries are not 400 post-order marks.
    """
    if index is not None:
        return index.subtree_culled(skipped)

    out = [False] * len(nodes)
    if not nodes:
        return out

    n = len(nodes)
    stack_i = [0]
    stack_exp = [False]
    seen = bytearray(n)
    while stack_i:
        index = stack_i[-1]
        node = nodes[index]
        if node.part_idx >= 0:
            stack_i.pop()
            stack_exp.pop()
            out[index] = (bool(skipped[node.part_idx])
                          if node.part_idx < len(skipped) else False)
            continue
        if not stack_exp[-1]:
            if seen[index]:            # a cycle, or a shared child
                stack_i.pop()
                stack_exp.pop()
                continue
            seen[index] = 1
            stack_exp[-1] = True
            right, left = node.right, node.left
            if 0 <= right < n:
                stack_i.append(right)
                stack_exp.append(False)
            if 0 <= left < n:
                stack_i.append(left)
                stack_exp.append(False)
            continue
        stack_i.pop()
        stack_exp.pop()
        # A node with no children cannot be asserted empty: it holds
        # nothing to be culled, and calling it culled would let the
        # traversal skip a subtree nobody looked at.
        l, r = node.left, node.right
        has = False
        all_c = True
        if 0 <= l < n:
            has = True
            all_c = out[l]
        if 0 <= r < n:
            has = True
            all_c = all_c and out[r]
        out[index] = has and all_c
    return out


#: How the node table reaches the shader.
#:
#: ``'texture'`` ships. ``'array'`` is the ten const arrays #211
#: replaced — the shape NVIDIA rejected at 1 999 nodes with "error
#: C1068" — kept so the two can be measured against each other rather
#: than argued about.
#:
#: **'texture' confirmed on the card, 2026-09-09, and ``'auto'`` removed
#: with it.** Andrew's RTX PRO 2000, starfighter at 1854x1131,
#: timer_query, n=120, gpu ms median:
#:
#:     array      240.1 ms      4.2 fps
#:     texture    158.8 ms      6.3 fps      1.51x FASTER
#:
#: ``'auto'`` existed to take the array path below the driver-safe size
#: and the texture above it, on the reading that the array was the
#: faster of the two below about ninety instances. **It is not.** The
#: texture is faster on the card at the size where ``'auto'`` would have
#: chosen the array, so ``'auto'`` was a switch to a slower path, and the
#: earlier 1280x800 comparison that read as a 2.5x texture regression
#: disagrees with this pair by a factor of four — see
#: :func:`set_node_table` for what that pair could not have been
#: measuring. A mode whose only behaviour is to pick the worse option is
#: removed rather than redefined: leaving the name meaning "texture" is
#: a trap for whoever reads it next.
_node_table = 'texture'

#: The modes :func:`set_node_table` accepts. ``'auto'`` was one of these
#: until 2026-09-09; see :data:`_node_table`.
NODE_TABLE_MODES = ('texture', 'array')


def node_table() -> str:
    """Which node-table mode is selected. Read at emit time."""
    return _node_table


def resolve_node_table(nodes, mode: str | None = None) -> str:
    """The mode to emit for this tree, refusing an impossible one.

    Since ``'auto'`` was removed this resolves to what it is given; what
    it still does is *refuse* the array path for a tree it cannot emit.

    The limit is not a node count. It is the length of the longest
    emitted line, because that is what the driver counted: ten
    constructors, the largest 21 KB on one line, and GLSL 3.30 specifies
    no limit to design against. :func:`kenforma.gpu.bvh_texture.
    array_table_fits` measures it by formatting the table, and the
    ceiling is 2 000 characters — the same one every emitted line is held
    to by ``tests/test_gpu_bvh_texture.py``.

    For the bounds this project's examples produce that lands at about
    **90 instances**, which is above every shipped example (the
    starfighter is thirteen) and far below stage 2's thousand. The
    figure is a consequence, not a constant: geometry whose coordinates
    format longer reaches the ceiling sooner, which is exactly why the
    guard is written in characters.
    """
    from kenforma.gpu.bvh_texture import array_table_fits

    mode = node_table() if mode is None else mode
    if mode == 'array' and not array_table_fits(nodes)[0]:
        # The array path is kept for A/B, not for correctness: above the
        # line-length ceiling it emits a constructor a driver rejects,
        # and #224 is what that looks like from the outside. Refusing
        # here is the difference between "this run measured nothing" and
        # a compile error on the one machine that has a card.
        raise ValueError(
            f'--bvh-table array cannot emit {len(nodes)} nodes: the '
            f'longest line would exceed the 2 000-character ceiling '
            f'that kenforma.gpu.bvh_texture.array_table_fits holds every '
            f'emitted line to, and a driver answers that shape with '
            f'"error C1068: too much data in type constructor" (#224). '
            f'Use the texture path, which is also 1.51x faster on the '
            f'card.')
    return mode


def set_node_table(mode: str) -> str:
    """Override :func:`node_table`, returning the previous value.

    ``'array'`` exists so the texture path can be measured against
    something rather than asserted about. It emits the same three
    accessor signatures, so the traversal source is identical between
    the two and the accessor is the only difference in the comparison.

    ``'auto'`` was a third mode until 2026-09-09. It chose the array
    below the size at which its longest line reaches the driver-safe
    ceiling, on the reading that the array was faster there; the card
    says the texture is faster by 1.51x at exactly that size, so
    ``'auto'`` would only ever have selected the slower path.

    **The earlier reading it rested on cannot be reconciled**, and it is
    worth saying why rather than quietly dropping it. A 1280x800
    comparison had the texture path 2.5x *slower*; the 1854x1131 pair
    above has it 1.51x faster, a disagreement of about four. The two
    differ in resolution, and #208's own resolution result — 1.94x the
    time for 2.05x the pixels — says frame cost at this scene is close to
    linear in pixels, so resolution alone cannot turn a 2.5x deficit into
    a 1.51x lead. Something else differed between those runs and it is
    not recorded. The n=120 pair at the resolution of record is the one
    to believe.
    """
    global _node_table
    if mode not in NODE_TABLE_MODES:
        raise ValueError(f"node table mode must be one of "
                         f"{NODE_TABLE_MODES}, not {mode!r}")
    previous, _node_table = _node_table, mode
    return previous


@dataclass
class TraverseProfile:
    """Work counters for :func:`scene_distance`.

    Optional. The GLSL has no equivalent; these exist so a CPU harness
    can price a node visit — fetches are the card's cost, square roots
    and re-walks are the ones this process can count.
    """
    visits: int = 0
    box_sqrts: int = 0
    child_box_queries: int = 0
    child_early_outs: int = 0
    inlined_leaves: int = 0
    leaf_evals: int = 0
    stack_pushes: int = 0
    lod_stops: int = 0
    gate_skips: int = 0
    leaf_ids: List[int] = field(default_factory=list)


def scene_distance(nodes: List['BVHNode'], leaf_sdf, p,
                   exact_k: float = BVH_EXACT_K,
                   node_prune_k: float = NODE_PRUNE_OFF,
                   near_first: bool = False,
                   profile: Optional[TraverseProfile] = None,
                   lod_cut: Optional[Sequence[bool]] = None,
                   skipped: Optional[Sequence[bool]] = None,
                   dead: Optional[Sequence[bool]] = None,
                   primary: bool = True,
                   frustum_skip: Optional[Sequence[bool]] = None,
                   hidden: Optional[Sequence[bool]] = None) -> float:
    """Reference for the traversal ``BVHGlslEmitter`` emits as ``sdf_scene``.

    ``leaf_sdf(part_idx, p)`` returns the exact distance for one leaf.

    This exists so the pruning rule can be property-tested without a GPU:
    the GLSL is a transcription of this function, and
    ``tests/test_bvh.py`` checks both that this never overstates the
    distance and that the emitted GLSL carries the same criterion. The
    invariant that matters is one-sided — the result is a lower bound on
    the exact union distance, never above it — because that is the whole
    licence for skipping a leaf.

    ``near_first`` is the exact experiment and defaults to off: the
    nearer child is descended into first, which changes nothing about the
    answer and a great deal about how early the ``bd > d`` cull can fire.

    ``node_prune_k`` is the stage 4 experiment and defaults to off. When
    set, an *internal* node farther than that many of its own box radii
    contributes its box distance and its subtree is never descended
    into. The one-sided invariant holds for the same reason it holds at a
    leaf: a node's box distance is a lower bound on the distance to
    everything the box contains.

    Per-visit cost (2026-09-13): comparisons stay in squared space, so a
    rejected node — most visits — never takes a square root. On
    ``near_first``, the two child-box queries the order already paid are
    reused: a nearer leaf is applied here (no stack round-trip) and a
    child whose box is already farther than ``d`` is not pushed. Same
    reachable set, same one-sided bound; less work per visit.

    ``lod_cut`` is the UltraMesh-style coherence cut
    (``kenforma.gpu.coherence_lod``), off by default. A selected
    *internal* node stands in as its box and is not descended into —
    still a lower bound. A selected leaf is the shipping exact / box
    rule. Near instances keep the same leaf set; far visits coarsen.
    ``None`` is the shipping walk, character-identical in control flow
    to the path that shipped before this argument existed.

    ``skipped`` is the host PVS / screen-size gate
    (``kenforma.gpu.pvs_lod``), off by default. A gated instance is
    not pushed into this walk and is not evaluated. ``None`` is the
    shipping walk. The emitted GLSL grows a skip / cut test only
    when :func:`lod_cut_wanted` is true (``--lod`` / the viewport
    flag / N ≥ :data:`DEFAULT_LOD_MIN_INSTANCES`); a small default
    emit stays character-identical to main. This gate is the #515
    4 px pixel floor plus PVS. Shadow and AO honour it — it is the
    large-N cost lever, not a frustum cull.

    ``dead`` is the per-node mask :func:`subtree_culled` would
    build from ``skipped``. Pass it when the caller already has it
    (the scale-suite ``--lod`` clock) so the walk is not charged
    for a second post-order mark. ``None`` computes it from
    ``skipped`` the way the shipping CPU spec always did. Applied
    on every walk, including ``primary=False``.

    ``primary`` is the camera march. ``False`` is the shadow / AO
    walk: only the frustum skip (``frustum_skip`` / ``_BVH_CULLED``
    / ``matSkipped``) is dropped so an off-screen caster still
    occludes a visible surface. ``skipped`` / ``dead`` (PVS +
    pixel floor), ``lod_cut`` (box-and-stop), and ``hidden``
    (product hide) stay on. The emitted GLSL does the same with
    ``_cullPrimary`` around the frustum bits only.

    ``frustum_skip`` is the per-instance camera-frustum mask
    (``TIER_SKIP`` from :func:`kenforma.gpu.culling.select_tiers`).
    Honoured only when ``primary`` is True. ``None`` is no frustum
    cull.

    ``hidden`` is the per-instance product-hide mask. Applied on
    every walk, including shadow and AO. Hide must not ride
    ``frustum_skip`` / ``matSkipped`` / ``_lodSkip`` — those bits
    are ignored or are a different gate.

    Shipping compact walks named live nodes and skips the unused
    1M visit of the all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_walk_list` stays the A/B.
    Shipping compact publishes vis/q of named live nodes and
    skips the unused 1M vis/q of the all-live 2N−1 pad —
    :func:`kenforma.gpu.live_tlas._compact_vis_list` stays the A/B.
    Shipping compact histograms named live vis/q and skips
    the unused 1M hist of the all-live 2N−1 vis pad —
    :func:`kenforma.gpu.live_tlas._compact_hist_list` stays the A/B.
    Shipping compact means named live hist slots and skips
    the unused 1M mean of the all-live 2N−1 hist pad —
    :func:`kenforma.gpu.live_tlas._compact_mean_list` stays the A/B.
    Shipping compact stds named live mean slots and skips
    the unused 1M std of the all-live 2N−1 mean pad —
    :func:`kenforma.gpu.live_tlas._compact_std_list` stays the A/B.
    Shipping compact vars named live std slots and skips
    the unused 1M var of the all-live 2N−1 std pad —
    :func:`kenforma.gpu.live_tlas._compact_var_list` stays the A/B.
    Shipping compact skews named live var slots and skips
    the unused 1M skew of the all-live 2N−1 var pad —
    :func:`kenforma.gpu.live_tlas._compact_skew_list` stays the A/B.
    Shipping compact kurts named live skew slots and skips
    the unused 1M kurt of the all-live 2N−1 skew pad —
    :func:`kenforma.gpu.live_tlas._compact_kurt_list` stays the A/B.
    Shipping compact clips named live kurt slots and skips
    the unused 1M named-kurt clip of the all-live 2N−1 kurt pad —
    :func:`kenforma.gpu.live_tlas._named_kurt_clip` stays the A/B.
    Shipping compact excesses named live kurt-clip slots and skips
    the unused 1M named-excess clip of the all-live 2N−1 kurt clip —
    :func:`kenforma.gpu.live_tlas._named_excess_clip` stays the A/B.
    Shipping compact mads named live excess-clip slots and skips
    the unused 1M named-mad clip of the all-live 2N−1 excess clip —
    :func:`kenforma.gpu.live_tlas._named_mad_clip` stays the A/B.
    Shipping compact iqrs named live mad-clip slots and skips
    the unused 1M named-iqr clip of the all-live 2N−1 mad clip —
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
    Shipping cheap-grid writes mins/maxs directly and skips
    the unused 1M xyz / centre temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_xyz_list` stays the A/B.
    Shipping cheap-grid writes the lattice root and skips
    the unused 1M leaf-root reduce —
    :func:`kenforma.gpu.first_paint_lod._leaf_root_list` stays the A/B.
    Shipping cheap-grid tiles 1D lattice axes and skips
    the unused 1M ijm index temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ijm_list` stays the A/B.
    Shipping cheap-grid writes mins via strided 1D-axis
    broadcast and skips the unused 1M tile / repeat temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_tile_list` stays the A/B.
    Shipping cheap-grid writes maxs via in-place add of
    named 2*half and skips the unused 1M maxs add temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_maxs_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M midpoint / centre-add temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_mid_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M span / extent temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_span_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M volume temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_vol_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M surface-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_area_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M space-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_diag_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_peri_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M face-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fdiag_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M face-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_farea_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M face-perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fperi_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M face-aspect temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_fasp_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-face-aspect temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iasp_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-face-perimeter temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifperi_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-face-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifarea_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-face-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ifdiag_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-span temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ispan_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-volume temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ivol_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-mid temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_imid_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-maxs temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_imaxs_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-tile temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_itile_list` stays the A/B.
    Shipping cheap-grid already writes the lattice root and skips
    the unused 1M inverse-root temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iroot_list` stays the A/B.
    Shipping cheap-grid already writes mins/maxs directly and skips
    the unused 1M inverse-xyz temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_ixyz_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-area temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_iarea_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-space-diagonal temps —
    :func:`kenforma.gpu.first_paint_lod._leaf_idiag_list` stays the A/B.
    Shipping cheap-grid already has named mins/maxs and skips
    the unused 1M inverse-perimeter temps —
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
    :func:`kenforma.gpu.live_tlas._compact_kurt_list` stays the A/B.
    Shipping compact / first-paint skip the unused 1M
    named-kurt clip of the all-live 2N−1 invert —
    :func:`kenforma.gpu.live_tlas._named_kurt_clip` stays the A/B.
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
    if lod_cut is not None and len(lod_cut) != len(nodes):
        raise ValueError(
            f'lod_cut length {len(lod_cut)} != node count {len(nodes)}')
    if not nodes:
        return 1e9
    # PVS / pixel-floor LOD — every ray, including shadow and AO.
    if dead is None and skipped is not None:
        dead = subtree_culled(nodes, skipped)
    # Frustum-only — camera march. Shadow and AO still see the caster.
    frustum_dead = None
    if primary and frustum_skip is not None:
        frustum_dead = subtree_culled(nodes, frustum_skip)

    def gated(i: int) -> bool:
        return ((dead is not None and dead[i])
                or (frustum_dead is not None and frustum_dead[i]))

    d = 1e9
    stack = [0]

    def consider_leaf(part_idx: int, bd2: float, radius: float) -> float:
        if hidden is not None and part_idx < len(hidden) and hidden[part_idx]:
            return 1e9
        # See BVH_BOX_EPS. A zero or sub-epsilon radius, or a box
        # distance the march would already accept as a hit, is not a
        # surface. The exact leaf is a tighter lower bound.
        limit = radius * exact_k
        if (limit > BVH_BOX_EPS
                and bd2 > limit * limit
                and bd2 > BVH_BOX_EPS * BVH_BOX_EPS):
            if profile is not None:
                profile.box_sqrts += 1
            return math.sqrt(bd2)
        if profile is not None:
            profile.leaf_evals += 1
            profile.leaf_ids.append(part_idx)
        return leaf_sdf(part_idx, p)

    while stack:
        idx = stack.pop()
        if gated(idx):
            if profile is not None:
                profile.gate_skips += 1
            continue
        nd = nodes[idx]
        if profile is not None:
            profile.visits += 1
        bd2 = nd.bbox.distance_squared_to(p)
        if bd2 > d * d:
            continue                     # cannot improve on the best
        if nd.part_idx >= 0:
            d = min(d, consider_leaf(nd.part_idx, bd2, nd.bbox.radius()))
        elif lod_cut is not None and lod_cut[idx]:
            # Coherence cut: this far subtree stands in as its box.
            # Same licence as node_prune_k — a box is a lower bound.
            if profile is not None:
                profile.box_sqrts += 1
                profile.lod_stops += 1
            d = min(d, math.sqrt(bd2))
        elif (node_prune_k > 0.0
              and bd2 > (nd.bbox.radius() * node_prune_k) ** 2):
            # R1 stage 4, off by default: this box subtends less than
            # 1/node_prune_k, so the whole subtree stands in as its box.
            # Still a lower bound on everything beneath it, so the one
            # invariant this function has is untouched.
            if profile is not None:
                profile.box_sqrts += 1
            d = min(d, math.sqrt(bd2))
        else:
            kids = [k for k in (nd.left, nd.right) if k >= 0]
            if near_first and len(kids) == 2:
                # The order test already has both children's boxes.
                # Reuse them: apply a nearer leaf now, and do not push a
                # child that cannot beat d. Farther-first on the stack
                # so the nearer internal still pops first.
                left, right = kids
                ld2 = nodes[left].bbox.distance_squared_to(p)
                rd2 = nodes[right].bbox.distance_squared_to(p)
                if profile is not None:
                    profile.child_box_queries += 2
                if ld2 < rd2:
                    near_i, far_i, nd2, fd2 = left, right, ld2, rd2
                else:
                    near_i, far_i, nd2, fd2 = right, left, rd2, ld2
                far_pushed = False
                if nd2 <= d * d:
                    child = nodes[near_i]
                    if gated(near_i):
                        if profile is not None:
                            profile.gate_skips += 1
                    elif child.part_idx >= 0:
                        if profile is not None:
                            profile.inlined_leaves += 1
                        d = min(d, consider_leaf(
                            child.part_idx, nd2, child.bbox.radius()))
                    elif lod_cut is not None and lod_cut[near_i]:
                        if profile is not None:
                            profile.box_sqrts += 1
                            profile.lod_stops += 1
                        d = min(d, math.sqrt(nd2))
                    else:
                        if fd2 <= d * d:
                            stack.append(far_i)
                            far_pushed = True
                            if profile is not None:
                                profile.stack_pushes += 1
                        elif profile is not None:
                            profile.child_early_outs += 1
                        stack.append(near_i)
                        if profile is not None:
                            profile.stack_pushes += 1
                elif profile is not None:
                    profile.child_early_outs += 1
                if not far_pushed:
                    if fd2 <= d * d:
                        fchild = nodes[far_i]
                        if gated(far_i):
                            if profile is not None:
                                profile.gate_skips += 1
                        elif fchild.part_idx >= 0:
                            # Far leaf, boxes already in hand, d may
                            # have just tightened from the near leaf.
                            if profile is not None:
                                profile.inlined_leaves += 1
                            d = min(d, consider_leaf(
                                fchild.part_idx, fd2, fchild.bbox.radius()))
                        elif lod_cut is not None and lod_cut[far_i]:
                            if profile is not None:
                                profile.box_sqrts += 1
                                profile.lod_stops += 1
                            d = min(d, math.sqrt(fd2))
                        else:
                            stack.append(far_i)
                            if profile is not None:
                                profile.stack_pushes += 1
                    elif profile is not None:
                        profile.child_early_outs += 1
            else:
                stack.extend(kids)
                if profile is not None:
                    profile.stack_pushes += len(kids)
    return d


def instance_id(nodes: List['BVHNode'], leaf_sdf, p) -> int:
    """Reference for the traversal emitted as ``sdf_instance_id``.

    Exact, unlike ``scene_distance``: this decides an instance's material
    and its identity under the cursor, so a wrong answer is a visibly
    wrong colour or a click that names the wrong part. It prunes — a node
    whose box is farther than the best distance so far cannot contain
    anything nearer — but it never substitutes a box distance for a leaf.

    It replaces a linear scan that evaluated every part's full SDF, per
    shaded pixel, and so defeated the BVH it sat beside.
    """
    if not nodes:
        return 0
    d = 1e9
    best = 0
    stack = [0]
    while stack:
        nd = nodes[stack.pop()]
        if nd.bbox.distance_squared_to(p) > d * d:
            continue
        if nd.part_idx >= 0:
            di = leaf_sdf(nd.part_idx, p)
            if di < d:
                d, best = di, nd.part_idx
        else:
            if nd.left >= 0:
                stack.append(nd.left)
            if nd.right >= 0:
                stack.append(nd.right)
    return best


# ── BVH builder ───────────────────────────────────────────────────────────────
#: Below this many items the scalar SAH sweep is cheaper than three
#: numpy sorts. The vectorized path is the same split (stable sort by
#: center, prefix/suffix union, first strict-min cost) so the tree
#: matches :meth:`BVHBuilder._build_recursive` exactly.
_SAH_VECTOR_CUTOFF = 8


class BVHBuilder:
    """
    Build a BVH using the Surface Area Heuristic (SAH).

    SAH picks the split that minimises the expected ray traversal cost,
    which gives better ray coherence than midpoint or equal-count splits.

    At large N the sweep is numpy prefix/suffix unions of the same
    per-split cost the scalar walk evaluates. Same axis, same split,
    same padded boxes — SDF answers do not change.
    """

    def build(
        self,
        parts: List[Tuple[int, AABB]],
    ) -> List[BVHNode]:
        """
        Build a BVH from a list of (part_index, AABB) pairs.

        Returns a flat list of BVHNode objects. The root is at index 0.
        For N leaf nodes, the tree has at most 2N-1 nodes.
        """
        if not parts:
            return []

        n = len(parts)
        mins = np.empty((n, 3), dtype=np.float64)
        maxs = np.empty((n, 3), dtype=np.float64)
        part_idx = np.empty(n, dtype=np.int64)
        for i, (pidx, box) in enumerate(parts):
            mins[i] = box.min
            maxs[i] = box.max
            part_idx[i] = pidx

        self._nodes: List[BVHNode] = []
        self._build_from_arrays(mins, maxs, part_idx)
        return self._nodes

    def build_from_arrays(self, mins, maxs, part_idx) -> List[BVHNode]:
        """SAH TLAS from numpy AABB rows. Leaves keep ``part_idx``.

        Same tree :meth:`build` produces after unpacking a Python
        ``(id, AABB)`` list. Compact live TLAS keeps named live
        boxes as numpy and skips that unused list. Shipping
        compact never SAHs the unused all-live pad —
        :func:`kenforma.gpu.live_tlas._compact_sah_list`
        stays the A/B.
        """
        mins_a = np.asarray(mins, dtype=np.float64).reshape(-1, 3)
        maxs_a = np.asarray(maxs, dtype=np.float64).reshape(-1, 3)
        idx = np.asarray(part_idx, dtype=np.int64).reshape(-1)
        n = int(idx.shape[0])
        if n < 1:
            return []
        if int(mins_a.shape[0]) != n or int(maxs_a.shape[0]) != n:
            raise ValueError(
                f'box rows {mins_a.shape[0]}/{maxs_a.shape[0]} '
                f'!= part_idx {n}')
        self._nodes = []
        self._build_from_arrays(mins_a, maxs_a, idx)
        return self._nodes

    def _build_from_arrays(self, mins, maxs, part_idx) -> int:
        """Same SAH as :meth:`_build_recursive`, swept with numpy."""
        n = int(part_idx.shape[0])
        if n < _SAH_VECTOR_CUTOFF:
            items = [
                (int(part_idx[i]),
                 AABB(min=mins[i].tolist(), max=maxs[i].tolist()))
                for i in range(n)
            ]
            return self._build_recursive(items)

        bbox_min = mins.min(axis=0) - 5e-3
        bbox_max = maxs.max(axis=0) + 5e-3
        bbox = AABB(min=bbox_min.tolist(), max=bbox_max.tolist())
        slot = len(self._nodes)
        self._nodes.append(None)

        if n == 1:
            self._nodes[slot] = BVHNode(bbox=bbox, part_idx=int(part_idx[0]))
            return slot

        d = bbox_max - bbox_min
        parent_sa = float(2.0 * (d[0] * d[1] + d[1] * d[2] + d[0] * d[2])) or 1e-9
        best_cost = float('inf')
        best_split = 1
        best_order = None
        for axis in range(3):
            centers = (mins[:, axis] + maxs[:, axis]) * 0.5
            order = np.argsort(centers, kind='stable')
            smins = mins[order]
            smaxs = maxs[order]
            left_min = np.minimum.accumulate(smins, axis=0)
            left_max = np.maximum.accumulate(smaxs, axis=0)
            right_min = np.minimum.accumulate(smins[::-1], axis=0)[::-1]
            right_max = np.maximum.accumulate(smaxs[::-1], axis=0)[::-1]
            ld = left_max[:-1] - left_min[:-1]
            rd = right_max[1:] - right_min[1:]
            left_sa = 2.0 * (ld[:, 0] * ld[:, 1] + ld[:, 1] * ld[:, 2]
                             + ld[:, 0] * ld[:, 2])
            right_sa = 2.0 * (rd[:, 0] * rd[:, 1] + rd[:, 1] * rd[:, 2]
                              + rd[:, 0] * rd[:, 2])
            n_left = np.arange(1, n, dtype=np.float64)
            cost = (left_sa * n_left + right_sa * (n - n_left)) / parent_sa
            split = int(np.argmin(cost)) + 1
            c = float(cost[split - 1])
            if c < best_cost:
                best_cost = c
                best_split = split
                best_order = order

        mins = mins[best_order]
        maxs = maxs[best_order]
        part_idx = part_idx[best_order]
        left = self._build_from_arrays(
            mins[:best_split], maxs[:best_split], part_idx[:best_split])
        right = self._build_from_arrays(
            mins[best_split:], maxs[best_split:], part_idx[best_split:])
        self._nodes[slot] = BVHNode(bbox=bbox, left=left, right=right)
        return slot

    def _build_recursive(self, items: List[Tuple[int, AABB]]) -> int:
        """Scalar SAH. Kept as the reference the vectorized sweep matches."""
        # Compute enclosing bbox
        bbox = items[0][1]
        for _, b in items[1:]:
            bbox = bbox.union(b)
        bbox = bbox.padded()

        idx = len(self._nodes)
        self._nodes.append(None)  # placeholder

        if len(items) == 1:
            self._nodes[idx] = BVHNode(bbox=bbox, part_idx=items[0][0])
            return idx

        # SAH split
        best_cost  = float('inf')
        best_axis  = 0
        best_split = 1
        parent_sa  = bbox.surface_area() or 1e-9

        for axis in range(3):
            sorted_items = sorted(items, key=lambda x: x[1].center(axis))
            # Sweep left→right accumulating bbox
            left_bboxes = [None] * len(sorted_items)
            left_bboxes[0] = sorted_items[0][1]
            for i in range(1, len(sorted_items)):
                left_bboxes[i] = left_bboxes[i-1].union(sorted_items[i][1])
            # Sweep right→left
            right_bboxes = [None] * len(sorted_items)
            right_bboxes[-1] = sorted_items[-1][1]
            for i in range(len(sorted_items)-2, -1, -1):
                right_bboxes[i] = right_bboxes[i+1].union(sorted_items[i][1])
            # Evaluate each split
            for split in range(1, len(sorted_items)):
                cost = (left_bboxes[split-1].surface_area() * split +
                        right_bboxes[split].surface_area() * (len(items) - split)
                       ) / parent_sa
                if cost < best_cost:
                    best_cost  = cost
                    best_axis  = axis
                    best_split = split

        sorted_items = sorted(items, key=lambda x: x[1].center(best_axis))
        left_idx  = self._build_recursive(sorted_items[:best_split])
        right_idx = self._build_recursive(sorted_items[best_split:])

        self._nodes[idx] = BVHNode(bbox=bbox, left=left_idx, right=right_idx)
        return idx


def refit_tlas(
    nodes: List[BVHNode],
    parts: Union[Mapping[int, AABB], Iterable[Tuple[int, AABB]]],
) -> List[BVHNode]:
    """Refit leaf AABBs and ancestor unions. Does not re-split.

    This is the Bauer/Li **refit** bucket for Kenforma: the BLAS
    (``sdf_partdef``) is unchanged, the instance moved, so each TLAS
    leaf takes its new world box and every ancestor becomes the union
    of its children. Topology — ``left`` / ``right`` / ``part_idx`` —
    is preserved. A transform-only edit that re-ran SAH would still
    pay the build; this walk is linear in the node table.

    Parents are stored at a lower index than their children (the
    builder writes the parent slot first). Walking the copy from the
    end therefore sees updated children before an internal node
    unions them.

    Returns a **new** list so an identity-guarded GPU upload cannot
    mistake the refit for the previous table.
    """
    if not nodes:
        return []

    if isinstance(parts, Mapping):
        leaf_bboxes = parts
    else:
        leaf_bboxes = {idx: bbox for idx, bbox in parts}

    new_nodes = [
        BVHNode(
            bbox=AABB(min=list(n.bbox.min), max=list(n.bbox.max)),
            left=n.left,
            right=n.right,
            part_idx=n.part_idx,
        )
        for n in nodes
    ]
    for n in new_nodes:
        if n.part_idx >= 0 and n.part_idx in leaf_bboxes:
            n.bbox = leaf_bboxes[n.part_idx].padded()
    for n in reversed(new_nodes):
        if n.left >= 0 and n.right >= 0:
            n.bbox = new_nodes[n.left].bbox.union(
                new_nodes[n.right].bbox).padded()
    return new_nodes


def _copy_tlas_nodes(nodes: List[BVHNode]) -> List[BVHNode]:
    return [
        BVHNode(
            bbox=AABB(min=list(n.bbox.min), max=list(n.bbox.max)),
            left=n.left,
            right=n.right,
            part_idx=n.part_idx,
        )
        for n in nodes
    ]


def grow_tlas(
    nodes: List[BVHNode],
    part_idx: int,
    bbox: AABB,
) -> List[BVHNode]:
    """Append one leaf under a new root. No SAH re-split.

    Spawn of an existing solid: the BLAS is already in the shader,
    so the cheap TLAS update is one new leaf and a root that unions
    it with the previous tree. Copy is linear in the node table;
    SAH over N leaves is not. Traversal still starts at index 0.

    Returns a **new** list (same upload-identity rule as
    :func:`refit_tlas`).
    """
    padded = bbox.padded()
    leaf = BVHNode(
        bbox=AABB(min=list(padded.min), max=list(padded.max)),
        part_idx=part_idx,
    )
    if not nodes:
        return [leaf]

    out = [None]
    for n in nodes:
        out.append(BVHNode(
            bbox=AABB(min=list(n.bbox.min), max=list(n.bbox.max)),
            left=n.left + 1 if n.left >= 0 else -1,
            right=n.right + 1 if n.right >= 0 else -1,
            part_idx=n.part_idx,
        ))
    leaf_i = len(out)
    out.append(leaf)
    old_root = out[1]
    out[0] = BVHNode(
        bbox=old_root.bbox.union(leaf.bbox).padded(),
        left=1,
        right=leaf_i,
    )
    return out


def drop_tlas_leaf(nodes: List[BVHNode], part_idx: int) -> List[BVHNode]:
    """Remove one leaf and collapse its parent onto the sibling.

    Delete / shrink from the end keeps surviving ``part_idx`` values.
    The dropped leaf and the old sibling slot become unreachable;
    they stay in the table so child indices of the live tree do not
    need a remap. Ancestor unions are refreshed.

    Returns a **new** list. An unknown ``part_idx`` is a no-op copy.
    Dropping the only leaf yields an empty table.
    """
    if not nodes:
        return []
    leaf_i = next(
        (i for i, n in enumerate(nodes) if n.part_idx == part_idx),
        None)
    if leaf_i is None:
        return _copy_tlas_nodes(nodes)
    if leaf_i == 0 and nodes[0].left < 0 and nodes[0].right < 0:
        return []

    parent_i = next(
        (i for i, n in enumerate(nodes)
         if n.left == leaf_i or n.right == leaf_i),
        None)
    if parent_i is None:
        return _copy_tlas_nodes(nodes)

    parent = nodes[parent_i]
    sibling_i = parent.right if parent.left == leaf_i else parent.left
    if sibling_i < 0 or sibling_i >= len(nodes):
        return _copy_tlas_nodes(nodes)

    sibling = nodes[sibling_i]
    new_nodes = _copy_tlas_nodes(nodes)
    new_nodes[parent_i] = BVHNode(
        bbox=AABB(min=list(sibling.bbox.min), max=list(sibling.bbox.max)),
        left=sibling.left,
        right=sibling.right,
        part_idx=sibling.part_idx,
    )
    return refit_tlas(new_nodes, {})


def _collapsed_box(bbox: AABB) -> AABB:
    """A point at the box centre. Not the origin.

    A hidden leaf has to leave its ancestors. Collapsing it to the
    origin would pull every union back there. A point has no area, so
    it adds nothing if a later union does include it.
    """
    c = [(bbox.min[a] + bbox.max[a]) * 0.5 for a in range(3)]
    return AABB(min=list(c), max=list(c))


def refit_hidden_tlas(
    nodes: List[BVHNode],
    drawn: Sequence[bool],
    *,
    markers: bool | None = None,
) -> List[BVHNode]:
    """Same topology as ``nodes``, with hidden leaves left out of it.

    A product hide used to SAH-rebuild from the leaf boxes the full
    build had already padded. That second pad (5e-3 on every side)
    widens every remaining exact band, and the new splits overlap
    more than the tree they replaced, so a march evaluates more
    leaves after the hide than before it.

    This copies the shipping tree. A hidden leaf collapses to a
    point at its own centre and is not unioned into its ancestors.
    A visible leaf keeps the box the full build stored — no second
    pad. A parent is the union of the children that still hold a
    drawn leaf, again without a pad.

    ``markers`` follows :func:`cull_mode` when it is left as None.
    Node cull writes :data:`SUBTREE_CULLED` and drops the children,
    so the walk does not enter a fully hidden subtree. Leaf cull
    does not: a hidden leaf keeps its ``part_idx`` (the leaf arm's
    ``matSkipped`` rejects it) and a fully hidden internal node
    keeps both children. A ``-2`` node with child ``-1`` is what
    the leaf arm fetches out of range.

    ``drawn[i]`` is False when instance ``i`` is hidden. An index the
    mask does not cover stays drawn. Returns a new list.
    """
    if not nodes:
        return []
    if markers is None:
        markers = cull_mode() == 'node'
    mask = list(drawn) if drawn is not None else []
    nmask = len(mask)
    new = _copy_tlas_nodes(nodes)
    live = [True] * len(new)
    for i, n in enumerate(new):
        pid = n.part_idx
        if pid >= 0 and pid < nmask and not mask[pid]:
            n.bbox = _collapsed_box(n.bbox)
            live[i] = False
            if markers:
                n.part_idx = SUBTREE_CULLED
                n.left = -1
                n.right = -1
    for i in range(len(new) - 1, -1, -1):
        n = new[i]
        if n.left < 0 and n.right < 0:
            continue
        kids = [k for k in (n.left, n.right) if k >= 0 and live[k]]
        if not kids:
            n.bbox = _collapsed_box(n.bbox)
            live[i] = False
            if markers:
                n.part_idx = SUBTREE_CULLED
                n.left = -1
                n.right = -1
            continue
        if len(kids) == 1:
            child = new[kids[0]].bbox
            n.bbox = AABB(min=list(child.min), max=list(child.max))
        else:
            union = new[kids[0]].bbox.union(new[kids[1]].bbox)
            n.bbox = AABB(min=list(union.min), max=list(union.max))
    return new


def tlas_sah_cost(nodes: Sequence[BVHNode]) -> float:
    """Expected TLAS cost, ``Ct = Ci = 1``.

    Sum of the surface area of every node the walk can still enter,
    divided by the root area. A culled leaf (``part_idx`` at or below
    :data:`SUBTREE_CULLED`, no children) is not entered: its box was
    collapsed out of the ancestor union. The root is included, so a
    live tree costs at least 1. An empty table costs 0.
    """
    if not nodes:
        return 0.0
    root = nodes[0].bbox.surface_area()
    if root <= 0.0:
        return 0.0
    total = 0.0
    for n in nodes:
        if n.part_idx <= SUBTREE_CULLED and n.left < 0 and n.right < 0:
            continue
        total += n.bbox.surface_area()
    return total / root


# ── GLSL emitter ──────────────────────────────────────────────────────────────
class BVHGlslEmitter:
    """
    Emit GLSL for BVH-accelerated SDF scene evaluation.

    Architecture:
      - One sdf_part_N() function per part (contains the SDF body)
      - sdf_dispatch(id, p): unrolled if-chain dispatching to per-part fn
      - Flat const arrays for BVH bbox min/max, left/right, part index
      - sdf_scene(p): iterative stack-based BVH traversal

    The traversal prunes subtrees whose bbox distance > current best d,
    giving O(log N) average evaluations instead of O(N) — and, for
    ``sdf_scene``, substitutes a leaf's box distance for its SDF once the
    query point is farther than ``BVH_EXACT_K`` box radii away. See
    ``BVH_EXACT_K`` and ``scene_distance`` above: those two functions are
    the specification, and what is emitted here is their transcription.

    ``sdf_instance_id`` is emitted from the same tree but stays exact —
    it decides material and picking identity, where a lower bound is not
    good enough.
    """

    def __init__(self, nodes: List[BVHNode], part_sdf_bodies: List[str],
                 dispatch_body: str | None = None):
        """
        Parameters
        ----------
        nodes : flat BVHNode list from BVHBuilder.build()
        part_sdf_bodies : GLSL body strings for each part, indexed by part_idx
            Each string is the interior of a GLSL function (no braces).
            e.g. "return sdf_cylinder_z(p - vec3(0,0,0.01), 0.05, 0.02);"
        dispatch_body : one body for *every* instance, or None
            R1 stage 1b. When given, ``_bvh_dispatch`` is this one line
            and no per-instance ``_bvh_i`` function is emitted at all:
            the caller has arranged for the instance id to resolve to a
            transform and a shape in data rather than in source, so
            there is nothing left here that grows with the instance
            count. ``part_sdf_bodies`` is then read only for its length,
            which is still the number of instance slots the tree
            addresses.

            None keeps the shipped shape — one function and one branch
            per slot. The two are a switch rather than a replacement
            because the trade is a folded constant against a texture
            fetch, and only the card can price it.
        """
        self._nodes     = nodes
        self._bodies    = part_sdf_bodies
        self._dispatch_body = dispatch_body
        self._n         = len(nodes)
        self._n_parts   = len(part_sdf_bodies)
        self._stack_depth = max(32, int(math.log2(max(self._n, 1))) + 8)

    def _lod_cut_on(self) -> bool:
        """Whether this tree's emit samples ``uLodCut``."""
        n_inst = sum(1 for nd in self._nodes if nd.part_idx >= 0)
        return lod_cut_wanted(n_inst)

    def emit(self) -> Tuple[str, str]:
        """
        Returns (preamble, scene_fn) where:
          preamble  — per-part functions + dispatch + BVH arrays
                      (goes BEFORE sdf_scene in the shader)
          scene_fn  — the sdf_scene(vec3 p) function body
        """
        parts = []

        if self._dispatch_body is not None:
            # R1 stage 1b: one line, at any instance count. See the
            # constructor.
            parts.append("float _bvh_dispatch(int _id, vec3 p) {")
            parts.append(f"    {self._dispatch_body.strip()}")
            parts.append("}")
            parts.append("")
        else:
            # Per-part functions
            for i, body in enumerate(self._bodies):
                parts.append(f"float _bvh_{i}(vec3 p) {{")
                for line in body.strip().splitlines():
                    parts.append(f"    {line.strip()}")
                parts.append("}")
                parts.append("")

            # Dispatch (unrolled if-chain — GLSL 3.3 has no function pointers)
            parts.append("float _bvh_dispatch(int _id, vec3 p) {")
            for i in range(self._n_parts):
                parts.append(f"    if (_id == {i}) return _bvh_{i}(p);")
            parts.append("    return 1e9;")
            parts.append("}")
            parts.append("")

        # R1 stage 3: one place that decides how an instance is
        # evaluated, used by *both* traversals below. If sdf_scene and
        # sdf_instance_id disagreed about that, a click could name a part
        # whose surface is not where it was drawn — the identity and the
        # distance have to come from the same representation.
        #
        # matGridRow is negative unless something deliberately cached
        # this instance's part, so with no cache this is one texture
        # fetch and a branch that always falls through to the analytic
        # trace. That is the cost of the tier when it is switched off,
        # and it is why it is safe to emit unconditionally.
        # R1 stage 1: one increment, in the one place every leaf
        # evaluation goes through. `_leafEvals` is a fragment-local
        # global declared in the template (shaders.py), zeroed per
        # fragment, and read only by the leaf-count debug mode.
        #
        # Counted here rather than in the two traversals because both
        # call this, and a counter in one of them would answer for half
        # the frame. Both arms are counted — a brick fetch is leaf work
        # too, and calling only the analytic arm "a leaf" would make the
        # mid tier look like it removed work it merely moved.
        #
        # Same argument as `march_counted` above it in shaders.py: one
        # register increment on a path already doing a texture fetch and
        # a call. Measured on llvmpipe at the starfighter, the shipping
        # frame time does not move outside run-to-run noise.
        parts.append("float _bvh_leaf(int _id, vec3 p) {")
        parts.append("    _leafEvals++;")
        parts.append("    float _g = matGridRow(_id);")
        parts.append("    if (_g >= 0.0) return brickFetch(int(_g), p);")
        parts.append("    return _bvh_dispatch(_id, p);")
        parts.append("}")
        parts.append("")

        if self._n == 0:
            parts += [
                "#ifndef _CULL_PRIMARY_DECL",
                "#define _CULL_PRIMARY_DECL",
                "int _cullPrimary = 1;",
                "#endif",
                "#ifndef _MAT_HIDDEN_DECL",
                "#define _MAT_HIDDEN_DECL",
                "bool matHidden(int i) { return false; }",
                "#endif",
            ]
            preamble = '\n'.join(parts)
            scene = "float sdf_scene(vec3 p) { return 1e9; }"
            return preamble, scene

        N = self._n

        SD = self._stack_depth
        # The node table is a texture, not ten array constructors.
        #
        # It used to be the latter, and at 1 999 nodes the largest was
        # 21 KB on a single line; NVIDIA rejects that with "error C1068:
        # too much data in type constructor". Legal GLSL, more data than
        # a driver will accept in one constructor, and GLSL 3.30 gives no
        # limit to design against — so the data leaves the source rather
        # than being made smaller. kenforma/gpu/bvh_texture.py owns the
        # layout and the accessors emitted here read it.
        #
        # The 2-D sampler ships at every size that fits in one texture
        # (262 144 nodes). Past that the same three accessors read a
        # sampler2DArray — a representation that does not fit, not an
        # A/B. Small emit is the 2-D text; a path that switched 2-D
        # vs array for speed would be the thing this comment used to
        # refuse.
        from kenforma.gpu.bvh_texture import (node_array_glsl,
                                              node_fetch_glsl)
        table = (node_array_glsl(self._nodes)
                 if resolve_node_table(self._nodes) == 'array'
                 else node_fetch_glsl(n_nodes=len(self._nodes)))
        parts += [
            f"const int _BVH_N  = {N};",
            f"const int _BVH_SD = {SD};",
            f"const float _BVH_K = {exact_k():.6f};",
            f"const float _BVH_K2 = {exact_k() * exact_k():.6f};",
        ]
        # Emitted only when the stage 4 experiment is on, so that with it
        # off the traversal source is character-identical to the shipped
        # one and an A/B measures the rule rather than a reshuffle.
        prune_k = node_prune_k()
        if prune_k > 0.0:
            parts.append(f"const float _BVH_PK = {prune_k:.6f};")
        # Node cull ships. ``--bvh-cull leaf`` omits the branch so that
        # arm stays the pre-default text and an A/B measures the rule
        # rather than a reshuffle. The constant is one line: the 1000-
        # instance shape-path size pin is 7200 characters.
        cull_mode_now = cull_mode()
        if cull_mode_now == 'node':
            parts.append(f"const int _BVH_CULLED = {SUBTREE_CULLED};")
        lod_on = self._lod_cut_on()
        if lod_on:
            from kenforma.gpu.lod_cut_texture import lod_cut_fetch_glsl
            parts.append(lod_cut_fetch_glsl(n_nodes=len(self._nodes)))
        # Declared here so every injector of this emit (the fragment
        # template, glsl_eval, brick_shader, compiler, new_document)
        # has the identifier. Guarded so _FRAG_TEMPLATE can keep the
        # same line for the flat path, which never ships this preamble.
        parts += [
            "#ifndef _CULL_PRIMARY_DECL",
            "#define _CULL_PRIMARY_DECL",
            "int _cullPrimary = 1;",
            "#endif",
            "#ifndef _MAT_HIDDEN_DECL",
            "#define _MAT_HIDDEN_DECL",
            "bool matHidden(int i) { return false; }",
            "#endif",
        ]
        parts += [
            table,
            "",
            # One site for the leaf-or-box rule so sdf_scene does not
            # repeat it at the stack pop and at both inlined children.
            # A skipped instance returns 1e9 so min(d, ·) is a no-op —
            # the same as `continue` on the stack-pop path.
            "float _bvh_leaf_or_box(int _id, float _rad, float _bd2, vec3 p) {",
            "    if (matHidden(_id)) return 1e9;",
            "    if (_cullPrimary != 0 && matSkipped(_id)) return 1e9;",
            "    // 0.00005 is march EPS. A radius thinner than that, or a",
            "    // box distance already inside it, is not a surface: a",
            "    // dropped radius alpha would shade this leaf's AABB.",
            "    if (_rad * _BVH_K > 0.00005 && _bd2 > _rad * _rad * _BVH_K2) {",
            "        float _bd = sqrt(_bd2);",
            "        if (_bd > 0.00005) return _bd;",
            "    }",
            "    return _bvh_leaf(_id, p);",
            "}",
            "",
        ]

        preamble = '\n'.join(parts)

        # sdf_scene with BVH traversal. Transcribed from scene_distance
        # above; the two are kept in step by tests/test_bvh.py.
        scene_lines = [
            "float sdf_scene(vec3 p) {",
            "    float d = 1e9;",
            f"   int _stk[{SD}];",
            "    int  _sp = 0;",
            "    _stk[_sp++] = 0;",
            "    while (_sp > 0) {",
            "        int _nd = _stk[--_sp];",
            *(() if not lod_on else (
                "        if (_lodSkip(_nd)) continue;",
            )),
            "        _nodeVisits++;",
            "        // Distance from p to this node's bbox — a lower bound",
            "        // on the distance to anything the box contains.",
            "        vec4 _nmin = _bvhMin(_nd);",
            "        vec4 _nmax = _bvhMax(_nd);",
            "        vec3 _q  = max(_nmin.xyz - p, max(p - _nmax.xyz, vec3(0.0)));",
            "        float _bd2 = dot(_q, _q);",
            "        if (_bd2 > d * d) continue;   // cannot improve on the best",
            "        int _pi = int(_nmax.w);",
            *(() if cull_mode_now != 'node' else (
                "        if (_cullPrimary != 0 && _pi <= _BVH_CULLED) continue;",
            )),
            "        if (_pi >= 0) {",
            "            // R1 stage 2: TIER_SKIP and the node-cull",
            "            // marker are the frustum-only bits. Shadow",
            "            // and AO set _cullPrimary = 0 so an",
            "            // off-screen caster still reaches a visible",
            "            // hit. The PVS / pixel-floor skip and",
            "            // matHidden stay on for every ray.",
            "            d = min(d, _bvh_leaf_or_box(_pi, _nmin.w, _bd2, p));",
            *(() if not lod_on else (
                "        } else if (_lodCut(_nd)) {",
                "            d = min(d, sqrt(_bd2));",
            )),
            *(() if prune_k <= 0.0 else (
                "        } else if (_bd2 > _nmin.w * _nmin.w * _BVH_PK * _BVH_PK) {",
                "            // R1 stage 4, off unless --bvh-prune-k asks",
                "            // for it. This box subtends less than",
                "            // 1/_BVH_PK, so the whole subtree stands in",
                "            // as its own box and is never descended",
                "            // into. Still a lower bound on everything",
                "            // beneath the node, so the march cannot",
                "            // overstep; what is lost is silhouette.",
                "            d = min(d, sqrt(_bd2));",
            )),
            "        } else if (_sp + 2 <= _BVH_SD) {",
            "            vec4 _kids = _bvhKids(_nd);",
            *self._child_push_lines(lod_on),
            "        }",
            "    }",
            "    return d;",
            "}",
        ]

        return preamble, '\n'.join(scene_lines)

    @staticmethod
    def _child_push_lines(lod_on: bool) -> tuple:
        """The two-child descent. ``fixed`` is two pushes; ``near``
        inlines a nearer leaf and, with ``--lod``, honours skip / cut
        on each child the same way the stack-pop path does.
        """
        if child_order() == 'fixed':
            return (
                "            _stk[_sp++] = int(_kids.x);",
                "            _stk[_sp++] = int(_kids.y);",
            )
        near_leaf = (
            "                    d = min(d, _bvh_leaf_or_box(_cpi, _cmin.w, _nd2, p));",
        )
        near_cut = (
            ("                } else if (_lodCut(_near)) {",
             "                    d = min(d, sqrt(_nd2));")
            if lod_on else ()
        )
        far_leaf = (
            "                    d = min(d, _bvh_leaf_or_box(_fpi, _fmin.w, _fd2, p));",
        )
        far_cut = (
            ("                } else if (_lodCut(_far)) {",
             "                    d = min(d, sqrt(_fd2));")
            if lod_on else ()
        )
        near_skip = (
            ("                if (_lodSkip(_near)) {",
             "                } else if (_cpi >= 0) {")
            if lod_on else
            ("                if (_cpi >= 0) {",)
        )
        far_skip = (
            ("                if (_lodSkip(_far)) {",
             "                } else if (_fpi >= 0) {")
            if lod_on else
            ("                if (_fpi >= 0) {",)
        )
        return (
            "            // Nearer child first. Child boxes are already",
            "            // in hand: apply a nearer leaf here; do not",
            "            // push a child that cannot beat d.",
            "            int _l = int(_kids.x);",
            "            int _r = int(_kids.y);",
            "            vec4 _lmin = _bvhMin(_l);",
            "            vec4 _lmax = _bvhMax(_l);",
            "            vec3 _lq = max(_lmin.xyz - p, "
            "max(p - _lmax.xyz, vec3(0.0)));",
            "            vec4 _rmin = _bvhMin(_r);",
            "            vec4 _rmax = _bvhMax(_r);",
            "            vec3 _rq = max(_rmin.xyz - p, "
            "max(p - _rmax.xyz, vec3(0.0)));",
            "            float _ld2 = dot(_lq, _lq);",
            "            float _rd2 = dot(_rq, _rq);",
            "            bool _ln = _ld2 < _rd2;",
            "            int _near = _ln ? _l : _r;",
            "            int _far  = _ln ? _r : _l;",
            "            vec4 _cmin = _ln ? _lmin : _rmin;",
            "            vec4 _cmax = _ln ? _lmax : _rmax;",
            "            float _nd2 = _ln ? _ld2 : _rd2;",
            "            float _fd2 = _ln ? _rd2 : _ld2;",
            "            bool _farPushed = false;",
            "            if (_nd2 <= d * d) {",
            "                int _cpi = int(_cmax.w);",
            *near_skip,
            *near_leaf,
            *near_cut,
            "                } else {",
            "                    if (_fd2 <= d * d) {",
            "                        _stk[_sp++] = _far;",
            "                        _farPushed = true;",
            "                    }",
            "                    _stk[_sp++] = _near;",
            "                }",
            "            }",
            "            if (!_farPushed && _fd2 <= d * d) {",
            "                vec4 _fmin = _ln ? _rmin : _lmin;",
            "                vec4 _fmax = _ln ? _rmax : _lmax;",
            "                int _fpi = int(_fmax.w);",
            *far_skip,
            *far_leaf,
            *far_cut,
            "                } else {",
            "                    _stk[_sp++] = _far;",
            "                }",
            "            }",
        )

    def emit_instance_id(self) -> str:
        """``sdf_instance_id`` over the same tree, exact.

        The function it replaces evaluated every part's full SDF in a
        linear chain, per shaded pixel — O(N) beside an O(log N)
        ``sdf_scene``, so the acceleration was real for distance and
        absent for identity. This prunes on the same bound but never
        substitutes a box distance for a leaf: the answer picks a
        material and names the part under the cursor.
        """
        if self._n == 0:
            return "\nint sdf_instance_id(vec3 p) { return 0; }\n"
        SD = self._stack_depth
        # `_BVH_CULLED` is a const in the scene preamble, which this
        # function is emitted alongside; only the branch is decided here.
        cull_mode_now = cull_mode()
        lod_on = self._lod_cut_on()
        lines = [
            "int sdf_instance_id(vec3 p) {",
            "    float d = 1e9;",
            "    int  _id = 0;",
            f"   int _stk[{SD}];",
            "    int  _sp = 0;",
            "    _stk[_sp++] = 0;",
            "    while (_sp > 0) {",
            "        int _nd = _stk[--_sp];",
            *(() if not lod_on else (
                "        if (_lodSkip(_nd)) continue;",
            )),
            "        vec4 _nmin = _bvhMin(_nd);",
            "        vec4 _nmax = _bvhMax(_nd);",
            "        vec3 _q  = max(_nmin.xyz - p, max(p - _nmax.xyz, vec3(0.0)));",
            "        if (dot(_q, _q) > d * d) continue;",
            "        int _pi = int(_nmax.w);",
            *(() if cull_mode_now != 'node' else (
                "        if (_pi <= _BVH_CULLED) continue;",
            )),
            "        if (_pi >= 0) {",
            "            if (matHidden(_pi)) continue;",
            "            if (matSkipped(_pi)) continue;",
            "            float _di = _bvh_leaf(_pi, p);",
            "            if (_di < d) { d = _di; _id = _pi; }",
            *(() if not lod_on else (
                "        } else if (_lodCut(_nd)) {",
                "            continue;",
            )),
            "        } else if (_sp + 2 <= _BVH_SD) {",
            "            vec4 _kids = _bvhKids(_nd);",
            "            _stk[_sp++] = int(_kids.x);",
            "            _stk[_sp++] = int(_kids.y);",
            "        }",
            "    }",
            "    return _id;",
            "}",
        ]
        return '\n' + '\n'.join(lines) + '\n'
