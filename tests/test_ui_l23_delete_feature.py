"""
tests/test_ui_l23_delete_feature.py
==================================
Ctrl+K Delete Feature… — discovery, emit, shared ComboClearDialog,
rebuild seam.

Always-append ``part.delete_feature`` at end of script. Qt-free pins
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

from kenforma.part._freeze import FREEZE_EDIT
from kenforma.runner import KenformaRunner
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    CommandSpec,
    filter_commands,
    spec_should_grey,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_delete_component import (
    KEY as DELETE_COMPONENT_KEY,
    TITLE as DELETE_COMPONENT_TITLE,
)
from kenforma.ui.product_delete_feature import (
    CHECKPOINT_ENV,
    CONFIG_OVERRIDES,
    CTX,
    FROZEN,
    GROUP,
    HAS_DEPENDENTS,
    KEY,
    KEYWORDS,
    NEED_FEATURE,
    NO_CACHE_ENV,
    NOT_WRITTEN,
    OBJECT_NAME,
    OK_TOOLTIP,
    PART_ONLY,
    TITLE,
    UNADDRESSABLE,
    UNCHANGED,
    VERIFY_FAILED,
    apply_delete_feature_to_window,
    attach_note_wrap,
    bind_delete_feature,
    delete_feature_command_enabled,
    delete_feature_disabled_reason,
    emit_delete_feature_call,
    feature_rows,
    note_fn,
    plan_delete_feature,
    preflight_delete_feature,
    select_first_deletable_row,
    strip_zwsp,
    unaddressable_lookup,
    wrap_identifier_breaks,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


UI = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
CMD_59 = UI / 'product_commands' / 'cmd_59_delete_feature.py'
ADAPTER = UI / 'product_delete_feature.py'
RUNNER_SEAM_ERROR = 'Execution error: l23 feature boom'
RUNNER_TYPED = 'RuntimeError: Execution error: l23 feature boom'
ROUND_CALL = "part.delete_feature('Round')"
P_CALL = "p.delete_feature('Round')"
RIB_OCC_CALL = "part.delete_feature('Rib.occ_2')"
RIB_FIRST_LABEL = 'Rib — extrude'
RIB_OCC_LABEL = 'Rib.occ_2 — extrude'
SK1_LABEL = 'sk1 — sketch'
SK2_LABEL = 'sk2 — sketch'
ROUND_LABEL = 'Round — fillet'
BOX_LABEL = 'Box — extrude'
PROFILE_LABEL = 'box_profile — sketch'
LONG_FEATURE = 'feat_' + ('x' * 35)
FORBIDDEN_REMEDY = ('try again', 'press OK again', 'Fix that line')
CUBE_VOLUME_SI = 6.4e-05

REFUSAL_CONSTANTS = (
    PART_ONLY, NEED_FEATURE, HAS_DEPENDENTS, FROZEN, CONFIG_OVERRIDES,
    VERIFY_FAILED, NOT_WRITTEN, UNCHANGED, UNADDRESSABLE,
)
REOPEN_REFUSALS = (
    NEED_FEATURE, HAS_DEPENDENTS, FROZEN, CONFIG_OVERRIDES,
    VERIFY_FAILED, NOT_WRITTEN, UNCHANGED, UNADDRESSABLE,
)

BOX_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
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
part.fillet(part.named_face('Box.top'), radius=2.0 * mm, name='Round')
"""

EMPTY_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='empty',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
"""

P_HOST_SOURCE = BOX_SOURCE.replace('part = Part(', 'p = Part(').replace(
    'part.', 'p.')

RIB_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='ribs',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
zero = 0.0 * mm
a = 10.0 * mm
b = 12.0 * mm

@part.sketch(part.XY_plane)
def sk1(sk):
    sk.polyline([(zero, zero), (a, zero), (a, a), (zero, a)], name='o1')
    return sk
part.extrude(sk1, depth=a, name='Rib')

@part.sketch(part.XY_plane)
def sk2(sk):
    sk.polyline([(b, zero), (b+a, zero), (b+a, a), (b, a)], name='o2')
    return sk
part.extrude(sk2, depth=a, name='Rib')
"""

ASM_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, mm

asm = Assembly(name='empty_asm', units=UnitSystem('mm', 'degree'))
"""


def _run(source: str, file_path: str = '<unsaved>'):
    result = KenformaRunner().run_source(source, file_path)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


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


def _feature_names(part) -> list[str]:
    return [f.name for f in part.features]


def _aabb_volume_si(part) -> float:
    lo, hi = part.bbox_si()
    return (
        max(0.0, hi[0] - lo[0])
        * max(0.0, hi[1] - lo[1])
        * max(0.0, hi[2] - lo[2])
    )


def _empty_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import clear_cache

    root = tmp_path / 'brep'
    root.mkdir(exist_ok=True)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '0')
    clear_cache(root)
    return root


def _write_part(tmp_path, source=BOX_SOURCE, name='box.kenforma') -> Path:
    dest = tmp_path / name
    dest.write_text(source, encoding='utf-8')
    return dest


class FeatureHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str, part, file_path=None):
        self._source = source
        self._part = part
        self._last_part = part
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
        self._file_path = file_path

    def _ui_context(self) -> str:
        return 'part'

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
        path = str(self._file_path) if self._file_path else '<unsaved>'
        result = KenformaRunner().run_source(self._source, path)
        if not result.success or result.part is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._part = result.part
        self._last_part = result.part
        return result

    def _feature_source_undo(self):
        return self.stack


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
def app_font_restored(qapp):
    """Put the application font back after a test that sets it.

    The 14 pt grey-row pins below call ``qapp.setFont``; without this the
    14 pt font leaked to every later test on the same xdist worker
    (``app_chrome`` group), e.g. the suggest_dims styled_fonts 14pt-200/320
    and plain-header pins (hw quick flake, #4379 FU).
    """
    from PyQt6.QtGui import QFont
    before = QFont(qapp.font())
    yield
    qapp.setFont(before)
    qapp.processEvents()


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l23_delete_feature.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


def _load_part_file(window, qapp, dest):
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if getattr(window, '_last_part', None) is None:
        window._run_now_after_edit()
        _pump(qapp)
    return dest


def _combo_dialog(host):
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField

    dialog = ComboClearDialog(
        None,
        window=host,
        object_name=OBJECT_NAME,
        title=TITLE,
        fields=(ComboField(
            'Feature', 'Feature', lambda _s: feature_rows(host._last_part)),),
        note_fn=lambda sel: note_fn(sel, part=host._last_part),
        apply_fn=apply_delete_feature_to_window,
        ok_tooltip=OK_TOOLTIP,
    )
    attach_note_wrap(dialog)
    select_first_deletable_row(dialog, host._last_part)
    return dialog


# ── Literals ──────────────────────────────────────────────────────────────────

class TestLiterals:
    def test_spec_constants(self):
        assert KEY == 'delete_feature'
        assert TITLE == 'Delete Feature…'
        assert KEYWORDS == (
            'delete feature', 'remove feature', 'delete', 'feature',
        )
        assert GROUP == 'Features' and CTX == 'part'
        assert OBJECT_NAME == 'deleteFeatureDialog'
        assert OK_TOOLTIP == 'Delete the selected feature and rebuild.'
        assert PART_ONLY == (
            'Delete Feature works on a part. Open a part document first.')
        assert NEED_FEATURE == (
            'This part has no features yet. Add a feature to the script, '
            'then reopen Delete Feature…')
        assert HAS_DEPENDENTS == (
            '{name!r} is used by {users}. Delete those features first with '
            'Ctrl+K Delete Feature…, then reopen Delete Feature…')
        assert FROZEN == (
            '{name!r} is frozen by part.freeze({bar!r}). Delete or move that '
            'freeze line in the editor, then reopen Delete Feature…')
        assert CONFIG_OVERRIDES == (
            'Configuration {config!r} overrides {name!r}. Delete its '
            'set_override / set_configuration_suppressed lines in the editor, '
            'then reopen Delete Feature…')
        assert VERIFY_FAILED == (
            'Appending {line!r} did not remove {name!r}, so the edit was '
            'rolled back. Close this dialog, check that feature in the editor, '
            'then reopen Delete Feature…')
        assert NOT_WRITTEN == (
            'The feature was not deleted: {error}. Nothing was written. '
            'Close this dialog, then reopen Delete Feature…')
        assert UNCHANGED == (
            'The feature was not deleted: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Delete Feature…')
        assert UNADDRESSABLE == (
            '{name!r} has no unique name, so Delete Feature… cannot address it. '
            'Give that feature a unique name= in the editor, then reopen Delete Feature…')
        assert emit_delete_feature_call('Round') == ROUND_CALL
        assert emit_delete_feature_call('Round', host='p') == P_CALL

    def test_reopen_wording(self):
        assert NEED_FEATURE.endswith('then reopen Delete Feature…')
        assert HAS_DEPENDENTS.endswith('then reopen Delete Feature…')
        assert FROZEN.endswith('then reopen Delete Feature…')
        assert CONFIG_OVERRIDES.endswith('then reopen Delete Feature…')
        assert VERIFY_FAILED.endswith('then reopen Delete Feature…')
        assert NOT_WRITTEN.endswith('then reopen Delete Feature…')
        assert UNCHANGED.endswith('then reopen Delete Feature…')
        assert UNADDRESSABLE.endswith('then reopen Delete Feature…')
        blob = ' '.join(REFUSAL_CONSTANTS)
        for phrase in FORBIDDEN_REMEDY:
            assert phrase not in blob
        assert '\u200b' not in blob
        assert 'The edit was rolled back' in UNCHANGED
        assert 'The edit was rolled back' not in NOT_WRITTEN
        assert 'Nothing was written' in NOT_WRITTEN
        assert 'Nothing was written' not in UNCHANGED

    def test_remedy_names_live_title(self):
        assert TITLE == 'Delete Feature…'
        for text in REOPEN_REFUSALS:
            assert TITLE in text
        assert TITLE in HAS_DEPENDENTS
        assert 'Ctrl+K ' + TITLE in HAS_DEPENDENTS


class TestDiscovery:
    def test_exactly_one_delete_feature_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'delete_feature']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == 'Features'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_59_delete_feature')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        assert filter_commands('remove feature', specs)[0].title == TITLE
        assert filter_commands('delete feature', specs)[0].title == TITLE
        ours = next(s for s in specs if s.key == KEY)
        recent = CommandSpec(
            'delete_recent', 'Delete Recent', ('delete recent',), group='File')
        ranked = [c.title for c in filter_commands('delete feature', (ours, recent))]
        assert ranked[0] == TITLE


def test_hidden_in_assembly_and_drawing():
    from kenforma.ui.command_palette import bind_catalog

    drawing = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY for row in drawing)
    assembly = SimpleNamespace(
        _mate_result=SimpleNamespace(assembly=object()),
        _last_part=None,
        _file_path=None,
        _editor=SimpleNamespace(text=lambda: ASM_SOURCE),
        _ui_context=lambda: 'assembly',
    )
    bound = bind_catalog(assembly, context='assembly')
    rows = [row for row in bound if row.spec.key == KEY]
    assert rows
    assert spec_should_grey(rows[0].spec, assembly) is True
    assert delete_feature_disabled_reason(assembly) == PART_ONLY
    titles = filter_commands(
        'delete component', [row.spec for row in bound])
    assert titles[0].title == DELETE_COMPONENT_TITLE
    assert titles[0].key == DELETE_COMPONENT_KEY


class TestGreyRows:
    def test_part_only_need_feature_and_ready(self):
        ready_part = _run(BOX_SOURCE)
        empty_part = _run(EMPTY_SOURCE)
        part = SimpleNamespace(
            _last_part=ready_part,
            _mate_result=None,
            _editor=SimpleNamespace(text=lambda: BOX_SOURCE),
            _ui_context=lambda: 'part',
        )
        missing = SimpleNamespace(
            _last_part=empty_part,
            _mate_result=None,
            _editor=SimpleNamespace(text=lambda: EMPTY_SOURCE),
            _ui_context=lambda: 'part',
        )
        assembly = SimpleNamespace(
            _last_part=None,
            _mate_result=SimpleNamespace(assembly=object()),
            _editor=SimpleNamespace(text=lambda: ASM_SOURCE),
            _ui_context=lambda: 'assembly',
        )
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(),
            _file_path=SimpleNamespace(suffix='.kendraw'),
            _editor=SimpleNamespace(text=lambda: ''),
            _ui_context=lambda: 'drawing',
        )
        assert delete_feature_disabled_reason(None) == PART_ONLY
        assert delete_feature_disabled_reason(assembly) == PART_ONLY
        assert delete_feature_disabled_reason(drawing) == PART_ONLY
        assert delete_feature_disabled_reason(missing) == NEED_FEATURE
        assert delete_feature_disabled_reason(part) == ''
        assert delete_feature_command_enabled(part) is True
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY)
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, missing) is True
        assert spec_should_grey(cmd.spec, part) is False


class TestEmit:
    def test_appended_line_host_and_occurrence(self):
        part = _run(BOX_SOURCE)
        labels = [row[0] for row in feature_rows(part)]
        assert ROUND_LABEL in labels
        assert BOX_LABEL in labels
        assert PROFILE_LABEL in labels
        names = [name for _label, name in feature_rows(part)]
        assert names == ['box_profile', 'Box', 'Round']
        edit = plan_delete_feature(BOX_SOURCE, 'Round')
        assert isinstance(edit, SourceEdit), edit
        assert edit.text.count(ROUND_CALL) == 1
        assert _last_stmt(edit.text) == ROUND_CALL
        rebuilt = KenformaRunner().run_source(edit.text)
        assert _feature_names(rebuilt.part) == ['box_profile', 'Box']

        p_edit = plan_delete_feature(P_HOST_SOURCE, 'Round')
        assert isinstance(p_edit, SourceEdit), p_edit
        assert _last_stmt(p_edit.text) == P_CALL
        assert p_edit.text.count(P_CALL) == 1

        ribs = _run(RIB_SOURCE)
        rib_rows = feature_rows(ribs)
        labels = [label for label, _name in rib_rows]
        lookups = [name for _label, name in rib_rows]
        first_rib = unaddressable_lookup('Rib')
        assert labels == [SK1_LABEL, RIB_FIRST_LABEL, SK2_LABEL, RIB_OCC_LABEL]
        assert lookups == ['sk1', first_rib, 'sk2', 'Rib.occ_2']
        assert 'Rib' not in lookups
        assert note_fn((first_rib,), part=ribs) == UNADDRESSABLE.format(
            name='Rib')
        assert 'try again' not in note_fn((first_rib,), part=ribs)
        host = FeatureHost(RIB_SOURCE, ribs)
        before = host._source.encode()
        refused = apply_delete_feature_to_window(host, (first_rib,))
        assert isinstance(refused, Refusal)
        assert str(refused) == UNADDRESSABLE.format(name='Rib')
        assert host._source.encode() == before
        assert host.writes == []
        rib_edit = plan_delete_feature(RIB_SOURCE, 'Rib.occ_2')
        assert isinstance(rib_edit, SourceEdit), rib_edit
        assert _last_stmt(rib_edit.text) == RIB_OCC_CALL
        assert rib_edit.text.count(RIB_OCC_CALL) == 1
        occ_edit = apply_delete_feature_to_window(host, ('Rib.occ_2',))
        assert isinstance(occ_edit, SourceEdit), occ_edit
        assert _last_stmt(host._source) == RIB_OCC_CALL


class TestNotes:
    def test_dependents_freeze_and_config(self):
        part = _run(BOX_SOURCE)
        box_note = HAS_DEPENDENTS.format(name='Box', users="'Round'")
        profile_note = HAS_DEPENDENTS.format(name='box_profile', users="'Box'")
        assert note_fn(('Box',), part=part) == box_note
        assert note_fn(('box_profile',), part=part) == profile_note
        assert "'Round'" not in profile_note
        assert note_fn(('Round',), part=part) == ''
        host = FeatureHost(BOX_SOURCE, part)
        before = host._source.encode()
        refused = apply_delete_feature_to_window(host, ('Box',))
        assert isinstance(refused, Refusal)
        assert str(refused) == box_note
        assert host._source.encode() == before

        frozen = _run(BOX_SOURCE + "part.freeze('Box')\n")
        assert note_fn(('Box',), part=frozen) == FROZEN.format(
            name='Box', bar='Box')
        assert note_fn(('box_profile',), part=frozen) == FROZEN.format(
            name='box_profile', bar='Box')
        assert note_fn(('Round',), part=frozen) == ''

        extra = (
            "part.add_configuration('Light')\n"
            "part.set_configuration_suppressed('Light', 'Round')\n"
        )
        cfg_part = _run(BOX_SOURCE + extra)
        cfg_want = CONFIG_OVERRIDES.format(config='Light', name='Round')
        assert note_fn(('Round',), part=cfg_part) == cfg_want
        c_host = FeatureHost(BOX_SOURCE + extra, cfg_part)
        c_before = c_host._source.encode()
        refused = apply_delete_feature_to_window(c_host, ('Round',))
        assert isinstance(refused, Refusal)
        assert str(refused) == cfg_want
        assert c_host._source.encode() == c_before

        host = FeatureHost(BOX_SOURCE, _run(BOX_SOURCE))
        edit = apply_delete_feature_to_window(host, ('Round',))
        assert isinstance(edit, SourceEdit), edit
        assert note_fn(('Box',), part=host._last_part) == ''
        again = apply_delete_feature_to_window(host, ('Box',))
        assert isinstance(again, SourceEdit), again
        assert _last_stmt(host._source) == "part.delete_feature('Box')"


class TestWrapBreaks:
    def test_identifier_dot_and_underscore_not_numeric_dot(self):
        call = ROUND_CALL
        wrapped = wrap_identifier_breaks(call)
        assert wrapped == "part.\u200bdelete_\u200bfeature('Round')"
        assert strip_zwsp(wrapped) == call
        api = wrap_identifier_breaks(
            'set_override / set_configuration_suppressed')
        assert 'set_\u200boverride' in api
        assert 'set_\u200bconfiguration_\u200bsuppressed' in api
        numeric = wrap_identifier_breaks('radius=2.0 * mm, count=2')
        assert numeric == 'radius=2.0 * mm, count=2'
        assert '\u200b' not in numeric


class TestSharedBaseAst:
    def test_uses_combo_clear_dialog_and_no_local_helpers(self):
        forbidden = {'_refusal_ink', '_theme_colors', '_fit_note'}
        for path in (ADAPTER, CMD_59):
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
        adapter = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        classes = [node for node in adapter.body if isinstance(node, ast.ClassDef)]
        assert classes == []
        top = [
            node.module for node in adapter.body
            if isinstance(node, ast.ImportFrom)
        ]
        assert 'kenforma.ui.product_clear_dialog_base' not in top
        assert 'kenforma.runner' not in top
        assert not any(
            (node.module or '').startswith('kenforma.export')
            for node in adapter.body if isinstance(node, ast.ImportFrom)
        )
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


class TestImportHygiene:
    def test_cmd_59_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_59_delete_feature\n'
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
        trigger = bind_delete_feature(SimpleNamespace())
        assert callable(trigger)
        assert 'kenforma.ui.product_clear_dialog_base' not in sys.modules


class TestPreflightAndVerify:
    def test_preflight_no_delete_on_copy_and_not_export(self):
        part = _run(BOX_SOURCE)
        before = _feature_names(part)
        assert preflight_delete_feature(part, 'Round') == ''
        assert _feature_names(part) == before
        tree = ast.parse(ADAPTER.read_text(encoding='utf-8'))
        preflight = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == 'preflight_delete_feature')
        called = {
            ast.unparse(child.func)
            for child in ast.walk(preflight)
            if isinstance(child, ast.Call)
        }
        assert not any('delete_feature' in name for name in called)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert not (node.module or '').startswith('kenforma.export')
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith('kenforma.export')

    def test_verify_failed_rolls_back(self, tmp_path, monkeypatch):
        from kenforma.part import Part
        import kenforma.ui.product_delete_feature as pdf

        _empty_cache(tmp_path, monkeypatch)
        dest = _write_part(tmp_path)
        host = FeatureHost(BOX_SOURCE, _run(BOX_SOURCE, str(dest)), file_path=dest)
        before = host._source
        real_verify = pdf._verify_edited_source
        real_delete = Part.delete_feature

        def verify_with_noop(text, **kwargs):
            Part.delete_feature = lambda *x, **y: None
            try:
                return real_verify(text, **kwargs)
            finally:
                Part.delete_feature = real_delete

        monkeypatch.setattr(pdf, '_verify_edited_source', verify_with_noop)
        env_before = dict(os.environ)
        refused = apply_delete_feature_to_window(host, ('Round',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
        assert isinstance(refused, Refusal)
        want = VERIFY_FAILED.format(name='Round', line=ROUND_CALL)
        assert str(refused) == want
        assert host._source.encode() == before.encode()

    def test_post_write_raise_unchanged(self, tmp_path, monkeypatch):
        from kenforma.part import Part
        import kenforma.ui.product_delete_feature as pdf

        _empty_cache(tmp_path, monkeypatch)
        dest = _write_part(tmp_path)
        host = FeatureHost(BOX_SOURCE, _run(BOX_SOURCE, str(dest)), file_path=dest)
        before = host._source.encode()
        real_delete = Part.delete_feature

        def verify_with_raise(text, **kwargs):
            def boom(*_a, **_k):
                raise ValueError(FREEZE_EDIT.format(name='Round'))
            Part.delete_feature = boom
            try:
                raise ValueError(FREEZE_EDIT.format(name='Round'))
            finally:
                Part.delete_feature = real_delete

        monkeypatch.setattr(pdf, '_verify_edited_source', verify_with_raise)
        env_before = dict(os.environ)
        refused = apply_delete_feature_to_window(host, ('Round',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = UNCHANGED.format(
            error=f'ValueError: {FREEZE_EDIT.format(name="Round")}')
        assert str(refused) == want
        assert 'Nothing was written' not in want
        assert 'The edit was rolled back' in want
        assert host._source.encode() == before

    def test_preflight_raise_not_written(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest = _write_part(tmp_path)
        host = FeatureHost(BOX_SOURCE, _run(BOX_SOURCE, str(dest)), file_path=dest)
        before = host._source.encode()

        def boom(*_a, **_k):
            raise RuntimeError(RUNNER_SEAM_ERROR)

        monkeypatch.setattr(
            'kenforma.ui.product_delete_feature.preflight_delete_feature',
            boom)
        env_before = dict(os.environ)
        refused = apply_delete_feature_to_window(host, ('Round',))
        assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
        assert isinstance(refused, Refusal)
        want = NOT_WRITTEN.format(error=RUNNER_TYPED)
        assert str(refused) == want
        assert 'The edit was rolled back' not in want
        assert 'Nothing was written' in want
        assert host._source.encode() == before
        assert host.writes == []

    def test_no_checkpoint_leak(self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        monkeypatch.delenv(CHECKPOINT_ENV, raising=False)
        monkeypatch.delenv(NO_CACHE_ENV, raising=False)
        dest = _write_part(tmp_path)
        host = FeatureHost(BOX_SOURCE, _run(BOX_SOURCE, str(dest)), file_path=dest)
        assert CHECKPOINT_ENV not in os.environ
        edit = apply_delete_feature_to_window(host, ('Round',))
        assert isinstance(edit, SourceEdit), edit
        assert CHECKPOINT_ENV not in os.environ
        assert NO_CACHE_ENV not in os.environ

    def test_verify_env_is_cache_off_checkpoints_off(
            self, tmp_path, monkeypatch):
        _empty_cache(tmp_path, monkeypatch)
        dest = _write_part(tmp_path)
        host = FeatureHost(BOX_SOURCE, _run(BOX_SOURCE, str(dest)), file_path=dest)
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
        edit = apply_delete_feature_to_window(host, ('Round',))
        assert isinstance(edit, SourceEdit), edit
        assert seen, 'verify never called the runner'
        assert seen[-1] == ('0', '1')
        assert os.environ.get(CHECKPOINT_ENV) == '1'
        assert NO_CACHE_ENV not in os.environ


def _grey_reason_fits(window, qapp, tmp_path, reason, query, shot_name):
    from PyQt6.QtGui import QFontMetrics, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    _clear_product_command_cache()
    app = qapp
    app.setPalette(app.style().standardPalette())
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_font = app.font()
    previous_theme = current_theme()
    pal = None
    try:
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        pal._query.setText(query)
        _pump(qapp)
        item, _row = _row_item(pal, KEY)
        assert item.toolTip() == reason
        full = f'{TITLE}    {reason}'
        metrics = QFontMetrics(pal._list.font())
        available = pal._row_text_available_width()
        shown = item.text()
        if metrics.horizontalAdvance(full) <= available:
            assert shown == full
        else:
            assert metrics.horizontalAdvance(full) > available
            assert shown.endswith('…') or shown.endswith('...')
        shot = Path(shots_dir(tmp_path)) / shot_name
        pal.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.setFont(previous_font)
        return str(shot)
    finally:
        if pal is not None:
            pal.hide()
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.setFont(previous_font)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_need_feature_grey_row_fits_at_520px(
        app_font_restored, window, qapp, tmp_path, monkeypatch,
        point_size):
    from PyQt6.QtGui import QFont

    dest = _write_part(tmp_path, EMPTY_SOURCE, 'empty.kenforma')
    _load_part_file(window, qapp, dest)
    if point_size is not None:
        font = QFont(window.font())
        font.setPointSize(point_size)
        window.setFont(font)
        qapp.setFont(font)
    _grey_reason_fits(
        window, qapp, tmp_path, NEED_FEATURE, 'delete feature',
        f'delete-feature-need-520-{point_size or "app"}.png')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_part_only_grey_row_fits_at_520px(
        app_font_restored, window, qapp, tmp_path, monkeypatch,
        point_size):
    from PyQt6.QtGui import QFont

    dest = _write_part(tmp_path, ASM_SOURCE, 'empty_asm.kenforma')
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if point_size is not None:
        font = QFont(window.font())
        font.setPointSize(point_size)
        window.setFont(font)
        qapp.setFont(font)
    _grey_reason_fits(
        window, qapp, tmp_path, PART_ONLY, 'delete feature',
        f'delete-feature-part-only-520-{point_size or "app"}.png')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', [None, 14])
def test_long_feature_elides_in_combo(qapp, tmp_path, point_size):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField
    from kenforma.ui.theme import current_theme, set_current_theme

    part = _run(BOX_SOURCE)
    host = FeatureHost(BOX_SOURCE, part)
    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_font = app.font()
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    dialog = ComboClearDialog(
        None,
        window=host,
        object_name=OBJECT_NAME,
        title=TITLE,
        fields=(ComboField(
            'Feature', 'Feature',
            lambda _s: ((LONG_FEATURE, LONG_FEATURE),)),),
        note_fn=lambda _s: '',
        apply_fn=lambda _w, _s: None,
        ok_tooltip=OK_TOOLTIP,
    )
    try:
        if point_size is not None:
            font = QFont(dialog.font())
            font.setPointSize(point_size)
            dialog.setFont(font)
        dialog.show()
        dialog.resize(280, max(dialog.height(), 1))
        _pump(qapp)
        combo = dialog._combos[0]
        full = combo.currentText()
        field = combo._edit_field_width()
        expected = combo.fontMetrics().elidedText(
            full, Qt.TextElideMode.ElideRight, field)
        assert combo.displayed_text() == expected
        assert combo.fontMetrics().horizontalAdvance(full) > field
        assert combo.displayed_text() != full
        assert len(full) == 40
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.setFont(previous_font)
    finally:
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.setFont(previous_font)


@pytest.mark.xdist_group('app_chrome')
def test_has_dependents_dialog_disables_ok(qapp, tmp_path):
    part = _run(BOX_SOURCE)
    host = FeatureHost(BOX_SOURCE, part)
    before = host._source.encode()
    dialog = _combo_dialog(host)
    try:
        from kenforma.ui.product_clear_dialog_base import ComboClearDialog
        assert isinstance(dialog, ComboClearDialog)
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'Box':
                combo.setCurrentIndex(index)
                break
        qapp.processEvents()
        want = HAS_DEPENDENTS.format(name='Box', users="'Round'")
        assert strip_zwsp(dialog._note.text()) == want
        assert dialog._ok.isEnabled() is False
        assert host._source.encode() == before
        assert host.writes == []
        assert dialog.last_error == want
        assert dialog._note.toolTip() == want
        assert '\u200b' not in dialog.last_error
        assert '\u200b' not in dialog._note.toolTip()
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_duplicate_rib_labels_and_unaddressable_row(qapp, tmp_path):
    part = _run(RIB_SOURCE)
    host = FeatureHost(RIB_SOURCE, part)
    before = host._source.encode()
    first_rib = unaddressable_lookup('Rib')
    want = UNADDRESSABLE.format(name='Rib')
    dialog = _combo_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        labels = [combo.itemText(i) for i in range(combo.count())]
        data = [combo.itemData(i) for i in range(combo.count())]
        assert labels == [SK1_LABEL, RIB_FIRST_LABEL, SK2_LABEL, RIB_OCC_LABEL]
        assert data == ['sk1', first_rib, 'sk2', 'Rib.occ_2']
        idx = data.index(first_rib)
        combo.setCurrentIndex(idx)
        qapp.processEvents()
        assert combo.currentText() == RIB_FIRST_LABEL
        assert strip_zwsp(dialog._note.text()) == want
        assert dialog._ok.isEnabled() is False
        assert 'try again' not in dialog._note.text()
        assert dialog.last_error == want
        assert dialog._note.toolTip() == want
        assert '\u200b' not in dialog.last_error
        refused = apply_delete_feature_to_window(host, (first_rib,))
        assert isinstance(refused, Refusal)
        assert str(refused) == want
        assert host._source.encode() == before
        assert host.writes == []
        combo.setCurrentIndex(data.index('Rib.occ_2'))
        qapp.processEvents()
        assert combo.currentText() == RIB_OCC_LABEL
        assert dialog._ok.isEnabled() is True
        edit = apply_delete_feature_to_window(host, ('Rib.occ_2',))
        assert isinstance(edit, SourceEdit), edit
        assert _last_stmt(host._source) == RIB_OCC_CALL
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_preselect_first_deletable_row(qapp, tmp_path):
    part = _run(BOX_SOURCE)
    host = FeatureHost(BOX_SOURCE, part)
    dialog = _combo_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        assert combo.currentText() == ROUND_LABEL
        assert combo.itemData(combo.currentIndex()) == 'Round'
        assert dialog._ok.isEnabled() is True
        assert strip_zwsp(dialog._note.text()) == ''
    finally:
        _teardown(dialog)


def _drive_delete_feature(window, qapp, monkeypatch, pick_name):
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
    real_load = window._viewport.load_part
    window._viewport.load_part = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    present_active(window)
    focus_for_keys(window, window._editor)
    QTest.keyClick(
        window._editor, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp)
    pal = window._command_palette
    seen = {'pal_visible': pal.isVisible()}
    QTest.keyClicks(pal._query, 'delete feature')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_delete_feature_dialog', None)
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


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_success_e2e(window, qapp, tmp_path, monkeypatch, cache):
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
    dest = _write_part(tmp_path)
    _load_part_file(window, qapp, dest)
    part = window._last_part
    assert _feature_names(part) == ['box_profile', 'Box', 'Round']
    before = window._editor.text()
    saves = count_saves(window, monkeypatch)
    env_before = dict(os.environ)
    seen, runs, writes, loads = _drive_delete_feature(
        window, qapp, monkeypatch, 'Round')
    assert seen.get('pal_visible') and seen.get('first') == TITLE
    assert seen.get('is_base') is True and 'failsafe' not in seen
    assert ROUND_LABEL in seen.get('rows', ())
    assert seen['committed'] is True
    assert (len(writes), len(runs), len(loads)) == (1, 1, 1)
    assert saves == []
    text = window._editor.text()
    assert ROUND_CALL in text and _last_stmt(text) == ROUND_CALL
    rebuilt = window._last_part
    assert _feature_names(rebuilt) == ['box_profile', 'Box']
    assert _aabb_volume_si(rebuilt) == pytest.approx(CUBE_VOLUME_SI, rel=1e-9)
    call_line = len(text.splitlines())
    assert _status_text(window) == (
        f"Added {ROUND_CALL} at line {call_line}.")
    assert os.environ.get(CHECKPOINT_ENV) == env_before.get(CHECKPOINT_ENV)
    assert os.environ.get(NO_CACHE_ENV) == env_before.get(NO_CACHE_ENV)
    window._run_now()
    _pump(qapp, 12)
    assert _feature_names(window._last_part) == ['box_profile', 'Box']
    assert _status_text(window) == 'OK'
    assert len(runs) == 2
    shot = Path(shots_dir(tmp_path)) / f'delete-feature-dialog-{cache}.png'
    window.grab().save(str(shot))
    assert shot.is_file() and shot.stat().st_size > 0
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    assert window._editor.text().encode() == before.encode()
    restored = window._last_part
    assert _feature_names(restored) == ['box_profile', 'Box', 'Round']
    assert (len(runs), len(loads)) == (3, 3)


@pytest.mark.xdist_group('app_chrome')
def test_need_feature_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    dest = _write_part(tmp_path, EMPTY_SOURCE, 'empty.kenforma')
    _load_part_file(window, qapp, dest)
    assert delete_feature_disabled_reason(window) == NEED_FEATURE
    window._replace_feature_source(BOX_SOURCE, label='add features')
    window._run_now_after_edit()
    _pump(qapp)
    assert delete_feature_disabled_reason(window) == ''
    seen, runs, writes, _loads = _drive_delete_feature(
        window, qapp, monkeypatch, 'Round')
    assert seen.get('first') == TITLE
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == ROUND_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_frozen_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    extra = "part.freeze('Round')\n"
    dest = _write_part(tmp_path, BOX_SOURCE + extra)
    _load_part_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_feature(
        window, qapp, monkeypatch, 'Round')
    want = FROZEN.format(name='Round', bar='Round')
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    window._replace_feature_source(BOX_SOURCE, label='drop freeze')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_delete_feature(
        window, qapp, monkeypatch, 'Round')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == ROUND_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_config_overrides_reopen_then_ok(window, qapp, tmp_path, monkeypatch):
    extra = (
        "part.add_configuration('Light')\n"
        "part.set_configuration_suppressed('Light', 'Round')\n"
    )
    dest = _write_part(tmp_path, BOX_SOURCE + extra)
    _load_part_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_feature(
        window, qapp, monkeypatch, 'Round')
    want = CONFIG_OVERRIDES.format(config='Light', name='Round')
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    window._replace_feature_source(BOX_SOURCE, label='drop config')
    window._run_now_after_edit()
    _pump(qapp)
    seen, runs, writes, _loads = _drive_delete_feature(
        window, qapp, monkeypatch, 'Round')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == ROUND_CALL
    assert len(runs) == 1


@pytest.mark.xdist_group('app_chrome')
def test_has_dependents_delete_then_ok(window, qapp, tmp_path, monkeypatch):
    dest = _write_part(tmp_path)
    _load_part_file(window, qapp, dest)
    seen, _runs, writes, _loads = _drive_delete_feature(
        window, qapp, monkeypatch, 'Box')
    want = HAS_DEPENDENTS.format(name='Box', users="'Round'")
    assert seen.get('note') == want
    assert seen.get('ok_enabled') is False
    assert writes == []
    round_seen, _runs, writes, _loads = _drive_delete_feature(
        window, qapp, monkeypatch, 'Round')
    assert round_seen.get('committed') is True
    seen, runs, writes, _loads = _drive_delete_feature(
        window, qapp, monkeypatch, 'Box')
    assert seen.get('ok_enabled') is True
    assert seen.get('committed') is True
    assert len(writes) == 1
    assert _last_stmt(window._editor.text()) == "part.delete_feature('Box')"
    assert len(runs) == 1


def _wrapped_note_lines(text, font, width):
    from PyQt6.QtGui import QTextLayout, QTextOption

    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WordWrap)
    layout = QTextLayout(text, font)
    layout.setTextOption(option)
    layout.beginLayout()
    lines = []
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(max(1, int(width)))
        chunk = text[line.textStart():line.textStart() + line.textLength()]
        lines.append(chunk)
    layout.endLayout()
    return lines


def _dejavu_sans_or_skip():
    from PyQt6.QtGui import QFont, QFontDatabase, QFontInfo

    try:
        families = set(QFontDatabase.families())
    except TypeError:
        families = set(QFontDatabase().families())
    if 'DejaVu Sans' not in families:
        pytest.skip('DejaVu Sans is not installed')
    font = QFont('DejaVu Sans')
    font.setPointSize(14)
    if QFontInfo(font).family() != 'DejaVu Sans':
        pytest.skip('DejaVu Sans is not installed')
    return font


def _apply_dejavu_qss(qapp, *, kind, size):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

    previous = (
        qapp.styleSheet(),
        QFont(qapp.font()),
        QPalette(qapp.palette()),
        current_theme(),
    )
    font = QFont(_dejavu_sans_or_skip())
    if kind == 'px':
        font.setPixelSize(size)
        css = f'font-size: {size}px;'
    else:
        font.setPointSize(size)
        css = f'font-size: {size}pt;'
    set_current_theme(PALETTE_A, settings=None)
    qapp.setPalette(qapp.style().standardPalette())
    qapp.setFont(font)
    qapp.setStyleSheet(
        application_stylesheet(PALETTE_A)
        + f'\nQWidget {{ font-family: "DejaVu Sans"; {css} }}'
    )
    qapp.processEvents()
    return previous, font


def _restore_dejavu_qss(qapp, previous):
    from kenforma.ui.theme import current_theme, set_current_theme

    sheet, font, palette, theme = previous
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(sheet)
    qapp.setFont(font)
    qapp.setPalette(palette)
    qapp.processEvents()
    assert qapp.styleSheet() == sheet
    assert current_theme() is theme


def _assert_wrapped_lines_complete(shown, font, width):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontMetrics

    metrics = QFontMetrics(font)
    flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignTop)
    bounds = metrics.boundingRect(0, 0, width, 10000, flags, shown)
    lines = _wrapped_note_lines(shown, font, width)
    assert lines
    line_ok = True
    for line in lines:
        visible = line.replace('\n', '').replace('\u200b', '')
        if not visible.strip():
            continue
        if metrics.horizontalAdvance(visible.rstrip()) > width:
            line_ok = False
            break
    zwsp_breaks = True
    for index, line in enumerate(lines[:-1]):
        if '\u200b' not in line and not line.endswith(('\u200b', ' ', '-')):
            nxt = lines[index + 1][:1]
            if nxt and nxt not in ' \u200b':
                zwsp_breaks = False
                break
    assert bounds.width() <= width or zwsp_breaks
    assert line_ok or zwsp_breaks
    return lines, metrics


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,size', [('px', 13), ('pt', 12), ('pt', 14)])
def test_note_tokens_fit_at_min_width(qapp, tmp_path, kind, size):
    extra = (
        "part.add_configuration('Light')\n"
        "part.set_configuration_suppressed('Light', 'Round')\n"
    )
    part = _run(BOX_SOURCE + extra)
    host = FeatureHost(BOX_SOURCE + extra, part)
    previous, font = _apply_dejavu_qss(qapp, kind=kind, size=size)
    dialog = None
    try:
        dialog = _combo_dialog(host)
        dialog.setFont(font)
        dialog.setMinimumWidth(0)
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'Round':
                combo.setCurrentIndex(index)
                break
        hint = int(dialog.minimumSizeHint().width() or 0)
        pin_width = hint if hint > 0 else 220
        for width in dict.fromkeys((pin_width, 220)):
            dialog.resize(int(width), max(dialog.height(), 1))
            _pump(qapp)
            dialog._fit_note()
            _pump(qapp)
            note = dialog._note
            shown = note.text()
            want = CONFIG_OVERRIDES.format(config='Light', name='Round')
            assert strip_zwsp(shown) == want
            assert 'set_\u200boverride' in shown
            assert 'set_\u200bconfiguration_\u200bsuppressed' in shown
            assert dialog.last_error == want
            assert dialog._note.toolTip() == want
            assert '\u200b' not in dialog.last_error
            inner = max(1, int(note.width()))
            _assert_wrapped_lines_complete(shown, note.font(), inner)
        failed = VERIFY_FAILED.format(name='Round', line=ROUND_CALL)
        dialog.set_status(failed)
        _pump(qapp)
        dialog.resize(220, max(dialog.height(), 1))
        _pump(qapp)
        dialog._fit_note()
        _pump(qapp)
        shown = dialog._note.text()
        assert strip_zwsp(shown) == failed
        assert "part.\u200bdelete_\u200bfeature" in shown
        assert dialog.last_error == failed
        assert dialog._note.toolTip() == failed
        inner = max(1, int(dialog._note.width()))
        _assert_wrapped_lines_complete(shown, dialog._note.font(), inner)
    finally:
        _teardown(dialog)
        _restore_dejavu_qss(qapp, previous)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,size', [('px', 13), ('pt', 14)])
def test_unaddressable_rib_note_fits_at_min_width(
        qapp, tmp_path, kind, size):
    from ._qt import shots_dir

    part = _run(RIB_SOURCE)
    host = FeatureHost(RIB_SOURCE, part)
    first_rib = unaddressable_lookup('Rib')
    want = UNADDRESSABLE.format(name='Rib')
    previous, font = _apply_dejavu_qss(qapp, kind=kind, size=size)
    dialog = None
    try:
        dialog = _combo_dialog(host)
        dialog.setFont(font)
        dialog.setMinimumWidth(0)
        dialog.show()
        _pump(qapp)
        combo = dialog._combos[0]
        data = [combo.itemData(i) for i in range(combo.count())]
        labels = [combo.itemText(i) for i in range(combo.count())]
        assert RIB_FIRST_LABEL in labels
        assert RIB_OCC_LABEL in labels
        combo.setCurrentIndex(data.index(first_rib))
        qapp.processEvents()
        hint = int(dialog.minimumSizeHint().width() or 0)
        pin_width = hint if hint > 0 else 220
        dialog.resize(int(pin_width), max(dialog.height(), 1))
        _pump(qapp)
        dialog._fit_note()
        _pump(qapp)
        note = dialog._note
        shown = note.text()
        assert strip_zwsp(shown) == want
        assert dialog._ok.isEnabled() is False
        assert dialog.last_error == want
        assert dialog._note.toolTip() == want
        assert '\u200b' not in dialog.last_error
        inner = max(1, int(note.width()))
        _assert_wrapped_lines_complete(shown, note.font(), inner)
        combo.showPopup()
        _pump(qapp, 6)
        view = combo.view()
        shot_root = Path(shots_dir(tmp_path))
        dialog.grab().save(str(
            shot_root / f'delete-feature-ribs-{kind}-{size}-min.png'))
        if view is not None:
            view.grab().save(str(
                shot_root / f'delete-feature-ribs-combo-{kind}-{size}-min.png'))
        combo.hidePopup()
        _pump(qapp)
        combo.setCurrentIndex(data.index('Rib.occ_2'))
        qapp.processEvents()
        assert combo.currentText() == RIB_OCC_LABEL
        assert dialog._ok.isEnabled() is True
        dialog.grab().save(str(
            shot_root / f'delete-feature-ribs-occ2-{kind}-{size}-min.png'))
        for name in (
            f'delete-feature-ribs-{kind}-{size}-min.png',
            f'delete-feature-ribs-combo-{kind}-{size}-min.png',
            f'delete-feature-ribs-occ2-{kind}-{size}-min.png',
        ):
            shot = shot_root / name
            assert shot.is_file() and shot.stat().st_size > 0
    finally:
        _teardown(dialog)
        _restore_dejavu_qss(qapp, previous)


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
    (``test_has_dependents_delete_then_ok``). The failsafe must still be live while the drive runs.
    """
    dest = _write_part(tmp_path)
    _load_part_file(window, qapp, dest)
    (seen, *_rest), live, stock = _watch_failsafe(
        qapp, monkeypatch,
        lambda: _drive_delete_feature(
            window, qapp, monkeypatch, 'Box'))
    assert seen.get('pal_visible') and 'failsafe' not in seen
    assert stock == []
    assert live is True
    assert _live_failsafes(qapp) == []
