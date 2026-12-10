"""
kenforma.ui.product_library
===========================
Insert ``part.insert_library_feature(path, at=face, name=...)`` from
the Named Faces dock.

No Qt. The dock is an editor for the file: Preview and Apply run the
existing loader on an isolated candidate, then one
``_replace_feature_source`` writes the shipped kernel call. Relative
paths resolve against the saved document directory, not ``__file__``.
There is no new loader kwarg and no import/unit rewriting.

Where the text goes
-------------------
One unambiguous top-level ``Part(...)`` binding. Placement uses the
shared rewriter (statement spans, not physical lines). The call lands
after the statement that names the target feature and before a
following ``export`` / ``show``. Bytes outside that insert stay put.

What it refuses
---------------
- Source that does not parse, or no / several / nested / dynamic Part
  bindings.
- A target feature whose ``name=`` is not a unique top-level string.
- Export/show sitting between the target and later ``part.*`` calls.
- A missing, invalid, or unmappable library fragment (candidate only).
"""

from __future__ import annotations

import ast
import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from kenforma.part._library import (
    LIBRARY_INVALID,
    LIBRARY_MISSING,
    LIBRARY_NOT_PLANAR,
    _load_library_part,
    _remap_library_nodes,
)
from kenforma.ui._source_rewrite import (
    EMITTED_SOURCE_INVALID,
    EMITTED_SOURCE_INVALID_FIX,
    UNCHANGED,
    extra_unit_binding,
    insert_after_node,
    insert_before_node,
    is_noop,
    line_snippet,
    node_span,
    parse_source,
    refuse_exception,
    require_parses,
    rewrite_result,
    safe_rewrite,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit

INSERT_LIBRARY_LABEL = 'Insert Library Feature…'
INSERT_LIBRARY_TITLE = 'Insert Library Feature'
INSERT_LIBRARY_SHORTCUT = 'Ctrl+Shift+K'
INSERT_LIBRARY_TIP = (
    'Insert a local .kenforma fragment onto this planar face '
    f'({INSERT_LIBRARY_SHORTCUT} while the Named Faces dock has focus).'
)
INSERT_SUMMARY = 'Insert library feature'

COPY_FACE_LABEL = 'Copy face id'
INSERT_CURSOR_LABEL = 'Insert at cursor'
RENAME_ALIAS_LABEL = 'Rename alias…'
CLEAR_ALIAS_LABEL = 'Clear alias'

EXECUTABLE_SOURCE_NOTE = (
    'A selected library file is executable Kenforma source. '
    'Preview and Apply run it; it is not opened on every keystroke, '
    'and this dialog never silently writes or exports a library file.'
)
PORTABILITY_NOTE = (
    'The call writes an absolute, normalized path as a Python string '
    'literal. Moving the document or the library later will not rewrite '
    'this path. A relative path typed here is resolved against the saved '
    'document\'s directory, not against __file__.'
)
SCHEMATIC_CAPTION = (
    'Local placement schematic — not certified OCC geometry'
)
REBUILD_UNDO_NOTE = (
    'Undo (Ctrl+Z) restores the file, not library side effects.'
)

NO_PART = 'No part is loaded — run the file first (F5).'
NO_FACE = 'Select an active planar face, then Insert Library Feature…'
NO_FACE_FIX = (
    'Click an ACTIVE planar face in the Named Faces dock, then try again.'
)
STALE_FACE = (
    'Face {face!r} is not active on the current part — it is {status}.'
)
STALE_FACE_FIX = (
    'Select an ACTIVE planar face. A removed or interior face cannot '
    'take a library feature.'
)
NONPLANAR_FACE = LIBRARY_NOT_PLANAR
NONPLANAR_FACE_FIX = (
    'Select an active planar face (for example Pad.top). '
    'A non-planar face cannot take a library feature.'
)
MISSING_HOST = (
    'This window cannot write a library feature into the file.'
)
MISSING_HOST_FIX = (
    'Insert Library Feature… needs the Named Faces dock on the part '
    'editor (source undo, dirty/title, and rebuild). It is not a '
    'command-palette action.'
)
MISSING_HOST_SHOWN = f'{MISSING_HOST} {MISSING_HOST_FIX}'
STALE_SOURCE = 'The file changed while Insert Library Feature… was open.'
STALE_SOURCE_FIX = (
    'The dock will not write over a buffer it did not read. '
    'Close the dialog and try again.'
)
STALE_DOCUMENT = 'The open document changed while the dialog was open.'
STALE_DOCUMENT_FIX = (
    'The dock will not write into a different file. '
    'Close the dialog and try again.'
)
STALE_PART = 'The evaluated part changed while the dialog was open.'
AMBIGUOUS_PART = (
    'This file has more than one top-level Part binding.'
)
AMBIGUOUS_PART_FIX = (
    'Keep a single `name = Part(...)` assignment. '
    'The dock will not guess which part to insert onto.'
)
DYNAMIC_PART = (
    'This file\'s Part binding is not a top-level `name = Part(...)` call.'
)
DYNAMIC_PART_FIX = (
    'Give the Part its own variable, then Insert Library Feature…'
)
NO_PART_BINDING = 'This file has no Part to insert a library feature onto.'
NO_PART_BINDING_FIX = (
    'Library features belong in the part file — the one with '
    'part = Part(...) — not in an assembly.'
)
DYNAMIC_TARGET = (
    'The feature that created {face!r} is not a unique top-level '
    'string name= on {part}.'
)
DYNAMIC_TARGET_FIX = (
    'Name that feature with a string literal, then Insert Library Feature…'
)
AMBIGUOUS_ORDER = (
    'Export/show sits between the target feature and later part calls.'
)
AMBIGUOUS_ORDER_FIX = (
    'The dock will not guess an insertion point. '
    'Move export/show after the solid features, then try again.'
)
RELATIVE_NEEDS_DOCUMENT = (
    'A relative library path needs a saved document directory to resolve against.'
)
WRITE_REFUSED = 'Could not write the library feature into the file.'
NO_PREVIEW = 'Preview the library fragment before Apply, or Apply will validate once.'
NO_PREVIEW_AFTER_CHANGE = (
    'Path or prefix changed — Preview again before Apply.'
)
NO_CHANGE = 'No change — the file already matches this insert.'
INVALID_FIX = 'Choose a .kenforma fragment that builds a Part with features.'
UNMAPPED_REF_FIX = (
    'Remove or retarget that library reference so it only names the '
    'placement face or features from the fragment, then Preview again.'
)
INVALID_PATH = 'Library path {path!r} is not a usable file path.'
INVALID_PATH_FIX = (
    'Remove NUL bytes and use a real filesystem path.'
)
UNKNOWN_HOME = (
    'Home path {path!r} did not expand to a real user on this machine.'
)
UNKNOWN_HOME_FIX = (
    'Use an absolute path, or a ~user that exists here. '
    'The dock will not guess a home directory.'
)
SHARED_LINE = (
    'The insertion anchor shares a line with other statements.'
)
SHARED_LINE_FIX = (
    'Split the statements onto their own lines, then Insert Library Feature…'
)
RECEIVER_REBIND = (
    '{part} is rebound before the insertion point '
    '(line {line}: {snippet}).'
)
RECEIVER_REBIND_FIX = (
    'Insert while {part} still names the Part. '
    'del, def, class, to_dict, library_feature_table, or a capture '
    'rebind above the insert is refused. A later rebind is fine.'
)
RECEIVER_DYNAMIC_REBIND = (
    '{part} is replaced indirectly before the insertion point '
    '(line {line}: {snippet}).'
)
RECEIVER_DYNAMIC_REBIND_FIX = (
    'That code writes {part} through globals(), vars(), or setattr. '
    'Assign your shape to a new name such as shape and insert that, '
    'leaving {part} alone.'
)
COLLISION_PREFIX_NOTE = (
    'Name / prefix is prepended only when a library feature name already '
    'exists on the host. Effective inserted names: {names}.'
)
UVN_LEGEND = (
    'U, V, N are the local face-plane axes, not world X/Y/Z.'
)
REBUILD_FAILED = 'Part did not rebuild. ' + REBUILD_UNDO_NOTE

EXPORT_SHOW_ATTRS = frozenset({'export', 'show'})
EXPORT_SHOW_FUNCS = frozenset({
    'export_step', 'export_iges', 'export_stl', 'export', 'show',
})
_DYNAMIC = object()


@dataclass(frozen=True)
class HostIdentity:
    """Source / document / Part / face captured when the dialog opens."""

    source: str
    file_path: object = None
    warm_id: object = None
    part_id: Optional[int] = None
    face: str = ''


@dataclass
class LibraryPreview:
    """Candidate insert: remapped nodes, never the live scratchpad Part."""

    path: str
    face: str
    prefix: str
    source_nodes: tuple = ()
    inserted_nodes: tuple = ()
    remaps: tuple = ()
    references: tuple = ()
    frame_tip: str = ''
    units_tip: str = ''
    warning: str = ''


@dataclass
class LibraryPlacement:
    """Fields the dialog collects for one insert."""

    face: str
    path: str
    name: str = ''
    identity: Optional[HostIdentity] = None


def host_supports_library_write(host) -> bool:
    """True when the Qt window exposes the shipped source-replace seam."""
    if host is None:
        return False
    editor = getattr(host, '_editor', None)
    return (
        callable(getattr(host, '_replace_feature_source', None))
        and editor is not None
        and callable(getattr(editor, 'text', None))
        and callable(getattr(host, '_update_title', None))
        and callable(getattr(host, '_run_now_after_edit', None))
    )


def host_source(host) -> Optional[str]:
    editor = getattr(host, '_editor', None)
    text = getattr(editor, 'text', None)
    if callable(text):
        value = text()
        return value if isinstance(value, str) else None
    return None


def host_document_path(host) -> Optional[Path]:
    path = getattr(host, '_file_path', None)
    if path is None or path == '':
        return None
    return Path(path)


def capture_identity(host, part, face: str) -> HostIdentity:
    return HostIdentity(
        source=host_source(host) or '',
        file_path=getattr(host, '_file_path', None) if host is not None else None,
        warm_id=getattr(host, '_warm_document_id', None) if host is not None else None,
        part_id=id(part) if part is not None else None,
        face=str(face or ''),
    )


def identity_refusal(host, part, face: str, snapped: HostIdentity):
    """Stale source, document, Part, or face — or None when still current."""
    current = capture_identity(host, part, face)
    if current.source != snapped.source:
        return Refusal(STALE_SOURCE, STALE_SOURCE_FIX)
    if current.file_path != snapped.file_path or current.warm_id != snapped.warm_id:
        return Refusal(STALE_DOCUMENT, STALE_DOCUMENT_FIX)
    if current.part_id != snapped.part_id:
        return Refusal(STALE_PART, 'Re-run the file, then Insert Library Feature…')
    if current.face != snapped.face:
        return Refusal(NO_FACE, '')
    return None


def _shown(msg: str, fix: str = '') -> str:
    msg = msg or ''
    fix = fix or ''
    if msg and fix:
        return f'{msg} {fix}'.strip()
    return msg or fix


def face_insert_reason(part, identifier: Optional[str], host=None) -> Optional[str]:
    """Why Insert Library Feature… is unavailable, or None when it can run."""
    if not host_supports_library_write(host):
        return MISSING_HOST_SHOWN
    if part is None:
        return NO_PART
    ident = (identifier or '').strip()
    if not ident:
        return _shown(NO_FACE, NO_FACE_FIX)
    listed = _listed_face(part, ident)
    if listed is None:
        return f'No such face: {ident}'
    status = str(
        getattr(getattr(listed, 'status', None), 'value',
                getattr(listed, 'status', '')) or '')
    if status and status != 'active':
        return _shown(
            STALE_FACE.format(face=ident, status=status), STALE_FACE_FIX)
    try:
        part.plane_from_face(ident)
    except Exception:
        return _shown(NONPLANAR_FACE.format(face=ident), NONPLANAR_FACE_FIX)
    return None


def resolve_library_path(user_path, *, document_path=None):
    """Absolute normalized path, or a Refusal.

    Relative inputs resolve against the saved document's directory.
    They are not resolved against ``__file__``.
    """
    try:
        text = str(user_path or '').strip()
        if not text:
            return Refusal(
                'Choose a local .kenforma library file.',
                'Pick a fragment, then Preview or Apply.')
        if '\0' in text:
            return Refusal(INVALID_PATH.format(path=text), INVALID_PATH_FIX)
        raw = Path(text)
        try:
            expanded = raw.expanduser()
        except Exception as exc:
            if text.startswith('~'):
                return Refusal(
                    UNKNOWN_HOME.format(path=text), UNKNOWN_HOME_FIX)
            return refuse_exception(exc)
        looks_like_user = (
            text.startswith('~') and not text.startswith('~/') and text != '~')
        if looks_like_user and str(expanded).startswith('~'):
            return Refusal(UNKNOWN_HOME.format(path=text), UNKNOWN_HOME_FIX)
        if expanded.is_absolute():
            return expanded.resolve()
        if document_path in (None, ''):
            return Refusal(RELATIVE_NEEDS_DOCUMENT, PORTABILITY_NOTE)
        base = Path(document_path)
        folder = base.parent if base.suffix else base
        return (folder / expanded).resolve()
    except Exception as exc:
        return refuse_exception(exc)


def format_insert_call(part_name: str, path: str, face: str, name: str = '') -> str:
    """``part.insert_library_feature(<abs path literal>, at=<face>, name=...).``"""
    args = [repr(path), f'at={face!r}']
    prefix = (name or '').strip()
    if prefix:
        args.append(f'name={prefix!r}')
    return f'{part_name}.insert_library_feature({", ".join(args)})'


def apply_placement(source: str, placement: LibraryPlacement
                    ) -> 'SourceEdit | Refusal':
    """Place one ``insert_library_feature`` call. Preserves unrelated bytes."""
    return safe_rewrite(_apply_placement, source, placement)


def _apply_placement(source: str, placement: LibraryPlacement
                     ) -> 'SourceEdit | Refusal':
    if placement is None or not (placement.face or '').strip():
        return Refusal(NO_FACE, NO_FACE_FIX)
    resolved = resolve_library_path(
        placement.path,
        document_path=(
            getattr(placement.identity, 'file_path', None)
            if placement.identity is not None else None
        ),
    )
    if isinstance(resolved, Refusal):
        return resolved
    tree = parse_source(source)
    if isinstance(tree, Refusal):
        return tree
    binding = _unique_part_binding(tree)
    if isinstance(binding, Refusal):
        return binding
    part_name, assign = binding
    target = _target_feature_node(tree, part_name, placement.face)
    if isinstance(target, Refusal):
        return target
    slot = _insertion_slot(source, tree, part_name, target)
    if isinstance(slot, Refusal):
        return slot
    kind, anchor = slot
    insert_at = _slot_offset(source, kind, anchor)
    if isinstance(insert_at, Refusal):
        return insert_at
    rebound = _receiver_rebind_before(
        source, tree, part_name, insert_at, skip=assign)
    if rebound is not None:
        return rebound
    call = format_insert_call(
        part_name, str(resolved), placement.face.strip(), placement.name)
    fragment = f'{call}\n' if kind == 'before' else f'\n{call}'
    if kind == 'before':
        text = insert_before_node(source, anchor, fragment)
    else:
        text = insert_after_node(source, anchor, fragment)
    if isinstance(text, Refusal):
        return text
    parsed = require_parses(text)
    if isinstance(parsed, Refusal):
        return parsed
    if not _has_library_insert(
            parsed, part_name, str(resolved), placement.face.strip(),
            (placement.name or '').strip()):
        return Refusal(EMITTED_SOURCE_INVALID, EMITTED_SOURCE_INVALID_FIX)
    call_line = text[:text.find(call)].count('\n') + 1 if call in text else 1
    result = rewrite_result(
        source, text, call_line=call_line, summary=INSERT_SUMMARY)
    return result.as_source_edit(SourceEdit)


def preview_insert(part, path, face, *, name='', source: str = ''
                   ) -> 'LibraryPreview | Refusal':
    """Loader + remap on an isolated candidate. Never mutates ``part``."""
    return safe_rewrite(_preview_insert, part, path, face, name, source)


def _preview_insert(part, path, face, name, source):
    ident = str(face or '').strip()
    if part is None:
        return Refusal(NO_PART, '')
    if not ident:
        return Refusal(NO_FACE, NO_FACE_FIX)
    try:
        resolved = path if isinstance(path, Path) else Path(str(path))
    except Exception as exc:
        return refuse_exception(exc)
    if not resolved.is_file():
        return Refusal(LIBRARY_MISSING.format(path=str(path)), INVALID_FIX)

    live_ids = [id(node) for node in getattr(part, '_features', ()) or ()]
    live_inserts = list(getattr(part, '_library_inserts', None) or [])
    candidate = _candidate_part(part, source)
    if isinstance(candidate, Refusal):
        return candidate
    try:
        plane = candidate.plane_from_face(ident)
    except Exception as exc:
        return Refusal(
            NONPLANAR_FACE.format(face=ident),
            _shown(str(exc), NONPLANAR_FACE_FIX),
        )

    try:
        lib_part = _load_library_part(resolved)
    except Exception as exc:
        return refuse_exception(exc)
    if lib_part is None:
        return Refusal(LIBRARY_INVALID.format(path=str(path)), INVALID_FIX)
    source_nodes = tuple(getattr(lib_part, '_features', None) or ())
    if not source_nodes:
        return Refusal(LIBRARY_INVALID.format(path=str(path)), INVALID_FIX)

    prefix = (name or '').strip() or resolved.stem
    try:
        copied = copy.deepcopy(list(source_nodes))
    except Exception as exc:
        return refuse_exception(exc)
    used = {getattr(node, 'name', '') for node in candidate._features}
    try:
        renamed = _remap_library_nodes(
            copied, plane, prefix, used, allowed_refs={ident},
        )
    except ValueError as exc:
        text = str(exc)
        if 'cannot be remapped' in text:
            return Refusal(text, UNMAPPED_REF_FIX)
        return Refusal(text, INVALID_FIX)
    except Exception as exc:
        return refuse_exception(exc)

    remaps = []
    for old, new in zip(source_nodes, renamed):
        old_name = getattr(old, 'name', '')
        new_name = getattr(new, 'name', '')
        if old_name != new_name:
            remaps.append((old_name, new_name, getattr(new, 'kind', '')))
    references = _reference_summary(renamed, originals=source_nodes)

    if [id(node) for node in getattr(part, '_features', ()) or ()] != live_ids:
        return Refusal(
            'Preview refused: the live part changed during load.',
            'The dock never inserts into the scratchpad Part.')
    if list(getattr(part, '_library_inserts', None) or []) != live_inserts:
        return Refusal(
            'Preview refused: the live part recorded an insert.',
            'The dock never inserts into the scratchpad Part.')

    return LibraryPreview(
        path=str(resolved),
        face=ident,
        prefix=prefix,
        source_nodes=tuple(
            (getattr(n, 'name', ''), getattr(n, 'kind', '')) for n in source_nodes),
        inserted_nodes=tuple(
            (getattr(n, 'name', ''), getattr(n, 'kind', '')) for n in renamed),
        remaps=tuple(remaps),
        references=tuple(references),
        frame_tip=_frame_tooltip(plane, ident),
        units_tip=_units_tooltip(part),
        warning=EXECUTABLE_SOURCE_NOTE,
    )


@dataclass
class HostApplyResult:
    """Outcome of one source-replace. ``wrote`` is the undo boundary."""

    wrote: bool
    error: Optional[str] = None


_LIBRARY_STATUS_FULL = '_library_status_full'
_LIBRARY_STATUS_FILTER = '_library_status_elide_filter'
_LIBRARY_STATUS_TIP = '_library_status_tooltip'
_LIBRARY_STATUS_HOOKED = '_library_status_msg_hooked'
_QWIDGETSIZE_MAX = 16777215


def _library_status_hosts(label):
    win = None
    window_fn = getattr(label, 'window', None)
    if callable(window_fn):
        try:
            win = window_fn()
        except RuntimeError:
            win = None
    bar = getattr(win, '_statusbar', None) if win is not None else None
    if bar is None and win is not None:
        status_fn = getattr(win, 'statusBar', None)
        if callable(status_fn):
            try:
                bar = status_fn()
            except RuntimeError:
                bar = None
    if bar is None:
        parent = getattr(label, 'parent', None)
        if callable(parent):
            try:
                bar = parent()
            except RuntimeError:
                bar = None
    return bar, win


def _label_is_width_constrained(label) -> bool:
    try:
        lo = int(label.minimumWidth())
        hi = int(label.maximumWidth())
    except (RuntimeError, TypeError, ValueError):
        return False
    return hi < _QWIDGETSIZE_MAX and lo == hi


def _status_reserved_width(bar, label) -> int:
    reserved = 0
    for name in ('_dof_label', '_time_label', '_badge_label'):
        child = getattr(bar, name, None)
        if child is None or child is label:
            continue
        try:
            reserved += max(
                int(child.width() or 0),
                int(child.sizeHint().width() or 0))
        except (RuntimeError, TypeError, ValueError, AttributeError):
            continue
    try:
        layout = bar.layout()
        if layout is not None:
            reserved += max(int(layout.spacing() or 0), 0) * 3
    except (RuntimeError, TypeError, ValueError):
        reserved += 8
    return reserved + 8


def _window_status_widget_budget(label, bar, win) -> int:
    if win is None:
        return 0
    try:
        contents = getattr(win, 'contentsRect', None)
        win_w = int(contents().width()) if callable(contents) else int(win.width())
    except (RuntimeError, TypeError, ValueError):
        return 0
    win_w = max(0, win_w)
    reserved = _status_reserved_width(bar, label) if bar is not None else 0
    return max(0, win_w - reserved)


def _sync_status_bar_layout(label) -> None:
    """Force the bar onto the live window width before measuring."""
    if _label_is_width_constrained(label):
        return
    bar, win = _library_status_hosts(label)
    budget = _window_status_widget_budget(label, bar, win)
    if budget > 0 and not _label_is_width_constrained(label):
        try:
            label.setMaximumWidth(max(1, budget))
        except (RuntimeError, TypeError, ValueError):
            pass
    if bar is None or win is None:
        return
    try:
        contents = getattr(win, 'contentsRect', None)
        target = int(contents().width()) if callable(contents) else int(win.width())
        if target > 0:
            bar.resize(target, max(1, int(bar.height() or 1)))
        layout = getattr(bar, 'layout', None)
        lay = layout() if callable(layout) else None
        if lay is not None:
            activate = getattr(lay, 'activate', None)
            if callable(activate):
                activate()
    except (RuntimeError, TypeError, ValueError):
        return


def _library_status_available_width(label) -> int:
    """Text width after a shrink: window budget, not a stale label."""
    contents = getattr(label, 'contentsRect', None)
    try:
        label_w = max(0, int(contents().width())) if callable(contents) else 0
    except RuntimeError:
        return 0
    if _label_is_width_constrained(label):
        return label_w
    bar, win = _library_status_hosts(label)
    budget = _window_status_widget_budget(label, bar, win)
    extra = 0
    try:
        extra = max(0, int(label.width()) - label_w)
    except (RuntimeError, TypeError, ValueError):
        extra = 0
    if budget > 0:
        return max(0, budget - extra)
    return label_w


def _is_managed_status_text(current: str, full: str) -> bool:
    if not current or not full:
        return False
    if current == full:
        return True
    if current.endswith('…') and full.startswith(current[:-1]):
        return True
    if current.endswith('...') and full.startswith(current[:-3]):
        return True
    return False


def _detach_library_status_elide(label, bar=None) -> None:
    """Stop resurrecting the Library failure sentence on later resizes."""
    try:
        setattr(label, _LIBRARY_STATUS_FULL, None)
        setattr(label, _LIBRARY_STATUS_TIP, None)
    except RuntimeError:
        return
    set_tip = getattr(label, 'setToolTip', None)
    if callable(set_tip):
        set_tip('')
    try:
        if not _label_is_width_constrained(label):
            label.setMaximumWidth(_QWIDGETSIZE_MAX)
    except RuntimeError:
        pass
    filt = getattr(label, _LIBRARY_STATUS_FILTER, None)
    detach = getattr(filt, 'detach', None) if filt is not None else None
    if callable(detach):
        detach()
    try:
        setattr(label, _LIBRARY_STATUS_FILTER, None)
    except RuntimeError:
        pass


def _apply_library_status_elide(label) -> None:
    """Elide or restore from QFontMetrics vs the label's live width."""
    try:
        full = getattr(label, _LIBRARY_STATUS_FULL, None)
    except RuntimeError:
        return
    if not full:
        return
    set_text = getattr(label, 'setText', None)
    font = getattr(label, 'font', None)
    if not callable(set_text) or not callable(font):
        return
    try:
        current = str(label.text() or '')
    except RuntimeError:
        return
    if current and not _is_managed_status_text(current, full):
        _detach_library_status_elide(label)
        return
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QFontMetrics
    except ImportError:
        return
    _sync_status_bar_layout(label)
    available = _library_status_available_width(label)
    is_vis = getattr(label, 'isVisible', None)
    laid_out = available > 0 and (not callable(is_vis) or is_vis())
    if not laid_out:
        if current != full:
            set_text(full)
        return
    try:
        metrics = QFontMetrics(font(), label)
    except TypeError:
        metrics = QFontMetrics(font())
    if metrics.horizontalAdvance(full) <= available:
        if current != full:
            set_text(full)
        return
    elided = metrics.elidedText(
        full, Qt.TextElideMode.ElideRight, available)
    if elided:
        set_text(elided)


def _hook_library_status_replacements(bar, label) -> None:
    """Detach when show_message / clearMessage / messageChanged replaces us."""
    if bar is None or getattr(bar, _LIBRARY_STATUS_HOOKED, False):
        return

    orig_message = getattr(bar, 'show_message', None)
    orig_error = getattr(bar, 'show_error', None)
    orig_qt_show = getattr(bar, 'showMessage', None)
    orig_clear = getattr(bar, 'clearMessage', None)

    def _replaced(text=''):
        _detach_library_status_elide(label, bar)
        if text:
            set_text = getattr(label, 'setText', None)
            if callable(set_text):
                set_text(text)

    def show_message(message, *, error=False):
        _detach_library_status_elide(label, bar)
        if callable(orig_message):
            return orig_message(message, error=error)
        return None

    def show_error(message):
        _detach_library_status_elide(label, bar)
        if callable(orig_error):
            return orig_error(message)
        return None

    def showMessage(message, timeout=0):
        _replaced(message or '')
        if callable(orig_qt_show):
            return orig_qt_show(message, timeout)
        return None

    def clearMessage():
        _replaced('')
        if callable(orig_clear):
            return orig_clear()
        return None

    if callable(orig_message):
        bar.show_message = show_message
    if callable(orig_error):
        bar.show_error = show_error
    if callable(orig_qt_show):
        bar.showMessage = showMessage
    if callable(orig_clear):
        bar.clearMessage = clearMessage

    changed = getattr(bar, 'messageChanged', None)
    connect = getattr(changed, 'connect', None) if changed is not None else None
    if callable(connect):
        def _on_status_message_changed(text):
            if not getattr(label, _LIBRARY_STATUS_FULL, None):
                return
            _replaced(text or '')

        connect(_on_status_message_changed)
    setattr(bar, _LIBRARY_STATUS_HOOKED, True)


def _install_library_status_elide(label, full_shown: str, tooltip: str, bar=None) -> None:
    """Fit now and on every settled resize. Tooltip stays the full sentence."""
    try:
        from PyQt6.QtCore import QEvent, QObject, QTimer
    except ImportError:
        return
    setattr(label, _LIBRARY_STATUS_FULL, full_shown)
    setattr(label, _LIBRARY_STATUS_TIP, tooltip)
    set_tip = getattr(label, 'setToolTip', None)
    if callable(set_tip):
        set_tip(tooltip)
    _hook_library_status_replacements(bar, label)
    existing = getattr(label, _LIBRARY_STATUS_FILTER, None)
    if existing is None:
        class _LibraryStatusElideFilter(QObject):
            def __init__(self, watched_label, extra):
                super().__init__(watched_label)
                self._label = watched_label
                self._watched = []
                for obj in (watched_label, *extra):
                    if obj is None or obj in self._watched:
                        continue
                    install = getattr(obj, 'installEventFilter', None)
                    if callable(install):
                        install(self)
                        self._watched.append(obj)

            def detach(self):
                for obj in list(self._watched):
                    try:
                        remove = getattr(obj, 'removeEventFilter', None)
                        if callable(remove):
                            remove(self)
                    except RuntimeError:
                        pass
                self._watched = []

            def _later(self):
                try:
                    _apply_library_status_elide(self._label)
                except RuntimeError:
                    return

            def eventFilter(self, obj, event):
                try:
                    et = event.type()
                except RuntimeError:
                    return False
                if et in (
                        QEvent.Type.Resize, QEvent.Type.Show,
                        QEvent.Type.LayoutRequest):
                    QTimer.singleShot(0, self._later)
                return False

        win = None
        window_fn = getattr(label, 'window', None)
        if callable(window_fn):
            win = window_fn()
        filt = _LibraryStatusElideFilter(label, (bar, win))
        setattr(label, _LIBRARY_STATUS_FILTER, filt)
    _apply_library_status_elide(label)
    QTimer.singleShot(0, lambda: _apply_library_status_elide(label))


def _announce_library_rebuild_failed(host, bar, message: str, runner: str) -> None:
    """Status bar + tooltip + Error panel. Library insert is kept."""
    err = getattr(bar, 'show_error', None) if bar is not None else None
    if callable(err):
        err(message)
    label = getattr(bar, '_msg_label', None) if bar is not None else None
    if label is not None:
        shown = str(label.text() or '')
        _install_library_status_elide(label, shown, message, bar=bar)
    panel = getattr(host, '_error_panel', None)
    show_panel = getattr(panel, 'show_error', None) if panel is not None else None
    if callable(show_panel):
        runner_line = (runner or '').strip()
        if runner_line and runner_line not in message:
            show_panel(f'{message}\n{runner_line}')
        else:
            show_panel(message)


def apply_insert_to_host(host, edit) -> HostApplyResult:
    """One source-replace plus dirty/title/status/rerun. Never Save.

    A rebuild error still has ``wrote=True`` so the caller can show Undo
    — the file already changed. Library-program side effects are not
    rolled back.
    """
    if not host_supports_library_write(host):
        return HostApplyResult(False, MISSING_HOST_SHOWN)
    if edit is None or not getattr(edit, 'text', None):
        return HostApplyResult(False, WRITE_REFUSED)
    base = getattr(edit, 'base', None)
    text = edit.text
    if (
        getattr(edit, 'summary', '') == UNCHANGED
        or (isinstance(base, str) and is_noop(base, text))
    ):
        return HostApplyResult(False, None)
    ok = host._replace_feature_source(
        text, label=getattr(edit, 'summary', '') or INSERT_SUMMARY)
    if not ok:
        shown = getattr(host, '_last_source_replace_error', None) or WRITE_REFUSED
        return HostApplyResult(False, shown)
    host._dirty = True
    host._update_title()
    bar = getattr(host, '_statusbar', None)
    show = getattr(bar, 'show_message', None) if bar is not None else None
    if callable(show):
        show(getattr(edit, 'summary', '') or INSERT_SUMMARY)
    from kenforma.ui.rebuild_after_edit import run_after_edit
    outcome = run_after_edit(host)
    if outcome.should_roll_back:
        message = REBUILD_FAILED
        _announce_library_rebuild_failed(
            host, bar, message, getattr(outcome, 'message', '') or '')
        return HostApplyResult(True, message)
    return HostApplyResult(True, None)


def _candidate_part(part, source: str):
    """A fresh Part from ``source``, else a feature-tree copy. Never ``part``."""
    text = source if isinstance(source, str) else ''
    if text.strip():
        from kenforma.runner import KenformaRunner
        try:
            result = KenformaRunner().run_source(text)
        except Exception as exc:
            return refuse_exception(exc)
        if not getattr(result, 'success', False) or result.part is None:
            errors = list(getattr(result, 'errors', None) or ())
            return Refusal(
                errors[0] if errors else 'The open file did not build.',
                'Fix the file, then Preview again.')
        if result.part is part:
            return Refusal(
                'Preview refused: the runner returned the live part.',
                'The dock never inserts into the scratchpad Part.')
        return result.part
    try:
        clone = copy.deepcopy(part)
    except Exception as exc:
        return refuse_exception(exc)
    if clone is part:
        return Refusal(
            'Preview refused: could not isolate a candidate part.',
            'The dock never inserts into the scratchpad Part.')
    return clone


def _listed_face(part, identifier: str):
    """The named face as the inspector lists it, including inactive ones."""
    listing = getattr(part, 'all_named_faces', None)
    if callable(listing):
        try:
            for face in listing() or ():
                if getattr(face, 'identifier', None) == identifier:
                    return face
        except Exception:
            pass
    getter = getattr(part, 'named_face', None)
    if not callable(getter):
        return None
    try:
        return getter(identifier)
    except Exception:
        return None


def _unique_part_binding(tree):
    found = []
    for node in getattr(tree, 'body', ()):
        if isinstance(node, ast.Assign):
            if _is_part_call(node.value):
                if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
                    return Refusal(DYNAMIC_PART, DYNAMIC_PART_FIX)
                found.append((node.targets[0].id, node))
            elif _contains_part_call(node.value):
                return Refusal(DYNAMIC_PART, DYNAMIC_PART_FIX)
        elif isinstance(node, ast.AnnAssign):
            if _is_part_call(node.value) or _contains_part_call(node.value):
                return Refusal(DYNAMIC_PART, DYNAMIC_PART_FIX)
        elif isinstance(node, (ast.If, ast.For, ast.While, ast.With, ast.Try)):
            if _contains_part_call(node):
                return Refusal(DYNAMIC_PART, DYNAMIC_PART_FIX)
        elif isinstance(node, ast.Expr) and _contains_part_call(node):
            return Refusal(DYNAMIC_PART, DYNAMIC_PART_FIX)
    if not found:
        return Refusal(NO_PART_BINDING, NO_PART_BINDING_FIX)
    if len(found) > 1:
        return Refusal(AMBIGUOUS_PART, AMBIGUOUS_PART_FIX)
    return found[0]


def _is_part_call(value) -> bool:
    if not isinstance(value, ast.Call):
        return False
    func = value.func
    if isinstance(func, ast.Name) and func.id == 'Part':
        return True
    return isinstance(func, ast.Attribute) and func.attr == 'Part'


def _contains_part_call(node) -> bool:
    return any(_is_part_call(child) for child in ast.walk(node))


def _target_feature_node(tree, part_name: str, face: str):
    feature = (face or '').split('.', 1)[0]
    if not feature:
        return Refusal(NO_FACE, NO_FACE_FIX)
    matches = []
    dynamic = []
    for node in getattr(tree, 'body', ()):
        call = _statement_call(node)
        if call is None:
            continue
        if not _call_on_part(call, part_name):
            continue
        name = _call_name_kw(call)
        if name is _DYNAMIC:
            dynamic.append(node)
            continue
        if name == feature:
            matches.append(node)
    if len(matches) > 1:
        return Refusal(
            DYNAMIC_TARGET.format(face=face, part=part_name),
            DYNAMIC_TARGET_FIX)
    if len(matches) == 1:
        return matches[0]
    return Refusal(
        DYNAMIC_TARGET.format(face=face, part=part_name),
        DYNAMIC_TARGET_FIX)


def _insertion_slot(source, tree, part_name: str, target):
    """('before', export_stmt) or ('after', last_part_stmt), or a Refusal."""
    target_span = node_span(source, target)
    if target_span is None:
        return Refusal(SHARED_LINE, SHARED_LINE_FIX)
    last = target
    first_export = None
    later_part = False
    for node in getattr(tree, 'body', ()):
        call = _statement_call(node)
        is_export = call is not None and _is_export_show_call(call)
        is_part = call is not None and _call_on_part(call, part_name)
        span = node_span(source, node)
        if is_export and node is not target:
            if span is None:
                return Refusal(SHARED_LINE, SHARED_LINE_FIX)
            if span[0] < target_span[0]:
                continue
            if first_export is None:
                first_export = node
            continue
        if span is None:
            continue
        if span[0] < target_span[0]:
            continue
        if call is None:
            if isinstance(node, ast.FunctionDef) and _decorator_on_part(
                    node, part_name):
                if first_export is None:
                    last = node
            continue
        if is_part:
            if _stmt_rebinds(node, part_name):
                continue
            if first_export is not None:
                later_part = True
            else:
                last = node
    if later_part:
        return Refusal(AMBIGUOUS_ORDER, AMBIGUOUS_ORDER_FIX)
    if first_export is not None:
        if node_span(source, first_export) is None:
            return Refusal(SHARED_LINE, SHARED_LINE_FIX)
        return ('before', first_export)
    if _line_has_other_statements(source, last):
        return Refusal(SHARED_LINE, SHARED_LINE_FIX)
    return ('after', last)


def _slot_offset(source, kind: str, anchor):
    span = node_span(source, anchor)
    if span is None:
        return Refusal(SHARED_LINE, SHARED_LINE_FIX)
    return span[0] if kind == 'before' else span[1]


def _line_has_other_statements(source: str, node) -> bool:
    """True when another statement shares this node's physical line."""
    span = node_span(source, node)
    if span is None:
        return True
    start, end = span
    line_start = source.rfind('\n', 0, start) + 1
    nl = source.find('\n', end)
    line_end = len(source) if nl < 0 else nl
    before = source[line_start:start].strip()
    if before and not before.startswith('#'):
        return True
    rest = source[end:line_end].lstrip()
    if not rest or rest.startswith('#'):
        return False
    return True


_FUNCTION_DEF = (ast.FunctionDef, ast.AsyncFunctionDef)
_TRY_KINDS = (ast.Try,) + (
    (ast.TryStar,) if hasattr(ast, 'TryStar') else ()
)


def _receiver_rebind_before(source, tree, part_name: str, insert_at: int,
                            *, skip):
    """Refuse when ``part_name`` is not the host Part at the splice point.

    Only module-global bindings count. Nested function/class/lambda
    locals, parameters, comprehension targets, nonlocal names, and a
    ``global`` that is only read do not. Every extra-unit binding
    kind for ``part_name`` at that scope refuses (star imports keep
    main's skip). Dynamic ``globals()`` / ``vars()`` /
    ``setattr(sys.modules[__name__], ...)`` writes at module scope
    refuse separately. The original ``Part(...)`` assignment is
    skipped; a later rebind past the insert is allowed.
    """
    skip_ids = set()
    if skip is not None:
        skip_ids.update(id(child) for child in ast.walk(skip))
    for node, extra, dynamic in _iter_module_receiver_hits(tree, part_name):
        if id(node) in skip_ids:
            continue
        lineno = getattr(node, 'lineno', None) or 0
        if extra is not None:
            lineno, kind, name, _original = extra
            if kind == 'star' or name != part_name:
                continue
        elif not dynamic:
            continue
        span = node_span(source, node)
        template = RECEIVER_DYNAMIC_REBIND if dynamic else RECEIVER_REBIND
        fix = RECEIVER_DYNAMIC_REBIND_FIX if dynamic else RECEIVER_REBIND_FIX
        if span is None:
            return Refusal(
                template.format(
                    part=part_name,
                    line=lineno or 0,
                    snippet=line_snippet(source, lineno or 0),
                ),
                fix.format(part=part_name),
            )
        if span[0] >= insert_at:
            continue
        return Refusal(
            template.format(
                part=part_name,
                line=lineno,
                snippet=line_snippet(source, lineno),
            ),
            fix.format(part=part_name),
        )
    return None


def _iter_module_receiver_hits(tree, part_name: str):
    """Yield ``(node, extra, dynamic)`` for module-global receiver binds."""
    watch = {part_name}
    dynamic_aliases = set()

    def visit_stmt(stmt, *, name_binds_module, stores_bind_module, true_module):
        if isinstance(stmt, _FUNCTION_DEF):
            if name_binds_module and stmt.name == part_name:
                yield stmt, (stmt.lineno, 'shadowed', stmt.name, stmt.name), False
            if stores_bind_module:
                for dec in stmt.decorator_list:
                    yield from walk_bindable(
                        dec, binds_module=True, true_module=true_module)
                for default in _function_default_exprs(stmt):
                    yield from walk_bindable(
                        default, binds_module=True, true_module=true_module)
            has_global = _block_declares_global(stmt.body, part_name)
            for item in stmt.body:
                yield from visit_stmt(
                    item,
                    name_binds_module=has_global,
                    stores_bind_module=has_global,
                    true_module=False,
                )
            return
        if isinstance(stmt, ast.ClassDef):
            if name_binds_module and stmt.name == part_name:
                yield stmt, (stmt.lineno, 'shadowed', stmt.name, stmt.name), False
            if stores_bind_module:
                for dec in stmt.decorator_list:
                    yield from walk_bindable(
                        dec, binds_module=True, true_module=true_module)
                for base in stmt.bases:
                    yield from walk_bindable(
                        base, binds_module=True, true_module=true_module)
                for kw in stmt.keywords:
                    yield from walk_bindable(
                        kw.value, binds_module=True, true_module=true_module)
            has_global = _block_declares_global(stmt.body, part_name)
            for item in stmt.body:
                yield from visit_stmt(
                    item,
                    name_binds_module=has_global,
                    stores_bind_module=has_global,
                    true_module=False,
                )
            return
        if isinstance(stmt, ast.If):
            if stores_bind_module:
                yield from walk_bindable(
                    stmt.test, binds_module=True, true_module=true_module)
            for item in list(stmt.body) + list(stmt.orelse or ()):
                yield from visit_stmt(
                    item,
                    name_binds_module=name_binds_module,
                    stores_bind_module=stores_bind_module,
                    true_module=true_module,
                )
            return
        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            if stores_bind_module:
                yield from walk_bindable(
                    stmt.target, binds_module=True, true_module=true_module)
                yield from walk_bindable(
                    stmt.iter, binds_module=True, true_module=true_module)
            for item in list(stmt.body) + list(stmt.orelse or ()):
                yield from visit_stmt(
                    item,
                    name_binds_module=name_binds_module,
                    stores_bind_module=stores_bind_module,
                    true_module=true_module,
                )
            return
        if isinstance(stmt, ast.While):
            if stores_bind_module:
                yield from walk_bindable(
                    stmt.test, binds_module=True, true_module=true_module)
            for item in list(stmt.body) + list(stmt.orelse or ()):
                yield from visit_stmt(
                    item,
                    name_binds_module=name_binds_module,
                    stores_bind_module=stores_bind_module,
                    true_module=true_module,
                )
            return
        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            if stores_bind_module:
                for item in stmt.items:
                    yield from walk_bindable(
                        item.context_expr, binds_module=True,
                        true_module=true_module)
                    if item.optional_vars is not None:
                        yield from walk_bindable(
                            item.optional_vars, binds_module=True,
                            true_module=true_module)
            for item in stmt.body:
                yield from visit_stmt(
                    item,
                    name_binds_module=name_binds_module,
                    stores_bind_module=stores_bind_module,
                    true_module=true_module,
                )
            return
        if isinstance(stmt, _TRY_KINDS):
            for item in stmt.body:
                yield from visit_stmt(
                    item,
                    name_binds_module=name_binds_module,
                    stores_bind_module=stores_bind_module,
                    true_module=true_module,
                )
            for handler in stmt.handlers:
                if stores_bind_module:
                    extra = extra_unit_binding(handler, (), watch)
                    if extra is not None:
                        yield handler, extra, False
                    if handler.type is not None:
                        yield from walk_bindable(
                            handler.type, binds_module=True,
                            true_module=true_module)
                for item in handler.body:
                    yield from visit_stmt(
                        item,
                        name_binds_module=name_binds_module,
                        stores_bind_module=stores_bind_module,
                        true_module=true_module,
                    )
            for item in list(stmt.orelse or ()) + list(stmt.finalbody or ()):
                yield from visit_stmt(
                    item,
                    name_binds_module=name_binds_module,
                    stores_bind_module=stores_bind_module,
                    true_module=true_module,
                )
            return
        if isinstance(stmt, ast.Match):
            if stores_bind_module:
                yield from walk_bindable(
                    stmt.subject, binds_module=True, true_module=true_module)
            for case in stmt.cases:
                if stores_bind_module:
                    yield from walk_bindable(
                        case.pattern, binds_module=True,
                        true_module=true_module)
                    if case.guard is not None:
                        yield from walk_bindable(
                            case.guard, binds_module=True,
                            true_module=true_module)
                for item in case.body:
                    yield from visit_stmt(
                        item,
                        name_binds_module=name_binds_module,
                        stores_bind_module=stores_bind_module,
                        true_module=true_module,
                    )
            return
        if stores_bind_module:
            yield from walk_bindable(
                stmt, binds_module=True, true_module=true_module)

    def walk_bindable(node, *, binds_module, true_module):
        if isinstance(node, _FUNCTION_DEF + (ast.ClassDef,)):
            return
        if isinstance(node, ast.Lambda):
            for default in _function_default_exprs(node):
                yield from walk_bindable(
                    default, binds_module=binds_module, true_module=true_module)
            yield from walk_bindable(
                node.body, binds_module=binds_module, true_module=true_module)
            return
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp)):
            yield from walk_bindable(
                node.elt, binds_module=binds_module, true_module=true_module)
            for gen in node.generators:
                yield from walk_bindable(
                    gen.iter, binds_module=binds_module, true_module=true_module)
                for if_ in gen.ifs:
                    yield from walk_bindable(
                        if_, binds_module=binds_module, true_module=true_module)
            return
        if isinstance(node, ast.DictComp):
            yield from walk_bindable(
                node.key, binds_module=binds_module, true_module=true_module)
            yield from walk_bindable(
                node.value, binds_module=binds_module, true_module=true_module)
            for gen in node.generators:
                yield from walk_bindable(
                    gen.iter, binds_module=binds_module, true_module=true_module)
                for if_ in gen.ifs:
                    yield from walk_bindable(
                        if_, binds_module=binds_module, true_module=true_module)
            return
        if binds_module:
            if true_module:
                _record_dynamic_aliases(node, dynamic_aliases)
            extra = extra_unit_binding(node, (), watch)
            if extra is not None:
                yield node, extra, False
            if _is_receiver_dynamic_rebind(
                    node, part_name, allow_vars=true_module,
                    aliases=dynamic_aliases):
                yield node, None, True
        for child in ast.iter_child_nodes(node):
            yield from walk_bindable(
                child, binds_module=binds_module, true_module=true_module)

    for stmt in getattr(tree, 'body', ()) or ():
        yield from visit_stmt(
            stmt,
            name_binds_module=True,
            stores_bind_module=True,
            true_module=True,
        )


def _function_default_exprs(func):
    args = getattr(func, 'args', None)
    if args is None:
        return
    for group in (args.defaults, args.kw_defaults):
        for item in group or ():
            if item is not None:
                yield item


def _block_declares_global(body, name: str) -> bool:
    """True when this block (not nested defs) declares ``global name``."""
    for stmt in body or ():
        if isinstance(stmt, ast.Global) and name in stmt.names:
            return True
        if isinstance(stmt, _FUNCTION_DEF + (ast.ClassDef,)):
            continue
        for nested in _compound_stmt_bodies(stmt):
            if _block_declares_global(nested, name):
                return True
    return False


def _compound_stmt_bodies(stmt):
    if isinstance(stmt, ast.If):
        yield stmt.body
        yield stmt.orelse
    elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
        yield stmt.body
        yield stmt.orelse
    elif isinstance(stmt, (ast.With, ast.AsyncWith)):
        yield stmt.body
    elif isinstance(stmt, _TRY_KINDS):
        yield stmt.body
        yield stmt.orelse
        yield stmt.finalbody
        for handler in stmt.handlers:
            yield handler.body
    elif isinstance(stmt, ast.Match):
        for case in stmt.cases:
            yield case.body


def _is_bare_name_call(node, name: str) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == name
        and not node.args
        and not node.keywords
    )


def _constant_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _is_sys_modules_dunder_name(node) -> bool:
    if not isinstance(node, ast.Subscript):
        return False
    value = node.value
    if not (isinstance(value, ast.Attribute) and value.attr == 'modules'):
        return False
    if not (isinstance(value.value, ast.Name) and value.value.id == 'sys'):
        return False
    sl = node.slice
    return isinstance(sl, ast.Name) and sl.id == '__name__'


def _record_dynamic_aliases(node, aliases: set) -> None:
    """Record module-level ``g = globals()`` / ``v = vars()`` names."""
    if isinstance(node, ast.Assign):
        value = node.value
        targets = node.targets
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        value = node.value
        targets = (node.target,)
    else:
        return
    if not (_is_bare_name_call(value, 'globals')
            or _is_bare_name_call(value, 'vars')):
        return
    for target in targets:
        if isinstance(target, ast.Name):
            aliases.add(target.id)


def _is_globals_or_alias(node, aliases, *, allow_vars: bool) -> bool:
    if _is_bare_name_call(node, 'globals'):
        return True
    if allow_vars and _is_bare_name_call(node, 'vars'):
        return True
    return isinstance(node, ast.Name) and node.id in aliases


def _is_receiver_dynamic_rebind(node, part_name: str, *, allow_vars: bool,
                                aliases=()) -> bool:
    """True for module-global ``globals()`` / ``vars()`` / ``setattr`` writes."""
    aliases = aliases or ()
    if isinstance(node, ast.Subscript) and isinstance(
            node.ctx, (ast.Store, ast.Del)):
        if _constant_str(node.slice) != part_name:
            return False
        return _is_globals_or_alias(
            node.value, aliases, allow_vars=allow_vars)
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    if (isinstance(func, ast.Attribute)
            and _is_globals_or_alias(
                func.value, aliases, allow_vars=allow_vars)):
        if func.attr == 'update':
            for kw in node.keywords:
                if kw.arg == part_name:
                    return True
            if node.args and isinstance(node.args[0], ast.Dict):
                for key in node.args[0].keys:
                    if _constant_str(key) == part_name:
                        return True
            return False
        if (func.attr == '__setitem__'
                and node.args
                and _constant_str(node.args[0]) == part_name):
            return True
        return False
    if (isinstance(func, ast.Name) and func.id == 'setattr'
            and len(node.args) >= 2
            and _constant_str(node.args[1]) == part_name
            and _is_sys_modules_dunder_name(node.args[0])):
        return True
    return False


def _iter_binding_stmts(tree):
    """Top-level plus if/for/while/with/try/match; not function bodies."""
    stack = list(getattr(tree, 'body', ()) or ())
    while stack:
        node = stack.pop(0)
        yield node
        if isinstance(node, ast.If):
            stack[0:0] = list(node.body) + list(node.orelse)
        elif isinstance(node, ast.For):
            stack[0:0] = list(node.body) + list(getattr(node, 'orelse', ()) or ())
        elif isinstance(node, ast.While):
            stack[0:0] = list(node.body) + list(node.orelse)
        elif isinstance(node, ast.With):
            stack[0:0] = list(node.body)
        elif isinstance(node, ast.Try):
            extra = list(node.body) + list(node.orelse) + list(node.finalbody)
            for handler in node.handlers:
                extra.extend(handler.body)
            stack[0:0] = extra
        elif isinstance(node, ast.Match):
            for case in node.cases:
                stack[0:0] = list(case.body)


def _stmt_rebinds(node, name: str) -> bool:
    if isinstance(node, ast.Assign):
        if _is_part_call(node.value):
            return False
        return any(_assigns_name(t, name) for t in node.targets)
    if isinstance(node, ast.AnnAssign):
        if _is_part_call(node.value):
            return False
        return _assigns_name(node.target, name)
    if isinstance(node, ast.AugAssign):
        return _assigns_name(node.target, name)
    if isinstance(node, ast.NamedExpr):
        return _assigns_name(node.target, name)
    if isinstance(node, ast.For):
        return _assigns_name(node.target, name)
    if isinstance(node, ast.With):
        return any(
            item.optional_vars is not None
            and _assigns_name(item.optional_vars, name)
            for item in node.items)
    if isinstance(node, ast.Match):
        return any(_match_binds_name(case.pattern, name) for case in node.cases)
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.NamedExpr):
        return _assigns_name(node.value.target, name)
    return False


def _assigns_name(target, name: str) -> bool:
    if isinstance(target, ast.Name) and target.id == name:
        return True
    if isinstance(target, (ast.Tuple, ast.List)):
        return any(_assigns_name(elt, name) for elt in target.elts)
    if isinstance(target, ast.Starred):
        return _assigns_name(target.value, name)
    return False


def _match_binds_name(pattern, name: str) -> bool:
    if isinstance(pattern, ast.MatchAs):
        if pattern.name == name:
            return True
        if pattern.pattern is not None:
            return _match_binds_name(pattern.pattern, name)
        return False
    if isinstance(pattern, ast.MatchStar):
        return pattern.name == name
    if isinstance(pattern, ast.MatchSequence):
        return any(_match_binds_name(p, name) for p in pattern.patterns)
    if isinstance(pattern, ast.MatchOr):
        return any(_match_binds_name(p, name) for p in pattern.patterns)
    if isinstance(pattern, ast.MatchMapping):
        if pattern.rest == name:
            return True
        return any(_match_binds_name(p, name) for p in pattern.patterns)
    if isinstance(pattern, ast.MatchClass):
        return any(_match_binds_name(p, name) for p in pattern.patterns) or any(
            _match_binds_name(p, name) for p in pattern.kwd_patterns)
    return False


def _has_library_insert(tree, part_name: str, path: str, face: str, name: str
                        ) -> bool:
    face = (face or '').strip()
    name = (name or '').strip()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute)
                and func.attr == 'insert_library_feature'):
            continue
        if not _call_on_part(node, part_name):
            continue
        if not node.args:
            continue
        arg0 = node.args[0]
        got_path = arg0.value if isinstance(arg0, ast.Constant) else None
        if got_path != path:
            continue
        got_at = None
        got_name = ''
        for kw in node.keywords:
            if kw.arg == 'at' and isinstance(kw.value, ast.Constant):
                got_at = kw.value.value
            if kw.arg == 'name' and isinstance(kw.value, ast.Constant):
                got_name = kw.value.value or ''
        if got_at == face and (got_name or '') == name:
            return True
    return False


def _statement_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _call_on_part(call, part_name: str) -> bool:
    func = getattr(call, 'func', None)
    while isinstance(func, ast.Call):
        func = func.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return func.value.id == part_name
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Call):
        return _call_on_part(func.value, part_name)
    return False


def _decorator_on_part(fn, part_name: str) -> bool:
    for dec in fn.decorator_list:
        node = dec.func if isinstance(dec, ast.Call) else dec
        if (isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == part_name):
            return True
    return False


def _call_name_kw(call):
    for kw in call.keywords:
        if kw.arg != 'name':
            continue
        val = kw.value
        if isinstance(val, ast.Constant) and isinstance(val.value, str):
            return val.value
        return _DYNAMIC
    return None


def _is_export_show_call(call) -> bool:
    func = call.func
    if isinstance(func, ast.Name) and func.id in EXPORT_SHOW_FUNCS:
        return True
    if isinstance(func, ast.Attribute):
        if func.attr in EXPORT_SHOW_ATTRS or func.attr in EXPORT_SHOW_FUNCS:
            return True
    return False


def _reference_summary(nodes, originals=None) -> list:
    """String refs from params, including lists/dicts/compound values."""
    rows = []
    originals = list(originals or ())
    for index, node in enumerate(nodes):
        old = originals[index] if index < len(originals) else None
        new_refs = _collect_ref_strings(node)
        old_refs = _collect_ref_strings(old) if old is not None else {}
        for key, value in new_refs.items():
            prior = old_refs.get(key)
            shown = value if prior in (None, value) else f'{prior} → {value}'
            rows.append((getattr(node, 'name', ''), key, shown))
    return rows


def _collect_ref_strings(node) -> dict:
    found = {}

    def walk(obj, prefix: str):
        if isinstance(obj, str):
            if obj and prefix:
                found[prefix] = obj
            return
        if isinstance(obj, dict):
            for key, item in obj.items():
                key_s = str(key)
                walk(item, f'{prefix}.{key_s}' if prefix else key_s)
            return
        if isinstance(obj, (list, tuple)):
            for i, item in enumerate(obj):
                walk(item, f'{prefix}[{i}]' if prefix else f'[{i}]')
            return
        ident = getattr(obj, 'identifier', None)
        if isinstance(ident, str) and ident:
            found[f'{prefix}.identifier' if prefix else 'identifier'] = ident
        source = getattr(obj, 'source_face', None)
        if isinstance(source, str) and source:
            found[f'{prefix}.source_face' if prefix else 'source_face'] = source
        name = getattr(obj, 'name', None)
        if isinstance(name, str) and name and prefix:
            found[f'{prefix}.name'] = name
        params = getattr(obj, 'params', None)
        if isinstance(params, dict):
            walk(params, prefix)

    face = getattr(node, 'plane_source_face', None)
    if isinstance(face, str) and face:
        found['plane_source_face'] = face
    walk(getattr(node, 'params', None) or {}, '')
    return found


def _frame_tooltip(plane, face: str) -> str:
    frame = getattr(plane, 'frame', None)
    unit = 'm (SI)'
    if frame is None:
        return (
            f'Target {face}: planar face. Local frame is the face plane; '
            f'offsets in {unit}. {UVN_LEGEND} Not certified OCC geometry.'
        )
    origin = getattr(frame, 'origin', None)
    ax_x = getattr(frame, 'ax_x', None)
    ax_y = getattr(frame, 'ax_y', None)
    normal = getattr(frame, 'normal', None)
    return (
        f'Target {face} local frame ({unit}): origin {origin}, '
        f'U {ax_x}, V {ax_y}, N {normal}. {UVN_LEGEND} '
        f'Not certified OCC geometry.'
    )


def _units_tooltip(part) -> str:
    units = getattr(part, 'units', None)
    length = getattr(units, 'length', None) or getattr(units, 'length_unit', None)
    angle = getattr(units, 'angle', None) or getattr(units, 'angle_unit', None)
    shown_len = getattr(length, 'name', None) or str(length or 'mm')
    shown_ang = getattr(angle, 'name', None) or str(angle or 'degree')
    return f'Part units: length {shown_len}, angle {shown_ang}.'
