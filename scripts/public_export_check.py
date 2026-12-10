#!/usr/bin/env python3
"""
scripts/public_export_check.py
==============================
QA check for the public snapshot.

The public release is a fresh repository made from one clean tree.
This private repository keeps full history. The snapshot is
``git ls-files`` minus ``.public-exclude``. This script copies that
set into a temp directory and fails if a forbidden pattern, a
gitleaks finding, or an excluded path is present.

The grep gate runs on that exported tree only. Name needles are
case-insensitive and joined from pieces. Provider API keys fail on a
key shape: a prefix plus a minimum run of key characters, not on the
bare prefix. A hyphenated word is not a key. Every hit is printed as
``path:line``. The matched text is not printed. Any hit exits non-zero.

Self-match
----------
This file and ``tests/test_public_export_check.py`` are in the
exported tree. They are scanned. They are not excluded by name, and
no line range is skipped. Each needle is assembled from pieces so a
definition line does not contain the needle it defines. A literal
needle in either file would be a hit in that file.

Owned by the QA seat. Not a required CI job: current main still has
findings the redaction pull requests remove. Run it with
``make public-check``. The job is not in CI.

Usage
-----
    python3 scripts/public_export_check.py --report public-export-report.md
    python3 scripts/public_export_check.py --tree DIR --exclude FILE --report OUT
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path


RASTER_EXTENSIONS = frozenset({
    '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.tif', '.tiff', '.ico',
    '.avif', '.heic', '.heif', '.jp2', '.jpe', '.jfif', '.pnm', '.pgm',
    '.ppm', '.pbm', '.tga', '.dds', '.exr', '.hdr', '.pcx', '.psd',
    '.svgz',
})


def identity_terms():
    """Case-insensitive name needles. Pieces, so this line is not a hit.

    The label is the needle. Callers must not print the matched text
    from the file under scan; the label is the canonical spelling.
    Lead ruled the second name is a fail on any capitalization.
    """
    return (
        'ven' + 'us',
        'mech' + 'forge',
        'sat' + 'urn',
        'duggle' + 'bya',
        'master' + 'cam',
        'mes' + 'quite',
    )


def pattern_specs():
    """(label, needle, mode). Mode is ``casefold`` or ``exact``.

    The case-insensitive name gate is ``identity_terms``. Provider key
    shapes are ``provider_key_specs``. Pieces, so this source is not a hit.
    """
    return (
        ('ven' + 'us', 'ven' + 'us', 'casefold'),
        ('sat' + 'urn' + 'atomics', 'sat' + 'urn' + 'atomics', 'exact'),
        ('home-path', '/home/' + 'aduggleby', 'exact'),
        ('personal-email', 'aduggleby' + '@' + 'gmail.com', 'exact'),
        ('VN-' + '001', 'VN-' + '001', 'exact'),
    )


def provider_key_specs():
    """(label, compiled pattern) for provider API-key shapes.

    Each prefix is joined from pieces so this source does not contain
    it. The pattern requires a minimum run of key characters after the
    prefix. A bare prefix is not a hit, and neither is a hyphenated word.
    """
    cached = getattr(provider_key_specs, '_cached', None)
    if cached is not None:
        return cached
    sk = 's' + 'k' + '-'
    ant = sk + 'an' + 't' + '-'
    proj = 'pr' + 'oj' + '-'
    gmark = 'A' + 'I' + 'za'
    xai = 'x' + 'a' + 'i' + '-'
    gsk = 'g' + 's' + 'k' + '_'
    hf = 'h' + 'f' + '_'
    ghp = 'g' + 'h' + 'p' + '_'
    fine = 'git' + 'hub_' + 'pat' + '_'
    dash = '[A-Za-z0-9_-]'
    alnum = '[A-Za-z0-9]'
    google = '[0-9A-Za-z_-]'
    fine_body = '[A-Za-z0-9_]'
    rows = (
        ('anthropic-key', re.escape(ant) + dash + '{8,}'),
        ('openai-key', re.escape(sk) + '(?:' + re.escape(proj) + ')?' + dash + '{20,}'),
        ('google-key', re.escape(gmark) + google + '{30,}'),
        ('x-ai-key', re.escape(xai) + alnum + '{20,}'),
        ('groq-key', re.escape(gsk) + alnum + '{20,}'),
        ('huggingface-key', re.escape(hf) + alnum + '{30,}'),
        ('github-token', re.escape(ghp) + alnum + '{20,}'),
        ('github-fine-grained-pat', re.escape(fine) + fine_body + '{20,}'),
    )
    cached = tuple((label, re.compile(expr)) for label, expr in rows)
    provider_key_specs._cached = cached
    return cached


def load_patterns(path: Path) -> list[str]:
    """Gitignore-style patterns. Blank lines and ``#`` lines are comments.

    A trailing `` #`` comment is stripped so a pattern line can carry
    its reason. ``!`` negation is not supported.
    """
    patterns = []
    for line in path.read_text(encoding='utf-8').splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue
        if ' #' in line:
            line = line.split(' #', 1)[0]
        pattern = line.strip()
        if pattern:
            patterns.append(pattern)
    return patterns


def _translate(pattern: str) -> str:
    """Translate a gitignore glob body into a regular expression."""
    parts: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith('**', i):
            parts.append('.*')
            i += 2
            continue
        char = pattern[i]
        if char == '*':
            parts.append('[^/]*')
        elif char == '?':
            parts.append('[^/]')
        else:
            parts.append(re.escape(char))
        i += 1
    return ''.join(parts)


def compile_pattern(pattern: str) -> re.Pattern[str]:
    """One gitignore pattern, matched against a repo-relative posix path.

    A pattern with a slash, or a leading slash, is anchored at the
    repository root. A trailing slash matches files inside that
    directory. ``*`` does not cross ``/``. ``**`` does.
    """
    directory = pattern.endswith('/')
    body = pattern[:-1] if directory else pattern
    if body.startswith('/'):
        body = body[1:]
        anchored = True
    else:
        anchored = '/' in body
    translated = _translate(body)
    prefix = '^' if anchored else '(?:^|.*/)'
    if directory:
        expr = prefix + translated + '/.+$'
    else:
        expr = prefix + translated + '$'
    return re.compile(expr)


def compile_patterns(patterns: list[str]) -> list[re.Pattern[str]]:
    return [compile_pattern(pattern) for pattern in patterns]


def is_excluded(rel: str, compiled: list[re.Pattern[str]]) -> bool:
    path = rel.replace('\\', '/').lstrip('/')
    return any(cre.fullmatch(path) for cre in compiled)


def git_ls_files(repo: Path) -> list[str]:
    git = shutil.which('git')
    if git is None:
        raise RuntimeError('git not found on PATH')
    proc = subprocess.run(
        [git, 'ls-files', '-z'],
        cwd=repo,
        check=False,
        capture_output=True,
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode('utf-8', 'replace').strip()
        raise RuntimeError(detail or 'git ls-files failed')
    return [
        part.decode('utf-8', 'surrogateescape')
        for part in proc.stdout.split(b'\0')
        if part
    ]


def build_snapshot(repo: Path, compiled: list[re.Pattern[str]], dest: Path) -> None:
    """Copy tracked files that the exclude list does not drop."""
    for rel in git_ls_files(repo):
        if is_excluded(rel, compiled):
            continue
        src = repo / rel
        if not src.is_file():
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)


def _sniff_raster(head: bytes) -> str | None:
    if head.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'jpeg'
    if head.startswith((b'GIF87a', b'GIF89a')):
        return 'gif'
    if len(head) >= 12 and head.startswith(b'RIFF') and head[8:12] == b'WEBP':
        return 'webp'
    if head.startswith((b'II*\x00', b'MM\x00*')):
        return 'tiff'
    return None


def image_kind(path: Path, head: bytes) -> str | None:
    """``png``, ``svg``, or another raster kind. ``None`` if not an image.

    SVG is an image for the unverified list and is also text.
    """
    suffix = path.suffix.lower()
    if suffix == '.png':
        return 'png'
    if suffix == '.svg':
        return 'svg'
    if suffix in RASTER_EXTENSIONS:
        return suffix[1:]
    sniffed = _sniff_raster(head)
    if sniffed is not None:
        return sniffed
    return None


def _line_hits(line: str, specs) -> list[str]:
    """Labels for one line. A label is recorded once.

    Name needles are case-insensitive. Exact needles keep the mode in
    ``pattern_specs``. Provider keys match the compiled key shape.
    """
    folded = line.casefold()
    hits: list[str] = []
    seen: set[str] = set()

    def add(label: str) -> None:
        if label not in seen:
            hits.append(label)
            seen.add(label)

    for term in identity_terms():
        if term.casefold() in folded:
            add(term)
    for label, needle, mode in specs:
        if mode == 'casefold':
            if needle.casefold() in folded:
                add(label)
        elif needle in line:
            add(label)
    for label, pattern in provider_key_specs():
        if pattern.search(line):
            add(label)
    return hits


def scan_text(rel: str, text: str, specs, findings: list[tuple[str, int, str]]) -> None:
    for lineno, line in enumerate(text.splitlines(), 1):
        for label in _line_hits(line, specs):
            findings.append((rel, lineno, label))


def _read_text(path: Path) -> str | None:
    """Decoded text, or ``None`` when the file is binary."""
    data = path.read_bytes()
    if b'\0' in data:
        return None
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError:
        return data.decode('latin-1')


def scan_pdf(path: Path, rel: str, specs, findings, warnings: list[str], state: dict) -> None:
    try:
        from pypdf import PdfReader
    except ImportError:
        if not state['pdf_warned']:
            warnings.append('pypdf not available; PDF text layer not scanned')
            state['pdf_warned'] = True
        return
    try:
        reader = PdfReader(str(path))
        pages = reader.pages
    except Exception:
        findings.append((rel, 1, 'unreadable-pdf'))
        return
    lineno = 1
    for page in pages:
        try:
            extracted = page.extract_text() or ''
        except Exception:
            findings.append((rel, lineno, 'unreadable-pdf'))
            return
        for line in extracted.splitlines() or ['']:
            for label in _line_hits(line, specs):
                findings.append((rel, lineno, label))
            lineno += 1


def scan_gitleaks(tree: Path, findings: list[tuple[str, int, str]], warnings: list[str]) -> None:
    binary = shutil.which('gitleaks')
    if binary is None:
        warnings.append('gitleaks not run')
        return
    fd, name = tempfile.mkstemp(prefix='public-export-gitleaks-', suffix='.json')
    os.close(fd)
    report_path = Path(name)
    report_path.unlink()
    command = [
        binary, 'detect', '--no-git', '--source', str(tree),
        '--no-banner', '--redact', '--log-level', 'error',
        '--report-format', 'json', '--report-path', str(report_path),
        '--exit-code', '1',
    ]
    try:
        try:
            proc = subprocess.run(
                command,
                cwd=tree,
                check=False,
                capture_output=True,
                timeout=900,
            )
        except subprocess.TimeoutExpired:
            findings.append(('(gitleaks)', 1, 'gitleaks-error'))
            warnings.append('gitleaks timed out')
            return
        data: list = []
        if report_path.is_file():
            raw = report_path.read_text(encoding='utf-8', errors='replace').strip()
            if raw:
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    parsed = None
                if isinstance(parsed, list):
                    data = parsed
                elif isinstance(parsed, dict):
                    rows = parsed.get('findings', parsed.get('Results', []))
                    if isinstance(rows, list):
                        data = rows
    finally:
        report_path.unlink(missing_ok=True)
    for row in data:
        if not isinstance(row, dict):
            continue
        rel = str(row.get('File') or row.get('file') or '')
        # gitleaks reports a path under the source. Keep it relative.
        rel = rel.replace('\\', '/')
        source = str(tree).replace('\\', '/')
        if rel.startswith(source + '/'):
            rel = rel[len(source) + 1:]
        line = row.get('StartLine') or row.get('startLine') or 1
        try:
            lineno = int(line)
        except (TypeError, ValueError):
            lineno = 1
        rule = str(row.get('RuleID') or row.get('rule') or 'finding')
        findings.append((rel or '(gitleaks)', lineno, 'gitleaks:' + rule))
    if proc.returncode not in (0, 1) or (proc.returncode == 1 and not data):
        findings.append(('(gitleaks)', 1, 'gitleaks-error'))
        warnings.append('gitleaks exited %s without findings' % proc.returncode)


def iter_files(tree: Path) -> list[Path]:
    files = [path for path in tree.rglob('*') if path.is_file()]
    files.sort()
    return files


def check_tree(tree: Path, patterns: list[str]) -> dict:
    """Scan a snapshot directory. Public entry used by the CLI."""
    compiled = compile_patterns(patterns)
    specs = pattern_specs()
    findings: list[tuple[str, int, str]] = []
    warnings: list[str] = []
    unverified: list[tuple[str, str]] = []
    pdf_state = {'pdf_warned': False}
    for path in iter_files(tree):
        rel = path.relative_to(tree).as_posix()
        # Not part of the exported tree. Record the leak and do not
        # scan: the grep gate runs after .public-exclude.
        if is_excluded(rel, compiled):
            findings.append((rel, 1, 'excluded-path'))
            continue
        with path.open('rb') as handle:
            head = handle.read(16)
        kind = image_kind(path, head)
        if kind is not None:
            unverified.append((rel, kind))
            if kind != 'svg':
                continue
        if path.suffix.lower() == '.pdf':
            scan_pdf(path, rel, specs, findings, warnings, pdf_state)
            continue
        if kind == 'svg':
            text = _read_text(path)
            if text is not None:
                scan_text(rel, text, specs, findings)
            continue
        text = _read_text(path)
        if text is None:
            continue
        scan_text(rel, text, specs, findings)
    scan_gitleaks(tree, findings, warnings)
    findings.sort()
    unverified.sort()
    return {
        'findings': findings,
        'warnings': warnings,
        'unverified': unverified,
    }


def _counts(findings: list[tuple[str, int, str]]) -> list[tuple[str, int]]:
    labels = [label for _rel, _line, label in findings]
    counts = Counter(labels)
    # Roll rule-specific gitleaks rows into one bucket for the summary,
    # and keep the rule id on each finding line.
    gitleaks = 0
    rows = []
    labels = [spec[0] for spec in pattern_specs()]
    labels.extend(identity_terms())
    labels.extend(label for label, _pattern in provider_key_specs())
    seen = []
    for label in labels:
        if label not in seen:
            seen.append(label)
    for label in seen:
        rows.append((label, counts.pop(label, 0)))
    for label, count in list(counts.items()):
        if label.startswith('gitleaks:') or label == 'gitleaks-error':
            gitleaks += count
            counts.pop(label, None)
    rows.append(('gitleaks', gitleaks))
    rows.append(('excluded-path', counts.pop('excluded-path', 0)))
    rows.append(('unreadable-pdf', counts.pop('unreadable-pdf', 0)))
    for label, count in sorted(counts.items()):
        rows.append((label, count))
    return rows


def _top_files(findings: list[tuple[str, int, str]], limit: int = 10) -> list[tuple[str, int]]:
    counts = Counter(rel for rel, _line, _label in findings)
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return ordered[:limit]


def _hit_lines(findings: list[tuple[str, int, str]]) -> list[str]:
    """Every pattern hit as ``path:line``, once per line, sorted.

    Leak rows, unreadable PDFs, and gitleaks rows are not pattern hits.
    They stay in the findings list.
    """
    skip = {'excluded-path', 'unreadable-pdf', 'gitleaks-error'}
    rows = []
    seen = set()
    for rel, lineno, label in findings:
        if label in skip or label.startswith('gitleaks:'):
            continue
        key = (rel, lineno)
        if key in seen:
            continue
        seen.add(key)
        rows.append('%s:%s' % (rel, lineno))
    rows.sort()
    return rows


def render_report(result: dict) -> str:
    findings = result['findings']
    warnings = result['warnings']
    unverified = result['unverified']
    status = 'FAIL' if findings else 'PASS'
    hit_lines = _hit_lines(findings)
    lines = [
        '# Public export check',
        '',
        'Result: %s' % status,
        '',
        '## Hits',
        '',
    ]
    if hit_lines:
        lines.extend(hit_lines)
    else:
        lines.append('None.')
    lines.extend([
        '',
        '## Warnings',
        '',
    ])
    if warnings:
        for warning in warnings:
            if warning == 'gitleaks not run':
                lines.append('- WARN: gitleaks not run')
            else:
                lines.append('- WARN: %s' % warning)
    else:
        lines.append('None.')
    lines.extend(['', '## Counts', ''])
    lines.append('| Pattern | Count |')
    lines.append('|---|---|')
    for label, count in _counts(findings):
        lines.append('| %s | %s |' % (label, count))
    lines.extend(['', '## Top files', ''])
    top = _top_files(findings)
    if top:
        lines.append('| File | Findings |')
        lines.append('|---|---|')
        for rel, count in top:
            lines.append('| %s | %s |' % (rel, count))
    else:
        lines.append('None.')
    lines.extend(['', '## Findings', ''])
    if findings:
        for rel, lineno, label in findings:
            lines.append('- %s:%s %s' % (rel, lineno, label))
    else:
        lines.append('None.')
    lines.extend([
        '',
        '## Unverified images',
        '',
        'This section does not fail the check. Every PNG, every SVG,',
        'and every other raster needs a human or vision pass before the',
        'public flip. SVG is also scanned as text.',
        '',
        'Unverified images: %s' % len(unverified),
        '',
    ])
    if unverified:
        for rel, kind in unverified:
            lines.append('- %s (%s)' % (rel, kind))
    else:
        lines.append('None.')
    lines.append('')
    return '\n'.join(lines)


def repo_root_from(start: Path) -> Path:
    git = shutil.which('git')
    if git is None:
        raise RuntimeError('git not found on PATH')
    proc = subprocess.run(
        [git, 'rev-parse', '--show-toplevel'],
        cwd=start,
        check=False,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or 'not a git repository'
        raise RuntimeError(detail)
    return Path(proc.stdout.strip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Check a public-export snapshot.')
    parser.add_argument('--repo', type=Path, default=None, help='Git repository to snapshot')
    parser.add_argument('--tree', type=Path, default=None, help='Scan this tree instead of building a snapshot')
    parser.add_argument('--exclude', type=Path, default=None, help='Exclude list (default: REPO/.public-exclude)')
    parser.add_argument('--report', type=Path, default=None, help='Write the markdown report here')
    args = parser.parse_args(argv)
    if args.tree is not None and args.repo is not None:
        print('--tree and --repo are mutually exclusive', file=sys.stderr)
        return 2
    try:
        if args.tree is not None:
            tree = args.tree.resolve()
            exclude_path = args.exclude
            if exclude_path is None:
                exclude_path = tree / '.public-exclude'
            if not exclude_path.is_file():
                print('exclude list not found: %s' % exclude_path, file=sys.stderr)
                return 2
            patterns = load_patterns(exclude_path)
            result = check_tree(tree, patterns)
        else:
            start = args.repo.resolve() if args.repo is not None else Path.cwd()
            repo = start if args.repo is not None else repo_root_from(start)
            exclude_path = args.exclude if args.exclude is not None else repo / '.public-exclude'
            if not exclude_path.is_file():
                print('exclude list not found: %s' % exclude_path, file=sys.stderr)
                return 2
            patterns = load_patterns(exclude_path)
            compiled = compile_patterns(patterns)
            with tempfile.TemporaryDirectory(prefix='public-export-') as tmp:
                snapshot = Path(tmp)
                build_snapshot(repo, compiled, snapshot)
                result = check_tree(snapshot, patterns)
                report = render_report(result)
                _emit(report, args.report)
                return 1 if result['findings'] else 0
        report = render_report(result)
        _emit(report, args.report)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 1 if result['findings'] else 0


def _emit(report: str, report_path: Path | None) -> None:
    sys.stdout.write(report)
    if not report.endswith('\n'):
        sys.stdout.write('\n')
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding='utf-8')


if __name__ == '__main__':
    sys.exit(main())
