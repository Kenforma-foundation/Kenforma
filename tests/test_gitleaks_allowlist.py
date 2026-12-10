"""
tests/test_gitleaks_allowlist.py
=================================
The generic-api-key allowlist is the literal secret ``depth=KEY_LEN``
in a top-level ``examples/*.kenforma`` file, plus the same secret
quoted by this pin. Nothing wider.

QA's review of 8358d0e: ``regexTarget = "line"`` plus an unanchored
path hid real keys that merely shared a line or a directory name with
the keyway call. Planted keys in this test are generated at runtime
from fixed seeds (see ``_planted_key``).
The historical keyway lines are quoted so the pin can rebuild them.
Those quotes are the second allowlist entry (QA review 5324326769):
the file sits outside ``^examples/``.
"""

from __future__ import annotations

import json
import random
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
TOML = REPO / '.gitleaks.toml'

#: The two historical lines. CAD, not a credential. The captured
#: secret on each is ``depth=KEY_LEN``.
_CARRIER = (
    "Keyway = part.cut_extrude(keyway_profile, depth=KEY_LEN + OVER, "
    "name='Keyway')\n"
)
_SUN = (
    "Keyway = part.cut_extrude(keyway_profile, depth=KEY_LEN + OVER,\n"
    "                          direction='+Z', name='Keyway')\n"
)


def _planted_key(seed: int) -> str:
    """A 40-character key, the same on every run for a given seed.

    Built at runtime so no key literal sits in this file for the repo
    scan to flag. Not random per run: gitleaks drops a generic-api-key
    finding when the secret contains any of its ~1,450 default stopwords
    as a substring (e.g. ``md5``, ``vpn``, ``blog``). About 0.7% of
    random 40-character keys do, so a random plant made this test fail
    about 2% of runs. The seeds used below give keys with no stopword,
    checked against gitleaks 8.28.0 (the version ci.yml pins).
    """
    alphabet = 'abcdefghijklmnopqrstuvwxyz0123456789'
    rng = random.Random(seed)
    return ''.join(rng.choice(alphabet) for _ in range(40))


def test_the_allowlist_targets_only_the_depth_secret():
    data = tomllib.loads(TOML.read_text(encoding='utf-8'))
    assert data['extend']['useDefault'] is True
    rules = [rule for rule in data['rules'] if rule['id'] == 'generic-api-key']
    assert len(rules) == 1
    allowlists = rules[0]['allowlists']
    assert len(allowlists) == 2
    examples, pin = allowlists
    assert examples['condition'] == 'AND'
    assert examples['regexTarget'] == 'secret'
    assert examples['paths'] == [r'^examples/[^/]+\.kenforma$']
    assert examples['regexes'] == [r'^depth=KEY_LEN$']
    assert pin['condition'] == 'AND'
    assert pin['regexTarget'] == 'secret'
    assert pin['paths'] == [r'^tests/test_gitleaks_allowlist\.py$']
    assert pin['regexes'] == [r'^depth=KEY_LEN$']
    assert 'stopwords' not in examples
    assert 'stopwords' not in pin
    assert 'stopwords' not in rules[0]


def _gitleaks() -> str | None:
    return shutil.which('gitleaks')


def _rules_for(rows: list[dict], suffix: str) -> list[str]:
    found: list[str] = []
    for row in rows:
        path = str(row.get('File', '')).replace('\\', '/')
        if path.endswith(suffix):
            found.append(row['RuleID'])
    return found


@pytest.mark.skipif(_gitleaks() is None, reason='gitleaks is not on PATH')
def test_qa_hidden_key_cases_are_caught_and_the_originals_stay_clean(tmp_path):
    """Each case is one file in a throwaway git repo, scanned the way
    ci.yml scans: ``gitleaks git`` with the repo-root config.
    """
    key_p1 = _planted_key(1)
    key_p1b = _planted_key(2)
    key_p5 = _planted_key(3)
    files = {
        'examples/p1.kenforma':
            f'x = part.cut_extrude(p, api_key="{key_p1}")\n',
        'examples/p1b.kenforma':
            "Keyway = part.cut_extrude(keyway_profile, depth=KEY_LEN + OVER, "
            f'token="{key_p1b}", name=\'Keyway\')\n',
        'examples/p5.kenforma':
            f'api_key = "{key_p5}"  # = part.cut_extrude(\n',
        'notexamples/p7.kenforma': _CARRIER,
        'docs/examples/p8.kenforma': _CARRIER,
        'examples/p9.kenforma': _CARRIER,
        'examples/planetary_carrier.kenforma': _CARRIER,
        'examples/planetary_sun.kenforma': _SUN,
    }
    root = tmp_path / 'repo'
    root.mkdir()
    shutil.copy(TOML, root / '.gitleaks.toml')
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
    subprocess.run(['git', 'init', '-q', '-b', 'main'], cwd=root, check=True)
    subprocess.run(
        ['git', 'config', 'user.email', 'qa-allowlist@example.com'],
        cwd=root, check=True,
    )
    subprocess.run(
        ['git', 'config', 'user.name', 'qa-allowlist'],
        cwd=root, check=True,
    )
    subprocess.run(['git', 'add', '-A'], cwd=root, check=True)
    subprocess.run(
        ['git', 'commit', '-q', '-m', 'plant'], cwd=root, check=True,
    )
    report = tmp_path / 'report.json'
    proc = subprocess.run(
        [
            _gitleaks(), 'git', '--redact', '--no-banner', '--exit-code', '1',
            '--report-format', 'json', '--report-path', str(report), '.',
        ],
        cwd=root, capture_output=True, text=True,
    )
    rows = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else []
    caught = (
        'examples/p1.kenforma',
        'examples/p1b.kenforma',
        'examples/p5.kenforma',
        'notexamples/p7.kenforma',
        'docs/examples/p8.kenforma',
    )
    clean = (
        'examples/p9.kenforma',
        'examples/planetary_carrier.kenforma',
        'examples/planetary_sun.kenforma',
    )
    for rel in caught:
        rules = _rules_for(rows, rel)
        assert 'generic-api-key' in rules, (rel, rules, proc.stdout, proc.stderr)
    for rel in clean:
        rules = _rules_for(rows, rel)
        assert 'generic-api-key' not in rules, (rel, rules, proc.stdout, proc.stderr)
    assert proc.returncode == 1
