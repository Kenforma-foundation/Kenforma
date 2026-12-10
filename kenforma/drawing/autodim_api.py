"""
kenforma.drawing.autodim_api
============================
``autodim_for_kendraw`` — run the auto-dim pipeline over a ``.kendraw``
file and return the result as data.

Why this exists
---------------
``kenforma autodim`` did all of this inline in
``_runner.run_autodim_subcommand``: execute the .kendraw, find the
Drawing and Part, introspect the namespace for view-variable names,
run the rules, format the output,
print it, and pick an exit code. Everything except the last two steps
is useful to any caller — the UI's "Suggest dimensions" panel wants
the same suggestions in a dock widget, not on stdout.

So the pipeline lives here and returns an ``AutodimRun``;
``run_autodim_subcommand`` is a thin printer over it. The CLI's
behaviour for a deterministic run is unchanged: same stdout text,
same stderr messages, same exit codes. The optional LLM polish, and
the flags that invoked it, were removed before the public release
(2026-09-26).

Errors are returned, not raised. A .kendraw that does not exist, or
does not define a Drawing, or blows up on execution, is an ordinary
outcome for a tool that runs user files — the caller decides whether
that is a stderr line and exit 1 (the CLI) or a message in a panel
(the UI).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from kenforma.runner import Classification


@dataclass(frozen=True)
class AutodimRun:
    """Everything one auto-dim run produced.

    Fields
    ------
    text
        The assembled, paste-ready output — the same string
        ``kenforma autodim`` prints to stdout. Empty when the run
        failed before the pipeline produced anything.
    intents
        The ``DimensionIntent`` list, after the layout passes.
        Structured data for a caller that wants to render its own
        list rather than parse ``text``.
    notes
        The ``CatalogNote`` list — features the rules saw but could
        not dimension.
    classification
        The part's export classification as a
        ``kenforma.runner.Classification``, read from its
        ``# Classification:`` header. ``None`` when the header is
        absent or unreadable. Reported for the caller; it does not
        start a model call.
    errors
        Human-readable messages, in the order they occurred. Empty on
        a clean run.
    """

    text:           str = ''
    intents:        tuple = ()
    notes:          tuple = ()
    classification: Optional['Classification'] = None
    errors:         tuple = ()

    @property
    def ok(self) -> bool:
        """True when nothing went wrong."""
        return not self.errors


def autodim_for_kendraw(kendraw_path) -> AutodimRun:
    """Run auto-dim over a ``.kendraw`` file.

    Parameters
    ----------
    kendraw_path
        Path to the ``.kendraw``. Executed to obtain its Drawing and
        Part, the same way ``kenforma draw`` does.

    Returns
    -------
    AutodimRun
        The deterministic suggestions. The optional LLM polish was
        removed before the public release (2026-09-26); this function
        does not take an API key, a model, or a rubric.
    """
    import runpy
    import traceback
    from pathlib import Path

    from kenforma.drawing._runner import _locate_drawing

    errors: list = []

    path = Path(kendraw_path).resolve()
    if not path.is_file():
        return AutodimRun(errors=(f'ERROR: {path} not found',))

    # ── Execute the .kendraw to get its namespace ─────────────────────────
    try:
        namespace = runpy.run_path(str(path), run_name='__kendraw__')
    except Exception as e:
        return AutodimRun(errors=(
            f'ERROR: failed to execute {path.name}: {e}',
            '',
            traceback.format_exc(),
        ))

    drawing = _locate_drawing(namespace)
    if drawing is None:
        return AutodimRun(errors=(
            f'ERROR: {path.name} does not define a Drawing. '
            f'A .kendraw should construct a Drawing instance (typically '
            f'named `d`) before calling d.export(...).',
        ))

    # The Drawing has at most one PartRef in D2/D3; multi-part
    # assemblies are deferred to D6+. Take the first ref.
    if not drawing.part_refs:
        return AutodimRun(errors=(
            f'ERROR: {path.name}\'s Drawing has no part_refs. '
            f'Use Drawing.load_part(__file__, \'<path-to-part>.kenforma\') '
            f'to register the part before annotations.',
        ))
    part = drawing.part_refs[0].part

    # ── Recover the user's variable names ────────────────────────────────
    # The generated snippets have to be pasteable into this same file,
    # so they must use the names the file itself uses.
    view_var_map: dict = {}
    drawing_var = 'd'
    part_var    = 'part'
    for name, value in namespace.items():
        if name.startswith('_'):
            continue
        if value is drawing:
            drawing_var = name
        elif value is part:
            part_var = name
        elif value in drawing.views:
            view_var_map[id(value)] = name

    # ── Deterministic pipeline ───────────────────────────────────────────
    try:
        from kenforma.drawing.autodim import (
            autodim_drawing, format_autodim_output,
        )
        intents, notes = autodim_drawing(
            drawing, part,
            drawing_var=drawing_var,
            part_var=part_var,
            view_var_map=view_var_map,
        )
    except Exception as e:
        return AutodimRun(errors=(
            f'ERROR: autodim pipeline raised: {e}',
            '',
            traceback.format_exc(),
        ))

    # The part's classification header, for the caller. Same read the
    # runner uses for export control. A missing or unreadable file
    # leaves the field unset; it does not start a model call.
    classification = None
    try:
        from kenforma.runner import detect_classification
        source = Path(drawing.part_refs[0].path).read_text(
            encoding='utf-8', errors='replace',
        )
        classification = detect_classification(source)
    except Exception:
        classification = None

    text = format_autodim_output(intents, notes, kendraw_path=str(path.name))
    return AutodimRun(
        text=text,
        intents=tuple(intents),
        notes=tuple(notes),
        classification=classification,
        errors=tuple(errors),
    )
