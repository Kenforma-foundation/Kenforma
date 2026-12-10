"""
kenforma.ui.import_emit
=======================
Turn a new STEP import into a diff in the ``.kenforma`` file.

No Qt. The viewport is an editor for the file, never a second
model, so a File ▸ Import STEP the user chose ends as
``part.import_step(..., s1_naming=2)`` in the source. Documents
re-run that call on open; the explicit ``s1_naming`` is what
keeps a new import on v2. Omitted ``s1_naming`` is v1 (main's
names) — Andrew / Kernel 5897807584, #2869.

Where the text goes
-------------------
Beside the last existing ``part.*`` feature call, or just after
``part = Part(...)`` when the file has none yet — the same seat
:mod:`kenforma.ui.hole_emit` already uses.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- no path to import.

Every refusal names the fix, and nothing is written when one
fires. ``s1_naming`` is always :data:`S1_NAMING_CURRENT`.
"""

from __future__ import annotations

from pathlib import Path

from kenforma.geometry.step_import import S1_NAMING_CURRENT
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


def apply_import(source: str, path, name: str | None = None
                 ) -> 'SourceEdit | Refusal':
    """Write a new ``import_step`` into ``source``, or say why not."""
    if path is None or str(path).strip() == '':
        return Refusal(
            'No STEP file to import.',
            'Choose a .step / .stp file, then import it.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add an import to.',
            'Imports belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then import the STEP.')

    block = call_text(part, path, name=name)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    shown = name or Path(str(path)).name
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Imported {shown} (s1_naming={S1_NAMING_CURRENT})',
    )


def call_text(part: str, path, name: str | None = None) -> str:
    """The ``part.import_step`` call a new import writes.

    ``s1_naming`` is always :data:`S1_NAMING_CURRENT` (the literal
    ``2`` in the generated source). That is the only way a new
    import takes v2; the API default is v1.
    """
    args = [repr(str(path))]
    if name:
        args.append(f'name={name!r}')
    args.append(f's1_naming={S1_NAMING_CURRENT}')
    return f'{part}.import_step({", ".join(args)})'


def apply_iges_import(source: str, path, name: str | None = None
                      ) -> 'SourceEdit | Refusal':
    """Write a new ``import_iges`` into ``source``, or say why not."""
    if path is None or str(path).strip() == '':
        return Refusal(
            'No IGES file to import.',
            'Choose a .igs / .iges file, then import it.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add an import to.',
            'Imports belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then import the IGES.')

    block = iges_call_text(part, path, name=name)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    shown = name or Path(str(path)).name
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Imported {shown}',
    )


def iges_call_text(part: str, path, name: str | None = None) -> str:
    """The ``part.import_iges`` call a new import writes."""
    args = [repr(str(path))]
    if name:
        args.append(f'name={name!r}')
    return f'{part}.import_iges({", ".join(args)})'


def import_status_summary(summary: str, result) -> str:
    """``Imported X`` plus this feature's skip count, if any.

    ``X`` is the feature name or the IGES file's basename. Other
    ``import_iges`` features on the part are ignored.
    """
    text = str(summary or '').strip() or 'Imported'
    shown = text[len('Imported '):].strip() if text.startswith('Imported ') else ''
    part = getattr(result, 'part', None)
    features = getattr(part, '_features', None) if part is not None else None
    chosen = None
    for feat in features or ():
        if getattr(feat, 'kind', None) != 'import_iges':
            continue
        params = getattr(feat, 'params', None) or {}
        name = str(getattr(feat, 'name', '') or '')
        path_name = Path(str(params.get('path') or '')).name
        if shown and shown not in {name, path_name}:
            continue
        if not shown and name:
            continue
        chosen = feat
    if chosen is None:
        return text
    params = getattr(chosen, 'params', None) or {}
    skipped = int(params.get('n_skipped') or 0)
    roots = int(params.get('n_roots') or 0)
    if not skipped:
        return text
    if roots:
        return f'{text} — skipped {skipped} of {roots} roots'
    return f'{text} — skipped {skipped} root(s)'
