"""Regression tests for Issue #217: 3D mate_distance overlays respect assembly UnitSystem."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.ui.mate_overlay import distance_marks, format_gap, length_unit_name
from kenforma.units import UnitSystem, degree, inch, mm


def _fake_mate(name: str, offset_mm: float):
    gap_m = offset_mm / 1000.0
    a = SimpleNamespace(
        name='+Z',
        point_world=(0.0, 0.0, 0.0),
        instance=SimpleNamespace(name='plate'),
    )
    b = SimpleNamespace(
        name='-Z',
        point_world=(0.0, 0.0, gap_m),
        instance=SimpleNamespace(name='block'),
    )
    return SimpleNamespace(
        kind=SimpleNamespace(name='OFFSET'),
        name=name,
        offset_si=gap_m,
        entity_a=a,
        entity_b=b,
    )


def test_real_assembly_unit_system_detected_for_inch_mm_cm_m() -> None:
    asm_in = Assembly(name='in_asm', units=UnitSystem('inch', 'degree'))
    asm_in2 = Assembly(name='in_asm2', units=UnitSystem(length=inch, angle=degree))
    asm_mm = Assembly(name='mm_asm', units=UnitSystem('mm', 'degree'))
    asm_cm = Assembly(name='cm_asm', units=UnitSystem('cm', 'degree'))
    asm_m = Assembly(name='m_asm', units=UnitSystem('m', 'degree'))
    asm_default = Assembly(name='default_asm')

    assert length_unit_name(asm_in) == 'inch'
    assert length_unit_name(asm_in2) == 'inch'
    assert length_unit_name(asm_mm) == 'mm'
    assert length_unit_name(asm_cm) == 'cm'
    assert length_unit_name(asm_m) == 'm'
    assert length_unit_name(asm_default) == 'mm'
    assert length_unit_name(None) == 'mm'
    assert length_unit_name(UnitSystem('inch', 'degree')) == 'inch'


def test_format_gap_supports_inch_mm_cm_m() -> None:
    assert format_gap(-7.62, 'inch') == '-0.3 in'
    assert format_gap(-0.9525, 'inch') == '-0.0375 in'
    assert format_gap(-1.3335, 'inch') == '-0.0525 in'
    assert format_gap(6.35, 'mm') == '6.35 mm'
    assert format_gap(25.0, 'cm') == '2.5 cm'
    assert format_gap(-150.0, 'cm') == '-15.0 cm'
    assert format_gap(250.0, 'm') == '0.25 m'
    assert format_gap(0.0, 'm') == '0.0 m'


def test_distance_marks_uses_real_assembly_inch_and_metric_units() -> None:
    asm_in = Assembly(name='inch_chassis', units=UnitSystem('inch', 'degree'))
    asm_in._mates = [
        _fake_mate('gap_a', -7.62),
        _fake_mate('gap_b', -0.9525),
        _fake_mate('gap_c', -1.3335),
    ]
    marks_in = distance_marks(asm_in, selected_name='gap_a')
    assert [m.label for m in marks_in] == ['-0.3 in', '-0.0375 in', '-0.0525 in']
    assert [m.selected for m in marks_in] == [True, False, False]

    asm_mm = Assembly(name='mm_chassis', units=UnitSystem(length=mm, angle=degree))
    asm_mm._mates = [_fake_mate('gap_a', -7.62)]
    marks_mm = distance_marks(asm_mm)
    assert [m.label for m in marks_mm] == ['-7.62 mm']

    asm_cm = Assembly(name='cm_chassis', units=UnitSystem('cm', 'degree'))
    asm_cm._mates = [_fake_mate('gap_a', 25.0)]
    assert [m.label for m in distance_marks(asm_cm)] == ['2.5 cm']

    asm_m = Assembly(name='m_chassis', units=UnitSystem('m', 'degree'))
    asm_m._mates = [_fake_mate('gap_a', 500.0)]
    assert [m.label for m in distance_marks(asm_m)] == ['0.5 m']


def test_sketch_overlay_renders_inch_mate_labels_with_default_hidden_preserved() -> None:
    pytest.importorskip('PyQt6')
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.sketch_overlay import SketchOverlay

    class _Painter:
        def __init__(self) -> None:
            self.texts: list[str] = []

        def setFont(self, _font) -> None: ...
        def setPen(self, _pen) -> None: ...
        def drawLine(self, *_args) -> None: ...

        def drawText(self, _x, _y, text) -> None:
            self.texts.append(str(text))

    app = QApplication.instance() or QApplication([])
    assert app is not None

    asm_in = Assembly(name='inch_overlay', units=UnitSystem('inch', 'degree'))
    asm_in._mates = [
        _fake_mate('gap_a', -7.62),
        _fake_mate('gap_b', -0.9525),
    ]
    marks = distance_marks(asm_in, selected_name='gap_a')

    overlay = SketchOverlay()
    try:
        assert overlay._mate_distance_visible is False
        overlay.set_mate_distance_marks(marks)
        mvp = np.eye(4, dtype=np.float64)

        # Default hidden (#202): only the selected inch mark draws
        p_default = _Painter()
        overlay._draw_mate_distances(p_default, mvp, 400, 300)
        assert p_default.texts == ['-0.3 in']

        # Toggled on: all inch marks draw (never mm)
        overlay.set_mate_distance_visible(True)
        p_all = _Painter()
        overlay._draw_mate_distances(p_all, mvp, 400, 300)
        assert p_all.texts == ['-0.3 in', '-0.0375 in']
    finally:
        overlay.deleteLater()
