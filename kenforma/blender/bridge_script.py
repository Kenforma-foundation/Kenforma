"""Standalone Blender 4.x/5.x lookdev & live-sync bridge script.

Executed by Blender's bundled Python (``blender --python bridge_script.py -- ...``)
using strictly stdlib modules plus lazy ``import bpy`` at runtime.
"""

from __future__ import annotations

import argparse
import fnmatch
import math
import os
from pathlib import Path
import sys
import tomllib
from typing import Any, Sequence

SKY_TYPE_FALLBACK: tuple[str, ...] = (
    'MULTIPLE_SCATTERING',
    'NISHITA',
    'HOSEK_WILKIE',
)

CAD_COLLECTION = 'Kenforma_CAD'
STUDIO_COLLECTION = 'Kenforma_Studio'


def parse_bridge_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments passed after ``--`` to Blender."""
    raw = list(sys.argv[1:] if argv is None else argv)
    if '--' in raw:
        raw = raw[raw.index('--') + 1 :]
    parser = argparse.ArgumentParser(prog='kenforma-blender-bridge')
    parser.add_argument('--glb', required=True, help='Path to exported glTF 2.0 .glb file')
    parser.add_argument('--look', default=None, help='Optional .kenblend.toml sidecar path')
    parser.add_argument('--render', action='store_true', help='Render configured views headlessly')
    parser.add_argument('--views', default='', help='Comma-separated view preset names to render')
    parser.add_argument('--out', default='renders', help='Output directory for rendered PNGs')
    parser.add_argument('--watch', dest='watch', action='store_true', default=True)
    parser.add_argument('--no-watch', dest='watch', action='store_false')
    return parser.parse_args(raw)


def match_material_rule(
    material_name: str,
    rules: Sequence[dict[str, Any]],
) -> dict[str, Any] | None:
    """Return the first ``[[materials]]`` rule whose ``match`` glob matches ``material_name``."""
    target = str(material_name).lower()
    for rule in rules:
        pattern = str(rule.get('match', '')).lower()
        if pattern and fnmatch.fnmatchcase(target, pattern):
            return rule
    return None


def _load_sidecar_dict(look_path: str | None) -> dict[str, Any]:
    if not look_path:
        return {}
    p = Path(look_path)
    if not p.is_file():
        return {}
    return tomllib.loads(p.read_text(encoding='utf-8'))


def _get_or_create_collection(bpy: Any, name: str) -> Any:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return col


def _clear_collection(bpy: Any, col: Any) -> None:
    for obj in list(col.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _import_glb_into_cad(bpy: Any, glb_path: str, cad_col: Any) -> list[Any]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    imported = [obj for obj in bpy.data.objects if obj not in before]
    for obj in imported:
        for existing in list(obj.users_collection):
            existing.objects.unlink(obj)
        cad_col.objects.link(obj)
    return imported


def _set_bsdf_input(bsdf: Any, names: Sequence[str], value: Any) -> None:
    for socket_name in names:
        sock = bsdf.inputs.get(socket_name)
        if sock is not None:
            sock.default_value = value
            return


def _apply_material_rules(bpy: Any, cad_col: Any, rules: Sequence[dict[str, Any]]) -> None:
    if not rules:
        return
    visited: set[int] = set()
    for obj in cad_col.objects:
        if not getattr(obj, 'material_slots', None):
            continue
        for slot in obj.material_slots:
            mat = slot.material
            if mat is None or id(mat) in visited:
                continue
            visited.add(id(mat))
            rule = match_material_rule(mat.name, rules) or match_material_rule(obj.name, rules)
            if rule is None:
                continue
            mat.use_nodes = True
            bsdf = next(
                (n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'),
                None,
            )
            if bsdf is None:
                continue
            if rule.get('base_color') is not None:
                r, g, b = rule['base_color']
                _set_bsdf_input(bsdf, ('Base Color',), (float(r), float(g), float(b), 1.0))
            if rule.get('metallic') is not None:
                _set_bsdf_input(bsdf, ('Metallic',), float(rule['metallic']))
            if rule.get('roughness') is not None:
                _set_bsdf_input(bsdf, ('Roughness',), float(rule['roughness']))
            if rule.get('coat_weight') is not None:
                _set_bsdf_input(bsdf, ('Coat Weight', 'Clearcoat'), float(rule['coat_weight']))
            if rule.get('transmission') is not None:
                _set_bsdf_input(
                    bsdf, ('Transmission Weight', 'Transmission'), float(rule['transmission'])
                )
            if rule.get('ior') is not None:
                _set_bsdf_input(bsdf, ('IOR',), float(rule['ior']))
            if rule.get('alpha') is not None:
                _set_bsdf_input(bsdf, ('Alpha',), float(rule['alpha']))


def _apply_environment(bpy: Any, scene: Any, env_cfg: dict[str, Any]) -> None:
    preset = str(env_cfg.get('preset', 'studio_dark'))
    world = scene.world or bpy.data.worlds.new('KenformaWorld')
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputWorld')
    bg = nt.nodes.new('ShaderNodeBackground')
    bg.inputs['Strength'].default_value = float(env_cfg.get('strength', 1.0))
    nt.links.new(bg.outputs['Background'], out.inputs['Surface'])

    hdri = env_cfg.get('hdri_path')
    if hdri and Path(str(hdri)).is_file():
        tex = nt.nodes.new('ShaderNodeTexEnvironment')
        tex.image = bpy.data.images.load(str(hdri))
        nt.links.new(tex.outputs['Color'], bg.inputs['Color'])
    elif preset in ('desert_dusk', 'salt_flats'):
        sky = nt.nodes.new('ShaderNodeTexSky')
        for sky_type in SKY_TYPE_FALLBACK:
            try:
                sky.sky_type = sky_type
                break
            except (TypeError, ValueError):
                continue
        elev = 8.0 if preset == 'desert_dusk' else float(env_cfg.get('sun_elevation_deg', 34.0))
        if hasattr(sky, 'sun_elevation'):
            sky.sun_elevation = math.radians(elev)
        if hasattr(sky, 'sun_rotation'):
            sky.sun_rotation = math.radians(float(env_cfg.get('sun_rotation_deg', 45.0)))
        nt.links.new(sky.outputs['Color'], bg.inputs['Color'])
    elif preset == 'studio_white':
        bg.inputs['Color'].default_value = (0.92, 0.93, 0.95, 1.0)
    else:
        bg.inputs['Color'].default_value = (0.04, 0.045, 0.055, 1.0)

    scene.view_settings.exposure = float(env_cfg.get('exposure', 0.0))


def _apply_ground(bpy: Any, studio_col: Any, ground_cfg: dict[str, Any]) -> None:
    preset = str(ground_cfg.get('preset', 'shadow_catcher'))
    if preset == 'none':
        return
    size_m = float(ground_cfg.get('size_m', 40.0))
    z_off = float(ground_cfg.get('z_offset_m', 0.0))
    bpy.ops.mesh.primitive_plane_add(size=size_m, location=(0.0, 0.0, z_off))
    plane = bpy.context.active_object
    plane.name = 'Kenforma_Ground'
    for col in list(plane.users_collection):
        col.objects.unlink(plane)
    studio_col.objects.link(plane)

    if preset == 'shadow_catcher':
        plane.is_shadow_catcher = True
        return

    mat = bpy.data.materials.new('Kenforma_Ground_Mat')
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    preset_looks = {
        'asphalt': ((0.06, 0.06, 0.065, 1.0), 0.78),
        'matte_studio': ((0.22, 0.22, 0.24, 1.0), 0.65),
        'wet_salt_flat': ((0.78, 0.77, 0.74, 1.0), 0.14),
    }
    col_rgba, rough = preset_looks.get(
        preset, ((*tuple(float(c) for c in ground_cfg.get('color', (0.18, 0.18, 0.20))), 1.0), float(ground_cfg.get('roughness', 0.45)))
    )
    bsdf.inputs['Base Color'].default_value = col_rgba
    bsdf.inputs['Roughness'].default_value = rough
    plane.data.materials.append(mat)


def _apply_view_preset(bpy: Any, scene: Any, studio_col: Any, cad_col: Any, vcfg: dict[str, Any]) -> None:
    from mathutils import Vector

    cam_data = bpy.data.cameras.new('Kenforma_Cam')
    cam_data.lens = float(vcfg.get('lens_mm', 50.0))
    cam_obj = bpy.data.objects.new('Kenforma_Cam', cam_data)
    studio_col.objects.link(cam_obj)

    loc = Vector(vcfg.get('camera_location_m', (1.8, -2.4, 1.2)))
    tgt = Vector(vcfg.get('target_m', (0.0, 0.0, 0.2)))
    cam_obj.location = loc
    cam_obj.rotation_euler = (tgt - loc).to_track_quat('-Z', 'Y').to_euler()
    scene.camera = cam_obj

    res = vcfg.get('resolution', (1920, 1080))
    scene.render.resolution_x = int(res[0])
    scene.render.resolution_y = int(res[1])

    hide_globs = [str(h).lower() for h in (vcfg.get('hide') or ())]
    for obj in cad_col.objects:
        hidden = any(fnmatch.fnmatchcase(obj.name.lower(), g) for g in hide_globs)
        obj.hide_viewport = hidden
        obj.hide_render = hidden


def _configure_cycles(bpy: Any, scene: Any, samples: int) -> None:
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = int(samples)
    prefs = bpy.context.preferences.addons.get('cycles')
    if prefs is not None:
        cprefs = prefs.preferences
        for dev_type in ('OPTIX', 'CUDA', 'HIP', 'METAL'):
            try:
                cprefs.compute_device_type = dev_type
                cprefs.get_devices()
                if any(d.type == dev_type for d in cprefs.devices):
                    scene.cycles.device = 'GPU'
                    return
            except Exception:
                continue
    scene.cycles.device = 'CPU'


def _register_glb_watcher(bpy: Any, glb_path: str, cad_col: Any, rules: Sequence[dict[str, Any]]) -> None:
    state = {'mtime': os.path.getmtime(glb_path) if os.path.isfile(glb_path) else 0.0}

    def _poll() -> float:
        try:
            cur = os.path.getmtime(glb_path)
        except OSError:
            return 1.0
        if cur > state['mtime']:
            state['mtime'] = cur
            _clear_collection(bpy, cad_col)
            _import_glb_into_cad(bpy, glb_path, cad_col)
            _apply_material_rules(bpy, cad_col, rules)
        return 1.0

    bpy.app.timers.register(_poll, first_interval=1.0, persistent=True)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point when executed inside Blender."""
    args = parse_bridge_args(argv)
    import bpy

    sidecar = _load_sidecar_dict(args.look)
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        if obj.name in ('Cube', 'Light'):
            bpy.data.objects.remove(obj, do_unlink=True)

    cad_col = _get_or_create_collection(bpy, CAD_COLLECTION)
    studio_col = _get_or_create_collection(bpy, STUDIO_COLLECTION)
    rules = list(sidecar.get('materials', ()) or ())

    _import_glb_into_cad(bpy, args.glb, cad_col)
    _apply_material_rules(bpy, cad_col, rules)
    _apply_environment(bpy, scene, sidecar.get('environment', {}) or {})
    _apply_ground(bpy, studio_col, sidecar.get('ground', {}) or {})

    views_map: dict[str, dict[str, Any]] = dict(sidecar.get('views', {}) or {})
    if not views_map:
        views_map = {'hero': {}}

    if args.render:
        requested = [v.strip() for v in args.views.split(',') if v.strip()] or list(views_map)
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        for vname in requested:
            vcfg = views_map.get(vname, {})
            _configure_cycles(bpy, scene, int(vcfg.get('samples', 64)))
            _apply_view_preset(bpy, scene, studio_col, cad_col, vcfg)
            scene.render.filepath = str(out_dir / f'{vname}.png')
            bpy.ops.render.render(write_still=True)
        return 0

    first_view = next(iter(views_map.values()))
    _apply_view_preset(bpy, scene, studio_col, cad_col, first_view)
    if args.watch:
        _register_glb_watcher(bpy, args.glb, cad_col, rules)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
