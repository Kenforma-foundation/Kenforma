"""
kenforma.ui.radial_menu_model
=============================
Where the segments of a radial menu are, and which one the pointer is
in.

No Qt. The whole of a pie menu's correctness is geometry — the angle a
direction falls in, the dead zone that means *no choice*, and what
happens at the wrap from 359° back to 0° — and none of it needs a
display, so none of it is tested on one.

Andrew asked for this after seeing the mate palette's ``QMenu``: "it
should be a right click to open a wheel menu like a video game." The
point of that shape is not decoration. A list menu makes every entry a
different distance and a different aim; a ring makes each one a
*direction*, which the hand learns and then stops having to look at.
That is only true if the directions are stable, so the layout below is
fixed by item count alone — the same menu always puts the same item the
same way — and never reordered by recency or anything else.

Angles
------
**Degrees clockwise from straight up**, in ``[0, 360)``. Screen
coordinates grow downward, so up is ``(0, -1)``, right is 90°, down is
180°, left is 270°. One convention, converted once, in
:func:`angle_of` — the alternative is every consumer doing its own
``atan2`` with its own sign mistake.

Item 0 is **centred on up** and the rest follow clockwise, so a
two-item ring is up/down, a four-item ring is up/right/down/left, and
the first item is always where the hand goes first.

The dead zone
-------------
A press that does not travel is not a choice. :data:`DEAD_ZONE_PX`
around the centre resolves to nothing, so opening the ring and letting
go without moving dismisses it — the escape hatch that makes a menu
which opens *under the cursor* safe to open by accident.

Outside the dead zone there is no outer limit: the segment claims its
direction all the way out. A pie menu that stops responding past some
radius is a pie menu that punishes a fast flick, which is the gesture it
exists to reward.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence

#: Radius in pixels within which a pointer has chosen nothing. Slightly
#: larger than the inner hole so a release just inside the ring's edge
#: still reads as "I did not mean to".
DEAD_ZONE_PX = 34.0

#: The ring itself, in pixels from the centre. The hole is what the dead
#: zone lives in and where the hovered item's label is written.
INNER_RADIUS_PX = 44.0
OUTER_RADIUS_PX = 132.0

#: A ring is the wrong shape outside this range. One item is not a
#: choice; past eight the segments are thinner than the hand can aim,
#: and the labels stop fitting. A caller with more should keep its list.
MIN_ITEMS = 2
MAX_ITEMS = 8


@dataclass(frozen=True)
class RadialItem:
    """One segment's worth of menu.

    ``key`` is what the caller dispatches on — never the label, the same
    rule the context menu and the mate palette already follow.

    A disabled item keeps its segment rather than vanishing. Directions
    are the thing being learned here, and a menu whose items move
    depending on what is available teaches nothing; ``tooltip`` says why
    it cannot be chosen.
    """

    key:     str
    label:   str
    enabled: bool = True
    checked: bool = False
    checkable: bool = False
    glyph:   str = ''
    tooltip: str = ''
    #: Painted at the right of a menu row. Empty when the command has none.
    shortcut: str = ''
    #: The short word under a ring glyph. Empty uses ``label``.
    short: str = ''
    #: A menu separator immediately before this row.
    separator_before: bool = False


def item_from(entry) -> RadialItem:
    """A :class:`RadialItem` from any of this package's menu entries.

    ``assembly_actions.MenuEntry`` and ``mate_controller.PaletteEntry``
    already exist and already carry these fields; a third parallel type
    for every consumer to convert into would be the thing to avoid, so
    this reads whatever is there and defaults the rest.
    """
    if isinstance(entry, RadialItem):
        return entry
    return RadialItem(
        key=str(getattr(entry, 'key', '')),
        label=str(getattr(entry, 'label', '') or getattr(entry, 'key', '')),
        enabled=bool(getattr(entry, 'enabled', True)),
        checked=bool(getattr(entry, 'checked', False)),
        checkable=bool(getattr(entry, 'checkable', False)),
        glyph=str(getattr(entry, 'glyph', '') or ''),
        tooltip=str(getattr(entry, 'tooltip', '') or ''),
        shortcut=str(getattr(entry, 'shortcut', '') or ''),
        short=str(getattr(entry, 'short', '') or ''),
        separator_before=bool(getattr(entry, 'separator_before', False)),
    )


def items_from(entries: Sequence) -> list:
    return [item_from(e) for e in entries]


def fits_a_ring(count: int) -> bool:
    """Whether ``count`` items should be a ring rather than a list."""
    return MIN_ITEMS <= int(count) <= MAX_ITEMS


# ── Where the segments are ────────────────────────────────────────────────────

@dataclass(frozen=True)
class Segment:
    """One item's slice of the ring, in degrees clockwise from up.

    ``dead`` is a compass hole that is painted and is not a choice.
    Hit-testing it selects nothing.
    """

    index:     int
    item:      RadialItem
    start_deg: float
    span_deg:  float
    dead:      bool = False

    @property
    def mid_deg(self) -> float:
        return (self.start_deg + self.span_deg / 2.0) % 360.0

    @property
    def end_deg(self) -> float:
        return (self.start_deg + self.span_deg) % 360.0

    def contains_angle(self, deg: float) -> bool:
        """True when ``deg`` falls in this slice.

        Half-open at the end so two neighbours never both claim the
        boundary, and wrap-aware: the first segment straddles 0°, which
        is exactly the case a naive ``start <= a < end`` gets wrong and
        the reason this is a method rather than an inline comparison.
        """
        a = float(deg) % 360.0
        start = self.start_deg % 360.0
        end = start + self.span_deg
        if end <= 360.0:
            return start <= a < end
        return a >= start or a < (end - 360.0)


def layout(items: Sequence) -> list:
    """The ring, in order, with item 0 centred on straight up.

    An empty list of items has no ring; one item gets the whole circle,
    which :func:`fits_a_ring` says is the wrong shape but is drawn
    correctly rather than crashing if a caller insists.
    """
    ring = items_from(items)
    if not ring:
        return []
    span = 360.0 / len(ring)
    return [
        Segment(index=i, item=item,
                start_deg=(i * span - span / 2.0) % 360.0, span_deg=span)
        for i, item in enumerate(ring)
    ]


@dataclass(frozen=True)
class RadialGap:
    """One compass slot that is not a choice.

    :func:`layout_slots` draws it as a dead wedge: no label, no icon,
    and :func:`hit_test` / :func:`chosen` return nothing there.
    :func:`layout` never sees a gap: a dense list stays evenly spaced.
    """


#: The inert slot. One object, so a ring can say "this direction is empty".
RADIAL_GAP = RadialGap()

#: Painted on a dead wedge. No label, so it is not a placeholder row.
DEAD_WEDGE = RadialItem(key='', label='', enabled=False)


def layout_slots(slots: Sequence) -> list:
    """An N-slot compass. A :class:`RadialGap` or None is an inert hole.

    Slot 0 is centred on straight up. Every slot, including a hole, is
    ``360 / len(slots)`` degrees wide, so a disabled item cannot slide
    into a hole and a hole cannot close up. Seven live items on an
    eight-slot ring stay on the 45° compass; :func:`layout` would have
    spaced those seven evenly and moved every direction.

    A disabled item is still a segment. A gap is a dead wedge in the
    same slot, so the live directions do not slide into it.
    """
    raw = list(slots)
    if not raw:
        return []
    span = 360.0 / len(raw)
    out = []
    for i, slot in enumerate(raw):
        start = (i * span - span / 2.0) % 360.0
        if slot is None or isinstance(slot, RadialGap):
            out.append(Segment(
                index=len(out), item=DEAD_WEDGE,
                start_deg=start, span_deg=span, dead=True))
            continue
        item = item_from(slot)
        out.append(Segment(
            index=len(out), item=item, start_deg=start, span_deg=span))
    return out


# ── Which segment the pointer is in ───────────────────────────────────────────

def angle_of(dx: float, dy: float) -> float:
    """A screen-space direction as degrees clockwise from straight up.

    ``dx``/``dy`` are from the ring's centre to the pointer, in the
    widget's own coordinates — so ``dy`` grows *downward*, and that sign
    is dealt with here and nowhere else.
    """
    return math.degrees(math.atan2(float(dx), -float(dy))) % 360.0


def distance(dx: float, dy: float) -> float:
    return math.hypot(float(dx), float(dy))


def hit_test(segments: Sequence[Segment], dx: float, dy: float,
             *, dead_zone: float = DEAD_ZONE_PX) -> Optional[int]:
    """The index of the segment the pointer is in, or None.

    None means *no choice*: inside the dead zone, or no segments at all.
    A **disabled** item is still returned — the ring highlights it and
    says why it cannot be taken, which is the whole reason a disabled
    item keeps its direction. Refusing it is the caller's job, and
    :func:`chosen` is that job written down.
    """
    if not segments:
        return None
    if distance(dx, dy) <= float(dead_zone):
        return None
    angle = angle_of(dx, dy)
    for segment in segments:
        if not segment.contains_angle(angle):
            continue
        if segment.dead:
            return None
        return segment.index
    # Unreachable for a ring built by layout(), which covers the circle
    # exactly. Not an assertion: a caller may hand over segments of its
    # own, and a menu is not the place to raise.
    return None


def chosen(segments: Sequence[Segment], dx: float, dy: float,
           *, dead_zone: float = DEAD_ZONE_PX) -> Optional[RadialItem]:
    """The item a release at this point takes, or None.

    None for the dead zone *and* for a disabled item, which are
    different reasons for the same outcome: nothing happens.
    """
    index = hit_test(segments, dx, dy, dead_zone=dead_zone)
    if index is None:
        return None
    item = segments[index].item
    return item if item.enabled else None


#: How long a disabled slot's reason stays up, in milliseconds.
REASON_HOLD_MS = 1500

TAKE = 'take'
REFUSE = 'refuse'
SILENT = 'silent'
CANCEL = 'cancel'


def ring_commit(segments: Sequence[Segment], dx: float, dy: float,
                *, inner: float = INNER_RADIUS_PX) -> tuple:
    """What a flick or a release does. ``(action, item, reason)``.

    ``take`` is an enabled slot past the inner radius. ``refuse`` is a
    disabled slot: nothing is chosen, the reason is ``item.tooltip``,
    and a neighbour is not substituted. ``silent`` is a dead wedge.
    ``cancel`` is a release that has not passed the inner radius.

    The pointer must pass ``inner``. Exactly ``inner`` is still the centre.
    """
    if distance(dx, dy) <= float(inner):
        return (CANCEL, None, '')
    angle = angle_of(dx, dy)
    hit = None
    for segment in segments:
        if segment.contains_angle(angle):
            hit = segment
            break
    if hit is None or hit.dead:
        return (SILENT, None, '')
    if not hit.item.enabled:
        return (REFUSE, hit.item, str(hit.item.tooltip or ''))
    return (TAKE, hit.item, '')


# ── Where to paint ────────────────────────────────────────────────────────────

def polar(deg: float, radius: float) -> tuple:
    """``(dx, dy)`` at ``deg`` clockwise from up, ``radius`` out.

    The inverse of :func:`angle_of`, so a segment's own mid-angle can be
    turned back into the point its label sits on.
    """
    rad = math.radians(float(deg))
    return (math.sin(rad) * float(radius), -math.cos(rad) * float(radius))


def label_anchor(segment: Segment,
                 radius: float = (INNER_RADIUS_PX + OUTER_RADIUS_PX) / 2.0
                 ) -> tuple:
    """Where a segment's label goes, relative to the ring's centre."""
    return polar(segment.mid_deg, radius)
