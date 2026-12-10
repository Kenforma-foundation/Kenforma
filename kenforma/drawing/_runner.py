"""
kenforma.drawing._runner
========================
Execute a ``.kendraw`` file end-to-end and write the resulting SVG.

A ``.kendraw`` is a Python file that imports ``Drawing``, constructs
one, and (typically) calls ``d.export(...)``. The runner just executes
the file as a Python module — there's no DSL magic. If the user
forgets to call ``d.export(...)``, we look for a top-level ``d`` or
``__drawing__`` symbol and export it ourselves.

This module is also the implementation behind ``kenforma draw`` —
the subcommand registered in ``kenforma/runner.py``.

See ``docs/phase-d2-drawings-design.md`` §Commit 2.
"""

from __future__ import annotations

import logging
import runpy
import sys
import traceback
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

from kenforma.drawing.document import (
    Drawing,
    PartHashMismatchError,
    PartLoadError,
)


logger = logging.getLogger(__name__)


# ── Result ────────────────────────────────────────────────────────────────────

@dataclass
class DrawResult:
    """Result of running a ``.kendraw`` file.

    The CLI's exit code follows ``success``: 0 on success, non-zero
    on failure. ``output_path`` is the output path that was actually
    written (relative or absolute as supplied to the caller); its
    extension matches the backend used (``.svg``, ``.pdf``, etc.).

    ``commit_sha`` is populated when the user requested ``--commit`` and
    a new git commit was created. ``None`` means no commit was attempted
    (default) OR the autocommit was a no-op (file unchanged, not in a
    git repo, or commit failed soft — see ``warnings`` for the reason).
    """
    kendraw_path: Path
    success: bool
    output_path: Optional[Path] = None
    commit_sha: Optional[str] = None
    warnings: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    exception: Optional[str] = None

    #: The ``Drawing`` the .kendraw built, when it got that far.
    #: ``None`` when execution failed before one existed.
    #:
    #: Here so a caller that already has a rendered drawing can render
    #: it again without re-executing the file — the preview pane's
    #: case, where the .kendraw has not changed and re-running it means
    #: rebuilding the part and re-running HLR for nothing. Pair it with
    #: ``draw_drawing``.
    drawing: object = None

    #: Exact configuration names from a refused pin, else ``()``.
    available: tuple = ()


# ── Runner ────────────────────────────────────────────────────────────────────

def draw_kendraw_file(
    kendraw_path: 'str | Path',
    *,
    out: Optional['str | Path'] = None,
    backend: str = 'svg',
    no_update_pins: bool = False,
    commit: bool = False,
    strict: bool = False,
    compile: bool = False,
) -> DrawResult:
    """Execute a ``.kendraw`` file and write its output to disk.

    Parameters
    ----------
    kendraw_path
        Path to a ``.kendraw`` Python file.
    out
        Output path. If ``None``, defaults to ``<kendraw stem>.<backend>``
        sitting next to the ``.kendraw`` (e.g. ``bracket.svg`` for
        ``--backend svg``, ``bracket.pdf`` for ``--backend pdf``).
    backend
        Render backend name — ``'svg'`` or ``'pdf'`` (D3+). The set of
        available backends is the keys of
        ``kenforma.drawing.backend._BACKENDS``.
    no_update_pins
        Pass through to ``Drawing.load_part`` — if True, a stale
        ``file_hash`` raises rather than warns-and-rewrites.
    commit
        If True, autocommit the ``.kendraw`` source file to git after
        a successful render. The commit message includes the backend
        name and each referenced part's file_hash pin. Source-only
        (the rendered output is NOT committed). Silent no-op if the
        ``.kendraw`` isn't in a git repo or has no changes. Failures
        log a warning but don't fail the render. See D4.1 design doc.
    compile
        ``latex`` only: run ``latexmk`` over the written ``.tex`` to
        produce the released PDF beside it. A failure is reported in
        the result's errors like any other, so a machine without TeX
        Live still gets the ``.tex`` and a run that says why there is
        no PDF (design doc D5-9).
    strict
        Turn a skipped annotation into a hard error instead of a
        warning. Off by default; on for CI-style callers that would
        rather fail than accept a drawing with a dimension missing.

    Returns
    -------
    DrawResult
        Structured result for CLI / programmatic consumption.

        ``success`` is True only when the render finished AND nothing
        was skipped: a drawing whose annotations didn't all draw is
        incomplete, whatever the renderer managed to write. Each skip
        is listed in ``warnings``, and ``output_path`` still points at
        the file, so a caller can inspect what did render.

    Notes
    -----
    Execution strategy: ``runpy.run_path`` runs the .kendraw as a top-
    level script with its own globals. We capture the namespace after
    execution and look for either an explicit ``__drawing__`` symbol
    or a ``d`` variable, in that order. If the user already called
    ``d.export(...)`` from inside the .kendraw, that writes one SVG;
    we then write another at ``out`` (defaulting to the .kendraw's
    sibling). Two files in the same place is benign; the CLI's --out
    controls the canonical output path regardless of what the script did.

    The ``no_update_pins`` flag sets ``kenforma.drawing.document._STRICT_PINS``
    around the .kendraw's execution (save+restore pattern), so every
    ``Drawing.load_part`` call inside the script picks it up — without
    the .kendraw author having to know about it. The flag is restored
    after the script runs, so it doesn't leak across calls or tests.
    """
    kendraw_path = Path(kendraw_path).resolve()
    if not kendraw_path.is_file():
        return DrawResult(
            kendraw_path=kendraw_path,
            success=False,
            errors=[f'.kendraw file not found: {kendraw_path}'],
        )
    if kendraw_path.suffix != '.kendraw':
        # Soft warning — we still try to run it. Some users may rename.
        logger.warning(
            'File %s does not have .kendraw extension; proceeding anyway.',
            kendraw_path,
        )

    # ── Execute the .kendraw as a script ────────────────────────────────────
    # runpy.run_path gives us a clean module-style execution context
    # where __file__ is set correctly — so d.load_part(__file__, ...)
    # works the way the user expects.
    #
    # The strict-pins flag is set at the module level on
    # kenforma.drawing.document so every load_part call inside the
    # .kendraw sees it. We save+restore around execution so the flag
    # doesn't leak across CLI invocations or across tests.
    from kenforma.drawing.document import _set_strict_pins, _STRICT_PINS as _prev_strict
    _set_strict_pins(no_update_pins)
    init_globals = {
        'KENFORMA_NO_UPDATE_PINS': no_update_pins,   # for user code that wants to know
    }
    # The same search root the kenforma runner scopes around a run: a
    # .kendraw's DrawingMetadata reads `customer` from kenforma.toml
    # through a default_factory, so the project has to be findable from
    # the .kendraw's own directory while the file executes. Without it,
    # `kenforma draw` on a path outside the working directory's project
    # stamps the placeholder. See kenforma/config.py.
    from kenforma.config import searching_from
    try:
        try:
            with searching_from(kendraw_path):
                namespace = runpy.run_path(
                    str(kendraw_path),
                    init_globals=init_globals,
                    run_name='__main__',
                )
        finally:
            _set_strict_pins(_prev_strict)
    except PartHashMismatchError as e:
        return DrawResult(
            kendraw_path=kendraw_path,
            success=False,
            errors=[str(e)],
            exception=f'PartHashMismatchError: {e}',
        )
    except PartLoadError as e:
        return DrawResult(
            kendraw_path=kendraw_path,
            success=False,
            errors=[str(e)],
            exception=f'PartLoadError: {e}',
            available=tuple(getattr(e, 'available', ()) or ()),
        )
    except Exception as e:
        return DrawResult(
            kendraw_path=kendraw_path,
            success=False,
            errors=[f'{type(e).__name__}: {e}'],
            exception=traceback.format_exc(),
        )

    # ── Locate the Drawing ──────────────────────────────────────────────────
    drawing = _locate_drawing(namespace)
    if drawing is None:
        return DrawResult(
            kendraw_path=kendraw_path,
            success=False,
            errors=[
                f'{kendraw_path.name}: no Drawing found in namespace. '
                f'A .kendraw must define a top-level `d` or `__drawing__` '
                f'variable holding a Drawing instance.'
            ],
        )

    # A drawing that loaded a part already knows where it came from —
    # ``load_part`` records the ``__file__`` it is handed. One that
    # loads none does not, and project configuration is found by
    # walking up from the .kendraw rather than from the working
    # directory, so tell it. Never overwritten: ``load_part``'s
    # ``caller_file`` is the more direct answer where both exist.
    if getattr(drawing, 'source_path', None) is None:
        drawing.source_path = kendraw_path.resolve()

    # ── Export (unless the .kendraw already did) ────────────────────────────
    # If output already exists at the default location and is newer than
    # the .kendraw, we assume the user called d.export() from within the
    # .kendraw and don't re-export. The check is intentionally loose; the
    # user can always pass --out to force a specific path.
    #
    # Default output extension matches the backend: 'svg' → .svg,
    # 'pdf' → .pdf, etc. Future backends register their own name.
    if out is None:
        out_path = kendraw_path.with_suffix(f'.{backend}')
    else:
        out_path = Path(out)

    result = draw_drawing(drawing, out_path, backend=backend, strict=strict,
                          compile=compile,
                          kendraw_path=kendraw_path)
    if not result.success and result.errors:
        return result

    # ── Autocommit (D4.1) ───────────────────────────────────────────────────
    # Opt-in via --commit. Soft failure: a git problem doesn't undo a
    # successful render. The .kendraw source is already on disk; nothing
    # the user did is lost. See docs/phase-d4-1-drawing-autocommit-design.md.
    # Only this entry point does it: it is the .kendraw source that gets
    # committed, and draw_drawing has no source file to commit.
    if commit:
        commit_sha, autocommit_warnings = _git_autocommit(
            kendraw_path, drawing, backend,
        )
        result = replace(
            result,
            commit_sha=commit_sha,
            warnings=list(result.warnings) + autocommit_warnings,
        )
    return result


def draw_drawing(
    drawing: 'Drawing',
    out: 'str | Path',
    *,
    backend: str = 'svg',
    strict: bool = False,
    compile: bool = False,
    kendraw_path: Optional['str | Path'] = None,
) -> DrawResult:
    """Render a ``Drawing`` that is already in hand.

    The second half of ``draw_kendraw_file``, reachable on its own. A
    caller holding a ``Drawing`` from an earlier run — the preview pane
    re-rendering an unchanged .kendraw at a new scale, say — can render
    it again without re-executing the file, which would rebuild the
    part and re-run HLR to arrive at the same object.

    Same ``DrawResult`` contract as ``draw_kendraw_file``, including
    the part that matters: **a skipped annotation is not a success.**
    The file on disk would be missing a dimension, and
    ``tests/test_drawings_sweep.py`` exists because a drawing can
    render "fine" and be incomplete.

    Parameters
    ----------
    drawing
        The ``Drawing`` to render.
    out
        Output path. Unlike ``draw_kendraw_file`` there is no .kendraw
        to derive a default from, so this is required.
    backend, strict, compile
        As ``Drawing.export``.
    kendraw_path
        Only for the result's provenance field, so a caller that does
        know where the drawing came from can say so. Nothing is read
        from it and it is never executed.

    Notes
    -----
    Autocommit is deliberately not offered here. ``--commit`` commits
    the .kendraw *source*, and a caller passing a live ``Drawing`` has
    no source file to commit — offering the flag would either be a
    silent no-op or would commit something the caller did not name.
    """
    out_path = Path(out)
    source = Path(kendraw_path) if kendraw_path is not None else out_path

    try:
        written = drawing.export(out_path, backend=backend, strict=strict,
                                 compile=compile)
    except Exception as e:
        return DrawResult(
            kendraw_path=source,
            success=False,
            errors=[f'{type(e).__name__} during export: {e}'],
            exception=traceback.format_exc(),
            drawing=drawing,
        )

    # ── Skipped annotations ─────────────────────────────────────────────────
    # An annotation the backend could not draw doesn't stop the render,
    # but it does mean the file on disk is missing a dimension.
    skip_warnings = [str(s) for s in getattr(drawing, 'last_export_skips', ())]

    return DrawResult(
        kendraw_path=source,
        success=not skip_warnings,
        output_path=written,
        warnings=skip_warnings,
        drawing=drawing,
    )


def _git_autocommit(
    kendraw_path: Path,
    drawing: 'Drawing',
    backend_name: str,
) -> tuple:
    """Autocommit a .kendraw source file after a successful render.

    Source-only commits (the rendered output is NOT staged). Walks
    upward from the .kendraw to find the enclosing git repo, then
    stages the source and commits with a structured autodraw message.

    Returns
    -------
    (commit_sha, warnings)
        ``commit_sha`` is the SHA of the newly-created commit, or
        ``None`` if no commit was created (not in a repo, nothing to
        commit, or commit failed). ``warnings`` is a list of strings
        describing any non-fatal issues encountered.

    Failure stance is soft per the D4.1 design doc — any git failure
    logs a warning but doesn't raise. The render itself succeeded;
    that's the primary contract.
    """
    import subprocess

    warnings: list = []
    repo = _find_git_repo(kendraw_path)
    if repo is None:
        warnings.append(
            f'--commit requested but {kendraw_path.parent} is not inside '
            f'a git repo; skipping'
        )
        return None, warnings

    # Stage the .kendraw source. Use repo-relative path so the commit
    # message and git output are clean.
    try:
        kendraw_rel = kendraw_path.resolve().relative_to(repo)
    except ValueError:
        # Shouldn't happen given _find_git_repo found it, but defensive.
        warnings.append(
            f'.kendraw path {kendraw_path} not relative to repo {repo}; '
            f'skipping commit'
        )
        return None, warnings

    add_result = subprocess.run(
        ['git', 'add', '--', str(kendraw_rel)],
        cwd=repo, capture_output=True, text=True,
        encoding='utf-8', errors='replace',
    )
    if add_result.returncode != 0:
        warnings.append(
            f'git add failed: {add_result.stderr.strip()}'
        )
        return None, warnings

    # Build the commit message.
    message = _build_autocommit_message(kendraw_rel, drawing, backend_name)

    # Use --allow-empty-message=false (default); rely on the user-supplied
    # message. Suppress stdout; we'll read git rev-parse to get the SHA.
    commit_result = subprocess.run(
        ['git', 'commit', '-m', message],
        cwd=repo, capture_output=True, text=True,
        encoding='utf-8', errors='replace',
    )
    if commit_result.returncode != 0:
        # Detect the no-op case (commit returned non-zero but nothing
        # was actually wrong). Git uses two phrasings depending on
        # whether the working tree is fully clean or has untracked files:
        #   - "nothing to commit, working tree clean"
        #     (no untracked files exist; tracked files unchanged)
        #   - "nothing added to commit but untracked files present"
        #     (THIS is the common case for kenforma — the rendered SVG/
        #     PDF sits next to the .kendraw and isn't gitignored, so
        #     it's untracked; the .kendraw itself is unchanged.)
        # Both are silent successes from our perspective: the user
        # rendered an unchanged .kendraw and we correctly didn't
        # create a redundant commit.
        combined = (commit_result.stdout + commit_result.stderr).lower()
        if ('nothing to commit' in combined
                or 'nothing added' in combined
                or 'no changes added' in combined):
            return None, warnings
        warnings.append(
            f'git commit failed: {commit_result.stderr.strip() or commit_result.stdout.strip()}'
        )
        return None, warnings

    # Capture the new commit's SHA for the DrawResult.
    sha_result = subprocess.run(
        ['git', 'rev-parse', '--short', 'HEAD'],
        cwd=repo, capture_output=True, text=True,
        encoding='utf-8', errors='replace',
    )
    if sha_result.returncode == 0:
        return sha_result.stdout.strip(), warnings
    # Commit succeeded but rev-parse failed — odd but possible. Return
    # a non-None sentinel so the caller knows a commit happened.
    return 'HEAD', warnings


def _build_autocommit_message(
    kendraw_rel: Path,
    drawing: 'Drawing',
    backend_name: str,
) -> str:
    """Compose the autocommit message body.

    Format::

        autodraw: drawings/bracket.kendraw

        backend: pdf
        part: examples/bracket.kenforma @ sha256:e4d5f8c2a1b3...

    The subject line is greppable (``git log --grep autodraw``) and the
    body's ``part:`` lines record which part-revision each render
    targeted (``git log --grep "@ sha256:e4d5f8c2"``).
    """
    lines = [f'autodraw: {kendraw_rel}', '', f'backend: {backend_name}']
    for ref in drawing.part_refs:
        # ref.path is absolute; show it relative to repo for readability
        # when possible, else fall back to the absolute string.
        try:
            ref_path_str = str(ref.path)
        except Exception:
            ref_path_str = '<unresolvable>'
        pin = ref.file_hash if ref.file_hash else 'unpinned'
        lines.append(f'part: {ref_path_str} @ {pin}')
    return '\n'.join(lines)


def _find_git_repo(path: Path) -> Optional[Path]:
    """Walk upward from ``path`` to find the nearest ``.git`` directory.

    Returns the repo root (the directory containing ``.git/``), or
    ``None`` if no repo is found within ~10 parent directories.
    Duplicates ``mainwindow.py::_git_repo`` since ``_runner.py``
    shouldn't depend on UI code; possible future refactor to
    ``kenforma/util/git.py``.
    """
    check = path.resolve().parent
    for _ in range(10):
        if (check / '.git').exists():
            return check
        parent = check.parent
        if parent == check:    # reached filesystem root
            break
        check = parent
    return None


def _locate_drawing(namespace: dict) -> Optional[Drawing]:
    """Find a Drawing instance in a post-execution namespace.

    Resolution order:
      1. ``__drawing__`` — the explicit hook for users who name their
         Drawing something idiosyncratic
      2. ``d`` — the conventional shorthand from the design doc
      3. Anything else: any Drawing instance at the top level (single
         match only; multiple matches are ambiguous and return None).
    """
    for name in ('__drawing__', 'd'):
        v = namespace.get(name)
        if isinstance(v, Drawing):
            return v
    # Fall back: scan all top-level values for a Drawing.
    drawings = [v for k, v in namespace.items()
                if isinstance(v, Drawing) and not k.startswith('__')]
    if len(drawings) == 1:
        return drawings[0]
    return None


# ── CLI parser registration ───────────────────────────────────────────────────

def add_draw_subparser(subparsers) -> None:
    """Register the ``draw`` subcommand on the kenforma CLI parser.

    Called from ``kenforma/runner.py:main()`` so the existing CLI
    (``check``, ``run``) gains a ``draw`` command without growing a
    second binary.
    """
    p = subparsers.add_parser(
        'draw',
        help='Render a .kendraw file to SVG (Phase D2).',
        description='Execute a .kendraw file and write its SVG output. '
                    'In Phase D2 the SVG is minimal (sheet outline + a '
                    'placeholder); real view and dimension rendering '
                    'lands in Commits 3-5.',
    )
    p.add_argument(
        'kendraw_path',
        help='Path to the .kendraw file to render.',
    )
    p.add_argument(
        '--out', '-o',
        default=None,
        help='Output path. Defaults to <stem>.<backend-ext> next to '
             'the .kendraw (e.g. <stem>.svg for --backend svg, '
             '<stem>.pdf for --backend pdf).',
    )
    # Pull available backends from the registry rather than hardcoding,
    # so each new backend (PDF in D3, LaTeX in D5, DXF in D6) becomes
    # available on the CLI without a separate edit here.
    from kenforma.drawing.backend import _BACKENDS
    _backend_choices = sorted(_BACKENDS)
    p.add_argument(
        '--backend',
        default='svg',
        choices=_backend_choices,
        help=f'Render backend. Available: {", ".join(_backend_choices)}.',
    )
    p.add_argument(
        '--compile',
        action='store_true',
        help='LaTeX backend only: run latexmk over the written .tex to '
             'produce the released PDF beside it. Without TeX Live the '
             '.tex is still written and the run reports why there is no '
             'PDF.',
    )
    p.add_argument(
        '--no-update-pins',
        action='store_true',
        help='Treat file-hash mismatches as errors instead of warning + '
             'autorewriting the pin. Use for release-mode validation.',
    )
    p.add_argument(
        '--strict',
        action='store_true',
        help='Fail on the first annotation the backend cannot draw, '
             'instead of skipping it and warning. Without this a skip '
             'still makes the run unsuccessful — the drawing is missing '
             'a dimension — but the rest of the sheet is written.',
    )
    p.add_argument(
        '--commit',
        action='store_true',
        help='Autocommit the .kendraw source to git after a successful '
             'render. Source-only (rendered output is not committed). '
             'Silent no-op if not in a git repo or .kendraw unchanged. '
             'Commit message includes the backend and the file_hash pin '
             'of each referenced part — see D4.1 design doc.',
    )
    p.add_argument(
        '--list-faces',
        action='store_true',
        help='Instead of rendering, list the NamedFace identifiers '
             'available on every Part the .kendraw loads. Useful for '
             'authoring: a .kendraw can only reference faces that exist '
             "on the part, and D1's propagation rules aren't always "
             'obvious from the .kenforma source.',
    )


def run_draw_subcommand(args) -> int:
    """Execute the ``draw`` subcommand and return the CLI exit code."""
    # Surface the same WARNING-level messages that show up in interactive
    # use — without a handler the warnings go to /dev/null by default.
    logging.basicConfig(
        level=logging.WARNING,
        format='%(levelname)s: %(message)s',
        force=False,
    )

    if args.list_faces:
        return _run_list_faces(args.kendraw_path)

    result = draw_kendraw_file(
        args.kendraw_path,
        out=args.out,
        backend=args.backend,
        compile=args.compile,
        no_update_pins=args.no_update_pins,
        commit=args.commit,
        strict=getattr(args, 'strict', False),
    )
    if result.success:
        print(f'Wrote {result.output_path}', file=sys.stdout)
        # Surface autocommit result.
        if args.commit:
            if result.commit_sha:
                print(
                    f'Committed: autodraw: {result.kendraw_path.name} '
                    f'(sha: {result.commit_sha})',
                    file=sys.stdout,
                )
            elif result.warnings:
                for w in result.warnings:
                    print(f'Warning: {w}', file=sys.stderr)
            else:
                # No SHA + no warnings = "nothing to commit" silent no-op.
                print('(no changes to commit)', file=sys.stdout)
        return 0
    # Failure. A skipped annotation produces warnings and no errors —
    # the file was written but is missing a dimension — so say which,
    # and still name the output so the user can look at what did draw.
    for line in result.errors:
        print(f'ERROR: {line}', file=sys.stderr)
    if result.warnings and not result.errors:
        # Each skip already went out as a WARNING log line above — this
        # is the conclusion that goes with the non-zero exit, not a
        # repeat of them.
        print(
            f'ERROR: {len(result.warnings)} annotation(s) could not be drawn '
            f'(listed above). The sheet was written without them.',
            file=sys.stderr,
        )
    if result.output_path is not None:
        print(f'Wrote {result.output_path} (incomplete)', file=sys.stdout)
    if result.exception:
        print(file=sys.stderr)
        print(result.exception, file=sys.stderr)
    return 1


def _run_list_faces(kendraw_path: 'str | Path') -> int:
    """Print every NamedFace on every Part the .kendraw loads.

    Runs the .kendraw far enough to populate ``Drawing.part_refs``,
    then enumerates each registered Part's ``named_faces()``.
    No HLR, no rendering — much faster than a full render and
    useful for finding face identifiers before writing dimensions.
    """
    kendraw_path = Path(kendraw_path).resolve()
    if not kendraw_path.is_file():
        print(f'ERROR: {kendraw_path} not found', file=sys.stderr)
        return 1

    try:
        namespace = runpy.run_path(
            str(kendraw_path),
            run_name='__kendraw__',
        )
    except Exception as e:
        print(f'ERROR: failed to execute {kendraw_path.name}: {e}',
              file=sys.stderr)
        print(file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        return 1

    drawing = _locate_drawing(namespace)
    if drawing is None:
        print(
            f'ERROR: no Drawing found in {kendraw_path.name}. '
            f'Expected a top-level `d` or `__drawing__` variable.',
            file=sys.stderr,
        )
        return 1

    if not drawing.part_refs:
        print(f'(no parts loaded in {kendraw_path.name})')
        return 0

    for ref in drawing.part_refs:
        part = ref.part
        faces = part.named_faces()
        print(f'\n{part.name}  ({len(faces)} named faces)')
        print('=' * (len(part.name) + 24))
        for f in faces:
            print(f'  {f.identifier}')
    return 0


# ── kenforma autodim subcommand (D4.2.e) ──────────────────────────────────────

def add_autodim_subparser(subparsers) -> None:
    """Register the ``autodim`` subcommand on the kenforma CLI parser.

    ``kenforma autodim drawings/bracket.kendraw`` runs the
    deterministic auto-dim pipeline (D4.2's three rules + layout pass)
    on the .kendraw and prints a ready-to-paste Python snippet to
    stdout.

    Output goes to stdout for clean piping::

        $ kenforma autodim drawings/bracket.kendraw | pbcopy

    Errors and informational warnings go to stderr.
    """
    p = subparsers.add_parser(
        'autodim',
        help='Auto-generate dimension suggestions for a .kendraw '
             '(D4.2 deterministic phase).',
        description=(
            'Read a .kendraw, walk the part\'s feature catalog, and '
            'emit Python snippets for the dimensions the part probably '
            'needs (diametral on holes, linear on bounding-box axes, '
            'baseline on hole patterns). Snippets print to stdout; '
            'paste them into your .kendraw before d.export(...). '
            'Notes go to stderr for cases where the catalog sees '
            'geometry but no named-face anchor is available (e.g. '
            '\'this part has a 152.4mm X-axis footprint but the side '
            'faces aren\'t named\'). See the D4.2 design docs for the '
            'rule set and limitations.'
        ),
    )
    p.add_argument(
        'kendraw_path',
        nargs='?',
        default=None,
        help='Path to the .kendraw file to analyse. Optional only with '
             '--init-rubric, which analyses nothing.',
    )
    p.add_argument(
        '--init-rubric',
        action='store_true',
        help='Write the rubric scaffold (the 11 conventions, values '
             'blank) to ~/.kenforma/autodim_rubric.md and exit. Never '
             'overwrites an existing rubric.',
    )


def run_autodim_subcommand(args) -> int:
    """Entry point for ``kenforma autodim``.

    Executes the .kendraw to obtain the Drawing + Part instances,
    introspects the resulting namespace for view-variable names,
    runs the deterministic auto-dim pipeline, and prints the
    assembled snippet to stdout.

    ``--init-rubric`` short-circuits all of that: it writes the rubric
    scaffold and returns without reading a .kendraw.

    Failure modes:
      - .kendraw missing → exit 1, stderr error
      - .kendraw raises during execution → exit 1, stderr trace
      - .kendraw has no Drawing or no Part → exit 1, stderr message
      - Auto-dim pipeline raises → exit 1, stderr trace
      - ``--init-rubric`` when a rubric already exists → exit 1,
        stderr message, the existing file untouched

    Always exits 0 even when the rules produce no intents (a
    nothing-to-dimension part is a valid outcome, not an error).
    """
    import logging
    import sys

    logging.basicConfig(
        level=logging.WARNING,
        format='%(levelname)s: %(message)s',
        force=False,
    )

    # ── --init-rubric: write the scaffold and stop ────────────────────────
    if getattr(args, 'init_rubric', False):
        from kenforma.drawing.autodim import write_rubric_template
        try:
            written = write_rubric_template()
        except OSError as e:
            # FileExistsError (a rubric is already there) or an
            # unwritable home directory. Either way, say what happened.
            print(f'ERROR: {e}', file=sys.stderr)
            return 1
        print(f'Wrote the auto-dim rubric scaffold to {written}',
              file=sys.stderr)
        print('Fill in the conventions that differ from ASME Y14.5; '
              'anything left blank falls back to the standard.',
              file=sys.stderr)
        return 0

    if args.kendraw_path is None:
        print('ERROR: kendraw_path is required (it is optional only '
              'with --init-rubric).', file=sys.stderr)
        return 1

    # Everything from here — executing the .kendraw, locating the
    # Drawing and Part, running the deterministic rules — lives in
    # autodim_for_kendraw so the UI can call it too. This function is
    # the printer: stderr for the messages, stdout for the suggestions,
    # exit 1 if anything went wrong.
    from kenforma.drawing.autodim_api import autodim_for_kendraw

    run = autodim_for_kendraw(args.kendraw_path)
    for message in run.errors:
        print(message, file=sys.stderr)
    if run.text:
        print(run.text, file=sys.stdout)
    return 1 if run.errors else 0


