"""
kenforma.geometry.step_color_consume
====================================
Named-face XCAF colour consume on imported S1 faces.

``NamedFace.set_color`` already writes ``COLOUR_RGB`` onto the
CAF subshape labels (#574). S1 import dropped that paint —
``Housing.plane_N.color`` stayed ``None`` even when the STEP
file carried the triple. This slice reads ColorTool /
``XCAFDoc_Color`` back onto the imported S1 names, never the
native ``Box.top``. A fillet or cut of a named imported face
keeps those names by surface identity, so the colour survives
the native-op path without a second table.

A missing wrap, a raised ``ClassNotWrappedError``, or an
uncoloured file returns 0. A geometry-only STEP (no
``COLOUR_RGB`` or ``DRAUGHTING_PRE_DEFINED_COLOUR``, empty
ColorTool table, unbound labels) must not walk
``FindSubShape`` / ``XCAFDoc_Color.Get`` — that is a native
OCC segfault on the twelve-plane two-box import. Black / red
/ the other STEP draughting names are written as
``DRAUGHTING_PRE_DEFINED_COLOUR``, not ``COLOUR_RGB``; the
byte gate accepts both so a painted file is not dropped.

When ColorTool already holds colours, consume tries
``GetColors`` → ``GetShapes`` (the ColorTool table, same
``TDF_LabelSequence`` #755 already survived). That wrap is a
guard: pythonocc 8.0.1 does not wrap
``XCAFDoc_ColorTool.GetShapes`` (OCCT C++ has none either),
so the branch never fires on the supported version. Then
consume walks ShapeTool face labels (``GetColor`` on the
label) and free-shape / assembly-prototype faces. CAF read
of a free compound often stores it as an assembly, so
explorer faces are located instances that do not ``Search``
to their prototype labels. ``GetColor(TopoDS_Shape)`` is
``ShapeTool.Search`` plus ``GetColor(label)`` and can land
on a parent compound / component — consume does not use that
inherited RGB. Own-label ``Search`` is
``findInstance=False``, ``findComponent=False``. It does
**not** call ``ColorTool.IsSet``, ``TDF_ChildIterator``,
``FindSubShape``, or ``XCAFDoc_Color.Get`` — those abort this
pythonocc on a painted CAF document. Product/shape style is
told from face-level paint **per solid** by comparing
``GetColor`` on that SOLID's own label against that solid's
faces (1e-4 RGB tolerance; alpha is dropped). When the solid
has its own colour equal to its faces', consume skips that
solid (NIST AP242). A free compound coloured X is not that
rule and does not flip the NIST skip. A user who painted
every face the same, or a single-face solid (a sphere), is
kept — those faces are styled and the solid is not. Known
loss: a 'solid X + all faces X' paint is treated as product
style and the face colours are dropped. Known loss: the
inherited-colour heuristic (``_looks_like_inherited_compound_colour``)
drops a face RGB that Search-inherits from a free compound
when a child solid carries that same RGB and its faces do
not — a real solid-only paint on that compound can vanish
with the inherit. Alpha is ignored.
RGB match uses 1e-4. A 0/0/0 triple is a real black.
``Quantity_Color`` stores linear RGB; consume converts with
``Quantity_TOC_sRGB``.

Assembly component and prototype colours are consumed.
``GetComponents`` / ``IsReference`` / ``GetReferredShape``
walk each instance; the component ``Location`` is composed
down the chain (single-level assemblies are the pinned
contract). Each prototype face is painted onto
``face.Moved(compLoc)`` — compose the instance Location
with the face's own Location; do not ``Located``-replace
it — so ``IsSame`` matches the reader's world face.
Search uses the prototype face as ``iter_faces`` returned
it. ``GetColor(label)`` TypeErrors on pythonocc 8.0.1; the
working hop is ``GetColor(shape)``. Precedence: a face
(subshape) colour on the prototype beats a solid or
instance colour for that face; a component instance colour overrides
the prototype's product / solid colour and paints every face of
that instance. An instance colour equal to the prototype
product colour is kept when ``GetColor(label)`` reads it
as authored; on pythonocc 8.0.1 that wrap TypeErrors, so
the ``GetColor(shape)`` hop still drops a product-equal
RGB (NIST). First-wins
``_attach_color`` is unchanged. ``_free_is_caf_assembly``
is decided from that free shape's own root label, not
"any root is an assembly". A nested TopoDS compound
(compound of a compound) uses the same per-root keep:
a child solid styled X with faces X is not dropped as
product style. pythonocc 8.0.1 STEPCAF write/read of a
single-solid free compound (and a compound-of-that-solid)
flattens to the solid; the NIST free-solid skip would then
drop the #3200 paint. A free shape that is not itself a
CAF assembly, in a document that also has an assembly
root, keeps that product-style face paint. Known losses on the assembly
walk: a prototype with only a solid colour (no instance
or face colour) leaves its located instances unpainted;
a face colour equal to the product colour falls through
when there is no instance colour; an identity component
can lose its instance colour when only the shape hop is
available (GetColor on the identity proto shape). Nested
assemblies (sibling-colour pickup / nested composition)
stay deferred.

Split or coplanar faces are matched by ``IsSame`` then by
a rounded colour identity key (kind, area, centroid), not
by explorer order among same-surface faces — that swap is
#3094 B3. Public ``face_identity_key`` stays exact floats
for S1 naming; the colour path rounds locally. Identity
keys and centroids are precomputed once per S1 face. Surface
identity is used only when it names exactly one unused S1
candidate, or as a closest-centroid tie-break among remnants.

``_already_yielded`` / ``_dedup_face_labels`` are linear:
``TopTools_IndexedMapOfShape`` when wrapped, otherwise
``HashCode`` buckets before ``IsSame``.

A mixed free-shape compound (a solid plus a loose shell or
face) also walks shells and faces that are not under a solid.

``_attach_color`` is first-wins: an already-painted identifier
keeps its RGB and a later attach returns False. Rebuild runs
consume on a fresh Part (or a new import), so first-wins
starts over; it is not a sticky override across rebuilds.
A free compound coloured X, with uncoloured solids and faces
painted X, keeps those faces — product style is the SOLID's
own label, not an inherited compound Search.

Decision 9, DualBrep, and CADFS are untouched. Residual
plane-phantoms stay 0.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from kenforma.geometry.face import coerce_face_rgb
from kenforma.geometry.step_import import (
    StepImportError,
    named_import_face_pairs,
    occ_available,
    read_step_for_node,
)
from kenforma.geometry.step_pmi_consume import (
    _named,
    _pmi_unwrapped_errors,
    _read_caf_document,
)

#: Upper bound handed to OCC ``HashCode`` (pythonocc 7). pythonocc 8
#: dropped the method; the bucket then uses ``hash(shape)``, the
#: same TShape+Location key ``export.step`` already uses.
_SHAPE_HASH_BOUND = 2147483647

#: Colour-path identity key quantum (1e-6 mm). Public
#: ``face_identity_key`` stays exact floats for S1 naming —
#: rounding there would flip near-equal faces across a
#: quantum boundary. The colour path rounds locally.
_COLOR_KEY_DECIMALS = 6

#: Father-chain cap for ``_label_entry``. TDF labels are a
#: tree; ``id()`` of a pythonocc wrapper is unique per
#: object and cannot detect a Father cycle.
_LABEL_ENTRY_MAX_DEPTH = 256


def color_consume_available() -> bool:
    """True when a CAF reader can transfer ColorTool labels.

    Missing wraps return False. ``ClassNotWrappedError`` /
    ``ImportError`` do not leak.
    """
    if not occ_available():
        return False
    try:
        from OCC.Core.STEPCAFControl import STEPCAFControl_Reader
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
        if not callable(STEPCAFControl_Reader):
            return False
        return callable(getattr(XCAFDoc_DocumentTool, 'ColorTool', None))
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def caf_color_table_has_entries(path) -> bool:
    """True when CAF already holds a per-face colour after transfer.

    The stronger export→import pin: when this is True, consume
    must paint at least one S1 name. Geometry-only STEP (no
    ``COLOUR_RGB`` / ``DRAUGHTING_PRE_DEFINED_COLOUR``) returns
    False without opening ColorTool. An empty table, a
    product-only style, or a missing wrap returns False —
    those are not face colours to consume.
    """
    if path is None:
        return False
    if not color_consume_available():
        return False
    if not _step_has_colour_rgb(path):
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
        from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool
        color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False
    if not _color_tool_has_any(color_tool):
        return False
    try:
        for _face, rgb in _colored_faces(color_tool, shape_tool, doc):
            if rgb is not None:
                return True
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False
    return False


def consume_imported_colors(part, node) -> int:
    """Attach XCAF face colours from ``node``'s STEP onto S1 names.

    Returns how many imported faces were painted. 0 when OCC /
    CAF / ColorTool is missing, the file has no per-face colour,
    or every styled face failed to map. Never raises
    ``ClassNotWrappedError`` / ``ImportError``. Never invents a
    native role name. Never writes the import node's params.
    """
    if part is None or node is None:
        return 0
    if not color_consume_available():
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
    if not monkeypatched and parse_cached_bool(load_step_meta_from_disk(digest), 'has_colors') is False:
        return 0

    # Geometry-only STEP (two-box / default box) has no colour
    # table. Walking unbound CAF labels is a native segfault —
    # skip before the CAF hop, not after a crash. Painted
    # files name COLOUR_RGB or DRAUGHTING_PRE_DEFINED_COLOUR.
    if not _step_has_colour_rgb(resolved):
        if not monkeypatched:
            save_step_meta_to_disk(digest, has_colors=False)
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

    try:
        painted = _consume_colors(part, doc, s1_pairs)
        if painted > 0 and not monkeypatched:
            save_step_meta_to_disk(digest, has_colors=True)
        return painted
    except _pmi_unwrapped_errors():
        return 0
    except Exception:                              # noqa: BLE001
        return 0


_COLOUR_STEP_MARKERS = (
    b'COLOUR_RGB',
    b'DRAUGHTING_PRE_DEFINED_COLOUR',
)


def _step_has_colour_rgb(path) -> bool:
    """True when the STEP bytes name a face-colour entity.

    ``COLOUR_RGB`` is the generic triple. The CAF writer emits
    black (and the other draughting names) as
    ``DRAUGHTING_PRE_DEFINED_COLOUR``, so that token is also
    a painted file. The twelve-plane two-box fixture is a
    ``STEPControl_Writer`` solid with neither — opening
    ColorTool and walking unbound labels on that document is
    the Lead-laptop segfault. Missing / unreadable files
    return False. ``DRAUGHTING_PRE_DEFINED_CURVE_FONT`` is
    not a colour and does not match.
    """
    if path is None:
        return False
    try:
        data = Path(path).read_bytes()
    except Exception:                              # noqa: BLE001
        return False
    return any(marker in data for marker in _COLOUR_STEP_MARKERS)


def _consume_colors(part, doc, s1_pairs) -> int:
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    try:
        color_tool = XCAFDoc_DocumentTool.ColorTool(doc.Main())
        shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    except _pmi_unwrapped_errors():
        return 0
    except Exception:                              # noqa: BLE001
        return 0
    if _is_null_handle(color_tool) or _is_null_handle(shape_tool):
        return 0
    if not _color_tool_has_any(color_tool):
        return 0
    painted = 0
    seen: set[str] = set()
    index = _S1ColorIndex(s1_pairs)
    for face, rgb in _colored_faces(color_tool, shape_tool, doc):
        ident = _match_colored_s1_name(face, s1_pairs, seen, index=index)
        if ident is None:
            continue
        if not _attach_color(part, ident, rgb):
            continue
        seen.add(ident)
        painted += 1
    return painted


def _colored_faces(color_tool, shape_tool, doc):
    """``(occ_face, rgb)`` from ColorTool-painted faces.

    Prefer ``GetColors`` → ``GetShapes`` → ColorTool getters
    (a guard; ``GetShapes`` is unwrapped on 8.0.1). Then walk
    ShapeTool face labels and assembly prototypes; colour is
    the face's own label (Surf, then Gen), not a parent
    compound Search. Product/shape style is decided per solid
    (that SOLID's own-label colour equals that solid's faces,
    1e-4); face-level paint is kept even when every face
    shares one RGB. Known loss: solid X + all faces X is
    treated as product style. A free compound coloured X with
    uncoloured solids does not skip faces painted X. Located
    assembly instances are a second walk: prototype face
    colour, then component instance colour, attached to the
    located face. No ``IsSet``, no ``TDF_ChildIterator``, no
    ``FindSubShape``, no ``XCAFDoc_Color.Get``. ``doc`` is
    accepted so callers stay stable. Dedup is linear
    (IndexedMap or HashCode buckets).
    """
    del doc
    seen = _new_face_seen()
    # Located instances first so world-space S1 faces take the
    # composed colour before an identity prototype can steal them
    # by surface identity. A raise in the assembly walk must
    # not skip the generic walk (free-compound pin).
    try:
        located_pairs = _assembly_located_face_colors(color_tool, shape_tool)
        for shape, rgb in located_pairs:
            if rgb is None:
                continue
            if _already_yielded(seen, shape):
                continue
            _remember_yielded(seen, shape)
            yield shape, rgb
    except AssertionError:
        raise
    except _pmi_unwrapped_errors():
        pass
    except Exception:                              # noqa: BLE001
        pass
    for label, shape in _colored_face_labels(color_tool, shape_tool):
        rgb = _read_face_rgb(color_tool, shape_tool, label, shape)
        if rgb is None:
            continue
        if _already_yielded(seen, shape):
            continue
        _remember_yielded(seen, shape)
        yield shape, rgb


def _new_face_seen():
    """``TopTools_IndexedMapOfShape`` when wrapped, else HashCode buckets."""
    try:
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape
        return TopTools_IndexedMapOfShape()
    except _pmi_unwrapped_errors():
        return {}
    except Exception:                              # noqa: BLE001
        return {}


def _shape_hash_code(shape):
    """TShape+Location bucket key, or ``None`` when the shape cannot hash."""
    if shape is None:
        return None
    hasher = getattr(shape, 'HashCode', None)
    if callable(hasher):
        try:
            return int(hasher(_SHAPE_HASH_BOUND))
        except TypeError:
            try:
                return int(hasher())
            except Exception:                      # noqa: BLE001
                pass
        except Exception:                          # noqa: BLE001
            pass
    try:
        return hash(shape)
    except Exception:                              # noqa: BLE001
        return None


def _faces_same(left, right) -> bool:
    from kenforma.geometry.step_import import same_occ_face

    try:
        return bool(same_occ_face(left, right))
    except Exception:                              # noqa: BLE001
        return left is right


def _already_yielded(seen, face) -> bool:
    """True when ``face`` is already in ``seen``. Linear in expected case.

    ``TopTools_IndexedMapOfShape.Contains`` is ``IsSame``. A dict
    is HashCode buckets, then ``IsSame`` only inside the bucket.
    A list is the last-resort scan (tests / missing wraps).
    """
    if face is None or seen is None:
        return False
    contains = getattr(seen, 'Contains', None)
    if callable(contains):
        try:
            return bool(contains(face))
        except Exception:                          # noqa: BLE001
            pass
    if isinstance(seen, dict):
        key = _shape_hash_code(face)
        for kept in seen.get(key, ()):
            if _faces_same(face, kept):
                return True
        return False
    if isinstance(seen, list):
        for kept in seen:
            if _faces_same(face, kept):
                return True
        return False
    return False


def _remember_yielded(seen, face) -> None:
    """Record ``face`` on ``seen``. No-op when ``face`` is missing."""
    if face is None or seen is None:
        return
    adder = getattr(seen, 'Add', None)
    if callable(adder):
        try:
            adder(face)
            return
        except Exception:                          # noqa: BLE001
            pass
    if isinstance(seen, dict):
        key = _shape_hash_code(face)
        bucket = seen.setdefault(key, [])
        for kept in bucket:
            if _faces_same(face, kept):
                return
        bucket.append(face)
        return
    if isinstance(seen, list):
        seen.append(face)


def _colored_face_labels(color_tool, shape_tool) -> list:
    """FACE labels ColorTool already maps, or free-shape faces.

    ``GetColors`` → ``GetShapes`` when that wrap exists (a
    guard; it does not on 8.0.1). A solid / compound table
    entry is dropped so a product style cannot paint every
    S1 name. Then ShapeTool face labels and assembly
    prototypes are walked; ``GetColor`` is the face's own
    label. Shells and faces that are not under a solid are
    walked too (a mixed free-shape compound). Does not
    call ``IsSet`` / ``FindSubShape`` / ``TDF_ChildIterator``.
    """
    labels = []
    for face_label in _shape_labels_from_color_table(color_tool):
        shape = _shape_of(shape_tool, face_label)
        if not _is_occ_face(shape):
            continue
        labels.append((face_label, shape))
    if labels:
        return _dedup_face_labels(labels)
    return _face_labels_via_getcolor(color_tool, shape_tool)


def _face_labels_via_getcolor(color_tool, shape_tool) -> list:
    """Faces whose own label ``GetColor`` paints, minus product style.

    CAF read of a free compound is often an assembly: explorer
    faces are located instances and ``GetColor(shape)`` Search
    misses the prototype face labels (or lands on the parent
    compound). Consume walks ShapeTool face labels and
    assembly prototypes (``IsAssembly`` → ``GetComponents`` →
    ``GetReferredShape``) and reads ``GetColor`` on the face's
    own label (``Search`` with findComponent=False). A face
    with no own label gets no colour — nothing is inherited
    from a parent compound or solid. Product/shape style is
    decided **per solid** (NIST AP242: that solid's *own*
    label matches its faces). Other solids in the same free
    shape keep their face paint. A mixed compound also walks
    shells and faces that are not under a solid. A user who
    painted every face the same, or a single-face sphere, is
    kept. Known loss: solid X + all faces X is treated as
    product style. A free compound coloured X, solids none,
    faces painted X, keeps the faces — product style is the
    SOLID's own label, not the compound.
    """
    pairs = []
    seen = _new_face_seen()
    free_paints = []

    def _take(label, face, free_shape=None) -> None:
        if face is None or _already_yielded(seen, face):
            return
        if _shape_is_located(face):
            return
        rgb = _read_face_rgb(color_tool, shape_tool, label, face)
        if rgb is None:
            return
        if _looks_like_inherited_compound_colour(
                color_tool, free_shape, rgb):
            return
        _remember_yielded(seen, face)
        pairs.append((label, face))

    for root in _root_shape_labels(shape_tool):
        free = _shape_of(shape_tool, root)
        for label in _all_shape_labels(shape_tool):
            shape = _shape_of(shape_tool, label)
            if _is_occ_face(shape) and not _shape_is_located(shape):
                _take(label, shape, free)
        for proto in _iter_simple_shape_labels(shape_tool, root):
            shape = _shape_of(shape_tool, proto)
            if shape is None or _shape_is_located(shape):
                continue
            if _is_occ_face(shape):
                _take(proto, shape, free)
                continue
            for group in _groups_for_getcolor(shape):
                if _is_occ_face(group):
                    _take(None, group, free)
                    continue
                painted = _painted_faces_of(color_tool, group, shape_tool)
                if not painted:
                    continue
                if _should_skip_as_product_style(
                        color_tool, free, group, painted,
                        shape_tool=shape_tool, paint_cache=free_paints):
                    continue
                for face, _rgb in painted:
                    _take(None, face, free)
    return _dedup_face_labels(
        _drop_product_style_pairs(color_tool, shape_tool, pairs))


def _groups_for_getcolor(shape) -> list:
    """Solids on ``shape``, then shells and faces not under a solid.

    A compound that holds a solid plus a loose shell or face
    used to enumerate only the solids (``_iter_solids`` non-empty
    skipped the fallback to the whole shape). Unbound members
    are walked so their face paint is consumed. A leftover face
    is its own group and is not product-style filtered — the
    same as a free-face root label.
    """
    if shape is None:
        return []
    solids = _iter_solids(shape)
    groups = list(solids)
    occupied = _new_face_seen()
    try:
        from kenforma.geometry.step_import import iter_faces
    except _pmi_unwrapped_errors():
        return groups if groups else [shape]
    except Exception:                              # noqa: BLE001
        return groups if groups else [shape]
    for solid in solids:
        try:
            for face in iter_faces(solid):
                _remember_yielded(occupied, face)
        except _pmi_unwrapped_errors():
            return groups if groups else [shape]
        except Exception:                          # noqa: BLE001
            continue
    for shell in _iter_shells(shape):
        try:
            shell_faces = [face for face in iter_faces(shell)
                           if _is_occ_face(face)]
        except _pmi_unwrapped_errors():
            break
        except Exception:                          # noqa: BLE001
            continue
        if not shell_faces:
            continue
        if all(_already_yielded(occupied, face) for face in shell_faces):
            continue
        groups.append(shell)
        for face in shell_faces:
            _remember_yielded(occupied, face)
    try:
        leftover = [face for face in iter_faces(shape) if _is_occ_face(face)]
    except _pmi_unwrapped_errors():
        leftover = []
    except Exception:                              # noqa: BLE001
        leftover = []
    for face in leftover:
        if _already_yielded(occupied, face):
            continue
        groups.append(face)
        _remember_yielded(occupied, face)
    return groups if groups else [shape]


def _iter_shells(shape) -> list:
    """Unique ``TopoDS_Shell`` objects on ``shape``, explorer order."""
    if shape is None:
        return []
    try:
        from OCC.Core.TopAbs import TopAbs_SHELL
        from OCC.Core.TopExp import TopExp_Explorer
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    try:
        if int(shape.ShapeType()) == int(TopAbs_SHELL):
            return [shape]
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        pass
    shells = []
    try:
        walk = TopExp_Explorer(shape, TopAbs_SHELL)
        while walk.More():
            shells.append(walk.Current())
            walk.Next()
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    return shells


def _painted_faces_of(color_tool, shape, shape_tool=None) -> list:
    """``(face, rgb)`` on ``shape`` whose *own* label has a triple.

    ``GetColor(shape)`` Search can inherit a parent compound
    colour; that is not face paint.
    """
    try:
        from kenforma.geometry.step_import import iter_faces
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    painted = []
    try:
        faces = [face for face in iter_faces(shape) if _is_occ_face(face)]
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    for face in faces:
        if _shape_is_located(face):
            continue
        rgb = _read_face_rgb(color_tool, shape_tool, None, face)
        if rgb is None:
            continue
        painted.append((face, rgb))
    return painted


def _is_occ_solid(shape) -> bool:
    """True when ``shape`` is already a ``TopoDS_Solid``."""
    if shape is None:
        return False
    try:
        from OCC.Core.TopAbs import TopAbs_SOLID
        return int(shape.ShapeType()) == int(TopAbs_SOLID)
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _document_has_caf_assembly(shape_tool) -> bool:
    """True when any free-shape root is a CAF assembly.

    This is the document-level mix check, not
    ``_free_is_caf_assembly`` (that stays per-root). Used so a
    CAF-flattened free compound beside an assembly keeps paint.
    """
    if shape_tool is None:
        return False
    for root in _root_shape_labels(shape_tool):
        if _shape_tool_flag(shape_tool, 'IsAssembly', root):
            return True
    return False


def _should_skip_as_product_style(
        color_tool, free_shape, group, painted, shape_tool=None,
        paint_cache=None) -> bool:
    """True when this group is a SOLID with its own product style.

    A lone free solid whose own ``GetColor`` matches its faces
    is skipped (NIST AP242). A child solid of a compound is
    skipped only when another painted face on the free shape
    has a contrasting RGB — uniform compound inherit is not
    product style, and must not un-skip the NIST free solid.
    A free solid that is a sibling of a CAF assembly is kept
    (8.0.1 flattens a single-solid free compound to that solid).
    """
    if not _is_occ_solid(group):
        return False
    if not _is_product_style(
            color_tool, group, painted, shape_tool=shape_tool):
        return False
    if _free_is_caf_assembly(shape_tool, free_shape):
        return True
    if free_shape is not None and group is not free_shape:
        product = _product_style_rgb(color_tool, group, shape_tool=shape_tool)
        paint_rgbs = None
        if paint_cache is not None:
            paint_rgbs = _cached_free_paint_rgbs(
                paint_cache, color_tool, free_shape)
        return _free_shape_has_contrasting_paint(
            color_tool, free_shape, product, paint_rgbs=paint_rgbs)
    if _document_has_caf_assembly(shape_tool):
        return False
    return True


def _free_is_caf_assembly(shape_tool, free_shape) -> bool:
    """True when this free shape's own root label is a CAF assembly.

    A document can hold an assembly *and* a free compound. The
    test is that root's own label, not "any root is an
    assembly" — that dropped a child solid of the compound as
    product style (#3200).
    """
    if shape_tool is None or free_shape is None:
        return False
    for root in _root_shape_labels(shape_tool):
        shape = _shape_of(shape_tool, root)
        if shape is None:
            continue
        if _faces_same(shape, free_shape):
            return _shape_tool_flag(shape_tool, 'IsAssembly', root)
    own = _search_own_label(shape_tool, free_shape)
    if own is None:
        return False
    found = _shape_of(shape_tool, own)
    if found is None or not _faces_same(found, free_shape):
        return False
    return _shape_tool_flag(shape_tool, 'IsAssembly', own)


def _looks_like_inherited_compound_colour(
        color_tool, free_shape, rgb) -> bool:
    """True when ``rgb`` is only on a solid, not on that solid's faces.

    A loose unpainted face can ``GetColor(shape)``-inherit the
    compound colour that also lands on the unpainted solid.
    Known loss: a real solid-only paint on that free shape is
    dropped with the inherit.
    """
    if rgb is None or free_shape is None:
        return False
    try:
        from kenforma.geometry.step_import import iter_faces
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False
    for solid in _iter_solids(free_shape):
        solid_rgb = _rgb_from_color_tool(color_tool, solid)
        if solid_rgb is None or not _rgb_close(solid_rgb, rgb):
            continue
        try:
            face_rgbs = [
                _rgb_from_color_tool(color_tool, face)
                for face in iter_faces(solid) if _is_occ_face(face)
            ]
        except _pmi_unwrapped_errors():
            return False
        except Exception:                          # noqa: BLE001
            continue
        if face_rgbs and all(item is None for item in face_rgbs):
            return True
    return False


def _free_shape_paint_rgbs(color_tool, free_shape) -> list:
    """Distinct face RGBs on ``free_shape``, one scan."""
    if color_tool is None or free_shape is None:
        return []
    try:
        from kenforma.geometry.step_import import iter_faces
        faces = [face for face in iter_faces(free_shape) if _is_occ_face(face)]
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    painted = []
    for face in faces:
        rgb = _rgb_from_color_tool(color_tool, face)
        if rgb is None:
            continue
        if any(_rgb_close(rgb, kept) for kept in painted):
            continue
        painted.append(rgb)
    return painted


def _free_shape_has_contrasting_paint(
        color_tool, free_shape, product, paint_rgbs=None) -> bool:
    """True when ``free_shape`` has a painted face that is not ``product``.

    ``paint_rgbs`` is the precomputed RGB set from
    ``_free_shape_paint_rgbs`` so a document with many child
    solids does not rescan the free shape per solid.
    """
    if product is None or free_shape is None:
        return False
    if paint_rgbs is None:
        paint_rgbs = _free_shape_paint_rgbs(color_tool, free_shape)
    for rgb in paint_rgbs:
        if not _rgb_close(rgb, product):
            return True
    return False


def _is_product_style(color_tool, shape, painted, shape_tool=None) -> bool:
    """True when this solid's own colour matches all of its painted faces.

    Per-solid: ``shape`` is one SOLID (or a group with no solid
    children). Colour is the SOLID's own label (Search with
    findComponent=False), not a parent compound. Known loss:
    solid X + all faces X is treated as product style (1e-4
    RGB; alpha dropped). A free compound coloured X is not
    this check — product style is the SOLID's own label, not
    the compound.
    """
    if not painted:
        return False
    product = _product_style_rgb(color_tool, shape, shape_tool=shape_tool)
    if product is None:
        return False
    return all(_rgb_close(rgb, product) for _face, rgb in painted)


def _product_style_rgb(color_tool, shape, shape_tool=None) -> Optional[tuple]:
    """RGB on ``shape`` via ``GetColor(shape)`` (8.0.1 working path)."""
    del shape_tool
    return _rgb_from_color_tool(color_tool, shape)


def _iter_solids(shape) -> list:
    """Unique ``TopoDS_Solid`` objects on ``shape``, explorer order."""
    if shape is None:
        return []
    try:
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    try:
        if int(shape.ShapeType()) == int(TopAbs_SOLID):
            return [shape]
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        pass
    solids = []
    try:
        walk = TopExp_Explorer(shape, TopAbs_SOLID)
        while walk.More():
            solids.append(walk.Current())
            walk.Next()
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    return solids


def _rgb_close(left, right, tol=1e-4) -> bool:
    if left is None or right is None:
        return False
    try:
        return all(abs(a - b) <= tol for a, b in zip(left, right))
    except TypeError:
        return False


def _is_occ_face(shape) -> bool:
    """True when ``shape`` is already a ``TopoDS_Face``.

    Must not explode a solid into faces — that is a
    product-only colour and would paint every S1 name.
    """
    if shape is None:
        return False
    try:
        from OCC.Core.TopAbs import TopAbs_FACE
        return int(shape.ShapeType()) == int(TopAbs_FACE)
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _shape_labels_from_color_table(color_tool) -> list:
    """Shape labels ColorTool already maps from a colour definition.

    ``GetColors`` then ``GetShapes``. Both are bound document
    labels — not ``FindSubShape``. Missing wraps return [].
    On pythonocc-core 8.0.1 ``GetShapes`` is unwrapped (OCCT
    C++ has none either), so this guard never yields a label.
    """
    labels = []
    for color_label in _color_definition_labels(color_tool):
        labels.extend(_shape_labels_for_color(color_tool, color_label))
    return labels


def _color_definition_labels(color_tool) -> list:
    if _is_null_handle(color_tool):
        return []
    try:
        from OCC.Core.TDF import TDF_LabelSequence
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    getter = getattr(color_tool, 'GetColors', None)
    if not callable(getter):
        return []
    try:
        seq = TDF_LabelSequence()
        getter(seq)
        return _labels_from_seq(seq)
    except TypeError:
        try:
            return _labels_from_seq(getter())
        except Exception:                          # noqa: BLE001
            return []
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []


def _root_shape_labels(shape_tool) -> list:
    """Free-shape labels, or every ShapeTool shape if needed."""
    for name in ('GetFreeShapes', 'GetShapes'):
        labels = _labels_via_shape_tool(shape_tool, name)
        if labels:
            return labels
    return []


def _labels_via_shape_tool(shape_tool, name) -> list:
    if shape_tool is None or _is_null_handle(shape_tool):
        return []
    getter = getattr(shape_tool, name, None)
    if not callable(getter):
        return []
    try:
        from OCC.Core.TDF import TDF_LabelSequence
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    try:
        seq = TDF_LabelSequence()
        getter(seq)
        return _labels_from_seq(seq)
    except TypeError:
        try:
            return _labels_from_seq(getter())
        except Exception:                          # noqa: BLE001
            return []
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []


def _label_entry(label):
    """Stable label key. ``Tag()`` alone is not unique across depths.

    ``id()`` of a pythonocc wrapper is unique per object, so a
    seen-set of ``id(current)`` cannot detect a Father cycle
    and is not a cache key. When no entry string or tag path
    exists, return ``None`` so callers skip caching (QA2 N3).
    A real ``TDF_Label`` always has ``Tag()``; ``None`` is
    only the duck-typed / missing-wrap fallback, so a None
    key does not drop the Father-chain cycle cap.
    """
    if label is None:
        return None
    for name in ('EntryDumpToString', 'DumpJsonToString'):
        fn = getattr(label, name, None)
        if not callable(fn):
            continue
        try:
            text = fn()
        except Exception:                          # noqa: BLE001
            continue
        if text:
            return text
    tags = []
    current = label
    depth = 0
    while current is not None and depth < _LABEL_ENTRY_MAX_DEPTH:
        tag = getattr(current, 'Tag', None)
        if callable(tag):
            try:
                tags.append(tag())
            except Exception:                      # noqa: BLE001
                break
        else:
            break
        father = getattr(current, 'Father', None)
        if not callable(father):
            break
        try:
            current = father()
        except Exception:                          # noqa: BLE001
            break
        if current is None or _is_null_handle(current):
            break
        depth += 1
    if tags:
        return ('tags', tuple(tags))
    return None


def _shape_tool_flag(shape_tool, name, label) -> bool:
    if shape_tool is None or label is None:
        return False
    fn = getattr(shape_tool, name, None)
    if not callable(fn):
        return False
    try:
        return bool(fn(label))
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _component_labels(shape_tool, label) -> list:
    if shape_tool is None or label is None:
        return []
    getter = getattr(shape_tool, 'GetComponents', None)
    if not callable(getter):
        return []
    try:
        from OCC.Core.TDF import TDF_LabelSequence
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    try:
        seq = TDF_LabelSequence()
        getter(label, seq)
        return _labels_from_seq(seq)
    except TypeError:
        try:
            seq = TDF_LabelSequence()
            getter(label, seq, False)
            return _labels_from_seq(seq)
        except Exception:                          # noqa: BLE001
            return []
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []


def _referred_label(shape_tool, label):
    if shape_tool is None or label is None:
        return None
    getter = getattr(shape_tool, 'GetReferredShape', None)
    if not callable(getter):
        return None
    try:
        from OCC.Core.TDF import TDF_Label
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    try:
        referred = TDF_Label()
        found = getter(label, referred)
        if found is False:
            return None
        if referred is None or _is_null_handle(referred):
            return None
        return referred
    except TypeError:
        try:
            referred = getter(label)
        except Exception:                          # noqa: BLE001
            return None
        if referred is None or _is_null_handle(referred):
            return None
        return referred
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None


def _subshape_labels(shape_tool, label) -> list:
    """``GetSubShapes`` on ``label``. Not ``FindSubShape``."""
    if shape_tool is None or label is None:
        return []
    getter = getattr(shape_tool, 'GetSubShapes', None)
    if not callable(getter):
        return []
    try:
        from OCC.Core.TDF import TDF_LabelSequence
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    try:
        seq = TDF_LabelSequence()
        getter(label, seq)
        return _labels_from_seq(seq)
    except TypeError:
        try:
            return _labels_from_seq(getter(label))
        except Exception:                          # noqa: BLE001
            return []
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []


def _iter_simple_shape_labels(shape_tool, label, _seen=None):
    """Yield prototype shape labels, expanding CAF assemblies.

    Nested TopoDS compounds are walked via ``_groups_for_getcolor``
    / ``_iter_solids`` (child solids of a compound-of-compound
    keep the same product-style rule as a one-level free
    compound). Nested *assemblies* stay deferred.
    """
    if label is None:
        return
    if _seen is None:
        _seen = set()
    key = _label_entry(label)
    if key is not None:
        if key in _seen:
            return
        _seen.add(key)
    if _shape_tool_flag(shape_tool, 'IsAssembly', label):
        for comp in _component_labels(shape_tool, label):
            if _label_shape_is_located(shape_tool, comp):
                continue
            referred = _referred_label(shape_tool, comp)
            if referred is not None:
                yield from _iter_simple_shape_labels(
                    shape_tool, referred, _seen)
        return
    if _shape_tool_flag(shape_tool, 'IsReference', label):
        referred = _referred_label(shape_tool, label)
        if referred is not None:
            yield from _iter_simple_shape_labels(
                shape_tool, referred, _seen)
        return
    yield label


def _all_shape_labels(shape_tool) -> list:
    """ShapeTool labels on free shapes and identity-located components.

    ``GetShapes`` also lists prototypes used only by located
    instances. Those stay out so we do not match prototype
    coordinates to world-space S1 faces. Located-component
    colour is the ``_assembly_located_face_colors`` walk.
    """
    labels = []
    seen = set()

    def _add(label) -> None:
        key = _label_entry(label)
        if key is not None:
            if key in seen:
                return
            seen.add(key)
        labels.append(label)

    for root in _root_shape_labels(shape_tool):
        if _shape_tool_flag(shape_tool, 'IsAssembly', root):
            for proto in _iter_simple_shape_labels(shape_tool, root):
                _add(proto)
                for sub in _subshape_labels(shape_tool, proto):
                    _add(sub)
            continue
        _add(root)
        for sub in _subshape_labels(shape_tool, root):
            _add(sub)
    return labels


def _shape_is_located(shape) -> bool:
    """True when ``shape`` carries a non-identity ``Location``.

    The generic face walk still skips located explorer faces
    (Search misses the prototype). ``_assembly_located_face_colors``
    composes the Location and yields the located face.
    """
    if shape is None:
        return False
    getter = getattr(shape, 'Location', None)
    if not callable(getter):
        return False
    try:
        location = getter()
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False
    return not _location_is_identity(location)


def _label_shape_is_located(shape_tool, label) -> bool:
    """True when ``GetShape(label)`` carries a non-identity Location.

    Used to skip located explorer faces in the generic walk.
    Component placement after a STEP hop is ``_label_location``.
    """
    return _shape_is_located(_shape_of(shape_tool, label))


def _label_location(shape_tool, label):
    """Component ``Location`` from ShapeTool, else the shape's own."""
    if shape_tool is None or label is None:
        return None
    getter = getattr(shape_tool, 'GetLocation', None)
    if callable(getter):
        try:
            loc = getter(label)
            if loc is not None and not _is_null_handle(loc):
                return loc
        except TypeError:
            try:
                from OCC.Core.TopLoc import TopLoc_Location
                loc = TopLoc_Location()
                found = getter(label, loc)
                if found is not False and loc is not None:
                    return loc
            except _pmi_unwrapped_errors():
                pass
            except Exception:                      # noqa: BLE001
                pass
        except _pmi_unwrapped_errors():
            pass
        except Exception:                          # noqa: BLE001
            pass
    return _location_of(_shape_of(shape_tool, label))


def _location_of(shape):
    """``TopLoc_Location`` on ``shape``, or ``None``."""
    if shape is None:
        return None
    getter = getattr(shape, 'Location', None)
    if not callable(getter):
        return None
    try:
        return getter()
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None


def _location_is_identity(location) -> bool:
    """True when ``location`` is missing or ``IsIdentity``.

    A missing or raising ``IsIdentity`` is treated as identity
    (not located), matching the pre-assembly-walk default.
    """
    if location is None:
        return True
    is_identity = getattr(location, 'IsIdentity', None)
    if not callable(is_identity):
        return True
    try:
        return bool(is_identity())
    except Exception:                              # noqa: BLE001
        return True


def _identity_located(shape):
    """``shape`` with an identity ``Location`` (prototype subshape)."""
    if shape is None:
        return None
    located = getattr(shape, 'Located', None)
    if not callable(located):
        return shape
    try:
        from OCC.Core.TopLoc import TopLoc_Location
        return located(TopLoc_Location())
    except _pmi_unwrapped_errors():
        return shape
    except Exception:                              # noqa: BLE001
        return shape


# Compose failed: skip the instance instead of dropping the parent.
_COMPOSE_FAILED = object()


def _compose_locations(parent, child):
    """``parent * child`` (child applied first). Identity / None drop out.

    A wrap or arithmetic failure returns ``_COMPOSE_FAILED`` so
    the caller skips that instance (prototype coordinates must
    not leak as a silent fallback).
    """
    if parent is _COMPOSE_FAILED or child is _COMPOSE_FAILED:
        return _COMPOSE_FAILED
    if parent is None or _location_is_identity(parent):
        return child
    if child is None or _location_is_identity(child):
        return parent
    multiplied = getattr(parent, 'Multiplied', None)
    if callable(multiplied):
        try:
            result = multiplied(child)
        except _pmi_unwrapped_errors():
            return _COMPOSE_FAILED
        except Exception:                          # noqa: BLE001
            return _COMPOSE_FAILED
        if result is None:
            return _COMPOSE_FAILED
        return result
    try:
        result = parent * child
    except Exception:                              # noqa: BLE001
        return _COMPOSE_FAILED
    if result is None:
        return _COMPOSE_FAILED
    return result


def _apply_location(shape, location):
    """``shape.Moved(location)`` so the face's own Location is composed.

    ``Located`` replaces the Location and misplaces internally
    located solids. Identity / missing location leaves ``shape``
    as-is. Failure returns ``None`` so the caller skips the face.
    """
    if shape is None:
        return None
    if location is None or location is _COMPOSE_FAILED:
        return None if location is _COMPOSE_FAILED else shape
    if _location_is_identity(location):
        return shape
    moved = getattr(shape, 'Moved', None)
    if callable(moved):
        try:
            result = moved(location)
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            return None
        if result is None:
            return None
        return result
    return None


def _component_instance_rgb(color_tool, label, shape=None):
    """Colour set on a component / reference label, or ``None``.

    Own-label ``GetColor`` first. pythonocc 8.0.1 TypeErrors
    on ``GetColor(label)``; the working hop is
    ``GetColor(shape)`` on the component shape. Inherited
    product / assembly style is filtered by
    ``_authored_instance_rgb``.
    """
    rgb = _rgb_from_own_label(color_tool, label)
    if rgb is not None:
        return rgb
    if shape is not None:
        return _rgb_from_color_tool(color_tool, shape)
    return None


def _authored_instance_rgb(color_tool, label, shape, product):
    """Instance RGB, keeping an authored colour even if it matches product.

    Label-side ``GetColor`` is authored. On pythonocc 8.0.1
    that wrap TypeErrors; ``GetColor(shape)`` can inherit
    product / assembly style and that hop is dropped when
    it matches ``product`` (NIST).
    """
    rgb = _rgb_from_own_label(color_tool, label)
    if rgb is not None:
        return rgb
    if shape is None:
        return None
    hopped = _rgb_from_color_tool(color_tool, shape)
    if (
        hopped is not None
        and product is not None
        and _rgb_close(hopped, product)
    ):
        return None
    return hopped


def _proto_face_own_rgb(color_tool, shape_tool, face):
    """Colour on the prototype face as ``iter_faces`` returned it.

    Search uses that face as-is (do not strip Location).
    Own-label first, then ``GetColor(face)`` — the 8.0.1 hop
    after ``GetColor(label)`` TypeError. The caller drops a
    triple that matches the proto solid's product style.
    """
    if face is None:
        return None
    own = _search_own_label(shape_tool, face)
    if own is not None:
        rgb = _rgb_from_own_label(color_tool, own)
        if rgb is not None:
            return rgb
    return _rgb_from_color_tool(color_tool, face)


def _iter_assembly_components(shape_tool, label, parent_loc=None, _seen=None):
    """Yield ``(comp_label, referred_label, composed_location)``.

    Nested assemblies compose Location down the chain. Single-level
    assemblies are the pinned contract.
    """
    if label is None or shape_tool is None:
        return
    if _seen is None:
        _seen = set()
    key = _label_entry(label)
    if key is not None and key in _seen:
        return
    path = set(_seen)
    if key is not None:
        path.add(key)
    if _shape_tool_flag(shape_tool, 'IsAssembly', label):
        for comp in _component_labels(shape_tool, label):
            loc = _compose_locations(
                parent_loc, _label_location(shape_tool, comp))
            if loc is _COMPOSE_FAILED:
                continue
            referred = _referred_label(shape_tool, comp)
            if referred is None:
                continue
            if _shape_tool_flag(shape_tool, 'IsAssembly', referred):
                yield from _iter_assembly_components(
                    shape_tool, referred, loc, path)
                continue
            yield (comp, referred, loc)
        return
    if _shape_tool_flag(shape_tool, 'IsReference', label):
        referred = _referred_label(shape_tool, label)
        if referred is None:
            return
        loc = _compose_locations(
            parent_loc, _label_location(shape_tool, label))
        if loc is _COMPOSE_FAILED:
            return
        if _shape_tool_flag(shape_tool, 'IsAssembly', referred):
            yield from _iter_assembly_components(
                shape_tool, referred, loc, path)
            return
        yield (label, referred, loc)


def _assembly_located_face_colors(color_tool, shape_tool):
    """``(located_face, rgb)`` for assembly component instances.

    Precedence: prototype face (subshape) colour beats a solid or
    instance colour for that face; component instance colour
    overrides the prototype's product / solid colour. A
    'solid X + all faces X' proto with no instance colour is
    skipped (NIST). Nested compounds inside a prototype are
    not this walk.

    Placement is ``face.Moved(compLoc)`` on the face exactly as
    ``iter_faces(proto)`` returns it. Search uses that same
    face. ``GetColor(label)`` TypeErrors on 8.0.1; the working
    hop is ``GetColor(shape)``. Proto face RGB and product
    style are cached per referred label.

    Known losses: a prototype with only a solid colour (no
    instance or face colour) leaves its located instances
    unpainted; a face colour equal to the product colour
    falls through when there is no instance colour; an
    identity component can lose its instance colour when
    only the shape hop is available.
    """
    try:
        from kenforma.geometry.step_import import iter_faces
    except _pmi_unwrapped_errors():
        return
    except Exception:                              # noqa: BLE001
        return
    palette = {}
    for root in _root_shape_labels(shape_tool):
        if not _shape_tool_flag(shape_tool, 'IsAssembly', root):
            continue
        try:
            components = list(_iter_assembly_components(shape_tool, root))
        except AssertionError:
            raise
        except _pmi_unwrapped_errors():
            continue
        except Exception:                          # noqa: BLE001
            continue
        for comp, referred, loc in components:
            try:
                yield from _located_colors_for_component(
                    color_tool, shape_tool, comp, referred, loc,
                    palette, iter_faces)
            except AssertionError:
                raise
            except _pmi_unwrapped_errors():
                continue
            except Exception:                      # noqa: BLE001
                continue


def _located_colors_for_component(
        color_tool, shape_tool, comp, referred, loc, palette, iter_faces):
    """Yield ``(face.Moved(loc), rgb)`` for one component instance."""
    key = _label_entry(referred)
    cached_pair = palette.get(key) if key is not None else None
    if cached_pair is None:
        proto = _shape_of(shape_tool, referred)
        if proto is None:
            return
        product = _product_style_rgb(
            color_tool, proto, shape_tool=shape_tool)
        try:
            faces = [face for face in iter_faces(proto) if _is_occ_face(face)]
        except AssertionError:
            raise
        except _pmi_unwrapped_errors():
            return
        except Exception:                          # noqa: BLE001
            return
        cached = []
        for face in faces:
            cached.append(
                (face, _proto_face_own_rgb(color_tool, shape_tool, face)))
        cached_pair = (product, cached)
        if key is not None:
            palette[key] = cached_pair
    product, cached = cached_pair
    instance_rgb = _authored_instance_rgb(
        color_tool, comp, _shape_of(shape_tool, comp), product)
    for face, face_rgb in cached:
        if (
            face_rgb is not None
            and (product is None or not _rgb_close(face_rgb, product))
        ):
            rgb = face_rgb
        elif instance_rgb is not None:
            rgb = instance_rgb
        else:
            continue
        located = _apply_location(face, loc)
        if located is None:
            continue
        yield located, rgb


def _search_own_label(shape_tool, shape):
    """ShapeTool label for ``shape`` itself, or ``None``.

    ``Search(..., findInstance=False, findComponent=False)`` so a
    parent assembly / compound is not treated as the face's label.
    """
    if shape_tool is None or shape is None:
        return None
    search = getattr(shape_tool, 'Search', None)
    if not callable(search):
        return None
    try:
        from OCC.Core.TDF import TDF_Label
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    # 4-arg first: 8.0.1 can abort on findSubshape=True.
    attempts = (
        (shape, None, False, False),
        (shape, None, False, False, True),
    )
    for spec in attempts:
        label = TDF_Label()
        args = tuple(label if item is None else item for item in spec)
        try:
            found = search(*args)
        except TypeError:
            continue
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        if found is False:
            continue
        if label is None or _is_null_handle(label):
            continue
        found_shape = _shape_of(shape_tool, label)
        if found_shape is None:
            continue
        if _faces_same(shape, found_shape):
            return label
        if _is_occ_face(shape) and not _is_occ_face(found_shape):
            continue
        if _is_occ_solid(shape) and not _is_occ_solid(found_shape):
            continue
        return label
    return None


def _rgb_from_own_label(color_tool, label) -> Optional[tuple]:
    """``GetColor`` on ``label`` only. Not ``GetInstanceColor``."""
    if color_tool is None or label is None:
        return None
    try:
        reader = getattr(color_tool, 'GetColor', None)
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    if not callable(reader):
        return None
    for color_type in _color_types() + (None,):
        rgb = _call_color_getter(reader, label, color_type)
        if rgb is not None:
            return rgb
    return None


def _solid_face_index(solid):
    """IndexedMap of faces on ``solid`` plus colour-path identity keys.

    One GProps pass per solid face. Membership is ``Contains``
    (IsSame) then the rounded key set — not a scan of every
    solid face per pair (NIST-shaped files).
    """
    seen = _new_face_seen()
    keys = set()
    if solid is None:
        return seen, keys
    try:
        from kenforma.geometry.step_import import iter_faces
        faces = [item for item in iter_faces(solid) if _is_occ_face(item)]
    except _pmi_unwrapped_errors():
        return seen, keys
    except Exception:                              # noqa: BLE001
        return seen, keys
    for item in faces:
        _remember_yielded(seen, item)
        key = _color_identity_key(item)
        if key is not None:
            keys.add(key)
    return seen, keys


def _face_in_shape(face, owner, index=None, pair_key=None) -> bool:
    if face is None or owner is None:
        return False
    if _faces_same(face, owner):
        return True
    if index is None:
        index = _solid_face_index(owner)
    seen, keys = index
    if _already_yielded(seen, face):
        return True
    key = pair_key if pair_key is not None else _color_identity_key(face)
    return key is not None and key in keys


def _drop_product_style_pairs(color_tool, shape_tool, pairs) -> list:
    """Drop faces of a product-styled SOLID (GetColor on the solid).

    Same keep as ``_should_skip_as_product_style``: a flattened
    free solid beside an assembly is not NIST-dropped.
    """
    if not pairs:
        return pairs
    solids = []
    seen = _new_face_seen()
    for root in _root_shape_labels(shape_tool):
        free = _shape_of(shape_tool, root)
        for solid in _iter_solids(free):
            if _already_yielded(seen, solid):
                continue
            rgb = _rgb_from_color_tool(color_tool, solid)
            if rgb is None:
                continue
            _remember_yielded(seen, solid)
            solids.append((solid, rgb, free))
    if not solids:
        return pairs
    skip = _new_face_seen()
    free_paints = []
    pair_keys = [_color_identity_key(face) for _label, face in pairs]
    for solid, product, free in solids:
        index = _solid_face_index(solid)
        owned = []
        for (label, face), pair_key in zip(pairs, pair_keys):
            if not _face_in_shape(
                    face, solid, index=index, pair_key=pair_key):
                continue
            rgb = _read_face_rgb(color_tool, shape_tool, label, face)
            owned.append((face, rgb))
        if not owned:
            continue
        if not all(
                rgb is not None and _rgb_close(rgb, product)
                for _face, rgb in owned):
            continue
        if free is not None and solid is not free:
            if not _free_is_caf_assembly(shape_tool, free):
                paint_rgbs = _cached_free_paint_rgbs(
                    free_paints, color_tool, free)
                if not _free_shape_has_contrasting_paint(
                        color_tool, free, product, paint_rgbs=paint_rgbs):
                    continue
        elif _document_has_caf_assembly(shape_tool):
            continue
        for face, _rgb in owned:
            _remember_yielded(skip, face)
    kept = []
    for label, face in pairs:
        if _already_yielded(skip, face):
            continue
        kept.append((label, face))
    return kept


def _cached_free_paint_rgbs(cache, color_tool, free):
    """``_free_shape_paint_rgbs`` once per free shape."""
    for kept, rgbs in cache:
        if _faces_same(kept, free):
            return rgbs
    rgbs = _free_shape_paint_rgbs(color_tool, free)
    cache.append((free, rgbs))
    return rgbs


def _shape_labels_for_color(color_tool, color_label) -> list:
    """ColorTool ``GetShapes`` when wrapped. Unwrapped on 8.0.1."""
    if color_label is None or _is_null_handle(color_tool):
        return []
    getter = getattr(color_tool, 'GetShapes', None)
    if not callable(getter):
        return []
    try:
        from OCC.Core.TDF import TDF_LabelSequence
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []
    try:
        seq = TDF_LabelSequence()
        getter(color_label, seq)
        return _labels_from_seq(seq)
    except TypeError:
        try:
            return _labels_from_seq(getter(color_label))
        except Exception:                          # noqa: BLE001
            return []
    except _pmi_unwrapped_errors():
        return []
    except Exception:                              # noqa: BLE001
        return []


def _is_null_handle(handle) -> bool:
    if handle is None:
        return True
    is_null = getattr(handle, 'IsNull', None)
    if not callable(is_null):
        return False
    try:
        return bool(is_null())
    except Exception:                              # noqa: BLE001
        return True


def _color_tool_has_any(color_tool) -> bool:
    """True when ColorTool already holds at least one colour.

    An empty table means there is nothing to consume. Do not
    walk faces looking for one — that is the unbound-label
    crash. Missing ``GetColors`` is treated as empty.
    """
    if _is_null_handle(color_tool):
        return False
    try:
        from OCC.Core.TDF import TDF_LabelSequence
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False
    getter = getattr(color_tool, 'GetColors', None)
    if not callable(getter):
        return False
    try:
        seq = TDF_LabelSequence()
        getter(seq)
        return int(seq.Length()) > 0
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _labels_from_seq(seq) -> list:
    if seq is None:
        return []
    length = getattr(seq, 'Length', None)
    if not callable(length):
        return []
    try:
        count = int(length())
    except Exception:                              # noqa: BLE001
        return []
    labels = []
    for index in range(1, count + 1):
        try:
            label = seq.Value(index)
        except Exception:                          # noqa: BLE001
            continue
        if label is None:
            continue
        is_null = getattr(label, 'IsNull', None)
        if callable(is_null) and is_null():
            continue
        labels.append(label)
    return labels


def _shape_of(shape_tool, label):
    if label is None or shape_tool is None:
        return None
    getter = getattr(shape_tool, 'GetShape', None)
    if not callable(getter):
        return None
    try:
        shape = getter(label)
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    if shape is None:
        return None
    is_null = getattr(shape, 'IsNull', None)
    if callable(is_null) and is_null():
        return None
    return shape


def _dedup_face_labels(pairs, seen=None) -> list:
    """Keep the first ``(label, face)`` for each OCC face.

    Linear: IndexedMap or HashCode buckets, not a scan of
    every kept face. ``seen`` is the same structure
    ``_already_yielded`` accepts (map, dict, or list).
    """
    if seen is None:
        seen = _new_face_seen()
    unique = []
    for label, face in pairs:
        if _already_yielded(seen, face):
            continue
        _remember_yielded(seen, face)
        unique.append((label, face))
    return unique


def _same_face_identity(left, right) -> bool:
    """True when kind + area + centroid name one face, not one surface.

    Uses the rounded colour-path key, not public ``face_identity_key``
    (exact floats for S1 naming).
    """
    left_key = _color_identity_key(left)
    right_key = _color_identity_key(right)
    if left_key is not None and right_key is not None:
        return left_key == right_key
    try:
        from kenforma.geometry.step_import import face_identity_key
        return face_identity_key(left) == face_identity_key(right)
    except AssertionError:
        raise
    except Exception:                              # noqa: BLE001
        return False


def _centroid_xyz(face):
    """``(cx, cy, cz)`` of ``face``, or ``None``."""
    try:
        from kenforma.geometry.step_import import face_sort_key
        _area, cx, cy, cz = face_sort_key(face)
        return (cx, cy, cz)
    except Exception:                              # noqa: BLE001
        return None


def _closest_ident_by_centroid(face, candidates, centroids=None):
    """S1 identifier whose face centroid is nearest ``face``, or ``None``.

    ``centroids`` maps identifier → ``(cx, cy, cz)`` from
    ``_S1ColorIndex`` so candidate GProps are not recomputed.
    Stored values are the rounded colour-path quantum
    (``key[2:]``, 1e-6). The target is the exact
    ``_centroid_xyz`` of ``face``. A nearest-candidate pick
    can differ from an all-exact compare only when two
    distances sit inside that quantum — harmless for colour
    attach.
    """
    target = _centroid_xyz(face)
    if target is None:
        return None
    best = None
    best_d2 = None
    for ident, other in candidates:
        xyz = None if centroids is None else centroids.get(ident)
        if xyz is None:
            xyz = _centroid_xyz(other)
        if xyz is None:
            continue
        d2 = ((xyz[0] - target[0]) ** 2
              + (xyz[1] - target[1]) ** 2
              + (xyz[2] - target[2]) ** 2)
        if best_d2 is None or d2 < best_d2:
            best = ident
            best_d2 = d2
    return best


class _S1ColorIndex:
    """S1 identity keys and centroids, one GProps per face."""

    __slots__ = ('records', 'by_key', 'centroids')

    def __init__(self, s1_pairs):
        self.records = []
        self.by_key = {}
        self.centroids = {}
        for ident, s1 in s1_pairs or ():
            key = _color_identity_key(s1)
            centroid = None if key is None else key[2:]
            rec = (ident, s1, key, centroid)
            self.records.append(rec)
            if centroid is not None:
                self.centroids[ident] = centroid
            if key is not None:
                self.by_key.setdefault(key, []).append(rec)


def _color_identity_key(face):
    """Rounded ``(kind, area, cx, cy, cz)`` for colour match, or ``None``.

    Public ``face_identity_key`` stays exact floats for S1 naming.
    """
    if face is None:
        return None
    try:
        from kenforma.geometry.step_import import face_sort_key, surface_kind_name
        kind = surface_kind_name(face)
        area, cx, cy, cz = face_sort_key(face)
        quant = _COLOR_KEY_DECIMALS
        return (
            kind,
            round(float(area), quant),
            round(float(cx), quant),
            round(float(cy), quant),
            round(float(cz), quant),
        )
    except AssertionError:
        raise
    except Exception:                              # noqa: BLE001
        return None


def _pick_s1_ident(face, group, centroids=None) -> Optional[str]:
    if not group:
        return None
    if len(group) == 1:
        return group[0][0]
    closest = _closest_ident_by_centroid(face, group, centroids)
    if closest is not None:
        return closest
    return group[0][0]


def _match_colored_s1_name(face, s1_pairs, seen, index=None) -> Optional[str]:
    """The imported identifier for a ColorTool face, or ``None``.

    Prefer ``IsSame``, then the rounded colour identity key (kind,
    area, centroid) so split or coplanar faces keep the colour
    on the piece they belong to. Keys and centroids are
    precomputed on ``index``. Surface identity is only used
    when it names one unused candidate. Several same-surface
    leftovers pick the closest centroid — first-wins among
    explorer order is the B3 swap.
    """
    if face is None or not s1_pairs:
        return None
    if index is None:
        index = _S1ColorIndex(s1_pairs)
    unused = [rec for rec in index.records if rec[0] not in seen]
    if not unused:
        return None
    centroids = index.centroids
    exact = [(ident, s1) for ident, s1, _key, _c in unused
             if _faces_same(face, s1)]
    picked = _pick_s1_ident(face, exact, centroids)
    if picked is not None:
        return picked
    query_key = _color_identity_key(face)
    if query_key is not None:
        identity = [
            (ident, s1) for ident, s1, _key, _c
            in index.by_key.get(query_key, ())
            if ident not in seen
        ]
    else:
        identity = [
            (ident, s1) for ident, s1, _key, _c in unused
            if _same_face_identity(face, s1)
        ]
    picked = _pick_s1_ident(face, identity, centroids)
    if picked is not None:
        return picked
    surface = []
    for ident, s1, _key, _c in unused:
        try:
            from kenforma.geometry.step_import import same_surface_identity
            if same_surface_identity(face, s1):
                surface.append((ident, s1))
        except AssertionError:
            raise
        except Exception:                          # noqa: BLE001
            continue
    return _pick_s1_ident(face, surface, centroids)


def _read_face_rgb(color_tool, shape_tool, label, shape) -> Optional[tuple]:
    """sRGB triple on a ColorTool-painted face, or ``None``.

    ``GetColor(shape)`` first (8.0.1: Surf, then Gen) — that is
    the path that lands paint on this pythonocc. Then the
    table label and own-label ``Search`` (findComponent=False,
    4-arg before findSubshape). Located instance faces are
    dropped before this is called. Never ``IsSet`` (segfaults
    this pythonocc on painted CAF labels) and never
    ``XCAFDoc_Color.Get`` (the other half of the two-box
    abort). ``ClassNotWrappedError`` on getattr or call is a
    missing wrap, not a skip-this-name.
    """
    if shape is not None:
        rgb = _rgb_from_color_tool(color_tool, shape)
        if rgb is not None:
            return rgb
    if label is not None:
        rgb = _rgb_from_color_tool(color_tool, label)
        if rgb is not None:
            return rgb
        rgb = _rgb_from_own_label(color_tool, label)
        if rgb is not None:
            return rgb
    if shape is not None and shape_tool is not None:
        own = _search_own_label(shape_tool, shape)
        if own is not None:
            rgb = _rgb_from_color_tool(color_tool, own)
            if rgb is not None:
                return rgb
            return _rgb_from_own_label(color_tool, own)
    return None


def _rgb_from_xcaf_attr(label) -> Optional[tuple]:
    if label is None:
        return None
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_Color
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    handle = None
    # Get only. Set would create an attribute on an unbound
    # label and is a writer, not consume.
    try:
        fn = getattr(XCAFDoc_Color, 'Get', None)
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    if not callable(fn):
        return None
    try:
        handle = fn(label)
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    if handle is None or _is_null_handle(handle):
        return None
    try:
        getter = getattr(handle, 'GetColor', None)
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    if not callable(getter):
        return None
    try:
        return _qty_to_rgb(getter())
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None


def _rgb_from_color_tool(color_tool, target) -> Optional[tuple]:
    if color_tool is None or target is None:
        return None
    types = _color_types()
    for reader_name in ('GetColor', 'GetInstanceColor'):
        try:
            reader = getattr(color_tool, reader_name, None)
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        if not callable(reader):
            continue
        for color_type in types + (None,):
            rgb = _call_color_getter(reader, target, color_type)
            if rgb is not None:
                return rgb
    return None


def _color_types() -> tuple:
    try:
        from OCC.Core.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf
        return (XCAFDoc_ColorSurf, XCAFDoc_ColorGen)
    except _pmi_unwrapped_errors():
        return ()
    except Exception:                              # noqa: BLE001
        return ()


def _call_color_getter(reader, target, color_type) -> Optional[tuple]:
    """One ColorTool getter, every wrap signature we have seen."""
    qty = _empty_quantity_color()
    attempts = []
    if color_type is None:
        attempts.append((target,))
        if qty is not None:
            attempts.append((target, qty))
    else:
        attempts.append((target, color_type))
        if qty is not None:
            attempts.append((target, color_type, qty))
            attempts.append((target, qty, color_type))
    for args in attempts:
        try:
            result = reader(*args)
        except TypeError:
            continue
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            continue
        rgb = _result_to_rgb(result, qty)
        if rgb is not None:
            return rgb
    return None


def _empty_quantity_color():
    try:
        from OCC.Core.Quantity import Quantity_Color
        return Quantity_Color()
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None


def _result_to_rgb(result, qty) -> Optional[tuple]:
    rgb = _qty_to_rgb(result)
    if rgb is not None:
        return rgb
    if isinstance(result, (tuple, list)) and result:
        for item in result:
            rgb = _qty_to_rgb(item)
            if rgb is not None:
                return rgb
        if result[0] in (True, 1) or result[0] is True:
            return _qty_to_rgb(qty)
        return None
    if result in (True, 1) or result is True:
        return _qty_to_rgb(qty)
    return None


def _qty_to_rgb(qty) -> Optional[tuple]:
    """``Quantity_Color`` or a 3-sequence → sRGB in ``[0, 1]``.

    OCCT ``Quantity_Color`` stores linear RGB. ``Red`` /
    ``Green`` / ``Blue`` return that space; convert with
    ``Quantity_TOC_sRGB`` (or the linear→sRGB helper) so a
    written ``(0.2, 0.4, 0.8)`` comes back as that triple,
    not ``(0.033, 0.133, 0.604)``. A duck-typed probe that
    is not a ``Quantity_Color`` keeps the channels as given.
    """
    if qty is None or isinstance(qty, (bool, int)):
        return None
    if isinstance(qty, (tuple, list)) and len(qty) == 3:
        return _coerce_rgb(qty)
    srgb = _qty_srgb_from_quantity_color(qty)
    if srgb is not None:
        return _coerce_rgb(srgb)
    try:
        red = qty.Red()
        green = qty.Green()
        blue = qty.Blue()
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    return _coerce_rgb((red, green, blue))


def _is_quantity_color(qty) -> bool:
    if qty is None:
        return False
    if type(qty).__name__ == 'Quantity_Color':
        return True
    try:
        from OCC.Core.Quantity import Quantity_Color
        return isinstance(qty, Quantity_Color)
    except _pmi_unwrapped_errors():
        return False
    except Exception:                              # noqa: BLE001
        return False


def _qty_srgb_from_quantity_color(qty) -> Optional[tuple]:
    """Linear ``Quantity_Color`` → sRGB channels, or ``None``."""
    if not _is_quantity_color(qty):
        return None
    try:
        from OCC.Core.Quantity import Quantity_TOC_sRGB
    except _pmi_unwrapped_errors():
        Quantity_TOC_sRGB = None
    except Exception:                              # noqa: BLE001
        Quantity_TOC_sRGB = None
    values = getattr(qty, 'Values', None)
    if callable(values) and Quantity_TOC_sRGB is not None:
        try:
            result = values(Quantity_TOC_sRGB)
        except TypeError:
            result = None
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            result = None
        if isinstance(result, (tuple, list)) and len(result) >= 3:
            try:
                return (float(result[0]), float(result[1]), float(result[2]))
            except (TypeError, ValueError):
                pass
    try:
        linear = (float(qty.Red()), float(qty.Green()), float(qty.Blue()))
    except _pmi_unwrapped_errors():
        return None
    except Exception:                              # noqa: BLE001
        return None
    convert = None
    try:
        from OCC.Core.Quantity import Quantity_Color
        convert = getattr(Quantity_Color, 'Convert_LinearRGB_To_sRGB', None)
    except _pmi_unwrapped_errors():
        convert = None
    except Exception:                              # noqa: BLE001
        convert = None
    if callable(convert):
        try:
            return tuple(float(convert(channel)) for channel in linear)
        except _pmi_unwrapped_errors():
            return None
        except Exception:                          # noqa: BLE001
            pass
    return tuple(_linear_channel_to_srgb(channel) for channel in linear)


def _linear_channel_to_srgb(channel: float) -> float:
    """IEC 61966-2-1 linear RGB → sRGB channel."""
    value = float(channel)
    if value <= 0.0031308:
        return 12.92 * value
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055


def _coerce_rgb(channels) -> Optional[tuple]:
    try:
        return coerce_face_rgb(channels)
    except (TypeError, ValueError):
        return None


def _attach_color(part, ident, rgb) -> bool:
    """Paint ``ident`` on ``part``. First-wins: already-painted skip.

    The first successful attach keeps that RGB. A later call
    on the same identifier returns False and does not replace
    it. Rebuild constructs a new Part (or re-runs import), so
    first-wins starts over on that pass — it is not a sticky
    override across rebuilds.
    """
    named = _named(part, ident)
    if named is None:
        return False
    existing = getattr(named, 'color', None)
    if existing is not None:
        return False
    try:
        named.set_color(rgb)
    except Exception:                              # noqa: BLE001
        return False
    return getattr(named, 'color', None) is not None
