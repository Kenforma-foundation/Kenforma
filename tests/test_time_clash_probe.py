"""Argument parsing for scripts/time_clash_probe.py.

The timing run needs pythonocc and micro_turbojet, which this tier
does not have. What it pins is the schedule Lead reruns: interleaved
base and head, median of the kept cold and warm samples, and the
flags that select that protocol.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest


def _load():
    path = (
        Path(__file__).resolve().parents[1]
        / 'scripts' / 'time_clash_probe.py'
    )
    spec = importlib.util.spec_from_file_location('time_clash_probe', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def probe():
    return _load()


def test_the_default_schedule_interleaves_base_and_head(probe):
    args = probe.build_parser().parse_args([
        '--assembly', 'examples/micro_turbojet.kenforma',
        '--base', '/checkout/6374b8fa',
        '--head', '/checkout/c17ce7ab',
        '--dry-run',
    ])
    assert args.rounds == 4
    assert args.repeats == 2
    assert args.load_max == 20.0
    assert probe.validate(args) is None
    assert probe.schedule(args.rounds) == [
        ('base', 'head'),
        ('head', 'base'),
        ('base', 'head'),
        ('head', 'base'),
    ]
    text = probe.format_schedule(args)
    assert 'round 1: base then head' in text
    assert 'round 2: head then base' in text
    assert 'round 4: head then base' in text
    assert 'statistics.median of kept cold and warm samples' in text


def test_a_worker_does_not_need_two_checkouts(probe):
    args = probe.build_parser().parse_args([
        '--worker',
        '--assembly', 'examples/micro_turbojet.kenforma',
        '--repeats', '2',
    ])
    assert probe.validate(args) is None


def test_missing_checkouts_are_rejected(probe):
    args = probe.build_parser().parse_args([
        '--assembly', 'examples/micro_turbojet.kenforma',
        '--dry-run',
    ])
    assert probe.validate(args) == '--base and --head are required'


@pytest.mark.parametrize('flag, value, message', [
    ('--rounds', '0', '--rounds must be >= 1'),
    ('--repeats', '0', '--repeats must be >= 1'),
    ('--load-max', '-1', '--load-max must be >= 0'),
])
def test_non_positive_limits_are_rejected(probe, flag, value, message):
    args = probe.build_parser().parse_args([
        '--assembly', 'examples/micro_turbojet.kenforma',
        '--base', 'base',
        '--head', 'head',
        flag, value,
    ])
    assert probe.validate(args) == message


def test_the_median_uses_the_kept_cold_and_warm_samples(probe):
    samples = [
        {'cpu_s': 10.0, 'load': 3.0, 'discarded': False},
        {'cpu_s': 30.0, 'load': 25.0, 'discarded': True},
        {'cpu_s': 20.0, 'load': 4.0, 'discarded': False},
    ]
    kept = probe.kept_samples(samples, load_max=20.0)
    assert [sample['cpu_s'] for sample in kept] == [10.0, 20.0]
    assert probe.median([10.0, 20.0, 30.0]) == 20.0
    assert probe.median([10.0, 20.0]) == 15.0


def test_a_checkout_without_the_probe_records_zero(probe):
    class _Module:
        pass

    totals = probe._install_probe_timer(_Module())
    assert totals == {'cpu': 0.0, 'wall': 0.0, 'calls': 0}


def test_dry_run_prints_the_schedule_and_does_not_time(probe, capsys):
    code = probe.main([
        '--assembly', 'examples/micro_turbojet.kenforma',
        '--base', '/checkout/6374b8fa',
        '--head', '/checkout/c17ce7ab',
        '--rounds', '4',
        '--dry-run',
    ])
    assert code == 0
    out = capsys.readouterr().out
    assert 'round 1: base then head' in out
    assert 'round 3: base then head' in out
