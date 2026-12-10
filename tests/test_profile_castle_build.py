"""Host tests for tools/profile_castle_build.py.

Does not load castle_dice_tower. The profile itself is a laptop /
developer command; CI only pins the helpers and the CLI.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'tools' / 'profile_castle_build.py'


def _load():
    spec = importlib.util.spec_from_file_location(
        'profile_castle_build', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prof = _load()


def test_help_exits_zero():
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), '--help'],
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    assert '--py-spy' in proc.stdout


def test_span_clock_is_reentrant_per_name():
    clock = prof.SpanClock()
    with clock.span('outer'):
        with clock.span('inner'):
            with clock.span('outer'):
                pass
    assert clock.counts['outer'] == 1
    assert clock.counts['inner'] == 1
    assert clock.seconds['outer'] >= clock.seconds['inner']


def test_hotspot_format_shortens_kenforma_paths():
    text = prof.format_hotspot({
        'cumulative_s': 1.25,
        'ncalls': 12,
        'file': '/workspace/kenforma/part/__init__.py',
        'line': 1591,
        'function': '_register_feature',
    })
    assert 'kenforma/part/__init__.py:1591' in text
    assert '_register_feature' in text
    assert '1.250' in text


def test_cprofile_top_helper_caps_at_n():
    import cProfile
    profiler = cProfile.Profile()
    profiler.enable()
    sum(range(1000))
    profiler.disable()
    rows = prof.cprofile_top(profiler, n=5)
    assert len(rows) <= 5
    if len(rows) >= 2:
        assert rows[0]['cumulative_s'] >= rows[1]['cumulative_s']
