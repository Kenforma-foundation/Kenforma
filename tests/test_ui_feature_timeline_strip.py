"""
tests/test_ui_feature_timeline_strip.py
=======================================
Offscreen widget tests for the FreeCAD-style timeline strip.

The playhead itself is claimed in ``tests/test_ui_feature_timeline.py``
(no Qt). This file is the shell: one pill per feature, ▶ plays from
the first feature, ↺ restarts, a click announces the name.

Everything here needs a Qt6 stack, so the whole file carries the
``display`` marker and the ``require_qt()`` guard.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from PyQt6.QtCore import QEvent, QPointF, Qt                 # noqa: E402
from PyQt6.QtGui import QMouseEvent                          # noqa: E402

from kenforma.ui.feature_timeline import (                   # noqa: E402
    feature_timeline,
    timeline_scrub,
)
from kenforma.ui.feature_timeline_strip import FeatureTimelineStrip  # noqa: E402
from kenforma.units import UnitSystem, degree, inch          # noqa: E402

pytestmark = pytest.mark.display


def _slab(name: str = 'bracket') -> Part:
    part = Part(name=name, units=UnitSystem(length=inch, angle=degree),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (2 * inch, 0 * inch),
            (2 * inch, 1 * inch), (0 * inch, 1 * inch),
        ])
        return sk
    part.extrude(profile, depth=0.5 * inch, name='Boss1')

    @part.sketch(part.XY_plane, name='hole')
    def hole(sk):
        centre = sk.point(1 * inch, 0.5 * inch, name='hole_centre')
        sk.circle(center=centre, radius=0.1 * inch)
        return sk
    part.cut_extrude(hole, depth=0.5 * inch, name='Cut1')
    return part


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def part():
    return _slab()


@pytest.fixture
def strip(qapp):
    widget = FeatureTimelineStrip()
    yield widget
    widget.deleteLater()


@pytest.fixture
def loaded(strip, part):
    strip.load_timeline(feature_timeline(part))
    return strip


class TestPainting:
    def test_idle_paints_one_pill_per_feature(self, loaded, part):
        assert loaded.pill_names() == tuple(f.name for f in part.features)
        assert loaded.objectName() == 'feature_timeline_strip'

    def test_each_pill_carries_the_feature_name(self, loaded):
        boss = loaded.pill_for('Boss1')
        assert boss is not None
        assert boss.objectName() == 'timeline_node_Boss1'
        assert 'Boss1' in boss.toolTip()
        assert boss.property('timeline_state') == 'built'

    def test_the_playhead_pill_is_marked(self, strip, part):
        part.rollback_to('Boss1', record=False)
        strip.load_timeline(feature_timeline(part))
        assert strip.pill_for('Boss1').property('timeline_state') == 'playhead'
        assert strip.pill_for('Cut1').property('timeline_state') == 'future'
        assert 'playhead' in strip.pill_for('Boss1').toolTip()
        assert strip.pill_for('Boss1').text().startswith('▸')
        assert not strip.pill_for('Cut1').text().startswith('▸')

    def test_clearing_removes_the_pills(self, loaded):
        loaded.clear()
        assert loaded.pill_names() == ()
        assert loaded.timeline.nodes == ()


class TestChromeButtons:
    def test_play_and_restart_are_named(self, loaded):
        play = loaded.findChild(type(loaded._play_btn), 'timeline_play')
        restart = loaded.findChild(type(loaded._restart_btn), 'timeline_restart')
        assert play is not None
        assert restart is not None
        assert play.isEnabled()
        assert restart.isEnabled()
        assert 'history player' in play.toolTip().lower()

    def test_restart_disables_when_already_on_the_first(self, strip, part):
        part.rollback_to('profile', record=False)
        strip.load_timeline(feature_timeline(part))
        assert strip._restart_btn.isEnabled() is False
        assert strip._play_btn.isEnabled() is True

    def test_empty_strip_disables_both(self, strip):
        assert strip._play_btn.isEnabled() is False
        assert strip._restart_btn.isEnabled() is False


class TestSignals:
    def test_clicking_a_pill_announces_the_name(self, loaded):
        seen = []
        loaded.node_activated.connect(seen.append)
        loaded.pill_for('Cut1').click()
        assert seen == ['Cut1']

    def test_play_emits_without_moving_the_model(self, loaded):
        """The strip is a shell — the panel owns the playhead."""
        fired = []
        loaded.play_requested.connect(lambda: fired.append(1))
        before = loaded.timeline
        loaded._play_btn.click()
        assert fired == [1]
        assert loaded.timeline == before

    def test_restart_emits(self, loaded):
        fired = []
        loaded.restart_requested.connect(lambda: fired.append(1))
        loaded._restart_btn.click()
        assert fired == [1]

    def test_loading_a_scrubbed_strip_repaints(self, loaded, part):
        parked = timeline_scrub(feature_timeline(part), 'hole')
        loaded.load_timeline(parked)
        assert loaded.pill_for('hole').property('timeline_state') == 'playhead'
        assert loaded.pill_names() == ('profile', 'Boss1', 'hole', 'Cut1')


class TestTheEndPad:
    def test_idle_marks_the_rest_pad_as_playhead(self, loaded):
        pad = loaded.rest_pad()
        assert pad is not None
        assert pad.objectName() == 'timeline_rest'
        assert pad.property('timeline_state') == 'playhead'
        assert pad.text().startswith('▸')
        assert 'idle' in pad.toolTip().lower()

    def test_a_parked_strip_dims_the_rest_pad(self, strip, part):
        part.rollback_to('Boss1', record=False)
        strip.load_timeline(feature_timeline(part))
        assert strip.rest_pad().property('timeline_state') == 'built'
        assert not strip.rest_pad().text().startswith('▸')

    def test_clicking_the_rest_pad_announces_idle(self, loaded):
        fired = []
        loaded.rest_activated.connect(lambda: fired.append(1))
        loaded.rest_pad().click()
        assert fired == [1]


class TestInPlacePreview:
    def test_preview_keeps_the_same_pill_widgets(self, loaded):
        pills = loaded._pills()
        pad = loaded.rest_pad()
        loaded.preview_playhead('Boss1')
        assert loaded._pills() == pills
        assert loaded.rest_pad() is pad
        assert loaded.pill_for('Boss1').property('timeline_state') == 'playhead'
        assert loaded.pill_for('Cut1').property('timeline_state') == 'future'
        assert loaded.rest_pad().property('timeline_state') == 'built'
        assert loaded.timeline.playhead_name() == 'Boss1'

    def test_preview_none_returns_to_idle(self, loaded):
        loaded.preview_playhead('Cut1')
        loaded.preview_playhead(None)
        assert loaded.timeline.playhead is None
        assert loaded.rest_pad().property('timeline_state') == 'playhead'
        assert loaded.pill_for('Cut1').property('timeline_state') == 'built'

    def test_unknown_preview_is_ignored(self, loaded):
        before = loaded.timeline
        loaded.preview_playhead('no-such-feature')
        assert loaded.timeline == before


class TestScrubGesture:
    """Press / move / release — the shell only announces; the panel rebuilds."""

    def test_press_starts_a_scrub_and_consumes_the_click(self, loaded):
        started, previewed, finished, clicked = [], [], [], []
        loaded.scrub_started.connect(lambda: started.append(1))
        loaded.scrub_previewed.connect(previewed.append)
        loaded.scrub_finished.connect(lambda: finished.append(1))
        loaded.node_activated.connect(clicked.append)
        pill = loaded.pill_for('Boss1')
        press = _mouse(pill, QEvent.Type.MouseButtonPress)
        assert loaded.eventFilter(pill, press) is True
        assert started == [1]
        assert previewed == ['Boss1']
        assert loaded.is_scrubbing is True
        assert finished == []
        assert clicked == []
        loaded.mouseReleaseEvent(_mouse(loaded, QEvent.Type.MouseButtonRelease))
        assert loaded.is_scrubbing is False

    def test_release_finishes_without_emitting_node_activated(self, loaded):
        previewed, finished, clicked = [], [], []
        loaded.scrub_previewed.connect(previewed.append)
        loaded.scrub_finished.connect(lambda: finished.append(1))
        loaded.node_activated.connect(clicked.append)
        pill = loaded.pill_for('profile')
        loaded.eventFilter(pill, _mouse(pill, QEvent.Type.MouseButtonPress))
        loaded.mouseReleaseEvent(_mouse(loaded, QEvent.Type.MouseButtonRelease))
        assert loaded.is_scrubbing is False
        assert finished == [1]
        assert clicked == []
        assert 'profile' in previewed

    def test_hit_test_names_pills_and_the_end_pad(self, loaded, qapp):
        loaded.show()
        loaded.resize(520, 28)
        qapp.processEvents()
        boss = loaded.pill_for('Boss1')
        found, name = loaded._target_at(boss.mapTo(loaded, boss.rect().center()))
        assert (found, name) == (True, 'Boss1')
        pad = loaded.rest_pad()
        found, name = loaded._target_at(pad.mapTo(loaded, pad.rect().center()))
        assert (found, name) == (True, None)
        loaded.hide()


def _mouse(widget, kind, button=Qt.MouseButton.LeftButton):
    local = QPointF(widget.rect().center())
    buttons = button if kind != QEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton
    return QMouseEvent(
        kind, local, local, button, buttons, Qt.KeyboardModifier.NoModifier,
    )
