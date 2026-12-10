"""
tests/test_ui_l39_pmi_suspended_tip.py
======================================
View > PMI names a suspended tolerance on its row.

``Part.suspended_tolerances`` is public: suppressing the feature that
creates a toleranced face keeps the declaration and records a
``Suspension`` whose ``message()`` the suppress warning and the
release refusal already use. Until now the PMI dock listed that row
exactly like a live one. The Face-column tooltip now adds that same
sentence after the snippet; live rows keep the snippet alone; the
note goes away on unsuppress and on clear().

Offscreen Qt (``QT_QPA_PLATFORM=offscreen``). No ``display`` marker:
hardware quick's pure-Python tier collects this file.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.color import ColorRegistry                     # noqa: E402
from kenforma.drawing.annotation.gdt import (               # noqa: E402
    Characteristic,
    ToleranceZone,
)
from kenforma.geometry._suspension import (                  # noqa: E402
    SuspendedAnnotationWarning,
)
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.pmi import COLUMNS, COVERAGE_PART, PmiRow, of_snippet  # noqa: E402
from kenforma.ui.pmi_panel import (                          # noqa: E402
    PmiPanel,
    suspended_tolerance_notes,
    tooltip_html,
)
from kenforma.units import UnitSystem, mm                    # noqa: E402


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = PmiPanel()
    yield p
    p.deleteLater()
    QApplication.sendPostedEvents(None, 0)


def _plate(feature='Boss1'):
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        a = sk.point(0.0 * mm, 0.0 * mm)
        b = sk.point(40.0 * mm, 0.0 * mm)
        c = sk.point(40.0 * mm, 40.0 * mm)
        d = sk.point(0.0 * mm, 40.0 * mm)
        l1, l2 = sk.line(a, b), sk.line(b, c)
        l3, l4 = sk.line(c, d), sk.line(d, a)
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1), sk.horizontal(l3),
            sk.vertical(l2), sk.vertical(l4),
            sk.length(l1) == 40.0 * mm,
            sk.length(l2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name=feature)
    part.named_face(f'{feature}.bottom').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))
    return part


def _tips(panel):
    tree = panel._tree
    face = COLUMNS.index('face')
    return {
        tree.topLevelItem(i).text(face): tree.topLevelItem(i).toolTip(0)
        for i in range(tree.topLevelItemCount())
    }


def _row_tips(panel):
    tree = panel._tree
    face = COLUMNS.index('face')
    characteristic = COLUMNS.index('characteristic')
    return {
        (tree.topLevelItem(i).text(face),
         tree.topLevelItem(i).text(characteristic)):
        tree.topLevelItem(i).toolTip(0)
        for i in range(tree.topLevelItemCount())
    }


def test_live_row_tooltip_is_the_snippet_alone(panel):
    part = _plate()
    panel.load(part=part)
    assert _tips(panel) == {
        'Boss1.bottom': tooltip_html(of_snippet('Boss1.bottom', 'FLATNESS')),
    }


def test_suspended_row_adds_the_kernel_sentence(panel):
    part = _plate()
    with pytest.warns(SuspendedAnnotationWarning):
        part.suppress(part.get_feature('Boss1'))
    (suspension,) = part.suspended_tolerances
    panel.load(part=part)
    assert _tips(panel) == {
        'Boss1.bottom': tooltip_html('\n'.join((
            of_snippet('Boss1.bottom', 'FLATNESS'),
            suspension.message(),
        ))),
    }


def test_unsuppress_and_clear_drop_the_note(panel):
    part = _plate()
    with pytest.warns(SuspendedAnnotationWarning):
        part.suppress(part.get_feature('Boss1'))
    panel.load(part=part)
    part.unsuppress(part.get_feature('Boss1'))
    panel.load(part=part)
    assert _tips(panel) == {
        'Boss1.bottom': tooltip_html(of_snippet('Boss1.bottom', 'FLATNESS')),
    }
    with pytest.warns(SuspendedAnnotationWarning):
        part.suppress(part.get_feature('Boss1'))
    panel.load(part=part)
    panel.clear()
    assert panel._suspended == {}
    assert _tips(panel) == {}


class _Raises:
    @property
    def suspended_tolerances(self):
        raise RuntimeError('no registry')


def test_notes_helper_is_quiet_without_a_part():
    assert suspended_tolerance_notes(None) == {}
    assert suspended_tolerance_notes(object()) == {}
    assert suspended_tolerance_notes(_Raises()) == {}


def test_suspended_tip_escapes_a_bracketed_feature_name(panel):
    part = _plate('Pad<A>&B')
    with pytest.warns(SuspendedAnnotationWarning):
        part.suppress(part.get_feature('Pad<A>&B'))
    panel.load(part=part)
    assert _tips(panel) == {
        'Pad<A>&B.bottom': (
            "<qt>FeatureControlFrame.of(part.named_face("
            "'Pad&lt;A&gt;&amp;B.bottom'), Characteristic.FLATNESS)<br>"
            "The FLATNESS tolerance on 'Pad&lt;A&gt;&amp;B.bottom' is "
            "suspended: feature 'Pad&lt;A&gt;&amp;B', which creates that "
            "face, is suppressed. The declaration is kept and comes back "
            "when 'Pad&lt;A&gt;&amp;B' is unsuppressed \u2014 "
            "part.unsuppress(part.get_feature('Pad&lt;A&gt;&amp;B')). "
            "A draft export renders and warns; release() refuses while it "
            "is suspended.</qt>"),
    }


def test_second_tolerance_and_live_row_on_the_same_face(panel):
    part = _plate()
    part.named_face('Boss1.bottom').tolerance(
        Characteristic.STRAIGHTNESS, ToleranceZone(0.02))
    with pytest.warns(SuspendedAnnotationWarning):
        part.suppress(part.get_feature('Boss1'))
    notes = suspended_tolerance_notes(part)
    assert set(notes) == {
        ('Boss1.bottom', 'FLATNESS'),
        ('Boss1.bottom', 'STRAIGHTNESS'),
    }
    panel.load(part=part)
    live = PmiRow(
        face_id='Boss1.bottom', characteristic='POSITION', zone='D0.100',
        datums='A', coverage=COVERAGE_PART,
        snippet=of_snippet('Boss1.bottom', 'POSITION'),
    )
    panel.model.set_rows(list(panel.model.all_rows()) + [live])
    panel._repopulate()
    tips = _row_tips(panel)
    by_label = {s.label: s for s in part.suspended_tolerances}
    assert tips[('Boss1.bottom', 'FLATNESS')] == tooltip_html('\n'.join((
        of_snippet('Boss1.bottom', 'FLATNESS'),
        by_label['FLATNESS'].message(),
    )))
    assert tips[('Boss1.bottom', 'STRAIGHTNESS')] == tooltip_html('\n'.join((
        of_snippet('Boss1.bottom', 'STRAIGHTNESS'),
        by_label['STRAIGHTNESS'].message(),
    )))
    assert tips[('Boss1.bottom', 'POSITION')] == tooltip_html(
        of_snippet('Boss1.bottom', 'POSITION'))
