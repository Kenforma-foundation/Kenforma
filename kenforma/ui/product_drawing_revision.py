"""
kenforma.ui.product_drawing_revision
====================================

Drawing **Revise** (Y14.35) for a ``.kendraw``. Emits one
``Drawing.revise`` call through the rebuild-after-edit seam. Qt-free:
the dialog lives in ``product_drawing_revision_dialog``. The harvested
``revise`` / ``Revise…`` verb is dispatched from drawing-context.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional, Sequence, Union

from kenforma.drawing.commands import _revision_letters
from kenforma.drawing.revision import (
    ORIGINAL_ISSUE,
    REVISION_LETTERS,
    next_revision_letter,
    validate_revision_letter,
)
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import current_source
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse
from kenforma.ui.source_undo import apply_replace_spans


DRAWING_ONLY = (
    'Revise works on a drawing. Open a .kendraw document first.'
)
NEED_DRAWING = 'Run the drawing first.'
BAD_LETTER = (
    'Use ASCII letters A–Z only, or - for the original issue. '
    'Y14.35 skips I, O, Q, S, X and Z.'
)
DUPLICATE_LETTER = (
    'Revision {letter} is already recorded. Pick the next letter, {next}.'
)
NEED_DESCRIPTION = 'Type what changed in this revision.'
BAD_DATE = 'Enter the date as YYYY-MM-DD, or leave it blank.'
UNCHANGED = (
    'The revision was not added. Fix the error that follows, then press OK again.'
)
DATE_NAME_BOUND = (
    "The name 'date' is already used in this drawing, so the date "
    'could not be written. Clear the Date field, or rename that binding.'
)
NEED_HOST = (
    'This file does not construct a Drawing. '
    'Add a Drawing(...) assignment, then press OK again.'
)


@dataclass(frozen=True)
class DrawingRevisionSpec:
    """Validated fields from the Revise dialog."""

    letter: str
    description: str
    date: Optional[date] = None
    author: Optional[str] = None


def drawing_revision_summary(letter: str) -> str:
    """Undo / feature-source label, e.g. ``Revision B``."""
    return f'Revision {letter}'


def parse_revision_date(text: str) -> Union[date, None, Refusal]:
    """Parse an optional YYYY-MM-DD date. Blank is None."""
    raw = (text or '').strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, '%Y-%m-%d').date()
    except ValueError:
        return Refusal(BAD_DATE)


def _legal_revision_letter(letter: str) -> Optional[str]:
    """Y14.35 letter using :data:`REVISION_LETTERS` only, or None."""
    text = (letter or '').strip()
    if not text:
        return None
    if text == ORIGINAL_ISSUE:
        return ORIGINAL_ISSUE
    upper = text.upper()
    if all(ch in REVISION_LETTERS for ch in upper):
        return upper
    return None


def validate_drawing_revision_input(
    letter: str,
    description: str,
    date_text: str = '',
    author: str = '',
) -> Union[DrawingRevisionSpec, Refusal]:
    """Map dialog fields to a spec or a refusal the dialog can show."""
    letter_text = (letter or '').strip()
    try:
        validated = validate_revision_letter(letter_text)
    except ValueError:
        return Refusal(BAD_LETTER)
    if _legal_revision_letter(validated) is None:
        return Refusal(BAD_LETTER)
    desc = (description or '').strip()
    if not desc:
        return Refusal(NEED_DESCRIPTION)
    parsed = parse_revision_date(date_text)
    if isinstance(parsed, Refusal):
        return parsed
    author_text = (author or '').strip() or None
    return DrawingRevisionSpec(
        letter=validated,
        description=desc,
        date=parsed,
        author=author_text,
    )


def recorded_revision_letters(drawing) -> tuple[str, ...]:
    """Letters already on the live drawing, in record order."""
    revisions = getattr(drawing, 'revisions', None) or ()
    out: list[str] = []
    for rev in revisions:
        letter = getattr(rev, 'letter', None)
        if letter is None:
            continue
        out.append(str(letter))
    return tuple(out)


def recorded_letters_from_source(source: str) -> tuple[str, ...]:
    """Letters already written as top-level ``host.revise(...)`` calls."""
    parsed = _parse(source)
    if isinstance(parsed, Refusal):
        return ()
    letters = _revision_letters(parsed)
    if isinstance(letters, Refusal):
        return ()
    return tuple(str(item) for item in letters)


def _next_free_letter(letters: Sequence[str]) -> str:
    """Same next letter the seed proposes: last legal, then skip taken."""
    taken: set[str] = set()
    last = None
    for raw in letters:
        legal = _legal_revision_letter(raw)
        if legal is None:
            continue
        taken.add(legal)
        last = legal
    nxt = next_revision_letter(last)
    while nxt in taken:
        nxt = next_revision_letter(nxt)
    return nxt


def seed_revision_letter(drawing=None, source: str = '') -> str:
    """Next free Y14.35 letter. Skips taken and illegal recorded letters."""
    letters = recorded_revision_letters(drawing) if drawing is not None else ()
    if not letters:
        letters = recorded_letters_from_source(source)
    return _next_free_letter(letters)


def duplicate_letter_message(letter: str, recorded: Sequence[str]) -> str:
    """Refusal when *letter* is already on the drawing."""
    nxt = _next_free_letter(recorded)
    return DUPLICATE_LETTER.format(letter=letter, next=nxt)


def _duplicate_letter_error(letter: str, recorded: Sequence[str]) -> str:
    """Empty string when *letter* is free; else the duplicate refusal."""
    taken = []
    for item in recorded:
        legal = _legal_revision_letter(item)
        taken.append(legal if legal is not None else str(item))
    if letter in taken or letter in recorded:
        return duplicate_letter_message(letter, recorded)
    return ''


def window_is_drawing(window) -> bool:
    """True when the open document is a ``.kendraw`` (or already has one)."""
    path = getattr(window, '_file_path', None)
    if path is not None:
        suffix = getattr(path, 'suffix', None)
        if suffix is None:
            text = str(path)
            suffix = text[text.rfind('.'):] if '.' in text else ''
        if str(suffix).lower() == '.kendraw':
            return True
    drawing = getattr(getattr(window, '_mate_result', None), 'drawing', None)
    return drawing is not None


def drawing_revision_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None or not window_is_drawing(window):
        return DRAWING_ONLY
    drawing = getattr(getattr(window, '_mate_result', None), 'drawing', None)
    if drawing is None:
        return NEED_DRAWING
    return ''


def drawing_host_name(tree: ast.AST) -> Optional[str]:
    """Name of the first top-level ``X = Drawing(...)`` assignment."""
    for node in getattr(tree, 'body', ()):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if not (isinstance(target, ast.Name) and isinstance(value, ast.Call)):
            continue
        func = value.func
        if isinstance(func, ast.Name) and func.id == 'Drawing':
            return target.id
        if isinstance(func, ast.Attribute) and func.attr == 'Drawing':
            return target.id
    return None


def _is_host_attr_call(node: ast.stmt, host: str, names: frozenset[str]) -> bool:
    if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
        return False
    func = node.value.func
    return (
        isinstance(func, ast.Attribute)
        and isinstance(func.value, ast.Name)
        and func.value.id == host
        and func.attr in names
    )


def revision_insert_after(tree: ast.AST, host: str) -> int:
    """Slice index after which to insert the new ``host.revise`` call.

    After the last top-level ``host.revise(...)``, else before the first
    ``host.annotate(`` / ``host.export(``, else at end of file.
    ``ast`` line numbers are 1-based; the return value is the number of
    leading lines to keep (so ``lines[:n]`` is the prefix).
    """
    last_revise: Optional[ast.stmt] = None
    first_anchor: Optional[ast.stmt] = None
    for node in getattr(tree, 'body', ()):
        if _is_host_attr_call(node, host, frozenset({'revise'})):
            last_revise = node
        elif (
            first_anchor is None
            and _is_host_attr_call(node, host, frozenset({'annotate', 'export'}))
        ):
            first_anchor = node
    if last_revise is not None:
        return int(last_revise.end_lineno or last_revise.lineno)
    if first_anchor is not None:
        return int(first_anchor.lineno) - 1
    body = list(getattr(tree, 'body', ()))
    if not body:
        return 0
    last = body[-1]
    return int(last.end_lineno or last.lineno)


def _module_binds_name(tree: ast.AST, name: str) -> bool:
    for node in getattr(tree, 'body', ()):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return True
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
        ):
            return True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if (alias.asname or alias.name.split('.')[0]) == name:
                    return True
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == '*':
                    continue
                if (alias.asname or alias.name) == name:
                    return True
        elif (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and node.name == name
        ):
            return True
    return False


def _has_datetime_date_import(tree: ast.AST) -> bool:
    for node in getattr(tree, 'body', ()):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != 'datetime' or node.level:
            continue
        for alias in node.names:
            if alias.name == 'date' and alias.asname is None:
                return True
    return False


def _last_import_end_line(tree: ast.AST) -> int:
    last = 0
    for node in getattr(tree, 'body', ()):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            last = int(node.end_lineno or node.lineno)
            continue
        if last:
            break
    return last


def ensure_datetime_date_import(source: str) -> Union[str, Refusal]:
    """Add ``from datetime import date`` once, or refuse if ``date`` is bound."""
    parsed = _parse(source)
    if isinstance(parsed, Refusal):
        return parsed
    if _has_datetime_date_import(parsed):
        return source
    if _module_binds_name(parsed, 'date'):
        return Refusal(UNCHANGED, DATE_NAME_BOUND)
    after = _last_import_end_line(parsed)
    return _insert_statement(source, after, 'from datetime import date')


def emit_revise_call(spec: DrawingRevisionSpec, *, host: str = 'd') -> str:
    """One ``host.revise(...)`` statement. date=/author= only when set."""
    parts = [repr(spec.letter), repr(spec.description)]
    if spec.date is not None:
        parts.append(
            f'date=date({spec.date.year}, {spec.date.month}, {spec.date.day})'
        )
    if spec.author:
        parts.append(f'author={spec.author!r}')
    return f'{host}.revise({", ".join(parts)})'


def _insert_statement(source: str, after_line: int, statement: str) -> str:
    lines = source.splitlines(keepends=True)
    if after_line < 0:
        after_line = 0
    if after_line > len(lines):
        after_line = len(lines)
    prefix = ''.join(lines[:after_line])
    suffix = ''.join(lines[after_line:])
    block = statement if statement.endswith('\n') else statement + '\n'
    if prefix and not prefix.endswith('\n'):
        prefix += '\n'
    return prefix + block + suffix


def apply_drawing_revision(
    source: str,
    spec: DrawingRevisionSpec,
    *,
    drawing=None,
) -> Union[SourceEdit, Refusal]:
    """Insert one ``host.revise`` call. Does not write the window."""
    recorded = recorded_revision_letters(drawing) if drawing is not None else ()
    if not recorded:
        recorded = recorded_letters_from_source(source)
    dup = _duplicate_letter_error(spec.letter, recorded)
    if dup:
        return Refusal(dup)
    parsed = _parse(source)
    if isinstance(parsed, Refusal):
        return parsed
    host = drawing_host_name(parsed)
    if host is None:
        return Refusal(UNCHANGED, NEED_HOST)
    text = source
    if spec.date is not None:
        ensured = ensure_datetime_date_import(text)
        if isinstance(ensured, Refusal):
            return ensured
        text = ensured
        parsed = _parse(text)
        if isinstance(parsed, Refusal):
            return parsed
        host = drawing_host_name(parsed) or host
    call = emit_revise_call(spec, host=host)
    after = revision_insert_after(parsed, host)
    new_text = _insert_statement(text, after, call)
    return SourceEdit(
        text=new_text,
        call_line=after + 1,
        summary=drawing_revision_summary(spec.letter),
        base=source,
    )


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


def apply_drawing_revision_to_window(window, spec: DrawingRevisionSpec):
    """One source-undo write, one rebuild, roll back on failure."""
    if not window_is_drawing(window):
        refused = Refusal(DRAWING_ONLY)
        _show_window_error(window, refused)
        return refused
    drawing = getattr(getattr(window, '_mate_result', None), 'drawing', None)
    if drawing is None:
        refused = Refusal(NEED_DRAWING)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    edit = apply_drawing_revision(source, spec, drawing=drawing)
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
            restored = try_roll_back_edit(
                window, source, edit.text,
                prior_dirty=prior_dirty, rebuild=True)
            if not restored:
                refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
                show_kept_edit(window, refused)
                return refused
        refused = Refusal(UNCHANGED, outcome.message)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit
