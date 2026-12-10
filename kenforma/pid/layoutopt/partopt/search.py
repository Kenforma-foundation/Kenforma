# SPDX-License-Identifier: AGPL-3.0-only
"""Spectral recursive bisection, Fiduccia-Mattheyses / swap / cluster refinement and seeded ILS."""

from __future__ import annotations

import itertools
import random

import numpy as np

from kenforma.pid.layoutopt.partopt.state import State


# ------------------------------------------------------------------ spectral
def spec_weights(pb) -> dict[tuple[int, int], float]:
    """Pairwise spectral weight: cut cost plus the flag price shared over the line's edges."""
    wf = pb.cfg['weights']['flag']
    per_line: dict[int, int] = {}
    for L in pb.eline:
        per_line[L] = per_line.get(L, 0) + 1
    W: dict[tuple[int, int], float] = {}
    for k in range(len(pb.eu)):
        a, b = sorted((pb.eu[k], pb.ev[k]))
        if a == b:
            continue
        w = pb.ecost[k] + wf / per_line[pb.eline[k]]
        W[(a, b)] = W.get((a, b), 0.0) + w
    return W


def fiedler(nodes, W, left_pin, right_pin) -> dict[int, float]:
    """Second eigenvector of the contracted Laplacian on ``nodes``; pinned sets merged into two terminals.

    Orientation: terminal L < terminal R. Deterministic (dense eigh, sorted nodes)."""
    nodes = sorted(nodes)
    idx: dict[int, int] = {}
    for n in nodes:
        if n not in left_pin and n not in right_pin:
            idx[n] = len(idx)
    tL = len(idx) if left_pin else None
    if left_pin:
        for n in left_pin:
            idx[n] = tL
    tR = None
    m = max(idx.values()) + 1 if idx else 0
    if right_pin:
        tR = m
        for n in right_pin:
            idx[n] = tR
        m += 1
    if m < 2:
        return {n: 0.0 for n in nodes}
    lap = np.zeros((m, m))
    inset = set(nodes)
    for (a, b), w in W.items():
        if a in inset and b in inset:
            i, j = idx[a], idx[b]
            if i != j:
                lap[i, i] += w
                lap[j, j] += w
                lap[i, j] -= w
                lap[j, i] -= w
    # a vanishing uniform coupling keeps disconnected pieces non-degenerate and eigh deterministic
    lap += 1e-6 * (m * np.eye(m) - np.ones((m, m))) / m
    _, vecs = np.linalg.eigh(lap)
    f = vecs[:, 1]
    if tL is not None and tR is not None:
        if f[tL] > f[tR]:
            f = -f
    else:
        k = int(np.argmax(np.abs(f)))
        if f[k] < 0:
            f = -f
    return {n: float(f[idx[n]]) for n in nodes}


def sheet_tree(pb, assign):
    """Recursive bisection tree over sheets from the affinity of an assignment (ratio cut)."""
    K = len(pb.sheets)
    aff = np.zeros((K, K))
    for k in range(len(pb.eu)):
        s, t = assign[pb.eu[k]], assign[pb.ev[k]]
        if s != t:
            aff[s, t] += pb.ecost[k]
            aff[t, s] += pb.ecost[k]
    cap = [min(c, 1e15) for c in pb.cap]

    def split(ss, rank=0):
        ss = sorted(ss)
        if len(ss) == 1:
            return ss[0]
        best = []
        first, rest = ss[0], ss[1:]
        for r in range(0, len(rest)):
            for comb in itertools.combinations(rest, r):
                A = [first] + list(comb)
                B = [s for s in ss if s not in A]
                if not B:
                    continue
                cut = sum(aff[a, b] for a in A for b in B)
                ratio = cut / (sum(cap[a] for a in A) * sum(cap[b] for b in B) or 1.0)
                best.append((ratio, A, B))
        best.sort(key=lambda x: (x[0], x[1]))
        _, A, B = best[min(rank, len(best) - 1)]
        return (split(A), split(B))

    return split(list(range(K)), 0), split


def tree_alt(pb, assign, rank):
    _, split = sheet_tree(pb, assign)
    return split(list(range(len(pb.sheets))), rank)


def _leaves(t):
    return [t] if isinstance(t, int) else _leaves(t[0]) + _leaves(t[1])


def spectral_partition(pb, tree, W=None) -> list[int]:
    """Recursive bisection following ``tree``; pins and eligibility force sides; the sweep cut minimises
    the cut weight subject to side capacities (area)."""
    W = W or spec_weights(pb)
    S = len(pb.area)
    assign: list[int] = [0] * S
    adjw: dict[int, list[tuple[int, float]]] = {}
    for (a, b), w in W.items():
        adjw.setdefault(a, []).append((b, w))
        adjw.setdefault(b, []).append((a, w))

    def rec(nodes, t):
        if isinstance(t, int):
            for n in nodes:
                assign[n] = t
            return
        Ls, Rs = set(_leaves(t[0])), set(_leaves(t[1]))
        capL = sum(pb.cap[s] for s in Ls)
        capR = sum(pb.cap[s] for s in Rs)
        left, right, free = set(), set(), []
        for n in nodes:
            al = pb.allowed[n]
            inL, inR = bool(al & Ls), bool(al & Rs)
            if inL and not inR:
                left.add(n)
            elif inR and not inL:
                right.add(n)
            elif inL and inR:
                free.append(n)
            else:
                raise ValueError('no allowed sheet in this subtree')
        f = fiedler(nodes, W, left, right)
        order = sorted(free, key=lambda n: (f[n], n))
        inset = set(nodes)
        aL0 = sum(pb.area[n] for n in left)
        aR0 = sum(pb.area[n] for n in right)
        aF = sum(pb.area[n] for n in free)
        side = {n: 0 for n in left}
        side.update({n: 1 for n in right})
        for n in free:
            side[n] = 1
        cur_cut = 0.0
        for (a_, b_), w in W.items():
            if a_ in inset and b_ in inset and side[a_] != side[b_]:
                cur_cut += w
        best = None
        aLs = aL0
        for i in range(len(order) + 1):
            aRs = aR0 + aF - (aLs - aL0)
            over = max(0.0, aLs - capL) + max(0.0, aRs - capR)
            key = (round(over, 6), round(cur_cut, 9), i)
            if best is None or key < best:
                best = key
            if i < len(order):
                n = order[i]
                for (b_, w) in adjw.get(n, ()):
                    if b_ in inset:
                        cur_cut += -w if side[b_] == 0 else w  # n flips side 1 -> 0
                side[n] = 0
                aLs += pb.area[n]
        i = best[2]
        rec(sorted(left | set(order[:i])), t[0])
        rec(sorted(right | set(order[i:])), t[1])

    rec(list(range(S)), tree)
    return assign


# ------------------------------------------------------------------ refinement
def _try(st, i, s) -> float:
    o = st.search_obj()
    old = st.a[i]
    st.move(i, s)
    d = st.search_obj() - o
    st.move(i, old)
    return d


def _free(pb):
    return [i for i in range(len(pb.area)) if len(pb.allowed[i]) > 1]


def fm_pass(st, max_moves=None) -> float:
    """One Fiduccia-Mattheyses pass: apply the best (possibly uphill) unlocked move, lock the node,
    roll back to the best prefix. Returns the improvement."""
    pb = st.pb
    free = _free(pb)
    locked: set[int] = set()
    hist = []
    base = st.search_obj()
    best, best_len = base, 0
    for _ in range(max_moves or len(free)):
        cand = None
        for i in free:
            if i in locked:
                continue
            for s in sorted(pb.allowed[i]):
                if s == st.a[i]:
                    continue
                key = (_try(st, i, s), i, s)
                if cand is None or key < cand:
                    cand = key
        if cand is None:
            break
        _, i, s = cand
        hist.append((i, st.a[i]))
        st.move(i, s)
        locked.add(i)
        cur = st.search_obj()
        if cur < best - 1e-12:
            best, best_len = cur, len(hist)
    for (i, old) in reversed(hist[best_len:]):
        st.move(i, old)
    return base - best


def swap_pass(st) -> float:
    """Greedy pairwise swaps between sheets (capacity-tight cases single moves cannot reach)."""
    pb = st.pb
    free = _free(pb)
    improved = 0.0
    for ai in range(len(free)):
        for bi in range(ai + 1, len(free)):
            i, j = free[ai], free[bi]
            si, sj = st.a[i], st.a[j]
            if si == sj or sj not in pb.allowed[i] or si not in pb.allowed[j]:
                continue
            o = st.search_obj()
            st.move(i, sj)
            st.move(j, si)
            d = st.search_obj() - o
            if d < -1e-9:
                improved += -d
            else:
                st.move(j, sj)
                st.move(i, si)
    return improved


def cluster_pass(st) -> float:
    """Group moves FM cannot see one node at a time: (i) all free supernodes of one line to one sheet,
    (ii) a free supernode with its free neighbours that share its sheet."""
    pb = st.pb

    def free(i):
        return len(pb.allowed[i]) > 1

    line_nodes: dict[int, set[int]] = {}
    for k, L in enumerate(pb.eline):
        for i in (pb.eu[k], pb.ev[k]):
            line_nodes.setdefault(L, set()).add(i)
    sets = [sorted(i for i in line_nodes[L] if free(i)) for L in sorted(line_nodes)]
    for i in range(len(pb.area)):
        if not free(i):
            continue
        ball = {i}
        for k in pb.adj[i]:
            j = pb.ev[k] if pb.eu[k] == i else pb.eu[k]
            if free(j) and st.a[j] == st.a[i]:
                ball.add(j)
        if len(ball) > 1:
            sets.append(sorted(ball))
    gain = 0.0
    for grp in sets:
        if len(grp) < 2:
            continue
        for s in range(st.K):
            if any(s not in pb.allowed[i] for i in grp) or all(st.a[i] == s for i in grp):
                continue
            o = st.search_obj()
            old = [(i, st.a[i]) for i in grp]
            for i in grp:
                st.move(i, s)
            d = st.search_obj() - o
            if d < -1e-9:
                gain += -d
            else:
                for i, a in reversed(old):
                    st.move(i, a)
    return gain


def refine(st, max_rounds=30) -> list[tuple]:
    log = []
    for r in range(max_rounds):
        g1 = fm_pass(st)
        g2 = swap_pass(st)
        g3 = cluster_pass(st)
        log.append((r, round(g1, 4), round(g2, 4), round(g3, 4)))
        if g1 + g2 + g3 < 1e-9:
            break
    return log


def repair_capacity(pb, assign) -> list[int]:
    """Greedy: while a sheet overflows, move the cheapest free supernode out (deterministic)."""
    st = State(pb, assign)
    for _ in range(10 * len(assign)):
        over = [k for k in range(st.K) if st.load[k] > pb.cap[k] + 1e-9]
        if not over:
            break
        k = over[0]
        best = None
        for i in range(len(assign)):
            if st.a[i] != k or len(pb.allowed[i]) < 2:
                continue
            for s in sorted(pb.allowed[i]):
                if s != k and st.load[s] + pb.area[i] <= pb.cap[s] + 1e-9:
                    d = _try(st, i, s)
                    if best is None or (d, i, s) < best:
                        best = (d, i, s)
        if best is None:
            break
        st.move(best[1], best[2])
    return st.a


# ------------------------------------------------------------------ iterated local search
def ils(st, iters=80, kick=3, seed=12345):
    """Perturb ``kick`` free supernodes to random allowed sheets, refine, keep if better. Fixed seed."""
    rng = random.Random(seed)
    pb = st.pb
    free = _free(pb)
    best = State(pb, st.a)
    best_obj = best.search_obj()
    hist = []
    if not free:
        return best, hist
    for it in range(iters):
        cand = State(pb, best.a)
        for i in rng.sample(free, min(kick, len(free))):
            cand.move(i, rng.choice(sorted(pb.allowed[i])))
        refine(cand, max_rounds=8)
        o = cand.search_obj()
        if o < best_obj - 1e-9:
            best, best_obj = cand, o
            hist.append((it, round(best.objective(), 4)))
    return best, hist
