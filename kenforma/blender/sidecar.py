"""TOML lookdev sidecar (``.kenblend.toml``) loader, discovery, and generator.

Stdlib-only (``tomllib``); zero ``bpy`` or OpenCASCADE imports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
import tomllib
from typing import Any, Optional, Sequence


@dataclass(frozen=True)
class ExportConfig:
    linear_deflection_mm: float = 0.25
    use_occ: bool = True
    allow_fallback: bool = True


@dataclass(frozen=True)
class GroundConfig:
    preset: str = 'shadow_catcher'
    size_m: float = 40.0
    z_offset_m: float = 0.0
    roughness: float = 0.45
    color: tuple[float, float, float] = (0.18, 0.18, 0.20)


@dataclass(frozen=True)
class EnvironmentConfig:
    preset: str = 'studio_dark'
    hdri_path: Optional[str] = None
    sun_elevation_deg: float = 28.0
    sun_rotation_deg: float = 45.0
    strength: float = 1.0
    exposure: float = 0.0


@dataclass(frozen=True)
class MaterialRule:
    match: str
    base_color: Optional[tuple[float, float, float]] = None
    metallic: Optional[float] = None
    roughness: Optional[float] = None
    coat_weight: Optional[float] = None
    transmission: Optional[float] = None
    ior: Optional[float] = None
    alpha: Optional[float] = None


@dataclass(frozen=True)
class ViewPreset:
    name: str
    camera_location_m: tuple[float, float, float] = (1.8, -2.4, 1.2)
    target_m: tuple[float, float, float] = (0.0, 0.0, 0.2)
    lens_mm: float = 50.0
    resolution: tuple[int, int] = (1920, 1080)
    samples: int = 64
    hide: tuple[str, ...] = ()


@dataclass(frozen=True)
class KenblendConfig:
    schema_version: int = 1
    export: ExportConfig = field(default_factory=ExportConfig)
    ground: GroundConfig = field(default_factory=GroundConfig)
    environment: EnvironmentConfig = field(default_factory=EnvironmentConfig)
    materials: tuple[MaterialRule, ...] = ()
    views: dict[str, ViewPreset] = field(default_factory=dict)


def _as_vec3(val: Any, default: tuple[float, float, float]) -> tuple[float, float, float]:
    if val is None:
        return default
    if not isinstance(val, (list, tuple)) or len(val) != 3:
        raise ValueError(f'Expected 3-element numeric vector, got {val!r}')
    return (float(val[0]), float(val[1]), float(val[2]))


def _as_opt_vec3(val: Any) -> Optional[tuple[float, float, float]]:
    if val is None:
        return None
    return _as_vec3(val, (0.8, 0.8, 0.8))


def _as_opt_float(val: Any) -> Optional[float]:
    return None if val is None else float(val)


def _as_res(val: Any, default: tuple[int, int]) -> tuple[int, int]:
    if val is None:
        return default
    if not isinstance(val, (list, tuple)) or len(val) != 2:
        raise ValueError(f'Expected [width, height] resolution, got {val!r}')
    return (int(val[0]), int(val[1]))


def load_kenblend(path: str | Path) -> KenblendConfig:
    """Load and validate a ``.kenblend.toml`` lookdev sidecar file."""
    src = Path(path)
    raw = tomllib.loads(src.read_text(encoding='utf-8'))

    exp_d = raw.get('export', {}) or {}
    export_cfg = ExportConfig(
        linear_deflection_mm=float(exp_d.get('linear_deflection_mm', 0.25)),
        use_occ=bool(exp_d.get('use_occ', True)),
        allow_fallback=bool(exp_d.get('allow_fallback', True)),
    )

    gnd_d = raw.get('ground', {}) or {}
    ground_cfg = GroundConfig(
        preset=str(gnd_d.get('preset', 'shadow_catcher')),
        size_m=float(gnd_d.get('size_m', 40.0)),
        z_offset_m=float(gnd_d.get('z_offset_m', 0.0)),
        roughness=float(gnd_d.get('roughness', 0.45)),
        color=_as_vec3(gnd_d.get('color'), (0.18, 0.18, 0.20)),
    )

    env_d = raw.get('environment', {}) or {}
    env_cfg = EnvironmentConfig(
        preset=str(env_d.get('preset', 'studio_dark')),
        hdri_path=str(env_d['hdri_path']) if env_d.get('hdri_path') else None,
        sun_elevation_deg=float(env_d.get('sun_elevation_deg', 28.0)),
        sun_rotation_deg=float(env_d.get('sun_rotation_deg', 45.0)),
        strength=float(env_d.get('strength', 1.0)),
        exposure=float(env_d.get('exposure', 0.0)),
    )

    mat_rules: list[MaterialRule] = []
    for item in raw.get('materials', ()) or ():
        pattern = str(item.get('match', '*'))
        mat_rules.append(
            MaterialRule(
                match=pattern,
                base_color=_as_opt_vec3(item.get('base_color')),
                metallic=_as_opt_float(item.get('metallic')),
                roughness=_as_opt_float(item.get('roughness')),
                coat_weight=_as_opt_float(item.get('coat_weight')),
                transmission=_as_opt_float(item.get('transmission')),
                ior=_as_opt_float(item.get('ior')),
                alpha=_as_opt_float(item.get('alpha')),
            )
        )

    views_cfg: dict[str, ViewPreset] = {}
    for vname, vdict in (raw.get('views', {}) or {}).items():
        vd = vdict or {}
        hide_raw = vd.get('hide', ()) or ()
        views_cfg[str(vname)] = ViewPreset(
            name=str(vname),
            camera_location_m=_as_vec3(vd.get('camera_location_m'), (1.8, -2.4, 1.2)),
            target_m=_as_vec3(vd.get('target_m'), (0.0, 0.0, 0.2)),
            lens_mm=float(vd.get('lens_mm', 50.0)),
            resolution=_as_res(vd.get('resolution'), (1920, 1080)),
            samples=int(vd.get('samples', 64)),
            hide=tuple(str(h) for h in hide_raw),
        )

    return KenblendConfig(
        schema_version=int(raw.get('schema_version', 1)),
        export=export_cfg,
        ground=ground_cfg,
        environment=env_cfg,
        materials=tuple(mat_rules),
        views=views_cfg,
    )


def discover_kenblend(kenforma_path: str | Path) -> Optional[Path]:
    """Return ``<stem>.kenblend.toml`` beside ``kenforma_path`` if present, else ``None``."""
    p = Path(kenforma_path)
    candidate = p.with_name(f'{p.stem}.kenblend.toml')
    return candidate if candidate.is_file() else None


def _toml_str(text: str) -> str:
    escaped = text.replace('\\', '\\\\').replace('"', '\\"')
    return f'"{escaped}"'


def _framing_from_bbox_m(
    bbox_m: Optional[tuple[tuple[float, float, float], tuple[float, float, float]]],
) -> tuple[float, float, list[float], list[float], list[float]]:
    """Return ``(ground_size_m, ground_z_m, target_m, hero_cam_m, iso_cam_m)``."""
    if bbox_m is None or len(bbox_m) != 2:
        return (40.0, 0.0, [0.0, 0.0, 0.2], [1.8, -2.4, 1.2], [2.2, -2.2, 2.0])
    lo, hi = bbox_m
    cx = 0.5 * (float(lo[0]) + float(hi[0]))
    cy = 0.5 * (float(lo[1]) + float(hi[1]))
    cz = 0.5 * (float(lo[2]) + float(hi[2]))
    diag = max(math.dist(lo, hi), 0.02)
    ground_size = round(max(diag * 8.0, 0.5), 3)
    ground_z = round(float(lo[2]), 4)
    target = [round(cx, 4), round(cy, 4), round(cz, 4)]
    hero = [round(cx + 1.35 * diag, 4), round(cy - 1.80 * diag, 4), round(cz + 0.90 * diag, 4)]
    iso = [round(cx + 1.60 * diag, 4), round(cy - 1.60 * diag, 4), round(cz + 1.45 * diag, 4)]
    return (ground_size, ground_z, target, hero, iso)


def generate_starter_kenblend(
    kenforma_path: str | Path,
    *,
    instance_names: Sequence[str] = (),
    material_names: Sequence[str] = (),
    bbox_m: Optional[tuple[tuple[float, float, float], tuple[float, float, float]]] = None,
) -> str:
    """Generate a valid, commented starter ``.kenblend.toml`` sidecar."""
    stem = Path(kenforma_path).stem
    ground_size, ground_z, target_m, hero_cam, iso_cam = _framing_from_bbox_m(bbox_m)
    lines: list[str] = [
        f'# Kenforma Blender Lookdev Sidecar for {stem}.kenforma',
        'schema_version = 1',
        '',
        '[export]',
        'linear_deflection_mm = 0.25',
        'use_occ = true',
        'allow_fallback = true',
        '',
        '[environment]',
        '# Presets: studio_dark | studio_white | desert_dusk | salt_flats',
        'preset = "studio_dark"',
        'sun_elevation_deg = 28.0',
        'sun_rotation_deg = 45.0',
        'strength = 1.0',
        'exposure = 0.0',
        '',
        '[ground]',
        '# Presets: shadow_catcher | asphalt | matte_studio | wet_salt_flat | none',
        'preset = "shadow_catcher"',
        f'size_m = {ground_size}',
        f'z_offset_m = {ground_z}',
        'roughness = 0.45',
        'color = [0.18, 0.18, 0.20]',
        '',
    ]

    if instance_names:
        preview = ', '.join(str(n) for n in instance_names[:12])
        lines.append(f'# Detected assembly instances: {preview}')
        lines.append('')

    seen: set[str] = set()
    for mname in material_names:
        key = str(mname).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        lines.extend([
            '[[materials]]',
            f'match = {_toml_str("*" + key + "*")}',
            'metallic = 0.85',
            'roughness = 0.25',
            'coat_weight = 0.10',
            '',
        ])

    if not seen:
        lines.extend([
            '[[materials]]',
            'match = "*Aluminum*"',
            'base_color = [0.76, 0.78, 0.80]',
            'metallic = 0.92',
            'roughness = 0.24',
            '',
            '[[materials]]',
            'match = "*Steel*"',
            'base_color = [0.48, 0.50, 0.54]',
            'metallic = 0.95',
            'roughness = 0.30',
            '',
        ])

    lines.extend([
        '[views.hero]',
        f'camera_location_m = {hero_cam}',
        f'target_m = {target_m}',
        'lens_mm = 50.0',
        'resolution = [1920, 1080]',
        'samples = 64',
        'hide = []',
        '',
        '[views.iso]',
        f'camera_location_m = {iso_cam}',
        f'target_m = {target_m}',
        'lens_mm = 42.0',
        'resolution = [1600, 1200]',
        'samples = 48',
        'hide = []',
        '',
    ])
    return '\n'.join(lines)
