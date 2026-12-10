"""l39_439: test-only pins for the #4442 and #4441 QA2 follow-ups.

#4442 FU-1 (MED): the trimmed spin must strip zeros after the decimal
point only. A trim that also strips integer zeros (``50`` -> ``5``, a
5000 µm seed -> ``5``) passed the official file. Pins: whole values
10 / 50 / 5000 at 0, 4 and 7 decimals, and a 5 mm seed in a
micrometre file shown as ``5000`` in Fillet, Chamfer, Offset and Text.

#4441 FU-3 (LOW): the Equal-radii warning in a metric file was probed
end to end but not pinned. Pins: the warning names both radii in the
file's own unit for a bare ``meter`` file, a ``meter as m`` file, a
millimetre file and a micrometre file.

(#4442 FU-2, the self-comparing ``repr(read(dialog))`` assert in
``test_ui_l39_spin_trailing_zeros.py``, is fixed in that file.)
"""
from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                       # noqa: E402

from kenforma.ui._trimmed_spin import TrimmedDoubleSpinBox     # noqa: E402
from kenforma.ui.sketch_constraint import KIND_EQUAL           # noqa: E402
from kenforma.ui.sketch_corner_dialog import SketchCornerDialog  # noqa: E402
from kenforma.ui.sketch_offset_dialog import OffsetEntitiesDialog  # noqa: E402
from kenforma.ui.sketch_text_dialog import SketchTextDialog    # noqa: E402
from tests.test_ui_sketch_constraint import _apply, _circles_of  # noqa: E402

_APP = QApplication.instance() or QApplication([])


@pytest.mark.parametrize('decimals', [0, 4, 7])
@pytest.mark.parametrize('value,shown', [
    (10.0, '10'), (50.0, '50'), (5000.0, '5000'), (100.0, '100'),
])
def test_whole_values_keep_their_integer_zeros(decimals, value, shown):
    spin = TrimmedDoubleSpinBox()
    try:
        spin.setLocale(spin.locale().c())
        spin.setDecimals(decimals)
        spin.setRange(0.0, 1e6)
        spin.setValue(value)
        assert spin.text() == shown
        assert spin.value() == value
    finally:
        spin.deleteLater()


def test_decimal_zeros_still_trim():
    spin = TrimmedDoubleSpinBox()
    try:
        spin.setLocale(spin.locale().c())
        spin.setDecimals(7)
        spin.setRange(0.0, 1e6)
        spin.setValue(50.05)
        assert spin.text() == '50.05'
        spin.setValue(0.0)
        assert spin.text() == '0'
    finally:
        spin.deleteLater()


DIALOGS = [
    ('fillet', lambda: SketchCornerDialog(
        kind='fillet', distance_m=0.005, unit='um'), '_distance'),
    ('chamfer2', lambda: SketchCornerDialog(
        kind='chamfer', distance_m=0.005, unit='um', distance2_m=0.005),
     '_second'),
    ('offset', lambda: OffsetEntitiesDialog(
        distance_m=0.005, side='left', unit='um'), '_distance'),
    ('text', lambda: SketchTextDialog(
        text='A', height_m=0.005, unit='um'), '_height'),
]


@pytest.mark.parametrize('name,make,attr', DIALOGS,
                         ids=[row[0] for row in DIALOGS])
def test_millimetre_seed_in_a_micrometre_file_shows_5000(name, make, attr):
    dialog = make()
    try:
        assert getattr(dialog, attr).text() == '5000'
    finally:
        dialog.deleteLater()


def _radii_source(header, unit, big, small):
    return f'''\
{header}
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * {unit}, 0.0 * {unit}, name='O')
    P = sk.point({4 * big!r} * {unit}, 0.0 * {unit}, name='P')
    C1 = sk.circle(O, {big!r} * {unit})
    C2 = sk.circle(P, {small!r} * {unit})
    sk.constrain(
        sk.radius(C1) == {big!r} * {unit},
        sk.radius(C2) == {small!r} * {unit},
    )
    return sk
'''


@pytest.mark.parametrize('header,unit,big,small,label', [
    ('from kenforma.units import meter', 'meter', 0.025, 0.0125,
     'R 0.025 m vs R 0.0125 m'),
    ('from kenforma.units import meter as m', 'm', 0.025, 0.0125,
     'R 0.025 m vs R 0.0125 m'),
    ('from kenforma.units import mm', 'mm', 25.0, 12.5,
     'R 25 mm vs R 12.5 mm'),
    ('from kenforma.units import um', 'um', 25.0, 12.5,
     'R 25 \u00b5m vs R 12.5 \u00b5m'),
], ids=['meter', 'meter-as-m', 'mm', 'um'])
def test_equal_radii_warning_names_the_file_unit(header, unit, big, small,
                                                 label):
    source = _radii_source(header, unit, big, small)
    circles = _circles_of(source)
    assert len(circles) == 2
    got = _apply(source, KIND_EQUAL, circles)
    assert 'sk.constrain(sk.equal(C1, C2))' in got.text
    assert got.summary.endswith(
        f'Warning: radii differ ({label}). The solve may not converge; '
        'delete the radius dimension on C2 (or C1).'), got.summary
