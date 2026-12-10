"""
kenforma.ui.sketch_status
=========================
AIDL DOF chrome — map ``ConstraintSystemStatus`` onto the sketch overlay.

Same enum as #649. Kernel status is Jacobian rank
(:func:`kenforma.solver.diagnose_sketch`). No numeric solve here.
No AIDL DSL emit.
"""

from __future__ import annotations

from typing import Optional

from kenforma.solver.config import ConstraintSystemStatus


class SketchDefinitionState:
    """The six SolidWorks sketch-definition states, Kenforma names.

    Driven is per-entity (reference dimensions), not a whole-sketch
    chip state. Unsolvable is only used when ``report.provisional``
    can be told apart from an ordinary Over-defined conflict.
    """

    UNDER_DEFINED = 'under_defined'
    FULLY_DEFINED = 'fully_defined'
    CONFLICT = 'conflict'
    UNSOLVABLE = 'unsolvable'
    DANGLING = 'dangling'
    DRIVEN = 'driven'


DEFINITION_STATE_COLOR_KEYS: dict[str, str] = {
    SketchDefinitionState.UNDER_DEFINED: 'underconstrained',
    SketchDefinitionState.FULLY_DEFINED: 'well_constrained',
    SketchDefinitionState.CONFLICT: 'conflict',
    SketchDefinitionState.UNSOLVABLE: 'unsolvable',
    SketchDefinitionState.DANGLING: 'dangling',
    SketchDefinitionState.DRIVEN: 'driven',
}

#: Non-colour entity cues (#3417). Conflict shares the selection
#: RGBA, so a dash and a ⚠ at the midpoint carry the read. Over
#: and unsolvable share ``error`` @220; "!" / "?" split them.
CONFLICT_GLYPH = '⚠'
OVERDEFINED_GLYPH = '!'
UNSOLVABLE_GLYPH = '?'
CONFLICT_STROKE_PATTERN = 'dash'


def entity_state_glyph(color_key: str, *, sketch_state: str = '') -> str:
    """Glyph on a stroke. Empty when colour (or the chip) is enough.

    ``sketch_state`` is a :class:`SketchDefinitionState` value. A
    whole-sketch Unsolvable wins so entities that stayed under /
    unknown still get "?".
    """
    if sketch_state == SketchDefinitionState.UNSOLVABLE:
        return UNSOLVABLE_GLYPH
    if color_key == 'unsolvable':
        return UNSOLVABLE_GLYPH
    if color_key == 'conflict':
        return CONFLICT_GLYPH
    if color_key == 'overconstrained':
        return OVERDEFINED_GLYPH
    if sketch_state == SketchDefinitionState.CONFLICT:
        return OVERDEFINED_GLYPH
    return ''


def entity_stroke_pattern(color_key: str) -> str:
    """``dash`` when the stroke would otherwise read as selected.

    Conflict uses the selection RGBA. Over-defined entities keep
    ``error`` but share that selected-width problem when the chip
    is yellow; a DashLine is the non-colour cue. Construction is
    DashDot (``CONSTRUCTION_PEN_STYLE``), a different pattern.
    """
    if color_key in ('conflict', 'overconstrained'):
        return CONFLICT_STROKE_PATTERN
    return ''


def dof_left_count(text) -> Optional[int]:
    """``N`` from ``'{N} DOF left'`` or ``'{N} DOF left · {M} unknown'``.

    Same parser as :func:`chip_text_jumps`. Any other string is None.
    ``'0 DOF left · 2 unknown'`` returns 0 so the chip click is a no-op.
    """
    if not isinstance(text, str) or not text:
        return None
    head, _sep, _tail = text.partition(' · ')
    if not head.endswith(' DOF left'):
        return None
    prefix = head[:-len(' DOF left')]
    try:
        return int(prefix)
    except ValueError:
        return None


# SolidWorks / Fusion convention on Kenforma's dark viewport:
# under = teal (already the overlay's active stroke), well = paper,
# over = the same red the overlay uses for +X / YZ.
CONSTRAINT_STATUS_COLOR_KEYS: dict[ConstraintSystemStatus, str] = {
    ConstraintSystemStatus.UNDERCONSTRAINED: 'underconstrained',
    ConstraintSystemStatus.WELL_CONSTRAINED: 'well_constrained',
    ConstraintSystemStatus.OVERCONSTRAINED:  'overconstrained',
}

_SEVERITY = {
    ConstraintSystemStatus.UNKNOWN:          0,
    ConstraintSystemStatus.WELL_CONSTRAINED: 1,
    ConstraintSystemStatus.UNDERCONSTRAINED: 2,
    ConstraintSystemStatus.OVERCONSTRAINED:  3,
}


def constraint_status_color_key(
    status: ConstraintSystemStatus,
    *,
    fallback: str = 'active',
) -> str:
    """Overlay palette key for ``status``. Unknown keeps the old teal."""
    return CONSTRAINT_STATUS_COLOR_KEYS.get(status, fallback)


def entity_color_key(state: ConstraintSystemStatus) -> str:
    """Palette key for one entity's :attr:`EntityDof.state`.

    ``UNKNOWN`` keeps the active teal. It is not painted as fully
    constrained. Both item-10 finding codes (``redundant`` and
    ``conflicting``) paint ``OVERCONSTRAINED``; the split lives on
    ``EntityDofReport.findings``, not on this key.
    """
    return constraint_status_color_key(state)


#: K6 names extras of these kinds as redundant dimensions (§7.2).
_DIMENSION_FINDING_KINDS = (
    'length', 'distance', 'angle', 'radius',
    'start_angle', 'sweep_angle',
    'path_length', 'arc_length',
)


def _finding_kind(finding) -> str:
    label = getattr(finding, 'label', '') or ''
    kind, _sep, _rest = label.partition('(')
    if kind in _DIMENSION_FINDING_KINDS:
        return kind
    return ''


def is_dimension_finding(finding) -> bool:
    """True when K6 would name this extra as a redundant dimension."""
    return bool(_finding_kind(finding))


def redundant_dimension_findings(report) -> list:
    """Redundant extras that are dimensions. Filters ``findings`` only."""
    if report is None:
        return []
    rows = []
    for finding in getattr(report, 'findings', ()) or ():
        if getattr(finding, 'code', '') != 'redundant':
            continue
        if is_dimension_finding(finding):
            rows.append(finding)
    return rows


def redundant_dimension_chip_text(count: int) -> str:
    """``1 redundant`` / ``N redundant``. Rows need not be dimensions."""
    n = int(count)
    if n == 1:
        return '1 redundant'
    return f'{n} redundant'


def is_redundant_dimension_chip(label: str) -> bool:
    """True for the chip secondary ``N redundant`` (and the old copy)."""
    text = (label or '').strip()
    if text.endswith(' redundant dimension') or text.endswith(
            ' redundant dimensions'):
        return True
    if text.endswith(' redundant') and not text.endswith(': redundant'):
        head = text[:-len(' redundant')]
        return head.isdigit()
    return False


def _is_over_defined(report) -> bool:
    """Today's Over-defined rule: status or any entity is OVER."""
    status = getattr(report, 'status', None)
    if status is ConstraintSystemStatus.OVERCONSTRAINED:
        return True
    by_id = getattr(report, 'by_id', None) or {}
    return any(
        getattr(entry, 'state', None)
        is ConstraintSystemStatus.OVERCONSTRAINED
        for entry in by_id.values()
    )


def _has_conflicting_findings(report) -> bool:
    for finding in getattr(report, 'findings', ()) or ():
        if getattr(finding, 'code', None) == 'conflicting':
            return True
    return False


def _is_conflict(report) -> bool:
    """Conflict: over-defined today, or conflicting findings."""
    return _is_over_defined(report) or _has_conflicting_findings(report)


def _is_unsolvable(report) -> bool:
    """Unsolvable when the diagnosis solve failed *and* is not a conflict.

    ``report.provisional`` is True when ``_diagnosis_point`` did not
    converge or was non-finite. It is also True on ordinary
    Over-defined conflicting-length sketches (Decision 5 pins
    ``Over-defined``). Budget skip is ``complete`` false / DOF
    pending, not this flag. No existing field separates "cannot be
    solved" from "over-defined that failed to converge", so
    Unsolvable does not steal Conflict. Kernel reviews this rule.
    """
    if not getattr(report, 'provisional', False):
        return False
    if not getattr(report, 'complete', True):
        return False
    if _is_conflict(report):
        return False
    return True


def definition_state(report, *, dangling=0) -> str:
    """Whole-sketch definition state. Driven is not returned here.

    Precedence: Unsolvable (when distinguishable), then Conflict,
    then Dangling, then under / fully. Silent (``''``) when there
    is no ranked report.
    """
    text = report_chip_text(report, dangling=dangling)
    if text == 'Unsolvable':
        return SketchDefinitionState.UNSOLVABLE
    if text == 'Over-defined':
        return SketchDefinitionState.CONFLICT
    if text.startswith('Dangling'):
        return SketchDefinitionState.DANGLING
    if text == 'Fully constrained':
        return SketchDefinitionState.FULLY_DEFINED
    if 'DOF left' in text:
        return SketchDefinitionState.UNDER_DEFINED
    return ''


def status_colour_key_tooltip() -> str:
    """Colour key for the six definition states. Chip hover copy."""
    return (
        'Teal: under-defined, can still move\n'
        'Paper: fully defined\n'
        'Yellow: conflict, click to list the conflicting relations\n'
        'Red: unsolvable, click to list the relations involved\n'
        'Peach: dangling, a relation points at geometry that is gone\n'
        'Grey: driven (reference) dimension'
    )


def _unknown_entity_count(report) -> int:
    by_id = getattr(report, 'by_id', None) or {}
    count = 0
    for entry in by_id.values():
        if getattr(entry, 'state', None) is ConstraintSystemStatus.UNKNOWN:
            count += 1
    return count


def report_chip_text(report, *, dangling=0) -> str:
    """Chip copy from an ``entity_dof`` report. Blank when silent.

    ``{N} DOF left`` uses ``report.total_dof``, the Jacobian nullity.
    When any ``by_id`` entry is ``UNKNOWN`` the chip is
    ``{N} DOF left · {M} unknown`` (space, U+00B7, space; ``unknown``
    never pluralises), including ``0 DOF left · {M} unknown``. That
    string never contains ``Fully``. ``M == 0`` is unchanged
    (``Fully constrained`` / ``{N} DOF left``).
    ``Fully constrained`` is well-constrained and nullity 0, and
    only when every entity in the report is well-constrained.
    ``Over-defined`` wins even when nullity is still positive
    or some entities are ``UNKNOWN``. K6's redundant-dimension
    count is clickable secondary text, not this primary label.
    A report that could not be ranked (``total_dof == -1``) draws
    nothing. ``DOF pending`` is not a report; the session owns it.
    ``Unsolvable`` is only when the diagnosis solve failed and the
    report is not already a conflict (see :func:`_is_unsolvable`).
    ``Dangling · N`` wins over under / fully when ``dangling`` is
    positive. Canonical for 9b and 9c.
    """
    if report is None:
        return ''
    total = getattr(report, 'total_dof', None)
    status = getattr(report, 'status', None)
    if total == -1:
        return ''
    if _is_unsolvable(report):
        return 'Unsolvable'
    if _is_conflict(report):
        return 'Over-defined'
    if int(dangling or 0) > 0:
        return f'Dangling · {int(dangling)}'
    unknown = _unknown_entity_count(report)
    if unknown:
        n = total if isinstance(total, int) and total >= 0 else 0
        return f'{n} DOF left · {unknown} unknown'
    if (status is ConstraintSystemStatus.WELL_CONSTRAINED
            and total == 0):
        by_id = getattr(report, 'by_id', None) or {}
        for entry in by_id.values():
            state = getattr(entry, 'state', None)
            if state is not ConstraintSystemStatus.WELL_CONSTRAINED:
                return ''
        return 'Fully constrained'
    if status is ConstraintSystemStatus.UNDERCONSTRAINED and isinstance(total, int):
        return f'{total} DOF left'
    return ''


def chip_label_color_key(label: str, status=None) -> str:
    """Overlay palette key for a painted chip label.

    ``{N} DOF left · {M} unknown`` takes the under-constrained key,
    including ``0 DOF left · {M} unknown``. That form is never
    ``well_constrained``.
    """
    if label == 'DOF pending':
        return 'active'
    if label == 'Fully constrained':
        return 'well_constrained'
    if label == 'Unsolvable' or (label or '').startswith('Unsolvable'):
        return 'unsolvable'
    if (label or '').startswith('Dangling'):
        return 'dangling'
    if (label or '').startswith('Over-defined') or label == 'Over-constrained':
        return 'conflict'
    if is_redundant_dimension_chip(label):
        return 'overconstrained'
    if ' DOF left' in (label or ''):
        return 'underconstrained'
    if status is not None:
        return constraint_status_color_key(status)
    return 'active'


def chip_text_jumps(text: str) -> bool:
    """True when a chip click / Tab should walk under-constrained entities.

    Any ``{N} DOF left`` with ``N > 0``, including
    ``{N} DOF left · {M} unknown``, jumps. ``0 DOF left · {M} unknown``
    is a no-op.
    """
    n = dof_left_count(text)
    return n is not None and n > 0


def pinned_chip_text(status: ConstraintSystemStatus) -> str:
    """Chip copy for a test pin that names a status and not a report.

    Under-constrained needs a nullity, so a pin of that status alone
    stays blank. Callers with a report use :func:`report_chip_text`.
    """
    if status is ConstraintSystemStatus.WELL_CONSTRAINED:
        return 'Fully constrained'
    if status is ConstraintSystemStatus.OVERCONSTRAINED:
        return 'Over-defined'
    return ''


def listed_redundant_count(report) -> int:
    """Redundant extras the conflict list shows, or 0.

    Same-class non-dimension extras open the list, so the chip
    count is every redundant row (dimension and not), not only
    the K6 dimension extras.
    """
    if report is None:
        return 0
    findings = getattr(report, 'findings', ()) or ()
    if not any(
        getattr(finding, 'code', None) == 'redundant'
        and not is_dimension_finding(finding)
        for finding in findings
    ):
        return 0
    return sum(
        1 for finding in findings
        if getattr(finding, 'code', None) == 'redundant')


def report_chip_secondary(report) -> str:
    """Clickable redundant count. Empty when none are named.

    When the conflict list shows redundant rows, the count is
    those rows so a mixed coincident-plus-length chip is
    ``2 redundant``, not ``1``. Otherwise K6's dimension extras.
    """
    extras = redundant_dimension_findings(report)
    count = listed_redundant_count(report) or len(extras)
    if not count:
        return ''
    return redundant_dimension_chip_text(count)


def chip_paint_text(label: str, secondary: str = '') -> str:
    """Chip label plus the over-defined / unsolvable glyph. Paint only.

    When the sketch is over-defined and extras are named,
    ``secondary`` is the clickable ``N redundant`` count after a
    middle dot. Unsolvable names the state with "?" so it does
    not read as Over-defined when both chips use ``error``.
    """
    if label == 'Over-defined':
        painted = f'{label} {CONFLICT_GLYPH}'
    elif label == 'Unsolvable':
        painted = f'{label} {UNSOLVABLE_GLYPH}'
    else:
        painted = label or ''
    extra = secondary or ''
    if painted == f'Over-defined {CONFLICT_GLYPH}' and extra:
        return f'{painted} · {extra}'
    return painted


def chip_paint_from_report(report) -> str:
    """Painted chip, including secondary redundant count."""
    return chip_paint_text(
        report_chip_text(report),
        report_chip_secondary(report),
    )


def worst_constraint_status(
    statuses,
) -> ConstraintSystemStatus:
    """Over beats under beats well. Empty → UNKNOWN."""
    worst = ConstraintSystemStatus.UNKNOWN
    for status in statuses or ():
        if status is None:
            continue
        if not isinstance(status, ConstraintSystemStatus):
            try:
                status = ConstraintSystemStatus(status)
            except (TypeError, ValueError):
                continue
        if _SEVERITY.get(status, 0) > _SEVERITY.get(worst, 0):
            worst = status
    return worst


def stored_system_status(sketch) -> ConstraintSystemStatus:
    """Last status ``solve`` / ``diagnose`` hung on the sketch, or UNKNOWN."""
    raw = getattr(sketch, '_system_status', None)
    if isinstance(raw, ConstraintSystemStatus):
        return raw
    if isinstance(raw, str):
        try:
            return ConstraintSystemStatus(raw)
        except ValueError:
            return ConstraintSystemStatus.UNKNOWN
    return ConstraintSystemStatus.UNKNOWN


def status_for_sketch(sketch) -> ConstraintSystemStatus:
    """Prefer a stored solve status; otherwise :func:`diagnose_sketch`.

    Overlay load uses this once per sketch, not inside ``paintEvent``.
    """
    stored = stored_system_status(sketch)
    if stored is not ConstraintSystemStatus.UNKNOWN:
        return stored
    from kenforma.solver import diagnose_sketch
    return diagnose_sketch(sketch)
