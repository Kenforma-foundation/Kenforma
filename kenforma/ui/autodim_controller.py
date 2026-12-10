"""
kenforma.ui.autodim_controller
==============================
Plain-Python layer behind the "Suggest dimensions" panel — no Qt import.

What this is
------------
``kenforma.drawing.autodim_for_kendraw`` runs the auto-dim pipeline over
a ``.kendraw`` and returns an ``AutodimRun``: the paste-ready ``text``,
the ``intents`` and ``notes`` as data, the part's ``classification``,
and any ``errors``. This module turns one of those runs into the rows
the panel lists.

It used to do rather more. The first version called the CLI's argparse
entry point with stdout captured and reconstructed the blocks by
parsing the formatted text; it also executed the ``.kendraw`` a second
time to read the part's classification for the AI checkbox. Both are
gone: blocks come from ``intent.suggested_code`` and ``intent.kind``,
so the drawing is executed once per click.

The one thing still derived rather than given is the imports block —
the formatter builds it from which kinds are present, and does not
expose that separately. ``imports_block_text`` mirrors it, and a test
pins the mirror against the real formatter's output so the two cannot
drift silently.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
#: Block kinds that are Python the author can paste into a ``.kendraw``.
DIMENSION_KINDS: tuple[str, ...] = ('diametral', 'linear', 'baseline')

BLOCK_HEADER  = 'header'
BLOCK_IMPORTS = 'imports'
BLOCK_NOTE    = 'note'

#: The suffix this feature applies to.
KENDRAW_SUFFIX = '.kendraw'

#: Dimension kind → the annotation class its snippet instantiates.
#: Mirrors what ``format_autodim_output`` writes into its imports block;
#: ``tests/test_autodim_controller.py`` pins this against real output.
_KIND_IMPORTS = {
    'diametral': 'DiametralDimension',
    'linear':    'LinearDimension',
    'baseline':  'BaselineDimension',
}

#: Needed by every generated snippet that carries a tolerance.
_TOLERANCE_IMPORT = 'BilateralTol'

_IMPORT_MODULE = 'kenforma.drawing.annotation'

#: Face identifiers inside a snippet, for building a readable label.
_FACE_REF_RE = re.compile(r"named_face\(\s*f?['\"]([^'\"]+)['\"]")

#: The CLI prefixes its messages; the panel shows them without it.
_ERROR_PREFIX = 'ERROR:'


# ── Blocks ────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SuggestionBlock:
    """One insertable (or informational) chunk of the auto-dim output.

    Fields
    ------
    kind
        ``'imports'``, one of ``DIMENSION_KINDS``, ``'note'``, or
        ``'header'``.
    text
        The exact text of the block, ready to paste.
    label
        One line for the panel's list, e.g. ``diametral · Cut1.wall``.
    insertable
        True for the imports block and every dimension snippet. False
        for the header and for notes, which are commentary rather than
        code.
    """

    kind:       str
    text:       str
    label:      str
    insertable: bool = True

    @property
    def is_dimension(self) -> bool:
        return self.kind in DIMENSION_KINDS


def _label_for(kind: str, text: str, index: int, *, note=None) -> str:
    """Build the one-line list label for a block."""
    if kind == BLOCK_IMPORTS:
        return f'imports · {_IMPORT_MODULE}'
    if kind == BLOCK_NOTE:
        severity = getattr(note, 'severity', 'info')
        message  = getattr(note, 'message', '')
        return f'note [{severity}] · {message}'
    if kind == BLOCK_HEADER:
        return 'summary'
    refs = _FACE_REF_RE.findall(text)
    if refs:
        # De-duplicate while keeping order; a linear dim names two faces.
        seen: list[str] = []
        for r in refs:
            if r not in seen:
                seen.append(r)
        return f'{kind} · ' + ' → '.join(seen)
    return f'{kind} {index}'


def imports_block_text(kinds) -> Optional[str]:
    """The import statement the given dimension kinds need, or None.

    Mirrors the imports block ``format_autodim_output`` emits: one name
    per kind present, in the canonical order, plus ``BilateralTol``.
    Returns None when there is nothing to import, which is the case when
    a run produced notes but no dimensions.
    """
    # Materialise first: callers pass a generator over the intents, and
    # rebuilding the set inside the comprehension would exhaust it after
    # the first kind — which silently dropped every import but one.
    available = set(kinds)
    present = [k for k in DIMENSION_KINDS if k in available]
    if not present:
        return None
    names = [_KIND_IMPORTS[k] for k in present]
    names.append(_TOLERANCE_IMPORT)
    return (f'from {_IMPORT_MODULE} import (\n'
            + ',\n'.join(f'    {name}' for name in names)
            + ',\n)')


def header_text(run_text: str) -> str:
    """The leading comment lines of the formatted output.

    Those two lines — the file name and the counts — are the run's own
    summary, so the panel shows them as its first (non-insertable) row
    rather than composing a second summary that could disagree.
    """
    lines: list[str] = []
    for line in (run_text or '').splitlines():
        if not line.strip():
            break
        lines.append(line)
    return '\n'.join(lines)


def blocks_from_run(run) -> list[SuggestionBlock]:
    """Turn an ``AutodimRun`` into the rows the panel lists.

    Order matches the formatted text: header, imports, then the
    dimension snippets grouped diametral → linear → baseline, then one
    row per note.
    """
    intents = tuple(getattr(run, 'intents', ()) or ())
    notes   = tuple(getattr(run, 'notes', ()) or ())
    text    = getattr(run, 'text', '') or ''

    blocks: list[SuggestionBlock] = []

    head = header_text(text)
    if head:
        blocks.append(SuggestionBlock(
            kind=BLOCK_HEADER, text=head,
            label=_label_for(BLOCK_HEADER, head, 1), insertable=False,
        ))

    imports = imports_block_text(i.kind for i in intents)
    if imports:
        blocks.append(SuggestionBlock(
            kind=BLOCK_IMPORTS, text=imports,
            label=_label_for(BLOCK_IMPORTS, imports, 1),
        ))

    counters: dict = {}
    for kind in DIMENSION_KINDS:
        for intent in (i for i in intents if i.kind == kind):
            counters[kind] = counters.get(kind, 0) + 1
            code = intent.suggested_code
            blocks.append(SuggestionBlock(
                kind=kind, text=code,
                label=_label_for(kind, code, counters[kind]),
            ))

    for note in notes:
        line = f'# [{note.severity}] {note.message}'
        blocks.append(SuggestionBlock(
            kind=BLOCK_NOTE, text=line,
            label=_label_for(BLOCK_NOTE, line, 1, note=note),
            insertable=False,
        ))

    return blocks


# ── Running the pipeline ──────────────────────────────────────────────────────

@dataclass(frozen=True)
class AutodimResult:
    """What one "Suggest dimensions" run produced."""

    ok:           bool
    text:         str = ''
    blocks:       tuple = ()
    error:        str = ''
    warnings:     tuple = ()

    @property
    def insertable_blocks(self) -> list:
        return [b for b in self.blocks if b.insertable]

    @property
    def dimension_blocks(self) -> list:
        return [b for b in self.blocks if b.is_dimension]

    @property
    def note_blocks(self) -> list:
        return [b for b in self.blocks if b.kind == BLOCK_NOTE]

    def summary(self) -> str:
        """One line for the panel header and the status bar."""
        if not self.ok:
            return 'no suggestions'
        n_dims  = len(self.dimension_blocks)
        n_notes = len(self.note_blocks)
        parts = [f'{n_dims} suggestion{"s" if n_dims != 1 else ""}']
        if n_notes:
            parts.append(f'{n_notes} note{"s" if n_notes != 1 else ""}')
        return ', '.join(parts)


def _display_errors(errors) -> tuple[str, ...]:
    """The messages worth showing, without the CLI's prefix.

    ``autodim_for_kendraw`` returns tracebacks and blank spacer lines
    alongside its one-line messages, because the CLI prints all of it to
    stderr. A status bar wants the sentences.
    """
    out: list[str] = []
    for entry in errors or ():
        text = str(entry).strip()
        if not text or '\n' in text or text.startswith('Traceback'):
            continue
        if text.startswith(_ERROR_PREFIX):
            text = text[len(_ERROR_PREFIX):].strip()
        if text:
            out.append(text)
    return tuple(out)


def run_autodim(kendraw_path, *, _runner=None) -> AutodimResult:
    """Run the auto-dim pipeline for one ``.kendraw`` and build its blocks.

    One call to ``kenforma.drawing.autodim_for_kendraw``, so the
    drawing is executed once. The optional LLM polish was removed
    before the public release (2026-09-26); this call does not take an
    API key.

    ``_runner`` is a seam for tests, which must not need OpenCASCADE.
    """
    path = Path(kendraw_path)
    if not path.is_file():
        return AutodimResult(ok=False, error=f'{path} not found')
    if path.suffix != KENDRAW_SUFFIX:
        return AutodimResult(
            ok=False,
            error=f'{path.name} is not a {KENDRAW_SUFFIX} drawing file',
        )

    runner = _runner
    if runner is None:
        from kenforma.drawing import autodim_for_kendraw
        runner = autodim_for_kendraw

    try:
        run = runner(str(path))
    except Exception as exc:                       # pragma: no cover - defensive
        # autodim_for_kendraw returns its errors rather than raising, so
        # anything landing here is a bug in kenforma rather than in the
        # user's drawing. Surface it instead of taking the panel down.
        return AutodimResult(ok=False,
                             error=f'{type(exc).__name__}: {exc}')

    messages = _display_errors(getattr(run, 'errors', ()))
    text = (getattr(run, 'text', '') or '').strip('\n')

    if not text.strip():
        return AutodimResult(
            ok=False,
            error=messages[0] if messages else 'auto-dim produced no output',
        )

    return AutodimResult(
        ok=True,
        text=text,
        blocks=tuple(blocks_from_run(run)),
        warnings=messages,
    )
