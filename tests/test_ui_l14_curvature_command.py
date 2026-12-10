"""
tests/test_ui_l14_curvature_command.py
=====================================
Batch L14 #1: Ctrl+K Curvature Analysis opens View ▸ Draft Analysis
in Curvature mode. Literals, grey rows, real-window fire, import
hygiene. Read-only: the command does not write the file.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from kenforma.analysis.curvature import (
    KIND_MEAN,
    CurvatureFace,
    CurvatureReport,
)
from kenforma.part import Material, Part
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    filter_commands,
    spec_should_grey,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_curvature_analysis import (
    ASSEMBLY_REFUSAL,
    CURVATURE_CONTEXTS,
    CURVATURE_GROUP,
    CURVATURE_KEYWORDS,
    KEY_CURVATURE_ANALYSIS,
    NEED_HOST,
    NEED_PART,
    TITLE_CURVATURE_ANALYSIS,
    bind_curvature_analysis,
    curvature_command_enabled,
    curvature_disabled_reason,
)
from kenforma.ui.product_freeze import (
    NEED_PART as FREEZE_NEED_PART,
    TITLE_FREEZE_FEATURES,
)
from kenforma.units import UnitSystem, mm
from ._qt import require_editor_qt, shots_dir

require_editor_qt()

from PyQt6.QtCore import Qt                                    # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics                    # noqa: E402
from PyQt6.QtTest import QTest                                 # noqa: E402
from PyQt6.QtWidgets import QApplication                       # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402


def _box() -> Part:
    part = Part(
        name='curvature_ui_probe',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    return part


def _fake_report(kind=KIND_MEAN) -> CurvatureReport:
    # 100 1/m = 0.1 1/mm — a value the legend should show.
    return CurvatureReport(
        kind=kind,
        faces=(CurvatureFace(name='Boss.top', min=0.0, max=100.0),),
    )


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'curvature_analysis.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    yield built
    closing(built)


def _discovered_curvature():
    _clear_product_command_cache()
    found = discover_product_commands(force=True)
    rows = [cmd for cmd in found if cmd.spec.key == 'curvature_analysis']
    assert len(rows) == 1
    return found, rows[0]


def _assert_open_in_curvature(window, part, fake, mocked):
    panel = window._draft_analysis_panel
    assert window._draft_analysis_action.isChecked() is True
    assert not window._draft_analysis_dock.isHidden()
    assert panel.mode == 'curvature'
    assert panel._mode_combo.currentText() == 'Curvature'
    assert panel._header.text() == 'Curvature analysis  ·  1 face'
    assert window._viewport.curvature_overlay is fake
    assert window._viewport.draft_overlay is None
    assert mocked.call_count == 1
    mocked.assert_called_with(part, kind='mean')


class TestLiterals:
    def test_spec_1_constants(self):
        assert KEY_CURVATURE_ANALYSIS == 'curvature_analysis'
        assert TITLE_CURVATURE_ANALYSIS == 'Curvature Analysis'
        assert CURVATURE_GROUP == 'View'
        assert CURVATURE_CONTEXTS == frozenset(('part',))
        assert CURVATURE_KEYWORDS == (
            'curvature', 'mean curvature', 'surface curvature',
            'analysis',
        )
        assert NEED_HOST == 'This window cannot show curvature analysis.'
        assert ASSEMBLY_REFUSAL == 'Open a part document first.'
        assert NEED_PART == 'Run the part first.'


class TestDiscovery:
    def test_exactly_one_curvature_analysis_row(self):
        found, cmd = _discovered_curvature()
        keys = [row.spec.key for row in found]
        assert keys.count('curvature_analysis') == 1
        assert cmd.spec.key == 'curvature_analysis'
        assert cmd.spec.title == 'Curvature Analysis'
        assert cmd.spec.group == 'View'
        assert cmd.spec.contexts == frozenset({'part'})
        assert cmd.spec.keywords == (
            'curvature', 'mean curvature', 'surface curvature',
            'analysis',
        )
        assert cmd.spec.enabled is curvature_command_enabled
        assert cmd.disabled_reason is curvature_disabled_reason
        assert cmd.bind is bind_curvature_analysis

    def test_palette_curvature_and_gaussian_return_exactly_this_row(self):
        found, _cmd = _discovered_curvature()
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        curvature_keys = [
            cmd.key for cmd in filter_commands('curvature', specs)]
        gaussian_keys = [
            cmd.key for cmd in filter_commands('gaussian', specs)]
        assert curvature_keys == [
            'curvature_analysis', 'gaussian_curvature_analysis']
        assert gaussian_keys == ['gaussian_curvature_analysis']


class TestGreyRows:
    def test_none_assembly_and_no_part(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
            _draft_analysis_panel=object(),
            _draft_analysis_action=object(),
        )
        no_part = SimpleNamespace(
            _mate_result=None,
            _last_part=None,
            _draft_analysis_panel=object(),
            _draft_analysis_action=object(),
        )
        ready = SimpleNamespace(
            _mate_result=None,
            _last_part=object(),
            _draft_analysis_panel=object(),
            _draft_analysis_action=object(),
        )
        assert curvature_disabled_reason(None) == (
            'This window cannot show curvature analysis.')
        assert curvature_disabled_reason(None) == NEED_HOST
        assert curvature_command_enabled(None) is False
        assert curvature_disabled_reason(assembly) == (
            'Open a part document first.')
        assert curvature_disabled_reason(assembly) == ASSEMBLY_REFUSAL
        assert curvature_command_enabled(assembly) is False
        assert curvature_disabled_reason(no_part) == 'Run the part first.'
        assert curvature_disabled_reason(no_part) == NEED_PART
        assert curvature_command_enabled(no_part) is False
        assert curvature_disabled_reason(ready) == ''
        assert curvature_command_enabled(ready) is True
        _found, cmd = _discovered_curvature()
        assert spec_should_grey(cmd.spec, None) is True
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, no_part) is True
        assert spec_should_grey(cmd.spec, ready) is False


class TestRealWindow:
    def test_fire_from_closed_panel_opens_curvature(self, window):
        part = _box()
        window._last_part = part
        assert window._draft_analysis_action.isChecked() is False
        fake = _fake_report(KIND_MEAN)
        source_before = window._editor.text()
        dirty_before = window._dirty
        settings = window._settings()
        settings.sync()
        keys_before = list(settings.allKeys())
        with patch(
                'kenforma.analysis.analyze_curvature', return_value=fake,
        ) as mocked:
            bind_curvature_analysis(window)()
        _assert_open_in_curvature(window, part, fake, mocked)
        assert window._editor.text() == source_before
        assert window._dirty is dirty_before
        settings = window._settings()
        settings.sync()
        assert list(settings.allKeys()) == keys_before

    def test_fire_from_open_draft_switches_to_curvature(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        assert window._draft_analysis_action.isChecked() is True
        panel = window._draft_analysis_panel
        assert panel.mode == 'draft'
        fake = _fake_report(KIND_MEAN)
        source_before = window._editor.text()
        dirty_before = window._dirty
        settings = window._settings()
        settings.sync()
        keys_before = list(settings.allKeys())
        with patch(
                'kenforma.analysis.analyze_curvature', return_value=fake,
        ) as mocked:
            bind_curvature_analysis(window)()
        _assert_open_in_curvature(window, part, fake, mocked)
        assert window._editor.text() == source_before
        assert window._dirty is dirty_before
        settings = window._settings()
        settings.sync()
        assert list(settings.allKeys()) == keys_before


def _pump(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(
        f'no row {key!r} in {[row.spec.key for row in pal._visible]}')


def _apply_list_font(pal, qapp, *, css: str, pixel=None, point=None):
    previous_sheet = pal.styleSheet()
    previous_font = QFont(pal._list.font())
    font = QFont(pal._list.font())
    if pixel is not None:
        font.setPixelSize(pixel)
    if point is not None:
        font.setPointSize(point)
    pal._list.setFont(font)
    pal.setStyleSheet(
        previous_sheet.replace('font-size: 12px;', f'font-size: {css};'))
    pal._rebuild_list()
    _pump(qapp)
    return previous_sheet, previous_font


def _restore_list_font(pal, qapp, previous_sheet, previous_font):
    pal._list.setFont(previous_font)
    pal.setStyleSheet(previous_sheet)
    pal._rebuild_list()
    _pump(qapp)


def _assert_fits_or_elides(item, pal, *, title: str, reason: str):
    shown = item.text()
    metrics = QFontMetrics(pal._list.font())
    available = max(0, pal._list.viewport().width() - 20)
    full = f'{title}    {reason}'
    full_width = metrics.horizontalAdvance(full)
    shown_width = metrics.horizontalAdvance(shown)
    elided = shown.endswith('…') or shown.endswith('...')
    assert item.toolTip() == reason
    if full_width <= available:
        assert shown == full
        assert not elided
        assert shown_width <= available
    else:
        assert elided
        assert shown != full
        cut = shown[:-1] if shown.endswith('…') else shown[:-3]
        assert full.startswith(cut), (shown, full)
        mm_width = metrics.horizontalAdvance('MM')
        assert shown_width >= available - mm_width, (
            shown, shown_width, available, mm_width)
    bar = pal._list.horizontalScrollBar()
    assert bar is not None
    assert not bar.isVisible()


class TestRealPaletteEnter:
    def test_real_palette_enter_opens_curvature_readonly(self, window, qapp):
        _clear_product_command_cache()
        part = _box()
        window._last_part = part
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        fake = _fake_report(KIND_MEAN)
        before_text = window._editor.text()
        before_dirty = window._dirty
        before_title = window.windowTitle()
        assert window._draft_analysis_action.isChecked() is False
        assert window._draft_analysis_panel.mode == 'draft'
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        assert pal.isVisible()
        QTest.keyClicks(pal._query, 'curvature')
        _pump(qapp)
        assert pal.visible_titles()[0] == 'Curvature Analysis'
        with patch(
                'kenforma.analysis.analyze_curvature', return_value=fake,
        ) as mocked:
            QTest.keyClick(pal._query, Qt.Key.Key_Return)
            _pump(qapp, 10)
        panel = window._draft_analysis_panel
        assert not pal.isVisible()
        assert pal.refusal_text() == ''
        assert window._draft_analysis_action.isChecked() is True
        assert window._draft_analysis_dock.isVisible()
        assert panel.mode == 'curvature'
        assert panel._mode_combo.currentText() == 'Curvature'
        assert panel._header.text() == 'Curvature analysis  ·  1 face'
        assert window._viewport.curvature_overlay is fake
        assert window._viewport.draft_overlay is None
        assert mocked.call_count >= 1
        mocked.assert_called_with(part, kind='mean')
        assert window._editor.text() == before_text
        assert window._dirty is before_dirty
        assert window.windowTitle() == before_title


class TestDisabledRowElide:
    @pytest.mark.xdist_group('app_chrome')
    @pytest.mark.parametrize('css,pixel,point', (
        ('12px', 12, None),
        ('14pt', None, 14),
    ))
    def test_disabled_rows_elide_at_520px(
            self, window, qapp, tmp_path, css, pixel, point):
        _clear_product_command_cache()
        window._last_part = None
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        _pump(qapp)
        previous = _apply_list_font(
            pal, qapp, css=css, pixel=pixel, point=point)
        try:
            pal._query.setText('curvature')
            _pump(qapp)
            item, row = _row_item(pal, 'curvature_analysis')
            assert row.spec.title == 'Curvature Analysis'
            _assert_fits_or_elides(
                item, pal, title=TITLE_CURVATURE_ANALYSIS, reason=NEED_PART)
            shot = Path(shots_dir(tmp_path)) / f'palette-520-{css}-curvature.png'
            pal.grab().save(str(shot))
            pal._query.setText('freeze')
            _pump(qapp)
            item, row = _row_item(pal, 'freeze_features')
            assert row.spec.title == TITLE_FREEZE_FEATURES
            _assert_fits_or_elides(
                item, pal, title=TITLE_FREEZE_FEATURES, reason=FREEZE_NEED_PART)
        finally:
            _restore_list_font(pal, qapp, *previous)
            pal.hide()


class TestImportHygiene:
    def test_bind_does_not_import_panel_or_qtwidgets(self):
        script = (
            'from types import SimpleNamespace\n'
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_38_curvature_analysis\n'
            'from kenforma.ui.product_curvature_analysis import (\n'
            '    bind_curvature_analysis)\n'
            'bind_curvature_analysis(SimpleNamespace())\n'
            'assert "kenforma.ui.draft_analysis_panel" not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'kenforma.ui.draft_analysis_panel' not in proc.stdout
        assert 'PyQt6.QtWidgets' not in proc.stdout
