"""
kenforma.hole
=============
Parametric hole sizes for ``Part.hole``.

This is the first Hole Wizard–class slice: one lookup that turns a
fastener **size** (``M8``, ``1/4-20``) into the diameters a CAD hole
needs, plus the thread spec when the hole is tapped. Geometry still
comes from the existing helpers — ``cut_extrude`` and ``thread_hole`` —
this module only names type / size / thread.

Clearance diameters are ISO 273 (fine / medium / coarse, metric) and
ASME B18.2.8 (close / normal / loose, UN). An omitted ``fit`` is
medium or normal, and that normal is the B18.2.8 minimum. Counterbore
figures are socket-head cap-screw pockets (ISO 4762 / ASME B18.3).
Countersink diameters are ~2× nominal at 90° (ISO) or 82° (UN).

The numbers live in :mod:`kenforma.hole_data`. This module is the
lookup. All linear fields on :class:`HoleSpec` are **inches**, matching
:mod:`kenforma.thread`. Convert with ``* 25.4`` or pint.
"""

from __future__ import annotations

import math
from typing import NamedTuple, Optional

from kenforma.hole_data import (
    ISO_CBORE_MM, ISO_CLEARANCE_MM, ISO_FITS, LEGACY_UN_MAJORS,
    METRIC_SIZES, UN_CBORE_IN, UN_CLEARANCE_IN, UN_FITS, UN_SIZES,
)
from kenforma.thread import ThreadSpec, thread_spec


HOLE_KINDS = ('simple', 'tapped', 'counterbore', 'countersink')
SLOT_HOLE_KINDS = ('slot', 'counterbore_slot', 'countersink_slot')
ADVANCED_HOLE_KIND = 'advanced'
HOLE_WIZARD_KINDS = HOLE_KINDS + SLOT_HOLE_KINDS + (ADVANCED_HOLE_KIND,)

#: Slot kinds share a chart row with the matching circular hole.
_SLOT_CHART_KIND = {
    'slot': 'simple',
    'counterbore_slot': 'counterbore',
    'countersink_slot': 'countersink',
}


class HoleSpec(NamedTuple):
    """Resolved hole chart row. Linear fields are inches."""

    size:              str           # canonical fastener size, e.g. 'M8' or '1/4'
    kind:              str           # one of HOLE_KINDS
    standard:          str           # 'ISO' | 'UN'
    fit:               str           # fine | medium | coarse | close | normal | loose | custom
    clearance_dia:     float         # through / simple bore (in)
    tap_drill:         Optional[float]  # tapped bore; None when not threaded
    counterbore_dia:   Optional[float]
    counterbore_depth: Optional[float]
    countersink_dia:   Optional[float]
    countersink_angle_deg: Optional[float]
    thread:            Optional[ThreadSpec]

    @property
    def clearance_dia_mm(self) -> float:
        return self.clearance_dia * 25.4

    @property
    def tap_drill_mm(self) -> Optional[float]:
        return None if self.tap_drill is None else self.tap_drill * 25.4

    @property
    def bore_dia(self) -> float:
        """Diameter the through / tap drill actually cuts."""
        if self.kind == 'tapped':
            if self.tap_drill is None:
                raise ValueError(f'{self.size} has no tap-drill diameter')
            return self.tap_drill
        return self.clearance_dia


def common_sizes(*, unit: str = 'mm', standard: Optional[str] = None
                 ) -> tuple[str, ...]:
    """Sizes the Hole Wizard lists.

    ``standard='ISO'`` is metric fastener sizes only.
    ``standard='ANSI'`` (or ``'UN'``) is UNC/UNF sizes only.
    With no standard, a millimetre file lists metric first and an
    inch file lists UN first — the mixed list older callers used.
    """
    token = (standard or '').strip().lower()
    if token in ('iso', 'metric'):
        return METRIC_SIZES
    if token in ('ansi', 'un', 'inch'):
        return UN_SIZES
    if unit in ('inch', 'in', 'ft'):
        return UN_SIZES + METRIC_SIZES
    return METRIC_SIZES + UN_SIZES


def default_size(*, unit: str = 'mm') -> str:
    """M8 in a millimetre file, 1/4-20 in an inch file."""
    return '1/4-20' if unit in ('inch', 'in', 'ft') else 'M8'


def countersink_cone(csk_dia: float, bore_dia: float,
                     angle_deg: float) -> tuple[float, float, float]:
    """``(depth, r_large, r_small)`` in the same unit as the diameters.

    Axial depth of the truncated cone is ``(D − d) / (2 tan(α/2))``.
    ISO flat-head sinks are 90°; UN are 82°.
    """
    half = math.radians((angle_deg or 90.0) / 2.0)
    tan_half = math.tan(half) if half > 1e-9 else 1.0
    depth = max((float(csk_dia) - float(bore_dia)) / (2.0 * tan_half), 0.0)
    return depth, float(csk_dia) / 2.0, float(bore_dia) / 2.0


def countersink_export_cone(params) -> tuple[float, float, float, float]:
    """``(r_large, r_small, depth, angle_deg)`` in SI from #656 stamps.

    Same numbers the viewport uses for ``sdf_frustum``. STEP must not
    fall back to the large-end cylinder that used to stand in: missing
    or degenerate stamps raise ``ValueError`` so the exporter can
    refuse with ``FeatureBuildError``.

    ``hole_role`` must be ``'countersink'``. The bore sibling carries
    the same cone fields but stays a cylinder.
    """
    params = params or {}
    if params.get('hole_role') != 'countersink':
        raise ValueError(
            "STEP countersink cone requires hole_role='countersink'."
        )
    csk_dia = params.get('hole_countersink_dia_si')
    bore_si = params.get('hole_diameter_si')
    angle = params.get('hole_countersink_angle_deg')
    if csk_dia is None or bore_si is None or angle is None:
        raise ValueError(
            "countersink cut is missing #656 cone stamps "
            "(hole_countersink_dia_si / hole_diameter_si / "
            "hole_countersink_angle_deg); refusing the large-end "
            "cylinder that used to stand in."
        )
    r_large = float(csk_dia) * 0.5
    r_small = float(bore_si) * 0.5
    depth = params.get('hole_countersink_depth_si')
    if depth is None:
        depth, _, _ = countersink_cone(
            float(csk_dia), float(bore_si), float(angle))
    else:
        depth = float(depth)
    if depth <= 1e-12 or r_large <= r_small + 1e-12:
        raise ValueError(
            "countersink stamps do not make a truncated cone "
            f"(r_large={r_large}, r_small={r_small}, depth={depth})."
        )
    return r_large, r_small, depth, float(angle)


def hole_chart_note(kind: str, size: str, *, unit: str = 'mm',
                    fit: Optional[str] = None) -> str:
    """One-line chart readout for the Hole Wizard form.

    Empty when ``size`` is not on the chart. Not a second model — the
    same :func:`hole_spec` row ``Part.hole`` uses. ``fit`` selects the
    clearance the note prints.
    """
    kind = (kind or 'simple').strip().lower()
    try:
        row = hole_spec(size, kind=kind, fit=fit)
    except ValueError:
        return ''
    metric = unit not in ('inch', 'in', 'ft')
    u = 'mm' if metric else 'in'

    def _len(inches: float) -> str:
        value = inches * 25.4 if metric else inches
        text = f'{value:.3f}'.rstrip('0').rstrip('.')
        return f'{text} {u}'

    if kind == 'countersink' and row.countersink_dia is not None:
        return (
            f"Sink {_len(row.countersink_dia)} × "
            f"{row.countersink_angle_deg:g}°"
        )
    if kind == 'counterbore' and row.counterbore_dia is not None:
        return (
            f"Pocket {_len(row.counterbore_dia)} × "
            f"{_len(row.counterbore_depth)}"
        )
    if kind == 'tapped' and row.thread is not None:
        return f"Tap {row.thread.name}"
    return f"Clearance {_len(row.clearance_dia)}"


def hole_spec(size: str, kind: str = 'simple',
              thread: Optional[str] = None, *,
              fit: Optional[str] = None) -> HoleSpec:
    """Resolve ``size`` / ``kind`` / ``fit`` to a chart row.

    ``size`` is a fastener designation (``M8``, ``M8x1.25``, ``1/4-20``,
    ``#10-24``). ``thread`` overrides the implied thread for a tapped
    hole. ``fit`` is fine / medium / coarse on ISO and close / normal /
    loose on UN. Omitted fit is medium or normal. ``fit`` is not part
    of the feature name.

    Raises
    ------
    ValueError
        Unknown kind, a size that is not on the clearance chart, a
        fit from the other standard, ``fit=`` on a tapped hole, or
        ``fit='custom'`` on a chart size.
    """
    kind = (kind or 'simple').strip().lower()
    chart_kind = _SLOT_CHART_KIND.get(kind, kind)
    if chart_kind not in HOLE_KINDS:
        offered = HOLE_KINDS + SLOT_HOLE_KINDS
        raise ValueError(
            f"Unknown hole kind {kind!r}. Use {', '.join(offered)}."
        )
    # A blank fit is omitted, on a tap and on a Quantity size as well
    # as on a chart clearance hole.
    if fit is not None and str(fit).strip() == '':
        fit = None
    if fit is not None and str(fit).strip().lower() == 'custom':
        raise ValueError(
            "fit='custom' is only valid on a Quantity size=, "
            "not a chart size."
        )
    if chart_kind == 'tapped' and fit is not None:
        raise ValueError(
            "fit= is only valid for simple, counterbore, and "
            "countersink. A tapped hole has no clearance class."
        )

    parsed = _parse_size(size, fit=None if chart_kind == 'tapped' else fit)
    thread_obj = parsed.thread
    if thread:
        thread_obj = thread_spec(thread)
    elif chart_kind == 'tapped' and thread_obj is None:
        raise ValueError(
            f"hole(kind='tapped') needs a thread spec; {size!r} does not "
            f"name one. Pass size='M8' / '1/4-20' or thread='M8x1.25'."
        )

    clearance = parsed.clearance_dia
    tap = thread_obj.tap_drill if thread_obj is not None else None
    cb_dia = cb_depth = csk_dia = csk_ang = None
    if chart_kind == 'counterbore':
        cb_dia, cb_depth = parsed.counterbore
        if cb_dia is None or cb_depth is None:
            raise ValueError(
                f'{parsed.size} has no counterbore on the chart.'
            )
    if chart_kind == 'countersink':
        csk_dia = parsed.countersink_dia
        csk_ang = parsed.countersink_angle_deg

    return HoleSpec(
        size=parsed.size,
        kind=kind,
        standard=parsed.standard,
        fit=parsed.fit,
        clearance_dia=clearance,
        tap_drill=tap,
        counterbore_dia=cb_dia,
        counterbore_depth=cb_depth,
        countersink_dia=csk_dia,
        countersink_angle_deg=csk_ang,
        thread=thread_obj,
    )


# ── size parser ───────────────────────────────────────────────────────────────

class _ParsedSize(NamedTuple):
    size: str
    standard: str
    fit: str
    clearance_dia: float
    counterbore: tuple[Optional[float], Optional[float]]
    countersink_dia: float
    countersink_angle_deg: float
    thread: Optional[ThreadSpec]


def _parse_size(size: str, *, fit: Optional[str] = None) -> _ParsedSize:
    raw = (size or '').strip()
    if not raw:
        raise ValueError('hole size is empty')

    try:
        t = thread_spec(raw)
    except ValueError:
        t = None

    if t is not None and t.standard == 'ISO':
        major_mm = round(t.major_mm, 6)
        return _iso_row(_iso_size_name(t), major_mm, t, fit=fit)
    if t is not None and t.standard == 'UN':
        return _un_row(_un_size_name(t), t.major_dia, t, fit=fit)

    # Bare metric "M8" is already a thread_spec. Bare fractional "1/4"
    # is not — look it up as a UN major.
    if raw.upper().startswith('M'):
        raise ValueError(
            f'{raw!r} is not a known metric fastener size on the '
            f'ISO 273 chart.'
        )
    major_in = _un_major_inches(raw)
    return _un_row(_un_bare_name(raw), major_in, None, fit=fit)


def _iso_size_name(t: ThreadSpec) -> str:
    """``M8x1.25`` coarse → ``M8``; a fine pitch keeps the full name."""
    name = t.name
    if 'x' in name.lower():
        # thread_spec already drops the coarse pitch, so an 'x' is fine.
        return name
    return name


def _un_size_name(t: ThreadSpec) -> str:
    """``1/4-20`` → ``1/4``; ``#10-24`` → ``#10``."""
    name = t.name
    if name.startswith('#'):
        return '#' + name.split('-', 1)[0].lstrip('#')
    return name.rsplit('-', 1)[0]


def _un_bare_name(raw: str) -> str:
    text = raw.strip()
    if text.startswith('#'):
        return '#' + text.lstrip('#').split('-', 1)[0]
    return text.split('-', 1)[0]


def _normalize_fit(fit: Optional[str], standard: str) -> str:
    """Omitted fit is medium (ISO) or normal (UN)."""
    classes = ISO_FITS if standard == 'ISO' else UN_FITS
    if fit is None or str(fit).strip() == '':
        return classes[1]
    token = str(fit).strip().lower()
    if token not in classes:
        raise ValueError(
            f"Unknown fit {fit!r} for {standard}. "
            f"Use {', '.join(classes)}."
        )
    return token


def _iso_row(size: str, major_mm: float, thread: Optional[ThreadSpec],
             *, fit: Optional[str] = None) -> _ParsedSize:
    if major_mm not in ISO_CLEARANCE_MM:
        raise ValueError(
            f'M{major_mm:g} is not on the ISO 273 chart. '
            f'Known: {sorted(ISO_CLEARANCE_MM)}'
        )
    chosen = _normalize_fit(fit, 'ISO')
    clearance_mm = ISO_CLEARANCE_MM[major_mm][ISO_FITS.index(chosen)]
    clearance_in = clearance_mm / 25.4
    cb = ISO_CBORE_MM.get(major_mm)
    cb_in = (
        (cb[0] / 25.4, cb[1] / 25.4) if cb is not None else (None, None)
    )
    return _ParsedSize(
        size=size,
        standard='ISO',
        fit=chosen,
        clearance_dia=clearance_in,
        counterbore=cb_in,
        countersink_dia=(2.0 * major_mm) / 25.4,
        countersink_angle_deg=90.0,
        thread=thread,
    )


def _un_row(size: str, major_in: float, thread: Optional[ThreadSpec],
            *, fit: Optional[str] = None) -> _ParsedSize:
    key = _nearest_un_key(major_in)
    if key is None:
        raise ValueError(
            f'{size!r} ({major_in:g} in) is not on the ASME B18.2.8 chart.'
        )
    chosen = _normalize_fit(fit, 'UN')
    cell = UN_CLEARANCE_IN[key][UN_FITS.index(chosen)]
    if cell is None or key in LEGACY_UN_MAJORS and chosen != 'normal':
        raise ValueError(
            f'{size} is kenforma legacy, no B18.2.8 row. '
            f"fit={chosen!r} is not defined. Use normal."
        )
    cb = UN_CBORE_IN.get(key, (None, None))
    return _ParsedSize(
        size=size,
        standard='UN',
        fit=chosen,
        clearance_dia=cell,
        counterbore=cb,
        countersink_dia=2.0 * major_in,
        countersink_angle_deg=82.0,
        thread=thread,
    )


def _nearest_un_key(major_in: float) -> Optional[float]:
    for key in UN_CLEARANCE_IN:
        if abs(key - major_in) < 1e-4:
            return key
    return None


def _un_major_inches(raw: str) -> float:
    """``1/4``, ``#10``, ``#10-24`` → inches. Raises ValueError if not UN."""
    text = raw.strip()
    if text.startswith('#'):
        try:
            n = int(text.lstrip('#').split('-', 1)[0])
        except ValueError as exc:
            raise ValueError(f'{raw!r} is not a UN number size') from exc
        # ASME B1.1: #n major = 0.060 + n * 0.013
        return 0.060 + n * 0.013
    # Drop a trailing TPI if someone wrote 1/4-20 as a size we already
    # failed to parse as a thread (should not happen).
    bare = text.split('-', 1)[0]
    if '/' in bare:
        num, den = bare.split('/', 1)
        return float(num) / float(den)
    try:
        return float(bare)
    except ValueError as exc:
        raise ValueError(
            f'{raw!r} is not a fastener size (try M8 or 1/4-20).'
        ) from exc
