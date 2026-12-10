"""
tests/test_ui_configuration_wiring.py
=====================================
The Configuration dock, wired to a window. Display tier.

``tests/test_ui_configuration_panel.py`` covers the widget.
``tests/test_configuration_emit.py`` covers the source write.
This file checks the View menu raise-if-not-front / hide-if-front,
the default-hidden dock, and that a failed run greys the last good list.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QCoreApplication, QSettings       # noqa: E402
from PyQt6.QtTest import QTest                             # noqa: E402
from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.part import Material, Part                   # noqa: E402
from kenforma.part.configuration import (                  # noqa: E402
    DEFAULT_CONFIGURATION_NAME,
)
from kenforma.ui.configuration_panel import (              # noqa: E402
    LAST_GOOD_NOTE,
    WRITE_REFUSED,
)
from kenforma.ui.sketch_emit import SourceEdit              # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
import kenforma.ui.settings as settings_mod                # noqa: E402
from kenforma.units import UnitSystem, degree, mm          # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def isolated_settings(tmp_path, monkeypatch, qapp):
    """Per-test QSettings so xdist workers do not share dock visibility.

    Hardware full on kf-runner-gpu-1 failed the raise/hide asserts
    when a leftover ``configurationsVisible`` / ``namedFacesVisible``
    from another test on the same worker restored the wrong tab.
    """
    org = f'KenformaTest-{tmp_path.name}'
    app_name = f'config-dock-{tmp_path.name}'
    settings_file = tmp_path / 'kenforma.ini'
    previous_org = QCoreApplication.organizationName()
    previous_app = QCoreApplication.applicationName()
    QCoreApplication.setOrganizationName(org)
    QCoreApplication.setApplicationName(app_name)
    monkeypatch.setattr(settings_mod, 'ORGANISATION', org)
    monkeypatch.setattr(settings_mod, 'APPLICATION', app_name)

    def _store():
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    store = _store()
    store.setValue('configurationsVisible', False)
    store.setValue('namedFacesVisible', True)
    store.sync()
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: _store())
    monkeypatch.setattr(settings_mod, 'app_settings', lambda *a, **k: _store())
    try:
        yield store
    finally:
        QCoreApplication.setOrganizationName(previous_org)
        QCoreApplication.setApplicationName(previous_app)


@pytest.fixture
def window(qapp, isolated_settings):
    with without_gl():
        w = KenformaMainWindow()
    yield w
    closing(w)


def _settle(window) -> None:
    window.show()
    window.raise_()
    QApplication.processEvents()


def _wait_until(predicate, timeout_ms: int = 2000) -> None:
    elapsed = 0
    step = 50
    while elapsed <= timeout_ms:
        QApplication.processEvents()
        if predicate():
            return
        QTest.qWait(step)
        elapsed += step
    assert predicate()


def _cube():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='config_block',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    part.add_configuration('Thin')
    return part


def _result(*, success=True, part=None, assembly=None):
    return SimpleNamespace(
        success=success, part=part, assembly=assembly, drawing=None,
    )


class TestTheDock:

    def test_hidden_by_default_view_menu_shows_and_raises(self, window):
        window._settings().setValue('configurationsVisible', False)
        window._configuration_dock.hide()
        window._configuration_action.setChecked(False)
        _settle(window)
        assert window._configuration_dock.isHidden()
        window._show_configurations_dock()
        _settle(window)
        assert not window._configuration_dock.isHidden()
        assert window._configuration_action.isChecked()
        window._named_face_dock.show()
        window._named_face_dock.raise_()
        QApplication.processEvents()
        window._show_configurations_dock(True)
        _settle(window)
        _wait_until(lambda: window._configuration_tab_is_front() is True)
        assert not window._configuration_dock.isHidden()
        assert window._configuration_action.isChecked()
        window._show_configurations_dock(False)
        QApplication.processEvents()
        assert window._configuration_dock.isHidden()
        assert not window._configuration_action.isChecked()

    def test_view_raises_when_not_front_hides_when_front(self, window):
        """MED C: View ▸ Configurations raises if not front; hides only if front."""
        window._settings().setValue('configurationsVisible', False)
        window._configuration_dock.hide()
        window._configuration_action.setChecked(False)
        _settle(window)
        window._show_configurations_dock()
        _settle(window)
        assert not window._configuration_dock.isHidden()
        window._named_face_dock.show()
        window._named_face_dock.raise_()
        QApplication.processEvents()
        _wait_until(lambda: window._configuration_tab_is_front() is False)
        assert window._configuration_tab_is_front() is False
        # Checkable action is still checked → triggered(False), but
        # the dock is not front, so raise rather than hide.
        window._show_configurations_dock(False)
        QApplication.processEvents()
        _wait_until(lambda: window._configuration_tab_is_front() is True)
        assert not window._configuration_dock.isHidden()
        assert window._configuration_tab_is_front() is True
        assert window._configuration_action.isChecked()
        window._show_configurations_dock(False)
        QApplication.processEvents()
        assert window._configuration_dock.isHidden()
        assert not window._configuration_action.isChecked()

    def test_failed_run_keeps_last_good_greyed(self, window):
        part = _cube()
        window._update_configurations(_result(part=part))
        assert window._configuration_panel.row_names() == (
            DEFAULT_CONFIGURATION_NAME, 'Thin')
        window._update_configurations(_result(success=False, part=part))
        assert window._configuration_panel.row_names() == (
            DEFAULT_CONFIGURATION_NAME, 'Thin')
        assert LAST_GOOD_NOTE in window._configuration_panel._header.text()
        assert window._configuration_panel._add_btn.isEnabled() is False

    def test_action_is_not_toggle_view(self, window):
        dock = window._configuration_dock
        assert window._configuration_action is not dock.toggleViewAction()

    def test_replace_refuse_shows_caption(self, window):
        panel = window._configuration_panel
        source = (
            "from kenforma.color import ColorRegistry\n"
            "from kenforma.part import Material, Part\n"
            "from kenforma.units import UnitSystem, mm\n"
            "part = Part(\n"
            "    name='block',\n"
            "    units=UnitSystem('mm', 'degree'),\n"
            "    material=Material.aluminum(),\n"
            "    registry=ColorRegistry(),\n"
            ")\n"
        )
        window._editor.setText(source)

        def refuse(after, *, label):
            window._last_source_replace_error = 'span moved'
            return False

        window._replace_feature_source = refuse
        edit = SourceEdit(
            text=source + "part.set_active_configuration('Default')\n",
            call_line=9,
            summary='Configuration: Default.',
        )
        assert window._apply_configuration_source(edit) is False
        assert panel._caption.text() == 'span moved'
        assert not panel._caption.isHidden()
        assert WRITE_REFUSED
