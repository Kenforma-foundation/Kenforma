"""
tests/test_ui_loft_options_panel.py
===================================
Advanced loft options on the existing Edit Loft / Edit Cut Loft
form: guides, connectors, and centerline.

Offscreen Qt (``QT_QPA_PLATFORM=offscreen``). Screenshots are
``widget.grab()`` to ``/tmp/ui_11_x_*.png`` — dialog backing store,
not a GPU viewport and not OCC HLR. Rebuild proofs use
``KenformaRunner.run_source`` and feature params; OCC solids are
asserted only when pythonocc-core imports.
"""

from __future__ import annotations

import ast
import math
import os
import types

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                      # noqa: E402
from PyQt6.QtTest import QTest                                   # noqa: E402
from PyQt6.QtWidgets import (                                    # noqa: E402
    QApplication, QDialog, QLineEdit, QPushButton, QWidget,
)

from kenforma.runner import KenformaRunner                       # noqa: E402
from kenforma.ui.feature_edit import LoftEdit, apply_edit        # noqa: E402
from kenforma.ui.loft_dialog import LoftDialog, ask_loft_edit    # noqa: E402
from kenforma.ui.picking import Refusal                          # noqa: E402
from kenforma.ui.product_loft_options import (                   # noqa: E402
    ADVANCED_BUTTON,
    CELL_GRAMMAR,
    CONNECTOR_ARITY,
    CONNECTOR_MUST_BE_POINT,
    CONNECTOR_MUST_BE_POINT_FIX,
    MISSING_HOST_TIP,
    MUTUAL_EXCLUSION,
    NONFINITE,
    OPTIONS_UNCHANGED,
    STALE_DOCUMENT,
    STALE_SOURCE,
    ConnectorPoint,
    LoftAdvancedWrite,
    apply_loft_advanced,
    document_token,
    host_supports_loft_advanced,
    parse_loft_advanced,
)
from kenforma.ui.product_loft_options_dialog import (            # noqa: E402
    LoftOptionsDialog,
    parse_connector_cell,
)
from kenforma.ui.source_undo import SourceUndoStack              # noqa: E402
from kenforma.ui.theme import (                                  # noqa: E402
    PALETTE_A_NAME, PALETTE_B_NAME, chrome_tokens, contrast_ratio,
    current_theme, set_current_theme,
)


_HEADER = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='duct',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='s0')
def s0(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

top = part.offset_plane(part.XY_plane, offset=20 * mm)

@part.sketch(top, name='s1')
def s1(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (10 * mm, 0 * mm),
        (10 * mm, 10 * mm), (0 * mm, 10 * mm),
    ])
    return sk

@part.sketch(part.XZ_plane, name='rail')
def rail(sk):
    a = sk.point(0 * mm, 0 * mm, name='a')
    b = sk.point(0 * mm, 20 * mm, name='b')
    sk.line(a, b, name='g')
    return sk

rail()

@part.sketch(part.XZ_plane, name='C1')
def c1(sk):
    a = sk.point(5 * mm, 0 * mm, name='a')
    b = sk.point(5 * mm, 20 * mm, name='b')
    sk.line(a, b, name='cl')
    return sk

c1()
"""

LOFT_SOURCE = _HEADER + "part.loft(s0, s1, name='Duct')\n"
GUIDES_SOURCE = _HEADER + "part.loft(s0, s1, guides=rail, name='Duct')\n"
CONNECTORS_SOURCE = _HEADER + (
    "part.loft(s0, s1, connectors=[((0 * mm, 0 * mm), (0 * mm, 0 * mm))], "
    "name='Duct')\n"
)
CENTERLINE_SOURCE = _HEADER + "part.loft(s0, s1, centerline='C1', name='Duct')\n"
COMBINED_SOURCE = _HEADER + (
    "part.loft(s0, s1, connectors=[((0 * mm, 0 * mm), (0 * mm, 0 * mm))], "
    "centerline='C1', name='Duct')\n"
)
QUOTED_GUIDE_SOURCE = _HEADER + (
    "rail_fn = rail\n"
    "part.loft(s0, s1, guides='Rail', name='Duct')\n"
)
TINY_CONNECTOR_SOURCE = (
    _HEADER.replace(
        'from kenforma.units import UnitSystem, mm',
        'from kenforma.units import UnitSystem, mm, inch',
    )
    + "part.loft(s0, s1, connectors=[((0.00001 * mm, 1.23456789123 * mm), "
      "(-1.23456789 * inch, 2. * inch))], name='Duct')\n"
)
UTF8_SOURCE = (
    "幅 = 1\n# Café before the call\n"
) + _HEADER + "part.loft(s0, s1, name='Duct')  #tail padding here\n"
YARD_SOURCE = (
    _HEADER.replace(
        'from kenforma.units import UnitSystem, mm',
        'from kenforma.units import UnitSystem, mm, yard',
    )
    + "part.loft(s0, s1, name='Duct')\n"
)
QUALIFIED_SOURCE = (
    _HEADER.replace(
        'from kenforma.units import UnitSystem, mm',
        'import kenforma.units as u\nfrom kenforma.units import UnitSystem, mm',
    )
    + "part.loft(s0, s1, connectors=[((1.0 * u.inch, 0.0 * u.inch), "
      "(1.0 * u.inch, 0.0 * u.inch))], name='Duct')\n"
)
COMMENTED_SOURCE = _HEADER + """\
part.loft(
    s0, s1,  # sections
    name='Duct',  # keep
)
"""
COMPUTED_SOURCE = _HEADER + "part.loft(s0, s1, guides=more_guides(), name='Duct')\n"
CUT_SOURCE = _HEADER + """\
@part.sketch(part.XY_plane, name='block')
def block(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (50 * mm, 0 * mm),
        (50 * mm, 50 * mm), (0 * mm, 50 * mm),
    ])
    return sk

part.extrude(block, depth=50 * mm, name='Cube')
part.cut_loft(s0, s1, name='Bore', smooth=True)
"""

_LIVE = ('s0', 's1', 'rail', 'C1')
_ZERO = ConnectorPoint(
    kind='xy', x=0.0, y=0.0, unit='mm', unit_alias='mm')
_TEN = ConnectorPoint(
    kind='xy', x=10.0, y=0.0, unit='mm', unit_alias='mm')


def _connector_type_text(name: str, found: str) -> str:
    return (
        f"Connector '{name}' must be a sketch point or vertex; got {found}. "
        'Pick a sketch point or vertex.')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class _Status:
    def __init__(self):
        self.messages = []
        self.errors = []

    def show_message(self, text):
        self.messages.append(str(text))

    def show_error(self, text):
        self.errors.append(str(text))


class _RecordingEditor:
    def __init__(self, text):
        self._text = text
        self.replace_calls = []
        self.save_calls = 0
        self.line = None

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text

    def go_to_line(self, line):
        self.line = line

    def save(self, *args, **kwargs):
        del args, kwargs
        self.save_calls += 1
        return True

    def replace_spans(self, edits, *, label, source_undo=None):
        self.replace_calls.append(
            {'edits': list(edits), 'label': label})
        before = self._text
        parsed = []
        for start, end, expected, replacement in edits:
            if start < 0 or end < start or end > len(before):
                return 'The code at that span changed. Nothing was written.'
            if before[start:end] != expected:
                return 'The code at that span changed. Nothing was written.'
            parsed.append((start, end, expected, replacement))
        changing = [row for row in parsed if row[2] != row[3]]
        if not changing:
            return None
        text = before
        for start, end, _expected, replacement in sorted(
                changing, key=lambda row: row[0], reverse=True):
            text = text[:start] + replacement + text[end:]
        self._text = text
        push = getattr(source_undo, 'push', None)
        if text != before and callable(push):
            push(label, before, text)
        return None


class _RecordingHost(QWidget):
    def __init__(self, source, part=None):
        super().__init__()
        self._editor = _RecordingEditor(source)
        self._statusbar = _Status()
        self._last_part = part
        self._dirty = False
        self._file_path = None
        self._temp_path = None
        self._mate_result = None
        self._selected_feature_name = 'Duct'
        self._source_undo = SourceUndoStack()
        self._auto_run_cb = None
        self._last_source_replace_error = None
        self._last_run = None
        self.title_updates = 0
        self.reruns = 0
        self.window_titles = []

    def _update_title(self):
        self.title_updates += 1
        dirty = ' *' if self._dirty else ''
        title = f'Untitled{dirty} — Kenforma'
        self.window_titles.append(title)
        self.setWindowTitle(title)

    def _run_now_after_edit(self):
        self.reruns += 1
        result = KenformaRunner().run_source(self._editor.text())
        self._last_run = result
        if result.success and result.part is not None:
            self._last_part = result.part

    def _refresh_undo_redo_actions(self):
        return None

    def _feature_source_undo(self):
        mark = getattr(self._source_undo, 'as_feature', None)
        return mark() if callable(mark) else self._source_undo

    def _replace_feature_source(self, after, *, label):
        from kenforma.ui.hole_emit import replacement_span
        from kenforma.ui.source_undo import apply_replace_spans

        before = self._editor.text()
        span = replacement_span(before, after)
        if span is None:
            return True
        message = apply_replace_spans(
            self._editor.replace_spans,
            [span],
            label=label,
            source_undo=self._feature_source_undo(),
        )
        if message:
            self._last_source_replace_error = message
            self._statusbar.show_error(message)
            return False
        self._last_source_replace_error = None
        return True

    def save(self, *args, **kwargs):
        del args, kwargs
        return self._editor.save()


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _bind_mainwindow(host):
    from kenforma.ui.mainwindow import KenformaMainWindow

    host._replace_feature_source = types.MethodType(
        KenformaMainWindow._replace_feature_source, host)
    host._apply_replace_spans = types.MethodType(
        KenformaMainWindow._apply_replace_spans, host)
    host._feature_source_undo = types.MethodType(
        KenformaMainWindow._feature_source_undo, host)
    host._ask_loft_edit = types.MethodType(
        KenformaMainWindow._ask_loft_edit, host)
    host._edit_feature = types.MethodType(
        KenformaMainWindow._edit_feature, host)
    host._selected_feature = types.MethodType(
        KenformaMainWindow._selected_feature, host)
    host._document_length_unit = types.MethodType(
        KenformaMainWindow._document_length_unit, host)
    host._sweep_sketch_names = types.MethodType(
        KenformaMainWindow._sweep_sketch_names, host)
    host._auto_is_on = types.MethodType(
        KenformaMainWindow._auto_is_on, host)
    return host


def _host(source, part=None, *, bind=False):
    if part is None:
        part = _run(source)
    host = _RecordingHost(source, part)
    if bind:
        _bind_mainwindow(host)
    return host


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'/tmp/ui_11_x_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), f'grab() was null for {name}'
    assert grabbed.save(path), f'failed to write {path}'
    assert os.path.isfile(path)
    return path


def _loft_call(source: str):
    tree = ast.parse(source)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in ('loft', 'cut_loft'):
            found.append(node)
    assert len(found) == 1, found
    return found[0]


def _kw(call, name: str):
    return next((kw.value for kw in call.keywords if kw.arg == name), None)


def _assert_params(part, name, **expect):
    node = part.get_feature(name)
    params = dict(node.params)
    for key, value in expect.items():
        if value is None:
            assert key not in params, params
        else:
            assert params[key] == value, (key, params.get(key), value)
    return node


def _occ_volume(part):
    try:
        import OCC.Core  # noqa: F401
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from kenforma.export.step import FeatureEvaluator
    except Exception:
        return None
    try:
        _compound, solids = FeatureEvaluator(part).evaluate()
    except Exception:
        return None
    if not solids:
        return None
    props = GProp_GProps()
    brepgprop.VolumeProperties(solids[0], props)
    return float(props.Mass())


def _occ_connector_edge(part):
    try:
        import OCC.Core  # noqa: F401
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from kenforma.export.step import FeatureEvaluator
    except Exception:
        return None
    try:
        _compound, solids = FeatureEvaluator(part).evaluate()
    except Exception:
        return None
    if not solids:
        return None

    def near(a, b, tol=1e-3):
        return math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]) <= tol

    want_a, want_b = (0.0, 0.0, 0.0), (10.0, 0.0, 20.0)
    walk = TopExp_Explorer(solids[0], TopAbs_EDGE)
    while walk.More():
        curve = BRepAdaptor_Curve(walk.Current())
        p0 = curve.Value(curve.FirstParameter())
        p1 = curve.Value(curve.LastParameter())
        a = (float(p0.X()), float(p0.Y()), float(p0.Z()))
        b = (float(p1.X()), float(p1.Y()), float(p1.Z()))
        if ((near(a, want_a) and near(b, want_b))
                or (near(a, want_b) and near(b, want_a))):
            return True
        walk.Next()
    return False


def _write(source, name, **fields):
    edit = LoftAdvancedWrite(
        name=name,
        live_sketches=_LIVE,
        snapshot_source=source,
        **fields,
    )
    return apply_loft_advanced(source, edit)


def test_existing_loft_dialog_opens_advanced(qapp, monkeypatch):
    part = _run(LOFT_SOURCE)
    host = _host(LOFT_SOURCE, part)
    opened = {}

    def fake_exec(self):
        opened['title'] = self.windowTitle()
        opened['sections'] = self._sections.text()
        opened['mode'] = self.mode()
        opened['object'] = self.objectName()
        opened['apply'] = self._apply_btn.objectName()
        _shot(self, 'opened')
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(LoftOptionsDialog, 'exec', fake_exec)
    dialog = LoftDialog(
        host, sketches=('s0', 's1'), title='Edit Loft: Duct',
        live_sketches=_LIVE, feature_name='Duct')
    btn = dialog.findChild(QPushButton, 'loftAdvancedOptions')
    assert btn is not None
    assert btn.isEnabled() is True
    assert btn.text() == ADVANCED_BUTTON
    assert dialog._note.text() == (
        'Sections are the loft profiles. Guides, connectors, and a '
        'centerline are edited from Guides, connectors, centerline…')
    inputs = [
        w.objectName() for w in dialog.findChildren(QLineEdit)
        if w.isEnabled() and not w.isReadOnly()]
    assert inputs == ['loftSectionsEdit']
    dialog._advanced.click()
    assert opened['object'] == 'loftAdvancedDialog'
    assert 'Duct' in opened['title']
    assert 's0' in opened['sections'] and 's1' in opened['sections']
    assert opened['mode'] == 'none'
    assert opened['apply'] == 'loftAdvancedApply'
    dialog.close()


def test_cut_loft_preserves_kind_name_and_other_kwargs(qapp):
    part = _run(CUT_SOURCE)
    host = _host(CUT_SOURCE, part)
    host._selected_feature_name = 'Bore'
    snap = parse_loft_advanced(CUT_SOURCE, 'Bore', unit='mm')
    assert not isinstance(snap, Refusal)
    assert snap.call_kind == 'cut_loft'
    assert snap.other_kwargs == ('name', 'smooth')
    dlg = LoftOptionsDialog(
        host, snapshot=snap, live_sketches=_LIVE + ('block',))
    dlg.set_connectors([(_ZERO, _ZERO)])
    _shot(dlg, 'cut_loft')
    assert dlg.apply_advanced() is True
    text = host._editor.text()
    call = _loft_call(text)
    assert call.func.attr == 'cut_loft'
    assert _kw(call, 'name').value == 'Bore'
    assert _kw(call, 'smooth').value is True
    assert _kw(call, 'connectors') is not None
    rebuilt = host._last_part
    node = _assert_params(
        rebuilt, 'Bore',
        sketches=['s0', 's1'],
        connectors=[[[0.0, 0.0], [0.0, 0.0]]],
        smooth=True,
        hollow=True,
        guides=None,
        centerline=None,
    )
    assert node.kind == 'loft'
    assert node.name == 'Bore'
    dlg.close()


def test_guides_connectors_centerline_prefill_and_edit(qapp):
    shots = {}
    # Guides
    g_part = _run(GUIDES_SOURCE)
    g_host = _host(GUIDES_SOURCE, g_part)
    g_snap = parse_loft_advanced(GUIDES_SOURCE, 'Duct')
    assert g_snap.guides == ('rail',)
    g_dlg = LoftOptionsDialog(g_host, snapshot=g_snap, live_sketches=_LIVE)
    assert g_dlg.mode() == 'guides'
    assert g_dlg.guides() == ('rail',)
    shots['guides'] = _shot(g_dlg, 'guides')
    g_dlg.set_guides(())
    g_dlg.set_mode('none')
    assert g_dlg.apply_advanced() is True
    _assert_params(g_host._last_part, 'Duct', guides=None)
    g_dlg.close()

    # Connectors
    c_part = _run(CONNECTORS_SOURCE)
    c_host = _host(CONNECTORS_SOURCE, c_part)
    c_snap = parse_loft_advanced(CONNECTORS_SOURCE, 'Duct')
    assert len(c_snap.connectors) == 1
    assert c_snap.connectors[0][0].x == 0.0
    c_dlg = LoftOptionsDialog(c_host, snapshot=c_snap, live_sketches=_LIVE)
    assert c_dlg.mode() == 'connectors'
    shots['connectors'] = _shot(c_dlg, 'connectors')
    shots['correspondence'] = _shot(c_dlg._preview, 'correspondence')
    c_dlg.set_connectors([(_ZERO, _TEN)])
    assert c_dlg.apply_advanced() is True
    _assert_params(
        c_host._last_part, 'Duct',
        connectors=[[[0.0, 0.0], [0.01, 0.0]]],
        guides=None,
        centerline=None,
    )
    marked = _occ_connector_edge(c_host._last_part)
    if marked is not None:
        assert marked is True
    c_dlg.close()

    # Centerline
    cl_part = _run(CENTERLINE_SOURCE)
    cl_host = _host(CENTERLINE_SOURCE, cl_part)
    cl_snap = parse_loft_advanced(CENTERLINE_SOURCE, 'Duct')
    assert cl_snap.centerline == 'C1'
    cl_dlg = LoftOptionsDialog(cl_host, snapshot=cl_snap, live_sketches=_LIVE)
    assert cl_dlg.mode() == 'centerline'
    shots['centerline'] = _shot(cl_dlg, 'centerline')
    cl_dlg.set_guides(('rail',))
    assert cl_dlg.apply_advanced() is True
    _assert_params(
        cl_host._last_part, 'Duct',
        guides=['rail'],
        centerline=None,
        connectors=None,
    )
    cl_dlg.close()
    assert all(os.path.isfile(p) for p in shots.values())


def test_public_mutual_exclusion(qapp):
    both = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct',
            guides=('rail',),
            connectors=((_ZERO, _ZERO),),
            live_sketches=_LIVE,
            snapshot_source=LOFT_SOURCE,
        ),
    )
    assert isinstance(both, Refusal)
    assert 'together' in str(both).lower()

    host = _host(GUIDES_SOURCE)
    snap = parse_loft_advanced(GUIDES_SOURCE, 'Duct')
    dlg = LoftOptionsDialog(host, snapshot=snap, live_sketches=_LIVE)
    dlg.set_connectors([(_ZERO, _ZERO)])
    assert dlg.mode() == 'connectors'
    assert dlg.guides() == ('rail',)
    assert dlg.apply_advanced() is True
    _assert_params(
        host._last_part, 'Duct',
        connectors=[[[0.0, 0.0], [0.0, 0.0]]],
        guides=None,
        centerline=None,
    )
    dlg.close()

    cl_and_guides = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct',
            guides=('rail',),
            centerline='C1',
            live_sketches=_LIVE,
            snapshot_source=LOFT_SOURCE,
        ),
    )
    assert isinstance(cl_and_guides, Refusal)


def test_unsupported_computed_source_refused(qapp):
    result = parse_loft_advanced(COMPUTED_SOURCE, 'Duct')
    assert isinstance(result, Refusal)
    assert 'computed' in str(result).lower()
    assert 'line' in str(result).lower()
    call = _loft_call(COMPUTED_SOURCE)
    assert str(call.lineno) in str(result)
    host = _RecordingHost(COMPUTED_SOURCE)
    assert host_supports_loft_advanced(host) is True
    before = host._editor.text()
    dlg_attempt = apply_loft_advanced(
        COMPUTED_SOURCE,
        LoftAdvancedWrite(
            name='Duct', guides=('rail',), live_sketches=_LIVE,
            snapshot_source=COMPUTED_SOURCE),
    )
    assert isinstance(dlg_attempt, Refusal)
    assert host._editor.text() == before
    assert host._editor.replace_calls == []


def test_advanced_apply_one_source_undo_no_basic_second_write(
        qapp, monkeypatch):
    from ._qt import require_editor_qt

    require_editor_qt(allow_module_level=False)

    part = _run(COMMENTED_SOURCE)
    host = _host(COMMENTED_SOURCE, part, bind=True)
    before = host._editor.text()

    def fake_advanced_exec(self):
        self.set_connectors([(_ZERO, _ZERO)])
        assert self.apply_advanced() is True
        return QDialog.DialogCode.Accepted

    def fake_loft_exec(self):
        self._open_advanced()
        if self.advanced_committed():
            return QDialog.DialogCode.Rejected
        self._sections.setText('s1, s0')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LoftOptionsDialog, 'exec', fake_advanced_exec)
    monkeypatch.setattr(LoftDialog, 'exec', fake_loft_exec)

    host._selected_feature_name = 'Duct'
    wrote = host._edit_feature('Duct')
    assert wrote is False
    assert len(host._editor.replace_calls) == 1
    assert host._editor.save_calls == 0
    assert host._dirty is True
    assert host.title_updates == 1
    assert any(' *' in title for title in host.window_titles)
    assert host._statusbar.messages
    assert host.reruns == 1
    assert host._source_undo.can_undo is True
    text = host._editor.text()
    assert text != before
    assert '# sections' in text
    assert '# keep' in text
    call = _loft_call(text)
    assert call.func.attr == 'loft'
    assert _kw(call, 'name').value == 'Duct'
    _assert_params(
        host._last_part, 'Duct',
        connectors=[[[0.0, 0.0], [0.0, 0.0]]],
        sketches=['s0', 's1'],
        guides=None,
    )
    volume = _occ_volume(host._last_part)
    if volume is not None:
        assert volume > 0.0
    # Held basic rewriter still edits sections and ignores connectors.
    basic = apply_edit(
        text,
        LoftEdit(name='Duct', sketches=('s1', 's0'), call_kind='loft'),
    )
    assert not isinstance(basic, Refusal)
    basic_call = _loft_call(basic.text)
    assert [n.id for n in basic_call.args[:2]] == ['s1', 's0']
    assert _kw(basic_call, 'connectors') is not None
    assert _kw(basic_call, 'name').value == 'Duct'


def test_cancel_escape_stale_source_document_and_missing_host(qapp):
    part = _run(LOFT_SOURCE)
    host = _host(LOFT_SOURCE, part)
    snap = parse_loft_advanced(
        LOFT_SOURCE, 'Duct', document=document_token(host))
    dlg = LoftOptionsDialog(host, snapshot=snap, live_sketches=_LIVE)
    dlg.set_guides(('rail',))
    dlg.reject()
    assert dlg.committed() is False
    assert host._editor.text() == LOFT_SOURCE
    assert host._editor.replace_calls == []
    assert host._dirty is False
    assert host.reruns == 0
    dlg.close()

    dlg = LoftOptionsDialog(host, snapshot=snap, live_sketches=_LIVE)
    dlg.show()
    QApplication.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert host._editor.text() == LOFT_SOURCE
    assert host._editor.replace_calls == []
    dlg.close()

    stale = LoftOptionsDialog(host, snapshot=snap, live_sketches=_LIVE)
    host._editor.setText(LOFT_SOURCE.replace("name='Duct'", "name='Other'"))
    stale.set_guides(('rail',))
    assert stale.apply_advanced() is False
    assert STALE_SOURCE.split('.')[0] in stale._error.text() or 'changed' in stale._error.text().lower()
    assert host._editor.replace_calls == []
    stale.close()

    host._editor.setText(LOFT_SOURCE)
    snap = parse_loft_advanced(
        LOFT_SOURCE, 'Duct', document=document_token(host))
    moved = LoftOptionsDialog(host, snapshot=snap, live_sketches=_LIVE)
    host._editor = _RecordingEditor(LOFT_SOURCE)
    moved.set_guides(('rail',))
    assert moved.apply_advanced() is False
    assert 'document' in moved._error.text().lower() or STALE_DOCUMENT.split('.')[0] in moved._error.text()
    moved.close()

    bare = LoftDialog(
        None, sketches=('s0', 's1'), title='Edit Loft: Duct',
        feature_name='Duct')
    btn = bare.findChild(QPushButton, 'loftAdvancedOptions')
    assert btn.isEnabled() is False
    assert MISSING_HOST_TIP in btn.toolTip()
    _shot(bare, 'missing_host')
    bare.close()


def test_nonfinite_unknown_reference_no_write(qapp):
    part = _run(LOFT_SOURCE)
    host = _host(LOFT_SOURCE, part)
    snap = parse_loft_advanced(LOFT_SOURCE, 'Duct')
    dlg = LoftOptionsDialog(host, snapshot=snap, live_sketches=_LIVE)
    dlg.resize(300, 420)
    dlg.set_mode('connectors')
    dlg.set_connectors([(_ZERO, _ZERO)])
    dlg._table.item(0, 0).setText('nan, 0')
    QApplication.processEvents()
    dlg._mode_none.setFocus()
    QApplication.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Tab)
    QApplication.processEvents()
    focused = dlg.focusWidget()
    assert focused is not None
    _shot(dlg, 'narrow')
    dlg._apply_btn.setFocus()
    QApplication.processEvents()
    _shot(dlg, 'focused')
    assert dlg.apply_advanced() is False
    assert NONFINITE.split('.')[0] in dlg._error.text() or 'finite' in dlg._error.text().lower()
    _shot(dlg, 'refusal')
    assert host._editor.text() == LOFT_SOURCE
    assert host._editor.replace_calls == []

    tokens = chrome_tokens()
    theme = current_theme()
    assert contrast_ratio(tokens['text'], tokens['surface']) >= 4.5
    assert contrast_ratio(theme.error, tokens['surface']) >= 3.0
    assert dlg._mode_guides.toolTip()
    assert dlg._mode_connectors.toolTip()
    assert dlg._mode_centerline.toolTip()
    assert dlg._preview.toolTip()
    dlg.close()

    unknown = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct', guides=('nope',), live_sketches=_LIVE,
            snapshot_source=LOFT_SOURCE),
    )
    assert isinstance(unknown, Refusal)
    assert 'nope' in str(unknown)

    arity = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct',
            connectors=((_ZERO,),),
            live_sketches=_LIVE,
            snapshot_source=LOFT_SOURCE,
        ),
    )
    assert isinstance(arity, Refusal)
    assert 'one point per section' in str(arity) or CONNECTOR_ARITY[:20] in str(arity)

    inf_pt = ConnectorPoint(
        kind='xy', x=float('inf'), y=0.0, unit='mm', unit_alias='mm')
    inf = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct',
            connectors=((inf_pt, _ZERO),),
            live_sketches=_LIVE,
            snapshot_source=LOFT_SOURCE,
        ),
    )
    assert isinstance(inf, Refusal)
    assert host._editor.text() == LOFT_SOURCE


def test_round1_shared_helper_pins(qapp):
    empty = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct', guides=('rail',), live_sketches=(),
            snapshot_source=LOFT_SOURCE),
    )
    assert isinstance(empty, Refusal)
    assert 'rail' in str(empty)

    quoted = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct', guides=('rail',), live_sketches=_LIVE,
            snapshot_source=LOFT_SOURCE),
    )
    assert not isinstance(quoted, Refusal)
    call = _loft_call(quoted.text)
    guides = _kw(call, 'guides')
    assert isinstance(guides, ast.Constant) and guides.value == 'rail'

    utf = apply_loft_advanced(
        UTF8_SOURCE,
        LoftAdvancedWrite(
            name='Duct', guides=('rail',), live_sketches=_LIVE,
            snapshot_source=UTF8_SOURCE),
    )
    assert not isinstance(utf, Refusal)
    assert utf.text.split('part.loft')[0].count('幅') == 1
    assert '# Café before the call' in utf.text
    assert '#tail padding here' in utf.text
    utf_call = _loft_call(utf.text)
    utf_guides = _kw(utf_call, 'guides')
    assert isinstance(utf_guides, ast.Constant) and utf_guides.value == 'rail'
    assert "guides='rail'" in utf.text
    comment_tail = utf.text.split('#tail padding here')[1]
    assert 'rail' not in comment_tail

    combined = parse_loft_advanced(COMBINED_SOURCE, 'Duct')
    assert not isinstance(combined, Refusal)
    assert combined.centerline == 'C1'
    assert len(combined.connectors) == 1
    host = _host(COMBINED_SOURCE)
    dlg = LoftOptionsDialog(host, snapshot=combined, live_sketches=_LIVE)
    assert dlg.centerline() == 'C1'
    assert dlg.mode() == 'connectors'
    noop = dlg.apply_advanced()
    assert noop is False
    assert OPTIONS_UNCHANGED in dlg._error.text()
    assert host._editor.text() == COMBINED_SOURCE
    assert host._editor.replace_calls == []
    assert host._dirty is False
    assert host.reruns == 0
    assert host.title_updates == 0
    assert 'C1' in host._editor.text()
    centerline_span = "centerline='C1'"
    assert host._editor.text().count(centerline_span) == 1
    dlg.close()

    cl_quoted = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct', centerline='C1', live_sketches=_LIVE,
            snapshot_source=LOFT_SOURCE),
    )
    assert not isinstance(cl_quoted, Refusal)
    cl_node = _kw(_loft_call(cl_quoted.text), 'centerline')
    assert isinstance(cl_node, ast.Constant) and cl_node.value == 'C1'
    assert "centerline='C1'" in cl_quoted.text
    assert 'centerline=C1' not in cl_quoted.text.replace("centerline='C1'", '')
    assert 'centerline=c1' not in cl_quoted.text

    rail_quoted = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct', guides=('Rail',),
            live_sketches=_LIVE + ('Rail',),
            snapshot_source=LOFT_SOURCE),
    )
    assert not isinstance(rail_quoted, Refusal)
    assert "guides='Rail'" in rail_quoted.text
    assert 'guides=Rail' not in rail_quoted.text.replace("guides='Rail'", '')
    assert 'guides=rail' not in rail_quoted.text

    tiny = parse_loft_advanced(TINY_CONNECTOR_SOURCE, 'Duct')
    assert not isinstance(tiny, Refusal)
    pt0 = tiny.connectors[0][0]
    assert pt0.x == 0.00001
    assert pt0.x_text == '0.00001'
    assert pt0.y_text == '1.23456789123'
    pt1 = tiny.connectors[0][1]
    assert pt1.unit_alias == 'inch'
    assert pt1.x_text == '-1.23456789' or pt1.x == -1.23456789
    assert '2.' in pt1.y_text or pt1.y == 2.0
    keep = apply_loft_advanced(
        TINY_CONNECTOR_SOURCE,
        LoftAdvancedWrite(
            name='Duct', connectors=tiny.connectors, live_sketches=_LIVE,
            snapshot_source=TINY_CONNECTOR_SOURCE),
    )
    assert isinstance(keep, Refusal)
    assert OPTIONS_UNCHANGED in str(keep)
    assert '0.00001 * mm' in TINY_CONNECTOR_SOURCE
    assert '1.23456789123' in TINY_CONNECTOR_SOURCE

    yard_pt = ConnectorPoint(
        kind='xy', x=1.0, y=0.0, unit='yard', unit_alias='yard')
    yard = apply_loft_advanced(
        YARD_SOURCE,
        LoftAdvancedWrite(
            name='Duct',
            connectors=((yard_pt, yard_pt),),
            live_sketches=_LIVE,
            snapshot_source=YARD_SOURCE,
            unit='mm',
        ),
    )
    assert not isinstance(yard, Refusal), yard
    assert 'yard' in yard.text
    assert '1.0 * yard' in yard.text or '1 * yard' in yard.text

    qualified = parse_loft_advanced(QUALIFIED_SOURCE, 'Duct')
    assert not isinstance(qualified, Refusal)
    assert qualified.connectors[0][0].unit_alias == 'u.inch'
    keep_q = apply_loft_advanced(
        QUALIFIED_SOURCE,
        LoftAdvancedWrite(
            name='Duct', connectors=qualified.connectors, live_sketches=_LIVE,
            snapshot_source=QUALIFIED_SOURCE),
    )
    assert isinstance(keep_q, Refusal)
    assert OPTIONS_UNCHANGED in str(keep_q)
    assert '1.0 * u.inch' in QUALIFIED_SOURCE

    extra = parse_connector_cell('1 * mm garbage, 0 * mm', 'mm')
    assert isinstance(extra, Refusal)
    assert extra.message == CELL_GRAMMAR
    assert extra.fix == 'Do not add extra tokens after the unit.'
    assert str(extra) == f'{CELL_GRAMMAR} Do not add extra tokens after the unit.'

    huge = parse_connector_cell('1' + '0' * 400 + ' * mm, 0 * mm', 'mm')
    assert isinstance(huge, Refusal)

    rebound = (
        'from kenforma.units import inch as mm\n'
        + LOFT_SOURCE.split('from kenforma.units import UnitSystem, mm\n', 1)[1]
    )
    # LOFT_SOURCE still needs a units import — rebuild the rebound file.
    rebound = LOFT_SOURCE.replace(
        'from kenforma.units import UnitSystem, mm',
        'from kenforma.units import UnitSystem, inch as mm',
    )
    got = apply_loft_advanced(
        rebound,
        LoftAdvancedWrite(
            name='Duct',
            connectors=((_ZERO, _ZERO),),
            live_sketches=_LIVE,
            snapshot_source=rebound,
        ),
    )
    assert isinstance(got, Refusal)
    assert '16.0 * mm' not in str(got)
    assert 'inch' in str(got).lower() or 'alias' in str(got).lower()

    named_pt = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct',
            connectors=((
                ConnectorPoint(kind='name', name='a'),
                ConnectorPoint(kind='name', name='a'),
            ),),
            live_sketches=_LIVE,
            snapshot_source=LOFT_SOURCE,
        ),
    )
    assert isinstance(named_pt, Refusal)

    part = _run(LOFT_SOURCE)
    catalog_pt = apply_loft_advanced(
        LOFT_SOURCE,
        LoftAdvancedWrite(
            name='Duct',
            connectors=((
                ConnectorPoint(kind='name', name='a'),
                ConnectorPoint(kind='name', name='a'),
            ),),
            live_sketches=_LIVE,
            snapshot_source=LOFT_SOURCE,
            part=part,
        ),
    )
    assert isinstance(catalog_pt, Refusal)
    assert catalog_pt.message == CONNECTOR_MUST_BE_POINT.format(
        name='a', found="no value named 'a' at this loft")
    assert catalog_pt.fix == CONNECTOR_MUST_BE_POINT_FIX
    assert str(catalog_pt) == _connector_type_text(
        'a', "no value named 'a' at this loft")
    assert "('a'" not in LOFT_SOURCE

    named_src = _HEADER + "part.loft(s0, s1, connectors=[(p0, p1)], name='Duct')\n"
    named_snap = parse_loft_advanced(named_src, 'Duct')
    assert not isinstance(named_snap, Refusal)
    assert named_snap.connectors[0][0].kind == 'name'
    assert named_snap.connectors[0][0].name == 'p0'
    assert named_snap.connectors[0][0].source_text == 'p0'
    keep_named = apply_loft_advanced(
        named_src,
        LoftAdvancedWrite(
            name='Duct',
            connectors=named_snap.connectors,
            live_sketches=_LIVE,
            snapshot_source=named_src,
        ),
    )
    assert isinstance(keep_named, Refusal)
    assert OPTIONS_UNCHANGED in str(keep_named)
    assert 'connectors=[(p0, p1)]' in named_src

    add_cl = apply_loft_advanced(
        named_src,
        LoftAdvancedWrite(
            name='Duct',
            connectors=named_snap.connectors,
            centerline='C1',
            live_sketches=_LIVE,
            snapshot_source=named_src,
        ),
    )
    assert not isinstance(add_cl, Refusal), add_cl
    assert 'connectors=[(p0, p1)]' in add_cl.text
    assert "('p0'" not in add_cl.text
    assert "('p1'" not in add_cl.text
    cl_node = _kw(_loft_call(add_cl.text), 'centerline')
    assert isinstance(cl_node, ast.Constant) and cl_node.value == 'C1'

    host = _host(LOFT_SOURCE, part)
    snap = parse_loft_advanced(LOFT_SOURCE, 'Duct')
    dlg = LoftOptionsDialog(
        host, snapshot=snap, live_sketches=_LIVE, part=part)
    dlg.set_connectors([(
        ConnectorPoint(kind='name', name='a'),
        ConnectorPoint(kind='name', name='a'),
    )])
    assert dlg.apply_advanced() is False
    assert dlg._error.text() == _connector_type_text(
        'a', "no value named 'a' at this loft")
    assert host._editor.replace_calls == []
    assert "('a'" not in host._editor.text()
    assert host._editor.text() == LOFT_SOURCE
    dlg.close()


def test_named_connector_refusal_strings_are_exact_literals():
    assert CONNECTOR_MUST_BE_POINT == (
        "Connector '{name}' must be a sketch point or vertex; got {found}.")
    assert CONNECTOR_MUST_BE_POINT_FIX == 'Pick a sketch point or vertex.'
    assert str(Refusal(
        CONNECTOR_MUST_BE_POINT.format(name='C2', found='a line'),
        CONNECTOR_MUST_BE_POINT_FIX,
    )) == (
        "Connector 'C2' must be a sketch point or vertex; got a line. "
        'Pick a sketch point or vertex.')


@pytest.mark.parametrize('binding, found', (
    ('a = 0\n', 'a number'),
    ("a = 'not a point'\n", 'a string'),
    ('a = 0\ndel a\n', "no value named 'a' at this loft"),
))
def test_named_connector_non_point_binding_refuses_byte_identical(
        qapp, binding, found):
    source = _HEADER + binding + "part.loft(s0, s1, name='Duct')\n"
    original = source
    part = _run(source)
    write = LoftAdvancedWrite(
        name='Duct',
        connectors=((
            ConnectorPoint(kind='name', name='a'),
            ConnectorPoint(kind='name', name='a'),
        ),),
        live_sketches=_LIVE,
        snapshot_source=source,
        part=part,
    )
    got = apply_loft_advanced(source, write)
    assert isinstance(got, Refusal)
    assert got.message == CONNECTOR_MUST_BE_POINT.format(
        name='a', found=found)
    assert got.fix == CONNECTOR_MUST_BE_POINT_FIX
    assert str(got) == _connector_type_text('a', found)
    assert source == original
    assert "('a'" not in source
    assert "connectors=[" not in source

    host = _host(source, part)
    snap = parse_loft_advanced(source, 'Duct')
    dlg = LoftOptionsDialog(
        host, snapshot=snap, live_sketches=_LIVE, part=part)
    dlg.set_connectors([(
        ConnectorPoint(kind='name', name='a'),
        ConnectorPoint(kind='name', name='a'),
    )])
    assert dlg.apply_advanced() is False
    assert dlg._error.text() == _connector_type_text('a', found)
    assert host._editor.replace_calls == []
    assert host._editor.text() == original
    dlg.close()


def _named_a_write(source, part):
    return LoftAdvancedWrite(
        name='Duct',
        connectors=((
            ConnectorPoint(kind='name', name='a'),
            ConnectorPoint(kind='name', name='a'),
        ),),
        live_sketches=_LIVE,
        snapshot_source=source,
        part=part,
    )


@pytest.mark.parametrize('binding, found', (
    (
        'def a():\n    return 0\na.x = 0.0\na.y = 0.0\n',
        'a function',
    ),
    (
        'class a:\n    x = 0.0\n    y = 0.0\n',
        'a class',
    ),
))
def test_function_class_collision_guard_cannot_be_removed(
        qapp, monkeypatch, binding, found):
    from kenforma.ui import product_loft_options as loft_mod

    source = _HEADER + binding + "part.loft(s0, s1, name='Duct')\n"
    original = source
    part = _run(source)
    write = _named_a_write(source, part)
    got = apply_loft_advanced(source, write)
    assert isinstance(got, Refusal)
    assert got.message == CONNECTOR_MUST_BE_POINT.format(
        name='a', found=found)
    assert got.fix == CONNECTOR_MUST_BE_POINT_FIX
    assert str(got) == _connector_type_text('a', found)
    assert source == original
    host = _host(source, part)
    snap = parse_loft_advanced(source, 'Duct')
    dlg = LoftOptionsDialog(
        host, snapshot=snap, live_sketches=_LIVE, part=part)
    dlg.set_connectors([(
        ConnectorPoint(kind='name', name='a'),
        ConnectorPoint(kind='name', name='a'),
    )])
    assert dlg.apply_advanced() is False
    assert dlg._error.text() == _connector_type_text('a', found)
    assert host._editor.replace_calls == []
    assert host._editor.text() == original
    dlg.close()

    monkeypatch.setattr(
        loft_mod, '_name_is_function_or_class', lambda *a, **k: False)
    mutated = apply_loft_advanced(source, write)
    assert not isinstance(mutated, Refusal), mutated
    assert 'connectors=[' in mutated.text
    assert '(a, a)' in mutated.text.replace(' ', '') or '(a,a)' in mutated.text.replace(' ', '')


def test_connector_line_binding_names_type_and_remedy(qapp):
    source = (
        _HEADER
        + '_lines = []\n'
        + '@part.sketch(part.XY_plane, name="hold")\n'
        + 'def hold(sk):\n'
        + '    p = sk.point(0 * mm, 0 * mm, name="hp")\n'
        + '    q = sk.point(10 * mm, 0 * mm, name="hq")\n'
        + '    _lines.append(sk.line(p, q, name="C2"))\n'
        + '    return sk\n'
        + 'hold()\n'
        + 'C2 = _lines[0]\n'
        + "part.loft(s0, s1, name='Duct')\n"
    )
    original = source
    part = _run(source)
    got = apply_loft_advanced(
        source,
        LoftAdvancedWrite(
            name='Duct',
            connectors=((
                ConnectorPoint(kind='name', name='C2'),
                ConnectorPoint(kind='name', name='C2'),
            ),),
            live_sketches=_LIVE,
            snapshot_source=source,
            part=part,
        ),
    )
    assert isinstance(got, Refusal)
    assert got.message == CONNECTOR_MUST_BE_POINT.format(
        name='C2', found='a line')
    assert got.fix == CONNECTOR_MUST_BE_POINT_FIX
    assert str(got) == (
        "Connector 'C2' must be a sketch point or vertex; got a line. "
        'Pick a sketch point or vertex.')
    host = _host(source, part)
    snap = parse_loft_advanced(source, 'Duct')
    dlg = LoftOptionsDialog(
        host, snapshot=snap, live_sketches=_LIVE, part=part)
    dlg.set_connectors([(
        ConnectorPoint(kind='name', name='C2'),
        ConnectorPoint(kind='name', name='C2'),
    )])
    assert dlg.apply_advanced() is False
    assert dlg._error.text() == str(got)
    assert host._editor.text() == original
    assert host._editor.replace_calls == []
    dlg.close()


def _assert_dialog_named_a_refuses_without_write(source, found):
    original = source
    part = _run(source)
    host = _host(source, part)
    snap = parse_loft_advanced(source, 'Duct')
    assert not isinstance(snap, Refusal)
    dlg = LoftOptionsDialog(
        host, snapshot=snap, live_sketches=_LIVE, part=part)
    dlg.set_connectors([(
        ConnectorPoint(kind='name', name='a'),
        ConnectorPoint(kind='name', name='a'),
    )])
    assert dlg.apply_advanced() is False
    assert dlg._error.text() == _connector_type_text('a', found)
    assert source == original
    assert host._editor.text() == original
    assert host._editor.replace_calls == []
    assert host._source_undo.can_undo is False
    dlg.close()
    return original


def test_same_line_rebind_refuses_before_write_via_dialog(qapp):
    source = (
        _HEADER
        + "a = s0().point(0 * mm, 0 * mm, name='anchor')\n"
        + "a = 0; part.loft(s0, s1, name='Duct')\n"
    )
    _assert_dialog_named_a_refuses_without_write(source, 'a number')


def test_namespace_non_numeric_coords_refuse_before_write_via_dialog(qapp):
    source = (
        _HEADER
        + 'from types import SimpleNamespace\n'
        + "a = SimpleNamespace(x='not a coordinate', y=0)\n"
        + "part.loft(s0, s1, name='Duct')\n"
    )
    _assert_dialog_named_a_refuses_without_write(source, 'a namespace')


def test_assigned_loft_allows_proven_binding_before_statement(qapp):
    source = (
        _HEADER
        + "a = s0().point(0 * mm, 0 * mm, name='anchor')\n"
        + "x = part.loft(s0, s1, name='Duct')\n"
    )
    original = source
    part = _run(source)
    got = apply_loft_advanced(source, _named_a_write(source, part))
    assert not isinstance(got, Refusal), got
    assert 'connectors=[' in got.text
    assert '(a,a)' in got.text.replace(' ', '')
    rebuilt = _run(got.text)
    assert rebuilt.get_feature('Duct') is not None

    host = _host(source, part)
    snap = parse_loft_advanced(source, 'Duct')
    dlg = LoftOptionsDialog(
        host, snapshot=snap, live_sketches=_LIVE, part=part)
    dlg.set_connectors([(
        ConnectorPoint(kind='name', name='a'),
        ConnectorPoint(kind='name', name='a'),
    )])
    assert dlg.apply_advanced() is True
    assert host._editor.text() != original
    assert 'connectors=[' in host._editor.text()
    dlg.close()

    prefixed = (
        _HEADER
        + "a = s0().point(0 * mm, 0 * mm, name='anchor')\n"
        + "z = 1; result = part.loft(s0, s1, name='Duct')\n"
    )
    part2 = _run(prefixed)
    assigned = apply_loft_advanced(prefixed, _named_a_write(prefixed, part2))
    assert not isinstance(assigned, Refusal), assigned
    assert '(a,a)' in assigned.text.replace(' ', '')


def test_assigned_loft_same_line_rebind_still_refuses(qapp):
    source = (
        _HEADER
        + "a = s0().point(0 * mm, 0 * mm, name='anchor')\n"
        + "a = 0; x = part.loft(s0, s1, name='Duct')\n"
    )
    _assert_dialog_named_a_refuses_without_write(source, 'a number')


def test_quoted_connector_dialog_lets_user_repick(qapp):
    source = (
        _HEADER
        + "part.loft(s0, s1, connectors=[('p0', 'p1')], name='Duct')\n"
    )
    snap = parse_loft_advanced(source, 'Duct')
    assert not isinstance(snap, Refusal)
    assert snap.connectors[0][0].kind == 'name'
    assert snap.connectors[0][0].name == 'p0'
    assert _is_quoted(snap.connectors[0][0].source_text)
    part = _run(LOFT_SOURCE)
    host = _host(source, part)
    dlg = LoftOptionsDialog(
        host, snapshot=snap, live_sketches=_LIVE, part=part)
    assert dlg._table.item(0, 0).text() == 'p0'
    assert dlg._table.item(0, 1).text() == 'p1'
    flags = dlg._table.item(0, 0).flags()
    assert flags & Qt.ItemFlag.ItemIsEditable
    assert dlg.apply_advanced() is False
    assert dlg._error.text() == _connector_type_text(
        'p0', "no value named 'p0' at this loft")
    assert host._editor.text() == source
    assert host._editor.replace_calls == []
    dlg.set_connectors([(_ZERO, _ZERO)])
    assert dlg.apply_advanced() is True, dlg._error.text()
    text = host._editor.text()
    assert "('p0'" not in text
    assert "('p1'" not in text
    assert 'connectors=[' in text
    rebuilt = _run(text)
    assert rebuilt.get_feature('Duct') is not None
    dlg.close()


def test_quoted_connector_proven_name_rewrites_to_identifier(qapp):
    source = (
        _HEADER
        + "p0 = s0().point(0 * mm, 0 * mm, name='anchor0')\n"
        + "p1 = s1().point(0 * mm, 0 * mm, name='anchor1')\n"
        + "part.loft(s0, s1, connectors=[('p0', 'p1')], name='Duct')\n"
    )
    snap = parse_loft_advanced(source, 'Duct')
    assert not isinstance(snap, Refusal)
    part = _run(
        _HEADER
        + "p0 = s0().point(0 * mm, 0 * mm, name='anchor0')\n"
        + "p1 = s1().point(0 * mm, 0 * mm, name='anchor1')\n"
        + "part.loft(s0, s1, name='Duct')\n"
    )
    host = _host(source, part)
    dlg = LoftOptionsDialog(
        host, snapshot=snap, live_sketches=_LIVE, part=part)
    assert dlg._table.item(0, 0).text() == 'p0'
    assert dlg.apply_advanced() is True
    text = host._editor.text()
    assert "connectors=[(p0, p1)]" in text
    assert "('p0'" not in text
    rebuilt = _run(text)
    assert rebuilt.get_feature('Duct') is not None
    dlg.close()


def _is_quoted(text: str) -> bool:
    raw = (text or '').strip()
    return len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in '\'"'


def test_pending_sections_ride_with_advanced(qapp, monkeypatch):
    part = _run(LOFT_SOURCE)
    host = _host(LOFT_SOURCE, part, bind=True)
    before = host._editor.text()

    def fake_advanced_exec(self):
        self.set_guides(('rail',))
        assert self.apply_advanced() is True
        return QDialog.DialogCode.Accepted

    def fake_loft_exec(self):
        self._sections.setText('s1, s0')
        self._open_advanced()
        if self.advanced_committed():
            return QDialog.DialogCode.Rejected
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(LoftOptionsDialog, 'exec', fake_advanced_exec)
    monkeypatch.setattr(LoftDialog, 'exec', fake_loft_exec)
    host._selected_feature_name = 'Duct'
    wrote = host._edit_feature('Duct')
    assert wrote is False
    assert len(host._editor.replace_calls) == 1
    assert host._dirty is True
    assert host.reruns == 1
    text = host._editor.text()
    assert text != before
    call = _loft_call(text)
    assert [n.id for n in call.args[:2]] == ['s1', 's0']
    assert _kw(call, 'guides') is not None


def test_radio_indicators_meet_contrast_both_palettes(qapp):
    part = _run(LOFT_SOURCE)
    host = _host(LOFT_SOURCE, part)
    snap = parse_loft_advanced(LOFT_SOURCE, 'Duct')
    previous = current_theme().name
    previous_sheet = qapp.styleSheet()
    try:
        for name in (PALETTE_A_NAME, PALETTE_B_NAME):
            set_current_theme(name, settings=None)
            dlg = LoftOptionsDialog(host, snapshot=snap, live_sketches=_LIVE)
            dlg._apply_theme()
            tokens = chrome_tokens()
            border, checked, focus = dlg.radio_indicator_colors()
            surface = tokens['surface']
            assert contrast_ratio(border, surface) >= 3.0
            assert contrast_ratio(checked, surface) >= 3.0
            assert contrast_ratio(focus, surface) >= 3.0
            dlg.set_mode('connectors')
            dlg._table.setFocus()
            QApplication.processEvents()
            chain = []
            widget = dlg._table
            for _ in range(12):
                widget = widget.nextInFocusChain()
                if widget is None:
                    break
                chain.append(widget)
                if widget is dlg._apply_btn:
                    break
            assert dlg._apply_btn in chain
            dlg.close()
    finally:
        set_current_theme(previous, settings=None)
        qapp.setStyleSheet(previous_sheet)
