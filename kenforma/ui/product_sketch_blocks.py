"""
kenforma.ui.product_sketch_blocks
=================================
Ctrl+K Make Block… / Insert Block… — typed forms over the shipped
``Sketch.block`` / ``Sketch.insert_block`` API (#3636, no API change).

Two commands share one backend (as Linear / Polar Sketch Pattern do).
Make Block… names the sketch selection as a block definition; a lone
point picked beside other entities is the insertion point. Insert
Block… places one rigid copy of a block in this sketch at a typed
X / Y and angle; a picked block member seeds the block and a lone
picked point seeds X / Y. OK writes one ``sk.block(...)`` or
``sk.insert_block(...)`` line through the window's one-undo-step
sketch write, after the edited file passes a build-only run.

Qt-free: discovery and ``bind_*`` import no dialog and build no widget.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass

from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    normalize_numeric_text,
    other_unit_hint,
    unit_suffix_hint,
)
from kenforma.ui._source_rewrite import python_magnitude_literal, quantity_text
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_sketch_pattern import (
    _entity_polyline,
    _kind_word,
    _one,
    copy_write_name,
    copies_for,
    length_unit,
    overlay_pool,
    si_per_unit,
    spacing_in_unit,
    unit_label,
)
from kenforma.ui.sketch_constraint import (
    OverlayCircle,
    OverlayLine,
    OverlayPoint,
    _sitting_function,
    is_overlay_origin,
)
from kenforma.ui.sketch_draw import can_author
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _append_to_sketch,
    _ensure_angle_unit,
    _ensure_length_unit,
    _parse,
    _part_name,
)


MAKE = 'make'
INSERT = 'insert'
KEY_MAKE = 'sketch_make_block'
KEY_INSERT = 'sketch_insert_block'
TITLE_MAKE = 'Make Block…'
TITLE_INSERT = 'Insert Block…'
MAKE_KEYWORDS = (
    'make block',
    'create block',
    'sketch block',
    'block definition',
)
INSERT_KEYWORDS = (
    'insert block',
    'place block',
    'block instance',
)
OBJECT_NAME_MAKE = 'KenformaMakeBlockDialog'
OBJECT_NAME_INSERT = 'KenformaInsertBlockDialog'
OK_TOOLTIP_MAKE = 'Name the selected entities as a block.'
OK_TOOLTIP_INSERT = 'Place one copy of the block in this sketch.'

ORIGIN = 'sk.origin'
DEFAULT_NAME = 'Block'

NO_SKETCH = 'Open a sketch first.'
ASSEMBLY_REFUSAL = 'Make Block and Insert Block work in a part sketch.'
NO_BLOCKS = (
    'This sketch has no blocks yet. Select sketch entities and run '
    'Make Block first.')
NOTHING_SELECTED = 'Select the sketch entities for the block first.'
NEED_NAME = 'Enter a name for the block.'
NAME_TAKEN = (
    "This sketch already has a block named '{name}'. Choose another name.")
UNSUPPORTED = 'Only points, lines, circles and arcs can go in a block.'
COINCIDENT = (
    'All the picked points are in one place. A block needs two separate '
    'points, or a single point.')
GONE = (
    'That block is no longer in this sketch. Cancel, then run Insert '
    'Block again.')
NEED_AT = (
    'Enter X and Y for where the block goes, or pick a point before '
    'opening Insert Block.')
NEED_X = 'Enter X for where the block goes.'
NEED_Y = 'Enter Y for where the block goes.'
NEED_ANGLE = 'Enter an angle in degrees, or 0.'
STALE = (
    'The file changed while {title} was open. Cancel, then run it again.')
NOT_CHANGED = 'The sketch was not changed.'
NOT_BUILT = (
    'The sketch would not build with this {what}, so nothing was written.')
UNNAMEABLE_ONE = (
    "One picked {kind} can't be named automatically. Cancel, give it a "
    'name in the file, then run Make Block again.')
UNNAMEABLE_MANY = (
    "{n} picked entities can't be named automatically. Cancel, give them "
    'names in the file, then run Make Block again.')
ORIGIN_LABEL = 'Origin'
MAKE_READBACK = (
    "Block '{name}' will hold {listed}, with its insertion point at "
    '{where}. OK adds it to the sketch (one undo step).')
INSERT_READBACK = (
    "Places one copy of '{name}' with its insertion point at "
    '({x}, {y}) {unit}{turn}. OK adds it to the sketch (one undo step).')

_KINDS = (OverlayLine, OverlayPoint, OverlayCircle)
_CIRCLE_KINDS = ('circle', 'arc')


@dataclass(frozen=True)
class BlockInfo:
    """One ``sk.block(...)`` call in the sitting sketch, as the file says."""

    name: str
    members: tuple
    lineno: int


# ── gates ────────────────────────────────────────────────────────────────

def _placed(window):
    return getattr(getattr(window, '_viewport', None), 'sketch_plane', None)


def sketch_disabled_reason(window) -> str:
    if window is None or window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    if _placed(window) is None:
        return NO_SKETCH
    return ''


def make_command_enabled(window) -> bool:
    return sketch_disabled_reason(window) == ''


def insert_disabled_reason(window) -> str:
    reason = sketch_disabled_reason(window)
    if reason:
        return reason
    if not sketch_blocks(current_source(window), _placed(window)):
        return NO_BLOCKS
    return ''


def insert_command_enabled(window) -> bool:
    return insert_disabled_reason(window) == ''


# ── reading the file ─────────────────────────────────────────────────────

def _target(source, placed):
    tree = _parse(source or '')
    if isinstance(tree, Refusal):
        return None, None, None
    part = _part_name(tree)
    if part is None:
        return tree, None, None
    return tree, part, _sitting_function(tree, part, placed)


def _is_sk_method(node, method: str) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == 'sk'
        and node.func.attr == method)


def _block_call_name(node):
    for kw in node.keywords:
        if kw.arg == 'name':
            value = kw.value
            break
    else:
        value = node.args[1] if len(node.args) >= 2 else None
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        return value.value
    return None


def _block_call_members(node) -> tuple:
    value = node.args[0] if node.args else None
    if value is None:
        for kw in node.keywords:
            if kw.arg == 'entities':
                value = kw.value
    if not isinstance(value, (ast.List, ast.Tuple)):
        return ()
    names = []
    for item in value.elts:
        if isinstance(item, ast.Name):
            names.append(item.id)
        elif (isinstance(item, ast.Attribute)
              and isinstance(item.value, ast.Name)
              and item.value.id == 'sk' and item.attr == 'origin'):
            names.append(ORIGIN)
    return tuple(names)


def blocks_in_function(func_node) -> tuple:
    """Every literal-named ``sk.block`` call in ``func_node``, file order."""
    if func_node is None:
        return ()
    found = []
    for node in ast.walk(func_node):
        if not _is_sk_method(node, 'block'):
            continue
        name = _block_call_name(node)
        if not name:
            continue
        found.append(BlockInfo(
            name=name, members=_block_call_members(node),
            lineno=int(getattr(node, 'lineno', 0) or 0)))
    found.sort(key=lambda info: info.lineno)
    return tuple(found)


def sketch_blocks(source, placed) -> tuple:
    if placed is None:
        return ()
    _tree, _part, target = _target(source, placed)
    return blocks_in_function(target)


def block_names(source, placed) -> tuple:
    return tuple(info.name for info in sketch_blocks(source, placed))


def default_block_name(taken) -> str:
    taken = set(taken or ())
    n = 1
    while f'{DEFAULT_NAME}{n}' in taken:
        n += 1
    return f'{DEFAULT_NAME}{n}'


# ── selection ────────────────────────────────────────────────────────────

def picked_entities(window) -> tuple:
    """Every overlay pick, in pick order (kinds are refused later)."""
    viewport = getattr(window, '_viewport', None)
    return tuple(getattr(viewport, 'selected_overlay_lines', ()) or ())


def _points(entities) -> tuple:
    return tuple(
        item for item in entities
        if isinstance(item, OverlayPoint) and not is_overlay_origin(item))


def seed_insertion(picked) -> object:
    """A lone point beside other picks is the insertion point."""
    picked = tuple(picked or ())
    points = _points(picked)
    if len(points) == 1 and any(item is not points[0] for item in picked):
        return points[0]
    return ORIGIN


def block_entities(picked, insertion) -> tuple:
    if insertion == ORIGIN or is_overlay_origin(insertion):
        return tuple(picked or ())
    return copies_for(picked, insertion)


def unsupported_picks(entities) -> tuple:
    bad = []
    for item in entities or ():
        if not isinstance(item, _KINDS):
            bad.append(item)
        elif (isinstance(item, OverlayCircle)
              and str(getattr(item, 'kind', '') or 'circle')
              not in _CIRCLE_KINDS):
            bad.append(item)
    return tuple(bad)


def seed_block(picked, blocks, pool=()) -> str:
    """The block holding the most picks; ties go to the later block."""
    blocks = tuple(blocks or ())
    if not blocks:
        return ''
    names = {copy_write_name(item, pool) for item in picked or ()}
    names.discard('')
    best, best_hits = blocks[-1].name, 0
    for info in blocks:
        hits = len(names.intersection(info.members))
        if hits and hits >= best_hits:
            best, best_hits = info.name, hits
    return best


def seed_at(picked, block, pool=()):
    """``(u, v)`` metres of a lone picked point that is not a member."""
    members = set(getattr(block, 'members', ()) or ())
    points = [
        item for item in _points(picked)
        if copy_write_name(item, pool) not in members
        and getattr(item, 'uv', None) is not None]
    if len(points) != 1:
        return None
    u, v = points[0].uv
    return float(u), float(v)


def point_label(point, unit: str) -> str:
    if point == ORIGIN or is_overlay_origin(point):
        return ORIGIN_LABEL
    name = str(getattr(point, 'name', '') or '')
    uv = getattr(point, 'uv', None)
    if uv is None:
        return name
    x = number_text(spacing_in_unit(float(uv[0]), unit) if uv[0] else 0.0)
    y = number_text(spacing_in_unit(float(uv[1]), unit) if uv[1] else 0.0)
    return f'{name} ({x}, {y} {unit_label(unit)})'


def number_text(value) -> str:
    value = float(value)
    if value == 0.0:
        return '0'
    return f'{value:g}'


def _in_unit(si, unit):
    return spacing_in_unit(float(si), unit) if float(si) else 0.0


# ── parsing ──────────────────────────────────────────────────────────────

def parse_name(text, taken=()) -> tuple:
    name = ('' if text is None else str(text)).strip()
    if not name:
        return None, NEED_NAME
    if name in set(taken or ()):
        return None, NAME_TAKEN.format(name=name)
    return name, ''


def parse_coordinate(text, unit: str, need: str) -> tuple:
    hint = decimal_comma_hint('' if text is None else str(text))
    if hint is not None:
        return None, hint
    raw = normalize_numeric_text(text).strip()
    if not raw:
        return None, need
    try:
        value = float(raw)
    except (TypeError, ValueError):
        axis = 'X' if need == NEED_X else 'Y'
        suffix = unit_suffix_hint(text, unit_label(unit), same_unit_only=True)
        if suffix is None:
            suffix = other_unit_hint(text, axis, unit_label(unit))
        return None, suffix if suffix is not None else need
    if not math.isfinite(value):
        return None, need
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
        suffix = unit_suffix_hint(text, '°', same_unit_only=True)
        if suffix is None:
            suffix = other_unit_hint(text, 'Angle', '°')
        return None, suffix if suffix is not None else NEED_ANGLE
    if not math.isfinite(value):
        return None, NEED_ANGLE
    return value, ''


# ── kernel dry run (throwaway sketch, nothing recorded) ─────────────────

_PLAIN_BY_MESSAGE = None


def _plain_by_message() -> dict:
    global _PLAIN_BY_MESSAGE
    if _PLAIN_BY_MESSAGE is None:
        from kenforma.sketch import _blocks as kb
        _PLAIN_BY_MESSAGE = {
            kb.MSG_EMPTY: NOTHING_SELECTED,
            kb.MSG_NAME: NEED_NAME,
            kb.MSG_KIND: UNSUPPORTED,
            kb.MSG_COINCIDENT: COINCIDENT,
        }
    return _PLAIN_BY_MESSAGE


def plain_kernel_error(exc, *, name: str = '') -> str:
    text = str(exc).strip()
    if text.startswith('Execution error:'):
        text = text[len('Execution error:'):].strip()
    for raw, plain in _plain_by_message().items():
        if raw in text:
            return plain
    if 'duplicate name' in text and 'sk.block' in text:
        return NAME_TAKEN.format(name=name)
    if 'unknown block' in text:
        return GONE
    return ''


def _throwaway(entities):
    from kenforma.sketch import Sketch
    from kenforma.units import meter
    missing = Refusal(NOTHING_SELECTED)
    sketch, cache, handles = Sketch(name='block_preview'), {}, []
    for entity in entities:
        name = str(getattr(entity, 'name', '') or '')
        if (isinstance(entity, OverlayPoint) and name
                and not is_overlay_origin(entity)
                and getattr(entity, 'uv', None) is not None):
            # Two named points are two points even where they coincide,
            # as in the file; the shared-uv cache is for line ends.
            u, v = entity.uv
            handles.append(sketch.point(float(u) * meter, float(v) * meter))
            continue
        handle = _one(sketch, cache, entity, missing)
        if isinstance(handle, Refusal):
            return handle
        handles.append(handle)
    return sketch, handles


def dry_make(entities, name, insertion_uv=(0.0, 0.0)):
    from kenforma.sketch._blocks import BlockError, define_block
    from kenforma.units import meter
    if not entities:
        return Refusal(NOTHING_SELECTED)
    if unsupported_picks(entities):
        return Refusal(UNSUPPORTED)
    built = _throwaway(entities)
    if isinstance(built, Refusal):
        return built
    sketch, handles = built
    try:
        return define_block(
            sketch, handles, name,
            insertion=(float(insertion_uv[0]) * meter,
                       float(insertion_uv[1]) * meter))
    except BlockError as exc:
        return Refusal(plain_kernel_error(exc, name=name) or NOT_BUILT.format(
            what='block'))
    except (TypeError, ValueError):
        return Refusal(NOT_BUILT.format(what='block'))


def member_entities(block, pool) -> tuple:
    """The overlay entities a block lists, or () if one is not in the pool."""
    by_name = {}
    for item in pool or ():
        name = copy_write_name(item, pool)
        if name and name not in by_name:
            by_name[name] = item
    found = []
    for name in getattr(block, 'members', ()) or ():
        if name == ORIGIN:
            continue
        item = by_name.get(name)
        if item is None:
            return ()
        found.append(item)
    return tuple(found)


def dry_insert(block, pool, at_si, angle_deg, insertion_si=(0.0, 0.0)):
    """The placed copy's entities, a Refusal, or () when it can't be tried."""
    from kenforma.sketch._blocks import BlockError, define_block, insert_block
    from kenforma.units import degree, meter
    members = member_entities(block, pool)
    if not members:
        return ()
    built = _throwaway(members)
    if isinstance(built, Refusal):
        return ()
    sketch, handles = built
    try:
        made = define_block(
            sketch, handles, block.name,
            insertion=(float(insertion_si[0]) * meter,
                       float(insertion_si[1]) * meter))
        inst = insert_block(
            sketch, made,
            at=(float(at_si[0]) * meter, float(at_si[1]) * meter),
            angle=float(angle_deg) * degree)
    except BlockError as exc:
        return Refusal(plain_kernel_error(exc, name=block.name)
                       or NOT_BUILT.format(what='copy'))
    except (TypeError, ValueError):
        return Refusal(NOT_BUILT.format(what='copy'))
    return tuple(inst.entities)


def preview_chains(entities) -> tuple:
    return tuple(chain for chain in (
        _entity_polyline(item) for item in entities or ()) if chain)


def _literal_si(node):
    """Metres of ``<number> * <unit>`` (or its negation), else None."""
    sign = 1.0
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        sign = -1.0 if isinstance(node.op, ast.USub) else 1.0
        node = node.operand
    if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult)):
        return None
    number, unit = node.left, node.right
    if isinstance(number, ast.Name):
        number, unit = unit, number
    if (not isinstance(number, ast.Constant)
            or isinstance(number.value, bool)
            or not isinstance(number.value, (int, float))
            or not isinstance(unit, ast.Name)):
        return None
    factor = {'um': 1e-6, 'mm': 1e-3, 'cm': 1e-2, 'm': 1.0, 'meter': 1.0,
              'inch': 0.0254, 'in': 0.0254}.get(unit.id)
    if factor is None:
        return None
    return sign * float(number.value) * factor


def insertion_si_of(source, placed, block_name):
    """The literal ``insertion=`` of a block call in metres, else (0, 0)."""
    _tree, _part, target = _target(source, placed)
    if target is None:
        return (0.0, 0.0)
    for node in ast.walk(target):
        if not _is_sk_method(node, 'block'):
            continue
        if _block_call_name(node) != block_name:
            continue
        for kw in node.keywords:
            if kw.arg != 'insertion':
                continue
            value = kw.value
            if isinstance(value, (ast.Tuple, ast.List)) and len(value.elts) == 2:
                x, y = (_literal_si(item) for item in value.elts)
                if x is not None and y is not None:
                    return (x, y)
    return (0.0, 0.0)


# ── naming / readback ────────────────────────────────────────────────────

def unnameable_note(refused) -> str:
    refused = tuple(refused or ())
    if len(refused) == 1:
        return UNNAMEABLE_ONE.format(kind=_kind_word(refused[0]))
    return UNNAMEABLE_MANY.format(n=len(refused))


def entities_naming(entities, source=None, placed=None) -> tuple:
    """(labels, refused): each pick as the write will name it, in order."""
    from kenforma.ui.product_sketch_pattern import copies_naming
    return copies_naming(entities, source, placed)


def make_readback(name, labels, insertion, unit) -> str:
    where = ('the origin' if insertion == ORIGIN or is_overlay_origin(insertion)
             else point_label(insertion, unit))
    return MAKE_READBACK.format(
        name=name, listed=', '.join(labels), where=where)


def insert_readback(name, at_si, angle_deg, unit) -> str:
    turn = ''
    if float(angle_deg):
        turn = f', turned {number_text(angle_deg)}°'
    return INSERT_READBACK.format(
        name=name,
        x=number_text(_in_unit(at_si[0], unit)),
        y=number_text(_in_unit(at_si[1], unit)),
        unit=unit_label(unit), turn=turn)


def refusal_strings() -> tuple:
    return (
        NO_SKETCH, ASSEMBLY_REFUSAL, NO_BLOCKS, NOTHING_SELECTED, NEED_NAME,
        NAME_TAKEN.format(name='Bracket outline with a long name'),
        UNSUPPORTED, COINCIDENT, GONE, NEED_AT, NEED_X, NEED_Y, NEED_ANGLE,
        STALE.format(title=TITLE_MAKE.rstrip('…')),
        STALE.format(title=TITLE_INSERT.rstrip('…')),
        NOT_CHANGED, NOT_BUILT.format(what='block'),
        NOT_BUILT.format(what='copy'),
        UNNAMEABLE_ONE.format(kind='line'), UNNAMEABLE_MANY.format(n=12),
        MAKE_READBACK.format(
            name='Block1', listed='L1, L2, L3, L4, C1, C2, C3, C4',
            where='P (125.5, -40.25 mm)'),
        INSERT_READBACK.format(
            name='Block1', x='-125.5', y='40.25', unit='mm',
            turn=', turned 45°'),
    )


# ── writes ───────────────────────────────────────────────────────────────

def _qty(value, unit: str, source: str) -> str:
    fragment = quantity_text(value, unit, source=source)
    if isinstance(fragment, Refusal):
        return f'{python_magnitude_literal(value)} * {unit}'
    return fragment


def _ensure_names(text, target, entities):
    from kenforma.ui.sketch_construction import _ensure_geom_name
    from kenforma.ui.sketch_emit import reserved_sketch_names
    used = reserved_sketch_names(text, target)
    names, seen, refused = [], set(), []
    for entity in entities:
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
    return names, refused, text


def emit_make(source, placed, entities, name, insertion=ORIGIN):
    if not entities:
        return Refusal(NOTHING_SELECTED)
    if not can_author(placed):
        return Refusal(NO_SKETCH)
    if unsupported_picks(entities):
        return Refusal(UNSUPPORTED)
    tree, part, target = _target(source, placed)
    if target is None:
        return Refusal(NO_SKETCH)
    if name in set(b.name for b in blocks_in_function(target)):
        return Refusal(NAME_TAKEN.format(name=name))
    names, refused, text = _ensure_names(source, target, entities)
    if refused:
        return Refusal(unnameable_note(refused))
    if not names:
        return Refusal(NOTHING_SELECTED)
    tree = ast.parse(text)
    extra = ''
    if not (insertion == ORIGIN or is_overlay_origin(insertion)):
        uv = getattr(insertion, 'uv', None)
        if uv is None:
            return Refusal(NOTHING_SELECTED)
        unit, text, tree = _ensure_length_unit(text, tree)
        x = _qty(_in_unit(uv[0], unit), unit, text)
        y = _qty(_in_unit(uv[1], unit), unit, text)
        extra = f', insertion=({x}, {y})'
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(NO_SKETCH)
    call = f'sk.block([{", ".join(names)}], name={name!r}{extra})'
    text, call_line = _append_to_sketch(text, target, [call])
    return SourceEdit(
        text=text, call_line=call_line,
        summary=f"Made block '{name}' from {', '.join(names)}.",
        base=source)


def emit_insert(source, placed, block_name, at_si, angle_deg):
    if not can_author(placed):
        return Refusal(NO_SKETCH)
    tree, part, target = _target(source, placed)
    if target is None:
        return Refusal(NO_SKETCH)
    if block_name not in set(b.name for b in blocks_in_function(target)):
        return Refusal(GONE)
    unit, text, tree = _ensure_length_unit(source, tree)
    x = _qty(_in_unit(at_si[0], unit), unit, text)
    y = _qty(_in_unit(at_si[1], unit), unit, text)
    turn = ''
    if float(angle_deg):
        a_unit, text, tree = _ensure_angle_unit(text, tree)
        turn = f', angle={_qty(float(angle_deg), a_unit or "degree", text)}'
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(NO_SKETCH)
    call = f'sk.insert_block({block_name!r}, at=({x}, {y}){turn})'
    text, call_line = _append_to_sketch(text, target, [call])
    return SourceEdit(
        text=text, call_line=call_line,
        summary=f"Inserted block '{block_name}'.",
        base=source)


def preflight(window, edit, *, what: str, name: str = '') -> str:
    """Build-only run of the edited file. '' when it builds."""
    from kenforma.ui.product_symmetric_mate import (
        _file_path_of, _first_error, _verify_edited_source)
    try:
        result = _verify_edited_source(
            edit.text, file_path=_file_path_of(window), use_cache=True)
    except Exception as exc:  # noqa: BLE001 - shown as a plain refusal
        return plain_kernel_error(exc, name=name) or NOT_BUILT.format(what=what)
    if result is not None and getattr(result, 'success', False):
        return ''
    error = _first_error(result)
    return plain_kernel_error(error, name=name) or NOT_BUILT.format(what=what)


def _write(window, edit, base, title, *, what, name):
    reason = sketch_disabled_reason(window)
    if reason:
        return Refusal(reason)
    source = current_source(window)
    if base is not None and source != base:
        return Refusal(STALE.format(title=title.rstrip('…')))
    if isinstance(edit, Refusal):
        return edit
    refused = preflight(window, edit, what=what, name=name)
    if refused:
        return Refusal(refused)
    prior_dirty = bool(getattr(window, '_dirty', False))
    window._apply_text_source_edit(edit)
    after = current_source(window)
    if after != edit.text:
        if after != source:
            from kenforma.ui.rebuild_after_edit import try_roll_back_edit
            try_roll_back_edit(
                window, source, after, prior_dirty=prior_dirty, rebuild=True)
        return Refusal(NOT_CHANGED)
    return edit


def apply_make_to_window(window, entities, name, insertion=ORIGIN, *,
                         base=None):
    source = current_source(window)
    edit = None
    if not sketch_disabled_reason(window):
        edit = emit_make(source, _placed(window), entities, name, insertion)
    return _write(window, edit, base, TITLE_MAKE, what='block', name=name)


def apply_insert_to_window(window, block_name, at_si, angle_deg, *,
                           base=None):
    source = current_source(window)
    edit = None
    if not sketch_disabled_reason(window):
        edit = emit_insert(
            source, _placed(window), block_name, at_si, angle_deg)
    return _write(window, edit, base, TITLE_INSERT, what='copy',
                  name=block_name)


def bind_make(window):
    def _run():
        from kenforma.ui.product_sketch_blocks_dialog import open_make_block
        open_make_block(window)
    return _run


def bind_insert(window):
    def _run():
        from kenforma.ui.product_sketch_blocks_dialog import open_insert_block
        open_insert_block(window)
    return _run


__all__ = [
    'ASSEMBLY_REFUSAL', 'BlockInfo', 'COINCIDENT', 'GONE', 'INSERT',
    'INSERT_KEYWORDS', 'KEY_INSERT', 'KEY_MAKE', 'MAKE', 'MAKE_KEYWORDS',
    'NAME_TAKEN', 'NEED_ANGLE', 'NEED_AT', 'NEED_NAME', 'NEED_X', 'NEED_Y',
    'NO_BLOCKS', 'NO_SKETCH', 'NOTHING_SELECTED', 'NOT_BUILT', 'NOT_CHANGED',
    'ORIGIN', 'STALE', 'TITLE_INSERT', 'TITLE_MAKE', 'UNSUPPORTED',
    'apply_insert_to_window', 'apply_make_to_window', 'bind_insert',
    'bind_make', 'block_entities', 'blocks_in_function', 'dry_insert',
    'dry_make', 'emit_insert', 'emit_make', 'insert_command_enabled',
    'insert_disabled_reason', 'length_unit', 'make_command_enabled',
    'overlay_pool', 'parse_angle', 'parse_coordinate', 'parse_name',
    'picked_entities', 'refusal_strings', 'seed_at', 'seed_block',
    'seed_insertion', 'sketch_blocks', 'sketch_disabled_reason',
]
