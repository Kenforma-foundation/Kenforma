"""
kenforma.ui.sketch_dof
======================
Sketch DOF chip, jump, conflict list, and on-demand diagnosis. No Qt.

Backlog 9b plus 9c. The conflict list, Remove's source edit, and the
byte-column conversion are 9c. Diagnosis uses 9d's
``entity_dof(..., should_stop=)``, ``EntityDof.state``, and the
``redundant`` / ``conflicting`` finding codes. This module does
not import Qt and does not edit ``kenforma/sketch/`` or
``kenforma/solver/``.

``paintEvent`` is not in here. Callers read
:meth:`DofSession.current_report` and paint that. A report whose
generation is not the session's current generation is not current.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from typing import Callable, Optional

from kenforma.solver.config import ConstraintSystemStatus, EntityDofReport
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_dangling import dangling_relations
from kenforma.ui.sketch_status import (
    chip_paint_text,
    chip_text_jumps,
    is_dimension_finding,
    is_redundant_dimension_chip,
    redundant_dimension_findings,
    report_chip_secondary,
    report_chip_text,
)

#: Empty Unsolvable plate. No Remove buttons. Not a Decision 5 literal.
UNSOLVABLE_EMPTY_LINE = (
    'The solver could not place this sketch. '
    'Undo the last change or remove a relation.'
)

#: Decision 5 pins. Tests compare the quoted literals, not these names.
_REMOVE_LOOP = (
    "Can't remove this constraint: several constraints share this "
    "call, from a loop or a comprehension. Nothing was changed."
)
_REMOVE_MULTI = (
    "Can't remove this constraint: that call registers several "
    "constraints. Nothing was changed."
)
_REMOVE_HELPER = (
    "Can't remove this constraint: the call is in a helper or "
    "another file. Nothing was changed."
)
_REMOVE_CHANGED_LINE = (
    "Can't remove this constraint: that line has changed since "
    "the sketch was run. Nothing was changed."
)
_REMOVE_SPAN_CHANGED = (
    "Can't remove this constraint: the call changed since the "
    "sketch was run. Nothing was changed."
)
_REMOVE_ORIGIN_UNSET = (
    "Can't remove this constraint: its source was not recorded. "
    "Nothing was changed."
)
_REMOVE_NOT_STATEMENT = (
    "Can't remove this constraint: the call is not its own "
    "statement. Nothing was changed."
)


#: Drawn entities at or under which selecting a sketch, a standalone
#: ``load_part``, and the post-rerun request for a stroke or a
#: constraint diagnose automatically. Points, the origin, and
#: constraints are not in the count. 24 is the cold 24-line rectangle
#: budget from the spec; phase 2 may raise it on a measured cold run.
DOF_AUTO_DIAGNOSIS_MAX_ENTITIES = 24

#: Between-phase budget for an automatic request. A chip click and
#: Remove do not consult it. Passed to 9d's ``entity_dof`` as
#: ``should_stop``; a partial report (``complete`` false) is the
#: stop. The clock starts when :meth:`flush` begins, not when the
#: request was queued — a deferred ``QTimer`` delivery must not eat
#: the budget (#3374).
AUTOMATIC_DIAGNOSIS_BUDGET_S = 0.200

#: Hard bound for a diagnosis that never completes a report. The
#: worker uses this clock, not the 200 ms UI-thread budget. Shown
#: on the chip so the overlay does not stay on ``DOF pending``.
DIAGNOSIS_TIMEOUT_S = 5.0
DOF_FAILED_STATUS = 'DOF check failed. Click the chip to retry.'
DOF_TIMEOUT_STATUS = 'DOF check timed out. Click the chip to retry.'
DOF_STOPPED_STATUS = (
    'DOF check stopped after 200 ms. Click the chip to finish it.'
)
DOF_FAILED_CHIP = 'DOF failed'
DOF_TIMEOUT_CHIP = 'DOF timed out'


def drawn_entity_count(sketch) -> int:
    """Lines, circles, arcs, and ellipses on ``sketch``.

    Points, the origin, constraints, curves, and polylines are not
    drawn entities for the auto-diagnosis gate.
    """
    if sketch is None:
        return 0
    from kenforma.sketch._entities_curve import SketchCircle, SketchEllipse
    from kenforma.sketch._entities_geom import SketchArc, SketchLine

    drawn = (SketchLine, SketchCircle, SketchArc, SketchEllipse)
    count = 0
    for entity in getattr(sketch, 'entities', ()) or ():
        if isinstance(entity, drawn):
            count += 1
    return count


def _underconstrained_ids(report, *, origin_id: Optional[str] = None) -> list[str]:
    """Registration order, ``UNDERCONSTRAINED`` only, origin skipped."""
    if report is None:
        return []
    by_id = getattr(report, 'by_id', None)
    if not by_id:
        return []
    ids: list[str] = []
    for entity_id, info in by_id.items():
        if origin_id is not None and entity_id == origin_id:
            continue
        state = getattr(info, 'state', None)
        if state is ConstraintSystemStatus.UNDERCONSTRAINED:
            ids.append(entity_id)
    return ids


def next_underconstrained(
    report,
    current_id,
    *,
    direction: int = 1,
    origin_id: Optional[str] = None,
) -> Optional[str]:
    """Next under-constrained id, wrapping. ``direction`` < 0 goes back.

    Order is ``report.by_id`` insertion order, which ``entity_dof``
    fills from sketch registration order. The origin is skipped when
    ``origin_id`` names it; a well-constrained origin is already
    absent from the under-constrained set. ``None`` when that set is
    empty. With no current id, forward starts at the first and back
    starts at the last.
    """
    ids = _underconstrained_ids(report, origin_id=origin_id)
    if not ids:
        return None
    step = -1 if direction < 0 else 1
    if current_id not in ids:
        return ids[-1] if step < 0 else ids[0]
    index = ids.index(current_id)
    return ids[(index + step) % len(ids)]


def tab_cycles(report, generation, current_generation) -> bool:
    """True only for a current report with an under-constrained entity.

    A missing report, a stale generation, and a report whose entities
    are all well, over, or unknown leave Tab on focus traversal.
    """
    if report is None or generation != current_generation:
        return False
    return bool(_underconstrained_ids(report))


def overlay_dimension_from_finding(finding, sketch=None):
    """The canvas dimension K6 named. Origin match only; else None.

    No last-kind fallback and no ``dim@0``. No
    ``redundant_constraints`` call.
    """
    from kenforma.ui.sketch_click import OverlayDimension

    origin = getattr(finding, 'origin', None)
    if origin is None or sketch is None:
        return None
    label = getattr(finding, 'label', '') or 'dimension'
    lineno = int(getattr(origin, 'line', 0) or 0)
    for index, expr in enumerate(getattr(sketch, 'constraints', ()) or ()):
        if getattr(expr, 'origin', None) == origin:
            return OverlayDimension(
                index=index,
                lineno=lineno,
                label=label,
                key=f'dim@{index}',
                name='',
            )
    return None


def finding_entity_names(finding) -> list:
    """Entity names inside a finding label, in label order.

    ``coincident(B,P)`` is ``['B', 'P']``. ``horizontal(L)`` is
    ``['L']``. A value suffix after the closing parenthesis is
    ignored.
    """
    label = getattr(finding, 'label', '') or ''
    start = label.find('(')
    end = label.find(')', start + 1)
    if start < 0 or end < 0:
        return []
    inner = label[start + 1:end]
    return [part.strip() for part in inner.split(',') if part.strip()]


def entity_by_name(sketch, name: str):
    """The sitting entity whose ``name`` is ``name``, or None."""
    if sketch is None or not name:
        return None
    for entity in getattr(sketch, 'entities', ()) or ():
        if getattr(entity, 'name', None) == name:
            return entity
    origin = getattr(sketch, 'origin', None)
    if origin is not None and getattr(origin, 'name', None) == name:
        return origin
    return None


def selection_from_finding(finding, sketch):
    """The canvas target a conflict-list row selects.

    A dimension extra is the OverlayDimension K6 named. A
    non-dimension extra is the first named entity in the label
    (``coincident(B,P)`` selects B, ``horizontal(L)`` selects L).
    """
    if is_dimension_finding(finding):
        return overlay_dimension_from_finding(finding, sketch)
    for name in finding_entity_names(finding):
        entity = entity_by_name(sketch, name)
        if entity is not None:
            return entity
    return None


def _has_non_dimension_redundant(report) -> bool:
    """True when any redundant extra is not a dimension.

    Lead N2 / Decision 5 is same-class: every redundant
    non-dimension lists together (coincident plus horizontal,
    duplicate horizontals, or a mixed coincident next to a
    length). Dimension-only redundant sets stay list-free.
    """
    if report is None:
        return False
    for finding in getattr(report, 'findings', ()) or ():
        if getattr(finding, 'code', None) != 'redundant':
            continue
        if not is_dimension_finding(finding):
            return True
    return False


def conflict_findings(report) -> list:
    """Findings the conflict list shows, in report order.

    Every ``conflicting`` row. When any redundant extra is not a
    dimension, every redundant extra is included too — same-class
    non-dimension extras (coincident plus horizontal) and the
    mixed coincident-plus-length case, so the length stays a list
    row with Remove. A sketch over-defined only by dimension
    extras stays empty of the list (the chip click still selects
    the K6 extra).
    """
    if report is None:
        return []
    list_redundants = _has_non_dimension_redundant(report)
    rows = []
    for finding in getattr(report, 'findings', ()) or ():
        code = getattr(finding, 'code', None)
        if code == 'conflicting':
            rows.append(finding)
        elif list_redundants and code == 'redundant':
            rows.append(finding)
    return rows


def mixed_warning_may_replace(current: str, *, list_open: bool = False) -> bool:
    """True when a mixed-redundant warning may take the status bar.

    The run's own summary and ``Edit diverged …`` win while the
    list is shut. Empty, an existing mixed warning, or an open
    list (the user asked) may be replaced.
    """
    if list_open:
        return True
    text = current or ''
    if not text:
        return True
    if text.endswith(': redundant') or text.endswith(' redundant constraints'):
        return True
    return False


def is_mixed_warning_line(line: str) -> bool:
    """True for the mixed-redundant status-bar sentences."""
    text = line or ''
    return text.endswith(': redundant') or text.endswith(
        ' redundant constraints')


def mixed_finding_warning(report) -> str:
    """Status-bar warning for mixed extras the list now names.

    Empty when ``conflict_findings`` has no redundant row. One
    mixed redundant is ``{label}: redundant``. Several is
    ``{N} redundant constraints``.
    """
    rows = [
        finding for finding in conflict_findings(report)
        if getattr(finding, 'code', None) == 'redundant'
        and not is_dimension_finding(finding)
    ]
    if not rows:
        return ''
    if len(rows) == 1:
        label = getattr(rows[0], 'label', '') or 'constraint'
        return f'{label}: redundant'
    return f'{len(rows)} redundant constraints'


def conflict_list_title(count: int) -> str:
    """Exact list header. Decision 5."""
    return f'{int(count)} conflicting'


def conflict_list_title_for_rows(rows) -> str:
    """Painted list header. Counts only ``conflicting`` rows.

    Decision 5 ``{N} conflicting``. A redundant row is not counted;
    it is labelled ``redundant`` on the row itself.
    """
    n_conf = 0
    for finding in rows or ():
        if getattr(finding, 'code', None) == 'conflicting':
            n_conf += 1
    return conflict_list_title(n_conf)


def conflict_list_row_label(finding) -> str:
    """Row text. Redundant extras are labelled ``redundant``."""
    label = getattr(finding, 'label', '') or ''
    if getattr(finding, 'code', None) == 'redundant':
        return f'{label} redundant' if label else 'redundant'
    return label


def document_filename(file_path) -> str:
    """Compile filename the runner used for this buffer.

    Unsaved (``None``) is ``'<unsaved>'``. A saved path is ``str`` of
    that path, not a resolved path.
    """
    if file_path is None:
        return '<unsaved>'
    return str(file_path)


def entity_uv_box(entity):
    """Axis-aligned UV box of ``entity`` in SI metres, or None."""
    if entity is None:
        return None
    x = getattr(entity, 'x', None)
    y = getattr(entity, 'y', None)
    if x is not None and y is not None:
        try:
            u, v = float(x), float(y)
        except (TypeError, ValueError):
            return None
        return (u, v), (u, v)
    start = getattr(entity, 'start', None)
    end = getattr(entity, 'end', None)
    if start is not None and end is not None:
        try:
            us = (float(start.x), float(end.x))
            vs = (float(start.y), float(end.y))
        except (AttributeError, TypeError, ValueError):
            return None
        return (min(us), min(vs)), (max(us), max(vs))
    center = getattr(entity, 'center', None)
    radius = getattr(entity, 'radius', None)
    if center is None or radius is None:
        return None
    try:
        cx, cy, r = float(center.x), float(center.y), float(radius)
    except (AttributeError, TypeError, ValueError):
        return None
    return (cx - r, cy - r), (cx + r, cy + r)


def entity_world_aabb(entity, frame):
    """World AABB for a reveal, or None.

    Uses :func:`kenforma.ui.sketch_draw.world_from_uv` and the sitting
    plane frame. Not a new public camera API.
    """
    if entity is None or frame is None:
        return None
    box = entity_uv_box(entity)
    if box is None:
        return None
    from kenforma.ui.sketch_draw import world_from_uv

    (u0, v0), (u1, v1) = box
    corners = (
        world_from_uv(frame, u0, v0),
        world_from_uv(frame, u1, v0),
        world_from_uv(frame, u0, v1),
        world_from_uv(frame, u1, v1),
    )
    lo = tuple(min(point[i] for point in corners) for i in range(3))
    hi = tuple(max(point[i] for point in corners) for i in range(3))
    pad = 0.002
    return (
        (lo[0] - pad, lo[1] - pad, lo[2] - pad),
        (hi[0] + pad, hi[1] + pad, hi[2] + pad),
    )


#: Screen margin, in pixels, before a jump will pan.
_REVEAL_MARGIN_PX = 24


def reveal_entity_camera(camera, bounds, *, width, height,
                         margin_px: int = _REVEAL_MARGIN_PX) -> bool:
    """Reveal ``bounds`` without zooming in. Never calls ``fit_scene``.

    If the projected box is already inside the viewport with
    ``margin_px`` to spare, the camera is left untouched. An
    off-screen box pans so its centre is the target, at the same
    distance. Zoom out only when the box is larger than the view.
    A failed projection returns False and writes nothing.
    """
    if camera is None or bounds is None:
        return False
    try:
        width = float(width)
        height = float(height)
        if width <= 0.0 or height <= 0.0:
            return False
        pos = camera.position()
        target = camera.target
        fov = float(camera.fov)
        distance = float(camera.distance)
        lo = tuple(float(v) for v in bounds[0])
        hi = tuple(float(v) for v in bounds[1])
    except (AttributeError, TypeError, ValueError, IndexError):
        return False
    from kenforma.ui.box_select import project_aabb

    box = project_aabb(lo, hi, pos, target, fov, width, height)
    if box is None:
        return False
    x0, y0, x1, y1 = box
    margin = float(margin_px)
    inside = (
        x0 >= margin and y0 >= margin
        and x1 <= width - margin and y1 <= height - margin
    )
    if inside:
        return False
    avail_w = max(1.0, width - 2.0 * margin)
    avail_h = max(1.0, height - 2.0 * margin)
    scale = max((x1 - x0) / avail_w, (y1 - y0) / avail_h, 1.0)
    new_distance = distance * scale
    if new_distance < distance:
        new_distance = distance
    center = (
        (lo[0] + hi[0]) * 0.5,
        (lo[1] + hi[1]) * 0.5,
        (lo[2] + hi[2]) * 0.5,
    )
    try:
        if new_distance != distance:
            camera.distance = float(new_distance)
        current = getattr(camera, 'target', None)
        if current is not None and len(current) >= 3:
            try:
                current[0], current[1], current[2] = center
            except (TypeError, ValueError):
                camera.target = list(center)
        else:
            camera.target = list(center)
    except (AttributeError, TypeError, ValueError):
        return False
    return True


def finding_overlay_name(finding) -> Optional[str]:
    """Overlay name on a 9d finding, or None.

    ``EntityDofFinding`` carries no entity ids and no overlay name.
    Hover-highlight of the glyph is a follow-up until 9d adds one.
    """
    if finding is None:
        return None
    for key in ('overlay_name', 'name'):
        value = getattr(finding, key, None)
        if isinstance(value, str) and value:
            return value
    return None


def _str_index(source: str, line: int, byte_col: int):
    """Python ``str`` index of a UTF-8 byte column, or None.

    A column that splits a character, or runs past the line, is None
    and does not raise.
    """
    from kenforma.ui.sketch_dimension_resolve import _file_lines

    if line < 1 or byte_col < 0:
        return None
    lines = _file_lines(source)
    if line > len(lines):
        return None
    raw = lines[line - 1].encode('utf-8')
    if byte_col > len(raw):
        return None
    try:
        chars = raw[:byte_col].decode('utf-8')
    except UnicodeDecodeError:
        return None
    return sum(len(part) for part in lines[:line - 1]) + len(chars)


def _origin_site(origin) -> tuple:
    return (origin.file, origin.line, origin.column, origin.call_index)


def _shared_site_count(sketch, origin) -> int:
    count = 0
    for expr in getattr(sketch, 'constraints', ()) or ():
        other = getattr(expr, 'origin', None)
        if other is None:
            continue
        if _origin_site(other) == _origin_site(origin):
            count += 1
    return count


def _call_at(tree, line: int, byte_col: int):
    """``ast.Call`` whose start is ``(line, byte_col)``, or None."""
    import ast

    if tree is None or hasattr(tree, 'message'):
        return None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if int(getattr(node, 'lineno', 0) or 0) != line:
            continue
        if int(getattr(node, 'col_offset', -1)) == byte_col:
            return node
    return None


def _owning_statement(tree, call):
    import ast

    for stmt in ast.walk(tree):
        if isinstance(stmt, ast.Expr) and stmt.value is call:
            return stmt
        if isinstance(stmt, ast.Assign) and stmt.value is call:
            return stmt
        if isinstance(stmt, ast.AnnAssign) and stmt.value is call:
            return stmt
        if isinstance(stmt, ast.AugAssign) and stmt.value is call:
            return stmt
    return None


def remove_constraint(
    source: str,
    finding,
    *,
    filename: str,
    placed,
    sketch=None,
) -> 'SourceEdit | Refusal':
    """One ``replace_spans`` edit that deletes ``finding``, or a refusal.

    Byte columns convert to Python ``str`` indexes before the edit.
    A mid-character or past-the-end column is the changed-line
    sentence and does not raise. The write is the sitting statement
    whose ``ast.Call`` sits at the recorded start, through its end.
    """
    import ast
    from kenforma.ui.sketch_constraint import _sitting_function
    from kenforma.ui.sketch_delete import _stmt_span
    from kenforma.ui.sketch_emit import _parse, _part_name

    origin = getattr(finding, 'origin', None)
    if origin is None:
        return Refusal(_REMOVE_ORIGIN_UNSET, error_code='ORIGIN_UNSET')
    if getattr(origin, 'file', None) != filename:
        return Refusal(_REMOVE_HELPER)
    start = _str_index(source, int(origin.line), int(origin.column))
    end = _str_index(source, int(origin.end_line), int(origin.end_column))
    if start is None or end is None or end < start:
        return Refusal(_REMOVE_CHANGED_LINE)
    tree = _parse(source)
    if hasattr(tree, 'message'):
        return Refusal(_REMOVE_CHANGED_LINE)
    part = _part_name(tree)
    if part is None:
        return Refusal(_REMOVE_HELPER)
    sitting = _sitting_function(tree, part, placed)
    if sitting is None:
        return Refusal(_REMOVE_HELPER)
    sit_end = int(getattr(sitting, 'end_lineno', 0) or sitting.lineno)
    if not (int(sitting.lineno) <= int(origin.line) <= sit_end):
        return Refusal(_REMOVE_HELPER)
    call = _call_at(tree, int(origin.line), int(origin.column))
    if call is None:
        return Refusal(_REMOVE_CHANGED_LINE)
    encoded = origin.span_bytes(source)
    if encoded is None:
        return Refusal(_REMOVE_CHANGED_LINE)
    digest = hashlib.sha256(encoded).hexdigest()
    if digest != getattr(origin, 'span_digest', None):
        return Refusal(_REMOVE_SPAN_CHANGED, error_code='CALL_SPAN_CHANGED')
    if sketch is not None and _shared_site_count(sketch, origin) > 1:
        if len(getattr(call, 'args', ()) or ()) > 1:
            return Refusal(_REMOVE_MULTI)
        return Refusal(_REMOVE_LOOP)
    stmt = _owning_statement(tree, call)
    if stmt is None:
        return Refusal(_REMOVE_CHANGED_LINE)
    if not isinstance(stmt, ast.Expr):
        return Refusal(_REMOVE_NOT_STATEMENT)
    span = _stmt_span(source, stmt)
    if span is None:
        return Refusal(_REMOVE_CHANGED_LINE)
    left, right = span
    expected = source[left:right]
    text = source[:left] + source[right:]
    label = getattr(finding, 'label', '') or 'constraint'
    return SourceEdit(
        text=text,
        call_line=int(origin.line),
        summary=f'Removed {label}.',
        edits=((left, right, expected, ''),),
        base=source,
    )


def origin_id_of(sketch) -> Optional[str]:
    """The sitting sketch's origin id, or None."""
    origin = getattr(sketch, 'origin', None) if sketch is not None else None
    if origin is None:
        return None
    entity_id = getattr(origin, 'id', None)
    return entity_id if isinstance(entity_id, str) else None


def entity_named(sketch, entity_id: str):
    """The entity with ``entity_id``, or None."""
    if sketch is None or not entity_id:
        return None
    for entity in getattr(sketch, 'entities', ()) or ():
        if getattr(entity, 'id', None) == entity_id:
            return entity
    return None


def jump_status_line(name: str, dof: int) -> str:
    """Exact status-bar line for a jumped entity."""
    return f'{name}: {dof} DOF left'


SITTING_GONE = 'Edit Sketch ended: the sketch being edited no longer exists.'
SITTING_GONE_FIX = (
    'The sketch was deleted, belongs to another part, or was renamed '
    'while another sketch still sits on that plane.')
SITTING_RENAME_RULE = (
    'A sitting sketch is re-pinned by assignment lineno and plane, '
    'not by function name. An in-place rename at the same lineno '
    'keeps Edit Sketch when the pinned body is unchanged. '
    'A gone lineno ends Edit Sketch.')


def sitting_feature(part, placed, feature=None):
    """Pinned FeatureNode, or last-on-plane when no pin is set.

    ``placed is None`` and no ``feature`` is nothing sitting — None,
    never the last sketch on the part (#3373 F6). An ordinal rematch
    whose function name is not ``placed.sketch_function`` is also
    None (#3373 B7). A unique same-line, same-plane feature whose
    name changed is an in-place rename only when its body is the
    pinned body and not another live sketch's identity or body.
    """
    if placed is None and feature is None:
        return None
    lineno = int(getattr(placed, 'sketch_lineno', 0) or 0) if placed else 0
    if part is None:
        if feature is not None and str(
                getattr(feature, 'kind', '') or '') == 'sketch':
            return feature
        return None
    if feature is not None:
        pinned = _feature_in_part(part, feature)
        if pinned is not None:
            if placed is not None and not _feature_matches_placed_plane(
                    pinned, placed):
                return None
            return pinned
        return None
    if lineno:
        found = _feature_by_lineno(part, lineno)
        peers = _same_plane_features(part, placed) if placed is not None else []
        ordinal = int(getattr(placed, 'sketch_ordinal', -1)) if placed else -1
        count = int(getattr(placed, 'sketch_plane_count', 0) or 0) if placed else 0
        want = str(getattr(placed, 'sketch_function', '') or '') if placed else ''
        if found is not None and (
                placed is None
                or _feature_matches_placed_plane(found, placed)):
            if count and len(peers) != count:
                return None
            if ordinal >= 0 and (
                    ordinal >= len(peers) or peers[ordinal] is not found):
                return None
            if want and _feature_function_name(found) != want:
                from kenforma.ui.sketch_on_plane import (
                    body_key_from_feature, rename_body_holds,
                )
                if any(
                        peer is not found
                        and _feature_function_name(peer) == want
                        for peer in peers):
                    return None
                if any(
                        peer is not found
                        and _feature_function_name(peer) == _feature_function_name(found)
                        for peer in peers):
                    return None
                if not rename_body_holds(
                        body_key_from_feature(found),
                        getattr(placed, 'sketch_body_key', ()),
                        (body_key_from_feature(peer) for peer in peers
                         if peer is not found)):
                    return None
            return found
        if (
                count
                and len(peers) == count
                and 0 <= ordinal < len(peers)
                and 1 <= lineno <= _max_feature_lineno(part)):
            candidate = peers[ordinal]
            if want and _feature_function_name(candidate) == want:
                return candidate
            return None
        return None
    if placed is None:
        return None
    return _feature_holding_sketch(part, _last_sketch_on_placed(part, placed))


def stamp_sitting_ordinal(placed, part, feature):
    """Copy of ``placed`` with plane ordinal + count from ``part``.

    Also re-stamps ``sketch_function`` from ``feature`` so a later
    ordinal rematch can refuse a different same-plane name (#3373 B7).
    """
    if placed is None or feature is None or part is None:
        return placed
    peers = _same_plane_features(part, placed)
    ordinal = -1
    for index, feat in enumerate(peers):
        if feat is feature:
            ordinal = index
            break
    if ordinal < 0:
        return placed
    name = _feature_function_name(feature)
    try:
        from kenforma.ui.sketch_on_plane import body_key_from_feature
        updates = {
            'sketch_ordinal': ordinal, 'sketch_plane_count': len(peers)}
        if name:
            updates['sketch_function'] = name
        key = body_key_from_feature(feature)
        if key:
            updates['sketch_body_key'] = key
        return replace(placed, **updates)
    except TypeError:
        return placed


def _feature_function_name(feat) -> str:
    """AST function name on ``feat``, or ``feat.name``."""
    params = getattr(feat, 'params', None) or {}
    return str(params.get('function') or getattr(feat, 'name', '') or '')


def _same_plane_features(part, placed):
    """Sketch FeatureNodes on ``placed``'s plane, source order."""
    out = []
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        if _feature_matches_placed_plane(feat, placed):
            out.append(feat)
    return out


def _max_feature_lineno(part) -> int:
    found = 0
    for feat in getattr(part, 'features', ()) or ():
        found = max(found, int(getattr(feat, 'lineno', 0) or 0))
    return found


def sitting_sketch(part, placed, feature=None):
    """The sketch object the overlay is sitting on, or None."""
    feat = sitting_feature(part, placed, feature)
    if feat is None:
        return None
    sketch = (getattr(feat, 'params', None) or {}).get('sketch')
    if sketch is None or isinstance(sketch, str):
        return None
    return sketch


def feature_is_sitting(feat, sitting_feature) -> bool:
    """True when ``feat`` is the sitting sketch (node or sketch object)."""
    if feat is None or sitting_feature is None:
        return False
    if feat is sitting_feature:
        return True
    sit_sk = (getattr(sitting_feature, 'params', None) or {}).get('sketch')
    feat_sk = (getattr(feat, 'params', None) or {}).get('sketch')
    return (
        sit_sk is not None
        and not isinstance(sit_sk, str)
        and sit_sk is feat_sk
    )


def sitting_feature_index(part, feature):
    """Position of ``feature`` in ``part.features``. Not a re-pin key."""
    if part is None or feature is None:
        return None
    for index, feat in enumerate(getattr(part, 'features', ()) or ()):
        if feat is feature:
            return index
    return None


def _feature_in_part(part, feature):
    """``feature`` if it is on ``part``, else the holder of its sketch object."""
    if feature is None:
        return None
    for feat in getattr(part, 'features', ()) or ():
        if feat is feature:
            return feat
    sketch = (getattr(feature, 'params', None) or {}).get('sketch')
    return _feature_holding_sketch(part, sketch)


def _feature_holding_sketch(part, sketch):
    """The FeatureNode whose ``params['sketch']`` is ``sketch``."""
    if sketch is None or isinstance(sketch, str):
        return None
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        if (getattr(feat, 'params', None) or {}).get('sketch') is sketch:
            return feat
    return None


def _feature_by_lineno(part, lineno):
    """The unique sketch FeatureNode whose assignment lineno is ``lineno``."""
    want = int(lineno or 0)
    if want < 1:
        return None
    found = None
    count = 0
    for feat in getattr(part, 'features', ()) or ():
        if getattr(feat, 'kind', '') != 'sketch':
            continue
        if int(getattr(feat, 'lineno', 0) or 0) != want:
            continue
        found = feat
        count += 1
    if count != 1:
        return None
    return found


def _feature_matches_placed_plane(feat, placed) -> bool:
    """True when ``feat`` sits on the same plane ``placed`` names."""
    if placed is None or feat is None:
        return False
    from kenforma.ui.sketch_draw import (
        face_handle, plane_name, plane_offset_si,
    )

    params = getattr(feat, 'params', None) or {}
    sketch = params.get('sketch')
    if sketch is None or isinstance(sketch, str):
        return False
    handle = face_handle(placed)
    plane_obj = params.get('plane_obj')
    if handle is not None:
        source = getattr(plane_obj, 'source_face', None)
        return source == handle or params.get('plane') == handle
    want_plane = plane_name(placed)
    if want_plane is None:
        return False
    plane = getattr(sketch, 'plane', None)
    value = getattr(plane, 'value', plane)
    if str(value) != str(want_plane):
        return False
    offset = float(params.get('plane_offset') or 0.0)
    return abs(offset - float(plane_offset_si(placed))) <= 1e-9


def _last_sketch_on_placed(part, placed):
    """Last sketch object on the placed plane. Not an identity pin."""
    if placed is None:
        return None
    last = None
    for feat in getattr(part, 'features', ()) or ():
        if _feature_matches_placed_plane(feat, placed):
            last = (getattr(feat, 'params', None) or {}).get('sketch')
    return last


@dataclass(frozen=True)
class DofRequest:
    """One diagnosis asked for, not yet necessarily delivered.

    ``generation`` is the session generation after the event that
    issued it. ``automatic`` requests stop at 200 ms. A chip click
    and Remove are not automatic.
    """

    generation: int
    sketch: object
    automatic: bool
    kind: str
    started_at: float


class DofSession:
    """Generation counter, chip, and the one in-flight diagnosis.

    Sketch-changing events bump the generation and do not call
    ``entity_dof`` on their own stack. :meth:`flush` delivers a
    queued automatic request. :meth:`click_chip` on ``DOF pending``
    delivers immediately and ignores the 200 ms budget.

    A stroke, a constraint, or Remove arms one request. The following
    ``load_part`` bumps again and is the request, on the sketch
    ``load_part`` was given. Nothing in that pair diagnoses the
    sketch that was current before the stroke.
    """

    def __init__(
        self,
        *,
        clock: Optional[Callable[[], float]] = None,
        diagnose: Optional[Callable] = None,
    ):
        import time

        self.generation = 0
        self._clock = clock or time.perf_counter
        self._diagnose_fn = diagnose or _entity_dof
        self._sketch = None
        self._report: Optional[EntityDofReport] = None
        self._report_generation: Optional[int] = None
        self._pending = False
        self._stopped = False
        self._status_line = ''
        self._highlight_id: Optional[str] = None
        self._selected_dimension = None
        self._awaiting: Optional[str] = None
        self._queued: Optional[DofRequest] = None
        self._in_flight: Optional[DofRequest] = None
        self._diag_origin: Optional[float] = None
        self._list_open = False
        self.requests: list[DofRequest] = []
        self.diagnosed: list = []

    @property
    def sketch(self):
        return self._sketch

    @property
    def highlight_id(self) -> Optional[str]:
        return self._highlight_id

    @property
    def selected_dimension(self):
        """The OverlayDimension a redundant-dimension chip click selected."""
        return self._selected_dimension

    @property
    def selected_entity(self):
        """The entity the last chip or conflict-row click selected.

        A dimension extra is the OverlayDimension. A non-dimension
        extra is the named sketch entity the row's label names.
        """
        if self._selected_dimension is not None:
            return self._selected_dimension
        return entity_named(self._sketch, self._highlight_id or '')

    @property
    def status_line(self) -> str:
        return self._status_line

    @property
    def in_flight(self) -> Optional[DofRequest]:
        return self._in_flight

    @property
    def queued(self) -> Optional[DofRequest]:
        return self._queued

    def current_report(self) -> Optional[EntityDofReport]:
        """The cached report when its generation is current, else None."""
        if self._report is None or self._report_generation != self.generation:
            return None
        return self._report

    def cached_report(self) -> Optional[EntityDofReport]:
        """The last stored report, including one an older generation owns."""
        return self._report

    def chip_text(self) -> str:
        """Chip copy. Blank when no sketch is sitting.

        ``DOF pending`` while a request is queued or in flight.
        Terminal wait states are :data:`DOF_TIMEOUT_CHIP` and
        :data:`DOF_FAILED_CHIP`. A completed report uses
        :func:`kenforma.ui.sketch_status.report_chip_text`.
        """
        if self._sketch is None:
            return ''
        if self._status_line == DOF_TIMEOUT_STATUS:
            return DOF_TIMEOUT_CHIP
        if self._status_line == DOF_FAILED_STATUS:
            return DOF_FAILED_CHIP
        report = self.current_report()
        if report is None and self._pending:
            return 'DOF pending'
        dangling = 0
        if self._sketch is not None:
            dangling = len(dangling_relations(self._sketch))
        return report_chip_text(report, dangling=dangling)

    def chip_secondary(self) -> str:
        """Clickable ``N redundant`` on an over-defined chip."""
        return report_chip_secondary(self.current_report())

    def chip_paint(self) -> str:
        """Painted chip, including the over-defined badge and secondary."""
        return chip_paint_text(self.chip_text(), self.chip_secondary())

    def tab_should_cycle(self) -> bool:
        """True when the chip can jump or Tab can cycle.

        Fully constrained, over-constrained with no under-constrained
        entity, and a missing report offer nothing.
        """
        report = self.current_report()
        return tab_cycles(report, self._report_generation, self.generation)

    @property
    def list_open(self) -> bool:
        return self._list_open

    def conflict_rows(self) -> list:
        """Current conflicting findings, or empty."""
        return conflict_findings(self.current_report())

    def unsolvable_notice(self) -> str:
        """One-line plate copy when Unsolvable has no findings."""
        if self.chip_text() != 'Unsolvable':
            return ''
        if self.conflict_rows():
            return ''
        return UNSOLVABLE_EMPTY_LINE

    def bind_sketch(self, sketch) -> None:
        """Name the sitting sketch without bumping or requesting.

        Tests use this so a later stroke or Remove is already above
        the cap. Selecting a sketch and ``load_part`` are the events
        that bump.
        """
        self._sketch = sketch

    def select_sketch(self, sketch) -> None:
        """Selecting the sketch. Bumps. Diagnoses at or under the cap."""
        self._bump()
        self._sketch = sketch
        self._highlight_id = None
        self._arm_or_pending(sketch, kind='select', automatic=True)

    def commit_stroke(self) -> None:
        """A committed stroke. Bumps. The request waits for its rerun."""
        self._bump()
        self._highlight_id = None
        self._awaiting = 'stroke'
        self._keep_pending_if_above()

    def commit_constraint(self) -> None:
        """A committed constraint. Bumps. The request waits for its rerun."""
        self._bump()
        self._highlight_id = None
        self._awaiting = 'constraint'
        self._keep_pending_if_above()

    def commit_remove(self) -> None:
        """Remove bumped the generation. The source edit is backlog 9c.

        Above the cap this starts no request. At or under the cap the
        following ``load_part`` is one request that runs to completion.
        """
        self._bump()
        self._highlight_id = None
        self._awaiting = 'remove'
        self._keep_pending_if_above()

    def load_part(self, sketch) -> None:
        """Every ``load_part`` bumps, including above the cap.

        A stroke, constraint, or Remove armed before this call makes
        this the one request on ``sketch``. Otherwise it is a
        standalone load. Above the cap neither starts a diagnosis, so
        an in-flight report from the previous generation cannot become
        current.
        """
        armed = self._awaiting
        self._awaiting = None
        self._bump()
        self._sketch = sketch
        self._highlight_id = None
        if sketch is None:
            self._pending = False
            self._stopped = False
            return
        if drawn_entity_count(sketch) > DOF_AUTO_DIAGNOSIS_MAX_ENTITIES:
            self._pending = True
            self._stopped = False
            return
        if armed == 'remove':
            self._queue(sketch, automatic=False, kind='remove')
            return
        if armed in ('stroke', 'constraint'):
            self._queue(sketch, automatic=True, kind=armed)
            return
        self._queue(sketch, automatic=True, kind='load_part')

    def clear_sitting(self) -> None:
        """The overlay left the plane. Bump so an in-flight result dies."""
        self._bump()
        self._sketch = None
        self._highlight_id = None
        self._selected_dimension = None
        self._pending = False
        self._stopped = False
        self._status_line = ''

    def click_chip(self, source: str = '') -> str:
        """Chip click. Does not change ``source``.

        ``DOF pending`` runs diagnosis to completion, including above
        the cap, and does not consult the 200 ms budget. ``{N} DOF
        left`` with ``N > 0`` (including `` · {M} unknown``) jumps.
        ``Over-defined`` with conflicting findings opens the list.
        ``Unsolvable`` opens the list even when findings are empty
        (the plate then shows :data:`UNSOLVABLE_EMPTY_LINE`).
        A mixed report also selects the K6 dimension extra so the
        length stays reachable; each listed row is then selectable
        via :meth:`click_conflict_row`. ``Over-defined`` whose
        extras are only redundant dimensions selects that extra
        (secondary chip text). The same select runs for the leftover
        ``1 redundant`` copy.
        ``0 DOF left · {M} unknown``, fully constrained, dangling,
        and an empty under-constrained set do nothing.
        Returns ``source`` unchanged.
        """
        text = self.chip_text()
        self._selected_dimension = None
        if text in ('DOF pending', DOF_TIMEOUT_CHIP, DOF_FAILED_CHIP):
            sketch = self._sketch
            self._stopped = False
            self._status_line = ''
            if sketch is None:
                return source
            self._queue(sketch, automatic=False, kind='click')
            self.flush()
            return source
        report = self.current_report()
        if report is None:
            return source
        extras = redundant_dimension_findings(report)
        conflicts = conflict_findings(report)
        if extras and (
            is_redundant_dimension_chip(text)
            or (text == 'Over-defined' and not conflicts)
        ):
            self._list_open = False
            self._highlight_id = None
            self._selected_dimension = overlay_dimension_from_finding(
                extras[0], self._sketch)
            return source
        if text in ('Over-defined', 'Unsolvable') and (
            conflicts or text == 'Unsolvable'
        ):
            self._list_open = not self._list_open
            if self._list_open:
                self._apply_mixed_warning(report)
                if extras:
                    self._selected_dimension = overlay_dimension_from_finding(
                        extras[0], self._sketch)
            else:
                self._clear_mixed_warning(report)
            return source
        if not chip_text_jumps(text):
            return source
        self._list_open = False
        self._jump(report, direction=1)
        return source

    def click_conflict_row(self, index: int) -> bool:
        """Select the entity the open list's row ``index`` names.

        The list stays open. A dimension row sets
        ``selected_dimension``. A non-dimension row highlights the
        first named entity in the label. False when the list is
        shut or ``index`` is out of range. Writes nothing.
        """
        if not self._list_open:
            return False
        rows = self.conflict_rows()
        if index < 0 or index >= len(rows):
            return False
        finding = rows[index]
        self._highlight_id = None
        self._selected_dimension = None
        chosen = selection_from_finding(finding, self._sketch)
        if is_dimension_finding(finding):
            self._selected_dimension = chosen
            return True
        entity_id = getattr(chosen, 'id', None)
        if isinstance(entity_id, str):
            self._highlight_id = entity_id
        return True

    def cycle(self, *, forward: bool) -> bool:
        """Tab (forward) or Shift+Tab. False when Tab should traverse."""
        if not self.tab_should_cycle():
            return False
        report = self.current_report()
        return self._jump(report, direction=1 if forward else -1)

    def clear_highlight(self) -> bool:
        """Esc dropped the jump highlight and the list. Writes nothing."""
        closed = self._list_open
        had_dimension = self._selected_dimension is not None
        self._list_open = False
        self._selected_dimension = None
        if self._highlight_id is None and not closed and not had_dimension:
            return False
        self._highlight_id = None
        if self._status_line.endswith(' DOF left'):
            self._status_line = ''
        if closed:
            self._clear_mixed_warning()
        return True

    def accept_report(self, report, generation: int) -> bool:
        """Store ``report`` when ``generation`` is current.

        An older generation leaves the cached report unchanged and
        returns False.
        """
        if generation != self.generation:
            return False
        self._report = report
        self._report_generation = generation
        self._pending = False
        self._stopped = False
        self._status_line = ''
        return True

    def hold_in_flight(self) -> Optional[DofRequest]:
        """Move the queued request to in-flight without diagnosing."""
        self._in_flight = self._queued
        self._queued = None
        if self._in_flight is not None and self._diag_origin is None:
            self._diag_origin = float(self._clock())
        return self._in_flight

    def deliver_held(self, report) -> bool:
        """Apply a report that was in flight. A moved generation drops it."""
        request = self._in_flight
        self._in_flight = None
        if request is None:
            return False
        if not self.accept_report(report, request.generation):
            return False
        self._apply_mixed_warning(report)
        return True

    def timed_out(self) -> bool:
        """True when the automatic diagnosis has spent its 5 s bound."""
        return self._origin_elapsed() >= DIAGNOSIS_TIMEOUT_S

    def should_stop_for(self, generation: int) -> bool:
        """True when this generation is stale or the 5 s bound has passed."""
        return generation != self.generation or self.timed_out()

    def mark_timeout(self) -> bool:
        """Show ``DOF timed out``. Does not consult the worker clock."""
        if self.current_report() is not None:
            return False
        if self._status_line == DOF_TIMEOUT_STATUS:
            return False
        self._queued = None
        self._in_flight = None
        self._pending = True
        self._stopped = True
        self._status_line = DOF_TIMEOUT_STATUS
        return True

    def mark_failed(self, *, child_exit=False) -> bool:
        """Show ``DOF failed``. A current report is left alone.

        ``child_exit=True`` wins over a timeout that has not been
        handled yet: a dead child is failed, not timed out.
        """
        if self.current_report() is not None:
            return False
        if self._status_line == DOF_FAILED_STATUS:
            return False
        if self._status_line == DOF_TIMEOUT_STATUS and not child_exit:
            return False
        self._queued = None
        self._in_flight = None
        self._pending = True
        self._stopped = True
        self._status_line = DOF_FAILED_STATUS
        return True

    def expire_if_due(self) -> bool:
        """Mark the timeout chip when the 5 s bound has passed.

        A current report is left alone. Returns True when this call
        newly set :data:`DOF_TIMEOUT_STATUS`.
        """
        if self._diag_origin is None or not self.timed_out():
            return False
        return self.mark_timeout()

    def apply_worker_result(
        self, generation: int, report, error=None, sketch=None,
    ) -> bool:
        """Accept a worker report only when ``generation`` is current."""
        if generation != self.generation:
            return False
        if self._status_line == DOF_TIMEOUT_STATUS:
            return False
        request = self._in_flight
        self._in_flight = None
        if error is not None:
            self._pending = True
            self._stopped = True
            self._status_line = DOF_FAILED_STATUS
            return True
        if sketch is None and request is not None:
            sketch = request.sketch
        if sketch is not None:
            self.diagnosed.append(sketch)
        if not getattr(report, 'complete', True):
            self._pending = True
            self._stopped = True
            if (
                request is not None and request.kind == 'click'
            ) or self.timed_out():
                self._status_line = DOF_TIMEOUT_STATUS
            return True
        if not self.accept_report(report, generation):
            return False
        if request is not None and request.kind == 'remove':
            if conflict_findings(report):
                self._list_open = True
        self._apply_mixed_warning(report)
        return True

    def flush(self) -> None:
        """Deliver the queued request on this thread (tests and chip click).

        Automatic diagnosis passes ``should_stop`` at
        :data:`DIAGNOSIS_TIMEOUT_S` from the first flush, not the
        200 ms UI budget. The viewport worker runs the same hook off
        the UI thread. A chip click and Remove pass no hook. A
        raised diagnosis leaves :data:`DOF_FAILED_STATUS`. Incomplete
        after 5 s is :data:`DOF_TIMEOUT_STATUS`.
        """
        request = self._queued
        if request is None:
            self.expire_if_due()
            return
        self._queued = None
        self._in_flight = request
        if request.generation != self.generation:
            self._in_flight = None
            return
        if self._diag_origin is None:
            self._diag_origin = float(self._clock())
        if request.kind not in ('click', 'remove') and self.expire_if_due():
            return
        should_stop = None
        if request.automatic:
            def should_stop() -> bool:
                return self.timed_out()

        try:
            report = self._diagnose(request.sketch, should_stop=should_stop)
        except Exception as exc:
            self.apply_worker_result(request.generation, None, error=exc)
            raise
        self.apply_worker_result(
            request.generation, report, sketch=request.sketch)

    def _apply_mixed_warning(self, report) -> None:
        warning = mixed_finding_warning(report)
        if warning and mixed_warning_may_replace(
                self._status_line, list_open=self._list_open):
            self._status_line = warning

    def _clear_mixed_warning(self, report=None) -> None:
        warning = mixed_finding_warning(
            report if report is not None else self.current_report())
        if warning and self._status_line == warning:
            self._status_line = ''
        elif (
            self._status_line.endswith(': redundant')
            or self._status_line.endswith(' redundant constraints')
        ):
            self._status_line = ''

    def highlight_name(self) -> Optional[str]:
        entity = entity_named(self._sketch, self._highlight_id or '')
        if entity is None:
            return None
        name = getattr(entity, 'name', None)
        return name if isinstance(name, str) and name else None

    def _bump(self) -> int:
        self.generation += 1
        self._list_open = False
        self._selected_dimension = None
        self._queued = None
        self._in_flight = None
        self._diag_origin = None
        self._stopped = False
        if self._status_line in (
            DOF_FAILED_STATUS, DOF_TIMEOUT_STATUS, DOF_STOPPED_STATUS,
        ):
            self._status_line = ''
        return self.generation

    def _origin_elapsed(self) -> float:
        origin = self._diag_origin
        if origin is None:
            return 0.0
        return float(self._clock()) - float(origin)

    def _keep_pending_if_above(self) -> None:
        sketch = self._sketch
        if sketch is None:
            return
        if drawn_entity_count(sketch) > DOF_AUTO_DIAGNOSIS_MAX_ENTITIES:
            self._pending = True
            self._stopped = False

    def _arm_or_pending(self, sketch, *, kind: str, automatic: bool) -> None:
        if sketch is None:
            self._pending = False
            self._stopped = False
            return
        if drawn_entity_count(sketch) > DOF_AUTO_DIAGNOSIS_MAX_ENTITIES:
            self._pending = True
            self._stopped = False
            return
        self._queue(sketch, automatic=automatic, kind=kind)

    def _diagnose(self, sketch, should_stop=None):
        """Call the injected or default ``entity_dof`` entry point."""
        if should_stop is None:
            return self._diagnose_fn(sketch)
        return self._diagnose_fn(sketch, should_stop=should_stop)

    def _queue(self, sketch, *, automatic: bool, kind: str) -> None:
        request = DofRequest(
            generation=self.generation,
            sketch=sketch,
            automatic=automatic,
            kind=kind,
            started_at=float(self._clock()),
        )
        self.requests.append(request)
        self._queued = request
        self._pending = True
        self._stopped = False

    def end_tab_cycle(self) -> None:
        """Lead S2: the viewport ended Tab cycling. Writes nothing."""
        self.clear_highlight()

    def close_conflict_list(self) -> bool:
        """Esc closed the list. Writes nothing. False if it was shut."""
        if not self._list_open:
            return False
        self._list_open = False
        return True

    def _jump(self, report, *, direction: int) -> bool:
        entity_id = next_underconstrained(
            report,
            self._highlight_id,
            direction=direction,
            origin_id=origin_id_of(self._sketch),
        )
        if entity_id is None:
            return False
        info = report.get(entity_id)
        entity = entity_named(self._sketch, entity_id)
        if info is None or entity is None:
            return False
        self._list_open = False
        self._highlight_id = entity_id
        self._status_line = jump_status_line(entity.name, int(info.dof))
        return True


def _entity_dof(sketch, should_stop=None):
    from kenforma.solver import entity_dof
    return entity_dof(sketch, should_stop=should_stop)
