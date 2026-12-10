"""
kenforma.ui.product_thread_bolt
===============================
Ctrl+K Bolt… — spec, validation, emit.

No Qt. The dialog collects a :class:`BoltSpec`; this module
validates the thread spec, length, optional thread length, head,
hand and an optional name, then writes one ``part.thread_bolt``
through the existing editor undo path. A later rebuild error rolls
the write back.

The bolt is always built at the part origin: the head sits on
z = 0 and the shank runs down -Z. A live selection of a tapped
hole (a feature that carries ``thread_spec``) seeds the Match-hole
combo, the spec and the hand, including a non-first listed hole
and a 3D face pick such as ``TapB.wall``. The latest selection
source wins: a later 3D face beats a stale tree pick, and a later
tree pick beats a stale 3D hole. Several tapped holes seed the
last one. Any other selection does not fall back to the first
listed hole: the combo stays on ``None (type a spec)``. User-facing
notes are plain English: no ``Part.thread_bolt`` prefix and no
kernel error-code tokens. The live thread-length refusal leads
with the remedy.
"""

from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_length_name,
    current_source,
    document_length_unit,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_THREAD_BOLT = 'thread_bolt'
TITLE_THREAD_BOLT = 'Bolt…'
THREAD_BOLT_KEYWORDS = (
    'bolt', 'screw', 'fastener', 'stud', 'hex bolt', 'socket cap',
    'cap screw', 'thread bolt',
)

HANDS = ('right', 'left')
DEFAULT_HAND = 'right'
HEADS = (
    ('hex', 'Hex'),
    ('socket_cap', 'Socket cap'),
    ('flat', 'Flat (countersunk)'),
    ('button', 'Button'),
    ('none', 'None (stud)'),
)
HEAD_KEYS = tuple(key for key, _label in HEADS)
DEFAULT_HEAD = 'hex'
# Thread rows of a bolt: these are the feature names thread_bolt
# registers from its base name (no head rows on a stud).
DERIVED_SUFFIXES = ('_head_sk', '_head', '_shaft_sk', '_shaft')

ASSEMBLY_REFUSAL = 'Open a part document first.'
UNCHANGED = 'The bolt was not added. The feature tree is unchanged.'
NO_PART = (
    'This file has no Part to add a bolt to. '
    'A bolt belongs in the part file.'
)
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
BAD_HAND = 'Hand must be Right or Left.'
BAD_HEAD = 'Head must be Hex, Socket cap, Flat, Button, or None.'
NEED_SPEC = 'Type a thread spec, such as M8x1.25 or 1/4-20.'
UNKNOWN_SPEC = 'Unknown thread spec {text}. Try M8x1.25 or 1/4-20.'
NEED_LENGTH = 'Type a length greater than 0.'
THREAD_TOO_LONG = (
    'Shorten Thread length to {length} {unit} or less, or lengthen the bolt.'
)
NAME_TAKEN = (
    "The name '{name}' would add a feature '{taken}', and this part "
    'already has one. Pick another name.'
)
MATCH_HOLE_LABEL = 'Match hole'
# Alt+M stays free for nothing else; Alt+L is Length.
MATCH_HOLE_BUDDY = '&Match hole'
NONE_HOLE_ITEM = 'None (type a spec)'
BOLT_AXIS_NOTE = (
    'The bolt is built at the part origin: head on z = 0, shank down -Z. '
    'A hex head is drawn as a round cylinder.'
)

DEFAULT_SPEC_BY_UNIT = {
    'mm': 'M8x1.25',
    'cm': 'M8x1.25',
    'meter': 'M8x1.25',
    'inch': '1/4-20',
}
DEFAULT_LENGTH_BY_UNIT = {
    'mm': 30.0,
    'cm': 3.0,
    'meter': 0.03,
    'inch': 1.25,
}
SEED_SPECS = (
    'M3x0.5', 'M4x0.7', 'M5x0.8', 'M6x1', 'M8x1.25', 'M10x1.5',
    'M12x1.75', '#10-24', '1/4-20', '5/16-18', '3/8-16', '1/2-13',
)

SI_PER_UNIT = {
    'mm': 0.001,
    'cm': 0.01,
    'meter': 1.0,
    'm': 1.0,
    'inch': 0.0254,
    'in': 0.0254,
}

_KERNEL_PREFIX = re.compile(r'^Part\.thread_bolt(?::|\([^)]*\))\s*', re.I)
_THREAD_KINDS = frozenset({'cut_extrude', 'hole', 'thread_hole'})


@dataclass(frozen=True)
class BoltSpec:
    """What Bolt… will write."""

    spec: str = 'M8x1.25'
    length: float = 30.0
    thread_length: Optional[float] = None
    head: str = DEFAULT_HEAD
    runout: bool = True
    tip_chamfer: bool = True
    hand: str = DEFAULT_HAND
    hole: str = ''
    name: str = ''
    length_unit: str = 'mm'


def length_unit_label(unit: str) -> str:
    return (unit or 'mm').strip() or 'mm'


def default_spec(length_unit: str = 'mm') -> str:
    return DEFAULT_SPEC_BY_UNIT.get(length_unit, 'M8x1.25')


def default_length(length_unit: str = 'mm') -> float:
    return DEFAULT_LENGTH_BY_UNIT.get(length_unit, 30.0)


def echo_number_text(text) -> str:
    return ('' if text is None else str(text)).strip()


def bad_length_message(length_unit: str = 'mm') -> str:
    return f'Length must be a number in {length_unit_label(length_unit)}, greater than 0.'


def bad_thread_length_message(length_unit: str = 'mm') -> str:
    return (
        f'Thread length must be a number in {length_unit_label(length_unit)}, '
        'greater than 0, or left empty for the standard length.'
    )


def unknown_spec_message(text: str) -> str:
    return UNKNOWN_SPEC.format(text=str(text or '').strip())


def thread_too_long_message(thread, length, length_unit: str = 'mm') -> str:
    _ = thread
    return THREAD_TOO_LONG.format(
        length=_source_number(length),
        unit=length_unit_label(length_unit))


def name_taken_message(name: str, taken: str) -> str:
    return NAME_TAKEN.format(name=name, taken=taken)


def to_si_length(value, length_unit: str = 'mm') -> float:
    return float(value) * SI_PER_UNIT.get(length_unit or 'mm', 0.001)


def from_si_length(value_si, length_unit: str = 'mm') -> float:
    scale = SI_PER_UNIT.get(length_unit or 'mm', 0.001)
    if scale == 0:
        return float(value_si)
    return float(value_si) / scale


def resolve_thread_spec(text):
    """``kenforma.thread.thread_spec`` of the typed text, or ``None``."""
    raw = normalize_numeric_text(text).strip()
    if not raw:
        return None
    from kenforma.thread import thread_spec
    try:
        return thread_spec(raw)
    except (TypeError, ValueError):
        return None


def default_thread_length_note(spec_text, length, length_unit: str = 'mm') -> str:
    """Placeholder for an empty Thread length: the kernel's default."""
    unit = length_unit_label(length_unit)
    resolved = resolve_thread_spec(spec_text)
    if resolved is None or length is None or not (length > 0):
        return 'Empty for the standard length'
    major = from_si_length(float(resolved.major_mm) * 0.001, length_unit)
    six_mm = from_si_length(0.006, length_unit)
    value = min(float(length), 2.0 * major + six_mm)
    return f'Empty for the standard {value:.3g} {unit}'


def list_tapped_holes(part) -> tuple[str, ...]:
    """Named features on ``part`` that carry an internal thread spec."""
    names = []
    for feature in getattr(part, '_features', ()) or ():
        if getattr(feature, 'kind', None) not in _THREAD_KINDS:
            continue
        name = str(getattr(feature, 'name', '') or '').strip()
        if not name or name in names:
            continue
        if hole_thread_spec(part, name):
            names.append(name)
    return tuple(names)


def hole_thread_depth(part, name: str, length_unit: str = 'mm') -> Optional[float]:
    """Thread depth of tapped hole ``name`` in ``length_unit``, or None."""
    raw = _feature_params(part, name).get('thread_depth_si')
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value <= 0:
        return None
    return from_si_length(value, length_unit)


def match_hole_driven_tip(name: str) -> str:
    """Tooltip on Spec and Hand while Match hole drives them."""
    return (f'Set by Match hole {name}. Choose {NONE_HOLE_ITEM} in Match '
            'hole to type your own.')


def _feature_params(part, name: str) -> dict:
    ident = str(name or '').strip()
    if not ident or part is None:
        return {}
    for feature in getattr(part, '_features', ()) or ():
        if str(getattr(feature, 'name', '') or '').strip() == ident:
            return dict(getattr(feature, 'params', None) or {})
    return {}


def hole_thread_spec(part, name: str) -> str:
    spec = str(_feature_params(part, name).get('thread_spec') or '').strip()
    if not spec or resolve_thread_spec(spec) is None:
        return ''
    return spec


def hole_thread_hand(part, name: str) -> str:
    hand = str(_feature_params(part, name).get('thread_hand') or '').strip()
    return hand if hand in HANDS else DEFAULT_HAND


def note_tree_pick(window, name: str) -> None:
    """Record a feature-tree pick: the row is now the one selection."""
    if window is None:
        return
    from kenforma.ui.tree_pick_selection import share_tree_pick
    window._selected_feature_name = str(name or '').strip()
    share_tree_pick(window, window._selected_feature_name, feature=True)


def _face_ident(key) -> str:
    if key is None:
        return ''
    if isinstance(key, (tuple, list)) and len(key) >= 2:
        return str(key[1] or '').strip()
    ident = getattr(key, 'identifier', None)
    if ident:
        return str(ident).strip()
    return str(key or '').strip()


def _selection_face_identifiers(window) -> tuple[str, ...]:
    """Live 3D faces from ``window.selection``, oldest first, latest last."""
    if window is None:
        return ()
    sel = getattr(window, 'selection', None)
    if sel is None or isinstance(sel, (str, bytes)):
        return ()
    idents = []
    try:
        for key in sel:
            ident = _face_ident(key)
            if ident:
                idents.append(ident)
    except TypeError:
        return ()
    latest = getattr(sel, 'latest', None)
    if callable(latest):
        try:
            latest = latest()
        except TypeError:
            latest = None
    ident = _face_ident(latest)
    if ident:
        idents = [item for item in idents if item != ident] + [ident]
    return tuple(idents)


def owning_tapped_hole(ident: str, tapped) -> str:
    """``TapB.wall`` / ``TapB.bore`` → ``TapB`` when that hole is listed."""
    text = str(ident or '').strip()
    names = tuple(tapped or ())
    if not text or not names:
        return ''
    if text in names:
        return text
    matches = [name for name in names if text.startswith(name + '.')]
    if not matches:
        return ''
    return max(matches, key=len)


def _selection_feature_names(window) -> tuple[str, ...]:
    """Tree-row names, oldest first. The last listed hole seeds."""
    if window is None:
        return ()
    names = []
    multi = getattr(window, '_selected_feature_names', None)
    if isinstance(multi, (list, tuple)):
        for item in multi:
            text = str(item or '').strip()
            if text:
                names.append(text)
    single = str(getattr(window, '_selected_feature_name', '') or '').strip()
    if single and single not in names:
        names.append(single)
    seen = set()
    out = []
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        out.append(name)
    return tuple(out)


def _hole_from_faces(faces, names) -> str:
    chosen = ''
    for ident in faces:
        hole = owning_tapped_hole(ident, names)
        if hole:
            chosen = hole
    return chosen


def _hole_from_tree(window, names) -> str:
    live = _selection_feature_names(window)
    for name in reversed(live):
        if name in names:
            return name
    return ''


def seed_hole_identifier(part, window=None, selected: str = '') -> str:
    """Combo start: a selected tapped hole when it is listed, else none.

    A 3D face pick (``TapB.wall``) maps to its owning tapped hole.
    The one selection wins: a later ``Block.top`` does not keep TapB,
    and a later tree pick of TapA has already dropped a stale
    ``TapB.wall`` from ``window.selection``. Several tapped holes seed
    the last one. A face, sketch, or untapped feature is not a bolt
    seed. Do not fall back to the first listed hole.
    """
    names = list(list_tapped_holes(part))
    if not names:
        return ''
    picked = str(selected or '').strip()
    if picked:
        return picked if picked in names else ''
    faces = _selection_face_identifiers(window)
    # A tree pick clears the 3D faces (share_tree_pick), so live faces
    # are always the later gesture. An Esc or a click that missed the
    # model leaves no face, so a still-selected tree row keeps seeding.
    if faces:
        return _hole_from_faces(faces, names)
    return _hole_from_tree(window, names)


def thread_bolt_refusal_strings(length_unit: str = 'mm') -> tuple[str, ...]:
    """Every live and apply refusal string the dialog can show."""
    return (
        ASSEMBLY_REFUSAL,
        UNCHANGED,
        NO_PART,
        RESERVED_FEATURE_NAME,
        BAD_HAND,
        BAD_HEAD,
        NEED_SPEC,
        NEED_LENGTH,
        unknown_spec_message('M9q'),
        bad_length_message(length_unit),
        bad_thread_length_message(length_unit),
        thread_too_long_message(40, 30, length_unit),
        name_taken_message('Bolt_M8_extra_long_name', 'Bolt_M8_extra_long_name_head'),
    )


def thread_bolt_disabled_reason(window) -> str:
    if window is None:
        return ASSEMBLY_REFUSAL
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return ASSEMBLY_REFUSAL
    return ''


def thread_bolt_command_enabled(window) -> bool:
    return thread_bolt_disabled_reason(window) == ''


def parse_length_text(text, *, bad_message: str) -> tuple[Optional[float], str]:
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, ''
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, bad_message
    if not math.isfinite(value):
        return None, bad_message
    return value, ''


def plain_bolt_message(text: str) -> str:
    """Strip the kernel prefix; map kernel sentences to plain copy."""
    raw = '' if text is None else str(text).strip()
    if not raw:
        return UNCHANGED
    raw = _KERNEL_PREFIX.sub('', raw).strip() or raw
    lowered = raw.lower()
    if lowered.startswith('cannot parse thread spec'):
        match = re.search(r"'([^']*)'", raw)
        return unknown_spec_message(match.group(1) if match else '')
    if lowered.startswith('unknown head style'):
        return BAD_HEAD
    if lowered.startswith('unknown thread hand'):
        return BAD_HAND
    if lowered.startswith('duplicate sketch name'):
        match = re.search(r"'([^']*)'", raw)
        taken = match.group(1) if match else ''
        return name_taken_message(taken, taken) if taken else UNCHANGED
    return raw


def validate_bolt_input(
    spec: BoltSpec, *, part=None, source: str = '',
) -> Optional[Refusal]:
    text = normalize_numeric_text(spec.spec).strip()
    if not text:
        return Refusal(NEED_SPEC)
    if resolve_thread_spec(text) is None:
        return Refusal(unknown_spec_message(spec.spec))
    if spec.length is None or not math.isfinite(spec.length) or spec.length <= 0:
        return Refusal(bad_length_message(spec.length_unit))
    if spec.thread_length is not None:
        if not math.isfinite(spec.thread_length) or spec.thread_length <= 0:
            return Refusal(bad_thread_length_message(spec.length_unit))
        if spec.thread_length > spec.length:
            return Refusal(thread_too_long_message(
                spec.thread_length, spec.length, spec.length_unit))
    if (spec.head or DEFAULT_HEAD) not in HEAD_KEYS:
        return Refusal(BAD_HEAD)
    if (spec.hand or DEFAULT_HAND).strip() not in HANDS:
        return Refusal(BAD_HAND)
    name = (spec.name or '').strip()
    if name.lower() == 'part':
        return Refusal(RESERVED_FEATURE_NAME)
    if name and part is not None:
        used = tuple(names_in_use(part))
        message = feature_name_message(used, name, allow_blank=True)
        if message:
            return Refusal(plain_bolt_message(message))
        for suffix in DERIVED_SUFFIXES:
            if spec.head == 'none' and suffix.startswith('_head'):
                continue
            if f'{name}{suffix}' in used:
                return Refusal(name_taken_message(name, f'{name}{suffix}'))
    return None


def format_thread_bolt_call(part: str, spec: BoltSpec) -> str:
    """One ``part.thread_bolt`` call. Defaults and a blank name are omitted."""
    unit = spec.length_unit or 'mm'
    text = normalize_numeric_text(spec.spec).strip()
    args = [
        f'spec={text!r}',
        f'length={_qty(spec.length, unit)}',
    ]
    if spec.thread_length is not None:
        args.append(f'thread_length={_qty(spec.thread_length, unit)}')
    head = spec.head or DEFAULT_HEAD
    if head != DEFAULT_HEAD:
        args.append(f'head={head!r}')
    if not spec.runout:
        args.append('runout=False')
    if not spec.tip_chamfer:
        args.append('tip_chamfer=False')
    hand = (spec.hand or DEFAULT_HAND).strip()
    if hand and hand != DEFAULT_HAND:
        args.append(f'hand={hand!r}')
    if (spec.name or '').strip():
        args.append(f'name={spec.name.strip()!r}')
    return f'{part}.thread_bolt({", ".join(args)})'


def preflight_thread_bolt(
    part, spec: BoltSpec, *, source: str = '', geometry: bool = True,
) -> str:
    if spec is None:
        return UNCHANGED
    refused = validate_bolt_input(spec, part=part, source=source)
    if refused is not None:
        return plain_bolt_message(str(refused))
    if not geometry:
        return ''
    try:
        _call_thread_bolt_on_part(part, spec, source=source)
    except Exception as exc:
        return _exception_message(exc)
    return ''


def apply_thread_bolt(
    source: str, spec: BoltSpec, *, part=None, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    original = source
    refused = validate_bolt_input(spec, part=part, source=original)
    if refused is not None:
        return refused
    pre = preflight_thread_bolt(part, spec, source=original, geometry=geometry)
    if pre:
        return _refuse(pre)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART)

    length_canon = _canonical_length_name(
        spec.length_unit or document_length_unit(original, part))
    bound_len = _bind_unit_expr(source, tree, length_canon)
    if isinstance(bound_len, Refusal):
        return bound_len
    source, tree, length_expr = bound_len
    ensured_len = ensure_unit_import(source, length_canon)
    if isinstance(ensured_len, Refusal):
        return ensured_len
    source, length_expr = ensured_len
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    spec = replace(spec, length_unit=length_expr)

    block = format_thread_bolt_call(owner, spec)
    lines = source.split('\n')
    after = len(lines)
    while after > 0 and not lines[after - 1].strip():
        after -= 1
    if after <= 0:
        after = _last_part_line(tree, owner)
        if after <= 0:
            return Refusal(NO_PART)
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary='Bolt',
        base=original,
    )


def apply_thread_bolt_to_window(
    window, spec: BoltSpec, *, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_thread_bolt(source, spec, part=part, geometry=geometry)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        if not ok:
            refused = Refusal(UNCHANGED)
            _show_window_error(window, refused)
            return refused
        wrote = True
    else:
        editor = getattr(window, '_editor', None)
        writer = getattr(editor, 'replace_spans', None)
        if callable(writer):
            from kenforma.ui.hole_emit import replacement_span
            from kenforma.ui.source_undo import apply_replace_spans
            span = replacement_span(source, edit.text)
            if span is not None:
                stack = getattr(window, '_feature_source_undo', lambda: None)()
                apply_replace_spans(
                    writer, [span], label=edit.summary, source_undo=stack)
                wrote = True
        elif editor is not None and hasattr(editor, 'setText'):
            editor.setText(edit.text)
            wrote = True
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        if wrote:
            try:
                roll_back_edit(
                    window, source, edit.text,
                    prior_dirty=prior_dirty, rebuild=True)
            except Exception:
                pass
        refused = Refusal(UNCHANGED, outcome.message)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_thread_bolt(window):
    def _run():
        from kenforma.ui.product_thread_bolt_dialog import open_thread_bolt_dialog
        open_thread_bolt_dialog(window)
    return _run


def _call_thread_bolt_on_part(part, spec: BoltSpec, *, source: str = ''):
    host = copy.deepcopy(part) if part is not None else None
    if host is None:
        if source:
            from kenforma.units import execute_kenforma_source
            try:
                namespace = execute_kenforma_source(source)
            except Exception as exc:
                raise TypeError(ASSEMBLY_REFUSAL) from exc
            host = namespace.get('part')
        if host is None:
            raise TypeError(ASSEMBLY_REFUSAL)
    from kenforma.units import cm, inch, meter, mm
    mapping = {
        'mm': mm, 'inch': inch, 'in': inch, 'cm': cm, 'm': meter, 'meter': meter,
    }
    qty = mapping.get(spec.length_unit or 'mm', mm)
    kwargs = {
        'spec': normalize_numeric_text(spec.spec).strip(),
        'length': float(spec.length) * qty,
        'head': spec.head or DEFAULT_HEAD,
        'runout': bool(spec.runout),
        'tip_chamfer': bool(spec.tip_chamfer),
        'hand': (spec.hand or DEFAULT_HAND).strip() or DEFAULT_HAND,
    }
    if spec.thread_length is not None:
        kwargs['thread_length'] = float(spec.thread_length) * qty
    if (spec.name or '').strip():
        kwargs['name'] = spec.name.strip()
    host.thread_bolt(**kwargs)
    return host


def _qty(magnitude, unit: str) -> str:
    return f'{_source_number(magnitude)} * {unit}'


def _source_number(magnitude) -> str:
    value = float(magnitude)
    if value.is_integer():
        return str(int(value)) if abs(value) < 1e12 else f'{value:.1f}'
    return f'{value:.10g}'


def _exception_message(exc) -> str:
    text = '' if exc is None else str(exc).strip()
    lowered = text.lower()
    if 'pythonocc-core is required' in lowered or "no module named 'occ" in lowered:
        return ''
    return plain_bolt_message(text) if text else UNCHANGED


def _refuse(message: str) -> Refusal:
    return Refusal(plain_bolt_message(message) or UNCHANGED)


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(plain_bolt_message(str(refused)))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'BAD_HAND',
    'BAD_HEAD',
    'BOLT_AXIS_NOTE',
    'DEFAULT_HAND',
    'DEFAULT_HEAD',
    'DERIVED_SUFFIXES',
    'HEADS',
    'HEAD_KEYS',
    'KEY_THREAD_BOLT',
    'MATCH_HOLE_BUDDY',
    'MATCH_HOLE_LABEL',
    'NEED_LENGTH',
    'NEED_SPEC',
    'NONE_HOLE_ITEM',
    'NO_PART',
    'RESERVED_FEATURE_NAME',
    'SEED_SPECS',
    'THREAD_BOLT_KEYWORDS',
    'TITLE_THREAD_BOLT',
    'UNCHANGED',
    'BoltSpec',
    'apply_thread_bolt',
    'apply_thread_bolt_to_window',
    'bad_length_message',
    'bad_thread_length_message',
    'bind_thread_bolt',
    'default_length',
    'default_spec',
    'default_thread_length_note',
    'echo_number_text',
    'format_thread_bolt_call',
    'hole_thread_hand',
    'hole_thread_spec',
    'list_tapped_holes',
    'name_taken_message',
    'note_tree_pick',
    'parse_length_text',
    'plain_bolt_message',
    'preflight_thread_bolt',
    'resolve_thread_spec',
    'owning_tapped_hole',
    'seed_hole_identifier',
    'thread_bolt_command_enabled',
    'thread_bolt_disabled_reason',
    'thread_bolt_refusal_strings',
    'thread_too_long_message',
    'unknown_spec_message',
    'validate_bolt_input',
)
