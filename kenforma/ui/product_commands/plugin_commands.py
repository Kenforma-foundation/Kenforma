"""
kenforma.ui.product_commands.plugin_commands
============================================
Declarative Ctrl+K command specs and deterministic ``.kenforma`` source
snippet emitters for all 19 ``@register_feature`` plugins plus the DFM
Face Overlay and DesignTable Configuration commands.

Pure Python at module load time — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PluginCommandSpec:
    """Pure-Python Ctrl+K descriptor for a plugin or analysis command."""

    cmd_id: str
    kind: str
    title: str
    category: str
    keywords: tuple[str, ...]
    contexts: frozenset[str]
    description: str

    def to_command_spec(self):
        """Lazily convert to ``kenforma.ui.primary_chrome.CommandSpec``."""
        from kenforma.ui.primary_chrome import CommandSpec

        return CommandSpec(
            self.cmd_id,
            self.title,
            self.keywords,
            '',
            self.category,
            contexts=self.contexts,
        )


_PART_CTX = frozenset(('part',))
_PART_ASM_CTX = frozenset(('part', 'assembly'))

PLUGIN_COMMAND_SPECS: tuple[PluginCommandSpec, ...] = (
    # --- 19 @register_feature plugins ---
    PluginCommandSpec(
        cmd_id='plugin.scale',
        kind='scale',
        title='Scale Body…',
        category='Features',
        keywords=('scale', 'uniform', 'non-uniform', 'shrink', 'resize'),
        contexts=_PART_CTX,
        description='Uniform or non-uniform scaling transform of the active solid.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.dome',
        kind='dome',
        title='Dome…',
        category='Features',
        keywords=('dome', 'cap', 'spherical', 'elliptical'),
        contexts=_PART_CTX,
        description='Add a spherical or elliptical dome cap onto a planar face.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.filled_surface',
        kind='filled_surface',
        title='Filled Surface…',
        category='Surfaces',
        keywords=('filled', 'surface', 'n-sided', 'patch', 'fill'),
        contexts=_PART_CTX,
        description='Build an N-sided filled surface patch from boundary edges.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.indent',
        kind='indent',
        title='Indent…',
        category='Features',
        keywords=('indent', 'cavity', 'emboss', 'clearance', 'tool'),
        contexts=_PART_CTX,
        description='Form an indented wall or clearance cut around a tool body.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.projected_curve',
        kind='projected_curve',
        title='Projected Curve…',
        category='Curves',
        keywords=('projected', 'curve', 'sketch-on-face', 'bi-project'),
        contexts=_PART_CTX,
        description='Project a 2D sketch onto a target face or second sketch.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.split_line',
        kind='split_line',
        title='Split Line…',
        category='Curves',
        keywords=('split', 'line', 'imprint', 'face', 'zone'),
        contexts=_PART_CTX,
        description='Split a target face along a projected sketch or datum plane.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.variable_helix',
        kind='variable_helix',
        title='Variable Pitch Helix…',
        category='Curves',
        keywords=('variable', 'helix', 'spiral', 'pitch', 'coil'),
        contexts=_PART_CTX,
        description='Create a multi-segment variable-pitch 3D helix or flat spiral.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.center_of_mass',
        kind='center_of_mass',
        title='Center of Mass…',
        category='Reference Geometry',
        keywords=('center', 'mass', 'cg', 'inertia', 'volume'),
        contexts=_PART_CTX,
        description='Register a mass-properties and center-of-mass reference node.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.split_part',
        kind='split_part',
        title='Split Part…',
        category='Direct Editing',
        keywords=('split', 'part', 'multi-body', 'plane', 'slice'),
        contexts=_PART_CTX,
        description='Split the active solid along a plane into named child bodies.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.mirror_part',
        kind='mirror_part',
        title='Mirror Part…',
        category='Features',
        keywords=('mirror', 'part', 'symmetry', 'reflect'),
        contexts=_PART_CTX,
        description='Mirror the active solid across a reference plane.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.mid_surface',
        kind='mid_surface',
        title='Mid-Surface…',
        category='Surfaces',
        keywords=('mid', 'surface', 'midsurface', 'shell', 'fem', 'thin-wall'),
        contexts=_PART_CTX,
        description='Extract a thin-wall mid-surface sheet between opposing faces.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.radiate_surface',
        kind='radiate_surface',
        title='Radiate Surface…',
        category='Surfaces',
        keywords=('radiate', 'surface', 'parting', 'mold', 'pull'),
        contexts=_PART_CTX,
        description='Radiate a parting-line surface sheet along a pull direction.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.fillet_setback',
        kind='fillet_setback',
        title='Setback Fillet…',
        category='Features',
        keywords=('setback', 'fillet', 'corner', 'blend', 'class-a'),
        contexts=_PART_CTX,
        description='Apply a setback corner fillet to a face or edge selection.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.surface_sweep',
        kind='surface_sweep',
        title='Surface Sweep…',
        category='Surfaces',
        keywords=('surface', 'sweep', 'pipe', 'sheet', 'spine'),
        contexts=_PART_CTX,
        description='Sweep a profile wire along a 2D/3D path into an open surface.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.pattern_table',
        kind='pattern_table',
        title='Table-Driven Pattern…',
        category='Patterns',
        keywords=('pattern', 'table', 'csv', 'coordinates', 'array'),
        contexts=_PART_CTX,
        description='Pattern a feature or body across a coordinate table.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.insert_part',
        kind='insert_part',
        title='Insert Derived Part…',
        category='Features',
        keywords=('insert', 'part', 'derived', 'import', 'base'),
        contexts=_PART_CTX,
        description='Insert a derived base solid from another Part or .kenforma file.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.deform',
        kind='deform',
        title='Deform Face…',
        category='Features',
        keywords=('deform', 'freeform', 'push', 'pull', 'bulge', 'dimple'),
        contexts=_PART_CTX,
        description='Apply a localized point-push or pull freeform deformation.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.stud',
        kind='stud',
        title='Mounting Stud…',
        category='Features',
        keywords=('stud', 'pin', 'boss', 'undercut', 'chamfer'),
        contexts=_PART_CTX,
        description='Add a cylindrical mounting stud with optional undercut and chamfer.',
    ),
    PluginCommandSpec(
        cmd_id='plugin.snap_hook_groove',
        kind='snap_hook_groove',
        title='Snap Hook Groove…',
        category='Fastening Features',
        keywords=('snap', 'hook', 'groove', 'plastic', 'catch', 'pocket'),
        contexts=_PART_CTX,
        description='Cut a mating snap-hook receiver groove into a planar face.',
    ),
    # --- Analysis & Configuration Workbench Commands ---
    PluginCommandSpec(
        cmd_id='plugin.dfm_analysis_overlay',
        kind='dfm_analysis_overlay',
        title='DFM Face Overlay…',
        category='Evaluate',
        keywords=('dfm', 'draft', 'wall', 'thickness', 'manufacturability', 'overlay'),
        contexts=_PART_CTX,
        description='Run DFM manufacturability checks (draft, wall thickness, corners).',
    ),
    PluginCommandSpec(
        cmd_id='plugin.design_table_config',
        kind='design_table_config',
        title='Design Table Configuration…',
        category='Configurations',
        keywords=('design', 'table', 'configuration', 'family', 'variant', 'csv'),
        contexts=_PART_ASM_CTX,
        description='Define a parametric DesignTable of part/assembly configurations.',
    ),
)

_BY_ID: dict[str, PluginCommandSpec] = {s.cmd_id: s for s in PLUGIN_COMMAND_SPECS}
_BY_KIND: dict[str, PluginCommandSpec] = {s.kind: s for s in PLUGIN_COMMAND_SPECS}


def get_plugin_command(cmd_id: str) -> PluginCommandSpec:
    """Look up a ``PluginCommandSpec`` by ``cmd_id`` or short ``kind``."""
    spec = _BY_ID.get(cmd_id) or _BY_KIND.get(cmd_id)
    if spec is None:
        raise KeyError(f'Unknown plugin command: {cmd_id!r}')
    return spec


def emit_plugin_snippet(kind: str, **kwargs: Any) -> str:
    """Emit a deterministic, valid ``.kenforma`` Python snippet for ``kind``."""
    spec = get_plugin_command(kind)
    k = spec.kind
    var = str(kwargs.get('part_var', 'part'))
    face = str(kwargs.get('face', 'Block.top'))
    name = kwargs.get('name')

    def _name_arg(default: str) -> str:
        return repr(str(name) if name else default)

    if k == 'scale':
        factor = float(kwargs.get('factor', 1.25))
        return f"{var}.scale({factor:g}, name={_name_arg('Scale1')})"

    if k == 'dome':
        height_mm = float(kwargs.get('height_mm', 4.0))
        elliptical = bool(kwargs.get('elliptical', False))
        return (
            f"{var}.dome({face!r}, {height_mm:g} * mm, "
            f"elliptical={elliptical!r}, name={_name_arg('Dome1')})"
        )

    if k == 'filled_surface':
        continuity = str(kwargs.get('continuity', 'G0'))
        return (
            f"{var}.filled_surface({face!r}, "
            f"continuity={continuity!r}, name={_name_arg('FilledSurface1')})"
        )

    if k == 'indent':
        tool = str(kwargs.get('tool', 'Tool1'))
        thickness_mm = float(kwargs.get('thickness_mm', 2.0))
        clearance_mm = float(kwargs.get('clearance_mm', 0.5))
        return (
            f"{var}.indent({tool!r}, thickness={thickness_mm:g} * mm, "
            f"clearance={clearance_mm:g} * mm, name={_name_arg('Indent1')})"
        )

    if k == 'projected_curve':
        sketch = str(kwargs.get('sketch', 'profile'))
        return (
            f"{var}.projected_curve({sketch}, {face!r}, "
            f"name={_name_arg('ProjectedCurve1')})"
        )

    if k == 'split_line':
        plane_expr = str(kwargs.get('plane_expr', f'{var}.YZ_plane'))
        return (
            f"{var}.split_line({plane_expr}, {face!r}, "
            f"name={_name_arg('SplitLine1')})"
        )

    if k == 'variable_helix':
        return (
            f"{var}.variable_helix(["
            f"(2.0, 4.0 * mm, 10.0 * mm), "
            f"(2.0, 6.0 * mm, 12.0 * mm)], "
            f"name={_name_arg('VariableHelix1')})"
        )

    if k == 'center_of_mass':
        return f"{var}.center_of_mass(name={_name_arg('COM1')})"

    if k == 'split_part':
        plane_expr = str(kwargs.get('plane_expr', f'{var}.offset_plane({var}.XY_plane, 5.0 * mm)'))
        keep = str(kwargs.get('keep', 'both'))
        return (
            f"{var}.split_part({plane_expr}, keep={keep!r}, "
            f"name={_name_arg('SplitPart1')})"
        )

    if k == 'mirror_part':
        plane_expr = str(kwargs.get('plane_expr', f'{var}.YZ_plane'))
        merge = bool(kwargs.get('merge', True))
        return (
            f"{var}.mirror_part({plane_expr}, merge={merge!r}, "
            f"name={_name_arg('MirrorPart1')})"
        )

    if k == 'mid_surface':
        face_b = str(kwargs.get('face_b', 'Block.bottom'))
        return (
            f"{var}.mid_surface({face!r}, {face_b!r}, "
            f"name={_name_arg('MidSurface1')})"
        )

    if k == 'radiate_surface':
        dist_mm = float(kwargs.get('distance_mm', 10.0))
        return (
            f"{var}.radiate_surface({face!r}, (0.0, 0.0, 1.0), "
            f"{dist_mm:g} * mm, name={_name_arg('RadiateSurface1')})"
        )

    if k == 'fillet_setback':
        radius_mm = float(kwargs.get('radius_mm', 2.0))
        setback_mm = float(kwargs.get('setback_mm', 4.0))
        return (
            f"{var}.fillet_setback({face!r}, {radius_mm:g} * mm, "
            f"{setback_mm:g} * mm, name={_name_arg('FilletSetback1')})"
        )

    if k == 'surface_sweep':
        return (
            f"{var}.surface_sweep("
            f"[(0.0 * mm, 0.0 * mm, 0.0 * mm), (10.0 * mm, 0.0 * mm, 0.0 * mm)], "
            f"[(0.0 * mm, 0.0 * mm, 0.0 * mm), (0.0 * mm, 0.0 * mm, 20.0 * mm)], "
            f"name={_name_arg('SurfaceSweep1')})"
        )

    if k == 'pattern_table':
        target = str(kwargs.get('target', 'Block'))
        return (
            f"{var}.pattern_table({target!r}, "
            f"[(50.0 * mm, 0.0 * mm, 0.0 * mm), (0.0 * mm, 50.0 * mm, 0.0 * mm)], "
            f"merge=False, name={_name_arg('PatternTable1')})"
        )

    if k == 'insert_part':
        source_expr = str(kwargs.get('source_expr', "'examples/filleted_block.kenforma'"))
        return (
            f"{var}.insert_part({source_expr}, "
            f"offset=(50.0 * mm, 0.0 * mm, 0.0 * mm), "
            f"merge=False, name={_name_arg('InsertPart1')})"
        )

    if k == 'deform':
        disp_mm = float(kwargs.get('displacement_mm', 2.5))
        rad_mm = float(kwargs.get('radius_mm', 8.0))
        return (
            f"{var}.deform({face!r}, {disp_mm:g} * mm, "
            f"{rad_mm:g} * mm, name={_name_arg('Deform1')})"
        )

    if k == 'stud':
        diam_mm = float(kwargs.get('diameter_mm', 8.0))
        height_mm = float(kwargs.get('height_mm', 12.0))
        return (
            f"{var}.stud({face!r}, {diam_mm:g} * mm, {height_mm:g} * mm, "
            f"undercut_depth=0.8 * mm, chamfer=1.0 * mm, name={_name_arg('Stud1')})"
        )

    if k == 'snap_hook_groove':
        w_mm = float(kwargs.get('width_mm', 6.0))
        d_mm = float(kwargs.get('depth_mm', 3.0))
        l_mm = float(kwargs.get('hook_length_mm', 10.0))
        return (
            f"{var}.snap_hook_groove({face!r}, {w_mm:g} * mm, "
            f"{d_mm:g} * mm, {l_mm:g} * mm, clearance=0.3 * mm, "
            f"name={_name_arg('SnapHookGroove1')})"
        )

    if k == 'dfm_analysis_overlay':
        min_wall_mm = float(kwargs.get('min_wall_mm', 1.5))
        return (
            "from kenforma.analysis.dfm import run_dfm_report\n"
            f"dfm_report = run_dfm_report({var}, min_thickness={min_wall_mm:g} * mm)"
        )

    if k == 'design_table_config':
        return (
            "from kenforma.part.configurations import ConfigurationSpec, DesignTable\n"
            "design_table = DesignTable(configs=[\n"
            "    ConfigurationSpec(name='default', params={'depth': 10.0 * mm}),\n"
            "    ConfigurationSpec(name='tall', params={'depth': 20.0 * mm}),\n"
            "])"
        )

    raise KeyError(f'No snippet emitter for command kind: {k!r}')
