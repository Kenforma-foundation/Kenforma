"""
kenforma.geometry.iges_import
=============================
Foreign-body IGES import.

A vendor IGES file enters a part as ``import_iges``: path plus a
``sha256:`` content hash, the same pin shape ``import_step`` uses.
The reader is ``IGESCAFControl_Reader`` when names or colours are
present, else ``IGESControl_Reader``. Solids and open surfaces both
transfer, including a well-formed lone type-128 B-spline. Loss is
the OCC transfer result: roots the reader skipped or failed, or
type-128 DEs whose transfer produced no shape. Those raise or warn
``N B-spline surfaces could not be transferred by OCC 8.0.1.2``
and the skip count is stored for the status line. The file's own
unit is honoured; OCC converts into the cascade unit
(millimetres), the same as STEP.

A CAF failure falls back to the geometry reader with a visible
warning (names and colours will not transfer). Failed individual
roots are skipped and counted. Solids are kept as-is; only loose
faces and shells are sewn, each root on its own (two touching
sheet roots are not sewn together). More than one solid is kept
as a compound and warned, not fused. IGESCAFControl does not
emit XCAF assembly labels (IGES 402/408 become compounds), so
multi-part files take that compound path.

Face identifiers fall back to the S1 surface-kind sort when XCAF
does not name the faces. XCAF names become aliases; XCAF colours
are attached when ColorTool gives them.
"""

from __future__ import annotations

import re
import warnings
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from kenforma.geometry.step_import import (
    StepContentChangedWarning,
    StepImportError,
    StepImportUnavailableError,
    assert_step_location_allowed,
    hash_step_bytes,
    hash_step_file,
    occ_available,
    resolve_step_path,
)

if TYPE_CHECKING:
    from kenforma.geometry.registry import FaceRegistry
    from kenforma.part import FeatureNode, Part

IMPORT_IGES_KIND: str = 'import_iges'

#: Suffixes the File menu and the path resolver accept.
IGES_SUFFIXES = ('.igs', '.iges')

NO_OCC_SENTENCE = (
    'pythonocc-core is required to read an IGES file. '
    'Install pythonocc-core with: '
    'conda install -c conda-forge pythonocc-core'
)

OPEN_BODY_SENTENCE = (
    'Imported IGES is not a closed solid ({kind}, '
    '{n_solids} solid(s), {n_shells} shell(s), {n_faces} face(s)). '
    'The body is kept as a reference; booleans that need a solid '
    'will not see a volume.'
)

MULTI_BODY_SENTENCE = (
    'This IGES file has disconnected bodies '
    '({n_solids} solid(s), {n_shells} shell(s), {n_faces} face(s)). '
    'They are kept as a compound and not fused. Split the file '
    'and import each body separately if you need one solid.'
)


def multi_body_sentence(*, n_solids: int = 0, n_shells: int = 0,
                        n_faces: int = 0) -> str:
    """Warn that bodies were not fused.

    The leading count is solids or connected shells, never a face
    count. Face-only files omit the number.
    """
    if int(n_solids) > 1:
        head = f'This IGES file has {int(n_solids)} disconnected bodies '
    elif int(n_shells) > 1:
        head = f'This IGES file has {int(n_shells)} disconnected bodies '
    else:
        head = 'This IGES file has disconnected bodies '
    return (
        f'{head}({int(n_solids)} solid(s), {int(n_shells)} shell(s), '
        f'{int(n_faces)} face(s)). They are kept as a compound and '
        f'not fused. Split the file and import each body separately '
        f'if you need one solid.'
    )

CAF_FALLBACK_SENTENCE = (
    'IGESCAFControl_Reader failed for {path} ({reason}); '
    'falling back to IGESControl_Reader. Names and colours '
    'will not transfer.'
)

CAF_LOSS_SENTENCE = (
    'IGESCAFControl_Reader transferred {n_free} free shape(s) '
    'of {n_roots} root(s) in {path}; falling back to '
    'IGESControl_Reader so geometry is not dropped. Names '
    'and colours will not transfer.'
)

SKIPPED_ROOTS_SENTENCE = (
    'IGES import skipped {n_skipped} of {n_roots} roots; '
    'those entities were not transferred.'
)

BSPLINE_LOSS_SENTENCE = (
    '{n} B-spline surfaces could not be transferred by OCC 8.0.1.2'
)


_ALIAS_SAFE = re.compile(r'[^A-Za-z0-9_]+')

#: (resolved path, mtime_ns, size, content hash) → last successful read.
#: Copies go out; the cache itself is LRU-capped. Size and mtime
#: still bound the key; the digest refuses a same-stat vendor swap.
READ_CACHE_LIMIT = 8
_READ_CACHE: OrderedDict[
    tuple[str, int, int, str], 'IgesReadResult'
] = OrderedDict()


class IgesImportWarning(UserWarning):
    """Non-fatal IGES import notice (fallback, open body, skipped roots)."""


class IgesImportError(StepImportError):
    """The IGES file could not be read or transferred."""


class IgesImportUnavailableError(StepImportUnavailableError, IgesImportError):
    """pythonocc-core is missing; the IGES reader cannot run."""


class IgesContentChangedWarning(StepContentChangedWarning, IgesImportWarning):
    """The file bytes no longer match the stored ``content_hash``."""


@dataclass
class IgesReadResult:
    """One IGES file after transfer, sew, and classification."""

    shape: object
    n_roots: int
    doc: object | None
    body_kind: str = 'faces'
    n_solids: int = 0
    n_shells: int = 0
    n_faces: int = 0
    n_skipped: int = 0
    used_caf: bool = False
    warnings: list[str] = field(default_factory=list)
    path: Optional[Path] = None
    content_hash: Optional[str] = None

    def __iter__(self):
        yield self.shape
        yield self.n_roots
        yield self.doc


@dataclass
class IgesShapeClass:
    kind: str
    n_solids: int
    n_shells: int
    n_faces: int
    shape: object


_IGES_CONTROLLER_INITED = False


def _ensure_iges_controller_init() -> None:
    """Register IGES ``Interface_Static`` names. At most once per process.

    OCC 8.0.1 registers ``xstep.cascade.unit`` and ``write.iges.unit``
    only after ``IGESControl_Controller.Init()``. Import and export set
    those names through :class:`InterfaceStaticGuard`, so Init must run
    before the first ``IsPresent`` / ``SetCVal``. ``ImportError`` is
    swallowed when pythonocc-core is absent; any other failure raises.
    """
    global _IGES_CONTROLLER_INITED
    if _IGES_CONTROLLER_INITED:
        return
    try:
        from OCC.Core.IGESControl import IGESControl_Controller
    except ImportError:
        return
    if hasattr(IGESControl_Controller, 'Init'):
        IGESControl_Controller.Init()
    _IGES_CONTROLLER_INITED = True


def _interface_static():
    """OCC ``Interface_Static`` class. Private so tests can substitute."""
    from OCC.Core.Interface import Interface_Static
    return Interface_Static


class InterfaceStaticGuard:
    """Save and restore OCC ``Interface_Static`` C/I values.

    ``changes`` are ``(name, 'C'|'I', new_value)``. A name that is
    not present is still set; restore writes the old value back
    only when one was read. ``IGESControl_Controller.Init()`` runs
    first so IGES statics exist before they are read or written.
    """

    def __init__(self, *changes):
        self._changes = changes
        self._saved: list[tuple] = []

    def __enter__(self):
        static = _interface_static()

        _ensure_iges_controller_init()
        self._saved = []
        try:
            for name, kind, value in self._changes:
                old = _static_get(static, name, kind)
                self._saved.append((name, kind, old))
                _static_set(static, name, kind, value)
        except Exception:
            self._restore_saved(static)
            raise
        return self

    def __exit__(self, *_exc):
        self._restore_saved(_interface_static())
        return False

    def _restore_saved(self, static) -> None:
        """Write readable saved values back, reverse of the attempt order.

        A restore failure is swallowed so later names still run and an
        entry-time exception is not replaced.
        """
        for name, kind, old in reversed(self._saved):
            if old is None:
                continue
            try:
                _static_set(static, name, kind, old)
            except Exception:                      # noqa: BLE001
                pass


def _static_get(static, name: str, kind: str):
    present = True
    if hasattr(static, 'IsPresent'):
        try:
            present = bool(static.IsPresent(name))
        except Exception:                          # noqa: BLE001
            present = True
    if not present:
        return None
    try:
        if kind == 'I':
            return static.IVal(name)
        return static.CVal(name)
    except Exception:                              # noqa: BLE001
        return None


def _static_set(static, name: str, kind: str, value) -> None:
    if kind == 'I' and hasattr(static, 'SetIVal'):
        ok = static.SetIVal(name, int(value))
        setter = 'SetIVal'
        shown = int(value)
    else:
        ok = static.SetCVal(name, str(value))
        setter = 'SetCVal'
        shown = str(value)
    if ok is False or ok == 0:
        raise RuntimeError(
            f"Interface_Static.{setter}({name!r}, {shown!r}) returned {ok!r}"
        )


def _transfer_ok(value) -> bool:
    """True for a CAF/Control Transfer that actually ran.

    A literal ``False``, ``0``, or ``None`` is a refusal. OCC
    booleans and ``IFSelect_RetDone`` both count as success.
    """
    if value is False or value is None:
        return False
    if value is True:
        return True
    try:
        from OCC.Core.IFSelect import IFSelect_RetDone
        if value == IFSelect_RetDone:
            return True
        as_int = int(value)
        if as_int == int(IFSelect_RetDone):
            return True
        if as_int == 0:
            return False
    except (TypeError, ValueError):
        pass
    return bool(value)


def resolve_iges_path(path, part=None) -> Path:
    """Where the referenced IGES file actually is.

    Same search as :func:`resolve_step_path`. The error names IGES.
    """
    try:
        return resolve_step_path(path, part)
    except StepImportError as exc:
        text = str(exc)
        if text.startswith('STEP file not found:'):
            raise IgesImportError(
                f'IGES file not found: {path}'
            ) from exc
        raise IgesImportError(text) from exc


def assert_iges_location_allowed(path, classification) -> None:
    """C1 controlled-location rule, IGES wording."""
    try:
        assert_step_location_allowed(path, classification)
    except StepImportError as exc:
        text = str(exc).replace('Referenced STEP', 'Referenced IGES')
        raise IgesImportError(text) from exc


def _reader_call(what, action):
    try:
        return action()
    except IgesImportError:
        raise
    except Exception as exc:                       # noqa: BLE001
        raise IgesImportError(f'{what}: {exc}') from exc


def _cascade_unit_guard():
    """Read into millimetres. The file's own unit is not overridden.

    ``xstep.cascade.unit`` is the OCC model unit; incoming IGES is
    converted from the G-section unit into it. ``read.iges.unit`` is
    not a standard 8.0.1 static and is left alone.
    """
    return InterfaceStaticGuard(('xstep.cascade.unit', 'C', 'MM'))


def _warn(message: str, bucket: list[str] | None = None) -> str:
    warnings.warn(message, IgesImportWarning, stacklevel=3)
    if bucket is not None:
        bucket.append(message)
    return message


def _free_shapes_from_doc(doc) -> list:
    from OCC.Core.TDF import TDF_LabelSequence
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    labels = TDF_LabelSequence()
    getter = getattr(shape_tool, 'GetFreeShapes', None)
    if not callable(getter):
        return []
    getter(labels)
    shapes = []
    # IGESCAFControl_Reader writes flat free shapes. IGES 402/408
    # subfigures become compounds; ShapeTool.IsAssembly is not
    # set. Multi-part files take the compound path in
    # :func:`assemble_iges_shapes`, not an assembly refusal.
    for index in range(1, labels.Length() + 1):
        label = labels.Value(index)
        shape = shape_tool.GetShape(label)
        if shape is not None and not shape.IsNull():
            shapes.append(shape)
    return shapes


def _n_roots_of(reader) -> Optional[int]:
    getter = getattr(reader, 'NbRootsForTransfer', None)
    if not callable(getter):
        return None
    try:
        return int(getter())
    except Exception:                              # noqa: BLE001
        return None


def _count_sub(shape, kind) -> int:
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return 0
    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, kind)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return int(seen.Size())


def _collect_sub(shape, kind) -> list:
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return []
    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, kind)
    out = []
    while walk.More():
        current = walk.Current()
        if seen.Add(current):
            out.append(current)
        walk.Next()
    return out


def _is_closed(shape) -> bool:
    try:
        from OCC.Core.BRep import BRep_Tool
        return bool(BRep_Tool.IsClosed(shape))
    except Exception:                              # noqa: BLE001
        return False


def _map_contains(indexed, shape) -> bool:
    finder = getattr(indexed, 'Contains', None)
    if callable(finder):
        try:
            return bool(finder(shape))
        except Exception:                          # noqa: BLE001
            pass
    try:
        return int(indexed.FindIndex(shape)) > 0
    except Exception:                              # noqa: BLE001
        return False


def _faces_outside_solids(shape, solids) -> list:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    owned = TopTools_IndexedMapOfShape()
    for solid in solids:
        for face in _collect_sub(solid, TopAbs_FACE):
            owned.Add(face)
    loose = []
    for face in _collect_sub(shape, TopAbs_FACE):
        if not _map_contains(owned, face):
            loose.append(face)
    return loose


def _sew_faces(faces, tolerance: float = 1.0e-4):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing

    if not faces:
        return None
    if len(faces) == 1:
        return faces[0]
    sew = BRepBuilderAPI_Sewing(tolerance)
    for face in faces:
        sew.Add(face)
    sew.Perform()
    sewn = sew.SewedShape()
    if sewn is None or sewn.IsNull():
        return faces[0]
    return sewn


def _sew_shapes(shapes, tolerance: float = 1.0e-4):
    """Sew loose faces only. Solids are not added to the sewer."""
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SOLID

    if not shapes:
        return None
    faces = []
    for item in shapes:
        if _count_sub(item, TopAbs_SOLID) >= 1:
            continue
        found = _collect_sub(item, TopAbs_FACE)
        faces.extend(found or [item])
    return _sew_faces(faces, tolerance) if faces else None


def _solid_volume(solid) -> float:
    try:
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        return float(props.Mass())
    except Exception:                              # noqa: BLE001
        return 0.0


def _make_solid_from_shell(shell):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
    from OCC.Core.TopoDS import topods

    if not _is_closed(shell):
        return None
    solid = None
    try:
        from OCC.Core.ShapeFix import ShapeFix_Solid
        fixer = ShapeFix_Solid()
        if hasattr(fixer, 'SetCreateOpenSolidMode'):
            fixer.SetCreateOpenSolidMode(False)
        solid = fixer.SolidFromShell(topods.Shell(shell))
    except Exception:                              # noqa: BLE001
        solid = None
    if solid is None or getattr(solid, 'IsNull', lambda: True)():
        try:
            maker = BRepBuilderAPI_MakeSolid()
            maker.Add(topods.Shell(shell))
            if maker.IsDone():
                solid = maker.Solid()
        except Exception:                          # noqa: BLE001
            return None
    if solid is None or getattr(solid, 'IsNull', lambda: True)():
        return None
    volume = _solid_volume(solid)
    if volume < 0.0:
        try:
            solid.Reverse()
            volume = _solid_volume(solid)
        except Exception:                          # noqa: BLE001
            return None
    if volume <= 0.0:
        return None
    return solid


def _compound_shapes(shapes):
    from kenforma.geometry.step_import import _make_compound
    return _make_compound(shapes)


def assemble_iges_shapes(shapes, *, tolerance: float = 1.0e-4) -> IgesShapeClass:
    """Keep solids as-is; sew loose faces per root, not across roots."""
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID

    solids = []
    open_parts = []
    for shape in shapes or ():
        if shape is None or getattr(shape, 'IsNull', lambda: True)():
            continue
        found = _collect_sub(shape, TopAbs_SOLID)
        if found:
            solids.extend(found)
            loose = _faces_outside_solids(shape, found)
        else:
            loose = _collect_sub(shape, TopAbs_FACE)
        if not loose:
            continue
        sewn = _sew_faces(loose, tolerance)
        shells = _collect_sub(sewn, TopAbs_SHELL) if sewn is not None else []
        if not shells and sewn is not None:
            open_parts.append(sewn)
            continue
        for shell in shells:
            solid = _make_solid_from_shell(shell)
            if solid is not None:
                solids.append(solid)
            else:
                open_parts.append(shell)

    n_solids = len(solids)
    n_open_shells = sum(
        max(_count_sub(part, TopAbs_SHELL), 1) for part in open_parts)
    n_shells = n_open_shells + sum(
        _count_sub(solid, TopAbs_SHELL) for solid in solids)
    n_faces = (
        sum(_count_sub(solid, TopAbs_FACE) for solid in solids)
        + sum(_count_sub(part, TopAbs_FACE) for part in open_parts)
    )
    pieces = list(solids) + list(open_parts)
    if not pieces:
        return IgesShapeClass('empty', 0, 0, 0, None)
    out = pieces[0] if len(pieces) == 1 else _compound_shapes(pieces)

    if n_solids > 1:
        return IgesShapeClass('assembly', n_solids, n_shells, n_faces, out)
    if n_solids == 1 and open_parts:
        return IgesShapeClass('compound', 1, n_shells, n_faces, out)
    if n_solids == 1:
        return IgesShapeClass('solid', 1, n_shells, n_faces, solids[0])
    if len(open_parts) == 1:
        if _count_sub(open_parts[0], TopAbs_SHELL) == 1:
            return IgesShapeClass('shell', 0, 1, n_faces, open_parts[0])
        if n_faces > 1:
            return IgesShapeClass('assembly', 0, n_shells, n_faces, out)
        return IgesShapeClass('faces', 0, 0, n_faces, out)
    if len(open_parts) > 1:
        return IgesShapeClass('assembly', 0, n_shells, n_faces, out)
    return IgesShapeClass('empty', 0, 0, 0, out)


def classify_iges_shape(shape) -> IgesShapeClass:
    """Keep solids; sew loose faces on this shape only."""
    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return IgesShapeClass('empty', 0, 0, 0, shape)
    return assemble_iges_shapes([shape])


def _finish_body(shapes, *, n_roots: int, n_skipped: int, doc,
                 used_caf: bool, notes: list[str], path,
                 tolerance: float = 1.0e-4) -> IgesReadResult:
    if not shapes:
        raise IgesImportError(
            f'IGES file {path} has no transferable geometry.'
        )
    if n_skipped:
        _warn(
            SKIPPED_ROOTS_SENTENCE.format(
                n_roots=n_roots, n_skipped=n_skipped),
            notes,
        )
    classified = assemble_iges_shapes(shapes, tolerance=tolerance)
    body_kind = classified.kind
    if (
        classified.kind in ('assembly', 'compound')
        or classified.n_solids > 1
    ):
        _warn(
            multi_body_sentence(
                n_solids=classified.n_solids,
                n_shells=classified.n_shells,
                n_faces=classified.n_faces,
            ),
            notes,
        )
        body_kind = 'compound'
    if classified.kind in ('shell', 'faces', 'empty') or (
            body_kind == 'compound' and classified.n_solids == 0):
        _warn(
            OPEN_BODY_SENTENCE.format(
                kind=body_kind,
                n_solids=classified.n_solids,
                n_shells=classified.n_shells,
                n_faces=classified.n_faces,
            ),
            notes,
        )
    if classified.kind == 'empty' or classified.shape is None:
        raise IgesImportError(
            f'IGES file {path} has no transferable geometry.'
        )
    return IgesReadResult(
        shape=classified.shape,
        n_roots=n_roots,
        doc=doc if used_caf else None,
        body_kind=body_kind,
        n_solids=classified.n_solids,
        n_shells=classified.n_shells,
        n_faces=classified.n_faces,
        n_skipped=n_skipped,
        used_caf=used_caf,
        warnings=list(notes),
        path=Path(path) if path is not None else None,
    )


def _read_iges_caf(path):
    """Transfer ``path`` into an XCAF document.

    Returns ``(doc, reader, error_or_none)``.
    """
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.IGESCAFControl import IGESCAFControl_Reader
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.XCAFApp import XCAFApp_Application

    _ensure_iges_controller_init()
    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document('MDTV-XCAF')
    app.NewDocument('MDTV-XCAF', doc)
    reader = IGESCAFControl_Reader()
    for name in ('SetNameMode', 'SetColorMode', 'SetLayerMode'):
        setter = getattr(reader, name, None)
        if callable(setter):
            try:
                setter(True)
            except Exception:                      # noqa: BLE001
                pass
    status = reader.ReadFile(str(path))
    if int(status) != int(IFSelect_RetDone):
        return None, None, f'ReadFile status={status}'
    transferred = reader.Transfer(doc)
    if not _transfer_ok(transferred):
        return None, None, f'Transfer returned {transferred!r}'
    return doc, reader, None


def _read_iges_geometry(path):
    """Transfer each IGES root. Failed roots are skipped.

    Returns ``(shapes, n_roots, n_skipped, reader)``.
    """
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.IGESControl import IGESControl_Reader

    _ensure_iges_controller_init()
    reader = _reader_call(
        f'IGESControl_Reader failed for {path}',
        IGESControl_Reader,
    )
    status = _reader_call(
        f'IGESControl_Reader.ReadFile failed for {path}',
        lambda: reader.ReadFile(str(path)),
    )
    if int(status) != int(IFSelect_RetDone):
        raise IgesImportError(
            f'IGES file {path} could not be read '
            f'(status={status}). The file is not valid IGES, '
            f'or it has no transferable geometry.'
        )

    n_roots = _reader_call(
        f'IGESControl_Reader.NbRootsForTransfer failed for {path}',
        lambda: int(reader.NbRootsForTransfer()),
    )
    if n_roots < 1:
        raise IgesImportError(
            f'IGES file {path} has no transferable geometry.'
        )

    shapes = []
    n_skipped = 0
    try:
        reader.TransferRoots()
        n_shapes = int(reader.NbShapes())
        for index in range(1, n_shapes + 1):
            try:
                shape = reader.Shape(index)
            except Exception:                      # noqa: BLE001
                continue
            if shape is None or shape.IsNull():
                continue
            shapes.append(shape)
        n_skipped = max(0, n_roots - len(shapes))
    except Exception:                              # noqa: BLE001
        shapes = []
    if not shapes:
        for index in range(1, n_roots + 1):
            try:
                ok = reader.TransferRoot(index)
            except Exception:                      # noqa: BLE001
                n_skipped += 1
                continue
            if not _transfer_ok(ok):
                n_skipped += 1
                continue
            try:
                shape = reader.Shape(index)
            except Exception:                      # noqa: BLE001
                n_skipped += 1
                continue
            if shape is None or shape.IsNull():
                n_skipped += 1
                continue
            shapes.append(shape)
    if not shapes:
        try:
            one = reader.OneShape()
            if one is not None and not one.IsNull():
                shapes.append(one)
                n_skipped = 0
        except Exception:                          # noqa: BLE001
            pass
    return shapes, n_roots, n_skipped, reader


def _iges_type_number(entity) -> int | None:
    """IGES type code of a transferred entity, or ``None``."""
    if entity is None:
        return None
    getter = getattr(entity, 'TypeNumber', None)
    if callable(getter):
        try:
            return int(getter())
        except Exception:                          # noqa: BLE001
            pass
    try:
        from OCC.Core.IGESData import IGESData_IGESEntity
        iges = IGESData_IGESEntity.DownCast(entity)
        if iges is not None and not getattr(iges, 'IsNull', lambda: False)():
            return int(iges.TypeNumber())
    except Exception:                              # noqa: BLE001
        return None
    return None


def _transfer_shape_of(process, entity):
    """Shape the transfer process bound to ``entity``, or ``None``."""
    if process is None or entity is None:
        return None
    try:
        from OCC.Core.TransferBRep import transferbrep
        shape = transferbrep.ShapeResult(process, entity)
    except Exception:                              # noqa: BLE001
        return None
    if shape is None or getattr(shape, 'IsNull', lambda: True)():
        return None
    return shape


def _process_is_bound(process, entity) -> bool:
    if process is None or entity is None:
        return False
    bound = getattr(process, 'IsBound', None)
    if callable(bound):
        try:
            return bool(bound(entity))
        except Exception:                          # noqa: BLE001
            return False
    return False


def _count_failed_bspline_transfers(reader) -> int:
    """Type-128 DEs the OCC transfer skipped, failed, or left shapeless.

    Counts roots the reader skipped or failed that are type 128, and
    type-128 DEs whose transfer produced no shape. File pointers
    (143 / 144 / 510) are not consulted.
    """
    if reader is None:
        return 0
    try:
        model = reader.IGESModel() if hasattr(reader, 'IGESModel') else None
        if model is None:
            model = reader.Model()
        n_ents = int(model.NbEntities())
    except Exception:                              # noqa: BLE001
        model = None
        n_ents = 0
    process = None
    try:
        process = reader.WS().TransferReader().TransientProcess()
    except Exception:                              # noqa: BLE001
        process = None

    root_nums: set[int] = set()
    n_loss = 0
    try:
        n_roots = int(reader.NbRootsForTransfer())
    except Exception:                              # noqa: BLE001
        n_roots = 0

    def _model_number(entity) -> int | None:
        if model is None or entity is None:
            return None
        getter = getattr(model, 'Number', None)
        if not callable(getter):
            return None
        try:
            value = int(getter(entity))
        except Exception:                          # noqa: BLE001
            return None
        return value if value > 0 else None

    for index in range(1, n_roots + 1):
        try:
            root = reader.RootForTransfer(index)
        except Exception:                          # noqa: BLE001
            continue
        if _iges_type_number(root) != 128:
            continue
        num = _model_number(root)
        if num is not None:
            root_nums.add(num)
        if _transfer_shape_of(process, root) is None:
            n_loss += 1

    if model is None or n_ents < 1:
        return n_loss
    for index in range(1, n_ents + 1):
        try:
            if hasattr(model, 'Entity'):
                entity = model.Entity(index)
            else:
                entity = model.Value(index)
        except Exception:                          # noqa: BLE001
            continue
        if _iges_type_number(entity) != 128:
            continue
        num = _model_number(entity)
        if num is not None and num in root_nums:
            continue
        if not _process_is_bound(process, entity):
            continue
        if _transfer_shape_of(process, entity) is None:
            n_loss += 1
    return n_loss


def _cache_key(path: Path):
    """Identity of one on-disk IGES file, including the byte digest.

    Path, mtime, and size keep the existing invalidation. The digest
    is the extra guard: a same-length replacement that preserves
    ``st_mtime_ns`` must not reuse the previous shape.
    """
    stat = path.stat()
    return (
        str(path.resolve()),
        int(stat.st_mtime_ns),
        int(stat.st_size),
        hash_iges_file(path),
    )


def clear_iges_read_cache() -> None:
    """Drop the process-local IGES read cache (tests)."""
    _READ_CACHE.clear()


def copy_iges_read_result(result: IgesReadResult) -> IgesReadResult:
    """A copy the caller can mutate without touching the cache."""
    return replace(result, warnings=list(result.warnings))


def _cache_get(key) -> Optional[IgesReadResult]:
    cached = _READ_CACHE.get(key)
    if cached is None:
        return None
    _READ_CACHE.move_to_end(key)
    return copy_iges_read_result(cached)


def _cache_put(key, result: IgesReadResult) -> IgesReadResult:
    _READ_CACHE[key] = result
    _READ_CACHE.move_to_end(key)
    while len(_READ_CACHE) > READ_CACHE_LIMIT:
        _READ_CACHE.popitem(last=False)
    return copy_iges_read_result(result)


def sew_tolerance_for_path(path, default: float = 1.0e-4) -> float:
    """G-section min resolution (field 19), floored at ``default``."""
    try:
        text = Path(path).read_text(encoding='ascii', errors='replace')
        raw = parse_iges_global_section(text).get('min_resolution')
        if raw is None:
            return default
        value = float(raw)
        if value > default:
            return min(value, 1.0e-2)
    except Exception:                              # noqa: BLE001
        return default
    return default


def read_iges_compound(path) -> IgesReadResult:
    """Read an IGES file into one OCC shape.

    Prefers the CAF reader so names and colours stay on the
    document. A CAF failure falls back to
    ``IGESControl_Reader`` with :class:`IgesImportWarning`.
    Returns :class:`IgesReadResult` (also unpacks as
    ``shape, n_roots, doc``).

    Solids and surfaces both transfer, including a well-formed
    lone type-128. A type-128 the OCC transfer skipped, failed,
    or produced no shape for raises or warns
    :data:`BSPLINE_LOSS_SENTENCE`. File pointers are not used.
    Solids stay as solids;
    only loose faces and shells are sewn, each root on its own.
    A closed sewn shell becomes a solid after an orientation
    check. An open shell or a lone face is kept and warned.
    More than one solid is kept as a compound and warned, not
    fused. Multi-part IGES takes that compound path —
    IGESCAFControl does not emit XCAF assembly labels.
    A file that cannot be read raises :class:`IgesImportError`.
    Missing pythonocc-core raises :class:`IgesImportUnavailableError`.
    """
    if not occ_available():
        raise IgesImportUnavailableError(NO_OCC_SENTENCE)

    path = Path(path)
    key = _cache_key(path)
    cached = _cache_get(key)
    if cached is not None:
        for message in cached.warnings:
            warnings.warn(message, IgesImportWarning, stacklevel=2)
        return cached

    notes: list[str] = []
    tolerance = sew_tolerance_for_path(path)
    with _cascade_unit_guard():
        # Geometry first. CAF Transfer often returns False on a lone
        # surface, and a second ReadFile after that miss can come
        # back empty. The shape from IGESControl_Reader is kept when
        # CAF does not produce free shapes.
        geom_error = None
        shapes: list = []
        n_roots = 0
        n_skipped = 0
        geom = None
        try:
            shapes, n_roots, n_skipped, geom = _read_iges_geometry(path)
        except IgesImportError as exc:
            geom_error = str(exc)

        doc = None
        reader = None
        caf_error = None
        try:
            doc, reader, caf_error = _read_iges_caf(path)
        except IgesImportError:
            raise
        except Exception as exc:                   # noqa: BLE001
            caf_error = f'{type(exc).__name__}: {exc}'
            doc, reader = None, None

        used_caf = False
        if doc is not None and caf_error is None:
            try:
                caf_shapes = _free_shapes_from_doc(doc)
            except IgesImportError:
                raise
            caf_roots = _n_roots_of(reader)
            roots = caf_roots if caf_roots is not None else n_roots
            if roots and 0 < len(caf_shapes) < roots:
                _warn(
                    CAF_LOSS_SENTENCE.format(
                        n_free=len(caf_shapes), n_roots=roots, path=path),
                    notes,
                )
            elif caf_shapes:
                shapes = caf_shapes
                used_caf = True
                n_roots = roots or len(caf_shapes)
                n_skipped = 0
            else:
                caf_error = caf_error or 'no free shapes'

        if not used_caf and (caf_error or doc is None):
            _warn(
                CAF_FALLBACK_SENTENCE.format(
                    path=path, reason=caf_error or 'no document'),
                notes,
            )

        n_bspline_loss = _count_failed_bspline_transfers(geom)
        if not shapes:
            if n_bspline_loss:
                raise IgesImportError(
                    BSPLINE_LOSS_SENTENCE.format(n=n_bspline_loss)
                )
            raise IgesImportError(
                geom_error
                or f'IGES file {path} has no transferable geometry.'
            )
        if n_bspline_loss:
            _warn(BSPLINE_LOSS_SENTENCE.format(n=n_bspline_loss), notes)
        result = _finish_body(
            shapes,
            n_roots=n_roots or len(shapes),
            n_skipped=n_skipped,
            doc=doc if used_caf else None,
            used_caf=used_caf,
            notes=notes,
            path=path,
            tolerance=tolerance,
        )
        result.content_hash = key[3]
        return _cache_put(key, result)

    raise IgesImportError(
        f'IGES file {path} could not be read.'
    )


def check_iges_content_hash(node, path) -> str:
    """Re-hash the IGES file; warn and return the current digest.

    Same build-and-warn rule as STEP: a vendor update must not
    refuse the part. Face names may move.
    """
    current = hash_iges_file(path)
    stored = (getattr(node, 'params', None) or {}).get('content_hash')
    if stored and stored != current:
        message = (
            f"Imported IGES {path} changed: {stored} → {current}. "
            f"Building with the new file; face names may move."
        )
        warnings.warn(message, IgesContentChangedWarning, stacklevel=2)
        params = getattr(node, 'params', None)
        if params is not None:
            params['content_hash'] = current
        return current
    return current


def read_iges_for_node(part, node) -> IgesReadResult:
    """Resolve, policy-check, re-hash, and read the node's IGES file."""
    params = getattr(node, 'params', None) or {}
    raw_path = params.get('path')
    if not raw_path:
        raise IgesImportError(
            f"import_iges feature {getattr(node, 'name', '?')!r} "
            f"has no path"
        )
    resolved = resolve_iges_path(raw_path, part)
    from kenforma.runner import Classification
    classification = getattr(part, 'classification', None)
    if classification is None:
        classification = Classification.UNCONTROLLED
    assert_iges_location_allowed(resolved, classification)
    digest = check_iges_content_hash(node, resolved)
    result = read_iges_compound(resolved)
    result.content_hash = digest
    if params is not None:
        params['body_kind'] = result.body_kind
        params['n_solids'] = result.n_solids
        params['n_shells'] = result.n_shells
        params['n_faces'] = result.n_faces
        params['n_roots'] = result.n_roots
        params['n_skipped'] = result.n_skipped
        if result.warnings:
            params['_iges_import_warnings'] = list(result.warnings)
    return result


def _sanitize_alias(name: str) -> Optional[str]:
    """A valid user alias, or ``None`` when the XCAF name is empty."""
    from kenforma.geometry.face import is_valid_alias

    text = str(name or '').strip()
    if not text:
        return None
    cleaned = _ALIAS_SAFE.sub('_', text).strip('_')
    if not cleaned:
        return None
    if cleaned[0].isdigit():
        cleaned = f'n_{cleaned}'
    if not is_valid_alias(cleaned):
        return None
    return cleaned


def _tdf_name(label) -> Optional[str]:
    try:
        from OCC.Core.TDataStd import TDataStd_Name
        from OCC.Core.TCollection import TCollection_ExtendedString
    except Exception:                              # noqa: BLE001
        return None
    name = TDataStd_Name()
    if not label.FindAttribute(TDataStd_Name.GetID(), name):
        return None
    getter = getattr(name, 'Get', None)
    if not callable(getter):
        return None
    value = getter()
    if isinstance(value, TCollection_ExtendedString):
        to_ascii = getattr(value, 'ToAscii', None) or getattr(
            value, 'ToExtString', None)
        if callable(to_ascii):
            value = to_ascii()
    text = str(value or '').strip()
    return text or None


def _label_for_shape(shape_tool, shape):
    """Subshape or searched label for ``shape``, or ``None``."""
    from OCC.Core.TDF import TDF_Label

    finder = getattr(shape_tool, 'FindSubShape', None)
    if callable(finder):
        try:
            label = TDF_Label()
            if finder(shape, label):
                return label
        except Exception:                          # noqa: BLE001
            pass
    search = getattr(shape_tool, 'Search', None)
    if callable(search):
        try:
            label = TDF_Label()
            if search(shape, label, False, False, False):
                return label
        except Exception:                          # noqa: BLE001
            pass
    return None


def _xcaf_name_of_face(doc, occ_face) -> Optional[str]:
    """TDF name on this face's label, when XCAF gives one."""
    if doc is None:
        return None
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    except Exception:                              # noqa: BLE001
        return None
    label = _label_for_shape(shape_tool, occ_face)
    if label is None:
        return None
    return _tdf_name(label)


def _xcaf_color_of_face(doc, occ_face):
    """``(r, g, b)`` from ColorTool for ``occ_face``, or ``None``."""
    if doc is None:
        return None
    try:
        from OCC.Core.Quantity import Quantity_Color, Quantity_TOC_sRGB
        from OCC.Core.XCAFDoc import (
            XCAFDoc_ColorSurf,
            XCAFDoc_DocumentTool,
        )
    except Exception:                              # noqa: BLE001
        return None
    try:
        color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
    except Exception:                              # noqa: BLE001
        return None
    getter = getattr(color_tool, 'GetColor', None)
    if not callable(getter):
        return None
    color = Quantity_Color()
    ok = False
    kinds = [XCAFDoc_ColorSurf]
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_ColorGen
        kinds.append(XCAFDoc_ColorGen)
    except Exception:                              # noqa: BLE001
        pass
    label = None
    try:
        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
        label = _label_for_shape(shape_tool, occ_face)
    except Exception:                              # noqa: BLE001
        label = None
    targets = [item for item in (label, occ_face) if item is not None]
    for target in targets:
        for kind in kinds:
            try:
                ok = getter(target, kind, color)
            except TypeError:
                try:
                    ok = getter(target, color)
                except Exception:                  # noqa: BLE001
                    ok = False
            except Exception:                      # noqa: BLE001
                ok = False
            if ok:
                break
        if ok:
            break
    if not ok:
        return None
    try:
        values = color.Values(Quantity_TOC_sRGB)
        return (float(values[0]), float(values[1]), float(values[2]))
    except Exception:                              # noqa: BLE001
        try:
            return (
                float(color.Red()),
                float(color.Green()),
                float(color.Blue()),
            )
        except Exception:                          # noqa: BLE001
            return None


def propagate_iges_faces(reg: 'FaceRegistry', node: 'FeatureNode',
                         part: 'Part') -> None:
    """Register faces for an ``import_iges`` node.

    Identifiers use the S1 surface-kind sort (stable across OCC
    explorer order). XCAF names become aliases when they are valid.
    XCAF colours are attached when ColorTool gives them.
    """
    from kenforma.geometry.face import FaceStatus, NamedFace
    from kenforma.geometry.step_import import named_import_face_pairs
    from kenforma.part.feature_names import face_stem

    if not occ_available():
        return

    result = read_iges_for_node(part, node)
    stem = face_stem(node)
    for identifier, occ_face in named_import_face_pairs(
            result.shape, stem, node=node):
        alias = _sanitize_alias(_xcaf_name_of_face(result.doc, occ_face) or '')
        if alias == identifier or (alias and identifier.endswith('.' + alias)):
            alias = None
        face = NamedFace(
            identifier=identifier,
            status=FaceStatus.ACTIVE,
            created_by=node.name,
            alias=alias,
        )
        rgb = _xcaf_color_of_face(result.doc, occ_face)
        if rgb is not None:
            try:
                face.color = rgb
            except Exception:                      # noqa: BLE001
                pass
        reg.add(face)
        if rgb is not None:
            named = None
            try:
                named = part.named_face(identifier)
            except Exception:                      # noqa: BLE001
                named = None
            if named is not None and hasattr(named, 'set_color'):
                try:
                    named.set_color(rgb)
                except Exception:                  # noqa: BLE001
                    pass


def imported_iges_feature_nodes(part) -> list:
    """Active ``import_iges`` nodes on ``part``."""
    from kenforma.part.active import active_feature_nodes

    return [
        node for node in active_feature_nodes(part)
        if getattr(node, 'kind', None) == IMPORT_IGES_KIND
    ]


def node_is_import_iges(part, name: str) -> bool:
    """True when ``name`` is an ``import_iges`` feature on ``part``."""
    index = getattr(part, '_feature_index', None) or {}
    node = index.get(name)
    return node is not None and getattr(node, 'kind', None) == IMPORT_IGES_KIND


def imported_iges_node_bbox_si(part, node):
    """AABB of one ``import_iges`` node, SI metres, or ``None``."""
    from kenforma.geometry.step_import import shape_bbox_si

    if not occ_available():
        return None
    try:
        result = read_iges_for_node(part, node)
    except IgesImportError:
        return None
    return shape_bbox_si(result.shape)


def _iges_source_text(source) -> str:
    """IGES file bytes as text. A multiline string is used as-is."""
    if isinstance(source, str) and ('\n' in source or (
            len(source) >= 73 and source[72:73] in 'SGDP')):
        return source
    try:
        path = Path(source)
    except TypeError:
        return str(source)
    if path.is_file():
        return path.read_text(encoding='ascii', errors='replace')
    return str(source)


def _directory_entities(text: str) -> dict[int, int]:
    """Odd D-section sequence number → entity type."""
    mapping: dict[int, int] = {}
    for line in text.splitlines():
        if len(line) < 73 or line[72] != 'D':
            continue
        try:
            seq = int(line[73:80])
            entity_type = int(line[0:8])
        except ValueError:
            continue
        if seq % 2 == 1:
            mapping[seq] = entity_type
    return mapping


def count_iges_directory_type(source, type_code: int) -> int:
    """Independent D-section entities of ``type_code``.

    Each directory entry is two 80-column lines; the first line of
    the pair has an odd sequence number.
    """
    code = int(type_code)
    return sum(
        1 for typ in _directory_entities(_iges_source_text(source)).values()
        if typ == code
    )


def parse_iges_global_section(text: str) -> dict:
    """Unit flag (field 14) and unit name (field 15) from G-section text."""
    blob = ''.join(
        line[:72] for line in text.splitlines()
        if len(line) >= 73 and line[72] == 'G'
    )
    fields = _parse_hollerith_fields(blob)
    flag = None
    name = None
    if len(fields) > 13:
        raw = fields[13]
        try:
            flag = int(float(raw))
        except (TypeError, ValueError):
            flag = None
    if len(fields) > 14:
        name = fields[14]
    recovered_flag, recovered_name = _unit_from_fields(fields)
    if flag not in (1, 2) and recovered_flag in (1, 2):
        flag = recovered_flag
    if not _looks_like_iges_unit(name) and recovered_name:
        name = recovered_name
    resolution = None
    if len(fields) > 18:
        try:
            resolution = float(fields[18])
        except (TypeError, ValueError):
            resolution = None
    return {
        'unit_flag': flag,
        'unit_name': name,
        'min_resolution': resolution,
        'fields': fields,
    }


def _looks_like_iges_unit(name) -> bool:
    token = str(name or '').strip().upper()
    return token in {'MM', 'IN', 'INCH', 'INCHES', 'MILLIMETRE', 'MILLIMETER'}


def _unit_from_fields(fields) -> tuple:
    """Find MM / INCH anywhere in the G-section field list."""
    tokens = [str(item or '').strip() for item in fields]
    for i, raw in enumerate(tokens):
        token = raw.upper()
        if token in {'MM', 'MILLIMETRE', 'MILLIMETER'} or token.startswith('MM'):
            flag = 2
            if i > 0 and tokens[i - 1] in {'1', '2'}:
                flag = int(tokens[i - 1])
            return flag, 'MM'
        if token in {'IN', 'INCH', 'INCHES'}:
            flag = 1
            if i > 0 and tokens[i - 1] in {'1', '2'}:
                flag = int(tokens[i - 1])
            return flag, token
    return None, None


def _parse_hollerith_fields(blob: str) -> list[str]:
    fields: list[str] = []
    i = 0
    n = len(blob)
    while i < n:
        if blob[i] in ' \t\r\n':
            i += 1
            continue
        if blob[i] == ';':
            break
        if blob[i] == ',':
            i += 1
            continue
        digits = i
        while digits < n and blob[digits].isdigit():
            digits += 1
        if digits > i and digits < n and blob[digits] in 'Hh':
            count = int(blob[i:digits])
            start = digits + 1
            fields.append(blob[start:start + count])
            i = start + count
            if i < n and blob[i] == ',':
                i += 1
            continue
        end = i
        while end < n and blob[end] not in ',;':
            end += 1
        fields.append(blob[i:end].strip())
        i = end + 1 if end < n and blob[end] == ',' else end
    return fields


def set_xcaf_length_unit_mm(doc) -> None:
    """Stamp the XCAF document length unit as millimetres (0.001 m)."""
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
    except Exception:                              # noqa: BLE001
        return
    setter = getattr(XCAFDoc_DocumentTool, 'SetLengthUnit', None)
    if not callable(setter):
        return
    try:
        setter(doc.Main(), 0.001)
        return
    except TypeError:
        pass
    try:
        setter(doc, 0.001)
    except Exception:                              # noqa: BLE001
        return


# Re-export the hash helpers so callers do not reach into step_import
# for an IGES file.
hash_iges_bytes = hash_step_bytes
hash_iges_file = hash_step_file
