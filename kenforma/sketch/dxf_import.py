"""
kenforma.sketch.dxf_import
==========================
Read modelspace geometry from a DXF file into a Sketch.

``sketch_from_dxf`` builds the sketch with the public ``Sketch``
methods (``point``, ``line``, ``arc``, ``circle``, ``ellipse``). It does not
register a part feature and it does not write source. LINE, ARC,
CIRCLE, LWPOLYLINE, and 2D POLYLINE are imported. A bulge on a
polyline vertex is an arc that starts at that vertex and sweeps
``4·atan(bulge)`` — positive counter-clockwise, negative clockwise.
ezdxf's habit of rewriting a negative bulge into a counter-clockwise
arc that starts at the other end is not used.

``$INSUNITS`` selects the millimetre scale: 1 → 25.4, 2 → 304.8,
4 → 1, 5 → 10, 6 → 1000. Those factors are exact; they are not
``ezdxf.units.conversion_factor``. Code 0, a missing header, and
any other code raise ``DxfUnitsRequired`` (a ``DxfImportError``
whose ``code`` is ``units_required``) unless the caller passes
``units=``. An explicit ``units=`` overrides
the header. The report keeps both the file code and the scale that
was applied.

ARC, CIRCLE, LWPOLYLINE, and 2D POLYLINE are transformed from OCS
to WCS. LINE is already WCS. A full ELLIPSE is already WCS: its
centre and major axis are not passed through OCS, and it becomes
``Sketch.ellipse``. Every ``skipped`` key is a ``(dxftype, reason)``
tuple. A partial ellipse is ``('ELLIPSE', 'ellipse_unsupported')``.
``strict=True`` refuses that partial ellipse with code
``unsupported_entity``. An extrusion that is not ±Z is
``(dxftype, 'not_in_plane')``. ``strict=True`` refuses it, including
a tilted ellipse, with code ``not_planar``. Mixed Z inside one LINE
or POLYLINE (endpoints or vertices whose z differs by more than
1e-9 mm) is ``(dxftype, '3d')``, and ``strict=True`` refuses that
LINE or POLYLINE with code ``not_planar``. ±Z is the extrusion
after normalising, within 1e-12 of ``(0, 0, ±1)``. Extrusion
``(0, 0, -1)`` is ±Z: the mirrored OCS is imported, not skipped.
A 3D POLYLINE or a polyface is skipped as ``('POLYLINE', '3d')``.
SPLINE, TEXT, INSERT, and every other unmapped type are skipped as
``(dxftype, '')``. ``strict=True`` refuses the first of those
with code ``unsupported_entity``. A circle or arc of radius ≤ 0,
and a degenerate ellipse, are skipped as ``(dxftype, 'degenerate')``
in either mode. Polyline
width (constant or per-vertex) is not a sketch attribute; the
centreline is imported and ``ImportReport.widths_dropped`` counts
the polylines that had a width.

World Z, after the OCS transform and the millimetre scale, is
``ImportReport.flattened_z``: ``(dxftype, count, z_mm)`` for each
imported type. An LWPOLYLINE at elevation 3 with extrusion
``(0, 0, -1)`` in a millimetre file is ``z_mm = -3``. More than one
distinct Z warns ``DxfFlattenedZWarning`` and is still one sketch
plane. Endpoints within 1e-6 mm become one ``SketchPoint``, so a
closed chain of lines shares its corners. A bulge whose sagitta
``|bulge|·chord/2`` is within that same 1e-6 mm is a line. A bulge
or ARC in a closed chain ends on those corners. ``Sketch.arc`` takes
a centre, a radius, and angles, not endpoint points, so the arc's
start and end are computed from that centre. The kernel loop finder
(``kenforma.export.sketch_loops._chain_loops``) joins a line end to
an arc end when the two lie within 1e-9 m. It does not compare
``SketchPoint`` identity. A layer filter is case-insensitive. An empty
selection — nothing in the file, or nothing on that layer — raises code
``empty``. A missing or unreadable file raises ``unreadable``; a
DXF that ezdxf rejects as corrupt raises ``malformed``. A non-finite
coordinate raises ``non_finite``.

This is the geometry slice of the DXF import described in U12 #2632
(``docs/sc-u12-dxf.md`` on that branch). The File menu entry, the
source rewrite, R2013 export, and the DWG converter are not here.
Importing a plate with a hole does not, by itself, extrude that
plate: the solid still goes through the part feature tree.
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

import ezdxf
from ezdxf import DXFError, DXFKeyError
from ezdxf.math import OCS

from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, degree, mm, radian


#: Endpoints no farther apart than this, after scaling to millimetres,
#: are the same sketch point. A closed loop's last vertex then is its
#: first, rather than a second point a fraction of a nanometre away.
_MERGE_MM = 1e-6

#: A WCS z span at or under this, in millimetres, is one constant-z
#: plane. A LINE whose ends differ by more than this is not that plane.
_PLANAR_MM = 1e-9

#: Extrusion components, after normalising, within this of zero are
#: parallel to Z. ``(0, 0, -1)`` passes; a vertical plane does not.
#: The spec's ±Z test is 1e-12 on the normalised vector.
_AXIS_TOL = 1e-12

#: A stored width smaller than this is a zero-width centreline. DXF
#: writes 0 when the entity has no width.
_WIDTH_TOL = 1e-12

#: A bulge smaller than this is a straight segment. DXF uses 0 for a
#: line; anything this small is a line that a writer failed to flatten.
_LINE_BULGE = 1e-12

#: Millimetres per file unit for the ``$INSUNITS`` codes this importer
#: honours. Inch is exactly 25.4. Codes that are not in this map have
#: no scale here.
_INSUNITS_TO_MM = {
    1: 25.4,      # inches
    2: 304.8,     # feet
    4: 1.0,       # millimetres
    5: 10.0,      # centimetres
    6: 1000.0,    # metres
}

_INSUNITS_NAME = {
    1: 'inch',
    2: 'foot',
    4: 'mm',
    5: 'cm',
    6: 'm',
}

#: ``units=`` spellings. The value is ``(report name, mm per file unit)``.
_UNIT_OVERRIDE = {
    'mm': ('mm', 1.0),
    'millimeter': ('mm', 1.0),
    'millimeters': ('mm', 1.0),
    'millimetre': ('mm', 1.0),
    'millimetres': ('mm', 1.0),
    'in': ('inch', 25.4),
    'inch': ('inch', 25.4),
    'inches': ('inch', 25.4),
    'ft': ('foot', 304.8),
    'foot': ('foot', 304.8),
    'feet': ('foot', 304.8),
    'cm': ('cm', 10.0),
    'centimeter': ('cm', 10.0),
    'centimeters': ('cm', 10.0),
    'centimetre': ('cm', 10.0),
    'centimetres': ('cm', 10.0),
    'm': ('m', 1000.0),
    'meter': ('m', 1000.0),
    'meters': ('m', 1000.0),
    'metre': ('m', 1000.0),
    'metres': ('m', 1000.0),
}

_SUPPORTED = frozenset({
    'LINE', 'ARC', 'CIRCLE', 'ELLIPSE', 'LWPOLYLINE', 'POLYLINE',
})


class DxfImportError(ValueError):
    """A DXF file did not become a sketch.

    ``code`` is the stable token a caller matches on:

    * ``unsupported_entity`` — ``strict=True`` and the file has a
      modelspace entity this importer does not turn into geometry
      (an unmapped type, or a partial ellipse).
    * ``not_planar`` — ``strict=True`` and an entity does not lie in
      one constant-z plane (extrusion other than ±Z, a tilted ellipse,
      or a LINE or POLYLINE whose points differ in z).
    * ``empty`` — the selection (the whole modelspace, or one layer)
      produced no line, arc, or circle.
    * ``units_required`` — ``$INSUNITS`` is missing, 0, or not a code
      with an exact millimetre factor, and ``units=`` was not given.
      The same code is used when ``units=`` itself is not a known name.
    * ``unreadable`` — the path is missing or ezdxf will not open it
      (not a DXF file).
    * ``malformed`` — the file looks like DXF and ezdxf rejects the
      structure.
    * ``non_finite`` — a coordinate, radius, angle, bulge, or
      extrusion component is NaN or infinite.
    """

    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.code = code


class DxfUnitsRequired(DxfImportError):
    """``$INSUNITS`` has no millimetre scale and ``units=`` was not passed.

    Raised with ``code='units_required'``. A missing header, code 0,
    an unknown code, and an unknown ``units=`` name all use this class.
    """

    def __init__(self, message: str):
        super().__init__(message, code='units_required')


class DxfFlattenedZWarning(UserWarning):
    """More than one world Z was drawn in the one sketch plane."""


@dataclass(frozen=True)
class ImportReport:
    """What one ``sketch_from_dxf`` call did.

    ``imported`` and ``skipped`` count modelspace entities by DXF type,
    not the sketch entities those types expanded into. One closed
    LWPOLYLINE is one imported LWPOLYLINE even though the sketch holds
    a line per straight segment and an arc per bulge. ``skipped`` is
    keyed by ``(dxftype, reason)``. ``reason`` is ``''`` for an
    unmapped type, ``not_in_plane`` when the extrusion is not ±Z,
    ``3d`` for mixed Z inside one LINE or POLYLINE and for a 3D
    polyline or polyface, ``degenerate`` for a radius or axis at or
    below the merge tolerance, and ``ellipse_unsupported`` for a
    partial ellipse. ``widths_dropped`` counts imported
    polylines whose width was ignored. ``unit_scale`` is the
    millimetres applied per file unit (an inch file is 25.4).
    ``insunits`` is the file's ``$INSUNITS`` code, or ``None`` when the
    header does not carry one. ``units`` is the name of the scale that
    was applied, after any ``units=`` override. ``flattened_z`` is
    ``(dxftype, count, z_mm)`` for the world Z of each imported type,
    after the OCS transform and the millimetre scale. A 3D polyline
    or polyface is ``skipped[('POLYLINE', '3d')]``. A partial ellipse
    is ``skipped[('ELLIPSE', 'ellipse_unsupported')]``.
    """

    imported: MappingProxyType
    skipped: MappingProxyType
    unit_scale: float
    insunits: int | None
    units: str
    widths_dropped: int
    flattened_z: tuple[tuple[str, int, float], ...] = ()


def sketch_from_dxf(
    path,
    *,
    layer=None,
    units=None,
    plane=SketchPlane.XY,
    strict=False,
    name=None,
):
    """Import modelspace geometry from ``path`` into a new sketch.

    Parameters
    ----------
    path
        DXF file. Fixtures are ordinary ezdxf documents; this function
        does not read DWG.
    layer
        When set, only entities on this layer are considered. The
        match is case-insensitive. Other layers are ignored, not
        skipped.
    units
        ``'mm'`` or ``'inch'`` (and the metre / centimetre / foot
        spellings) override ``$INSUNITS``. ``None`` uses the header.
    plane
        ``SketchPlane`` the new sketch sits on. Coordinates are the
        WCS x and y of the DXF, in the sketch's 2D frame.
    strict
        When true, the first entity this importer does not turn into
        geometry raises ``DxfImportError`` with code
        ``unsupported_entity`` (an unmapped type, or a partial
        ellipse), and the first entity that is not planar in a
        constant-z plane raises code ``not_planar`` (extrusion other
        than ±Z, a tilted ellipse, or mixed Z inside one LINE or
        POLYLINE). A zero-radius circle or arc, and a degenerate
        ellipse, are counted in ``skipped`` either way. NaN and
        infinity raise ``non_finite`` either way.
    name
        Sketch name. Defaults to the file stem.

    Returns
    -------
    tuple of (Sketch, ImportReport)
    """
    if not isinstance(plane, SketchPlane):
        raise TypeError(
            f"sketch_from_dxf(plane=...) requires a SketchPlane, "
            f"got {type(plane).__name__}."
        )
    if layer is not None and not isinstance(layer, str):
        raise TypeError(
            f"sketch_from_dxf(layer=...) requires a layer name or None, "
            f"got {type(layer).__name__}."
        )
    if not isinstance(strict, bool):
        raise TypeError(
            f"sketch_from_dxf(strict=...) requires a bool, "
            f"got {type(strict).__name__}."
        )

    doc = _read_doc(path)
    insunits = _header_insunits(doc)
    unit_name, scale = _resolve_scale(insunits, units)

    want = None if layer is None else layer.casefold()
    imported: dict[str, int] = {}
    skipped: dict[tuple[str, str], int] = {}
    widths_dropped = 0
    # Geometry is recorded in millimetres, then placed on the sketch
    # so every entity sees the same scale and the same point merge.
    pending: list[tuple] = []
    z_samples: list[tuple[str, float]] = []

    for entity in doc.modelspace():
        if want is not None and _layer_of(entity).casefold() != want:
            continue
        kind = entity.dxftype()
        if _polyline_is_spatial(entity):
            if strict:
                raise DxfImportError(
                    f"DXF entity {kind} is not imported into a sketch.",
                    code='unsupported_entity',
                )
            key = ('POLYLINE', '3d')
            skipped[key] = skipped.get(key, 0) + 1
            continue
        if kind not in _SUPPORTED:
            if strict:
                raise DxfImportError(
                    f"DXF entity {kind} is not imported into a sketch.",
                    code='unsupported_entity',
                )
            key = (kind, '')
            skipped[key] = skipped.get(key, 0) + 1
            continue
        piece = _read_entity(entity, scale)
        tag = piece[0]
        if tag == 'counted':
            # Partial and tilted ellipses. A degenerate ellipse uses
            # the ``zero`` tag below, the same path as a zero-radius
            # circle or arc, and is counted in either mode.
            key = piece[1]
            reason = key[1]
            if strict:
                if reason == 'ellipse_unsupported':
                    raise DxfImportError(
                        f"DXF entity {kind} is not imported into a sketch.",
                        code='unsupported_entity',
                    )
                if reason == 'not_in_plane':
                    raise DxfImportError(
                        f"DXF entity {kind} does not lie in a constant-z plane.",
                        code='not_planar',
                    )
            skipped[key] = skipped.get(key, 0) + 1
            continue
        if tag == 'not_xy':
            if strict:
                raise DxfImportError(
                    f"DXF entity {kind} does not lie in a constant-z plane.",
                    code='not_planar',
                )
            key = piece[1]
            skipped[key] = skipped.get(key, 0) + 1
            continue
        if tag == 'zero':
            key = piece[1]
            skipped[key] = skipped.get(key, 0) + 1
            continue
        if tag != 'geom':
            if strict:
                raise DxfImportError(
                    f"DXF entity {kind} is not imported into a sketch.",
                    code='unsupported_entity',
                )
            key = (kind, '')
            skipped[key] = skipped.get(key, 0) + 1
            continue
        imported[kind] = imported.get(kind, 0) + 1
        if _polyline_drops_width(entity):
            widths_dropped += 1
        pending.append(piece[1])
        z_samples.append((kind, _world_z_mm(entity, scale)))

    sketch = Sketch(
        plane=plane,
        units=UnitSystem(length=mm, angle=degree),
        name=_sketch_name(path, name),
    )
    placed = _place(sketch, pending)
    if not placed:
        where = f" on layer {layer!r}" if layer else ''
        raise DxfImportError(
            f"DXF import produced no sketch geometry{where}.",
            code='empty',
        )

    flattened = _flattened_z(z_samples)
    distinct = _distinct_z(z_samples)
    if len(distinct) > 1:
        shown = ', '.join(repr(z) for z in distinct)
        warnings.warn(
            "DXF import flattened "
            f"{len(distinct)} distinct Z values into one sketch plane "
            f"({shown} mm).",
            DxfFlattenedZWarning,
            stacklevel=2,
        )
    report = ImportReport(
        imported=MappingProxyType(imported),
        skipped=MappingProxyType(skipped),
        unit_scale=scale,
        insunits=insunits,
        units=unit_name,
        widths_dropped=widths_dropped,
        flattened_z=flattened,
    )
    return sketch, report


def _read_doc(path):
    """Open ``path`` as DXF, or raise ``DxfImportError``.

    ezdxf raises ``OSError`` when the path is missing or the bytes are
    not a DXF file, and ``DXFError`` (including ``DXFStructureError``)
    when the structure is corrupt. A truncated file can also surface
    as ``StopIteration`` from the tag reader. Callers match ``code``,
    so those become ``unreadable`` and ``malformed``.
    """
    try:
        return ezdxf.readfile(str(path))
    except OSError as exc:
        raise DxfImportError(
            f"DXF file {path!s} could not be read.",
            code='unreadable',
        ) from exc
    except (DXFError, StopIteration) as exc:
        raise DxfImportError(
            f"DXF file {path!s} is malformed.",
            code='malformed',
        ) from exc


def _sketch_name(path, name) -> str:
    if name is not None:
        if not isinstance(name, str) or not name.strip():
            raise TypeError(
                "sketch_from_dxf(name=...) requires a non-empty string."
            )
        return name
    stem = Path(path).stem
    return stem or 'dxf'


def _header_insunits(doc) -> int | None:
    """The file's ``$INSUNITS``, or ``None`` when the header omits it.

    An in-memory ezdxf document defaults the variable to metres, but a
    file that does not contain it — R12, which does not write the
    variable — raises ``DXFKeyError`` on read. That absence is not
    metres. Code 0 (unitless) is returned as 0 so the caller must pass
    ``units=``.
    """
    try:
        raw = doc.header['$INSUNITS']
    except DXFKeyError:
        return None
    if raw is None:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _resolve_scale(insunits: int | None, units) -> tuple[str, float]:
    if units is not None:
        if not isinstance(units, str):
            raise TypeError(
                f"sketch_from_dxf(units=...) requires a unit name "
                f"('mm' or 'inch') or None, got {type(units).__name__}."
            )
        chosen = _UNIT_OVERRIDE.get(units.strip().casefold())
        if chosen is None:
            raise DxfUnitsRequired(
                f"DXF units {units!r} is not a known length. "
                f"Pass 'mm' or 'inch'.",
            )
        return chosen
    if insunits in _INSUNITS_TO_MM:
        return _INSUNITS_NAME[insunits], _INSUNITS_TO_MM[insunits]
    shown = 'missing' if insunits is None else str(insunits)
    raise DxfUnitsRequired(
        f"DXF $INSUNITS is {shown}, which has no millimetre scale. "
        f"Pass units='mm' or units='inch'.",
    )


def _layer_of(entity) -> str:
    layer = entity.dxf.layer
    return layer if isinstance(layer, str) else str(layer)


def _polyline_is_spatial(entity) -> bool:
    """3D polylines and polyfaces are not a sketch profile.

    Their ``dxftype()`` is still ``POLYLINE``. A 2D polyline is not
    spatial. LINE, ARC, CIRCLE, and LWPOLYLINE are not either.
    """
    if entity.dxftype() != 'POLYLINE':
        return False
    return bool(
        entity.is_3d_polyline
        or entity.is_polygon_mesh
        or entity.is_poly_face_mesh
    )


def _read_entity(entity, scale: float):
    """One supported entity, in millimetres.

    Returns ``('geom', payload)`` for a placeable entity,
    ``('not_xy', (dxftype, reason))`` when the entity is not planar,
    ``('zero', (dxftype, 'degenerate'))`` for a circle, arc, or ellipse
    with no radius, or ``('counted', (dxftype, reason))`` for a partial
    or tilted ellipse. A non-finite coordinate raises ``DxfImportError``
    code ``non_finite`` before any of those.
    """
    kind = entity.dxftype()
    _reject_non_finite(entity)
    # A degenerate ellipse uses the zero tag, same as a circle or arc.
    # Partial and tilted ellipses come back as counted skips.
    if kind == 'ELLIPSE':
        return _read_ellipse(entity, scale)
    not_xy = _not_in_xy(entity, scale)
    if not_xy is not None:
        return ('not_xy', not_xy)
    if kind == 'LINE':
        start = entity.dxf.start
        end = entity.dxf.end
        return ('geom', ('line', (
            (float(start.x) * scale, float(start.y) * scale),
            (float(end.x) * scale, float(end.y) * scale),
        )))
    if kind == 'CIRCLE':
        if float(entity.dxf.radius) <= 0.0:
            return ('zero', (kind, 'degenerate'))
        return ('geom', ('circle', _circle_mm(entity, scale)))
    if kind == 'ARC':
        if float(entity.dxf.radius) <= 0.0:
            return ('zero', (kind, 'degenerate'))
        return ('geom', ('arc', _arc_mm(entity, scale)))
    if kind == 'LWPOLYLINE':
        return ('geom', ('chain', _lwpolyline_mm(entity, scale)))
    if kind == 'POLYLINE':
        return ('geom', ('chain', _polyline_mm(entity, scale)))
    return ('skip', kind)


def _finite_number(value) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)


def _require_components(kind: str, *values) -> None:
    for value in values:
        if not _finite_number(value):
            raise DxfImportError(
                f"DXF entity {kind} has a non-finite coordinate.",
                code='non_finite',
            )


def _require_vec3(kind: str, vec) -> None:
    _require_components(kind, vec.x, vec.y, vec.z)


def _reject_non_finite(entity) -> None:
    """Refuse NaN or infinity on the coordinates this importer reads."""
    kind = entity.dxftype()
    if kind == 'LINE':
        _require_vec3(kind, entity.dxf.start)
        _require_vec3(kind, entity.dxf.end)
        return
    if kind in ('CIRCLE', 'ARC', 'ELLIPSE', 'LWPOLYLINE', 'POLYLINE'):
        extrusion = entity.dxf.extrusion
        _require_components(kind, extrusion.x, extrusion.y, extrusion.z)
    if kind == 'ELLIPSE':
        _require_vec3(kind, entity.dxf.center)
        _require_vec3(kind, entity.dxf.major_axis)
        _require_components(
            kind, entity.dxf.ratio, entity.dxf.start_param, entity.dxf.end_param,
        )
    if kind in ('CIRCLE', 'ARC'):
        _require_vec3(kind, entity.dxf.center)
        _require_components(kind, entity.dxf.radius)
    if kind == 'ARC':
        _require_components(kind, entity.dxf.start_angle, entity.dxf.end_angle)
    if kind == 'LWPOLYLINE':
        _require_components(kind, entity.dxf.elevation)
        for x, y, bulge in entity.get_points('xyb'):
            _require_components(kind, x, y, bulge)
    if kind == 'POLYLINE':
        for vertex in entity.vertices:
            _require_vec3(kind, vertex.dxf.location)
            _require_components(kind, vertex.dxf.bulge)


def _extrusion_is_pm_z(entity) -> bool:
    """True when the OCS normal is +Z or -Z, within ``_AXIS_TOL``.

    The vector is normalised first, so a non-unit ±Z still counts.
    A zero-length extrusion is not ±Z.
    """
    extrusion = entity.dxf.extrusion
    ex = float(extrusion.x)
    ey = float(extrusion.y)
    ez = float(extrusion.z)
    length = math.hypot(ex, ey, ez)
    if length == 0.0 or not math.isfinite(length):
        return False
    return abs(ex / length) <= _AXIS_TOL and abs(ey / length) <= _AXIS_TOL


def _not_in_xy(entity, scale: float) -> tuple[str, str] | None:
    """``(dxftype, reason)`` when the entity is not a constant-z plane.

    LINE is WCS, so only its endpoint z values matter. A span above
    ``_PLANAR_MM`` is mixed Z: ``(LINE, '3d')``. ARC, CIRCLE,
    LWPOLYLINE, and POLYLINE also require an extrusion parallel to Z;
    ``(0, 0, -1)`` is parallel and is kept. Anything else is
    ``(dxftype, 'not_in_plane')``. A 2D POLYLINE can still carry a
    different z on each vertex; that span, in WCS after the OCS
    transform, is mixed Z: ``(POLYLINE, '3d')``. ELLIPSE is not
    classified here.
    """
    kind = entity.dxftype()
    if kind == 'LINE':
        dz = (float(entity.dxf.end.z) - float(entity.dxf.start.z)) * scale
        if abs(dz) > _PLANAR_MM:
            return (kind, '3d')
        return None
    if not _extrusion_is_pm_z(entity):
        return (kind, 'not_in_plane')
    if kind == 'POLYLINE':
        ocs = _entity_ocs(entity)
        zs = []
        for vertex in entity.vertices:
            loc = vertex.dxf.location
            w = ocs.to_wcs((float(loc.x), float(loc.y), float(loc.z)))
            zs.append(float(w.z) * scale)
        if zs and (max(zs) - min(zs)) > _PLANAR_MM:
            return (kind, '3d')
    return None


def _world_z_mm(entity, scale: float) -> float:
    """World Z of one imported entity, in millimetres.

    LINE and ELLIPSE are already WCS, so their stored Z is scaled and
    not passed through OCS. ARC, CIRCLE, LWPOLYLINE, and 2D POLYLINE
    take Z from ``OCS.to_wcs`` and then scale it.
    """
    kind = entity.dxftype()
    if kind == 'LINE':
        return float(entity.dxf.start.z) * scale
    if kind == 'ELLIPSE':
        return float(entity.dxf.center.z) * scale
    if kind == 'LWPOLYLINE':
        ocs = _entity_ocs(entity)
        points = list(entity.get_points('xyb'))
        x, y = (points[0][0], points[0][1]) if points else (0.0, 0.0)
        w = ocs.to_wcs((float(x), float(y), float(entity.dxf.elevation)))
        return float(w.z) * scale
    if kind in ('CIRCLE', 'ARC'):
        ocs = _entity_ocs(entity)
        center = entity.dxf.center
        w = ocs.to_wcs((float(center.x), float(center.y), float(center.z)))
        return float(w.z) * scale
    if kind == 'POLYLINE' and entity.vertices:
        ocs = _entity_ocs(entity)
        loc = entity.vertices[0].dxf.location
        w = ocs.to_wcs((float(loc.x), float(loc.y), float(loc.z)))
        return float(w.z) * scale
    return 0.0


def _flattened_z(samples: list[tuple[str, float]]):
    """``(dxftype, count, z_mm)``, one row per type and Z plane."""
    groups: list[list] = []
    for kind, z_mm in samples:
        for group in groups:
            if group[0] == kind and abs(group[2] - z_mm) <= _PLANAR_MM:
                group[1] += 1
                break
        else:
            groups.append([kind, 1, z_mm])
    groups.sort(key=lambda group: (group[0], group[2]))
    return tuple((kind, count, z_mm) for kind, count, z_mm in groups)


def _distinct_z(samples: list[tuple[str, float]]) -> list[float]:
    """World Z values that are not the same plane, in first-seen order."""
    found: list[float] = []
    for _kind, z_mm in samples:
        if any(abs(z_mm - prior) <= _PLANAR_MM for prior in found):
            continue
        found.append(z_mm)
    return found


def _ellipse_is_full(entity) -> bool:
    """True when the parameter span is 2π within 1e-9 rad."""
    span = abs(float(entity.dxf.end_param) - float(entity.dxf.start_param))
    return abs(span - 2.0 * math.pi) <= 1e-9


def _read_ellipse(entity, scale: float):
    """A full in-plane ellipse, in WCS millimetres, or a skip.

    Centre and major axis are the DXF WCS values. They are not passed
    through OCS, so a −Z extrusion does not mirror the centre. A
    degenerate axis returns the ``zero`` tag. A partial ellipse and a
    tilted ellipse return ``counted``.
    """
    if not _extrusion_is_pm_z(entity):
        return ('counted', ('ELLIPSE', 'not_in_plane'))
    major = entity.dxf.major_axis
    mx, my, mz = float(major.x), float(major.y), float(major.z)
    length = math.hypot(mx, my, mz)
    ratio = float(entity.dxf.ratio)
    if length == 0.0 or ratio <= 0.0 or length * scale <= _MERGE_MM:
        # Same strict rule as a zero-radius circle or arc: the ``zero``
        # tag is counted in ``skipped`` and does not raise.
        return ('zero', ('ELLIPSE', 'degenerate'))
    if abs(mz) > _AXIS_TOL * length:
        return ('counted', ('ELLIPSE', 'not_in_plane'))
    if not _ellipse_is_full(entity):
        return ('counted', ('ELLIPSE', 'ellipse_unsupported'))
    center = entity.dxf.center
    semi_major = length * scale
    return ('geom', ('ellipse', (
        float(center.x) * scale,
        float(center.y) * scale,
        semi_major,
        ratio * semi_major,
        math.degrees(math.atan2(my, mx)),
    )))


def _polyline_drops_width(entity) -> bool:
    """True when a polyline carries a width the sketch does not store.

    The centreline is still imported. Constant width and per-vertex
    start/end widths both count. A width of 0 does not.
    """
    kind = entity.dxftype()
    if kind == 'LWPOLYLINE':
        if abs(float(entity.dxf.const_width)) > _WIDTH_TOL:
            return True
        for _x, _y, start_w, end_w, _bulge in entity.get_points('xyseb'):
            if abs(float(start_w)) > _WIDTH_TOL or abs(float(end_w)) > _WIDTH_TOL:
                return True
        return False
    if kind == 'POLYLINE':
        dxf = entity.dxf
        if (
            abs(float(dxf.default_start_width)) > _WIDTH_TOL
            or abs(float(dxf.default_end_width)) > _WIDTH_TOL
        ):
            return True
        for vertex in entity.vertices:
            if (
                abs(float(vertex.dxf.start_width)) > _WIDTH_TOL
                or abs(float(vertex.dxf.end_width)) > _WIDTH_TOL
            ):
                return True
    return False


def _entity_ocs(entity) -> OCS:
    extrusion = entity.dxf.extrusion
    return OCS((float(extrusion.x), float(extrusion.y), float(extrusion.z)))


def _xy_reverses(ocs: OCS) -> bool:
    """True when dropping WCS z mirrors the OCS xy plane.

    The arbitrary-axis basis is right-handed in 3D. Extrusion ``(0, 0,
    -1)`` is a half-turn about Y, so the xy projection ``(x, y) →
    (-x, y)`` reverses bulge and arc direction. A near-``+Z`` extrusion
    does not transform.
    """
    if not ocs.transform:
        return False
    ax = ocs.ux
    ay = ocs.uy
    return (ax.x * ay.y - ax.y * ay.x) < 0.0


def _to_wcs_xy(ocs: OCS, x: float, y: float, z: float) -> tuple[float, float]:
    w = ocs.to_wcs((x, y, z))
    return float(w.x), float(w.y)


def _circle_mm(entity, scale: float) -> tuple[float, float, float]:
    center = entity.dxf.center
    ocs = _entity_ocs(entity)
    cx, cy = _to_wcs_xy(
        ocs, float(center.x), float(center.y), float(center.z),
    )
    return cx * scale, cy * scale, float(entity.dxf.radius) * scale


def _arc_mm(entity, scale: float) -> tuple[float, float, float, float, float]:
    """Center, radius, start angle, sweep. Sweep follows the OCS arc.

    Three points — start, mid-sweep, end — are transformed to WCS.
    The sweep is the signed angle from start to end that passes
    through the mid point, so a mirrored extrusion stays clockwise
    when the OCS arc was counter-clockwise, and the start stays the
    DXF start angle's point.
    """
    center = entity.dxf.center
    radius = float(entity.dxf.radius)
    a0 = math.radians(float(entity.dxf.start_angle))
    a1 = math.radians(float(entity.dxf.end_angle))
    sweep = a1 - a0
    if sweep <= 1e-15:
        sweep += 2.0 * math.pi
    mid = a0 + sweep / 2.0
    ocs = _entity_ocs(entity)
    cz = float(center.z)

    def xy(angle: float) -> tuple[float, float]:
        return _to_wcs_xy(
            ocs,
            float(center.x) + radius * math.cos(angle),
            float(center.y) + radius * math.sin(angle),
            cz,
        )

    p0 = xy(a0)
    pm = xy(mid)
    p1 = xy(a1)
    cx, cy = _to_wcs_xy(ocs, float(center.x), float(center.y), cz)
    cx *= scale
    cy *= scale
    p0 = (p0[0] * scale, p0[1] * scale)
    pm = (pm[0] * scale, pm[1] * scale)
    p1 = (p1[0] * scale, p1[1] * scale)
    r_mm = math.hypot(p0[0] - cx, p0[1] - cy)
    start = math.atan2(p0[1] - cy, p0[0] - cx)
    mid_a = math.atan2(pm[1] - cy, pm[0] - cx)
    end_a = math.atan2(p1[1] - cy, p1[0] - cx)
    return cx, cy, r_mm, start, _sweep_through(start, mid_a, end_a)


def _sweep_through(start: float, mid: float, end: float) -> float:
    """Signed sweep from ``start`` to ``end`` that contains ``mid``."""
    def ccw(a: float, b: float) -> float:
        return (b - a) % (2.0 * math.pi)

    to_end = ccw(start, end)
    to_mid = ccw(start, mid)
    if to_end <= 1e-15:
        return 2.0 * math.pi
    if to_mid <= to_end + 1e-9:
        return to_end
    return to_end - 2.0 * math.pi


def _lwpolyline_mm(entity, scale: float) -> tuple:
    ocs = _entity_ocs(entity)
    elevation = float(entity.dxf.elevation)
    reverse = _xy_reverses(ocs)
    verts = []
    for x, y, bulge in entity.get_points('xyb'):
        wx, wy = _to_wcs_xy(ocs, float(x), float(y), elevation)
        b = -float(bulge) if reverse else float(bulge)
        verts.append((wx * scale, wy * scale, b))
    return verts, bool(entity.closed)


def _polyline_mm(entity, scale: float) -> tuple:
    ocs = _entity_ocs(entity)
    reverse = _xy_reverses(ocs)
    verts = []
    for vertex in entity.vertices:
        loc = vertex.dxf.location
        wx, wy = _to_wcs_xy(
            ocs, float(loc.x), float(loc.y), float(loc.z),
        )
        bulge = float(vertex.dxf.bulge)
        if reverse:
            bulge = -bulge
        verts.append((wx * scale, wy * scale, bulge))
    return verts, bool(entity.is_closed)


def _place(sketch: Sketch, pending: list) -> bool:
    table = _PointTable(sketch)
    placed = False
    for kind, payload in pending:
        if kind == 'line':
            (x1, y1), (x2, y2) = payload
            placed = _add_line(sketch, table, x1, y1, x2, y2) or placed
        elif kind == 'circle':
            cx, cy, radius = payload
            placed = _add_circle(sketch, table, cx, cy, radius) or placed
        elif kind == 'arc':
            cx, cy, radius, start, sweep = payload
            placed = _add_arc(
                sketch, table, cx, cy, radius, start, sweep,
            ) or placed
        elif kind == 'ellipse':
            cx, cy, semi_a, semi_b, angle_deg = payload
            sketch.ellipse(
                table.get(cx, cy),
                semi_a * mm,
                semi_b * mm,
                angle_deg,
            )
            placed = True
        elif kind == 'chain':
            verts, closed = payload
            placed = _add_chain(sketch, table, verts, closed) or placed
    return placed


def _add_chain(sketch, table, verts, closed: bool) -> bool:
    if len(verts) >= 2 and _near(verts[0][0], verts[0][1],
                                 verts[-1][0], verts[-1][1]):
        # A repeated closing vertex is the same corner, not a new one.
        # The bulge that closes the loop sits on the vertex before it.
        verts = list(verts[:-1])
        closed = True
    n = len(verts)
    count = n if closed else n - 1
    if n < 2 or count < 1:
        return False
    placed = False
    for i in range(count):
        x1, y1, bulge = verts[i]
        x2, y2, _ignored = verts[(i + 1) % n]
        if _bulge_is_line(x1, y1, x2, y2, bulge):
            placed = _add_line(sketch, table, x1, y1, x2, y2) or placed
        else:
            placed = _add_bulge(sketch, table, x1, y1, x2, y2, bulge) or placed
    return placed


def _add_line(sketch, table, x1, y1, x2, y2) -> bool:
    if _near(x1, y1, x2, y2):
        return False
    start = table.get(x1, y1)
    end = table.get(x2, y2)
    if start is end:
        return False
    sketch.line(start, end)
    return True


def _add_circle(sketch, table, cx, cy, radius) -> bool:
    if radius <= _MERGE_MM:
        return False
    sketch.circle(table.get(cx, cy), radius * mm)
    return True


def _add_arc(sketch, table, cx, cy, radius, start, sweep) -> bool:
    if radius <= _MERGE_MM or abs(sweep) <= 1e-15:
        return False
    sketch.arc(
        table.get(cx, cy),
        radius * mm,
        start * radian,
        sweep * radian,
    )
    return True


def _bulge_is_line(x1, y1, x2, y2, bulge) -> bool:
    """True when a bulge segment is a line at the point-merge tolerance.

    A bulge below ``_LINE_BULGE`` is the DXF straight code. The sagitta
    ``|bulge|·chord/2`` is how far the arc leaves the chord. At or under
    ``_MERGE_MM`` that departure is the same point the table would merge,
    so the segment is a line.
    """
    if abs(bulge) < _LINE_BULGE:
        return True
    chord = math.hypot(x2 - x1, y2 - y1)
    return abs(bulge) * chord / 2.0 <= _MERGE_MM


def _add_bulge(sketch, table, x1, y1, x2, y2, bulge) -> bool:
    if _bulge_is_line(x1, y1, x2, y2, bulge):
        return _add_line(sketch, table, x1, y1, x2, y2)
    arc = _bulge_arc(x1, y1, x2, y2, bulge)
    if arc is None:
        return _add_line(sketch, table, x1, y1, x2, y2)
    cx, cy, radius, start, sweep = arc
    return _add_arc(sketch, table, cx, cy, radius, start, sweep)


def _bulge_arc(x1, y1, x2, y2, bulge):
    """Arc from ``(x1, y1)`` sweeping ``4·atan(bulge)``.

    The center formula is the standard bulge conversion (chord angle
    plus ``π/2 − 2·atan(bulge)``, radius
    ``chord·(1+bulge²)/(4·bulge)``). The start angle is the angle of
    the first vertex, and the sweep is left signed. A negative bulge
    is not rewritten into a counter-clockwise arc.
    """
    dx = x2 - x1
    dy = y2 - y1
    chord = math.hypot(dx, dy)
    if chord <= _MERGE_MM or abs(bulge) < _LINE_BULGE:
        return None
    sweep = 4.0 * math.atan(bulge)
    radius_signed = chord * (1.0 + bulge * bulge) / (4.0 * bulge)
    direction = math.atan2(dy, dx) + (math.pi / 2.0 - math.atan(bulge) * 2.0)
    cx = x1 + math.cos(direction) * radius_signed
    cy = y1 + math.sin(direction) * radius_signed
    radius = abs(radius_signed)
    start = math.atan2(y1 - cy, x1 - cx)
    return cx, cy, radius, start, sweep


def _near(x1, y1, x2, y2) -> bool:
    dx = x1 - x2
    dy = y1 - y2
    return dx * dx + dy * dy <= _MERGE_MM * _MERGE_MM


class _PointTable:
    """Sketch points keyed by millimetre position, within ``_MERGE_MM``.

    The sketch origin is the point at ``(0, 0)``, so a corner on the
    origin reuses it instead of growing a second point on top of it.

    Cells are ``_MERGE_MM`` on a side. A point within the tolerance of
    a query lies in the query cell or one of the eight neighbours, so
    lookup reads that 3×3 block instead of every point. When two stored
    points both fall inside the tolerance, the earlier one wins, the
    same point a linear scan would have returned.
    """

    def __init__(self, sketch: Sketch):
        self._sketch = sketch
        self._cells: dict[tuple[int, int], list] = {}
        self._seq = 0
        self._store(0.0, 0.0, sketch.origin)

    def _cell(self, x_mm: float, y_mm: float) -> tuple[int, int]:
        inv = 1.0 / _MERGE_MM
        return math.floor(x_mm * inv), math.floor(y_mm * inv)

    def _store(self, x_mm: float, y_mm: float, point) -> None:
        cell = self._cell(x_mm, y_mm)
        self._cells.setdefault(cell, []).append((self._seq, x_mm, y_mm, point))
        self._seq += 1

    def get(self, x_mm: float, y_mm: float):
        limit = _MERGE_MM * _MERGE_MM
        ix, iy = self._cell(x_mm, y_mm)
        found = None
        found_seq = None
        for cx in (ix - 1, ix, ix + 1):
            for cy in (iy - 1, iy, iy + 1):
                for seq, px, py, point in self._cells.get((cx, cy), ()):
                    dx = px - x_mm
                    dy = py - y_mm
                    if dx * dx + dy * dy <= limit and (
                        found_seq is None or seq < found_seq
                    ):
                        found = point
                        found_seq = seq
        if found is not None:
            return found
        point = self._sketch.point(x_mm * mm, y_mm * mm)
        self._store(x_mm, y_mm, point)
        return point
