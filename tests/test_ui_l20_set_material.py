"""
tests/test_ui_l20_set_material.py
=================================
Ctrl+K Set Material… — discovery, emit, shared ComboClearDialog,
rebuild seam.

Rewrites ``Part(..., material=Material.<preset>())``. Qt-free pins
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

from kenforma.color.oklch import random_part_hue
from kenforma.runner import KenformaRunner
from kenforma.ui.new_document import BLANK_PART_SOURCE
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
from kenforma.ui.product_set_material import (
    CTX,
    CUSTOM_MATERIAL,
    GROUP,
    INTERNAL_ERROR,
    KEY_SET_MATERIAL,
    KEYWORDS,
    NEED_IMPORT,
    OBJECT_NAME,
    OK_TOOLTIP,
    PART_ONLY,
    PRESETS,
    REWRITE_FAILED,
    SAME_MATERIAL,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
    apply_set_material_to_window,
    bind_set_material,
    material_note,
    plan_set_material,
    preflight_set_material,
    preset_rows,
    set_material_command_enabled,
    set_material_disabled_reason,
    status_message,
    unwrap_preset,
    write_block_reason,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_51 = UI / 'product_commands' / 'cmd_51_set_material.py'
SET_MATERIAL = UI / 'product_set_material.py'
RUNNER_SEAM_ERROR = 'Execution error: l20 material boom'
TITANIUM_LINE = '    material = Material.titanium(),'
BOX_EXTRUDE = """
from kenforma.units import mm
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
E2E_SOURCE = BLANK_PART_SOURCE.rstrip() + '\n' + BOX_EXTRUDE
CUSTOM_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem

my_mat = Material(name='MysteryAlloy', density=1000.0)
part = Part(
    name='Part',
    units=UnitSystem('mm', 'degree'),
    material=my_mat,
    registry=ColorRegistry(),
)
"""
NEED_IMPORT_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Part
from kenforma.units import UnitSystem

part = Part(
    name='Part',
    units=UnitSystem('mm', 'degree'),
    registry=ColorRegistry(),
)
"""
ANODIZE_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem

part = Part(
    name='Part',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(anodize=True),
    registry=ColorRegistry(),
)
"""


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _status_text(window) -> str:
    bar = getattr(window, '_statusbar', None)
    label = getattr(bar, '_msg_label', None) if bar is not None else None
    raw = str(label.text() or '') if label is not None else ''
    if raw.startswith('✗ ') or raw.startswith('✓ '):
        return raw[2:]
    return raw


def _tree_header(window) -> str:
    tree = getattr(getattr(window, '_viewport', None), '_feature_tree_widget', None)
    header = getattr(tree, '_header', None)
    if header is None:
        return ''
    return str(header.text() or '')


def _teardown(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _pump(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(f'no row {key!r}')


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


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


class MaterialHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = BLANK_PART_SOURCE, part=None):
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
    from ._ui_window import closing, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l20.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        closing(built, destroy=True)


def _load_part(window, qapp, tmp_path, source, name='part.kenforma'):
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


def CHECKPOINT_UNCHANGED(before: dict) -> bool:
    return os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == before.get(
        'KENFORMA_FEATURE_CHECKPOINTS')


class TestLiterals:
    def test_spec_constants(self):
        assert KEY_SET_MATERIAL == 'set_material'
        assert TITLE == 'Set Material…'
        assert KEYWORDS == (
            'set material', 'change material', 'material',
            'aluminum', 'steel', 'titanium', 'inconel', 'carbon fiber',
        )
        assert GROUP == 'Features' and CTX == 'part'
        assert OBJECT_NAME == 'setMaterialDialog'
        assert OK_TOOLTIP == (
            'Write the material into Part(...) and rebuild.')
        assert PART_ONLY == (
            'Set Material works on a part. Open a part file first.')
        assert SAME_MATERIAL == (
            'The part already uses {name}. Pick another material, or '
            'close this dialog.')
        assert CUSTOM_MATERIAL == (
            'This part sets material= to {expr}, not a Material preset. '
            'Edit that line in the editor, or change it to '
            'Material.default(), then reopen Set Material….')
        assert NEED_IMPORT == (
            "The script does not import Material. Add Material to the "
            "'from kenforma.part import' line, then reopen Set Material….")
        assert VERIFY_FAILED == (
            'The part still uses {old} after the edit at line {lineno}. '
            'The edit was rolled back. Edit the material= line by hand, '
            'then reopen Set Material….')
        assert UNCHANGED == (
            'The material was not changed: {error} (line {lineno}). '
            'Fix that line, then reopen Set Material….')
        assert INTERNAL_ERROR == (
            'The material was not changed (Set Material… hit an internal '
            'error: {error}). Your script was left as it was. Close this '
            'dialog, then reopen Set Material…; report this if it repeats.')
        assert REWRITE_FAILED == 'could not rewrite Part(...)'
        assert 'change it to Material.default()' in CUSTOM_MATERIAL
        assert 'Fix that line' not in INTERNAL_ERROR
        assert '(line ' not in INTERNAL_ERROR
        for copy in (CUSTOM_MATERIAL, NEED_IMPORT, VERIFY_FAILED, UNCHANGED):
            assert copy.endswith('then reopen Set Material….') or (
                'then reopen Set Material….' in copy)
            assert 'try again' not in copy
            assert 'press OK again' not in copy


class TestDiscovery:
    def test_exactly_one_set_material_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'set_material']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_51_set_material')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        assert filter_commands('change material', specs)[0].title == TITLE
        assert filter_commands('titanium', specs)[0].title == TITLE
        ours = next(s for s in specs if s.key == KEY_SET_MATERIAL)
        other = CommandSpec(
            'set_recent', 'Set Recent', ('set recent',), group='File')
        ranked = [c.title for c in filter_commands('set material', (ours, other))]
        assert ranked[0] == TITLE


def test_hidden_in_assembly_and_drawing():
    from kenforma.ui.command_palette import bind_catalog

    drawing = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY_SET_MATERIAL for row in drawing)
    assembly_window = SimpleNamespace(
        _mate_result=SimpleNamespace(assembly=object()),
        _last_part=object(),
        _file_path=None,
    )
    assembly = bind_catalog(assembly_window, context='assembly')
    rows = [row for row in assembly if row.spec.key == KEY_SET_MATERIAL]
    if rows:
        assert spec_should_grey(rows[0].spec, assembly_window) is True
        assert set_material_disabled_reason(assembly_window) == PART_ONLY


class TestGreyRows:
    def test_part_only_and_ready(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
        )
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(),
            _file_path=SimpleNamespace(suffix='.kendraw'))
        ready = SimpleNamespace(_last_part=_run(BLANK_PART_SOURCE), _mate_result=None)
        assert set_material_disabled_reason(None) == PART_ONLY
        assert set_material_disabled_reason(assembly) == PART_ONLY
        assert set_material_disabled_reason(drawing) == PART_ONLY
        assert set_material_disabled_reason(ready) == ''
        assert set_material_command_enabled(ready) is True
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY_SET_MATERIAL)
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, ready) is False
        assert spec_is_enabled(cmd.spec, ready) is True


class TestEmit:
    def test_blank_part_one_changed_line(self):
        edit = plan_set_material(BLANK_PART_SOURCE, 'titanium')
        assert isinstance(edit, SourceEdit), edit
        diffs = [
            after for before, after in zip(
                BLANK_PART_SOURCE.splitlines(), edit.text.splitlines())
            if before != after
        ]
        assert diffs == [TITANIUM_LINE]
        assert len(BLANK_PART_SOURCE.splitlines()) == len(edit.text.splitlines())
        rebuilt = _run(edit.text)
        assert rebuilt.material.name == 'Ti-6Al-4V'
        assert rebuilt.material.density == 4430.0

    def test_compact_add_and_part_variable(self):
        src = "part = Part(name='Part')\n"
        edit = plan_set_material(src, 'titanium')
        assert isinstance(edit, SourceEdit), edit
        assert ', material=Material.titanium()' in edit.text
        assert edit.text == (
            "part = Part(name='Part', material=Material.titanium())\n")
        p_src = "p = Part(name='Part')\n"
        p_edit = plan_set_material(p_src, 'titanium')
        assert isinstance(p_edit, SourceEdit), p_edit
        assert p_edit.text == (
            "p = Part(name='Part', material=Material.titanium())\n")

    def test_anodize_replaced_whole(self):
        edit = plan_set_material(ANODIZE_SOURCE, 'titanium')
        assert isinstance(edit, SourceEdit), edit
        assert 'Material.aluminum(anodize=True)' not in edit.text
        assert 'material=Material.titanium()' in edit.text
        rebuilt = _run(edit.text)
        assert rebuilt.material.name == 'Ti-6Al-4V'


HDR = (
    "from kenforma.color import ColorRegistry\n"
    "from kenforma.part import Material, Part\n"
    "from kenforma.units import UnitSystem\n\n"
)
ADD_CASES = {
    'oneline_trailing_comma': (
        "part = Part(name='Part',)\n",
        "part = Part(name='Part', material=Material.titanium())\n",
    ),
    'comma_paren_same_line': (
        "part = Part(\n    name='Part',\n    registry=ColorRegistry(),)\n",
        "part = Part(\n    name='Part',\n    registry=ColorRegistry(), "
        "material=Material.titanium())\n",
    ),
    'multiline_trailing_comma': (
        "part = Part(\n    name='Part',\n    registry=ColorRegistry(),\n)\n",
        "part = Part(\n    name='Part',\n    registry=ColorRegistry(),\n"
        "    material=Material.titanium(),\n)\n",
    ),
    'multiline_no_trailing_comma': (
        "part = Part(\n    name='Part',\n    registry=ColorRegistry()\n)\n",
        "part = Part(\n    name='Part',\n    registry=ColorRegistry(),\n"
        "    material=Material.titanium(),\n)\n",
    ),
    'comment_after_last_arg_stays': (
        "part = Part(\n    name='Part',\n    registry=ColorRegistry()  "
        "# shared\n)\n",
        "part = Part(\n    name='Part',\n    registry=ColorRegistry(),  "
        "# shared\n    material=Material.titanium(),\n)\n",
    ),
    'comment_ending_in_comma': (
        "part = Part(\n    name='Part',\n    registry=ColorRegistry()  "
        "# see a, b,\n)\n",
        "part = Part(\n    name='Part',\n    registry=ColorRegistry(),  "
        "# see a, b,\n    material=Material.titanium(),\n)\n",
    ),
    'compact': (
        "part = Part(name='Part')\n",
        "part = Part(name='Part', material=Material.titanium())\n",
    ),
}


@pytest.mark.parametrize('cid', sorted(ADD_CASES))
def test_add_material_keyword_exact(cid):
    tail, want = ADD_CASES[cid]
    edit = plan_set_material(HDR + tail, 'titanium')
    assert isinstance(edit, SourceEdit), str(edit)
    assert edit.text == HDR + want
    part = KenformaRunner().run_source(edit.text).part
    assert part.material.name == 'Ti-6Al-4V'


def test_positional_material_is_the_material():
    preset = HDR + (
        "part = Part(UnitSystem('mm', 'degree'), Material.steel(), 'Part')\n")
    edit = plan_set_material(preset, 'titanium')
    assert isinstance(edit, SourceEdit), str(edit)
    assert edit.text == HDR + (
        "part = Part(UnitSystem('mm', 'degree'), Material.titanium(), "
        "'Part')\n")
    custom = HDR + (
        "m = Material(name='Brass')\n"
        "part = Part(UnitSystem('mm', 'degree'), m, 'Part')\n")
    refused = plan_set_material(custom, 'titanium')
    assert isinstance(refused, Refusal)
    assert str(refused) == CUSTOM_MATERIAL.format(expr='m')


def test_targets_the_part_the_runner_shows(tmp_path, monkeypatch):
    _empty_cache(tmp_path, monkeypatch)
    src = HDR + (
        "tool = Part(name='Tool', material=Material.inconel())\n"
        "part = Part(name='Part')\n")
    host = MaterialHost(src)
    assert host._last_part.name == 'Part'
    edit = apply_set_material_to_window(host, ('titanium',))
    assert isinstance(edit, SourceEdit), str(edit)
    assert host._last_part.name == 'Part'
    assert host._last_part.material.name == 'Ti-6Al-4V'
    assert "tool = Part(name='Tool', material=Material.inconel())" in host._source
    assert host.writes == ['Set material: Ti-6Al-4V']


def test_unrewritable_source_is_refused_before_any_write(tmp_path, monkeypatch):
    """No write + rebuild + rollback for a rewrite we can tell is invalid."""
    import kenforma.ui.product_set_material as psm

    _empty_cache(tmp_path, monkeypatch)
    monkeypatch.setattr(
        psm, '_add_material_keyword', lambda source, call, preset: source + ')(')
    host = MaterialHost(HDR + "part = Part(name='Part')\n")
    out = apply_set_material_to_window(host, ('titanium',))
    assert isinstance(out, Refusal)
    assert str(out) == UNCHANGED.format(error=REWRITE_FAILED, lineno=0)
    assert host.writes == [] and host.rebuilds == 0


class TestRuntimeNames:
    def test_rows_use_live_preset_names(self, monkeypatch):
        from kenforma.part import Material

        original = Material.titanium

        def patched(cls):
            material = original()
            material.name = 'Ti-X'
            return material

        monkeypatch.setattr(Material, 'titanium', classmethod(patched))
        labels = [label for label, value in preset_rows()]
        assert 'Ti-X' in labels
        assert labels[PRESETS.index('titanium')] == 'Ti-X'
        assert unwrap_preset(('titanium',)) == 'titanium'


class TestSharedBaseAst:
    def test_no_local_dialog_helpers(self):
        forbidden = {
            '_refusal_ink', '_theme_colors', '_fit_note', 'ElidedComboBox',
        }
        for path in (SET_MATERIAL, CMD_51):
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
        cmd_tree = ast.parse(CMD_51.read_text(encoding='utf-8'))
        found = False
        for node in ast.walk(cmd_tree):
            if (isinstance(node, ast.ImportFrom)
                    and node.module == 'kenforma.ui.product_clear_dialog_base'):
                names = {alias.name for alias in node.names}
                if {'ComboClearDialog', 'ComboField', 'open_clear_dialog'} <= names:
                    found = True
        assert found is True


class TestImportHygiene:
    def test_cmd_51_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_51_set_material\n'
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
        trigger = bind_set_material(SimpleNamespace())
        assert callable(trigger)
        assert 'kenforma.ui.product_clear_dialog_base' not in sys.modules


class TestPreflightAndVerify:
    def test_preflight_deepcopy_not_export(self):
        part = _run(BLANK_PART_SOURCE)
        before = part.material.name
        assert preflight_set_material(part, 'titanium') == ''
        assert part.material.name == before == 'Aluminum 6061-T6'
        tree = ast.parse(SET_MATERIAL.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('kenforma.export')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('kenforma.export')

    def test_verify_failed_rolls_back(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        host = MaterialHost(BLANK_PART_SOURCE)
        before = host._source
        planned = plan_set_material(BLANK_PART_SOURCE, 'titanium')
        real_run = KenformaRunner.run_source

        def run_stale(self, source, *a, **k):
            result = real_run(self, source, *a, **k)
            part = getattr(result, 'part', None)
            if part is not None and 'Material.titanium()' in source:
                from kenforma.part import Material
                part.material = Material.aluminum()
            return result

        monkeypatch.setattr(KenformaRunner, 'run_source', run_stale)
        env_before = dict(os.environ)
        refused = apply_set_material_to_window(host, ('titanium',))
        assert os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == env_before.get(
            'KENFORMA_FEATURE_CHECKPOINTS')
        assert isinstance(refused, Refusal)
        want = VERIFY_FAILED.format(
            old='Aluminum 6061-T6', lineno=planned.call_line)
        assert str(refused) == want
        assert host._source.encode() == before.encode()

    def test_failed_rebuild_unchanged(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        host = MaterialHost(BLANK_PART_SOURCE)
        before = host._source.encode()
        planned = plan_set_material(BLANK_PART_SOURCE, 'titanium')

        def boom():
            raise ValueError(RUNNER_SEAM_ERROR)

        host._run_now_after_edit = boom
        env_before = dict(os.environ)
        refused = apply_set_material_to_window(host, ('titanium',))
        assert CHECKPOINT_UNCHANGED(env_before)
        assert isinstance(refused, Refusal)
        assert str(refused) == UNCHANGED.format(
            error=RUNNER_SEAM_ERROR, lineno=planned.call_line)
        assert host._source.encode() == before

    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
        host = MaterialHost(BLANK_PART_SOURCE)
        assert 'KENFORMA_FEATURE_CHECKPOINTS' not in os.environ
        edit = apply_set_material_to_window(host, ('titanium',))
        assert isinstance(edit, SourceEdit), edit
        assert 'KENFORMA_FEATURE_CHECKPOINTS' not in os.environ

    def test_hue_follows_part_constructor(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        host = MaterialHost(BLANK_PART_SOURCE)
        want_hue = random_part_hue(seed='Part')
        assert host._last_part.material.color_hue == want_hue
        edit = apply_set_material_to_window(host, ('titanium',))
        assert isinstance(edit, SourceEdit), edit
        assert host._last_part.material.name == 'Ti-6Al-4V'
        assert host._last_part.material.density == 4430.0
        assert host._last_part.material.color_hue == want_hue
        assert host.writes == ['Set material: Ti-6Al-4V']

    def test_verify_env_checkpoints_off_and_uncached_confirm(
            self, tmp_path, monkeypatch):
        """M-2/M-3: verify sees checkpoints '0'; confirm asks use_cache=False."""
        import kenforma.export.step as step

        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
        seen, kw = [], []
        real = KenformaRunner.run_source

        def wrapped(self, source, *a, **k):
            seen.append(os.environ.get('KENFORMA_FEATURE_CHECKPOINTS'))
            return real(self, source, *a, **k)

        monkeypatch.setattr(KenformaRunner, 'run_source', wrapped)

        class Spy:
            def __init__(self, part):
                pass

            def evaluate(self, **k):
                kw.append(k)
                return None, []

        monkeypatch.setattr(step, 'FeatureEvaluator', Spy, raising=False)
        host = MaterialHost(HDR + "part = Part(name='Part')\n")
        seen.clear()
        assert isinstance(
            apply_set_material_to_window(host, ('steel',)), SourceEdit)
        assert seen[-1] == '0'
        assert kw and all(item == {'use_cache': False} for item in kw)
        assert os.environ['KENFORMA_FEATURE_CHECKPOINTS'] == '1'

    def test_preflight_build_error_refuses_before_write(
            self, tmp_path, monkeypatch):
        import kenforma.export.step as step
        from kenforma.export.step import FeatureBuildError

        _empty_cache(tmp_path, monkeypatch)
        host = MaterialHost(HDR + "part = Part(name='Part')\n")
        planned = plan_set_material(host._source, 'steel')

        class Boom:
            def __init__(self, part):
                pass

            def evaluate(self, **k):
                raise FeatureBuildError('l20 material boom')

        monkeypatch.setattr(step, 'FeatureEvaluator', Boom, raising=False)
        before = host._source.encode()
        refused = apply_set_material_to_window(host, ('steel',))
        assert isinstance(refused, Refusal)
        assert str(refused) == UNCHANGED.format(
            error='l20 material boom', lineno=planned.call_line)
        assert host.writes == [] and host.rebuilds == 0
        assert host._source.encode() == before

    def test_preflight_runs_cold_with_checkpoints_off(
            self, tmp_path, monkeypatch):
        """R1-H1: spy the confirm during preflight, before any write."""
        import kenforma.export.step as step

        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
        host = MaterialHost(HDR + "part = Part(name='Part')\n")
        seen = []

        class Spy:
            def __init__(self, part):
                pass

            def evaluate(self, **k):
                seen.append((
                    os.environ.get('KENFORMA_FEATURE_CHECKPOINTS'),
                    k,
                    list(host.writes),
                ))
                return None, []

        monkeypatch.setattr(step, 'FeatureEvaluator', Spy, raising=False)
        seen.clear()
        assert isinstance(
            apply_set_material_to_window(host, ('steel',)), SourceEdit)
        assert seen, 'preflight confirm was not called'
        assert seen[0] == ('0', {'use_cache': False}, [])
        assert os.environ['KENFORMA_FEATURE_CHECKPOINTS'] == '1'

    def test_preflight_runtime_error_refuses_without_write(
            self, tmp_path, monkeypatch):
        """Lead r2: unexpected error before write stays in the OK handler."""
        import kenforma.ui.product_set_material as psm

        _empty_cache(tmp_path, monkeypatch)
        host = MaterialHost(HDR + "part = Part(name='Part')\n")
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError('l20 preflight boom')

        monkeypatch.setattr(psm, 'preflight_set_material', boom)
        refused = apply_set_material_to_window(host, ('steel',))
        want = INTERNAL_ERROR.format(
            error='RuntimeError: l20 preflight boom')
        assert isinstance(refused, Refusal)
        assert str(refused) == want
        assert 'Fix that line' not in str(refused)
        assert '(line ' not in str(refused)
        assert host.writes == [] and host.rebuilds == 0
        assert host._source.encode() == before
        assert host._statusbar.errors[-1] == want

    @pytest.mark.parametrize('exc_type', [RuntimeError, ValueError, OSError])
    def test_unexpected_error_after_write_rolls_back(
            self, tmp_path, monkeypatch, exc_type):
        import kenforma.export.step as step

        _empty_cache(tmp_path, monkeypatch)
        host = MaterialHost(HDR + "part = Part(name='Part')\n")
        before = host._source.encode()
        calls = {'n': 0}

        class Boom:
            def __init__(self, part):
                pass

            def evaluate(self, **k):
                calls['n'] += 1
                if calls['n'] > 1:
                    raise exc_type('l20 verify boom')
                return None, []

        monkeypatch.setattr(step, 'FeatureEvaluator', Boom, raising=False)
        refused = apply_set_material_to_window(host, ('steel',))
        want = INTERNAL_ERROR.format(
            error=f'{exc_type.__name__}: l20 verify boom')
        assert isinstance(refused, Refusal)
        assert str(refused) == want
        assert 'Fix that line' not in str(refused)
        assert '(line ' not in str(refused)
        assert host._source.encode() == before
        assert host._statusbar.errors[-1] == want

    def test_post_write_build_error_rolls_back_with_copy(
            self, tmp_path, monkeypatch):
        import kenforma.export.step as step
        from kenforma.export.step import FeatureBuildError

        _empty_cache(tmp_path, monkeypatch)
        host = MaterialHost(HDR + "part = Part(name='Part')\n")
        before = host._source
        plan = plan_set_material(before, 'steel')
        calls = {'n': 0}

        class Boom:
            def __init__(self, part):
                pass

            def evaluate(self, **k):
                calls['n'] += 1
                if calls['n'] > 1:
                    raise FeatureBuildError('verify boom')
                return None, []

        monkeypatch.setattr(step, 'FeatureEvaluator', Boom, raising=False)
        out = apply_set_material_to_window(host, ('steel',))
        assert isinstance(out, Refusal) and host._source == before
        assert str(out) == UNCHANGED.format(
            error='verify boom', lineno=plan.call_line)


class TestCustomAndImport:
    def test_custom_and_need_import_block_write(self):
        assert write_block_reason(CUSTOM_SOURCE) == CUSTOM_MATERIAL.format(
            expr='my_mat')
        assert write_block_reason(NEED_IMPORT_SOURCE) == NEED_IMPORT
        host = MaterialHost(CUSTOM_SOURCE)
        before = host._source.encode()
        refused = apply_set_material_to_window(host, ('titanium',))
        assert isinstance(refused, Refusal)
        assert str(refused) == CUSTOM_MATERIAL.format(expr='my_mat')
        assert host._source.encode() == before
        missing = MaterialHost(NEED_IMPORT_SOURCE)
        refused_import = apply_set_material_to_window(missing, ('titanium',))
        assert isinstance(refused_import, Refusal)
        assert str(refused_import) == NEED_IMPORT
        assert missing._source.encode() == NEED_IMPORT_SOURCE.encode()


@pytest.mark.xdist_group('app_chrome')
def test_custom_material_disables_ok(qapp, tmp_path, monkeypatch):
    from kenforma.ui.product_clear_dialog_base import (
        ComboClearDialog, ComboField, open_clear_dialog,
    )
    from kenforma.ui.theme import current_theme, set_current_theme
    from PyQt6.QtGui import QPalette

    _empty_cache(tmp_path, monkeypatch)
    app = qapp
    app.setPalette(app.style().standardPalette())
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    part = _run(CUSTOM_SOURCE)
    host = SimpleNamespace(
        _editor=SimpleNamespace(text=lambda: CUSTOM_SOURCE),
        _last_part=part,
        _mate_result=None,
        _dirty=False,
        _file_path=None,
        _statusbar=SimpleNamespace(
            show_error=lambda m: None, show_message=lambda m: None),
    )
    dialog = None
    try:
        set_current_theme(previous_theme, settings=None)
        dialog = ComboClearDialog(
            None,
            window=host,
            object_name=OBJECT_NAME,
            title=TITLE,
            fields=(ComboField('Material', 'Material', lambda _s: preset_rows()),),
            note_fn=lambda sel: material_note(host, sel),
            apply_fn=apply_set_material_to_window,
            ok_tooltip=OK_TOOLTIP,
        )
        open_clear_dialog(host, dialog, disabled_reason='', exec_dialog=False)
        assert isinstance(dialog, ComboClearDialog)
        want = CUSTOM_MATERIAL.format(expr='my_mat')
        assert dialog._note.text() == want
        assert material_note(host, ('titanium',)) == want
        assert dialog._ok.isEnabled() is False
        assert host._editor.text() == CUSTOM_SOURCE
    finally:
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme


def _open_material_dialog(host):
    from kenforma.ui.product_clear_dialog_base import (
        ComboClearDialog, ComboField, open_clear_dialog,
    )

    dialog = ComboClearDialog(
        None,
        window=host,
        object_name=OBJECT_NAME,
        title=TITLE,
        fields=(ComboField('Material', 'Material', lambda _s: preset_rows()),),
        note_fn=lambda sel: material_note(host, sel),
        apply_fn=apply_set_material_to_window,
        ok_tooltip=OK_TOOLTIP,
    )
    open_clear_dialog(host, dialog, disabled_reason='', exec_dialog=False)
    return dialog


@pytest.mark.xdist_group('app_chrome')
def test_custom_follow_through_reopen_writes(qapp, tmp_path, monkeypatch):
    """Edit the script, reopen Set Material…, then OK writes."""
    _empty_cache(tmp_path, monkeypatch)
    host = MaterialHost(CUSTOM_SOURCE)
    dialog = _open_material_dialog(host)
    try:
        want = CUSTOM_MATERIAL.format(expr='my_mat')
        assert dialog._note.text() == want
        assert want.endswith('then reopen Set Material….')
        assert dialog._ok.isEnabled() is False
        dialog.reject()
    finally:
        _teardown(dialog)
    host._source = CUSTOM_SOURCE.replace(
        'material=my_mat', 'material=Material.default()')
    host._last_part = _run(host._source)
    host._part = host._last_part
    dialog = _open_material_dialog(host)
    try:
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemText(index) == 'Ti-6Al-4V':
                combo.setCurrentIndex(index)
                break
        assert combo.currentText() == 'Ti-6Al-4V'
        assert dialog._note.text() == ''
        assert dialog._ok.isEnabled() is True
        dialog._ok.click()
        assert 'material=Material.titanium()' in host._source
        assert host.writes == ['Set material: Ti-6Al-4V']
        assert host._last_part.material.name == 'Ti-6Al-4V'
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_need_import_follow_through_reopen_writes(qapp, tmp_path, monkeypatch):
    """Add Material to the import, reopen Set Material…, then OK writes."""
    _empty_cache(tmp_path, monkeypatch)
    host = MaterialHost(NEED_IMPORT_SOURCE)
    dialog = _open_material_dialog(host)
    try:
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemText(index) == 'Steel 4130':
                combo.setCurrentIndex(index)
                break
        assert dialog._note.text() == NEED_IMPORT
        assert NEED_IMPORT.endswith('then reopen Set Material….')
        assert dialog._ok.isEnabled() is False
        dialog.reject()
    finally:
        _teardown(dialog)
    host._source = NEED_IMPORT_SOURCE.replace(
        'from kenforma.part import Part',
        'from kenforma.part import Material, Part',
    )
    host._last_part = _run(host._source)
    host._part = host._last_part
    dialog = _open_material_dialog(host)
    try:
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemText(index) == 'Steel 4130':
                combo.setCurrentIndex(index)
                break
        assert combo.currentText() == 'Steel 4130'
        assert dialog._note.text() == ''
        assert dialog._ok.isEnabled() is True
        dialog._ok.click()
        assert 'material=Material.steel()' in host._source
        assert host.writes == ['Set material: Steel 4130']
        assert host._last_part.material.name == 'Steel 4130'
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point', [None, 14])
def test_part_only_grey_row_fits_at_520px(
        window, qapp, tmp_path, monkeypatch, point):
    from PyQt6.QtGui import QFont, QFontMetrics, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    _clear_product_command_cache()
    app = qapp
    app.setPalette(app.style().standardPalette())
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    pal = None
    try:
        window._mate_result = SimpleNamespace(assembly=object())
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        if point is not None:
            font = QFont(pal._list.font())
            font.setPointSize(point)
            pal._list.setFont(font)
            pal.setStyleSheet(
                pal.styleSheet().replace('font-size: 12px;', 'font-size: 14pt;'))
            pal._rebuild_list()
            _pump(qapp)
        pal._query.setText('set material')
        _pump(qapp)
        from PyQt6.QtCore import Qt

        item, _row = _row_item(pal, KEY_SET_MATERIAL)
        assert item.toolTip() == PART_ONLY
        full = f'{TITLE}    {PART_ONLY}'
        metrics = QFontMetrics(pal._list.font())
        available = pal._row_text_available_width()
        shown = item.text()
        if metrics.horizontalAdvance(full) <= available:
            assert shown == full
        else:
            assert metrics.horizontalAdvance(full) > available
            assert shown.endswith('…') or shown.endswith('...')
            elided = metrics.elidedText(
                full, Qt.TextElideMode.ElideRight, available)
            assert shown == elided or shown.endswith('…') or shown.endswith('...')
        tag = '14pt' if point else 'app'
        shot = Path(shots_dir(tmp_path)) / f'set-material-palette-520-{tag}.png'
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
    _load_part(window, qapp, tmp_path, E2E_SOURCE)
    hue_before = window._last_part.material.color_hue
    assert hue_before == random_part_hue(seed='Part')
    assert window._last_part.material.name == 'Aluminum 6061-T6'
    assert _tree_header(window) == 'Part  ·  Aluminum 6061-T6'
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
    present_active(window)
    focus_for_keys(window, window._editor)
    QTest.keyClick(
        window._editor, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'set material')
    _pump(qapp)
    assert pal.visible_titles()[0] == TITLE
    seen = {}

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_set_material_dialog', None)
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
        titanium = None
        for index in range(combo.count()):
            if combo.itemText(index) == 'Ti-6Al-4V':
                titanium = index
                break
        assert titanium is not None
        _click_combo_row(combo, titanium, qapp)
        seen['label'] = combo.currentText()
        seen['ok'] = dlg._ok.isEnabled()
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        seen['committed'] = dlg.committed
        shot = Path(shots_dir(tmp_path)) / f'set-material-dialog-{cache}.png'
        window.grab().save(str(shot))
        seen['shot'] = str(shot)

    failsafe_timer = QTimer(window)
    failsafe_timer.setSingleShot(True)
    failsafe_timer.timeout.connect(failsafe)
    failsafe_timer.start(8000)
    QTimer.singleShot(0, drive)
    QTest.keyClick(pal._query, Qt.Key.Key_Return)
    _pump(qapp, 20)
    failsafe_timer.stop()
    assert seen.get('is_combo') is True and 'failsafe' not in seen
    assert 'Ti-6Al-4V' in seen.get('rows', ())
    assert seen['label'] == 'Ti-6Al-4V'
    assert seen['committed'] is True
    assert len(writes) == 1 and len(runs) == 1 and len(loads) == 1
    assert writes == ['Set material: Ti-6Al-4V']
    assert saves == []
    text = window._editor.text()
    assert TITANIUM_LINE in text
    diffs = [
        after for left, after in zip(before.splitlines(), text.splitlines())
        if left != after
    ]
    assert diffs == [TITANIUM_LINE]
    part = window._last_part
    assert part.material.name == 'Ti-6Al-4V'
    assert part.material.density == 4430.0
    assert part.material.color_hue == hue_before
    assert part.material.color_hue == random_part_hue(seed='Part')
    assert _tree_header(window) == 'Part  ·  Ti-6Al-4V'
    assert _status_text(window) == status_message('titanium', 16)
    assert _status_text(window) == 'Set material = Material.titanium() at line 16.'
    assert os.environ.get('KENFORMA_FEATURE_CHECKPOINTS') == env_before.get(
        'KENFORMA_FEATURE_CHECKPOINTS')
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    assert window._last_part.material.name == 'Aluminum 6061-T6'
    assert _tree_header(window) == 'Part  ·  Aluminum 6061-T6'
