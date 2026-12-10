"""Large-scene render scale and effects gate.

When the instance count N reaches
:data:`LARGE_SCENE_INSTANCE_THRESHOLD`, the viewport paints at
:data:`LARGE_SCENE_RENDER_SCALE` into an offscreen target and
upsamples to the window, and soft-shadow plus ambient-occlusion
marches are turned off. Below the threshold nothing changes.

The decisions are pure functions of N and the caller's settings.
They do not open a GL context.
"""

from __future__ import annotations

import json
import platform
import subprocess
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Mapping

from kenforma.ui.gl.shaders import SHADE_AO, SHADE_SHADOW


#: Instance count at which the large-scene gate turns on (N >= this).
LARGE_SCENE_INSTANCE_THRESHOLD = 1_000_000

#: Offscreen paint scale used when the gate is on. The window stays
#: full size; the SDF target is this fraction of the drawable, then
#: upscaled.
LARGE_SCENE_RENDER_SCALE = 0.5

#: Status / tooltip when the gate has reduced lighting.
LARGE_SCENE_EFFECTS_STATUS = 'Effects reduced for very large scenes.'

#: Card status when the renderer is not a hardware GPU.
SOFTWARE_RENDERER_CARD_STATUS = 'not yet measured (software renderer)'

#: Card status when the renderer is a virtual GPU. No fps may come
#: from a VM.
VIRTUAL_GPU_CARD_STATUS = 'not yet measured (virtual GPU)'

#: Card status when no hardware measurement has been recorded.
NOT_YET_MEASURED_CARD_STATUS = 'not yet measured'

#: Last recorded 1M interactive card, cited as history only.
#: Lead card #684, 2026-09-17. Not a measurement of this tip.
HISTORICAL_1M_FPS_MS = 64.242
HISTORICAL_1M_FPS = 15.6
HISTORICAL_1M_FPS_DATE = '2026-09-17'

#: Substrings that mean a software rasterizer. Compared case-insensitively
#: against GL_RENDERER / GL_VERSION / a driver string.
SOFTWARE_RENDERER_MARKERS = (
    'llvmpipe',
    'lavapipe',
    'swiftshader',
    'softpipe',
    'mesa software',
    'software rasterizer',
    'gdi generic',
    'microsoft basic render',
    'apple software renderer',
)

#: Substrings that mean a virtual GPU. Compared the same way.
#: A VM must not produce a card fps.
VIRTUAL_GPU_MARKERS = (
    'svga3d',
    'vmware',
    'virtualbox',
    'virgl',
    'virtio',
    'parallels',
    'qxl',
)


@dataclass(frozen=True)
class EffectsSettings:
    """Requested lighting. The gate may turn marches off."""

    soft_shadows: bool = True
    ambient_occlusion: bool = True


@dataclass(frozen=True)
class GatedScene:
    """What the viewport should paint for one instance count."""

    instance_count: int
    render_scale: float
    soft_shadows: bool
    ambient_occlusion: bool
    effects_reduced: bool
    status_text: str


def is_large_scene(instance_count: int) -> bool:
    """True when N is at or above :data:`LARGE_SCENE_INSTANCE_THRESHOLD`."""
    return int(instance_count) >= LARGE_SCENE_INSTANCE_THRESHOLD


def render_scale_for_instances(instance_count: int) -> float:
    """Paint scale for ``instance_count``. ``1.0`` below the threshold."""
    if is_large_scene(instance_count):
        return LARGE_SCENE_RENDER_SCALE
    return 1.0


def scaled_target_size(width: int, height: int, scale: float) -> tuple[int, int]:
    """Offscreen drawable for ``width`` × ``height`` at ``scale``."""
    s = float(scale)
    if s >= 1.0:
        return (max(1, int(width)), max(1, int(height)))
    return (max(1, int(width * s)), max(1, int(height * s)))


def gated_effects(
        instance_count: int,
        settings: EffectsSettings | None = None) -> EffectsSettings:
    """Effective lighting: a pure function of N and ``settings``.

    Below the threshold the requested flags are unchanged. At or
    above it, soft shadows and ambient occlusion are off.
    """
    requested = settings if settings is not None else EffectsSettings()
    if is_large_scene(instance_count):
        return EffectsSettings(soft_shadows=False, ambient_occlusion=False)
    return EffectsSettings(
        soft_shadows=bool(requested.soft_shadows),
        ambient_occlusion=bool(requested.ambient_occlusion),
    )


def gated_shade_mask(instance_count: int, requested_mask: int) -> int:
    """``uShadeMask`` bits after the large-scene gate.

    Soft-shadow and AO bits are cleared at the threshold. The
    transparent bit, and any other bits, stay as requested.
    """
    mask = int(requested_mask)
    if is_large_scene(instance_count):
        mask &= ~(SHADE_SHADOW | SHADE_AO)
    return mask


def large_scene_status_text(instance_count: int) -> str:
    """Tooltip / status when effects are reduced; otherwise empty."""
    if is_large_scene(instance_count):
        return LARGE_SCENE_EFFECTS_STATUS
    return ''


def gate_scene(
        instance_count: int,
        settings: EffectsSettings | None = None) -> GatedScene:
    """Render scale, lighting, and status for one N."""
    n = int(instance_count)
    effects = gated_effects(n, settings)
    reduced = is_large_scene(n)
    return GatedScene(
        instance_count=n,
        render_scale=render_scale_for_instances(n),
        soft_shadows=effects.soft_shadows,
        ambient_occlusion=effects.ambient_occlusion,
        effects_reduced=reduced,
        status_text=large_scene_status_text(n),
    )


def _marker_hit(renderer: str | None, markers: tuple[str, ...]) -> bool:
    text = str(renderer or '').strip().lower()
    if not text:
        return False
    return any(marker in text for marker in markers)


def is_software_renderer(renderer: str | None) -> bool:
    """True when ``renderer`` names a software rasterizer.

    Matches llvmpipe, lavapipe, SwiftShader, Mesa softpipe, WARP /
    Microsoft Basic Render, Apple Software Renderer, and other
    non-hardware renderer strings. An empty string is not software
    by itself (the caller has not queried GL yet); a proof still
    refuses an empty renderer — see :func:`refuses_card_proof`.
    """
    return _marker_hit(renderer, SOFTWARE_RENDERER_MARKERS)


def is_virtual_gpu(renderer: str | None) -> bool:
    """True when ``renderer`` names a virtual GPU.

    Matches SVGA3D, virgl, VMware, VirtualBox, QXL, Parallels,
    virtio, and similar. An empty string is not a virtual GPU.
    """
    return _marker_hit(renderer, VIRTUAL_GPU_MARKERS)


def refuses_card_proof(
        renderer: str | None, driver: str | None = None) -> bool:
    """True when a 1M-fps card cannot be written as a proof.

    Software renderers, virtual GPUs, and an empty renderer all
    refuse. The empty string is not a hardware GPU: a proof must
    come from ``glGetString(GL_RENDERER)`` in the context that
    timed the median.
    """
    if not str(renderer or '').strip():
        return True
    return (
        is_software_renderer(renderer)
        or is_software_renderer(driver)
        or is_virtual_gpu(renderer)
        or is_virtual_gpu(driver)
    )


def card_refusal_status(
        renderer: str | None, driver: str | None = None) -> str:
    """Card ``status`` when :func:`refuses_card_proof` is true."""
    if is_virtual_gpu(renderer) or is_virtual_gpu(driver):
        return VIRTUAL_GPU_CARD_STATUS
    if is_software_renderer(renderer) or is_software_renderer(driver):
        return SOFTWARE_RENDERER_CARD_STATUS
    return NOT_YET_MEASURED_CARD_STATUS


def effects_state_label(effects: EffectsSettings) -> str:
    """Short card field: ``on`` / ``reduced``."""
    if effects.soft_shadows or effects.ambient_occlusion:
        return 'on'
    return 'reduced'


def read_head_sha(repo: Path | None = None) -> str:
    """``git rev-parse HEAD``, or empty when git is unavailable."""
    cwd = str(repo) if repo is not None else None
    try:
        ran = subprocess.run(
            ['git', 'rev-parse', 'HEAD'],
            capture_output=True, text=True, check=False,
            timeout=5, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired):
        return ''
    if ran.returncode != 0:
        return ''
    return (ran.stdout or '').strip()


def card_date_utc(when: datetime | date | None = None) -> str:
    """ISO date (UTC) for a card."""
    if when is None:
        when = datetime.now(timezone.utc)
    if isinstance(when, datetime):
        return when.astimezone(timezone.utc).date().isoformat()
    return when.isoformat()


def build_1m_fps_card(
        *,
        instance_count: int,
        renderer: str,
        driver: str = '',
        head_sha: str = '',
        when: datetime | date | None = None,
        ms_per_frame: float | None = None,
        fps: float | None = None,
        settings: EffectsSettings | None = None,
        proof: bool = False) -> dict:
    """Build the 1M-fps card dict. Never invents an fps.

    A software renderer cannot be written as a proof: status becomes
    :data:`SOFTWARE_RENDERER_CARD_STATUS` and ``ms_per_frame`` /
    ``fps`` are cleared. A virtual GPU uses
    :data:`VIRTUAL_GPU_CARD_STATUS`. An empty renderer with
    ``proof=True`` also refuses (no ``platform.platform()``
    fallback). Hardware without a supplied median stays
    :data:`NOT_YET_MEASURED_CARD_STATUS`.
    """
    n = int(instance_count)
    gated = gate_scene(n, settings)
    gpu = str(renderer or '')
    drv = str(driver or '')
    named = f'{gpu}' + (f' / {drv}' if drv and drv != gpu else '')
    named = named.strip(' /')
    # A proof with no GL_RENDERER is not a card. Do not fall back
    # to platform.platform() — that is the host, not the context
    # that timed the median.
    if proof and not gpu.strip():
        hardware = named
    else:
        hardware = named or platform.platform()
    card = {
        'status': NOT_YET_MEASURED_CARD_STATUS,
        'proof': False,
        'ms_per_frame': None,
        'fps': None,
        'n': n,
        'render_scale': gated.render_scale,
        'effects': effects_state_label(
            EffectsSettings(
                soft_shadows=gated.soft_shadows,
                ambient_occlusion=gated.ambient_occlusion,
            )),
        'soft_shadows': gated.soft_shadows,
        'ambient_occlusion': gated.ambient_occlusion,
        'gpu': gpu,
        'driver': drv,
        'hardware': hardware,
        'head_sha': str(head_sha or ''),
        'date': card_date_utc(when),
        'historical_ms_per_frame': HISTORICAL_1M_FPS_MS,
        'historical_fps': HISTORICAL_1M_FPS,
        'historical_date': HISTORICAL_1M_FPS_DATE,
    }
    if refuses_card_proof(gpu, drv):
        card['status'] = card_refusal_status(gpu, drv)
        return card
    if proof and ms_per_frame is not None and fps is not None:
        card['status'] = 'measured'
        card['proof'] = True
        card['ms_per_frame'] = float(ms_per_frame)
        card['fps'] = float(fps)
        return card
    return card


def write_1m_fps_card(path, card: Mapping) -> dict:
    """Write ``card`` to ``path``. Software renderers cannot be a proof.

    Returns the dict that was written. A software GPU/driver string,
    a virtual GPU, or an empty renderer forces a refusal status and
    clears the fps fields even if the caller marked ``proof``.
    """
    written = dict(card)
    renderer = str(written.get('gpu') or written.get('renderer') or '')
    driver = str(written.get('driver') or '')
    if refuses_card_proof(renderer, driver):
        written['status'] = card_refusal_status(renderer, driver)
        written['proof'] = False
        written['ms_per_frame'] = None
        written['fps'] = None
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(written, indent=2, sort_keys=True) + '\n',
                    encoding='utf-8')
    return written


def format_1m_fps_card(card: Mapping) -> str:
    """Human-readable card block for ``--suite 1m-fps``."""
    lines = [
        '1M-fps card',
        f"  status: {card.get('status')}",
        f"  n: {card.get('n')}",
        f"  render scale: {card.get('render_scale')}",
        f"  effects: {card.get('effects')}",
        f"  gpu: {card.get('gpu') or '(not queried)'}",
        f"  driver: {card.get('driver') or '(not queried)'}",
        f"  hardware: {card.get('hardware') or '(not queried)'}",
        f"  head sha: {card.get('head_sha') or '(unknown)'}",
        f"  date: {card.get('date')}",
    ]
    if card.get('proof') and card.get('ms_per_frame') is not None:
        lines.append(
            f"  ms/frame: {float(card['ms_per_frame']):.3f}")
        lines.append(f"  fps: {float(card['fps']):.1f}")
    else:
        lines.append('  ms/frame: not yet measured')
        lines.append('  fps: not yet measured')
        lines.append(
            f'  history: {HISTORICAL_1M_FPS_MS:.3f} ms / '
            f'{HISTORICAL_1M_FPS:.1f} '
            f'({HISTORICAL_1M_FPS_DATE}; cited only)')
    return '\n'.join(lines)
