"""
kenforma.ui.product_vent
========================
Ctrl+K Vent… — source adapter. No Qt.

Authors one ``part.vent`` on a closed sketch through the existing
``_replace_feature_source`` / ``run_after_edit`` seams. Preview
never cuts the live Part; preflight runs on ``copy.deepcopy`` of
the evaluated Part. The profile combo seeds from the real
``window.selection`` (a :class:`~kenforma.ui.selection.FaceSelection`)
by mapping a selected face, edge, or sketch name in the real
``window.selection`` to the sketch that sits on it, including a
non-first listed sketch. An overlay / tree sketch pick is read
from the viewport overlay, not from helper stubs such as
``_selected_face_identifier``. An unresolvable live selection
does not fall back to the first listed sketch.
"""

from __future__ import annotations

import copy
import keyword
import math
import re
from dataclasses import dataclass
from typing import Optional

from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    normalize_numeric_text,
)
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_length_name,
    current_source,
    document_length_unit,
    list_sketches,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_VENT = 'vent'
TITLE_VENT = 'Vent…'
VENT_KEYWORDS = (
    'vent', 'grille', 'grill', 'slat', 'rib', 'spar', 'fastening',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_SKETCH = 'Select a closed sketch profile for the vent.'
NEED_PART = 'Run the part first.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
BAD_BOUNDARY = 'Boundary must be a positive length in {length_unit}.'
BAD_DEPTH = 'Depth must be a positive length in {length_unit}.'
BAD_RIBS = 'Ribs must be a non-negative integer (for example 2).'
BAD_SPARS = 'Spars must be a non-negative integer (for example 2).'
BOUNDARY_FILLS = (
    'The vent boundary fills the sketch — the opening vanished.'
)
SLATS_FILL_RIBS = (
    'The vent ribs fill the opening; reduce the count or the '
    'boundary width.'
)
SLATS_FILL_SPARS = (
    'The vent spars fill the opening; reduce the count or the '
    'boundary width.'
)
OFF_FACE = 'The vent is off the face.'
PARTLY_OFF = 'The vent is partly off the face.'
OPEN_PROFILE = 'The vent needs a closed sketch profile.'
OPEN_LOOP = "{name} isn't a closed loop."
NO_BODY = (
    'The vent needs a solid to cut. Add a body before this feature.'
)
INVALID_FEATURE_NAME = 'A feature name must be a Python identifier.'
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."

DEFAULT_RIBS = 2
DEFAULT_SPARS = 2
_SEED_MM = ('2', '2', '2', '8')
_SEED_INCH = ('0.08', '2', '2', '0.3')

_KERNEL_PREFIX = re.compile(r'^Part\.vent(?::|\([^)]*\))\s*', re.I)
_NAME_PREFIX = re.compile(r"^'[^']+':\s*vent\s+", re.I)
_EDGE_SUFFIX = re.compile(r'\.(?:edge_|e|vertex_)(\d+)$', re.I)
_ERROR_CODE = re.compile(
    r'\b(NO_SKETCH|OPEN_PROFILE|NONPOSITIVE_BOUNDARY|NONPOSITIVE_DEPTH|'
    r'COUNT_NOT_INT|COUNT_NEGATIVE|BOUNDARY_TOO_WIDE|SLATS_FILL|'
    r'OFF_FACE|PARTLY_OFF|NO_OCC|NO_BODY)\b'
)

_CONSUMING_KINDS = frozenset((
    'extrude', 'cut', 'revolve', 'sweep', 'loft', 'helix',
))


@dataclass(frozen=True)
class VentSketchOption:
    """One closed sketch the Vent dialog can bind."""

    token: str
    name: str
    source_face: str = ''


@dataclass(frozen=True)
class VentSpec:
    """What Ctrl+K Vent… will write."""

    sketch_token: str
    sketch_name: str
    boundary: float
    ribs: int
    spars: int
    depth: float
    name: str = ''
    length_unit: str = 'mm'


def length_unit_label(unit: str) -> str:
    key = (unit or 'mm').strip().lower()
    if key in ('in', 'inch'):
        return 'inch'
    if key in ('m', 'meter'):
        return 'm'
    return key or 'mm'


def bad_boundary_message(length_unit: str) -> str:
    return BAD_BOUNDARY.format(length_unit=length_unit_label(length_unit))


def bad_depth_message(length_unit: str) -> str:
    return BAD_DEPTH.format(length_unit=length_unit_label(length_unit))


def open_loop_message(name: str) -> str:
    token = str(name or '').strip()
    if not token:
        return OPEN_PROFILE
    return OPEN_LOOP.format(name=token)


def echo_number_text(text) -> str:
    return ('' if text is None else str(text)).strip()


def seed_size_texts(length_unit: str) -> tuple[str, str, str, str]:
    """Default boundary, ribs, spars, depth field texts."""
    key = length_unit_label(length_unit)
    if key == 'inch':
        return _SEED_INCH
    from kenforma.ui._unit_seed import mm_seed_texts
    return mm_seed_texts(_SEED_MM, length_unit, counts=(1, 2))


def _part_features(part):
    if part is None:
        return ()
    features = getattr(part, 'features', None)
    if features is None:
        features = getattr(part, '_features', ()) or ()
    return features or ()


def list_vent_sketches(source: str = '', part=None) -> tuple[VentSketchOption, ...]:
    """Closed sketches that are not already an extrude/cut/revolve profile."""
    used = set()
    live = {}
    for feature in _part_features(part):
        kind = str(getattr(feature, 'kind', '') or '')
        params = getattr(feature, 'params', None) or {}
        if kind in _CONSUMING_KINDS:
            sketch = params.get('sketch')
            if isinstance(sketch, str) and sketch.strip():
                used.add(sketch.strip())
        if kind != 'sketch':
            continue
        name = str(getattr(feature, 'name', '') or '').strip()
        function = str(params.get('function') or '').strip()
        token = function or name
        if not token:
            continue
        plane = params.get('plane_obj')
        face = str(getattr(plane, 'source_face', '') or '').strip()
        if not face:
            face = str(getattr(plane, 'source_id', '') or '').strip()
        sketch = params.get('sketch')
        if sketch is None:
            continue
        if not _sketch_profile_is_closed(sketch):
            continue
        live[token] = VentSketchOption(
            token=token, name=name or token, source_face=face)
        if name and name != token:
            live[name] = live[token]

    rows = []
    seen = set()
    if source:
        for option in list_sketches(source, part) or ():
            token = str(getattr(option, 'token', '') or '').strip()
            name = str(getattr(option, 'name', '') or token).strip()
            if not token or token in used or name in used:
                continue
            if token in seen or name in seen:
                continue
            live_row = live.get(token) or live.get(name)
            if part is not None and live_row is None:
                continue
            face = live_row.source_face if live_row is not None else ''
            rows.append(VentSketchOption(
                token=token,
                name=(live_row.name if live_row is not None else name) or token,
                source_face=face,
            ))
            seen.add(token)
            if name:
                seen.add(name)
        return tuple(rows)

    for token, row in live.items():
        if token in used or row.name in used:
            continue
        if row.token in seen or row.name in seen:
            continue
        rows.append(row)
        seen.add(row.token)
        if row.name:
            seen.add(row.name)
    return tuple(rows)


def selected_face_identifiers(window) -> tuple[str, ...]:
    """Identifiers from the real ``window.selection``, oldest first.

    Prefers ``selection.latest`` as the last entry so a last-match
    seed lands on the most recently picked face. Does not read
    ``_selected_face_identifier`` or ``_selected_sketch_name``.
    """
    if window is None:
        return ()
    sel = getattr(window, 'selection', None)
    if sel is None:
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


def _face_ident(key) -> str:
    if key is None:
        return ''
    if isinstance(key, (tuple, list)) and len(key) >= 2:
        return str(key[1] or '').strip()
    ident = getattr(key, 'identifier', None)
    if ident:
        return str(ident).strip()
    text = str(key).strip()
    return text


def owning_face_identifier(ident: str) -> str:
    """Map ``PadB.top.e0`` / ``PadB.top.edge_0`` to ``PadB.top``."""
    text = str(ident or '').strip()
    if not text:
        return ''
    try:
        from kenforma.geometry.rounding_select import parse_edge_identifier
    except ImportError:                            # pragma: no cover
        def parse_edge_identifier(_ident):
            return None
    parsed = parse_edge_identifier(text)
    if parsed:
        return str(parsed[0] or '').strip()
    match = _EDGE_SUFFIX.search(text)
    if match:
        return text[:match.start()]
    return text


def _sketch_profile_is_closed(sketch) -> bool:
    if sketch is None:
        return False
    from kenforma.part.rib import sketch_is_closed_rib_profile
    return bool(sketch_is_closed_rib_profile(sketch))


def _feature_sketch(part, token: str):
    ident = str(token or '').strip()
    if not ident:
        return None
    for feature in _part_features(part):
        if str(getattr(feature, 'kind', '') or '') != 'sketch':
            continue
        params = getattr(feature, 'params', None) or {}
        name = str(getattr(feature, 'name', '') or '').strip()
        function = str(params.get('function') or '').strip()
        if ident in (name, function):
            return params.get('sketch')
    return None


def sketch_is_open_loop(part, token: str) -> bool:
    sketch = _feature_sketch(part, token)
    if sketch is None:
        return False
    return not _sketch_profile_is_closed(sketch)


def _overlay_sketch_names(window) -> tuple[str, ...]:
    """Sketch names highlighted on the overlay / tree, not helper stubs."""
    if window is None:
        return ()
    names = []
    viewport = getattr(window, '_viewport', None)
    overlay = None
    getter = getattr(viewport, '_sketch_overlay', None)
    if callable(getter):
        try:
            overlay = getter()
        except Exception:
            overlay = None
    if overlay is None:
        overlay = getattr(viewport, 'overlay', None)
    selected = getattr(overlay, '_selected_sketches', None) or ()
    try:
        items = list(selected)
    except TypeError:
        items = []
    for item in items:
        text = str(item or '').strip()
        if text:
            names.append(text)
    fn = getattr(window, '_viewport_selected_sketch_nodes', None)
    if callable(fn):
        try:
            nodes = fn()
        except Exception:
            nodes = None
        if nodes is not None and not isinstance(nodes, Refusal):
            try:
                rows = list(nodes)
            except TypeError:
                rows = []
            for node in rows:
                text = str(
                    getattr(node, 'name', '')
                    or getattr(node, 'token', '')
                    or node
                    or ''
                ).strip()
                if text:
                    names.append(text)
    seen = set()
    out = []
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        out.append(name)
    return tuple(out)


def _match_sketch_option(
    options: tuple[VentSketchOption, ...], ident: str,
) -> Optional[VentSketchOption]:
    text = str(ident or '').strip()
    if not text:
        return None
    face = owning_face_identifier(text)
    chosen = None
    for option in options:
        if option.token == text or option.name == text:
            return option
        if face and (option.token == face or option.name == face):
            return option
        if option.source_face == text or (face and option.source_face == face):
            chosen = option
    return chosen


def seed_sketch_option(
    options: tuple[VentSketchOption, ...],
    window=None,
    *,
    selected: str = '',
) -> Optional[VentSketchOption]:
    """Listed sketch for the live selection, else the first if none.

    A selected sketch name, face, or edge in the real
    ``window.selection`` maps to its profile, including a non-first
    listed sketch. An overlay / tree sketch pick is used when
    FaceSelection is empty. Helper stubs are not the seed path.
    A live selection that does not resolve returns None — no silent
    fallback to the first listed sketch.
    """
    if not options:
        return None
    picked = str(selected or '').strip()
    if picked:
        return _match_sketch_option(options, picked)
    idents = list(selected_face_identifiers(window))
    live = bool(idents)
    if not idents:
        idents = list(_overlay_sketch_names(window))
        live = bool(idents)
    chosen = None
    for ident in idents:
        option = _match_sketch_option(options, ident)
        if option is not None:
            chosen = option
    if chosen is not None:
        return chosen
    if live:
        return None
    return options[0]


def selection_seed_idents(window) -> tuple[str, ...]:
    """Live seed identifiers: FaceSelection, else overlay / tree."""
    idents = list(selected_face_identifiers(window))
    if idents:
        return tuple(idents)
    return _overlay_sketch_names(window)


def seed_open_loop_message(window, part=None) -> str:
    """Plain copy when the live selection is an open sketch."""
    for ident in selection_seed_idents(window):
        if sketch_is_open_loop(part, ident):
            return open_loop_message(ident)
    return ''


def seed_sketch_token(part, window=None, source: str = '', selected: str = '') -> str:
    options = list_vent_sketches(source, part)
    option = seed_sketch_option(options, window, selected=selected)
    return option.token if option is not None else ''


def vent_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_PART
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    source = current_source(window) if window is not None else ''
    if part is None or not list_vent_sketches(source, part):
        return NEED_SKETCH if part is not None else NEED_PART
    return ''


def vent_command_enabled(window) -> bool:
    return not vent_disabled_reason(window)


def vent_name_error(name, part=None) -> str:
    proposed = '' if name is None else str(name)
    if proposed.strip().lower() == 'part':
        return RESERVED_FEATURE_NAME
    message = feature_name_message(
        names_in_use(part), proposed, allow_blank=True,
    )
    if message:
        return plain_error_text(message)
    return ''


def parse_length_text(
    text,
    *,
    positive: bool,
    empty_ok: bool,
    bad_message: str,
) -> tuple[Optional[float], str]:
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        if empty_ok:
            return None, ''
        return None, bad_message
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    value = None
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        parsed = None
    if parsed is not None and math.isfinite(parsed):
        value = parsed
    if value is not None:
        if positive and value <= 0.0:
            return None, bad_message
        return value, ''
    return None, bad_message


def parse_count_text(text, *, bad_message: str) -> tuple[Optional[int], str]:
    original = '' if text is None else str(text)
    raw = echo_number_text(original)
    if not raw:
        return None, bad_message
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    if raw in ('True', 'False') or not re.fullmatch(r'[+-]?\d+', raw):
        return None, bad_message
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None, bad_message
    if value < 0:
        return None, bad_message
    return value, ''


_CODE_TO_PLAIN = {
    'NO_SKETCH': NEED_SKETCH,
    'OPEN_PROFILE': OPEN_PROFILE,
    'NONPOSITIVE_BOUNDARY': bad_boundary_message('mm'),
    'NONPOSITIVE_DEPTH': bad_depth_message('mm'),
    'COUNT_NOT_INT': BAD_RIBS,
    'COUNT_NEGATIVE': BAD_RIBS,
    'BOUNDARY_TOO_WIDE': BOUNDARY_FILLS,
    'SLATS_FILL': SLATS_FILL_RIBS,
    'OFF_FACE': OFF_FACE,
    'PARTLY_OFF': PARTLY_OFF,
    'NO_OCC': UNCHANGED,
    'NO_BODY': NO_BODY,
}


def plain_error_text(text: str, *, length_unit: str = 'mm') -> str:
    """Strip kernel prefixes and error-code tokens from a note."""
    raw = '' if text is None else str(text).strip()
    if not raw:
        return UNCHANGED
    raw = _KERNEL_PREFIX.sub('', raw).strip() or raw
    raw = _NAME_PREFIX.sub('', raw).strip() or raw
    if raw in _CODE_TO_PLAIN:
        if raw == 'NONPOSITIVE_BOUNDARY':
            return bad_boundary_message(length_unit)
        if raw == 'NONPOSITIVE_DEPTH':
            return bad_depth_message(length_unit)
        return _CODE_TO_PLAIN[raw]
    raw = _ERROR_CODE.sub(
        lambda m: _CODE_TO_PLAIN.get(m.group(1), ''), raw).strip()
    raw = _KERNEL_PREFIX.sub('', raw).strip() or raw
    raw = _NAME_PREFIX.sub('', raw).strip() or raw
    if raw.startswith('Part.vent'):
        raw = raw.split(':', 1)[-1].strip() or raw
    lowered = raw.lower()
    if 'pythonocc-core is required' in lowered:
        return UNCHANGED
    if 'needs a solid to cut' in lowered:
        return NO_BODY
    if 'boundary fills the sketch' in lowered or 'opening vanished' in lowered:
        return BOUNDARY_FILLS
    if 'ribs fill the opening' in lowered:
        return SLATS_FILL_RIBS
    if 'spars fill the opening' in lowered:
        return SLATS_FILL_SPARS
    if 'partly off the face' in lowered:
        return PARTLY_OFF
    if 'off the face' in lowered:
        return OFF_FACE
    if raw in (NEED_SKETCH, OPEN_PROFILE):
        return raw
    if "isn't a closed loop" in lowered:
        return raw
    if 'closed sketch profile' in lowered:
        return NEED_SKETCH if 'sketch=...' in lowered else OPEN_PROFILE
    if 'positive frame width' in lowered:
        return bad_boundary_message(length_unit)
    if 'positive depth' in lowered:
        return bad_depth_message(length_unit)
    if 'non-negative integer count' in lowered:
        if 'spars' in lowered:
            return BAD_SPARS
        return BAD_RIBS
    return raw or UNCHANGED


def vent_refusal_strings(length_unit: str = 'mm') -> tuple[str, ...]:
    """Every live and apply refusal string the dialog can show."""
    from kenforma.ui._numeric_text import decimal_comma_hint as _hint
    comma = _hint('2,5') or 'Use a point for decimals: 2.5, not 2,5.'
    return (
        ASSEMBLY_REFUSAL,
        UNCHANGED,
        NEED_SKETCH,
        NEED_PART,
        RESERVED_FEATURE_NAME,
        INVALID_FEATURE_NAME,
        comma,
        BAD_RIBS,
        BAD_SPARS,
        bad_boundary_message(length_unit),
        bad_depth_message(length_unit),
        BOUNDARY_FILLS,
        SLATS_FILL_RIBS,
        SLATS_FILL_SPARS,
        OFF_FACE,
        PARTLY_OFF,
        OPEN_PROFILE,
        open_loop_message('grilleC'),
        NO_BODY,
    )


def validate_vent_input(
    *,
    sketch_token: str,
    sketch_name: str = '',
    boundary_text: str,
    ribs_text: str,
    spars_text: str,
    depth_text: str,
    name: str = '',
    length_unit: str = 'mm',
    part=None,
    source: str = '',
) -> tuple[Optional[VentSpec], str, str]:
    options = list_vent_sketches(source, part)
    token = str(sketch_token or '').strip()
    names = {row.token: row for row in options}
    names.update({row.name: row for row in options})
    if token and sketch_is_open_loop(part, token):
        return None, open_loop_message(token), 'profile'
    if not token or (options and token not in names):
        return None, NEED_SKETCH, 'profile'
    option = names.get(token)
    unit = length_unit or 'mm'
    boundary, boundary_error = parse_length_text(
        boundary_text, positive=True, empty_ok=False,
        bad_message=bad_boundary_message(unit),
    )
    if boundary_error:
        return None, boundary_error, 'boundary'
    depth, depth_error = parse_length_text(
        depth_text, positive=True, empty_ok=False,
        bad_message=bad_depth_message(unit),
    )
    if depth_error:
        return None, depth_error, 'depth'
    ribs, ribs_error = parse_count_text(ribs_text, bad_message=BAD_RIBS)
    if ribs_error:
        return None, ribs_error, 'ribs'
    spars, spars_error = parse_count_text(spars_text, bad_message=BAD_SPARS)
    if spars_error:
        return None, spars_error, 'spars'
    clash = vent_name_error(name, part)
    if clash:
        return None, clash, 'name'
    spec = VentSpec(
        sketch_token=option.token if option is not None else token,
        sketch_name=(option.name if option is not None else (sketch_name or token)),
        boundary=float(boundary),
        ribs=int(ribs),
        spars=int(spars),
        depth=float(depth),
        name=str(name or '').strip(),
        length_unit=unit,
    )
    if part is not None:
        pre = preflight_vent(part, spec)
        if pre:
            return None, pre, 'spec'
    return spec, '', ''


def preflight_vent(part, spec: VentSpec) -> str:
    """Run the exact ``Part.vent`` on a deepcopy. Empty when safe."""
    if part is None or spec is None:
        return UNCHANGED
    token = str(spec.sketch_token or spec.sketch_name or '').strip()
    if sketch_is_open_loop(part, token):
        return open_loop_message(token)
    try:
        clone = copy.deepcopy(part)
        _call_vent_on_part(clone, spec)
    except Exception as exc:
        return _map_kernel_preflight(spec, _exception_message(exc))
    return ''


def format_vent_call(
    spec: VentSpec,
    *,
    host: str = 'part',
    length_unit: str = '',
) -> str:
    """One ``part.vent`` statement.

    The sketch is the function token when it is a legal identifier.
    ``boundary``, ``ribs``, ``spars``, and ``depth`` are positional.
    ``name=`` only when set.
    """
    unit = _unit_expr(length_unit or spec.length_unit)
    token = str(spec.sketch_token or '').strip()
    if token.isidentifier() and not keyword.iskeyword(token):
        sketch = token
    else:
        sketch = repr(token)
    parts = [
        sketch,
        f'{_format_magnitude(spec.boundary)} * {unit}',
        str(int(spec.ribs)),
        str(int(spec.spars)),
        f'{_format_magnitude(spec.depth)} * {unit}',
    ]
    if spec.name:
        parts.append(f'name={spec.name!r}')
    return f'{host}.vent({", ".join(parts)})'


def apply_vent(
    source: str,
    spec: VentSpec,
    *,
    part=None,
    geometry: bool = True,
) -> 'SourceEdit | Refusal':
    original = source
    check, error, _field = validate_vent_input(
        sketch_token=spec.sketch_token,
        sketch_name=spec.sketch_name,
        boundary_text=_format_magnitude(spec.boundary),
        ribs_text=str(int(spec.ribs)),
        spars_text=str(int(spec.spars)),
        depth_text=_format_magnitude(spec.depth),
        name=spec.name,
        length_unit=spec.length_unit,
        part=part,
        source=original,
    )
    if error or check is None:
        return _refuse(error, length_unit=spec.length_unit)
    if geometry:
        pre = preflight_vent(part, check)
        if pre:
            return _refuse(pre, length_unit=spec.length_unit)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NEED_PART)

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

    block = format_vent_call(check, host=owner, length_unit=length_expr)
    lines = source.split('\n')
    after = len(lines)
    while after > 0 and not lines[after - 1].strip():
        after -= 1
    if after <= 0:
        after = _last_part_line(tree, owner)
        if after <= 0:
            return Refusal(NEED_PART)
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
        summary='Vent grille',
        base=original,
    )


def apply_vent_to_window(
    window, spec: VentSpec, *, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_vent(source, spec, part=part, geometry=geometry)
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


def bind_vent(window):
    def _run():
        from kenforma.ui.product_vent_dialog import open_vent_dialog
        open_vent_dialog(window)
    return _run


def _unit_expr(length_unit: str) -> str:
    return _canonical_length_name(length_unit or 'mm')


def _format_magnitude(value) -> str:
    number = float(value)
    if number.is_integer() and abs(number) < 1e12:
        return str(int(number))
    return f'{number:.10g}'


def _sketch_object(part, spec: VentSpec):
    token = str(spec.sketch_token or '').strip()
    name = str(spec.sketch_name or '').strip()
    for feature in _part_features(part):
        if str(getattr(feature, 'kind', '') or '') != 'sketch':
            continue
        params = getattr(feature, 'params', None) or {}
        feat_name = str(getattr(feature, 'name', '') or '').strip()
        function = str(params.get('function') or '').strip()
        if token and token not in (feat_name, function):
            if name and name not in (feat_name, function):
                continue
            if not name:
                continue
        elif not token and name and name not in (feat_name, function):
            continue
        sketch = params.get('sketch')
        if sketch is not None:
            return sketch
    return None


def _call_vent_on_part(part, spec: VentSpec) -> None:
    from kenforma.units import cm, inch, meter, mm
    mapping = {
        'mm': mm, 'inch': inch, 'in': inch, 'cm': cm,
        'm': meter, 'meter': meter,
    }
    qty = mapping.get(spec.length_unit or 'mm', mm)
    sketch = _sketch_object(part, spec)
    if sketch is None:
        raise TypeError(NEED_SKETCH)
    kwargs = {}
    if (spec.name or '').strip():
        kwargs['name'] = spec.name.strip()
    part.vent(
        sketch,
        float(spec.boundary) * qty,
        int(spec.ribs),
        int(spec.spars),
        float(spec.depth) * qty,
        **kwargs,
    )


def _exception_message(exc) -> str:
    return '' if exc is None else str(exc).strip()


def _map_kernel_preflight(spec: VentSpec, text: str) -> str:
    return plain_error_text(text, length_unit=spec.length_unit or 'mm')


def _refuse(message: str, *, length_unit: str = 'mm') -> Refusal:
    return Refusal(plain_error_text(message, length_unit=length_unit) or UNCHANGED)


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(plain_error_text(str(refused)))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'BAD_BOUNDARY',
    'BAD_DEPTH',
    'BAD_RIBS',
    'BAD_SPARS',
    'BOUNDARY_FILLS',
    'DEFAULT_RIBS',
    'DEFAULT_SPARS',
    'INVALID_FEATURE_NAME',
    'KEY_VENT',
    'NEED_PART',
    'NEED_SKETCH',
    'OFF_FACE',
    'OPEN_LOOP',
    'OPEN_PROFILE',
    'PARTLY_OFF',
    'RESERVED_FEATURE_NAME',
    'SLATS_FILL_RIBS',
    'SLATS_FILL_SPARS',
    'TITLE_VENT',
    'UNCHANGED',
    'VENT_KEYWORDS',
    'VentSketchOption',
    'VentSpec',
    'apply_vent',
    'apply_vent_to_window',
    'bad_boundary_message',
    'bad_depth_message',
    'bind_vent',
    'echo_number_text',
    'format_vent_call',
    'list_vent_sketches',
    'open_loop_message',
    'owning_face_identifier',
    'parse_count_text',
    'parse_length_text',
    'plain_error_text',
    'preflight_vent',
    'seed_size_texts',
    'seed_open_loop_message',
    'seed_sketch_option',
    'seed_sketch_token',
    'selection_seed_idents',
    'sketch_is_open_loop',
    'selected_face_identifiers',
    'validate_vent_input',
    'vent_command_enabled',
    'vent_disabled_reason',
    'vent_refusal_strings',
)
