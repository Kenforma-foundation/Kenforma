"""
kenforma.drawing.commands
=========================
Qt-free drawing verbs for the drawing-context command strip.

UI seat A imports ``drawing_verbs`` and renders whatever this module
returns, so Tables and Sheet appear once they have a verb. An edit
verb's ``emit`` writes a ``.kendraw`` source edit the way
``kenforma.ui.suggest_insert.apply_snippet`` does: text in, text out,
no widget and no caret. An action verb's ``run`` does the work on the
drawing and leaves the source alone.

Citations against the bucketing spec
------------------------------------
Checked against the code this module calls. These match the spec:
``Drawing.view`` 545, ``add_sheet`` 564, ``revise`` 614,
``standard_layout`` 1310, ``release`` 1540, ``stale_part_refs`` 770,
``unshown_tolerances`` 891, ``unshown_dimensions`` 995,
``uncovered_declarations`` 1152.

Where the spec and the code differ, the code wins:

* ``DrawingSheet.view`` is a second method, at ``document.py`` 291,
  for continuation sheets. ``Drawing.view`` is the one at 545.
* There is no Note annotation class. The notes a sheet already prints
  are ``DrawingMetadata.notes`` (``document.py`` 91), filled into the
  title block. The Note verb writes that field.
* Section, detail and assembly are the classes ``SectionView``,
  ``DetailView`` and ``AssemblyView``, not free functions.
* BOM is ``bom.bill_of_materials``. The parts list is the
  ``PartsList`` annotation, which takes that bill.
* Sheet size and scale is the ``Sheet`` value. The title block is
  ``Sheet.title_block`` plus ``layout.title_block.slots_for_drawing``.
* SVG and PDF are not module-level functions. Both are
  ``Drawing.export(path, *, backend, strict, compile)``
  (``document.py`` 1873; ``DrawingSheet.export`` at 369 has the same
  signature). The DXF and DWG entry points keep ``strict`` and
  ``compile`` and fix the backend.
"""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

#: Strip groups. A group renders only when it has a verb.
BUCKETS = ('layout', 'annotate', 'tables', 'sheet', 'check_export')

#: ``primary`` is the strip. ``overflow`` is More…. The other three
#: exist so a verb can be tagged the way the UI registry tags commands.
TIERS = ('primary', 'overflow', 'palette', 'context', 'hide')

#: At most this many of each tier on one group. The spec's size rule.
MAX_PER_TIER = 8

#: §6.3 categories, in the order the picker shows them.
MODIFIER_CATEGORIES = (
    'Dimension form',
    'Tolerance and limits',
    'Feature callouts',
    'GD&T/FCF modifiers',
    'Datum',
    'Qualifiers',
    'Leaders and arrows',
)

#: A Note with no text from the caller. ``check`` flags a line that is
#: exactly this, so a blank note is visible instead of looking finished.
NOTE_PLACEHOLDER = '<note>'

#: A revision description nobody wrote. ``check`` flags it the same way
#: as a placeholder note. The Revise verb itself refuses to emit one.
REVISION_PLACEHOLDER = '<revision>'

#: Sheet factories an author can ask the sheet verb for. Not a size the
#: verb picks on its own.
_SHEET_SIZES = frozenset({'A', 'B', 'C', 'D', 'E', 'A0', 'A1', 'A2', 'A3', 'A4'})

#: ``edit`` writes source. ``action`` runs on the drawing.
KINDS = ('edit', 'action')


@dataclass(frozen=True)
class SourceEdit:
    """The file as it will be, and where the new lines landed.

    Line numbers are 1-based, matching ``suggest_insert``'s
    ``SourceEdit``, so an editor can put the cursor on the line the
    verb just wrote.
    """

    text: str
    call_line: int
    summary: str = ''


@dataclass(frozen=True)
class Refusal:
    """Why a verb was not written. Same shape as the UI refusal."""

    message: str
    hint: str = ''

    def __str__(self) -> str:
        return self.message


@dataclass(frozen=True)
class ActionResult:
    """What an action verb did.

    ``findings`` is what Check and Stale refs hand the UI.
    ``path`` is the file Export or Release wrote. ``refused`` is a
    :class:`Refusal` when Release or a missing path came back without
    writing, and ``None`` when the action ran.
    """

    summary: str
    findings: tuple = ()
    path: object = None
    refused: Optional[Refusal] = None


@dataclass(frozen=True)
class CallerField:
    """One value an edit verb asks the caller to supply.

    ``name`` is the option key ``emit`` reads. ``label`` is the short
    prompt a dialog can show. ``required`` is false when the verb can
    still emit without that option. ``choices``, when set, is called as
    ``choices(drawing, chosen)`` where ``chosen`` holds the values
    picked so far, and returns the values the drawing can offer. An
    empty tuple means it cannot answer. The callable does not raise.
    """

    name: str
    label: str
    required: bool = True
    choices: Optional[Callable[[object, dict], tuple]] = None


@dataclass(frozen=True)
class DrawingVerb:
    """One drawing command the strip can render.

    ``kind`` is ``edit`` or ``action``. An edit verb's
    ``emit(source, target=None, **options)`` returns a
    :class:`SourceEdit` or a :class:`Refusal`. An action verb's
    ``run(drawing, *, path=None)`` does the work and does not write
    the source; its ``emit`` refuses.

    ``available(drawing, target)`` is how the strip greys a verb out
    before the click. It returns ``True`` or a :class:`Refusal`.

    ``caller_fields`` names the values ``emit`` asks for, so a dialog
    can collect them without parsing the refusal hint.
    """

    id: str
    label: str
    bucket: str
    tier: str
    emit: Callable[..., 'SourceEdit | Refusal']
    kind: str = 'edit'
    run: Optional[Callable[..., ActionResult]] = None
    caller_fields: tuple[CallerField, ...] = ()
    tooltip: str = ''

    def __post_init__(self) -> None:
        if self.bucket not in BUCKETS:
            raise ValueError(
                f'{self.id!r} bucket {self.bucket!r} is not one of {BUCKETS}.'
            )
        if self.tier not in TIERS:
            raise ValueError(
                f'{self.id!r} tier {self.tier!r} is not one of {TIERS}.'
            )
        if self.kind not in KINDS:
            raise ValueError(
                f'{self.id!r} kind {self.kind!r} is not one of {KINDS}.'
            )
        if self.kind == 'action' and self.run is None:
            raise ValueError(f'{self.id!r} is an action verb and needs run.')
        if self.kind == 'edit' and not callable(self.emit):
            raise ValueError(f'{self.id!r} is an edit verb and needs emit.')

    def available(self, drawing, target=None):
        """``True`` when a click can proceed, else why the strip greys it out.

        A dialog may still ask for values after this returns ``True``.
        A view hit is not a feature, so the annotation verbs that need
        a face or a hole refuse here.
        """
        return _verb_available(self, drawing, target)


@dataclass(frozen=True)
class DuplicateBalloonItems:
    """One find number carried by more than one balloon on a sheet.

    ``item`` is ``str`` of the balloon's item: the text the sheet
    renders, so ``'4'`` and ``4`` are one number. ``balloons`` is
    every balloon on that sheet that carries it, in annotation order.
    """

    item: object
    balloons: tuple


@dataclass(frozen=True)
class UnballoonedItem:
    """One parts-list row no balloon on the drawing carries.

    ``item`` is the row's find number. ``instances`` is that row's
    instances. A balloon on any sheet covers the row, because the
    parts list is for the whole drawing.
    """

    item: object
    instances: tuple


@dataclass(frozen=True)
class Finding:
    """One row of :func:`check`.

    ``kind`` is the method that produced ``item``:
    ``unshown_dimensions``, ``uncovered_declarations``,
    ``unshown_tolerances``, ``stale_part_refs``,
    ``placeholder_note``, ``placeholder_revision``,
    ``duplicate_balloon_items`` or ``unballooned_items``. ``item`` is
    the object that method returned, so a caller can line the two
    lists up. A title-block identifier that does not fit at its
    floor adds ``title_block_identifier``; ``item`` is the field
    name. A CAGE code longer than five characters adds
    ``title_block_cage``; ``item`` is ``'cage'``. A note inserted
    with no text adds ``placeholder_note``
    after those four, and a revision whose description is
    ``<revision>`` adds ``placeholder_revision``, so the placeholder
    is visible. Two balloons on one sheet with the same item number
    add ``duplicate_balloon_items``; that finding's item is a
    :class:`DuplicateBalloonItems` naming the number and the balloons.
    A parts-list row whose find number no balloon on the drawing
    carries adds ``unballooned_items``; that finding's item is an
    :class:`UnballoonedItem`.
    """

    kind: str
    item: object


@dataclass(frozen=True)
class SourceSpan:
    """A ``.kendraw`` range for Go to source line and Copy snippet.

    Lines are 1-based. Columns are 0-based, matching ``ast``. ``text``
    is the exact source of that range.
    """

    start_line: int
    end_line: int
    start_col: int
    end_col: int
    text: str


@dataclass(frozen=True)
class ModifierSpec:
    """One Mark-as emitter, grouped for the dimension Modifiers… picker.

    ``emitter`` is the existing ``MainWindow`` method. ``key`` is the
    context-menu key. ``face`` is the part face the dimension is
    anchored on, so the picker can write the part from the sheet.
    """

    emitter: str
    key: str
    label: str
    category: str
    face: object


# key, emitter, label, category. Order is the menu order, nts through
# opposite-rim, which is the 81 flat "Mark as …" rows. "Mark as datum"
# is not one of them: it stays a part declaration.
_MODIFIERS = (
    ('mark_not_to_scale', '_place_nts_from_menu',
     'Mark as not to scale…', 'Qualifiers'),
    ('mark_single_limit', '_place_sl_from_menu',
     'Mark as MAX / MIN…', 'Tolerance and limits'),
    ('mark_nx', '_place_nx_from_menu',
     'Mark as nX…', 'Qualifiers'),
    ('mark_statistical', '_place_st_from_menu',
     'Mark as ST…', 'Qualifiers'),
    ('mark_arc_length', '_place_al_from_menu',
     'Mark as arc length…', 'Dimension form'),
    ('mark_spherical', '_place_sph_from_menu',
     'Mark as spherical…', 'Feature callouts'),
    ('mark_controlled_radius', '_place_cr_from_menu',
     'Mark as CR…', 'Feature callouts'),
    ('mark_square', '_place_sq_from_menu',
     'Mark as square…', 'Feature callouts'),
    ('mark_deep', '_place_dp_from_menu',
     'Mark as deep…', 'Feature callouts'),
    ('mark_counterbore', '_place_cb_from_menu',
     'Mark as counterbore…', 'Feature callouts'),
    ('mark_countersink', '_place_cs_from_menu',
     'Mark as countersink…', 'Feature callouts'),
    ('mark_spotface', '_place_sf_from_menu',
     'Mark as spotface…', 'Feature callouts'),
    ('mark_taper', '_place_tp_from_menu',
     'Mark as taper…', 'Feature callouts'),
    ('mark_slope', '_place_slo_from_menu',
     'Mark as slope…', 'Feature callouts'),
    ('mark_chamfer', '_place_chf_from_menu',
     'Mark as chamfer…', 'Feature callouts'),
    ('mark_thru', '_place_thr_from_menu',
     'Mark as thru…', 'Feature callouts'),
    ('mark_typical', '_place_typ_from_menu',
     'Mark as TYP…', 'Qualifiers'),
    ('mark_equally_spaced', '_place_eqsp_from_menu',
     'Mark as EQ SP…', 'Qualifiers'),
    ('mark_continuous_feature', '_place_cf_from_menu',
     'Mark as CF…', 'GD&T/FCF modifiers'),
    ('mark_between', '_place_btw_from_menu',
     'Mark as between…', 'GD&T/FCF modifiers'),
    ('mark_all_around', '_place_aa_from_menu',
     'Mark as all around…', 'GD&T/FCF modifiers'),
    ('mark_all_over', '_place_ao_from_menu',
     'Mark as all over…', 'GD&T/FCF modifiers'),
    ('mark_leader_elbow', '_place_le_from_menu',
     'Mark as leader-elbow…', 'Leaders and arrows'),
    ('mark_double_circle', '_place_dc_from_menu',
     'Mark as double-circle…', 'Leaders and arrows'),
    ('mark_continuous_feature_hexagon', '_place_cfh_from_menu',
     'Mark as CF hexagon…', 'GD&T/FCF modifiers'),
    ('mark_between_extremities', '_place_btwe_from_menu',
     'Mark as between A/B…', 'GD&T/FCF modifiers'),
    ('mark_datum_target', '_place_dtt_from_menu',
     'Mark as datum target…', 'Datum'),
    ('mark_composite_fcf', '_place_cfc_from_menu',
     'Mark as composite FCF…', 'GD&T/FCF modifiers'),
    ('mark_movable_datum_target', '_place_mdt_from_menu',
     'Mark as movable datum target…', 'Datum'),
    ('mark_envelope', '_place_env_from_menu',
     'Mark as envelope…', 'Tolerance and limits'),
    ('mark_free_state', '_place_fs_from_menu',
     'Mark as free state…', 'Tolerance and limits'),
    ('mark_projected', '_place_prj_from_menu',
     'Mark as projected…', 'GD&T/FCF modifiers'),
    ('mark_independency', '_place_ind_from_menu',
     'Mark as independency…', 'GD&T/FCF modifiers'),
    ('mark_tangent_plane', '_place_tpl_from_menu',
     'Mark as tangent plane…', 'GD&T/FCF modifiers'),
    ('mark_unequally_disposed', '_place_udp_from_menu',
     'Mark as unequally disposed…', 'GD&T/FCF modifiers'),
    ('mark_translation', '_place_trl_from_menu',
     'Mark as translation…', 'GD&T/FCF modifiers'),
    ('mark_fcf_translation', '_place_ftl_from_menu',
     'Mark as FCF translation…', 'GD&T/FCF modifiers'),
    ('mark_fcf_unequally_disposed', '_place_fud_from_menu',
     'Mark as FCF unequally disposed…', 'GD&T/FCF modifiers'),
    ('mark_fcf_unequally_disposed_offset', '_place_fudo_from_menu',
     'Mark as FCF unequally disposed offset…', 'GD&T/FCF modifiers'),
    ('mark_fcf_tangent_plane', '_place_ftp_from_menu',
     'Mark as FCF tangent plane…', 'GD&T/FCF modifiers'),
    ('mark_fcf_derived', '_place_fdv_from_menu',
     'Mark as FCF derived…', 'GD&T/FCF modifiers'),
    ('mark_fcf_unit_basis', '_place_fub_from_menu',
     'Mark as FCF unit-basis…', 'GD&T/FCF modifiers'),
    ('mark_fcf_average', '_place_fav_from_menu',
     'Mark as FCF average…', 'GD&T/FCF modifiers'),
    ('mark_fcf_reference', '_place_frf_from_menu',
     'Mark as FCF reference…', 'GD&T/FCF modifiers'),
    ('mark_fcf_basic', '_place_fba_from_menu',
     'Mark as FCF basic…', 'GD&T/FCF modifiers'),
    ('mark_reference', '_place_ref_from_menu',
     'Mark as reference…', 'Qualifiers'),
    ('mark_basic', '_place_bas_from_menu',
     'Mark as basic…', 'Qualifiers'),
    ('mark_derived', '_place_drv_from_menu',
     'Mark as derived…', 'GD&T/FCF modifiers'),
    ('mark_unit_basis', '_place_ub_from_menu',
     'Mark as unit-basis…', 'GD&T/FCF modifiers'),
    ('mark_average', '_place_avg_from_menu',
     'Mark as average…', 'GD&T/FCF modifiers'),
    ('mark_mmc', '_place_mmc_from_menu',
     'Mark as MMC / LMC…', 'Tolerance and limits'),
    ('mark_diametral', '_place_dia_from_menu',
     'Mark as diametral…', 'Dimension form'),
    ('mark_datum_mmc', '_place_dmmc_from_menu',
     'Mark as datum MMC / LMC…', 'Datum'),
    ('mark_arrows_outside', '_place_aro_from_menu',
     'Mark as arrows outside…', 'Leaders and arrows'),
    ('mark_limit', '_place_lim_from_menu',
     'Mark as limit…', 'Tolerance and limits'),
    ('mark_unequally_disposed_offset', '_place_udo_from_menu',
     'Mark as unequally disposed offset…', 'GD&T/FCF modifiers'),
    ('mark_plus_minus', '_place_pm_from_menu',
     'Mark as plus-minus…', 'Tolerance and limits'),
    ('mark_asymmetric_plus_minus', '_place_apm_from_menu',
     'Mark as asymmetric plus/minus…', 'Tolerance and limits'),
    ('mark_diametral_size', '_place_dsz_from_menu',
     'Mark as diametral size…', 'Dimension form'),
    ('mark_mmc_lmc_size', '_place_msz_from_menu',
     'Mark as MMC / LMC size…', 'Tolerance and limits'),
    ('mark_statistical_hexagon', '_place_sth_from_menu',
     'Mark as ST hexagon…', 'Qualifiers'),
    ('mark_origin_circle', '_place_ori_from_menu',
     'Mark as origin circle…', 'Dimension form'),
    ('mark_chain_form', '_place_chn_from_menu',
     'Mark as chain form…', 'Dimension form'),
    ('mark_baseline_form', '_place_bsl_from_menu',
     'Mark as baseline form…', 'Dimension form'),
    ('mark_ordinate_form', '_place_odn_from_menu',
     'Mark as ordinate form…', 'Dimension form'),
    ('mark_through_line_diameter', '_place_tld_from_menu',
     'Mark as through-line diameter…', 'Dimension form'),
    ('mark_hole_callout', '_place_hcs_from_menu',
     'Mark as hole callout…', 'Feature callouts'),
    ('mark_angular_arc', '_place_aar_from_menu',
     'Mark as angular arc…', 'Dimension form'),
    ('mark_radial', '_place_rad_from_menu',
     'Mark as radial…', 'Dimension form'),
    ('mark_diametral_form', '_place_dlf_from_menu',
     'Mark as diametral form…', 'Dimension form'),
    ('mark_linear_form', '_place_lnf_from_menu',
     'Mark as linear form…', 'Dimension form'),
    ('mark_offset_span', '_place_ofs_from_menu',
     'Mark as offset span…', 'Dimension form'),
    ('mark_dimension_line', '_place_dln_from_menu',
     'Mark as dimension line…', 'Dimension form'),
    ('mark_arrowed_span', '_place_ars_from_menu',
     'Mark as arrowed span…', 'Dimension form'),
    ('mark_rim_leader', '_place_rml_from_menu',
     'Mark as rim leader…', 'Leaders and arrows'),
    ('mark_circular_leader', '_place_crl_from_menu',
     'Mark as circular leader…', 'Leaders and arrows'),
    ('mark_linear_span', '_place_lsp_from_menu',
     'Mark as linear span…', 'Dimension form'),
    ('mark_origin_arrowhead', '_place_oah_from_menu',
     'Mark as origin arrowhead…', 'Leaders and arrows'),
    ('mark_adjacent_feature_line', '_place_afl_from_menu',
     'Mark as adjacent-feature line…', 'Dimension form'),
    ('mark_shared_origin_stack', '_place_sos_from_menu',
     'Mark as shared-origin stack…', 'Dimension form'),
    ('mark_opposite_rim_span', '_place_ors_from_menu',
     'Mark as opposite-rim span…', 'Dimension form'),
)


def apply_edit(source: str, body: str, *, summary: str = '') -> 'SourceEdit | Refusal':
    """Insert ``body`` into a ``.kendraw`` before ``export`` / ``release``.

    The drawing variable is whatever the file already uses. A buffer
    that does not parse is a refusal.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of this drawing.',
            'A verb cannot be placed in source that does not parse.',
        )
    name = _drawing_name(tree) or 'd'
    body = _retarget(body, name)
    text, call_line = _insert_after_line(source, _insert_after(tree), body)
    return SourceEdit(text=text, call_line=call_line, summary=summary)


def drawing_verbs() -> list[DrawingVerb]:
    """Every drawing verb this seat ships, in strip order.

    Layout's four primaries are the views that join Edit sheet, Fit,
    1:1 and Sheet | 3D to make a row of eight. Assembly view is
    More…. Annotate's primaries join Suggest to make a row of eight;
    Weld and Detail callout are More…. Check joins PDF and SVG;
    Stale part references is More….
    """
    return list(_VERBS)


def check(drawing) -> list[Finding]:
    """Coverage and stale pins, in the spec's wrap order.

    ``unshown_dimensions``, then ``uncovered_declarations``, then
    ``unshown_tolerances``, then ``stale_part_refs``. Each finding's
    ``item`` is the object that method returned. A repeated balloon
    find number is reported after those, then a parts-list row no
    balloon on the drawing carries. Neither is a release refusal.
    """
    findings: list[Finding] = []
    for item in drawing.unshown_dimensions():
        findings.append(Finding('unshown_dimensions', item))
    for item in drawing.uncovered_declarations():
        findings.append(Finding('uncovered_declarations', item))
    for item in drawing.unshown_tolerances():
        findings.append(Finding('unshown_tolerances', item))
    for item in drawing.stale_part_refs():
        findings.append(Finding('stale_part_refs', item))
    notes = getattr(getattr(drawing, 'metadata', None), 'notes', '') or ''
    if any(line.strip() == NOTE_PLACEHOLDER for line in notes.splitlines()):
        findings.append(Finding('placeholder_note', NOTE_PLACEHOLDER))
    for rev in getattr(drawing, 'revisions', ()) or ():
        description = str(getattr(rev, 'description', '') or '').strip()
        if description == REVISION_PLACEHOLDER:
            findings.append(Finding('placeholder_revision', REVISION_PLACEHOLDER))
            break
    for group in duplicate_balloon_groups(drawing):
        findings.append(Finding('duplicate_balloon_items', group))
    for row in unballooned_items(drawing):
        findings.append(Finding('unballooned_items', row))
    from kenforma.drawing.layout.title_block import title_block_check_findings

    for kind, field in title_block_check_findings(drawing):
        findings.append(Finding(kind, field))
    from kenforma.drawing.view.section import section_caption_findings

    for kind, letter in section_caption_findings(drawing):
        findings.append(Finding(
            'section_caption_mismatch', f'{kind} {letter}'))
    from kenforma.drawing.layout.sheet_format import (
        inch_tolerance_is_blank,
    )

    if inch_tolerance_is_blank(drawing):
        findings.append(Finding(
            'general_tolerance_blank', 'INFO'))
    from kenforma.drawing.layout.sheet_format import projection_symbol_findings

    for item in projection_symbol_findings(drawing):
        findings.append(Finding('projection_symbol_mismatch', item))
    return findings


def build(source: str):
    """Execute a ``.kendraw`` source and return the ``Drawing`` it built.

    This is the build a verb's ``emit`` has to survive: the file parses
    and runs. A verb that calls ``export`` or ``release`` does that
    work too, because the call is in the source.
    """
    from kenforma.drawing.document import Drawing

    namespace: dict = {'__name__': '__main__'}
    exec(compile(source, '<kendraw>', 'exec'), namespace)
    for key in ('__drawing__', 'd', 'drawing'):
        found = namespace.get(key)
        if isinstance(found, Drawing):
            return found
    drawings = [value for value in namespace.values() if isinstance(value, Drawing)]
    if len(drawings) == 1:
        return drawings[0]
    raise LookupError('the .kendraw did not build a Drawing')


def source_span(source: str, drawing, item) -> SourceSpan:
    """The ``.kendraw`` span of a view or dimension.

    ``item`` is the view or annotation object, or a hit-test box from
    ``view_at`` (``x_min``) / ``dimension_at`` (``text_pos``). A box's
    ``index`` is into sheet 1, which is what those two hit-tests walk.

    Views line up with module-scope ``.view`` calls, and a
    ``standard_layout`` call counts as the views that layout registers.
    Dimensions line up with module-scope ``.annotate`` calls. Copy
    snippet is ``span.text``.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise ValueError(
            f'{exc.msg} on line {exc.lineno} of this drawing.'
        ) from exc
    kind, index = _locate(drawing, item)
    nodes = _view_nodes(tree) if kind == 'view' else _annotate_nodes(tree)
    items = _sheet_items(drawing, kind)
    if len(nodes) != len(items):
        raise ValueError(
            f'{kind} count in the source ({len(nodes)}) does not match '
            f'the drawing ({len(items)}).'
        )
    if not 0 <= index < len(nodes):
        raise IndexError(
            f'no {kind} {index} in a drawing with {len(nodes)}.'
        )
    node = nodes[index]
    text = ast.get_source_segment(source, node)
    if text is None:
        raise ValueError('that call has no source span.')
    return SourceSpan(
        start_line=node.lineno,
        end_line=node.end_lineno or node.lineno,
        start_col=node.col_offset,
        end_col=node.end_col_offset or 0,
        text=text,
    )


def owning_face(dimension):
    """The part face a sheet dimension is anchored on.

    The start of a linear dimension (``from_``) owns it. A circular
    callout owns its circle's face. A leader owns ``applies_to``.
    ``to_`` is the last resort, for a dimension whose start carries
    no face.
    """
    if dimension is None:
        return None
    for attr in ('from_', 'circle', 'applies_to', 'to_'):
        face = _face_of(getattr(dimension, attr, None))
        if face is not None:
            return face
    return None


def modifiers_for(dimension) -> list[ModifierSpec]:
    """The 81 Mark-as emitters, each once, grouped as in §6.3.

    Every row carries the dimension's owning part face, so Modifiers…
    and Declare on part… can reach the part from the sheet.
    """
    face = owning_face(dimension)
    return [
        ModifierSpec(
            emitter=emitter, key=key, label=label,
            category=category, face=face,
        )
        for key, emitter, label, category in _MODIFIERS
    ]


# ── Verbs ─────────────────────────────────────────────────────────────────────
#
# Edit bodies are written against a drawing named ``d``. ``apply_edit``
# retargets that name. A verb that needs a part, an assembly, or a
# hit target refuses instead of inventing one. Nothing here runs HLR.

def _edit(build_body):
    """``emit(source, target=None, **options)`` around one body builder."""

    def emit(source, target=None, **options):
        tree = _parse(source)
        if isinstance(tree, Refusal):
            return tree
        built = build_body(source, tree, target, options)
        if isinstance(built, Refusal):
            return built
        body, summary = built
        return apply_edit(source, body, summary=summary)

    return emit


def _refuse_edit(source, target=None, **options):
    return Refusal(
        'This verb runs on the drawing and does not edit the source.',
        'Call run(drawing, path=...) instead.',
    )


def _parse(source):
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of this drawing.',
            'A verb cannot be placed in source that does not parse.',
        )


def _load_binding(tree, method: str):
    """The name ``method`` was assigned to, ``''`` if the call is bare, else None."""
    for node in tree.body:
        call = _stmt_call(node)
        if call is None:
            continue
        func = call.func
        if not (isinstance(func, ast.Attribute) and func.attr == method):
            continue
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            return node.targets[0].id
        return ''
    return None


def _part_name(tree):
    bound = _load_binding(tree, 'load_part')
    if bound:
        return bound
    if bound == '':
        return Refusal(
            'The part load is not assigned to a name.',
            'Assign load_part to a name before adding a view.',
        )
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == 'part'):
            return 'part'
    return Refusal('This drawing does not load a part.')


def _assembly_name(tree):
    bound = _load_binding(tree, 'load_assembly')
    if bound:
        return bound
    if bound == '':
        return Refusal(
            'The assembly load is not assigned to a name.',
            'Assign load_assembly to a name before adding an assembly view.',
        )
    if _load_binding(tree, 'load_part') is not None:
        return Refusal(
            'This drawing loads a part, not an assembly.',
            'Assembly view and the parts list need load_assembly.',
        )
    return Refusal(
        'This drawing does not load an assembly.',
        'Assembly view and the parts list need load_assembly.',
    )


def _revision_letters(tree):
    letters = []
    for node in tree.body:
        call = _stmt_call(node)
        if call is None:
            continue
        func = call.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'revise'):
            continue
        if (not call.args or not isinstance(call.args[0], ast.Constant)
                or not isinstance(call.args[0].value, str)):
            return Refusal(
                'The revision history cannot be parsed.',
                'Each revise() letter has to be a literal so the next one is known.',
            )
        letters.append(call.args[0].value)
    return letters


def _datum_letters(tree) -> set:
    letters = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (func.id if isinstance(func, ast.Name)
                else func.attr if isinstance(func, ast.Attribute) else '')
        if not any(name.endswith(kind) for kind in (
                'DatumFeatureSymbol', 'DatumTarget', 'DatumReference')):
            continue
        if (node.args and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)):
            letters.add(node.args[0].value.strip().upper())
        for kw in node.keywords:
            if (kw.arg in ('datum', 'letter') and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, str)):
                letters.add(kw.value.value.strip().upper())
    return letters


def _bound_name(span_text: str):
    try:
        mod = ast.parse(span_text)
    except SyntaxError:
        return None
    if len(mod.body) != 1 or not isinstance(mod.body[0], ast.Assign):
        return None
    target = mod.body[0].targets[0]
    if isinstance(target, ast.Name):
        return target.id
    return None


def _span_kind(span_text: str) -> str:
    try:
        mod = ast.parse(span_text)
    except SyntaxError:
        return ''
    if not mod.body:
        return ''
    call = _stmt_call(mod.body[0])
    if call is None or not isinstance(call.func, ast.Attribute):
        return ''
    if call.func.attr == 'annotate':
        return 'annotation'
    if call.func.attr in ('view', 'standard_layout', 'auxiliary_view'):
        return 'view'
    return ''


def _index_at(tree, start_line: int, kind: str) -> int:
    nodes = _view_nodes(tree) if kind == 'view' else _annotate_nodes(tree)
    for index, node in enumerate(nodes):
        if node.lineno == start_line:
            return index
    return -1


def _target_of(tree, target):
    """``(expression, 'view'|'annotation')`` or a refusal.

    ``target`` is a :class:`SourceSpan` from :func:`source_span`, or a
    hit box with ``index`` from ``view_at`` / ``dimension_at``.
    """
    if target is None:
        return Refusal(
            'This verb needs a view or a dimension.',
            'Click the view or dimension it should attach to.',
        )
    if isinstance(target, str) and target.isidentifier():
        return target, 'view'
    hit_view = all(hasattr(target, name) for name in (
        'index', 'x_min', 'y_min', 'x_max', 'y_max'))
    hit_dim = hasattr(target, 'index') and hasattr(target, 'text_pos')
    if hit_view and not isinstance(target, SourceSpan):
        return f'd.views[{int(target.index)}]', 'view'
    if hit_dim and not isinstance(target, SourceSpan):
        return f'd.annotations[{int(target.index)}]', 'annotation'
    text = getattr(target, 'text', None)
    start = getattr(target, 'start_line', None)
    if not isinstance(text, str) or not isinstance(start, int):
        return Refusal(
            'The target is not a source span or a hit on a view or dimension.',
        )
    kind = _span_kind(text)
    if not kind:
        return Refusal('That source span is not a view or an annotation.')
    name = _bound_name(text)
    if name:
        return name, kind
    index = _index_at(tree, start, kind)
    if index < 0:
        return Refusal('That source span is not a view or an annotation on this drawing.')
    attr = 'views' if kind == 'view' else 'annotations'
    return f'd.{attr}[{index}]', kind


def _call_name(func) -> str:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ''


def _tree_calls_named(tree, suffix: str) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node.func).endswith(suffix):
            return True
    return False


def _is_view_hit(target) -> bool:
    return all(hasattr(target, name) for name in (
        'index', 'x_min', 'y_min', 'x_max', 'y_max'))


def _is_dimension_hit(target) -> bool:
    return (
        target is not None
        and hasattr(target, 'index')
        and hasattr(target, 'text_pos')
        and not _is_view_hit(target)
    )


def _face_identifier(value):
    if isinstance(value, str) and value:
        return value
    ident = getattr(value, 'identifier', None)
    if isinstance(ident, str) and ident:
        return ident
    return None


def _face_id_from(target):
    """The face a face-target names, or None when the target is only a view."""
    if target is None or isinstance(target, (str, SourceSpan)):
        return None
    for attr in ('face_id', 'face'):
        found = _face_identifier(getattr(target, attr, None))
        if found:
            return found
    return _face_identifier(getattr(target, 'geom_ref', None))


def _feature_name_from(target):
    """A hole feature name, from the caller or from a ``ViewCircle``."""
    if target is None or isinstance(target, (str, SourceSpan)):
        return None
    for attr in ('feature', 'feature_name'):
        value = getattr(target, attr, None)
        if isinstance(value, str) and value:
            return value
        name = getattr(value, 'name', None)
        if isinstance(name, str) and name:
            return name
    ident = _face_identifier(getattr(target, 'geom_ref', None))
    if ident and '.' in ident:
        feature, suffix = ident.rsplit('.', 1)
        if suffix in ('wall', 'bore') and feature:
            return feature
    return None


def _target_is_view_only(target) -> bool:
    if target is None or isinstance(target, str):
        return True
    if _face_id_from(target) or _feature_name_from(target):
        return False
    if _is_dimension_hit(target):
        return False
    if isinstance(target, SourceSpan):
        return _span_kind(target.text) != 'annotation'
    text = getattr(target, 'text', None)
    if isinstance(text, str) and _span_kind(text) == 'annotation':
        return False
    return True


class _IndexHit:
    """A view hit built from an index, for a live face that also carries one."""

    def __init__(self, index):
        self.index = int(index)
        self.x_min = self.y_min = 0.0
        self.x_max = self.y_max = 1.0


def _view_piece(target):
    """The view half of a face or hole target, as ``_target_of`` understands it."""
    if target is None:
        return None
    explicit = getattr(target, 'view_expr', None)
    if isinstance(explicit, str) and explicit:
        return explicit
    view = getattr(target, 'view', None)
    if isinstance(view, str) and view:
        return view
    if view is not None and (
            isinstance(view, SourceSpan) or _is_view_hit(view) or _is_dimension_hit(view)):
        return view
    if view is not None and hasattr(target, 'index'):
        return _IndexHit(target.index)
    if _is_view_hit(target) or _is_dimension_hit(target) or isinstance(target, SourceSpan):
        return target
    if isinstance(target, str):
        return target
    return target


def _expr_of(tree, piece):
    if isinstance(piece, str) and piece.isidentifier():
        return piece, 'view'
    found = _target_of(tree, piece)
    if isinstance(found, Refusal):
        return found
    return found


def _live_part(target):
    if target is None:
        return None
    for obj in (
            target,
            getattr(target, 'view', None),
            getattr(target, 'geom_ref', None),
    ):
        part = getattr(obj, 'part', None)
        if part is not None and not isinstance(part, str):
            return part
    return None


def _letters_on_face(part, face_id) -> list:
    table = getattr(part, 'datums', None) or {}
    try:
        items = list(table.items())
    except AttributeError:
        return []
    letters = []
    for key, datum in items:
        if getattr(datum, 'face_id', None) != face_id:
            continue
        letter = getattr(datum, 'letter', key)
        if isinstance(letter, str) and letter.strip():
            letters.append(letter.strip().upper())
    return letters


def _tolerances_on_face(part, face_id):
    """The face's declared tolerances, or None when no part was supplied."""
    if part is None:
        return None
    face = None
    named = getattr(part, 'named_face', None)
    if callable(named):
        try:
            face = named(face_id)
        except Exception:
            face = None
    if face is None:
        return ()
    return tuple(getattr(face, 'tolerances', ()) or ())


def _named_face_ids(node) -> list:
    found = []
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        if _call_name(child.func) != 'named_face' or not child.args:
            continue
        arg = child.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            found.append(arg.value)
    return found


def _annotation_node(tree, target, expr: str):
    nodes = _annotate_nodes(tree)
    if isinstance(expr, str) and expr.startswith('d.annotations[') and expr.endswith(']'):
        index = int(expr[len('d.annotations['):-1])
        if 0 <= index < len(nodes):
            return nodes[index]
    start = getattr(target, 'start_line', None)
    if isinstance(start, int):
        for node in nodes:
            if node.lineno == start:
                return node
    text = getattr(target, 'text', None)
    if isinstance(text, str):
        try:
            mod = ast.parse(text)
        except SyntaxError:
            return None
        if mod.body:
            return mod.body[0]
    return None


def _keyword_face_id(node, name: str):
    """The face named by a keyword, ``from_`` rather than whichever comes first."""
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        for keyword in child.keywords:
            if keyword.arg != name:
                continue
            found = _named_face_ids(keyword.value)
            if found:
                return found[0]
    return None


def _annotation_face_id(tree, target, expr: str):
    node = _annotation_node(tree, target, expr)
    if node is None:
        return None
    # A linear dimension is owned by ``from_``. ``to_`` can be written
    # first, and taking the first ``named_face()`` in the walk would
    # hang the frame on the wrong end.
    from_id = _keyword_face_id(node, 'from_')
    if from_id:
        return from_id
    circle_id = _keyword_face_id(node, 'circle')
    if circle_id:
        return circle_id
    found = _named_face_ids(node)
    return found[0] if found else None


def _feature_anchor(tree, target, *, allow_dimension: bool):
    """``(applies_expr, face_id, view_expr, part_name)`` or a refusal.

    A view hit is refused. A face target (``ViewFace``, or a view plus
    a face id) names both the leader and the feature. A dimension
    target stays valid for Datum and GD&T, and the face is the one
    that dimension already names.
    """
    if _feature_name_from(target) and not _face_id_from(target):
        return Refusal(
            'This verb needs a face.',
            'A hole target is for the hole callout.',
        )
    face_id = _face_id_from(target)
    if face_id:
        found = _expr_of(tree, _view_piece(target))
        if isinstance(found, Refusal):
            return found
        view_expr, kind = found
        if kind != 'view':
            return Refusal(
                'This verb needs the view the face is drawn in.',
                'A view hit chooses the view, not the feature.',
            )
        part = _part_name(tree)
        if isinstance(part, Refusal):
            return part
        applies = f'{view_expr}.face({part}.named_face({face_id!r}))'
        return applies, face_id, view_expr, part
    if not allow_dimension:
        return Refusal(
            'This verb needs a face.',
            'A view hit chooses the view, not the feature.',
        )
    found = _target_of(tree, target)
    if isinstance(found, Refusal):
        return found
    expr, kind = found
    if kind != 'annotation':
        return Refusal(
            'This verb needs a face or a dimension.',
            'A view hit chooses the view, not the feature.',
        )
    face_id = _annotation_face_id(tree, target, expr)
    if not face_id:
        return Refusal(
            'That dimension does not name a face.',
            'Datum and GD&T can follow a feature of size that names one.',
        )
    part = _part_name(tree)
    if isinstance(part, Refusal):
        return part
    return expr, face_id, None, part


def _assembly_view_expr(tree, target):
    """The source name of an ``AssemblyView``, or a refusal.

    A balloon leader names an instance face on that view
    (``av.face(av.named_face(instance, face))``). A part view has no
    instance, and a part face is the wrong anchor.
    """
    found = _expr_of(tree, _view_piece(target))
    if isinstance(found, Refusal):
        return found
    expr, kind = found
    if kind != 'view':
        return Refusal(
            'Balloon needs an assembly view.',
            'A part face is not an instance in the assembly.',
        )
    catalog = _view_catalog(tree)
    index = _catalog_index(catalog, expr)
    if index is None or not catalog[index]['ctor'].endswith('AssemblyView'):
        return Refusal(
            'Balloon needs an assembly view.',
            'A part view has no instance to balloon.',
        )
    return expr


def _enum_member(enum, value):
    if isinstance(value, enum):
        return value.name
    if isinstance(value, str):
        key = value.strip()
        if key in enum.__members__:
            return key
        short = key.split('.')[-1]
        if short in enum.__members__:
            return short
    return None


def _view_catalog(tree) -> list:
    """Each view the sheet registers, in order, with a source expression.

    An assignment keeps its name. A bare ``d.view(...)`` is ``d.views[N]``,
    which is what a hit box addresses. A detail's parent is the nearest
    preceding orthographic view, not whichever view was named first.
    """
    rows = []
    for node in tree.body:
        call = _stmt_call(node)
        if call is None or not isinstance(call.func, ast.Attribute):
            continue
        if call.func.attr == 'view' and call.args and isinstance(call.args[0], ast.Call):
            ctor = _call_name(call.args[0].func)
            expr = None
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)):
                expr = node.targets[0].id
            rows.append({'ctor': ctor, 'expr': expr, 'call': call})
        elif call.func.attr == 'auxiliary_view':
            # ``auxiliary_view`` registers one view (and one callout).
            expr = None
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)):
                expr = node.targets[0].id
            rows.append({'ctor': 'AuxiliaryView', 'expr': expr, 'call': call})
        elif call.func.attr == 'standard_layout':
            count = 1
            if (call.args and isinstance(call.args[0], ast.Constant)
                    and isinstance(call.args[0].value, str)):
                from kenforma.drawing.document import layout_view_counts
                count = layout_view_counts().get(call.args[0].value, 1)
            rows.extend({'ctor': 'OrthographicView', 'expr': None, 'call': call}
                        for _ in range(count))
    for index, row in enumerate(rows):
        if row['expr'] is None:
            row['expr'] = f'd.views[{index}]'
    return rows


def _catalog_index(catalog, expr: str):
    if isinstance(expr, str) and expr.startswith('d.views[') and expr.endswith(']'):
        index = int(expr[len('d.views['):-1])
        if 0 <= index < len(catalog):
            return index
    for index, row in enumerate(catalog):
        if row['expr'] == expr:
            return index
    return None


def _drawing_source(drawing):
    if drawing is None:
        return None
    for attr in ('kendraw_source', 'source_text'):
        value = getattr(drawing, attr, None)
        if isinstance(value, str):
            return value
    path = getattr(drawing, 'source_path', None)
    if path is None:
        return None
    file = Path(path)
    if not file.is_file():
        return None
    try:
        return file.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return None


def _shape_refusal(verb_id, target):
    if verb_id == 'dimension':
        to_face = _face_identifier(getattr(target, 'to_face', None)) if target is not None else None
        if not _face_id_from(target) or not to_face:
            return Refusal(
                'A dimension needs two faces the caller chose.',
                'A view hit chooses the view, not the feature.',
            )
    elif verb_id == 'hole_callout':
        if not _feature_name_from(target):
            return Refusal(
                'Hole callout needs the hole the caller chose.',
                'A view hit chooses the view, not the feature.',
            )
    elif verb_id in ('datum_symbol', 'gdt'):
        if _target_is_view_only(target):
            return Refusal(
                'This verb needs a face or a dimension.',
                'A view hit chooses the view, not the feature.',
            )
    elif verb_id == 'balloon':
        if target is None:
            return Refusal(
                'Balloon needs an assembly view.',
                'A part face is not an instance in the assembly.',
            )
    elif verb_id in ('surface_finish', 'weld'):
        if not _face_id_from(target):
            return Refusal(
                'This verb needs a face.',
                'A view hit chooses the view, not the feature.',
            )
    elif verb_id == 'detail_callout' and target is None:
        return Refusal(
            'Detail callout needs a view already on the sheet.',
            'It does not create a view.',
        )
    elif verb_id in _VIEW_EDIT_VERBS and target is None:
        return Refusal(
            f'{_VIEW_EDIT_VERBS[verb_id]} needs a view already on the sheet.',
            'Click the view it applies to.',
        )
    return None


def _structure_refusal(verb_id, tree, target=None):
    if verb_id in ('base_view', 'section_view', 'detail_view', 'standard_layout'):
        part = _part_name(tree)
        if isinstance(part, Refusal):
            return part
    if verb_id in ('assembly_view', 'parts_list', 'balloon'):
        assembly = _assembly_name(tree)
        if isinstance(assembly, Refusal):
            return assembly
    if verb_id == 'balloon':
        view = _assembly_view_expr(tree, target)
        if isinstance(view, Refusal):
            return view
    if verb_id == 'parts_list' and _tree_calls_named(tree, 'PartsList'):
        return Refusal('This drawing already has a parts list.')
    if verb_id == 'revision_block' and _tree_calls_named(tree, 'RevisionBlock'):
        return Refusal('This drawing already has a revision history.')
    if verb_id == 'detail_callout':
        catalog = _view_catalog(tree)
        if not any(row['ctor'].endswith('DetailView') for row in catalog):
            return Refusal(
                'Detail callout needs a detail view already on the sheet.',
                'It does not create one.',
            )
        if not any(row['ctor'].endswith('OrthographicView') for row in catalog):
            return Refusal(
                'Detail callout needs the view the detail was taken from.',
            )
    return None


def _verb_available(verb, drawing, target):
    if verb.kind == 'action':
        return True
    shape = _shape_refusal(verb.id, target)
    if isinstance(shape, Refusal):
        return shape
    source = _drawing_source(drawing)
    if not isinstance(source, str):
        return True
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    structural = _structure_refusal(verb.id, tree, target)
    if isinstance(structural, Refusal):
        return structural
    return True


def _emit_part_view(source, tree, target, options, *, summary, body_for):
    part = _part_name(tree)
    if isinstance(part, Refusal):
        return part
    return body_for(part), summary


def _base_view(source, tree, target, options):
    return _emit_part_view(
        source, tree, target, options,
        summary='Inserted a base view.',
        body_for=lambda part: (
            'from kenforma.drawing.view.orthographic import '
            'OrthographicView as _OrthographicView\n'
            f'd.view(_OrthographicView(part={part}, projection="front", '
            f'pos=(180.0, 150.0)))\n'
        ),
    )


def _section_view(source, tree, target, options):
    return _emit_part_view(
        source, tree, target, options,
        summary='Inserted a section view.',
        body_for=lambda part: (
            'from kenforma.drawing.view.section import SectionView as _SectionView\n'
            'd.view(_SectionView(\n'
            f'    part={part}, projection="front", pos=(120.0, 140.0)))\n'
        ),
    )


def _detail_center(options):
    center = options.get('center_3d', options.get('center'))
    radius = options.get('radius_3d', options.get('radius'))
    if not (isinstance(center, (tuple, list)) and len(center) == 3):
        return Refusal(
            'Detail view centre and radius come from the caller.',
            'Pass center_3d and radius_3d. The verb does not pick a region.',
        )
    try:
        coords = tuple(float(item) for item in center)
        radius_value = float(radius)
    except (TypeError, ValueError):
        return Refusal(
            'Detail view centre and radius come from the caller.',
            'Pass center_3d and radius_3d. The verb does not pick a region.',
        )
    if radius_value <= 0:
        return Refusal(
            'Detail view radius has to be greater than zero.',
            'Pass radius_3d. The verb does not pick a region.',
        )
    return coords, radius_value


def _detail_view(source, tree, target, options):
    region = _detail_center(options)
    if isinstance(region, Refusal):
        return region
    coords, radius_value = region
    return _emit_part_view(
        source, tree, target, options,
        summary='Inserted a detail view.',
        body_for=lambda part: (
            'from kenforma.drawing.view.detail import DetailView as _DetailView\n'
            'd.view(_DetailView(\n'
            f'    part={part}, projection="front", pos=(300.0, 160.0),\n'
            f'    center_3d={coords!r}, radius_3d={radius_value!r}))\n'
        ),
    )


def _standard_layout(source, tree, target, options):
    return _emit_part_view(
        source, tree, target, options,
        summary='Inserted a standard layout.',
        body_for=lambda part: (
            f"d.standard_layout('front_only', part={part})\n"
        ),
    )


def _assembly_view(source, tree, target, options):
    assembly = _assembly_name(tree)
    if isinstance(assembly, Refusal):
        return assembly
    body = (
        'from kenforma.drawing.view.assembly import AssemblyView as _AssemblyView\n'
        f'd.view(_AssemblyView(assembly={assembly}, projection="front", '
        f'pos=(250.0, 160.0)))\n'
    )
    return body, 'Inserted an assembly view.'


def _dimension(source, tree, target, options):
    face_id = _face_id_from(target)
    to_face = _face_identifier(getattr(target, 'to_face', None)) if target is not None else None
    if to_face is None:
        to_face = _face_identifier(options.get('to_face'))
    if not face_id or not to_face:
        return Refusal(
            'A dimension needs two faces the caller chose.',
            'A view hit chooses the view, not the feature.',
        )
    if face_id == to_face:
        return Refusal(
            'A dimension needs two different faces.',
            'The same face twice is a zero-length dimension.',
        )
    found = _expr_of(tree, _view_piece(target))
    if isinstance(found, Refusal):
        return found
    view, kind = found
    if kind != 'view':
        return Refusal(
            'A dimension needs the view the faces are drawn in.',
            'A view hit chooses the view, not the feature.',
        )
    part = _part_name(tree)
    if isinstance(part, Refusal):
        return part
    body = (
        'from kenforma.drawing.annotation.dimension import '
        'LinearDimension as _LinearDimension\n'
        f'd.annotate(_LinearDimension(\n'
        f'    from_={view}.endpoint({part}.named_face({face_id!r}), at="centroid"),\n'
        f'    to_={view}.endpoint({part}.named_face({to_face!r}), at="centroid"),\n'
        f'    pos=(float({view}.pos[0]), float({view}.pos[1]) + 40.0)))\n'
    )
    return body, 'Inserted a dimension.'


def _note(source, tree, target, options):
    text = options.get('text')
    if text is None:
        text = NOTE_PLACEHOLDER
    body = (
        'from dataclasses import replace as _replace\n'
        f'_notes = (d.metadata.notes + "\\n" + {text!r}).strip()\n'
        'd.metadata = _replace(d.metadata, notes=_notes)\n'
    )
    return body, 'Inserted a note.'


def _gdt(source, tree, target, options):
    anchor = _feature_anchor(tree, target, allow_dimension=True)
    if isinstance(anchor, Refusal):
        return anchor
    applies, face_id, _view, part = anchor
    declared = _tolerances_on_face(_live_part(target), face_id)
    if declared is None:
        return Refusal(
            'GD&T reads the tolerance the part declares on this face.',
            'Pass the part with the face. The verb does not search the other faces.',
        )
    if not declared:
        return Refusal(
            f'Face {face_id!r} declares no geometric tolerance.',
            'Declare it on the part, or choose the face that does.',
        )
    chosen = options.get('characteristic')
    if len(declared) > 1 and chosen is None:
        names = ', '.join(
            getattr(getattr(item, 'characteristic', None), 'name', '?')
            for item in declared
        )
        return Refusal(
            f'Face {face_id!r} declares {len(declared)} tolerances ({names}).',
            'Pass characteristic. The verb does not pick one.',
        )
    characteristic = None
    if chosen is not None:
        name = getattr(chosen, 'name', None)
        if not isinstance(name, str):
            name = str(chosen).split('.')[-1]
        known = [
            getattr(getattr(item, 'characteristic', None), 'name', None)
            for item in declared
        ]
        if name not in known:
            return Refusal(
                f'Face {face_id!r} does not declare {name}.',
                'Pass a characteristic that face declares.',
            )
        characteristic = name
    elif len(declared) == 1:
        characteristic = None
    args = f'{part}.named_face({face_id!r})'
    imports = (
        'from kenforma.drawing.annotation.gdt import '
        'FeatureControlFrame as _FeatureControlFrame\n'
    )
    if characteristic is not None:
        imports = (
            'from kenforma.drawing.annotation.gdt import (\n'
            '    FeatureControlFrame as _FeatureControlFrame,\n'
            '    Characteristic as _Characteristic,\n'
            ')\n'
        )
        args += f', _Characteristic.{characteristic}'
    body = (
        imports
        + 'd.annotate(_FeatureControlFrame.of(\n'
        + f'    {args}, applies_to={applies}))\n'
    )
    return body, 'Inserted a GD&T frame.'


def _datum(source, tree, target, options):
    anchor = _feature_anchor(tree, target, allow_dimension=True)
    if isinstance(anchor, Refusal):
        return anchor
    applies, face_id, _view, _part = anchor
    part = _live_part(target)
    if part is None:
        return Refusal(
            'Datum reads the letter the part declares on this face.',
            'Mark as datum on the part, on this face.',
        )
    letters = _letters_on_face(part, face_id)
    if not letters:
        return Refusal(
            f'Face {face_id!r} declares no datum.',
            'Mark as datum on the part, on this face.',
        )
    if len(letters) > 1:
        shown = ', '.join(letters)
        return Refusal(
            f'Face {face_id!r} declares {len(letters)} datums ({shown}).',
            'The verb does not pick one.',
        )
    letter = letters[0]
    if letter in _datum_letters(tree):
        return Refusal(
            f'Datum {letter} is already on this drawing.',
            'The symbol uses the letter that face declares, and does not invent another.',
        )
    body = (
        'from kenforma.drawing.annotation.datum_symbol import '
        'DatumFeatureSymbol as _DatumFeatureSymbol\n'
        f'd.annotate(_DatumFeatureSymbol(datum={letter!r}, applies_to={applies}))\n'
    )
    return body, f'Inserted datum {letter}.'


def _surface(source, tree, target, options):
    from kenforma.drawing.annotation.surface_finish import SurfaceKind

    anchor = _feature_anchor(tree, target, allow_dimension=False)
    if isinstance(anchor, Refusal):
        return anchor
    applies, _face_id, _view, _part = anchor
    kind = _enum_member(SurfaceKind, options.get('kind', options.get('surface_kind')))
    if kind is None:
        return Refusal(
            'Surface finish kind comes from the caller.',
            'Pass kind. The verb does not assume REMOVE.',
        )
    body = (
        'from kenforma.drawing.annotation.surface_finish import (\n'
        '    SurfaceFinish as _SurfaceFinish,\n'
        '    SurfaceKind as _SurfaceKind,\n'
        ')\n'
        f'd.annotate(_SurfaceFinish(\n'
        f'    kind=_SurfaceKind.{kind}, applies_to={applies}))\n'
    )
    return body, 'Inserted a surface finish.'


def _drawing_faces(drawing) -> tuple:
    sheets = getattr(drawing, 'sheets', None) or (drawing,)
    try:
        return tuple(sheets)
    except TypeError:
        return (drawing,)


def duplicate_balloon_groups(drawing) -> tuple:
    """``DuplicateBalloonItems`` for each find number repeated on one sheet.

    Grouped on ``str(balloon.item)``, the rendered find number, so
    ``Balloon(item='4')`` and a ``for_instance`` item ``4`` are one
    group. The same number on two sheets is two callouts, not this
    finding. Balloons stay in annotation order.
    """
    from kenforma.drawing.annotation.balloon import Balloon

    found = []
    for sheet in _drawing_faces(drawing):
        groups: dict = {}
        order: list = []
        for annotation in getattr(sheet, 'annotations', ()) or ():
            if not isinstance(annotation, Balloon):
                continue
            key = str(annotation.item)
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(annotation)
        for key in order:
            balloons = tuple(groups[key])
            if len(balloons) > 1:
                found.append(DuplicateBalloonItems(item=key, balloons=balloons))
    return tuple(found)


def unballooned_items(drawing) -> tuple:
    """``UnballoonedItem`` for each parts-list row no balloon carries.

    A find number on any sheet of the drawing covers the row: the
    parts list is for the whole drawing. Matching uses
    ``str(item)``, the same key :func:`duplicate_balloon_groups`
    groups on. A drawing with no ``PartsList`` gives nothing.
    """
    from kenforma.drawing.annotation.balloon import Balloon
    from kenforma.drawing.annotation.parts_list import PartsList

    carried = set()
    faces = _drawing_faces(drawing)
    for sheet in faces:
        for annotation in getattr(sheet, 'annotations', ()) or ():
            if isinstance(annotation, Balloon):
                carried.add(str(annotation.item))
    found = []
    for sheet in faces:
        for annotation in getattr(sheet, 'annotations', ()) or ():
            if not isinstance(annotation, PartsList):
                continue
            rows = getattr(getattr(annotation, 'bom', None), 'rows', ()) or ()
            for row in rows:
                if str(row.item) in carried:
                    continue
                instances = tuple(getattr(row, 'instances', ()) or ())
                found.append(UnballoonedItem(item=row.item, instances=instances))
    return tuple(found)


def _balloon_instances(tree) -> list:
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not _call_name(node.func).endswith('for_instance'):
            continue
        if (len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
                and isinstance(node.args[1].value, str)):
            found.append(node.args[1].value)
    return found


def _balloon_items(tree) -> set:
    items = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or _call_name(node.func) != 'Balloon':
            continue
        for kw in node.keywords:
            if (kw.arg == 'item' and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, int)):
                items.add(kw.value.value)
    return items


def _parts_list_bom_expr(source: str, tree) -> Optional[str]:
    """The parts list's ``bom`` expression, as written in ``source``.

    A name (``bom = bill_of_materials(assembly)``, then
    ``PartsList(bom=bom)``) comes back as that name, so the balloon
    and the list share one bill. An inline call comes back as its
    exact source text. ``None`` when the sheet has no parts list.
    """
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not _call_name(node.func).endswith('PartsList'):
            continue
        bom_node = None
        for keyword in node.keywords:
            if keyword.arg == 'bom':
                bom_node = keyword.value
                break
        if bom_node is None and node.args:
            bom_node = node.args[0]
        if bom_node is None:
            continue
        segment = ast.get_source_segment(source, bom_node)
        if segment:
            return segment
        return ast.unparse(bom_node)
    return None


def _balloon_call(bom_expr: str, instance: str, applies: str, *, import_bill: bool) -> str:
    lines = [
        'from kenforma.drawing.annotation.balloon import Balloon as _Balloon\n',
    ]
    if import_bill:
        lines.append(
            'from kenforma.drawing.bom import bill_of_materials as _bill_of_materials\n'
        )
    lines.append(
        'd.annotate(_Balloon.for_instance(\n'
        f'    {bom_expr}, {instance!r}, applies_to={applies}))\n'
    )
    return ''.join(lines)


def _balloon(source, tree, target, options):
    view = _assembly_view_expr(tree, target)
    if isinstance(view, Refusal):
        return view
    instance = options.get('instance')
    face = options.get('face', options.get('face_id'))
    if not isinstance(face, str) or not face:
        face = _face_id_from(target)
    if not isinstance(instance, str) or not instance or not isinstance(face, str) or not face:
        return Refusal(
            "Balloon's item comes from a parts-list row.",
            'Pass instance and face. The leader is the assembly view\'s '
            'named face for that instance, not a part face.',
        )
    applies = f'{view}.face({view}.named_face({instance!r}, {face!r}))'
    bom = options.get('bom', getattr(target, 'bom', None))
    if bom is not None:
        if not hasattr(bom, 'row_for'):
            return Refusal(
                "Balloon's item comes from a parts-list row.",
                'Pass the parts list bill so the item number is that row\'s.',
            )
        row = bom.row_for(instance)
        if row is None:
            return Refusal(
                f'No parts-list row contains {instance!r}.',
                'The item number has to be a row that exists.',
            )
        item = getattr(row, 'item', None)
        assembly = _assembly_name(tree)
        if isinstance(assembly, Refusal):
            return assembly
        used = set(_balloon_items(tree))
        for previous in _balloon_instances(tree):
            previous_row = bom.row_for(previous)
            if previous_row is not None:
                used.add(getattr(previous_row, 'item', None))
            if previous == instance:
                used.add(item)
        if item in used:
            return Refusal(
                f'Item {item} is already ballooned.',
                'Two clicks do not both take item 1. Each balloon is a different parts-list row.',
            )
        body = _balloon_call(
            f'_bill_of_materials({assembly})', instance, applies, import_bill=True,
        )
        return body, f'Inserted balloon item {item}.'
    if instance in _balloon_instances(tree):
        return Refusal(
            f'{instance!r} already has a balloon.',
            'A second balloon for the same instance is a duplicate.',
        )
    bom_expr = _parts_list_bom_expr(source, tree)
    if bom_expr is None:
        assembly = _assembly_name(tree)
        if isinstance(assembly, Refusal):
            return assembly
        body = _balloon_call(
            f'_bill_of_materials({assembly})', instance, applies, import_bill=True,
        )
    else:
        body = _balloon_call(bom_expr, instance, applies, import_bill=False)
    return body, f"Inserted a balloon for {instance!r}."


def _hole_callout(source, tree, target, options):
    feature = options.get('feature', options.get('feature_name'))
    if not isinstance(feature, str) or not feature.strip():
        feature = _feature_name_from(target)
    else:
        feature = feature.strip()
    if not feature:
        return Refusal(
            'Hole callout needs the hole the caller chose.',
            'Pass the feature name or the hole circle. A view hit does not choose a hole.',
        )
    found = _expr_of(tree, _view_piece(target))
    if isinstance(found, Refusal):
        return found
    view, kind = found
    if kind != 'view':
        return Refusal(
            'Hole callout needs the view the hole is drawn in.',
            'A view hit chooses the view, not the feature.',
        )
    body = (
        'from kenforma.drawing.annotation.hole_callout import '
        'HoleCallout as _HoleCallout\n'
        f'd.annotate(_HoleCallout.of(\n'
        f'    {view}, {feature!r},\n'
        f'    pos=(float({view}.pos[0]) - 40.0, float({view}.pos[1]) + 40.0)))\n'
    )
    return body, 'Inserted a hole callout.'


def _weld(source, tree, target, options):
    from kenforma.drawing.annotation.weld import WeldSide, WeldType

    anchor = _feature_anchor(tree, target, allow_dimension=False)
    if isinstance(anchor, Refusal):
        return anchor
    applies, _face_id, _view, _part = anchor
    weld = _enum_member(WeldType, options.get('weld', options.get('weld_type')))
    side = _enum_member(WeldSide, options.get('side', options.get('weld_side')))
    if weld is None or side is None:
        return Refusal(
            'Weld type and side come from the caller.',
            'Pass weld and side. The verb does not assume FILLET on the arrow side.',
        )
    if weld == 'SURFACING' and side != 'ARROW':
        return Refusal(
            'A surfacing weld goes on the arrow side.',
            'Pass side=ARROW with weld=SURFACING.',
        )
    body = (
        'from kenforma.drawing.annotation.weld import (\n'
        '    WeldSymbol as _WeldSymbol,\n'
        '    WeldType as _WeldType,\n'
        '    WeldSide as _WeldSide,\n'
        ')\n'
        f'd.annotate(_WeldSymbol(\n'
        f'    weld=_WeldType.{weld}, side=_WeldSide.{side}, applies_to={applies}))\n'
    )
    return body, 'Inserted a weld symbol.'


#: Verbs that change a view already on the sheet, with the noun their
#: refusals use.
_VIEW_EDIT_VERBS = {
    'auxiliary_view': 'Auxiliary view',
    'break_view': 'Break view',
    'crop_view': 'Crop view',
}


def _target_view(tree, target, noun):
    """``(expression, catalog ctor)`` of the view the caller chose."""
    if target is None:
        return Refusal(
            f'{noun} needs a view already on the sheet.',
            'Click the view it applies to.',
        )
    found = _expr_of(tree, _view_piece(target))
    if isinstance(found, Refusal):
        return found
    expr, kind = found
    if kind != 'view':
        return Refusal(
            f'{noun} needs a view already on the sheet.',
            'A dimension or note is not a view.',
        )
    catalog = _view_catalog(tree)
    index = _catalog_index(catalog, expr)
    ctor = catalog[index]['ctor'] if index is not None else ''
    return expr, ctor


def _caller_numbers(options, names, noun):
    """Finite floats for ``names`` from ``options``, or a refusal."""
    values = []
    for name in names:
        try:
            value = float(options.get(name))
        except (TypeError, ValueError):
            value = math.nan
        if not math.isfinite(value):
            return Refusal(
                f'{noun} values come from the caller.',
                f"Pass {', '.join(names)}. The verb does not pick them.",
            )
        values.append(value)
    return tuple(values)


def _auxiliary_view(source, tree, target, options):
    noun = 'Auxiliary view'
    found = _target_view(tree, target, noun)
    if isinstance(found, Refusal):
        return found
    expr, ctor = found
    if ctor and not ctor.endswith('OrthographicView'):
        return Refusal(
            'Auxiliary view needs a principal orthographic view as its parent.',
            'A section, detail, or auxiliary view is not a parent.',
        )
    face = str(options.get('face_name') or '').strip()
    numbers = _caller_numbers(options, ('distance',), noun)
    if not face or isinstance(numbers, Refusal):
        return Refusal(
            'Auxiliary view needs a face and a distance.',
            'Type the face name and a distance in mm.',
        )
    (distance,) = numbers
    if distance <= 0.0:
        return Refusal('Auxiliary view distance must be more than 0 mm.')
    body = (
        f'd.auxiliary_view({expr}, face={face!r}, distance={distance!r})\n'
    )
    return body, 'Inserted an auxiliary view.'


#: Vertical break lines remove an x span; a horizontal break removes a y span.
_BREAK_DIRECTION_LABELS = ('Vertical break', 'Horizontal break')
_BREAK_DIRECTION_AXES = {
    'vertical break': 'x',
    'horizontal break': 'y',
    'x': 'x',
    'y': 'y',
}


def _break_direction_choices(drawing, chosen) -> tuple:
    return _BREAK_DIRECTION_LABELS


#: The word a break direction reads as in refusal copy.
_BREAK_AXIS_WORDS = {'x': 'vertical', 'y': 'horizontal'}


def _view_breaks(tree, index, catalog=None) -> list:
    """``(axis, start, end)`` of the literal breaks on catalog view ``index``.

    A break counts when its receiver resolves to the same catalog row,
    so ``top.add_break`` and ``d.views[0].add_break`` both count for the
    first view. Breaks with non-literal arguments, or an axis that is
    not a plain string, are skipped; the rebuild still checks those.
    """
    if index is None:
        return []
    if catalog is None:
        catalog = _view_catalog(tree)
    names = ('direction', 'start', 'end')
    found = []
    for node in _attr_calls(tree, 'add_break'):
        call = _stmt_call(node)
        receiver = ast.unparse(call.func.value)
        if _catalog_index(catalog, receiver) != index:
            continue
        values = dict(zip(names, call.args))
        values.update(
            (kw.arg, kw.value) for kw in call.keywords if kw.arg in names)
        try:
            axis, start, end = (ast.literal_eval(values[n]) for n in names)
            start, end = float(start), float(end)
            known = axis in _BREAK_AXIS_WORDS
        except (KeyError, TypeError, ValueError, SyntaxError):
            continue
        if known:
            found.append((axis, start, end))
    return found


def _break_cross(tree, catalog, index, direction):
    """A refusal when the view already breaks the other way.

    Mirrors ``validate_break``: one direction per view.
    """
    for axis, _start, _end in _view_breaks(tree, index, catalog):
        if axis != direction:
            have = _BREAK_AXIS_WORDS[axis]
            return Refusal(
                f'This view already has a {have} break, and a view '
                'breaks in one direction only.',
                f'Choose {have.capitalize()} break, or delete the '
                f'{have} break first.',
            )
    return None


def _break_overlap(tree, catalog, index, start, end):
    """A refusal when the new span overlaps a break already on the view.

    Mirrors ``validate_break``: no two spans overlap (touching ends are
    fine). Every break on the view is checked, not only the first.
    """
    for _axis, other_start, other_end in _view_breaks(tree, index, catalog):
        if start < other_end and other_start < end:
            span = f'{other_start:g} to {other_end:g} mm'
            return Refusal(
                f'This break overlaps the break from {span}.',
                f'Type a start and end outside {span}.',
            )
    return None


def _scale_literal(node):
    """``(multiplier, ratio text)`` of a literal scale, ``'inherit'`` for
    ``None``, or None when the source does not say for sure."""
    try:
        value = ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None
    if value is None:
        return 'inherit'
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    from kenforma.drawing.sheet import parse_scale_ratio
    try:
        multiplier = parse_scale_ratio(value)
    except (ValueError, TypeError, ZeroDivisionError):
        return None
    if isinstance(value, str) and ':' in value:
        text = value.strip()
    elif multiplier < 1.0:
        text = f'1:{1.0 / multiplier:g}'
    else:
        text = f'{multiplier:g}:1'
    return multiplier, text


def _ctor_scale(ctor):
    """The view constructor's own scale: ``(multiplier, text)``,
    ``'inherit'`` when it has none, or None when unsure."""
    if not isinstance(ctor, ast.Call):
        return None
    if any(kw.arg is None for kw in ctor.keywords):
        return None
    for kw in ctor.keywords:
        if kw.arg == 'scale':
            return _scale_literal(kw.value)
    if any(isinstance(arg, ast.Starred) for arg in ctor.args):
        return None
    if len(ctor.args) >= 4 and _call_name(ctor.func).endswith('OrthographicView'):
        # part, projection, pos, scale: the dataclass field order.
        return _scale_literal(ctor.args[3])
    if len(ctor.args) > 1:
        return None
    return 'inherit'


def _sheet_scale_source(tree, name):
    """The scale of the sheet ``name = Drawing(...)`` was built with, or
    None when the file could change or hide it."""
    bound = []
    for node in tree.body:
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign)):
            targets = [node.target]
        for target in targets:
            if isinstance(target, ast.Name) and target.id == name:
                bound.append(node)
            if (isinstance(target, ast.Attribute) and target.attr == 'sheet'
                    and isinstance(target.value, ast.Name)
                    and target.value.id == name):
                value = node.value
                # The title-block verb's _replace(NAME.sheet, title_block=...)
                # keeps the scale; anything else may change it.
                keeps = (isinstance(value, ast.Call)
                         and _call_name(value.func) == '_replace'
                         and len(value.args) == 1
                         and ast.unparse(value.args[0]) == f'{name}.sheet'
                         and not any(kw.arg in (None, 'scale')
                                     for kw in value.keywords))
                if not keeps:
                    return None
    if len(bound) != 1 or not isinstance(bound[0], ast.Assign):
        return None
    drawing = bound[0].value
    if not (isinstance(drawing, ast.Call) and _call_name(drawing.func) == 'Drawing'):
        return None
    sheet = next((kw.value for kw in drawing.keywords if kw.arg == 'sheet'), None)
    if sheet is None and drawing.args:
        sheet = drawing.args[0]
    if not isinstance(sheet, ast.Call):
        return None
    func = sheet.func
    is_sheet = (
        (isinstance(func, ast.Name) and func.id == 'Sheet')
        or (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
            and func.value.id == 'Sheet'))
    if not is_sheet or any(kw.arg is None for kw in sheet.keywords):
        return None
    if isinstance(func, ast.Name) and len(sheet.args) > 2:
        return None
    for kw in sheet.keywords:
        if kw.arg == 'scale':
            found = _scale_literal(kw.value)
            return None if found == 'inherit' else found
    return 1.0, '1:1'


def _view_scale(tree, catalog, index):
    """``(multiplier, ratio text)`` the view is drawn at, read from literals.

    Mirrors ``View.effective_scale``: the view's own scale, else the
    sheet's. An auxiliary view carries its parent's own scale. Returns
    None (fail open) whenever the source does not say for sure: a
    standard_layout row, a view on another receiver, a non-literal or
    replaced sheet, a ``.scale =`` assignment, or an unparseable scale.
    A view's own literal scale is exact wherever it is registered,
    because ``effective_scale`` returns it first.
    """
    if index is None or not 0 <= index < len(catalog):
        return None
    for node in tree.body:
        # A hand-written ``top.scale = ...`` after construction: unsure.
        targets = (node.targets if isinstance(node, ast.Assign)
                   else [node.target]
                   if isinstance(node, (ast.AugAssign, ast.AnnAssign)) else [])
        if any(isinstance(t, ast.Attribute) and t.attr == 'scale'
               for t in targets):
            return None
    row = catalog[index]
    call = row.get('call')
    if call is None or call.func.attr == 'standard_layout':
        return None
    receiver = call.func.value
    if not isinstance(receiver, ast.Name):
        return None
    if call.func.attr == 'auxiliary_view':
        if not call.args:
            return None
        parent = _catalog_index(catalog, ast.unparse(call.args[0]))
        if parent is None or parent == index:
            return None
        parent_call = catalog[parent].get('call')
        if (parent_call is None or parent_call.func.attr != 'view'
                or not isinstance(parent_call.func.value, ast.Name)
                or parent_call.func.value.id != receiver.id):
            return None
        own = _ctor_scale(parent_call.args[0])
    else:
        own = _ctor_scale(call.args[0])
    if own is None:
        return None
    if own != 'inherit':
        return own
    return _sheet_scale_source(tree, receiver.id)


def _too_short(text, gap):
    return Refusal(
        f"This break is too short to draw at this view's {text} scale.",
        f'Type a start and end more than {gap:g} mm apart.',
    )


def _break_view(source, tree, target, options):
    noun = 'Break view'
    found = _target_view(tree, target, noun)
    if isinstance(found, Refusal):
        return found
    expr, _ctor = found
    direction = _BREAK_DIRECTION_AXES.get(
        str(options.get('direction') or '').strip().casefold())
    numbers = _caller_numbers(options, ('start', 'end'), noun)
    if direction not in ('x', 'y') or isinstance(numbers, Refusal):
        return Refusal(
            'Break view needs a direction, a start, and an end.',
            'Choose Horizontal or Vertical, then type start and end in mm.',
        )
    start, end = numbers
    from kenforma.drawing.view.break_crop import (
        DEFAULT_BREAK_GAP_MM, _EPS, _view_mm,
    )
    if not start + _EPS < end:
        return Refusal('Break view start must be less than its end.')
    # The order the user fixes things in: direction, length, then place.
    catalog = _view_catalog(tree)
    index = _catalog_index(catalog, expr)
    clash = _break_cross(tree, catalog, index, direction)
    if clash is not None:
        return clash
    scale = _view_scale(tree, catalog, index)
    if scale is not None:
        # The draw-time rule, same expression as break_crop._local_breaks.
        gap = _view_mm(DEFAULT_BREAK_GAP_MM, scale[0])
        if gap >= (end - start) - _EPS:
            return _too_short(scale[1], gap)
    clash = _break_overlap(tree, catalog, index, start, end)
    if clash is not None:
        return clash
    body = f'{expr}.add_break({direction!r}, {start!r}, {end!r})\n'
    return body, 'Added a break to the view.'


def _crop_view(source, tree, target, options):
    noun = 'Crop view'
    found = _target_view(tree, target, noun)
    if isinstance(found, Refusal):
        return found
    expr, _ctor = found
    numbers = _caller_numbers(options, ('x_min', 'y_min', 'x_max', 'y_max'), noun)
    if isinstance(numbers, Refusal):
        return Refusal(
            'Crop view needs Left, Bottom, Right, and Top.',
            'Type all four edges in mm.',
        )
    x_min, y_min, x_max, y_max = numbers
    if not (x_min < x_max and y_min < y_max):
        return Refusal('Crop view minimums must be less than its maximums.')
    body = f'{expr}.crop(rectangle=({x_min!r}, {y_min!r}, {x_max!r}, {y_max!r}))\n'
    return body, 'Cropped the view.'


def _detail_callout(source, tree, target, options):
    piece = _view_piece(target)
    found = _expr_of(tree, piece)
    if isinstance(found, Refusal):
        return found
    expr, kind = found
    if kind != 'view':
        return Refusal(
            'Detail callout needs a view already on the sheet.',
            'It does not create a view.',
        )
    catalog = _view_catalog(tree)
    index = _catalog_index(catalog, expr)
    if index is None:
        return Refusal(
            'Detail callout needs a detail view and the view it was taken from.',
            'It does not create either view.',
        )
    ctor = catalog[index]['ctor']
    if ctor.endswith('DetailView'):
        detail = catalog[index]['expr']
        parent = None
        for prev in range(index - 1, -1, -1):
            if catalog[prev]['ctor'].endswith('OrthographicView'):
                parent = catalog[prev]['expr']
                break
        if parent is None:
            return Refusal(
                'Detail callout needs the view the detail was taken from.',
                'It does not create that view.',
            )
    elif ctor.endswith('OrthographicView'):
        parent = catalog[index]['expr']
        detail = None
        for nxt in range(index + 1, len(catalog)):
            if catalog[nxt]['ctor'].endswith('DetailView'):
                detail = catalog[nxt]['expr']
                break
        if detail is None:
            return Refusal(
                'Detail callout needs a detail view already on the sheet.',
                'It does not create one.',
            )
    else:
        return Refusal(
            'Detail callout needs a detail view and the view it was taken from.',
            'It does not create either view.',
        )
    body = (
        'from kenforma.drawing.annotation.detail_callout import '
        'DetailCallout as _DetailCallout\n'
        f'd.annotate(_DetailCallout(\n'
        f'    detail_view={detail}, parent_view={parent}, label={detail}.label))\n'
    )
    return body, 'Inserted a detail callout.'


def _parts_list(source, tree, target, options):
    assembly = _assembly_name(tree)
    if isinstance(assembly, Refusal):
        return assembly
    if _tree_calls_named(tree, 'PartsList'):
        return Refusal(
            'This drawing already has a parts list.',
            'A second click does not add another one.',
        )
    body = (
        'from kenforma.drawing.annotation.parts_list import PartsList as _PartsList\n'
        'from kenforma.drawing.bom import bill_of_materials as _bill_of_materials\n'
        f'd.annotate(_PartsList(bom=_bill_of_materials({assembly}), pos=(20.0, 40.0)))\n'
    )
    return body, 'Inserted a parts list.'


def _revision_block(source, tree, target, options):
    if _tree_calls_named(tree, 'RevisionBlock'):
        return Refusal(
            'This drawing already has a revision history.',
            'A second click does not add another one.',
        )
    from kenforma.drawing.annotation.revision_block import REVISION_BLOCK_ANCHOR
    if REVISION_BLOCK_ANCHOR != 'upper-left':
        return Refusal(
            'RevisionBlock pos is the upper-left corner.',
            f'REVISION_BLOCK_ANCHOR is {REVISION_BLOCK_ANCHOR!r}.',
        )
    body = (
        'from kenforma.drawing.annotation.revision_block import '
        'RevisionBlock as _RevisionBlock\n'
        'd.annotate(_RevisionBlock(\n'
        '    revisions=d.revisions,\n'
        '    pos=(d.sheet.width_mm - 140.0, d.sheet.height_mm - 12.0)))\n'
    )
    return body, 'Inserted a revision history.'


def _add_sheet(source, tree, target, options):
    return 'd.add_sheet()\n', 'Inserted a continuation sheet.'


def _sheet(source, tree, target, options):
    size = options.get('size')
    scale = options.get('scale')
    if size is None or scale is None:
        return Refusal(
            'Sheet size and scale come from the caller.',
            'Pass size and scale. The verb does not pick a sheet.',
        )
    if str(size) not in _SHEET_SIZES:
        return Refusal(f'Unknown sheet size {size!r}.')
    from kenforma.drawing.sheet import (
        SCALE_REFUSAL, parse_scale_ratio, scale_echo)
    try:
        # The body passes str(scale) to Sheet; refuse here what Sheet
        # would raise on at run time (NaN, inf, 0, negative, '1:inf').
        parse_scale_ratio(str(scale))
    except (ValueError, TypeError) as exc:
        # Echo what was typed, as the API sentence does, so the status
        # line and Sheet(scale=...) read the same (#4370 UXC r874_ LOW 2).
        # A ratio-string reason already quotes what was typed and says
        # which part is wrong ('parts must both be positive'); use its
        # words rather than the generic lead (#4377 UXC LOW).
        reason = str(exc)
        echo = scale_echo(str(scale))
        hint = 'Type a ratio like 1:2 or a multiplier like 0.5.'
        if reason.startswith(f'Scale string {echo} '):
            message = reason if reason.endswith('.') else f'{reason}.'
            if 'ratio like 1:2' in message:
                # The form sentence already names the ratio; the hint
                # adds only what a plain number means (#4385 Drawings N1).
                hint = 'A plain number is a multiplier, like 0.5.'
        else:
            message = f'{SCALE_REFUSAL} Got {echo}.'
        return Refusal(message, hint)
    body = (
        'from dataclasses import replace as _replace\n'
        'from kenforma.drawing.sheet import Sheet as _Sheet\n'
        f'_sized = _Sheet.{size}(scale={str(scale)!r})\n'
        'd.sheet = _replace(\n'
        '    d.sheet,\n'
        '    width_mm=_sized.width_mm,\n'
        '    height_mm=_sized.height_mm,\n'
        '    scale=_sized.scale)\n'
    )
    return body, 'Set the sheet size and scale.'


def _title_block(source, tree, target, options):
    block = options.get('title_block')
    if block is None:
        return Refusal(
            'The title block comes from the caller.',
            'Pass title_block. The verb does not replace a custom block with the default.',
        )
    body = (
        'from dataclasses import replace as _replace\n'
        'from pathlib import Path as _Path\n'
        f'd.sheet = _replace(d.sheet, title_block=_Path({str(block)!r}))\n'
    )
    return body, 'Set the title block.'


def _revise(source, tree, target, options):
    letters = _revision_letters(tree)
    if isinstance(letters, Refusal):
        return letters
    from kenforma.drawing.revision import (
        next_revision_letter,
        validate_revision_letter,
    )
    taken = set()
    for letter in letters:
        try:
            taken.add(validate_revision_letter(letter))
        except ValueError as exc:
            return Refusal(str(exc), 'The revision history cannot be parsed.')
    nxt = next_revision_letter(letters[-1] if letters else None)
    while nxt in taken:
        nxt = next_revision_letter(nxt)
    description = options.get('description')
    if not isinstance(description, str) or not description.strip():
        return Refusal(
            'A revision needs a description.',
            'Pass description. The verb does not write <revision> on its own.',
        )
    if description.strip() == REVISION_PLACEHOLDER:
        return Refusal(
            'A revision needs a description.',
            'Pass description. The verb does not write <revision> on its own.',
        )
    return f'd.revise({nxt!r}, {description!r})\n', 'Recorded a revision.'


def _run_check(drawing, *, path=None):
    found = tuple(check(drawing))
    return ActionResult(summary='Checked the drawing.', findings=found)


def _run_stale(drawing, *, path=None):
    found = tuple(
        Finding('stale_part_refs', item) for item in drawing.stale_part_refs()
    )
    return ActionResult(summary='Stale part references.', findings=found)


def _run_export(drawing, *, path=None, backend: str):
    if path is None:
        reason = Refusal(f'Export {backend.upper()} needs a path.')
        return ActionResult(summary=reason.message, refused=reason)
    if backend == 'dxf':
        from kenforma.drawing.backend.dxf import export as write
        written = write(drawing, path)
    elif backend == 'dxf2013':
        from kenforma.drawing.backend.dxf_r2013 import export as write
        written = write(drawing, path)
    elif backend == 'dwg_ext':
        from kenforma.export.dwg_converter import (
            DwgConverterError,
            export_drawing_to_dwg,
        )
        try:
            written = export_drawing_to_dwg(drawing, path)
        except DwgConverterError as exc:
            reason = Refusal(str(exc))
            return ActionResult(summary=reason.message, refused=reason)
        paths = list(written) if isinstance(written, (list, tuple)) else [written]
        listed = ', '.join(str(item) for item in paths)
        summary = 'Exported DWG (via converter)'
        if listed:
            summary = f'{summary}: {listed}'
        return ActionResult(summary=summary, path=paths)
    else:
        from kenforma.drawing.dwg import export as write
        written = write(drawing, path)
    return ActionResult(summary=f'Exported {backend.upper()}.', path=written)


def _run_dxf(drawing, *, path=None):
    return _run_export(drawing, path=path, backend='dxf')


def _run_dxf_r2013(drawing, *, path=None):
    return _run_export(drawing, path=path, backend='dxf2013')


def _run_dwg(drawing, *, path=None):
    return _run_export(drawing, path=path, backend='kf1dwg')


def _run_dwg_converter(drawing, *, path=None):
    return _run_export(drawing, path=path, backend='dwg_ext')


def _release_path(drawing):
    source = getattr(drawing, 'source_path', None)
    if source is None:
        return None
    return Path(source).with_suffix('.tex')


def _content_errors():
    """What a strict release re-raises for one annotation or view."""
    from kenforma.drawing.backend._backend_base import (
        AnchorUnresolved,
        AnnotationUnsupported,
    )
    from kenforma.drawing.view.orthographic import (
        UnboundFaceError,
        UnknownEndpointError,
    )
    return (
        AnchorUnresolved,
        AnnotationUnsupported,
        UnboundFaceError,
        UnknownEndpointError,
        NotImplementedError,
    )


def _run_release(drawing, *, path=None):
    from kenforma.drawing.document import RELEASE_BACKEND, ReleaseRefused

    if path is not None:
        out = Path(path)
    else:
        out = _release_path(drawing)
    if out is not None and out.suffix.lower() != '.tex':
        reason = Refusal(
            f'Release writes LaTeX, not {out.suffix or "a file with no suffix"}.',
            'Pass a .tex path.',
        )
        return ActionResult(summary=reason.message, refused=reason)
    if out is None:
        reason = Refusal(
            'Release needs a path.',
            'Pass path, or give the drawing a source_path to sit the LaTeX beside.',
        )
        return ActionResult(summary=reason.message, refused=reason)
    if Path(out).exists():
        reason = Refusal(
            f'{out} already exists.',
            'Release does not overwrite an existing LaTeX file.',
        )
        return ActionResult(summary=reason.message, refused=reason)
    try:
        written = drawing.release(out, backend=RELEASE_BACKEND, compile=False)
    except ReleaseRefused as exc:
        reason = Refusal(str(exc))
        return ActionResult(summary='Release refused.', refused=reason)
    except _content_errors() as exc:
        reason = Refusal(str(exc))
        return ActionResult(summary='Release refused.', refused=reason)
    return ActionResult(
        summary=f'Wrote release LaTeX to {written}.',
        path=written,
    )


def _sheet_size_choices(drawing, chosen) -> tuple:
    """Sheet factories the sheet verb accepts. The drawing is not consulted."""
    try:
        return tuple(sorted(_SHEET_SIZES))
    except Exception:
        return ()


def _assembly_views(drawing) -> tuple:
    if drawing is None:
        return ()
    sheets = getattr(drawing, 'sheets', None) or (drawing,)
    try:
        faces = tuple(sheets)
    except TypeError:
        return ()
    found = []
    for sheet in faces:
        for view in getattr(sheet, 'views', ()) or ():
            if type(view).__name__ == 'AssemblyView':
                found.append(view)
    return tuple(found)


def _assembly_view_for_choices(drawing, chosen):
    """The sheet's assembly view, or the one ``chosen`` names.

    One assembly view is the sheet's. Several views need the caller to
    name one, as ``chosen['view']`` or ``chosen['target']`` (the view,
    or an object whose ``view`` is that view). Anything else cannot be
    answered and is ``None`` rather than a guess.
    """
    views = _assembly_views(drawing)
    if not views:
        return None
    if len(views) == 1:
        return views[0]
    if not isinstance(chosen, dict):
        return None
    for key in ('view', 'target'):
        value = chosen.get(key)
        if value in views:
            return value
        inner = getattr(value, 'view', None)
        if inner in views:
            return inner
    return None


def _balloon_instance_choices(drawing, chosen) -> tuple:
    """Instance names on the assembly view the balloon will leader to."""
    try:
        view = _assembly_view_for_choices(drawing, chosen)
        if view is None:
            return ()
        assembly = getattr(view, 'assembly', None)
        instances = getattr(assembly, 'instances', None)
        if not instances:
            return ()
        names = []
        for inst in instances:
            name = getattr(inst, 'name', None)
            if isinstance(name, str) and name:
                names.append(name)
        return tuple(names)
    except Exception:
        return ()


def _balloon_face_choices(drawing, chosen) -> tuple:
    """Named faces ``AssemblyView.named_face(instance, face)`` accepts.

    ``chosen['instance']`` selects the part. Identifiers and aliases
    are both names that lookup accepts.
    """
    try:
        view = _assembly_view_for_choices(drawing, chosen)
        if view is None or not isinstance(chosen, dict):
            return ()
        instance = chosen.get('instance')
        if not isinstance(instance, str) or not instance:
            return ()
        assembly = getattr(view, 'assembly', None)
        part = None
        for inst in getattr(assembly, 'instances', ()) or ():
            if getattr(inst, 'name', None) == instance:
                part = getattr(inst, 'part', None)
                break
        if part is None:
            return ()
        named = getattr(part, 'named_faces', None)
        if not callable(named):
            return ()
        names = []
        for face in named():
            ident = getattr(face, 'identifier', None)
            if isinstance(ident, str) and ident and ident not in names:
                names.append(ident)
            alias = getattr(face, 'alias', None)
            if isinstance(alias, str) and alias and alias not in names:
                names.append(alias)
        return tuple(names)
    except Exception:
        return ()


_DETAIL_FIELDS = (
    CallerField('center_3d', 'Centre'),
    CallerField('radius_3d', 'Radius'),
)
_GDT_FIELDS = (
    CallerField('characteristic', 'Characteristic'),
)
_SURFACE_FIELDS = (
    CallerField('kind', 'Kind'),
)
_BALLOON_FIELDS = (
    CallerField('instance', 'Instance', choices=_balloon_instance_choices),
    CallerField('face', 'Face', choices=_balloon_face_choices),
)
# The refusal hint does not name an identifier (`Pass the feature name
# or the hole circle`), so this stays optional: #2565 still parses that
# hint, and a required name it does not contain would disagree with it.
# ``emit`` reads ``feature`` when the caller passes it.
_HOLE_FIELDS = (
    CallerField('feature', 'Feature', required=False),
)
_WELD_FIELDS = (
    CallerField('weld', 'Weld'),
    CallerField('side', 'Side'),
)
_SHEET_FIELDS = (
    CallerField('size', 'Size', choices=_sheet_size_choices),
    CallerField('scale', 'Scale'),
)
_TITLE_FIELDS = (
    CallerField('title_block', 'Title block'),
)
_REVISE_FIELDS = (
    CallerField('description', 'Description'),
)
_AUXILIARY_FIELDS = (
    CallerField('face_name', 'Face'),
    CallerField('distance', 'Distance (mm)'),
)
_BREAK_FIELDS = (
    CallerField('direction', 'Break', choices=_break_direction_choices),
    CallerField('start', 'Start (mm)'),
    CallerField('end', 'End (mm)'),
)
_CROP_FIELDS = (
    CallerField('x_min', 'Left (mm)'),
    CallerField('y_min', 'Bottom (mm)'),
    CallerField('x_max', 'Right (mm)'),
    CallerField('y_max', 'Top (mm)'),
)

# Display strings and the raw API tokens tests pass map to the same
# DimUnits primary / secondary values. None is Follow the sheet format
# for primary, and "no second unit" for secondary. The live pick list
# names the sheet unit in parentheses; the emitter still accepts the
# bare string and 'sheet'.
_UNITS_FOLLOW = 'Follow the sheet format'
_UNITS_FOLLOW_MM = 'Follow the sheet format (millimetres)'
_UNITS_FOLLOW_INCH = 'Follow the sheet format (inches)'
_UNITS_CHOICE_VALUES = {
    'Millimetres': 'mm',
    'Inches': 'inch',
    _UNITS_FOLLOW: None,
    _UNITS_FOLLOW_MM: None,
    _UNITS_FOLLOW_INCH: None,
    'None': None,
    'mm': 'mm',
    'inch': 'inch',
    'sheet': None,
    'none': None,
}
_UNITS_NONE = 'None'
_UNITS_WORD = {'mm': 'Millimetres', 'inch': 'Inches'}
_UNITS_MISSING = object()
_UNITS_UNKNOWN = object()
_DIMUNITS_IMPORT = 'from kenforma.drawing import DimUnits as _DimUnits\n'


def _lookup_units_choice(raw):
    if raw is None:
        return _UNITS_MISSING
    text = str(raw).strip()
    if not text:
        return _UNITS_MISSING
    if text in _UNITS_CHOICE_VALUES:
        return _UNITS_CHOICE_VALUES[text]
    folded = text.casefold()
    if folded.startswith(_UNITS_FOLLOW.casefold()):
        return None
    for key, value in _UNITS_CHOICE_VALUES.items():
        if key.casefold() == folded:
            return value
    return _UNITS_UNKNOWN


def _front(current, words) -> tuple:
    if current in words:
        return (current,) + tuple(word for word in words if word != current)
    return tuple(words)


def _follow_choice(drawing) -> str:
    """Follow the sheet format, naming the unit the live sheet prints."""
    try:
        from kenforma.drawing.annotation.units import dim_units_from_sheet
        units = dim_units_from_sheet(getattr(drawing, 'sheet', None))
        if getattr(units, 'primary', None) == 'inch':
            return _UNITS_FOLLOW_INCH
    except Exception:
        pass
    return _UNITS_FOLLOW_MM


def _units_primary_choices(drawing, chosen) -> tuple:
    """Dimension-unit pick list. The drawing's current setting is first."""
    try:
        if drawing is None:
            return ()
        follow = _follow_choice(drawing)
        words = ('Millimetres', 'Inches', follow)
        units = getattr(drawing, 'units', None)
        if units is None:
            current = follow
        else:
            current = _UNITS_WORD.get(getattr(units, 'primary', None), follow)
        return _front(current, words)
    except Exception:
        return ()


def _units_secondary_choices(drawing, chosen) -> tuple:
    """Second-unit pick list. Excludes the chosen primary; current first."""
    try:
        if drawing is None:
            return ()
        picked = (chosen or {}).get('primary')
        primary = _lookup_units_choice(picked)
        if primary is _UNITS_MISSING:
            units = getattr(drawing, 'units', None)
            if units is None:
                primary = None
            else:
                primary = getattr(units, 'primary', None)
        elif primary is _UNITS_UNKNOWN:
            return ()
        if primary is None:
            return (_UNITS_NONE,)
        other = 'Inches' if primary == 'mm' else 'Millimetres'
        words = (_UNITS_NONE, other)
        units = getattr(drawing, 'units', None)
        secondary = None if units is None else getattr(units, 'secondary', None)
        current = _UNITS_WORD.get(secondary, _UNITS_NONE)
        return _front(current, words)
    except Exception:
        return ()


def _units_body(primary, secondary, *, import_dimunits=True) -> str:
    if primary is None:
        return 'd.units = None\n'
    args = f'primary={primary!r}'
    if secondary is not None:
        args += f', secondary={secondary!r}'
    assign = f'd.units = _DimUnits({args})\n'
    if not import_dimunits:
        return assign
    return _DIMUNITS_IMPORT + assign


def _has_dimunits_alias(tree) -> bool:
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != 'kenforma.drawing':
            continue
        for alias in node.names:
            if alias.name == 'DimUnits' and alias.asname == '_DimUnits':
                return True
    return False


def _span_holds_other_stmt(tree, node) -> bool:
    start = node.lineno
    end = _stmt_end(node)
    for other in tree.body:
        if other is node:
            continue
        other_start = getattr(other, 'lineno', None)
        if other_start is None:
            continue
        if not (_stmt_end(other) < start or other_start > end):
            return True
    return False


def _is_units_assign(node, name) -> bool:
    target = None
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
    elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
        target = node.target
    if not (isinstance(target, ast.Attribute) and target.attr == 'units'):
        return False
    return isinstance(target.value, ast.Name) and target.value.id == name


def _is_simple_units_assign(node, name) -> bool:
    return (
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and _is_units_assign(node, name)
    )


def _units_assign_nodes(tree, name):
    top = [node for node in tree.body if _is_units_assign(node, name)]
    top_ids = {id(node) for node in top}
    nested = []
    for node in ast.walk(tree):
        if id(node) in top_ids:
            continue
        if _is_units_assign(node, name):
            nested.append(node)
    return top, nested


def _replace_units_stmt(source, node, body, summary):
    eol = _line_end(source)
    if source and not source.endswith(('\n', '\r')):
        source += eol
    lines = _ast_lines(source)
    start = node.lineno
    end = _stmt_end(node)
    comment = _units_trailing_comment(lines[end - 1], node)
    inner = _units_inner_comments(lines[start - 1:end])
    if inner:
        comment = '  ' + '  '.join(inner) + comment.rstrip('\n') + '\n'
    payload = _with_line_end(body.strip('\n') + comment, eol)
    text = ''.join(lines[:start - 1]) + payload + ''.join(lines[end:])
    return SourceEdit(text=text, call_line=start, summary=summary)


def _units_trailing_comment(last_line, node) -> str:
    """``  # note`` after the replaced assignment, then the newline.

    ``end_col_offset`` counts UTF-8 bytes, so slice the encoded line.
    A lone trailing ``;`` is dropped. Anything else after the statement
    gives a bare newline.
    """
    end_col = getattr(node, 'end_col_offset', None)
    if end_col is None:
        return '\n'
    tail = last_line.encode('utf-8')[end_col:].decode('utf-8', 'replace')
    tail = tail.rstrip('\r\n').strip()
    if tail.startswith(';'):
        tail = tail[1:].strip()  # a lone trailing ';' (siblings refuse)
    if not tail.startswith('#'):
        return '\n'
    return '  ' + tail + '\n'


def _units_inner_comments(span) -> list[str]:
    """``# notes`` on the replaced statement's lines before its last.

    A multi-line ``d.units = _DimUnits(  # note`` keeps the opening and
    any argument-line comments, in source order; the last line's own
    comment is ``_units_trailing_comment``'s.
    """
    if len(span) < 2:
        return []
    import io
    import tokenize
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(''.join(span)).readline))
    except (tokenize.TokenError, SyntaxError):
        return []
    return [
        tok.string.strip() for tok in tokens
        if tok.type == tokenize.COMMENT and tok.start[0] < len(span)
    ]


def _drawing_units(source, tree, target, options):
    primary = _lookup_units_choice(options.get('primary'))
    if primary is _UNITS_MISSING or primary is _UNITS_UNKNOWN:
        raw = options.get('primary')
        if primary is _UNITS_UNKNOWN:
            return Refusal(f'Unknown dimension unit {raw!r}.')
        return Refusal(
            'The drawing units come from the caller.',
            'Choose millimetres, inches, or follow the sheet format.',
        )
    secondary = _lookup_units_choice(options.get('secondary'))
    if secondary is _UNITS_MISSING:
        secondary = None
    elif secondary is _UNITS_UNKNOWN:
        return Refusal(
            f'Unknown second unit {options.get("secondary")!r}.')
    if primary is None and secondary is not None:
        return Refusal('Follow the sheet format has no second unit.')
    if secondary is not None and secondary == primary:
        return Refusal('The second unit cannot be the same as the first.')
    name = _drawing_name(tree) or 'd'
    top, nested = _units_assign_nodes(tree, name)
    if nested or len(top) > 1:
        return Refusal(
            'The units are set in more than one place; edit them in the source.')
    summary = 'Set the drawing units.'
    import_dimunits = primary is not None and not _has_dimunits_alias(tree)
    body = _retarget(
        _units_body(primary, secondary, import_dimunits=import_dimunits),
        name,
    )
    if len(top) == 1:
        if not _is_simple_units_assign(top[0], name):
            return Refusal(
                "The units are set in a form this command can't edit; "
                'edit them in the source.')
        if _span_holds_other_stmt(tree, top[0]):
            return Refusal(
                'The units assignment shares a line with another statement; '
                'edit them in the source.')
        return _replace_units_stmt(source, top[0], body, summary)
    return apply_edit(source, body, summary=summary)


def _emit_units(source, target=None, **options):
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    return _drawing_units(source, tree, target, options)


_UNITS_FIELDS = (
    CallerField('primary', 'Dimensions in', choices=_units_primary_choices),
    CallerField(
        'secondary', 'Second unit in brackets',
        choices=_units_secondary_choices,
    ),
)


_VERBS: tuple[DrawingVerb, ...] = (
    DrawingVerb('base_view', 'Base view', 'layout', 'primary', _edit(_base_view)),
    DrawingVerb('section_view', 'Section', 'layout', 'primary', _edit(_section_view)),
    DrawingVerb('detail_view', 'Detail', 'layout', 'primary', _edit(_detail_view),
                caller_fields=_DETAIL_FIELDS),
    DrawingVerb('standard_layout', 'Standard layout', 'layout', 'primary',
                _edit(_standard_layout)),
    DrawingVerb('assembly_view', 'Assembly view', 'layout', 'overflow',
                _edit(_assembly_view)),
    DrawingVerb('auxiliary_view', 'Auxiliary view…', 'layout', 'overflow',
                _edit(_auxiliary_view), caller_fields=_AUXILIARY_FIELDS),
    DrawingVerb('break_view', 'Break view…', 'layout', 'overflow',
                _edit(_break_view), caller_fields=_BREAK_FIELDS),
    DrawingVerb('crop_view', 'Crop view…', 'layout', 'overflow',
                _edit(_crop_view), caller_fields=_CROP_FIELDS),
    DrawingVerb('dimension', 'Dimension', 'annotate', 'primary', _edit(_dimension)),
    DrawingVerb('note', 'Note', 'annotate', 'primary', _edit(_note)),
    DrawingVerb('gdt', 'GD&T', 'annotate', 'primary', _edit(_gdt),
                caller_fields=_GDT_FIELDS),
    DrawingVerb('datum_symbol', 'Datum', 'annotate', 'primary', _edit(_datum)),
    DrawingVerb('surface_finish', 'Surface finish', 'annotate', 'primary',
                _edit(_surface), caller_fields=_SURFACE_FIELDS),
    DrawingVerb('balloon', 'Balloon', 'annotate', 'primary', _edit(_balloon),
                caller_fields=_BALLOON_FIELDS),
    DrawingVerb('hole_callout', 'Hole callout', 'annotate', 'primary',
                _edit(_hole_callout), caller_fields=_HOLE_FIELDS),
    DrawingVerb('weld', 'Weld', 'annotate', 'overflow', _edit(_weld),
                caller_fields=_WELD_FIELDS),
    DrawingVerb('detail_callout', 'Detail callout', 'annotate', 'overflow',
                _edit(_detail_callout)),
    DrawingVerb('parts_list', 'Parts list', 'tables', 'primary', _edit(_parts_list)),
    DrawingVerb('revision_block', 'Revision table', 'tables', 'primary',
                _edit(_revision_block)),
    DrawingVerb('add_sheet', 'Add sheet', 'sheet', 'primary', _edit(_add_sheet)),
    DrawingVerb('sheet', 'Sheet size & scale', 'sheet', 'primary', _edit(_sheet),
                caller_fields=_SHEET_FIELDS),
    DrawingVerb('title_block', 'Title block', 'sheet', 'primary', _edit(_title_block),
                caller_fields=_TITLE_FIELDS),
    DrawingVerb('revise', 'Revise', 'sheet', 'primary', _edit(_revise),
                caller_fields=_REVISE_FIELDS),
    DrawingVerb('units', 'Units…', 'sheet', 'overflow', _emit_units,
                caller_fields=_UNITS_FIELDS,
                tooltip='Set millimetres or inches, a second unit in brackets, '
                        'or follow the sheet format. Applies to dimensions that '
                        'do not set their own units.'),
    DrawingVerb('release', 'Release', 'sheet', 'primary', _refuse_edit,
                kind='action', run=_run_release),
    DrawingVerb('check', 'Check', 'check_export', 'primary', _refuse_edit,
                kind='action', run=_run_check),
    DrawingVerb('export_dxf', 'Export DXF', 'check_export', 'primary', _refuse_edit,
                kind='action', run=_run_dxf),
    DrawingVerb('export_dxf_r2013', 'Export DXF (R2013)…', 'check_export', 'primary',
                _refuse_edit, kind='action', run=_run_dxf_r2013),
    DrawingVerb('export_dwg', 'Export Kenforma DWG (KF1)', 'check_export',
                'primary', _refuse_edit, kind='action', run=_run_dwg,
                tooltip="AutoCAD will not open this file."),
    DrawingVerb('export_dwg_converter', 'Export DWG…',
                'check_export', 'overflow', _refuse_edit,
                kind='action', run=_run_dwg_converter,
                tooltip='Via LibreDWG (dxf2dwg).'),
    DrawingVerb('stale_part_refs', 'Stale part references', 'check_export', 'overflow',
                _refuse_edit, kind='action', run=_run_stale),
)

# ── Source editing ────────────────────────────────────────────────────────────

def _drawing_name(tree) -> Optional[str]:
    """The variable holding the ``Drawing``, preferring what the file uses."""
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if not (isinstance(target, ast.Name) and isinstance(value, ast.Call)):
            continue
        func = value.func
        ctor = (func.id if isinstance(func, ast.Name)
                else func.attr if isinstance(func, ast.Attribute) else '')
        if ctor == 'Drawing':
            return target.id
    for attr in ('export', 'annotate', 'view', 'load_part', 'release'):
        calls = _attr_calls(tree, attr)
        if not calls:
            continue
        name = _call_receiver(calls[0])
        if name:
            return name
    return None


def _retarget(body: str, drawing: str) -> str:
    """Rename the drawing variable on the AST, not with a text pattern.

    ``d.view`` becomes ``sheet.view`` when the file called its drawing
    ``sheet``. A name inside a string is left alone.
    """
    if not drawing or drawing == 'd':
        return body
    tree = _RenameDrawing('d', drawing).visit(ast.parse(body))
    ast.fix_missing_locations(tree)
    return ast.unparse(tree) + '\n'


class _RenameDrawing(ast.NodeTransformer):
    def __init__(self, old: str, new: str):
        self.old = old
        self.new = new

    def visit_Name(self, node: ast.Name):
        if node.id == self.old:
            return ast.copy_location(ast.Name(id=self.new, ctx=node.ctx), node)
        return node


def _stmt_call(node) -> Optional[ast.Call]:
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _call_receiver(node) -> Optional[str]:
    call = _stmt_call(node)
    if call is None:
        return None
    func = call.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id
    return None


def _attr_calls(tree, attr: str) -> list:
    found = []
    for node in tree.body:
        call = _stmt_call(node)
        if call is None:
            continue
        func = call.func
        if isinstance(func, ast.Attribute) and func.attr == attr:
            found.append(node)
    return found


def _stmt_end(node) -> int:
    return node.end_lineno or node.lineno


def _insert_after(tree) -> int:
    """1-based line to insert after. 0 means the start of the file.

    Sit after the latest view, annotation, layout or revision, and
    always before the first ``export`` or ``release``. A second revise
    then follows the letter already recorded.
    """
    blockers = []
    for attr in ('export', 'release'):
        calls = _attr_calls(tree, attr)
        if calls:
            blockers.append(calls[0].lineno)
    block_at = min(blockers) if blockers else None
    anchors = []
    for attr in ('annotate', 'view', 'standard_layout', 'revise',
                 'auxiliary_view', 'add_break', 'crop'):
        calls = _attr_calls(tree, attr)
        if calls:
            anchors.append(_stmt_end(calls[-1]))
    if anchors:
        after = max(anchors)
    elif block_at is not None:
        after = block_at - 1
    else:
        last = tree.body[-1] if tree.body else None
        after = _stmt_end(last) if last is not None else 0
    if block_at is not None and after >= block_at:
        after = block_at - 1
    return max(after, 0)


# Only \r\n, \r and \n end a line for the tokenizer. ``str.splitlines``
# also splits on form feed, U+2028 and other separators, which would
# shift every ast line number after them.
_AST_LINE = re.compile(r'[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+\Z')
_LINE_END = re.compile(r'\r\n|\r|\n')


def _ast_lines(source: str) -> list[str]:
    """``source`` split into the lines ``ast`` numbers, ends kept."""
    return _AST_LINE.findall(source)


def _line_end(source: str) -> str:
    """The file's first line end (``\\r\\n``, ``\\r`` or ``\\n``); LF if none."""
    match = _LINE_END.search(source)
    return match.group(0) if match else '\n'


def _with_line_end(text: str, eol: str) -> str:
    """``text`` with every line end written as ``eol``.

    Inserted lines take the file's own ending, so a CRLF drawing
    stays CRLF instead of gaining bare LF lines.
    """
    return _LINE_END.sub(eol, text)


def _insert_after_line(source: str, after: int, block: str) -> tuple[str, int]:
    """Insert ``block`` after 1-based ``after``. Return text and call line."""
    eol = _line_end(source)
    if source and not source.endswith(('\n', '\r')):
        source += eol
    lines = _ast_lines(source)
    after = max(0, min(after, len(lines)))
    payload = _with_line_end(block.strip('\n') + '\n', eol)
    text = ''.join(lines[:after]) + payload + ''.join(lines[after:])
    return text, after + 1


# ── Spans ─────────────────────────────────────────────────────────────────────

def _view_nodes(tree) -> list:
    nodes = []
    for node in tree.body:
        call = _stmt_call(node)
        if call is None:
            continue
        func = call.func
        if not isinstance(func, ast.Attribute):
            continue
        if func.attr in ('view', 'auxiliary_view'):
            nodes.append(node)
        elif func.attr == 'standard_layout':
            count = 1
            if (call.args and isinstance(call.args[0], ast.Constant)
                    and isinstance(call.args[0].value, str)):
                from kenforma.drawing.document import layout_view_counts
                count = layout_view_counts().get(call.args[0].value, 1)
            nodes.extend([node] * count)
    return nodes


def _annotate_nodes(tree) -> list:
    # ``auxiliary_view`` also annotates its AuxiliaryCallout, so it takes
    # one ``d.annotations`` slot, in source order.
    nodes = []
    for node in tree.body:
        call = _stmt_call(node)
        if call is None or not isinstance(call.func, ast.Attribute):
            continue
        if call.func.attr in ('annotate', 'auxiliary_view'):
            nodes.append(node)
    return nodes


def _sheet_items(drawing, kind: str) -> list:
    attr = 'views' if kind == 'view' else 'annotations'
    sheets = getattr(drawing, 'sheets', None) or (drawing,)
    items = []
    for sheet in sheets:
        items.extend(list(getattr(sheet, attr, []) or []))
    return items


def _locate(drawing, item) -> tuple[str, int]:
    views = _sheet_items(drawing, 'view')
    annotations = _sheet_items(drawing, 'annotation')
    for index, view in enumerate(views):
        if view is item:
            return 'view', index
    for index, annotation in enumerate(annotations):
        if annotation is item:
            return 'annotation', index
    index = getattr(item, 'index', None)
    if isinstance(index, int):
        # view_at boxes carry a sheet rectangle. dimension_at boxes
        # carry the text position. Both index sheet 1, and sheet 1 is
        # the prefix of the concatenated lists when its items were
        # registered first — which is every .kendraw that adds
        # continuations after sheet 1.
        if all(hasattr(item, name) for name in ('x_min', 'y_min', 'x_max', 'y_max')):
            return 'view', index
        if hasattr(item, 'text_pos'):
            return 'annotation', index
    raise TypeError(
        'source_span needs a view, a dimension, or a hit-test box '
        'from view_at or dimension_at.'
    )


def _face_of(node):
    if node is None:
        return None
    geom = getattr(node, 'geom_ref', None)
    if geom is not None:
        return geom
    identifier = getattr(node, 'identifier', None)
    if identifier and not hasattr(node, 'views'):
        return node
    return None
