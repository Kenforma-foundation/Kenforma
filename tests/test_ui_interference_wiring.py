"""
tests/test_ui_interference_wiring.py
====================================
The Interference dock, wired to a run. Display tier.

``tests/test_ui_interference.py`` decides what the notice says and
needs no display. This checks when the window fills the dock, when it
must stay quiet, and that a pair click highlights the two instances.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.assembly.clash import Clash                  # noqa: E402
from kenforma.ui.interference import ClashReport           # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w, destroy=True)


def _report(*pairs, unavailable=None):
    clashes = tuple(Clash(a, b, dist) for a, b, dist in pairs)
    return ClashReport(clashes=clashes, unavailable=unavailable)


class TestTheDock:

    def test_the_dock_and_shortcut_exist(self, window):
        """The dock is built with the window, and Ctrl+Shift+I is bound.

        ``isHidden()`` on a never-shown window is not the stored
        default — the same reason Feature DAG's visibility test lives
        on a shown window with isolated QSettings. Existence plus the
        shortcut is what this fixture can pin.
        """
        assert window._interference_dock is not None
        assert window._interference_panel is not None
        assert window._interference_action.shortcut().toString() == 'Ctrl+Shift+I'

    def test_a_part_run_empties_it(self, window):
        window._update_interference(
            _report(('a', 'b', 0.0)), has_assembly=True)
        window._update_interference(None, has_assembly=False)
        assert window._interference_panel._tree.topLevelItemCount() == 0
        assert window._interference_panel._header.text() == 'Interference'

    def test_an_assembly_report_fills_it(self, window):
        window._update_interference(
            _report(('bracket_1', 'plate_1', 0.0)), has_assembly=True)
        assert window._interference_panel._tree.topLevelItemCount() == 1
        text = window._interference_panel._tree.topLevelItem(0).text(0)
        assert 'bracket_1' in text and 'plate_1' in text

    def test_a_clear_assembly_stays_listed_as_clear(self, window):
        window._update_interference(_report(), has_assembly=True)
        assert window._interference_panel._tree.topLevelItemCount() == 0
        assert 'no volume overlap' in window._interference_panel._header.text()

    def test_toggling_it_is_remembered(self, window):
        window._interference_action.setChecked(True)
        assert str(window._settings().value('interferenceVisible')).lower() \
            in ('true', '1')
        window._interference_action.setChecked(False)
        assert str(window._settings().value('interferenceVisible')).lower() \
            in ('false', '0')

    def test_the_dock_survives_a_window_without_the_panel(self, window):
        panel = window._interference_panel
        try:
            del window._interference_panel
            window._update_interference(_report(), has_assembly=True)
            window._update_interference(None, has_assembly=False)
        finally:
            window._interference_panel = panel


class TestTheStatusBar:

    def test_a_finding_reaches_the_status_bar(self, window):
        window._announce_interference(
            _report(('bracket_1', 'plate_1', 0.0)))
        assert 'bracket_1' in window._statusbar._msg_label.text()
        assert 'plate_1' in window._statusbar._msg_label.text()

    def test_a_clear_report_does_not_blank_the_status_bar(self, window):
        window._statusbar.show_message('Assembly solved  ✓')
        window._announce_interference(_report())
        assert window._statusbar._msg_label.text() == 'Assembly solved  ✓'

    def test_unavailable_reaches_the_status_bar(self, window):
        window._announce_interference(ClashReport(
            unavailable='pythonocc-core is required for assembly clash.'))
        assert 'pythonocc' in window._statusbar._msg_label.text().lower()


class TestAPairClick:

    def test_it_selects_both_instances(self, window):
        window._on_clash_pair_selected('left', 'right')
        assert list(window.instance_selection) == ['left', 'right']
        assert 'left' in window._statusbar._msg_label.text()
        assert 'right' in window._statusbar._msg_label.text()


class TestWhenItMustNot:

    def test_the_status_line_is_only_on_the_success_arm(self, window):
        """A failed run's errors are what the user has to fix first.

        The run records ``announce=bool(result.success)``. The status
        line is spoken only when that delivery finishes, and only for
        a full pass — a partial stream does not replace the solve line.
        """
        import inspect

        run = inspect.getsource(KenformaMainWindow._run)
        assert 'announce=bool(result.success)' in run
        assert '_announce_interference(' not in run
        report = inspect.getsource(KenformaMainWindow._on_interference_report)
        assert 'if delivery.announce and not delivery.partial:' in report
        assert '_announce_interference(delivery.report)' in report

    def test_the_query_is_the_pool(self, window):
        """The GUI path does not call ``report_clashes``. The pool does."""
        source = __import__('inspect').getsource(KenformaMainWindow._run)
        assert 'report_clashes(' not in source
        assert '_schedule_interference' in source
        assert 'clash_report=None' in source
        assert 'announce=bool(result.success)' in source


class TestAssemblyTreeMarks:

    def test_a_handed_report_marks_the_instance_rows(self, qapp):
        """The assembly tree only paints a clash mark when the window
        handed a report. It does not call ``Assembly.clashes()``
        itself — existing load_assembly callers stay the tree they
        were."""
        from pathlib import Path

        import numpy as np

        from kenforma.ui.assembly_view import AssemblyView

        def fake_inst(name):
            return SimpleNamespace(
                name=name,
                source_path=Path(f'{name}.kenforma'),
                part=SimpleNamespace(n_features=0, features=[]),
                transform=np.eye(4),
                transparency=1.0,
            )

        asm = SimpleNamespace(
            name='marks',
            n_instances=2,
            n_mates=0,
            classification='UNCONTROLLED',
            instances=[fake_inst('left'), fake_inst('right')],
            mates=[],
        )

        view = AssemblyView()
        try:
            view.load_assembly(asm)
            assert view._tree.topLevelItem(0).text(0) == 'left'
            view.load_assembly(asm, clash_report=_report(('left', 'right', 0.0)))
            assert '✕ clash' in view._tree.topLevelItem(0).text(0)
            assert '✕ clash' in view._tree.topLevelItem(1).text(0)
            assert '1 clash' in view._header.text()
        finally:
            view.deleteLater()
