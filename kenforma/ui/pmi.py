"""
kenforma.ui.pmi
===============
What the chrome says about D7 geometric tolerances *and* the
dimensions-only dataset.

No Qt import: given a ``Part`` and/or a ``Drawing``, this lists the
same ``Part.tolerances`` table STEP 4e writes (#559 / #580) and the
``Part.dimensions`` table the Document consume now reads, then
joins both to the annotations on the sheet. The dock only renders
what it is handed.

Why this exists
---------------
#693 listed geometric tolerances. #703 added size/location
dimensions on the same inspector — denser sheet consume, not
a 3D viewer and not a claim that D7 is done. A declared
plus-minus band now rides the zone column. Presentation
plane + text point live on the part / STEP writer; the first
3D viewer slice is ``geometry/presentation_view``. This dock
still lists the semantic tables.

What this is not
----------------
* A 3D annotation viewer. That consume is
  ``geometry/presentation_view`` (leaders + filled arrows +
  labels on the SDF overlay). This module only lists the
  semantic tables.
* A STEP writer. ``export_step(..., pmi=True)`` writes this table
  beside GeomTolerance; this module only lists it.
* A writer that mutates the part. Selecting a row copies a snippet.
* Binary DWG / ODA. KF1DWG already shipped; this wave does not
  reopen it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


#: Column keys, in display order. The panel builds its header from this.
COLUMNS: tuple[str, ...] = ('face', 'characteristic', 'zone', 'datums', 'on')

#: Human-readable header text per column key.
COLUMN_TITLES: dict[str, str] = {
    'face':            'Face',
    'characteristic':  'Characteristic',
    'zone':            'Zone',
    'datums':          'Datums',
    'on':              'On',
}

#: Where the requirement lives. ``both`` is a sheet view of a part
#: declaration — the D7 Q2 end state. ``part`` is declared and not
#: drawn. ``sheet`` is an inline frame on a part that has done no
#: MBD, or an invented frame #580 already skips.
COVERAGE_PART = 'part'
COVERAGE_SHEET = 'sheet'
COVERAGE_BOTH = 'both'


@dataclass(frozen=True)
class PmiRow:
    """One line in the PMI inspector.

    ``snippet`` is what Insert at cursor / double-click copy put in
    the editor — a ``FeatureControlFrame.of`` call when the part
    declares the tolerance, or the frame's ASCII ``as_text`` when
    the requirement lives only on the sheet.
    """

    face_id:        str
    characteristic: str
    zone:           str
    datums:         str
    coverage:       str
    snippet:        str = ''
    frame_text:     str = ''
    row_kind:       str = 'tolerance'

    def matches(self, query: str) -> bool:
        """Case-insensitive substring match across the visible columns."""
        q = query.strip().lower()
        if not q:
            return True
        haystack = ' '.join((
            self.face_id, self.characteristic, self.zone,
            self.datums, self.coverage, self.frame_text,
        )).lower()
        return q in haystack


def _characteristic_name(obj) -> str:
    value = getattr(obj, 'characteristic', None)
    return str(getattr(value, 'name', value) or '')


def _zone_text(obj) -> str:
    zone = getattr(obj, 'zone', None)
    if zone is None:
        return ''
    as_text = getattr(zone, 'as_text', None)
    if callable(as_text):
        return as_text(ascii_only=True)
    return str(zone)


def _datums_text(obj) -> str:
    parts = []
    for datum in getattr(obj, 'datums', ()) or ():
        as_text = getattr(datum, 'as_text', None)
        if callable(as_text):
            parts.append(as_text(ascii_only=True))
        else:
            letter = getattr(datum, 'letter', datum)
            parts.append(str(letter))
    return ' '.join(parts)


def _face_id_of(obj) -> str:
    face_id = getattr(obj, 'face_id', None)
    if face_id:
        return str(face_id)
    from kenforma.drawing.annotation.gdt import _face_id_of_anchor
    return _face_id_of_anchor(getattr(obj, 'applies_to', None)) or ''


def _frame_text(obj) -> str:
    as_text = getattr(obj, 'as_text', None)
    if callable(as_text):
        return as_text(ascii_only=True)
    name = _characteristic_name(obj)
    zone = _zone_text(obj)
    datums = _datums_text(obj)
    cells = [name, zone] + (datums.split() if datums else [])
    return '|' + '|'.join(cells) + '|'


def of_snippet(face_id: str, characteristic: str) -> str:
    """The ``FeatureControlFrame.of`` call an author pastes into a sheet.

    Characteristic is always named so a face with two tolerances
    cannot silently pick the wrong one — the same refusal
    ``FeatureControlFrame.of`` already makes when the second
    argument is omitted.
    """
    if not face_id:
        return ''
    if not characteristic:
        return f"FeatureControlFrame.of(part.named_face({face_id!r}))"
    return (
        f"FeatureControlFrame.of(part.named_face({face_id!r}), "
        f"Characteristic.{characteristic})"
    )


def _row_from_declared(tolerance, coverage: str) -> PmiRow:
    face_id = _face_id_of(tolerance)
    name = _characteristic_name(tolerance)
    return PmiRow(
        face_id=face_id,
        characteristic=name,
        zone=_zone_text(tolerance),
        datums=_datums_text(tolerance),
        coverage=coverage,
        snippet=of_snippet(face_id, name),
        frame_text=_frame_text(tolerance),
    )


def _row_from_frame(frame) -> PmiRow:
    from kenforma.drawing.annotation.gdt import _frame_segments

    # A composite is two segments; the inspector lists each so a
    # pattern's upper/lower zones cannot collapse into one row.
    segments = _frame_segments(frame)
    if len(segments) != 1:
        raise ValueError('use rows_from_frame for composites')
    segment = segments[0]
    face_id = _face_id_of(frame) or _face_id_of(segment)
    name = _characteristic_name(segment)
    return PmiRow(
        face_id=face_id,
        characteristic=name,
        zone=_zone_text(segment),
        datums=_datums_text(segment),
        coverage=COVERAGE_SHEET,
        snippet=_frame_text(segment),
        frame_text=_frame_text(segment),
    )


def _rows_from_frame(frame) -> list[PmiRow]:
    from kenforma.drawing.annotation.gdt import _frame_segments

    segments = _frame_segments(frame)
    if len(segments) == 1:
        return [_row_from_frame(frame)]
    rows = []
    for segment in segments:
        face_id = _face_id_of(frame) or _face_id_of(segment)
        name = _characteristic_name(segment)
        rows.append(PmiRow(
            face_id=face_id,
            characteristic=name,
            zone=_zone_text(segment),
            datums=_datums_text(segment),
            coverage=COVERAGE_SHEET,
            snippet=_frame_text(segment),
            frame_text=_frame_text(segment),
        ))
    return rows


def _nominal_text(dimension) -> str:
    value = getattr(dimension, 'nominal', None)
    band = getattr(dimension, 'plus_minus', None)
    suffix = ''
    if band is not None:
        render = getattr(band, 'render_suffix', None)
        if callable(render):
            try:
                suffix = ' ' + render(
                    float(value or 0.0), ascii_only=True)
            except TypeError:
                suffix = ' ' + render(float(value or 0.0))
    if value is None:
        return suffix.strip()
    return f'{float(value):.3f}{suffix}'


def _row_from_dimension(dimension, coverage: str) -> PmiRow:
    from kenforma.geometry.dimension import dimension_snippet

    faces = tuple(getattr(dimension, 'face_ids', ()) or ())
    kind = getattr(dimension, 'kind', None)
    name = str(getattr(kind, 'name', kind) or '')
    return PmiRow(
        face_id='–'.join(faces),
        characteristic=name,
        zone=_nominal_text(dimension),
        datums='',
        coverage=coverage,
        snippet=dimension_snippet(dimension) if faces else '',
        frame_text=str(dimension),
        row_kind='dimension',
    )


def _row_from_sheet_dimension(annotation) -> PmiRow:
    from kenforma.geometry.dimension import (
        dimension_face_ids, dimension_kind_of,
    )

    kind = dimension_kind_of(annotation)
    name = kind.name if kind is not None else type(annotation).__name__
    faces = dimension_face_ids(annotation)
    text = '|' + '|'.join([name] + list(faces)) + '|'
    return PmiRow(
        face_id='–'.join(faces),
        characteristic=name,
        zone='',
        datums='',
        coverage=COVERAGE_SHEET,
        snippet=text,
        frame_text=text,
        row_kind='dimension',
    )


def rows_from_part(part) -> list[PmiRow]:
    """Every geometric tolerance and declared dimension on ``part``.

    Empty for ``None`` or a part that has done no MBD. Tolerances
    first so an inspector that only had #693 still reads the same
    prefix. Dimensions are the new table, not invented from
    geometry.
    """
    if part is None:
        return []
    table = getattr(part, 'tolerances', None) or ()
    rows = [_row_from_declared(tolerance, COVERAGE_PART) for tolerance in table]
    dims = getattr(part, 'dimensions', None) or ()
    rows.extend(_row_from_dimension(dimension, COVERAGE_PART) for dimension in dims)
    return rows


def rows_from_drawing(drawing) -> list[PmiRow]:
    """Join declared tolerances *and* dimensions to the sheet.

    * ``both`` — a declaration the sheet draws.
    * ``part`` — a declaration with no matching annotation.
    * ``sheet`` — a sheet-only frame or dimension.

    Tolerances first, then dimensions. Empty when the drawing is
    ``None``. Prefers the drawing's own consume methods so the
    chrome cannot grow a second table.
    """
    if drawing is None:
        return []
    reader = getattr(drawing, 'declared_tolerances', None)
    declared = tuple(reader() if callable(reader) else ())
    shown_fn = getattr(drawing, 'shown_tolerances', None)
    shown = tuple(shown_fn() if callable(shown_fn) else ())
    shown_ids = {id(tolerance) for tolerance in shown}

    rows: list[PmiRow] = []
    for tolerance in declared:
        coverage = (
            COVERAGE_BOTH if id(tolerance) in shown_ids else COVERAGE_PART
        )
        rows.append(_row_from_declared(tolerance, coverage))

    only_fn = getattr(drawing, 'sheet_only_frames', None)
    only = tuple(only_fn() if callable(only_fn) else ())
    for frame in only:
        rows.extend(_rows_from_frame(frame))

    dim_reader = getattr(drawing, 'declared_dimensions', None)
    dim_declared = tuple(dim_reader() if callable(dim_reader) else ())
    dim_shown_fn = getattr(drawing, 'shown_dimensions', None)
    dim_shown = tuple(dim_shown_fn() if callable(dim_shown_fn) else ())
    dim_shown_ids = {id(dimension) for dimension in dim_shown}
    for dimension in dim_declared:
        coverage = (
            COVERAGE_BOTH if id(dimension) in dim_shown_ids else COVERAGE_PART
        )
        rows.append(_row_from_dimension(dimension, coverage))

    dim_only_fn = getattr(drawing, 'sheet_only_dimensions', None)
    dim_only = tuple(dim_only_fn() if callable(dim_only_fn) else ())
    for annotation in dim_only:
        rows.append(_row_from_sheet_dimension(annotation))
    return rows


def rows_from_run(part=None, drawing=None) -> list[PmiRow]:
    """What one RunResult can show.

    A ``.kendraw`` prefers the drawing: that is the consume that
    already knows the part table *and* the sheet frames. A part run
    with no drawing lists ``Part.tolerances`` as coverage ``part``.
    """
    if drawing is not None:
        return rows_from_drawing(drawing)
    return rows_from_part(part)


def _sort_key(column: str):
    if column == 'characteristic':
        return lambda r: (r.characteristic.lower(), r.face_id.lower())
    if column == 'zone':
        return lambda r: (r.zone.lower(), r.face_id.lower())
    if column == 'datums':
        return lambda r: (r.datums == '', r.datums.lower(), r.face_id.lower())
    if column == 'on':
        return lambda r: (r.coverage.lower(), r.face_id.lower())
    return lambda r: (r.face_id.lower(), r.characteristic.lower())


class PmiModel:
    """Rows plus filter and sort state for the PMI panel.

    Deliberately free of Qt: the panel calls ``load`` after each run,
    sets ``filter_text`` from its filter box, calls ``toggle_sort``
    from header clicks, and renders ``visible_rows()``.
    """

    def __init__(self, sort_column: str = 'face', descending: bool = False):
        self._rows: list[PmiRow] = []
        self._filter: str = ''
        self._sort_column: str = (
            sort_column if sort_column in COLUMNS else 'face')
        self._descending: bool = bool(descending)

    def load(self, part=None, drawing=None) -> None:
        """Replace the rows from a run. Filter and sort persist."""
        self._rows = rows_from_run(part=part, drawing=drawing)

    def set_rows(self, rows) -> None:
        self._rows = list(rows)

    def clear(self) -> None:
        self._rows = []

    @property
    def filter_text(self) -> str:
        return self._filter

    @filter_text.setter
    def filter_text(self, value: Optional[str]) -> None:
        self._filter = value or ''

    @property
    def sort_column(self) -> str:
        return self._sort_column

    @property
    def descending(self) -> bool:
        return self._descending

    def set_sort(self, column: str, descending: bool = False) -> None:
        if column not in COLUMNS:
            return
        self._sort_column = column
        self._descending = bool(descending)

    def toggle_sort(self, column: str) -> None:
        if column not in COLUMNS:
            return
        if column == self._sort_column:
            self._descending = not self._descending
        else:
            self._sort_column = column
            self._descending = False

    def all_rows(self) -> list[PmiRow]:
        return sorted(
            self._rows, key=_sort_key(self._sort_column),
            reverse=self._descending)

    def visible_rows(self) -> list[PmiRow]:
        kept = [r for r in self._rows if r.matches(self._filter)]
        return sorted(
            kept, key=_sort_key(self._sort_column),
            reverse=self._descending)

    def row_for_face(self, face_id: str) -> Optional[PmiRow]:
        for row in self._rows:
            if row.face_id == face_id:
                return row
        return None

    def summary(self) -> str:
        total = len(self._rows)
        shown = len(self.visible_rows())
        if total == 0:
            return 'no PMI'
        if shown == total:
            return f'{total} callout{"s" if total != 1 else ""}'
        return f'{shown} of {total} callouts'

    def __len__(self) -> int:
        return len(self._rows)
