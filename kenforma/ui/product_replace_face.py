"""
kenforma.ui.product_replace_face
================================
Ctrl+K Replace Face… — source adapter. No Qt.

Authors one ``part.replace_face('Box.top', 'Cap', name='Trim')``
through the existing ``_replace_feature_source`` / ``run_after_edit``
seams. Preview never mutates the live Part; preflight runs
``Part.replace_face`` on ``copy.deepcopy`` and then a real OCC
``FeatureEvaluator`` with ``use_cache=False`` so it neither reads
nor writes B-rep checkpoints. A surface that does not cover the
face refuses before any write.
"""

from __future__ import annotations

import ast
import copy
import keyword
import re
import unicodedata
from dataclasses import dataclass
from typing import Optional

from kenforma.part.feature_names import lookup_face_source, split_selector
from kenforma.part.surfaces import BODY_KIND_SURFACE
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _calls_part, _last_part_line, replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    list_named_faces,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.source_undo import apply_replace_spans


KEY_REPLACE_FACE = 'replace_face'
TITLE_REPLACE_FACE = 'Replace Face…'
REPLACE_FACE_KEYWORDS = (
    'replace face', 'replace', 'surface', 'trim to surface', 'face',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_INPUTS = 'Add a solid and a surface body first.'
NEED_SURFACE_BODY = (
    'Add a surface body first (Surface Offset… or Surface Revolve…).')
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'

NEED_FACE = 'Choose a solid face to replace.'
NEED_SURFACE = 'Choose a replacement surface.'
INVALID_FEATURE_NAME = 'A feature name must be a Python identifier.'
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
NO_PART = 'This file has no Part to add a Replace Face call to.'
SURFACE_MISS = 'Pick a face the surface fully covers.'
MANY_PIECES = (
    'That surface would cut the solid into more than one piece. '
    'Pick a surface that keeps one body.')


@dataclass(frozen=True)
class ReplaceFaceSpec:
    """Values the Replace Face… form collects."""

    face: str
    surface: str
    name: str = ''


def replace_face_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_INPUTS
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if not list_solid_named_faces(part):
        return NEED_INPUTS
    if not list_surface_features(part):
        return NEED_SURFACE_BODY
    return ''


def replace_face_command_enabled(window) -> bool:
    return not replace_face_disabled_reason(window)


def list_surface_features(part) -> tuple[str, ...]:
    """Feature names whose ``params['body_kind']`` is a surface body."""
    if part is None:
        return ()
    names = []
    for feature in getattr(part, 'features', ()) or ():
        params = getattr(feature, 'params', None) or {}
        if params.get('body_kind') != BODY_KIND_SURFACE:
            continue
        name = str(getattr(feature, 'name', '') or '')
        if name:
            names.append(name)
    return tuple(names)


def list_solid_named_faces(part) -> tuple[str, ...]:
    """Named faces whose owning feature is not a surface body."""
    names = []
    for ident in list_named_faces(part):
        owner = face_feature_name(part, ident)
        if _feature_is_surface_body(part, owner):
            continue
        names.append(ident)
    return tuple(names)


def face_feature_name(part, ident: str) -> str:
    """Feature that created ``ident`` (``Box.top`` → ``Box``)."""
    getter = getattr(part, 'named_faces', None) if part is not None else None
    if callable(getter):
        for face in getter() or ():
            if str(getattr(face, 'identifier', '') or '') != ident:
                continue
            created = str(getattr(face, 'created_by', '') or '')
            if created:
                return created
            break
    stem, _rest = split_selector(ident)
    return stem


_EDGE_VERTEX_SUFFIX = re.compile(r'\.(?:edge_|vertex_|e|v)(\d+)$', re.I)


def _pick_ident(key) -> str:
    if key is None:
        return ''
    if isinstance(key, (tuple, list)) and len(key) >= 2:
        return str(key[1] or '').strip()
    ident = getattr(key, 'identifier', None)
    if ident:
        return str(ident).strip()
    return str(key).strip()


def selected_identifiers(window) -> tuple[str, ...]:
    """Picks from the real ``window.selection``, latest last.

    Never reads helper stubs such as ``_selected_face_identifier``.
    """
    sel = getattr(window, 'selection', None) if window is not None else None
    if sel is None or isinstance(sel, (str, bytes)):
        return ()
    idents = []
    try:
        for key in sel:
            ident = _pick_ident(key)
            if ident:
                idents.append(ident)
    except TypeError:
        return ()
    latest = getattr(sel, 'latest', None)
    if callable(latest):
        try:
            latest = latest()
        except TypeError:
            latest = None
    last = _pick_ident(latest)
    if last:
        idents = [item for item in idents if item != last] + [last]
    return tuple(idents)


def owning_face(ident: str) -> str:
    """``Box.top.e0`` / ``Box.top.v1`` → ``Box.top``; a face maps to itself."""
    text = str(ident or '').strip()
    match = _EDGE_VERTEX_SUFFIX.search(text)
    return text[:match.start()] if match else text


def seed_replace_face_from_selection(part, window) -> tuple[str, str]:
    """``(face, surface)`` from the live selection; '' where none matches.

    A solid face, or an edge or vertex on one, seeds the face (any
    listed row, not only the first). A pick on a surface body seeds
    the surface. The latest matching pick wins. No first-row fallback.
    """
    faces = set(list_solid_named_faces(part))
    surfaces = set(list_surface_features(part))
    face = surface = ''
    for ident in selected_identifiers(window):
        owner = owning_face(ident)
        if owner in faces:
            face = owner
            continue
        stem = split_selector(owner)[0] if owner else ''
        for name in (owner, stem, face_feature_name(part, owner)):
            if name and name in surfaces:
                surface = name
                break
    return face, surface


def _feature_is_surface_body(part, name: str) -> bool:
    if part is None or not name:
        return False
    node = lookup_face_source(part, name)
    if node is None:
        try:
            node = part.get_feature(name)
        except Exception:
            return False
    params = getattr(node, 'params', None) or {}
    return params.get('body_kind') == BODY_KIND_SURFACE


def replace_face_name_error(name, part=None) -> str:
    """Duplicate, blank-but-not-empty, non-identifier, or reserved ``part``.

    The typed string is NFKC-normalised before the duplicate and
    reserved-name checks, so a fullwidth ``Ｂox`` clashes with ``Box``
    and a fullwidth ``ｐart`` is reserved.
    """
    proposed = '' if name is None else str(name)
    folded = unicodedata.normalize('NFKC', proposed.strip())
    message = feature_name_message(
        names_in_use(part), folded, allow_blank=True,
    )
    if message:
        return message
    if not folded:
        return ''
    if not folded.isidentifier() or keyword.iskeyword(folded):
        return INVALID_FEATURE_NAME
    if folded == 'part':
        return RESERVED_FEATURE_NAME
    return ''


def validate_replace_face_input(
    *,
    face: str = '',
    surface: str = '',
    name: str = '',
    part=None,
) -> tuple[Optional[ReplaceFaceSpec], str, str]:
    """``(spec, error, field)``. ``field`` is face/surface/name."""
    face_id = str(face or '').strip()
    surface_name = str(surface or '').strip()
    feature_name = unicodedata.normalize(
        'NFKC', str(name or '').strip())
    if not face_id:
        return None, NEED_FACE, 'face'
    solids = list_solid_named_faces(part) if part is not None else ()
    if part is not None and face_id not in solids:
        return None, NEED_FACE, 'face'
    if not surface_name:
        return None, NEED_SURFACE, 'surface'
    surfaces = list_surface_features(part) if part is not None else ()
    if part is not None and surface_name not in surfaces:
        return None, NEED_SURFACE, 'surface'
    name_error = replace_face_name_error(feature_name, part=part)
    if name_error:
        return None, name_error, 'name'
    return ReplaceFaceSpec(
        face=face_id,
        surface=surface_name,
        name=feature_name,
    ), '', ''


def preflight_replace_face(
    part, spec: ReplaceFaceSpec, *, geometry: bool = True,
) -> str:
    """Run the exact API on a deepcopy, then OCC-evaluate.

    Empty when the call is safe to write. Membership and argument
    errors refuse here. Geometry refusals (``REPLACE_NO_INTERSECT``
    and siblings) come from ``FeatureEvaluator`` on the clone with
    ``use_cache=False``, so preflight neither reads nor writes the
    B-rep cache. ``geometry=False`` skips the OCC walk (the dialog
    reuses a cached combo result on OK). Missing pythonocc-core
    skips the evaluate rather than blocking.
    """
    if part is None or spec is None:
        return UNCHANGED
    if spec.face not in list_solid_named_faces(part):
        return NEED_FACE
    if spec.surface not in list_surface_features(part):
        return NEED_SURFACE
    if not geometry:
        return ''
    try:
        clone = copy.deepcopy(part)
        kwargs = {}
        if spec.name:
            kwargs['name'] = spec.name
        clone.replace_face(spec.face, spec.surface, **kwargs)
    except Exception as exc:
        text = '' if exc is None else str(exc).strip()
        return text or UNCHANGED
    return _occ_evaluate_replace_face(clone)


def emit_replace_face_call(
    spec: ReplaceFaceSpec,
    *,
    host: str = 'part',
) -> str:
    """One ``part.replace_face('Box.top', 'Cap', name='Trim')`` statement.

    Both operands are string literals. ``name=`` is omitted when blank.
    """
    parts = [repr(spec.face), repr(spec.surface)]
    if spec.name:
        parts.append(f'name={spec.name!r}')
    return f'{host}.replace_face({", ".join(parts)})'


def apply_replace_face(
    source: str,
    spec: ReplaceFaceSpec,
    *,
    part=None,
    geometry: bool = True,
) -> 'SourceEdit | Refusal':
    """Insert one replace-face call after the later operand statement."""
    original = source
    clash = replace_face_name_error(spec.name, part=part)
    if clash:
        return _refuse(clash)
    checked, error, _field = validate_replace_face_input(
        face=spec.face, surface=spec.surface, name=spec.name, part=part,
    )
    if error:
        return _refuse(error)
    if checked is None:
        return _refuse(UNCHANGED)
    pre = preflight_replace_face(part, checked, geometry=geometry)
    if pre:
        return _refuse(pre)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree) or 'part'
    after = _insertion_line(tree, owner, checked, part)
    if after <= 0:
        after = _last_part_line(tree, owner)
    if after <= 0:
        return _refuse(NO_PART)
    call = emit_replace_face_call(checked, host=owner)
    lines = source.split('\n')
    new = [call]
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    result = '\n'.join(out)
    if source.endswith('\n') and not result.endswith('\n'):
        result += '\n'
    try:
        compile(result, '<kenforma-replace-face>', 'exec')
    except SyntaxError:
        return _refuse(UNCHANGED)
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=f'Replace Face {checked.face}',
        base=original,
    )


def apply_replace_face_to_window(
    window, spec: ReplaceFaceSpec, *, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if window_is_assembly(window):
        refused = _refuse(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_replace_face(source, spec, part=part, geometry=geometry)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        if not ok:
            refused = _refuse(UNCHANGED)
            _show_window_error(window, refused)
            return refused
        wrote = True
    else:
        editor = getattr(window, '_editor', None)
        writer = getattr(editor, 'replace_spans', None)
        if callable(writer):
            span = replacement_span(source, edit.text)
            if span is not None:
                stack = getattr(window, '_feature_source_undo', lambda: None)()
                apply_replace_spans(
                    writer, [span], label=edit.summary, source_undo=stack)
                wrote = True
        elif editor is not None and hasattr(editor, 'setText'):
            editor.setText(edit.text)
            wrote = True
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        if wrote:
            try:
                roll_back_edit(
                    window, source, edit.text,
                    prior_dirty=prior_dirty, rebuild=True)
            except Exception:
                pass
        refused = Refusal(UNCHANGED, outcome.message)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_replace_face(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_replace_face_dialog import (
            open_replace_face_dialog,
        )
        open_replace_face_dialog(window)
    return _run


def _occ_evaluate_replace_face(part) -> str:
    """Run FeatureEvaluator; map a miss to ``SURFACE_MISS``.

    Import and evaluate are lazy so discovery / ``bind()`` never
    pull OpenCASCADE. No pythonocc-core is not a refusal: the
    argument path already ran.
    """
    try:
        from kenforma.export._step.errors import (
            ExportUnavailableError, FeatureBuildError,
        )
        from kenforma.export._step.evaluator import FeatureEvaluator
    except Exception:
        return ''
    try:
        FeatureEvaluator(part, posed=False).evaluate(use_cache=False)
    except ExportUnavailableError:
        return ''
    except FeatureBuildError as exc:
        return _plain_replace_geometry(str(exc))
    except Exception as exc:
        text = str(exc) or ''
        if 'pythonocc-core is required' in text:
            return ''
        return _plain_replace_geometry(text) or ''
    return ''


def _plain_replace_geometry(text: str) -> str:
    """Map a genuine surface-miss to ``SURFACE_MISS``; pass others through.

    ``REPLACE_MANY_KEEPERS`` (the cut leaves more than one solid
    piece) maps to ``MANY_PIECES`` so the note never shows the kernel
    feature name. ``replace_face surface 'Cap' is not a surface body``
    is a kernel cache/resume error, not a face the typist can fix by
    picking another face, so it stays its own sentence.
    """
    raw = (text or '').strip()
    low = raw.lower()
    if 'leaves more than one solid piece' in low:
        return MANY_PIECES
    if any(token in low for token in (
        'does not intersect',
        'does not separate',
        'does not meet the old face',
        'must meet the body',
        'must cover it',
        'neighbouring sides',
    )):
        return SURFACE_MISS
    return raw or UNCHANGED


def _insertion_line(tree, owner: str, spec: ReplaceFaceSpec, part) -> int:
    """1-based end line after the later of the face and the surface."""
    face_owner = face_feature_name(part, spec.face)
    face_line = _defining_statement_end(tree, owner, face_owner)
    surface_line = _defining_statement_end(tree, owner, spec.surface)
    return max(face_line, surface_line)


def _defining_statement_end(tree, owner: str, feature_name: str) -> int:
    """1-based end line of the module-scope statement that names the feature."""
    if not feature_name:
        return 0
    last = 0
    for stmt in getattr(tree, 'body', ()) or ():
        if _statement_defines_feature(stmt, owner, feature_name):
            last = max(last, int(stmt.end_lineno or stmt.lineno or 0))
    return last


def _statement_defines_feature(stmt, owner: str, feature_name: str) -> bool:
    if isinstance(stmt, ast.Assign):
        if (
            len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name)
            and stmt.targets[0].id == feature_name
        ):
            return True
        if isinstance(stmt.value, ast.Call) and _call_names_feature(
                stmt.value, owner, feature_name):
            return True
    elif isinstance(stmt, ast.AnnAssign):
        if (
            isinstance(stmt.target, ast.Name)
            and stmt.target.id == feature_name
        ):
            return True
        if isinstance(stmt.value, ast.Call) and _call_names_feature(
                stmt.value, owner, feature_name):
            return True
    elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        if _call_names_feature(stmt.value, owner, feature_name):
            return True
    return False


def _call_names_feature(call, owner: str, feature_name: str) -> bool:
    if not _calls_part(call, owner):
        return False
    for kw in call.keywords:
        if kw.arg == 'name' and _ast_str(kw.value) == feature_name:
            return True
    return False


def _ast_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _refuse(message: str) -> Refusal:
    text = (message or '').strip() or UNCHANGED
    if text == UNCHANGED:
        return Refusal(UNCHANGED)
    return Refusal(text, UNCHANGED)


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'INVALID_FEATURE_NAME',
    'KEY_REPLACE_FACE',
    'MANY_PIECES',
    'NEED_FACE',
    'NEED_INPUTS',
    'NEED_SURFACE',
    'NEED_SURFACE_BODY',
    'NO_PART',
    'REPLACE_FACE_KEYWORDS',
    'RESERVED_FEATURE_NAME',
    'ReplaceFaceSpec',
    'SURFACE_MISS',
    'TITLE_REPLACE_FACE',
    'UNCHANGED',
    'apply_replace_face',
    'apply_replace_face_to_window',
    'bind_replace_face',
    'emit_replace_face_call',
    'face_feature_name',
    'list_solid_named_faces',
    'list_surface_features',
    'preflight_replace_face',
    'replace_face_command_enabled',
    'replace_face_disabled_reason',
    'replace_face_name_error',
    'seed_replace_face_from_selection',
    'selected_identifiers',
    'validate_replace_face_input',
)
