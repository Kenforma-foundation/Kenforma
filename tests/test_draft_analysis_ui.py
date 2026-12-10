"""
tests/test_draft_analysis_ui.py
===============================
View ▸ Draft Analysis: offscreen toggle, legend, and face-pick pull.

``tests/test_draft_analysis.py`` classifies faces and pins the
compiler overlay. This file is the seat: checking the action arms a
``DraftReport``, unchecking restores None, the legend counts match
that report, and a picked planar face's normal becomes the pull.
Nothing is written to the part file.
"""

from __future__ import annotations

import hashlib

import pytest

from kenforma.analysis.draft import (
    COLOR_NEGATIVE,
    COLOR_POSITIVE,
    COLOR_REQUIRES_DRAFT,
    COLOR_STRADDLE,
    COLOR_UNKNOWN,
    DraftFace,
    DraftReport,
    KIND_NEGATIVE,
    KIND_POSITIVE,
    KIND_REQUIRES_DRAFT,
    KIND_STRADDLE,
    KIND_UNKNOWN,
    KINDS,
)
from kenforma.part import Material, Part
from kenforma.ui.draft_analysis_panel import (
    ACTION_TOOLTIP,
    DEFAULT_ANGLE_DEG,
    DEFAULT_PULL,
    HEADER_IDLE,
    HEADER_N_FACES,
    HEADER_ONE_FACE,
    LEGEND_COUNT_COLOR,
    LEGEND_SURFACE,
    LEGEND_SWATCH_BORDER,
    LEGEND_UNKNOWN_SWATCH,
    NEED_FACE,
    NEED_PART,
    NO_PULL,
    NOT_PLANE_OR_AXIS,
    PICK_CANCELLED,
    PICK_PROMPT,
    PULL_FROM_FACE_MSG,
    SETTINGS_DEBOUNCE_MS,
    ZERO_AXIS,
    ZERO_NORMAL,
    color_hex,
    header_text,
    legend_counts,
    legend_swatch_hex,
    pull_from_face,
)
from kenforma.ui.theme import contrast_ratio
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, deg, mm

# Same pin as tests/test_draft_analysis.py (pre-PR overlay-off 10 mm box).
PRE_PR_OVERLAY_OFF_SHA256 = (
    '99a4add583e9ec04945fa294fe7e162cc157a449128a74e08687d24bd3553600'
)

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from kenforma.ui.menu_walk import menu_label               # noqa: E402
from kenforma.ui.picking import FacePick                   # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402


def _box() -> Part:
    """A 10 mm cube on XY — the same probe as test_draft_analysis."""
    part = Part(
        name='draft_probe',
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


def _box_on_xz() -> Part:
    """The same 10 mm cube, extruded on XZ so Boss.top faces +Y."""
    part = Part(
        name='draft_probe_xz',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XZ_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    return part


class TestPullFromFace:
    def test_a_top_face_normal_is_plus_z(self):
        part = _box()
        assert pull_from_face(part, 'Boss.top') == pytest.approx(
            (0.0, 0.0, 1.0))

    def test_a_bottom_face_normal_is_minus_z(self):
        part = _box()
        assert pull_from_face(part, 'Boss.bottom') == pytest.approx(
            (0.0, 0.0, -1.0))

    def test_an_empty_identifier_is_refused(self):
        with pytest.raises(ValueError) as exc:
            pull_from_face(_box(), '')
        assert str(exc.value) == 'Pick a planar face or an axis.'

    def test_a_missing_part_is_refused(self):
        with pytest.raises(ValueError) as exc:
            pull_from_face(None, 'Boss.top')
        assert str(exc.value) == (
            'Draft analysis needs a part to pick a pull direction.')

    def test_a_missing_face_is_refused(self):
        with pytest.raises(ValueError) as exc:
            pull_from_face(_box(), 'NoSuch.face')
        assert str(exc.value) == (
            "Face 'NoSuch.face' has no usable pull direction. "
            'Pick a planar face or an axis.')


class TestLegendCounts:
    def test_none_is_all_zeroes(self):
        counts = legend_counts(None)
        assert counts == {
            KIND_POSITIVE: 0,
            KIND_NEGATIVE: 0,
            KIND_REQUIRES_DRAFT: 0,
            KIND_STRADDLE: 0,
            KIND_UNKNOWN: 0,
        }

    def test_they_match_the_report(self):
        part = _box()
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        counts = legend_counts(report)
        assert counts[KIND_POSITIVE] == len(report.positive)
        assert counts[KIND_NEGATIVE] == len(report.negative)
        assert counts[KIND_REQUIRES_DRAFT] == len(report.requires_draft)
        assert counts[KIND_STRADDLE] == len(report.straddle)
        assert counts[KIND_UNKNOWN] == len(report.unknown)
        assert counts[KIND_POSITIVE] == 1
        assert counts[KIND_NEGATIVE] == 1
        assert counts[KIND_REQUIRES_DRAFT] == 4

    def test_class_colours_are_okabe_ito(self):
        assert color_hex(COLOR_POSITIVE) == '#0072b2'
        assert color_hex(COLOR_NEGATIVE) == '#d55e00'
        assert color_hex(COLOR_REQUIRES_DRAFT) == '#f0e442'
        assert color_hex(COLOR_STRADDLE) == '#cc79a7'
        assert color_hex(COLOR_UNKNOWN) == '#595959'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'draft_analysis.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    yield built
    closing(built, destroy=True)


def _view_labels(window):
    for action in window.menuBar().actions():
        menu = action.menu()
        if menu is None or menu_label(action) != 'View':
            continue
        return [
            menu_label(item)
            for item in menu.actions()
            if not item.isSeparator()
        ]
    raise AssertionError('no View menu')


class TestTheAction:
    def test_it_is_checkable_on_the_view_menu(self, window):
        action = window._draft_analysis_action
        assert action is not None
        assert action.isCheckable()
        assert action.isChecked() is False
        assert 'Draft Analysis' in _view_labels(window)

    def test_default_pull_and_angle(self, window):
        panel = window._draft_analysis_panel
        assert panel.pull == DEFAULT_PULL
        assert panel.angle.to('degree').magnitude == pytest.approx(
            DEFAULT_ANGLE_DEG)


class TestTheToggle:
    def test_on_sets_a_report_and_off_restores_none(self, window):
        part = _box()
        window._last_part = part
        assert window._viewport.draft_overlay is None
        window._draft_analysis_action.setChecked(True)
        report = window._viewport.draft_overlay
        assert isinstance(report, DraftReport)
        assert window._viewport._compiler.draft_overlay is report
        assert report.kind_of('Boss.top') == KIND_POSITIVE
        window._draft_analysis_action.setChecked(False)
        assert window._viewport.draft_overlay is None
        assert window._viewport._compiler.draft_overlay is None

    def test_it_is_not_written_to_settings(self, window):
        window._draft_analysis_action.setChecked(True)
        window._draft_analysis_action.setChecked(False)
        assert window._settings().value('draftAnalysisVisible') is None

    def test_it_does_not_register_a_feature(self, window):
        part = _box()
        before = part.n_features
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        assert part.n_features == before
        assert all(node.kind != 'draft_analysis' for node in part.features)


class TestTheLegend:
    def test_counts_match_the_report(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        report = window._viewport.draft_overlay
        shown = window._draft_analysis_panel.legend_counts()
        assert shown == legend_counts(report)
        assert shown[KIND_POSITIVE] == 1
        assert shown[KIND_NEGATIVE] == 1
        assert shown[KIND_REQUIRES_DRAFT] == 4
        assert shown[KIND_STRADDLE] == 0
        assert shown[KIND_UNKNOWN] == 0
        for kind in KINDS:
            swatch = window._draft_analysis_panel._swatches[kind]
            sheet = swatch.styleSheet()
            assert legend_swatch_hex(kind) in sheet
            assert LEGEND_SWATCH_BORDER in sheet
        counts_sheet = window._draft_analysis_panel._count_labels[
            KIND_POSITIVE].styleSheet()
        assert LEGEND_COUNT_COLOR in counts_sheet

    def test_legend_contrast_on_the_surface(self):
        """Counts, chips, and the chip border are ≥3:1 on #1e1e2e."""
        assert LEGEND_COUNT_COLOR == '#cdd6f4'
        assert contrast_ratio(LEGEND_COUNT_COLOR, LEGEND_SURFACE) >= 3.0
        assert contrast_ratio(LEGEND_SWATCH_BORDER, LEGEND_SURFACE) >= 3.0
        assert contrast_ratio(legend_swatch_hex(KIND_POSITIVE),
                              LEGEND_SURFACE) >= 3.0
        assert contrast_ratio(legend_swatch_hex(KIND_UNKNOWN),
                              LEGEND_SURFACE) >= 3.0
        assert legend_swatch_hex(KIND_POSITIVE) == color_hex(COLOR_POSITIVE)
        assert legend_swatch_hex(KIND_UNKNOWN) == LEGEND_UNKNOWN_SWATCH
        assert legend_swatch_hex(KIND_UNKNOWN) != color_hex(COLOR_UNKNOWN)

    def test_off_zeroes_the_counts(self, window):
        window._last_part = _box()
        window._draft_analysis_action.setChecked(True)
        window._draft_analysis_action.setChecked(False)
        assert window._draft_analysis_panel.report is None
        assert window._draft_analysis_panel.legend_counts() == legend_counts(
            None)


class TestAPickedFace:
    def test_the_normal_becomes_the_pull(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        window._draft_analysis_panel._pick_btn.click()
        assert window._draft_analysis_picking is True
        window._on_face_selected(
            FacePick(instance_name='part', face_identifier='Boss.top'))
        assert window._draft_analysis_picking is False
        report = window._viewport.draft_overlay
        assert isinstance(report, DraftReport)
        assert report.pull == pytest.approx((0.0, 0.0, 1.0))
        # A principal-axis normal is stored as the combo key, not the
        # raw 3-vector — draft_analysis('+Z') is the same pull.
        assert window._draft_analysis_panel.pull == '+Z'
        assert window._draft_analysis_panel.picked_face == 'Boss.top'
        assert window._statusbar._msg_label.text() == (
            'Pull direction from Boss.top')

    def test_a_bottom_face_pulls_minus_z(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        window._draft_analysis_panel.apply_picked_face(part, 'Boss.bottom')
        report = window._viewport.draft_overlay
        assert report.pull == pytest.approx((0.0, 0.0, -1.0))
        assert report.kind_of('Boss.bottom') == KIND_POSITIVE
        assert report.kind_of('Boss.top') == KIND_NEGATIVE


class TestDecision5Strings:
    """Exact literals. The assert quotes the sentence, not the name."""

    def test_the_header_variants(self):
        assert HEADER_IDLE == 'Draft analysis'
        assert HEADER_ONE_FACE == 'Draft analysis  ·  1 face'
        assert HEADER_N_FACES.format(n=6) == 'Draft analysis  ·  6 faces'
        assert header_text(None) == 'Draft analysis'
        one = DraftReport(
            pull=(0.0, 0.0, 1.0),
            angle_rad=0.0,
            faces=(DraftFace('Boss.top', KIND_POSITIVE, n_samples=1),),
        )
        assert header_text(one) == 'Draft analysis  ·  1 face'
        assert header_text(_box().draft_analysis(pull='Z', angle=1 * deg)) == (
            'Draft analysis  ·  6 faces')

    def test_the_pick_prompt(self):
        assert PICK_PROMPT == (
            'Pick a planar face or an axis for the pull direction. Esc cancels.')
        assert PICK_CANCELLED == 'Draft analysis pick cancelled.'
        assert PULL_FROM_FACE_MSG.format(identifier='Boss.top') == (
            'Pull direction from Boss.top')

    def test_the_action_tooltip(self):
        assert ACTION_TOOLTIP == (
            'Colour faces by draft against a pull direction. '
            'Read-only; nothing is written to the file.')

    def test_the_pull_from_face_refusals(self):
        assert NEED_PART == (
            'Draft analysis needs a part to pick a pull direction.')
        assert NEED_FACE == 'Pick a planar face or an axis.'
        assert NO_PULL.format(identifier='Boss.top') == (
            "Face 'Boss.top' has no usable pull direction. "
            'Pick a planar face or an axis.')
        assert ZERO_NORMAL.format(identifier='Boss.top') == (
            "Face 'Boss.top' has a zero-length normal.")
        assert ZERO_AXIS.format(identifier='Boss.lateral') == (
            "Face 'Boss.lateral' has a zero-length axis.")
        assert NOT_PLANE_OR_AXIS.format(identifier='Mystery.blob') == (
            "Face 'Mystery.blob' is not a plane or an axis. "
            'Pick a planar face or an axis.')

    def test_the_live_chrome_uses_those_sentences(self, window):
        assert window._draft_analysis_action.toolTip() == (
            'Colour faces by draft against a pull direction. '
            'Read-only; nothing is written to the file.')
        assert window._draft_analysis_panel._header.text() == 'Draft analysis'
        window._last_part = _box()
        window._draft_analysis_action.setChecked(True)
        assert window._draft_analysis_panel._header.text() == (
            'Draft analysis  ·  6 faces')
        window._draft_analysis_panel._pick_btn.click()
        assert window._statusbar._msg_label.text() == (
            'Pick a planar face or an axis for the pull direction. Esc cancels.')


class TestTheDockStaysOnAcrossTabs:
    def test_switching_tabs_keeps_the_overlay_and_the_action(self, window):
        part = _box()
        window._last_part = part
        window.show()
        QApplication.processEvents()
        window._draft_analysis_action.setChecked(True)
        overlay = window._viewport.draft_overlay
        assert isinstance(overlay, DraftReport)
        assert window._draft_analysis_action.isChecked() is True
        assert not window._draft_analysis_dock.isHidden()

        window._named_face_dock.raise_()
        QApplication.processEvents()
        assert window._draft_analysis_dock.isHidden() is False
        assert window._draft_analysis_action.isChecked() is True
        kept = window._viewport.draft_overlay
        assert isinstance(kept, DraftReport)
        assert kept.kind_of('Boss.top') == KIND_POSITIVE

        window._draft_analysis_dock.raise_()
        QApplication.processEvents()
        assert window._draft_analysis_action.isChecked() is True
        assert isinstance(window._viewport.draft_overlay, DraftReport)
        assert window._viewport.draft_overlay.kind_of('Boss.top') == (
            KIND_POSITIVE)


class TestASlotMustNotRaise:
    def test_pick_without_a_part_shows_the_error_and_stays_in_pick_mode(
            self, window):
        window._last_part = None
        window._draft_analysis_action.setChecked(True)
        window._draft_analysis_picking = True
        window._on_draft_analysis_pick(
            FacePick(instance_name='part', face_identifier='Boss.top'))
        assert window._draft_analysis_picking is True
        assert window._viewport.draft_overlay is None
        assert window._draft_analysis_panel.report is None
        assert window._statusbar._msg_label.text() == (
            '✗ Draft analysis needs a part to pick a pull direction.')

    def test_an_invalid_pick_keeps_the_overlay_and_stays_in_pick_mode(
            self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        overlay = window._viewport.draft_overlay
        assert isinstance(overlay, DraftReport)
        pull = window._draft_analysis_panel.pull
        window._draft_analysis_panel._pick_btn.click()
        assert window._draft_analysis_picking is True
        window._on_draft_analysis_pick(
            FacePick(instance_name='part', face_identifier='NoSuch.face'))
        assert window._draft_analysis_picking is True
        assert window._viewport.draft_overlay is overlay
        assert window._draft_analysis_panel.report is overlay
        assert window._draft_analysis_panel.pull == pull
        assert window._draft_analysis_panel.picked_face == ''
        assert window._statusbar._msg_label.text() == (
            "✗ Face 'NoSuch.face' has no usable pull direction. "
            'Pick a planar face or an axis.')

    def test_analysis_type_error_shows_and_clears(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        assert window._viewport.draft_overlay is not None

        def boom(**_kwargs):
            raise TypeError(
                'Part.draft_analysis(angle=...) requires an angle Quantity '
                '(e.g. 1 * deg).')

        part.draft_analysis = boom
        window._refresh_draft_analysis()
        assert window._viewport.draft_overlay is None
        assert window._draft_analysis_panel.report is None
        assert window._statusbar._msg_label.text() == (
            '✗ Part.draft_analysis(angle=...) requires an angle Quantity '
            '(e.g. 1 * deg).')

    def test_analysis_value_error_shows_and_clears(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)

        def boom(**_kwargs):
            raise ValueError(
                'Part.draft_analysis(pull=...) unknown pull direction.')

        part.draft_analysis = boom
        window._refresh_draft_analysis()
        assert window._viewport.draft_overlay is None
        assert window._draft_analysis_panel.report is None
        assert window._statusbar._msg_label.text() == (
            '✗ Part.draft_analysis(pull=...) unknown pull direction.')


class TestPickModeCancels:
    def test_esc_and_a_second_press_leave_pick_mode(self, window):
        from PyQt6.QtCore import QEvent, Qt
        from PyQt6.QtGui import QKeyEvent

        window._last_part = _box()
        window._draft_analysis_action.setChecked(True)
        window._draft_analysis_panel._pick_btn.click()
        assert window._draft_analysis_picking is True
        assert window._statusbar._msg_label.text() == (
            'Pick a planar face or an axis for the pull direction. Esc cancels.')

        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._draft_analysis_picking is False
        assert window._statusbar._msg_label.text() == (
            'Draft analysis pick cancelled.')

        window._draft_analysis_panel._pick_btn.click()
        assert window._draft_analysis_picking is True
        window._draft_analysis_panel._pick_btn.click()
        assert window._draft_analysis_picking is False

        window._draft_analysis_panel._pick_btn.click()
        assert window._draft_analysis_picking is True
        window._draft_analysis_panel._pull_combo.setCurrentText('+X')
        assert window._draft_analysis_picking is False


class TestSettingsDebounce:
    def test_combo_and_spinbox_fire_one_refresh(self, window):
        part = _box()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        armed = []
        real = window._viewport.set_draft_overlay

        def counted(report):
            armed.append(report)
            return real(report)

        window._viewport.set_draft_overlay = counted
        panel = window._draft_analysis_panel
        assert SETTINGS_DEBOUNCE_MS == 150
        panel._pull_combo.setCurrentText('+X')
        panel._pull_combo.setCurrentText('+Y')
        panel._angle.setValue(2.0)
        panel._angle.setValue(4.0)
        assert armed == []
        assert panel._settings_timer.isActive()
        panel._settings_timer.timeout.emit()
        panel._settings_timer.stop()
        assert len(armed) == 1
        assert panel.pull == '+Y'
        assert panel.angle.to('degree').magnitude == pytest.approx(4.0)


class TestGlOverlayPath:
    def test_arm_and_disarm_recompile_once_and_restore_the_golden(self, window):
        part = _box()
        compiler = GlslSdfCompiler()
        baseline = compiler.compile(part)
        assert hashlib.sha256(baseline.encode()).hexdigest() == (
            PRE_PR_OVERLAY_OFF_SHA256)

        compiles = []

        class StubGL:
            def __init__(self):
                self._compiler = compiler
                self._part_ref = part

            def set_draft_overlay(self, report):
                self._compiler.draft_overlay = report
                if report is None:
                    self._compiler.last_draft_overlay = None
                compiles.append(self._compiler.compile(part))

        window._viewport._gl_widget = StubGL()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        assert len(compiles) == 1
        assert '#define KF_HAS_DRAFT_OVERLAY 1' in compiles[0]
        window._draft_analysis_action.setChecked(False)
        assert len(compiles) == 2
        assert compiles[1] == baseline
        assert hashlib.sha256(compiles[1].encode()).hexdigest() == (
            PRE_PR_OVERLAY_OFF_SHA256)

    def test_a_gl_widget_without_the_setter_still_arms(self, window):
        part = _box()
        compiler = GlslSdfCompiler()
        baseline = compiler.compile(part)
        loads = []

        class BareGL:
            def __init__(self):
                self._compiler = compiler
                self._part_ref = part

            def load_part(self, loaded, *, keep_camera=False):
                del keep_camera
                loads.append(loaded)
                self._compiler.compile(loaded)

        window._viewport._gl_widget = BareGL()
        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        assert compiler.draft_overlay is not None
        assert len(loads) == 1
        window._draft_analysis_action.setChecked(False)
        assert compiler.draft_overlay is None
        assert compiler.last_draft_overlay is None
        assert len(loads) == 2
        off = compiler.compile(part)
        assert off == baseline
        assert hashlib.sha256(off.encode()).hexdigest() == (
            PRE_PR_OVERLAY_OFF_SHA256)

    def test_real_gl_widget_if_available(self, qapp):
        """KenformaGLViewport.set_draft_overlay, when the widget builds."""
        try:
            from kenforma.ui.gl.viewport import KenformaGLViewport
            gl = KenformaGLViewport()
        except (ImportError, OSError, RuntimeError):
            pytest.skip('KenformaGLViewport is not available offscreen')
        part = _box()
        gl._compiler = GlslSdfCompiler()
        gl._part_ref = part
        baseline = gl._compiler.compile(part)
        assert hashlib.sha256(baseline.encode()).hexdigest() == (
            PRE_PR_OVERLAY_OFF_SHA256)
        loads = []
        real = gl.load_part

        def counted(loaded, *, keep_camera=False):
            loads.append(loaded)
            return real(loaded, keep_camera=keep_camera)

        gl.load_part = counted
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        gl.set_draft_overlay(report)
        assert len(loads) == 1
        assert gl._compiler.draft_overlay is report
        gl.set_draft_overlay(None)
        assert len(loads) == 2
        assert gl._compiler.draft_overlay is None
        assert gl._compiler.last_draft_overlay is None
        off = gl._compiler.compile(part)
        assert off == baseline
        assert hashlib.sha256(off.encode()).hexdigest() == (
            PRE_PR_OVERLAY_OFF_SHA256)


class TestAPickedFaceSurvivesRebuild:
    def test_a_feature_run_and_undo_rederive_the_pull(self, window):
        from types import SimpleNamespace

        part = _box()
        rotated = _box_on_xz()
        assert pull_from_face(part, 'Boss.top') == pytest.approx(
            (0.0, 0.0, 1.0))
        assert pull_from_face(rotated, 'Boss.top') == pytest.approx(
            (0.0, 1.0, 0.0))

        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        window._draft_analysis_panel.apply_picked_face(part, 'Boss.top')
        assert window._draft_analysis_panel.picked_face == 'Boss.top'
        assert window._draft_analysis_panel.pull == '+Z'
        assert window._viewport.draft_overlay.pull == pytest.approx(
            (0.0, 0.0, 1.0))

        window._last_part = rotated
        window._update_named_faces(SimpleNamespace(
            success=True, part=rotated, assembly=None))
        assert window._draft_analysis_panel.picked_face == 'Boss.top'
        assert window._draft_analysis_panel.pull == '+Y'
        assert window._viewport.draft_overlay.pull == pytest.approx(
            (0.0, 1.0, 0.0))

        window._last_part = part
        window._reload_history_panels(part)
        assert window._draft_analysis_panel.picked_face == 'Boss.top'
        assert window._draft_analysis_panel.pull == '+Z'
        assert window._viewport.draft_overlay.pull == pytest.approx(
            (0.0, 0.0, 1.0))


class TestAPickedFaceSurvivesRebuild:
    def test_a_feature_run_and_undo_rederive_the_pull(self, window):
        from types import SimpleNamespace

        part = _box()
        rotated = _box_on_xz()
        assert pull_from_face(part, 'Boss.top') == pytest.approx(
            (0.0, 0.0, 1.0))
        assert pull_from_face(rotated, 'Boss.top') == pytest.approx(
            (0.0, 1.0, 0.0))

        window._last_part = part
        window._draft_analysis_action.setChecked(True)
        window._draft_analysis_panel.apply_picked_face(part, 'Boss.top')
        assert window._draft_analysis_panel.picked_face == 'Boss.top'
        assert window._draft_analysis_panel.pull == '+Z'
        assert window._viewport.draft_overlay.pull == pytest.approx(
            (0.0, 0.0, 1.0))

        window._last_part = rotated
        window._update_named_faces(SimpleNamespace(
            success=True, part=rotated, assembly=None))
        assert window._draft_analysis_panel.picked_face == 'Boss.top'
        assert window._draft_analysis_panel.pull == '+Y'
        assert window._viewport.draft_overlay.pull == pytest.approx(
            (0.0, 1.0, 0.0))

        window._last_part = part
        window._reload_history_panels(part)
        assert window._draft_analysis_panel.picked_face == 'Boss.top'
        assert window._draft_analysis_panel.pull == '+Z'
        assert window._viewport.draft_overlay.pull == pytest.approx(
            (0.0, 0.0, 1.0))
