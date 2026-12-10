"""
kenforma.drawing.rebuild_report
================================
Background associative rebuild: a snapshot diff, one running job, and
the pin the author accepts after reading the report.

No Qt. The worker thread never touches a widget. A result is applied
on the GUI thread, and only when its generation is still current.

``Drawing.rebuild_report`` and ``Drawing.repin_after_review`` live on
``Drawing`` in ``document.py`` and import this module on first call.
The same names are also in ``kenforma.drawing``'s lazy map, so
``from kenforma.drawing import rebuild_report`` does not load this
module until the name is used.

The baseline is the first accepted snapshot, or the snapshot taken by
``repin_after_review``. A later rebuild diffs against that baseline
and does not move it. ``preview_diff`` writes nothing; the GUI thread
stores the report after ``accept``.

Changed rows cover dimensions that lay out through
``_layout(backend, drawing)`` or ``_resolve(backend, drawing)``, and
hole callouts (the string ``callout_text`` already prints). Notes,
feature control frames, and balloons have neither, so they snapshot
as ``''`` and never make a row.

An annotation whose anchor face is gone, but whose alias now names
another face, is a rebound row (old face → new face), not broken.
The same applies when a hole's ``.wall`` is removed while ``.bore``
remains.

The report snapshots every sheet. Rows on a multi-sheet drawing are
labelled by sheet number. The render record is still keyed per face
and the last face wins.

The witness-gap scan is #2606's. This module does not move that
branch's ``_in_gap_scan`` flag. After #2606 merges, a follow-up
replaces the attribute with a context variable and extends
``test_two_renders_of_the_same_dimensions_agree`` to compare gap spans.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
from dataclasses import dataclass

logger = logging.getLogger(__name__)

#: Preview header while a rebuild is in flight. The whole label, not a
#: suffix of the usual "Drawing preview · file" line.
UPDATING_HEADER = 'Updating views'

#: Panel status the moment Cancel is clicked, before the worker returns.
CANCELLED_STATUS = 'Rebuild cancelled'

#: Coordinates in a projected-edge hash are rounded to this step, the
#: tolerance ``FaceRegion`` already uses.
EDGE_ROUND_MM = 0.01

_EDGE_CATEGORIES = (
    'visible_sharp',
    'visible_smooth',
    'visible_outline',
    'hidden_sharp',
    'hidden_smooth',
)

#: Projection failures a snapshot records as a skipped view. Named by
#: class so this module does not import the OCC seat's HLR module.
_PROJECTION_SKIP = frozenset({
    'HLRError',
    'HLRUnavailableError',
    'UnboundFaceError',
    'UnknownEndpointError',
})


class StaleRebuildReport(Exception):
    """``repin_after_review`` was handed a report from an older edit.

    The drawing's relevance hash moved after the report was built. Pins
    are left as they were.
    """

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or STALE_REPORT_MESSAGE)


#: Panel status when Accept changes is handed a report from an older edit.
STALE_REPORT_MESSAGE = (
    'The rebuild report is stale: the drawing relevance hash '
    'moved after this report was built.'
)

#: Panel body when the drawing has no stored report.
NO_REPORT_YET = (
    'No rebuild report yet. Run the drawing after a part edit.'
)

#: Panel body when the stored report has no rows.
NOTHING_CHANGED = 'No view or annotation changed.'


@dataclass(frozen=True)
class AnnotationIdentity:
    """``(view id, kind, anchor refs, ordinal[, sheet])``.

    ``ordinal`` counts annotations that share this view, kind, and
    anchor refs, in sheet order. It does not count every annotation of
    the kind. ``sheet_id`` is the 1-based sheet number, always stored
    as ``'1'`` on sheet 1. Labels hide the ``sheet N, `` prefix when
    the report only covers sheet 1.
    """

    view_id: str
    kind: str
    anchor_refs: tuple
    ordinal: int
    sheet_id: str = '1'


@dataclass(frozen=True)
class ChangedAnnotation:
    identity: AnnotationIdentity
    old: str
    new: str


@dataclass(frozen=True)
class BrokenAnnotation:
    identity: AnnotationIdentity
    reason: str


@dataclass(frozen=True)
class AddedAnnotation:
    identity: AnnotationIdentity
    new: str


@dataclass(frozen=True)
class ReboundAnnotation:
    """An annotation that lost its anchor and resolved to another face."""

    identity: AnnotationIdentity
    old_bound: str
    new_bound: str


@dataclass(frozen=True)
class ChangedView:
    view_id: str
    sheet_id: str = '1'


@dataclass(frozen=True)
class BrokenView:
    view_id: str
    reason: str
    sheet_id: str = '1'


@dataclass(frozen=True)
class RebuildReport:
    """In-memory diff. Not written into the ``.kendraw``."""

    changed: tuple
    broken: tuple
    added: tuple
    changed_views: tuple
    broken_views: tuple
    relevance_hash: str
    rebound: tuple = ()

    def is_empty(self) -> bool:
        return not (
            self.changed or self.broken or self.added
            or self.changed_views or self.broken_views
            or self.rebound
        )

    @classmethod
    def empty(cls, relevance_hash: str) -> 'RebuildReport':
        return cls((), (), (), (), (), relevance_hash)


@dataclass(frozen=True)
class _AnnReading:
    identity: AnnotationIdentity
    displayed: str
    placed: bool
    reason: str


@dataclass(frozen=True)
class _ViewReading:
    view_id: str
    projected: bool
    edge_hash: str | None
    reason: str
    sheet_id: str = '1'
    part: object = None


@dataclass(frozen=True)
class _Snapshot:
    views: tuple
    annotations: tuple
    parts: tuple = ()


class RebuildSession:
    """Header, stale set, and panel status for one on-screen rebuild.

    Cancel updates the status on the calling thread. It does not wait
    for the worker.
    """

    def __init__(self) -> None:
        self.header = ''
        self.status = ''
        self.stale_views: set = set()
        self.generation = 0
        self.sheet = None
        self.previous_sheet = None
        self.report = None
        self.pinned_relevance_hash = None

    def begin(self, view_ids, generation, *, sheet=None) -> None:
        self.previous_sheet = self.sheet
        self.generation = generation
        self.header = UPDATING_HEADER
        self.status = ''
        self.stale_views = set(view_ids)
        if sheet is not None:
            self.sheet = sheet

    def cancel(self) -> None:
        """Flip the UI at once. Pins are not touched."""
        self.header = ''
        self.status = CANCELLED_STATUS
        self.sheet = self.previous_sheet
        self.stale_views = set()

    def apply(self, generation, report, sheet=None) -> bool:
        """Store a result when this generation is still the one on screen."""
        if self.status == CANCELLED_STATUS:
            return False
        if generation != self.generation:
            return False
        self.report = report
        self.header = ''
        self.status = ''
        self.stale_views = set()
        if sheet is not None:
            self.sheet = sheet
        return True


class RebuildScheduler:
    """One running job and one pending generation.

    A schedule while a job is running sets that job's cancel event and
    stores the new work as the single pending generation. A further
    schedule replaces the pending generation. A second worker is not
    started. ``close`` sets the cancel event, drops the pending
    generation, and returns without joining.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._generation = 0
        self._busy = False
        self._closed = False
        self._pending: tuple | None = None
        self._cancel = threading.Event()
        self._running_gen: int | None = None
        self._cancelled: set = set()
        self._listener = None
        self.running_count = 0
        self.accepted = None

    @property
    def listener(self):
        """Called on the worker thread with ``(generation, outcome)``."""
        return self._listener

    @listener.setter
    def listener(self, callback) -> None:
        self._listener = callback

    @property
    def is_busy(self) -> bool:
        with self._lock:
            return self._busy

    def schedule(self, work) -> int:
        """Start ``work(cancel_event)``, or store it as the pending generation.

        Returns the generation number. The caller is not the worker.
        """
        with self._lock:
            self._generation += 1
            generation = self._generation
            self._closed = False
            if self._busy:
                self._cancel.set()
                self._pending = (generation, work)
                return generation
            self._cancel = threading.Event()
            self._launch_locked(generation, work)
            return generation

    def cancel(self) -> None:
        """Ask the running job to stop, and drop anything pending.

        Returns immediately. The worker notices the event between views.
        """
        with self._lock:
            self._cancel.set()
            if self._running_gen is not None:
                self._cancelled.add(self._running_gen)
            if self._pending is not None:
                self._cancelled.add(self._pending[0])
                self._pending = None

    def close(self) -> None:
        """Cancel and clear the pending generation. Does not join."""
        with self._lock:
            self._closed = True
            self._cancel.set()
            if self._running_gen is not None:
                self._cancelled.add(self._running_gen)
            if self._pending is not None:
                self._cancelled.add(self._pending[0])
                self._pending = None

    def accept(self, generation, outcome) -> bool:
        """Apply a finished generation on the GUI thread.

        False when the generation was cancelled, superseded, or is no
        longer the latest one scheduled.
        """
        with self._lock:
            # Generations older than the latest one can never be accepted.
            current = self._generation
            self._cancelled = {
                item for item in self._cancelled if item >= current
            }
            if generation in self._cancelled:
                return False
            if generation != current:
                return False
            self.accepted = outcome
            return True

    def _launch_locked(self, generation, work) -> None:
        self._busy = True
        self.running_count = 1
        self._running_gen = generation
        cancel = self._cancel
        thread = threading.Thread(
            target=self._run,
            args=(generation, work, cancel),
            daemon=True,
        )
        thread.start()

    def _run(self, generation, work, cancel) -> None:
        try:
            outcome = work(cancel)
        except BaseException as exc:  # noqa: BLE001 — worker must not die
            outcome = exc
        with self._lock:
            # A closed scheduler must not emit onto a window that is gone.
            listener = None if self._closed else self._listener
        if listener is not None:
            try:
                listener(generation, outcome)
            except Exception:
                logger.exception('rebuild result listener failed')
        self._finish()

    def _finish(self) -> None:
        with self._lock:
            pending = self._pending
            self._pending = None
            if self._closed or pending is None:
                self._busy = False
                self.running_count = 0
                self._running_gen = None
                return
            generation, work = pending
            self._cancel = threading.Event()
            self._launch_locked(generation, work)


def _round_mm(value) -> float:
    stepped = round(float(value) / EDGE_ROUND_MM) * EDGE_ROUND_MM
    return round(stepped, 2)


def _point(pt) -> tuple:
    if hasattr(pt, 'x') and hasattr(pt, 'y'):
        return (_round_mm(pt.x), _round_mm(pt.y))
    return (_round_mm(pt[0]), _round_mm(pt[1]))


def _edge_pairs(edges) -> list:
    if edges is None:
        return []
    if any(hasattr(edges, name) for name in _EDGE_CATEGORIES):
        pairs = []
        for name in _EDGE_CATEGORIES:
            for poly in getattr(edges, name, ()) or ():
                pairs.append((name, poly))
        return pairs
    return [(str(category), poly) for category, poly in edges]


def hash_projected_edges(edges) -> str:
    """Digest of category plus polyline, coordinates rounded to 0.01 mm."""
    payload = []
    for category, poly in _edge_pairs(edges):
        payload.append((category, tuple(_point(pt) for pt in poly)))
    blob = repr(tuple(payload)).encode('utf-8')
    return hashlib.sha256(blob).hexdigest()


def _reason(error) -> str:
    if error is None:
        return ''
    if isinstance(error, BaseException):
        return str(error) or type(error).__name__
    return str(error)


def _natural_view_key(view, index: int) -> str:
    """A sheet-unique key. Section and detail labels beat ``projection``.

    ``SectionView`` and ``DetailView`` inherit ``projection='front'``.
    Their label is the key (``section A-A``, ``detail B``). A repeated
    projection falls back to the view's index.
    """
    explicit = getattr(view, 'view_id', None)
    if isinstance(explicit, str) and explicit:
        return explicit
    kind = type(view).__name__
    label = getattr(view, 'label', None)
    if kind == 'SectionView':
        letter = str(label or 'A')
        return f'section {letter}-{letter}'
    if kind == 'DetailView':
        letter = str(label or 'A')
        return f'detail {letter}'
    for attr in ('id', 'projection'):
        value = getattr(view, attr, None)
        if value:
            return str(value)
    return str(index)


def _unique_view_key(view, index: int, used: set) -> str:
    key = _natural_view_key(view, index)
    if key not in used:
        used.add(key)
        return key
    n = 0
    while True:
        key = str(index) if n == 0 else f'{index}-{n}'
        if key not in used:
            used.add(key)
            return key
        n += 1


def view_label(view_id: str) -> str:
    """The words a report row uses for a view.

    A section or detail keeps its unique label. A projection is read
    as ``front view``. The geometry is not dimmed; that is the backlog
    item ``dim stale drawing views``.
    """
    if view_id.startswith(('section ', 'detail ')):
        return view_id
    if view_id.endswith(' view'):
        return view_id
    return f'{view_id} view'


def kind_label(kind: str) -> str:
    """Plain words for an annotation class. No class name in the row."""
    named = {
        'DiameterDimension': 'diameter dimension',
        'DiametralDimension': 'diameter dimension',
        'LinearDimension': 'linear dimension',
        'RadialDimension': 'radial dimension',
        'AngularDimension': 'angular dimension',
    }
    if kind in named:
        return named[kind]
    stem = kind[:-len('Dimension')] if kind.endswith('Dimension') else kind
    words = re.sub(r'(?<!^)(?=[A-Z])', ' ', stem).strip().lower()
    if kind.endswith('Dimension'):
        return f'{words} dimension'
    return words


def _read_view(view, view_id: str, skipped: dict, sheet_id: str = '1'
               ) -> _ViewReading:
    part = getattr(view, 'part', None)
    error = getattr(view, 'project_error', None)
    if error is not None:
        return _ViewReading(
            view_id, False, None, _reason(error), sheet_id, part)
    if id(view) in skipped:
        return _ViewReading(
            view_id, False, None, skipped[id(view)], sheet_id, part)
    edges = getattr(view, 'projected_edges', None)
    if edges is None and hasattr(view, 'hidden_line_data'):
        try:
            edges = view.hidden_line_data()
        except Exception as exc:
            if type(exc).__name__ not in _PROJECTION_SKIP:
                raise
            return _ViewReading(
                view_id, False, None, _reason(exc), sheet_id, part)
    if edges is None:
        edges = ()
    return _ViewReading(
        view_id, True, hash_projected_edges(edges), '', sheet_id, part)


def _anchor_view(annotation):
    explicit = getattr(annotation, 'view', None)
    for attr in ('from_', 'to_', 'circle'):
        anchor = getattr(annotation, attr, None)
        view = getattr(anchor, 'view', None)
        if view is not None:
            return view
    return explicit


def _ann_view_id(annotation, view_keys: dict) -> str:
    view_id = getattr(annotation, 'view_id', None)
    if isinstance(view_id, str) and view_id:
        return view_id
    view = _anchor_view(annotation)
    if view is not None and id(view) in view_keys:
        return view_keys[id(view)]
    if view is not None:
        return _natural_view_key(view, 0)
    return ''


def _ann_kind(annotation) -> str:
    kind = getattr(annotation, 'kind', None)
    if isinstance(kind, str) and kind:
        return kind
    return type(annotation).__name__


def _face_identifier(geom) -> str | None:
    if geom is None:
        return None
    identifier = getattr(geom, 'identifier', None)
    if identifier:
        return str(identifier)
    parent = getattr(geom, 'parent_face', None)
    parent_id = getattr(parent, 'identifier', None)
    if parent_id:
        return str(parent_id)
    return None


def _ann_anchors(annotation) -> tuple:
    refs = getattr(annotation, 'anchor_refs', None)
    if refs is not None:
        return tuple(refs)
    found = []
    for attr in ('from_', 'to_', 'circle'):
        anchor = getattr(annotation, attr, None)
        identifier = _face_identifier(getattr(anchor, 'geom_ref', None))
        if identifier:
            found.append(identifier)
    return tuple(found)


def _skip_maps(drawing) -> tuple[dict, dict]:
    """Placed text and skip reasons from the render that just finished.

    This thread's render record wins. With no record, placed text is
    empty and skip reasons fall back to ``last_export_skips``.
    """
    from kenforma.drawing.render_state import render_record_for

    record = render_record_for(drawing)
    if record is not None:
        placed_items, skip_items = record
    else:
        placed_items = ()
        skip_items = getattr(drawing, 'last_export_skips', ()) or ()
    placed = {}
    for item in placed_items:
        annotation, text = item
        placed[id(annotation)] = str(text).rstrip()
    skipped = {}
    for skip in skip_items:
        skipped[id(skip.annotation)] = _reason(getattr(skip, 'reason', skip))
    return placed, skipped


def _laid_text(laid) -> str | None:
    if not laid:
        return None
    text = laid[1] if isinstance(laid, tuple) and len(laid) > 1 else None
    if text is None:
        return None
    return str(text).rstrip()


def _dimension_family(annotation):
    """``LinearDimension`` or ``_CircularDimension``, or ``None``.

    The report names those two families. A method's argument count is
    not the check: a wrapped ``_layout`` would still be one of these
    classes, and a hole callout's ``_resolve`` would not.
    """
    from kenforma.drawing.annotation.dimension import LinearDimension
    from kenforma.drawing.annotation.radial import _CircularDimension

    if isinstance(annotation, LinearDimension):
        return LinearDimension
    if isinstance(annotation, _CircularDimension):
        return _CircularDimension
    return None


def _dimension_layout(annotation, drawing, backend):
    """Call ``_layout`` or ``_resolve`` only when this face did not.

    Only a linear or circular dimension is laid out here. Anything else
    returns ``None`` and is not called.
    """
    family = _dimension_family(annotation)
    if family is None:
        return None
    from kenforma.drawing.annotation.dimension import LinearDimension

    method_name = '_layout' if family is LinearDimension else '_resolve'
    method = getattr(type(annotation), method_name, None)
    if method is None:
        return None
    try:
        return method(annotation, backend, drawing)
    except Exception:
        return None


def placed_display(annotation, drawing, backend) -> str | None:
    """The string a successful render just printed, trailing space dropped.

    The emitter already stored ``(geometry, text)`` for this face.
    This reads that pair. It does not lay the annotation out again.
    """
    from kenforma.drawing.render_state import laid_cached, laid_for

    if laid_cached(annotation):
        return _laid_text(laid_for(annotation))
    return _laid_text(_dimension_layout(annotation, drawing, backend))


def _ann_displayed(annotation, placed: dict) -> str:
    if id(annotation) in placed:
        return placed[id(annotation)]
    for attr in ('displayed', 'displayed_text'):
        value = getattr(annotation, attr, None)
        if value is not None:
            return str(value)
    callout_text = getattr(annotation, 'callout_text', None)
    if callable(callout_text):
        try:
            return str(callout_text()).rstrip()
        except Exception:
            return ''
    return ''


def _ann_placed(annotation, skipped: dict) -> bool:
    if id(annotation) in skipped:
        return False
    if hasattr(annotation, 'placed'):
        return bool(annotation.placed)
    return getattr(annotation, 'skip_reason', None) is None


def _ann_reason(annotation, skipped: dict) -> str:
    if id(annotation) in skipped:
        return skipped[id(annotation)]
    return _reason(getattr(annotation, 'skip_reason', None))


def _reports_as_dimension(annotation) -> bool:
    """Changed rows cover linear and circular dimensions, plus callouts.

    Notes, feature control frames, and balloons are not those classes,
    so they never become a row. A stand-in that is not an
    ``Annotation`` still reads.
    """
    from kenforma.drawing._abc import Annotation
    from kenforma.drawing.annotation.hole_callout import HoleCallout

    if not isinstance(annotation, Annotation):
        return True
    return (
        _dimension_family(annotation) is not None
        or isinstance(annotation, HoleCallout)
    )


def _read_annotations(annotations, view_keys: dict, placed: dict,
                      skipped: dict, sheet_ids=None) -> tuple:
    counts: dict = {}
    readings = []
    for index, annotation in enumerate(annotations):
        if not _reports_as_dimension(annotation):
            continue
        view_id = _ann_view_id(annotation, view_keys)
        kind = _ann_kind(annotation)
        anchors = _ann_anchors(annotation)
        sheet_id = '1' if not sheet_ids else sheet_ids[index]
        key = (sheet_id, view_id, kind, anchors)
        ordinal = counts.get(key, 0)
        counts[key] = ordinal + 1
        identity = AnnotationIdentity(
            view_id, kind, anchors, ordinal, sheet_id)
        readings.append(_AnnReading(
            identity=identity,
            displayed=_ann_displayed(annotation, placed),
            placed=_ann_placed(annotation, skipped),
            reason=_ann_reason(annotation, skipped),
        ))
    return tuple(readings)


def sheet_view_ids(drawing) -> list:
    """View keys in sheet order. The header is the stale mark; these
    ids are recorded and not painted.
    """
    used: set = set()
    found = []
    for index, view in enumerate(getattr(drawing, 'views', ()) or ()):
        found.append(_unique_view_key(view, index, used))
    return found


def _hosts(drawing):
    sheets = getattr(drawing, 'sheets', None)
    if sheets:
        return tuple(sheets)
    return (drawing,)


def _parts_from_drawing(drawing) -> tuple:
    found = []
    seen: set = set()

    def add(part) -> None:
        if part is None or id(part) in seen:
            return
        seen.add(id(part))
        found.append(part)

    for ref in getattr(drawing, 'part_refs', ()) or ():
        add(getattr(ref, 'part', None))
    for host in _hosts(drawing):
        for view in getattr(host, 'views', ()) or ():
            add(getattr(view, 'part', None))
    return tuple(found)


def take_snapshot(drawing, *, cancel=None) -> _Snapshot | None:
    """Read every sheet. None when ``cancel`` is set midway.

    Views and annotations come from ``drawing.sheets`` (sheet 1 is the
    drawing itself). The render record is keyed per face and the last
    face wins. Displayed text and skip reasons come from this thread's
    render record when it just rendered ``drawing``. A caller that has
    not rendered uses the attributes on the annotation.
    """
    placed, skipped = _skip_maps(drawing)
    views = []
    view_keys = {}
    pending = []
    sheet_ids = []
    hosts = _hosts(drawing)
    for sheet_index, host in enumerate(hosts, start=1):
        sheet_id = str(sheet_index)
        used: set = set()
        for index, view in enumerate(getattr(host, 'views', ()) or ()):
            if cancel is not None and cancel.is_set():
                return None
            key = _unique_view_key(view, index, used)
            view_keys[id(view)] = key
            views.append(_read_view(view, key, skipped, sheet_id))
        for annotation in getattr(host, 'annotations', ()) or ():
            if cancel is not None and cancel.is_set():
                return None
            pending.append(annotation)
            sheet_ids.append(sheet_id)
    if cancel is not None and cancel.is_set():
        return None
    annotations = _read_annotations(
        pending, view_keys, placed, skipped, sheet_ids)
    return _Snapshot(tuple(views), annotations, _parts_from_drawing(drawing))


def _registry(part):
    return getattr(part, '_face_registry', None)


def _face(part, identifier):
    registry = _registry(part)
    if registry is None:
        return None
    try:
        return registry.get(identifier)
    except KeyError:
        return None


def _is_active(face) -> bool:
    if face is None:
        return False
    from kenforma.geometry.face import FaceStatus
    status = getattr(face, 'status', None)
    if status is None:
        return True
    return status == FaceStatus.ACTIVE


def _alive(part, kind: str, identifier: str) -> bool:
    if kind == 'edge':
        parent_id, sep, _index = identifier.rpartition('.edge_')
        if not sep:
            return False
        parent = _face(part, parent_id)
        if not _is_active(parent):
            return False
        reason = getattr(parent, 'edges_unavailable_reason', None)
        if callable(reason) and reason():
            return True
        try:
            edges = parent.edges
        except Exception:
            return True
        return any(getattr(edge, 'identifier', None) == identifier
                   for edge in edges)
    return _is_active(_face(part, identifier))


def _anchor_alive(part, identifier: str) -> bool:
    if _alive(part, 'face', identifier):
        return True
    return _alive(part, 'edge', identifier)


def _feature_by_name(part, name: str):
    getter = getattr(part, 'get_feature', None)
    if getter is None:
        return None
    try:
        return getter(name)
    except Exception as exc:
        if type(exc).__name__ == 'AmbiguousFeatureName':
            return None
        raise


def _as_hole(node):
    if node is None:
        return None
    params = getattr(node, 'params', None)
    if isinstance(params, dict) and params.get('hole_kind'):
        return node
    if isinstance(node, dict) and node.get('hole_kind'):
        return node
    return None


def _successor(before_part, after_part, identifier: str):
    """Another active face this anchor should follow, or None.

    Two real moves: the face's alias now names a different face, or a
    hole callout's ``.wall`` was removed and ``.bore`` (or the reverse)
    is still there. ``hole_bore_face`` tries those two suffixes in
    that order.
    """
    moved = _alias_successor(before_part, after_part, identifier)
    if moved is not None:
        return moved
    return _hole_successor(after_part, identifier)


def _alias_successor(before_part, after_part, identifier: str):
    face = _face(before_part, identifier)
    alias = getattr(face, 'alias', None) if face is not None else None
    if not alias:
        return None
    registry = _registry(after_part)
    if registry is None:
        return None
    found = registry.by_alias(alias)
    if not _is_active(found):
        return None
    if found.identifier == identifier:
        return None
    return found.identifier


def _hole_successor(after_part, identifier: str):
    if identifier.endswith('.wall'):
        feature = identifier[:-len('.wall')]
    elif identifier.endswith('.bore'):
        feature = identifier[:-len('.bore')]
    else:
        return None
    if _as_hole(_feature_by_name(after_part, feature)) is None:
        return None
    for suffix in ('.wall', '.bore'):
        candidate = feature + suffix
        if candidate != identifier and _is_active(_face(after_part, candidate)):
            return candidate
    return None


def _part_from_snapshot(snapshot):
    for part in getattr(snapshot, 'parts', ()) or ():
        if _registry(part) is not None:
            return part
    return None


def _knows_identifier(part, identifier: str) -> bool:
    """True when ``part``'s registry has this face or its parent face."""
    if part is None or not identifier:
        return False
    if _face(part, identifier) is not None:
        return True
    parent_id, sep, _index = identifier.rpartition('.edge_')
    return bool(sep) and _face(part, parent_id) is not None


def _part_for_view(snapshot, view_id: str, sheet_id: str):
    for row in getattr(snapshot, 'views', ()) or ():
        if row.view_id != view_id or row.sheet_id != sheet_id:
            continue
        part = getattr(row, 'part', None)
        if part is not None and _registry(part) is not None:
            return part
    return None


def _part_knowing(parts, anchors):
    for ident in anchors:
        if not ident:
            continue
        for part in parts:
            if _knows_identifier(part, ident):
                return part
    return None


def _part_for_identity(snapshot, identity):
    """The part this annotation is anchored on.

    Prefer the part on the annotation's view. Fall back to the part
    whose registry knows an anchor, then to the first registered part.
    """
    part = _part_for_view(
        snapshot, identity.view_id, identity.sheet_id)
    if part is not None:
        return part
    known = _part_knowing(
        getattr(snapshot, 'parts', ()) or (), identity.anchor_refs)
    if known is not None:
        return known
    return _part_from_snapshot(snapshot)


def _rebind_moves(prior_identity, before_part, after_part):
    """Successor pairs and missing anchors for one identity."""
    moved: list[tuple[str, str]] = []
    missing: list[str] = []
    if before_part is None or after_part is None:
        return moved, missing
    if _registry(after_part) is None:
        return moved, missing
    seen_moved: set = set()
    seen_missing: set = set()
    for ident in prior_identity.anchor_refs:
        if not ident:
            continue
        if not _knows_identifier(before_part, ident):
            continue
        if _anchor_alive(after_part, ident):
            continue
        successor = _successor(before_part, after_part, ident)
        if successor is not None:
            pair = (ident, successor)
            if pair not in seen_moved:
                seen_moved.add(pair)
                moved.append(pair)
            continue
        if ident not in seen_missing:
            seen_missing.add(ident)
            missing.append(ident)
    return moved, missing


def diff_snapshots(before: _Snapshot, after: _Snapshot,
                   relevance_hash: str) -> RebuildReport:
    """Changed, broken, rebound, added, and changed-view rows.

    An identity only on the before snapshot is out of scope. An
    annotation that was already skipped stays out. A view that projected
    and is then skipped is a broken view, not also a changed view. An
    annotation whose anchor is gone and that now resolves to another
    face is rebound, not broken.
    """
    before_ann = {row.identity: row for row in before.annotations}
    changed = []
    broken = []
    added = []
    rebound = []
    for row in after.annotations:
        prior = before_ann.get(row.identity)
        if prior is None:
            if row.placed:
                added.append(AddedAnnotation(row.identity, row.displayed))
            continue
        if not prior.placed:
            continue
        before_part = _part_for_identity(before, row.identity)
        after_part = _part_for_identity(after, row.identity)
        moved, missing = _rebind_moves(row.identity, before_part, after_part)
        if missing:
            broken.append(BrokenAnnotation(row.identity, row.reason))
            continue
        if not row.placed:
            broken.append(BrokenAnnotation(row.identity, row.reason))
            continue
        for old_id, new_id in moved:
            rebound.append(ReboundAnnotation(row.identity, old_id, new_id))
        if moved:
            if prior.displayed != row.displayed:
                changed.append(ChangedAnnotation(
                    row.identity, prior.displayed, row.displayed,
                ))
            continue
        if prior.displayed != row.displayed:
            changed.append(ChangedAnnotation(
                row.identity, prior.displayed, row.displayed,
            ))

    before_views = {(row.view_id, row.sheet_id): row for row in before.views}
    changed_views = []
    broken_views = []
    for row in after.views:
        prior = before_views.get((row.view_id, row.sheet_id))
        if prior is None or not prior.projected:
            continue
        if not row.projected:
            broken_views.append(BrokenView(
                row.view_id, row.reason, row.sheet_id))
            continue
        if prior.edge_hash != row.edge_hash:
            changed_views.append(ChangedView(row.view_id, row.sheet_id))

    return RebuildReport(
        tuple(changed),
        tuple(broken),
        tuple(added),
        tuple(changed_views),
        tuple(broken_views),
        relevance_hash,
        tuple(rebound),
    )


def _relevance(drawing) -> str:
    method = getattr(drawing, 'relevance_hash', None)
    if not callable(method):
        return ''
    return method()


def preview_diff(drawing, baseline, *, cancel=None):
    """Diff ``drawing`` against ``baseline`` and write nothing.

    Returns ``(report, snapshot, fresh_baseline)``. ``fresh_baseline``
    is true when this snapshot is the first one and should become the
    baseline only after the GUI thread accepts it. None when cancelled.
    """
    after = take_snapshot(drawing, cancel=cancel)
    if after is None:
        return None
    relevance = _relevance(drawing)
    if baseline is None:
        return RebuildReport.empty(relevance), after, True
    return diff_snapshots(baseline, after, relevance), after, False


def rebuild_report(drawing, *, cancel=None):
    """Diff the sheet against the accepted baseline and store the report.

    The baseline is the first snapshot, or the snapshot stored by the
    last ``repin_after_review``. A later call diffs against that
    baseline and does not move it. The first call stores the snapshot
    and returns an empty report. A cancelled snapshot stores nothing.
    """
    baseline = getattr(drawing, '_rebuild_baseline', None)
    diffed = preview_diff(drawing, baseline, cancel=cancel)
    if diffed is None:
        return None
    report, after, fresh = diffed
    if fresh:
        drawing._rebuild_baseline = after
    drawing.last_rebuild_report = report
    return report


def repin_after_review(drawing, report):
    """Accept ``report`` and move the pins and the baseline.

    Raises ``StaleRebuildReport`` when ``report.relevance_hash`` is not
    ``drawing.relevance_hash()``. On success the baseline becomes the
    sheet just reviewed, and the in-memory report is cleared, so the
    next export has no rebuild warning and no PDF notice.
    """
    current = _relevance(drawing)
    if getattr(report, 'relevance_hash', None) != current:
        raise StaleRebuildReport(STALE_REPORT_MESSAGE)
    drawing.pinned_relevance_hash = current
    for ref in getattr(drawing, 'part_refs', ()) or ():
        geometry = getattr(ref, 'geometry_hash', None)
        if geometry is None:
            continue
        ref.pinned_geometry_hash = geometry
        ref.geometry_changed = False
    # The worker's snapshot already carries this thread's record. The
    # GUI thread did not render, so it pins that snapshot. A same-thread
    # caller has no reviewed snapshot and reads the sheet here.
    # Clearing the report also drops the snapshot, so a later report
    # cannot pin a leftover.
    reviewed = getattr(drawing, '_rebuild_reviewed_snapshot', None)
    drawing._rebuild_reviewed_snapshot = None
    if reviewed is not None:
        after = reviewed
    else:
        after = take_snapshot(drawing)
    if after is not None:
        drawing._rebuild_baseline = after
    drawing.last_rebuild_report = None
    return report


def _report_sheet_ids(report) -> set:
    ids = set()
    for group in (
        report.changed, report.broken, report.added,
        getattr(report, 'rebound', ()) or (),
    ):
        for row in group:
            ids.add(getattr(row.identity, 'sheet_id', '') or '')
    for row in (*report.changed_views, *report.broken_views):
        ids.add(getattr(row, 'sheet_id', '') or '')
    return ids


def _sheet_prefix(sheet_id: str, *, multi: bool = False) -> str:
    if not sheet_id:
        return ''
    if sheet_id == '1' and not multi:
        return ''
    return f'sheet {sheet_id}, '


def _ann_row_where(identity, *, multi: bool = False) -> str:
    return (
        f'{_sheet_prefix(identity.sheet_id, multi=multi)}'
        f'{view_label(identity.view_id)}, '
        f'{kind_label(identity.kind)}'
    )


def _view_row_where(row, *, multi: bool = False) -> str:
    return f'{_sheet_prefix(row.sheet_id, multi=multi)}{view_label(row.view_id)}'


def format_rebuild_report(report) -> str:
    """Panel body. Headings and rows, plain words, no class names.

    A missing report and an empty report are different sentences.
    """
    if report is None:
        return NO_REPORT_YET
    if report.is_empty():
        return NOTHING_CHANGED
    multi = bool(_report_sheet_ids(report) - {'', '1'})
    lines: list[str] = []
    if report.changed:
        lines.append('Changed')
        for row in report.changed:
            lines.append(
                f'{_ann_row_where(row.identity, multi=multi)}: '
                f'was {row.old}, now {row.new}'
            )
    if report.broken:
        lines.append('Broken')
        for row in report.broken:
            lines.append(
                f'{_ann_row_where(row.identity, multi=multi)}: {row.reason}'
            )
    if report.rebound:
        lines.append('Rebound')
        for row in report.rebound:
            lines.append(
                f'{_ann_row_where(row.identity, multi=multi)}: '
                f'{row.old_bound} -> {row.new_bound}'
            )
    if report.added:
        lines.append('Added')
        for row in report.added:
            lines.append(
                f'{_ann_row_where(row.identity, multi=multi)}: {row.new}'
            )
    if report.changed_views:
        lines.append('Views changed')
        for row in report.changed_views:
            lines.append(_view_row_where(row, multi=multi))
    if report.broken_views:
        lines.append('Views broken')
        for row in report.broken_views:
            lines.append(f'{_view_row_where(row, multi=multi)}: {row.reason}')
    return '\n'.join(lines)


def _warn_where(identity) -> str:
    refs = ', '.join(str(ref) for ref in identity.anchor_refs)
    text = f'{identity.view_id} {identity.kind} anchors {refs}'
    if identity.ordinal:
        text = f'{text} ordinal {identity.ordinal}'
    if identity.sheet_id and identity.sheet_id != '1':
        text = f'sheet {identity.sheet_id} {text}'
    return text


def active_rebuild_report(drawing):
    """The in-memory report on this face, or on its owner sheet."""
    if drawing is None:
        return None
    report = getattr(drawing, 'last_rebuild_report', None)
    if report is None:
        owner = getattr(drawing, 'owner', None)
        if owner is not None and owner is not drawing:
            report = getattr(owner, 'last_rebuild_report', None)
    if report is None or report.is_empty():
        return None
    return report


def emit_export_warnings(drawing) -> None:
    """Log a non-empty in-memory report. An empty report logs nothing."""
    report = active_rebuild_report(drawing)
    if report is None:
        return
    for row in report.changed:
        logger.warning(
            'Rebuild report: %s changed from %s to %s',
            _warn_where(row.identity),
            row.old,
            row.new,
        )
    for row in report.broken:
        logger.warning(
            'Rebuild report: %s broke: %s',
            _warn_where(row.identity),
            row.reason,
        )
    for row in report.rebound:
        logger.warning(
            'Rebuild report: %s rebound %s -> %s',
            _warn_where(row.identity),
            row.old_bound,
            row.new_bound,
        )
    for row in report.added:
        logger.warning(
            'Rebuild report: %s added %s',
            _warn_where(row.identity),
            row.new,
        )
    for row in report.changed_views:
        logger.warning('Rebuild report: view %s changed', row.view_id)
    for row in report.broken_views:
        logger.warning(
            'Rebuild report: view %s broke: %s', row.view_id, row.reason,
        )
