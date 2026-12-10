"""
#3226: with Auto off, edit paths do not write a dirty named file.

One named pin per writer class, plus Auto-on and F5 guards, plus a
static scan so a new plain ``_run_now`` caller fails CI. Reuses the
#3221 harness in ``tests/_ui_auto_off_no_save.py``.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.runner import Classification, RunResult         # noqa: E402
from kenforma.ui.feature_edit import ExtrudeEdit, ShellEdit   # noqa: E402
from kenforma.ui.hole_place import HolePlacement              # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.mate_controller import KIND_PARALLEL, PaletteEntry  # noqa: E402
from ._ui_auto_off_no_save import arm_dirty_named, count_saves  # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402

REPO = Path(__file__).resolve().parents[1]
MAINWINDOW = REPO / 'kenforma' / 'ui' / 'mainwindow.py'
VIEWPORT = REPO / 'kenforma' / 'ui' / 'viewport.py'
DRAWING_CONTEXT = REPO / 'kenforma' / 'ui' / 'drawing_context.py'

# F5, File → Open, and the helper that arms the no-save flag.
PLAIN_RUN_NOW_ALLOW = frozenset({
    '_setup_shared_actions',
    '_load_file',
    '_run_now_after_edit',
})

# Explicit Save / Auto-on writers. A new caller fails CI.
SAVE_AUTOSAVE_ALLOW = frozenset({
    '_run',
    '_confirm_discard',
    '_commit_new_part',
    '_rerun_suggestions',
    '_named_commit',
    '_commit_and_push',
    '_autosave_untitled',
})

EXTRUDE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.extrude(profile, depth=12.0 * mm, name='Boss1')
'''

SHELL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.shell(2.0 * mm, openings='Box.top', name='Skin')
'''

RENAME = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "\n"
    "part = Part(name='plate')\n"
    "part.extrude(profile, depth=8.0 * mm, name='Rib1')\n"
    "part.extrude(profile, depth=4.0 * mm, name='Boss1')\n"
)

ASSEMBLY = '''\
from kenforma.units import inch
from kenforma.assembly import Assembly

GAP = 0.25 * inch

assembly = Assembly(name='stack')
plate = assembly.insert('plate.kenforma', name='plate')
block = assembly.insert('block.kenforma', name='block')
assembly.mate_distance(
    plate.face('+Z'),
    block.face('-Z'),
    distance=GAP,
    name='stack_gap',
)
'''

TRIAD = (
    "from kenforma.units import UnitSystem, mm\n"
    "from kenforma.assembly import Assembly\n"
    "units = UnitSystem('mm', 'degree')\n"
    "asm = Assembly(name='t', units=units, base_path='.')\n"
    "bracket = asm.insert('a.kenforma', name='bracket')\n"
    "bracket.translate(10 * mm, 0 * mm, 0 * mm)\n"
)

KENDRAW = '''\
from kenforma.drawing import Drawing, OrthographicView, Sheet

d = Drawing(sheet=Sheet.B())
part = d.load_part(__file__, '../examples/bracket.kenforma')

top = d.view(OrthographicView(
    part       = part,
    projection = 'top',
    pos        = (216, 180),
))
'''

EMPTY_ASSEMBLY = """\
from kenforma.assembly import Assembly
assy = Assembly(name='stack')
"""


class FakeFeature:
    def __init__(self, name, kind, **params):
        self.name = name
        self.kind = kind
        self.params = dict(params)


class FakeQty:
    def __init__(self, mm):
        self._mm = mm

    def to(self, unit):
        assert unit == 'mm'
        return type('M', (), {'magnitude': self._mm})()


class FakeWritten:
    def __init__(self, source, message='mated'):
        self.source = source
        self.message = message


class FakeMateCtl:
    ready = False
    active = True

    def build_request(self, *a, **k):
        return object()

    def run_preview(self, *a, **k):
        return SimpleNamespace(detail='')

    def accept(self):
        return FakeWritten(ASSEMBLY + '\n# mate\n')

    def busy_message(self, request):
        return 'preview'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'auto-off-edit.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)

    def fake_run(source, **kwargs):
        return RunResult(
            file_path='',
            classification=Classification.UNCONTROLLED,
            success=True,
            run_time=0.0,
        )

    monkeypatch.setattr(
        'kenforma.ui.runner.run_editor_buffer', fake_run)
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    yield built
    closing(built, destroy=True)


def _untouched(path, before, mtime, window, saves, *, stem='plate.kenforma'):
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime
    assert saves == []
    assert window._dirty is True
    assert window.windowTitle().startswith(f'{stem} *')


def _answer_unsaved(monkeypatch, button):
    from PyQt6.QtWidgets import QMessageBox

    asked = []

    def fake_question(*args, **kwargs):
        title = args[1] if len(args) > 1 else ''
        text = args[2] if len(args) > 2 else ''
        asked.append((str(title), str(text)))
        return button

    monkeypatch.setattr(QMessageBox, 'question', staticmethod(fake_question))
    return asked


def _part(*names, kind='extrude'):
    feats = [FakeFeature(name, kind) for name in names]
    return SimpleNamespace(features=feats, active_features=feats)


def _mainwindow_class() -> ast.ClassDef:
    tree = ast.parse(
        MAINWINDOW.read_text(encoding='utf-8'), filename=str(MAINWINDOW))
    return next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == 'KenformaMainWindow'
    )


def _self_attr_calls(cls: ast.ClassDef, *names: str) -> dict[str, int]:
    """Count ``self.<name>(...)`` calls per class-body method."""
    from collections import Counter

    found: Counter[str] = Counter()
    wanted = set(names)
    for item in cls.body:
        if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(item):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute) or func.attr not in wanted:
                continue
            if isinstance(func.value, ast.Name) and func.value.id == 'self':
                found[item.name] += 1
    return dict(found)


def _self_run_now_refs(cls: ast.ClassDef) -> dict[str, int]:
    """Count ``self._run_now`` attribute refs per class-body method."""
    from collections import Counter

    found: Counter[str] = Counter()
    for item in cls.body:
        if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for node in ast.walk(item):
            if not isinstance(node, ast.Attribute) or node.attr != '_run_now':
                continue
            if isinstance(node.value, ast.Name) and node.value.id == 'self':
                found[item.name] += 1
    return dict(found)


def _getattr_run_now_count(path: Path) -> int:
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    n = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not (isinstance(node.func, ast.Name) and node.func.id == 'getattr'):
            continue
        if any(
            isinstance(arg, ast.Constant) and arg.value == '_run_now'
            for arg in node.args
        ):
            n += 1
    return n


def _plain_run_now_attrs(path: Path) -> list[int]:
    """Line numbers of ``*. _run_now`` attributes (not getattr strings)."""
    tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == '_run_now':
            lines.append(node.lineno)
    return lines


def test_only_f5_and_open_call_plain_run_now():
    refs = _self_run_now_refs(_mainwindow_class())
    assert set(refs) == PLAIN_RUN_NOW_ALLOW, (
        'plain self._run_now callers must be F5, File→Open, or '
        f'_run_now_after_edit; extra={sorted(set(refs) - PLAIN_RUN_NOW_ALLOW)} '
        f'missing={sorted(PLAIN_RUN_NOW_ALLOW - set(refs))}'
    )
    assert all(n == 1 for n in refs.values()), (
        'exactly one self._run_now reference per allowed method; '
        f'got {refs}'
    )


def test_save_and_autosave_callers_are_the_allow_list():
    found = _self_attr_calls(
        _mainwindow_class(), 'save_document', '_autosave')
    assert set(found) == SAVE_AUTOSAVE_ALLOW, (
        'self.save_document( / self._autosave( callers must be the '
        f'allow-list; extra={sorted(set(found) - SAVE_AUTOSAVE_ALLOW)} '
        f'missing={sorted(SAVE_AUTOSAVE_ALLOW - set(found))}'
    )


def test_viewport_and_drawing_context_have_no_plain_run_now():
    assert _plain_run_now_attrs(VIEWPORT) == []
    assert _plain_run_now_attrs(DRAWING_CONTEXT) == []
    assert _getattr_run_now_count(VIEWPORT) == 1
    assert _getattr_run_now_count(DRAWING_CONTEXT) == 2


def test_feature_dialog_ok_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, EXTRUDE)
    window._last_part = _part('Boss1')
    window._last_part.features[0].params['depth_si'] = 0.012
    window._last_part.active_features[0].params['depth_si'] = 0.012
    window._selected_feature_name = 'Boss1'
    window._mate_result = SimpleNamespace(assembly=None)
    window._ask_extrude_edit = lambda edit, unit='mm': ExtrudeEdit(
        name=edit.name, depth=20.0, call_kind='extrude')
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._edit_feature('Boss1')
    assert 'depth=20.0 * mm' in window._editor.text()
    _untouched(path, before, mtime, window, saves)


def test_feature_dialog_apply_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, SHELL)
    window._last_part = _part('Skin', kind='shell')
    window._last_part.features[0].params.update(
        thickness_si=0.002, openings=['Box.top'])
    window._last_part.active_features[0].params.update(
        thickness_si=0.002, openings=['Box.top'])
    window._selected_feature_name = 'Skin'
    window._mate_result = SimpleNamespace(assembly=None)
    current = SimpleNamespace(
        name='Skin', openings=('Box.top',), face_thickness=())

    def fake_open(parent, edit, unit='mm', on_commit=None):
        on_commit(ShellEdit(
            name=edit.name, thickness=4.0, openings=edit.openings,
            face_thickness=edit.face_thickness))

    monkeypatch.setattr(
        'kenforma.ui.shell_dialog.open_shell_edit', fake_open)
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._ask_shell_edit(current, unit='mm')
    assert '4.0 * mm' in window._editor.text()
    _untouched(path, before, mtime, window, saves)


def test_apply_mate_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, ASSEMBLY, name='stack.kenforma')
    window._mate = FakeMateCtl()
    window._clear_highlight = lambda: None
    window._refresh_authoring_chrome = lambda: None
    window._clear_mate_snap = lambda: None
    window._release_mate_keyboard = lambda: None
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._apply_mate(PaletteEntry(
        key=KIND_PARALLEL, label='Parallel', enabled=True))
    assert '# mate' in window._editor.text()
    _untouched(path, before, mtime, window, saves, stem='stack.kenforma')


def test_commit_triad_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    from kenforma.ui.triad_session import TriadSession

    path = arm_dirty_named(window, tmp_path, TRIAD, name='stack.kenforma')
    session = TriadSession(name='bracket', origin=(0.0, 0.0, 0.0))
    session.translate_mm = (5.0, 0.0, 0.0)
    host = SimpleNamespace(_triad_session=session, update=lambda: None)
    window._viewport._triad_host = host
    window._viewport._assembly = SimpleNamespace(instances=())
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._commit_triad()
    assert window._editor.text() != TRIAD
    _untouched(path, before, mtime, window, saves, stem='stack.kenforma')


def test_insert_part_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    from kenforma.ui.insert_part import InsertPlan

    part = tmp_path / 'bracket.kenforma'
    part.write_text(EXTRUDE, encoding='utf-8')
    path = arm_dirty_named(
        window, tmp_path, EMPTY_ASSEMBLY, name='stack.kenforma')
    window._mate_result = SimpleNamespace(assembly=None)
    window._ask_insert_part_plan = lambda recent: InsertPlan(
        path=str(part), count=1, mate_after=False)
    window._start_insert_chain = lambda *a, **k: None
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._insert_part()
    assert 'insert' in window._editor.text()
    _untouched(path, before, mtime, window, saves, stem='stack.kenforma')


def test_mate_drag_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, ASSEMBLY, name='stack.kenforma')
    mate = SimpleNamespace(
        kind=SimpleNamespace(name='OFFSET'),
        name='stack_gap',
        offset_si=0.00635,
    )
    window._mate_result = SimpleNamespace(
        assembly=SimpleNamespace(mates=[mate]))
    window._selected_mate_name = 'stack_gap'
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._on_mate_dragged(2.0)
    assert window._editor.text() != ASSEMBLY
    _untouched(path, before, mtime, window, saves, stem='stack.kenforma')


def test_part_drag_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, EXTRUDE)
    feat = FakeFeature('Boss1', 'extrude', depth=FakeQty(12.0))
    window._last_part = SimpleNamespace(
        features=[feat], active_features=[feat])
    window._selected_feature_name = 'Boss1'
    window._mate_result = SimpleNamespace(assembly=None)
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._apply_feature_drag(10.0)
    assert window._editor.text() != EXTRUDE
    _untouched(path, before, mtime, window, saves)


def test_face_menu_placement_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, EXTRUDE)
    window._last_part = _part('Boss1')
    window._mate_result = SimpleNamespace(assembly=None)
    window._face_is_sectionable = lambda _ident: True
    window._ask_hole_placement = lambda ident: HolePlacement(face=ident)
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._place_hole_on_face('Boss1.top')
    assert 'part.hole' in window._editor.text()
    _untouched(path, before, mtime, window, saves)


def test_rename_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, RENAME)
    window._last_part = _part('Rib1', 'Boss1')
    window._mate_result = SimpleNamespace(assembly=None)
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    assert window._rename_feature('Rib1', 'Slot1', 0) is True
    assert "name='Slot1'" in window._editor.text()
    _untouched(path, before, mtime, window, saves)


def test_drawing_view_drag_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(
        window, tmp_path, KENDRAW, name='sheet.kendraw')
    drawing = SimpleNamespace(views=[SimpleNamespace(projection='top')])
    window._view_drag_panel = SimpleNamespace(
        result=SimpleNamespace(drawing=drawing))
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._on_view_moved(0, 200.0, 160.0)
    assert window._editor.text() != KENDRAW
    _untouched(path, before, mtime, window, saves, stem='sheet.kendraw')


def test_feature_tree_rebuild_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, EXTRUDE)
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._viewport.feature_tree_rebuild_requested.emit()
    _untouched(path, before, mtime, window, saves)


def test_drawing_source_edit_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    from kenforma.ui.drawing_context import _apply_source_edit

    path = arm_dirty_named(
        window, tmp_path, KENDRAW, name='sheet.kendraw')
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    _apply_source_edit(window, SimpleNamespace(
        text=KENDRAW + '\n# edited\n', call_line=1, summary='moved'))
    assert '# edited' in window._editor.text()
    _untouched(path, before, mtime, window, saves, stem='sheet.kendraw')


def test_dimension_resize_does_not_save_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, EXTRUDE)
    box = SimpleNamespace(index=0, length_mm=12.0)
    window._drawing_on_screen = lambda: object()
    window._part_source_for = lambda drawing, index: (
        path, window._editor.text(), 'depth')
    window._dimension_boxes = lambda drawing: [box]
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._on_dimension_resized(0, 20.0)
    assert window._editor.text() != EXTRUDE
    _untouched(path, before, mtime, window, saves)


def test_commit_new_part_does_not_save_assembly_with_auto_off(
        window, tmp_path, monkeypatch):
    """Same-window open: Auto off prompts; Cancel keeps the dirty assembly."""
    from PyQt6.QtWidgets import QMessageBox

    from kenforma.ui.insert_part import NewPartPlan

    child = tmp_path / 'cover.kenforma'
    path = arm_dirty_named(
        window, tmp_path, EMPTY_ASSEMBLY, name='stack.kenforma')
    window._mate_result = SimpleNamespace(assembly=None)
    window._place_new_part_sketch = lambda *a, **k: None
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    asked = _answer_unsaved(monkeypatch, QMessageBox.StandardButton.Cancel)
    before_text = window._editor.text()
    window._commit_new_part(NewPartPlan(name='cover', path=str(child)))
    assert child.is_file()
    assert asked == [('Unsaved Changes', 'Save changes before continuing?')]
    assert window._file_path == path
    assert 'insert' in window._editor.text()
    assert 'part = Part(' not in window._editor.text()
    assert window._editor.isUndoAvailable() is True
    window._editor.undo()
    assert window._editor.text() == before_text
    _untouched(path, before, mtime, window, saves, stem='stack.kenforma')


def test_commit_new_part_save_writes_assembly_and_switches_with_auto_off(
        window, tmp_path, monkeypatch):
    """Prompt Save writes the assembly, then opens the child."""
    from PyQt6.QtWidgets import QMessageBox

    from kenforma.ui.insert_part import NewPartPlan

    child = tmp_path / 'cover.kenforma'
    path = arm_dirty_named(
        window, tmp_path, EMPTY_ASSEMBLY, name='stack.kenforma')
    window._mate_result = SimpleNamespace(assembly=None)
    window._place_new_part_sketch = lambda *a, **k: None
    saves = count_saves(window, monkeypatch)
    asked = _answer_unsaved(monkeypatch, QMessageBox.StandardButton.Save)
    window._commit_new_part(NewPartPlan(name='cover', path=str(child)))
    assert child.is_file()
    assert asked == [('Unsaved Changes', 'Save changes before continuing?')]
    assert saves == [True]
    assert "cover_1 = assy.insert('cover.kenforma'" in path.read_text(
        encoding='utf-8')
    assert window._file_path == child
    assert 'part = Part(' in window._editor.text()


def test_commit_new_part_discard_switches_without_writing_assembly_with_auto_off(
        window, tmp_path, monkeypatch):
    """Prompt Don't Save opens the child and leaves the assembly file."""
    from PyQt6.QtWidgets import QMessageBox

    from kenforma.ui.insert_part import NewPartPlan

    child = tmp_path / 'cover.kenforma'
    path = arm_dirty_named(
        window, tmp_path, EMPTY_ASSEMBLY, name='stack.kenforma')
    window._mate_result = SimpleNamespace(assembly=None)
    window._place_new_part_sketch = lambda *a, **k: None
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    asked = _answer_unsaved(monkeypatch, QMessageBox.StandardButton.Discard)
    window._commit_new_part(NewPartPlan(name='cover', path=str(child)))
    assert child.is_file()
    assert asked == [('Unsaved Changes', 'Save changes before continuing?')]
    assert path.read_bytes() == before
    assert path.stat().st_mtime_ns == mtime
    assert saves == []
    assert window._file_path == child
    assert 'part = Part(' in window._editor.text()


def test_rerun_suggestions_does_not_run_autodim_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(
        window, tmp_path, KENDRAW, name='sheet.kendraw')
    window._suggest_panel.set_kendraw_path(path)
    autodim = []
    ran = []
    said = []

    def boom(*_a, **_k):
        autodim.append(1)
        raise AssertionError('run_autodim must not run with Auto off')

    monkeypatch.setattr(
        'kenforma.ui.suggest_dimensions_panel.run_autodim', boom)
    monkeypatch.setattr(
        'kenforma.ui.autodim_controller.run_autodim', boom)
    def fake_run():
        ran.append(1)
        raise AssertionError('panel.run must not run with Auto off')

    window._suggest_panel.run = fake_run
    real_status = window._statusbar.show_message

    def capture(message, **kwargs):
        said.append(message)
        return real_status(message, **kwargs)

    monkeypatch.setattr(window._statusbar, 'show_message', capture)
    before = path.read_bytes()
    mtime = path.stat().st_mtime_ns
    saves = count_saves(window, monkeypatch)
    window._rerun_suggestions()
    assert autodim == []
    assert ran == []
    assert said == ['Auto is off — save to refresh suggestions']
    assert window._statusbar._msg_label.text() == (
        'Auto is off — save to refresh suggestions')
    _untouched(path, before, mtime, window, saves, stem='sheet.kendraw')


def test_f5_still_saves_a_dirty_named_file_with_auto_off(
        window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, EXTRUDE)
    window._editor.setText(EXTRUDE + '\n# dirty\n')
    window._dirty = True
    window._update_title()
    saves = count_saves(window, monkeypatch)
    window._run_action.trigger()
    assert saves == [False]
    assert path.read_text(encoding='utf-8') == window._editor.text()
    assert window._dirty is False
    assert not window.windowTitle().startswith('plate.kenforma *')


def test_edit_with_auto_on_is_unchanged(window, tmp_path, monkeypatch):
    path = arm_dirty_named(window, tmp_path, EXTRUDE, auto=True)
    window._last_part = _part('Boss1')
    window._last_part.features[0].params['depth_si'] = 0.012
    window._last_part.active_features[0].params['depth_si'] = 0.012
    window._selected_feature_name = 'Boss1'
    window._mate_result = SimpleNamespace(assembly=None)
    window._ask_extrude_edit = lambda edit, unit='mm': ExtrudeEdit(
        name=edit.name, depth=20.0, call_kind='extrude')
    saves = count_saves(window, monkeypatch)
    window._edit_feature('Boss1')
    assert 'depth=20.0 * mm' in window._editor.text()
    assert saves == [False]
    assert path.read_text(encoding='utf-8') == window._editor.text()
    assert window._dirty is False
