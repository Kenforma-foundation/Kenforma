"""
kenforma.ui.named_face_model
============================
Plain-Python model behind the "Named faces" panel — no Qt import.

The panel (``kenforma.ui.named_face_panel``) is a thin Qt shell over
this module: every row record, every filter decision, and every sort
comparison lives here so it can be tested headlessly. See
``tests/test_named_face_model.py``.

Row source
----------
Rows come from ``Part.all_named_faces()`` — not ``named_faces()`` —
so that faces which have been SPLIT, REMOVED, absorbed (INTERIOR) or
MERGED by a later feature stay visible with their ``FaceStatus``
rather than silently vanishing from the list. That is what an author
needs: a face id they read in a `.kendraw` file and can no longer use
should tell them *why*, not disappear.

Kind column
-----------
``NamedFace`` itself carries no surface kind — the kind is predicted
from the feature tree by ``kenforma.drawing.binding.expected_attrs``
(pure Python, no OpenCASCADE). Where the kernel cannot predict a kind
the column shows ``—`` and the row carries the kernel's own reason
string for a tooltip. What falls in that bucket moves as the predictor
improves — as of the sketch-frame work it is ``.lateral`` for profiles
that aren't a single circle (ellipses, free curves, annuli), sweep and
revolve laterals, and non-circular cut profiles; polyline side faces
used to be there and no longer are.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional


#: Column keys, in display order. The panel builds its header from this.
COLUMNS: tuple[str, ...] = ('id', 'alias', 'kind', 'feature', 'status')

#: Human-readable header text per column key.
COLUMN_TITLES: dict[str, str] = {
    'id':      'Face id',
    'alias':   'Alias',
    'kind':    'Kind',
    'feature': 'Feature',
    'status':  'Status',
}

#: ``expected_attrs`` surface kind → what the panel shows.
_KIND_LABELS: dict[str, str] = {
    'plane':              'planar',
    'cylinder':           'cylindrical',
    'cone':               'conical',
    'sphere':             'spherical',
    'torus':              'toroidal',
    'canal':              'canal',
    'revolution_surface': 'revolved',
    'other':              'other',
}

#: Shown when the kernel cannot predict a surface kind.
UNKNOWN_KIND = '—'


# ── Row record ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class FaceRow:
    """One line in the panel.

    Fields
    ------
    identifier
        The face id — ``Boss1.top``, ``HolePattern.instance_3.Cut1.wall``.
        This is the string an author pastes into a ``.kendraw`` file, and
        the string the copy action puts on the clipboard.
    alias
        The user alias, or ``''`` when none is set.
    kind
        Display label for the predicted surface kind, or ``—``.
    feature
        The feature that created the face (``NamedFace.created_by``).
    status
        ``FaceStatus`` value string: active / removed / interior.
    kind_reason
        Why the kind is unknown, straight from the kernel. Tooltip text.
    radius_mm
        Predicted cylinder radius in millimetres, or ``None``. Tangent
        mate-by-picking reads this instead of asking the author to type
        a number the kernel already knows.
    normal
        Outward direction of a predicted plane, or ``None``. From
        ``rows_from_part`` this is part-local; ``face_row_for_instance``
        stores the world direction (``instance.face().normal_world``)
        so Midplane can test antiparallel axis-aligned pairs.
    normal_local
        The same plane in the part frame (``Rᵀ · world``), or ``None``.
        Midplane emits the kernel's ``face('±A')`` letter from this.
    """

    identifier:  str
    alias:       str = ''
    kind:        str = UNKNOWN_KIND
    feature:     str = ''
    status:      str = 'active'
    kind_reason: str = ''
    radius_mm:    Optional[float] = None
    normal:       Optional[tuple[float, float, float]] = None
    normal_local: Optional[tuple[float, float, float]] = None

    @property
    def display_name(self) -> str:
        """Alias if set, else the identifier."""
        return self.alias or self.identifier

    @property
    def is_active(self) -> bool:
        return self.status == 'active'

    def matches(self, query: str) -> bool:
        """Case-insensitive substring match on the id and the alias.

        An empty or whitespace-only query matches everything.
        """
        q = query.strip().lower()
        if not q:
            return True
        return q in self.identifier.lower() or q in self.alias.lower()


# ── Building rows from a Part ─────────────────────────────────────────────────

def _normal_tuple(attrs) -> Optional[tuple[float, float, float]]:
    """``(nx, ny, nz)`` from a predicted plane, or ``None``."""
    raw = attrs.get('normal') if attrs else None
    if raw is None:
        return None
    try:
        return (float(raw[0]), float(raw[1]), float(raw[2]))
    except (TypeError, ValueError, IndexError):
        return None


def _face_prediction(face, part) -> tuple[
        str, str, Optional[float], Optional[tuple[float, float, float]]]:
    """``(display_label, reason, radius_mm, normal)`` for one ``NamedFace``.

    Never raises: a kernel that cannot predict this face's kind, or one
    that blows up trying, yields ``(UNKNOWN_KIND, <reason>, None, None)``.
    The panel is a read-only inspector; it must not be able to break a
    run. Radius is millimetres and only set for a predicted cylinder.
    ``normal`` is the outward direction of a predicted plane.
    """
    try:
        from kenforma.drawing.binding.expected import expected_attrs
        attrs = expected_attrs(face, part)
    except Exception as exc:                      # pragma: no cover - defensive
        return UNKNOWN_KIND, f'kind prediction failed: {exc}', None, None

    raw = attrs.get('kind', 'unknown')
    radius_mm = None
    if raw == 'cylinder':
        radius = attrs.get('radius')
        if radius is not None:
            try:
                value = float(radius)
            except (TypeError, ValueError):       # pragma: no cover - defensive
                value = 0.0
            if value > 0.0:
                radius_mm = value
    normal = _normal_tuple(attrs) if raw == 'plane' else None
    if raw in _KIND_LABELS:
        return _KIND_LABELS[raw], '', radius_mm, normal
    return (UNKNOWN_KIND,
            attrs.get('reason', '') or f'unpredicted kind {raw!r}',
            radius_mm, None)


def face_kind(face, part) -> tuple[str, str]:
    """Predict ``(display_label, reason)`` for one ``NamedFace``."""
    kind, reason, _radius, _normal = _face_prediction(face, part)
    return kind, reason


def rows_from_part(part) -> list[FaceRow]:
    """Build the full (unfiltered, unsorted) row list for a Part.

    Returns ``[]`` for ``None`` or for anything that does not expose the
    Phase D1 named-face API — an assembly result, for instance.
    """
    if part is None or not hasattr(part, 'all_named_faces'):
        return []
    try:
        faces = part.all_named_faces()
    except Exception:                             # pragma: no cover - defensive
        return []

    rows: list[FaceRow] = []
    for f in faces:
        kind, reason, radius_mm, normal = _face_prediction(f, part)
        status = getattr(f.status, 'value', str(f.status))
        rows.append(FaceRow(
            identifier  = f.identifier,
            alias       = f.alias or '',
            kind        = kind,
            feature     = f.created_by or '',
            status      = status,
            kind_reason = reason,
            radius_mm   = radius_mm,
            normal      = normal,
        ))
    return rows


def _xyz(raw) -> Optional[tuple[float, float, float]]:
    """Three floats from a kernel vector, or ``None``."""
    if raw is None:
        return None
    try:
        return (float(raw[0]), float(raw[1]), float(raw[2]))
    except (TypeError, ValueError, IndexError):
        return None


def face_row_for_instance(instance, identifier: str) -> Optional[FaceRow]:
    """The ``FaceRow`` for *identifier* on *instance*, world and local normals.

    Named faces come from :func:`rows_from_part`. Canonical ``+X`` etc.
    are synthesised from ``instance.face``. ``normal`` is world
    (``normal_world``); ``normal_local`` is the part-frame direction
    the kernel ``face('±A')`` uses. There is no ``R @ local`` fallback:
    the kernel path answers first.
    """
    part = getattr(instance, 'part', None)
    base = None
    for row in rows_from_part(part):
        if row.identifier == identifier:
            base = row
            break
    world = local = None
    face = getattr(instance, 'face', None)
    if callable(face):
        try:
            ref = face(identifier)
            world = _xyz(getattr(ref, 'normal_world', None))
            local = _xyz(getattr(ref, 'normal_local', None))
        except Exception:
            world = local = None
    if base is not None:
        if world is None and local is None:
            return base
        return replace(base, normal=world if world is not None else base.normal,
                       normal_local=local)
    if world is not None:
        return FaceRow(identifier, kind='planar',
                       normal=world, normal_local=local)
    return None


# ── Sorting ───────────────────────────────────────────────────────────────────

def _sort_key(column: str):
    """Return a key function for ``column``.

    Every key ends with the identifier so the order is total and stable
    across rebuilds. Unaliased rows sort after aliased ones when sorting
    by alias, rather than bunching empty strings at the top.
    """
    if column == 'alias':
        return lambda r: (r.alias == '', r.alias.lower(), r.identifier.lower())
    if column == 'kind':
        return lambda r: (r.kind == UNKNOWN_KIND, r.kind.lower(), r.identifier.lower())
    if column == 'feature':
        return lambda r: (r.feature.lower(), r.identifier.lower())
    if column == 'status':
        return lambda r: (r.status.lower(), r.identifier.lower())
    return lambda r: r.identifier.lower()


# ── The model ─────────────────────────────────────────────────────────────────

class NamedFaceModel:
    """Rows plus filter and sort state for the Named faces panel.

    Deliberately free of Qt: the panel calls ``load_part`` / ``clear``
    after each run, sets ``filter_text`` from its filter box, calls
    ``toggle_sort`` from header clicks, and renders ``visible_rows()``.
    """

    def __init__(self, sort_column: str = 'id', descending: bool = False):
        self._rows: list[FaceRow]  = []
        self._filter: str          = ''
        self._sort_column: str     = sort_column if sort_column in COLUMNS else 'id'
        self._descending: bool     = bool(descending)

    # ── Loading ───────────────────────────────────────────────────────────────

    def load_part(self, part) -> None:
        """Replace the rows with those of ``part``. Filter and sort persist."""
        self._rows = rows_from_part(part)

    def set_rows(self, rows) -> None:
        """Replace the rows directly. Used by tests and by callers that
        have already built ``FaceRow`` records."""
        self._rows = list(rows)

    def clear(self) -> None:
        """Drop every row. The filter text and sort order are kept so a
        failed run followed by a fix does not reset the author's view."""
        self._rows = []

    # ── Filter ────────────────────────────────────────────────────────────────

    @property
    def filter_text(self) -> str:
        return self._filter

    @filter_text.setter
    def filter_text(self, value: Optional[str]) -> None:
        self._filter = value or ''

    # ── Sort ──────────────────────────────────────────────────────────────────

    @property
    def sort_column(self) -> str:
        return self._sort_column

    @property
    def descending(self) -> bool:
        return self._descending

    def set_sort(self, column: str, descending: bool = False) -> None:
        """Sort by ``column``. Unknown column names are ignored."""
        if column not in COLUMNS:
            return
        self._sort_column = column
        self._descending  = bool(descending)

    def toggle_sort(self, column: str) -> None:
        """Header-click behaviour: a new column sorts ascending, the
        current column flips direction."""
        if column not in COLUMNS:
            return
        if column == self._sort_column:
            self._descending = not self._descending
        else:
            self._sort_column = column
            self._descending  = False

    # ── Reading ───────────────────────────────────────────────────────────────

    def all_rows(self) -> list[FaceRow]:
        """Every row, unfiltered, in sort order."""
        return sorted(self._rows, key=_sort_key(self._sort_column),
                      reverse=self._descending)

    def visible_rows(self) -> list[FaceRow]:
        """Rows passing the filter, in sort order. What the panel draws."""
        kept = [r for r in self._rows if r.matches(self._filter)]
        return sorted(kept, key=_sort_key(self._sort_column),
                      reverse=self._descending)

    def row_for_identifier(self, identifier: str) -> Optional[FaceRow]:
        for r in self._rows:
            if r.identifier == identifier:
                return r
        return None

    def summary(self) -> str:
        """One-line count for the panel header."""
        total   = len(self._rows)
        shown   = len(self.visible_rows())
        if total == 0:
            return 'no named faces'
        if shown == total:
            return f'{total} face{"s" if total != 1 else ""}'
        return f'{shown} of {total} faces'

    def __len__(self) -> int:
        return len(self._rows)
