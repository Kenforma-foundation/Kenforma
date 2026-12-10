"""
The radial menu widget — display tier.

The geometry is tested without Qt in
``tests/test_ui_radial_menu_model.py``. What is left for a display is
the gesture: opening centred on the cursor, hovering as the pointer
moves, what letting go takes, and the two ways out — Esc and a press
outside the ring.

Andrew judges the look on his laptop tonight. Nothing here asserts a
pixel; these say the ring *answers correctly*, which is the half a
screenshot cannot check.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt         # noqa: E402
from PyQt6.QtGui import QCursor, QKeyEvent, QMouseEvent      # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.radial_menu import (                        # noqa: E402
    RadialMenu, popup, radial_enabled, suits_a_ring,
)
from kenforma.ui.radial_menu_model import (                  # noqa: E402
    DEAD_ZONE_PX, OUTER_RADIUS_PX, RadialItem,
)

pytestmark = pytest.mark.display

FOUR = [RadialItem('up', 'Up'), RadialItem('right', 'Right'),
        RadialItem('down', 'Down'), RadialItem('left', 'Left')]

OUTER_RADIUS_PX_INT = int(OUTER_RADIUS_PX)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def menu(qapp):
    # A still cursor sits on the point the ring opens at, so the
    # pre-paint seed does not hover a slot the test has not aimed at.
    QCursor.setPos(700, 500)
    m = RadialMenu(FOUR)
    yield m
    m.hide()
    m.deleteLater()


def mouse(menu, kind, dx, dy, button=Qt.MouseButton.LeftButton):
    """An event at an offset from the ring's centre, in its own coords."""
    local = QPointF(menu.centre.x() + dx, menu.centre.y() + dy)
    return QMouseEvent(kind, local, local, button, button,
                       Qt.KeyboardModifier.NoModifier)


# ── Opening ───────────────────────────────────────────────────────────────────

def test_the_ring_opens_centred_on_the_point_it_was_given(menu):
    """Centred on the cursor, not beside it: every direction is measured
    from where the hand already is."""
    menu.open_at(QPoint(700, 500))
    centre = menu.pos() + menu.centre
    assert (centre.x(), centre.y()) == (700, 500)


def test_the_centre_is_the_rings_centre_not_the_widgets(menu):
    """The caption strip hangs below the ring, so the widget is taller
    than it is wide. Halving the height would put every direction out by
    a dozen pixels — which is exactly what it did before the strip moved
    out from under the segments."""
    assert menu.height() > menu.width()
    assert menu.centre.y() != menu.height() // 2
    assert menu.centre.x() == menu.width() // 2


def test_up_is_still_up_with_the_caption_strip_there(menu):
    """The consequence of the above, stated as the thing a user notices:
    a flick straight up takes the first item and nothing else."""
    menu.open_at(QPoint(700, 500))
    for dy in range(-OUTER_RADIUS_PX_INT, -int(DEAD_ZONE_PX) - 1, 10):
        assert menu.point_at(0, dy) == 0


def test_a_fresh_ring_has_nothing_hovered_and_nothing_chosen(menu):
    menu.open_at(QPoint(700, 500))
    assert menu.hovered_index is None
    assert menu.chosen_item is None


def test_a_flick_already_underway_counts_before_the_first_paint(menu):
    """The direction is read when the ring opens, before any later move."""
    QCursor.setPos(700, 500 - 90)
    menu.open_at(QPoint(700, 500))
    assert menu.hovered_index == 0


def test_the_segments_come_from_the_shared_layout(menu):
    assert [s.item.key for s in menu.segments] == \
        ['up', 'right', 'down', 'left']


# ── The gesture ───────────────────────────────────────────────────────────────

def test_pointing_a_direction_hovers_that_item(menu):
    menu.open_at(QPoint(700, 500))
    assert menu.point_at(0, -90) == 0
    assert menu.point_at(90, 0) == 1
    assert menu.point_at(0, 90) == 2
    assert menu.point_at(-90, 0) == 3


def test_letting_go_takes_what_is_hovered(menu):
    menu.open_at(QPoint(700, 500))
    menu.point_at(90, 0)
    assert menu.commit().key == 'right'
    assert menu.chosen_item.key == 'right'


def test_letting_go_in_the_dead_zone_takes_nothing(menu):
    """Open it by accident, let go without moving, nothing happens."""
    menu.open_at(QPoint(700, 500))
    menu.point_at(0, -(DEAD_ZONE_PX - 2))
    assert menu.commit() is None
    assert menu.chosen_item is None


def test_committing_at_an_explicit_point_ignores_the_hover(menu):
    menu.open_at(QPoint(700, 500))
    menu.point_at(0, -90)                       # hovering 'up'
    assert menu.commit(90, 0).key == 'right'    # but released to the right


def test_the_ring_closes_when_it_is_answered(menu):
    menu.open_at(QPoint(700, 500))
    menu.point_at(0, -90)
    menu.commit()
    assert menu.isVisible() is False


def test_hover_is_announced_so_a_status_bar_can_follow_it(menu):
    seen = []
    menu.hovered.connect(seen.append)
    menu.open_at(QPoint(700, 500))
    menu.point_at(0, -90)
    menu.point_at(0, 90)
    menu.point_at(0, 0)                         # into the dead zone
    assert [i.key if i else None for i in seen] == ['up', 'down', None]


def test_hover_is_not_re_announced_for_the_same_segment(menu):
    seen = []
    menu.hovered.connect(seen.append)
    menu.open_at(QPoint(700, 500))
    for dy in (-60, -80, -100, -120):
        menu.point_at(0, dy)
    assert len(seen) == 1


# ── A disabled item keeps its direction ───────────────────────────────────────

def test_a_disabled_item_hovers_but_cannot_be_taken(qapp):
    m = RadialMenu([RadialItem('a', 'A'),
                    RadialItem('b', 'B', enabled=False, tooltip='not yet')])
    try:
        m.open_at(QPoint(700, 500))
        assert m.point_at(0, 90) == 1           # it is under the pointer
        assert m.commit() is None               # and it is not taken
    finally:
        m.hide()
        m.deleteLater()


# ── The ways out ──────────────────────────────────────────────────────────────

def test_escape_dismisses(menu):
    menu.open_at(QPoint(700, 500))
    menu.point_at(0, -90)
    menu.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                                 Qt.KeyboardModifier.NoModifier))
    assert menu.chosen_item is None
    assert menu.isVisible() is False


def test_a_press_outside_the_ring_dismisses(menu):
    menu.open_at(QPoint(700, 500))
    far = OUTER_RADIUS_PX * 3
    menu.mousePressEvent(mouse(menu, QEvent.Type.MouseButtonPress, far, 0))
    assert menu.chosen_item is None
    assert menu.isVisible() is False


def test_a_press_inside_the_ring_aims_rather_than_dismissing(menu):
    """Press-move-release and press-then-click both have to work; which
    one a user does depends on how fast they are."""
    menu.open_at(QPoint(700, 500))
    menu.mousePressEvent(mouse(menu, QEvent.Type.MouseButtonPress, 90, 0))
    assert menu.isVisible() is True
    assert menu.hovered_index == 1


def test_a_real_move_and_release_pair_chooses(menu):
    menu.open_at(QPoint(700, 500))
    menu.mouseMoveEvent(mouse(menu, QEvent.Type.MouseMove, 0, 90,
                              Qt.MouseButton.NoButton))
    menu.mouseReleaseEvent(mouse(menu, QEvent.Type.MouseButtonRelease, 0, 90))
    assert menu.chosen_item.key == 'down'


# ── Painting must not raise ───────────────────────────────────────────────────

def test_the_ring_paints_in_every_state(qapp):
    """No pixel assertions — just that render() completes. A paintEvent
    that raises offscreen is one that will raise on the laptop too, and
    Andrew is the only one who can see it."""
    from PyQt6.QtGui import QPixmap

    m = RadialMenu([RadialItem('a', 'A', checked=True),
                    RadialItem('b', 'B', enabled=False, tooltip='why not'),
                    RadialItem('c', 'C')])
    try:
        m.open_at(QPoint(700, 500))
        for dx, dy in ((0, 0), (0, -90), (90, 40), (-90, 40)):
            m.point_at(dx, dy)
            pixmap = QPixmap(m.size())
            m.render(pixmap)
            assert not pixmap.isNull()
    finally:
        m.hide()
        m.deleteLater()


@pytest.mark.parametrize('count', range(2, 9))
def test_every_supported_item_count_paints(qapp, count):
    from PyQt6.QtGui import QPixmap

    m = RadialMenu([RadialItem(f'k{i}', f'Item {i}') for i in range(count)])
    try:
        m.open_at(QPoint(700, 500))
        m.point_at(0, -90)
        pixmap = QPixmap(m.size())
        m.render(pixmap)
        assert not pixmap.isNull()
    finally:
        m.hide()
        m.deleteLater()


# ── The fallback flag ─────────────────────────────────────────────────────────

def test_the_ring_is_on_by_default(monkeypatch):
    monkeypatch.delenv('KENFORMA_RADIAL_MENU', raising=False)
    assert radial_enabled() is True
    assert suits_a_ring(FOUR) is True


@pytest.mark.parametrize('value', ['0', 'false', 'no', 'OFF'])
def test_the_environment_can_ask_for_the_old_menu(monkeypatch, value):
    monkeypatch.setenv('KENFORMA_RADIAL_MENU', value)
    assert radial_enabled() is False
    assert suits_a_ring(FOUR) is False


def test_a_list_too_long_for_a_ring_is_not_one(monkeypatch):
    monkeypatch.delenv('KENFORMA_RADIAL_MENU', raising=False)
    assert suits_a_ring([RadialItem(f'k{i}', str(i)) for i in range(9)]) \
        is False
    assert suits_a_ring([RadialItem('only', 'Only')]) is False


def test_popup_shows_nothing_when_the_list_does_not_suit_a_ring(monkeypatch):
    """The consumer keeps its QMenu for that case rather than finding
    out here, but this must not open an empty ring either way."""
    monkeypatch.setenv('KENFORMA_RADIAL_MENU', '0')
    assert popup(FOUR, QPoint(700, 500)) is None
