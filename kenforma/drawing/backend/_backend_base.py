"""
kenforma.drawing.backend._backend_base
======================================
``Backend`` ABC — the contract every output backend implements
(SVG in D2; PDF in D3; LaTeX/TikZ in D5; DXF in D6; DWG first
slice reuses the DXF stream).

Lifecycle
---------
``Backend.render(drawing, out_path)`` is the public entry point.
It orchestrates a fixed sequence:

  1. begin_drawing(drawing, out_path)  — open the output buffer
  2. render_sheet(drawing.sheet)       — sheet outline
  3. for each view:                    — view content (Commit 3 HLR)
       render_view(view)
  4. for each annotation:              — dimensions, notes (Commit 5+)
       render_annotation(annotation)
  5. render_title_block(drawing)       — title block layer on top
  6. finalize()                        — write the buffer to disk

Subclasses override the ``render_*`` methods. ``render`` itself is
shared across all backends to keep the call order canonical — a
common bug in CAD systems is annotations drawing under views because
backends got the layer order wrong.

The ABC is intentionally small. Backends accumulate output into
``self._lines`` (or whatever buffer they prefer) and dump at finalize.
For SVG that's a list of strings; for PDF that's a reportlab canvas;
for DXF that's an ezdxf document. The ABC doesn't constrain the
buffer type.

See ``docs/phase-d2-drawings-design.md`` §SVG backend.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing, Annotation
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view.orthographic import OrthographicView


logger = logging.getLogger(__name__)


#: Prefix of the log line emitted for every skipped annotation. Kept as
#: a module constant because tests and the drawings sweep match on it.
#:
#: It now also prefixes a skipped **view**, so the word "Annotation" is
#: half a lie. It stays anyway: `ui/drawing_preview_controller.py` and
#: `tests/test_drawings_sweep.py` each carry the same string as their
#: own literal, and `tests/test_drawing_preview_controller.py` pins the
#: two as equal — so this is a four-place rename across two other seats'
#: files, and the line reads correctly either way
#: (`Annotation skipped — OrthographicView: …` is odd; it is not
#: ambiguous). Whoever changes it changes all four together.
SKIP_LOG_PREFIX = 'Annotation skipped'


class AnnotationUnsupported(Exception):
    """This backend has no renderer for this annotation type.

    Raised by a backend's ``render_annotation`` instead of returning
    quietly, so an annotation that simply cannot be drawn is recorded
    like any other skip rather than vanishing. The PDF backend raises
    it for annotations that have no ``render_pdf`` yet.
    """


class AnchorUnresolved(Exception):
    """An annotation could not work out where on the sheet it goes.

    The geometry layer's ``UnboundFaceError`` / ``UnknownEndpointError``
    say "this reference does not resolve to a point". This says the
    references resolved fine but the annotation still has no position:
    a feature control frame with neither an ``applies_to`` nor a
    ``pos``, one hanging beneath a dimension that has no ``pos`` of its
    own to inherit, or one citing a datum letter the part never
    declared (D5.3).

    Skippable for the same reason as its geometry-layer cousins: one
    annotation that cannot be placed should not cost the sheet, and
    the loss must be visible in the export warnings rather than silent.
    """


@dataclass(frozen=True)
class SkippedAnnotation:
    """One thing the backend could not draw.

    ``annotation`` is the object itself, so a caller can point at the
    offending dimension; ``annotation_type`` and ``reason`` are the
    printable summary that reaches the export warnings.

    Also carries a skipped **view**, which is why the docstring says
    "one thing" above rather than "one annotation". The name is kept
    because the field is read by all four backends and by the UI's
    preview controller, and ``OrthographicView`` in the type slot reads
    correctly in every one of them.
    """

    annotation:      object
    annotation_type: str
    reason:          str

    def __str__(self) -> str:
        return f'{SKIP_LOG_PREFIX} — {self.annotation_type}: {self.reason}'


def _skippable_exceptions() -> tuple:
    """Exception types that cost one annotation, not the drawing.

    Imported lazily: ``view.orthographic`` pulls the HLR stack, and a
    backend must stay importable without it.
    """
    from kenforma.drawing.view.orthographic import (
        UnboundFaceError,
        UnknownEndpointError,
    )
    return (
        NotImplementedError,      # the ABC default: renderer not written yet
        AnnotationUnsupported,    # this backend has no renderer for the type
        AnchorUnresolved,         # nothing to hang the annotation off
        UnboundFaceError,         # the anchor's face doesn't project here
        UnknownEndpointError,     # the anchor's `at=` selector doesn't exist
    )


def _view_skippable_exceptions() -> tuple:
    """Exception types that cost one view, not the drawing.

    A shorter list than the annotation one, and the difference is the
    point. ``HLRError`` means *this part's* projection failed — a bad
    input shape, an OCC numerical problem — which is the view-shaped
    version of an anchor that will not resolve, and costs the view.
    ``HLRUnavailableError`` means pythonocc is not installed, which is
    not a fact about the drawing at all: skipping it would turn "you
    have no OCC" into "here is a blank sheet", the silent loss this
    module keeps being written against. It is a sibling of ``HLRError``
    rather than a subclass, so catching one cannot catch the other.

    ``NotImplementedError`` and ``AnnotationUnsupported`` are absent for
    the same reason: a backend with no ``render_view`` has a defect, not
    a drawing with a difficult view.
    """
    from kenforma.drawing.view._hidden_line import HLRError
    from kenforma.drawing.view.orthographic import UnboundFaceError

    return (
        HLRError,           # this part would not project
        UnboundFaceError,   # it projected nothing to place against
    )


class Backend(ABC):
    """Base class for every output backend.

    Subclasses implement the six abstract ``render_*`` and ``finalize``
    methods; this base class provides the orchestration via ``render``.
    """

    #: Whether this backend wants the ASCII degradation of a symbol
    #: rather than its Unicode glyph. Part of the contract rather than
    #: something an annotation guesses about a backend: only the
    #: backend knows what its output can actually draw. False here, and
    #: for SVG, whose consumer is a browser with the whole Unicode
    #: range; True on PDF, whose font is missing nine of the fourteen
    #: Y14.5 characteristic symbols (D5.5).
    ascii_glyphs: bool = False

    def render(self, drawing: 'Drawing', out_path: 'str | Path',
               *, strict: bool = False) -> Path:
        """Render a Drawing to a file via this backend.

        Returns the resolved output path. Subclasses don't override
        this — they implement the granular hooks instead, so the
        layer order stays canonical across backends.

        Skipped annotations, and skipped views
        --------------------------------------
        An annotation whose anchors don't resolve costs that annotation
        and nothing else: the sheet still renders, and the skip is
        recorded on ``self.skipped``, logged at WARNING, and offered to
        the backend via ``note_skipped_annotation`` so it can leave a
        marker in the output.

        **A view whose projection fails is now the same.** It was not:
        ``render_view`` sat outside the guard, so one unprojectable view
        killed the whole render in every backend while a lost dimension
        cost only the dimension — the same asymmetry between two failure
        paths that Andrew's export-skip decision removed for annotations
        and PDF. Flagged in the drawings seat's handoff notes every round
        since D4 and unowned until now.

        Two things this does not do. It does not swallow a **missing
        OCC** (see ``_view_skippable_exceptions``), and it does not
        guard ``render_title_block``: nothing there fails for a reason
        that is a fact about the drawing rather than a defect, and a
        guard would only hide it.

        ``strict`` and ``release()`` are what make this safe rather than
        merely lenient: ``export`` defaults to ``strict=False`` and shows
        you what rendered, ``release`` defaults to ``strict=True``, so a
        sheet that lost a view can be looked at and cannot be released.

        This guard lives here rather than in each backend on purpose.
        It used to sit in ``SVGBackend.render_annotation`` alone, so the
        same unresolvable anchor produced a silent skip in SVG and a
        dead render in PDF — one drawing, one cause, two symptoms
        depending on the flag you passed. Now both inherit it.

        ``strict=True`` re-raises instead, for callers that would rather
        fail than ship an incomplete drawing (CI, a release gate).
        """
        out_path = Path(out_path).resolve()
        self.skipped: list = []

        # Dimension lettering is a function of sheet size (Andrew,
        # 2026-09-09). Set once here rather than looked up per emitter:
        # every dimension on one sheet letters at one height, and a
        # backend that computed it forty times could disagree with
        # itself. `_styles.dim_text_height` is what reads it.
        from kenforma.drawing.backend._styles import dim_text_height_for
        self.dim_text_height = dim_text_height_for(drawing.sheet)

        self.begin_drawing(drawing, out_path)
        self._note_rebuild_report(drawing)
        self._render_face(drawing, strict=strict)
        self.finalize(out_path)
        return out_path

    def _note_rebuild_report(self, drawing: 'Drawing') -> None:
        """Log a non-empty in-memory rebuild report on the export warnings.

        The report is not a field of the ``.kendraw``. An empty or
        cleared report adds no line. Imported here so this module does
        not load the rebuild scheduler at import time.
        """
        from kenforma.drawing.rebuild_report import emit_export_warnings

        emit_export_warnings(drawing)

    def _render_face(self, drawing: 'Drawing', *, strict: bool = False) -> None:
        """Draw one face: sheet, views, annotations, title block.

        The middle of :meth:`render`, after ``begin_drawing`` and
        before ``finalize``. ``dim_text_height`` is already set for
        this face. A multi-page backend calls this once per sheet so
        the hook order cannot drift from the one-sheet path.
        """
        from kenforma.drawing.render_state import (
            begin_face, publish_render_record,
        )
        begin_face()
        self.render_sheet(drawing.sheet)
        from kenforma.drawing.layout.sheet_format import draw_sheet_format
        draw_sheet_format(self, drawing)
        placed: list = []

        try:
            for view in drawing.views:
                try:
                    self.render_view(view)
                except _view_skippable_exceptions() as e:
                    self._record_skip(view, e)
                    if strict:
                        raise

            for annotation in drawing.annotations:
                try:
                    self.render_annotation(annotation, drawing)
                except _skippable_exceptions() as e:
                    # Record before re-raising, so a caller that catches the
                    # strict error can still say which annotation lost.
                    self._record_skip(annotation, e)
                    if strict:
                        raise
                else:
                    text = self._placed_text(annotation, drawing)
                    if text is not None:
                        placed.append((annotation, text))

            self.render_title_block(drawing)
            # After the title block: its white fill covers anything drawn
            # in the PROJECTION cell during the format pass.
            from kenforma.drawing.layout.sheet_format import (
                draw_projection_symbol,
            )
            draw_projection_symbol(self, drawing)
        finally:
            # This thread's record carries the placed text.
            publish_render_record(
                drawing, tuple(placed), tuple(getattr(self, 'skipped', ())),
            )

    def _placed_text(self, annotation, drawing) -> str | None:
        from kenforma.drawing.rebuild_report import placed_display

        return placed_display(annotation, drawing, self)

    def _record_skip(self, annotation, error: Exception) -> None:
        """Log one skipped item and hand it to the backend.

        ``annotation`` is whatever could not be drawn — an annotation,
        or since the view guard a view. The record's field names stayed
        as they were: four backends and the UI preview controller read
        ``annotation_type``, and ``skipped OrthographicView: …`` reads
        correctly through all of them, so renaming would have been churn
        across another seat's file for no gain.
        """
        reason = str(error) or type(error).__name__
        skip = SkippedAnnotation(
            annotation=annotation,
            annotation_type=type(annotation).__name__,
            reason=reason,
        )
        self.skipped.append(skip)
        logger.warning('%s — %s: %s',
                       SKIP_LOG_PREFIX, skip.annotation_type, reason)
        self.note_skipped_annotation(skip)

    def note_skipped_annotation(self, skip: SkippedAnnotation) -> None:
        """Leave a trace of a skip in the output itself.

        Default no-op. A text format overrides it to write a marker —
        SVG emits a comment — so the loss is discoverable in the file
        without going back to the logs.
        """

    # ── Subclass hooks ───────────────────────────────────────────────────────

    @abstractmethod
    def begin_drawing(self, drawing: 'Drawing', out_path: Path) -> None:
        """Open output buffer; emit any prologue (XML decl, SVG root, etc.)."""

    @abstractmethod
    def render_sheet(self, sheet: 'Sheet') -> None:
        """Emit the sheet outline. Title-block rendering is a separate
        hook so backends can draw it as a top layer."""

    @abstractmethod
    def render_view(self, view: 'OrthographicView') -> None:
        """Emit one view's projected geometry. Pulls HLR data lazily."""

    @abstractmethod
    def render_annotation(self, annotation: 'Annotation', drawing: 'Drawing') -> None:
        """Emit one annotation (dimension / note / GD&T frame)."""

    @abstractmethod
    def render_title_block(self, drawing: 'Drawing') -> None:
        """Emit the title block from the Sheet's template + Drawing
        metadata. Drawn last so it sits on top of view content."""

    @abstractmethod
    def finalize(self, out_path: Path) -> None:
        """Close the output buffer and write to ``out_path``."""
