"""Study mesh of one Kenforma solid — not a mesher product.

``StudyMesh(solid, size, order=2, boundaries)`` tetrahedralizes the
part's OpenCASCADE solid with gmsh (second-order nodes on the B-rep
when ``order`` is 2) and stamps each requested face alias as a named
sideset.

Format choice
-------------
The file is **Gmsh 2.2 ASCII (``.msh``)**, consumed by MOOSE
``FileMeshGenerator``. That is the format the hand-written decks under
``fem/`` already read (lifting eye, expansion loop). Exodus is the
*result* format VisIt opens after a solve, not the study-mesh input.
Writing Exodus from Python would add a netCDF / libexodus dependency
this study does not need. libMesh's GmshIO remaps type-11 TET10 from
Gmsh node order with ``{0,1,2,3,4,5,6,7,9,8}``.

OCC 8 only. gmsh is required. A missing gmsh module is a hard
fail; this module does not keep a second tet-fill path.

The shape ``FeatureEvaluator`` builds is in millimetres. The written
mesh is in metres, which is what those decks already speak.
"""

from __future__ import annotations

import math
import re
import tempfile
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from kenforma.fem.contract import (
    GMSH_MISSING,
    GMSH_QUALITY_MISSING,
    INVALID_BREP,
    MIN_SICN,
    NOT_A_SOLID,
    empty_sideset,
    face_match_failed,
    missing_face,
    not_one_solid,
    occ_version_refused,
    quality_below_floor,
    sideset_area_mismatch,
)
from kenforma.geometry import FaceNotActiveError
from kenforma.units import mm

_SOLID_KINDS = frozenset({
    'extrude', 'revolve', 'loft', 'sweep',
    'union', 'difference', 'intersection',
    'import_step',
})


# OCC builds in millimetres. MOOSE reads metres.
_MM_TO_M = 0.001
_MM2_TO_M2 = 1.0e-6

#: gmsh's bundled OCCT GProp on B-spline faces can differ from
#: ours by more than 1e-6. One tolerance for the 1:1 face matcher
#: and the group-area gate.
_OCC_AREA_REL_TOL = 1.0e-4

_PHYSICAL_NAME = re.compile(r'(\d+)\s+(\d+)\s+"([^"]*)"')

#: gmsh.initialize / finalize is process-global. One lock, and only
#: the caller that started the session finalizes it.
_GMSH_LOCK = threading.Lock()


@dataclass
class BoundFace:
    name: str
    identifier: str
    occ_faces: tuple
    area_m2: float


@dataclass
class Prepared:
    shape: object
    solids: tuple
    groups: tuple
    areas: dict
    default_mesh_size: float


@dataclass
class StudyMeshReport:
    """What ``StudyMesh.write`` leaves on disk."""

    path: Path
    format: str
    order: int
    size_m: float
    n_nodes: int
    n_volume: int
    sidesets: dict = field(default_factory=dict)
    min_sicn: float = 0.0
    min_scaled_jacobian: float = 0.0


class StudyMesh:
    """A study mesh of one solid part.

    ``solid`` is a Kenforma ``Part`` (the OCC solid is evaluated from
    it). ``size`` is a length Quantity — the target element edge.
    ``order`` is 1 or 2; 2 is the default because linear tetrahedra
    lock in bending. ``boundaries`` is the list of face aliases (or
    identifiers) that must become non-empty named sidesets.
    """

    def __init__(self, solid, size, order=2, boundaries=()):
        require_occ8()
        self.solid = solid
        self.size_m = _as_length_m(size)
        self.order = _element_order(order)
        self.boundaries = _as_boundary_names(boundaries)
        if not self.boundaries:
            raise ValueError(
                'StudyMesh needs at least one boundary alias to stamp '
                'as a sideset.'
            )
        _require_solid_feature(solid)
        self._typed = {}
        for name in self.boundaries:
            face = _resolve_face(solid, name)
            previous = self._typed.get(face.identifier)
            if previous is not None and previous != name:
                raise ValueError(
                    f'Face {face.identifier!r} was named both '
                    f'{previous!r} and {name!r}.'
                )
            self._typed[face.identifier] = name
        self.report = None

    def write(self, path) -> StudyMeshReport:
        """Write ``path`` as a Gmsh 2.2 mesh in metres.

        Raises :data:`GMSH_MISSING` when the gmsh module is absent.
        There is no fallback mesher.
        """
        if not gmsh_importable():
            raise RuntimeError(GMSH_MISSING)
        prepared = prepare(self.solid, self._sideset_names())
        prepared = _prefer_required_names(prepared, self.boundaries)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        quality = _write_gmsh(
            prepared, path, self.size_m, self.order,
        )
        scale_msh_nodes(path, _MM_TO_M)
        parsed = read_msh(path)
        if parsed['n_volume'] <= 0:
            raise RuntimeError('StudyMesh wrote no volume elements.')
        report = StudyMeshReport(
            path=path,
            format='gmsh22',
            order=self.order,
            size_m=self.size_m,
            n_nodes=len(parsed['nodes']),
            n_volume=parsed['n_volume'],
            sidesets=dict(parsed['sidesets']),
            min_sicn=quality['min_sicn'],
            min_scaled_jacobian=quality['min_scaled_jacobian'],
        )
        _require_min_sicn(report.min_sicn)
        expected = {group.name: group.area_m2 for group in prepared.groups}
        _require_sidesets(report, self.boundaries, expected, parsed)
        self.report = report
        return report

    def _sideset_names(self) -> dict[str, str]:
        names = {}
        for face in self.solid.named_faces():
            names[face.identifier] = face.display_name
        names.update(self._typed)
        return names


def require_occ8() -> str:
    """Return ``OCC.VERSION``. Refuse anything that is not 8.x."""
    try:
        import OCC
    except ImportError as exc:
        raise RuntimeError(occ_version_refused(None)) from exc
    version = getattr(OCC, 'VERSION', None) or getattr(OCC, '__version__', None)
    text = str(version) if version is not None else ''
    major = text.split('.')[0] if text else ''
    if major != '8':
        raise RuntimeError(occ_version_refused(version))
    return text


def occ_importable() -> bool:
    try:
        require_occ8()
    except RuntimeError:
        return False
    return True


def gmsh_importable() -> bool:
    try:
        import gmsh  # noqa: F401
        return True
    except ImportError:
        return False


def prepare(part, sideset_names: dict[str, str]) -> Prepared:
    """Bind active named faces to the OCC solid.

    ``sideset_names`` maps a face identifier to the sideset string
    to stamp. The study passes the spelling the caller typed.
    """
    require_occ8()

    groups = []
    areas = {}
    for face in part.named_faces():
        occs = tuple(face.occ_faces() or ())
        if not occs:
            continue
        name = sideset_names.get(face.identifier, face.display_name)
        area = _area_m2(occs)
        groups.append(BoundFace(name, face.identifier, occs, area))
        areas[face.identifier] = area

    from kenforma.export.step import FeatureEvaluator

    compound, _ignored = FeatureEvaluator(part, posed=False).evaluate()
    if not _is_shape(compound):
        raise RuntimeError(
            'OpenCASCADE did not build a solid for this part, '
            'so there is no mesh to write.'
        )
    shape = _require_one_valid_solid(compound)
    return Prepared(
        shape=shape,
        solids=(shape,),
        groups=tuple(groups),
        areas=areas,
        default_mesh_size=_default_mesh_size_m(shape),
    )


def scale_msh_nodes(path, factor: float) -> None:
    """Multiply every node coordinate in a Gmsh 2.2 file by ``factor``."""
    path = Path(path)
    text = path.read_text(encoding='utf-8')
    lines = text.split('\n')
    out = []
    in_nodes = False
    seen_count = False
    for line in lines:
        if line.strip() == '$Nodes':
            in_nodes = True
            seen_count = False
            out.append(line)
            continue
        if line.strip() == '$EndNodes':
            in_nodes = False
            out.append(line)
            continue
        if in_nodes:
            if not seen_count:
                seen_count = True
                out.append(line)
                continue
            parts = line.split()
            if len(parts) >= 4:
                x = float(parts[1]) * factor
                y = float(parts[2]) * factor
                z = float(parts[3]) * factor
                out.append(
                    f'{parts[0]} {format(x, ".16g")} '
                    f'{format(y, ".16g")} {format(z, ".16g")}'
                )
                continue
        out.append(line)
    path.write_text('\n'.join(out), encoding='utf-8')


def read_msh(path) -> dict:
    """Gmsh 2.2 ASCII: nodes, physical names, and elements.

    ``sidesets`` maps a dimension-2 physical name to the number of
    elements carrying that physical tag. ``nodes`` maps an id to
    ``(x, y, z)``.
    """
    text = Path(path).read_text(encoding='utf-8')
    lines = text.split('\n')
    nodes = {}
    physical = {}
    elements = []
    section = None
    expect_count = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith('$') and not stripped.startswith('$End'):
            section = stripped
            expect_count = True
            continue
        if stripped.startswith('$End'):
            section = None
            expect_count = False
            continue
        if section is None or not stripped:
            continue
        if expect_count:
            expect_count = False
            continue
        if section == '$Nodes':
            parts = stripped.split()
            if len(parts) >= 4:
                nodes[int(parts[0])] = (
                    float(parts[1]), float(parts[2]), float(parts[3]),
                )
        elif section == '$PhysicalNames':
            match = _PHYSICAL_NAME.match(stripped)
            if match:
                physical[int(match.group(2))] = (
                    int(match.group(1)), match.group(3),
                )
        elif section == '$Elements':
            parts = stripped.split()
            if len(parts) < 3:
                continue
            ntags = int(parts[2])
            tags = [int(parts[3 + i]) for i in range(ntags)]
            node_ids = [int(token) for token in parts[3 + ntags:]]
            elements.append({
                'type': int(parts[1]),
                'tags': tags,
                'nodes': node_ids,
            })
    sidesets = {}
    n_volume = 0
    for element in elements:
        if not element['tags']:
            continue
        info = physical.get(element['tags'][0])
        if info is None:
            continue
        dim, name = info
        if dim == 2:
            sidesets[name] = sidesets.get(name, 0) + 1
        elif dim == 3:
            n_volume += 1
    return {
        'nodes': nodes,
        'physical': physical,
        'elements': elements,
        'sidesets': sidesets,
        'n_volume': n_volume,
    }


def sideset_element_counts(path) -> dict[str, int]:
    return dict(read_msh(path)['sidesets'])


def sideset_area_m2(parsed, name: str) -> float:
    """Triangulated area of a dim-2 physical name, in square metres.

    TET10 writes TRI6 (type 9); the three corners give the facet.
    Coarse cylinders undershoot the B-rep; callers that compare to
    ``prepared.areas`` should use a tessellation tolerance.
    """
    phys = None
    for tag, (dim, pname) in parsed['physical'].items():
        if dim == 2 and pname == name:
            phys = tag
            break
    if phys is None:
        return 0.0
    area = 0.0
    for element in parsed['elements']:
        if not element['tags'] or element['tags'][0] != phys:
            continue
        ids = element['nodes']
        if len(ids) < 3:
            continue
        a, b, c = (parsed['nodes'][ids[i]] for i in range(3))
        area += _tri_area(a, b, c)
    return area


def quality_from_msh(path) -> dict[str, float]:
    """Diagnostic-only corner proxy. Not a quality gate.

    Volume elements only. TET4 / TET10 use the four corners. A
    non-positive value means an inverted or collapsed tet. The
    live gate is gmsh ``minSICN`` in :func:`_accept_mesh_quality`
    (floor :data:`kenforma.fem.contract.MIN_SICN`). This helper
    stays so tests can show the proxy misses a folded TET10
    mid-edge; ``StudyMesh.write`` does not call it.
    """
    parsed = read_msh(path)
    nodes = parsed['nodes']
    min_sj = float('inf')
    min_sicn = float('inf')
    counted = 0
    for element in parsed['elements']:
        if element['type'] not in (4, 11):
            continue
        ids = element['nodes']
        if len(ids) < 4:
            continue
        corners = [nodes[i] for i in ids[:4]]
        sj = _tet_scaled_jacobian(*corners)
        sicn = _tet_sicn(*corners)
        if sj < min_sj:
            min_sj = sj
        if sicn < min_sicn:
            min_sicn = sicn
        counted += 1
    if counted == 0:
        return {'min_sicn': 0.0, 'min_scaled_jacobian': 0.0}
    return {
        'min_sicn': float(min_sicn),
        'min_scaled_jacobian': float(min_sj),
    }


# ── Gmsh ──────────────────────────────────────────────────────────────────────

def _write_gmsh(prepared, path, mesh_size_m, element_order) -> dict:
    import gmsh

    mesh_size_mm = mesh_size_m * 1000.0
    with _GMSH_LOCK:
        started = False
        try:
            already = False
            checker = getattr(gmsh, 'isInitialized', None)
            if checker is not None:
                already = bool(checker())
            if not already:
                try:
                    gmsh.initialize(
                        readConfigFiles=False, interruptible=False,
                    )
                except TypeError:
                    gmsh.initialize(readConfigFiles=False)
                started = True
            gmsh.option.setNumber('General.Terminal', 0)
            gmsh.option.setNumber('General.Verbosity', 1)
            gmsh.option.setString('Geometry.OCCTargetUnit', 'MM')
            gmsh.option.setNumber('Geometry.OCCScaling', 1)
            for key in (
                'Geometry.OCCFixDegenerated',
                'Geometry.OCCFixSmallEdges',
                'Geometry.OCCFixSmallFaces',
                'Geometry.OCCSewFaces',
                'Geometry.OCCMakeSolids',
            ):
                gmsh.option.setNumber(key, 0)
            gmsh.model.add('study_mesh')
            _gmsh_import(prepared.shape)
            if not gmsh.model.getEntities(3):
                raise RuntimeError('gmsh imported no volume from the BRep.')
            _gmsh_physical_groups(prepared)
            for key in (
                'Mesh.MeshSizeMin', 'Mesh.CharacteristicLengthMin',
            ):
                gmsh.option.setNumber(key, mesh_size_mm / 5.0)
            for key in (
                'Mesh.MeshSizeMax', 'Mesh.CharacteristicLengthMax',
            ):
                gmsh.option.setNumber(key, mesh_size_mm)
            # 6: one element per 60°. Curvature 12 (30°) slivers
            # the G1 seam where a cylinder meets a plane (root
            # fillet and hoist-bore / cheek). 0 would drop the
            # R4.5 bolt-hole resolution; 6 keeps those holes.
            gmsh.option.setNumber('Mesh.MeshSizeFromCurvature', 6)
            gmsh.option.setNumber('Mesh.Algorithm3D', 1)
            gmsh.option.setNumber('Mesh.MshFileVersion', 2.2)
            gmsh.option.setNumber('Mesh.Binary', 0)
            gmsh.option.setNumber('Mesh.Optimize', 1)
            gmsh.option.setNumber('Mesh.OptimizeNetgen', 1)
            # First-order Netgen, then raise to TET10. Optimising a
            # second-order mesh with Netgen drops back to TET4.
            gmsh.option.setNumber('Mesh.ElementOrder', 1)
            gmsh.model.mesh.generate(3)
            _gmsh_optimize(element_order)
            quality = _accept_mesh_quality(_gmsh_quality())
            gmsh.write(str(path))
        finally:
            if started:
                gmsh.finalize()
            else:
                remover = getattr(gmsh.model, 'remove', None)
                if callable(remover):
                    try:
                        remover()
                    except Exception:
                        pass
    text = Path(path).read_text(encoding='utf-8')
    if '2.2' not in text.split('\n', 2)[1]:
        raise RuntimeError('gmsh did not write a Gmsh 2.2 mesh.')
    return quality


def _gmsh_optimize(element_order: int) -> None:
    """Netgen on TET4, then TET10 + high-order relocate on curved faces."""
    import gmsh

    try:
        gmsh.model.mesh.optimize('Netgen')
    except Exception:
        try:
            gmsh.model.mesh.optimize()
        except Exception:
            pass
    if element_order != 2:
        return
    gmsh.option.setNumber('Mesh.ElementOrder', 2)
    gmsh.option.setNumber('Mesh.HighOrderOptimize', 2)
    try:
        gmsh.model.mesh.setOrder(2)
    except Exception:
        gmsh.model.mesh.generate(3)
    for name in ('HighOrderElastic', 'HighOrder'):
        try:
            gmsh.model.mesh.optimize(name)
            return
        except Exception:
            continue


def _accept_mesh_quality(live) -> dict[str, float]:
    """Refuse unless gmsh's own live minSICN is at the floor.

    ``live`` is the dict from ``_gmsh_quality``, or ``None`` when
    the quality API is missing. The corner proxy and scaled
    Jacobian are not a substitute.
    """
    if live is None:
        raise RuntimeError(GMSH_QUALITY_MISSING)
    _require_min_sicn(live['min_sicn'])
    return live


def _gmsh_quality() -> dict[str, float] | None:
    """Live gmsh minSICN. ``None`` when the quality API is missing."""
    import gmsh

    getter = getattr(gmsh.model.mesh, 'getElementQualities', None)
    if getter is None:
        return None
    try:
        _types, element_tags, _nodes = gmsh.model.mesh.getElements(3)
    except Exception:
        return None
    tags = []
    for group in element_tags:
        tags.extend(int(tag) for tag in group)
    if not tags:
        return None
    try:
        values = getter(tags, 'minSICN')
    except Exception:
        try:
            values = getter(tags, qualityType='minSICN')
        except Exception:
            return None
    if values is None:
        return None
    numbers = [float(v) for v in values]
    if not numbers:
        return None
    sj = 0.0
    for name in ('minSJ', 'minScaledJacobian'):
        try:
            sj_vals = getter(tags, name)
        except Exception:
            try:
                sj_vals = getter(tags, qualityType=name)
            except Exception:
                continue
        if sj_vals is None:
            continue
        sj_numbers = [float(v) for v in sj_vals]
        if sj_numbers:
            sj = min(sj_numbers)
            break
    return {
        'min_sicn': min(numbers),
        'min_scaled_jacobian': sj,
    }


def _gmsh_import(shape) -> None:
    import gmsh

    with tempfile.TemporaryDirectory() as tmp:
        brep = Path(tmp) / 'part.brep'
        _write_brep(shape, brep)
        gmsh.model.occ.importShapes(str(brep))
        gmsh.model.occ.synchronize()
    if not gmsh.model.getEntities(3):
        raise RuntimeError('gmsh imported no volume from the BRep.')


def _gmsh_physical_groups(prepared) -> None:
    """Stamp sidesets by a 1:1 gmsh-surface ↔ OCC-face match.

    Every surface is matched to an OCC face of ``prepared.shape``
    (centre, area, bbox). Names come from ``IsSame`` against the
    requested groups. Unnamed faces stay unassigned. Pass-2
    nearest-named-face assignment is gone: that stamped walls onto
    ``mount`` when only the pad was named.
    """
    import gmsh

    catalog = _occ_face_records(prepared.shape)
    surfaces = gmsh.model.getEntities(2)
    if len(surfaces) != len(catalog):
        raise RuntimeError(face_match_failed(
            f'{len(surfaces)} gmsh surfaces vs {len(catalog)} OCC faces'
        ))
    xmin, ymin, zmin, xmax, ymax, zmax = _bbox_mm(prepared.shape)
    diag = math.sqrt(
        (xmax - xmin) ** 2 + (ymax - ymin) ** 2 + (zmax - zmin) ** 2
    )
    tol_mm = max(1.0e-6 * diag, 1.0e-3)
    bbox_tol_mm = max(1.0e-4 * diag, 1.0e-2)
    used: dict[int, int] = {}
    assignment: dict[int, int] = {}
    gmsh_area: dict[int, float] = {}
    for _dim, tag in surfaces:
        com = gmsh.model.occ.getCenterOfMass(2, tag)
        mass = float(gmsh.model.occ.getMass(2, tag))
        bbox = gmsh.model.occ.getBoundingBox(2, tag)
        gmsh_area[tag] = mass
        candidates = []
        for index, record in enumerate(catalog):
            d_com = _dist3(com, record.centre)
            denom = max(record.area, 1.0e-18)
            d_area = abs(mass - record.area) / denom
            d_bbox = max(
                abs(bbox[k] - record.bbox[k]) for k in range(6)
            )
            if (
                d_com <= tol_mm
                and d_area <= _OCC_AREA_REL_TOL
                and d_bbox <= bbox_tol_mm
            ):
                candidates.append(index)
        if len(candidates) != 1:
            raise RuntimeError(face_match_failed(
                f'surface {tag} matched {len(candidates)} OCC face(s)'
            ))
        index = candidates[0]
        if index in used:
            raise RuntimeError(face_match_failed(
                f'OCC face {index} matched gmsh surfaces '
                f'{used[index]} and {tag}'
            ))
        used[index] = tag
        assignment[tag] = index
    if len(assignment) != len(catalog):
        raise RuntimeError(face_match_failed(
            'the gmsh ↔ OCC face map is not a bijection'
        ))

    grouped: dict[str, list] = defaultdict(list)
    grouped_area: dict[str, float] = defaultdict(float)
    for tag, index in assignment.items():
        name = _sideset_name_for_record(
            catalog[index], prepared.groups, tol_mm, bbox_tol_mm,
        )
        if name is None:
            continue
        grouped[name].append(tag)
        grouped_area[name] += gmsh_area[tag]

    for group in prepared.groups:
        tags = grouped.get(group.name)
        if not tags:
            continue
        got = grouped_area[group.name] * _MM2_TO_M2
        expected = group.area_m2
        if not _areas_match(got, expected):
            raise RuntimeError(sideset_area_mismatch(group.name, got, expected))

    for name, tags in grouped.items():
        physical = gmsh.model.addPhysicalGroup(2, tags)
        gmsh.model.setPhysicalName(2, physical, name)
    volumes = [tag for _dim, tag in gmsh.model.getEntities(3)]
    physical = gmsh.model.addPhysicalGroup(3, volumes)
    gmsh.model.setPhysicalName(3, physical, 'solid')


# ── OCC helpers ───────────────────────────────────────────────────────────────

def _is_shape(obj) -> bool:
    return obj is not None and hasattr(obj, 'ShapeType')


def _solids_of(shape) -> list:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    found = []
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        found.append(topods.Solid(explorer.Current()))
        explorer.Next()
    return found


def _require_one_valid_solid(shape):
    """Return the single valid solid. Refuse a compound of several."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    solids = _solids_of(shape)
    if not solids or _volume_mm3(shape) <= 1.0e-6:
        raise ValueError(NOT_A_SOLID)
    if len(solids) != 1:
        raise ValueError(not_one_solid(len(solids)))
    solid = solids[0]
    if not BRepCheck_Analyzer(solid).IsValid():
        raise ValueError(INVALID_BREP)
    return solid


@dataclass
class _OccFace:
    face: object
    centre: tuple
    area: float
    bbox: tuple


def _sideset_name_for_record(record, groups, tol_mm, bbox_tol_mm):
    """Name one catalog face from the requested groups.

    Prefer ``IsSame`` against ``group.occ_faces`` (same TopoDS). A
    second FeatureEvaluator produces a new solid whose faces are not
    ``IsSame`` the binder's, so fall back to centre / area / bbox.
    Unnamed catalog faces stay unassigned — they must not inherit the
    nearest named sideset.
    """
    for group in groups:
        for owned in group.occ_faces:
            if record.face.IsSame(owned):
                return group.name
    matches = []
    for group in groups:
        for owned in group.occ_faces:
            centre, area = _face_centre_mm(owned)
            d_com = _dist3(record.centre, centre)
            denom = max(record.area, 1.0e-18)
            d_area = abs(record.area - area) / denom
            bbox = _bbox_mm(owned)
            d_bbox = max(
                abs(bbox[k] - record.bbox[k]) for k in range(6)
            )
            if (
                d_com <= tol_mm
                and d_area <= _OCC_AREA_REL_TOL
                and d_bbox <= bbox_tol_mm
            ):
                matches.append(group.name)
                break
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise RuntimeError(face_match_failed(
            f'OCC face at {record.centre} named {matches}'
        ))
    return None


def _occ_face_records(shape) -> list:
    """Every face of ``shape``, with centre, area (mm²) and bbox."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    from OCC.Core.TopoDS import topods

    faces = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_FACE, faces)
    records = []
    for index in range(1, faces.Size() + 1):
        face = topods.Face(faces.FindKey(index))
        centre, area = _face_centre_mm(face)
        records.append(_OccFace(face, centre, area, _bbox_mm(face)))
    return records


def _volume_mm3(shape) -> float:
    props = _gprops()
    _brepgprop().VolumeProperties(shape, props)
    return float(props.Mass())


def _area_m2(occs) -> float:
    total = 0.0
    tool = _brepgprop()
    for occ in occs:
        props = _gprops()
        tool.SurfaceProperties(occ, props)
        total += float(props.Mass())
    return total * _MM2_TO_M2


def _face_centre_mm(occ) -> tuple[tuple[float, float, float], float]:
    props = _gprops()
    _brepgprop().SurfaceProperties(occ, props)
    centre = props.CentreOfMass()
    return (centre.X(), centre.Y(), centre.Z()), float(props.Mass())


def _gprops():
    from OCC.Core.GProp import GProp_GProps
    return GProp_GProps()


def _brepgprop():
    from OCC.Core.BRepGProp import brepgprop
    return brepgprop


def _bbox_mm(shape) -> tuple[float, float, float, float, float, float]:
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def _default_mesh_size_m(shape) -> float:
    xmin, ymin, zmin, xmax, ymax, zmax = _bbox_mm(shape)
    shortest = min(xmax - xmin, ymax - ymin, zmax - zmin)
    if shortest <= 0.0:
        raise ValueError(NOT_A_SOLID)
    return (shortest / 8.0) * _MM_TO_M


def _write_brep(shape, path: Path) -> None:
    from OCC.Core.BRepTools import breptools
    from OCC.Core.TopTools import TopTools_FormatVersion_VERSION_1

    ok = breptools.Write(
        shape, str(path), False, False, TopTools_FormatVersion_VERSION_1,
    )
    if not ok:
        raise RuntimeError(f'BRep write failed: {path}')


def _dist3(a, b) -> float:
    return math.sqrt(
        (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2
    )


def _tri_area(a, b, c) -> float:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    cx = uy * vz - uz * vy
    cy = uz * vx - ux * vz
    cz = ux * vy - uy * vx
    return 0.5 * (cx * cx + cy * cy + cz * cz) ** 0.5


def _tet_scaled_jacobian(a, b, c, d) -> float:
    """Scaled Jacobian of a tet from its four corners.

    ``det(J) / (‖e1‖ ‖e2‖ ‖e3‖)`` with edges from the first corner.
    Positive and near 1 is good; non-positive is inverted or flat.
    """
    e1 = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    e2 = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    e3 = (d[0] - a[0], d[1] - a[1], d[2] - a[2])
    det = (
        e1[0] * (e2[1] * e3[2] - e2[2] * e3[1])
        - e1[1] * (e2[0] * e3[2] - e2[2] * e3[0])
        + e1[2] * (e2[0] * e3[1] - e2[1] * e3[0])
    )
    n1 = math.sqrt(e1[0] ** 2 + e1[1] ** 2 + e1[2] ** 2)
    n2 = math.sqrt(e2[0] ** 2 + e2[1] ** 2 + e2[2] ** 2)
    n3 = math.sqrt(e3[0] ** 2 + e3[1] ** 2 + e3[2] ** 2)
    denom = n1 * n2 * n3
    if denom <= 0.0:
        return 0.0
    return det / denom


def _tet_sicn(a, b, c, d) -> float:
    """Signed inverse condition number of the tet Jacobian.

    ``sicn = sign(det) * σ_min / σ_max`` of ``J``. Matches the
    sense of Gmsh ``minSICN`` closely enough for a quality gate.
    """
    e1 = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    e2 = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    e3 = (d[0] - a[0], d[1] - a[1], d[2] - a[2])
    j00, j10, j20 = e1
    j01, j11, j21 = e2
    j02, j12, j22 = e3
    det = (
        j00 * (j11 * j22 - j12 * j21)
        - j01 * (j10 * j22 - j12 * j20)
        + j02 * (j10 * j21 - j11 * j20)
    )
    # Singular values via eigenvalues of JᵀJ.
    # G = JᵀJ is 3×3 symmetric.
    g00 = j00 * j00 + j10 * j10 + j20 * j20
    g11 = j01 * j01 + j11 * j11 + j21 * j21
    g22 = j02 * j02 + j12 * j12 + j22 * j22
    g01 = j00 * j01 + j10 * j11 + j20 * j21
    g02 = j00 * j02 + j10 * j12 + j20 * j22
    g12 = j01 * j02 + j11 * j12 + j21 * j22
    ev = _eigenvalues_3x3_symmetric(g00, g01, g02, g11, g12, g22)
    if ev[0] <= 0.0 or ev[2] <= 0.0:
        return 0.0
    sigma_min = math.sqrt(ev[0])
    sigma_max = math.sqrt(ev[2])
    if sigma_max <= 0.0:
        return 0.0
    sign = 1.0 if det > 0.0 else (-1.0 if det < 0.0 else 0.0)
    return sign * sigma_min / sigma_max


def _eigenvalues_3x3_symmetric(a00, a01, a02, a11, a12, a22) -> tuple:
    """Ascending eigenvalues of a 3×3 symmetric matrix (Jacobi)."""
    mat = [
        [a00, a01, a02],
        [a01, a11, a12],
        [a02, a12, a22],
    ]
    for _ in range(32):
        p, q, max_off = 0, 1, abs(mat[0][1])
        for i, j in ((0, 2), (1, 2)):
            val = abs(mat[i][j])
            if val > max_off:
                p, q, max_off = i, j, val
        if max_off <= 1.0e-18:
            break
        app, aqq, apq = mat[p][p], mat[q][q], mat[p][q]
        tau = (aqq - app) / (2.0 * apq)
        t = math.copysign(1.0, tau) / (abs(tau) + math.sqrt(1.0 + tau * tau))
        c = 1.0 / math.sqrt(1.0 + t * t)
        s = t * c
        for k in range(3):
            if k == p or k == q:
                continue
            mkp, mkq = mat[k][p], mat[k][q]
            mat[k][p] = mat[p][k] = c * mkp - s * mkq
            mat[k][q] = mat[q][k] = s * mkp + c * mkq
        mat[p][p] = c * c * app - 2.0 * s * c * apq + s * s * aqq
        mat[q][q] = s * s * app + 2.0 * s * c * apq + c * c * aqq
        mat[p][q] = mat[q][p] = 0.0
    ev = sorted((mat[0][0], mat[1][1], mat[2][2]))
    return ev[0], ev[1], ev[2]


def _prefer_required_names(prepared: Prepared, required: list[str]) -> Prepared:
    """Keep each required alias on its own OCC faces and area.

    A repeated alias name with the same face set keeps the group
    whose ``identifier`` is first in sort order. Distinct face
    sets under one alias are refused. Two required aliases that
    share an OCC face are refused. The area is always that
    alias's own ``prepared.areas[identifier]``. Unrequested
    names are dropped.
    """
    by_name: dict[str, BoundFace] = {}
    for group in prepared.groups:
        existing = by_name.get(group.name)
        if existing is None:
            by_name[group.name] = group
            continue
        if not _same_face_set(existing.occ_faces, group.occ_faces):
            raise RuntimeError(face_match_failed(
                f'alias {group.name!r} binds distinct face sets '
                f'({existing.identifier} vs {group.identifier})'
            ))
        if group.identifier < existing.identifier:
            by_name[group.name] = group
    claimed = []
    seen = set()
    for name in required:
        if name in seen:
            continue
        group = by_name.get(name)
        if group is None:
            continue
        claimed.append(BoundFace(
            group.name,
            group.identifier,
            group.occ_faces,
            _own_area(prepared, group),
        ))
        seen.add(name)
    for index, left in enumerate(claimed):
        for right in claimed[index + 1:]:
            if _faces_overlap(left.occ_faces, right.occ_faces):
                raise RuntimeError(face_match_failed(
                    f'required aliases {left.name!r} and {right.name!r} '
                    f'share an OCC face ({left.identifier}, '
                    f'{right.identifier})'
                ))
    return Prepared(
        shape=prepared.shape,
        solids=prepared.solids,
        groups=tuple(claimed),
        areas=prepared.areas,
        default_mesh_size=prepared.default_mesh_size,
    )


def _own_area(prepared: Prepared, group: BoundFace) -> float:
    """This alias's area only. Never a clustered neighbour's."""
    return prepared.areas.get(group.identifier, group.area_m2)


def _faces_overlap(left, right) -> bool:
    for face in left:
        for other in right:
            if face.IsSame(other):
                return True
    return False


def _same_face_set(left, right) -> bool:
    if len(left) != len(right):
        return False
    used = [False] * len(right)
    for face in left:
        found = False
        for index, other in enumerate(right):
            if used[index]:
                continue
            if face.IsSame(other):
                used[index] = True
                found = True
                break
        if not found:
            return False
    return True


def _areas_match(got: float, expected: float) -> bool:
    denom = max(abs(expected), 1.0e-18)
    return abs(got - expected) / denom <= _OCC_AREA_REL_TOL


#: Coarse TET10 facets undershoot a cylinder (a pentagon inscribed
#: in the bolt circle is ~24 % low). The CAD-mass check in
#: ``_gmsh_physical_groups`` is the tight gate; this tessellation
#: check only refuses a sideset that picked up a whole extra face.
_MESHED_AREA_TOL = 0.40


def _require_sidesets(
    report: StudyMeshReport,
    required: list[str],
    expected_areas: dict | None = None,
    parsed: dict | None = None,
) -> None:
    for name in required:
        if report.sidesets.get(name, 0) <= 0:
            raise RuntimeError(empty_sideset(name))
    if not expected_areas:
        return
    mesh = parsed if parsed is not None else read_msh(report.path)
    for name in required:
        expected = expected_areas.get(name)
        if expected is None:
            continue
        got = sideset_area_m2(mesh, name)
        denom = max(abs(expected), 1.0e-18)
        if abs(got - expected) / denom > _MESHED_AREA_TOL:
            raise RuntimeError(sideset_area_mismatch(name, got, expected))


def _require_min_sicn(min_sicn: float) -> None:
    """Refuse unless gmsh's live minSICN is at ``MIN_SICN``."""
    if min_sicn < MIN_SICN:
        raise RuntimeError(quality_below_floor(min_sicn))


def _as_length_m(size) -> float:
    if size is None:
        raise TypeError(
            'StudyMesh size requires a length Quantity (e.g. 6.0 * mm).'
        )
    to = getattr(size, 'to', None)
    if to is None:
        raise TypeError(
            'StudyMesh size requires a length Quantity (e.g. 6.0 * mm), '
            f'got {type(size).__name__}.'
        )
    metres = to(mm).to('meter')
    value = float(metres.magnitude)
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError('StudyMesh size must be a positive length.')
    return value


def _element_order(element_order) -> int:
    if element_order not in (1, 2):
        raise ValueError('order must be 1 or 2.')
    return int(element_order)


def _as_boundary_names(boundaries) -> list[str]:
    if boundaries is None:
        return []
    if isinstance(boundaries, str):
        return [boundaries]
    return list(boundaries)


def _require_solid_feature(part) -> None:
    features = getattr(part, '_features', None)
    if features is None:
        raise ValueError(NOT_A_SOLID)
    for feature in features:
        if getattr(feature, 'kind', None) in _SOLID_KINDS:
            return
    raise ValueError(NOT_A_SOLID)


def _resolve_face(part, name: str):
    if not isinstance(name, str) or name == '':
        raise ValueError(missing_face(name))
    try:
        return part.named_face(name)
    except KeyError:
        raise ValueError(missing_face(name)) from None
    except FaceNotActiveError:
        raise ValueError(missing_face(name)) from None
