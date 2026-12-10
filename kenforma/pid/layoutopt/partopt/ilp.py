# SPDX-License-Identifier: AGPL-3.0-only
"""Exact ILP of the partition objective (scipy.optimize.milp / HiGHS): the optimality reference.

z[u, s] binary; c[e] >= z[u, s] - z[v, s] (cut cost); f[key] >= z[u, s] + z[v, t] - 1 for every
(edge, sheet combo) whose routed stroke makes boundary crossing ``key``; load_s within
[floor_s, cap_s]; m[u] >= 1 - z[u, cur_u]; locality cost is linear in z.
"""

from __future__ import annotations

import numpy as np
import scipy.sparse as sp
from scipy.optimize import Bounds, LinearConstraint, milp


def solve_ilp(pb, time_limit: float = 60.0, mip_rel_gap: float = 1e-6) -> dict:
    S, K = len(pb.area), len(pb.sheets)
    w = pb.cfg['weights']
    nz = S * K
    E = len(pb.eu)
    combos = []  # (k, s, t, keys)
    keys: dict[int, int] = {}
    for k in range(E):
        u, v = pb.eu[k], pb.ev[k]
        for s in sorted(pb.allowed[u]):
            for t in sorted(pb.allowed[v]):
                if u == v and s != t:
                    continue
                ks = pb.events(k, s, t)
                if ks:
                    combos.append((k, s, t, ks))
                    for x in ks:
                        keys.setdefault(x, nz + E + len(keys))
    base_m = nz + E + len(keys)
    N = base_m + S
    cobj = np.zeros(N)
    for i in range(S):
        for s in range(K):
            cobj[i * K + s] = pb.loc_cost[i][s]
    for k in range(E):
        if pb.eu[k] != pb.ev[k]:
            cobj[nz + k] = pb.ecost[k]
    for _, j in keys.items():
        cobj[j] = w['flag']
    for i in range(S):
        cobj[base_m + i] = pb.move_cost[i]
    lb = np.zeros(N)
    ub = np.ones(N)
    integrality = np.zeros(N)
    integrality[:nz] = 1
    for i in range(S):
        for s in range(K):
            if s not in pb.allowed[i]:
                ub[i * K + s] = 0
    rows, cols, vals, rlo, rhi = [], [], [], [], []
    r = 0

    def add(ent, lo, hi):
        nonlocal r
        for c, v in ent:
            rows.append(r)
            cols.append(c)
            vals.append(v)
        rlo.append(lo)
        rhi.append(hi)
        r += 1

    for i in range(S):
        add([(i * K + s, 1.0) for s in range(K)], 1.0, 1.0)
    for s in range(K):
        hi = pb.cap[s] if pb.cap[s] < 1e17 else np.inf
        add([(i * K + s, pb.area[i]) for i in range(S)], pb.floor[s], hi)
    for k in range(E):
        u, v = pb.eu[k], pb.ev[k]
        if u == v:
            continue
        for s in range(K):
            add([(nz + k, 1.0), (u * K + s, -1.0), (v * K + s, 1.0)], 0.0, np.inf)
            add([(nz + k, 1.0), (v * K + s, -1.0), (u * K + s, 1.0)], 0.0, np.inf)
    for (k, s, t, ks) in combos:
        u, v = pb.eu[k], pb.ev[k]
        for x in ks:
            if u == v:
                add([(keys[x], 1.0), (u * K + s, -1.0)], 0.0, np.inf)
            else:
                add([(keys[x], 1.0), (u * K + s, -1.0), (v * K + t, -1.0)], -1.0, np.inf)
    for i in range(S):
        add([(base_m + i, 1.0), (i * K + pb.cur[i], 1.0)], 1.0, np.inf)
    A = sp.csr_matrix((vals, (rows, cols)), shape=(r, N))
    res = milp(c=cobj, constraints=LinearConstraint(A, rlo, rhi), integrality=integrality,
               bounds=Bounds(lb, ub), options={'time_limit': time_limit, 'mip_rel_gap': mip_rel_gap, 'disp': False})
    out = {'status': int(res.status), 'message': res.message, 'obj': None,
           'bound': getattr(res, 'mip_dual_bound', None), 'gap': getattr(res, 'mip_gap', None)}
    if res.x is not None:
        z = res.x[:nz].reshape(S, K)
        out['assign'] = [int(np.argmax(z[i])) for i in range(S)]
        out['obj'] = float(res.fun)
    return out
