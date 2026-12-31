"""
kenforma.geometry.step_pmi_consume
==================================
D7 / STEP consume on imported faces.

``export_step(..., pmi=True)`` writes dimensions, geometric
tolerances, and (when wrapped) presentation onto the CAF
document. S1 import used to drop that table — the CAF reader
tests in ``test_step_dimensions`` inspect what we wrote; they
do not reconstruct ``DeclaredDimension``.

This slice reads the same DimTol labels back and hangs them on
the S1 names (``Housing.plane_N``, never the native
``Boss1.top``). A fillet / chamfer / cut of a named imported
face keeps those names by surface identity, so the consumed
records survive the native-op path.

``#747`` reconstructed the nominal and face ids and dropped the
plus-minus band the writer already sets (``SetUpperTolValue`` /
``SetLowerTolValue``). This polish reads that band back onto
``DeclaredDimension.plus_minus``. A 0/0 pair is treated as
unset — consume does not invent ``±0``.

``#747`` also reconstructed a geometric tolerance as
characteristic + value and dropped the rest of the D5 semantic
three the writer already sets (``SetTypeOfValue`` /
``SetMaterialRequirementModifier`` / ``AddDatumName``). This
polish reads those extras back onto ``ToleranceZone`` and
``Tolerance.datums`` when the getters exist. A missing wrap
skips the extra, not the characteristic. ``XCAFDoc_GeomTolerance``
is **Get-only** on consume — ``Set`` would create an attribute
and is a writer.

``#772`` reconstructed those letters *on the FCF*. The writer
also plants a standalone ``XCAFDoc_Datum`` (``AddDatum`` /
``SetName`` / ``SetDatum``) so ``Part.datums`` survives the
hop. This polish reads that table back onto imported S1
names. ``XCAFDoc_Datum`` is **Get-only** on consume — ``Set``
is a writer. A missing wrap, or a letter Y14.5 refuses,
skips that datum rather than the import.

Missing OCC / CAF / PMI wrappers return 0. ``ClassNotWrappedError``
and ``ImportError`` never leak, and they never refuse
``import_step``. When the wrappers exist and CAF still holds
``GetGeomTolerances`` / ``GetDatums`` labels, consume must
attach at least one S1 name of that kind. Decision 9, DualBrep,
and CADFS are untouched. Not full D7.
"""

from __future__ import annotations

import math
from typing import Optional

from kenforma.geometry.datum import (
    DatumLetterInUseError,
    FaceAlreadyDatumError,
    declare_datum,
)
from kenforma.geometry.dimension import (
    DimensionAlreadyDeclaredError,
    DimensionKind,
    PlusMinus,
    declare_dimension,
)
from kenforma.geometry.step_import import (
    StepImportError,
    iter_faces,
    named_import_face_pairs,
    occ_available,
    read_step_for_node,
    same_occ_face,
    same_surface_identity,
)


#: Writer ``_OCC_DIMENSION_TYPE`` values → the kind we reconstruct.
#: ``DIAMETER`` / ``DIAMETRAL`` / ``HOLE`` all write ``Size_Diameter``;
#: consume picks ``DIAMETER`` (one-face size). ``ORDINATE`` /
#: ``BASELINE`` / ``CHAIN`` / ``ORIGIN`` write
#: ``Location_LinearDistance``; consume picks
#: ``LINEAR`` (two-face location). A
#: ``reference=True`` flag is 3D furniture
#: (Y14.5 §1.7.6), not a CAF type. A
#: ``limit=True`` flag is 3D furniture
#: (Y14.5 §1.7.5), not a CAF type. A
#: ``not_to_scale=True`` flag is 3D furniture
#: (Y14.5 §1.7.12), not a CAF type. A
#: ``maximum=True`` / ``minimum=True`` flag is
#: 3D furniture (Y14.5 §5.5), not a CAF type.
#: A ``places=N`` flag is 3D furniture
#: (Y14.5 §1.8.13), not a CAF type.
#: A ``statistical=True`` flag is 3D
#: furniture (Y14.5 §2.17), not a CAF type.
#: An ``arc_length=True`` flag is 3D
#: furniture (Y14.5 §1.8.11), not a CAF type.
#: A ``spherical=True`` flag is 3D
#: furniture (Y14.5 §1.8.1 / §1.8.2.5),
#: not a CAF type.
#: A ``controlled_radius=True`` flag
#: is 3D furniture (Y14.5 §1.8.2.1),
#: not a CAF type.
#: A ``square=True`` flag is 3D
#: furniture (Y14.5 §6.3.16),
#: not a CAF type.
#: A ``depth=True`` flag is 3D
#: furniture (Y14.5 §1.8.7),
#: not a CAF type.
#: A ``counterbore=True`` flag
#: is 3D furniture (Y14.5
#: §6.3.12), not a CAF type.
#: A ``countersink=True`` flag
#: is 3D furniture (Y14.5
#: §6.3.13), not a CAF type.
#: A ``spotface=True`` flag
#: is 3D furniture (Y14.5
#: hole-callout SF), not a
#: CAF type.
#: A ``taper=True`` flag
#: is 3D furniture (Y14.5
#: §2.13), not a CAF type.
#: A ``slope=True`` flag
#: is 3D furniture (Y14.5
#: §2.14), not a CAF type.
#: A ``chamfer=True`` flag
#: is 3D furniture (Y14.5
#: §4.5.16.1), not a CAF type.
#: A ``thru=True`` flag
#: is 3D furniture (Y14.5
#: hole-callout THRU), not a
#: CAF type.
#: A ``typical=True`` flag
#: is 3D furniture (Y14.5
#: §1.8.13 TYP), not a
#: CAF type.
#: An ``equally_spaced=True``
#: flag is 3D furniture
#: (Y14.5 §1.8.13 EQ SP),
#: not a CAF type.
#: A ``continuous_feature=True``
#: flag is 3D furniture
#: (Y14.5 §2.7.5 CF),
#: not a CAF type.
#: A ``between=True``
#: flag is 3D furniture
#: (Y14.5 §3.3.19 BETWEEN),
#: not a CAF type.
#: An ``all_around=True``
#: flag is 3D furniture
#: (Y14.5 §3.3.17 ALL AROUND),
#: not a CAF type.
#: An ``all_over=True``
#: flag is 3D furniture
#: (Y14.5 §3.3.18 ALL OVER),
#: not a CAF type.
#: An ``envelope=True``
#: flag is 3D furniture
#: (Y14.5 §2.7.1 ENVELOPE),
#: not a CAF type.
#: A ``free_state=True``
#: flag is 3D furniture
#: (Y14.5 free-state Ⓕ),
#: not a CAF type.
#: A ``projected=True``
#: flag is 3D furniture
#: (Y14.5 projected Ⓟ),
#: not a CAF type.
#: An ``independency=True``
#: flag is 3D furniture
#: (Y14.5 independency Ⓘ),
#: not a CAF type.
#: A ``tangent_plane=True``
#: flag is 3D furniture
#: (Y14.5 tangent plane Ⓣ),
#: not a CAF type.
#: An ``unequally_disposed=True``
#: flag is 3D furniture
#: (Y14.5 unequally disposed
#: Ⓤ), not a CAF type.
#: ``unequally_disposed_offset=``
#: is the amount after Ⓤ,
#: still furniture.
#: A ``translation=True``
#: flag is 3D furniture
#: (Y14.5 translation ▶),
#: not a CAF type.
#: A ``derived=True``
#: flag is 3D furniture
#: (Y14.5 derived feature Ⓓ),
#: not a CAF type.
#: A ``unit_basis=True``
#: flag is 3D furniture
#: (Y14.5 unit basis UB),
#: not a CAF type.
#: An ``average=True``
#: flag is 3D furniture
#: (Y14.5 average AVG),
#: not a CAF type.
#: An ``mmc=True`` /
#: ``lmc=True`` flag is
#: 3D furniture (Y14.5
#: MMC Ⓜ / LMC Ⓛ),
#: not a CAF type.
#: A ``diametral=True``
#: flag is 3D furniture
#: (Y14.5 diametral zone ⌀),
#: not a CAF type.
#: A ``DatumReference.mmc`` /
#: ``DatumReference.lmc``
#: flag is 3D furniture
#: (Y14.5 datum-letter
#: MMC Ⓜ / LMC Ⓛ),
#: not a CAF type.
#: A ``reference=True`` FCF
#: zone is 3D furniture
#: (Y14.5 §1.7.6 parentheses),
#: not a CAF type.
#: A ``basic=True`` FCF
#: zone is 3D furniture
#: (Y14.5 §1.3.23 theoretically
#: exact box), not a CAF type.
_DIMENSION_TYPE_TO_KIND = {
    'Location_LinearDistance': DimensionKind.LINEAR,
    'LinearDistance':          DimensionKind.LINEAR,
    'Size_Diameter':           DimensionKind.DIAMETER,
    'Diameter':                DimensionKind.DIAMETER,
    'Size_Radius':             DimensionKind.RADIAL,
    'Radius':                  DimensionKind.RADIAL,
    'Location_Angular':        DimensionKind.ANGULAR,
    'Angular':                 DimensionKind.ANGULAR,
}

#: Writer ``_OCC_GEOM_TOLERANCE_TYPE`` values → ``Characteristic`` name.
_TOLERANCE_TYPE_TO_CHAR = {
    'Straightness':           'STRAIGHTNESS',
    'Flatness':               'FLATNESS',
    'CircularityOrRoundness': 'CIRCULARITY',
    'Circularity':            'CIRCULARITY',
    'Cylindricity':           'CYLINDRICITY',
    'ProfileOfLine':          'PROFILE_LINE',
    'ProfileOfSurface':       'PROFILE_SURFACE',
    'Angularity':             'ANGULARITY',
    'Perpendicularity':       'PERPENDICULARITY',
    'Parallelism':            'PARALLELISM',
    'Position':               'POSITION',
    'Concentricity':          'CONCENTRICITY',
    'Symmetry':               'SYMMETRY',
    'CircularRunout':         'CIRCULAR_RUNOUT',
    'TotalRunout':            'TOTAL_RUNOUT',
}


def _pmi_unwrapped_errors() -> tuple:
    """Exceptions that mean an OCC PMI class is not usable from Python.

    Same contract as ``export.step._pmi_unwrapped_errors``: 7.9.3
    raises ``ClassNotWrappedError`` on the import *and* on
    ``getattr``. Availability / consume must return False / 0, not
    leak the exception into a skip check.
    """
    errors = [ImportError, AttributeError]
    try:
        from OCC.Core.Exception import ClassNotWrappedError
    except ImportError:
        return tuple(errors)
    errors.append(ClassNotWrappedError)
    return tuple(errors)


def caf_pmi_available() -> bool:
    """True when a CAF reader can transfer DimTol labels.

    Missing wraps return False. ``ClassNotWrappedError`` /
    ``ImportError`` do not leak.
    """
    if not occ_available():
        return False
    try:
        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
        from OCC.Core.TDocStd import TDocStd_Document
        from OCC.Core.XCAFApp import XCAFApp_Application
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
        if not callable(STEPCAFControl_Reader):
            return False
        XCAFApp_Application.GetApplication()
        TDocStd_Document('MDTV-XCAF')
        return callable(getattr(XCAFDoc_DocumentTool, 'DimTolTool', None))
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def plus_minus_consume_available() -> bool:
    """True when a ``DimensionObject`` can report upper/lower bands.

    Consume-side twin of ``export.step.plus_minus_available``
    (that one probes the setters). Missing wraps return False.
    ``ClassNotWrappedError`` / ``ImportError`` do not leak.
    """
    if not occ_available():
        return False
    try:
        from OCC.Core.XCAFDimTolObjects import (
            XCAFDimTolObjects_DimensionObject,
        )
        obj = XCAFDimTolObjects_DimensionObject()
        return any(
            callable(getattr(obj, name, None))
            for name in (
                'GetUpperTolValue',
                'GetLowerTolValue',
                'GetUpperBound',
                'GetLowerBound',
            )
        )
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


#: Named skip when pythonocc has no ``XCAFDoc_GeomTolerance.Get``.
#: #3450: this is the consume-side reason; OCC tests must skip it
#: before the export-side ``geom_tolerance_available`` guard.
GEOM_TOLERANCE_GET_UNWRAPPED = 'XCAFDoc_GeomTolerance.Get not wrapped'
#: Named skip when CAF transferred no Get-able GeomTolerance labels.
GEOM_TOLERANCE_CAF_TABLE_EMPTY = 'CAF reader dropped GeomTolerance labels'


def geom_tolerance_consume_skip_reason(path=None) -> Optional[str]:
    """Stable skip sentence, or ``None`` when GeomTolerance can be read.

    Consume already ships: when pythonocc wraps ``Get`` and CAF
    still holds labels, ``import_step`` reconstructs the
    characteristic. This names the skip when that is genuinely
    unavailable — 7.9.x ``ClassNotWrapped``, or a transfer that
    dropped the table — so a fixture can pin the reason instead
    of a silent zero.
    """
    if not geom_tolerance_consume_available():
        return GEOM_TOLERANCE_GET_UNWRAPPED
    if path is not None and not caf_geom_tolerance_table_has_entries(path):
        return GEOM_TOLERANCE_CAF_TABLE_EMPTY
    return None


def geom_tolerance_consume_available() -> bool:
    """True when a CAF GeomTolerance label can be read (Get).

    Consume-side twin of ``export.step.geom_tolerance_available``
    (that one probes ``Set`` / the constructor). ``Set`` is a
    writer — treating it as consume-available would invent an
    empty attribute on a label. Missing wraps return False.
    ``ClassNotWrappedError`` / ``ImportError`` do not leak.
    """
    if not occ_available():
        return False
    if not caf_pmi_available():
        return False
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_GeomTolerance
        return callable(getattr(XCAFDoc_GeomTolerance, 'Get', None))
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def caf_geom_tolerance_table_has_entries(path) -> bool:
    """True when CAF already holds a GeomTolerance object after transfer.

    The stronger export→import pin: when this is True, consume
    must attach at least one S1 tolerance. A missing wrap, an
    empty ``GetGeomTolerances`` sequence, or a label whose
    object cannot be **Get** returns False — those are not
    tolerances to consume. ``ClassNotWrappedError`` does not
    leak. Geometry-only STEP (no DimTol table) returns False.
    """
    if path is None:
        return False
    if not geom_tolerance_consume_available():
        return False
    try:
        doc = _read_caf_document(path)
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False
    if doc is None:
        return False
    try:
        return _geom_tolerance_objects(doc) != []
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def datum_consume_available() -> bool:
    """True when a CAF Datum label can be read (Get).

    Consume-side twin of the writer's ``XCAFDoc_Datum.Set``.
    ``Set`` is a writer — treating it as consume-available would
    invent an empty attribute on a label. Missing wraps return
    False. ``ClassNotWrappedError`` / ``ImportError`` do not leak.
    """
    if not occ_available():
        return False
    if not caf_pmi_available():
        return False
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_Datum
        return callable(getattr(XCAFDoc_Datum, 'Get', None))
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def caf_datum_table_has_entries(path) -> bool:
    """True when CAF already holds a Datum object after transfer.

    The stronger export→import pin: when this is True, consume
    must attach at least one S1 datum. A missing wrap, an empty
    ``GetDatums`` sequence, or a label whose object cannot be
    **Get** returns False — those are not datums to consume.
    ``ClassNotWrappedError`` does not leak. Geometry-only STEP
    (no DimTol table) returns False.
    """
    if path is None:
        return False
    if not datum_consume_available():
        return False
    try:
        doc = _read_caf_document(path)
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False
    if doc is None:
        return False
    try:
        return _datum_objects(doc) != []
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def consume_imported_pmi(part, node) -> int:
    """Attach PMI from ``node``'s STEP file onto imported S1 names.

    Returns how many records were attached (datums + dimensions +
    tolerances). 0 when OCC / CAF / DimTol is missing, the file
    has no PMI, or every label failed to map. Never raises
    ``ClassNotWrappedError`` / ``ImportError``. Never invents a
    native role name. Never writes the import node's params.
    """
    if part is None or node is None:
        return 0
    if not caf_pmi_available():
        return 0
    from kenforma.geometry._step_meta_disk_cache import (
        load_step_meta_from_disk,
        parse_cached_bool,
        save_step_meta_to_disk,
        step_reader_is_monkeypatched,
    )
    from kenforma.geometry.step_import import _resolve_step_for_node

    try:
        resolved, digest = _resolve_step_for_node(part, node)
    except (StepImportError, *_pmi_unwrapped_errors()):
        return 0
    except Exception:                              # noqa: BLE001
        return 0
    monkeypatched = step_reader_is_monkeypatched()
    if not monkeypatched and parse_cached_bool(load_step_meta_from_disk(digest), 'has_pmi') is False:
        return 0
    try:
        step_shape, _n_roots, resolved, digest = read_step_for_node(
            part, node)
    except (StepImportError, *_pmi_unwrapped_errors()):
        return 0
    except Exception:                              # noqa: BLE001
        return 0

    try:
        doc = _read_caf_document(resolved)
    except _pmi_unwrapped_errors():
        return 0
    except Exception:                              # noqa: BLE001
        return 0
    if doc is None:
        return 0

    try:
        s1_pairs = named_import_face_pairs(step_shape, node.name, node=node)
    except _pmi_unwrapped_errors():
        return 0
    except Exception:                              # noqa: BLE001
        return 0
    if not s1_pairs:
        return 0

    attached = 0
    try:
        attached += _consume_datums(part, doc, s1_pairs)
    except _pmi_unwrapped_errors():
        pass
    except Exception:                              # noqa: BLE001
        pass
    try:
        attached += _consume_dimensions(part, doc, s1_pairs)
    except _pmi_unwrapped_errors():
        pass
    except Exception:                              # noqa: BLE001
        pass
    try:
        attached += _consume_tolerances(part, doc, s1_pairs)
    except _pmi_unwrapped_errors():
        return attached
    except Exception:                              # noqa: BLE001
        return attached
    if not monkeypatched and getattr(_read_caf_document, '__module__', '') == __name__:
        save_step_meta_to_disk(digest, has_pmi=bool(attached > 0))
    return attached


def _read_caf_document(path):
    """Transfer ``path`` into an XCAF document, or ``None``.

    ``SetDimTolMode`` and ``SetColorMode`` are requested when the
    wrap has them; a reader that ignores a flag still transfers
    geometry. Colour consume shares this document path.
    """
    from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.XCAFApp import XCAFApp_Application

    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document('MDTV-XCAF')
    app.NewDocument('MDTV-XCAF', doc)
    reader = STEPCAFControl_Reader()
    for name in ('SetDimTolMode', 'SetColorMode'):
        setter = getattr(reader, name, None)
        if callable(setter):
            try:
                setter(True)
            except _pmi_unwrapped_errors():
                pass
            except Exception:                      # noqa: BLE001
                pass
    status = reader.ReadFile(str(path))
    if status is False or int(status) == 0:
        return None
    transferred = reader.Transfer(doc)
    if transferred is False:
        return None
    return doc


def _consume_datums(part, doc, s1_pairs) -> int:
    """Attach standalone CAF datums. ClassNotWrapped → 0, never refuse.

    ``Set`` is not used. A missing ``XCAFDoc_Datum.Get`` is a
    skip, not an ``import_step`` refusal. A letter Y14.5
    refuses, or a face that already carries one, skips that
    datum rather than dropping the rest of the table.
    """
    if not datum_consume_available():
        return 0
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
    except _pmi_unwrapped_errors():
        return 0
    except Exception:                              # noqa: BLE001
        return 0

    try:
        dimtol = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    except _pmi_unwrapped_errors():
        return 0
    except Exception:                              # noqa: BLE001
        return 0

    attached = 0
    for label, obj in _datum_objects(doc):
        letter = _read_datum_letter(obj)
        if not letter:
            continue
        faces = _identifiers_for_label(dimtol, shape_tool, label, obj, s1_pairs)
        if not faces:
            continue
        if not _attach_datum(part, faces[0], letter):
            continue
        _attach_presentation(part, faces[0], obj)
        attached += 1
    return attached


def _datum_objects(doc) -> list:
    """``(label, obj)`` for each CAF Datum that can be Get.

    Empty when the wrap is missing, the table is empty, or every
    label failed Get. Never calls ``XCAFDoc_Datum.Set``.
    """
    try:
        from OCC.Core.TDF import TDF_LabelSequence
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_Datum
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    try:
        dimtol = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    getter = None
    for name in ('GetDatums', 'GetDatumLabels'):
        try:
            candidate = getattr(dimtol, name, None)
        except _pmi_unwrapped_errors():
            return []
        except Exception:                          # noqa: BLE001
            continue
        if callable(candidate):
            getter = candidate
            break
    if getter is None:
        return []
    try:
        seq = TDF_LabelSequence()
        getter(seq)
    except TypeError:
        try:
            seq = getter()
        except Exception:                          # noqa: BLE001
            return []
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    found = []
    length = getattr(seq, 'Length', None)
    if not callable(length):
        return []
    try:
        count = int(length())
    except Exception:                              # noqa: BLE001
        return []
    for index in range(1, count + 1):
        try:
            label = seq.Value(index)
        except Exception:                          # noqa: BLE001
            continue
        obj = _label_object(label, XCAFDoc_Datum, get_only=True)
        if obj is None:
            continue
        found.append((label, obj))
    return found


def _consume_dimensions(part, doc, s1_pairs) -> int:
    from OCC.Core.TDF import TDF_LabelSequence
    from OCC.Core.XCAFDoc import XCAFDoc_Dimension, XCAFDoc_DocumentTool

    dimtol = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    seq = TDF_LabelSequence()
    getter = getattr(dimtol, 'GetDimensions', None)
    if not callable(getter):
        return 0
    getter(seq)
    attached = 0
    for index in range(1, seq.Length() + 1):
        label = seq.Value(index)
        obj = _label_object(label, XCAFDoc_Dimension)
        if obj is None:
            continue
        kind = _dimension_kind_of(obj)
        if kind is None:
            continue
        nominal = _read_nominal(obj, angular=kind is DimensionKind.ANGULAR)
        if nominal is None:
            continue
        faces = _identifiers_for_label(dimtol, shape_tool, label, obj, s1_pairs)
        if not faces:
            continue
        plus_minus = _read_plus_minus(obj, nominal=nominal)
        if not _attach_dimension(
                part, kind, nominal, faces, plus_minus=plus_minus):
            continue
        _attach_presentation(part, faces[0], obj)
        attached += 1
    return attached


def _consume_tolerances(part, doc, s1_pairs) -> int:
    """Attach geometric tolerances. ClassNotWrapped → 0, never refuse.

    ``Set`` is not used. A missing ``XCAFDoc_GeomTolerance.Get``
    is a skip, not an ``import_step`` refusal. Zone extras
    (diametral / modifier) and datum letters ride along when
    those getters exist; a missing extra does not drop the
    characteristic.
    """
    if not geom_tolerance_consume_available():
        return 0
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
    except _pmi_unwrapped_errors():
        return 0
    except Exception:                              # noqa: BLE001
        return 0

    try:
        dimtol = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    except _pmi_unwrapped_errors():
        return 0
    except Exception:                              # noqa: BLE001
        return 0

    attached = 0
    for label, obj in _geom_tolerance_objects(doc):
        characteristic = _characteristic_of(obj)
        if characteristic is None:
            continue
        value = _read_nominal(obj, angular=False)
        if value is None:
            continue
        faces = _identifiers_for_label(dimtol, shape_tool, label, obj, s1_pairs)
        if not faces:
            continue
        zone = _read_tolerance_zone(obj, value)
        if zone is None:
            continue
        datums = _read_datums(obj)
        if not _attach_tolerance(
                part, faces[0], characteristic, zone, datums=datums):
            continue
        _attach_presentation(part, faces[0], obj)
        attached += 1
    return attached


def _geom_tolerance_objects(doc) -> list:
    """``(label, obj)`` for each CAF GeomTolerance that can be Get.

    Empty when the wrap is missing, the table is empty, or every
    label failed Get. Never calls ``XCAFDoc_GeomTolerance.Set``.
    """
    try:
        from OCC.Core.TDF import TDF_LabelSequence
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_GeomTolerance
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    try:
        dimtol = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    getter = getattr(dimtol, 'GetGeomTolerances', None)
    if not callable(getter):
        return []
    try:
        seq = TDF_LabelSequence()
        getter(seq)
    except TypeError:
        try:
            seq = getter()
        except Exception:                          # noqa: BLE001
            return []
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    found = []
    length = getattr(seq, 'Length', None)
    if not callable(length):
        return []
    try:
        count = int(length())
    except Exception:                              # noqa: BLE001
        return []
    for index in range(1, count + 1):
        try:
            label = seq.Value(index)
        except Exception:                          # noqa: BLE001
            continue
        obj = _label_object(label, XCAFDoc_GeomTolerance, get_only=True)
        if obj is None:
            continue
        found.append((label, obj))
    return found


def _label_object(label, attr_cls, *, get_only: bool = False):
    """``GetObject()`` from a CAF attribute, or ``None``.

    GeomTolerance and Datum consume are Get-only: ``Set`` would
    create an attribute on a label that has none and is a writer.
    Dimension consume still tries Get first and falls back to
    Set — that path already shipped and some wraps expose only
    Set.
    """
    methods = ('Get',) if get_only else ('Get', 'Set')
    handle = None
    for method in methods:
        try:
            fn = getattr(attr_cls, method, None)
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        if not callable(fn):
            continue
        try:
            handle = fn(label)
            break
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
    if handle is None:
        return None
    try:
        getter = getattr(handle, 'GetObject', None)
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    if not callable(getter):
        return None
    try:
        return getter()
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None


def _dimension_kind_of(obj) -> Optional[DimensionKind]:
    name = _enum_suffix(getattr(obj, 'GetType', None))
    if not name:
        return None
    return _DIMENSION_TYPE_TO_KIND.get(name)


def _characteristic_of(obj):
    name = _enum_suffix(getattr(obj, 'GetType', None))
    if not name:
        return None
    char_name = _TOLERANCE_TYPE_TO_CHAR.get(name)
    if char_name is None:
        return None
    try:
        from kenforma.drawing.annotation.gdt import Characteristic
        return getattr(Characteristic, char_name, None)
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None


def _enum_suffix(getter) -> str:
    """``Size_Diameter`` from ``GetType()``, whatever the wrap returns."""
    if not callable(getter):
        return ''
    try:
        value = getter()
    except _pmi_unwrapped_errors():
        return ''
    except Exception:                              # noqa: BLE001
        return ''
    name = getattr(value, 'name', None)
    if isinstance(name, str) and name:
        value = name
    text = str(value)
    for sep in (
        '_DimensionType_',
        '_GeomToleranceTypeValue_',
        '_GeomToleranceType_',
        '_GeomToleranceMatReqModif_',
    ):
        if sep in text:
            return text.split(sep, 1)[1]
    if '.' in text:
        text = text.rsplit('.', 1)[-1]
    return text


def _read_nominal(obj, *, angular: bool) -> Optional[float]:
    """Nominal in kenforma units (mm, or degrees for angular)."""
    raw = None
    for method in ('GetValue', 'GetToleranceValue'):
        reader = getattr(obj, method, None)
        if not callable(reader):
            continue
        try:
            raw = reader()
            break
        except TypeError:
            try:
                raw = reader(1)
                break
            except Exception:                      # noqa: BLE001
                continue
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
    number = _as_float(raw)
    if number is None:
        return None
    if angular:
        return math.degrees(number)
    return number


def _read_plus_minus(obj, *, nominal: Optional[float] = None
                     ) -> Optional[PlusMinus]:
    """Reconstruct a ``PlusMinus`` band from an OCC dimension object.

    Prefer ``GetUpperTolValue`` / ``GetLowerTolValue`` — those are
    the setters ``export.step._apply_plus_minus`` writes, and they
    are already display-unit magnitudes (the writer does not
    convert a length band to radians). Fall back to
    ``GetUpperBound`` / ``GetLowerBound``. When both bounds sit
    on opposite sides of ``nominal`` they are treated as absolute
    limits (foreign files); otherwise they are magnitudes (what
    our writer stores in those slots).

    A missing wrap, a raised ``ClassNotWrappedError``, or a 0/0
    pair returns ``None``. Consume does not invent a band.
    """
    if obj is None:
        return None
    plus = _read_named_float(obj, (
        'GetUpperTolValue', 'GetUpperTolerance',
    ))
    minus = _read_named_float(obj, (
        'GetLowerTolValue', 'GetLowerTolerance',
    ))
    if plus is not None and minus is not None:
        return _plus_minus_or_none(plus, minus)
    upper = _read_named_float(obj, ('GetUpperBound',))
    lower = _read_named_float(obj, ('GetLowerBound',))
    if upper is None or lower is None:
        return None
    derived = _bounds_to_plus_minus(upper, lower, nominal)
    if derived is None:
        return None
    plus, minus = derived
    return _plus_minus_or_none(plus, minus)


def _read_named_float(obj, names) -> Optional[float]:
    """First working getter on ``obj``, or ``None``.

    ``getattr`` itself can raise ``ClassNotWrappedError`` on
    7.9.3; that is a missing wrap, not a skip-this-name.
    """
    for name in names:
        try:
            getter = getattr(obj, name, None)
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        if not callable(getter):
            continue
        try:
            raw = getter()
        except TypeError:
            try:
                raw = getter(1)
            except Exception:                      # noqa: BLE001
                continue
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        number = _as_float(raw)
        if number is not None:
            return number
    return None


def _bounds_to_plus_minus(upper, lower, nominal):
    """Absolute limits → (plus, minus), else the stored magnitudes.

    Both sides of ``nominal`` must look like limits. A one-sided
    absolute bound (5.1 / 5.0 on a 5 mm height) is refused —
    treating those as magnitudes would invent a 5.1 mm plus.
    Writer magnitude slots stay smaller than the nominal, so
    they still come through.
    """
    if (
        nominal is not None
        and upper > nominal + 1e-12
        and lower < nominal - 1e-12
    ):
        return upper - nominal, nominal - lower
    if nominal is not None and (
            upper >= nominal or lower >= nominal):
        return None
    return upper, lower


def _plus_minus_or_none(plus, minus) -> Optional[PlusMinus]:
    try:
        plus_f = float(plus)
        minus_f = float(minus)
    except (TypeError, ValueError):
        return None
    if plus_f < 0 or minus_f < 0:
        return None
    if plus_f <= 1e-12 and minus_f <= 1e-12:
        return None
    try:
        return PlusMinus(plus=plus_f, minus=minus_f)
    except ValueError:
        return None


def _as_float(raw) -> Optional[float]:
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        pass
    try:
        lower = int(raw.Lower())
        return float(raw.Value(lower))
    except Exception:                              # noqa: BLE001
        return None


def _identifiers_for_label(dimtol, shape_tool, label, obj, s1_pairs) -> list:
    """S1 identifiers for the shapes this PMI label names."""
    shapes = _ref_shapes(dimtol, shape_tool, label, obj)
    if not shapes:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for shape in shapes:
        for face in _as_faces(shape):
            ident = _match_s1_name(face, s1_pairs, seen)
            if ident is None:
                continue
            found.append(ident)
            seen.add(ident)
    return found


def _ref_shapes(dimtol, shape_tool, label, obj) -> list:
    """OCC shapes this DimTol label cites."""
    shapes = _shapes_from_ref_labels(dimtol, shape_tool, label)
    if shapes:
        return shapes
    return _shapes_from_object(obj)


def _shapes_from_ref_labels(dimtol, shape_tool, label) -> list:
    try:
        from OCC.Core.TDF import TDF_LabelSequence
    except _pmi_unwrapped_errors():
        return []
    for method in (
        'GetRefShapeLabel', 'GetRefShapeLabels',
        'GetGDTPresentations',
    ):
        fn = getattr(dimtol, method, None)
        if not callable(fn):
            continue
        try:
            seq = TDF_LabelSequence()
            fn(label, seq)
        except TypeError:
            try:
                seq = fn(label)
            except Exception:                      # noqa: BLE001
                continue
        except _pmi_unwrapped_errors():
            return []
        except Exception:                          # noqa: BLE001
            continue
        shapes = _shapes_from_label_seq(shape_tool, seq)
        if shapes:
            return shapes
    return []


def _shapes_from_label_seq(shape_tool, seq) -> list:
    if seq is None:
        return []
    length = getattr(seq, 'Length', None)
    if not callable(length):
        return []
    shapes = []
    try:
        count = int(length())
    except Exception:                              # noqa: BLE001
        return []
    getter = getattr(shape_tool, 'GetShape', None)
    if not callable(getter):
        return []
    for index in range(1, count + 1):
        try:
            face_label = seq.Value(index)
            shape = getter(face_label)
        except Exception:                          # noqa: BLE001
            continue
        if shape is None:
            continue
        is_null = getattr(shape, 'IsNull', None)
        if callable(is_null) and is_null():
            continue
        shapes.append(shape)
    return shapes


def _shapes_from_object(obj) -> list:
    if obj is None:
        return []
    shapes = []
    for name in (
        'GetFirstShape', 'GetSecondShape',
        'GetShape', 'GetGeom',
    ):
        getter = getattr(obj, name, None)
        if not callable(getter):
            continue
        try:
            shape = getter()
        except TypeError:
            try:
                shape = getter(1)
            except Exception:                      # noqa: BLE001
                continue
        except _pmi_unwrapped_errors():
            return []
        except Exception:                          # noqa: BLE001
            continue
        if shape is None:
            continue
        is_null = getattr(shape, 'IsNull', None)
        if callable(is_null) and is_null():
            continue
        shapes.append(shape)
    return shapes


def _as_faces(shape) -> list:
    if shape is None:
        return []
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        if int(shape.ShapeType()) == int(TopAbs_FACE):
            return [shape]
    except Exception:                              # noqa: BLE001
        pass
    try:
        return list(iter_faces(shape))
    except Exception:                              # noqa: BLE001
        return []


def _match_s1_name(face, s1_pairs, seen) -> Optional[str]:
    """The imported identifier for ``face``, or ``None``."""
    for ident, s1 in s1_pairs:
        if ident in seen:
            continue
        if same_occ_face(face, s1) or same_surface_identity(face, s1):
            return ident
    return None


def _attach_dimension(part, kind, nominal, faces, plus_minus=None) -> bool:
    if kind in (
        DimensionKind.DIAMETER, DimensionKind.DIAMETRAL,
        DimensionKind.RADIAL, DimensionKind.HOLE,
    ):
        named = _named(part, faces[0])
        if named is None:
            return False
        try:
            declare_dimension(
                named, kind, nominal, plus_minus=plus_minus)
        except DimensionAlreadyDeclaredError:
            return False
        except Exception:                          # noqa: BLE001
            return False
        return True
    if len(faces) < 2:
        return False
    named = _named(part, faces[0])
    other = _named(part, faces[1])
    if named is None or other is None:
        return False
    try:
        declare_dimension(
            named, kind, nominal, to=other, plus_minus=plus_minus)
    except DimensionAlreadyDeclaredError:
        return False
    except Exception:                              # noqa: BLE001
        return False
    return True


def _read_tolerance_zone(obj, value):
    """``ToleranceZone`` from the writer setters, extras optional.

    Characteristic + value is the #747 reconstruction. Diametral
    and the material modifier ride ``GetTypeOfValue`` /
    ``GetMaterialRequirementModifier`` when wrapped. A missing
    extra stays the Y14.5 default (width / RFS) — consume does
    not invent MMC from silence.
    """
    from kenforma.drawing.annotation.gdt import Modifier, ToleranceZone

    diametral = _read_diametral(obj)
    modifier = _read_material_modifier(obj)
    try:
        return ToleranceZone(
            value, diametral=diametral, modifier=modifier or Modifier.RFS)
    except Exception:                              # noqa: BLE001
        try:
            return ToleranceZone(value)
        except Exception:                          # noqa: BLE001
            return None


def _safe_attr(obj, name):
    """``getattr`` that treats ClassNotWrapped as missing."""
    if obj is None:
        return None
    try:
        return getattr(obj, name, None)
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None


def _read_diametral(obj) -> bool:
    """True when the object names a diametral (⌀) zone."""
    for name in ('GetTypeOfValue', 'GetValueType'):
        suffix = _enum_suffix(_safe_attr(obj, name))
        if not suffix:
            continue
        if 'Diameter' in suffix or 'Diametral' in suffix:
            return True
    return False


def _read_material_modifier(obj):
    """MMC / LMC when the writer set one; RFS (default) otherwise."""
    from kenforma.drawing.annotation.gdt import Modifier

    suffix = _enum_suffix(
        _safe_attr(obj, 'GetMaterialRequirementModifier'))
    if suffix in ('M', 'MMC'):
        return Modifier.MMC
    if suffix in ('L', 'LMC'):
        return Modifier.LMC
    return Modifier.RFS


def _read_datums(obj) -> tuple:
    """Datum letters the writer hung with ``AddDatumName``.

    Missing wraps or an empty list return ``()``. Consume does
    not invent a letter. Indexing tries 1-based then 0-based —
    pythonocc has used both.
    """
    if obj is None:
        return ()
    letters: list[str] = []
    count = _read_datum_count(obj)
    if count is not None:
        for index in list(range(1, count + 1)) + list(range(count)):
            letter = _datum_letter_at(obj, index)
            if letter and letter not in letters:
                letters.append(letter)
            if len(letters) >= count:
                break
    if not letters:
        letter = _datum_letter_at(obj, None)
        if letter:
            letters.append(letter)
    return tuple(letters)


def _read_datum_count(obj) -> Optional[int]:
    for name in (
        'GetDatumNameNumber', 'GetNbDatumNames', 'NbDatumNames',
        'GetDatumNumber', 'NbDatums', 'GetNbDatums',
    ):
        try:
            getter = getattr(obj, name, None)
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        if not callable(getter):
            continue
        try:
            raw = getter()
        except TypeError:
            continue
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        try:
            count = int(raw)
        except (TypeError, ValueError):
            continue
        if count >= 0:
            return count
    return None


def _datum_letter_at(obj, index) -> Optional[str]:
    for name in ('GetDatumName', 'GetDatum', 'DatumName'):
        try:
            getter = getattr(obj, name, None)
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        if not callable(getter):
            continue
        attempts = []
        if index is None:
            attempts.append(())
        else:
            attempts.append((index,))
            attempts.append(())
        for args in attempts:
            try:
                raw = getter(*args)
            except TypeError:
                continue
            except _pmi_unwrapped_errors():
                return None
            except Exception:                      # noqa: BLE001
                continue
            letter = _as_datum_letter(raw)
            if letter:
                return letter
    return None


def _read_datum_letter(obj) -> Optional[str]:
    """Letter the writer hung with ``DatumObject.SetName``.

    Missing wraps or a letter Y14.5 refuses return ``None``.
    Consume does not invent a letter from silence.
    """
    if obj is None:
        return None
    for name in ('GetName', 'Name', 'GetDatumName'):
        getter = _safe_attr(obj, name)
        if not callable(getter):
            continue
        try:
            raw = getter()
        except TypeError:
            continue
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        letter = _as_datum_letter(raw)
        if letter:
            return letter
    return None


def _as_datum_letter(raw) -> Optional[str]:
    if raw is None:
        return None
    text = None
    for attr in ('GetString', 'ToCString', 'str'):
        reader = getattr(raw, attr, None)
        if callable(reader):
            try:
                text = reader()
                break
            except Exception:                      # noqa: BLE001
                continue
    if text is None:
        if isinstance(raw, str):
            text = raw
        else:
            text = str(raw)
    if not isinstance(text, str):
        return None
    letter = text.strip().upper()
    if len(letter) != 1 or not letter.isalpha():
        return None
    if letter in ('I', 'O', 'Q'):
        return None
    return letter


def _attach_datum(part, ident, letter) -> bool:
    """Declare ``letter`` on the imported S1 name. Skip, never refuse."""
    named = _named(part, ident)
    if named is None:
        return False
    try:
        declare_datum(named, letter)
    except (DatumLetterInUseError, FaceAlreadyDatumError):
        return False
    except Exception:                              # noqa: BLE001
        return False
    return True


def _attach_tolerance(part, ident, characteristic, zone, datums=()) -> bool:
    from kenforma.drawing.annotation.gdt import ToleranceZone
    from kenforma.geometry.tolerance import (
        ToleranceAlreadyDeclaredError,
        declare_tolerance,
    )

    named = _named(part, ident)
    if named is None:
        return False
    if not isinstance(zone, ToleranceZone):
        try:
            zone = ToleranceZone(zone)
        except Exception:                          # noqa: BLE001
            return False
    try:
        declare_tolerance(
            named, characteristic, zone, datums=datums or ())
    except ToleranceAlreadyDeclaredError:
        return False
    except Exception:                              # noqa: BLE001
        if datums or getattr(zone, 'diametral', False) or (
                getattr(getattr(zone, 'modifier', None), 'name', None)
                not in (None, 'RFS')):
            try:
                declare_tolerance(
                    named, characteristic, ToleranceZone(zone.value))
            except ToleranceAlreadyDeclaredError:
                return False
            except Exception:                      # noqa: BLE001
                return False
            return True
        return False
    return True


def _attach_presentation(part, ident, obj) -> None:
    """Author ``present_at`` from the CAF text point, when present.

    Missing text-attach getters skip. ``GetPoint`` is the plane
    origin the writer also sets — using it as the text point would
    collapse the 10 mm offset, so it is not a fallback.
    """
    text = _read_text_point(obj)
    if text is None:
        return
    named = _named(part, ident)
    if named is None:
        return
    try:
        from kenforma.geometry.presentation import PresentAtError, present_at
        present_at(named, text)
    except PresentAtError:
        return
    except _pmi_unwrapped_errors():
        return
    except Exception:                              # noqa: BLE001
        return


def _read_text_point(obj) -> Optional[tuple]:
    for name in ('GetPointTextAttach', 'GetTextPosition'):
        getter = getattr(obj, name, None)
        if not callable(getter):
            continue
        try:
            pnt = getter()
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        if pnt is None:
            continue
        try:
            return (float(pnt.X()), float(pnt.Y()), float(pnt.Z()))
        except Exception:                          # noqa: BLE001
            continue
    return None


def _named(part, ident):
    if not ident:
        return None
    finder = getattr(part, 'named_face', None)
    if not callable(finder):
        return None
    try:
        return finder(ident)
    except Exception:                              # noqa: BLE001
        return None
