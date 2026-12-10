"""l39_458: pin the DeferredDelete flush in the l39 clear-dialog helpers.

QA2 LOW on #4469: removing every ``sendPostedEvents(..., DeferredDelete)``
call left the official clear-dialog files green (only ~12x slower), so a
reverted flush could merge silently and bring back the zombie pile-up
that crashed quick-tier xdist workers.  These pins fail on that revert
without timing: each shared ``_close`` helper must actually destroy the
dialog and leave no extra top-level widget, and every ``.deleteLater()``
(dialogs and probe labels alike; QA2 LOW on #4470) in the clear-dialog
test files must be followed by a DeferredDelete flush.
"""

from __future__ import annotations

import importlib
import os
import re
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6 import sip  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from tests.test_ui_l39_clear_dialog_font import (  # noqa: E402
    CONSUMERS, _official_13px,
)

HELPER_MODULES = (
    'tests.test_ui_l39_clear_dialog_fit_not_user',
    'tests.test_ui_l39_clear_dialog_font',
    'tests.test_ui_l39_clear_dialog_screen_refit',
    'tests.test_ui_l39_clear_dialog_short_screen',
)
TESTS_DIR = Path(__file__).resolve().parent
FLUSH = re.compile(r'sendPostedEvents\(\s*None\s*,\s*QEvent\.Type\.DeferredDelete')


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def chrome(qapp):
    yield qapp
    _official_13px(qapp)


def _settle(qapp, n=4):
    for _ in range(n):
        qapp.processEvents()


def _tops(qapp):
    return [w for w in qapp.topLevelWidgets() if not sip.isdeleted(w)]


@pytest.mark.parametrize('module', HELPER_MODULES,
                         ids=[m.rsplit('_dialog_', 1)[1] for m in HELPER_MODULES])
@pytest.mark.parametrize('name,builder', CONSUMERS[:2],
                         ids=[n for n, _ in CONSUMERS[:2]])
def test_close_helper_destroys_dialog(module, name, builder, qapp, chrome):
    close = importlib.import_module(module)._close
    _official_13px(qapp)
    _settle(qapp)
    before = len(_tops(qapp))
    dialog = builder()
    dialog.show()
    _settle(qapp)
    assert len(_tops(qapp)) > before
    close(dialog, qapp)
    assert sip.isdeleted(dialog), (
        f'{module}._close left {name} alive: deleteLater() needs a '
        'DeferredDelete flush (QA2 LOW on #4469)')
    assert len(_tops(qapp)) <= before, (module, name)


def test_every_clear_dialog_delete_is_flushed():
    files = sorted(p for p in TESTS_DIR.glob('test_ui_l39_clear_dialog_*.py')
                   if p.name != Path(__file__).name)
    assert files
    missing = []
    for path in files:
        lines = path.read_text(encoding='utf-8').splitlines()
        for i, line in enumerate(lines):
            if '.deleteLater()' not in line:
                continue
            nxt = '\n'.join(lines[i + 1:i + 3])
            if not FLUSH.search(nxt):
                missing.append(f'{path.name}:{i + 1}')
    assert not missing, missing
