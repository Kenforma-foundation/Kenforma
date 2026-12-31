"""
kenforma.ui._mw_sketch_tools
============================
Interactive 2D sketcher tools, smart dimensioning, transforms, and
sketch-on-plane lifecycle mixin for :class:`KenformaMainWindow`.

Extracted from :mod:`kenforma.ui.mainwindow` to keep the primary window
module well below the repository file-size ceiling with zero behavioral
change.
"""

from __future__ import annotations

import time

try:
    from PyQt6.QtWidgets import QApplication, QLabel, QToolBar
    from PyQt6.QtCore import Qt, QTimer
except ImportError:
    raise ImportError("PyQt6 required — pip install PyQt6 PyQt6-QScintilla")


class _SketchToolsMixin:
    """Interactive 2D sketcher tools and session lifecycle for KenformaMainWindow."""

    def _set_sketch_flyout_tool(self, family: str) -> None:
        from kenforma.ui.sketch_flyouts import resolve_family
        if family == 'arc':
            viewport = getattr(self, '_viewport', None)
            session = (
                getattr(viewport, '_draw_session', None)
                if viewport is not None else None)
            toggle = getattr(session, 'toggle_chain_arc', None)
            if callable(toggle) and toggle():
                show = getattr(viewport, '_show_sketch_draft', None)
                if callable(show):
                    show(getattr(session, 'draft', None))
                hint = getattr(session, 'status_hint', '') or ''
                if hint:
                    self._statusbar.show_message(hint)
                return
        self._set_sketch_tool(
            resolve_family(family, self._settings(), letter=True))

    def _set_sketch_tool(self, tool: str) -> None:
        """Pin the left-button gesture to line/circle, arc, rectangle, polygon, slot, spline, or ellipse."""
        from kenforma.ui.sketch_draw import (
            TOOL_ARC, TOOL_CENTER_RECTANGLE, TOOL_CENTER_SLOT, TOOL_CENTERLINE,
            TOOL_CIRCLE, TOOL_DYNAMIC_MIRROR, TOOL_ELLIPSE, TOOL_LINE,
            TOOL_POINT, TOOL_POLYGON, TOOL_RECTANGLE, TOOL_REGULAR_POLYGON,
            TOOL_SELECT, TOOL_SLOT, TOOL_SPLINE, TOOL_TEXT,
        )
        from kenforma.ui.sketch_flyouts import remember, sync_sketch_toolbar

        if getattr(self._viewport, 'set_sketch_tool', None) is None:
            return
        if tool == TOOL_DYNAMIC_MIRROR:
            session = self._dynamic_mirror_session()
            if session.armed:
                session.disarm()
                self._sync_dynamic_mirror_overlay()
                remember(TOOL_SELECT, self._settings())
                self._shape_reset_length()
                self._leave_smart_dimension_ui()
                self._viewport.set_sketch_tool(TOOL_SELECT)
                self._refresh_sketch_on_plane_actions()
                sync_sketch_toolbar(self)
                from kenforma.ui.sketch_dynamic_mirror import STATUS_ENDED
                self._statusbar.show_message(STATUS_ENDED)
                return
        remember(tool, self._settings())
        self._shape_reset_length()
        self._leave_smart_dimension_ui()
        self._viewport.set_sketch_tool(tool)
        from kenforma.ui.sketch_draw import TRANSFORM_TOOLS
        session = getattr(self._viewport, '_draw_session', None)
        if session is not None and tool in TRANSFORM_TOOLS:
            session.selection = self._sketch_delete_targets()
        self._refresh_sketch_on_plane_actions()
        sync_sketch_toolbar(self)
        # sketch_tool stays the draw gesture; constraint kind is cleared
        # inside set_sketch_tool so auto remains the default path.
        if tool == TOOL_SELECT:
            self._statusbar.show_message('Select. The sketch stays up.')
        elif tool == TOOL_ARC:
            self._statusbar.show_message(
                'Arc: click-drag from the centre to the start, then '
                'click the end. Esc cancels.')
        elif tool == TOOL_LINE:
            self._statusbar.show_message(
                'Line: click-click or drag. Type a length and Enter. '
                'Esc or double-click ends the chain.')
        elif tool == TOOL_POINT:
            self._statusbar.show_message(
                'Point: click to place a sketch point. Esc ends.')
        elif tool == TOOL_CENTERLINE:
            self._statusbar.show_message(
                'Centerline: click-click or drag a construction line. '
                'Type a length and Enter. Esc or double-click ends the chain.')
        elif tool == TOOL_CIRCLE:
            self._statusbar.show_message(
                'Circle: click the centre, then click the radius. '
                'Esc cancels.')
        elif tool == TOOL_RECTANGLE:
            self._statusbar.show_message(
                'Rectangle: click-drag a corner to the opposite corner. '
                'Esc cancels.')
        elif tool == TOOL_CENTER_RECTANGLE:
            self._statusbar.show_message(
                'Center rectangle: click the centre, then a corner. '
                'Type a length for a square. Esc cancels.')
        elif tool == TOOL_POLYGON:
            self._statusbar.show_message(
                'Polygon: click three or more vertices, then click the '
                'first again to close. Esc cancels.')
        elif tool == TOOL_REGULAR_POLYGON:
            self._statusbar.show_message(
                'Regular polygon: click the centre, then a vertex or side. '
                'Type 3–32 for sides. Tab toggles inscribed/circumscribed. '
                'Type . then a length and Enter for the radius. Esc cancels.')
        elif tool == TOOL_SLOT:
            self._statusbar.show_message(
                'Slot: click-drag the two centres, then click off the '
                'centre-line for the half-width. Type the width and Enter. '
                'Esc cancels.')
        elif tool == TOOL_CENTER_SLOT:
            self._statusbar.show_message(
                'Centre-point slot: click the centre, then one end, then '
                'the half-width. Type a length and Enter. Esc cancels.')
        elif tool == TOOL_SPLINE:
            self._statusbar.show_message(
                'Spline: click interpolation points, then click the '
                'last again to finish or the first to close. Esc cancels.')
        elif tool == TOOL_ELLIPSE:
            self._statusbar.show_message(
                'Ellipse: click-drag from the centre to the major-axis '
                'end, then click off the axis for the half-width. Esc cancels.')
        elif tool == 'convert_entities':
            from kenforma.ui.sketch_convert import STATUS_CONVERT
            self._statusbar.show_message(STATUS_CONVERT)
            self._start_sketch_convert(require_selection=False)
        elif tool == 'close_to_model':
            from kenforma.ui.sketch_close_to_model import STATUS_CLOSE
            self._statusbar.show_message(STATUS_CLOSE)
            self._start_sketch_close_to_model(require_selection=False)
        elif tool == 'infinite_line':
            from kenforma.ui.sketch_flyouts import STATUS_INFINITE_LINE
            self._statusbar.show_message(STATUS_INFINITE_LINE)
        elif tool == TOOL_TEXT:
            from kenforma.ui.sketch_flyouts import STATUS_TEXT
            self._statusbar.show_message(STATUS_TEXT)
        elif tool == TOOL_DYNAMIC_MIRROR:
            from kenforma.ui.sketch_dynamic_mirror import STATUS_PICK
            self._statusbar.show_message(STATUS_PICK)
        else:
            from kenforma.ui.sketch_flyouts import tool_status_hint
            self._statusbar.show_message(tool_status_hint(tool) or (
                'Line / circle: drag a line, or click-radius a circle. '
                'Esc cancels.'))

    def _dynamic_mirror_session(self):
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            raise RuntimeError('Dynamic Mirror needs a viewport.')
        return viewport.dynamic_mirror_session()

    def _sync_dynamic_mirror_overlay(self) -> None:
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        overlay = viewport._sketch_overlay()
        if overlay is None:
            return
        session = getattr(viewport, '_dynamic_mirror', None)
        setter = getattr(overlay, 'set_dynamic_mirror_axis', None)
        if setter is not None:
            setter(None if session is None else session.axis)
        from kenforma.ui.sketch_flyouts import sync_sketch_toolbar
        sync_sketch_toolbar(self)
        self._refresh_sketch_on_plane_actions()

    def _pick_dynamic_mirror_axis(self, entity) -> None:
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_dynamic_mirror import STATUS_ARMED
        from kenforma.ui.sketch_draw import TOOL_LINE
        from kenforma.ui.sketch_flyouts import sync_sketch_toolbar

        result = self._dynamic_mirror_session().arm(entity)
        if isinstance(result, Refusal):
            self._statusbar.show_error(str(result))
            return
        self._sync_dynamic_mirror_overlay()
        self._viewport.set_sketch_tool(TOOL_LINE)
        self._refresh_sketch_on_plane_actions()
        sync_sketch_toolbar(self)
        self._statusbar.show_message(STATUS_ARMED)

    def _shape_type_digit(self, digit: int) -> bool:
        """Type a regular-polygon side count. True when the tool ate it."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None or getattr(viewport, 'sketch_tool', '') != (
                'regular_polygon'):
            return False
        session = getattr(viewport, '_draw_session', None)
        typer = getattr(session, 'type_digit', None)
        if not callable(typer):
            return False
        self._shape_reset_length()
        draft = typer(digit)
        show = getattr(viewport, '_show_sketch_draft', None)
        if callable(show):
            show(draft)
        n = getattr(session, 'n_sides', digit)
        form = 'inscribed' if getattr(session, 'inscribed', True) else (
            'circumscribed')
        self._statusbar.show_message(
            f'Regular polygon: {n} sides, {form}. Tab toggles the circle.')
        return True

    def _shape_toggle_inscribed(self) -> bool:
        """Tab: inscribed ↔ circumscribed on the regular polygon."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None or getattr(viewport, 'sketch_tool', '') != (
                'regular_polygon'):
            return False
        session = getattr(viewport, '_draw_session', None)
        toggle = getattr(session, 'toggle_inscribed', None)
        if not callable(toggle):
            return False
        draft = toggle()
        show = getattr(viewport, '_show_sketch_draft', None)
        if callable(show):
            show(draft)
        form = 'inscribed' if getattr(session, 'inscribed', True) else (
            'circumscribed')
        n = getattr(session, 'n_sides', 6)
        self._statusbar.show_message(
            f'Regular polygon: {n} sides, {form}.')
        return True

    def _shape_reset_length(self) -> None:
        self._shape_length_buf = ''
        self._shape_length_mode = False

    def _shape_length_stage(self) -> bool:
        session = getattr(getattr(self, '_viewport', None), '_draw_session', None)
        return bool(session is not None and getattr(session, 'length_stage', False))

    def _shape_begin_length(self) -> bool:
        """``.`` starts a typed length so polygon digits stay N."""
        from kenforma.ui.sketch_draw import TYPED_LENGTH_TOOLS, TYPED_TRANSFORM_TOOLS

        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return False
        tool = getattr(viewport, 'sketch_tool', '')
        if tool not in TYPED_LENGTH_TOOLS and tool not in TYPED_TRANSFORM_TOOLS:
            return False
        if not self._shape_length_stage():
            return False
        already = bool(getattr(self, '_shape_length_mode', False))
        self._shape_length_mode = True
        buf = getattr(self, '_shape_length_buf', '') or ''
        if already and '.' not in buf:
            self._shape_length_buf = buf + '.'
        self._shape_show_length()
        return True

    def _shape_type_length_digit(self, digit: int) -> bool:
        """Append a typed length digit. False when digits still mean N."""
        from kenforma.ui.sketch_draw import TYPED_LENGTH_TOOLS, TYPED_TRANSFORM_TOOLS

        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return False
        tool = getattr(viewport, 'sketch_tool', '')
        mode = bool(getattr(self, '_shape_length_mode', False))
        if tool == 'regular_polygon':
            if not mode:
                return False
        elif tool in TYPED_LENGTH_TOOLS or tool in TYPED_TRANSFORM_TOOLS:
            if not self._shape_length_stage():
                return False
            self._shape_length_mode = True
        else:
            return False
        try:
            d = int(digit)
        except (TypeError, ValueError):
            return False
        if d < 0 or d > 9:
            return False
        buf = getattr(self, '_shape_length_buf', '') or ''
        self._shape_length_buf = buf + str(d)
        self._shape_show_length()
        return True

    def _shape_show_length(self) -> None:
        unit = self._file_length_unit()
        buf = getattr(self, '_shape_length_buf', '') or ''
        self._statusbar.show_message(f'Type a length ({unit}): {buf}')

    def _shape_commit_length(self) -> bool:
        """Enter: file-unit buffer → SI → ``apply_number`` → sketchDrawn."""
        import math

        from kenforma.ui.sketch_draw import TOOL_ROTATE, TOOL_SCALE
        from kenforma.ui.sketch_emit import _M_PER_UNIT, _RAD_PER_UNIT

        buf = getattr(self, '_shape_length_buf', '') or ''
        if not buf:
            return False
        viewport = getattr(self, '_viewport', None)
        session = getattr(viewport, '_draw_session', None) if viewport else None
        apply = getattr(session, 'apply_number', None)
        if not callable(apply):
            return False
        try:
            value = float(buf)
        except ValueError:
            return False
        if not math.isfinite(value):
            return False
        tool = getattr(viewport, 'sketch_tool', '') if viewport else ''
        if tool == TOOL_SCALE:
            stroke = apply(value)
        elif tool == TOOL_ROTATE:
            angle_unit = self._file_angle_unit() if hasattr(
                self, '_file_angle_unit') else 'degree'
            scale = _RAD_PER_UNIT.get(angle_unit, math.pi / 180.0)
            stroke = apply(value * scale)
        else:
            unit = self._file_length_unit()
            scale = _M_PER_UNIT.get(unit, 0.001)
            stroke = apply(value * scale)
        self._shape_reset_length()
        if stroke is not None:
            kind = getattr(stroke, 'kind', '')
            if kind in ('line', 'centerline'):
                # Typed end is the computed coordinate, not the last
                # mouse-release snap (that click only started the chain).
                viewport._snap_end_target = None
                viewport._snap_skip_end = True
            if bool(getattr(self, '_create_dimension', False)):
                self._typed_length_pending = buf
            viewport.sketchDrawn.emit(stroke)
        else:
            show = getattr(viewport, '_show_sketch_draft', None)
            if callable(show):
                show(getattr(session, 'draft', None))
        return True

    def _refresh_overlay_lines(self) -> None:
        """Re-read the sitting sketch's lines from the file (and the run)."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_constraint import (
            attach_sketch_geometry, overlay_entities,
        )

        if getattr(self._viewport, 'set_overlay_lines', None) is None:
            return
        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._viewport.set_overlay_lines(())
            self._viewport._overlay_source = None
            return
        source = self._editor.text()
        got = overlay_entities(source, placed)
        if isinstance(got, Refusal):
            self._viewport.set_overlay_lines(())
            self._viewport._overlay_source = None
            return
        self._viewport.set_overlay_lines(
            attach_sketch_geometry(got, self._sitting_live_sketch()))
        self._viewport._overlay_source = source
        overlay = self._viewport._sketch_overlay()
        if overlay is not None:
            session = getattr(self._viewport, '_dynamic_mirror', None)
            setter = getattr(overlay, 'set_dynamic_mirror_axis', None)
            if setter is not None:
                setter(None if session is None else session.axis)

    def _sitting_feature_pin(self):
        """The #3378 sitting FeatureNode, or None.

        Identity is assignment lineno on the placed plane
        (``pin_placed``), never the last sketch on the part (#3373).
        """
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return None
        return getattr(viewport, '_sitting_feature', None)

    def _sitting_live_sketch(self):
        """The sitting sketch on the running part, or None.

        Overlay lines come from the file; the live sketch only fills
        UV for named constants the AST cannot evaluate. Attach uses
        this object, resolved through ``_sitting_feature_pin``. A
        miss — pinned or not — is None. Never the last sketch on
        the part (#3373).
        """
        from kenforma.ui.sketch_dof import sitting_sketch

        part = getattr(self, '_last_part', None)
        viewport = getattr(self, '_viewport', None)
        if part is None or viewport is None:
            return None
        placed = getattr(viewport, 'sketch_plane', None)
        if placed is None:
            return None
        return sitting_sketch(
            part, placed, feature=self._sitting_feature_pin())

    def _set_sketch_constraint_kind(self, kind: str) -> None:
        """Apply ``kind`` to the selection, or pick the missing entities."""
        from kenforma.ui.sketch_constraint import (
            CONSTRAINT_KINDS, prompt_for, take_for,
        )
        from kenforma.ui.sketch_entity_feedback import TIP_NOT_IN_BUILD

        if kind not in CONSTRAINT_KINDS:
            self._statusbar.show_message(TIP_NOT_IN_BUILD)
            return

        mate_on = bool(getattr(self, '_mate', None) and self._mate.active)
        if mate_on:
            self._statusbar.show_error(
                'Mate mode owns the click. Leave mate mode to constrain '
                'a sketch.')
            return
        self._leave_smart_dimension_ui()
        self._refresh_overlay_lines()
        selected = list(getattr(self._viewport, 'selected_overlay_lines', ()) or ())
        taken = take_for(kind, selected)
        if taken is not None:
            if getattr(self._viewport, 'set_trim_kind', None):
                self._viewport.set_trim_kind(None)
            self._write_sketch_constraint(kind, taken)
            return
        if getattr(self._viewport, 'set_constraint_kind', None) is None:
            return
        self._viewport.set_constraint_kind(kind)
        self._refresh_sketch_on_plane_actions()
        self._statusbar.show_message(
            prompt_for(kind, len(getattr(self._viewport, 'constraint_picks', ()))))

    def _on_sketch_constrained(self, payload) -> None:
        """A finished overlay pick — write it, or show why not."""
        from kenforma.ui.picking import Refusal

        if isinstance(payload, Refusal):
            self._statusbar.show_error(str(payload))
            return
        if not payload or len(payload) != 2:
            return
        kind, picks = payload
        self._write_sketch_constraint(kind, picks)

    def _write_sketch_constraint(self, kind, selected) -> None:
        """Write ``kind`` on ``selected`` into the buffer."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_constraint import apply_constraint

        placed = getattr(self._viewport, 'sketch_plane', None)
        edit = apply_constraint(self._editor.text(), placed, kind, selected)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        # Already-fixed Fix (and any other no-op SourceEdit) must not
        # dirty the title, push undo, or re-run — the buffer is unchanged.
        if getattr(edit, 'text', None) == self._editor.text():
            self._statusbar.show_message(edit.summary)
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Constraint'):
            return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(edit.summary)
        if getattr(self._viewport, 'set_constraint_kind', None):
            self._viewport.set_constraint_kind(None)
        if getattr(self._viewport, 'set_selected_overlay_lines', None):
            self._viewport.set_selected_overlay_lines(())
        self._refresh_overlay_lines()
        self._refresh_sketch_on_plane_actions()
        note_constraint = getattr(self._viewport, 'note_dof_constraint', None)
        if note_constraint is not None:
            note_constraint()
        self._run_now_after_sketch_edit()

    def _leave_smart_dimension_ui(self) -> None:
        """Drop Dimension so another sketch tool can take the click."""
        self._stop_dimension_resolve()
        session = getattr(self, '_smart_session', None)
        if session is not None and hasattr(session, 'escape'):
            session.escape()
        viewport = getattr(self, '_viewport', None)
        if viewport is not None:
            if getattr(viewport, 'set_smart_dimension', None):
                viewport.set_smart_dimension(False)
            viewport._smart_session = None
        box = getattr(self, '_dimension_value', None)
        if box is not None:
            box.hide()
        prefix = getattr(self, '_dimension_prefix', None)
        if prefix is not None:
            prefix.hide()
        lock = getattr(self, '_dimension_lock', None)
        if lock is not None:
            lock.hide()
        self._smart_session = None
        self._hide_overdefine_notice()
        self._push_dimension_preview()

    def _start_smart_dimension(self, entity=None) -> bool:
        """D, or View ▸ Sketch on Plane ▸ Dimension. False with no plane.

        ``entity`` is the right-clicked overlay item and becomes the
        first Smart Dimension pick when the entity menu starts it.
        """
        from kenforma.ui.primary_chrome import CHORD_SKETCH_TOOLS
        from kenforma.ui.sketch_smart_dimension import SmartDimensionSession

        viewport = getattr(self, '_viewport', None)
        placed = getattr(viewport, 'sketch_plane', None) if viewport else None
        if placed is None or getattr(viewport, 'set_smart_dimension', None) is None:
            return False
        if getattr(viewport, 'set_sketch_plane_picking', None) is not None:
            viewport.set_sketch_plane_picking(False)
        self._refresh_overlay_lines()
        selected = list(getattr(viewport, 'selected_overlay_lines', ()) or ())
        if entity is True or entity is False:
            entity = None
        if entity is not None:
            key = getattr(entity, 'key', None)
            selected = [entity] + [
                item for item in selected
                if key is None or getattr(item, 'key', None) != key
            ]
        session = SmartDimensionSession(
            self._editor.text(), placed, self._sitting_live_sketch())
        self._note_dimension_view(session, selected)
        session.start(selected)
        self._smart_session = session
        viewport._smart_session = session
        viewport._smart_dimension_handler = self._smart_dimension_pointer
        viewport.set_smart_dimension(True)
        self._sync_dimension_box()
        self._refresh_sketch_on_plane_actions()
        self._statusbar.show_message(
            f'Dimension ({CHORD_SKETCH_TOOLS}). Esc leaves the tool.')
        self._show_dimension_status()
        return True

    def _note_dimension_view(self, session, selected) -> None:
        """Camera, selection, scroll, and chip already on screen."""
        scroll = 0
        bar = getattr(self._editor, 'verticalScrollBar', None)
        if callable(bar):
            try:
                scroll = int(bar().value())
            except (AttributeError, RuntimeError, TypeError, ValueError):
                scroll = 0
        camera = None
        gl = getattr(self._viewport, '_gl_widget', None)
        if gl is not None:
            camera = getattr(gl, '_camera', None)
        chip = str(getattr(self, '_sketch_chip', '') or '')
        session.note_view(
            camera=camera, selection=tuple(selected),
            scroll=scroll, chip=chip)

    def _smart_dimension_pointer(self, phase: str, event) -> None:
        import math

        from kenforma.ui.sketch_draw import uv_at_pixel
        from kenforma.ui.sketch_dimension_infer import (
            nogo_entities, px_per_m_from_steps,
        )
        from kenforma.ui.sketch_smart_dimension import choose_hover, overlay_hits

        session = getattr(self, '_smart_session', None)
        viewport = getattr(self, '_viewport', None)
        if session is None or viewport is None:
            return
        if phase != 'move':
            session.adopt(self._editor.text(), self._sitting_live_sketch())
        uv = viewport._uv_at_event(event)
        px_per_m = 0.0
        if uv is not None:
            placed = getattr(viewport, 'sketch_plane', None)
            frame = getattr(placed, 'frame', None)
            gl = getattr(viewport, '_gl_widget', None)
            camera = getattr(gl, '_camera', None) if gl is not None else None
            try:
                pos = event.position()
                width = float(gl.width())
                height = float(gl.height())
                eye = camera.position()
                target = camera.target
                fov = float(camera.fov)
                right = uv_at_pixel(
                    float(pos.x()) + 1.0, float(pos.y()),
                    width, height, eye, target, fov, frame)
                down = uv_at_pixel(
                    float(pos.x()), float(pos.y()) + 1.0,
                    width, height, eye, target, fov, frame)
                step_x = math.hypot(right[0] - uv[0], right[1] - uv[1])
                step_y = math.hypot(down[0] - uv[0], down[1] - uv[1])
                px_per_m = px_per_m_from_steps(step_x, step_y)
            except (AttributeError, RuntimeError, TypeError, ValueError):
                px_per_m = 0.0
            if not px_per_m:
                # Same 1 px/mm fallback as entity hover so a ghost can
                # infer when the camera step is not ready.
                px_per_m = viewport._sketch_px_per_m(uv)
        entities = list(getattr(viewport, 'overlay_entities', ()) or ())
        entities.extend(nogo_entities(self._sitting_live_sketch()))
        hits = overlay_hits(entities, uv, px_per_m)
        choice = choose_hover(
            hits, picked_keys=[getattr(item, 'key', '') for item in session.picks])
        was_value = session.state == 'value'
        session.pointer_px = viewport._event_pixel(event)
        note_hover = getattr(viewport, '_note_dimension_hover', None)
        if callable(note_hover) and phase == 'move':
            note_hover(event)
        if phase == 'right':
            session.right_click()
        elif phase == 'down':
            self._begin_dimension_label_drag(uv)
        elif phase == 'move':
            if getattr(self, '_label_drag', None) is None:
                session.move(choice, uv)
        elif getattr(self, '_label_drag', None) is not None:
            if self._finish_dimension_label_drag(uv):
                if hasattr(viewport, 'set_selected_overlay_lines'):
                    viewport.set_selected_overlay_lines(tuple(session.picks))
                self._sync_dimension_box()
                self._show_dimension_status()
                return
            session.press(choice, uv)
        else:
            from kenforma.ui.picking import Refusal
            from kenforma.ui.sketch_emit import SourceEdit

            session.press(choice, uv)
            if session.state == 'value' and not was_value:
                self._note_dimension_anchor(event)
            edit = getattr(session, 'last_edit', None)
            if isinstance(edit, SourceEdit) and not isinstance(edit, Refusal):
                self._apply_dimension_source(edit)
                self._show_overdefine_notice(
                    getattr(session, 'overdefine_notice', None))
        if hasattr(viewport, 'set_selected_overlay_lines'):
            viewport.set_selected_overlay_lines(tuple(session.picks))
        self._sync_dimension_box()
        self._show_dimension_status()

    def _show_dimension_status(self) -> None:
        """Refusal / field_warning, then the lock line, then the hint.

        A refusal (over-define, a bad number, reach, a commit that
        failed) outranks the held orientation lock. #3314 A3 / #3357 B1.
        """
        from kenforma.ui.sketch_smart_dimension import dimension_status_text

        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        line = dimension_status_text(session)
        if line:
            self._statusbar.show_message(line)

    def _ensure_dimension_box(self) -> None:
        if getattr(self, '_dimension_value', None) is not None:
            return
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QCheckBox, QLabel, QLineEdit

        prefix = QLabel(self._viewport)
        prefix.hide()
        box = QLineEdit(self._viewport)
        box.setObjectName('smart-dimension-value')
        box.hide()
        box.textChanged.connect(self._on_dimension_text)
        lock = QCheckBox(self._viewport)
        lock.setObjectName('smart-dimension-lock')
        lock.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lock.hide()
        handler = getattr(self, '_on_dimension_lock_toggled', None)
        if callable(handler):
            lock.toggled.connect(handler)
        self._dimension_prefix = prefix
        self._dimension_value = box
        self._dimension_lock = lock

    def _note_dimension_anchor(self, event) -> None:
        """Viewport coordinates of the click that opened the value box."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        pixel = viewport._event_pixel(event)
        if pixel is None:
            return
        x, y = int(pixel[0]), int(pixel[1])
        gl = getattr(viewport, '_gl_widget', None)
        if gl is not None and gl is not viewport:
            from PyQt6.QtCore import QPoint
            try:
                mapped = gl.mapTo(viewport, QPoint(x, y))
                x, y = int(mapped.x()), int(mapped.y())
            except (AttributeError, RuntimeError, TypeError):
                pass
        self._dimension_anchor = (x, y)

    def _note_dimension_anchor_from_preview(self) -> None:
        """Double-click on the 2D sketch tab: the click is the anchor."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        from PyQt6.QtCore import QPoint

        for widget in (getattr(viewport, '_previews', {}) or {}).values():
            point = getattr(widget, '_dimension_click', None)
            if point is None or not hasattr(widget, 'mapTo'):
                continue
            try:
                mapped = widget.mapTo(
                    viewport, QPoint(int(point[0]), int(point[1])))
            except (AttributeError, RuntimeError, TypeError, ValueError):
                continue
            self._dimension_anchor = (int(mapped.x()), int(mapped.y()))
            widget._dimension_click = None
            return

    def _push_dimension_preview(self) -> None:
        """Hand the session's preview to the sketch overlay and repaint."""
        viewport = getattr(self, '_viewport', None)
        if viewport is None:
            return
        finder = getattr(viewport, '_sketch_overlay', None)
        overlay = finder() if callable(finder) else None
        if overlay is None or not hasattr(overlay, 'set_dimension_preview'):
            return
        session = getattr(self, '_smart_session', None)
        active = bool(getattr(viewport, 'smart_dimension', False))
        if session is None or not active or not hasattr(session, 'preview_state'):
            overlay.set_dimension_preview(None)
            return
        overlay.set_dimension_preview(session.preview_state())

    def _sync_dimension_box(self) -> None:
        from kenforma.ui.sketch_dimension_paint import place_value_box

        session = getattr(self, '_smart_session', None)
        self._ensure_dimension_box()
        box = self._dimension_value
        prefix = self._dimension_prefix
        lock = getattr(self, '_dimension_lock', None)
        if session is None or session.state != 'value':
            box.hide()
            prefix.hide()
            if lock is not None:
                lock.hide()
            self._push_dimension_preview()
            return
        opening = not box.isVisible()
        prefix.setText(session.value_prefix)
        prefix.setVisible(bool(session.value_prefix))
        prefix.adjustSize()
        self._dimension_quiet = True
        if box.text() != session.value_text:
            box.setText(session.value_text)
        self._dimension_quiet = False
        prefix_w = (prefix.width() + 4) if session.value_prefix else 0
        viewport = self._viewport
        anchor = getattr(self, '_dimension_anchor', None)
        if anchor is None:
            anchor = (max(viewport.width(), 1) // 2,
                      max(viewport.height(), 1) // 2)
        view_w = max(viewport.width(), 1)
        view_h = max(viewport.height(), 1)
        _prefix_x, top, field_x = place_value_box(
            anchor, prefix_width=prefix_w, field_width=160, field_height=24,
            view_width=view_w, view_height=view_h)
        if session.value_prefix:
            prefix.move(_prefix_x, top)
        box.move(field_x, top)
        box.resize(160, 24)
        box.show()
        box.raise_()
        if lock is not None:
            lock_w, lock_h = 20, 24
            lock_x = field_x + 160 + 4
            if lock_x + lock_w > view_w:
                lock_x = field_x - lock_w - 4
            if lock_x < 0:
                lock_x = max(0, field_x + 160 - lock_w)
            lock.move(lock_x, top)
            lock.resize(lock_w, lock_h)
            lock.show()
            lock.raise_()
        if opening:
            box.setFocus()
            box.selectAll()
        shower = getattr(self, '_show_dimension_status', None)
        if callable(shower):
            shower()
        self._show_dimension_field(session)
        self._push_dimension_preview()

    def _show_dimension_field(self, session) -> None:
        """Red outline on an invalid value; tooltip is warning or lock.

        A measurement (``session.value_readonly``) calls ``setReadOnly``
        so the caret cannot edit; other variants clear that flag.
        """
        from kenforma.ui.sketch_smart_dimension import LOCK_LINE, value_box_tooltip

        box = getattr(self, '_dimension_value', None)
        if box is None:
            return
        reason = ''
        readonly = False
        if session is not None:
            reason = getattr(session, 'field_warning', '') or ''
            readonly = bool(getattr(session, 'value_readonly', False))
        if reason:
            box.setStyleSheet(
                'QLineEdit#smart-dimension-value { border: 1px solid #e04545; }')
        else:
            box.setStyleSheet('')
        box.setReadOnly(readonly)
        box.setToolTip(value_box_tooltip(session) if session is not None else '')
        lock = getattr(self, '_dimension_lock', None)
        if lock is None:
            return
        locked = False
        if session is not None:
            locked = bool(
                getattr(session, 'locked', False)
                or getattr(session, '_locked', False))
        lock.blockSignals(True)
        try:
            lock.setChecked(locked)
        finally:
            lock.blockSignals(False)
        lock.setToolTip(LOCK_LINE if locked else 'Lock orientation')

    def _on_dimension_lock_toggled(self, checked: bool) -> None:
        """Value-box lock checkbox. Does not change when the box opens."""
        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        setter = getattr(session, 'set_orientation_locked', None)
        if callable(setter):
            setter(bool(checked))
        shower = getattr(self, '_show_dimension_status', None)
        if callable(shower):
            shower()
        self._show_dimension_field(session)
        self._push_dimension_preview()

    def _dimension_resolve_timer(self):
        timer = getattr(self, '_dimension_timer', None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._flush_dimension_resolve)
            self._dimension_timer = timer
        return timer

    def _stop_dimension_resolve(self) -> None:
        timer = getattr(self, '_dimension_timer', None)
        if timer is not None:
            timer.stop()

    def _arm_dimension_resolve(self, session) -> None:
        """One re-solve for a burst. ``resolve_wait_ms`` is the wait."""
        import math

        from kenforma.ui.sketch_smart_dimension import resolve_wait_ms

        now = time.perf_counter()
        previous = getattr(self, '_dimension_key_mono', None)
        idle_ms = 0.0 if previous is None else (now - previous) * 1000.0
        self._dimension_key_mono = now
        wait = resolve_wait_ms(float(session.last_solve_ms or 0.0), idle_ms)
        self._dimension_resolve_timer().start(max(0, int(math.ceil(wait))))

    def _flush_dimension_resolve(self) -> None:
        session = getattr(self, '_smart_session', None)
        if session is None or session.state != 'value':
            return
        session.set_value(session.value_text, solve=True)
        self._show_dimension_field(session)
        shower = getattr(self, '_show_dimension_status', None)
        if callable(shower):
            shower()
        self._push_dimension_preview()

    def _on_dimension_text(self, text: str) -> None:
        if getattr(self, '_dimension_quiet', False):
            return
        session = getattr(self, '_smart_session', None)
        if session is None or session.state != 'value':
            return
        session.set_value(text, solve=False)
        self._show_dimension_field(session)
        if session.parsed.reason:
            self._stop_dimension_resolve()
        else:
            self._arm_dimension_resolve(session)
        shower = getattr(self, '_show_dimension_status', None)
        if callable(shower):
            shower()
        self._push_dimension_preview()

    def _smart_dimension_escape(self) -> bool:
        viewport = getattr(self, '_viewport', None)
        if viewport is None or not getattr(viewport, 'smart_dimension', False):
            return False
        session = getattr(self, '_smart_session', None)
        if session is None:
            self._enter_sketch_select()
            return True
        self._stop_dimension_resolve()
        state = session.escape()
        if state == 'select':
            self._enter_sketch_select()
        else:
            self._statusbar.show_message(
                'Cancelled the dimension. Nothing was written.')
        self._sync_dimension_box()
        self._refresh_sketch_on_plane_actions()
        return True

    def _smart_dimension_tab(self, forward: bool = True) -> None:
        """Tab steps forward. Shift+Tab steps backward. UX ruling T2 (a)."""
        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        session.tab(forward=forward)
        self._sync_dimension_box()
        self._show_dimension_status()

    def _smart_dimension_commit(self) -> None:
        from kenforma.ui.picking import Refusal

        session = getattr(self, '_smart_session', None)
        if session is None or session.state != 'value':
            return
        self._stop_dimension_resolve()
        session.adopt(self._editor.text(), self._sitting_live_sketch())
        box = getattr(self, '_dimension_value', None)
        if box is not None and box.isVisible():
            session.set_value(box.text())
        edit = session.commit()
        if isinstance(edit, Refusal):
            self._statusbar.show_message(str(edit))
            self._sync_dimension_box()
            return
        self._apply_dimension_source(edit)
        self._show_overdefine_notice(getattr(session, 'overdefine_notice', None))
        self._sync_dimension_box()
        self._refresh_sketch_on_plane_actions()
        self._restore_dimension_focus()

    def _smart_dimension_alt_enter(self) -> None:
        from kenforma.ui.picking import Refusal

        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        self._stop_dimension_resolve()
        session.adopt(self._editor.text(), self._sitting_live_sketch())
        edit = session.alt_enter()
        if isinstance(edit, Refusal):
            self._statusbar.show_message(str(edit))
            return
        self._apply_dimension_source(edit)
        self._sync_dimension_box()

    def _smart_dimension_alt_r(self) -> None:
        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        result = session.alt_r()
        from kenforma.ui.picking import Refusal
        if isinstance(result, Refusal):
            self._statusbar.show_message(str(result))
            return
        self._show_dimension_status()
        self._push_dimension_preview()

    def _show_overdefine_notice(self, notice) -> None:
        """Non-modal viewport notice. Never a dialog; never takes focus."""
        if notice is None or not getattr(notice, 'visible', False):
            self._hide_overdefine_notice()
            return
        bar = getattr(self, '_overdefine_notice', None)
        if bar is None:
            from kenforma.ui.sketch_dimension_notice import attach_overdefine_notice
            parent = getattr(self, '_viewport', None) or self
            bar = attach_overdefine_notice(
                parent, on_make_driving=self._make_dimension_driving)
            self._overdefine_notice = bar
        show = getattr(bar, 'show_notice', None)
        if callable(show):
            show(notice)
        else:
            bar.show()

    def _hide_overdefine_notice(self) -> None:
        bar = getattr(self, '_overdefine_notice', None)
        if bar is not None:
            bar.hide()

    def _make_dimension_driving(self) -> None:
        """One-click Make driving. One ``replace_spans`` undo step."""
        from kenforma.ui.picking import Refusal

        session = getattr(self, '_smart_session', None)
        if session is None:
            return
        session.adopt(self._editor.text(), self._sitting_live_sketch())
        report = self._existing_dof_report()
        edit = session.make_driving(report=report)
        if isinstance(edit, Refusal):
            self._statusbar.show_message(str(edit))
            return
        self._hide_overdefine_notice()
        self._apply_dimension_source(edit)
        self._show_overdefine_notice(getattr(session, 'overdefine_notice', None))

    def _existing_dof_report(self):
        """The DOF report the chip already has. Does not diagnose."""
        viewport = getattr(self, '_viewport', None)
        getter = getattr(viewport, 'dof_session', None) if viewport is not None else None
        session = getter() if callable(getter) else getter
        current = getattr(session, 'current_report', None)
        if not callable(current):
            return None
        return current()

    def _begin_dimension_label_drag(self, uv) -> bool:
        """True when the press is on a committed dimension label."""
        session = getattr(self, '_smart_session', None)
        if session is None or getattr(session, 'state', '') == 'value':
            self._label_drag = None
            return False
        if uv is None:
            self._label_drag = None
            return False
        sketch = self._sitting_live_sketch()
        if sketch is None:
            self._label_drag = None
            return False
        from kenforma.ui.dimension_drag import dimension_at
        from kenforma.ui.sketch_dimension import dimension_boxes

        report = self._existing_dof_report()
        findings = report.findings if report is not None else None
        boxes = dimension_boxes(sketch, findings=findings)
        box = dimension_at(boxes, float(uv[0]) * 1000.0, float(uv[1]) * 1000.0)
        if box is None:
            self._label_drag = None
            return False
        self._label_drag = {'box': box, 'start': uv}
        return True

    def _finish_dimension_label_drag(self, uv) -> bool:
        """Persist ``at=`` from drop − midpoint. True when a drag wrote."""
        import math

        drag = getattr(self, '_label_drag', None)
        self._label_drag = None
        if drag is None or uv is None:
            return False
        start = drag.get('start')
        box = drag.get('box')
        if start is None or box is None:
            return False
        if math.hypot(uv[0] - start[0], uv[1] - start[1]) < 1e-5:
            return False
        session = getattr(self, '_smart_session', None)
        length_unit = 'mm'
        if session is not None:
            from kenforma.ui.sketch_smart_dimension import _file_units
            length_unit, _angle = _file_units(session.source)
        from kenforma.ui.sketch_dimension_resolve import (
            call_line_for_box, label_offset_from_midpoint,
        )

        placed = getattr(getattr(self, '_viewport', None), 'sketch_plane', None)
        offset = label_offset_from_midpoint(uv, box, length_unit)
        call_line = call_line_for_box(
            self._editor.text(), placed, self._sitting_live_sketch(), box)
        self._persist_dimension_label(offset, call_line=call_line)
        return True

    def _persist_dimension_label(self, offset, *, call_line=None) -> None:
        """Write ``at=`` for a dragged label. One ``replace_spans`` step."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_dimension_resolve import set_at_keyword
        from kenforma.ui.sketch_smart_dimension import _file_units

        session = getattr(self, '_smart_session', None)
        source = self._editor.text()
        if session is not None:
            session.adopt(source, self._sitting_live_sketch())
            edit = session.move_label(offset, call_line=call_line)
        else:
            length_unit, _angle = _file_units(source)
            placed = getattr(
                getattr(self, '_viewport', None), 'sketch_plane', None)
            edit = set_at_keyword(
                source, offset, length_unit,
                placed=placed, call_line=call_line)
        if edit is None:
            return
        if isinstance(edit, Refusal):
            self._statusbar.show_message(str(edit))
            return
        self._apply_dimension_source(edit)

    def _editor_scroll(self) -> int:
        bar = getattr(self._editor, 'verticalScrollBar', None)
        if not callable(bar):
            return 0
        try:
            return int(bar().value())
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return 0

    def _restore_editor_scroll(self, value: int) -> None:
        bar = getattr(self._editor, 'verticalScrollBar', None)
        if not callable(bar):
            return
        try:
            bar().setValue(int(value))
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return

    def _restore_dimension_camera(self, pose) -> None:
        if pose is None:
            return
        from kenforma.ui.safe_camera import write_pose

        gl = getattr(self._viewport, '_gl_widget', None)
        camera = getattr(gl, '_camera', None) if gl is not None else None
        write_pose(camera, pose)

    def _apply_dimension_source(self, edit) -> None:
        """One undo step. ``setText`` would wipe the editor's history.

        The inserted spans are what ``replace_spans`` records. The
        editor scroll, the GL camera, and the overlay selection stay
        where they were (spec §4.2). A commit does not call
        ``go_to_line``.
        """
        before = self._editor.text()
        base = getattr(edit, 'base', None)
        if base is not None and base != before:
            self._statusbar.show_message(
                'The code at that span changed. Nothing was written.')
            return
        if edit.text == before:
            self._statusbar.show_message(getattr(edit, 'summary', '') or '')
            return
        self._hide_overdefine_notice()
        edits = tuple(getattr(edit, 'edits', ()) or ())
        if not edits:
            self._statusbar.show_message(
                'The code at that span changed. Nothing was written.')
            return
        scroll = self._editor_scroll()
        pose = self._viewport.current_camera_pose()
        selected = self._viewport.selected_overlay_lines
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Dimension'):
            self._restore_editor_scroll(scroll)
            return
        self._restore_editor_scroll(scroll)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(getattr(edit, 'summary', '') or 'Dimensioned.')
        self._refresh_overlay_lines()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()
        self._viewport.set_selected_overlay_lines(selected)
        self._restore_dimension_camera(pose)
        self._restore_editor_scroll(scroll)
        self._restore_dimension_focus()

    def _restore_dimension_focus(self) -> None:
        """Proof step 3: viewport or editor, not a feature-tree eye."""
        viewport = getattr(self, '_viewport', None)
        if viewport is not None and viewport.isVisible():
            viewport.setFocus(Qt.FocusReason.OtherFocusReason)
            focused = QApplication.focusWidget()
            if focused is viewport or viewport.hasFocus():
                return
            gl = getattr(viewport, '_gl_widget', None)
            if gl is not None:
                gl.setFocus(Qt.FocusReason.OtherFocusReason)
                if gl.hasFocus() or QApplication.focusWidget() is gl:
                    return
        editor = getattr(self, '_editor', None)
        if editor is not None:
            editor.setFocus(Qt.FocusReason.OtherFocusReason)

    def _on_sketch_dimension_edit(self, constraint_index: int,
                                  preview_sketch=None) -> None:
        """Double-click. The box opens on the source text."""
        from kenforma.ui.sketch_dimension import DIMENSIONED_KINDS
        from kenforma.ui.sketch_smart_dimension import (
            MSG_NOT_ONE_LINE, SmartDimensionSession,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._statusbar.show_message(
                'Sit a sketch on a plane before editing a dimension.')
            return
        sketch = self._sitting_live_sketch()
        self._note_dimension_anchor_from_preview()
        if getattr(self, '_smart_session', None) is None:
            self._smart_session = SmartDimensionSession(
                self._editor.text(), placed, sketch)
        session = self._smart_session
        session.adopt(self._editor.text(), sketch)
        if not session.dimension_targets_match(preview_sketch):
            self._statusbar.show_message(MSG_NOT_ONE_LINE)
            return
        ordinal = None
        seen = 0
        for index, expr in enumerate(getattr(sketch, 'constraints', ()) or ()):
            kind = getattr(expr, 'kind', '')
            if kind not in DIMENSIONED_KINDS or getattr(expr, 'value', None) is None:
                continue
            if index == int(constraint_index):
                ordinal = seen
                break
            seen += 1
        if ordinal is None:
            self._statusbar.show_message('That dimension is not in the file.')
            return
        self._note_dimension_view(session, ())
        opened = session.begin_edit(ordinal)
        if opened is None:
            self._statusbar.show_message(session.notice or 'Nothing to edit.')
            return
        self._viewport.set_smart_dimension(True)
        self._sync_dimension_box()
        self._show_dimension_status()

    def _set_sketch_trim_kind(self, kind: str) -> None:
        """Pin the left button to trim, extend or split a sketch line or arc."""
        from kenforma.ui.sketch_trim import prompt_for

        mate_on = bool(getattr(self, '_mate', None) and self._mate.active)
        if mate_on:
            self._statusbar.show_error(
                'Mate mode owns the click. Leave mate mode to trim, '
                'extend or split a sketch.')
            return
        self._leave_smart_dimension_ui()
        sitting = getattr(self._viewport, 'sketch_plane', None)
        if sitting is None:
            self._statusbar.show_error(
                'Sit the sketch overlay on a plane first, then trim, '
                'extend or split a line or arc.')
            return
        self._refresh_overlay_lines()
        if getattr(self._viewport, 'set_trim_kind', None) is None:
            return
        self._viewport.set_trim_kind(kind)
        self._refresh_sketch_on_plane_actions()
        self._statusbar.show_message(prompt_for(kind))

    def _on_sketch_trimmed(self, payload) -> None:
        """A trim/extend/split click — write it, or show why not."""
        from kenforma.ui.picking import Refusal

        if isinstance(payload, Refusal):
            self._statusbar.show_error(str(payload))
            return
        if not payload or len(payload) != 3:
            return
        kind, line, uv = payload
        if kind == 'trim-stroke':
            self._write_power_trim(uv)
            return
        self._write_sketch_trim(kind, line, uv)

    def _trim_here_at_menu(self) -> None:
        """Trim the right-clicked segment at the menu UV. One undo step."""
        entity = getattr(self._viewport, 'last_menu_overlay', None)
        uv = getattr(self._viewport, 'last_menu_uv', None)
        if entity is None or uv is None:
            self._set_sketch_trim_kind('trim')
            return
        self._write_sketch_trim('trim', entity, uv)

    def _box_filter_menu(self, parent):
        """Build the View ▸ Box-select submenu."""
        from kenforma.ui.qt_alive import add_owned_menu

        menu = add_owned_menu(parent, 'Box-&select', self)
        for _key, action in getattr(self, '_box_filter_actions', ()):
            menu.addAction(action)
        menu.addSeparator()
        if getattr(self, '_select_through_action', None) is not None:
            menu.addAction(self._select_through_action)
        if getattr(self, '_lasso_action', None) is not None:
            menu.addAction(self._lasso_action)
        menu.aboutToShow.connect(self._refresh_box_filter_actions)
        self._refresh_box_filter_actions()
        return menu

    def _refresh_box_filter_actions(self, *_args) -> None:
        current = getattr(self._viewport, 'box_filter', 'auto')
        if not isinstance(current, str):
            current = 'auto'
        for key, action in getattr(self, '_box_filter_actions', ()):
            action.setChecked(key == current)
        through = getattr(self, '_select_through_action', None)
        if through is not None:
            through.setChecked(bool(getattr(self._viewport, 'select_through', False)))
        lasso = getattr(self, '_lasso_action', None)
        if lasso is not None:
            lasso.setChecked(bool(getattr(self._viewport, 'lasso', False)))

    def _box_filter_status(self, mode: str) -> str:
        labels = {
            'auto': 'Box-select: auto — instances, or faces of the '
                    'one selected instance',
            'instances': 'Box-select: instances',
            'faces': 'Box-select: faces — no instance need be selected',
            'edges': 'Box-select: edges — visible edges only',
        }
        return labels.get(mode, f'Box-select: {mode}')

    def _on_box_filter_bar(self, mode: str) -> None:
        """The header bar moved. Mirror the menu and post the same line."""
        self._refresh_box_filter_actions()
        self._statusbar.show_message(self._box_filter_status(mode))

    def _on_select_through_bar(self, on: bool) -> None:
        self._refresh_box_filter_actions()
        self._statusbar.show_message(
            'Select through: on' if on else 'Select through: off — visible only')

    def _on_lasso_bar(self, on: bool) -> None:
        self._refresh_box_filter_actions()
        self._statusbar.show_message(
            'Lasso: freehand stroke' if on else 'Box: rectangle')

    def _set_box_filter(self, mode: str) -> None:
        """Pin the rubber-band from the View menu. Chrome, not a file edit."""
        if getattr(self._viewport, 'set_box_filter', None) is None:
            return
        self._viewport.set_box_filter(mode)
        self._refresh_box_filter_actions()
        self._statusbar.show_message(self._box_filter_status(mode))

    def _set_select_through(self, on: bool) -> None:
        if getattr(self._viewport, 'set_select_through', None) is None:
            return
        self._viewport.set_select_through(bool(on))
        self._refresh_box_filter_actions()
        self._statusbar.show_message(
            'Select through: on' if on else 'Select through: off — visible only')

    def _set_lasso(self, on: bool) -> None:
        if getattr(self._viewport, 'set_lasso', None) is None:
            return
        self._viewport.set_lasso(bool(on))
        self._refresh_box_filter_actions()
        self._statusbar.show_message(
            'Lasso: freehand stroke' if on else 'Box: rectangle')

    def _on_sketch_drawn(self, stroke) -> None:
        """A finished stroke — write it into the buffer."""
        typed_buf = getattr(self, '_typed_length_pending', None)
        self._typed_length_pending = None
        self._shape_reset_length()
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import apply_perimeter_circle, apply_stroke
        from kenforma.ui.sketch_snap import (
            SNAP_OVERDEFINE_STATUS, SNAP_PENDING_CHIP,
            apply_snapped_stroke, check_snap_link,
            link_not_added_status,
        )
        from kenforma.ui.sketch_draw import TRANSFORM_TOOLS

        if getattr(stroke, 'kind', '') == 'text':
            self._commit_sketch_text(stroke)
            return
        if getattr(stroke, 'kind', '') in TRANSFORM_TOOLS:
            self._commit_sketch_transform(stroke)
            return
        placed = getattr(self._viewport, 'sketch_plane', None)
        snap_on = bool(getattr(self._viewport, 'sketch_snap', True))
        skip_start = bool(getattr(self._viewport, '_snap_skip_start', False))
        skip_end = bool(getattr(self._viewport, '_snap_skip_end', False))
        start_target = None if skip_start else getattr(
            self._viewport, '_snap_start_target', None)
        end_target = None if skip_end else getattr(
            self._viewport, '_snap_end_target', None)
        kind = getattr(stroke, 'kind', '')
        if kind in ('line', 'centerline') and getattr(
                self._viewport, '_chain_has_start', False):
            # Click-click: the committing press is at the end. Use
            # the snap captured on the chain-start click (or the
            # previous segment's end) as this start.
            start_target = getattr(
                self._viewport, '_chain_start_target', None)
        snapped_kinds = ('line', 'centerline', 'point')
        use_snap = (
            snap_on and kind in snapped_kinds
            and (start_target is not None or end_target is not None)
        )
        from kenforma.ui.sketch_dynamic_mirror import (
            MIRROR_STROKE_KINDS, apply_dynamic_mirror_stroke,
            snaps_for_stroke,
        )
        mirror = getattr(self._viewport, '_dynamic_mirror', None)
        if (mirror is not None and mirror.armed
                and kind in MIRROR_STROKE_KINDS):
            edit = apply_dynamic_mirror_stroke(
                self._editor.text(), placed, stroke, mirror.axis,
                snaps=snaps_for_stroke(stroke, start_target, end_target))
            status = getattr(edit, 'summary', '') or 'Sketch'
            pending = False
            status_error = False
        elif use_snap:
            linked = apply_snapped_stroke(
                self._editor.text(), placed, stroke,
                start_target, end_target, link=True,
                construction=kind == 'centerline')
            if isinstance(linked, Refusal):
                self._statusbar.show_error(str(linked))
                return
            checker = getattr(self, '_snap_link_check', None) or check_snap_link
            try:
                verdict = checker(linked.text, placed)
            except Exception:
                from kenforma.ui.sketch_snap import LinkCheck
                verdict = LinkCheck(
                    linked=False, pending=False, overdefined=True)
            status_error = False
            if getattr(verdict, 'error', ''):
                edit = apply_snapped_stroke(
                    self._editor.text(), placed, stroke,
                    start_target, end_target, link=False,
                    construction=kind == 'centerline')
                summary = getattr(edit, 'summary', '') or 'Sketch'
                status = link_not_added_status(
                    summary, verdict.error, end_target, start_target)
                pending = False
                status_error = True
            elif not getattr(verdict, 'linked', False):
                edit = apply_snapped_stroke(
                    self._editor.text(), placed, stroke,
                    start_target, end_target, link=False,
                    construction=kind == 'centerline')
                pending = bool(getattr(verdict, 'pending', False))
                if getattr(verdict, 'overdefined', False):
                    status = SNAP_OVERDEFINE_STATUS
                    pending = False
                elif pending:
                    status = SNAP_PENDING_CHIP
                else:
                    status = getattr(edit, 'summary', '') or 'Sketch'
            else:
                edit = linked
                pending = bool(getattr(verdict, 'pending', False))
                status = (
                    SNAP_PENDING_CHIP
                    if pending else
                    getattr(edit, 'summary', '') or 'Sketch'
                )
        else:
            if kind in snapped_kinds:
                edit = apply_snapped_stroke(
                    self._editor.text(), placed, stroke, None, None,
                    link=False, construction=kind == 'centerline')
            elif kind == 'perimeter_circle':
                has_snaps = any(getattr(stroke, 'snap_names', ()) or ())
                edit = apply_perimeter_circle(
                    self._editor.text(), placed, stroke,
                    link=snap_on and has_snaps,
                    checker=getattr(self, '_snap_link_check', None))
            elif kind == 'jog_line':
                from kenforma.ui.sketch_jog import (
                    apply_jog_stroke, jog_slot_refusal,
                )
                try:
                    edit = apply_jog_stroke(
                        self._editor.text(), placed, stroke)
                except Exception:
                    import logging
                    logging.getLogger('kenforma.mainwindow').exception(
                        'Jog Line slot failed')
                    edit = jog_slot_refusal()
            else:
                edit = apply_stroke(self._editor.text(), placed, stroke)
            status = getattr(edit, 'summary', '') or 'Sketch'
            pending = False
            status_error = False
        self._set_snap_dof_pending(pending)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if typed_buf and bool(getattr(self, '_create_dimension', False)):
            from kenforma.ui.sketch_emit import SourceEdit
            from kenforma.ui.sketch_typed_dimension import (
                CREATE_DIMENSION_NO_TARGET,
                apply_typed_length_constraint,
            )

            dim = apply_typed_length_constraint(
                edit.text, placed, stroke, typed_buf,
                created=getattr(edit, 'created', ()))
            if dim is None:
                status = CREATE_DIMENSION_NO_TARGET
                status_error = True
            elif isinstance(dim, Refusal):
                status = dim.message
                status_error = True
            else:
                edit = SourceEdit(
                    text=dim.text,
                    call_line=dim.call_line,
                    summary=getattr(edit, 'summary', '') or dim.summary,
                    edits=(),
                    base=self._editor.text(),
                    created=getattr(edit, 'created', ()),
                )
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Sketch'):
            return
        self._rebind_sitting_lineno(
            int(getattr(edit, 'sketch_lineno', 0) or 0),
            str(getattr(edit, 'sketch_function', '') or ''),
            getattr(edit, 'sketch_body_key', ()))
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        if status_error:
            self._statusbar.show_error(status)
        else:
            self._statusbar.show_message(status)
        note_stroke = getattr(self._viewport, 'note_dof_stroke', None)
        if note_stroke is not None:
            note_stroke()
        # Paint from the file first: an unused ``@part.sketch`` never
        # enters ``part.features``, so the run cannot be the overlay.
        self._refresh_overlay_lines()
        self._sync_dynamic_mirror_overlay()
        session = getattr(self._viewport, '_draw_session', None)
        if kind in ('line', 'centerline', 'tangent_arc') and getattr(
                session, '_line_start', None) is not None:
            carried = end_target
            if carried is None:
                snapper = getattr(self._viewport, '_snap_uv', None)
                if callable(snapper):
                    _uv, carried = snapper(stroke.end, skip=False)
            self._viewport._chain_start_target = carried
            self._viewport._chain_has_start = True
            self._viewport._chain_committed = True
        else:
            self._viewport._chain_start_target = None
            self._viewport._chain_has_start = False
            self._viewport._chain_committed = False
        self._statusbar.hold_message()
        viewport = self._viewport
        viewport._keep_draw_session = True
        try:
            self._run_now_after_sketch_edit()
        finally:
            viewport._keep_draw_session = False
        self._refresh_overlay_lines()

    def _toggle_sketch_snap(self, on=None) -> None:
        """Checkable Snap. On by default. Stored per user in QSettings."""
        from kenforma.ui.sketch_snap import SNAP_OFF_STATUS, SKETCH_SNAP_SETTING

        action = getattr(self, '_sketch_snap_action', None)
        if on is None:
            current = bool(getattr(self._viewport, 'sketch_snap', True))
            on = not current
        on = bool(on)
        setter = getattr(self._viewport, 'set_sketch_snap', None)
        if callable(setter):
            setter(on)
        if action is not None and action.isChecked() != on:
            action.blockSignals(True)
            action.setChecked(on)
            action.blockSignals(False)
        self._settings().setValue(SKETCH_SNAP_SETTING, on)
        self._settings().sync()
        if not on:
            self._statusbar.show_message(SNAP_OFF_STATUS)

    def _toggle_create_dimension(self, on=None) -> None:
        """Session-only. Default off. Does not write QSettings."""
        from kenforma.ui.sketch_typed_dimension import (
            CREATE_DIMENSION_STATUS_OFF, CREATE_DIMENSION_STATUS_ON,
        )

        action = getattr(self, '_create_dimension_action', None)
        if on is None:
            on = not bool(getattr(self, '_create_dimension', False))
        on = bool(on)
        self._create_dimension = on
        if action is not None and action.isChecked() != on:
            action.blockSignals(True)
            action.setChecked(on)
            action.blockSignals(False)
        self._statusbar.show_message(
            CREATE_DIMENSION_STATUS_ON if on else CREATE_DIMENSION_STATUS_OFF)

    def _set_snap_dof_pending(self, on: bool) -> None:
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            overlay = getter()
        setter = getattr(overlay, 'set_snap_dof_pending', None) if overlay else None
        if callable(setter):
            setter(bool(on))

    def _on_sketch_snap_dragged(self, payload) -> None:
        """An existing endpoint dragged onto a snap target."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_snap import (
            SNAP_OVERDEFINE_STATUS, SNAP_PENDING_CHIP,
            apply_endpoint_drag, check_snap_link,
            link_not_added_status,
        )

        if not payload:
            return
        drag, skip = payload if isinstance(payload, tuple) else (payload, False)
        placed = getattr(self._viewport, 'sketch_plane', None)
        snap_on = bool(getattr(self._viewport, 'sketch_snap', True))
        link = bool(snap_on) and not skip
        edit = apply_endpoint_drag(
            self._editor.text(), placed, drag, link=link)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        status = getattr(edit, 'summary', '') or 'Sketch'
        pending = False
        status_error = False
        if link:
            checker = getattr(self, '_snap_link_check', None) or check_snap_link
            try:
                verdict = checker(edit.text, placed)
            except Exception:
                from kenforma.ui.sketch_snap import LinkCheck
                verdict = LinkCheck(
                    linked=False, pending=False, overdefined=True)
            if getattr(verdict, 'error', ''):
                edit = apply_endpoint_drag(
                    self._editor.text(), placed, drag, link=False)
                status = link_not_added_status(
                    getattr(edit, 'summary', '') or 'Sketch',
                    verdict.error,
                    getattr(drag, 'target', None),
                )
                status_error = True
            elif not getattr(verdict, 'linked', False):
                edit = apply_endpoint_drag(
                    self._editor.text(), placed, drag, link=False)
                if getattr(verdict, 'overdefined', False):
                    status = SNAP_OVERDEFINE_STATUS
                elif getattr(verdict, 'pending', False):
                    status = SNAP_PENDING_CHIP
                    pending = True
            elif getattr(verdict, 'pending', False):
                status = SNAP_PENDING_CHIP
                pending = True
        self._set_snap_dof_pending(pending)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Snap'):
            return
        self._dirty = True
        self._update_title()
        if status_error:
            self._statusbar.show_message(status, error=True)
        else:
            self._statusbar.show_message(status)
        note = getattr(self._viewport, 'note_dof_constraint', None)
        if note is not None:
            note()
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _act_on_sketch_canvas(self, key: str) -> bool:
        """Sketch right-click rows. True when ``key`` was one of them.

        Each live row calls the starter the View menu, the L/R/C/A/D/T/E
        chords, and the command palette already call. Disabled rows
        are not dispatched: the menu and the ring refuse them.
        """
        from kenforma.ui import context_menu as cm
        from kenforma.ui.sketch_relations import (
            KEY_DELETE_RELATION, KEY_SHOW_IN_RELATIONS,
        )

        tools = {
            cm.KEY_SKETCH_LINE: 'line',
            cm.KEY_SKETCH_POINT: 'point',
            cm.KEY_SKETCH_CENTERLINE: 'centerline',
            cm.KEY_SKETCH_RECTANGLE: 'rectangle',
            cm.KEY_SKETCH_CIRCLE: 'circle',
            cm.KEY_SKETCH_ARC: 'arc',
        }
        if key in tools:
            self._set_sketch_tool(tools[key])
            return True
        if key == cm.KEY_SKETCH_SMART_DIMENSION:
            self._start_smart_dimension(
                entity=getattr(self._viewport, 'last_menu_overlay', None))
            return True
        if key.startswith(cm.KEY_SKETCH_RELATION_PREFIX):
            self._set_sketch_constraint_kind(
                key[len(cm.KEY_SKETCH_RELATION_PREFIX):])
            return True
        if key == cm.KEY_SKETCH_TOGGLE_CONSTRUCTION:
            self._toggle_sketch_construction()
            return True
        if key == cm.KEY_SKETCH_MIRROR:
            self._start_sketch_mirror()
            return True
        if key in (
                cm.KEY_SKETCH_MOVE, cm.KEY_SKETCH_COPY, cm.KEY_SKETCH_ROTATE,
                cm.KEY_SKETCH_SCALE, cm.KEY_SKETCH_STRETCH):
            self._set_sketch_tool(key[len('sketch_'):])
            return True
        if key == cm.KEY_SKETCH_OFFSET:
            self._start_sketch_offset()
            return True
        if key == cm.KEY_SKETCH_REPLACE:
            self._start_sketch_replace()
            return True
        if key == cm.KEY_SKETCH_IMPORT_DXF:
            self._import_dxf(sitting_only=True)
            return True
        if key in (cm.KEY_SKETCH_FILLET, cm.KEY_SKETCH_CHAMFER):
            self._start_sketch_corner(
                'fillet' if key == cm.KEY_SKETCH_FILLET else 'chamfer')
            return True
        if key == cm.KEY_SKETCH_TRIM:
            self._trim_here_at_menu()
            return True
        if key == cm.KEY_SKETCH_EXIT:
            self._exit_sketch()
            return True
        if key == cm.KEY_SKETCH_SELECT:
            self._enter_sketch_select()
            return True
        if key == KEY_SHOW_IN_RELATIONS:
            hit = getattr(self._viewport, 'last_menu_relation', None) or (
                getattr(self._viewport, 'selected_relation', None))
            self._show_relations_panel(hit)
            return True
        if key == cm.KEY_SKETCH_CANCEL_SMART_DIMENSION:
            self._leave_smart_dimension_ui()
            self._refresh_sketch_on_plane_actions()
            return True
        if key == cm.KEY_SKETCH_CLEAR_SELECTIONS:
            session = getattr(self, '_smart_session', None)
            if session is not None and hasattr(session, 'clear_picks'):
                session.clear_picks()
                viewport = getattr(self, '_viewport', None)
                if (viewport is not None
                        and hasattr(viewport, 'set_selected_overlay_lines')):
                    viewport.set_selected_overlay_lines(())
                self._sync_dimension_box()
                self._show_dimension_status()
            return True
        if key == cm.KEY_SKETCH_END_CHAIN:
            self._enter_sketch_select()
            return True
        if key in (cm.KEY_SKETCH_DELETE, KEY_DELETE_RELATION):
            self._delete_sketch_entity()
            return True
        if key == cm.KEY_SKETCH_EDIT_VALUE:
            self._edit_sketch_dimension()
            return True
        if key == cm.KEY_SKETCH_DRIVING:
            self._statusbar.show_message(cm.TIP_SKETCH_DRIVING)
            return True
        return False

    def _on_dof_remove(self, finding) -> None:
        """Delete one conflicting constraint. One sketch undo step."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_dof import document_filename, remove_constraint

        source = self._editor.text()
        placed = getattr(self._viewport, 'sketch_plane', None)
        sketch = getattr(getattr(self._viewport, '_dof', None), 'sketch', None)
        filename = document_filename(getattr(self, '_file_path', None))
        edit = remove_constraint(
            source, finding, filename=filename, placed=placed, sketch=sketch)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        edits = tuple(getattr(edit, 'edits', ()) or ())
        if not edits:
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit,
                label=getattr(edit, 'summary', '')
                or f'Remove {getattr(finding, "label", "")}'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(getattr(edit, 'summary', '') or 'Removed.')
        note = getattr(self._viewport, 'note_dof_remove', None)
        if note is not None:
            note()
        self._run_now_after_sketch_edit()

    def _ensure_construction_on_sketch_toolbar(self) -> None:
        """Pin Construction on a Sketch toolbar when that bar exists."""
        action = getattr(self, '_sketch_construction_action', None)
        if action is None:
            return
        for bar in self.findChildren(QToolBar):
            title = f'{bar.objectName()} {bar.windowTitle()}'.lower()
            if 'sketch' not in title:
                continue
            if action not in bar.actions():
                bar.addAction(action)

    def _toggle_sketch_construction(self, want=None, entities=None) -> None:
        """Flip selected overlay entities between normal and construction.

        ``replace_spans`` is the only writer, so the toggle is one
        sketch undo step. ``want`` is True / False from the For
        construction checkbox; None toggles. ``entities`` is the dialog
        pick when refresh dropped the viewport selection.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_construction import toggle_construction

        # Qt flips a checkable QAction before this slot runs. Refresh
        # on every path so a refuse does not leave the checkmark wrong.
        try:
            session = getattr(self._viewport, '_draw_session', None)
            if (entities is None and session is not None
                    and getattr(session, 'line_chain_pending', lambda: False)()):
                session.set_construction(
                    want if want is not None
                    else not getattr(session, 'construction', False))
                return
            targets = entities if entities is not None else self._sketch_delete_targets()
            placed = getattr(self._viewport, 'sketch_plane', None)
            if not targets or placed is None:
                self._statusbar.show_error(
                    'Click a sketch line, arc, circle, or point first.')
                return
            edit = toggle_construction(
                self._editor.text(), placed, targets, want=want)
            if isinstance(edit, Refusal):
                self._statusbar.show_error(str(edit))
                return
            if getattr(edit, 'text', None) == getattr(edit, 'base', object()):
                return
            if not self._write_sketch_source_edit(
                    edit, label=getattr(edit, 'summary', '') or 'Construction'):
                return
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(
                getattr(edit, 'summary', '') or 'Construction toggled.')
            self._refresh_overlay_lines()
            self._statusbar.hold_message()
            self._run_now_after_sketch_edit()
            self._refresh_overlay_lines()
        finally:
            self._refresh_sketch_on_plane_actions()

    def _commit_sketch_transform(self, stroke) -> None:
        """Write one transform call from a finished Move Entities gesture."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_transform_tool import (
            commit_transform, plan_from_clicks, transform_targets,
        )

        kind = getattr(stroke, 'kind', '')
        typed = None
        if 'typed' in (getattr(stroke, 'snap_kinds', ()) or ()):
            if kind == 'rotate':
                typed = float(getattr(stroke, 'start_angle', 0.0) or 0.0)
            elif kind == 'scale':
                typed = float(getattr(stroke, 'radius', 0.0) or 0.0)
        names = getattr(stroke, 'snap_names', ()) or ()
        points = getattr(stroke, 'points', ()) or ()
        plan = plan_from_clicks(
            kind, stroke.start, stroke.end, typed=typed,
            center_name=names[0] if names else '',
            reference=getattr(stroke, 'mid', None),
            box=points if kind == 'stretch' and len(points) == 2 else None)
        if isinstance(plan, Refusal):
            self._statusbar.show_error(str(plan))
            return
        entities = transform_targets(self._sketch_delete_targets())
        edit = commit_transform(
            self._editor.text(),
            getattr(self._viewport, 'sketch_plane', None),
            entities, plan)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Move Entities'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or 'Transformed.')
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_mirror(self) -> None:
        """Write ``mirror_entities(...)`` for the current selection. One undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_mirror import commit_mirror, mirror_targets

        got = mirror_targets(
            self._sketch_delete_targets(),
            getattr(self._viewport, 'last_menu_overlay', None))
        if isinstance(got, Refusal):
            self._statusbar.show_error(str(got)); return
        edit = commit_mirror(
            self._editor.text(), getattr(self._viewport, 'sketch_plane', None),
            *got)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit)); return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Mirror Entities'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(getattr(edit, 'summary', '') or 'Mirrored.')
        self._viewport._last_menu_overlay = None
        if getattr(self._viewport, 'set_selected_overlay_lines', None):
            self._viewport.set_selected_overlay_lines(())
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_replace(self) -> None:
        """Write ``sk.replace_entity(...)`` for the current selection. One undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_replace import commit_replace, replace_targets

        got = replace_targets(
            self._sketch_delete_targets(),
            getattr(self._viewport, 'last_menu_overlay', None))
        if isinstance(got, Refusal):
            self._statusbar.show_error(str(got)); return
        edit = commit_replace(
            self._editor.text(), getattr(self._viewport, 'sketch_plane', None),
            *got)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit)); return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Replace Entity'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or 'Replaced.')
        self._viewport._last_menu_overlay = None
        if getattr(self._viewport, 'set_selected_overlay_lines', None):
            self._viewport.set_selected_overlay_lines(())
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_convert(self, *, require_selection: bool = True) -> None:
        """Project selected model edges into the sitting sketch. One undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_convert import (
            MSG_EMPTY_SELECTION, MSG_NO_SKETCH_PLANE, STATUS_CONVERTED,
            commit_convert, window_convert_selectors,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            if require_selection:
                self._statusbar.show_error(MSG_NO_SKETCH_PLANE)
            return
        selectors = window_convert_selectors(self)
        if not selectors:
            if require_selection:
                self._statusbar.show_error(MSG_EMPTY_SELECTION)
            return
        edit = commit_convert(
            self._editor.text(), placed, selectors,
            part=getattr(self, '_last_part', None))
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Convert Entities'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or STATUS_CONVERTED)
        self._selected_edge_identifiers = ()
        self._selected_edge_identifier = ''
        self._selected_face_identifier = ''
        self._multi_edge_gesture = False
        selection = getattr(self, 'selection', None)
        if selection is not None and hasattr(selection, 'clear'):
            selection.clear()
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_close_to_model(self, *, require_selection: bool = True) -> None:
        """Write ``sk.close_to_model`` from the selected model edges. One undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_close_to_model import (
            MSG_EMPTY_SELECTION, MSG_NO_SKETCH_PLANE, STATUS_CLOSED,
            commit_close_to_model, window_close_selectors,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            if require_selection:
                self._statusbar.show_error(MSG_NO_SKETCH_PLANE)
            return
        selectors = window_close_selectors(self)
        if not selectors:
            if require_selection:
                self._statusbar.show_error(MSG_EMPTY_SELECTION)
            return
        edit = commit_close_to_model(
            self._editor.text(), placed, selectors,
            part=getattr(self, '_last_part', None))
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Close Sketch to Model'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or STATUS_CLOSED)
        self._selected_edge_identifiers = ()
        self._selected_edge_identifier = ''
        self._selected_face_identifier = ''
        self._multi_edge_gesture = False
        selection = getattr(self, 'selection', None)
        if selection is not None and hasattr(selection, 'clear'):
            selection.clear()
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_offset(self) -> None:
        """Offset the selected chain. One dialog, one undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_offset import (
            DEFAULT_DISTANCE_M, MSG_EMPTY_SELECTION, commit_offset,
            default_side, file_length_unit, offset_targets, preview_polylines,
        )

        overlay = None
        try:
            targets = offset_targets(self._sketch_delete_targets())
            placed = getattr(self._viewport, 'sketch_plane', None)
            if not targets or placed is None:
                self._statusbar.show_error(MSG_EMPTY_SELECTION)
                return
            side = default_side(targets)
            unit = file_length_unit(self._editor.text())
            getter = getattr(self._viewport, '_sketch_overlay', None)
            overlay = getter() if getter is not None else None

            def on_change(distance_m, new_side):
                preview = preview_polylines(targets, distance_m, new_side)
                chains = () if isinstance(preview, Refusal) else preview
                if overlay is not None:
                    overlay.set_offset_preview(chains)
                return preview

            plan = self._ask_sketch_offset(
                distance_m=DEFAULT_DISTANCE_M, side=side, unit=unit,
                on_change=on_change)
            if plan is None:
                return
            edit = commit_offset(
                self._editor.text(), placed, targets,
                plan.distance_m, plan.side)
            if isinstance(edit, Refusal):
                self._statusbar.show_error(str(edit))
                return
            if not self._write_sketch_source_edit(
                    edit, label=getattr(edit, 'summary', '') or 'Offset Entities'):
                return
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(
                getattr(edit, 'summary', '') or 'Offset entities.')
            self._refresh_overlay_lines()
            self._statusbar.hold_message()
            self._run_now_after_sketch_edit()
            self._refresh_overlay_lines()
        finally:
            if overlay is not None:
                overlay.set_offset_preview(())
            self._refresh_sketch_on_plane_actions()

    def _ask_sketch_offset(self, *, distance_m, side, unit, on_change):
        """The Offset Entities form. Tests replace this."""
        from kenforma.ui.sketch_offset_dialog import ask_offset

        return ask_offset(
            self, distance_m=distance_m, side=side, unit=unit,
            on_change=on_change)

    def _ask_sketch_text(self, **kwargs):
        """The Sketch Text form. Tests replace this."""
        from kenforma.ui.sketch_text_dialog import ask_text

        return ask_text(self, **kwargs)

    def _along_name_at(self, uv) -> str:
        """Curve name under ``uv`` for ``sk.text(along=...)``, else ''."""
        from kenforma.ui.sketch_constraint import (
            OverlayCircle, OverlayLine, OverlayPoint, OverlayText,
        )
        from kenforma.ui.sketch_entity_feedback import (
            entity_hover_at, overlay_kind,
        )

        vp = getattr(self, '_viewport', None)
        if vp is None or uv is None:
            return ''
        scale = 400.0
        getter = getattr(vp, '_sketch_px_per_m', None)
        if callable(getter):
            try:
                scale = float(getter(uv) or scale)
            except (TypeError, ValueError):
                pass
        hover = entity_hover_at(
            uv, getattr(vp, 'overlay_entities', ()) or (),
            px_per_m=scale)
        entity = getattr(hover, 'entity', None) if hover is not None else None
        if entity is None or isinstance(entity, (OverlayPoint, OverlayText)):
            return ''
        if overlay_kind(entity) not in ('line', 'arc', 'circle'):
            return ''
        if not isinstance(entity, (OverlayLine, OverlayCircle)):
            return ''
        return str(
            getattr(entity, 'write_name', '')
            or getattr(entity, 'name', '')
            or getattr(entity, 'kernel_name', '')
            or '')

    def _commit_sketch_text(self, stroke) -> None:
        """Dialog then one ``sk.text(...)`` write."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import (
            DEFAULT_FONT, DEFAULT_TEXT_HEIGHT_M, apply_text,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        uv = getattr(stroke, 'start', None) or (0.0, 0.0)
        along = self._along_name_at(uv)
        at = (0.0, 0.0) if along else uv
        params = self._ask_sketch_text(
            text='',
            height_m=DEFAULT_TEXT_HEIGHT_M,
            unit=self._file_length_unit(),
            font=DEFAULT_FONT,
            angle=0.0,
            along=along,
            construction=False,
            at=at,
        )
        if params is None:
            return
        params.setdefault('at', at)
        edit = apply_text(self._editor.text(), placed, params)
        self._apply_text_source_edit(edit)

    def _on_sketch_text_edit(self, entity) -> None:
        """Re-open Sketch Text on an existing overlay entity."""
        from kenforma.ui.sketch_constraint import OverlayText
        from kenforma.ui.sketch_emit import (
            DEFAULT_FONT, DEFAULT_TEXT_HEIGHT_M, apply_text_edit,
        )

        if not isinstance(entity, OverlayText):
            return
        placed = getattr(self._viewport, 'sketch_plane', None)
        at = entity.at_uv or (0.0, 0.0)
        params = self._ask_sketch_text(
            text=entity.content,
            height_m=entity.height if entity.height else DEFAULT_TEXT_HEIGHT_M,
            unit=self._file_length_unit(),
            font=entity.font or DEFAULT_FONT,
            angle=entity.angle,
            along=entity.along or '',
            construction=bool(entity.construction),
            at=at,
            name=entity.name or None,
        )
        if params is None:
            return
        params.setdefault('at', at)
        edit = apply_text_edit(self._editor.text(), placed, entity, params)
        self._apply_text_source_edit(edit)

    def _apply_text_source_edit(self, edit) -> None:
        from kenforma.ui.picking import Refusal

        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Sketch text'):
            return
        self._rebind_sitting_lineno(
            int(getattr(edit, 'sketch_lineno', 0) or 0),
            str(getattr(edit, 'sketch_function', '') or ''),
            getattr(edit, 'sketch_body_key', ()))
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(
            getattr(edit, 'summary', '') or 'Sketch text')
        self._refresh_overlay_lines()
        self._statusbar.hold_message()
        self._run_now_after_sketch_edit()
        self._refresh_overlay_lines()

    def _start_sketch_corner(self, kind: str) -> None:
        """Resolve a selected corner, or arm a pick session. One dialog, one undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_constraint import OverlayLine, OverlayPoint
        from kenforma.ui.sketch_corner import resolve_corner

        selected = self._sketch_delete_targets()
        pool = getattr(self._viewport, 'overlay_entities', ()) or ()
        pair = resolve_corner(selected, pool)
        placed = getattr(self._viewport, 'sketch_plane', None)
        if placed is None:
            self._statusbar.show_error(
                str(pair) if isinstance(pair, Refusal)
                else 'Select a corner point or two lines that meet.')
            return
        if not isinstance(pair, Refusal):
            self._apply_sketch_corner(kind, selected, pair, pool)
            return
        lines = [item for item in selected if isinstance(item, OverlayLine)]
        points = [item for item in selected if isinstance(item, OverlayPoint)]
        if len(lines) >= 2:
            self._statusbar.show_error(str(pair))
            if getattr(self._viewport, 'set_selected_overlay_lines', None):
                self._viewport.set_selected_overlay_lines(())
            self._viewport._last_menu_overlay = None
            self._arm_sketch_corner(kind, announce=False)
            return
        seed = lines[0] if len(lines) == 1 and not points else None
        self._arm_sketch_corner(kind, seed=seed)
        self._viewport._last_menu_overlay = None

    def _arm_sketch_corner(self, kind: str, seed=None, *, announce: bool = True) -> None:
        """Arm the Fillet / Chamfer pick session. A line seed waits for its partner."""
        from kenforma.ui.sketch_click import selection_key
        from kenforma.ui.sketch_corner import prompt_for

        self._leave_smart_dimension_ui()
        self._refresh_overlay_lines()
        if getattr(self._viewport, 'set_corner_kind', None) is None:
            return
        self._viewport.set_corner_kind(kind)
        session = getattr(self._viewport, '_corner_session', None)
        if seed is not None and session is not None:
            live = seed
            want = selection_key(seed)
            if want is not None:
                for item in getattr(self._viewport, 'overlay_entities', ()) or ():
                    if selection_key(item) == want:
                        live = item
                        break
            session.pick(live, pool=getattr(
                self._viewport, 'overlay_entities', ()) or ())
            self._viewport.set_selected_overlay_lines(session.picks)
        self._refresh_sketch_on_plane_actions()
        if announce:
            self._statusbar.show_message(
                prompt_for(kind, len(getattr(
                    self._viewport, 'corner_picks', ()))))

    def _on_sketch_corner_cancelled(self) -> None:
        """Right-click while Fillet / Chamfer is armed. Same exit as Esc."""
        self._enter_sketch_select()

    def _on_sketch_corner_picked(self, payload) -> None:
        """A finished Fillet / Chamfer pick — open the size dialog, or say why not."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_corner import resolve_corner

        if isinstance(payload, Refusal):
            self._statusbar.show_error(str(payload))
            return
        if not payload or len(payload) != 2:
            return
        kind, selected = payload
        pool = getattr(self._viewport, 'overlay_entities', ()) or ()
        pair = resolve_corner(selected, pool)
        if isinstance(pair, Refusal):
            self._statusbar.show_error(str(pair))
            return
        self._apply_sketch_corner(kind, selected, pair, pool)

    def _apply_sketch_corner(self, kind, selected, pair, pool) -> None:
        """The existing ask_corner flow. One dialog, one undo."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_corner import (
            DEFAULT_CHAMFER_M, DEFAULT_FILLET_M, CornerPlan, commit_corner,
            file_angle_unit, file_length_unit, preview_parts,
        )

        placed = getattr(self._viewport, 'sketch_plane', None)
        getter = getattr(self._viewport, '_sketch_overlay', None)
        overlay = getter() if getter is not None else None
        if placed is None:
            self._statusbar.show_error(
                'Select a corner point or two lines that meet.')
            return
        start_m = DEFAULT_FILLET_M if kind == 'fillet' else DEFAULT_CHAMFER_M

        def on_change(plan):
            preview = preview_parts(pair[0], pair[1], plan)
            if overlay is not None:
                if isinstance(preview, Refusal):
                    overlay.set_corner_preview(())
                else:
                    kept, cut, d1, d2 = preview
                    overlay.set_corner_preview(kept, cut=cut, d1=d1, d2=d2)

        try:
            on_change(CornerPlan(kind=kind, distance_m=start_m))
            plan = self._ask_sketch_corner(
                kind=kind, distance_m=start_m,
                unit=file_length_unit(self._editor.text()),
                angle_unit=file_angle_unit(self._editor.text()),
                on_change=on_change, walls=pair)
            if plan is None:
                self._statusbar.show_message('Select. The sketch stays up.')
                return
            edit = commit_corner(
                self._editor.text(), placed, selected, plan, pool=pool)
            if isinstance(edit, Refusal):
                self._statusbar.show_error(str(edit))
                return
            label = getattr(edit, 'summary', '') or 'Sketch Fillet'
            if not self._write_sketch_source_edit(edit, label=label):
                return
            self._dirty = True
            self._update_title()
            self._statusbar.show_message(label)
            self._refresh_overlay_lines()
            self._statusbar.hold_message()
            self._run_now_after_sketch_edit()
            self._refresh_overlay_lines()
        finally:
            if overlay is not None:
                overlay.set_corner_preview(())
            self._refresh_sketch_on_plane_actions()

    def _ask_sketch_corner(self, **kwargs):
        from kenforma.ui.sketch_corner_dialog import ask_corner
        return ask_corner(self, **kwargs)

    def _delete_sketch_entity(self) -> None:
        """Delete the right-clicked sketch entity. One undo step.

        ``replace_spans`` is the only writer. ``setText`` would drop
        the undo history, so this path does not call it.
        """
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_delete import delete_entities
        from kenforma.ui.sketch_relation_delete import (
            delete_relation, is_relation_target,
        )

        selected = tuple(getattr(
            self._viewport, 'selected_overlay_lines', ()) or ())
        if not selected:
            panel = getattr(self, '_relations_panel', None)
            dock = getattr(self, '_relations_dock', None)
            try:
                rows = (
                    panel.selected_rows()
                    if panel is not None and self._dock_is_open(dock)
                    else ())
            except (AttributeError, RuntimeError):
                rows = ()
            if rows:
                self._delete_panel_relations(rows)
                return

        targets = self._sketch_delete_targets()
        placed = getattr(self._viewport, 'sketch_plane', None)
        if not targets or placed is None:
            self._statusbar.show_error(
                'Click a sketch line, arc, circle, point, or dimension first.')
            return
        if len(targets) == 1 and is_relation_target(targets[0]):
            edit = delete_relation(self._editor.text(), placed, targets[0])
            if isinstance(edit, Refusal):
                self._statusbar.show_error(str(edit))
                return
            dock = getattr(self, '_relations_dock', None)
            if not self._dock_is_open(dock):
                from kenforma.ui.sketch_relations import panel_deleted_status
                summary = panel_deleted_status(1)
            else:
                summary = getattr(edit, 'summary', '') or 'Deleted relation.'
            if not self._write_sketch_source_edit(edit, label=summary):
                return
            self._dirty = True
            self._update_title()
            self._hold_deleted_status(summary)
            clearer = getattr(self._viewport, 'clear_relation_selection', None)
            if callable(clearer):
                clearer()
            self._refresh_overlay_lines()
            self._request_sitting_findings()
            self._run_now_after_sketch_edit()
            self._apply_current_sketch_status()
            return
        edit = delete_entities(self._editor.text(), placed, targets)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        edits = tuple(getattr(edit, 'edits', ()) or ())
        if not edits:
            self._statusbar.show_error(
                'That sketch entity is not in the file.')
            return
        if not self._write_sketch_source_edit(
                edit, label=getattr(edit, 'summary', '') or 'Delete'):
            return
        self._dirty = True
        self._update_title()
        self._statusbar.show_message(getattr(edit, 'summary', '') or 'Deleted.')
        self._viewport._last_menu_overlay = None
        if getattr(self._viewport, 'set_selected_overlay_lines', None):
            self._viewport.set_selected_overlay_lines(())
        self._refresh_overlay_lines()
        self._run_now_after_sketch_edit()

    def _sketch_delete_targets(self) -> tuple:
        """The selection, or the entity under the click when nothing is selected."""
        selected = tuple(getattr(
            self._viewport, 'selected_overlay_lines', ()) or ())
        if selected:
            return selected
        relation = getattr(self._viewport, 'selected_relation', None)
        if relation is None:
            relation = getattr(self._viewport, 'last_menu_relation', None)
        if relation is not None:
            return (relation,)
        dimension = getattr(self._viewport, 'last_menu_dimension', None)
        if dimension is not None:
            return (dimension,)
        entity = getattr(self._viewport, 'last_menu_overlay', None)
        if entity is None:
            return ()
        return (entity,)

    def _edit_sketch_dimension(self) -> None:
        """Edit the one selected dimension. More than one names the prerequisite."""
        from kenforma.ui.context_menu import TIP_SKETCH_EDIT_ONE
        from kenforma.ui.sketch_click import OverlayDimension

        dims = [item for item in self._sketch_delete_targets()
                if isinstance(item, OverlayDimension)]
        if len(dims) != 1:
            self._statusbar.show_message(TIP_SKETCH_EDIT_ONE)
            return
        self._on_sketch_dimension_edit(dims[0].index)

    def _clear_sketch_on_plane(self) -> None:
        """Drop the overlay. The same exit as the confirm corner."""
        self._exit_sketch()

    def _sitting_sketch_name(self) -> str:
        """Feature name of the sitting sketch, or empty."""
        overlay = None
        getter = getattr(self._viewport, '_sketch_overlay', None)
        if callable(getter):
            try:
                overlay = getter()
            except (AttributeError, RuntimeError, TypeError):
                overlay = None
        finder = getattr(overlay, '_sitting_sketch_feature', None)
        feat = finder() if callable(finder) else None
        return str(getattr(feat, 'name', '') or '')

    def _idle_sketch_is_hidden(self, name: str) -> bool:
        """True when the named idle / unconsumed sketch is eye-hidden."""
        from kenforma.ui.sketch_normal_to import override_for_sketch

        if not name:
            return False
        part = getattr(self, '_last_part', None)
        for feat in getattr(part, 'features', ()) or ():
            if getattr(feat, 'kind', '') == 'sketch' and feat.name == name:
                shown = override_for_sketch(self, feat, name=name)
                if shown is None:
                    return not bool(getattr(feat, 'visible', True))
                return shown is False
        shown = override_for_sketch(self, name=name)
        return shown is False

    def _toggle_named_sketch_visibility(self, name: str) -> None:
        """Tree and viewport Show / Hide for one sketch (#3390)."""
        if not name:
            return
        from kenforma.ui.sketch_normal_to import (
            apply_idle_sketch_visibility,
            remember_user_sketch_visibility,
        )

        part = getattr(self, '_last_part', None)
        feat = None
        for node in getattr(part, 'features', ()) or ():
            if getattr(node, 'kind', '') == 'sketch' and node.name == name:
                feat = node
                break
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        if tree is not None:
            target = feat
            if target is None:
                finder = getattr(tree, 'idle_row_named', None)
                target = finder(name) if callable(finder) else None
            toggle = getattr(tree, '_toggle_visibility', None)
            if target is not None and callable(toggle):
                toggle(target, tree._eye_button_for(target))
                return
        hidden = self._idle_sketch_is_hidden(name)
        ident = None
        for row in getattr(self._viewport, '_idle_sketches', ()) or ():
            if row and row[0] == name:
                ident = row[3] if len(row) > 3 else None
                break
        if ident is None:
            from kenforma.ui.sketch_normal_to import idle_sketch_tree_items

            for row in idle_sketch_tree_items(self, part):
                if row.name == name:
                    ident = row.ident
                    break
        remember_user_sketch_visibility(
            self, feat, hidden, ident=ident, name=name)
        apply_idle_sketch_visibility(self, part)

    def _exit_sketch(self) -> None:
        """Leave the sketch. Menu, ring west, confirm corner, and Enter.

        An entity still in progress is dropped and nothing is written
        for it. Completed geometry stays in the file. Menu, ring west,
        the confirm corner, and unconsumed Enter all come through here.
        Esc does not.
        """
        from kenforma.ui.sketch_on_plane import STOPPED
        from kenforma.ui.sketch_normal_to import snapshot_exit_sketch_aabb

        snapshot_exit_sketch_aabb(self)
        self._shape_reset_length()
        viewport = self._viewport
        if getattr(viewport, 'cancel_sketch_stroke', None) is not None:
            viewport.cancel_sketch_stroke()
        session = getattr(viewport, '_constraint_session', None)
        if session is not None and getattr(session, 'cancel', None):
            session.cancel()
        corner = getattr(viewport, '_corner_session', None)
        if corner is not None and getattr(corner, 'cancel', None):
            corner.cancel()
        self._leave_smart_dimension_ui()
        self._sketch_on_plane.stop()
        self._sitting_sketch_node = None
        self._set_toolbar_plane_targets(False)
        self._viewport.clear_sketch_plane()
        self._sketch_on_plane_action.setChecked(False)
        self._refresh_sketch_on_plane_actions()
        self._refresh_authoring_chrome()
        self._reset_sketch_history_depths(clear_shared=True)
        self._refresh_undo_redo_actions()
        self._restore_sketch_entry_view()
        self._statusbar.release_hold()
        self._statusbar.show_message(STOPPED)

    def _reset_sketch_history_depths(self, *, clear_shared: bool = False) -> None:
        """Sketch enter / exit: the floor is the buffer as it sits now."""
        self._sketch_undo_depth = 0
        self._sketch_redo_depth = 0
        if clear_shared:
            # Draw mode is already the new value. Enter remembers the
            # pre-sketch buffer; exit collapses a changed session to
            # one shared source snapshot. Chrome hide stays (#3336).
            if bool(getattr(self._viewport, 'sketch_draw_mode', False)):
                self._capture_sketch_session_source()
                self._clear_shared_history(chrome=False)
            else:
                self._commit_sketch_session_history()
        self._sketch_floor_seq = self._newer_peer_seq()

    def _capture_sketch_session_source(self) -> None:
        """Remember the buffer at sketch enter for a later session snapshot."""
        editor = getattr(self, '_editor', None)
        self._sketch_session_source = (
            editor.text() if editor is not None else '')

    def _commit_sketch_session_history(self) -> None:
        """Drop sketch-era source/typed; push one snapshot if the file moved."""
        before = getattr(self, '_sketch_session_source', None)
        if before is None:
            return
        self._sketch_session_source = None
        editor = getattr(self, '_editor', None)
        after = editor.text() if editor is not None else ''
        self._clear_shared_history(chrome=False)
        if editor is None or before == after:
            return
        self._push_sketch_session_source(before, after)

    def _push_sketch_session_source(self, before: str, after: str) -> None:
        """One feature source command whose QScintilla undo matches it.

        The buffer already holds ``after``. Rewriting it as one
        QScintilla step must not flip ``_dirty``: teardown sets that
        flag false before ``_exit_sketch``, and a save prompt there
        would hang offscreen.
        """
        editor = getattr(self, '_editor', None)
        if editor is None or before == after:
            return
        was_dirty = bool(getattr(self, '_dirty', False))
        self._sketch_history_guard = True
        try:
            blocker = getattr(editor, 'blockSignals', None)
            blocked = False
            if callable(blocker):
                blocker(True)
                blocked = True
            try:
                editor.setText(before)
                if not self._replace_feature_source(after, label='Sketch'):
                    editor.setText(after)
            finally:
                if blocked:
                    blocker(False)
        finally:
            self._sketch_history_guard = False
            self._dirty = was_dirty
            self._update_title()

    def _enter_sketch_select(self) -> None:
        """Drop the armed tool. The sketch stays."""
        from kenforma.ui.sketch_draw import TOOL_SELECT

        self._leave_smart_dimension_ui()
        if getattr(self._viewport, 'set_sketch_tool', None) is not None:
            self._viewport.set_sketch_tool(TOOL_SELECT)
        self._refresh_sketch_on_plane_actions()
        self._statusbar.show_message('Select. The sketch stays up.')

    def _sketch_in_progress(self) -> bool:
        """A stroke or a constraint pick that Esc should cancel only."""
        viewport = self._viewport
        session = getattr(viewport, '_draw_session', None)
        if session is not None and getattr(session, 'pending', False):
            return True
        picks = getattr(viewport, '_constraint_session', None)
        if picks is not None and getattr(picks, 'pending', False):
            return True
        corner = getattr(viewport, '_corner_session', None)
        return bool(corner is not None and getattr(corner, 'pending', False))

    def _sketch_escape_tool(self) -> str:
        """The armed tool name, or ``select`` when nothing is armed."""
        from kenforma.ui.sketch_esc import SELECT

        viewport = self._viewport
        if getattr(viewport, 'constraint_kind', None):
            return str(viewport.constraint_kind)
        if getattr(viewport, 'corner_kind', None):
            return str(viewport.corner_kind)
        if getattr(viewport, 'trim_kind', None):
            return str(viewport.trim_kind)
        if getattr(viewport, 'smart_dimension', False):
            return 'smart_dimension'
        tool = getattr(viewport, 'sketch_tool', None) or 'auto'
        return tool if tool else SELECT

    def _cancel_sketch_in_progress(self) -> None:
        """Drop the entity in progress. The tool stays armed."""
        self._shape_reset_length()
        viewport = self._viewport
        if getattr(viewport, 'cancel_sketch_stroke', None) is not None \
                and viewport.cancel_sketch_stroke():
            self._statusbar.show_message(
                'Cancelled the stroke. The tool stays armed.')
            return
        session = getattr(viewport, '_constraint_session', None)
        if session is not None and session.cancel():
            self._statusbar.show_message(
                'Cancelled the pick. The tool stays armed.')
            return
        corner = getattr(viewport, '_corner_session', None)
        if corner is not None and corner.cancel():
            if getattr(viewport, 'set_selected_overlay_lines', None):
                viewport.set_selected_overlay_lines(())
            self._statusbar.show_message(
                'Cancelled the pick. The tool stays armed.')

    def _cancel_sketch_on_plane(self) -> bool:
        """Esc drops one rung. It never leaves the sketch.

        An entity in progress is cancelled and the tool stays. The next
        Esc returns to Select. A sketch that is only waiting for a face
        still cancels that pick, because no sketch is sitting yet.
        """
        from kenforma.ui.sketch_esc import SELECT, sketch_escape

        plane = getattr(self._viewport, 'sketch_plane', None)
        if plane is None:
            if self._cancel_sketch_plane_pick():
                return True
            active = bool(getattr(self, '_sketch_on_plane', None)
                          and self._sketch_on_plane.active)
            if not active:
                return False
            self._sketch_on_plane.stop()
            self._sketch_on_plane_action.setChecked(False)
            self._refresh_sketch_on_plane_actions()
            self._refresh_authoring_chrome()
            return True
        before_progress = self._sketch_in_progress()
        before_tool = self._sketch_escape_tool()
        before_selected = bool(self._viewport.selected_overlay_lines) or bool(
            getattr(self._viewport, 'selected_relation', None))
        progress, tool, selected, open_ = sketch_escape(
            in_progress=before_progress, tool=before_tool,
            selected=before_selected, sketch_open=True)
        if not open_:
            return False
        if before_progress and not progress:
            self._cancel_sketch_in_progress()
            return True
        mirror = getattr(self._viewport, '_dynamic_mirror', None)
        if mirror is not None and mirror.armed:
            from kenforma.ui.sketch_dynamic_mirror import STATUS_ENDED
            from kenforma.ui.sketch_draw import TOOL_DYNAMIC_MIRROR
            mirror.disarm()
            self._sync_dynamic_mirror_overlay()
            if before_tool == TOOL_DYNAMIC_MIRROR:
                self._enter_sketch_select()
            else:
                from kenforma.ui.sketch_flyouts import sync_sketch_toolbar
                sync_sketch_toolbar(self)
                self._refresh_sketch_on_plane_actions()
            self._statusbar.show_message(STATUS_ENDED)
            return True
        # Item 6: the stroke and the constraint consume Esc first and
        # write nothing. The jump highlight clears on a later Esc,
        # still without writing, before the rest of the ladder.
        session = getattr(self._viewport, '_dof', None)
        listed = bool(getattr(session, 'list_open', False))
        if getattr(self._viewport, 'clear_dof_highlight', None) is not None \
                and self._viewport.clear_dof_highlight():
            end_cycle = getattr(self._viewport, 'end_dof_tab_cycle', None)
            if end_cycle is not None:
                end_cycle()
            if listed:
                self._statusbar.show_message('Closed the conflict list.')
            else:
                self._statusbar.show_message('Cleared the DOF highlight.')
            return True
        if before_tool != SELECT and tool == SELECT:
            self._enter_sketch_select()
            return True
        if before_selected and not selected:
            self._viewport.set_selected_overlay_lines(())
            clearer = getattr(self._viewport, 'clear_relation_selection', None)
            if callable(clearer):
                clearer()
            self._statusbar.show_message(
                'Selection cleared. The sketch stays up.')
            return True
        self._statusbar.show_message(
            "Esc doesn't leave the sketch. Use Exit Sketch.")
        return True

    def _sketch_plane_session(self):
        session = getattr(self, '_sketch_plane_pick', None)
        if session is None:
            from kenforma.ui.sketch_plane_command import SketchPlanePick
            session = self._sketch_plane_pick = SketchPlanePick()
        return session

    def _sketch_plane_pick_active(self) -> bool:
        session = getattr(self, '_sketch_plane_pick', None)
        return bool(session is not None and session.active)

    def _start_sketch_on_plane(self) -> None:
        """Right-click Sketch on plane.

        A planar face or an origin plane that is already selected opens
        immediately. Otherwise the status bar asks for a pick, the
        three origin planes are shown, and Esc restores the previous
        status line without writing.
        """
        from kenforma.ui.sketch_on_plane import NEED_A_PART, NOT_A_PART
        from kenforma.ui.sketch_plane_command import (
            PROMPT, SketchPlaneOwner, classify_hit, stable_placed,
        )

        if getattr(self._mate_result, 'assembly', None) is not None:
            self._statusbar.show_error(NOT_A_PART)
            return
        part = getattr(self, '_last_part', None)
        if part is None:
            self._statusbar.show_error(NEED_A_PART)
            return

        chosen = self._preselected_sketch_plane(part)
        if chosen is not None:
            self._open_sketch_on(stable_placed(part, chosen))
            return

        label = getattr(self._statusbar, '_msg_label', None)
        previous = label.text() if label is not None else ''
        self._sketch_plane_status_before = previous
        self._sketch_plane_pending = None
        self._sketch_plane_took = False
        self._reveal_origin_planes(part)
        setter = getattr(self._viewport, 'set_sketch_plane_picking', None)
        if callable(setter):
            setter(True)

        owner = SketchPlaneOwner(self)
        self._sketch_plane_owner = owner

        def pick_filter(hit):
            kind, payload = classify_hit(hit, self._last_part)
            if kind == 'accept':
                self._sketch_plane_pending = stable_placed(
                    self._last_part, payload)
                return None
            if kind == 'refuse':
                self._sketch_plane_pending = None
                return payload or PROMPT
            self._sketch_plane_pending = None
            return PROMPT

        def on_preview(_hit):
            self._sketch_plane_took = True
            placed = self._sketch_plane_pending
            if getattr(placed, 'kind', None) == 'plane':
                self._preview_sketch_plane(placed)
            label = getattr(self._statusbar, '_msg_label', None)
            if label is not None and label.text() != PROMPT:
                self._statusbar.show_message(PROMPT)

        def on_commit():
            placed = getattr(self, '_sketch_plane_pending', None)
            self._sketch_plane_pending = None
            self._leave_sketch_plane_chrome()
            if placed is not None:
                self._open_sketch_on(placed)

        self._sketch_plane_session().start(
            owner,
            pick_filter=pick_filter,
            on_preview=on_preview,
            on_commit=on_commit,
        )
        self._statusbar.show_message(PROMPT)

    def _preselected_sketch_plane(self, part):
        """A planar face or origin plane already selected, or None."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_on_plane import (
            SketchOnPlane, place_on_datum, place_on_identifier,
            place_on_standard,
        )
        from kenforma.ui.sketch_plane_command import origin_plane_key

        key = getattr(self, '_selected_datum_key', '') or ''
        if not key:
            key = self._tree_origin_plane_key()
        if key:
            standard = origin_plane_key(key) or (
                key if key in ('xy', 'xz', 'yz') else '')
            if standard:
                placed = place_on_standard(standard)
            else:
                placed = place_on_datum(part, key)
            if isinstance(placed, SketchOnPlane):
                return placed
        identifier = getattr(self, '_selected_face_identifier', '') or ''
        if not identifier:
            return None
        placed = place_on_identifier(identifier, part)
        if isinstance(placed, SketchOnPlane):
            return placed
        if isinstance(placed, Refusal):
            return None
        return None

    def _tree_origin_plane_key(self) -> str:
        from kenforma.ui.sketch_plane_command import pick_key_for_plane

        tree = getattr(self._viewport, '_feature_tree_widget', None)
        widget = getattr(tree, '_tree', None)
        if widget is None:
            return ''
        item = widget.currentItem()
        if item is None:
            return ''
        try:
            from PyQt6.QtCore import Qt
            data = item.data(0, Qt.ItemDataRole.UserRole)
        except (AttributeError, RuntimeError, TypeError):
            return ''
        if not data or data[0] != 'plane':
            return ''
        return pick_key_for_plane(data[1])

    def _on_origin_plane_selected(self, key: str) -> None:
        self._selected_datum_key = key or ''
        if key:
            self._selected_face_identifier = ''

    def _on_sketch_datum_hovered(self, key: str) -> None:
        if not self._sketch_plane_pick_active() or not key:
            return
        session = self._sketch_plane_session()
        self._sketch_plane_took = False
        session.offer_pick(key)

    def _on_sketch_datum_picked(self, key: str) -> None:
        if getattr(self, '_new_part_picking', False):
            from kenforma.ui.picking import FacePick

            instance = getattr(self, '_selected_instance_name', '') or ''
            self._on_new_part_host_pick(FacePick(
                instance_name=instance,
                face_identifier=str(key or ''),
            ))
            return
        if self._sketch_plane_pick_active():
            self._click_sketch_plane(key)
            return
        if getattr(self, '_sketch_on_plane', None) is not None \
                and self._sketch_on_plane.active:
            self._open_toolbar_plane(key)

    def _on_sketch_plane_missed(self) -> None:
        """A click met no face and no drawn origin quad."""
        from kenforma.ui.sketch_plane_command import MISSED_PLANE

        picking = self._sketch_plane_pick_active()
        toolbar = (getattr(self, '_sketch_on_plane', None) is not None
                   and self._sketch_on_plane.active)
        if not picking and not toolbar:
            return
        self._statusbar.show_message(MISSED_PLANE)

    def _set_toolbar_plane_targets(self, on: bool) -> None:
        """Show the origin quads while the toolbar Sketch button is on.

        The right-click session owns the same flag. This does not
        steal it. Off restores the visibility that pick turned on.
        """
        if self._sketch_plane_pick_active():
            return
        if on:
            part = getattr(self, '_last_part', None)
            if part is not None:
                self._reveal_origin_planes(part)
            setter = getattr(self._viewport, 'set_sketch_plane_picking', None)
            if callable(setter):
                setter(True)
            return
        self._leave_sketch_plane_chrome()

    def _open_toolbar_plane(self, key: str) -> None:
        """A ray hit on a drawn quad, after the toolbar Sketch button."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_on_plane import (
            SketchOnPlane, place_on_datum, place_on_standard,
        )
        from kenforma.ui.sketch_plane_command import origin_plane_key

        standard = origin_plane_key(key) or (
            key if key in ('xy', 'xz', 'yz') else '')
        if standard:
            placed = place_on_standard(standard)
        else:
            placed = place_on_datum(getattr(self, '_last_part', None), key)
        if isinstance(placed, Refusal):
            self._statusbar.show_error(str(placed))
            return
        if not isinstance(placed, SketchOnPlane):
            return
        before = self._editor.text()
        self._open_sketch_on(placed)
        if self._editor.text() == before or self._sketch_plane_pick_active():
            return
        setter = getattr(self._viewport, 'set_sketch_plane_picking', None)
        if callable(setter):
            setter(False)

    def _hover_sketch_plane_face(self, hud) -> None:
        from kenforma.ui.picking import FacePick
        from kenforma.ui.sketch_plane_command import (
            NOT_FLAT, PROMPT, solid_in_front,
        )

        identifier = getattr(hud, 'identifier', '') or ''
        if not identifier:
            result = getattr(self._viewport, '_last_pick_result', None)
            if solid_in_front(result) and not getattr(result, 'face', None):
                self._sketch_plane_took = False
                self._sketch_plane_session().offer_pick(result)
                return
            label = getattr(self._statusbar, '_msg_label', None)
            if label is not None and label.text() == NOT_FLAT:
                self._statusbar.show_message(PROMPT)
            return
        hit = FacePick(
            getattr(hud, 'instance_name', '') or '', identifier)
        self._sketch_plane_took = False
        self._sketch_plane_session().offer_pick(hit)
        if getattr(self, '_sketch_plane_pending', None) is None:
            self._clear_hover_face()

    def _click_sketch_plane(self, hit) -> None:
        """A click while picking. A refusal stays in the mode."""
        from kenforma.ui.sketch_plane_command import classify_hit

        if not self._sketch_plane_pick_active():
            return
        kind, _payload = classify_hit(hit, getattr(self, '_last_part', None))
        if kind == 'miss':
            from kenforma.ui.sketch_plane_command import MISSED_PLANE
            self._statusbar.show_message(MISSED_PLANE)
            return
        session = self._sketch_plane_session()
        self._sketch_plane_took = False
        session.offer_pick(hit)
        if self._sketch_plane_took and session.active:
            session.commit()

    def _preview_sketch_plane(self, placed) -> None:
        if placed is None:
            return
        if getattr(placed, 'kind', None) == 'plane':
            ident = str(getattr(placed, 'identifier', '') or '')
            key = ident.lower() if ident.lower() in ('xy', 'xz', 'yz') else ident
            setter = getattr(self._viewport, '_set_hovered_datum', None)
            if callable(setter):
                setter(key)
            self._clear_hover_face()
            return
        self._highlight_face(
            getattr(placed, 'instance_name', '') or '',
            getattr(placed, 'identifier', '') or '')

    def _clear_hover_face(self) -> None:
        gl = self._gl()
        if gl is None or not hasattr(gl, 'clear_hover_face'):
            return
        try:
            gl.clear_hover_face()
        except (AttributeError, RuntimeError, TypeError):
            pass

    def _reveal_origin_planes(self, part) -> None:
        from kenforma.ui.sketch_overlay import (
            plane_is_visible, set_plane_visible,
        )

        saved = []
        planes = []
        for attr in ('XY_plane', 'XZ_plane', 'YZ_plane'):
            plane = getattr(part, attr, None)
            if plane is not None:
                planes.append(plane)
        planes.extend(getattr(part, 'datum_planes', ()) or ())
        for plane in planes:
            saved.append((plane, plane_is_visible(plane)))
            set_plane_visible(plane, True)
        self._origin_planes_before = saved
        overlay = None
        ask = getattr(self._viewport, '_sketch_overlay', None)
        if callable(ask):
            overlay = ask()
        if overlay is not None and hasattr(overlay, 'update'):
            try:
                overlay.update()
            except (AttributeError, RuntimeError):
                pass
        tree = getattr(self._viewport, '_feature_tree_widget', None)
        rebuild = getattr(tree, '_rebuild_tree', None)
        if callable(rebuild):
            try:
                rebuild()
            except (AttributeError, RuntimeError):
                pass

    def _restore_origin_planes(self) -> None:
        saved = getattr(self, '_origin_planes_before', None)
        self._origin_planes_before = None
        if not saved:
            return
        from kenforma.ui.sketch_overlay import set_plane_visible

        if isinstance(saved, dict):
            part = getattr(self, '_last_part', None)
            if part is None:
                return
            for attr, visible in saved.items():
                plane = getattr(part, attr, None)
                if plane is not None:
                    set_plane_visible(plane, bool(visible))
            return
        for plane, visible in saved:
            if plane is not None:
                set_plane_visible(plane, bool(visible))

    def _leave_sketch_plane_chrome(self) -> None:
        setter = getattr(self._viewport, 'set_sketch_plane_picking', None)
        if callable(setter):
            setter(False)
        self._restore_origin_planes()

    def _cancel_sketch_plane_pick(self) -> bool:
        """Esc while picking. No source write. Previous status returns."""
        if not self._sketch_plane_pick_active():
            return False
        self._sketch_plane_session().cancel()
        return True

    def _restore_sketch_plane_pick(self) -> None:
        """Owner cancel. The session has already ended."""
        previous = getattr(self, '_sketch_plane_status_before', '')
        self._sketch_plane_pending = None
        self._sketch_plane_took = False
        self._leave_sketch_plane_chrome()
        self._statusbar.show_message(previous)

    def _open_sketch_on(self, placed) -> None:
        """Write an empty sketch on ``placed`` and sit the overlay on it."""
        from kenforma.ui.picking import Refusal
        from kenforma.ui.sketch_emit import open_sketch
        from kenforma.ui.sketch_plane_command import stable_placed

        if placed is None:
            return
        placed = stable_placed(getattr(self, '_last_part', None), placed)
        edit = open_sketch(self._editor.text(), placed)
        if isinstance(edit, Refusal):
            self._statusbar.show_error(str(edit))
            return
        from kenforma.ui.sketch_plane_command import text_change_span
        span = text_change_span(self._editor.text(), edit.text)
        if span is not None:
            start, end, expected, replacement = span
            refusal = self._apply_replace_spans(
                [(start, end, expected, replacement)],
                label='Sketch on plane',
                source_undo=self._feature_source_undo(),
            )
            if refusal:
                self._statusbar.show_error(refusal)
                return
        if edit.call_line:
            self._editor.go_to_line(edit.call_line)
        self._dirty = True
        self._update_title()
        # load_part clears the overlay, so the run goes first and the
        # sitting frame is put back on the part that just rebuilt.
        self._run_now_after_sketch_edit()
        self._apply_sketch_plane(placed)
        self._statusbar.show_message(edit.summary)

    def _refresh_section_actions(self) -> None:
        """Enable what can act, tick what is on.

        Returns early before the actions exist: a selection can be
        reported while the docks are still being built, which is before
        :meth:`_setup_section_actions` has run.
        """
        if getattr(self, '_section_clear_action', None) is None:
            return
        cutting = getattr(self._viewport, 'section_plane', None) is not None
        self._section_face_action.setEnabled(
            bool(getattr(self, '_selected_face_identifier', ''))
            and getattr(self, '_last_part', None) is not None)
        self._section_drag_action.setEnabled(cutting)
        self._section_drag_action.setChecked(
            bool(getattr(self._viewport, 'section_drag_mode', False)))
        self._section_flip_action.setEnabled(cutting)
        self._section_clear_action.setEnabled(cutting)
        from kenforma.ui.drawing_context import sync_part_enabled
        sync_part_enabled(self, (
            self._section_face_action,
            self._section_drag_action,
            self._section_flip_action,
            self._section_clear_action,
        ))

    def _part_bbox(self):
        """The scene on screen, in metres, or None.

        A part uses ``bbox_si``. An assembly unions every drawn
        instance's world AABB: the unposed box transformed by
        ``instance_world_transform`` (instance pose × part pose),
        skipping featureless parts. Reads ``_viewport._assembly``,
        which load / clear keep current — not a leftover run result.
        None for a failed run, an empty assembly, and a Part old
        enough not to have ``bbox_si`` — every one of which means the
        same thing to a section: place the plane at the origin and let
        the user drag it.
        """
        from kenforma.ui.gl.compiler import (
            instance_world_transform, part_is_featureless,
        )
        from kenforma.ui.safe_camera import world_aabb

        # Current scene only. ``_mate_result.assembly`` can outlive
        # File → New / Close; ``_viewport._assembly`` is cleared there.
        assembly = getattr(getattr(self, '_viewport', None),
                           '_assembly', None)
        instances = getattr(assembly, 'instances', None) or ()
        if instances:
            lo = hi = None
            for inst in instances:
                part = getattr(inst, 'part', None)
                if part is None or part_is_featureless(part):
                    continue
                unposed = getattr(part, '_unposed_bbox_si', None)
                try:
                    box = unposed() if callable(unposed) else part.bbox_si()
                except (AttributeError, RuntimeError, TypeError, ValueError):
                    continue
                try:
                    transform = instance_world_transform(inst)
                except (AttributeError, RuntimeError, TypeError, ValueError):
                    transform = getattr(inst, 'transform', None)
                world = world_aabb(box[0], box[1], transform)
                if world is None:
                    continue
                wlo, whi = world
                if lo is None:
                    lo = [float(v) for v in wlo]
                    hi = [float(v) for v in whi]
                else:
                    lo = [min(a, b) for a, b in zip(lo, wlo)]
                    hi = [max(a, b) for a, b in zip(hi, whi)]
            if lo is not None:
                return (tuple(lo), tuple(hi))

        part = getattr(self, '_last_part', None)
        if part is None:
            return None
        try:
            return part.bbox_si()
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None

    def _section_by_key(self, key: str) -> None:
        """One of the three orthogonal planes, through the part."""
        from kenforma.ui.section_plane import (
            eye_of, facing_camera, plane_for_key,
        )

        plane = plane_for_key(key, self._part_bbox())
        if plane is None:                              # pragma: no cover
            return
        camera = getattr(getattr(self._viewport, '_gl_widget', None),
                         '_camera', None)
        plane = facing_camera(plane, eye_of(camera))
        self._apply_section(plane)

    def _section_by_face(self, identifier: str = '') -> None:
        """A section along a named face.

        The face's own frame gives both the normal and a point on it, so
        the cut lands exactly on the face and opens what is behind it.
        A face the binder cannot predict — and a cylinder, which gives
        an axis rather than a plane — is refused with the reason, not
        with a plane guessed from an axis.

        ``identifier`` defaults to the Named faces panel's selection,
        which is where the View menu's entry gets it. U2 step 3 passes
        the face **under the cursor** instead — the design note calls
        this the one line the context menu needed, and it is this
        argument.
        """
        from kenforma.geometry.face_frame import named_face_frame
        from kenforma.geometry.registry import FaceNotActiveError
        from kenforma.ui.section_plane import plane_from_frame

        identifier = identifier or getattr(
            self, '_selected_face_identifier', '')
        part = getattr(self, '_last_part', None)
        if not identifier or part is None:
            self._statusbar.show_error(
                'Select a face in the Named faces panel first — a section '
                'through one needs the face to say which way it points.')
            return
        try:
            frame = named_face_frame(part, identifier)
        except (FaceNotActiveError, KeyError, ValueError) as exc:
            # A face a later feature consumed — split, removed, absorbed,
            # merged. The registry's own message names the feature that
            # took it, which is the useful half and the reason this is
            # reported rather than swallowed.
            self._statusbar.show_error(str(exc))
            return
        plane = plane_from_frame(frame, label=identifier)
        if plane is None:
            self._statusbar.show_error(
                f'{identifier} is not a flat face this can cut along. '
                f'Pick a planar face, or use one of the three standard '
                f'planes.')
            return
        self._apply_section(plane)

    def _apply_section(self, plane) -> None:
        """Hand a plane to the viewport and say what happened."""
        from kenforma.ui.section_plane import describe

        if not self._viewport.set_section_plane(plane):
            self._statusbar.show_error(
                'The 3D view cannot section right now — it has no OpenGL '
                'surface yet. Run the part (F5) and try again.')
            self._refresh_section_actions()
            return
        self._statusbar.show_message(describe(plane))
        self._refresh_section_actions()

    def _toggle_section_drag(self) -> None:
        """Turn the drag-the-cut gesture on or off, and say so."""
        on = not getattr(self._viewport, 'section_drag_mode', False)
        self._viewport.set_section_drag_mode(on)
        on = bool(getattr(self._viewport, 'section_drag_mode', False))
        self._statusbar.show_message(
            'Drag up and down to move the cut along its normal. Orbiting '
            'is off while this is on.' if on else
            'Orbiting again.' if self._viewport.section_plane is not None
            else 'Set a cutting plane first — View ▸ Section.')
        self._refresh_section_actions()

    def _flip_section(self) -> None:
        """Keep the other half."""
        plane = getattr(self._viewport, 'section_plane', None)
        if plane is None:
            return
        self._apply_section(plane.flipped())

    def _clear_section(self) -> None:
        from kenforma.ui.section_plane import describe

        if self._viewport.clear_section():
            self._statusbar.show_message(describe(None))
        self._refresh_section_actions()

    def _on_section_changed(self, plane) -> None:
        """The viewport moved or dropped the cut — usually a drag.

        The status line rather than a dialog, and no file write of any
        kind: this is the signal a section produces, and its whole
        output is one line of text and a picture.
        """
        from kenforma.ui.section_plane import describe

        self._statusbar.show_message(describe(plane))
        self._refresh_section_actions()
