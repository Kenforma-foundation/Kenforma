"""
kenforma.ui.dfm_overlay
=======================
Deterministic 3D viewport face-color overlay mapping ``DFMReport`` findings
(draft undercuts, neutral walls, thin/thick walls, sharp internal corners, and
passing faces) to per-face RGBA/hex colors, legend entries, and
``Part.display_state()`` maps.

Pure Python — zero ``OCC``, ``PyQt6``, or ``OpenGL`` imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

DFM_SEVERITY_ORDER: tuple[str, ...] = (
    'negative_draft',
    'thin_wall',
    'sharp_internal_corner',
    'neutral_draft',
    'thick_wall',
    'pass',
)

DFM_SEVERITY_LABELS: dict[str, str] = {
    'negative_draft': 'Undercut / Negative Draft',
    'thin_wall': 'Thin Wall Violation',
    'sharp_internal_corner': 'Sharp Internal Corner',
    'neutral_draft': 'Neutral / Zero Draft',
    'thick_wall': 'Thick Wall Warning',
    'pass': 'Pass (Manufacturable)',
}

DFM_SEVERITY_COLORS: dict[str, tuple[float, float, float, float]] = {
    'negative_draft': (0.90, 0.16, 0.16, 0.92),
    'thin_wall': (0.86, 0.14, 0.72, 0.90),
    'sharp_internal_corner': (0.95, 0.50, 0.10, 0.90),
    'neutral_draft': (0.94, 0.76, 0.12, 0.85),
    'thick_wall': (0.62, 0.34, 0.90, 0.85),
    'pass': (0.24, 0.72, 0.38, 0.55),
}


def _rgba_to_hex(rgba: tuple[float, float, float, float]) -> str:
    r, g, b = (max(0, min(255, round(float(c) * 255))) for c in rgba[:3])
    return f'#{r:02X}{g:02X}{b:02X}'


def _severity_rank(cat: str) -> int:
    try:
        return DFM_SEVERITY_ORDER.index(cat)
    except ValueError:
        return len(DFM_SEVERITY_ORDER)


@dataclass(frozen=True)
class DFMFaceColor:
    """Resolved viewport overlay color and DFM findings for a single face."""

    face_key: str
    face_index: int
    category: str
    rgba: tuple[float, float, float, float]
    hex_color: str
    reasons: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            'face_key': self.face_key,
            'face_index': self.face_index,
            'category': self.category,
            'rgba': [round(c, 4) for c in self.rgba],
            'hex_color': self.hex_color,
            'reasons': list(self.reasons),
        }


@dataclass(frozen=True)
class DFMOverlayLegendEntry:
    """Legend entry summarizing one DFM overlay severity bucket."""

    category: str
    label: str
    rgba: tuple[float, float, float, float]
    hex_color: str
    face_count: int

    def as_dict(self) -> dict[str, Any]:
        return {
            'category': self.category,
            'label': self.label,
            'rgba': [round(c, 4) for c in self.rgba],
            'hex_color': self.hex_color,
            'face_count': self.face_count,
        }


@dataclass(frozen=True)
class DFMOverlayState:
    """Complete deterministic DFM face-color overlay state and legend."""

    faces: dict[str, DFMFaceColor]
    legend: tuple[DFMOverlayLegendEntry, ...]
    total_faces: int
    flagged_faces: int
    sharp_corner_count: int

    @property
    def ok(self) -> bool:
        return self.flagged_faces == 0 and self.sharp_corner_count == 0

    def to_color_map(self) -> dict[str, str]:
        """Return ``{face_key: '#RRGGBB'}`` hex map."""
        return {k: fc.hex_color for k, fc in sorted(self.faces.items())}

    def to_rgb_map(self) -> dict[str, tuple[float, float, float]]:
        """Return ``{face_key: (r, g, b)}`` suitable for ``Part.display_state``."""
        return {k: (fc.rgba[0], fc.rgba[1], fc.rgba[2]) for k, fc in sorted(self.faces.items())}

    def to_rgba_map(self) -> dict[str, tuple[float, float, float, float]]:
        """Return ``{face_key: (r, g, b, a)}`` for GPU/GLSL face tinting."""
        return {k: fc.rgba for k, fc in sorted(self.faces.items())}

    def to_dict(self) -> dict[str, Any]:
        return {
            'ok': self.ok,
            'total_faces': self.total_faces,
            'flagged_faces': self.flagged_faces,
            'sharp_corner_count': self.sharp_corner_count,
            'legend': [entry.as_dict() for entry in self.legend],
            'faces': {k: v.as_dict() for k, v in sorted(self.faces.items())},
        }


def build_dfm_overlay(
    report: Any,
    *,
    face_names: Optional[dict[int, str]] = None,
    pass_color: tuple[float, float, float, float] = DFM_SEVERITY_COLORS['pass'],
) -> DFMOverlayState:
    """Map a ``DFMReport`` onto deterministic per-face RGBA/hex viewport colors."""
    if len(pass_color) != 4:
        raise ValueError('pass_color must be an (r, g, b, a) 4-tuple.')
    palette = dict(DFM_SEVERITY_COLORS)
    palette['pass'] = tuple(float(c) for c in pass_color)
    name_map = dict(face_names or {})

    # Track per-face (best_category, reasons)
    per_face: dict[int, list[tuple[str, str]]] = {}

    def _record(idx: int, cat: str, reason: str) -> None:
        per_face.setdefault(idx, []).append((cat, reason))

    draft = getattr(report, 'draft', None)
    if draft is not None:
        for df in getattr(draft, 'faces', ()):
            idx = int(df.face_index)
            cls = str(getattr(df, 'classification', '')).strip().lower()
            if cls == 'negative':
                _record(idx, 'negative_draft', f'negative draft ({df.min_draft_deg:.2f} deg)')
            elif cls == 'neutral':
                _record(idx, 'neutral_draft', f'neutral draft ({df.min_draft_deg:.2f} deg)')
            else:
                per_face.setdefault(idx, [])

    wall = getattr(report, 'wall_thickness', None)
    if wall is not None:
        for wf in getattr(wall, 'faces', ()):
            idx = int(wf.face_index)
            viol = str(getattr(wf, 'violation', '') or '').strip().lower()
            if viol == 'thin':
                _record(idx, 'thin_wall', f'thin wall ({wf.min_thickness_mm:.3f} mm)')
            elif viol == 'thick':
                _record(idx, 'thick_wall', f'thick wall ({wf.max_thickness_mm:.3f} mm)')
            else:
                per_face.setdefault(idx, [])

    corners = getattr(report, 'internal_corners', None)
    corner_issues = tuple(getattr(corners, 'issues', ())) if corners is not None else ()
    for issue in corner_issues:
        kind = str(getattr(issue, 'kind', '')).strip().lower()
        idx = int(getattr(issue, 'entity_index', 0))
        if kind == 'concave_fillet_face' or idx in per_face:
            _record(
                idx,
                'sharp_internal_corner',
                f'sharp internal corner ({issue.actual_radius_mm:.3f} mm)',
            )

    faces_out: dict[str, DFMFaceColor] = {}
    counts: dict[str, int] = {cat: 0 for cat in DFM_SEVERITY_ORDER}
    flagged = 0

    for idx in sorted(per_face):
        findings = per_face[idx]
        if findings:
            findings_sorted = sorted(findings, key=lambda item: _severity_rank(item[0]))
            best_cat = findings_sorted[0][0]
            reasons = tuple(r for _, r in findings_sorted)
            flagged += 1
        else:
            best_cat = 'pass'
            reasons = ()
        rgba = palette[best_cat]
        key = name_map.get(idx, f'face_{idx}')
        faces_out[key] = DFMFaceColor(
            face_key=key,
            face_index=idx,
            category=best_cat,
            rgba=rgba,
            hex_color=_rgba_to_hex(rgba),
            reasons=reasons,
        )
        counts[best_cat] = counts.get(best_cat, 0) + 1

    legend = tuple(
        DFMOverlayLegendEntry(
            category=cat,
            label=DFM_SEVERITY_LABELS[cat],
            rgba=palette[cat],
            hex_color=_rgba_to_hex(palette[cat]),
            face_count=counts.get(cat, 0),
        )
        for cat in DFM_SEVERITY_ORDER
    )

    return DFMOverlayState(
        faces=faces_out,
        legend=legend,
        total_faces=len(faces_out),
        flagged_faces=flagged,
        sharp_corner_count=len(corner_issues),
    )


def apply_dfm_overlay_to_display_state(
    part: Any,
    report: Any,
    *,
    name: str = 'DFM_Overlay',
    face_names: Optional[dict[int, str]] = None,
    target_feature: Optional[str] = None,
) -> tuple[Any, DFMOverlayState]:
    """Build a DFM overlay and persist its worst-severity feature color via ``Part.display_state``."""
    overlay = build_dfm_overlay(report, face_names=face_names)
    known_features = {
        str(getattr(f, 'name', ''))
        for f in getattr(part, 'features', ())
        if getattr(f, 'kind', '') != 'sketch' and getattr(f, 'name', '')
    }
    color_map: dict[str, tuple[float, float, float]] = {}
    for key, fc in overlay.faces.items():
        feat = key.split('.', 1)[0]
        if feat in known_features:
            prev = color_map.get(feat)
            if prev is None:
                color_map[feat] = (fc.rgba[0], fc.rgba[1], fc.rgba[2])
    if not color_map and known_features:
        target = target_feature if (target_feature in known_features) else sorted(known_features)[-1]
        worst = min(
            overlay.faces.values(),
            key=lambda fc: _severity_rank(fc.category),
            default=None,
        )
        if worst is not None:
            color_map[target] = (worst.rgba[0], worst.rgba[1], worst.rgba[2])
    display_state = part.display_state(name, color=color_map)
    return display_state, overlay
