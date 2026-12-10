"""
tests/test_public_export_check.py
==================================
The public-export check, on synthetic trees.

Forbidden strings are built at runtime so this file does not contain
them. Provider keys are full shapes, not bare prefixes. The tests call
the script's CLI. Nothing private is imported.

This file is part of the exported tree. It is scanned. It is not
excluded by name. A literal needle here would be a hit, same as in
the script. The pieces are how the definitions avoid that.

Owned by the QA seat. No PyQt. No xdist group: each test uses its own
``tmp_path`` and must pass under ``pytest -n 4``.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / 'scripts' / 'public_export_check.py'


def _name_v():
    return 'ven' + 'us'


def _compound():
    return 'sat' + 'urn' + 'atomics'


def _sat_name():
    return 'sat' + 'urn'


def _mech():
    return 'mech' + 'forge'


def _user_a():
    return 'duggle' + 'bya'


def _cam():
    return 'master' + 'cam'


def _mes():
    return 'mes' + 'quite'


def _fine():
    return 'git' + 'hub_' + 'pat' + '_'


def _home():
    return '/home/' + 'aduggleby'


def _email():
    return 'aduggleby' + '@' + 'gmail.com'


def _sk():
    return 's' + 'k' + '-'


def _ant():
    return _sk() + 'an' + 't' + '-'


def _proj():
    return 'pr' + 'oj' + '-'


def _gmark():
    return 'A' + 'I' + 'za'


def _xai():
    return 'x' + 'a' + 'i' + '-'


def _gsk():
    return 'g' + 's' + 'k' + '_'


def _hf():
    return 'h' + 'f' + '_'


def _ghp():
    return 'g' + 'h' + 'p' + '_'


def _vn():
    return 'VN-' + '001'


def _body(char: str, count: int) -> str:
    return char * count


def _task_word():
    """Hyphenated word. Pieces, so the prefix it ends with is not literal."""
    return 'tas' + 'k-'


def _desk_word():
    return 'des' + 'k-'


def _cases():
    return [
        (_name_v(), 'Ve' + 'NuS'),
        (_compound(), _compound()),
        ('home-path', _home()),
        ('personal-email', _email()),
        (_vn(), _vn()),
        # Lead: this name fails case-insensitively. The planted spelling
        # is mixed case, and the label is the canonical form.
        (_mech(), 'Mech' + 'Forge'),
        # Lead: provider keys fail on the shape, not the bare prefix.
        ('anthropic-key', _ant() + _body('c', 8)),
        ('openai-key', _sk() + _body('b', 20)),
        ('openai-key', _sk() + _proj() + _body('b', 20)),
        ('google-key', _gmark() + _body('d', 30)),
        ('x-ai-key', _xai() + _body('e', 20)),
        ('groq-key', _gsk() + _body('f', 20)),
        ('huggingface-key', _hf() + _body('g', 30)),
        ('github-token', _ghp() + _body('h', 20)),
        ('github-fine-grained-pat', _fine() + _body('i', 20)),
    ]


def _run(tree: Path, exclude: Path, report: Path, extra: list[str] | None = None):
    command = [
        sys.executable, str(SCRIPT),
        '--tree', str(tree),
        '--exclude', str(exclude),
        '--report', str(report),
    ]
    if extra:
        command.extend(extra)
    return subprocess.run(command, check=False, capture_output=True, text=True)


def _hits(text: str) -> list[str]:
    """``path:line`` rows from the Hits section. ``None.`` is empty."""
    part = text.split('## Hits\n', 1)[1]
    part = part.split('\n## ', 1)[0]
    rows = []
    for line in part.splitlines():
        stripped = line.strip()
        if not stripped or stripped == 'None.':
            continue
        rows.append(stripped)
    return rows


def _exclude(path: Path, text: str = '# no patterns\n') -> Path:
    path.write_text(text, encoding='utf-8')
    return path


@pytest.mark.parametrize('label,planted', _cases())
def test_each_forbidden_pattern_fails(tmp_path, label, planted):
    tree = tmp_path / 'tree'
    tree.mkdir()
    (tree / 'note.txt').write_text('prefix ' + planted + ' suffix\n', encoding='utf-8')
    report = tmp_path / 'report.md'
    proc = _run(tree, _exclude(tmp_path / 'exclude'), report)
    assert proc.returncode == 1
    text = report.read_text(encoding='utf-8')
    assert 'Result: FAIL' in text
    assert _hits(text) == ['note.txt:1']
    assert 'note.txt:1 %s' % label in text
    if label in (
        'anthropic-key', 'openai-key', 'google-key', 'x-ai-key', 'groq-key',
        'huggingface-key', 'github-token', 'github-fine-grained-pat',
    ):
        finding_rows = [
            row for row in text.splitlines() if row.startswith('- note.txt:1 ')
        ]
        assert finding_rows == ['- note.txt:1 %s' % label]
    # The matched text stays out of the report when it is not also the label.
    if planted != label:
        assert planted not in text
        assert planted not in proc.stdout


def test_casefold_identity_spellings_fail_and_a_clean_file_passes(tmp_path):
    """A mixed-case spelling and a longer token fail. A clean file passes.

    Both spellings are built at runtime. The check fails on the finding
    and names the file and line. It does not print the matched text.
    """
    label = _name_v()
    spellings = (
        'Ven' + 'us',
        'rubric_' + label,
    )
    for index, planted in enumerate(spellings):
        tree = tmp_path / ('hit-%s' % index)
        tree.mkdir()
        (tree / 'note.txt').write_text('prefix ' + planted + ' suffix\n', encoding='utf-8')
        report = tmp_path / ('hit-%s.md' % index)
        proc = _run(tree, _exclude(tmp_path / ('ex-%s' % index)), report)
        assert proc.returncode == 1
        text = report.read_text(encoding='utf-8')
        assert 'Result: FAIL' in text
        assert _hits(text) == ['note.txt:1']
        assert 'note.txt:1 %s' % label in text
        assert planted not in text
        assert planted not in proc.stdout

    tree = tmp_path / 'clean'
    tree.mkdir()
    (tree / 'keep.txt').write_text('hello\n', encoding='utf-8')
    report = tmp_path / 'clean.md'
    proc = _run(tree, _exclude(tmp_path / 'ex-clean'), report)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    text = report.read_text(encoding='utf-8')
    assert 'Result: PASS' in text
    assert 'keep.txt' not in text


def test_excluded_path_present_fails(tmp_path):
    tree = tmp_path / 'tree'
    (tree / 'docs' / 'handoffs').mkdir(parents=True)
    (tree / 'docs' / 'handoffs' / 'note.md').write_text('hello\n', encoding='utf-8')
    (tree / 'docs' / 'team-plan.md').write_text('hello\n', encoding='utf-8')
    (tree / 'keep.txt').write_text('hello\n', encoding='utf-8')
    exclude = _exclude(
        tmp_path / 'exclude',
        'docs/team-plan.md # seat charter\ndocs/handoffs/ # rollover notes\n',
    )
    report = tmp_path / 'report.md'
    proc = _run(tree, exclude, report)
    assert proc.returncode == 1
    text = report.read_text(encoding='utf-8')
    assert 'docs/team-plan.md:1 excluded-path' in text
    assert 'docs/handoffs/note.md:1 excluded-path' in text
    assert 'keep.txt' not in text


def test_clean_tree_passes(tmp_path):
    tree = tmp_path / 'tree'
    tree.mkdir()
    (tree / 'keep.txt').write_text('hello\n', encoding='utf-8')
    report = tmp_path / 'report.md'
    proc = _run(tree, _exclude(tmp_path / 'exclude', 'docs/handoffs/ # absent\n'), report)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    text = report.read_text(encoding='utf-8')
    assert 'Result: PASS' in text
    assert '## Findings' in text
    assert 'None.' in text
    assert '| github-fine-grained-pat | 0 |' in text
    assert '| anthropic-key | 0 |' in text
    assert '| openai-key | 0 |' in text


def test_images_are_listed_unverified_and_do_not_fail(tmp_path):
    tree = tmp_path / 'tree'
    tree.mkdir()
    (tree / 'keep.txt').write_text('hello\n', encoding='utf-8')
    (tree / 'dot.png').write_bytes(b'\x89PNG\r\n\x1a\n')
    (tree / 'dot.jpg').write_bytes(b'\xff\xd8\xff\x00')
    (tree / 'dot.jpeg').write_bytes(b'\xff\xd8\xff\x00')
    (tree / 'dot.gif').write_bytes(b'GIF89a')
    (tree / 'dot.webp').write_bytes(b'RIFFxxxxWEBP')
    (tree / 'dot.bmp').write_bytes(b'BM')
    (tree / 'dot.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg"></svg>\n', encoding='utf-8')
    # Extension-less PNG still has to be listed.
    (tree / 'raw').write_bytes(b'\x89PNG\r\n\x1a\nrest')
    report = tmp_path / 'report.md'
    proc = _run(tree, _exclude(tmp_path / 'exclude'), report)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    text = report.read_text(encoding='utf-8')
    assert 'Unverified images: 8' in text
    assert 'Unverified images: 8' in proc.stdout
    for name, kind in (
        ('dot.png', 'png'),
        ('dot.jpg', 'jpg'),
        ('dot.jpeg', 'jpeg'),
        ('dot.gif', 'gif'),
        ('dot.webp', 'webp'),
        ('dot.bmp', 'bmp'),
        ('dot.svg', 'svg'),
        ('raw', 'png'),
    ):
        assert '- %s (%s)' % (name, kind) in text
    assert 'This section does not fail the check.' in text


def test_svg_text_is_scanned_and_still_listed(tmp_path):
    tree = tmp_path / 'tree'
    tree.mkdir()
    planted = 'Ve' + 'NuS'
    (tree / 'mark.svg').write_text('<svg>%s</svg>\n' % planted, encoding='utf-8')
    report = tmp_path / 'report.md'
    proc = _run(tree, _exclude(tmp_path / 'exclude'), report)
    assert proc.returncode == 1
    text = report.read_text(encoding='utf-8')
    assert _hits(text) == ['mark.svg:1']
    assert 'mark.svg:1 %s' % _name_v() in text
    assert '- mark.svg (svg)' in text
    assert 'Unverified images: 1' in text
    assert planted not in text


def test_git_snapshot_omits_excluded_paths(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    subprocess.run(['git', 'init'], cwd=repo, check=True, capture_output=True)
    subprocess.run(['git', 'config', 'user.email', 'qa@example.com'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.name', 'QA'], cwd=repo, check=True)
    (repo / 'keep.txt').write_text('hello\n', encoding='utf-8')
    (repo / 'docs').mkdir()
    (repo / 'docs' / 'team-plan.md').write_text(_name_v() + '\n', encoding='utf-8')
    (repo / '.public-exclude').write_text(
        'docs/team-plan.md # seat charter\n.public-exclude # this list\n',
        encoding='utf-8',
    )
    subprocess.run(['git', 'add', '.'], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ['git', 'commit', '-m', 'snapshot'],
        cwd=repo, check=True, capture_output=True,
    )
    report = tmp_path / 'report.md'
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), '--repo', str(repo), '--report', str(report)],
        check=False, capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    text = report.read_text(encoding='utf-8')
    assert 'Result: PASS' in text
    assert 'team-plan.md' not in text
    assert '| %s | 0 |' % _name_v() in text


def test_pdf_text_layer_is_scanned(tmp_path):
    pytest.importorskip('pypdf')
    pytest.importorskip('reportlab')
    from reportlab.pdfgen import canvas

    tree = tmp_path / 'tree'
    tree.mkdir()
    planted = _email()
    pdf_path = tree / 'note.pdf'
    drawing = canvas.Canvas(str(pdf_path))
    drawing.drawString(72, 720, planted)
    drawing.save()
    report = tmp_path / 'report.md'
    proc = _run(tree, _exclude(tmp_path / 'exclude'), report)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    text = report.read_text(encoding='utf-8')
    assert 'note.pdf:' in text
    assert any(row.startswith('note.pdf:') for row in _hits(text))
    assert 'personal-email' in text
    assert planted not in text


def test_hyphenated_words_are_not_key_shapes(tmp_path):
    """Two hyphenated words end in the same three characters as one prefix.

    The check requires the key shape. Those words, a bare prefix, and a
    tail one character short of the minimum all pass.
    """
    lines = [
        _task_word(),
        _desk_word(),
        'the ' + _task_word() + ' list',
        'a ' + _desk_word() + ' lamp',
        _sk(),
        _ant(),
        _sk() + _proj(),
        _gmark(),
        _xai(),
        _gsk(),
        _hf(),
        _ghp(),
        _fine(),
        _ant() + _body('c', 7),
        _sk() + _body('b', 19),
        _sk() + _proj() + _body('b', 14),
        _gmark() + _body('d', 29),
        _xai() + _body('e', 19),
        _gsk() + _body('f', 19),
        _hf() + _body('g', 29),
        _ghp() + _body('h', 19),
        _fine() + _body('i', 19),
    ]
    tree = tmp_path / 'tree'
    tree.mkdir()
    (tree / 'note.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    report = tmp_path / 'report.md'
    proc = _run(tree, _exclude(tmp_path / 'exclude'), report)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    text = report.read_text(encoding='utf-8')
    assert 'Result: PASS' in text
    assert _hits(text) == []


def test_sources_do_not_contain_forbidden_literals():
    needles = [
        _name_v(), _compound(), _home(), _email(), _sk(), _ant(), _ghp(), _vn(),
        _sat_name(), _mech(), _user_a(), _cam(), _mes(), _fine(),
        _sk() + _proj(), _gmark(), _xai(), _gsk(), _hf(),
    ]
    for path in (SCRIPT, Path(__file__)):
        text = path.read_text(encoding='utf-8')
        lowered = text.casefold()
        for needle in needles:
            assert needle not in text, (path.name, needle)
            assert needle.casefold() not in lowered, (path.name, needle)


def _init_repo(repo: Path) -> None:
    subprocess.run(['git', 'init'], cwd=repo, check=True, capture_output=True)
    subprocess.run(['git', 'config', 'user.email', 'qa@example.com'], cwd=repo, check=True)
    subprocess.run(['git', 'config', 'user.name', 'QA'], cwd=repo, check=True)


def _commit_all(repo: Path) -> None:
    subprocess.run(['git', 'add', '-A'], cwd=repo, check=True, capture_output=True)
    subprocess.run(
        ['git', 'commit', '-m', 'snapshot'],
        cwd=repo, check=True, capture_output=True,
    )


def _write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')


def test_grep_gate_flags_one_line_per_pattern(tmp_path):
    """Each gate needle fails on its own path:line. A clean tree exits 0.

    One line is a mixed-case spelling. Another is a longer token that
    contains the name. The matched text is not printed. The exit code
    is 1 when any line hits, and 0 when none do.
    """
    plants = [
        ('a.txt', 1, 'Ven' + 'us'),
        ('b.txt', 2, 'rubric_' + _name_v()),
        ('c.txt', 1, 'Mech' + 'Forge'),
        ('d.txt', 1, 'Sat' + 'urn'),
        ('e.txt', 1, 'Duggle' + 'bya'),
        ('f.txt', 1, 'Master' + 'Cam'),
        ('g.txt', 1, 'Mes' + 'quite'),
    ]
    tree = tmp_path / 'tree'
    tree.mkdir()
    expected = []
    for rel, lineno, planted in plants:
        body = ('ok\n' * (lineno - 1)) + planted + '\n'
        (tree / rel).write_text(body, encoding='utf-8')
        expected.append('%s:%s' % (rel, lineno))
    report = tmp_path / 'report.md'
    proc = _run(tree, _exclude(tmp_path / 'exclude'), report)
    assert proc.returncode == 1
    text = report.read_text(encoding='utf-8')
    assert 'Result: FAIL' in text
    assert _hits(text) == expected
    for _rel, _lineno, planted in plants:
        assert planted not in text
        assert planted not in proc.stdout

    clean = tmp_path / 'clean'
    clean.mkdir()
    (clean / 'keep.txt').write_text('hello\n', encoding='utf-8')
    clean_report = tmp_path / 'clean.md'
    clean_proc = _run(clean, _exclude(tmp_path / 'ex-clean'), clean_report)
    assert clean_proc.returncode == 0, clean_proc.stdout + clean_proc.stderr
    assert _hits(clean_report.read_text(encoding='utf-8')) == []


def test_excluded_paths_are_not_scanned(tmp_path):
    """Ruled paths drop out of the export. A sibling path is still scanned.

    The shipped exclude list is the one under test. Needles inside
    docs/archive/, docs/handoffs/, a root lead-*.md, .gitleaksignore,
    and any path whose name contains the held product name do not
    become hits. A nested lead-*.md and docs/archive-notes.md do.
    """
    repo = tmp_path / 'repo'
    repo.mkdir()
    _init_repo(repo)
    shutil.copy(REPO / '.public-exclude', repo / '.public-exclude')
    held = _name_v()
    _write(repo, 'docs/archive/old.md', 'Ven' + 'us\n')
    _write(repo, 'docs/handoffs/note.md', 'Mech' + 'Forge\n')
    _write(repo, 'lead-2026.md', 'Sat' + 'urn\n')
    _write(repo, '.gitleaksignore', 'GH' + 'P_\n')
    _write(repo, 'docs/rubric_' + held + '.md', 'Mes' + 'quite\n')
    _write(repo, 'pkg/' + held + '/note.md', 'Master' + 'Cam\n')
    _write(repo, 'docs/archive-notes.md', 'ok\nok\n' + 'Sat' + 'urn\n')
    _write(repo, 'nested/lead-note.md', 'Duggle' + 'bya\n')
    _write(repo, 'keep.txt', 'hello\n')
    _commit_all(repo)
    report = tmp_path / 'report.md'
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), '--repo', str(repo), '--report', str(report)],
        check=False, capture_output=True, text=True,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    text = report.read_text(encoding='utf-8')
    assert _hits(text) == [
        'docs/archive-notes.md:3',
        'nested/lead-note.md:1',
    ]
    for absent in (
        'docs/archive/old.md',
        'docs/handoffs/note.md',
        'lead-2026.md',
        '.gitleaksignore',
        'docs/rubric_' + held + '.md',
        'pkg/' + held + '/note.md',
        '.public-exclude',
    ):
        assert absent not in text
    for planted in (
        'Ven' + 'us',
        'Mech' + 'Forge',
        'Mes' + 'quite',
        'Master' + 'Cam',
        'GH' + 'P_',
        'Duggle' + 'bya',
    ):
        assert planted not in text


def test_same_named_checker_file_is_not_skipped(tmp_path):
    """The checker and this test are scanned. A planted copy of the same name fails.

    The real sources have no needle, so a tree of just those two files
    passes. Skipping the filename would also pass that tree, so a
    second tree writes a needle into a file of the same name and must
    fail on that path:line.
    """
    clean = tmp_path / 'clean'
    (clean / 'scripts').mkdir(parents=True)
    (clean / 'tests').mkdir()
    shutil.copy(SCRIPT, clean / 'scripts' / 'public_export_check.py')
    shutil.copy(Path(__file__), clean / 'tests' / 'test_public_export_check.py')
    report = tmp_path / 'clean.md'
    proc = _run(clean, _exclude(tmp_path / 'ex-clean'), report)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert _hits(report.read_text(encoding='utf-8')) == []

    planted_tree = tmp_path / 'planted'
    (planted_tree / 'scripts').mkdir(parents=True)
    planted = 'Ven' + 'us'
    (planted_tree / 'scripts' / 'public_export_check.py').write_text(
        planted + '\n', encoding='utf-8',
    )
    planted_report = tmp_path / 'planted.md'
    planted_proc = _run(planted_tree, _exclude(tmp_path / 'ex-planted'), planted_report)
    assert planted_proc.returncode == 1
    planted_text = planted_report.read_text(encoding='utf-8')
    assert _hits(planted_text) == ['scripts/public_export_check.py:1']
    assert planted not in planted_text


def test_missing_exclude_exits_2(tmp_path):
    tree = tmp_path / 'tree'
    tree.mkdir()
    (tree / 'keep.txt').write_text('hello\n', encoding='utf-8')
    proc = subprocess.run(
        [
            sys.executable, str(SCRIPT),
            '--tree', str(tree),
            '--exclude', str(tmp_path / 'missing'),
            '--report', str(tmp_path / 'report.md'),
        ],
        check=False, capture_output=True, text=True,
    )
    assert proc.returncode == 2
    assert not (tmp_path / 'report.md').exists()
