"""Plain ``-n 2`` puts every real_display_focus test on one worker.

xdist workers rebuild options from the original command line, so a
controller-only ``option.dist = 'loadgroup'`` does not suffix
``@real_display_focus`` and the focus tests split. Main's pin at
``bac4d4bf`` (after #2659) is 70. Hole Wizard added two key tests
(72). #2918's focused-editor Undo tests bring the count to 77.
#2971 adds two body-Move Enter/undo tests (79).
#3011's activateWindow + qtbot.waitUntil undo pin is 80.
#3031 adds one Ctrl+K Undo focus test (81).
#3020's seven Ctrl+Z panel pins call ``_activate_and_focus_editor``
(+7). #3061 adds three redo / Ctrl+Y panel pins (+3). The
#3011 / #3013 undo pin stays in this inventory via
``activateWindow`` + ``qtbot.waitUntil``. 81 + 7 + 3 = 91.
#3088's hole-emit undo pin stays in this inventory (``display`` +
``keyClick``); hardware quick xvfb collects the file via
``QUICK_XVFB_EXTRA``.
#3147 leaves only the two Run-keeps-3D-focus pins in
``tests/test_ui_sketch_viewport_undo.py`` (+2). Those assert
``hasFocus`` after ``load_part`` / ``load_assembly`` and need a
real WM (laptop-only). The four sketch-undo pins fire the window
history QAction (viewport) or send a KeyPress to the editor, and
stay out of this group so cloud-gpu CI / xvfb collect them.
91 + 2 = 93.
#3210 adds the three viewport Menu / Shift+F10 pins (+3).
93 + 3 = 96.
#3218 adds the editor-focused Delete-relation guard (+1).
96 + 1 = 97.
#3314 T1: canvas/tree import Ctrl+Z and sweep-edit Ctrl+Z use
``QTest.keyClick`` on the window (+2).
97 + 2 = 99.
#3314 R3 B7b/B7c: typing-before-hide, hide-before-typing, and
the sketch-floor Ctrl+Z pin (+3).
99 + 3 = 102.
``pytest_configure_node`` is what reaches the workers. This runs
those tests under ``-n 2`` with
no ``--dist`` and reads which worker started each one. The protocol
hook returns before the test body: the worker id is the assignment,
and a product failure inside a focus test cannot hide a split.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from .gpu_edge_numbering_support import drop_inherited_run_env
from .real_display_focus import focus_test_ids

_EXPECTED = 102
_SUFFIX = '@real_display_focus'

_PLUGIN = """\
import os
from pathlib import Path

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item, nextitem):
    worker = os.environ.get('PYTEST_XDIST_WORKER', 'controller')
    log = Path(os.environ['KENFORMA_WORKER_LOG'])
    nodeid = item.nodeid
    suffix = '@real_display_focus'
    if nodeid.endswith(suffix):
        nodeid = nodeid[: -len(suffix)]
    with (log / f'{worker}.log').open('a', encoding='utf-8') as handle:
        handle.write(nodeid + '\\n')
    return True
"""


def _child_env(log_dir: Path) -> dict[str, str]:
    env = os.environ.copy()
    for key in list(env):
        if key.startswith('PYTEST_'):
            del env[key]
    env.pop('PYTEST_ADDOPTS', None)
    drop_inherited_run_env(env)
    env['KENFORMA_WORKER_LOG'] = str(log_dir)
    env['QT_QPA_PLATFORM'] = 'offscreen'
    env['PYTHONPATH'] = os.pathsep.join(
        [str(log_dir.parent), env.get('PYTHONPATH', '')]
    )
    return env


def _assigned(log_dir: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in sorted(log_dir.glob('*.log')):
        lines = [
            line.strip() for line in path.read_text(encoding='utf-8').splitlines()
            if line.strip()
        ]
        if lines:
            found[path.stem] = lines
    return found


@pytest.mark.quarantine(issue="#3567")
def test_plain_n2_puts_the_real_display_focus_tests_on_one_worker(tmp_path):
    ids = focus_test_ids()
    assert len(ids) == _EXPECTED
    log_dir = tmp_path / 'workers'
    log_dir.mkdir()
    plugin = tmp_path / 'kenforma_worker_log.py'
    plugin.write_text(_PLUGIN, encoding='utf-8')
    command = [
        sys.executable, '-m', 'pytest',
        '-n', '2',
        '-p', 'kenforma_worker_log',
        '-p', 'no:cacheprovider',
        '-q', '--tb=line',
        *ids,
    ]
    assert '--dist' not in command
    proc = subprocess.run(
        command,
        cwd=Path(__file__).resolve().parent.parent,
        env=_child_env(log_dir),
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assigned = _assigned(log_dir)
    counts = {worker: len(nodeids) for worker, nodeids in assigned.items()}
    detail = (
        f'counts={counts}\n'
        f'returncode={proc.returncode}\n'
        f'{proc.stdout}\n{proc.stderr}'
    )
    assert proc.returncode == 0, detail
    assert counts, detail
    assert sum(counts.values()) == _EXPECTED, detail
    assert max(counts.values()) == _EXPECTED, detail
    landed = [nodeid for nodeids in assigned.values() for nodeid in nodeids]
    stripped = [
        nodeid[: -len(_SUFFIX)] if nodeid.endswith(_SUFFIX) else nodeid
        for nodeid in landed
    ]
    assert len(stripped) == len(set(stripped)) == _EXPECTED, detail
    assert set(stripped) == set(ids), detail
