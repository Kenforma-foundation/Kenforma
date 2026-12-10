"""
tests/test_ui_l37_driven_pattern_unplaced_fields.py
===================================================
Driven-pattern dialog fields a kind does not lay out are hidden children
of the dialog (UI #4001 F-1 class).

``PatternDrivenOptionsDialog`` builds the curve, count, align, sketch,
points, spacing and spacing-unit fields for every kind but lays out only
the ones its kind uses. The rest stayed parentless hidden top-level
widgets for as long as the Python wrapper lived, so a closed dialog left
four or five top-levels behind. Display tier, no grab.

Behaviour mutant table:

=====  ===================================================  ======================================================
id     mutant                                               pin
=====  ===================================================  ======================================================
P1     drop the adopt loop                                  ``test_closed_dialog_leaves_no_field_top_levels``
P2     adopt loop without ``hide()``                        ``test_unplaced_fields_are_hidden_children``
P3     adopt every field (also the laid-out ones) + hide    ``test_kind_fields_stay_visible``
P4     drop ``_spacing_unit`` from the adopt tuple          ``test_closed_dialog_leaves_no_field_top_levels``
=====  ===================================================  ======================================================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.product_driven_patterns_dialog import (  # noqa: E402
    PatternDrivenOptionsDialog,
)

from ._ui_window import _flush_deferred_delete  # noqa: E402

_FIELDS = {
    '_curve': 'drivenPatternCurve',
    '_count': 'drivenPatternCount',
    '_align': 'drivenPatternAlign',
    '_sketch': 'drivenPatternSketch',
    '_points': 'drivenPatternPoints',
    '_spacing': 'drivenPatternSpacing',
    '_spacing_unit': 'drivenPatternSpacingUnit',
}
_LAID_OUT = {
    'pattern_curve': ('_curve', '_count', '_align'),
    'pattern_sketch': ('_sketch', '_points'),
    'pattern_fill': ('_sketch', '_spacing', '_spacing_unit'),
}
_KINDS = tuple(_LAID_OUT)


@pytest.fixture
def app():
    yield QApplication.instance() or QApplication([])


def _field_tops(app):
    names = set(_FIELDS.values())
    return sorted(
        w.objectName() for w in app.topLevelWidgets()
        if w.objectName() in names)


def _open(kind):
    dialog = PatternDrivenOptionsDialog(None, kind=kind)
    dialog.show()
    QApplication.processEvents()
    return dialog


def _close(dialog):
    dialog.close()
    dialog.deleteLater()
    _flush_deferred_delete()


@pytest.mark.parametrize('kind', _KINDS)
def test_closed_dialog_leaves_no_field_top_levels(app, kind):
    before = _field_tops(app)
    dialog = _open(kind)
    try:
        assert _field_tops(app) == before
    finally:
        _close(dialog)
    # The Python wrapper is still alive here; nothing may wait for GC.
    assert _field_tops(app) == before


@pytest.mark.parametrize('kind', _KINDS)
def test_unplaced_fields_are_hidden_children(app, kind):
    dialog = _open(kind)
    try:
        unplaced = [a for a in _FIELDS if a not in _LAID_OUT[kind]]
        assert len(unplaced) == 7 - len(_LAID_OUT[kind])
        for attr in unplaced:
            field = getattr(dialog, attr)
            assert field.parent() is dialog, attr
            assert field.isHidden(), attr
            assert not field.isVisible(), attr
    finally:
        _close(dialog)


@pytest.mark.parametrize('kind', _KINDS)
def test_kind_fields_stay_visible(app, kind):
    dialog = _open(kind)
    try:
        for attr in _LAID_OUT[kind]:
            field = getattr(dialog, attr)
            assert field.window() is dialog, attr
            assert field.isVisible(), attr
            assert field.height() > 0, attr
    finally:
        _close(dialog)
