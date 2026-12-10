"""
kenforma.ui.feature_timeline
============================
The FreeCAD / Fusion-style feature timeline for one Part — no Qt.

The left-hand feature tree is a flat build-order list with a
SolidWorks-style rollback bar (#642 + #719). That bar's ◀/▶ step,
census label, and drag-to-park stay on the tree. This module is the
other chrome: a horizontal history player.

Playhead
--------
``playhead`` is the index of the last included feature, the same
number ``Part.rollback_index`` already stores. ``None`` means idle —
every feature is built, the Fusion "end of timeline" rest position.

Node states
-----------
* ``built``    — included in the rebuild, not the playhead
* ``playhead`` — the feature the bar is parked after
* ``future``   — after the playhead; excluded from the rebuild

When idle, every node is ``built``. There is no playhead node.

History-player step (not #719 ``rollback_step``)
-----------------------------------------------
``rollback_step(-1)`` from idle parks on the *last* feature. A
history player does the opposite: idle play starts on the *first*
feature and walks forward; the last step returns to idle (all built).
``timeline_restart`` jumps to the first feature from anywhere.
``timeline_park(name=None)`` is the idle rest position a strip
scrub uses when the cursor is on the end pad.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


STATE_BUILT = 'built'
STATE_PLAYHEAD = 'playhead'
STATE_FUTURE = 'future'


@dataclass(frozen=True)
class TimelineNode:
    """One feature on the timeline, in the Part's build order."""

    name:       str
    kind:       str
    index:      int
    state:      str
    suppressed: bool = False


@dataclass(frozen=True)
class FeatureTimeline:
    """A Fusion / FreeCAD-style strip of one Part's feature tree.

    ``nodes`` are in ``Part.features`` order. ``playhead`` is the
    last included feature index, or ``None`` when the tree is idle.
    """

    part_name: str
    nodes:     tuple[TimelineNode, ...]
    playhead:  Optional[int]

    def __len__(self) -> int:
        return len(self.nodes)

    def names(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.nodes)

    def node(self, name: str) -> TimelineNode:
        for item in self.nodes:
            if item.name == name:
                return item
        raise KeyError(name)

    def playhead_name(self) -> Optional[str]:
        if self.playhead is None:
            return None
        if self.playhead < 0 or self.playhead >= len(self.nodes):
            return None
        return self.nodes[self.playhead].name

    def built_names(self) -> tuple[str, ...]:
        return tuple(
            item.name for item in self.nodes
            if item.state in (STATE_BUILT, STATE_PLAYHEAD)
        )

    def future_names(self) -> tuple[str, ...]:
        return tuple(
            item.name for item in self.nodes if item.state == STATE_FUTURE
        )

    def can_play(self) -> bool:
        """True when :func:`timeline_play_step` would move the playhead.

        Idle with at least one feature starts at the first. Parked
        anywhere, including the last feature, can still advance
        (last → idle). An empty strip cannot.
        """
        return bool(self.nodes)

    def can_restart(self) -> bool:
        """True when restart would park on the first feature from here."""
        if not self.nodes:
            return False
        return self.playhead != 0


def empty_timeline() -> FeatureTimeline:
    return FeatureTimeline(part_name='', nodes=(), playhead=None)


def feature_timeline(part) -> FeatureTimeline:
    """Read ``Part.features`` + ``rollback_index`` into a timeline.

    Does not invent a second order. The strip is the same build-order
    list the feature tree already shows; the playhead is the rollback
    bar. Unknown / missing parts become an empty timeline.
    """
    if part is None:
        return empty_timeline()
    features = list(getattr(part, 'features', ()) or ())
    raw = getattr(part, 'rollback_index', None)
    playhead: Optional[int]
    if raw is None:
        playhead = None
    else:
        try:
            playhead = int(raw)
        except (TypeError, ValueError):
            playhead = None
        else:
            if playhead < 0 or playhead >= len(features):
                playhead = None

    nodes = tuple(
        TimelineNode(
            name=getattr(node, 'name', '') or '',
            kind=getattr(node, 'kind', '') or '',
            index=index,
            state=_state_for(index, playhead),
            suppressed=bool(getattr(node, 'suppressed', False)),
        )
        for index, node in enumerate(features)
        if getattr(node, 'name', '')
    )
    return FeatureTimeline(
        part_name=getattr(part, 'name', '') or '',
        nodes=nodes,
        playhead=playhead,
    )


def timeline_scrub(timeline: FeatureTimeline, name: str) -> FeatureTimeline:
    """Park the playhead after ``name``. Raises ``KeyError`` if unknown."""
    target = timeline.node(name)
    return _with_playhead(timeline, target.index)


def timeline_park(
    timeline: FeatureTimeline, name: Optional[str],
) -> FeatureTimeline:
    """Park after ``name``, or idle (every feature built) when ``None``.

    The history-player rest position is idle — the same state a full
    ▶ walk ends on. Dragging onto the strip's end pad uses this.
    Unknown names still raise ``KeyError``.
    """
    if name is None:
        return _with_playhead(timeline, None)
    return timeline_scrub(timeline, name)


def timeline_restart(timeline: FeatureTimeline) -> FeatureTimeline:
    """Jump to the first feature. Empty stays empty."""
    if not timeline.nodes:
        return timeline
    return _with_playhead(timeline, 0)


def timeline_play_step(timeline: FeatureTimeline) -> FeatureTimeline:
    """Advance the history player one feature.

    Idle → first feature. Mid-strip → next feature. Last feature →
    idle (all built). Empty is unchanged. This is not
    ``rollback_step(-1)``, which parks idle on the last feature.
    """
    n = len(timeline.nodes)
    if n == 0:
        return timeline
    if timeline.playhead is None:
        return _with_playhead(timeline, 0)
    nxt = timeline.playhead + 1
    if nxt >= n:
        return _with_playhead(timeline, None)
    return _with_playhead(timeline, nxt)


def timeline_play_target(timeline: FeatureTimeline) -> Optional[str]:
    """Name the next play step would park after, or ``None`` if idle/empty.

    Idle with features → first name. Last feature → ``None`` (complete).
    """
    n = len(timeline.nodes)
    if n == 0:
        return None
    if timeline.playhead is None:
        return timeline.nodes[0].name
    nxt = timeline.playhead + 1
    if nxt >= n:
        return None
    return timeline.nodes[nxt].name


def _state_for(index: int, playhead: Optional[int]) -> str:
    if playhead is None:
        return STATE_BUILT
    if index < playhead:
        return STATE_BUILT
    if index == playhead:
        return STATE_PLAYHEAD
    return STATE_FUTURE


def _with_playhead(
    timeline: FeatureTimeline, playhead: Optional[int],
) -> FeatureTimeline:
    nodes = tuple(
        TimelineNode(
            name=item.name,
            kind=item.kind,
            index=item.index,
            state=_state_for(item.index, playhead),
            suppressed=item.suppressed,
        )
        for item in timeline.nodes
    )
    return FeatureTimeline(
        part_name=timeline.part_name,
        nodes=nodes,
        playhead=playhead,
    )
