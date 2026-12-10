"""
kenforma.ui.product_stl_export
==============================
Ctrl+K Export STL… — settings spec, parsing, export call, result text.

No Qt. The dialog is :mod:`kenforma.ui.product_stl_export_dialog`.
Discovery and ``bind(window)`` import no dialog, construct no widgets,
and do not call ``export_stl``. The trigger imports the dialog on
activation. ``allow_itar`` is never passed; the exporter's ITAR gate
stays authoritative.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

from kenforma.export import (
    ExportError,
    ExportUnavailableError,
    ITARViolationError,
    export_stl,
)
from kenforma.export.stl import DEFAULT_ANGULAR_DEFLECTION_RAD
from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    decimal_comma_pointed,
    normalize_numeric_text,
)
from kenforma.ui.export_path import export_written_message
from kenforma.ui.product_extrude_conditions import parse_finite


KEY_EXPORT_STL = 'export_stl'
TITLE_EXPORT_STL = 'Export STL…'
STL_KEYWORDS = ('stl', 'export', 'mesh', '3d print', 'itar')
STL_GROUP = 'Export'
STL_CONTEXTS = frozenset(('part', 'assembly'))

NOTHING_TO_EXPORT = 'Nothing to export yet. Run the part first.'

FORMAT_BINARY = 'Binary'
FORMAT_ASCII = 'ASCII'
RESOLUTION_AUTOMATIC = 'Automatic (0.1% of model size)'
RESOLUTION_CUSTOM = 'Custom'
LINEAR_FIELD_LABEL = 'Linear deflection (mm)'
ANGULAR_FIELD_LABEL = 'Angular deflection (degrees)'
UNITS_NOTE = 'STL stores no unit. Kenforma writes millimetres.'
DEFLECTION_TOOLTIP = (
    'Largest gap between the true surface and the triangles. '
    'Smaller is smoother and makes a larger file.'
)
LINEAR_INVALID = 'Linear deflection must be a positive number in mm.'
LINEAR_MIN_MM = 0.001
LINEAR_TOO_SMALL = 'Linear deflection must be at least 0.001 mm.'
ANGULAR_INVALID = (
    'Angular deflection must be a positive number of degrees, at most 180.'
)
ANGULAR_MIN_DEG = 0.5
ANGULAR_TOO_SMALL = (
    'Angular deflection must be at least 0.5 degrees.'
)
CUSTOM_BLANK_DEFLECTION = 'Deflection — mm (enter a value)'
MISSING_FILE_BODY = 'STL export did not write a usable file at {path}.'

CHOOSER_TITLE = 'Export STL'
CHOOSER_SUFFIX = '.stl'
CHOOSER_FILTERS = 'STL Files (*.stl);;All Files (*)'

TITLE_COMPLETE = 'Export Complete'
TITLE_ITAR = 'Export Refused — Export Controlled'
TITLE_UNAVAILABLE = 'Export Unavailable'
TITLE_FAILED = 'Export Failed'

DEFAULT_ANGULAR_DEG = round(
    math.degrees(DEFAULT_ANGULAR_DEFLECTION_RAD), 1)

EXPORT_LABEL = 'Export…'
CANCEL_LABEL = 'Cancel'

KIND_OK = 'ok'
KIND_ITAR = 'itar'
KIND_UNAVAILABLE = 'unavailable'
KIND_FAILED = 'failed'


@dataclass(frozen=True)
class StlExportSettings:
    """Parsed tessellation settings for one Export STL… attempt."""

    binary: bool
    custom: bool
    linear_mm: float | None
    angular_deg: float


@dataclass(frozen=True)
class StlExportOutcome:
    """UI-facing result of one export attempt. Success is ``kind == ok``."""

    kind: str
    title: str
    text: str
    result: object = None


def stl_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NOTHING_TO_EXPORT
    getter = getattr(window, '_export_step_target', None)
    if not callable(getter) or getter() is None:
        return NOTHING_TO_EXPORT
    return ''


def stl_command_enabled(window) -> bool:
    return not stl_disabled_reason(window)


def bind_stl_export(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_stl_export_dialog import open_stl_export_dialog
        open_stl_export_dialog(window)
    return _run


def _parse_positive_deflection(text) -> tuple[float | None, str | None]:
    """Positive finite number, a decimal-comma hint, or a generic miss."""
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    value = parse_finite(raw, positive=True)
    if value is not None:
        return value, None
    pointed = decimal_comma_pointed(raw)
    if pointed is not None and parse_finite(pointed, positive=True) is not None:
        return None, decimal_comma_hint(original)
    return None, None


def parse_linear_text(text: str, *, custom: bool
                      ) -> tuple[float | None, str | None]:
    """Linear millimetres, or ``(None, None)`` when Automatic."""
    if not custom:
        return None, None
    value, hint = _parse_positive_deflection(text)
    if hint is not None:
        return None, hint
    if value is None:
        return None, LINEAR_INVALID
    if value < LINEAR_MIN_MM:
        return None, LINEAR_TOO_SMALL
    return value, None


def parse_angular_text(text: str) -> tuple[float | None, str | None]:
    """Angular degrees in ``[ANGULAR_MIN_DEG, 180]``."""
    value, hint = _parse_positive_deflection(text)
    if hint is not None:
        return None, hint
    if value is None or value > 180.0:
        return None, ANGULAR_INVALID
    if value < ANGULAR_MIN_DEG:
        return None, ANGULAR_TOO_SMALL
    return value, None


def parse_export_settings(
    *,
    binary: bool,
    custom: bool,
    linear_text: str,
    angular_text: str,
) -> tuple[StlExportSettings | None, str | None, str | None]:
    """Return ``(settings, error, focus_field)``. Focus is ``linear`` / ``angular``."""
    linear, error = parse_linear_text(linear_text, custom=custom)
    if error:
        return None, error, 'linear'
    angular, error = parse_angular_text(angular_text)
    if error:
        return None, error, 'angular'
    return StlExportSettings(
        binary=binary,
        custom=custom,
        linear_mm=linear,
        angular_deg=angular,
    ), None, None


def _is_assembly(model) -> bool:
    return (
        hasattr(model, 'instances')
        and hasattr(model, 'n_instances')
        and not hasattr(model, '_features')
    )


def format_scope(target) -> str:
    name = str(getattr(target, 'name', None) or 'part')
    kind = 'Assembly' if _is_assembly(target) else 'Part'
    return f'{kind} {name}'


def format_summary(
    target,
    *,
    binary: bool,
    custom: bool,
    linear_text: str,
    angular_text: str,
) -> str:
    """Live preview: scope, format, and settings. No triangle count."""
    scope = format_scope(target)
    fmt = FORMAT_BINARY if binary else FORMAT_ASCII
    if custom:
        d = (linear_text or '').strip()
        a = (angular_text or '').strip()
        if not d:
            res = CUSTOM_BLANK_DEFLECTION
        else:
            res = f'Deflection {d} mm, {a}°'
    else:
        res = 'Automatic deflection'
    return f'{scope} · {fmt} · {res}'


def call_export_stl(target, path, settings: StlExportSettings):
    """Call the shipped ``export_stl``. Never passes ``allow_itar``."""
    deflection = settings.linear_mm if settings.custom else None
    angular = math.radians(settings.angular_deg)
    return export_stl(
        target,
        path,
        deflection=deflection,
        angular_deflection=angular,
        binary=settings.binary,
    )


def export_wrote_usable_file(path) -> bool:
    """True when ``path`` exists on disk as a non-empty file."""
    if path is None:
        return False
    out = Path(path)
    try:
        return out.is_file() and out.stat().st_size > 0
    except OSError:
        return False


def missing_file_message(path) -> str:
    return MISSING_FILE_BODY.format(path=Path(path))


def success_message(result) -> str:
    written = export_written_message(result.path, result.file_size_bytes)
    return (
        f'{written}\n{result.n_triangles:,} triangles, '
        f'{result.n_solids} solid(s), millimetres'
    )


def attempt_stl_export(target, path, settings: StlExportSettings
                       ) -> StlExportOutcome:
    """Run ``export_stl`` and classify the outcome. Does not claim a miss."""
    if float(settings.angular_deg) < ANGULAR_MIN_DEG:
        return StlExportOutcome(
            KIND_FAILED, TITLE_FAILED, ANGULAR_TOO_SMALL)
    try:
        result = call_export_stl(target, path, settings)
    except ITARViolationError as exc:
        return StlExportOutcome(KIND_ITAR, TITLE_ITAR, str(exc))
    except ExportUnavailableError as exc:
        return StlExportOutcome(KIND_UNAVAILABLE, TITLE_UNAVAILABLE, str(exc))
    except ExportError as exc:
        return StlExportOutcome(KIND_FAILED, TITLE_FAILED, str(exc))
    written = getattr(result, 'path', None)
    if written is None:
        written = path
    if not export_wrote_usable_file(written):
        return StlExportOutcome(
            KIND_FAILED, TITLE_FAILED, missing_file_message(written),
        )
    return StlExportOutcome(
        KIND_OK, TITLE_COMPLETE, success_message(result), result,
    )


__all__ = (
    'ANGULAR_FIELD_LABEL',
    'ANGULAR_INVALID',
    'ANGULAR_MIN_DEG',
    'ANGULAR_TOO_SMALL',
    'CANCEL_LABEL',
    'CHOOSER_FILTERS',
    'CHOOSER_SUFFIX',
    'CHOOSER_TITLE',
    'DEFAULT_ANGULAR_DEG',
    'DEFLECTION_TOOLTIP',
    'EXPORT_LABEL',
    'FORMAT_ASCII',
    'FORMAT_BINARY',
    'KEY_EXPORT_STL',
    'KIND_FAILED',
    'KIND_ITAR',
    'KIND_OK',
    'KIND_UNAVAILABLE',
    'CUSTOM_BLANK_DEFLECTION',
    'LINEAR_FIELD_LABEL',
    'LINEAR_INVALID',
    'LINEAR_MIN_MM',
    'LINEAR_TOO_SMALL',
    'MISSING_FILE_BODY',
    'NOTHING_TO_EXPORT',
    'RESOLUTION_AUTOMATIC',
    'RESOLUTION_CUSTOM',
    'STL_CONTEXTS',
    'STL_GROUP',
    'STL_KEYWORDS',
    'StlExportOutcome',
    'StlExportSettings',
    'TITLE_COMPLETE',
    'TITLE_EXPORT_STL',
    'TITLE_FAILED',
    'TITLE_ITAR',
    'TITLE_UNAVAILABLE',
    'UNITS_NOTE',
    'attempt_stl_export',
    'bind_stl_export',
    'call_export_stl',
    'export_wrote_usable_file',
    'format_scope',
    'format_summary',
    'missing_file_message',
    'parse_export_settings',
    'stl_command_enabled',
    'stl_disabled_reason',
    'success_message',
)
