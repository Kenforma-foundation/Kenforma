"""
kenforma.ui.product_split_body
==============================
Ctrl+K Split… — spec, validation, emit.

No Qt. The dialog collects a :class:`SplitBodySpec`: one live body name
from ``Part.named_bodies()`` (seeded from the body the first viewport
pick lies on), a principal plane (YZ, XZ or XY) with an offset along
its normal in the document's length unit, optional names for the two
sides and an optional feature name. This module runs the real
``Part.split`` on a copy of the last-run part (its call-time checks
refuse an unknown body or a taken side name in the kernel's own words)
and, when OpenCASCADE is present, builds that copy, because a plane
that misses the body is refused only at build. It then writes one
``part.split`` line through the existing editor undo path. A later
rebuild error rolls the write back.

The kernel names the side the plane normal points to ``.positive``:
the +X side of a YZ plane, +Y of XZ and +Z of XY
(``kenforma/geometry/multibody.py`` ``_plane_origin_normal_mm``).
"""

from __future__ import annotations

import copy
import re
import warnings
from dataclasses import dataclass

from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_pipe_run import (
    _q,
    file_unit,
    parse_number,
    unit_label,
)


KEY_SPLIT_BODY = 'split'
TITLE_SPLIT_BODY = 'Split\u2026'
# No 'bod', 'sol' or 'cut' substring: those queries keep main's top-1
# (and the Delete Whole Body… / Move/Copy Body… 'bod' order).
SPLIT_BODY_KEYWORDS = ('split by plane', 'halve', 'in two')

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_RUN = 'Run the file (F5) so its bodies are known.'
NEED_ONE = 'Add a solid body first.'
NEED_BODY = 'Pick the body to split.'
NOT_NUMBER = 'Offset must be a number in {unit}.'
NEED_BOTH_SIDES = (
    'Type both side names, or leave both blank for automatic names.')
SAME_SIDES = 'The two sides need different names.'
SIDE_TAKEN = (
    "A body is already named '{name}'. Give that side another name.")
PLANE_MISSES = (
    'The plane does not cut {body}: one side would be empty. '
    'Change the plane or the offset.')
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
NO_PART = (
    'This file has no Part to split a body in. '
    'Body splits belong in the part file.'
)

FIELD_BODY = 'body'
FIELD_OFFSET = 'offset'
FIELD_SIDES = 'sides'
FIELD_NAME = 'name'

# Plane kind -> (axis its normal points along, attribute on Part).
PLANES = {
    'YZ': ('X', 'YZ_plane'),
    'XZ': ('Y', 'XZ_plane'),
    'XY': ('Z', 'XY_plane'),
}
PLANE_ORDER = ('YZ', 'XZ', 'XY')

_KERNEL_PREFIX = re.compile(r"^'[^']*':\s*")
_MISSES_RE = re.compile(
    r"^split plane does not intersect body '([^']*)'\.$")
_TAKEN_RE = re.compile(r"^Part\.split cannot use body name '([^']*)';")


@dataclass(frozen=True)
class SplitBodySpec:
    """What Split… will write."""

    body: str
    plane: str = 'YZ'
    offset: float = 0.0
    sides: tuple = ()
    name: str = ''
    unit: str = 'mm'


# -- options and seed ------------------------------------------------------

def live_body_names(part) -> tuple:
    """``Part.named_bodies()`` in feature order (no OpenCASCADE)."""
    if part is None:
        return ()
    from kenforma.part.multibody import named_bodies
    try:
        return tuple(str(n) for n in named_bodies(part) if n)
    except Exception:
        return ()


def _body_for_ident(ident: str, names) -> str:
    """The listed body a picked face or edge identifier belongs to."""
    text = str(ident or '').strip()
    best = ''
    for name in names:
        if (text == name or text.startswith(name + '.')) \
                and len(name) > len(best):
            best = name
    return best


def seed_body_index(names, window) -> int:
    """Index of the body the first listed pick lies on, else 0."""
    from kenforma.ui.product_vent import selected_face_identifiers

    names = tuple(names)
    if not names:
        return -1
    for ident in selected_face_identifiers(window):
        body = _body_for_ident(ident, names)
        if body:
            return names.index(body)
    return 0


def split_body_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_RUN
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None:
        return NEED_RUN
    if not live_body_names(part):
        return NEED_ONE
    return ''


def split_body_command_enabled(window) -> bool:
    return split_body_disabled_reason(window) == ''


def window_unit(window) -> str:
    return file_unit(window) if window is not None else 'mm'


# -- validation ------------------------------------------------------------

def validate_split_body_input(*, body: str = '', plane: str = 'YZ',
                              offset: str = '', positive: str = '',
                              negative: str = '', name: str = '',
                              unit: str = 'mm', part=None) -> tuple:
    """``(spec, error, field)``. No OpenCASCADE.

    Blank offset is 0. Side names are both blank (automatic) or both
    typed. A duplicate feature name is a warning in ``error`` with a
    spec so OK stays enabled (``Part.split`` only warns); ``field`` is
    empty then.
    """
    body = str(body or '').strip()
    if not body:
        return None, NEED_BODY, FIELD_BODY
    plane = str(plane or '').strip().upper()
    if plane not in PLANES:
        plane = 'YZ'
    raw = str(offset or '').strip()
    value = 0.0
    if raw:
        parsed = parse_number(raw)
        if parsed is None:
            return (None, NOT_NUMBER.format(unit=unit_label(unit)),
                    FIELD_OFFSET)
        value = float(parsed) + 0.0
    pos, neg = str(positive or '').strip(), str(negative or '').strip()
    if bool(pos) != bool(neg):
        return None, NEED_BOTH_SIDES, FIELD_SIDES
    if pos and pos == neg:
        return None, SAME_SIDES, FIELD_SIDES
    spec = SplitBodySpec(
        body=body, plane=plane, offset=value,
        sides=(pos, neg) if pos else (),
        name=str(name or '').strip(), unit=unit or 'mm',
    )
    return spec, duplicate_name_note(part, spec.name), ''


def duplicate_name_note(part, name: str) -> str:
    from kenforma.ui.product_name_warning import (
        duplicate_name_note as shared_note,
    )
    return shared_note(part, [name], noun='feature')


def plain_copy(exc) -> str:
    """Kernel message without the ``'<feature>': `` prefix or API names."""
    text = '' if exc is None else str(exc).strip()
    text = _KERNEL_PREFIX.sub('', text, count=1).strip()
    misses = _MISSES_RE.match(text)
    if misses:
        return PLANE_MISSES.format(body=misses.group(1))
    taken = _TAKEN_RE.match(text)
    if taken:
        return SIDE_TAKEN.format(name=taken.group(1))
    if text.startswith('Part.split: '):
        text = text[len('Part.split: '):]
    text = text.replace('Part.split', 'Split')
    return text[:1].upper() + text[1:]


def _offset_quantity(spec: SplitBodySpec):
    from kenforma.units import Q_
    unit = spec.unit or 'mm'
    unit = 'meter' if unit == 'm' else ('inch' if unit == 'in' else unit)
    return Q_(float(spec.offset), unit)


def _plane_on(host, spec: SplitBodySpec):
    plane = getattr(host, PLANES[spec.plane][1])
    if spec.offset:
        plane = host.offset_plane(plane, _offset_quantity(spec))
    return plane


def preflight_split_body(part, spec) -> tuple:
    """``(refusal, sides)`` from the real call (and build) on a copy.

    ``sides`` are the two body names the kernel gives the halves, so the
    note can say what blank side names become.
    """
    if spec is None:
        return UNCHANGED, ()
    if part is None:
        return NEED_RUN, ()
    try:
        host = copy.deepcopy(part)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            node = host.split(
                _plane_on(host, spec), body=spec.body,
                names=spec.sides or None, name=spec.name or None)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED, ()
    sides = tuple(str(n) for n in (node.params or {}).get(
        'result_names') or ())
    return build_refusal(host), sides


def build_refusal(host) -> str:
    """``''`` when the B-rep build of ``host`` lands, else plain copy.

    ``Part.split`` refuses a plane that misses the body only at build.
    Without OCC this returns ``''`` and the window's rebuild rollback
    stays the backstop.
    """
    try:
        from kenforma.export.step import (
            ExportUnavailableError,
            FeatureBuildError,
            FeatureEvaluator,
        )
    except ImportError:
        return ''
    try:
        FeatureEvaluator(host, posed=False).evaluate(use_cache=True)
    except ExportUnavailableError:
        return ''
    except FeatureBuildError as exc:
        return plain_copy(exc) or UNCHANGED
    return ''


# -- source ----------------------------------------------------------------

def format_split_body_call(owner: str, spec: SplitBodySpec, *,
                           length: str = 'mm', source: str = '') -> str:
    """``owner.split(plane, body=...[, names=(...)][, name=...])``."""
    plane = f'{owner}.{PLANES[spec.plane][1]}'
    if spec.offset:
        plane = (f'{owner}.offset_plane({plane}, '
                 f'{_q(spec.offset, length, source)})')
    args = [plane, f'body={spec.body!r}']
    if spec.sides:
        args.append(f'names=({spec.sides[0]!r}, {spec.sides[1]!r})')
    if spec.name:
        args.append(f'name={spec.name!r}')
    line = f'{owner}.split(' + ', '.join(args) + ')'
    if len(line) <= 79:
        return line
    pad = ' ' * len(f'{owner}.split(')
    return f'{owner}.split(' + (',\n' + pad).join(args) + ')'


def apply_split_body(source: str, spec: SplitBodySpec, *, part=None,
                     check: bool = True):
    """One split line after the last part statement, or a refusal."""
    from kenforma.ui.hole_emit import _last_part_line
    from kenforma.ui.sketch_emit import (
        SourceEdit, _ensure_length_unit, _join, _parse, _part_name,
    )
    if spec is None:
        return Refusal(UNCHANGED)
    if check:
        refusal, _sides = preflight_split_body(part, spec)
        if refusal:
            return Refusal(refusal, UNCHANGED)
    original = source
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    if _part_name(tree) is None:
        return Refusal(NO_PART)
    text = source
    length = spec.unit or 'mm'
    if spec.offset:
        length, text, tree = _ensure_length_unit(text, tree)
        if isinstance(length, Refusal):
            return length
        if tree is None or isinstance(tree, Refusal):
            tree = _parse(text)
            if isinstance(tree, Refusal):
                return tree
    owner = _part_name(tree) or 'part'
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART)
    lines = text.splitlines()
    lines.insert(after, format_split_body_call(
        owner, spec, length=length, source=text))
    return SourceEdit(
        text=_join(text, lines),
        call_line=after + 1,
        summary=f'Split body {spec.body}',
        base=original,
    )


def apply_split_body_to_window(window, spec: SplitBodySpec, *,
                               check: bool = True):
    """One ``_replace_feature_source`` write, then rerun; roll back on error."""
    from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_split_body(source, spec, part=part, check=check)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    if not callable(replace_fn) or not replace_fn(
            edit.text, label=edit.summary):
        refused = Refusal(UNCHANGED)
        _show_window_error(window, refused)
        return refused
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        try:
            roll_back_edit(window, source, edit.text,
                           prior_dirty=prior_dirty, rebuild=True)
        except Exception:
            pass
        refused = Refusal(plain_copy(outcome.message) or UNCHANGED,
                          UNCHANGED)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_split_body(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_split_body_dialog import (
            open_split_body_dialog,
        )
        open_split_body_dialog(window)
    return _run


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL', 'FIELD_BODY', 'FIELD_NAME', 'FIELD_OFFSET',
    'FIELD_SIDES', 'KEY_SPLIT_BODY', 'NEED_BODY', 'NEED_BOTH_SIDES',
    'NEED_ONE', 'NEED_RUN', 'NOT_NUMBER', 'NO_PART', 'PLANES',
    'PLANE_MISSES', 'PLANE_ORDER', 'SAME_SIDES', 'SIDE_TAKEN',
    'SPLIT_BODY_KEYWORDS', 'SplitBodySpec', 'TITLE_SPLIT_BODY',
    'UNCHANGED', 'apply_split_body', 'apply_split_body_to_window',
    'bind_split_body', 'build_refusal', 'duplicate_name_note',
    'format_split_body_call', 'live_body_names', 'plain_copy',
    'preflight_split_body', 'seed_body_index', 'split_body_command_enabled',
    'split_body_disabled_reason', 'validate_split_body_input',
    'window_unit',
)
