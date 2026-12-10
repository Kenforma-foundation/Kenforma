"""
kenforma.ui.drawing_preview_controller
======================================
Plain-Python layer behind the drawing preview — no Qt import.

What this is
------------
``kenforma.drawing.draw_kendraw_file`` executes a ``.kendraw`` and
writes its sheet to disk. The preview wants the same render, but in a
scratch location rather than beside the author's source, and it wants
the skipped annotations pulled apart from the other warnings so the
panel can say how many there were.

Two rules from the drawing runner shape everything here:

1. **A skipped annotation makes ``success`` False but still writes the
   file.** An incomplete sheet is not a failed render — the drawing is
   there, a dimension is missing from it. So "can I show this?" and "is
   this complete?" are different questions, and this module answers
   them separately as ``ok`` and ``complete``. Showing a sheet while
   saying nothing about the three dimensions that did not draw is the
   failure mode worth designing against.

2. **``out=None`` writes next to the ``.kendraw``.** Fine for the CLI,
   wrong for a preview that re-renders on every F5 — it would drop a
   ``bracket.svg`` into the author's project directory each time. The
   preview always passes an explicit path under a scratch directory.
"""

from __future__ import annotations

import hashlib
import re
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

#: Backends this panel offers. The drawing package has the authoritative
#: list; these are the two the UI exposes.
SVG_BACKEND = 'svg'
PDF_BACKEND = 'pdf'

#: The suffix the preview applies to.
KENDRAW_SUFFIX = '.kendraw'

#: What the backend prefixes every skipped-annotation warning with. Kept
#: as a literal rather than imported so this module does not pull the
#: backend package in just to read a string; a test pins the two equal.
SKIP_PREFIX = 'Annotation skipped'

#: ``Annotation skipped — LinearDimension: reason text``
_SKIP_RE = re.compile(
    r'^' + re.escape(SKIP_PREFIX) + r'\s*[—-]\s*(?P<type>[^:]+):\s*(?P<reason>.*)$'
)


# ── Skips ─────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class SkipEntry:
    """One annotation the backend could not draw."""

    annotation_type: str
    reason:          str
    text:            str

    def __str__(self) -> str:
        return self.text


def is_skip_warning(text: str) -> bool:
    """True for a warning that reports a skipped annotation.

    ``DrawResult.warnings`` mixes skips with unrelated messages (a soft
    autocommit failure, for instance), and only the skips belong in the
    "N annotations skipped" count.
    """
    return str(text).strip().startswith(SKIP_PREFIX)


def parse_skip(text: str) -> SkipEntry:
    """Split a skip warning into its type and reason.

    Falls back to the whole string as the reason if the message does not
    match the expected shape — a changed format should degrade to a
    less tidy list, never to a crash or a lost warning.
    """
    raw = str(text).strip()
    m = _SKIP_RE.match(raw)
    if m is None:
        return SkipEntry(annotation_type='annotation', reason=raw, text=raw)
    return SkipEntry(annotation_type=m.group('type').strip(),
                     reason=m.group('reason').strip(), text=raw)


def split_warnings(warnings) -> tuple[tuple, tuple]:
    """``(skips, other_warnings)`` from a DrawResult's warnings."""
    skips: list = []
    other: list = []
    for w in warnings or ():
        (skips if is_skip_warning(w) else other).append(w)
    return tuple(parse_skip(s) for s in skips), tuple(str(o) for o in other)


def skip_summary(skips) -> str:
    """The header phrase for a run's skips, or '' when nothing skipped."""
    n = len(skips)
    if not n:
        return ''
    return f'{n} annotation{"s" if n != 1 else ""} skipped'


# ── Where a preview render goes ───────────────────────────────────────────────

def preview_dir() -> Path:
    """A scratch directory for preview renders.

    One per user per process family, under the system temp dir, so
    repeated F5s overwrite rather than accumulate and nothing lands in
    the author's project folder.
    """
    d = Path(tempfile.gettempdir()) / 'kenforma-preview'
    d.mkdir(parents=True, exist_ok=True)
    return d


def preview_path_for(kendraw_path, *, backend: str = SVG_BACKEND,
                     directory=None) -> Path:
    """The scratch file this drawing's preview renders to."""
    stem = Path(kendraw_path).stem or 'drawing'
    base = Path(directory) if directory is not None else preview_dir()
    return base / f'{stem}.{backend}'


# ── Results ───────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DrawingRenderResult:
    """What one render produced.

    ``ok`` means there is a sheet to show or hand to the user;
    ``complete`` means nothing was skipped while drawing it. A render
    can be ok and incomplete, which is the case this panel exists to
    make visible.
    """

    ok:       bool
    path:     Optional[Path] = None
    svg_text: str = ''
    skips:    tuple = ()
    warnings: tuple = ()
    error:    str = ''
    detail:   str = ''
    backend:  str = SVG_BACKEND

    #: The ``Drawing`` this sheet was rendered from, when there is one.
    #: Carried so a consumer that has only the result — the preview
    #: panel, which is handed one by a worker thread — can ask where the
    #: views are without executing the file a third time. Out of
    #: equality and repr: it is the object the render used, not part of
    #: what the render *says*, and two results describing the same sheet
    #: should not compare unequal because one came from the cache.
    drawing:  object = field(default=None, compare=False, repr=False)

    #: Exact configuration names from a refused pin, else ``()``.
    available: tuple = ()

    @property
    def complete(self) -> bool:
        return self.ok and not self.skips

    def summary(self) -> str:
        """One line for the panel header and the status bar."""
        if not self.ok:
            return 'not rendered'
        skipped = skip_summary(self.skips)
        return skipped if skipped else 'complete'


# ── What a right-click on the sheet offers ────────────────────────────────────

#: Entry keys. The widget dispatches on these, never on label text —
#: the same rule the assembly context menu and the mate palette follow.
#: ``move_views`` still spells what it always did, though the mode it
#: names now picks dimensions up as well (U1 item 3): the key is what
#: settings and callers store, and renaming one to match a label is how
#: a stored key stops matching.
SHEET_MOVE_VIEWS = 'move_views'
SHEET_FIT = 'fit'
SHEET_ACTUAL_SIZE = 'actual_size'
SHEET_SUGGEST = 'suggest_dimensions'
SHEET_EXPORT_PDF = 'export_pdf'
SHEET_EXPORT_SVG = 'export_svg'
SHEET_RERENDER = 'rerender'
SHEET_SHOW_3D = 'show_3d'
SHEET_ZOOM_VIEW = 'zoom_view'
SHEET_SHOW_PART_3D = 'show_part_3d'
SHEET_DRAG_DIMENSION = 'drag_dimension'
SHEET_COPY_SNIPPET = 'copy_snippet'

#: Right-click target. ``sheet`` is empty paper, ``view`` a view footprint,
#: ``dimension`` a dimension line. Each list is at most eight items.
SHEET_TARGET_SHEET = 'sheet'
SHEET_TARGET_VIEW = 'view'
SHEET_TARGET_DIMENSION = 'dimension'


def sheet_menu_entries(*, has_sheet: bool, move_mode: bool,
                       movable_views: int,
                       resizable_dimensions: int = 0,
                       target: str = SHEET_TARGET_SHEET,
                       can_suggest: bool = True,
                       can_export: bool = True,
                       can_show_3d: bool = True) -> list:
    """The ring a right-click on the drawing preview opens.

    Plain Python so the rules — which entries appear, which are enabled,
    what the toggle reads as — are testable without a display.

    The list depends on what was under the pointer (sheet, view, or
    dimension). Within one target the rows stay put and grey out with a
    reason, so a ring can still teach those directions. Proposed API
    rows (section view, delete, Modifiers…) are omitted until the
    Drawings seat ships them. Part markup is not on this menu.
    """
    from kenforma.ui.radial_menu_model import RadialItem

    def why_sheet(ok: bool, reason: str) -> str:
        return '' if ok else reason

    no_sheet = 'No sheet is rendered'
    no_pick = ('Run the drawing again (F5) so the preview knows '
               'where the views and dimensions are')
    can_edit = bool(has_sheet and (movable_views or resizable_dimensions))

    if target == SHEET_TARGET_VIEW:
        return [
            RadialItem(
                key=SHEET_MOVE_VIEWS, label='Move view',
                enabled=can_edit, checked=bool(move_mode),
                tooltip=why_sheet(can_edit, no_pick),
            ),
            RadialItem(
                key=SHEET_ZOOM_VIEW, label='Zoom to this view',
                enabled=bool(has_sheet),
                tooltip=why_sheet(has_sheet, no_sheet),
            ),
            RadialItem(
                key=SHEET_SHOW_PART_3D, label='Show part in 3D',
                enabled=bool(can_show_3d),
                tooltip=why_sheet(can_show_3d, 'No 3D reference for this drawing'),
            ),
        ]

    if target == SHEET_TARGET_DIMENSION:
        can_drag = bool(has_sheet and resizable_dimensions)
        return [
            RadialItem(
                key=SHEET_DRAG_DIMENSION, label='Drag to reposition',
                enabled=can_drag, checked=bool(move_mode),
                tooltip=why_sheet(can_drag, no_pick),
            ),
            RadialItem(
                key=SHEET_COPY_SNIPPET, label='Copy snippet',
                enabled=bool(has_sheet),
                tooltip=why_sheet(has_sheet, no_sheet),
            ),
        ]

    return [
        RadialItem(
            key=SHEET_MOVE_VIEWS,
            label='Edit sheet',
            enabled=can_edit,
            checked=bool(move_mode),
            tooltip=why_sheet(can_edit, no_pick),
        ),
        RadialItem(key=SHEET_FIT, label='Fit sheet', enabled=bool(has_sheet),
                   tooltip=why_sheet(has_sheet, no_sheet)),
        RadialItem(key=SHEET_ACTUAL_SIZE, label='Actual size',
                   enabled=bool(has_sheet),
                   tooltip=why_sheet(has_sheet, no_sheet)),
        RadialItem(key=SHEET_SUGGEST, label='Suggest dimensions',
                   enabled=bool(can_suggest),
                   tooltip=why_sheet(can_suggest, 'Open a .kendraw drawing first')),
        RadialItem(key=SHEET_EXPORT_PDF, label='Export PDF…',
                   enabled=bool(can_export),
                   tooltip=why_sheet(can_export, 'Open a .kendraw drawing to export')),
        RadialItem(key=SHEET_EXPORT_SVG, label='Export SVG…',
                   enabled=bool(can_export),
                   tooltip=why_sheet(can_export, 'Open a .kendraw drawing to export')),
        RadialItem(key=SHEET_RERENDER, label='Re-render',
                   enabled=bool(can_suggest),
                   tooltip='' if can_suggest else 'Open a .kendraw drawing first'),
        RadialItem(key=SHEET_SHOW_3D, label='Show 3D reference',
                   enabled=bool(can_show_3d),
                   tooltip=why_sheet(can_show_3d, 'No 3D reference for this drawing')),
    ]


def _error_text(result) -> tuple[str, str]:
    """``(headline, detail)`` from a DrawResult.

    The runner's errors are often multi-line — the first line names the
    problem, the rest tells you what to do about it ("Install with:
    conda install …"). The headline goes to the status bar and the
    panel header; the whole entry goes to the error panel, where there
    is room for it.

    The traceback in ``exception`` is a last resort: it is the least
    useful thing to show a user and it is never the first choice.
    """
    for entry in (getattr(result, 'errors', None) or ()):
        text = str(entry).strip()
        if text:
            return text.splitlines()[0].strip(), text
    exception = getattr(result, 'exception', None)
    if exception:
        detail = str(exception).strip()
        return detail.splitlines()[0].strip(), detail
    return '', ''


# ── Re-rendering without re-executing ─────────────────────────────────────────

#: Read in one go; a .kendraw and a .kenforma are source files, not data.
_HASH_CHUNK = 1 << 20


def file_digest(path) -> str:
    """SHA-256 of a file's bytes, or ``''`` if it cannot be read.

    An unreadable file returns the empty digest, which never equals a
    real one -- so a source that vanished or turned unreadable always
    invalidates rather than silently matching.
    """
    digest = hashlib.sha256()
    try:
        with open(path, 'rb') as handle:
            while True:
                chunk = handle.read(_HASH_CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError:
        return ''
    return digest.hexdigest()


def source_fingerprint(kendraw_path, drawing=None) -> tuple:
    """What a rendered ``Drawing`` was built from, by content.

    The ``.kendraw`` itself, plus every ``.kenforma`` it loaded --
    ``Drawing.part_refs`` records those, so a sheet does not go stale
    when the part behind it is edited but the drawing is not.

    Sorted, so two runs that loaded the same parts in a different order
    compare equal.
    """
    entries = [(str(Path(kendraw_path)), file_digest(kendraw_path))]
    for ref in (getattr(drawing, 'part_refs', None) or ()):
        ref_path = getattr(ref, 'path', None)
        if ref_path is None:
            continue
        entries.append((str(Path(ref_path)), file_digest(ref_path)))
    return tuple(sorted(entries))


class DrawingCache:
    """The last rendered ``Drawing``, reusable while its sources match.

    Executing a ``.kendraw`` rebuilds the part and re-runs the HLR
    projection to arrive at an object identical to the one the previous
    render already had. ``kenforma.drawing.draw_drawing`` renders a
    ``Drawing`` in hand, so an unchanged drawing costs a write rather
    than a rebuild.

    **The invalidation rule**, in full, because a stale sheet is worse
    than a slow one:

    1. Nothing cached -> execute.
    2. A different ``.kendraw`` than the cached one -> execute.
    3. The ``.kendraw``'s bytes changed -> execute.
    4. Any ``.kenforma`` the drawing loaded has changed bytes -> execute.
    5. A render that produced no ``Drawing`` caches nothing.
    6. Otherwise -> reuse.

    Content hashes rather than mtimes: the editor autosaves on every
    run, so an mtime moves when nothing about the drawing did, which
    would make the cache never hit -- the one case it exists for.

    **Known limitation.** A ``.kendraw`` that imports a helper module of
    its own is not tracked: ``part_refs`` records parts, and nothing
    records arbitrary imports. Editing such a helper and pressing F5
    leaves the preview showing the previous sheet until the drawing or
    a part changes. Stated in the PR; the complete fix is for the runner
    to hand back the ``Drawing`` it has already built during the run.

    **That API exists now**: ``RunResult.drawing`` (round ten), carrying
    the Drawing a ``.kendraw`` run built, beside ``part`` and
    ``assembly``. Pass it to ``render_drawing(..., _reuse=...)`` and this
    cache — and the import-tracking hole above — goes away. Left in place
    until this seat makes that switch, because a preview that works is
    worth more than one fewer class.

    One entry. The preview shows one sheet at a time, and holding a
    second ``Drawing`` (with its part) alive buys nothing.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._path: Optional[Path] = None
        self._fingerprint: tuple = ()
        self._drawing = None

    def get(self, kendraw_path):
        """The cached ``Drawing`` for this path, or None to re-execute."""
        path = Path(kendraw_path)
        with self._lock:
            if self._drawing is None or self._path != path:
                return None
            current = source_fingerprint(path, self._drawing)
            if current != self._fingerprint:
                return None
            return self._drawing

    def store(self, kendraw_path, drawing) -> None:
        """Remember ``drawing`` as the render of ``kendraw_path``."""
        if drawing is None:
            self.clear()
            return
        path = Path(kendraw_path)
        fingerprint = source_fingerprint(path, drawing)
        with self._lock:
            self._path = path
            self._fingerprint = fingerprint
            self._drawing = drawing

    def clear(self) -> None:
        with self._lock:
            self._path = None
            self._fingerprint = ()
            self._drawing = None

    def _held(self, kendraw_path):
        """The ``Drawing`` last stored for this path, current or not.

        No fingerprint check, unlike :meth:`get`: the fit check wants
        the sheet the user was looking at before this render, which is
        exactly the stale entry ``get`` refuses (#4332 UXC FU-1).
        """
        path = Path(kendraw_path)
        with self._lock:
            return self._drawing if self._path == path else None


#: Process-wide, because the worker that renders is constructed in two
#: places and threading a cache through Qt constructors buys nothing.
#: Safe as global state in a way the plane-visibility set was not: a
#: hash mismatch always re-executes, so the worst a stale entry can do
#: is be ignored.
_CACHE = DrawingCache()

#: Sentinel: ``cache=None`` means "do not cache", which is different
#: from "not specified".
_DEFAULT_CACHE = object()


# ── Did a sheet change push views off the frame? ──────────────────────────────

#: Overshoot below this is antialiasing, not a view off the frame.
_FIT_TOLERANCE_MM = 0.05

#: Frame sides in the order a warning names them.
_FIT_SIDES = ('left', 'right', 'bottom', 'top')


def _sheet_key(sheet) -> Optional[tuple]:
    """``(width mm, height mm, scale)`` of a sheet, or None for none."""
    from kenforma.drawing.sheet import parse_scale_ratio
    if sheet is None:
        return None
    try:
        return (round(float(sheet.width_mm), 3),
                round(float(sheet.height_mm), 3),
                round(parse_scale_ratio(sheet.scale), 9))
    except (AttributeError, TypeError, ValueError):
        return None


def _crossings(sheet, boxes) -> dict:
    """``{(view index, where): overshoot mm}`` for boxes off the frame.

    ``where`` is a side of the drawn frame (the border, inset by the
    format margin) or ``'title block'``. A box that crosses a side by
    less than :data:`_FIT_TOLERANCE_MM` does not count.
    """
    from kenforma.drawing.layout.sheet_format import (
        format_margin_mm,
        title_block_origin,
    )
    from kenforma.drawing.layout.title_block import (
        TITLE_BLOCK_HEIGHT_MM,
        TITLE_BLOCK_WIDTH_MM,
    )
    margin = format_margin_mm(sheet)
    left, bottom = margin, margin
    right = float(sheet.width_mm) - margin
    top = float(sheet.height_mm) - margin
    tb_x, tb_y = title_block_origin(sheet)
    out = {}
    for box in boxes:
        over = {
            'left': left - box.x_min, 'right': box.x_max - right,
            'bottom': bottom - box.y_min, 'top': box.y_max - top,
        }
        for side in _FIT_SIDES:
            if over[side] > _FIT_TOLERANCE_MM:
                out[(box.index, side)] = over[side]
        wide = (min(box.x_max, tb_x + TITLE_BLOCK_WIDTH_MM)
                - max(box.x_min, tb_x))
        tall = (min(box.y_max, tb_y + TITLE_BLOCK_HEIGHT_MM)
                - max(box.y_min, tb_y))
        if wide > _FIT_TOLERANCE_MM and tall > _FIT_TOLERANCE_MM:
            out[(box.index, 'title block')] = 0.0
    return out


def _scaled(box, factor):
    """``box`` grown or shrunk by ``factor`` about its own centre."""
    cx, cy = box.centre
    half_w = (box.x_max - box.x_min) * factor / 2.0
    half_h = (box.y_max - box.y_min) * factor / 2.0
    return type(box)(box.index, box.label, cx - half_w, cy - half_h,
                     cx + half_w, cy + half_h, box.exact)


def _fit_scale(drawing, boxes, added) -> Optional[str]:
    """The largest standard scale below this one at which the views
    named in ``added`` sit wholly inside the frame, clear of the title
    block.

    Only views that inherit the sheet scale shrink; a view with its own
    scale stays as it is, so a crossing it causes has no scale answer.
    Shrinking about the view's centre never makes a new crossing.
    """
    from kenforma.drawing.layout.lead_rulings import (
        INCH_SHEET_EXTRA_SCALES,
        ISO_5455_PREFERRED,
        format_scale_pair,
        sheet_is_inch,
    )
    sheet = drawing.sheet
    views = list(getattr(drawing, 'views', None) or ())
    inheriting = {
        box.index for box in boxes
        if box.index < len(views)
        and getattr(views[box.index], 'scale', None) is None
    }
    named = {index for index, _where in added}
    if not named <= inheriting:
        return None
    # A view centred on the title block never shrinks off it: only
    # the tolerance lets a near-point "clear" it, so 2:1 on A4 offered
    # 1:500 (#4342 UXC r779_ MEDIUM). Offer no scale for it.
    if any(_centre_on_title_block(sheet, box) for box in boxes
           if box.index in named):
        return None
    current = _sheet_key(sheet)[2]
    pairs = list(ISO_5455_PREFERRED)
    if sheet_is_inch(sheet):
        pairs.extend(INCH_SHEET_EXTRA_SCALES)
    pairs.sort(key=lambda pair: pair[0] / pair[1], reverse=True)
    for pair in pairs:
        ratio = pair[0] / pair[1]
        if ratio >= current - 1e-12:
            continue
        trial = [_scaled(box, ratio / current) if box.index in inheriting
                 else box for box in boxes]
        if not any(index in named for index, _where
                   in _crossings(sheet, trial)):
            return format_scale_pair(*pair)
    return None


def _centre_on_title_block(sheet, box) -> bool:
    """True when ``box``'s centre lies inside the title block.

    Shrinking about that centre keeps the box on the title block at
    every scale, so a scale is never a remedy for it.
    """
    from kenforma.drawing.layout.sheet_format import title_block_origin
    from kenforma.drawing.layout.title_block import (
        TITLE_BLOCK_HEIGHT_MM,
        TITLE_BLOCK_WIDTH_MM,
    )
    tb_x, tb_y = title_block_origin(sheet)
    cx, cy = box.centre
    return (tb_x < cx < tb_x + TITLE_BLOCK_WIDTH_MM
            and tb_y < cy < tb_y + TITLE_BLOCK_HEIGHT_MM)


#: Listed sheet sizes, smallest first, in the two families Sheet Size &
#: Scale offers. A larger sheet is only offered from the sheet's own
#: family.
_INCH_SIZES = ('A', 'B', 'C', 'D', 'E')
_METRIC_SIZES = ('A4', 'A3', 'A2', 'A1', 'A0')


def _fit_size(drawing, boxes, added) -> Optional[str]:
    """The remedy words for a larger listed sheet, or None.

    Views keep their centres on a larger sheet, and the format margin
    is the same on every listed size, so only the right and top edges
    and the title block move. ``'sheet C or larger'`` names the
    smallest listed size, larger than this one, on which no view named
    in ``added`` crosses anything; None when no listed size does (a
    left or bottom overflow, or the largest sheet already). Each larger
    listed size is at least as wide and tall, with the title block the
    same distance from the right edge, so what clears one size clears
    every larger one and "or larger" holds.
    """
    from dataclasses import replace
    from kenforma.drawing.layout.lead_rulings import sheet_is_inch
    from kenforma.drawing.sheet import Sheet
    sheet = drawing.sheet
    width, height = float(sheet.width_mm), float(sheet.height_mm)
    named = {index for index, _where in added}
    for size in (_INCH_SIZES if sheet_is_inch(sheet) else _METRIC_SIZES):
        made = getattr(Sheet, size)()
        w, h = float(made.width_mm), float(made.height_mm)
        if w < width - 1e-6 or h < height - 1e-6 or (
                abs(w - width) < 1e-6 and abs(h - height) < 1e-6):
            continue
        trial = replace(sheet, width_mm=w, height_mm=h)
        if not any(index in named
                   for index, _where in _crossings(trial, boxes)):
            return f'sheet {size} or larger'
    return None


def _scale_words(scale, sheet=None) -> str:
    """The sheet scale as the title block prints it: a string as
    written, a number with 1 on one side when that reads cleanly
    (0.8 is ``1:1.25``, 0.4 is ``1:2.5``, 2.5 is ``2.5:1``; Lead 2
    Q1, #4348).
    """
    from kenforma.drawing.layout.lead_rulings import sheet_scale_words
    return sheet_scale_words(scale, sheet).strip()


def _view_name(drawing, box) -> tuple:
    """``(name, is_projection)`` for a view in a fit warning.

    A view that captions itself on the sheet (``DETAIL A``,
    ``SECTION A-A``, an auxiliary view's caption) is named by that
    caption, so the warning and the sheet spell it the same way; any
    other view by its projection. A view with neither keeps the label
    ``view_boxes`` gives it (``view 3``), which is already a noun, so
    the warning never says "the view 3 view".
    """
    views = list(getattr(drawing, 'views', None) or ())
    view = views[box.index] if box.index < len(views) else None
    caption = getattr(view, 'caption', None)
    if callable(caption):
        try:
            text = str(caption() or '').strip()
        except Exception:                          # noqa: BLE001
            text = ''
        if text:
            return (text, False)
    return (box.label, bool(getattr(view, 'projection', '')))


def _and(words) -> str:
    words = list(words)
    if len(words) < 2:
        return ''.join(words)
    return ', '.join(words[:-1]) + ' and ' + words[-1]


def _fit_warnings(before, after) -> tuple:
    """One warning when a sheet size or scale change pushed views off.

    Silent unless the sheet's size or scale differs from the
    ``Drawing`` this path rendered last, and then only about crossings
    the change introduced: a view that already crossed the frame keeps
    its old silence. Only views with a hidden-line footprint are
    checked, so the check never warns from an estimate (#4332 UXC
    FU-1).
    """
    from kenforma.ui.view_drag import view_boxes
    if before is None or after is None or before is after:
        return ()
    old_key = _sheet_key(getattr(before, 'sheet', None))
    new_key = _sheet_key(getattr(after, 'sheet', None))
    if old_key is None or new_key is None or old_key == new_key:
        return ()
    try:
        old_boxes = [box for box in view_boxes(before) if box.exact]
        new_boxes = [box for box in view_boxes(after) if box.exact]
        old = _crossings(before.sheet, old_boxes)
        new = _crossings(after.sheet, new_boxes)
        added = {key: mm for key, mm in new.items() if key not in old}
        if not added:
            return ()
        suggestion = _fit_scale(after, new_boxes, added)
        size = _fit_size(after, new_boxes, added)
        scale = _scale_words(after.sheet.scale, after.sheet)
    except Exception:                              # noqa: BLE001
        # A check that cannot run says nothing; it never costs the
        # user the sheet it was checking.
        return ()
    by_index = {box.index: box for box in new_boxes}
    # Views that crossed the same things share a clause, so a warning
    # never says a view ran somewhere it did not.
    groups = {}
    for index in sorted({i for i, _w in added}):
        wheres = {where for i, where in added if i == index}
        sides = tuple(side for side in _FIT_SIDES if side in wheres)
        key = (sides, 'title block' in wheres)
        groups.setdefault(key, []).append(index)
    clauses = []
    every = []
    for (sides, block), indices in groups.items():
        names = []
        for index in indices:
            name = _view_name(after, by_index[index])
            if name not in names:
                names.append(name)
        every.extend(n for n in names if n not in every)
        one = len(names) == 1
        if all(projection for _name, projection in names):
            who = (f'the {_and(name for name, _p in names)} '
                   f'view{"" if one else "s"}')
        else:
            who = _and(f'the {name} view' if projection else name
                       for name, projection in names)
        places = []
        if sides:
            overs = [added[(index, side)] for index in indices
                     for side in sides if (index, side) in added]
            border = 'border' if len(sides) == 1 else 'borders'
            # "up to" only when the named overshoots read differently.
            differ = len({f'{over:.1f}' for over in overs}) > 1
            places.append(f'past the {_and(sides)} {border} '
                          f'by {"up to " if differ else ""}'
                          f'{max(overs):.1f} mm')
        if block:
            places.append('into the title block')
        clauses.append(f'{who} {"runs" if one else "run"} '
                       f'{" and ".join(places)}')
    them = 'it' if len(every) == 1 else 'them'
    # Offer only what clears the named crossings (#4338 UXC r760_).
    offers = [words for words in (suggestion, size) if words]
    # A comma between the offers, so the sheet clause's own "or" is
    # not a third one in a row (#4342 UXC r779_ LOW).
    remedy = (f'Move {them}, or use {", or ".join(offers)}.'
              if offers else f'Move {them}.')
    return (f'At {scale} {", and ".join(clauses)}. {remedy}',)


def render_drawing(
    kendraw_path,
    *,
    backend: str = SVG_BACKEND,
    out=None,
    read_text: bool = True,
    drawing=None,
    cache=_DEFAULT_CACHE,
    _runner=None,
    _reuse=None,
) -> DrawingRenderResult:
    """Render a ``.kendraw`` and describe the outcome.

    Always passes an explicit ``out``: the runner's default writes
    beside the author's source, which a preview must not do.

    ``read_text`` loads an SVG's markup into ``svg_text`` so the widget
    can hand bytes to the renderer without touching the filesystem
    again; PDF output is left on disk.

    ``drawing`` is the ``Drawing`` the caller already has --
    ``RunResult.drawing``, from the run that just executed this file.
    When it is given nothing is executed and no invalidation question
    arises: the object *is* the current file's, by construction. It is
    also stored in the cache, so a later render that has no Drawing to
    hand still skips the execution.

    ``cache`` is a :class:`DrawingCache`, used when no ``drawing`` is
    supplied. The process-wide one is the default, so an unchanged
    drawing is re-rendered from the ``Drawing`` the last render built
    rather than by executing the file again -- see that class for the
    invalidation rule. Pass ``None`` to execute every time.

    ``_runner`` and ``_reuse`` are seams for tests, which must never
    need OpenCASCADE.
    """
    path = Path(kendraw_path)
    if not path.is_file():
        return DrawingRenderResult(ok=False, backend=backend,
                                   error=f'{path} not found')
    if path.suffix != KENDRAW_SUFFIX:
        return DrawingRenderResult(
            ok=False, backend=backend,
            error=f'{path.name} is not a {KENDRAW_SUFFIX} drawing file')

    target = Path(out) if out is not None else preview_path_for(
        path, backend=backend)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return DrawingRenderResult(ok=False, backend=backend,
                                   error=f'cannot write to {target.parent}: {exc}')

    store = _CACHE if cache is _DEFAULT_CACHE else cache
    # Read before this render replaces it: the fit check compares this
    # sheet with the one the path showed last (#4332 UXC FU-1).
    held = getattr(store, '_held', None) if store is not None else None
    before = held(path) if callable(held) else None
    if drawing is not None:
        # Handed to us by the caller: current by construction, so it
        # beats anything the cache holds and seeds it for next time.
        cached = drawing
        if store is not None:
            store.store(path, drawing)
    else:
        cached = store.get(path) if store is not None else None

    # Resolved before the try, not inside it: the try guards the render,
    # and an import failure swallowed there would be reported as if the
    # drawing had failed. tests/test_ui_menu_imports.py executes every
    # unguarded kernel import in this package, and only sees these while
    # they sit out here.
    if cached is not None:
        reuse = _reuse
        if reuse is None:
            from kenforma.drawing import draw_drawing
            reuse = draw_drawing
    else:
        runner = _runner
        if runner is None:
            # The package namespace, which re-exports this lazily as of
            # round seven; it used to live only on the private _runner
            # module, which is the same trap that had Export → STEP dead.
            from kenforma.drawing import draw_kendraw_file
            runner = draw_kendraw_file

    try:
        if cached is not None:
            result = reuse(cached, str(target), backend=backend,
                           kendraw_path=str(path))
        else:
            result = runner(str(path), out=str(target), backend=backend)
    except Exception as exc:                       # pragma: no cover - defensive
        # Both entry points report through DrawResult; anything raising
        # here is a bug in kenforma rather than in the user's drawing.
        # Drop the cache: whatever it holds is implicated.
        if store is not None:
            store.clear()
        return DrawingRenderResult(ok=False, backend=backend,
                                   error=f'{type(exc).__name__}: {exc}')

    # Remember the Drawing this render produced. A re-render from the
    # cache returns the same object, so this is a no-op in that case,
    # and a render that never built one clears the entry.
    if store is not None and cached is None:
        store.store(path, getattr(result, 'drawing', None))

    # The Drawing behind this sheet, whichever way we got here. It rides
    # on the result so a caller holding only the result can ask where
    # the views are — the drag gesture needs that and has no other way
    # to reach it from a worker thread.
    made = cached if cached is not None else getattr(result, 'drawing', None)

    skips, other = split_warnings(getattr(result, 'warnings', ()))
    written = getattr(result, 'output_path', None)
    written = Path(written) if written else None

    # `success` is False whenever anything was skipped, so it cannot be
    # the test for "is there a sheet". The file on disk is.
    if written is None or not written.is_file():
        headline, detail = _error_text(result)
        return DrawingRenderResult(
            ok=False, backend=backend, skips=skips, warnings=other,
            error=headline or 'the drawing produced no output', detail=detail,
            available=tuple(getattr(result, 'available', ()) or ()),
        )

    svg_text = ''
    if read_text and backend == SVG_BACKEND:
        try:
            svg_text = written.read_text(encoding='utf-8', errors='replace')
        except OSError as exc:
            return DrawingRenderResult(
                ok=False, path=written, backend=backend, skips=skips,
                warnings=other, error=f'cannot read {written.name}: {exc}',
            )

    other = other + _fit_warnings(before, made)
    return DrawingRenderResult(
        ok=True, path=written, svg_text=svg_text,
        skips=skips, warnings=other, backend=backend, drawing=made,
    )


def export_drawing(kendraw_path, out_path, *, backend: str = SVG_BACKEND,
                   _runner=None) -> DrawingRenderResult:
    """Render a ``.kendraw`` to a path the user chose.

    The same call as the preview with two differences: the destination
    is theirs, and the markup is not read back — they wanted a file, not
    a picture on screen.
    """
    return render_drawing(kendraw_path, backend=backend, out=out_path,
                          read_text=False, _runner=_runner)


def backend_for_suffix(suffix: str) -> str:
    """``'.pdf'`` → ``'pdf'``, anything else → ``'svg'``."""
    return PDF_BACKEND if str(suffix).lower() == '.pdf' else SVG_BACKEND


# ── Drawing configuration combo ───────────────────────────────────────────────

#: Combo entry that drops ``configuration=`` from ``load_part``.
ACTIVE_CONFIGURATION = '(active)'


def configuration_combo_entries(names) -> tuple[str, ...]:
    """``'(active)'`` plus the part's configuration names, in table order.

    Same name list as :func:`kenforma.ui.configuration_panel.configuration_rows`.
    """
    entries = [ACTIVE_CONFIGURATION]
    seen = {ACTIVE_CONFIGURATION}
    for name in names or ():
        if not isinstance(name, str) or not name or name in seen:
            continue
        entries.append(name)
        seen.add(name)
    return tuple(entries)


def configuration_combo_enabled(names) -> bool:
    """False when the part has no configurations (or no part is loaded)."""
    return any(isinstance(name, str) and name for name in (names or ()))


def drawing_configuration_part(drawing):
    """The first ``PartRef.part`` on ``drawing``, or ``None``."""
    refs = getattr(drawing, 'part_refs', None) or ()
    if not refs:
        return None
    return getattr(refs[0], 'part', None)


def drawing_configuration_path(drawing) -> Optional[str]:
    """Path of the first loaded part, or ``None``."""
    refs = getattr(drawing, 'part_refs', None) or ()
    if not refs:
        return None
    path = getattr(refs[0], 'path', None)
    return str(path) if path is not None else None


def drawing_configuration_pin(drawing) -> Optional[str]:
    """``configuration=`` pin on the first ``PartRef``, or ``None`` (active)."""
    refs = getattr(drawing, 'part_refs', None) or ()
    if not refs:
        return None
    value = getattr(refs[0], 'configuration', None)
    return value if isinstance(value, str) and value else None


def configuration_combo_current(drawing) -> str:
    """Combo text for the current pin: a name, or ``'(active)'``."""
    pin = drawing_configuration_pin(drawing)
    return pin if pin else ACTIVE_CONFIGURATION

