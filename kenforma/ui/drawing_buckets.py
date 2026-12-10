"""Drawing-context command buckets. Qt-free.

The §4 mapping from ``docs/design/drawing-bucketing-spec.md`` lives here
so menus, the toolbar, the palette and tests all read one table.
Part and assembly contexts do not consult it for visibility.

Lead's §9 decisions (2026-09-25) are encoded as the defaults below:
part markup is Ctrl+K-only, empty groups are omitted, there is no New
drawing row, and the ≤12 cap is the toolbar plus the active group's
visible verbs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

CONTEXT_PART = 'part'
CONTEXT_ASSEMBLY = 'assembly'
CONTEXT_DRAWING = 'drawing'

ALL_CONTEXTS = frozenset({CONTEXT_PART, CONTEXT_ASSEMBLY, CONTEXT_DRAWING})
# Hidden in a drawing; part and assembly menus stay as they are.
_PART = frozenset({CONTEXT_PART, CONTEXT_ASSEMBLY})
_ASSEMBLY = frozenset({CONTEXT_ASSEMBLY})
_DRAWING = frozenset({CONTEXT_DRAWING})

TIER_PRIMARY = 'primary'
TIER_OVERFLOW = 'overflow'
TIER_PALETTE = 'palette'
TIER_CONTEXT = 'context'
TIER_HIDE = 'hide'
TIER_APP = 'app'
TIER_PANEL = 'panel'
TIER_CHROME = 'chrome'
TIER_HEADING = 'heading'

BUCKET_LAYOUT = 'layout'
BUCKET_ANNOTATE = 'annotate'
BUCKET_TABLES = 'tables'
BUCKET_SHEET = 'sheet'
BUCKET_CHECK = 'check_export'

GROUP_ORDER = (
    BUCKET_LAYOUT,
    BUCKET_ANNOTATE,
    BUCKET_TABLES,
    BUCKET_SHEET,
    BUCKET_CHECK,
)

GROUP_LABELS = {
    BUCKET_LAYOUT: 'Layout',
    BUCKET_ANNOTATE: 'Annotate',
    BUCKET_TABLES: 'Tables',
    BUCKET_SHEET: 'Sheet',
    BUCKET_CHECK: 'Check & Export',
}

def qt_label(text: str) -> str:
    """Qt caption for ``MENU_TITLES`` only.

    Those titles carry mnemonics. An accelerator is '&' plus a letter
    ('&Layout', 'S&heet', '&Check'). A '&' that is not an accelerator
    and not already escaped is written '&&'. This leaves an existing
    '&&' alone.

    Verb labels are plain text, not mnemonics. Build their captions
    with :func:`verb_caption`, which escapes every '&'.
    """
    return re.sub(r'(?<!&)&(?![0-9A-Za-z&])', '&&', text or '')


def verb_caption(label: str) -> str:
    """Qt text for a plain verb or group label. Every '&' is literal.

    ``'GD&T'`` becomes ``'GD&&T'``. ``'Sheet size & scale'`` becomes
    ``'Sheet size && scale'``. Do not pass a ``MENU_TITLES`` string
    here: that would escape its mnemonic.
    """
    return (label or '').replace('&', '&&')


#: Drawing-menu submenu titles. ``&&`` is a literal ampersand. The strip
#: keeps :data:`GROUP_LABELS` (no mnemonics).
MENU_TITLES = {
    BUCKET_LAYOUT: '&Layout',
    BUCKET_ANNOTATE: '&Annotate',
    BUCKET_TABLES: '&Tables',
    BUCKET_SHEET: 'S&heet',
    BUCKET_CHECK: '&Check && Export',
}

#: App toolbar verbs that stay while a drawing is open. Draw moves to
#: the Annotate strip; sketch / extrude / mate / hole / fillet hide.
DRAWING_TOOLBAR_KEYS = ('new', 'open', 'save', 'run', 'search')

#: Everything visible at once: toolbar buttons + the active group's verbs.
VISIBLE_TOGETHER_LIMIT = 12
GROUP_VERB_LIMIT = 8

#: Extra Ctrl+K words for drawing commands whose title does not say them.
#: ``gd&t`` finds the GD&T command when GD&T is enabled. The PMI inspector
#: also carries that word.
DRAWING_COMMAND_KEYWORDS = {
    'gdt': ('gd&t',),
    'parts_list': ('bom', 'bill of materials'),
    'section_view': ('section view',),
    'detail_view': ('detail view',),
    'rebuild_report': ('rebuild', 'associative'),
    'check_drawing': ('check drawing', 'findings', 'coverage', 'release'),
    'revision_block': ('revision block',),
    'revise': ('revision', 'add revision', 'rev', 'ecn'),
    'units': ('units', 'inch', 'mm', 'dual dimensions'),
}

#: Ctrl+K stem, when it is not the harvested title. ``revision`` ranks
#: Revise… ahead of Revision history; ``revision block`` keeps the table.
DRAWING_COMMAND_STEMS = {
    'revise': 'revision',
}

#: Daily sheet commands, in menu order, with a separator between groups.
#: Eleven direct commands. The strip still shows each group's own row.
EVERYDAY_GROUPS = (
    ('standard_layout', 'base_view', 'section_view', 'detail_view'),
    ('_suggest_action', 'dimension', 'gdt', 'datum_symbol'),
    ('parts_list', 'balloon'),
    ('_export_pdf_action',),
)
EVERYDAY_IDS = tuple(
    command_id for group in EVERYDAY_GROUPS for command_id in group
)

#: Menu text when it differs from the verb label. ``note`` is menu-only:
#: the strip and the catalog keep ``Note``. Verb captions escape '&'
#: in :func:`verb_caption`; this table is not an escape hatch.
MENU_LABELS = {
    'note': 'General notes…',
    'revision_block': 'Revision history',
    'revise': 'Revise…',
}

#: Words on the caption above the diagnostic rows. The row cannot be
#: triggered.
ADVANCED_SECTION = 'Advanced'
#: Command id of that caption. It is not a verb and stays out of Ctrl+K.
ADVANCED_CAPTION_ID = 'drawing:advanced-caption'

#: Caption of the Drawing menu's More commands row. That row is the
#: palette's own Ctrl+K action, so one shortcut owner serves the
#: Drawing menu and the Edit menu.
MORE_COMMANDS_STEM = 'More commands…'


#: Sheet furniture that is not a top-level command. Parts list is on
#: top, so Tables would be a one-item submenu and is not drawn.
MENU_BUCKET_OVERRIDE = {
    'revision_block': BUCKET_SHEET,
    'note': BUCKET_SHEET,
}

#: Diagnostic rows. They stay on the menu, under Advanced, in this order.
EXPERT_MENU_ORDER = (
    '_toggle_viewport',
    '_named_faces_action',
    '_suggest_view_action',
    '_pmi_action',
    'stale_part_refs',
)
EXPERT_IDS = frozenset(EXPERT_MENU_ORDER)

PART_SUFFIX = ' (part)'

PROP_CONTEXTS = 'kenforma_contexts'
PROP_DRAWING = 'kenforma_drawing'
PROP_COMMAND_ID = 'kenforma_command_id'


@dataclass(frozen=True)
class Bucket:
    """One §4 row."""

    command_id: str
    contexts: frozenset[str]
    drawing_bucket: str | None
    drawing_tier: str
    label: str = ''
    palette_key: str = ''
    toolbar_key: str = ''
    action_attr: str = ''
    part_markup: bool = False
    menu_group: str = ''
    #: Strip / drawing-menu text when it should differ from ``label``.
    short_label: str = ''

    def display_label(self) -> str:
        return self.short_label or self.label or self.command_id


def _b(command_id, *, contexts=ALL_CONTEXTS, bucket=None, tier=TIER_APP,
       label='', palette_key='', toolbar_key='', action_attr='',
       part_markup=False, menu_group='', short_label=''):
    return Bucket(
        command_id=command_id,
        contexts=contexts,
        drawing_bucket=bucket,
        drawing_tier=tier,
        label=label,
        palette_key=palette_key,
        toolbar_key=toolbar_key,
        action_attr=action_attr,
        part_markup=part_markup,
        menu_group=menu_group,
        short_label=short_label,
    )


def _hide(command_id, label, *, menu_group='', action_attr='', palette_key='',
          toolbar_key=''):
    return _b(
        command_id, contexts=_PART, tier=TIER_HIDE, label=label,
        menu_group=menu_group, action_attr=action_attr,
        palette_key=palette_key, toolbar_key=toolbar_key,
    )


def _mark(command_id, label):
    return _hide(command_id, label, menu_group='Drawing')


# ── §4 rows ──────────────────────────────────────────────────────────────────

_MARK_AS = (
    ('_place_nts_from_menu', 'Mark as not to scale…'),
    ('_place_sl_from_menu', 'Mark as MAX / MIN…'),
    ('_place_nx_from_menu', 'Mark as nX…'),
    ('_place_st_from_menu', 'Mark as ST…'),
    ('_place_al_from_menu', 'Mark as arc length…'),
    ('_place_sph_from_menu', 'Mark as spherical…'),
    ('_place_cr_from_menu', 'Mark as CR…'),
    ('_place_sq_from_menu', 'Mark as square…'),
    ('_place_dp_from_menu', 'Mark as deep…'),
    ('_place_cb_from_menu', 'Mark as counterbore…'),
    ('_place_cs_from_menu', 'Mark as countersink…'),
    ('_place_sf_from_menu', 'Mark as spotface…'),
    ('_place_tp_from_menu', 'Mark as taper…'),
    ('_place_slo_from_menu', 'Mark as slope…'),
    ('_place_chf_from_menu', 'Mark as chamfer…'),
    ('_place_thr_from_menu', 'Mark as thru…'),
    ('_place_typ_from_menu', 'Mark as TYP…'),
    ('_place_eqsp_from_menu', 'Mark as EQ SP…'),
    ('_place_cf_from_menu', 'Mark as CF…'),
    ('_place_btw_from_menu', 'Mark as between…'),
    ('_place_aa_from_menu', 'Mark as all around…'),
    ('_place_ao_from_menu', 'Mark as all over…'),
    ('_place_le_from_menu', 'Mark as leader-elbow…'),
    ('_place_dc_from_menu', 'Mark as double-circle…'),
    ('_place_cfh_from_menu', 'Mark as CF hexagon…'),
    ('_place_btwe_from_menu', 'Mark as between A/B…'),
    ('_place_dtt_from_menu', 'Mark as datum target…'),
    ('_place_cfc_from_menu', 'Mark as composite FCF…'),
    ('_place_mdt_from_menu', 'Mark as movable datum target…'),
    ('_place_env_from_menu', 'Mark as envelope…'),
    ('_place_fs_from_menu', 'Mark as free state…'),
    ('_place_prj_from_menu', 'Mark as projected…'),
    ('_place_ind_from_menu', 'Mark as independency…'),
    ('_place_tpl_from_menu', 'Mark as tangent plane…'),
    ('_place_udp_from_menu', 'Mark as unequally disposed…'),
    ('_place_trl_from_menu', 'Mark as translation…'),
    ('_place_ftl_from_menu', 'Mark as FCF translation…'),
    ('_place_fud_from_menu', 'Mark as FCF unequally disposed…'),
    ('_place_fudo_from_menu', 'Mark as FCF unequally disposed offset…'),
    ('_place_ftp_from_menu', 'Mark as FCF tangent plane…'),
    ('_place_fdv_from_menu', 'Mark as FCF derived…'),
    ('_place_fub_from_menu', 'Mark as FCF unit-basis…'),
    ('_place_fav_from_menu', 'Mark as FCF average…'),
    ('_place_frf_from_menu', 'Mark as FCF reference…'),
    ('_place_fba_from_menu', 'Mark as FCF basic…'),
    ('_place_ref_from_menu', 'Mark as reference…'),
    ('_place_bas_from_menu', 'Mark as basic…'),
    ('_place_drv_from_menu', 'Mark as derived…'),
    ('_place_ub_from_menu', 'Mark as unit-basis…'),
    ('_place_avg_from_menu', 'Mark as average…'),
    ('_place_mmc_from_menu', 'Mark as MMC / LMC…'),
    ('_place_dia_from_menu', 'Mark as diametral…'),
    ('_place_dmmc_from_menu', 'Mark as datum MMC / LMC…'),
    ('_place_aro_from_menu', 'Mark as arrows outside…'),
    ('_place_lim_from_menu', 'Mark as limit…'),
    ('_place_udo_from_menu', 'Mark as unequally disposed offset…'),
    ('_place_pm_from_menu', 'Mark as plus-minus…'),
    ('_place_apm_from_menu', 'Mark as asymmetric plus/minus…'),
    ('_place_dsz_from_menu', 'Mark as diametral size…'),
    ('_place_msz_from_menu', 'Mark as MMC / LMC size…'),
    ('_place_sth_from_menu', 'Mark as ST hexagon…'),
    ('_place_ori_from_menu', 'Mark as origin circle…'),
    ('_place_chn_from_menu', 'Mark as chain form…'),
    ('_place_bsl_from_menu', 'Mark as baseline form…'),
    ('_place_odn_from_menu', 'Mark as ordinate form…'),
    ('_place_tld_from_menu', 'Mark as through-line diameter…'),
    ('_place_hcs_from_menu', 'Mark as hole callout…'),
    ('_place_aar_from_menu', 'Mark as angular arc…'),
    ('_place_rad_from_menu', 'Mark as radial…'),
    ('_place_dlf_from_menu', 'Mark as diametral form…'),
    ('_place_lnf_from_menu', 'Mark as linear form…'),
    ('_place_ofs_from_menu', 'Mark as offset span…'),
    ('_place_dln_from_menu', 'Mark as dimension line…'),
    ('_place_ars_from_menu', 'Mark as arrowed span…'),
    ('_place_rml_from_menu', 'Mark as rim leader…'),
    ('_place_crl_from_menu', 'Mark as circular leader…'),
    ('_place_lsp_from_menu', 'Mark as linear span…'),
    ('_place_oah_from_menu', 'Mark as origin arrowhead…'),
    ('_place_afl_from_menu', 'Mark as adjacent-feature line…'),
    ('_place_sos_from_menu', 'Mark as shared-origin stack…'),
    ('_place_ors_from_menu', 'Mark as opposite-rim span…'),
)

_SKETCH = (
    ('sketch:Pick a Face', 'Pick a Face', '_sketch_on_plane_action', 'sketch'),
    ('sketch:XY plane', 'XY plane', '', ''),
    ('sketch:XZ plane', 'XZ plane', '', ''),
    ('sketch:YZ plane', 'YZ plane', '', ''),
    ('sketch:On Selected Face', 'On Selected Face', '_sketch_face_action', ''),
    ('sketch:Draw Line / Circle', 'Draw Line / Circle', '', ''),
    ('sketch:Draw Arc', 'Draw Arc', '', ''),
    ('sketch:Draw Rectangle', 'Draw Rectangle', '', ''),
    ('sketch:Draw Center Rectangle', 'Draw Center Rectangle', '', ''),
    ('sketch:Draw Polygon', 'Draw Polygon', '', ''),
    ('sketch:Draw Regular Polygon', 'Draw Regular Polygon', '', ''),
    ('sketch:Draw Slot', 'Draw Slot', '', ''),
    ('sketch:Draw Centre-point Slot', 'Draw Centre-point Slot', '', ''),
    ('sketch:Draw Spline', 'Draw Spline', '', ''),
    ('sketch:Draw Ellipse', 'Draw Ellipse', '', ''),
    ('sketch:Snap', 'Snap (S)', '_sketch_snap_action', ''),
    ('sketch:Construction', 'Construction', '_sketch_construction_action', ''),
    ('sketch:Mirror Entities', 'Mirror Entities', '_sketch_mirror_action', ''),
    ('sketch:Offset Entities', 'Offset Entities', '_sketch_offset_action', ''),
    ('sketch:Import DXF', 'Import DXF…', '_import_dxf_sketch_action', ''),
    ('sketch:Sketch Fillet', 'Sketch Fillet', '', ''),
    ('sketch:Sketch Chamfer', 'Sketch Chamfer', '', ''),
    ('sketch:Horizontal', 'Horizontal', '', ''),
    ('sketch:Vertical', 'Vertical', '', ''),
    ('sketch:Equal', 'Equal', '', ''),
    ('sketch:Parallel', 'Parallel', '', ''),
    ('sketch:Perpendicular', 'Perpendicular', '', ''),
    ('sketch:Midpoint', 'Midpoint', '', ''),
    ('sketch:Coincident', 'Coincident', '', ''),
    ('sketch:Concentric', 'Concentric', '', ''),
    ('sketch:Symmetric', 'Symmetric', '', ''),
    ('sketch:Distance', 'Distance', '', ''),
    ('sketch:Trim Line', 'Trim Line', '', ''),
    ('sketch:Extend Line', 'Extend Line', '', ''),
    ('sketch:Split Line', 'Split Line', '', ''),
    ('sketch:Display/Delete Relations', 'Display/Delete Relations',
     '_display_delete_relations_action', 'display_delete_relations'),
    ('sketch:Add Relations Automatically', 'Add Relations Automatically',
     '_add_relations_automatically_action', 'add_relations_automatically'),
    ('sketch:Repair Sketch', 'Repair Sketch…',
     '_repair_sketch_action', 'repair_sketch'),
    ('sketch:Exit Sketch', 'Exit Sketch', '_sketch_clear_action', ''),
)

_SECTION = (
    ('section:XY plane (look down Z)', 'XY plane (look down Z)', ''),
    ('section:XZ plane (look down Y)', 'XZ plane (look down Y)', ''),
    ('section:YZ plane (look down X)', 'YZ plane (look down X)', ''),
    ('section:Through Selected Face', 'Through Selected Face',
     '_section_face_action'),
    ('section:Drag the Cut', 'Drag the Cut', '_section_drag_action'),
    ('section:Flip the Cut', 'Flip the Cut', '_section_flip_action'),
    ('section:Clear the Cut', 'Clear the Cut', '_section_clear_action'),
)


def _build_buckets() -> tuple[Bucket, ...]:
    rows = [
        _b('_new_action', label='New', palette_key='new', toolbar_key='new',
           action_attr='_new_action'),
        _b('_open_action', label='Open', palette_key='open', toolbar_key='open',
           action_attr='_open_action'),
        _b('_save_action', label='Save', palette_key='save', toolbar_key='save',
           action_attr='_save_action'),
        _b('_run_action', label='Run', palette_key='run', toolbar_key='run',
           action_attr='_run_action'),
        _b('_search_action', label='Command palette', palette_key='search',
           toolbar_key='search', action_attr='_search_action',
           short_label='Command'),
        _b('_close_action', label='Close', palette_key='close',
           action_attr='_close_action'),
        _b('save_document_as', label='Save As', palette_key='save_as'),
        _b('set_projects_dir', label='Set Projects Directory…'),
        _b('close', label='Exit', palette_key='exit'),
        _b('_recent_menu', label='Open Recent'),
        _b('_insert_part_action', label='Insert part…',
           palette_key='insert_part', action_attr='_insert_part_action',
           contexts=_ASSEMBLY),
        _b('_insert_new_part_action', label='Insert new part…',
           palette_key='new_part_in_context',
           action_attr='_insert_new_part_action', contexts=_ASSEMBLY),
        _b('_insert_assembly_action', label='Insert Assembly…',
           palette_key='insert_assembly',
           action_attr='_insert_assembly_action', contexts=_ASSEMBLY),
        _b('_import_dxf_action', label='Import DXF…',
           palette_key='import_dxf', action_attr='_import_dxf_action',
           contexts=_PART),
        _b('_import_step', label='Import STEP…',
           palette_key='import_step', contexts=_PART),
        _b('_import_iges', label='Import IGES…',
           palette_key='import_iges', contexts=_PART),
        _hide('recent_placeholder', '(no recent files)'),
        _b('_undo_action', label='Undo', palette_key='undo',
           action_attr='_undo_action'),
        _b('_redo_action', label='Redo', palette_key='redo',
           action_attr='_redo_action'),
        _b('_commit_action', label='Commit…', palette_key='commit',
           action_attr='_commit_action'),
        _b('_commit_and_push', label='Commit Push…', palette_key='commit_push'),
        _b('_show_git_log', label='Log', palette_key='git_log'),
        _b('start_hour_path_tour', label='Hour path', palette_key='hour_path',
           menu_group='Help'),
        _b('_show_shortcuts', label='Keyboard Shortcuts',
           palette_key='shortcuts'),
        _b('_show_gl_diagnostics', label='OpenGL Diagnostics', tier=TIER_PALETTE),
        _b('open_hour_path_sample', label='Open hour-path sample',
           palette_key='open_hour_sample', tier=TIER_PALETTE),
        _b('open_sample_bracket', label='Open sample bracket',
           palette_key='open_bracket', tier=TIER_PALETTE),
        _b('_auto_run_cb', label='Auto-run', palette_key='auto_run',
           tier=TIER_PALETTE),
        _hide('_run_solve', 'Run with Solve', palette_key='run_solve'),
        _b('_export_pdf_action', label='Export PDF…', palette_key='export_pdf',
           action_attr='_export_pdf_action', bucket=BUCKET_CHECK,
           tier=TIER_PRIMARY),
        _b('_export_svg_action', label='Export SVG…', palette_key='export_svg',
           action_attr='_export_svg_action', bucket=BUCKET_CHECK,
           tier=TIER_PRIMARY),
        _b('_export_step', label='Export STEP…', palette_key='export_step',
           tier=TIER_PALETTE, bucket=BUCKET_CHECK),
        _b('_export_iges', label='Export IGES…', palette_key='export_iges',
           contexts=_PART),
        _b('_toggle_viewport', label='Toggle Viewport', bucket=BUCKET_LAYOUT,
           tier=TIER_OVERFLOW, short_label='Toggle viewport'),
        # Same Ctrl+E as View → Show Code Editor (#2553). The View menu
        # is hidden in a drawing; this row stays enabled so the window
        # shortcut is the only binding and still toggles the editor.
        _b('_code_editor_action', label='Show Code Editor',
           action_attr='_code_editor_action', menu_group='View'),
        _b('_home_action', label='Home', palette_key='home',
           action_attr='_home_action', bucket=BUCKET_LAYOUT, tier=TIER_CONTEXT),
        _b('_fit_action', label='Fit', palette_key='fit',
           action_attr='_fit_action', bucket=BUCKET_LAYOUT, tier=TIER_CONTEXT),
        _hide('_normal_to_action', 'Normal To', palette_key='normal_to',
              action_attr='_normal_to_action'),
        _b('_insert_face_action', label='Insert face id',
           palette_key='insert_face', action_attr='_insert_face_action',
           bucket=BUCKET_LAYOUT, tier=TIER_CONTEXT),
        _hide('_mate_action', 'Mate Two Faces', palette_key='mate',
              toolbar_key='mate', action_attr='_mate_action'),
        _b('_named_faces_action', label='Named Faces', palette_key='named_faces',
           action_attr='_named_faces_action', bucket=BUCKET_LAYOUT,
           tier=TIER_OVERFLOW, short_label='Named faces'),
        _hide('_feature_dag_action', 'Feature DAG', palette_key='feature_dag',
              action_attr='_feature_dag_action'),
        _hide('_jarvis_action', 'JARVIS', palette_key='jarvis',
              action_attr='_jarvis_action'),
        _b('_hour_path_action', label='Hour path', action_attr='_hour_path_action',
           menu_group='View', tier=TIER_PALETTE, short_label='Hour path panel'),
        _hide('_interference_action', 'Interference', palette_key='interference',
              action_attr='_interference_action'),
        _hide('_configuration_action', 'Configurations',
              palette_key='configuration',
              action_attr='_configuration_action'),
        _hide('_explode_action', 'Exploded Views',
              palette_key='explode',
              action_attr='_explode_action'),
        _b('_pmi_action', label='PMI', palette_key='pmi',
           action_attr='_pmi_action', bucket=BUCKET_CHECK, tier=TIER_OVERFLOW,
           short_label='PMI inspector'),
        _b('rebuild_report', label='Rebuild report', palette_key='rebuild_report',
           bucket=BUCKET_CHECK, tier=TIER_OVERFLOW, contexts=_DRAWING),
        _b('check_drawing', label='Check Drawing', palette_key='check_drawing',
           action_attr='_check_drawing_action', bucket=BUCKET_CHECK,
           tier=TIER_OVERFLOW, contexts=_DRAWING),
        _hide('_presentation_action', 'Presentation PMI',
              action_attr='_presentation_action'),
        _hide('_mate_distance_action', 'Mate distances',
              action_attr='_mate_distance_action'),
        _b('_suggest_view_action', label='Suggest Dimensions Panel',
           action_attr='_suggest_view_action', bucket=BUCKET_ANNOTATE,
           tier=TIER_OVERFLOW, short_label='Suggest panel'),
        _b('_pick_selection_tint', label='Selection Tint…', tier=TIER_PALETTE),
        _b('_pick_highlight_tint', label='Highlight Tint…', tier=TIER_PALETTE),
        _b('_pick_part_tint', label='Part Tint…', tier=TIER_PALETTE),
    ]
    for command_id, label, attr in _SECTION:
        rows.append(_hide(command_id, label, menu_group='Section',
                          action_attr=attr))
    for command_id, label, attr, palette_key in _SKETCH:
        rows.append(_hide(
            command_id, label, menu_group='Sketch on Plane',
            action_attr=attr, palette_key=palette_key,
        ))
    rows.append(_hide('toolbar:sketch', 'Sketch', toolbar_key='sketch'))
    rows.append(_hide('ctx:sketch_on_face', 'Sketch on this face'))
    for key, label in (
        ('box:Auto', 'Auto'),
        ('box:Instances', 'Instances'),
        ('box:Faces', 'Faces'),
        ('box:Edges', 'Edges'),
        ('box:Select through', 'Select through'),
        ('box:Lasso', 'Lasso'),
    ):
        rows.append(_hide(key, label, menu_group='Box-select'))
    rows.extend((
        _hide('_ref_axis_action', 'Axis…', palette_key='ref_axis',
              action_attr='_ref_axis_action', menu_group='Reference Geometry'),
        _hide('_ref_point_action', 'Point…', palette_key='ref_point',
              action_attr='_ref_point_action', menu_group='Reference Geometry'),
        _hide('_ref_csys_action', 'Coordinate System…', palette_key='ref_csys',
              action_attr='_ref_csys_action', menu_group='Reference Geometry'),
        _hide('_ref_plane_points_action', 'Plane Through 3 Points…',
              palette_key='ref_plane_points',
              action_attr='_ref_plane_points_action',
              menu_group='Reference Geometry'),
        _hide('_ref_plane_curve_action', 'Plane Normal to Curve…',
              palette_key='ref_plane_curve',
              action_attr='_ref_plane_curve_action',
              menu_group='Reference Geometry'),
        _hide('_hole_action', 'Hole Wizard', palette_key='hole', toolbar_key='hole',
              action_attr='_hole_action'),
        _hide('_fillet_action', 'Fillet…', palette_key='fillet',
              toolbar_key='fillet', action_attr='_fillet_action'),
        _hide('_place_chamfer_from_menu', 'Chamfer…', palette_key='chamfer'),
        _hide('_place_rib_from_menu', 'Rib…', palette_key='rib'),
        _hide('_place_draft_from_menu', 'Draft…', palette_key='draft'),
        _hide('_place_shell_from_menu', 'Shell…', palette_key='shell',
              action_attr='_shell_action'),
        _hide('_place_thicken_from_menu', 'Thicken…', palette_key='thicken'),
        _hide('_place_offset_face_from_menu', 'Offset Face…',
              palette_key='offset_face'),
        _hide('_place_delete_face_from_menu', 'Delete Face…',
              palette_key='delete_face'),
        _hide('_place_color_from_menu', 'Paint this face…',
              palette_key='paint_face'),
        _hide('_place_alias_from_menu', 'Name this face…',
              palette_key='name_face'),
        _hide('_edit_selected_feature', 'Edit Feature…',
              palette_key='edit_feature'),
        _hide('_rename_selected_feature', 'Rename Feature…',
              palette_key='rename_feature'),
        _hide('_suppress_selected_feature', 'Suppress feature',
              palette_key='suppress_feature', action_attr='_suppress_action'),
        _hide('_move_selected_feature_up', 'Move Up'),
        _hide('_move_selected_feature_down', 'Move Down'),
        _hide('_extrude_action', 'Extrude', palette_key='extrude',
              toolbar_key='extrude', action_attr='_extrude_action'),
        _hide('_sweep_action', 'Sweep…', palette_key='sweep'),
        _b('_suggest_action', label='Suggest dimensions…', palette_key='draw',
           toolbar_key='draw', action_attr='_suggest_action',
           bucket=BUCKET_ANNOTATE, tier=TIER_PRIMARY,
           short_label='Suggest dimensions'),
        _b('_place_datum_from_menu', label='Mark as datum…',
           palette_key='mark_datum', bucket=BUCKET_ANNOTATE, tier=TIER_PALETTE,
           part_markup=True),
        _b('_place_tolerance_from_menu', label='Declare tolerance…',
           palette_key='declare_tolerance', bucket=BUCKET_ANNOTATE,
           tier=TIER_PALETTE, part_markup=True),
        _b('_place_dimension_from_menu', label='Declare dimension…',
           palette_key='declare_dimension', bucket=BUCKET_ANNOTATE,
           tier=TIER_PALETTE, part_markup=True),
        _b('_place_present_from_menu', label='Place PMI here…',
           palette_key='place_pmi', bucket=BUCKET_ANNOTATE, tier=TIER_PALETTE,
           part_markup=True),
    ))
    rows.extend(_mark(command_id, label) for command_id, label in _MARK_AS)
    rows.extend((
        _b('viewport:mode_chip', label='DRAWING', bucket=BUCKET_LAYOUT,
           tier=TIER_CHROME, short_label='DRAWING'),
        _b('drawing:configuration', label='Part configuration',
           bucket=BUCKET_LAYOUT, tier=TIER_CHROME, contexts=_DRAWING,
           short_label='Configuration'),
        _b('viewport:tabs', label='Sheet | 3D', bucket=BUCKET_LAYOUT,
           tier=TIER_PRIMARY, palette_key='sheet_3d',
           contexts=_DRAWING),
        _b('drawing_preview:move', label='Edit sheet', bucket=BUCKET_LAYOUT,
           tier=TIER_PRIMARY, palette_key='edit_sheet', contexts=_DRAWING),
        _b('drawing_preview:fit', label='Fit sheet', bucket=BUCKET_LAYOUT,
           tier=TIER_PRIMARY, palette_key='fit_sheet', contexts=_DRAWING),
        _b('drawing_preview:1to1', label='1:1', bucket=BUCKET_LAYOUT,
           tier=TIER_PRIMARY, palette_key='actual_size', contexts=_DRAWING,
           short_label='1:1'),
        # §3.2: Ctrl+K only. On the Annotate strip they are two of ten
        # primaries once unit B is loaded, and Surface finish, Balloon,
        # and Hole callout spill into More…. ``insert_all`` stays in
        # the blank drawing Ctrl+K list.
        _b('suggest:insert_all', label='Insert all', bucket=BUCKET_ANNOTATE,
           tier=TIER_PALETTE, palette_key='insert_all', contexts=_DRAWING),
        _b('suggest:copy_all', label='Copy all', bucket=BUCKET_ANNOTATE,
           tier=TIER_PALETTE, palette_key='copy_all', contexts=_DRAWING),
        _b('suggest:rerun', label='Re-run after insert', bucket=BUCKET_ANNOTATE,
           tier=TIER_PANEL),
        _b('suggest:row_insert', label='Insert before export',
           bucket=BUCKET_ANNOTATE, tier=TIER_CONTEXT),
        _b('suggest:row_copy', label='Copy this block',
           bucket=BUCKET_ANNOTATE, tier=TIER_CONTEXT),
        _b('ctx:copy_face_id', label='Copy face id', bucket=BUCKET_LAYOUT,
           tier=TIER_CONTEXT),
        _b('ctx:insert_face_id', label='Insert face id at cursor',
           bucket=BUCKET_LAYOUT, tier=TIER_CONTEXT),
        _hide('ctx:rename_face', 'Rename face…'),
        _hide('ctx:section_face', 'Section through this face'),
        _b('ctx:properties', label='Properties…', bucket=BUCKET_LAYOUT,
           tier=TIER_CONTEXT),
        _b('ctx:copy_edge_id', label='Copy edge id', bucket=BUCKET_LAYOUT,
           tier=TIER_CONTEXT),
        _b('ctx:insert_edge_id', label='Insert edge id at cursor',
           bucket=BUCKET_LAYOUT, tier=TIER_CONTEXT),
        _hide('ctx:drag_dimension', 'Drag dimension'),
        _hide('ctx:drag_depth', 'Drag depth'),
        _hide('ctx:transparent', 'Transparent'),
        _b('ctx:open_part', label='Open part to edit', bucket=BUCKET_LAYOUT,
           tier=TIER_CONTEXT),
        _hide('tree:rollback', 'Rebuild from'),
        _hide('tree:rebuild_all', 'Rebuild all'),
        _hide('tree:step_back', 'step back'),
        _hide('tree:step_fwd', 'step forward'),
        _hide('numpad:1 Front', 'Front'),
        _hide('numpad:3 Right', 'Right'),
        _hide('numpad:7 Top', 'Top'),
        _hide('numpad:0 Iso', 'Iso'),
    ))
    return tuple(rows)


BUCKETS: tuple[Bucket, ...] = _build_buckets()

BY_ID: dict[str, Bucket] = {row.command_id: row for row in BUCKETS}
BY_PALETTE: dict[str, Bucket] = {
    row.palette_key: row for row in BUCKETS if row.palette_key
}
BY_TOOLBAR: dict[str, Bucket] = {
    row.toolbar_key: row for row in BUCKETS if row.toolbar_key
}
BY_ATTR: dict[str, Bucket] = {
    row.action_attr: row for row in BUCKETS if row.action_attr
}

#: Most-used first within each group. Q6 demotes the tail of this order.
STRIP_ORDER: tuple[str, ...] = (
    'drawing_preview:move',
    'drawing_preview:fit',
    'drawing_preview:1to1',
    'viewport:tabs',
    '_named_faces_action',
    '_toggle_viewport',
    '_suggest_action',
    '_suggest_view_action',
    '_export_pdf_action',
    '_export_svg_action',
    '_pmi_action',
    'rebuild_report',
    'check_drawing',
)


def _label_index() -> dict[str, list[Bucket]]:
    index: dict[str, list[Bucket]] = {}
    for row in BUCKETS:
        if not row.label:
            continue
        index.setdefault(row.label.casefold(), []).append(row)
    return index


BY_LABEL = _label_index()


@dataclass(frozen=True)
class StripVerb:
    """One verb the drawing strip or Drawing menu can show."""

    id: str
    label: str
    bucket: str
    tier: str


def bucket_for(command_id: str) -> Bucket | None:
    return BY_ID.get(command_id)


def bucket_for_palette_key(key: str) -> Bucket | None:
    return BY_PALETTE.get(key)


def bucket_for_toolbar_key(key: str) -> Bucket | None:
    return BY_TOOLBAR.get(key)


def bucket_for_attr(attr: str) -> Bucket | None:
    return BY_ATTR.get(attr)


def bucket_for_menu_label(label: str, group: str = '') -> Bucket | None:
    hits = BY_LABEL.get((label or '').strip().casefold(), ())
    if not hits:
        return None
    if len(hits) == 1:
        return hits[0]
    group_cf = (group or '').casefold()
    grouped = [row for row in hits if row.menu_group.casefold() == group_cf]
    if len(grouped) == 1:
        return grouped[0]
    return None


def toolbar_keys_for(context: str) -> tuple[str, ...]:
    """Toolbar keys that stay visible in ``context``.

    Part and assembly keep the full primary toolbar. A drawing keeps
    the five app verbs; Draw lives on the Annotate strip instead.
    """
    if context == CONTEXT_DRAWING:
        return DRAWING_TOOLBAR_KEYS
    from kenforma.ui.primary_chrome import primary_keys
    return primary_keys()


def drawing_toolbar_count() -> int:
    return len(DRAWING_TOOLBAR_KEYS)


def strip_verb_cap(toolbar_count: int) -> int:
    """How many verbs the active group may show beside that toolbar."""
    room = VISIBLE_TOGETHER_LIMIT - max(0, int(toolbar_count))
    return max(0, min(GROUP_VERB_LIMIT, room))


def _order_by_use(verbs: list[StripVerb], mru_ids) -> list[StripVerb]:
    """Pinned order, with ``mru_ids`` (most recent first) moved to the front."""
    by_id = {verb.id: verb for verb in verbs}
    front: list[StripVerb] = []
    seen: set[str] = set()
    for key in mru_ids or ():
        verb = by_id.get(key)
        if verb is None or verb.id in seen:
            continue
        front.append(verb)
        seen.add(verb.id)
    return front + [verb for verb in verbs if verb.id not in seen]


def split_group(verbs: list[StripVerb], *, toolbar_count: int,
                mru_ids=()) -> tuple[list[StripVerb], list[StripVerb]]:
    """Visible verbs and the More… tail for one group.

    Primaries are most-used first (pinned, optionally MRU-adjusted).
    The visible count is ``min(8, 12 - toolbar_count)``. Least-used
    primaries join More… ahead of verbs that were already overflow.
    """
    primaries = [verb for verb in verbs if verb.tier == TIER_PRIMARY]
    overflow = [verb for verb in verbs if verb.tier == TIER_OVERFLOW]
    ordered = _order_by_use(primaries, mru_ids)
    cap = strip_verb_cap(toolbar_count)
    shown = ordered[:cap]
    demoted = ordered[cap:]
    return shown, list(demoted) + overflow


def load_drawing_verbs() -> list:
    """Unit B's descriptors, or ``[]`` until that module exists."""
    try:
        from kenforma.drawing.commands import drawing_verbs
    except ImportError:
        return []
    try:
        found = drawing_verbs()
    except Exception:
        return []
    if not found:
        return []
    return list(found)


def builtin_strip_verbs() -> list[StripVerb]:
    verbs: list[StripVerb] = []
    for command_id in STRIP_ORDER:
        row = BY_ID.get(command_id)
        if row is None or row.drawing_bucket is None:
            continue
        if row.drawing_tier not in (TIER_PRIMARY, TIER_OVERFLOW):
            continue
        verbs.append(StripVerb(
            id=row.command_id,
            label=row.display_label(),
            bucket=row.drawing_bucket,
            tier=row.drawing_tier,
        ))
    return verbs


def merged_strip_verbs(extra=None) -> list[StripVerb]:
    """Built-in drawing verbs plus whatever unit B has registered.

    ``extra is None`` imports ``drawing_verbs()`` (guarded). Pass a list
    to test a future Tables or Sheet group without that module.
    """
    verbs = builtin_strip_verbs()
    seen = {verb.id for verb in verbs}
    found = load_drawing_verbs() if extra is None else extra
    for item in found:
        command_id = str(getattr(item, 'id', '') or '')
        bucket = getattr(item, 'bucket', None)
        tier = getattr(item, 'tier', TIER_PRIMARY)
        label = str(getattr(item, 'label', '') or command_id)
        if (not command_id or command_id in seen
                or bucket not in GROUP_LABELS
                or tier not in (TIER_PRIMARY, TIER_OVERFLOW)):
            continue
        verbs.append(StripVerb(
            id=command_id, label=label, bucket=bucket, tier=tier,
        ))
        seen.add(command_id)
    return verbs


def verbs_in_group(verbs: list[StripVerb], bucket: str) -> list[StripVerb]:
    return [verb for verb in verbs if verb.bucket == bucket]


def menu_bucket(verb) -> str:
    """Bucket the Drawing menu uses. Revision table sits under Sheet."""
    return MENU_BUCKET_OVERRIDE.get(getattr(verb, 'id', ''), verb.bucket)


def verbs_for_menu(verbs: list[StripVerb], bucket: str) -> list[StripVerb]:
    """Primary then overflow, everyday and advanced rows set aside.

    Advanced rows are placed under their own separator. Revision table
    is the last sheet primary.
    """
    group = [
        verb for verb in verbs
        if menu_bucket(verb) == bucket and verb.id not in EVERYDAY_IDS
        and verb.id not in EXPERT_IDS
        and verb.tier in (TIER_PRIMARY, TIER_OVERFLOW)
    ]
    primary = [verb for verb in group if verb.tier == TIER_PRIMARY]
    overflow = [verb for verb in group if verb.tier == TIER_OVERFLOW]
    if bucket == BUCKET_SHEET:
        revision = [verb for verb in primary if verb.id == 'revision_block']
        primary = [verb for verb in primary if verb.id != 'revision_block']
        primary.extend(revision)
    return primary + overflow


def expert_verbs_for_menu(verbs: list[StripVerb], bucket: str) -> list[StripVerb]:
    """Diagnostic rows for one submenu, in menu order."""
    rank = {
        command_id: index
        for index, command_id in enumerate(EXPERT_MENU_ORDER)
    }
    found = [
        verb for verb in verbs
        if menu_bucket(verb) == bucket and verb.id in EXPERT_IDS
        and verb.tier in (TIER_PRIMARY, TIER_OVERFLOW)
    ]
    found.sort(key=lambda verb: rank.get(verb.id, len(rank)))
    return found


def drawing_menu_groups(verbs: list[StripVerb] | None = None) -> list[str]:
    """Submenus that still have a verb after the everyday rows are lifted."""
    chosen = merged_strip_verbs() if verbs is None else verbs
    present = []
    for bucket in GROUP_ORDER:
        if verbs_for_menu(chosen, bucket) or expert_verbs_for_menu(chosen, bucket):
            present.append(bucket)
    return present


def rendered_groups(verbs: list[StripVerb] | None = None) -> list[str]:
    """Group ids that have at least one live verb. Empty groups are hidden."""
    chosen = builtin_strip_verbs() if verbs is None else verbs
    if verbs is None:
        chosen = merged_strip_verbs()
    present = []
    for bucket in GROUP_ORDER:
        if any(verb.bucket == bucket for verb in chosen):
            present.append(bucket)
    return present


def visible_strip(verbs: list[StripVerb] | None = None, *,
                  toolbar_count: int | None = None,
                  mru_ids=()) -> dict[str, tuple[list[StripVerb], list[StripVerb]]]:
    """``bucket -> (shown, more)`` for every non-empty group."""
    chosen = merged_strip_verbs() if verbs is None else verbs
    count = drawing_toolbar_count() if toolbar_count is None else toolbar_count
    out = {}
    for bucket in rendered_groups(chosen):
        out[bucket] = split_group(
            verbs_in_group(chosen, bucket),
            toolbar_count=count,
            mru_ids=mru_ids,
        )
    return out


def drawing_visibility(tier: str, contexts) -> tuple[bool, bool | None] | None:
    """How a tagged action looks while a ``.kendraw`` is the open document.

    ``None`` leaves the action alone. A pair is ``(visible, enabled)``.
    ``enabled is None`` hides the action and does not change whether it
    can still run from Ctrl+K. Hide-tier and anything without ``drawing``
    in its contexts is neither visible nor enabled.
    """
    if not tier and not contexts:
        return False, False
    if tier == TIER_HIDE or (
            contexts is not None and CONTEXT_DRAWING not in contexts):
        return False, False
    if tier == TIER_PALETTE:
        return False, None
    return None


def command_allowed_in_palette(cmd) -> bool:
    """Whether a catalog row belongs in a drawing's Ctrl+K list."""
    tier = getattr(cmd, 'drawing_tier', '') or ''
    contexts = getattr(cmd, 'contexts', None)
    if tier in (TIER_HIDE, TIER_CONTEXT, TIER_PANEL, TIER_CHROME, TIER_HEADING):
        return False
    if contexts is not None and CONTEXT_DRAWING not in contexts:
        return False
    return bool(tier) or contexts is not None


def command_allowed_in_context(cmd, context: str | None) -> bool:
    """Palette membership for one UI context.

    Part and assembly keep today's catalog, minus commands that exist
    only on a drawing (Edit sheet, Fit sheet, and the other strip rows).
    A drawing keeps drawing-legal rows only.
    """
    if context != CONTEXT_DRAWING:
        contexts = getattr(cmd, 'contexts', None)
        if contexts and CONTEXT_PART not in contexts and (
                CONTEXT_ASSEMBLY not in contexts):
            return False
        return True
    return command_allowed_in_palette(cmd)


def palette_display_title(key: str, title: str, *, context: str) -> str:
    """Part-markup rows read ``Declare dimension… (part)`` in a drawing."""
    if context != CONTEXT_DRAWING:
        return title
    row = BY_PALETTE.get(key)
    if row is None or not row.part_markup:
        return title
    if title.casefold().endswith('(part)'):
        return title
    return f'{title}{PART_SUFFIX}'


def part_markup_keys() -> tuple[str, ...]:
    return tuple(
        row.palette_key for row in BUCKETS
        if row.part_markup and row.palette_key
    )


def tier_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in BUCKETS:
        counts[row.drawing_tier] = counts.get(row.drawing_tier, 0) + 1
    return counts


def primary_ids(bucket: str) -> tuple[str, ...]:
    return tuple(
        row.command_id for row in BUCKETS
        if row.drawing_bucket == bucket and row.drawing_tier == TIER_PRIMARY
    )


def overflow_ids(bucket: str) -> tuple[str, ...]:
    return tuple(
        row.command_id for row in BUCKETS
        if row.drawing_bucket == bucket and row.drawing_tier == TIER_OVERFLOW
    )


#: All-commands rows on an empty drawing (no hit). The live window and
#: the Qt-free catalog pin this same number. A verb ``available(None)``
#: refuses is grey, and Ctrl+K omits it. Undo / Redo have empty
#: stacks on that sheet, so they drop out too.
DRAWING_PALETTE_COUNT = 63

# Harvested menu titles that are not already a catalog row. Pinned so the
# drawing "All commands…" count is stable without a live menu bar.
DRAWING_HARVEST_ONLY_TITLES = (
    'Set Projects Directory…',
    'Toggle Viewport',
    'Hour path panel',
    'Suggest Dimensions Panel',
    'Selection Tint…',
    'Highlight Tint…',
    'Part Tint…',
    'OpenGL Diagnostics',
    # Not a PALETTE_COMMANDS row. The live palette harvests it from the
    # Drawing menu; this list is the Qt-free copy. The count drops
    # without it.
    'Rebuild report',
)


def drawing_palette_titles(catalog) -> list[str]:
    """Titles "All commands…" shows for a drawing, catalog then harvest.

    Dedupe is by casefolded title. Catalog rows win. Disabled placeholders
    and part-only rows are already absent from ``catalog`` when the caller
    has filtered it.
    """
    titles: list[str] = []
    seen: set[str] = set()

    def take(title: str) -> None:
        key = (title or '').strip().casefold()
        if not key or key in seen:
            return
        seen.add(key)
        titles.append(title)

    for cmd in catalog:
        if not command_allowed_in_palette(cmd):
            continue
        # Empty drawing: no program or editor history, so Undo / Redo
        # are grey and Ctrl+K omits them — same as a refused verb.
        if getattr(cmd, 'key', '') in ('undo', 'redo'):
            continue
        take(palette_display_title(
            getattr(cmd, 'key', ''), getattr(cmd, 'title', ''),
            context=CONTEXT_DRAWING,
        ))
    for title in DRAWING_HARVEST_ONLY_TITLES:
        take(title)
    # View → Show Code Editor stays in Ctrl+K while that menu is hidden.
    take('Show Code Editor')
    # Unit B rows the drawing menu harvests. A verb ``available(None)``
    # refuses is grey, and Ctrl+K omits it, on an empty sheet.
    for verb in load_drawing_verbs():
        if verb.available(None) is not True:
            continue
        take(str(getattr(verb, 'label', '') or ''))
    return titles


__all__ = (
    'ALL_CONTEXTS',
    'BUCKETS',
    'BUCKET_ANNOTATE',
    'BUCKET_CHECK',
    'BUCKET_LAYOUT',
    'BUCKET_SHEET',
    'BUCKET_TABLES',
    'BY_ID',
    'CONTEXT_DRAWING',
    'DRAWING_COMMAND_KEYWORDS',
    'DRAWING_COMMAND_STEMS',
    'DRAWING_HARVEST_ONLY_TITLES',
    'DRAWING_PALETTE_COUNT',
    'DRAWING_TOOLBAR_KEYS',
    'ADVANCED_SECTION',
    'EVERYDAY_GROUPS',
    'EVERYDAY_IDS',
    'EXPERT_IDS',
    'EXPERT_MENU_ORDER',
    'GROUP_LABELS',
    'MENU_LABELS',
    'MENU_TITLES',
    'ADVANCED_CAPTION_ID',
    'MORE_COMMANDS_STEM',
    'qt_label',
    'verb_caption',
    'GROUP_ORDER',
    'GROUP_VERB_LIMIT',
    'PART_SUFFIX',
    'PROP_COMMAND_ID',
    'PROP_CONTEXTS',
    'PROP_DRAWING',
    'STRIP_ORDER',
    'StripVerb',
    'TIER_APP',
    'TIER_CONTEXT',
    'TIER_HIDE',
    'TIER_OVERFLOW',
    'TIER_PALETTE',
    'TIER_PRIMARY',
    'VISIBLE_TOGETHER_LIMIT',
    'Bucket',
    'bucket_for',
    'bucket_for_attr',
    'bucket_for_menu_label',
    'bucket_for_palette_key',
    'bucket_for_toolbar_key',
    'builtin_strip_verbs',
    'command_allowed_in_context',
    'command_allowed_in_palette',
    'drawing_menu_groups',
    'drawing_palette_titles',
    'drawing_toolbar_count',
    'drawing_visibility',
    'expert_verbs_for_menu',
    'load_drawing_verbs',
    'menu_bucket',
    'merged_strip_verbs',
    'overflow_ids',
    'palette_display_title',
    'part_markup_keys',
    'primary_ids',
    'rendered_groups',
    'split_group',
    'strip_verb_cap',
    'tier_counts',
    'toolbar_keys_for',
    'verbs_for_menu',
    'verbs_in_group',
    'visible_strip',
)
