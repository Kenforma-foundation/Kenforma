"""Generated Lists, BOM, cause-and-effect matrix, CHANGES, and MD5SUMS."""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

from kenforma.pid.layout import Layout
from kenforma.pid.model import (
    EQUIPMENT_TYPES,
    INSTRUMENT_TYPES,
    VALVE_TYPES,
    PidProject,
)
from kenforma.pid.sheet import write_sheet_pdf

SPREADSHEET_SUFFIXES = frozenset({'.xlsx', '.xls', '.xlsm', '.xlsb', '.ods'})
MD5_SKIP_NAMES = frozenset({'MD5SUMS'})


def _csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)


def _markdown(path: Path, title: str, headers: list[str], rows: list[list[str]]) -> None:
    lines = [f'# {title}', '', '| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join(['---'] * len(headers)) + ' |']
    for row in rows:
        lines.append('| ' + ' | '.join(row) + ' |')
    lines.append('')
    path.write_text('\n'.join(lines), encoding='utf-8')


def _write_table(directory: Path, stem: str, title: str, headers: list[str], rows: list[list[str]]) -> None:
    _csv(directory / f'{stem}.csv', headers, rows)
    _markdown(directory / f'{stem}.md', title, headers, rows)


def line_rows(project: PidProject) -> tuple[list[str], list[list[str]]]:
    headers = ['line_number', 'from', 'to', 'service', 'size', 'rating', 'kind', 'citation']
    rows: list[list[str]] = []
    seen: set[tuple[str, str, str]] = set()
    for edge in project.connections:
        key = (edge.line_number, edge.from_ref.key(), edge.to_ref.key())
        if key in seen:
            continue
        seen.add(key)
        rows.append([
            edge.line_number,
            edge.from_ref.key(),
            edge.to_ref.key(),
            edge.service,
            edge.size,
            edge.rating,
            edge.kind,
            edge.citation,
        ])
    rows.sort(key=lambda row: (row[6], row[0], row[1]))
    return headers, rows


def valve_rows(project: PidProject) -> tuple[list[str], list[list[str]]]:
    headers = ['tag', 'type', 'service', 'size', 'rating', 'model', 'status', 'citation']
    rows = [
        [tag.tag, tag.type, tag.service, tag.size, tag.rating, tag.model, tag.status, tag.citation]
        for tag in project.live_tags()
        if tag.type in VALVE_TYPES
    ]
    rows.sort()
    return headers, rows


def instrument_rows(project: PidProject) -> tuple[list[str], list[list[str]]]:
    headers = ['tag', 'type', 'service', 'size', 'rating', 'model', 'status', 'citation']
    rows = [
        [tag.tag, tag.type, tag.service, tag.size, tag.rating, tag.model, tag.status, tag.citation]
        for tag in project.live_tags()
        if tag.type in INSTRUMENT_TYPES
    ]
    rows.sort()
    return headers, rows


def equipment_rows(project: PidProject) -> tuple[list[str], list[list[str]]]:
    headers = ['tag', 'type', 'service', 'size', 'rating', 'model', 'status', 'citation']
    rows = [
        [tag.tag, tag.type, tag.service, tag.size, tag.rating, tag.model, tag.status, tag.citation]
        for tag in project.live_tags()
        if tag.type in EQUIPMENT_TYPES
    ]
    rows.sort()
    return headers, rows


def bom_rows(project: PidProject) -> tuple[list[str], list[list[str]]]:
    headers = ['tag', 'type', 'model', 'size', 'rating', 'status', 'citation']
    rows = [
        [tag.tag, tag.type, tag.model, tag.size, tag.rating, tag.status, tag.citation]
        for tag in project.live_tags()
        if tag.type not in {'off_sheet'}
    ]
    rows.sort()
    return headers, rows


def cause_effect_rows(project: PidProject) -> tuple[list[str], list[list[str]]]:
    causes: list[str] = []
    effects: list[str] = []
    for interlock in project.interlocks:
        for name in interlock.causes:
            if name not in causes:
                causes.append(name)
        for name in interlock.effects:
            if name not in effects:
                effects.append(name)
    headers = ['cause \\ effect', *effects, 'description']
    marks: dict[tuple[str, str], str] = {}
    descriptions: dict[str, list[str]] = {}
    for interlock in project.interlocks:
        for cause in interlock.causes:
            descriptions.setdefault(cause, []).append(interlock.description)
            for effect in interlock.effects:
                marks[(cause, effect)] = interlock.id
    rows: list[list[str]] = []
    for cause in causes:
        row = [cause]
        for effect in effects:
            row.append(marks.get((cause, effect), ''))
        row.append('; '.join(descriptions.get(cause, [])))
        rows.append(row)
    if not rows:
        rows = [['(none)', *([''] * len(effects)), '']]
    return headers, rows


def write_lists(project: PidProject, directory: Path) -> None:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for stem, title, factory in (
        ('line_list', 'Line list', line_rows),
        ('valve_list', 'Valve list', valve_rows),
        ('instrument_list', 'Instrument list', instrument_rows),
        ('equipment_list', 'Equipment list', equipment_rows),
        ('bom', 'Bill of materials', bom_rows),
        ('cause_and_effect', 'Cause-and-effect matrix', cause_effect_rows),
    ):
        headers, rows = factory(project)
        _write_table(directory, stem, title, headers, rows)


def write_changes(project: PidProject, directory: Path, previous: PidProject | None) -> None:
    lines = [f'# CHANGES {project.pass_id}', '']
    if previous is None:
        lines.append('Initial pass.')
        lines.append('')
        for row in project.changelog:
            lines.append(f'- {row.id} ({row.at}): {row.text}')
    else:
        prev_tags = set(previous.tags)
        curr_tags = set(project.tags)
        added = sorted(curr_tags - prev_tags)
        removed = sorted(prev_tags - curr_tags)
        status_changes = []
        for name in sorted(curr_tags & prev_tags):
            if previous.tags[name].status != project.tags[name].status:
                status_changes.append(
                    f'{name}: {previous.tags[name].status} -> {project.tags[name].status}'
                )
        if added:
            lines.append('Added tags: ' + ', '.join(added))
        if removed:
            lines.append('Removed tags: ' + ', '.join(removed))
        if status_changes:
            lines.append('Status changes:')
            for item in status_changes:
                lines.append(f'- {item}')
        new_changelog = project.changelog[len(previous.changelog):]
        if new_changelog:
            lines.append('Changelog append:')
            for row in new_changelog:
                lines.append(f'- {row.id} ({row.at}): {row.text}')
        if not added and not removed and not status_changes and not new_changelog:
            lines.append('No tag or changelog delta versus the previous pass.')
    lines.append('')
    path = Path(directory) / 'CHANGES'
    path.write_text('\n'.join(lines), encoding='utf-8')


def file_md5(path: Path) -> str:
    digest = hashlib.md5()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def should_checksum(path: Path) -> bool:
    if path.name in MD5_SKIP_NAMES:
        return False
    if path.suffix.lower() in SPREADSHEET_SUFFIXES:
        return False
    return path.is_file()


def write_md5sums(directory: Path) -> Path:
    directory = Path(directory)
    entries: list[tuple[str, str]] = []
    for path in sorted(directory.rglob('*')):
        if not should_checksum(path):
            continue
        relative = path.relative_to(directory).as_posix()
        entries.append((file_md5(path), relative))
    text = ''.join(f'{digest}  {name}\n' for digest, name in entries)
    out = directory / 'MD5SUMS'
    out.write_text(text, encoding='utf-8')
    return out


def verify_md5sums(directory: Path) -> list[str]:
    """Return mismatch messages. Empty means the checksums verify."""
    directory = Path(directory)
    listing = directory / 'MD5SUMS'
    if not listing.is_file():
        return ['MD5SUMS is missing']
    issues: list[str] = []
    seen: set[str] = set()
    for line in listing.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        digest, _, name = line.partition('  ')
        if not name:
            issues.append(f'bad MD5SUMS line: {line!r}')
            continue
        seen.add(name)
        path = directory / name
        if not path.is_file():
            issues.append(f'{name} listed in MD5SUMS is missing')
            continue
        actual = file_md5(path)
        if actual != digest:
            issues.append(f'{name} MD5 mismatch: listed {digest}, actual {actual}')
    for path in directory.rglob('*'):
        if not should_checksum(path):
            continue
        relative = path.relative_to(directory).as_posix()
        if relative not in seen:
            issues.append(f'{relative} is not in MD5SUMS')
    return issues


def write_generated(
    project: PidProject,
    layout: Layout,
    directory: Path,
    previous: PidProject | None = None,
) -> None:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    write_lists(project, directory)
    write_sheet_pdf(project, layout, directory / 'sheet.pdf')
    write_changes(project, directory, previous)
    from kenforma.pid.dexpi import export_dexpi
    export_dexpi(project, directory)
    write_md5sums(directory)
