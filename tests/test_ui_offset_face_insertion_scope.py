"""
tests/test_ui_offset_face_insertion_scope.py
===========================================
Offset Face unit-rebind guard looks only before the insertion point.

Emitter-level ``apply_placement`` plus the dialog Apply path that
used to whole-file-refuse a rebind after the insertion point.
"""

from __future__ import annotations

import inspect
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.ui._source_rewrite import (  # noqa: E402
    UNEXPORTED_UNIT, UNEXPORTED_UNIT_FIX,
)
from kenforma.ui.offset_face_dialog import (  # noqa: E402
    OffsetFaceDialog, ask_offset_face_place,
)
from kenforma.ui.offset_face_emit import (  # noqa: E402
    LATE_UNIT_IMPORT, LATE_UNIT_IMPORT_FIX, apply_placement, call_text,
    insertion_unit_conflict,
)
from kenforma.ui.offset_face_place import OffsetFacePlacement  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402


OFFSET_CALL = "part.offset_face('Box.top', 2.5 * mm)"
OFFSET_CALL_U_MM = "part.offset_face('Box.top', 2.5 * u.mm)"
PLACEMENT = OffsetFacePlacement(face='Box.top', distance=2.5)
LATE_MM_REASON = (
    "'mm' is imported only after the line where Offset Face inserts its call. "
    'Move the import above that line, or above all `part.` lines.'
)
REBIND_BEFORE_REASON = (
    "Unit name 'mm' is rebound before the insertion point "
    '(line 3: mm = 3). Leave imported units bound to themselves. '
    'A rebound such as `inch = 3` or `L=2*L` cannot be written.'
)

HOST = '''\
from kenforma.units import mm
from kenforma.part import Part
part = Part('p')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''
HOST_REBIND_AFTER = HOST + 'mm = 3\n'
HOST_REBIND_BEFORE = '''\
from kenforma.units import mm
from kenforma.part import Part
mm = 3
part = Part('p')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''
HOST_REBIND_BETWEEN = '''\
from kenforma.units import mm
from kenforma.part import Part
part = Part('p')
mm = 3
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''
HOST_REBIND_ON_LAST = '''\
from kenforma.units import mm
from kenforma.part import Part
part = Part('p')
Box = part.extrude(profile, depth=10.0 * mm, name='Box'); mm = 3
'''
LATE_MM_IMPORT = '''\
from kenforma.part import Part
part = Part('p')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
from kenforma.units import mm
'''
U_MM_PART = '''\
import kenforma.units as u
from kenforma.part import Part
part = Part('p')
Box = part.extrude(profile, depth=10.0 * u.mm, name='Box')
'''
NO_UNITS_IMPORT = '''\
from kenforma.part import Part
part = Part('p')
Box = part.extrude(profile, depth=10.0, name='Box')
'''
NO_UNITS_EMITTED = '''\
from kenforma.part import Part

from kenforma.units import mm
part = Part('p')
Box = part.extrude(profile, depth=10.0, name='Box')

part.offset_face('Box.top', 2.5 * mm)
'''


def _rebind_reason(source: str, snippet: str = 'mm = 3') -> str:
    n = next(
        i for i, line in enumerate(source.splitlines(), 1)
        if snippet in line)
    return (
        "Unit name 'mm' is rebound before the insertion point "
        f'(line {n}: {snippet}). Leave imported units bound to themselves. '
        'A rebound such as `inch = 3` or `L=2*L` cannot be written.'
    )


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _click_ok(dialog):
    box = dialog._buttons
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    assert ok is not None
    assert ok.isEnabled()
    ok.click()


def test_call_shape_is_the_main_offset_face_literal():
    assert call_text('part', PLACEMENT, 'mm') == OFFSET_CALL


def test_rebind_after_the_insertion_point_is_written():
    got = apply_placement(HOST_REBIND_AFTER, PLACEMENT)
    assert isinstance(got, SourceEdit), got
    assert OFFSET_CALL in got.text
    assert got.text.splitlines()[-1] == 'mm = 3'
    assert HOST_REBIND_AFTER.splitlines()[-1] == 'mm = 3'
    assert got.text.count('mm = 3') == 1
    assert got.summary == 'Placed offset face 2.5 mm on Box.top'


def test_rebind_before_part_is_refused_with_the_literal():
    before = HOST_REBIND_BEFORE
    expected = REBIND_BEFORE_REASON
    assert expected == _rebind_reason(before)
    got = apply_placement(before, PLACEMENT)
    assert isinstance(got, Refusal), got
    assert str(got) == expected
    assert before == HOST_REBIND_BEFORE
    assert OFFSET_CALL not in before


def test_rebind_on_the_line_after_last_part_call_is_accepted():
    orig = HOST_REBIND_AFTER.splitlines()
    assert orig[-2].startswith('Box = part.extrude')
    assert orig[-1] == 'mm = 3'
    got = apply_placement(HOST_REBIND_AFTER, PLACEMENT)
    assert isinstance(got, SourceEdit), got
    assert OFFSET_CALL in got.text
    assert got.text.splitlines()[-1] == 'mm = 3'
    call_at = got.text.splitlines().index(OFFSET_CALL)
    rebind_at = got.text.splitlines().index('mm = 3')
    assert rebind_at == call_at + 1


def test_rebind_between_part_lines_is_refused_with_the_literal():
    before = HOST_REBIND_BETWEEN
    expected = (
        "Unit name 'mm' is rebound before the insertion point "
        '(line 4: mm = 3). Leave imported units bound to themselves. '
        'A rebound such as `inch = 3` or `L=2*L` cannot be written.'
    )
    assert expected == _rebind_reason(before)
    got = apply_placement(before, PLACEMENT)
    assert isinstance(got, Refusal), got
    assert str(got) == expected
    assert before == HOST_REBIND_BETWEEN
    assert OFFSET_CALL not in before


def test_rebind_on_the_last_part_line_is_refused():
    before = HOST_REBIND_ON_LAST
    snippet = (
        "Box = part.extrude(profile, depth=10.0 * mm, name='Box'); mm = 3"
    )
    expected = _rebind_reason(before, snippet)
    got = apply_placement(before, PLACEMENT)
    assert isinstance(got, Refusal), got
    assert str(got) == expected
    assert before == HOST_REBIND_ON_LAST
    assert OFFSET_CALL not in before


def test_spelling_bound_only_after_insert_uses_late_import_copy():
    """Late ``mm`` import is in the file, but not at the insertion point.

    ``_ensure_length_unit`` sees that import in the whole tree and does
    not splice a second ``from kenforma.units import mm`` above the
    part. Writing ``2.5 * mm`` before the import would NameError, so
    this refuses with LATE_UNIT_IMPORT rather than UNEXPORTED_UNIT.
    """
    before = LATE_MM_IMPORT
    got = apply_placement(before, PLACEMENT)
    assert isinstance(got, Refusal), got
    assert str(got) == LATE_MM_REASON
    assert str(got) == (
        f'{LATE_UNIT_IMPORT.format(name="mm")} {LATE_UNIT_IMPORT_FIX}')
    assert LATE_MM_REASON != (
        f"{UNEXPORTED_UNIT.format(name='mm')} {UNEXPORTED_UNIT_FIX}")
    assert before == LATE_MM_IMPORT
    assert OFFSET_CALL not in before
    assert "from kenforma.units import mm" in before


def test_u_mm_module_alias_is_written():
    got = apply_placement(U_MM_PART, PLACEMENT)
    assert isinstance(got, SourceEdit), got
    assert OFFSET_CALL_U_MM in got.text
    assert got.summary == 'Placed offset face 2.5 u.mm on Box.top'
    assert got.text.endswith(
        "part.offset_face('Box.top', 2.5 * u.mm)\n")


def test_file_with_no_units_import_auto_imports_mm():
    got = apply_placement(NO_UNITS_IMPORT, PLACEMENT)
    assert isinstance(got, SourceEdit), got
    assert got.text == NO_UNITS_EMITTED
    assert OFFSET_CALL in got.text
    assert 'from kenforma.units import mm' in got.text


def test_dialog_apply_places_rebind_after_insertion(qapp, monkeypatch):
    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._distance.setText('2.5')
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_exec)
    placed = ask_offset_face_place(
        None, 'Box.top', unit='mm', source=HOST_REBIND_AFTER)
    dialog = captured['dialog']
    try:
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert placed is not None
        assert placed.face == 'Box.top'
        assert placed.distance == pytest.approx(2.5)
        assert not dialog._distance_reason.isVisible()
        got = apply_placement(HOST_REBIND_AFTER, placed)
        assert isinstance(got, SourceEdit), got
        assert OFFSET_CALL in got.text
        assert got.text.splitlines()[-1] == 'mm = 3'
        assert HOST_REBIND_AFTER.splitlines()[-1] == 'mm = 3'
    finally:
        dialog.close()


def test_dialog_apply_refuses_rebind_before_insertion(qapp):
    dialog = OffsetFaceDialog(
        None, unit='mm', face='Box.top', source=HOST_REBIND_BEFORE)
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('2.5')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._distance_reason.isVisible()
        assert dialog._distance_reason.text() == REBIND_BEFORE_REASON
        assert dialog.distance_magnitude() is None
        assert HOST_REBIND_BEFORE == (
            'from kenforma.units import mm\n'
            'from kenforma.part import Part\n'
            'mm = 3\n'
            "part = Part('p')\n"
            "Box = part.extrude(profile, depth=10.0 * mm, name='Box')\n"
        )
        assert OFFSET_CALL not in HOST_REBIND_BEFORE
    finally:
        dialog.close()


def test_dialog_binding_refusal_uses_insertion_unit_conflict():
    src = inspect.getsource(OffsetFaceDialog._binding_refusal)
    assert 'insertion_unit_conflict(self._source)' in src
    assert 'first_unit_conflict(self._source, identity_only=False)' not in src
    helper = inspect.getsource(insertion_unit_conflict)
    assert (
        'first_unit_conflict(original_source, tree=original_tree, '
        'before_line=after_original + 1, identity_only=False)'
    ) in helper
