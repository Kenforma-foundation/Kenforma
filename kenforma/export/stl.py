"""
kenforma.export.stl
===================
Watertight per body STL mesh export via pythonocc-core.

The file's coordinates are millimetres. STL has no unit field, and
the solids ``FeatureEvaluator`` builds are already millimetres (the
evaluator scales SI metres by 1000). A 10 mm cube is written with
coordinates of 10, not 0.01 and not an inch value. The ASCII
``solid`` name and the 80-byte binary header both contain
``units=mm`` so other tools can see that.

Mesh
----
``BRepMesh_IncrementalMesh`` meshes at a stated linear deflection
(absolute millimetres, ``isRelative=False``) and a stated angular
deflection (radians). ``StlAPI_Writer`` writes the file. OCC's
relative flag is a fraction of each edge, which is not the rule
used here.

A triangle whose three vertices are not distinct is dropped from
the triangulation before the writer runs. Sphere poles and cone
apices otherwise write ``[P, apex, apex]``, and the edge P–apex
then has four uses.

When ``deflection`` is omitted, the linear deflection is 0.001 times
the axis-aligned bounding-box diagonal of the solids being written,
in millimetres. A 10 mm cube has diagonal ``10 * sqrt(3)`` mm, so
that default is ``0.01 * sqrt(3)`` mm. One number is used for every
body in the file, measured after instance transforms.

``angular_deflection`` is radians. When omitted it is 0.5, the
angular default this codebase already uses for
``BRepMesh_IncrementalMesh``.

``binary=True`` writes a binary STL (float32). ``binary=False``
writes ASCII via RWStl ``% 12e``, about 1e-7 relative, not a
float32 round-trip. Shared vertices still round the same way, so
watertightness is unchanged.

Multi-body
----------
A part whose evaluator returns one solid is one body. A part whose
evaluator returns a compound (a native solid plus imported bodies,
which are compounded and not fused) is exploded into solids. An
assembly is one STL: each instance's part is evaluated in its local
frame, then ``BRepBuilderAPI_Transform`` applies
``PartInstance.transform``. That matrix is SI metres; the
translation is scaled to millimetres, the same conversion
``kenforma.assembly.clash`` uses. Each solid is copied before it is
meshed, so a cached B-rep is not triangulated in place.

Watertight per body. Every solid is meshed on its own. On a
2-manifold solid each edge is shared by two triangles. A B-rep edge
that already belongs to more than two faces is written that way:
the file matches the solid, and this module does not move the
geometry to hide it. ``spur_gear`` is the shipped case, where the
keyway is tangent to the bore at the cylinder seam.
``gearbox_flange`` has one B-rep edge on four faces;
``castle_dice_tower`` has six B-rep edges on three faces. Bodies
that do not touch stay separate in the combined file. Touching
bodies (``bolt_stack``, ``engine_mount``) share edges across solids
in the combined file; each solid alone is an exact 2-manifold.

Refusals
--------
These messages are the whole text of the exception. They do not
wrap an ImportError traceback.

``STL export requires pythonocc-core.``

``STL export refuses an empty or failed-build part.``

``STL export refuses a non-positive or non-finite deflection.``

``STL export refuses a face without a triangulation.``

``STL export refuses a BRepCheck-invalid or negative-volume solid.``

``STL export refuses a written file that does not match the kept mesh.``

A kernel ``FeatureBuildError`` is refused with that sentence, not
the empty-or-failed stand-in.

An ITAR or CLASSIFIED part is refused with ``ITARViolationError``
unless ``allow_itar=True``, the same gate as STEP. STL must not be
a way around it.

Entry point
-----------
``export_stl(part, path, deflection=None, angular_deflection=None, binary=True)``
is the function, matching ``export_step(part, path)``. There is no
``Part.export_stl``. The runner has no export subcommand (its
commands are check, run, draw, autodim, pull, and tour), so STL is
not added there. The File menu is a later UI change and is not in
this module.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from pathlib import Path

from kenforma.export.step import (
    ExportError,
    ExportUnavailableError,
    FeatureBuildError,
    ITARViolationError,
)

#: Coordinates in the STL file. STL itself does not record a unit.
STL_UNITS = 'millimetres'

#: Written into the ASCII solid name and the 80-byte binary header.
STL_HEADER = 'units=mm'

#: Default linear deflection, as a fraction of the axis-aligned
#: bounding-box diagonal. 0.001 is one thousandth of that diagonal.
STL_DEFLECTION_OF_DIAGONAL = 0.001

#: Radians. The same angular default ``step_tessellate`` passes to
#: ``BRepMesh_IncrementalMesh``.
DEFAULT_ANGULAR_DEFLECTION_RAD = 0.5

NO_OCC_SENTENCE = 'STL export requires pythonocc-core.'

EMPTY_OR_FAILED_SENTENCE = (
    'STL export refuses an empty or failed-build part.'
)

BAD_DEFLECTION_SENTENCE = (
    'STL export refuses a non-positive or non-finite deflection.'
)

NULL_TRIANGULATION_SENTENCE = (
    'STL export refuses a face without a triangulation.'
)

INVALID_SOLID_SENTENCE = (
    'STL export refuses a BRepCheck-invalid or negative-volume solid.'
)

COUNT_MISMATCH_SENTENCE = (
    'STL export refuses a written file that does not match the kept mesh.'
)

_WRITE_FAILED = 'STL export could not write the file.'


@dataclass
class StlExportResult:
    """A written STL file.

    ``units`` is always ``millimetres``. ``deflection_mm`` is the
    absolute linear deflection the mesher used, whether the caller
    passed it or it was taken from the bounding-box diagonal.
    Watertight per body.
    """

    path: Path
    n_triangles: int
    n_solids: int
    binary: bool
    deflection_mm: float
    angular_deflection_rad: float
    file_size_bytes: int
    units: str = STL_UNITS


def export_stl(
    part,
    path,
    deflection=None,
    angular_deflection=None,
    binary=True,
    allow_itar=False,
) -> StlExportResult:
    """Write ``part`` (or an assembly) to an STL file.

    Watertight per body. One deflection is used for every
    solid in the file.

    Parameters
    ----------
    part : Part or Assembly
        A part, or an assembly of parts. An assembly is one file;
        each instance transform is applied.
    path : str or Path
        Destination. The parent directory must exist.
    deflection : float or length Quantity, optional
        Linear deflection in millimetres, or a length Quantity
        converted to millimetres. Omitted means
        ``STL_DEFLECTION_OF_DIAGONAL`` times the bounding-box
        diagonal. Must be finite and positive.
    angular_deflection : float or angle Quantity, optional
        Radians, or an angle Quantity converted to radians.
        Omitted means 0.5 radians. Must be finite and positive.
    binary : bool
        True writes binary STL. False writes ASCII.
    allow_itar : bool
        Required to write an ITAR or CLASSIFIED part.

    Returns
    -------
    StlExportResult
    """
    path = Path(path)
    linear = _deflection_mm(deflection)
    angular = _angular_rad(angular_deflection)
    _refuse_itar(part, allow_itar=allow_itar)
    if not _has_anything_to_build(part):
        raise ExportError(EMPTY_OR_FAILED_SENTENCE)
    if not _occ_available():
        raise ExportUnavailableError(NO_OCC_SENTENCE)
    parent = path.parent
    if str(parent) not in ('', '.') and not parent.is_dir():
        raise ExportError(_WRITE_FAILED)

    try:
        solids = _solids_from_model(part)
    except (ExportError, ExportUnavailableError, ITARViolationError):
        raise
    except FeatureBuildError as exc:
        raise ExportError(str(exc)) from None
    except Exception:
        raise ExportError(EMPTY_OR_FAILED_SENTENCE) from None
    if not solids:
        raise ExportError(EMPTY_OR_FAILED_SENTENCE)

    if linear is None:
        linear = STL_DEFLECTION_OF_DIAGONAL * _diagonal_mm(solids)
        if not math.isfinite(linear) or linear <= 0.0:
            raise ExportError(EMPTY_OR_FAILED_SENTENCE)

    try:
        meshed = []
        for solid in solids:
            copied = _copy(solid)
            _require_valid_solid(copied)
            meshed.append(_mesh(copied, linear, angular))
        n_kept = 0
        for shape in meshed:
            n_kept += _drop_collapsed_triangles(shape)
    except (ExportError, ExportUnavailableError, ITARViolationError):
        raise
    except FeatureBuildError as exc:
        raise ExportError(str(exc)) from None
    except Exception:
        raise ExportError(EMPTY_OR_FAILED_SENTENCE) from None
    if n_kept <= 0:
        raise ExportError(EMPTY_OR_FAILED_SENTENCE)

    try:
        _write_with_stlapi(_as_one_shape(meshed), path, binary=bool(binary))
        _stamp_units_header(path, binary=bool(binary))
    except (ExportError, ExportUnavailableError, ITARViolationError):
        raise
    except OSError:
        raise ExportError(_WRITE_FAILED) from None
    except Exception:
        raise ExportError(_WRITE_FAILED) from None
    size = path.stat().st_size if path.is_file() else 0
    if size <= 0:
        raise ExportError(_WRITE_FAILED)
    n_triangles = _count_written_triangles(path, binary=bool(binary))
    if n_triangles != n_kept:
        raise ExportError(COUNT_MISMATCH_SENTENCE)
    return StlExportResult(
        path=path,
        n_triangles=n_triangles,
        n_solids=len(meshed),
        binary=bool(binary),
        deflection_mm=float(linear),
        angular_deflection_rad=float(angular),
        file_size_bytes=size,
        units=STL_UNITS,
    )


def _occ_available() -> bool:
    try:
        import OCC.Core.TopoDS  # noqa: F401
    except ImportError:
        return False
    return True


def _deflection_mm(value):
    """Absolute millimetres, or None when the caller wants the default."""
    if value is None:
        return None
    return _positive_finite(_as_mm(value))


def _angular_rad(value) -> float:
    if value is None:
        return DEFAULT_ANGULAR_DEFLECTION_RAD
    return _positive_finite(_as_radians(value))


def _positive_finite(number: float) -> float:
    if not math.isfinite(number) or number <= 0.0:
        raise ExportError(BAD_DEFLECTION_SENTENCE)
    return number


def _as_mm(value) -> float:
    if _is_quantity(value):
        try:
            from kenforma.units import mm as millimetre
            return float(value.to(millimetre).magnitude)
        except Exception:
            raise ExportError(BAD_DEFLECTION_SENTENCE) from None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ExportError(BAD_DEFLECTION_SENTENCE) from None


def _as_radians(value) -> float:
    if _is_quantity(value):
        try:
            from kenforma.units import radian
            return float(value.to(radian).magnitude)
        except Exception:
            raise ExportError(BAD_DEFLECTION_SENTENCE) from None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ExportError(BAD_DEFLECTION_SENTENCE) from None


def _is_quantity(value) -> bool:
    return getattr(value, 'magnitude', None) is not None and (
        getattr(value, 'units', None) is not None
    )


def _refuse_itar(model, *, allow_itar: bool) -> None:
    if allow_itar:
        return
    from kenforma.runner import Classification
    level = getattr(model, 'classification_level', None)
    if level is None:
        level = getattr(model, 'classification', None)
    if level in (Classification.ITAR, Classification.CLASSIFIED):
        name = getattr(model, 'name', None) or 'part'
        value = getattr(level, 'value', level)
        raise ITARViolationError(
            f"Part '{name}' is {value}. "
            f"Set allow_itar=True to override."
        )


def _is_assembly(model) -> bool:
    return (
        hasattr(model, 'instances')
        and hasattr(model, 'n_instances')
        and not hasattr(model, '_features')
    )


def _has_anything_to_build(model) -> bool:
    from kenforma.assembly.subassembly import iter_world_leaves
    from kenforma.part.active import has_active_solid
    if _is_assembly(model):
        return any(
            not bool(getattr(inst, 'suppressed', False))
            and getattr(inst, 'part', None) is not None
            and has_active_solid(inst.part)
            for inst in iter_world_leaves(model)
        )
    return has_active_solid(model)


def _solids_from_model(model) -> list:
    """Solids in millimetres, instance transforms already applied.

    Plain-tier tests replace this when they need a failed build
    without pythonocc-core. Parts inside unsuppressed subassemblies
    are placed too, at their world transforms.
    """
    from kenforma.assembly.subassembly import iter_world_leaves

    if _is_assembly(model):
        placed = []
        for inst in iter_world_leaves(model):
            if bool(getattr(inst, 'suppressed', False)):
                continue
            part = getattr(inst, 'part', None)
            if part is None or not _has_anything_to_build(part):
                continue
            solids = _part_solids(part)
            if not solids:
                raise ExportError(EMPTY_OR_FAILED_SENTENCE)
            for solid in solids:
                placed.append(_transformed(solid, inst.transform))
        return placed
    return _part_solids(model)


def _part_solids(part) -> list:
    from kenforma.export.step import FeatureEvaluator
    from kenforma.geometry.brep_cache import install

    install()
    try:
        # Default posed=True: STL honours Part.set_pose, same as STEP.
        _compound, shapes = FeatureEvaluator(part).evaluate()
    except ExportUnavailableError:
        raise ExportUnavailableError(NO_OCC_SENTENCE) from None
    except FeatureBuildError as exc:
        raise ExportError(str(exc)) from None
    except Exception:
        raise ExportError(EMPTY_OR_FAILED_SENTENCE) from None
    solids = []
    for shape in shapes:
        solids.extend(_solids_in(shape))
    return solids


def _solids_in(shape) -> list:
    from OCC.Core.TopAbs import TopAbs_COMPOUND, TopAbs_COMPSOLID, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    if shape is None or shape.IsNull():
        return []
    kind = shape.ShapeType()
    if kind == TopAbs_SOLID:
        return [shape]
    if kind not in (TopAbs_COMPOUND, TopAbs_COMPSOLID):
        return []
    found = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        found.append(explorer.Current())
        explorer.Next()
    return found


def _transformed(solid, transform):
    """Copy ``solid`` into the instance frame, in millimetres."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Trsf

    moved = _transform_mm(transform)
    trsf = gp_Trsf()
    trsf.SetValues(
        moved[0][0], moved[0][1], moved[0][2], moved[0][3],
        moved[1][0], moved[1][1], moved[1][2], moved[1][3],
        moved[2][0], moved[2][1], moved[2][2], moved[2][3],
    )
    placed = BRepBuilderAPI_Transform(solid, trsf, True)
    if hasattr(placed, 'IsDone') and not placed.IsDone():
        raise ExportError(EMPTY_OR_FAILED_SENTENCE)
    return placed.Shape()


def _transform_mm(transform) -> list:
    """4×4 with translation converted from SI metres to millimetres.

    Rotation is dimensionless. ``PartInstance.transform`` stores
    metres; the mesher sees millimetres.
    """
    return [
        [
            float(transform[row][0]),
            float(transform[row][1]),
            float(transform[row][2]),
            float(transform[row][3]) * 1000.0 if row < 3
            else float(transform[row][3]),
        ]
        for row in range(4)
    ]


def _copy(shape):
    from kenforma.geometry.brep_cache import copy_solid
    return copy_solid(shape)


def _mesh(shape, deflection_mm: float, angular_rad: float):
    from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh

    # False: deflection_mm is millimetres, not a fraction of the edge.
    mesher = BRepMesh_IncrementalMesh(
        shape, float(deflection_mm), False, float(angular_rad), False,
    )
    if hasattr(mesher, 'Perform'):
        mesher.Perform()
    if hasattr(mesher, 'IsDone') and not mesher.IsDone():
        raise ExportError(EMPTY_OR_FAILED_SENTENCE)
    return shape


def _require_valid_solid(shape) -> None:
    """Refuse a BRepCheck-invalid or negative-volume solid."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    try:
        analyzer = BRepCheck_Analyzer(shape)
        valid = bool(analyzer.IsValid())
    except Exception:
        raise ExportError(INVALID_SOLID_SENTENCE) from None
    if not valid:
        raise ExportError(INVALID_SOLID_SENTENCE)
    props = GProp_GProps()
    try:
        brepgprop.VolumeProperties(shape, props)
        volume = float(props.Mass())
    except Exception:
        raise ExportError(INVALID_SOLID_SENTENCE) from None
    if not math.isfinite(volume) or volume <= 0.0:
        raise ExportError(INVALID_SOLID_SENTENCE)


def _diagonal_mm(shapes) -> float:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    for shape in shapes:
        brepbndlib.Add(shape, box)
    if box.IsVoid():
        return 0.0
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return math.sqrt(
        (xmax - xmin) ** 2
        + (ymax - ymin) ** 2
        + (zmax - zmin) ** 2
    )


def _f32(value: float) -> float:
    """The float32 that binary STL will store."""
    return struct.unpack('<f', struct.pack('<f', float(value)))[0]


def _triangle_has_three_vertices(a, b, c) -> bool:
    """True when the three vertices are distinct.

    Disable this filter in a mutation test: a sphere pole or cone
    apex then writes ``[P, apex, apex]``.
    """
    return a != b and b != c and a != c


def _face_triangulation(face):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopLoc import TopLoc_Location

    location = TopLoc_Location()
    triangulation = BRep_Tool.Triangulation(face, location)
    if triangulation is None:
        return None, location
    is_null = getattr(triangulation, 'IsNull', None)
    if is_null is not None and is_null():
        return None, location
    return triangulation, location


def _triangulation_node(triangulation, index: int):
    """One mesh node. pythonocc 7.6+ uses ``Node``; older wraps ``Nodes``."""
    if hasattr(triangulation, 'Node'):
        try:
            return triangulation.Node(index)
        except Exception:
            pass
    nodes = triangulation.Nodes() if hasattr(triangulation, 'Nodes') else None
    if nodes is None:
        return None
    if hasattr(nodes, 'Value'):
        return nodes.Value(index)
    return nodes[index]


def _triangulation_triangles(triangulation):
    """0-based node index triples."""
    n_tris = int(triangulation.NbTriangles())
    for i in range(1, n_tris + 1):
        triangle = triangulation.Triangle(i)
        if hasattr(triangle, 'Get'):
            n1, n2, n3 = triangle.Get()
        else:
            n1, n2, n3 = triangle.Value(1), triangle.Value(2), triangle.Value(3)
        yield (int(n1) - 1, int(n2) - 1, int(n3) - 1)


def _nodes_mm(triangulation, transform) -> list:
    n_nodes = int(triangulation.NbNodes())
    identity = (
        transform.IsIdentity() if hasattr(transform, 'IsIdentity') else False
    )
    nodes = []
    for i in range(1, n_nodes + 1):
        point = _triangulation_node(triangulation, i)
        if point is None:
            return []
        if not identity:
            point = point.Transformed(transform)
        nodes.append((
            _f32(point.X()),
            _f32(point.Y()),
            _f32(point.Z()),
        ))
    return nodes


def _as_one_shape(shapes):
    """One shape for ``StlAPI_Writer``. A single solid is returned as is."""
    if len(shapes) == 1:
        return shapes[0]
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    return compound


def _drop_collapsed_triangles(shape) -> int:
    """Drop degenerate triangles so ``StlAPI_Writer`` cannot write them.

    A face with a null triangulation is a refusal, not a skip. Winding
    is left to the writer (it honours ``TopAbs_REVERSED``). Returns the
    number of triangles kept.
    """
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    kept_total = 0
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = topods.Face(explorer.Current())
        triangulation, location = _face_triangulation(face)
        if triangulation is None:
            raise ExportError(NULL_TRIANGULATION_SENTENCE)
        transform = location.Transformation()
        nodes = _nodes_mm(triangulation, transform)
        if not nodes:
            raise ExportError(NULL_TRIANGULATION_SENTENCE)
        kept = []
        for i1, i2, i3 in _triangulation_triangles(triangulation):
            if i1 == i2 or i2 == i3 or i1 == i3:
                continue
            a, b, c = nodes[i1], nodes[i2], nodes[i3]
            if not _triangle_has_three_vertices(a, b, c):
                continue
            kept.append((i1 + 1, i2 + 1, i3 + 1))
        if not kept:
            # Clean is intentional: all-collapsed face; StlAPI may warn.
            breptools.Clean(face)
        elif len(kept) != int(triangulation.NbTriangles()):
            _replace_face_triangulation(face, triangulation, kept)
        kept_total += len(kept)
        explorer.Next()
    return kept_total


def _replace_face_triangulation(face, old, kept_1based) -> None:
    """Put ``kept_1based`` triangles back on ``face`` with the same nodes."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.Poly import Poly_Triangle, Poly_Triangulation

    n_nodes = int(old.NbNodes())
    n_tris = len(kept_1based)
    new = None
    try:
        candidate = Poly_Triangulation(n_nodes, n_tris, False)
        for i in range(1, n_nodes + 1):
            point = _triangulation_node(old, i)
            if point is None:
                raise ExportError(NULL_TRIANGULATION_SENTENCE)
            candidate.SetNode(i, point)
        for i, triple in enumerate(kept_1based, 1):
            candidate.SetTriangle(i, Poly_Triangle(*triple))
        new = candidate
    except ExportError:
        raise
    except Exception:
        new = None
    if new is None:
        from OCC.Core.Poly import Poly_Array1OfTriangle
        from OCC.Core.TColgp import TColgp_Array1OfPnt

        nodes = TColgp_Array1OfPnt(1, n_nodes)
        for i in range(1, n_nodes + 1):
            point = _triangulation_node(old, i)
            if point is None:
                raise ExportError(NULL_TRIANGULATION_SENTENCE)
            nodes.SetValue(i, point)
        triangles = Poly_Array1OfTriangle(1, n_tris)
        for i, triple in enumerate(kept_1based, 1):
            triangles.SetValue(i, Poly_Triangle(*triple))
        new = Poly_Triangulation(nodes, triangles)
    BRep_Builder().UpdateFace(face, new)


def _write_with_stlapi(shape, path: Path, *, binary: bool) -> None:
    """Write ``shape`` with ``StlAPI_Writer``. The mesh must already exist."""
    from OCC.Core.StlAPI import StlAPI_Writer

    writer = StlAPI_Writer()
    writer.SetASCIIMode(not binary)
    dest = str(Path(path).resolve())
    ok = writer.Write(shape, dest)
    if ok is False:
        raise ExportError(_WRITE_FAILED)
    if not path.is_file() or path.stat().st_size == 0:
        raise ExportError(_WRITE_FAILED)


def _stamp_units_header(path: Path, *, binary: bool) -> None:
    """Keep the ``units=mm`` pin that 17b already shipped."""
    try:
        data = path.read_bytes()
    except OSError:
        raise ExportError(_WRITE_FAILED) from None
    if binary:
        if len(data) < 84:
            raise ExportError(_WRITE_FAILED)
        header = STL_HEADER.encode('ascii').ljust(80, b' ')
        try:
            path.write_bytes(header + data[80:])
        except OSError:
            raise ExportError(_WRITE_FAILED) from None
        return
    try:
        text = data.decode('ascii')
    except UnicodeDecodeError:
        raise ExportError(_WRITE_FAILED) from None
    lines = text.splitlines()
    if not lines:
        raise ExportError(_WRITE_FAILED)
    for i, line in enumerate(lines):
        if line.strip():
            if line.strip().lower().startswith('solid'):
                lines[i] = f'solid {STL_HEADER}'
            break
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip():
            if lines[i].strip().lower().startswith('endsolid'):
                lines[i] = f'endsolid {STL_HEADER}'
            break
    try:
        path.write_bytes(('\n'.join(lines) + '\n').encode('ascii'))
    except OSError:
        raise ExportError(_WRITE_FAILED) from None


def _count_written_triangles(path: Path, *, binary: bool) -> int:
    try:
        data = path.read_bytes()
    except OSError:
        raise ExportError(_WRITE_FAILED) from None
    if binary:
        if len(data) < 84:
            raise ExportError(_WRITE_FAILED)
        return int(struct.unpack_from('<I', data, 80)[0])
    return sum(
        1
        for line in data.decode('ascii', errors='replace').splitlines()
        if line.strip().lower().startswith('endfacet')
    )
