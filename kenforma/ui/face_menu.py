"""One-level grouping for a part-face right-click.

Keeps every existing action. Top level is Sketch on this face,
Features, View, Appearance, Notes, Properties. Not a public CAD API.
"""

from __future__ import annotations

from dataclasses import is_dataclass, replace

from kenforma.ui.context_menu import (
    KEY_AAR, KEY_AFL, KEY_AL, KEY_APM, KEY_ARO, KEY_ARS, KEY_AA, KEY_AO,
    KEY_AVG, KEY_BAS, KEY_BSL, KEY_BTW, KEY_BTWE, KEY_CB, KEY_CF, KEY_CFC,
    KEY_CFH, KEY_CHF, KEY_CHN, KEY_COLOR, KEY_COPY_ID, KEY_CR, KEY_CRL,
    KEY_CS, KEY_DATUM, KEY_DC, KEY_DIA, KEY_DIMENSION, KEY_DLF, KEY_DLN,
    KEY_DMMC, KEY_DP, KEY_DRAFT, KEY_DRV, KEY_DSZ, KEY_DTT, KEY_ENV,
    KEY_EQSP, KEY_FAV, KEY_FBA, KEY_FDV, KEY_FILLET, KEY_FIT, KEY_FRF,
    KEY_FS, KEY_FTL, KEY_FTP, KEY_FUB, KEY_FUD, KEY_FUDO, KEY_HCS,
    KEY_HOME, KEY_IND, KEY_INSERT_ID, KEY_LE, KEY_LIM, KEY_LNF, KEY_LSP,
    KEY_MATE_MODE, KEY_MDT, KEY_MMC, KEY_MOVE_TRIAD, KEY_MSZ,
    KEY_NAME_FACE, KEY_NAMED_FACES, KEY_NTS, KEY_NX, KEY_OAH, KEY_ODN,
    KEY_SL,
    KEY_DELETE_FACE, KEY_OFFSET_FACE, KEY_THICKEN,
    KEY_OFS, KEY_ORI, KEY_ORS, KEY_PLACE_HOLE, KEY_PM, KEY_PRESENT,
    KEY_PRJ, KEY_PROPERTIES, KEY_RAD, KEY_REF, KEY_RENAME_FACE,
    KEY_RML, KEY_SECTION_FACE, KEY_SF, KEY_SHELL, KEY_SKETCH_ON_FACE,
    KEY_SLO, KEY_SOS, KEY_SPH, KEY_SQ, KEY_ST, KEY_STH, KEY_THR,
    KEY_TLD, KEY_TOLERANCE, KEY_TP, KEY_TPL, KEY_TRL, KEY_TYP, KEY_UB,
    KEY_UDP, KEY_UDO, KEY_CHAMFER,
    MenuGroup,
)

GROUP_FEATURES = 'Features'
GROUP_VIEW = 'View'
GROUP_APPEARANCE = 'Appearance'
GROUP_NOTES = 'Notes'

#: First-level rows on a part face, including submenu titles.
#: Pin with ``==``. Hide/Suppress lives on the history list, not here.
PART_FACE_TOP_LEVEL = (
    'Sketch on this face',
    GROUP_FEATURES,
    GROUP_VIEW,
    GROUP_APPEARANCE,
    GROUP_NOTES,
    'Properties…',
)

_FEATURES_HEAD = (
    KEY_PLACE_HOLE, KEY_FILLET, KEY_CHAMFER, KEY_DRAFT, KEY_SHELL,
    KEY_THICKEN, KEY_OFFSET_FACE, KEY_DELETE_FACE,
    KEY_MOVE_TRIAD,
)
_FEATURES_TAIL = (KEY_MATE_MODE,)
_VIEW_KEYS = (KEY_SECTION_FACE, KEY_FIT, KEY_HOME, KEY_NAMED_FACES)
_APPEARANCE_HEAD = (KEY_COPY_ID, KEY_INSERT_ID)
_APPEARANCE_TAIL = (KEY_COLOR, KEY_RENAME_FACE, KEY_NAME_FACE)
_SIZE_CREATORS = (KEY_DIMENSION, KEY_PRESENT)
_SIZE_MARKS = (
    KEY_NTS, KEY_SL, KEY_ST, KEY_STH, KEY_REF, KEY_BAS, KEY_PM, KEY_APM,
    KEY_LIM, KEY_MSZ, KEY_ARO, KEY_BTW, KEY_BTWE, KEY_CF, KEY_CFH,
    KEY_EQSP, KEY_TYP, KEY_NX,
)
_HOLE_SHAPE_MARKS = (
    KEY_THR, KEY_DP, KEY_CB, KEY_CS, KEY_SF, KEY_HCS, KEY_TP, KEY_SLO,
    KEY_CHF, KEY_AL, KEY_SPH, KEY_CR, KEY_SQ, KEY_DIA, KEY_DSZ, KEY_DLF,
    KEY_RAD, KEY_TLD, KEY_AAR,
)
_DIMENSION_STYLE_MARKS = (
    KEY_ORI, KEY_CHN, KEY_BSL, KEY_ODN, KEY_LNF, KEY_OFS, KEY_DLN,
    KEY_ARS, KEY_RML, KEY_CRL, KEY_LSP, KEY_OAH, KEY_AFL, KEY_SOS, KEY_ORS,
)
_TOLERANCE_CREATORS = (KEY_DATUM, KEY_TOLERANCE)
_TOLERANCE_MARKS = (
    KEY_AA, KEY_AO, KEY_LE, KEY_DC, KEY_DTT, KEY_MDT, KEY_CFC, KEY_ENV,
    KEY_FS, KEY_PRJ, KEY_IND, KEY_TPL, KEY_UDP, KEY_UDO, KEY_TRL, KEY_FTL,
    KEY_FUD, KEY_FUDO, KEY_FTP, KEY_FDV, KEY_FUB, KEY_FAV, KEY_FRF,
    KEY_FBA, KEY_DRV, KEY_UB, KEY_AVG, KEY_MMC, KEY_DMMC,
)


def with_separator_before(item):
    """A copy of ``item`` that draws a separator above it."""
    if getattr(item, 'separator_before', False):
        return item
    if is_dataclass(item) and not isinstance(item, type):
        return replace(item, separator_before=True)
    return type(item)(
        key=item.key, label=item.label, enabled=item.enabled,
        checked=item.checked, glyph=item.glyph, tooltip=item.tooltip,
        shortcut=item.shortcut, short=item.short, separator_before=True,
    )


def _label_sort_key(item) -> str:
    return str(getattr(item, 'label', '') or '').rstrip('…').casefold()


def nest_part_face(leaves: list) -> list:
    """First-level rows and one-level groups for a part face.

    Sketch stays on the top level even when disabled (a cylinder).
    Fillet / Chamfer stay in Features. Leftover keys join Features so
    the top-level count stays pinned. Assembly targets do not call this.
    """
    by_key = {item.key: item for item in leaves}

    def take(keys):
        found = []
        for key in keys:
            item = by_key.pop(key, None)
            if item is not None:
                found.append(item)
        return found

    def extend_block(rows, head, tail=(), *, sort_tail=False):
        after = take(tail)
        if sort_tail:
            after.sort(key=_label_sort_key)
        before = take(head)
        if before and after:
            after[0] = with_separator_before(after[0])
        block = before + after
        if not block:
            return
        if rows:
            block[0] = with_separator_before(block[0])
        rows.extend(block)

    sketch = by_key.pop(KEY_SKETCH_ON_FACE, None)
    props = by_key.pop(KEY_PROPERTIES, None)

    features = take(_FEATURES_HEAD)
    features_tail = take(_FEATURES_TAIL)
    if features and features_tail:
        features_tail[0] = with_separator_before(features_tail[0])
    features.extend(features_tail)

    view = take(_VIEW_KEYS)

    appearance = take(_APPEARANCE_HEAD)
    appearance_tail = take(_APPEARANCE_TAIL)
    if appearance and appearance_tail:
        appearance_tail[0] = with_separator_before(appearance_tail[0])
    appearance.extend(appearance_tail)

    notes = []
    extend_block(notes, _SIZE_CREATORS, _SIZE_MARKS, sort_tail=True)
    extend_block(notes, (), _HOLE_SHAPE_MARKS, sort_tail=True)
    extend_block(notes, (), _DIMENSION_STYLE_MARKS, sort_tail=True)
    extend_block(
        notes, _TOLERANCE_CREATORS, _TOLERANCE_MARKS, sort_tail=True)

    leftovers = list(by_key.values())
    if leftovers:
        if features:
            leftovers[0] = with_separator_before(leftovers[0])
        features.extend(leftovers)

    built = []
    if features:
        built.append(MenuGroup(
            title=GROUP_FEATURES, entries=tuple(features), enabled=True))
    if view:
        built.append(MenuGroup(
            title=GROUP_VIEW, entries=tuple(view), enabled=True))
    if appearance:
        built.append(MenuGroup(
            title=GROUP_APPEARANCE, entries=tuple(appearance), enabled=True))
    if notes:
        built.append(MenuGroup(
            title=GROUP_NOTES, entries=tuple(notes), enabled=True))

    first = []
    if sketch is not None:
        first.append(sketch)
    first.extend(built)
    if props is not None:
        first.append(props)
    return first


def top_level_labels(entries) -> list:
    """Visible first-level labels, including submenu titles."""
    labels = []
    for item in entries:
        nested = getattr(item, 'entries', None)
        if getattr(item, 'title', None) is not None and nested is not None:
            labels.append(item.title)
        else:
            labels.append(getattr(item, 'label', ''))
    return labels
