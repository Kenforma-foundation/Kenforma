"""
tests/conftest.py
==================
One call, so every pytest worker configures XLA before anything in the
test session gets a chance to import JAX.

The bug: under `pytest-xdist -n 8`, eight worker processes each start a
JAX/XLA backend, and each preallocates ~75% of device memory the moment
it does. On a card that already holds a desktop session's VRAM (Andrew's
laptop), the eight workers fight over what is left and the losers hit
`CUDA_ERROR_OUT_OF_MEMORY` -- seen once (job behind PR #149), timing-
dependent, so it recurs rather than being a one-off.

Two fixes for this were drafted independently, before either seat knew
about the other's (`docs/handoffs/seat-gpu-2026-09-08.md` §6,
`docs/decisions.md`): forcing `JAX_PLATFORMS=cpu` for the GPU tier, and
this file, extending `kenforma/gpu/xla_memory.py`'s existing policy to
the test processes themselves. It is already what `kenforma/ui/app.py`
and `scripts/run_render_benchmark.py` do at import (PR #188) -- this is
not a new mechanism, only its extension to `tests/`.

This is the narrower fix, by the GPU seat's own read (owner of
xla_memory.py): it addresses the preallocation itself, so eight workers
can coexist on one card, rather than moving every worker off the GPU and
trading away GPU coverage on the tests that run under `-n 8`. GPU,
display, and real-OCC tiers run on Andrew's laptop via Lead.

Must run before any test module has a chance to import JAX: a conftest.py
is imported while pytest walks a directory, before it imports any test
module inside it, which is early enough here since every JAX-touching
test lives directly under `tests/`.
"""

import contextlib
import ctypes
import ntpath
import os
import sys


def _preload_windows_system_icu_for_pytest() -> None:
    """Preload ``%SystemRoot%\\System32\\icuuc.dll`` on Windows before pytest-qt."""
    if sys.platform != 'win32':
        return
    win_dll = getattr(ctypes, 'WinDLL', None)
    if win_dll is None:
        return
    sys_root = os.environ.get('SystemRoot') or r'C:\Windows'
    icu_path = ntpath.join(sys_root, 'System32', 'icuuc.dll')
    try:
        win_dll(icu_path)
    except OSError:
        pass


_preload_windows_system_icu_for_pytest()


def pytest_load_initial_conftests(early_config, parser, args):
    """Ensure System32 icuuc.dll is loaded before pytest-qt's pytest_configure."""
    _preload_windows_system_icu_for_pytest()

# Opt in to frozen nested params before any kenforma.part import.
# Production / the app leave this unset (zero freeze cost).
os.environ['KENFORMA_FREEZE_PARAMS'] = '1'

from kenforma.gpu.xla_memory import configure_xla_for_shared_gpu

_XLA_POLICY = configure_xla_for_shared_gpu()

# Printed unconditionally, not gated on -v: this line is the whole point
# under `pytest -n 8 -s` on the laptop -- one per worker, proof the policy
# actually landed in that process rather than being silently too late.
print(f'[tests/conftest.py] XLA policy: {_XLA_POLICY}', file=sys.stderr)

import math
import re
import signal
import warnings

# The assembly solver's persistent JAX cache stores mate values inside
# the compiled executable. The suite must not write that into the real
# user cache (~/.cache/kenforma/jax, or the home of whoever runs CI).
# Tests that exercise the cache spawn a subprocess and clear this.
os.environ['KENFORMA_JAX_CACHE'] = '0'

import pytest

#: Per-test limit for the real-OCC tier. A hang fails the test instead
#: of blocking the tier. Pure-Python tests are not marked, so this does
#: not change that tier. A non-positive finite value disables it.
#: Blank is unset. A non-numeric or non-finite value (including ``-inf``)
#: warns and uses the default.
OCC_TEST_TIMEOUT_ENV = 'KENFORMA_OCC_TEST_TIMEOUT'
OCC_TEST_TIMEOUT_DEFAULT = 300.0


def occ_test_timeout_seconds():
    """Seconds for an ``occ``-marked test, or None when the limit is off.

    Unset, blank, or whitespace uses the default, with no warning.
    A non-positive finite value disables the limit. ``float()`` accepts
    ``inf``, ``-inf``, and ``nan``; those, and any other non-finite
    value, warn and use the default. ``-inf`` does not disable the
    limit. A non-numeric value warns and uses the default too.
    ``nan`` must not be
    handed to pytest-timeout: its ``timeout > 0`` check is false, so
    the limit would be off with no warning.
    """
    raw = os.environ.get(OCC_TEST_TIMEOUT_ENV)
    if raw is None or raw.strip() == '':
        return OCC_TEST_TIMEOUT_DEFAULT
    try:
        value = float(raw)
    except ValueError:
        warnings.warn(
            f'{OCC_TEST_TIMEOUT_ENV}={raw!r} is not a number; '
            f'using {OCC_TEST_TIMEOUT_DEFAULT:g}s',
            UserWarning,
            stacklevel=2,
        )
        return OCC_TEST_TIMEOUT_DEFAULT
    if not math.isfinite(value):
        warnings.warn(
            f'{OCC_TEST_TIMEOUT_ENV}={raw!r} is not finite; '
            f'using {OCC_TEST_TIMEOUT_DEFAULT:g}s',
            UserWarning,
            stacklevel=2,
        )
        return OCC_TEST_TIMEOUT_DEFAULT
    if value <= 0:
        return None
    return value


def occ_timeout_method() -> str:
    """``signal`` when ``SIGALRM`` exists, otherwise ``thread``.

    pytest-timeout's signal method calls ``signal.SIGALRM``. Passing
    ``method='signal'`` on a platform without it aborts the session at
    the first occ test. The signal method also cannot interrupt a hang
    inside one OCC C++ call; the timer fires once that call returns
    to Python.
    """
    if hasattr(signal, 'SIGALRM'):
        return 'signal'
    return 'thread'


def apply_occ_test_timeouts(items, timeout_seconds, plugin_loaded):
    """Mark ``occ`` tests with ``pytest.mark.timeout``.

    No-op when the limit is disabled or pytest-timeout is not installed,
    and a test that already carries ``timeout`` keeps its own value.
    """
    if timeout_seconds is None or not plugin_loaded:
        return
    method = occ_timeout_method()
    for item in items:
        mark_occ_timeout(item, timeout_seconds, method)


def mark_occ_timeout(item, timeout_seconds, method) -> None:
    """One item's share of :func:`apply_occ_test_timeouts`."""
    if item.get_closest_marker('occ') is None:
        return
    if item.get_closest_marker('timeout') is not None:
        return
    item.add_marker(pytest.mark.timeout(timeout_seconds, method=method))


def pytest_addoption(parser):
    parser.addoption(
        '--run-scale',
        action='store_true',
        default=False,
        help=(
            'Run tests marked scale (the 100k and 1M open ladder). '
            'They are deselected by default, including when -m does '
            'not mention scale. -m scale selects them too.'
        ),
    )
    parser.addoption(
        '--run-slow',
        action='store_true',
        default=False,
        help=(
            'Run tests marked slow (checkpoint/release speed gates). '
            'They are deselected by default, including when -m does '
            'not mention slow. -m slow selects them too.'
        ),
    )
    parser.addoption(
        '--kf-profile-fixtures',
        action='store_true',
        default=False,
        help=(
            'Print setup / call / teardown durations at session end '
            '(#3198 xvfb per-test overhead). Off by default.'
        ),
    )


def markexpr_selects_scale(markexpr: str) -> bool:
    """True when ``markexpr`` names ``scale`` and does not negate it.

    ``not occ and not gpu and not display and not latex`` does not
    mention scale, so it does not select it. ``scale`` and
    ``scale and not gpu`` do. ``not scale`` does not.
    """
    if not markexpr or not markexpr.strip():
        return False
    for match in re.finditer(r'\bscale\b', markexpr):
        prefix = markexpr[:match.start()]
        words = re.findall(r'\b(?:not|and|or)\b', prefix)
        if words and words[-1] == 'not':
            continue
        return True
    return False


def scale_items_are_deselected(config) -> bool:
    """True unless ``--run-scale`` or ``-m`` asked for ``scale`` tests.

    test_occ_timeout_policy calls the collection hook with a stub config
    that has no pytest option object. Nothing is deselected then.
    """
    option = getattr(config, 'option', None)
    if option is None:
        return False
    markexpr = getattr(option, 'markexpr', '') or ''
    run_scale = bool(getattr(option, 'run_scale', False))
    return not (run_scale or markexpr_selects_scale(markexpr))


def deselect_scale_items(config, items) -> None:
    """Drop ``scale`` tests unless the run asked for them.

    Command-line ``-m`` replaces addopts, so a default ``-m "not scale"``
    would not survive the cloud tier's own ``-m`` string. This hook
    does, and it leaves that string unchanged.
    """
    if not scale_items_are_deselected(config):
        return
    keep = []
    dropped = []
    for item in items:
        if item.get_closest_marker('scale') is not None:
            dropped.append(item)
        else:
            keep.append(item)
    if not dropped:
        return
    config.hook.pytest_deselected(items=dropped)
    items[:] = keep


def markexpr_selects_slow(markexpr: str) -> bool:
    """True when ``markexpr`` names ``slow`` and does not negate it.

    Hardware and pr-tier ``-m`` strings do not mention slow, so they
    do not select it. ``slow`` and ``occ and slow`` do. ``not slow``
    does not. ``--run-slow`` is the other opt-in.
    """
    if not markexpr or not markexpr.strip():
        return False
    for match in re.finditer(r'\bslow\b', markexpr):
        prefix = markexpr[:match.start()]
        words = re.findall(r'\b(?:not|and|or)\b', prefix)
        if words and words[-1] == 'not':
            continue
        return True
    return False


def slow_items_are_deselected(config) -> bool:
    """True unless ``--run-slow`` or ``-m`` asked for ``slow`` tests.

    test_occ_timeout_policy calls the collection hook with a stub
    config that has no pytest option object. Nothing is deselected
    then.
    """
    option = getattr(config, 'option', None)
    if option is None:
        return False
    markexpr = getattr(option, 'markexpr', '') or ''
    run_slow = bool(getattr(option, 'run_slow', False))
    return not (run_slow or markexpr_selects_slow(markexpr))


def deselect_slow_items(config, items) -> None:
    """Drop ``slow`` tests unless the run asked for them.

    Command-line ``-m`` replaces addopts, so a default ``-m "not slow"``
    would not survive a tier's own ``-m`` string. This hook does, and
    it leaves that string unchanged.
    """
    if not slow_items_are_deselected(config):
        return
    keep = []
    dropped = []
    for item in items:
        if item.get_closest_marker('slow') is not None:
            dropped.append(item)
        else:
            keep.append(item)
    if not dropped:
        return
    config.hook.pytest_deselected(items=dropped)
    items[:] = keep


def markexpr_selects_quarantine(markexpr: str) -> bool:
    """True when ``markexpr`` names ``quarantine`` and does not negate it.

    Hardware quick, occ, and display ``-m`` strings do not mention it,
    so they do not select it. ``quarantine`` does. ``not quarantine``
    does not.
    """
    if not markexpr or not markexpr.strip():
        return False
    for match in re.finditer(r'\bquarantine\b', markexpr):
        prefix = markexpr[:match.start()]
        words = re.findall(r'\b(?:not|and|or)\b', prefix)
        if words and words[-1] == 'not':
            continue
        return True
    return False


def quarantine_items_are_deselected(config) -> bool:
    """True unless ``-m`` asked for ``quarantine`` tests.

    Kept for the nightly ``-m quarantine`` selector and the pin
    tests. Default CI no longer drops these items: they run as
    non-strict xfail (see :func:`apply_quarantine_xfails`).
    test_occ_timeout_policy calls the collection hook with a stub
    config that has no pytest option object. Nothing is deselected
    then.
    """
    option = getattr(config, 'option', None)
    if option is None:
        return False
    markexpr = getattr(option, 'markexpr', '') or ''
    return not markexpr_selects_quarantine(markexpr)


#: Nightly hardware.yml ``quarantine`` job. When set to ``1`` the
#: marker stays a real test so the report is pass/fail, not XFAIL.
QUARANTINE_REPORT_ENV = 'KENFORMA_QUARANTINE_REPORT'


def quarantine_report_mode() -> bool:
    """True when the nightly report job asked for real results."""
    return os.environ.get(QUARANTINE_REPORT_ENV, '') == '1'


def quarantine_ticket(marker) -> str:
    """Issue number from ``issue=`` or the older ``reason=`` form."""
    if marker is None:
        return ''
    kwargs = getattr(marker, 'kwargs', None) or {}
    for key in ('issue', 'reason'):
        value = kwargs.get(key)
        if value:
            return str(value)
    args = getattr(marker, 'args', None) or ()
    if args:
        return str(args[0])
    return ''


def apply_quarantine_xfails(items) -> None:
    """Mark quarantined tests as non-strict xfail unless reporting.

    Default CI still runs them. A flake is XFAIL; an unexpected pass
    is XPASS and does not fail the run (``strict=False``). The nightly
    job sets :data:`QUARANTINE_REPORT_ENV` and leaves them unmarked
    so the log is the real result. docs/ci-quarantine.md.
    """
    if quarantine_report_mode():
        return
    for item in items:
        mark = item.get_closest_marker('quarantine')
        if mark is None:
            continue
        issue = quarantine_ticket(mark)
        reason = f'quarantine {issue}'.strip() if issue else 'quarantine'
        item.add_marker(pytest.mark.xfail(strict=False, reason=reason))


def deselect_quarantine_items(config, items) -> None:
    """Historical helper name: applies non-strict xfail, does not drop.

    Default CI no longer deselects these items (2026-10-31). The
    nightly job still selects with ``-m quarantine``. tests/
    test_runner_kind_gating.py compares this helper to the one-pass
    hook; ``config`` is unused and kept so the call site stays.
    """
    del config
    apply_quarantine_xfails(items)


#: Set by ci/runner_kind.sh in hardware.yml. Unset means a local run:
#: nothing is gated. ``laptop`` gates nothing either. ``cloud-gpu`` (the
#: Spot T4, no real display, shared vCPUs) skips, with a reason, the
#: tests below. Any other value is a usage error, not a silent default.
RUNNER_KIND_ENV = 'KF_RUNNER_KIND'
RUNNER_KINDS = ('laptop', 'cloud-gpu')
#: Every runner-kind skip reason starts with this, so the summary can
#: count them across xdist workers from the skip reports alone.
RUNNER_KIND_SKIP_PREFIX = 'KF_RUNNER_KIND=cloud-gpu: '
#: hardware.yml full on the Spot T4. Other cloud-gpu runners (cpu-1,
#: gates, gpu2 quick) still skip the CUDA tier: they have no card, or
#: they are not the full host. Reviewed skip allowlist:
#: ci/t4_skip_allowlist.txt.
T4_CUDA_RUNNER = 'kf-runner-gpu-1'


def runner_kind():
    """``'laptop'``, ``'cloud-gpu'``, or ``None`` when unset or blank.

    A value outside :data:`RUNNER_KINDS` raises ``pytest.UsageError``:
    ``cloud`` or ``Laptop`` must not quietly run (or skip) the timing
    tests.
    """
    raw = os.environ.get(RUNNER_KIND_ENV)
    if raw is None or raw == '':
        return None
    if raw not in RUNNER_KINDS:
        raise pytest.UsageError(
            f'{RUNNER_KIND_ENV}={raw!r}; want one of {RUNNER_KINDS} '
            '(ci/runner_kind.sh sets it) or unset')
    return raw


def runner_kind_skip_reason(item, kind):
    """Why ``item`` does not run on this kind of runner, or ``None``.

    Only ``cloud-gpu`` skips anything. The laptop keeps every test.
    """
    if kind != 'cloud-gpu':
        return None
    if item.get_closest_marker('timing') is not None:
        return (RUNNER_KIND_SKIP_PREFIX + 'timing bound not asserted on '
                'the Spot T4; the laptop runs it')
    group = item.get_closest_marker('xdist_group')
    if group is not None and group.args and group.args[0] == 'real_display_focus':
        return (RUNNER_KIND_SKIP_PREFIX + 'needs a real desktop session; '
                'laptop only')
    if item.get_closest_marker('gpu') is not None:
        runner = os.environ.get('RUNNER_NAME', '')
        if runner == T4_CUDA_RUNNER:
            return None
        return (RUNNER_KIND_SKIP_PREFIX + 'CUDA tier is full-only '
                '(T4 kf-runner-gpu-1)')
    return None


def apply_runner_kind_skips(items, kind):
    """Add a ``skip`` marker with its reason; return how many."""
    skipped = 0
    for item in items:
        reason = runner_kind_skip_reason(item, kind)
        if reason:
            item.add_marker(pytest.mark.skip(reason=reason))
            skipped += 1
    return skipped


def runner_kind_skip_count(reports):
    """Skip reports whose reason is a runner-kind skip."""
    count = 0
    for report in reports:
        longrepr = getattr(report, 'longrepr', None)
        if isinstance(longrepr, tuple) and len(longrepr) == 3:
            text = str(longrepr[2])
        else:
            text = str(longrepr or '')
        if RUNNER_KIND_SKIP_PREFIX in text:
            count += 1
    return count


def pytest_collection_modifyitems(config, items):
    """One pass over the items, with the result of the three helpers.

    Same outcome as :func:`apply_occ_test_timeouts`, then
    :func:`deselect_scale_items`, then :func:`deselect_slow_items`,
    then :func:`apply_quarantine_xfails`, then
    :func:`apply_runner_kind_skips`, in that order: every ``occ``
    item gets its timeout (a deselected one too, as before), ``scale``
    and ``slow`` items are deselected in collection order,
    ``quarantine`` items stay and get a non-strict xfail, and only
    the items that stay get a runner-kind skip. Each marker is read
    at most once per item. The settings are read first, in the old
    order (timeout, plugin, scale, slow, kind), so the warnings come
    as they did; a bad ``KF_RUNNER_KIND`` has already stopped the
    session in ``pytest_configure``. The helpers stay as the
    reference, and tests/test_runner_kind_gating.py checks this hook
    against them.
    """
    timeout_seconds = occ_test_timeout_seconds()
    if not config.pluginmanager.hasplugin('timeout'):
        timeout_seconds = None
    method = occ_timeout_method() if timeout_seconds is not None else None
    drop_scale = scale_items_are_deselected(config)
    drop_slow = slow_items_are_deselected(config)
    kind = runner_kind()
    keep = []
    dropped = []
    for item in items:
        if timeout_seconds is not None:
            mark_occ_timeout(item, timeout_seconds, method)
        if drop_scale and item.get_closest_marker('scale') is not None:
            dropped.append(item)
            continue
        if drop_slow and item.get_closest_marker('slow') is not None:
            dropped.append(item)
            continue
        keep.append(item)
        reason = runner_kind_skip_reason(item, kind)
        if reason:
            item.add_marker(pytest.mark.skip(reason=reason))
    apply_quarantine_xfails(keep)
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = keep


def pytest_runtest_logreport(report):
    """Record setup / call / teardown durations for ``--kf-profile-fixtures``.

    An occ pytest-timeout also prints ``Timeout >300s <nodeid>`` so a
    ``-q`` / xdist summary still names the budget (#3262). pytest-timeout
    2.4.0's own fail text is ``Timeout (>300.0s) from pytest-timeout.``;
    ``-rfEs`` can drop that reason on a setup ERROR.
    """
    if report.when not in ('setup', 'call', 'teardown'):
        return
    _KF_PHASE_TIMES.append((report.nodeid, report.when, float(report.duration)))
    if report.failed:
        from tests.occ_timeout_log import annotate_timeout_report

        seconds = occ_test_timeout_seconds()
        if seconds is None:
            seconds = OCC_TEST_TIMEOUT_DEFAULT
        annotate_timeout_report(report, seconds)


def format_fixture_profile(rows, *, top: int = 15) -> list[str]:
    """Split pytest phase durations. ``rows`` is ``(nodeid, when, seconds)``."""
    by_node: dict[str, dict[str, float]] = {}
    for nodeid, when, duration in rows:
        slot = by_node.setdefault(nodeid, {'setup': 0.0, 'call': 0.0, 'teardown': 0.0})
        if when in slot:
            slot[when] += duration
    if not by_node:
        return ['kf fixture profile: no reports']
    ranked = sorted(
        by_node.items(),
        key=lambda item: item[1]['setup'] + item[1]['teardown'],
        reverse=True,
    )
    setup_total = sum(item[1]['setup'] for item in ranked)
    call_total = sum(item[1]['call'] for item in ranked)
    teardown_total = sum(item[1]['teardown'] for item in ranked)
    lines = [
        'kf fixture profile (setup / call / teardown), '
        f'top {min(top, len(ranked))} by setup+teardown:',
    ]
    for nodeid, phases in ranked[:top]:
        lines.append(
            f"  {phases['setup']:7.3f}s setup {phases['call']:7.3f}s call "
            f"{phases['teardown']:7.3f}s teardown  {nodeid}"
        )
    lines.append(
        f'totals: setup={setup_total:.3f}s call={call_total:.3f}s '
        f'teardown={teardown_total:.3f}s ({len(ranked)} tests)'
    )
    return lines


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """One line: the runner kind and how many tests it skipped.

    Counted from the skip reports, so it is right under xdist too. On
    the laptop the number is 0; QA reads that as no coverage dropped.
    """
    kind = runner_kind() or 'unset'
    count = runner_kind_skip_count(terminalreporter.stats.get('skipped', []))
    terminalreporter.write_line(
        f'{RUNNER_KIND_ENV}={kind}: {count} skipped for runner kind')
    if getattr(config.option, 'kf_profile_fixtures', False):
        rows = getattr(config, '_kf_phase_times', [])
        for line in format_fixture_profile(rows):
            terminalreporter.write_line(line)


def markexpr_excludes_display(markexpr: str) -> bool:
    """True when ``-m`` drops the display tier.

    ``not display`` and the plain-tier string do. ``display and not
    occ`` does not. An empty expression does not: the run can still
    collect display tests.
    """
    if not markexpr or not markexpr.strip():
        return False
    return re.search(r'\bnot\s+display\b', markexpr) is not None


VIEW_ANIM_MS_ENV = 'KENFORMA_VIEW_ANIM_MS'


def apply_display_tier_view_anim(config) -> None:
    """Display-tier ``-m`` runs disable the named-view tween unless set.

    ``KENFORMA_VIEW_ANIM_MS=0`` is instant. A leftover 16 ms QTimer
    from #3550 can fire after a test tears the window down (cpu-1
    xvfb abort 134 / segv 139). ``setdefault`` keeps an explicit
    value. ``not display`` and an empty ``-m`` leave the env alone.
    """
    option = getattr(config, 'option', None)
    markexpr = getattr(option, 'markexpr', '') or '' if option is not None else ''
    if markexpr_excludes_display(markexpr):
        return
    if not markexpr or 'display' not in markexpr:
        return
    os.environ.setdefault(VIEW_ANIM_MS_ENV, '0')


def _cancel_all_view_tweens() -> None:
    """Stop every live viewport's named-view QTimer."""
    viewport_mod = sys.modules.get('kenforma.ui.viewport')
    if viewport_mod is None:
        return
    live = getattr(viewport_mod, '_LIVE_VIEWPORTS', None)
    if live is None:
        return
    try:
        from kenforma.ui.qt_alive import qt_alive
    except ImportError:
        def qt_alive(obj):
            return obj is not None
    for viewport in list(live):
        if not qt_alive(viewport):
            continue
        cancel = getattr(viewport, '_cancel_view_animation', None)
        if not callable(cancel):
            continue
        try:
            cancel()
        except (AttributeError, RuntimeError, TypeError):
            pass


def _process_ui_events() -> None:
    widgets = sys.modules.get('PyQt6.QtWidgets')
    if widgets is None:
        return
    app = widgets.QApplication.instance()
    if app is None:
        return
    try:
        app.processEvents()
    except RuntimeError:
        pass


def use_loadgroup_for_display(config) -> None:
    """Keep ``real_display_focus`` on one worker when xdist distributes.

    The default ``--dist=load`` splits keyboard tests across workers.
    On a real display those windows steal activation from each other.
    ``loadgroup`` sends the group to one worker. An explicit ``--dist``
    other than ``load`` is left alone, and ``-n 0`` stays in-process.
    Workers must not take this branch: it would start another session.
    They re-parse argv, so ``pytest_configure_node`` carries the switch
    and the worker sets ``option.loadgroup`` itself.
    """
    if getattr(config, 'workerinput', None) is not None:
        return
    option = getattr(config, 'option', None)
    if option is None:
        return
    if not config.pluginmanager.hasplugin('xdist'):
        return
    if not getattr(option, 'numprocesses', None):
        return
    if getattr(option, 'dist', 'no') != 'load':
        return
    markexpr = getattr(option, 'markexpr', '') or ''
    if markexpr_excludes_display(markexpr):
        return
    option.dist = 'loadgroup'


@pytest.hookimpl(optionalhook=True)
def pytest_configure_node(node):
    """Tell a worker that the controller switched to loadgroup.

    xdist workers rebuild options from the original argv
    (``xdist/remote.py`` sets ``option.loadgroup`` from ``--dist``).
    A controller-only ``option.dist = 'loadgroup'`` never suffixes
    ``@real_display_focus``, and the scheduler then splits the group.
    """
    if node.config.option.dist == 'loadgroup':
        node.workerinput['kenforma_loadgroup'] = True


#: True after this process minted ``KENFORMA_GPU_EDGE_RUN``. A nested
#: pytest is a new process and mints again; a second ``pytest_configure``
#: in the same controller keeps the first key so xdist workers that
#: already inherited it still match ``sessionfinish``.
_GPU_EDGE_RUN_MINTED = False


#: Filled by :func:`pytest_runtest_logreport` when the session asked
#: for ``--kf-profile-fixtures``. Always appended; the summary is gated.
_KF_PHASE_TIMES = []


def pytest_configure(config):
    _KF_PHASE_TIMES.clear()
    config._kf_phase_times = _KF_PHASE_TIMES
    # A bad KF_RUNNER_KIND stops the session before collection.
    runner_kind()
    # Controller chooses the gpu-edge publish key. execnet popen
    # workers inherit this env; they do not have TESTRUNUID here.
    # Mint once per controller *process*. setdefault kept a parent
    # pytest's key (nested mocked-GL / focus-worker children), so
    # sessionfinish failed C2 on a live 1–3 bin occ publish and
    # rmtree'd it — hw full 37047806579 / #3080.
    if getattr(config, 'workerinput', None) is None:
        global _GPU_EDGE_RUN_MINTED
        if not _GPU_EDGE_RUN_MINTED:
            import uuid

            from tests.gpu_edge_numbering_support import RUN_ENV
            os.environ[RUN_ENV] = uuid.uuid4().hex
            _GPU_EDGE_RUN_MINTED = True
    workerinput = getattr(config, 'workerinput', None)
    if workerinput is not None and workerinput.get('kenforma_loadgroup'):
        config.option.loadgroup = True
    use_loadgroup_for_display(config)
    apply_display_tier_view_anim(config)
    config.addinivalue_line(
        'markers',
        'real_qmenu_exec: the test opens a real QMenu.exec on purpose and '
        'closes it itself (e.g. a QTimer that sends the keys), so the '
        'modal QMenu guard below leaves QMenu.exec alone for it')
    config.addinivalue_line(
        'markers',
        'quarantine: flaky on main twice in 7 days '
        '(docs/ci-quarantine.md); @pytest.mark.quarantine(issue="#N"); '
        'non-strict xfail unless KENFORMA_QUARANTINE_REPORT=1')


@pytest.fixture(scope='session', autouse=True)
def _isolate_qsettings(tmp_path_factory):
    """Point QSettings at a tmp dir. Tests must not use the runner ini.

    Stub fallbacks call ``app_settings()``. Without this, that opens
    the real ``Kenforma/Kenforma`` store. ``setPath`` covers both
    formats; ``XDG_CONFIG_HOME`` covers a child process that starts
    QApplication after this fixture.
    """
    root = tmp_path_factory.mktemp('qsettings')
    previous = os.environ.get('XDG_CONFIG_HOME')
    os.environ['XDG_CONFIG_HOME'] = str(root)
    try:
        try:
            from PyQt6.QtCore import QSettings
        except ImportError:
            yield root
            return
        for fmt in (QSettings.Format.IniFormat, QSettings.Format.NativeFormat):
            QSettings.setPath(fmt, QSettings.Scope.UserScope, str(root))
        yield root
    finally:
        if previous is None:
            os.environ.pop('XDG_CONFIG_HOME', None)
        else:
            os.environ['XDG_CONFIG_HOME'] = previous


@pytest.fixture(autouse=True)
def _release_leftover_gl_context_after_test():
    """Drop a leftover current ``QOpenGLContext`` after each test.

    Since #4000 pinned one ``QApplication`` for the process, an earlier
    test can leave ``QOpenGLContext.currentContext()`` set on the xdist
    worker. Later stub viewports then reach
    ``KenformaGLViewport._release_scale_target_if_unused`` and raise
    ``RuntimeError: super-class __init__() of type KenformaGLViewport
    was never called`` or ``AttributeError: context``. Cheap no-op when
    nothing is current; no widget sweep. Separate from the e2e failsafe
    timer teardown so a rebase on #4113 is a one-hunk conflict.
    """
    yield
    if sys.modules.get('PyQt6.QtGui') is None:
        return
    from tests._qt import release_current_gl_context
    release_current_gl_context()


# ── Modal QMenu guard ─────────────────────────────────────────────────────────
#
# ``QMenu.exec`` runs a modal loop that only a user (or a test that stubs
# it) can end. Offscreen and on the laptop's real display alike it blocks
# for good, so a test that reaches one unstubbed hangs its worker instead
# of failing: hardware full run 36570072536 lost three 240 s timeouts and
# its 30-minute step cap to box-select tests whose two-face selection
# queued U2's quick-mate popup (``_offer_quick_mates`` ->
# ``_choose_from_menu`` -> ``menu.exec``), which pytest-qt's
# post-test ``processEvents`` then opened.
#
# This replaces ``QMenu.exec`` for every test with a stand-in that raises
# at once, naming the test. Inside a Qt slot pytest-qt reports the raise
# as an exception caught in the Qt event loop; the fixture also fails the
# test at teardown in case product code swallowed it. A test that
# monkeypatches ``QMenu.exec`` itself, or stubs the window's
# ``_choose_from_menu``, is unaffected: its own patch lands after this
# one and is undone first. A test that opens a real menu on purpose and
# dismisses it itself says so with ``@pytest.mark.real_qmenu_exec``. Qt
# is not imported here: a session that never loaded ``PyQt6.QtWidgets``
# has no menu to open.


class UnstubbedModalMenu(AssertionError):
    """A test reached a real ``QMenu.exec``, which would block forever."""


@pytest.fixture(autouse=True)
def _no_unstubbed_modal_qmenu(request, monkeypatch):
    widgets = sys.modules.get('PyQt6.QtWidgets')
    if widgets is None or request.node.get_closest_marker('real_qmenu_exec'):
        yield
        return
    reached = []
    nodeid = request.node.nodeid

    def exec_blocks_forever(*args, **kwargs):
        reached.append(args)
        raise UnstubbedModalMenu(
            f'{nodeid} reached QMenu.exec unstubbed. The modal menu would '
            f'block with nobody to dismiss it (hw full run 36570072536). '
            f"Stub the caller, e.g. the window's _choose_from_menu, or "
            f"monkeypatch QMenu.exec.")

    monkeypatch.setattr(widgets.QMenu, 'exec', exec_blocks_forever)
    yield
    if reached:
        pytest.fail(
            f'{nodeid} reached QMenu.exec unstubbed {len(reached)} time(s) '
            f'(see UnstubbedModalMenu above).', pytrace=False)


class LiveDofChild(AssertionError):
    """A DOF QProcess was still running after the test returned."""


def _live_dof_children():
    """QProcess objects still running a DOF worker after a test."""
    widgets = sys.modules.get('PyQt6.QtWidgets')
    core = sys.modules.get('PyQt6.QtCore')
    if widgets is None or core is None:
        return []
    app = widgets.QApplication.instance()
    if app is None:
        return []
    QProcess = getattr(core, 'QProcess', None)
    if QProcess is None:
        return []
    live = []
    try:
        not_running = QProcess.ProcessState.NotRunning
    except AttributeError:
        return []
    seen = set()
    viewport_mod = sys.modules.get('kenforma.ui.viewport')
    live_set = getattr(viewport_mod, '_LIVE_VIEWPORTS', None)
    if live_set is not None:
        try:
            from PyQt6 import sip
        except ImportError:
            sip = None
        for widget in list(live_set):
            try:
                if sip is not None and sip.isdeleted(widget):
                    continue
            except (TypeError, RuntimeError, ValueError, AttributeError):
                continue
            running = getattr(widget, '_dof_process_running', None)
            if callable(running):
                try:
                    if running():
                        ident = id(widget)
                        if ident not in seen:
                            seen.add(ident)
                            live.append(widget)
                except RuntimeError:
                    pass
            proc = getattr(widget, '_dof_proc', None)
            if proc is None:
                continue
            try:
                if proc.state() != not_running:
                    ident = id(proc)
                    if ident not in seen:
                        seen.add(ident)
                        live.append(proc)
            except RuntimeError:
                pass
    try:
        children = app.findChildren(QProcess)
    except RuntimeError:
        children = []
    for proc in children:
        try:
            if proc.state() != not_running:
                ident = id(proc)
                if ident not in seen:
                    seen.add(ident)
                    live.append(proc)
        except RuntimeError:
            pass
    return live


@pytest.fixture(autouse=True)
def _cancel_view_tweens_after_ui_test():
    """A named-view QTimer must not fire after the window is gone.

    #3550's 16 ms tween is only ``deleteLater``'d. On cpu-1 xvfb the
    tick can land in pytest-qt's qapp teardown (abort 134 / segv 139).
    Cancel leftover tweens and flush the queue after each UI test.
    """
    _cancel_all_view_tweens()
    yield
    if sys.modules.get('PyQt6.QtWidgets') is None:
        return
    _cancel_all_view_tweens()
    _process_ui_events()


@pytest.fixture(autouse=True)
def _no_live_dof_child():
    """A pre-spawned DOF child must not outlive the test that created it."""
    yield
    if sys.modules.get('PyQt6.QtWidgets') is None:
        return
    live = _live_dof_children()
    viewport_mod = sys.modules.get('kenforma.ui.viewport')
    shutdown = getattr(viewport_mod, '_shutdown_all_viewport_dof', None)
    if callable(shutdown):
        shutdown()
    if not live:
        return
    pytest.fail(
        f'{len(live)} live DOF child(ren) after the test '
        f'(QProcess still running). Shutdown must kill + waitForFinished.',
        pytrace=False,
    )


_HELD_MODIFIER_KEYS = (
    ('ControlModifier', 'Key_Control'),
    ('ShiftModifier', 'Key_Shift'),
    ('AltModifier', 'Key_Alt'),
    ('MetaModifier', 'Key_Meta'),
)


@pytest.fixture(autouse=True)
def _release_stuck_modifiers_after_test():
    """Let go of Ctrl, Shift, Alt, Meta and Keypad left down by a test.

    A ``QTest.keyPress`` / ``keyClick`` with modifiers and no matching
    release leaves ``QApplication.keyboardModifiers()`` set for every
    later test on the worker (Alt-drag orbit read a stale Ctrl; #4137).
    Release each held key in turn, as a keyboard would; the last release
    carries no modifiers, which also clears Keypad. No-op when nothing is
    held. Does not import Qt; waits until a UI test has already loaded it.
    """
    yield
    widgets = sys.modules.get('PyQt6.QtWidgets')
    if widgets is None:
        return
    app = widgets.QApplication.instance()
    if app is None:
        return
    from PyQt6.QtCore import Qt
    held = app.keyboardModifiers()
    if held == Qt.KeyboardModifier.NoModifier:
        return
    from PyQt6.QtTest import QTest
    pending = [
        (getattr(Qt.KeyboardModifier, flag), getattr(Qt.Key, key))
        for flag, key in _HELD_MODIFIER_KEYS
        if held & getattr(Qt.KeyboardModifier, flag)]
    if not pending:
        # Keypad alone has no key of its own.
        pending = [(Qt.KeyboardModifier.NoModifier, Qt.Key.Key_Control)]
    left = held & ~Qt.KeyboardModifier.KeypadModifier
    # A key event delivered to any widget sets the app's modifiers to the
    # event's own; a throwaway widget keeps it away from the test's UI.
    target = widgets.QWidget()
    for modifier, key in pending:
        left &= ~modifier
        QTest.keyRelease(target, key, left)
    target.deleteLater()


def _app_style_sheet():
    """The live QApplication and its style sheet, or (None, None).

    Does not import Qt: returns (None, None) until a UI test loaded it.
    """
    widgets = sys.modules.get('PyQt6.QtWidgets')
    if widgets is None:
        return None, None
    app = widgets.QApplication.instance()
    if app is None:
        return None, None
    return app, app.styleSheet()


@contextlib.contextmanager
def app_style_sheet_restored():
    """Put back the app style sheet the block found when it ends.

    ``set_current_theme`` (and anything else that calls
    ``QApplication.setStyleSheet``) leaves its sheet on the app for every
    later test on the worker. The leaked QStyleSheetStyle then repolishes
    fresh widgets and has segfaulted the hardware tier (#4619 / #4629;
    QA2 #4629 FU2 found 8 more files leaking it). An app made inside the
    block gets the empty sheet a fresh app has.
    """
    _, before = _app_style_sheet()
    try:
        yield
    finally:
        app, now = _app_style_sheet()
        if app is not None and now != (before or ''):
            app.setStyleSheet(before or '')


@pytest.fixture(autouse=True)
def _restore_app_style_sheet_after_test():
    """One place for the app style-sheet reset (Andrew, 2026-11-30)."""
    with app_style_sheet_restored():
        yield


@pytest.fixture
def source_rewrite_cases():
    """Shared quantity/reference rewrite corpus for editing-dialog PRs."""
    from tests.source_rewrite_corpus import source_rewrite_corpus

    return source_rewrite_corpus()


def pytest_sessionfinish(session, exitstatus):
    """Fail if gpu-edge numbering published 1–3 bins of a kind (C2).

    Bins that are not last return without asserting. A ``-k shard0``,
    ``--lf``, or deselect would then pass with zero asserts. Only the
    xdist controller (or a non-xdist process) sees every worker's
    publish; workers return here immediately. A nested pytest that
    inherited this session's key used to fail here and rmtree the
    live dir (#3080). The stats dir is removed after the check (N1).
    """
    if getattr(session.config, 'workerinput', None) is not None:
        return
    import shutil

    from tests.gpu_edge_numbering_support import (
        incomplete_kind_bins,
        stats_dir_path,
    )

    path = stats_dir_path()
    try:
        incomplete = incomplete_kind_bins(path)
        if incomplete:
            session.exitstatus = 1
            sys.stderr.write(
                'gpu-edge numbering: partial shard publish '
                f'({", ".join(incomplete)}). A -k / --lf / deselect '
                'run published 1–3 bins and asserted nothing.\n'
            )
    finally:
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
