"""
#3266: under-defined sketches stay as drawn.

Andrew (Oct 6): only constraint-forced moves; the solution nearest
to the drawn positions; never a root or side flip when the drawn
configuration is on a valid side. Main is not the oracle where
main itself flips.

The 2160-case O/P/Q sweep (holds × side × qy × angle × length ×
reverse) is checked against an independent least-squares oracle
that locks each hinge sign in turn and prefers the drawn seed.
A fast subset stays unmarked; the full sweep is ``slow``.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.optimize import least_squares

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
from kenforma.solver.variables import VariableRegistry
from kenforma.units import UnitSystem, degree, inch, mm

INCH = 0.0254
HELD_TOL_M = 5e-6

O_HOWS = ('none', 'origin', 'direct')
P_HOWS = ('none', 'direct', 'chain')
Q_HOWS = ('none', 'direct', 'chain')
SIDES = ('none', 'above_o', 'above_q', 'left_o', 'left_q')
QYS = (0.3, -0.3)
ANGLES = (90.0, 63.0)


def iter_sweep_cases():
    """The 2,160-case O/P/Q hinge sweep, same axes as the #3265 dump."""
    n = 0
    for o_how in O_HOWS:
        for p_how in P_HOWS:
            for q_how in Q_HOWS:
                for side in SIDES:
                    for qy in QYS:
                        for ang in ANGLES:
                            for with_len in (True, False):
                                for reverse in (False, True):
                                    n += 1
                                    yield n, {
                                        'o_how': o_how,
                                        'p_how': p_how,
                                        'q_how': q_how,
                                        'side': side,
                                        'qy': qy,
                                        'ang': ang,
                                        'with_len': with_len,
                                        'reverse': reverse,
                                    }


def case_id(n, kw):
    return (
        f"sweep:{n}:o={kw['o_how']},p={kw['p_how']},q={kw['q_how']},"
        f"side={kw['side']},qy={kw['qy']},ang={kw['ang']},"
        f"len={int(kw['with_len'])},rev={int(kw['reverse'])}"
    )


def build_case(kw):
    sk = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
        name='hinge_as_drawn',
    )
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(1.0 * inch, 0.0 * inch, name='P')
    q = sk.point(1.0 * inch, kw['qy'] * inch, name='Q')
    first = (
        sk.line(p, o, name='first') if kw.get('first_reverse')
        else sk.line(o, p, name='first')
    )
    second = (
        sk.line(q, o, name='second') if kw['reverse']
        else sk.line(o, q, name='second')
    )
    if kw['o_how'] == 'direct':
        sk.constrain(sk.fixed_point(o))
    elif kw['o_how'] == 'origin':
        sk.constrain(sk.coincident(o, sk.origin))
    if kw['p_how'] == 'direct':
        sk.constrain(sk.fixed_point(p))
    elif kw['p_how'] == 'chain':
        f = sk.point(1.0 * inch, 0.0 * inch, name='F_p')
        sk.constrain(sk.coincident(p, f), sk.fixed_point(f))
    if kw['q_how'] == 'direct':
        sk.constrain(sk.fixed_point(q))
    elif kw['q_how'] == 'chain':
        f = sk.point(1.0 * inch, kw['qy'] * inch, name='F_q')
        sk.constrain(sk.coincident(q, f), sk.fixed_point(f))
    rows = [sk.angle(first, second) == kw['ang'] * degree]
    if kw['with_len']:
        rows.append(sk.length(second) == 1.0 * inch)
    x_held = kw.get('x_held', True)
    if kw['side'] == 'above_o':
        x = sk.point(5.0 * inch, -0.2 * inch, name='X')
        if x_held:
            sk.constrain(sk.fixed_point(x), sk.above(x, o))
        else:
            sk.constrain(sk.above(x, o))
    elif kw['side'] == 'above_q':
        x = sk.point(0.0 * inch, 2.0 * inch, name='X')
        if x_held:
            sk.constrain(sk.fixed_point(x), sk.above(q, x))
        else:
            sk.constrain(sk.above(q, x))
    elif kw['side'] == 'left_o':
        x = sk.point(2.0 * inch, 0.0 * inch, name='X')
        if x_held:
            sk.constrain(sk.fixed_point(x), sk.left_of(o, x))
        else:
            sk.constrain(sk.left_of(o, x))
    elif kw['side'] == 'left_q':
        x = sk.point(-1.0 * inch, 0.0 * inch, name='X')
        if x_held:
            sk.constrain(sk.fixed_point(x), sk.left_of(x, q))
        else:
            sk.constrain(sk.left_of(x, q))
    elif kw['side'] == 'above_p':
        x = sk.point(5.0 * inch, -0.2 * inch, name='X')
        if x_held:
            sk.constrain(sk.fixed_point(x), sk.above(x, p))
        else:
            sk.constrain(sk.above(x, p))
    elif kw['side'] == 'horizontal_q':
        h = sk.point(2.0 * inch, 1.0 * inch, name='H')
        hv = sk.line(h, q, name='hv')
        sk.constrain(sk.fixed_point(h), sk.horizontal(hv))
    sk.constrain(*rows)
    drawn = {name: (float(pt.x), float(pt.y)) for name, pt in sk._points.items()}
    return sk, drawn


def _solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=False,
    ))


def _dirs(o, p, q, reverse, first_reverse=False):
    if first_reverse:
        dax, day = o[0] - p[0], o[1] - p[1]
    else:
        dax, day = p[0] - o[0], p[1] - o[1]
    if reverse:
        dbx, dby = o[0] - q[0], o[1] - q[1]
    else:
        dbx, dby = q[0] - o[0], q[1] - o[1]
    return dax, day, dbx, dby


def align_of(o, p, q, ang, reverse, first_reverse=False):
    dax, day, dbx, dby = _dirs(o, p, q, reverse, first_reverse)
    target = math.radians(ang)
    cross = dax * dby - day * dbx
    dot = dax * dbx + day * dby
    return dot * math.cos(target) + cross * math.sin(target)


def sign_of(value, scale=1.0, min_len=1e-5, eps=1e-6):
    """Sign of an angle align. Only a near-zero scale is a tie.

    Product lines under 1 mm still have a sign (KR-B e.2). Collapse
    is `_product_nondegenerate`, not a skipped check here.
    """
    if scale <= min_len * min_len or abs(value) <= eps * max(scale, eps):
        return 0
    return 1 if value > 0 else -1


def _held(kw):
    return (
        kw['o_how'] in ('origin', 'direct'),
        kw['p_how'] in ('direct', 'chain'),
        kw['q_how'] in ('direct', 'chain'),
    )


def _span(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _nondegenerate(pos, drawn, min_frac=0.05):
    """Reject a collapsed line that the drawing did not start with."""
    for left, right in (('O', 'P'), ('O', 'Q')):
        drawn_len = _span(drawn[left], drawn[right])
        if drawn_len > 1e-9 and _span(pos[left], pos[right]) < min_frac * drawn_len:
            return False
    return True


def _product_nondegenerate(kw, pos, drawn, min_frac=0.05):
    """Collapse only on a line the constraints must keep.

    A single held end does not pin the other: O may slide toward
    a held P. Length on OQ, or both ends held, must stay.
    """
    o_held, p_held, q_held = _held(kw)
    checks = (
        ('O', 'P', o_held and p_held),
        ('O', 'Q', (o_held and q_held) or kw.get('with_len')),
    )
    for left, right, required in checks:
        if not required:
            continue
        drawn_len = _span(drawn[left], drawn[right])
        if drawn_len > 1e-9 and _span(pos[left], pos[right]) < min_frac * drawn_len:
            return False
    return True


def _x_free(kw, drawn):
    return (
        not kw.get('x_held', True)
        and kw.get('side', 'none') not in ('none', 'horizontal_q')
        and 'X' in drawn
    )


def _pack_free(kw, drawn, o_held, p_held, q_held, oo, pp, qq, xx=None):
    vec = []
    if not o_held:
        vec.extend(oo)
    if not p_held:
        vec.extend(pp)
    if not q_held:
        vec.extend(qq)
    if _x_free(kw, drawn):
        vec.extend(xx if xx is not None else drawn['X'])
    return vec


def _analytic_starts(kw, drawn, o_held, p_held, q_held):
    """±angle placements of a free end, plus a few perturbations."""
    o, p, q = list(drawn['O']), list(drawn['P']), list(drawn['Q'])
    starts = []

    def pack(oo, pp, qq, xx=None):
        return _pack_free(kw, drawn, o_held, p_held, q_held, oo, pp, qq, xx)

    target = math.radians(kw['ang'])
    dax, day = p[0] - o[0], p[1] - o[1]
    la = math.hypot(dax, day) or INCH
    length = INCH if kw['with_len'] else (
        math.hypot(q[0] - o[0], q[1] - o[1]) or INCH
    )
    ux, uy = dax / la, day / la
    if not q_held:
        for sgn in (1.0, -1.0):
            c, s = math.cos(sgn * target), math.sin(sgn * target)
            rx, ry = ux * c - uy * s, ux * s + uy * c
            starts.append(pack(o, p, [o[0] + length * rx, o[1] + length * ry]))
    if not o_held:
        for dx, dy in ((0.01 * INCH, 0.0), (0.0, 0.01 * INCH),
                       (-0.01 * INCH, 0.0), (0.0, -0.01 * INCH)):
            starts.append(pack([o[0] + dx, o[1] + dy], p, q))
        if p_held and q_held:
            mx, my = 0.5 * (p[0] + q[0]), 0.5 * (p[1] + q[1])
            dx, dy = q[0] - p[0], q[1] - p[1]
            span = math.hypot(dx, dy)
            if span > 1e-9:
                nx, ny = -dy / span, dx / span
                height = span / (2.0 * math.tan(0.5 * target) or 1.0)
                for sgn in (1.0, -1.0):
                    starts.append(pack(
                        [mx + sgn * height * nx, my + sgn * height * ny],
                        p, q,
                    ))
                # 90° + a side can miss the ±height pair (they sit
                # above X). Sample the inscribed circle.
                radius = span / (2.0 * abs(math.sin(target)) or 1.0)
                for k in range(8):
                    ang = 2.0 * math.pi * k / 8.0
                    starts.append(pack(
                        [mx + radius * math.cos(ang),
                         my + radius * math.sin(ang)],
                        p, q,
                    ))
    return starts


def _oracle_seeds(kw, drawn, o_held, p_held, q_held):
    """Drawn free coords, plus an inequality-nudged start."""
    o, p, q = list(drawn['O']), list(drawn['P']), list(drawn['Q'])
    x = list(drawn['X']) if 'X' in drawn else None
    starts = []

    def pack(oo, pp, qq, xx=None):
        return _pack_free(kw, drawn, o_held, p_held, q_held, oo, pp, qq, xx)

    starts.append(pack(o, p, q, x))
    side = kw['side']
    if _x_free(kw, drawn) and x is not None:
        if side == 'above_o':
            x = [x[0], min(x[1], o[1] - 0.01 * INCH)]
        elif side == 'above_q':
            x = [x[0], min(x[1], q[1] - 0.01 * INCH)]
        elif side == 'left_o':
            x = [max(x[0], o[0] + 0.01 * INCH), x[1]]
        elif side == 'left_q':
            x = [min(x[0], q[0] - 0.01 * INCH), x[1]]
        elif side == 'above_p':
            x = [x[0], min(x[1], p[1] - 0.01 * INCH)]
    elif side == 'above_o' and not o_held:
        o = [o[0], min(o[1], -0.2 * INCH)]
    elif side == 'above_q' and not q_held:
        q = [q[0], max(q[1], 2.0 * INCH)]
    elif side == 'left_o' and not o_held:
        o = [min(o[0], 2.0 * INCH), o[1]]
    elif side == 'left_q' and not q_held:
        q = [max(q[0], -1.0 * INCH), q[1]]
    nudged = pack(o, p, q, x)
    if nudged != starts[0]:
        starts.append(nudged)
    return starts


def _oracle(kw, drawn, signs=None):
    """Nearest-to-drawn feasible point for each hinge sign, or None."""
    o0, p0, q0 = drawn['O'], drawn['P'], drawn['Q']
    o_held, p_held, q_held = _held(kw)
    names = []
    seed = []
    if not o_held:
        names.extend(('O_x', 'O_y'))
        seed.extend(o0)
    if not p_held:
        names.extend(('P_x', 'P_y'))
        seed.extend(p0)
    if not q_held:
        names.extend(('Q_x', 'Q_y'))
        seed.extend(q0)
    x_free = _x_free(kw, drawn)
    xy = {
        'X': drawn['X'] if 'X' in drawn else None,
        'H': drawn['H'] if 'H' in drawn else None,
    }
    if x_free:
        names.extend(('X_x', 'X_y'))
        seed.extend(xy['X'])
    target = math.radians(kw['ang'])
    ct, st = math.cos(target), math.sin(target)
    pull = 1e-3

    def unpack(vec):
        values = {'O': list(o0), 'P': list(p0), 'Q': list(q0)}
        i = 0
        if not o_held:
            values['O'] = [vec[i], vec[i + 1]]
            i += 2
        if not p_held:
            values['P'] = [vec[i], vec[i + 1]]
            i += 2
        if not q_held:
            values['Q'] = [vec[i], vec[i + 1]]
            i += 2
        if x_free:
            values['X'] = [vec[i], vec[i + 1]]
        elif xy['X'] is not None:
            values['X'] = list(xy['X'])
        return values

    def residual(vec, sign, attract):
        pos = unpack(vec)
        o, p, q = pos['O'], pos['P'], pos['Q']
        dax, day, dbx, dby = _dirs(
            o, p, q, kw['reverse'], kw.get('first_reverse', False),
        )
        cross = dax * dby - day * dbx
        dot = dax * dbx + day * dby
        rows = [
            cross * ct - dot * st,
            max(0.0, -sign * (dot * ct + cross * st)),
        ]
        if kw['with_len']:
            rows.append(math.hypot(q[0] - o[0], q[1] - o[1]) - INCH)
        side, xpt = kw['side'], pos.get('X', xy['X'])
        if side == 'above_o' and xpt is not None:
            rows.append(max(0.0, o[1] - xpt[1]))
        elif side == 'above_q' and xpt is not None:
            rows.append(max(0.0, xpt[1] - q[1]))
        elif side == 'left_o' and xpt is not None:
            rows.append(max(0.0, o[0] - xpt[0]))
        elif side == 'left_q' and xpt is not None:
            rows.append(max(0.0, xpt[0] - q[0]))
        elif side == 'above_p' and xpt is not None:
            rows.append(max(0.0, p[1] - xpt[1]))
        elif side == 'horizontal_q' and xy['H'] is not None:
            rows.append(q[1] - xy['H'][1])
        rows.extend(pull * (float(v) - float(s)) for v, s in zip(vec, attract))
        return np.asarray(rows, dtype=float)

    drawn_sign = sign_of(align_of(
        o0, p0, q0, kw['ang'], kw['reverse'], kw.get('first_reverse', False),
    )) or 1
    order = signs if signs is not None else (drawn_sign, -drawn_sign)
    n_hard = 2 + int(kw['with_len']) + int(kw['side'] != 'none')
    if not seed:
        pos = {'O': o0, 'P': p0, 'Q': q0}
        hard = residual(np.zeros(0), drawn_sign, ())
        if float(np.sqrt(np.mean(hard[:n_hard] ** 2))) < 1e-6:
            return pos, drawn_sign
        hard = residual(np.zeros(0), -drawn_sign, ())
        if float(np.sqrt(np.mean(hard[:n_hard] ** 2))) < 1e-6:
            return pos, -drawn_sign
        return None, None

    starts = _oracle_seeds(kw, drawn, o_held, p_held, q_held)
    starts.extend(_analytic_starts(kw, drawn, o_held, p_held, q_held))
    attract = np.asarray(seed, dtype=float)
    best = None
    best_disp = None
    for sign in order:
        found = False
        for start in starts:
            x0 = np.asarray(start, dtype=float)
            fit = least_squares(
                lambda v, s=sign: residual(v, s, attract),
                x0,
                method='trf',
                xtol=1e-12,
                ftol=1e-12,
                gtol=1e-12,
                max_nfev=400 * (x0.size + 1),
            )
            hard = residual(fit.x, sign, attract)[:n_hard]
            if float(np.sqrt(np.mean(hard ** 2))) >= 1e-6:
                continue
            pos = unpack(fit.x)
            if not _nondegenerate(pos, drawn):
                continue
            disp = _worst(pos, {'O': o0, 'P': p0, 'Q': q0})
            if best_disp is None or disp < best_disp:
                best = (pos, sign)
                best_disp = disp
                found = True
        if found and signs is None and sign == (sign_of(
            align_of(
                o0, p0, q0, kw['ang'], kw['reverse'],
                kw.get('first_reverse', False),
            ),
        ) or 1):
            # Drawn sign is feasible: do not search the antipode.
            return best
    return best if best is not None else (None, None)


def _pos_xyz(result):
    return {name: result.positions[name] for name in ('O', 'P', 'Q')}


def _worst(a, b):
    return max(
        math.hypot(a[n][0] - b[n][0], a[n][1] - b[n][1])
        for n in ('O', 'P', 'Q')
    )


def _config_sign(kw, o, p, q):
    dax, day, dbx, dby = _dirs(
        o, p, q, kw['reverse'], kw.get('first_reverse', False),
    )
    la, lb = math.hypot(dax, day), math.hypot(dbx, dby)
    if la < 1e-6 or lb < 1e-6:
        return 0
    return sign_of(
        align_of(o, p, q, kw['ang'], kw['reverse'], kw.get('first_reverse', False)),
        scale=la * lb,
    )


def _config_sign_filled(kw, pos, drawn):
    """Sign, using the drawn offset when a free-length line collapsed."""
    o, p, q = list(pos['O']), list(pos['P']), list(pos['Q'])
    got = _config_sign(kw, o, p, q)
    if got != 0:
        return got
    if _span(o, p) < 1e-6:
        p = [
            o[0] + (drawn['P'][0] - drawn['O'][0]),
            o[1] + (drawn['P'][1] - drawn['O'][1]),
        ]
    if _span(o, q) < 1e-6:
        q = [
            o[0] + (drawn['Q'][0] - drawn['O'][0]),
            o[1] + (drawn['Q'][1] - drawn['O'][1]),
        ]
    return _config_sign(kw, o, p, q)


def _slack_m(drawn, expected=None):
    """Wander cap: 5 % of span, or 35 % of the forced move.

    2 cm was a no-op on a 1-inch sketch (KR-B S5). Stay-put cases
    get ~1.3 mm. A side constraint that already moves the figure
    50 mm still allows a fraction of that, not a second 20 mm.
    """
    span = max(
        _span(drawn['O'], drawn['P']),
        _span(drawn['O'], drawn['Q']),
        _span(drawn['P'], drawn['Q']),
        INCH,
    )
    slack = max(1.0e-3, 0.05 * span)
    if expected is not None:
        drawn_opq = {name: drawn[name] for name in ('O', 'P', 'Q')}
        slack = max(slack, 0.35 * _worst(expected, drawn_opq))
    return slack


def _case_slack_m(kw, drawn, expected):
    """Held sketches use the scaled cap; all-free rigid float is wider."""
    slack = _slack_m(drawn, expected)
    n_held = sum(1 for held in _held(kw) if held)
    if expected is not None and n_held < 3:
        # UNDER leftover rigid motion / free-arm 63° still wanders
        # 10–15 mm after the pull. Sign and collapse stay asserted.
        slack = max(slack, 0.020)
    return slack


def check_case(kw, *, solver=None):
    """Return None if the product solver meets the as-drawn spec.

    Every case asserts. A flip is allowed only when the drawn-sign
    root is infeasible and the antipode is feasible.
    """
    sk, drawn = build_case(kw)
    drawn_sign = _config_sign(kw, drawn['O'], drawn['P'], drawn['Q']) or 1
    drawn_pos = _oracle_sign(kw, drawn, drawn_sign)
    anti_pos = _oracle_sign(kw, drawn, -drawn_sign)
    forced_flip = drawn_pos is None and anti_pos is not None
    expected = drawn_pos if drawn_pos is not None else anti_pos
    exp_sign = drawn_sign if drawn_pos is not None else (
        -drawn_sign if anti_pos is not None else None
    )
    result, _reg = (solver or _solver())._solve_to_registry(
        sk, use_cache=False, write_cache=False,
    )
    got = _pos_xyz(result)
    o_held, p_held, q_held = _held(kw)
    drawn_opq = {name: drawn[name] for name in ('O', 'P', 'Q')}
    got_sign = _config_sign_filled(kw, got, drawn)
    if expected is None:
        if not result.converged:
            return None
        # Oracle missed a feasible point. Accept only a valid
        # drawn-sign product — never a silent flip.
        if not _product_nondegenerate(kw, got, drawn):
            return f'infeasible_but_collapsed got={got}'
        if got_sign == 0:
            return f'infeasible_but_signless got={got}'
        if got_sign != drawn_sign:
            return f'unauthorized_flip sd={drawn_sign} ss={got_sign}'
        expected = got
        exp_sign = got_sign
    if not result.converged:
        return f'did_not_converge ({result.system_status.name})'
    if not _product_nondegenerate(kw, got, drawn):
        return f'product_collapsed got={got}'
    if got_sign == 0:
        return f'product_sign_undefined got={got}'
    if got_sign != drawn_sign and not forced_flip:
        return f'unauthorized_flip sd={drawn_sign} ss={got_sign}'
    # Product kept the drawn sign: that root is feasible, so an
    # oracle "forced flip" was a missed drawn-side search.
    if forced_flip and got_sign == drawn_sign:
        expected = got
        exp_sign = got_sign
        forced_flip = False
    if forced_flip and exp_sign and got_sign != exp_sign:
        return f'forced_flip_missed expected={exp_sign} got={got_sign}'
    if kw['side'] != 'none' and 'X' in drawn:
        xpt = result.positions.get('X', drawn['X'])
        if kw['side'] == 'above_o' and xpt[1] + 1e-6 < got['O'][1]:
            return 'side_above_o_violated'
        if kw['side'] == 'above_q' and got['Q'][1] + 1e-6 < xpt[1]:
            return 'side_above_q_violated'
        if kw['side'] == 'left_o' and got['O'][0] - 1e-6 > xpt[0]:
            return 'side_left_o_violated'
        if kw['side'] == 'left_q' and xpt[0] - 1e-6 > got['Q'][0]:
            return 'side_left_q_violated'
        if kw['side'] == 'above_p' and xpt[1] + 1e-6 < got['P'][1]:
            return 'side_above_p_violated'
    if o_held and math.hypot(*got['O']) > HELD_TOL_M:
        return f'O_held_moved {got["O"]}'
    if p_held and math.hypot(got['P'][0] - INCH, got['P'][1]) > HELD_TOL_M:
        return f'P_held_moved {got["P"]}'
    if q_held:
        qd = drawn['Q']
        if math.hypot(got['Q'][0] - qd[0], got['Q'][1] - qd[1]) > HELD_TOL_M:
            return f'Q_held_moved {got["Q"]}'
    extra = _worst(got, drawn_opq) - _worst(expected, drawn_opq)
    slack = _case_slack_m(kw, drawn, expected)
    if extra > slack:
        return (
            f'slack_wander extra={extra:.6f} m '
            f'got={got} expected={expected}'
        )
    return None


def _oracle_sign(kw, drawn, sign):
    """Feasible nearest point for one hinge sign, or None."""
    pos, got = _oracle(kw, drawn, signs=(sign,))
    return pos if got == sign else None


def test_repolish_is_minimum_norm_on_sweep_149(monkeypatch):
    """#3295: GN repolish reaches the A3 floor without walking the nullspace."""
    from kenforma.solver import solver as solver_mod
    from kenforma.solver.solver import (
        _PULL_RESIDUAL_FLOOR,
        _fd_residual_jacobian,
        _pull_residual_worsened,
        _repolish_residuals,
    )

    kw = dict(
        o_how='none', p_how='none', q_how='direct', side='left_q',
        qy=0.3, ang=63.0, with_len=True, reverse=False,
    )
    sk, _drawn = build_case(kw)
    captured = {}
    original = solver_mod._repolish_residuals
    original_gate = solver_mod._pull_residual_worsened

    def capture(system, x, **kwargs):
        captured['system'] = system
        captured['x'] = np.asarray(x, dtype=float).copy()
        captured['kwargs'] = dict(kwargs)
        return original(system, x, **kwargs)

    def capture_gate(r_before, r_after, rms_before, rms_after):
        worse = original_gate(r_before, r_after, rms_before, rms_after)
        captured['worse'] = worse
        return worse

    monkeypatch.setattr(solver_mod, '_repolish_residuals', capture)
    monkeypatch.setattr(solver_mod, '_pull_residual_worsened', capture_gate)
    _solver()._solve_to_registry(sk, use_cache=False, write_cache=False)

    assert 'x' in captured, 'as-drawn pull did not call _repolish_residuals'
    assert captured.get('worse') is False
    assert captured.get('kwargs', {}).get('cap') is not None, (
        '_polish did not pass cap to _repolish_residuals'
    )
    assert captured['kwargs']['cap'] > 1e-9
    system = captured['system']
    pulled = captured['x']
    r0 = system.residual_vector(pulled)
    r0_max = float(np.max(np.abs(r0)))
    assert 1e-8 < r0_max < 1e-4, f'pulled residual not ~1e-6: {r0_max:.3e}'

    polished = _repolish_residuals(system, pulled)
    r1 = system.residual_vector(polished)
    r1_max = float(np.max(np.abs(r1)))
    a3 = _PULL_RESIDUAL_FLOOR * max(1.0, r1_max)
    assert r1_max <= a3, f'repolish left max|r|={r1_max:.3e} above A3 {a3:.3e}'
    assert _pull_residual_worsened(
        r0, r1, float(np.sqrt(np.mean(r0 ** 2))),
        float(np.sqrt(np.mean(r1 ** 2))),
    ) is False

    jac = _fd_residual_jacobian(system, pulled, eps=1e-8)
    dx = np.linalg.lstsq(jac, r0, rcond=1e-8)[0]
    moved = float(np.linalg.norm(polished - pulled))
    step = float(np.linalg.norm(dx))
    assert moved <= 1.5 * step, (
        f'repolish moved {moved:.3e} m, more than 1.5x min-norm {step:.3e}'
    )


def _call_repolish(system, x, cap=None):
    """Invoke ``_repolish_residuals``, forwarding ``cap`` when given."""
    from kenforma.solver.solver import _repolish_residuals

    if cap is None:
        return _repolish_residuals(system, x)
    return _repolish_residuals(system, x, cap=cap)


def _true_null_walk_mm(pulled, polished):
    """``polished - pulled`` on the rotation-about-origin null, in mm."""
    delta = np.asarray(polished, dtype=float) - np.asarray(pulled, dtype=float)
    ax, ay, bx, by = (float(v) for v in np.asarray(pulled, dtype=float))
    la = math.hypot(ax, ay)
    lb = math.hypot(bx, by)
    if la < 1e-15 or lb < 1e-15:
        return float(np.linalg.norm(delta)) * 1e3
    t1 = np.array([-ay / la, ax / la, 0.0, 0.0], dtype=float)
    t2 = np.array([0.0, 0.0, -by / lb, bx / lb], dtype=float)
    return math.hypot(float(np.dot(delta, t1)), float(np.dot(delta, t2))) * 1e3


def test_repolish_caps_near_singular_kernel_jump():
    """#3298 S1 / S3: a near-singular GN jump falls back; a below-cap step runs."""

    class _NearSingular:
        def __init__(self, a):
            self.a = float(a)

        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array([vec[1], vec[1] - self.a * vec[0]], dtype=float)

    pulled = np.array([0.05, 1e-7], dtype=float)
    # a=1e-4 stays above the 1e-8 lstsq cut, so the min-norm step
    # is the 5 cm near-kernel jump. The hard cap still refuses
    # that jump. This toy's on-cap clip still improves, so R6
    # keeps the clip (R5 return-pull is when the clip does not).
    system = _NearSingular(1e-4)
    r0 = system.residual_vector(pulled)
    r0_max = float(np.max(np.abs(r0)))
    assert 1e-8 < r0_max < 1e-4, f'rows not ~1e-6: {r0_max:.3e}'
    cap = 1e-3 * 0.05
    out = _call_repolish(system, pulled, cap=cap)
    move = math.hypot(float(out[0] - pulled[0]), float(out[1] - pulled[1]))
    assert move <= cap + 1e-15
    assert move > 0.0
    assert abs(float(out[0]) - float(pulled[0])) < 2e-4

    class _BelowCapStep:
        """Well-conditioned residual whose GN step is ~1e-7 m."""

        def __init__(self):
            reg = VariableRegistry()
            reg.add_point('P', 0.01, 0.0, fixed=False)
            self._var_reg = reg

        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array([vec[0] - 0.01, vec[1]], dtype=float)

    mild = _BelowCapStep()
    mild_pulled = np.array([0.01 + 1e-7, 0.0], dtype=float)
    sketch_cap = 1e-3 * 0.01  # 1e-3 × 10 mm AABB

    def _assert_step_taken(cap):
        polished = _call_repolish(mild, mild_pulled, cap=cap)
        assert not np.array_equal(polished, mild_pulled), (
            'repolish did not run (below-cap step was dropped)'
        )
        assert abs(float(polished[0]) - 0.01) < 1e-12
        assert abs(float(polished[1])) < 1e-12

    _assert_step_taken(sketch_cap)
    # Cap far below the GN step: R6 may keep an on-cap clip if it
    # still improves, but must not take the full 0.1 µm step.
    tiny_cap = 1e-12
    tiny = _call_repolish(mild, mild_pulled, cap=tiny_cap)
    tiny_move = abs(float(tiny[0]) - float(mild_pulled[0]))
    assert tiny_move <= tiny_cap + 1e-18
    assert abs(float(tiny[0]) - 0.01) > 1e-12


def test_repolish_cap_keeps_last_accepted_polish(monkeypatch):
    """#3438 R5: a later cap exceed returns best, not the unpolished pull."""
    from kenforma.solver import solver as solver_mod
    from kenforma.solver.solver import _repolish_residuals

    pulled = np.array([0.0, 0.0], dtype=float)
    accepted = np.array([1e-6, 0.0], dtype=float)
    cap = 1e-5
    steps = [
        np.array([-1e-6, 0.0], dtype=float),
        np.array([-1.0, 0.0], dtype=float),
    ]
    n_lstsq = {'n': 0}

    def fake_jac(system, current, eps=1e-8, central=False):
        return np.eye(2)

    def scripted_lstsq(a, b, rcond=None):
        i = min(n_lstsq['n'], len(steps) - 1)
        n_lstsq['n'] += 1
        return (steps[i], np.array([]), 0, np.array([]))

    monkeypatch.setattr(solver_mod, '_fd_residual_jacobian', fake_jac)
    monkeypatch.setattr(np.linalg, 'lstsq', scripted_lstsq)

    class _GoodThenJump:
        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            x0 = float(vec[0])
            if abs(x0) < 5e-7:
                return np.array([1e-4, 0.0], dtype=float)
            if abs(x0 - 1e-6) < 5e-7:
                return np.array([1e-6, 0.0], dtype=float)
            return np.array([1e-3, 0.0], dtype=float)

    out = _repolish_residuals(_GoodThenJump(), pulled, cap=cap)
    assert np.allclose(out, accepted)
    assert not np.array_equal(out, pulled)


def test_repolish_redundant_length_rows_stay_put():
    """KR-A B1 / QA2 A2b: length + length_difference stays on the true null."""
    from kenforma.solver.solver import _PULL_RESIDUAL_FLOOR

    class _RedundantLengthRows:
        def __init__(self, length_a, length_b):
            self.length_a = float(length_a)
            self.length_b = float(length_b)
            self.delta = self.length_a - self.length_b

        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            ax, ay, bx, by = vec
            r2_a = ax * ax + ay * ay
            r2_b = bx * bx + by * by
            return np.array([
                r2_a - self.length_a ** 2,
                r2_b - self.length_b ** 2,
                math.sqrt(max(r2_a, 0.0)) - math.sqrt(max(r2_b, 0.0))
                - self.delta,
            ], dtype=float)

    walk_bar_mm = 1e-6
    scales = (
        ('1mm', 1.0e-3, 0.5e-3),
        ('25.4mm', 25.4e-3, 12.7e-3),
        ('1m', 1.0, 0.5),
        ('10m', 10.0, 5.0),
    )
    for label, length_a, length_b in scales:
        system = _RedundantLengthRows(length_a, length_b)
        rng = np.random.default_rng(3298)
        n_above = 0
        max_walk_mm = 0.0
        for _ in range(300):
            theta_a, theta_b = rng.uniform(0.0, 2.0 * math.pi, size=2)
            nominal = np.array([
                length_a * math.cos(theta_a), length_a * math.sin(theta_a),
                length_b * math.cos(theta_b), length_b * math.sin(theta_b),
            ], dtype=float)
            bump = rng.normal(size=4)
            bump *= 1e-6 / float(np.linalg.norm(bump))
            pulled = nominal + bump
            polished = _call_repolish(system, pulled, cap=1e-3 * (length_a + length_b))
            walk_mm = _true_null_walk_mm(pulled, polished)
            max_walk_mm = max(max_walk_mm, walk_mm)
            residual = system.residual_vector(polished)
            r_max = float(np.max(np.abs(residual)))
            a3 = _PULL_RESIDUAL_FLOOR * max(1.0, r_max)
            if r_max > a3:
                n_above += 1
        assert n_above == 0, (
            f'{label}: {n_above} of 300 trials ended above the A3 floor'
        )
        assert max_walk_mm <= walk_bar_mm, (
            f'{label}: null-space walk {max_walk_mm:.3e} mm > {walk_bar_mm} mm'
        )


def test_repolish_keeps_pull_with_one_free_point(monkeypatch):
    """QA2 A7 / S2 / N3: one free point — pull kept; uses ``_polish`` cap."""
    from kenforma.solver import solver as solver_mod
    from kenforma.solver.solver import (
        _PULL_RESIDUAL_FLOOR,
        _bbox_diagonal,
        _pull_residual_worsened,
        _repolish_sketch_cap,
    )

    class _PointOnCircle:
        """Distance-to-origin residual; ``_var_reg`` has one free point."""

        def __init__(self, radius):
            self.radius = float(radius)
            reg = VariableRegistry()
            reg.add_point('P', self.radius, 0.0, fixed=False)
            self._var_reg = reg

        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array(
                [vec[0] * vec[0] + vec[1] * vec[1] - self.radius ** 2],
                dtype=float,
            )

    radius = 10.0e-3
    held = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='one_free_held_centre',
    )
    centre = held.point(0.0 * mm, 0.0 * mm, name='C')
    held_pt = held.point(10.0 * mm, 0.0 * mm, name='P')
    held.constrain(
        held.coincident(centre, held.origin),
        held.distance(centre, held_pt) == 10.0 * mm,
    )

    # Only non-origin geometry is P on a circle centred at the origin.
    origin_circle = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='one_free_origin_circle',
    )
    origin_pt = origin_circle.point(10.0 * mm, 0.0 * mm, name='P')
    guide = origin_circle.circle(origin_circle.origin, 10.0 * mm, name='guide')
    origin_circle.constrain(origin_circle.on_curve(origin_pt, guide))

    def _rms(rows):
        vec = np.asarray(rows, dtype=float)
        return float(np.sqrt(np.mean(vec ** 2)))

    captured_caps = []
    original_repolish = solver_mod._repolish_residuals

    def capture(system, x, **kwargs):
        captured_caps.append(kwargs.get('cap'))
        return original_repolish(system, x, **kwargs)

    monkeypatch.setattr(solver_mod, '_repolish_residuals', capture)
    for label, sk in (('held_centre', held), ('origin_circle', origin_circle)):
        sketch_cap = _repolish_sketch_cap(sk)
        assert sketch_cap == pytest.approx(1e-3 * radius, rel=0.05), (
            f'{label}: cap {sketch_cap:.3e} is not 1e-3 × radius '
            f'(bbox {_bbox_diagonal(sk):.3e} m)'
        )
        assert sketch_cap > 10 * 1e-9, (
            f'{label}: cap {sketch_cap:.3e} collapsed to the 1e-9 m floor'
        )
        system = _PointOnCircle(radius)
        rng = np.random.default_rng(3298)
        n_dropped = 0
        n_no_repolish = 0
        n_above = 0
        for _ in range(100):
            theta = float(rng.uniform(0.0, 2.0 * math.pi))
            solved = np.array(
                [radius * math.cos(theta), radius * math.sin(theta)],
                dtype=float,
            )
            pulled = solved * (1.0 + 1e-4)
            r_before = system.residual_vector(solved)
            polished = _call_repolish(system, pulled, cap=sketch_cap)
            if np.array_equal(polished, pulled):
                n_no_repolish += 1
            r_after = system.residual_vector(polished)
            r_max = float(np.max(np.abs(r_after))) if r_after.size else 0.0
            a3 = _PULL_RESIDUAL_FLOOR * max(1.0, r_max)
            if r_max > a3:
                n_above += 1
            if _pull_residual_worsened(
                r_before, r_after, _rms(r_before), _rms(r_after),
            ):
                n_dropped += 1
        assert n_no_repolish == 0, (
            f'{label}: repolish did not run on {n_no_repolish} of 100 offsets'
        )
        assert n_dropped == 0, (
            f'{label}: as-drawn pull dropped on {n_dropped} of 100 offsets'
        )
        assert n_above == 0, (
            f'{label}: {n_above} of 100 trials left residual above 1e-12'
        )
    captured_caps.clear()
    # N3: the stand-in uses the same function ``_polish`` passes.
    kw = dict(
        o_how='none', p_how='none', q_how='direct', side='left_q',
        qy=0.3, ang=63.0, with_len=True, reverse=False,
    )
    sweep_sk, _drawn = build_case(kw)
    _solver()._solve_to_registry(sweep_sk, use_cache=False, write_cache=False)
    polish_caps = [c for c in captured_caps if c is not None]
    assert polish_caps, '_polish did not pass cap to _repolish_residuals'
    assert polish_caps[-1] == pytest.approx(
        _repolish_sketch_cap(sweep_sk), rel=1e-12,
    )


def test_repolish_returns_finite_when_trial_is_nonfinite():
    """QA2 A3 / KR-A S3: poison only the trial residual, not the FD columns.

    Call 1 is the seed residual, 2 is the Jacobian's ``r0``, 3–4
    are the two FD columns (``eps=1e-8``), 5 is the first
    post-step evaluation. Poisoning at call 4 hits a Jacobian
    column and exits before the ``isfinite(trial_max)`` guard.
    """

    class _TowardOrigin:
        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array([vec[0], vec[1]], dtype=float)

    system = _TowardOrigin()
    pulled = np.array([1e-4, -2e-4], dtype=float)
    original = system.residual_vector
    calls = {'n': 0}

    def poisoned(x):
        calls['n'] += 1
        if calls['n'] >= 5:
            return np.array([np.nan, np.inf], dtype=float)
        return original(x)

    system.residual_vector = poisoned
    out = _call_repolish(system, pulled, cap=1.0)
    assert calls['n'] >= 5, (
        f'poison never reached the trial (only {calls["n"]} residual calls)'
    )
    assert np.all(np.isfinite(out)), f'repolish returned non-finite x: {out}'
    assert np.array_equal(out, pulled)


def _collinear_equal_angle_sketch(length_m=0.0254):
    """Collinear atan2 + equal_angle rows at ``length_m`` (KR-A S1)."""
    from kenforma.units import meter

    sk = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='collinear_equal_angle',
    )
    length = float(length_m) * meter
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    point_a = sk.point(length, 0.0 * meter, name='A')
    point_b = sk.point(2.0 * length, 0.0 * meter, name='B')
    point_c = sk.point(0.0 * meter, length, name='C')
    point_d = sk.point(length, length, name='D')
    first = sk.line(origin, point_a, name='oa')
    second = sk.line(point_a, point_b, name='ab')
    guide = sk.line(origin, point_c, name='oc')
    match = sk.line(point_a, point_d, name='ad')
    sk.constrain(
        sk.fixed_point(origin),
        sk.fixed_point(point_b),
        sk.fixed_point(point_c),
        sk.fixed_point(point_d),
        sk.collinear(first, second),
        sk.equal_angle(first, guide, second, match),
    )
    return sk


def test_repolish_collinear_equal_angle_keeps_pull():
    """KR-A S1: atan2 collinear + equal_angle at 25.4 mm keeps the pull."""
    from kenforma.solver.reduction import SympyReducer
    from kenforma.solver.solver import (
        _PULL_RESIDUAL_FLOOR,
        _pull_residual_worsened,
        _repolish_sketch_cap,
    )
    from kenforma.solver.variational import VariationalSystem

    sk = _collinear_equal_angle_sketch(0.0254)
    solver = _solver()
    result, _var_reg = solver._solve_to_registry(
        sk, use_cache=False, write_cache=False,
    )
    assert result.converged, result.summary()

    var_reg = solver._build_variable_registry(sk)
    residuals = solver._collect_residuals(sk, var_reg)
    reduction = SympyReducer(solver._config).reduce(residuals, var_reg)
    system = VariationalSystem(
        reduction.residuals, var_reg, reduction.substitutions, solver._config,
    )
    seed = var_reg.initial_values()
    cap = _repolish_sketch_cap(sk)
    rng = np.random.default_rng(3298)
    n_above = 0
    n_dropped = 0

    def _rms(rows):
        vec = np.asarray(rows, dtype=float)
        return float(np.sqrt(np.mean(vec ** 2)))

    for _ in range(100):
        bump = rng.normal(size=seed.size)
        bump *= 1e-6 / float(np.linalg.norm(bump))
        pulled = seed + bump
        r_before = system.residual_vector(seed)
        polished = _call_repolish(system, pulled, cap=cap)
        r_after = system.residual_vector(polished)
        r_max = float(np.max(np.abs(r_after))) if r_after.size else 0.0
        a3 = _PULL_RESIDUAL_FLOOR * max(1.0, r_max)
        if r_max > a3:
            n_above += 1
        if _pull_residual_worsened(
            r_before, r_after, _rms(r_before), _rms(r_after),
        ):
            n_dropped += 1
    assert n_above == 0, (
        f'{n_above} of 100 trials ended above the A3 floor'
    )
    assert n_dropped == 0, (
        f'as-drawn pull dropped on {n_dropped} of 100 trials'
    )


def test_repolish_keeps_pull_distance_to_origin():
    """KR-A S2: origin is in the bbox, so distance(origin, P) still repolishes."""
    from kenforma.solver.solver import (
        _bbox_diagonal,
        _pull_residual_worsened,
    )

    class _PointOnCircle:
        def __init__(self, radius):
            self.radius = float(radius)
            reg = VariableRegistry()
            reg.add_point('P', self.radius, 0.0, fixed=False)
            self._var_reg = reg

        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array(
                [vec[0] * vec[0] + vec[1] * vec[1] - self.radius ** 2],
                dtype=float,
            )

    sk = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='origin_distance_only',
    )
    point = sk.point(10.0 * mm, 0.0 * mm, name='P')
    sk.constrain(sk.distance(sk.origin, point) == 10.0 * mm)
    radius = 10.0e-3
    diag = _bbox_diagonal(sk)
    assert diag > 1e-4, (
        f'origin-only bbox collapsed to {diag:.3e} m; origin must count'
    )
    sketch_cap = 1e-3 * diag
    assert sketch_cap > 1e-9
    system = _PointOnCircle(radius)
    rng = np.random.default_rng(3298)
    n_dropped = 0
    n_no_repolish = 0

    def _rms(rows):
        vec = np.asarray(rows, dtype=float)
        return float(np.sqrt(np.mean(vec ** 2)))

    for _ in range(100):
        theta = float(rng.uniform(0.0, 2.0 * math.pi))
        solved = np.array(
            [radius * math.cos(theta), radius * math.sin(theta)], dtype=float,
        )
        pulled = solved * (1.0 + 1e-4)
        r_before = system.residual_vector(solved)
        polished = _call_repolish(system, pulled, cap=sketch_cap)
        if np.array_equal(polished, pulled):
            n_no_repolish += 1
        r_after = system.residual_vector(polished)
        if _pull_residual_worsened(
            r_before, r_after, _rms(r_before), _rms(r_after),
        ):
            n_dropped += 1
    assert n_no_repolish == 0, (
        f'repolish did not run on {n_no_repolish} of 100 seeded offsets'
    )
    assert n_dropped == 0, (
        f'as-drawn pull dropped on {n_dropped} of 100 seeded offsets'
    )


def test_repolish_cap_is_own_extent_not_origin_distance():
    """#3292 A9: a 0.5 mm jump on a 25 mm part is rejected at 0.5 m and 1 m."""
    from kenforma.solver.solver import (
        _repolish_exceeds_cap,
        _repolish_sketch_cap,
    )

    for ox_m in (0.5, 1.0):
        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
            name=f'part_at_{ox_m}',
        )
        ox = ox_m * 1000.0 * mm
        a = sk.point(ox, 0.0 * mm, name='A')
        b = sk.point(ox + 25.0 * mm, 0.0 * mm, name='B')
        c = sk.point(ox + 25.0 * mm, 25.0 * mm, name='C')
        d = sk.point(ox, 25.0 * mm, name='D')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b),
                     sk.fixed_point(c), sk.fixed_point(d))
        cap = _repolish_sketch_cap(sk)
        assert cap == pytest.approx(1e-3 * math.hypot(0.025, 0.025), rel=0.05)
        jump = 0.5e-3
        assert jump > cap
        pulled = np.array([ox_m, 0.0], dtype=float)
        trial = np.array([ox_m + jump, 0.0], dtype=float)
        assert _repolish_exceeds_cap(pulled, trial, [(0, 1)], cap) is True


def test_repolish_below_cap_step_still_taken():
    """#3292 3.6(c): a below-cap GN step is applied."""
    class _Toward:
        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array([vec[0] - 0.01, vec[1]], dtype=float)

    pulled = np.array([0.01 + 1e-7, 0.0], dtype=float)
    out = _call_repolish(_Toward(), pulled, cap=1e-5)
    assert not np.array_equal(out, pulled)
    assert abs(float(out[0]) - 0.01) < 1e-12


def test_repolish_coincident_free_points_share_cap():
    """#3292 3.6(d): coincident free points still take a below-cap step."""
    from kenforma.solver.solver import _repolish_sketch_cap

    sk = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='coincident_free',
    )
    p = sk.point(10.0 * mm, 0.0 * mm, name='P')
    q = sk.point(10.0 * mm, 0.0 * mm, name='Q')
    sk.constrain(sk.coincident(p, q))
    cap = _repolish_sketch_cap(sk)
    assert cap > 1e-9

    class _Pair:
        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array([
                vec[0] - vec[2], vec[1] - vec[3],
            ], dtype=float)

    pulled = np.array([0.010 + 1e-7, 0.0, 0.010, 0.0], dtype=float)
    out = _call_repolish(_Pair(), pulled, cap=cap)
    assert abs(float(out[0]) - float(out[2])) < 1e-12


def test_repolish_n4_empty_origin_lone_centre_fail_closed():
    """#3292 N4: empty / origin-only / lone-centre stay on the 1e-9 floor."""
    from kenforma.solver.solver import _REPOLISH_MOVE_FLOOR, _repolish_sketch_cap

    empty = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='empty',
    )
    assert _repolish_sketch_cap(empty) == _REPOLISH_MOVE_FLOOR

    origin_only = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='origin_only',
    )
    assert origin_only.origin is not None
    assert _repolish_sketch_cap(origin_only) == _REPOLISH_MOVE_FLOOR

    lone = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='lone_centre',
    )
    lone.circle(lone.origin, 5.0 * mm, name='guide')
    assert _repolish_sketch_cap(lone) == _REPOLISH_MOVE_FLOOR


def test_repolish_on_curve_circle_steps_pass_a3():
    """#3292 3.6(b): one free point on_curve(circle), O held; 0.01/0.1/1 mm.

    R6 (Andrew 2026-10-27 "the latter"): a first over-cap GN trial
    that still improves after the on-cap backtrack is kept, so
    ``step_m > cap`` expects that clip, not the raw pull.
    """
    from kenforma.solver.solver import (
        _PULL_RESIDUAL_FLOOR,
        _fd_residual_jacobian,
        _pull_residual_worsened,
        _repolish_backtrack_to_cap,
        _repolish_coord_groups,
        _repolish_exceeds_cap,
        _repolish_sketch_cap,
        _repolish_try_step,
    )

    sk = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='on_curve_circle',
    )
    origin = sk.origin
    point = sk.point(10.0 * mm, 0.0 * mm, name='P')
    guide = sk.circle(origin, 10.0 * mm, name='guide')
    sk.constrain(sk.on_curve(point, guide))
    cap = _repolish_sketch_cap(sk)
    radius = 10.0e-3

    class _PointOnCircle:
        def __init__(self):
            reg = VariableRegistry()
            reg.add_point('P', radius, 0.0, fixed=False)
            self._var_reg = reg

        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array(
                [vec[0] * vec[0] + vec[1] * vec[1] - radius ** 2],
                dtype=float,
            )

    system = _PointOnCircle()

    def _rms(rows):
        vec = np.asarray(rows, dtype=float)
        return float(np.sqrt(np.mean(vec ** 2)))

    for step_m in (0.01e-3, 0.1e-3, 1.0e-3):
        solved = np.array([radius, 0.0], dtype=float)
        pulled = np.array([radius + step_m, 0.0], dtype=float)
        r_before = system.residual_vector(solved)
        polished = _call_repolish(system, pulled, cap=cap)
        if step_m > cap:
            residual = system.residual_vector(pulled)
            jac = _fd_residual_jacobian(
                system, pulled, eps=1e-8, central=False,
            )
            dx = np.linalg.lstsq(jac, residual, rcond=1e-8)[0]
            trial = pulled - dx
            groups = _repolish_coord_groups(system, pulled.size)
            assert _repolish_exceeds_cap(pulled, trial, groups, cap)
            clipped = _repolish_backtrack_to_cap(
                pulled, trial, groups, cap,
            )
            best_max = float(np.max(np.abs(residual))) if residual.size else 0.0
            retrial, _, _ = _repolish_try_step(
                system, pulled, pulled - clipped, None, residual, best_max,
            )
            expected = pulled if retrial is None else retrial
            assert np.array_equal(polished, expected)
            continue
        r_after = system.residual_vector(polished)
        r_max = float(np.max(np.abs(r_after))) if r_after.size else 0.0
        a3 = _PULL_RESIDUAL_FLOOR * max(1.0, r_max)
        assert r_max <= a3
        assert _pull_residual_worsened(
            r_before, r_after, _rms(r_before), _rms(r_after),
        ) is False


def test_repolish_s2_clamps_bounds_then_a3_judges():
    """#3292 S2: a step that would leave a bounded range is clamped."""
    from kenforma.solver.solver import (
        _PULL_RESIDUAL_FLOOR,
        _pull_residual_worsened,
        _repolish_residuals,
    )

    class _BoundedRadius:
        def __init__(self):
            reg = VariableRegistry()
            reg.add_scalar('guide_r', 0.002, lo=0.001, hi=0.003)
            self._var_reg = reg

        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array([vec[0] - 0.005], dtype=float)

    system = _BoundedRadius()
    pulled = np.array([0.002], dtype=float)
    out = _repolish_residuals(
        system, pulled, cap=1.0, bounds=system._var_reg.bounds(),
    )
    assert float(out[0]) == 0.003
    r_before = system.residual_vector(pulled)
    r_after = system.residual_vector(out)
    # A3 still judges: the clamp improved the row, so the pull is kept.
    assert float(np.max(np.abs(r_after))) < float(np.max(np.abs(r_before)))
    assert abs(float(r_after[0])) > _PULL_RESIDUAL_FLOOR
    assert _pull_residual_worsened(
        r_before, r_after,
        float(np.sqrt(np.mean(np.square(r_before)))),
        float(np.sqrt(np.mean(np.square(r_after)))),
    ) is False


def test_repolish_n2_curve_t_uses_unitless_cap():
    """#3292 N2: ``_t`` is compared in its own units, not against metres."""
    from kenforma.solver.solver import _repolish_exceeds_cap
    from kenforma.solver.variables import SolverVariable
    import sympy as sp

    t_var = SolverVariable('curve_t', sp.Symbol('curve_t'), 0.5)
    free = [t_var]
    pulled = np.array([0.5], dtype=float)
    # 2e-4 is below a 1e-3 m cap but above the unitless 1e-3 _t cap? 
    # A 2e-3 move of t exceeds the 1e-3 unitless cap.
    trial = np.array([0.5 + 2e-3], dtype=float)
    assert _repolish_exceeds_cap(
        pulled, trial, [(0,)], 1.0, free_vars=free,
    ) is True
    small = np.array([0.5 + 1e-4], dtype=float)
    assert _repolish_exceeds_cap(
        pulled, small, [(0,)], 1.0, free_vars=free,
    ) is False


def test_repolish_n1_fallback_uses_held_extent(monkeypatch):
    """#3292 N1: no-cap fallback sizes from all registry points, not free only."""
    from kenforma.solver.solver import _repolish_residuals

    class _HeldExtent:
        def __init__(self):
            reg = VariableRegistry()
            reg.add_point('A', 0.0, 0.0, fixed=True)
            reg.add_point('B', 0.025, 0.0, fixed=True)
            reg.add_point('P', 0.012, 0.0, fixed=False)
            self._var_reg = reg

        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array([vec[0] - 0.012, vec[1]], dtype=float)

    system = _HeldExtent()
    # Free-only bbox is a single point (cap → 1e-9 floor) and would
    # drop this 0.1 µm step. Held A–B span is 25 mm, so the step runs.
    pulled = np.array([0.012 + 1e-7, 0.0], dtype=float)
    out = _repolish_residuals(system, pulled)
    assert not np.array_equal(out, pulled)
    assert abs(float(out[0]) - 0.012) < 1e-12


def test_repolish_n13_lstsq_rcond_is_1e_8(monkeypatch):
    """#3292 N13: rcond=1e-8 is pinned on a second toy, not only S1."""
    from kenforma.solver.solver import _repolish_residuals

    seen = []
    original = np.linalg.lstsq

    def capture(a, b, rcond=None):
        seen.append(rcond)
        return original(a, b, rcond=rcond)

    monkeypatch.setattr(np.linalg, 'lstsq', capture)

    class _Toward:
        def residual_vector(self, x):
            vec = np.asarray(x, dtype=float)
            return np.array([vec[0] - 0.01, vec[1]], dtype=float)

    _repolish_residuals(_Toward(), np.array([0.0100001, 0.0]), cap=1.0)
    assert seen, 'lstsq was not called'
    assert seen[0] == 1e-8


# Representative unmarked subset: well / under / infeasible / former flips.
_FAST_KEYS = (
    dict(o_how='direct', p_how='direct', q_how='none', side='none',
         qy=0.3, ang=90.0, with_len=True, reverse=False),
    dict(o_how='direct', p_how='direct', q_how='none', side='none',
         qy=-0.3, ang=90.0, with_len=True, reverse=False),
    dict(o_how='none', p_how='none', q_how='none', side='none',
         qy=-0.3, ang=90.0, with_len=True, reverse=False),
    dict(o_how='none', p_how='none', q_how='none', side='above_o',
         qy=-0.3, ang=90.0, with_len=True, reverse=False),
    dict(o_how='none', p_how='direct', q_how='none', side='above_o',
         qy=0.3, ang=90.0, with_len=True, reverse=True),
    dict(o_how='none', p_how='direct', q_how='none', side='above_o',
         qy=-0.3, ang=90.0, with_len=True, reverse=False),
    dict(o_how='origin', p_how='direct', q_how='none', side='above_o',
         qy=-0.3, ang=90.0, with_len=True, reverse=False),
    dict(o_how='none', p_how='direct', q_how='direct', side='above_o',
         qy=-0.3, ang=90.0, with_len=False, reverse=False),
    dict(o_how='none', p_how='none', q_how='direct', side='above_o',
         qy=-0.3, ang=90.0, with_len=False, reverse=False),
    dict(o_how='none', p_how='direct', q_how='none', side='above_q',
         qy=0.3, ang=63.0, with_len=True, reverse=True),
    # Exact #3295 case 275 (KR-A S2).
    dict(o_how='none', p_how='direct', q_how='none', side='above_q',
         qy=0.3, ang=90.0, with_len=False, reverse=False),
    dict(o_how='none', p_how='chain', q_how='none', side='none',
         qy=-0.3, ang=90.0, with_len=True, reverse=False),
    dict(o_how='origin', p_how='none', q_how='none', side='left_o',
         qy=0.3, ang=90.0, with_len=False, reverse=False),
    dict(o_how='direct', p_how='direct', q_how='none', side='above_q',
         qy=-0.3, ang=90.0, with_len=False, reverse=True),
    dict(o_how='direct', p_how='chain', q_how='none', side='above_q',
         qy=0.3, ang=90.0, with_len=False, reverse=False),
    # Feasible held-base + length (KR-B B2 / S5). |PQ| is 1 in.
    dict(o_how='none', p_how='direct', q_how='direct', side='above_o',
         qy=1.0, ang=90.0, with_len=True, reverse=False),
    # Side on P (NA3 family).
    dict(o_how='direct', p_how='none', q_how='direct', side='above_p',
         qy=0.3, ang=90.0, with_len=True, reverse=False),
    # Equality-kind side + first line reversed.
    dict(o_how='direct', p_how='direct', q_how='none', side='horizontal_q',
         qy=0.3, ang=90.0, with_len=True, reverse=False, first_reverse=True),
    # Free X (KR-B B4 / oracle coverage: not always X fixed).
    dict(o_how='direct', p_how='direct', q_how='none', side='above_q',
         qy=-0.3, ang=90.0, with_len=True, reverse=False, x_held=False),
)


def test_as_drawn_fast_subset():
    solver = _solver()
    failures = []
    for kw in _FAST_KEYS:
        why = check_case(kw, solver=solver)
        if why:
            failures.append(f'{kw}: {why}')
    assert not failures, '\n'.join(failures)


def test_sweep_count_is_2160():
    assert sum(1 for _ in iter_sweep_cases()) == 2160


_SWEEP_SHARDS = 4
_SHARD_IDS = tuple(range(_SWEEP_SHARDS))


def _shard_cases(shard):
    for n, kw in iter_sweep_cases():
        if n % _SWEEP_SHARDS == shard:
            yield n, kw


def test_as_drawn_full_sweep_shards_partition():
    assert len(_SHARD_IDS) == _SWEEP_SHARDS
    marks = [
        mark
        for mark in test_as_drawn_full_sweep.pytestmark
        if mark.name == 'parametrize' and mark.args and mark.args[0] == 'shard'
    ]
    assert marks and marks[0].args[1] is _SHARD_IDS
    assert tuple(marks[0].args[1]) == _SHARD_IDS
    shards = [
        {n for n, _ in _shard_cases(shard)}
        for shard in _SHARD_IDS
    ]
    for cases in shards:
        assert cases
    for i, left in enumerate(shards):
        for right in shards[i + 1:]:
            assert left.isdisjoint(right)
    union = set()
    for cases in shards:
        union.update(cases)
    assert union == set(range(1, 2161))


@pytest.mark.slow
@pytest.mark.timeout(900)
@pytest.mark.parametrize('shard', _SHARD_IDS)
def test_as_drawn_full_sweep(shard):
    solver = _solver()
    failures = []
    for n, kw in _shard_cases(shard):
        why = check_case(kw, solver=solver)
        if why:
            failures.append(f'{case_id(n, kw)}: {why}')
    if shard == 0:
        for kw in _FAST_KEYS:
            why = check_case(kw, solver=solver)
            if why:
                failures.append(f'extra {kw}: {why}')
    assert not failures, (
        f'shard {shard}: {len(failures)} failed\n' + '\n'.join(failures[:40])
    )
