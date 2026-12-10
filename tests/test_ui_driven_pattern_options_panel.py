"""
tests/test_ui_driven_pattern_options_panel.py
=============================================
Retarget existing curve / sketch / fill patterns from the Edit
dialogs. Offscreen Qt. No new Part API.

The basic count / spacing forms still return the same records. The
advanced Apply owns one ``_replace_feature_source`` write so the
production edit entry cannot apply a second stale basic record.
Cancel / Esc / a refused Apply leave the file unchanged.

OCC geometry is asserted when pythonocc-core is importable; stations,
children, and count are asserted either way. Screenshots are
``QWidget.grab()`` under ``QT_QPA_PLATFORM=offscreen``
(``/tmp/ui_12_x_*.png``), not a GPU viewport and not OCC HLR.
"""

from __future__ import annotations

import ast
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                 # noqa: E402
from PyQt6.QtTest import QTest                              # noqa: E402
from PyQt6.QtWidgets import (                               # noqa: E402
    QApplication, QDialog, QPushButton, QWidget,
)

from kenforma.geometry.pattern_driven import (              # noqa: E402
    COUNT_LT_2,
    FILL_SPACING,
    curve_stations,
    fill_stations,
    sketch_point_stations,
)
from kenforma.runner import KenformaRunner                  # noqa: E402
from kenforma.ui.feature_edit import (                      # noqa: E402
    PatternCurveEdit,
    PatternFillEdit,
    PatternSketchEdit,
    apply_edit,
    pattern_curve_edit_from_source,
    pattern_fill_edit_from_source,
    pattern_sketch_edit_from_source,
)
from kenforma.ui.pattern_dialog import (                    # noqa: E402
    PatternCurveDialog,
    PatternFillDialog,
    PatternSketchDialog,
    ask_pattern_curve_edit,
    ask_pattern_fill_edit,
    ask_pattern_sketch_edit,
)
from kenforma.ui.picking import Refusal                     # noqa: E402
from kenforma.ui.product_driven_patterns import (           # noqa: E402
    ALIGN_NONE_TIP,
    ALIGN_TANGENT_TIP,
    AMBIGUOUS_COMPUTED,
    APPLY_STATION_CAP,
    FILL_SPACING_TIP,
    FUTURE_REF,
    MISSING_HOST,
    NAME_TYPE_FIXED,
    OPTIONS_LABEL,
    POINTS_READONLY,
    PREVIEW_NOT_CERTIFIED,
    PREVIEW_STATION_CAP,
    REBOUND_REF,
    SELF_REF,
    STALE_SOURCE,
    TOO_MANY_STATIONS,
    UNCHANGED_APPLY,
    DrivenPatternRetarget,
    apply_owned_driven_pattern,
    estimate_station_count,
    format_preview_rows,
    host_supports_driven_pattern_retarget,
    list_curve_options,
    list_fill_sketch_options,
    list_seed_options,
    list_sketch_point_options,
    preview_stations,
    rewrite_driven_pattern,
)
from kenforma.ui.product_driven_patterns_dialog import (    # noqa: E402
    PatternDrivenOptionsDialog,
)
from kenforma.ui.theme import chrome_tokens, contrast_ratio  # noqa: E402


_QT_APP = None


def _app():
    global _QT_APP
    _QT_APP = QApplication.instance() or QApplication([])
    return _QT_APP


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'/tmp/ui_12_x_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), f'grab() was null for {name}'
    assert grabbed.save(path), f'failed to write {path}'
    assert os.path.isfile(path)
    return path


def _teardown(*widgets) -> None:
    for widget in widgets:
        if widget is None:
            continue
        try:
            widget.close()
        except RuntimeError:
            pass
        widget.deleteLater()
    QApplication.processEvents()


_PAD = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='driven',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)
size = 5.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='Pad_sk')
def profile(sk):
    sk.polyline([
        (zero, zero),
        (size, zero),
        (size, size),
        (zero, size),
    ], name='Pad_outline')
    return sk

Pad = part.extrude(profile, depth=size, name='Pad')

@part.sketch(part.XY_plane, name='Boss_sk')
def boss_profile(sk):
    sk.polyline([
        (zero, zero),
        (size, zero),
        (size, size),
        (zero, size),
    ], name='Boss_outline')
    return sk

Boss = part.extrude(boss_profile, depth=size, name='Boss')
'''

NAMED_CURVE = _PAD + '''
@part.sketch(part.XY_plane, name='guide')
def guide(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='G0')
    b = sk.point(60.0 * mm, 0.0 * mm, name='G1')
    sk.line(a, b, name='C1')
    return sk

@part.sketch(part.XY_plane, name='path2')
def path2(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='P0')
    b = sk.point(90.0 * mm, 0.0 * mm, name='P1')
    sk.line(a, b, name='C2')
    return sk

path2()
part.pattern_curve(Pad, guide, count=4, name='Along')  # keep me

@part.sketch(part.XY_plane, name='After_sk')
def after_profile(sk):
    sk.polyline([
        (zero, zero),
        (size, zero),
        (size, size),
        (zero, size),
    ], name='After_outline')
    return sk

After = part.extrude(after_profile, depth=size, name='After')
'''

NAMED_SKETCH = _PAD + '''
@part.sketch(part.XY_plane, name='spots')
def spots(sk):
    sk.point(0.0 * mm, 0.0 * mm, name='A')
    sk.point(20.0 * mm, 0.0 * mm, name='B')
    sk.point(40.0 * mm, 10.0 * mm, name='C')
    return sk

@part.sketch(part.XY_plane, name='other_spots')
def other_spots(sk):
    sk.point(0.0 * mm, 0.0 * mm, name='X')
    sk.point(15.0 * mm, 0.0 * mm, name='Y')
    sk.point(30.0 * mm, 0.0 * mm, name='Z')
    return sk

other_spots()
part.pattern_sketch(Pad, spots, name='AtPts')
'''

NAMED_FILL = _PAD + '''
@part.sketch(part.XY_plane, name='region')
def region(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (40.0 * mm, 0.0 * mm),
        (40.0 * mm, 40.0 * mm),
        (0.0 * mm, 40.0 * mm),
    ], name='box')
    return sk

@part.sketch(part.XY_plane, name='region2')
def region2(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (20.0 * mm, 0.0 * mm),
        (20.0 * mm, 20.0 * mm),
        (0.0 * mm, 20.0 * mm),
    ], name='box2')
    return sk

region2()
part.pattern_fill(Pad, region, spacing=20.0 * mm, name='Fill')
'''

INCH_FILL = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='driven_in',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
)
size = 0.2 * inch
zero = 0.0 * inch

@part.sketch(part.XY_plane, name='Pad_sk')
def profile(sk):
    sk.polyline([
        (zero, zero),
        (size, zero),
        (size, size),
        (zero, size),
    ], name='Pad_outline')
    return sk

Pad = part.extrude(profile, depth=size, name='Pad')

@part.sketch(part.XY_plane, name='region')
def region(sk):
    sk.polyline([
        (0.0 * inch, 0.0 * inch),
        (2.0 * inch, 0.0 * inch),
        (2.0 * inch, 2.0 * inch),
        (0.0 * inch, 2.0 * inch),
    ], name='box')
    return sk

part.pattern_fill(Pad, region, spacing=1.0 * inch, name='Fill')
'''

COMPUTED_CURVE = _PAD + '''
@part.sketch(part.XY_plane, name='guide')
def guide(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='G0')
    b = sk.point(60.0 * mm, 0.0 * mm, name='G1')
    sk.line(a, b, name='C1')
    return sk

guides = [guide]
part.pattern_curve(Pad, guides[0], count=4, name='Along')
'''


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success, list(result.errors or [])
    assert result.part is not None
    return result.part


def _maybe_occ_volume(part, expected_mm3, *, rel=1e-5):
    try:
        import OCC.Core  # noqa: F401
    except ImportError:
        return False
    from kenforma.export.step import FeatureEvaluator
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    _compound, solids = FeatureEvaluator(part).evaluate()
    assert solids
    solid = solids[0]
    volume = FeatureEvaluator._solid_volume(solid)
    assert volume == pytest.approx(expected_mm3, rel=rel)
    assert bool(BRepCheck_Analyzer(solid).IsValid())
    return True


class _Editor:
    def __init__(self, text):
        self._text = text
        self.line = None

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text

    def go_to_line(self, line):
        self.line = line

    def replace_spans(self, edits, *, label, source_undo=None):
        del edits, label, source_undo
        return None


class _Status:
    def __init__(self):
        self.messages = []
        self.errors = []

    def show_message(self, text):
        self.messages.append(text)

    def show_error(self, text):
        self.errors.append(text)


class RecordingHost(QWidget):
    """Faithful private bindings: replace, dirty, title, status, rerun."""

    def __init__(self, source, part=None):
        super().__init__()
        self._editor = _Editor(source)
        self._last_part = part
        self._file_path = None
        self._warm_document_id = None
        self._dirty = False
        self._title = 'driven.kenforma'
        self._statusbar = _Status()
        self._last_source_replace_error = None
        self.replaces = []
        self.reruns = 0
        self.saves = 0
        self.undo = []

    def _replace_feature_source(self, after, *, label):
        self.undo.append(self._editor.text())
        self._editor._text = after
        self.replaces.append(label)
        return True

    def _update_title(self):
        mark = '*' if self._dirty else ''
        self._title = f'{mark}driven.kenforma'

    def _run_now_after_edit(self):
        self.reruns += 1

    def save(self):
        self.saves += 1


def _production_edit_entry(host, current, *, unit='mm'):
    """Mirrors the main-window ask → None consume → else apply_edit write."""
    if isinstance(current, PatternCurveEdit):
        asked = ask_pattern_curve_edit(host, current, unit=unit)
    elif isinstance(current, PatternSketchEdit):
        asked = ask_pattern_sketch_edit(host, current, unit=unit)
    elif isinstance(current, PatternFillEdit):
        asked = ask_pattern_fill_edit(host, current, unit=unit)
    else:
        raise TypeError(type(current))
    if asked is None:
        return None
    got = apply_edit(host._editor.text(), asked, unit=unit)
    if isinstance(got, Refusal):
        host._statusbar.show_error(str(got))
        return asked
    host._replace_feature_source(got.text, label=got.summary)
    host._dirty = True
    host._update_title()
    host._statusbar.show_message(got.summary)
    host._run_now_after_edit()
    return asked


def _curve_spec(**kwargs):
    fields = dict(
        kind='pattern_curve', name='Along', seed='Pad', curve='guide',
        count=4, align='none', unit='mm')
    fields.update(kwargs)
    return DrivenPatternRetarget(**fields)


def test_existing_three_pattern_dialogs_open_options(monkeypatch):
    _app()
    part_c = _run(NAMED_CURVE)
    part_s = _run(NAMED_SKETCH)
    part_f = _run(NAMED_FILL)
    host_c = RecordingHost(NAMED_CURVE, part_c)
    host_s = RecordingHost(NAMED_SKETCH, part_s)
    host_f = RecordingHost(NAMED_FILL, part_f)
    opened = []

    def capture_exec(self):
        opened.append(self)
        _shot(self, f'open_{self._kind}')
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(PatternDrivenOptionsDialog, 'exec', capture_exec)

    curve = PatternCurveDialog(
        host_c, count=4, align='none', feature='Pad', curve='guide',
        title='Edit Along',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=host_c)
    sketch = PatternSketchDialog(
        host_s, count=3, feature='Pad', sketch='spots', title='Edit AtPts',
        edit=pattern_sketch_edit_from_source(NAMED_SKETCH, 'AtPts'),
        host=host_s)
    fill = PatternFillDialog(
        host_f, unit='mm', spacing=20.0, feature='Pad', sketch='region',
        count=9, title='Edit Fill',
        edit=pattern_fill_edit_from_source(NAMED_FILL, 'Fill'),
        host=host_f)
    for dialog in (curve, sketch, fill):
        btn = dialog.findChild(QPushButton, 'patternReferencesOptions')
        assert btn is not None
        assert btn.text() == OPTIONS_LABEL
        assert btn.isEnabled()
        btn.click()
        QApplication.processEvents()
    assert [dlg._kind for dlg in opened] == [
        'pattern_curve', 'pattern_sketch', 'pattern_fill']
    tokens = chrome_tokens()
    assert contrast_ratio(tokens['text'], tokens['window']) >= 4.5
    assert contrast_ratio(tokens['secondary'], tokens['window']) >= 3.0
    _shot(curve, 'curve_basic')
    _teardown(curve, sketch, fill, *opened, host_c, host_s, host_f)


def test_curve_seed_path_count_align_retarget():
    part = _run(NAMED_CURVE)
    assert 'Pad' in list_seed_options(part, 'Along')
    assert 'Boss' in list_seed_options(part, 'Along')
    assert 'After' not in list_seed_options(part, 'Along')
    assert 'guide' in list_curve_options(part, 'Along')
    assert 'path2' in list_curve_options(part, 'Along')
    spec = _curve_spec(seed='Boss', curve='path2', count=6, align='tangent')
    preview = preview_stations(part, spec)
    assert not isinstance(preview, Refusal), preview
    assert preview[0].is_seed
    assert preview[0].translation_si == (0.0, 0.0, 0.0)
    assert len(preview) == 6
    lines = format_preview_rows(preview, unit='mm')
    assert 'Instance 0 (seed)' in lines[0]
    assert 'identity' in lines[0]
    assert 'relative' in lines[1]
    assert lines[-1] == 'Affected: 6 instances'
    got = rewrite_driven_pattern(NAMED_CURVE, spec, part=part)
    assert not isinstance(got, Refusal), got
    assert "name='Along'" in got.text
    assert "part.pattern_curve('Boss', 'path2'" in got.text
    assert 'count=6' in got.text
    assert "align='tangent'" in got.text
    assert '# keep me' in got.text
    rebuilt = _run(got.text)
    node = rebuilt.get_feature('Along')
    assert node.kind == 'pattern_curve'
    assert node.params['feature'] == 'Boss'
    assert node.params['curve'] == 'path2'
    assert node.params['count'] == 6
    assert node.params['align'] == 'tangent'
    assert node.children[0].name == 'Boss'
    stations = curve_stations(rebuilt, 'path2', 6)
    xs = [round(s.point[0] * 1000.0, 9) for s in stations]
    assert xs == [0.0, 18.0, 36.0, 54.0, 72.0, 90.0]
    assert rebuilt.pattern('Along').count == 6
    _maybe_occ_volume(rebuilt, 6 * 125.0)


def test_sketch_points_retarget_preserves_order():
    part = _run(NAMED_SKETCH)
    rows = list_sketch_point_options(part, 'AtPts')
    names = {row[0]: row[1] for row in rows}
    assert names['spots'] == ('A', 'B', 'C')
    assert names['other_spots'] == ('X', 'Y', 'Z')
    spec = DrivenPatternRetarget(
        kind='pattern_sketch', name='AtPts', seed='Pad',
        sketch='other_spots', points=('X', 'Y', 'Z'), unit='mm')
    preview = preview_stations(part, spec)
    assert not isinstance(preview, Refusal), preview
    assert len(preview) == 3
    got = rewrite_driven_pattern(NAMED_SKETCH, spec, part=part)
    assert not isinstance(got, Refusal), got
    assert "part.pattern_sketch(Pad, 'other_spots'" in got.text
    assert "name='AtPts'" in got.text
    rebuilt = _run(got.text)
    node = rebuilt.get_feature('AtPts')
    assert node.kind == 'pattern_sketch'
    assert node.params['sketch'] == 'other_spots'
    assert list(node.params['points']) == ['X', 'Y', 'Z']
    assert node.params['count'] == 3
    assert node.children[0].name == 'Pad'
    stations = sketch_point_stations(rebuilt, 'other_spots')
    xs = [round(s.point[0] * 1000.0, 9) for s in stations]
    assert xs == [0.0, 15.0, 30.0]
    _maybe_occ_volume(rebuilt, 3 * 125.0)


def test_fill_boundary_spacing_retarget():
    part = _run(NAMED_FILL)
    assert 'region' in list_fill_sketch_options(part, 'Fill')
    assert 'region2' in list_fill_sketch_options(part, 'Fill')
    spec = DrivenPatternRetarget(
        kind='pattern_fill', name='Fill', seed='Boss',
        sketch='region2', spacing=10.0, unit='mm')
    preview = preview_stations(part, spec)
    assert not isinstance(preview, Refusal), preview
    got = rewrite_driven_pattern(NAMED_FILL, spec, part=part)
    assert not isinstance(got, Refusal), got
    assert "part.pattern_fill('Boss', 'region2'" in got.text
    assert 'spacing=10.0 * mm' in got.text
    assert "name='Fill'" in got.text
    rebuilt = _run(got.text)
    node = rebuilt.get_feature('Fill')
    assert node.kind == 'pattern_fill'
    assert node.params['feature'] == 'Boss'
    assert node.params['sketch'] == 'region2'
    assert node.params['spacing_si'] == pytest.approx(0.010)
    assert node.children[0].name == 'Boss'
    stations = fill_stations(rebuilt, 'region2', 0.010)
    assert len(stations) == node.params['count']
    assert node.params['count'] >= 2
    _maybe_occ_volume(rebuilt, node.params['count'] * 125.0, rel=1e-3)


def test_type_name_and_unrelated_source_unchanged():
    part = _run(NAMED_CURVE)
    spec = _curve_spec(seed='Boss', curve='path2', count=5, align='tangent')
    got = rewrite_driven_pattern(NAMED_CURVE, spec, part=part)
    assert not isinstance(got, Refusal), got
    assert "name='Along'" in got.text
    assert 'part.pattern_curve' in got.text
    assert 'pattern_fill' not in got.text.split('pattern_curve', 1)[1]
    assert 'pattern_sketch' not in got.text.split('pattern_curve', 1)[1]
    assert '# keep me' in got.text
    assert "name='After'" in got.text
    assert "name='Pad'" in got.text
    tree = ast.parse(got.text)
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == 'pattern_curve'
    ]
    assert len(calls) == 1
    rebuilt = _run(got.text)
    assert rebuilt.get_feature('Along').name == 'Along'
    assert rebuilt.get_feature('Along').kind == 'pattern_curve'
    assert rebuilt.get_feature('After') is not None


def test_callback_owned_apply_one_undo_no_basic_second_write(monkeypatch):
    _app()
    part = _run(NAMED_CURVE)
    host = RecordingHost(NAMED_CURVE, part)
    assert host_supports_driven_pattern_retarget(host)

    def auto_apply(self):
        self._seed.setCurrentText('Boss')
        self._curve.setCurrentText('path2')
        self._count.setText('6')
        index = self._align.findData('tangent')
        self._align.setCurrentIndex(index)
        QApplication.processEvents()
        _shot(self, 'station_preview')
        self._preview.setFocus()
        QApplication.processEvents()
        _shot(self, 'focus')
        self.resize(320, 520)
        QApplication.processEvents()
        _shot(self, 'narrow')
        self.apply_retarget()
        return int(self.result())

    monkeypatch.setattr(PatternDrivenOptionsDialog, 'exec', auto_apply)

    def open_options(self):
        self.open_references_options()
        return int(self.result())

    monkeypatch.setattr(PatternCurveDialog, 'exec', open_options)
    current = pattern_curve_edit_from_source(NAMED_CURVE, 'Along')
    asked = _production_edit_entry(host, current, unit='mm')
    assert asked is None
    assert len(host.replaces) == 1
    assert host.saves == 0
    assert host._dirty is True
    assert host._title.startswith('*')
    assert host.reruns == 1
    assert host._statusbar.messages
    assert len(host.undo) == 1
    assert host.undo[0] == NAMED_CURVE
    text = host._editor.text()
    assert "part.pattern_curve('Boss', 'path2'" in text
    assert 'count=6' in text
    rebuilt = _run(text)
    node = rebuilt.get_feature('Along')
    assert node.params['feature'] == 'Boss'
    assert node.params['curve'] == 'path2'
    assert node.params['count'] == 6
    assert node.children[0].name == 'Boss'
    assert curve_stations(rebuilt, 'path2', 6)[0].point[0] == pytest.approx(0.0)

    host_basic = RecordingHost(NAMED_CURVE, part)

    def accept_basic(self):
        self._count.setText('6')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PatternCurveDialog, 'exec', accept_basic)
    current = pattern_curve_edit_from_source(NAMED_CURVE, 'Along')
    asked = _production_edit_entry(host_basic, current, unit='mm')
    assert isinstance(asked, PatternCurveEdit)
    assert asked.count == 6
    assert asked.curve == 'guide'
    assert asked.feature == 'Pad'
    assert asked.name == 'Along'
    assert 'count=6' in host_basic._editor.text()
    assert 'part.pattern_curve(Pad, guide' in host_basic._editor.text()
    _teardown(host, host_basic)


def test_cycle_future_or_unknown_ref_refused():
    part = _run(NAMED_CURVE)
    self_ref = rewrite_driven_pattern(
        NAMED_CURVE, _curve_spec(seed='Along'), part=part)
    assert isinstance(self_ref, Refusal)
    assert SELF_REF in str(self_ref)
    future = rewrite_driven_pattern(
        NAMED_CURVE, _curve_spec(seed='After'), part=part)
    assert isinstance(future, Refusal)
    assert FUTURE_REF in str(future)
    unknown = rewrite_driven_pattern(
        NAMED_CURVE, _curve_spec(seed='Nope'), part=part)
    assert isinstance(unknown, Refusal)
    assert 'Nope' in str(unknown)
    assert rewrite_driven_pattern(
        NAMED_CURVE, _curve_spec(), part=part).text  # original seed still ok
    _app()
    host = RecordingHost(NAMED_CURVE, part)
    dlg = PatternDrivenOptionsDialog(
        host, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=host, part=part, source=NAMED_CURVE, unit='mm')
    dlg._seed.addItem('After')
    dlg._seed.setCurrentText('After')
    assert dlg.apply_retarget() is False
    assert FUTURE_REF in dlg.last_error
    dlg._seed.addItem('Along')
    dlg._seed.setCurrentText('Along')
    assert dlg.apply_retarget() is False
    assert SELF_REF in dlg.last_error
    assert host.replaces == []
    assert host._editor.text() == NAMED_CURVE
    _shot(dlg, 'refusal')
    _teardown(dlg, host)


def test_ambiguous_computed_source_no_write():
    part = _run(COMPUTED_CURVE)
    spec = _curve_spec(curve='guide', count=6)
    got = rewrite_driven_pattern(COMPUTED_CURVE, spec, part=part)
    assert isinstance(got, Refusal)
    assert AMBIGUOUS_COMPUTED in str(got)
    host = RecordingHost(COMPUTED_CURVE, part)
    result = apply_owned_driven_pattern(
        host, spec, base_source=COMPUTED_CURVE, part=part)
    assert isinstance(result, Refusal)
    assert host.replaces == []
    assert host._editor.text() == COMPUTED_CURVE
    _teardown(host)


def test_cancel_escape_stale_source_document_missing_host():
    _app()
    part = _run(NAMED_CURVE)
    host = RecordingHost(NAMED_CURVE, part)
    dlg = PatternDrivenOptionsDialog(
        host, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=host, part=part, source=NAMED_CURVE, unit='mm')
    dlg.show()
    QApplication.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert dlg.consumed is False
    assert host.replaces == []
    assert host.reruns == 0
    assert host._editor.text() == NAMED_CURVE
    _teardown(dlg)

    stale = RecordingHost(NAMED_CURVE, part)
    dlg = PatternDrivenOptionsDialog(
        stale, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=stale, part=part, source=NAMED_CURVE, unit='mm')
    stale._editor._text = NAMED_CURVE + '\n# drifted\n'
    dlg._count.setText('6')
    assert dlg.apply_retarget() is False
    assert STALE_SOURCE in dlg.last_error
    assert stale.replaces == []
    _teardown(dlg, stale)

    doc = RecordingHost(NAMED_CURVE, part)
    doc._file_path = '/tmp/a.kenforma'
    dlg = PatternDrivenOptionsDialog(
        doc, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=doc, part=part, source=NAMED_CURVE, unit='mm')
    doc._file_path = '/tmp/b.kenforma'
    dlg._count.setText('6')
    assert dlg.apply_retarget() is False
    assert doc.replaces == []
    _teardown(dlg, doc)

    bare = PatternCurveDialog(
        None, count=4, feature='Pad', curve='guide', title='Edit Along')
    btn = bare.findChild(QPushButton, 'patternReferencesOptions')
    assert btn is not None
    assert btn.isEnabled() is False
    assert MISSING_HOST in btn.toolTip()
    assert host_supports_driven_pattern_retarget(None) is False
    _teardown(bare, host)


def test_nonfinite_spacing_and_bad_count():
    _app()
    part_c = _run(NAMED_CURVE)
    host_c = RecordingHost(NAMED_CURVE, part_c)
    dlg = PatternDrivenOptionsDialog(
        host_c, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=host_c, part=part_c, source=NAMED_CURVE, unit='mm')
    dlg._count.setText('1')
    assert dlg.apply_retarget() is False
    assert COUNT_LT_2 in dlg.last_error
    dlg._count.setText('0')
    assert dlg.apply_retarget() is False
    dlg._count.setText('nan')
    assert dlg.apply_retarget() is False
    dlg._count.setText('')
    assert dlg.apply_retarget() is False
    assert host_c.replaces == []
    _teardown(dlg, host_c)

    part_f = _run(NAMED_FILL)
    host_f = RecordingHost(NAMED_FILL, part_f)
    dlg = PatternDrivenOptionsDialog(
        host_f, kind='pattern_fill',
        edit=pattern_fill_edit_from_source(NAMED_FILL, 'Fill'),
        host=host_f, part=part_f, source=NAMED_FILL, unit='mm')
    for raw in ('0', '-1', 'nan', 'inf', ''):
        dlg._spacing.setText(raw)
        assert dlg.apply_retarget() is False, raw
        assert FILL_SPACING in dlg.last_error or dlg.last_error
    assert host_f.replaces == []
    _shot(dlg, 'fill_refusal')
    _teardown(dlg, host_f)


def test_mm_inch_source_units():
    mm_part = _run(NAMED_FILL)
    mm_got = rewrite_driven_pattern(
        NAMED_FILL,
        DrivenPatternRetarget(
            kind='pattern_fill', name='Fill', seed='Pad',
            sketch='region', spacing=10.0, unit='mm'),
        part=mm_part)
    assert not isinstance(mm_got, Refusal), mm_got
    assert 'spacing=10.0 * mm' in mm_got.text
    mm_rebuilt = _run(mm_got.text)
    assert mm_rebuilt.get_feature('Fill').params['spacing_si'] == pytest.approx(
        0.010)

    inch_part = _run(INCH_FILL)
    inch_got = rewrite_driven_pattern(
        INCH_FILL,
        DrivenPatternRetarget(
            kind='pattern_fill', name='Fill', seed='Pad',
            sketch='region', spacing=0.5, unit='inch'),
        part=inch_part)
    assert not isinstance(inch_got, Refusal), inch_got
    assert 'spacing=0.5 * inch' in inch_got.text
    assert ' * mm' not in inch_got.text.split('pattern_fill', 1)[1]
    inch_rebuilt = _run(inch_got.text)
    assert inch_rebuilt.get_feature('Fill').params['spacing_si'] == pytest.approx(
        0.5 * 0.0254)

    _app()
    host = RecordingHost(INCH_FILL, inch_part)
    dlg = PatternDrivenOptionsDialog(
        host, kind='pattern_fill',
        edit=pattern_fill_edit_from_source(INCH_FILL, 'Fill', unit='inch'),
        host=host, part=inch_part, source=INCH_FILL, unit='inch')
    assert 'inch' in dlg._spacing.placeholderText()
    assert FILL_SPACING_TIP in dlg._spacing.toolTip()
    assert ALIGN_NONE_TIP
    assert ALIGN_TANGENT_TIP
    _shot(dlg, 'fill_inch')
    _teardown(dlg, host)


def test_uxc_station_seed_tooltips_and_tab():
    _app()
    part = _run(NAMED_CURVE)
    host = RecordingHost(NAMED_CURVE, part)
    dlg = PatternDrivenOptionsDialog(
        host, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=host, part=part, source=NAMED_CURVE, unit='mm')
    assert 'seed' in dlg._seed.toolTip().lower()
    assert dlg._name.toolTip() == NAME_TYPE_FIXED
    assert dlg._kind_label.toolTip() == NAME_TYPE_FIXED
    assert PREVIEW_NOT_CERTIFIED in dlg._preview.toolTip()
    assert 'arc-length' in dlg._align.toolTip().lower() or 'tangent' in (
        dlg._align.toolTip().lower())
    preview = [
        dlg._preview.item(i).text() for i in range(dlg._preview.count())]
    assert any('Instance 0 (seed)' in row for row in preview)
    assert any('Affected:' in row for row in preview)
    dlg._seed.setFocus()
    QApplication.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Tab)
    QApplication.processEvents()
    _shot(dlg, 'tab_focus')
    tokens = chrome_tokens()
    assert contrast_ratio(tokens['text'], tokens['surface']) >= 4.5
    assert contrast_ratio(tokens['checked_fg'], tokens['checked_bg']) >= 4.5
    _teardown(dlg, host)


def test_decision_5_literal_pins():
    assert OPTIONS_LABEL == 'Pattern references/options…'
    assert UNCHANGED_APPLY == 'No pattern references changed.'
    assert TOO_MANY_STATIONS == (
        'That pattern would create too many stations to preview or apply here.')
    assert NAME_TYPE_FIXED == (
        'Name and type stay put here. Rename in the feature tree, or create '
        'another pattern to change type.')
    assert POINTS_READONLY == (
        'All author points; edit the sketch to change membership or order.')
    assert PREVIEW_NOT_CERTIFIED == (
        'Station list is a schematic of instance origins, not a B-rep overlay.')
    assert SELF_REF == 'A pattern cannot use itself as a seed or path.'
    assert FUTURE_REF == 'A pattern cannot depend on a later feature.'
    assert STALE_SOURCE == 'The file changed since this dialog opened.'
    assert AMBIGUOUS_COMPUTED == (
        'This pattern call uses a computed selector — retarget it in the '
        'file, or pick an explicit named reference.')
    assert PREVIEW_STATION_CAP == 64
    assert APPLY_STATION_CAP == 4096
    assert REBOUND_REF == 'Name {name!r} is rebound before this pattern call.'


def test_noop_apply_zero_writer_callbacks():
    _app()
    part = _run(NAMED_CURVE)
    host = RecordingHost(NAMED_CURVE, part)
    dlg = PatternDrivenOptionsDialog(
        host, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=host, part=part, source=NAMED_CURVE, unit='mm')
    assert dlg.apply_retarget() is False
    assert dlg.last_error == (
        f'{UNCHANGED_APPLY} Change a seed, path, count, alignment, or '
        'spacing before Apply.')
    assert host.replaces == []
    assert host.reruns == 0
    assert host.undo == []
    assert host._dirty is False
    assert host._editor.text() == NAMED_CURVE
    _teardown(dlg, host)


def test_mixed_unit_spacing_emits_entered_unit():
    mm_src = NAMED_FILL.replace('spacing=20.0 * mm', 'spacing=25.4 * mm')
    part = _run(mm_src)
    got = rewrite_driven_pattern(
        mm_src,
        DrivenPatternRetarget(
            kind='pattern_fill', name='Fill', seed='Pad',
            sketch='region', spacing=0.5, unit='mm', spacing_unit='inch'),
        part=part)
    assert not isinstance(got, Refusal), got
    assert 'spacing=0.5 * inch' in got.text
    rebuilt = _run(got.text)
    assert rebuilt.get_feature('Fill').params['spacing_si'] == pytest.approx(
        0.5 * 0.0254)

    inch_src = INCH_FILL.replace('spacing=1.0 * inch', 'spacing=1 * inch')
    inch_part = _run(inch_src)
    got = rewrite_driven_pattern(
        inch_src,
        DrivenPatternRetarget(
            kind='pattern_fill', name='Fill', seed='Pad',
            sketch='region', spacing=10.0, unit='inch', spacing_unit='mm'),
        part=inch_part)
    assert not isinstance(got, Refusal), got
    assert 'spacing=10.0 * mm' in got.text
    assert '10.0 * inch' not in got.text
    rebuilt = _run(got.text)
    assert rebuilt.get_feature('Fill').params['spacing_si'] == pytest.approx(
        0.010)

    got = rewrite_driven_pattern(
        NAMED_FILL,
        DrivenPatternRetarget(
            kind='pattern_fill', name='Fill', seed='Pad',
            sketch='region', spacing=0.02, unit='mm', spacing_unit='yard'),
        part=_run(NAMED_FILL))
    assert not isinstance(got, Refusal), got
    assert 'spacing=0.02 * yard' in got.text
    rebuilt = _run(got.text)
    assert rebuilt.get_feature('Fill').params['spacing_si'] == pytest.approx(
        0.02 * 0.9144)

    qualified = NAMED_FILL.replace(
        'from kenforma.units import UnitSystem, mm',
        'import kenforma.units as u\nfrom kenforma.units import UnitSystem, mm',
    ).replace('spacing=20.0 * mm', 'spacing=25.4 * u.mm')
    q_part = _run(qualified)
    got = rewrite_driven_pattern(
        qualified,
        DrivenPatternRetarget(
            kind='pattern_fill', name='Fill', seed='Pad',
            sketch='region', spacing=0.5, unit='mm', spacing_unit='inch'),
        part=q_part)
    assert not isinstance(got, Refusal), got
    assert '0.5 * u.inch' in got.text
    rebuilt = _run(got.text)
    assert rebuilt.get_feature('Fill').params['spacing_si'] == pytest.approx(
        0.5 * 0.0254)


def test_untouched_spacing_preserves_lexical_span():
    src = NAMED_FILL.replace('spacing=20.0 * mm', 'spacing=2. * mm')
    part = _run(src)
    got = rewrite_driven_pattern(
        src,
        DrivenPatternRetarget(
            kind='pattern_fill', name='Fill', seed='Boss',
            sketch='region', spacing=2.0, unit='mm', spacing_unit='mm'),
        part=part)
    assert not isinstance(got, Refusal), got
    assert 'spacing=2. * mm' in got.text
    assert "part.pattern_fill('Boss', region" in got.text or (
        "part.pattern_fill('Boss', 'region'" in got.text)


def test_unicode_identifiers_and_comments_survive_splice():
    src = NAMED_CURVE.replace("name='driven'", "name='Café'").replace(
        "Pad = part.extrude(profile, depth=size, name='Pad')",
        "Pad = part.extrude(profile, depth=size, name='Pad')  # café 幅",
    ).replace(
        "Boss = part.extrude(boss_profile, depth=size, name='Boss')",
        "Wide = part.extrude(boss_profile, depth=size, name='幅')  # keep café",
    ).replace(
        "part.pattern_curve(Pad, guide, count=4, name='Along')  # keep me",
        "part.pattern_curve(Pad, guide, count=4, name='Along')  # keep me café 幅",
    )
    part = _run(src)
    got = rewrite_driven_pattern(
        src, _curve_spec(seed='幅', curve='path2', count=6, align='tangent'),
        part=part)
    assert not isinstance(got, Refusal), got
    assert '# keep me café 幅' in got.text
    assert '# café 幅' in got.text
    assert "name='幅'" in got.text
    tree = ast.parse(got.text)
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == 'pattern_curve'
        and any(
            isinstance(kw.value, ast.Constant) and kw.value.value == 'Along'
            for kw in node.keywords if kw.arg == 'name')
    ]
    assert len(calls) == 1
    seed = calls[0].args[0]
    assert isinstance(seed, ast.Constant) and seed.value == '幅'
    path = calls[0].args[1]
    assert isinstance(path, ast.Constant) and path.value == 'path2'
    rebuilt = _run(got.text)
    assert rebuilt.get_feature('Along').params['feature'] == '幅'


def test_named_binding_never_emits_unbound_identifier():
    src = NAMED_CURVE.replace(
        "Pad = part.extrude(profile, depth=size, name='Pad')",
        "new_seed = part.extrude(profile, depth=size, name='NewSeed')",
    ).replace(
        "part.pattern_curve(Pad, guide, count=4, name='Along')  # keep me",
        "part.pattern_curve(new_seed, guide, count=4, name='Along')  # keep me",
    )
    part = _run(src)
    assert 'NewSeed' in list_seed_options(part, 'Along')
    got = rewrite_driven_pattern(
        src, _curve_spec(seed='NewSeed', curve='guide', count=5),
        part=part)
    assert not isinstance(got, Refusal), got
    tree = ast.parse(got.text)
    calls = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == 'pattern_curve'
    ]
    assert len(calls) == 1
    seed = calls[0].args[0]
    assert isinstance(seed, ast.Constant) and seed.value == 'NewSeed'
    assert 'pattern_curve(NewSeed,' not in got.text
    rebuilt = _run(got.text)
    assert rebuilt.get_feature('Along').params['feature'] == 'NewSeed'


def test_rebound_pad_equals_boss_refuses():
    src = NAMED_CURVE.replace(
        "part.pattern_curve(Pad, guide, count=4, name='Along')  # keep me",
        "Pad = Boss\npart.pattern_curve(Pad, guide, count=4, name='Along')  # keep me",
    )
    part = _run(src)
    got = rewrite_driven_pattern(
        src, _curve_spec(seed='Boss', curve='guide', count=5),
        part=part)
    assert isinstance(got, Refusal)
    assert got.message == REBOUND_REF.format(name='Pad')
    host = RecordingHost(src, part)
    result = apply_owned_driven_pattern(
        host, _curve_spec(seed='Boss', count=5), base_source=src, part=part)
    assert isinstance(result, Refusal)
    assert host.replaces == []
    assert host._editor.text() == src
    _teardown(host)


def test_huge_count_and_fill_grid_bound_preview_without_allocating():
    part = _run(NAMED_CURVE)
    spec = _curve_spec(count=1_000_000_000)
    estimated = estimate_station_count(part, spec)
    assert estimated == 1_000_000_000
    preview = preview_stations(part, spec)
    assert isinstance(preview, Refusal)
    assert preview.message == TOO_MANY_STATIONS
    got = rewrite_driven_pattern(NAMED_CURVE, spec, part=part)
    assert isinstance(got, Refusal)
    assert got.message == TOO_MANY_STATIONS

    fill_part = _run(NAMED_FILL)
    tiny = DrivenPatternRetarget(
        kind='pattern_fill', name='Fill', seed='Pad',
        sketch='region', spacing=1e-12, unit='mm', spacing_unit='mm')
    estimated = estimate_station_count(fill_part, tiny)
    assert not isinstance(estimated, Refusal)
    assert estimated > APPLY_STATION_CAP
    preview = preview_stations(fill_part, tiny)
    assert isinstance(preview, Refusal)
    assert preview.message == TOO_MANY_STATIONS

    _app()
    host = RecordingHost(NAMED_CURVE, part)
    dlg = PatternDrivenOptionsDialog(
        host, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=host, part=part, source=NAMED_CURVE, unit='mm')
    dlg._count.setText('1000000000')
    QApplication.processEvents()
    rows = [dlg._preview.item(i).text() for i in range(dlg._preview.count())]
    assert any(TOO_MANY_STATIONS in row for row in rows)
    assert dlg.apply_retarget() is False
    assert host.replaces == []
    _teardown(dlg, host)


def test_read_only_author_points_and_fixed_name_type():
    _app()
    part = _run(NAMED_SKETCH)
    host = RecordingHost(NAMED_SKETCH, part)
    dlg = PatternDrivenOptionsDialog(
        host, kind='pattern_sketch',
        edit=pattern_sketch_edit_from_source(NAMED_SKETCH, 'AtPts'),
        host=host, part=part, source=NAMED_SKETCH, unit='mm')
    assert dlg._points_note.text() == POINTS_READONLY
    assert dlg._fixed_note.text() == NAME_TYPE_FIXED
    for row in range(dlg._points.count()):
        item = dlg._points.item(row)
        assert not (item.flags() & Qt.ItemFlag.ItemIsUserCheckable)
    _teardown(dlg, host)


def test_injected_valueerror_syntaxerror_are_atomic_refusals(monkeypatch):
    _app()
    part = _run(NAMED_CURVE)
    host = RecordingHost(NAMED_CURVE, part)

    def boom_value(*_args, **_kwargs):
        raise ValueError('injected')

    monkeypatch.setattr(
        'kenforma.ui.product_driven_patterns._rewrite_driven_pattern',
        boom_value)
    dlg = PatternDrivenOptionsDialog(
        host, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=host, part=part, source=NAMED_CURVE, unit='mm')
    dlg._count.setText('6')
    assert dlg.apply_retarget() is False
    assert dlg.last_error
    assert host.replaces == []
    assert host._editor.text() == NAMED_CURVE
    _teardown(dlg)

    def boom_syntax(*_args, **_kwargs):
        raise SyntaxError('injected')

    monkeypatch.setattr(
        'kenforma.ui.product_driven_patterns._rewrite_driven_pattern',
        boom_syntax)
    dlg = PatternDrivenOptionsDialog(
        host, kind='pattern_curve',
        edit=pattern_curve_edit_from_source(NAMED_CURVE, 'Along'),
        host=host, part=part, source=NAMED_CURVE, unit='mm')
    dlg._count.setText('6')
    assert dlg.apply_retarget() is False
    assert dlg.last_error
    assert host.replaces == []
    _teardown(dlg, host)


def test_preserve_precise_and_yard_when_unchanged():
    src = NAMED_FILL.replace(
        'from kenforma.units import UnitSystem, mm',
        'from kenforma.units import UnitSystem, mm, yard, meter',
    ).replace('spacing=20.0 * mm', 'spacing=0.02 * yard')
    part = _run(src)
    got = rewrite_driven_pattern(
        src,
        DrivenPatternRetarget(
            kind='pattern_fill', name='Fill', seed='Pad',
            sketch='region', spacing=18.288, unit='mm', spacing_unit='mm'),
        part=part)
    assert not isinstance(got, Refusal), got
    assert 'spacing=0.02 * yard' in got.text
    meter_src = src.replace('spacing=0.02 * yard', 'spacing=0.02 * meter')
    got2 = rewrite_driven_pattern(
        meter_src,
        DrivenPatternRetarget(
            kind='pattern_fill', name='Fill', seed='Pad',
            sketch='region', spacing=20.0, unit='mm', spacing_unit='mm'),
        part=_run(meter_src))
    assert not isinstance(got2, Refusal), got2
    assert 'spacing=0.02 * meter' in got2.text
