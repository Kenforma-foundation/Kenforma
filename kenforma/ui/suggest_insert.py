"""
kenforma.ui.suggest_insert
==========================
Write an accepted Suggest-dimensions snippet into a ``.kendraw``.

No Qt. The panel lists snippets; this module is where they land.
The viewport is an editor for the file, so an accepted row ends as
text in the drawing — not a paste at wherever the caret happens to
sit.

Where the text goes
-------------------
A ``.kendraw`` has a natural insertion point: after the view
definitions and the last ``d.annotate``, and **before**
``d.export(...)``. That is the paste the autodim CLI already
describes, and the one ``docs/ui-backlog.md`` deferred because
cursor-insert is predictable while smart placement is convenient
but surprising. This module is that UX call.

Repeated accepts stack as one block at that same point rather
than scattering through the file. Imports are not dimensions —
``from kenforma.drawing.annotation import ...`` merges into the
existing annotation import (or sits with the other imports)
instead of landing next to ``d.export``.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so a buffer that does not parse is a refusal.
The window then falls back to the old cursor insert: the author
is mid-edit, and the caret is the only honest place left.

An empty snippet is a refusal too. Everything else writes: a
drawing with no ``d.export`` still has a last annotate (or a last
view, or the end of the file).
"""

from __future__ import annotations

import ast
import re
from typing import Optional

from kenforma.ui.mate_emit import _last_import_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit

_ANNOTATION_MODULE = 'kenforma.drawing.annotation'
_DRAWING_MODULE = 'kenforma.drawing'
_ANNOTATE_RE = re.compile(r'\b([A-Za-z_][A-Za-z0-9_]*)\.annotate\b')
_CLASS_RE = re.compile(r'\.annotate\(\s*([A-Za-z_][A-Za-z0-9_]*)\b')


def apply_snippet(source: str, snippet: str) -> 'SourceEdit | Refusal':
    """Write ``snippet`` into ``source`` at the natural insert point."""
    snippet = (snippet or '').strip('\n')
    if not snippet.strip():
        return Refusal(
            'Nothing to insert.',
            'Accept a suggestion row, not a note.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    names, body = _split_snippet(snippet)
    drawing = _drawing_name(tree) or 'd'
    if body:
        body = _retarget(body, drawing)

    import_line = 0
    import_summary = ''
    if names:
        source, tree, import_line, import_summary = _ensure_imports(
            source, tree, names)

    if not body:
        return SourceEdit(
            text=source,
            call_line=import_line or 1,
            summary=import_summary or 'Imports were already in the drawing.',
        )

    after = _annotate_insert_line(tree)
    source, call_line = _insert_block(source, after, body)
    where = _placement_phrase(tree, drawing)
    body_summary = _body_summary(body, where)
    summary = (
        f'{import_summary}; {body_summary}'
        if import_summary else body_summary)
    return SourceEdit(text=source, call_line=call_line, summary=summary)


def _parse(source: str):
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of this drawing.',
            'A suggestion cannot be placed in source that does not '
            'parse. Fix the error, or insert at the cursor.')


def _split_snippet(snippet: str) -> tuple[list[str], str]:
    """Annotation-import names, then the remaining body text.

    Insert-all concatenates the imports block with every dimension.
    Imports belong with the other imports; the annotates belong
    before ``d.export``. A snippet that does not parse as a module
    is treated as body — the panel's insertable rows are Python,
    but a hand-edited buffer should still land somewhere.
    """
    try:
        tree = ast.parse(snippet)
    except SyntaxError:
        return [], snippet

    names: list[str] = []
    body_nodes: list[ast.stmt] = []
    for node in tree.body:
        if (isinstance(node, ast.ImportFrom)
                and node.module == _ANNOTATION_MODULE):
            for alias in node.names:
                if alias.name != '*':
                    names.append(alias.asname or alias.name)
        else:
            body_nodes.append(node)
    if not body_nodes:
        return names, ''
    lines = snippet.split('\n')
    start = body_nodes[0].lineno
    end = body_nodes[-1].end_lineno or body_nodes[-1].lineno
    return names, '\n'.join(lines[start - 1:end])


def _retarget(body: str, drawing: str) -> str:
    """Autodim always emits ``d.annotate``; retarget if the file does not."""
    if not drawing or drawing == 'd':
        return body
    return re.sub(r'\bd\.annotate\b', f'{drawing}.annotate', body)


def _drawing_name(tree) -> Optional[str]:
    """The variable holding the ``Drawing``, preferring what the file uses."""
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if not (isinstance(target, ast.Name) and isinstance(value, ast.Call)):
            continue
        func = value.func
        ctor = (func.id if isinstance(func, ast.Name)
                else func.attr if isinstance(func, ast.Attribute) else '')
        if ctor == 'Drawing':
            return target.id
    for attr in ('export', 'annotate', 'view', 'load_part'):
        calls = _attr_calls(tree, attr)
        if not calls:
            continue
        name = _call_receiver(calls[0])
        if name:
            return name
    return None


def _call_receiver(node) -> Optional[str]:
    call = _stmt_call(node)
    if call is None:
        return None
    func = call.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id
    return None


def _stmt_call(node) -> Optional[ast.Call]:
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _attr_calls(tree, attr: str) -> list:
    """Module-scope ``name.attr(...)`` statements, in source order."""
    found = []
    for node in tree.body:
        call = _stmt_call(node)
        if call is None:
            continue
        func = call.func
        if isinstance(func, ast.Attribute) and func.attr == attr:
            found.append(node)
    return found


def _stmt_end(node) -> int:
    return node.end_lineno or node.lineno


def _annotate_insert_line(tree) -> int:
    """1-based line to insert *after*; 0 means the start of the file.

    Prefer the last ``.annotate``, then the last ``.view``, then
    immediately before the first ``.export``, then the end of the
    module. Always clamp to sit before ``.export`` when one exists.
    """
    exports = _attr_calls(tree, 'export')
    export_at = exports[0].lineno if exports else None
    annots = _attr_calls(tree, 'annotate')
    views = _attr_calls(tree, 'view')
    if annots:
        after = _stmt_end(annots[-1])
    elif views:
        after = _stmt_end(views[-1])
    elif export_at is not None:
        after = export_at - 1
    else:
        last = tree.body[-1] if tree.body else None
        after = _stmt_end(last) if last is not None else 0
    if export_at is not None and after >= export_at:
        after = export_at - 1
    return max(after, 0)


def _placement_phrase(tree, drawing: str) -> str:
    if _attr_calls(tree, 'export'):
        name = _call_receiver(_attr_calls(tree, 'export')[0]) or drawing
        return f'before {name}.export'
    if _attr_calls(tree, 'annotate'):
        return 'after the last annotation'
    if _attr_calls(tree, 'view'):
        return 'after the last view'
    return 'at the end of the drawing'


def _body_summary(body: str, where: str) -> str:
    classes = _CLASS_RE.findall(body)
    n = max(len(_ANNOTATE_RE.findall(body)), len(classes), 1)
    if n == 1:
        label = classes[0] if classes else 'annotation'
        return f'Inserted {label} {where}'
    return f'Inserted {n} annotations {where}'


def _imported_symbols(tree) -> set[str]:
    """Names already bound from the drawing / annotation modules."""
    names: set[str] = set()
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module not in (_ANNOTATION_MODULE, _DRAWING_MODULE):
            continue
        for alias in node.names:
            if alias.name == '*':
                names.add('*')
            else:
                names.add(alias.asname or alias.name)
    return names


def _annotation_import(tree) -> Optional[ast.ImportFrom]:
    for node in tree.body:
        if (isinstance(node, ast.ImportFrom)
                and node.module == _ANNOTATION_MODULE
                and not any(a.name == '*' for a in node.names)):
            return node
    return None


def _format_annotation_import(names: list[str]) -> str:
    if len(names) == 1:
        return f'from {_ANNOTATION_MODULE} import {names[0]}'
    inner = ',\n'.join(f'    {name}' for name in names)
    return f'from {_ANNOTATION_MODULE} import (\n{inner},\n)'


def _existing_import_names(node: ast.ImportFrom) -> list[str]:
    out = []
    for alias in node.names:
        written = alias.name
        if alias.asname:
            written = f'{alias.name} as {alias.asname}'
        out.append(written)
    return out


def _replace_node(source: str, node, new_text: str) -> str:
    lines = source.split('\n')
    start = node.lineno - 1
    end = _stmt_end(node)
    new_lines = new_text.split('\n')
    out = lines[:start] + new_lines + lines[end:]
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return text


def _import_insert_line(tree) -> int:
    last = _last_import_line(tree)
    if last:
        return last
    if (tree.body
            and isinstance(tree.body[0], ast.Expr)
            and isinstance(getattr(tree.body[0], 'value', None), ast.Constant)
            and isinstance(tree.body[0].value.value, str)):
        return _stmt_end(tree.body[0])
    return 0


def _ensure_imports(source: str, tree, names: list[str]
                    ) -> tuple[str, object, int, str]:
    """Make sure ``names`` are imported; return source, tree, line, summary."""
    already = _imported_symbols(tree)
    if '*' in already:
        return source, tree, 0, ''
    missing = [n for n in names if n not in already]
    # Preserve first-seen order, drop duplicates in the incoming list.
    seen: set[str] = set()
    ordered = []
    for name in missing:
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    if not ordered:
        node = _annotation_import(tree)
        line = node.lineno if node is not None else 0
        return source, tree, line, ''

    existing = _annotation_import(tree)
    if existing is not None:
        merged = _existing_import_names(existing) + ordered
        block = _format_annotation_import(merged)
        source = _replace_node(source, existing, block)
        line = existing.lineno
        summary = (
            f'Added {", ".join(ordered)} to the annotation import')
    else:
        after = _import_insert_line(tree)
        block = _format_annotation_import(ordered)
        source, line = _insert_block(source, after, block)
        summary = f'Inserted annotation import ({", ".join(ordered)})'

    tree = _parse(source)
    if isinstance(tree, Refusal):
        # A merge that does not re-parse is a bug in this module;
        # surface it rather than keep writing into a broken buffer.
        return source, ast.parse(''), line, summary
    return source, tree, line, summary


def _insert_block(source: str, after: int, block: str) -> tuple[str, int]:
    """Insert ``block`` after 1-based ``after`` (0 = start of file)."""
    lines = source.split('\n')
    new = block.split('\n')
    if new and new[-1] == '':
        new = new[:-1]
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    if after < len(lines) and lines[after].strip() and (
            not new or new[-1].strip()):
        new = new + ['']
    out = lines[:after] + new + lines[after:]
    first = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return text, first
