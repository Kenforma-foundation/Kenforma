"""Mirror selected sketch entities about a centerline. No Qt."""
from __future__ import annotations
import ast
import inspect
from kenforma.sketch import Sketch
from kenforma.sketch.transform import SketchTransformError, mirror_entities
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_click import selection_key
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, _bind_entity_name,
    _bound_call, _kw_name, _sitting_function, _sk_call, _xy_of,
    is_overlay_origin,
)
from kenforma.ui.sketch_construction import _ensure_geom_name
from kenforma.ui.sketch_draw import can_author
from kenforma.ui.sketch_emit import (
    SourceEdit, _append_to_sketch, _imported_names, _join,
    _last_import_line, _parse, _part_name, reserved_sketch_names,
)
from kenforma.ui.context_menu import TIP_SKETCH_MIRROR_EMPTY
from kenforma.ui.sketch_entity_feedback import (
    entity_is_construction, is_construction_alias,
)
from kenforma.units import meter, radian
MSG_EMPTY = TIP_SKETCH_MIRROR_EMPTY
MSG_ON_AXIS = 'Those entities already lie on the mirror axis.'
ACTION_TEXT = '&Mirror Entities'
_GONE = Refusal('The sketch disappeared while the mirror was written.')
_KINDS = (OverlayLine, OverlayPoint, OverlayCircle)
_IMPORT = 'from kenforma.sketch.transform import mirror_entities'
_STORE = {'line': '_lines', 'point': '_points', 'circle': '_circles', 'arc': '_arcs'}
_AST_GEOM = frozenset({'line', 'point', 'circle', 'arc', 'construction'})
MSG_MIRROR_GONE_ONE = 'Deleted the mirror (1 copy).'
def _method_for(entity):
    if isinstance(entity, OverlayLine):
        return 'line'
    if isinstance(entity, OverlayPoint):
        return 'point'
    if isinstance(entity, OverlayCircle):
        return 'arc' if entity.kind == 'arc' else 'circle'
    return ''
def _kernel_name(bound, call):
    return _kw_name(call, 'name') or bound
def _names_by_kind(func_node):
    found = {}
    for stmt in func_node.body:
        bound, call = _bound_call(stmt)
        method = getattr(getattr(call, 'func', None), 'attr', '')
        if method not in _STORE or not _sk_call(call, method):
            continue
        name = _kernel_name(bound, call)
        if name:
            found.setdefault(name, set()).add(method)
    return found
def mirror_targets(selection, aimed):
    """``(entities, axis)`` or a :class:`Refusal`.

    Same rule as :func:`kenforma.ui.sketch_click.mirror_ready`: one
    construction centerline plus at least one other entity. Identity is
    the kind-qualified :func:`selection_key`, never a name-only key.
    """
    seen, keys = [], set()
    for item in (*(selection or ()), aimed):
        if not isinstance(item, _KINDS):
            continue
        key = selection_key(item) or id(item)
        if key in keys:
            continue
        keys.add(key); seen.append(item)
    axes = [i for i in seen
            if isinstance(i, OverlayLine) and entity_is_construction(i)]
    if len(axes) == 1:
        rest = [i for i in seen if i is not axes[0]]
        if rest:
            return tuple(rest), axes[0]
    return Refusal(MSG_EMPTY)
def _resolve_mirror_name(source, func_node, entity, used):
    """Python binding of this overlay entity, kind-qualified.

    A point and a line may share ``name='L0'``. Walk only ``sk.<kind>``
    calls (and lineno when the overlay has one). Never
    ``get_entity(name)`` / name-only lookup.
    """
    if is_construction_alias(entity):
        return _ensure_geom_name(source, func_node, entity, used)
    method = _method_for(entity)
    want = str(getattr(entity, 'name', '') or '')
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    by_bound, by_lineno, by_kw = None, None, None
    for stmt in func_node.body:
        bound, call = _bound_call(stmt)
        if not method or not _sk_call(call, method):
            continue
        if want and bound == want:
            by_bound = (bound, call)
        if lineno and int(getattr(call, 'lineno', 0) or 0) == lineno:
            by_lineno = (bound, call)
        if want and not bound and _kw_name(call, 'name') == want:
            by_kw = (bound, call)
    bound_at = by_bound or by_lineno or by_kw
    if bound_at is None:
        if want and len(_names_by_kind(func_node).get(want, set())) > 1 and method in _STORE:
            return f'sk.{_STORE[method]}[{want!r}]', source, func_node, used
        return _bind_entity_name(source, func_node, entity, used)
    bound, call = bound_at
    kn = _kernel_name(bound, call)
    if kn and len(_names_by_kind(func_node).get(kn, set())) > 1 and method in _STORE:
        return f'sk.{_STORE[method]}[{kn!r}]', source, func_node, used
    if bound:
        return bound, source, func_node, used
    return _bind_entity_name(source, func_node, entity, used)


def _ast_bound_names(func_node):
    found = set()
    for stmt in func_node.body:
        bound, call = _bound_call(stmt)
        if bound:
            found.add(bound)
        named = _kw_name(call, 'name') if isinstance(call, ast.Call) else ''
        if named:
            found.add(named)
    return found


def constraint_write_ref(entity, func_node):
    """Kind-qualified write for an unbound kernel copy, else ``write_name``."""
    name = str(getattr(entity, 'write_name', '') or '')
    if not name:
        return ''
    if is_overlay_origin(entity):
        return 'sk.origin'
    if name.startswith('sk.') and '[' in name:
        return name
    if func_node is not None and name in _ast_bound_names(func_node):
        return name
    method = _method_for(entity)
    store = _STORE.get(method)
    kn = str(getattr(entity, 'kernel_name', '') or name)
    if store and kn:
        return f'sk.{store}[{kn!r}]'
    return name


def mirror_removed_summary(count: int) -> str:
    """Decision 5 status when Delete drops a whole ``mirror_entities`` call."""
    if count == 1:
        return MSG_MIRROR_GONE_ONE
    return f'Deleted the mirror ({count} copies).'
def commit_mirror(source, placed, entities, axis):
    """Write ``mirror_entities`` into the sitting sketch. One SourceEdit."""
    if not can_author(placed):
        return Refusal('Sit the sketch on a plane, then mirror.')
    preview = _dry_run(entities, axis)
    if isinstance(preview, Refusal):
        return preview
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal('This file has no Part to mirror in.')
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal('This plane has no sketch to mirror in.')
    text, used, names = source, reserved_sketch_names(source, target), []
    for entity in (*entities, axis):
        name, text, target, used = _resolve_mirror_name(
            text, target, entity, used)
        if isinstance(name, Refusal):
            return name
        names.append(name)
        target = _sitting_function(ast.parse(text), part, placed)
        if target is None:
            return _GONE
    if 'mirror_entities' not in _imported_names(ast.parse(text)):
        after, lines = _last_import_line(ast.parse(text)), text.splitlines()
        pad = [''] if after > 0 and after <= len(lines) and lines[after - 1].strip() else []
        text = _join(text, ([_IMPORT, ''] + lines) if after <= 0
                     else lines[:after] + pad + [_IMPORT] + lines[after:])
    target = _sitting_function(ast.parse(text), part, placed)
    if target is None:
        return _GONE
    call = f"mirror_entities(sk, [{', '.join(names[:-1])}], {names[-1]})"
    text, call_line = _append_to_sketch(text, target, [call])
    label = names[0] if len(names) == 2 else f'{len(names) - 1} entities'
    return SourceEdit(text=text, call_line=call_line,
                      summary=f'Mirror {label} about {names[-1]}.', base=source)
def _dry_run(entities, axis):
    sketch, cache, handles = Sketch(name='mirror_preview'), {}, []
    missing = Refusal('Those entities have no position this can mirror yet.')
    for entity in (*entities, axis):
        handle = _one(sketch, cache, entity, missing)
        if isinstance(handle, Refusal):
            return handle
        handles.append(handle)
    try:
        made = mirror_entities(sketch, handles[:-1], handles[-1])
    except (SketchTransformError, TypeError, ValueError) as exc:
        return Refusal(str(exc))
    return made or Refusal(MSG_ON_AXIS)
def _pt(sketch, cache, uv):
    key = (round(float(uv[0]), 12), round(float(uv[1]), 12))
    if key not in cache:
        cache[key] = sketch.point(key[0] * meter, key[1] * meter)
    return cache[key]
def _one(sketch, cache, entity, missing):
    if isinstance(entity, OverlayPoint):
        return missing if entity.uv is None else _pt(sketch, cache, entity.uv)
    if isinstance(entity, OverlayLine):
        if entity.start_uv is None or entity.end_uv is None:
            return missing
        return sketch.line(_pt(sketch, cache, entity.start_uv),
                           _pt(sketch, cache, entity.end_uv))
    if not isinstance(entity, OverlayCircle) or entity.center_uv is None or entity.radius is None:
        return missing if isinstance(entity, OverlayCircle) else Refusal(MSG_EMPTY)
    center, radius = _pt(sketch, cache, entity.center_uv), float(entity.radius) * meter
    if entity.kind != 'arc':
        return sketch.circle(center, radius)
    if entity.start_angle is None or entity.sweep_angle is None:
        return missing
    return sketch.arc(center, radius, float(entity.start_angle) * radian,
                      float(entity.sweep_angle) * radian)


def _is_mirror_call(node):
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == 'mirror_entities'
    )


def _has_mirror_call(func_node):
    return any(_is_mirror_call(node) for node in ast.walk(func_node))


def _mirror_products(source, func_node):
    """``[(lineno, [entities])]`` actually returned by each ``mirror_entities``."""
    try:
        from kenforma.units import execute_kenforma_source
        ns = execute_kenforma_source(source)
    except Exception:
        return None, []
    real = ns.get('mirror_entities')
    found = []
    if callable(real):
        def tracked(*args, **kwargs):
            made = real(*args, **kwargs)
            frame = inspect.currentframe()
            caller = frame.f_back if frame is not None else None
            lineno = int(getattr(caller, 'f_lineno', 0) or 0)
            found.append((lineno, list(made or ())))
            return made
        ns['mirror_entities'] = tracked
    call = ns.get(getattr(func_node, 'name', None))
    if not callable(call):
        return None, []
    try:
        return call(), found
    except Exception:
        return None, []


def _construction_wraps(sketch):
    found = {}
    for wrapper in (getattr(sketch, '_constructions', {}) or {}).values():
        under = getattr(wrapper, 'underlying', None)
        name = str(getattr(wrapper, 'name', '') or '')
        if under is not None and name:
            found[id(under)] = name
    return found


def _overlay_row(item, lineno, wraps):
    under = getattr(item, 'underlying', None)
    geom = under if under is not None else item
    name = str(getattr(geom, 'name', '') or '')
    if not name or name == 'origin':
        return None
    wrap = wraps.get(id(geom), '')
    if under is not None:
        wrap = wrap or str(getattr(item, 'name', '') or '')
    kind = type(geom).__name__
    if kind == 'SketchLine':
        start, end = getattr(geom, 'start', None), getattr(geom, 'end', None)
        start_uv, end_uv = _xy_of(start), _xy_of(end)
        if start_uv is None or end_uv is None:
            return None
        return OverlayLine(
            name=name,
            start_name=str(getattr(start, 'name', '') or ''),
            end_name=str(getattr(end, 'name', '') or ''),
            start_uv=start_uv, end_uv=end_uv, lineno=lineno,
            construction_name=wrap, kernel_name=name)
    if kind == 'SketchPoint':
        uv = _xy_of(geom)
        if uv is None:
            return None
        return OverlayPoint(
            name=name, uv=uv, lineno=lineno,
            construction_name=wrap, kernel_name=name)
    center = getattr(geom, 'center', None)
    center_uv = _xy_of(center)
    try:
        radius = float(getattr(geom, 'radius'))
    except (TypeError, ValueError, AttributeError):
        radius = None
    if center_uv is None or radius is None:
        return None
    start_angle = sweep_angle = None
    circ_kind = 'circle'
    if kind == 'SketchArc' or (
            hasattr(geom, 'start_angle') and hasattr(geom, 'sweep_angle')):
        try:
            start_angle = float(geom.start_angle)
            sweep_angle = float(geom.sweep_angle)
            circ_kind = 'arc'
        except (TypeError, ValueError):
            pass
    return OverlayCircle(
        name=name,
        center_name=str(getattr(center, 'name', '') or ''),
        radius=radius, center_uv=center_uv, lineno=lineno,
        construction_name=wrap, kind=circ_kind,
        start_angle=start_angle, sweep_angle=sweep_angle,
        kernel_name=name)


def _leftover_from_products(entities, products, wraps):
    have = {
        str(getattr(item, 'kernel_name', '') or '')
        for item in entities
    }
    have.discard('')
    extra = []
    for lineno, made in products:
        for item in made:
            row = _overlay_row(item, lineno, wraps)
            if row is None:
                continue
            kn = row.kernel_name
            if not kn or kn in have:
                continue
            extra.append(row)
            have.add(kn)
    return extra


def append_mirrored_overlay(source, func_node, entities):
    """First-class overlay rows for kernel copies from ``mirror_entities``."""
    found = list(entities)
    if func_node is None or not _has_mirror_call(func_node):
        return found
    sketch, products = _mirror_products(source, func_node)
    if sketch is None or not products:
        return found
    return found + _leftover_from_products(
        found, products, _construction_wraps(sketch))


def _ast_geometry_names(func):
    names = set()
    for stmt in func.body:
        bound, call = _bound_call(stmt)
        if not isinstance(call, ast.Call):
            continue
        method = getattr(getattr(call, 'func', None), 'attr', '')
        if method not in _AST_GEOM:
            continue
        if bound:
            names.add(bound)
        named = _kw_name(call, 'name')
        if named:
            names.add(named)
    return names


def _product_names_by_lineno(source, func_node):
    _sketch, products = _mirror_products(source, func_node)
    owned = {}
    for lineno, made in products:
        names = owned.setdefault(lineno, set())
        for item in made:
            under = getattr(item, 'underlying', None)
            geom = under if under is not None else item
            name = str(getattr(geom, 'name', '') or '')
            if name:
                names.add(name)
            wrap = str(getattr(item, 'name', '') or '')
            if wrap:
                names.add(wrap)
    return owned


def mirror_copy_count(source, func_node, entity):
    kn = str(getattr(entity, 'kernel_name', '') or getattr(entity, 'name', '') or '')
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    owned = _product_names_by_lineno(source, func_node)
    if lineno and kn in owned.get(lineno, ()):
        return len(owned[lineno])
    for names in owned.values():
        if kn in names:
            return len(names)
    return 1


def _covers_lineno(stmt, lineno):
    start = int(getattr(stmt, 'lineno', 0) or 0)
    end = int(getattr(stmt, 'end_lineno', 0) or start)
    return start <= lineno <= end


def is_mirror_stmt(stmt):
    return _is_mirror_call(_bound_call(stmt)[1])


def mirror_delete_statements(func, entity, source=''):
    """The ``mirror_entities`` statement that minted this leftover copy."""
    kn = str(getattr(entity, 'kernel_name', '') or getattr(entity, 'name', '') or '')
    if not kn or kn in _ast_geometry_names(func):
        return []
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    if source:
        owned = _product_names_by_lineno(source, func)
        if lineno:
            if kn not in owned.get(lineno, ()):
                return []
        else:
            all_names = set()
            for names in owned.values():
                all_names |= names
            if kn not in all_names:
                return []
    calls = []
    for stmt in func.body:
        _bound, call = _bound_call(stmt)
        if _is_mirror_call(call):
            calls.append(stmt)
    if lineno:
        matched = [stmt for stmt in calls if _covers_lineno(stmt, lineno)]
        if matched:
            return matched
    return calls if len(calls) == 1 else []
