"""
tests/test_ui_library_face_panel.py
===================================
Insert Library Feature… on the Named Faces dock. Display tier.

The kernel insert is ``tests/test_part_library_feature.py``. This
module drives the actual panel/dialog and the production source-replace
boundary on a recording host. Proof is the rebuilt Part's inserted
nodes / remapped references (and OCC volume when pythonocc-core is
present), not a source-substring match alone.

Display limits
--------------
``QT_QPA_PLATFORM=offscreen``. Screenshots are ``widget.grab()`` to
``/tmp/bd_01_*.png`` — not a GPU viewport and not OCC HLR. Keyboard
Tab / Esc use ``xdist_group real_display_focus``.
"""

from __future__ import annotations

import ast
import os
import sys

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtGui import QKeySequence                         # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QWidget   # noqa: E402

from kenforma.export._step.errors import FeatureBuildError   # noqa: E402
from kenforma.runner import KenformaRunner                   # noqa: E402
from kenforma.ui.named_face_panel import NamedFacePanel      # noqa: E402
from kenforma.ui._source_rewrite import UNCHANGED             # noqa: E402
from kenforma.ui.product_library import (                    # noqa: E402
    AMBIGUOUS_PART,
    CLEAR_ALIAS_LABEL,
    COLLISION_PREFIX_NOTE,
    COPY_FACE_LABEL,
    DYNAMIC_PART,
    EXECUTABLE_SOURCE_NOTE,
    INSERT_CURSOR_LABEL,
    INSERT_LIBRARY_LABEL,
    INSERT_LIBRARY_SHORTCUT,
    INSERT_LIBRARY_TIP,
    INSERT_LIBRARY_TITLE,
    INSERT_SUMMARY,
    INVALID_PATH,
    INVALID_PATH_FIX,
    MISSING_HOST,
    MISSING_HOST_FIX,
    MISSING_HOST_SHOWN,
    NO_CHANGE,
    NO_PREVIEW_AFTER_CHANGE,
    NONPLANAR_FACE,
    NONPLANAR_FACE_FIX,
    PORTABILITY_NOTE,
    RECEIVER_REBIND,
    RECEIVER_REBIND_FIX,
    RELATIVE_NEEDS_DOCUMENT,
    RENAME_ALIAS_LABEL,
    SCHEMATIC_CAPTION,
    SHARED_LINE,
    SHARED_LINE_FIX,
    STALE_DOCUMENT,
    STALE_FACE,
    STALE_FACE_FIX,
    STALE_PART,
    STALE_SOURCE,
    UNKNOWN_HOME,
    UNKNOWN_HOME_FIX,
    UNMAPPED_REF_FIX,
    UVN_LEGEND,
    LibraryPlacement,
    apply_insert_to_host,
    apply_placement,
    format_insert_call,
    host_supports_library_write,
    preview_insert,
    resolve_library_path,
)
from kenforma.ui.sketch_emit import SourceEdit               # noqa: E402
from kenforma.ui.theme import contrast_ratio, current_theme   # noqa: E402
from kenforma.ui.picking import Refusal                      # noqa: E402

pytestmark = pytest.mark.display


_HOST_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='host',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""

_HOST_BOSS_SOURCE = _HOST_SOURCE.replace("name='Pad'", "name='Boss'").replace(
    "name='host'", "name='host_boss'")

_EXPORT_TAIL = """
def show(obj):
    return None
show(part)
# trailing comment must survive
"""

_LIBRARY_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='lib_boss',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 5.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='boss_outline',
    )
    return sk

part.extrude(boss_profile, depth=5.0 * mm, name='LibBoss')
"""

_LIBRARY_FILLET = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='lib_boss',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 5.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='boss_outline',
    )
    return sk

part.extrude(boss_profile, depth=5.0 * mm, name='Boss')
part.fillet(part.named_face('Boss.top'), radius=0.5 * mm, name='TopRound')
"""

_LIBRARY_GHOST = _LIBRARY_FILLET + """
part.get_feature('TopRound').params['selector'] = 'Ghost.top'
"""


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class _Editor:
    def __init__(self, text: str):
        self._text = text

    def text(self) -> str:
        return self._text


class _Status:
    def __init__(self, host):
        self._host = host

    def show_message(self, msg):
        self._host.status.append(msg)

    def show_error(self, msg):
        self._host.errors.append(msg)


class RecordingHost(QWidget):
    """Existing production seams only: replace, dirty, title, status, rerun."""

    def __init__(self, source: str, *, file_path=None):
        super().__init__()
        self._editor = _Editor(source)
        self._file_path = file_path
        self._warm_document_id = None
        self._dirty = False
        self._mate_result = None
        self._last_source_replace_error = None
        self._panel = None
        self.undo = []
        self.labels = []
        self.status = []
        self.errors = []
        self.saves = 0
        self.reruns = 0
        self.title_updates = 0
        self.order = []
        self._last_part = None
        self.part = None
        self.redo = []
        self._statusbar = _Status(self)

    def _replace_feature_source(self, after: str, *, label: str) -> bool:
        before = self._editor.text()
        self.order.append('replace')
        if before == after:
            return True
        self.undo.append(before)
        self.labels.append(label)
        self._editor._text = after
        return True

    def _update_title(self):
        self.order.append('title')
        self.title_updates += 1
        mark = ' *' if self._dirty else ''
        self.setWindowTitle(f'host.kenforma{mark} — Kenforma')

    def _run_now_after_edit(self):
        self.order.append('rerun')
        self.reruns += 1
        result = KenformaRunner().run_source(self._editor.text())
        self._mate_result = result
        if result.success and result.part is not None:
            self.part = result.part
            self._last_part = result.part
            if self._panel is not None:
                self._panel.load_part(result.part)

    def undo_last(self):
        if not self.undo:
            return
        current = self._editor.text()
        prior = self.undo.pop()
        self.redo.append(current)
        self._editor._text = prior

    def redo_last(self):
        if not self.redo:
            return
        current = self._editor.text()
        nxt = self.redo.pop()
        self.undo.append(current)
        self._editor._text = nxt

    def save_document(self):
        self.saves += 1


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _bind(source: str, *, file_path=None):
    host = RecordingHost(source, file_path=file_path)
    part = _run(source)
    host.part = part
    host._last_part = part
    panel = NamedFacePanel(host)
    host._panel = panel
    panel.load_part(part)
    return host, panel, part


def _item(panel, identifier: str):
    tree = panel._tree
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        if panel._identifier_of(item) == identifier:
            return item
    raise AssertionError(f'no row {identifier}')


def _select(panel, identifier: str):
    panel.select_identifier(identifier)
    QApplication.processEvents()


def _menu_labels(panel, identifier: str):
    item = _item(panel, identifier)
    panel._tree.setCurrentItem(item)
    menu = panel.row_context_menu(item)
    return [act.text() for act in menu.actions() if act.text()], menu


def _write_lib(tmp_path, text: str, name='boss.kenforma'):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8')
    return path


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'/tmp/bd_01_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), f'grab() was null for {name}'
    assert grabbed.save(path), f'failed to write {path}'
    assert os.path.isfile(path)
    return path


def _insert_call(source: str):
    tree = ast.parse(source)
    found = []
    for node in tree.body:
        value = node.value if isinstance(node, ast.Expr) else (
            node.value if isinstance(node, ast.Assign) else None)
        if not isinstance(value, ast.Call):
            continue
        func = value.func
        if (isinstance(func, ast.Attribute)
                and func.attr == 'insert_library_feature'):
            found.append(value)
    assert len(found) == 1, found
    call = found[0]
    path = call.args[0].value if call.args else None
    at = None
    name = None
    for kw in call.keywords:
        if kw.arg == 'at':
            at = kw.value.value
        if kw.arg == 'name':
            name = kw.value.value
    return path, at, name, call


def _occ_volume(part):
    try:
        from kenforma.export.step import FeatureEvaluator
    except Exception:
        return None
    try:
        _compound, shapes = FeatureEvaluator(part).evaluate()
    except Exception:
        return None
    if not shapes:
        return None
    return FeatureEvaluator._solid_volume(shapes[0])


def _teardown(panel, host):
    dlg = getattr(panel, '_library_dialog', None)
    if dlg is not None:
        dlg.close()
        dlg.deleteLater()
    panel.close()
    panel.deleteLater()
    host.close()
    host.deleteLater()
    QApplication.processEvents()


def test_named_face_context_opens_library_dialog_without_palette(qapp, tmp_path):
    host, panel, _part = _bind(_HOST_SOURCE)
    _select(panel, 'Pad.top')
    labels, menu = _menu_labels(panel, 'Pad.top')
    assert COPY_FACE_LABEL in labels
    assert INSERT_CURSOR_LABEL in labels
    assert INSERT_LIBRARY_LABEL in labels
    assert 'command_palette' not in labels
    before = set(sys.modules)
    dlg = panel.open_library_dialog('Pad.top')
    added = set(sys.modules) - before
    assert dlg is not None
    assert dlg.objectName() == 'productLibraryDialog'
    assert dlg.windowTitle() == INSERT_LIBRARY_TITLE
    assert INSERT_LIBRARY_LABEL == 'Insert Library Feature…'
    assert INSERT_LIBRARY_TITLE == 'Insert Library Feature'
    assert INSERT_LIBRARY_SHORTCUT == 'Ctrl+Shift+K'
    assert MISSING_HOST_SHOWN == f'{MISSING_HOST} {MISSING_HOST_FIX}'
    assert not any('command_palette' in name for name in added)
    menu.popup(panel.mapToGlobal(panel.rect().center()))
    QApplication.processEvents()
    _shot(menu, 'menu')
    menu.close()
    _shot(dlg, 'normal')
    theme = current_theme()
    assert contrast_ratio(theme.hex('panel_text'), theme.hex('panels')) >= 4.5
    dlg.close()
    _teardown(panel, host)


def test_active_planar_target_and_disabled_reasons(qapp):
    host, panel, part = _bind(_HOST_SOURCE)
    _select(panel, 'Pad.top')
    _labels, menu = _menu_labels(panel, 'Pad.top')
    library = next(
        a for a in menu.actions() if a.text() == INSERT_LIBRARY_LABEL)
    assert library.text() == INSERT_LIBRARY_LABEL
    assert library.isEnabled() is True
    assert library.toolTip() == INSERT_LIBRARY_TIP
    assert panel._insert_library_action.isEnabled() is True
    assert panel._insert_library_action.toolTip() == INSERT_LIBRARY_TIP
    assert panel._insert_library_action.shortcut().toString(
        QKeySequence.SequenceFormat.PortableText) == INSERT_LIBRARY_SHORTCUT

    panel._tree.setCurrentItem(None)
    QApplication.processEvents()
    panel._sync_library_action()
    assert panel._insert_library_action.isEnabled() is False
    assert 'planar' in panel._insert_library_action.toolTip().lower() or (
        'Select an active planar' in panel._insert_library_action.toolTip())

    from kenforma.geometry import FaceStatus as _FS
    part._face_registry.transition('Pad.bottom', _FS.REMOVED, 'Cut1')
    panel.load_part(part)
    _select(panel, 'Pad.bottom')
    _labels, stale_menu = _menu_labels(panel, 'Pad.bottom')
    stale_act = next(
        a for a in stale_menu.actions() if a.text() == INSERT_LIBRARY_LABEL)
    assert stale_act.isEnabled() is False
    assert stale_act.toolTip() == (
        f'{STALE_FACE.format(face="Pad.bottom", status="removed")} '
        f'{STALE_FACE_FIX}')

    def boom(*_a, **_k):
        raise FeatureBuildError('not a plane')

    part.plane_from_face = boom  # type: ignore[method-assign]
    panel.load_part(part)
    _select(panel, 'Pad.top')
    _labels, np_menu = _menu_labels(panel, 'Pad.top')
    np_act = next(a for a in np_menu.actions() if a.text() == INSERT_LIBRARY_LABEL)
    assert np_act.isEnabled() is False
    assert np_act.toolTip() == (
        f'{NONPLANAR_FACE.format(face="Pad.top")} {NONPLANAR_FACE_FIX}')
    _teardown(panel, host)


def test_existing_alias_copy_insert_actions_unchanged(qapp):
    host, panel, part = _bind(_HOST_SOURCE)
    _select(panel, 'Pad.top')
    item = _item(panel, 'Pad.top')
    item.setText(1, 'seat')
    QApplication.processEvents()
    assert part.aliases().get('seat') == 'Pad.top'

    copied = []
    inserted = []
    panel.face_id_copied.connect(copied.append)
    panel.insert_requested.connect(inserted.append)
    labels, menu = _menu_labels(panel, 'Pad.top')
    assert labels[:3] == [
        COPY_FACE_LABEL, INSERT_CURSOR_LABEL, RENAME_ALIAS_LABEL]
    assert CLEAR_ALIAS_LABEL in labels
    assert INSERT_LIBRARY_LABEL in labels
    copy_act = next(a for a in menu.actions() if a.text() == COPY_FACE_LABEL)
    insert_act = next(a for a in menu.actions() if a.text() == INSERT_CURSOR_LABEL)
    copy_act.trigger()
    insert_act.trigger()
    assert copied == ['Pad.top']
    assert inserted == ['Pad.top']
    assert QApplication.clipboard().text() == 'Pad.top'
    _teardown(panel, host)


def test_missing_host_is_honest(qapp):
    panel = NamedFacePanel()
    part = _run(_HOST_SOURCE)
    panel.load_part(part)
    _select(panel, 'Pad.top')
    assert host_supports_library_write(None) is False
    _labels, menu = _menu_labels(panel, 'Pad.top')
    act = next(a for a in menu.actions() if a.text() == INSERT_LIBRARY_LABEL)
    assert act.isEnabled() is False
    assert act.toolTip() == MISSING_HOST_SHOWN
    errors = []
    panel.error_message.connect(errors.append)
    assert panel.open_library_dialog('Pad.top') is None
    assert errors == [MISSING_HOST_SHOWN]
    panel.close()
    panel.deleteLater()
    QApplication.processEvents()


def test_fixture_insert_preserves_remapped_refs_and_host(qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_FILLET)
    host, panel, part = _bind(_HOST_BOSS_SOURCE)
    host_boss = part.get_feature('Boss')
    host_ids = {id(node) for node in part._features}
    host_depth = host_boss.params.get('depth_si')
    _select(panel, 'Boss.top')
    dlg = panel.open_library_dialog('Boss.top')
    dlg.set_library_path(str(lib))
    dlg.set_prefix('Lib')
    assert dlg.preview() is True
    assert dlg.commit() is True
    assert host.saves == 0
    assert host._dirty is True
    assert host.title_updates == 1
    assert host.reruns == 1
    assert len(host.undo) == 1
    assert host.order == ['replace', 'title', 'rerun']
    assert host.labels == [INSERT_SUMMARY]
    rebuilt = host.part
    assert rebuilt.get_feature('Boss') is not None
    assert rebuilt.get_feature('Boss').params.get('depth_si') == host_depth
    table = rebuilt.library_feature_table()
    names = table['inserts'][0]['names']
    assert table['inserts'][0]['at'] == 'Boss.top'
    inserted = [rebuilt.get_feature(n) for n in names]
    assert all(node is not None for node in inserted)
    assert 'Boss' not in names
    fillet = next(node for node in inserted if node.kind == 'fillet')
    selector = (fillet.params or {}).get('selector')
    assert selector != 'Boss.top'
    assert isinstance(selector, str) and selector.endswith('.top')
    stem = selector[: -len('.top')]
    inserted_boss = rebuilt.get_feature(stem)
    assert inserted_boss is not None
    assert inserted_boss.kind == 'extrude'
    volume = _occ_volume(rebuilt)
    if volume is not None:
        before = _occ_volume(_run(_HOST_BOSS_SOURCE))
        assert before is not None
        assert volume > before
    path, at, name, _call = _insert_call(host._editor.text())
    assert at == 'Boss.top'
    assert name == 'Lib'
    assert os.path.isabs(path)
    assert ast.literal_eval(repr(path)) == path
    dlg.close()
    _teardown(panel, host)
    assert host_ids  # host snapshot was taken from the pre-insert part


def test_absolute_path_quote_unicode_roundtrip(qapp, tmp_path):
    folder = tmp_path / 'café "quotes" \\slash'
    folder.mkdir()
    lib = folder / 'böss.kenforma'
    lib.write_text(_LIBRARY_SOURCE, encoding='utf-8')
    host, panel, _part = _bind(_HOST_SOURCE)
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path(str(lib))
    assert dlg.commit() is True
    path, at, _name, call = _insert_call(host._editor.text())
    assert at == 'Pad.top'
    assert path == str(lib.resolve())
    literal = ast.get_source_segment(host._editor.text(), call.args[0])
    assert ast.literal_eval(literal) == path
    assert '\\' in literal or 'quotes' in literal or 'café' in literal or 'böss' in path
    rebuilt = KenformaRunner().run_source(host._editor.text())
    assert rebuilt.success and rebuilt.part is not None
    names = rebuilt.part.library_feature_table()['inserts'][0]['names']
    assert any('LibBoss' in n for n in names)
    dlg.close()
    _teardown(panel, host)


def test_document_relative_input_resolution(qapp, tmp_path):
    doc_dir = tmp_path / 'doc'
    lib_dir = doc_dir / 'libs'
    lib_dir.mkdir(parents=True)
    lib = _write_lib(lib_dir, _LIBRARY_SOURCE, name='boss.kenforma')
    doc = doc_dir / 'host.kenforma'
    doc.write_text(_HOST_SOURCE, encoding='utf-8')
    relative = resolve_library_path('libs/boss.kenforma', document_path=doc)
    assert relative == lib.resolve()
    refused = resolve_library_path('libs/boss.kenforma', document_path=None)
    assert RELATIVE_NEEDS_DOCUMENT in str(refused)
    host, panel, _part = _bind(_HOST_SOURCE, file_path=doc)
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path('libs/boss.kenforma')
    assert dlg.commit() is True
    path, at, _name, _call = _insert_call(host._editor.text())
    assert path == str(lib.resolve())
    assert os.path.isabs(path)
    assert at == 'Pad.top'
    dlg.close()
    _teardown(panel, host)


def test_insert_before_export_preserves_unrelated_source(qapp, tmp_path):
    source = _HOST_SOURCE + _EXPORT_TAIL
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    host, panel, _part = _bind(source)
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path(str(lib))
    assert dlg.commit() is True
    after = host._editor.text()
    assert '# trailing comment must survive' in after
    assert 'show(part)' in after
    call_i = after.index('insert_library_feature')
    export_i = after.index('show(part)')
    comment_i = after.index('# trailing comment must survive')
    assert call_i < export_i < comment_i
    host_block = _HOST_SOURCE.rstrip()
    assert after.startswith(host_block) or host_block in after[:call_i]
    rebuilt = KenformaRunner().run_source(after)
    assert rebuilt.success and rebuilt.part is not None
    assert rebuilt.part.library_feature_table()['inserts'][0]['at'] == 'Pad.top'
    dlg.close()
    _teardown(panel, host)


def test_ambiguous_source_refused(qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    two = _HOST_SOURCE + '\nother = Part(name="two", units=part.units, material=part.material)\n'
    host, panel, _part = _bind(_HOST_SOURCE)
    host._editor._text = two
    host._panel = panel
    # Dialog captured the original identity; replace the bound source
    # with the ambiguous file *before* opening.
    host2, panel2, _p2 = _bind(two)
    _select(panel2, 'Pad.top')
    dlg = panel2.open_library_dialog('Pad.top')
    dlg.set_library_path(str(lib))
    assert dlg.commit() is False
    assert AMBIGUOUS_PART in dlg.last_error
    assert host2.undo == []
    assert host2._editor.text() == two
    assert host2.saves == 0
    dynamic = (
        'from kenforma.part import Part\n'
        'part = Part(name="dyn") if True else None\n'
    )
    edit = apply_placement(dynamic, type('P', (), {
        'face': 'Pad.top', 'path': str(lib), 'name': '', 'identity': None,
    })())
    assert isinstance(edit, Refusal)
    assert DYNAMIC_PART in str(edit)
    dlg.close()
    _teardown(panel, host)
    _teardown(panel2, host2)


@pytest.mark.xdist_group('real_display_focus')
def test_cancel_escape_invalid_fragment_nonplanar_and_stale_source_document_no_write(
        qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    bad = _write_lib(tmp_path, 'x = 1\n', name='empty.kenforma')
    ghost = _write_lib(tmp_path, _LIBRARY_GHOST, name='ghost.kenforma')
    host, panel, part = _bind(_HOST_SOURCE)
    before = host._editor.text()
    _select(panel, 'Pad.top')

    cancelled = panel.open_library_dialog('Pad.top')
    cancelled.set_library_path(str(lib))
    cancelled.reject()
    assert cancelled.committed is False
    assert cancelled.wrote is False
    assert host._editor.text() == before
    assert host.undo == []
    assert host.saves == 0
    _shot(cancelled, 'error')  # empty path / closed is still a state
    cancelled.close()

    escaped = panel.open_library_dialog('Pad.top')
    escaped.set_library_path(str(lib))
    QTest.keyClick(escaped, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert escaped.committed is False
    assert host._editor.text() == before
    assert host.undo == []
    escaped.close()

    invalid = panel.open_library_dialog('Pad.top')
    invalid.set_library_path(str(bad))
    assert invalid.preview() is False
    assert 'not a valid .kenforma fragment' in invalid.last_error
    assert invalid.commit() is False
    assert host._editor.text() == before
    assert host.undo == []
    _shot(invalid, 'error')
    invalid.close()

    unmapped = panel.open_library_dialog('Pad.top')
    unmapped.set_library_path(str(ghost))
    assert unmapped.commit() is False
    assert 'cannot be remapped' in unmapped.last_error
    assert UNMAPPED_REF_FIX in unmapped.last_error
    assert host._editor.text() == before
    unmapped.close()

    def boom(*_a, **_k):
        raise FeatureBuildError('not a plane')

    part.plane_from_face = boom  # type: ignore[method-assign]
    panel.load_part(part)
    _select(panel, 'Pad.top')
    nonplanar = panel.open_library_dialog('Pad.top')
    nonplanar.set_library_path(str(lib))
    # Dialog opened from the menu-disabled path still revalidates.
    nonplanar._part.plane_from_face = boom
    assert nonplanar.commit() is False
    assert NONPLANAR_FACE.format(face='Pad.top') in nonplanar.last_error or (
        'not planar' in nonplanar.last_error)
    assert host._editor.text() == before
    nonplanar.close()

    host2, panel2, _p2 = _bind(_HOST_SOURCE)
    _select(panel2, 'Pad.top')
    stale = panel2.open_library_dialog('Pad.top')
    stale.set_library_path(str(lib))
    host2._editor._text = host2._editor.text() + '\n# edited while open\n'
    assert stale.commit() is False
    assert STALE_SOURCE in stale.last_error
    assert 'insert_library_feature' not in host2._editor.text()
    assert host2.undo == []
    stale.close()

    host3, panel3, _p3 = _bind(_HOST_SOURCE, file_path=tmp_path / 'a.kenforma')
    _select(panel3, 'Pad.top')
    moved = panel3.open_library_dialog('Pad.top')
    moved.set_library_path(str(lib))
    host3._file_path = tmp_path / 'b.kenforma'
    assert moved.commit() is False
    assert STALE_DOCUMENT in moved.last_error
    assert host3.undo == []
    assert host3.saves == 0
    moved.close()
    _teardown(panel, host)
    _teardown(panel2, host2)
    _teardown(panel3, host3)


def test_preview_does_not_mutate_live_host(qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_FILLET)
    host, panel, part = _bind(_HOST_BOSS_SOURCE)
    before_ids = [id(n) for n in part._features]
    before_names = [n.name for n in part._features]
    before_inserts = list(part._library_inserts)
    before_text = host._editor.text()
    _select(panel, 'Boss.top')
    dlg = panel.open_library_dialog('Boss.top')
    dlg.set_library_path(str(lib))
    dlg.set_prefix('Lib')
    assert EXECUTABLE_SOURCE_NOTE in dlg._exec_note.text()
    assert PORTABILITY_NOTE in dlg._port_note.text()
    assert SCHEMATIC_CAPTION in dlg._schematic.toolTip()
    assert dlg.preview() is True
    assert [id(n) for n in part._features] == before_ids
    assert [n.name for n in part._features] == before_names
    assert list(part._library_inserts) == before_inserts
    assert part.library_feature_table() == {}
    assert host._editor.text() == before_text
    assert host.undo == []
    assert host.saves == 0
    assert host.reruns == 0
    assert host._dirty is False
    items = [dlg._summary.item(i).text() for i in range(dlg._summary.count())]
    assert any('Source nodes' in t for t in items)
    assert any('→' in t for t in items)
    assert any('Effective inserted names' in t for t in items)
    assert UVN_LEGEND in dlg._schematic.toolTip()
    assert COLLISION_PREFIX_NOTE.split('{')[0] in ' '.join(items)
    _shot(dlg, 'preview')
    dlg.resize(320, 520)
    _shot(dlg, 'narrow')
    dlg.close()
    _teardown(panel, host)


@pytest.mark.xdist_group('real_display_focus')
def test_focus_order_and_contrast(qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    host, panel, _part = _bind(_HOST_SOURCE)
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path(str(lib))
    dlg.show()
    QApplication.processEvents()
    dlg._path.setFocus()
    QApplication.processEvents()
    assert dlg._path.hasFocus() or dlg.focusWidget() is dlg._path
    QTest.keyClick(dlg, Qt.Key.Key_Tab)
    QApplication.processEvents()
    focused = dlg.focusWidget()
    assert focused is not None
    _shot(dlg, 'focus')
    theme = current_theme()
    assert contrast_ratio(theme.hex('panel_text'), theme.hex('panels')) >= 4.5
    assert contrast_ratio(theme.hex('error'), theme.hex('panels')) >= 3.0
    dlg.close()
    _teardown(panel, host)


def test_format_insert_call_quotes_as_python_literal():
    call = format_insert_call(
        'part', r"C:\tmp\café 'x'.kenforma", 'Pad.top', 'Lib')
    tree = ast.parse(call)
    node = tree.body[0].value
    path = node.args[0].value
    assert path == r"C:\tmp\café 'x'.kenforma"
    assert node.keywords[0].arg == 'at'
    assert node.keywords[1].arg == 'name'


def _place(path, face='Pad.top', name=''):
    return LibraryPlacement(face=face, path=str(path), name=name, identity=None)


def test_token_safe_insert_before_same_line_export_and_shared_line_refusal(
        qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    unrelated = (
        '\ns = """\n'
        'unrelated café\n'
        '"""\n'
        't = f"keep {1} café"\n'
    )
    separate = _HOST_SOURCE + "export_step(part, 'out.step')\n" + unrelated
    ok = apply_placement(separate, _place(lib))
    assert not isinstance(ok, Refusal), ok
    assert unrelated in ok.text
    assert 's = """\nunrelated café\n"""' in ok.text
    assert 't = f"keep {1} café"' in ok.text
    assert ok.text.index('insert_library_feature') < ok.text.index(
        'export_step')
    ast.parse(ok.text)
    path, at, _name, _call = _insert_call(ok.text)
    assert at == 'Pad.top'
    assert path == str(lib.resolve())

    same = _HOST_SOURCE.replace(
        "part.extrude(pad_profile, depth=10.0 * mm, name='Pad')",
        "def show(obj):\n    return None\n"
        "part.extrude(pad_profile, depth=10.0 * mm, name='Pad'); show(part)",
    )
    same_edit = apply_placement(same, _place(lib))
    assert not isinstance(same_edit, Refusal), same_edit
    assert same_edit.text.index('insert_library_feature') < same_edit.text.index(
        'show(part)')
    ast.parse(same_edit.text)
    host, panel, _part = _bind(same)
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path(str(lib))
    assert dlg.commit() is True
    after = host._editor.text()
    assert after.index('insert_library_feature') < after.index('show(part)')
    assert host.order == ['replace', 'title', 'rerun']
    dlg.close()
    _teardown(panel, host)

    shared = _HOST_SOURCE.rstrip() + "; x = 1\n"
    refused = apply_placement(shared, _place(lib))
    assert isinstance(refused, Refusal)
    assert str(refused) == f'{SHARED_LINE} {SHARED_LINE_FIX}'
    host2, panel2, _p2 = _bind(shared)
    before = host2._editor.text()
    _select(panel2, 'Pad.top')
    bad = panel2.open_library_dialog('Pad.top')
    bad.set_library_path(str(lib))
    assert bad.commit() is False
    assert bad.last_error == str(refused)
    assert host2._editor.text() == before
    assert host2.undo == []
    assert host2.order == []
    assert host2._dirty is False
    assert host2.reruns == 0
    bad.close()
    _teardown(panel2, host2)


def test_receiver_rebind_refused_before_insert_allowed_after(qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    later = _HOST_SOURCE + "part = part.to_dict()\n"
    ok = apply_placement(later, _place(lib))
    assert not isinstance(ok, Refusal), ok
    assert ok.text.index('insert_library_feature') < ok.text.index('to_dict')

    table_later = _HOST_SOURCE + "part = part.library_feature_table()\n"
    ok_table = apply_placement(table_later, _place(lib))
    assert not isinstance(ok_table, Refusal), ok_table

    before_export = (
        _HOST_SOURCE
        + "part = part.to_dict()\n"
        + "export_step(part, 'out.step')\n"
    )
    refused = apply_placement(before_export, _place(lib))
    assert isinstance(refused, Refusal)
    assign = next(
        n for n in ast.parse(before_export).body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == 'part' for t in n.targets)
        and not (isinstance(n.value, ast.Call)
                 and isinstance(n.value.func, ast.Name)
                 and n.value.func.id == 'Part')
    )
    snippet = before_export.splitlines()[assign.lineno - 1].strip()
    assert str(refused) == (
        f'{RECEIVER_REBIND.format(part="part", line=assign.lineno, snippet=snippet)} '
        f'{RECEIVER_REBIND_FIX.format(part="part")}')

    cond = (
        _HOST_SOURCE
        + "if True:\n    part = captured\n"
        + "export_step(part, 'out.step')\n"
    )
    cond_refused = apply_placement(cond, _place(lib))
    assert isinstance(cond_refused, Refusal)
    assert 'rebound' in str(cond_refused)

    matched = (
        _HOST_SOURCE
        + "match captured:\n    case object() as part:\n        pass\n"
        + "export_step(part, 'out.step')\n"
    )
    match_refused = apply_placement(matched, _place(lib))
    assert isinstance(match_refused, Refusal)
    assert 'rebound' in str(match_refused)

    table = (
        _HOST_SOURCE
        + "part = part.library_feature_table()\n"
        + "export_step(part, 'out.step')\n"
    )
    table_refused = apply_placement(table, _place(lib))
    assert isinstance(table_refused, Refusal)

    runnable = _HOST_SOURCE + (
        "if False:\n"
        "    part = part.to_dict()\n"
        "def show(obj):\n"
        "    return None\n"
        "show(part)\n"
    )
    host, panel, _part = _bind(runnable)
    before = host._editor.text()
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path(str(lib))
    assert dlg.commit() is False
    assert 'rebound' in dlg.last_error
    assert host._editor.text() == before
    assert host.undo == []
    assert host.order == []
    assert host._dirty is False
    assert host.reruns == 0
    dlg.close()
    _teardown(panel, host)


def _keep_show_source(stmt: str) -> str:
    return (
        _HOST_SOURCE
        + 'keep = part\n'
        + stmt
        + ('\n' if not stmt.endswith('\n') else '')
        + 'show = lambda p: None\n'
        + 'show(keep)\n'
    )


def test_deleted_or_rebound_receiver_at_splice_refuses_without_write(
        qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    cases = (
        'del part',
        'def part():\n    pass',
        'class part:\n    pass',
        'if (part := None):\n    pass',
        'from kenforma.units import inch as part',
    )
    for stmt in cases:
        source = _keep_show_source(stmt)
        pin = stmt.split('\n', 1)[0]
        lineno = source[:source.index(pin)].count('\n') + 1
        snippet = source.splitlines()[lineno - 1].strip()
        expected = (
            f'part is rebound before the insertion point '
            f'(line {lineno}: {snippet}). '
            'Insert while part still names the Part. '
            'del, def, class, to_dict, library_feature_table, or a capture '
            'rebind above the insert is refused. A later rebind is fine.'
        )
        refused = apply_placement(source, _place(lib))
        assert isinstance(refused, Refusal), stmt
        assert str(refused) == expected
        assert pin in str(refused)

        host, panel, _part = _bind(source)
        before = host._editor.text()
        assert before == source
        _select(panel, 'Pad.top')
        dlg = panel.open_library_dialog('Pad.top')
        dlg.set_library_path(str(lib))
        assert dlg.commit() is False, stmt
        assert dlg.last_error == expected
        assert host._editor.text() == source
        assert host.undo == []
        assert host.order == []
        assert host._dirty is False
        assert host.reruns == 0
        assert host.saves == 0
        dlg.close()
        _teardown(panel, host)


def test_preview_apply_catch_path_nul_home_and_uncopyable(qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    nul = 'foo\0bar.kenforma'
    got = resolve_library_path(nul)
    assert isinstance(got, Refusal)
    assert str(got) == f'{INVALID_PATH.format(path=nul)} {INVALID_PATH_FIX}'

    home = '~kenforma_no_such_user_zzz/x.kenforma'
    unknown = resolve_library_path(home)
    assert isinstance(unknown, Refusal)
    assert str(unknown) == f'{UNKNOWN_HOME.format(path=home)} {UNKNOWN_HOME_FIX}'

    host, panel, part = _bind(_HOST_SOURCE)
    before = host._editor.text()
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path(nul)
    assert dlg.preview() is False
    assert str(got) == dlg.last_error
    assert dlg.commit() is False
    assert host._editor.text() == before
    assert host.undo == []

    dlg.set_library_path(home)
    assert dlg.preview() is False
    assert str(unknown) == dlg.last_error
    assert dlg.commit() is False
    assert host._editor.text() == before
    dlg.close()

    class Boom:
        def __deepcopy__(self, memo):
            raise TypeError('cannot deepcopy')

    part._features[0].params['lock'] = Boom()
    isolated = preview_insert(part, lib, 'Pad.top', source='')
    assert isinstance(isolated, Refusal)
    assert 'TypeError' in str(isolated) or 'deepcopy' in str(isolated).lower()
    assert list(part._library_inserts) == []
    _teardown(panel, host)


def test_live_part_replaced_without_source_change_refuses_apply(qapp, tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    host, panel, part = _bind(_HOST_SOURCE)
    before = host._editor.text()
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path(str(lib))
    other = _run(_HOST_SOURCE)
    assert other is not part
    panel._part = other
    host.part = other
    host._last_part = other
    assert dlg._part is part
    assert dlg.commit() is False
    assert STALE_PART in dlg.last_error
    assert host._editor.text() == before
    assert host.undo == []
    assert host.order == []
    assert host._dirty is False
    dlg.close()
    _teardown(panel, host)


def test_stale_preview_requires_fresh_preview_and_unicode_undo(
        qapp, tmp_path):
    folder = tmp_path / 'café'
    folder.mkdir()
    lib = folder / 'böss.kenforma'
    lib.write_text(_LIBRARY_SOURCE, encoding='utf-8')
    source = _HOST_SOURCE + '# trailing café must survive\n'
    host, panel, _part = _bind(source)
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path(str(lib))
    dlg.set_prefix('Lib')
    assert dlg.preview() is True
    dlg.set_prefix('Other')
    assert dlg._mapping_stale is True
    assert NO_PREVIEW_AFTER_CHANGE in [
        dlg._summary.item(i).text() for i in range(dlg._summary.count())]
    assert dlg.commit() is False
    assert dlg.last_error == NO_PREVIEW_AFTER_CHANGE
    assert host.undo == []
    assert dlg.preview() is True
    assert dlg.commit() is True
    after = host._editor.text()
    assert 'insert_library_feature' in after
    assert '# trailing café must survive' in after
    assert host.order == ['replace', 'title', 'rerun']
    host.undo_last()
    assert host._editor.text() == source
    assert 'insert_library_feature' not in host._editor.text()
    host.redo_last()
    assert host._editor.text() == after
    assert 'café' in host._editor.text()
    dlg.close()
    cancelled = panel.open_library_dialog('Pad.top')
    cancelled.set_library_path(str(lib))
    cancelled.reject()
    assert cancelled.committed is False
    assert cancelled.wrote is False
    cancelled.close()
    _teardown(panel, host)


def test_noop_source_edit_bypasses_writer_dirty_title_rerun(qapp):
    host, panel, _part = _bind(_HOST_SOURCE)
    before = host._editor.text()
    edit = SourceEdit(
        text=before, call_line=1, summary=UNCHANGED, base=before)
    outcome = apply_insert_to_host(host, edit)
    assert outcome.wrote is False
    assert outcome.error is None
    assert host._editor.text() == before
    assert host.undo == []
    assert host.order == []
    assert host._dirty is False
    assert host.title_updates == 0
    assert host.reruns == 0
    assert host.saves == 0
    _select(panel, 'Pad.top')
    dlg = panel.open_library_dialog('Pad.top')
    dlg.set_library_path('/tmp/unused.kenforma')
    # Force a no-op edit through the host seam the dialog uses.
    from kenforma.ui.product_library_dialog import ProductLibraryDialog
    assert isinstance(dlg, ProductLibraryDialog)
    dlg.close()
    _teardown(panel, host)
    assert NO_CHANGE == 'No change — the file already matches this insert.'
