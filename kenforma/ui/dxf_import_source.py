"""Write DXF geometry into a sitting sketch as one ``replace_spans`` edit."""
from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from pathlib import Path

from kenforma.sketch.dxf_import import (
    DxfImportError, DxfUnitsRequired, sketch_from_dxf,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    _next_names, _next_point_names, reserved_sketch_names,
)

DXF_IMPORT_ENTITY_LIMIT = 400
NEEDS_SKETCH = 'Import DXF needs a sketch.'
IMPORT_LABEL = 'Import DXF'
TARGET_NEW_XY = 'New sketch on XY'
TARGET_NEW_XZ = 'New sketch on XZ'
TARGET_NEW_YZ = 'New sketch on YZ'
TARGET_NEW_FACE = 'New sketch on face…'
NEW_SKETCH_TARGETS = (
    TARGET_NEW_XY, TARGET_NEW_XZ, TARGET_NEW_YZ, TARGET_NEW_FACE)
POS_ORIGIN = 'DXF origin'
POS_CENTRE = 'Centre'
POS_PICK = 'Pick point'
POSITION_CHOICES = (POS_ORIGIN, POS_CENTRE, POS_PICK)
USED_BY_FEATURE = (
    "Sketch '{name}' is used by a feature. Importing adds geometry "
    'to that profile.')
NEED_A_FACE = 'Select a face first — New sketch on face… needs one.'
MISSING_FILE = 'DXF file {name} could not be found.'
MALFORMED_FILE = 'DXF file {name} is malformed.'
_M_PER_UNIT = {'um': 1e-6, 'm': 1.0, 'meter': 1.0, 'cm': 0.01, 'mm': 0.001, 'inch': 0.0254, 'in': 0.0254}
_RAD_PER_UNIT = {
    'degree': math.pi / 180.0, 'deg': math.pi / 180.0,
    'radian': 1.0, 'rad': 1.0,
}
_MERGE_M = 1e-9
_INSUNITS_NAME = {1: 'inch', 2: 'foot', 4: 'mm', 5: 'cm', 6: 'm'}
KNOWN_INSUNITS = frozenset(_INSUNITS_NAME)


class DxfLayerMissing(ValueError):
    def __init__(self, name: str):
        super().__init__(f'DXF layer {name!r} is not in the file.')
        self.layer = name


@dataclass(frozen=True)
class ImportWrite:
    edits: tuple
    summary: str
    text: str
    label: str = IMPORT_LABEL


def limit_sentence(count: int) -> str:
    return (
        f'This DXF would add {count} sketch entities. '
        f'The limit is {DXF_IMPORT_ENTITY_LIMIT}.')


def format_skip_summary(skipped) -> str:
    mapping = getattr(skipped, 'items', None)
    rows = mapping() if callable(mapping) else dict(skipped or {}).items()
    items = []
    for key, count in sorted(rows, key=lambda item: (item[0][0], item[0][1])):
        if count:
            items.append(f'{key[0]} {key[1]} {count}'.replace('  ', ' ').rstrip())
    return 'Skipped: ' + ', '.join(items) if items else ''


def format_unit_summary(insunits, units: str) -> str:
    shown = 'missing' if insunits is None else str(insunits)
    return f'$INSUNITS {shown}; using {units}'


def dxf_file_info(path) -> tuple[int | None, list[str]]:
    import ezdxf
    from ezdxf import DXFError, DXFKeyError
    from kenforma.sketch.dxf_import import DxfImportError
    try:
        doc = ezdxf.readfile(str(path))
    except OSError as exc:
        raise DxfImportError(
            f'DXF file {path!s} could not be read.',
            code='unreadable',
        ) from exc
    except (DXFError, StopIteration) as exc:
        raise DxfImportError(
            f'DXF file {path!s} is malformed.',
            code='malformed',
        ) from exc
    try:
        raw = doc.header['$INSUNITS']
        code = None if raw is None else int(raw)
    except (DXFKeyError, TypeError, ValueError):
        code = None
    names = []
    for layer in doc.layers:
        name = layer.dxf.name
        if isinstance(name, str) and name not in names:
            names.append(name)
    return code, names


def dxf_import_ready(part, sketch_func_name) -> str | Refusal:
    if part is None:
        return Refusal(NEEDS_SKETCH)
    return sketch_func_name or ''


def sole_sketch_func(source: str) -> str:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ''
    names = [
        n.name for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(_is_sketch_decorator(d) for d in n.decorator_list)]
    return names[0] if len(names) == 1 else ''


def sketch_func_names(source: str) -> tuple[str, ...]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return ()
    return tuple(
        n.name for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(_is_sketch_decorator(d) for d in n.decorator_list))


def _binding_names(value) -> set[str]:
    names = set()
    if value is None or isinstance(value, bool):
        return names
    if isinstance(value, str) and value:
        names.add(value)
    other = getattr(value, '__name__', None)
    if isinstance(other, str) and other:
        names.add(other)
    name = getattr(value, 'name', None)
    if isinstance(name, str) and name:
        names.add(name)
    return names


def sketch_aliases(part, sketch_func_name: str) -> set[str]:
    """Function name plus the live sketch feature ``name=``."""
    aliases = {str(sketch_func_name)} if sketch_func_name else set()
    for feature in getattr(part, 'features', ()) or ():
        if getattr(feature, 'kind', '') != 'sketch':
            continue
        params = getattr(feature, 'params', None) or {}
        func = str(params.get('function') or '')
        name = str(getattr(feature, 'name', '') or '')
        if sketch_func_name in (func, name):
            if func:
                aliases.add(func)
            if name:
                aliases.add(name)
    return aliases


def sketch_used_by_feature(part, sketch_func_name: str) -> bool:
    if part is None or not sketch_func_name:
        return False
    aliases = sketch_aliases(part, sketch_func_name)
    keys = (
        'sketch', 'sketch_start', 'sketch_end', 'spine', 'path',
        'profile', 'guide',
    )
    for feature in getattr(part, 'features', ()) or ():
        if getattr(feature, 'kind', '') == 'sketch':
            continue
        params = getattr(feature, 'params', None) or {}
        for key in keys:
            if aliases & _binding_names(params.get(key)):
                return True
        for key in ('sketches', 'guides'):
            refs = params.get(key) or ()
            if not isinstance(refs, (list, tuple)):
                continue
            for value in refs:
                if aliases & _binding_names(value):
                    return True
    return False


def used_by_feature_sentence(name: str) -> str:
    return USED_BY_FEATURE.format(name=name)


def missing_file_sentence(path) -> str:
    return MISSING_FILE.format(name=Path(path).name)


def malformed_file_sentence(path) -> str:
    return MALFORMED_FILE.format(name=Path(path).name)


def dxf_populated_layers(path) -> list[tuple[str, int]]:
    import ezdxf
    from ezdxf import DXFError
    from kenforma.sketch.dxf_import import DxfImportError
    try:
        doc = ezdxf.readfile(str(path))
    except OSError as exc:
        raise DxfImportError(
            f'DXF file {path!s} could not be read.',
            code='unreadable',
        ) from exc
    except (DXFError, StopIteration) as exc:
        raise DxfImportError(
            f'DXF file {path!s} is malformed.',
            code='malformed',
        ) from exc
    counts: dict[str, int] = {}
    for entity in doc.modelspace():
        name = getattr(getattr(entity, 'dxf', None), 'layer', None)
        if not isinstance(name, str) or not name:
            continue
        counts[name] = counts.get(name, 0) + 1
    return [(name, counts[name]) for name in sorted(counts, key=str.casefold)]


def pick_in_metres(x, y, unit: str) -> tuple[float, float]:
    scale = _M_PER_UNIT.get(unit, 0.001)
    return (float(x) * scale, float(y) * scale)


def import_origin(sketches, position: str, pick=None) -> tuple[float, float]:
    if position == POS_PICK:
        if pick is None or len(pick) != 2:
            return (0.0, 0.0)
        return (-float(pick[0]), -float(pick[1]))
    if position != POS_CENTRE:
        return (0.0, 0.0)
    xs, ys = [], []
    for ent in _ents(sketches):
        for point in _entity_points(ent):
            xs.append(point[0])
            ys.append(point[1])
    if not xs:
        return (0.0, 0.0)
    return ((min(xs) + max(xs)) / 2.0, (min(ys) + max(ys)) / 2.0)


def dxf_import_edits(
        source: str, sketch_func_name: str, path, *, units, layer,
        origin=(0.0, 0.0), position: str = POS_ORIGIN, pick=None,
) -> ImportWrite | Refusal:
    if not sketch_func_name:
        return Refusal(NEEDS_SKETCH)
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of this file.',
            'Fix the error and run again (F5).')
    func = _sketch_function(tree, sketch_func_name)
    if func is None:
        return Refusal(NEEDS_SKETCH)
    try:
        sketches, report = _load_sketches(path, layer=layer, units=units)
    except DxfLayerMissing as exc:
        return Refusal(str(exc), error_code='layer_missing')
    except DxfUnitsRequired as exc:
        return Refusal(str(exc), error_code='units_required')
    except DxfImportError as exc:
        return Refusal(str(exc), error_code=getattr(exc, 'code', '') or '')
    n = _entity_count(sketches)
    if n > DXF_IMPORT_ENTITY_LIMIT:
        return Refusal(limit_sentence(n), error_code='limit')
    if origin == (0.0, 0.0) and (position != POS_ORIGIN or pick is not None):
        origin = import_origin(sketches, position, pick=pick)
    length_unit, angle_unit, updated = _units_source(source, tree, sketches)
    calls = _emit_calls(
        sketches, reserved_sketch_names(source, func),
        length_unit, angle_unit, origin=origin)
    insert, _ = _insert_before_return(
        source, func, [line for _k, line in calls])
    if not insert:
        return Refusal(NEEDS_SKETCH)
    span = _diff_span(source, updated)
    edits = ((span,) if span else ()) + insert
    return ImportWrite(
        edits=edits, summary=_write_summary(path, report),
        text=_apply(source, edits))


def apply_dxf_import(
        buffer, source: str, sketch_func_name: str, path, *,
        units, layer, auto_on: bool = False, run_now=None,
        source_undo=None, label: str = IMPORT_LABEL,
        origin=(0.0, 0.0), position: str = POS_ORIGIN, pick=None,
) -> ImportWrite | Refusal:
    got = dxf_import_edits(
        source, sketch_func_name, path, units=units, layer=layer,
        origin=origin, position=position, pick=pick)
    if isinstance(got, Refusal):
        return got
    writer = getattr(buffer, 'replace_spans', None)
    if writer is None:
        return Refusal(NEEDS_SKETCH)
    from kenforma.ui.source_undo import apply_replace_spans
    message = apply_replace_spans(
        writer, list(got.edits), label=label, source_undo=source_undo)
    if message:
        return Refusal(str(message))
    if not auto_on and callable(run_now):
        run_now()
    return got


def _load_sketches(path, *, layer, units):
    names = None if layer is None else (
        [layer] if isinstance(layer, str) else [str(x) for x in layer])
    if names is not None and not names:
        raise DxfImportError(
            'DXF import produced no sketch geometry.', code='empty')
    if not names:
        sketch, report = sketch_from_dxf(path, units=units)
        return (sketch,), report
    file_layers = {n.casefold(): n for n in dxf_file_info(path)[1]}
    for name in names:
        if name.casefold() not in file_layers:
            raise DxfLayerMissing(name)
    sketches, reports = [], []
    for name in names:
        try:
            sketch, report = sketch_from_dxf(path, layer=name, units=units)
        except DxfImportError as exc:
            if exc.code == 'empty' and len(names) > 1:
                continue
            raise
        sketches.append(sketch)
        reports.append(report)
    if not sketches:
        raise DxfImportError(
            'DXF import produced no sketch geometry.', code='empty')
    from types import MappingProxyType
    first, skipped = reports[0], {}
    for report in reports:
        for key, count in dict(report.skipped).items():
            skipped[key] = skipped.get(key, 0) + count
    return tuple(sketches), type(first)(
        imported=first.imported, skipped=MappingProxyType(skipped),
        unit_scale=first.unit_scale, insunits=first.insunits,
        units=first.units, widths_dropped=first.widths_dropped,
        flattened_z=first.flattened_z)


def _write_summary(path, report) -> str:
    bits = [Path(path).name, format_unit_summary(report.insunits, report.units)]
    skipped = format_skip_summary(report.skipped)
    return ' — '.join(bits + ([skipped] if skipped else []))


def _sketch_function(tree, name: str):
    found = None
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not any(_is_sketch_decorator(d) for d in node.decorator_list):
            continue
        if node.name == name:
            return node
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            for kw in dec.keywords:
                if (kw.arg == 'name' and isinstance(kw.value, ast.Constant)
                        and kw.value.value == name):
                    found = node
    return found


def _is_sketch_decorator(node) -> bool:
    return (isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == 'sketch')


def _entity_kinds():
    from kenforma.sketch import SketchArc, SketchCircle, SketchLine
    from kenforma.sketch._entities_curve import SketchEllipse, SketchPolyline
    return SketchLine, SketchCircle, SketchEllipse, SketchArc, SketchPolyline


def _ents(sketches):
    for sketch in sketches:
        yield from getattr(sketch, 'entities', ()) or ()


def _entity_count(sketches) -> int:
    kinds = _entity_kinds()
    return sum(isinstance(e, kinds) for e in _ents(sketches))


def _units_source(source, tree, sketches):
    from kenforma.ui.sketch_emit import (
        _ensure_angle_unit, _ensure_length_unit, _imported_names)
    length, text, tree = _ensure_length_unit(source, tree)
    angle, text, tree = _ensure_angle_unit(text, tree)
    if (any(isinstance(e, _entity_kinds()[2]) for e in _ents(sketches))
            and not ({'degree', 'deg'} & _imported_names(tree))):
        text = _bind_degree_name(text, tree)
    return length, angle, text


def _bind_degree_name(text: str, tree) -> str:
    """Add ``degree`` without breaking a parenthesised or commented import."""
    from kenforma.ui.sketch_emit import (
        _join, _last_import_line, _units_import_line_takes_name)
    for node in tree.body:
        if not (isinstance(node, ast.ImportFrom)
                and node.module == 'kenforma.units'
                and (node.level or 0) == 0):
            continue
        lines = text.splitlines()
        line = lines[node.lineno - 1]
        if not _units_import_line_takes_name(node, line):
            continue
        lines[node.lineno - 1] = line.rstrip() + ', degree'
        return _join(text, lines)
    after = _last_import_line(tree)
    lines = text.splitlines()
    block = 'from kenforma.units import degree'
    if after <= 0:
        new = [block, ''] + lines
    else:
        insert = [block]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    return _join(text, new)


def _diff_span(old: str, new: str):
    if old == new:
        return None
    i, n, m = 0, len(old), len(new)
    while i < n and i < m and old[i] == new[i]:
        i += 1
    j = 0
    while j < n - i and j < m - i and old[n - 1 - j] == new[m - 1 - j]:
        j += 1
    return (i, n - j, old[i:n - j], new[i:m - j])


def _apply(source: str, edits) -> str:
    text = source
    for start, end, _e, repl in sorted(edits, key=lambda e: e[0], reverse=True):
        text = text[:start] + repl + text[end:]
    return text


def _entity_points(ent):
    Line, Circle, Ellipse, Arc, Poly = _entity_kinds()
    if isinstance(ent, Line):
        return (
            (ent.start.x, ent.start.y),
            (ent.end.x, ent.end.y),
        )
    if isinstance(ent, Circle):
        cx, cy, r = ent.center.x, ent.center.y, float(ent.radius)
        return ((cx - r, cy - r), (cx + r, cy + r))
    if isinstance(ent, Ellipse):
        cx, cy = ent.center.x, ent.center.y
        rx = float(getattr(ent, 'radius', 0.0) or 0.0)
        ry = float(getattr(ent, 'minor_axis', rx) or rx)
        return ((cx - rx, cy - ry), (cx + rx, cy + ry))
    if isinstance(ent, Arc):
        return _arc_extent_points(ent)
    if isinstance(ent, Poly):
        return tuple(getattr(ent, 'points_si', None) or ())
    return ()


def _arc_extent_points(ent):
    cx, cy = ent.center.x, ent.center.y
    r = float(ent.radius)
    start = float(getattr(ent, 'start_angle', 0.0) or 0.0)
    sweep = float(getattr(ent, 'sweep_angle', math.tau) or math.tau)
    pts = []
    for t in (0.0, 0.5, 1.0):
        ang = start + sweep * t
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    lo, hi = (start, start + sweep) if sweep >= 0 else (start + sweep, start)
    step = math.pi / 2.0
    k = math.ceil(lo / step - 1e-12)
    while k * step <= hi + 1e-12:
        ang = k * step
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        k += 1
    return tuple(pts)


def _emit_calls(sketches, used: set[str], length_unit: str, angle_unit: str,
                origin=(0.0, 0.0)):
    Line, Circle, Ellipse, Arc, Poly = _entity_kinds()
    points, by_xy = {}, []
    ox, oy = origin

    def _xy(point):
        return (point.x - ox, point.y - oy)

    def remember(point) -> None:
        if point is None or id(point) in points:
            return
        x, y = _xy(point)
        for px, py, other in by_xy:
            if _near(x, y, px, py):
                points[id(point)] = other
                return
        points[id(point)] = point
        by_xy.append((x, y, point))

    entities = []
    for ent in _ents(sketches):
        if isinstance(ent, Line):
            remember(ent.start)
            remember(ent.end)
        elif isinstance(ent, (Circle, Ellipse, Arc)):
            remember(ent.center)
        elif not isinstance(ent, Poly):
            continue
        entities.append(ent)

    named, calls, seen = {}, [], set()
    for point in points.values():
        if id(point) in seen:
            continue
        seen.add(id(point))
        x, y = _xy(point)
        if getattr(point, 'name', '') == 'origin' or _near(x, y, 0.0, 0.0):
            named[id(point)] = 'sk.origin'
            continue
        name = _next_point_names(used, 1)[0]
        named[id(point)] = name
        calls.append((
            'point',
            f'{name} = sk.point({_qty(x, length_unit)}, '
            f'{_qty(y, length_unit)})'))

    def ref(point):
        return named[id(points[id(point)])]

    def add(kind, prefix, body):
        name = _next_names(used, prefix, 1)[0]
        calls.append((kind, f'{name} = {body})'))

    for ent in entities:
        if isinstance(ent, Line):
            add('line', 'L', f'sk.line({ref(ent.start)}, {ref(ent.end)}')
        elif isinstance(ent, Circle):
            add('circle', 'C',
                f'sk.circle({ref(ent.center)}, {_qty(ent.radius, length_unit)}')
        elif isinstance(ent, Arc):
            add('arc', 'AR',
                f'sk.arc({ref(ent.center)}, {_qty(ent.radius, length_unit)}, '
                f'{_ang(ent.start_angle, angle_unit)}, '
                f'{_ang(ent.sweep_angle, angle_unit)}')
        elif isinstance(ent, Ellipse):
            add('ellipse', 'E',
                f'sk.ellipse({ref(ent.center)}, '
                f'{_qty(ent.semi_major, length_unit)}, '
                f'{_qty(ent.semi_minor, length_unit)}, '
                f'{_ang(ent.angle_rad, "degree")}')
        elif isinstance(ent, Poly):
            pts = getattr(ent, 'points_si', None) or ()
            inner = ', '.join(
                f'({_qty(x - ox, length_unit)}, {_qty(y - oy, length_unit)})'
                for x, y in pts)
            add('polyline', 'PL', f'sk.polyline([{inner}]')
    return calls


def _qty(metres: float, unit: str) -> str:
    value = float(metres) / _M_PER_UNIT.get(unit, 0.001)
    # 25e-6 m / 1e-6 is 25.000000000000004: drop a few-ulp scale drift
    # so a 25 um entity writes 25.0 * um, not a 17-digit literal.
    tidy = float(f'{value:.15g}')
    if math.isfinite(value) and abs(tidy - value) <= 4 * math.ulp(value):
        value = tidy
    return f'{repr(value)} * {unit}'


def _ang(radians: float, unit: str) -> str:
    return f'{repr(radians / _RAD_PER_UNIT.get(unit, math.pi / 180.0))} * {unit}'


def _near(x1, y1, x2, y2) -> bool:
    return (x1 - x2) ** 2 + (y1 - y2) ** 2 <= _MERGE_M * _MERGE_M


def _insert_before_return(source: str, func_node, block: list[str]):
    if not func_node.body or not block:
        return (), source
    lines = source.splitlines()
    first = lines[func_node.body[0].lineno - 1]
    indent = first[:len(first) - len(first.lstrip())]
    last = func_node.body[-1]
    at_line = last.lineno if isinstance(last, ast.Return) else (
        last.end_lineno or last.lineno) + 1
    start = sum(len(line) for line in source.splitlines(keepends=True)[
        :max(at_line, 1) - 1])
    inserted = ''.join(indent + line + '\n' for line in block)
    return ((start, start, '', inserted),), source[:start] + inserted + source[start:]
