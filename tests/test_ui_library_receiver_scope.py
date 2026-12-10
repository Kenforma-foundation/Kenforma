"""
tests/test_ui_library_receiver_scope.py
=======================================
Product Library insert: module-global receiver-rebind guard.

Emitter pins live on ``apply_placement``. Real-dialog pins drive the
shipped library dialog commit through the Named Faces host seam.
Helpers are copied from ``test_ui_library_face_panel.py`` (not imported).
"""

from __future__ import annotations

import ast
import os

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtGui import QPalette                                 # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget                # noqa: E402

from kenforma.runner import KenformaRunner                       # noqa: E402
from kenforma.ui.named_face_panel import NamedFacePanel          # noqa: E402
from kenforma.ui.picking import Refusal                          # noqa: E402
from kenforma.ui.product_library import (                        # noqa: E402
    LibraryPlacement,
    apply_placement,
)
from kenforma.ui.sketch_emit import SourceEdit                   # noqa: E402
from kenforma.ui.theme import (                                  # noqa: E402
    PALETTE_A_NAME,
    PALETTE_B_NAME,
    current_theme,
    set_current_theme,
)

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

_VALID_PREFIXES = (
    ('arg', 'def identity(part):\n    return part\n', 'def identity(part):'),
    ('local', 'def helper():\n    part=None\n    return part\n', 'part=None'),
    ('lambda', 'identity=lambda part:part\n', 'identity=lambda part:part'),
    ('class_attr', 'class Holder:\n    part=None\n', 'part=None'),
    ('comprehension', 'seen=[part for part in (1,2)]\n',
     'seen=[part for part in (1,2)]'),
    ('global_read', 'def current():\n    global part\n    return part\n',
     'global part'),
    ('nonlocal',
     'def make():\n    part=1\n    def inner():\n'
     '        nonlocal part\n        part=2\n    return inner\n',
     'part=1'),
)

_REFUSE_PREFIXES = (
    ('units_import_as', 'from kenforma.units import inch as part\n',
     'from kenforma.units import inch as part'),
    ('global_store', 'def make():\n    global part\n    part = None\n',
     'part = None'),
    ('walrus_comp', '[(part := 1) for _ in (0,)]\n',
     '[(part := 1) for _ in (0,)]'),
    ('def_part', 'def part():\n    pass\n', 'def part():'),
    ('class_part', 'class part:\n    pass\n', 'class part:'),
    ('class_global_store',
     'class Holder:\n    global part\n    part = None\n',
     'part = None'),
    ('method_global_store',
     'class Holder:\n    def method(self):\n        global part\n'
     '        part = None\n',
     'part = None'),
    ('class_global_def_part',
     'class C:\n    global part\n    def part(self): ...\n',
     'def part(self):'),
    ('nested_class_global_store',
     'def outer():\n    class Inner:\n        global part\n'
     '        part = None\n',
     'part = None'),
    ('lambda_default_walrus',
     'f = lambda x=(part := 1): x\n',
     '(part := 1)'),
    ('try_rebind',
     'try:\n    part = None\nexcept Exception:\n    pass\n',
     'part = None'),
    ('if_in_def_global',
     'def make():\n    if True:\n        global part\n        part = None\n',
     'part = None'),
    ('def_default_walrus',
     'def f(x=(part := 1)):\n    pass\n',
     '(part := 1)'),
    ('nested_def_inherit',
     'def outer():\n    global part\n    def part():\n        pass\n',
     'def part():'),
)

_DYNAMIC_PREFIXES = (
    ('globals_sub', "globals()['part'] = None\n", "globals()['part'] = None"),
    ('globals_update', 'globals().update(part=None)\n',
     'globals().update(part=None)'),
    ('globals_setitem', "globals().__setitem__('part', None)\n",
     "globals().__setitem__('part', None)"),
    ('vars_sub', "vars()['part'] = None\n", "vars()['part'] = None"),
    ('setattr',
     "import sys\nsetattr(sys.modules[__name__], 'part', None)\n",
     "setattr(sys.modules[__name__], 'part', None)"),
    ('globals_alias', "g = globals()\ng['part'] = None\n",
     "g['part'] = None"),
    ('globals_alias_ann', "g: dict = globals()\ng['part'] = None\n",
     "g['part'] = None"),
    ('vars_alias', "v = vars()\nv['part'] = None\n",
     "v['part'] = None"),
)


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


def _select(panel, identifier: str):
    panel.select_identifier(identifier)
    QApplication.processEvents()


def _write_lib(tmp_path, text: str, name='boss.kenforma'):
    path = tmp_path / name
    path.write_text(text, encoding='utf-8')
    return path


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


def _place(path, face='Pad.top', name=''):
    return LibraryPlacement(face=face, path=str(path), name=name, identity=None)


def _line_hit(source: str, needle: str) -> tuple[int, str]:
    for lineno, line in enumerate(source.splitlines(), 1):
        if needle in line:
            return lineno, line.strip()
    raise AssertionError(f'no line containing {needle!r}')


def _prepend(prefix: str) -> str:
    return prefix + _HOST_SOURCE


def _append(suffix: str) -> str:
    extra = suffix if suffix.endswith('\n') else suffix + '\n'
    return _HOST_SOURCE + extra


def _chrome(app):
    return app.styleSheet(), QPalette(app.palette())


def _assert_chrome(app, sheet, pal):
    assert app.styleSheet() == sheet
    assert app.palette() == pal


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'/tmp/batch-l3-library-receiver-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), f'grab() was null for {name}'
    assert grabbed.save(path), f'failed to write {path}'
    assert os.path.isfile(path)
    return path


@pytest.mark.parametrize(
    'label,prefix,_needle', _VALID_PREFIXES, ids=[row[0] for row in _VALID_PREFIXES])
def test_scoped_local_prefixes_accept_insert(tmp_path, label, prefix, _needle):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    source = _prepend(prefix)
    got = apply_placement(source, _place(lib))
    assert not isinstance(got, Refusal), (label, got)
    assert isinstance(got, SourceEdit)
    assert got.text.count('insert_library_feature') == 1


@pytest.mark.parametrize(
    'label,prefix,needle', _REFUSE_PREFIXES, ids=[row[0] for row in _REFUSE_PREFIXES])
def test_module_global_rebind_before_slot_refuses(
        tmp_path, label, prefix, needle):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    source = _prepend(prefix)
    lineno, snippet = _line_hit(source, needle)
    expected = (
        f'part is rebound before the insertion point '
        f'(line {lineno}: {snippet}). '
        'Insert while part still names the Part. '
        'del, def, class, to_dict, library_feature_table, or a capture '
        'rebind above the insert is refused. A later rebind is fine.'
    )
    got = apply_placement(source, _place(lib))
    assert isinstance(got, Refusal), label
    assert str(got) == expected


@pytest.mark.parametrize(
    'label,prefix,needle',
    _DYNAMIC_PREFIXES,
    ids=[row[0] for row in _DYNAMIC_PREFIXES])
def test_dynamic_rebind_before_slot_refuses(tmp_path, label, prefix, needle):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    source = _prepend(prefix)
    lineno, snippet = _line_hit(source, needle)
    expected = (
        f'part is replaced indirectly before the insertion point '
        f'(line {lineno}: {snippet}). '
        'That code writes part through globals(), vars(), or setattr. '
        'Assign your shape to a new name such as shape and insert that, '
        'leaving part alone.'
    )
    got = apply_placement(source, _place(lib))
    assert isinstance(got, Refusal), label
    assert str(got) == expected


@pytest.mark.parametrize(
    'label,stmt,_needle',
    _VALID_PREFIXES + _REFUSE_PREFIXES + _DYNAMIC_PREFIXES,
    ids=[row[0] for row in _VALID_PREFIXES + _REFUSE_PREFIXES + _DYNAMIC_PREFIXES])
def test_same_bindings_after_slot_do_not_refuse(
        tmp_path, label, stmt, _needle):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    source = _append(stmt)
    got = apply_placement(source, _place(lib))
    assert not isinstance(got, Refusal), (label, got)
    assert isinstance(got, SourceEdit)
    assert got.text.count('insert_library_feature') == 1
    assert got.text.index('insert_library_feature') < got.text.index(
        stmt.splitlines()[0])


def test_star_import_before_insert_matches_main(tmp_path):
    """Main skips extra_unit_binding kind 'star' (name '*'); keep that."""
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    source = _prepend('from kenforma.units import *\n')
    got = apply_placement(source, _place(lib))
    assert not isinstance(got, Refusal), got
    assert isinstance(got, SourceEdit)
    assert got.text.count('insert_library_feature') == 1


def test_fail_closed_on_kind_allow_list_would_drop(tmp_path, monkeypatch):
    from kenforma.ui import product_library as pl

    real = pl.extra_unit_binding

    def wrapped(node, top_unit_imports, watch, created_aliases=None):
        extra = real(node, top_unit_imports, watch, created_aliases)
        if extra is not None and extra[1] == 'rebound' and extra[2] == 'part':
            return (extra[0], 'misleading', extra[2], extra[3])
        return extra

    monkeypatch.setattr(pl, 'extra_unit_binding', wrapped)
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    source = _HOST_SOURCE + "part = captured\nexport_step(part, 'out.step')\n"
    lineno, snippet = _line_hit(source, 'part = captured')
    expected = (
        f'part is rebound before the insertion point '
        f'(line {lineno}: {snippet}). '
        'Insert while part still names the Part. '
        'del, def, class, to_dict, library_feature_table, or a capture '
        'rebind above the insert is refused. A later rebind is fine.'
    )
    got = apply_placement(source, _place(lib))
    assert isinstance(got, Refusal)
    assert str(got) == expected


def test_dialog_arg_prefix_commits_once(qapp, tmp_path):
    app = QApplication.instance()
    sheet, pal = _chrome(app)
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    source = _prepend('def identity(part):\n    return part\n')
    host = panel = dlg = None
    try:
        host, panel, _part = _bind(source)
        _select(panel, 'Pad.top')
        dlg = panel.open_library_dialog('Pad.top')
        dlg.set_library_path(str(lib))
        assert dlg.commit() is True
        assert host._editor.text().count('insert_library_feature') == 1
        assert len(host.undo) == 1
        assert host.reruns == 1
        assert host.order == ['replace', 'title', 'rerun']
    finally:
        if dlg is not None:
            dlg.close()
            dlg.deleteLater()
        if panel is not None and host is not None:
            _teardown(panel, host)
        elif host is not None:
            host.close()
            host.deleteLater()
            QApplication.processEvents()
        _assert_chrome(app, sheet, pal)


def test_dialog_units_import_as_refuses_without_write(qapp, tmp_path):
    app = QApplication.instance()
    sheet, pal = _chrome(app)
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    source = _prepend('from kenforma.units import inch as part\n')
    lineno, snippet = _line_hit(source, 'from kenforma.units import inch as part')
    expected = (
        f'part is rebound before the insertion point '
        f'(line {lineno}: {snippet}). '
        'Insert while part still names the Part. '
        'del, def, class, to_dict, library_feature_table, or a capture '
        'rebind above the insert is refused. A later rebind is fine.'
    )
    host = panel = dlg = None
    try:
        host, panel, _part = _bind(source)
        before = host._editor.text()
        undo, order, reruns, dirty, saves = (
            list(host.undo), list(host.order), host.reruns,
            host._dirty, host.saves)
        _select(panel, 'Pad.top')
        dlg = panel.open_library_dialog('Pad.top')
        dlg.set_library_path(str(lib))
        assert dlg.commit() is False
        assert dlg.last_error == expected
        assert host._editor.text() == before == source
        assert host.undo == undo == []
        assert host.order == order == []
        assert host.reruns == reruns == 0
        assert host._dirty is dirty is False
        assert host.saves == saves == 0
    finally:
        if dlg is not None:
            dlg.close()
            dlg.deleteLater()
        if panel is not None and host is not None:
            _teardown(panel, host)
        elif host is not None:
            host.close()
            host.deleteLater()
            QApplication.processEvents()
        _assert_chrome(app, sheet, pal)


def test_dynamic_rebind_refusal_screenshots(qapp, tmp_path):
    app = QApplication.instance()
    sheet, pal = _chrome(app)
    prev = current_theme().name
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    source = _prepend("globals()['part'] = None\n")
    lineno, snippet = _line_hit(source, "globals()['part'] = None")
    expected = (
        f'part is replaced indirectly before the insertion point '
        f'(line {lineno}: {snippet}). '
        'That code writes part through globals(), vars(), or setattr. '
        'Assign your shape to a new name such as shape and insert that, '
        'leaving part alone.'
    )
    try:
        for theme_name in (PALETTE_A_NAME, PALETTE_B_NAME):
            set_current_theme(theme_name, settings=None)
            host = panel = dlg = None
            try:
                host, panel, _part = _bind(source)
                _select(panel, 'Pad.top')
                dlg = panel.open_library_dialog('Pad.top')
                dlg.set_library_path(str(lib))
                assert dlg.commit() is False
                assert dlg.last_error == expected
                dlg.resize(720, 640)
                _shot(dlg, theme_name)
            finally:
                if dlg is not None:
                    dlg.close()
                    dlg.deleteLater()
                if panel is not None and host is not None:
                    _teardown(panel, host)
                QApplication.processEvents()
    finally:
        set_current_theme(prev, settings=None)
        app.setStyleSheet(sheet)
        app.setPalette(pal)
        _assert_chrome(app, sheet, pal)


def test_apply_placement_parses_emitted_source(tmp_path):
    lib = _write_lib(tmp_path, _LIBRARY_SOURCE)
    got = apply_placement(_HOST_SOURCE, _place(lib))
    assert isinstance(got, SourceEdit)
    ast.parse(got.text)
