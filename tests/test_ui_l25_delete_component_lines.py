"""
tests/test_ui_l25_delete_component_lines.py
==========================================
Delete Component… names the LINE of each unnamed mate that blocks it.

Copy / locator only. The write path is the shipped always-append
``asm.delete_instance`` (#3969). Qt-free pins run without a display.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.product_delete_component import (
    ADDED_LINE,
    ASSEMBLY_ONLY,
    CHECKPOINT_ENV,
    CONFIG_OVERRIDES,
    HAS_MATES,
    HAS_UNNAMED_MATES,
    IN_PATTERN,
    NEED_COMPONENT,
    NO_CACHE_ENV,
    NOT_WRITTEN,
    OBJECT_NAME,
    OK_TOOLTIP,
    TITLE,
    UNCHANGED,
    UNNAMED_AT_LINE,
    VERIFY_FAILED,
    apply_delete_component_to_window,
    attach_note_wrap,
    bind_delete_component,
    instance_rows,
    note_fn,
    strip_zwsp,
    unnamed_mate_lines,
)
from kenforma.ui.sketch_emit import SourceEdit

from .test_ui_l22_delete_component import (
    ADAPTER,
    BOX_B_CALL,
    BOX_B_LABEL,
    CMD_56,
    FORBIDDEN_REMEDY,
    LONG_INSTANCE,
    UNNAMED_BOX_B,
    ComponentHost,
    _click_combo_row,
    _empty_cache,
    _instance_names,
    _last_stmt,
    _load_assembly_file,
    _pump,
    _run,
    _status_text,
    _teardown,
    _write_stack,
)


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
UNNAMED_EXTRA = (
    "asm.mate_coincident(\n"
    "    box_b.face('+Y'),\n"
    "    box_a.face('+Y'),\n"
    ")\n"
)
UNNAMED_PHRASE = 'an unnamed coincident mate between box_a and box_b'
TWO_UNNAMED_EXTRA = (
    "asm.mate_coincident(\n"
    "    box_b.face('+Y'),\n"
    "    box_a.face('+Y'),\n"
    ")\n"
    "asm.mate_coincident(\n"
    "    box_b.face('-Y'),\n"
    "    box_a.face('-Y'),\n"
    ")\n"
)
NAMED_AND_UNNAMED_EXTRA = (
    "asm.mate_distance(\n"
    "    box_b.face('-Z'),\n"
    "    box_a.face('+Z'),\n"
    "    5.0 * mm,\n"
    "    name='gap',\n"
    ")\n"
    + UNNAMED_EXTRA
)
LOOP_UNNAMED_EXTRA = (
    "for _ in range(1):\n"
    "    asm.mate_coincident(\n"
    "        box_b.face('+Y'),\n"
    "        box_a.face('+Y'),\n"
    "    )\n"
)
FIXED_EXTRA = "asm.mate_fixed(box_b)\n"
COMPUTED_EXTRA = (
    "for i in range(1):\n"
    "    inst = asm.insert('box.kenforma', name=f'box_{i}')\n"
    "    inst.translate(0.0 * mm, 0.0 * mm, 160.0 * mm)\n"
    "asm.mate_coincident(\n"
    "    inst.face('+Y'),\n"
    "    box_a.face('+Y'),\n"
    ")\n"
)
REFUSAL_CONSTANTS = (
    ASSEMBLY_ONLY, NEED_COMPONENT, HAS_MATES, HAS_UNNAMED_MATES, IN_PATTERN,
    CONFIG_OVERRIDES, VERIFY_FAILED, NOT_WRITTEN, UNCHANGED,
)
FORBIDDEN_HELPERS = {'_refusal_ink', '_theme_colors', '_fit_note'}


def _drive_delete_component(window, qapp, monkeypatch, pick_name):
    """tests/test_ui_l22_delete_component.py's drive, with a failsafe that stops.

    Same steps and ``seen`` keys as the shared drive. Kept in this file so
    the l25 de-flake touches no other test file; the shared drive keeps the
    stock singleShot until #4113 lands.
    """
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.product_clear_dialog_base import (
        ClearDialogBase, ComboClearDialog,
    )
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
    QTest.keyClick(
        window._editor, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp)
    pal = window._command_palette
    seen = {'pal_visible': pal.isVisible()}
    QTest.keyClicks(pal._query, 'delete component')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_delete_component_dialog', None)
        if dlg is None:
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, ComboClearDialog) and widget.isVisible():
                    dlg = widget
                    break
        seen['is_base'] = isinstance(dlg, ClearDialogBase)
        if dlg is None:
            return
        combo = dlg._combos[0]
        seen['rows'] = [combo.itemText(i) for i in range(combo.count())]
        seen['data'] = [combo.itemData(i) for i in range(combo.count())]
        idx = seen['data'].index(pick_name)
        seen['start_index'] = combo.currentIndex()
        _click_combo_row(combo, idx, qapp)
        seen['label'] = combo.currentText()
        seen['note'] = strip_zwsp(dlg._note.text())
        seen['ok_enabled'] = dlg._ok.isEnabled()
        if dlg._ok.isEnabled():
            QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        else:
            dlg.reject()
        seen['committed'] = getattr(dlg, 'committed', None)

    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    return seen, runs, writes, loads


def _first_line_of(source: str, needle: str) -> int:
    for index, line in enumerate(source.splitlines(), 1):
        if needle in line:
            return index
    raise AssertionError(f'{needle!r} not in source')


def _all_lines_of(source: str, needle: str) -> tuple[int, ...]:
    found = tuple(
        index for index, line in enumerate(source.splitlines(), 1)
        if needle in line)
    if not found:
        raise AssertionError(f'{needle!r} not in source')
    return found


def _unnamed_note(name: str, *linenos: int, phrase: str = UNNAMED_PHRASE) -> str:
    mates = ', '.join(
        UNNAMED_AT_LINE.format(phrase=phrase, lineno=lineno)
        for lineno in linenos)
    return HAS_UNNAMED_MATES.format(name=name, mates=mates)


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
            str(tmp_path / 'l25_delete_component_lines.ini'),
            QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


def _combo_dialog(host):
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField

    dialog = ComboClearDialog(
        None,
        window=host,
        object_name=OBJECT_NAME,
        title=TITLE,
        fields=(ComboField(
            'Component', 'Component', lambda _s: instance_rows(host)),),
        note_fn=lambda sel: note_fn(
            sel,
            assembly=getattr(host._mate_result, 'assembly', None),
            source=getattr(host, '_source', ''),
        ),
        apply_fn=apply_delete_component_to_window,
        ok_tooltip=OK_TOOLTIP,
    )
    attach_note_wrap(dialog)
    return dialog


def _select_name(dialog, name: str) -> None:
    combo = dialog._combos[0]
    for index in range(combo.count()):
        if combo.itemData(index) == name:
            combo.setCurrentIndex(index)
            return
    raise AssertionError(f'{name!r} not in combo')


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


def _drop_stale_interference(window) -> None:
    """Bump the clash-check revision so a prior rebuild cannot steal status."""
    checker = getattr(window, '_interference_checker', None)
    invalidate = getattr(checker, 'invalidate', None)
    if callable(invalidate):
        invalidate()


def _string_constants(tree) -> list[str]:
    return [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


# ── Literals ──────────────────────────────────────────────────────────────────

class TestLiterals:
    def test_unnamed_copy_and_reopen_wording(self):
        assert HAS_UNNAMED_MATES == (
            '{name!r} is used by {mates}. Add name= to that mate line in the '
            'editor, or delete that mate line in the editor, then reopen '
            'Delete Component…')
        assert UNNAMED_AT_LINE == '{phrase} at line {lineno}'
        assert HAS_UNNAMED_MATES.endswith('then reopen Delete Component…')
        for text in REFUSAL_CONSTANTS:
            if text is ASSEMBLY_ONLY:
                assert not text.endswith('then reopen Delete Component…')
                continue
            assert text.endswith('then reopen Delete Component…')
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        blob = ' '.join(_string_constants(tree))
        for phrase in FORBIDDEN_REMEDY:
            assert phrase not in blob


class TestLocator:
    def test_one_unnamed_mate_line(self, tmp_path):
        dest, source = _write_stack(tmp_path, extra=UNNAMED_EXTRA)
        assembly = _run(source, str(dest))
        lineno = _first_line_of(source, 'asm.mate_coincident(')
        assert lineno == 15
        assert unnamed_mate_lines(source, assembly, 'box_b') == (lineno,)
        assert note_fn(('box_b',), assembly=assembly) == UNNAMED_BOX_B
        located = _unnamed_note('box_b', lineno)
        assert note_fn(('box_b',), assembly=assembly, source=source) == located
        assert located == UNNAMED_BOX_B.replace(
            'box_a and box_b', f'box_a and box_b at line {lineno}')

    def test_two_unnamed_mates_source_order(self, tmp_path):
        dest, source = _write_stack(tmp_path, extra=TWO_UNNAMED_EXTRA)
        assembly = _run(source, str(dest))
        lines = _all_lines_of(source, 'asm.mate_coincident(')
        assert lines == (15, 19)
        assert unnamed_mate_lines(source, assembly, 'box_b') == lines
        want = _unnamed_note('box_b', *lines)
        assert note_fn(('box_b',), assembly=assembly, source=source) == want

    def test_named_plus_unnamed_same_pair(self, tmp_path):
        dest, source = _write_stack(tmp_path, extra=NAMED_AND_UNNAMED_EXTRA)
        assembly = _run(source, str(dest))
        lineno = _first_line_of(source, 'asm.mate_coincident(')
        assert unnamed_mate_lines(source, assembly, 'box_b') == (lineno,)
        mates = f"'gap', {UNNAMED_AT_LINE.format(phrase=UNNAMED_PHRASE, lineno=lineno)}"
        want = HAS_UNNAMED_MATES.format(name='box_b', mates=mates)
        assert note_fn(('box_b',), assembly=assembly, source=source) == want

    def test_mate_inside_for_loop_is_unknown(self, tmp_path):
        dest, source = _write_stack(tmp_path, extra=LOOP_UNNAMED_EXTRA)
        assembly = _run(source, str(dest))
        assert unnamed_mate_lines(source, assembly, 'box_b') == (None,)
        assert note_fn(('box_b',), assembly=assembly, source=source) == UNNAMED_BOX_B

    def test_unnamed_on_one_instance(self, tmp_path):
        dest, source = _write_stack(tmp_path, extra=FIXED_EXTRA, third=False)
        assembly = _run(source, str(dest))
        for mate in assembly.mates:
            if str(getattr(mate, 'name', '') or '').strip() == 'box_b':
                mate.name = ''
        lineno = _first_line_of(source, 'asm.mate_fixed(')
        assert unnamed_mate_lines(source, assembly, 'box_b') == (lineno,)
        phrase = 'an unnamed fixed mate on box_b'
        want = HAS_UNNAMED_MATES.format(
            name='box_b',
            mates=UNNAMED_AT_LINE.format(phrase=phrase, lineno=lineno))
        assert note_fn(('box_b',), assembly=assembly, source=source) == want

    def test_syntax_error_keeps_shipped_phrase(self, tmp_path):
        dest, source = _write_stack(tmp_path, extra=UNNAMED_EXTRA)
        assembly = _run(source, str(dest))
        broken = source + ' this is not python {\n'
        assert unnamed_mate_lines(broken, assembly, 'box_b') == (None,)
        assert note_fn(('box_b',), assembly=assembly, source=broken) == UNNAMED_BOX_B

    def test_computed_instance_name_is_unknown(self, tmp_path):
        dest, source = _write_stack(tmp_path, extra=COMPUTED_EXTRA, third=False)
        assembly = _run(source, str(dest))
        assert 'box_0' in _instance_names(assembly)
        assert unnamed_mate_lines(source, assembly, 'box_0') == (None,)
        phrase = 'an unnamed coincident mate between box_a and box_0'
        want = HAS_UNNAMED_MATES.format(name='box_0', mates=phrase)
        assert note_fn(('box_0',), assembly=assembly, source=source) == want


class TestSharedBaseAst:
    def test_uses_combo_clear_dialog_and_no_local_helpers(self):
        for path in (ADAPTER, CMD_56):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & FORBIDDEN_HELPERS), (path.name, names & FORBIDDEN_HELPERS)
        adapter = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        classes = [node for node in adapter.body if isinstance(node, ast.ClassDef)]
        assert classes == []
        found = False
        for node in ast.walk(adapter):
            if (isinstance(node, ast.ImportFrom)
                    and node.module == 'kenforma.ui.product_clear_dialog_base'):
                names = {alias.name for alias in node.names}
                if {'ClearDialogBase', 'ComboClearDialog', 'ComboField',
                    'open_clear_dialog'} <= names:
                    found = True
        assert found is True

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
        assert 'closing' not in calls

    def test_note_and_apply_pass_source(self):
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        bind = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == 'bind_delete_component')
        note = next(
            node for node in ast.walk(bind)
            if isinstance(node, ast.FunctionDef) and node.name == '_note')
        apply = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == 'apply_delete_component_to_window')
        assert 'source=current_source(window)' in ast.unparse(note)
        assert 'source=source' in ast.unparse(apply)
        assert '_watch_editor_source(window, dialog)' in ast.unparse(bind)

    def test_watch_reconnects_note_on_text_changed(self):
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        watch = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == '_watch_editor_source')
        text = ast.unparse(watch)
        assert 'textChanged' in text
        assert 'timeout.connect' in text
        assert 'disconnect' in text
        assert '_refill_from' in text


class TestImportHygiene:
    def test_cmd_56_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_56_delete_component\n'
            'assert "kenforma.ui.product_clear_dialog_base" '
            'not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr


class TestCleanCacheRefusal:
    def test_unnamed_ok_refuses_without_runner(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path, extra=UNNAMED_EXTRA)
        assembly = _run(source, str(dest))
        host = ComponentHost(source, assembly, file_path=dest)
        lineno = _first_line_of(source, 'asm.mate_coincident(')
        want = _unnamed_note('box_b', lineno)
        constructed = []
        real_init = KenformaRunner.__init__

        def spy(self, *a, **k):
            constructed.append(1)
            return real_init(self, *a, **k)

        monkeypatch.setattr(KenformaRunner, '__init__', spy)
        env_before = dict(os.environ)
        before = host._source.encode()
        refused = apply_delete_component_to_window(host, ('box_b',))
        assert constructed == []
        assert isinstance(refused, Refusal)
        assert str(refused) == want
        assert str(refused) == note_fn(
            ('box_b',), assembly=assembly, source=source)
        assert host._source.encode() == before
        assert host.writes == []
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert CHECKPOINT_ENV not in os.environ or os.environ.get(
            CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)

    def test_verify_env_is_cache_off_checkpoints_off(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest, source = _write_stack(tmp_path)
        host = ComponentHost(source, _run(source, str(dest)), file_path=dest)
        monkeypatch.setenv(CHECKPOINT_ENV, '1')
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        seen = []
        real_run = KenformaRunner.run

        def spy_run(self, path, *a, **k):
            seen.append((
                os.environ.get(CHECKPOINT_ENV),
                os.environ.get(NO_CACHE_ENV),
            ))
            return real_run(self, path, *a, **k)

        monkeypatch.setattr(KenformaRunner, 'run', spy_run)
        env_before = dict(os.environ)
        edit = apply_delete_component_to_window(host, ('box_b',))
        assert isinstance(edit, SourceEdit), edit
        assert seen, 'verify never called the runner'
        assert seen[-1] == ('0', '1')
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert NO_CACHE_ENV not in os.environ


@pytest.mark.xdist_group('app_chrome')
def test_open_dialog_insert_lines_updates_note(
        window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QDialog

    dest, _source = _write_stack(tmp_path, extra=UNNAMED_EXTRA)
    _load_assembly_file(window, qapp, dest)
    lineno = _first_line_of(window._editor.text(), 'asm.mate_coincident(')
    assert lineno == 15
    want_open = _unnamed_note('box_b', 15)
    want_moved = _unnamed_note('box_b', 18)
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
    dialog = bind_delete_component(window)()
    try:
        _select_name(dialog, 'box_b')
        _pump(qapp)
        live = strip_zwsp(dialog._note.text())
        assert live == want_open
        assert dialog._ok.isEnabled() is False
        window._editor.setText('# a\n# b\n# c\n' + window._editor.text())
        _pump(qapp)
        assert _first_line_of(
            window._editor.text(), 'asm.mate_coincident(') == 18
        live = strip_zwsp(dialog._note.text())
        assert live == want_moved
        assert 'at line 18' in live
        assert 'at line 15' not in live
        assert dialog._ok.isEnabled() is False
        dialog.reject()
    finally:
        _teardown(dialog, window)


@pytest.mark.xdist_group('app_chrome')
def test_live_note_matches_refusal(qapp, tmp_path, monkeypatch):
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase

    _empty_cache(tmp_path, monkeypatch)
    dest, source = _write_stack(tmp_path, extra=UNNAMED_EXTRA)
    assembly = _run(source, str(dest))
    host = ComponentHost(source, assembly, file_path=dest)
    lineno = _first_line_of(source, 'asm.mate_coincident(')
    want = _unnamed_note('box_b', lineno)
    dialog = _combo_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        _select_name(dialog, 'box_b')
        _pump(qapp)
        live = strip_zwsp(dialog._note.text())
        assert live == want
        assert dialog._ok.isEnabled() is False
        env_before = dict(os.environ)
        refused = apply_delete_component_to_window(host, ('box_b',))
        assert isinstance(refused, Refusal)
        assert str(refused) == live
        assert host.writes == []
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(dialog, ClearDialogBase)
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_success_e2e_names_unnamed_mate_line(
        window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QDialog
    from ._qt import shots_dir
    from ._ui_auto_off_no_save import count_saves
    from ._ui_window import focus_for_keys, present_active

    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        _empty_cache(tmp_path, monkeypatch)
    dest, source = _write_stack(tmp_path, extra=UNNAMED_EXTRA)
    _load_assembly_file(window, qapp, dest)
    lineno = _first_line_of(window._editor.text(), 'asm.mate_coincident(')
    assert lineno == 15
    want = _unnamed_note('box_b', lineno)
    before = window._editor.text()
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    seen, _runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    assert BOX_B_LABEL in seen.get('rows', ())
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    assert window._editor.text() == before

    # Show, not exec: on main this exec() only returned when the first
    # drive's leftover 8 s failsafe rejected it. Same stub as
    # test_open_dialog_insert_lines_updates_note, scoped to this open.
    with monkeypatch.context() as patch:
        patch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])
        dialog = bind_delete_component(window)()
    try:
        _select_name(dialog, 'box_b')
        _pump(qapp)
        assert strip_zwsp(dialog._note.text()) == want
        shot = Path(shots_dir(tmp_path)) / (
            f'delete-component-unnamed-at-line-{cache}.png')
        dialog.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        dialog.reject()
    finally:
        _teardown(dialog, window)

    named = source.replace(
        "    box_a.face('+Y'),\n)",
        "    box_a.face('+Y'),\n    name='pin',\n)",
    )
    window._replace_feature_source(named, label='name pin')
    window._run_now_after_edit()
    _drop_stale_interference(window)
    _pump(qapp)
    seen, _runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    pin_note = HAS_MATES.format(name='box_b', mates="'pin'")
    assert seen.get('note') == pin_note
    assert seen.get('ok_enabled') is False
    assert writes == []

    cleaned = named.replace(
        "asm.mate_coincident(\n"
        "    box_b.face('+Y'),\n"
        "    box_a.face('+Y'),\n"
        "    name='pin',\n"
        ")\n",
        '',
    )
    window._replace_feature_source(cleaned, label='drop unnamed mate')
    window._run_now_after_edit()
    _drop_stale_interference(window)
    _pump(qapp)
    seen, runs, writes, _loads = _drive_delete_component(
        window, qapp, monkeypatch, 'box_b')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    text = window._editor.text()
    assert _last_stmt(text) == BOX_B_CALL
    rebuilt = window._mate_result.assembly
    assert _instance_names(rebuilt) == ['box_a', 'box_c']
    call_line = len(text.splitlines())
    assert _status_text(window) == ADDED_LINE.format(
        call=BOX_B_CALL, lineno=call_line)
    assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
    assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
    assert saves == []
    assert len(runs) == 1
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == cleaned.encode()
    assert _instance_names(window._mate_result.assembly) == [
        'box_a', 'box_b', 'box_c']


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,size', [('px', 13), ('pt', 14)])
def test_two_unnamed_long_name_note_fits(qapp, tmp_path, kind, size):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QFontMetrics
    from ._qt import shots_dir

    extra = (
        f"{LONG_INSTANCE} = asm.insert('box.kenforma', name={LONG_INSTANCE!r})\n"
        f"{LONG_INSTANCE}.translate(0.0 * mm, 80.0 * mm, 0.0 * mm)\n"
        f"asm.mate_coincident(\n"
        f"    {LONG_INSTANCE}.face('+Y'),\n"
        f"    box_a.face('+Y'),\n"
        f")\n"
        f"asm.mate_coincident(\n"
        f"    {LONG_INSTANCE}.face('-Y'),\n"
        f"    box_a.face('-Y'),\n"
        f")\n"
    )
    dest, source = _write_stack(tmp_path, extra=extra)
    assembly = _run(source, str(dest))
    host = ComponentHost(source, assembly, file_path=dest)
    lines = _all_lines_of(source, 'asm.mate_coincident(')
    phrase = f'an unnamed coincident mate between box_a and {LONG_INSTANCE}'
    want = HAS_UNNAMED_MATES.format(
        name=LONG_INSTANCE,
        mates=', '.join(
            UNNAMED_AT_LINE.format(phrase=phrase, lineno=lineno)
            for lineno in lines))
    assert len(LONG_INSTANCE) == 40
    app = qapp
    sheet, palette, font, theme = _snapshot_app(app)
    dialog = _combo_dialog(host)
    try:
        probe = QFont(dialog.font())
        if kind == 'px':
            probe.setPixelSize(size)
        else:
            probe.setPointSize(size)
        dialog.setFont(probe)
        dialog._note.setFont(probe)
        app.setFont(probe)
        dialog.show()
        _pump(qapp)
        _select_name(dialog, LONG_INSTANCE)
        _pump(qapp)
        note = dialog._note
        shown = note.text()
        assert strip_zwsp(shown) == want
        assert '\u200b' in shown
        assert '\u200b' not in dialog.last_error
        assert '\u200b' not in note.toolTip()
        dialog.resize(max(dialog.minimumWidth(), 1), max(dialog.height(), 1))
        _pump(qapp)
        span = max(int(note.width()), 1)
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignTop)
        bounds = QFontMetrics(note.font()).boundingRect(
            0, 0, span, 10000, flags, shown)
        hfw = note.heightForWidth(span)
        assert note.height() >= max(int(hfw or 0), int(bounds.height()))
        shot = Path(shots_dir(tmp_path)) / (
            f'delete-component-unnamed-long-{kind}{size}.png')
        dialog.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        _restore_app(app, sheet, palette, font, theme)
        _assert_app_unchanged(app, sheet, palette, font, theme)
    finally:
        _teardown(dialog)
        _restore_app(app, sheet, palette, font, theme)


def _live_failsafes(app):
    from PyQt6.QtCore import QTimer

    return [
        timer for timer in app.findChildren(QTimer, 'e2e_dialog_failsafe')
        if timer.isActive()
    ]


def _watch_failsafe(qapp, monkeypatch, run_drive):
    """Run one drive and watch its reject() failsafe.

    Returns the drive's result, whether a stoppable failsafe was live
    while the drive ran, and the stock singleShot failsafes it armed.
    """
    from PyQt6.QtCore import QTimer

    stock = []
    real = QTimer.singleShot

    def single_shot(msec, *args, **kwargs):
        if args and getattr(args[-1], '__name__', '') == 'failsafe':
            stock.append(msec)
        return real(msec, *args, **kwargs)

    live = []
    probe = QTimer()
    probe.timeout.connect(lambda: live.append(bool(_live_failsafes(qapp))))
    with monkeypatch.context() as patch:
        patch.setattr(QTimer, 'singleShot', staticmethod(single_shot))
        probe.start(5)
        try:
            result = run_drive()
        finally:
            probe.stop()
    return result, any(live), stock


@pytest.mark.xdist_group('app_chrome')
def test_a_finished_drive_leaves_no_failsafe_armed(
        window, qapp, tmp_path, monkeypatch):
    """The drive's 8 s reject() failsafe stops when the drive returns.

    hw quick on #4167, #4171 and #4174: the stock
    ``QTimer.singleShot(8000, failsafe)`` from one e2e drive fired inside
    the next e2e test on the worker and rejected its palette or dialog
    (``test_success_e2e_names_unnamed_mate_line[cache_off]``). The failsafe must still be live while the drive runs.
    """
    dest, _source = _write_stack(tmp_path, extra=UNNAMED_EXTRA)
    _load_assembly_file(window, qapp, dest)
    (seen, *_rest), live, stock = _watch_failsafe(
        qapp, monkeypatch,
        lambda: _drive_delete_component(
            window, qapp, monkeypatch, 'box_b'))
    assert seen.get('pal_visible') and 'failsafe' not in seen
    assert stock == []
    assert live is True
    assert _live_failsafes(qapp) == []
