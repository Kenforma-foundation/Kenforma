"""
kenforma.ui.clearance
=====================
Chrome for ``kenforma.analysis.analyze``. No Qt.

Distances stay millimetres in the kernel; this module converts them
to the document unit. Missing OCC is the kernel's error text, not a
guessed box gap. Read-only: transforms are not written.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from kenforma.analysis import (
    KIND_INTERFERENCE,
    AnalysisError,
    AnalysisUnavailableError,
    analyze,
)
from kenforma.analysis.contract import OCC_UNAVAILABLE
from kenforma.units import Q_, UnitSystem, mm

MODE_INTERFERENCE = 'interference'
MODE_CLEARANCE = 'clearance'

DOCK_TITLE = 'Interference / Clearance'

TITLE = 'Clearance'
TITLE_UNAVAILABLE = 'Clearance  ·  unavailable'
TITLE_NO_PAIRS = 'Clearance  ·  no pairs'
TITLE_ONE_PAIR = 'Clearance  ·  1 pair'
TITLE_N_PAIRS = 'Clearance  ·  {n} pairs'
TITLE_STALE = 'Clearance  ·  stale'
# #3715 (UXC MED): a pass narrowed to the selected instances says so.
SELECTION_SUFFIX = ' (selection)'
STALE_SUFFIX = '  ·  stale'

VERIFYING_TITLE = TITLE
VERIFYING_CAPTION = 'Checking clearance\u2026'
STALE_CAPTION = 'stale'

TOOLTIP_NO_VOLUME = 'no overlap volume'
NOTICE_ONE = 'Clearance: {listed}'
NOTICE_MANY = 'Clearance: {n} pairs — {listed}'
PAIR_LIST_ITEM = '{a} · {b} {distance}'
STATUS_PAIR = 'Clearance: {a} · {b}'
START_FAILED = '{kind} check failed: {exc}'

_LENGTH_NOISE_MM = 1e-7
_VOLUME_NOISE_MM3 = 1e-7


@dataclass(frozen=True)
class ClearanceRow:
    a: str
    b: str
    kind: str
    distance_mm: float
    distance_text: str
    volume_text: str
    contact_faces: tuple


@dataclass(frozen=True)
class ClearanceReport:
    pairs: tuple = ()
    unavailable: Optional[str] = None
    revision: int = 0
    length_unit: str = 'mm'
    selection: bool = False

    @property
    def has_pairs(self) -> bool:
        return bool(self.pairs)


def document_units(obj) -> UnitSystem:
    units = getattr(obj, 'units', None) or getattr(obj, '_units', None)
    return units if units is not None else UnitSystem('mm', 'degree')


def length_unit_name(units: Optional[UnitSystem] = None) -> str:
    length = getattr(units or UnitSystem('mm', 'degree'), 'length', None)
    return f'{length:~P}' if length is not None else 'mm'


def format_distance(distance_mm: float, length_unit: str = 'mm') -> str:
    qty = Q_(float(distance_mm), mm).to(length_unit)
    mag = _snap(float(qty.magnitude), _LENGTH_NOISE_MM)
    return f'{mag:.3f} {qty.units:~P}'


def format_volume(volume_mm3: float, length_unit: str = 'mm') -> str:
    qty = Q_(float(volume_mm3), mm ** 3).to(Q_(1, length_unit).units ** 3)
    mag = _snap(float(qty.magnitude), _VOLUME_NOISE_MM3)
    return f'{mag:.3f} {qty.units:~P}'


def live_instances(assembly) -> list:
    return [
        inst for inst in getattr(assembly, 'instances', ()) or ()
        if getattr(inst, 'part', None) is not None
        and not bool(getattr(inst, 'suppressed', False))
    ]


def should_run_clearance(*, dock_visible: bool, mode: str) -> bool:
    """True only when the dock is open and the combo is Clearance."""
    return bool(dock_visible) and mode == MODE_CLEARANCE


def analysis_scope(selected=(), *, from_pair_click: bool = False) -> tuple:
    """Names to pass to ``analyze``, or ``()`` for every live instance.

    A row click must not shrink the next pass. ``from_pair_click``
    is that click; the scope stays all instances.
    """
    if from_pair_click:
        return ()
    names = tuple(n for n in (selected or ()) if n)
    return names if len(names) >= 2 else ()


class OccWorkGate:
    """At most one OCC analysis job (clash pool or clearance thread).

    ``job`` is the token of the running start. ``release`` of any
    other token is ignored, so a stale report cannot free a newer
    job. ``start()`` that raises is shown and the slot is freed.
    """

    def __init__(self, on_error=None):
        self.busy: Optional[str] = None
        self.job: Optional[int] = None
        self.last_error: Optional[str] = None
        self._on_error = on_error
        self._pending: list = []
        self._seq = 0

    def request(self, name: str, start) -> Optional[int]:
        if self.busy is None or self.busy == name:
            return self._begin(name, start)
        self._pending = [(n, fn) for n, fn in self._pending if n != name]
        self._pending.append((name, start))
        return None

    def release(self, name: str, token: Optional[int] = None) -> None:
        if self.busy != name:
            return
        if token is not None and token != self.job:
            return
        self._advance(self.job)

    def drop_pending(self, name: str) -> None:
        self._pending = [(n, fn) for n, fn in self._pending if n != name]

    def _begin(self, name: str, start) -> Optional[int]:
        self._seq += 1
        token = self._seq
        self.busy = name
        self.job = token
        self.last_error = None
        try:
            start()
        except BaseException as exc:                   # noqa: BLE001
            self.last_error = START_FAILED.format(
                kind=name, exc=f'{type(exc).__name__}: {exc}')
            if self._on_error is not None:
                self._on_error(self.last_error)
            self._advance(token)
            return None
        return token

    def _advance(self, token: Optional[int]) -> None:
        if token is None or self.job != token:
            return
        self.busy = None
        self.job = None
        if not self._pending:
            return
        nxt, start = self._pending.pop(0)
        self._begin(nxt, start)


def bodies_for_analysis(assembly, selected: Optional[Sequence[str]] = None
                        ) -> list:
    live = live_instances(assembly)
    names = tuple(n for n in (selected or ()) if n)
    if len(names) < 2:
        return live
    wanted = set(names)
    chosen = [inst for inst in live if getattr(inst, 'name', None) in wanted]
    return chosen if len(chosen) >= 2 else live


def report_clearance(*bodies, names: Optional[Sequence[str]] = None,
                     selected: Optional[Sequence[str]] = None,
                     units: Optional[UnitSystem] = None,
                     revision: int = 0,
                     analyze_fn=None) -> ClearanceReport:
    """Ask ``analyze``. Selected names (2+) restrict the pair list."""
    items, labels, unit = _resolve_args(bodies, names, selected, units)
    length = length_unit_name(unit)
    scoped = _narrowed_to_selection(bodies, items)
    if len(items) < 2:
        return ClearanceReport(revision=int(revision), length_unit=length)
    query = analyze_fn if analyze_fn is not None else analyze
    try:
        kernel = query(*items, names=labels)
    except AnalysisUnavailableError as exc:
        return ClearanceReport(
            unavailable=_unavailable_sentence(exc),
            revision=int(revision),
            length_unit=length,
        )
    except AnalysisError as exc:
        return ClearanceReport(
            unavailable=str(exc),
            revision=int(revision),
            length_unit=length,
        )
    except Exception as exc:
        return ClearanceReport(
            unavailable=f'Clearance check failed: {exc}',
            revision=int(revision),
            length_unit=length,
        )
    pairs = tuple(sorted(
        getattr(kernel, 'pairs', ()) or (),
        key=_pair_sort_key,
    ))
    return ClearanceReport(
        pairs=pairs, revision=int(revision), length_unit=length,
        selection=scoped,
    )


def pair_rows(report: Optional[ClearanceReport]) -> list[ClearanceRow]:
    """Pairs the panel lists, smallest clearance first."""
    if report is None or not report.pairs:
        return []
    unit = report.length_unit or 'mm'
    rows = []
    ordered = sorted(report.pairs, key=_pair_sort_key)
    for pair in ordered:
        distance = float(pair.clearance.distance)
        volume = float(pair.interference.volume)
        volume_text = ''
        if pair.kind == KIND_INTERFERENCE or volume > 0.0:
            volume_text = format_volume(volume, unit)
        rows.append(ClearanceRow(
            a=_name(pair, 'a'),
            b=_name(pair, 'b'),
            kind=str(pair.kind),
            distance_mm=distance,
            distance_text=format_distance(distance, unit),
            volume_text=volume_text,
            contact_faces=tuple(pair.interference.contact_faces or ()),
        ))
    return rows


def panel_title(report: Optional[ClearanceReport], *, has_assembly: bool = True
                ) -> str:
    if not has_assembly or report is None:
        return TITLE
    if report.unavailable:
        return TITLE_UNAVAILABLE
    n = len(report.pairs)
    if n == 0:
        title = TITLE_NO_PAIRS
    elif n == 1:
        title = TITLE_ONE_PAIR
    else:
        title = TITLE_N_PAIRS.format(n=n)
    return title + SELECTION_SUFFIX if report.selection else title


def clearance_notice(report: Optional[ClearanceReport]) -> Optional[str]:
    if report is None:
        return None
    if report.unavailable:
        return report.unavailable
    rows = pair_rows(report)
    if not rows:
        return None
    listed = '; '.join(
        PAIR_LIST_ITEM.format(a=row.a, b=row.b, distance=row.distance_text)
        for row in rows
    )
    if len(rows) == 1:
        return NOTICE_ONE.format(listed=listed)
    return NOTICE_MANY.format(n=len(rows), listed=listed)


def _resolve_args(bodies, names, selected, units
                  ) -> Tuple[list, list[str], UnitSystem]:
    items = list(bodies)
    if len(items) == 1 and _is_assembly(items[0]):
        assembly = items[0]
        chosen = bodies_for_analysis(assembly, selected)
        labels = [str(getattr(inst, 'name', '') or f'body_{i}')
                  for i, inst in enumerate(chosen)]
        unit = units if units is not None else document_units(assembly)
        return chosen, labels, unit
    if len(items) == 1 and _is_body_sequence(items[0]):
        items = list(items[0])
    unit = units if units is not None else UnitSystem('mm', 'degree')
    if names is None:
        labels = [_default_name(item, index) for index, item in enumerate(items)]
    else:
        labels = [str(name) for name in names]
    return items, labels, unit


def _narrowed_to_selection(bodies, items) -> bool:
    """True when an assembly pass checks fewer than its live instances."""
    if len(bodies) != 1 or not _is_assembly(bodies[0]):
        return False
    return len(items) < len(live_instances(bodies[0]))


def _is_assembly(obj) -> bool:
    return (
        obj is not None
        and hasattr(obj, 'instances')
        and hasattr(obj, 'n_instances')
        and callable(getattr(obj, 'clashes', None))
    )


def _is_body_sequence(obj) -> bool:
    if isinstance(obj, (str, bytes)):
        return False
    if hasattr(obj, 'ShapeType') or hasattr(obj, 'named_faces'):
        return False
    return hasattr(obj, '__iter__')


def _default_name(item, index: int) -> str:
    name = getattr(item, 'name', None)
    if isinstance(name, str) and name.strip():
        return name.strip()
    return f'body_{index}'


def _pair_sort_key(pair) -> tuple:
    """Smallest clearance first; overlapping pairs by volume, largest first."""
    distance = float(pair.clearance.distance)
    volume = float(pair.interference.volume)
    return (distance, -volume, pair.a, pair.b)


def _name(pair, attr: str) -> str:
    value = getattr(pair, attr, None)
    if value is None:
        return '?'
    text = str(value)
    return text or '?'


def _snap(value: float, noise: float) -> float:
    if abs(value) < noise:
        return 0.0
    return value


def _unavailable_sentence(exc: BaseException) -> str:
    return str(exc).strip() or OCC_UNAVAILABLE
