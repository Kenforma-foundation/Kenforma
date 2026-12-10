"""
tests/test_ui_measure_tool.py
=============================
The measure panel, offscreen, with a fake measurer.

One pick, two picks, Esc, and Copy. QTest drives the widget. No
pytest-qt, and no OpenCASCADE: the fake returns the lines the real
measurer would.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                # noqa: E402
from PyQt6.QtTest import QTest                             # noqa: E402
from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.measure_tool import (                     # noqa: E402
    ALREADY_PICKED, HINT, MeasureLine, MeasureTool, ONE_OR_TWO,
    OTHER_INSTANCE, PartMeasurer, RUN_THE_PART, UNNAMED_PICK,
    dropped_entity,
)
from kenforma.ui.picking import FacePick, Refusal          # noqa: E402
from kenforma.units import UnitSystem                      # noqa: E402


class FakeMeasurer:
    """One name is a length. Two names are a distance and an angle."""

    def __init__(self):
        self.calls = []

    def measure(self, names):
        picked = tuple(names)
        self.calls.append(picked)
        if len(picked) == 1:
            return [MeasureLine('Length', 40.0, 'length')]
        return [
            MeasureLine('Distance', 12.0, 'length'),
            MeasureLine('Angle', 90.0, 'angle'),
        ]


def _tool():
    fake = FakeMeasurer()
    tool = MeasureTool(fake, units=UnitSystem('mm', 'degree'))
    tool.resize(360, 200)
    return tool, fake


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class TestPicks:

    def test_one_pick_shows_the_length(self, qapp):
        tool, fake = _tool()
        tool.show()
        qapp.processEvents()
        assert tool.pick('top.edge_0') == 'Length: 40.000 mm'
        assert tool.readout_label.text() == 'Length: 40.000 mm'
        assert fake.calls == [('top.edge_0',)]
        tool.close()

    def test_two_picks_show_distance_and_angle(self, qapp):
        tool, _fake = _tool()
        tool.pick('top')
        assert tool.pick('side') == 'Distance: 12.000 mm\nAngle: 90.000 deg'
        tool.close()

    def test_escape_clears(self, qapp):
        tool, _fake = _tool()
        tool.pick('top')
        tool.pick('side')
        tool.show()
        tool.setFocus()
        qapp.processEvents()
        QTest.keyClick(tool, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert tool.readout == ''
        assert tool.pick('again') == 'Length: 40.000 mm'
        tool.close()

    def test_copy_puts_the_readout_on_the_clipboard(self, qapp):
        tool, _fake = _tool()
        tool.pick('top')
        tool.pick('bottom')
        tool.show()
        qapp.processEvents()
        QTest.mouseClick(tool.copy_button, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert QApplication.clipboard().text() == tool.readout
        assert tool.readout == 'Distance: 12.000 mm\nAngle: 90.000 deg'
        tool.close()

    def test_a_face_pick_goes_through_face_inspect(self, qapp, monkeypatch):
        tool, fake = _tool()
        seen = []
        from kenforma.ui import measure_tool as module

        real = module.inspect_face

        def wrapped(payload, **kwargs):
            seen.append(payload)
            return real(payload, **kwargs)

        monkeypatch.setattr(module, 'inspect_face', wrapped)
        tool.pick(FacePick('block', 'Block.top'))
        tool.pick({'instance': 'block', 'face': 'Block.side'})
        assert seen[0].face_identifier == 'Block.top'
        assert seen[1]['face'] == 'Block.side'
        assert fake.calls == [
            ('Block.top',),
            ('Block.top', 'Block.side'),
        ]
        tool.close()

    def test_an_edge_pick_uses_its_identifier(self, qapp):
        tool, fake = _tool()

        class EdgePick:
            identifier = 'Block.top.edge_2'
            face_identifier = 'Block.top'
            index = 2

        tool.pick(EdgePick())
        assert fake.calls == [('Block.top.edge_2',)]
        tool.close()

    def test_the_same_entity_twice_is_not_measured_against_itself(self, qapp):
        tool, fake = _tool()
        tool.show()
        qapp.processEvents()
        assert tool.pick('top') == 'Length: 40.000 mm'
        assert tool.pick(' top ') == 'Length: 40.000 mm'
        assert tool.picks == ('top',)
        assert tool._status.text() == 'That entity is already picked.'
        assert tool._status.text() == ALREADY_PICKED
        assert tool._status.isVisible()
        assert fake.calls == [('top',)]
        assert tool.pick('top', 'top') == 'Length: 40.000 mm'
        assert tool.picks == ('top',)
        assert fake.calls == [('top',)]
        assert tool.pick('side') == 'Distance: 12.000 mm\nAngle: 90.000 deg'
        assert tool.picks == ('top', 'side')
        assert tool._status.text() == ''
        assert tool._status.isHidden()
        tool.close()

    def test_a_pair_of_the_same_name_is_not_measured(self, qapp):
        tool, fake = _tool()
        tool.show()
        qapp.processEvents()
        assert tool.pick('top', 'top') == ''
        assert tool.picks == ()
        assert tool.readout == ''
        assert tool._status.text() == 'That entity is already picked.'
        assert tool._status.isVisible()
        assert fake.calls == []
        tool.close()


class TestStatus:

    def test_the_hint_is_the_decision_5_sentence(self, qapp):
        tool, _fake = _tool()
        assert tool._hint.text() == (
            'Pick a face or an edge. A second pick adds distance and angle. '
            'Esc clears.'
        )
        assert tool._hint.text() == HINT
        tool.close()

    def test_needs_run_reaches_the_status(self, qapp):
        tool = MeasureTool()
        tool.show()
        qapp.processEvents()
        tool.pick('top')
        assert tool._status.text() == 'Run the part before measuring.'
        assert tool._status.text() == RUN_THE_PART
        assert tool._status.isVisible()
        assert tool.readout == ''
        tool.close()

    def test_an_empty_second_pick_keeps_the_first(self, qapp):
        tool, fake = _tool()
        tool.show()
        qapp.processEvents()
        tool.pick('top')
        assert tool.pick('   ') == 'Length: 40.000 mm'
        assert tool.picks == ('top',)
        assert tool.readout == 'Length: 40.000 mm'
        assert tool._status.text() == 'That pick did not name an entity.'
        assert tool._status.text() == UNNAMED_PICK
        assert tool._status.isVisible()
        assert fake.calls == [('top',)]
        tool.close()

    def test_a_refused_second_pick_keeps_the_first(self, qapp, monkeypatch):
        tool, fake = _tool()
        tool.pick('top')
        from kenforma.ui import measure_tool as module

        refusal = Refusal(
            'That click missed the model.',
            'Click on a face of a part.',
        )
        monkeypatch.setattr(module, 'inspect_face', lambda payload: refusal)
        assert tool.pick(object()) == 'Length: 40.000 mm'
        assert tool.picks == ('top',)
        assert tool.readout == 'Length: 40.000 mm'
        assert tool._status.text() == (
            'That click missed the model. Click on a face of a part.'
        )
        assert fake.calls == [('top',)]
        tool.close()

    def test_three_names_reach_the_status(self, qapp):
        tool = MeasureTool(PartMeasurer(object()))
        tool._names = ['a', 'b', 'c']
        tool._refresh()
        tool.show()
        qapp.processEvents()
        assert tool._status.text() == 'Measure one entity, or two.'
        assert tool._status.text() == ONE_OR_TWO
        assert tool._status.isVisible()
        assert tool.readout == ''
        tool.close()


class _Revision:
    """A part revision the rebind tests can name without a solid."""

    def __init__(self, names, value):
        self.names = frozenset(names)
        self.value = value
        self.units = UnitSystem('mm', 'degree')


def _patch_part_measure(monkeypatch):
    """Resolve and measure against :class:`_Revision` instead of OCC."""
    from kenforma.geometry.measure import MeasureError
    from kenforma.ui import measure_tool as module

    calls = []

    def resolve(part, name):
        if name not in part.names:
            raise MeasureError(
                'unknown_entity', f'No face or edge named {name!r}.',
            )
        return name

    def measure(self, names):
        picked = tuple(names)
        calls.append((self.part, picked))
        for name in picked:
            if name not in self.part.names:
                raise MeasureError(
                    'unknown_entity', f'No face or edge named {name!r}.',
                )
        if len(picked) == 1:
            return [MeasureLine('Length', self.part.value, 'length')]
        return [
            MeasureLine('Distance', self.part.value, 'length'),
            MeasureLine('Angle', 90.0, 'angle'),
        ]

    monkeypatch.setattr(module, 'resolve_entity', resolve)
    monkeypatch.setattr(module.PartMeasurer, 'measure', measure)
    return calls


class TestRebind:
    """A rerun keeps the picks that still name an entity."""

    def test_a_rerun_keeps_both_picks_and_updates_the_value(
        self, qapp, monkeypatch,
    ):
        _patch_part_measure(monkeypatch)
        first = _Revision(('top', 'side'), 12.0)
        second = _Revision(('top', 'side'), 25.0)
        tool = MeasureTool()
        tool.show()
        qapp.processEvents()
        assert tool.bind_part(first) is True
        tool.pick('top', 'side')
        qapp.processEvents()
        assert tool.readout_label.text() == (
            'Distance: 12.000 mm\nAngle: 90.000 deg'
        )
        assert tool._status.text() == ''
        assert tool._status.isHidden()
        assert tool._hint.text() == HINT
        assert tool.bind_part(second) is True
        qapp.processEvents()
        assert tool.picks == ('top', 'side')
        assert tool.readout_label.text() == (
            'Distance: 25.000 mm\nAngle: 90.000 deg'
        )
        assert tool.readout == 'Distance: 25.000 mm\nAngle: 90.000 deg'
        assert tool._status.text() == ''
        assert tool._status.isHidden()
        assert tool._hint.text() == HINT
        assert tool._measurer.part is second
        tool.close()

    def test_a_rerun_drops_a_vanished_name(self, qapp, monkeypatch):
        _patch_part_measure(monkeypatch)
        first = _Revision(('top', 'side'), 12.0)
        second = _Revision(('top',), 18.0)
        tool = MeasureTool()
        tool.show()
        qapp.processEvents()
        tool.bind_part(first)
        tool.pick('top', 'side')
        qapp.processEvents()
        assert tool.readout_label.text() == (
            'Distance: 12.000 mm\nAngle: 90.000 deg'
        )
        assert tool._status.text() == ''
        assert tool._hint.text() == HINT
        tool.bind_part(second)
        qapp.processEvents()
        assert tool.picks == ('top',)
        assert tool.readout_label.text() == 'Length: 18.000 mm'
        assert tool.readout == 'Length: 18.000 mm'
        assert tool._status.text() == 'side is no longer on this part.'
        assert tool._status.text() == dropped_entity('side')
        assert tool._status.isVisible()
        assert tool._hint.text() == HINT
        tool.close()

    def test_binding_the_same_part_is_a_no_op_for_the_picks(
        self, qapp, monkeypatch,
    ):
        calls = _patch_part_measure(monkeypatch)
        part = _Revision(('top', 'side'), 12.0)
        tool = MeasureTool()
        tool.show()
        qapp.processEvents()
        tool.bind_part(part)
        tool.pick('top', 'side')
        qapp.processEvents()
        readout = tool.readout_label.text()
        status = tool._status.text()
        hint = tool._hint.text()
        measured = len(calls)
        assert readout == 'Distance: 12.000 mm\nAngle: 90.000 deg'
        assert status == ''
        assert hint == HINT
        assert tool.bind_part(part) is True
        qapp.processEvents()
        assert tool.picks == ('top', 'side')
        assert tool.readout_label.text() == readout
        assert tool._status.text() == status
        assert tool._hint.text() == hint
        assert len(calls) == measured
        assert tool._measurer.part is part
        tool.close()

    def test_a_pair_across_two_instances_does_not_rebind(
        self, qapp, monkeypatch,
    ):
        _patch_part_measure(monkeypatch)
        left = _Revision(('Block.top', 'Block.side'), 12.0)
        right = _Revision(('Block.top', 'Block.side'), 40.0)
        tool = MeasureTool()
        tool.show()
        qapp.processEvents()
        assert tool.bind_part(left, instance='bracket') is True
        tool.pick(FacePick('bracket', 'Block.top'))
        qapp.processEvents()
        assert tool.picks == ('Block.top',)
        assert tool.readout_label.text() == 'Length: 12.000 mm'
        assert tool._status.text() == ''
        assert tool._hint.text() == HINT
        assert tool.bind_part(right, instance='rail') is False
        qapp.processEvents()
        assert tool._measurer.part is left
        assert tool.picks == ('Block.top',)
        assert tool.readout_label.text() == 'Length: 12.000 mm'
        assert tool._status.text() == (
            'Those two picks are on different instances. '
            'Measure one part at a time.'
        )
        assert tool._status.text() == OTHER_INSTANCE
        assert tool._status.isVisible()
        assert tool.pick(FacePick('rail', 'Block.side')) == 'Length: 12.000 mm'
        assert tool.picks == ('Block.top',)
        assert tool._measurer.part is left
        assert tool._status.text() == OTHER_INSTANCE
        assert tool.pick(FacePick('bracket', 'Block.side')) == (
            'Distance: 12.000 mm\nAngle: 90.000 deg'
        )
        assert tool.picks == ('Block.top', 'Block.side')
        assert tool.readout_label.text() == (
            'Distance: 12.000 mm\nAngle: 90.000 deg'
        )
        assert tool._status.text() == ''
        assert tool._status.isHidden()
        tool.close()
