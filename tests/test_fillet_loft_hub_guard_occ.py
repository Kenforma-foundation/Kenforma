"""
tests/test_fillet_loft_hub_guard_occ.py
=======================================
#4217 follow-up: root fillets on lofted vanes fused into a hub.

Two guards in ``FeatureEvaluator._build_rounding``:

* a fillet or chamfer that OCC reports done but that
  ``BRepCheck_Analyzer`` rejects is refused with ``FeatureBuildError``
  instead of being exported;
* a build whose edges touch a free-form face is first run in a forked
  copy of the process, so an OCC crash (SIGSEGV in
  ``ChFi3d_FilBuilder::PerformTwoCorner``) becomes a typed refusal.

The crash case runs in a subprocess, so the test runner survives on a
tree without the guard.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import math
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core',
                    reason='pythonocc-core required for the OCC fillet')


from kenforma.export._step.errors import FeatureBuildError         # noqa: E402
from kenforma.export.step import FeatureEvaluator                  # noqa: E402
from kenforma.part import Part                                     # noqa: E402
from kenforma.units import UnitSystem, degree, mm                  # noqa: E402


REPO_ROOT = Path(__file__).resolve().parent.parent


def _naca_half(xc, t):
    return 5.0 * t * (0.2969 * math.sqrt(max(xc, 0.0)) - 0.1260 * xc
                      - 0.3516 * xc * xc + 0.2843 * xc ** 3
                      - 0.1015 * xc ** 4)


def _airfoil(chord, thick, stagger_deg, cz, n=16):
    st = math.radians(stagger_deg)
    out = []
    for k in range(n):
        th = 2.0 * math.pi * k / n
        s = 1.0 - 0.5 * (1.0 + math.cos(th))
        yt = _naca_half(s, thick / chord) * chord
        if th > math.pi:
            yt = -yt
        a, b = s * chord - chord / 2.0, yt
        out.append(((a * math.cos(st) - b * math.sin(st)) * mm,
                    (cz + a * math.sin(st) + b * math.cos(st)) * mm))
    return out


def _rect(width, height, stagger_deg):
    c = math.cos(math.radians(stagger_deg))
    s = math.sin(math.radians(stagger_deg))
    out = []
    for dy, dz in ((-width / 2, -height / 2), (width / 2, -height / 2),
                   (width / 2, height / 2), (-width / 2, height / 2)):
        out.append(((dy * c - dz * s) * mm, (-15.0 + dy * s + dz * c) * mm))
    return out


def _section(part, offset_mm, pts, name):
    plane = part.offset_plane(
        part.YZ_plane, offset=offset_mm * mm, name=name + '_pl')

    def _draw(sk, pts=pts, name=name):
        sk.polyline(pts, name=name)
        return sk

    return part.sketch(plane, name=name)(_draw)


def _hub(part, hub):
    @part.sketch(part.XZ_plane, name='hub_profile')
    def hub_profile(sk):
        if hub == 'cylinder':
            pts = [(0 * mm, 0 * mm), (12 * mm, 0 * mm),
                   (12 * mm, -30 * mm), (0 * mm, -30 * mm)]
        else:
            pts = [(0 * mm, 0 * mm), (8 * mm, 0 * mm),
                   (16 * mm, -30 * mm), (0 * mm, -30 * mm)]
        sk.polyline(pts, name='meridian')
        return sk

    part.revolve(hub_profile, axis=part.axis.Z, angle=360 * degree,
                 name='Hub')


def _crossing_vane(hub, count=1):
    """l39_209's repro: a staggered vane passing through the hub."""
    part = Part(name='crossing_vane', units=UnitSystem('mm', 'degree'))
    _hub(part, hub)
    start = _section(part, -30.0, _rect(3.0, 20.0, -20.0), 'sa')
    end = _section(part, 30.0, _rect(3.0, 20.0, 20.0), 'sb')
    blade = part.loft(start, end, name='Blade')
    if count > 1:
        part.pattern_circular(blade, axis=part.axis.Z, count=count,
                              angle=360 * degree, name='Blades')
    return part


def _axial_vanes(hub, count):
    """NACA vanes spanning radially out of the hub (axial layout)."""
    part = Part(name='axial_vanes', units=UnitSystem('mm', 'degree'))
    _hub(part, hub)
    start = _section(part, 6.0, _airfoil(14.0, 3.0, 20.0, -15.0), 'sa')
    end = _section(part, 40.0, _airfoil(16.8, 2.4, 55.0, -15.0), 'sb')
    blade = part.loft(start, end, name='Blade')
    if count > 1:
        part.pattern_circular(blade, axis=part.axis.Z, count=count,
                              angle=360 * degree, name='Blades')
    return part


def _valid(shape):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    return bool(BRepCheck_Analyzer(shape).IsValid())


def _torus_count(shape):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Torus
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    n = 0
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = topods.Face(explorer.Current())
        if BRepAdaptor_Surface(face).GetType() == GeomAbs_Torus:
            n += 1
        explorer.Next()
    return n


class TestInvalidRoundingIsRefused:
    """Item 1: never export a BRepCheck-invalid fillet."""

    @pytest.mark.parametrize('hub,count,radius', [
        ('cone', 1, 1.0), ('cone', 1, 0.5), ('cone', 1, 0.3),
        ('cone', 3, 1.0), ('cone', 3, 0.3),
        ('cylinder', 1, 0.5), ('cylinder', 1, 0.3), ('cylinder', 3, 0.3),
    ])
    def test_invalid_root_fillet_is_refused(self, hub, count, radius):
        # The eight #4218 review cases (Kernel F1, OCC MED-1) that came
        # back BRepCheck-invalid with no error.
        part = _crossing_vane(hub, count)
        part.fillet('Hub.lateral_1', radius=radius * mm, name='Root',
                    later_features_ok=True)
        with pytest.raises(FeatureBuildError) as info:
            FeatureEvaluator(part).evaluate(use_cache=False)
        text = str(info.value)
        assert 'invalid solid' in text, text
        assert 'BRepCheck_Analyzer' in text, text
        assert "'Hub.lateral_1'" in text, text
        assert f'radius {radius:g} mm' in text, text

    def test_already_invalid_input_is_not_blamed_on_the_fillet(
            self, monkeypatch):
        # The gate refuses only a fillet that turned a valid solid into
        # an invalid one. With every shape the gate checks reported
        # invalid, the input is invalid too, so the result is returned.
        part = _crossing_vane('cylinder')
        part.fillet('Hub.lateral_1', radius=0.5 * mm, name='Root',
                    later_features_ok=True)
        import inspect

        real = FeatureEvaluator._shape_is_valid

        def _invalid_inside_rounding(shape):
            caller = inspect.currentframe().f_back.f_code.co_name
            if caller == '_build_rounding':
                return False
            return real(shape)

        monkeypatch.setattr(FeatureEvaluator, '_shape_is_valid',
                            staticmethod(_invalid_inside_rounding))
        compound, _ = FeatureEvaluator(part).evaluate(use_cache=False)
        assert compound is not None


_CRASH_SCRIPT = textwrap.dedent('''
    import math
    from kenforma.units import UnitSystem, degree, mm
    from kenforma.part import Part
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    def half(xc, t):
        return 5.0 * t * (0.2969 * math.sqrt(max(xc, 0.0)) - 0.1260 * xc
                          - 0.3516 * xc * xc + 0.2843 * xc ** 3
                          - 0.1015 * xc ** 4)

    def airfoil(chord, thick, camber, stagger, y_le, z_le, n=16):
        st = math.radians(stagger)
        cy, cz = math.sin(st), -math.cos(st)
        ny, nz = math.cos(st), math.sin(st)
        pts = []
        for k in range(n):
            th = 2 * math.pi * k / n
            s = 1 - 0.5 * (1 + math.cos(th))
            yt = half(s, thick)
            if th > math.pi:
                yt = -yt
            cam = 4 * camber * s * (1 - s)
            pts.append(((y_le + s * chord * cy + (yt + cam) * ny) * mm,
                        (z_le + s * chord * cz + (yt + cam) * nz) * mm))
        return pts

    part = Part(name='seg', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XZ_plane, name='hub_profile')
    def hub_profile(sk):
        sk.polyline([(10 * mm, 0 * mm), (18 * mm, 0 * mm),
                     (18 * mm, -20 * mm), (42 * mm, -28 * mm),
                     (70 * mm, -32 * mm), (70 * mm, -40 * mm),
                     (10 * mm, -40 * mm)], name='m')
        return sk

    part.revolve(hub_profile, axis=part.axis.Z, angle=360 * degree,
                 name='Hub')
    part.fillet('Hub.lateral_1', radius=2.0 * mm, name='HubRoot',
                later_features_ok=True)
    hp = part.offset_plane(part.YZ_plane, offset=17 * mm, name='sh')
    tp = part.offset_plane(part.YZ_plane, offset=66 * mm, name='st')

    def draw(pts, name):
        def _d(sk):
            sk.polyline(pts, name=name)
            return sk
        return _d

    h = part.sketch(hp, name='vh')(draw(airfoil(20, 3.2, 1.6, 22, 0, -3), 'a'))
    t = part.sketch(tp, name='vt')(
        draw(airfoil(26, 2.4, 1.1, 62, 18, -27), 'b'))
    part.loft(h, t, name='Blade')
    part.fillet('Hub.lateral_1', radius=0.3 * mm, name='Root',
                later_features_ok=True)
    try:
        solid = FeatureEvaluator(part).evaluate(use_cache=False)[0]
        print('RESULT SOLID valid=%s' % BRepCheck_Analyzer(solid).IsValid())
    except Exception as exc:
        print('RESULT ERROR %s: %s' % (type(exc).__name__, exc))
''')


class TestCrashingRoundingIsRefused:
    """Item 2: an OCC crash in the fillet builder is a typed refusal."""

    def test_naca_root_fillet_crash_is_a_typed_refusal(self):
        # On OCC 8.0.1 this blend dies with SIGSEGV inside
        # ChFi3d_FilBuilder::PerformTwoCorner. Run it in a subprocess
        # so this runner survives either way.
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(p for p in sys.path if p)
        proc = subprocess.run(
            [sys.executable, '-c', _CRASH_SCRIPT], cwd=str(REPO_ROOT),
            env=env, capture_output=True, text=True, timeout=600)
        assert proc.returncode == 0, (proc.returncode, proc.stderr[-2000:])
        lines = [l for l in proc.stdout.splitlines()
                 if l.startswith('RESULT ')]
        assert lines, proc.stdout[-2000:]
        result = lines[-1]
        assert (result == 'RESULT SOLID valid=True'
                or result.startswith('RESULT ERROR FeatureBuildError:')), result

    @pytest.mark.skipif(not hasattr(os, 'fork'), reason='needs os.fork')
    def test_probe_reports_the_signal_that_killed_the_copy(self):
        from kenforma.export._step.rounding_guard import build_crash_signal

        class _Crashes:
            def Build(self):
                os.kill(os.getpid(), signal.SIGSEGV)

        class _Raises:
            def Build(self):
                raise RuntimeError('StdFail_NotDone')

        class _Fine:
            built = False

            def Build(self):
                self.built = True

        assert build_crash_signal(_Crashes()) == signal.SIGSEGV
        assert build_crash_signal(_Raises()) is None
        fine = _Fine()
        assert build_crash_signal(fine) is None
        assert fine.built is False  # the copy built, not this process

    @pytest.mark.skipif(not hasattr(os, 'fork'), reason='needs os.fork')
    def test_the_crashing_copy_prints_no_fatal_error(self):
        # With faulthandler on (pytest turns it on), the copy that dies
        # must not print a "Fatal Python error" dump into the session.
        script = textwrap.dedent('''
            import faulthandler, os, signal
            faulthandler.enable()
            from kenforma.export._step.rounding_guard import (
                build_crash_signal)

            class _Crashes:
                def Build(self):
                    os.kill(os.getpid(), signal.SIGSEGV)

            print('SIG', build_crash_signal(_Crashes()))
        ''')
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(p for p in sys.path if p)
        proc = subprocess.run(
            [sys.executable, '-c', script], cwd=str(REPO_ROOT), env=env,
            capture_output=True, text=True, timeout=120)
        assert proc.returncode == 0, (proc.returncode, proc.stderr[-2000:])
        assert 'SIG %d' % int(signal.SIGSEGV) in proc.stdout, proc.stdout
        assert 'Fatal Python error' not in proc.stderr, proc.stderr[-2000:]

    @pytest.mark.skipif(not hasattr(os, 'fork'), reason='needs os.fork')
    def test_a_failed_fork_skips_the_probe(self, monkeypatch):
        # OCC MED-1: ENOMEM / EAGAIN from fork must not become
        # "OpenCASCADE refused to fillet".
        from kenforma.export._step.rounding_guard import build_crash_signal

        def _enomem():
            raise OSError(12, 'Cannot allocate memory')

        monkeypatch.setattr(os, 'fork', _enomem)

        class _Fine:
            built = False

            def Build(self):
                self.built = True

        fine = _Fine()
        assert build_crash_signal(fine) is None
        assert fine.built is False

    @pytest.mark.skipif(not hasattr(os, 'fork'), reason='needs os.fork')
    def test_a_waitpid_childprocesserror_skips_the_probe(self, monkeypatch):
        # OCC MED-1: SIGCHLD=SIG_IGN makes waitpid raise ChildProcessError.
        from kenforma.export._step.rounding_guard import build_crash_signal

        monkeypatch.setattr(os, 'fork', lambda: 999999)

        def _no_child(*args, **kwargs):
            raise ChildProcessError('[Errno 10] No child processes')

        monkeypatch.setattr(os, 'waitpid', _no_child)

        class _Fine:
            built = False

            def Build(self):
                self.built = True

        fine = _Fine()
        assert build_crash_signal(fine) is None
        assert fine.built is False

    @pytest.mark.skipif(not hasattr(os, 'fork'), reason='needs os.fork')
    def test_an_interrupt_during_the_wait_reaps_the_child(self, monkeypatch):
        # OCC LOW-1: KeyboardInterrupt in the polling loop must SIGKILL
        # and waitpid the copy, then re-raise.
        from kenforma.export._step.rounding_guard import build_crash_signal

        calls = []
        monkeypatch.setattr(os, 'fork', lambda: 4242)

        def _kill(pid, sig):
            calls.append(('kill', pid, sig))

        def _wait(pid, flags=0):
            calls.append(('wait', pid, flags))
            if flags == os.WNOHANG:
                return (0, 0)
            return (pid, 0)

        monkeypatch.setattr(os, 'kill', _kill)
        monkeypatch.setattr(os, 'waitpid', _wait)

        def _interrupt(_seconds):
            raise KeyboardInterrupt

        monkeypatch.setattr(time, 'sleep', _interrupt)

        class _Fine:
            def Build(self):
                pass

        with pytest.raises(KeyboardInterrupt):
            build_crash_signal(_Fine())
        assert ('kill', 4242, signal.SIGKILL) in calls
        assert ('wait', 4242, 0) in calls

    def test_a_failed_fork_does_not_refuse_a_valid_fillet(self, monkeypatch):
        # OCC MED-1 end-to-end: 1x NACA cylinder 0.5 mm root fillet
        # builds when fork raises ENOMEM instead of becoming a
        # misleading FeatureBuildError.
        def _enomem():
            raise OSError(12, 'Cannot allocate memory')

        monkeypatch.setattr(os, 'fork', _enomem)
        lofted = _axial_vanes('cylinder', 1)
        lofted.fillet('Hub.lateral_1', radius=0.5 * mm, name='Root',
                      later_features_ok=True)
        compound, _ = FeatureEvaluator(lofted).evaluate(use_cache=False)
        assert _valid(compound)

    def test_analytic_fillets_are_not_probed(self, monkeypatch):
        from kenforma.export._step import rounding_guard

        calls = []

        def _spy(builder, timeout_s=rounding_guard.PROBE_TIMEOUT_S,
                 _status=None):
            calls.append(builder)
            return None

        monkeypatch.setattr(rounding_guard, 'build_crash_signal', _spy)
        monkeypatch.setattr(rounding_guard, '_VERDICTS', {})
        plain = _axial_vanes('cylinder', 1)
        plain.fillet('Hub.lateral_0', radius=1.0 * mm, name='CapRound')
        compound, _ = FeatureEvaluator(plain).evaluate(use_cache=False)
        assert _valid(compound)
        assert calls == []

        lofted = _axial_vanes('cylinder', 1)
        lofted.fillet('Hub.lateral_1', radius=0.5 * mm, name='Root',
                      later_features_ok=True)
        compound, _ = FeatureEvaluator(lofted).evaluate(use_cache=False)
        assert _valid(compound)
        assert len(calls) == 1


    def test_reevaluating_the_same_rounding_probes_once(self, monkeypatch):
        # OCC MED-3: the verdict is remembered for the session, so a
        # second evaluate of the same lofted root fillet does not fork.
        from kenforma.export._step import rounding_guard

        calls = []

        def _spy(builder, timeout_s=rounding_guard.PROBE_TIMEOUT_S,
                 _status=None):
            calls.append(builder)
            if _status is not None:
                _status['finished'] = True
            return None

        monkeypatch.setattr(rounding_guard, 'build_crash_signal', _spy)
        monkeypatch.setattr(rounding_guard, '_VERDICTS', {}, raising=False)
        for _ in range(2):
            lofted = _axial_vanes('cylinder', 1)
            lofted.fillet('Hub.lateral_1', radius=0.5 * mm, name='Root',
                          later_features_ok=True)
            compound, _ = FeatureEvaluator(lofted).evaluate(use_cache=False)
            assert _valid(compound)
        assert len(calls) == 1
        lofted = _axial_vanes('cylinder', 1)
        lofted.fillet('Hub.lateral_1', radius=0.4 * mm, name='Root',
                      later_features_ok=True)
        compound, _ = FeatureEvaluator(lofted).evaluate(use_cache=False)
        assert len(calls) == 2

    def test_kill_switch_skips_the_probe_end_to_end(self, monkeypatch):
        # OCC MED-2: KENFORMA_ROUNDING_PROBE=0 never forks.
        def _no_fork():
            raise AssertionError('forked with the probe switched off')

        monkeypatch.setenv('KENFORMA_ROUNDING_PROBE', '0')
        monkeypatch.setattr(os, 'fork', _no_fork)
        lofted = _axial_vanes('cylinder', 1)
        lofted.fillet('Hub.lateral_1', radius=0.5 * mm, name='Root',
                      later_features_ok=True)
        compound, _ = FeatureEvaluator(lofted).evaluate(use_cache=False)
        assert _valid(compound)


class TestAxialRootFillets:
    """Item 3: the measured path that builds valid root fillets."""

    @pytest.mark.parametrize('hub,radius', [
        ('cylinder', 0.5), ('cylinder', 1.0), ('cone', 0.3),
    ])
    def test_six_vane_root_fillet_is_a_valid_solid(self, hub, radius):
        part = _axial_vanes(hub, 6)
        part.fillet('Hub.lateral_1', radius=radius * mm, name='Root',
                    later_features_ok=True)
        compound, _ = FeatureEvaluator(part).evaluate(use_cache=False)
        assert _valid(compound)
        assert _torus_count(compound) >= 1
