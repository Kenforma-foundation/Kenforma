"""Every Suggest Dimensions widget the panel styles paints at its sheet size.

#4257 (l39_243) re-polishes each styled widget in ``_sync_fonts`` after a
chrome change, so the painted font is the size the scaled sheet names.
The #4247 pins (tests/test_ui_l39_suggest_dims_plain.py ``_painted_metrics``)
check only the header; re-polishing the header alone survived (#4257 UI
review FU-1, mutant M4). These pins check the 11 px list, the plain-text
pane, the check box and the three buttons as well, at 13 px -> 14 pt and
13 px -> 26 px, so a re-polish that skips any of them fails here.
"""
from __future__ import annotations

import re

import pytest

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFontDatabase, QFontInfo                 # noqa: E402
from PyQt6.QtWidgets import QApplication                         # noqa: E402

from kenforma.ui.suggest_dimensions_panel import (               # noqa: E402
    SuggestDimensionsPanel,
)

from .test_ui_l39_suggest_dims_plain import _official_chrome     # noqa: E402

pytestmark = pytest.mark.xdist_group('app_chrome')

_SHEET_PX = re.compile(r'font-size:\s*(\d+)px')
_SHEET_FAMILY = re.compile(r"font-family:\s*'([^']+)'")


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


def _mismatches(panel, qapp):
    """(widget, painted px, sheet px) for each styled widget that disagrees."""
    QApplication.processEvents()
    bad = []
    families = set(QFontDatabase.families())
    for widget, _sheet in panel._styled:
        widget.ensurePolished()
        sheet = widget.styleSheet()
        m = _SHEET_PX.search(sheet)
        if m is None:
            continue
        px = int(m.group(1))
        font = widget.font()
        if font.pixelSize() != px:
            bad.append((type(widget).__name__, font.pixelSize(), px))
            continue
        fam = _SHEET_FAMILY.search(sheet)
        if fam and fam.group(1) in families:
            if QFontInfo(font).family() != fam.group(1):
                bad.append((type(widget).__name__,
                            QFontInfo(font).family(), fam.group(1)))
    return bad


def test_every_styled_widget_names_a_pixel_size(qapp):
    panel = SuggestDimensionsPanel()
    try:
        kinds = {type(w).__name__ for w, _s in panel._styled
                 if _SHEET_PX.search(w.styleSheet())}
        assert {'QLabel', 'QListWidget', 'QPlainTextEdit',
                'QCheckBox'} <= kinds
    finally:
        panel.deleteLater()
        qapp.processEvents()


@pytest.fixture
def panel(qapp):
    p = SuggestDimensionsPanel()
    p.show()
    qapp.processEvents()
    try:
        yield p
    finally:
        p.close()
        p.deleteLater()
        qapp.processEvents()


@pytest.mark.parametrize('spec,width', [
    ('14pt', 320), ('26px', 320), ('14pt', 200), ('26px', 200)])
def test_every_styled_widget_paints_at_its_sheet_size_after_a_live_change(
        panel, qapp, spec, width):
    before = [w.styleSheet() for w, _s in panel._styled]
    with _official_chrome(qapp, spec):
        if width < 320:
            panel.setMinimumWidth(0)
        panel.resize(width, 600)
        qapp.processEvents()
        after = [w.styleSheet() for w, _s in panel._styled]
        assert after != before, 'the live change did not rescale'
        assert _mismatches(panel, qapp) == []
