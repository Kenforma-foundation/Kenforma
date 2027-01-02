"""
kenforma.geometry.step_import
=============================
S1 first slice: a foreign B-rep enters a kenforma part.

An imported STEP file has no feature tree. It is a **foreign body** —
a node whose parameters are a path, a ``sha256:`` content hash, and
an ``s1_naming`` version (unstamped is v1). Faces are named by
surface kind plus a versioned sort, never by ``TopExp_Explorer``
order. v1 is the exact ``(area, cx, cy, cz)`` tuple (same refs as
main). v2 clusters area (rel 1e-6) and each centroid axis
(1e-6 × bbox diagonal), then cluster-ranks the geometric
tie-break. The sort key is those 11 ranks, then the exact
measured floats. Only bit-identical faces still tie.

See ``docs/phase-s1-step-import-outline.md``. A fillet, chamfer,
cut, shell, draft, ``cut_revolve``, or ``cut_sweep`` of a named
imported face is the native-op exception: remnant ``Imported.*``
names survive by surface identity (not a re-sort of the edited
solid). A draft matches the predicted tilted plane, or the
predicted cone when an imported cylinder is drafted
along its axis. An extruded
ellipse (the vane / impeller lateral) matches the infinite
extrusion, not the face area — the same rule as a cylinder.
A circle extruded along its own axis (vendor STEP /
``MakePrism`` leftover ``SurfaceOfExtrusion``) reports as
that cylinder, so remnant identity uses the cylinder
equation rather than the infinite-bound ``other`` sample.
A line extruded along a non-parallel pull (vendor STEP /
``MakePrism`` leftover ``SurfaceOfExtrusion`` of a polygon
side) reports as that plane, so remnant identity uses the
plane equation rather than the infinite-bound ``other``
sample. A parallel pull stays ``other``.
A revolved ellipse (dished head / revolved vane) matches the
infinite revolution: same axis line, same generating oval;
the basis centre may rotate around the axis (fillet remnant /
STEP station) but must not slide along it. A circle revolved
about a line (vendor STEP / ``MakeRevol`` leftover
    ``SurfaceOfRevolution``) reports as that sphere or torus, so
    remnant identity uses the sphere / torus equation rather than
    the infinite-bound ``other`` sample. A ``RectangularTrimmedSurface``
    wrap of that leftover (``MakeFace`` / vendor STEP) peels to
    the same analytic — the adaptor otherwise reports
    ``OtherSurface`` and the sampled path sees infinite UV
    bounds.     An ``OffsetSurface`` of
    a plane / cylinder / cone / sphere / torus reports that analytic
    (offset applied; a cone's apex slides along the axis), so
    remnant identity uses the offset
    equation rather than the infinite-bound ``other`` sample.
    An ``OffsetSurface`` of a ``SurfaceOfLinearExtrusion``
    leftover (line → plane, circle → cylinder) peels any
    ``RectangularTrimmedSurface`` wrap and reports that
    analytic after the offset.     An ``OffsetSurface`` of a
    ``SurfaceOfRevolution`` leftover (circle → sphere /
    torus, line → cylinder / cone) peels the same wrap
    and reports that analytic after the offset. An
    ``OffsetSurface`` of a torus leftover (canonic torus
    or revolution whose generating circle is offset from
    the axis) peels the same wrap and reports the grown
    torus (minor radius grows; major stays). An
    ``OffsetSurface`` of a sphere leftover peels the same
    wrap and reports the grown sphere (centre stays;
    radius grows).     An ``OffsetSurface`` of a cone leftover
    (canonic cone, or revolution of an intersecting line)
    peels the same wrap and reports the slid cone (same
    axis and half-angle; apex slides). An
    ``OffsetSurface`` of a     plane leftover (canonic
    plane, or extrusion of a non-parallel line) peels
    the same wrap and reports the slid plane (point
    slides along the normal). An
    ``OffsetSurface`` of a cylinder leftover (canonic
    cylinder, or extrusion of a circle along its axis)
    peels the same wrap and reports the grown cylinder
    (radius grows; axis stays).     An
    ``OffsetSurface`` of an extruded-ellipse leftover
    peels the same wrap and reports that extrusion
    plus the leftover offset (do not invent grown
    major / minor). An
    ``OffsetSurface`` of a revolved-ellipse leftover
    peels the same wrap and reports that revolution
    plus the leftover offset. An
    ``OffsetSurface`` of an extruded-hyperbola leftover
    peels the same wrap and reports that extrusion
    plus the leftover offset (do not invent grown
    major / minor — the offset of a hyperbola is not
    a hyperbola). An
    ``OffsetSurface`` of a revolved-hyperbola leftover
    peels the same wrap and reports that revolution
    plus the leftover offset (do not invent grown
    major / minor — the offset of a revolved hyperbola
    is not a revolved hyperbola). An
    ``OffsetSurface`` of an extruded-parabola leftover
    peels the same wrap and reports that extrusion
    plus the leftover offset (do not invent a grown
    focal — the offset of a parabola is not
    a parabola). An
    ``OffsetSurface`` of a revolved-parabola leftover
    peels the same wrap and reports that revolution
    plus the leftover offset (do not invent a grown
    focal — the offset of a revolved parabola
    is not a revolved parabola). A
    near-plane or near-cylinder cone, or an
    unexplained basis,
    stays ``other``. An
    ``OffsetSurface`` of a canal leftover (tapered-arc
    pipe) peels the same wrap and reports that canal
    plus the leftover offset (do not invent grown
    minor radii — the offset of a canal is not a
    grown canal).     A canal BSpline stays on that path,
    not the Wave 162 patch path. An
    ``OffsetSurface`` of a pipe leftover
    (circular sections along a non-circular
    spine) peels the same wrap and reports
    that pipe plus the leftover offset (do
    not invent grown minor radii — the offset
    of a pipe is not a grown pipe). A pipe
    BSpline stays on that path, not the
    Wave 162 patch path. An
    ``OffsetSurface`` of a loft leftover
    (ThruSections / multi-section elliptical
    BSpline) peels the same wrap and reports
    that loft plus the leftover offset (do
    not invent grown loft sections — the
    offset of a loft is not a grown loft).
    A loft BSpline stays on that path, not
    the Wave 162 patch path. An
    ``OffsetSurface`` of a nested
    ``OffsetSurface`` leftover (Offset∘Offset
    of a plane / cylinder / cone / sphere /
    torus) peels both wraps and reports the
    innermost analytic plus the leftover
    offset (do not invent grown radii — the
    offset of an offset analytic is not a
    grown analytic). An
    ``OffsetSurface`` of a hyperboloid leftover
    (SurfaceOfRevolution of a tilted skew line)
    peels the same wrap and reports that
    hyperboloid plus the leftover offset (do
    not     invent a grown throat — the offset of
    a hyperboloid is not a grown hyperboloid).
    An
    ``OffsetSurface`` of a paraboloid leftover
    (SurfaceOfRevolution of an on-axis
    parabola) peels the same wrap and
    reports that paraboloid plus the leftover
    offset (do not invent a grown focal —
    the offset of a paraboloid is not a
    grown paraboloid). An off-axis parabola
    stays on the #993 path. An
    ``OffsetSurface`` of an ellipsoid leftover
    (SurfaceOfRevolution of an on-axis
    ellipse) peels the same wrap and
    reports that ellipsoid plus the leftover
    offset (do not invent grown major /
    minor — the offset of an ellipsoid is
    not a grown ellipsoid).     An off-axis
    ellipse stays on the #967 path. An
    ``OffsetSurface`` of a two-sheet hyperboloid leftover
    (SurfaceOfRevolution of an on-axis hyperbola)
    peels the same wrap and reports that leftover plus
    the leftover offset (do not invent grown major /
    minor — the offset of a two-sheet hyperboloid is
    not a grown two-sheet hyperboloid). An off-axis
    hyperbola stays on the #978 path.
    An
    ``OffsetSurface`` of an ``other`` leftover
    (oblique circle extrusion, tilted-circle
    revolution) peels the same wrap and keeps
    ``Housing.offset_N`` via bbox + leftover
    offset (do not invent an analytic kind).
    Non-analytic
    remnants (``other`` after STEP) fall back to a sampled
    untrimmed-surface compare. View-only tessellation and
drawings HLR live in ``step_tessellate`` and the identity
binding path — they do not invent a second import format.
D7 PMI consume (dimensions / tolerances / plus-minus /
presentation onto those S1 names) lives in ``step_pmi_consume``.
Named-face XCAF colour consume lives in ``step_color_consume``.
"""

from __future__ import annotations

import inspect
import math
import os
import sys
import threading
import warnings
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from kenforma.collab._cache import (
    CONTROLLED_CACHE_DIR_ENV,
    cache_root,
)
from kenforma.collab._remote import source_file_hash
from kenforma.geometry._step_meta_disk_cache import (
    load_step_meta_from_disk,
    parse_cached_bbox_si,
    parse_cached_face_suffixes,
    save_step_meta_to_disk,
    step_reader_is_monkeypatched,
)

if TYPE_CHECKING:
    from kenforma.geometry.registry import FaceRegistry
    from kenforma.part import FeatureNode, Part


IMPORT_STEP_KIND: str = 'import_step'

#: Import-node param. ``import_step(..., s1_naming=None)`` and
#: unstamped nodes are v1 (exact tuple, same refs as main).
#: New-import writers emit ``s1_naming=2`` in the source. The
#: value is not in the part hash — Andrew, #2869 / Kernel
#: 5897807584.
S1_NAMING_PARAM: str = 's1_naming'
S1_NAMING_V1: int = 1
S1_NAMING_V2: int = 2
S1_NAMING_CURRENT: int = S1_NAMING_V2

#: Mark on ``expected_attrs`` for an imported face. Predicted and
#: actual are the same measured surface — an identity, not a scored
#: guess. The face-binding audit must count these separately.
IDENTITY_BINDING: str = 'identity'

#: OCC session unit → SI. FeatureEvaluator / STEP reader work in mm.
_MM_TO_M: float = 1e-3

#: Native kinds that build a solid the evaluator can cut. An imported
#: body is not one of these. A fillet, chamfer, cut, shell, draft,
#: cut_revolve, or cut_sweep of a named imported face edits the
#: import in place.
_NATIVE_SOLID_KINDS: frozenset[str] = frozenset({
    'extrude', 'revolve', 'sweep', 'loft', 'rib', 'thicken',
})

#: Rounding kinds that may edit an imported body in place.
_IMPORT_NATIVE_EDIT_KINDS: frozenset[str] = frozenset({
    'fillet', 'fillet_variable', 'chamfer', 'offset_face', 'delete_face',
    'move_face',
    'rotate_face',
})

#: Body-edit kinds that may reshape an imported body in place when
#: no native solid exists yet. A hollow ``revolve`` (``cut_revolve``)
#: or hollow ``sweep`` (``cut_sweep``) is checked by
#: :func:`_is_import_native_cut`. ``draft`` is checked separately
#: by its named-face selectors (same shape as fillet / chamfer).
_IMPORT_NATIVE_CUT_KINDS: frozenset[str] = frozenset({
    'cut_extrude',
    'shell',
})

#: Plane / axis agreement after a native op shrinks a face. Tight
#: enough that opposite slab faces stay distinct; loose enough that
#: a remnant on the same Geom_Plane still matches.
_SURFACE_ANGLE_TOL: float = 1e-6
_SURFACE_LENGTH_TOL_MM: float = 1e-3

#: Extent gate for an imported *plane* name in
#: ``identity_import_assignments``. ``same_surface_identity`` matches
#: infinite normal + offset; that is not enough. The candidate must
#: overlap the recorded imported face as a region (interior sample
#: of one lies IN the other), with this millimetre classifier
#: tolerance. A larger coplanar face that only shares the plane
#: (native box cap vs imported cylinder cap after a Cut hole) does
#: not overlap. A fillet / cut remnant of the same imported plane
#: does. AABB disjoint (this pad) is a cheap reject.
_IMPORT_PLANE_EXTENT_TOL_MM: float = _SURFACE_LENGTH_TOL_MM
_IMPORT_PLANE_SAMPLE_GRID: int = 7

#: v2 area band (relative). Same-file OCC reader noise on the
#: NIST fixtures is ~1e-15–1e-12 relative (last-bit). A Kenforma
#: hop's pairing budget is already rel 1e-6 / 1e-3 mm; the naming
#: band is sized to that hop, not to same-file ULPs. 1e-9 (OCC
#: note) would sit under hop residuals that pairing still accepts.
#: Single-linkage: adjacent values within the band join, so a
#: chain A~B~C is one cluster even when A is not close to C.
#: Just inside the band merges; just outside splits. See
#: ``docs/phase-s1-step-import-outline.md`` §2.
_FACE_AREA_CLUSTER_REL: float = 1e-6

#: v2 centroid band, as a fraction of the imported shape's bbox
#: diagonal. On a ~1 m part this is 1e-3 mm — the hop pairing
#: centroid budget. Cluster each axis independently (a total
#: order); do not round, and do not compare 3-D corners with a
#: non-transitive "within tol = equal".
_FACE_CENTROID_DIAG_REL: float = 1e-6

#: v2 unit-direction cluster (absolute). Covers ±1e-17 axis
#: noise; opposite unit vectors stay two ranks.
_FACE_DIRECTION_CLUSTER_ABS: float = 1e-8

#: v2 convex/concave cluster. Discrete ±1 signs; 0.5 keeps them
#: from merging.
_FACE_CONVEX_CLUSTER_ABS: float = 0.5


def _surface_kind_table() -> dict:
    """GeomAbs type → kind prefix. Built when OCC is present.

    Keep the names next to ``occ_attrs`` so a new surface kind is
    spelled the same way in both places. Unknown types become ``other``.
    """
    from OCC.Core.GeomAbs import (
        GeomAbs_BezierSurface,
        GeomAbs_BSplineSurface,
        GeomAbs_Cone,
        GeomAbs_Cylinder,
        GeomAbs_OffsetSurface,
        GeomAbs_Plane,
        GeomAbs_Sphere,
        GeomAbs_SurfaceOfExtrusion,
        GeomAbs_SurfaceOfRevolution,
        GeomAbs_Torus,
    )
    return {
        GeomAbs_Plane: 'plane',
        GeomAbs_Cylinder: 'cylinder',
        GeomAbs_Cone: 'cone',
        GeomAbs_Sphere: 'sphere',
        GeomAbs_Torus: 'torus',
        GeomAbs_BezierSurface: 'bezier',
        GeomAbs_BSplineSurface: 'bspline',
        GeomAbs_SurfaceOfRevolution: 'revolution',
        GeomAbs_SurfaceOfExtrusion: 'extrusion',
        GeomAbs_OffsetSurface: 'offset',
    }


class StepImportError(RuntimeError):
    """The STEP file cannot be read, found, or placed under policy."""


class StepImportUnavailableError(StepImportError):
    """Raised when pythonocc-core is not installed.

    Subclasses :class:`StepImportError`. Colour consume, PMI consume,
    tessellation, and the STEP evaluator already catch that base type,
    so a missing interpreter stays an import failure.
    """


class StepContentChangedWarning(UserWarning):
    """The file on disk no longer matches the hash stored on the node.

    S1 builds anyway and warns, naming both digests. A hard refusal
    would block a legitimate vendor update; face names may move.
    """


def occ_available() -> bool:
    """True when pythonocc-core can be imported.

    A cached ``OCC.Core.*`` module still imports when ``sys.modules['OCC']``
    is ``None``. That is how a failed ``import OCC`` is represented, so
    the sentinel has to be checked before the cached import.
    """
    if sys.modules.get('OCC') is None and 'OCC' in sys.modules:
        return False
    try:
        from OCC.Core.STEPControl import STEPControl_Reader  # noqa: F401
    except ImportError:
        return False
    return True


def hash_step_bytes(data: bytes) -> str:
    """``sha256:<hex>`` of the file bytes — the C1 pin digest shape."""
    return source_file_hash(data)


_STEP_HASH_MEM: dict[tuple[str, int, int], str] = {}
_STEP_HASH_LOCK = None


def _step_hash_lock():
    global _STEP_HASH_LOCK
    if _STEP_HASH_LOCK is None:
        import threading
        _STEP_HASH_LOCK = threading.Lock()
    return _STEP_HASH_LOCK


def _step_meta_cache_dir() -> Path:
    import os
    override = os.environ.get('KENFORMA_STEP_META_CACHE_DIR', '').strip()
    if override:
        return Path(override)
    xdg = os.environ.get('XDG_CACHE_HOME', '').strip()
    base = Path(xdg) if xdg else (Path.home() / '.cache')
    return base / 'kenforma' / 'step_meta'


def clear_step_hash_cache() -> None:
    """Clear the in-process stat-keyed STEP file hash cache (for tests)."""
    with _step_hash_lock():
        _STEP_HASH_MEM.clear()


_STAT_HASH_MIN_BYTES = 65536


def _sample_fingerprint(path: Path, size: int) -> str:
    """Fast 12 KB head+mid+tail SHA-256 fingerprint for large STEP files."""
    import hashlib
    h = hashlib.sha256()
    with path.open('rb') as fh:
        h.update(fh.read(4096))
        mid = max(0, (size // 2) - 2048)
        fh.seek(mid)
        h.update(fh.read(4096))
        fh.seek(max(0, size - 4096))
        h.update(fh.read(4096))
    return h.hexdigest()


def hash_step_file(path) -> str:
    """Content hash of the file at ``path``, stat-cached for large STEP files."""
    import hashlib
    import json
    import os
    import uuid

    p = Path(path)
    try:
        resolved = p.resolve()
        st = resolved.stat()
    except OSError:
        return hash_step_bytes(p.read_bytes())

    size = int(st.st_size)
    if size <= _STAT_HASH_MIN_BYTES:
        return hash_step_bytes(resolved.read_bytes())

    try:
        sample = _sample_fingerprint(resolved, size)
    except OSError:
        return hash_step_bytes(resolved.read_bytes())

    stat_key = (str(resolved), int(st.st_mtime_ns), size, sample)
    with _step_hash_lock():
        hit = _STEP_HASH_MEM.get(stat_key)
        if hit is not None:
            return hit

    meta_dir = _step_meta_cache_dir()
    meta_name = hashlib.sha256(str(resolved).encode('utf-8')).hexdigest() + '.json'
    meta_path = meta_dir / meta_name
    if meta_path.is_file():
        try:
            rec = json.loads(meta_path.read_text(encoding='utf-8'))
            if (
                isinstance(rec, dict)
                and rec.get('mtime_ns') == stat_key[1]
                and rec.get('size') == stat_key[2]
                and rec.get('sample') == sample
                and isinstance(rec.get('sha256'), str)
                and rec['sha256'].startswith('sha256:')
                and len(rec['sha256']) == 71
            ):
                digest = rec['sha256']
                with _step_hash_lock():
                    _STEP_HASH_MEM[stat_key] = digest
                return digest
        except (OSError, ValueError, TypeError):
            pass

    digest = hash_step_bytes(resolved.read_bytes())
    with _step_hash_lock():
        _STEP_HASH_MEM[stat_key] = digest
    try:
        meta_dir.mkdir(parents=True, exist_ok=True)
        tmp = meta_dir / f'{meta_name}.{os.getpid()}.{uuid.uuid4().hex}.tmp'
        tmp.write_text(
            json.dumps({
                'path': str(resolved), 'mtime_ns': stat_key[1],
                'size': stat_key[2], 'sample': sample, 'sha256': digest,
            }),
            encoding='utf-8',
        )
        os.replace(tmp, meta_path)
    except OSError:
        pass
    return digest


def resolve_step_path(path, part=None) -> Path:
    """Where the referenced STEP file actually is.

    Tries, in order: the path as given; relative to the part's
    ``_source_path`` (the runner attaches it after exec); relative to
    the calling ``.kenforma`` file's ``__kenforma_base__`` / ``__file__``.
    """
    raw = Path(path)
    if raw.is_file():
        return raw.resolve()

    candidates: list[Path] = []
    source = getattr(part, '_source_path', None) if part is not None else None
    if source is not None:
        candidates.append(Path(source).parent / raw)
    base = _caller_base()
    if base is not None:
        candidates.append(base / raw)
    if not raw.is_absolute():
        candidates.append(Path.cwd() / raw)

    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()

    raise StepImportError(f"STEP file not found: {path}")


def _caller_base() -> Optional[Path]:
    """Directory of the executing ``.kenforma`` file, if we can see it."""
    for frame_info in inspect.stack():
        globals_ = frame_info.frame.f_globals
        base = globals_.get('__kenforma_base__') or globals_.get('__file__')
        if not base or base in ('<unsaved>',):
            continue
        path = Path(base)
        return path.parent if path.suffix else path
    return None


def assert_step_location_allowed(path, classification) -> None:
    """C1 controlled-location rule, extended to the referenced STEP file.

    A controlled part's imported geometry is a second copy of the
    solid on disk. It must not sit in the uncontrolled cache
    (``~/.kenforma/cache`` / ``KENFORMA_CACHE_DIR``). The importing
    file's classification governs; a STEP header cannot lower it.
    """
    from kenforma.runner import Classification

    if classification not in (Classification.ITAR, Classification.CLASSIFIED):
        return

    resolved = Path(path).resolve()
    uncontrolled = cache_root().resolve()
    try:
        resolved.relative_to(uncontrolled)
    except ValueError:
        return

    raise StepImportError(
        f"Referenced STEP {resolved} sits in the uncontrolled cache "
        f"({uncontrolled}); a {classification.value} part's imported "
        f"geometry is a second copy of controlled data and must not "
        f"live there. Keep the file outside that cache, or set "
        f"{CONTROLLED_CACHE_DIR_ENV} and store it under the controlled "
        f"root."
    )


def check_content_hash(node, path) -> str:
    """Re-hash the file; warn and return the current digest.

    When the bytes have moved, S1 **builds and warns**, naming the
    old and new digest. The node's ``content_hash`` is updated so
    ``feature_geometry_hash`` moves with the file.
    """
    current = hash_step_file(path)
    stored = (getattr(node, 'params', None) or {}).get('content_hash')
    if stored and stored != current:
        message = (
            f"Imported STEP {path} changed: {stored} → {current}. "
            f"Building with the new file; face names may move."
        )
        warnings.warn(message, StepContentChangedWarning, stacklevel=2)
        params = getattr(node, 'params', None)
        if params is not None:
            params['content_hash'] = current
        return current
    return current


#: Maximum shape tolerance, as a fraction of the bounding-box
#: diagonal, past which the reader has healed a gap instead of
#: returning the solid the file described. The six NIST corpus
#: files sit at or below about 4.9e-6. Do not lower this.
_MAX_TOLERANCE_OVER_DIAGONAL = 1e-3


def _reader_call(what, action):
    """Run one STEP reader call. A raw OCC exception becomes StepImportError."""
    try:
        return action()
    except StepImportError:
        raise
    except Exception as exc:
        raise StepImportError(f"{what}: {exc}") from exc


def _solids(shape):
    """Unique solids on ``shape``, explorer order."""
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return [seen.FindKey(i) for i in range(1, seen.Size() + 1)]


def _compound_has_edges(compound) -> bool:
    if compound is None or compound.IsNull():
        return False
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    return bool(TopExp_Explorer(compound, TopAbs_EDGE).More())


def _free_bounds_have_edges(shape) -> bool:
    """True when ShapeAnalysis_FreeBounds finds a free-edge wire.

    A missing face on a box is a closed loop of free edges, so both
    the closed-wire and open-wire compounds count. Seam edges on a
    closed face do not: the analyzer ignores those.
    """
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds

    bounds = ShapeAnalysis_FreeBounds(shape)
    return (
        _compound_has_edges(bounds.GetClosedWires())
        or _compound_has_edges(bounds.GetOpenWires())
    )


def _shells(shape):
    """Unique shells on ``shape``, explorer order."""
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return [seen.FindKey(i) for i in range(1, seen.Size() + 1)]


def _closed_shell_results(reader):
    """Shapes the reader built from ``StepShape_ClosedShell`` entities.

    ``TopoDS_Shape.Closed()`` is not enough. A ``CLOSED_SHELL`` with
    one face deleted comes back as a shell whose ``Closed()`` flag is
    false, while the STEP entity is still a closed shell. The model
    is the record of what the file asked for.
    """
    from OCC.Core.TransferBRep import transferbrep

    model = reader.StepModel()
    process = reader.WS().TransferReader().TransientProcess()
    found = []
    for index in range(1, int(model.NbEntities()) + 1):
        entity = model.Value(index)
        if entity.DynamicType().Name() != "StepShape_ClosedShell":
            continue
        try:
            shape = transferbrep.ShapeResult(process, entity)
        except Exception:
            continue
        if shape is None or shape.IsNull():
            continue
        found.append(shape)
    return found


def _free_edge_targets(shape, reader):
    """Shells that are required to be closed, plus every solid.

    An open sheet and an ``OPEN_SHELL`` in a
    ``SHELL_BASED_SURFACE_MODEL`` are legal STEP and are not targets.
    A shell is a target when it belongs to a solid, when its
    ``Closed()`` flag is set, or when the reader built it from a
    ``CLOSED_SHELL`` entity. Loose shells are included, including
    when a solid is also present.
    """
    targets = [("solid", solid) for solid in _solids(shape)]
    seen = []

    def _add(kind, candidate):
        for previous in seen:
            try:
                if previous.IsSame(candidate):
                    return
            except Exception:
                continue
        seen.append(candidate)
        targets.append((kind, candidate))

    for shell in _shells(shape):
        try:
            flagged = bool(shell.Closed())
        except Exception:
            flagged = False
        if flagged:
            _add("CLOSED_SHELL", shell)
    if reader is not None:
        for shell in _closed_shell_results(reader):
            _add("CLOSED_SHELL", shell)
    return targets


def _free_edge_failure(shape, reader=None):
    """Name the free-edge check, or ``None`` when nothing closed is open.

    Solids, and shells the file marked closed, must have no free
    edges. A shape with no solid is not refused for that alone: a
    single-face sheet and an ``OPEN_SHELL`` both import.
    """
    hit_solid = False
    hit_closed = False
    for kind, target in _free_edge_targets(shape, reader):
        if not _free_bounds_have_edges(target):
            continue
        if kind == "solid":
            hit_solid = True
        else:
            hit_closed = True
    parts = []
    if hit_solid:
        parts.append("a solid has free edges (ShapeAnalysis_FreeBounds)")
    if hit_closed:
        parts.append(
            "a CLOSED_SHELL has free edges (ShapeAnalysis_FreeBounds)"
        )
    if not parts:
        return None
    return "; ".join(parts)


def _bbox_from_corners(x0, y0, z0, x1, y1, z1):
    from OCC.Core.Bnd import Bnd_Box

    box = Bnd_Box()
    box.Update(x0, y0, z0, x1, y1, z1)
    return box


def _bbox_diagonal_mm(shape) -> float:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    try:
        # ``useTriangulation`` and ``useShapeTolerance`` are both false.
        # ``Add`` pads the box by the shape tolerance, so a 3 mm
        # tolerance turns a 17.3 mm diagonal into 19.2 mm and loosens
        # the limit.
        brepbndlib.AddOptimal(shape, box, False, False)
    except Exception:
        # AddOptimal evaluates the surface. A revolved hyperbola
        # overflows ``cosh`` and raises. ``Add`` still builds a box;
        # shrink away the tolerance gap it stores so the diagonal
        # stays the geometric one.
        box = Bnd_Box()
        brepbndlib.Add(shape, box, False)
        if not box.IsVoid():
            try:
                gap = float(box.GetGap())
            except Exception:
                gap = 0.0
            if gap > 0.0:
                x0, y0, z0, x1, y1, z1 = box.Get()
                box = _bbox_from_corners(
                    x0 + gap, y0 + gap, z0 + gap,
                    x1 - gap, y1 - gap, z1 - gap,
                )
    if box.IsVoid():
        return 0.0
    x0, y0, z0, x1, y1, z1 = box.Get()
    return math.hypot(x1 - x0, y1 - y0, z1 - z0)


def _max_shape_tolerance(shape) -> float:
    """Largest vertex, edge, or face tolerance stored on ``shape``."""
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_ShapeTolerance

    # mode > 0 is the maximum. mode < 0 is the minimum. 0 is the average.
    return float(ShapeAnalysis_ShapeTolerance().Tolerance(shape, 1))


def _raise_if_imported_shape_unsound(shape, path, reader=None) -> None:
    """Refuse a transferred shape the reader has quietly repaired.

    ``BRepCheck_Analyzer`` alone misses the cases that matter: the
    reader already heals them, and the analyzer then reports valid.
    A ``CLOSED_SHELL`` missing a face and a vertex moved by
    millimetres both pass it.

    ``STEPControl_Reader`` still runs its own ``FixShape`` pass
    before this check. pythonocc does not wrap
    ``ShapeProcess::OperationsFlags`` or ``DE_ShapeFixParameters``,
    so that pass cannot be switched off from here. A face the file
    stored reversed is reoriented by the reader and does not reach
    this check.
    """
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    failures = []
    if not BRepCheck_Analyzer(shape).IsValid():
        failures.append("BRepCheck_Analyzer reports invalid")
    free_edges = _free_edge_failure(shape, reader)
    if free_edges is not None:
        failures.append(free_edges)
    diagonal = _bbox_diagonal_mm(shape)
    max_tol = _max_shape_tolerance(shape)
    limit = _MAX_TOLERANCE_OVER_DIAGONAL * diagonal
    if max_tol > limit:
        if diagonal > 0.0:
            ratio = f"{max_tol / diagonal:.6g}"
        else:
            ratio = "undefined"
        failures.append(
            f"max shape tolerance {max_tol:.6g} is over "
            f"1e-3 × the bbox diagonal {diagonal:.6g} "
            f"(tol/diag={ratio})"
        )
    if not failures:
        return
    raise StepImportError(
        f"STEP file {path} failed import validity: "
        + "; ".join(failures)
    )


def _xde_unwrapped_errors() -> tuple:
    """OCC wraps that are missing or unusable from Python."""
    errors = [ImportError, AttributeError]
    try:
        from OCC.Core.Exception import ClassNotWrappedError
    except ImportError:
        return tuple(errors)
    errors.append(ClassNotWrappedError)
    return tuple(errors)


def _omit_invisible_imported_shapes(shape, path, reader):
    """Drop standalone hidden construction; leave a clean file unchanged.

    NIST PMI files mark a related ``GEOMETRIC_CURVE_SET`` (and
    sometimes the solid itself) through presentation layers.
    That wireframe is product geometry the corpus pins — do not
    strip it. Only a top-level free shape with no faces, that is
    not a B-rep-related wireframe, is omitted.

    A failure in the XDE / presentation walk must not refuse the
    import — the transferred, already-validated shape is returned.
    """
    try:
        if not _reader_model_has_invisibility(reader):
            return shape
        protected = _related_product_wireframes(reader)
        invisible = []
        for item in _invisible_shapes_from_transfer(reader):
            if _usable_hidden_construction(item, protected):
                invisible.append(item)
        try:
            for item in _invisible_shapes_from_xde(path):
                if _usable_hidden_construction(item, protected):
                    invisible.append(item)
        except _xde_unwrapped_errors():
            pass
        except Exception:                          # noqa: BLE001
            pass
        if not invisible:
            return shape
        filtered = _drop_invisible_top_children(shape, invisible, protected)
        if filtered is None or filtered.IsNull():
            raise StepImportError(
                f"STEP file {path} has no visible geometry after "
                f"honouring INVISIBILITY"
            )
        return filtered
    except StepImportError:
        raise
    except _xde_unwrapped_errors():
        return shape
    except Exception:                              # noqa: BLE001
        return shape


def _usable_hidden_construction(item, protected) -> bool:
    """True when ``item`` is droppable hidden construction, not a body."""
    if item is None:
        return False
    try:
        if item.IsNull() or _is_face_bearing(item):
            return False
    except Exception:                              # noqa: BLE001
        return False
    return not _is_protected_wireframe(item, protected)


def _reader_model_has_invisibility(reader) -> bool:
    try:
        model = reader.StepModel()
        count = int(model.NbEntities())
    except Exception:                              # noqa: BLE001
        return False
    for index in range(1, count + 1):
        try:
            name = str(model.Value(index).DynamicType().Name())
        except Exception:                          # noqa: BLE001
            continue
        if 'Invisibility' in name or name == 'INVISIBILITY':
            return True
    return False


def _is_invisibility_entity(entity) -> bool:
    try:
        name = str(entity.DynamicType().Name())
    except Exception:                              # noqa: BLE001
        return False
    return 'Invisibility' in name or name == 'INVISIBILITY'


def _call0(obj, name):
    if obj is None:
        return None
    fn = getattr(obj, name, None)
    if not callable(fn):
        return None
    try:
        result = fn()
    except Exception:                              # noqa: BLE001
        return None
    if result is None:
        return None
    is_null = getattr(result, 'IsNull', None)
    if callable(is_null):
        try:
            if is_null():
                return None
        except Exception:                          # noqa: BLE001
            pass
    return result


def _indexed_values(obj, count_name, value_name) -> list:
    count_fn = getattr(obj, count_name, None)
    value_fn = getattr(obj, value_name, None)
    if not callable(count_fn) or not callable(value_fn):
        return []
    try:
        count = int(count_fn())
    except Exception:                              # noqa: BLE001
        return []
    values = []
    for index in range(1, count + 1):
        try:
            values.append(value_fn(index))
        except Exception:                          # noqa: BLE001
            continue
    return values


def _as_invisibility(entity):
    try:
        from OCC.Core.StepVisual import StepVisual_Invisibility
    except _xde_unwrapped_errors():
        return entity
    except Exception:                              # noqa: BLE001
        return entity
    downcast = getattr(StepVisual_Invisibility, 'DownCast', None)
    if not callable(downcast):
        return entity
    try:
        cast = downcast(entity)
    except Exception:                              # noqa: BLE001
        return entity
    if cast is None:
        return entity
    is_null = getattr(cast, 'IsNull', None)
    if callable(is_null):
        try:
            if is_null():
                return entity
        except Exception:                          # noqa: BLE001
            return entity
    return cast


def _invisibility_geometry(entity) -> list:
    entity = _as_invisibility(entity)
    geoms = []
    for item in _indexed_values(entity, 'NbInvisibleItems', 'InvisibleItemsValue'):
        styled = _call0(item, 'StyledItem') or item
        geom = _call0(styled, 'Item')
        if geom is not None:
            nested = _indexed_values(geom, 'NbItems', 'ItemsValue')
            geoms.extend(nested or [geom])
        layer = _call0(item, 'PresentationLayerAssignment') or (
            item if getattr(item, 'NbAssignedItems', None) else None
        )
        if layer is None:
            continue
        for layered in _indexed_values(
                layer, 'NbAssignedItems', 'AssignedItemsValue'):
            assigned = _call0(layered, 'RepresentationItem') or layered
            if assigned is not None:
                geoms.append(assigned)
    return geoms


def _invisible_shapes_from_transfer(reader) -> list:
    """Shapes this reader's process already bound to INVISIBILITY."""
    from OCC.Core.TransferBRep import transferbrep

    try:
        model = reader.StepModel()
        process = reader.WS().TransferReader().TransientProcess()
        count = int(model.NbEntities())
    except Exception:                              # noqa: BLE001
        return []
    found = []
    for index in range(1, count + 1):
        try:
            entity = model.Value(index)
        except Exception:                          # noqa: BLE001
            continue
        if not _is_invisibility_entity(entity):
            continue
        for geom in _invisibility_geometry(entity):
            try:
                result = transferbrep.ShapeResult(process, geom)
            except Exception:                      # noqa: BLE001
                continue
            if result is None or result.IsNull():
                continue
            found.append(result)
    return found


def _invisible_shapes_from_xde(path) -> list:
    """ColorTool / LayerTool invisibility from the XDE reader."""
    from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.XCAFApp import XCAFApp_Application
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    if not callable(STEPCAFControl_Reader):
        return []
    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document('MDTV-XCAF')
    app.NewDocument('MDTV-XCAF', doc)
    reader = STEPCAFControl_Reader()
    for name in ('SetColorMode', 'SetLayerMode'):
        setter = getattr(reader, name, None)
        if callable(setter):
            try:
                setter(True)
            except Exception:                      # noqa: BLE001
                pass
    status = reader.ReadFile(str(path))
    if status is False or int(status) == 0:
        return []
    if reader.Transfer(doc) is False:
        return []
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
    layer_tool = None
    getter = getattr(XCAFDoc_DocumentTool, 'LayerTool', None)
    if callable(getter):
        try:
            layer_tool = getter(doc.Main())
        except Exception:                          # noqa: BLE001
            layer_tool = None
    found = []
    for label in _tdf_labels(shape_tool, 'GetFreeShapes'):
        if _xde_label_hidden(color_tool, layer_tool, label):
            shape = _shape_of_label(shape_tool, label)
            if shape is not None:
                found.append(shape)
    if layer_tool is None:
        return found
    for layer in _tdf_labels(layer_tool, 'GetLayerLabels'):
        is_visible = getattr(layer_tool, 'IsVisible', None)
        try:
            hidden = callable(is_visible) and not bool(is_visible(layer))
        except Exception:                          # noqa: BLE001
            hidden = False
        if not hidden:
            continue
        for label in _tdf_labels(layer_tool, 'GetShapesOfLayer', layer):
            shape = _shape_of_label(shape_tool, label)
            if shape is not None:
                found.append(shape)
    return found


def _tdf_labels(tool, name, *extra) -> list:
    if tool is None:
        return []
    getter = getattr(tool, name, None)
    if not callable(getter):
        return []
    from OCC.Core.TDF import TDF_LabelSequence
    try:
        seq = TDF_LabelSequence()
        getter(*(extra + (seq,)))
    except TypeError:
        try:
            seq = getter(*extra)
        except Exception:                          # noqa: BLE001
            return []
    except Exception:                              # noqa: BLE001
        return []
    length_fn = getattr(seq, 'Length', None)
    value_fn = getattr(seq, 'Value', None)
    if not callable(length_fn) or not callable(value_fn):
        return []
    labels = []
    for index in range(1, int(length_fn()) + 1):
        try:
            labels.append(value_fn(index))
        except Exception:                          # noqa: BLE001
            continue
    return labels


def _xde_label_hidden(color_tool, layer_tool, label) -> bool:
    is_visible = getattr(color_tool, 'IsVisible', None)
    if callable(is_visible):
        try:
            if not bool(is_visible(label)):
                return True
        except Exception:                          # noqa: BLE001
            pass
    if layer_tool is None:
        return False
    layers = _tdf_labels(layer_tool, 'GetLayers', label)
    if not layers:
        return False
    vis = getattr(layer_tool, 'IsVisible', None)
    if not callable(vis):
        return False
    flags = []
    for layer in layers:
        try:
            flags.append(bool(vis(layer)))
        except Exception:                          # noqa: BLE001
            continue
    return bool(flags) and not any(flags)


def _shape_of_label(shape_tool, label):
    getter = getattr(shape_tool, 'GetShape', None)
    if not callable(getter):
        return None
    try:
        shape = getter(label)
    except Exception:                              # noqa: BLE001
        return None
    if shape is None:
        return None
    is_null = getattr(shape, 'IsNull', None)
    if callable(is_null):
        try:
            if is_null():
                return None
        except Exception:                          # noqa: BLE001
            pass
    return shape


def _related_product_wireframes(reader) -> list:
    """Wireframe representations related to a B-rep of the same product.

    NIST CTC/FTC files hang a ``GEOMETRICALLY_BOUNDED_WIREFRAME``
    off the same ``SHAPE_REPRESENTATION`` as the advanced B-rep.
    INVISIBILITY there is presentation, not a second body to drop.
    """
    from OCC.Core.TransferBRep import transferbrep

    try:
        model = reader.StepModel()
        process = reader.WS().TransferReader().TransientProcess()
        count = int(model.NbEntities())
    except Exception:                              # noqa: BLE001
        return []
    relationships = []
    wireframes = []
    breps = []
    for index in range(1, count + 1):
        try:
            entity = model.Value(index)
            name = str(entity.DynamicType().Name())
        except Exception:                          # noqa: BLE001
            continue
        if 'ShapeRepresentationRelationship' in name:
            relationships.append(entity)
        if (
            'GeometricallyBoundedWireframe' in name
            or name.endswith('GeometricCurveSet')
            or name == 'StepShape_GeometricCurveSet'
        ):
            wireframes.append(entity)
        if 'AdvancedBrepShapeRepresentation' in name:
            breps.append(entity)
    pairs = []
    for rel in relationships:
        left = _call0(rel, 'Rep1')
        right = _call0(rel, 'Rep2')
        if left is None or right is None:
            continue
        pairs.append((left, right))
    related = []
    for wire in wireframes:
        if _representation_reaches(wire, breps, pairs):
            related.append(wire)
            related.extend(_representation_items(wire))
    found = []
    for entity in related:
        try:
            result = transferbrep.ShapeResult(process, entity)
        except Exception:                          # noqa: BLE001
            continue
        if result is None or result.IsNull():
            continue
        found.append(result)
    return found


def _representation_reaches(start, targets, pairs) -> bool:
    """True when ``start`` shares a relationship chain with a B-rep."""
    if not targets or not pairs:
        return False
    target_ids = {id(item) for item in targets}
    seen = {id(start)}
    stack = [start]
    while stack:
        current = stack.pop()
        if id(current) in target_ids or _entity_is_brep_rep(current):
            return True
        for left, right in pairs:
            neighbour = None
            if _same_entity(current, left):
                neighbour = right
            elif _same_entity(current, right):
                neighbour = left
            if neighbour is None or id(neighbour) in seen:
                continue
            seen.add(id(neighbour))
            stack.append(neighbour)
    return False


def _same_entity(left, right) -> bool:
    if left is None or right is None:
        return False
    if left is right:
        return True
    try:
        if left == right:
            return True
    except Exception:                              # noqa: BLE001
        pass
    is_same = getattr(left, 'IsSame', None)
    if callable(is_same):
        try:
            return bool(is_same(right))
        except Exception:                          # noqa: BLE001
            return False
    return id(left) == id(right)


def _representation_items(entity) -> list:
    return _indexed_values(entity, 'NbItems', 'ItemsValue')


def _entity_is_wireframe_rep(entity) -> bool:
    try:
        name = str(entity.DynamicType().Name())
    except Exception:                              # noqa: BLE001
        return False
    return (
        'GeometricallyBoundedWireframe' in name
        or 'GeometricCurveSet' in name
    )


def _entity_is_brep_rep(entity) -> bool:
    try:
        name = str(entity.DynamicType().Name())
    except Exception:                              # noqa: BLE001
        return False
    return 'AdvancedBrep' in name or 'ManifoldSolidBrep' in name


def _is_protected_wireframe(shape, protected) -> bool:
    if not protected:
        return False
    if _same_as_any(shape, protected):
        return True
    return _contained_in_any(shape, protected)


def _drop_invisible_top_children(shape, invisible, protected):
    """Omit standalone hidden free shapes; keep related product wireframe.

    Do not recurse into a curve-set compound to peel individual
    INVISIBILITY-styled edges — that is the NIST PMI pattern.
    """
    if shape is None or shape.IsNull():
        return None
    if _is_protected_wireframe(shape, protected):
        return shape
    if not _is_compound_kind(shape):
        if _should_drop_top_child(shape, invisible, protected):
            return None
        return shape
    has_solid = _is_face_bearing(shape)
    kept = []
    for child in _iter_direct_children(shape):
        if _is_protected_wireframe(child, protected):
            kept.append(child)
            continue
        if has_solid and _looks_like_product_wireframe(child):
            kept.append(child)
            continue
        if _should_drop_top_child(child, invisible, protected):
            continue
        kept.append(child)
    if not kept:
        return None
    if len(kept) == 1:
        return kept[0]
    return _make_compound(kept)


def _looks_like_product_wireframe(shape) -> bool:
    """A multi-edge free compound next to a solid is NIST-style wireframe."""
    if _is_face_bearing(shape):
        return False
    return _edge_count(shape) > 1


def _edge_count(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    try:
        walk = TopExp_Explorer(shape, TopAbs_EDGE)
    except Exception:                              # noqa: BLE001
        return 0
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return int(seen.Size())


def _should_drop_top_child(shape, invisible, protected) -> bool:
    if _is_face_bearing(shape) or _is_protected_wireframe(shape, protected):
        return False
    return _same_as_any(shape, invisible)


def _same_as_any(shape, others) -> bool:
    for other in others:
        try:
            if shape.IsSame(other) or shape.IsPartner(other):
                return True
        except Exception:                          # noqa: BLE001
            continue
    return False


def _contained_in_any(shape, others) -> bool:
    from OCC.Core.TopExp import TopExp_Explorer

    try:
        kind = shape.ShapeType()
    except Exception:                              # noqa: BLE001
        return False
    for other in others:
        if _is_face_bearing(other):
            continue
        try:
            walk = TopExp_Explorer(other, kind)
        except Exception:                          # noqa: BLE001
            continue
        while walk.More():
            current = walk.Current()
            try:
                if current.IsSame(shape) or current.IsPartner(shape):
                    return True
            except Exception:                      # noqa: BLE001
                pass
            walk.Next()
    return False


def _is_compound_kind(shape) -> bool:
    from OCC.Core.TopAbs import TopAbs_COMPOUND, TopAbs_COMPSOLID

    try:
        return shape.ShapeType() in (TopAbs_COMPOUND, TopAbs_COMPSOLID)
    except Exception:                              # noqa: BLE001
        return False


def _is_face_bearing(shape) -> bool:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    try:
        return bool(TopExp_Explorer(shape, TopAbs_FACE).More())
    except Exception:                              # noqa: BLE001
        return False


def _iter_direct_children(shape):
    from OCC.Core.TopoDS import TopoDS_Iterator

    walk = TopoDS_Iterator(shape)
    while walk.More():
        yield walk.Value()
        walk.Next()


def _make_compound(shapes):
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for item in shapes:
        builder.Add(compound, item)
    return compound


def read_step_compound(
    path,
    *,
    fast_import: bool = False,
    progress_callback=None,
    content_hash: Optional[str] = None,
):
    """Read every STEP root into one compound.

    STEP files are routinely multi-root. Taking root one silently
    drops the rest. This iterates ``TransferRoot`` / ``Shape`` and
    compounds them, the way the outline records the gotcha.

    Returns ``(shape, n_roots)``. A single-root file returns that
    root's shape rather than a one-child compound.

    Parameters
    ----------
    path : path-like
        Path to the STEP file.
    fast_import : bool, optional
        When ``True``, skips the expensive ``BRepCheck_Analyzer``,
        ``ShapeAnalysis_FreeBounds``, and XDE invisibility passes for
        very large multi-solid vendor STEP files (#4810). Default ``False``.
    progress_callback : callable, optional
        Optional ``callback(stage: str, current: int, total: int)`` invoked
        at ``'read_file'``, each ``'transfer_root'``, ``'validate'``, and
        ``'done'`` (#4810).
    content_hash : str, optional
        Pre-computed ``sha256:...`` content hash used to memoise repeated
        reads of identical STEP bytes within a session (#4810).
    """
    if not occ_available():
        raise StepImportUnavailableError(
            "pythonocc-core is required to read a STEP file. "
            "Install pythonocc-core with: "
            "conda install -c conda-forge pythonocc-core"
        )

    def _emit(stage: str, current: int, total: int) -> None:
        if progress_callback is not None:
            progress_callback(stage, current, total)

    from OCC.Core.STEPControl import STEPControl_Reader

    cache_key = None
    if _step_import_cache_enabled():
        try:
            digest = str(content_hash) if content_hash is not None else hash_step_file(path)
            cache_key = (
                str(Path(path).resolve()),
                digest,
                bool(fast_import),
                id(STEPControl_Reader.ReadFile),
                id(STEPControl_Reader.TransferRoot),
            )
        except OSError:
            cache_key = None
    if cache_key is not None:
        with _STEP_COMPOUND_CACHE_LOCK:
            cached = _STEP_COMPOUND_CACHE.get(cache_key)
            if cached is not None:
                _STEP_COMPOUND_CACHE.move_to_end(cache_key)
        if cached is not None:
            # Return an independent copy (without copying triangulation) so
            # downstream meshing calls never mutate another caller's cached
            # TShape (#4810, test_insert_memo).
            from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy
            cached_shape, cached_roots = cached
            copied = BRepBuilderAPI_Copy(cached_shape, True, False).Shape()
            _emit('done', 1, 1)
            return copied, cached_roots

    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.TopoDS import TopoDS_Compound

    _emit('read_file', 0, 1)
    reader = _reader_call(
        f"STEPControl_Reader failed for {path}",
        STEPControl_Reader,
    )
    status = _reader_call(
        f"STEPControl_Reader.ReadFile failed for {path}",
        lambda: reader.ReadFile(str(path)),
    )
    if int(status) != int(IFSelect_RetDone):
        raise StepImportError(
            f"STEPControl_Reader.ReadFile failed for {path} "
            f"(status={status})"
        )
    _emit('read_file', 1, 1)

    n_roots = _reader_call(
        f"STEPControl_Reader.NbRootsForTransfer failed for {path}",
        lambda: int(reader.NbRootsForTransfer()),
    )
    if n_roots < 1:
        raise StepImportError(f"STEP file {path} has no transferable roots")

    shapes = []
    for index in range(1, n_roots + 1):
        ok = _reader_call(
            f"STEPControl_Reader.TransferRoot({index}) failed for {path}",
            lambda index=index: reader.TransferRoot(index),
        )
        # ``False`` and ``0`` are both a failed transfer. A truthy
        # status (``True`` or ``1``) is success. Identity-compare
        # against ``False`` would let an integer 0 through.
        if not ok:
            raise StepImportError(
                f"STEPControl_Reader.TransferRoot({index}) failed for {path}"
            )
        shape = _reader_call(
            f"STEPControl_Reader.Shape({index}) failed for {path}",
            lambda index=index: reader.Shape(index),
        )
        if shape is None or shape.IsNull():
            raise StepImportError(
                f"STEPControl_Reader.Shape({index}) is null for {path}"
            )
        shapes.append(shape)
        _emit('transfer_root', index, n_roots)

    if n_roots == 1:
        shape = shapes[0]
    else:
        builder = BRep_Builder()
        shape = TopoDS_Compound()
        builder.MakeCompound(shape)
        for item in shapes:
            builder.Add(shape, item)
    if not fast_import:
        _emit('validate', 0, 1)
        _raise_if_imported_shape_unsound(shape, path, reader)
        shape = _omit_invisible_imported_shapes(shape, path, reader)
        _emit('validate', 1, 1)

    result = (shape, n_roots)
    if cache_key is not None:
        with _STEP_COMPOUND_CACHE_LOCK:
            _STEP_COMPOUND_CACHE[cache_key] = result
            _STEP_COMPOUND_CACHE.move_to_end(cache_key)
            while len(_STEP_COMPOUND_CACHE) > _STEP_COMPOUND_CACHE_MAX:
                _STEP_COMPOUND_CACHE.popitem(last=False)
    _emit('done', 1, 1)
    return result


def iter_faces(shape):
    """Unique ``TopoDS_Face`` objects on ``shape``, explorer order."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return [seen.FindKey(i) for i in range(1, seen.Size() + 1)]


def surface_kind_name(occ_face) -> str:
    """Kind prefix for one face: ``plane``, ``cylinder``, ``cone``, …"""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface

    kind = BRepAdaptor_Surface(occ_face).GetType()
    return _surface_kind_table().get(kind, 'other')


def require_known_s1_naming(value) -> int:
    """``1`` or ``2``. Anything else is a loud refusal, not a silent v2."""
    version = int(value)
    if version not in (S1_NAMING_V1, S1_NAMING_V2):
        raise StepImportError(
            f's1_naming={version} is not a known S1 naming version '
            f'({S1_NAMING_V1} or {S1_NAMING_V2}).'
        )
    return version


def import_s1_naming(node=None, s1_naming=None) -> int:
    """Naming version for one import: explicit, then the node, else v1.

    Unstamped files are v1. This function does not write the param
    back onto the node — a v1 file must not be silently restamped.
    Unknown versions raise :class:`StepImportError`.
    """
    if s1_naming is not None:
        return require_known_s1_naming(s1_naming)
    if node is None:
        return S1_NAMING_V1
    params = getattr(node, 'params', None) or {}
    value = params.get(S1_NAMING_PARAM)
    if value is None:
        return S1_NAMING_V1
    return require_known_s1_naming(value)


@dataclass(frozen=True)
class _ImportFaceRecord:
    """One imported face's naming measurements.

    ``face`` is the OCC wrapper when the record came from a shape;
    tests may omit it. ``tag`` is a test identity and is not part
    of the sort key.
    """

    kind: str
    area: float
    centroid: tuple
    normal: tuple = (0.0, 0.0, 0.0)
    bbox_min: tuple = (0.0, 0.0, 0.0)
    convex: float = 0.0
    face: object = None
    tag: str = ''


def _area_cluster_close(
    left: float, right: float, rel: float = _FACE_AREA_CLUSTER_REL,
) -> bool:
    """True when two areas sit in one relative cluster."""
    scale = max(abs(left), abs(right))
    if scale == 0.0:
        return left == right
    return abs(left - right) <= rel * scale


def _abs_cluster_close(tol: float):
    """Absolute-band closer for one axis of centroid / direction / bbox."""

    def close(left: float, right: float) -> bool:
        return abs(left - right) <= tol

    return close


def _union_find(n: int):
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[rj] = ri

    return find, union


def _cluster_ranks_1d(values: list[float], close) -> list[int]:
    """Single-linkage ranks on a 1-D sequence.

    Adjacent values after a sort that ``close`` accepts join one
    cluster (A~B and B~C chain even when A is not close to C).
    Cluster order is ``(min, max, mean)`` of the values — no
    explorer index, no ``min(members)``.
    """
    n = len(values)
    if n == 0:
        return []
    find, union = _union_find(n)
    order = sorted(range(n), key=lambda i: values[i])
    for left, right in zip(order, order[1:]):
        if close(values[left], values[right]):
            union(left, right)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    def _cluster_order_key(root: int):
        vals = [values[i] for i in groups[root]]
        return (min(vals), max(vals), sum(vals) / len(vals))

    ranked = sorted(groups, key=_cluster_order_key)
    rank = {root: index for index, root in enumerate(ranked)}
    return [rank[find(i)] for i in range(n)]


def _import_name_keys(
    records: list[_ImportFaceRecord], bbox_diag: float,
) -> list[tuple]:
    """v2 sort key per record: 11 cluster ranks, then exact floats.

    Ranks: area, per-axis centroid, then cluster-ranked tie
    components (normal / axis, bbox min, convex sign). After
    those ranks the exact measured ``(area, cx, cy, cz, nx, ny,
    nz, xmin, ymin, zmin, convex)`` so two faces that share every
    rank do not fall back to explorer order. Only bit-identical
    faces still tie.

    The #2854 hop digest folds the four primary ranks
    ``key[:4]`` (area, x, y, z) — not the seven tie-break ranks
    and not this exact-float suffix. Hop residual moves last-bit
    floats without renaming; pairing is the swap guard when two
    faces share those four ranks.
    """
    n = len(records)
    if n == 0:
        return []
    area_ranks = _cluster_ranks_1d(
        [rec.area for rec in records], _area_cluster_close)
    if bbox_diag > 0.0:
        centroid_tol = _FACE_CENTROID_DIAG_REL * bbox_diag
    else:
        centroid_tol = 0.0
    axis_close = _abs_cluster_close(centroid_tol)
    x_ranks = _cluster_ranks_1d(
        [rec.centroid[0] for rec in records], axis_close)
    y_ranks = _cluster_ranks_1d(
        [rec.centroid[1] for rec in records], axis_close)
    z_ranks = _cluster_ranks_1d(
        [rec.centroid[2] for rec in records], axis_close)
    dir_close = _abs_cluster_close(_FACE_DIRECTION_CLUSTER_ABS)
    nx_ranks = _cluster_ranks_1d(
        [rec.normal[0] for rec in records], dir_close)
    ny_ranks = _cluster_ranks_1d(
        [rec.normal[1] for rec in records], dir_close)
    nz_ranks = _cluster_ranks_1d(
        [rec.normal[2] for rec in records], dir_close)
    xmin_ranks = _cluster_ranks_1d(
        [rec.bbox_min[0] for rec in records], axis_close)
    ymin_ranks = _cluster_ranks_1d(
        [rec.bbox_min[1] for rec in records], axis_close)
    zmin_ranks = _cluster_ranks_1d(
        [rec.bbox_min[2] for rec in records], axis_close)
    convex_ranks = _cluster_ranks_1d(
        [rec.convex for rec in records],
        _abs_cluster_close(_FACE_CONVEX_CLUSTER_ABS),
    )
    return [
        (
            area_ranks[i],
            x_ranks[i], y_ranks[i], z_ranks[i],
            nx_ranks[i], ny_ranks[i], nz_ranks[i],
            xmin_ranks[i], ymin_ranks[i], zmin_ranks[i],
            convex_ranks[i],
            rec.area,
            rec.centroid[0], rec.centroid[1], rec.centroid[2],
            rec.normal[0], rec.normal[1], rec.normal[2],
            rec.bbox_min[0], rec.bbox_min[1], rec.bbox_min[2],
            rec.convex,
        )
        for i, rec in enumerate(records)
    ]


def _order_import_records(
    records: list[_ImportFaceRecord], bbox_diag: float,
) -> list[_ImportFaceRecord]:
    """v2 name order: ranks, then exact floats. No explorer index.

    Only bit-identical faces still tie (stable-sort residual);
    those cannot be told apart.
    """
    if not records:
        return []
    keys = _import_name_keys(records, bbox_diag)
    return [records[i] for i in sorted(range(len(records)), key=lambda i: keys[i])]


def _order_import_records_v1(
    records: list[_ImportFaceRecord],
) -> list[_ImportFaceRecord]:
    """v1 name order: exact ``(area, cx, cy, cz)``, same as main.

    Python's stable sort is the implicit tie-break when those
    tuples are bit-identical — that is the old algorithm.
    """
    return sorted(records, key=lambda rec: (rec.area,) + tuple(rec.centroid))


def _canonical_axis(x: float, y: float, z: float) -> tuple:
    """Axis with a stable sense (largest-magnitude component ≥ 0).

    First-nonzero sense flips when a ±1e-17 leading component
    changes sign. The largest component is the axis; a last-bit
    on a near-zero lead cannot reverse it.

    A ~45° axis has two (or three) near-equal magnitudes. Those
    sit in one peak cluster (rel ``1e-6``, or the direction
    cluster band). The earliest axis (X, then Y, then Z) breaks
    the tie, so a last-bit swap of which component is larger
    cannot negate the vector.
    """
    comps = (float(x), float(y), float(z))
    mags = (abs(comps[0]), abs(comps[1]), abs(comps[2]))
    peak = max(mags)
    if peak == 0.0:
        return (0.0, 0.0, 0.0)
    thresh = max(
        peak * (1.0 - 1e-6),
        peak - _FACE_DIRECTION_CLUSTER_ABS,
    )
    idx = next(i for i in range(3) if mags[i] >= thresh)
    if comps[idx] < 0.0:
        return (-comps[0], -comps[1], -comps[2])
    return comps


def _cross3(a, b) -> tuple:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _cylinder_convex_sign(occ_face) -> float:
    """+1 pin (normal away from the axis), −1 hole (toward it).

    Coaxial cylinders that share area and centroid (a line-to-line
    pin/hole) need this sign; axis sense alone cannot tell them
    apart. Non-cylinders return 0.
    """
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_REVERSED
        from OCC.Core.gp import gp_Pnt, gp_Vec

        adapt = BRepAdaptor_Surface(occ_face)
        if adapt.GetType() != GeomAbs_Cylinder:
            return 0.0
        cyl = adapt.Cylinder()
        loc = cyl.Location()
        direction = cyl.Axis().Direction()
        u = 0.5 * (adapt.FirstUParameter() + adapt.LastUParameter())
        v = 0.5 * (adapt.FirstVParameter() + adapt.LastVParameter())
        point = gp_Pnt()
        d1u = gp_Vec()
        d1v = gp_Vec()
        adapt.D1(u, v, point, d1u, d1v)
        normal = _cross3(
            (d1u.X(), d1u.Y(), d1u.Z()),
            (d1v.X(), d1v.Y(), d1v.Z()),
        )
        unit = _unit3(normal)
        if unit is None:
            return 0.0
        if occ_face.Orientation() == TopAbs_REVERSED:
            unit = (-unit[0], -unit[1], -unit[2])
        ax, ay, az = loc.X(), loc.Y(), loc.Z()
        dx, dy, dz = direction.X(), direction.Y(), direction.Z()
        px, py, pz = point.X(), point.Y(), point.Z()
        axial = (px - ax) * dx + (py - ay) * dy + (pz - az) * dz
        radial = _unit3((
            px - ax - axial * dx,
            py - ay - axial * dy,
            pz - az - axial * dz,
        ))
        if radial is None:
            return 0.0
        dot = (
            unit[0] * radial[0]
            + unit[1] * radial[1]
            + unit[2] * radial[2]
        )
        if dot == 0.0:
            return 0.0
        return 1.0 if dot > 0.0 else -1.0
    except Exception:
        return 0.0


def _face_tie_break_key(occ_face) -> tuple:
    """Measured ``(nx, ny, nz, xmin, ymin, zmin)``.

    Planes keep the oriented normal (opposite slab faces stay
    distinct). Cylinders, cones and tori use a largest-component
    sense-canonical axis. Other kinds use the mid-UV normal when
    the adaptor yields one. The bbox minimum corner is measured
    here; v2 cluster-ranks each component rather than sorting
    these exact floats.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.GeomAbs import (
        GeomAbs_Cone,
        GeomAbs_Cylinder,
        GeomAbs_Plane,
        GeomAbs_Torus,
    )
    from OCC.Core.TopAbs import TopAbs_REVERSED

    nx = ny = nz = 0.0
    try:
        adapt = BRepAdaptor_Surface(occ_face)
        kind = adapt.GetType()
        if kind == GeomAbs_Plane:
            direction = adapt.Plane().Axis().Direction()
            nx, ny, nz = direction.X(), direction.Y(), direction.Z()
            if occ_face.Orientation() == TopAbs_REVERSED:
                nx, ny, nz = -nx, -ny, -nz
        elif kind == GeomAbs_Cylinder:
            direction = adapt.Cylinder().Axis().Direction()
            nx, ny, nz = _canonical_axis(
                direction.X(), direction.Y(), direction.Z())
        elif kind == GeomAbs_Cone:
            direction = adapt.Cone().Axis().Direction()
            nx, ny, nz = _canonical_axis(
                direction.X(), direction.Y(), direction.Z())
        elif kind == GeomAbs_Torus:
            direction = adapt.Torus().Axis().Direction()
            nx, ny, nz = _canonical_axis(
                direction.X(), direction.Y(), direction.Z())
        else:
            u = 0.5 * (adapt.FirstUParameter() + adapt.LastUParameter())
            v = 0.5 * (adapt.FirstVParameter() + adapt.LastVParameter())
            from OCC.Core.gp import gp_Pnt, gp_Vec
            point = gp_Pnt()
            d1u = gp_Vec()
            d1v = gp_Vec()
            adapt.D1(u, v, point, d1u, d1v)
            normal = _cross3(
                (d1u.X(), d1u.Y(), d1u.Z()),
                (d1v.X(), d1v.Y(), d1v.Z()),
            )
            unit = _unit3(normal)
            if unit is not None:
                nx, ny, nz = unit
                if occ_face.Orientation() == TopAbs_REVERSED:
                    nx, ny, nz = -nx, -ny, -nz
    except Exception:
        nx = ny = nz = 0.0

    xmin = ymin = zmin = 0.0
    try:
        box = Bnd_Box()
        try:
            brepbndlib.AddOptimal(occ_face, box, False, False)
        except Exception:
            box = Bnd_Box()
            brepbndlib.Add(occ_face, box, False)
        if not box.IsVoid():
            xmin, ymin, zmin, _x1, _y1, _z1 = box.Get()
    except Exception:
        xmin = ymin = zmin = 0.0
    return (float(nx), float(ny), float(nz),
            float(xmin), float(ymin), float(zmin))


def _record_import_face(occ_face, *, with_tie: bool = True):
    """Build a naming record from one OCC face."""
    kind = surface_kind_name(occ_face)
    area, cx, cy, cz = face_sort_key(occ_face)
    if with_tie:
        nx, ny, nz, xmin, ymin, zmin = _face_tie_break_key(occ_face)
        convex = _cylinder_convex_sign(occ_face) if kind == 'cylinder' else 0.0
    else:
        nx = ny = nz = xmin = ymin = zmin = convex = 0.0
    return _ImportFaceRecord(
        kind=kind,
        area=float(area),
        centroid=(float(cx), float(cy), float(cz)),
        normal=(float(nx), float(ny), float(nz)),
        bbox_min=(float(xmin), float(ymin), float(zmin)),
        convex=float(convex),
        face=occ_face,
    )


def face_sort_key(occ_face) -> tuple:
    """Measured ``(area, cx, cy, cz)`` — exact floats, no rounding.

    Re-reading identical bytes with the same reader yields
    bit-identical values. v1 names sort this tuple exactly (main).
    v2 clusters the measurements and sorts integer ranks — a
    Kenforma re-export moves last-bit values enough to swap two
    near-equal faces under an exact compare, and a rounded key
    would flip the same pair across a quantum boundary.
    """
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(occ_face, props)
    centre = props.CentreOfMass()
    return (props.Mass(), centre.X(), centre.Y(), centre.Z())


def named_import_face_pairs(
    shape, feature_name: str, *, node=None, s1_naming=None,
) -> list[tuple]:
    """``(Feature.plane_0, occ_face)`` … in registry order.

    v1 (unstamped, or ``s1_naming=1``): exact
    ``(area, cx, cy, cz)`` — same refs as main. v2: clustered
    area, per-axis centroid ranks, then cluster-ranked
    tie-break, then exact measured floats (no explorer-index
    fallback; only bit-identical faces still tie). Adding a
    cylinder does not renumber the planes. This is the identity
    pairing drawings HLR and ``NamedFace.occ_face`` use — not a
    scored guess.
    """
    version = import_s1_naming(node=node, s1_naming=s1_naming)
    with_tie = version == S1_NAMING_V2
    grouped: dict[str, list] = {}
    faces = iter_faces(shape)
    native_fp = None
    if not with_tie and faces:
        try:
            from kenforma._native.occ_bridge import extract_face_fingerprints_native

            cand = extract_face_fingerprints_native(shape)
            if cand is not None and int(cand.get('n_faces', -1)) == len(faces):
                native_fp = cand
        except Exception:
            native_fp = None

    if native_fp is not None:
        kind_table = _surface_kind_table()
        surf_types = native_fp['surf_types']
        props = native_fp['props']
        for idx, face in enumerate(faces):
            kind = kind_table.get(int(surf_types[idx]), 'other')
            row = props[idx]
            rec = _ImportFaceRecord(
                kind=kind,
                area=float(row[0]),
                centroid=(float(row[1]), float(row[2]), float(row[3])),
                normal=(0.0, 0.0, 0.0),
                bbox_min=(0.0, 0.0, 0.0),
                convex=0.0,
                face=face,
            )
            grouped.setdefault(kind, []).append(rec)
    else:
        for face in faces:
            rec = _record_import_face(face, with_tie=with_tie)
            grouped.setdefault(rec.kind, []).append(rec)

    diagonal = _bbox_diagonal_mm(shape) if with_tie else 0.0
    pairs: list[tuple] = []
    for kind in sorted(grouped):
        items = grouped[kind]
        if with_tie:
            ordered = _order_import_records(items, diagonal)
        else:
            ordered = _order_import_records_v1(items)
        for index, rec in enumerate(ordered):
            pairs.append((f'{feature_name}.{kind}_{index}', rec.face))
    return pairs


def named_import_identifiers(
    shape, feature_name: str, *, node=None, s1_naming=None,
) -> list[str]:
    """``Feature.plane_0``, ``Feature.cylinder_0``, … in registry order.

    Versioned like :func:`named_import_face_pairs`. Adding a
    cylinder does not renumber the planes.
    """
    return [
        name for name, _face in named_import_face_pairs(
            shape, feature_name, node=node, s1_naming=s1_naming)
    ]


def face_identity_key(occ_face) -> tuple:
    """Exact ``(kind, area, cx, cy, cz)`` used to find a face again.

    Not rounded. Colour consume uses a local 6-decimal quantum
    (``_color_identity_key``); rounding here would flip S1
    names across a last-bit boundary.
    """
    return (surface_kind_name(occ_face),) + face_sort_key(occ_face)


def same_occ_face(left, right) -> bool:
    """True when two pythonocc face wrappers are the same shape.

    ``is`` is not enough. ``TopExp_Explorer`` and
    ``TopTools_IndexedMapOfShape`` return distinct wrappers for one
    ``TopoDS_Face``. HLR's invert has to use ``IsSame``.
    """
    if left is right:
        return True
    if left is None or right is None:
        return False
    try:
        return bool(left.IsSame(right))
    except Exception:
        return False


def same_surface_identity(left, right) -> bool:
    """True when two faces lie on the same underlying surface.

    A fillet, chamfer, through-cut, revolving cut, or shell
    shrinks an imported face: area and centroid move, the
    surface equation does not.
    A draft *replaces* the plane equation (or a cylinder's
    with the predicted cone when pull is parallel to the
    axis); remnant naming still uses surface identity of
    that prediction (see :func:`predicted_drafted_import_attrs`).
    Opposite faces
    of a slab are *not* the same surface — outward normals
    disagree.     An extruded ellipse (vane / impeller lateral)
    matches on the infinite extrusion, not the remnant area.
    A circle extruded along its own axis reports as a
    cylinder, so the same infinite-axis / radius compare
    keeps ``Housing.extrusion_N`` after a fillet. A line
    extruded along a non-parallel pull reports as a plane,
    so the same point / normal compare keeps that
    ``Housing.extrusion_N`` after a fillet. A revolved
    ellipse matches on the infinite revolution
    (axis line + generating oval); the basis centre may rotate
    around the axis but must not slide along it. A circle
    revolved     about a line reports as a sphere or torus, so
    the same centre / axis / radii compare keeps
    ``Housing.revolution_N`` after a fillet. A
    RectangularTrimmedSurface wrap of that leftover peels
    to the same analytic (MakeFace / vendor STEP). A line
    revolved about a line reports as a cylinder or cone, so
    the same axis / radius or apex / half-angle compare keeps
    that name after a fillet.     An OffsetSurface of a plane /
    cylinder / cone / sphere / torus reports that analytic, so the
    same plane / cylinder / cone / sphere / torus compare keeps
    ``Housing.offset_N`` after a fillet. A cone leftover peels
    any RectangularTrimmedSurface wrap first (MakeFace /
    vendor STEP). An OffsetSurface of a SurfaceOfLinearExtrusion
    leftover (line → plane, circle → cylinder) peels the same
    wrap and keeps that name via the offset plane or cylinder.
    An OffsetSurface of a SurfaceOfRevolution leftover
    (circle → sphere / torus, line → cylinder / cone) peels
    the same wrap and keeps that name via the offset
    analytic.     An OffsetSurface of a torus leftover peels
    the same wrap and keeps ``Housing.offset_N`` via the
    grown torus. An OffsetSurface of a sphere leftover
    peels the same wrap and keeps ``Housing.offset_N`` via
    the grown sphere. An OffsetSurface of a cone leftover
    (canonic cone, or revolution of an intersecting line)
    peels the same wrap and keeps ``Housing.offset_N`` via
    the slid cone. An OffsetSurface of a plane leftover
    (canonic plane, or extrusion of a non-parallel line)
    peels the same wrap and keeps ``Housing.offset_N`` via
    the slid plane. An OffsetSurface of a cylinder leftover
    (canonic cylinder, or extrusion of a circle along its
    axis) peels the same wrap and keeps ``Housing.offset_N``
    via the grown cylinder.     An OffsetSurface of an
    extruded-ellipse leftover peels the same wrap and
    keeps ``Housing.offset_N`` via the basis oval +
    leftover offset (do not invent grown major /
    minor). An OffsetSurface of a revolved-ellipse
    leftover peels the same wrap and keeps that name
    via the basis oval + leftover offset. An
    OffsetSurface of an extruded-hyperbola leftover
    peels the same wrap and keeps ``Housing.offset_N``
    via the basis hyperbola + leftover offset (do
    not invent grown major / minor). An OffsetSurface
    of a revolved-hyperbola leftover peels the same
    wrap and keeps that name via the basis hyperbola
    + leftover offset (do not invent grown major /
    minor).     An OffsetSurface of an extruded-parabola leftover
    peels the same wrap and keeps ``Housing.offset_N``
    via the basis parabola + leftover offset (do
    not invent a grown focal). An OffsetSurface
    of a revolved-parabola leftover peels the same
    wrap and keeps that name via the basis parabola
    + leftover offset (do not invent a grown
    focal). An OffsetSurface of an extruded-bezier leftover
    peels the same wrap and keeps ``Housing.offset_N``
    via the basis bezier + leftover offset (do
    not invent grown poles). An OffsetSurface of a
    revolved-bezier leftover peels the same wrap and
    keeps that name via the basis bezier + leftover
    offset (do not invent grown poles). An OffsetSurface
    of a BezierSurface leftover peels the same wrap and
    keeps ``Housing.offset_N`` / ``Housing.bezier_N``
    via the basis poles + leftover offset (do not
    invent grown poles). An OffsetSurface of a
    multi-span BSplineSurface leftover peels the same
    wrap and keeps ``Housing.offset_N`` /
    ``Housing.bspline_N`` via the basis poles / knots
    + leftover offset (do not invent grown poles /
    knots).     An OffsetSurface of a loft leftover
    peels the same wrap and keeps
    ``Housing.offset_N`` via the basis loft
    sections + leftover offset (do not invent
    grown loft sections). An OffsetSurface of
    a nested OffsetSurface leftover
    (Offset∘Offset of a plane / cylinder /
    cone / sphere / torus) peels both wraps
    and keeps ``Housing.offset_N`` via the
    innermost analytic + leftover offset (do
    not invent grown radii). An OffsetSurface of
    a hyperboloid leftover peels the same wrap
    and keeps ``Housing.offset_N`` /
    ``Housing.revolution_N`` via the basis
    hyperboloid + leftover offset (do not
    invent a grown throat). An OffsetSurface of
    a paraboloid leftover peels the same wrap
    and keeps ``Housing.offset_N`` /
    ``Housing.revolution_N`` via the basis
    paraboloid + leftover offset (do not
    invent a grown focal). An OffsetSurface of
    an ellipsoid leftover peels the same wrap
    and keeps ``Housing.offset_N`` /
    ``Housing.revolution_N`` via the basis
    ellipsoid + leftover offset (do not
    invent grown major / minor). An OffsetSurface of
    a two-sheet hyperboloid leftover peels the same wrap
    and keeps ``Housing.offset_N`` /
    ``Housing.revolution_N`` via the basis leftover +
    leftover offset (do not invent grown major / minor).
    Non-analytic
    ``other`` remnants (STEP often drops a SurfaceOfExtrusion
    to a BSpline) compare sampled points on the untrimmed
    surface. An Offset of an unclassified extrusion /
    revolution leftover (Wave 178) keeps
    ``Housing.offset_N`` / ``Housing.extrusion_N`` via
    leftover fields + leftover offset — not face bbox
    (two RectangularTrimmed peels and a fillet remnant
    disagree). An Offset of a nested Offset-of-other
    leftover (Wave 179, Offset∘Offset of that
    unclassified leftover) keeps the same name via
    leftover fields + combined leftover offset. An
    Offset of a triple-nested Offset-of-other leftover
    (Wave 180, exactly 3 Offset wraps of that unclassified
    leftover) keeps the same name via leftover fields
    + combined leftover offset.     An Offset of a
    quadruple-nested Offset-of-other leftover
    (Wave 181, exactly 4 Offset wraps of that
    unclassified leftover) keeps the same name via
    leftover fields + combined leftover offset. An
    Offset of a quintuple-nested Offset-of-other
    leftover (Wave 182, exactly 5 Offset wraps of that
    unclassified leftover) keeps the same name via
    leftover fields + combined leftover offset. An
    Offset of a sextuple-nested Offset-of-other
    leftover (Wave 183, exactly 6 Offset wraps of that
    unclassified leftover) keeps the same name via
    leftover fields + combined leftover offset. An
    Offset of a septuple-nested Offset-of-other
    leftover (Wave 184, exactly 7 Offset wraps of that
    unclassified leftover) keeps the same name via
    leftover fields + combined leftover offset. An
    Offset of an octuple-nested Offset-of-other
    leftover (Wave 185, exactly 8 Offset wraps of that
    unclassified leftover) keeps the same name via
    leftover fields + combined leftover offset. An
    Offset of a nonuple-nested Offset-of-other
    leftover (Wave 186, ≥9 Offset wraps of that
    unclassified leftover) keeps the same name via
    leftover fields + combined leftover offset. Do
    not invent an analytic kind. An offset-0 leftover
    is authored (``Housing.plane_0``).
    Split remnants of one imported face
    all match this key, so the original ``Imported.plane_N``
    name keeps them (D1: one name may own several OCC faces).
    New fillet rails / chamfer bands / cut walls / shell inners
    do not. A shell opening is removed, so that name has no
    remnant.
    """
    if same_occ_face(left, right):
        return True
    if left is None or right is None:
        return False
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    try:
        left_attrs = occ_face_attrs(left)
        right_attrs = occ_face_attrs(right)
    except Exception:
        return False
    try:
        if _attrs_same_surface(left_attrs, right_attrs):
            return True
    except Exception:
        pass
    # Analytic kinds already decided. ``other`` is the STEP
    # BSpline / unexplained remnant: compare the untrimmed
    # surface, never the face area or a TDF walk.
    if (left_attrs.get('kind') == 'other'
            and right_attrs.get('kind') == 'other'):
        try:
            return _same_sampled_surface(left, right)
        except Exception:
            return False
    return False


def _unit3(vec):
    if vec is None:
        return None
    length = math.sqrt(sum(c * c for c in vec))
    if length == 0.0:
        return None
    return tuple(c / length for c in vec)


def _leftover_offset_same(left: dict, right: dict) -> bool:
    """True when leftover offset fields name one Offset leftover.

    A missing offset is the basis analytic (0). Wave 166
    Offset∘Offset leftover matches only at the same
    leftover offset. Do not invent grown radii.
    """
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    return abs(off0 - off1) <= _SURFACE_LENGTH_TOL_MM


def _attrs_same_surface(left: dict, right: dict) -> bool:
    """Compare ``occ_face_attrs`` dicts without area or centroid."""
    if left.get('kind') != right.get('kind'):
        return False
    kind = left.get('kind')
    if kind == 'plane':
        n0 = _unit3(left.get('normal'))
        n1 = _unit3(right.get('normal'))
        p0 = left.get('point')
        p1 = right.get('point')
        if n0 is None or n1 is None or p0 is None or p1 is None:
            return False
        # Same outward sense: opposite slab faces stay distinct.
        if sum(a * b for a, b in zip(n0, n1)) < 1.0 - _SURFACE_ANGLE_TOL:
            return False
        dist = abs(sum((p0[i] - p1[i]) * n1[i] for i in range(3)))
        if dist >= _SURFACE_LENGTH_TOL_MM:
            return False
        return _leftover_offset_same(left, right)
    if kind == 'cylinder':
        a0 = _unit3(left.get('axis'))
        a1 = _unit3(right.get('axis'))
        p0 = left.get('point')
        p1 = right.get('point')
        r0 = left.get('radius')
        r1 = right.get('radius')
        if a0 is None or a1 is None or p0 is None or p1 is None:
            return False
        if r0 is None or r1 is None:
            return False
        if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
            return False
        if abs(float(r0) - float(r1)) > _SURFACE_LENGTH_TOL_MM:
            return False
        # Point-to-axis distance of p0 onto axis (p1, a1).
        delta = tuple(p0[i] - p1[i] for i in range(3))
        along = sum(delta[i] * a1[i] for i in range(3))
        perp2 = sum((delta[i] - along * a1[i]) ** 2 for i in range(3))
        if perp2 >= _SURFACE_LENGTH_TOL_MM ** 2:
            return False
        return _leftover_offset_same(left, right)
    if kind == 'cone':
        a0 = _unit3(left.get('axis'))
        a1 = _unit3(right.get('axis'))
        if a0 is None or a1 is None:
            return False
        if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
            return False
        apex0, apex1 = left.get('apex'), right.get('apex')
        if apex0 is None or apex1 is None:
            return False
        if math.dist(apex0, apex1) > _SURFACE_LENGTH_TOL_MM:
            return False
        ang0, ang1 = left.get('half_angle'), right.get('half_angle')
        # Magnitude only: gp_Cone signs half_angle by whether the
        # radius grows along +axis. The apex already carries
        # orientation; score_match uses the same abs. A drafted
        # cylinder's predicted −α must still match OCC's ±α.
        if not (ang0 is not None and ang1 is not None
                and abs(abs(float(ang0)) - abs(float(ang1))) < 1e-6):
            return False
        return _leftover_offset_same(left, right)
    if kind == 'sphere':
        c0, c1 = left.get('center'), right.get('center')
        r0, r1 = left.get('radius'), right.get('radius')
        if c0 is None or c1 is None or r0 is None or r1 is None:
            return False
        if not (math.dist(c0, c1) < _SURFACE_LENGTH_TOL_MM
                and abs(float(r0) - float(r1)) < _SURFACE_LENGTH_TOL_MM):
            return False
        return _leftover_offset_same(left, right)
    if kind == 'torus':
        c0, c1 = left.get('center'), right.get('center')
        a0, a1 = _unit3(left.get('axis')), _unit3(right.get('axis'))
        if c0 is None or c1 is None or a0 is None or a1 is None:
            return False
        if math.dist(c0, c1) > _SURFACE_LENGTH_TOL_MM:
            return False
        if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
            return False
        if not (
            abs(float(left.get('major_radius', -1))
                - float(right.get('major_radius', -2))) < _SURFACE_LENGTH_TOL_MM
            and abs(float(left.get('minor_radius', -1))
                    - float(right.get('minor_radius', -2))) < _SURFACE_LENGTH_TOL_MM
        ):
            return False
        return _leftover_offset_same(left, right)
    if kind == 'extruded_ellipse':
        return _extruded_ellipses_same(left, right)
    if kind == 'revolved_ellipse':
        return _revolved_ellipses_same(left, right)
    if kind == 'extruded_hyperbola':
        return _extruded_hyperbolas_same(left, right)
    if kind == 'revolved_hyperbola':
        return _revolved_hyperbolas_same(left, right)
    if kind == 'extruded_parabola':
        return _extruded_parabolas_same(left, right)
    if kind == 'revolved_parabola':
        return _revolved_parabolas_same(left, right)
    if kind == 'extruded_bezier':
        return _extruded_beziers_same(left, right)
    if kind == 'revolved_bezier':
        return _revolved_beziers_same(left, right)
    if kind == 'extruded_bspline':
        return _extruded_bsplines_same(left, right)
    if kind == 'revolved_bspline':
        return _revolved_bsplines_same(left, right)
    if kind == 'bezier_surface':
        return _bezier_surfaces_same(left, right)
    if kind == 'bspline_surface':
        return _bspline_surfaces_same(left, right)
    if kind == 'canal':
        return _canals_same(left, right)
    if kind == 'pipe':
        return _pipes_same(left, right)
    if kind == 'loft':
        return _lofts_same(left, right)
    if kind == 'hyperboloid':
        return _hyperboloids_same(left, right)
    if kind == 'paraboloid':
        return _paraboloids_same(left, right)
    if kind == 'ellipsoid':
        return _ellipsoids_same(left, right)
    if kind == 'hyperbolic_paraboloid':
        return _hyperbolic_paraboloids_same(left, right)
    if kind == 'elliptic_paraboloid':
        return _elliptic_paraboloids_same(left, right)
    if kind == 'elliptic_cone':
        return _elliptic_cones_same(left, right)
    if kind == 'elliptic_cylinder':
        return _elliptic_cylinders_same(left, right)
    if kind == 'hyperbolic_cylinder':
        return _hyperbolic_cylinders_same(left, right)
    if kind == 'parabolic_cylinder':
        return _parabolic_cylinders_same(left, right)
    if kind == 'hyperbolic_cone':
        return _hyperbolic_cones_same(left, right)
    if kind == 'parabolic_cone':
        return _parabolic_cones_same(left, right)
    if kind == 'other':
        return _boolean_leftovers_same(left, right) or _other_leftovers_same(
            left, right)
    return False


def _boolean_leftover_operations_compatible(left: dict, right: dict) -> bool:
    """True when leftover operations agree, or one is unstamped.

    Wave 209: a fillet remnant of ``Housing.extrusion_N``
    after Union / Difference / Intersection may carry
    ``operation`` on one side only. A different stamped
    operation is another leftover. Do not invent an
    analytic. Offset-of-other stays on Wave 178–379.
    DualBrep / CADFS parked.
    """
    op0 = str(left.get('operation') or '').strip().lower()
    op1 = str(right.get('operation') or '').strip().lower()
    if not op0 or not op1:
        return True
    return op0 == op1


def _boolean_leftovers_same(left: dict, right: dict) -> bool:
    """True when two ``other`` attrs name one boolean leftover.

    Wave 209: leftover fields + leftover offset +
    compatible ``operation``. Kind stays ``other``. Do
    not invent an analytic. A missing operation still
    matches leftover-other remnant identity
    (``Housing.extrusion_N``). Named leftovers never
    take this path. DualBrep / CADFS parked.
    """
    if left.get('kind') != 'other' or right.get('kind') != 'other':
        return False
    if not _boolean_leftover_operations_compatible(left, right):
        return False
    return _other_leftovers_same(left, right)


def _other_leftovers_same(left: dict, right: dict) -> bool:
    """True when two ``other`` attrs name one leftover.

    Wave 178 / Wave 179 / Wave 180 / Wave 181 /
    Wave 182 / Wave 183 / Wave 184 / Wave 185 /
    Wave 186: do
    not invent an analytic kind. An unclassified
    extrusion / revolution leftover (or Offset∘Offset
    / 3-wrap / 4-wrap / 5-wrap / 6-wrap / 7-wrap /
    8-wrap / ≥9-wrap nest of one) matches on leftover fields
    (pull /
    circle) plus leftover offset — not face bbox. Two RectangularTrimmed
    peels of one Offset wall disagree on bbox; a
    fillet remnant of ``Housing.extrusion_N`` does
    too. A missing / zero offset without leftover
    fields is the authored leftover (sampled path,
    ``Housing.plane_0``). A different offset is
    another surface. Named leftovers never take
    this path.
    """
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if not _boolean_leftover_operations_compatible(left, right):
        return False
    if _other_leftover_fingerprint_same(left, right):
        return True
    if abs(off0) <= 1e-9 or abs(off1) <= 1e-9:
        return False
    b0 = left.get('bbox')
    b1 = right.get('bbox')
    if b0 is None or b1 is None:
        return False
    try:
        a = tuple(float(c) for c in b0)
        b = tuple(float(c) for c in b1)
    except (TypeError, ValueError):
        return False
    if len(a) != 6 or len(b) != 6:
        return False
    return all(abs(a[i] - b[i]) <= _SURFACE_LENGTH_TOL_MM for i in range(6))


def _other_leftover_fingerprint_same(left: dict, right: dict) -> bool:
    """True when two ``other`` leftover field sets name one wall.

    Kind stays ``other``. Axis accepts either sense. An
    extrusion leftover may report its circle at a
    different station along the pull (fillet remnant /
    trim). A revolution leftover may rotate the
    generating circle about the pull. Do not invent
    a cylinder / torus.
    """
    leftover = left.get('leftover')
    if leftover not in ('extrusion', 'revolution'):
        return False
    if right.get('leftover') != leftover:
        return False
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    n0 = _unit3(left.get('circle_axis'))
    n1 = _unit3(right.get('circle_axis'))
    c0, c1 = left.get('center'), right.get('center')
    r0, r1 = left.get('radius'), right.get('radius')
    if (a0 is None or a1 is None or n0 is None or n1 is None
            or c0 is None or c1 is None or r0 is None or r1 is None):
        return False
    try:
        p0 = tuple(float(c) for c in c0)
        p1 = tuple(float(c) for c in c1)
        rad0 = float(r0)
        rad1 = float(r1)
    except (TypeError, ValueError):
        return False
    if len(p0) != 3 or len(p1) != 3:
        return False
    if abs(abs(sum(a0[i] * a1[i] for i in range(3))) - 1.0) > (
            _SURFACE_ANGLE_TOL):
        return False
    if abs(abs(sum(n0[i] * n1[i] for i in range(3))) - 1.0) > (
            _SURFACE_ANGLE_TOL):
        return False
    if abs(rad0 - rad1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if leftover == 'extrusion':
        delta = tuple(p0[i] - p1[i] for i in range(3))
        along = sum(delta[i] * a1[i] for i in range(3))
        perp2 = sum((delta[i] - along * a1[i]) ** 2 for i in range(3))
        return perp2 < _SURFACE_LENGTH_TOL_MM ** 2
    origin = right.get('axis_point') or p1
    try:
        o1 = tuple(float(c) for c in origin)
    except (TypeError, ValueError):
        return False
    if len(o1) != 3:
        return False
    o0 = left.get('axis_point') or p0
    try:
        o0 = tuple(float(c) for c in o0)
    except (TypeError, ValueError):
        return False
    if len(o0) != 3:
        return False
    d = tuple(o0[i] - o1[i] for i in range(3))
    along = sum(d[i] * a1[i] for i in range(3))
    perp2 = sum((d[i] - along * a1[i]) ** 2 for i in range(3))
    if perp2 >= _SURFACE_LENGTH_TOL_MM ** 2:
        return False

    def _dist_to_axis(point):
        delta = tuple(point[i] - o1[i] for i in range(3))
        along_pt = sum(delta[i] * a1[i] for i in range(3))
        return math.sqrt(sum(
            (delta[i] - along_pt * a1[i]) ** 2 for i in range(3)))

    return abs(_dist_to_axis(p0) - _dist_to_axis(p1)) <= _SURFACE_LENGTH_TOL_MM


def _extruded_ellipses_same(left: dict, right: dict) -> bool:
    """True when two ``extruded_ellipse`` attrs name one extrusion.

    The basis ellipse may be reported at different stations along
    the pull (STEP / a fillet remnant). Centres must lie on the
    same axis; major / minor and the major-direction line stay.
    Axis / major_dir accept either sense — the infinite surface
    does not care which way the adaptor walked.
    An Offset leftover of that extrusion (Wave 151) matches
    only at the same leftover offset; a missing offset is
    the basis extrusion (0). Do not invent grown major /
    minor — the offset of an ellipse is not an ellipse.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    c0, c1 = left.get('center'), right.get('center')
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    r0, r1 = left.get('major'), right.get('major')
    n0, n1 = left.get('minor'), right.get('minor')
    if a0 is None or a1 is None or c0 is None or c1 is None:
        return False
    if d0 is None or d1 is None or r0 is None or r1 is None:
        return False
    if n0 is None or n1 is None:
        return False
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    if abs(abs(sum(a * b for a, b in zip(d0, d1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    if abs(float(r0) - float(r1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(float(n0) - float(n1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False
    delta = tuple(float(c0[i]) - float(c1[i]) for i in range(3))
    along = sum(delta[i] * a1[i] for i in range(3))
    perp2 = sum((delta[i] - along * a1[i]) ** 2 for i in range(3))
    return perp2 < _SURFACE_LENGTH_TOL_MM ** 2


def _revolved_ellipses_same(left: dict, right: dict) -> bool:
    """True when two ``revolved_ellipse`` attrs name one revolution.

    The basis ellipse may be reported in a different meridional
    plane (STEP / a fillet remnant). Centres must share the same
    axial station and the same radial distance to the axis; they
    may rotate around the pull. A slide *along* the axis is a
    different generating oval. Axis accepts either sense. Major /
    minor stay; major-dir tilt vs the axis is sense-agnostic
    (revolution of a mirrored meridional ellipse is the same
    surface).
    An Offset leftover of that revolution (Wave 152) matches
    only at the same leftover offset; a missing offset is
    the basis revolution (0). Do not invent grown major /
    minor — the offset of a revolved ellipse is not a
    revolved ellipse.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    c0, c1 = left.get('center'), right.get('center')
    p0 = left.get('axis_point')
    p1 = right.get('axis_point')
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    r0, r1 = left.get('major'), right.get('major')
    n0, n1 = left.get('minor'), right.get('minor')
    if a0 is None or a1 is None or c0 is None or c1 is None:
        return False
    if d0 is None or d1 is None or r0 is None or r1 is None:
        return False
    if n0 is None or n1 is None:
        return False
    if p0 is None:
        p0 = c0
    if p1 is None:
        p1 = c1
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    # Same infinite axis: p0 lies on the line (p1, a1).
    delta_p = tuple(float(p0[i]) - float(p1[i]) for i in range(3))
    along_p = sum(delta_p[i] * a1[i] for i in range(3))
    perp2_p = sum((delta_p[i] - along_p * a1[i]) ** 2 for i in range(3))
    if perp2_p > _SURFACE_LENGTH_TOL_MM ** 2:
        return False
    if abs(float(r0) - float(r1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(float(n0) - float(n1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    # Same generating station: project both centres onto (p1, a1).
    off0 = tuple(float(c0[i]) - float(p1[i]) for i in range(3))
    off1 = tuple(float(c1[i]) - float(p1[i]) for i in range(3))
    along0 = sum(off0[i] * a1[i] for i in range(3))
    along1 = sum(off1[i] * a1[i] for i in range(3))
    if abs(along0 - along1) > _SURFACE_LENGTH_TOL_MM:
        return False
    rad0 = math.sqrt(sum((off0[i] - along0 * a1[i]) ** 2 for i in range(3)))
    rad1 = math.sqrt(sum((off1[i] - along1 * a1[i]) ** 2 for i in range(3)))
    if abs(rad0 - rad1) > _SURFACE_LENGTH_TOL_MM:
        return False
    tilt0 = abs(sum(d0[i] * a0[i] for i in range(3)))
    tilt1 = abs(sum(d1[i] * a1[i] for i in range(3)))
    if abs(tilt0 - tilt1) >= _SURFACE_ANGLE_TOL:
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    return abs(off0 - off1) <= _SURFACE_LENGTH_TOL_MM


def _extruded_hyperbolas_same(left: dict, right: dict) -> bool:
    """True when two ``extruded_hyperbola`` attrs name one extrusion.

    The basis hyperbola may be reported at different stations
    along the pull (STEP / a fillet remnant). Centres must lie
    on the same axis; major / minor and the major-direction
    line stay. Axis / major_dir accept either sense — the
    infinite surface does not care which way the adaptor walked.
    An Offset leftover of that extrusion (Wave 153) matches
    only at the same leftover offset; a missing offset is
    the basis extrusion (0). Do not invent grown major /
    minor — the offset of a hyperbola is not a hyperbola.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    c0, c1 = left.get('center'), right.get('center')
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    r0, r1 = left.get('major'), right.get('major')
    n0, n1 = left.get('minor'), right.get('minor')
    if a0 is None or a1 is None or c0 is None or c1 is None:
        return False
    if d0 is None or d1 is None or r0 is None or r1 is None:
        return False
    if n0 is None or n1 is None:
        return False
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    if abs(abs(sum(a * b for a, b in zip(d0, d1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    if abs(float(r0) - float(r1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(float(n0) - float(n1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False
    delta = tuple(float(c0[i]) - float(c1[i]) for i in range(3))
    along = sum(delta[i] * a1[i] for i in range(3))
    perp2 = sum((delta[i] - along * a1[i]) ** 2 for i in range(3))
    return perp2 < _SURFACE_LENGTH_TOL_MM ** 2


def _revolved_hyperbolas_same(left: dict, right: dict) -> bool:
    """True when two ``revolved_hyperbola`` attrs name one revolution.

    The basis hyperbola may be reported in a different meridional
    plane (STEP / a fillet remnant). Centres must share the same
    axial station and the same radial distance to the axis; they
    may rotate around the pull. A slide *along* the axis is a
    different generating branch. Axis accepts either sense. Major /
    minor stay; major-dir tilt vs the axis is sense-agnostic
    (revolution of a mirrored meridional hyperbola is the same
    surface).
    An Offset leftover of that revolution (Wave 154) matches
    only at the same leftover offset; a missing offset is
    the basis revolution (0). Do not invent grown major /
    minor — the offset of a revolved hyperbola is not a
    revolved hyperbola.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    c0, c1 = left.get('center'), right.get('center')
    p0 = left.get('axis_point')
    p1 = right.get('axis_point')
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    r0, r1 = left.get('major'), right.get('major')
    n0, n1 = left.get('minor'), right.get('minor')
    if a0 is None or a1 is None or c0 is None or c1 is None:
        return False
    if d0 is None or d1 is None or r0 is None or r1 is None:
        return False
    if n0 is None or n1 is None:
        return False
    if p0 is None:
        p0 = c0
    if p1 is None:
        p1 = c1
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    # Same infinite axis: p0 lies on the line (p1, a1).
    delta_p = tuple(float(p0[i]) - float(p1[i]) for i in range(3))
    along_p = sum(delta_p[i] * a1[i] for i in range(3))
    perp2_p = sum((delta_p[i] - along_p * a1[i]) ** 2 for i in range(3))
    if perp2_p > _SURFACE_LENGTH_TOL_MM ** 2:
        return False
    if abs(float(r0) - float(r1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(float(n0) - float(n1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    # Same generating station: project both centres onto (p1, a1).
    off0 = tuple(float(c0[i]) - float(p1[i]) for i in range(3))
    off1 = tuple(float(c1[i]) - float(p1[i]) for i in range(3))
    along0 = sum(off0[i] * a1[i] for i in range(3))
    along1 = sum(off1[i] * a1[i] for i in range(3))
    if abs(along0 - along1) > _SURFACE_LENGTH_TOL_MM:
        return False
    rad0 = math.sqrt(sum((off0[i] - along0 * a1[i]) ** 2 for i in range(3)))
    rad1 = math.sqrt(sum((off1[i] - along1 * a1[i]) ** 2 for i in range(3)))
    if abs(rad0 - rad1) > _SURFACE_LENGTH_TOL_MM:
        return False
    tilt0 = abs(sum(d0[i] * a0[i] for i in range(3)))
    tilt1 = abs(sum(d1[i] * a1[i] for i in range(3)))
    if abs(tilt0 - tilt1) >= _SURFACE_ANGLE_TOL:
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    return abs(off0 - off1) <= _SURFACE_LENGTH_TOL_MM


def _extruded_parabolas_same(left: dict, right: dict) -> bool:
    """True when two ``extruded_parabola`` attrs name one extrusion.

    The basis parabola may be reported at different stations
    along the pull (STEP / a fillet remnant). Centres must lie
    on the same axis; focal and the major-direction line stay.
    Axis / major_dir accept either sense — the infinite
    surface does not care which way the adaptor walked.
    An Offset leftover of that extrusion (Wave 155) matches
    only at the same leftover offset; a missing offset is
    the basis extrusion (0). Do not invent a grown focal —
    the offset of a parabola is not a parabola.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    c0, c1 = left.get('center'), right.get('center')
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    f0, f1 = left.get('focal'), right.get('focal')
    if a0 is None or a1 is None or c0 is None or c1 is None:
        return False
    if d0 is None or d1 is None or f0 is None or f1 is None:
        return False
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    if abs(abs(sum(a * b for a, b in zip(d0, d1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    if abs(float(f0) - float(f1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False
    delta = tuple(float(c0[i]) - float(c1[i]) for i in range(3))
    along = sum(delta[i] * a1[i] for i in range(3))
    perp2 = sum((delta[i] - along * a1[i]) ** 2 for i in range(3))
    return perp2 < _SURFACE_LENGTH_TOL_MM ** 2


def _revolved_parabolas_same(left: dict, right: dict) -> bool:
    """True when two ``revolved_parabola`` attrs name one revolution.

    The basis parabola may be reported in a different meridional
    plane (STEP / a fillet remnant). Centres must share the same
    axial station and the same radial distance to the axis; they
    may rotate around the pull. A slide *along* the axis is a
    different generating branch. Axis accepts either sense. Focal
    stays; major-dir tilt vs the axis is sense-agnostic
    (revolution of a mirrored meridional parabola is the same
    surface).
    An Offset leftover of that revolution (Wave 156) matches
    only at the same leftover offset; a missing offset is
    the basis revolution (0). Do not invent a grown focal —
    the offset of a revolved parabola is not a
    revolved parabola.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    c0, c1 = left.get('center'), right.get('center')
    p0 = left.get('axis_point')
    p1 = right.get('axis_point')
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    f0, f1 = left.get('focal'), right.get('focal')
    if a0 is None or a1 is None or c0 is None or c1 is None:
        return False
    if d0 is None or d1 is None or f0 is None or f1 is None:
        return False
    if p0 is None:
        p0 = c0
    if p1 is None:
        p1 = c1
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    # Same infinite axis: p0 lies on the line (p1, a1).
    delta_p = tuple(float(p0[i]) - float(p1[i]) for i in range(3))
    along_p = sum(delta_p[i] * a1[i] for i in range(3))
    perp2_p = sum((delta_p[i] - along_p * a1[i]) ** 2 for i in range(3))
    if perp2_p > _SURFACE_LENGTH_TOL_MM ** 2:
        return False
    if abs(float(f0) - float(f1)) > _SURFACE_LENGTH_TOL_MM:
        return False
    # Same generating station: project both centres onto (p1, a1).
    off0 = tuple(float(c0[i]) - float(p1[i]) for i in range(3))
    off1 = tuple(float(c1[i]) - float(p1[i]) for i in range(3))
    along0 = sum(off0[i] * a1[i] for i in range(3))
    along1 = sum(off1[i] * a1[i] for i in range(3))
    if abs(along0 - along1) > _SURFACE_LENGTH_TOL_MM:
        return False
    rad0 = math.sqrt(sum((off0[i] - along0 * a1[i]) ** 2 for i in range(3)))
    rad1 = math.sqrt(sum((off1[i] - along1 * a1[i]) ** 2 for i in range(3)))
    if abs(rad0 - rad1) > _SURFACE_LENGTH_TOL_MM:
        return False
    tilt0 = abs(sum(d0[i] * a0[i] for i in range(3)))
    tilt1 = abs(sum(d1[i] * a1[i] for i in range(3)))
    if abs(tilt0 - tilt1) >= _SURFACE_ANGLE_TOL:
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    return abs(off0 - off1) <= _SURFACE_LENGTH_TOL_MM


def _extruded_beziers_same(left: dict, right: dict) -> bool:
    """True when two ``extruded_bezier`` attrs name one extrusion.

    The basis bezier may be reported at different stations
    along the pull (STEP / a fillet remnant). First poles
    must lie on the same axis; remaining poles match after
    that along-axis translation. Axis / major_dir accept
    either sense — the infinite surface does not care which
    way the adaptor walked. Degree and weights stay.
    An Offset leftover of that extrusion (Wave 157) matches
    only at the same leftover offset; a missing offset is
    the basis extrusion (0). Do not invent grown poles —
    the offset of a bezier is not a bezier.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    if a0 is None or a1 is None or d0 is None or d1 is None:
        return False
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    if abs(abs(sum(a * b for a, b in zip(d0, d1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    try:
        deg0 = int(left.get('degree'))
        deg1 = int(right.get('degree'))
    except (TypeError, ValueError):
        return False
    if deg0 != deg1:
        return False
    try:
        p0 = [tuple(float(c) for c in p) for p in (left.get('poles') or ())]
        p1 = [tuple(float(c) for c in p) for p in (right.get('poles') or ())]
        w0 = [float(w) for w in (left.get('weights') or ())]
        w1 = [float(w) for w in (right.get('weights') or ())]
    except (TypeError, ValueError):
        return False
    if len(p0) < 2 or len(p0) != len(p1) or len(w0) != len(w1):
        return False
    if len(p0) != len(w0):
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False

    def _poles_match(left_poles, right_poles, left_w, right_w) -> bool:
        if any(abs(a - b) > _SURFACE_LENGTH_TOL_MM
               for a, b in zip(left_w, right_w)):
            return False
        trans = tuple(left_poles[0][i] - right_poles[0][i] for i in range(3))
        along = sum(trans[i] * a1[i] for i in range(3))
        for lp, rp in zip(left_poles, right_poles):
            delta = tuple(lp[i] - (rp[i] + along * a1[i]) for i in range(3))
            if sum(c * c for c in delta) >= _SURFACE_LENGTH_TOL_MM ** 2:
                return False
        return True

    # STEP / a fillet remnant may walk the leftover u the
    # other way. Same poles, reversed — not a grown bezier.
    if _poles_match(p0, p1, w0, w1):
        return True
    return _poles_match(p0, list(reversed(p1)), w0, list(reversed(w1)))


def _revolved_beziers_same(left: dict, right: dict) -> bool:
    """True when two ``revolved_bezier`` attrs name one revolution.

    The basis bezier may be reported in a different meridional
    plane (STEP / a fillet remnant). Poles match after rotating
    about the pull so the first-pole meridians coincide; they
    may also walk leftover u the other way. Axis accepts either
    sense. Degree and weights stay. A leftover bezier that STEP
    stored as a single-span BSpline of the same poles is this
    leftover (Wave 157 laptop ``4fe45923``).
    An Offset leftover of that revolution (Wave 158) matches
    only at the same leftover offset; a missing offset is
    the basis revolution (0). Do not invent grown poles —
    the offset of a revolved bezier is not a
    revolved bezier.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    if a0 is None or a1 is None or d0 is None or d1 is None:
        return False
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    tilt0 = abs(sum(d0[i] * a0[i] for i in range(3)))
    tilt1 = abs(sum(d1[i] * a1[i] for i in range(3)))
    if abs(tilt0 - tilt1) >= _SURFACE_ANGLE_TOL:
        return False
    p0 = left.get('axis_point')
    p1 = right.get('axis_point')
    c0, c1 = left.get('center'), right.get('center')
    if c0 is None or c1 is None:
        return False
    if p0 is None:
        p0 = c0
    if p1 is None:
        p1 = c1
    # Same infinite axis: p0 lies on the line (p1, a1).
    delta_p = tuple(float(p0[i]) - float(p1[i]) for i in range(3))
    along_p = sum(delta_p[i] * a1[i] for i in range(3))
    perp2_p = sum((delta_p[i] - along_p * a1[i]) ** 2 for i in range(3))
    if perp2_p > _SURFACE_LENGTH_TOL_MM ** 2:
        return False
    try:
        deg0 = int(left.get('degree'))
        deg1 = int(right.get('degree'))
    except (TypeError, ValueError):
        return False
    if deg0 != deg1:
        return False
    try:
        poles0 = [tuple(float(c) for c in p) for p in (left.get('poles') or ())]
        poles1 = [tuple(float(c) for c in p) for p in (right.get('poles') or ())]
        w0 = [float(w) for w in (left.get('weights') or ())]
        w1 = [float(w) for w in (right.get('weights') or ())]
    except (TypeError, ValueError):
        return False
    if len(poles0) < 2 or len(poles0) != len(poles1) or len(w0) != len(w1):
        return False
    if len(poles0) != len(w0):
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False

    def _cyl(point):
        off = tuple(float(point[i]) - float(p1[i]) for i in range(3))
        along = sum(off[i] * a1[i] for i in range(3))
        rad = math.sqrt(sum((off[i] - along * a1[i]) ** 2 for i in range(3)))
        return along, rad

    def _poles_match(left_poles, right_poles, left_w, right_w) -> bool:
        if any(abs(a - b) > _SURFACE_LENGTH_TOL_MM
               for a, b in zip(left_w, right_w)):
            return False
        for lp, rp in zip(left_poles, right_poles):
            along0, rad0 = _cyl(lp)
            along1, rad1 = _cyl(rp)
            if abs(along0 - along1) > _SURFACE_LENGTH_TOL_MM:
                return False
            if abs(rad0 - rad1) > _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    # STEP / a fillet remnant may walk the leftover u the
    # other way. Same poles, reversed — not a grown bezier.
    if _poles_match(poles0, poles1, w0, w1):
        return True
    return _poles_match(poles0, list(reversed(poles1)), w0, list(reversed(w1)))


def _extruded_bsplines_same(left: dict, right: dict) -> bool:
    """True when two ``extruded_bspline`` attrs name one extrusion.

    The basis bspline may be reported at different stations
    along the pull (STEP / a fillet remnant). First poles
    must lie on the same axis; remaining poles match after
    that along-axis translation. Axis / major_dir accept
    either sense. Degree, weights, knots, and multiplicities
    stay. A single-span BSpline (``n == degree + 1``) is the
    Wave 157 / 158 bezier leftover — this path is the
    multi-span leftover. An Offset leftover of that
    extrusion (Wave 159) matches only at the same leftover
    offset; a missing offset is the basis extrusion (0).
    Do not invent grown poles / knots — the offset of a
    bspline is not a bspline.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    if a0 is None or a1 is None or d0 is None or d1 is None:
        return False
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    if abs(abs(sum(a * b for a, b in zip(d0, d1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    try:
        deg0 = int(left.get('degree'))
        deg1 = int(right.get('degree'))
    except (TypeError, ValueError):
        return False
    if deg0 != deg1:
        return False
    try:
        p0 = [tuple(float(c) for c in p) for p in (left.get('poles') or ())]
        p1 = [tuple(float(c) for c in p) for p in (right.get('poles') or ())]
        w0 = [float(w) for w in (left.get('weights') or ())]
        w1 = [float(w) for w in (right.get('weights') or ())]
        k0 = [float(k) for k in (left.get('knots') or ())]
        k1 = [float(k) for k in (right.get('knots') or ())]
        m0 = [int(m) for m in (left.get('multiplicities') or ())]
        m1 = [int(m) for m in (right.get('multiplicities') or ())]
    except (TypeError, ValueError):
        return False
    if len(p0) < 3 or len(p0) != len(p1) or len(w0) != len(w1):
        return False
    if len(p0) != len(w0) or len(p0) == deg0 + 1:
        return False
    if len(k0) < 2 or len(k0) != len(k1) or len(m0) != len(m1):
        return False
    if len(k0) != len(m0):
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False

    def _knots_match(left_k, right_k, left_m, right_m) -> bool:
        if left_m != right_m:
            return False
        return all(abs(a - b) <= _SURFACE_LENGTH_TOL_MM
                   for a, b in zip(left_k, right_k))

    def _poles_match(left_poles, right_poles, left_w, right_w) -> bool:
        if any(abs(a - b) > _SURFACE_LENGTH_TOL_MM
               for a, b in zip(left_w, right_w)):
            return False
        trans = tuple(left_poles[0][i] - right_poles[0][i] for i in range(3))
        along = sum(trans[i] * a1[i] for i in range(3))
        for lp, rp in zip(left_poles, right_poles):
            delta = tuple(lp[i] - (rp[i] + along * a1[i]) for i in range(3))
            if sum(c * c for c in delta) >= _SURFACE_LENGTH_TOL_MM ** 2:
                return False
        return True

    # STEP / a fillet remnant may walk leftover u the
    # other way. Reverse knots about the span so the
    # same leftover stays one surface.
    if (_poles_match(p0, p1, w0, w1)
            and _knots_match(k0, k1, m0, m1)):
        return True
    if not k1:
        return False
    kmin, kmax = k1[0], k1[-1]
    rev_k = [kmax + kmin - k for k in reversed(k1)]
    rev_m = list(reversed(m1))
    return (_poles_match(p0, list(reversed(p1)), w0, list(reversed(w1)))
            and _knots_match(k0, rev_k, m0, rev_m))


def _revolved_bsplines_same(left: dict, right: dict) -> bool:
    """True when two ``revolved_bspline`` attrs name one revolution.

    The basis bspline may be reported in a different meridional
    plane (STEP / a fillet remnant). Poles match after rotating
    about the pull so the first-pole meridians coincide; they
    may also walk leftover u the other way. Axis accepts either
    sense. Degree, weights, knots, and multiplicities stay. A
    single-span BSpline (``n == degree + 1``) is the Wave
    157 / 158 bezier leftover — this path is the multi-span
    leftover. An Offset leftover of that revolution (Wave
    160) matches only at the same leftover offset; a missing
    offset is the basis revolution (0). Do not invent grown
    poles / knots — the offset of a revolved bspline is
    not a revolved bspline.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    if a0 is None or a1 is None or d0 is None or d1 is None:
        return False
    if abs(abs(sum(a * b for a, b in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    tilt0 = abs(sum(d0[i] * a0[i] for i in range(3)))
    tilt1 = abs(sum(d1[i] * a1[i] for i in range(3)))
    if abs(tilt0 - tilt1) >= _SURFACE_ANGLE_TOL:
        return False
    p0 = left.get('axis_point')
    p1 = right.get('axis_point')
    c0, c1 = left.get('center'), right.get('center')
    if c0 is None or c1 is None:
        return False
    if p0 is None:
        p0 = c0
    if p1 is None:
        p1 = c1
    # Same infinite axis: p0 lies on the line (p1, a1).
    delta_p = tuple(float(p0[i]) - float(p1[i]) for i in range(3))
    along_p = sum(delta_p[i] * a1[i] for i in range(3))
    perp2_p = sum((delta_p[i] - along_p * a1[i]) ** 2 for i in range(3))
    if perp2_p > _SURFACE_LENGTH_TOL_MM ** 2:
        return False
    try:
        deg0 = int(left.get('degree'))
        deg1 = int(right.get('degree'))
    except (TypeError, ValueError):
        return False
    if deg0 != deg1:
        return False
    try:
        poles0 = [tuple(float(c) for c in p) for p in (left.get('poles') or ())]
        poles1 = [tuple(float(c) for c in p) for p in (right.get('poles') or ())]
        w0 = [float(w) for w in (left.get('weights') or ())]
        w1 = [float(w) for w in (right.get('weights') or ())]
        k0 = [float(k) for k in (left.get('knots') or ())]
        k1 = [float(k) for k in (right.get('knots') or ())]
        m0 = [int(m) for m in (left.get('multiplicities') or ())]
        m1 = [int(m) for m in (right.get('multiplicities') or ())]
    except (TypeError, ValueError):
        return False
    if len(poles0) < 3 or len(poles0) != len(poles1) or len(w0) != len(w1):
        return False
    if len(poles0) != len(w0) or len(poles0) == deg0 + 1:
        return False
    if len(k0) < 2 or len(k0) != len(k1) or len(m0) != len(m1):
        return False
    if len(k0) != len(m0):
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False

    def _cyl(point):
        off = tuple(float(point[i]) - float(p1[i]) for i in range(3))
        along = sum(off[i] * a1[i] for i in range(3))
        rad = math.sqrt(sum((off[i] - along * a1[i]) ** 2 for i in range(3)))
        return along, rad

    def _knots_match(left_k, right_k, left_m, right_m) -> bool:
        if left_m != right_m:
            return False
        return all(abs(a - b) <= _SURFACE_LENGTH_TOL_MM
                   for a, b in zip(left_k, right_k))

    def _poles_match(left_poles, right_poles, left_w, right_w) -> bool:
        if any(abs(a - b) > _SURFACE_LENGTH_TOL_MM
               for a, b in zip(left_w, right_w)):
            return False
        for lp, rp in zip(left_poles, right_poles):
            along0, rad0 = _cyl(lp)
            along1, rad1 = _cyl(rp)
            if abs(along0 - along1) > _SURFACE_LENGTH_TOL_MM:
                return False
            if abs(rad0 - rad1) > _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    # STEP / a fillet remnant may walk leftover u the
    # other way. Reverse knots about the span so the
    # same leftover stays one surface.
    if (_poles_match(poles0, poles1, w0, w1)
            and _knots_match(k0, k1, m0, m1)):
        return True
    if not k1:
        return False
    kmin, kmax = k1[0], k1[-1]
    rev_k = [kmax + kmin - k for k in reversed(k1)]
    rev_m = list(reversed(m1))
    return (_poles_match(poles0, list(reversed(poles1)), w0, list(reversed(w1)))
            and _knots_match(k0, rev_k, m0, rev_m))


def _bezier_surfaces_same(left: dict, right: dict) -> bool:
    """True when two ``bezier_surface`` attrs name one leftover patch.

    Poles, weights, and both degrees stay. STEP / a fillet
    remnant may walk leftover U or V the other way — same
    poles, reversed, is this leftover, not a grown bezier
    (Wave 157 laptop ``4fe45923``). An Offset leftover of
    that patch (Wave 161) matches only at the same leftover
    offset; a missing offset is the basis patch (0). Do
    not invent grown poles — the offset of a bezier patch
    is not a bezier patch. A planar patch is the Wave 149
    leftover. A ruled extrusion is the Wave 157 leftover.
    """
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    if d0 is None or d1 is None:
        return False
    if abs(abs(sum(a * b for a, b in zip(d0, d1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    try:
        du0 = int(left.get('u_degree'))
        du1 = int(right.get('u_degree'))
        dv0 = int(left.get('v_degree'))
        dv1 = int(right.get('v_degree'))
    except (TypeError, ValueError):
        return False
    if du0 != du1 or dv0 != dv1:
        return False
    try:
        p0 = [tuple(float(c) for c in pt)
              for row in (left.get('poles') or ()) for pt in row]
        p1 = [tuple(float(c) for c in pt)
              for row in (right.get('poles') or ()) for pt in row]
        w0 = [float(w) for row in (left.get('weights') or ()) for w in row]
        w1 = [float(w) for row in (right.get('weights') or ()) for w in row]
    except (TypeError, ValueError):
        return False
    if len(p0) < 4 or len(p0) != len(p1) or len(w0) != len(w1):
        return False
    if len(p0) != len(w0):
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False

    def _poles_match(left_poles, right_poles, left_w, right_w) -> bool:
        if any(abs(a - b) > _SURFACE_LENGTH_TOL_MM
               for a, b in zip(left_w, right_w)):
            return False
        for lp, rp in zip(left_poles, right_poles):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    if _poles_match(p0, p1, w0, w1):
        return True
    # Reverse U, reverse V, or both — same leftover.
    try:
        rows0 = [list(row) for row in (left.get('poles') or ())]
        rows1 = [list(row) for row in (right.get('poles') or ())]
        wrows0 = [list(row) for row in (left.get('weights') or ())]
        wrows1 = [list(row) for row in (right.get('weights') or ())]
    except (TypeError, ValueError):
        return False
    variants = (
        rows1,
        [list(reversed(row)) for row in rows1],
        list(reversed(rows1)),
        [list(reversed(row)) for row in reversed(rows1)],
    )
    wvariants = (
        wrows1,
        [list(reversed(row)) for row in wrows1],
        list(reversed(wrows1)),
        [list(reversed(row)) for row in reversed(wrows1)],
    )
    flat0 = [tuple(float(c) for c in pt) for row in rows0 for pt in row]
    wflat0 = [float(w) for row in wrows0 for w in row]
    for vr, vw in zip(variants, wvariants):
        try:
            flat = [tuple(float(c) for c in pt) for row in vr for pt in row]
            wflat = [float(w) for row in vw for w in row]
        except (TypeError, ValueError):
            continue
        if _poles_match(flat0, flat, wflat0, wflat):
            return True
    return False


def _bspline_surfaces_same(left: dict, right: dict) -> bool:
    """True when two ``bspline_surface`` attrs name one leftover patch.

    Poles, weights, both degrees, and both knot vectors stay.
    STEP / a fillet remnant may walk leftover U or V the
    other way — same poles, reversed, plus knots reversed
    about the span, is this leftover, not a grown bspline
    (Wave 157 laptop ``4fe45923``). An Offset leftover of
    that patch (Wave 162) matches only at the same leftover
    offset; a missing offset is the basis patch (0). Do
    not invent grown poles / knots — the offset of a
    bspline patch is not a bspline patch. A single-span
    BSplineSurface of the same poles is the Wave 161
    leftover. A planar patch is the Wave 149 leftover.
    A ruled extrusion is the Wave 159 leftover.
    """
    d0 = _unit3(left.get('major_dir'))
    d1 = _unit3(right.get('major_dir'))
    if d0 is None or d1 is None:
        return False
    if abs(abs(sum(a * b for a, b in zip(d0, d1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    try:
        du0 = int(left.get('u_degree'))
        du1 = int(right.get('u_degree'))
        dv0 = int(left.get('v_degree'))
        dv1 = int(right.get('v_degree'))
    except (TypeError, ValueError):
        return False
    if du0 != du1 or dv0 != dv1:
        return False
    try:
        rows0 = [list(row) for row in (left.get('poles') or ())]
        rows1 = [list(row) for row in (right.get('poles') or ())]
        wrows0 = [list(row) for row in (left.get('weights') or ())]
        wrows1 = [list(row) for row in (right.get('weights') or ())]
        uk0 = [float(k) for k in (left.get('u_knots') or ())]
        uk1 = [float(k) for k in (right.get('u_knots') or ())]
        vk0 = [float(k) for k in (left.get('v_knots') or ())]
        vk1 = [float(k) for k in (right.get('v_knots') or ())]
        um0 = [int(m) for m in (left.get('u_multiplicities') or ())]
        um1 = [int(m) for m in (right.get('u_multiplicities') or ())]
        vm0 = [int(m) for m in (left.get('v_multiplicities') or ())]
        vm1 = [int(m) for m in (right.get('v_multiplicities') or ())]
    except (TypeError, ValueError):
        return False
    if (len(rows0) < 2 or len(rows0) != len(rows1)
            or len(wrows0) != len(wrows1)):
        return False
    n_u = len(rows0[0]) if rows0 else 0
    n_v = len(rows0)
    if n_u < 2 or any(len(row) != n_u for row in rows0 + rows1):
        return False
    if n_u == du0 + 1 and n_v == dv0 + 1:
        return False
    if (len(uk0) < 2 or len(uk0) != len(uk1) or len(um0) != len(um1)
            or len(vk0) < 2 or len(vk0) != len(vk1) or len(vm0) != len(vm1)):
        return False
    if len(uk0) != len(um0) or len(vk0) != len(vm0):
        return False
    try:
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (TypeError, ValueError):
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False

    def _knots_match(left_k, right_k, left_m, right_m) -> bool:
        if left_m != right_m:
            return False
        return all(abs(a - b) <= _SURFACE_LENGTH_TOL_MM
                   for a, b in zip(left_k, right_k))

    def _poles_match(left_rows, right_rows, left_w, right_w) -> bool:
        try:
            p0 = [tuple(float(c) for c in pt) for row in left_rows for pt in row]
            p1 = [tuple(float(c) for c in pt)
                  for row in right_rows for pt in row]
            w0 = [float(w) for row in left_w for w in row]
            w1 = [float(w) for row in right_w for w in row]
        except (TypeError, ValueError):
            return False
        if len(p0) != len(p1) or len(w0) != len(w1) or len(p0) != len(w0):
            return False
        if any(abs(a - b) > _SURFACE_LENGTH_TOL_MM for a, b in zip(w0, w1)):
            return False
        for lp, rp in zip(p0, p1):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    def _rev_knots(knots):
        if not knots:
            return []
        kmin, kmax = knots[0], knots[-1]
        return [kmax + kmin - k for k in reversed(knots)]

    variants = (
        (rows1, wrows1, uk1, um1, vk1, vm1),
        ([list(reversed(row)) for row in rows1],
         [list(reversed(row)) for row in wrows1],
         _rev_knots(uk1), list(reversed(um1)), vk1, vm1),
        (list(reversed(rows1)),
         list(reversed(wrows1)),
         uk1, um1, _rev_knots(vk1), list(reversed(vm1))),
        ([list(reversed(row)) for row in reversed(rows1)],
         [list(reversed(row)) for row in reversed(wrows1)],
         _rev_knots(uk1), list(reversed(um1)),
         _rev_knots(vk1), list(reversed(vm1))),
    )
    for vr, vw, ruk, rum, rvk, rvm in variants:
        if (_poles_match(rows0, vr, wrows0, vw)
                and _knots_match(uk0, ruk, um0, rum)
                and _knots_match(vk0, rvk, vm0, rvm)):
            return True
    return False


def _canals_same(left: dict, right: dict) -> bool:
    """True when two ``canal`` attrs name one leftover pipe.

    Axis, centre, major radius, and both minor radii stay.
    STEP / a fillet remnant may walk the leftover the other
    way — reversed start/end plus a negated sweep is this
    leftover, not a grown canal. An Offset leftover of
    that pipe (Wave 163) matches only at the same leftover
    offset; a missing offset is the basis canal (0). Do
    not invent grown minor radii — the offset of a canal
    is not a grown canal. Equal radii are the torus
    leftover. A dish BSplineSurface is the Wave 162
    leftover.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    if a0 is None or a1 is None:
        return False
    if abs(abs(sum(x * y for x, y in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    try:
        c0 = tuple(float(v) for v in left['center'])
        c1 = tuple(float(v) for v in right['center'])
        major0 = float(left['major_radius'])
        major1 = float(right['major_radius'])
        r00 = float(left['minor_start'])
        r01 = float(left['minor_end'])
        r10 = float(right['minor_start'])
        r11 = float(right['minor_end'])
        s0 = tuple(float(v) for v in left['start'])
        s1 = tuple(float(v) for v in right['start'])
        e0 = tuple(float(v) for v in left['end'])
        e1 = tuple(float(v) for v in right['end'])
        sw0 = float(left['sweep_angle'])
        sw1 = float(right['sweep_angle'])
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (KeyError, TypeError, ValueError):
        return False
    if len(c0) != 3 or len(c1) != 3 or len(s0) != 3 or len(s1) != 3:
        return False
    if len(e0) != 3 or len(e1) != 3:
        return False
    if math.dist(c0, c1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(major0 - major1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False
    same_sense = (
        abs(r00 - r10) <= _SURFACE_LENGTH_TOL_MM
        and abs(r01 - r11) <= _SURFACE_LENGTH_TOL_MM
        and math.dist(s0, s1) < _SURFACE_LENGTH_TOL_MM
        and math.dist(e0, e1) < _SURFACE_LENGTH_TOL_MM
        and abs(sw0 - sw1) <= 1e-6
    )
    flipped = (
        abs(r00 - r11) <= _SURFACE_LENGTH_TOL_MM
        and abs(r01 - r10) <= _SURFACE_LENGTH_TOL_MM
        and math.dist(s0, e1) < _SURFACE_LENGTH_TOL_MM
        and math.dist(e0, s1) < _SURFACE_LENGTH_TOL_MM
        and abs(sw0 + sw1) <= 1e-6
    )
    return same_sense or flipped


def _pipes_same(left: dict, right: dict) -> bool:
    """True when two ``pipe`` attrs name one leftover tube.

    Start / end, both minor radii, and the polyline of
    stations stay. STEP / a fillet remnant may walk the
    leftover the other way — reversed start/end plus
    swapped radii is this leftover, not a grown pipe.
    An Offset leftover of that pipe (Wave 164) matches
    only at the same leftover offset; a missing offset
    is the basis pipe (0). Do not invent grown minor
    radii — the offset of a pipe is not a grown pipe.
    A circular spine is the canal leftover. A linear
    spine is the cylinder / cone leftover. A dish
    BSplineSurface is the Wave 162 leftover.
    """
    try:
        r00 = float(left['minor_start'])
        r01 = float(left['minor_end'])
        r10 = float(right['minor_start'])
        r11 = float(right['minor_end'])
        s0 = tuple(float(v) for v in left['start'])
        s1 = tuple(float(v) for v in right['start'])
        e0 = tuple(float(v) for v in left['end'])
        e1 = tuple(float(v) for v in right['end'])
        len0 = float(left['length'])
        len1 = float(right['length'])
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
        st0 = [tuple(float(c) for c in p) for p in left['stations']]
        st1 = [tuple(float(c) for c in p) for p in right['stations']]
    except (KeyError, TypeError, ValueError):
        return False
    if len(s0) != 3 or len(s1) != 3 or len(e0) != 3 or len(e1) != 3:
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(len0 - len1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if len(st0) != len(st1) or len(st0) < 3:
        return False

    def _stations_match(a, b):
        return all(
            math.dist(p, q) < _SURFACE_LENGTH_TOL_MM
            for p, q in zip(a, b))

    same_sense = (
        abs(r00 - r10) <= _SURFACE_LENGTH_TOL_MM
        and abs(r01 - r11) <= _SURFACE_LENGTH_TOL_MM
        and math.dist(s0, s1) < _SURFACE_LENGTH_TOL_MM
        and math.dist(e0, e1) < _SURFACE_LENGTH_TOL_MM
        and _stations_match(st0, st1)
    )
    flipped = (
        abs(r00 - r11) <= _SURFACE_LENGTH_TOL_MM
        and abs(r01 - r10) <= _SURFACE_LENGTH_TOL_MM
        and math.dist(s0, e1) < _SURFACE_LENGTH_TOL_MM
        and math.dist(e0, s1) < _SURFACE_LENGTH_TOL_MM
        and _stations_match(st0, list(reversed(st1)))
    )
    return same_sense or flipped


def _lofts_same(left: dict, right: dict) -> bool:
    """True when two ``loft`` attrs name one leftover loft.

    Start / end and the authored elliptical sections stay.
    STEP / a fillet remnant may walk the leftover the other
    way — reversed start/end plus reversed sections is this
    leftover, not a grown loft. An Offset leftover of that
    loft (Wave 165) matches only at the same leftover
    offset; a missing offset is the basis loft (0). Do
    not invent grown loft sections — the offset of a loft
    is not a grown loft. Circular sections are the pipe /
    canal leftover. A dish BSplineSurface is the Wave 162
    leftover.
    """
    try:
        s0 = tuple(float(v) for v in left['start'])
        s1 = tuple(float(v) for v in right['start'])
        e0 = tuple(float(v) for v in left['end'])
        e1 = tuple(float(v) for v in right['end'])
        span0 = float(left['span'])
        span1 = float(right['span'])
        off0 = float(left.get('offset') or 0.0)
        off1 = float(right.get('offset') or 0.0)
    except (KeyError, TypeError, ValueError):
        return False
    if len(s0) != 3 or len(s1) != 3 or len(e0) != 3 or len(e1) != 3:
        return False
    if abs(off0 - off1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(span0 - span1) > _SURFACE_LENGTH_TOL_MM:
        return False

    def _sections(attrs):
        raw = attrs.get('sections') or ()
        out = []
        for item in raw:
            if isinstance(item, dict):
                try:
                    out.append((
                        tuple(float(c) for c in item['center']),
                        tuple(float(c) for c in item['axis']),
                        tuple(float(c) for c in item['major_dir']),
                        float(item['major']),
                        float(item['minor']),
                    ))
                except (KeyError, TypeError, ValueError):
                    return None
            else:
                try:
                    center, axis, major_dir, major, minor = item
                    out.append((
                        tuple(float(c) for c in center),
                        tuple(float(c) for c in axis),
                        tuple(float(c) for c in major_dir),
                        float(major),
                        float(minor),
                    ))
                except (TypeError, ValueError):
                    return None
        return out

    sec0 = _sections(left)
    sec1 = _sections(right)
    if sec0 is None or sec1 is None or len(sec0) != len(sec1) or len(sec0) < 3:
        return False

    def _section_match(a, b):
        c0, ax0, d0, maj0, min0 = a
        c1, ax1, d1, maj1, min1 = b
        if math.dist(c0, c1) >= _SURFACE_LENGTH_TOL_MM:
            return False
        if abs(abs(sum(x * y for x, y in zip(ax0, ax1))) - 1.0) > _SURFACE_ANGLE_TOL:
            return False
        if abs(abs(sum(x * y for x, y in zip(d0, d1))) - 1.0) > _SURFACE_ANGLE_TOL:
            return False
        if abs(maj0 - maj1) > _SURFACE_LENGTH_TOL_MM:
            return False
        if abs(min0 - min1) > _SURFACE_LENGTH_TOL_MM:
            return False
        return True

    same_sense = (
        math.dist(s0, s1) < _SURFACE_LENGTH_TOL_MM
        and math.dist(e0, e1) < _SURFACE_LENGTH_TOL_MM
        and all(_section_match(a, b) for a, b in zip(sec0, sec1))
    )
    flipped = (
        math.dist(s0, e1) < _SURFACE_LENGTH_TOL_MM
        and math.dist(e0, s1) < _SURFACE_LENGTH_TOL_MM
        and all(_section_match(a, b) for a, b in zip(sec0, list(reversed(sec1))))
    )
    return same_sense or flipped


def _hyperboloids_same(left: dict, right: dict) -> bool:
    """True when two ``hyperboloid`` attrs name one leftover.

    Axis, throat, radius, and slant stay. STEP / a fillet
    remnant may walk the leftover the other way — a flipped
    axis is this leftover, not a grown throat. An Offset
    leftover of that hyperboloid (Wave 167) matches only
    at the same leftover offset; a missing offset is the
    basis hyperboloid (0). Do not invent a grown throat —
    the offset of a hyperboloid is not a grown hyperboloid.
    A parallel offset is the cylinder leftover. An
    intersecting generatrix is the cone leftover. A
    revolved-hyperbola curve is the Wave 154 leftover.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    if a0 is None or a1 is None:
        return False
    if abs(abs(sum(x * y for x, y in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    try:
        p0 = tuple(float(c) for c in left['point'])
        p1 = tuple(float(c) for c in right['point'])
        r0 = float(left['radius'])
        r1 = float(right['radius'])
        s0 = float(left['slant'])
        s1 = float(right['slant'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(p0) != 3 or len(p1) != 3:
        return False
    if abs(r0 - r1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(abs(s0) - abs(s1)) > 1e-6:
        return False
    if math.dist(p0, p1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    return _leftover_offset_same(left, right)


def _ellipsoids_same(left: dict, right: dict) -> bool:
    """True when two ``ellipsoid`` attrs name one leftover.

    Axis, centre, major, and minor stay. STEP / a fillet
    remnant may walk the leftover the other way — a flipped
    axis is this leftover, not grown semi-axes. An Offset
    leftover of that ellipsoid (Wave 169) matches only
    at the same leftover offset; a missing offset is the
    basis ellipsoid (0). Do not invent grown major /
    minor — the offset of an ellipsoid is not a grown
    ellipsoid. An off-axis ellipse is the Wave 152 leftover.
    A line-revolution leftover is the cylinder / cone /
    hyperboloid leftover. A paraboloid leftover is Wave 168.
    A two-sheet hyperboloid leftover is Wave 170.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    if a0 is None or a1 is None:
        return False
    if abs(abs(sum(x * y for x, y in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    try:
        p0 = tuple(float(c) for c in left['center'])
        p1 = tuple(float(c) for c in right['center'])
        r0 = float(left['major'])
        r1 = float(right['major'])
        n0 = float(left['minor'])
        n1 = float(right['minor'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(p0) != 3 or len(p1) != 3:
        return False
    if abs(r0 - r1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if abs(n0 - n1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if math.dist(p0, p1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    return _leftover_offset_same(left, right)


def _hyperbolic_paraboloids_same(left: dict, right: dict) -> bool:
    """True when two ``hyperbolic_paraboloid`` attrs name one leftover.

    Poles stay. STEP / a fillet remnant may walk leftover
    U or V the other way, or swap the two rulings — same
    poles, reversed or transposed, is this leftover, not
    a grown saddle. An Offset leftover of that leftover
    (Wave 170) matches only at the same leftover offset;
    a missing offset is the basis leftover (0). Do not
    invent grown poles — the offset of a hyperbolic
    paraboloid is not a grown hyperbolic paraboloid. A
    degree-2 dish is the Wave 161 leftover. A planar
    patch is the Wave 149 leftover. A ruled extrusion
    is the Wave 157 leftover.
    """
    try:
        p0 = [tuple(float(c) for c in pt)
              for row in (left.get('poles') or ()) for pt in row]
        p1 = [tuple(float(c) for c in pt)
              for row in (right.get('poles') or ()) for pt in row]
    except (TypeError, ValueError):
        return False
    if len(p0) != 4 or len(p1) != 4:
        return False
    try:
        c0 = tuple(float(c) for c in left['center'])
        c1 = tuple(float(c) for c in right['center'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(c0) != 3 or len(c1) != 3:
        return False
    if math.dist(c0, c1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    if not _leftover_offset_same(left, right):
        return False

    def _poles_match(left_poles, right_poles) -> bool:
        if len(left_poles) != len(right_poles):
            return False
        for lp, rp in zip(left_poles, right_poles):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    try:
        rows1 = [list(row) for row in (right.get('poles') or ())]
    except (TypeError, ValueError):
        return False
    if len(rows1) != 2 or any(len(row) != 2 for row in rows1):
        return False
    variants = (
        rows1,
        [list(reversed(row)) for row in rows1],
        list(reversed(rows1)),
        [list(reversed(row)) for row in reversed(rows1)],
        [list(col) for col in zip(*rows1)],
        [list(reversed(col)) for col in zip(*rows1)],
        list(reversed([list(col) for col in zip(*rows1)])),
        [list(reversed(col)) for col in reversed(list(zip(*rows1)))],
    )
    for variant in variants:
        flat = [tuple(float(c) for c in pt) for row in variant for pt in row]
        if _poles_match(p0, flat):
            return True
    return False


def _elliptic_paraboloids_same(left: dict, right: dict) -> bool:
    """True when two ``elliptic_paraboloid`` attrs name one leftover.

    Poles stay. STEP / a fillet remnant may walk leftover
    U or V the other way, or swap the two families — same
    poles, reversed or transposed, is this leftover, not
    a grown dish. An Offset leftover of that leftover
    (Wave 171) matches only at the same leftover offset;
    a missing offset is the basis leftover (0). Do not
    invent grown poles — the offset of an elliptic
    paraboloid is not a grown elliptic paraboloid. A
    bilinear saddle is the Wave 170 leftover. A
    revolution paraboloid is the Wave 168 leftover. A
    generic degree-2 dish is the Wave 161 leftover.
    """
    try:
        p0 = [tuple(float(c) for c in pt)
              for row in (left.get('poles') or ()) for pt in row]
        p1 = [tuple(float(c) for c in pt)
              for row in (right.get('poles') or ()) for pt in row]
    except (TypeError, ValueError):
        return False
    if len(p0) != 9 or len(p1) != 9:
        return False
    try:
        c0 = tuple(float(c) for c in left['center'])
        c1 = tuple(float(c) for c in right['center'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(c0) != 3 or len(c1) != 3:
        return False
    if math.dist(c0, c1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    if not _leftover_offset_same(left, right):
        return False

    def _poles_match(left_poles, right_poles) -> bool:
        if len(left_poles) != len(right_poles):
            return False
        for lp, rp in zip(left_poles, right_poles):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    try:
        rows1 = [list(row) for row in (right.get('poles') or ())]
    except (TypeError, ValueError):
        return False
    if len(rows1) != 3 or any(len(row) != 3 for row in rows1):
        return False
    variants = (
        rows1,
        [list(reversed(row)) for row in rows1],
        list(reversed(rows1)),
        [list(reversed(row)) for row in reversed(rows1)],
        [list(col) for col in zip(*rows1)],
        [list(reversed(col)) for col in zip(*rows1)],
        list(reversed([list(col) for col in zip(*rows1)])),
        [list(reversed(col)) for col in reversed(list(zip(*rows1)))],
    )
    for variant in variants:
        flat = [tuple(float(c) for c in pt) for row in variant for pt in row]
        if _poles_match(p0, flat):
            return True
    return False


def _elliptic_cones_same(left: dict, right: dict) -> bool:
    """True when two ``elliptic_cone`` attrs name one leftover.

    Poles and apex stay. STEP / a fillet remnant may walk
    leftover U or V the other way — same poles, reversed
    or transposed, is this leftover, not a grown cone.
    An Offset leftover of that leftover (Wave 172)
    matches only at the same leftover offset; a missing
    offset is the basis leftover (0). Do not invent
    grown poles / semi-axes — the offset of an elliptic
    cone is not a grown elliptic cone. A circular cone
    is the Wave 148 leftover. A degree-2 dish is the
    Wave 161 leftover. An elliptic paraboloid is Wave 171.
    """
    try:
        p0 = [tuple(float(c) for c in pt)
              for row in (left.get('poles') or ()) for pt in row]
        p1 = [tuple(float(c) for c in pt)
              for row in (right.get('poles') or ()) for pt in row]
        a0 = tuple(float(c) for c in left['apex'])
        a1 = tuple(float(c) for c in right['apex'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(p0) != 6 or len(p1) != 6:
        return False
    if len(a0) != 3 or len(a1) != 3:
        return False
    if math.dist(a0, a1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    if not _leftover_offset_same(left, right):
        return False

    def _poles_match(left_poles, right_poles) -> bool:
        if len(left_poles) != len(right_poles):
            return False
        for lp, rp in zip(left_poles, right_poles):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    try:
        rows1 = [list(row) for row in (right.get('poles') or ())]
    except (TypeError, ValueError):
        return False
    if not rows1:
        return False
    variants = (
        rows1,
        [list(reversed(row)) for row in rows1],
        list(reversed(rows1)),
        [list(reversed(row)) for row in reversed(rows1)],
        [list(col) for col in zip(*rows1)],
        [list(reversed(col)) for col in zip(*rows1)],
        list(reversed([list(col) for col in zip(*rows1)])),
        [list(reversed(col)) for col in reversed(list(zip(*rows1)))],
    )
    for variant in variants:
        flat = [tuple(float(c) for c in pt) for row in variant for pt in row]
        if _poles_match(p0, flat):
            return True
    return False


def _elliptic_cylinders_same(left: dict, right: dict) -> bool:
    """True when two ``elliptic_cylinder`` attrs name one leftover.

    Poles stay. STEP / a fillet remnant may walk leftover
    U or V the other way, or swap the two families — same
    poles, reversed or transposed, is this leftover, not
    a grown wall. An Offset leftover of that leftover
    (Wave 173) matches only at the same leftover offset;
    a missing offset is the basis leftover (0). Do not
    invent grown poles / semi-axes — the offset of an
    elliptic cylinder is not a grown elliptic cylinder.
    A circular cylinder is the Wave 148 leftover. A
    concurrent-ruling elliptic cone is the Wave 172
    leftover. A degree-2 elliptic paraboloid is the
    Wave 171 leftover. A generic dish is the Wave 161
    leftover.
    """
    try:
        p0 = [tuple(float(c) for c in pt)
              for row in (left.get('poles') or ()) for pt in row]
        p1 = [tuple(float(c) for c in pt)
              for row in (right.get('poles') or ()) for pt in row]
    except (TypeError, ValueError):
        return False
    if len(p0) != 6 or len(p1) != 6:
        return False
    try:
        c0 = tuple(float(c) for c in left['center'])
        c1 = tuple(float(c) for c in right['center'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(c0) != 3 or len(c1) != 3:
        return False
    if math.dist(c0, c1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    if not _leftover_offset_same(left, right):
        return False

    def _poles_match(left_poles, right_poles) -> bool:
        if len(left_poles) != len(right_poles):
            return False
        for lp, rp in zip(left_poles, right_poles):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    try:
        rows1 = [list(row) for row in (right.get('poles') or ())]
    except (TypeError, ValueError):
        return False
    if len(rows1) < 2 or any(len(row) < 2 for row in rows1):
        return False
    variants = (
        rows1,
        [list(reversed(row)) for row in rows1],
        list(reversed(rows1)),
        [list(reversed(row)) for row in reversed(rows1)],
        [list(col) for col in zip(*rows1)],
        [list(reversed(col)) for col in zip(*rows1)],
        list(reversed([list(col) for col in zip(*rows1)])),
        [list(reversed(col)) for col in reversed(list(zip(*rows1)))],
    )
    for variant in variants:
        flat = [tuple(float(c) for c in pt) for row in variant for pt in row]
        if _poles_match(p0, flat):
            return True
    return False


def _hyperbolic_cylinders_same(left: dict, right: dict) -> bool:
    """True when two ``hyperbolic_cylinder`` attrs name one leftover.

    Poles stay. STEP / a fillet remnant may walk leftover
    U or V the other way, or swap the two families — same
    poles, reversed or transposed, is this leftover, not
    a grown wall. An Offset leftover of that leftover
    (Wave 174) matches only at the same leftover offset;
    a missing offset is the basis leftover (0). Do not
    invent grown poles / semi-axes — the offset of a
    hyperbolic cylinder is not a grown hyperbolic
    cylinder. A circular cylinder is the Wave 148
    leftover. A flattened elliptic cylinder is the
    Wave 173 leftover. A concurrent-ruling elliptic
    cone is the Wave 172 leftover. A degree-2 elliptic
    paraboloid is the Wave 171 leftover. A generic dish
    is the Wave 161 leftover.
    """
    try:
        p0 = [tuple(float(c) for c in pt)
              for row in (left.get('poles') or ()) for pt in row]
        p1 = [tuple(float(c) for c in pt)
              for row in (right.get('poles') or ()) for pt in row]
    except (TypeError, ValueError):
        return False
    if len(p0) != 6 or len(p1) != 6:
        return False
    try:
        c0 = tuple(float(c) for c in left['center'])
        c1 = tuple(float(c) for c in right['center'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(c0) != 3 or len(c1) != 3:
        return False
    if math.dist(c0, c1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    if not _leftover_offset_same(left, right):
        return False

    def _poles_match(left_poles, right_poles) -> bool:
        if len(left_poles) != len(right_poles):
            return False
        for lp, rp in zip(left_poles, right_poles):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    try:
        rows1 = [list(row) for row in (right.get('poles') or ())]
    except (TypeError, ValueError):
        return False
    if len(rows1) < 2 or any(len(row) < 2 for row in rows1):
        return False
    variants = (
        rows1,
        [list(reversed(row)) for row in rows1],
        list(reversed(rows1)),
        [list(reversed(row)) for row in reversed(rows1)],
        [list(col) for col in zip(*rows1)],
        [list(reversed(col)) for col in zip(*rows1)],
        list(reversed([list(col) for col in zip(*rows1)])),
        [list(reversed(col)) for col in reversed(list(zip(*rows1)))],
    )
    for variant in variants:
        flat = [tuple(float(c) for c in pt) for row in variant for pt in row]
        if _poles_match(p0, flat):
            return True
    return False


def _parabolic_cylinders_same(left: dict, right: dict) -> bool:
    """True when two ``parabolic_cylinder`` attrs name one leftover.

    Poles stay. STEP / a fillet remnant may walk leftover
    U or V the other way, or swap the two families — same
    poles, reversed or transposed, is this leftover, not
    a grown wall. An Offset leftover of that leftover
    (Wave 175) matches only at the same leftover offset;
    a missing offset is the basis leftover (0). Do not
    invent grown poles / semi-axes — the offset of a
    parabolic cylinder is not a grown parabolic
    cylinder. A circular cylinder is the Wave 148
    leftover. A flattened elliptic cylinder is the
    Wave 173 leftover. An opened hyperbolic cylinder
    is the Wave 174 leftover. A concurrent-ruling
    elliptic cone is the Wave 172 leftover. A
    degree-2 elliptic paraboloid is the Wave 171
    leftover. A generic dish is the Wave 161 leftover.
    """
    try:
        p0 = [tuple(float(c) for c in pt)
              for row in (left.get('poles') or ()) for pt in row]
        p1 = [tuple(float(c) for c in pt)
              for row in (right.get('poles') or ()) for pt in row]
    except (TypeError, ValueError):
        return False
    if len(p0) != 6 or len(p1) != 6:
        return False
    try:
        c0 = tuple(float(c) for c in left['center'])
        c1 = tuple(float(c) for c in right['center'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(c0) != 3 or len(c1) != 3:
        return False
    if math.dist(c0, c1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    if not _leftover_offset_same(left, right):
        return False

    def _poles_match(left_poles, right_poles) -> bool:
        if len(left_poles) != len(right_poles):
            return False
        for lp, rp in zip(left_poles, right_poles):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    try:
        rows1 = [list(row) for row in (right.get('poles') or ())]
    except (TypeError, ValueError):
        return False
    if len(rows1) < 2 or any(len(row) < 2 for row in rows1):
        return False
    variants = (
        rows1,
        [list(reversed(row)) for row in rows1],
        list(reversed(rows1)),
        [list(reversed(row)) for row in reversed(rows1)],
        [list(col) for col in zip(*rows1)],
        [list(reversed(col)) for col in zip(*rows1)],
        list(reversed([list(col) for col in zip(*rows1)])),
        [list(reversed(col)) for col in reversed(list(zip(*rows1)))],
    )
    for variant in variants:
        flat = [tuple(float(c) for c in pt) for row in variant for pt in row]
        if _poles_match(p0, flat):
            return True
    return False


def _hyperbolic_cones_same(left: dict, right: dict) -> bool:
    """True when two ``hyperbolic_cone`` attrs name one leftover.

    Poles and apex stay. STEP / a fillet remnant may walk
    leftover U or V the other way — same poles, reversed
    or transposed, is this leftover, not a grown cone.
    An Offset leftover of that leftover (Wave 176)
    matches only at the same leftover offset; a missing
    offset is the basis leftover (0). Do not invent
    grown poles / semi-axes — the offset of a hyperbolic
    cone is not a grown hyperbolic cone. A circular cone
    is the Wave 148 leftover. A flattened elliptic cone
    is the Wave 172 leftover. A degree-2 dish is the
    Wave 161 leftover. An elliptic paraboloid is Wave 171.
    """
    try:
        p0 = [tuple(float(c) for c in pt)
              for row in (left.get('poles') or ()) for pt in row]
        p1 = [tuple(float(c) for c in pt)
              for row in (right.get('poles') or ()) for pt in row]
        a0 = tuple(float(c) for c in left['apex'])
        a1 = tuple(float(c) for c in right['apex'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(p0) != 6 or len(p1) != 6:
        return False
    if len(a0) != 3 or len(a1) != 3:
        return False
    if math.dist(a0, a1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    if not _leftover_offset_same(left, right):
        return False

    def _poles_match(left_poles, right_poles) -> bool:
        if len(left_poles) != len(right_poles):
            return False
        for lp, rp in zip(left_poles, right_poles):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    try:
        rows1 = [list(row) for row in (right.get('poles') or ())]
    except (TypeError, ValueError):
        return False
    if not rows1:
        return False
    variants = (
        rows1,
        [list(reversed(row)) for row in rows1],
        list(reversed(rows1)),
        [list(reversed(row)) for row in reversed(rows1)],
        [list(col) for col in zip(*rows1)],
        [list(reversed(col)) for col in zip(*rows1)],
        list(reversed([list(col) for col in zip(*rows1)])),
        [list(reversed(col)) for col in reversed(list(zip(*rows1)))],
    )
    for variant in variants:
        flat = [tuple(float(c) for c in pt) for row in variant for pt in row]
        if _poles_match(p0, flat):
            return True
    return False


def _parabolic_cones_same(left: dict, right: dict) -> bool:
    """True when two ``parabolic_cone`` attrs name one leftover.

    Poles and apex stay. STEP / a fillet remnant may walk
    leftover U or V the other way — same poles, reversed
    or transposed, is this leftover, not a grown cone.
    An Offset leftover of that leftover (Wave 177)
    matches only at the same leftover offset; a missing
    offset is the basis leftover (0). Do not invent
    grown poles / semi-axes — the offset of a parabolic
    cone is not a grown parabolic cone. A circular cone
    is the Wave 148 leftover. A flattened elliptic cone
    is the Wave 172 leftover. An opened hyperbolic cone
    is the Wave 176 leftover. A degree-2 dish is the
    Wave 161 leftover. An elliptic paraboloid is Wave 171.
    """
    try:
        p0 = [tuple(float(c) for c in pt)
              for row in (left.get('poles') or ()) for pt in row]
        p1 = [tuple(float(c) for c in pt)
              for row in (right.get('poles') or ()) for pt in row]
        a0 = tuple(float(c) for c in left['apex'])
        a1 = tuple(float(c) for c in right['apex'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(p0) != 6 or len(p1) != 6:
        return False
    if len(a0) != 3 or len(a1) != 3:
        return False
    if math.dist(a0, a1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    if not _leftover_offset_same(left, right):
        return False

    def _poles_match(left_poles, right_poles) -> bool:
        if len(left_poles) != len(right_poles):
            return False
        for lp, rp in zip(left_poles, right_poles):
            if math.dist(lp, rp) >= _SURFACE_LENGTH_TOL_MM:
                return False
        return True

    try:
        rows1 = [list(row) for row in (right.get('poles') or ())]
    except (TypeError, ValueError):
        return False
    if not rows1:
        return False
    variants = (
        rows1,
        [list(reversed(row)) for row in rows1],
        list(reversed(rows1)),
        [list(reversed(row)) for row in reversed(rows1)],
        [list(col) for col in zip(*rows1)],
        [list(reversed(col)) for col in zip(*rows1)],
        list(reversed([list(col) for col in zip(*rows1)])),
        [list(reversed(col)) for col in reversed(list(zip(*rows1)))],
    )
    for variant in variants:
        flat = [tuple(float(c) for c in pt) for row in variant for pt in row]
        if _poles_match(p0, flat):
            return True
    return False


def _paraboloids_same(left: dict, right: dict) -> bool:
    """True when two ``paraboloid`` attrs name one leftover.

    Axis, vertex, and focal stay. STEP / a fillet remnant
    may walk the leftover the other way — a flipped axis
    is this leftover, not a grown focal. An Offset
    leftover of that paraboloid (Wave 168) matches only
    at the same leftover offset; a missing offset is the
    basis paraboloid (0). Do not invent a grown focal —
    the offset of a paraboloid is not a grown paraboloid.
    An off-axis parabola is the Wave 156 leftover. A
    line-revolution leftover is the cylinder / cone /
    hyperboloid leftover.
    """
    a0 = _unit3(left.get('axis'))
    a1 = _unit3(right.get('axis'))
    if a0 is None or a1 is None:
        return False
    if abs(abs(sum(x * y for x, y in zip(a0, a1))) - 1.0) > _SURFACE_ANGLE_TOL:
        return False
    try:
        p0 = tuple(float(c) for c in left['point'])
        p1 = tuple(float(c) for c in right['point'])
        f0 = float(left['focal'])
        f1 = float(right['focal'])
    except (KeyError, TypeError, ValueError):
        return False
    if len(p0) != 3 or len(p1) != 3:
        return False
    if abs(f0 - f1) > _SURFACE_LENGTH_TOL_MM:
        return False
    if math.dist(p0, p1) >= _SURFACE_LENGTH_TOL_MM:
        return False
    return _leftover_offset_same(left, right)


def _same_sampled_surface(left, right) -> bool:
    """True when two ``other`` faces share an untrimmed surface.

    A fillet remnant keeps the Geom_Surface and loses area.
    Pairwise UV grids can disagree after a U/V flip, so this
    is a Hausdorff of the two sample sets. Infinite / unreadable
    bounds return False rather than inventing a match. Planes
    never take this path — opposite slab faces stay distinct.
    """
    pts0 = _sample_untrimmed_surface_mm(left)
    pts1 = _sample_untrimmed_surface_mm(right)
    if not pts0 or not pts1:
        return False
    return _point_sets_close(pts0, pts1, _SURFACE_LENGTH_TOL_MM)


def _sample_untrimmed_surface_mm(occ_face, n: int = 5) -> list:
    """``n×n`` XYZ samples on ``BRep_Tool.Surface``, location applied."""
    from OCC.Core.BRep import BRep_Tool

    surf = BRep_Tool.Surface(occ_face)
    if surf is None:
        return []
    try:
        umin, umax, vmin, vmax = surf.Bounds()
    except Exception:
        return []
    try:
        span_u = float(umax) - float(umin)
        span_v = float(vmax) - float(vmin)
    except (TypeError, ValueError):
        return []
    if not math.isfinite(span_u) or not math.isfinite(span_v):
        return []
    if abs(span_u) > 1e6 or abs(span_v) > 1e6:
        return []
    if abs(span_u) < 1e-12 or abs(span_v) < 1e-12:
        return []
    trsf = None
    try:
        loc = occ_face.Location()
        if loc is not None and not loc.IsIdentity():
            trsf = loc.Transformation()
    except Exception:
        trsf = None
    points = []
    denom = float(max(n - 1, 1))
    for i in range(n):
        u = float(umin) + span_u * (i / denom)
        for j in range(n):
            v = float(vmin) + span_v * (j / denom)
            try:
                pnt = surf.Value(u, v)
            except Exception:
                return []
            if trsf is not None:
                try:
                    pnt.Transform(trsf)
                except Exception:
                    return []
            try:
                points.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
            except Exception:
                return []
    return points


def _point_sets_close(left, right, tol: float) -> bool:
    """Symmetric nearest-neighbour: every sample has a partner within ``tol``."""
    if not left or not right:
        return False
    for point in left:
        if min(math.dist(point, other) for other in right) > tol:
            return False
    for point in right:
        if min(math.dist(point, other) for other in left) > tol:
            return False
    return True


def predicted_drafted_import_attrs(source_face, part, identifier):
    """``occ_face_attrs``-shaped surface after drafts that tilt ``identifier``.

    Fillet / chamfer / cut / shell leave the equation alone. A
    draft replaces it. Remnant naming still uses surface identity
    — the *predicted* tilted plane, or the predicted cone when
    the source is a cylinder drafted along its axis, not a
    re-sort of the edited solid. Returns ``None`` when no draft
    tilts this name, or the face is not a plane / axial
    cylinder OCC can draft.
    """
    if source_face is None or not identifier:
        return None
    from kenforma.drawing.binding.expected import _apply_drafts_to_attrs
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    try:
        attrs = dict(occ_face_attrs(source_face))
    except Exception:
        return None
    drafted = _apply_drafts_to_attrs(attrs, part, identifier)
    if drafted is attrs:
        return None
    if drafted.get('kind') in ('unknown', 'nonexistent'):
        return None
    return drafted


def _is_import_native_cut(node) -> bool:
    """True when ``node`` is an import-only body cut this slice ships.

    ``cut_extrude`` / ``shell`` have their own kinds.
    ``cut_revolve`` is kind ``revolve`` with ``hollow=True``
    (the API also used to plant ``cut_revolve`` in older tests).
    ``cut_sweep`` is kind ``sweep`` with ``hollow=True``
    (older tests may plant ``cut_sweep``).
    """
    kind = getattr(node, 'kind', None)
    if kind in _IMPORT_NATIVE_CUT_KINDS:
        return True
    if kind in ('cut_revolve', 'cut_sweep'):
        return True
    if kind in ('revolve', 'sweep'):
        params = getattr(node, 'params', None) or {}
        return bool(params.get('hollow'))
    return False


def import_has_native_edits(part) -> bool:
    """True when a native op on this part has edited an imported body.

    A fillet, chamfer, or draft of ``Imported.plane_N`` edits the
    foreign body in place. A ``cut_extrude``, ``shell``,
    ``cut_revolve``, or ``cut_sweep`` that arrives before any
    native solid does the same — the edit writes
    ``_imported_shapes``, not the native accumulator. The
    evaluator and the tessellator need this so they stop treating
    the original STEP or IGES bytes as the live solid.
    """
    from kenforma.geometry.iges_import import (
        IMPORT_IGES_KIND,
        node_is_import_iges,
    )
    from kenforma.geometry.rounding_select import (
        draft_face_ids, rounding_face_id,
    )

    from kenforma.part.active import active_feature_nodes

    registry = getattr(part, '_face_registry', None)
    seen_import = False
    seen_native = False
    for node in active_feature_nodes(part):
        kind = getattr(node, 'kind', None)
        if kind in (IMPORT_STEP_KIND, IMPORT_IGES_KIND):
            seen_import = True
            continue
        if kind in _NATIVE_SOLID_KINDS:
            params = getattr(node, 'params', None) or {}
            if not params.get('hollow'):
                seen_native = True
        if (_is_import_native_cut(node)
                and seen_import and not seen_native):
            return True
        selectors = []
        if kind == 'draft':
            selectors = list(draft_face_ids(getattr(node, 'params', None) or {}))
        elif kind in _IMPORT_NATIVE_EDIT_KINDS:
            face_id = rounding_face_id(getattr(node, 'params', None) or {})
            if face_id:
                selectors = [face_id]
        for face_id in selectors:
            created_by = None
            if registry is not None:
                named = registry.find(face_id)
                if named is not None:
                    created_by = getattr(named, 'created_by', None)
            if created_by is None and '.' in face_id:
                created_by = face_id.split('.', 1)[0]
            if created_by and (
                    node_is_import_step(part, created_by)
                    or node_is_import_iges(part, created_by)):
                return True
    return False


#: ``(resolved path, content hash, feature name, S1 version)`` ->
#: ``{face name: OCC face}``. The disk cache binds every imported face
#: through :func:`occ_face_for_import_suffix`, so without this map an
#: 842-face file was read, healed and S1-sorted 849 times (#4538).
#: The content hash is re-checked on every call, so changed bytes
#: miss. Bounded LRU; :func:`clear_import_face_cache` empties it.
_IMPORT_FACE_MAPS: 'OrderedDict[tuple, dict]' = OrderedDict()
_IMPORT_FACE_MAPS_MAX = 4
_IMPORT_FACE_MAPS_LOCK = threading.Lock()

#: ``(resolved path, content_hash, fast_import, reader_ids...)`` -> ``(shape, n_roots)``.
_STEP_COMPOUND_CACHE: 'OrderedDict[tuple, tuple]' = OrderedDict()
_STEP_COMPOUND_CACHE_MAX = 128
_STEP_COMPOUND_CACHE_LOCK = threading.Lock()
_STEP_BBOX_CACHE: 'OrderedDict[tuple, tuple | None]' = OrderedDict()
_STEP_FACE_SUFFIX_CACHE: 'OrderedDict[tuple, tuple[str, ...]]' = OrderedDict()


def _step_import_cache_enabled() -> bool:
    raw = os.environ.get('KENFORMA_DISABLE_STEP_IMPORT_CACHE', '').strip().lower()
    return raw not in ('1', 'true', 'yes', 'on')


def clear_step_import_cache() -> None:
    """Forget every memoised STEP compound, bbox, and face map."""
    with _IMPORT_FACE_MAPS_LOCK:
        _IMPORT_FACE_MAPS.clear()
    with _STEP_COMPOUND_CACHE_LOCK:
        _STEP_COMPOUND_CACHE.clear()
        _STEP_BBOX_CACHE.clear()
        _STEP_FACE_SUFFIX_CACHE.clear()


def clear_import_face_cache() -> None:
    """Forget every memoised imported-face map and STEP compound."""
    clear_step_import_cache()


def occ_face_for_import_suffix(part, node, suffix: str):
    """The OCC face the S1 sort assigned to ``{node.name}.{suffix}``.

    The path policy and content hash are checked on every call; the
    read and the S1 sort run once per (file bytes, feature, version).
    """
    resolved, digest = _resolve_step_for_node(part, node)
    key = (str(resolved), digest, node.name, import_s1_naming(node=node))
    with _IMPORT_FACE_MAPS_LOCK:
        faces = _IMPORT_FACE_MAPS.get(key)
        if faces is not None:
            _IMPORT_FACE_MAPS.move_to_end(key)
    if faces is None:
        fast = bool((getattr(node, 'params', None) or {}).get('fast_import', False))
        shape, _n_roots = read_step_compound(
            resolved, fast_import=fast, content_hash=digest,
        )
        faces = {}
        for name, face in named_import_face_pairs(
                shape, node.name, node=node):
            faces.setdefault(name, face)
        with _IMPORT_FACE_MAPS_LOCK:
            _IMPORT_FACE_MAPS[key] = faces
            _IMPORT_FACE_MAPS.move_to_end(key)
            while len(_IMPORT_FACE_MAPS) > _IMPORT_FACE_MAPS_MAX:
                _IMPORT_FACE_MAPS.popitem(last=False)
    return faces.get(f'{node.name}.{suffix}')


def _face_signature_from_occ(occ_face):
    """Build a :class:`FaceGeometricSignature` from one OCC face (#4803)."""
    from kenforma.geometry.registry import FaceGeometricSignature

    kind = surface_kind_name(occ_face)
    area, cx, cy, cz = face_sort_key(occ_face)
    nx, ny, nz, _xmin, _ymin, _zmin = _face_tie_break_key(occ_face)
    radius_mm = None
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Sphere
        adapt = BRepAdaptor_Surface(occ_face)
        gtype = adapt.GetType()
        if gtype == GeomAbs_Cylinder:
            radius_mm = float(adapt.Cylinder().Radius())
        elif gtype == GeomAbs_Sphere:
            radius_mm = float(adapt.Sphere().Radius())
    except Exception:
        pass
    return FaceGeometricSignature(
        kind=kind,
        area_mm2=float(area),
        centroid_mm=(float(cx), float(cy), float(cz)),
        normal=(float(nx), float(ny), float(nz)),
        radius_mm=radius_mm,
    )


def imported_face_signature(part, identifier: str):
    """Compute a :class:`FaceGeometricSignature` for an imported STEP face, or ``None``."""
    if not occ_available() or '.' not in identifier:
        return None
    stem, suffix = identifier.rsplit('.', 1)
    node = None
    for cand in imported_feature_nodes(part):
        from kenforma.part.feature_names import face_stem
        if face_stem(cand) == stem or cand.name == stem:
            node = cand
            break
    if node is None:
        return None
    try:
        occ_face = occ_face_for_import_suffix(part, node, suffix)
    except Exception:
        return None
    if occ_face is None:
        return None
    return _face_signature_from_occ(occ_face)


def imported_feature_face_signatures(part, node=None) -> dict:
    """Return ``{face_identifier: FaceGeometricSignature}`` for imported STEP node(s)."""
    if not occ_available():
        return {}
    from kenforma.part.feature_names import face_stem

    nodes = [node] if node is not None else imported_feature_nodes(part)
    out = {}
    for nd in nodes:
        try:
            shape, _n_roots, _path, _digest = read_step_for_node(part, nd)
        except Exception:
            continue
        stem = face_stem(nd)
        for ident, occ_face in named_import_face_pairs(shape, stem, node=nd):
            out[ident] = _face_signature_from_occ(occ_face)
    return out


def _imported_plane_extent_allows(source_face, candidate) -> bool:
    """True when ``candidate`` overlaps the imported plane's extent.

    Non-planes are not gated. A missing measurement keeps the
    match so an existing correct bind does not break. Stated
    tolerance: ``_IMPORT_PLANE_EXTENT_TOL_MM`` (1e-3 mm) on the
    AABB reject and on ``BRepClass_FaceClassifier``.
    """
    if surface_kind_name(source_face) != 'plane':
        return True
    if surface_kind_name(candidate) != 'plane':
        return True
    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    try:
        source_attrs = occ_face_attrs(source_face)
        candidate_attrs = occ_face_attrs(candidate)
    except Exception:
        return True
    source_bbox = source_attrs.get('bbox')
    candidate_bbox = candidate_attrs.get('bbox')
    if (source_bbox is not None and candidate_bbox is not None
            and len(source_bbox) == 6 and len(candidate_bbox) == 6):
        pad = _IMPORT_PLANE_EXTENT_TOL_MM
        disjoint = any(
            candidate_bbox[i + 3] < source_bbox[i] - pad
            or source_bbox[i + 3] < candidate_bbox[i] - pad
            for i in range(3)
        )
        if disjoint:
            return False
    try:
        return _coplanar_face_regions_overlap(source_face, candidate)
    except Exception:
        return True


def _coplanar_face_regions_overlap(left, right) -> bool:
    """True when an interior sample of one plane face lies IN the other.

    Boundary-only contact (a Cut hole's rim vs the tool cap) is not
    overlap. ``_IMPORT_PLANE_EXTENT_TOL_MM`` is the classifier
    tolerance.

    A face with no interior grid sample (a thin wall or ring that
    falls between the grid points) is a missing measurement, not a
    miss. It keeps the match, as :func:`_imported_plane_extent_allows`
    documents (Kernel 5884239187).
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepClass import BRepClass_FaceClassifier
    from OCC.Core.TopAbs import TopAbs_IN

    tol = _IMPORT_PLANE_EXTENT_TOL_MM
    grid = _IMPORT_PLANE_SAMPLE_GRID

    def _interior_samples(face):
        adapt = BRepAdaptor_Surface(face, True)
        umin, umax = adapt.FirstUParameter(), adapt.LastUParameter()
        vmin, vmax = adapt.FirstVParameter(), adapt.LastVParameter()
        points = []
        for i in range(grid):
            u = umin + (i + 0.5) / grid * (umax - umin)
            for j in range(grid):
                v = vmin + (j + 0.5) / grid * (vmax - vmin)
                point = adapt.Value(u, v)
                classifier = BRepClass_FaceClassifier()
                classifier.Perform(face, point, tol)
                if classifier.State() == TopAbs_IN:
                    points.append(point)
        return points

    left_pts = _interior_samples(left)
    if not left_pts:
        return True
    for point in left_pts:
        classifier = BRepClass_FaceClassifier()
        classifier.Perform(right, point, tol)
        if classifier.State() == TopAbs_IN:
            return True
    right_pts = _interior_samples(right)
    if not right_pts:
        return True
    for point in right_pts:
        classifier = BRepClass_FaceClassifier()
        classifier.Perform(left, point, tol)
        if classifier.State() == TopAbs_IN:
            return True
    return False


def identity_import_assignments(part, compound=None, occ_faces=None) -> dict:
    """``NamedFace → (occ_face, …)`` by the S1 sort, not the matcher.

    Outline §3: an imported face has no feature-tree prediction. The
    prediction *is* the face.

    When ``occ_faces`` is the HLR explorer list, winners are those
    wrappers so the invert can find them. An import-only part names
    the evaluated compound directly — no second STEP read, no float
    key join. Mixed native+import still joins by the identity key.
    A plane that matches only by infinite normal + offset must also
    pass :func:`_imported_plane_extent_allows` (recorded region
    overlap, 1e-3 mm); a larger coplanar face does not take the name.
    """
    if not occ_available():
        return {}

    imported = imported_feature_nodes(part)
    if not imported:
        return {}

    registry = getattr(part, '_face_registry', None)
    if occ_faces is not None:
        target_faces = list(occ_faces)
    elif compound is not None:
        target_faces = list(iter_faces(compound))
    else:
        target_faces = None

    assignments: dict = {}

    def _bind(identifier: str, source_face) -> None:
        named = registry.find(identifier) if registry is not None else None
        if named is None:
            return
        if target_faces is None:
            assignments[named] = (source_face,)
            return
        matches = [face for face in target_faces
                   if same_occ_face(face, source_face)]
        if not matches:
            key = face_identity_key(source_face)
            matches = [face for face in target_faces
                       if face_identity_key(face) == key]
        if not matches:
            # After a fillet, chamfer, cut, cut_revolve, cut_sweep, or shell
            # the remnant has a new area/centroid. Surface
            # identity (plane / cylinder / cone / sphere / torus /
            # extruded-ellipse / revolved leftover / offset
            # leftover, or sampled ``other``) keeps the
            # imported name; a re-sort of the edited solid would
            # silently rename it.
            #
            # A REMOVED shell opening is the exception. OCC
            # MakeThickSolidByJoin leaves a new rim face on the
            # opening plane (same equation, different face — the
            # join between outer and inner). That rim is not the
            # opening. Binding it would keep a REMOVED name live.
            from kenforma.geometry.face import FaceStatus
            if named.status is FaceStatus.REMOVED:
                return
            matches = [face for face in target_faces
                       if same_surface_identity(face, source_face)
                       and _imported_plane_extent_allows(source_face, face)]
        if not matches:
            # A draft replaces the plane equation (or a
            # cylinder's with the predicted cone). Surface
            # identity of that prediction keeps the imported
            # name on the remnant.
            predicted = predicted_drafted_import_attrs(
                source_face, part, identifier)
            if predicted is not None:
                from kenforma.drawing.binding.occ_attrs import occ_face_attrs
                matches = []
                for face in target_faces:
                    try:
                        if _attrs_same_surface(predicted, occ_face_attrs(face)):
                            matches.append(face)
                    except Exception:
                        continue
        if matches:
            assignments[named] = tuple(matches)

    # Import-only, one foreign body, not yet edited: the evaluated
    # compound *is* the imported solid (possibly wrapped). Name
    # those faces by the S1 sort. After a native fillet, chamfer,
    # cut, cut_revolve, cut_sweep, shell, or draft the sort would renumber
    # remnants — fall through to the STEP-file pairing and match
    # by surface identity (predicted tilted plane after a draft).
    if (compound is not None and len(imported) == 1
            and not has_native_solid(part)
            and not import_has_native_edits(part)):
        node = imported[0]
        for identifier, face in named_import_face_pairs(
                compound, node.name, node=node):
            _bind(identifier, face)
        return assignments

    for node in imported:
        try:
            shape, _n_roots, _path, _digest = read_step_for_node(part, node)
        except StepImportError:
            continue
        for identifier, face in named_import_face_pairs(
                shape, node.name, node=node):
            _bind(identifier, face)
    return assignments


def imported_node_bbox_si(part, node):
    """AABB of one ``import_step`` node, SI metres, or ``None``."""
    if not occ_available():
        return None
    try:
        resolved, digest = _resolve_step_for_node(part, node)
    except StepImportError:
        return None
    bkey = (str(resolved), str(digest)) if _step_import_cache_enabled() else None
    if bkey is not None:
        with _STEP_COMPOUND_CACHE_LOCK:
            if bkey in _STEP_BBOX_CACHE:
                _STEP_BBOX_CACHE.move_to_end(bkey)
                return _STEP_BBOX_CACHE[bkey]
        if not step_reader_is_monkeypatched():
            disk_bbox = parse_cached_bbox_si(load_step_meta_from_disk(digest))
            if disk_bbox is not None:
                with _STEP_COMPOUND_CACHE_LOCK:
                    _STEP_BBOX_CACHE[bkey] = disk_bbox
                    _STEP_BBOX_CACHE.move_to_end(bkey)
                return disk_bbox
    try:
        params = getattr(node, 'params', None) or {}
        shape, _n_roots = read_step_compound(resolved, fast_import=bool(params.get('fast_import', False)), content_hash=digest)
    except StepImportError:
        return None
    bbox = shape_bbox_si(shape)
    if bkey is not None:
        with _STEP_COMPOUND_CACHE_LOCK:
            _STEP_BBOX_CACHE[bkey] = bbox
            _STEP_BBOX_CACHE.move_to_end(bkey)
            while len(_STEP_BBOX_CACHE) > _STEP_COMPOUND_CACHE_MAX:
                _STEP_BBOX_CACHE.popitem(last=False)
        if bbox is not None and not step_reader_is_monkeypatched():
            save_step_meta_to_disk(digest, bbox_si=bbox)
    return bbox


def shape_bbox_si(shape):
    """AABB of an OCC shape in SI metres, or ``None`` if void."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    if box.IsVoid():
        return None
    x0, y0, z0, x1, y1, z1 = box.Get()
    s = _MM_TO_M
    return ((x0 * s, y0 * s, z0 * s), (x1 * s, y1 * s, z1 * s))


def read_step_for_node(part, node, *, progress_callback=None):
    """Resolve, policy-check, re-hash, and read the node's STEP file.

    Returns ``(shape, n_roots, resolved_path, content_hash)``.
    """
    resolved, digest = _resolve_step_for_node(part, node)
    params = getattr(node, 'params', None) or {}
    fast = bool(params.get('fast_import', False))
    shape, n_roots = read_step_compound(
        resolved,
        fast_import=fast,
        progress_callback=progress_callback,
        content_hash=digest,
    )
    return shape, n_roots, resolved, digest


def _resolve_step_for_node(part, node):
    """Resolve, policy-check and re-hash the node's STEP file.

    Returns ``(resolved_path, content_hash)`` without reading it.
    """
    params = getattr(node, 'params', None) or {}
    raw_path = params.get('path')
    if not raw_path:
        raise StepImportError(
            f"import_step feature {getattr(node, 'name', '?')!r} "
            f"has no path"
        )
    resolved = resolve_step_path(raw_path, part)
    from kenforma.runner import Classification
    classification = getattr(part, 'classification', None)
    if classification is None:
        classification = Classification.UNCONTROLLED
    assert_step_location_allowed(resolved, classification)
    digest = check_content_hash(node, resolved)
    return resolved, digest


def propagate_import_faces(reg: 'FaceRegistry', node: 'FeatureNode',
                           part: 'Part') -> None:
    """Register faces for an ``import_step`` node.

    Needs OpenCASCADE to measure the file. Without it the node still
    exists (the hash is the tree), and naming waits for a machine
    that can read B-rep.
    """
    from kenforma.geometry.face import FaceStatus, NamedFace

    if not occ_available():
        return

    params = getattr(node, 'params', None) or {}
    if params.get('fast_import', False):
        # Large vendor STEP fast-import path (#4810): skip exhaustive per-face
        # SurfaceProperties/Bnd_Box classification across tens of thousands of faces.
        return

    from kenforma.part.feature_names import face_stem
    stem = face_stem(node)
    resolved, digest = _resolve_step_for_node(part, node)
    s1_ver = import_s1_naming(node=node)
    skey = (str(resolved), str(digest), s1_ver) if _step_import_cache_enabled() else None
    suffixes = None
    if skey is not None:
        with _STEP_COMPOUND_CACHE_LOCK:
            suffixes = _STEP_FACE_SUFFIX_CACHE.get(skey)
            if suffixes is not None:
                _STEP_FACE_SUFFIX_CACHE.move_to_end(skey)
        if suffixes is None and not step_reader_is_monkeypatched():
            disk_suf = parse_cached_face_suffixes(load_step_meta_from_disk(digest), s1_ver)
            if disk_suf is not None:
                suffixes = disk_suf
                with _STEP_COMPOUND_CACHE_LOCK:
                    _STEP_FACE_SUFFIX_CACHE[skey] = suffixes
                    _STEP_FACE_SUFFIX_CACHE.move_to_end(skey)
    if suffixes is None:
        shape, _n_roots = read_step_compound(resolved, fast_import=False, content_hash=digest)
        prefix = f'{stem}.'
        suffixes = tuple(
            ident[len(prefix):] if ident.startswith(prefix) else ident
            for ident in named_import_identifiers(shape, stem, node=node)
        )
        if skey is not None:
            with _STEP_COMPOUND_CACHE_LOCK:
                _STEP_FACE_SUFFIX_CACHE[skey] = suffixes
                _STEP_FACE_SUFFIX_CACHE.move_to_end(skey)
                while len(_STEP_FACE_SUFFIX_CACHE) > _STEP_COMPOUND_CACHE_MAX:
                    _STEP_FACE_SUFFIX_CACHE.popitem(last=False)
            if not step_reader_is_monkeypatched():
                save_step_meta_to_disk(digest, bbox_si=shape_bbox_si(shape), s1_ver=s1_ver, face_suffixes=suffixes)
    for suf in suffixes:
        reg.add(NamedFace(identifier=f'{stem}.{suf}', status=FaceStatus.ACTIVE, created_by=node.name))


def imported_feature_nodes(part) -> list:
    """Active ``import_step`` nodes on ``part``.

    Active is :func:`kenforma.part.active.active_feature_nodes`:
    not suppressed, and not past the rollback bar.
    """
    from kenforma.part.active import active_feature_nodes

    return [
        node for node in active_feature_nodes(part)
        if getattr(node, 'kind', None) == IMPORT_STEP_KIND
    ]


def has_native_solid(part) -> bool:
    """True if an active native additive feature has built a solid."""
    from kenforma.part.active import active_feature_nodes

    for node in active_feature_nodes(part):
        if getattr(node, 'kind', None) in _NATIVE_SOLID_KINDS:
            params = getattr(node, 'params', None) or {}
            if params.get('hollow'):
                continue
            return True
    return False


def node_is_import_step(part, name: str) -> bool:
    """True when ``name`` is an ``import_step`` feature on ``part``."""
    index = getattr(part, '_feature_index', None) or {}
    node = index.get(name)
    return node is not None and getattr(node, 'kind', None) == IMPORT_STEP_KIND
