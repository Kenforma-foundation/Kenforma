"""
kenforma.drawing.document
=========================
``Drawing`` — the top-level container for one ``.kendraw`` file.
Holds the sheet, views, annotations, part references, default
tolerance, and metadata.

Commit 2 scope: adds ``Drawing.load_part`` (loader with file-hash
warn-and-update) and ``Drawing.export`` (minimal SVG output, just
the sheet outline and a placeholder note — real view and annotation
rendering arrive in Commits 3-5).

See ``docs/phase-d2-drawings-design.md`` §Data model.
"""

from __future__ import annotations

import hashlib
import logging
import warnings
from dataclasses import dataclass, field, replace
from datetime import date as _date
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from kenforma.config import organisation_name

from kenforma.drawing.sheet import CONTINUATION_TITLE_BLOCK, Sheet
from kenforma.drawing.annotation.tolerance import Tolerance, DEFAULT_TOLERANCE
from kenforma.drawing.annotation.units import DimUnits, dim_units_from_sheet
from kenforma.drawing.revision import ORIGINAL_ISSUE, Revision

if TYPE_CHECKING:
    from kenforma.part import Part


logger = logging.getLogger(__name__)


# ── Strict-mode flag (set by the CLI runner) ─────────────────────────────────

#: When True, ``Drawing.load_part`` treats a file-hash mismatch as an
#: error rather than warning + autorewriting. Set by ``kenforma draw
#: --no-update-pins`` via ``_runner.py``. Per-call ``update_pins=False``
#: still works independently.
_STRICT_PINS: bool = False


def _kenforma_run_globals(path: Path) -> dict:
    """The ``__file__`` / ``__kenforma_base__`` pair ``KenformaRunner.run`` injects.

    ``Drawing.load_part`` is the only Drawing source-execution path on
    this base (``load_assembly`` is #2577). Any later loader that
    executes a ``.kenforma`` file should pass this same mapping so a
    sibling-file read works under a ``.kendraw`` the way it works
    under ``kenforma run``.
    """
    return {
        '__file__': str(path),
        '__kenforma_base__': str(path.parent),
    }


def _set_strict_pins(value: bool) -> None:
    """Toggle the module-level strict-pins flag. Called by the CLI
    runner; not typically called from user code."""
    global _STRICT_PINS
    _STRICT_PINS = value


# ── View / Annotation ABCs ─────────────────────────────────────────────────────
#
# Re-exported from _abc to keep the existing
# ``from kenforma.drawing.document import View, Annotation`` API working
# while breaking the circular-import problem that arose in Commit 5 when
# concrete LinearDimension needed to inherit from Annotation.

from kenforma.drawing._abc import View, Annotation


# ── DrawingMetadata ───────────────────────────────────────────────────────────

@dataclass
class DrawingMetadata:
    """Author / date / customer / classification — the human-facing
    fields that flow into the title block.

    The ``part_name``, ``material``, ``classification``, etc. fields
    are populated from the referenced ``Part`` at export time when not
    explicitly set here; setting them here overrides the Part values.
    Useful for drawings that describe an assembly or that intentionally
    document a different revision than the live Part.
    """

    title:          Optional[str] = None
    drawing_number: Optional[str] = None
    revision:       Optional[str] = None     # D6 will manage this; None in D2
    author:         Optional[str] = None
    date:           Optional[_date] = None
    #: The organisation whose name lands in the title block. ``None``
    #: means "the project's", and is resolved in ``__post_init__`` —
    #: rather than by a ``default_factory``, which cannot say afterwards
    #: whether the value is the author's or the fallback's. The title
    #: block needs to know: see ``customer_from_config``.
    customer:       Optional[str] = None
    notes:          str = ''
    #: ASME Y14.1 CAGE code — the manufacturer's Commercial and
    #: Government Entity code. Optional. ``None`` (the default) leaves
    #: the title-block cell blank; the ``CAGE CODE`` label still
    #: prints. Existing callers and ``.kendraw`` files omit it.
    cage:           Optional[str] = None

    def __post_init__(self):
        # `organisation_name()` with no argument walks up from the
        # *working directory*, because a bare dataclass has no idea
        # where its .kendraw lives. That is the right answer when the
        # two coincide and the wrong one when they do not — the same
        # drawing run from two directories stamped two different
        # organisations, measured. So the fallback is recorded as a
        # fallback, and `layout/title_block.py` re-resolves it against
        # the drawing's own path once a Drawing knows one.
        #
        # An author who passed a customer is never second-guessed.
        self.customer_from_config = self.customer is None
        if self.customer_from_config:
            self.customer = organisation_name()


# ── PartRef ───────────────────────────────────────────────────────────────────

@dataclass
class PartRef:
    """A reference from a Drawing to a Part on disk, with optional pins.

    ``Drawing.load_part`` creates one of these for every part a drawing
    references. ``file_hash`` is checked at load time and rewritten on
    a mismatch unless strict; ``git_ref`` is still stored verbatim.

    ``geometry_hash`` is **recorded at load and adjudicated at
    release** (D6 item 2, Andrew's answer). The loader used to raise on
    any mismatch, which was the conservative fallback
    ``docs/drawings-architecture.md`` always described as temporary —
    at ``load_part`` time a ``.kendraw`` has no annotations yet, so
    nothing can say whether the change touched anything the sheet
    shows. So the loader now records, ``export`` warns, and ``release``
    decides. See :meth:`Drawing.release`.

    ``geometry_hash`` on a loaded ref is always the *computed* value,
    so a caller can record it without hashing again;
    ``pinned_geometry_hash`` is what the ``.kendraw`` declared, kept
    beside it so ``release`` can compare the two and rewrite the pin.
    ``geometry_changed`` is the comparison, precomputed, so a caller
    does not have to know that ``None`` means "nothing was pinned"
    rather than "nothing moved".

    ``configuration`` is the part-configuration pin a ``.kendraw``
    writes as ``load_part(..., configuration='Thin')``. ``None``
    (omitted) is today's behaviour: the loader does not switch rows
    and the hash is the solid the source left. The name is stored
    after a successful activate so a later load of the same sheet
    sees the same row. ``release`` fast-forwards ``geometry_hash``
    pins; it does not rewrite ``configuration``. Two ``load_part``
    calls with two names are two independent ``Part`` objects.

    The ``part`` attribute is populated by the loader after the
    ``.kenforma`` source executes successfully.
    """

    path:                 Path
    git_ref:              Optional[str] = None
    file_hash:            Optional[str] = None
    geometry_hash:        Optional[str] = None
    part:                 Optional['Part'] = None
    pinned_geometry_hash: Optional[str] = None
    geometry_changed:     bool = False
    configuration:        Optional[str] = None


# ── ReleaseInfo (D6 — placeholder so Drawing's typing is honest now) ──────────

@dataclass
class ReleaseInfo:
    """What ``release()`` recorded: revision letter and release date.

    Set by :meth:`Drawing.release`, and ``None`` on a drawing that has
    not been released. D6 item 5.

    ``signed_off_by`` stays because the field predates the answer, and
    it stays **empty**: Andrew's Q3 removed the sign-off chain, so
    nothing populates it and nothing checks it. Kept rather than deleted
    so a stored release from before the answer still loads, and
    documented as inert rather than left looking like a feature that
    does not work.
    """

    revision: str
    released_date: _date
    signed_off_by: list = field(default_factory=list)


def _annotations_have_gdt(annotations) -> bool:
    """True if any annotation carries Y14.5 geometric tolerancing.

    Feature control frames and the two datum symbols — not dimensions,
    which have always carried plus/minus and have always been fine in
    every backend. Shared by :meth:`Drawing.has_gdt` and a continuation
    sheet, which asks about *its* annotations.
    """
    from kenforma.drawing.annotation.datum_symbol import (
        DatumFeatureSymbol, DatumTarget,
    )
    from kenforma.drawing.annotation.gdt import (
        CompositeFrame, FeatureControlFrame,
    )

    gdt_types = (FeatureControlFrame, CompositeFrame,
                 DatumFeatureSymbol, DatumTarget)
    return any(isinstance(a, gdt_types) for a in annotations)


def _stamp_sheet(v, sheet) -> None:
    """Give ``v`` its sheet and the sheet's scale.

    Called when a view is attached and again whenever its sheet is
    replaced (``d.sheet = ...``), so a view that inherits the sheet's
    scale always draws at the scale the title block states. A view
    with its own ``scale=`` keeps it: ``effective_scale`` reads the
    override first.
    """
    v._sheet_scale = sheet.scale_ratio
    on_sheet = getattr(v, '_on_sheet_scale', None)
    if callable(on_sheet):
        on_sheet()
    v._sheet = sheet


def _restamp_views(face, name, value) -> None:
    """After ``face.sheet = value``, restamp every view already on it."""
    if name != 'sheet' or not isinstance(value, Sheet):
        return
    views = face.__dict__.get('views')
    if views is None:      # still inside the dataclass __init__
        return
    for v in views:
        _stamp_sheet(v, value)


def _attach_view(views, sheet, v, *, caller='Drawing.view()'):
    """Validate ``v`` and append it to ``views``.

    The body of :meth:`Drawing.view`. A continuation sheet calls it
    with its own list and its own canvas, so the scale stamp and the
    section/detail letter pool stay per sheet — the same rule a
    one-sheet drawing already had.
    """
    if not isinstance(v, View):
        raise TypeError(
            f'{caller} expected a View instance, '
            f'got {type(v).__name__}'
        )
    # Tell the view what sheet it is on. `View.scale` has promised
    # since D2 that None inherits the sheet's scale, and until this
    # line nothing carried the sheet's scale to a view, so eleven
    # separate sites fell back to 1.0 and Sheet(scale='1:4') labelled
    # the title block while drawing the part at 1:1. Stamped here
    # rather than looked up through a back-reference: a view needs
    # one float from its drawing, not the drawing.
    _stamp_sheet(v, sheet)
    v._host_views = views
    # The live list this view was appended to. The auxiliary fold
    # line reads it so the phantom can clear every view on the sheet.
    # `_peer_views` is the deliberate exception to the no-back-reference
    # rule: the fold clears every outline on this sheet, so it keeps the list.
    v._peer_views = views
    # A SectionView's letter names its cutting plane; a DetailView's
    # letter names the magnified region. If the author left either
    # unset, stamp the next unused letter on this sheet in that
    # view's own pool so a lone view still captions SECTION A-A /
    # DETAIL A and a second one becomes B without the two colliding.
    # The pools are independent: SECTION A-A and DETAIL A are
    # different identifiers. See section.py / detail.py.
    from kenforma.drawing.view.section import (
        SectionView, next_section_letter,
    )
    from kenforma.drawing.view.detail import (
        DetailView, next_detail_letter,
    )
    if isinstance(v, SectionView) and v.label is None:
        # A single full axial section has no caption, so it takes no
        # letter. Anything else takes the next free letter.
        v._host_views = views + [v]
        omit = v._obvious_axial_section()
        v._host_views = views
        if not omit:
            used = {
                s.label for s in views
                if isinstance(s, SectionView) and s.label
            }
            v.label = next_section_letter(used)
    if isinstance(v, DetailView) and v.label is None:
        used = {d.resolved_letter()
                for d in views if isinstance(d, DetailView)}
        v.label = next_detail_letter(used)
    views.append(v)
    return v


def _attach_annotation(annotations, a, *, caller='Drawing.annotate()'):
    """Validate ``a`` and append it. The body of :meth:`Drawing.annotate`."""
    from kenforma.drawing.tables import BOMTable

    if not isinstance(a, (Annotation, BOMTable)):
        raise TypeError(
            f'{caller} expected an Annotation instance, '
            f'got {type(a).__name__}'
        )
    annotations.append(a)
    return a


#: Drawing-level names a renderer reads that :class:`DrawingSheet` does
#: not define itself. ``part_refs`` is the one: ``layout/auto.py``
#: ``_resolve_part`` reads it. ``units`` is the owner's DimUnits; a
#: continuation reads that rather than growing its own. Sheet-scoped
#: names live on the continuation, including ``declared_tolerances``
#: and ``declared_datum_targets`` (owner ``part_refs`` plus this
#: sheet's views). ``release`` and ``stale_part_refs`` stay
#: drawing-only and are not in this set.
_DRAWINGSHEET_FORWARDED: frozenset[str] = frozenset({'part_refs', 'units'})


@dataclass(eq=False)
class DrawingSheet:
    """One continuation sheet of a :class:`Drawing`.

    Sheet 1 is the drawing itself — ``Drawing.sheet``, ``Drawing.views``
    and ``Drawing.annotations`` stay the objects every existing caller
    uses. ``Drawing.sheets`` is ``(the drawing, *continuations)``.

    This face is what the backends already render: ``sheet``, ``views``,
    ``annotations``, and the drawing's metadata. Exporting *this* face
    writes that sheet only. ``Drawing.export`` writes every sheet.
    The only drawing-level names forwarded to the owner are
    :data:`_DRAWINGSHEET_FORWARDED`.
    ``declared_tolerances`` and ``declared_datum_targets`` are
    sheet-scoped methods on the continuation. ``release`` and
    ``stale_part_refs`` stay drawing-only.
    """

    sheet: Sheet
    owner: 'Drawing' = field(repr=False)
    views: list = field(default_factory=list)
    annotations: list = field(default_factory=list)
    last_export_skips: tuple = ()

    #: Files the most recent :meth:`export` of this face wrote.
    #: One path: a continuation export is this sheet alone.
    last_export_paths: tuple = field(default=(), compare=False, repr=False)

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)
        _restamp_views(self, name, value)

    def view(self, v: View) -> View:
        """Register a view on this sheet, not on sheet 1."""
        return _attach_view(self.views, self.sheet, v,
                            caller='DrawingSheet.view()')

    def annotate(self, a: Annotation) -> Annotation:
        """Register an annotation on this sheet, not on sheet 1."""
        return _attach_annotation(self.annotations, a,
                                  caller='DrawingSheet.annotate()')

    @property
    def metadata(self):
        """The drawing's metadata. One drawing number, every sheet."""
        return self.owner.metadata

    @property
    def source_path(self):
        return self.owner.source_path

    def current_revision(self) -> str:
        return self.owner.current_revision()

    def has_gdt(self) -> bool:
        """GD&T on *this* sheet. The draft marking follows the render."""
        return _annotations_have_gdt(self.annotations)

    def declared_tolerances(self) -> tuple:
        """Sheet-scoped: owner part_refs plus this sheet's views."""
        return Drawing.declared_tolerances(self)

    def declared_datum_targets(self) -> tuple:
        """Sheet-scoped: owner part_refs plus this sheet's views."""
        return Drawing.declared_datum_targets(self)

    @property
    def default_tolerance(self):
        """The drawing's default. One tolerance policy, every sheet."""
        return self.owner.default_tolerance

    def effective_units(self, sheet=None) -> DimUnits:
        """The owner's DimUnits, else this sheet's ``linear_unit``."""
        return self.owner.effective_units(
            sheet if sheet is not None else self.sheet)

    def declared_dimensions(self) -> tuple:
        """Sheet-scoped: owner part_refs plus this sheet's views."""
        return Drawing.declared_dimensions(self)

    def sheet_declared_frames(self) -> tuple:
        """Feature control frames drawn on this sheet."""
        return Drawing.sheet_declared_frames(self)

    def sheet_declared_dimensions(self) -> tuple:
        """Size and location dimensions drawn on this sheet."""
        return Drawing.sheet_declared_dimensions(self)

    def shown_tolerances(self) -> tuple:
        return Drawing.shown_tolerances(self)

    def shown_dimensions(self) -> tuple:
        return Drawing.shown_dimensions(self)

    def uncovered_tolerances(self, *siblings) -> tuple:
        return Drawing.uncovered_tolerances(self, *siblings)

    def uncovered_dimensions(self, *siblings) -> tuple:
        return Drawing.uncovered_dimensions(self, *siblings)

    def uncovered_declarations(self, *siblings) -> tuple:
        return Drawing.uncovered_declarations(self, *siblings)

    def approximated_curves(self) -> list:
        return Drawing.approximated_curves(self)

    def tightest_tolerance_band(self) -> float:
        return Drawing.tightest_tolerance_band(self)

    def curves_outside_release_tolerance(self) -> list:
        return Drawing.curves_outside_release_tolerance(self)

    def conflicting_declared_bands(self) -> tuple:
        return Drawing.conflicting_declared_bands(self)

    def export(
        self,
        path: 'str | Path',
        *,
        backend: str = 'svg',
        strict: bool = False,
        compile: bool = False,
    ) -> Path:
        """Render this sheet to one file.

        Does not write sibling sheets, and does not run ``release()``.
        Multi-sheet export, release, and coverage stay on the drawing.
        """
        from kenforma.drawing.backend import get_backend

        if compile and backend != RELEASE_BACKEND:
            raise ValueError(
                f'compile=True is only meaningful for the '
                f'{RELEASE_BACKEND!r} backend, which writes a .tex that '
                f'latexmk turns into a PDF; got backend={backend!r}, which '
                f'already writes its own final output. Drop compile=True.')
        renderer = get_backend(backend)
        self.last_export_paths = ()
        _warn_title_block_clips(self, backend)
        try:
            written = renderer.render(self, path, strict=strict)
        finally:
            self.last_export_skips = tuple(getattr(renderer, 'skipped', ()))
        self.last_export_paths = (written,)
        if compile:
            from kenforma.drawing.backend.latex import compile_tex
            compile_tex(written)
        return written

    def __getattr__(self, name):
        """Forward :data:`_DRAWINGSHEET_FORWARDED`, and nothing else.

        ``owner``, ``sheet``, ``views``, ``annotations``, and private
        names raise before ``owner`` is touched, so a sheet built
        without one cannot recurse. A missing ``owner`` on a forwarded
        name is :class:`AttributeError`, not :class:`KeyError`.
        """
        if (name in ('owner', 'sheet', 'views', 'annotations')
                or name.startswith('_')):
            raise AttributeError(name)
        if name in _DRAWINGSHEET_FORWARDED:
            if 'owner' not in self.__dict__:
                raise AttributeError(name)
            return getattr(self.__dict__['owner'], name)
        raise AttributeError(
            f"DrawingSheet has no attribute {name!r}: it is either "
            f"sheet-scoped or drawing-only; call it on the Drawing "
            f"(sheets[0]) instead")


def _sheet_export_path(path: 'str | Path', index: int, count: int) -> Path:
    """Where sheet ``index`` (1-based) of ``count`` is written.

    One sheet keeps ``path`` exactly, so a one-sheet export's filename
    does not grow a suffix. More than one sheet inserts ``-sh<N>``
    before the extension: ``bracket.svg`` → ``bracket-sh2.svg``.
    """
    path = Path(path)
    if count <= 1:
        return path
    return path.with_name(f'{path.stem}-sh{index}{path.suffix}')


# ── Drawing ───────────────────────────────────────────────────────────────────

def layout_view_counts() -> dict:
    """How many views each ``standard_layout`` name registers.

    Read from the layout functions' return tuples, beside
    :meth:`Drawing.standard_layout`, so a source span can line a call
    up with ``drawing.views`` without a second copy of that table.
    """
    import ast
    import inspect

    import kenforma.drawing.layout.auto as auto

    counts = {}
    for name in auto.SUPPORTED_LAYOUTS:
        fn = getattr(auto, f'_layout_{name}')
        tree = ast.parse(inspect.getsource(fn))
        length = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Return) and isinstance(node.value, ast.Tuple):
                length = len(node.value.elts)
        if length is None:
            raise RuntimeError(
                f'{name} does not return a tuple of views')
        counts[name] = length
    return counts


@dataclass
class Drawing:
    """A complete drawing — one ``.kendraw`` file's contents.

    Parameters
    ----------
    sheet
        The canvas (paper size, scale, projection convention, title
        block template).
    default_tolerance
        Applied to any ``LinearDimension`` that was constructed without
        an explicit ``tolerance=``. Dimensions that fall back to this
        get listed in an export-time warning so the user can see which
        ones inherited the default.
    metadata
        Title-block fields. Anything left as ``None`` is filled in
        from the referenced ``Part`` at export time.

    Views and annotations are added via ``view()`` and ``annotate()``
    rather than passed in at construction. The lists are exposed for
    iteration but new entries should always go through the methods —
    they may grow validation logic in subsequent commits.

    ``sheets`` is sheet 1 (this drawing) followed by any continuation
    added with ``add_sheet``. A drawing that never calls ``add_sheet``
    has ``sheets == (self,)`` and behaves as a one-sheet drawing.
    Continuation sheets use the full title block unless
    ``continuation_block=True`` selects the reduced Y14.1 block.
    ``export`` writes every sheet. ``release`` checks every sheet,
    then writes the same files ``export`` would.

    Notes
    -----
    ``release_info`` is always ``None`` in D2. The chain-of-custody
    mechanism lands in D6.
    """

    sheet: Sheet
    default_tolerance: Tolerance = field(default_factory=lambda: DEFAULT_TOLERANCE)
    metadata: DrawingMetadata = field(default_factory=DrawingMetadata)
    #: How linear dimensions and hole callouts print. ``None`` follows
    #: the sheet format: ``DimUnits(primary='inch')`` when
    #: ``linear_unit`` is IN/INCH/INCHES, otherwise millimetres.
    units: Optional[DimUnits] = None

    views:        list = field(default_factory=list)   # list[View]
    annotations:  list = field(default_factory=list)   # list[Annotation]
    part_refs:    list = field(default_factory=list)   # list[PartRef]
    release_info: Optional[ReleaseInfo] = None

    #: The revision history, in declaration order — see
    #: ``kenforma/drawing/revision.py`` and D6 item 5. Declared in the
    #: ``.kendraw`` through :meth:`revise`, like every other thing on
    #: the sheet, rather than written back into the source file by
    #: ``release()``.
    revisions:    list = field(default_factory=list)   # list[Revision]

    #: Annotations the backend could not draw during the most recent
    #: ``export``, as ``SkippedAnnotation`` records. Replaced on every
    #: export; empty tuple before the first one. A multi-sheet export
    #: concatenates every sheet's skips, in sheet order.
    last_export_skips: tuple = ()

    #: Every file the most recent :meth:`export` wrote, in sheet order.
    #: One path for a one-sheet drawing, a multi-sheet PDF, and a
    #: multi-sheet LaTeX document (one ``.tex``). One path per sheet
    #: for SVG, DXF and DWG. Replaced on every export. Empty before
    #: the first one. A one-sheet export that raises leaves it empty.
    #: A per-file multi-sheet export that raises lists the sheets
    #: that finished before the error.
    last_export_paths: tuple = field(default=(), compare=False, repr=False)

    #: The drawing-relevant geometry hash this sheet was pinned at, as
    #: the author declared it — ``Drawing(..., pinned_relevance_hash=...)``.
    #: Compared at release against :meth:`relevance_hash`, which is what
    #: makes fast-forward rule 3 real.
    #:
    #: **Drawing-level, not per-part**, because relevance is a property
    #: of the sheet: it is the digest over what *these* annotations
    #: reference, across every part the drawing loads. A per-``load_part``
    #: pin would be the wrong shape for a two-part drawing and the right
    #: shape for none.
    #:
    #: ``None`` — every drawing shipped before this landed — keeps the
    #: old behaviour exactly: ``relevance.is_relevant`` treats an unknown
    #: state as relevant, so a geometry mismatch still refuses the
    #: release. Rule 3 can only help a sheet that said what it was
    #: pinned to.
    pinned_relevance_hash: Optional[str] = None

    #: The ``.kendraw`` this drawing was built by, when something knew.
    #: Set by ``load_part`` from the ``caller_file`` it is handed, and
    #: by the runner for a drawing that loads no part.
    #:
    #: It exists so project configuration resolves from the drawing's
    #: own location rather than from the working directory — a
    #: ``kenforma.toml`` is found the way git finds ``.git``, by walking
    #: up from the file, and a bare ``DrawingMetadata`` has nothing to
    #: walk up from. ``None`` means nobody said, and the working
    #: directory is the only thing left to ask.
    source_path: Optional[Path] = None

    #: Continuation sheets, in the order :meth:`add_sheet` appended
    #: them. Not part of equality's interesting surface beyond "does
    #: this drawing hold the same faces": sheet 1 is ``self``, and
    #: ``sheets`` is the public list. ``repr`` omits it so printing a
    #: drawing does not recurse through the faces that point back here.
    _continuations: list = field(default_factory=list, repr=False)

    # ── Composition API ──────────────────────────────────────────────────────

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value)
        _restamp_views(self, name, value)

    def view(self, v: View) -> View:
        """Register a View on this drawing.

        Returns the view itself so the caller can keep a reference for
        ``view.endpoint(...)`` calls when constructing annotations:

            top = d.view(OrthographicView(part, projection='top', pos=...))
            d.annotate(LinearDimension(from_=top.endpoint(...), ...))
        """
        return _attach_view(self.views, self.sheet, v)

    def annotate(self, a: Annotation) -> Annotation:
        """Register an Annotation on this drawing.

        Returns the annotation itself for symmetry with ``view()``,
        though most callers won't need the reference.
        """
        return _attach_annotation(self.annotations, a)

    def add_bom_table(self, bom_table, *, pos: Optional[tuple[float, float]] = None):
        """Attach a :class:`BOMTable` (or build one from assembly items) onto this drawing."""
        from dataclasses import replace as _dc_replace
        from kenforma.drawing.tables import BOMTable

        if isinstance(bom_table, BOMTable):
            table = _dc_replace(bom_table, pos=(float(pos[0]), float(pos[1]))) if pos is not None else bom_table
        elif isinstance(bom_table, (list, tuple)):
            table = BOMTable.from_assembly_items(bom_table)
            if pos is not None:
                table = _dc_replace(table, pos=(float(pos[0]), float(pos[1])))
        else:
            raise TypeError(f'Drawing.add_bom_table() expected a BOMTable or item sequence, got {type(bom_table).__name__}')
        return _attach_annotation(self.annotations, table, caller='Drawing.add_bom_table()')

    def add_balloon(self, item_or_bom, instance_name: Optional[str] = None, *, applies_to=None, pos=None):
        """Construct and attach a :class:`Balloon` annotation onto this drawing."""
        from kenforma.drawing.annotation.balloon import Balloon

        if isinstance(item_or_bom, Balloon):
            balloon = item_or_bom
        elif instance_name is not None:
            balloon = Balloon.for_instance(item_or_bom, instance_name, applies_to=applies_to, pos=pos)
        else:
            balloon = Balloon(item=item_or_bom, applies_to=applies_to, pos=pos)
        return self.annotate(balloon)

    def add_sheet(self, sheet: Optional[Sheet] = None, *,
                  continuation_block: bool = False) -> DrawingSheet:
        """Append a continuation sheet and return it.

        ``sheet`` omitted copies this drawing's size, scale, projection
        and title-block template. The copy uses the **full** title
        block — the same one sheet 1 uses. That is the default (Lead
        ruling). Pass ``continuation_block=True``, or a ``Sheet`` whose
        ``title_block`` is :data:`CONTINUATION_TITLE_BLOCK`, to select
        the reduced Y14.1 continuation block. It is never implied.

        Views and annotations added to the returned sheet stay on that
        sheet. ``self.view`` / ``self.annotate`` still mean sheet 1.
        ``self.export`` writes every sheet, this one included.
        ``self.release`` checks every sheet, then writes them.
        """
        if sheet is not None and not isinstance(sheet, Sheet):
            raise TypeError(
                f'Drawing.add_sheet() expected a Sheet, '
                f'got {type(sheet).__name__}'
            )
        source = self.sheet if sheet is None else sheet
        # Cloning the primary sheet must not share its override dict:
        # filling one sheet's slots would otherwise rewrite the other.
        # Retargeting the template for the reduced block is the same
        # kind of copy. A Sheet the caller handed over is kept as they
        # built it, unless the flag has to point it at the reduced
        # template.
        if sheet is None or continuation_block:
            changes = {
                'title_block_slot_overrides': dict(
                    source.title_block_slot_overrides),
            }
            if continuation_block:
                changes['title_block'] = CONTINUATION_TITLE_BLOCK
            source = replace(source, **changes)
        face = DrawingSheet(sheet=source, owner=self)
        self._continuations.append(face)
        return face

    @property
    def sheets(self) -> tuple:
        """Sheet 1 (this drawing), then each continuation, in order.

        A drawing nobody has called :meth:`add_sheet` on is a one-tuple
        of itself. Existing code that reads ``drawing.sheet`` still
        sees sheet 1.
        """
        return (self,) + tuple(self._continuations)

    def effective_units(self, sheet=None) -> DimUnits:
        """Units this sheet prints linear values in.

        ``Drawing.units`` wins when set. Otherwise IN/INCH/INCHES on
        ``format_for(sheet).linear_unit`` selects inch; anything else
        is millimetres. Continuation sheets pass their own canvas so
        an INCH continuation of a millimetre owner still converts.
        The owner's ``units`` field is what a continuation reads when
        the author set one.
        """
        if self.units is not None:
            return self.units
        return dim_units_from_sheet(self.sheet if sheet is None else sheet)

    def revise(self, letter: str, description: str, *,
               date=None, author: Optional[str] = None) -> Revision:
        """Record one revision on this drawing.

            d.revise('A', 'Initial release')
            d.revise('B', 'Hole pattern moved 2 mm aft')

        Returns the :class:`Revision` so a caller can hand it straight
        to a ``RevisionBlock``, though the block normally reads
        ``drawing.revisions`` itself.

        What this refuses, and what it deliberately does not
        ----------------------------------------------------
        It refuses a **letter Y14.35 excludes** and a **letter already
        recorded on this drawing**. The first is a drafting error with
        no valid reading; the second is a history that contradicts
        itself, and printing both rows would put the contradiction on
        the sheet.

        It does **not** check order. Andrew's Q3 made revision letters a
        record rather than a gate, and an author transcribing an older
        drawing's history has a real reason to enter rows in whatever
        order they have them. The block prints declaration order.
        """
        rev = Revision(letter=letter, description=description,
                       date=date, author=author)
        existing = {r.letter for r in self.revisions}
        if rev.letter in existing:
            raise ValueError(
                f'Revision {rev.letter!r} is already recorded on this '
                f'drawing. Two rows at one revision level is a history '
                f'that disagrees with itself; change the letter, or edit '
                f'the row you meant. Recorded so far: '
                f'{", ".join(sorted(existing))}.')
        self.revisions.append(rev)
        return rev

    def approximated_curves(self) -> list:
        """Every projected polyline on this drawing that stands in for a
        curve nobody could name.

        Empty is the interesting answer: it means every curve on the
        sheet reached it as an exact one, which is what makes a DXF of
        it a controlled document rather than a picture of one.
        """
        from kenforma.drawing.view._hidden_line import approximated_polylines

        out: list = []
        for view in self.views:
            data = getattr(view, 'hidden_line_data', None)
            if data is None:
                continue
            out.extend(approximated_polylines(data()))
        return out

    def tightest_tolerance_band(self) -> float:
        """The smallest tolerance band any dimension on this sheet is
        held to, in mm — the ``±`` value, not the full zone.

        Half of :meth:`Tolerance.width`, which is the whole zone. The
        halving is not arithmetic taste: this package has always
        expressed an approximation as a percentage *of the ± value*
        (``docs/phase-d6-dxf-design.md`` §4: "0.02293 mm … against
        ±0.025 is 92% of the band"), and the release gate quotes those
        percentages back at the reader. One definition, or the number in
        the refusal means something different from the number in the
        doc it cites.

        **A dimension with no explicit tolerance counts at the part
        plus-minus when it is a view of ``declared_dimensions``, else
        at the sheet's default** — not as absent.
        ``Drawing.default_tolerance`` is what an unmatched dimension
        will actually be held to once printed —
        ``uses_default_tolerance`` exists to *warn* that nobody chose it,
        not to say the dimension is untoleranced — so leaving it out
        would let a sheet dodge the gate by omission.

        **Angular dimensions are the exception.** An unset angle is
        not lettered with the millimetre default, so it is not
        counted. A part-declared ``ANGULAR`` plus-minus (degrees) is
        lettered and counted. An annotation that implements
        ``lettered_tolerance`` is the source of truth for that walk.

        **A sheet with no toleranced dimension at all falls back to
        ``default_tolerance``.** That is the honest reading rather than
        a convenience: the default is the sheet's stated answer to "what
        is a dimension held to here if it does not say", so it is the
        band that applies to a sheet that never says. It is also the
        conservative direction — the shipped default is ±0.005 mm, tight
        enough that a sheet with no tolerances refuses nearly any
        approximation, which is the failure a release gate should
        prefer.
        """
        from kenforma.geometry.dimension import effective_dimension_tolerance

        bands = []
        for annotation in self.annotations:
            if not hasattr(annotation, 'tolerance'):
                continue
            lettered = getattr(annotation, 'lettered_tolerance', None)
            if callable(lettered):
                tolerance = lettered(self)
            else:
                tolerance = effective_dimension_tolerance(annotation, self)
            if tolerance is None:
                continue
            bands.append(tolerance.width() / 2.0)
        if not bands:
            return self.default_tolerance.width() / 2.0
        return min(bands)

    def curves_outside_release_tolerance(self) -> list:
        """``(polyline, sagitta_mm)`` for every approximated curve whose
        error exceeds :data:`RELEASE_SAGITTA_FRACTION` of
        :meth:`tightest_tolerance_band`.

        The list :meth:`approximated_curves` returns says *which* runs
        reached the sheet as samples. This says which of them matter,
        and it is the difference between a gate that refuses a sheet and
        one that refuses a sheet **for a reason its own tolerances
        support**. Andrew's decision of 2026-09-09: a blanket rule fired
        across four orders of magnitude, refusing an R1/8 edge break
        whose approximation is 0.24% of its band on the same footing as
        a hole at 92% of its own.
        """
        limit = RELEASE_SAGITTA_FRACTION * self.tightest_tolerance_band()
        from kenforma.drawing.view._hidden_line import polyline_sagitta

        out = []
        for polyline in self.approximated_curves():
            sagitta = polyline_sagitta(polyline)
            if sagitta > limit:
                out.append((polyline, sagitta))
        return out

    def current_revision(self) -> str:
        """The most recently declared revision letter.

        :data:`ORIGINAL_ISSUE` when nothing has been recorded — the
        Y14.35 dash, so a sheet at its original issue reads differently
        from one whose revision field was forgotten.
        """
        return self.revisions[-1].letter if self.revisions else ORIGINAL_ISSUE

    def relevance_hash(self) -> str:
        """``'sha256:<hex>'`` over only the geometry this sheet references.

        The drawing-relevant geometry hash of
        ``docs/drawings-architecture.md``'s fast-forward table, as a
        method on the object it is a property of. Where
        ``part_geometry_hash`` answers "did anything about this part
        change", this answers "did anything *this drawing shows*
        change" — which is the question a stale-pin check should have
        been asking since D2 and could not, because the annotations
        that define the subset do not exist when the part is loaded.

        Built on ``relevance.drawing_relevance_hash``, which walks the
        annotations and keeps the components they name. Cheap enough to
        call at release and not cached: a drawing is mutable up to the
        moment it is rendered, and a cached relevance hash is a stale
        one waiting to be trusted.
        """
        from kenforma.drawing.relevance import drawing_relevance_hash

        return drawing_relevance_hash(self)

    def rebuild_report(self, *, cancel=None):
        """Diff this sheet against the accepted baseline.

        Imported on first call so ``import kenforma.drawing`` and
        ``from kenforma.drawing import Drawing`` do not load the
        snapshot/diff worker. The package-level name is the same
        function, resolved through ``_LAZY``.
        """
        from kenforma.drawing.rebuild_report import rebuild_report as impl
        return impl(self, cancel=cancel)

    def repin_after_review(self, report):
        """Accept ``report`` and move the pins and the baseline."""
        from kenforma.drawing.rebuild_report import (
            repin_after_review as impl,
        )
        return impl(self, report)

    def stale_part_refs(self) -> list:
        """Every ``PartRef`` whose pinned geometry hash no longer matches.

        Empty on a drawing whose parts have not moved, and on one that
        pinned nothing. ``export`` warns about these and ``release``
        adjudicates them.
        """
        return [ref for ref in self.part_refs if ref.geometry_changed]

    def suspended_annotations(self) -> tuple:
        """Every suspended datum and tolerance on the parts this sheet
        references, as ``(PartRef, Suspension)`` pairs.

        A datum or a geometric tolerance whose feature is *suppressed*
        is suspended rather than an error (Andrew, 2026-09-08;
        ``kenforma/geometry/_suspension.py``). That is right while
        somebody is working and wrong on a controlled document, so the
        two halves of this drawing's release gate split on it exactly
        as they do on a stale geometry pin: :meth:`export` warns and
        renders, :meth:`release` refuses.

        Empty for every drawing whose parts suppress nothing, which is
        every drawing that ships. Parts are visited in reference order
        so two calls list the same thing in the same order.
        """
        found = []
        for ref in self.part_refs:
            part = getattr(ref, 'part', None)
            if part is None:
                continue
            for suspension in getattr(part, 'suspended_annotations', ()):
                found.append((ref, suspension))
        return tuple(found)

    def declared_tolerances(self) -> tuple:
        """Every geometric tolerance the parts on this sheet declare.

        This is the D7 Document consume of the same ``Part.tolerances``
        table STEP 4e writes under ``export_step(..., pmi=True)``. The
        sheet reads that table; it does not invent a second copy, and
        it does not invent a dimensions-only dataset — D7 Q3 forbids
        that partial MBD, on the exporter and here for the same
        reason.

        Empty when no loaded part has done MBD, which is every part
        that has not called ``NamedFace.tolerance``. A part that
        declares nothing is not a wrong part; it is a part nobody has
        done MBD for — the same standing-down
        ``_declared_datum_letters`` already does for a part with no
        datum table.

        Parts are visited in reference order, then each view's part,
        with each ``Tolerance`` object once, so two calls list the
        same declarations in the same order and a part that is both
        a ``PartRef`` and a view's part is not listed twice.
        """
        found = []
        seen: set[int] = set()

        def _take(part) -> None:
            if part is None:
                return
            table = getattr(part, 'tolerances', None)
            if not table:
                return
            for tolerance in table:
                marker = id(tolerance)
                if marker in seen:
                    continue
                seen.add(marker)
                found.append(tolerance)

        for ref in self.part_refs:
            _take(getattr(ref, 'part', None))
        for view in self.views:
            _take(getattr(view, 'part', None))
        return tuple(found)

    def sheet_declared_frames(self) -> tuple:
        """Every feature control frame this sheet draws.

        The sheet half of the D7 consume. :meth:`declared_tolerances`
        is the part half (#580) — the same ``Part.tolerances`` table
        STEP 4e writes. A frame here may be a *view* of one of those
        declarations (``FeatureControlFrame.of`` /
        ``CompositeFrame.of``), or an inline frame
        on a part that has done no MBD. It does not invent a
        dimensions-only dataset; D7 Q3 forbids that partial MBD on
        the exporter and here for the same reason.

        ``CompositeFrame`` counts as one annotation with two
        segments. Datum symbols are not frames and are not listed.
        Empty when the sheet has no frames, which is every shipped
        drawing that is not ``bracket_gdt``.
        """
        from kenforma.drawing.annotation.gdt import (
            CompositeFrame, FeatureControlFrame,
        )

        kinds = (FeatureControlFrame, CompositeFrame)
        return tuple(a for a in self.annotations if isinstance(a, kinds))

    def shown_tolerances(self) -> tuple:
        """``declared_tolerances`` that have a matching frame on the sheet.

        A declaration is shown when any sheet frame draws its semantic
        three — the same match ``_check_tolerance_declared`` already
        uses. Order follows :meth:`declared_tolerances`. A floating
        inline frame that restates the declaration counts, because
        #580 already accepts that restatement.
        """
        from kenforma.drawing.annotation.gdt import frame_is_view_of

        frames = self.sheet_declared_frames()
        if not frames:
            return ()
        return tuple(
            tolerance for tolerance in self.declared_tolerances()
            if any(frame_is_view_of(frame, tolerance) for frame in frames)
        )

    def unshown_tolerances(self) -> tuple:
        """``declared_tolerances`` with no matching frame on this sheet.

        The part has done MBD; the sheet has not drawn every
        declaration. Empty when the sheet shows them all, and empty
        when the part declares nothing. Does not invent frames.
        """
        shown = {id(tolerance) for tolerance in self.shown_tolerances()}
        return tuple(
            tolerance for tolerance in self.declared_tolerances()
            if id(tolerance) not in shown
        )

    def sheet_only_frames(self) -> tuple:
        """Sheet frames that are not a view of ``declared_tolerances``.

        Empty when every frame is a view of the part table. When the
        part has done no MBD, every frame on the sheet is listed —
        D7 §2's standing-down: inline frames still work, and this
        method is how the consume *sees* those sheet-declared
        requirements without writing a second part table (and without
        inventing size dimensions).

        When the part *has* done MBD, a leftover here is the invented
        frame #580 already skips on draft.
        """
        from kenforma.drawing.annotation.gdt import frame_is_view_of

        declared = self.declared_tolerances()
        if not declared:
            return self.sheet_declared_frames()
        return tuple(
            frame for frame in self.sheet_declared_frames()
            if not any(frame_is_view_of(frame, tolerance)
                       for tolerance in declared)
        )

    def declared_dimensions(self) -> tuple:
        """Every size/location dimension the parts on this sheet declare.

        The D7 dimensions-only *dataset* — ``Part.dimensions``, the
        twin of :meth:`declared_tolerances`. It is not written to
        STEP: D7 Q3 forbids a dimensions-only *export*. The sheet
        reads the table; it does not invent a second copy.

        Empty when no loaded part has declared a size dimension,
        which is every shipped part today. Parts are visited in
        reference order, then each view's part, each
        ``DeclaredDimension`` once.
        """
        found = []
        seen: set[int] = set()

        def _take(part) -> None:
            if part is None:
                return
            table = getattr(part, 'dimensions', None)
            if not table:
                return
            for dimension in table:
                marker = id(dimension)
                if marker in seen:
                    continue
                seen.add(marker)
                found.append(dimension)

        for ref in self.part_refs:
            _take(getattr(ref, 'part', None))
        for view in self.views:
            _take(getattr(view, 'part', None))
        return tuple(found)

    def sheet_declared_dimensions(self) -> tuple:
        """Every size/location dimension this sheet draws.

        The denser sheet consume: :meth:`sheet_declared_frames` is
        the FCF half; this is Linear / Diameter / Radial / Diametral
        / Angular / Ordinate / Baseline / HoleCallout. Feature
        control frames stay on the other list. Empty when the sheet
        has no dimensions.
        """
        from kenforma.geometry.dimension import sheet_dimension_types

        kinds = sheet_dimension_types()
        return tuple(a for a in self.annotations if isinstance(a, kinds))

    def shown_dimensions(self) -> tuple:
        """``declared_dimensions`` that have a matching annotation.

        A declaration is shown when any sheet dimension draws its
        kind and faces — the same match ``dimension_is_view_of``
        uses. Order follows :meth:`declared_dimensions`.
        """
        from kenforma.geometry.dimension import dimension_is_view_of

        annotations = self.sheet_declared_dimensions()
        if not annotations:
            return ()
        return tuple(
            dimension for dimension in self.declared_dimensions()
            if any(dimension_is_view_of(annotation, dimension)
                   for annotation in annotations)
        )

    def unshown_dimensions(self) -> tuple:
        """``declared_dimensions`` with no matching annotation on this sheet."""
        shown = {id(dimension) for dimension in self.shown_dimensions()}
        return tuple(
            dimension for dimension in self.declared_dimensions()
            if id(dimension) not in shown
        )

    def sheet_only_dimensions(self) -> tuple:
        """Sheet dimensions that are not a view of ``declared_dimensions``.

        Empty when every dimension is a view of the part table. When
        the part has declared no size dimensions, every dimension on
        the sheet is listed — the standing-down
        :meth:`sheet_only_frames` already does for inline frames.
        """
        from kenforma.geometry.dimension import dimension_is_view_of

        declared = self.declared_dimensions()
        if not declared:
            return self.sheet_declared_dimensions()
        return tuple(
            annotation for annotation in self.sheet_declared_dimensions()
            if not any(dimension_is_view_of(annotation, dimension)
                       for dimension in declared)
        )

    def declared_datum_targets(self) -> tuple:
        """Every Y14.5 §4.24 target the parts on this sheet declare.

        Wave 224 leftover: the Document consume of the same
        ``Part.datum_targets`` table the 3D overlay already paints
        (#1023). The sheet reads that table; it does not invent a
        second copy. Empty when no loaded part has called
        ``NamedFace.datum_target``. A part that declares nothing
        is not a wrong part — the same standing-down
        :meth:`declared_tolerances` already does.
        """
        found = []
        seen: set[int] = set()

        def _take(part) -> None:
            if part is None:
                return
            table = getattr(part, 'datum_targets', None)
            if not table:
                return
            for target in table:
                marker = id(target)
                if marker in seen:
                    continue
                seen.add(marker)
                found.append(target)

        for ref in self.part_refs:
            _take(getattr(ref, 'part', None))
        for view in self.views:
            _take(getattr(view, 'part', None))
        return tuple(found)

    def sheet_declared_targets(self) -> tuple:
        """Every ``DatumTarget`` this sheet draws.

        The sheet half of the Wave 224 consume.
        :meth:`declared_datum_targets` is the part half. A target
        here may be a *view* of one of those declarations
        (``DatumTarget.of``), or an inline target on a part that
        has declared none. Feature control frames and boxed datum
        letters are not listed.
        """
        from kenforma.drawing.annotation.datum_symbol import DatumTarget

        return tuple(
            annotation for annotation in self.annotations
            if isinstance(annotation, DatumTarget)
        )

    def shown_datum_targets(self) -> tuple:
        """``declared_datum_targets`` that have a matching sheet target.

        A declaration is shown when any sheet target draws its
        letter / index / area / movable — the same match
        ``target_is_view_of`` already uses. Order follows
        :meth:`declared_datum_targets`.
        """
        from kenforma.geometry.datum import target_is_view_of

        annotations = self.sheet_declared_targets()
        if not annotations:
            return ()
        return tuple(
            target for target in self.declared_datum_targets()
            if any(target_is_view_of(annotation, target)
                   for annotation in annotations)
        )

    def unshown_datum_targets(self) -> tuple:
        """``declared_datum_targets`` with no matching target on this sheet."""
        shown = {id(target) for target in self.shown_datum_targets()}
        return tuple(
            target for target in self.declared_datum_targets()
            if id(target) not in shown
        )

    def sheet_only_targets(self) -> tuple:
        """Sheet targets that are not a view of ``declared_datum_targets``.

        Empty when every target is a view of the part table. When
        the part has declared no targets, every target on the
        sheet is listed — the standing-down
        :meth:`sheet_only_frames` already does for inline frames.
        """
        from kenforma.geometry.datum import target_is_view_of

        declared = self.declared_datum_targets()
        if not declared:
            return self.sheet_declared_targets()
        return tuple(
            annotation for annotation in self.sheet_declared_targets()
            if not any(target_is_view_of(annotation, target)
                       for target in declared)
        )

    def uncovered_tolerances(self, *siblings) -> tuple:
        """``declared_tolerances`` shown on neither this sheet nor any sibling.

        :meth:`unshown_tolerances` is one sheet. Y14.5 §1.4(f) splits a
        feature of size across a multi-sheet drawing, so a leftover on
        *this* sheet is not a defect when a sibling draws it. The union
        is semantic (``frame_is_view_of``), not object identity — two
        ``.kendraw`` files load two Part instances.

        Empty when the part has done no MBD, or the set shows every
        declaration. ``siblings`` omitted is :meth:`unshown_tolerances`.
        Order follows :meth:`declared_tolerances`.
        """
        sheets = (self,) + tuple(s for s in siblings if s is not None)
        return tuple(
            tolerance for tolerance in self.declared_tolerances()
            if not any(_tolerance_shown_on(sheet, tolerance)
                       for sheet in sheets)
        )

    def uncovered_dimensions(self, *siblings) -> tuple:
        """``declared_dimensions`` shown on neither this sheet nor any sibling.

        The size/location half of :meth:`uncovered_tolerances`. Semantic
        match via ``dimension_is_view_of``. Empty when nothing is
        declared or the set covers every declaration.
        """
        sheets = (self,) + tuple(s for s in siblings if s is not None)
        return tuple(
            dimension for dimension in self.declared_dimensions()
            if not any(_dimension_shown_on(sheet, dimension)
                       for sheet in sheets)
        )

    def uncovered_declarations(self, *siblings) -> tuple:
        """Uncovered tolerances then dimensions — inspector order."""
        return (
            self.uncovered_tolerances(*siblings)
            + self.uncovered_dimensions(*siblings)
        )

    def _first_uncovered_sheet(self, coverage):
        """``(index, leftovers)`` for the sheet that blocks, or None.

        ``index`` is 1-based, or ``None`` when the refusal is not
        about one sheet. Every other sheet of this drawing is a
        sibling, so a view on sheet 2 covers a feature for sheet 1.
        ``coverage is None`` stands down on a sheet that never started
        drawing the part table (``bracket.kendraw`` next to
        ``bracket_gdt``). An explicit ``coverage`` — including the
        empty tuple, and including a same-drawing sheet — is a
        completeness claim: leftovers refuse even when no sheet
        drew them. That claim is drawing-wide, so the error names
        the sheet that actually started and otherwise names none.
        Same-drawing sheets in ``coverage`` are not extra siblings;
        they already count.
        """
        explicit = _as_coverage(coverage)
        external = tuple(
            item for item in explicit
            if not _is_same_drawing_sheet(self, item)
        )
        completeness = coverage is not None
        unstarted = None
        for index, face in enumerate(self.sheets, start=1):
            siblings = tuple(
                other for other in self.sheets if other is not face
            ) + external
            leftover = Drawing.uncovered_declarations(face, *siblings)
            if not leftover:
                continue
            started = bool(
                Drawing.shown_tolerances(face)
                or Drawing.shown_dimensions(face)
            )
            if started:
                return index, leftover
            if completeness and unstarted is None:
                unstarted = leftover
        if unstarted is not None:
            return None, unstarted
        return None

    def conflicting_declared_bands(self) -> tuple:
        """Sheet dimensions whose explicit tolerance disagrees with
        the matching ``Part.dimensions`` plus-minus.

        #745 lets an explicit sheet band win at *render* so a draft
        shows what the author typed. Two numbers for one feature of
        size is the failure a released document must not be the
        place to discover: the STEP ``pmi=True`` file carries the
        part table, the sheet would letter the other band, and a
        vendor cannot tell which hold the part is made to.

        Empty when nothing is declared, every view inherits, or
        every restatement matches. Standing-down is the same as
        :func:`~kenforma.geometry.dimension.declared_plus_minus_for`:
        a sheet of a part that has done no MBD is not a wrong
        sheet. Order follows :meth:`sheet_declared_dimensions`.
        Each item is ``(annotation, declared)``.
        """
        from kenforma.geometry.dimension import conflicting_declared_band

        found = []
        for annotation in self.sheet_declared_dimensions():
            declared = conflicting_declared_band(annotation, self)
            if declared is not None:
                found.append((annotation, declared))
        return tuple(found)

    def presentation_placements(self) -> tuple:
        """Derived annotation-plane placements for declared PMI.

        First presentation-PMI placement slice. The 3D viewer
        consume is :meth:`presentation_callouts`. Order is
        datums, then datum targets, then tolerances, then
        dimensions — the reference frame first, then the same
        order View ▸ PMI lists. An author ``.present_at``
        override wins over the
        derived text point. A declaration whose faces cannot be
        predicted (and has no author plane) is omitted rather
        than invented. Empty when the loaded parts declare
        nothing predictable.
        """
        from kenforma.geometry.presentation import (
            placement_for_datum,
            placement_for_dimension,
            placement_for_tolerance,
        )

        found = []
        seen: set[int] = set()

        def _take(part) -> None:
            if part is None:
                return
            marker = id(part)
            if marker in seen:
                return
            seen.add(marker)
            table = getattr(part, 'datums', None) or {}
            datums = (
                [table[key] for key in sorted(table)]
                if isinstance(table, dict) else list(table)
            )
            for datum in datums:
                placement = placement_for_datum(part, datum)
                if placement is not None:
                    found.append((datum, placement))
            for target in getattr(part, 'datum_targets', ()) or ():
                placement = placement_for_datum(part, target)
                if placement is not None:
                    found.append((target, placement))
            for tolerance in getattr(part, 'tolerances', ()) or ():
                placement = placement_for_tolerance(part, tolerance)
                if placement is not None:
                    found.append((tolerance, placement))
            for dimension in getattr(part, 'dimensions', ()) or ():
                placement = placement_for_dimension(part, dimension)
                if placement is not None:
                    found.append((dimension, placement))

        for ref in self.part_refs:
            _take(getattr(ref, 'part', None))
        for view in self.views:
            _take(getattr(view, 'part', None))
        return tuple(found)

    def presentation_callouts(self) -> tuple:
        """Drawable 3D presentation callouts for declared PMI.

        Presentation-viewer consume. Leaders + filled Y14.2 arrows
        + plus-minus glyphs + Y14.5 datum triangles + labels from
        :meth:`presentation_placements`, including author
        ``.present_at`` and the hole-callout stack. Not full D7.
        """
        from kenforma.geometry.presentation_view import (
            callouts_from_drawing,
        )
        return callouts_from_drawing(self)

    def add_part_ref(self, ref: PartRef) -> PartRef:
        """Register a PartRef. Normally called from ``Drawing.load_part``
        (Commit 2); rarely useful directly."""
        if not isinstance(ref, PartRef):
            raise TypeError(
                f'Drawing.add_part_ref() expected a PartRef instance, '
                f'got {type(ref).__name__}'
            )
        self.part_refs.append(ref)
        return ref

    def standard_layout(self, name: str, part=None) -> tuple:
        """Apply a named auto-layout, returning the views it created.

        Thin convenience wrapper around
        ``kenforma.drawing.layout.standard_layout``. See that function's
        docstring for the supported layout names and return-tuple
        conventions.

        Example::

            d = Drawing(sheet=Sheet.B())
            d.load_part(__file__, 'parts/bracket.py')
            top, front, right = d.standard_layout('three_view')
            front.move_to(200, 150)         # post-hoc override
        """
        # Local import to avoid an import cycle between document.py and
        # layout/auto.py (auto.py needs OrthographicView, which is fine
        # at module-import time; document.py needs standard_layout, which
        # in turn needs Drawing's type for annotation — break the cycle
        # at call time).
        from kenforma.drawing.layout.auto import standard_layout
        return standard_layout(self, name, part=part)

    # ── Diagnostic helpers ───────────────────────────────────────────────────

    def annotations_using_default_tolerance(self) -> list:
        """Return every Annotation that fell back to ``self.default_tolerance``.

        The export pipeline emits a warning listing these so users can
        audit which dimensions were left implicit. Returns an empty list
        when ``annotations`` is empty or every annotation had an explicit
        tolerance.
        """
        from kenforma.geometry.dimension import declared_plus_minus_for

        found = []
        for annotation in self.annotations:
            if not getattr(annotation, 'uses_default_tolerance', lambda: False)():
                continue
            if declared_plus_minus_for(annotation, self) is not None:
                continue
            found.append(annotation)
        return found

    # ── Loader ───────────────────────────────────────────────────────────────

    def load_part(
        self,
        caller_file:   str,
        path:          'str | Path',
        *,
        git_ref:       Optional[str] = None,
        file_hash:     Optional[str] = None,
        geometry_hash: Optional[str] = None,
        configuration: Optional[str] = None,
        update_pins:   bool = True,
    ) -> 'Part':
        """Load a Part from a ``.kenforma`` file with optional hash pinning.

        Parameters
        ----------
        caller_file
            Always ``__file__`` from the calling ``.kendraw``. The path
            argument resolves relative to this file's parent.
        path
            Path to the ``.kenforma`` file. Relative paths resolve against
            ``Path(caller_file).parent``; absolute paths pass through.
        git_ref, geometry_hash
            Stored on the resulting ``PartRef`` but not validated in D2.
            Enforced in D6.
        file_hash
            SHA-256 hex digest of the ``.kenforma`` source. If the live
            file's hash doesn't match, this method warns and rewrites
            ``caller_file`` in place to update the pin — unless
            ``update_pins=False``, in which case the mismatch raises.
        configuration
            Part-configuration name to activate after the source
            runs. ``None`` (the default, and every existing
            ``.kendraw``) leaves the part as the file left it.
            Recorded on the ``PartRef`` so a later load of the same
            sheet sees the same row. The geometry hash is taken after
            that activate. An unknown name raises ``PartLoadError``
            listing the names the part has, and does not append a
            ``PartRef``.
        update_pins
            If True (default), a hash mismatch warns + rewrites the
            ``.kendraw`` source. If False, a mismatch raises
            ``PartHashMismatchError``. Set False to enforce strict
            release-mode behavior. The CLI flag ``--no-update-pins``
            wires this through.

        Returns
        -------
        Part
            The Part defined by the ``.kenforma`` file. A ``PartRef``
            is also registered on ``self.part_refs`` as a side effect.

        Raises
        ------
        FileNotFoundError
            The resolved part path doesn't exist.
        PartHashMismatchError
            ``update_pins=False`` and the hash didn't match.
        PartLoadError
            The ``.kenforma`` source raised during execution, its
            namespace didn't contain a ``part`` variable, or
            ``configuration`` named a row the part does not have.

        Notes
        -----
        The loader uses ``kenforma.units.execute_kenforma_source`` —
        the same machinery that powers ``kenforma run`` and the UI's
        run-on-change pipeline — and injects the same ``__file__`` and
        ``__kenforma_base__`` globals ``KenformaRunner.run`` does, so a
        part that reads a sibling file via ``Path(__file__).parent``
        under a ``.kendraw`` does what it does under ``kenforma run``.
        """
        # ── Resolve the part path against the caller's directory ────────────
        caller_path = Path(caller_file).resolve()
        # The .kendraw's own location, recorded the first time anything
        # tells us: project configuration is found by walking up from
        # it, not from wherever the tool happened to be invoked. First
        # caller wins, because a drawing has one source file however
        # many parts it loads.
        if self.source_path is None:
            self.source_path = caller_path
        part_path = Path(path)
        if not part_path.is_absolute():
            part_path = (caller_path.parent / part_path).resolve()

        if not part_path.is_file():
            raise FileNotFoundError(
                f'Drawing.load_part: part file not found at {part_path}\n'
                f'  (resolved from caller_file={caller_file!r}, path={path!r})'
            )

        # ── Read source + check hash ────────────────────────────────────────
        source = part_path.read_text(encoding='utf-8')
        actual_hash = hashlib.sha256(source.encode('utf-8')).hexdigest()

        # Hold a file_hash rewrite until the source has run and the
        # configuration (if any) has activated. An unknown name must
        # leave the .kendraw untouched.
        pending_hash_rewrite = None
        if file_hash is not None and file_hash != actual_hash:
            # update_pins is False if either the per-call argument says so
            # OR the module-level strict flag is set (typically by the
            # CLI's --no-update-pins flag).
            effective_update = update_pins and not _STRICT_PINS
            if not effective_update:
                raise PartHashMismatchError(
                    f'file_hash mismatch for {part_path}\n'
                    f'  expected: {file_hash}\n'
                    f'  actual:   {actual_hash}\n'
                    f'  (strict mode active: '
                    f'update_pins={update_pins}, _STRICT_PINS={_STRICT_PINS})'
                )
            pending_hash_rewrite = (file_hash, actual_hash)

        # ── Execute the .kenforma source ────────────────────────────────────
        # Delayed import: kenforma.units pulls in a lot, and the loader is
        # not on the hot path of constructing Drawings.
        from kenforma.units import execute_kenforma_source
        try:
            namespace = execute_kenforma_source(
                source,
                extra_globals=_kenforma_run_globals(part_path),
                filename=str(part_path),
            )
        except Exception as e:
            raise PartLoadError(
                f'Drawing.load_part: error executing {part_path}\n'
                f'  {type(e).__name__}: {e}'
            ) from e

        part = namespace.get('part')
        if part is None:
            raise PartLoadError(
                f'Drawing.load_part: {part_path} did not define a '
                f"top-level 'part' variable. Every .kenforma file must "
                f'assign its Part to a name called `part`.'
            )

        # Activate after the source runs so a .kendraw can pin a row
        # without the .kenforma having to end on it. None is a no-op:
        # the live tree is whatever the file left, and the hash below
        # matches today's load_part.
        if configuration is not None:
            try:
                part.activate_configuration(configuration)
            except (ValueError, LookupError) as exc:
                names = getattr(part, 'configurations', ()) or ()
                available = ', '.join(str(n) for n in names)
                error = PartLoadError(
                    f'Drawing.load_part: {exc} '
                    f'Available: {available}.'
                )
                error.available = tuple(names)
                raise error from exc

        if pending_hash_rewrite is not None:
            old_hash, new_hash = pending_hash_rewrite
            logger.warning(
                'file_hash for %s changed; auto-updating pin in %s\n'
                '  old: %s\n'
                '  new: %s',
                part_path.name, caller_path.name, old_hash, new_hash,
            )
            _rewrite_hash_in_kendraw(caller_path, old=old_hash, new=new_hash)

        # PartRef is built only after a successful activate, so an
        # unknown name never appends a half-loaded ref.
        ref = PartRef(
            path          = part_path,
            git_ref       = git_ref,
            file_hash     = actual_hash,    # store the freshly-computed value
            geometry_hash = geometry_hash,
            configuration = configuration,
            part          = part,
        )

        # ── Record the geometry pin (D6 item 2, Andrew's answer) ───────────
        # Recorded here, adjudicated at release. This used to raise on
        # any mismatch — the conservative fallback the architecture doc
        # always described as temporary, because at *this* moment the
        # drawing has no annotations and so nothing can say whether the
        # change touched anything the sheet shows. `release` can, and
        # does. The asymmetry with file_hash above survives and inverts:
        # a file_hash mismatch is rewritten here because a reformat is
        # not a change to the part, and a geometry mismatch is carried
        # forward because deciding it needs a drawing that exists yet.
        from kenforma.geometry import part_geometry_hash

        actual_geometry = part_geometry_hash(part)
        ref.geometry_hash = actual_geometry
        ref.pinned_geometry_hash = geometry_hash
        ref.geometry_changed = (geometry_hash is not None
                                and geometry_hash != actual_geometry)
        if ref.geometry_changed:
            logger.warning(
                "geometry_hash for %s has moved since this drawing pinned "
                "it\n  pinned: %s\n  actual: %s\n  Recorded, not refused: "
                "whether it matters to this sheet is a question release() "
                "answers, because only then do the annotations exist.",
                part_path.name, geometry_hash, actual_geometry,
            )

        self.part_refs.append(ref)
        return part

    # ── Export ───────────────────────────────────────────────────────────────

    # ── GD&T and the release gate (D5.5) ─────────────────────────────────────

    def has_gdt(self) -> bool:
        """True if any annotation on this drawing is a GD&T annotation.

        What "GD&T" means here is the set of annotations that carry
        Y14.5 *geometric* tolerancing — feature control frames and the
        two datum symbols — not dimensions, which have always carried
        plus/minus tolerances and have always been fine in every
        backend.

        Two callers, and they are the two halves of design doc §6: the
        title block asks so it can mark a non-TikZ render as a draft,
        and ``release`` asks so it can refuse one.
        """
        return _annotations_have_gdt(self.annotations)

    def release(
        self,
        path: 'str | Path',
        *,
        backend: str = 'latex',
        strict: bool = True,
        compile: bool = False,
        coverage=None,
    ) -> Path:
        """Export as a *released* drawing, or refuse.

        Every gate walks every sheet. A failure names the sheet when
        one applies, ``sheet 2 of 3: ...``, and gives no sheet prefix
        when it does not. The drawing's own sheets count as
        coverage, so a view on sheet 2 covers a feature for sheet 1.
        Passing ``coverage=`` a sheet of this same drawing still
        works and warns :class:`DeprecationWarning`. Another drawing
        passed as ``coverage=`` is unchanged.

        The difference between this and ``export`` is the point of it.
        ``export`` produces a preview or a draft and tolerates a
        missing annotation by default; ``release`` produces a
        controlled document, so:

        - **GD&T requires the LaTeX backend.** A feature control frame
          drawn in a plain font is geometrically correct and
          typographically wrong, and a released drawing is exactly
          where that stops being acceptable. Andrew confirmed the
          refusal (design doc §10, answer 2); §6 and D5-7 specify it.
          Measured rather than assumed: the font the PDF backend has
          cannot draw nine of the fourteen characteristic symbols or
          either material modifier.
        - **``strict`` defaults to True**, inverting ``export``'s
          default. One unresolvable anchor should not cost you a
          preview; it absolutely should stop a release, because the
          file would go to a vendor missing a dimension.

        - **A suspended datum or tolerance refuses the release.**
          Suppressing a feature suspends the annotations declared on
          its faces rather than raising (Andrew, 2026-09-08), which is
          what makes suppression usable while working. The other half
          of that decision is here: the part still declares a
          requirement its current geometry does not carry, and a
          controlled document must not be the place that is discovered.

        - **A DXF is refused while any curve on it is approximate.**
          Andrew's D6 Q3: DXF is draft-only until its curves are exact.
          They are exact now for a curve HLR can name — a hole comes
          out as a ``CIRCLE`` of the dimensioned radius — and they are
          not for one it cannot, which is a real case rather than a
          hypothetical. So the gate is per sheet rather than a blanket
          refusal: ``bracket`` passes it and ``coffee_mug``, whose
          swept handle is a B-spline, does not.

        - **A sheet band that disagrees with the part table refuses.**
          #745 inherit is the draft consume: an explicit
          ``LinearDimension.tolerance`` still letters what the
          author typed. A *release* of that disagreement is two
          numbers for one feature of size — the STEP ``pmi=True``
          file carries ``PlusMinus``, the sheet letters the other
          band. A matching restatement and a silent inherit both
          pass. Omission of an unshown declaration is not *this*
          gate (Y14.5 §1.4(f) splits sizes across sheets).

        - **An uncovered MBD declaration refuses when a sheet
          started drawing the part table.** ``shown_tolerances`` /
          ``shown_dimensions`` non-empty plus a leftover is a
          half-drawn dataset: the STEP ``pmi=True`` file carries
          every declaration, the sheet would omit one. Sheets of
          this drawing cover each other. Pass ``coverage=`` a
          *different* drawing (VAS-0005-01 covering what lives on
          a sheet that is not this file). Passing a sheet of this
          drawing is deprecated. ``coverage=()`` claims the set is
          complete. A sheet that never consumed the table
          (``bracket.kendraw`` next to ``bracket_gdt``) stands
          down — omission there is a coverage policy, not a
          manufacturing-document defect.

        What it records, and what it does not gate on
        --------------------------------------------
        It writes :attr:`release_info` — the current revision letter and
        today's date. Andrew's Q3 (D6 outline §4) settled that this is a
        **record and never a gate**: releasing at a level already
        released is not refused, and there is no sign-off chain.

        That is narrower than ``docs/drawings-architecture.md``
        §"Draft vs released modes", which bundles the revision letter
        into the same paragraph as the hash check. The two are
        separable and now separated — the hard error on a *stale*
        drawing belongs to the hash, and stays.

        A drawing with no ``revise()`` call records
        :data:`~kenforma.drawing.revision.ORIGINAL_ISSUE`.

        Raises
        ------
        ReleaseRefused
            The drawing carries GD&T on any sheet and ``backend`` is
            not ``'latex'``; a DXF or first-slice DWG release still
            holds an approximated curve on any sheet; a part it
            references has a suspended datum or tolerance; a sheet
            dimension's explicit tolerance disagrees with the matching
            part plus-minus; or a declaration a sheet started drawing
            is still uncovered after the drawing's own sheets and
            ``coverage`` siblings. The message names the sheet.
        """
        explicit_coverage = _as_coverage(coverage)
        if any(_is_same_drawing_sheet(self, item)
               for item in explicit_coverage):
            warnings.warn(
                'passing coverage= for sheets of the same drawing is '
                'deprecated; a drawing\'s own sheets count as coverage '
                'automatically',
                DeprecationWarning,
                stacklevel=2,
            )

        sheet_count = len(self.sheets)

        if backend in DRAFT_ONLY_UNTIL_EXACT_BACKENDS:
            for index, face in enumerate(self.sheets, start=1):
                over = Drawing.curves_outside_release_tolerance(face)
                if not over:
                    continue
                band = Drawing.tightest_tolerance_band(face)
                limit = RELEASE_SAGITTA_FRACTION * band
                worst = max(sagitta for _, sagitta in over)
                if backend == 'kf1dwg':
                    label = 'KF1DWG'
                elif backend in ('dxf', 'dxf2013'):
                    label = 'DXF'
                else:
                    label = backend.upper()
                prefix = _sheet_gate_prefix([index], sheet_count)
                raise ReleaseRefused(
                    prefix
                    + f'This drawing cannot be released as {label}: '
                    f'{len(over)} projected curve(s) reached the sheet as '
                    f'sampled polylines rather than as CIRCLE or ARC '
                    f'entities, and the polygon they would be released as '
                    f'departs from the part by more than this sheet\'s '
                    f'tolerances allow. Worst measured sagitta '
                    f'{worst:.5f} mm, against a limit of {limit:.5f} mm — '
                    f'{RELEASE_SAGITTA_FRACTION:.0%} of the tightest '
                    f'tolerance on the sheet, ±{band:.4f} mm. That is '
                    f'{worst / band:.1%} of the band spent before the '
                    f'machine moves. HLR returns a B-spline for a curve '
                    f'it cannot name and nothing is fitted to one, '
                    f'because a wrong circle in a {label} is a hole cut in '
                    f'the wrong place. Export it as a draft with '
                    f'drawing.export(..., backend={backend!r}), or release '
                    f'through {RELEASE_BACKEND!r}.')

        gdt_sheets = [
            index for index, face in enumerate(self.sheets, start=1)
            if _annotations_have_gdt(face.annotations)
        ]
        if gdt_sheets and backend != RELEASE_BACKEND:
            prefix = _sheet_gate_prefix(gdt_sheets, sheet_count)
            raise ReleaseRefused(
                prefix
                + f'This drawing carries GD&T, so it can only be released '
                f'through the {RELEASE_BACKEND!r} backend; got '
                f'{backend!r}. A feature control frame rendered by '
                f'{backend!r} is typographically plain — correct geometry, '
                f'substitute glyphs — which is fine for a preview and not '
                f'fine for a controlled document. Use '
                f'drawing.export(..., backend={backend!r}) for a draft, or '
                f'release through {RELEASE_BACKEND!r}.')
        suspended = self.suspended_annotations()
        if suspended:
            shown_on = []
            for ref, _suspension in suspended:
                shown_on.extend(_sheet_indexes_showing_part(
                    self, getattr(ref, 'part', None)))
            # part_refs are drawing-wide. No view and no anchored
            # annotation means no sheet to name, same as a stale pin.
            detail = '\n'.join(
                f'  {ref.path.name}: {suspension}'
                for ref, suspension in suspended)
            features = sorted({s.feature for _, s in suspended})
            prefix = _sheet_gate_prefix(sorted(set(shown_on)), sheet_count)
            raise ReleaseRefused(
                prefix
                + f'This drawing cannot be released: '
                f'{len(suspended)} declared annotation(s) on its part(s) '
                f'are suspended because the feature that makes their face '
                f'is suppressed.\n{detail}\n'
                f'A suspended annotation is a requirement the part still '
                f'declares and the geometry does not currently carry, so a '
                f'released drawing would be controlled against a part that '
                f'is not the part. Unsuppress '
                f'{", ".join(repr(f) for f in features)} and release again, '
                f'or clear the declaration if it is really gone. Export it '
                f'as a draft with drawing.export(...) meanwhile.')
        for index, face in enumerate(self.sheets, start=1):
            conflicts = Drawing.conflicting_declared_bands(face)
            if not conflicts:
                continue
            lines = []
            for annotation, declared in conflicts:
                explicit = getattr(annotation, 'tolerance', None)
                band = getattr(declared, 'plus_minus', None)
                sheet_text = (
                    explicit.render_suffix(0.0)
                    if explicit is not None
                    and hasattr(explicit, 'render_suffix')
                    else repr(explicit))
                part_text = (
                    band.render_suffix(0.0)
                    if band is not None and hasattr(band, 'render_suffix')
                    else repr(band))
                faces = '–'.join(getattr(declared, 'face_ids', ()) or ('?',))
                kind = getattr(getattr(declared, 'kind', None), 'name',
                               declared)
                lines.append(
                    f'  {kind} on {faces}: sheet {sheet_text}, '
                    f'part {part_text}')
            prefix = _sheet_gate_prefix([index], sheet_count)
            raise ReleaseRefused(
                prefix
                + f'This drawing cannot be released: '
                f'{len(conflicts)} sheet dimension(s) letter a tolerance '
                f'that disagrees with the matching Part.dimensions '
                f'plus-minus.\n' + '\n'.join(lines) + '\n'
                'Two numbers for one feature of size is a controlled '
                'document that cannot tell a vendor which band the '
                'part is held to — the STEP pmi=True file carries the '
                'part table, the sheet would carry the other. Drop the '
                'explicit annotation tolerance so the sheet inherits, '
                'restate the same band, or change the part table. '
                'Export it as a draft with drawing.export(...) '
                'meanwhile.')

        uncovered = self._first_uncovered_sheet(coverage)
        if uncovered:
            index, leftovers = uncovered
            lines = [_describe_uncovered(record) for record in leftovers]
            has_siblings = sheet_count > 1 or coverage is not None
            prefix = _sheet_gate_prefix(
                [] if index is None else [index], sheet_count)
            raise ReleaseRefused(
                prefix
                + f'This drawing cannot be released: '
                f'{len(leftovers)} declared annotation(s) on its part(s) '
                f'are not shown on this sheet'
                + (' or its coverage siblings' if has_siblings else '')
                + '.\n' + '\n'.join(f'  {line}' for line in lines) + '\n'
                'The STEP pmi=True file carries every declaration; a '
                'released sheet that started drawing that table cannot '
                'omit one. Draw the leftover, or pass coverage= another '
                'drawing that shows it (Y14.5 §1.4(f)). '
                + ('Sheets of this drawing count as coverage '
                   'automatically. ' if sheet_count > 1 else '')
                + 'coverage=() claims this sheet is the complete set. '
                'Export it as a draft with drawing.export(...) '
                'meanwhile.')

        self._adjudicate_stale_pins()
        out = self.export(path, backend=backend, strict=strict,
                          compile=compile)
        self.release_info = ReleaseInfo(
            revision=self.current_revision(),
            released_date=_date.today(),
        )
        return out

    def _adjudicate_stale_pins(self) -> None:
        """Fast-forward rules 3 and 4, at the one moment they can be asked.

        Rule 3 — *geometry hash differs, drawing-relevant geometry hash
        matches* — updates the pin and logs. Rule 4 — *drawing-relevant
        geometry hash differs* — is the hard error that makes a pin worth
        having: a released drawing must not change under you.

        The comparison is between :meth:`relevance_hash` now and
        :attr:`pinned_relevance_hash` as declared. A drawing that
        declared none gets rule 4, via ``relevance.is_relevant``, whose
        docstring is explicit that an unknown state is not a match:
        letting a sheet that never said what it was pinned to fast
        forward would be trusting a comparison nobody made. So every
        drawing shipped before this behaves exactly as it did.

        The pin rewrite goes through the same
        ``_rewrite_hash_in_kendraw`` the file-hash path has used since
        D2, so a fast-forwarded drawing's source is updated the way an
        author would update it, and the next run is clean.
        """
        from kenforma.drawing.relevance import is_relevant

        stale = self.stale_part_refs()
        if not stale:
            return

        if is_relevant(self, self.pinned_relevance_hash):
            names = ', '.join(ref.path.name for ref in stale)
            shown_on = []
            for ref in stale:
                shown_on.extend(_sheet_indexes_showing_part(
                    self, getattr(ref, 'part', None)))
            prefix = _sheet_gate_prefix(
                sorted(set(shown_on)), len(self.sheets))
            raise PartGeometryChangedError(
                prefix
                + f'This drawing cannot be released: the geometry of '
                f'{names} has moved since it was pinned, and the change '
                f'reaches what this sheet shows.\n'
                + '\n'.join(
                    f'  {ref.path.name}\n'
                    f'    pinned: {ref.pinned_geometry_hash}\n'
                    f'    actual: {ref.geometry_hash}'
                    for ref in stale)
                + f'\n  drawing-relevant hash\n'
                  f'    pinned: {self.pinned_relevance_hash}\n'
                  f'    actual: {self.relevance_hash()}\n'
                  f'A released drawing may not change under the people '
                  f'holding it. Re-check the sheet against the part, then '
                  f'release a new revision — or, if the sheet is still '
                  f'right, update pinned_relevance_hash deliberately.')

        # Rule 3: the part moved somewhere this sheet does not look.
        for ref in stale:
            logger.warning(
                'Part changed; not in any view or annotation. '
                'Fast-forwarding the geometry pin for %s.\n'
                '  old: %s\n  new: %s\n'
                '  drawing-relevant hash unchanged: %s',
                ref.path.name, ref.pinned_geometry_hash, ref.geometry_hash,
                self.pinned_relevance_hash,
            )
            if self.source_path is not None and ref.pinned_geometry_hash:
                _rewrite_hash_in_kendraw(
                    Path(self.source_path),
                    old=ref.pinned_geometry_hash,
                    new=ref.geometry_hash)
            ref.pinned_geometry_hash = ref.geometry_hash
            ref.geometry_changed = False

    def export(
        self,
        path: 'str | Path',
        *,
        backend: str = 'svg',
        strict: bool = False,
        compile: bool = False,
    ) -> Path:
        """Render the Drawing to a file.

        Parameters
        ----------
        path
            Output file path. Extension is informational only — the
            ``backend`` argument determines the format.
        backend
            The renderer to use: ``'svg'`` (D2), ``'pdf'`` (D3),
            ``'latex'`` (D5), ``'dxf'`` (D6), ``'dxf2013'`` (R2013), or
            ``'kf1dwg'`` (first-slice KF1DWG, not AutoCAD binary).
            ``backend='dwg'`` raises. Unknown names raise
            ``ValueError`` listing the available set.
        strict
            Raise instead of skipping when an annotation cannot be
            drawn. Off by default, because one unresolvable anchor
            should not cost you the sheet; on for a caller that would
            rather fail than ship a drawing with a dimension missing.
        compile
            ``latex`` only: run ``latexmk`` over the written ``.tex``
            and produce the PDF beside it. Off by default, and a
            separate step rather than part of the render (design doc
            D5-9), so a caller without TeX Live still gets a complete
            ``.tex`` — the release artifact — and a
            ``LaTeXNotAvailable`` naming what to install, rather than a
            traceback from a missing binary. Passing it to any other
            backend is a ``ValueError``: silently ignoring it would
            mean a caller who asked for a PDF and got none had no way
            to find out.

            **The PDF lands at ``<stem>.pdf``, and latexmk overwrites
            whatever is there.** Exporting ``sheet.tex`` with
            ``compile=True`` into a directory that already holds a
            ``sheet.pdf`` from the reportlab backend replaces it
            without a word — two different renderers, one filename.
            Give the two exports different stems, or different
            directories, when you want to keep both.

        Sheets
        ------
        Every sheet is written, in sheet order. A drawing that never
        called ``add_sheet`` writes ``path`` and nothing else — the
        same filename and the same bytes as rendering that one sheet
        directly.

        ``pdf`` and ``latex`` are one file with one page per sheet.
        ``svg``, ``dxf``, ``dxf2013`` and ``kf1dwg`` are one file per sheet, named
        with ``-sh<N>`` before the extension (``bracket.svg`` →
        ``bracket-sh1.svg``, ``bracket-sh2.svg``, ...). ``path`` itself
        is not created when there is more than one of those files, and
        an older one-sheet file of that name already in the directory
        is left where it is. The LaTeX file is one multi-page ``.tex``
        that compiles to one PDF, in sheet order, the same shape as
        the PDF export. A one-sheet LaTeX export keeps today's
        filename and bytes.

        ``release`` runs the gates over every sheet, then calls
        ``export``.

        :attr:`last_export_paths` lists the files written, in sheet
        order. It is replaced on every export. A per-file export that
        raises keeps the sheets that finished. A multi-page PDF or
        LaTeX export records that one path on every sheet.

        Returns
        -------
        Path
            The resolved output file path — the PDF or the LaTeX
            ``.tex``, or sheet 1's file when a backend writes one
            file per sheet. For ``latex``, the ``.tex`` even when
            ``compile`` is set, because that is the file this drawing
            *is*. The PDF sits
            beside it with the same stem.

        Skipped annotations
        -------------------
        Every annotation the backend could not draw lands in
        ``self.last_export_skips`` as a ``SkippedAnnotation``, in
        addition to being logged. The list is replaced on each export,
        so it always describes the most recent one. ``draw_kendraw_file``
        turns it into the export result's warnings; a caller using
        ``export`` directly reads it here.

        Notes
        -----
        Dispatches via ``kenforma.drawing.backend.get_backend(name)``
        to a concrete Backend, which orchestrates:
          1. begin_drawing — SVG/PDF/whatever prologue
          2. render_sheet  — sheet outline
          3. render_view   — every registered view (HLR pipeline runs
                              lazily on first access; cached on view)
          4. render_annotation — every registered annotation
          5. render_title_block — Y14.1 title block in lower-right
          6. finalize — write the buffer to ``path``

        The default-tolerance audit emits a warning listing every
        annotation that fell back to ``Drawing.default_tolerance``.
        Empty in D2 since ``LinearDimension`` doesn't ship until
        Commit 5.
        """
        # ── Stale geometry pins (D6 item 2) ─────────────────────────────────
        # A draft is the thing you look at while deciding, so this warns
        # and renders. `release` is where it stops being a warning.
        for ref in self.stale_part_refs():
            logger.warning(
                "%s's geometry has moved since this drawing pinned it "
                "(pinned %s, actual %s). Exported anyway — a draft shows "
                "you what the part is now. release() refuses unless the "
                "change missed everything this sheet references.",
                ref.path.name, ref.pinned_geometry_hash, ref.geometry_hash,
            )

        # ── Suspended annotations (Andrew, 2026-09-08) ──────────────────────
        # Same asymmetry as the pin above, and for the same reason: a
        # draft is the thing you look at while the feature is switched
        # off, so it renders. `release` refuses.
        for ref, suspension in self.suspended_annotations():
            logger.warning(
                "%s: %s Exported anyway — a draft renders while you work. "
                "release() refuses until it is unsuspended.",
                ref.path.name, suspension.message(),
            )

        # ── Default-tolerance audit ─────────────────────────────────────────
        flagged = self.annotations_using_default_tolerance()
        if flagged:
            logger.warning(
                '%d annotation(s) used Drawing.default_tolerance (%s). '
                'Each will be listed as implicit in the export.',
                len(flagged), self.default_tolerance.render_suffix(0.0, 3),
            )

        # ── Conflicting plus-minus (D7 band-disagreement gate) ──────────
        # Same asymmetry as the pin and the suspension: a draft shows
        # the band the author typed. `release` refuses the two-number
        # document.
        for annotation, declared in self.conflicting_declared_bands():
            explicit = getattr(annotation, 'tolerance', None)
            band = getattr(declared, 'plus_minus', None)
            sheet_text = (
                explicit.render_suffix(0.0)
                if explicit is not None and hasattr(explicit, 'render_suffix')
                else repr(explicit))
            part_text = (
                band.render_suffix(0.0)
                if band is not None and hasattr(band, 'render_suffix')
                else repr(band))
            logger.warning(
                "%s on %s letters %s; the part table holds %s. "
                "Exported anyway — a draft shows the band you typed. "
                "release() refuses until the two agree.",
                getattr(getattr(declared, 'kind', None), 'name', declared),
                '–'.join(getattr(declared, 'face_ids', ()) or ('?',)),
                sheet_text, part_text,
            )

        # ── Unshown MBD leftover (D7 coverage gate) ─────────────────────
        # Same asymmetry: a draft is the inspector's job. release()
        # refuses once this sheet started drawing the part table.
        if self.shown_tolerances() or self.shown_dimensions():
            leftover = self.uncovered_declarations()
            if leftover:
                logger.warning(
                    "%d declared annotation(s) on this sheet's part(s) "
                    "are not drawn here (%s). Exported anyway — a draft "
                    "shows the sheet you have. release() refuses until "
                    "every leftover is drawn or coverage= names another "
                    "drawing that shows it (Y14.5 §1.4(f)). Sheets of "
                    "this drawing count as coverage automatically.",
                    len(leftover),
                    '; '.join(_describe_uncovered(r) for r in leftover),
                )

        # Not a release refusal: a repeated find number under ASME Y14.34 is a standards question for Andrew.
        # Lead 2026-09-25: warning, not refusal, same policy as duplicate balloons
        from kenforma.drawing.commands import (
            duplicate_balloon_groups,
            unballooned_items,
        )
        for group in duplicate_balloon_groups(self):
            logger.warning(
                "Item %s is ballooned %d times on one sheet. Exported "
                "anyway — a draft shows every balloon. release() does "
                "not refuse a repeated find number.",
                group.item, len(group.balloons),
            )
        for row in unballooned_items(self):
            logger.warning(
                "Item %s is on the parts list and no balloon carries it. "
                "Exported anyway — a draft shows the list you have. "
                "release() does not refuse a parts-list row with no balloon.",
                row.item,
            )

        # ── Dispatch to the backend ─────────────────────────────────────────
        # Lazy import keeps Drawing importable in environments without
        # the backend subpackage (shouldn't happen in production but
        # the test infrastructure occasionally builds Drawing without
        # going through the full backend stack).
        from kenforma.drawing.backend import get_backend
        if compile and backend != RELEASE_BACKEND:
            raise ValueError(
                f'compile=True is only meaningful for the '
                f'{RELEASE_BACKEND!r} backend, which writes a .tex that '
                f'latexmk turns into a PDF; got backend={backend!r}, which '
                f'already writes its own final output. Drop compile=True.')

        # ── Parallel HLR pre-projection + visibility cache (Wave 1) ─────────
        # Pre-populate view HLR caches concurrently when >= 2 views exist
        # (never touches _hidden_line.py; cross-drawing cache stays opt-in via
        # precompute_views_parallel(use_cache=True) so in-place view mutations
        # across independent exports stay isolated).
        try:
            self.precompute_views_parallel(use_cache=False)
        except Exception:
            # Preserve exact existing backend/renderer error semantics if a view
            # lacks OCC or is a pure-Python stub.
            pass

        # A failed export must not keep the previous run's file list.
        self.last_export_paths = ()
        if len(self.sheets) > 1:
            return self._export_every_sheet(
                path, backend=backend, strict=strict, compile=compile)

        _warn_title_block_clips(self, backend)
        renderer = get_backend(backend)
        try:
            written = renderer.render(self, path, strict=strict)
        finally:
            # Record the skips even when strict re-raised, so a caller
            # catching the error can still say which annotation lost.
            self.last_export_skips = tuple(getattr(renderer, 'skipped', ()))

        self.last_export_paths = (written,)
        if compile:
            # After the skip bookkeeping, so a compile failure still
            # leaves last_export_skips describing this render.
            from kenforma.drawing.backend.latex import compile_tex
            compile_tex(written)
        return written

    def _export_every_sheet(
        self,
        path: 'str | Path',
        *,
        backend: str,
        strict: bool,
        compile: bool,
    ) -> Path:
        """Write every sheet. One PDF or one LaTeX file, else one file per sheet.

        The one-sheet path stays in :meth:`export` and calls
        ``renderer.render`` directly, so its bytes do not pass through
        here.
        """
        from kenforma.drawing.backend import get_backend

        faces = self.sheets
        for face in faces:
            _warn_title_block_clips(face, backend)
        if backend in ('pdf', RELEASE_BACKEND):
            renderer = get_backend(backend)
            try:
                written = renderer.render_pages(faces, path, strict=strict)
            finally:
                self.last_export_skips = tuple(
                    getattr(renderer, 'skipped', ()))
                for face, sheet_skips in zip(
                        faces, getattr(renderer, 'skipped_by_sheet', ())):
                    if face is not self:
                        face.last_export_skips = tuple(sheet_skips)
            self.last_export_paths = (written,)
            for face in faces:
                if face is not self:
                    face.last_export_paths = (written,)
            if compile:
                from kenforma.drawing.backend.latex import compile_tex
                compile_tex(written)
            return written

        produced: list[Path] = []
        skips: list = []
        try:
            for index, face in enumerate(faces, start=1):
                target = _sheet_export_path(path, index, len(faces))
                renderer = get_backend(backend)
                try:
                    written = renderer.render(face, target, strict=strict)
                finally:
                    face_skips = tuple(getattr(renderer, 'skipped', ()))
                    skips.extend(face_skips)
                    if face is not self:
                        face.last_export_skips = face_skips
                produced.append(written)
                if face is not self:
                    face.last_export_paths = (written,)
        finally:
            self.last_export_skips = tuple(skips)
            self.last_export_paths = tuple(produced)

        if compile:
            from kenforma.drawing.backend.latex import compile_tex
            for written in produced:
                compile_tex(written)
        return produced[0]


#: The only backend a drawing carrying GD&T may be released through
#: (design doc D5-7, §6, and Andrew's §10 answer 2). Lands in D5.7; the
#: refusal is live from D5.5 so no drawing is ever released through a
#: backend that cannot typeset it.
RELEASE_BACKEND: str = 'latex'

#: The backend whose releases are gated on exact geometry rather than on
#: what the sheet carries. Andrew's D6 Q3 — a DXF goes to a machine, and
#: a machine cuts what the file says rather than what it looks like.
#:
#: DWG first slice joins the set: KF1DWG carries the same R12 entity
#: stream, so the same wrong-circle-is-a-wrong-hole argument applies.
#: The original name stays the DXF string so
#: ``tests/test_drawing_dxf_release_gate.py`` keeps pinning D6 Q3.
DRAFT_ONLY_UNTIL_EXACT_BACKEND: str = 'dxf'
DRAFT_ONLY_UNTIL_EXACT_BACKENDS: frozenset = frozenset({
    DRAFT_ONLY_UNTIL_EXACT_BACKEND,
    'dxf2013',
    'kf1dwg',
})

#: How much of a sheet's tightest tolerance band a polygon approximation
#: may spend and still be released. **Andrew's decision, 2026-09-09**,
#: replacing a blanket refusal of any approximated curve.
#:
#: The blanket rule fired across four orders of magnitude and could not
#: tell the two ends apart: ``bracket``'s holes at 0.02293 mm against
#: ±0.025 — 92% of the band, most of the tolerance gone before the
#: machine moves — and ``sae_manifold``'s R1/8 edge break at 0.000955 mm
#: against ±0.400, which is 0.24%. One of those is a defect in a
#: released file and the other is nothing, and a gate that says the same
#: word about both is a gate nobody can act on.
#:
#: 10% is Andrew's number, not a derived one. What it buys is that the
#: rule now scales with what the sheet itself asks for, so a shop
#: drawing at ±0.4 is not held to a jig plate's standard.
RELEASE_SAGITTA_FRACTION: float = 0.10

#: Revision-field text stamped on a drawing whose GD&T was drawn by a
#: backend that cannot typeset it. The point is that a draft must not
#: be mistakable for release output — the alternative considered and
#: rejected in §6 was skipping the frame, which is the silent-loss
#: failure PR #29 removed.
#:
#: It was ``'DRAFT — GD&T NOT RELEASE-TYPESET'`` from D5 until D6 item 5
#: gave the field something to share it with. That is 32 characters and
#: ``'REV '`` makes 36, against a cell that holds **34** — so the
#: marking had run off the sheet on every GD&T draft render since D5, by
#: two characters, which is why nobody caught it. Andrew's call was to
#: shorten it (``docs/revision-block-2026-09-07/README.md``, option 2).
#:
#: ``RELEASE-`` goes because ``TYPESET`` alone already says the thing —
#: a frame that is not typeset is not a released one — and the colon
#: replaces an em-dash so that the combined form does not read
#: ``A — DRAFT — GD&T NOT TYPESET`` with two of them. 23 characters:
#: ``REV AA — DRAFT: GD&T NOT TYPESET`` is 32, leaving two to spare at
#: the longest revision level a sheet is likely to reach.
#: ``tests/test_drawing_title_block.py`` measures it rather than
#: trusting this comment.
DRAFT_GDT_MARKING: str = 'DRAFT: GD&T NOT TYPESET'


class ReleaseRefused(Exception):
    """``Drawing.release`` refused: GD&T through a non-TikZ backend.

    Not a skippable annotation error — this is the release gate saying
    no to the whole document, which is what separates a controlled
    drawing from a preview.
    """


def _as_coverage(coverage) -> tuple:
    """Normalise ``release(..., coverage=)`` to a tuple of sheets."""
    if coverage is None:
        return ()
    if isinstance(coverage, (Drawing, DrawingSheet)):
        return (coverage,)
    return tuple(sheet for sheet in coverage if sheet is not None)


def _is_same_drawing_sheet(drawing: 'Drawing', candidate) -> bool:
    """True when ``candidate`` is a sheet of ``drawing``.

    Another drawing, including one that loads the same part, is not.
    """
    if candidate is None or drawing is None:
        return False
    if candidate is drawing:
        return True
    sheets = getattr(drawing, 'sheets', ()) or ()
    if any(candidate is face for face in sheets):
        return True
    return getattr(candidate, 'owner', None) is drawing


def _sheet_gate_prefix(indexes, count: int) -> str:
    """``'sheet 2 of 3: '`` for a release-gate error, or ``''``.

    Empty ``indexes`` means the gate could not attribute the failure
    to a sheet. Callers that know the sheet pass one index.
    """
    if not indexes:
        return ''
    labels = ', '.join(f'sheet {index} of {count}' for index in indexes)
    return f'{labels}: '


def _face_shows_part(face, part) -> bool:
    """True when a view on ``face`` draws ``part``."""
    if part is None:
        return False
    for view in getattr(face, 'views', ()) or ():
        if getattr(view, 'part', None) is part:
            return True
        assembly = getattr(view, 'assembly', None)
        for inst in getattr(assembly, 'instances', ()) or ():
            if getattr(inst, 'part', None) is part:
                return True
    return False


def _annotation_face_ids(face) -> set:
    """Face identifiers the annotations on ``face`` anchor on."""
    from kenforma.drawing.relevance import referenced_geometry

    class _Annotations:
        annotations = getattr(face, 'annotations', ()) or ()
        views = ()
        part_refs = ()

    return {
        identifier
        for _instance, identifier in referenced_geometry(_Annotations()).faces
    }


def _sheet_indexes_showing_part(drawing: 'Drawing', part) -> list:
    """1-based indexes of sheets that draw ``part``.

    A view of the part counts, and so does an annotation that anchors
    on one of its faces. ``part_refs`` do not: they are drawing-wide,
    so they do not say which sheet shows the pin.
    """
    if part is None:
        return []
    part_faces: set = set()
    registry = getattr(part, '_face_registry', None)
    if registry is not None and hasattr(registry, 'all_faces'):
        part_faces = {
            getattr(named, 'identifier', None)
            for named in registry.all_faces()
        }
        part_faces.discard(None)
    found = []
    for index, face in enumerate(drawing.sheets, start=1):
        if _face_shows_part(face, part):
            found.append(index)
            continue
        if part_faces and _annotation_face_ids(face) & part_faces:
            found.append(index)
    return found


def _tolerance_shown_on(drawing, tolerance) -> bool:
    """True when ``drawing`` has a frame that is a view of ``tolerance``."""
    from kenforma.drawing.annotation.gdt import frame_is_view_of

    if drawing is None:
        return False
    return any(
        frame_is_view_of(frame, tolerance)
        for frame in drawing.sheet_declared_frames()
    )


def _dimension_shown_on(drawing, dimension) -> bool:
    """True when ``drawing`` has an annotation that is a view of ``dimension``."""
    from kenforma.geometry.dimension import dimension_is_view_of

    if drawing is None:
        return False
    return any(
        dimension_is_view_of(annotation, dimension)
        for annotation in drawing.sheet_declared_dimensions()
    )


def _warn_title_block_clips(drawing, backend: str | None) -> None:
    """Export warning for each title-block field clipped at its floor.

    One warning per field, for the backend about to draw the sheet.
    This does not refuse ``release()``.
    """
    from kenforma.drawing.layout.title_block import slots_for_drawing

    slots = slots_for_drawing(drawing, backend_name=backend)
    for clipped_field, shown in dict(slots.get('was_clipped') or {}).items():
        logger.warning(
            'title block %s was clipped to %r', clipped_field, shown,
        )


def _describe_uncovered(record) -> str:
    """One leftover line for a warning or ``ReleaseRefused``."""
    face_id = getattr(record, 'face_id', None)
    if face_id:
        name = getattr(getattr(record, 'characteristic', None), 'name', record)
        zone = getattr(record, 'zone', None)
        zone_text = zone.as_text() if zone is not None else '?'
        return f'{name} {zone_text} on {face_id}'
    faces = '–'.join(getattr(record, 'face_ids', ()) or ('?',))
    kind = getattr(getattr(record, 'kind', None), 'name', record)
    nominal = getattr(record, 'nominal', None)
    value = '?' if nominal is None else f'{nominal:g}'
    return f'{kind} {value} on {faces}'


# ── Loader exceptions ─────────────────────────────────────────────────────────

class PartLoadError(Exception):
    """Raised by ``Drawing.load_part`` when the .kenforma source can't
    be executed, or when it executes but doesn't define a `part`
    variable. Wraps the underlying exception in ``__cause__``.

    ``available`` is the part's configuration names when the pin is
    unknown; empty on every other load failure.
    """

    available = ()


class PartHashMismatchError(Exception):
    """Raised by ``Drawing.load_part`` when ``file_hash`` doesn't match
    the live file's hash and ``update_pins=False``. The default
    behavior is to warn and rewrite the pin; this exception fires
    only in strict mode."""


class PartGeometryChangedError(PartHashMismatchError):
    """Raised when a pinned ``geometry_hash`` no longer matches.

    A subclass, so anything already catching ``PartHashMismatchError``
    catches this too. Unlike its parent it fires in *every* mode: a
    file_hash mismatch can be a reformat and rewriting that pin is
    reasonable, but a geometry_hash mismatch means the geometry itself
    moved, and a drawing whose dimensions may no longer describe its
    part is not something to auto-correct.
    """


# ── Helpers ───────────────────────────────────────────────────────────────────

def _rewrite_hash_in_kendraw(kendraw_path: Path, *, old: str, new: str) -> None:
    """Rewrite the .kendraw source in place, swapping ``old`` for ``new``.

    Implementation note: literal-string replace, first occurrence only.
    A 64-char hex SHA-256 is universe-unique in practice — collisions
    inside a small .kendraw file are not a real risk.

    Silently no-ops in any of these cases:
      - ``kendraw_path`` doesn't exist (e.g. ``load_part`` was called
        from a Jupyter notebook with a synthetic ``__file__``, or from
        a test that passed a fake path)
      - ``kendraw_path`` exists but can't be read
      - ``old`` doesn't appear in the source (user typed the hash wrong
        on first save and hasn't yet seen the autorewrite)

    The fresh hash gets written into the in-memory ``PartRef`` regardless;
    only the source file lags, and the next run will see the corrected
    hash as 'old' and succeed.

    Earlier drafts of this function added a trailing ``# auto-updated YYYY-MM-DD``
    comment so users would see where the rewrite happened. That silently
    swallowed the trailing comma on the rewritten line (the line comment
    runs to end-of-line, including the comma). Diffs in git are a better
    record of the change than a comment that has to fit inside Python syntax.
    So: no comment, just the hash swap.
    """
    if not kendraw_path.is_file():
        logger.warning(
            'Could not rewrite hash in %s: file does not exist. '
            'PartRef has the live hash; source file unchanged.',
            kendraw_path,
        )
        return
    try:
        src = kendraw_path.read_text(encoding='utf-8')
    except OSError as e:
        logger.warning(
            'Could not read %s for hash rewrite (%s). '
            'PartRef has the live hash; source file unchanged.',
            kendraw_path, e,
        )
        return
    if old not in src:
        logger.warning(
            'Could not locate stale hash %s in %s — pin not rewritten. '
            'Next save of the .kendraw will need a manual hash update.',
            old, kendraw_path,
        )
        return
    new_src = src.replace(old, new, 1)
    kendraw_path.write_text(new_src, encoding='utf-8')


def _install_auxiliary_view_api() -> None:
    """Install #2661's sheet API when this module finishes loading.

    ``AuxiliaryView`` stays lazy on the view package so importing
    orthographic does not load assembly, section, and detail.
    Importing ``Drawing`` is what a public script does, and that is
    when the sheet method has to exist.
    """
    from kenforma.drawing.view import auxiliary as aux

    aux._install_sheet_api()


# ── Parallel multi-view HLR & visibility cache wiring (Wave 1) ────────────────

_DRAWING_HLR_CACHE = None


def _get_drawing_hlr_cache():
    global _DRAWING_HLR_CACHE
    if _DRAWING_HLR_CACHE is None:
        from kenforma.drawing.hlr_visibility_cache import HlrVisibilityCache
        _DRAWING_HLR_CACHE = HlrVisibilityCache(max_entries=4096)
    return _DRAWING_HLR_CACHE


def _view_cache_descriptor(view) -> tuple[tuple[float, float, float], tuple[float, float, float], bool, str, str]:
    """Return ``(direction, up_hint, include_hidden, body_id, content_hash)`` for a view."""
    from kenforma.drawing.hlr_visibility_cache import hash_body_descriptor

    look_dir = (
        getattr(view, 'look_direction', None)
        or getattr(view, '_look_direction', None)
        or getattr(view, 'direction', None)
    )
    if not (isinstance(look_dir, (tuple, list)) and len(look_dir) == 3):
        proj = str(getattr(view, 'projection', 'front')).lower()
        proj_dirs = {
            'front': (0.0, -1.0, 0.0),
            'back': (0.0, 1.0, 0.0),
            'top': (0.0, 0.0, 1.0),
            'bottom': (0.0, 0.0, -1.0),
            'right': (1.0, 0.0, 0.0),
            'left': (-1.0, 0.0, 0.0),
            'iso': (1.0, -1.0, 1.0),
            'isometric': (1.0, -1.0, 1.0),
        }
        look_dir = proj_dirs.get(proj, (0.0, 0.0, 1.0))
    up_hint = getattr(view, 'up_direction', (0.0, 0.0, 1.0))
    if not (isinstance(up_hint, (tuple, list)) and len(up_hint) == 3):
        up_hint = (0.0, 0.0, 1.0)
    direction = (float(look_dir[0]), float(look_dir[1]), float(look_dir[2]))
    up = (float(up_hint[0]), float(up_hint[1]), float(up_hint[2]))
    include_hidden = bool(getattr(view, 'show_hidden', True))

    part = getattr(view, 'part', None) or getattr(view, 'assembly', None)
    body_id = str(getattr(part, 'name', None) or getattr(view, 'name', type(view).__name__))
    geo_hash = getattr(part, 'geometry_hash', None)
    if callable(geo_hash):
        try:
            geo_hash = geo_hash()
        except Exception:
            geo_hash = None
    descriptor = {
        'view_cls': type(view).__name__,
        'view_name': str(getattr(view, 'name', '')),
        'projection': str(getattr(view, 'projection', '')),
        'scale': str(getattr(view, 'scale', '')),
        'geometry_hash': str(geo_hash or id(part)),
        'n_breaks': len(getattr(view, '_breaks', ()) or ()),
        'section': repr(getattr(view, 'section_plane', None) or getattr(view, 'cut_line', None)),
    }
    chash = hash_body_descriptor(body_id, descriptor)
    return direction, up, include_hidden, body_id, chash


def _drawing_hlr_cache_stats() -> dict[str, int]:
    """Return hit/miss/entry counts for the drawing HLR visibility cache."""
    cache = _get_drawing_hlr_cache()
    return {
        'hits': int(cache.total_hits),
        'misses': int(cache.total_misses),
        'entries': int(cache.size),
    }


def _drawing_clear_hlr_cache() -> None:
    """Clear the shared drawing HLR visibility cache."""
    cache = _get_drawing_hlr_cache()
    cache.clear()
    cache.total_hits = 0
    cache.total_misses = 0


def _drawing_precompute_views_parallel(
    self: 'Drawing',
    *,
    max_workers: Optional[int] = None,
    use_cache: bool = True,
    cancel_event=None,
) -> dict[str, int | bool]:
    """Pre-project all views across sheets using HlrVisibilityCache + parallel_hlr."""
    import threading
    from kenforma.drawing.hlr_visibility_cache import (
        BodyHlrSpec,
        canonical_view_key,
    )
    from kenforma.drawing.parallel_hlr import (
        DraftViewResult,
        ProjectionViewSpec,
        project_views_parallel,
    )

    views = []
    for sheet in getattr(self, 'sheets', (self,)):
        for v in getattr(sheet, 'views', ()):
            if callable(getattr(v, 'hidden_line_data', None)):
                views.append(v)

    if not views:
        stats: dict[str, int | bool] = {
            'views_total': 0,
            'cache_hits': 0,
            'cache_misses': 0,
            'used_parallel': False,
            'worker_count': 0,
        }
        self._last_hlr_batch_stats = stats
        return stats

    cache = _get_drawing_hlr_cache()
    cache_lock = threading.Lock()
    pending: list[tuple[int, object, tuple[float, float, float], tuple[float, float, float], bool, str, str]] = []
    cache_hits = 0
    cache_misses = 0

    for idx, view in enumerate(views):
        direction, up, inc_hid, body_id, chash = _view_cache_descriptor(view)
        if getattr(view, '_source_hlr', None) is not None:
            cache_hits += 1
            continue
        if use_cache:
            vkey = canonical_view_key(direction, up, include_hidden=inc_hid)
            with cache_lock:
                entry = cache._store.get((vkey, body_id, chash))
            if entry is not None and entry.edges:
                cached_hld = entry.edges[0]
                if cached_hld is not None:
                    with cache_lock:
                        cache.total_hits += 1
                    view._source_hlr = cached_hld
                    view._hidden_line_data = cached_hld
                    cache_hits += 1
                    continue
        cache_misses += 1
        pending.append((idx, view, direction, up, inc_hid, body_id, chash))

    def _run_one(item) -> None:
        _idx, v, direction, up, inc_hid, bid, ch = item
        if use_cache:
            hld = v.hidden_line_data()
            if hld is not None:
                with cache_lock:
                    cache.project_assembly_view(
                        [BodyHlrSpec(body_id=bid, content_hash=ch)],
                        direction,
                        lambda _b, _d, _h=hld: (_h,),
                        up_hint=up,
                        include_hidden=inc_hid,
                    )
        else:
            v.hidden_line_data()

    used_parallel = False
    worker_count = 1
    if len(pending) >= 2:
        used_parallel = True
        item_map = {f'v_{it[0]}': it for it in pending}
        specs = [ProjectionViewSpec(name=f'v_{it[0]}', direction=it[2], up_hint=it[3]) for it in pending]

        def _proj(spec: ProjectionViewSpec) -> DraftViewResult:
            _run_one(item_map[spec.name])
            return DraftViewResult(
                view_name=spec.name,
                edges=(),
                silhouette_count=0,
                crease_count=0,
                boundary_count=0,
                bbox_2d=(0.0, 0.0, 0.0, 0.0),
            )

        batch = project_views_parallel(
            specs,
            _proj,
            max_workers=max_workers,
            cancel_event=cancel_event,
        )
        worker_count = batch.worker_count
    elif len(pending) == 1:
        _run_one(pending[0])

    stats = {
        'views_total': len(views),
        'cache_hits': cache_hits,
        'cache_misses': cache_misses,
        'used_parallel': used_parallel,
        'worker_count': worker_count if pending else 0,
    }
    self._last_hlr_batch_stats = stats
    return stats


Drawing.hlr_cache_stats = staticmethod(_drawing_hlr_cache_stats)
Drawing.clear_hlr_cache = staticmethod(_drawing_clear_hlr_cache)
Drawing.precompute_views_parallel = _drawing_precompute_views_parallel

_install_auxiliary_view_api()
