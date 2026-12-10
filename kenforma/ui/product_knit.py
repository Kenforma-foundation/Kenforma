"""
kenforma.ui.product_knit
========================
Ctrl+K Knit Surfaces… — source adapter. No Qt.

Authors one ``part.knit`` through the existing
``_replace_feature_source`` / ``run_after_edit`` seams. Live dialog
scoring is cheap (ticks, names, tolerance). One OCC preflight runs
on OK against cached upstream bodies (``use_cache=True``); the knit
itself is fresh. A cached-path refusal is re-confirmed with
``use_cache=False`` and checkpoints off before it is shown. KNIT_GAP /
KNIT_OPEN_SOLID keep the dialog open and are not committed.
"""

from __future__ import annotations

import ast
import contextlib
import keyword
import math
import os
from dataclasses import dataclass
from typing import Optional

from kenforma.part.surfaces import BODY_KIND_SURFACE, DEFAULT_KNIT_TOLERANCE_SI
from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line, replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _canonical_length_name,
    current_source,
    document_length_unit,
    shown_length_unit,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.source_undo import apply_replace_spans


KEY_KNIT = 'knit_surfaces'
TITLE_KNIT = 'Knit Surfaces…'
KNIT_KEYWORDS = ('knit', 'sew', 'stitch', 'surface', 'close shell')
ASSEMBLY_REFUSAL = 'Open a part document first.'
NEED_SURFACES = (
    'Type two or more surface_extrude bodies in the editor first.'
)
PICK_TWO = 'Tick two or more surfaces to knit.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
BAD_TOL = 'Tolerance must be a number in {length_unit}, 0 or more.'
SOLID_TIP = 'Make a solid when the surfaces close into one shell.'
MAKE_SOLID_REMEDY = (
    ' Clear the Make solid checkbox to keep an open shell.'
)
CHECKING = 'Checking knit…'
ALREADY_KNIT = '{n} bodies already knit.'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
RESERVED_FEATURE_NAME = "A feature name cannot be 'part'."
INVALID_FEATURE_NAME = 'A feature name must be a Python identifier.'

EXPORT_SHOW_ATTRS = frozenset({'export', 'show'})
EXPORT_SHOW_FUNCS = frozenset({
    'export_step', 'export_iges', 'export_stl', 'export', 'show',
})

_SI_PER_UNIT = {
    'mm': 0.001,
    'cm': 0.01,
    'meter': 1.0,
    'inch': 0.0254,
    'um': 1e-6,
}
_SEED_MM = '0.0001'
_SEED_UM = '0.1'  # 0.0001 mm in a micrometre document (#4406 UI MED)
_SEED_INCH = '0.000004'


@dataclass(frozen=True)
class KnitSpec:
    """Validated Knit Surfaces form. ``emit_tol`` is False at the API default."""

    surfaces: tuple[str, ...]
    length_unit: str
    solid: bool = False
    tol: Optional[float] = None
    emit_tol: bool = False
    name: Optional[str] = None


def length_unit_label(unit: str) -> str:
    """Python identifier for a displayed length unit (``in`` → ``inch``)."""
    return _canonical_length_name(unit)


def bad_tol_message(length_unit: str) -> str:
    return BAD_TOL.format(length_unit=shown_length_unit(length_unit))


def seed_tolerance_text(length_unit: str) -> str:
    """Dialog seed: API default 0.0001 mm, rounded 0.000004 inch."""
    unit = length_unit_label(length_unit)
    if unit == 'inch':
        return _SEED_INCH
    if unit == 'mm':
        return _SEED_MM
    if unit == 'um':
        return _SEED_UM
    factor = _SI_PER_UNIT.get(unit, 0.001)
    if factor <= 0.0:
        return _SEED_MM
    return _format_magnitude(DEFAULT_KNIT_TOLERANCE_SI / factor)


def _iter_live_features(part):
    """Active feature nodes. Suppressed / rolled-back features are omitted."""
    if part is None:
        return ()
    try:
        from kenforma.part.active import active_feature_nodes
        return tuple(active_feature_nodes(part) or ())
    except Exception:
        return tuple(getattr(part, 'features', ()) or ())


def _consumed_knit_surfaces(part) -> set[str]:
    """Surface names already sewn into an active ``knit`` feature."""
    consumed = set()
    for feature in _iter_live_features(part):
        if getattr(feature, 'kind', '') != 'knit':
            continue
        params = getattr(feature, 'params', None) or {}
        for item in params.get('surfaces') or ():
            name = str(item or '').strip()
            if name:
                consumed.add(name)
    return consumed


def hidden_already_knit_count(part) -> int:
    """How many live surface bodies the picker hides because they are knit."""
    consumed = _consumed_knit_surfaces(part)
    n = 0
    for feature in _iter_live_features(part):
        params = getattr(feature, 'params', None) or {}
        if params.get('body_kind') != BODY_KIND_SURFACE:
            continue
        name = str(getattr(feature, 'name', '') or '')
        if name and name in consumed:
            n += 1
    return n


def already_knit_line(n: int) -> str:
    """Typist line when the picker omits already-knit inputs."""
    if n <= 0:
        return ''
    return ALREADY_KNIT.format(n=int(n))


def list_surface_bodies(part) -> tuple[str, ...]:
    """Live surface bodies in tree order. Already-knit inputs are omitted."""
    if part is None:
        return ()
    consumed = _consumed_knit_surfaces(part)
    names = []
    for feature in _iter_live_features(part):
        params = getattr(feature, 'params', None) or {}
        if params.get('body_kind') != BODY_KIND_SURFACE:
            continue
        name = str(getattr(feature, 'name', '') or '')
        if name and name not in consumed:
            names.append(name)
    return tuple(names)


def knit_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None or window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if len(list_surface_bodies(part)) < 2:
        return NEED_SURFACES
    return ''


def knit_command_enabled(window) -> bool:
    return not knit_disabled_reason(window)


def parse_tolerance_text(
    text, *, length_unit: str = 'mm',
) -> tuple[Optional[float], str]:
    """Finite non-negative length, decimal-comma hint, or BAD_TOL."""
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, bad_tol_message(length_unit)
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None, bad_tol_message(length_unit)
    if not math.isfinite(value) or value < 0.0:
        return None, bad_tol_message(length_unit)
    return value, ''


def echo_tolerance_text(text) -> str:
    """Strip-only echo. Never the folded form."""
    original = '' if text is None else str(text)
    stripped = original.strip()
    value, error = parse_tolerance_text(stripped)
    if error or value is None:
        return original
    return stripped


def _ordered_surfaces(ticked, part) -> tuple[str, ...]:
    wanted = []
    seen = set()
    for item in ticked or ():
        name = str(item or '').strip()
        if name and name not in seen:
            wanted.append(name)
            seen.add(name)
    live = list_surface_bodies(part)
    if not live:
        return tuple(wanted)
    live_set = set(live)
    ordered = [name for name in live if name in seen]
    extras = [name for name in wanted if name not in live_set]
    return tuple(ordered + extras)


def _omit_tol(value, length_unit: str, text) -> bool:
    stripped = ('' if text is None else str(text)).strip()
    if stripped == seed_tolerance_text(length_unit):
        return True
    factor = _SI_PER_UNIT.get(length_unit_label(length_unit), 0.001)
    si = float(value) * factor
    return math.isclose(
        si, DEFAULT_KNIT_TOLERANCE_SI, rel_tol=1e-9, abs_tol=1e-18)


def _name_error(name, part) -> str:
    proposed = '' if name is None else str(name)
    message = feature_name_message(
        names_in_use(part), proposed, allow_blank=True)
    if message:
        return message
    text = proposed.strip()
    if not text:
        return ''
    if not text.isidentifier() or keyword.iskeyword(text):
        return INVALID_FEATURE_NAME
    if text == 'part':
        return RESERVED_FEATURE_NAME
    return ''


def validate_knit_input(
    *,
    ticked=(),
    solid: bool = False,
    tol_text: str = '',
    name: str = '',
    length_unit: str = 'mm',
    part=None,
) -> tuple[Optional[KnitSpec], str, str]:
    """``(spec, error, field)``. ``field`` is surfaces / tolerance / name."""
    unit = length_unit or 'mm'
    surfaces = _ordered_surfaces(ticked, part)
    if len(surfaces) < 2:
        return None, PICK_TWO, 'surfaces'
    value, tol_error = parse_tolerance_text(tol_text, length_unit=unit)
    if tol_error:
        return None, tol_error, 'tolerance'
    name_error = _name_error(name, part)
    if name_error:
        return None, name_error, 'name'
    feature_name = str(name or '').strip() or None
    emit_tol = not _omit_tol(value, unit, tol_text)
    return KnitSpec(
        surfaces=surfaces,
        length_unit=unit,
        solid=bool(solid),
        tol=value,
        emit_tol=emit_tol,
        name=feature_name,
    ), '', ''


def _quantity(value: float, length_unit: str):
    from kenforma.units import cm, inch, meter, mm
    token = length_unit_label(length_unit)
    unit = {'mm': mm, 'inch': inch, 'cm': cm, 'meter': meter}.get(token, mm)
    return float(value) * unit


def _format_magnitude(value) -> str:
    number = float(value)
    if not math.isfinite(number):
        return repr(number)
    if number.is_integer():
        return str(int(number))
    text = repr(number)
    if text.endswith('.0'):
        return text[:-2]
    return text


def open_edges_clause(surfaces) -> str:
    """Which surfaces still have open edges (typist copy).

    Two names use "A and B". Three or more use a serial comma and
    "and" before the last name.
    """
    names = [str(item).strip() for item in (surfaces or ()) if str(item).strip()]
    if not names:
        return ' Open edges remain.'
    if len(names) == 1:
        return f' Open edges remain on {names[0]}.'
    if len(names) == 2:
        return f' Open edges remain between {names[0]} and {names[1]}.'
    head = ', '.join(names[:-1])
    return f' Open edges remain between {head}, and {names[-1]}.'


def present_knit_refusal(
    message: str,
    spec: Optional[KnitSpec] = None,
    pair=None,
) -> str:
    """Kernel sentence plus the Make solid / open-edge typist copy."""
    text = (message or '').strip()
    if not text:
        return text
    if 'knit(solid=True) needs a closed shell' in text:
        if 'Make solid' not in text:
            return text + MAKE_SOLID_REMEDY
        return text
    if ': knit gap ' in text:
        names = pair if pair else (
            spec.surfaces if spec is not None else ())
        extra = open_edges_clause(names)
        if extra and extra not in text:
            return text + extra
        return text
    return text


def _knit_tol_mm(spec: Optional[KnitSpec]) -> float:
    from kenforma.part.surfaces import DEFAULT_KNIT_TOLERANCE_MM

    if spec is None or not spec.emit_tol or spec.tol is None:
        return float(DEFAULT_KNIT_TOLERANCE_MM)
    unit = length_unit_label(spec.length_unit or 'mm')
    factor = _SI_PER_UNIT.get(unit, 0.001)
    return float(spec.tol) * (factor / 0.001)


def _gap_pair_names(evaluator, spec: Optional[KnitSpec]) -> tuple[str, ...]:
    """The nearby pair the kernel gap check found, else the ticked names."""
    names = [
        str(item).strip()
        for item in (spec.surfaces if spec is not None else ())
        if str(item).strip()
    ]
    if len(names) <= 2:
        return tuple(names)
    cache = getattr(evaluator, '_surface_bodies', None) or {}
    try:
        from kenforma.export._step.surfaces import _unsewn_gap_mm
    except Exception:
        return tuple(names)
    tol_mm = _knit_tol_mm(spec)
    worst = None
    pair = None
    for i, left in enumerate(names):
        shape_left = cache.get(left)
        if shape_left is None:
            continue
        for right in names[i + 1:]:
            shape_right = cache.get(right)
            if shape_right is None:
                continue
            gap = _unsewn_gap_mm([shape_left, shape_right], tol_mm)
            if gap is None:
                continue
            if worst is None or gap > worst:
                worst = gap
                pair = (left, right)
    return pair or tuple(names)


def _last_live_name(part) -> str:
    for feature in reversed(tuple(_iter_live_features(part))):
        name = str(getattr(feature, 'name', '') or '')
        if name:
            return name
    return ''


def _next_knit_name(part, requested: Optional[str] = None) -> str:
    if requested:
        return requested
    used = {
        str(getattr(feature, 'name', '') or '')
        for feature in getattr(part, 'features', ()) or ()
    }
    index = 1
    while f'Knit{index}' in used:
        index += 1
    return f'Knit{index}'


def _knit_node_for_spec(part, spec: KnitSpec):
    from kenforma.part import FeatureNode
    from kenforma.part.surfaces import (
        BODY_KIND_SOLID, BODY_KIND_SURFACE, DEFAULT_KNIT_TOLERANCE_SI,
    )

    if spec.emit_tol and spec.tol is not None:
        tol_si = _knit_tol_mm(spec) * 1e-3
    else:
        tol_si = DEFAULT_KNIT_TOLERANCE_SI
    solid = bool(spec.solid)
    return FeatureNode(
        name=_next_knit_name(part, spec.name),
        kind='knit',
        params={
            'surfaces': list(spec.surfaces),
            'solid': solid,
            'tolerance_si': float(tol_si),
            'body_kind': BODY_KIND_SOLID if solid else BODY_KIND_SURFACE,
        },
    )


@contextlib.contextmanager
def _checkpoints_off():
    """Checkpoints off for the block; the env is restored after it."""
    present = CHECKPOINT_ENV in os.environ
    previous = os.environ.get(CHECKPOINT_ENV)
    os.environ[CHECKPOINT_ENV] = '0'
    try:
        yield
    finally:
        if present:
            os.environ[CHECKPOINT_ENV] = previous
        else:
            os.environ.pop(CHECKPOINT_ENV, None)


def preflight_knit(part, spec: KnitSpec) -> str:
    """OCC-evaluate the pending knit. Empty when it builds.

    Upstream bodies are evaluated with ``use_cache=True`` (checkpoints
    on); only the pending knit is built fresh. A cached-path refusal is
    re-confirmed with ``use_cache=False`` and checkpoints off before it
    is shown (L16: do not refuse on cached geometry). The live Part is
    not copied or mutated. Missing OpenCASCADE is not a refusal. Fail
    closed on a missing part or empty message.
    """
    if part is None or spec is None:
        return UNCHANGED
    return _occ_evaluate_pending(part, spec)


def _occ_evaluate_pending(part, spec: Optional[KnitSpec] = None) -> str:
    """Cached-upstream check; refusals re-confirmed on clean geometry."""
    message = _knit_check(part, spec, use_cache=True)
    if not message:
        return ''
    with _checkpoints_off():
        return _knit_check(part, spec, use_cache=False)


def _knit_check(part, spec: Optional[KnitSpec], *, use_cache: bool) -> str:
    """One evaluate of upstream bodies, then a fresh knit-only build."""
    try:
        from kenforma.export.step import (
            ExportUnavailableError,
            FeatureBuildError,
            FeatureEvaluator,
        )
        from kenforma.export._step.surfaces import build_knit
    except ImportError:
        return ''
    evaluator = FeatureEvaluator(part, posed=False)
    last = _last_live_name(part)
    try:
        if last:
            compound, solids = evaluator.evaluate(
                use_cache=use_cache, stop_after=last)
        else:
            compound, solids = evaluator.evaluate(use_cache=use_cache)
    except ExportUnavailableError:
        return ''
    except FeatureBuildError as exc:
        pair = _gap_pair_names(evaluator, spec)
        return present_knit_refusal(
            str(exc).strip() or UNCHANGED, spec, pair=pair)
    if spec is None:
        return UNCHANGED
    current = None
    if solids:
        current = solids[-1]
    elif compound is not None:
        current = compound
    node = _knit_node_for_spec(part, spec)
    try:
        build_knit(evaluator, node, dict(node.params or {}), current)
    except FeatureBuildError as exc:
        pair = _gap_pair_names(evaluator, spec)
        return present_knit_refusal(
            str(exc).strip() or UNCHANGED, spec, pair=pair)
    return ''


def _rebuild_message(outcome) -> str:
    """Kernel / FeatureBuildError text once. Generic line only when empty."""
    text = str(getattr(outcome, 'message', '') or '').strip()
    return text or UNCHANGED


def emit_knit_call(
    spec: KnitSpec, *, host: str = 'part', length_unit: str = '',
) -> str:
    """One ``part.knit([...], solid=, tol=, name=)`` statement.

    ``solid=`` / ``tol=`` / ``name=`` are omitted when unset. ``tol`` is
    omitted at the API default.
    """
    names = ', '.join(repr(name) for name in spec.surfaces)
    args = [f'[{names}]']
    if spec.solid:
        args.append('solid=True')
    if spec.emit_tol:
        unit = (length_unit or spec.length_unit or 'mm').strip() or 'mm'
        args.append(f'tol={_format_magnitude(spec.tol)} * {unit}')
    if spec.name:
        args.append(f'name={spec.name!r}')
    return f'{host}.knit({", ".join(args)})'


def _is_export_show_call(call) -> bool:
    func = call.func
    if isinstance(func, ast.Name) and func.id in EXPORT_SHOW_FUNCS:
        return True
    if isinstance(func, ast.Attribute):
        if func.attr in EXPORT_SHOW_ATTRS or func.attr in EXPORT_SHOW_FUNCS:
            return True
    return False


def _statement_call(node):
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        return node.value
    if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
        return node.value
    return None


def _call_name_kw(call) -> Optional[str]:
    for kw in call.keywords:
        if kw.arg != 'name':
            continue
        val = kw.value
        if isinstance(val, ast.Constant) and isinstance(val.value, str):
            return val.value
        return None
    return None


def _defining_end_line(tree, owner: str, feature_name: str) -> int:
    """1-based end line of the module-scope call that names ``feature_name``."""
    last = 0
    for node in getattr(tree, 'body', ()) or ():
        call = _statement_call(node)
        if call is None:
            continue
        func = call.func
        if not (isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == owner):
            continue
        if _call_name_kw(call) == feature_name:
            last = max(last, node.end_lineno or node.lineno)
    return last


def _first_export_show_after(tree, after_line: int) -> int:
    for node in getattr(tree, 'body', ()) or ():
        call = _statement_call(node)
        if call is None or not _is_export_show_call(call):
            continue
        lineno = int(node.lineno or 0)
        if lineno > after_line:
            return lineno
    return 0


def _insert_after_line(tree, owner: str, surfaces: tuple[str, ...]) -> int:
    """After the last ticked surface, or before export/show, whichever is later."""
    after_surface = 0
    for name in surfaces:
        after_surface = max(
            after_surface, _defining_end_line(tree, owner, name))
    export_line = _first_export_show_after(tree, after_surface)
    if export_line:
        return export_line - 1
    if after_surface:
        return after_surface
    return _last_part_line(tree, owner)


def apply_knit(
    source: str, spec: KnitSpec, *, part=None,
) -> 'SourceEdit | Refusal':
    """Insert one ``part.knit`` call after the last ticked surface."""
    original = source
    if spec is None or len(spec.surfaces) < 2:
        return Refusal(PICK_TWO)
    clash = _name_error(spec.name or '', part)
    if clash:
        return Refusal(clash)
    pre = preflight_knit(part, spec)
    if pre:
        return Refusal(pre)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree) or 'part'
    unit = spec.length_unit or document_length_unit(original, part)
    unit_expr = _canonical_length_name(unit)
    text = original
    if spec.emit_tol:
        bound = ensure_unit_import(text, unit_expr)
        if isinstance(bound, Refusal):
            return bound
        text, unit_expr = bound
        tree = _parse(text)
        if isinstance(tree, Refusal):
            return tree
    call = emit_knit_call(spec, host=owner, length_unit=unit_expr)
    after = _insert_after_line(tree, owner, spec.surfaces)
    lines = text.split('\n')
    if after <= 0:
        after = len(lines)
    new = [call]
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    result = '\n'.join(out)
    if source.endswith('\n') and not result.endswith('\n'):
        result += '\n'
    elif text.endswith('\n') and not result.endswith('\n'):
        result += '\n'
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary='Knit Surfaces',
        base=original,
    )


def apply_knit_to_window(window, spec: KnitSpec) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_knit(source, spec, part=part)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        if not ok:
            refused = Refusal(UNCHANGED)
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
            restored = try_roll_back_edit(
                window, source, edit.text,
                prior_dirty=prior_dirty, rebuild=True)
            if not restored:
                refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
                show_kept_edit(window, refused)
                return refused
        refused = Refusal(_rebuild_message(outcome))
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_knit_surfaces(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_knit_dialog import open_knit_dialog
        open_knit_dialog(window)
    return _run


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ALREADY_KNIT',
    'ASSEMBLY_REFUSAL',
    'BAD_TOL',
    'CHECKING',
    'INVALID_FEATURE_NAME',
    'KEY_KNIT',
    'KNIT_KEYWORDS',
    'KnitSpec',
    'MAKE_SOLID_REMEDY',
    'NEED_SURFACES',
    'PICK_TWO',
    'RESERVED_FEATURE_NAME',
    'SOLID_TIP',
    'TITLE_KNIT',
    'UNCHANGED',
    'already_knit_line',
    'apply_knit',
    'apply_knit_to_window',
    'bad_tol_message',
    'bind_knit_surfaces',
    'echo_tolerance_text',
    'emit_knit_call',
    'hidden_already_knit_count',
    'knit_command_enabled',
    'knit_disabled_reason',
    'length_unit_label',
    'list_surface_bodies',
    'open_edges_clause',
    'parse_tolerance_text',
    'preflight_knit',
    'present_knit_refusal',
    'seed_tolerance_text',
    'validate_knit_input',
)
