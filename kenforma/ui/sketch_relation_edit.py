"""
kenforma.ui.sketch_relation_edit
================================
Suppress and Replace for Display/Delete Relations.

No Qt. Reuses ``sketch_relation_delete.relation_site`` and the same
refusal strings. A failed operation writes nothing. Suppression
comments the constrain statement; Suppress again uncomments it
byte for byte. Replace rewrites one operand name in place.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from dataclasses import replace

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_dimension_resolve import _offset_at
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_relation_delete import (
    MSG_CHANGED, MSG_NOT_FOUND, MSG_PARSE, RelationSite,
    _arg_kind_and_names, _arg_span, relation_site, sitting_sketch_function,
)
from kenforma.ui.sketch_relations import (
    RelationEntity, RelationRow, panel_suppress_refused_status,
    panel_suppress_status, relation_letter, relation_source_key,
    relation_title, spec_relation_kind,
)


MSG_INCOMPATIBLE = (
    'That entity is the wrong type for this relation; nothing was replaced.')
MSG_NO_ENTITY = (
    'That entity is not in this sketch; nothing was replaced.')
MSG_NO_REPLACEMENT = 'Select a sketch entity to replace that operand.'

_CTOR_ROLE = {
    'point': 'point',
    'line': 'line',
    'circle': 'circle',
    'arc': 'arc',
    'centerline': 'line',
}

#: Extracted-arg suppress comment. Index is the original ``sk.constrain``
#: argument so restore can reinsert at the same place. Legacy writes used
#: ``# sk.constrain(x,)  #N``; both forms restore.
_EXTRACTED_MARK = '  # extracted '
#: Trailer of a ``stmt_a; stmt_b`` suppress. Distinct from a leader comment
#: (``# sk.constrain(a); ``) so a following same-indent constrain is not
#: treated as the sibling.
_JOINED_MARK = '  # joined'

_KIND_ROLE = {
    'horizontal': 'line',
    'vertical': 'line',
    'parallel': 'line',
    'perpendicular': 'line',
    'collinear': 'line',
    'coincident': 'point',
    'fixed_point': 'point',
    'midpoint': '',
    'concentric': 'circle',
    'tangent': '',
    'equal': '',
    'symmetric': '',
    'on_curve': '',
}


def suppress_relation(source: str, placed, relation) -> 'SourceEdit | Refusal':
    """Comment or uncomment ``relation`` as one ``replace_spans`` edit."""
    site = relation_site(source, placed, relation)
    if isinstance(site, RelationSite):
        return _comment_site(source, site, relation)
    if not isinstance(site, Refusal):
        return Refusal(MSG_NOT_FOUND, 'Click a relation chip first.')
    if site.message in (MSG_CHANGED, MSG_NOT_FOUND):
        restored = _uncomment_relation(source, placed, relation)
        if not isinstance(restored, Refusal):
            return restored
    return site


def replace_relation(
    source: str, placed, relation, new_name: str, *,
    operand_name: str = '',
) -> 'SourceEdit | Refusal':
    """Rewrite one operand name on the located constrain argument."""
    site = relation_site(source, placed, relation)
    if isinstance(site, Refusal):
        return site
    new_name = str(new_name or '').strip()
    if not new_name:
        return Refusal(MSG_NO_REPLACEMENT)
    old_name = str(operand_name or '').strip()
    if not old_name:
        names = site.names or tuple(getattr(relation, 'entity_names', ()) or ())
        old_name = names[0] if names else ''
    if not old_name:
        return Refusal(MSG_NOT_FOUND, 'Run again (F5), then replace it.')
    if old_name == new_name:
        return Refusal(MSG_INCOMPATIBLE, 'Pick a different sketch entity.')

    old_role = _operand_role(relation, old_name, site.kind)
    new_role = _assigned_role(site.target, new_name)
    if not new_role:
        return Refusal(MSG_NO_ENTITY, 'Name the entity in this sketch first.')
    if old_role and new_role != old_role:
        return Refusal(MSG_INCOMPATIBLE, 'Pick an entity of the same type.')

    args = list(getattr(site.call, 'args', ()) or ())
    arg = args[site.index]
    node = _name_node(arg, old_name)
    if node is None:
        return Refusal(MSG_CHANGED, 'Run again (F5), then replace it.')
    try:
        start = _offset_at(source, node.lineno, node.col_offset)
    except (AttributeError, IndexError, TypeError, ValueError):
        return Refusal(MSG_CHANGED, 'Run again (F5), then replace it.')
    end = start + len(old_name)
    if start < 0 or end > len(source) or source[start:end] != old_name:
        return Refusal(MSG_CHANGED, 'Run again (F5), then replace it.')
    text = source[:start] + new_name + source[end:]
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(MSG_PARSE, 'Replace that constrain() call by hand.')
    title = getattr(relation, 'title', '') or relation_title(site.kind)
    summary = f'Replaced {old_name} with {new_name} in {title}'
    return SourceEdit(
        text=text,
        call_line=int(getattr(site.stmt, 'lineno', 1) or 1),
        summary=summary,
        edits=((start, end, old_name, new_name),),
        base=source,
    )


def suppress_relations(source: str, placed, rows) -> 'SourceEdit | Refusal':
    """Comment or uncomment every selected row, or refuse with no write.

    SolidWorks direction: if every selected row is already suppressed,
    restore them all; otherwise suppress the live rows and leave the
    suppressed ones alone. Rows that share one ``sk.constrain`` are
    one write so a multi-arg multi-select cannot silently drop an
    argument. Any refusal rolls the click back.
    """
    selected = tuple(rows or ())
    if not selected:
        return Refusal(MSG_NOT_FOUND, 'Click a relation chip first.')
    if all(getattr(row, 'suppressed', False) for row in selected):
        targets = selected
        restoring = True
    else:
        targets = tuple(
            row for row in selected
            if not getattr(row, 'suppressed', False))
        restoring = False
    if not targets:
        return Refusal(MSG_NOT_FOUND, 'Click a relation chip first.')
    groups = _group_suppress_rows(targets, restoring=restoring)
    current = source
    applied = []
    last_refusal = None
    failed = 0
    for group in sorted(groups, key=lambda item: relation_source_key(item[0]),
                        reverse=True):
        edit = _apply_suppress_group(current, placed, group, restoring)
        if isinstance(edit, Refusal):
            last_refusal = edit
            failed += len(group)
            continue
        current = getattr(edit, 'text', current)
        applied.append((group, edit))
    if failed:
        if not applied:
            return last_refusal or Refusal(
                MSG_NOT_FOUND, 'Click a relation chip first.')
        return Refusal(panel_suppress_refused_status(failed))
    if not applied:
        return last_refusal or Refusal(
            MSG_NOT_FOUND, 'Click a relation chip first.')
    n_on = 0 if restoring else sum(len(group) for group, _edit in applied)
    n_off = sum(len(group) for group, _edit in applied) if restoring else 0
    first_row = min((row for group, _edit in applied for row in group),
                    key=relation_source_key)
    return SourceEdit(
        text=current,
        call_line=int(getattr(first_row, 'lineno', 1) or 1),
        summary=panel_suppress_status(n_on, n_off),
        base=source,
    )


def _group_suppress_rows(rows, *, restoring: bool) -> list:
    """Rows that share one constrain site (or one comment line) stay together."""
    buckets: dict[tuple, list] = defaultdict(list)
    for row in rows:
        lineno, column, _arg, call_index = relation_source_key(row)
        if restoring or getattr(row, 'suppressed', False):
            key = ('comment', lineno)
        else:
            key = ('live', lineno, column, call_index)
        buckets[key].append(row)
    return list(buckets.values())


def _apply_suppress_group(source, placed, group, restoring: bool):
    if restoring or all(getattr(row, 'suppressed', False) for row in group):
        return _uncomment_relation(source, placed, group[0])
    if len(group) == 1:
        return suppress_relation(source, placed, group[0])
    site = relation_site(source, placed, group[0])
    if isinstance(site, Refusal):
        return site
    if not isinstance(site, RelationSite):
        return Refusal(MSG_NOT_FOUND, 'Click a relation chip first.')
    return _comment_selected_arguments(source, site, group)


def _comment_selected_arguments(source, site, relations):
    args = list(getattr(site.call, 'args', ()) or ())
    indices = []
    for row in relations:
        raw = getattr(row, 'arg_index', 0)
        try:
            indices.append(int(raw or 0))
        except (TypeError, ValueError):
            indices.append(0)
    indices = sorted(set(indices))
    if not indices:
        return Refusal(MSG_NOT_FOUND, 'Run again (F5), then delete it.')
    if len(args) <= 1 or set(indices) >= set(range(len(args))):
        return _comment_statement(source, site, relations[0])
    if len(indices) == 1:
        return _comment_one_argument(
            source, replace(site, index=indices[0]), relations[0])
    return _comment_many_arguments(source, site, relations[0], indices)


def suppressed_relation_rows(source: str, placed, sketch=None) -> list:
    """Panel rows for commented ``sk.constrain`` calls in the sitting sketch."""
    target = sitting_sketch_function(source, placed)
    if isinstance(target, Refusal) or target is None:
        return []
    rows: list[RelationRow] = []
    lines = source.splitlines(keepends=True)
    start = max(int(getattr(target, 'lineno', 1) or 1) - 1, 0)
    end = int(getattr(target, 'end_lineno', 0) or start + 1)
    rid = 100000
    for index in range(start, min(end, len(lines))):
        parsed = _parse_commented_constrain(lines[index])
        if parsed is None:
            continue
        indent, _hash_prefix, call = parsed
        stored = _extracted_arg_index(lines[index])
        for arg_index, arg in enumerate(getattr(call, 'args', ()) or ()):
            kind, names = _arg_kind_and_names(arg)
            mapped = spec_relation_kind(kind) or kind
            if not mapped:
                continue
            entities = tuple(
                RelationEntity(
                    name=name,
                    role=_assigned_role(target, name) or _KIND_ROLE.get(mapped, ''),
                    missing=_name_missing(sketch, name),
                )
                for name in names
            )
            dangling = any(item.missing for item in entities)
            rows.append(RelationRow(
                relation_id=rid,
                kind=mapped,
                title=relation_title(mapped),
                entity_names=names,
                lineno=index + 1,
                warning=False,
                letter=relation_letter(mapped),
                arg_index=stored if stored is not None else arg_index,
                column=len(indent),
                call_index=0,
                dangling=dangling,
                entities=entities,
                suppressed=True,
            ))
            rid += 1
    return rows


def _comment_site(source: str, site: RelationSite, relation) -> 'SourceEdit | Refusal':
    args = list(getattr(site.call, 'args', ()) or ())
    if len(args) > 1:
        return _comment_one_argument(source, site, relation)
    return _comment_statement(source, site, relation)


def _comment_statement(source: str, site: RelationSite, relation):
    stmt = site.stmt
    try:
        start = _offset_at(source, stmt.lineno, stmt.col_offset)
        end = _offset_at(source, stmt.end_lineno, stmt.end_col_offset)
    except (AttributeError, IndexError, TypeError, ValueError):
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    if start < 0 or end < start or end > len(source):
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    body = source[start:end]
    line_start = source.rfind('\n', 0, start) + 1
    line_end = source.find('\n', end)
    if line_end < 0:
        line_end = len(source)
    prefix = source[line_start:start]
    indent = prefix[:len(prefix) - len(prefix.lstrip())]
    after = source[end:line_end]
    before = source[line_start:start]
    after_l = after.lstrip()
    if after_l.startswith(';'):
        take = len(after) - len(after_l) + 1
        if take < len(after) and after[take] == ' ':
            take += 1
        sep = source[end:end + take]
        old = source[start:end + take]
        new = f'# {body}{sep}\n{indent}'
        return _finish_suppress(
            source, start, end + take, old, new, site, relation, restored=False)
    before_r = before.rstrip()
    if before_r.endswith(';'):
        semi_at = before.rfind(';')
        drop_from = line_start + semi_at
        old = source[drop_from:end]
        new = f'\n{indent}# {body}{_JOINED_MARK}'
        return _finish_suppress(
            source, drop_from, end, old, new, site, relation, restored=False)
    old = ''
    new = '# '
    return _finish_suppress(
        source, start, start, old, new, site, relation, restored=False)


def _comment_one_argument(source: str, site: RelationSite, relation):
    args = list(getattr(site.call, 'args', ()) or ())
    arg = args[site.index]
    try:
        arg_start = _offset_at(source, arg.lineno, arg.col_offset)
        arg_end = _offset_at(source, arg.end_lineno, arg.end_col_offset)
        stmt_start = _offset_at(source, site.stmt.lineno, site.stmt.col_offset)
    except (AttributeError, IndexError, TypeError, ValueError):
        return Refusal(MSG_CHANGED, 'Put each argument on its own line.')
    span = _arg_span(source, site.call, site.index)
    if span is None:
        return Refusal(MSG_CHANGED, 'Put each argument on its own line.')
    arg_text = source[arg_start:arg_end]
    line_start = source.rfind('\n', 0, stmt_start) + 1
    indent = source[line_start:stmt_start]
    comment = _extracted_suppress_comment(indent, arg_text, site.index)
    drop_start, drop_end = span
    expected = source[drop_start:drop_end]
    text = source[:line_start] + comment + source[line_start:drop_start] + source[drop_end:]
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(MSG_PARSE, 'Delete that constrain() call by hand.')
    title = getattr(relation, 'title', '') or relation_title(site.kind)
    shown = ', '.join(site.names)
    summary = f'Suppressed {title} ({shown})' if shown else f'Suppressed {title}'
    shift = len(comment)
    return SourceEdit(
        text=text,
        call_line=int(getattr(site.stmt, 'lineno', 1) or 1),
        summary=summary,
        edits=(
            (line_start, line_start, '', comment),
            (drop_start + shift, drop_end + shift, expected, ''),
        ),
        base=source,
    )


def _comment_many_arguments(source, site, relation, indices):
    args = list(getattr(site.call, 'args', ()) or ())
    try:
        stmt_start = _offset_at(source, site.stmt.lineno, site.stmt.col_offset)
    except (AttributeError, IndexError, TypeError, ValueError):
        return Refusal(MSG_CHANGED, 'Put each argument on its own line.')
    line_start = source.rfind('\n', 0, stmt_start) + 1
    indent = source[line_start:stmt_start]
    comments = []
    drops = []
    for index in indices:
        arg = args[index]
        try:
            arg_start = _offset_at(source, arg.lineno, arg.col_offset)
            arg_end = _offset_at(source, arg.end_lineno, arg.end_col_offset)
        except (AttributeError, IndexError, TypeError, ValueError):
            return Refusal(MSG_CHANGED, 'Put each argument on its own line.')
        span = _arg_span(source, site.call, index)
        if span is None:
            return Refusal(MSG_CHANGED, 'Put each argument on its own line.')
        comments.append(
            _extracted_suppress_comment(
                indent, source[arg_start:arg_end], index))
        drops.append(span)
    comment_block = ''.join(comments)
    shift = len(comment_block)
    text = source[:line_start] + comment_block + source[line_start:]
    edits = [(line_start, line_start, '', comment_block)]
    for start, end in sorted(drops, reverse=True):
        old = source[start:end]
        text = text[:start + shift] + text[end + shift:]
        edits.append((start + shift, end + shift, old, ''))
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(MSG_PARSE, 'Delete that constrain() call by hand.')
    title = getattr(relation, 'title', '') or relation_title(site.kind)
    shown = ', '.join(site.names)
    summary = f'Suppressed {title} ({shown})' if shown else f'Suppressed {title}'
    return SourceEdit(
        text=text,
        call_line=int(getattr(site.stmt, 'lineno', 1) or 1),
        summary=summary,
        edits=tuple(edits),
        base=source,
    )


def _uncomment_relation(source: str, placed, relation) -> 'SourceEdit | Refusal':
    lineno = int(getattr(relation, 'lineno', 0) or 0)
    if not lineno:
        return Refusal(MSG_NOT_FOUND, 'Run again (F5), then delete it.')
    target = sitting_sketch_function(source, placed)
    if isinstance(target, Refusal):
        return target
    if target is None:
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    lines = source.splitlines(keepends=True)
    if lineno < 1 or lineno > len(lines):
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    line = lines[lineno - 1]
    parsed = _parse_commented_constrain(line)
    if parsed is None:
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    indent, hash_prefix, call = parsed
    kind = spec_relation_kind(getattr(relation, 'kind', '') or '') or (
        getattr(relation, 'kind', '') or '')
    index = 0
    raw_index = getattr(relation, 'arg_index', 0)
    try:
        index = int(raw_index or 0)
    except (TypeError, ValueError):
        index = 0
    raw_body = line[len(indent) + len(hash_prefix):]
    if raw_body.endswith('\n'):
        raw_body = raw_body[:-1]
    extracted = _is_extracted_comment(raw_body.strip())
    args = list(getattr(call, 'args', ()) or ())
    read_index = 0 if extracted else index
    if read_index < 0 or read_index >= len(args):
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    arg_kind, arg_names = _arg_kind_and_names(args[read_index])
    mapped = spec_relation_kind(arg_kind)
    if mapped != kind and arg_kind != kind:
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    wanted = tuple(getattr(relation, 'entity_names', ()) or ())
    if wanted and arg_names != wanted:
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    if not line.startswith(indent + hash_prefix):
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    title = getattr(relation, 'title', '') or relation_title(kind)
    shown = ', '.join(wanted or arg_names)
    summary = f'Restored {title} ({shown})' if shown else f'Restored {title}'
    restored = _restore_commented_line(
        source, lines, lineno - 1, indent, hash_prefix, call, index)
    if isinstance(restored, Refusal):
        return restored
    text, edits = restored
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(MSG_PARSE, 'Delete that constrain() call by hand.')
    return SourceEdit(
        text=text,
        call_line=lineno,
        summary=summary,
        edits=edits,
        base=source,
    )


def _finish_suppress(
    source, start, end, old, new, site, relation, *, restored: bool,
) -> 'SourceEdit | Refusal':
    if source[start:end] != old:
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    text = source[:start] + new + source[end:]
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(MSG_PARSE, 'Delete that constrain() call by hand.')
    title = getattr(relation, 'title', '') or relation_title(site.kind)
    shown = ', '.join(site.names)
    verb = 'Restored' if restored else 'Suppressed'
    summary = f'{verb} {title} ({shown})' if shown else f'{verb} {title}'
    return SourceEdit(
        text=text,
        call_line=int(getattr(site.stmt, 'lineno', 1) or 1),
        summary=summary,
        edits=((start, end, old, new),),
        base=source,
    )


def _restore_commented_line(
    source, lines, index, indent, hash_prefix, call, arg_index,
):
    """Undo a suppress comment so the file matches the pre-suppress bytes."""
    line = lines[index]
    line_start = sum(len(item) for item in lines[:index])
    raw = line[len(indent) + len(hash_prefix):]
    if raw.endswith('\n'):
        raw = raw[:-1]
    body = raw.strip()
    if _is_extracted_comment(body):
        return _restore_extracted(
            source, lines, index, indent, body, arg_index, line_start)
    marked_semi = body.endswith(';') or raw.rstrip().endswith(';')
    next_constrain = _next_line_is_constrain(lines, index, indent)
    prev_constrain, prev_ends_semi = _prev_line_constrain_state(
        lines, index, indent)
    if _is_joined_comment(body) and prev_constrain:
        return _restore_semi_trailer(
            source, lines, index, raw, line_start)
    # Tip encoding ``# sk.constrain(b);`` (no space after ``;``) is a
    # trailer. Leader comments keep the ``; `` separator.
    if prev_constrain and marked_semi and not raw.rstrip('\n').endswith('; '):
        return _restore_semi_trailer(
            source, lines, index, raw, line_start)
    if marked_semi and next_constrain:
        return _restore_semi_leader(
            source, lines, index, indent, raw, line_start)
    if (marked_semi or prev_ends_semi) and prev_constrain:
        return _restore_semi_trailer(
            source, lines, index, raw, line_start)
    if marked_semi:
        return _restore_semi_leader(
            source, lines, index, indent, raw, line_start)
    hash_at = line_start + len(indent)
    old = hash_prefix
    text = source[:hash_at] + source[hash_at + len(old):]
    return text, ((hash_at, hash_at + len(old), old, ''),)


def _extracted_suppress_comment(indent: str, arg_text: str, index: int) -> str:
    return f'{indent}# sk.constrain({arg_text}){_EXTRACTED_MARK}{int(index)}\n'


def _extracted_arg_index(line: str):
    text = (line or '').rstrip()
    if _EXTRACTED_MARK in text:
        tail = text.rsplit(_EXTRACTED_MARK, 1)[1].strip()
        if tail.isdigit():
            return int(tail)
    marker = text.rsplit('  #', 1)
    if len(marker) != 2:
        return None
    tail = marker[1].strip().lstrip('#')
    if tail.isdigit():
        return int(tail)
    return None


def _is_extracted_comment(body: str) -> bool:
    text = (body or '').strip()
    if not text.startswith('sk.constrain('):
        return False
    if _EXTRACTED_MARK in text:
        return True
    if text.endswith(',)'):
        return True
    return ',)  #' in text


def _is_joined_comment(body: str) -> bool:
    text = (body or '').strip()
    return text.startswith('sk.constrain(') and _JOINED_MARK in text


def _line_constrain_indent(line: str):
    stripped = (line or '').lstrip()
    if not stripped.startswith('sk.constrain('):
        return None
    return line[:len(line) - len(stripped)]


def _next_line_is_constrain(lines, index, indent) -> bool:
    if index + 1 >= len(lines):
        return False
    nxt_indent = _line_constrain_indent(lines[index + 1])
    return nxt_indent == indent


def _prev_line_constrain_state(lines, index, indent):
    if index <= 0:
        return False, False
    prev = lines[index - 1]
    prev_ends_semi = prev.rstrip('\n').rstrip().endswith(';')
    prev_indent = _line_constrain_indent(prev)
    return prev_indent == indent, prev_ends_semi


def _join_semi_calls(left: str, right: str) -> str:
    """``stmt_a; stmt_b`` from a suppress comment plus its sibling call."""
    head = left.rstrip('\n').rstrip().rstrip(';').rstrip()
    tail = right.lstrip().rstrip('\n').rstrip()
    if _JOINED_MARK in tail:
        tail = tail.split(_JOINED_MARK, 1)[0].rstrip()
    tail = tail.rstrip(';').rstrip()
    return f'{head}; {tail}'


def _restore_semi_leader(source, lines, index, indent, raw, line_start):
    if index + 1 >= len(lines):
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    nxt = lines[index + 1]
    nxt_stripped = nxt.lstrip()
    nxt_indent = nxt[:len(nxt) - len(nxt_stripped)]
    if nxt_indent != indent or not nxt_stripped.lstrip().startswith('sk.constrain('):
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    joined = _join_semi_calls(indent + raw, nxt_stripped)
    if nxt.endswith('\n') or lines[index].endswith('\n'):
        joined += '\n'
    old = lines[index] + nxt
    end = line_start + len(old)
    text = source[:line_start] + joined + source[end:]
    return text, ((line_start, end, old, joined),)


def _restore_semi_trailer(source, lines, index, raw, line_start):
    prev = lines[index - 1]
    prev_start = line_start - len(prev)
    joined = _join_semi_calls(prev, raw)
    if lines[index].endswith('\n'):
        joined += '\n'
    old = prev + lines[index]
    end = prev_start + len(old)
    text = source[:prev_start] + joined + source[end:]
    return text, ((prev_start, end, old, joined),)


def _restore_extracted(
    source, lines, index, indent, body, arg_index, line_start,
):
    if index + 1 >= len(lines):
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    nxt = lines[index + 1]
    nxt_stripped = nxt.lstrip()
    nxt_indent = nxt[:len(nxt) - len(nxt_stripped)]
    if nxt_indent != indent or not nxt_stripped.startswith('sk.constrain('):
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    inner = body.strip()
    if '  #' in inner:
        inner = inner.split('  #', 1)[0].rstrip()
    if inner.endswith(',)'):
        arg_text = inner[len('sk.constrain('):-2]
    elif inner.startswith('sk.constrain(') and inner.endswith(')'):
        arg_text = inner[len('sk.constrain('):-1]
    else:
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    live = nxt_stripped.rstrip('\n')
    rebuilt = _reinsert_arg(live, arg_text, arg_index)
    if rebuilt is None:
        return Refusal(MSG_CHANGED, 'Run again (F5), then delete it.')
    joined = indent + rebuilt
    if nxt.endswith('\n'):
        joined += '\n'
    old = lines[index] + nxt
    end = line_start + len(old)
    text = source[:line_start] + joined + source[end:]
    return text, ((line_start, end, old, joined),)


def _reinsert_arg(live: str, arg_text: str, arg_index: int):
    try:
        tree = ast.parse(live)
    except SyntaxError:
        return None
    if not tree.body:
        return None
    call = getattr(tree.body[0], 'value', None)
    if not isinstance(call, ast.Call):
        return None
    args = list(getattr(call, 'args', ()) or ())
    if arg_index <= 0:
        if not args:
            open_at = live.find('(')
            if open_at < 0:
                return None
            return live[:open_at + 1] + arg_text + live[open_at + 1:]
        pos = int(getattr(args[0], 'col_offset', -1))
        if pos < 0:
            return None
        return live[:pos] + arg_text + ', ' + live[pos:]
    if arg_index > len(args):
        return None
    prev = args[arg_index - 1]
    pos = int(getattr(prev, 'end_col_offset', -1))
    if pos < 0:
        return None
    return live[:pos] + ', ' + arg_text + live[pos:]


def _parse_commented_constrain(line: str):
    """``(indent, hash_prefix, call_ast)`` when ``line`` comments a constrain."""
    stripped = line.lstrip()
    indent = line[:len(line) - len(stripped)]
    if not stripped.startswith('#'):
        return None
    if stripped.startswith('# '):
        hash_prefix = '# '
        body = stripped[2:]
    else:
        hash_prefix = '#'
        body = stripped[1:]
    body = body.strip()
    if body.endswith('\n'):
        body = body[:-1]
    if body.endswith(';'):
        body = body[:-1].rstrip()
    if not body.startswith('sk.constrain('):
        return None
    try:
        tree = ast.parse(body)
    except SyntaxError:
        return None
    if not tree.body:
        return None
    stmt = tree.body[0]
    call = getattr(stmt, 'value', None)
    if not isinstance(call, ast.Call):
        return None
    func = call.func
    if not (isinstance(func, ast.Attribute) and func.attr == 'constrain'):
        return None
    return indent, hash_prefix, call


def _name_node(root, name: str):
    for node in ast.walk(root):
        if isinstance(node, ast.Name) and node.id == name:
            return node
    return None


def _operand_role(relation, name: str, kind: str) -> str:
    for entity in getattr(relation, 'entities', ()) or ():
        if getattr(entity, 'name', '') == name:
            role = str(getattr(entity, 'role', '') or '')
            if role:
                return role
    return _KIND_ROLE.get(kind, '')


def _assigned_role(func, name: str) -> str:
    if name in ('origin', 'sk.origin'):
        return 'point'
    for stmt in getattr(func, 'body', ()) or ():
        if not isinstance(stmt, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == name
                   for target in stmt.targets):
            continue
        call = stmt.value
        if not isinstance(call, ast.Call):
            continue
        fn = call.func
        if isinstance(fn, ast.Attribute):
            return _CTOR_ROLE.get(fn.attr, '')
    return ''


def _name_missing(sketch, name: str) -> bool:
    if sketch is None or not name:
        return False
    if name in ('origin', 'sk.origin'):
        checker = getattr(sketch, 'is_origin', None)
        return not (callable(checker) and checker(name))
    getter = getattr(sketch, 'get_entity', None)
    if not callable(getter):
        return False
    return getter(name) is None
