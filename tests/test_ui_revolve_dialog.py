"""Edit-revolve Direction 2 and Thin feature.

Pure rewrite / rebuild tests, plus offscreen Qt for the form.
A volume check under ``-m occ`` compares the thin solid to the full
revolve.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.part import REVOLVE_THIN_COLLAPSES_PROFILE
from kenforma.runner import KenformaRunner
from kenforma.ui.feature_edit import (
    REVOLVE_ANGLE2_NOT_POSITIVE,
    REVOLVE_SWEEP_TOO_LARGE,
    REVOLVE_THIN_NOT_POSITIVE,
    RevolveEdit,
    apply_edit,
    revolve_edit_from_feature,
    revolve_edit_from_source,
    revolve_edit_refusal,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


RING = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='revolve_parity',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
z1 = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane, name='sk_ring')
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, z1), (r0, z1)],
        name='ring',
    )
    return sk

part.revolve(profile, axis=part.axis.Z, angle=90 * degree, name='Body')
'''


def _edit(**kwargs):
    fields = dict(
        name='Body',
        angle=90.0,
        call_kind='revolve',
        angle_unit='degree',
        thin_unit='mm',
    )
    fields.update(kwargs)
    return RevolveEdit(**fields)


def _apply(source=RING, **kwargs):
    got = apply_edit(source, _edit(**kwargs))
    assert isinstance(got, SourceEdit), got
    return got


def test_refusal_strings_are_pinned():
    assert REVOLVE_SWEEP_TOO_LARGE == (
        'Direction 1 and Direction 2 together cannot exceed 360°.')
    assert REVOLVE_THIN_NOT_POSITIVE == (
        'Thin feature needs a thickness greater than 0.')
    assert REVOLVE_ANGLE2_NOT_POSITIVE == (
        'Direction 2 needs an angle greater than 0.')


def test_no_kwargs_edited_to_direction2_and_thin_writes_quantities():
    got = _apply(angle2=90.0, thin=2.0)
    assert 'angle2=90.0 * degree, thin=2.0 * mm' in got.text
    assert "name='Body'" in got.text
    result = KenformaRunner().run_source(got.text)
    assert result.success, result.errors or result.exception
    node = result.part.get_feature('Body')
    assert node.params['angle2_deg'] == pytest.approx(90.0)
    assert node.params['thin_si'] == pytest.approx(0.002)


def test_unchecking_both_is_byte_identical_to_the_original():
    original = RING
    added = _apply(angle2=90.0, thin=2.0)
    assert added.text != original
    cleared = _apply(added.text, angle2=None, thin=None)
    assert cleared.text == original


def test_270_plus_120_is_refused():
    got = apply_edit(RING, _edit(angle=270.0, angle2=120.0))
    assert isinstance(got, Refusal)
    assert str(got) == REVOLVE_SWEEP_TOO_LARGE
    assert revolve_edit_refusal(_edit(angle=270.0, angle2=120.0)) == (
        REVOLVE_SWEEP_TOO_LARGE)


def test_thin_zero_is_refused():
    got = apply_edit(RING, _edit(thin=0.0))
    assert isinstance(got, Refusal)
    assert str(got) == REVOLVE_THIN_NOT_POSITIVE
    assert revolve_edit_refusal(_edit(thin=0.0)) == REVOLVE_THIN_NOT_POSITIVE


def test_prefill_reads_existing_kwargs():
    source = RING.replace(
        "name='Body')",
        "name='Body', angle2=90 * degree, thin=2 * mm)")
    got = revolve_edit_from_source(source, 'Body')
    assert isinstance(got, RevolveEdit)
    assert got.angle == pytest.approx(90.0)
    assert got.angle2 == pytest.approx(90.0)
    assert got.thin == pytest.approx(2.0)
    assert got.thin_unit == 'mm'


def test_prefill_from_feature_stamps():
    feature = SimpleNamespace(
        name='Body', kind='revolve',
        params=dict(
            angle_deg=90.0, angle2_deg=30.0, thin_si=0.002,
            sketch='profile', axis='Z',
        ),
    )
    got = revolve_edit_from_feature(feature, length_unit='mm')
    assert got.angle == pytest.approx(90.0)
    assert got.angle2 == pytest.approx(30.0)
    assert got.thin == pytest.approx(2.0)
    assert got.thin_unit == 'mm'
    assert got.axis == 'part.axis.Z'


def test_one_undo_restores_the_source():
    from kenforma.ui.hole_emit import replacement_span
    from kenforma.ui.source_undo import SourceUndoStack

    original = RING
    added = _apply(angle2=90.0, thin=2.0)
    span = replacement_span(original, added.text)
    assert span is not None
    stack = SourceUndoStack()
    stack.as_feature().push(added.summary, original, added.text)
    taken = stack.undo()
    assert taken is not None
    assert taken.before == original
    start, end, expected, replacement = span
    restored = added.text[:start] + expected + added.text[start + len(replacement):]
    assert restored == original


def test_kernel_errors_are_unchanged_on_rebuild():
    got = _apply(thin=5.0)
    result = KenformaRunner().run_source(got.text)
    assert result.success is False
    blob = '\n'.join(result.errors or []) + (result.exception or '')
    assert REVOLVE_THIN_COLLAPSES_PROFILE in blob


def _occ_volume_mm3(part):
    from kenforma.export.step import FeatureEvaluator
    evaluator = FeatureEvaluator(part)
    _compound, shapes = evaluator.evaluate()
    assert shapes, f'{part.name} built no solid'
    return FeatureEvaluator._solid_volume(shapes[0])


@pytest.mark.occ
def test_thin_volume_is_less_than_the_full_volume():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for revolve STEP volume')
    full = KenformaRunner().run_source(RING)
    assert full.success and full.part is not None, full.errors or full.exception
    thin_src = _apply(thin=2.0)
    thin = KenformaRunner().run_source(thin_src.text)
    assert thin.success and thin.part is not None, thin.errors or thin.exception
    assert _occ_volume_mm3(thin.part) < _occ_volume_mm3(full.part)


def _require_qt_dialog():
    from ._qt import require_qt
    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication, QDialog
    from kenforma.ui.revolve_dialog import RevolveDialog, ask_revolve_edit
    app = QApplication.instance() or QApplication([])
    return app, QDialog, RevolveDialog, ask_revolve_edit


def test_dialog_prefills_direction2_and_thin():
    _app, _QDialog, RevolveDialog, _ask = _require_qt_dialog()
    dialog = RevolveDialog(
        None, unit='degree', angle=90.0, angle2=90.0, thin=2.0,
        thin_unit='mm', sketch='profile', axis='part.axis.Z',
        title='Edit Body')
    assert dialog.direction2_on() is True
    assert dialog.thin_on() is True
    assert dialog.angle2_magnitude() == pytest.approx(90.0)
    assert dialog.thin_magnitude() == pytest.approx(2.0)
    assert dialog._dir2.text() == 'Direction 2'
    assert dialog._thin_box.text() == 'Thin feature'
    dialog.close()


def test_dialog_normaliser_refuses_underscore_and_superscript():
    _app, QDialog, RevolveDialog, _ask = _require_qt_dialog()
    dialog = RevolveDialog(
        None, unit='degree', angle=90.0, title='Edit Body')
    dialog._angle.setText('1_0')
    assert dialog.angle_magnitude() is None
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == 'Revolve needs an angle in degree.'
    dialog._angle.setText('10²')
    assert dialog.angle_magnitude() is None
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == 'Revolve needs an angle in degree.'
    dialog._angle.setText('٢٫٥')
    assert dialog.angle_magnitude() == 2.5

    dialog._angle.setText('90')
    dialog._dir2.setChecked(True)
    dialog._angle2.setText('1_0')
    assert dialog.angle2_magnitude() is None
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == 'Direction 2 needs an angle greater than 0.'
    dialog._angle2.setText('10²')
    assert dialog.angle2_magnitude() is None
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == 'Direction 2 needs an angle greater than 0.'
    dialog._angle2.setText('٢٫٥')
    assert dialog.angle2_magnitude() == 2.5

    dialog._dir2.setChecked(False)
    dialog._thin_box.setChecked(True)
    dialog._thin.setText('1_0')
    assert dialog.thin_magnitude() is None
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == 'Thin feature needs a thickness greater than 0.'
    dialog._thin.setText('10²')
    assert dialog.thin_magnitude() is None
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == 'Thin feature needs a thickness greater than 0.'
    dialog._thin.setText('٢٫٥')
    assert dialog.thin_magnitude() == 2.5
    dialog.close()


def test_dialog_refuses_270_plus_120():
    _app, QDialog, RevolveDialog, _ask = _require_qt_dialog()
    dialog = RevolveDialog(
        None, unit='degree', angle=270.0, angle2=120.0, title='Edit Body')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == REVOLVE_SWEEP_TOO_LARGE
    dialog.close()


def test_dialog_refuses_thin_zero():
    _app, QDialog, RevolveDialog, _ask = _require_qt_dialog()
    dialog = RevolveDialog(
        None, unit='degree', angle=90.0, thin=0.0, title='Edit Body')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == REVOLVE_THIN_NOT_POSITIVE
    dialog.close()


def test_dialog_refuses_non_positive_angle2_when_checked():
    _app, QDialog, RevolveDialog, _ask = _require_qt_dialog()
    dialog = RevolveDialog(
        None, unit='degree', angle=90.0, title='Edit Body')
    dialog._dir2.setChecked(True)
    dialog._angle2.setText('0')
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == REVOLVE_ANGLE2_NOT_POSITIVE
    dialog.close()


def test_ask_revolve_edit_writes_direction2_and_thin(monkeypatch):
    _app, QDialog, RevolveDialog, ask_revolve_edit = _require_qt_dialog()

    def fake_exec(self):
        self._dir2.setChecked(True)
        self._angle2.setText('90')
        self._thin_box.setChecked(True)
        self._thin.setText('2')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(RevolveDialog, 'exec', fake_exec)
    got = ask_revolve_edit(
        None,
        _edit(sketch='profile', axis='part.axis.Z'),
        unit='degree',
    )
    assert got.angle2 == pytest.approx(90.0)
    assert got.thin == pytest.approx(2.0)
    assert got.thin_unit == 'mm'


def test_one_editor_undo_restores_the_source():
    from ._qt import require_editor_qt
    require_editor_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.editor import KenformaEditor, source_undo_step
    from kenforma.ui.hole_emit import replacement_span
    from kenforma.ui.source_undo import SourceUndoStack

    app = QApplication.instance() or QApplication([])
    assert app is not None
    editor = KenformaEditor()
    original = RING
    editor.setText(original)
    added = _apply(angle2=90.0, thin=2.0)
    span = replacement_span(original, added.text)
    stack = SourceUndoStack()
    assert editor.replace_spans(
        [span], label=added.summary, source_undo=stack.as_feature(),
    ) is None
    assert editor.text() == added.text
    assert source_undo_step(editor, stack) is True
    assert editor.text() == original
