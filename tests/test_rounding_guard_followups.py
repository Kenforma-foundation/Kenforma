"""#4219 review follow-ups on the rounding crash probe (l39_212).

OCC MED-2/MED-3, LOW-3/LOW-5, Kernel K1 (builder-shape memo) and the
Kernel K2 surviving mutants (M8, M9, M13, M18). Offscreen; the fork
pins skip where ``os.fork`` does not exist.
"""

from __future__ import annotations

import math
import os
import signal
import time

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core',
                    reason='pythonocc-core required for the OCC fillet')

from kenforma.export._step import rounding_guard as rg  # noqa: E402
from kenforma.export._step.evaluator import FeatureEvaluator  # noqa: E402
from kenforma.units import degree, mm  # noqa: E402
from tests.test_fillet_loft_hub_guard_occ import _axial_vanes  # noqa: E402

needs_fork = pytest.mark.skipif(not hasattr(os, 'fork'),
                                reason='needs os.fork')


PROBE_ENV = 'KENFORMA_ROUNDING_PROBE'


def _api(name):
    assert hasattr(rg, name), f'rounding_guard has no {name}'
    return getattr(rg, name)


@pytest.fixture(autouse=True)
def _fresh_memo(monkeypatch):
    monkeypatch.setattr(rg, '_VERDICTS', {}, raising=False)
    monkeypatch.delenv(PROBE_ENV, raising=False)


class _Slow:
    def Build(self):
        time.sleep(30)


class _Abort:
    def Build(self):
        os.abort()


class _Fine:
    def Build(self):
        pass


def _signal_builder(sig):
    class _Dies:
        def Build(self):
            os.kill(os.getpid(), sig)
    return _Dies()


def _record_forks(monkeypatch):
    pids = []
    real_fork = os.fork

    def _fork():
        pid = real_fork()
        if pid:
            pids.append(pid)
        return pid

    monkeypatch.setattr(os, 'fork', _fork)
    return pids


def test_probe_timeout_is_short():
    # OCC MED-2: a deadlocked copy must not stall the GUI for a minute.
    assert 0 < rg.PROBE_TIMEOUT_S <= 15.0


@pytest.mark.parametrize('value,forks', [('0', False), ('1', True),
                                         (' 0 ', False)])
@needs_fork
def test_kill_switch(monkeypatch, value, forks):
    assert _api('PROBE_ENV') == PROBE_ENV
    monkeypatch.setenv(PROBE_ENV, value)
    pids = _record_forks(monkeypatch)
    assert rg.build_crash_signal(_Fine()) is None
    assert bool(pids) is forks


@pytest.mark.timing
@needs_fork
def test_slow_copy_times_out_and_is_reaped(monkeypatch):
    # K2 M8/M9: timeout returns None and leaves no zombie.
    pids = _record_forks(monkeypatch)
    started = time.monotonic()
    assert rg.build_crash_signal(_Slow(), timeout_s=0.5) is None
    assert time.monotonic() - started < 10
    assert len(pids) == 1
    with pytest.raises(ChildProcessError):
        os.waitpid(pids[0], os.WNOHANG)


@needs_fork
def test_abort_is_reported_as_sigabrt():
    # K2 M13.
    assert rg.build_crash_signal(_Abort()) == signal.SIGABRT


@pytest.mark.parametrize('name,crash', [
    ('SIGSEGV', True), ('SIGBUS', True), ('SIGILL', True), ('SIGFPE', True),
    ('SIGTERM', False), ('SIGINT', False), ('SIGKILL', False),
])
@needs_fork
def test_only_fault_signals_count_as_a_crash(name, crash):
    # OCC LOW-3: an OOM kill or a stray TERM is not evidence of a crash.
    sig = getattr(signal, name)
    got = rg.build_crash_signal(_signal_builder(sig))
    assert got == (sig if crash else None)


@needs_fork
def test_reaped_child_is_not_killed_again(monkeypatch):
    # OCC LOW-5: once waitpid reaped the copy its pid may be reused, so
    # the BaseException cleanup must not signal it.
    calls = []
    monkeypatch.setattr(os, 'fork', lambda: 4242)
    monkeypatch.setattr(os, 'waitpid', lambda pid, opt: (pid, 0))
    monkeypatch.setattr(os, 'kill',
                        lambda pid, sig: calls.append((pid, sig)))

    def _boom(_status):
        raise KeyboardInterrupt

    monkeypatch.setattr(os, 'WIFSIGNALED', _boom)
    with pytest.raises(KeyboardInterrupt):
        rg.build_crash_signal(_Fine())
    assert calls == []


@needs_fork
def test_verdict_is_remembered_per_key(monkeypatch):
    # OCC MED-3: a re-evaluate of the same rounding forks once.
    pids = _record_forks(monkeypatch)
    key = ('digest', (1, 2), 'fillet', 0.3)
    assert _api('remembered_crash_signal')(_Fine(), key) is None
    assert _api('remembered_crash_signal')(_Fine(), key) is None
    assert len(pids) == 1
    crash_key = ('digest', (1, 2), 'fillet', 0.5)
    seg = _signal_builder(signal.SIGSEGV)
    assert _api('remembered_crash_signal')(seg, crash_key) == signal.SIGSEGV
    assert _api('remembered_crash_signal')(seg, crash_key) == signal.SIGSEGV
    assert len(pids) == 2


@needs_fork
def test_timeout_is_not_remembered(monkeypatch):
    pids = _record_forks(monkeypatch)
    key = ('digest', (3,), 'fillet', 1.0)
    assert _api('remembered_crash_signal')(_Slow(), key, timeout_s=0.3) is None
    assert _api('remembered_crash_signal')(_Slow(), key, timeout_s=0.3) is None
    assert len(pids) == 2


def _box_edges(n=2, dx=10):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    box = BRepPrimAPI_MakeBox(dx, 10, 10).Shape()
    exp = TopExp_Explorer(box, TopAbs_EDGE)
    edges = []
    while exp.More():
        edges.append(exp.Current())
        exp.Next()
    return box, edges[:n]


def test_probe_key_tracks_size_and_edges():
    box, edges = _box_edges(3)
    a = _api('probe_key')(box, edges[:2], 'fillet', 0.3)
    assert a == _api('probe_key')(box, edges[:2], 'fillet', 0.3)
    assert a != _api('probe_key')(box, edges[:2], 'fillet', 0.5)
    assert a != _api('probe_key')(box, edges[:3], 'fillet', 0.3)
    assert a != _api('probe_key')(box, edges[:2], 'chamfer', 0.3)
    big, _ = _box_edges(0, dx=11)
    assert a[0] != _api('probe_key')(big, [], 'fillet', 0.3)[0]


# Kernel K1: same solid, edges and size_mm, different builder params.
# On 82eded6b these keys collide and the second evaluate reuses the
# first verdict (1 probe, or a stale crash). They must re-probe.
_SHAPE_CASES = [
    pytest.param(
        'chamfer', 0.3,
        ('distance-distance',
         {'distance_si': 3e-4, 'distance2_si': 2e-4}),
        ('distance-distance',
         {'distance_si': 3e-4, 'distance2_si': 4e-4}),
        id='distance2'),
    pytest.param(
        'chamfer', 0.3,
        ('distance-angle',
         {'distance_si': 3e-4, 'angle_rad': math.radians(30)}),
        ('distance-angle',
         {'distance_si': 3e-4, 'angle_rad': math.radians(50)}),
        id='angle'),
    pytest.param(
        'chamfer', 0.3,
        ('equal-distance', {'distance_si': 3e-4}),
        ('distance-distance',
         {'distance_si': 3e-4, 'distance2_si': 5e-4}),
        id='mode'),
    pytest.param(
        'chamfer', 0.3,
        ('distance-distance',
         {'distance_si': 3e-4, 'distance2_si': 2e-4, 'flip': False,
          'selector': 'Hub.lateral_1'}),
        ('distance-distance',
         {'distance_si': 3e-4, 'distance2_si': 2e-4, 'flip': True,
          'selector': 'Hub.lateral_1'}),
        id='flip'),
    pytest.param(
        'fillet', 0.3,
        (None, {'sets': [{'radius_si': 3e-4,
                          'edges': ['Hub.lateral_1.edge_0']}],
                'tangent_chain': False}),
        (None, {'sets': [{'radius_si': 4e-4,
                          'edges': ['Hub.lateral_1.edge_0']}],
                'tangent_chain': False}),
        id='fillet-sets'),
]


@pytest.mark.parametrize('ft,size,first,second', _SHAPE_CASES)
def test_probe_key_tracks_builder_shape(ft, size, first, second):
    box, edges = _box_edges()
    key = _api('probe_key')
    a = key(box, edges, ft, size, shape=first)
    b = key(box, edges, ft, size, shape=second)
    assert a != b
    assert a == key(box, edges, ft, size, shape=first)


@needs_fork
@pytest.mark.parametrize('ft,size,first,second', _SHAPE_CASES)
def test_builder_shape_change_reprobes(monkeypatch, ft, size, first, second):
    box, edges = _box_edges()
    key = _api('probe_key')
    pids = _record_forks(monkeypatch)
    remember = _api('remembered_crash_signal')
    assert remember(_Fine(), key(box, edges, ft, size, shape=first)) is None
    assert remember(_Fine(), key(box, edges, ft, size, shape=second)) is None
    assert len(pids) == 2


@needs_fork
def test_crash_verdict_does_not_alias_another_distance2(monkeypatch):
    # Kernel K1 case 4: a SIGSEGV at d2=0.2 mm must not refuse d2=0.4 mm.
    box, edges = _box_edges()
    key = _api('probe_key')
    crashed = key(
        box, edges, 'chamfer', 0.3,
        shape=('distance-distance',
               {'distance_si': 3e-4, 'distance2_si': 2e-4}))
    other = key(
        box, edges, 'chamfer', 0.3,
        shape=('distance-distance',
               {'distance_si': 3e-4, 'distance2_si': 4e-4}))
    pids = _record_forks(monkeypatch)
    remember = _api('remembered_crash_signal')
    assert remember(_signal_builder(signal.SIGSEGV), crashed) == signal.SIGSEGV
    assert remember(_Fine(), other) is None
    assert len(pids) == 2


@pytest.mark.parametrize('ft,word', [('fillet', 'radius'),
                                     ('chamfer', 'distance')])
def test_crash_sentence_wording(ft, word):
    # K2 M18 and the fillet wording pin.
    text = rg.crash_sentence('Root', ft, 4, 'Hub.lateral_1',
                             f'{word} 0.5 mm', signal.SIGSEGV)
    assert "'Root': OpenCASCADE crashed (SIGSEGV)" in text
    assert f'Try a different {word},' in text
    assert f'to {ft} the 4 edges' in text


def _spy(monkeypatch, verdict=None):
    calls = []

    def spy(builder, timeout_s=rg.PROBE_TIMEOUT_S, _status=None):
        calls.append(builder)
        if _status is not None:
            _status['finished'] = True
        return verdict(len(calls)) if verdict else None

    monkeypatch.setattr(rg, 'build_crash_signal', spy)
    monkeypatch.setattr(rg, '_VERDICTS', {}, raising=False)
    return calls


def _eval(**kw):
    p = _axial_vanes('cylinder', 1)
    p.chamfer('Hub.lateral_1', name='Root', later_features_ok=True, **kw)
    try:
        FeatureEvaluator(p).evaluate(use_cache=False)
        return 'built'
    except Exception as exc:
        return type(exc).__name__ + ': ' + str(exc)[:160]


@pytest.mark.parametrize('first,second', [
    (dict(distance=0.3*mm, distance2=0.2*mm), dict(distance=0.3*mm, distance2=0.4*mm)),
    (dict(distance=0.3*mm, angle=30*degree), dict(distance=0.3*mm, angle=50*degree)),
    (dict(distance=0.3*mm), dict(distance=0.3*mm, distance2=0.5*mm)),
])
def test_a_different_chamfer_shape_probes_again(monkeypatch, first, second):
    calls = _spy(monkeypatch)
    r1 = _eval(**first); r2 = _eval(**second)
    assert len(calls) == 2, f'memo reused for a different chamfer: {r1} | {r2}'


def test_a_stale_crash_verdict_refuses_a_different_chamfer(monkeypatch):
    calls = _spy(monkeypatch, verdict=lambda n: signal.SIGSEGV if n == 1 else None)  # noqa: F841
    r1 = _eval(distance=0.3*mm, distance2=0.2*mm)
    r2 = _eval(distance=0.3*mm, distance2=0.4*mm)
    assert 'crashed' in r1
    assert 'crashed' not in r2, f'stale crash verdict reused: {r2}'
