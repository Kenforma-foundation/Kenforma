"""
kenforma.ui.product_replace_components
======================================
Ctrl+K Replace Components… — source adapter. No Qt.

Swaps the string path on one ``Assembly.insert`` call, or on every
insert of the same part file when All instances is on. Preview never
mutates the live assembly. Preflight rebuilds the edited source
(cache off) so a missing mate face refuses before any write. OK is
one undo step.
"""

from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass
from pathlib import Path

from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.insert_part import is_assembly_source, is_part_source
from kenforma.ui.picking import Refusal
from kenforma.ui.product_delete_component import (
    current_assembly,
    instance_row_label,
    instance_source_name,
)
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui import rebuild_after_edit as _rebuild
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse
from kenforma.ui.source_undo import apply_replace_spans


KEY = 'replace_components'
KEY_REPLACE_COMPONENTS = KEY
TITLE = 'Replace Components\u2026'
KEYWORDS = (
    'replace components', 'replace component', 'swap component',
    'replace part', 'swap part',
)
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Replace the selected component in the file (one undo step).'
OBJECT_NAME = 'replaceComponentsDialog'
_ZWSP = '\u200b'
_FACE_RE = re.compile(r"PartInstance\.face\('([^']+)'\)")
_INSERT_ERR_RE = re.compile(
    r'Assembly\.insert:\s*(.+)$', re.S)
_EXEC_PREFIX = 'Execution error: '

NEED_RUN = 'Run the assembly first (F5), then reopen Replace Components\u2026'
ASSEMBLY_ONLY = (
    'Replace Components works on an assembly. Open an assembly document first.'
)
UNSAVED = 'Save the assembly first, then reopen Replace Components\u2026'
NO_COMPONENTS = (
    'This assembly has no components. Insert a part, then reopen '
    'Replace Components\u2026'
)
NEED_COMPONENT = 'Choose a component to replace.'
UNKNOWN_COMPONENT = (
    'This assembly has no component named {name}. Choose one from the list.'
)
NEED_PATH = 'Choose a part file to replace it with.'
NOT_KENFORMA = '{path} is not a .kenforma part. Choose a .kenforma file.'
NO_FILE = '{path} was not found. Choose a part next to the assembly.'
SELF_FILE = (
    '{path} is this assembly. Choose a part file, not the assembly itself.'
)
OUTSIDE = (
    '{path} is outside the assembly folder. Choose a part next to the '
    'assembly, or in a folder under it.'
)
IS_ASSEMBLY = (
    '{path} is an assembly. Choose a part file, not an assembly.'
)
NOT_A_PART = (
    '{path} is not a part. Choose a .kenforma file that builds a Part.'
)
SAME_FILE = '{name} already uses {path}.'
NO_LINE = (
    '{name} has no insert line with a file path in this script. Edit the '
    'insert in the editor, then reopen Replace Components\u2026'
)
SHARED_LINE = (
    '{name} shares its insert line with {others}. Tick All instances, or '
    'edit that line in the editor.'
)
MISSING_FACE = (
    '{name} mates {face}, and {path} has no face of that name. Choose a '
    'part that has that face, or change the mate first.'
)
MISSING_FACE_ALL = (
    'A mated face {face} is missing on {path}. Choose a part that has '
    'every mated face, or change those mates first.'
)
NOT_SETTLED = (
    'With {path} the mate {mate} did not settle. Choose a part that fits, '
    'or change that mate first.'
)
NOT_BUILT = (
    'With {path} the assembly did not rebuild ({error}). Choose another '
    'part, or fix that file first.'
)
LOST_COMPONENT = (
    'With {path} the component {name} is gone. Choose another part.'
)
NOT_WRITTEN = (
    'The component was not replaced: {error}. Nothing was written. '
    'Close this dialog, then reopen Replace Components\u2026'
)
UNCHANGED = (
    'The component was not replaced: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Replace Components\u2026'
)
REPLACED = 'Replaced {names} with {path}.'


@dataclass(frozen=True)
class InsertSite:
    """One ``.insert(path_literal, ...)`` in the assembly script."""

    path: str
    name: str
    in_loop: bool
    start: int
    end: int


@dataclass(frozen=True)
class ReplaceSpec:
    """What the form confirmed. The window writes this, or nothing."""

    component: str
    all_instances: bool
    new_path: str
    old_path: str
    components: tuple
    spans: tuple


def strip_zwsp(text: str) -> str:
    return (text or '').replace(_ZWSP, '')


def _refuse(message: str) -> Refusal:
    return Refusal(strip_zwsp((message or '').strip()))


def not_written_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return NOT_WRITTEN.format(error=text.rstrip('.'))


def unchanged_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return UNCHANGED.format(error=text.rstrip('.'))


def replace_components_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_RUN
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if not getattr(window, '_file_path', None):
        return UNSAVED
    assembly = current_assembly(window)
    instances = list(getattr(assembly, 'instances', ()) or ())
    if not instances:
        return NO_COMPONENTS
    return ''


def replace_components_command_enabled(window) -> bool:
    return not replace_components_disabled_reason(window)


def _offset(source: str, lineno: int, col: int) -> int:
    lines = source.splitlines(keepends=True)
    if lineno < 1 or lineno > len(lines):
        return 0
    return sum(len(line) for line in lines[:lineno - 1]) + col


def insert_sites(source: str) -> tuple[InsertSite, ...]:
    """Literal ``.insert('path', ...)`` sites, left to right."""
    tree = _parse(source or '')
    if isinstance(tree, Refusal) or tree is None:
        return ()
    found: list[InsertSite] = []

    def visit(node, in_loop: bool) -> None:
        looped = in_loop or isinstance(
            node, (ast.For, ast.AsyncFor, ast.While))
        if isinstance(node, ast.Call):
            func = node.func
            if (isinstance(func, ast.Attribute)
                    and func.attr == 'insert'
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                lit = node.args[0]
                named = ''
                for kw in node.keywords:
                    if kw.arg == 'name' and isinstance(kw.value, ast.Constant) \
                            and isinstance(kw.value.value, str):
                        named = kw.value.value
                        break
                start = _offset(
                    source, int(lit.lineno), int(lit.col_offset))
                end = _offset(
                    source, int(lit.end_lineno or lit.lineno),
                    int(lit.end_col_offset
                        if lit.end_col_offset is not None
                        else lit.col_offset + len(repr(lit.value))))
                found.append(InsertSite(
                    path=str(lit.value), name=named, in_loop=looped,
                    start=start, end=end))
        for child in ast.iter_child_nodes(node):
            visit(child, looped)

    visit(tree, False)
    found.sort(key=lambda s: (s.start, s.end))
    return tuple(found)


def instance_rows(window) -> tuple[tuple[str, str], ...]:
    """``(label, instance_name)`` in insert order."""
    assembly = current_assembly(window)
    if assembly is None:
        return ()
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    for inst in getattr(assembly, 'instances', ()) or ():
        name = str(getattr(inst, 'name', '') or '').strip()
        if name and name not in seen:
            rows.append((instance_row_label(inst), name))
            seen.add(name)
    return tuple(rows)


def _instance_by_name(assembly, name: str):
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return None
    for inst in getattr(assembly, 'instances', ()) or ():
        if str(getattr(inst, 'name', '') or '').strip() == wanted:
            return inst
    return None


def _entity_instance(entity) -> str:
    inst = getattr(entity, 'instance', None)
    if inst is None:
        inst = entity
    return str(getattr(inst, 'name', '') or '').strip()


def _entity_label(entity) -> str:
    name = str(getattr(entity, 'name', '') or '').strip()
    inst = _entity_instance(entity)
    if type(entity).__name__ == 'AxisRef':
        shown = f'{name} axis' if name else 'axis'
    else:
        shown = name
    if inst:
        return f'{shown} on {inst}' if shown else inst
    return shown


def _mate_name(mate) -> str:
    return str(getattr(mate, 'name', '') or '').strip()


def mates_for(assembly, names) -> tuple:
    wanted = {str(n or '').strip() for n in names if n}
    if assembly is None or not wanted:
        return ()
    found = []
    for mate in getattr(assembly, 'mates', ()) or ():
        left = _entity_instance(getattr(mate, 'entity_a', None))
        right = _entity_instance(getattr(mate, 'entity_b', None))
        if left in wanted or right in wanted:
            found.append(mate)
    return tuple(found)


def mate_line(mate, names=None) -> str:
    """``stack: Slab.bottom on top`` or both sides when *names* is many."""
    label = _mate_name(mate) or 'mate'
    wanted = {str(n or '').strip() for n in (names or ()) if n}
    parts = []
    for entity in (getattr(mate, 'entity_a', None),
                   getattr(mate, 'entity_b', None)):
        if entity is None:
            continue
        inst = _entity_instance(entity)
        if wanted and inst not in wanted:
            continue
        parts.append(_entity_label(entity))
    if not parts:
        for entity in (getattr(mate, 'entity_a', None),
                       getattr(mate, 'entity_b', None)):
            if entity is not None:
                parts.append(_entity_label(entity))
    if not parts:
        return label
    return f'{label}: {", ".join(parts)}'


def seed_component(window) -> str:
    rows = instance_rows(window)
    names = [name for _label, name in rows]
    if not names:
        return ''
    try:
        items = list(getattr(window, 'selection', ()) or ())
    except TypeError:
        items = []
    for item in items:
        if not isinstance(item, (tuple, list)) or len(item) < 2:
            continue
        inst = str(item[0] or '').strip()
        if inst in names:
            return inst
    return names[0]


def _norm_path(path: str) -> str:
    return str(path or '').strip().replace('\\', '/')


def _folder_of(folder) -> Path | None:
    if folder is None:
        return None
    try:
        return Path(folder)
    except TypeError:
        return None


def _sites_for_component(sites, assembly, component: str):
    inst = _instance_by_name(assembly, component)
    old_path = ''
    if inst is not None:
        old_path = instance_source_name(inst)
        if not old_path:
            src = getattr(inst, 'source_path', None)
            old_path = Path(str(src)).name if src else ''
    named = [s for s in sites if s.name == component]
    if named:
        return named, named[0].path
    if not old_path:
        return (), ''
    same = [s for s in sites if Path(s.path).name == Path(old_path).name
            or s.path == old_path]
    looped = [s for s in same if s.in_loop]
    chosen = looped or same
    return chosen, (chosen[0].path if chosen else old_path)


def _components_of_path(assembly, old_path: str) -> tuple:
    wanted = Path(old_path).name
    names = []
    for inst in getattr(assembly, 'instances', ()) or ():
        name = str(getattr(inst, 'name', '') or '').strip()
        src = instance_source_name(inst) or Path(
            str(getattr(inst, 'source_path', '') or '')).name
        if name and (src == wanted or src == old_path
                     or Path(src).name == wanted):
            names.append(name)
    return tuple(names)


def validate_replace(
        source, assembly, folder, component, all_instances, path,
        file_path=None) -> tuple:
    """``(spec, error)``. ``error`` is empty when the spec is ready."""
    component = str(component or '').strip()
    if not component:
        return None, NEED_COMPONENT
    if assembly is None:
        return None, NEED_RUN
    names = [str(getattr(inst, 'name', '') or '').strip()
             for inst in getattr(assembly, 'instances', ()) or ()]
    names = [n for n in names if n]
    if component not in names:
        return None, UNKNOWN_COMPONENT.format(name=component)
    if folder is None:
        return None, UNSAVED
    new_path = _norm_path(path)
    if not new_path:
        return None, NEED_PATH
    if not new_path.lower().endswith('.kenforma'):
        return None, NOT_KENFORMA.format(path=new_path)
    base = _folder_of(folder)
    if base is None:
        return None, UNSAVED
    try:
        base = base.resolve()
    except OSError:
        return None, UNSAVED
    candidate = Path(new_path)
    target = (base / candidate).resolve() if not candidate.is_absolute() \
        else candidate.resolve()
    self_path = file_path
    if self_path is not None:
        try:
            self_res = Path(self_path).resolve()
        except OSError:
            self_res = Path(str(self_path))
        if target == self_res or Path(new_path).name == Path(str(self_path)).name \
                and target.parent == self_res.parent:
            return None, SELF_FILE.format(path=new_path)
    if not target.is_file():
        return None, NO_FILE.format(path=new_path)
    try:
        target.relative_to(base)
    except ValueError:
        return None, OUTSIDE.format(path=new_path)
    try:
        text = target.read_text(encoding='utf-8')
    except OSError:
        return None, NO_FILE.format(path=new_path)
    if is_assembly_source(text):
        return None, IS_ASSEMBLY.format(path=new_path)
    if not is_part_source(text):
        return None, NOT_A_PART.format(path=new_path)
    sites = insert_sites(source or '')
    matched, old_path = _sites_for_component(sites, assembly, component)
    if not matched:
        return None, NO_LINE.format(name=component)
    old_path = old_path or matched[0].path
    if Path(new_path).name == Path(old_path).name and _norm_path(new_path) == \
            _norm_path(old_path):
        return None, SAME_FILE.format(name=component, path=new_path)
    if Path(new_path).as_posix() == Path(old_path).as_posix():
        return None, SAME_FILE.format(name=component, path=new_path)
    group = _components_of_path(assembly, old_path)
    if not group:
        group = (component,)
    shared = any(s.in_loop for s in matched) or (
        not all_instances and any(s.in_loop for s in sites
                                  if s.path == matched[0].path
                                  or Path(s.path).name == Path(old_path).name))
    if not all_instances and shared:
        others = [n for n in group if n != component]
        return None, SHARED_LINE.format(
            name=component, others=', '.join(others))
    if all_instances:
        path_key = Path(old_path).name
        spans = tuple(
            (s.start, s.end) for s in sites
            if Path(s.path).name == path_key or s.path == old_path)
        components = group
    else:
        spans = tuple((s.start, s.end) for s in matched)
        components = (component,)
        if Path(new_path).name == Path(old_path).name \
                and _norm_path(new_path) == _norm_path(old_path):
            return None, SAME_FILE.format(name=component, path=new_path)
    if Path(new_path).name == Path(old_path).name and new_path == old_path:
        return None, SAME_FILE.format(name=component, path=new_path)
    # Same relative path as the current insert.
    if any(_norm_path(source[s.start:s.end].strip('\'"')) == new_path
           for s in matched if not all_instances):
        return None, SAME_FILE.format(name=component, path=new_path)
    if all_instances and group and all(
            Path(instance_source_name(_instance_by_name(assembly, n)) or '')
            .name == Path(new_path).name for n in group):
        return None, SAME_FILE.format(name=component, path=new_path)
    spec = ReplaceSpec(
        component=component, all_instances=bool(all_instances),
        new_path=new_path, old_path=old_path if '/' in old_path else old_path,
        components=components, spans=spans)
    return spec, ''


def plan_replace(source: str, spec: ReplaceSpec) -> 'SourceEdit | Refusal':
    """Swap each span's path literal, keeping the original quotes."""
    if spec is None or not spec.spans:
        return _refuse(NO_LINE.format(name=getattr(spec, 'component', '')))
    pieces: list[str] = []
    last = 0
    for start, end in spec.spans:
        chunk = source[start:end]
        inner = chunk.strip('\'"')
        if inner != spec.old_path and spec.old_path not in chunk:
            return _refuse(not_written_message('the insert line changed'))
        quote = chunk[0] if chunk[:1] in '\'"' else "'"
        pieces.append(source[last:start])
        pieces.append(f'{quote}{spec.new_path}{quote}')
        last = end
    text = ''.join(pieces) + source[last:]
    call_line = source[:spec.spans[0][0]].count('\n') + 1
    names = ', '.join(spec.components) if spec.all_instances \
        else spec.component
    return SourceEdit(
        text=text, call_line=call_line,
        summary=REPLACED.format(names=names, path=spec.new_path),
        base=source)


def plain_build_error(kernel: str, spec: ReplaceSpec) -> str:
    """Kernel traceback → one plain sentence."""
    text = str(kernel or '').strip()
    if text.startswith(_EXEC_PREFIX):
        text = text[len(_EXEC_PREFIX):].strip()
    face_m = _FACE_RE.search(str(kernel or ''))
    if face_m and 'no face of that name' in (kernel or ''):
        face = face_m.group(1)
        if spec.all_instances:
            return MISSING_FACE_ALL.format(face=face, path=spec.new_path)
        return MISSING_FACE.format(
            name=spec.component, face=face, path=spec.new_path)
    insert_m = _INSERT_ERR_RE.search(text)
    if insert_m:
        return NOT_BUILT.format(
            path=spec.new_path, error=insert_m.group(1).strip().rstrip('.'))
    if text:
        return NOT_BUILT.format(path=spec.new_path, error=text.split('\n')[0])
    return NOT_BUILT.format(path=spec.new_path, error='rebuild failed')


def check_result(result, spec: ReplaceSpec) -> str:
    """Empty when the edited assembly kept the components and settled."""
    if result is None:
        return f'With {spec.new_path} the assembly did not rebuild.'
    if not getattr(result, 'success', False):
        error = ''
        for item in list(getattr(result, 'errors', None) or ()):
            error = str(item).strip()
            if error:
                break
        return plain_build_error(error or 'rebuild failed', spec)
    assembly = getattr(result, 'assembly', None)
    if assembly is None:
        return f'With {spec.new_path} the assembly did not rebuild.'
    live = {str(getattr(inst, 'name', '') or '').strip()
            for inst in getattr(assembly, 'instances', ()) or ()}
    for name in spec.components:
        if name not in live:
            return LOST_COMPONENT.format(path=spec.new_path, name=name)
    residuals = {}
    fn = getattr(assembly, 'mate_residuals', None)
    if callable(fn):
        try:
            residuals = dict(fn() or {})
        except Exception:
            residuals = {}
    for mate, value in residuals.items():
        try:
            if abs(float(value)) > 1e-6:
                return NOT_SETTLED.format(path=spec.new_path, mate=mate)
        except (TypeError, ValueError):
            return NOT_SETTLED.format(path=spec.new_path, mate=mate)
    return ''


def _file_path_of(window) -> str:
    path = getattr(window, '_file_path', None)
    if path is None:
        return '<unsaved>'
    return str(path)


def _write_edit(window, source: str, edit: SourceEdit) -> bool:
    replace_fn = getattr(window, '_replace_feature_source', None)
    if callable(replace_fn):
        return bool(replace_fn(edit.text, label=edit.summary))
    editor = getattr(window, '_editor', None)
    writer = getattr(editor, 'replace_spans', None)
    if callable(writer):
        span = replacement_span(source, edit.text)
        if span is None:
            return True
        stack = getattr(window, '_feature_source_undo', lambda: None)()
        apply_replace_spans(
            writer, [span], label=edit.summary, source_undo=stack)
        return True
    if editor is not None and hasattr(editor, 'setText'):
        editor.setText(edit.text)
        return True
    return False


def _verify_edited_source(
    text: str, *, file_path: str = '<unsaved>', use_cache: bool = False,
):
    from kenforma.runner import KenformaRunner

    keys = (CHECKPOINT_ENV, NO_CACHE_ENV)
    present = {key: key in os.environ for key in keys}
    previous = {key: os.environ.get(key) for key in keys}
    try:
        if not use_cache:
            os.environ[CHECKPOINT_ENV] = '0'
            os.environ[NO_CACHE_ENV] = '1'
        runner = KenformaRunner()
        path = file_path or '<unsaved>'
        if path != '<unsaved>':
            return runner.run(path, source=text)
        return runner.run_source(text, path)
    finally:
        for key in keys:
            if present[key]:
                os.environ[key] = previous[key]
            else:
                os.environ.pop(key, None)


def _first_error(result) -> str:
    for item in list(getattr(result, 'errors', None) or ()):
        text = str(item).strip() if item is not None else ''
        if text:
            return text
    return ''


def _roll_back(window, source, edit, prior_dirty, message, *,
               kept_message=None):
    restored = try_roll_back_edit(
        window, source, edit.text,
        prior_dirty=prior_dirty, rebuild=True)
    if not restored:
        refused = Refusal(ROLLBACK_EDIT_KEPT, kept_message or message)
        show_kept_edit(window, refused)
        return refused
    refused = _refuse(message)
    _show_window_error(window, refused)
    return refused


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


def _show_window_ok(window, text: str) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_message', None)
    if callable(show):
        show(text)


def _paths_match(assembly, spec: ReplaceSpec) -> bool:
    wanted = Path(spec.new_path).name
    for name in spec.components:
        inst = _instance_by_name(assembly, name)
        if inst is None:
            return False
        src = instance_source_name(inst) or Path(
            str(getattr(inst, 'source_path', '') or '')).name
        if Path(src).name != wanted:
            return False
    return True


def preflight_replace(source, spec: ReplaceSpec, folder, file_path=None) -> str:
    """Empty when the edited assembly builds, settles, and keeps names."""
    if spec is None:
        return NEED_COMPONENT
    edit = plan_replace(source or '', spec)
    if isinstance(edit, Refusal):
        return str(edit)
    path = str(file_path or '') or str(Path(folder) / 'assembly.kenforma')
    try:
        result = _verify_edited_source(
            edit.text, file_path=path, use_cache=False)
    except Exception as exc:
        return plain_build_error(f'{type(exc).__name__}: {exc}', spec)
    return check_result(result, spec)


def apply_replace_components_to_window(window, spec: ReplaceSpec):
    """One write, seam rebuild, then a cache-off verify re-run."""
    reason = replace_components_disabled_reason(window)
    if reason:
        refused = _refuse(reason)
        _show_window_error(window, refused)
        return refused
    if spec is None:
        refused = _refuse(NEED_COMPONENT)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    assembly = current_assembly(window)
    folder = None
    file_path = getattr(window, '_file_path', None)
    if file_path is not None:
        folder = Path(file_path).resolve().parent
    live, err = validate_replace(
        source, assembly, folder, spec.component, spec.all_instances,
        spec.new_path, file_path)
    if err:
        msg = not_written_message(err) if 'already uses' in err else err
        refused = _refuse(msg)
        _show_window_error(window, refused)
        return refused
    edit = plan_replace(source, live or spec)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    refusal = preflight_replace(source, live or spec, folder, file_path)
    if refusal:
        refused = _refuse(refusal)
        _show_window_error(window, refused)
        return refused
    prior_dirty = bool(getattr(window, '_dirty', False))
    wrote = _write_edit(window, source, edit)
    if not wrote:
        refused = _refuse(not_written_message('the editor rejected the write'))
        _show_window_error(window, refused)
        return refused
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = _rebuild.run_after_edit(window)
    if outcome.should_roll_back:
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(outcome.message),
            kept_message=outcome.message)
    try:
        verified = _verify_edited_source(
            edit.text, file_path=_file_path_of(window), use_cache=False)
    except Exception as exc:
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(f'{type(exc).__name__}: {exc}'))
    check = check_result(verified, live or spec)
    if check:
        return _roll_back(window, source, edit, prior_dirty, check)
    rebuilt = getattr(verified, 'assembly', None)
    if rebuilt is None:
        rebuilt = current_assembly(window)
    if not _paths_match(rebuilt, live or spec):
        return _roll_back(
            window, source, edit, prior_dirty,
            LOST_COMPONENT.format(
                path=spec.new_path, name=spec.component))
    _show_window_ok(window, edit.summary)
    return edit


def ready_note(spec: ReplaceSpec, assembly=None) -> str:
    """Informational line when OK is on."""
    names = spec.components
    old, new = spec.old_path, spec.new_path
    mates = mates_for(assembly, names)
    mate_names = [_mate_name(m) or 'mate' for m in mates]
    mate_names = [n for n in mate_names if n]
    n_mates = len(mates)
    arrow = f'{old} \u2192 {new}'
    if spec.all_instances and len(names) > 1:
        listed = ', '.join(names)
        who = f'{len(names)} components ({listed}): {arrow}. They keep their names, places'
        if n_mates:
            noun = 'mate' if n_mates == 1 else 'mates'
            who += (f' and their {n_mates} {noun} ({", ".join(mate_names)})')
        who += '. OK replaces them in the file (one undo step).'
        return who
    who = f'{spec.component}: {arrow}. It keeps its name'
    if n_mates:
        noun = 'mate' if n_mates == 1 else 'mates'
        who += f', place and its {n_mates} {noun} ({", ".join(mate_names)})'
    else:
        who += ' and place'
    who += '. OK replaces it in the file (one undo step).'
    return who


def bind_replace_components(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_replace_components_dialog import (
            open_replace_components_dialog)
        open_replace_components_dialog(window)

    return _run
