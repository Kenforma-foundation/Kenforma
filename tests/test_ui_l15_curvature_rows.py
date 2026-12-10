"""
tests/test_ui_l15_curvature_rows.py
==================================
Batch L15 #4: Gaussian Curvature Analysis palette row, shorter
grey-row reasons, refusal and elide pins. Read-only: the commands
do not write the file.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from kenforma.analysis.curvature import (
    KIND_GAUSSIAN,
    KIND_LABEL_GAUSSIAN,
    KIND_LABEL_MEAN,
    KIND_MEAN,
    CurvatureFace,
    CurvatureReport,
)
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    filter_commands,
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
    GAUSSIAN_KEYWORDS,
    KEY_CURVATURE_ANALYSIS,
    KEY_GAUSSIAN_CURVATURE,
    NEED_HOST,
    NEED_PART,
    TITLE_CURVATURE_ANALYSIS,
    TITLE_GAUSSIAN_CURVATURE,
    bind_curvature_analysis,
    bind_gaussian_curvature_analysis,
    curvature_command_enabled,
    curvature_disabled_reason,
)
from kenforma.ui.theme import current_theme, set_current_theme
from kenforma.units import UnitSystem, mm
from ._qt import require_editor_qt, shots_dir

require_editor_qt()

from PyQt6.QtCore import Qt                                      # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics, QPalette            # noqa: E402
from PyQt6.QtTest import QTest                                   # noqa: E402
from PyQt6.QtWidgets import (                                    # noqa: E402
    QApplication,
    QTreeWidget,
    QTreeWidgetItemIterator,
)

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from ._ui_window import closing, without_gl                  # noqa: E402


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
    return CurvatureReport(
        kind=kind,
        faces=(CurvatureFace(name='Boss.top', min=0.0, max=100.0),),
    )


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'curvature_rows.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    yield built
    closing(built)


def _discovered():
    _clear_product_command_cache()
    found = discover_product_commands(force=True)
    return found


def _row_for(found, key: str):
    rows = [cmd for cmd in found if cmd.spec.key == key]
    assert len(rows) == 1, key
    return rows[0]


def _pump(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(
        f'no row {key!r} in {[row.spec.key for row in pal._visible]}')


def _apply_list_font(pal, qapp, *, css: str, pixel=None, point=None,
                     stretch=None):
    previous_sheet = pal.styleSheet()
    previous_font = QFont(pal._list.font())
    font = QFont(pal._list.font())
    if pixel is not None:
        font.setPixelSize(pixel)
    if point is not None:
        font.setPointSize(point)
    if stretch is not None:
        font.setStretch(stretch)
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


def _snapshot_app(app):
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme() is theme


def _restore_app(app, sheet, palette, theme) -> None:
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.processEvents()


def _elide_cut(shown: str) -> str:
    if shown.endswith('…'):
        return shown[:-1]
    if shown.endswith('...'):
        return shown[:-3]
    raise AssertionError(f'shown text is not elided: {shown!r}')


def _assert_full_or_elided_fill(item, pal, *, title: str, reason: str,
                                expect_full: bool | None = None):
    shown = item.text()
    metrics = QFontMetrics(pal._list.font())
    available = max(0, pal._list.viewport().width() - 20)
    full = f'{title}    {reason}'
    full_width = metrics.horizontalAdvance(full)
    shown_width = metrics.horizontalAdvance(shown)
    elided = shown.endswith('…') or shown.endswith('...')
    assert item.toolTip() == reason
    if expect_full is True or (expect_full is None and full_width <= available):
        assert shown == full
        assert not elided
        assert full_width <= available
        assert shown_width <= available
    else:
        assert elided
        assert shown != full
        cut = _elide_cut(shown)
        assert full.startswith(cut), (shown, full)
        mm_width = metrics.horizontalAdvance('MM')
        assert shown_width >= available - mm_width, (
            shown, shown_width, available, mm_width)
    bar = pal._list.horizontalScrollBar()
    assert bar is not None
    assert not bar.isVisible()
    return shown, full, available


def _refusal_host(*, assembly=False, part=False):
    messages = []
    host = SimpleNamespace(
        _statusbar=SimpleNamespace(show_error=messages.append),
        _mate_result=(
            SimpleNamespace(assembly=object()) if assembly else None),
        _last_part=(object() if part else None),
        _draft_analysis_panel=object(),
        _draft_analysis_action=object(),
    )
    return host, messages


class TestLiterals:
    def test_spec_constants(self):
        assert KEY_CURVATURE_ANALYSIS == 'curvature_analysis'
        assert TITLE_CURVATURE_ANALYSIS == 'Curvature Analysis'
        assert KEY_GAUSSIAN_CURVATURE == 'gaussian_curvature_analysis'
        assert TITLE_GAUSSIAN_CURVATURE == 'Gaussian Curvature Analysis'
        assert CURVATURE_GROUP == 'View'
        assert CURVATURE_CONTEXTS == frozenset(('part',))
        assert CURVATURE_KEYWORDS == (
            'curvature', 'mean curvature', 'surface curvature',
            'analysis',
        )
        assert GAUSSIAN_KEYWORDS == (
            'gaussian', 'gaussian curvature', '|k|')
        assert NEED_HOST == 'This window cannot show curvature analysis.'
        assert ASSEMBLY_REFUSAL == 'Open a part document first.'
        assert NEED_PART == 'Run the part first.'
        assert KIND_LABEL_GAUSSIAN == '|K| Gaussian'
        assert KIND_LABEL_MEAN == '|H| mean'
        assert KIND_GAUSSIAN == 'gaussian'
        assert KIND_MEAN == 'mean'


class TestDiscovery:
    def test_both_rows_lazy_ranks_and_keywords(self):
        found = _discovered()
        keys = [row.spec.key for row in found]
        assert keys.count('curvature_analysis') == 1
        assert keys.count('gaussian_curvature_analysis') == 1
        mean_row = _row_for(found, 'curvature_analysis')
        gauss_row = _row_for(found, 'gaussian_curvature_analysis')
        assert mean_row.rank == 10
        assert gauss_row.rank == 20
        assert mean_row.spec.title == 'Curvature Analysis'
        assert gauss_row.spec.title == 'Gaussian Curvature Analysis'
        assert mean_row.spec.group == 'View'
        assert gauss_row.spec.group == 'View'
        assert mean_row.spec.contexts == frozenset({'part'})
        assert gauss_row.spec.contexts == frozenset({'part'})
        assert mean_row.spec.keywords == (
            'curvature', 'mean curvature', 'surface curvature',
            'analysis',
        )
        assert gauss_row.spec.keywords == (
            'gaussian', 'gaussian curvature', '|k|')
        assert mean_row.spec.enabled is curvature_command_enabled
        assert gauss_row.spec.enabled is curvature_command_enabled
        assert mean_row.disabled_reason is curvature_disabled_reason
        assert gauss_row.disabled_reason is curvature_disabled_reason
        assert mean_row.bind is bind_curvature_analysis
        assert gauss_row.bind is bind_gaussian_curvature_analysis

    def test_filter_commands_gaussian_and_curvature(self):
        found = _discovered()
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        gaussian_keys = [
            cmd.key for cmd in filter_commands('gaussian', specs)]
        curvature_keys = [
            cmd.key for cmd in filter_commands('curvature', specs)]
        mean_keys = [cmd.key for cmd in filter_commands('mean', specs)]
        assert gaussian_keys == ['gaussian_curvature_analysis']
        assert curvature_keys == [
            'curvature_analysis', 'gaussian_curvature_analysis']
        assert mean_keys[0] == 'curvature_analysis'
        assert 'gaussian_curvature_analysis' not in mean_keys


class TestRefusal:
    def test_no_part_and_assembly_show_error(self):
        host, messages = _refusal_host()
        bind_curvature_analysis(host)()
        assert messages == ['Run the part first.']
        messages.clear()
        bind_gaussian_curvature_analysis(host)()
        assert messages == ['Run the part first.']
        assembly, assembled = _refusal_host(assembly=True, part=True)
        bind_curvature_analysis(assembly)()
        assert assembled == ['Open a part document first.']
        assembled.clear()
        bind_gaussian_curvature_analysis(assembly)()
        assert assembled == ['Open a part document first.']


class TestRealWindow:
    def test_gaussian_row_from_closed_panel_sets_kind(self, window):
        part = _box()
        window._last_part = part
        assert window._draft_analysis_action.isChecked() is False
        fake = _fake_report(KIND_GAUSSIAN)
        source_before = window._editor.text()
        dirty_before = window._dirty
        settings = window._settings()
        settings.sync()
        keys_before = list(settings.allKeys())
        with patch(
                'kenforma.analysis.analyze_curvature', return_value=fake,
        ) as mocked:
            bind_gaussian_curvature_analysis(window)()
        panel = window._draft_analysis_panel
        assert window._draft_analysis_action.isChecked() is True
        assert not window._draft_analysis_dock.isHidden()
        assert panel.mode == 'curvature'
        assert panel.curvature_kind == 'gaussian'
        assert panel._kind_combo.currentText() == '|K| Gaussian'
        assert mocked.call_count == 1
        mocked.assert_called_with(part, kind='gaussian')
        assert mocked.call_args.kwargs['kind'] == 'gaussian'
        assert window._editor.text() == source_before
        assert window._dirty is dirty_before
        settings = window._settings()
        settings.sync()
        assert list(settings.allKeys()) == keys_before

    def test_curvature_row_sets_mean_kind_after_gaussian(self, window):
        part = _box()
        window._last_part = part
        fake_g = _fake_report(KIND_GAUSSIAN)
        fake_m = _fake_report(KIND_MEAN)
        with patch(
                'kenforma.analysis.analyze_curvature',
                side_effect=[fake_g, fake_m],
        ) as mocked:
            bind_gaussian_curvature_analysis(window)()
            panel = window._draft_analysis_panel
            assert panel.curvature_kind == 'gaussian'
            bind_curvature_analysis(window)()
        assert panel.mode == 'curvature'
        assert panel.curvature_kind == 'mean'
        assert panel._kind_combo.currentText() == '|H| mean'
        assert mocked.call_count == 2
        mocked.assert_called_with(part, kind='mean')


class TestRealPaletteElide:
    @pytest.mark.xdist_group('app_chrome')
    @pytest.mark.parametrize('css,pixel,point', (
        ('12px', 12, None),
        ('14pt', None, 14),
    ))
    def test_no_part_rows_at_520px(
            self, window, qapp, tmp_path, css, pixel, point):
        _clear_product_command_cache()
        app = qapp
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        sheet, palette, theme = _snapshot_app(app)
        pal = None
        try:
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
                cases = (
                    ('curvature', 'curvature_analysis',
                     TITLE_CURVATURE_ANALYSIS,
                     'Curvature Analysis    Run the part first.'),
                    ('gaussian', 'gaussian_curvature_analysis',
                     TITLE_GAUSSIAN_CURVATURE,
                     'Gaussian Curvature Analysis    Run the part first.'),
                )
                for query, key, title, full_pin in cases:
                    pal._query.setText(query)
                    _pump(qapp)
                    item, row = _row_item(pal, key)
                    assert row.spec.title == title
                    assert full_pin == f'{title}    {NEED_PART}'
                    expect_full = True if css == '12px' else None
                    shown, full, available = _assert_full_or_elided_fill(
                        item, pal, title=title, reason=NEED_PART,
                        expect_full=expect_full)
                    if css == '12px':
                        assert shown == full_pin
                        assert '…' not in shown
                        metrics = QFontMetrics(pal._list.font())
                        assert metrics.horizontalAdvance(full) <= available
                    shot = (
                        Path(shots_dir(tmp_path))
                        / f'l15-palette-520-{css}-{key}.png')
                    pal.grab().save(str(shot))
            finally:
                _restore_list_font(pal, qapp, *previous)
            _assert_app_unchanged(app, sheet, palette, theme)
        finally:
            _assert_app_unchanged(app, sheet, palette, theme)
            if pal is not None:
                pal.hide()
            _restore_app(app, sheet, palette, theme)

    @pytest.mark.xdist_group('app_chrome')
    def test_assembly_rows_at_520px_12px(self, window, qapp, tmp_path):
        _clear_product_command_cache()
        app = qapp
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        sheet, palette, theme = _snapshot_app(app)
        pal = None
        try:
            window._mate_result = SimpleNamespace(assembly=object())
            window._last_part = object()
            window.resize(1200, 800)
            window.show()
            _pump(qapp)
            window._open_command_palette()
            _pump(qapp)
            pal = window._command_palette
            pal.resize(520, pal.height())
            _pump(qapp)
            previous = _apply_list_font(
                pal, qapp, css='12px', pixel=12, stretch=116)
            try:
                pal._query.setText('curvature')
                _pump(qapp)
                for key, title in (
                        ('curvature_analysis', TITLE_CURVATURE_ANALYSIS),
                        ('gaussian_curvature_analysis',
                         TITLE_GAUSSIAN_CURVATURE),
                ):
                    item, row = _row_item(pal, key)
                    assert row.spec.title == title
                    _assert_full_or_elided_fill(
                        item, pal, title=title, reason=ASSEMBLY_REFUSAL)
                    assert item.toolTip() == 'Open a part document first.'
                shot = (
                    Path(shots_dir(tmp_path))
                    / 'l15-palette-520-12px-assembly-stretch116.png')
                pal.grab().save(str(shot))
            finally:
                _restore_list_font(pal, qapp, *previous)
            _assert_app_unchanged(app, sheet, palette, theme)
        finally:
            _assert_app_unchanged(app, sheet, palette, theme)
            if pal is not None:
                pal.hide()
            _restore_app(app, sheet, palette, theme)


PROBE_SRC = """from kenforma import *
part = Part(name='probe3933', units=UnitSystem('mm', 'degree'))

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

part.extrude(outline, depth=10 * mm, name='Boss')
"""


def _tree(window):
    out = []
    for tree in window.findChildren(QTreeWidget):
        it = QTreeWidgetItemIterator(tree)
        while it.value():
            out.append(it.value().text(0))
            it += 1
    return out


def _snap(window):
    part = window._last_part
    return (
        window._editor.text(),
        window._dirty,
        window.windowTitle(),
        _tree(window),
        [feature.name for feature in part.features],
        part.rollback_index,
        id(part),
    )


def _load_part_runner(window):
    """KenformaRunner + unstubbed load_part (H-1)."""
    result = KenformaRunner().run_source(PROBE_SRC)
    assert result.success, result.errors
    window._editor.setText(PROBE_SRC)
    window._last_part = result.part
    try:
        window._viewport.load_part(result.part)
    except Exception as exc:  # pragma: no cover
        print('load_part failed', type(exc).__name__, exc)
    window._dirty = False
    window._update_title()
    _pump(QApplication.instance())
    return result.part


def _open_palette(window, query, qapp):
    pal = window._command_palette
    if pal is not None and pal.isVisible():
        pal.hide()
        _pump(qapp)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    assert pal.isVisible()
    pal._query.clear()
    _pump(qapp)
    QTest.keyClicks(pal._query, query)
    _pump(qapp)
    return pal


def _patch_analyze(fake=None):
    """Mock analyze_curvature when OCC is not importable (venv)."""
    from contextlib import nullcontext
    try:
        from OCC.Core.TopoDS import TopoDS_Shape  # noqa: F401
        return nullcontext(), False
    except ImportError:
        report = fake or _fake_report(KIND_GAUSSIAN)
        return patch(
            'kenforma.analysis.analyze_curvature', return_value=report,
        ), True


class TestRealPaletteEnter:
    def test_real_palette_enter_gaussian_sets_kind(self, window, qapp):
        _clear_product_command_cache()
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        _load_part_runner(window)
        before = _snap(window)
        assert window._draft_analysis_action.isChecked() is False
        assert window._draft_analysis_panel.mode == 'draft'
        assert window._draft_analysis_panel.curvature_kind == KIND_MEAN
        pal = _open_palette(window, 'gaussian', qapp)
        assert pal.visible_titles() == [TITLE_GAUSSIAN_CURVATURE]
        ctx, mocked = _patch_analyze()
        with ctx:
            QTest.keyClick(pal._query, Qt.Key.Key_Return)
            _pump(qapp, 10)
        panel = window._draft_analysis_panel
        assert not pal.isVisible()
        assert pal.refusal_text() == ''
        assert window._draft_analysis_action.isChecked() is True
        assert window._draft_analysis_dock.isVisible()
        assert panel.mode == 'curvature'
        assert panel._mode_combo.currentText() == 'Curvature'
        assert panel.curvature_kind == 'gaussian'
        assert panel._kind_combo.currentText() == '|K| Gaussian'
        assert window._viewport.curvature_overlay is not None
        assert window._viewport.draft_overlay is None
        if not mocked:
            assert window._viewport.curvature_overlay.kind == KIND_GAUSSIAN
        assert _snap(window) == before

    def test_real_palette_enter_mean_after_gaussian_sets_mean(
            self, window, qapp):
        _clear_product_command_cache()
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        _load_part_runner(window)
        pal = _open_palette(window, 'gaussian', qapp)
        assert pal.visible_titles() == [TITLE_GAUSSIAN_CURVATURE]
        fake_g = _fake_report(KIND_GAUSSIAN)
        fake_m = _fake_report(KIND_MEAN)

        def _by_kind(_part, kind='mean'):
            return fake_g if kind == 'gaussian' else fake_m

        with patch(
                'kenforma.analysis.analyze_curvature', side_effect=_by_kind,
        ):
            QTest.keyClick(pal._query, Qt.Key.Key_Return)
            _pump(qapp, 10)
            panel = window._draft_analysis_panel
            assert panel.curvature_kind == 'gaussian'
            assert panel._kind_combo.currentText() == '|K| Gaussian'
            pal = _open_palette(window, 'mean', qapp)
            assert pal.visible_titles()[0] == TITLE_CURVATURE_ANALYSIS
            QTest.keyClick(pal._query, Qt.Key.Key_Return)
            _pump(qapp, 10)
        assert panel.mode == 'curvature'
        assert panel.curvature_kind == 'mean'
        assert panel._kind_combo.currentText() == '|H| mean'


class TestImportHygiene:
    def test_gaussian_bind_does_not_import_panel_or_qtwidgets(self):
        script = (
            'from types import SimpleNamespace\n'
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_38_curvature_analysis\n'
            'from kenforma.ui.product_curvature_analysis import (\n'
            '    bind_gaussian_curvature_analysis)\n'
            'bind_gaussian_curvature_analysis(SimpleNamespace())\n'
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
