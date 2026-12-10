#!/usr/bin/env python3
"""
Open the generated scale assemblies through the real open path.

``KenformaRunner.run`` is what ``MainWindow._run`` calls. After it
returns, the window calls ``report_clashes`` and then
``viewport.load_assembly``. This harness does those stages in that
order, in a fresh child process per ``(family, form, size)``, with a
wall-time limit and an RSS limit. A hang or an out-of-memory kill is
recorded as ``broke at <stage>: timeout|OOM|error <type>`` and the
ladder for that family and form stops. Later sizes are ``not run``.

Paint order, read off ``kenforma/ui/mainwindow.py`` ``_run``: the
viewport does not paint before the solve. ``KenformaRunner.run``
solves, then the window reports clashes, then it loads the viewport.
Open-to-first-paint therefore includes the solve and the clash.
Open-to-interactive stops after clash and does not include GPU prep
or the first paint. GPU prep and the first paint run only with
``--gpu``; the pytest tier marks those tests ``gpu`` and ``display``
and the headless CI run leaves the columns ``not run``.

Per-stage RSS is the high-water mark of VmRSS while that stage was
the current one. Part builds are nested inside source execution;
their time is subtracted out of parse/exec so the two columns do not
overlap. ``Assembly._resolve_part`` memoises a part file within one
open (#2571). The first insert of a file runs it. A later insert of
the same file, bytes, and parameters is a memo hit: instanced N is
one plate, so hits are N-1; distinct is about N/10 files, so hits
are N minus that count. The ladder times that open with the memo
on, which is the cost a user pays. B-rep is not built by the runner.
``report_clashes`` evaluates it, and ``find_clashes`` memoizes by
``id(Part)``.

``solve_assembly`` records a read-only compile/iterate split
(``last_solve_split``, Kernel seat). XLA compile time is 0 when the
gradient backend is not JAX — that block did not run.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from gen_scale_assembly import (  # noqa: E402
    FAMILIES,
    FORMS,
    LADDER_SIZES,
    default_output_dir,
    generate,
)

ROW_PREFIX = 'LADDER_ROW '
STAGE_ORDER = (
    'parse_exec',
    'part_build',
    'solve',
    'clash',
    'gpu_prep',
    'gpu_upload_paint',
)

#: What MainWindow._run actually does. Kept next to the sums below.
PAINT_ORDER = (
    'MainWindow._run calls KenformaRunner.run (parse/exec, part builds, '
    'sketch checks, solve_assembly) and only then report_clashes and '
    'viewport.load_assembly. The viewport does not paint before the '
    'solve. Open-to-first-paint includes solve and clash. '
    'Open-to-interactive stops after clash.'
)


def broke_at(stage: str, kind: str) -> str:
    """``broke at <stage>: timeout|OOM|error <type>``."""
    return f'broke at {stage}: {kind}'


def current_rss_mb(pid: int | None = None) -> float:
    """VmRSS in mebibytes. ``pid`` defaults to this process."""
    path = Path('/proc/self/status' if pid is None else f'/proc/{pid}/status')
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return 0.0
    for line in text.splitlines():
        if line.startswith('VmRSS:'):
            return int(line.split()[1]) / 1024.0
    return 0.0


def _have(module: str) -> bool:
    try:
        __import__(module)
    except ImportError:
        return False
    return True


def machine_spec() -> dict:
    """What this process is running on. No invented device names."""
    cpu = ''
    try:
        for line in Path('/proc/cpuinfo').read_text(encoding='utf-8').splitlines():
            if line.startswith('model name'):
                cpu = line.split(':', 1)[1].strip()
                break
    except OSError:
        cpu = ''
    ram = ''
    try:
        for line in Path('/proc/meminfo').read_text(encoding='utf-8').splitlines():
            if line.startswith('MemTotal:'):
                ram = f'{int(line.split()[1]) / 1024.0 / 1024.0:.1f} GiB'
                break
    except OSError:
        ram = ''
    occ = 'not installed'
    try:
        import OCC  # type: ignore
        occ = str(getattr(OCC, 'VERSION', 'installed'))
    except ImportError:
        pass
    jax_desc = 'not installed'
    try:
        import jax
        jax_desc = f'{jax.__version__} backend={jax.default_backend()}'
    except Exception:
        # ImportError, or a broken install that raises on import.
        jax_desc = 'not installed'
    import platform
    return {
        'python': platform.python_version(),
        'platform': platform.platform(),
        'cpu': cpu or platform.processor() or 'unknown',
        'cpu_count': os.cpu_count(),
        'ram': ram or 'unknown',
        'occ': occ,
        'jax': jax_desc,
        'display': os.environ.get('DISPLAY', ''),
        'pyqt6': _have('PyQt6'),
        'pyopengl': _have('OpenGL'),
    }


class _RssSampler(threading.Thread):
    def __init__(self, stage_of):
        super().__init__(daemon=True)
        self._stage_of = stage_of
        self.by_stage: dict[str, float] = {}
        self.peak = 0.0
        self._stop = threading.Event()

    def run(self):
        while not self._stop.is_set():
            mb = current_rss_mb()
            if mb > self.peak:
                self.peak = mb
            stage = self._stage_of()
            prev = self.by_stage.get(stage, 0.0)
            if mb > prev:
                self.by_stage[stage] = mb
            self._stop.wait(0.05)

    def stop(self):
        self._stop.set()


class _Probe:
    def __init__(self, stage_path: Path, progress_path: Path):
        self.stage = 'parse_exec'
        self.stage_path = stage_path
        self.progress_path = progress_path
        self.in_resolve = 0
        self.nested_runs = 0
        self.part_build_s = 0.0
        self.sketch_s = 0.0
        self.brep_s = 0.0
        self.brep_evals = 0
        self.resolves = 0
        self.memo_hits = 0
        self.distinct: set[str] = set()
        self.solve_s = 0.0
        # Stays true after the first _resolve_part. The kill label then
        # remains part_build until solve_assembly starts, instead of
        # flipping back to parse_exec between inserts.
        self.builds_started = False
        self._set('parse_exec')

    def _set(self, stage: str) -> None:
        self.stage = stage
        try:
            self.stage_path.write_text(stage, encoding='utf-8')
        except OSError:
            pass

    def release_resolve(self) -> None:
        """Leave the stage on part_build once a resolve has started.

        The parent reads stage.txt when it kills the child. Resetting
        to parse_exec between inserts made a distinct 10k timeout land
        on whichever line was running. solve_assembly is what advances
        the stage. The recorded break is that wall-clock kill, not an
        exception from the part.
        """
        if not self.builds_started:
            self._set('parse_exec')

    def commit(self, stage: str, payload: dict) -> None:
        row = {'stage': stage, **payload}
        try:
            with self.progress_path.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps(row) + '\n')
                handle.flush()
        except OSError:
            pass


def _install_probes(probe: _Probe) -> None:
    """Count and time the stages from outside the product, where a wrap
    is enough. The XLA split is the one place that is not: the harness
    reads ``last_solve_split`` from the solver.
    """
    from kenforma.assembly import Assembly
    from kenforma.assembly.solver import solve_assembly
    from kenforma.runner import KenformaRunner
    from kenforma.solver import ConstraintSolver

    orig_resolve = Assembly._resolve_part
    orig_run = KenformaRunner.run
    orig_sketch = ConstraintSolver.solve
    orig_asm = solve_assembly

    def resolve(self, path, *args, **kwargs):
        # ``parameters`` and anything added later are forwarded.
        # The wrap times and counts. It does not change the memo.
        probe.in_resolve += 1
        probe.builds_started = True
        probe._set('part_build')
        before = probe.nested_runs
        t0 = time.perf_counter()
        try:
            part = orig_resolve(self, path, *args, **kwargs)
        finally:
            probe.part_build_s += time.perf_counter() - t0
            probe.in_resolve -= 1
            probe.release_resolve()
        if probe.nested_runs == before:
            probe.memo_hits += 1
        else:
            probe.resolves += 1
            probe.distinct.add(str(Path(path).resolve()))
        return part

    def run(self, file_path, *args, **kwargs):
        if probe.in_resolve:
            probe.nested_runs += 1
        return orig_run(self, file_path, *args, **kwargs)

    def solve_sketch(self, sketch):
        t0 = time.perf_counter()
        try:
            return orig_sketch(self, sketch)
        finally:
            if probe.in_resolve:
                probe.sketch_s += time.perf_counter() - t0

    def solve_asm(*args, **kwargs):
        # Commit the builds before the solve, so a kill during
        # solve_assembly still has parse's nested cost. parse/exec
        # itself is only known once the runner returns.
        probe.commit('part_build', _stage(
            probe.part_build_s,
            getattr(probe, 'sampler', None) and probe.sampler.by_stage.get('part_build'),
            distinct_builds=len(probe.distinct),
            repeat_builds=max(0, probe.resolves - len(probe.distinct)),
            memo_hits=probe.memo_hits,
            resolves=probe.resolves,
            sketch_s=round(probe.sketch_s, 6),
            partial=True,
        ))
        probe._set('solve')
        t0 = time.perf_counter()
        try:
            return orig_asm(*args, **kwargs)
        finally:
            probe.solve_s += time.perf_counter() - t0

    Assembly._resolve_part = resolve
    KenformaRunner.run = run
    ConstraintSolver.solve = solve_sketch
    # solve_assembly is a module function the runner imported by name.
    # Patch both the module and the runner's binding.
    import kenforma.assembly.solver as solver_mod
    import kenforma.runner as runner_mod
    solver_mod.solve_assembly = solve_asm
    runner_mod.solve_assembly = solve_asm

    try:
        from kenforma.export.step import FeatureEvaluator
    except ImportError:
        return

    orig_eval = FeatureEvaluator.evaluate

    def evaluate(self, *args, **kwargs):
        t0 = time.perf_counter()
        try:
            return orig_eval(self, *args, **kwargs)
        finally:
            probe.brep_s += time.perf_counter() - t0
            probe.brep_evals += 1

    FeatureEvaluator.evaluate = evaluate


def _stage(seconds, peak, status='ok', **extra) -> dict:
    row = {
        'seconds': None if seconds is None else round(float(seconds), 6),
        'peak_rss_mb': None if peak is None else round(float(peak), 1),
        'status': status,
    }
    row.update(extra)
    return row


def _not_run(reason: str) -> dict:
    return _stage(None, None, status='not run', reason=reason)


def _solve_split(result) -> dict:
    """Backend, graph, and XLA compile versus iterate.

    ``last_solve_split`` is the Kernel-seat hook. Without it the whole
    solve is reported as iterate time and compile is null — not a zero
    we did not measure.
    """
    solved = getattr(result, 'assembly_solve_result', None)
    split = None
    try:
        from kenforma.assembly.solver import last_solve_split
        split = last_solve_split()
    except ImportError:
        split = None
    backend = ''
    gradient = ''
    graph = ''
    compile_s = None
    iterate_s = None
    if split:
        backend = split.get('backend') or ''
        gradient = split.get('gradient_backend') or ''
        graph = split.get('graph') or ''
        compile_s = split.get('compile_s')
        iterate_s = split.get('iterate_s')
    if solved is not None:
        gradient = gradient or getattr(solved, 'gradient_backend', '') or ''
        backend = backend or 'dense'
    if not graph:
        graph = 'sparse' if backend and backend != 'dense' else (
            'dense' if backend else '')
    out = {
        'backend': backend,
        'gradient_backend': gradient,
        'graph': graph,
        'xla_compile_s': None if compile_s is None else round(float(compile_s), 6),
        'iterate_s': None if iterate_s is None else round(float(iterate_s), 6),
        'n_iter': None if solved is None else int(getattr(solved, 'n_iter', 0) or 0),
        'converged': None if solved is None else bool(getattr(solved, 'converged', False)),
        'n_free_instances': None if solved is None else int(
            getattr(solved, 'n_free_instances', 0) or 0),
        'n_constraints': None if solved is None else int(
            getattr(solved, 'n_constraints', 0) or 0),
        'residual': None if solved is None else float(getattr(solved, 'residual', 0.0) or 0.0),
        'message': '' if solved is None else str(getattr(solved, 'message', '') or ''),
    }
    if gradient and gradient != 'jax' and compile_s is not None:
        out['xla_note'] = (
            f'gradient_backend={gradient}; the JAX warmup did not run. '
            f'xla_compile_s is the measured time of that block.'
        )
    elif compile_s is None:
        out['xla_note'] = (
            'last_solve_split is absent; xla_compile_s was not measured.'
        )
    return out


def _time_gpu(assembly, probe: _Probe, sampler: _RssSampler) -> tuple[dict, dict]:
    """CPU compile, then one real paint. Import failure is ``not run``."""
    skipped = (
        'GPU columns run only under the gpu and display markers. '
        'This process was started with --gpu, but the GL stack did not import.'
    )
    try:
        from PyQt6.QtWidgets import QApplication
        from kenforma.ui.gl.viewport import KenformaGLViewport
    except ImportError as exc:
        reason = f'{skipped} {type(exc).__name__}: {exc}'
        return _not_run(reason), _not_run(reason)

    probe._set('gpu_prep')
    try:
        app = QApplication.instance() or QApplication([])
        view = KenformaGLViewport()
        view.resize(640, 480)
        view.show()
        app.processEvents()
        upload_box = {'s': 0.0}

        def _wrap(name):
            orig = getattr(view, name, None)
            if not callable(orig):
                return

            def wrapped(*args, _orig=orig, **kwargs):
                t0 = time.perf_counter()
                try:
                    return _orig(*args, **kwargs)
                finally:
                    upload_box['s'] += time.perf_counter() - t0

            setattr(view, name, wrapped)

        for method in (
            '_upload_bvh_nodes',
            '_upload_transform_texture',
            '_upload_material_texture',
            '_upload_lod_cut',
            '_upload_brick_textures',
        ):
            _wrap(method)

        t0 = time.perf_counter()
        view.load_assembly(assembly)
        prep_s = time.perf_counter() - t0
        stats = getattr(view._compiler, 'last_compile_stats', None)
        prep = _stage(
            prep_s, sampler.by_stage.get('gpu_prep'),
            compile_ms=None if stats is None else round(float(stats.compile_ms), 3),
            bvh_build_ms=None if stats is None else round(float(stats.bvh_build_ms), 3),
            distinct_shapes=None if stats is None else int(stats.distinct_shapes),
            instance_count=None if stats is None else int(stats.instance_count),
            bvh_node_count=None if stats is None else int(stats.bvh_node_count),
            sdf_chars=None if stats is None else int(stats.sdf_chars),
            dispatch='' if stats is None else str(stats.dispatch),
            update='' if stats is None else str(stats.update),
        )
        probe.commit('gpu_prep', prep)

        probe._set('gpu_upload_paint')
        before = int(getattr(view, '_paint_count', 0) or 0)
        t1 = time.perf_counter()
        view.repaint()
        app.processEvents()
        paint_s = time.perf_counter() - t1
        after = int(getattr(view, '_paint_count', 0) or 0)
        frames = list(getattr(view, '_frame_times_ms', []) or [])
        paint = _stage(
            paint_s, sampler.by_stage.get('gpu_upload_paint'),
            upload_s=round(upload_box['s'], 6),
            first_paint_cpu_ms=None if not frames else round(float(frames[0]), 3),
            paint_count=after,
            painted=after > before,
        )
        if after <= before:
            paint['status'] = 'broke'
            paint['reason'] = broke_at(
                'gpu_upload_paint', 'error RuntimeError')
            # A widget that never entered paintGL did not paint.
            # Keep the measured wall; the caller turns this into a break.
        probe.commit('gpu_upload_paint', paint)
        return prep, paint
    except Exception as exc:  # noqa: BLE001 — record the stage, do not hang
        stage = probe.stage if probe.stage in ('gpu_prep', 'gpu_upload_paint') else 'gpu_prep'
        failed = _stage(
            None, sampler.by_stage.get(stage), status='broke',
            reason=broke_at(stage, f'error {type(exc).__name__}'),
            detail=str(exc)[:400],
        )
        empty = _not_run(f'not reached after {stage}')
        if stage == 'gpu_prep':
            return failed, empty
        return _not_run('gpu_prep completed before the paint failed'), failed


def open_document(path: str, *, gpu: bool, stage_path: Path,
                  progress_path: Path, manifest: dict | None = None) -> dict:
    """Open one document on the GUI's path. Called in the child."""
    probe = _Probe(stage_path, progress_path)
    sampler = _RssSampler(lambda: probe.stage)
    probe.sampler = sampler
    sampler.start()
    manifest = manifest or {}
    stages: dict[str, dict] = {}
    broke = None
    counted = {
        'n_instances': None,
        'n_parts': None,
        'n_mates': None,
    }
    try:
        _install_probes(probe)
        from kenforma.runner import KenformaRunner
        from kenforma.ui.interference import report_clashes

        probe._set('parse_exec')
        t0 = time.perf_counter()
        result = KenformaRunner().run(path)
        runner_s = time.perf_counter() - t0
        parse_s = runner_s - probe.part_build_s - probe.solve_s
        if parse_s < 0:
            # Clock noise if a wrap and the outer timer disagree by
            # a microsecond. Clamp rather than publish a negative.
            parse_s = 0.0

        assembly = getattr(result, 'assembly', None)
        if assembly is not None:
            counted['n_instances'] = int(assembly.n_instances)
            counted['n_mates'] = int(assembly.n_mates)
            parts = [inst.part for inst in assembly.instances if inst.part is not None]
            counted['n_parts'] = len({id(part) for part in parts})
            counted['n_part_files'] = len({str(inst.source_path) for inst in assembly.instances})

        stages['parse_exec'] = _stage(
            parse_s, sampler.by_stage.get('parse_exec'),
            success=bool(getattr(result, 'success', False)),
        )
        probe.commit('parse_exec', stages['parse_exec'])

        stages['part_build'] = _stage(
            probe.part_build_s, sampler.by_stage.get('part_build'),
            distinct_builds=len(probe.distinct),
            repeat_builds=max(0, probe.resolves - len(probe.distinct)),
            memo_hits=probe.memo_hits,
            resolves=probe.resolves,
            sketch_s=round(probe.sketch_s, 6),
            brep_s=round(probe.brep_s, 6),
            brep_evals=probe.brep_evals,
            memo_note=(
                'Assembly._resolve_part memoises part files within one '
                'open (#2571). memo_hits counts inserts that returned a '
                'copy without KenformaRunner.run. resolves and '
                'distinct_builds count files that actually ran. '
                'repeat_builds are the same file executed again, which '
                'stays 0 while the memo is on. B-rep is not part of the '
                'runner; brep_s here is FeatureEvaluator time wherever '
                'it ran (the clash path).'
            ),
        )
        probe.commit('part_build', stages['part_build'])

        if not getattr(result, 'success', False):
            err = ''
            errors = getattr(result, 'errors', None) or []
            if errors:
                err = str(errors[0])[:200]
            kind = 'error ExecutionError'
            broke = broke_at('parse_exec', kind)
            stages['parse_exec']['status'] = 'broke'
            stages['parse_exec']['detail'] = err
        elif assembly is None:
            broke = broke_at('parse_exec', 'error RuntimeError')
            stages['parse_exec']['status'] = 'broke'
            stages['parse_exec']['detail'] = 'no Assembly in the namespace'
        else:
            solve_extra = _solve_split(result)
            stages['solve'] = _stage(
                probe.solve_s, sampler.by_stage.get('solve'), **solve_extra,
            )
            probe.commit('solve', stages['solve'])

            probe._set('clash')
            t1 = time.perf_counter()
            report = report_clashes(assembly)
            clash_s = time.perf_counter() - t1
            unavailable = getattr(report, 'unavailable', None)
            n_clashes = None
            status = 'ok'
            if unavailable:
                status = 'unavailable'
            else:
                n_clashes = len(getattr(report, 'clashes', ()) or ())
            n_with_part = sum(
                1 for inst in assembly.instances if inst.part is not None)
            brep_memo = None
            if probe.brep_evals:
                brep_memo = max(0, n_with_part - probe.brep_evals)
            stages['clash'] = _stage(
                clash_s, sampler.by_stage.get('clash'), status=status,
                n_clashes=n_clashes,
                unavailable=unavailable,
                brep_s=round(probe.brep_s, 6),
                brep_evals=probe.brep_evals,
                brep_memo_hits=brep_memo,
            )
            probe.commit('clash', stages['clash'])

            if gpu:
                prep, paint = _time_gpu(assembly, probe, sampler)
                stages['gpu_prep'] = prep
                stages['gpu_upload_paint'] = paint
                for name in ('gpu_prep', 'gpu_upload_paint'):
                    if stages[name].get('status') == 'broke':
                        broke = stages[name].get('reason') or broke_at(
                            name, 'error RuntimeError')
                        break
            else:
                reason = (
                    'skipped. Headless CI does not open a GL context. '
                    'Pass --gpu on a machine with PyQt6 and PyOpenGL '
                    '(pytest markers gpu and display).'
                )
                stages['gpu_prep'] = _not_run(reason)
                stages['gpu_upload_paint'] = _not_run(reason)
                probe.commit('gpu_prep', stages['gpu_prep'])
                probe.commit('gpu_upload_paint', stages['gpu_upload_paint'])
    except MemoryError:
        broke = broke_at(probe.stage, 'OOM')
    except Exception as exc:  # noqa: BLE001 — the child must report, not hang
        broke = broke_at(probe.stage, f'error {type(exc).__name__}')
        stages.setdefault(probe.stage, _stage(
            None, sampler.by_stage.get(probe.stage), status='broke',
            detail=str(exc)[:400],
        ))
    finally:
        sampler.stop()

    for name in STAGE_ORDER:
        stages.setdefault(name, _not_run(
            'not reached' if broke else 'not recorded'))

    interactive = None
    if broke is None or broke.startswith('broke at gpu_'):
        # GPU can fail after the interactive prefix is done.
        parts = []
        ok = True
        for name in ('parse_exec', 'part_build', 'solve', 'clash'):
            stage = stages.get(name) or {}
            if stage.get('status') not in ('ok', 'unavailable'):
                ok = False
                break
            if stage.get('seconds') is not None:
                parts.append(stage['seconds'])
        if ok and len(parts) == 4:
            interactive = round(sum(parts), 6)

    first_paint = None
    if interactive is not None and broke is None:
        prep = stages['gpu_prep']
        paint = stages['gpu_upload_paint']
        if (prep.get('status') == 'ok' and paint.get('status') == 'ok'
                and prep.get('seconds') is not None
                and paint.get('seconds') is not None):
            first_paint = round(
                interactive + prep['seconds'] + paint['seconds'], 6)
        elif prep.get('status') == 'not run':
            first_paint = None

    return {
        'family': manifest.get('family'),
        'form': manifest.get('form'),
        'n_instances': manifest.get('n_instances'),
        'n_parts_authored': manifest.get('n_parts'),
        'n_mates_authored': manifest.get('n_mates'),
        'n_instances_opened': counted['n_instances'],
        'n_parts_opened': counted['n_parts'],
        'n_mates_opened': counted['n_mates'],
        'n_part_files': counted.get('n_part_files'),
        'seed': manifest.get('seed'),
        'mates_per_instance_requested': manifest.get(
            'mates_per_instance_requested'),
        'mates_per_instance_used': manifest.get('mates_per_instance_used'),
        'mate_cap_reason': manifest.get('mate_cap_reason'),
        'document': path,
        'paint_before_solve': False,
        'paint_order': PAINT_ORDER,
        'stages': stages,
        'open_to_interactive_s': interactive,
        'open_to_first_paint_s': first_paint,
        'peak_rss_mb': round(sampler.peak, 1),
        'broke': broke,
        'gpu_requested': bool(gpu),
    }


def _load_progress(path: Path) -> dict[str, dict]:
    found = {}
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return found
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        stage = row.get('stage')
        if stage:
            found[stage] = row
    return found


def _killed_row(job: dict, *, kind: str, elapsed_s: float,
                peak_rss_mb: float) -> dict:
    stage = 'parse_exec'
    stage_path = Path(job['stage_path'])
    try:
        text = stage_path.read_text(encoding='utf-8').strip()
        if text in STAGE_ORDER:
            stage = text
    except OSError:
        pass
    completed = _load_progress(Path(job['progress_path']))
    broke = broke_at(stage, kind)
    stages = {}
    broken_at = STAGE_ORDER.index(stage)
    for name in STAGE_ORDER:
        index = STAGE_ORDER.index(name)
        if name == stage:
            prior = completed.get(name, {})
            stages[name] = _stage(
                prior.get('seconds'), prior.get('peak_rss_mb'),
                status='broke', reason=broke,
                elapsed_s=round(elapsed_s, 3),
            )
        elif index < broken_at and name in completed:
            stages[name] = completed[name]
        else:
            stages[name] = _not_run(f'not run: {broke}')
    manifest = job.get('manifest') or {}
    return {
        'family': manifest.get('family'),
        'form': manifest.get('form'),
        'n_instances': manifest.get('n_instances'),
        'n_parts_authored': manifest.get('n_parts'),
        'n_mates_authored': manifest.get('n_mates'),
        'n_instances_opened': None,
        'n_parts_opened': None,
        'n_mates_opened': None,
        'seed': manifest.get('seed'),
        'mates_per_instance_requested': manifest.get(
            'mates_per_instance_requested'),
        'mates_per_instance_used': manifest.get('mates_per_instance_used'),
        'mate_cap_reason': manifest.get('mate_cap_reason'),
        'document': job.get('document'),
        'paint_before_solve': False,
        'paint_order': PAINT_ORDER,
        'stages': stages,
        'open_to_interactive_s': None,
        'open_to_first_paint_s': None,
        'peak_rss_mb': round(peak_rss_mb, 1),
        'broke': broke_at(stage, kind),
        'gpu_requested': bool(job.get('gpu')),
        'elapsed_s': round(elapsed_s, 3),
    }


def _not_run_row(manifest: dict, form: str, reason: str) -> dict:
    stages = {name: _not_run(reason) for name in STAGE_ORDER}
    return {
        'family': manifest.get('family'),
        'form': form,
        'n_instances': manifest.get('n_instances'),
        'n_parts_authored': manifest.get('n_parts'),
        'n_mates_authored': manifest.get('n_mates'),
        'n_instances_opened': None,
        'n_parts_opened': None,
        'n_mates_opened': None,
        'seed': manifest.get('seed'),
        'mates_per_instance_requested': manifest.get(
            'mates_per_instance_requested'),
        'mates_per_instance_used': manifest.get('mates_per_instance_used'),
        'mate_cap_reason': manifest.get('mate_cap_reason'),
        'document': (manifest.get('forms') or {}).get(form, {}).get('path'),
        'paint_before_solve': False,
        'paint_order': PAINT_ORDER,
        'stages': stages,
        'open_to_interactive_s': None,
        'open_to_first_paint_s': None,
        'peak_rss_mb': None,
        'broke': None,
        'gpu_requested': False,
        'skipped': reason,
    }


def run_isolated(job: dict, *, wall_s: float, rss_mb: float) -> dict:
    """One child. Killed on wall time or RSS, never left to hang."""
    cmd = [sys.executable, str(Path(__file__).resolve()),
           '--child', json.dumps(job)]
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        start_new_session=True,
    )
    out_chunks: list[str] = []
    err_chunks: list[str] = []

    def _close() -> None:
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None and not pipe.closed:
                pipe.close()
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass

    def _drain(pipe, bucket):
        try:
            bucket.append(pipe.read())
        except OSError:
            pass

    threads = [
        threading.Thread(target=_drain, args=(proc.stdout, out_chunks), daemon=True),
        threading.Thread(target=_drain, args=(proc.stderr, err_chunks), daemon=True),
    ]
    for thread in threads:
        thread.start()

    t0 = time.perf_counter()
    peak = 0.0
    reason = None
    while proc.poll() is None:
        rss = current_rss_mb(proc.pid)
        if rss > peak:
            peak = rss
        if rss_mb > 0 and rss > rss_mb:
            reason = 'OOM'
            break
        if wall_s > 0 and (time.perf_counter() - t0) > wall_s:
            reason = 'timeout'
            break
        time.sleep(0.2)

    elapsed = time.perf_counter() - t0
    if reason is not None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass
        proc.wait(timeout=10)
        for thread in threads:
            thread.join(timeout=2)
        row = _killed_row(job, kind=reason, elapsed_s=elapsed, peak_rss_mb=peak)
        err = ''.join(err_chunks)[-400:]
        if err:
            row['stderr_tail'] = err
        _close()
        return row

    for thread in threads:
        thread.join(timeout=5)
    stdout = ''.join(out_chunks)
    stderr = ''.join(err_chunks)
    for line in stdout.splitlines():
        if line.startswith(ROW_PREFIX):
            row = json.loads(line[len(ROW_PREFIX):])
            if peak > (row.get('peak_rss_mb') or 0):
                row['peak_rss_mb'] = round(peak, 1)
            _close()
            return row

    # Died without a row. SIGKILL from outside is OOM; anything else is
    # the exception type if stderr names one, else a bare error.
    kind = 'error ChildExit'
    if proc.returncode is not None and proc.returncode < 0:
        sig = -proc.returncode
        if sig in (signal.SIGKILL, getattr(signal, 'SIGABRT', 6)):
            kind = 'OOM'
    tail = stderr.strip().splitlines()
    if tail:
        last = tail[-1]
        if last.endswith('Error') or 'Error:' in last:
            etype = last.split(':', 1)[0].split()[-1]
            if kind != 'OOM':
                kind = f'error {etype}'
    row = _killed_row(job, kind=kind, elapsed_s=elapsed, peak_rss_mb=peak)
    if stderr:
        row['stderr_tail'] = stderr[-400:]
    _close()
    return row


def _child_main(job: dict) -> int:
    row = open_document(
        job['document'],
        gpu=bool(job.get('gpu')),
        stage_path=Path(job['stage_path']),
        progress_path=Path(job['progress_path']),
        manifest=job.get('manifest') or {},
    )
    print(ROW_PREFIX + json.dumps(row), flush=True)
    return 0


def run_ladder(*, cache_dir: Path, families, sizes, forms, seed: int,
               mates_per_instance: int, gpu: bool, wall_s: float,
               rss_mb: float, stop_on_break: bool = True) -> list[dict]:
    """Generate, then open each document until that series breaks."""
    rows = []
    stopped: set[tuple[str, str]] = set()
    work = Path(cache_dir)
    work.mkdir(parents=True, exist_ok=True)
    for family in families:
        for n in sizes:
            if all((family, form) in stopped for form in forms):
                from gen_scale_assembly import mates_applied, n_distinct_parts
                applied, cap_reason = mates_applied(family, mates_per_instance)
                n_parts = 1 if family == 'instanced' else n_distinct_parts(int(n))
                n_mates = 1 if family == 'instanced' or int(n) == 1 else (
                    1 + applied * (int(n) - 1))
                manifest = {
                    'family': family,
                    'n_instances': int(n),
                    'n_parts': n_parts,
                    'n_mates': n_mates,
                    'seed': seed,
                    'mates_per_instance_requested': mates_per_instance,
                    'mates_per_instance_used': applied,
                    'mate_cap_reason': cap_reason,
                    'forms': {},
                }
                for form in forms:
                    rows.append(_not_run_row(
                        manifest, form,
                        f'not run: {family} stopped at an earlier size',
                    ))
                continue
            manifest = generate(
                family, int(n), work, seed=seed,
                mates_per_instance=mates_per_instance, forms=tuple(forms),
            )
            for form in forms:
                key = (family, form)
                if key in stopped:
                    rows.append(_not_run_row(
                        manifest, form,
                        f'not run: {family} {form} stopped at an earlier size',
                    ))
                    continue
                doc = manifest['forms'][form]['path']
                job_dir = work / '_jobs' / family / f'n{n}' / form
                job_dir.mkdir(parents=True, exist_ok=True)
                stage_path = job_dir / 'stage.txt'
                progress_path = job_dir / 'progress.jsonl'
                stage_path.write_text('parse_exec', encoding='utf-8')
                progress_path.write_text('', encoding='utf-8')
                job_manifest = dict(manifest)
                job_manifest['form'] = form
                job = {
                    'document': doc,
                    'gpu': gpu,
                    'stage_path': str(stage_path),
                    'progress_path': str(progress_path),
                    'manifest': job_manifest,
                }
                print(
                    f'opening {family} {form} n={n} wall={wall_s}s '
                    f'rss={rss_mb} MiB',
                    flush=True,
                )
                row = run_isolated(job, wall_s=wall_s, rss_mb=rss_mb)
                rows.append(row)
                print(
                    f"  -> {row.get('broke') or 'ok'} "
                    f"interactive={row.get('open_to_interactive_s')} "
                    f"rss={row.get('peak_rss_mb')}",
                    flush=True,
                )
                if stop_on_break and row.get('broke'):
                    stopped.add(key)
    return rows


def _fmt_num(value, unit: str, label: str) -> str:
    if value is None:
        return 'not run'
    if isinstance(value, float):
        text = f'{value:.3f}'
    else:
        text = str(value)
    if unit:
        text = f'{text} {unit}'
    if label:
        return f'{text} ({label})'
    return text


def _cell(stage: dict | None, label: str) -> str:
    if not stage:
        return 'not run'
    status = stage.get('status')
    if status == 'not run':
        return 'not run'
    if status == 'broke':
        return stage.get('reason') or 'broke'
    seconds = stage.get('seconds')
    if status == 'unavailable':
        shown = _fmt_num(seconds, 's', label)
        return f'{shown} unavailable'
    if seconds is None:
        return status or 'not run'
    return _fmt_num(seconds, 's', label)


def render_markdown(rows: list[dict], spec: dict, label: str) -> str:
    """One table of timings and one of peak RSS. Measured numbers only."""
    lines = [
        '# Open-scale ladder',
        '',
        f'Label: {label or "unlabeled"}.',
        '',
        'Machine: '
        f'{spec.get("cpu")} x{spec.get("cpu_count")}, '
        f'{spec.get("ram")}, {spec.get("platform")}, '
        f'Python {spec.get("python")}, '
        f'OCC {spec.get("occ")}, JAX {spec.get("jax")}, '
        f'DISPLAY={spec.get("display") or "unset"}, '
        f'PyQt6={spec.get("pyqt6")}, PyOpenGL={spec.get("pyopengl")}.',
        '',
        PAINT_ORDER,
        '',
        '| family | form | N | parts | mates | parse/exec | part build | '
        'solve | clash | GPU prep | upload+paint | open→paint | '
        'open→interactive | peak RSS | result |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | '
        '--- | --- | --- | --- | --- |',
    ]
    for row in rows:
        stages = row.get('stages') or {}
        n = row.get('n_instances')
        parts = row.get('n_parts_authored')
        if parts is None:
            parts = row.get('n_parts_opened')
        mates = row.get('n_mates_opened')
        if mates is None:
            mates = row.get('n_mates_authored')
        result = row.get('broke') or row.get('skipped') or 'passed'
        lines.append(
            '| {family} | {form} | {n} | {parts} | {mates} | {parse} | '
            '{build} | {solve} | {clash} | {prep} | {paint} | {to_paint} | '
            '{to_int} | {rss} | {result} |'.format(
                family=row.get('family'),
                form=row.get('form'),
                n=_fmt_num(n, '', label).strip(),
                parts=_fmt_num(parts, '', label).strip(),
                mates=_fmt_num(mates, '', label).strip(),
                parse=_cell(stages.get('parse_exec'), label),
                build=_cell(stages.get('part_build'), label),
                solve=_cell(stages.get('solve'), label),
                clash=_cell(stages.get('clash'), label),
                prep=_cell(stages.get('gpu_prep'), label),
                paint=_cell(stages.get('gpu_upload_paint'), label),
                to_paint=_fmt_num(row.get('open_to_first_paint_s'), 's', label),
                to_int=_fmt_num(row.get('open_to_interactive_s'), 's', label),
                rss=_fmt_num(row.get('peak_rss_mb'), 'MiB', label),
                result=result,
            )
        )
    lines.extend([
        '',
        'Peak RSS is VmRSS sampled while that stage was current. '
        'Part-build RSS is not a delta from parse/exec; the process '
        'high-water only grows.',
        '',
        '| family | form | N | parse RSS | build RSS | solve RSS | '
        'clash RSS | GPU prep RSS | paint RSS |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- |',
    ])
    for row in rows:
        stages = row.get('stages') or {}

        def rss_of(name, _stages=stages):
            stage = _stages.get(name) or {}
            status = stage.get('status')
            if not stage or status == 'not run':
                return 'not run'
            # A stage that ran can still have no VmRSS sample when it
            # was shorter than the sampler interval. Say what it did
            # rather than calling that "not run".
            peak = stage.get('peak_rss_mb')
            if peak is None:
                return status or 'not run'
            return _fmt_num(peak, 'MiB', label)

        lines.append(
            f"| {row.get('family')} | {row.get('form')} | "
            f"{_fmt_num(row.get('n_instances'), '', label).strip()} | "
            f"{rss_of('parse_exec')} | {rss_of('part_build')} | "
            f"{rss_of('solve')} | {rss_of('clash')} | "
            f"{rss_of('gpu_prep')} | {rss_of('gpu_upload_paint')} |"
        )
    lines.append('')
    return '\n'.join(lines)


def write_report(rows: list[dict], out_dir: Path, *, label: str) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    spec = machine_spec()
    payload = {
        'label': label,
        'machine': spec,
        'paint_before_solve': False,
        'paint_order': PAINT_ORDER,
        'rows': rows,
    }
    json_path = out_dir / 'open_scale_ladder.json'
    md_path = out_dir / 'open_scale_ladder.md'
    json_path.write_text(
        json.dumps(payload, indent=2) + '\n', encoding='utf-8')
    md_path.write_text(
        render_markdown(rows, spec, label), encoding='utf-8')
    return json_path, md_path


def _parse_sizes(args) -> list[int]:
    sizes = list(args.sizes)
    if args.scale:
        for n in (100_000, 1_000_000):
            if n not in sizes:
                sizes.append(n)
    sizes = sorted(set(sizes))
    return sizes


def main(argv=None) -> int:
    # Child mode is internal. It is matched before argparse builds the
    # help, so a job payload is not a user-facing flag.
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == '--child':
        job = json.loads(argv[1])
        return _child_main(job)

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument(
        '--out', type=Path, required=True,
        help='directory for open_scale_ladder.json and .md')
    parser.add_argument(
        '--cache', type=Path, default=None,
        help='where to write generated .kenforma files '
             '(default: $TMPDIR/kenforma-open-scale). Never the repo.')
    parser.add_argument(
        '--family', nargs='+', choices=FAMILIES, default=list(FAMILIES))
    parser.add_argument(
        '--sizes', type=int, nargs='+', default=[1_000, 10_000],
        help='instance counts (default 1000 10000)')
    parser.add_argument(
        '--scale', action='store_true',
        help='also open 100000 and 1000000 (Lead laptop run)')
    parser.add_argument(
        '--forms', nargs='+', choices=FORMS, default=list(FORMS))
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--mates-per-instance', type=int, default=2)
    parser.add_argument(
        '--gpu', action='store_true',
        help='time compile_assembly and one real GL paint '
             '(requires PyQt6 and PyOpenGL)')
    parser.add_argument(
        '--wall-s', type=float, default=600.0,
        help='per-document wall time before the child is killed (default 600)')
    parser.add_argument(
        '--rss-mb', type=float, default=8192.0,
        help='kill the child above this VmRSS, in MiB (default 8192)')
    parser.add_argument(
        '--label', default='sandbox',
        help='tag printed next to measured figures (default sandbox)')
    parser.add_argument(
        '--no-stop', action='store_true',
        help='keep going after a break (default: stop that family and form)')
    args = parser.parse_args(argv)
    cache = args.cache if args.cache is not None else default_output_dir()
    rows = run_ladder(
        cache_dir=cache,
        families=args.family,
        sizes=_parse_sizes(args),
        forms=args.forms,
        seed=args.seed,
        mates_per_instance=args.mates_per_instance,
        gpu=args.gpu,
        wall_s=args.wall_s,
        rss_mb=args.rss_mb,
        stop_on_break=not args.no_stop,
    )
    json_path, md_path = write_report(rows, args.out, label=args.label)
    print(f'wrote {json_path}')
    print(f'wrote {md_path}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
