#!/usr/bin/env python
"""
spikes/drawings/ap242_pmi_spike.py
===================================
How much of ASME Y14.41 semantic PMI can kenforma actually write today?

Written for `docs/phase-d7-outline.md`, which rests on this script's two
findings. Throwaway in the sense the architecture doc means — it ships no
production code — but committed so the outline's claims can be re-run
rather than believed. Run it with the conda interpreter that has
pythonocc-core; there is no assertion and no test marker, it prints what
it found.

    ~/mf/envs/occ/bin/python spikes/drawings/ap242_pmi_spike.py

What it establishes
-------------------
1. **The vocabulary is already there.** All fourteen of kenforma's Y14.5
   ``Characteristic`` members have a one-to-one counterpart in OCC's
   ``XCAFDimTolObjects_GeomToleranceType``, as do the three material
   modifiers. D5.2's entity model needs no translation layer.

2. **Half the writer is reachable from Python and half is not.** A
   semantic *dimension* goes into an AP242 file end to end. A *geometric
   tolerance* cannot, because ``XCAFDoc_GeomTolerance`` — the attribute
   class that carries a ``GeomToleranceObject`` onto a label — is not
   wrapped in pythonocc-core 7.9.3. Feature control frames are the point
   of Y14.41 PMI, so this one missing wrapper is what sizes the phase.

Two toolchain traps, both of which cost time here
-------------------------------------------------
- ``TDocStd_Document`` takes a **str**, not a
  ``TCollection_ExtendedString``. Passing the latter aborts the process
  with ``Standard_NullObject`` rather than raising — and the class's own
  docstring warns that a document built outside an application must be
  handle-managed or "releasing it will produce a crash".

- ``Interface_Static.SetCVal('write.step.schema', …)`` is a **no-op until
  a STEP writer has been constructed**, because constructing one is what
  registers the statics. It returns ``False`` and the file comes out
  AP214 anyway. Set the schema *after* the writer. kenforma's own
  exporter has this right (``export/step.py``: writer at 1503, statics at
  1514); the first draft of this spike did not, and the resulting AP214
  file briefly looked like a defect in the exporter.
"""

from __future__ import annotations

import tempfile
from pathlib import Path


def vocabulary() -> None:
    """Finding 1: does OCC carry Y14.5's characteristics?"""
    import OCC.Core.XCAFDimTolObjects as X

    from kenforma.drawing.annotation.gdt import Characteristic, Modifier

    prefix = 'XCAFDimTolObjects_GeomToleranceType_'
    occ = {n[len(prefix):] for n in dir(X) if n.startswith(prefix)} - {'None'}

    # kenforma's spelling → OCC's, by hand: the names differ in style, so
    # a string match would under-report. Written out so a reader can
    # check the pairing rather than trust it.
    pairs = {
        'STRAIGHTNESS':     'Straightness',
        'FLATNESS':         'Flatness',
        'CIRCULARITY':      'CircularityOrRoundness',
        'CYLINDRICITY':     'Cylindricity',
        'PROFILE_LINE':     'ProfileOfLine',
        'PROFILE_SURFACE':  'ProfileOfSurface',
        'ANGULARITY':       'Angularity',
        'PERPENDICULARITY': 'Perpendicularity',
        'PARALLELISM':      'Parallelism',
        'POSITION':         'Position',
        'CONCENTRICITY':    'Concentricity',
        'SYMMETRY':         'Symmetry',
        'CIRCULAR_RUNOUT':  'CircularRunout',
        'TOTAL_RUNOUT':     'TotalRunout',
    }

    print(f'kenforma characteristics : {len(list(Characteristic))}')
    print(f'OCC GeomToleranceType    : {len(occ)}')
    missing = [k for k, v in pairs.items() if v not in occ]
    unpaired = sorted(occ - set(pairs.values()))
    uncovered = [c.name for c in Characteristic if c.name not in pairs]
    print(f'kenforma members with no OCC counterpart : {missing or "none"}')
    print(f'kenforma members not in the table        : {uncovered or "none"}')
    print(f'OCC members Y14.5 does not use           : {unpaired}')

    mats = {n.rsplit('_', 1)[1]
            for n in dir(X)
            if n.startswith('XCAFDimTolObjects_GeomToleranceMatReqModif_')}
    print(f'material modifiers: kenforma {[m.name for m in Modifier]} '
          f'→ OCC {sorted(mats)}')


def _xcaf_document():
    """An XCAF document, its shape tool and its dim/tol tool.

    ``TDocStd_Document('MDTV-XCAF')`` — a plain str. See the module
    docstring for what the other spelling does.
    """
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.XCAFApp import XCAFApp_Application
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document('MDTV-XCAF')
    app.NewDocument('MDTV-XCAF', doc)
    return (doc,
            XCAFDoc_DocumentTool.ShapeTool(doc.Main()),
            XCAFDoc_DocumentTool.DimTolTool(doc.Main()))


def _box_with_a_face():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    box = BRepPrimAPI_MakeBox(10.0, 20.0, 5.0).Shape()
    return box, TopExp_Explorer(box, TopAbs_FACE).Current()


def _write_ap242(doc, out: Path) -> str:
    from OCC.Core.Interface import Interface_Static
    from OCC.Core.STEPCAFControl import STEPCAFControl_Writer

    writer = STEPCAFControl_Writer()      # this is what registers the statics
    accepted = Interface_Static.SetCVal('write.step.schema', 'AP242DIS')
    if not accepted:
        raise RuntimeError('write.step.schema was refused — the STEP '
                           'controller was not initialised. Construct the '
                           'writer first.')
    writer.SetDimTolMode(True)
    writer.Transfer(doc)
    writer.Write(str(out))
    return out.read_text(errors='replace')


def semantic_dimension(tmp: Path) -> None:
    """Finding 2a: a dimension goes into AP242 end to end."""
    from OCC.Core.XCAFDimTolObjects import (
        XCAFDimTolObjects_DimensionObject,
        XCAFDimTolObjects_DimensionType_Size_Diameter,
    )
    from OCC.Core.XCAFDoc import XCAFDoc_Dimension

    doc, shapes, dimtol = _xcaf_document()
    box, face = _box_with_a_face()
    box_label = shapes.AddShape(box, False)
    face_label = shapes.AddSubShape(box_label, face)

    label = dimtol.AddDimension()
    obj = XCAFDimTolObjects_DimensionObject()
    obj.SetType(XCAFDimTolObjects_DimensionType_Size_Diameter)
    obj.SetValue(9.525)
    XCAFDoc_Dimension.Set(label).SetObject(obj)
    dimtol.SetDimension(face_label, label)

    text = _write_ap242(doc, tmp / 'dimension.step')
    for token in ('AP242', 'DIMENSIONAL_SIZE',
                  'SHAPE_DIMENSION_REPRESENTATION', 'LENGTH_MEASURE(9.525'):
        print(f'  {token:32s} {token in text}')


def semantic_tolerance(tmp: Path) -> None:
    """Finding 2b: a geometric tolerance cannot be attached at all."""
    from OCC.Core.Exception import ClassNotWrappedError
    from OCC.Core.XCAFDoc import XCAFDoc_Datum, XCAFDoc_GeomTolerance

    for name, cls in (('XCAFDoc_Datum', XCAFDoc_Datum),
                      ('XCAFDoc_GeomTolerance', XCAFDoc_GeomTolerance)):
        try:
            cls()
            print(f'  {name:24s} wrapped')
        except ClassNotWrappedError:
            print(f'  {name:24s} **NOT WRAPPED** — no path from a '
                  f'GeomToleranceObject to a label')

    # And what a label with no object attached actually writes: nothing.
    doc, shapes, dimtol = _xcaf_document()
    box, face = _box_with_a_face()
    box_label = shapes.AddShape(box, False)
    face_label = shapes.AddSubShape(box_label, face)
    label = dimtol.AddGeomTolerance()
    dimtol.SetGeomTolerance(face_label, label)
    print(f'  IsGeomTolerance on the label      {dimtol.IsGeomTolerance(label)}')

    text = _write_ap242(doc, tmp / 'tolerance.step')
    for token in ('AP242', 'GEOMETRIC_TOLERANCE', 'POSITION_TOLERANCE'):
        print(f'  {token:32s} {token in text}')


def main() -> None:
    print('── 1. Does OCC carry Y14.5\'s vocabulary? ' + '─' * 30)
    vocabulary()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        print('\n── 2a. A semantic dimension into AP242 ' + '─' * 31)
        semantic_dimension(tmp)
        print('\n── 2b. A semantic geometric tolerance ' + '─' * 32)
        semantic_tolerance(tmp)
    print('\nSee docs/phase-d7-outline.md §2 for what this means for the phase.')


if __name__ == '__main__':
    main()
