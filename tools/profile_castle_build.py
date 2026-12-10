#!/usr/bin/env python3
"""CPU build profile of examples/castle_dice_tower.kenforma.

Measure only. Does not change the part, the evaluator, or the paint
path. ``kenforma run`` / F5 does not invoke OpenCASCADE; OCC fuse,
cut, and tessellation belong to ``export_step`` and are reported as
skipped on a box without pythonocc-core.

    python3 tools/profile_castle_build.py
    python3 tools/profile_castle_build.py --py-spy
    python3 tools/profile_castle_build.py --json out/castle_build_profile.json

``--py-spy`` runs a second plain build under ``py-spy record`` when
the binary is on PATH and ptrace is allowed. A permission error is
recorded, not retried.
"""

from __future__ import annotations

import argparse
import cProfile
import io
import json
import os
import pstats
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

CASTLE = _REPO_ROOT / 'examples' / 'castle_dice_tower.kenforma'
PROFILE_TOP = 15


class SpanClock:
    """Inclusive wall-clock buckets. Re-entrant per name."""

    def __init__(self) -> None:
        self.seconds: dict[str, float] = defaultdict(float)
        self.counts: dict[str, int] = defaultdict(int)
        self._depth: dict[str, int] = defaultdict(int)

    @contextmanager
    def span(self, name: str):
        self._depth[name] += 1
        t0 = time.perf_counter()
        try:
            yield
        finally:
            dt = time.perf_counter() - t0
            self._depth[name] -= 1
            if self._depth[name] == 0:
                self.seconds[name] += dt
                self.counts[name] += 1


def _wrap(clock: SpanClock, owner, name: str, bucket: str, kind_of=None):
    original = getattr(owner, name)

    def wrapped(*args, **kwargs):
        label = bucket
        if kind_of is not None:
            label = kind_of(*args, **kwargs)
        with clock.span(label):
            return original(*args, **kwargs)

    wrapped.__name__ = getattr(original, '__name__', name)
    wrapped.__qualname__ = getattr(original, '__qualname__', name)
    return original, wrapped


def _kind_from_node_arg(*args, **kwargs) -> str:
    # Part._register_feature(self, node)
    node = args[1] if len(args) > 1 else kwargs.get('node')
    kind = getattr(node, 'kind', None) or 'unknown'
    return f'feature:{kind}'


def install_build_hooks(clock: SpanClock) -> list:
    """Patch the F5 / ``KenformaRunner.run`` hot path. Restored by caller."""
    from kenforma.geometry import _propagation
    from kenforma.part import Part
    from kenforma.part.feature_names import OccurrenceFeatureIndex
    from kenforma.runner import KenformaRunner

    patches = []

    def _install(owner, name, bucket, kind_of=None):
        original, wrapped = _wrap(clock, owner, name, bucket, kind_of)
        setattr(owner, name, wrapped)
        patches.append((owner, name, original))

    _install(Part, '_register_feature', 'feature:unknown', _kind_from_node_arg)
    _install(Part, '_rebuild_face_registry', 'step:face_registry_rebuild')
    _install(Part, 'named_face', 'step:named_face')
    _install(_propagation, 'propagate_all', 'step:propagate_all')
    _install(OccurrenceFeatureIndex, '__init__', 'step:occurrence_index')
    _install(KenformaRunner, '_check_sketch', 'step:sketch_solve')
    return patches


def restore_hooks(patches: list) -> None:
    for owner, name, original in patches:
        setattr(owner, name, original)


def run_castle(clock: SpanClock | None = None):
    from kenforma.runner import KenformaRunner
    t0 = time.perf_counter()
    result = KenformaRunner().run(str(CASTLE))
    elapsed = time.perf_counter() - t0
    if clock is not None:
        clock.seconds['phase:execute_and_check'] += elapsed
        clock.counts['phase:execute_and_check'] += 1
    if not result.success or result.part is None:
        raise SystemExit(
            f'castle_dice_tower did not build: {result.errors}')
    return result, elapsed


def time_sdf_codegen(part, clock: SpanClock) -> tuple[str, float]:
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, apply_frag_template
    from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
    from kenforma.gpu.face_highlight import face_highlight_glsl
    from kenforma.gpu.material_texture import material_fetch_glsl
    from kenforma.ui.gl.dense_paint import sdf_bool_op_count

    compiler = GlslSdfCompiler()
    with clock.span('step:sdf_codegen'):
        glsl = compiler.compile(part)
    subs = {
        'SDF_SCENE': glsl,
        'SDF_INSTANCE_ID_STUB': '',
        'BRICK_FETCH': BRICK_FETCH_GLSL,
        'FACE_HIGHLIGHT': face_highlight_glsl(),
        'MATERIAL_FETCH': material_fetch_glsl(),
    }
    with clock.span('step:shader_assemble'):
        apply_frag_template(_FRAG_TEMPLATE, subs)
    return glsl, float(sdf_bool_op_count(glsl))


def time_occ_export(part, clock: SpanClock) -> str:
    """OCC fuse / cut / tessellation live here, not on F5."""
    try:
        import OCC  # noqa: F401
    except ImportError:
        clock.seconds['step:occ_export'] = 0.0
        clock.counts['step:occ_export'] = 0
        return 'skipped (no pythonocc-core) — not on kenforma run / F5'
    from kenforma.export import export_step
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / 'castle.step'
        with clock.span('step:occ_export'):
            written = export_step(part, str(dest))
        if not written.success:
            return 'ran, failed: ' + '; '.join(written.errors or ['?'])
        return 'ran (export_step: OCC boolean / tessellation)'


def feature_kind_rows(part, clock: SpanClock) -> list[dict]:
    counts: dict[str, int] = defaultdict(int)
    for node in getattr(part, '_features', []) or []:
        counts[node.kind] += 1
    rows = []
    for kind, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        key = f'feature:{kind}'
        rows.append({
            'kind': kind,
            'count': n,
            'seconds': clock.seconds.get(key, 0.0),
            'calls': clock.counts.get(key, 0),
        })
    return rows


def step_rows(clock: SpanClock) -> list[dict]:
    keys = [
        'phase:execute_and_check',
        'step:face_registry_rebuild',
        'step:propagate_all',
        'step:occurrence_index',
        'step:named_face',
        'step:sketch_solve',
        'step:sdf_codegen',
        'step:shader_assemble',
        'step:occ_export',
        'step:tessellation',
    ]
    clock.seconds.setdefault('step:tessellation', 0.0)
    clock.counts.setdefault('step:tessellation', 0)
    rows = []
    for key in keys:
        rows.append({
            'step': key,
            'seconds': clock.seconds.get(key, 0.0),
            'calls': clock.counts.get(key, 0),
        })
    return rows


def cprofile_top(profiler: cProfile.Profile, n: int = PROFILE_TOP) -> list[dict]:
    stream = io.StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.sort_stats('cumulative')
    rows = []
    for func, (_cc, nc, _tt, ct, _callers) in stats.stats.items():
        filename, line, name = func
        rows.append({
            'cumulative_s': ct,
            'ncalls': nc,
            'file': filename,
            'line': line,
            'function': name,
        })
    rows.sort(key=lambda r: -r['cumulative_s'])
    return rows[:n]


def format_hotspot(row: dict) -> str:
    path = row['file']
    if 'kenforma' in path.replace('\\', '/'):
        marker = path.replace('\\', '/')
        path = marker[marker.index('kenforma'):]
    else:
        path = os.path.basename(path)
    return (
        f"{row['cumulative_s']:8.3f} s  {row['ncalls']:>8}  "
        f"{path}:{row['line']}  {row['function']}"
    )


def run_cprofile_build() -> tuple[object, float, list[dict]]:
    profiler = cProfile.Profile()
    t0 = time.perf_counter()
    profiler.enable()
    result, _elapsed = run_castle()
    profiler.disable()
    wall = time.perf_counter() - t0
    return result, wall, cprofile_top(profiler)


def which_py_spy() -> str | None:
    return shutil.which('py-spy')


def run_py_spy(out_svg: Path) -> dict:
    exe = which_py_spy()
    if exe is None:
        return {'ok': False, 'reason': 'py-spy not on PATH'}
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    child_cmd = [
        sys.executable, '-c',
        'from kenforma.runner import KenformaRunner; '
        f'KenformaRunner().run({str(CASTLE)!r})',
    ]
    # ``py-spy record -- python`` hits ``No child process (os error 10)``
    # in some sandboxes. Spawn the build and attach for a fixed window.
    child = subprocess.Popen(child_cmd)
    cmd = [
        exe, 'record',
        '-o', str(out_svg),
        '--rate', '200',
        '--duration', '12',
        '--pid', str(child.pid),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=60)
        child.wait(timeout=180)
    except subprocess.TimeoutExpired:
        child.kill()
        return {'ok': False, 'reason': 'py-spy timed out'}
    if proc.returncode != 0 or not out_svg.is_file():
        err = (proc.stderr or proc.stdout or '').strip()
        return {
            'ok': False,
            'reason': err or f'py-spy exit {proc.returncode}',
            'command': cmd,
        }
    return {
        'ok': True,
        'svg': str(out_svg),
        'command': cmd,
        'stderr': proc.stderr,
    }


def profile_castle(*, with_cprofile: bool = True,
                   with_hooks: bool = True,
                   with_sdf: bool = True,
                   with_occ: bool = True) -> dict:
    clock = SpanClock()
    patches = install_build_hooks(clock) if with_hooks else []
    try:
        result, build_s = run_castle(clock)
    finally:
        restore_hooks(patches)

    part = result.part
    kinds = feature_kind_rows(part, clock)
    glsl = ''
    n_bools = 0
    if with_sdf:
        glsl, n_bools = time_sdf_codegen(part, clock)
    occ_note = 'skipped'
    if with_occ:
        occ_note = time_occ_export(part, clock)

    cprof_rows: list[dict] = []
    cprof_wall = None
    if with_cprofile:
        _result2, cprof_wall, cprof_rows = run_cprofile_build()

    report = {
        'part': 'castle_dice_tower',
        'path': str(CASTLE),
        'features': len(getattr(part, 'features', []) or []),
        'kinds': {row['kind']: row['count'] for row in kinds},
        'build_s': build_s,
        'cprofile_wall_s': cprof_wall,
        'sdf_chars': len(glsl),
        'sdf_bools': int(n_bools),
        'occ_export': occ_note,
        'per_feature_kind': kinds,
        'per_step': step_rows(clock),
        'cprofile_top': cprof_rows,
        'note': (
            'build_s is KenformaRunner.run (execute + sketch check). '
            'SDF codegen is view_load, not build. OCC boolean / fuse / '
            'cut / tessellation are export_step, not F5.'
        ),
    }
    return report


def print_report(report: dict) -> None:
    print()
    print('CPU build profile — castle_dice_tower (measure only)')
    print(f"features={report['features']}  kinds={report['kinds']}")
    print(f"build_s={report['build_s']:.3f}  "
          f"cprofile_wall_s={_fmt(report.get('cprofile_wall_s'))}  "
          f"sdf_chars={report['sdf_chars']}  "
          f"sdf_bools={report['sdf_bools']}")
    print(f"OCC / tessellation: {report['occ_export']}")
    print(report['note'])
    print()
    print('Per feature kind (inclusive wall inside Part._register_feature)')
    print(f"{'kind':<16} {'n':>5}  {'seconds':>9}  {'calls':>7}")
    print('-' * 44)
    for row in report['per_feature_kind']:
        print(
            f"{row['kind']:<16} {row['count']:>5}  "
            f"{row['seconds']:9.3f}  {row['calls']:7d}"
        )
    print()
    print('Per step')
    print(f"{'step':<32} {'seconds':>9}  {'calls':>9}")
    print('-' * 54)
    for row in report['per_step']:
        print(
            f"{row['step']:<32} {row['seconds']:9.3f}  {row['calls']:9d}"
        )
    print()
    print(f'Top {PROFILE_TOP} cProfile hotspots (cumulative seconds)')
    print(f"{'cumul':>10}  {'ncalls':>8}  location")
    print('-' * 72)
    for row in report.get('cprofile_top') or []:
        print(format_hotspot(row))
    print()


def _fmt(value) -> str:
    if value is None:
        return '--'
    return f'{value:.3f}'


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='cProfile / hook profile of castle_dice_tower.')
    parser.add_argument('--py-spy', action='store_true',
                        help='Also record a py-spy flame SVG.')
    parser.add_argument('--py-spy-out', type=Path,
                        default=_REPO_ROOT / 'out' / 'castle_build_pyspy.svg')
    parser.add_argument('--no-cprofile', action='store_true')
    parser.add_argument('--json', type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    report = profile_castle(with_cprofile=not args.no_cprofile)
    print_report(report)
    if args.py_spy:
        spy = run_py_spy(args.py_spy_out)
        report['py_spy'] = {
            'ok': spy.get('ok'),
            'reason': spy.get('reason'),
            'svg': spy.get('svg'),
        }
        if spy.get('ok'):
            print(f"py-spy wrote {spy['svg']}")
        else:
            print(f"py-spy skipped: {spy.get('reason')}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(report, indent=2, default=str) + '\n',
            encoding='utf-8')
        print(f'Wrote {args.json}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
