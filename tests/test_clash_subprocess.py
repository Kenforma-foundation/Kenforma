"""
tests/test_clash_subprocess.py
==============================
The warm clash pool. Cloud tier, plus one occ pair when pythonocc is up.

What a plain CPython install can pin: pool size, private run directories,
cancel that does not wait out a sleeping worker, a child that writes
more than 64 KiB to stderr and still returns, a crashed worker, and a
parent that exits without leaving children. None of that sends
``SIGKILL`` from the test. The pool's own stop is ``Process.kill``,
which is ``TerminateProcess`` on Windows.

OCC is not imported by importing this pool. The occ test at the bottom
checks that a worker's pair answer matches ``clash_placed_solids``.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

import pytest

from tests.clash_pins import STARFIGHTER_CLASHES as _STARFIGHTER_CLASHES


def _assert_unix_private(path: Path) -> None:
    """POSIX group/world bits. NTFS reports writable paths as 0o777."""
    if sys.platform == 'win32':
        return
    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode & 0o077 == 0, oct(mode)

from kenforma.runner import Classification
from kenforma.tools.clash_subprocess import (
    ControlledRootError,
    SpawnClashPool,
    _pid_alive,
    default_pool_size,
    enable_frozen_workers,
    make_run_dir,
    work_base,
)


def _drive(pool, timeout=25.0):
    records = []
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        records.extend(pool.poll(0.05))
        if any(row.get('op') == 'done' for row in records):
            return records
        if pool.finished() and not pool._pending and pool.busy_count == 0:
            # A crash of the only job can finish without a later poll
            # having seen ``done`` yet. One more read, then stop.
            records.extend(pool.poll(0.05))
            if any(row.get('op') == 'done' for row in records) or pool.finished():
                return records
    raise AssertionError(f'pool did not finish: {records!r}')


@pytest.fixture
def work(tmp_path, monkeypatch):
    root = tmp_path / 'jobs'
    root.mkdir()
    monkeypatch.setenv('KENFORMA_CLASH_WORK_ROOT', str(root))
    return root


class TestPoolSizeAndTheFrozenPath:

    def test_size_leaves_two_cores_and_stays_in_range(self):
        assert default_pool_size(1) == 1
        assert default_pool_size(2) == 1
        assert default_pool_size(3) == 1
        assert default_pool_size(4) == 2
        assert default_pool_size(6) == 4
        assert default_pool_size(64) == 4
        assert default_pool_size(0) == 1
        assert default_pool_size(None) == default_pool_size(os.cpu_count())
        assert 1 <= default_pool_size() <= 4

    def test_the_source_is_spawn_and_has_a_windows_stop(self):
        text = Path('kenforma/tools/clash_subprocess.py').read_text(
            encoding='utf-8')
        body = text.split('"""', 2)[-1]
        assert 'killpg' not in body
        assert 'start_new_session' not in body
        assert 'PIPE' not in body
        assert "get_context('spawn')" in text
        assert 'TerminateProcess' in text
        assert 'set_executable' in text
        assert 'freeze_support' in text
        assert 'PR_SET_PDEATHSIG' in text
        assert 'JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE' in text

    def test_importing_the_pool_does_not_import_occ(self):
        probe = subprocess.run(
            [
                sys.executable, '-c',
                'import kenforma.tools.clash_subprocess, sys; '
                'assert not any(name == "OCC" or name.startswith("OCC.") '
                'for name in sys.modules)',
            ],
            capture_output=True, text=True, timeout=60,
        )
        assert probe.returncode == 0, probe.stderr

    def test_frozen_workers_use_this_interpreter(self):
        from multiprocessing.spawn import get_executable

        enable_frozen_workers()
        got = get_executable()
        if isinstance(got, bytes):
            got = os.fsdecode(got)
        assert got == sys.executable
        ui = Path('kenforma/ui/__init__.py').read_text(encoding='utf-8')
        main = Path('kenforma/ui/__main__.py').read_text(encoding='utf-8')
        assert 'enable_frozen_workers' in ui
        assert 'freeze_support' in main

    def test_the_product_path_is_the_pool(self):
        check = Path('kenforma/ui/interference_check.py').read_text(
            encoding='utf-8')
        assert 'threading' not in check
        assert 'session_pool' in check
        window = Path('kenforma/ui/mainwindow.py').read_text(encoding='utf-8')
        start = window.index('    def _run(self, solve: bool = False):')
        end = window.index('    def _warn_about_unbuilt', start)
        body = window[start:end]
        assert 'report_clashes(' not in body
        assert '_schedule_interference' in body
        assert 'clash_report=None' in body
        assert 'announce=bool(result.success)' in body
        assert '_shutdown_interference()' in window
        sched = window.index('    def _schedule_interference')
        sched_end = window.index('    def _clash_classification', sched)
        assert 'file_path=file_path' in window[sched:sched_end]
        worker = Path('kenforma/tools/clash_subprocess.py').read_text(
            encoding='utf-8')
        worker_body = worker.split('"""', 2)[-1]
        assert 'runner.run(path, source=source)' in worker_body
        assert 'PAIR_TIMEOUT_S' in worker_body
        assert 'PREPARE_TIMEOUT_FLOOR_S' in worker_body
        assert 'build_s=' in window[sched:sched_end]


class TestPrivateRunDirectories:

    def test_mkdir_private_creates_the_directory(self, tmp_path):
        """NTFS 0o777 readback must not refuse the jobs/logs folder."""
        from kenforma.tools.clash_subprocess import _mkdir_private

        path = tmp_path / 'jobs' / 'logs'
        _mkdir_private(path)
        assert path.is_dir()
        _assert_unix_private(path)

    def test_uncontrolled_is_not_the_default_temp_dir(self, monkeypatch, tmp_path):
        monkeypatch.delenv('KENFORMA_CLASH_WORK_ROOT', raising=False)
        monkeypatch.delenv('KENFORMA_CONTROLLED_CACHE_DIR', raising=False)
        base = work_base(Classification.UNCONTROLLED)
        default_tmp = Path(tempfile.gettempdir()).resolve()
        assert base.resolve() != default_tmp
        assert default_tmp not in base.resolve().parents
        world = tmp_path / 'world'
        world.mkdir()
        os.chmod(world, 0o777)
        monkeypatch.setenv('TMPDIR', str(world))
        monkeypatch.setenv('KENFORMA_CLASH_WORK_ROOT', str(tmp_path / 'jobs'))
        run = make_run_dir(Classification.UNCONTROLLED)
        try:
            _assert_unix_private(run)
            brep = run / 'shape.brep'
            brep.write_bytes(b'brep-bytes')
            os.chmod(brep, 0o600)
            _assert_unix_private(brep)
            assert list(world.rglob('*')) == []
        finally:
            import shutil
            shutil.rmtree(run, ignore_errors=True)

    def test_controlled_without_a_root_refuses(self, monkeypatch):
        monkeypatch.delenv('KENFORMA_CONTROLLED_CACHE_DIR', raising=False)
        with pytest.raises(ControlledRootError):
            work_base(Classification.ITAR)
        with pytest.raises(ControlledRootError):
            make_run_dir(Classification.CLASSIFIED)

    def test_controlled_bytes_stay_under_the_controlled_root(
            self, monkeypatch, tmp_path):
        controlled = tmp_path / 'controlled'
        controlled.mkdir()
        os.chmod(controlled, 0o700)
        world = tmp_path / 'world'
        world.mkdir()
        os.chmod(world, 0o777)
        monkeypatch.setenv('KENFORMA_CONTROLLED_CACHE_DIR', str(controlled))
        monkeypatch.setenv('TMPDIR', str(world))
        monkeypatch.setenv('TEMP', str(world))
        monkeypatch.setenv('TMP', str(world))
        run = make_run_dir(Classification.ITAR)
        try:
            assert controlled.resolve() in run.resolve().parents
            assert world.resolve() not in run.resolve().parents
            _assert_unix_private(run)
            (run / 'part.brep').write_bytes(b'controlled-brep')
            os.chmod(run / 'part.brep', 0o600)
            assert list(world.rglob('*.brep')) == []
            outside = [
                path for path in tmp_path.rglob('*.brep')
                if controlled.resolve() not in path.resolve().parents
            ]
            assert outside == []
        finally:
            import shutil
            shutil.rmtree(run, ignore_errors=True)

    def test_cancel_removes_the_run_directory(self, work, monkeypatch, tmp_path):
        controlled = tmp_path / 'controlled'
        controlled.mkdir()
        os.chmod(controlled, 0o700)
        monkeypatch.setenv('KENFORMA_CONTROLLED_CACHE_DIR', str(controlled))
        pool = SpawnClashPool(workers=1)
        try:
            pool.start_check(
                source='x = 1\n',
                revision=1,
                classification=Classification.CLASSIFIED,
            )
            run = pool.workdir
            assert run is not None
            assert controlled.resolve() in run.resolve().parents
            marker = run / 'shape.brep'
            marker.write_bytes(b'brep-bytes')
            os.chmod(marker, 0o600)
            _assert_unix_private(run)
            pool.cancel()
            assert not run.exists()
            assert list(controlled.rglob('*.brep')) == []
            assert list(controlled.rglob('*')) == [] or not any(
                path.is_file() for path in controlled.rglob('*')
            )
        finally:
            pool.shutdown()


def _child_pids() -> set[int]:
    """Direct children of this process, from ``/proc``."""
    found: set[int] = set()
    for path in Path('/proc/self/task').glob('*/children'):
        try:
            text = path.read_text(encoding='utf-8')
        except OSError:
            continue
        found.update(int(part) for part in text.split())
    return found


def _cmdline(pid: int) -> str:
    try:
        raw = Path(f'/proc/{pid}/cmdline').read_bytes()
    except OSError:
        return ''
    return raw.replace(b'\x00', b' ').decode('utf-8', 'replace')


class TestTheWorkers:

    def test_results_stream_and_workers_are_reused(self, work):
        # A short queue can finish on the first ready worker before the
        # other worker's ready is polled, so len(spawn_seconds) is 1 or
        # the pool size depending on the scheduler. What holds is the
        # stream (a result arrives before done) and reuse (spawned stays
        # within the pool and below a job count well above that pool).
        pool_size = 2
        jobs = [
            {'op': 'ping', 'revision': 1, 'label': f'j{i}'}
            for i in range(8)
        ]
        pool = SpawnClashPool(workers=pool_size)
        try:
            pool.enqueue(jobs)
            rows = []
            streamed = False
            deadline = time.perf_counter() + 25
            while time.perf_counter() < deadline:
                batch = pool.poll(0.05)
                if (
                    not any(row.get('op') == 'done' for row in rows)
                    and any(row.get('label') for row in batch)
                    and not any(row.get('op') == 'done' for row in batch)
                ):
                    streamed = True
                rows.extend(batch)
                if any(row.get('op') == 'done' for row in rows):
                    break
            else:
                raise AssertionError(f'pool did not finish: {rows!r}')
            assert streamed
            labels = [
                row.get('label') for row in rows if row.get('op') != 'done'
            ]
            assert set(labels) == {job['label'] for job in jobs}
            assert rows[-1]['op'] == 'done'
            assert not rows[-1].get('cancelled')
            pool.enqueue([
                {'op': 'ping', 'revision': 2, 'label': 'again'},
            ])
            again = _drive(pool)
            assert any(
                row.get('label') == 'again' and row.get('ok') for row in again
            )
            spawned = len(pool.spawn_seconds)
            assert 1 <= spawned <= pool_size
            assert spawned < len(jobs)
        finally:
            pool.shutdown()

    def test_a_flooded_stderr_does_not_deadlock(self, work):
        pool = SpawnClashPool(workers=1)
        try:
            nbytes = 200 * 1024
            pool.enqueue([
                {'op': 'flood', 'nbytes': nbytes, 'revision': 1, 'label': 'flood'},
            ])
            rows = _drive(pool, timeout=30)
            flooded = [row for row in rows if row.get('op') == 'flooded']
            assert len(flooded) == 1
            assert flooded[0]['ok']
            assert flooded[0]['wrote'] == nbytes
            text = Path(pool.log_paths[0]).read_bytes()
            assert len(text) >= nbytes
            _assert_unix_private(Path(pool.log_paths[0]))
            assert pool.live_workers == 1
        finally:
            pool.shutdown()

    @pytest.mark.timing
    def test_cancel_kills_a_live_job_without_waiting_it_out(self, work):
        pool = SpawnClashPool(workers=1)
        try:
            pool.enqueue([
                {'op': 'sleep', 'seconds': 30, 'revision': 1, 'label': 'long'},
            ])
            deadline = time.perf_counter() + 20
            while pool.busy_count == 0 and time.perf_counter() < deadline:
                pool.poll(0.05)
            assert pool.busy_count == 1
            pids = list(pool.worker_pids)
            assert pids
            started = time.perf_counter()
            pool.cancel()
            elapsed = time.perf_counter() - started
            assert elapsed < 1.5, elapsed
            assert pool.finished()
            # Kill does not join. A later poll reaps the zombie.
            deadline = time.perf_counter() + 2
            while any(_pid_alive(pid) for pid in pids) and time.perf_counter() < deadline:
                pool.poll(0)
                time.sleep(0.02)
            assert [pid for pid in pids if _pid_alive(pid)] == []
        finally:
            pool.shutdown()

    def test_a_crashed_worker_is_replaced(self, work):
        pool = SpawnClashPool(workers=1)
        try:
            pool.enqueue([
                {'op': 'crash', 'revision': 1, 'label': 'boom'},
                {'op': 'ping', 'revision': 1, 'label': 'after'},
            ])
            rows = _drive(pool, timeout=30)
            assert any(row.get('op') == 'crashed' and row.get('label') == 'boom'
                       for row in rows)
            assert any(row.get('label') == 'after' and row.get('ok') for row in rows)
            assert any(row.get('op') == 'done' for row in rows)
        finally:
            pool.shutdown()

    def test_two_workers_come_up(self, work):
        pool = SpawnClashPool(workers=2)
        try:
            pool.ensure_started()
            deadline = time.perf_counter() + 20
            while pool.live_workers < 2 and time.perf_counter() < deadline:
                time.sleep(0.05)
            assert pool.live_workers == 2
            assert len(pool.worker_pids) >= 2
        finally:
            pool.shutdown()
            assert pool.live_workers == 0

    def test_no_child_outlives_the_parent(self, tmp_path):
        work = tmp_path / 'jobs'
        work.mkdir()
        pidfile = tmp_path / 'pids'
        script = textwrap.dedent(
            """
            import os, sys, time
            from pathlib import Path
            os.environ['KENFORMA_CLASH_WORK_ROOT'] = sys.argv[1]
            from kenforma.tools.clash_subprocess import SpawnClashPool
            pool = SpawnClashPool(workers=1)
            pool.ensure_started()
            deadline = time.time() + 25
            while time.time() < deadline and pool.ready_workers < 1:
                pool.poll(0.05)
            pids = pool.worker_pids
            Path(sys.argv[2]).write_text('\\n'.join(str(pid) for pid in pids))
            if pool.ready_workers < 1 or len(pids) < 2:
                os._exit(3)
            os._exit(0)
            """
        )
        proc = subprocess.run(
            [sys.executable, '-c', script, str(work), str(pidfile)],
            capture_output=True, text=True, timeout=40,
        )
        assert proc.returncode == 0, proc.stderr
        pids = [int(line) for line in pidfile.read_text(encoding='utf-8').split() if line.strip()]
        assert len(pids) >= 2
        deadline = time.perf_counter() + 8
        while time.perf_counter() < deadline:
            if all(not _pid_alive(pid) for pid in pids):
                break
            time.sleep(0.05)
        alive = [pid for pid in pids if _pid_alive(pid)]
        assert alive == []

    @pytest.mark.timing
    def test_cancel_keeps_an_idle_worker_and_replaces_the_busy_one(self, work):
        pool = SpawnClashPool(workers=2)
        try:
            pool.ensure_started()
            deadline = time.perf_counter() + 20
            while pool.ready_workers < 2 and time.perf_counter() < deadline:
                pool.poll(0.05)
            assert pool.ready_workers == 2
            pool.enqueue([
                {'op': 'sleep', 'seconds': 30, 'revision': 1, 'label': 'long'},
            ])
            deadline = time.perf_counter() + 20
            while pool.busy_count == 0 and time.perf_counter() < deadline:
                pool.poll(0.05)
            assert pool.busy_count == 1
            busy = [slot.proc.pid for slot in pool._slots if slot.busy is not None]
            idle = [
                slot.proc.pid for slot in pool._slots
                if slot.busy is None and slot.proc is not None and slot.proc.is_alive()
            ]
            assert len(busy) == 1 and len(idle) == 1
            started = time.perf_counter()
            pool.cancel()
            elapsed = time.perf_counter() - started
            assert elapsed < 1.5, elapsed
            assert pool.gui_kill_s < 0.5, pool.gui_kill_s
            deadline = time.perf_counter() + 2
            while _pid_alive(busy[0]) and time.perf_counter() < deadline:
                pool.poll(0)
                time.sleep(0.02)
            assert not _pid_alive(busy[0])
            assert _pid_alive(idle[0])
            assert pool.live_workers >= 1
        finally:
            pool.shutdown()

    def test_a_hung_pair_is_unchecked_and_the_worker_is_replaced(self, work):
        pool = SpawnClashPool(workers=1)
        pool.pair_timeout_s = 0.2
        try:
            pool.enqueue([{
                'op': 'sleep',
                'seconds': 30,
                'revision': 1,
                'label': 'left x right',
                'name_a': 'left',
                'name_b': 'right',
            }])
            deadline = time.perf_counter() + 20
            while pool.busy_count == 0 and time.perf_counter() < deadline:
                pool.poll(0.05)
            assert pool.busy_count == 1
            pid = next(
                slot.proc.pid for slot in pool._slots if slot.busy is not None
            )
            rows = []
            deadline = time.perf_counter() + 10
            while time.perf_counter() < deadline:
                rows.extend(pool.poll(0.05))
                if any(row.get('op') == 'done' for row in rows):
                    break
            else:
                raise AssertionError(f'hung pair did not finish: {rows!r}')
            missed = [row for row in rows if row.get('op') == 'unchecked']
            assert len(missed) == 1
            assert missed[0]['name_a'] == 'left'
            assert missed[0]['name_b'] == 'right'
            assert 'timed out' in missed[0]['error']
            deadline = time.perf_counter() + 2
            while _pid_alive(pid) and time.perf_counter() < deadline:
                pool.poll(0)
                time.sleep(0.02)
            assert not _pid_alive(pid)
            deadline = time.perf_counter() + 20
            while pool.ready_workers < 1 and time.perf_counter() < deadline:
                pool.poll(0.05)
            assert pool.ready_workers >= 1
            pool.enqueue([
                {'op': 'ping', 'revision': 2, 'label': 'after'},
            ])
            again = _drive(pool)
            assert any(row.get('label') == 'after' and row.get('ok') for row in again)
        finally:
            pool.shutdown()

    @pytest.mark.timing
    def test_spawn_and_kill_on_the_caller(self, work, capsys):
        """Wall time of a cold spawn, a warm enqueue, and killing 4 busy workers.

        ``gui_spawn_s`` / ``gui_kill_s`` are the ``Process.start`` /
        ``Process.kill`` bursts. The wall times include the Python
        around them. Nothing here joins a live OCC call.
        """
        pool = SpawnClashPool(workers=4)
        try:
            started = time.perf_counter()
            pool.ensure_started()
            cold = time.perf_counter() - started
            cold_spawn = pool.gui_spawn_s
            deadline = time.perf_counter() + 20
            while pool.ready_workers < 4 and time.perf_counter() < deadline:
                pool.poll(0.05)
            assert pool.ready_workers == 4
            started = time.perf_counter()
            pool.enqueue([
                {'op': 'ping', 'revision': 1, 'label': 'warm'},
            ])
            warm = time.perf_counter() - started
            _drive(pool)
            pool.enqueue([
                {'op': 'sleep', 'seconds': 30, 'revision': 2, 'label': f's{i}'}
                for i in range(4)
            ])
            deadline = time.perf_counter() + 20
            while pool.busy_count < 4 and time.perf_counter() < deadline:
                pool.poll(0.05)
            assert pool.busy_count == 4
            started = time.perf_counter()
            pool.cancel()
            kill_wall = time.perf_counter() - started
            print(
                f'GUI_TIMING cold={cold:.4f} cold_spawn={cold_spawn:.4f} '
                f'warm_enqueue={warm:.4f} kill_wall={kill_wall:.4f} '
                f'gui_kill_s={pool.gui_kill_s:.4f} '
                f'respawn={pool.gui_spawn_s:.4f}'
            )
            assert cold < 2.0, cold
            assert warm < 1.0, warm
            assert pool.gui_kill_s < 0.5, pool.gui_kill_s
            assert kill_wall < 1.5, kill_wall
        finally:
            pool.shutdown()

    def test_shutdown_twice_is_safe(self, work):
        pool = SpawnClashPool(workers=1)
        pool.ensure_started()
        pool.shutdown()
        pool.shutdown()
        assert pool.closed
        assert pool.live_workers == 0

    def test_shutdown_leaves_no_child_processes(self, work):
        """shutdown joins every worker and guard it started.

        A killed child that was not waited on stays in the process
        table. The only child spawn may add, and leave, is
        multiprocessing's resource tracker.
        """
        before = _child_pids()
        pool = SpawnClashPool(workers=2)
        try:
            pool.ensure_started()
            deadline = time.perf_counter() + 20
            while pool.live_workers < 2 and time.perf_counter() < deadline:
                pool.poll(0.05)
            pids = set(pool.worker_pids)
            assert len(pids) >= 2
            assert pids <= _child_pids()
        finally:
            pool.shutdown()
        assert pool._corpses == []
        left = _child_pids()
        assert not (pids & left), f'children still present: {sorted(pids & left)}'
        extra = left - before
        stray = [
            pid for pid in extra
            if 'resource_tracker' not in _cmdline(pid)
        ]
        assert stray == [], f'children still present: {stray}'

    def test_startup_sweeps_orphan_worker_logs(self, work):
        logs = work / 'logs'
        logs.mkdir()
        orphan = logs / 'worker-deadbeef.log'
        orphan.write_text('left by a crashed gui', encoding='utf-8')
        pool = SpawnClashPool(workers=1)
        try:
            assert not orphan.exists()
        finally:
            pool.shutdown()

    def test_shutdown_removes_a_reaped_workers_log(self, work):
        pool = SpawnClashPool(workers=1)
        pool.pair_timeout_s = 0.2
        saved: list[Path] = []
        try:
            pool.enqueue([{
                'op': 'sleep',
                'seconds': 30,
                'revision': 1,
                'label': 'left x right',
                'name_a': 'left',
                'name_b': 'right',
            }])
            rows = _drive(pool, timeout=15)
            assert any(row.get('op') == 'unchecked' for row in rows)
            saved = list(pool._worker_logs)
            assert saved
            # Let the killed worker be reaped, which used to drop the
            # only reference to its log path.
            deadline = time.perf_counter() + 3
            while pool._corpses and time.perf_counter() < deadline:
                pool.poll(0.05)
        finally:
            pool.shutdown()
        assert saved
        assert all(not path.exists() for path in saved)
        assert list((work / 'logs').glob('worker-*.log')) == []


_BLOCK = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm
from kenforma.part import Part

units = UnitSystem('mm', 'degree')
part = Part(name='block', units=units)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

part.extrude(profile, depth=10 * mm, name='box')
"""

_ASSEMBLY = """\
# Classification: UNCONTROLLED
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

units = UnitSystem('mm', 'degree')
assembly = Assembly(name='two_blocks', units=units, base_path=__file__)
assembly.insert('block.kenforma', name='left')
assembly.insert('block.kenforma', name='right')
"""


class TestASiblingPart:

    def test_the_worker_builds_with_the_document_path(self, work, tmp_path):
        folder = tmp_path / 'doc'
        folder.mkdir()
        (folder / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
        asm = folder / 'asm.kenforma'
        asm.write_text(_ASSEMBLY, encoding='utf-8')
        source = asm.read_text(encoding='utf-8')
        try:
            import OCC.Core.BRepTools  # noqa: F401
            have_occ = True
        except ImportError:
            have_occ = False

        pool = SpawnClashPool(workers=1)
        try:
            pool.start_check(
                source=source,
                revision=1,
                classification=Classification.UNCONTROLLED,
                file_path=str(asm),
            )
            rows = _drive(pool, timeout=60)
        finally:
            pool.shutdown()

        if have_occ:
            hits = [
                row.get('clash') for row in rows
                if row.get('op') == 'pair' and row.get('clash')
            ]
            assert len(hits) == 1
            assert {hits[0]['a'], hits[0]['b']} == {'left', 'right'}
            assert hits[0]['distance_si'] == 0.0
            return

        text = ' '.join(str(row.get('error') or '') for row in rows)
        assert 'instances: left, right' in text

        bare = SpawnClashPool(workers=1)
        try:
            bare.start_check(
                source=source,
                revision=1,
                classification=Classification.UNCONTROLLED,
                file_path=None,
            )
            missed = _drive(bare, timeout=60)
        finally:
            bare.shutdown()
        bare_text = ' '.join(str(row.get('error') or '') for row in missed)
        assert 'block.kenforma' in bare_text
        assert 'instances: left, right' not in bare_text
        assert _finished_title(missed) == 'Interference  ·  unavailable'


def _finished_title(rows) -> str:
    """The dock header the checker would show for these pool records.

    Same sentence as ``InterferenceChecker._emit_final``: a done record
    with an error is unavailable, and only a finished pass with no
    error and no hits is "no volume overlap".
    """
    from kenforma.assembly.clash import Clash
    from kenforma.ui.interference import ClashReport, UncheckedPair, panel_title

    done = next(row for row in rows if row.get('op') == 'done')
    error = done.get('error')
    hits = []
    unchecked = []
    for row in rows:
        payload = row.get('clash') if row.get('op') == 'pair' else None
        if payload:
            hits.append(Clash(
                str(payload['a']), str(payload['b']),
                float(payload['distance_si']),
            ))
        failed = row.get('op') in ('unchecked', 'crashed') or (
            row.get('op') == 'pair' and not row.get('ok')
        )
        if failed and (row.get('name_a') or row.get('name_b')):
            unchecked.append(UncheckedPair(
                a=str(row.get('name_a') or '?'),
                b=str(row.get('name_b') or '?'),
                reason=str(row.get('error') or ''),
            ))
    report = ClashReport(
        clashes=tuple(hits),
        unavailable=(
            f'Interference check failed: {error}' if error else None
        ),
        revision=int(done.get('revision') or 0),
        unchecked=tuple(unchecked),
    )
    return panel_title(report)


_STARFIGHTER = (
    Path(__file__).resolve().parents[1] / 'examples' / 'starfighter.kenforma'
)


class TestAFailedPrepareIsNotAClear:
    """Pool-level. No Qsci and no display: the false clear was a
    prepare that returned no shapes and no error."""

    def test_an_empty_prepare_is_unavailable(self, work):
        pool = SpawnClashPool(workers=1)
        try:
            pool._revision = 4
            rows = pool._on_prepared({
                'ok': True, 'shapes': [], 'seconds': 0.0,
            })
        finally:
            pool.shutdown()
        done = next(row for row in rows if row.get('op') == 'done')
        assert done.get('error')
        assert _finished_title(rows) == 'Interference  ·  unavailable'

    def test_one_solid_with_no_pair_may_be_clear(self, work):
        pool = SpawnClashPool(workers=1)
        try:
            pool._revision = 5
            rows = pool._on_prepared({
                'ok': True,
                'shapes': [{'name': 'only', 'path': 'only.brep'}],
                'seconds': 0.0,
            })
        finally:
            pool.shutdown()
        done = next(row for row in rows if row.get('op') == 'done')
        assert not done.get('error')
        assert _finished_title(rows) == 'Interference  ·  no volume overlap'

    def test_a_missed_insert_is_unavailable(self, work, tmp_path):
        folder = tmp_path / 'doc'
        folder.mkdir()
        asm = folder / 'asm.kenforma'
        asm.write_text(_ASSEMBLY, encoding='utf-8')
        pool = SpawnClashPool(workers=1)
        try:
            pool.start_check(
                source=asm.read_text(encoding='utf-8'),
                revision=2,
                classification=Classification.UNCONTROLLED,
                file_path=str(asm),
            )
            rows = _drive(pool, timeout=60)
        finally:
            pool.shutdown()
        text = ' '.join(str(row.get('error') or '') for row in rows)
        assert 'block.kenforma' in text
        assert _finished_title(rows) == 'Interference  ·  unavailable'

    def test_a_raised_run_is_unavailable(self, work, tmp_path):
        folder = tmp_path / 'doc'
        folder.mkdir()
        asm = folder / 'boom.kenforma'
        asm.write_text(
            '# Classification: UNCONTROLLED\n'
            'from kenforma.assembly import Assembly\n'
            'from kenforma.units import UnitSystem\n'
            "units = UnitSystem('mm', 'degree')\n"
            'assembly = Assembly(name="boom", units=units, '
            'base_path=__file__)\n'
            "assembly.insert('missing.kenforma', name='gone')\n"
            "raise RuntimeError('boom')\n",
            encoding='utf-8',
        )
        pool = SpawnClashPool(workers=1)
        try:
            pool.start_check(
                source=asm.read_text(encoding='utf-8'),
                revision=3,
                classification=Classification.UNCONTROLLED,
                file_path=str(asm),
            )
            rows = _drive(pool, timeout=60)
        finally:
            pool.shutdown()
        text = ' '.join(str(row.get('error') or '') for row in rows)
        assert 'boom' in text
        assert _finished_title(rows) == 'Interference  ·  unavailable'

    def test_inserts_that_prepare_no_solid_are_unavailable(
            self, work, tmp_path, monkeypatch):
        import importlib

        folder = tmp_path / 'doc'
        folder.mkdir()
        (folder / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
        asm = folder / 'asm.kenforma'
        asm.write_text(_ASSEMBLY, encoding='utf-8')
        clash_mod = importlib.import_module('kenforma.assembly.clash')
        monkeypatch.setattr(
            clash_mod, '_placed_solid', lambda inst, local: None,
        )
        from kenforma.tools.clash_subprocess import _write_placed_shapes

        with pytest.raises(RuntimeError, match='no solids were prepared'):
            _write_placed_shapes(
                asm.read_text(encoding='utf-8'),
                work / 'empty',
                str(asm),
            )


class TestStarfighterOnTheEditorTextPath:
    """The window's call: editor text plus the document path."""

    def test_without_the_path_starfighter_is_unavailable(self, work):
        source = _STARFIGHTER.read_text(encoding='utf-8')
        pool = SpawnClashPool(workers=1)
        try:
            pool.start_check(
                source=source,
                revision=1,
                classification=Classification.UNCONTROLLED,
                file_path=None,
            )
            rows = _drive(pool, timeout=120)
        finally:
            pool.shutdown()
        text = ' '.join(str(row.get('error') or '') for row in rows)
        assert 'aliases' in text
        assert _finished_title(rows) == 'Interference  ·  unavailable'

    def test_with_the_path_starfighter_is_not_a_clear(self, work):
        """Editor text plus the file the window would pass.

        Without OCC the solids cannot be written, but the inserts
        have already resolved, so the failure names hull and wing_0.
        That is unavailable, not "no volume overlap".
        """
        try:
            import OCC.Core.BRepTools  # noqa: F401
            have_occ = True
        except ImportError:
            have_occ = False
        if have_occ:
            pytest.skip('the four-pair assertion is the occ test')
        source = _STARFIGHTER.read_text(encoding='utf-8')
        pool = SpawnClashPool(workers=1)
        try:
            pool.start_check(
                source=source,
                revision=1,
                classification=Classification.UNCONTROLLED,
                file_path=str(_STARFIGHTER),
            )
            rows = _drive(pool, timeout=180)
        finally:
            pool.shutdown()
        text = ' '.join(str(row.get('error') or '') for row in rows)
        assert 'hull' in text and 'wing_0' in text
        assert 'aliases' not in text
        assert _finished_title(rows) == 'Interference  ·  unavailable'


class TestWorkersThatNeverBecomeReady:

    def test_a_worker_that_exits_before_ready_is_unavailable(self, work):
        pool = SpawnClashPool(workers=1)
        pool._ctx.set_executable('/bin/true')
        try:
            pool.start_check(
                source='# Classification: UNCONTROLLED\n',
                revision=1,
                classification=Classification.UNCONTROLLED,
            )
            rows = _drive(pool, timeout=20)
            text = ' '.join(str(row.get('error') or '') for row in rows)
            assert 'failed to start' in text
            assert _finished_title(rows) == 'Interference  ·  unavailable'
            assert pool.spawn_count <= 2 * pool._workers_n
            frozen = pool.spawn_count
            pool.poll(0)
            assert pool.spawn_count == frozen
        finally:
            pool.shutdown()

    def test_a_worker_that_hangs_before_ready_is_unavailable(
            self, work, tmp_path):
        hang = tmp_path / 'hang'
        hang.write_text('#!/bin/sh\nsleep 60\n', encoding='utf-8')
        hang.chmod(0o755)
        pool = SpawnClashPool(workers=1)
        pool._ctx.set_executable(str(hang))
        pool.ready_deadline_s = 0.6
        try:
            pool.start_check(
                source='# Classification: UNCONTROLLED\n',
                revision=1,
                classification=Classification.UNCONTROLLED,
            )
            rows = _drive(pool, timeout=15)
            text = ' '.join(str(row.get('error') or '') for row in rows)
            assert 'did not become ready' in text
            assert _finished_title(rows) == 'Interference  ·  unavailable'
            assert pool.spawn_count <= pool._workers_n
            frozen = pool.spawn_count
            pool.poll(0)
            assert pool.spawn_count == frozen
        finally:
            pool.shutdown()

    def test_a_missing_interpreter_hits_the_cap_and_is_unavailable(
            self, work, tmp_path):
        """``Process.start`` returns, then the child exits 255.

        That used to respawn on every poll with no error. The cap
        ends the check, and the sentence is not "verifying".
        """
        missing = tmp_path / 'missing-python'
        pool = SpawnClashPool(workers=1)
        pool._ctx.set_executable(str(missing))
        try:
            pool.start_check(
                source='# Classification: UNCONTROLLED\n',
                revision=1,
                classification=Classification.UNCONTROLLED,
            )
            rows = _drive(pool, timeout=15)
            text = ' '.join(str(row.get('error') or '') for row in rows)
            assert 'failed to start' in text
            assert 'verifying' not in text
            assert _finished_title(rows) == 'Interference  ·  unavailable'
            assert pool.spawn_count <= 2 * pool._workers_n
            assert pool.spawn_count >= 1
            frozen = pool.spawn_count
            pool.poll(0)
            assert pool.spawn_count == frozen
        finally:
            pool.shutdown()


class TestWindowsPrivateDirFailsClosed:
    """A refused private dir still ends the check unavailable.

    ``_mkdir_private`` raises ``PermissionError`` on a Linux
    world-accessible path. The pool reports unavailable and does
    not spawn, hang, or retry. Windows NTFS ``0o777`` readback is
    no longer a refusal — that path is skipped in the product.
    This class still drives the refusal by injecting the error.
    """

    def test_a_refused_private_dir_ends_unavailable_without_respawn(
            self, work, monkeypatch):
        from kenforma.tools import clash_subprocess as pool_mod

        def refuse(path):
            raise PermissionError(
                f'{path} is group- or world-accessible (0o777)'
            )

        monkeypatch.setattr(pool_mod, '_mkdir_private', refuse)
        pool = SpawnClashPool(workers=4)
        try:
            pool.start_check(
                source='# Classification: UNCONTROLLED\n',
                revision=1,
                classification=Classification.UNCONTROLLED,
            )
            assert pool.spawn_count == 0
            assert pool.live_workers == 0
            rows = _drive(pool, timeout=5)
            text = ' '.join(str(row.get('error') or '') for row in rows)
            assert text.startswith('clash check unavailable on this platform')
            assert '0o777' in text
            assert _finished_title(rows) == 'Interference  ·  unavailable'
            for _ in range(20):
                extra = pool.poll(0)
                assert extra == []
            assert pool.spawn_count == 0
            assert pool.live_workers == 0
            pool.start_check(
                source='# Classification: UNCONTROLLED\n',
                revision=2,
                classification=Classification.UNCONTROLLED,
            )
            again = _drive(pool, timeout=5)
            again_text = ' '.join(
                str(row.get('error') or '') for row in again
            )
            assert again_text.startswith(
                'clash check unavailable on this platform'
            )
            assert '0o777' in again_text
            assert pool.spawn_count == 0
            assert pool.live_workers == 0
        finally:
            pool.shutdown()
            assert pool.spawn_count == 0


class TestShapeNamesDoNotCollide:

    def test_index_files_keep_the_display_names(self, work, tmp_path, monkeypatch):
        import importlib

        folder = tmp_path / 'doc'
        folder.mkdir()
        (folder / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
        asm = folder / 'asm.kenforma'
        asm.write_text(
            '# Classification: UNCONTROLLED\n'
            'from kenforma.assembly import Assembly\n'
            'from kenforma.units import UnitSystem\n'
            "units = UnitSystem('mm', 'degree')\n"
            'assembly = Assembly(name="names", units=units, '
            'base_path=__file__)\n'
            "assembly.insert('block.kenforma', name='Nut')\n"
            "assembly.insert('block.kenforma', name='nut')\n"
            "assembly.insert('block.kenforma', name='a b')\n"
            "assembly.insert('block.kenforma', name='a_b')\n",
            encoding='utf-8',
        )
        clash_mod = importlib.import_module('kenforma.assembly.clash')
        monkeypatch.setattr(
            clash_mod, '_placed_solid', lambda inst, local: object(),
        )
        from kenforma.tools import clash_subprocess as pool_mod

        def fake_write(shape, path):
            Path(path).write_bytes(b'brep')

        monkeypatch.setattr(pool_mod, '_write_brep', fake_write)
        out = work / 'shapes'
        out.mkdir()
        shapes, _kind = pool_mod._write_placed_shapes(
            asm.read_text(encoding='utf-8'), out, str(asm),
        )
        assert [item['name'] for item in shapes] == [
            'Nut', 'nut', 'a b', 'a_b',
        ]
        paths = [Path(item['path']).name for item in shapes]
        assert paths == ['0000.brep', '0001.brep', '0002.brep', '0003.brep']
        assert len(set(item['path'] for item in shapes)) == 4


class TestControlledLogsStayInTheCache:

    def test_an_itar_print_does_not_land_outside_the_cache(
            self, tmp_path, monkeypatch):
        controlled = tmp_path / 'controlled'
        uncontrolled = tmp_path / 'open'
        controlled.mkdir()
        uncontrolled.mkdir()
        monkeypatch.setenv('KENFORMA_CONTROLLED_CACHE_DIR', str(controlled))
        monkeypatch.setenv('KENFORMA_CLASH_WORK_ROOT', str(uncontrolled))
        marker = 'CLASH_LOG_MARKER_9f3a'
        source = (
            '# Classification: ITAR CONTROLLED\n'
            f'print({marker!r})\n'
            'from kenforma.assembly import Assembly\n'
            'from kenforma.units import UnitSystem\n'
            "units = UnitSystem('mm', 'degree')\n"
            'assembly = Assembly(name="secret", units=units)\n'
        )
        pool = SpawnClashPool(workers=1)
        try:
            pool.start_check(
                source=source,
                revision=1,
                classification=Classification.ITAR,
            )
            rows = _drive(pool, timeout=60)
            outside = _files_containing(uncontrolled, marker)
            home_logs = Path.home() / '.kenforma'
            if home_logs.is_dir():
                outside += _files_containing(home_logs, marker)
            assert outside == [], outside
            assert _finished_title(rows) == 'Interference  ·  unavailable'
        finally:
            pool.shutdown()
        left = _files_containing(controlled, marker)
        assert left == [], left
        left_open = _files_containing(uncontrolled, marker)
        assert left_open == [], left_open


def _files_containing(root: Path, marker: str) -> list[str]:
    found = []
    if not root.is_dir():
        return found
    for path in root.rglob('*'):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        if marker in text:
            found.append(str(path))
    return found


class TestPrepareHasItsOwnBudget:

    def test_prepare_timeout_scales_with_the_build(self, monkeypatch):
        from kenforma.tools.clash_subprocess import (
            PREPARE_TIMEOUT_FLOOR_S,
            resolve_prepare_timeout,
        )

        monkeypatch.delenv('KENFORMA_CLASH_PREPARE_TIMEOUT_S', raising=False)
        assert resolve_prepare_timeout(None) == PREPARE_TIMEOUT_FLOOR_S
        assert resolve_prepare_timeout(10) == PREPARE_TIMEOUT_FLOOR_S
        assert resolve_prepare_timeout(100) == 400
        monkeypatch.setenv('KENFORMA_CLASH_PREPARE_TIMEOUT_S', '12')
        assert resolve_prepare_timeout(100) == 12

    def test_a_new_check_drops_the_previous_prepare_budget(
            self, work, monkeypatch):
        from kenforma.tools.clash_subprocess import PREPARE_TIMEOUT_FLOOR_S

        monkeypatch.delenv('KENFORMA_CLASH_PREPARE_TIMEOUT_S', raising=False)
        pool = SpawnClashPool(workers=1)
        pool.prepare_timeout_s = 12
        try:
            pool.start_check(
                source='# Classification: UNCONTROLLED\n',
                revision=1,
                classification=Classification.UNCONTROLLED,
            )
            assert pool.prepare_timeout_s == PREPARE_TIMEOUT_FLOOR_S
        finally:
            pool.shutdown()

    def test_a_prepare_past_sixty_seconds_still_finishes(self, work):
        """Prepare does not use the 60 s pair cap.

        The dispatch clock is aged past ``PAIR_TIMEOUT_S`` while the
        worker is still inside the document. The pair budget would
        kill that job. The prepare budget is at least 300 s, so the
        worker is allowed to finish.
        """
        from kenforma.tools.clash_subprocess import PAIR_TIMEOUT_S

        pool = SpawnClashPool(workers=1)
        assert pool.pair_timeout_s == PAIR_TIMEOUT_S == 60.0
        assert pool.prepare_timeout_s >= 300.0
        source = (
            '# Classification: UNCONTROLLED\n'
            'import time\n'
            'time.sleep(8)\n'
        )
        try:
            pool.start_check(
                source=source,
                revision=1,
                classification=Classification.UNCONTROLLED,
            )
            deadline = time.perf_counter() + 20
            while pool.busy_count == 0 and time.perf_counter() < deadline:
                pool.poll(0.05)
            busy = [
                item for item in pool._slots if item.busy is not None
            ]
            assert len(busy) == 1, (
                'prepare finished before the clock could be aged '
                f'(busy_count={pool.busy_count})'
            )
            slot = busy[0]
            slot.busy_since = time.perf_counter() - (PAIR_TIMEOUT_S + 1.0)
            aged = pool.poll(0)
            assert pool.busy_count == 1
            assert not any(
                'timed out' in str(row.get('error') or '') for row in aged
            )
            rows = list(aged)
            rows.extend(_drive(pool, timeout=15))
        finally:
            pool.shutdown()
        text = ' '.join(str(row.get('error') or '') for row in rows)
        assert 'timed out' not in text
        assert any(row.get('op') == 'done' for row in rows)

    @pytest.mark.timing
    def test_a_hung_prepare_is_unavailable(self, work):
        pool = SpawnClashPool(workers=1)
        pool.pair_timeout_s = 30
        source = (
            '# Classification: UNCONTROLLED\n'
            'import time\n'
            'time.sleep(30)\n'
        )
        try:
            started = time.perf_counter()
            pool.start_check(
                source=source,
                revision=1,
                classification=Classification.UNCONTROLLED,
            )
            # start_check recomputes the floor. The short budget is
            # applied to the job that is already in flight.
            pool.prepare_timeout_s = 0.4
            rows = _drive(pool, timeout=15)
            elapsed = time.perf_counter() - started
        finally:
            pool.shutdown()
        assert elapsed < 8, elapsed
        text = ' '.join(str(row.get('error') or '') for row in rows)
        assert 'prepare timed out' in text
        assert _finished_title(rows) == 'Interference  ·  unavailable'

    def test_a_named_pair_crash_is_not_a_clear(self, work):
        pool = SpawnClashPool(workers=1)
        try:
            pool.enqueue([{
                'op': 'crash',
                'revision': 1,
                'label': 'left x right',
                'name_a': 'left',
                'name_b': 'right',
            }])
            rows = _drive(pool, timeout=30)
        finally:
            pool.shutdown()
        assert _finished_title(rows) == 'Interference  ·  unchecked'

    def test_an_idle_worker_is_retired_after_its_prepare_budget(self, work):
        pool = SpawnClashPool(workers=1)
        pool._max_prepares = 1
        try:
            pool.start_check(
                source=(
                    '# Classification: UNCONTROLLED\n'
                    'raise RuntimeError("once")\n'
                ),
                revision=1,
                classification=Classification.UNCONTROLLED,
            )
            rows = _drive(pool, timeout=30)
            assert any(row.get('op') == 'done' and row.get('error') for row in rows)
            assert pool.spawn_count >= 2
        finally:
            pool.shutdown()


class TestALatePairTimeoutStaysOneUncheckedPair:
    """S-new-1. One worker, a check already past the ready deadline.

    A pair timeout retires that worker. The check keeps the unchecked
    pair. It does not become "did not become ready".
    """

    def test_backdating_the_check_clock_leaves_one_unchecked_pair(self, work):
        pool = SpawnClashPool(workers=1)
        pool.pair_timeout_s = 0.25
        pool.ready_deadline_s = 120
        try:
            pool.enqueue([
                {'op': 'ping', 'revision': 1, 'label': 'warm'},
            ])
            warm = _drive(pool)
            assert any(
                row.get('label') == 'warm' and row.get('ok') for row in warm
            )
            assert pool.ready_workers == 1
            # What start_check used to do to a warm pool: forget that a
            # worker is ready, and let the check clock sit in the past.
            pool._saw_ready = False
            pool._check_started = time.perf_counter() - 200
            pool._unready_since = None
            pool._phase = 'pairs'
            pool._cancelled = False
            pool._revision = 2
            pool._pending = [{
                'op': 'sleep',
                'seconds': 30,
                'revision': 2,
                'label': 'left x right',
                'name_a': 'left',
                'name_b': 'right',
            }]
            pool._expected = 1
            pool._got = 0
            pool._fill()
            rows = _drive(pool, timeout=15)
        finally:
            pool.shutdown()
        missed = [row for row in rows if row.get('op') == 'unchecked']
        assert len(missed) == 1
        assert missed[0]['name_a'] == 'left'
        assert missed[0]['name_b'] == 'right'
        done = next(row for row in rows if row.get('op') == 'done')
        assert not done.get('error'), done
        assert _finished_title(rows) == 'Interference  ·  unchecked'


class TestADyingSiblingStopsRespawning:
    """S-new-2. One ready worker does not excuse an endless respawn."""

    def test_pre_ready_deaths_are_capped_while_a_sibling_is_ready(self, work):
        pool = SpawnClashPool(workers=2)
        pool.pair_timeout_s = 60
        try:
            pool.enqueue([
                {'op': 'sleep', 'seconds': 30, 'revision': 1, 'label': 'hold'},
            ])
            deadline = time.perf_counter() + 20
            while time.perf_counter() < deadline:
                pool.poll(0.05)
                if pool.ready_workers == 2 and pool.busy_count == 1:
                    break
            assert pool.ready_workers == 2
            assert pool.busy_count == 1
            pool._ctx.set_executable('/bin/true')
            victim = next(
                slot for slot in pool._slots if slot.busy is None
            )
            victim.ready = False
            if victim.proc is not None:
                victim.proc.kill()
            deadline = time.perf_counter() + 8
            while time.perf_counter() < deadline:
                pool.poll(0.05)
                if pool._pre_ready_deaths >= 2 * pool._workers_n:
                    break
            assert pool._pre_ready_deaths >= 2 * pool._workers_n
            frozen = pool.spawn_count
            assert frozen <= 2 + 2 * pool._workers_n
            for _ in range(8):
                pool.poll(0.05)
            assert pool.spawn_count == frozen
            assert pool.ready_workers >= 1
            assert pool._phase != 'idle'
        finally:
            pool.shutdown()


class TestAMissingDistanceIsNotAClearance:

    def test_no_extrema_solution_raises(self):
        from kenforma.assembly.clash import (
            NoBoundaryDistance,
            _distance_mm_from_extrema,
        )

        class _Fake:
            def IsDone(self):
                return False

            def NbSolution(self):
                return 0

            def Value(self):
                return 0.0

        with pytest.raises(NoBoundaryDistance):
            _distance_mm_from_extrema(_Fake())


class TestACapOrAMissingDistanceIsNotAClear:
    """A pair that hits the time cap, or whose distance query fails,
    is unchecked. It is never a clear report."""

    def test_a_missing_distance_and_a_timeout_stay_unchecked(
            self, monkeypatch):
        import importlib

        from kenforma.assembly.clash import NoBoundaryDistance
        from kenforma.tools import clash_subprocess as pool

        clash_mod = importlib.import_module('kenforma.assembly.clash')

        def _missing(*_args, **_kwargs):
            raise NoBoundaryDistance('BRepExtrema produced no boundary distance')

        monkeypatch.setattr(pool, '_cached_shape', lambda _path: object())
        monkeypatch.setattr(clash_mod, 'clash_placed_solids', _missing)
        reply = pool._pair({
            'op': 'pair',
            'revision': 1,
            'label': 'left x right',
            'path_a': 'left.brep',
            'path_b': 'right.brep',
            'name_a': 'left',
            'name_b': 'right',
            'precheck': False,
        })
        assert reply['op'] == 'pair'
        assert reply['ok'] is False
        assert reply['clash'] is None
        assert 'NoBoundaryDistance' in reply['error']

        timeout = {
            'op': 'unchecked',
            'revision': 1,
            'name_a': 'left',
            'name_b': 'right',
            'label': 'left x right',
            'ok': False,
            'error': 'timed out after 60 s',
            'cancelled': False,
        }
        pytest.importorskip('PyQt6.QtWidgets')
        monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtWidgets import QApplication

        from kenforma.ui.interference_check import InterferenceChecker

        app = QApplication.instance() or QApplication([])
        checker = InterferenceChecker(pool=object())
        checker._revision = 1
        checker._take(reply)
        checker._take(timeout)
        assert checker._hits == []
        assert [(row.a, row.b) for row in checker._unchecked] == [
            ('left', 'right'),
            ('left', 'right'),
        ]
        assert all(row.reason for row in checker._unchecked)
        del checker, app


@pytest.mark.occ
class TestTheWorkerRunsTheThinProbe:

    def test_the_background_pair_runs_the_probe(self, work, monkeypatch):
        """A flush pin, edge/face samples off, is a hit only the probe finds.

        The pin and the bore share the end planes z = 0 and z = 20.
        Seam vertices are ``ON`` the other solid there, and that is
        depth 0, so the vertex rule does not confirm the pair.
        ``_pair`` is the function the pool worker runs. Wiring the
        probe out of ``clash_placed_solids`` leaves this clear.
        """
        import importlib

        from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON
        from OCC.Core.gp import gp_Pnt

        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the worker pair')
        from tests.test_assembly_clash import _at_origin, _cylinder, _tube
        from kenforma.assembly.clash import (
            _bnd, _boundary_depth_mm, _boundary_vertex_overlap,
            _classifier_seq, _classifiers, _coarse_overlap, _overlap,
            _placed_solid, _vertices_mm,
        )
        from kenforma.tools.clash_subprocess import _pair, _write_brep

        clash_mod = importlib.import_module('kenforma.assembly.clash')
        calls = []
        real = clash_mod._thin_overlap

        def _spy(*args, **kwargs):
            calls.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(clash_mod, '_thin_overlap', _spy)
        # Edge and face samples confirm this pin with the probe off
        # (backlog: buried contact via edge/face samples). Take them
        # out so the pair is again one only the probe finds, and the
        # worker's probe wiring is what this row pins.
        monkeypatch.setattr(
            clash_mod, '_edge_face_samples_mm', lambda solid, *a, **k: [])
        pin = _at_origin('pin', _cylinder('pin', 5.05, 0, 20))
        bore = _at_origin('bore', _tube('bore', 5.0, 12, 0, 20))
        local: dict = {}
        solid_pin = _placed_solid(pin, local)
        solid_bore = _placed_solid(bore, local)
        overlap = _overlap(_bnd(solid_pin), _bnd(solid_bore))
        assert overlap is not None
        clf_pin = _classifiers(solid_pin)
        clf_bore = _classifiers(solid_bore)
        # The vertex rule alone. Seam vertices sit on the other end
        # face, ON/ON at depth 0, so this stays clear.
        assert _boundary_vertex_overlap(
            solid_pin, solid_bore, overlap, clf_pin, clf_bore,
        ) is False
        assert _coarse_overlap(
            solid_pin, solid_bore, overlap, clf_pin, clf_bore,
        ) is False

        def _state(classifier, point):
            classifier.Perform(
                gp_Pnt(float(point[0]), float(point[1]), float(point[2])),
                clash_mod._CLASSIFIER_TOL_MM,
            )
            return classifier.State()

        ends = []
        for solid, clfs, other in (
            (solid_bore, clf_pin, solid_pin),
            (solid_pin, clf_bore, solid_bore),
        ):
            for vertex in _vertices_mm(solid):
                if abs(vertex[2]) > 1e-6 and abs(vertex[2] - 20.0) > 1e-6:
                    continue
                states = [
                    _state(clf, vertex) for clf in _classifier_seq(clfs)
                ]
                if not any(s == TopAbs_IN or s == TopAbs_ON for s in states):
                    continue
                assert TopAbs_IN not in states
                assert TopAbs_ON in states
                assert _boundary_depth_mm(other, vertex, clfs) == 0.0
                ends.append(vertex[2])
        assert any(abs(z) <= 1e-6 for z in ends)
        assert any(abs(z - 20.0) <= 1e-6 for z in ends)
        assert calls == []

        run = work / 'shapes'
        run.mkdir()
        path_a = run / 'pin.brep'
        path_b = run / 'bore.brep'
        _write_brep(solid_pin, path_a)
        _write_brep(solid_bore, path_b)
        monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
        reply = _pair({
            'op': 'pair',
            'revision': 1,
            'label': 'pin x bore',
            'path_a': str(path_a),
            'path_b': str(path_b),
            'name_a': 'pin',
            'name_b': 'bore',
            'precheck': True,
        })
        assert calls, 'the worker pair did not run the thin probe'
        assert reply['ok'] is True
        assert reply['clash'] is not None
        assert reply['clash']['a'] == 'bore'
        assert reply['clash']['b'] == 'pin'


@pytest.mark.occ
class TestTheWorkerMatchesTheKernel:

    def test_a_pair_in_the_pool_matches_clash_placed_solids(
            self, work, monkeypatch):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the worker pair')
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        from kenforma.assembly.clash import clash_placed_solids
        from kenforma.tools.clash_subprocess import _write_brep

        right = BRepPrimAPI_MakeBox(gp_Pnt(20, 20, 20), gp_Pnt(30, 30, 30)).Solid()
        block = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(50, 50, 50)).Solid()
        run = work / 'shapes'
        run.mkdir()
        os.chmod(run, 0o700)
        cube_path = run / 'cube.brep'
        block_path = run / 'block.brep'
        _write_brep(right, cube_path)
        _write_brep(block, block_path)
        os.chmod(cube_path, 0o600)
        os.chmod(block_path, 0o600)
        monkeypatch.delenv('KENFORMA_CLASH_PRECHECK', raising=False)
        in_process = clash_placed_solids(
            right, block, 'cube', 'block', precheck=True)
        pool = SpawnClashPool(workers=1)
        try:
            pool.enqueue([{
                'op': 'pair',
                'revision': 1,
                'label': 'cube x block',
                'path_a': str(cube_path),
                'path_b': str(block_path),
                'name_a': 'cube',
                'name_b': 'block',
                'precheck': True,
            }])
            rows = _drive(pool, timeout=120)
        finally:
            pool.shutdown()
        pair = next(row for row in rows if row.get('op') == 'pair')
        assert pair['ok']
        assert in_process is not None
        assert pair['clash']['distance_si'] == in_process.distance_si
        assert pair['clash']['a'] == in_process.a
        assert pair['clash']['b'] == in_process.b
        # OCC 8.0.1 answers this buried cube at distance 0, so the
        # shell logger does not run. The clash answer is what matches.

    def test_a_wrapped_cube_in_the_pool_takes_the_shell_rule(self, work):
        """One compound-wrapped containment, so the shell log is reached."""
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the shell rule')
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.TopoDS import TopoDS_Compound
        from OCC.Core.gp import gp_Pnt

        from kenforma.tools.clash_subprocess import _write_brep

        def compound(shape):
            out = TopoDS_Compound()
            builder = BRep_Builder()
            builder.MakeCompound(out)
            builder.Add(out, shape)
            return out

        cube = compound(BRepPrimAPI_MakeBox(
            gp_Pnt(20, 20, 20), gp_Pnt(30, 30, 30)).Solid())
        block = compound(BRepPrimAPI_MakeBox(
            gp_Pnt(0, 0, 0), gp_Pnt(50, 50, 50)).Solid())
        run = work / 'wrapped'
        run.mkdir()
        cube_path = run / '0000.brep'
        block_path = run / '0001.brep'
        _write_brep(cube, cube_path)
        _write_brep(block, block_path)
        pool = SpawnClashPool(workers=1)
        try:
            pool.enqueue([{
                'op': 'pair',
                'revision': 1,
                'label': 'cube x block',
                'path_a': str(cube_path),
                'path_b': str(block_path),
                'name_a': 'cube',
                'name_b': 'block',
                'precheck': False,
            }])
            rows = _drive(pool, timeout=120)
        finally:
            pool.shutdown()
        pair = next(row for row in rows if row.get('op') == 'pair')
        assert pair['ok']
        assert pair['clash']['distance_si'] == 0.0
        assert any(
            'clash_shell_in' in line for line in pair.get('shell_log') or []
        )


@pytest.mark.occ
class TestStarfighterClashes:

    def test_the_editor_text_path_reports_the_pinned_clashes(self, work):
        """examples/starfighter.kenforma through the pool and in-process.

        Source text plus the document path. Both paths must report
        ``_STARFIGHTER_CLASHES``: hull against each wing, distance 0.
        The dock header is ``Interference  ·  4 pairs``.
        """
        import importlib

        from kenforma.runner import KenformaRunner

        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for starfighter')
        source = _STARFIGHTER.read_text(encoding='utf-8')
        result = KenformaRunner(verbose=False).run(
            str(_STARFIGHTER), source=source)
        assert result.success, result.errors
        find_clashes = importlib.import_module(
            'kenforma.assembly.clash').find_clashes
        kernel_hits = find_clashes(result.assembly)
        kernel = {frozenset((hit.a, hit.b)) for hit in kernel_hits}
        assert kernel == _STARFIGHTER_CLASHES
        assert {hit.distance_si for hit in kernel_hits} == {0.0}
        # Cannon breeches lie in the plane of the tip's leading edge:
        # a line at distance 0 with no shared volume. The thin probe
        # must not report a cannon × wing pair. Engines are out too.
        assert not any(
            name.startswith(('engine_', 'cannon_'))
            for hit in kernel_hits
            for name in (hit.a, hit.b)
        ), kernel_hits
        pool = SpawnClashPool()
        try:
            pool.start_check(
                source=source,
                revision=1,
                classification=Classification.UNCONTROLLED,
                file_path=str(_STARFIGHTER),
            )
            rows = _drive(pool, timeout=600)
        finally:
            pool.shutdown()
        done = next(row for row in rows if row.get('op') == 'done')
        assert not done.get('error'), done.get('error')
        failed = [
            row for row in rows
            if row.get('op') == 'pair' and not row.get('ok')
        ]
        assert failed == []
        hits = {
            frozenset((row['clash']['a'], row['clash']['b']))
            for row in rows
            if row.get('op') == 'pair' and row.get('clash')
        }
        distances = {
            row['clash']['distance_si']
            for row in rows
            if row.get('op') == 'pair' and row.get('clash')
        }
        assert hits == _STARFIGHTER_CLASHES
        assert hits == kernel
        assert distances == {0.0}
        assert len(_STARFIGHTER_CLASHES) == 4
        assert _finished_title(rows) == 'Interference  ·  4 pairs'


class TestShapeCacheEvictionDoesNotReusePrecheck:
    """B-new-1. The worker's pre-check cache must not answer with another
    solid after the shape cache drops past its cap.

    ``id(shape)`` is not stable: CPython reuses the address once the
    cached wrapper is freed. This test forces that collision.
    """

    def test_a_reused_id_after_the_clear_matches_the_in_process_pair(
            self, monkeypatch, tmp_path):
        import importlib

        from kenforma.tools import clash_subprocess as pool_mod

        clash_mod = importlib.import_module('kenforma.assembly.clash')

        monkeypatch.setattr(pool_mod, '_SHAPE_CACHE_MAX', 2)
        pool_mod._SHAPE_CACHE = {}
        pool_mod._SHAPE_ROOT = None
        pool_mod._PRECHECK = None
        pool_mod._PRECHECK_KEY = None

        class _Solid:
            __slots__ = ('token',)

            def __init__(self, token):
                self.token = token

        root = tmp_path / 'breps'
        root.mkdir()
        seen: dict[str, int] = {}

        def _read(path):
            token = Path(path).name
            return _Solid(token)

        def _colliding_id(obj):
            token = getattr(obj, 'token', None)
            if token in ('0000.brep', '0001.brep'):
                seen[token] = id(obj)
                return id(obj)
            if token == '0002.brep' and '0000.brep' in seen:
                return seen['0000.brep']
            if token == '0003.brep' and '0001.brep' in seen:
                return seen['0001.brep']
            return id(obj)

        def _faces(shape):
            return [shape.token]

        def _bnd(_face):
            return (0.0, 0.0, 0.0, 1.0, 1.0, 1.0)

        def _via_cache(solid_a, solid_b, name_a, name_b, *,
                       precheck, cache, honor_env=False, thin=True):
            # The in-process answer is the solid's own token. A stale
            # pre-check entry returns the solid that used to own this id.
            if cache is None or not precheck:
                got = (solid_a.token, solid_b.token)
            else:
                got = (
                    cache.face_list(solid_a)[0],
                    cache.face_list(solid_b)[0],
                )
            oracle = (solid_a.token, solid_b.token)
            if got != oracle:
                return None
            return clash_mod.Clash(name_a, name_b, 0.0)

        monkeypatch.setattr(pool_mod, '_read_shape', _read)
        monkeypatch.setattr(clash_mod, 'id', _colliding_id, raising=False)
        monkeypatch.setattr(clash_mod, '_faces', _faces)
        monkeypatch.setattr(clash_mod, '_bnd', _bnd)
        monkeypatch.setattr(clash_mod, 'clash_placed_solids', _via_cache)

        def _one(ia, ib):
            return pool_mod._pair({
                'op': 'pair',
                'revision': 7,
                'path_a': str(root / f'{ia:04d}.brep'),
                'path_b': str(root / f'{ib:04d}.brep'),
                'name_a': f's{ia}',
                'name_b': f's{ib}',
                'precheck': True,
                'label': f's{ia} x s{ib}',
            })

        try:
            first = _one(0, 1)
            assert first['ok'] and first['clash'] is not None, first
            # Four distinct solids, cache cap 2: the second pair misses,
            # clears the shape cache, and reuses the first pair's ids.
            second = _one(2, 3)
        finally:
            pool_mod._SHAPE_CACHE = {}
            pool_mod._SHAPE_ROOT = None
            pool_mod._PRECHECK = None
            pool_mod._PRECHECK_KEY = None
            clear = getattr(clash_mod, 'clear_precheck_bindings', None)
            if clear is not None:
                clear()
        assert second['ok'], second
        assert second['clash'] is not None, second
        assert second['clash']['a'] == 's2'
        assert second['clash']['b'] == 's3'
        assert second['clash']['distance_si'] == 0.0


@pytest.mark.occ
class TestPoolMatchesTheKernelOnADocument:

    def test_colliding_names_match_find_clashes(self, work, tmp_path):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for name parity')
        folder = tmp_path / 'doc'
        folder.mkdir()
        (folder / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
        asm = folder / 'asm.kenforma'
        asm.write_text(
            '# Classification: UNCONTROLLED\n'
            'from kenforma.assembly import Assembly\n'
            'from kenforma.units import UnitSystem\n'
            "units = UnitSystem('mm', 'degree')\n"
            'assembly = Assembly(name="names", units=units, '
            'base_path=__file__)\n'
            "assembly.insert('block.kenforma', name='Nut')\n"
            "assembly.insert('block.kenforma', name='nut')\n"
            "assembly.insert('block.kenforma', name='a b')\n"
            "assembly.insert('block.kenforma', name='a_b')\n",
            encoding='utf-8',
        )
        _assert_pool_matches_kernel(asm, work)

    def test_example_assemblies_match_find_clashes(self, work):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for example parity')
        root = Path(__file__).resolve().parents[1] / 'examples'
        files = sorted(
            path for path in root.glob('*.kenforma')
            if 'assembly = Assembly' in path.read_text(encoding='utf-8')
        )
        assert files
        for path in files:
            _assert_pool_matches_kernel(path, work)

    def test_four_solids_past_a_tiny_shape_cache_match_find_clashes(
            self, work, tmp_path, monkeypatch):
        """B-new-1 on OCC. Cap 2, four distinct solids, pre-check on."""
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for cache eviction')
        monkeypatch.setenv('KENFORMA_CLASH_SHAPE_CACHE_MAX', '2')
        folder = tmp_path / 'doc'
        folder.mkdir()
        (folder / 'block.kenforma').write_text(_BLOCK, encoding='utf-8')
        asm = folder / 'asm.kenforma'
        asm.write_text(
            '# Classification: UNCONTROLLED\n'
            'from kenforma.assembly import Assembly\n'
            'from kenforma.units import UnitSystem\n'
            "units = UnitSystem('mm', 'degree')\n"
            'assembly = Assembly(name="four", units=units, '
            'base_path=__file__)\n'
            "assembly.insert('block.kenforma', name='a')\n"
            "assembly.insert('block.kenforma', name='b')\n"
            "assembly.insert('block.kenforma', name='c')\n"
            "assembly.insert('block.kenforma', name='d')\n",
            encoding='utf-8',
        )
        _assert_pool_matches_kernel(asm, work)


def _clash_set(rows) -> set:
    return {
        (row['clash']['a'], row['clash']['b'], row['clash']['distance_si'])
        for row in rows
        if row.get('op') == 'pair' and row.get('clash')
    }


def _assert_pool_matches_kernel(path: Path, work) -> None:
    import importlib

    from kenforma.runner import KenformaRunner

    source = path.read_text(encoding='utf-8')
    result = KenformaRunner(verbose=False).run(str(path), source=source)
    assert result.success, (path.name, result.errors)
    find_clashes = importlib.import_module('kenforma.assembly.clash').find_clashes
    for precheck in (True, False):
        kernel = {
            (hit.a, hit.b, hit.distance_si)
            for hit in find_clashes(result.assembly, precheck=precheck)
        }
        pool = SpawnClashPool(workers=2)
        try:
            pool.start_check(
                source=source,
                revision=1,
                classification=Classification.UNCONTROLLED,
                precheck=precheck,
                file_path=str(path),
            )
            rows = _drive(pool, timeout=600)
        finally:
            pool.shutdown()
        assert not any(row.get('error') for row in rows if row.get('op') == 'done')
        bad = [
            row for row in rows
            if row.get('op') in ('unchecked', 'crashed')
            or (row.get('op') == 'pair' and not row.get('ok'))
        ]
        assert bad == [], (path.name, precheck, bad)
        assert _clash_set(rows) == kernel, (path.name, precheck)
