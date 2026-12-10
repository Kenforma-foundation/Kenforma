"""Process-lifetime QApplication pin (L31).

A dropped first ``QApplication`` runs PyQt6 ``pyqt6_cleanup_qobjects``,
which sets ``PyQtMonitor::enabled = false`` and never sets it back.
C++-created dialog-button wrappers then go stale and sip can return an
old ``QPushButton`` 16 bytes off — the product-dialog ``_build`` SIGSEGV
on hardware quick (revolve, pipe_flange, oring_groove). The fix is the
eager idempotent pin in ``tests/_qt.py`` ``require_qt()``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from . import _qt  # noqa: E402
from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

REPO = Path(__file__).resolve().parents[1]

_PROBE = '''\
from __future__ import annotations

from PyQt6 import sip
from PyQt6.QtWidgets import QApplication

from kenforma.ui.product_oring_groove_dialog import ORingGrooveDialog
from tests.test_ui_product_oring_groove import GrooveHost


def test_product_dialog_buttons_tracked_after_dropped_first_qapplication():
    app = QApplication.instance() or QApplication([])  # noqa: F841
    dialog = ORingGrooveDialog(window=GrooveHost())
    ok = dialog._ok
    cancel = dialog._cancel
    dialog.close()
    sip.delete(dialog)
    assert (sip.isdeleted(ok), sip.isdeleted(cancel)) == (True, True)
'''


def test_require_qt_holds_one_strong_reference():
    pinned = getattr(_qt, '_PROCESS_QAPP', None)
    assert pinned is not None and len(pinned) == 1
    assert pinned[0] is QApplication.instance()
    require_qt()
    assert len(_qt._PROCESS_QAPP) == 1
    assert _qt._PROCESS_QAPP[0] is pinned[0]
    assert QApplication.instance() is pinned[0]


_PREEXISTING_APP = '''\
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt6.QtWidgets import QApplication
pre = QApplication([])
from tests._qt import require_qt
require_qt()
from tests import _qt
assert _qt._PROCESS_QAPP[0] is pre
assert QApplication.instance() is pre
assert len(_qt._PROCESS_QAPP) == 1
require_qt()
assert len(_qt._PROCESS_QAPP) == 1
assert _qt._PROCESS_QAPP[0] is pre
'''


def test_require_qt_pins_a_preexisting_qapplication():
    env = os.environ.copy()
    env['QT_QPA_PLATFORM'] = 'offscreen'
    proc = subprocess.run(
        [sys.executable, '-c', _PREEXISTING_APP],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-4000:]


def test_dropped_first_qapplication_keeps_product_dialog_buttons_tracked(tmp_path):
    probe = tmp_path / 'l31_probe_test.py'
    probe.write_text(_PROBE, encoding='utf-8')
    env = os.environ.copy()
    env['QT_QPA_PLATFORM'] = 'offscreen'
    proc = subprocess.run(
        [
            sys.executable, '-m', 'pytest', '-q',
            '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
            '--rootdir', str(REPO), '-c', str(REPO / 'pytest.ini'),
            '-o', 'python_files=*.py',
            'tests/test_ui_pick_session_dead_owner.py::'
            'test_destroyed_receivers_return_to_baseline[commit]',
            str(probe),
        ],
        cwd=str(REPO),
        env=env,
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
    )
    tail = (proc.stdout + proc.stderr)[-4000:]
    assert proc.returncode == 0, tail
    assert '2 passed' in proc.stdout, tail
