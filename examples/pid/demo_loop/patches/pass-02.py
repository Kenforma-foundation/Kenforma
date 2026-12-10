"""Pass 2: retire FI-1001 and add TI-1002. Append-only history."""

from __future__ import annotations

from pathlib import Path

from kenforma.pid.changelog import append_changelog
from kenforma.pid.model import ChangelogRow, dump_yaml, load_yaml

NEW_INSTRUMENT = {
    'tag': 'TI-1002',
    'type': 'temperature_indicator',
    'service': 'cooling water',
    'size': '1/2 in (15 mm) (ASSUMED)',
    'rating': '150 lb (PN20) (ASSUMED)',
    'model': 'Generic local temperature indicator (TBD)',
    'status': 'PROPOSED',
    'citation': 'TBD',
    'ports': ['inlet'],
    'description': 'Local temperature indicator on the exchanger inlet.',
    'sheet': '1',
}

NEW_CONNECTION = {
    'from': {'tag': 'HX-1001', 'port': 'inlet'},
    'to': {'tag': 'TI-1002', 'port': 'inlet'},
    'service': 'cooling water',
    'size': '1/2 in (15 mm) (ASSUMED)',
    'rating': '150 lb (PN20) (ASSUMED)',
    'line_number': '1/2"-CW-TI-1002',
    'kind': 'process',
    'off_sheet': False,
    'citation': 'ASSUMED',
}


def apply(source_dir) -> None:
    source_dir = Path(source_dir)
    tags_doc = load_yaml(source_dir / 'tags.yaml')
    tags = list(tags_doc.get('tags') or [])
    found = False
    for item in tags:
        if item.get('tag') == 'FI-1001':
            item['status'] = 'RETIRED'
            found = True
    if not found:
        raise RuntimeError('FI-1001 is missing from the tag register')
    if not any(item.get('tag') == 'TI-1002' for item in tags):
        tags.append(NEW_INSTRUMENT)
    dump_yaml(source_dir / 'tags.yaml', {'tags': tags})

    conn_doc = load_yaml(source_dir / 'connections.yaml')
    connections = [
        edge for edge in (conn_doc.get('connections') or [])
        if not (
            (edge.get('from') or {}).get('tag') == 'FE-1001'
            and (edge.get('to') or {}).get('tag') == 'FI-1001'
        )
    ]
    if not any(
        (edge.get('to') or {}).get('tag') == 'TI-1002' for edge in connections
    ):
        connections.append(NEW_CONNECTION)
    dump_yaml(source_dir / 'connections.yaml', {'connections': connections})

    retired_doc = load_yaml(source_dir / 'retired_tags.yaml')
    retired = list(retired_doc.get('retired') or [])
    if not any(item.get('tag') == 'FI-1001' for item in retired):
        retired.append({
            'tag': 'FI-1001',
            'prefix': 'FI',
            'number': '1001',
            'retired_in': 'pass-02',
            'reason': 'Replaced by TI-1002 as the local indicator on this loop.',
        })
    dump_yaml(source_dir / 'retired_tags.yaml', {'retired': retired})

    notes_doc = load_yaml(source_dir / 'notes.yaml')
    notes = list(notes_doc.get('notes') or [])
    if not any('TI-1002' in str(note) for note in notes):
        notes.append({
            'text': 'TI-1002 added on the exchanger inlet (TBD). FI-1001 is retired.',
            'tags': ['TI-1002'],
        })
    dump_yaml(source_dir / 'notes.yaml', {'notes': notes})

    project = load_yaml(source_dir / 'project.yaml')
    project['pass_id'] = 'pass-02'
    dump_yaml(source_dir / 'project.yaml', project)

    append_changelog(
        source_dir / 'changelog.yaml',
        ChangelogRow(
            id='003',
            at='2026-11-27',
            text=(
                'Retired FI-1001 (number never reused for prefix FI) and '
                'added TI-1002 on the exchanger inlet.'
            ),
        ),
    )
