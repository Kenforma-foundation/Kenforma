"""
drawings/sae_manifold_set.py
============================
The SAE manifold as one drawing with two sheets.

``.kendraw`` cannot declare sheets (backlog 11c). A ``.kendraw`` is one
Python script that builds one ``Drawing``; the runner looks up that one
object (``d`` or ``__drawing__``) and there is no sheet-list syntax.
``Drawing.add_sheet`` is the container, not a file format. This file
does not invent one, and it lives next to the sources it reads rather
than inside the ``kenforma`` package: ``drawings/`` is not package data.

What it does instead is load the two shipped sources and attach the
second as a continuation:

* ``sae_manifold.kendraw`` — VAS-0005-01, the unsectioned block
  (38.100 on the right view). Becomes sheet 1.
* ``sae_manifold_section.kendraw`` — VAS-0005-02, the sectioned port
  depths (2.540 and 17.475). Becomes sheet 2.

Views and annotations are the objects those files built. They are
moved onto the combined drawing; their construction is not copied.
The two source files stay one-sheet drawings under their own numbers.

Both sources load ``examples/sae_manifold.kenforma``. The set keeps
the envelope's part reference and does not register the second load.

Section letters are unique inside one drawing number. Sheet 1 keeps
the envelope's SECTION A-A. Sheet 2's section, which the standalone
VAS-0005-02 captions A, is set to B after the views move, so the
combined drawing prints SECTION B-B. The copied title and notes
follow that letter. The ``.kendraw`` is not edited. Lead ruled this
(reversible, in Andrew's Y14.3 batch).

The set's drawing number is :data:`DRAWING_NUMBER` (``VAS-0005``).
``DrawingMetadata.drawing_number`` is a plain string, so the composed
drawing can carry it without editing either source. Sheet identity is
``SHEET 1 OF 2`` / ``SHEET 2 OF 2``, filled by the title block from
the sheet count — not written into the number.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from kenforma.drawing.document import Drawing
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.view.section import SectionView


_DRAWINGS = Path(__file__).resolve().parent

#: VAS-0005-01. Unsectioned envelope. Not modified by this module.
ENVELOPE_KENDRAW = _DRAWINGS / 'sae_manifold.kendraw'
#: VAS-0005-02. Sectioned port depths. Not modified by this module.
SECTION_KENDRAW = _DRAWINGS / 'sae_manifold_section.kendraw'

#: One drawing number for the two-sheet set. The sources keep
#: ``VAS-0005-01`` and ``VAS-0005-02``. Lead ruled: keep VAS-0005.
DRAWING_NUMBER = 'VAS-0005'


def sae_manifold_two_sheet() -> Drawing:
    """The manifold as one ``Drawing`` with two sheets.

    Sheet 1 is the envelope source. Sheet 2 is the section source,
    appended with :meth:`Drawing.add_sheet`. Both title blocks share
    :data:`DRAWING_NUMBER`. Each sheet keeps its source's title and
    notes, except sheet 2's section designation, which follows the
    view's letter. ``SHEET n OF m`` is not overridden.

    One part reference. Both sources load the same ``.kenforma``;
    the section load is not registered again.

    Sheet 2's section view is relabelled ``B`` after the move.
    VAS-0005-02, loaded on its own, still captions A.
    """
    envelope = _load_kendraw(ENVELOPE_KENDRAW)
    section = _load_kendraw(SECTION_KENDRAW)

    envelope.metadata.drawing_number = DRAWING_NUMBER
    continuation = envelope.add_sheet(sheet=_sheet_carrying(section))
    _move(section.views, continuation.view)
    _move(section.annotations, continuation.annotate)
    _letter_sheet_two_b(continuation)
    return envelope


def _load_kendraw(path: Path) -> Drawing:
    """Execute one ``.kendraw`` and return the ``Drawing`` it built.

    Same execution the runner uses (``runpy``, project config searched
    from the file) without exporting. The sources do not call
    ``export`` themselves.
    """
    import runpy

    from kenforma.config import searching_from
    from kenforma.drawing._runner import _locate_drawing

    path = Path(path).resolve()
    with searching_from(path):
        namespace = runpy.run_path(str(path), run_name='__main__')
    drawing = _locate_drawing(namespace)
    if not isinstance(drawing, Drawing):
        raise RuntimeError(
            f'{path.name}: no Drawing. A .kendraw must define '
            f'top-level `d` or `__drawing__`.'
        )
    if drawing.source_path is None:
        drawing.source_path = path
    return drawing


def _sheet_carrying(source: Drawing) -> Sheet:
    """``source``'s canvas, with its title and notes as slot overrides.

    Metadata is drawing-wide, so a continuation would otherwise print
    sheet 1's title and notes. The overrides keep what that source
    carries. ``drawing_number`` and ``sheet`` are left unset: the set's
    number and ``SHEET n OF m`` come from the owning drawing.
    """
    overrides = dict(source.sheet.title_block_slot_overrides)
    if source.metadata.title:
        overrides['title'] = source.metadata.title
    if source.metadata.notes:
        overrides['notes'] = source.metadata.notes
    return replace(source.sheet, title_block_slot_overrides=overrides)


def _letter_sheet_two_b(sheet) -> None:
    """Name sheet 2's section B, and the title and notes that print it.

    The view arrives with ``label='A'`` from ``sae_manifold_section.kendraw``.
    That file stays A: it is its own drawing number. On this set the
    letter would collide with sheet 1, so the view is set to ``B``
    after it has been moved. The continuation's title and notes are
    copies of that source and still say A-A; they are what the sheet
    prints, so they follow the view. The source file is not rewritten.
    """
    for view in sheet.views:
        if isinstance(view, SectionView):
            view.label = 'B'
    overrides = dict(sheet.sheet.title_block_slot_overrides)
    for key in ('title', 'notes'):
        text = overrides.get(key)
        if isinstance(text, str):
            overrides[key] = (
                text.replace('SECTION A-A', 'SECTION B-B')
                    .replace('Section A-A', 'Section B-B')
            )
    sheet.sheet = replace(sheet.sheet, title_block_slot_overrides=overrides)


def _move(items: list, attach) -> None:
    """Append each item through ``attach`` and drop it from ``items``.

    ``attach`` is ``Drawing.view`` / ``DrawingSheet.annotate`` (or the
    matching method on the other face). The objects are not copied, so
    an annotation still points at the view it was built against.
    """
    taken = list(items)
    items.clear()
    for item in taken:
        attach(item)
