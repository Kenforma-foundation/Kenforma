"""
tests/test_executed_source_context_contract.py
=============================================
Executed-source ContextVar restoration and isolation.

``execute_kenforma_source`` publishes the compiled string under the
compile filename and resets that token in ``finally``. Consumers
(``matching_executed_source``, ``in_source_run``) use that pair for
source identity. Existing tests cover same-filename nesting that
succeeds, a subsequent standalone ``RuntimeError``, and publication
during a source run. This file covers the adversarial cases those
tests do not: a caught inner failure restoring the outer text, a
different inner filename, BaseException unwind, a parse failure
before the inner token is installed, concurrent thread isolation,
and exact executed text versus ``linecache``.

Expectations are the same literals passed to
``execute_kenforma_source``, not values read back from the production
ContextVar. Callback state is per test (and per worker thread). No
geometry, Qt, or OCC.
"""

from __future__ import annotations

import linecache
import textwrap
import threading

import pytest

from kenforma.part.active import in_source_run
from kenforma.units import execute_kenforma_source, matching_executed_source

# Bound waits so a stuck rendezvous fails the test instead of hanging
# an xdist worker. These are join/barrier budgets, not timing asserts.
_JOIN_S = 8.0
_BARRIER_S = 8.0

# Filenames this module publishes. The autouse fixture probes them so a
# leaked token cannot ride into the next test or xdist sibling. None of
# these names are checkout paths; matching must not consult the disk.
_PROBE_FILENAMES = (
    'outer.kenforma',
    'inner.kenforma',
    'folder/widget.kenforma',
    'widget.kenforma',
    'folder/./widget.kenforma',
    'folder\\widget.kenforma',
    'Widget.kenforma',
    'parse-outer.kenforma',
    'parse-inner.kenforma',
    'ki-outer.kenforma',
    'ki-inner.kenforma',
    'exit-outer.kenforma',
    'exit-inner.kenforma',
    'unwind.kenforma',
    'thread-a.kenforma',
    'thread-b.kenforma',
    'unicode-probe.kenforma',
)


def _src(text: str) -> str:
    """Independent executed literal: dedent, strip, exactly one trailing newline."""
    return textwrap.dedent(text).strip() + '\n'


def _assert_idle(*filenames: str) -> None:
    assert in_source_run() is False
    for name in filenames:
        assert matching_executed_source(name) is None


@pytest.fixture(autouse=True)
def _no_stale_executed_source_context():
    """No source-run or executed-source token may leak across tests."""
    _assert_idle(*_PROBE_FILENAMES)
    yield
    _assert_idle(*_PROBE_FILENAMES)


@pytest.fixture
def worker_pool():
    """Start/join OS threads; abort barriers and join on failure too."""
    threads: list[threading.Thread] = []
    barriers: list[threading.Barrier] = []
    errors: list[tuple[str, BaseException]] = []
    lock = threading.Lock()
    pool = {
        'threads': threads,
        'barriers': barriers,
        'errors': errors,
        'lock': lock,
    }
    try:
        yield pool
    finally:
        for barrier in barriers:
            try:
                barrier.abort()
            except RuntimeError:
                pass
        hung = []
        for thread in threads:
            thread.join(timeout=_JOIN_S)
            if thread.is_alive():
                hung.append(thread.name)
        assert hung == [], (
            f'worker threads still alive after {_JOIN_S}s join: {hung}'
        )


def _record_worker_error(pool: dict, label: str, exc: BaseException) -> None:
    with pool['lock']:
        pool['errors'].append((label, exc))


# ── 1. Nested same-filename run; inner RuntimeError caught by outer ───────────


class TestNestedSameFilenameCaughtInner:
    def test_caught_inner_runtimeerror_restores_outer_source_and_run(self):
        """Inner matching is the inner literal; after the catch, the outer
        literal and source-run flag are back; outside both they are gone.

        A reset that clears instead of restoring the outer token would
        leave ``outer_restored_source`` None while the outer file is
        still executing. Omitting ``finally`` would leak the inner
        text after the catch, and then after the outer returns.
        """
        filename = 'outer.kenforma'
        boom = RuntimeError('inner-boom')
        inner = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            probes['inner_own'] = matching_executed_source(own_filename)
            probes['inner_other'] = matching_executed_source(other_filename)
            probes['inner_run'] = in_source_run()
            raise boom
        ''')
        outer = _src('''
            from kenforma.units import execute_kenforma_source, matching_executed_source
            from kenforma.part.active import in_source_run
            probes['outer_start_source'] = matching_executed_source(own_filename)
            probes['outer_start_run'] = in_source_run()
            try:
                execute_kenforma_source(
                    inner_source,
                    extra_globals=inner_globals,
                    filename=inner_filename,
                )
            except RuntimeError as caught:
                probes['caught'] = caught
            probes['outer_restored_source'] = matching_executed_source(own_filename)
            probes['outer_restored_run'] = in_source_run()
            probes['inner_from_outer'] = matching_executed_source(inner_filename)
        ''')
        probes: dict = {}
        inner_globals = {
            'probes': probes,
            'own_filename': filename,
            'other_filename': filename,
            'boom': boom,
        }
        execute_kenforma_source(
            outer,
            extra_globals={
                'probes': probes,
                'own_filename': filename,
                'inner_source': inner,
                'inner_filename': filename,
                'inner_globals': inner_globals,
            },
            filename=filename,
        )
        assert probes['outer_start_source'] == outer
        assert probes['outer_start_run'] is True
        assert probes['inner_own'] == inner
        assert probes['inner_own'] != outer
        assert probes['inner_other'] == inner
        assert probes['inner_run'] is True
        assert probes['caught'] is boom
        assert probes['outer_restored_source'] == outer
        assert probes['outer_restored_source'] != inner
        assert probes['outer_restored_run'] is True
        # Same filename is still the outer pair after the inner token resets.
        assert probes['inner_from_outer'] == outer
        assert matching_executed_source(filename) is None
        assert in_source_run() is False


# ── 2. Different filenames: exact identity, not basename ──────────────────────


class TestDifferentFilenameMatching:
    def test_inner_filename_hides_outer_then_outer_returns(self):
        """Inside inner, only the inner filename matches. After inner
        returns, only the outer filename matches. Matching is the exact
        compile-filename string, not a basename or a normalised path.
        """
        outer_filename = 'outer.kenforma'
        inner_filename = 'folder/widget.kenforma'
        inner = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            probes['inner_own'] = matching_executed_source(own_filename)
            probes['inner_outer'] = matching_executed_source(other_filename)
            probes['inner_basename'] = matching_executed_source('widget.kenforma')
            probes['inner_dot_slash'] = matching_executed_source(
                'folder/./widget.kenforma'
            )
            probes['inner_backslash'] = matching_executed_source(
                'folder\\\\widget.kenforma'
            )
            probes['inner_case'] = matching_executed_source('Widget.kenforma')
            probes['inner_run'] = in_source_run()
        ''')
        outer = _src('''
            from kenforma.units import execute_kenforma_source, matching_executed_source
            from kenforma.part.active import in_source_run
            probes['outer_start_source'] = matching_executed_source(own_filename)
            probes['outer_start_inner'] = matching_executed_source(inner_filename)
            probes['outer_start_run'] = in_source_run()
            execute_kenforma_source(
                inner_source,
                extra_globals=inner_globals,
                filename=inner_filename,
            )
            probes['outer_restored_source'] = matching_executed_source(own_filename)
            probes['outer_restored_inner'] = matching_executed_source(inner_filename)
            probes['outer_restored_basename'] = matching_executed_source(
                'widget.kenforma'
            )
            probes['outer_restored_run'] = in_source_run()
        ''')
        probes: dict = {}
        inner_globals = {
            'probes': probes,
            'own_filename': inner_filename,
            'other_filename': outer_filename,
        }
        execute_kenforma_source(
            outer,
            extra_globals={
                'probes': probes,
                'own_filename': outer_filename,
                'inner_source': inner,
                'inner_filename': inner_filename,
                'inner_globals': inner_globals,
            },
            filename=outer_filename,
        )
        assert probes['outer_start_source'] == outer
        assert probes['outer_start_inner'] is None
        assert probes['outer_start_run'] is True
        assert probes['inner_own'] == inner
        assert probes['inner_own'] != outer
        assert probes['inner_outer'] is None
        assert probes['inner_basename'] is None
        assert probes['inner_dot_slash'] is None
        assert probes['inner_backslash'] is None
        assert probes['inner_case'] is None
        assert probes['inner_run'] is True
        assert probes['outer_restored_source'] == outer
        assert probes['outer_restored_inner'] is None
        assert probes['outer_restored_basename'] is None
        assert probes['outer_restored_run'] is True
        assert matching_executed_source(outer_filename) is None
        assert matching_executed_source(inner_filename) is None
        assert matching_executed_source('widget.kenforma') is None
        assert in_source_run() is False

    def test_basename_alone_never_matches_a_pathed_compile_filename(self):
        """A compile filename with a directory component does not match
        its basename, even with no nesting. Path objects are not a
        matching API.
        """
        filename = 'folder/widget.kenforma'
        source = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            probes['exact'] = matching_executed_source(own_filename)
            probes['basename'] = matching_executed_source('widget.kenforma')
            probes['run'] = in_source_run()
        ''')
        probes: dict = {}
        execute_kenforma_source(
            source,
            extra_globals={'probes': probes, 'own_filename': filename},
            filename=filename,
        )
        assert probes['exact'] == source
        assert probes['basename'] is None
        assert probes['run'] is True
        assert matching_executed_source(filename) is None
        assert matching_executed_source('widget.kenforma') is None
        assert in_source_run() is False


# ── 3. KeyboardInterrupt / SystemExit / uncaught BaseException ────────────────


class TestBaseExceptionUnwind:
    def test_inner_keyboardinterrupt_object_preserved_and_outer_restored(self):
        """The outer source catches the same KeyboardInterrupt instance
        the inner raised, and the outer executed text / source-run flag
        are restored afterwards.
        """
        outer_filename = 'ki-outer.kenforma'
        inner_filename = 'ki-inner.kenforma'
        boom = KeyboardInterrupt('inner-interrupt')
        inner = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            probes['inner_own'] = matching_executed_source(own_filename)
            probes['inner_outer'] = matching_executed_source(other_filename)
            probes['inner_run'] = in_source_run()
            raise boom
        ''')
        outer = _src('''
            from kenforma.units import execute_kenforma_source, matching_executed_source
            from kenforma.part.active import in_source_run
            probes['outer_start_source'] = matching_executed_source(own_filename)
            probes['outer_start_run'] = in_source_run()
            try:
                execute_kenforma_source(
                    inner_source,
                    extra_globals=inner_globals,
                    filename=inner_filename,
                )
            except KeyboardInterrupt as caught:
                probes['caught'] = caught
            probes['outer_restored_source'] = matching_executed_source(own_filename)
            probes['outer_restored_run'] = in_source_run()
            probes['inner_from_outer'] = matching_executed_source(inner_filename)
        ''')
        probes: dict = {}
        inner_globals = {
            'probes': probes,
            'own_filename': inner_filename,
            'other_filename': outer_filename,
            'boom': boom,
        }
        execute_kenforma_source(
            outer,
            extra_globals={
                'probes': probes,
                'own_filename': outer_filename,
                'inner_source': inner,
                'inner_filename': inner_filename,
                'inner_globals': inner_globals,
            },
            filename=outer_filename,
        )
        assert probes['inner_own'] == inner
        assert probes['inner_outer'] is None
        assert probes['inner_run'] is True
        assert probes['caught'] is boom
        assert type(probes['caught']) is KeyboardInterrupt
        assert probes['outer_restored_source'] == outer
        assert probes['outer_restored_run'] is True
        assert probes['inner_from_outer'] is None
        assert matching_executed_source(outer_filename) is None
        assert matching_executed_source(inner_filename) is None
        assert in_source_run() is False

    def test_inner_systemexit_keeps_code_and_restores_outer(self):
        """The outer source catches the same SystemExit, including its
        exit code, and the outer context is restored.
        """
        outer_filename = 'exit-outer.kenforma'
        inner_filename = 'exit-inner.kenforma'
        boom = SystemExit(9)
        inner = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            probes['inner_own'] = matching_executed_source(own_filename)
            probes['inner_run'] = in_source_run()
            raise boom
        ''')
        outer = _src('''
            from kenforma.units import execute_kenforma_source, matching_executed_source
            from kenforma.part.active import in_source_run
            probes['outer_start_source'] = matching_executed_source(own_filename)
            probes['outer_start_run'] = in_source_run()
            try:
                execute_kenforma_source(
                    inner_source,
                    extra_globals=inner_globals,
                    filename=inner_filename,
                )
            except SystemExit as caught:
                probes['caught'] = caught
            probes['outer_restored_source'] = matching_executed_source(own_filename)
            probes['outer_restored_run'] = in_source_run()
            probes['inner_from_outer'] = matching_executed_source(inner_filename)
        ''')
        probes: dict = {}
        inner_globals = {
            'probes': probes,
            'own_filename': inner_filename,
            'other_filename': outer_filename,
            'boom': boom,
        }
        execute_kenforma_source(
            outer,
            extra_globals={
                'probes': probes,
                'own_filename': outer_filename,
                'inner_source': inner,
                'inner_filename': inner_filename,
                'inner_globals': inner_globals,
            },
            filename=outer_filename,
        )
        assert probes['inner_own'] == inner
        assert probes['inner_run'] is True
        assert probes['caught'] is boom
        assert type(probes['caught']) is SystemExit
        assert probes['caught'].code == 9
        assert probes['outer_restored_source'] == outer
        assert probes['outer_restored_run'] is True
        assert probes['inner_from_outer'] is None
        assert matching_executed_source(outer_filename) is None
        assert matching_executed_source(inner_filename) is None
        assert in_source_run() is False

    def test_uncaught_outer_baseexception_leaves_no_stale_context(self):
        """An exception that leaves ``execute_kenforma_source`` must not
        keep the compiled text or the source-run flag for the next call.
        """
        filename = 'unwind.kenforma'

        class ProbeUnwind(BaseException):
            pass

        boom = ProbeUnwind('outer-unwind')
        failing = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            probes['failing_source'] = matching_executed_source(own_filename)
            probes['failing_run'] = in_source_run()
            raise boom
        ''')
        probes: dict = {}
        try:
            execute_kenforma_source(
                failing,
                extra_globals={
                    'probes': probes,
                    'own_filename': filename,
                    'boom': boom,
                },
                filename=filename,
            )
        except ProbeUnwind as caught:
            assert caught is boom
        else:
            raise AssertionError('the failed exec did not raise')
        assert probes['failing_source'] == failing
        assert probes['failing_run'] is True
        assert matching_executed_source(filename) is None
        assert in_source_run() is False

        nxt = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            probes['next_source'] = matching_executed_source(own_filename)
            probes['next_run'] = in_source_run()
        ''')
        assert nxt != failing
        execute_kenforma_source(
            nxt,
            extra_globals={'probes': probes, 'own_filename': filename},
            filename=filename,
        )
        assert probes['next_source'] == nxt
        assert probes['next_source'] != failing
        assert probes['next_run'] is True
        assert matching_executed_source(filename) is None
        assert in_source_run() is False


# ── 4. Parse/compile failure before the inner token is installed ──────────────


class TestParseFailurePreservesOuter:
    def test_syntaxerror_before_inner_token_does_not_clear_outer(self):
        """``ast.parse`` / ``compile`` run before the ContextVar token.
        A SyntaxError there must leave the already-running outer pair
        in place, and a later valid inner run must still publish and
        restore.
        """
        outer_filename = 'parse-outer.kenforma'
        inner_filename = 'parse-inner.kenforma'
        bad_inner = 'def (\n'
        valid_inner = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            probes['valid_own'] = matching_executed_source(own_filename)
            probes['valid_outer'] = matching_executed_source(other_filename)
            probes['valid_run'] = in_source_run()
        ''')
        outer = _src('''
            from kenforma.units import execute_kenforma_source, matching_executed_source
            from kenforma.part.active import in_source_run
            probes['before'] = matching_executed_source(own_filename)
            probes['before_run'] = in_source_run()
            try:
                execute_kenforma_source(bad_inner, filename=inner_filename)
            except SyntaxError as caught:
                probes['syntax'] = caught
            probes['after_bad'] = matching_executed_source(own_filename)
            probes['after_bad_inner'] = matching_executed_source(inner_filename)
            probes['after_bad_run'] = in_source_run()
            execute_kenforma_source(
                valid_inner,
                extra_globals=inner_globals,
                filename=inner_filename,
            )
            probes['after_valid'] = matching_executed_source(own_filename)
            probes['after_valid_inner'] = matching_executed_source(inner_filename)
            probes['after_valid_run'] = in_source_run()
        ''')
        probes: dict = {}
        inner_globals = {
            'probes': probes,
            'own_filename': inner_filename,
            'other_filename': outer_filename,
        }
        execute_kenforma_source(
            outer,
            extra_globals={
                'probes': probes,
                'own_filename': outer_filename,
                'bad_inner': bad_inner,
                'valid_inner': valid_inner,
                'inner_filename': inner_filename,
                'inner_globals': inner_globals,
            },
            filename=outer_filename,
        )
        assert probes['before'] == outer
        assert probes['before_run'] is True
        assert isinstance(probes['syntax'], SyntaxError)
        # Clearing the ContextVar on any inner exception would fail here.
        assert probes['after_bad'] == outer
        assert probes['after_bad_inner'] is None
        assert probes['after_bad_run'] is True
        assert probes['valid_own'] == valid_inner
        assert probes['valid_own'] != outer
        assert probes['valid_outer'] is None
        assert probes['valid_run'] is True
        assert probes['after_valid'] == outer
        assert probes['after_valid_inner'] is None
        assert probes['after_valid_run'] is True
        assert matching_executed_source(outer_filename) is None
        assert matching_executed_source(inner_filename) is None
        assert in_source_run() is False


# ── 5. Concurrent OS threads: ContextVar isolation only ───────────────────────


class TestThreadIsolation:
    def test_two_threads_see_only_their_own_executed_source(self, worker_pool):
        """Two threads, two literals, two filenames, a Barrier rendezvous.

        Each thread must see only its own active source. A process-global
        slot would make at least one thread observe the other filename.
        This does not exercise Part-state concurrency or geometry.
        """
        filename_a = 'thread-a.kenforma'
        filename_b = 'thread-b.kenforma'
        source_a = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            inside.wait()
            probes['own'] = matching_executed_source(own_filename)
            probes['peer'] = matching_executed_source(peer_filename)
            probes['run'] = in_source_run()
            sampled.wait()
        ''')
        source_b = _src('''
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            # thread-B marker keeps this literal distinct from A
            inside.wait()
            probes['own'] = matching_executed_source(own_filename)
            probes['peer'] = matching_executed_source(peer_filename)
            probes['run'] = in_source_run()
            sampled.wait()
        ''')
        assert source_a != source_b

        inside = threading.Barrier(3, timeout=_BARRIER_S)
        sampled = threading.Barrier(3, timeout=_BARRIER_S)
        worker_pool['barriers'].extend((inside, sampled))

        probes_a: dict = {}
        probes_b: dict = {}
        extra_a = {
            'probes': probes_a,
            'own_filename': filename_a,
            'peer_filename': filename_b,
            'inside': inside,
            'sampled': sampled,
        }
        extra_b = {
            'probes': probes_b,
            'own_filename': filename_b,
            'peer_filename': filename_a,
            'inside': inside,
            'sampled': sampled,
        }

        def worker(label, source, filename, extra):
            try:
                execute_kenforma_source(
                    source, extra_globals=extra, filename=filename,
                )
            except BaseException as exc:
                _record_worker_error(worker_pool, label, exc)
            extra['probes']['after_own'] = matching_executed_source(filename)
            extra['probes']['after_peer'] = matching_executed_source(
                extra['peer_filename'],
            )
            extra['probes']['after_run'] = in_source_run()

        thread_a = threading.Thread(
            target=worker,
            args=('A', source_a, filename_a, extra_a),
            name='executed-source-A',
        )
        thread_b = threading.Thread(
            target=worker,
            args=('B', source_b, filename_b, extra_b),
            name='executed-source-B',
        )
        worker_pool['threads'].extend((thread_a, thread_b))
        thread_a.start()
        thread_b.start()
        try:
            inside.wait(timeout=_BARRIER_S)
            sampled.wait(timeout=_BARRIER_S)
        except threading.BrokenBarrierError as exc:
            pytest.fail(f'rendezvous failed: {exc!r}; workers={worker_pool["errors"]!r}')
        thread_a.join(timeout=_JOIN_S)
        thread_b.join(timeout=_JOIN_S)
        assert not thread_a.is_alive()
        assert not thread_b.is_alive()
        assert worker_pool['errors'] == []

        assert probes_a['own'] == source_a
        assert probes_a['peer'] is None
        assert probes_a['run'] is True
        assert probes_a['after_own'] is None
        assert probes_a['after_peer'] is None
        assert probes_a['after_run'] is False

        assert probes_b['own'] == source_b
        assert probes_b['peer'] is None
        assert probes_b['run'] is True
        assert probes_b['after_own'] is None
        assert probes_b['after_peer'] is None
        assert probes_b['after_run'] is False

        assert matching_executed_source(filename_a) is None
        assert matching_executed_source(filename_b) is None
        assert in_source_run() is False


# ── 6. Exact executed text: Unicode, punctuation, not linecache ───────────────


class TestExactExecutedText:
    def test_matching_returns_executed_text_not_linecache(self, monkeypatch):
        """Unicode and punctuation in the executed string are preserved
        byte-for-byte. A planted ``linecache`` entry for the same
        filename must not replace that text. Matching does not read
        checkout files.
        """
        filename = 'unicode-probe.kenforma'
        executed = _src('''
            # café — ‘single’ “double” · 90° · 你好
            from kenforma.units import matching_executed_source
            from kenforma.part.active import in_source_run
            probes['source'] = matching_executed_source(own_filename)
            probes['run'] = in_source_run()
            probes['mark'] = 'café — ‘single’ “double” · 90° · 你好'
        ''')
        misleading = "# THIS IS LINECACHE / DISK TEXT — not executed\nprint('wrong')\n"
        previous = linecache.cache.get(filename)
        real_getlines = linecache.getlines

        def fake_getlines(name, module_globals=None):
            if name == filename:
                return misleading.splitlines(keepends=True)
            return real_getlines(name, module_globals)

        monkeypatch.setattr(linecache, 'getlines', fake_getlines)
        linecache.cache[filename] = (
            len(misleading),
            None,
            misleading.splitlines(keepends=True),
            filename,
        )
        probes: dict = {}
        try:
            execute_kenforma_source(
                executed,
                extra_globals={'probes': probes, 'own_filename': filename},
                filename=filename,
            )
            assert probes['source'] == executed
            assert probes['source'] != misleading
            assert 'café' in probes['source']
            assert '你好' in probes['source']
            assert '—' in probes['source']
            assert probes['mark'] == 'café — ‘single’ “double” · 90° · 你好'
            assert probes['run'] is True
            assert matching_executed_source(filename) is None
            assert in_source_run() is False
        finally:
            linecache.cache.pop(filename, None)
            if previous is not None:
                linecache.cache[filename] = previous
