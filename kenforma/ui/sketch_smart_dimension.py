"""
kenforma.ui.sketch_smart_dimension
==================================
One Smart Dimension tool for sketch parity S2a.

No Qt. The viewport edits the file: Enter writes one ``sk.constrain``
line and one undo step restores the previous bytes. Previews and live
re-solves stay in memory. Esc writes nothing (Lead ruling D2).

The pick table lives in :mod:`kenforma.ui.sketch_dimension_infer` and
the value box in :mod:`kenforma.ui.sketch_dimension_value`. This module
is the session: picks, the in-memory re-solve, and the one source edit.

Rows this slice writes use the factories on main:

* ``Sketch.length`` — ``kenforma/sketch/_sketch.py``
* ``Sketch.distance`` — same module, point–point only
* ``Sketch.angle`` — one line from +X, or two lines
* ``Sketch.radius`` — circle or arc

A circle is a radius with an ``R`` in the value box until Kernel K3
adds ``sk.diameter`` (ruling D4). Point-to-line, a parallel-line gap,
horizontal or vertical projection, and diameter name the reason and
write nothing. An over-defining commit uses the K4 ``reference=True``
form (S2c). A dragged label writes K5 ``at=``. Over-defined is a
``diagnose_sketch`` rank check — this module never calls
``redundant_constraints``.
"""

from __future__ import annotations

import ast
import math
import re
import time
from dataclasses import dataclass, field
from typing import Optional, Sequence

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint,
    _bind_entity_name, _sitting_function,
)
from kenforma.ui.sketch_dimension_infer import (
    CURVE_HIT_PX, MSG_ARC_LENGTH, MSG_ARC_LENGTH_DRIVING, MSG_ARC_LENGTH_EDIT,
    MSG_ARC_LENGTH_MEASURED, MSG_TAB_ARC_LENGTH,
    MSG_COINCIDENT, MSG_DIAMETER, MSG_ENDPOINT,
    MSG_FORCE_DRIVING, MSG_HV,
    MSG_MAKE_DRIVING, MSG_OVERDEFINE, MSG_PARALLEL,
    MSG_POINT_LINE, MSG_REACH, MSG_REFERENCE, MSG_DELIBERATE_REFERENCE,
    MSG_SPLINE, POINT_HIT_PX, TIE_PX, DimensionIntent, HoverChoice,
    HoverHit, OverlayAxis, OverlayRejected, _ANGLE_CYCLE, _ARC_CYCLE,
    _CIRCLE_CYCLE,
    _LINEAR_CYCLE, _NOGO, _kind_of, _same, _signed_degrees, choose_hover,
    commit_expression, infer, kernel_degrees, overlay_hits, resolve_wait_ms,
)
from kenforma.ui.sketch_dimension_value import (
    MSG_ANGLE, MSG_ANGLE_PARALLEL, MSG_LENGTH, MSG_NUMBER, ModuleConstant,
    ParsedValue, module_constants, parse_dimension_value,
)
from kenforma.ui.sketch_dimension_resolve import (
    _candidate, _candidate_edit, _copy_geo, _delete_entry, _entity_snap,
    _geometry, _replace_value, _request_met, _restore_entities, _si_of,
    _rewrite_constant, _solve_in_memory, dimension_entries,
    dimension_factory, drop_reference_keyword, edits_between,
    ensure_expr_units, factory_keywords, live_dimensions,
    redundant_line_from_report, set_at_keyword, would_overdefine,
)
from kenforma.ui.sketch_emit import (
    SourceEdit, _append_to_sketch, _ensure_angle_unit, _ensure_length_unit,
    _imported_names, _parse, _part_name, reserved_sketch_names,
)

MSG_NOT_ONE_LINE = (
    'That dimension is not one line of this sketch. Nothing was written.'
)
MSG_HV_ALIGNED = (
    'Horizontal and vertical are not available yet. '
    'Placing an aligned dimension.'
)

PLACING_HINT = 'Tab / Shift+Tab: next / previous variant. Esc: cancel.'
MSG_ORIENTATION_LOCKED = 'Orientation locked — right-click to unlock'
LOCK_LINE = MSG_ORIENTATION_LOCKED


def _placing_hint(intent) -> str:
    """PLACING status. The arc Tab line keeps the Shift+Tab / Esc cue."""
    extra = str(getattr(intent, 'hint', '') or '')
    if extra == MSG_TAB_ARC_LENGTH:
        return f'{MSG_TAB_ARC_LENGTH}. {PLACING_HINT}'
    return extra or PLACING_HINT


SELECT = 'select'
IDLE = 'idle'
HOVER = 'hover'
PICKED = 'picked'
PLACING = 'placing'
VALUE = 'value'

#: Value-box keys. They are not window chords, so the editor never
#: takes them (section 8).
VALUE_BOX_KEYS = (
    ('Alt+Enter', 'change the named constant everywhere'),
    ('Alt+R', 'toggle driving and reference'),
)


@dataclass
class ViewState:
    """What was already on screen. A re-solve must not move it."""

    camera: object = None
    selection: tuple = ()
    scroll: int = 0
    chip: str = ''


@dataclass
class OverdefineNotice:
    """Non-modal S2c notice. Never a dialog; never takes focus."""

    text: str = MSG_OVERDEFINE
    action: str = MSG_MAKE_DRIVING
    visible: bool = True
    focused: bool = False
    secondary: str = ''


def display_prefill(value: float, *, angle: bool) -> str:
    """The value box pre-fill, at the on-screen reading size.

    A length is two decimals (``50.00``). An angle is one (``45.0``).
    The switch is the format's own rounding, pinned by the tests.
    """
    if not math.isfinite(value):
        return ''
    if angle:
        return f'{value:.1f}'
    return f'{value:.2f}'


@dataclass
class DimensionPreview:
    """What the viewport paints while Dimension is the tool."""

    intent: DimensionIntent = field(default_factory=DimensionIntent)
    geometry: dict = field(default_factory=dict)
    hover: object = None
    picks: tuple = ()
    badge: str = ''
    label: str = ''
    anchor_uv: object = None
    pointer_px: object = None
    state: str = ''
    sketch: object = None
    #: Grey reference style (parentheses + inactive ink). Spec §6 / §7.1.
    reference: bool = False
    #: ⚠ beside the caption when the preview is a reference default.
    warning: bool = False
    #: Right-click lock. The padlock badge paints next to the kind glyph.
    locked: bool = False


def _file_units(source: str) -> tuple:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return 'mm', 'degree'
    imported = _imported_names(tree)
    length = 'mm'
    # 'um' last: a file that imports mm and um keeps reading mm, as before.
    for name in ('inch', 'mm', 'cm', 'm', 'in', 'um'):
        if name in imported:
            length = name
            break
    angle = 'degree'
    for name in ('degree', 'deg', 'radian', 'rad'):
        if name in imported:
            angle = name
            break
    return length, angle


def _imported_of(source: str) -> set:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    return set(_imported_names(tree))


class SmartDimensionSession:
    """Picks, the value box, Esc, and one-step undo. No widget."""

    def __init__(self, source: str, placed, sketch=None):
        self._source = source
        self._placed = placed
        self._sketch = sketch
        self.state = SELECT
        self.picks: list = []
        self.intent = DimensionIntent(incomplete=True)
        self.notice = ''
        self.hint = ''
        self.value_text = ''
        self.value_prefix = ''
        self.parsed = ParsedValue()
        self.geometry = _geometry(sketch)
        self._good = dict(self.geometry)
        self.view = ViewState()
        self._chip_hold: Optional[str] = None
        self.last_solve_ms = 0.0
        self.converged = True
        self._variant = ''
        self._locked = False
        self._editing = None
        self._bare = ''
        self.field_warning = ''
        self.active = False
        self.last_edit = None
        self.hover_entity = None
        self.hover_badge = ''
        self.pointer_px = None
        self._placement_uv = None
        self._as_reference = False
        self._force_driving = False
        self._saved_before_arc_length = None
        self._label_at = None
        self._predicted_overdefine = False
        self._prediction_key = None
        self._committed_call_line = None
        self.overdefine_notice = None

    @property
    def source(self) -> str:
        return self._source

    def adopt(self, source: str, sketch) -> None:
        """Re-read the editor and the sitting sketch. Nothing is written.

        Called when the value box opens and again just before commit,
        so a later dimension is not built from a copy the user undid.
        """
        if source is not None:
            self._source = source
        changed = sketch is not self._sketch
        self._sketch = sketch
        if changed and self.state != VALUE:
            self.geometry = _geometry(sketch)
            self._good = _copy_geo(self.geometry)

    def dimension_targets_match(self, preview_sketch) -> bool:
        """The preview sketch and the live dimension list agree with the file.

        A loop, an ``if``, or a helper can put a dimension in the live
        sketch that is not one top-level ``sk.constrain`` line. Editing
        then would rewrite a different line, so the edit is refused.
        """
        if preview_sketch is not self._sketch or self._sketch is None:
            self.notice = MSG_NOT_ONE_LINE
            return False
        if len(live_dimensions(self._sketch)) != len(
                dimension_entries(self._source, self._placed)):
            self.notice = MSG_NOT_ONE_LINE
            return False
        return True

    def note_view(self, *, camera=None, selection=(), scroll=0,
                  chip: str = '') -> None:
        """Remember the camera, selection, scroll, and chip already up."""
        self.view = ViewState(
            camera=camera, selection=tuple(selection),
            scroll=int(scroll), chip=chip or '')

    def start(self, selected: Sequence = ()) -> str:
        """D, while sketching. Pre-selection becomes the picks."""
        self.active = True
        self.picks = []
        self._editing = None
        self._variant = ''
        self._locked = False
        self._as_reference = False
        self._force_driving = False
        self._saved_before_arc_length = None
        self._label_at = None
        self._predicted_overdefine = False
        self._prediction_key = None
        self.overdefine_notice = None
        self.notice = ''
        self.state = IDLE
        for entity in list(selected)[:2]:
            if _kind_of(entity) in _NOGO or isinstance(entity, OverlayRejected):
                self.notice = MSG_SPLINE
                continue
            if any(_same(entity, have) for have in self.picks):
                continue
            self.picks.append(entity)
        self._refresh(None)
        return self.state

    def escape(self) -> str:
        """Section 8. Nothing is written, from any state."""
        before = self._source
        if self.state == VALUE:
            self._drop_pending()
            self.state = IDLE
        elif self.state in (PICKED, PLACING):
            self._drop_pending()
            self.state = IDLE
        elif self.state in (IDLE, HOVER):
            self._drop_pending()
            self.state = SELECT
            self.active = False
        if self._source != before:                     # pragma: no cover
            self._source = before
        return self.state

    def tab(self, *, forward: bool = True) -> DimensionIntent:
        """Cycle variants. UX ruling T2 (a), 2026-09-27.

        Tab steps forward and Shift+Tab steps backward. Both wrap.
        One variant, such as a circle before K3, stays put and does
        not set a refusal. An out-of-scope stop still names its reason.
        """
        variants = tuple(self.intent.variants)
        if len(variants) <= 1:
            return self.intent
        current = self._variant or self.intent.variant
        step = 1 if forward else -1
        if current not in variants:
            nxt = variants[0] if forward else variants[-1]
        else:
            nxt = variants[(variants.index(current) + step) % len(variants)]
        self._variant = nxt
        self._refresh(getattr(self, '_cursor', None))
        if (self.state == VALUE
                and tuple(self.intent.variants) == _ARC_CYCLE
                and not self.intent.incomplete
                and not self.intent.refusal):
            self._reprefill_value()
        self.notice = self.intent.refusal or self._reference_notice() or ''
        if self.state == VALUE and not self.intent.refusal:
            self.hint = self._reference_notice() or self.intent.hint
        return self.intent

    @property
    def locked(self) -> bool:
        """True when a placing right-click froze the current variant."""
        return bool(self._locked)

    def set_orientation_locked(self, locked: bool) -> bool:
        """Set the placing orientation lock. The value-box toggle uses this.

        Canvas right-click in VALUE still no-ops (#3357 r5). This setter
        is the box's own control, so it may lock or unlock there.
        """
        locked = bool(locked)
        if not self.picks:
            return bool(self._locked)
        if self._locked == locked:
            return self._locked
        self._locked = locked
        if self._locked:
            self._variant = self.intent.variant
            self.hint = MSG_ORIENTATION_LOCKED
            # A refusal that still applies stays in notice. B1: errors
            # outrank the held lock line (#3314 A3).
        else:
            self._variant = ''
            if self.state == PLACING:
                self.hint = _placing_hint(self.intent)
            elif self.hint == MSG_ORIENTATION_LOCKED:
                self.hint = ''
        return self._locked

    def right_click(self) -> bool:
        """Lock or unlock the variant so the cursor stops flipping it.

        No picks is a no-op: a stray click must not arm a hidden lock.
        """
        if not self.picks:
            return self._locked
        if self.state == VALUE:
            # The value box owns the click. Do not toggle lock. #3357 r5.
            return self._locked
        return self.set_orientation_locked(not self._locked)

    def clear_picks(self) -> str:
        """Drop the picks. The tool stays armed."""
        self._drop_pending()
        self.state = IDLE
        self.active = True
        return self.state

    def move(self, choice: HoverChoice, cursor=None) -> DimensionIntent:
        self._cursor = cursor
        self._note_hover(choice)
        if self.state == VALUE:
            if self._locked:
                self._apply_locked_status(refusal=choice.refusal or '')
            return self.intent
        if choice.refusal:
            self.notice = choice.refusal
        if self.state in (SELECT,):
            return self.intent
        if not self.picks:
            self.state = HOVER if choice.hit is not None else IDLE
            self._apply_hover_ghost(choice, cursor)
            return self.intent
        if not self._locked:
            # A tab choice sticks until the cursor asks for a different
            # aligned/H/V or the user unlocks. Angle quadrants follow
            # the cursor unless a tab variant is held.
            if not self._variant:
                self._refresh(cursor)
        else:
            self._refresh(cursor)
        if self.intent.refusal:
            self.notice = self.intent.refusal
        self._apply_hover_ghost(choice, cursor)
        return self.intent

    def _ghost_picks(self, choice: HoverChoice) -> list:
        """Picks plus a hovered entity that is not already picked."""
        hit = getattr(choice, 'hit', None)
        entity = hit.entity if hit is not None else None
        if entity is None:
            return list(self.picks)
        if any(_same(entity, have) for have in self.picks):
            return list(self.picks)
        return list(self.picks) + [entity]

    def _apply_hover_ghost(self, choice: HoverChoice, cursor) -> None:
        """Peach preview from hover. Does not add a pick or write.

        A line, circle, or arc ghosts on its own. A point waits for a
        second point (or a second line after one line is picked). A
        refused pair keeps the pick-only preview.
        """
        picks = self._ghost_picks(choice)
        if not picks:
            self.intent = DimensionIntent(incomplete=True)
            return
        variant = self._variant if (self._locked or self._variant) else ''
        trial = infer(picks, cursor, variant=variant)
        extra = len(picks) > len(self.picks)
        if trial.refusal == MSG_HV and (not self.picks or extra):
            trial = infer(picks, cursor, variant='aligned')
        if not self.picks:
            self.intent = trial
            return
        if trial.incomplete or trial.refusal:
            return
        self.intent = trial
        if self._is_reference_arc_length():
            self._hold_arc_length_reference()

    def press(self, choice: HoverChoice, cursor=None):
        """A click. Empty canvas places. A refused pair writes nothing."""
        self.last_edit = None
        self._cursor = cursor
        self._note_hover(choice)
        if choice.refusal and not self.picks:
            self.notice = choice.refusal
            self.state = HOVER if self.active else SELECT
            return None
        if self.state == VALUE:
            if self._can_commit():
                edit = self.commit()
                self.last_edit = edit
                if choice.hit is not None and not isinstance(edit, Refusal):
                    self.picks = [choice.hit.entity]
                    self._variant = ''
                    self._refresh(cursor)
            return None
        if not self.active:
            return None
        if choice.hit is None:
            if self.state == PLACING and not self.intent.incomplete:
                self._fallback_aligned_if_hv()
                if self.intent.refusal:
                    self.notice = self.intent.refusal
                    return None
                self._open_value()
            return None
        entity = choice.hit.entity
        if any(_same(entity, have) for have in self.picks):
            if self.state == PLACING and not self.intent.incomplete:
                self._fallback_aligned_if_hv()
                if not self.intent.refusal:
                    self._open_value()
            return None
        if len(self.picks) >= 2:
            self._fallback_aligned_if_hv()
            if self.intent.refusal:
                self.notice = self.intent.refusal
                return None
            self._open_value()
            return None
        if not self.picks:
            self.picks = [entity]
            self._variant = ''
            self._refresh(cursor)
            return None
        trial = infer(self.picks + [entity], cursor, variant=self._variant)
        if trial.refusal == MSG_HV:
            trial = infer(self.picks + [entity], None, variant='aligned')
        if (
            isinstance(entity, OverlayAxis)
            and self._first_makes_dimension()
            and trial.refusal
        ):
            # Pairing with this axis refuses (a line that already
            # lies on it). Place the dimension already in hand.
            self._fallback_aligned_if_hv()
            if not self.intent.incomplete and not self.intent.refusal:
                self._open_value()
            return None
        if trial.refusal and self._first_makes_dimension():
            # Geometry that cannot pair places the dimension already
            # in hand (a line's length), except a pair the table names.
            if trial.refusal == MSG_ENDPOINT:
                self.notice = trial.refusal
                return None
            if trial.refusal in (MSG_POINT_LINE, MSG_PARALLEL, MSG_SPLINE):
                self.notice = trial.refusal
                return None
        if trial.refusal and not self._first_makes_dimension():
            self.notice = trial.refusal
            return None
        if trial.refusal and self._first_makes_dimension():
            self._open_value()
            return None
        self.picks.append(entity)
        self._variant = ''
        self._refresh(cursor)
        return None

    def set_value(self, text: str, *, solve: bool = True) -> ParsedValue:
        """Live validation and an in-memory re-solve. The file is not written.

        ``solve=False`` parses only. The window uses that, then waits
        ``resolve_wait_ms`` before one solve for a burst of keys.
        Reference arc length is a measurement: typed input does not
        replace the displayed value or drive geometry.
        """
        before = self._source
        geometry_before = _copy_geo(self.geometry)
        sketch_before = _entity_snap(self._sketch)
        if self._is_reference_arc_length():
            text = self._measured_value_text()
        self.value_text = text
        kind = 'angle' if self.intent.angle else 'length'
        length_unit, angle_unit = _file_units(self._source)
        constants = module_constants(self._source)
        imported = _imported_of(self._source)
        self.parsed = parse_dimension_value(
            text, kind=kind, file_unit=length_unit, angle_unit=angle_unit,
            constants=constants, bare_name=self._bare, imported=imported)
        self.hint = self._reference_notice()
        if self._bare and text.strip() not in (self._bare, f'={self._bare}'):
            self.hint = f'Replaces {self._bare} here only'
        if self.parsed.reason:
            self.field_warning = self.parsed.reason
            self.notice = self.parsed.reason
            if self.hint in (MSG_REFERENCE, MSG_DELIBERATE_REFERENCE):
                self.hint = ''
            self.geometry = geometry_before
            self.converged = False
        else:
            self.field_warning = ''
            if self.parsed.note and not self.hint:
                self.hint = self.parsed.note
            if self._locked:
                self._apply_locked_status()
            else:
                self.notice = self._reference_notice()
            if solve:
                self._resolve(self.parsed)
        if self._source != before:                         # pragma: no cover
            self._source = before
        _restore_entities(self._sketch, sketch_before)
        return self.parsed

    def wheel(self, direction: int, *, shift: bool = False,
              ctrl: bool = False) -> str:
        """Step the value by 1 file unit, ×10 with Shift, ÷10 with Ctrl."""
        if self._is_reference_arc_length():
            return self.value_text
        delta = 10.0 if shift else (0.1 if ctrl else 1.0)
        if direction < 0:
            delta = -delta
        match = re.match(
            r'(\s*=?\s*)(-?\d+(?:\.\d*)?)', self.value_text or '')
        if match is None:
            return self.value_text
        number = float(match.group(2)) + delta
        self.set_value(
            f'{match.group(1)}{format_magnitude(number)}'
            f'{self.value_text[match.end():]}')
        return self.value_text

    def commit(self):
        """Enter. One line, one undo step. The tool stays active."""
        if self.state != VALUE:
            return Refusal('The value box is not open.',
                           'Place the dimension, then press Enter.')
        if self.intent.refusal:
            self.notice = self.intent.refusal
            return Refusal(self.intent.refusal)
        if self.parsed.reason or not self.parsed.written:
            self.notice = self.parsed.reason or MSG_NUMBER
            return Refusal(self.notice)
        before = self._source
        if self._editing is None:
            edit = self._emit_new()
        else:
            edit = self._emit_edit()
        if isinstance(edit, Refusal):
            self._source = before
            self.notice = edit.message
            return edit
        if edit.text != before:
            self._source = edit.text
            self._committed_call_line = getattr(edit, 'call_line', None)
        wrote_reference = (
            self._as_reference and self._predicted_overdefine is True)
        notice = OverdefineNotice(
            text=MSG_OVERDEFINE,
            action=MSG_MAKE_DRIVING,
            visible=True,
        ) if wrote_reference else None
        self._drop_pending()
        self.overdefine_notice = notice
        self.state = IDLE
        self.active = True
        return edit

    def begin_edit(self, index: int) -> Optional[str]:
        """Double-click. The box opens on the source text, not the measured number."""
        if not self._counts_match():
            self.notice = MSG_NOT_ONE_LINE
            return None
        entries = dimension_entries(self._source, self._placed)
        if index < 0 or index >= len(entries):
            self.notice = 'That dimension is not in the file.'
            return None
        entry = entries[index]
        if entry.kind == 'arc_length':
            self.notice = MSG_ARC_LENGTH_EDIT
            return None
        self._editing = entry
        self._bare = entry.value_src if entry.value_src.isidentifier() else ''
        self.intent = DimensionIntent(
            kind=entry.kind,
            factory=entry.kind,
            angle=entry.kind == 'angle',
            prefix='R' if entry.kind == 'radius' else '')
        self.value_text = entry.value_src
        self.value_prefix = self.intent.prefix
        self.state = VALUE
        self.active = True
        self.set_value(entry.value_src)
        # set_value clears hint when the text is the name itself.
        self.hint = ''
        return entry.value_src

    def alt_enter(self):
        """Change the bare constant everywhere. A number here stays local."""
        if not self._bare or self._editing is None:
            self.notice = 'Alt+Enter changes a named constant, and this value is not one.'
            return Refusal(self.notice)
        if self.parsed.reason or not self.parsed.written:
            self.notice = self.parsed.reason or MSG_NUMBER
            return Refusal(self.notice)
        before = self._source
        edit = _rewrite_constant(before, self._bare, self.parsed.written)
        if isinstance(edit, Refusal):
            self.notice = edit.message
            return edit
        self._source = edit.text
        self._drop_pending()
        self.state = IDLE
        return edit

    def alt_r(self):
        """Toggle driving / reference. Does not write the file."""
        if self.state != VALUE:
            return Refusal(
                'The value box is not open.',
                'Place the dimension, then press Alt+R.')
        if self._is_reference_arc_length():
            self._as_reference = True
            self._force_driving = False
            self.hint = MSG_ARC_LENGTH_DRIVING
            self.notice = MSG_ARC_LENGTH_DRIVING
            return Refusal(MSG_ARC_LENGTH_DRIVING)
        self._as_reference = not self._as_reference
        self._force_driving = not self._as_reference
        if self._as_reference:
            self.hint = self._reference_notice()
            self.notice = self._reference_notice()
        elif self._predicted_overdefine is True:
            self.hint = MSG_FORCE_DRIVING
            self.notice = MSG_FORCE_DRIVING
            if self.parsed.written:
                self._resolve(self.parsed)
        else:
            self.hint = ''
            self.notice = ''
            if self.parsed.written:
                self._resolve(self.parsed)
        return self._as_reference

    def move_label(self, offset=None, *, call_line=None):
        """Store a dragged ``at=`` offset. Writes only after a commit.

        ``offset`` is ``(x, y)`` length Quantities or file-unit floats.
        Omitted / ``None`` clears the placement (D1).
        """
        if call_line is not None:
            self._committed_call_line = call_line
        if offset is None:
            self._label_at = None
            return None
        self._label_at = self._normalize_at(offset)
        if self.state == VALUE or self._target_factory() is None:
            return None
        length_unit, _angle = _file_units(self._source)
        edit = set_at_keyword(
            self._source, self._label_at, length_unit,
            placed=self._placed, call_line=self._committed_call_line)
        if isinstance(edit, Refusal):
            self.notice = edit.message
            return edit
        self._source = edit.text
        self.last_edit = edit
        return edit

    def _intent_key(self):
        args = tuple(self.intent.args or ())
        picks = tuple(getattr(item, 'write_name', '') for item in self.picks)
        return (self.intent.factory, args, picks)

    def predict_overdefine(self):
        """Rank-check the driving candidate. No ``redundant_constraints``.

        ``True`` / ``False`` / ``None``. A later ``None`` or ``False``
        never overrides a computed ``True`` for the same intent.
        """
        key = self._intent_key()
        held = (
            self._predicted_overdefine is True
            and self._prediction_key == key)
        if self.intent.refusal or self.parsed.reason or not self.parsed.written:
            if held:
                return True
            self._predicted_overdefine = False
            self._prediction_key = key
            return False
        if held:
            return True
        candidate = _candidate(self._sketch, self.intent, self.parsed)
        result = would_overdefine(self._sketch, candidate)
        if result is True:
            self._predicted_overdefine = True
            self._prediction_key = key
            return True
        if self._predicted_overdefine is True and self._prediction_key == key:
            return True
        self._predicted_overdefine = result
        self._prediction_key = key
        return result

    def make_driving(self, report=None):
        """Switch the targeted reference dimension to driving. One undo step.

        ``report`` is an existing ``entity_dof`` report the UI already
        has. This does not call ``redundant_constraints``.
        """
        if self._is_reference_arc_length() or self._factory_is_arc_length():
            self.notice = MSG_ARC_LENGTH_DRIVING
            return Refusal(MSG_ARC_LENGTH_DRIVING)
        before = self._source
        edit = drop_reference_keyword(
            before, placed=self._placed,
            call_line=self._committed_call_line)
        if isinstance(edit, Refusal):
            self.notice = edit.message
            return edit
        self._source = edit.text
        self._as_reference = False
        self._committed_call_line = getattr(edit, 'call_line', None)
        self.last_edit = edit
        secondary = redundant_line_from_report(report)
        self.overdefine_notice = OverdefineNotice(
            text='Over-defined',
            action='',
            visible=bool(secondary),
            secondary=secondary,
        )
        return edit

    def delete_dimension(self, index: int):
        """Delete removes that constraint line. One undo step."""
        before = self._source
        edit = _delete_entry(before, self._placed, index)
        if isinstance(edit, Refusal):
            self.notice = edit.message
            return edit
        self._source = edit.text
        return edit

    def _note_hover(self, choice: HoverChoice) -> None:
        hit = getattr(choice, 'hit', None)
        self.hover_entity = hit.entity if hit is not None else None
        self.hover_badge = getattr(choice, 'badge', '') or ''

    def preview_state(self) -> DimensionPreview:
        """The peach preview the viewport paints. Nothing is written."""
        badge = ''
        if self._locked:
            badge = MSG_ORIENTATION_LOCKED
        elif self.state in (PLACING, VALUE) and self.intent.badge:
            badge = self.intent.badge
        elif self.hover_badge:
            badge = self.hover_badge
        if self.state == VALUE and self.value_text:
            label = f'{self.value_prefix}{self.value_text}'
        elif self.intent.incomplete or self.intent.refusal:
            label = ''
        elif self.intent.angle:
            label = f'{display_prefill(self.intent.shown_degrees, angle=True)}°'
        elif self.intent.kind == 'radius':
            label = f'R{display_prefill(self._file_magnitude(), angle=False)}'
        elif self.intent.kind == 'arc_length':
            label = (
                f'{self.intent.prefix}'
                f'{display_prefill(self._file_magnitude(), angle=False)}'
            )
        elif self.intent.kind in ('length', 'distance'):
            label = display_prefill(self._file_magnitude(), angle=False)
        else:
            label = ''
        if self._as_reference and label and not label.startswith('('):
            label = f'({label})'
        warning = self._overdefine_reference_warning()
        if warning and label and '⚠' not in label:
            label = f'{label} ⚠'
        anchor = self._placement_uv if self.state == VALUE else getattr(
            self, '_cursor', None)
        return DimensionPreview(
            intent=self.intent,
            geometry=_copy_geo(self.geometry),
            hover=self.hover_entity,
            picks=tuple(self.picks),
            badge=badge,
            label=label,
            anchor_uv=anchor,
            pointer_px=self.pointer_px,
            state=self.state,
            sketch=self._sketch if self.state == VALUE else None,
            reference=bool(self._as_reference),
            warning=warning,
            locked=bool(self._locked),
        )

    def _overdefine_reference_warning(self) -> bool:
        """⚠ only for the over-define default, not a deliberate Alt+R."""
        return bool(
            self._as_reference
            and self._predicted_overdefine is True
            and not self._force_driving
        )

    def _is_reference_arc_length(self) -> bool:
        return (
            getattr(self.intent, 'kind', '') == 'arc_length'
            or getattr(self.intent, 'factory', '') == 'arc_length'
        )

    @property
    def value_readonly(self) -> bool:
        """True when the on-canvas value is a measurement, not an edit."""
        return self._is_reference_arc_length()

    def _factory_is_arc_length(self) -> bool:
        factory = self._target_factory()
        return (
            factory is not None
            and getattr(getattr(factory, 'func', None), 'attr', '') == 'arc_length'
        )

    def _hold_arc_length_reference(self) -> None:
        """Arc length in this slice is measured, never driving."""
        if not self._is_reference_arc_length():
            return
        if self._saved_before_arc_length is None:
            self._saved_before_arc_length = (
                bool(self._as_reference), bool(self._force_driving))
        self._as_reference = True
        self._force_driving = False
        self._predicted_overdefine = False

    def _restore_after_arc_length(self) -> None:
        """Put back Alt+R / driving that arc-length had parked."""
        saved = self._saved_before_arc_length
        if saved is None:
            return
        self._as_reference, self._force_driving = saved
        self._saved_before_arc_length = None

    def _reference_notice(self) -> str:
        """Over-define fallback vs a deliberate Alt+R reference."""
        if self._is_reference_arc_length():
            if self.state == VALUE:
                return MSG_ARC_LENGTH_MEASURED
            return MSG_ARC_LENGTH
        if not self._as_reference:
            return ''
        if self._predicted_overdefine is True:
            return MSG_REFERENCE
        return MSG_DELIBERATE_REFERENCE

    def _apply_locked_status(self, *, refusal: str = '') -> None:
        """Refusal, then a still-applicable reference, then the lock line."""
        if refusal:
            self.notice = refusal
            return
        ref = self._reference_notice()
        if ref:
            self.notice = ref
            self.hint = ref
            return
        self.notice = ''
        self.hint = MSG_ORIENTATION_LOCKED

    def _file_magnitude(self) -> float:
        length_unit, _angle = _file_units(self._source)
        from kenforma.ui.sketch_emit import _M_PER_UNIT
        # sketch_emit's table has no 'um'; a micrometre file reads its
        # own unit, not millimetres.
        scale = 1e-6 if length_unit == 'um' else (
            _M_PER_UNIT.get(length_unit, 0.001) or 0.001)
        return float(self.intent.measured_si) / scale

    def _measured_value_text(self) -> str:
        """File-unit display of the current intent's measured length or angle."""
        if self.intent.angle:
            return display_prefill(self.intent.shown_degrees, angle=True)
        return display_prefill(self._file_magnitude(), angle=False)

    def _refresh_reference_prediction(self) -> None:
        if self._is_reference_arc_length():
            self._hold_arc_length_reference()
            notice = self._reference_notice()
            self.hint = notice
            if self.notice != MSG_HV_ALIGNED:
                self.notice = notice
            return
        if self._force_driving:
            self._as_reference = False
            return
        if self.predict_overdefine() is True:
            self._as_reference = True
            self.hint = MSG_REFERENCE
            if self.notice != MSG_HV_ALIGNED:
                self.notice = MSG_REFERENCE

    def _normalize_at(self, offset):
        x, y = offset[0], offset[1]
        if hasattr(x, 'to') and hasattr(y, 'to'):
            return (x, y)
        length_unit, _angle = _file_units(self._source)
        from kenforma.units import cm, ft, inch, meter, mm, um
        unit = {
            'mm': mm, 'cm': cm, 'm': meter, 'meter': meter,
            'inch': inch, 'in': inch, 'ft': ft, 'um': um,
        }.get(length_unit, mm)
        return (float(x) * unit, float(y) * unit)

    def _target_factory(self):
        return dimension_factory(
            self._source, placed=self._placed,
            call_line=self._committed_call_line)

    def _refresh(self, cursor) -> None:
        variant = self._variant if (self._variant and (self._locked or self._variant)) else ''
        if self._locked and self._variant:
            variant = self._variant
        elif self._variant and self.intent.angle is False and self._variant in _LINEAR_CYCLE:
            variant = self._variant
        elif self._variant in _ANGLE_CYCLE or self._variant in _CIRCLE_CYCLE \
                or self._variant in _LINEAR_CYCLE or self._variant in _ARC_CYCLE:
            variant = self._variant
        self.intent = infer(self.picks, cursor, variant=variant)
        if self._is_reference_arc_length():
            self._hold_arc_length_reference()
        else:
            self._restore_after_arc_length()
        if self.intent.incomplete:
            self.state = PICKED if self.picks else IDLE
        elif self.picks and self.state != VALUE:
            self.state = PLACING
            self.hint = (
                MSG_ORIENTATION_LOCKED if self._locked
                else _placing_hint(self.intent))
        self.value_prefix = self.intent.prefix

    def _fallback_aligned_if_hv(self) -> None:
        """K2 is out of scope. Place the aligned span and say so."""
        if self.intent.refusal != MSG_HV:
            return
        self._variant = 'aligned'
        self._refresh(None)
        self.notice = MSG_HV_ALIGNED

    def _reprefill_value(self) -> None:
        """Refresh the box from the current variant. Does not write."""
        self.value_text = self._measured_value_text()
        self.value_prefix = self.intent.prefix
        self.set_value(self.value_text, solve=False)
        if self._is_reference_arc_length():
            self._hold_arc_length_reference()
        self._refresh_reference_prediction()

    def _open_value(self) -> None:
        self._fallback_aligned_if_hv()
        if self.intent.refusal or self.intent.incomplete:
            self.notice = self.intent.refusal or self.notice
            return
        self._placement_uv = getattr(self, '_cursor', None)
        self._editing = None
        self._bare = ''
        self.state = VALUE
        self.field_warning = ''
        held = self.notice
        self._reprefill_value()
        if not self._as_reference:
            self.set_value(self.value_text, solve=True)
        if held == MSG_HV_ALIGNED:
            self.notice = held
        elif self._as_reference:
            self.notice = self._reference_notice()
            self.hint = self._reference_notice()

    def _drop_pending(self) -> None:
        self.picks = []
        self.intent = DimensionIntent(incomplete=True)
        self.value_text = ''
        self.value_prefix = ''
        self.parsed = ParsedValue()
        self.hint = ''
        self.notice = ''
        self.field_warning = ''
        self._editing = None
        self._bare = ''
        self._variant = ''
        self._locked = False
        self._as_reference = False
        self._force_driving = False
        self._saved_before_arc_length = None
        self._label_at = None
        self._predicted_overdefine = False
        self._prediction_key = None
        self.overdefine_notice = None
        if self._chip_hold is not None:
            self.view.chip = self._chip_hold
            self._chip_hold = None

    def _first_makes_dimension(self) -> bool:
        if len(self.picks) != 1:
            return False
        entity = self.picks[0]
        return isinstance(entity, (OverlayLine, OverlayCircle))

    def _can_commit(self) -> bool:
        return (self.state == VALUE and not self.intent.refusal
                and not self.parsed.reason and bool(self.parsed.written))

    def _counts_match(self) -> bool:
        """True when there is no live sketch, or it lists the file's lines.

        No live sketch means a source-only edit. A live sketch with a
        different count (a loop, an ``if``, a helper) must not be edited.
        """
        if self._sketch is None:
            return True
        return len(live_dimensions(self._sketch)) == len(
            dimension_entries(self._source, self._placed))

    def _resolve(self, parsed: ParsedValue) -> None:
        if self._as_reference or self._is_reference_arc_length():
            self.converged = True
            return
        if self._sketch is None:
            self.converged = True
            return
        if self._editing is not None and not self._counts_match():
            self.notice = MSG_NOT_ONE_LINE
            return
        old = None
        if self._editing is not None:
            candidate, old = _candidate_edit(
                self._sketch, self._editing, parsed, self.intent)
        else:
            candidate = _candidate(self._sketch, self.intent, parsed)
        if candidate is None:
            return
        result, elapsed = _solve_in_memory(
            self._sketch, candidate, replace=old)
        self.last_solve_ms = elapsed
        points = {
            name: (float(xy[0]), float(xy[1]))
            for name, xy in ((getattr(result, 'positions', None) or {})).items()
        } if result is not None else {}
        if _request_met(self.intent, parsed, candidate, points, result):
            radii = dict(self._good.get('radii') or {})
            if self.intent.kind == 'radius' and self.intent.args:
                target = _si_of(parsed.quantity, 'length')
                if target is not None:
                    radii[self.intent.args[0]] = target
            elif self._editing is not None and self._editing.kind == 'radius':
                target = _si_of(parsed.quantity, 'length')
                if target is not None and getattr(candidate.lhs, 'name', ''):
                    radii[candidate.lhs.name] = target
            self.geometry = {'points': points, 'radii': radii}
            self._good = _copy_geo(self.geometry)
            self.converged = True
            if self._chip_hold is not None:
                self.view.chip = self._chip_hold
                self._chip_hold = None
            self.field_warning = ''
            return
        self.geometry = _copy_geo(self._good)
        self.converged = False
        self.field_warning = MSG_REACH
        self.notice = MSG_REACH
        if self._chip_hold is None:
            self._chip_hold = self.view.chip
        self.view.chip = MSG_REACH

    def _emit_new(self):
        length_unit, angle_unit = _file_units(self._source)
        if not self._force_driving:
            key = self._intent_key()
            if not (
                self._predicted_overdefine is True
                and self._prediction_key == key
            ):
                self._refresh_reference_prediction()
            elif self._predicted_overdefine is True:
                self._as_reference = True
        expr = commit_expression(self.parsed, self.intent, angle_unit)
        if self._is_reference_arc_length():
            self._hold_arc_length_reference()
        keywords = factory_keywords(
            reference=self._as_reference,
            label_at=self._label_at,
            length_unit=length_unit,
        )
        call = (
            f"sk.constrain(sk.{self.intent.factory}"
            f"({', '.join(self.intent.args)}{keywords}) == {expr})"
        )
        tree = _parse(self._source)
        if isinstance(tree, Refusal):
            return tree
        part = _part_name(tree)
        if part is None:
            return Refusal(
                'This file has no Part to add a dimension to.',
                'Dimensions belong in the part file.')
        source = self._source
        if self.intent.angle:
            _unit, source, tree = _ensure_angle_unit(source, tree)
        else:
            _unit, source, tree = _ensure_length_unit(source, tree)
        source = ensure_expr_units(source, expr)
        tree = _parse(source)
        if isinstance(tree, Refusal):
            return tree
        target = _sitting_function(tree, part, self._placed)
        if target is None:
            if getattr(self._placed, 'sketch_lineno', 0) or getattr(
                    self._placed, 'sketch_function', ''):
                from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
                return Refusal(SITTING_GONE, SITTING_GONE_FIX)
            return Refusal(
                'This plane has no sketch with geometry on it yet.',
                'Draw on the overlay first, then dimension it.')
        used = reserved_sketch_names(source, target)
        for entity in self.intent.picks:
            if getattr(entity, 'write_name', ''):
                continue
            bound = _bind_entity_name(source, target, entity, used)
            name = bound[0]
            if isinstance(name, Refusal):
                return name
            source, target, used = bound[1], bound[2], bound[3]
        text, call_line = _append_to_sketch(source, target, [call])
        where = getattr(self._placed, 'identifier', '') or 'the plane'
        return SourceEdit(
            text=text, call_line=call_line,
            summary=f'Dimensioned {self.intent.factory} on {where}.',
            edits=edits_between(self._source, text),
            base=self._source)

    def _emit_edit(self):
        # The box is the source expression, so Enter writes that
        # expression. A new dimension is the one that converts a
        # quadrant reading into the kernel angle.
        return _replace_value(
            self._source, self._placed, self._editing, self.parsed.written)


def dimension_status_text(session) -> str:
    """Status-bar line. Refusal / field_warning, then lock, then hint."""
    warning = getattr(session, 'field_warning', '') or ''
    if warning:
        return str(warning)
    notice = getattr(session, 'notice', '') or ''
    if notice:
        return str(notice)
    if getattr(session, 'locked', False) or getattr(session, '_locked', False):
        return LOCK_LINE
    return str(getattr(session, 'hint', '') or '')


def value_box_tooltip(session) -> str:
    """Tooltip on the on-canvas value box.

    A field warning owns the tooltip (same order as the status bar).
    Reference arc length is a measurement, so the box names that
    rather than inviting an edit. Otherwise a locked orientation
    names the lock line, so the lock state is on the box and not
    only in the status bar (#3421). Placement already opens this
    box (``_open_value``); the tooltip is the missing lock
    explanation on that widget.
    """
    warning = getattr(session, 'field_warning', '') or ''
    if warning:
        return str(warning)
    is_arc_length = getattr(session, '_is_reference_arc_length', None)
    if callable(is_arc_length) and is_arc_length():
        return MSG_ARC_LENGTH_MEASURED
    if getattr(session, 'locked', False) or getattr(session, '_locked', False):
        return LOCK_LINE
    return ''


def lock_badge_hover_tooltip(session, hover_px) -> str:
    """Tooltip when the pointer is over the painted padlock.

    The badge is at last ``pointer_px`` +30/+8. Hit-test that painted
    rect so a hover names the lock / right-click unlock (#3421 item 4).
    """
    if session is None:
        return ''
    if not (getattr(session, 'locked', False) or getattr(session, '_locked', False)):
        return ''
    point = getattr(session, 'pointer_px', None)
    from kenforma.ui.sketch_dimension_paint import lock_badge_contains
    if lock_badge_contains(point, hover_px):
        return LOCK_LINE
    return ''


__all__ = [
    'CURVE_HIT_PX', 'HOVER', 'IDLE', 'MSG_ANGLE', 'MSG_ANGLE_PARALLEL',
    'MSG_COINCIDENT', 'MSG_DIAMETER', 'MSG_ENDPOINT', 'MSG_HV', 'MSG_LENGTH',
    'MSG_FORCE_DRIVING', 'MSG_MAKE_DRIVING',
    'MSG_NUMBER', 'MSG_OVERDEFINE', 'MSG_PARALLEL',
    'MSG_POINT_LINE', 'MSG_REACH', 'MSG_REFERENCE',
    'MSG_DELIBERATE_REFERENCE', 'MSG_SPLINE',
    'MSG_NOT_ONE_LINE', 'MSG_HV_ALIGNED', 'LOCK_LINE',
    'MSG_ORIENTATION_LOCKED',
    'PICKED', 'PLACING', 'PLACING_HINT', 'POINT_HIT_PX', 'SELECT',
    'TIE_PX', 'VALUE', 'VALUE_BOX_KEYS',
    'DimensionIntent', 'DimensionPreview', 'HoverChoice', 'HoverHit',
    'ModuleConstant', 'OverdefineNotice', 'display_prefill',
    'OverlayAxis', 'OverlayRejected', 'ParsedValue', 'SmartDimensionSession',
    'ViewState', 'choose_hover', 'commit_expression', 'dimension_entries',
    'dimension_status_text', 'lock_badge_hover_tooltip',
    'value_box_tooltip',
    'infer', 'kernel_degrees', 'module_constants', 'overlay_hits',
    'parse_dimension_value', 'resolve_wait_ms',
]
