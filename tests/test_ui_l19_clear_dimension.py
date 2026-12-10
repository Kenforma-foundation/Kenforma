"""
tests/test_ui_l19_clear_dimension.py
====================================
Ctrl+K Clear Dimension… — discovery, emit, shared ComboClearDialog,
rebuild seam.

Always-append ``part.clear_dimension`` at end of script. Qt-free pins
run without a display. Real-window e2e uses Ctrl+K / OK / Ctrl+Z.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.geometry.dimension import DeclaredDimension, DimensionKind
from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    CommandSpec,
    filter_commands,
    spec_is_enabled,
    spec_should_grey,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_clear_dimension import (
    CTX,
    GROUP,
    KEY_CLEAR_DIMENSION,
    KEYWORDS,
    NEED_DIMENSION,
    OBJECT_NAME,
    OK_TOOLTIP,
    PART_ONLY,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    ClearDimensionChoice,
    also_clears_note,
    apply_clear_dimension_to_window,
    bind_clear_dimension,
    clear_dimension_command_enabled,
    clear_dimension_disabled_reason,
    dimension_row_label,
    dimension_rows,
    emit_clear_dimension_call,
    note_fn,
    plan_clear_dimension,
    preflight_clear_dimension,
    unwrap_choice,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_49 = UI / 'product_commands' / 'cmd_49_clear_dimension.py'
CLEAR_DIM = UI / 'product_clear_dimension.py'
RUNNER_SEAM_ERROR = 'Execution error: l19 dimension boom'
DIAMETER_CALL = "part.clear_dimension('Cut1.wall', 'diameter')"
P_CALL = "p.clear_dimension('Cut1.wall', 'diameter')"
ALSO_CLEARS_LEFT_TOP = 'Also clears: Baseline — Box.left, Box.top.'
DIAMETER_ROW_PREFIX = 'Diameter — Cut1.wall'

BOX_HEAD = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def box_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(box_profile, depth=side, name='Box')
"""

CUT_BLOCK = """\
top_face = part.offset_plane(part.XY_plane, offset=side)

@part.sketch(top_face)
def cut_profile(sk):
    centre = sk.point(20.0 * mm, 20.0 * mm, name='cut_centre')
    sk.circle(centre, radius=8.0 * mm, name='through_cut')
    return sk

part.cut_extrude(cut_profile, depth=side + 1.0 * mm, name='Cut1')
"""

BOX_SOURCE = BOX_HEAD + CUT_BLOCK + (
    "part.named_face('Box.top').dimension("
    "DimensionKind.LINEAR, 20, to='Box.bottom')\n"
    "part.named_face('Cut1.wall').dimension(DimensionKind.DIAMETER, 16)\n"
)

BARE_SOURCE = BOX_HEAD

P_SOURCE = BOX_SOURCE.replace('part = Part(', 'p = Part(').replace(
    'part.', 'p.')

FOR_LOOP_SOURCE = BOX_HEAD + (
    "part.named_face('Box.top').dimension("
    "DimensionKind.LINEAR, 20, to='Box.bottom')\n"
    "for other in ('Box.side_0',):\n"
    "    part.named_face('Box.top').dimension("
    "DimensionKind.LINEAR, 20, to=other)\n"
)

BASELINE_SOURCE = BOX_HEAD + (
    "part.named_face('Box.side_0').dimension("
    "DimensionKind.BASELINE, 20, to='Box.bottom')\n"
    "part.named_face('Box.side_0').dimension("
    "DimensionKind.BASELINE, 20, to='Box.top')\n"
)


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _ok_result(*, part=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        part=part,
        errors=list(errors),
    )


def _status_text(window) -> str:
    bar = getattr(window, '_statusbar', None)
    label = getattr(bar, '_msg_label', None) if bar is not None else None
    raw = str(label.text() or '') if label is not None else ''
    if raw.startswith('✗ ') or raw.startswith('✓ '):
        return raw[2:]
    return raw


def _teardown(dialog, window=None) -> None:
    from ._ui_window import teardown_dialog
    teardown_dialog(dialog, window)


def _pump(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


def _click_combo_row(combo, index, qapp):
    """Select ``index`` with a real click on the combo popup view."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    combo.setFocus()
    _pump(qapp, 2)
    combo.showPopup()
    view = None
    for _ in range(24):
        qapp.processEvents()
        view = combo.view()
        if view is not None and view.isVisible():
            break
    assert view is not None and view.isVisible(), 'combo popup did not open'
    model_index = combo.model().index(index, combo.modelColumn())
    view.scrollTo(model_index)
    _pump(qapp, 2)
    rect = view.visualRect(model_index)
    QTest.mouseClick(
        view.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        rect.center(),
    )
    _pump(qapp, 6)
    assert combo.currentIndex() == index, (
        combo.currentIndex(), index, combo.currentText())


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(f'no row {key!r}')


def _last_stmt(text: str) -> str:
    lines = [line for line in text.strip().split('\n') if line.strip()]
    return lines[-1] if lines else ''


def _choice_for(part, face_id: str, kind: str) -> ClearDimensionChoice:
    for _label, choice in dimension_rows(part):
        if choice.face_id == face_id and choice.kind == kind:
            return choice
    raise AssertionError(f'no row {kind} {face_id}')


def _baseline_part():
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem

    part = Part(
        name='box',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    part._dimensions = [
        DeclaredDimension(
            kind=DimensionKind.BASELINE,
            face_ids=('Box.left', 'Box.bottom'),
            nominal=20.0),
        DeclaredDimension(
            kind=DimensionKind.BASELINE,
            face_ids=('Box.left', 'Box.top'),
            nominal=20.0),
    ]
    return part


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


class ClearHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = BOX_SOURCE, part=None):
        self._source = source
        self._part = part if part is not None else _run(source)
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
        messages, errors = [], []
        self._statusbar = SimpleNamespace(
            errors=errors,
            messages=messages,
            show_error=lambda m: errors.append(m),
            show_message=lambda m, **k: messages.append(m),
        )
        self._mate_result = None
        self._dirty = False
        self._file_path = None

    def _replace_feature_source(self, after, *, label):
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        result = KenformaRunner().run_source(self._source)
        if not result.success or result.part is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._part = result.part
        self._last_part = result.part
        return result

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._part = _run(self._source)
        self._last_part = self._part
        return command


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
            str(tmp_path / 'l19.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


def _load_part(window, qapp, tmp_path, source, name='box.kenforma'):
    dest = tmp_path / name
    dest.write_text(source, encoding='utf-8')
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if getattr(window, '_last_part', None) is None:
        window._run_now_after_edit()
        _pump(qapp)
    return dest


class TestLiterals:
    def test_spec_constants(self):
        assert KEY_CLEAR_DIMENSION == 'clear_dimension'
        assert TITLE == 'Clear Dimension…'
        assert KEYWORDS == (
            'clear dimension', 'remove dimension', 'delete dimension',
            'undeclare dimension', 'mbd dimension',
        )
        assert GROUP == 'Annotate' and CTX == 'part'
        assert OBJECT_NAME == 'clearDimensionDialog'
        assert OK_TOOLTIP == 'Clear the selected dimension and rebuild.'
        assert PART_ONLY == (
            'Clear Dimension works on a part. Open the part file that '
            'declares the dimension.')
        assert NEED_DIMENSION == (
            'This part has no declared dimensions. Declare one first: '
            'right-click a named face and choose Declare dimension…, '
            'or press Ctrl+K and type Declare dimension.')
        assert VERIFY_FAILED == (
            'The dimension is still declared after {line!r} at line '
            '{lineno}. The edit was rolled back. Delete the declaration '
            'by hand in the editor, or press OK to try again.')
        assert UNCHANGED == (
            'The dimension was not cleared: {error} (line {lineno}). '
            'Fix that line, then press OK again.')
        assert 'Delete the declaration by hand' in VERIFY_FAILED
        assert emit_clear_dimension_call('Cut1.wall', 'diameter') == DIAMETER_CALL
        assert emit_clear_dimension_call(
            'Cut1.wall', 'diameter', host='p') == P_CALL


class TestDiscovery:
    def test_exactly_one_clear_dimension_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'clear_dimension']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == 'Annotate'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_49_clear_dimension')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        assert filter_commands('remove dimension', specs)[0].title == TITLE
        assert filter_commands('delete dimension', specs)[0].title == TITLE
        ours = next(s for s in specs if s.key == KEY_CLEAR_DIMENSION)
        recent = CommandSpec(
            'clear_recent', 'Clear Recent', ('clear recent',), group='File')
        ranked = [c.title for c in filter_commands('clear dimension', (ours, recent))]
        assert ranked[0] == TITLE


def test_hidden_in_assembly_and_drawing():
    from kenforma.ui.command_palette import bind_catalog

    drawing = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY_CLEAR_DIMENSION for row in drawing)
    assembly_window = SimpleNamespace(
        _mate_result=SimpleNamespace(assembly=object()),
        _last_part=object(),
        _file_path=None,
    )
    assembly = bind_catalog(assembly_window, context='assembly')
    rows = [row for row in assembly if row.spec.key == KEY_CLEAR_DIMENSION]
    if rows:
        assert spec_should_grey(rows[0].spec, assembly_window) is True
        assert clear_dimension_disabled_reason(assembly_window) == PART_ONLY


class TestGreyRows:
    def test_part_only_need_dimension_and_ready(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
        )
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(),
            _file_path=SimpleNamespace(suffix='.kendraw'))
        missing = SimpleNamespace(_last_part=None, _mate_result=None)
        bare = SimpleNamespace(_last_part=_run(BARE_SOURCE), _mate_result=None)
        ready = SimpleNamespace(_last_part=_run(BOX_SOURCE), _mate_result=None)
        assert clear_dimension_disabled_reason(None) == PART_ONLY
        assert clear_dimension_disabled_reason(assembly) == PART_ONLY
        assert clear_dimension_disabled_reason(drawing) == PART_ONLY
        assert clear_dimension_disabled_reason(missing) == NEED_DIMENSION
        assert clear_dimension_disabled_reason(bare) == NEED_DIMENSION
        assert clear_dimension_disabled_reason(ready) == ''
        assert clear_dimension_command_enabled(ready) is True
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY_CLEAR_DIMENSION)
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, bare) is True
        assert spec_should_grey(cmd.spec, ready) is False


@pytest.mark.xdist_group('app_chrome')
def test_need_dimension_names_live_declare_action(window, qapp, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor
    from PyQt6.QtTest import QTest

    declare = next(s for s in COMMAND_REGISTRY if s.key == 'declare_dimension')
    assert declare.title == 'Declare dimension…'
    assert declare.title in NEED_DIMENSION
    assert NEED_DIMENSION == (
        'This part has no declared dimensions. Declare one first: '
        'right-click a named face and choose Declare dimension…, '
        'or press Ctrl+K and type Declare dimension.')
    _load_part(window, qapp, tmp_path, BARE_SOURCE)
    assert window._last_part.named_face('Box.top').identifier == 'Box.top'
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'declare dimension')
    _pump(qapp)
    assert pal.visible_titles()[0] == declare.title
    item, row = _row_item(pal, 'declare_dimension')
    assert spec_is_enabled(row.spec, window) is True
    assert spec_should_grey(row.spec, window) is False
    assert item.foreground().color() != QColor(Qt.GlobalColor.gray)
    pal.hide()


class TestEmit:
    def test_appended_line_and_part_variable(self):
        part = _run(BOX_SOURCE)
        labels = [row[0] for row in dimension_rows(part)]
        assert labels[-1].startswith(DIAMETER_ROW_PREFIX)
        assert 'Linear — Box.top (with Box.bottom) 20' in labels
        linear = part.dimensions[0]
        assert dimension_row_label(linear, 'Box.top') == (
            'Linear — Box.top (with Box.bottom) 20')
        choice = _choice_for(part, 'Cut1.wall', 'diameter')
        edit = plan_clear_dimension(BOX_SOURCE, choice)
        assert isinstance(edit, SourceEdit), edit
        assert edit.text.count(DIAMETER_CALL) == 1
        assert _last_stmt(edit.text) == DIAMETER_CALL
        rebuilt = KenformaRunner().run_source(edit.text)
        assert [d.kind.value for d in rebuilt.part.dimensions] == ['linear']

        p_edit = plan_clear_dimension(P_SOURCE, choice)
        assert isinstance(p_edit, SourceEdit), p_edit
        assert _last_stmt(p_edit.text) == P_CALL
        assert p_edit.text.count(P_CALL) == 1

    def test_redeclaration_end_append_wins(self):
        part = _run(FOR_LOOP_SOURCE)
        assert len(part.dimensions) == 2
        choice = _choice_for(part, 'Box.top', 'linear')
        edit = plan_clear_dimension(FOR_LOOP_SOURCE, choice)
        rebuilt = KenformaRunner().run_source(edit.text)
        assert list(rebuilt.part.dimensions) == []
        assert "dimension(DimensionKind.LINEAR, 20, to='Box.bottom')" in edit.text
        assert "for other in ('Box.side_0',):" in edit.text
        assert _last_stmt(edit.text) == (
            "part.clear_dimension('Box.top', 'linear')")


class TestAlsoClears:
    def test_note_fn_two_baselines_sharing_left(self):
        part = _baseline_part()
        choice = next(
            ch for _lab, ch in dimension_rows(part)
            if ch.face_id == 'Box.left'
            and ch.face_ids == ('Box.left', 'Box.bottom'))
        assert also_clears_note(part, (choice,)) == ALSO_CLEARS_LEFT_TOP
        assert note_fn((choice,), part=part) == ALSO_CLEARS_LEFT_TOP
        clone = part
        clone.clear_dimension(choice.face_id, choice.kind)
        assert [(d.kind.value, d.face_ids) for d in clone.dimensions] == []

    def test_both_baselines_gone_after_apply(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        host = ClearHost(BASELINE_SOURCE)
        choice = _choice_for(host._last_part, 'Box.side_0', 'baseline')
        assert also_clears_note(host._last_part, (choice,)).startswith('Also clears:')
        before = host._source.encode()
        edit = apply_clear_dimension_to_window(host, (choice,))
        assert isinstance(edit, SourceEdit), edit
        assert list(host._last_part.dimensions) == []
        host.undo()
        assert host._source.encode() == before
        assert len(host._last_part.dimensions) == 2


class TestSharedBaseAst:
    def test_no_local_dialog_helpers(self):
        forbidden = {
            '_refusal_ink', '_theme_colors', '_fit_note', 'ElidedComboBox',
        }
        for path in (CLEAR_DIM, CMD_49):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.ClassDef,
                                     ast.AsyncFunctionDef))
            }
            assert not (names & forbidden), (path.name, names & forbidden)
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    bases = ' '.join(ast.unparse(base) for base in node.bases)
                    assert 'QDialog' not in bases
            top = [
                node.module for node in tree.body
                if isinstance(node, ast.ImportFrom)
            ]
            assert 'kenforma.ui.product_clear_dialog_base' not in top
            assert 'kenforma.runner' not in top
        cmd_tree = ast.parse(CMD_49.read_text(encoding='utf-8'))
        found = False
        for node in ast.walk(cmd_tree):
            if (isinstance(node, ast.ImportFrom)
                    and node.module == 'kenforma.ui.product_clear_dialog_base'):
                names = {alias.name for alias in node.names}
                if {'ComboClearDialog', 'open_clear_dialog'} <= names:
                    found = True
        assert found is True


class TestImportHygiene:
    def test_cmd_49_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_49_clear_dimension\n'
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

    def test_bind_does_not_import_dialog(self, monkeypatch):
        monkeypatch.delitem(sys.modules, 'kenforma.ui.product_clear_dialog_base', raising=False)
        trigger = bind_clear_dimension(SimpleNamespace())
        assert callable(trigger)
        assert 'kenforma.ui.product_clear_dialog_base' not in sys.modules


class TestPreflightAndVerify:
    def test_preflight_deepcopy_not_export(self):
        part = _run(BOX_SOURCE)
        choice = _choice_for(part, 'Cut1.wall', 'diameter')
        before = [d.kind.value for d in part.dimensions]
        assert preflight_clear_dimension(part, choice) == ''
        assert [d.kind.value for d in part.dimensions] == before == [
            'linear', 'diameter']
        tree = ast.parse(CLEAR_DIM.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('kenforma.export')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('kenforma.export')

    def test_verify_failed_rolls_back(self, tmp_path, monkeypatch):
        from kenforma.part import Part

        _empty_cache(tmp_path, monkeypatch)
        host = ClearHost(BOX_SOURCE)
        before = host._source
        choice = _choice_for(host._last_part, 'Cut1.wall', 'diameter')
        planned = plan_clear_dimension(BOX_SOURCE, choice)
        real_run = KenformaRunner.run_source
        real_clear = Part.clear_dimension

        def run_with_noop(self, source, *a, **k):
            Part.clear_dimension = lambda *x, **y: None
            try:
                return real_run(self, source, *a, **k)
            finally:
                Part.clear_dimension = real_clear

        monkeypatch.setattr(KenformaRunner, 'run_source', run_with_noop)
        env_before = dict(os.environ)
        refused = apply_clear_dimension_to_window(host, (choice,))
        assert os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == env_before.get(
            'KENFORMA_FEATURE_CHECKPOINTS')
        assert isinstance(refused, Refusal)
        want = VERIFY_FAILED.format(line=DIAMETER_CALL, lineno=planned.call_line)
        assert str(refused) == want
        assert host._source.encode() == before.encode()

    def test_failed_rebuild_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        host = ClearHost(BOX_SOURCE)
        before = host._source.encode()
        choice = _choice_for(host._last_part, 'Cut1.wall', 'diameter')
        planned = plan_clear_dimension(BOX_SOURCE, choice)

        def boom():
            raise ValueError(RUNNER_SEAM_ERROR)

        host._run_now_after_edit = boom
        env_before = dict(os.environ)
        refused = apply_clear_dimension_to_window(host, (choice,))
        assert CHECKPOINT_UNCHANGED(env_before)
        assert isinstance(refused, Refusal)
        assert str(refused) == UNCHANGED.format(
            error=RUNNER_SEAM_ERROR, lineno=planned.call_line)
        assert host._source.encode() == before

    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
        host = ClearHost(BOX_SOURCE)
        choice = _choice_for(host._last_part, 'Cut1.wall', 'diameter')
        assert 'KENFORMA_FEATURE_CHECKPOINTS' not in os.environ
        edit = apply_clear_dimension_to_window(host, (choice,))
        assert isinstance(edit, SourceEdit), edit
        assert 'KENFORMA_FEATURE_CHECKPOINTS' not in os.environ


def CHECKPOINT_UNCHANGED(before: dict) -> bool:
    return os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == before.get(
        'KENFORMA_FEATURE_CHECKPOINTS')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('dpi', [96, 120])
def test_need_dimension_grey_row_fits_at_520px_12px(
        window, qapp, tmp_path, monkeypatch, dpi):
    from PyQt6.QtGui import QFont, QFontMetrics, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    monkeypatch.setenv('QT_FONT_DPI', str(dpi))
    _clear_product_command_cache()
    app = qapp
    app.setPalette(app.style().standardPalette())
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    pal = None
    try:
        window._last_part = _run(BARE_SOURCE)
        window._mate_result = None
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        font = QFont(pal._list.font())
        font.setPixelSize(12)
        pal._list.setFont(font)
        pal._query.setText('clear dimension')
        _pump(qapp)
        item, _row = _row_item(pal, KEY_CLEAR_DIMENSION)
        assert item.toolTip() == NEED_DIMENSION
        full = f'{TITLE}    {NEED_DIMENSION}'
        metrics = QFontMetrics(pal._list.font())
        available = pal._row_text_available_width()
        shown = item.text()
        if metrics.horizontalAdvance(full) <= available:
            assert shown == full
        else:
            assert metrics.horizontalAdvance(full) > available
            assert shown.endswith('…') or shown.endswith('...')
        shot = Path(shots_dir(tmp_path)) / f'clear-dimension-palette-520-12px-{dpi}.png'
        pal.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
    finally:
        if pal is not None:
            pal.hide()
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_success_e2e(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog
    from ._qt import shots_dir
    from ._ui_auto_off_no_save import count_saves
    from ._ui_window import focus_for_keys, present_active

    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        monkeypatch.delenv('KENFORMA_BREP_CACHE_DIR', raising=False)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
        _empty_cache(tmp_path, monkeypatch)
    _load_part(window, qapp, tmp_path, BOX_SOURCE)
    assert [d.kind.value for d in window._last_part.dimensions] == [
        'linear', 'diameter']
    before = window._editor.text()
    runs, writes, loads = [], [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1]
    )
    real_load = window._viewport.load_part
    window._viewport.load_part = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'clear dimension')
    _pump(qapp)
    assert pal.visible_titles()[0] == TITLE
    seen = {}

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_clear_dimension_dialog', None)
        if dlg is None:
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, ComboClearDialog) and widget.isVisible():
                    dlg = widget
                    break
        seen['dlg'] = type(dlg).__name__ if dlg is not None else None
        seen['is_combo'] = isinstance(dlg, ComboClearDialog)
        if dlg is None:
            return
        combo = dlg._combos[0]
        seen['rows'] = [combo.itemText(i) for i in range(combo.count())]
        for index in range(combo.count()):
            if combo.itemText(index).startswith(DIAMETER_ROW_PREFIX):
                combo.setCurrentIndex(index)
                break
        seen['label'] = combo.currentText()
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        seen['committed'] = dlg.committed
        shot = Path(shots_dir(tmp_path)) / f'clear-dimension-dialog-{cache}.png'
        # dialog may already have closed; grab the window instead
        window.grab().save(str(shot))
        seen['shot'] = str(shot)

    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    assert seen.get('is_combo') is True and 'failsafe' not in seen
    assert any(row.startswith(DIAMETER_ROW_PREFIX) for row in seen.get('rows', ()))
    assert seen['label'].startswith(DIAMETER_ROW_PREFIX)
    assert seen['committed'] is True
    assert len(writes) == 1 and len(runs) == 1 and len(loads) == 1
    assert saves == []
    text = window._editor.text()
    assert DIAMETER_CALL in text and _last_stmt(text) == DIAMETER_CALL
    assert [d.kind.value for d in window._last_part.dimensions] == ['linear']
    call_line = len(text.splitlines())
    assert _status_text(window) == (
        f'Added {DIAMETER_CALL} at line {call_line}.')
    assert os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == env_before.get(
        'KENFORMA_FEATURE_CHECKPOINTS')
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    kinds = [d.kind.value for d in window._last_part.dimensions]
    assert kinds == ['linear', 'diameter']


@pytest.mark.xdist_group('app_chrome')
def test_also_clears_dialog_ok(window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtGui import QFont, QPalette
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    from kenforma.ui.product_clear_dialog_base import (
        ComboClearDialog, refusal_ink, theme_colors,
    )
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    _empty_cache(tmp_path, monkeypatch)
    _load_part(window, qapp, tmp_path, BASELINE_SOURCE, name='base.kenforma')
    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'clear dimension')
    _pump(qapp)
    assert pal.visible_titles()[0] == TITLE
    seen = {}

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_clear_dimension_dialog', None)
        if dlg is None:
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, ComboClearDialog) and widget.isVisible():
                    dlg = widget
                    break
        seen['dlg'] = type(dlg).__name__ if dlg is not None else None
        seen['is_combo'] = isinstance(dlg, ComboClearDialog)
        if dlg is None:
            return
        combo = dlg._combos[0]
        target = None
        for index in range(combo.count()):
            choice = unwrap_choice((combo.itemData(index),))
            if (choice is not None and choice.face_id == 'Box.side_0'
                    and choice.face_ids[-1] == 'Box.bottom'):
                target = index
                break
        assert target is not None, [combo.itemText(i) for i in range(combo.count())]
        _click_combo_row(combo, target, qapp)
        note = dlg._note
        seen['note'] = note.text()
        seen['ok'] = dlg._ok.isEnabled()
        seen['sheet'] = note.styleSheet()
        seen['informational'] = bool(getattr(dlg, '_note_informational', False))
        seen['ink'] = refusal_ink(dlg).name()
        seen['subtext'] = theme_colors()['subtext']
        seen['weight'] = int(QFont(note.font()).weight())
        shot = Path(shots_dir(tmp_path)) / 'clear-dimension-also-clears.png'
        dlg.grab().save(str(shot))
        seen['shot'] = shot.is_file() and shot.stat().st_size > 0
        assert dlg._ok.isEnabled() is True
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        seen['committed'] = dlg.committed
        seen['error'] = dlg.last_error

    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 24)
    try:
        assert seen.get('is_combo') is True and 'failsafe' not in seen
        assert seen.get('note', '').startswith('Also clears:')
        assert seen.get('ok') is True
        assert seen.get('informational') is True
        sheet = (seen.get('sheet') or '').lower()
        ink = (seen.get('ink') or '').lower()
        sub = (seen.get('subtext') or '').lower()
        assert ink and ink not in sheet
        assert 'font-weight: 600' not in sheet
        assert 'font-weight: 400' in sheet
        assert sub and sub in sheet
        assert seen.get('weight') == int(QFont.Weight.Normal)
        assert seen.get('committed') is True, seen.get('error')
        assert seen.get('shot') is True
        assert list(window._last_part.dimensions) == []
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
    finally:
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
