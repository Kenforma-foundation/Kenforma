"""
tests/test_ui_pattern_more_dialogs.py
=====================================
Edit curve / sketch / fill patterns. Pure rewrite plus offscreen
forms.

Each kind is recognised from a built part, the dialog prefill
matches the source, and changing count (curve) or spacing (fill)
rewrites only that kwarg and rebuilds. Kernel refusals
(``count < 2``, non-positive fill spacing) show unchanged. One
undo restores the source byte-identical. Sketch count is
read-only chrome — the kernel takes no count or spacing kwargs.
"""

from __future__ import annotations

import ast

import pytest

from kenforma.geometry.pattern_driven import COUNT_LT_2, FILL_SPACING
from kenforma.runner import KenformaRunner
from kenforma.ui.feature_edit import (
    PatternCurveEdit,
    PatternFillEdit,
    PatternSketchEdit,
    apply_edit,
    edit_action_label,
    edit_from_source,
    editable_kind,
    format_pattern_curve,
    format_pattern_equal_spacing,
    format_pattern_sketch,
    is_editable_feature,
    pattern_curve_edit_from_feature,
    pattern_curve_edit_from_source,
    pattern_fill_edit_from_feature,
    pattern_fill_edit_from_source,
    pattern_sketch_edit_from_feature,
    pattern_sketch_edit_from_source,
)
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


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
'''

NAMED_CURVE = _PAD + '''
@part.sketch(part.XY_plane, name='guide')
def guide(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='G0')
    b = sk.point(60.0 * mm, 0.0 * mm, name='G1')
    sk.line(a, b, name='C1')
    return sk

part.pattern_curve(Pad, guide, count=4, name='Along')
'''

PLACED_CURVE = _PAD + '''
@part.sketch(part.XY_plane, name='guide')
def guide(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='G0')
    b = sk.point(60.0 * mm, 0.0 * mm, name='G1')
    sk.line(a, b, name='C1')
    return sk

part.pattern_curve(Pad, guide, count=4)
'''

POSITIONAL_CURVE = _PAD + '''
@part.sketch(part.XY_plane, name='guide')
def guide(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='G0')
    b = sk.point(60.0 * mm, 0.0 * mm, name='G1')
    sk.line(a, b, name='C1')
    return sk

part.pattern_curve(Pad, guide, 4, name='Along')
'''

TANGENT_CURVE = _PAD + '''
@part.sketch(part.XY_plane, name='guide')
def guide(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='G0')
    b = sk.point(60.0 * mm, 0.0 * mm, name='G1')
    sk.line(a, b, name='C1')
    return sk

part.pattern_curve(Pad, guide, count=4, align='tangent', name='Along')
'''

COMPUTED_CURVE_COUNT = _PAD + '''
@part.sketch(part.XY_plane, name='guide')
def guide(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='G0')
    b = sk.point(60.0 * mm, 0.0 * mm, name='G1')
    sk.line(a, b, name='C1')
    return sk

N = 4
part.pattern_curve(Pad, guide, count=N, name='Along')
'''

NAMED_SKETCH = _PAD + '''
@part.sketch(part.XY_plane, name='spots')
def spots(sk):
    sk.point(0.0 * mm, 0.0 * mm, name='A')
    sk.point(20.0 * mm, 0.0 * mm, name='B')
    sk.point(40.0 * mm, 10.0 * mm, name='C')
    return sk

part.pattern_sketch(Pad, spots, name='AtPts')
'''

PLACED_SKETCH = _PAD + '''
@part.sketch(part.XY_plane, name='spots')
def spots(sk):
    sk.point(0.0 * mm, 0.0 * mm, name='A')
    sk.point(20.0 * mm, 0.0 * mm, name='B')
    return sk

part.pattern_sketch(Pad, spots)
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

part.pattern_fill(Pad, region, spacing=20.0 * mm, name='Fill')
'''

POSITIONAL_FILL = _PAD + '''
@part.sketch(part.XY_plane, name='region')
def region(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (40.0 * mm, 0.0 * mm),
        (40.0 * mm, 40.0 * mm),
        (0.0 * mm, 40.0 * mm),
    ], name='box')
    return sk

part.pattern_fill(Pad, region, 20.0 * mm, name='Fill')
'''

COMPUTED_FILL_SPACING = _PAD + '''
@part.sketch(part.XY_plane, name='region')
def region(sk):
    sk.polyline([
        (0.0 * mm, 0.0 * mm),
        (40.0 * mm, 0.0 * mm),
        (40.0 * mm, 40.0 * mm),
        (0.0 * mm, 40.0 * mm),
    ], name='box')
    return sk

PITCH = 20.0 * mm
part.pattern_fill(Pad, region, spacing=PITCH, name='Fill')
'''


def _run(source):
    result = KenformaRunner().run_source(source)
    assert result.success, result.errors
    assert result.part is not None
    return result.part


def _undo_bytes(before: str, after: str) -> str:
    span = replacement_span(before, after)
    assert span is not None
    start, end, old, new = span
    assert before[:start] + new + before[end:] == after
    return after[:start] + old + after[start + len(new):]


def _curve(source=NAMED_CURVE, **kwargs):
    current = pattern_curve_edit_from_source(
        source, kwargs.pop('name', 'Along'))
    assert isinstance(current, PatternCurveEdit), current
    fields = dict(
        name=current.name,
        count=current.count,
        align=current.align,
        feature=current.feature,
        curve=current.curve,
    )
    fields.update(kwargs)
    got = apply_edit(source, PatternCurveEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


def _fill(source=NAMED_FILL, **kwargs):
    current = pattern_fill_edit_from_source(
        source, kwargs.pop('name', 'Fill'))
    assert isinstance(current, PatternFillEdit), current
    fields = dict(
        name=current.name,
        spacing=current.spacing,
        feature=current.feature,
        sketch=current.sketch,
        count=current.count,
    )
    fields.update(kwargs)
    got = apply_edit(source, PatternFillEdit(**fields))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestChrome:

    def test_it_names_the_curve(self):
        assert format_pattern_curve('guide') == 'guide'

    def test_it_names_the_sketch(self):
        assert format_pattern_sketch('spots') == 'spots'

    def test_equal_spacing_is_chrome(self):
        assert format_pattern_equal_spacing() == 'Equal spacing'

    def test_empty_says_stay_put(self):
        assert 'stays put' in format_pattern_curve('')
        assert 'stays put' in format_pattern_sketch('')


class TestReadTheCurve:

    def test_it_is_recognised_from_a_built_part(self):
        part = _run(NAMED_CURVE)
        feat = part.get_feature('Along')
        assert editable_kind(feat) == 'pattern_curve'
        assert is_editable_feature(feat)
        assert edit_action_label(feat) == 'Edit curve pattern "Along"…'
        got = edit_from_source(NAMED_CURVE, 'Along', feat)
        assert isinstance(got, PatternCurveEdit)
        assert got.count == 4
        assert got.align == 'none'
        assert got.feature == 'Pad'
        assert got.curve == 'guide'

    def test_prefill_matches_the_source(self):
        got = pattern_curve_edit_from_source(NAMED_CURVE, 'Along')
        assert isinstance(got, PatternCurveEdit)
        assert got.count == 4
        assert got.align == 'none'
        assert got.feature == 'Pad'
        assert got.curve == 'guide'

    def test_a_place_pattern_matches_the_auto_name(self):
        part = _run(PLACED_CURVE)
        feat = part.get_feature('CrvPat1')
        got = pattern_curve_edit_from_source(PLACED_CURVE, 'CrvPat1', feat)
        assert isinstance(got, PatternCurveEdit)
        assert got.count == 4

    def test_a_positional_count_is_read(self):
        got = pattern_curve_edit_from_source(POSITIONAL_CURVE, 'Along')
        assert got.count == 4

    def test_tangent_align_is_read(self):
        got = pattern_curve_edit_from_source(TANGENT_CURVE, 'Along')
        assert got.align == 'tangent'

    def test_pattern_curve_edit_from_feature_reads_count(self):
        part = _run(NAMED_CURVE)
        got = pattern_curve_edit_from_feature(part.get_feature('Along'))
        assert got.count == 4
        assert got.curve == 'guide'


class TestWriteCurveCount:

    def test_changing_count_rewrites_only_that_kwarg_and_rebuilds(self):
        got = _curve(count=6)
        assert 'count=6' in got.text
        assert 'count=4' not in got.text
        assert 'part.pattern_curve(Pad, guide' in got.text
        assert "name='Along'" in got.text
        rebuilt = _run(got.text)
        assert rebuilt.get_feature('Along').params['count'] == 6

    def test_a_place_pattern_call_gains_name(self):
        got = _curve(PLACED_CURVE, name='CrvPat1', count=6)
        assert "name='CrvPat1'" in got.text
        assert 'count=6' in got.text

    def test_the_seed_curve_and_equal_spacing_stay_put(self):
        got = _curve(count=6)
        assert 'part.pattern_curve(Pad, guide' in got.text
        assert 'align=' not in got.text

    def test_it_rewrites_a_positional_count(self):
        got = _curve(POSITIONAL_CURVE, count=6)
        assert 'guide, 6,' in got.text
        assert 'guide, 4,' not in got.text

    def test_changing_align_rewrites_only_align(self):
        got = _curve(align='tangent')
        assert "align='tangent'" in got.text
        assert 'count=4' in got.text
        rebuilt = _run(got.text)
        assert rebuilt.get_feature('Along').params['align'] == 'tangent'


class TestCurveRefusals:

    def test_no_call(self):
        got = apply_edit(
            'part = Part()\n', PatternCurveEdit(name='Along', count=6))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_count_is_refused(self):
        got = apply_edit(
            COMPUTED_CURVE_COUNT, PatternCurveEdit(name='Along', count=6))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'N' in str(got)

    def test_count_below_two_is_the_kernel_refusal(self):
        source = NAMED_CURVE
        got = apply_edit(
            source, PatternCurveEdit(name='Along', count=1))
        assert isinstance(got, Refusal)
        assert str(got).startswith(COUNT_LT_2)
        assert source == NAMED_CURVE

    def test_two_calls_with_the_same_name(self):
        source = (
            NAMED_CURVE
            + NAMED_CURVE[NAMED_CURVE.index('part.pattern_curve'):])
        got = apply_edit(source, PatternCurveEdit(name='Along', count=6))
        assert isinstance(got, Refusal)
        assert 'more than once' in str(got)


class TestCurveUndo:

    def test_one_undo_restores_the_source_byte_identical(self):
        got = _curve(count=6)
        assert _undo_bytes(NAMED_CURVE, got.text) == NAMED_CURVE


class TestReadTheSketch:

    def test_it_is_recognised_from_a_built_part(self):
        part = _run(NAMED_SKETCH)
        feat = part.get_feature('AtPts')
        assert editable_kind(feat) == 'pattern_sketch'
        assert is_editable_feature(feat)
        assert edit_action_label(feat) == 'Edit sketch pattern "AtPts"…'
        got = edit_from_source(NAMED_SKETCH, 'AtPts', feat)
        assert isinstance(got, PatternSketchEdit)
        assert got.count == 3
        assert got.feature == 'Pad'
        assert got.sketch == 'spots'

    def test_prefill_matches_the_source(self):
        part = _run(NAMED_SKETCH)
        got = pattern_sketch_edit_from_source(
            NAMED_SKETCH, 'AtPts', part.get_feature('AtPts'))
        assert isinstance(got, PatternSketchEdit)
        assert got.count == 3
        assert got.sketch == 'spots'

    def test_a_place_pattern_matches_the_auto_name(self):
        part = _run(PLACED_SKETCH)
        feat = part.get_feature('SkPat1')
        got = pattern_sketch_edit_from_source(PLACED_SKETCH, 'SkPat1', feat)
        assert isinstance(got, PatternSketchEdit)
        assert got.count == 2

    def test_pattern_sketch_edit_from_feature_reads_count(self):
        part = _run(NAMED_SKETCH)
        got = pattern_sketch_edit_from_feature(part.get_feature('AtPts'))
        assert got.count == 3
        assert got.sketch == 'spots'


class TestWriteSketchChrome:

    def test_changing_count_does_not_inject_a_kwarg(self):
        """The kernel takes no count=; chrome stays put and rebuilds."""
        part = _run(NAMED_SKETCH)
        current = pattern_sketch_edit_from_source(
            NAMED_SKETCH, 'AtPts', part.get_feature('AtPts'))
        got = apply_edit(
            NAMED_SKETCH,
            PatternSketchEdit(
                name=current.name, count=8,
                feature=current.feature, sketch=current.sketch))
        assert isinstance(got, SourceEdit), got
        assert 'count=' not in got.text.split('pattern_sketch', 1)[1]
        assert 'part.pattern_sketch(Pad, spots' in got.text
        rebuilt = _run(got.text)
        assert rebuilt.get_feature('AtPts').params['count'] == 3

    def test_a_place_pattern_call_gains_name(self):
        got = apply_edit(
            PLACED_SKETCH, PatternSketchEdit(name='SkPat1', count=2))
        assert isinstance(got, SourceEdit), got
        assert "name='SkPat1'" in got.text
        rebuilt = _run(got.text)
        assert rebuilt.get_feature('SkPat1').params['count'] == 2


class TestSketchUndo:

    def test_one_undo_restores_the_source_byte_identical(self):
        got = apply_edit(
            PLACED_SKETCH, PatternSketchEdit(name='SkPat1', count=2))
        assert isinstance(got, SourceEdit), got
        assert _undo_bytes(PLACED_SKETCH, got.text) == PLACED_SKETCH


class TestReadTheFill:

    def test_it_is_recognised_from_a_built_part(self):
        part = _run(NAMED_FILL)
        feat = part.get_feature('Fill')
        assert editable_kind(feat) == 'pattern_fill'
        assert is_editable_feature(feat)
        assert edit_action_label(feat) == 'Edit fill pattern "Fill"…'
        got = edit_from_source(NAMED_FILL, 'Fill', feat, unit='mm')
        assert isinstance(got, PatternFillEdit)
        assert got.spacing == pytest.approx(20.0)
        assert got.feature == 'Pad'
        assert got.sketch == 'region'
        assert got.count == 9

    def test_prefill_matches_the_source(self):
        got = pattern_fill_edit_from_source(NAMED_FILL, 'Fill')
        assert isinstance(got, PatternFillEdit)
        assert got.spacing == pytest.approx(20.0)
        assert got.sketch == 'region'

    def test_a_positional_spacing_is_read(self):
        got = pattern_fill_edit_from_source(POSITIONAL_FILL, 'Fill')
        assert got.spacing == pytest.approx(20.0)

    def test_pattern_fill_edit_from_feature_reads_spacing(self):
        part = _run(NAMED_FILL)
        got = pattern_fill_edit_from_feature(part.get_feature('Fill'))
        assert got.spacing == pytest.approx(20.0)
        assert got.count == 9


class TestWriteFillSpacing:

    def test_changing_spacing_rewrites_only_that_kwarg_and_rebuilds(self):
        got = _fill(spacing=10.0)
        assert 'spacing=10.0 * mm' in got.text
        assert 'spacing=20.0 * mm' not in got.text
        assert 'part.pattern_fill(Pad, region' in got.text
        assert "name='Fill'" in got.text
        rebuilt = _run(got.text)
        assert rebuilt.get_feature('Fill').params['spacing_si'] == pytest.approx(
            0.010)

    def test_the_seed_sketch_and_count_stay_put(self):
        got = _fill(spacing=10.0)
        assert 'part.pattern_fill(Pad, region' in got.text
        assert 'count=' not in got.text.split('pattern_fill', 1)[1]

    def test_it_rewrites_a_positional_spacing(self):
        got = _fill(POSITIONAL_FILL, spacing=10.0)
        assert '10.0 * mm' in got.text
        assert '20.0 * mm' not in got.text


class TestFillRefusals:

    def test_no_call(self):
        got = apply_edit(
            'part = Part()\n', PatternFillEdit(name='Fill', spacing=10.0))
        assert isinstance(got, Refusal)
        assert 'No call' in str(got)

    def test_computed_spacing_is_refused(self):
        got = apply_edit(
            COMPUTED_FILL_SPACING,
            PatternFillEdit(name='Fill', spacing=10.0))
        assert isinstance(got, Refusal)
        assert 'computed' in str(got)
        assert 'PITCH' in str(got)

    def test_non_positive_spacing_is_the_kernel_refusal(self):
        source = NAMED_FILL
        got = apply_edit(
            source, PatternFillEdit(name='Fill', spacing=0.0))
        assert isinstance(got, Refusal)
        assert str(got).startswith(FILL_SPACING)
        assert source == NAMED_FILL


class TestFillUndo:

    def test_one_undo_restores_the_source_byte_identical(self):
        got = _fill(spacing=10.0)
        assert _undo_bytes(NAMED_FILL, got.text) == NAMED_FILL


# ── Offscreen dialogs ─────────────────────────────────────────────────────────


_QT_APP = None


def _require_qt():
    from ._qt import require_qt
    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication, QDialog
    global _QT_APP
    _QT_APP = QApplication.instance() or QApplication([])
    return QApplication, QDialog


def test_the_curve_form_opens_on_the_existing_count():
    _require_qt()
    from kenforma.ui.pattern_dialog import PatternCurveDialog
    dialog = PatternCurveDialog(
        None, count=4, align='none', feature='Pad', curve='guide',
        title='Edit Along')
    assert dialog.windowTitle() == 'Edit Along'
    assert dialog.count_value() == 4
    assert dialog.align_value() == 'none'
    assert dialog._feature.text() == 'Pad'
    assert dialog._curve.text() == 'guide'
    assert 'Equal' in dialog._spacing.text()
    dialog.close()


def test_changing_curve_count_is_what_write_back_will_see():
    _require_qt()
    from kenforma.ui.pattern_dialog import PatternCurveDialog
    dialog = PatternCurveDialog(None, count=4, title='Edit Along')
    dialog._count.setText('6')
    assert dialog.count_value() == 6
    dialog.close()


def test_curve_count_below_two_shows_the_kernel_refusal():
    _QApplication, QDialog = _require_qt()
    from kenforma.ui.pattern_dialog import PatternCurveDialog
    dialog = PatternCurveDialog(None, count=4, title='Edit Along')
    dialog._count.setText('1')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == COUNT_LT_2
    dialog.close()


def test_ask_pattern_curve_edit_keeps_the_feature_name(monkeypatch):
    _QApplication, QDialog = _require_qt()
    from kenforma.ui.pattern_dialog import (
        PatternCurveDialog, ask_pattern_curve_edit,
    )
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['count'] = self._count.text()
        seen['feature'] = self._feature.text()
        seen['curve'] = self._curve.text()
        seen['align'] = self.align_value()
        self._count.setText('6')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PatternCurveDialog, 'exec', fake_exec)
    got = ask_pattern_curve_edit(
        None,
        PatternCurveEdit(
            name='Along', count=4, align='none', feature='Pad',
            curve='guide'),
    )
    assert seen['title'] == 'Edit Along'
    assert seen['count'] == '4'
    assert seen['feature'] == 'Pad'
    assert seen['curve'] == 'guide'
    assert seen['align'] == 'none'
    assert got.name == 'Along'
    assert got.count == 6
    assert got.feature == 'Pad'
    assert got.curve == 'guide'


def test_the_sketch_form_shows_a_read_only_point_count():
    _require_qt()
    from kenforma.ui.pattern_dialog import PatternSketchDialog
    dialog = PatternSketchDialog(
        None, count=3, feature='Pad', sketch='spots', title='Edit AtPts')
    assert dialog.windowTitle() == 'Edit AtPts'
    assert dialog._count.text() == '3'
    assert dialog._feature.text() == 'Pad'
    assert dialog._sketch.text() == 'spots'
    dialog.close()


def test_ask_pattern_sketch_edit_keeps_the_feature_name(monkeypatch):
    _QApplication, QDialog = _require_qt()
    from kenforma.ui.pattern_dialog import (
        PatternSketchDialog, ask_pattern_sketch_edit,
    )
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['count'] = self._count.text()
        seen['feature'] = self._feature.text()
        seen['sketch'] = self._sketch.text()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PatternSketchDialog, 'exec', fake_exec)
    got = ask_pattern_sketch_edit(
        None,
        PatternSketchEdit(
            name='AtPts', count=3, feature='Pad', sketch='spots'),
    )
    assert seen['title'] == 'Edit AtPts'
    assert seen['count'] == '3'
    assert seen['feature'] == 'Pad'
    assert seen['sketch'] == 'spots'
    assert got.name == 'AtPts'
    assert got.count == 3
    assert got.sketch == 'spots'


def test_the_fill_form_opens_on_the_existing_spacing():
    _require_qt()
    from kenforma.ui.pattern_dialog import PatternFillDialog
    dialog = PatternFillDialog(
        None, unit='mm', spacing=20.0, feature='Pad', sketch='region',
        count=9, title='Edit Fill')
    assert dialog.windowTitle() == 'Edit Fill'
    assert dialog.spacing_magnitude() == pytest.approx(20.0)
    assert dialog._feature.text() == 'Pad'
    assert dialog._sketch.text() == 'region'
    assert dialog._count.text() == '9'
    dialog.close()


def test_changing_fill_spacing_is_what_write_back_will_see():
    _require_qt()
    from kenforma.ui.pattern_dialog import PatternFillDialog
    dialog = PatternFillDialog(
        None, unit='mm', spacing=20.0, title='Edit Fill')
    dialog._spacing.setText('10')
    assert dialog.spacing_magnitude() == pytest.approx(10.0)
    dialog.close()


def test_fill_non_positive_spacing_shows_the_kernel_refusal():
    _QApplication, QDialog = _require_qt()
    from kenforma.ui.pattern_dialog import PatternFillDialog
    dialog = PatternFillDialog(
        None, unit='mm', spacing=20.0, title='Edit Fill')
    dialog._spacing.setText('0')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == FILL_SPACING
    dialog.close()


def test_ask_pattern_fill_edit_keeps_the_feature_name(monkeypatch):
    _QApplication, QDialog = _require_qt()
    from kenforma.ui.pattern_dialog import (
        PatternFillDialog, ask_pattern_fill_edit,
    )
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['spacing'] = self._spacing.text()
        seen['feature'] = self._feature.text()
        seen['sketch'] = self._sketch.text()
        seen['count'] = self._count.text()
        self._spacing.setText('10')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PatternFillDialog, 'exec', fake_exec)
    got = ask_pattern_fill_edit(
        None,
        PatternFillEdit(
            name='Fill', spacing=20.0, feature='Pad', sketch='region',
            count=9),
        unit='mm',
    )
    assert seen['title'] == 'Edit Fill'
    assert seen['spacing'] == '20'
    assert seen['feature'] == 'Pad'
    assert seen['sketch'] == 'region'
    assert seen['count'] == '9'
    assert got.name == 'Fill'
    assert got.spacing == pytest.approx(10.0)
    assert got.feature == 'Pad'
    assert got.count == 9
