"""
tests/test_ui_l24_inside_facing.py
=================================
Inside Mate… and the mate-palette Inside row refuse non-facing faces.

Qt-free pins run without a display. Real-window e2e uses Ctrl+K / OK /
Ctrl+Z. The solver residual and ``mate_hinge`` are not touched.
"""

from __future__ import annotations

import ast
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui._inside_facing import (
    FACING_COS,
    INSIDE_NEEDS_FACING,
    NOT_FACING,
    faces_facing,
)
from kenforma.ui.mate_controller import (
    KIND_HINGE,
    KIND_MIDPLANE,
    MIDPLANE_NEEDS_AXIS_PAIR,
    MIDPLANE_TOOLTIP,
    MateSession,
)
from kenforma.ui.named_face_model import FaceRow
from kenforma.ui.picking import NORMAL_TOLERANCE_DEG, FacePick, Refusal
from kenforma.ui.product_inside_mate import (
    CHECKPOINT_ENV,
    NEED_TWO_PARTS,
    NEED_UNIT,
    NO_CACHE_ENV,
    TITLE,
    apply_inside_mate_to_window,
    preflight_inside_mate,
    strip_zwsp,
    validate_inside_mate,
    wrap_note_breaks,
)
from kenforma.ui.sketch_emit import SourceEdit

from .test_mate_controller import entry
from .test_ui_l21_inside_mate import (
    CLEARANCE_CALL,
    InsideHost,
    _empty_cache,
    _face_z,
    _last_stmt,
    _load_assembly_file,
    _open_dialog,
    _pump,
    _run,
    _solve_residuals,
    _status_text,
    _teardown,
    _write_stack,
)


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
FACING = UI / '_inside_facing.py'
ADAPTER = UI / 'product_inside_mate.py'
DIALOG = UI / 'product_inside_mate_dialog.py'
CONTROLLER = UI / 'mate_controller.py'
CMD_55 = UI / 'product_commands' / 'cmd_55_inside_mate.py'
L21 = Path(__file__).resolve().parent / 'test_ui_l21_inside_mate.py'
LONG_INSTANCE = 'comp_' + ('x' * 35)
FORBIDDEN_HELPERS = {'_refusal_ink', '_theme_colors', '_fit_note'}


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


def _require_editor_qt():
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l24_inside_facing.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        from kenforma.ui.pick_session import close_for_run

        close_for_run()
        dispose_window(built)


def _not_facing(face_a, inst_a, face_b, inst_b) -> str:
    return NOT_FACING.format(
        face_a=face_a, inst_a=inst_a, face_b=face_b, inst_b=inst_b)


def _select_data(combo, data) -> None:
    index = combo.findData(data)
    assert index >= 0, data
    combo.setCurrentIndex(index)


def _planar_session(ident_a, ident_b, normal_a, normal_b):
    rows = {
        ('box_a', ident_a): FaceRow(
            ident_a, kind='planar', normal=normal_a),
        ('box_b', ident_b): FaceRow(
            ident_b, kind='planar', normal=normal_b),
    }

    def lookup(instance, identifier):
        return rows.get((instance, identifier))

    session = MateSession(face_lookup=lookup)
    assert session.pick(FacePick('box_a', ident_a)) is None
    assert session.pick(FacePick('box_b', ident_b)) is None
    return session


def _tilted_from_antiparallel(degrees: float):
    theta = math.radians(degrees)
    return (0.0, 0.0, 1.0), (math.sin(theta), 0.0, -math.cos(theta))


def _defined_names(tree) -> set[str]:
    return {
        node.name for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                             ast.AsyncFunctionDef))
    }


def _snapshot_app(app):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.theme import current_theme

    app.setPalette(app.style().standardPalette())
    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        current_theme(),
    )


def _restore_app(app, sheet, palette, font, theme) -> None:
    from kenforma.ui.theme import set_current_theme

    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.setFont(font)


def _assert_app_unchanged(app, sheet, palette, font, theme) -> None:
    from kenforma.ui.theme import current_theme

    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme() is theme


def _pin_not_facing_note_metrics(dialog, note_text, font_spec, seen) -> None:
    """Effective-font, wrap, and fit pins for ``test_not_facing_note_fits``."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontInfo, QFontMetrics

    note = dialog._note
    want_px = (
        13 if font_spec == '13px'
        else round(14 * note.logicalDpiY() / 72.0))
    got_px = QFontInfo(note.font()).pixelSize()
    assert abs(got_px - want_px) <= 1
    metrics = QFontMetrics(note.font())
    span = max(int(note.width()), 1)
    flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignTop)
    bounds = metrics.boundingRect(0, 0, span, 10000, flags, note.text())
    assert note.wordWrap() is True
    assert metrics.horizontalAdvance(strip_zwsp(note.text())) > span
    assert bounds.width() <= span
    assert bounds.height() >= 2 * metrics.lineSpacing()
    hfw = note.heightForWidth(span)
    assert note.height() >= max(int(hfw or 0), int(bounds.height()))
    note_bottom = note.mapTo(dialog, note.rect().bottomLeft()).y()
    ok_top = dialog._ok.mapTo(dialog, dialog._ok.rect().topLeft()).y()
    assert note_bottom < ok_top, (font_spec, note_bottom, ok_top)
    assert '\u200b' in note.text()
    assert '\u200b' not in dialog.last_error
    assert '\u200b' not in dialog._error
    assert '\u200b' not in note.toolTip()
    assert strip_zwsp(note.text()) == note_text
    seen[font_spec] = (got_px, metrics.lineSpacing(), bounds.height())


def _assert_14pt_metrics_grow(seen) -> None:
    assert seen['14pt'][0] > seen['13px'][0]
    assert seen['14pt'][1] > seen['13px'][1]
    assert seen['14pt'][2] > seen['13px'][2]


def _probe_not_facing_fonts(
        dialog, app, qapp, note_text, *, apply_14pt=True, wrap=True) -> None:
    """Run the live metric pins; mutants flip ``apply_14pt`` / ``wrap``."""
    from PyQt6.QtGui import QFont

    seen = {}
    for font_spec in ('13px', '14pt'):
        probe = QFont(dialog.font())
        if font_spec.endswith('px'):
            probe.setPixelSize(int(font_spec[:-2]))
        elif apply_14pt:
            probe.setPointSize(int(font_spec[:-2]))
        dialog.setFont(probe)
        dialog._note.setFont(probe)
        app.setFont(probe)
        dialog.set_status(note_text)
        _pump(qapp)
        dialog.resize(max(dialog.minimumWidth(), 1), max(dialog.height(), 1))
        _pump(qapp)
        if not wrap:
            dialog._note.setWordWrap(False)
        _pin_not_facing_note_metrics(dialog, note_text, font_spec, seen)
    _assert_14pt_metrics_grow(seen)


# ── Literals and Qt-free facing rule ──────────────────────────────────────────

class TestFacingLiterals:
    def test_refusal_sentences(self):
        assert NOT_FACING == (
            '{face_b} on {inst_b} does not face {face_a} on {inst_a}. '
            'Choose a Moving face that points back at the Fixed face, '
            'such as -Z against +Z.')
        assert INSIDE_NEEDS_FACING == (
            'Inside needs two faces that face each other. Pick a face on the '
            'second part that points back at the first, such as a bottom face '
            'against a top face.')

    def test_reopen_wording_unchanged_and_new_constants_are_pick_remedies(self):
        assert NEED_TWO_PARTS.endswith('then reopen Inside Mate…')
        assert NEED_UNIT.endswith('then reopen Inside Mate…')
        blob = ' '.join((NOT_FACING, INSIDE_NEEDS_FACING,
                         NEED_TWO_PARTS, NEED_UNIT))
        assert 'try again' not in blob
        assert 'press OK again' not in blob
        assert 'Fix that line' not in blob
        assert 'editor' not in NOT_FACING.lower()
        assert 'script' not in NOT_FACING.lower()
        assert 'editor' not in INSIDE_NEEDS_FACING.lower()
        assert 'script' not in INSIDE_NEEDS_FACING.lower()

    def test_facing_cos_uses_picking_tolerance(self):
        assert FACING_COS == math.cos(math.radians(NORMAL_TOLERANCE_DEG))

    def test_wrap_long_instance_name_not_short_box(self):
        short = _not_facing('+Z', 'box_a', '+Z', 'box_b')
        assert wrap_note_breaks(short) == short
        long_note = _not_facing('+Z', LONG_INSTANCE, '+Z', LONG_INSTANCE)
        wrapped = wrap_note_breaks(long_note)
        assert '\u200b' in wrapped
        assert '_' + '\u200b' in wrapped
        assert strip_zwsp(wrapped) == long_note

    def test_faces_facing_pairs(self):
        assert faces_facing((0, 0, 1), (0, 0, -1)) is True
        assert faces_facing((0, 0, 1), (0, 0, 1)) is False
        assert faces_facing((0, 0, 1), (0, 1, 0)) is False
        na, nb_in = _tilted_from_antiparallel(4.9)
        na, nb_out = _tilted_from_antiparallel(5.1)
        assert faces_facing(na, nb_in) is True
        assert faces_facing(na, nb_out) is False
        assert faces_facing((0, 0, 1), (0, 0, 0)) is False

    def test_no_five_point_zero_literal_and_imports_tolerance(self):
        source = FACING.read_text(encoding='utf-8')
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, float):
                assert node.value != 5.0
        imported = [
            (node.module, tuple(alias.name for alias in node.names))
            for node in tree.body if isinstance(node, ast.ImportFrom)
        ]
        assert ('kenforma.ui.picking', ('NORMAL_TOLERANCE_DEG',)) in imported


class TestCtrlKValidator:
    def test_same_perpendicular_facing_and_none_assembly(self, tmp_path):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))
        same = _not_facing('+Z', 'box_a', '+Z', 'box_b')
        perp_y = _not_facing('+Z', 'box_a', '+Y', 'box_b')
        perp_x = _not_facing('+Z', 'box_a', '+X', 'box_b')
        assert validate_inside_mate(
            inst_a='box_a', inst_b='box_b',
            face_a='+Z', face_b='+Z', assembly=assembly) == same
        assert validate_inside_mate(
            inst_a='box_a', inst_b='box_b',
            face_a='+Z', face_b='+Y', assembly=assembly) == perp_y
        assert validate_inside_mate(
            inst_a='box_a', inst_b='box_b',
            face_a='+Z', face_b='+X', assembly=assembly) == perp_x
        assert validate_inside_mate(
            inst_a='box_a', inst_b='box_b',
            face_a='+Z', face_b='-Z', assembly=assembly) == ''
        assert validate_inside_mate(
            inst_a='box_a', inst_b='box_b',
            face_a='-Z', face_b='+Z', assembly=assembly) == ''
        assert validate_inside_mate(
            inst_a='box_a', inst_b='box_b',
            face_a='+Z', face_b='+Z', assembly=None) == ''

    def test_rotated_box_b_uses_world_normals(self, tmp_path):
        dest, source = _write_stack(
            tmp_path,
            units_import='from kenforma.units import UnitSystem, mm, degree',
            extra='box_b.rotate_x(180 * degree)\n')
        assembly = _run(source, str(dest))
        assert validate_inside_mate(
            inst_a='box_a', inst_b='box_b',
            face_a='+Z', face_b='+Z', assembly=assembly) == ''
        assert validate_inside_mate(
            inst_a='box_a', inst_b='box_b',
            face_a='+Z', face_b='-Z', assembly=assembly) == _not_facing(
                '+Z', 'box_a', '-Z', 'box_b')

    def test_preflight_refuses_same_direction_without_mate_hinge(
            self, tmp_path, monkeypatch):
        dest, source = _write_stack(tmp_path)
        assembly = _run(source, str(dest))

        def boom(*_a, **_k):
            raise AssertionError('mate_hinge called')

        monkeypatch.setattr(type(assembly), 'mate_hinge', boom)
        assert preflight_inside_mate(
            assembly, 'box_a', '+Z', 'box_b', '+Z', 'inside',
            clearance=2.0, unit='mm') == _not_facing(
                '+Z', 'box_a', '+Z', 'box_b')

    def test_refused_same_direction_never_constructs_runner(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = InsideHost(source, _run(source, str(dest)), file_path=dest)
        before = host._source.encode()
        constructed = []
        real_init = KenformaRunner.__init__

        def spy(self, *a, **k):
            constructed.append(1)
            return real_init(self, *a, **k)

        monkeypatch.setattr(KenformaRunner, '__init__', spy)
        refused = apply_inside_mate_to_window(
            host, ('box_a', '+Z', 'box_b', '+Z', '2'))
        assert isinstance(refused, Refusal)
        assert str(refused) == _not_facing('+Z', 'box_a', '+Z', 'box_b')
        assert constructed == []
        assert host._source.encode() == before
        assert host.writes == []


class TestPaletteAvailability:
    def test_inside_row_facing_and_midplane_unchanged(self):
        same = _planar_session('+Z', '+Z', (0.0, 0.0, 1.0), (0.0, 0.0, 1.0))
        perp = _planar_session('+Z', '+Y', (0.0, 0.0, 1.0), (0.0, 1.0, 0.0))
        facing = _planar_session('+Z', '-Z', (0.0, 0.0, 1.0), (0.0, 0.0, -1.0))
        assert entry(same, KIND_HINGE).enabled is False
        assert entry(same, KIND_HINGE).tooltip == INSIDE_NEEDS_FACING
        assert entry(perp, KIND_HINGE).enabled is False
        assert entry(perp, KIND_HINGE).tooltip == INSIDE_NEEDS_FACING
        assert entry(facing, KIND_HINGE).enabled is True
        assert entry(same, KIND_MIDPLANE).enabled is False
        assert entry(same, KIND_MIDPLANE).tooltip == MIDPLANE_NEEDS_AXIS_PAIR
        assert entry(perp, KIND_MIDPLANE).enabled is False
        assert entry(perp, KIND_MIDPLANE).tooltip == MIDPLANE_NEEDS_AXIS_PAIR
        assert entry(facing, KIND_MIDPLANE).enabled is True
        assert entry(facing, KIND_MIDPLANE).tooltip == MIDPLANE_TOOLTIP

    def test_unknown_normals_keep_shipped_inside_availability(self):
        rows = {
            ('plate_bottom', 'Plate.top'): FaceRow(
                'Plate.top', kind='planar'),
            ('plate_top', 'Plate.bottom'): FaceRow(
                'Plate.bottom', kind='planar'),
        }

        def lookup(instance, identifier):
            return rows.get((instance, identifier))

        session = MateSession(face_lookup=lookup)
        assert session.pick(FacePick('plate_bottom', 'Plate.top')) is None
        assert session.pick(FacePick('plate_top', 'Plate.bottom')) is None
        inside = entry(session, KIND_HINGE)
        assert inside.enabled is True
        assert inside.tooltip == ''


class TestSharedBaseAst:
    def test_dialog_subclasses_base_and_no_local_helpers(self):
        dialog_tree = ast.parse(DIALOG.read_text(encoding='utf-8'))
        classes = [
            node for node in dialog_tree.body if isinstance(node, ast.ClassDef)]
        assert len(classes) == 1
        bases = [ast.unparse(base) for base in classes[0].bases]
        assert bases == ['ClearDialogBase']
        for path in (FACING, ADAPTER, DIALOG, CONTROLLER, CMD_55):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = _defined_names(tree)
            assert not (names & FORBIDDEN_HELPERS), (path.name, names & FORBIDDEN_HELPERS)

    def test_window_fixture_uses_dispose_window(self):
        tree = ast.parse(Path(__file__).read_text(encoding='utf-8'))
        fixture = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == 'window')
        calls = [
            getattr(child.func, 'id', '')
            for child in ast.walk(fixture)
            if isinstance(child, ast.Call)
        ]
        assert 'dispose_window' in calls
        assert 'close_for_run' in calls
        assert 'closing' not in calls

    def test_l21_open_dialog_reloads_on_identity_drift(self):
        tree = ast.parse(L21.read_text(encoding='utf-8'))
        func = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == '_open_dialog')
        calls = []
        for child in ast.walk(func):
            if not isinstance(child, ast.Call):
                continue
            func_node = child.func
            if isinstance(func_node, ast.Name):
                calls.append(func_node.id)
            elif isinstance(func_node, ast.Attribute):
                calls.append(func_node.attr)
        assert 'reload' in calls

    def test_cmd_55_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_55_inside_mate\n'
            'assert "kenforma.ui.product_clear_dialog_base" '
            'not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr


# The e2e drive's failsafe rejects a stuck dialog after this long.
from ._failsafe import FAILSAFE_MS as _FAILSAFE_MS  # noqa: E402


def _drive_facing_e2e(window, qapp, monkeypatch, tmp_path):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.product_inside_mate_dialog import InsideMateDialog
    from ._qt import shots_dir
    from ._ui_window import focus_for_keys, present_active

    runs, writes, loads = [], [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1]
    )
    real_load = window._viewport.load_assembly
    window._viewport.load_assembly = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    present_active(window)
    focus_for_keys(window, window._editor)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    seen = {'pal_visible': pal.isVisible()}
    QTest.keyClicks(pal._query, 'inside mate')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_inside_mate_dialog', None)
        if dlg is None:
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, InsideMateDialog) and widget.isVisible():
                    dlg = widget
                    break
        seen['is_base'] = (
            dlg is not None
            and type(dlg).__mro__[1].__name__ == 'ClearDialogBase')
        if dlg is None:
            return
        writes_at_open = len(writes)
        _select_data(dlg._moving_face, '+Z')
        _pump(qapp, 4)
        seen['plus_z_note'] = strip_zwsp(dlg._note.text())
        seen['plus_z_ok'] = dlg._ok.isEnabled()
        seen['plus_z_writes'] = len(writes) - writes_at_open
        shot = Path(shots_dir(tmp_path)) / 'inside-facing-plus-z.png'
        dlg.grab().save(str(shot))
        seen['plus_z_shot'] = str(shot)
        _select_data(dlg._moving_face, '+Y')
        _pump(qapp, 4)
        seen['plus_y_note'] = strip_zwsp(dlg._note.text())
        seen['plus_y_ok'] = dlg._ok.isEnabled()
        seen['plus_y_writes'] = len(writes) - writes_at_open
        _select_data(dlg._moving_face, '-Z')
        _pump(qapp, 4)
        seen['minus_z_note'] = strip_zwsp(dlg._note.text())
        seen['minus_z_ok'] = dlg._ok.isEnabled()
        dlg._clearance.setFocus()
        QTest.keyClicks(dlg._clearance, '2')
        _pump(qapp, 4)
        seen['ready_note'] = dlg._note.text()
        seen['ready_ok'] = dlg._ok.isEnabled()
        if dlg._ok.isEnabled():
            QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
            for _ in range(40):
                QApplication.processEvents()
                status = _status_text(window)
                if status.startswith('Added '):
                    seen['status'] = status
                    break
        else:
            dlg.reject()
        seen['committed'] = getattr(dlg, 'committed', None)

    # An owned failsafe, stopped on return. A bare singleShot(8000) outlived
    # this drive and rejected the next case's palette (a QDialog) on the
    # same worker: hw [cache_off] read pal_visible False after
    # [cache_ckpt_on]. The shared helper (#4254) is the same timer, named
    # so findChildren sees it, and deleted once stopped.
    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    return seen, runs, writes, loads



@pytest.mark.xdist_group('app_chrome')
def test_a_finished_drive_leaves_no_failsafe_for_the_next_palette(
        window, qapp, tmp_path, monkeypatch):
    """The next case's palette outlives this drive's failsafe delay.

    Deterministic form of the hw [cache_off] failure: one drive, then the
    palette opens as the next case opens it, and the failsafe delay passes.
    A failsafe still armed from the drive rejects that palette.
    """
    from PyQt6.QtTest import QTest
    from ._ui_window import focus_for_keys, present_active

    _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)
    seen, _runs, _writes, _loads = _drive_facing_e2e(
        window, qapp, monkeypatch, tmp_path)
    assert seen.get('is_base') is True and 'failsafe' not in seen
    present_active(window)
    focus_for_keys(window, window._editor)
    window._open_command_palette()
    # show() is synchronous. Do not _pump: processEvents would flush
    # elapsed QTimer.singleShot(8000) leftovers from other app_chrome
    # e2e files on this worker (hw-quick gw1 closed this palette
    # before the wait).
    pal = window._command_palette
    assert pal.isVisible()
    QTest.qWait(_FAILSAFE_MS + 500)
    # This drive's failsafe writes seen['failsafe'] before reject().
    # Palette visibility after qWait is not that signal: other files
    # on this worker still arm a bare singleShot(8000) that also
    # reject() any QDialog.
    assert 'failsafe' not in seen, 'a failsafe from the finished drive closed it'
    pal.hide()


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_success_e2e_refuses_then_writes(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from ._qt import shots_dir
    from ._ui_auto_off_no_save import count_saves
    from ._ui_window import focus_for_keys, present_active

    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        _empty_cache(tmp_path, monkeypatch)
    dest, _source = _write_stack(tmp_path)
    _load_assembly_file(window, qapp, dest)
    before = window._editor.text()
    before_asm = window._mate_result.assembly
    before_names = [
        m.name for m in before_asm.mates if getattr(m, 'name', '')]
    n_before = before_asm.n_mates
    za0 = _face_z(before_asm, 'box_a', '+Z')
    zb0 = _face_z(before_asm, 'box_b', '-Z')
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    seen, runs, writes, loads = _drive_facing_e2e(
        window, qapp, monkeypatch, tmp_path)
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    same = _not_facing('+Z', 'box_a', '+Z', 'box_b')
    perp = _not_facing('+Z', 'box_a', '+Y', 'box_b')
    assert seen.get('plus_z_note') == same
    assert seen.get('plus_z_ok') is False
    assert seen.get('plus_z_writes') == 0
    assert seen.get('plus_y_note') == perp
    assert seen.get('plus_y_ok') is False
    assert seen.get('plus_y_writes') == 0
    assert seen.get('minus_z_note') == ''
    assert seen.get('minus_z_ok') is True
    assert seen.get('ready_ok') is True
    assert seen.get('committed') is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    assert saves == []
    text = window._editor.text()
    assert CLEARANCE_CALL in text and _last_stmt(text) == CLEARANCE_CALL
    rebuilt = window._mate_result.assembly
    za = _face_z(rebuilt, 'box_a', '+Z')
    zb = _face_z(rebuilt, 'box_b', '-Z')
    assert abs(zb - (za - 0.002)) <= 1e-9
    residuals = _solve_residuals(rebuilt)
    if not residuals:
        solve = getattr(window._mate_result, 'assembly_solve_result', None)
        residuals = getattr(solve, 'residuals', None) or {}
    assert abs(float(residuals['inside'])) <= 1e-12
    call_line = len(text.splitlines())
    added = f"Added {CLEARANCE_CALL} at line {call_line}."
    assert seen.get('status') == added
    assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
    assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
    shot = Path(shots_dir(tmp_path)) / f'inside-facing-e2e-{cache}.png'
    window.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    restored = window._mate_result.assembly
    names = [m.name for m in restored.mates if getattr(m, 'name', '')]
    assert 'inside' not in names
    assert names == before_names
    assert restored.n_mates == n_before
    assert abs(_face_z(restored, 'box_a', '+Z') - za0) <= 1e-9
    assert abs(_face_z(restored, 'box_b', '-Z') - zb0) <= 1e-9
    assert (len(runs), len(loads)) == (2, 2)


@pytest.mark.xdist_group('app_chrome')
def test_live_dialog_follow_through(qapp, tmp_path):
    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = InsideHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    try:
        dialog.show()
        _pump(qapp)
        _select_data(dialog._moving_face, '+Z')
        _pump(qapp)
        assert dialog._note.text() == _not_facing('+Z', 'box_a', '+Z', 'box_b')
        assert dialog._ok.isEnabled() is False
        assert '\u200b' not in dialog.last_error
        assert '\u200b' not in dialog._note.toolTip()
        _select_data(dialog._moving_face, '-Z')
        _pump(qapp)
        assert dialog._note.text() == ''
        assert dialog._ok.isEnabled() is True
        dialog._clearance.setText('2')
        _pump(qapp)
        assert dialog._ok.isEnabled() is True
        assert dialog.commit() is True
        assert isinstance(dialog.last_edit, SourceEdit)
        assert CLEARANCE_CALL in host._source
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        _teardown(dialog)
        _restore_app(app, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_open_dialog_reloads_stale_clear_dialog_base(qapp, tmp_path):
    import importlib
    import sys
    import kenforma.ui.product_inside_mate_dialog as dlg_mod

    dest, source = _write_stack(tmp_path)
    host = InsideHost(source, _run(source, str(dest)), file_path=dest)
    dialog = None
    # Pop directly before the try; the re-import is inside it. A failing
    # re-import or identity assert must still put the original base back
    # (UI #4009 F-3).
    original = sys.modules.pop('kenforma.ui.product_clear_dialog_base', None)
    try:
        import kenforma.ui.product_clear_dialog_base as base_mod
        assert dlg_mod.ClearDialogBase is not base_mod.ClearDialogBase
        dialog = _open_dialog(host)
        assert isinstance(dialog, base_mod.ClearDialogBase)
        assert type(dialog).__mro__[1] is base_mod.ClearDialogBase
    finally:
        _teardown(dialog)
        # Put the original base back before re-binding the dialog to it,
        # so later tests (and every other *_dialog module) see one class.
        # `import a.b as m` resolves through the package attribute, not
        # sys.modules, so both must point at the original module again.
        if original is not None:
            sys.modules['kenforma.ui.product_clear_dialog_base'] = original
            setattr(sys.modules['kenforma.ui'], 'product_clear_dialog_base', original)
        importlib.reload(sys.modules['kenforma.ui.product_inside_mate_dialog'])


@pytest.mark.xdist_group('app_chrome')
def test_not_facing_note_fits(qapp, tmp_path):
    from PyQt6.QtGui import QFont, QFontInfo, QFontMetrics
    from ._qt import shots_dir

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = InsideHost(source, assembly, file_path=dest)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    # application_stylesheet()'s `QWidget { font-size: 13px; }` overrides setFont.
    app.setStyleSheet('')
    dialog = _open_dialog(host)
    seen = {}
    try:
        dialog.show()
        _pump(qapp)
        note_text = _not_facing('+Z', LONG_INSTANCE, '+Z', LONG_INSTANCE)
        assert len(LONG_INSTANCE) == 40
        for font_spec in ('13px', '14pt'):
            probe = QFont(dialog.font())
            if font_spec.endswith('px'):
                probe.setPixelSize(int(font_spec[:-2]))
            else:
                probe.setPointSize(int(font_spec[:-2]))
            dialog.setFont(probe)
            dialog._note.setFont(probe)
            app.setFont(probe)
            dialog.set_status(note_text)
            _pump(qapp)
            dialog.resize(max(dialog.minimumWidth(), 1), max(dialog.height(), 1))
            _pump(qapp)
            _pin_not_facing_note_metrics(dialog, note_text, font_spec, seen)
            grabbed = dialog.grab()
            assert not grabbed.isNull()
            shot = Path(shots_dir(tmp_path)) / (
                f'inside-facing-not-facing-long-{font_spec}.png')
            grabbed.save(str(shot))
            assert shot.is_file() and shot.stat().st_size > 0
        _assert_14pt_metrics_grow(seen)
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        _teardown(dialog)
        _restore_app(app, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_not_facing_note_fits_mutants(qapp, tmp_path):
    from kenforma.ui.app import application_stylesheet

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = InsideHost(source, assembly, file_path=dest)
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    note_text = _not_facing('+Z', LONG_INSTANCE, '+Z', LONG_INSTANCE)
    killed = 0
    dialog = None

    def _shown():
        dlg = _open_dialog(host)
        dlg.show()
        _pump(qapp)
        return dlg

    def _after(dlg):
        _teardown(dlg)
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)

    try:
        # m1: leaked application stylesheet, not cleared.
        app.setStyleSheet(application_stylesheet())
        dialog = _shown()
        with pytest.raises(AssertionError):
            _probe_not_facing_fonts(dialog, app, qapp, note_text)
        killed += 1
        _after(dialog)
        dialog = None

        # m2: 14pt step keeps the 13px probe (no setPointSize(14)).
        app.setStyleSheet('')
        dialog = _shown()
        with pytest.raises(AssertionError):
            _probe_not_facing_fonts(
                dialog, app, qapp, note_text, apply_14pt=False)
        killed += 1
        _after(dialog)
        dialog = None

        # m3: wrap pin dies when the note does not wrap.
        app.setStyleSheet('')
        dialog = _shown()
        with pytest.raises(AssertionError):
            _probe_not_facing_fonts(
                dialog, app, qapp, note_text, wrap=False)
        killed += 1
        _after(dialog)
        dialog = None
        assert killed == 3
    finally:
        _teardown(dialog)
        _restore_app(app, sheet, palette, font, theme)
