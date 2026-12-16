"""GEAR, SCREW, LIMIT_DISTANCE and LIMIT_ANGLE mates (SW-parity).

``Assembly.mate_gear`` couples two parts' turns about their own axes
in a tooth ratio, ``mate_screw`` is concentric plus nut travel =
pitch × relative turn, and ``mate_limit_distance`` /
``mate_limit_angle`` keep a separation or an angle inside a range
(inactive inside it). Fixtures are part-less instances in SI metres;
no OCC, no Qt. Every pin fails on main (no such methods / MateType
values).
"""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.assembly import Assembly, MateType, PartInstance
from kenforma.assembly.solver import (
    _GLOBAL_CACHE, _assembly_jacobian, _compute_residuals,
    _mate_fingerprint, _pack_pose, _select_backend,
    _with_mechanical_energy, solve_assembly,
)
from kenforma.units import UnitSystem, degree, mm

_UNITS = UnitSystem('mm', 'degree')
_BACKENDS = ('dense', 'numpy')


def _mech():
    if not hasattr(Assembly, 'mate_gear') or not hasattr(MateType, 'GEAR'):
        pytest.fail('Assembly.mate_gear / MateType.GEAR missing on this tree')
    from kenforma.assembly import mechanical
    return mechanical


def _instance(name):
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'),
                        part=None, units=_UNITS)


def _asm(name, *names):
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    insts = [_instance(n) for n in names]
    asm._instances.extend(insts)
    return (asm, *insts)


def _turn_deg(inst, axis=(1.0, 0.0, 0.0), about=2):
    v = inst.transform[:3, :3] @ np.asarray(axis, float)
    i, j = [(1, 2), (2, 0), (0, 1)][about]
    return math.degrees(math.atan2(v[j], v[i]))


def _wrap(deg):
    return (deg + 180.0) % 360.0 - 180.0


def _gear_train(*, pinion_deg=0.0, reverse=False, fix_pinion=True,
                teeth=(20, 40)):
    """Grounded housing; pinion on Z at 0, wheel on Z at x = 30 mm."""
    _mech()
    asm, h, a, b = _asm('gears', 'housing', 'pinion', 'wheel')
    asm.mate_fixed(h, name='ground')
    b.translate(30 * mm, 0 * mm, 0 * mm)
    asm.mate_concentric(
        h.axis('pz', direction=np.array([0., 0., 1.]), point=np.zeros(3)),
        a.axis('Z'), name='pinion_axis')
    asm.mate_concentric(
        h.axis('wz', direction=np.array([0., 0., 1.]),
               point=np.array([0.030, 0.0, 0.0])),
        b.axis('Z'), name='wheel_axis')
    g = asm.mate_gear(a.axis('Z'), b.axis('Z'), teeth[0], teeth[1],
                      reverse=reverse, name='mesh')
    if fix_pinion:
        asm.mate_fixed(a, name='pin')
        a.rotate_z(pinion_deg * degree)
    return asm, h, a, b, g


def _solve(asm, backend):
    _GLOBAL_CACHE.clear(asm)
    result = solve_assembly(asm, backend=backend)
    assert result.converged, result.summary()
    return result


# ── API surface ──────────────────────────────────────────────────────────────

def test_mate_types_are_appended_after_path():
    _mech()
    assert MateType.PATH.value == 14
    assert [MateType.GEAR.value, MateType.SCREW.value,
            MateType.LIMIT_DISTANCE.value, MateType.LIMIT_ANGLE.value] == [
        15, 16, 17, 18]


def test_gear_holds_the_authored_pose():
    asm, h, a, b, g = _gear_train(fix_pinion=False)
    a.rotate_z(33 * degree)
    b.rotate_z(-71 * degree)
    g2 = asm.mate_gear(a.axis('Z'), b.axis('Z'), 20, 40, name='again')
    assert g2.kind == MateType.GEAR
    assert g2.residual() == pytest.approx(0.0, abs=1e-15)
    assert g2.entity_a2.instance is a and g2.entity_b2.instance is b
    b.rotate_z(10 * degree)
    # |(sin e, 1 − cos e)| = 2|sin(e/2)| with e = 10°.
    assert g2.residual() == pytest.approx(
        2 * math.sin(math.radians(5.0)), rel=1e-12)


# ── Gear ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('backend', _BACKENDS)
@pytest.mark.parametrize('reverse,expected', [(False, -15.0), (True, 15.0)])
def test_gear_turns_the_wheel_by_the_tooth_ratio(backend, reverse, expected):
    asm, h, a, b, g = _gear_train(pinion_deg=30.0, reverse=reverse)
    _solve(asm, backend)
    assert _turn_deg(a) == pytest.approx(30.0, abs=1e-9)
    assert _turn_deg(b) == pytest.approx(expected, abs=1e-5)
    np.testing.assert_allclose(b.transform[:3, 3], [0.030, 0.0, 0.0],
                               atol=1e-8)
    assert g.residual() == pytest.approx(0.0, abs=1e-7)


@pytest.mark.parametrize('backend', _BACKENDS)
def test_gear_past_half_a_turn_stays_in_mesh(backend):
    """Pinion 200° → wheel 80°: exact −100° plus 20 whole wheel teeth."""
    asm, h, a, b, g = _gear_train(pinion_deg=200.0)
    _solve(asm, backend)
    assert _turn_deg(b) == pytest.approx(80.0, abs=1e-5)
    teeth_off = (80.0 - (-100.0)) / (360.0 / 40)
    assert teeth_off == pytest.approx(round(teeth_off), abs=1e-12)


@pytest.mark.parametrize('backend', _BACKENDS)
def test_gear_driven_by_an_angle_mate_on_the_pinion(backend):
    asm, h, a, b, g = _gear_train(fix_pinion=False, teeth=(18, 54))
    asm.mate_angle(h.axis('X'), a.axis('X'), 45 * degree, name='drive')
    _solve(asm, backend)
    pin = _turn_deg(a)
    assert abs(pin) == pytest.approx(45.0, abs=1e-5)
    assert _turn_deg(b) == pytest.approx(-pin / 3.0, abs=1e-5)


def _rank(asm, free):
    jac = _assembly_jacobian(asm, free)
    sv = np.linalg.svd(jac, compute_uv=False)
    return int(np.sum(sv > 1e-9 * sv[0]))


def test_gear_removes_exactly_one_degree_of_freedom():
    """Two concentric pins leave 4 DOF (spin + slide each); gear: 3."""
    asm, h, a, b, g = _gear_train(fix_pinion=False)
    with_gear = _rank(asm, [a, b])
    asm._mates.remove(g)
    without = _rank(asm, [a, b])
    assert (12 - without, 12 - with_gear) == (4, 3)


@pytest.mark.parametrize('bad', [
    dict(teeth_a=0, teeth_b=40), dict(teeth_a=20, teeth_b=2.5),
    dict(teeth_a=True, teeth_b=40), dict(teeth_a=-3, teeth_b=40),
])
def test_gear_refuses_bad_tooth_counts(bad):
    mech = _mech()
    asm, a, b = _asm('bad', 'a', 'b')
    with pytest.raises(ValueError) as exc:
        asm.mate_gear(a.axis('Z'), b.axis('Z'), bad['teeth_a'], bad['teeth_b'])
    assert str(exc.value) == mech.GEAR_TEETH.format(
        a=bad['teeth_a'], b=bad['teeth_b'])
    assert asm.mates == []


def test_gear_refuses_faces_and_one_part():
    mech = _mech()
    asm, a, b = _asm('bad', 'a', 'b')
    with pytest.raises(TypeError) as exc:
        asm.mate_gear(a.face('+Z'), b.axis('Z'), 20, 40)
    assert str(exc.value) == mech.GEAR_NEEDS_AXES.format(
        a='FaceRef', b='AxisRef')
    with pytest.raises(ValueError) as exc:
        asm.mate_gear(a.axis('Z'), a.axis('X'), 20, 40)
    assert str(exc.value) == mech.GEAR_SAME_INSTANCE
    assert asm.mates == []


# ── Screw ────────────────────────────────────────────────────────────────────

def _screw(*, reverse=False, start=(1.0, 0.5, 5.0)):
    _mech()
    asm, s, n = _asm('screw', 'screw', 'nut')
    asm.mate_fixed(s, name='ground')
    n.translate(start[0] * mm, start[1] * mm, start[2] * mm)
    sc = asm.mate_screw(s.axis('Z'), n.axis('Z'), 2 * mm, reverse=reverse,
                        name='thread')
    return asm, s, n, sc


@pytest.mark.parametrize('backend', _BACKENDS)
@pytest.mark.parametrize('reverse,z_mm', [(False, 5.5), (True, 4.5)])
def test_screw_quarter_turn_advances_a_quarter_pitch(backend, reverse, z_mm):
    asm, s, n, sc = _screw(reverse=reverse)
    asm.mate_angle(s.axis('X'), n.axis('X'), 90 * degree, name='turn')
    _solve(asm, backend)
    assert _turn_deg(n) == pytest.approx(90.0, abs=1e-5)
    assert n.transform[2, 3] == pytest.approx(z_mm * 1e-3, abs=1e-8)
    # Concentric half: the nut started 1.118 mm off the screw axis.
    assert np.hypot(*n.transform[:2, 3]) < 1e-8


@pytest.mark.parametrize('backend', _BACKENDS)
def test_screw_travel_sets_the_turn(backend):
    """3.25 mm of travel at 2 mm pitch is 1.625 turns: −135° principal."""
    asm, s, n, sc = _screw(start=(0.0, 0.0, 0.0))
    asm.mate_distance(
        s.face('top', normal=np.array([0., 0., 1.]), point=np.zeros(3)),
        n.face('top', normal=np.array([0., 0., 1.]), point=np.zeros(3)),
        3.25 * mm, name='travel')
    _solve(asm, backend)
    assert n.transform[2, 3] == pytest.approx(3.25e-3, abs=1e-7)
    # Rows are metres (pitch/2π): 1e-8 m of travel is 0.002° here.
    assert _turn_deg(n) == pytest.approx(-135.0, abs=5e-3)


@pytest.mark.parametrize('pitch', [0 * mm, -1 * mm])
def test_screw_refuses_a_non_positive_pitch(pitch):
    mech = _mech()
    asm, s, n = _asm('bad', 's', 'n')
    with pytest.raises(ValueError) as exc:
        asm.mate_screw(s.axis('Z'), n.axis('Z'), pitch)
    assert str(exc.value) == mech.SCREW_PITCH.format(
        pitch=float(pitch.to('m').magnitude))
    with pytest.raises(TypeError):
        asm.mate_screw(s.axis('Z'), n.axis('Z'), 2.0)
    with pytest.raises(ValueError) as exc:
        asm.mate_screw(s.axis('Z'), s.axis('X'), 2 * mm)
    assert str(exc.value) == mech.SCREW_SAME_INSTANCE
    assert asm.mates == []


# ── Limit distance ───────────────────────────────────────────────────────────

def _slide(start_mm):
    _mech()
    asm, base, slide = _asm('limit', 'base', 'slide')
    asm.mate_fixed(base, name='ground')
    slide.translate(start_mm * mm, 0 * mm, 0 * mm)
    lim = asm.mate_limit_distance(
        base.face('stop', normal=np.array([1., 0., 0.]), point=np.zeros(3)),
        slide.face('stop', normal=np.array([1., 0., 0.]), point=np.zeros(3)),
        0 * mm, 10 * mm, name='travel')
    return asm, slide, lim


@pytest.mark.parametrize('backend', _BACKENDS)
@pytest.mark.parametrize('start,end', [(30.0, 10.0), (-12.0, 0.0),
                                       (5.0, 5.0), (10.0, 10.0)])
def test_limit_distance_stops_at_the_nearer_limit(backend, start, end):
    asm, slide, lim = _slide(start)
    _solve(asm, backend)
    assert slide.transform[0, 3] == pytest.approx(end * 1e-3, abs=1e-9)
    np.testing.assert_allclose(slide.transform[1:3, 3], 0.0, atol=1e-12)
    assert lim.residual() == pytest.approx(0.0, abs=1e-9)


def test_limit_distance_residual_is_the_gap_past_the_limit():
    asm, slide, lim = _slide(13.0)
    assert lim.residual() == pytest.approx(3e-3, rel=1e-12)
    slide.translate(-15 * mm, 0 * mm, 0 * mm)
    assert lim.residual() == pytest.approx(-2e-3, rel=1e-12)
    slide.translate(7 * mm, 0 * mm, 0 * mm)
    assert lim.residual() == 0.0


def test_limit_distance_refusals():
    mech = _mech()
    asm, a, b = _asm('bad', 'a', 'b')
    with pytest.raises(ValueError) as exc:
        asm.mate_limit_distance(a.face('+X'), b.face('+X'), 5 * mm, 1 * mm)
    assert str(exc.value) == mech.LIMIT_ORDER.format(
        method='mate_limit_distance', lo='0.005 m', hi='0.001 m')
    with pytest.raises(TypeError):
        asm.mate_limit_distance(a.axis('X'), b.face('+X'), 0 * mm, 1 * mm)
    with pytest.raises(ValueError):
        asm.mate_limit_distance(a.face('+X'), a.face('-X'), 0 * mm, 1 * mm)
    assert asm.mates == []


# ── Limit angle ──────────────────────────────────────────────────────────────

def _lid(start_deg):
    _mech()
    asm, base, lid = _asm('lid', 'base', 'lid')
    asm.mate_fixed(base, name='ground')
    asm.mate_concentric(base.axis('Y'), lid.axis('Y'), name='hinge')
    lid.rotate_y(start_deg * degree)
    lim = asm.mate_limit_angle(base.axis('X'), lid.axis('X'),
                               20 * degree, 60 * degree, name='swing')
    return asm, lid, lim


def _lid_angle(lid):
    v = lid.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
    return math.degrees(math.acos(max(-1.0, min(1.0, float(v[0])))))


@pytest.mark.parametrize('backend', _BACKENDS)
@pytest.mark.parametrize('start,end', [(80.0, 60.0), (10.0, 20.0),
                                       (45.0, 45.0)])
def test_limit_angle_stops_at_the_bound_it_started_past(backend, start, end):
    asm, lid, lim = _lid(start)
    _solve(asm, backend)
    assert _lid_angle(lid) == pytest.approx(end, abs=1e-6)
    assert lim.residual() == pytest.approx(0.0, abs=1e-9)


@pytest.mark.parametrize('lo,hi', [(-181, 60), (20, 181), (70, 60)])
def test_limit_angle_refusals(lo, hi):
    mech = _mech()
    asm, a, b = _asm('bad', 'a', 'b')
    with pytest.raises(ValueError) as exc:
        asm.mate_limit_angle(a.axis('X'), b.axis('X'),
                             lo * degree, hi * degree)
    if lo > hi:
        assert str(exc.value) == mech.LIMIT_ORDER.format(
            method='mate_limit_angle', lo=f'{float(lo)}°', hi=f'{float(hi)}°')
    else:
        assert str(exc.value) == mech.LIMIT_ANGLE_RANGE.format(
            lo=float(lo), hi=float(hi))
    with pytest.raises(TypeError):
        asm.mate_limit_angle(a.vertex('p', point=np.zeros(3)), b.axis('X'),
                             0 * degree, 10 * degree)
    assert asm.mates == []


# ── Solver plumbing ──────────────────────────────────────────────────────────

def test_mechanical_energy_wrapper_is_identity_without_mechanical_mates():
    def fn(x):
        return 0.0, np.zeros_like(x)
    assert _with_mechanical_energy(fn, [], [], {}) is fn


def test_mechanical_energy_gradient_matches_finite_differences():
    asm, h, a, b, g = _gear_train(fix_pinion=False)
    b.rotate_z(17 * degree)
    a.translate(0.2 * mm, -0.1 * mm, 0 * mm)
    free = [a, b]
    allT = {i.name: i.transform.copy() for i in (h, a, b)}
    fn = _with_mechanical_energy(None, [g], free, allT)
    x = np.concatenate([_pack_pose(i) for i in free])
    val, grad = fn(x)
    r = _compute_residuals(x, free, allT, [g])
    assert val == pytest.approx(float(np.dot(r, r)), rel=1e-15)
    h_ = 1e-6
    for i in range(x.size):
        xp, xm = x.copy(), x.copy()
        xp[i] += h_
        xm[i] -= h_
        rp = _compute_residuals(xp, free, allT, [g])
        rm = _compute_residuals(xm, free, allT, [g])
        num = (np.dot(rp, rp) - np.dot(rm, rm)) / (2 * h_)
        assert grad[i] == pytest.approx(num, rel=1e-5, abs=1e-9)


def test_sparse_is_never_auto_picked_and_refuses_explicitly():
    asm, h, a, b, g = _gear_train(pinion_deg=30.0)
    assert _select_backend('auto', 10_000, [MateType.CONCENTRIC,
                                            MateType.GEAR]) == 'dense'
    with pytest.raises(NotImplementedError):
        solve_assembly(asm, backend='sparse')


def test_fingerprint_moves_with_teeth_and_limits():
    asm1, *_ = _gear_train(teeth=(20, 40))
    asm2, *_ = _gear_train(teeth=(20, 41))
    assert _mate_fingerprint(asm1) != _mate_fingerprint(asm2)
    s1, *_ = _slide(5.0)
    s2, slide2, lim2 = _slide(5.0)
    assert _mate_fingerprint(s1) == _mate_fingerprint(s2)
    from kenforma.assembly.mechanical import MechanicalParams
    lim2.mech = MechanicalParams(lo=0.0, hi=0.011)
    assert _mate_fingerprint(s1) != _mate_fingerprint(s2)


# ── Dump / load and rigid-subassembly rewrite ────────────────────────────────

def test_to_dict_round_trip_keeps_every_kind():
    from kenforma.assembly.subassembly import _load_mates, mates_to_dict
    asm, h, a, b, g = _gear_train(pinion_deg=30.0)
    asm.mate_screw(h.axis('pz', direction=np.array([0., 0., 1.]),
                   point=np.zeros(3)), b.axis('Z'), 1.5 * mm,
                   reverse=True, name='lead')
    asm.mate_limit_distance(h.face('+X'), b.face('+X'), -1 * mm, 2 * mm,
                            name='ld')
    asm.mate_limit_angle(h.axis('X'), a.axis('Y'), 10 * degree,
                         170 * degree, name='la')
    rows = mates_to_dict(asm)
    asm2, h2, a2, b2 = _asm('gears', 'housing', 'pinion', 'wheel')
    for src, dst in ((h, h2), (a, a2), (b, b2)):
        dst.set_transform(src.transform.copy())
    _load_mates(asm2, rows)
    assert mates_to_dict(asm2) == rows
    for m1, m2 in zip(asm.mates, asm2.mates):
        assert m1.kind == m2.kind and m1.mech == m2.mech
        assert m2.residual() == pytest.approx(m1.residual(), abs=1e-15)
    kinds = [r['kind'] for r in rows]
    assert {'GEAR', 'SCREW', 'LIMIT_DISTANCE', 'LIMIT_ANGLE'} <= set(kinds)
    assert 'mech' not in rows[kinds.index('CONCENTRIC')]
    assert rows[kinds.index('SCREW')]['entity_b2']['name'] == 'Z#screw_ref'


def test_rigid_subassembly_rewrite_carries_the_references():
    """A wheel inside a rigid sub: mech and both references follow it."""
    from kenforma.assembly.subassembly import _adapt_parent_mate
    asm, h, a, b, g = _gear_train(pinion_deg=0.0)
    b.rotate_z(25 * degree)
    before = g.residual()
    sub = SimpleNamespace(name='box', transform=np.eye(4),
                          _local_poses={'wheel': b.transform.copy()})
    adapted, conflict = _adapt_parent_mate(g, {id(b): sub})
    assert conflict is None and adapted is not g
    assert adapted.mech == g.mech
    assert adapted.entity_b.instance is sub
    assert adapted.entity_b2.instance is sub
    assert adapted.entity_a2 is g.entity_a2
    assert adapted.residual() == pytest.approx(before, rel=1e-12)
    # Turning the sub turns the wheel: same residual as turning b.
    c, s_ = math.cos(math.radians(10)), math.sin(math.radians(10))
    sub.transform = np.array([[c, -s_, 0, 0], [s_, c, 0, 0],
                              [0, 0, 1, 0], [0, 0, 0, 1.0]])
    b.rotate_z(10 * degree)
    assert adapted.residual() == pytest.approx(g.residual(), rel=1e-12)
    assert adapted.residual() != pytest.approx(before, rel=1e-3)
