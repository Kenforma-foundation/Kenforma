"""Guards around OCC's fillet and chamfer builders (#4217).

Two failure modes reach the user as something worse than an error:

* ``BRepFilletAPI_MakeFillet`` can report ``IsDone()`` and hand back a
  solid that ``BRepCheck_Analyzer`` rejects. Root fillets on a lofted
  vane fused into a hub do this at 0.3–0.5 mm. The evaluator used to
  accept that solid and export it.
* ``Build()`` can crash the process. On a lofted NACA vane fused into a
  hub with an earlier hub fillet, OCC 8.0.1 dies with SIGSEGV inside
  ``ChFi3d_FilBuilder::PerformTwoCorner`` (called from
  ``ChFi3d_Builder::PerformFilletOnVertex``). A signal cannot be caught
  in-process, so a risky build is first run in a forked copy of the
  process. If the copy dies, the caller raises a typed refusal and the
  real process never runs the crashing build.

Only builds whose edges touch a free-form face (B-spline, Bezier,
offset or other non-analytic surface) are probed, so ordinary fillets
on prisms and revolves pay nothing. Where ``os.fork`` does not exist
(Windows), or where ``fork`` / ``waitpid`` fails at runtime, the
probe is skipped and behaviour is unchanged. Setting the environment
variable ``KENFORMA_ROUNDING_PROBE=0`` skips it too (the kill switch).

A verdict is remembered for the session, keyed on the solid's BRep
content, the picked edges, the feature type, the size, and a digest
of the builder-shaping parameters (chamfer mode, second distance,
angle, flip, fillet sets), so editing something else does not pay
for the probe again on every re-evaluate.

The probe uses ``os.fork``, not ``multiprocessing`` spawn (the policy
in ``kenforma.tools.clash_subprocess``). Spawn would have to rebuild
the OCC builder from a serialized solid, which changes TShape
identity and TopTools map order, so the crash may not reproduce. The
cost of forking a multi-threaded GUI process is bounded by the short
timeout and the kill switch above.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import time

#: Seconds to wait for the forked copy. A copy that runs longer is
#: killed and the build runs in-process as before: a timeout is not
#: evidence of a crash.
PROBE_TIMEOUT_S: float = 15.0

#: Environment variable that turns the probe off when set to ``0``.
PROBE_ENV: str = 'KENFORMA_ROUNDING_PROBE'

#: Signals that mean OCC itself crashed. Anything else that ends the
#: copy (SIGKILL from the OOM killer, SIGINT, SIGTERM) is not evidence
#: about the build, so the caller runs ``Build()`` itself.
CRASH_SIGNALS = frozenset(
    getattr(signal, name) for name in
    ('SIGSEGV', 'SIGBUS', 'SIGILL', 'SIGFPE', 'SIGABRT')
    if hasattr(signal, name))

_NO_CRASH = object()
_VERDICTS: dict = {}
_VERDICTS_MAX = 256


def probe_enabled() -> bool:
    """False when ``KENFORMA_ROUNDING_PROBE=0`` turns the probe off."""
    return os.environ.get(PROBE_ENV, '1').strip() != '0'


def probe_key(solid, edges, ft, size_mm, shape=None):
    """Session memo key: BRep, edges, type, size and builder params.

    ``shape`` is the builder-shaping parameters (chamfer mode and the
    rounding ``params`` dict, or an equivalent canonical tuple). A
    digest of it is appended so a change of ``distance2``, angle,
    flip, or a per-set fillet radius cannot reuse another
    configuration's verdict. ``None`` when the solid cannot be
    written, which means no memo.
    """
    try:
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        text = breptools.WriteToString(solid)
        emap = TopTools_IndexedMapOfShape()
        topexp.MapShapes(solid, TopAbs_EDGE, emap)
        picked = tuple(sorted(emap.FindIndex(e) for e in edges))
    except Exception:
        return None
    digest = hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest()
    payload = json.dumps(shape, sort_keys=True, default=repr).encode()
    return (digest, picked, ft, round(float(size_mm), 9),
            hashlib.sha256(payload).hexdigest())


def remembered_crash_signal(builder, key, timeout_s: float = PROBE_TIMEOUT_S):
    """``build_crash_signal`` with a per-session memo on ``key``.

    A finished copy and a crash are remembered; a timeout or a skipped
    probe is not, so the next evaluate tries again.
    """
    if key is not None and key in _VERDICTS:
        hit = _VERDICTS[key]
        return None if hit is _NO_CRASH else hit
    status = {}
    sig = build_crash_signal(builder, timeout_s, _status=status)
    if key is not None and status.get('finished'):
        if len(_VERDICTS) >= _VERDICTS_MAX:
            _VERDICTS.pop(next(iter(_VERDICTS)))
        _VERDICTS[key] = _NO_CRASH if sig is None else sig
    return sig


def edges_touch_freeform(solid, edges) -> bool:
    """True when any of ``edges`` bounds a non-analytic face of ``solid``."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import (
        GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere,
        GeomAbs_Torus,
    )
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    from OCC.Core.TopoDS import topods

    analytic = (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone,
                GeomAbs_Sphere, GeomAbs_Torus)
    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
    for edge in edges:
        if not ancestors.Contains(edge):
            continue
        for face in ancestors.FindFromKey(edge):
            kind = BRepAdaptor_Surface(topods.Face(face)).GetType()
            if kind not in analytic:
                return True
    return False


def build_crash_signal(builder, timeout_s: float = PROBE_TIMEOUT_S,
                       _status=None):
    """Run ``builder.Build()`` in a forked copy; return its fatal signal.

    ``None`` means the copy finished (whether or not OCC succeeded), the
    probe timed out, ``fork`` is unavailable, or ``fork`` / ``waitpid``
    failed, the kill switch is set, or the copy died of a signal outside
    ``CRASH_SIGNALS``. The caller then runs ``Build()`` itself.
    """
    if not hasattr(os, 'fork') or not probe_enabled():
        return None
    import warnings

    with warnings.catch_warnings():
        # 3.12 warns on fork() in a multi-threaded process. The copy
        # only runs OCC and leaves through os._exit. Fork is
        # deliberate: spawn would rebuild the OCC builder.
        warnings.simplefilter('ignore', DeprecationWarning)
        try:
            pid = os.fork()
        except OSError:
            return None
    if pid == 0:  # pragma: no cover - runs in the forked copy
        try:
            # The copy exists to absorb a crash; keep faulthandler's
            # "Fatal Python error" dump for it out of the session.
            import faulthandler
            faulthandler.disable()
            builder.Build()
        finally:
            os._exit(0)
    reaped = False
    try:
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                done, status = os.waitpid(pid, os.WNOHANG)
            except ChildProcessError:
                reaped = True
                return None
            if done:
                reaped = True
                break
            if time.monotonic() > deadline:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
                try:
                    os.waitpid(pid, 0)
                except ChildProcessError:
                    pass
                reaped = True
                return None
            time.sleep(0.005)
        if os.WIFSIGNALED(status):
            sig = os.WTERMSIG(status)
            if sig not in CRASH_SIGNALS:
                return None
            if _status is not None:
                _status['finished'] = True
            return sig
        if _status is not None:
            _status['finished'] = True
        return None
    except BaseException:
        if reaped:
            # The pid is gone and may already belong to someone else.
            raise
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        try:
            os.waitpid(pid, 0)
        except (ChildProcessError, OSError):
            pass
        raise


def crash_sentence(name, ft, n_edges, selector, at, sig) -> str:
    try:
        label = signal.Signals(sig).name
    except (ValueError, TypeError):
        label = f'signal {sig}'
    size_word = 'radius' if ft == 'fillet' else 'distance'
    return (
        f"'{name}': OpenCASCADE crashed ({label}) while trying to {ft} "
        f"the {n_edges} edges of {selector!r} at {at}. The {ft} was "
        f"tried in a separate process first, so the crash did not end "
        f"the session. Try a different {size_word}, or round fewer "
        f"edges (on a lofted vane, name only its root edges)."
    )


def invalid_sentence(name, ft, n_edges, selector, at) -> str:
    size_word = 'radius' if ft == 'fillet' else 'distance'
    return (
        f"'{name}': OpenCASCADE built an invalid solid for the {ft} of "
        f"the {n_edges} edges of {selector!r} at {at} "
        f"(BRepCheck_Analyzer reports it invalid), so it is not "
        f"exported. Try a different {size_word}, or round fewer edges "
        f"(on a lofted vane, name only its root edges)."
    )
