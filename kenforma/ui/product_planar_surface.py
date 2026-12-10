"""
kenforma.ui.product_planar_surface
==================================
Ctrl+K Planar Surface… — spec, validation, emit.

No Qt. The dialog collects a :class:`PlanarSurfaceSpec`; this module
validates the sketch and an optional name, runs the real
``Part.planar_surface`` plus a cold evaluate (so the dialog refuses
exactly what the build refuses, in the kernel's own words), then writes
one ``part.planar_surface`` through the existing editor undo path. A
later rebuild error rolls the write back. A name another feature
already holds is a host-part warning, not a refusal: the kernel only
warns.
"""

from __future__ import annotations

import copy
import re
import warnings
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.ui.extrude_emit import sketch_defs
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    list_sketches,
    window_is_assembly,
)
from kenforma.ui.product_revolve import _live_sketch, _sketch_from_source
from kenforma.ui.rebuild_after_edit import roll_back_edit, run_after_edit
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_PLANAR_SURFACE = 'planar_surface'
TITLE_PLANAR_SURFACE = 'Planar Surface…'
PLANAR_SURFACE_KEYWORDS = (
    'planar surface', 'fill surface', 'flat surface', 'cap surface',
    'surface', 'cap',
)

ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_SKETCH = 'Add a sketch first.'
NEED_PROFILE = 'Draw a closed profile in the sketch first.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
BUILD_FAILED = "Couldn't build the surface: {reason}"
EMPTY_SURFACE = 'the evaluator stored no surface body'
NO_PART = (
    'This file has no Part to add a planar surface to. '
    'Planar surfaces belong in the part file.'
)

FIELD_SKETCH = 'sketch'
FIELD_NAME = 'name'

_PROFILE_ATTRS = (
    '_lines', '_polylines', '_circles', '_ellipses', '_arcs', '_style_splines',
)
# The kernel prefixes build errors with the feature name ("'Cap': ...").
_KERNEL_PREFIX = re.compile(r"^'[^']*':\s*")


@dataclass(frozen=True)
class PlanarSurfaceSpec:
    """What Planar Surface… will write."""

    sketch_token: str
    sketch_lineno: int
    name: str = ''
    sketch_name: str = ''


@dataclass(frozen=True)
class PlanarSurfaceCheck:
    """A refusal plus the field the dialog should focus, if any."""

    refusal: Refusal
    field: str = ''


def sketch_options(window, *, source: str = '', part=None) -> tuple:
    """``@part.sketch`` options in source order, named as the last run named them."""
    if window is not None and not source:
        source = current_source(window)
    if part is None and window is not None:
        part = getattr(window, '_last_part', None)
    declared = _declared_sketch_names(source)
    rows = []
    for option in list_sketches(source, part):
        live = _live_sketch(part, option.token) if part is not None else None
        shown = str(getattr(live, 'name', '') or '')
        if not shown or shown == option.token:
            shown = declared.get(option.token, '') or shown
        if shown and shown != option.name:
            option = replace(option, name=shown)
        rows.append(option)
    return tuple(rows)


def _declared_sketch_names(source: str) -> dict:
    """``{function: name}`` from each ``@part.sketch(..., name='X')``."""
    tree = _parse(source) if source else None
    if tree is None or isinstance(tree, Refusal):
        return {}
    owner = _part_name(tree)
    if owner is None:
        return {}
    out = {}
    for node in sketch_defs(tree, owner):
        for deco in getattr(node, 'decorator_list', ()) or ():
            for kw in getattr(deco, 'keywords', ()) or ():
                value = getattr(kw.value, 'value', None)
                if kw.arg == 'name' and isinstance(value, str) and value:
                    out[str(node.name)] = value
    return out


def seed_sketch_index(options, window) -> int:
    """Index of the sketch the live selection names, else 0.

    Reads the real ``window.selection`` (FaceSelection), else the sketch
    picked on the overlay / tree, so a non-first selected sketch is
    preselected. Nothing selected, or a pick that names no listed
    sketch, keeps the first sketch.
    """
    from kenforma.ui.product_vent import owning_face_identifier, selection_seed_idents

    chosen = -1
    for ident in selection_seed_idents(window):
        text = str(ident or '').strip()
        face = owning_face_identifier(text) if text else ''
        for index, option in enumerate(options):
            names = {option.token, option.name or option.token}
            if text in names or (face and face in names):
                chosen = index
    return max(0, chosen)


def planar_surface_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_SKETCH
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    options = list(list_sketches(source, part))
    if not options:
        return NEED_SKETCH
    if all(_option_has_profile(part, source, opt.token) is False
           for opt in options):
        return NEED_PROFILE
    return ''


def planar_surface_command_enabled(window) -> bool:
    return planar_surface_disabled_reason(window) == ''


def validate_planar_surface_input(
    *,
    sketch_token: str = '',
    sketch_lineno: int = 0,
    name: str = '',
    sketch_name: str = '',
    part=None,
    source: str = '',
) -> tuple[Optional[PlanarSurfaceSpec], str, str]:
    """``(spec, error, field)``. ``field`` is sketch/name. No build.

    A duplicate name is a host-part warning in ``error`` with a spec
    so OK stays enabled: ``Part.planar_surface`` only warns, it does
    not refuse. ``field`` is empty on that warning.
    """
    token = str(sketch_token or '').strip()
    lineno = int(sketch_lineno or 0)
    if not token or lineno < 1:
        return None, NEED_SKETCH, FIELD_SKETCH
    if _option_has_profile(part, source, token) is False:
        return None, NEED_PROFILE, FIELD_SKETCH
    feature_name = str(name or '').strip()
    spec = PlanarSurfaceSpec(
        sketch_token=token,
        sketch_lineno=lineno,
        name=feature_name,
        sketch_name=str(sketch_name or token),
    )
    return spec, duplicate_name_note(
        part, feature_name, spec.sketch_name), ''


def validate_spec_with_field(
    spec: PlanarSurfaceSpec, *, part=None, source: str = '',
) -> Optional[PlanarSurfaceCheck]:
    built, error, field = validate_planar_surface_input(
        sketch_token=spec.sketch_token,
        sketch_lineno=spec.sketch_lineno,
        name=spec.name,
        sketch_name=spec.sketch_name,
        part=part,
        source=source,
    )
    if built is None and error:
        return PlanarSurfaceCheck(Refusal(error), field)
    return None


def validate_spec(spec: PlanarSurfaceSpec, *, part=None, source: str = ''
                  ) -> Optional[Refusal]:
    checked = validate_spec_with_field(spec, part=part, source=source)
    return None if checked is None else checked.refusal


def preflight_planar_surface(
    part, spec: PlanarSurfaceSpec, *, source: str = '',
    geometry: bool = True,
) -> str:
    """Run the exact API, then a cold OCC evaluate when *geometry*.

    Empty when the kernel accepts the call and the build stores a
    surface body. Otherwise the kernel's own sentence (open chain,
    crossing, several faces), without the feature-name prefix.
    Missing OpenCASCADE skips the body check.
    """
    if spec is None:
        return UNCHANGED
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            host = _call_planar_surface_on_part(part, spec, source=source)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED
    if not geometry:
        return ''
    return _surface_body_check(host)[0]


def preflight_planar_surface_checked(
    part, spec: PlanarSurfaceSpec, *, source: str = '',
) -> tuple[str, bool]:
    """``(refusal, body_checked)``. ``body_checked`` is False when the
    cold evaluate could not run (no OpenCASCADE), so an empty refusal
    means only that ``Part.planar_surface`` accepted the call."""
    if spec is None:
        return UNCHANGED, True
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            host = _call_planar_surface_on_part(part, spec, source=source)
    except Exception as exc:
        return plain_copy(exc) or UNCHANGED, True
    return _surface_body_check(host)


def plain_copy(exc) -> str:
    """Kernel message without the leading ``'<feature>': `` prefix."""
    text = '' if exc is None else str(exc).strip()
    text = _KERNEL_PREFIX.sub('', text, count=1).strip()
    for api in ('Part.planar_surface needs', 'planar_surface needs'):
        if text.startswith(api):
            return 'A planar surface needs' + text[len(api):]
    return text


def format_planar_surface_call(part: str, spec: PlanarSurfaceSpec) -> str:
    """The ``part.planar_surface`` text: sketch, then ``name=`` when set."""
    args = [spec.sketch_token]
    if (spec.name or '').strip():
        args.append(f'name={spec.name.strip()!r}')
    return f'{part}.planar_surface({", ".join(args)})'


def apply_planar_surface(
    source: str, spec: PlanarSurfaceSpec, *, part=None,
    geometry: bool = True,
) -> 'SourceEdit | Refusal':
    """Write one planar-surface call, or refuse without mutating ``source``."""
    original = source
    refused = validate_spec(spec, part=part, source=original)
    if refused is not None:
        return refused
    pre = preflight_planar_surface(
        part, spec, source=original, geometry=geometry)
    if pre:
        return _refuse(pre)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART)
    matches = [
        node for node in sketch_defs(tree, owner)
        if int(getattr(node, 'lineno', 0) or 0) == int(spec.sketch_lineno)
        and str(getattr(node, 'name', '') or '') == spec.sketch_token
    ]
    if len(matches) != 1:
        return Refusal(NEED_SKETCH)
    # _last_part_line is the last line of the last statement (a wrapped
    # call ends on its closing line), and sketch_defs ends at the def's
    # last body line; insert at column 0 after both.
    after = max(_last_part_line(tree, owner),
                int(getattr(matches[0], 'end_lineno', 0) or 0))
    if after <= 0:
        return Refusal(NO_PART)

    lines = source.split('\n')
    new = [format_planar_surface_call(owner, spec)]
    if 0 < after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + len(new)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    shown = spec.sketch_name or spec.sketch_token
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Planar surface {shown}',
        base=original,
    )


def apply_planar_surface_to_window(
    window, spec: PlanarSurfaceSpec, *, geometry: bool = True,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_planar_surface(source, spec, part=part, geometry=geometry)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        if not replace_fn(edit.text, label=edit.summary):
            refused = Refusal(UNCHANGED)
            _show_window_error(window, refused)
            return refused
        wrote = True
    else:
        editor = getattr(window, '_editor', None)
        writer = getattr(editor, 'replace_spans', None)
        if callable(writer):
            from kenforma.ui.hole_emit import replacement_span
            from kenforma.ui.source_undo import apply_replace_spans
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


def bind_planar_surface(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_planar_surface_dialog import (
            open_planar_surface_dialog,
        )
        open_planar_surface_dialog(window)
    return _run


def _sketch_registered(part, sketch_name: str) -> bool:
    for feature in list(getattr(part, '_features', None) or ()):
        if (getattr(feature, 'name', None) == sketch_name
                and getattr(feature, 'kind', '') == 'sketch'):
            return True
    return False


def duplicate_name_note(part, name: str, sketch_name: str = '') -> str:
    """Present-tense warning from the host part, before OK.

    Positions are 1-based among the host's features and never include
    the surface that has not been inserted yet. A picked sketch that no
    call has consumed yet is registered first by ``Part.planar_surface``,
    so a name equal to it warns too. Empty when the name is free or the
    part is missing.
    """
    from kenforma.ui.product_name_warning import (
        duplicate_name_note as shared_note,
    )
    sketch_name = str(sketch_name or '').strip()
    pending = ()
    if (part is not None and sketch_name
            and not _sketch_registered(part, sketch_name)):
        pending = ((sketch_name, 'sketch'),)
    return shared_note(part, [name], noun='surface', pending=pending)


def _sketch_has_profile(sketch) -> bool:
    if sketch is None:
        return False
    for attr in _PROFILE_ATTRS:
        if getattr(sketch, attr, None):
            return True
    texts = getattr(sketch, '_texts', None) or {}
    return any(
        not getattr(item, 'construction', False)
        and getattr(item, 'profile_loops', None)
        for item in texts.values())


def _option_has_profile(part, source: str, token: str):
    """True/False when resolved; ``None`` when the sketch is not in hand."""
    sketch = _live_sketch(part, token)
    if sketch is None and source:
        sketch = _sketch_from_source(source, token)
    if sketch is None:
        return None
    return _sketch_has_profile(sketch)


def _call_kwargs(spec: PlanarSurfaceSpec) -> dict:
    if (spec.name or '').strip():
        return {'name': spec.name.strip()}
    return {}


def _call_planar_surface_on_part(part, spec: PlanarSurfaceSpec, *,
                                 source: str = ''):
    """Run ``Part.planar_surface`` once on a copy. Returns the host part."""
    kwargs = _call_kwargs(spec)
    if source and spec.sketch_token:
        from kenforma.units import execute_kenforma_source

        try:
            namespace = execute_kenforma_source(source)
        except Exception as exc:
            raise TypeError(NEED_SKETCH) from exc
        host = namespace.get('part') or _part_from_namespace(namespace)
        if host is None:
            raise TypeError(NEED_SKETCH)
        func = namespace.get(spec.sketch_token)
        if callable(func):
            host.planar_surface(func, **kwargs)
            return host
        sketch = getattr(func, '_last_sketch', None) if func is not None else None
        if sketch is None:
            raise TypeError(NEED_SKETCH)
        host.planar_surface(sketch, **kwargs)
        return host
    host = copy.deepcopy(part) if part is not None else None
    sketch = _live_sketch(host, spec.sketch_token)
    if host is None or sketch is None:
        raise TypeError(NEED_SKETCH)
    host.planar_surface(sketch, **kwargs)
    return host


def _part_from_namespace(namespace: dict):
    for value in namespace.values():
        if type(value).__name__ == 'Part' and hasattr(value, 'planar_surface'):
            return value
    return None


def _surface_body_check(part) -> tuple[str, bool]:
    """``(refusal, checked)`` from a cold evaluate. A build error keeps
    the kernel's own sentence; missing OpenCASCADE is unchecked."""
    try:
        from kenforma.export._step.errors import (
            ExportUnavailableError, FeatureBuildError,
        )
        from kenforma.export.step import FeatureEvaluator
        evaluator = FeatureEvaluator(part, posed=False)
        evaluator.evaluate(use_cache=False)
    except ImportError:
        return '', False
    except ExportUnavailableError:
        return '', False
    except FeatureBuildError as exc:
        return _evaluate_error_message(exc), _occ_message_checked(exc)
    except Exception as exc:
        return _evaluate_error_message(exc), _occ_message_checked(exc)
    bodies = getattr(evaluator, '_surface_bodies', None) or {}
    if not any(shape is not None
               and not getattr(shape, 'IsNull', lambda: False)()
               for shape in bodies.values()):
        return BUILD_FAILED.format(reason=EMPTY_SURFACE), True
    return '', True


def _surface_body_refusal(part) -> str:
    """Cold evaluate. A build error keeps the kernel's own sentence."""
    return _surface_body_check(part)[0]


def _occ_message_checked(exc) -> bool:
    lowered = plain_copy(exc).lower()
    return not ('pythonocc-core is required' in lowered
                or "no module named 'occ" in lowered)


def _evaluate_error_message(exc) -> str:
    text = plain_copy(exc)
    lowered = text.lower()
    if 'pythonocc-core is required' in lowered or "no module named 'occ" in lowered:
        return ''
    if text.startswith('A planar surface'):
        text = 'a' + text[1:]
    return BUILD_FAILED.format(reason=text or UNCHANGED)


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
    'ASSEMBLY_REFUSAL', 'BUILD_FAILED', 'EMPTY_SURFACE', 'FIELD_NAME',
    'FIELD_SKETCH', 'KEY_PLANAR_SURFACE', 'NEED_PROFILE', 'NEED_SKETCH',
    'NO_PART', 'PLANAR_SURFACE_KEYWORDS', 'PlanarSurfaceCheck',
    'PlanarSurfaceSpec', 'TITLE_PLANAR_SURFACE',
    'UNCHANGED', 'apply_planar_surface', 'apply_planar_surface_to_window',
    'bind_planar_surface', 'duplicate_name_note',
    'format_planar_surface_call', 'list_sketches',
    'plain_copy', 'planar_surface_command_enabled', 'seed_sketch_index',
    'sketch_options',
    'planar_surface_disabled_reason', 'preflight_planar_surface',
    'preflight_planar_surface_checked',
    'validate_planar_surface_input', 'validate_spec',
    'validate_spec_with_field',
)
