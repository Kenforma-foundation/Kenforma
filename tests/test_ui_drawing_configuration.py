"""Offscreen combo for a drawing's load_part configuration pin.

The entries are '(active)' plus the same names as the Configuration
dock. An empty name list disables the combo. Listed in
QUICK_XVFB_EXTRA so hardware quick's xvfb step collects it.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QComboBox          # noqa: E402

from kenforma.part.configuration import (                    # noqa: E402
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.drawing_context import (                    # noqa: E402
    COMBO_OBJECT_NAME,
    populate_configuration_combo,
)
from kenforma.ui.drawing_preview_controller import (         # noqa: E402
    ACTIVE_CONFIGURATION,
)

pytestmark = pytest.mark.display


NAMES = (DEFAULT_CONFIGURATION_NAME, 'Thin')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_combo_entries_list_active_and_part_names(qapp):
    combo = QComboBox()
    combo.setObjectName(COMBO_OBJECT_NAME)
    populate_configuration_combo(combo, NAMES, current=None)
    assert [
        combo.itemText(i) for i in range(combo.count())
    ] == [ACTIVE_CONFIGURATION, DEFAULT_CONFIGURATION_NAME, 'Thin']
    assert combo.currentText() == ACTIVE_CONFIGURATION
    assert combo.isEnabled() is True
    assert combo.objectName() == COMBO_OBJECT_NAME

    populate_configuration_combo(combo, NAMES, current='Thin')
    assert combo.currentText() == 'Thin'
    assert combo.isEnabled() is True

    populate_configuration_combo(combo, (), current=None)
    assert [
        combo.itemText(i) for i in range(combo.count())
    ] == [ACTIVE_CONFIGURATION]
    assert combo.isEnabled() is False


def test_combo_refill_does_not_emit_activated(qapp):
    combo = QComboBox()
    hits = []
    combo.activated.connect(lambda _index: hits.append(combo.currentText()))
    populate_configuration_combo(combo, NAMES, current='Thin')
    populate_configuration_combo(combo, NAMES, current=None)
    assert hits == []
    assert combo.currentText() == ACTIVE_CONFIGURATION


_WINDOW_SOURCE = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Block'),
)
part = d.load_part(__file__, 'block.kenforma')
"""


def test_unknown_name_leaves_the_window_buffer_unchanged(qapp):
    """A refused pick does not write the editor or push undo."""
    from ._qt import require_editor_qt
    require_editor_qt(allow_module_level=False)
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing, without_gl

    with without_gl():
        window = KenformaMainWindow()
    try:
        window._editor.setText(_WINDOW_SOURCE)
        window._run_now_after_edit = lambda: None
        before = window._editor.text()
        undo_before = window._source_undo.peek_undo()
        ok = window._apply_drawing_configuration('Nope')
        assert ok is False
        assert window._editor.text() == before
        assert window._editor.text() == _WINDOW_SOURCE
        assert window._source_undo.peek_undo() is undo_before
    finally:
        closing(window, destroy=True)
