"""
kenforma.ui.properties
======================
What the context menu's *Properties* row has to say.

No Qt import. The rows are built here as data and a dialog renders them,
which is the lesson of #361 written down as a shape: the Ctrl+? sheet
went four merges stale telling users the app made automatic commits,
and nothing caught it because the only test on that dialog asserted it
*built*. A dialog whose content is a pure function has its content
asserted; a dialog that formats its own strings has whatever the last
person believed.

Why this row exists at all
--------------------------
It is the fourth of the design note's table entries, and the only one of
the four that needs nothing from another seat — *Zoom to*, *Hide* and
*Front/Top/Right* all want renderer or camera API that does not exist
yet. This one is answerable from what a run already knows.

And it answers a question the rest of the UI keeps deferring. A face
that refuses a mate, or a section that comes back "not a flat face this
can cut along", is refusing for a reason the kernel already computed and
stored — ``FaceRow.kind``, ``.status`` and ``.kind_reason``. Until now
the only place that reasoning surfaced was a tooltip in a panel the user
might not have open. *Properties* is where you go to ask why.

Rows, not prose
---------------
Each entry is a ``(label, value)`` pair. A caller can lay them out as a
table, a form or lines of text without this module deciding; and a test
can assert that a fact is present without matching a sentence.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

#: One line of the properties view.
Row = Tuple[str, str]

#: What ``FaceRow.status`` means, in the words a user would use. The
#: kernel's own vocabulary — active, removed, interior — is accurate and
#: says nothing about consequences, which is what someone opening this
#: dialog after a refusal actually needs.
_STATUS_MEANING = {
    'active': 'on the finished shape',
    'removed': 'consumed by a later feature — a mate to it would not build',
    'interior': 'inside the solid — not on the surface',
}


def face_properties(identifier: str, row=None, *,
                    instance_name: Optional[str] = None,
                    part_name: str = '') -> List[Row]:
    """What is known about one named face.

    ``row`` is a ``FaceRow`` or None. None is the ordinary case for a
    face the panel is not listing — an assembly whose panel is showing a
    different part — and it is not an error: the identifier and the
    instance are still worth showing, and the rest says so plainly
    rather than being left blank for the reader to interpret.
    """
    rows: List[Row] = [('Face', identifier or '—')]

    alias = str(getattr(row, 'alias', '') or '')
    if alias:
        rows.append(('Alias', alias))

    if instance_name:
        rows.append(('Instance', instance_name))
    if part_name:
        rows.append(('Part', part_name))

    if row is None:
        rows.append(('Details', 'Not listed in the Named faces panel — '
                                'open the part it belongs to for its '
                                'surface kind and status.'))
        return rows

    kind = str(getattr(row, 'kind', '') or '')
    reason = str(getattr(row, 'kind_reason', '') or '')
    if kind and kind != '—':
        rows.append(('Surface', kind))
    else:
        # The reason is the useful half, and it is the kernel's own
        # sentence — this never writes its own explanation for why a
        # prediction failed.
        rows.append(('Surface', reason or 'not predicted'))

    feature = str(getattr(row, 'feature', '') or '')
    if feature:
        rows.append(('Created by', feature))

    status = str(getattr(row, 'status', '') or '')
    if status:
        meaning = _STATUS_MEANING.get(status)
        rows.append(('Status', f'{status} — {meaning}' if meaning else status))
    return rows


def edge_properties(identifier: str, *,
                    instance_name: Optional[str] = None,
                    part_name: str = '') -> List[Row]:
    """What is known about one named edge.

    The identifier is ``<face>.edge_<N>`` — the string
    ``Part.named_edge`` already accepts. Face and index are split
    from that spelling rather than by walking topology: this module
    does not call ``NamedFace.edges`` or grow a selector.
    """
    rows: List[Row] = [('Edge', identifier or '—')]
    face_id, sep, tail = (identifier or '').rpartition('.edge_')
    if sep and face_id:
        rows.append(('Face', face_id))
        if tail.isdigit():
            rows.append(('Index', tail))
    if instance_name:
        rows.append(('Instance', instance_name))
    if part_name:
        rows.append(('Part', part_name))
    return rows


def instance_properties(instance, *, name: str = '') -> List[Row]:
    """What is known about one placed part.

    Reads through ``assembly_actions`` for transparency and the source
    path, so this and the assembly tree's own menu cannot disagree about
    what "transparent" means or where a part came from.
    """
    from kenforma.ui.assembly_actions import (
        alpha_of, instance_source_path, is_hidden, is_transparent)

    label = name or str(getattr(instance, 'name', '') or '—')
    rows: List[Row] = [('Instance', label)]

    part = getattr(instance, 'part', None)
    part_name = str(getattr(part, 'name', '') or '')
    if part_name:
        rows.append(('Part', part_name))

    path = instance_source_path(instance)
    if path is not None:
        rows.append(('File', str(path)))

    rows.append(('Visibility', 'hidden' if is_hidden(instance) else 'shown'))

    try:
        alpha = float(alpha_of(instance))
    except (TypeError, ValueError):                # pragma: no cover
        alpha = 1.0
    rows.append(('Appearance',
                 f'transparent ({alpha:.2f})' if is_transparent(instance)
                 else 'opaque'))
    return rows


def sketch_entity_properties(entity, selected=()) -> List[Row]:
    """What is known about one sitting-sketch overlay entity.

    Name, type, and the For construction flag. The dialog turns that
    last row into a checkbox; this only supplies the rows.
    """
    from kenforma.ui.sketch_entity_feedback import (
        construction_check_state, construction_toggle_targets,
        entity_display_name,
    )

    picked = selected or ((entity,) if entity else ())
    items = construction_toggle_targets(picked)
    if entity is None and not items:
        return []
    if len(items) > 1:
        name = f'{len(items)} entities'
        typ = 'Mixed'
    else:
        shown = entity or (items[0] if items else None)
        if shown is None:
            return []
        name = entity_display_name(shown) or '—'
        kind = str(getattr(shown, 'kind', '') or '')
        if kind == 'arc':
            typ = 'Arc'
        elif kind == 'circle' or getattr(shown, 'center_uv', None) is not None:
            typ = 'Circle'
        elif getattr(shown, 'start_name', None) is not None or getattr(
                shown, 'start_uv', None) is not None:
            typ = 'Line'
        elif getattr(shown, 'uv', None) is not None:
            typ = 'Point'
        else:
            typ = 'Entity'
    state = construction_check_state(picked or items or (entity,))
    if state is True:
        flag = 'yes'
    elif state is None:
        flag = 'mixed'
    else:
        flag = 'no'
    return [
        ('Entity', name),
        ('Type', typ),
        ('For construction', flag),
    ]


def as_text(rows) -> str:
    """The rows as aligned lines, for a status bar or a plain dialog.

    Aligned on the longest label so the values line up, because the
    point of a properties view is comparing two of them.
    """
    rows = [(str(a), str(b)) for a, b in rows]
    if not rows:
        return ''
    width = max(len(label) for label, _ in rows)
    return '\n'.join(f'{label.ljust(width)}   {value}' for label, value in rows)
