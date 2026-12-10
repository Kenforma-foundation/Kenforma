"""Lead S2. Tab ownership and the value-box anchor, without a display.

The key-delivery tests live in
``tests/test_ui_sketch_smart_dimension_display.py``. These pin the
decision the event path and ``focusNextPrevChild`` both read, and the
24 px DOF-chip plate the value box must miss.
"""

from __future__ import annotations

import pytest

pytest.importorskip('PyQt6')

from kenforma.ui.sketch_dimension_paint import (  # noqa: E402
    DOF_CHIP_HIT_HEIGHT_PX,
    DOF_CHIP_HIT_WIDTH_PX,
    dof_chip_hit_rect,
    place_value_box,
)
from kenforma.ui.viewport_keys import dof_tab_allowed  # noqa: E402


class _Pane:
    def __init__(self):
        self.smart_dimension = False
        self._dof_tab_cycling = False
        self._gl_widget = _Gl()


class _Gl:
    pass


def test_chip_hit_width_covers_unknown_wording():
    """Hit plate is at least the 8 pt width of the longest chip string."""
    pytest.importorskip('PyQt6.QtGui')
    pytest.importorskip('PyQt6.QtWidgets')
    from PyQt6.QtGui import QFont, QFontMetricsF
    from PyQt6.QtWidgets import QApplication

    # QFontMetricsF needs an application; a bare QFont aborts the worker.
    _app = QApplication.instance() or QApplication([])

    font = QFont()
    font.setPointSize(8)
    text = '12 DOF left · 12 unknown'
    rendered = QFontMetricsF(font).horizontalAdvance(text)
    _x, _y, width, _height = dof_chip_hit_rect()
    assert width == DOF_CHIP_HIT_WIDTH_PX
    assert width >= rendered


def test_value_box_anchor_leaves_the_dof_chip_plate():
    """A placement click on the chip moves the box below that plate."""
    _x, _y, width, height = dof_chip_hit_rect()
    assert height == DOF_CHIP_HIT_HEIGHT_PX == 24
    assert width >= 24
    left, top, field = place_value_box(
        (12, 8), prefix_width=0, field_width=160, field_height=24,
        view_width=800, view_height=600)
    assert top >= height
    assert field == left
    assert top + 24 <= 600
    # A click out in the sketch is unchanged.
    left, top, field = place_value_box(
        (220, 160), prefix_width=0, field_width=160, field_height=24,
        view_width=800, view_height=600)
    assert (left, top, field) == (220, 160, 220)


def test_dof_tab_needs_an_armed_cycle_and_the_pane():
    """Under-constrained is not enough. A tool and a child editor are not."""
    pane = _Pane()
    gl = pane._gl_widget
    child = object()
    assert dof_tab_allowed(pane, gl) is False
    pane._dof_tab_cycling = True
    assert dof_tab_allowed(pane, gl) is True
    assert dof_tab_allowed(pane, pane) is True
    assert dof_tab_allowed(pane, child) is False
    pane.smart_dimension = True
    assert dof_tab_allowed(pane, gl) is False
    pane.smart_dimension = False
    assert dof_tab_allowed(None, gl) is False
    assert dof_tab_allowed(pane, None) is False
