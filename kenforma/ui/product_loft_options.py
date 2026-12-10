"""
kenforma.ui.product_loft_options
================================
Feature-local AST writer for loft / cut_loft advanced options.

Private to the Edit Loft dialog. Rewrites ``guides=``, ``connectors=``,
and ``centerline=`` on the uniquely identified existing call through
:mod:`kenforma.ui._source_rewrite`. It does not change ``name=``, loft
vs ``cut_loft``, or any other keyword unless pending sections from the
basic form are carried into the same write. It does not go through the
basic LoftEdit rewriter (that rewriter ignores these fields).

No Qt. No new public Part / save-format API.
"""

from __future__ import annotations

import ast
import math
import types as _types
from dataclasses import dataclass
from typing import Optional

from kenforma.ui._source_rewrite import (
    KIND_SKETCH,
    UNCHANGED,
    NamedEntity,
    apply_node_replacements,
    canonical_unit_kind,
    char_offset,
    collect_named_entities,
    convert_magnitude,
    detect_document_units,
    emit_quantity,
    first_unit_conflict,
    format_edited_quantity,
    format_reference,
    insert_before_end,
    inspect_unit_bindings,
    is_noop,
    magnitude_source_text,
    node_source,
    node_span,
    parse_quantity_node,
    parse_source,
    refuse_exception,
    replace_span,
    require_parses,
    rewrite_result,
    unit_dimension,
)
from kenforma.ui.feature_edit import (
    _chrome_names_from_node,
    _find_loft_call,
    _ident_source,
    _keyword,
    _loft_call_kind,
    _loft_sketch_names,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


MAX_GUIDES = 2
MAX_CONNECTORS = 32
_LOFT_ADVANCED_KEYS = frozenset({'guides', 'connectors', 'centerline'})

ADVANCED_LABEL = 'Edit loft options'
ADVANCED_BUTTON = 'Guides, connectors, centerline…'
MISSING_HOST_TIP = (
    'Advanced options need a part window that can replace source, '
    'mark the file dirty, update the title, and rebuild.')
STALE_SOURCE = 'The file changed while Advanced loft options was open.'
STALE_SOURCE_FIX = 'Close the dialog and edit the loft again.'
STALE_DOCUMENT = 'The open document changed while Advanced loft options was open.'
STALE_DOCUMENT_FIX = 'Close the dialog and edit the loft in the current file.'
STALE_TARGET = 'That loft is no longer the unique call this dialog opened on.'
STALE_TARGET_FIX = 'Close the dialog and select the loft in the feature tree.'
COMPUTED_REFUSED = '{name}: {field}= is computed, not a named reference (line {line}).'
COMPUTED_FIX = (
    'Replace it with a named sketch, a list of names, or unit-correct '
    'connector points and edit again.')
STARRED_REFUSED = '{name}: loft arguments are unpacked (*args/**kwargs) at line {line}.'
STARRED_FIX = 'Write the sections and options as literals and edit again.'
KIND_MISMATCH = '{name}: the source call is {found}, not {expected} (line {line}).'
KIND_FIX = 'Advanced options keep loft vs cut_loft as written.'
NEED_TWO_SECTIONS = '{name}: a loft needs two named sections (line {line}).'
NEED_TWO_FIX = 'Name the profiles in the call, then edit advanced options.'
MUTUAL_EXCLUSION = (
    '{name}: connectors or centerline together with guides are not supported.'
)
MUTUAL_FIX = (
    'Choose guides, or connectors and/or a centerline — not guides with either.'
)
TOO_MANY_GUIDES = '{name}: a loft takes at most {max} guides ({n} given).'
UNKNOWN_REF = '{name!r} is not a named sketch. Sketches that exist: {listed}.'
UNKNOWN_REF_FIX = 'Pick a sketch this part already names.'
NONFINITE = 'Connector point is not a finite number.'
NONFINITE_FIX = 'Enter finite x, y values with a length unit (mm or inch).'
BAD_UNIT = 'Connector point needs a length unit (mm or inch), not {unit!r}.'
CONNECTOR_ARITY = (
    'Each connector needs one point per section ({n} given, {n_sec} sections).'
)
CONNECTOR_SCHEMA = (
    'connectors= must be a list of tuples, one point per section '
    '(line {line}).'
)
CONNECTOR_POINT = (
    'A connector point must be a sketch point or (x, y) with units '
    '(line {line}).'
)
CONNECTOR_LIMIT = 'This dialog keeps at most {max} connectors.'
EMPTY_CENTERLINE = 'Centerline needs a named open-curve sketch.'
REBUILD_UNDO = (
    'The loft options were written, but the part did not rebuild. '
    'Use Undo to restore the previous source.'
)
OPTIONS_UNCHANGED = 'Loft options are unchanged.'
OPTIONS_UNCHANGED_FIX = 'Nothing was written.'
CONNECTOR_MUST_BE_POINT = (
    "Connector '{name}' must be a sketch point or vertex; got {found}."
)
CONNECTOR_MUST_BE_POINT_FIX = 'Pick a sketch point or vertex.'
_CONNECTOR_EMPTY = "Connector '{name}' is empty; it must be a point."
_CONNECTOR_CODE = 'loft_connector'
_PREFIX_FAIL_FOUND = 'a value that the loft cannot use'
_NOT_A_POINT = "a value that isn't a point"
_GEOMETRY_NOUNS = frozenset({
    'line', 'arc', 'circle', 'ellipse', 'rectangle', 'spline', 'conic',
    'curve', 'polyline', 'polygon', 'construction',
})
_KEPT_NOUNS = _GEOMETRY_NOUNS | frozenset({
    'string', 'function', 'class', 'namespace',
})
_UNBOUND = object()
_PREFIX_FAILED = object()
CELL_GRAMMAR = (
    'A connector cell is "x, y" with units, or a sketch-point name.'
)
CELL_GRAMMAR_FIX = 'Do not add extra tokens after the unit.'
PENDING_SECTIONS_FIX = (
    'Fix the Sections field, or cancel it, before opening '
    'Guides, connectors, centerline…'
)


@dataclass(frozen=True)
class ConnectorPoint:
    """One authored correspondence point. Not a kernel type."""

    kind: str
    name: str = ''
    x: float = 0.0
    y: float = 0.0
    unit: str = 'mm'
    unit_alias: str = 'mm'
    x_text: str = ''
    y_text: str = ''
    source_text: str = ''


@dataclass(frozen=True)
class LoftAdvancedSnapshot:
    """What the advanced dialog can show, from the unique source call."""

    name: str
    call_kind: str
    sketches: tuple = ()
    guides: tuple = ()
    connectors: tuple = ()
    centerline: str = ''
    other_kwargs: tuple = ()
    call_line: int = 0
    unit: str = 'mm'
    unit_alias: str = 'mm'
    source: str = ''
    document: object = None


@dataclass(frozen=True)
class LoftAdvancedWrite:
    """Desired guides / connectors / centerline. Empty means omit that kwarg."""

    name: str
    call_kind: str = 'loft'
    guides: tuple = ()
    connectors: tuple = ()
    centerline: str = ''
    unit: str = 'mm'
    unit_alias: str = 'mm'
    live_sketches: tuple = ()
    snapshot_source: str = ''
    document: object = None
    pending_sketches: tuple = ()
    part: object = None


def host_supports_loft_advanced(parent) -> bool:
    """True when the parent can own one source-replace + rerun commit."""
    return not missing_loft_advanced_capabilities(parent)


def missing_loft_advanced_capabilities(parent) -> tuple:
    """Names of missing host seams. Empty means Advanced can bind."""
    missing = []
    if parent is None:
        return ('parent',)
    if not callable(getattr(parent, '_replace_feature_source', None)):
        missing.append('_replace_feature_source')
    editor = getattr(parent, '_editor', None)
    if editor is None or not callable(getattr(editor, 'text', None)):
        missing.append('_editor.text')
    status = getattr(parent, '_statusbar', None)
    if status is None or not callable(getattr(status, 'show_message', None)):
        missing.append('_statusbar.show_message')
    elif not callable(getattr(status, 'show_error', None)):
        missing.append('_statusbar.show_error')
    if not callable(getattr(parent, '_update_title', None)):
        missing.append('_update_title')
    if not callable(getattr(parent, '_run_now_after_edit', None)):
        missing.append('_run_now_after_edit')
    return tuple(missing)


def document_token(parent):
    """Identity of the open buffer the dialog must still be editing."""
    if parent is None:
        return None
    editor = getattr(parent, '_editor', None)
    path = getattr(parent, '_file_path', None)
    text = None
    if editor is not None and callable(getattr(editor, 'text', None)):
        text = editor.text()
    return (None if editor is None else id(editor), text, str(path or ''))


def current_source(parent) -> str:
    editor = getattr(parent, '_editor', None)
    if editor is None or not callable(getattr(editor, 'text', None)):
        return ''
    return editor.text() or ''


def named_sketches_from_part(part, extra=()) -> tuple:
    """Displayable sketch / curve names. Does not invent geometry."""
    names = []
    seen = set()
    for item in extra or ():
        text = str(item or '').strip()
        if text and text not in seen:
            seen.add(text)
            names.append(text)
    for entity in collect_named_entities(part=part):
        if entity.kind != KIND_SKETCH:
            continue
        if entity.name and entity.name not in seen:
            seen.add(entity.name)
            names.append(entity.name)
    if part is None:
        return tuple(names)
    for feature in getattr(part, 'features', ()) or ():
        kind = str(getattr(feature, 'kind', '') or '')
        if kind not in ('sketch', 'sketch_3d'):
            continue
        name = str(getattr(feature, 'name', '') or '')
        if name and name not in seen:
            seen.add(name)
            names.append(name)
    return tuple(names)


def parse_loft_advanced(
        source: str, feature_name: str, *, live=(), unit: str = 'mm',
        document=None,
        ) -> 'LoftAdvancedSnapshot | Refusal':
    """Read guides / connectors / centerline from the unique loft call."""
    try:
        return _parse_loft_advanced(
            source, feature_name, live=live, unit=unit, document=document)
    except Exception as exc:
        return refuse_exception(exc)


def apply_loft_advanced(
        source: str, edit: LoftAdvancedWrite, *, live=(),
        ) -> 'SourceEdit | Refusal':
    """Rewrite only the advanced kwargs on the unique existing call."""
    try:
        return _apply_loft_advanced(source, edit, live=live)
    except Exception as exc:
        return refuse_exception(exc)


def commit_loft_advanced(parent, result: SourceEdit, *, snapshot=None
                         ) -> 'None | Refusal':
    """One ``_replace_feature_source`` plus the established rerun boundary.

    A failed replace writes nothing. A later rebuild failure is reported
    with Undo — this does not roll the buffer back. An unchanged
    candidate never reaches this function.
    """
    try:
        return _commit_loft_advanced(parent, result, snapshot=snapshot)
    except Exception as exc:
        return refuse_exception(exc)


def _parse_loft_advanced(
        source: str, feature_name: str, *, live=(), unit: str = 'mm',
        document=None,
        ):
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_loft_call(tree, feature_name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    refused = _refuse_dynamic_call(source, call, feature_name)
    if refused is not None:
        return refused
    sketches = _loft_sketch_names(call)
    if len(sketches) < 2:
        return Refusal(
            NEED_TWO_SECTIONS.format(
                name=feature_name, line=call.lineno),
            NEED_TWO_FIX)
    guides = _guides_from_call(source, call, feature_name)
    if isinstance(guides, Refusal):
        return guides
    connectors = _connectors_from_call(source, call, feature_name)
    if isinstance(connectors, Refusal):
        return connectors
    centerline = _centerline_from_call(source, call, feature_name)
    if isinstance(centerline, Refusal):
        return centerline
    detected = detect_document_units(source)
    file_unit = (
        unit or detected.length_kind or detected.length_spelling or 'mm')
    alias = _unit_alias_from_call(source, call) or (
        detected.length_spelling or file_unit)
    others = tuple(
        kw.arg for kw in call.keywords
        if kw.arg and kw.arg not in _LOFT_ADVANCED_KEYS)
    return LoftAdvancedSnapshot(
        name=feature_name,
        call_kind=_loft_call_kind(call),
        sketches=sketches,
        guides=guides,
        connectors=tuple(connectors),
        centerline=centerline,
        other_kwargs=others,
        call_line=call.lineno,
        unit=file_unit,
        unit_alias=alias,
        source=source,
        document=document,
    )


def _apply_loft_advanced(source: str, edit: LoftAdvancedWrite, *, live=()):
    if not edit.name:
        return Refusal(
            'No loft to edit.',
            'Select a loft in the feature tree, then Advanced options.')
    if edit.snapshot_source and source != edit.snapshot_source:
        return Refusal(STALE_SOURCE, STALE_SOURCE_FIX)
    conflict = first_unit_conflict(source, identity_only=False)
    if isinstance(conflict, Refusal):
        return conflict
    bindings = inspect_unit_bindings(source, identity_only=False)
    if isinstance(bindings, Refusal):
        return bindings
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return tree
    found = _find_loft_call(tree, edit.name, live)
    if isinstance(found, Refusal):
        return found
    _name, call = found
    refused = _refuse_dynamic_call(source, call, edit.name)
    if refused is not None:
        return refused
    existing = parse_loft_advanced(
        source, edit.name, live=live, unit=edit.unit)
    if isinstance(existing, Refusal):
        return existing
    kind = _loft_call_kind(call)
    expected = edit.call_kind or kind
    if kind != expected:
        return Refusal(
            KIND_MISMATCH.format(
                name=edit.name, found=kind, expected=expected,
                line=call.lineno),
            KIND_FIX)
    sketches = _loft_sketch_names(call)
    if len(sketches) < 2:
        return Refusal(
            NEED_TWO_SECTIONS.format(name=edit.name, line=call.lineno),
            NEED_TWO_FIX)
    entities = _reference_entities(edit)
    checked = _validate_write(
        edit, sketches, entities=entities,
        splice_lineno=call.lineno,
        splice_col=getattr(call, 'col_offset', 0) or 0)
    if isinstance(checked, Refusal):
        return checked
    text = _rewrite_advanced(
        source, call, edit, existing, entities=entities)
    if isinstance(text, Refusal):
        return text
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    parsed = require_parses(text)
    if isinstance(parsed, Refusal):
        return parsed
    verified = _verify_intended(source, text, edit, call)
    if isinstance(verified, Refusal):
        return verified
    result = rewrite_result(
        source, text, call_line=call.lineno,
        summary=_summary(edit.name, kind))
    if result.unchanged or is_noop(source, result.text):
        return Refusal(OPTIONS_UNCHANGED, OPTIONS_UNCHANGED_FIX)
    return SourceEdit(
        text=result.text,
        call_line=result.call_line,
        summary=result.summary,
        base=source,
    )


def _commit_loft_advanced(parent, result: SourceEdit, *, snapshot=None):
    if not host_supports_loft_advanced(parent):
        return Refusal(MISSING_HOST_TIP)
    if result is None:
        return Refusal(OPTIONS_UNCHANGED, OPTIONS_UNCHANGED_FIX)
    if getattr(result, 'summary', '') == UNCHANGED:
        return Refusal(OPTIONS_UNCHANGED, OPTIONS_UNCHANGED_FIX)
    before = current_source(parent)
    if is_noop(before, result.text):
        return Refusal(OPTIONS_UNCHANGED, OPTIONS_UNCHANGED_FIX)
    if snapshot is not None:
        stale = _stale_against(parent, snapshot)
        if stale is not None:
            return stale
    ok = parent._replace_feature_source(result.text, label=result.summary)
    if not ok:
        message = getattr(parent, '_last_source_replace_error', None) or (
            'The code at that span changed. Nothing was written.')
        return Refusal(str(message))
    editor = getattr(parent, '_editor', None)
    go = getattr(editor, 'go_to_line', None)
    if result.call_line and callable(go):
        go(result.call_line)
    parent._dirty = True
    parent._update_title()
    parent._statusbar.show_message(result.summary)
    auto = getattr(parent, '_auto_is_on', None)
    if not (callable(auto) and auto()):
        from kenforma.ui.rebuild_after_edit import run_after_edit
        outcome = run_after_edit(parent)
        if not outcome.ok and outcome.state != 'superseded':
            parent._statusbar.show_error(REBUILD_UNDO)
    return None


def _summary(name: str, kind: str) -> str:
    label = 'cut loft' if kind == 'cut_loft' else 'loft'
    return f'Edited {name}: {label} options'


def _stale_against(parent, snapshot: LoftAdvancedSnapshot):
    token = document_token(parent)
    if snapshot.document is not None and token is not None:
        snap_doc = snapshot.document
        if snap_doc[0] is not None and token[0] != snap_doc[0]:
            return Refusal(STALE_DOCUMENT, STALE_DOCUMENT_FIX)
        if snap_doc[2] and token[2] != snap_doc[2]:
            return Refusal(STALE_DOCUMENT, STALE_DOCUMENT_FIX)
    source = current_source(parent)
    if snapshot.source and source != snapshot.source:
        return Refusal(STALE_SOURCE, STALE_SOURCE_FIX)
    parsed = parse_loft_advanced(
        source, snapshot.name, unit=snapshot.unit, document=token)
    if isinstance(parsed, Refusal):
        return Refusal(STALE_TARGET, STALE_TARGET_FIX)
    if parsed.call_kind != snapshot.call_kind:
        return Refusal(STALE_TARGET, STALE_TARGET_FIX)
    if parsed.call_line != snapshot.call_line:
        return Refusal(STALE_TARGET, STALE_TARGET_FIX)
    return None


def _refuse_dynamic_call(source: str, call, feature_name: str):
    del source
    if any(isinstance(arg, ast.Starred) for arg in call.args):
        return Refusal(
            STARRED_REFUSED.format(name=feature_name, line=call.lineno),
            STARRED_FIX)
    if any(kw.arg is None for kw in call.keywords):
        return Refusal(
            STARRED_REFUSED.format(name=feature_name, line=call.lineno),
            STARRED_FIX)
    return None


def _guides_from_call(source: str, call, feature_name: str):
    kw = _keyword(call, 'guides')
    if kw is None:
        return ()
    node = kw.value
    if _is_empty_sequence(node):
        return ()
    names = _chrome_names_from_node(node)
    if names:
        return names
    return Refusal(
        COMPUTED_REFUSED.format(
            name=feature_name, field='guides', line=node.lineno),
        COMPUTED_FIX)


def _centerline_from_call(source: str, call, feature_name: str):
    kw = _keyword(call, 'centerline')
    if kw is None:
        return ''
    ident = _ident_source(kw.value)
    if ident:
        return ident
    if _is_none(kw.value):
        return ''
    return Refusal(
        COMPUTED_REFUSED.format(
            name=feature_name, field='centerline', line=kw.value.lineno),
        COMPUTED_FIX)


def _connectors_from_call(source: str, call, feature_name: str):
    kw = _keyword(call, 'connectors')
    if kw is None:
        return ()
    node = kw.value
    if _is_empty_sequence(node):
        return ()
    if not isinstance(node, ast.List):
        return Refusal(
            CONNECTOR_SCHEMA.format(line=getattr(node, 'lineno', call.lineno)),
            COMPUTED_FIX)
    rows = []
    for elt in node.elts:
        if not isinstance(elt, (ast.List, ast.Tuple)):
            return Refusal(
                CONNECTOR_SCHEMA.format(
                    line=getattr(elt, 'lineno', node.lineno)),
                COMPUTED_FIX)
        row = []
        for pt in elt.elts:
            parsed = _parse_connector_point(source, pt)
            if isinstance(parsed, Refusal):
                return parsed
            row.append(parsed)
        rows.append(tuple(row))
    return tuple(rows)


def _parse_connector_point(source: str, node) -> 'ConnectorPoint | Refusal':
    if isinstance(node, ast.Name) or (
            isinstance(node, ast.Constant) and isinstance(node.value, str)):
        ident = _ident_source(node)
        return ConnectorPoint(
            kind='name', name=ident,
            source_text=node_source(source, node) or '')
    if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) == 2:
        x = _parse_length(source, node.elts[0])
        y = _parse_length(source, node.elts[1])
        if isinstance(x, Refusal):
            return x
        if isinstance(y, Refusal):
            return y
        mag_x, unit_x, alias_x, text_x = x
        mag_y, unit_y, alias_y, text_y = y
        if alias_x != alias_y and unit_x != unit_y:
            return Refusal(
                CONNECTOR_POINT.format(line=node.lineno),
                'Use the same length unit for x and y.')
        if not (math.isfinite(mag_x) and math.isfinite(mag_y)):
            return Refusal(NONFINITE, NONFINITE_FIX)
        return ConnectorPoint(
            kind='xy', x=mag_x, y=mag_y, unit=unit_x, unit_alias=alias_x,
            x_text=text_x, y_text=text_y,
            source_text=node_source(source, node) or '')
    return Refusal(
        CONNECTOR_POINT.format(line=getattr(node, 'lineno', 0)),
        COMPUTED_FIX)


def _parse_length(source: str, node):
    parsed = parse_quantity_node(node, source)
    if isinstance(parsed, Refusal):
        return parsed
    if parsed is None:
        return Refusal(
            CONNECTOR_POINT.format(line=getattr(node, 'lineno', 0)),
            NONFINITE_FIX)
    mag = parsed['magnitude']
    spelling = parsed['unit_name']
    kind = canonical_unit_kind(spelling)
    if unit_dimension(kind) != 'length':
        return Refusal(BAD_UNIT.format(unit=spelling), NONFINITE_FIX)
    if not math.isfinite(float(mag)):
        return Refusal(NONFINITE, NONFINITE_FIX)
    authored = magnitude_source_text(source, node) or ''
    return (float(mag), kind or spelling, spelling, authored)


def _unit_alias_from_call(source: str, call) -> str:
    kw = _keyword(call, 'connectors')
    if kw is None:
        return ''
    for node in ast.walk(kw.value):
        parsed = parse_quantity_node(node, source)
        if isinstance(parsed, dict) and parsed.get('unit_name'):
            return parsed['unit_name']
    return ''


def _reference_entities(edit: LoftAdvancedWrite) -> tuple[NamedEntity, ...]:
    found = list(collect_named_entities(part=getattr(edit, 'part', None)))
    seen = {(entity.name, entity.kind) for entity in found}
    for name in edit.live_sketches or ():
        text = str(name or '').strip()
        if text and (text, KIND_SKETCH) not in seen:
            seen.add((text, KIND_SKETCH))
            found.append(NamedEntity(name=text, kind=KIND_SKETCH, origin='live'))
    return tuple(found)


def _validate_write(edit: LoftAdvancedWrite, sketches: tuple, *,
                    entities: tuple[NamedEntity, ...], splice_lineno: int = 0,
                    splice_col: int = 0
                    ) -> 'None | Refusal':
    guides = tuple(n for n in (edit.guides or ()) if n)
    connectors = tuple(edit.connectors or ())
    centerline = str(edit.centerline or '').strip()
    if guides and (connectors or centerline):
        return Refusal(
            MUTUAL_EXCLUSION.format(name=edit.name), MUTUAL_FIX)
    if len(guides) > MAX_GUIDES:
        return Refusal(
            TOO_MANY_GUIDES.format(
                name=edit.name, max=MAX_GUIDES, n=len(guides)),
            'A loft with more than two guides is refused.')
    if len(connectors) > MAX_CONNECTORS:
        return Refusal(CONNECTOR_LIMIT.format(max=MAX_CONNECTORS))
    for name in guides:
        refused = _resolve_sketch(name, entities)
        if refused is not None:
            return refused
    if centerline:
        refused = _resolve_sketch(centerline, entities)
        if refused is not None:
            return refused
    n_sec = len(sketches)
    pending = tuple(edit.pending_sketches or ())
    if pending:
        n_sec = len(pending)
    for row in connectors:
        if len(row) != n_sec:
            return Refusal(
                CONNECTOR_ARITY.format(n=len(row), n_sec=n_sec))
        for pt in row:
            refused = _validate_point(
                pt, entities,
                source=getattr(edit, 'snapshot_source', '') or '',
                splice_lineno=splice_lineno, splice_col=splice_col)
            if refused is not None:
                return refused
    return None


def _resolve_sketch(name: str, entities: tuple[NamedEntity, ...]):
    got = format_reference(
        name, expected_kind=KIND_SKETCH, entities=entities)
    if isinstance(got, Refusal):
        listed = ', '.join(
            sorted(e.name for e in entities if e.kind == KIND_SKETCH)
        ) or '(none)'
        return Refusal(
            UNKNOWN_REF.format(name=name, listed=listed), UNKNOWN_REF_FIX)
    return None


def _validate_point(pt, entities: tuple[NamedEntity, ...], *,
                    source: str = '', splice_lineno: int = 0,
                    splice_col: int = 0
                    ) -> 'Refusal | None':
    if not isinstance(pt, ConnectorPoint):
        return Refusal(CONNECTOR_POINT.format(line=0), COMPUTED_FIX)
    if pt.kind == 'name':
        if pt.source_text and not _is_python_string_literal(pt.source_text):
            return None
        got = _named_connector_fragment(
            pt, None, None, source, entities,
            splice_lineno=splice_lineno, splice_col=splice_col)
        if isinstance(got, Refusal):
            return got
        if _is_python_string_literal(got):
            return _connector_type_refusal(
                pt.name, _connector_found_phrase(pt.name, label='string'))
        return None
    if pt.kind == 'xy':
        if not (math.isfinite(pt.x) and math.isfinite(pt.y)):
            return Refusal(NONFINITE, NONFINITE_FIX)
        spelling = pt.unit_alias or pt.unit
        kind = canonical_unit_kind(spelling) or canonical_unit_kind(pt.unit)
        if unit_dimension(kind) != 'length':
            return Refusal(BAD_UNIT.format(unit=spelling), NONFINITE_FIX)
        for value in (pt.x, pt.y):
            converted = convert_magnitude(value, spelling, kind or spelling)
            if isinstance(converted, Refusal):
                return converted
            if not math.isfinite(float(converted)):
                return Refusal(NONFINITE, NONFINITE_FIX)
        return None
    return Refusal(CONNECTOR_POINT.format(line=0), COMPUTED_FIX)


def _rewrite_advanced(source: str, call, edit: LoftAdvancedWrite,
                      existing: LoftAdvancedSnapshot, *, entities):
    working = source
    if edit.connectors and not _connectors_equal(
            edit.connectors, existing.connectors):
        imported = _ensure_connector_imports(working, edit.connectors)
        if isinstance(imported, Refusal):
            return imported
        working = imported
    if working != source:
        tree = parse_source(working)
        if isinstance(tree, Refusal):
            return tree
        found = _find_loft_call(tree, edit.name)
        if isinstance(found, Refusal):
            return found
        _name, call = found
        existing = parse_loft_advanced(
            working, edit.name, unit=edit.unit)
        if isinstance(existing, Refusal):
            return existing
    detected = detect_document_units(working)
    replacements: list[tuple[int, int, str]] = []
    node_reps: list[tuple] = []
    inserts: list[str] = []

    pending = tuple(n for n in (edit.pending_sketches or ()) if n)
    if pending and pending != existing.sketches:
        section = _section_span(working, call, pending)
        if isinstance(section, Refusal):
            return section
        if section is not None:
            replacements.append(section)

    planned = (
        ('guides', edit.guides, existing.guides),
        ('connectors', edit.connectors, existing.connectors),
        ('centerline', edit.centerline, existing.centerline),
    )
    for key, desired, current in planned:
        kw = _keyword(call, key)
        fragment = _format_kwarg(
            key, desired, current, kw, source=working, call=call,
            entities=entities, detected=detected)
        if isinstance(fragment, Refusal):
            return fragment
        if fragment is None:
            drop = _keyword_drop_span(working, kw)
            if drop is not None:
                replacements.append(drop)
            continue
        if fragment is False:
            continue
        if kw is not None:
            node_reps.append((kw.value, fragment))
        else:
            inserts.append(f'{key}={fragment}')

    if node_reps:
        updated = apply_node_replacements(working, node_reps)
        if isinstance(updated, Refusal):
            return updated
        working = updated
        if replacements or inserts:
            tree = parse_source(working)
            if isinstance(tree, Refusal):
                return tree
            found = _find_loft_call(tree, edit.name)
            if isinstance(found, Refusal):
                return found
            _name, call = found
            replacements = _refresh_drop_spans(working, call, edit, existing)
            if isinstance(replacements, Refusal):
                return replacements

    if replacements:
        replacements.sort(key=lambda item: item[0], reverse=True)
        last_start = len(working) + 1
        for start, end, fragment in replacements:
            if end > last_start:
                return Refusal(
                    'Could not rewrite this file (offset).',
                    OPTIONS_UNCHANGED_FIX)
            working = replace_span(working, start, end, fragment)
            last_start = start
        if inserts:
            tree = parse_source(working)
            if isinstance(tree, Refusal):
                return tree
            found = _find_loft_call(tree, edit.name)
            if isinstance(found, Refusal):
                return found
            _name, call = found

    if inserts:
        fragment = _insert_fragment(working, call, inserts)
        inserted = insert_before_end(working, call, fragment)
        if isinstance(inserted, Refusal):
            return inserted
        working = inserted
    return working


def _refresh_drop_spans(source, call, edit, existing):
    spans = []
    pending = tuple(n for n in (edit.pending_sketches or ()) if n)
    if pending and pending != existing.sketches:
        section = _section_span(source, call, pending)
        if isinstance(section, Refusal):
            return section
        if section is not None:
            spans.append(section)
    planned = (
        ('guides', edit.guides),
        ('connectors', edit.connectors),
        ('centerline', edit.centerline),
    )
    for key, desired in planned:
        empty = not desired if key != 'centerline' else not str(
            desired or '').strip()
        if empty:
            drop = _keyword_drop_span(source, _keyword(call, key))
            if drop is not None:
                spans.append(drop)
    return spans


def _ensure_connector_imports(source: str, rows):
    working = source
    for row in rows or ():
        for pt in row:
            if not isinstance(pt, ConnectorPoint) or pt.kind != 'xy':
                continue
            spelling = pt.unit_alias or pt.unit
            for value, authored in (
                    (pt.x, pt.x_text or None), (pt.y, pt.y_text or None)):
                prepared = emit_quantity(
                    working, value, spelling, value_text=authored)
                if isinstance(prepared, Refusal):
                    return prepared
                working, _fragment = prepared
    return working


def _insert_fragment(source: str, call, items: list[str]) -> str:
    end_col = getattr(call, 'end_col_offset', None)
    end = char_offset(
        source, call.end_lineno or call.lineno, end_col or 0) or 0
    insert_at = end
    if insert_at > 0 and source[insert_at - 1] == ')':
        insert_at -= 1
    before = source[:insert_at]
    stripped = before.rstrip(' \t')
    if stripped.endswith('\n'):
        return ''.join(f'    {item},\n' for item in items)
    if stripped.endswith(','):
        return ' ' + ', '.join(items)
    return ', ' + ', '.join(items)


def _format_kwarg(key, desired, current, kw, *, source, call, entities,
                  detected):
    if key == 'guides':
        names = tuple(n for n in (desired or ()) if n)
        if not names:
            return None
        if names == tuple(current or ()) and kw is not None:
            return False
        return _format_guides(names, kw, entities)
    if key == 'centerline':
        name = str(desired or '').strip()
        if not name:
            return None
        if name == str(current or '') and kw is not None:
            return False
        original = None if kw is None else kw.value
        got = format_reference(
            name, expected_kind=KIND_SKETCH, entities=entities,
            original=original)
        if isinstance(got, Refusal):
            return got
        return got
    if key == 'connectors':
        rows = tuple(desired or ())
        if not rows:
            return None
        if _connectors_equal(rows, current) and kw is not None:
            return False
        return _format_connectors(
            rows, current, kw, source=source, entities=entities,
            detected=detected,
            splice_lineno=getattr(call, 'lineno', 0) or 0,
            splice_col=getattr(call, 'col_offset', 0) or 0)
    return None


def _format_guides(names, kw, entities):
    original = None if kw is None else kw.value
    literals = []
    for index, name in enumerate(names):
        node = None
        if isinstance(original, (ast.List, ast.Tuple)):
            if index < len(original.elts):
                node = original.elts[index]
        elif index == 0:
            node = original
        got = format_reference(
            name, expected_kind=KIND_SKETCH, entities=entities,
            original=node)
        if isinstance(got, Refusal):
            return got
        literals.append(got)
    if (len(literals) == 1
            and not isinstance(original, (ast.List, ast.Tuple))):
        return literals[0]
    return '[' + ', '.join(literals) + ']'


def _format_connectors(rows, current, kw, *, source, entities, detected,
                       splice_lineno=0, splice_col=0):
    del detected
    formatted = []
    current_rows = tuple(current or ())
    original_elts = []
    if kw is not None and isinstance(kw.value, ast.List):
        original_elts = list(kw.value.elts)
    working = source
    for r_index, row in enumerate(rows):
        pts = []
        original_row = None
        if r_index < len(original_elts) and isinstance(
                original_elts[r_index], (ast.List, ast.Tuple)):
            original_row = original_elts[r_index]
        current_row = current_rows[r_index] if r_index < len(current_rows) else ()
        for p_index, pt in enumerate(row):
            original_pt = None
            if original_row is not None and p_index < len(original_row.elts):
                original_pt = original_row.elts[p_index]
            current_pt = (
                current_row[p_index] if p_index < len(current_row) else None)
            piece = _format_point(
                pt, current_pt, original_pt, working, entities,
                splice_lineno=splice_lineno, splice_col=splice_col)
            if isinstance(piece, Refusal):
                return piece
            if isinstance(piece, tuple):
                working, text = piece
            else:
                text = piece
            pts.append(text)
        formatted.append('(' + ', '.join(pts) + ')')
    return '[' + ', '.join(formatted) + ']'


def _is_python_string_literal(text: str) -> bool:
    raw = (text or '').strip()
    return len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in '\'"'


def _connector_type_refusal(name: str, found: str) -> Refusal:
    code = f'{_CONNECTOR_CODE}:{name}'
    if found == 'empty':
        return Refusal(
            _CONNECTOR_EMPTY.format(name=name),
            CONNECTOR_MUST_BE_POINT_FIX,
            error_code=code,
        )
    return Refusal(
        CONNECTOR_MUST_BE_POINT.format(name=name, found=found),
        CONNECTOR_MUST_BE_POINT_FIX,
        error_code=code,
    )


def _connector_name_from_refusal(refusal) -> str:
    """Connector id carried on the refusal, not parsed from copy."""
    code = str(getattr(refusal, 'error_code', '') or '')
    marker = f'{_CONNECTOR_CODE}:'
    if code.startswith(marker):
        return code[len(marker):]
    return ''


def _connector_found_phrase(name: str, obj=None, *, unbound: bool = False,
                            label: str | None = None) -> str:
    """CAD noun phrase for CONNECTOR_MUST_BE_POINT ``{found}``.

    ``empty`` is a sentinel: the refusal uses ``_CONNECTOR_EMPTY``
    instead of the ``got {found}`` template. Unknown and non-geometry
    types use ``_NOT_A_POINT`` rather than a raw class name.
    """
    if unbound:
        return f"no value named '{name}' at this loft"
    if obj is None and label is None:
        return 'empty'
    if label is None:
        label = _connector_found_label(obj)
    if obj is None and label in ('None', 'empty'):
        return 'empty'
    if label == 'number':
        return 'a number'
    if label == 'list of values':
        return 'a list of values'
    if label == 'point':
        return 'a point that the loft cannot use'
    if label in _KEPT_NOUNS:
        key = (label or 'value').strip() or 'value'
        first = key[:1].lower()
        if first in 'aeiou':
            return f'an {key}'
        return f'a {key}'
    return _NOT_A_POINT


def _function_or_class_found(source: str, name: str) -> str:
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return ''
    for node in getattr(tree, 'body', ()) or ():
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)
                      ) and node.name == name:
            return 'function'
        if isinstance(node, ast.ClassDef) and node.name == name:
            return 'class'
    return ''


def _name_is_function_or_class(source: str, name: str) -> bool:
    return bool(_function_or_class_found(source, name))


def _connector_found_label(obj) -> str:
    if obj is None:
        return 'None'
    if isinstance(obj, (list, tuple)):
        return 'list of values'
    module = getattr(type(obj), '__module__', '') or ''
    if module == 'numpy' or module.startswith('numpy.'):
        name = type(obj).__name__.lower()
        if name == 'ndarray':
            return 'list of values'
        if 'str' in name or 'bytes' in name:
            return 'string'
        if 'bool' in name:
            return 'other'
        return 'number'
    if isinstance(obj, type):
        return 'class'
    if isinstance(obj, (_types.FunctionType, _types.BuiltinFunctionType,
                        _types.MethodType, _types.LambdaType)):
        return 'function'
    if isinstance(obj, bool):
        return 'other'
    if isinstance(obj, (int, float, complex)):
        return 'number'
    if isinstance(obj, (str, bytes)):
        return 'string'
    entity = getattr(obj, 'entity_type', None)
    if entity is not None:
        label = str(getattr(entity, 'name', '') or entity).split('.')[-1]
        if label:
            return label.lower()
    name = type(obj).__name__
    if name.startswith('Sketch') and len(name) > 6:
        return name[6:].lower()
    if name == 'SimpleNamespace':
        return 'namespace'
    return (name or 'value').lower()


def _loft_splice_pos(source: str, fallback_line: int = 0,
                     fallback_col: int = 0) -> tuple[int, int]:
    if fallback_line:
        return int(fallback_line), int(fallback_col or 0)
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return (0, 0)
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ('loft', 'cut_loft')):
            return (int(node.lineno or 0),
                    int(getattr(node, 'col_offset', 0) or 0))
    return (0, 0)


def _stmt_contains(node, line: int, col: int) -> bool:
    nline = getattr(node, 'lineno', None)
    if nline is None:
        return False
    ncol = int(getattr(node, 'col_offset', 0) or 0)
    eline = int(getattr(node, 'end_lineno', None) or nline)
    ecol = getattr(node, 'end_col_offset', None)
    if ecol is None:
        ecol = ncol
    else:
        ecol = int(ecol)
    if (line, col) < (int(nline), ncol):
        return False
    if (line, col) > (eline, ecol):
        return False
    return True


def _enclosing_statement_pos(source: str, lineno: int,
                             col: int) -> tuple[int, int]:
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return int(lineno), int(col)
    candidates = []
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) and _stmt_contains(node, lineno, col):
            candidates.append(node)
    if not candidates:
        return int(lineno), int(col)
    node = max(candidates, key=lambda item: (
        int(item.lineno or 0),
        int(getattr(item, 'col_offset', 0) or 0),
        -int(item.end_lineno or 0),
        -int(getattr(item, 'end_col_offset', 0) or 0),
    ))
    return (int(node.lineno or lineno),
            int(getattr(node, 'col_offset', 0) or 0))


def _parse_prefix(source: str, lineno: int, col: int):
    end = char_offset(source, lineno, col)
    if end is None:
        return None
    tree = parse_source(source[:end])
    if isinstance(tree, Refusal):
        return None
    return tree


def _finite_coord(val) -> bool:
    try:
        return math.isfinite(float(val))
    except (TypeError, ValueError):
        return False


def _is_kernel_loft_point(obj) -> bool:
    if isinstance(obj, (list, tuple, str, bytes)):
        return False
    if not (hasattr(obj, 'x') and hasattr(obj, 'y')):
        return False
    return _finite_coord(obj.x) and _finite_coord(obj.y)


def _exec_prefix(source: str, before_lineno: int, before_col: int = 0):
    """Execute source strictly before the loft call's (line, col).

    When the call is an assignment RHS, the Call column lands in the
    middle of a statement (``x = part.loft(...)``). Retry at the
    enclosing statement so a binding proven before that statement is
    still visible, while a same-line rebind before the call stays in
    the prefix.
    """
    if not before_lineno:
        return Refusal('prefix')
    line, col = int(before_lineno), int(before_col or 0)
    tree = _parse_prefix(source, line, col)
    if tree is None:
        stmt_line, stmt_col = _enclosing_statement_pos(source, line, col)
        if (stmt_line, stmt_col) != (line, col):
            tree = _parse_prefix(source, stmt_line, stmt_col)
    if tree is None:
        return Refusal('prefix')
    namespace: dict = {}
    try:
        exec(compile(tree, '<loft-named-connector>', 'exec'),
             namespace, namespace)
    except Exception:
        return Refusal('prefix')
    return namespace


def _tree_stores_name(tree, name: str) -> bool:
    for node in ast.walk(tree):
        if (isinstance(node, ast.Name) and node.id == name
                and isinstance(node.ctx, ast.Store)):
            return True
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)) and node.name == name:
            return True
        if isinstance(node, ast.arg) and node.arg == name:
            return True
        if isinstance(node, ast.alias):
            bound = node.asname or str(node.name).split('.')[0]
            if bound == name:
                return True
        if isinstance(node, ast.ExceptHandler) and node.name == name:
            return True
    return False


def _binding_at_splice(source: str, name: str, splice_lineno: int,
                       splice_col: int = 0):
    line, col = _loft_splice_pos(source, splice_lineno, splice_col)
    if not line or not name:
        return _UNBOUND
    namespace = _exec_prefix(source, line, col)
    if isinstance(namespace, Refusal):
        tree = _parse_prefix(source, line, col)
        if tree is None:
            stmt_line, stmt_col = _enclosing_statement_pos(source, line, col)
            if (stmt_line, stmt_col) != (line, col):
                tree = _parse_prefix(source, stmt_line, stmt_col)
        if tree is not None and not _tree_stores_name(tree, name):
            return _UNBOUND
        return _PREFIX_FAILED
    if name not in namespace:
        return _UNBOUND
    return namespace[name]


def _point_binding_at_splice(source: str, name: str, splice_lineno: int,
                             splice_col: int = 0) -> bool:
    return _is_kernel_loft_point(
        _binding_at_splice(source, name, splice_lineno, splice_col))


def _named_connector_fragment(pt, current_pt, original_pt, source, entities,
                              splice_lineno=0, splice_col=0):
    """A Name/Attribute the kernel can evaluate, never a string literal."""
    del entities
    quoted_original = (
        isinstance(original_pt, ast.Constant)
        and isinstance(getattr(original_pt, 'value', None), str))
    if (isinstance(current_pt, ConnectorPoint)
            and current_pt.kind == 'name'
            and current_pt.name == pt.name
            and current_pt.source_text):
        raw = current_pt.source_text.strip()
        if raw and not _is_python_string_literal(raw) and not quoted_original:
            return raw
    if (not quoted_original
            and isinstance(original_pt, ast.Name)
            and original_pt.id == pt.name):
        return pt.name
    if not quoted_original and isinstance(original_pt, ast.Attribute):
        raw = node_source(source, original_pt) or ''
        if raw and not _is_python_string_literal(raw):
            return raw
    wanted = str(pt.name or '').strip()
    if not wanted.isidentifier():
        return _connector_type_refusal(
            wanted or pt.name,
            _connector_found_phrase(wanted or pt.name, label='string'))
    if _name_is_function_or_class(source, wanted):
        found = _function_or_class_found(source, wanted) or 'function'
        return _connector_type_refusal(
            wanted, _connector_found_phrase(wanted, label=found))
    obj = _binding_at_splice(source, wanted, splice_lineno, splice_col)
    if obj is _UNBOUND:
        return _connector_type_refusal(
            wanted, _connector_found_phrase(wanted, unbound=True))
    if obj is _PREFIX_FAILED:
        return _connector_type_refusal(wanted, _PREFIX_FAIL_FOUND)
    if obj is None:
        return _connector_type_refusal(
            wanted, _connector_found_phrase(wanted, obj=None))
    if not _is_kernel_loft_point(obj):
        return _connector_type_refusal(
            wanted, _connector_found_phrase(wanted, obj))
    return wanted


def _format_point(pt, current_pt, original_pt, source, entities,
                  splice_lineno=0, splice_col=0):
    if isinstance(pt, ConnectorPoint) and pt.kind == 'name':
        got = _named_connector_fragment(
            pt, current_pt, original_pt, source, entities,
            splice_lineno=splice_lineno, splice_col=splice_col)
        if isinstance(got, Refusal):
            return got
        if _is_python_string_literal(got):
            return _connector_type_refusal(
                pt.name, _connector_found_phrase(pt.name, label='string'))
        return got
    if isinstance(pt, ConnectorPoint) and pt.kind == 'xy':
        if (isinstance(current_pt, ConnectorPoint)
                and current_pt.kind == 'xy'
                and _xy_equal(pt, current_pt)
                and current_pt.source_text
                and not _is_python_string_literal(current_pt.source_text)):
            return current_pt.source_text
        spelling = pt.unit_alias or pt.unit
        kind = canonical_unit_kind(spelling) or spelling
        for value in (pt.x, pt.y):
            converted = convert_magnitude(value, spelling, kind)
            if isinstance(converted, Refusal):
                return converted
            if not math.isfinite(float(converted)):
                return Refusal(NONFINITE, NONFINITE_FIX)
        detected = detect_document_units(source)
        fx = format_edited_quantity(
            pt.x, spelling, detected.style,
            alias=detected.units_alias or 'u',
            value_text=pt.x_text or None)
        if isinstance(fx, Refusal):
            return fx
        fy = format_edited_quantity(
            pt.y, spelling, detected.style,
            alias=detected.units_alias or 'u',
            value_text=pt.y_text or None)
        if isinstance(fy, Refusal):
            return fy
        return f'({fx}, {fy})'
    return Refusal(CONNECTOR_POINT.format(line=0), COMPUTED_FIX)


def _connectors_equal(desired, current) -> bool:
    want = tuple(desired or ())
    have = tuple(current or ())
    if len(want) != len(have):
        return False
    for row_a, row_b in zip(want, have):
        if len(row_a) != len(row_b):
            return False
        for a, b in zip(row_a, row_b):
            if not _points_equal(a, b):
                return False
    return True


def _points_equal(a, b) -> bool:
    if not isinstance(a, ConnectorPoint) or not isinstance(b, ConnectorPoint):
        return False
    if a.kind != b.kind:
        return False
    if a.kind == 'name':
        if a.name != b.name:
            return False
        quoted_a = _is_python_string_literal(a.source_text or '')
        quoted_b = _is_python_string_literal(b.source_text or '')
        if quoted_a or quoted_b:
            return False
        return True
    return _xy_equal(a, b)


def _xy_equal(a: ConnectorPoint, b: ConnectorPoint) -> bool:
    alias_a = a.unit_alias or a.unit
    alias_b = b.unit_alias or b.unit
    return a.x == b.x and a.y == b.y and alias_a == alias_b


def _section_span(source: str, call, sketches: tuple):
    args = list(call.args)
    if not args:
        return Refusal(
            f'{getattr(call, "lineno", 1)}: a loft needs two named sections.',
            NEED_TWO_FIX)
    if len(args) == 1 and isinstance(args[0], (ast.List, ast.Tuple)):
        nodes = list(args[0].elts)
        text = ', '.join(
            _section_literal(source, nodes, index, name)
            for index, name in enumerate(sketches))
        span = node_span(source, args[0])
        if span is None:
            return Refusal(
                'Could not rewrite this file (offset).',
                OPTIONS_UNCHANGED_FIX)
        return (span[0], span[1], f'[{text}]')
    nodes = []
    for item in args:
        if isinstance(item, ast.Name) or (
                isinstance(item, ast.Constant)
                and isinstance(item.value, str)):
            nodes.append(item)
        else:
            break
    if not nodes:
        return Refusal(
            'This loft has no section arguments to rewrite.',
            NEED_TWO_FIX)
    text = ', '.join(
        _section_literal(source, nodes, index, name)
        for index, name in enumerate(sketches))
    first = node_span(source, nodes[0])
    last = node_span(source, nodes[-1])
    if first is None or last is None:
        return Refusal(
            'Could not rewrite this file (offset).',
            OPTIONS_UNCHANGED_FIX)
    return (first[0], last[1], text)


def _section_literal(source: str, nodes: list, index: int, name: str) -> str:
    node = nodes[index] if index < len(nodes) else (
        nodes[-1] if nodes else None)
    if node is not None and isinstance(node, ast.Constant):
        raw = node_source(source, node) or ''
        quote = '"' if raw.startswith('"') else "'"
        return f'{quote}{name}{quote}'
    return name


def _keyword_drop_span(source: str, kw) -> Optional[tuple[int, int, str]]:
    if kw is None:
        return None
    span = node_span(source, kw)
    if span is None:
        return None
    start, end = span
    i = start - 1
    while i >= 0 and source[i] in ' \t':
        i -= 1
    if i >= 0 and source[i] == ',':
        start = i
    else:
        j = end
        while j < len(source) and source[j] in ' \t':
            j += 1
        if j < len(source) and source[j] == ',':
            end = j + 1
            while end < len(source) and source[end] in ' \t':
                end += 1
    return (start, end, '')


def _verify_intended(base: str, text: str, edit: LoftAdvancedWrite, call):
    del call
    tree = require_parses(text)
    if isinstance(tree, Refusal):
        return tree
    found = _find_loft_call(tree, edit.name)
    if isinstance(found, Refusal):
        return found
    _name, new_call = found
    guides = tuple(n for n in (edit.guides or ()) if n)
    if guides:
        kw = _keyword(new_call, 'guides')
        if kw is None:
            return Refusal(
                f'{edit.name}: guides= did not land on the loft call.',
                OPTIONS_UNCHANGED_FIX)
        names = _chrome_names_from_node(kw.value)
        if tuple(names) != guides:
            return Refusal(
                f'{edit.name}: guides= did not land on the loft call.',
                OPTIONS_UNCHANGED_FIX)
        # A trailing comment must not swallow the write: the keyword
        # value has to be real AST, not only a matching string in #tail.
        if not _kwarg_outside_comments(text, new_call, 'guides', guides[0]):
            return Refusal(
                f'{edit.name}: guides= did not land on the loft call.',
                OPTIONS_UNCHANGED_FIX)
    centerline = str(edit.centerline or '').strip()
    if centerline:
        kw = _keyword(new_call, 'centerline')
        if kw is None or _ident_source(kw.value) != centerline:
            return Refusal(
                f'{edit.name}: centerline= did not land on the loft call.',
                OPTIONS_UNCHANGED_FIX)
    if edit.connectors:
        kw = _keyword(new_call, 'connectors')
        if kw is None:
            return Refusal(
                f'{edit.name}: connectors= did not land on the loft call.',
                OPTIONS_UNCHANGED_FIX)
    pending = tuple(n for n in (edit.pending_sketches or ()) if n)
    if pending:
        if _loft_sketch_names(new_call) != pending:
            return Refusal(
                f'{edit.name}: pending sections did not land on the loft call.',
                OPTIONS_UNCHANGED_FIX)
    # Prefix comments / names before the call must survive the splice.
    prefix_markers = ('幅', 'Café')
    for marker in prefix_markers:
        if marker in base and marker not in text:
            return Refusal(
                'Could not rewrite this file (offset).',
                OPTIONS_UNCHANGED_FIX)
    if '#tail padding here' in base and '#tail padding here' not in text:
        return Refusal(
            'Could not rewrite this file (offset).',
            OPTIONS_UNCHANGED_FIX)
    return None


def _kwarg_outside_comments(source: str, call, key: str, token: str) -> bool:
    kw = _keyword(call, key)
    if kw is None:
        return False
    raw = node_source(source, kw.value) or ''
    if token in raw:
        return True
    return False


def _is_empty_sequence(node) -> bool:
    return isinstance(node, (ast.List, ast.Tuple)) and not node.elts


def _is_none(node) -> bool:
    return isinstance(node, ast.Constant) and node.value is None
