"""
kenforma.ui.product_sketch_pattern
==================================
Ctrl+K Linear Sketch Pattern… / Polar Sketch Pattern… — typed forms
over the shipped ``linear_pattern_entities`` /
``circular_pattern_entities`` API (no API change).

Two commands share one backend (UXC ruling: no mode toggle). The
circular row is titled Polar Sketch Pattern… so existing palette
top-1s hold. A lone construction line beside other picks is the
linear direction; a lone point beside other picks is the polar
centre. OK writes one call through the window's one-undo-step
sketch write. Count is 2–100 (UI cap). Reverse is a check box;
negative spacing is refused.

Qt-free: discovery and ``bind_*`` import no dialog and build no widget.
"""

from __future__ import annotations

import ast
import math
import re

from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    normalize_numeric_text,
    other_unit_hint,
    unit_suffix_hint,
)
from kenforma.ui._source_rewrite import (
    display_length_unit,
    python_magnitude_literal,
    quantity_text,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.sketch_constraint import (
    OverlayCircle,
    OverlayLine,
    OverlayPoint,
    _sitting_function,
    is_overlay_origin,
)
from kenforma.ui.sketch_draw import arc_polyline, can_author
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _append_to_sketch,
    _ensure_angle_unit,
    _ensure_length_unit,
    _imported_names,
    _join,
    _last_import_line,
    _parse,
    _part_name,
)
from kenforma.ui.sketch_entity_feedback import (
    entity_is_construction,
    is_construction_alias,
)


LINEAR = 'linear'
CIRCULAR = 'circular'
KEY_LINEAR = 'sketch_linear_pattern'
KEY_CIRCULAR = 'sketch_circular_pattern'
TITLE_LINEAR = 'Linear Sketch Pattern…'
TITLE_CIRCULAR = 'Polar Sketch Pattern…'
LINEAR_KEYWORDS = (
    'linear sketch pattern',
    'sketch linear',
    'row of copies',
)
CIRCULAR_KEYWORDS = (
    'circular sketch pattern',
    'polar sketch pattern',
    'sketch circular',
    'sketch polar',
)
OBJECT_NAME_LINEAR = 'KenformaLinearSketchPatternDialog'
OBJECT_NAME_CIRCULAR = 'KenformaPolarSketchPatternDialog'
OK_TOOLTIP_LINEAR = 'Copy the selected entities in a row.'
OK_TOOLTIP_CIRCULAR = 'Copy the selected entities around a point.'

AXIS_X = (1, 0)
AXIS_Y = (0, 1)
ORIGIN = 'sk.origin'

COUNT_MIN = 2
COUNT_MAX = 100
DEFAULT_COUNT_LINEAR = 3
DEFAULT_COUNT_CIRCULAR = 4
DEFAULT_ANGLE = 360.0
REVERSE_LABEL = '&Reverse direction'

NO_SKETCH = 'Open a sketch first.'
ASSEMBLY_REFUSAL = (
    'Linear and Polar Sketch Pattern draw in a part sketch.')
NOTHING_SELECTED = 'Select sketch entities first.'
NEED_COUNT = 'Count must be a whole number from 2 to 100.'
NEGATIVE_SPACING = (
    'Spacing cannot be negative. Tick Reverse direction instead.')
ZERO_SPACING = 'Spacing must be greater than 0.'
NEED_SPACING = 'Enter a spacing greater than 0.'
NEED_ANGLE = 'Enter an angle in degrees.'
ANGLE_RANGE = (
    'Angle must be more than 0 and at most 360.')
SKIP_BAD = (
    'Skip copies takes copy numbers separated by commas, like 2, 5.')
SKIP_RANGE = (
    'There is no copy {n}; the copies are numbered 1 to {last}.')
SKIP_TWICE = 'Copy {n} is listed twice in Skip copies.'
SKIP_ALL = 'Every copy is skipped; leave at least one.'
STALE = (
    'The file changed while {title} was open. Cancel, then run it again.')
NOT_CHANGED = 'The sketch was not changed.'
UNNAMEABLE_ONE = (
    "One picked {kind} can't be named automatically. Cancel, give it a "
    'name in the file, then run {title} again.')
UNNAMEABLE_MANY = (
    "{n} picked entities can't be named automatically. Cancel, give them "
    'names in the file, then run {title} again.')
UNNAMED_LABEL = 'unnamed {kind}'
ORIGIN_LABEL = 'Origin'
KERNEL_PLAIN = {
    'coincident_copy': (
        'A copy would land on the original. Pick a different centre '
        'or a different entity.'),
    'count': NEED_COUNT,
    'skip': SKIP_BAD,
    'degenerate_axis': (
        'That direction has no length. Pick a different line.'),
    'unsupported_entity': 'That entity cannot be patterned.',
    'non_finite': 'Enter a finite number.',
    'unsolved': 'The sketch did not solve, so copies cannot be placed.',
    'unsolved_sketch': (
        'The sketch did not solve, so copies cannot be placed.'),
    'failed': 'Could not make the pattern.',
}

_IMPORT = {
    LINEAR: 'from kenforma.sketch.transform import linear_pattern_entities',
    CIRCULAR: 'from kenforma.sketch.transform import circular_pattern_entities',
}
_CALL = {
    LINEAR: 'linear_pattern_entities',
    CIRCULAR: 'circular_pattern_entities',
}
_DEFAULT_SPACING = {
    'um': 10000.0, 'mm': 10.0, 'cm': 1.0, 'm': 0.01, 'meter': 0.01,
    'inch': 0.5, 'in': 0.5,
}
_SI_PER_UNIT = {
    'um': 1e-6, 'mm': 0.001, 'cm': 0.01, 'm': 1.0, 'meter': 1.0,
    'inch': 0.0254, 'in': 0.0254,
}
_SKIP_SPLIT = re.compile(r'[,;\s]+')
_INT = re.compile(r'\d+')
_WHOLE = re.compile(r'[+-]?\d+')
_KINDS = (OverlayLine, OverlayPoint, OverlayCircle)


def unit_label(unit: str) -> str:
    if unit == 'um':
        return '\u00b5m'
    if unit == 'meter':
        return 'm'
    return 'in' if unit in ('inch', 'in') else (unit or 'mm')


def si_per_unit(unit: str) -> float:
    return _SI_PER_UNIT.get(unit or 'mm', 0.001)


def length_unit(window) -> str:
    return display_length_unit(current_source(window))


def default_spacing_value(unit: str) -> float:
    return float(_DEFAULT_SPACING.get(unit or 'mm', 10.0))


def default_spacing_text(unit: str) -> str:
    value = default_spacing_value(unit)
    if float(value).is_integer():
        return str(int(value))
    return f'{value:g}'


def sketch_disabled_reason(window) -> str:
    if window is None or window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    viewport = getattr(window, '_viewport', None)
    if getattr(viewport, 'sketch_plane', None) is None:
        return NO_SKETCH
    return ''


def sketch_command_enabled(window) -> bool:
    return sketch_disabled_reason(window) == ''


def parse_count(text) -> tuple:
    raw = normalize_numeric_text(text).strip()
    if not raw or _WHOLE.fullmatch(raw) is None:
        return None, NEED_COUNT
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None, NEED_COUNT
    if value < COUNT_MIN or value > COUNT_MAX:
        return None, NEED_COUNT
    return value, ''


def _spacing_refusal(value: float) -> str:
    if value < 0.0:
        return NEGATIVE_SPACING
    return ZERO_SPACING if value == 0.0 else ''


def _angle_refusal(value: float) -> str:
    return ANGLE_RANGE if value <= 0.0 or value > 360.0 else ''


def parse_spacing(text, unit: str) -> tuple:
    hint = decimal_comma_hint('' if text is None else str(text))
    if hint is not None:
        return None, hint
    raw = normalize_numeric_text(text).strip()
    try:
        value = float(raw)
    except (TypeError, ValueError):
        # '10 mm' in a mm file: say to drop the unit, as Component
        # Linear Pattern does, not 'greater than 0' (#4334 UXC r742_).
        # Name the unit as the field label does: '(in)', not '(inch)'
        # (#4349 UXC r811_).
        suffix = unit_suffix_hint(
            text, unit_label(unit), same_unit_only=True,
            refusal=_spacing_refusal)
        if suffix is None:
            suffix = other_unit_hint(
                text, 'Spacing', unit_label(unit), refusal=_spacing_refusal)
        if suffix is not None:
            return None, suffix
        return None, NEED_SPACING
    if not math.isfinite(value):
        return None, NEED_SPACING
    if value < 0.0:
        return None, NEGATIVE_SPACING
    if value == 0.0:
        return None, ZERO_SPACING
    return value * si_per_unit(unit), ''


def parse_angle(text) -> tuple:
    hint = decimal_comma_hint('' if text is None else str(text))
    if hint is not None:
        return None, hint
    raw = normalize_numeric_text(text).strip()
    if not raw:
        return None, NEED_ANGLE
    try:
        value = float(raw)
    except (TypeError, ValueError):
        # '30 deg' / '30°': say to drop the unit, named as the '(°)' label
        # does (#4353 UXC r822_). A refused number gets the range copy.
        suffix = unit_suffix_hint(
            text, '°', same_unit_only=True, refusal=_angle_refusal)
        if suffix is None:
            suffix = other_unit_hint(
                text, 'Angle', '°', refusal=_angle_refusal)
        if suffix is not None:
            return None, suffix
        return None, NEED_ANGLE
    if not math.isfinite(value):
        return None, NEED_ANGLE
    if value <= 0.0 or value > 360.0:
        return None, ANGLE_RANGE
    return value, ''


def parse_skip(text, count: int) -> tuple:
    raw = ('' if text is None else str(text)).strip()
    if not raw:
        return (), ''
    parts = [p for p in _SKIP_SPLIT.split(raw) if p]
    if not parts:
        return (), ''
    last = int(count) - 1
    seen: set[int] = set()
    nums: list[int] = []
    for part in parts:
        if _INT.fullmatch(part) is None:
            return None, SKIP_BAD
        n = int(part)
        if n < 1 or n > last:
            return None, SKIP_RANGE.format(n=n, last=last)
        if n in seen:
            return None, SKIP_TWICE.format(n=n)
        seen.add(n)
        nums.append(n)
    if last >= 1 and len(nums) == last:
        return None, SKIP_ALL
    return tuple(sorted(nums)), ''


def _copy_runs(nums) -> list[tuple[int, int]]:
    values = [int(n) for n in nums]
    if not values:
        return []
    runs: list[tuple[int, int]] = []
    start = prev = values[0]
    for n in values[1:]:
        if n == prev + 1:
            prev = n
            continue
        runs.append((start, prev))
        start = prev = n
    runs.append((start, prev))
    return runs


def _format_copy_list(nums) -> str:
    runs = _copy_runs(nums)
    if not runs:
        return ''
    if all(b > a for a, b in runs):
        return ', '.join(f'{a}–{b}' for a, b in runs)
    return ', '.join(str(n) for n in nums)


def linear_readback(count: int, skip=()) -> str:
    skip_set = set(skip or ())
    copies = [i for i in range(1, int(count)) if i not in skip_set]
    total = int(count) - 1
    shown = len(copies)
    if shown <= 0:
        return ''
    listing = _format_copy_list(copies)
    word = 'copy' if shown == 1 and '–' not in listing else 'copies'
    return f'Makes {word} {listing} ({shown} of {total}).'


def _is_full_turn(deg: float) -> bool:
    if abs(float(deg)) < 1e-6:
        return False
    turns = float(deg) / 360.0
    return abs(turns - round(turns)) * 360.0 < 1e-6


def _deg_text(value: float) -> str:
    return f'{float(value):g}'


def circular_readback(count: int, total_deg: float) -> str:
    n = int(count) - 1
    if n < 1:
        return ''
    total = float(total_deg)
    if _is_full_turn(total):
        step = total / int(count)
        return f'Makes {n} copies, one every {_deg_text(step)}°.'
    step = total / n
    return (
        f'Makes {n} copies, {_deg_text(step)}° apart, '
        f'the last at {_deg_text(total)}°.'
    )


def picked_entities(window) -> tuple:
    viewport = getattr(window, '_viewport', None)
    picked = tuple(getattr(viewport, 'selected_overlay_lines', ()) or ())
    return tuple(item for item in picked if isinstance(item, _KINDS))


def overlay_pool(window) -> tuple:
    viewport = getattr(window, '_viewport', None)
    pool = tuple(getattr(viewport, 'overlay_entities', ()) or ())
    if pool:
        return pool
    return tuple(getattr(viewport, '_overlay_entities', ()) or ())


def _construction_lines(entities) -> tuple:
    aliases = tuple(
        item for item in entities
        if isinstance(item, OverlayLine) and is_construction_alias(item))
    if aliases:
        return aliases
    return tuple(
        item for item in entities
        if isinstance(item, OverlayLine) and entity_is_construction(item))


def _points(entities) -> tuple:
    return tuple(
        item for item in entities
        if isinstance(item, OverlayPoint) and not is_overlay_origin(item))


def seed_reference(kind: str, picked) -> object:
    picked = tuple(picked or ())
    if kind == CIRCULAR:
        points = _points(picked)
        if len(points) == 1 and any(item is not points[0] for item in picked):
            return points[0]
        return ORIGIN
    lines = _construction_lines(picked)
    if len(lines) == 1 and any(item is not lines[0] for item in picked):
        return lines[0]
    return AXIS_X


def copies_for(picked, chosen) -> tuple:
    picked = tuple(picked or ())
    if chosen is None or chosen in (AXIS_X, AXIS_Y, ORIGIN):
        return picked
    chosen_name = str(getattr(chosen, 'name', '') or chosen or '')
    rest = tuple(
        item for item in picked
        if item is not chosen
        and str(getattr(item, 'name', '') or '') != chosen_name)
    if rest:
        return rest
    return picked


def copy_write_name(entity, pool) -> str:
    if is_overlay_origin(entity):
        return ORIGIN
    if is_construction_alias(entity):
        lineno = int(getattr(entity, 'lineno', 0) or 0)
        for item in pool or ():
            if (item is not entity
                    and int(getattr(item, 'lineno', 0) or 0) == lineno
                    and not is_construction_alias(item)
                    and type(item) is type(entity)
                    and str(getattr(item, 'name', '') or '')):
                return str(item.name)
        return str(getattr(entity, 'name', '') or '')
    return str(getattr(entity, 'name', '') or getattr(entity, 'write_name', '')
               or '')


def reference_write_name(reference, pool) -> str:
    if reference in (AXIS_X, AXIS_Y):
        return f'({int(reference[0])}, {int(reference[1])})'
    if reference == ORIGIN or is_overlay_origin(reference):
        return ORIGIN
    name = str(getattr(reference, 'name', '') or getattr(
        reference, 'write_name', '') or reference or '')
    if name in ('origin', ORIGIN):
        return ORIGIN
    return name


def display_name(entity) -> str:
    if entity in (AXIS_X, AXIS_Y):
        return 'X axis' if entity == AXIS_X else 'Y axis'
    if entity == ORIGIN or is_overlay_origin(entity):
        return 'Origin'
    name = str(getattr(entity, 'name', '') or '')
    if is_construction_alias(entity) or (
            isinstance(entity, OverlayLine) and entity_is_construction(entity)):
        return f'{name} (construction)' if name else 'construction'
    return name


def _kind_word(entity) -> str:
    if isinstance(entity, OverlayLine):
        return 'line'
    if isinstance(entity, OverlayCircle):
        return str(getattr(entity, 'kind', '') or 'circle')
    if isinstance(entity, OverlayPoint):
        return 'point'
    return 'entity'


def unnameable_note(refused, kind) -> str:
    """Pattern-worded refusal for picks the file gives no name to."""
    title = (TITLE_LINEAR if kind == LINEAR else TITLE_CIRCULAR).rstrip('…')
    refused = tuple(refused or ())
    if len(refused) == 1:
        return UNNAMEABLE_ONE.format(kind=_kind_word(refused[0]), title=title)
    return UNNAMEABLE_MANY.format(n=len(refused), title=title)


def copies_naming(copies, source=None, placed=None) -> tuple:
    """(labels, refused): each pick as the write will emit it, in order.

    The origin reads ``Origin``. A pick the write cannot name stays in
    the labels as ``unnamed <kind>`` and is listed in ``refused``.
    """
    labels = []
    refused = []
    seen = set()
    text, target, used = source, None, None
    if source and placed is not None:
        tree = _parse(source)
        if not isinstance(tree, Refusal):
            part = _part_name(tree)
            if part is not None:
                target = _sitting_function(tree, part, placed)
                if target is not None:
                    from kenforma.ui.sketch_emit import reserved_sketch_names
                    used = reserved_sketch_names(text, target)
    for entity in copies or ():
        if is_overlay_origin(entity):
            label = ORIGIN_LABEL
        elif text is not None and target is not None:
            from kenforma.ui.sketch_construction import _ensure_geom_name
            ensured, text, target, used = _ensure_geom_name(
                text, target, entity, used)
            if isinstance(ensured, Refusal):
                refused.append(entity)
                labels.append(UNNAMED_LABEL.format(kind=_kind_word(entity)))
                continue
            label = str(ensured or '')
        else:
            label = str(getattr(entity, 'name', '') or '')
        if label and label not in seen:
            seen.add(label)
            labels.append(label)
    return labels, tuple(refused)


def copies_label(copies, source=None, placed=None) -> str:
    """Names as the write will emit them, including unnamed picks."""
    labels, _refused = copies_naming(copies, source, placed)
    return ', '.join(labels)


def plain_kernel_error(exc) -> str:
    code = str(getattr(exc, 'code', '') or '')
    return KERNEL_PLAIN.get(code) or KERNEL_PLAIN['failed']


def refusal_strings() -> tuple:
    return (
        NO_SKETCH,
        ASSEMBLY_REFUSAL,
        NOTHING_SELECTED,
        NEED_COUNT,
        NEGATIVE_SPACING,
        ZERO_SPACING,
        NEED_SPACING,
        NEED_ANGLE,
        ANGLE_RANGE,
        SKIP_BAD,
        SKIP_RANGE.format(n=9, last=5),
        SKIP_RANGE.format(n=0, last=5),
        SKIP_TWICE.format(n=3),
        SKIP_ALL,
        STALE.format(title=TITLE_LINEAR.rstrip('…')),
        STALE.format(title=TITLE_CIRCULAR.rstrip('…')),
        UNNAMEABLE_ONE.format(kind='line', title=TITLE_LINEAR.rstrip('…')),
        UNNAMEABLE_ONE.format(kind='arc', title=TITLE_CIRCULAR.rstrip('…')),
        UNNAMEABLE_MANY.format(n=12, title=TITLE_CIRCULAR.rstrip('…')),
        linear_readback(6, (2, 5)),
        linear_readback(100, tuple(range(2, 99, 2))),
        circular_readback(4, 360.0),
        circular_readback(5, 90.0),
        *KERNEL_PLAIN.values(),
    )


def _pt(sketch, cache, uv):
    from kenforma.units import meter
    key = (round(float(uv[0]), 12), round(float(uv[1]), 12))
    if key not in cache:
        cache[key] = sketch.point(key[0] * meter, key[1] * meter)
    return cache[key]


def _one(sketch, cache, entity, missing):
    from kenforma.units import meter, radian
    if isinstance(entity, OverlayPoint):
        if is_overlay_origin(entity):
            return sketch.origin
        return missing if entity.uv is None else _pt(sketch, cache, entity.uv)
    if isinstance(entity, OverlayLine):
        if entity.start_uv is None or entity.end_uv is None:
            return missing
        return sketch.line(
            _pt(sketch, cache, entity.start_uv),
            _pt(sketch, cache, entity.end_uv))
    if not isinstance(entity, OverlayCircle):
        return missing
    if entity.center_uv is None or entity.radius is None:
        return missing
    center = _pt(sketch, cache, entity.center_uv)
    radius = float(entity.radius) * meter
    if entity.kind != 'arc':
        return sketch.circle(center, radius)
    if entity.start_angle is None or entity.sweep_angle is None:
        return missing
    return sketch.arc(
        center, radius,
        float(entity.start_angle) * radian,
        float(entity.sweep_angle) * radian)


def _center_handle(sketch, cache, reference, missing):
    if reference == ORIGIN or is_overlay_origin(reference):
        return sketch.origin
    if isinstance(reference, OverlayPoint):
        return _one(sketch, cache, reference, missing)
    return missing


def _direction_handle(sketch, cache, reference, missing):
    if reference in (AXIS_X, AXIS_Y):
        return (float(reference[0]), float(reference[1]))
    if isinstance(reference, OverlayLine):
        return _one(sketch, cache, reference, missing)
    return missing


def _entity_polyline(entity) -> tuple:
    from kenforma.sketch import SketchCircle, SketchLine
    from kenforma.sketch._entities_geom import SketchArc, SketchPoint
    if isinstance(entity, SketchLine):
        return (
            (float(entity.start.x), float(entity.start.y)),
            (float(entity.end.x), float(entity.end.y)),
        )
    if isinstance(entity, SketchArc):
        return tuple(arc_polyline(
            (float(entity.center.x), float(entity.center.y)),
            float(entity.radius),
            float(entity.start_angle),
            float(entity.sweep_angle)))
    if isinstance(entity, SketchCircle):
        cx, cy = float(entity.center.x), float(entity.center.y)
        radius = float(entity.radius)
        return tuple(
            (cx + radius * math.cos(2.0 * math.pi * k / 32),
             cy + radius * math.sin(2.0 * math.pi * k / 32))
            for k in range(33)
        )
    if isinstance(entity, SketchPoint):
        return ((float(entity.x), float(entity.y)),) * 2
    return ()


def _throwaway(copies, reference, kind: str):
    from kenforma.sketch import Sketch
    missing = Refusal(NOTHING_SELECTED)
    sketch, cache, handles = Sketch(name='pattern_preview'), {}, []
    for entity in copies:
        handle = _one(sketch, cache, entity, missing)
        if isinstance(handle, Refusal):
            return handle
        handles.append(handle)
    if kind == CIRCULAR:
        center = _center_handle(sketch, cache, reference, missing)
        if isinstance(center, Refusal):
            return center
        return sketch, handles, center
    direction = _direction_handle(sketch, cache, reference, missing)
    if isinstance(direction, Refusal):
        return direction
    return sketch, handles, direction


def dry_run(kind, copies, reference, count, *, spacing_si=None, skip=(),
            angle_deg=None):
    from kenforma.sketch.transform import (
        SketchTransformError,
        circular_pattern_entities,
        linear_pattern_entities,
    )
    from kenforma.units import degree, meter
    if not copies:
        return Refusal(NOTHING_SELECTED)
    built = _throwaway(copies, reference, kind)
    if isinstance(built, Refusal):
        return built
    sketch, handles, extra = built
    try:
        if kind == CIRCULAR:
            made = circular_pattern_entities(
                sketch, handles, extra, count, float(angle_deg) * degree)
        else:
            made = linear_pattern_entities(
                sketch, handles, extra, count, float(spacing_si) * meter,
                skip=skip or None)
    except SketchTransformError as exc:
        return Refusal(plain_kernel_error(exc))
    except (TypeError, ValueError):
        return Refusal(KERNEL_PLAIN['failed'])
    return made


def preview_chains(kind, copies, reference, count, *, spacing_si=None,
                   skip=(), angle_deg=None) -> tuple:
    made = dry_run(
        kind, copies, reference, count,
        spacing_si=spacing_si, skip=skip, angle_deg=angle_deg)
    if isinstance(made, Refusal) or not made:
        return ()
    return tuple(chain for chain in (_entity_polyline(item) for item in made)
                 if chain)


def _ensure_import(source, tree, line, name):
    if name in _imported_names(tree):
        return source, tree
    after = _last_import_line(tree)
    lines = source.splitlines()
    if after <= 0:
        new = [line, ''] + lines
    else:
        insert = [line]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    text = _join(source, new)
    return text, ast.parse(text)


def spacing_in_unit(spacing_si, unit: str) -> float:
    """The SI spacing in ``unit``, tidied back to the typed value.

    Dividing by the unit's SI factor can land a few ulp off the number
    the user typed (125.6 mm comes back as 125.59999999999998). Snap to
    the 15-significant-digit value when it is within 4 ulp, the same
    rule DXF import uses, so the file reads what was typed.

    The limit is 4 ulp on any quotient, typed or not: a computed 2/3 mm
    can snap to ``0.666666666666667`` (3 ulp), while 1/3 mm (5+ ulp) is
    left alone. Only typed values reach this from the dialog, and every
    typed tenth, hundredth and thousandth snaps by at most 1 ulp.
    """
    value = float(spacing_si) / si_per_unit(unit)
    tidy = float(f'{value:.15g}')
    if math.isfinite(value) and abs(tidy - value) <= 4 * math.ulp(value):
        value = tidy
    return value


def _qty(value, unit: str, source: str) -> str:
    fragment = quantity_text(value, unit, source=source)
    if isinstance(fragment, Refusal):
        return f'{python_magnitude_literal(value)} * {unit}'
    return fragment


def _skip_text(skip) -> str:
    nums = tuple(int(n) for n in (skip or ()))
    if not nums:
        return ''
    inner = ', '.join(str(n) for n in nums)
    return f', skip=({inner})' if len(nums) != 1 else f', skip=({nums[0]},)'


def emit_pattern(source, placed, kind, copies, reference, count, *,
                 spacing_si=None, skip=(), angle_deg=None, pool=()):
    if not copies:
        return Refusal(NOTHING_SELECTED)
    if not can_author(placed):
        return Refusal(NO_SKETCH)
    preview = dry_run(
        kind, copies, reference, count,
        spacing_si=spacing_si, skip=skip, angle_deg=angle_deg)
    if isinstance(preview, Refusal):
        return preview
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(NO_SKETCH)
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(NO_SKETCH)
    # Unnamed picks get a name the way Construction does (brief: through
    # sketch_construction._ensure_geom_name), so the write copies exactly
    # what the dry run and the ghost showed.
    from kenforma.ui.sketch_construction import _ensure_geom_name
    from kenforma.ui.sketch_emit import reserved_sketch_names
    text = source
    used = reserved_sketch_names(text, target)
    names = []
    seen = set()
    refused = []
    for entity in copies:
        if is_overlay_origin(entity):
            name = ORIGIN
        else:
            name, text, target, used = _ensure_geom_name(
                text, target, entity, used)
            if isinstance(name, Refusal):
                refused.append(entity)
                continue
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    if refused:
        return Refusal(unnameable_note(refused, kind))
    if not names:
        return Refusal(NOTHING_SELECTED)
    tree = ast.parse(text)
    if kind == LINEAR:
        unit, text, tree = _ensure_length_unit(text, tree)
    else:
        _unit, text, tree = _ensure_angle_unit(text, tree)
        unit = _unit
    text, tree = _ensure_import(text, tree, _IMPORT[kind], _CALL[kind])
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(NO_SKETCH)
    listed = ', '.join(names)
    ref = reference_write_name(reference, pool)
    if kind == CIRCULAR:
        angle = _qty(float(angle_deg), unit or 'degree', text)
        call = (
            f'{_CALL[kind]}(sk, [{listed}], {ref}, {int(count)}, {angle})')
    else:
        spacing = _qty(spacing_in_unit(spacing_si, unit), unit, text)
        call = (
            f'{_CALL[kind]}(sk, [{listed}], {ref}, {int(count)}, {spacing}'
            f'{_skip_text(skip)})')
    text, call_line = _append_to_sketch(text, target, [call])
    label = names[0] if len(names) == 1 else f'{len(names)} entities'
    title = TITLE_LINEAR if kind == LINEAR else TITLE_CIRCULAR
    return SourceEdit(
        text=text, call_line=call_line,
        summary=f'{title.rstrip("…")} {label}.',
        base=source,
    )


def apply_pattern_to_window(window, kind, copies, reference, count, *,
                            spacing_si=None, skip=(), angle_deg=None,
                            base=None):
    reason = sketch_disabled_reason(window)
    if reason:
        return Refusal(reason)
    source = current_source(window)
    title = TITLE_LINEAR if kind == LINEAR else TITLE_CIRCULAR
    if base is not None and source != base:
        return Refusal(STALE.format(title=title.rstrip('…')))
    placed = getattr(getattr(window, '_viewport', None), 'sketch_plane', None)
    edit = emit_pattern(
        source, placed, kind, copies, reference, count,
        spacing_si=spacing_si, skip=skip, angle_deg=angle_deg,
        pool=overlay_pool(window))
    if isinstance(edit, Refusal):
        return edit
    window._apply_text_source_edit(edit)
    if current_source(window) != edit.text:
        return Refusal(NOT_CHANGED)
    return edit


def bind_linear(window):
    def _run():
        from kenforma.ui.product_sketch_pattern_dialog import open_sketch_pattern
        open_sketch_pattern(window, LINEAR)
    return _run


def bind_circular(window):
    def _run():
        from kenforma.ui.product_sketch_pattern_dialog import open_sketch_pattern
        open_sketch_pattern(window, CIRCULAR)
    return _run
