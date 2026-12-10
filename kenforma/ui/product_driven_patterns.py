"""
kenforma.ui.product_driven_patterns
===================================
Retarget an existing curve / sketch / fill pattern call.

The shipped Part APIs stay put: ``pattern_curve(feature, curve, count,
*, align, name)``, ``pattern_sketch(feature, sk_points, *, name)``,
``pattern_fill(feature, sketch, spacing, *, name)``. This module
rewrites the unique existing call's seed / path / count / align /
spacing. It does not add skip / vary / table / variable kwargs, and
it does not go through the held basic rewriter that ignores
reference fields.

No Qt. The dialog is :mod:`kenforma.ui.product_driven_patterns_dialog`.
The host write is the existing private ``_replace_feature_source`` /
rerun / dirty / title / status path — not a new public window API.
A failed rebuild rolls that write back through the shared
``rebuild_after_edit`` seam.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from typing import Optional

from kenforma.geometry.pattern_driven import (
    FILL_SPACING,
    NO_FILL_POINTS,
    NO_SKETCH_POINTS,
    collect_author_points,
    curve_stations,
    fill_stations,
    placements_from_stations,
    require_align,
    require_count,
    require_spacing_si,
    resolve_curve,
    unknown_feature,
)
from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import (
    KIND_FEATURE,
    UNCHANGED,
    UNBOUND_REFERENCE,
    UNBOUND_REFERENCE_FIX,
    apply_node_replacements,
    canonical_unit_kind,
    collect_named_entities,
    convert_magnitude,
    emit_quantity,
    format_reference,
    insert_before_end,
    is_noop,
    parse_quantity_node,
    parse_source,
    refuse_exception,
    require_parses,
    rewrite_result,
    safe_rewrite,
)
from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.picking import Refusal
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit


OPTIONS_LABEL = 'Pattern references/options…'

MISSING_HOST = (
    'This host cannot retarget pattern references — it is missing '
    'the private source-replacement bindings.'
)
MISSING_HOST_FIX = (
    'Open the pattern from Edit Feature in the main window.'
)
STALE_SOURCE = 'The file changed since this dialog opened.'
STALE_SOURCE_FIX = 'Close this form and edit the pattern again.'
STALE_DOCUMENT = 'The document changed since this dialog opened.'
STALE_TARGET = 'The pattern target changed since this dialog opened.'
SELF_REF = 'A pattern cannot use itself as a seed or path.'
FUTURE_REF = 'A pattern cannot depend on a later feature.'
CYCLE_REF = 'That reference would create a cycle.'
AMBIGUOUS_COMPUTED = (
    'This pattern call uses a computed selector — retarget it in the '
    'file, or pick an explicit named reference.'
)
UNSUPPORTED_SELECTOR = (
    'That station set cannot be written with the shipped pattern API.'
)
INSUFFICIENT_STATIONS = 'Need at least two stations.'
WRITE_FAILED = 'Could not replace the pattern call in the file.'
REBUILD_FAILED_HINT = (
    'The file was updated. Use Undo if the rebuild error is not what '
    'you wanted — it was not rolled back automatically.'
)
REBUILD_ROLLED_BACK = (
    'The part did not rebuild, so the pattern was not changed.'
)
UNCHANGED_APPLY = 'No pattern references changed.'
UNCHANGED_APPLY_FIX = (
    'Change a seed, path, count, alignment, or spacing before Apply.'
)
TOO_MANY_STATIONS = (
    'That pattern would create too many stations to preview or apply here.'
)
TOO_MANY_STATIONS_FIX = 'Lower the count or increase the fill spacing.'
REBOUND_REF = 'Name {name!r} is rebound before this pattern call.'
REBOUND_REF_FIX = (
    'Use a live feature display name, or edit the source by hand.'
)
EMITTED_MISMATCH = (
    'The written spacing would not match the preview quantity.'
)
EMITTED_MISMATCH_FIX = (
    'Type a finite spacing in a bound unit and Apply again.'
)
PREVIEW_NOT_CERTIFIED = (
    'Station list is a schematic of instance origins, not a B-rep overlay.'
)
POINTS_READONLY = (
    'All author points; edit the sketch to change membership or order.'
)
NAME_TYPE_FIXED = (
    'Name and type stay put here. Rename in the feature tree, or create '
    'another pattern to change type.'
)
PREVIEW_STATION_CAP = 64
APPLY_STATION_CAP = 4096
_HUGE_STATIONS = 10 ** 12

ALIGN_NONE_TIP = (
    'Equal arc-length stations along the curve. Copies stay parallel '
    'to the seed (instance 0).'
)
ALIGN_TANGENT_TIP = (
    'Equal arc-length stations. Each copy rotates so the curve tangent '
    'at the seed maps onto the tangent at that station.'
)
FILL_SPACING_TIP = (
    'Square grid of in-region points; spacing is the grid pitch. The '
    'seed is instance 0 and stays put.'
)
SEED_TIP = (
    'The feature that is copied. Instance 0 is this seed and stays put.'
)
CURVE_TIP = (
    'A named helix, polyline path, or sketch that resolves as a curve.'
)
SKETCH_POINTS_TIP = (
    'A named sketch; author points other than the origin become '
    'stations in store order (instance 0 is the seed).'
)
FILL_SKETCH_TIP = (
    'A named closed sketch. Points of the square grid that sit inside '
    'the region become instances.'
)

_CURVE_KIND = 'pattern_curve'
_SKETCH_KIND = 'pattern_sketch'
_FILL_KIND = 'pattern_fill'
_KINDS = frozenset({_CURVE_KIND, _SKETCH_KIND, _FILL_KIND})
_ALIGN = frozenset({'none', 'tangent'})


@dataclass(frozen=True)
class DrivenPatternRetarget:
    """What the options form collected. Feature name and kind stay put."""

    kind: str
    name: str
    seed: str
    curve: str = ''
    sketch: str = ''
    points: tuple[str, ...] = ()
    count: Optional[int] = None
    align: str = 'none'
    spacing: Optional[float] = None
    unit: str = 'mm'
    spacing_unit: str = ''


@dataclass(frozen=True)
class StationPreview:
    """One preview row. ``index`` 0 is the seed (identity)."""

    index: int
    point_si: tuple[float, float, float]
    translation_si: tuple[float, float, float]
    is_seed: bool


def host_supports_driven_pattern_retarget(host) -> bool:
    """True when ``host`` has the private source-replacement bindings."""
    if host is None:
        return False
    editor = getattr(host, '_editor', None)
    if editor is None or not callable(getattr(editor, 'text', None)):
        return False
    if not callable(getattr(host, '_replace_feature_source', None)):
        return False
    if not callable(getattr(host, '_update_title', None)):
        return False
    if not callable(getattr(host, '_run_now_after_edit', None)):
        return False
    status = getattr(host, '_statusbar', None)
    if status is None:
        return False
    if not callable(getattr(status, 'show_message', None)):
        return False
    if not callable(getattr(status, 'show_error', None)):
        return False
    return True


def missing_host_reason() -> str:
    return f'{MISSING_HOST} {MISSING_HOST_FIX}'


def _features(part):
    feats = getattr(part, 'features', None)
    if feats is None:
        feats = getattr(part, '_features', None) or ()
    return list(feats)


def _feature_index(part, name: str) -> Optional[int]:
    for index, feat in enumerate(_features(part)):
        if str(getattr(feat, 'name', '') or '') == name:
            return index
    return None


def _lookup(part, name: str):
    getter = getattr(part, 'get_feature', None)
    if callable(getter) and name:
        return getter(name)
    for feat in _features(part):
        if str(getattr(feat, 'name', '') or '') == name:
            return feat
    return None


def list_seed_options(part, pattern_name: str) -> tuple[str, ...]:
    """Named features that sit before ``pattern_name`` in the tree."""
    if part is None:
        return ()
    limit = _feature_index(part, pattern_name)
    out = []
    for index, feat in enumerate(_features(part)):
        if limit is not None and index >= limit:
            break
        name = str(getattr(feat, 'name', '') or '')
        if not name or name == pattern_name:
            continue
        out.append(name)
    return tuple(out)


def list_curve_options(part, pattern_name: str) -> tuple[str, ...]:
    """Named helix / polyline / sketch curves before the pattern."""
    if part is None:
        return ()
    limit = _feature_index(part, pattern_name)
    out = []
    for index, feat in enumerate(_features(part)):
        if limit is not None and index >= limit:
            break
        name = str(getattr(feat, 'name', '') or '')
        if not name or name == pattern_name:
            continue
        try:
            resolve_curve(part, name)
        except (TypeError, ValueError):
            continue
        out.append(name)
    return tuple(out)


def list_sketch_point_options(part, pattern_name: str) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """``(sketch_name, author_point_names)`` with at least two points."""
    if part is None:
        return ()
    limit = _feature_index(part, pattern_name)
    out = []
    for index, feat in enumerate(_features(part)):
        if limit is not None and index >= limit:
            break
        if getattr(feat, 'kind', None) != 'sketch':
            continue
        name = str(getattr(feat, 'name', '') or '')
        if not name or name == pattern_name:
            continue
        names = author_point_names(part, name)
        if len(names) < 2:
            continue
        out.append((name, names))
    return tuple(out)


def list_fill_sketch_options(part, pattern_name: str) -> tuple[str, ...]:
    """Named closed sketches that can host a fill grid."""
    if part is None:
        return ()
    from kenforma.geometry.pattern_driven import _as_sketch, _fill_loops_uv

    limit = _feature_index(part, pattern_name)
    out = []
    for index, feat in enumerate(_features(part)):
        if limit is not None and index >= limit:
            break
        if getattr(feat, 'kind', None) != 'sketch':
            continue
        name = str(getattr(feat, 'name', '') or '')
        if not name or name == pattern_name:
            continue
        sketch = _as_sketch(part, name)
        if sketch is None:
            continue
        try:
            loops = _fill_loops_uv(sketch)
        except (TypeError, ValueError):
            continue
        if loops:
            out.append(name)
    return tuple(out)


def author_point_names(part, sketch_name: str) -> tuple[str, ...]:
    try:
        _sketch, names, points = collect_author_points(part, sketch_name)
    except (TypeError, ValueError):
        return ()
    if names:
        return tuple(str(n) for n in names if n)
    return tuple(f'P{i}' for i in range(len(points)))


def _unknown(kind: str, name: str) -> str:
    method = {
        _CURVE_KIND: 'pattern_curve',
        _SKETCH_KIND: 'pattern_sketch',
        _FILL_KIND: 'pattern_fill',
    }.get(kind, 'pattern_curve')
    return unknown_feature(method, name)


def validate_retarget(part, spec: DrivenPatternRetarget) -> Optional[Refusal]:
    """Refuse cycles, self, future, unknown, bad count / spacing.

    Station generation is bounded: a huge count or nested fill grid is
    a visible refusal, never a billion-item allocation.
    """
    refused = _validate_refs(part, spec)
    if refused is not None:
        return refused
    estimated = estimate_station_count(part, spec)
    if isinstance(estimated, Refusal):
        return estimated
    if estimated > APPLY_STATION_CAP:
        return Refusal(TOO_MANY_STATIONS, TOO_MANY_STATIONS_FIX)
    if estimated < 2:
        if spec.kind == _FILL_KIND:
            return Refusal(NO_FILL_POINTS, INSUFFICIENT_STATIONS)
        if spec.kind == _SKETCH_KIND:
            return Refusal(NO_SKETCH_POINTS, INSUFFICIENT_STATIONS)
        return Refusal(INSUFFICIENT_STATIONS, 'Raise the count or pick a longer curve.')
    return None


def _validate_refs(part, spec: DrivenPatternRetarget) -> Optional[Refusal]:
    """Cycles / self / future / unknown / count / spacing. No stations."""
    if spec.kind not in _KINDS:
        return Refusal(UNSUPPORTED_SELECTOR, 'Keep curve, sketch, or fill.')
    if part is None:
        return Refusal(
            'No built part to resolve pattern references against.',
            'Run the file, then edit the pattern again.')
    pattern_index = _feature_index(part, spec.name)
    if pattern_index is None:
        return Refusal(_unknown(spec.kind, spec.name), STALE_SOURCE_FIX)

    seed = (spec.seed or '').strip()
    if not seed:
        return Refusal(
            _unknown(spec.kind, seed),
            'Pick a named seed feature that sits above this pattern.')
    checked = _check_ref(part, spec, seed, pattern_index, role='seed')
    if checked is not None:
        return checked

    if spec.kind == _CURVE_KIND:
        curve = (spec.curve or '').strip()
        if not curve:
            return Refusal(
                _unknown(spec.kind, curve),
                'Pick a named curve that sits above this pattern.')
        checked = _check_ref(part, spec, curve, pattern_index, role='curve')
        if checked is not None:
            return checked
        try:
            require_count(spec.count)
        except ValueError as exc:
            return Refusal(str(exc), 'Give it a count of at least 2.')
        try:
            require_align(spec.align)
        except ValueError as exc:
            return Refusal(str(exc), "Use 'none' or 'tangent'.")
        return None

    if spec.kind == _SKETCH_KIND:
        sketch = (spec.sketch or '').strip()
        if not sketch:
            return Refusal(
                _unknown(spec.kind, sketch),
                'Pick a named sketch with at least two author points.')
        checked = _check_ref(part, spec, sketch, pattern_index, role='sketch')
        if checked is not None:
            return checked
        names = author_point_names(part, sketch)
        chosen = tuple(spec.points) if spec.points else names
        if len(chosen) < 2:
            return Refusal(NO_SKETCH_POINTS, INSUFFICIENT_STATIONS)
        if any(name not in names for name in chosen):
            return Refusal(
                UNSUPPORTED_SELECTOR,
                'Pick author points that belong to the selected sketch.')
        if chosen != names:
            return Refusal(
                UNSUPPORTED_SELECTOR,
                'The shipped API takes a named sketch (all author points '
                'in store order). Reorder points in the sketch, not here.')
        return None

    sketch = (spec.sketch or '').strip()
    if not sketch:
        return Refusal(
            _unknown(spec.kind, sketch),
            'Pick a named closed sketch.')
    checked = _check_ref(part, spec, sketch, pattern_index, role='sketch')
    if checked is not None:
        return checked
    value = _parse_spacing_value(spec.spacing, unit=_spacing_unit_of(spec))
    if isinstance(value, Refusal):
        return value
    if value is None or not math.isfinite(value) or value <= 0.0:
        return Refusal(FILL_SPACING, f'Give it a spacing in {_spacing_unit_of(spec)}.')
    si = _length_to_si(value, _spacing_unit_of(spec))
    if isinstance(si, Refusal):
        return si
    return None


def _spacing_unit_of(spec: DrivenPatternRetarget) -> str:
    return (spec.spacing_unit or spec.unit or 'mm').strip() or 'mm'


def _parse_spacing_value(spacing, *, unit: str = 'mm'):
    if isinstance(spacing, str):
        hint = decimal_comma_hint(spacing)
        if hint is not None:
            return Refusal(hint, f'Give it a spacing in {unit}.')
        spacing = normalize_numeric_text(spacing)
    try:
        return float(spacing)
    except (TypeError, ValueError, OverflowError):
        return None


def estimate_station_count(part, spec: DrivenPatternRetarget):
    """Upper bound on stations without building the placement list."""
    try:
        return _estimate_station_count(part, spec)
    except Exception as exc:
        return refuse_exception(exc)


def _estimate_station_count(part, spec: DrivenPatternRetarget):
    if spec.kind == _CURVE_KIND:
        try:
            return int(require_count(spec.count))
        except ValueError as exc:
            return Refusal(str(exc), 'Give it a count of at least 2.')
    if spec.kind == _SKETCH_KIND:
        names = author_point_names(part, spec.sketch)
        return len(names)
    value = _parse_spacing_value(spec.spacing, unit=_spacing_unit_of(spec))
    if isinstance(value, Refusal):
        return value
    if value is None or not math.isfinite(value) or value <= 0.0:
        return Refusal(FILL_SPACING, f'Give it a spacing in {_spacing_unit_of(spec)}.')
    si = _length_to_si(value, _spacing_unit_of(spec))
    if isinstance(si, Refusal):
        return si
    try:
        spacing_si = require_spacing_si(float(si))
    except ValueError as exc:
        return Refusal(str(exc), 'Pick a closed region and a positive spacing.')
    return _estimate_fill_cells(part, spec.sketch, spacing_si)


def _estimate_fill_cells(part, sketch_name: str, spacing_si: float) -> int:
    """Bounding-box grid size. Does not walk in-region points."""
    from kenforma.geometry.pattern_driven import (
        _as_sketch, _fill_loops_uv, _polygon_area,
    )

    sketch = _as_sketch(part, sketch_name)
    if sketch is None:
        return 0
    try:
        loops = _fill_loops_uv(sketch)
    except (TypeError, ValueError):
        return 0
    if not loops:
        return 0
    outer = max(loops, key=_polygon_area)
    if _polygon_area(outer) <= 0.0:
        return 0
    xs = [p[0] for p in outer]
    ys = [p[1] for p in outer]
    nx = _grid_len(min(xs), max(xs), spacing_si)
    ny = _grid_len(min(ys), max(ys), spacing_si)
    if nx > _HUGE_STATIONS or ny > _HUGE_STATIONS:
        return _HUGE_STATIONS
    try:
        product = nx * ny
    except OverflowError:
        return _HUGE_STATIONS
    if product > _HUGE_STATIONS:
        return _HUGE_STATIONS
    return int(product)


def _grid_len(lo: float, hi: float, step: float) -> int:
    if not math.isfinite(lo) or not math.isfinite(hi) or not math.isfinite(step):
        return _HUGE_STATIONS
    if step <= 0.0 or hi < lo:
        return 0
    span = hi - lo
    if step < 1e-18 and span > 0.0:
        return _HUGE_STATIONS
    ratio = span / step
    if not math.isfinite(ratio) or ratio > _HUGE_STATIONS:
        return _HUGE_STATIONS
    return int(math.floor(ratio + 1e-12)) + 1


def _check_ref(part, spec, name: str, pattern_index: int, *, role: str
               ) -> Optional[Refusal]:
    if name == spec.name:
        return Refusal(SELF_REF, 'Pick a feature that sits above this pattern.')
    index = _feature_index(part, name)
    if index is None or _lookup(part, name) is None:
        return Refusal(_unknown(spec.kind, name), f'Pick a named {role}.')
    if index > pattern_index:
        return Refusal(FUTURE_REF, 'Pick a feature that sits above this pattern.')
    if index == pattern_index:
        return Refusal(SELF_REF, 'Pick a feature that sits above this pattern.')
    if _depends_on_pattern(part, name, spec.name):
        return Refusal(CYCLE_REF, 'Pick a feature that does not use this pattern.')
    return None


def _depends_on_pattern(part, name: str, pattern_name: str) -> bool:
    """True when ``name`` already lists ``pattern_name`` as a child / param."""
    feat = _lookup(part, name)
    if feat is None:
        return False
    seen = set()
    stack = [feat]
    while stack:
        node = stack.pop()
        node_name = str(getattr(node, 'name', '') or '')
        if not node_name or node_name in seen:
            continue
        seen.add(node_name)
        if node_name == pattern_name:
            return True
        for child in getattr(node, 'children', ()) or ():
            stack.append(child)
        params = getattr(node, 'params', None) or {}
        for key in ('feature', 'operands', 'tools', 'base'):
            value = params.get(key)
            if isinstance(value, str) and value == pattern_name:
                return True
            if isinstance(value, (list, tuple)) and pattern_name in value:
                return True
    return False


def _length_to_si(magnitude: float, unit: str):
    kind = canonical_unit_kind(unit) or unit
    got = convert_magnitude(float(magnitude), kind, 'meter')
    if isinstance(got, Refusal):
        return got
    if not math.isfinite(float(got)):
        return Refusal(
            FILL_SPACING, 'Type a finite spacing in a bound length unit.')
    return float(got)


def _si_to_unit(si: float, unit: str) -> float:
    kind = canonical_unit_kind(unit) or unit
    got = convert_magnitude(float(si), 'meter', kind)
    if isinstance(got, Refusal):
        raise ValueError(str(got))
    return float(got)


def preview_stations(part, spec: DrivenPatternRetarget
                     ) -> 'tuple[StationPreview, ...] | Refusal':
    """Seed = instance 0, then relative placements. Read-only helpers.

    Bounds work before generating stations. A huge count or nested fill
    grid is a visible refusal, never a billion-item list.
    """
    try:
        return _preview_stations(part, spec)
    except Exception as exc:
        return refuse_exception(exc)


def _preview_stations(part, spec: DrivenPatternRetarget):
    refused = _validate_refs(part, spec)
    if refused is not None:
        return refused
    estimated = estimate_station_count(part, spec)
    if isinstance(estimated, Refusal):
        return estimated
    if estimated > PREVIEW_STATION_CAP:
        return Refusal(TOO_MANY_STATIONS, TOO_MANY_STATIONS_FIX)
    try:
        stations, align = _stations_for(part, spec)
    except ValueError as exc:
        return Refusal(str(exc), 'Fix the references and try again.')
    if len(stations) < 2:
        return Refusal(INSUFFICIENT_STATIONS, 'Need at least two stations.')
    placements = placements_from_stations(stations, align=align)
    rows = []
    for index, (station, place) in enumerate(zip(stations, placements)):
        rows.append(StationPreview(
            index=index,
            point_si=tuple(station.point),
            translation_si=tuple(place.translation_si),
            is_seed=(index == 0),
        ))
    return tuple(rows)


def _stations_for(part, spec: DrivenPatternRetarget):
    if spec.kind == _CURVE_KIND:
        n = require_count(spec.count)
        align = require_align(spec.align)
        return curve_stations(part, spec.curve, n), align
    if spec.kind == _SKETCH_KIND:
        _name, _names, points = collect_author_points(part, spec.sketch)
        from kenforma.geometry.pattern_driven import PatternStation
        return [PatternStation(p) for p in points], 'none'
    entered = _parse_spacing_value(spec.spacing, unit=_spacing_unit_of(spec))
    if isinstance(entered, Refusal):
        raise ValueError(entered.message)
    if entered is None:
        raise ValueError(FILL_SPACING)
    si = _length_to_si(entered, _spacing_unit_of(spec))
    if isinstance(si, Refusal):
        raise ValueError(str(si))
    spacing_si = require_spacing_si(si)
    return fill_stations(part, spec.sketch, spacing_si), 'none'


def format_preview_rows(rows, *, unit: str = 'mm') -> tuple[str, ...]:
    """Deterministic station list for the options panel."""
    lines = []
    for row in rows:
        point = _fmt_xyz(row.point_si, unit)
        if row.is_seed:
            lines.append(f'Instance 0 (seed): {point} — identity')
            continue
        delta = _fmt_xyz(row.translation_si, unit, signed=True)
        lines.append(f'Instance {row.index}: {delta} relative')
    lines.append(f'Affected: {len(rows)} instances')
    return tuple(lines)


def _fmt_xyz(values, unit: str, *, signed: bool = False) -> str:
    parts = []
    for value in values:
        mag = _si_to_unit(float(value), unit)
        text = format_magnitude(mag)
        if signed and mag > 0:
            text = f'+{text}'
        parts.append(text)
    return f'({parts[0]}, {parts[1]}, {parts[2]}) {unit}'


def rewrite_driven_pattern(
    source: str,
    spec: DrivenPatternRetarget,
    *,
    part=None,
    live=(),
) -> 'SourceEdit | Refusal':
    """Rewrite the unique existing pattern call. Kind and name stay put."""
    return safe_rewrite(
        _rewrite_driven_pattern, source, spec, part=part, live=live)


def _rewrite_driven_pattern(
    source: str,
    spec: DrivenPatternRetarget,
    *,
    part=None,
    live=(),
) -> 'SourceEdit | Refusal':
    refused = _validate_refs(part, spec) if part is not None else None
    if refused is not None:
        return refused
    if part is not None:
        estimated = estimate_station_count(part, spec)
        if isinstance(estimated, Refusal):
            return estimated
        if estimated > APPLY_STATION_CAP:
            return Refusal(TOO_MANY_STATIONS, TOO_MANY_STATIONS_FIX)

    from kenforma.ui.feature_edit import (
        _const_int, _const_str, _ident_source, _keyword,
        _find_pattern_curve_call, _find_pattern_fill_call,
        _find_pattern_sketch_call,
    )

    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return tree
    finder = {
        _CURVE_KIND: _find_pattern_curve_call,
        _SKETCH_KIND: _find_pattern_sketch_call,
        _FILL_KIND: _find_pattern_fill_call,
    }[spec.kind]
    found = finder(tree, spec.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    seed_node = _seed_node(call)
    if not _is_explicit_ref(seed_node):
        return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)
    path_node = _path_node(call, spec.kind)
    if not _is_writable_path(path_node):
        return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)

    rebound = _rebound_ref(tree, seed_node, call.lineno)
    if rebound is not None:
        return rebound
    rebound = _rebound_ref(tree, path_node, call.lineno)
    if rebound is not None:
        return rebound

    text = source
    replacements: list = []
    insert: list[str] = []
    input_unit = _spacing_unit_of(spec)
    spacing_fragment = None

    seed_ident = _ident_source(seed_node)
    if seed_ident != spec.seed:
        quoted = _quote_ref(spec.seed, part, seed_node)
        if isinstance(quoted, Refusal):
            return quoted
        replacements.append((seed_node, quoted))

    if spec.kind == _CURVE_KIND:
        path_ident = _ident_source(path_node)
        if path_ident != spec.curve:
            quoted = _quote_ref(spec.curve, part, path_node)
            if isinstance(quoted, Refusal):
                return quoted
            replacements.append((path_node, quoted))
        try:
            n = require_count(spec.count)
            align_s = require_align(spec.align)
        except ValueError as exc:
            return Refusal(str(exc), 'Fix count and align.')
        count_kw = _keyword(call, 'count')
        count_arg = None if count_kw is not None else (
            call.args[2] if len(call.args) >= 3 else None)
        count_node = count_kw.value if count_kw is not None else count_arg
        if count_node is not None and _const_int(count_node) is None:
            return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)
        if count_node is None:
            insert.append(f'count={int(n)}')
        elif _const_int(count_node) != n:
            replacements.append((count_node, str(int(n))))
        align_kw = _keyword(call, 'align')
        if align_kw is not None:
            if _const_str(align_kw.value) is None:
                return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)
            if _const_str(align_kw.value) != align_s:
                replacements.append((align_kw.value, repr(align_s)))
        elif align_s != 'none':
            insert.append(f'align={align_s!r}')
        summary = f'Edited {spec.name}: curve pattern ×{int(n)}'
    elif spec.kind == _SKETCH_KIND:
        path_ident = _ident_source(path_node)
        if path_ident != spec.sketch:
            quoted = _quote_ref(spec.sketch, part, path_node)
            if isinstance(quoted, Refusal):
                return quoted
            replacements.append((path_node, quoted))
        summary = f'Edited {spec.name}: sketch pattern'
    else:
        path_ident = _ident_source(path_node)
        if path_ident != spec.sketch:
            quoted = _quote_ref(spec.sketch, part, path_node)
            if isinstance(quoted, Refusal):
                return quoted
            replacements.append((path_node, quoted))
        entered = _parse_spacing_value(spec.spacing, unit=input_unit)
        if isinstance(entered, Refusal):
            return entered
        if entered is None or not math.isfinite(entered) or entered <= 0.0:
            return Refusal(FILL_SPACING, f'Give it a spacing in {input_unit}.')
        spacing_kw = _keyword(call, 'spacing')
        spacing_arg = None if spacing_kw is not None else (
            call.args[2] if len(call.args) >= 3 else None)
        spacing_node = spacing_kw.value if spacing_kw is not None else spacing_arg
        parsed = (
            parse_quantity_node(spacing_node, text)
            if spacing_node is not None else None
        )
        if isinstance(parsed, Refusal):
            return parsed
        if spacing_node is not None and parsed is None:
            return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)
        preview_si = _length_to_si(entered, input_unit)
        if isinstance(preview_si, Refusal):
            return preview_si
        spacing_dirty = True
        if parsed is not None:
            orig_si = _length_to_si(
                parsed['magnitude'], parsed['unit_name'])
            if isinstance(orig_si, Refusal):
                return orig_si
            if math.isclose(
                    float(orig_si), float(preview_si),
                    rel_tol=1e-12, abs_tol=1e-18):
                spacing_dirty = False
        if spacing_dirty:
            emitted = emit_quantity(
                text, entered, input_unit, old_unit=(
                    parsed['unit_name'] if parsed else None))
            if isinstance(emitted, Refusal):
                return emitted
            text, spacing_fragment = emitted
            mismatch = _spacing_matches_preview(spacing_fragment, preview_si)
            if mismatch is not None:
                return mismatch
            if text != source:
                tree = require_parses(text)
                if isinstance(tree, Refusal):
                    return tree
                found = finder(tree, spec.name, live)
                if isinstance(found, Refusal):
                    return found
                _name, call = found
                seed_node = _seed_node(call)
                path_node = _path_node(call, spec.kind)
                spacing_kw = _keyword(call, 'spacing')
                spacing_arg = None if spacing_kw is not None else (
                    call.args[2] if len(call.args) >= 3 else None)
                spacing_node = (
                    spacing_kw.value if spacing_kw is not None
                    else spacing_arg)
                replacements = _retarget_replacements_after_import(
                    spec, part, seed_node, path_node, replacements)
                if isinstance(replacements, Refusal):
                    return replacements
            if spacing_node is None:
                insert.append(f'spacing={spacing_fragment}')
            else:
                replacements.append((spacing_node, spacing_fragment))
        summary = (
            f'Edited {spec.name}: fill pattern '
            f'{entered} {_spacing_unit_of(spec)}'
        )

    if insert:
        fragment = ', ' + ', '.join(insert)
        inserted = insert_before_end(text, call, fragment)
        if isinstance(inserted, Refusal):
            return inserted
        text = inserted
    if replacements:
        replaced = apply_node_replacements(text, replacements)
        if isinstance(replaced, Refusal):
            return replaced
        text = replaced
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    parsed = require_parses(text)
    if isinstance(parsed, Refusal):
        return parsed
    intended = _verify_intended_ast(source, text, spec, call)
    if intended is not None:
        return intended
    result = rewrite_result(source, text, call_line=call.lineno, summary=summary)
    return result.as_source_edit(SourceEdit)


def _retarget_replacements_after_import(
    spec, part, seed_node, path_node, previous,
) -> list | Refusal:
    """Rebuild seed/path replacements against the post-import tree."""
    del previous
    from kenforma.ui.feature_edit import _ident_source

    out = []
    if _ident_source(seed_node) != spec.seed:
        quoted = _quote_ref(spec.seed, part, seed_node)
        if isinstance(quoted, Refusal):
            return quoted
        out.append((seed_node, quoted))
    path_name = spec.curve if spec.kind == _CURVE_KIND else spec.sketch
    if path_node is not None and _ident_source(path_node) != path_name:
        quoted = _quote_ref(path_name, part, path_node)
        if isinstance(quoted, Refusal):
            return quoted
        out.append((path_node, quoted))
    return out


def _spacing_matches_preview(fragment: str, preview_si: float):
    try:
        node = ast.parse(fragment, mode='eval').body
    except SyntaxError:
        return Refusal(EMITTED_MISMATCH, EMITTED_MISMATCH_FIX)
    parsed = parse_quantity_node(node, fragment)
    if parsed is None or isinstance(parsed, Refusal):
        return Refusal(EMITTED_MISMATCH, EMITTED_MISMATCH_FIX)
    emitted_si = _length_to_si(parsed['magnitude'], parsed['unit_name'])
    if isinstance(emitted_si, Refusal):
        return emitted_si
    if not math.isclose(
            float(emitted_si), float(preview_si),
            rel_tol=1e-12, abs_tol=1e-18):
        return Refusal(EMITTED_MISMATCH, EMITTED_MISMATCH_FIX)
    return None


def _quote_ref(name: str, part, original):
    entities = collect_named_entities(part=part)
    hits = [entity for entity in entities if entity.name == name]
    if not hits:
        return Refusal(
            UNBOUND_REFERENCE.format(name=name, kind=KIND_FEATURE),
            UNBOUND_REFERENCE_FIX.format(kind=KIND_FEATURE),
        )
    return format_reference(
        name, expected_kind=hits[0].kind, entities=entities,
        original=original)


def _rebound_ref(tree, node, lineno: int):
    from kenforma.ui.feature_edit import _ident_source

    if isinstance(node, (ast.List, ast.Tuple)):
        for elt in node.elts:
            refused = _rebound_ref(tree, elt, lineno)
            if refused is not None:
                return refused
        return None
    if not isinstance(node, ast.Name):
        return None
    if _store_count(tree, node.id, lineno) >= 2:
        return Refusal(
            REBOUND_REF.format(name=node.id), REBOUND_REF_FIX)
    ident = _ident_source(node)
    if not ident:
        return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)
    return None


def _store_count(tree, name: str, lineno: int) -> int:
    count = 0
    for node in ast.walk(tree):
        node_line = getattr(node, 'lineno', 0) or 0
        if node_line > lineno:
            continue
        if (isinstance(node, ast.Name) and node.id == name
                and isinstance(node.ctx, (ast.Store, ast.Del))):
            count += 1
        elif isinstance(node, ast.alias):
            bound = node.asname or node.name.split('.')[0]
            if bound == name:
                count += 1
        elif (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                                ast.ClassDef))
                and node.name == name):
            count += 1
        elif isinstance(node, ast.ExceptHandler) and node.name == name:
            count += 1
        elif isinstance(node, ast.MatchAs) and node.name == name:
            count += 1
        elif isinstance(node, ast.MatchStar) and node.name == name:
            count += 1
        elif isinstance(node, ast.MatchMapping) and node.rest == name:
            count += 1
    return count


def _verify_intended_ast(base: str, text: str, spec, call) -> Optional[Refusal]:
    """Parse success is not enough: the intended call args must move."""
    del call
    tree = parse_source(text)
    if isinstance(tree, Refusal):
        return tree
    from kenforma.ui.feature_edit import (
        _const_int, _const_str, _ident_source,
        _find_pattern_curve_call, _find_pattern_fill_call,
        _find_pattern_sketch_call,
    )

    finder = {
        _CURVE_KIND: _find_pattern_curve_call,
        _SKETCH_KIND: _find_pattern_sketch_call,
        _FILL_KIND: _find_pattern_fill_call,
    }[spec.kind]
    found = finder(tree, spec.name, ())
    if isinstance(found, Refusal):
        return found
    _name, new_call = found
    seed = _ident_source(_seed_node(new_call))
    if seed != spec.seed:
        return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)
    path = _ident_source(_path_node(new_call, spec.kind))
    wanted_path = spec.curve if spec.kind == _CURVE_KIND else spec.sketch
    if wanted_path and path != wanted_path:
        return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)
    if spec.kind == _CURVE_KIND:
        from kenforma.ui.feature_edit import _keyword
        count_kw = _keyword(new_call, 'count')
        count_arg = None if count_kw is not None else (
            new_call.args[2] if len(new_call.args) >= 3 else None)
        count_node = count_kw.value if count_kw is not None else count_arg
        if count_node is not None and spec.count is not None:
            if _const_int(count_node) != int(spec.count):
                return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)
        align_kw = _keyword(new_call, 'align')
        if align_kw is not None:
            if _const_str(align_kw.value) != spec.align:
                return Refusal(AMBIGUOUS_COMPUTED, STALE_SOURCE_FIX)
    # Comments and earlier strings must survive a UTF-8 splice.
    del base
    return None


def _seed_node(call):
    if call.args:
        return call.args[0]
    from kenforma.ui.feature_edit import _keyword_value
    return _keyword_value(call, 'feature')


def _path_node(call, kind: str):
    from kenforma.ui.feature_edit import _keyword_value
    if kind == _CURVE_KIND:
        node = _keyword_value(call, 'curve')
        if node is None and len(call.args) >= 2:
            node = call.args[1]
        return node
    node = _keyword_value(call, 'sketch')
    if node is None:
        node = _keyword_value(call, 'sk_points')
    if node is None and len(call.args) >= 2:
        node = call.args[1]
    return node


def _is_explicit_ref(node) -> bool:
    from kenforma.ui.feature_edit import _ident_source
    return bool(_ident_source(node))


def _is_writable_path(node) -> bool:
    if node is None:
        return False
    if _is_explicit_ref(node):
        return True
    if isinstance(node, (ast.List, ast.Tuple)):
        from kenforma.ui.feature_edit import _ident_source
        if not node.elts:
            return False
        return all(_ident_source(elt) for elt in node.elts)
    return False


def host_is_stale(host, *, base_source: str, part=None,
                  file_path=None, document_id=None) -> Optional[Refusal]:
    """Refuse Apply when the source, document, or target moved."""
    editor = getattr(host, '_editor', None)
    current = editor.text() if editor is not None and callable(getattr(editor, 'text', None)) else None
    if current is None or current != base_source:
        return Refusal(STALE_SOURCE, STALE_SOURCE_FIX)
    host_path = getattr(host, '_file_path', None)
    if file_path is not None and host_path != file_path:
        return Refusal(STALE_DOCUMENT, STALE_SOURCE_FIX)
    host_doc = getattr(host, '_warm_document_id', None)
    if document_id is not None and host_doc != document_id:
        return Refusal(STALE_DOCUMENT, STALE_SOURCE_FIX)
    live = getattr(host, '_last_part', None)
    if part is not None and live is not None and live is not part:
        live_names = {getattr(f, 'name', None) for f in _features(live)}
        part_names = {getattr(f, 'name', None) for f in _features(part)}
        if live_names != part_names:
            return Refusal(STALE_TARGET, STALE_SOURCE_FIX)
    return None


def apply_owned_driven_pattern(
    host,
    spec: DrivenPatternRetarget,
    *,
    base_source: str,
    part=None,
    live=(),
    file_path=None,
    document_id=None,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write plus rerun / dirty / status.

    A failed or not-run rebuild rolls the source, undo history, and
    dirty flag back so the pattern is not changed. ``built`` and
    ``superseded`` keep the write. This does not mutate the live Part
    as a fallback. A no-op Apply is a visible refusal with zero
    writer callbacks.
    """
    try:
        return _apply_owned_driven_pattern(
            host, spec, base_source=base_source, part=part, live=live,
            file_path=file_path, document_id=document_id)
    except Exception as exc:
        return refuse_exception(exc)


def _apply_owned_driven_pattern(
    host,
    spec: DrivenPatternRetarget,
    *,
    base_source: str,
    part=None,
    live=(),
    file_path=None,
    document_id=None,
) -> 'SourceEdit | Refusal':
    if not host_supports_driven_pattern_retarget(host):
        return Refusal(MISSING_HOST, MISSING_HOST_FIX)
    stale = host_is_stale(
        host, base_source=base_source, part=part,
        file_path=file_path, document_id=document_id)
    if stale is not None:
        return stale
    source = host._editor.text()
    result = rewrite_driven_pattern(source, spec, part=part, live=live)
    if isinstance(result, Refusal):
        return result
    if is_noop(source, result.text) or result.summary == UNCHANGED:
        return Refusal(UNCHANGED_APPLY, UNCHANGED_APPLY_FIX)
    prior_dirty = bool(getattr(host, '_dirty', False))
    ok = host._replace_feature_source(result.text, label=result.summary)
    if not ok:
        err = getattr(host, '_last_source_replace_error', None)
        return Refusal(err or WRITE_FAILED, STALE_SOURCE_FIX)
    host._dirty = True
    host._update_title()
    go_to = getattr(host._editor, 'go_to_line', None)
    if result.call_line and callable(go_to):
        go_to(result.call_line)
    host._statusbar.show_message(result.summary)
    outcome = run_after_edit(host)
    if outcome.should_roll_back:
        restored = try_roll_back_edit(
            host, source, result.text,
            prior_dirty=prior_dirty, rebuild=True)
        if not restored:
            refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
            show_kept_edit(host, refused)
            return refused
        refused = Refusal(REBUILD_ROLLED_BACK, outcome.message)
        bar = getattr(host, '_statusbar', None)
        show = getattr(bar, 'show_error', None) if bar is not None else None
        if callable(show):
            show(str(refused))
        return refused
    if result.call_line and callable(go_to):
        go_to(result.call_line)
    return result
