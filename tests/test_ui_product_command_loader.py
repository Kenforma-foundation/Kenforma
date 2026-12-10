"""
tests/test_ui_product_command_loader.py
======================================
Feature-local Ctrl+K registration. Qt-free loader checks plus
offscreen palette wiring.

Synthetic providers are fixtures. Empty-package guarantees live on
an isolated synthetic namespace so a shipped ``cmd_*`` module does
not rewrite those pins. Discovery must not import a feature dialog,
construct Qt widgets, touch a document, or import OCC.
``QT_QPA_PLATFORM=offscreen`` grabs are a 2D Qt paint, not a
laptop/GL proof.
"""

from __future__ import annotations

import importlib
import importlib.machinery
import os
import pkgutil
import random
import sys
import time
import types
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from types import SimpleNamespace

import pytest

from kenforma.ui.command_palette import BoundCommand, bind_catalog
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    MODE_SKETCH,
    MODE_SOLID,
    PALETTE_COMMANDS,
    PALETTE_MODE_DRAWING,
    CommandSpec,
    empty_query_commands,
    filter_commands,
)
from kenforma.ui.product_command_loader import (
    MODULE_NAME_RE,
    PACKAGE_NAME,
    PROVIDERS_ATTR,
    ProductCommand,
    ProductCommandError,
    _clear_product_command_cache,
    _normalized_title,
    _order_product_commands,
    _shipped_command_identities,
    discover_product_commands,
)
from kenforma.ui.product_extrude_conditions import (
    KEY_CUT_CONDITIONS,
    KEY_EXTRUDE_CONDITIONS,
    TITLE_CUT_CONDITIONS,
    TITLE_EXTRUDE_CONDITIONS,
)


SYNTH_KEY = 'ui00_synth_probe'  # gitleaks:allow
SYNTH_TITLE = 'UI00 Synth Probe'
SYNTH_REASON = 'Need a part before UI00 Synth Probe.'
_ORDER_PAYLOAD = (
    ('kenforma.ui.product_commands.cmd_10_zeta',
     ((2, 'z2', 'Z2'), (1, 'z1', 'Z1'))),
    ('kenforma.ui.product_commands.cmd_02_alpha',
     ((0, 'a', 'A'),)),
    ('kenforma.ui.product_commands.cmd_02_beta',
     ((3, 'b', 'B'), (3, 'c', 'C'))),
)
_ORDER_EXPECTED = (
    ('kenforma.ui.product_commands.cmd_02_alpha', 0, 'a'),
    ('kenforma.ui.product_commands.cmd_02_beta', 3, 'b'),
    ('kenforma.ui.product_commands.cmd_02_beta', 3, 'c'),
    ('kenforma.ui.product_commands.cmd_10_zeta', 1, 'z1'),
    ('kenforma.ui.product_commands.cmd_10_zeta', 2, 'z2'),
)


def _nop_bind(_window):
    return lambda: None


def _cmd(rank, key, title, **kwargs):
    bind = kwargs.pop('bind', _nop_bind)
    return ProductCommand(
        rank=rank,
        spec=CommandSpec(key, title, **kwargs.pop('spec_kwargs', {})),
        bind=bind,
        **kwargs,
    )


def _shuffled_order(seed, payload):
    """Child-process total-order probe. Must stay picklable."""
    import random as _random

    from kenforma.ui.primary_chrome import CommandSpec as _Spec
    from kenforma.ui.product_command_loader import (
        ProductCommand as _PC,
        _order_product_commands as _order,
    )

    def bind(_window):
        return lambda: None

    rng = _random.Random(seed)
    rows = list(payload)
    rng.shuffle(rows)
    loaded = []
    for fqmn, cmds in rows:
        cmds = list(cmds)
        rng.shuffle(cmds)
        loaded.append((
            fqmn,
            tuple(
                _PC(rank=rank, spec=_Spec(key, title), bind=bind)
                for rank, key, title in cmds
            ),
        ))
    ordered = _order(loaded)
    return [(cmd.origin, cmd.rank, cmd.spec.key) for cmd in ordered]


def _install_modules(monkeypatch, mapping, *, shuffle_seed=None):
    """``mapping`` is ``{fqmn: PRODUCT_COMMANDS}``; read live on each call."""

    def _module_for(fqmn):
        mod = sys.modules.get(fqmn)
        if mod is None or getattr(mod, PROVIDERS_ATTR, None) is not mapping.get(fqmn):
            mod = types.ModuleType(fqmn)
            setattr(mod, PROVIDERS_ATTR, mapping[fqmn])
            monkeypatch.setitem(sys.modules, fqmn, mod)
        else:
            setattr(mod, PROVIDERS_ATTR, mapping[fqmn])
        return mod

    def fake_iter(_paths, prefix=''):
        order = list(mapping)
        if shuffle_seed is not None:
            random.Random(shuffle_seed).shuffle(order)
        for fqmn in order:
            _module_for(fqmn)
            yield pkgutil.ModuleInfo(None, fqmn, False)

    real_import = importlib.import_module

    def fake_import(name, package=None):
        if name in mapping:
            return _module_for(name)
        return real_import(name, package)

    monkeypatch.setattr(pkgutil, 'iter_modules', fake_iter)
    monkeypatch.setattr(importlib, 'import_module', fake_import)


def _provider_messages(caplog):
    return [rec.getMessage() for rec in caplog.records
            if rec.name == 'kenforma.ui.product_command_loader']


@pytest.fixture(autouse=True)
def _reset_discovery_cache():
    _clear_product_command_cache()
    yield
    _clear_product_command_cache()
    for name in list(sys.modules):
        if (name.startswith(PACKAGE_NAME + '.cmd_')
                or name in ('ui00_synth_dialog',
                            'kenforma.ui.product_freeze_dialog')):
            sys.modules.pop(name, None)


def _install_empty_provider_namespace(monkeypatch, tmp_path):
    """Isolate empty-package pins from the installed ``cmd_*`` modules."""
    name = 'kenforma.ui._synth_empty_product_commands'
    pkg_dir = tmp_path / '_synth_empty_product_commands'
    pkg_dir.mkdir()
    (pkg_dir / '__init__.py').write_text(
        '# synthetic empty product-command namespace\n',
        encoding='utf-8')
    spec = importlib.machinery.ModuleSpec(name, None, is_package=True)
    spec.submodule_search_locations = [str(pkg_dir)]
    mod = types.ModuleType(name)
    mod.__path__ = spec.submodule_search_locations
    mod.__file__ = str(pkg_dir / '__init__.py')
    mod.__spec__ = spec
    monkeypatch.setitem(sys.modules, name, mod)
    monkeypatch.setattr(
        'kenforma.ui.product_command_loader.PACKAGE_NAME', name)
    _clear_product_command_cache()
    return name


class TestEmptyPackageBaseline:
    def test_package_ships_no_cmd_modules(self, monkeypatch, tmp_path):
        name = _install_empty_provider_namespace(monkeypatch, tmp_path)
        package = importlib.import_module(name)
        cmd_modules = [
            info.name for info in pkgutil.iter_modules(
                package.__path__, package.__name__ + '.')
            if info.name.rsplit('.', 1)[-1].startswith('cmd_')
        ]
        assert cmd_modules == []
        assert MODULE_NAME_RE.pattern == r'^cmd_[0-9]+_[a-z][a-z0-9_]*$'

    @pytest.mark.timing
    def test_empty_discovery_is_cached_and_qt_free(
            self, monkeypatch, tmp_path):
        _install_empty_provider_namespace(monkeypatch, tmp_path)
        constructed = []
        occ_before = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        dialog = 'kenforma.ui.product_extrude_conditions_dialog'
        sys.modules.pop(dialog, None)
        imports = {'n': 0}
        real_import = importlib.import_module

        def counting_import(name, package=None):
            if name.startswith(PACKAGE_NAME + '.cmd_'):
                imports['n'] += 1
            return real_import(name, package)

        monkey = pytest.MonkeyPatch()
        monkey.setattr(importlib, 'import_module', counting_import)
        try:
            try:
                from PyQt6.QtWidgets import QDialog, QWidget

                monkey.setattr(
                    QDialog, '__init__',
                    lambda *a, **k: constructed.append('QDialog'))
                monkey.setattr(
                    QWidget, '__init__',
                    lambda *a, **k: constructed.append('QWidget'))
            except ImportError:
                pass
            t0 = time.perf_counter()
            first = discover_product_commands()
            cold = time.perf_counter() - t0
            t1 = time.perf_counter()
            second = discover_product_commands()
            warm = time.perf_counter() - t1
        finally:
            monkey.undo()
        print(
            f'empty baseline discovery cold={cold:.6f}s '
            f'warm={warm:.6f}s cmd_imports={imports["n"]}'
        )
        assert first == ()
        assert second is first
        assert imports['n'] == 0
        assert constructed == []
        assert dialog not in sys.modules
        occ_after = {
            name for name in sys.modules
            if name == 'OCC' or name.startswith('OCC.')
        }
        assert occ_after == occ_before
        assert cold >= 0.0 and warm >= 0.0

    def test_bind_catalog_is_noop_with_zero_providers(
            self, monkeypatch, tmp_path):
        _install_empty_provider_namespace(monkeypatch, tmp_path)
        assert COMMAND_REGISTRY is PALETTE_COMMANDS
        snap = tuple(
            (cmd.id, cmd.title, cmd.shortcut, tuple(sorted(cmd.contexts)))
            for cmd in COMMAND_REGISTRY
        )
        window = SimpleNamespace()
        first = bind_catalog(window)
        second = bind_catalog(window)
        assert COMMAND_REGISTRY is PALETTE_COMMANDS
        assert tuple(
            (cmd.id, cmd.title, cmd.shortcut, tuple(sorted(cmd.contexts)))
            for cmd in COMMAND_REGISTRY
        ) == snap
        keys = [row.spec.key for row in first]
        assert keys == [row.spec.key for row in second]
        titles = [row.spec.title for row in first]
        assert TITLE_EXTRUDE_CONDITIONS in titles
        assert TITLE_CUT_CONDITIONS in titles
        by_key = {row.spec.key: row for row in first}
        assert KEY_EXTRUDE_CONDITIONS in by_key
        assert KEY_CUT_CONDITIONS in by_key
        assert by_key[KEY_EXTRUDE_CONDITIONS].spec.contexts == frozenset(
            ('part', 'assembly'))
        assert by_key[KEY_CUT_CONDITIONS].spec.contexts == frozenset(
            ('part', 'assembly'))
        dialog = 'kenforma.ui.product_extrude_conditions_dialog'
        sys.modules.pop(dialog, None)
        freeze_dialog = 'kenforma.ui.product_freeze_dialog'
        sys.modules.pop(freeze_dialog, None)
        bind_catalog(window)
        assert dialog not in sys.modules
        assert freeze_dialog not in sys.modules


class TestInstalledProviders:
    def test_freeze_provider_is_discovered_once_without_inventory_pin(self):
        found = discover_product_commands(force=True)
        freeze = [
            cmd for cmd in found
            if cmd.origin.endswith('.cmd_27_freeze')
        ]
        assert len(freeze) == 1
        cmd = freeze[0]
        assert cmd.spec.key == 'freeze_features'
        assert cmd.spec.title == 'Freeze Features…'
        keys = [row.spec.key for row in found]
        assert keys.count('freeze_features') == 1
        sys.modules.pop('kenforma.ui.product_freeze_dialog', None)
        window = SimpleNamespace()
        trigger = cmd.bind(window)
        assert callable(trigger)
        assert 'kenforma.ui.product_freeze_dialog' not in sys.modules


class TestTotalOrder:
    def test_fqmn_then_rank_then_key(self):
        loaded = [
            (fqmn, tuple(_cmd(rank, key, title) for rank, key, title in cmds))
            for fqmn, cmds in _ORDER_PAYLOAD
        ]
        found = [
            (cmd.origin, cmd.rank, cmd.spec.key)
            for cmd in _order_product_commands(loaded)
        ]
        assert found == list(_ORDER_EXPECTED)

    def test_in_process_shuffles_agree(self):
        payload = list(_ORDER_PAYLOAD)
        expected = _shuffled_order(0, payload)
        assert expected == list(_ORDER_EXPECTED)
        for seed in range(1, 24):
            assert _shuffled_order(seed, payload) == expected

    def test_shuffled_order_agrees_across_processes(self):
        ctx = get_context('fork')
        seeds = (1, 2, 3, 4, 5, 6, 7, 8)
        with ProcessPoolExecutor(max_workers=4, mp_context=ctx) as pool:
            found = list(pool.map(
                _shuffled_order, seeds, [_ORDER_PAYLOAD] * len(seeds)))
        assert found
        assert all(row == list(_ORDER_EXPECTED) for row in found)


class TestDiscovery:
    def test_pkgutil_order_does_not_change_result(self, monkeypatch):
        mapping = {
            'kenforma.ui.product_commands.cmd_10_zeta': (
                _cmd(2, 'z2', 'Z2'), _cmd(1, 'z1', 'Z1'),
            ),
            'kenforma.ui.product_commands.cmd_02_alpha': (
                _cmd(0, 'a', 'A'),
            ),
            'kenforma.ui.product_commands.cmd_02_beta': (
                _cmd(3, 'b', 'B'), _cmd(3, 'c', 'C'),
            ),
        }
        results = []
        for seed in (0, 1, 7, 13, 99):
            _clear_product_command_cache()
            _install_modules(monkeypatch, mapping, shuffle_seed=seed)
            found = [
                (cmd.origin, cmd.rank, cmd.spec.key)
                for cmd in discover_product_commands(force=True)
            ]
            results.append(found)
        assert results
        assert all(row == list(_ORDER_EXPECTED) for row in results)

    def test_bind_is_not_called_during_discovery(self, monkeypatch):
        calls = []

        def bind(window):
            calls.append(window)
            return lambda: None

        mapping = {
            'kenforma.ui.product_commands.cmd_01_probe': (
                _cmd(0, 'probe', 'Probe', bind=bind),
            ),
        }
        _install_modules(monkeypatch, mapping, shuffle_seed=3)
        found = discover_product_commands(force=True)
        assert [cmd.spec.key for cmd in found] == ['probe']
        assert calls == []

    def test_cache_is_immutable_discovery_only(self, monkeypatch):
        mapping = {
            'kenforma.ui.product_commands.cmd_01_probe': (
                _cmd(0, 'probe', 'Probe'),
            ),
        }
        _install_modules(monkeypatch, mapping)
        first = discover_product_commands(force=True)
        mapping['kenforma.ui.product_commands.cmd_02_other'] = (
            _cmd(0, 'other', 'Other'),
        )
        cached = discover_product_commands()
        assert cached is first
        assert [cmd.spec.key for cmd in cached] == ['probe']
        refreshed = discover_product_commands(force=True)
        assert [cmd.spec.key for cmd in refreshed] == ['probe', 'other']

    def test_invalid_module_name_is_deterministic(self, monkeypatch):
        mapping = {
            'kenforma.ui.product_commands.cmd_feature': (_cmd(0, 'x', 'X'),),
        }
        _install_modules(monkeypatch, mapping)
        with pytest.raises(
                ProductCommandError,
                match=r"invalid product command module name "
                      r"'kenforma.ui.product_commands.cmd_feature'"):
            discover_product_commands(force=True)

    def test_missing_providers_attr(self, monkeypatch, caplog):
        fqmn = 'kenforma.ui.product_commands.cmd_01_missing'
        mod = types.ModuleType(fqmn)
        monkeypatch.setitem(sys.modules, fqmn, mod)

        def fake_iter(_paths, prefix=''):
            yield pkgutil.ModuleInfo(None, fqmn, False)

        monkeypatch.setattr(pkgutil, 'iter_modules', fake_iter)
        real_import = importlib.import_module

        def fake_import(name, package=None):
            if name == fqmn:
                return mod
            return real_import(name, package)

        monkeypatch.setattr(importlib, 'import_module', fake_import)
        with caplog.at_level('ERROR', logger='kenforma.ui.product_command_loader'):
            found = discover_product_commands(force=True)
        assert found == ()
        assert _provider_messages(caplog) == [
            'product command provider kenforma.ui.product_commands.cmd_01_missing '
            'failed during import: ProductCommandError: '
            'kenforma.ui.product_commands.cmd_01_missing must define '
            'PRODUCT_COMMANDS as a sequence of ProductCommand',
        ]

    def test_invalid_rank_and_spec(self, monkeypatch, caplog):
        fqmn = 'kenforma.ui.product_commands.cmd_01_bad'
        mapping = {fqmn: (_cmd(True, 'x', 'X'),)}  # bool is not int
        _install_modules(monkeypatch, mapping)
        with caplog.at_level('ERROR', logger='kenforma.ui.product_command_loader'):
            found = discover_product_commands(force=True)
        assert found == ()
        assert _provider_messages(caplog) == [
            'product command provider kenforma.ui.product_commands.cmd_01_bad '
            'failed during import: ProductCommandError: '
            'kenforma.ui.product_commands.cmd_01_bad product command rank '
            'must be int, got bool',
        ]
        _clear_product_command_cache()
        caplog.clear()
        mapping = {fqmn: (
            ProductCommand(rank=0, spec='nope', bind=_nop_bind),  # type: ignore[arg-type]
        )}
        _install_modules(monkeypatch, mapping)
        with caplog.at_level('ERROR', logger='kenforma.ui.product_command_loader'):
            found = discover_product_commands(force=True)
        assert found == ()
        assert _provider_messages(caplog) == [
            'product command provider kenforma.ui.product_commands.cmd_01_bad '
            'failed during import: ProductCommandError: '
            'kenforma.ui.product_commands.cmd_01_bad product command spec '
            'must be CommandSpec, got str',
        ]

    def test_import_failure_is_logged_once_and_skipped(self, monkeypatch, caplog):
        fqmn = 'kenforma.ui.product_commands.cmd_01_boom'

        def fake_iter(_paths, prefix=''):
            yield pkgutil.ModuleInfo(None, fqmn, False)

        monkeypatch.setattr(pkgutil, 'iter_modules', fake_iter)
        real_import = importlib.import_module

        def fake_import(name, package=None):
            if name == fqmn:
                raise RuntimeError('provider exploded')
            return real_import(name, package)

        monkeypatch.setattr(importlib, 'import_module', fake_import)
        with caplog.at_level('ERROR', logger='kenforma.ui.product_command_loader'):
            found = discover_product_commands(force=True)
        assert found == ()
        assert _provider_messages(caplog) == [
            'product command provider kenforma.ui.product_commands.cmd_01_boom '
            'failed during import: RuntimeError: provider exploded',
        ]

    def test_raising_import_and_binder_keep_good_provider(
            self, monkeypatch, caplog):
        boom = 'kenforma.ui.product_commands.cmd_01_boom'
        good = 'kenforma.ui.product_commands.cmd_02_probe'
        badbind = 'kenforma.ui.product_commands.cmd_03_badbind'

        def boom_bind(_window):
            raise AssertionError('boom bind must not run')

        def good_bind(_window):
            return lambda: None

        def bad_bind(_window):
            raise RuntimeError('binder exploded')

        modules = {
            good: types.ModuleType(good),
            badbind: types.ModuleType(badbind),
        }
        modules[good].PRODUCT_COMMANDS = (
            _cmd(0, SYNTH_KEY, SYNTH_TITLE, bind=good_bind),
        )
        modules[badbind].PRODUCT_COMMANDS = (
            _cmd(0, 'ui00_badbind', 'UI00 Bad Bind', bind=bad_bind),
        )
        for fqmn, mod in modules.items():
            monkeypatch.setitem(sys.modules, fqmn, mod)

        def fake_iter(_paths, prefix=''):
            for fqmn in (boom, good, badbind):
                yield pkgutil.ModuleInfo(None, fqmn, False)

        real_import = importlib.import_module

        def fake_import(name, package=None):
            if name == boom:
                raise RuntimeError('provider exploded')
            if name in modules:
                return modules[name]
            return real_import(name, package)

        monkeypatch.setattr(pkgutil, 'iter_modules', fake_iter)
        monkeypatch.setattr(importlib, 'import_module', fake_import)
        with caplog.at_level(
                'ERROR', logger='kenforma.ui.product_command_loader'):
            found = discover_product_commands(force=True)
            bound = bind_catalog(SimpleNamespace())
        assert [cmd.spec.key for cmd in found] == [SYNTH_KEY, 'ui00_badbind']
        bound_keys = [row.spec.key for row in bound]
        assert SYNTH_KEY in bound_keys
        assert 'ui00_badbind' not in bound_keys
        assert all(row.spec.title != 'Boom' for row in bound)
        assert _provider_messages(caplog) == [
            'product command provider kenforma.ui.product_commands.cmd_01_boom '
            'failed during import: RuntimeError: provider exploded',
            'product command provider kenforma.ui.product_commands.cmd_03_badbind '
            'failed during bind: RuntimeError: binder exploded',
        ]

    def test_duplicate_ids_and_titles_inside_discovery(self, monkeypatch):
        mapping = {
            'kenforma.ui.product_commands.cmd_01_left': (
                _cmd(0, 'same', 'Left'),
            ),
            'kenforma.ui.product_commands.cmd_02_right': (
                _cmd(0, 'same', 'Right'),
            ),
        }
        _install_modules(monkeypatch, mapping)
        with pytest.raises(
                ProductCommandError,
                match=r"duplicate product command id 'same'"):
            discover_product_commands(force=True)
        _clear_product_command_cache()
        mapping = {
            'kenforma.ui.product_commands.cmd_01_left': (
                _cmd(0, 'left', 'Shared Title'),
            ),
            'kenforma.ui.product_commands.cmd_02_right': (
                _cmd(0, 'right', 'shared title'),
            ),
        }
        _install_modules(monkeypatch, mapping)
        with pytest.raises(
                ProductCommandError,
                match=r"duplicate product command title 'shared title'"):
            discover_product_commands(force=True)


class TestBindCatalogExtensions:
    def _providers(self, *commands):
        return tuple(commands)

    def test_bound_command_disabled_reason_is_keyword_only(self):
        spec = CommandSpec('k', 'T')
        def trig():
            return None
        src = object()
        row = BoundCommand(spec, trig)
        assert row.spec is spec
        assert row.trigger is trig
        assert row.source is None
        assert row.disabled_reason is None
        row = BoundCommand(spec, trig, src)
        assert row.source is src
        assert row.disabled_reason is None
        assert row.provider == ''
        def reason(_w):
            return 'Need a part before UI00 Synth Probe.'
        row = BoundCommand(spec, trig, src, disabled_reason=reason)
        assert row.disabled_reason is reason
        row = BoundCommand(
            spec, trig, src, provider='kenforma.ui.product_commands.cmd_01_probe')
        assert row.provider == 'kenforma.ui.product_commands.cmd_01_probe'
        with pytest.raises(TypeError):
            BoundCommand(spec, trig, src, reason)  # type: ignore[misc,arg-type]

    def test_duplicate_shipped_id_and_title_are_rejected(self, monkeypatch):
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: self._providers(
                _cmd(0, 'save', 'Not Save', origin='cmd_01_save'),
            ),
        )
        with pytest.raises(
                ProductCommandError,
                match=r"product command id 'save' .* refusing to replace"):
            bind_catalog(SimpleNamespace())
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: self._providers(
                _cmd(0, 'fresh_id', TITLE_EXTRUDE_CONDITIONS,
                     origin='cmd_01_title'),
            ),
        )
        with pytest.raises(
                ProductCommandError,
                match=r'refusing to replace it'):
            bind_catalog(SimpleNamespace())

    def test_harvest_title_collision_is_rejected(self, monkeypatch):
        extra = [BoundCommand(
            spec=CommandSpec('harvest:Features:UI00 Synth Probe',
                             SYNTH_TITLE),
            trigger=lambda: None,
        )]
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: self._providers(
                _cmd(0, SYNTH_KEY, SYNTH_TITLE, origin='cmd_01_probe'),
            ),
        )
        with pytest.raises(
                ProductCommandError,
                match=r'refusing to replace it'):
            bind_catalog(SimpleNamespace(), extra)

    def test_unique_feature_appends_and_is_searchable(self, monkeypatch):
        activated = []

        def bind(window):
            def _run():
                sys.modules['ui00_synth_dialog'] = types.ModuleType(
                    'ui00_synth_dialog')
                activated.append(window)
            return _run

        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: self._providers(
                ProductCommand(
                    rank=0,
                    spec=CommandSpec(
                        SYNTH_KEY, SYNTH_TITLE,
                        ('ui00synth', 'probe'),
                        '', 'Features',
                        contexts=frozenset(('part', 'assembly')),
                    ),
                    bind=bind,
                    origin='kenforma.ui.product_commands.cmd_01_probe',
                ),
            ),
        )
        sys.modules.pop('ui00_synth_dialog', None)
        window = SimpleNamespace(name='w1')
        other = SimpleNamespace(name='w2')
        first = bind_catalog(window)
        again = bind_catalog(window)
        second = bind_catalog(other)
        assert 'ui00_synth_dialog' not in sys.modules
        assert activated == []
        keys_first = [row.spec.key for row in first]
        keys_again = [row.spec.key for row in again]
        assert keys_first == keys_again
        assert keys_first.count(SYNTH_KEY) == 1
        assert keys_first[-1] == SYNTH_KEY
        shipped = [row.spec.key for row in bind_catalog(SimpleNamespace())
                   if row.spec.key != SYNTH_KEY]
        # Rebind with the provider still patched; drop the synth and
        # compare relative shipped order against a zero-provider list.
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (),
        )
        baseline = [row.spec.key for row in bind_catalog(window)]
        assert [key for key in keys_first if key != SYNTH_KEY] == baseline
        assert shipped == baseline
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: self._providers(
                ProductCommand(
                    rank=0,
                    spec=CommandSpec(
                        SYNTH_KEY, SYNTH_TITLE,
                        ('ui00synth', 'probe'),
                        '', 'Features',
                        contexts=frozenset(('part', 'assembly')),
                    ),
                    bind=bind,
                    origin='kenforma.ui.product_commands.cmd_01_probe',
                ),
            ),
        )
        first = bind_catalog(window)
        second = bind_catalog(other)
        specs = [row.spec for row in first]
        assert any(spec.key == SYNTH_KEY
                   for spec in filter_commands('ui00synth', specs))
        assert any(spec.key == SYNTH_KEY
                   for spec in empty_query_commands(
                       specs, [SYNTH_KEY], MODE_SOLID))
        assert any(spec.key == SYNTH_KEY
                   for spec in empty_query_commands(
                       specs, [SYNTH_KEY], MODE_SKETCH))
        row_a = next(row for row in first if row.spec.key == SYNTH_KEY)
        row_b = next(row for row in second if row.spec.key == SYNTH_KEY)
        assert row_a.trigger is not row_b.trigger
        row_a.trigger()
        assert activated == [window]
        assert 'ui00_synth_dialog' in sys.modules
        assert other not in activated

    def test_context_hidden_and_disabled_predicates(self, monkeypatch):
        calls = []

        def bind(window):
            def _run():
                calls.append('run')
            return _run

        hidden = ProductCommand(
            rank=0,
            spec=CommandSpec(
                'ui00_hidden', 'UI00 Hidden',
                enabled=lambda _w: False,
                hide_when_disabled=True,
            ),
            bind=bind,
            origin='cmd_01_hidden',
        )
        drawing_only = ProductCommand(
            rank=1,
            spec=CommandSpec(
                'ui00_draw', 'UI00 Draw',
                contexts=frozenset(('drawing',)),
            ),
            bind=bind,
            origin='cmd_01_draw',
        )
        part_only = ProductCommand(
            rank=2,
            spec=CommandSpec(
                SYNTH_KEY, SYNTH_TITLE,
                contexts=frozenset(('part',)),
                enabled=lambda _w: False,
            ),
            bind=bind,
            disabled_reason=lambda _w: SYNTH_REASON,
            origin='cmd_01_probe',
        )
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (hidden, drawing_only, part_only),
        )
        part_bound = bind_catalog(SimpleNamespace(), context='part')
        part_keys = [row.spec.key for row in part_bound]
        assert 'ui00_hidden' not in part_keys
        assert 'ui00_draw' not in part_keys
        assert SYNTH_KEY in part_keys
        grey = next(row for row in part_bound if row.spec.key == SYNTH_KEY)
        from kenforma.ui.primary_chrome import spec_should_grey
        assert spec_should_grey(grey.spec, SimpleNamespace(), grey.source)
        drawing_bound = bind_catalog(SimpleNamespace(), context='drawing')
        drawing_keys = [row.spec.key for row in drawing_bound]
        assert SYNTH_KEY not in drawing_keys
        assert 'ui00_draw' in drawing_keys
        assert calls == []

    def test_none_trigger_is_a_deterministic_error(self, monkeypatch):
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: self._providers(
                ProductCommand(
                    rank=0,
                    spec=CommandSpec(SYNTH_KEY, SYNTH_TITLE),
                    bind=lambda _w: None,
                    origin='cmd_01_none',
                ),
            ),
        )
        with pytest.raises(
                ProductCommandError,
                match=r'bind\(\) must return a callable trigger, got NoneType'):
            bind_catalog(SimpleNamespace())


class TestShippedIdentities:
    def test_wrap_and_extrude_are_reserved(self):
        keys, titles = _shipped_command_identities()
        assert 'wrap' in keys
        assert KEY_EXTRUDE_CONDITIONS in keys
        assert KEY_CUT_CONDITIONS in keys
        assert 'save' in keys
        assert _normalized_title('Wrap…') in titles
        assert _normalized_title(TITLE_EXTRUDE_CONDITIONS) in titles
        assert _normalized_title('Save') in titles


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.mark.display
class TestPaletteProductCommands:

    def _palette(self, bound, *, recent=None, mode=MODE_SOLID):
        from kenforma.ui.command_palette import CommandPalette
        pal = CommandPalette()
        pal.set_commands(bound)
        pal.set_recent_provider(lambda: list(recent or []))
        pal.set_mode_provider(lambda: mode)
        return pal

    def _synth(self, *, enabled=True, hide=False, contexts=None,
               bind=None, window=None):
        host = window if window is not None else SimpleNamespace(calls=[])
        if not hasattr(host, 'calls'):
            host.calls = []
        ran = host.calls

        def _bind(win):
            def _run():
                ran.append(win)
            return _run

        spec_kwargs = {
            'keywords': ('ui00synth', 'probe'),
            'group': 'Features',
        }
        if contexts is not None:
            spec_kwargs['contexts'] = contexts
        if not enabled:
            spec_kwargs['enabled'] = lambda _w: False
        if hide:
            spec_kwargs['hide_when_disabled'] = True
        return ProductCommand(
            rank=0,
            spec=CommandSpec(SYNTH_KEY, SYNTH_TITLE, **spec_kwargs),
            bind=bind or _bind,
            disabled_reason=(None if enabled else (lambda _w: SYNTH_REASON)),
            origin='kenforma.ui.product_commands.cmd_01_probe',
        ), host

    def test_query_recent_all_blank_and_escape(
            self, qapp, monkeypatch):
        from PyQt6.QtCore import QEvent, Qt
        from PyQt6.QtGui import QKeyEvent
        cmd, window = self._synth()
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (cmd,),
        )
        logged = []
        bound = bind_catalog(window)
        pal = self._palette(bound, recent=[SYNTH_KEY], mode=MODE_SKETCH)
        pal.set_ran_listener(logged.append)
        pal.show()
        qapp.processEvents()
        pal._on_query('ui00synth')
        assert pal.visible_titles() == ['UI00 Synth Probe']
        pal._on_query('')
        assert pal.visible_titles()[0] == 'UI00 Synth Probe'
        pal._show_all = True
        pal._on_query('')
        assert [title for title in pal.visible_titles()
                if title == 'UI00 Synth Probe'] == ['UI00 Synth Probe']
        pal._show_all = False
        pal.set_recent_provider(lambda: [])
        pal._on_query('')
        titles = pal.visible_titles()
        assert [title for title in titles if title == 'All commands…'] == [
            'All commands…',
        ]
        specs = [row.spec for row in bound]
        assert any(spec.key == SYNTH_KEY for spec in empty_query_commands(
            specs, [], MODE_SKETCH))
        before = list(window.calls)
        pal.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier,
        ))
        qapp.processEvents()
        assert not pal.isVisible()
        assert window.calls == before
        assert logged == []
        pal.close()
        pal.deleteLater()
        qapp.processEvents()

    def test_disabled_activation_does_not_run_or_log(
            self, qapp, monkeypatch):
        cmd, window = self._synth(enabled=False)
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (cmd,),
        )
        logged = []
        bound = bind_catalog(window)
        pal = self._palette(bound)
        pal.set_ran_listener(logged.append)
        pal._show_all = True
        pal._on_query('')
        pal.show()
        qapp.processEvents()
        ids = [row.spec.key for row in pal._visible]
        assert SYNTH_KEY in ids
        item = pal._list.item(ids.index(SYNTH_KEY))
        assert item is not None
        assert item.text() == (
            'UI00 Synth Probe    Need a part before UI00 Synth Probe.'
        )
        assert item.toolTip() == 'Need a part before UI00 Synth Probe.'
        pal._list.setCurrentRow(ids.index(SYNTH_KEY))
        pal._activate_current()
        assert window.calls == []
        assert logged == []
        assert pal.isVisible()
        pal.close()
        pal.deleteLater()
        qapp.processEvents()

    def test_enabled_activation_calls_window_once(self, qapp, monkeypatch):
        cmd, window = self._synth()
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (cmd,),
        )
        logged = []
        bound = bind_catalog(window)
        pal = self._palette(bound)
        pal.set_ran_listener(logged.append)
        pal._on_query('ui00synth')
        pal.show()
        qapp.processEvents()
        ids = [row.spec.key for row in pal._visible]
        pal._list.setCurrentRow(ids.index(SYNTH_KEY))
        pal._activate_current()
        assert window.calls == [window]
        assert logged == [SYNTH_KEY]
        pal.close()
        pal.deleteLater()
        qapp.processEvents()

    def test_raising_providers_palette_still_opens(
            self, qapp, monkeypatch, caplog):
        def good_bind(_window):
            return lambda: None

        def bad_bind(_window):
            raise RuntimeError('binder exploded')

        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (
                _cmd(0, SYNTH_KEY, SYNTH_TITLE, bind=good_bind,
                     origin='kenforma.ui.product_commands.cmd_02_probe'),
                _cmd(0, 'ui00_badbind', 'UI00 Bad Bind', bind=bad_bind,
                     origin='kenforma.ui.product_commands.cmd_03_badbind'),
            ),
        )
        with caplog.at_level(
                'ERROR', logger='kenforma.ui.product_command_loader'):
            bound = bind_catalog(SimpleNamespace())
        pal = self._palette(bound)
        pal.show()
        qapp.processEvents()
        assert pal.isVisible()
        pal._on_query('UI00 Synth Probe')
        assert pal.visible_titles() == ['UI00 Synth Probe']
        pal._on_query('UI00 Bad Bind')
        assert pal.visible_titles() == []
        assert _provider_messages(caplog) == [
            'product command provider kenforma.ui.product_commands.cmd_03_badbind '
            'failed during bind: RuntimeError: binder exploded',
        ]
        pal.close()
        pal.deleteLater()
        qapp.processEvents()

    def _activate_key(self, pal, key: str) -> None:
        ids = [row.spec.key for row in pal._visible]
        assert key in ids, ids
        pal._list.setCurrentRow(ids.index(key))
        pal._activate_current()

    def test_mixed_product_activation_failure_then_good_runs(
            self, qapp, monkeypatch, caplog):
        ran = []

        def bad_bind(_window):
            def _run():
                raise RuntimeError('trigger exploded')
            return _run

        def good_bind(_window):
            def _run():
                ran.append('good')
            return _run

        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (
                ProductCommand(
                    rank=0,
                    spec=CommandSpec(
                        'ui00_badrun', 'UI00 Bad Run',
                        ('ui00badrun',), '', 'Features',
                    ),
                    bind=bad_bind,
                    origin='kenforma.ui.product_commands.cmd_03_badrun',
                ),
                ProductCommand(
                    rank=1,
                    spec=CommandSpec(
                        'ui00_goodrun', 'UI00 Good Run',
                        ('ui00goodrun',), '', 'Features',
                    ),
                    bind=good_bind,
                    origin='kenforma.ui.product_commands.cmd_04_goodrun',
                ),
            ),
        )
        logged = []
        bound = bind_catalog(SimpleNamespace())
        pal = self._palette(bound)
        pal.set_ran_listener(logged.append)
        pal.show()
        pal._show_all = True
        pal._on_query('')
        qapp.processEvents()
        with caplog.at_level(
                'ERROR', logger='kenforma.ui.product_command_loader'):
            self._activate_key(pal, 'ui00_badrun')
        qapp.processEvents()
        assert pal.isVisible()
        assert pal.refusal_text() == (
            'That command failed. The palette is still open.'
        )
        assert ran == []
        assert logged == []
        assert _provider_messages(caplog) == [
            'product command provider kenforma.ui.product_commands.cmd_03_badrun '
            'failed during run: RuntimeError: trigger exploded',
        ]
        self._activate_key(pal, 'ui00_goodrun')
        qapp.processEvents()
        assert ran == ['good']
        assert logged == ['ui00_goodrun']
        assert not pal.isVisible()
        pal.close()
        pal.deleteLater()
        qapp.processEvents()

    def test_all_product_commands_fail_palette_stays_open(
            self, qapp, monkeypatch, caplog):
        def boom_bind(_window):
            def _run():
                raise RuntimeError('trigger exploded')
            return _run

        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (
                ProductCommand(
                    rank=0,
                    spec=CommandSpec(
                        'ui00_badrun', 'UI00 Bad Run',
                        ('ui00badrun',), '', 'Features',
                    ),
                    bind=boom_bind,
                    origin='kenforma.ui.product_commands.cmd_03_badrun',
                ),
                ProductCommand(
                    rank=1,
                    spec=CommandSpec(
                        'ui00_alsobad', 'UI00 Also Bad',
                        ('ui00alsobad',), '', 'Features',
                    ),
                    bind=boom_bind,
                    origin='kenforma.ui.product_commands.cmd_04_alsobad',
                ),
            ),
        )
        logged = []
        bound = bind_catalog(SimpleNamespace())
        pal = self._palette(bound)
        pal.set_ran_listener(logged.append)
        pal.show()
        pal._show_all = True
        pal._on_query('')
        qapp.processEvents()
        with caplog.at_level(
                'ERROR', logger='kenforma.ui.product_command_loader'):
            self._activate_key(pal, 'ui00_badrun')
            qapp.processEvents()
            assert pal.isVisible()
            assert pal.refusal_text() == (
                'That command failed. The palette is still open.'
            )
            self._activate_key(pal, 'ui00_alsobad')
            qapp.processEvents()
        assert pal.isVisible()
        assert pal.refusal_text() == (
            'That command failed. The palette is still open.'
        )
        assert logged == []
        assert _provider_messages(caplog) == [
            'product command provider kenforma.ui.product_commands.cmd_03_badrun '
            'failed during run: RuntimeError: trigger exploded',
            'product command provider kenforma.ui.product_commands.cmd_04_alsobad '
            'failed during run: RuntimeError: trigger exploded',
        ]
        pal._on_query('UI00 Bad Run')
        qapp.processEvents()
        assert pal.isVisible()
        assert pal.visible_titles() == ['UI00 Bad Run']
        pal.close()
        pal.deleteLater()
        qapp.processEvents()

    def test_drawing_excludes_part_feature(self, qapp, monkeypatch):
        cmd, window = self._synth(contexts=frozenset(('part',)))
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (cmd,),
        )
        part_bound = bind_catalog(window, context='part')
        drawing_bound = bind_catalog(window, context='drawing')
        assert any(row.spec.key == SYNTH_KEY for row in part_bound)
        assert all(row.spec.key != SYNTH_KEY for row in drawing_bound)
        pal = self._palette(drawing_bound, mode=PALETTE_MODE_DRAWING)
        pal._show_all = True
        pal._on_query('')
        assert SYNTH_TITLE not in pal.visible_titles()
        pal._on_query('ui00synth')
        assert SYNTH_TITLE not in pal.visible_titles()
        pal.close()
        pal.deleteLater()
        qapp.processEvents()

    def test_no_duplicate_harvested_action(self, qapp, monkeypatch):
        cmd, window = self._synth()
        extra = [BoundCommand(
            spec=CommandSpec('harvest:Features:Hole Wizard', 'Hole Wizard'),
            trigger=lambda: None,
        )]
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (cmd,),
        )
        bound = bind_catalog(window, extra)
        titles = [row.spec.title for row in bound]
        assert titles.count(SYNTH_TITLE) == 1
        assert titles.count('Hole Wizard') == 1
        pal = self._palette(bound)
        pal._show_all = True
        pal._on_query('')
        assert pal.visible_titles().count(SYNTH_TITLE) == 1
        pal.close()
        pal.deleteLater()
        qapp.processEvents()

    def test_offscreen_screenshots(self, qapp, monkeypatch):
        from kenforma.ui.command_palette import CommandPalette

        cmd, window = self._synth()
        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (cmd,),
        )
        synth_bound = bind_catalog(window)
        pal = CommandPalette()
        pal.set_commands(synth_bound)
        pal._on_query('ui00synth')
        pal.show()
        qapp.processEvents()
        grabbed = pal.grab()
        assert not grabbed.isNull()
        synth_path = '/tmp/ui_00_palette_synthetic.png'
        assert grabbed.save(synth_path)
        assert os.path.isfile(synth_path) and os.path.getsize(synth_path) > 0
        pal.close()

        monkeypatch.setattr(
            'kenforma.ui.product_command_loader.discover_product_commands',
            lambda **_k: (),
        )
        shipped = bind_catalog(SimpleNamespace())
        pal = CommandPalette()
        pal.set_commands(shipped)
        pal._on_query('extrude')
        pal.show()
        qapp.processEvents()
        titles = pal.visible_titles()
        assert any('Extrude' in title for title in titles)
        grabbed = pal.grab()
        assert not grabbed.isNull()
        shipped_path = '/tmp/ui_00_palette_shipped.png'
        assert grabbed.save(shipped_path)
        assert os.path.isfile(shipped_path) and os.path.getsize(shipped_path) > 0
        pal.close()
        pal.deleteLater()
        qapp.processEvents()
