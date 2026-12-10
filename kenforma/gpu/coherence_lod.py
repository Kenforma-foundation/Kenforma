"""
kenforma.gpu.coherence_lod
==========================
UltraMesh-style coherence-budget LOD on the shipping ``near`` TLAS.

Steal the selection policy, not the mesh path. Kenforma stays an SDF
sphere-tracer (pillar 7). A selected *internal* node stands in as its
box; a selected leaf is the shipping exact / box rule. Near instances
stay on their true leaves — the leaf set is unchanged. Far visits
coarsen within a coherence budget, and only the Δ from the last cut
is applied.

Zhang / Cao / Peng, ACM TOG 44(4) 2025 — *UltraMeshRenderer*. Their
out-of-core mesh residency is not the product. The useful pieces are:
a view-dependent cut through a binary hierarchy, a transition map, a
coherence budget on how many nodes may change per step, and a
Δ-stream of the frame-different nodes. Merge first, then split.

The Kenforma analog of a "mesh node" is a TLAS node. The analog of
"transfer to the GPU" is "put this node on the cut" (an internal
becomes a box impostor; a leaf stays a leaf). There is no mesh
viewport and no new representation.

Near vs far
-----------
A leaf is **near** when the shipping ``near`` walk would evaluate its
SDF: ``bd ≤ r · BVH_EXACT_K``. Those leaves are pinned. Everything
else is far and may merge into an ancestor box. The desired cut is
the coarsest partition that still contains every near leaf.

Coherence budget
----------------
``DEFAULT_COH_BUDGET`` is the shipping 1 000-bracket CPU ``near``
walk's visit count, rounded: **18.9 vis/q** on ``--suite scale``
(cloud-agent box, 2026-09-13, #492; this class of box). A Δ-stream
that changes more nodes per step than a query already visits is not
cheaper. Not a GPU millisecond, and not invented.

#503's dense-part bar is the other pillar-6 number — ``dense_plate``,
130 features, 64 holes, **9 157** GLSL chars, compile **~0.45 ms** on
this class of box. That tree is one solid / one TLAS leaf, so a cut
cannot coarsen it. The budget is the *instance*-ladder visit count,
which is the walk this policy actually shortens.

Off in every default emit. ``scene_distance(..., lod_cut=)`` is the
CPU spec; ``--lod`` / the viewport flag emits the cut texture the
shipping ``near`` walk reads. STATUS item 33 (10k first-paint) is
not this slice.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence

from kenforma.bvh import BVH_EXACT_K, BVHNode

#: Transition-map labels, UltraMesh Algorithm 1 / 2.
MERGE = -1
KEEP = 0
SPLIT = 1

#: Max newly-selected *far* nodes per :meth:`CoherenceLod.step`.
#: Grounded on the shipping 1k-bracket ``near`` CPU walk (18.9 vis/q),
#: not on a dense-part compile time and not on a made-up GPU ms.
DEFAULT_COH_BUDGET = 19

#: #503 dense-part CPU half, cloud-agent box, 2026-09-13. Cited so
#: the budget is compared against a real number, not used as one:
#: a 1-leaf tree cannot spend this budget.
DENSE_PLATE_FEATURES = 130
DENSE_PLATE_HOLES = 64
DENSE_PLATE_SDF_CHARS = 9157


def parent_indices(nodes: Sequence[BVHNode]) -> List[int]:
    """``parents[i]`` is the index of ``i``'s parent, or -1 at the root."""
    parents = [-1] * len(nodes)
    for i, nd in enumerate(nodes):
        if nd.left >= 0:
            parents[nd.left] = i
        if nd.right >= 0:
            parents[nd.right] = i
    return parents


def leaf_is_near(node: BVHNode, p, near_k: float = BVH_EXACT_K) -> bool:
    """True when the shipping walk would call the leaf SDF, not the box."""
    if node.part_idx < 0:
        return False
    return (node.bbox.distance_squared_to(p)
            <= node.bbox.radius_squared() * (near_k * near_k))


def subtree_has_near(nodes: Sequence[BVHNode], p,
                     near_k: float = BVH_EXACT_K, *,
                     index=None) -> List[bool]:
    """``has_near[i]`` is True when any leaf under ``i`` is near ``p``.

    Children were appended after their parent in :class:`BVHBuilder`,
    so a reverse index walk is a post-order walk. ``index`` is the
    packed :class:`kenforma.gpu.tlas_walk.TlasWalkIndex` the 100k
    harness reuses; same answer, one vectorized leaf test.
    """
    if index is not None:
        return index.subtree_has_near(p, near_k).tolist()
    has_near = [False] * len(nodes)
    for i in range(len(nodes) - 1, -1, -1):
        nd = nodes[i]
        if nd.part_idx >= 0:
            has_near[i] = leaf_is_near(nd, p, near_k)
        else:
            flag = False
            if nd.left >= 0:
                flag = flag or has_near[nd.left]
            if nd.right >= 0:
                flag = flag or has_near[nd.right]
            has_near[i] = flag
    return has_near


def all_leaves_selected(nodes: Sequence[BVHNode]) -> List[bool]:
    """The shipping cut: every real leaf is on it, no internal is."""
    return [nd.part_idx >= 0 for nd in nodes]


def desired_selection(nodes: Sequence[BVHNode], p,
                      near_k: float = BVH_EXACT_K, *,
                      index=None) -> List[bool]:
    """Coarsest valid cut that still contains every near leaf.

    A node is selected when its subtree is far-only *and* its parent
    (or the root) still has a near descendant. Near leaves themselves
    are selected. The result is a partition: every root-to-leaf path
    hits exactly one selected node.

    ``index`` is optional packed state for the same node list. Same
    cut; the 100k A/B must not rebuild parents + leaf tests 400 times.
    """
    if index is not None:
        return index.desired_selection(p, near_k)
    n = len(nodes)
    selected = [False] * n
    if not nodes:
        return selected
    has_near = subtree_has_near(nodes, p, near_k)
    parents = parent_indices(nodes)
    for i, nd in enumerate(nodes):
        if has_near[i]:
            if nd.part_idx >= 0:
                selected[i] = True
            continue
        parent = parents[i]
        if parent < 0 or has_near[parent]:
            selected[i] = True
    return selected


def _desired_in_subtree(nodes: Sequence[BVHNode], desired: Sequence[bool],
                        i: int) -> bool:
    if i < 0:
        return False
    if desired[i]:
        return True
    nd = nodes[i]
    if nd.part_idx >= 0:
        return False
    return (_desired_in_subtree(nodes, desired, nd.left)
            or _desired_in_subtree(nodes, desired, nd.right))


def transition_map(nodes: Sequence[BVHNode], selected: Sequence[bool],
                   desired: Sequence[bool]) -> List[int]:
    """UltraMesh ``t_map``: how the current cut should move.

    Children are labelled :data:`MERGE` when both sit on the current
    cut and the desired cut is an ancestor (the children themselves
    are not desired). A parent is labelled :data:`SPLIT` when it sits
    on the current cut and the desired cut is somewhere beneath it.
    Everything else is :data:`KEEP`.
    """
    t_map = [KEEP] * len(nodes)
    for i, nd in enumerate(nodes):
        if nd.part_idx >= 0 or nd.left < 0 or nd.right < 0:
            continue
        l, r = nd.left, nd.right
        if (selected[l] and selected[r]
                and not desired[l] and not desired[r]):
            t_map[l] = MERGE
            t_map[r] = MERGE
        if selected[i] and not desired[i] and (
                _desired_in_subtree(nodes, desired, l)
                or _desired_in_subtree(nodes, desired, r)):
            t_map[i] = SPLIT
    return t_map


def _merge_candidates(nodes, selected, t_map):
    out = []
    for i, nd in enumerate(nodes):
        if nd.part_idx >= 0 or nd.left < 0 or nd.right < 0:
            continue
        l, r = nd.left, nd.right
        if (t_map[l] == MERGE and t_map[r] == MERGE
                and selected[l] and selected[r] and not selected[i]):
            out.append(i)
    return out


def _split_candidates(nodes, selected, t_map):
    out = []
    for i, nd in enumerate(nodes):
        if nd.part_idx >= 0 or nd.left < 0 or nd.right < 0:
            continue
        if t_map[i] == SPLIT and selected[i]:
            out.append(i)
    return out


def adjust_selection(nodes: Sequence[BVHNode],
                     selected: Sequence[bool],
                     desired: Sequence[bool],
                     budget: int = DEFAULT_COH_BUDGET) -> List[bool]:
    """UltraMesh Algorithm 2: copy the last cut, merge, then split.

    Each merge costs 1 (the newly selected parent). Each split costs
    2 (the two newly selected children). Work stops when the next
    action would exceed ``budget``, or when the cut already matches
    ``desired`` on the remaining candidates.
    """
    if budget < 0:
        raise ValueError(f'coherence budget must be >= 0, not {budget!r}')
    Fc = list(selected)
    t_map = transition_map(nodes, Fc, desired)
    used = 0

    while used < budget:
        cands = _merge_candidates(nodes, Fc, t_map)
        if not cands:
            break
        progressed = False
        for i in cands:
            if used + 1 > budget:
                break
            nd = nodes[i]
            Fc[nd.left] = False
            Fc[nd.right] = False
            Fc[i] = True
            used += 1
            progressed = True
        t_map = transition_map(nodes, Fc, desired)
        if not progressed:
            break

    while used < budget:
        cands = _split_candidates(nodes, Fc, t_map)
        if not cands:
            break
        progressed = False
        for i in cands:
            if used + 2 > budget:
                break
            nd = nodes[i]
            Fc[i] = False
            Fc[nd.left] = True
            Fc[nd.right] = True
            used += 2
            progressed = True
        t_map = transition_map(nodes, Fc, desired)
        if not progressed:
            break
    return Fc


def force_near_leaves(nodes: Sequence[BVHNode], selected: Sequence[bool],
                      p, near_k: float = BVH_EXACT_K) -> List[bool]:
    """Split any selected ancestor of a near leaf down to that leaf.

    The near-leaf invariant is not optional and does not spend the
    coherence budget. A far cousin created by a split stays on the
    cut (it is still a valid partition).
    """
    Fc = list(selected)
    parents = parent_indices(nodes)
    changed = True
    while changed:
        changed = False
        for i, nd in enumerate(nodes):
            if not leaf_is_near(nd, p, near_k) or Fc[i]:
                continue
            # Walk up to the selected ancestor and split it.
            anc = parents[i]
            while anc >= 0 and not Fc[anc]:
                anc = parents[anc]
            if anc < 0:
                continue
            parent = nodes[anc]
            if parent.left < 0 or parent.right < 0:
                continue
            Fc[anc] = False
            Fc[parent.left] = True
            Fc[parent.right] = True
            changed = True
    return Fc


def newly_selected(previous: Sequence[bool],
                   current: Sequence[bool]) -> List[int]:
    """The Δ-stream: nodes on the new cut that were not on the last one."""
    return [i for i, (was, now) in enumerate(zip(previous, current))
            if now and not was]


def is_valid_cut(nodes: Sequence[BVHNode],
                 selected: Sequence[bool]) -> bool:
    """Every root-to-leaf path hits exactly one selected node."""
    if not nodes:
        return True
    if len(selected) != len(nodes):
        return False

    def walk(i, seen):
        if i < 0:
            return True
        hit = seen or selected[i]
        if seen and selected[i]:
            return False
        nd = nodes[i]
        if nd.part_idx >= 0:
            return hit
        return walk(nd.left, hit) and walk(nd.right, hit)

    return walk(0, False)


@dataclass
class LodCut:
    """One step of the coherence-constrained cut."""
    selected: List[bool]
    t_map: List[int]
    delta: List[int]
    budget: int
    budget_used: int
    forced_near: int = 0


@dataclass
class CoherenceLod:
    """Stateful UltraMesh adjuster over one TLAS.

    Start from the shipping all-leaves cut. Each :meth:`step` moves
    toward the desired cut for ``p``, far nodes first, then forces
    every near leaf onto the cut.
    """
    nodes: List[BVHNode]
    budget: int = DEFAULT_COH_BUDGET
    near_k: float = BVH_EXACT_K
    selected: Optional[List[bool]] = None
    last_delta: List[int] = field(default_factory=list)

    def __post_init__(self):
        if self.budget < 0:
            raise ValueError(f'coherence budget must be >= 0, '
                             f'not {self.budget!r}')
        if self.selected is None:
            self.selected = all_leaves_selected(self.nodes)

    def desired(self, p) -> List[bool]:
        return desired_selection(self.nodes, p, self.near_k)

    def step(self, p) -> LodCut:
        previous = list(self.selected)
        desired = self.desired(p)
        adjusted = adjust_selection(self.nodes, previous, desired,
                                    budget=self.budget)
        far_new = newly_selected(previous, adjusted)
        forced = force_near_leaves(self.nodes, adjusted, p, self.near_k)
        near_new = [i for i in newly_selected(adjusted, forced)
                    if i not in far_new]
        self.selected = forced
        self.last_delta = newly_selected(previous, forced)
        return LodCut(
            selected=list(self.selected),
            t_map=transition_map(self.nodes, previous, desired),
            delta=list(self.last_delta),
            budget=self.budget,
            budget_used=len(far_new),
            forced_near=len(near_new),
        )
