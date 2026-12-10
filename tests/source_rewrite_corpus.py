"""Shared source-rewrite corpus. Other editing-dialog PRs import this.

The ``source_rewrite_cases`` fixture in tests/conftest.py yields the
tuple. Messages are string literals so mutating production copy fails
a test (Decision 5).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

from kenforma.ui.picking import Refusal
from kenforma.ui._source_rewrite import first_unit_conflict


@dataclass(frozen=True)
class SourceRewriteCase:
    """One corpus row."""

    name: str
    group: str
    source: str = ''
    payload: dict = field(default_factory=dict)


def _conflict_source(body: str) -> str:
    return (
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        f'{body}'
        'part = Part(name="block")\n'
    )


_RADIAN_BARE = (
    'from kenforma.units import UnitSystem, radian\n'
    'part = Part(name="p", units=UnitSystem("mm", "radian"))\n'
)
_RADIAN_QUALIFIED = (
    'import kenforma.units as u\n'
    'from kenforma.part import Part\n'
    'part = Part(name="p", units=u.UnitSystem("mm", "radian"))\n'
)
_QUANTITIES = (
    'import kenforma.units as quantities\n'
    'from kenforma.part import Part\n'
    'part = Part(name="p")\n'
)

# UXC HIGH-1: rebound module alias silently doubled 16 mm → 32 mm.
_ALIAS_DOUBLE = (
    'import kenforma.units as u\n'
    'from types import SimpleNamespace\n'
    'u = SimpleNamespace(mm=2 * u.mm)\n'
)


def source_rewrite_corpus() -> tuple[SourceRewriteCase, ...]:
    return _CORPUS


def assert_quantity_emitter(emit):
    """``emit(source, value, unit) -> (new_source, fragment) | Refusal``."""
    for case in source_rewrite_corpus():
        if case.group != 'quantity_emit':
            continue
        got = emit(case.source, case.payload['value'], case.payload['unit'])
        expected = case.payload['fragment']
        if isinstance(got, tuple):
            text, fragment = got
            assert fragment == expected, (
                f'{case.name}: expected {expected!r}, got {fragment!r}')
            parsed = ast.parse(text)
            assert parsed is not None
            assert 'from kenforma.units import quantities.' not in text
        else:
            raise AssertionError(
                f'{case.name}: emitter refused {got!r}, expected {expected!r}')


def assert_conflict_refuses(inspect=None):
    """Required refuse-on-conflict corpus. Pins are string literals."""
    fn = inspect or first_unit_conflict
    for case in source_rewrite_corpus():
        if case.group != 'conflict':
            continue
        got = fn(case.source)
        assert isinstance(got, Refusal), f'{case.name}: expected Refusal'
        assert str(got) == case.payload['message'], (
            f'{case.name}: expected {case.payload["message"]!r}, '
            f'got {str(got)!r}')


_CORPUS = (
    # Item 4 / 15 — quantity emit (tiny, inch, degree, qualified)
    SourceRewriteCase(
        'neg_two_mm_bare', 'quantity_emit', _RADIAN_BARE,
        {'value': -2, 'unit': 'mm', 'fragment': '-2.0 * mm'},
    ),
    SourceRewriteCase(
        'tiny_mm_bare', 'quantity_emit', _RADIAN_BARE,
        {'value': 0.00001, 'unit': 'mm', 'fragment': '1e-05 * mm'},
    ),
    SourceRewriteCase(
        'tiny_mm_qualified', 'quantity_emit', _RADIAN_QUALIFIED,
        {'value': 0.00001, 'unit': 'mm', 'fragment': '1e-05 * u.mm'},
    ),
    SourceRewriteCase(
        'half_inch_bare', 'quantity_emit', _RADIAN_BARE,
        {'value': 0.5, 'unit': 'inch', 'fragment': '0.5 * inch'},
    ),
    SourceRewriteCase(
        'half_inch_qualified', 'quantity_emit', _RADIAN_QUALIFIED,
        {'value': 0.5, 'unit': 'inch', 'fragment': '0.5 * u.inch'},
    ),
    SourceRewriteCase(
        'thirty_deg_bare_radian_doc', 'quantity_emit', _RADIAN_BARE,
        {'value': 30, 'unit': 'degree', 'fragment': '30.0 * degree'},
    ),
    SourceRewriteCase(
        'thirty_deg_qualified_radian_doc', 'quantity_emit', _RADIAN_QUALIFIED,
        {'value': 30, 'unit': 'degree', 'fragment': '30.0 * u.degree'},
    ),
    SourceRewriteCase(
        'tiny_quantities_mm', 'quantity_emit', _QUANTITIES,
        {'value': 0.00001, 'unit': 'mm', 'fragment': '1e-05 * quantities.mm'},
    ),
    # Item 16 — conflicts (literal messages)
    SourceRewriteCase(
        'degree_as_a_then_radian_as_a', 'conflict',
        _conflict_source(
            'from kenforma.units import degree as a\n'
            'from kenforma.units import radian as a\n'),
        {'message': (
            "Unit name 'a' is bound to 'degree' and later to 'radian' "
            '(line 4: from kenforma.units import radian as a). '
            'A rebound or second alias before the insertion point is '
            'refused. Nothing was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'rebind_a_times_a', 'conflict',
        _conflict_source(
            'from kenforma.units import degree as a\n'
            'a = 2 * a\n'),
        {'message': (
            "Unit name 'a' is rebound before the insertion point "
            '(line 4: a = 2 * a). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'rebind_L_times_L', 'conflict',
        _conflict_source(
            'from kenforma.units import inch as L\n'
            'L = 2 * L\n'),
        {'message': (
            "Unit name 'L' is rebound before the insertion point "
            '(line 4: L = 2 * L). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'rebind_inch_to_3', 'conflict',
        _conflict_source(
            'from kenforma.units import inch\n'
            'inch = 3\n'),
        {'message': (
            "Unit name 'inch' is rebound before the insertion point "
            '(line 4: inch = 3). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'inch_as_mm', 'conflict',
        _conflict_source('from kenforma.units import inch as mm\n'),
        {'message': (
            "Misleading unit alias 'inch' as 'mm' "
            '(line 3: from kenforma.units import inch as mm). '
            'The display label is the canonical unit. Import the unit '
            'under its own name, not as another unit.'
        )},
    ),
    SourceRewriteCase(
        'mm_as_inch', 'conflict',
        _conflict_source('from kenforma.units import mm as inch\n'),
        {'message': (
            "Misleading unit alias 'mm' as 'inch' "
            '(line 3: from kenforma.units import mm as inch). '
            'The display label is the canonical unit. Import the unit '
            'under its own name, not as another unit.'
        )},
    ),
    SourceRewriteCase(
        'bogus_as_radian', 'conflict',
        _conflict_source('from kenforma.units import bogus as radian\n'),
        {'message': (
            "Misleading unit alias 'bogus' as 'radian' "
            '(line 3: from kenforma.units import bogus as radian). '
            'The display label is the canonical unit. Import the unit '
            'under its own name, not as another unit.'
        )},
    ),
    # Item 17 / LEAD — degree as rad is a misleading alias
    SourceRewriteCase(
        'degree_as_rad', 'conflict',
        _conflict_source('from kenforma.units import degree as rad\n'),
        {'message': (
            "Misleading unit alias 'degree' as 'rad' "
            '(line 3: from kenforma.units import degree as rad). '
            'The display label is the canonical unit. Import the unit '
            'under its own name, not as another unit.'
        )},
    ),
    # HIGH 1 / UXC HIGH-1 — qualified module rebound
    SourceRewriteCase(
        'alias_rebind_simple_namespace', 'conflict',
        _ALIAS_DOUBLE,
        {'message': (
            "Unit name 'u' is rebound before the insertion point "
            '(line 3: u = SimpleNamespace(mm=2 * u.mm)). Leave imported '
            'units bound to themselves. A rebound such as `inch = 3` or '
            '`L=2*L` cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'alias_rebind_none', 'conflict',
        'import kenforma.units as u\nu = None\n',
        {'message': (
            "Unit name 'u' is rebound before the insertion point "
            '(line 2: u = None). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'alias_del_u', 'conflict',
        'import kenforma.units as u\ndel u\n',
        {'message': (
            "Unit name 'u' is rebound before the insertion point "
            '(line 2: del u). Leave imported units bound to themselves. '
            'A rebound such as `inch = 3` or `L=2*L` cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'alias_attr_u_mm', 'conflict',
        'import kenforma.units as u\nu.mm = u.inch\n',
        {'message': (
            "Unit name 'u.mm' is rebound before the insertion point "
            '(line 2: u.mm = u.inch). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'from_other_import_mm', 'conflict',
        'import kenforma.units as u\nfrom other import mm\n',
        {'message': (
            "Unit name 'mm' is rebound before the insertion point "
            '(line 2: from other import mm). Leave imported units bound '
            'to themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'dual_alias_u_v', 'conflict',
        'import kenforma.units as u\nimport kenforma.units as v\n',
        {'message': (
            "Unit name 'kenforma.units' is bound to 'u' and later to 'v' "
            '(line 2: import kenforma.units as v). A rebound or second '
            'alias before the insertion point is refused. Nothing was '
            'written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'sixteen_mm_two_aliases', 'conflict',
        (
            'import kenforma.units as u\n'
            'import kenforma.units as v\n'
            'u.mm = 2 * u.mm\n'
        ),
        {'message': (
            "Unit name 'kenforma.units' is bound to 'u' and later to 'v' "
            '(line 2: import kenforma.units as v). A rebound or second '
            'alias before the insertion point is refused. Nothing was '
            'written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'setattr_rebind_u_mm', 'conflict',
        'import kenforma.units as u\nsetattr(u, "mm", 2 * u.mm)\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: setattr(u, "mm", 2 * u.mm)). A rebound or second '
            'alias before the insertion point is refused. Nothing was '
            'written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'dialog_unchanged_u_mm_to_mm', 'conflict',
        (
            'import kenforma.units as u\n'
            'u.mm = u.inch\n'
            "part.set_prop('Width', 1 * u.mm)\n"
        ),
        {'message': (
            "Unit name 'u.mm' is rebound before the insertion point "
            '(line 2: u.mm = u.inch). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'globals_rebind_u', 'conflict',
        (
            'import kenforma.units as u\n'
            "globals()['u'] = None\n"
        ),
        {'message': (
            "This file mutates kenforma.units through an untrusted route "
            "(line 2: globals()['u'] = None). A rebound or second alias "
            'before the insertion point is refused. Nothing was written. '
            'Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'del_globals_u', 'conflict',
        "import kenforma.units as u\ndel globals()['u']\n",
        {'message': (
            "This file mutates kenforma.units through an untrusted route "
            "(line 2: del globals()['u']). A rebound or second alias "
            'before the insertion point is refused. Nothing was written. '
            'Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'locals_rebind_u', 'conflict',
        "import kenforma.units as u\nlocals()['u'] = None\n",
        {'message': (
            "This file mutates kenforma.units through an untrusted route "
            "(line 2: locals()['u'] = None). A rebound or second alias "
            'before the insertion point is refused. Nothing was written. '
            'Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'exec_mutation', 'conflict',
        'import kenforma.units as u\nexec("u.mm = u.inch")\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: exec("u.mm = u.inch")). A rebound or second alias '
            'before the insertion point is refused. Nothing was written. '
            'Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'eval_mutation', 'conflict',
        'import kenforma.units as u\neval("u.mm")\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: eval("u.mm")). A rebound or second alias before '
            'the insertion point is refused. Nothing was written. Edit '
            'the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'compile_call', 'conflict',
        'import kenforma.units as u\ncompile("u.mm", "<s>", "eval")\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: compile("u.mm", "<s>", "eval")). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'dunder_import', 'conflict',
        'u = __import__("kenforma.units")\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 1: u = __import__("kenforma.units")). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'vars_no_args', 'conflict',
        'import kenforma.units as u\nvars()["u"] = None\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: vars()["u"] = None). A rebound or second alias '
            'before the insertion point is refused. Nothing was written. '
            'Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'vars_unknown', 'conflict',
        'import kenforma.units as u\nvars(x)["mm"] = 1\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: vars(x)["mm"] = 1). A rebound or second alias '
            'before the insertion point is refused. Nothing was written. '
            'Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'nested_class_import', 'conflict',
        (
            'import kenforma.units as u\n'
            'class Holder:\n'
            '    import kenforma.units as inner\n'
            '    inner.mm = inner.inch\n'
        ),
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 3: import kenforma.units as inner). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'nested_function_import', 'conflict',
        (
            'def load():\n'
            '    import kenforma.units as inner\n'
            '    inner.mm = inner.inch\n'
        ),
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: import kenforma.units as inner). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'nested_function_setattr', 'conflict',
        (
            'def load():\n'
            '    import kenforma.units as inner\n'
            '    setattr(inner, "mm", inner.inch)\n'
        ),
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: import kenforma.units as inner). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'nested_class_setattr', 'conflict',
        (
            'class Holder:\n'
            '    import kenforma.units as inner\n'
            '    setattr(inner, "mm", inner.inch)\n'
        ),
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: import kenforma.units as inner). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'nested_function_vars', 'conflict',
        (
            'def load():\n'
            '    import kenforma.units as inner\n'
            '    vars(inner)["mm"] = inner.inch\n'
        ),
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: import kenforma.units as inner). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'nested_class_vars', 'conflict',
        (
            'class Holder:\n'
            '    import kenforma.units as inner\n'
            '    vars(inner)["mm"] = inner.inch\n'
        ),
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: import kenforma.units as inner). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'dict_update_bypass', 'conflict',
        'import kenforma.units as u\nu.__dict__.update(mm=u.inch)\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: u.__dict__.update(mm=u.inch)). A rebound or second '
            'alias before the insertion point is refused. Nothing was '
            'written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'unrelated_dict_update', 'conflict',
        _RADIAN_QUALIFIED + 'd = {}\nd.update(a=1)\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 5: d.update(a=1)). A rebound or second alias before '
            'the insertion point is refused. Nothing was written. Edit '
            'the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'module_alias_dict_update', 'conflict',
        'import kenforma.units as u\nv=u\nv.__dict__.update(mm=u.inch)\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 3: v.__dict__.update(mm=u.inch)). A rebound or second '
            'alias before the insertion point is refused. Nothing was '
            'written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'namespace_container_dict_update', 'conflict',
        (
            'import kenforma.units as u\n'
            'from types import SimpleNamespace\n'
            'v=SimpleNamespace(units=u)\n'
            'v.units.__dict__.update(mm=u.inch)\n'
        ),
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 4: v.units.__dict__.update(mm=u.inch)). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'indirect_vars_update', 'conflict',
        'import kenforma.units as u\nd = vars(u)\nd.update(mm=u.inch)\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: d = vars(u)). A rebound or second alias before '
            'the insertion point is refused. Nothing was written. Edit '
            'the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'indirect_dict_update', 'conflict',
        'import kenforma.units as u\nd = u.__dict__\nd.update(mm=u.inch)\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: d = u.__dict__). A rebound or second alias before '
            'the insertion point is refused. Nothing was written. Edit '
            'the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'indirect_vars_subscript', 'conflict',
        "import kenforma.units as u\nd = vars(u)\nd['mm'] = u.inch\n",
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: d = vars(u)). A rebound or second alias before '
            'the insertion point is refused. Nothing was written. Edit '
            'the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'builtin_alias_setattr', 'conflict',
        (
            'import kenforma.units as u\n'
            'from builtins import setattr as set_attr\n'
            'set_attr(u, "mm", u.inch)\n'
        ),
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 3: set_attr(u, "mm", u.inch)). A rebound or second '
            'alias before the insertion point is refused. Nothing was '
            'written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'builtin_alias_eval', 'conflict',
        (
            'import kenforma.units as u\n'
            'from builtins import eval as run_eval\n'
            'run_eval("u.mm = u.inch")\n'
        ),
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 3: run_eval("u.mm = u.inch")). A rebound or second '
            'alias before the insertion point is refused. Nothing was '
            'written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'vars_u_update', 'conflict',
        'import kenforma.units as u\nvars(u).update(mm=u.inch)\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: vars(u).update(mm=u.inch)). A rebound or second '
            'alias before the insertion point is refused. Nothing was '
            'written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'dict_update_vars_u', 'conflict',
        'import kenforma.units as u\ndict.update(vars(u), mm=u.inch)\n',
        {'message': (
            'This file mutates kenforma.units through an untrusted route '
            '(line 2: dict.update(vars(u), mm=u.inch)). A rebound or '
            'second alias before the insertion point is refused. Nothing '
            'was written. Edit the source by hand.'
        )},
    ),
    SourceRewriteCase(
        'match_as_mm', 'conflict',
        'from kenforma.units import mm\nmatch x:\n    case mm:\n        pass\n',
        {'message': (
            "Unit name 'mm' is rebound before the insertion point "
            '(line 3: case mm:). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'match_star_mm', 'conflict',
        'from kenforma.units import mm\nmatch x:\n    case [*mm]:\n        pass\n',
        {'message': (
            "Unit name 'mm' is rebound before the insertion point "
            '(line 3: case [*mm]:). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    SourceRewriteCase(
        'match_mapping_mm', 'conflict',
        'from kenforma.units import mm\nmatch x:\n    case {**mm}:\n        pass\n',
        {'message': (
            "Unit name 'mm' is rebound before the insertion point "
            '(line 3: case {**mm}:). Leave imported units bound to '
            'themselves. A rebound such as `inch = 3` or `L=2*L` '
            'cannot be written.'
        )},
    ),
    # Item 9 — shadowing
    SourceRewriteCase(
        'shadow_def_arg', 'shadow',
        'from kenforma.units import mm\ndef helper(mm):\n    return mm\n',
        {'message': (
            "Unit name 'mm' is shadowed in a local scope "
            '(line 2: def helper(mm):). A local binding of a unit name '
            'is a conservative refusal. Rename the local, or import the '
            'unit under its own name.'
        )},
    ),
    # Item 1 / 13 — references
    SourceRewriteCase(
        'unbound_sketch', 'reference',
        '',
        {'name': 'Missing', 'kind': 'sketch'},
    ),
    SourceRewriteCase(
        'rail_fn_not_catalog', 'catalog',
        (
            '@part.sketch(part.XY_plane, name="Rail")\n'
            'def rail_fn(sk):\n'
            '    return sk\n'
        ),
        {'name': 'rail_fn', 'kind': 'sketch'},
    ),
    SourceRewriteCase(
        'dead_branch_ghost', 'catalog',
        "if False:\n    part.extrude(s, depth=1 * mm, name='Ghost')\n",
        {'name': 'Ghost', 'kind': 'feature'},
    ),
    SourceRewriteCase(
        'plain_assign_rail', 'catalog',
        'Rail = 42\n',
        {'name': 'Rail', 'kind': 'sketch'},
    ),
    # Item 3 / HIGH 3 — overflow and underflow
    SourceRewriteCase(
        'pow_400', 'overflow',
        "part.set_prop('Width', 10**400 * mm)\n",
        {},
    ),
    SourceRewriteCase(
        'dead_branch_pow_400', 'overflow',
        "if False:\n    part.set_prop('Width', 10**400 * mm)\n",
        {},
    ),
    SourceRewriteCase(
        'underflow_1e_400', 'underflow',
        '1e-400',
        {'raw': '1e-400'},
    ),
    SourceRewriteCase(
        'conversion_underflow_mm_to_meter', 'underflow',
        '',
        {'value': 5e-324, 'src': 'mm', 'dst': 'meter'},
    ),
    SourceRewriteCase(
        'nan_literal', 'nonfinite',
        'nan',
        {'raw': 'nan'},
    ),
    SourceRewriteCase(
        'inf_literal', 'nonfinite',
        'inf',
        {'raw': 'inf'},
    ),
    # Item 8 — nested sign
    SourceRewriteCase(
        'nested_minus_minus_two', 'nested_sign',
        "part.set_prop('Width', -(-2 * mm))\n",
        {'display': '+2', 'magnitude': 2.0},
    ),
    # Item 12 — unexported
    SourceRewriteCase(
        'qualified_m_unexported', 'unexported',
        'import kenforma.units as u\n',
        {'unit': 'm'},
    ),
    # Item 18 — unitless skip of ambiguous length
    SourceRewriteCase(
        'ambiguous_mm_inch', 'unitless',
        'from kenforma.units import mm, inch\na = 1 * mm\nb = 1 * inch\n',
        {},
    ),
    # Item 2 — no-op
    SourceRewriteCase(
        'noop_same_source', 'noop',
        'part.fillet("Box.top", radius=1.0 * mm)\n',
        {},
    ),
    # Item 5 — mixed unit
    SourceRewriteCase(
        'mixed_inch_to_mm', 'mixed_unit',
        '',
        {'old': 'inch', 'new': 'mm', 'value': 10},
    ),
    # Item 6 — unicode offsets
    SourceRewriteCase(
        'utf8_cafe', 'unicode',
        "Café.loft(s1, s2)  # café guides='old'\n",
        {},
    ),
    # Item 7 — exceptions
    SourceRewriteCase(
        'rewrite_exception', 'exception',
        '',
        {},
    ),
    # Item 10 — display label vs spelling
    SourceRewriteCase(
        'inch_as_L_label', 'display_label',
        'from kenforma.units import inch as L, radian as a\n',
        {},
    ),
    # Item 11 — conversion when spelling matches kind
    SourceRewriteCase(
        'radian_as_a', 'conversion',
        'from kenforma.units import radian as a\n',
        {},
    ),
    # Item 14 — truncation
    SourceRewriteCase(
        'authored_many_decimals', 'truncation',
        '',
        {'authored': '1.23456789123'},
    ),
    # HIGH 4 — qualified authored spelling
    SourceRewriteCase(
        'quantities_mm_authored', 'qualified_edit',
        _QUANTITIES + "part.set_prop('Width', 1 * quantities.mm)\n",
        {'unit': 'quantities.mm'},
    ),
)
