#!/usr/bin/env python3
"""GPU orbit sweep: render scale × boolean count, measure only.

Laptop QA runs this on a real card. The cloud box has no display-
attached GPU; ``--host-only`` (the default without ``--paint``)
compiles the castle SDF, truncates booleans, and prints the planned
matrix. It does not invent a laptop fps.

What is measured
----------------
Orbit GPU median ms via ``enable_gpu_timing('timer_query')`` — the
same clock as ``--suite dense-paint`` and ``--suite 1m-fps``.

Axes
----
* Render scale: 1.0, 0.75, 0.6, 0.5, 0.25. Forced for the timed
  orbit so the dense-part / 1M large-scene gates cannot pin the
  scale at 0.5.
* Boolean fraction, castle only: 100 %, 50 %, 25 %. The compiled
  ``sdf_scene`` keeps a prefix of ``sdf_subtract`` / ``sdf_union`` /
  ``sdf_intersect`` / ``sdf_smooth_union`` calls, then emits the
  def-use closure of every identifier those statements read
  (helper ``float d`` / ``float s``, seed vars, called ``_polyN``).
  Each cell is compile-checked; a failed program is skipped, not
  drawn. The 1M scene is one bracket SDF instanced a million
  times; truncating those few booleans is not a cost axis, so that
  column is ``n/a``.

Also recorded per cell: pixel count after scale, live boolean count
(ops that reach ``return``, after a def-use walk), ``pixels × live
bools``, shade-mask / shadows / AO, vsync / swap interval (read
back, or ``unknown``), ``MAX_STEPS``, GPU median / p95 / n, and
(when ``--steps`` and a GL context exist) ``step_count_stats``.
``orbit_fps`` is GPU-limited (``1000 / median gpu ms``), not
presented fps. ``--json`` is rewritten after every cell so a crash
still leaves results.

``--paint`` turns vsync off (``__GL_SYNC_TO_VBLANK=0`` and
``request_measurement_swap_interval`` / swap interval 0) before the
widget is shown. Existing CLI flags are unchanged.

This harness does not change shipping paint defaults. Overrides live
only on the viewport class for the duration of a cell.

Laptop (aduggleby), logged-in session::

    cd ~/kenforma && env -u QT_QPA_PLATFORM python tools/gpu_orbit_sweep.py \\
            --paint --width 1854 --height 1131 \\
            --timing timer_query --shadows off --ao off
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from kenforma.ui.gl.dense_paint import sdf_bool_op_count
from kenforma.ui.gl.large_scene import scaled_target_size
from kenforma.ui.gl.shaders import SHADE_AO, SHADE_SHADOW, SHADE_TRANSPARENT

# Same size as every card number of record (dense-paint / 1m-fps).
LAPTOP_VIEW_WIDTH = 1854
LAPTOP_VIEW_HEIGHT = 1131
LAPTOP_TIMING = 'timer_query'

RENDER_SCALES = (1.0, 0.75, 0.6, 0.5, 0.25)
BOOLEAN_FRACTIONS = (1.0, 0.5, 0.25)

CASTLE_PART = 'castle_dice_tower'
ONE_M_PART = 'bracket'
ONE_M_INSTANCES = 1_000_000

# Matches MAX_STEPS in kenforma/ui/gl/shaders.py.
RAYMARCH_MAX_STEPS = 256

#: Same nearest-rank rule as ``KenformaGLViewport._summarise``.
PERCENTILE_METHOD = 'nearest-rank'
PERCENTILE_METHOD_NOTE = (
    'sorted[round(q * (n - 1))] — KenformaGLViewport._summarise'
)
P95_MIN_FRAMES = 20

_IDENT_RE = re.compile(r'[A-Za-z_]\w*')
_ASSIGN_RE = re.compile(
    r'^\s*(?:(?:const|in|out|inout|uniform)\s+)*(?:float|vec[234]|int|mat[234])?\s*'
    r'([A-Za-z_]\w*)\s*=\s*(.+?);?\s*$'
)
_RETURN_RE = re.compile(
    r'^\s*return\s+([A-Za-z_]\w*|[0-9eE.+-]+)\s*;?'
)
_BOOL_CALL_RE = re.compile(
    r'sdf_(?:subtract|union|intersect|smooth_union)\s*\('
)
_FUNC_START_RE = re.compile(
    r'^\s*(?:float|vec[234]|void|int|mat[234])\s+([A-Za-z_]\w*)\s*\((.*)\)\s*\{?\s*$'
)
_CALL_RE = re.compile(r'([A-Za-z_]\w*)\s*\(')
_SWIZZLE_TAIL_RE = re.compile(r'\.[xyzwrgba]{1,4}\b')
_SCI_RE = re.compile(r'(?:\d+\.\d*|\.\d+|\d+)[eE][+-]?\d+')
_GLSL_SKIP = frozenset({
    'float', 'vec2', 'vec3', 'vec4', 'mat2', 'mat3', 'mat4', 'int', 'const',
    'in', 'out', 'inout', 'uniform', 'return', 'true', 'false', 'void',
    'if', 'else', 'for', 'while', 'break', 'continue',
})
_GLSL_BUILTIN_FUNCS = frozenset({
    'abs', 'min', 'max', 'sqrt', 'dot', 'length', 'normalize', 'cross',
    'clamp', 'mix', 'step', 'smoothstep', 'sign', 'floor', 'ceil', 'mod',
    'pow', 'exp', 'log', 'sin', 'cos', 'tan', 'asin', 'acos', 'atan',
    'fract', 'inversesqrt', 'radians', 'degrees',
})
_SDF_LIB_FALLBACK = frozenset({
    'sdf_box', 'sdf_box2d', 'sdf_sphere', 'sdf_cylinder', 'sdf_cylinder_z',
    'sdf_subtract', 'sdf_union', 'sdf_intersect', 'sdf_smooth_union',
    'sdf_intersect_sharp', 'sdf_round_intersect', 'sdf_chamfer_intersect',
    'sdf_torus', 'sdf_frustum', 'sdf_ellipse2d', 'sdf_ellipse_z',
    '_sdPolygonEdge',
})
UNKNOWN_SWAP_INTERVAL = 'unknown'
_SCENE_FUNCS = frozenset({'sdf_scene', 'sdf_scene_unposed'})


def laptop_sweep_argv(*, smoke: bool = False) -> list[str]:
    """Copy-paste argv for a logged-in aduggleby session."""
    argv = [
        '--paint',
        '--width', str(LAPTOP_VIEW_WIDTH),
        '--height', str(LAPTOP_VIEW_HEIGHT),
        '--timing', LAPTOP_TIMING,
        '--shadows', 'off',
        '--ao', 'off',
    ]
    if smoke:
        argv.append('--smoke')
    return argv


def laptop_sweep_command(*, smoke: bool = False) -> str:
    """The QA command. Shadows / AO off match the 2026-10-29 baseline."""
    flags = ' '.join(laptop_sweep_argv(smoke=smoke))
    return (
        'cd ~/kenforma && env -u QT_QPA_PLATFORM python '
        f'tools/gpu_orbit_sweep.py \\\n        {flags}'
    )


def count_sdf_booleans(glsl: str | None) -> int:
    """CSG boolean calls. Same names the dense-paint gate counts."""
    return sdf_bool_op_count(glsl)


def _strip_swizzles(expr: str) -> str:
    return _SWIZZLE_TAIL_RE.sub('', _SCI_RE.sub('0', expr))


def _expr_idents(expr: str) -> list[str]:
    """Variable identifiers an expression reads (not callees or types)."""
    seen: list[str] = []
    stripped = _strip_swizzles(expr)
    calls = set(_CALL_RE.findall(stripped))
    for tok in _IDENT_RE.findall(stripped):
        if tok in _GLSL_SKIP or tok in _GLSL_BUILTIN_FUNCS:
            continue
        if tok in calls or tok.startswith('sdf_') or tok.startswith('_sd'):
            continue
        if tok not in seen:
            seen.append(tok)
    return seen


def _line_calls(line: str) -> list[str]:
    seen: list[str] = []
    for tok in _CALL_RE.findall(_strip_swizzles(line)):
        if tok in _GLSL_SKIP or tok in _GLSL_BUILTIN_FUNCS:
            continue
        if tok not in seen:
            seen.append(tok)
    return seen


def _line_dest(line: str) -> str | None:
    if _RETURN_RE.match(line):
        return None
    am = _ASSIGN_RE.match(line)
    return None if am is None else am.group(1)


def _parse_params(param_src: str) -> list[str]:
    names: list[str] = []
    for part in str(param_src or '').split(','):
        part = part.strip()
        if not part:
            continue
        toks = part.split()
        if toks:
            names.append(toks[-1])
    return names


def parse_glsl_functions(glsl: str) -> list[dict]:
    """Top-level GLSL functions with line ranges and parameter names."""
    lines = str(glsl or '').splitlines()
    funcs: list[dict] = []
    current = None
    depth = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        opens = stripped.count('{')
        closes = stripped.count('}')
        if current is None:
            match = _FUNC_START_RE.match(line)
            if match is None:
                continue
            current = {
                'name': match.group(1),
                'start': i,
                'params': tuple(_parse_params(match.group(2))),
            }
            depth = opens - closes
            if depth <= 0 and opens:
                current['end'] = i
                funcs.append(current)
                current = None
            continue
        depth += opens - closes
        if depth <= 0:
            current['end'] = i
            funcs.append(current)
            current = None
    return funcs


def _function_of_line(functions: list[dict], index: int):
    for fn in functions:
        end = fn.get('end', fn['start'])
        if fn['start'] <= index <= end:
            return fn
    return None


def _scene_function(functions: list[dict]):
    for fn in functions:
        if fn['name'] in _SCENE_FUNCS:
            return fn
    return None


def reaching_def_line(lines: list[str], name: str, before: int,
                      start: int = 0) -> int | None:
    """Nearest assignment of ``name`` at or after ``start``, before ``before``."""
    for j in range(before - 1, start - 1, -1):
        if _line_dest(lines[j]) == name:
            return j
    return None


def def_use_line_closure(
        lines: list[str],
        seed: set[int],
        functions: list[dict],
) -> set[int]:
    """Every line that defines a name a kept statement reads.

    Called helpers are kept in full (their signature and body are the
    definition of that function). Locals those bodies read are then
    closed the same way, so ``float d`` / ``float s`` inside a
    ``_polyN`` stay with the ``_sdPolygonEdge`` calls that use them.
    """
    by_name = {fn['name']: fn for fn in functions}
    keep = set(seed)
    changed = True
    while changed:
        changed = False
        for i in list(keep):
            if i < 0 or i >= len(lines):
                continue
            fn = _function_of_line(functions, i)
            start = fn['start'] if fn else 0
            for name in _expr_idents(lines[i]):
                prev = reaching_def_line(lines, name, i, start)
                if prev is not None and prev not in keep:
                    keep.add(prev)
                    changed = True
            for name in _line_calls(lines[i]):
                callee = by_name.get(name)
                if callee is None:
                    continue
                # A signature looks like a call of its own name.
                if callee['start'] == i:
                    continue
                end = callee.get('end', callee['start'])
                for j in range(callee['start'], end + 1):
                    if j not in keep:
                        keep.add(j)
                        changed = True
    return keep


def sdf_library_function_names() -> set[str]:
    """Functions the fragment template already defines."""
    names = set(_SDF_LIB_FALLBACK)
    try:
        from kenforma.ui.gl import shaders
        src = getattr(shaders, '_FRAG_TEMPLATE', '') or ''
    except Exception:
        src = ''
    names.update(re.findall(
        r'^(?:float|vec[234]|void|int)\s+([A-Za-z_]\w*)\s*\(',
        src, re.M,
    ))
    return names


def undeclared_glsl_idents(glsl: str) -> list[str]:
    """Identifiers a statement uses that no reaching declaration provides.

    A parse check for C1503: every used name must be a parameter, a
    prior local, a function defined in this snippet, a GLSL builtin,
    or an SDF helper the fragment template already ships.
    """
    text = str(glsl or '')
    lines = text.splitlines()
    functions = parse_glsl_functions(text)
    lib = sdf_library_function_names() | _GLSL_BUILTIN_FUNCS | set(_GLSL_SKIP)
    lib.update(fn['name'] for fn in functions)
    missing: list[str] = []
    seen: set[str] = set()
    for fn in functions:
        declared = set(fn['params'])
        end = fn.get('end', fn['start'])
        for i in range(fn['start'], end + 1):
            line = lines[i]
            dest = _line_dest(line)
            uses = [tok for tok in _expr_idents(line) if tok != dest]
            for tok in uses:
                if tok in lib or tok in declared:
                    continue
                if tok not in seen:
                    missing.append(tok)
                    seen.add(tok)
            for tok in _line_calls(line):
                if tok in lib or tok in declared:
                    continue
                if tok not in seen:
                    missing.append(tok)
                    seen.add(tok)
            if dest:
                declared.add(dest)
    return missing


def check_truncated_glsl(glsl: str) -> str | None:
    """Error text when the body is not a closed def-use program."""
    missing = undeclared_glsl_idents(glsl)
    if not missing:
        return None
    shown = ', '.join(missing[:12])
    extra = f' (+{len(missing) - 12} more)' if len(missing) > 12 else ''
    return (
        'SDF truncation is not a closed def-use program; '
        f'undefined identifier(s): {shown}{extra}'
    )


def parse_sdf_assigns(glsl: str) -> tuple[list[dict], str | None]:
    """Assignment records and the ``return`` identifier, if any."""
    assigns: list[dict] = []
    ret = None
    for i, line in enumerate(str(glsl or '').splitlines()):
        rm = _RETURN_RE.match(line)
        if rm:
            tok = rm.group(1)
            ret = tok if _IDENT_RE.fullmatch(tok) else None
            continue
        am = _ASSIGN_RE.match(line)
        if am is None:
            continue
        dest, expr = am.group(1), am.group(2)
        assigns.append({
            'dest': dest,
            'expr': expr,
            'line': i,
            'is_bool': _BOOL_CALL_RE.search(expr) is not None,
            'uses': tuple(_expr_idents(expr)),
        })
    return assigns, ret


def live_assign_indices(assigns: list[dict], root: str | None) -> set[int]:
    """Indices of assignments that reach ``root`` (reaching definitions)."""
    live: set[int] = set()
    if not root:
        return live
    stack: list[int] = []
    for i in range(len(assigns) - 1, -1, -1):
        if assigns[i]['dest'] == root:
            stack.append(i)
            break
    while stack:
        i = stack.pop()
        if i in live:
            continue
        live.add(i)
        for name in assigns[i]['uses']:
            prev = None
            for j in range(i - 1, -1, -1):
                if assigns[j]['dest'] == name:
                    prev = j
                    break
            if prev is not None:
                stack.append(prev)
    return live


def count_live_sdf_booleans(glsl: str | None) -> tuple[int, int, str | None]:
    """``(live_bools, textual_bools, return_var)``.

    Live means the assignment reaches ``return`` on a def-use walk.
    A GLSL compiler would drop the rest.
    """
    text = str(glsl or '')
    assigns, ret = parse_sdf_assigns(text)
    live = live_assign_indices(assigns, ret)
    textual = count_sdf_booleans(text)
    n_live = sum(1 for i in live if assigns[i]['is_bool'])
    return n_live, textual, ret


def p95_is_meaningful(n: int | None) -> bool:
    """p95 needs enough samples. ``--smoke`` (3 frames) does not qualify."""
    return n is not None and int(n) >= P95_MIN_FRAMES


def summarise_times(times: list[float]) -> dict:
    """Nearest-rank summary. Matches ``KenformaGLViewport._summarise``."""
    ordered = sorted(float(t) for t in times)
    if not ordered:
        return {}
    n = len(ordered)

    def pct(q: float) -> float:
        return ordered[min(n - 1, max(0, int(round(q * (n - 1)))))]

    return {
        'n': n,
        'mean': sum(ordered) / n,
        'median': pct(0.50),
        'p95': pct(0.95),
        'min': ordered[0],
        'max': ordered[-1],
    }


def apply_novsync(environ=None) -> dict:
    """Turn vsync off for the sweep. Call before ``QApplication``."""
    env = os.environ if environ is None else environ
    env['__GL_SYNC_TO_VBLANK'] = '0'
    return {
        'vsync': False,
        'requested_swap_interval': 0,
        '__GL_SYNC_TO_VBLANK': '0',
    }


def coerce_swap_interval(value):
    """An int the driver reported, or ``unknown`` when it cannot be read."""
    if value is None or value == '' or value == '--':
        return UNKNOWN_SWAP_INTERVAL
    if isinstance(value, str) and value.strip().lower() == 'unknown':
        return UNKNOWN_SWAP_INTERVAL
    try:
        return int(value)
    except (TypeError, ValueError):
        return UNKNOWN_SWAP_INTERVAL


def read_effective_swap_interval(view) -> int | str:
    """Read the interval back from the widget, else ``unknown``.

    ``timing_environment()['swapInterval']`` is the documented value.
    A missing or unreadable read is recorded as ``unknown``, not
    ``--``.
    """
    if view is None:
        return UNKNOWN_SWAP_INTERVAL
    env = getattr(view, 'timing_environment', None)
    if callable(env):
        try:
            rec = env() or {}
        except Exception:
            rec = {}
        if 'swapInterval' in rec:
            coerced = coerce_swap_interval(rec.get('swapInterval'))
            if coerced != UNKNOWN_SWAP_INTERVAL:
                return coerced
    eff = getattr(view, '_effective_swap_interval', None)
    if callable(eff):
        try:
            coerced = coerce_swap_interval(eff())
        except Exception:
            coerced = UNKNOWN_SWAP_INTERVAL
        if coerced != UNKNOWN_SWAP_INTERVAL:
            return coerced
    return UNKNOWN_SWAP_INTERVAL


def write_sweep_json(path, report) -> None:
    """Replace ``path`` atomically so a crash still leaves the last cell."""
    if path is None:
        return
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, indent=2, default=str) + '\n'
    tmp = dest.with_name(dest.name + '.tmp')
    tmp.write_text(payload, encoding='utf-8')
    tmp.replace(dest)


def _cell_stats_key(row: dict) -> str:
    frac = row.get('boolean_fraction')
    frac_s = 'na' if frac is None else str(frac)
    return f"{row.get('scene')}:{row.get('render_scale')}:{frac_s}"


def attach_step_count_stats(report: dict) -> None:
    """Mirror per-cell step histograms onto the report for crash dumps."""
    report['step_count_stats'] = {
        _cell_stats_key(row): row.get('step_count_stats', row.get('step_stats'))
        for row in report.get('cells') or []
    }


def _program_error(view) -> str | None:
    err = getattr(view, '_error', None)
    if err:
        return str(err)
    if getattr(view, '_program', None) is None:
        return 'shader compile produced no program'
    return None


def failed_cell_record(cell: dict, *, width: int, height: int,
                       shadow: bool, ao: bool, error: str,
                       swap_interval=UNKNOWN_SWAP_INTERVAL) -> dict:
    """A skipped cell. No orbit time — the program did not compile."""
    tw, th = scaled_target_size(width, height, cell['render_scale'])
    pixels = tw * th
    bools = cell.get('bools')
    out = dict(cell)
    out.update({
        'width': width,
        'height': height,
        'target_width': tw,
        'target_height': th,
        'pixels': pixels,
        'pixels_x_bools': pixel_boolean_product(pixels, bools),
        'shadows': bool(shadow),
        'ao': bool(ao),
        'vsync': False,
        'requested_swap_interval': 0,
        'swap_interval': coerce_swap_interval(swap_interval),
        'shade_mask': shade_mask_bits(shadow, ao),
        'interacting': True,
        'raymarch_max_steps': RAYMARCH_MAX_STEPS,
        'step_stats': None,
        'step_count_stats': None,
        'first_paint_s': None,
        'live_bools': cell.get('live_bools', bools),
        'orbit_gpu_ms': None,
        'orbit_gpu_p95_ms': None,
        'orbit_gpu_p95_meaningful': False,
        'orbit_gpu_n': None,
        'orbit_fps': None,
        'orbit_fps_gpu_limited': None,
        'orbit_fps_kind': 'gpu-limited',
        'compile_ok': False,
        'compile_error': error,
        'skipped': True,
        'skip_reason': error,
    })
    return out


def truncate_sdf_booleans(glsl: str, fraction: float) -> tuple[str, int, int]:
    """Keep a live prefix of SDF boolean assignments.

    Returns ``(glsl, live_bools, original_textual_bools)``. Every
    boolean that remains in the body reaches ``return`` — dead
    parallel branches are stripped, not counted. ``fraction`` 1.0
    still strips original dead ops so the product stays honest.
    """
    report = truncate_sdf_boolean_report(glsl, fraction)
    return report['glsl'], report['live_bools'], report['bools_full']


def _emit_truncated_lines(
        lines: list[str],
        keep: set[int],
        last_var: str | None,
        functions: list[dict],
) -> str:
    """Emit kept lines; rewrite only the scene ``return``."""
    out: list[str] = []
    returned_scene = False
    for i, line in enumerate(lines):
        if i not in keep:
            continue
        fn = _function_of_line(functions, i)
        in_scene = fn is None or fn['name'] in _SCENE_FUNCS
        if _RETURN_RE.match(line) and in_scene:
            indent = line[: len(line) - len(line.lstrip())]
            out.append(
                f'{indent}return {last_var};' if last_var else
                f'{indent}return 1e6;'
            )
            returned_scene = True
            continue
        out.append(line)
    if not returned_scene:
        indent = '    '
        out.append(
            f'{indent}return {last_var};' if last_var else
            f'{indent}return 1e6;'
        )
        scene = _scene_function(functions)
        if scene is None or scene.get('end') not in keep:
            if not any(line.strip() == '}' for line in out[max(0, len(out) - 3):]):
                out.append('}')
    return '\n'.join(out)


def truncate_sdf_boolean_report(glsl: str, fraction: float) -> dict:
    """Full truncation record, including requested vs live counts.

    Keeps a prefix of live-to-root boolean assignments, then emits
    the def-use closure of every statement that remains: reaching
    definitions of each used identifier, and the full body of every
    helper those statements call. Scene ``return`` is rewritten;
    helper ``return`` lines stay as they are.
    """
    text = str(glsl or '')
    lines = text.splitlines()
    assigns, ret = parse_sdf_assigns(text)
    textual_full = count_sdf_booleans(text)
    live_full_idx = live_assign_indices(assigns, ret)
    live_full_bools = [a for i, a in enumerate(assigns)
                       if a['is_bool'] and i in live_full_idx]
    frac = float(fraction)
    if not live_full_bools:
        live, _, _ = count_live_sdf_booleans(text)
        compile_error = check_truncated_glsl(text)
        return {
            'glsl': text,
            'live_bools': live,
            'bools': live,
            'bools_full': textual_full,
            'bools_prefix': 0,
            'bools_dead_stripped': 0,
            'return_var': ret,
            'compile_ok': compile_error is None,
            'compile_error': compile_error,
        }
    if frac <= 0.0:
        keep_n = 0
    elif frac >= 1.0:
        live_n_full = len(live_full_bools)
        if live_n_full == textual_full:
            compile_error = check_truncated_glsl(text)
            return {
                'glsl': text,
                'live_bools': live_n_full,
                'bools': live_n_full,
                'bools_full': textual_full,
                'bools_prefix': live_n_full,
                'bools_dead_stripped': 0,
                'bools_textual_out': textual_full,
                'return_var': ret,
                'compile_ok': compile_error is None,
                'compile_error': compile_error,
            }
        keep_n = live_n_full
    else:
        keep_n = max(1, int(round(len(live_full_bools) * frac)))
        keep_n = min(keep_n, len(live_full_bools))

    if keep_n <= 0:
        last_var = None
        keep_line: set[int] = set()
        live_n = 0
    else:
        last = live_full_bools[keep_n - 1]
        last_var = last['dest']
        cutoff = last['line']
        prefix = [a for a in assigns if a['line'] <= cutoff]
        live_idx = live_assign_indices(prefix, last_var)
        keep_line = {prefix[i]['line'] for i in live_idx}
        live_n = sum(1 for i in live_idx if prefix[i]['is_bool'])

    functions = parse_glsl_functions(text)
    work = list(lines)
    seed = set(keep_line)
    scene = _scene_function(functions)
    if scene is not None:
        seed.add(scene['start'])
        seed.add(scene.get('end', scene['start']))
        for i in range(scene['start'], scene.get('end', scene['start']) + 1):
            if _RETURN_RE.match(work[i]):
                indent = work[i][: len(work[i]) - len(work[i].lstrip())]
                work[i] = (
                    f'{indent}return {last_var};' if last_var else
                    f'{indent}return 1e6;'
                )
                seed.add(i)
    keep = def_use_line_closure(work, seed, functions)
    truncated = _emit_truncated_lines(work, keep, last_var, functions)
    if text.endswith('\n'):
        truncated += '\n'
    live, textual_out, ret_out = count_live_sdf_booleans(truncated)
    compile_error = check_truncated_glsl(truncated)
    return {
        'glsl': truncated,
        'live_bools': live,
        'bools': live,
        'bools_full': textual_full,
        'bools_prefix': keep_n,
        'bools_dead_stripped': max(0, keep_n - live_n),
        'bools_textual_out': textual_out,
        'return_var': ret_out or last_var,
        'compile_ok': compile_error is None,
        'compile_error': compile_error,
    }


def shade_mask_bits(shadow: bool, ao: bool, *, transparent: bool = True) -> int:
    """``uShadeMask`` bits the harness will force."""
    mask = 0
    if shadow:
        mask |= SHADE_SHADOW
    if ao:
        mask |= SHADE_AO
    if transparent:
        mask |= SHADE_TRANSPARENT
    return mask


def pixels_after_scale(width: int, height: int, scale: float) -> int:
    """Offscreen pixel count the sphere tracer will shade."""
    w, h = scaled_target_size(int(width), int(height), float(scale))
    return int(w) * int(h)


def pixel_boolean_product(pixels: int, bools: int | None) -> int | None:
    """``pixels × booleans``, or None when the boolean axis is n/a."""
    if bools is None:
        return None
    return int(pixels) * int(bools)


def boolean_axis_feasible(scene: str) -> bool:
    """Castle-class SDFs only. 1M is instance-heavy, not boolean-heavy."""
    return scene == 'castle'


def planned_cells(
        *,
        scenes: tuple[str, ...] = ('castle', '1m'),
        scales: tuple[float, ...] = RENDER_SCALES,
        fractions: tuple[float, ...] = BOOLEAN_FRACTIONS,
) -> list[dict]:
    """The scale × boolean matrix, before any GPU work."""
    cells = []
    for scene in scenes:
        fracs = fractions if boolean_axis_feasible(scene) else (None,)
        for scale in scales:
            for frac in fracs:
                cells.append({
                    'scene': scene,
                    'render_scale': float(scale),
                    'boolean_fraction': frac,
                    'boolean_feasible': boolean_axis_feasible(scene),
                })
    return cells


def _synthetic_assembly(n: int, part):
    """``n`` instances of one part on a grid. Same layout as the 1M bench."""
    import types

    import numpy as np

    side = max(1, int(round(n ** (1 / 3))))
    pitch = 0.35
    insts = []
    for k in range(n):
        i, j, m = k % side, (k // side) % side, k // (side * side)
        T = np.eye(4)
        T[0, 3] = (i - side / 2) * pitch
        T[1, 3] = (j - side / 2) * pitch
        T[2, 3] = (m - side / 2) * pitch
        insts.append(types.SimpleNamespace(part=part, transform=T))
    return types.SimpleNamespace(instances=insts, name=f'{n}x{part.name}')


def _load_part(name: str):
    from kenforma.runner import KenformaRunner
    path = _REPO_ROOT / 'examples' / f'{name}.kenforma'
    if not path.exists():
        raise SystemExit(f'no such example: {path}')
    result = KenformaRunner().run(str(path))
    if result.part is None:
        raise SystemExit(
            f'{name}.kenforma builds no Part (errors: {result.errors})')
    return result.part


def compile_castle_glsl(part=None) -> str:
    """CPU SDF codegen for the dice tower. No GPU."""
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    if part is None:
        part = _load_part(CASTLE_PART)
    return GlslSdfCompiler().compile(part)


def host_castle_truncations(
        glsl: str,
        fractions: tuple[float, ...] = BOOLEAN_FRACTIONS,
) -> list[dict]:
    """What each boolean fraction keeps. Used by ``--host-only``."""
    rows = []
    for frac in fractions:
        report = truncate_sdf_boolean_report(glsl, frac)
        rows.append({
            'boolean_fraction': frac,
            'bools': report['live_bools'],
            'live_bools': report['live_bools'],
            'bools_full': report['bools_full'],
            'bools_prefix': report['bools_prefix'],
            'bools_dead_stripped': report['bools_dead_stripped'],
            'glsl_chars': len(report['glsl']),
            'glsl_chars_full': len(glsl),
            'compile_ok': report.get('compile_ok'),
            'compile_error': report.get('compile_error'),
        })
    return rows


def _qt_app():
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _wait_until(predicate, pump, timeout_s: float) -> float:
    start = time.monotonic()
    while True:
        if predicate():
            return time.monotonic() - start
        if time.monotonic() - start >= timeout_s:
            return -1.0
        pump()
        time.sleep(0.002)


def _drive_one_frame(view, app, method: str, timeout_s: float = 5.0) -> str:
    before = view.paint_count()
    if method == 'update':
        view.update()
        if _wait_until(lambda: view.paint_count() > before,
                       app.processEvents, timeout_s) >= 0:
            return 'update'
        return 'timeout'
    view.grabFramebuffer()
    app.processEvents()
    return 'grab' if view.paint_count() > before else 'timeout'


def _wait_for_first_paint(view, app, timeout_s: float = 10.0) -> float:
    try:
        from PyQt6.QtTest import QTest
        QTest.qWaitForWindowExposed(view, int(timeout_s * 1000))
    except (ImportError, AttributeError, TypeError):
        pass
    before = view.paint_count()
    view.update()
    return _wait_until(lambda: view.paint_count() > before,
                       app.processEvents, timeout_s)


def _force_paint_overrides(view, *, scale: float, mask: int):
    """Pin scale and shade mask on the class for one cell.

    ``effective_render_scale`` / ``effective_shade_mask`` are invoked
    as ``KenformaGLViewport.fn(self)``, so an instance attribute is
    not enough. Restored by :func:`_restore_paint_overrides`.
    """
    from kenforma.ui.gl.viewport import KenformaGLViewport

    forced_scale = float(scale)
    forced_mask = int(mask)

    def _scale(_self):
        return forced_scale

    def _mask(_self):
        return forced_mask

    previous = (
        KenformaGLViewport.effective_render_scale,
        KenformaGLViewport.effective_shade_mask,
    )
    KenformaGLViewport.effective_render_scale = _scale
    KenformaGLViewport.effective_shade_mask = _mask
    view._forced_render_scale = forced_scale
    view._forced_shade_mask = forced_mask
    return previous


def _restore_paint_overrides(previous) -> None:
    from kenforma.ui.gl.viewport import KenformaGLViewport
    scale_fn, mask_fn = previous
    KenformaGLViewport.effective_render_scale = scale_fn
    KenformaGLViewport.effective_shade_mask = mask_fn


def _prepare_paint_vsync() -> dict:
    """Disable vsync before the first widget exists."""
    rec = apply_novsync()
    try:
        from kenforma.ui.gl.viewport import KenformaGLViewport
        KenformaGLViewport._measurement_swap_interval = 0
        rec['swap_interval_arm'] = 'class default 0'
    except Exception:
        rec['swap_interval_arm'] = 'viewport not importable'
    return rec


def _show_view(width: int, height: int):
    from kenforma.ui.gl.viewport import KenformaGLViewport
    app = _qt_app()
    view = KenformaGLViewport()
    requester = getattr(view, 'request_measurement_swap_interval', None)
    if callable(requester):
        requester()
    view.resize(width, height)
    view.show()
    app.processEvents()
    return app, view


def _load_scene(view, scene: str, *, part, assembly=None, instances: int = 0):
    if scene == 'castle':
        view.load_part(part)
        return
    view.load_assembly(assembly if assembly is not None
                       else _synthetic_assembly(instances, part))


def _mark_program_unusable(view, error: str) -> None:
    """Leave no drawable program after a failed compile.

    ``_rebuild_shader`` keeps the previous pair on a failed idle
    compile. Drawing that pair would report a time for the wrong
    shader, or segfault. Clear ``_program`` so paint cannot march.
    """
    view._error = error
    view._program = None


def _inject_truncated_glsl(view, glsl: str) -> str | None:
    """Install truncated GLSL. Return an error instead of drawing."""
    parse_err = check_truncated_glsl(glsl)
    if parse_err:
        _mark_program_unusable(view, parse_err)
        return parse_err
    try:
        from kenforma.ui.gl.compiler import wrap_sdf_scene_with_part_pose
        view._sdf_glsl = wrap_sdf_scene_with_part_pose(glsl)
        view._dense_paint_cost = None
        view._rebuild_shader()
    except Exception as exc:
        err = f'shader rebuild raised {type(exc).__name__}: {exc}'
        _mark_program_unusable(view, err)
        return err
    err = _program_error(view)
    if err:
        _mark_program_unusable(view, err)
        return err
    return None


def _drain_warmup_timer_queries(view, app, drive: str) -> str:
    """Finish in-flight warm-up queries, then drop their samples.

    ``reset_frame_times`` already marks pending slots ``suppress``.
    This drain reads them first so the timed window does not inherit
    a late warm-up result, then resets the published series.
    """
    how = 'reset_only'
    poll = getattr(view, '_poll_ready_queries', None)
    if callable(poll):
        try:
            poll(block=True)
            how = 'poll_block'
        except TypeError:
            poll()
            how = 'poll'
        except Exception:
            used = _drive_one_frame(view, app, drive)
            try:
                poll(block=True)
                how = f'extra_frame_{used}+poll_block'
            except Exception:
                how = f'extra_frame_{used}'
    reset = getattr(view, 'reset_frame_times', None)
    if callable(reset):
        reset()
    return how


def _orbit_gpu_median(view, app, *, frames: int, warmup: int,
                      timing: str, drive: str) -> dict:
    view.enable_gpu_timing(timing)
    used_drive = 'update' if drive == 'auto' else drive
    for i in range(warmup):
        used = _drive_one_frame(view, app, used_drive)
        if used == 'timeout' and drive == 'auto' and used_drive == 'update':
            used_drive = 'grab'
            used = _drive_one_frame(view, app, used_drive)
        if used == 'timeout':
            raise SystemExit(f'warm-up {i + 1}/{warmup}: no frame arrived')

    drain_how = _drain_warmup_timer_queries(view, app, used_drive)
    step = 360.0 / max(frames, 1)
    for i in range(frames):
        view._camera.orbit(step, 0.0)
        view._dense_paint_interacting = True
        used = _drive_one_frame(view, app, used_drive)
        if used == 'timeout':
            raise SystemExit(
                f'orbit frames stopped after {i} of {frames}')

    gpu = view.gpu_frame_time_stats() or {}
    method = view.gpu_timing_method()
    view.disable_gpu_timing()
    gpu_ms = gpu.get('median')
    n = gpu.get('n')
    p95 = gpu.get('p95')
    meaningful = p95_is_meaningful(n)
    fps = None if gpu_ms in (None, 0) else 1000.0 / gpu_ms
    return {
        'orbit_gpu_ms': gpu_ms,
        'orbit_gpu_p95_ms': p95 if meaningful else None,
        'orbit_gpu_p95_meaningful': meaningful,
        'orbit_gpu_n': n,
        'orbit_fps': fps,
        'orbit_fps_gpu_limited': fps,
        'orbit_frames': frames,
        'percentile_method': PERCENTILE_METHOD,
        'percentile_method_note': PERCENTILE_METHOD_NOTE,
        'warmup_queries_drained': drain_how,
        'gpu_timing_method': method,
        'drive': used_drive,
        'orbit_fps_kind': 'gpu-limited',
    }


def _step_stats(view) -> dict | None:
    stats = view.step_count_stats()
    if stats is None:
        return None
    return {
        'rays': stats.rays,
        'hits': stats.hits,
        'misses': stats.misses,
        'mean': stats.mean,
        'median': stats.median,
        'p95': stats.p95,
        'max': stats.max,
        'at_cap': stats.at_cap,
        'max_steps': RAYMARCH_MAX_STEPS,
    }


def measure_cell(view, app, cell: dict, *,
                 width: int, height: int,
                 frames: int, warmup: int, timing: str,
                 drive: str, shadow: bool, ao: bool,
                 capture_steps: bool,
                 truncated_glsl: str | None,
                 swap_interval=UNKNOWN_SWAP_INTERVAL) -> dict:
    """One scale × boolean cell on an already-loaded viewport.

    A failed compile aborts this cell: no paint, no invented time.
    """
    mask = shade_mask_bits(shadow, ao)
    previous = _force_paint_overrides(view, scale=cell['render_scale'],
                                      mask=mask)
    try:
        view.set_shade_mask(shadow=shadow, ao=ao, transparent=True)
        view._dense_paint_interacting = True
        compile_err = None
        if truncated_glsl is not None:
            compile_err = _inject_truncated_glsl(view, truncated_glsl)
        if compile_err is None:
            compile_err = _program_error(view)
        if compile_err is not None:
            return failed_cell_record(
                cell, width=width, height=height,
                shadow=shadow, ao=ao, error=compile_err,
                swap_interval=swap_interval,
            )
        waited = _wait_for_first_paint(view, app)
        if waited < 0:
            raise SystemExit(
                f"{cell['scene']} scale={cell['render_scale']}: "
                f'widget never painted')
        timed = _orbit_gpu_median(
            view, app, frames=frames, warmup=warmup,
            timing=timing, drive=drive)
        steps = _step_stats(view) if capture_steps else None
    finally:
        _restore_paint_overrides(previous)

    tw, th = scaled_target_size(width, height, cell['render_scale'])
    pixels = tw * th
    bools = cell.get('bools')
    product = pixel_boolean_product(pixels, bools)
    out = dict(cell)
    out.update(timed)
    out.update({
        'width': width,
        'height': height,
        'target_width': tw,
        'target_height': th,
        'pixels': pixels,
        'pixels_x_bools': product,
        'shadows': bool(shadow),
        'ao': bool(ao),
        'vsync': False,
        'requested_swap_interval': 0,
        'swap_interval': coerce_swap_interval(
            read_effective_swap_interval(view)
            if swap_interval == UNKNOWN_SWAP_INTERVAL else swap_interval
        ),
        'shade_mask': mask,
        'interacting': True,
        'raymarch_max_steps': RAYMARCH_MAX_STEPS,
        'step_stats': steps,
        'step_count_stats': steps,
        'first_paint_s': waited,
        'live_bools': cell.get('live_bools', bools),
        'orbit_fps_kind': 'gpu-limited',
        'compile_ok': True,
        'compile_error': None,
        'skipped': False,
    })
    return out


def run_host_only(scenes: list[str],
                  fractions: tuple[float, ...] = BOOLEAN_FRACTIONS,
                  scales: tuple[float, ...] = RENDER_SCALES,
                  width: int = LAPTOP_VIEW_WIDTH,
                  height: int = LAPTOP_VIEW_HEIGHT,
                  shadow: bool = False,
                  ao: bool = False,
                  json_path=None) -> dict:
    """Compile + plan. No GL, no invented fps."""
    report = {
        'mode': 'host-only',
        'command': laptop_sweep_command(),
        'width': width,
        'height': height,
        'shadows': shadow,
        'ao': ao,
        'vsync': False,
        'requested_swap_interval': 0,
        'swap_interval': UNKNOWN_SWAP_INTERVAL,
        '__GL_SYNC_TO_VBLANK': '0',
        'percentile_method': PERCENTILE_METHOD,
        'percentile_method_note': PERCENTILE_METHOD_NOTE,
        'p95_min_frames': P95_MIN_FRAMES,
        'orbit_fps_kind': 'gpu-limited',
        'raymarch_max_steps': RAYMARCH_MAX_STEPS,
        'step_count_stats': {},
        'note': (
            'Host-only: no orbit GPU ms. Run --paint on a logged-in '
            'laptop session. Do not invent a fps from this box.'
        ),
        'scenes': {},
        'cells': [],
    }
    castle_glsl = None
    if 'castle' in scenes:
        t0 = time.perf_counter()
        part = _load_part(CASTLE_PART)
        build_s = time.perf_counter() - t0
        t1 = time.perf_counter()
        castle_glsl = compile_castle_glsl(part)
        compile_s = time.perf_counter() - t1
        trunc = host_castle_truncations(castle_glsl, fractions)
        kinds: dict[str, int] = {}
        for node in getattr(part, '_features', []) or []:
            kinds[node.kind] = kinds.get(node.kind, 0) + 1
        report['scenes']['castle'] = {
            'part': CASTLE_PART,
            'features': len(getattr(part, 'features', []) or []),
            'kinds': kinds,
            'holes': kinds.get('cut_extrude', 0),
            'build_s': build_s,
            'sdf_compile_s': compile_s,
            'sdf_chars': len(castle_glsl),
            'sdf_bools': count_sdf_booleans(castle_glsl),
            'truncations': trunc,
        }

    if '1m' in scenes:
        report['scenes']['1m'] = {
            'part': ONE_M_PART,
            'instances': ONE_M_INSTANCES,
            'boolean_feasible': False,
            'boolean_note': (
                '1M is one bracket SDF instanced N times. The compiled '
                'field has a handful of booleans; cost is pixels × '
                'live instances / TLAS, not pixels × CSG ops. '
                'Boolean truncation is n/a.'
            ),
        }

    for cell in planned_cells(scenes=tuple(scenes), scales=scales,
                              fractions=fractions):
        row = dict(cell)
        row['width'] = width
        row['height'] = height
        tw, th = scaled_target_size(width, height, cell['render_scale'])
        row['target_width'] = tw
        row['target_height'] = th
        row['pixels'] = tw * th
        row['shadows'] = shadow
        row['ao'] = ao
        row['vsync'] = False
        row['requested_swap_interval'] = 0
        row['swap_interval'] = UNKNOWN_SWAP_INTERVAL
        row['raymarch_max_steps'] = RAYMARCH_MAX_STEPS
        row['orbit_gpu_ms'] = None
        row['orbit_gpu_p95_ms'] = None
        row['orbit_gpu_p95_meaningful'] = False
        row['orbit_gpu_n'] = None
        row['orbit_fps_gpu_limited'] = None
        row['percentile_method'] = PERCENTILE_METHOD
        row['step_stats'] = None
        row['step_count_stats'] = None
        if cell['scene'] == 'castle' and castle_glsl is not None:
            trunc = truncate_sdf_boolean_report(
                castle_glsl, cell['boolean_fraction'])
            row['bools'] = trunc['live_bools']
            row['live_bools'] = trunc['live_bools']
            row['bools_full'] = trunc['bools_full']
            row['bools_prefix'] = trunc['bools_prefix']
            row['bools_dead_stripped'] = trunc['bools_dead_stripped']
            row['pixels_x_bools'] = pixel_boolean_product(
                row['pixels'], trunc['live_bools'])
            row['compile_ok'] = trunc.get('compile_ok')
            row['compile_error'] = trunc.get('compile_error')
        else:
            row['bools'] = None
            row['live_bools'] = None
            row['pixels_x_bools'] = None
        report['cells'].append(row)
        attach_step_count_stats(report)
        write_sweep_json(json_path, report)
    return report


def run_paint(scenes: list[str], *,
              width: int, height: int,
              frames: int, warmup: int, timing: str, drive: str,
              shadow: bool, ao: bool, capture_steps: bool,
              instances: int,
              fractions: tuple[float, ...] = BOOLEAN_FRACTIONS,
              scales: tuple[float, ...] = RENDER_SCALES,
              json_path=None) -> dict:
    """Orbit GPU sweep. Needs a real GL context."""
    try:
        from kenforma.ui.gl import _GL_AVAILABLE
    except ImportError:
        _GL_AVAILABLE = False
    if not _GL_AVAILABLE:
        raise SystemExit(
            'PyOpenGL is not importable — --paint needs the UI stack.\n'
            "Install with: pip install 'kenforma[ui]'")
    try:
        from PyQt6.QtWidgets import QApplication  # noqa: F401
    except ImportError as exc:
        raise SystemExit(
            f'PyQt6 is not importable: {exc}\n'
            "Install with: pip install 'kenforma[ui]'")

    if os.environ.get('QT_QPA_PLATFORM') == 'offscreen':
        print(
            'QT_QPA_PLATFORM=offscreen: this is llvmpipe or no card. '
            'Unset it on the laptop. Do not invent a fps.',
            file=sys.stderr,
        )

    vsync = _prepare_paint_vsync()
    host = run_host_only(scenes, fractions, scales, width, height,
                         shadow, ao)
    report = dict(host)
    report['mode'] = 'paint'
    report['frames'] = frames
    report['warmup'] = warmup
    report['timing'] = timing
    report.update(vsync)
    report['swap_interval'] = UNKNOWN_SWAP_INTERVAL
    report['cells'] = []
    attach_step_count_stats(report)
    write_sweep_json(json_path, report)

    castle_part = castle_glsl = None
    one_m_part = None
    one_m_assembly = None
    if 'castle' in scenes:
        castle_part = _load_part(CASTLE_PART)
        castle_glsl = compile_castle_glsl(castle_part)
    if '1m' in scenes:
        one_m_part = _load_part(ONE_M_PART)
        one_m_assembly = _synthetic_assembly(instances, one_m_part)

    painted = []
    swap_interval = UNKNOWN_SWAP_INTERVAL
    for cell in planned_cells(scenes=tuple(scenes), scales=scales,
                              fractions=fractions):
        app, view = _show_view(width, height)
        if view._program is None and getattr(view, '_error', None):
            view.close()
            raise SystemExit(
                f"{cell['scene']}: no GL program. Run on a logged-in "
                f'session with DISPLAY set, QT_QPA_PLATFORM unset.')
        read_swap = read_effective_swap_interval(view)
        if read_swap != UNKNOWN_SWAP_INTERVAL:
            swap_interval = read_swap
        part = castle_part if cell['scene'] == 'castle' else one_m_part
        _load_scene(view, cell['scene'], part=part,
                    assembly=one_m_assembly, instances=instances)
        truncated = None
        live_bools = None
        cell = dict(cell)
        if cell['scene'] == 'castle' and castle_glsl is not None:
            trunc = truncate_sdf_boolean_report(
                castle_glsl, cell['boolean_fraction'])
            live_bools = trunc['live_bools']
            cell['bools'] = live_bools
            cell['live_bools'] = live_bools
            cell['bools_full'] = trunc['bools_full']
            cell['bools_prefix'] = trunc['bools_prefix']
            cell['bools_dead_stripped'] = trunc['bools_dead_stripped']
            if cell['boolean_fraction'] is not None and cell['boolean_fraction'] < 1.0:
                truncated = trunc['glsl']
                parse_err = trunc.get('compile_error') or check_truncated_glsl(
                    truncated)
                if parse_err:
                    row = failed_cell_record(
                        cell, width=width, height=height,
                        shadow=shadow, ao=ao, error=parse_err,
                        swap_interval=swap_interval,
                    )
                    view.close()
                    painted.append(row)
                    report['cells'] = painted
                    report['swap_interval'] = swap_interval
                    attach_step_count_stats(report)
                    write_sweep_json(json_path, report)
                    _print_cell(row)
                    continue
        else:
            cell['bools'] = None
            cell['live_bools'] = None
        try:
            row = measure_cell(
                view, app, cell,
                width=width, height=height,
                frames=frames, warmup=warmup, timing=timing,
                drive=drive, shadow=shadow, ao=ao,
                capture_steps=capture_steps,
                truncated_glsl=truncated,
                swap_interval=swap_interval,
            )
        finally:
            view.close()
        row['vsync'] = False
        row['requested_swap_interval'] = 0
        row_swap = coerce_swap_interval(row.get('swap_interval'))
        if row_swap != UNKNOWN_SWAP_INTERVAL:
            swap_interval = row_swap
        row['swap_interval'] = swap_interval
        if live_bools is not None:
            row['bools'] = live_bools
            row['live_bools'] = live_bools
            row['pixels_x_bools'] = pixel_boolean_product(
                row['pixels'], live_bools)
        painted.append(row)
        report['cells'] = painted
        report['swap_interval'] = swap_interval
        attach_step_count_stats(report)
        write_sweep_json(json_path, report)
        _print_cell(row)
    report['cells'] = painted
    report['swap_interval'] = swap_interval
    attach_step_count_stats(report)
    write_sweep_json(json_path, report)
    return report


def _fmt(value, spec: str, empty: str = '--'):
    if value is None:
        return f'{empty:>{len(format(0.0, spec))}}'
    return format(value, spec)


def _print_cell(row: dict) -> None:
    frac = row.get('boolean_fraction')
    frac_s = ' n/a' if frac is None else f'{100 * frac:3.0f}%'
    steps = row.get('step_count_stats') or row.get('step_stats') or {}
    extra = ''
    if row.get('compile_ok') is False or row.get('skipped'):
        extra = f"  SKIP {row.get('compile_error') or row.get('skip_reason')}"
    print(
        f"{row['scene']:>8}  scale={row['render_scale']:.2f}  "
        f"bools={frac_s}  "
        f"px={row.get('pixels', 0):>9}  "
        f"n_bool={_fmt(row.get('bools'), '5.0f')}  "
        f"px×bool={_fmt(row.get('pixels_x_bools'), '12.0f')}  "
        f"gpu_ms={_fmt(row.get('orbit_gpu_ms'), '8.3f')}  "
        f"p95={_fmt(row.get('orbit_gpu_p95_ms'), '8.3f')}  "
        f"n={_fmt(row.get('orbit_gpu_n'), '4.0f')}  "
        f"gpu-limited_fps={_fmt(row.get('orbit_fps_gpu_limited', row.get('orbit_fps')), '6.1f')}  "
        f"shadows={'on' if row.get('shadows') else 'off'}  "
        f"ao={'on' if row.get('ao') else 'off'}  "
        f"vsync={'on' if row.get('vsync') else 'off'}  "
        f"steps_mean={_fmt(steps.get('mean'), '6.1f')}  "
        f"max_steps={row.get('raymarch_max_steps', RAYMARCH_MAX_STEPS)}"
        f"{extra}",
        flush=True,
    )


def print_report(report: dict) -> None:
    print()
    print('GPU orbit sweep — measure only. Do not invent a laptop fps.')
    print(f"Mode: {report.get('mode')}")
    print(f"QA command:\n    {report.get('command')}")
    print(
        f"Viewport {report.get('width')}×{report.get('height')}; "
        f"shadows={'on' if report.get('shadows') else 'off'}; "
        f"ao={'on' if report.get('ao') else 'off'}; "
        f"vsync={'on' if report.get('vsync') else 'off'} "
        f"(swap interval requested "
        f"{report.get('requested_swap_interval')}, "
        f"effective {report.get('swap_interval', UNKNOWN_SWAP_INTERVAL)}); "
        f"MAX_STEPS={report.get('raymarch_max_steps')}; "
        f"p95 {report.get('percentile_method')} "
        f"(meaningful at n>={report.get('p95_min_frames', P95_MIN_FRAMES)})"
    )
    if report.get('note'):
        print(report['note'])
    print()
    castle = report.get('scenes', {}).get('castle')
    if castle:
        print(
            f"castle: {castle['features']} features, "
            f"{castle.get('holes', '?')} cut_extrude, "
            f"{castle.get('sdf_bools', '?')} SDF bools, "
            f"{castle.get('sdf_chars', '?')} GLSL chars; "
            f"build_s={castle.get('build_s', 0):.3f} "
            f"sdf_compile_s={castle.get('sdf_compile_s', 0):.3f}"
        )
        kinds = castle.get('kinds') or {}
        if kinds:
            shown = ', '.join(f'{k}={v}' for k, v in sorted(kinds.items()))
            print(f'  kinds: {shown}')
        for row in castle.get('truncations', []):
            compile_s = (
                'compile-ok' if row.get('compile_ok', True) else
                f"compile-FAIL {row.get('compile_error')}"
            )
            print(
                f"  bool fraction {100 * row['boolean_fraction']:3.0f}% -> "
                f"{row.get('live_bools', row['bools'])} live bools, "
                f"{row['glsl_chars']} chars "
                f"(full {row['bools_full']} / {row['glsl_chars_full']}"
                f"; prefix {row.get('bools_prefix', row['bools'])}"
                f"; dead-stripped {row.get('bools_dead_stripped', 0)}; "
                f"{compile_s})"
            )
    one_m = report.get('scenes', {}).get('1m')
    if one_m:
        print(
            f"1m: {one_m['instances']} × {one_m['part']}; "
            f"boolean axis n/a — {one_m.get('boolean_note', '')}"
        )
    print()
    header = (
        f"{'scene':>8}  {'scale':>5}  {'bools':>5}  "
        f"{'pixels':>9}  {'n_bool':>6}  {'px×bool':>12}  "
        f"{'gpu_ms':>8}  {'p95':>8}  {'n':>4}  "
        f"{'gpu-fps':>7}  sh  ao  vs  "
        f"{'steps':>6}  cap"
    )
    print(header)
    print('-' * len(header))
    for row in report.get('cells', []):
        frac = row.get('boolean_fraction')
        frac_s = '  n/a' if frac is None else f'{100 * frac:4.0f}%'
        steps = row.get('step_count_stats') or row.get('step_stats') or {}
        print(
            f"{row['scene']:>8}  {row['render_scale']:5.2f}  {frac_s:>5}  "
            f"{row.get('pixels', 0):9d}  "
            f"{_fmt(row.get('bools'), '6.0f')}  "
            f"{_fmt(row.get('pixels_x_bools'), '12.0f')}  "
            f"{_fmt(row.get('orbit_gpu_ms'), '8.3f')}  "
            f"{_fmt(row.get('orbit_gpu_p95_ms'), '8.3f')}  "
            f"{_fmt(row.get('orbit_gpu_n'), '4.0f')}  "
            f"{_fmt(row.get('orbit_fps_gpu_limited', row.get('orbit_fps')), '7.1f')}  "
            f"{'on' if row.get('shadows') else 'off':>2}  "
            f"{'on' if row.get('ao') else 'off':>2}  "
            f"{'on' if row.get('vsync') else 'off':>2}  "
            f"{_fmt(steps.get('mean'), '6.1f')}  "
            f"{row.get('raymarch_max_steps', RAYMARCH_MAX_STEPS)}"
        )
    print()
    print(
        'orbit gpu ms is the timer_query median. gpu-fps is GPU-limited '
        f'(1000/median), not presented fps. p95 is {PERCENTILE_METHOD} '
        f'({PERCENTILE_METHOD_NOTE}); not meaningful for n<{P95_MIN_FRAMES} '
        '(--smoke is 3 frames). px×bool uses live bools (ops that reach '
        'return after a def-use walk that also emits every variable a '
        'kept statement reads, including helper locals). steps is mean '
        'raymarch iterations from capture_step_counts (None / -- unless '
        '--steps on --paint). vsync is off for --paint. A cell whose '
        'GLSL does not compile is skipped (no orbit time). Effective '
        f'swap interval is read back or recorded as {UNKNOWN_SWAP_INTERVAL}.'
    )


def _parse_on_off(value: str) -> bool:
    key = str(value).strip().lower()
    if key in ('on', '1', 'true', 'yes'):
        return True
    if key in ('off', '0', 'false', 'no'):
        return False
    raise argparse.ArgumentTypeError(f'expected on/off, got {value!r}')


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description='Orbit GPU sweep across render scale and SDF booleans.')
    parser.add_argument(
        '--scenes', default='castle,1m',
        help='Comma list: castle, 1m (default both).')
    parser.add_argument('--paint', action='store_true',
                        help='Drive the viewport. Laptop only.')
    parser.add_argument('--host-only', action='store_true',
                        help='Compile + plan; no GL (default without --paint).')
    parser.add_argument('--width', type=int, default=LAPTOP_VIEW_WIDTH)
    parser.add_argument('--height', type=int, default=LAPTOP_VIEW_HEIGHT)
    parser.add_argument('--timing', default=LAPTOP_TIMING,
                        choices=('auto', 'timer_query', 'glfinish'))
    parser.add_argument('--drive', default='auto',
                        choices=('auto', 'update', 'grab'))
    parser.add_argument('--frames', type=int, default=30)
    parser.add_argument('--warmup', type=int, default=5)
    parser.add_argument('--smoke', action='store_true',
                        help='1 warm-up, 3 timed frames.')
    parser.add_argument('--shadows', type=_parse_on_off, default='off')
    parser.add_argument('--ao', type=_parse_on_off, default='off')
    parser.add_argument('--steps', action='store_true', default=True,
                        help='Read step-count framebuffer (paint only).')
    parser.add_argument('--no-steps', action='store_false', dest='steps')
    parser.add_argument('--instances', type=int, default=ONE_M_INSTANCES)
    parser.add_argument('--json', type=Path, default=None,
                        help='Write the report JSON to this path.')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    scenes = [s.strip() for s in args.scenes.split(',') if s.strip()]
    unknown = [s for s in scenes if s not in ('castle', '1m')]
    if unknown:
        raise SystemExit(f'unknown scene(s): {unknown}; use castle and/or 1m')
    frames = 3 if args.smoke else args.frames
    warmup = 1 if args.smoke else args.warmup
    paint = bool(args.paint) and not args.host_only
    if paint:
        report = run_paint(
            scenes, width=args.width, height=args.height,
            frames=frames, warmup=warmup, timing=args.timing,
            drive=args.drive, shadow=args.shadows, ao=args.ao,
            capture_steps=bool(args.steps), instances=args.instances,
            json_path=args.json,
        )
    else:
        report = run_host_only(
            scenes, width=args.width, height=args.height,
            shadow=args.shadows, ao=args.ao, json_path=args.json,
        )
    print_report(report)
    if args.json:
        write_sweep_json(args.json, report)
        print(f'Wrote {args.json}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
