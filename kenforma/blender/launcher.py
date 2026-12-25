"""Blender binary discovery, GLB export bridge, process launcher, and CLI handlers.

Zero eager OpenCASCADE or ``bpy`` imports.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Optional, Sequence

from kenforma.blender.sidecar import (
    KenblendConfig,
    discover_kenblend,
    generate_starter_kenblend,
    load_kenblend,
)


class BlenderNotFoundError(FileNotFoundError):
    """Raised when no Blender 4.x/5.x executable can be located."""


def _standard_blender_paths() -> list[Path]:
    paths: list[Path] = []
    if sys.platform == 'darwin':
        paths.append(Path('/Applications/Blender.app/Contents/MacOS/Blender'))
    elif sys.platform.startswith('win'):
        prog = Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'Blender Foundation'
        if prog.is_dir():
            for child in sorted(prog.glob('Blender*'), reverse=True):
                paths.append(child / 'blender.exe')
    else:
        paths.extend([
            Path('/usr/bin/blender'),
            Path('/usr/local/bin/blender'),
            Path('/snap/bin/blender'),
        ])
    return paths


def find_blender_binary() -> Path:
    """Locate Blender executable via ``KENFORMA_BLENDER_BIN``, ``PATH``, or OS install dirs."""
    env_bin = os.environ.get('KENFORMA_BLENDER_BIN', '').strip()
    if env_bin:
        p = Path(env_bin)
        if p.is_file():
            return p
        raise BlenderNotFoundError(
            f'KENFORMA_BLENDER_BIN points to missing file {env_bin!r}. '
            'Install Blender 4.x/5.x (https://www.blender.org/download/) or update KENFORMA_BLENDER_BIN.'
        )

    which_bin = shutil.which('blender')
    if which_bin:
        return Path(which_bin)

    for candidate in _standard_blender_paths():
        if candidate.is_file():
            return candidate

    raise BlenderNotFoundError(
        'Blender executable not found on PATH or standard install locations. '
        'Install Blender 4.x/5.x from https://www.blender.org/download/ or set KENFORMA_BLENDER_BIN.'
    )


def export_for_blender(
    kenforma_path: str | Path,
    config: Optional[KenblendConfig] = None,
    cache_dir: Optional[str | Path] = None,
) -> Path:
    """Build ``kenforma_path`` and export ``.kenforma_cache/<stem>.glb`` for Blender."""
    from kenforma.runner import KenformaRunner

    src = Path(kenforma_path)
    out_dir = Path(cache_dir) if cache_dir is not None else src.parent / '.kenforma_cache'
    out_dir.mkdir(parents=True, exist_ok=True)
    glb_path = out_dir / f'{src.stem}.glb'

    res = KenformaRunner().run(src)
    if not res.success:
        detail = str(res.exception) if res.exception else 'build failed'
        raise RuntimeError(f'Failed to build {src}: {detail}')

    exp = config.export if config is not None else KenblendConfig().export
    if res.assembly is not None:
        res.assembly.export_glb(
            glb_path,
            linear_deflection_mm=exp.linear_deflection_mm,
            use_occ=exp.use_occ,
            allow_fallback=exp.allow_fallback,
        )
        return glb_path
    if res.part is not None:
        res.part.export_glb(
            glb_path,
            linear_deflection_mm=exp.linear_deflection_mm,
            use_occ=exp.use_occ,
        )
        return glb_path
    raise RuntimeError(f'{src} produced neither a Part nor an Assembly to export for Blender.')


def build_blender_command(
    glb_path: str | Path,
    *,
    look_path: Optional[str | Path] = None,
    render: bool = False,
    views: Sequence[str] = (),
    out_dir: Optional[str | Path] = None,
    watch: bool = True,
    blender_bin: Optional[str | Path] = None,
) -> list[str]:
    """Construct the Blender CLI argv invoking ``kenforma/blender/bridge_script.py``."""
    exe = Path(blender_bin) if blender_bin is not None else find_blender_binary()
    bridge = Path(__file__).resolve().with_name('bridge_script.py')

    cmd: list[str] = [str(exe)]
    if render:
        cmd.append('--background')
    cmd.extend(['--python', str(bridge), '--', '--glb', str(Path(glb_path))])
    if look_path is not None:
        cmd.extend(['--look', str(Path(look_path))])
    if render:
        cmd.append('--render')
    if views:
        cmd.extend(['--views', ','.join(str(v) for v in views)])
    if out_dir is not None:
        cmd.extend(['--out', str(Path(out_dir))])
    cmd.append('--watch' if (watch and not render) else '--no-watch')
    return cmd


def launch_blender(
    kenforma_path: str | Path,
    *,
    look_path: Optional[str | Path] = None,
    render: bool = False,
    views: Sequence[str] = (),
    out_dir: Optional[str | Path] = None,
    watch: bool = True,
    cache_dir: Optional[str | Path] = None,
    blender_bin: Optional[str | Path] = None,
) -> Any:
    """Export ``kenforma_path`` to GLB and launch Blender (blocking on ``render=True``)."""
    src = Path(kenforma_path)
    resolved_look = Path(look_path) if look_path is not None else discover_kenblend(src)
    cfg = load_kenblend(resolved_look) if resolved_look is not None else None
    glb_path = export_for_blender(src, config=cfg, cache_dir=cache_dir)
    cmd = build_blender_command(
        glb_path,
        look_path=resolved_look,
        render=render,
        views=views,
        out_dir=out_dir,
        watch=watch,
        blender_bin=blender_bin,
    )
    if render:
        return subprocess.run(cmd, check=False)
    return subprocess.Popen(cmd)


def register_blender_subparsers(subparsers: Any) -> None:
    """Register ``kenforma blender`` and ``kenforma init-blender`` CLI subcommands."""
    bp = subparsers.add_parser(
        'blender',
        help='Open or render a .kenforma file in Blender with optional .kenblend.toml lookdev',
    )
    bp.add_argument('file', help='.kenforma file to open or render in Blender')
    bp.add_argument('--look', default=None, help='Path to .kenblend.toml lookdev sidecar')
    bp.add_argument('--render', action='store_true', help='Run headless Cycles render')
    bp.add_argument('--views', default='', help='Comma-separated view names to render')
    bp.add_argument('--out', default='renders', help='Output directory for rendered PNGs')
    bp.add_argument('--no-watch', action='store_true', help='Disable live GLB mtime reload')

    ip = subparsers.add_parser(
        'init-blender',
        help='Generate a starter <stem>.kenblend.toml lookdev sidecar for a .kenforma file',
    )
    ip.add_argument('file', help='.kenforma file to generate a .kenblend.toml sidecar for')
    ip.add_argument('--out', default=None, help='Output .kenblend.toml path')
    ip.add_argument('--force', action='store_true', help='Overwrite existing .kenblend.toml')


def run_blender_subcommand(args: Any) -> int:
    """Execute ``kenforma blender`` CLI subcommand."""
    views = tuple(v.strip() for v in str(getattr(args, 'views', '') or '').split(',') if v.strip())
    try:
        proc = launch_blender(
            args.file,
            look_path=getattr(args, 'look', None),
            render=bool(getattr(args, 'render', False)),
            views=views,
            out_dir=getattr(args, 'out', 'renders'),
            watch=not bool(getattr(args, 'no_watch', False)),
        )
    except (BlenderNotFoundError, RuntimeError, FileNotFoundError) as exc:
        print(f'kenforma blender: {exc}', file=sys.stderr)
        return 1
    if getattr(args, 'render', False):
        return int(getattr(proc, 'returncode', 0))
    print(f'Launched Blender (pid={getattr(proc, "pid", "?")}) for {args.file}')
    return 0


def run_init_blender_subcommand(args: Any) -> int:
    """Execute ``kenforma init-blender`` CLI subcommand."""
    from kenforma.runner import KenformaRunner

    src = Path(args.file)
    if not src.is_file():
        print(f'kenforma init-blender: file not found: {src}', file=sys.stderr)
        return 2
    out_path = Path(args.out) if getattr(args, 'out', None) else src.with_name(f'{src.stem}.kenblend.toml')
    if out_path.exists() and not getattr(args, 'force', False):
        print(f'kenforma init-blender: {out_path} already exists (pass --force to overwrite)', file=sys.stderr)
        return 1

    instances: list[str] = []
    materials: list[str] = []
    bbox_m = None
    res = KenformaRunner().run(src)
    if res.assembly is not None:
        for inst in getattr(res.assembly, 'instances', ()):
            iname = getattr(inst, 'name', None)
            if iname:
                instances.append(str(iname))
            mat = getattr(getattr(inst, 'part', None), 'material', None)
            if mat is not None and getattr(mat, 'name', None):
                materials.append(str(mat.name))
    elif res.part is not None:
        mat = getattr(res.part, 'material', None)
        if mat is not None and getattr(mat, 'name', None):
            materials.append(str(mat.name))
        bbox_fn = getattr(res.part, 'bbox_si', None)
        if callable(bbox_fn):
            try:
                bb = bbox_fn()
                if bb is not None and len(bb) == 2 and len(bb[0]) == 3 and len(bb[1]) == 3:
                    bbox_m = (tuple(float(c) for c in bb[0]), tuple(float(c) for c in bb[1]))
            except Exception:
                bbox_m = None

    toml_text = generate_starter_kenblend(
        src, instance_names=instances, material_names=materials, bbox_m=bbox_m
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(toml_text, encoding='utf-8')
    print(f'Wrote {out_path}')
    return 0
