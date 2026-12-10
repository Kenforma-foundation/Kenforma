"""
tests/test_curvature_analysis_ui.py
===================================
View ▸ Draft Analysis curvature mode: offscreen toggle, kind combo,
and legend. Existing draft panel tests stay in
``tests/test_draft_analysis_ui.py``.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from kenforma.analysis.curvature import (
    KIND_GAUSSIAN,
    KIND_MEAN,
    CurvatureFace,
    CurvatureReport,
)
from kenforma.analysis.draft import (
    KIND_POSITIVE,
    DraftReport,
)
from kenforma.part import Material, Part
from kenforma.ui.draft_analysis_panel import (
    CAPTION_COLOR,
    CURVATURE_HEADER_IDLE,
    CURVATURE_HEADER_N_FACES,
    CURVATURE_HEADER_ONE_FACE,
    KIND_LABEL_GAUSSIAN,
    KIND_LABEL_MAX,
    KIND_LABEL_MEAN,
    KIND_LABEL_MIN,
    LEGEND_SURFACE,
    MODE_CURVATURE,
    MODE_DRAFT,
    MODE_LABEL_CURVATURE,
    MODE_LABEL_DRAFT,
    curvature_legend_text,
    header_text,
)
from kenforma.ui.theme import contrast_ratio
from kenforma.units import UnitSystem, mm

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                   # noqa: E402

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
    closing(built, destroy=True)


class TestCurvatureMode:
    def test_switching_to_curvature_calls_analyze_and_shows_legend(
            self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        assert isinstance(window._viewport.draft_overlay, DraftReport)
        panel = window._draft_analysis_panel
        assert panel.mode == MODE_DRAFT
        fake = _fake_report(KIND_MEAN)
        with patch(
                'kenforma.analysis.analyze_curvature', return_value=fake,
        ) as mocked:
            panel.set_mode(MODE_CURVATURE)
            mocked.assert_called_with(part, kind=KIND_MEAN)
        assert panel.mode == MODE_CURVATURE
        assert panel._mode_combo.currentText() == 'Curvature'
        assert panel.report is fake
        shown = panel._curvature_values.text()
        assert shown == '|H| mean\nmin  0  1/mm\nmax  0.1  1/mm'
        assert curvature_legend_text(fake) == shown
        assert panel._header.text() == 'Curvature analysis  ·  1 face'
        assert not panel._curvature_legend.isHidden()
        assert panel._draft_legend.isHidden()
        assert window._viewport.curvature_overlay is fake
        assert window._viewport.draft_overlay is None

    def test_kind_combo_reruns_with_the_chosen_kind(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        panel = window._draft_analysis_panel
        labels = [
            panel._kind_combo.itemText(i)
            for i in range(panel._kind_combo.count())
        ]
        assert labels == ['|H| mean', '|K| Gaussian', '|κ| max', '|κ| min']
        fake_mean = _fake_report(KIND_MEAN)
        fake_gauss = _fake_report(KIND_GAUSSIAN)
        with patch(
                'kenforma.analysis.analyze_curvature',
                side_effect=[fake_mean, fake_gauss],
        ) as mocked:
            panel.set_mode(MODE_CURVATURE)
            panel.set_curvature_kind(KIND_GAUSSIAN)
            assert mocked.call_args_list[0].kwargs['kind'] == KIND_MEAN
            assert mocked.call_args_list[-1].kwargs['kind'] == KIND_GAUSSIAN
        assert panel.curvature_kind == KIND_GAUSSIAN
        assert panel._curvature_values.text() == (
            '|K| Gaussian\nmin  0  1/mm²\nmax  0.0001  1/mm²')
        assert window._viewport.curvature_overlay is fake_gauss

    def test_switching_back_to_draft_restores_draft_behaviour(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        panel = window._draft_analysis_panel
        fake = _fake_report()
        with patch(
                'kenforma.analysis.analyze_curvature', return_value=fake):
            panel.set_mode(MODE_CURVATURE)
            assert window._viewport.draft_overlay is None
            panel.set_mode(MODE_DRAFT)
        assert panel.mode == MODE_DRAFT
        assert panel._mode_combo.currentText() == 'Draft'
        assert isinstance(window._viewport.draft_overlay, DraftReport)
        assert window._viewport.curvature_overlay is None
        assert window._viewport.draft_overlay.kind_of('Boss.top') == (
            KIND_POSITIVE)
        assert panel.legend_counts()[KIND_POSITIVE] == 1
        assert not panel._draft_legend.isHidden()
        assert panel._curvature_legend.isHidden()
        assert panel._header.text() == 'Draft analysis  ·  6 faces'


class TestDecision5Strings:
    """Exact literals. The assert quotes the sentence, not the name."""

    def test_the_mode_labels(self):
        assert MODE_LABEL_DRAFT == 'Draft'
        assert MODE_LABEL_CURVATURE == 'Curvature'

    def test_the_kind_labels_say_magnitude(self):
        assert KIND_LABEL_MEAN == '|H| mean'
        assert KIND_LABEL_GAUSSIAN == '|K| Gaussian'
        assert KIND_LABEL_MAX == '|κ| max'
        assert KIND_LABEL_MIN == '|κ| min'

    def test_the_header_variants(self):
        assert CURVATURE_HEADER_IDLE == 'Curvature analysis'
        assert CURVATURE_HEADER_ONE_FACE == 'Curvature analysis  ·  1 face'
        assert CURVATURE_HEADER_N_FACES.format(n=6) == (
            'Curvature analysis  ·  6 faces')
        empty = CurvatureReport(kind=KIND_MEAN, faces=())
        assert header_text(empty) == 'Curvature analysis'
        one = CurvatureReport(
            kind=KIND_MEAN,
            faces=(CurvatureFace(name='Boss.top', min=0.0, max=0.0),),
        )
        assert header_text(one) == 'Curvature analysis  ·  1 face'
        six = CurvatureReport(
            kind=KIND_MEAN,
            faces=tuple(
                CurvatureFace(name=f'Face_{i}', min=0.0, max=0.0)
                for i in range(6)
            ),
        )
        assert header_text(six) == 'Curvature analysis  ·  6 faces'

    def test_the_legend_text(self):
        assert curvature_legend_text(None) == (
            '|H| mean\nmin  —  1/mm\nmax  —  1/mm')
        mean = CurvatureReport(
            kind=KIND_MEAN,
            faces=(CurvatureFace(name='Boss.top', min=0.0, max=100.0),),
        )
        assert curvature_legend_text(mean) == (
            '|H| mean\nmin  0  1/mm\nmax  0.1  1/mm')
        gauss = CurvatureReport(
            kind=KIND_GAUSSIAN,
            faces=(CurvatureFace(name='Ball.face', min=1.0e4, max=1.0e4),),
        )
        assert curvature_legend_text(gauss) == (
            '|K| Gaussian\nmin  0.01  1/mm²\nmax  0.01  1/mm²')
        kmax = CurvatureReport(kind='max', faces=())
        kmin = CurvatureReport(kind='min', faces=())
        assert curvature_legend_text(kmax) == (
            '|κ| max\nmin  —  1/mm\nmax  —  1/mm')
        assert curvature_legend_text(kmin) == (
            '|κ| min\nmin  —  1/mm\nmax  —  1/mm')

    def test_the_row_captions(self, window):
        panel = window._draft_analysis_panel
        mode_row = panel._mode_combo.parentWidget().layout().itemAt(0).layout()
        assert mode_row.itemAt(0).widget().text() == 'Mode'
        assert panel._kind_lbl.text() == 'Kind'
        assert panel._mode_lbl.text() == 'Mode'
        assert CAPTION_COLOR == '#a6adc8'
        assert contrast_ratio(CAPTION_COLOR, LEGEND_SURFACE) >= 4.5
        assert CAPTION_COLOR in panel._mode_lbl.styleSheet()
        assert CAPTION_COLOR in panel._kind_lbl.styleSheet()

    def test_the_live_chrome_uses_those_sentences(self, window):
        panel = window._draft_analysis_panel
        assert panel._mode_combo.itemText(0) == 'Draft'
        assert panel._mode_combo.itemText(1) == 'Curvature'
        assert panel._kind_combo.itemText(0) == '|H| mean'
        assert panel._kind_combo.itemText(1) == '|K| Gaussian'
        assert panel._kind_combo.itemText(2) == '|κ| max'
        assert panel._kind_combo.itemText(3) == '|κ| min'
        panel.set_mode(MODE_CURVATURE, emit=False)
        assert panel._header.text() == 'Curvature analysis'
        assert panel._curvature_values.text() == (
            '|H| mean\nmin  —  1/mm\nmax  —  1/mm')
        window._last_part = _box()
        fake = _fake_report(KIND_MEAN)
        with patch(
                'kenforma.analysis.analyze_curvature', return_value=fake):
            window._draft_analysis_action.setChecked(True)
        assert panel._header.text() == 'Curvature analysis  ·  1 face'
        assert panel._curvature_values.text() == (
            '|H| mean\nmin  0  1/mm\nmax  0.1  1/mm')


class TestCloseInCurvatureMode:
    def test_closing_clears_both_overlays(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        fake = _fake_report(KIND_MEAN)
        with patch(
                'kenforma.analysis.analyze_curvature', return_value=fake):
            window._draft_analysis_panel.set_mode(MODE_CURVATURE)
        assert window._viewport.curvature_overlay is fake
        assert window._viewport.draft_overlay is None
        window._draft_analysis_action.setChecked(False)
        assert window._viewport.draft_overlay is None
        assert window._viewport.curvature_overlay is None
        assert window._viewport._compiler.draft_overlay is None
        assert window._viewport._compiler.curvature_overlay is None
        assert window._draft_analysis_panel.report is None
