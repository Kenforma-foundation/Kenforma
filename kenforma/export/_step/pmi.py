"""G1 marking, named-face labels, colours, and AP242 PMI attach."""

from __future__ import annotations

import re

from kenforma.export._step import step_attr
from kenforma.export._step.errors import ExportError, PMIUnavailable, PMIUnbound
from kenforma.export._step.fillet_chamfer import _two_adjacent_faces

#: D1 §C3 attribute key on each CAF face label. Value is the alias if
#: set, else the identifier. The CAF writer may or may not emit the
#: key string itself into STEP text; the identifier is what a
#: downstream reader matches.
FACE_NAME_ATTRIBUTE = 'kenforma/face_name'


#: When two bound names share one CAF subshape label (``AddSubShape``
#: returns the same label for the same ``TopoDS_Face``), every name is
#: kept on that label rather than overwritten. ``TDataStd_Name`` and
#: ``TDataStd_Comment`` join unique values with this separator after a
#: lexicographic sort so a reader can split them back. A face with one
#: name is the same byte string as a single-name write. A feature name
#: that contains this separator refuses at STEP export.
FACE_NAME_SEPARATOR = ' | '


#: D7 outline §2: kenforma Characteristic → OCC GeomToleranceType name
#: (the suffix after ``XCAFDimTolObjects_GeomToleranceType_``).
_OCC_GEOM_TOLERANCE_TYPE = {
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


#: D7 outline §2: kenforma DimensionKind → OCC DimensionType name
#: (the suffix after ``XCAFDimTolObjects_DimensionType_``). Size
#: kinds hang on one face; location kinds name two. Presentation
#: (arrow, tessellated draughting) is not in this table — the first
#: presentation slice hangs plane + text point on the object; the
#: filled-arrow slice optionally hangs a tessellated triangle via
#: ``SetPresentation`` when that wrap exists. A declared datum
#: hangs the Y14.5 triangle the same way when
#: ``DatumObject.SetPresentation`` exists. Plus-minus bands
#: ride ``SetUpperTolValue`` / ``SetLowerTolValue`` when wrapped.
#: A ``reference=True`` declaration is presentation furniture
#: (Y14.5 §1.7.6 parentheses), not a second DimensionType.
#: A ``limit=True`` declaration is presentation furniture
#: (Y14.5 §1.7.5 high-low dash), not a second DimensionType.
#: A ``not_to_scale=True`` declaration is presentation
#: furniture (Y14.5 §1.7.12 underline), not a second
#: DimensionType.
#: A ``maximum=True`` / ``minimum=True`` declaration
#: is presentation furniture (Y14.5 §5.5 MAX/MIN
#: suffix), not a second DimensionType.
#: A ``places=N`` declaration is presentation
#: furniture (Y14.5 §1.8.13 nX prefix), not a
#: second DimensionType.
#: A ``statistical=True`` declaration is
#: presentation furniture (Y14.5 §2.17 ST
#: hexagon), not a second DimensionType.
#: An ``arc_length=True`` declaration is
#: presentation furniture (Y14.5 §1.8.11
#: arc-length mark), not a second
#: DimensionType.
#: A ``spherical=True`` declaration is
#: presentation furniture (Y14.5 §1.8.1 /
#: §1.8.2.5 S⌀ / SR prefix), not a
#: second DimensionType.
#: A ``controlled_radius=True``
#: declaration is presentation
#: furniture (Y14.5 §1.8.2.1 CR
#: prefix), not a second
#: DimensionType.
#: A ``square=True`` declaration
#: is presentation furniture
#: (Y14.5 §6.3.16 □ prefix),
#: not a second DimensionType.
#: A ``depth=True`` declaration
#: is presentation furniture
#: (Y14.5 §1.8.7 ↧ prefix),
#: not a second DimensionType.
#: A ``counterbore=True``
#: declaration is presentation
#: furniture (Y14.5 §6.3.12
#: ⌴ prefix), not a second
#: DimensionType.
#: A ``countersink=True``
#: declaration is presentation
#: furniture (Y14.5 §6.3.13
#: ⌵ prefix), not a second
#: DimensionType.
#: A ``spotface=True``
#: declaration is presentation
#: furniture (Y14.5 hole-callout
#: SF prefix), not a second
#: DimensionType.
#: A ``taper=True``
#: declaration is presentation
#: furniture (Y14.5 §2.13
#: ⌲ prefix), not a second
#: DimensionType.
#: A ``slope=True``
#: declaration is presentation
#: furniture (Y14.5 §2.14
#: ⌓ prefix), not a second
#: DimensionType.
#: A ``chamfer=True``
#: declaration is presentation
#: furniture (Y14.5 §4.5.16.1
#: × 45° note), not a second
#: DimensionType.
#: A ``thru=True``
#: declaration is presentation
#: furniture (Y14.5 hole-callout
#: THRU note), not a second
#: DimensionType.
#: A ``typical=True``
#: declaration is presentation
#: furniture (Y14.5 §1.8.13
#: TYP note), not a second
#: DimensionType.
#: An ``equally_spaced=True``
#: declaration is presentation
#: furniture (Y14.5 §1.8.13
#: EQ SP note), not a second
#: DimensionType.
#: A ``continuous_feature=True``
#: declaration is presentation
#: furniture (Y14.5 §2.7.5
#: CF note), not a second
#: DimensionType.
#: A ``between=True``
#: declaration is presentation
#: furniture (Y14.5 §3.3.19
#: BETWEEN note), not a second
#: DimensionType.
#: An ``all_around=True``
#: declaration is presentation
#: furniture (Y14.5 §3.3.17
#: ALL AROUND note), not a
#: second DimensionType.
#: An ``all_over=True``
#: declaration is presentation
#: furniture (Y14.5 §3.3.18
#: ALL OVER note), not a
#: second DimensionType.
#: An ``envelope=True``
#: declaration is presentation
#: furniture (Y14.5 §2.7.1
#: ENVELOPE note), not a
#: second DimensionType.
#: A ``free_state=True``
#: declaration is presentation
#: furniture (Y14.5 free-state
#: FREE STATE note), not a
#: second DimensionType.
#: A ``projected=True``
#: declaration is presentation
#: furniture (Y14.5 projected
#: PROJECTED note), not a
#: second DimensionType.
#: An ``independency=True``
#: declaration is presentation
#: furniture (Y14.5
#: independency INDEPENDENCY
#: note), not a second
#: DimensionType.
#: A ``tangent_plane=True``
#: declaration is presentation
#: furniture (Y14.5 tangent
#: plane TANGENT PLANE note),
#: not a second DimensionType.
#: An ``unequally_disposed=True``
#: declaration is presentation
#: furniture (Y14.5 unequally
#: disposed UNEQUALLY DISPOSED
#: note), not a second
#: DimensionType.
#: ``unequally_disposed_offset=``
#: is the amount after that
#: note, still furniture.
#: A ``translation=True``
#: declaration is presentation
#: furniture (Y14.5 translation
#: TRANSLATION note), not a
#: second DimensionType.
#: A ``derived=True``
#: declaration is presentation
#: furniture (Y14.5 derived
#: feature DERIVED note), not a
#: second DimensionType.
#: A ``unit_basis=True``
#: declaration is presentation
#: furniture (Y14.5 unit
#: basis UNIT BASIS note), not a
#: second DimensionType.
#: An ``average=True``
#: declaration is presentation
#: furniture (Y14.5 average
#: AVERAGE note), not a
#: second DimensionType.
#: An ``mmc=True`` /
#: ``lmc=True`` declaration
#: is presentation furniture
#: (Y14.5 MMC / LMC circled
#: M / L), not a second
#: DimensionType.
#: A ``diametral=True``
#: declaration is presentation
#: furniture (Y14.5 diametral
#: zone ⌀ prefix), not a
#: second DimensionType.
#: An ``arrows_outside=True``
#: declaration is presentation
#: furniture (Y14.5 §1.7.2 /
#: §1.7.6 arrows-outside
#: form), not a second
#: DimensionType.
#: A ``DatumReference.mmc`` /
#: ``DatumReference.lmc``
#: flag is presentation
#: furniture (Y14.5 datum-
#: letter MMC Ⓜ / LMC Ⓛ),
#: not a second GeomTolerance
#: type.
#: A ``reference=True`` FCF
#: zone is presentation
#: furniture (Y14.5 §1.7.6
#: parentheses), not a second
#: GeomTolerance type.
#: A ``basic=True`` FCF
#: zone is presentation
#: furniture (Y14.5 §1.3.23
#: theoretically exact box),
#: not a second GeomTolerance
#: type.
#: Missing wraps skip; they do not refuse ``pmi=True``.
_OCC_DIMENSION_TYPE = {
    'LINEAR':     'Location_LinearDistance',
    'DIAMETER':   'Size_Diameter',
    'DIAMETRAL':  'Size_Diameter',
    'RADIAL':     'Size_Radius',
    'ANGULAR':    'Location_Angular',
    'ORDINATE':   'Location_LinearDistance',
    'BASELINE':   'Location_LinearDistance',
    'CHAIN':      'Location_LinearDistance',
    'ORIGIN':     'Location_LinearDistance',
    'HOLE':       'Size_Diameter',
}


def _count_g1_edges(shape, *, include_seams: bool = True) -> int:
    """Edges whose two adjacent faces are marked at least G1.

    A cylinder's seam is G1 with itself after ``EncodeRegularity``.
    The ``vsm=0`` finding is the *other* kind: two different faces
    (cylinder meets cone) that meet smoothly. Pass
    ``include_seams=False`` to count only those joints.
    """
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.GeomAbs import GeomAbs_G1
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return 0
    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, ancestors)
    n_g1 = 0
    for i in range(1, ancestors.Size() + 1):
        edge = ancestors.FindKey(i)
        pair = _two_adjacent_faces(ancestors.FindFromIndex(i))
        if pair is None:
            continue
        if not include_seams and pair[0].IsSame(pair[1]):
            continue
        continuity = BRep_Tool.Continuity(edge, pair[0], pair[1])
        if int(continuity) >= int(GeomAbs_G1):
            n_g1 += 1
    return n_g1


def _encode_g1_on_tangent_edges(shape) -> None:
    """Write ``GeomAbs_G1`` (or higher) on edges that are actually tangent.

    ``BRepLib.EncodeRegularity`` inspects each shared edge and encodes
    the continuity the surfaces already have. Counting the result is
    a separate call — evaluate must not depend on it.

    Its default angular tolerance is 1e-10 rad. A cylinder-to-cone
    join at a finite half-angle is a kink, not G1 — EncodeRegularity
    correctly leaves it C0 on 7.9 and 8.0.1. True G1 (cylinder +
    sphere at the equator) is already stored. The coaxial marker
    only adds G1 when the surfaces' tangent directions across the
    edge agree within the modelling angular tolerance *and* the
    analytic radii at the edge match. A box edge stays C0.

    No-ops on a null shape. Does not attach named-face attributes.
    """
    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return
    try:
        from OCC.Core.BRepLib import breplib
        breplib.EncodeRegularity(shape)
    except (AttributeError, TypeError):
        from OCC.Core.BRepLib import BRepLib
        BRepLib.EncodeRegularity(shape)
    _mark_same_radius_revolute_joins(shape)


def _mark_same_radius_revolute_joins(shape) -> None:
    """Store G1 on a coaxial cylinder/cone join that is actually tangent.

    EncodeRegularity's default TolAng is 1e-10 rad, so a true G1
    join that the wrap left C0 still needs this pass. A finite
    cone half-angle (the pipe-reducer stub, a 45° countersink) is
    a kink and stays C0 — the same on 7.9 and 8.0.1. Planar caps,
    box edges, and a mitered elbow (axes not coaxial) are left
    alone.
    """
    from OCC.Core.BRep import BRep_Builder, BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_G1
    from OCC.Core.Precision import precision
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt, gp_Vec

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return
    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, ancestors)
    builder = BRep_Builder()
    revolute = (GeomAbs_Cylinder, GeomAbs_Cone)
    ang_tol = precision.Angular()
    for i in range(1, ancestors.Size() + 1):
        edge = ancestors.FindKey(i)
        pair = _two_adjacent_faces(ancestors.FindFromIndex(i))
        if pair is None or pair[0].IsSame(pair[1]):
            continue
        f1, f2 = topods.Face(pair[0]), topods.Face(pair[1])
        if int(BRep_Tool.Continuity(edge, f1, f2)) >= int(GeomAbs_G1):
            continue
        try:
            s1 = BRepAdaptor_Surface(f1, True)
            s2 = BRepAdaptor_Surface(f2, True)
            if s1.GetType() not in revolute or s2.GetType() not in revolute:
                continue
            a1 = _revolute_axis(s1)
            a2 = _revolute_axis(s2)
            if a1 is None or a2 is None:
                continue
            if abs(a1.Direction().Dot(a2.Direction())) < 0.9998:
                continue
            # Axes coincide, not merely parallel.
            offset = gp_Vec(a1.Location(), a2.Location())
            sep = offset.Crossed(gp_Vec(a1.Direction().XYZ())).Magnitude()
            if sep > 1e-4:
                continue
            curve = BRepAdaptor_Curve(edge)
            p_mid = curve.Value(
                0.5 * (curve.FirstParameter() + curve.LastParameter()))
            mid = gp_Pnt(p_mid.X(), p_mid.Y(), p_mid.Z())
            # Each surface's own radius at the edge, not "the same
            # point is this far from two coaxial axes" (that check
            # cannot fail once the axes coincide).
            r1 = _revolute_radius_at(s1, mid)
            r2 = _revolute_radius_at(s2, mid)
            if r1 is None or r2 is None or abs(r1 - r2) > 1e-3:
                continue
            if not _edge_surfaces_are_g1(edge, f1, f2, ang_tol):
                continue
            builder.Continuity(edge, f1, f2, GeomAbs_G1)
        except Exception:
            continue


def _revolute_axis(surf):
    """``gp_Ax1`` of a cylinder or cone adaptor, or None."""
    from OCC.Core.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    try:
        if surf.GetType() == GeomAbs_Cylinder:
            geom = surf.Cylinder()
        elif surf.GetType() == GeomAbs_Cone:
            geom = surf.Cone()
        else:
            return None
        ax = geom.Axis()
        loc = ax.Location()
        direction = ax.Direction()
        return gp_Ax1(
            gp_Pnt(loc.X(), loc.Y(), loc.Z()),
            gp_Dir(direction.X(), direction.Y(), direction.Z()),
        )
    except Exception:
        return None
    return None


def _point_axis_distance(point, axis) -> float:
    """Distance from ``point`` to the infinite line of ``axis``."""
    from OCC.Core.gp import gp_Vec

    offset = gp_Vec(axis.Location(), point)
    return offset.Crossed(gp_Vec(axis.Direction().XYZ())).Magnitude()


def _revolute_radius_at(surf, point):
    """Analytic cylinder or cone radius at ``point``, or None.

    Cylinder radius is the surface property, not the point-to-axis
    distance. Cone radius is ``|P − apex| · sin(semi-angle)``. Two
    coaxial surfaces can share an edge-midpoint distance to the
    axis and still disagree here (a generator, or a cone evaluated
    off its matching parallel).
    """
    import math
    from OCC.Core.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder
    from OCC.Core.gp import gp_Vec

    try:
        kind = surf.GetType()
        if kind == GeomAbs_Cylinder:
            return float(surf.Cylinder().Radius())
        if kind == GeomAbs_Cone:
            cone = surf.Cone()
            to_pt = gp_Vec(cone.Apex(), point)
            return abs(float(to_pt.Magnitude() * math.sin(cone.SemiAngle())))
    except Exception:
        return None
    return None


def _face_normal_at_edge_mid(edge, face):
    """Face normal at the edge midpoint, copied while ``props`` is alive.

    ``BRepLProp_SLProps.Normal()`` is a reference into the props
    object. Returning it after that local dies lets the next
    ``Normal()`` overwrite the first (pythonocc-core 8.0.1).
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve2d, BRepAdaptor_Surface
    from OCC.Core.BRepLProp import BRepLProp_SLProps
    from OCC.Core.TopAbs import TopAbs_REVERSED
    from OCC.Core.gp import gp_Dir

    c2d = BRepAdaptor_Curve2d(edge, face)
    mid = 0.5 * (c2d.FirstParameter() + c2d.LastParameter())
    uv = c2d.Value(mid)
    props = BRepLProp_SLProps(
        BRepAdaptor_Surface(face, True), uv.X(), uv.Y(), 1, 1e-6)
    if not props.IsNormalDefined():
        return None
    n = props.Normal()
    if face.Orientation() == TopAbs_REVERSED:
        n.Reverse()
    return gp_Dir(n.X(), n.Y(), n.Z())


def _edge_surfaces_are_g1(edge, f1, f2, ang_tol: float) -> bool:
    """True when the two faces' normals along ``edge`` agree within ``ang_tol``."""
    import math

    try:
        n1 = _face_normal_at_edge_mid(edge, f1)
        n2 = _face_normal_at_edge_mid(edge, f2)
    except Exception:
        return False
    if n1 is None or n2 is None:
        return False
    return abs(n1.Dot(n2)) >= math.cos(ang_tol)


def _pythonocc_version() -> str:
    """The installed pythonocc version, or ``'unknown'``."""
    try:
        import OCC
    except ImportError:
        return 'unknown'
    for attr in ('VERSION', '__version__'):
        value = getattr(OCC, attr, None)
        if value:
            return str(value)
    return 'unknown'


def _pmi_unavailable(reason: str | None = None) -> PMIUnavailable:
    """D7 §5 first row: name the unwrapped class and the pythonocc version."""
    detail = f' {reason}' if reason else ''
    return PMIUnavailable(
        f'XCAFDoc_GeomTolerance is not writable from Python '
        f'(pythonocc-core {_pythonocc_version()}).{detail} '
        f'export_step(..., pmi=True) refuses rather than emit a STEP '
        f'file whose datums and dimensions would look complete while '
        f'every feature control frame is silently absent.'
    )


def _pmi_unwrapped_errors_impl() -> tuple:
    """Exceptions that mean an OCC PMI class is not usable from Python.

    pythonocc-core 7.9.3 raises ``ClassNotWrappedError`` on
    ``from OCC.Core.XCAFDoc import XCAFDoc_GeomTolerance`` *and*
    on ``getattr(..., 'Set')`` of that stub. ImportError /
    AttributeError stay for a missing module. Availability probes
    must return False, not leak the exception into a skip check.
    """
    errors = [ImportError, AttributeError]
    try:
        from OCC.Core.Exception import ClassNotWrappedError
    except ImportError:
        return tuple(errors)
    errors.append(ClassNotWrappedError)
    return tuple(errors)


def _pmi_unwrapped_errors() -> tuple:
    """``except`` tuple, honoring a patch on ``kenforma.export.step``."""
    patched = step_attr('_pmi_unwrapped_errors', _pmi_unwrapped_errors)
    if patched is not _pmi_unwrapped_errors:
        return patched()
    return _pmi_unwrapped_errors_impl()


def geom_tolerance_available() -> bool:
    """True when a ``GeomToleranceObject`` can be attached to a CAF label.

    The spike (``spikes/drawings/ap242_pmi_spike.py``) found the
    constructor unwrapped in pythonocc-core 7.9.3. A later wrapper
    may expose ``XCAFDoc_GeomTolerance.Set`` the way ``XCAFDoc_Dimension``
    already does. Either path is enough; neither is guessed at write
    time — ``pmi=True`` refuses when this is False.

    ``ClassNotWrappedError`` is a return-False, not a leak: Lead
    laptop proof of the first #711 revision failed five OCC tests
    because the ``.Set`` getattr raised instead of skipping.
    """
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_GeomTolerance
        if callable(getattr(XCAFDoc_GeomTolerance, 'Set', None)):
            return True
        XCAFDoc_GeomTolerance()
        return True
    except _pmi_unwrapped_errors():
        return False


def dimension_available() -> bool:
    """True when a ``DimensionObject`` can be attached to a CAF label.

    The spike already wrote ``XCAFDoc_Dimension`` end to end; this
    is the same ``Set`` path. ``pmi=True`` still requires
    :func:`geom_tolerance_available` first — Q3 forbids a
    dimensions-only *export* while geometric tolerances cannot be
    written.

    Same ``ClassNotWrappedError`` contract as
    :func:`geom_tolerance_available`.
    """
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_Dimension
        return callable(getattr(XCAFDoc_Dimension, 'Set', None))
    except _pmi_unwrapped_errors():
        return False


def presentation_available() -> bool:
    """True when a ``DimensionObject`` can take a plane and a point.

    First presentation-PMI slice. Missing wraps skip presentation;
    they do not refuse ``pmi=True`` — Q3 is still the GeomTolerance
    gate. Same ``ClassNotWrappedError`` contract as
    :func:`dimension_available`.
    """
    try:
        from OCC.Core.XCAFDimTolObjects import (
            XCAFDimTolObjects_DimensionObject,
        )
        obj = XCAFDimTolObjects_DimensionObject()
        return all(
            callable(getattr(obj, name, None))
            for name in ('SetPlane', 'SetPoint')
        )
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def draughting_available() -> bool:
    """True when a ``DimensionObject`` can take a presentation shape.

    First tessellated-draughting slice. Missing wraps skip
    draughting; they do not refuse ``pmi=True`` — Q3 is still the
    GeomTolerance gate. Same ``ClassNotWrappedError`` /
    ``ImportError`` contract as :func:`presentation_available`.
    """
    try:
        from OCC.Core.XCAFDimTolObjects import (
            XCAFDimTolObjects_DimensionObject,
        )
        obj = XCAFDimTolObjects_DimensionObject()
        return callable(getattr(obj, 'SetPresentation', None))
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def datum_draughting_available() -> bool:
    """True when a ``DatumObject`` can take a presentation shape.

    Remaining-draughting slice: the Y14.5 triangle. Missing
    wraps skip; they do not refuse ``pmi=True`` — Q3 is still
    the GeomTolerance gate. Same ``ClassNotWrappedError`` /
    ``ImportError`` contract as :func:`draughting_available`.
    """
    try:
        from OCC.Core.XCAFDimTolObjects import (
            XCAFDimTolObjects_DatumObject,
        )
        obj = XCAFDimTolObjects_DatumObject()
        return callable(getattr(obj, 'SetPresentation', None))
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def plus_minus_available() -> bool:
    """True when a ``DimensionObject`` can take upper/lower bands.

    Plus-minus graphics / denser-sheet slice. Missing wraps skip
    the band; they do not refuse ``pmi=True`` — Q3 is still the
    GeomTolerance gate. Same ``ClassNotWrappedError`` /
    ``ImportError`` contract as :func:`draughting_available`.
    """
    try:
        from OCC.Core.XCAFDimTolObjects import (
            XCAFDimTolObjects_DimensionObject,
        )
        obj = XCAFDimTolObjects_DimensionObject()
        return any(
            callable(getattr(obj, name, None))
            for name in (
                'SetUpperTolValue',
                'SetLowerTolValue',
                'SetUpperBound',
                'SetLowerBound',
            )
        )
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _face_label_value(named_face) -> str:
    """D1 §C3: alias if set, else the identifier."""
    return getattr(named_face, 'display_name', None) or named_face.identifier


def _iter_occ_faces(shape):
    """Every ``TopoDS_Face`` on ``shape``, in explorer order."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    faces = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        faces.append(topods.Face(explorer.Current()))
        explorer.Next()
    return faces


def _part_pose_trsf(part):
    """``gp_Trsf`` for ``part._pose`` in millimetres, or ``None``."""
    import numpy as np
    from kenforma.part import require_rigid_pose
    pose = getattr(part, '_pose', None)
    if pose is None:
        return None
    T = require_rigid_pose(pose)
    if np.array_equal(T, np.eye(4)):
        return None
    from OCC.Core.gp import gp_Trsf
    trsf = gp_Trsf()
    trsf.SetValues(
        float(T[0, 0]), float(T[0, 1]), float(T[0, 2]),
        float(T[0, 3]) * 1000.0,
        float(T[1, 0]), float(T[1, 1]), float(T[1, 2]),
        float(T[1, 3]) * 1000.0,
        float(T[2, 0]), float(T[2, 1]), float(T[2, 2]),
        float(T[2, 3]) * 1000.0,
    )
    return trsf


def _moved_occ_face(xform, occ_face):
    """The ``Modified`` counterpart of ``occ_face``, or ``Moved``."""
    from kenforma.geometry.located import counterpart_face

    return counterpart_face(xform, occ_face)


def _match_on_unposed_then_map(part, shape, named, *, refine=None):
    """Bind names on the unposed frame of ``shape``, then map onto ``shape``.

    ``shape`` is the posed evaluate. Inverse-transform a copy, score
    ``expected_attrs`` (part-local) against that copy, and carry each
    winner back through ``Modified`` or ``face.Moved``.
    """
    from kenforma.drawing.binding import assign_matches_multi, expected_attrs
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs, seam_split_groups,
    )

    posed_faces = _iter_occ_faces(shape)
    if not posed_faces or not named:
        return {}

    trsf = _part_pose_trsf(part)
    xform = None
    bind_shape = shape
    if trsf is not None:
        from kenforma.geometry.located import locate

        xform = locate(shape, trsf.Inverted(), copy=True)
        bind_shape = xform.shape

    bind_faces = _iter_occ_faces(bind_shape)
    if not bind_faces:
        return {}
    try:
        groups = seam_split_groups(bind_faces)
    except Exception:                              # noqa: BLE001
        groups = None

    from kenforma.drawing.binding.expected import _feature_tree_token
    prev_pinned = getattr(part, '_pinned_tree_token', None)
    try:
        if prev_pinned is None:
            part._pinned_tree_token = _feature_tree_token(part)
        nf_with_exp = [(nf, expected_attrs(nf, part)) for nf in named]
    finally:
        part._pinned_tree_token = prev_pinned
    if refine is not None:
        nf_with_exp = refine(nf_with_exp, bind_shape)

    assignments = assign_matches_multi(
        nf_with_exp,
        [(face, occ_face_attrs(face)) for face in bind_faces],
        groups=groups,
    )
    if xform is None:
        return {nf: tuple(occ) for nf, occ in assignments.items() if occ}

    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    unposed_map = TopTools_IndexedMapOfShape()
    posed_of = {}
    for posed in posed_faces:
        unposed = _moved_occ_face(xform, posed)
        if unposed is None:
            continue
        idx = int(unposed_map.Add(unposed))
        posed_of[idx] = posed

    mapped = {}
    for nf, faces in assignments.items():
        posed = []
        for uf in faces:
            idx = int(unposed_map.FindIndex(uf))
            if idx > 0:
                posed.append(posed_of[idx])
        if posed:
            mapped[nf] = tuple(posed)
    return mapped


def _bind_active_faces(shape, part) -> dict:
    """Map each ACTIVE ``NamedFace`` to its OCC faces on ``shape``.

    Same matcher drawings and fillets use
    (``assign_matches_multi``), so a tolerance, a dimension and a
    fillet named ``Boss1.top`` hang on the same surface. Faces the
    matcher declines are omitted — a name we cannot pair is not a
    wrong solid on the default path; a *tolerance* on one of those
    is ``PMIUnbound`` when ``pmi=True``.

    Names bind in the part-local frame. When ``part`` is posed,
    winners are mapped onto ``shape`` through the pose transform.
    """
    from kenforma.geometry.face import FaceStatus

    named = [
        face for face in part.named_faces()
        if getattr(face, 'status', None) is FaceStatus.ACTIVE
        or getattr(getattr(face, 'status', None), 'name', None) == 'ACTIVE'
    ]
    assignments = _match_on_unposed_then_map(part, shape, named)
    out = {
        face.identifier: tuple(occ)
        for face, occ in assignments.items()
        if occ
    }
    if any(getattr(f, 'kind', None) == 'subd_hull' for f in getattr(part, '_features', ()) or ()):
        from kenforma.export._step._eval_subd_hull import bind_subd_hull_faces
        for ident, occ_faces in bind_subd_hull_faces(shape, part).items():
            if ident not in out and occ_faces:
                out[ident] = occ_faces
    return out


def _label_is_null(label) -> bool:
    """True when CAF gave back nothing we can hang a name on."""
    if label is None:
        return True
    is_null = getattr(label, 'IsNull', None)
    return callable(is_null) and bool(is_null())


def _is_face_name_piece(value: str) -> bool:
    """Reject empty pieces and SWIG pointer reprs from pythonocc 8."""
    return bool(value) and 'Swig Object' not in value


def split_face_names(text: str) -> list[str]:
    """The documented multi-name scheme: split a CAF / STEP name string."""
    if not text:
        return []
    return [
        part.strip()
        for part in str(text).split(FACE_NAME_SEPARATOR)
        if _is_face_name_piece(part.strip())
    ]


def join_face_names(parts) -> str:
    """Join unique name pieces with ``FACE_NAME_SEPARATOR``, then sort."""
    seen: list[str] = []
    for part in parts:
        value = str(part).strip()
        if _is_face_name_piece(value) and value not in seen:
            seen.append(value)
    seen.sort()
    return FACE_NAME_SEPARATOR.join(seen)


def _feature_name_for_export(identifier: str, named=None) -> str:
    """Feature stem for an export name: ``created_by``, else the identifier prefix."""
    created = getattr(named, 'created_by', None)
    if isinstance(created, str) and created:
        return created
    text = str(identifier)
    if '.' in text:
        return text.rsplit('.', 1)[0]
    return text


def _refuse_unwritable_face_name(identifier: str, value: str, named=None) -> None:
    """Refuse a name that cannot round-trip through ``split_face_names``.

    A feature name containing ``FACE_NAME_SEPARATOR`` (``' | '``) is an
    ``ExportError`` that names the feature and the ``'|'`` character.
    Leading or trailing whitespace on the value is the same refuse: the
    pieces would not split back to the value itself.
    """
    feature = _feature_name_for_export(identifier, named)
    haystacks = (feature, identifier, value)
    if any(FACE_NAME_SEPARATOR in str(item) for item in haystacks):
        raise ExportError(
            f'Cannot write face name {identifier!r}: '
            f'feature {feature!r} contains {FACE_NAME_SEPARATOR.strip()!r}.'
        )
    if split_face_names(value) != [value]:
        raise ExportError(
            f'Cannot write face name {value!r}: it contains the separator '
            f'{FACE_NAME_SEPARATOR!r} or edge whitespace; rename the feature.'
        )


def _tdf_attr_type_name(attr) -> str:
    """OCC ``DynamicType().Name()`` for a TDF attribute, or ``''``."""
    dyn = getattr(attr, 'DynamicType', None)
    if not callable(dyn):
        return ''
    try:
        typed = dyn()
        name = getattr(typed, 'Name', None)
        return name() if callable(name) else str(typed)
    except Exception:                              # noqa: BLE001
        return ''


def _tdf_dump_text(attr) -> str:
    """pythonocc 7.9 ``TDataStd_Name`` has no ``Get``; ``Dump()`` does."""
    dump = getattr(attr, 'Dump', None)
    if not callable(dump):
        return ''
    try:
        raw = dump()
    except Exception:                              # noqa: BLE001
        return ''
    text = raw[1] if isinstance(raw, tuple) and len(raw) > 1 else str(raw)
    match = re.search(
        r'(?:Name|Comment)=\|(.*)\|[0-9a-fA-F-]{36}',
        str(text),
        flags=re.DOTALL,
    )
    return match.group(1) if match else ''


def _extended_string_text(raw) -> str:
    """Python text from a ``TCollection_ExtendedString`` (7.9 and 8.0)."""
    if raw is None:
        return ''
    text = str(raw)
    if _is_face_name_piece(text):
        return text
    try:
        from OCC.Core.TCollection import TCollection_AsciiString
        ascii_s = TCollection_AsciiString(raw)
        converted = (ascii_s.ToCString() if hasattr(ascii_s, 'ToCString')
                     else str(ascii_s))
        if _is_face_name_piece(str(converted)):
            return str(converted)
    except Exception:                              # noqa: BLE001
        pass
    to_ext = getattr(raw, 'ToExtString', None)
    if callable(to_ext):
        try:
            converted = str(to_ext())
        except Exception:                          # noqa: BLE001
            converted = ''
        if _is_face_name_piece(converted):
            return converted
    return ''


def _tdf_attr_string(label, attr_cls) -> str:
    """Best-effort string on ``label`` for a TDF attribute class."""
    if _label_is_null(label):
        return ''
    found = None
    holder = None
    try:
        guid = attr_cls.GetID()
        holder = attr_cls()
        found = label.FindAttribute(guid, holder)
    except Exception:                              # noqa: BLE001
        found = None
    attrs = []
    if found not in (False, None) and hasattr(found, 'Get'):
        attrs.append(found)
    if holder is not None and hasattr(holder, 'Get'):
        attrs.append(holder)
    for attr in attrs:
        try:
            text = _extended_string_text(attr.Get())
        except Exception:                          # noqa: BLE001
            continue
        if text:
            return text
    try:
        from OCC.Core.TDF import TDF_AttributeIterator
    except ImportError:
        return ''
    want = getattr(attr_cls, '__name__', '')
    try:
        it = TDF_AttributeIterator(label)
        while it.More():
            attr = it.Value()
            if _tdf_attr_type_name(attr) != want:
                it.Next()
                continue
            try:
                down = attr_cls.DownCast(attr)
            except Exception:                      # noqa: BLE001
                down = attr
            text = _tdf_dump_text(down)
            if text:
                return text
            it.Next()
    except Exception:                              # noqa: BLE001
        return ''
    return ''


def _tdf_name_of(label) -> str:
    """Current ``TDataStd_Name`` text on ``label``, or ``''``."""
    try:
        from OCC.Core.TDataStd import TDataStd_Name
    except ImportError:
        return ''
    return _tdf_attr_string(label, TDataStd_Name)


def _tdf_comment_of(label) -> str:
    """Current ``TDataStd_Comment`` text on ``label``, or ``''``."""
    try:
        from OCC.Core.TDataStd import TDataStd_Comment
    except (ImportError, AttributeError):
        return ''
    return _tdf_attr_string(label, TDataStd_Comment)


def _set_tdf_name(label, value: str) -> None:
    """``TDataStd_Name`` on ``label``. ExtendedString first; str fallback."""
    from OCC.Core.TCollection import TCollection_ExtendedString
    from OCC.Core.TDataStd import TDataStd_Name

    try:
        TDataStd_Name.Set(label, TCollection_ExtendedString(str(value)))
    except Exception:                              # noqa: BLE001
        TDataStd_Name.Set(label, str(value))


def _set_tdf_comment(label, value: str) -> None:
    """``TDataStd_Comment`` on ``label``. A failed write refuses."""
    try:
        from OCC.Core.TCollection import TCollection_ExtendedString
        from OCC.Core.TDataStd import TDataStd_Comment
    except (ImportError, AttributeError) as exc:
        raise ExportError(
            f'Cannot write face name comment {value!r}: {exc}') from exc
    try:
        TDataStd_Comment.Set(label, TCollection_ExtendedString(str(value)))
        return
    except Exception:                              # noqa: BLE001
        pass
    try:
        TDataStd_Comment.Set(label, str(value))
    except Exception as exc:                       # noqa: BLE001
        raise ExportError(
            f'Cannot write face name comment {value!r}: {exc}') from exc


def _tdf_entry(label) -> str:
    """Stable CAF entry string for ``label``, used to detect reuse."""
    try:
        from OCC.Core.TCollection import TCollection_AsciiString
        from OCC.Core.TDF import TDF_Tool
        entry = TCollection_AsciiString()
        TDF_Tool.Entry(label, entry)
        text = entry.ToCString() if hasattr(entry, 'ToCString') else str(entry)
        if text:
            return str(text)
    except Exception:                              # noqa: BLE001
        pass
    tag = getattr(label, 'Tag', None)
    if callable(tag):
        try:
            return f'tag:{tag()}'
        except Exception:                          # noqa: BLE001
            pass
    raise ExportError(
        'Cannot write face name: CAF label has no entry and no Tag.')


def _append_tdf_name(label, value: str, already=None) -> str:
    """Keep every name already on ``label``; do not overwrite.

    ``already`` is the Python-side list for this CAF entry. The write
    does not read TDF back — pythonocc 8's ``ToExtString`` is a SWIG
    pointer, and merging that would pollute the STEP name.
    """
    joined = join_face_names(list(already or []) + [value])
    _set_tdf_name(label, joined)
    return joined


def _append_tdf_comment(label, identifier: str, already=None) -> str:
    """Keep every ``kenforma/face_name=`` assignment already on ``label``."""
    piece = f'{FACE_NAME_ATTRIBUTE}={identifier}'
    joined = join_face_names(list(already or []) + [piece])
    _set_tdf_comment(label, joined)
    return joined


def _add_subshape_label(shape_tool, shape_label, occ_face):
    """The CAF subshape label for ``occ_face``, creating it if needed."""
    label = shape_tool.AddSubShape(shape_label, occ_face)
    is_null = getattr(label, 'IsNull', None)
    if callable(is_null) and is_null():
        finder = getattr(shape_tool, 'FindSubShape', None)
        if callable(finder):
            found = finder(shape_label, occ_face)
            if found is not None and not (
                    callable(getattr(found, 'IsNull', None))
                    and found.IsNull()):
                return found
    return label


def _attach_named_face_labels(shape_tool, shape_label, shape, part,
                              bindings=None) -> dict:
    """Add a CAF subshape label per bound named face.

    Each label carries ``TDataStd_Name`` (alias or identifier) and a
    ``TDataStd_Comment`` of ``kenforma/face_name=<identifier>`` so
    the D1 §C3 key is on the document, not only in this source file.

    CAF ``AddSubShape`` returns the same label for the same
    ``TopoDS_Face``. A second bound name therefore cannot get a second
    shape-bearing label. This writer keeps every name: values are
    joined with ``FACE_NAME_SEPARATOR`` (``' | '``) after a unique
    lexicographic sort so a reader can split them back. A name that
    cannot be written raises ``ExportError`` rather than being dropped.
    ``export()`` catches that ``ExportError`` and returns
    ``success=False`` carrying the error's message.

    Returns ``identifier → [label, …]`` for the PMI writer.
    """
    if bindings is None:
        bindings = step_attr('_bind_active_faces', _bind_active_faces)(
            shape, part)

    labels_by_id: dict[str, list] = {}
    names_by_entry: dict[str, list[str]] = {}
    comments_by_entry: dict[str, list[str]] = {}
    registry = getattr(part, '_face_registry', None)
    pending: list[tuple[str, str, object]] = []
    for identifier, occ_faces in bindings.items():
        named = None
        if registry is not None:
            named = registry.find(identifier)
        value = _face_label_value(named) if named is not None else identifier
        _refuse_unwritable_face_name(identifier, value, named)
        for occ_face in occ_faces:
            pending.append((identifier, value, occ_face))
    for identifier, value, occ_face in pending:
        add_label = step_attr('_add_subshape_label', _add_subshape_label)
        label = add_label(shape_tool, shape_label, occ_face)
        if _label_is_null(label):
            raise ExportError(
                f'Cannot write face name {identifier!r}: '
                f'CAF produced no subshape label.')
        entry = _tdf_entry(label)
        written = _append_tdf_name(
            label, value, already=names_by_entry.get(entry))
        names_by_entry[entry] = split_face_names(written)
        comments_by_entry[entry] = split_face_names(_append_tdf_comment(
            label, identifier, already=comments_by_entry.get(entry)))
        labels_by_id.setdefault(identifier, []).append(label)
    return labels_by_id


def _quantity_color(rgb):
    """OCC ``Quantity_Color`` for an ``(r, g, b)`` triple in ``[0, 1]``.

    STEP ``COLOUR_RGB`` is sRGB. ``Quantity_TOC_RGB`` is linear and
    the CAF writer gamma-encodes it; ``TOC_sRGB`` writes the triple
    the caller set.
    """
    from OCC.Core.Quantity import Quantity_Color
    try:
        from OCC.Core.Quantity import Quantity_TOC_sRGB as toc
    except ImportError:
        from OCC.Core.Quantity import Quantity_TOC_RGB as toc
    return Quantity_Color(
        float(rgb[0]), float(rgb[1]), float(rgb[2]), toc)


def _color_types():
    """Surface then general — presentation styles STEP AP214 writes."""
    from OCC.Core.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf
    return (XCAFDoc_ColorSurf, XCAFDoc_ColorGen)


def _set_label_color(color_tool, label, rgb) -> None:
    """Hang ``rgb`` on ``label`` as an XCAF presentation colour."""
    qty = _quantity_color(rgb)
    for color_type in _color_types():
        try:
            color_tool.SetColor(label, qty, color_type)
        except Exception:                          # noqa: BLE001
            continue


def _label_has_color(color_tool, label) -> bool:
    """True when the ColorTool has a presentation colour on ``label``.

    pythonocc 7.9.3 does not wrap ``GetColor``'s Quantity_Color
    out-parameter, so IsSet is the readable check.
    """
    is_set = getattr(color_tool, 'IsSet', None)
    if not callable(is_set):
        return False
    for color_type in _color_types():
        try:
            if is_set(label, color_type):
                return True
        except Exception:                          # noqa: BLE001
            continue
    return False


def _named_face_rgb(named_face):
    """The colour a named face carries, or ``None`` if it carries none."""
    if named_face is None:
        return None
    rgb = getattr(named_face, 'color', None)
    if rgb is None:
        return None
    return tuple(float(channel) for channel in rgb)


def _attach_named_face_colors(doc, part, face_labels) -> dict:
    """XCAF ColorTool colours on named-face labels that carry one.

    Uses the subshape labels #559 already attached. Unnamed faces,
    and named faces with no colour, stay unstyled. Does not touch
    DimTolTool or GeomTolerance.
    """
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
    registry = getattr(part, '_face_registry', None)
    colored: dict[str, list] = {}
    for identifier, labels in (face_labels or {}).items():
        named = registry.find(identifier) if registry is not None else None
        rgb = _named_face_rgb(named)
        if rgb is None:
            continue
        for label in labels:
            if label is None:
                continue
            _set_label_color(color_tool, label, rgb)
            colored.setdefault(identifier, []).append(label)
    return colored


def _cited_datum_letters(part) -> list[str]:
    """Letters cited by any declared tolerance, in first-seen order."""
    seen: list[str] = []
    for tolerance in getattr(part, 'tolerances', ()) or ():
        for datum in getattr(tolerance, 'datums', ()) or ():
            letter = getattr(datum, 'letter', None) or str(datum)
            if letter and letter not in seen:
                seen.append(letter)
    return seen


def _undeclared_pmi_datum_message(missing, declared) -> str:
    """D7 §5 third row: reuse the drawing check's sentence."""
    return (
        f'Frame references datum {", ".join(missing)}, which the part '
        f'does not declare. Declared: '
        f'{", ".join(sorted(declared)) or "(none)"}. Add '
        f'part.named_face(...).as_datum({missing[0]!r}) or correct the '
        f'reference.'
    )


def _refuse_unwritable_pmi(part, bindings) -> None:
    """The three D7 §5 refusals that do not need a CAF document yet.

    ``PMIUnavailable`` (unwrapped class) is checked earlier, before
    evaluate, so this function never builds a document for a
    controlled part that already failed the ITAR gate.
    """
    suspended = tuple(getattr(part, 'suspended_annotations', ()) or ())
    if suspended:
        names = ', '.join(
            str(getattr(item, 'face_id', item)) for item in suspended
        )
        raise PMIUnbound(
            f'Part {getattr(part, "name", "?")!r} has suspended annotations '
            f'({names or "present"}); the PMI exporter refuses on the same '
            f'terms as Drawing.release rather than writing a callout onto '
            f'a shape that has not got the face.'
        )

    declared = {
        str(letter).strip().upper()
        for letter in (getattr(part, 'datums', {}) or {})
    }
    missing = [letter for letter in _cited_datum_letters(part)
               if letter not in declared]
    if missing:
        raise ValueError(_undeclared_pmi_datum_message(missing, declared))

    for tolerance in getattr(part, 'tolerances', ()) or ():
        face_id = getattr(tolerance, 'face_id', None)
        if not face_id or face_id not in bindings:
            raise PMIUnbound(
                f'A {getattr(getattr(tolerance, "characteristic", None), "name", "geometric")} '
                f'tolerance is declared on {face_id!r}, which the exporter '
                f'cannot bind to a TopoDS_Face, so there is nowhere to hang '
                f'the callout.'
            )

    for dimension in getattr(part, 'dimensions', ()) or ():
        kind = getattr(getattr(dimension, 'kind', None), 'name', 'size')
        for face_id in getattr(dimension, 'face_ids', ()) or ():
            if not face_id or face_id not in bindings:
                raise PMIUnbound(
                    f'A {kind} dimension is declared on {face_id!r}, which '
                    f'the exporter cannot bind to a TopoDS_Face, so there '
                    f'is nowhere to hang the callout.'
                )


def _occ_enum(module, prefix: str, name: str):
    """``module.prefix_name``, or None if this pythonocc does not have it."""
    return getattr(module, f'{prefix}{name}', None)


def _set_geom_tolerance_object(label, obj) -> None:
    """Hang ``obj`` on ``label``. Raises ``PMIUnavailable`` if it cannot."""
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_GeomTolerance
    except _pmi_unwrapped_errors() as exc:
        raise _pmi_unavailable(str(exc)) from exc

    setter = getattr(XCAFDoc_GeomTolerance, 'Set', None)
    try:
        if callable(setter):
            handle = setter(label)
            handle.SetObject(obj)
            return
        attr = XCAFDoc_GeomTolerance()
        attr.SetObject(obj)
        add = getattr(label, 'AddAttribute', None)
        if callable(add):
            add(attr)
            return
    except Exception as exc:                       # noqa: BLE001
        raise _pmi_unavailable(str(exc)) from exc
    raise _pmi_unavailable(
        'XCAFDoc_GeomTolerance has no Set() and its constructor is not '
        'usable, so a GeomToleranceObject cannot reach a label.'
    )


def _material_modifier_enum(xcaf_dt, modifier):
    """OCC material-requirement modifier for a kenforma ``Modifier``."""
    name = getattr(modifier, 'name', None)
    suffix = {'MMC': 'M', 'LMC': 'L'}.get(name, 'None')
    return _occ_enum(
        xcaf_dt, 'XCAFDimTolObjects_GeomToleranceMatReqModif_', suffix)


def _fill_geom_tolerance_object(obj, tolerance, xcaf_dt) -> None:
    """Copy the D5 semantic three onto an OCC ``GeomToleranceObject``."""
    char_name = getattr(getattr(tolerance, 'characteristic', None), 'name', '')
    type_name = _OCC_GEOM_TOLERANCE_TYPE.get(char_name)
    type_enum = (
        _occ_enum(xcaf_dt, 'XCAFDimTolObjects_GeomToleranceType_', type_name)
        if type_name else None
    )
    if type_enum is not None and hasattr(obj, 'SetType'):
        obj.SetType(type_enum)

    zone = getattr(tolerance, 'zone', None)
    value = getattr(zone, 'value', None)
    if value is not None:
        for method in ('SetValue', 'SetToleranceValue'):
            setter = getattr(obj, method, None)
            if callable(setter):
                setter(float(value))
                break

    if getattr(zone, 'diametral', False):
        for method, suffix in (
            ('SetTypeOfValue', 'Diameter'),
            ('SetValueType', 'Diameter'),
        ):
            setter = getattr(obj, method, None)
            enum = _occ_enum(
                xcaf_dt, 'XCAFDimTolObjects_GeomToleranceTypeValue_', suffix)
            if callable(setter) and enum is not None:
                setter(enum)
                break

    mat = _material_modifier_enum(xcaf_dt, getattr(zone, 'modifier', None))
    if mat is not None:
        setter = getattr(obj, 'SetMaterialRequirementModifier', None)
        if callable(setter):
            setter(mat)

    for datum in getattr(tolerance, 'datums', ()) or ():
        letter = getattr(datum, 'letter', None)
        if not letter:
            continue
        adder = getattr(obj, 'AddDatumName', None) or getattr(obj, 'SetDatumName', None)
        if not callable(adder):
            continue
        try:
            from OCC.Core.TCollection import TCollection_HAsciiString
            adder(TCollection_HAsciiString(str(letter)))
        except Exception:                          # noqa: BLE001
            try:
                adder(str(letter))
            except Exception:                      # noqa: BLE001
                continue


def _attach_one_datum(dimtol, face_labels, letter: str, face_id: str,
                      part=None, datum=None):
    """A CAF datum label on every bound face of ``face_id``.

    Plane / text point and the Y14.5 triangle hang when those
    wraps exist. Missing wraps skip; they do not refuse.
    """
    from OCC.Core.XCAFDimTolObjects import XCAFDimTolObjects_DatumObject
    from OCC.Core.XCAFDoc import XCAFDoc_Datum

    labels = face_labels.get(face_id) or []
    if not labels:
        return
    obj = XCAFDimTolObjects_DatumObject()
    namer = getattr(obj, 'SetName', None)
    if callable(namer):
        try:
            from OCC.Core.TCollection import TCollection_HAsciiString
            namer(TCollection_HAsciiString(str(letter)))
        except Exception:                          # noqa: BLE001
            namer(str(letter))
    placement = _placement_for_pmi_record(part, datum)
    if placement is None and part is not None and face_id:
        from kenforma.geometry.presentation import placement_for_faces
        placement = placement_for_faces(part, (face_id,))
    _apply_presentation(obj, placement)
    _apply_datum_draughting(obj, placement)
    datum_label = dimtol.AddDatum()
    XCAFDoc_Datum.Set(datum_label).SetObject(obj)
    for face_label in labels:
        dimtol.SetDatum(face_label, datum_label)


def _attach_one_tolerance(dimtol, face_labels, tolerance, xcaf_dt,
                          part=None) -> None:
    """A CAF geom-tolerance label on every bound face of the declaration."""
    from OCC.Core.XCAFDimTolObjects import XCAFDimTolObjects_GeomToleranceObject

    labels = face_labels.get(tolerance.face_id) or []
    if not labels:
        raise PMIUnbound(
            f'A {getattr(getattr(tolerance, "characteristic", None), "name", "geometric")} '
            f'tolerance is declared on {tolerance.face_id!r}, which the '
            f'exporter cannot bind to a TopoDS_Face, so there is nowhere '
            f'to hang the callout.'
        )
    obj = XCAFDimTolObjects_GeomToleranceObject()
    _fill_geom_tolerance_object(obj, tolerance, xcaf_dt)
    placement = _placement_for_pmi_record(part, tolerance)
    _apply_presentation(obj, placement)
    _apply_draughting(obj, placement)
    tol_label = dimtol.AddGeomTolerance()
    _set_geom_tolerance_object(tol_label, obj)
    for face_label in labels:
        dimtol.SetGeomTolerance(face_label, tol_label)


def _set_dimension_object(label, obj) -> None:
    """Hang ``obj`` on ``label``. The spike's ``XCAFDoc_Dimension.Set``."""
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_Dimension
        setter = getattr(XCAFDoc_Dimension, 'Set', None)
    except _pmi_unwrapped_errors() as exc:
        raise PMIUnavailable(
            f'XCAFDoc_Dimension.Set is not wrapped '
            f'(pythonocc-core {_pythonocc_version()}); {exc} '
            f'export_step(..., pmi=True) refuses rather than emit a '
            f'STEP file whose geometric tolerances look complete while '
            f'every size dimension is silently absent.'
        ) from exc
    if not callable(setter):
        raise PMIUnavailable(
            f'XCAFDoc_Dimension.Set is not wrapped '
            f'(pythonocc-core {_pythonocc_version()}); '
            f'export_step(..., pmi=True) refuses rather than emit a '
            f'STEP file whose geometric tolerances look complete while '
            f'every size dimension is silently absent.'
        )
    setter(label).SetObject(obj)


def _fill_dimension_object(obj, dimension, xcaf_dt) -> None:
    """Copy kind + nominal onto an OCC ``DimensionObject``.

    Linear values stay millimetres (the CAF writer unit). Angular
    values are stored on the part in degrees and written in radians,
    which is what STEP ``PLANE_ANGLE_MEASURE`` expects. Presentation
    (annotation plane + text point) is applied after this fill,
    when the wrap exposes the setters. Filled-arrow draughting
    hangs after this fill, when ``SetPresentation`` exists.
    Plus-minus bands ride ``SetUpperTolValue`` / ``SetLowerTolValue``
    when those wraps exist.
    """
    import math

    kind_name = getattr(getattr(dimension, 'kind', None), 'name', '')
    type_name = _OCC_DIMENSION_TYPE.get(kind_name)
    type_enum = (
        _occ_enum(xcaf_dt, 'XCAFDimTolObjects_DimensionType_', type_name)
        if type_name else None
    )
    if type_enum is not None and hasattr(obj, 'SetType'):
        obj.SetType(type_enum)

    value = getattr(dimension, 'nominal', None)
    if value is not None:
        stored = float(value)
        if kind_name == 'ANGULAR':
            stored = math.radians(stored)
        setter = getattr(obj, 'SetValue', None)
        if callable(setter):
            setter(stored)
    _apply_plus_minus(obj, getattr(dimension, 'plus_minus', None))


def _apply_plus_minus(obj, plus_minus) -> bool:
    """Copy a ``PlusMinus`` band onto an OCC dimension object.

    Every setter is optional. Missing ``SetUpperTolValue`` /
    ``SetLowerTolValue`` skip; they do not refuse ``pmi=True``.
    ``ClassNotWrappedError`` / ``ImportError`` return False,
    matching :func:`plus_minus_available`.
    """
    if obj is None or plus_minus is None:
        return False
    plus = getattr(plus_minus, 'plus', None)
    minus = getattr(plus_minus, 'minus', None)
    if plus is None or minus is None:
        return False
    try:
        wrote = False
        for name, value in (
            ('SetUpperTolValue', float(plus)),
            ('SetLowerTolValue', float(minus)),
            ('SetUpperBound', float(plus)),
            ('SetLowerBound', float(minus)),
        ):
            setter = getattr(obj, name, None)
            if not callable(setter):
                continue
            try:
                setter(value)
                wrote = True
            except Exception:                      # noqa: BLE001
                continue
        return wrote
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _bind_dimension_to_faces(dimtol, dim_label, groups) -> None:
    """Attach ``dim_label`` to the bound face labels.

    A two-face location tries the two-shape ``SetDimension`` first
    (OCC's dimensional-location form).     A size, or a wrap that has
    only the one-shape overload, hangs the same object on each
    face. Presentation plane / text point are applied on the
    object. A filled-arrow presentation shape hangs separately
    when ``SetPresentation`` is wrapped.
    """
    if len(groups) >= 2:
        first, second = groups[0][0], groups[1][0]
        try:
            dimtol.SetDimension(first, second, dim_label)
            return
        except TypeError:
            pass
        try:
            from OCC.Core.TDF import TDF_LabelSequence
            seq = TDF_LabelSequence()
            seq.Append(first)
            seq.Append(second)
            dimtol.SetDimension(seq, dim_label)
            return
        except Exception:                          # noqa: BLE001
            pass
    for group in groups:
        for face_label in group:
            dimtol.SetDimension(face_label, dim_label)


def _attach_one_dimension(dimtol, face_labels, dimension, xcaf_dt,
                          part=None) -> None:
    """A CAF dimension label on every bound face of the declaration."""
    from OCC.Core.XCAFDimTolObjects import XCAFDimTolObjects_DimensionObject

    groups = []
    kind = getattr(getattr(dimension, 'kind', None), 'name', 'size')
    for face_id in getattr(dimension, 'face_ids', ()) or ():
        labels = face_labels.get(face_id) or []
        if not labels:
            raise PMIUnbound(
                f'A {kind} dimension is declared on {face_id!r}, which '
                f'the exporter cannot bind to a TopoDS_Face, so there '
                f'is nowhere to hang the callout.'
            )
        groups.append(labels)
    obj = XCAFDimTolObjects_DimensionObject()
    _fill_dimension_object(obj, dimension, xcaf_dt)
    placement = _placement_for_pmi_record(part, dimension)
    _apply_presentation(obj, placement)
    _apply_draughting(obj, placement)
    dim_label = dimtol.AddDimension()
    _set_dimension_object(dim_label, obj)
    _bind_dimension_to_faces(dimtol, dim_label, groups)


def _placement_for_pmi_record(part, record):
    """Annotation-plane placement for a datum, tolerance, or dimension.

    ``None`` when the part is missing or the faces cannot be
    predicted — the writer then skips presentation rather than
    inventing a plane.
    """
    if part is None or record is None:
        return None
    from kenforma.geometry.presentation import (
        placement_for_datum,
        placement_for_dimension,
        placement_for_tolerance,
    )

    letter = getattr(record, 'letter', None)
    if (letter and getattr(record, 'characteristic', None) is None
            and getattr(record, 'nominal', None) is None):
        return placement_for_datum(part, record)
    if getattr(record, 'face_ids', None):
        return placement_for_dimension(part, record)
    if getattr(record, 'face_id', None):
        return placement_for_tolerance(part, record)
    return None


def _apply_presentation(obj, placement) -> None:
    """Copy plane / points onto an OCC dimension or tolerance object.

    Every setter is optional. A wrap that has ``SetValue`` but not
    ``SetPlane`` still writes the semantic record. Exceptions from
    a half-wrapped setter are swallowed — presentation must not
    take down a ``pmi=True`` export that already passed Q3.
    """
    if obj is None or placement is None:
        return
    try:
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    except _pmi_unwrapped_errors():
        return

    origin = _gp_pnt(gp_Pnt, placement.origin)
    normal = _gp_dir(gp_Dir, placement.normal)
    if origin is None or normal is None:
        return
    x_dir = _gp_dir(gp_Dir, _presentation_x_direction(placement.normal))
    setter = getattr(obj, 'SetPlane', None)
    if callable(setter) and x_dir is not None:
        try:
            setter(gp_Ax2(origin, normal, x_dir))
        except Exception:                          # noqa: BLE001
            try:
                setter(gp_Ax2(origin, normal))
            except Exception:                      # noqa: BLE001
                pass
    _call_gp(obj, 'SetPoint', origin)
    if placement.point2 is not None:
        _call_gp(obj, 'SetPoint2', _gp_pnt(gp_Pnt, placement.point2))
    if placement.direction is not None:
        _call_gp(obj, 'SetDirection', _gp_dir(gp_Dir, placement.direction))
    text = _gp_pnt(gp_Pnt, placement.text_point)
    for name in ('SetPointTextAttach', 'SetTextPosition'):
        if _call_gp(obj, name, text):
            break


def _apply_draughting(obj, placement) -> bool:
    """Hang a filled-arrow presentation shape when the wrap exists.

    The triangle vertices come from ``arrows_from_placement`` — the
    same Y14.2 heads the overlay paints. Missing
    ``SetPresentation`` / BRep builders skip; they do not refuse
    ``pmi=True``. ``ClassNotWrappedError`` / ``ImportError`` are
    return-False, matching :func:`draughting_available`.
    """
    if obj is None or placement is None:
        return False
    if not draughting_available():
        return False
    try:
        from kenforma.geometry.presentation_view import arrows_from_placement
        arrows = arrows_from_placement(placement)
        shape = _draughting_shape(arrows)
        if shape is None:
            return False
        return _set_presentation(obj, shape)
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _apply_datum_draughting(obj, placement) -> bool:
    """Hang a Y14.5 datum triangle when the wrap exists.

    Vertices come from ``datum_triangle_from_placement`` — the
    same triangle the overlay paints. Missing
    ``SetPresentation`` / BRep builders skip; they do not refuse
    ``pmi=True``. ``ClassNotWrappedError`` / ``ImportError`` are
    return-False, matching :func:`datum_draughting_available`.
    """
    if obj is None or placement is None:
        return False
    if not datum_draughting_available():
        return False
    try:
        from kenforma.geometry.presentation_view import (
            datum_triangle_from_placement,
        )
        triangles = datum_triangle_from_placement(placement)
        shape = _draughting_shape(triangles)
        if shape is None:
            return False
        return _set_presentation(obj, shape)
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _draughting_shape(arrows):
    """A triangular face (or compound) for the filled heads, or ``None``."""
    if not arrows:
        return None
    try:
        from OCC.Core.BRep import BRep_Builder
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakePolygon,
        )
        from OCC.Core.TopoDS import TopoDS_Compound
        from OCC.Core.gp import gp_Pnt
    except _pmi_unwrapped_errors():
        return None
    faces = []
    for arrow in arrows:
        try:
            poly = BRepBuilderAPI_MakePolygon()
            for vertex in arrow.vertices():
                poly.Add(gp_Pnt(
                    float(vertex[0]), float(vertex[1]), float(vertex[2])))
            poly.Close()
            if not poly.IsDone():
                continue
            face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
            if face is not None and not face.IsNull():
                faces.append(face)
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
    if not faces:
        return None
    if len(faces) == 1:
        return faces[0]
    try:
        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        for face in faces:
            builder.Add(compound, face)
        return compound
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return faces[0]


def _set_presentation(obj, shape) -> bool:
    """``SetPresentation(shape)`` or ``SetPresentation(shape, name)``."""
    setter = getattr(obj, 'SetPresentation', None)
    if not callable(setter) or shape is None:
        return False
    try:
        setter(shape)
        return True
    except TypeError:
        pass
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False
    try:
        from OCC.Core.TCollection import TCollection_HAsciiString
        setter(shape, TCollection_HAsciiString('kenforma-arrow'))
        return True
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _presentation_x_direction(normal):
    """In-plane X for ``gp_Ax2``, matching ``presentation.in_plane_x``."""
    from kenforma.geometry.presentation import in_plane_x
    return in_plane_x(normal)


def _gp_pnt(gp_Pnt, triple):
    if triple is None:
        return None
    try:
        return gp_Pnt(float(triple[0]), float(triple[1]), float(triple[2]))
    except Exception:                              # noqa: BLE001
        return None


def _gp_dir(gp_Dir, triple):
    if triple is None:
        return None
    try:
        return gp_Dir(float(triple[0]), float(triple[1]), float(triple[2]))
    except Exception:                              # noqa: BLE001
        return None


def _call_gp(obj, name: str, value) -> bool:
    setter = getattr(obj, name, None)
    if not callable(setter) or value is None:
        return False
    try:
        setter(value)
        return True
    except Exception:                              # noqa: BLE001
        return False


def xcaf_dimension_values(doc) -> list[float]:
    """Nominal values on every XCAF dimension label of ``doc``.

    Inspect helper for the D7 writer slice. Walks the CAF document
    the writer just built — it is not a STEP file round-trip and
    it does not reconstruct ``DeclaredDimension``. Empty when the
    document has no dimensions.
    """
    from OCC.Core.TDF import TDF_LabelSequence
    from OCC.Core.XCAFDoc import XCAFDoc_Dimension, XCAFDoc_DocumentTool

    dimtol = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
    seq = TDF_LabelSequence()
    getter = getattr(dimtol, 'GetDimensions', None)
    if not callable(getter):
        return []
    getter(seq)
    values: list[float] = []
    for index in range(1, seq.Length() + 1):
        label = seq.Value(index)
        handle = None
        for method in ('Get', 'Set'):
            fn = getattr(XCAFDoc_Dimension, method, None)
            if not callable(fn):
                continue
            try:
                handle = fn(label)
                break
            except Exception:                      # noqa: BLE001
                continue
        if handle is None:
            continue
        obj = handle.GetObject()
        reader = getattr(obj, 'GetValue', None)
        if not callable(reader):
            continue
        try:
            values.append(float(reader()))
        except TypeError:
            try:
                values.append(float(reader(1)))
            except Exception:                      # noqa: BLE001
                continue
        except Exception:                          # noqa: BLE001
            continue
    return values


def xcaf_dimension_planes(doc) -> list[tuple]:
    """``(origin_mm, normal)`` for every dimension that reports a plane.

    Inspect helper for the presentation slice. Empty when the wrap
    has no ``GetPlane`` / ``HasPlane``, or the document has no
    dimensions. Not a STEP round-trip and not a reconstructed
    ``PresentationPlacement``.
    """
    from OCC.Core.TDF import TDF_LabelSequence
    from OCC.Core.XCAFDoc import XCAFDoc_Dimension, XCAFDoc_DocumentTool

    dimtol = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
    seq = TDF_LabelSequence()
    getter = getattr(dimtol, 'GetDimensions', None)
    if not callable(getter):
        return []
    getter(seq)
    planes: list[tuple] = []
    for index in range(1, seq.Length() + 1):
        label = seq.Value(index)
        handle = None
        for method in ('Get', 'Set'):
            fn = getattr(XCAFDoc_Dimension, method, None)
            if not callable(fn):
                continue
            try:
                handle = fn(label)
                break
            except Exception:                      # noqa: BLE001
                continue
        if handle is None:
            continue
        try:
            obj = handle.GetObject()
        except Exception:                          # noqa: BLE001
            continue
        has_plane = getattr(obj, 'HasPlane', None)
        if callable(has_plane):
            try:
                if not has_plane():
                    continue
            except Exception:                      # noqa: BLE001
                continue
        reader = getattr(obj, 'GetPlane', None)
        if not callable(reader):
            continue
        try:
            ax = reader()
        except Exception:                          # noqa: BLE001
            continue
        try:
            loc = ax.Location()
            direction = ax.Direction()
            planes.append((
                (float(loc.X()), float(loc.Y()), float(loc.Z())),
                (float(direction.X()), float(direction.Y()),
                 float(direction.Z())),
            ))
        except Exception:                          # noqa: BLE001
            continue
    return planes


def xcaf_dimension_presentations(doc) -> int:
    """How many dimension objects report a presentation shape.

    Inspect helper for the filled-arrow / draughting slice. Empty
    (0) when the wrap has no ``HasPresentation`` / ``GetPresentation``,
    or the document has no attached shapes. Not a STEP round-trip.
    """
    try:
        from OCC.Core.TDF import TDF_LabelSequence
        from OCC.Core.XCAFDoc import XCAFDoc_Dimension, XCAFDoc_DocumentTool
    except _pmi_unwrapped_errors():
        return 0
    dimtol = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
    seq = TDF_LabelSequence()
    getter = getattr(dimtol, 'GetDimensions', None)
    if not callable(getter):
        return 0
    getter(seq)
    count = 0
    for index in range(1, seq.Length() + 1):
        label = seq.Value(index)
        handle = None
        for method in ('Get', 'Set'):
            fn = getattr(XCAFDoc_Dimension, method, None)
            if not callable(fn):
                continue
            try:
                handle = fn(label)
                break
            except Exception:                      # noqa: BLE001
                continue
        if handle is None:
            continue
        try:
            obj = handle.GetObject()
        except Exception:                          # noqa: BLE001
            continue
        has = getattr(obj, 'HasPresentation', None)
        if callable(has):
            try:
                if has():
                    count += 1
                    continue
            except Exception:                      # noqa: BLE001
                pass
        getter_shape = getattr(obj, 'GetPresentation', None)
        if not callable(getter_shape):
            continue
        try:
            shape = getter_shape()
        except Exception:                          # noqa: BLE001
            continue
        if shape is not None and not getattr(shape, 'IsNull', lambda: False)():
            count += 1
    return count


def _attach_pmi(doc, part, face_labels) -> None:
    """Write declared datums, geometric tolerances, and dimensions.

    Datums first so a tolerance can cite them. Dimensions follow
    the tolerances on the same ``pmi=True`` document — Q3 forbids
    a dimensions-only *export* (a file that looks complete while
    geometric tolerances were unwritable). ``pmi=True`` already
    refused if :func:`geom_tolerance_available` is false; this
    function then writes ``Part.dimensions`` beside whatever
    tolerances the part actually declares. Annotation plane +
    text point ride the same objects when the wrap exposes the
    setters; filled-arrow and datum-triangle ``SetPresentation``
    are optional.
    """
    import OCC.Core.XCAFDimTolObjects as xcaf_dt
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    dimtol = XCAFDoc_DocumentTool.DimTolTool(doc.Main())
    for letter, datum in sorted((getattr(part, 'datums', {}) or {}).items()):
        _attach_one_datum(dimtol, face_labels, letter,
                          getattr(datum, 'face_id', ''),
                          part=part, datum=datum)
    for tolerance in getattr(part, 'tolerances', ()) or ():
        _attach_one_tolerance(dimtol, face_labels, tolerance, xcaf_dt,
                              part=part)
    for dimension in getattr(part, 'dimensions', ()) or ():
        _attach_one_dimension(dimtol, face_labels, dimension, xcaf_dt,
                              part=part)
