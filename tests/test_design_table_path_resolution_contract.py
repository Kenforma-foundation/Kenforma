"""
tests/test_design_table_path_resolution_contract.py
===================================================
Kernel design-table CSV path resolution: source directory, then the
calling script, then cwd.

``parse_design_table`` documents that a relative path resolves against
``part._source_path``, then the calling script, then the process cwd.
``Part.design_table`` / ``Part.apply_design_table`` are the shipped
apply entry points. Existing tests cover source-beats-cwd and a cwd
fallback. They never place a distinct CSV in the calling-script
directory, so the middle branch of the chain is untested.

This module drives the real parser/apply API from a test-created
script frame (``compile``/``exec`` or an imported helper module). It
does not mock ``_caller_base``, ``inspect.stack``, ``Path.is_file``,
or the resolver. Publicly observable parsed/applied depths identify
which physical file won.

No OCC, no Qt, no production edits, no save-format / schema pins.
"""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, meter, mm


# Independently known millimetre depths. Each candidate directory
# writes the same basename with a different configuration name and
# depth so the parsed/applied values name the winning file.
CSV_BASENAME = 'pad_variants.csv'
SOURCE_CONFIG = 'SourceThin'
CALLER_CONFIG = 'CallerThin'
CWD_CONFIG = 'CwdThin'
EXPLICIT_CONFIG = 'ExplicitThin'
BASE_CONFIG = 'BaseThin'
FILE_CONFIG = 'FileThin'
WIDE_CONFIG = 'Wide'
# Independent literal: not DEFAULT_CONFIGURATION_NAME.
DEFAULT_NAME = 'Default'
FEATURE_NAME = 'Pad'
PARAM_NAME = 'depth'

SOURCE_DEPTH_MM = 4
CALLER_DEPTH_MM = 6
CWD_DEPTH_MM = 9
EXPLICIT_DEPTH_MM = 12
BASE_DEPTH_MM = 4
FILE_DEPTH_MM = 6
FACTORY_DEPTH_MM = 10
WIDE_DEPTH_MM = 20

SOURCE_DEPTH_SI = SOURCE_DEPTH_MM / 1000.0
CALLER_DEPTH_SI = CALLER_DEPTH_MM / 1000.0
CWD_DEPTH_SI = CWD_DEPTH_MM / 1000.0
EXPLICIT_DEPTH_SI = EXPLICIT_DEPTH_MM / 1000.0
BASE_DEPTH_SI = BASE_DEPTH_MM / 1000.0
FACTORY_DEPTH_SI = FACTORY_DEPTH_MM / 1000.0
WIDE_DEPTH_SI = WIDE_DEPTH_MM / 1000.0

SEEDED_REDO = 'seeded-redo'
HELPER_MODULE = 'pad_table_path_caller'
CALLER_SCRIPT_NAME = 'apply_table.py'
SOURCE_FILE_NAME = 'block.kenforma'

# Independently written FileNotFoundError text. Not DESIGN_TABLE_PATH.
_MISSING_TABLE_TEXT = (
    'Design table not found: {path}. Relative paths resolve '
    'against the .kenforma file (part._source_path), then the '
    'calling script, then the process cwd.'
)

# Executed inside a test-created script so inspect.stack sees that
# frame's __file__ / __kenforma_base__, not this test module.
_CALLER_SOURCE = """\
from kenforma.part.design_table import parse_design_table

parsed = None
caught = None
try:
    if action == 'parse':
        parsed = parse_design_table(table, active=active, part=part)
    elif action == 'design_table':
        part.design_table(table, active=active)
    elif action == 'apply_design_table':
        part.apply_design_table(table, active=active)
    else:
        raise AssertionError(f'unknown action {action!r}')
except Exception as exc:
    caught = exc
"""

_HELPER_SOURCE = """\
from kenforma.part.design_table import parse_design_table


def run(action, part, table, active=None):
    if action == 'parse':
        return parse_design_table(table, active=active, part=part)
    if action == 'design_table':
        part.design_table(table, active=active)
        return None
    if action == 'apply_design_table':
        part.apply_design_table(table, active=active)
        return None
    raise AssertionError(f'unknown action {action!r}')
"""


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box(part, *, size=10.0, depth=FACTORY_DEPTH_MM, name=FEATURE_NAME):
    zero = 0.0 * mm
    side = size * mm

    @part.sketch(part.XY_plane, name=f'{name}_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    return part.extrude(profile, depth=depth * mm, name=name)


def _csv_text(config_name, depth_mm):
    return f'$CONFIGURATION,{FEATURE_NAME}.{PARAM_NAME}\n{config_name},{depth_mm} mm\n'


def _write_csv(directory: Path, config_name, depth_mm, *, basename=CSV_BASENAME):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / basename
    path.write_text(_csv_text(config_name, depth_mm), encoding='utf-8')
    return path


def _csv_tree(root: Path):
    return {
        p.relative_to(root): p.read_bytes()
        for p in sorted(root.rglob('*.csv'))
    }


def _depth_si(value):
    return float(value.to(meter).magnitude)


def _expected_not_found(table):
    path = table if isinstance(table, Path) else Path(str(table).strip())
    return _MISSING_TABLE_TEXT.format(path=path)


def _table_arg(as_path, value: Path | str):
    if as_path:
        return value if isinstance(value, Path) else Path(value)
    return str(value)


def _plant_redo(part):
    names_before = part.configurations
    active_before = part.active_configuration
    with part.undo_group(SEEDED_REDO):
        part.add_configuration('Scratch')
    assert part.configurations == names_before + ('Scratch',)
    assert part.undo() is True
    assert part.configurations == names_before
    assert part.active_configuration == active_before
    assert part.redo_history == (SEEDED_REDO,)
    assert part.can_redo is True
    return part


def _populated_part(source_path: Path):
    """Default + Wide, live Default, factory pad, seeded redo.

    ``_source_path`` is fixture metadata matching what the runner
    attaches. There is no public source-path setter.
    """
    part = _part()
    _box(part)
    part.add_configuration(WIDE_CONFIG)
    part.set_override(WIDE_CONFIG, FEATURE_NAME, PARAM_NAME, WIDE_DEPTH_MM * mm)
    part._source_path = source_path
    _plant_redo(part)
    return part


def _history_picture(part):
    undo = tuple(part._undo_stack)
    redo = tuple(part._redo_stack)
    return {
        'undo': part.undo_history,
        'redo': part.redo_history,
        'can_undo': part.can_undo,
        'can_redo': part.can_redo,
        'undo_n': len(undo),
        'redo_n': len(redo),
        'dirty': bool(part._undo_group_dirty),
        'in_group': part.in_undo_group,
        'next_config_id': int(getattr(part, '_next_config_id', 1) or 1),
    }


def _live_picture(part):
    names = part.configurations
    overrides = {
        name: part.configuration_overrides(name) for name in names
    }
    pad = part.get_feature(FEATURE_NAME)
    return {
        'names': names,
        'active': part.active_configuration,
        'table': copy.deepcopy(part.configuration_table()),
        'overrides': overrides,
        'pad_depth_si': float(pad.params['depth_si']),
        'pad_suppressed': bool(pad.suppressed),
        'n_features': part.n_features,
        'counters': dict(part._counters),
        'resolved_default': float(
            part.resolved_param(
                FEATURE_NAME, PARAM_NAME, config=DEFAULT_NAME)),
        'resolved_wide': float(
            part.resolved_param(
                FEATURE_NAME, PARAM_NAME, config=WIDE_CONFIG)),
        'history': _history_picture(part),
    }


def _assert_live_unchanged(part, before):
    after = _live_picture(part)
    assert after['names'] == before['names']
    assert after['active'] == before['active']
    assert after['table'] == before['table']
    assert after['overrides'] == before['overrides']
    assert after['pad_depth_si'] == pytest.approx(before['pad_depth_si'])
    assert after['pad_suppressed'] is before['pad_suppressed']
    assert after['n_features'] == before['n_features']
    assert after['counters'] == before['counters']
    assert after['resolved_default'] == pytest.approx(before['resolved_default'])
    assert after['resolved_wide'] == pytest.approx(before['resolved_wide'])
    assert after['history'] == before['history']


def _assert_parsed_winner(payload, config_name, depth_si):
    assert len(payload['rows']) == 1
    row = payload['rows'][0]
    assert row['name'] == config_name
    depth = row['params'][FEATURE_NAME][PARAM_NAME]
    assert _depth_si(depth) == pytest.approx(depth_si)


def _assert_applied_winner(part, config_name, depth_si):
    assert part.active_configuration == config_name
    assert config_name in part.configurations
    assert WIDE_CONFIG in part.configurations
    assert part.get_feature(FEATURE_NAME).params['depth_si'] == pytest.approx(
        depth_si)
    assert part.resolved_param(
        FEATURE_NAME, PARAM_NAME, config=config_name
    ) == pytest.approx(depth_si)
    assert part.resolved_param(
        FEATURE_NAME, PARAM_NAME, config=WIDE_CONFIG
    ) == pytest.approx(WIDE_DEPTH_SI)
    assert part.resolved_param(
        FEATURE_NAME, PARAM_NAME, config=DEFAULT_NAME
    ) == pytest.approx(FACTORY_DEPTH_SI)


def _make_roots(tmp_path: Path):
    source_dir = tmp_path / 'source_root'
    caller_dir = tmp_path / 'caller_root'
    cwd_dir = tmp_path / 'cwd_root'
    explicit_dir = tmp_path / 'explicit_root'
    base_dir = tmp_path / 'kenforma_base_root'
    file_dir = tmp_path / 'file_root'
    for directory in (
            source_dir, caller_dir, cwd_dir, explicit_dir, base_dir, file_dir):
        directory.mkdir()
    source_file = source_dir / SOURCE_FILE_NAME
    source_file.write_text(
        '# Classification: UNCONTROLLED\n', encoding='utf-8')
    caller_script = caller_dir / CALLER_SCRIPT_NAME
    caller_script.write_text(_CALLER_SOURCE, encoding='utf-8')
    (base_dir / SOURCE_FILE_NAME).write_text(
        '# Classification: UNCONTROLLED\n', encoding='utf-8')
    return {
        'source_dir': source_dir,
        'caller_dir': caller_dir,
        'cwd_dir': cwd_dir,
        'explicit_dir': explicit_dir,
        'base_dir': base_dir,
        'file_dir': file_dir,
        'source_file': source_file,
        'caller_script': caller_script,
    }


def _run_in_script(
        *,
        script_path: Path,
        action: str,
        part,
        table,
        active=None,
        kenforma_base=None,
):
    """compile/exec a real script frame whose globals contain __file__."""
    script_path.parent.mkdir(parents=True, exist_ok=True)
    if not script_path.is_file():
        script_path.write_text(_CALLER_SOURCE, encoding='utf-8')
    ns = {
        '__name__': 'apply_table',
        '__file__': str(script_path.resolve()),
        '__builtins__': __builtins__,
        'action': action,
        'part': part,
        'table': table,
        'active': active,
    }
    if kenforma_base is not None:
        ns['__kenforma_base__'] = kenforma_base
    code = compile(
        script_path.read_text(encoding='utf-8'),
        str(script_path.resolve()),
        'exec',
    )
    exec(code, ns)
    caught = ns.get('caught')
    if caught is not None:
        raise caught
    return ns


def _load_helper(script_path: Path, monkeypatch):
    script_path.write_text(_HELPER_SOURCE, encoding='utf-8')
    spec = importlib.util.spec_from_file_location(HELPER_MODULE, script_path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, HELPER_MODULE, module)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


# source / caller / cwd present → expected configuration and SI depth.
_PRECEDENCE_CASES = (
    pytest.param(
        True, True, True, SOURCE_CONFIG, SOURCE_DEPTH_SI,
        id='all-three-present-source-wins',
    ),
    pytest.param(
        False, True, True, CALLER_CONFIG, CALLER_DEPTH_SI,
        id='source-absent-caller-wins-over-cwd',
    ),
    pytest.param(
        False, False, True, CWD_CONFIG, CWD_DEPTH_SI,
        id='source-and-caller-absent-cwd-wins',
    ),
)


class TestThreeRootPrecedence:
    @pytest.mark.parametrize('as_path', [False, True], ids=['str', 'Path'])
    @pytest.mark.parametrize('action', ['parse', 'design_table'])
    @pytest.mark.parametrize(
        'source_present, caller_present, cwd_present, winner, depth_si',
        _PRECEDENCE_CASES,
    )
    def test_relative_basename_selects_documented_winner(
            self, tmp_path, monkeypatch, as_path, action,
            source_present, caller_present, cwd_present, winner, depth_si):
        roots = _make_roots(tmp_path)
        if source_present:
            _write_csv(roots['source_dir'], SOURCE_CONFIG, SOURCE_DEPTH_MM)
        if caller_present:
            _write_csv(roots['caller_dir'], CALLER_CONFIG, CALLER_DEPTH_MM)
        if cwd_present:
            _write_csv(roots['cwd_dir'], CWD_CONFIG, CWD_DEPTH_MM)
        part = _populated_part(roots['source_file'])
        table = _table_arg(as_path, CSV_BASENAME)
        before = _live_picture(part)
        frozen = _csv_tree(tmp_path)
        monkeypatch.chdir(roots['cwd_dir'])

        ns = _run_in_script(
            script_path=roots['caller_script'],
            action=action,
            part=part,
            table=table,
            active=None if action == 'parse' else winner,
        )
        assert _csv_tree(tmp_path) == frozen

        if action == 'parse':
            _assert_parsed_winner(ns['parsed'], winner, depth_si)
            _assert_live_unchanged(part, before)
        else:
            _assert_applied_winner(part, winner, depth_si)

    @pytest.mark.parametrize('as_path', [False, True], ids=['str', 'Path'])
    def test_apply_design_table_caller_wins_over_cwd(
            self, tmp_path, monkeypatch, as_path):
        roots = _make_roots(tmp_path)
        _write_csv(roots['caller_dir'], CALLER_CONFIG, CALLER_DEPTH_MM)
        _write_csv(roots['cwd_dir'], CWD_CONFIG, CWD_DEPTH_MM)
        part = _populated_part(roots['source_file'])
        table = _table_arg(as_path, CSV_BASENAME)
        frozen = _csv_tree(tmp_path)
        monkeypatch.chdir(roots['cwd_dir'])

        _run_in_script(
            script_path=roots['caller_script'],
            action='apply_design_table',
            part=part,
            table=table,
            active=CALLER_CONFIG,
        )
        assert _csv_tree(tmp_path) == frozen
        _assert_applied_winner(part, CALLER_CONFIG, CALLER_DEPTH_SI)


class TestKenformaBaseOverFile:
    @pytest.mark.parametrize('base_form', ['directory', 'file'])
    @pytest.mark.parametrize('action', ['parse', 'design_table'])
    def test_kenforma_base_wins_over_conflicting_file(
            self, tmp_path, monkeypatch, base_form, action):
        roots = _make_roots(tmp_path)
        _write_csv(roots['base_dir'], BASE_CONFIG, BASE_DEPTH_MM)
        _write_csv(roots['file_dir'], FILE_CONFIG, FILE_DEPTH_MM)
        _write_csv(roots['cwd_dir'], CWD_CONFIG, CWD_DEPTH_MM)
        file_script = roots['file_dir'] / CALLER_SCRIPT_NAME
        file_script.write_text(_CALLER_SOURCE, encoding='utf-8')
        if base_form == 'directory':
            kenforma_base = str(roots['base_dir'].resolve())
        else:
            kenforma_base = str(
                (roots['base_dir'] / SOURCE_FILE_NAME).resolve())
        part = _populated_part(roots['source_file'])
        table = CSV_BASENAME
        before = _live_picture(part)
        frozen = _csv_tree(tmp_path)
        monkeypatch.chdir(roots['cwd_dir'])

        ns = _run_in_script(
            script_path=file_script,
            action=action,
            part=part,
            table=table,
            active=None if action == 'parse' else BASE_CONFIG,
            kenforma_base=kenforma_base,
        )
        assert _csv_tree(tmp_path) == frozen
        if action == 'parse':
            _assert_parsed_winner(ns['parsed'], BASE_CONFIG, BASE_DEPTH_SI)
            _assert_live_unchanged(part, before)
        else:
            _assert_applied_winner(part, BASE_CONFIG, BASE_DEPTH_SI)


class TestExplicitAbsolutePath:
    @pytest.mark.parametrize('as_path', [False, True], ids=['str', 'Path'])
    @pytest.mark.parametrize('action', ['parse', 'design_table'])
    def test_existing_absolute_selects_that_file(
            self, tmp_path, monkeypatch, as_path, action):
        roots = _make_roots(tmp_path)
        _write_csv(roots['source_dir'], SOURCE_CONFIG, SOURCE_DEPTH_MM)
        _write_csv(roots['caller_dir'], CALLER_CONFIG, CALLER_DEPTH_MM)
        _write_csv(roots['cwd_dir'], CWD_CONFIG, CWD_DEPTH_MM)
        explicit = _write_csv(
            roots['explicit_dir'], EXPLICIT_CONFIG, EXPLICIT_DEPTH_MM)
        part = _populated_part(roots['source_file'])
        table = _table_arg(as_path, explicit)
        before = _live_picture(part)
        frozen = _csv_tree(tmp_path)
        monkeypatch.chdir(roots['cwd_dir'])

        ns = _run_in_script(
            script_path=roots['caller_script'],
            action=action,
            part=part,
            table=table,
            active=None if action == 'parse' else EXPLICIT_CONFIG,
        )
        assert _csv_tree(tmp_path) == frozen
        if action == 'parse':
            _assert_parsed_winner(
                ns['parsed'], EXPLICIT_CONFIG, EXPLICIT_DEPTH_SI)
            _assert_live_unchanged(part, before)
        else:
            _assert_applied_winner(part, EXPLICIT_CONFIG, EXPLICIT_DEPTH_SI)

    @pytest.mark.parametrize('as_path', [False, True], ids=['str', 'Path'])
    @pytest.mark.parametrize('action', ['parse', 'design_table'])
    def test_missing_absolute_refuses_same_basename_elsewhere(
            self, tmp_path, monkeypatch, as_path, action):
        roots = _make_roots(tmp_path)
        _write_csv(roots['source_dir'], SOURCE_CONFIG, SOURCE_DEPTH_MM)
        _write_csv(roots['caller_dir'], CALLER_CONFIG, CALLER_DEPTH_MM)
        _write_csv(roots['cwd_dir'], CWD_CONFIG, CWD_DEPTH_MM)
        missing = (tmp_path / 'absent_root' / CSV_BASENAME).resolve()
        assert not missing.exists()
        part = _populated_part(roots['source_file'])
        table = _table_arg(as_path, missing)
        before = _live_picture(part)
        frozen = _csv_tree(tmp_path)
        monkeypatch.chdir(roots['cwd_dir'])

        with pytest.raises(FileNotFoundError) as excinfo:
            _run_in_script(
                script_path=roots['caller_script'],
                action=action,
                part=part,
                table=table,
                active=SOURCE_CONFIG,
            )
        assert type(excinfo.value) is FileNotFoundError
        assert str(excinfo.value) == _expected_not_found(table)
        assert _csv_tree(tmp_path) == frozen
        _assert_live_unchanged(part, before)


class TestMissingPathsRefuse:
    @pytest.mark.parametrize('as_path', [False, True], ids=['str', 'Path'])
    @pytest.mark.parametrize('action', ['parse', 'design_table'])
    def test_missing_relative_refuses_and_leaves_part(
            self, tmp_path, monkeypatch, as_path, action):
        roots = _make_roots(tmp_path)
        part = _populated_part(roots['source_file'])
        table = _table_arg(as_path, CSV_BASENAME)
        before = _live_picture(part)
        frozen = _csv_tree(tmp_path)
        monkeypatch.chdir(roots['cwd_dir'])

        with pytest.raises(FileNotFoundError) as excinfo:
            _run_in_script(
                script_path=roots['caller_script'],
                action=action,
                part=part,
                table=table,
                active=SOURCE_CONFIG,
            )
        assert type(excinfo.value) is FileNotFoundError
        assert str(excinfo.value) == _expected_not_found(table)
        assert _csv_tree(tmp_path) == frozen
        _assert_live_unchanged(part, before)


class TestImportedCallerModule:
    def test_imported_helper_caller_wins_over_cwd(
            self, tmp_path, monkeypatch):
        roots = _make_roots(tmp_path)
        _write_csv(roots['caller_dir'], CALLER_CONFIG, CALLER_DEPTH_MM)
        _write_csv(roots['cwd_dir'], CWD_CONFIG, CWD_DEPTH_MM)
        helper_path = roots['caller_dir'] / 'pad_table_helper.py'
        helper = _load_helper(helper_path, monkeypatch)
        part = _populated_part(roots['source_file'])
        table = CSV_BASENAME
        frozen = _csv_tree(tmp_path)
        monkeypatch.chdir(roots['cwd_dir'])

        helper.run('design_table', part, table, active=CALLER_CONFIG)

        assert _csv_tree(tmp_path) == frozen
        _assert_applied_winner(part, CALLER_CONFIG, CALLER_DEPTH_SI)
        assert HELPER_MODULE in sys.modules
        assert Path(helper.__file__).resolve() == helper_path.resolve()

    def test_imported_helper_parse_does_not_mutate_part_or_input(
            self, tmp_path, monkeypatch):
        roots = _make_roots(tmp_path)
        _write_csv(roots['caller_dir'], CALLER_CONFIG, CALLER_DEPTH_MM)
        _write_csv(roots['cwd_dir'], CWD_CONFIG, CWD_DEPTH_MM)
        helper_path = roots['caller_dir'] / 'pad_table_helper.py'
        helper = _load_helper(helper_path, monkeypatch)
        part = _populated_part(roots['source_file'])
        table = Path(CSV_BASENAME)
        before = _live_picture(part)
        frozen = _csv_tree(tmp_path)
        monkeypatch.chdir(roots['cwd_dir'])

        payload = helper.run('parse', part, table)

        assert _csv_tree(tmp_path) == frozen
        _assert_parsed_winner(payload, CALLER_CONFIG, CALLER_DEPTH_SI)
        _assert_live_unchanged(part, before)
