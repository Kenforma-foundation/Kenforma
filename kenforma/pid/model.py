"""Source-of-truth data model for a P&ID pass.

Plain YAML files under ``passes/<pass-id>/source/``. Generated artefacts
never feed back into this model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

from kenforma.pid.deps import require_yaml
from kenforma.pid.errors import PidError

LIVE_STATUSES = frozenset({'PROPOSED', 'ADOPTED'})
ALL_STATUSES = LIVE_STATUSES | {'RETIRED'}
ALLOWED_CITATION_LABELS = frozenset({'TBD', 'ASSUMED', 'ENGINEERING ESTIMATE'})
FORBIDDEN_DIR_NAMES = frozenset({'out', 'build', 'dist', 'target'})

# ISA-style: prefix by function, hyphen, loop number.
DEFAULT_TAG_PATTERN = r'^(?P<prefix>[A-Z]+)-(?P<number>\d+)$'

VALVE_TYPES = frozenset({
    'valve', 'isolation_valve', 'check_valve', 'control_valve', 'relief',
})
INSTRUMENT_TYPES = frozenset({
    'instrument', 'flow_element', 'flow_transmitter', 'flow_indicator',
    'temperature_element', 'temperature_transmitter', 'temperature_switch',
    'temperature_indicator', 'pressure_transmitter', 'pressure_indicator',
    'switch', 'transmitter', 'indicator', 'element',
})
EQUIPMENT_TYPES = frozenset({
    'tank', 'vessel', 'pump', 'heat_exchanger', 'compressor', 'exchanger',
})
TERMINAL_TYPES = frozenset({
    'tank', 'vessel', 'vent', 'off_sheet', 'atmosphere',
})
TAP_TYPES = INSTRUMENT_TYPES
RELIEF_TYPES = frozenset({'relief'})
VENT_TYPES = frozenset({'vent'})


def refuse_forbidden_dirname(name: str) -> None:
    stem = Path(name).name
    if stem.lower() in FORBIDDEN_DIR_NAMES:
        raise PidError(
            f"pass folder {name!r} is refused; use passes/<pass-id>/ "
            f"(not out/, build/, dist/, or target/)."
        )


def load_yaml(path: Path) -> Any:
    yaml = require_yaml()
    text = Path(path).read_text(encoding='utf-8')
    data = yaml.safe_load(text)
    return {} if data is None else data


def dump_yaml(path: Path, data: Any) -> None:
    yaml = require_yaml()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    dumped = yaml.safe_dump(
        data,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )
    path.write_text(dumped, encoding='utf-8')


def _as_tuple(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    return tuple(str(item) for item in value)


def _mapping(value: Any, what: str) -> dict[str, Any]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise PidError(f'{what} must be a mapping, got {type(value).__name__}')
    return dict(value)


@dataclass(frozen=True)
class PortRef:
    tag: str
    port: str

    def key(self) -> str:
        return f'{self.tag}/{self.port}'

    @classmethod
    def from_raw(cls, raw: Any, what: str) -> PortRef:
        if isinstance(raw, str):
            if '/' not in raw:
                raise PidError(f'{what}: expected tag/port, got {raw!r}')
            tag, port = raw.split('/', 1)
            return cls(tag=tag.strip(), port=port.strip())
        data = _mapping(raw, what)
        tag = str(data.get('tag') or '').strip()
        port = str(data.get('port') or '').strip()
        if not tag or not port:
            raise PidError(f'{what}: tag and port are required')
        return cls(tag=tag, port=port)


@dataclass
class Tag:
    tag: str
    type: str
    service: str
    size: str
    rating: str
    model: str
    status: str
    citation: str
    ports: tuple[str, ...] = ()
    description: str = ''
    sheet: str = '1'

    @property
    def live(self) -> bool:
        return self.status in LIVE_STATUSES

    @property
    def prefix(self) -> str:
        match = re.match(DEFAULT_TAG_PATTERN, self.tag)
        return match.group('prefix') if match else ''

    @property
    def number(self) -> str:
        match = re.match(DEFAULT_TAG_PATTERN, self.tag)
        return match.group('number') if match else ''

    def to_dict(self) -> dict[str, Any]:
        return {
            'tag': self.tag,
            'type': self.type,
            'service': self.service,
            'size': self.size,
            'rating': self.rating,
            'model': self.model,
            'status': self.status,
            'citation': self.citation,
            'ports': list(self.ports),
            'description': self.description,
            'sheet': self.sheet,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Tag:
        tag = str(raw.get('tag') or '').strip()
        status = str(raw.get('status') or '').strip().upper()
        if not tag:
            raise PidError('tag register entry is missing tag')
        if status not in ALL_STATUSES:
            raise PidError(
                f'{tag}: status must be PROPOSED, ADOPTED or RETIRED, got {status!r}'
            )
        ports = _as_tuple(raw.get('ports'))
        return cls(
            tag=tag,
            type=str(raw.get('type') or '').strip(),
            service=str(raw.get('service') or ''),
            size=str(raw.get('size') or ''),
            rating=str(raw.get('rating') or ''),
            model=str(raw.get('model') or ''),
            status=status,
            citation=str(raw.get('citation') or ''),
            ports=ports,
            description=str(raw.get('description') or ''),
            sheet=str(raw.get('sheet') or '1'),
        )


@dataclass
class Connection:
    from_ref: PortRef
    to_ref: PortRef
    service: str
    size: str
    rating: str
    line_number: str
    kind: str = 'process'
    off_sheet: bool = False
    citation: str = ''

    @property
    def process(self) -> bool:
        return self.kind != 'signal'

    def to_dict(self) -> dict[str, Any]:
        return {
            'from': {'tag': self.from_ref.tag, 'port': self.from_ref.port},
            'to': {'tag': self.to_ref.tag, 'port': self.to_ref.port},
            'service': self.service,
            'size': self.size,
            'rating': self.rating,
            'line_number': self.line_number,
            'kind': self.kind,
            'off_sheet': self.off_sheet,
            'citation': self.citation,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Connection:
        return cls(
            from_ref=PortRef.from_raw(raw.get('from'), 'connection.from'),
            to_ref=PortRef.from_raw(raw.get('to'), 'connection.to'),
            service=str(raw.get('service') or ''),
            size=str(raw.get('size') or ''),
            rating=str(raw.get('rating') or ''),
            line_number=str(raw.get('line_number') or ''),
            kind=str(raw.get('kind') or 'process').strip().lower(),
            off_sheet=bool(raw.get('off_sheet') or False),
            citation=str(raw.get('citation') or ''),
        )


@dataclass
class Interlock:
    id: str
    description: str
    causes: tuple[str, ...]
    effects: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'id': self.id,
            'description': self.description,
            'causes': list(self.causes),
            'effects': list(self.effects),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> Interlock:
        ident = str(raw.get('id') or '').strip()
        if not ident:
            raise PidError('interlock is missing id')
        return cls(
            id=ident,
            description=str(raw.get('description') or ''),
            causes=_as_tuple(raw.get('causes') or raw.get('inputs')),
            effects=_as_tuple(raw.get('effects') or raw.get('actions')),
        )


@dataclass
class Note:
    text: str
    tags: tuple[str, ...] = ()

    def named_tags(self) -> tuple[str, ...]:
        if self.tags:
            return self.tags
        return tuple(re.findall(r'\b[A-Z]{1,6}-\d+\b', self.text))

    def to_dict(self) -> dict[str, Any]:
        return {'text': self.text, 'tags': list(self.tags)}

    @classmethod
    def from_dict(cls, raw: Any) -> Note:
        if isinstance(raw, str):
            return cls(text=raw)
        data = _mapping(raw, 'note')
        return cls(text=str(data.get('text') or ''), tags=_as_tuple(data.get('tags')))


@dataclass
class ChangelogRow:
    id: str
    at: str
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {'id': self.id, 'at': self.at, 'text': self.text}

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> ChangelogRow:
        ident = str(raw.get('id') or '').strip()
        if not ident:
            raise PidError('changelog row is missing id')
        return cls(
            id=ident,
            at=str(raw.get('at') or ''),
            text=str(raw.get('text') or ''),
        )


@dataclass
class RetiredTag:
    tag: str
    number: str
    prefix: str
    retired_in: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'tag': self.tag,
            'number': self.number,
            'prefix': self.prefix,
            'retired_in': self.retired_in,
            'reason': self.reason,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> RetiredTag:
        tag = str(raw.get('tag') or '').strip()
        if not tag:
            raise PidError('retired tag is missing tag')
        match = re.match(DEFAULT_TAG_PATTERN, tag)
        prefix = str(raw.get('prefix') or (match.group('prefix') if match else ''))
        number = str(raw.get('number') or (match.group('number') if match else ''))
        return cls(
            tag=tag,
            number=number,
            prefix=prefix,
            retired_in=str(raw.get('retired_in') or ''),
            reason=str(raw.get('reason') or ''),
        )


@dataclass
class TagConvention:
    pattern: str = DEFAULT_TAG_PATTERN
    prefixes: dict[str, str] = field(default_factory=dict)
    loop_digits: int = 4
    description: str = (
        'Prefix by function plus a hyphen and a loop number. '
        'Retired tag numbers for that prefix are never reused.'
    )

    def compiled(self) -> re.Pattern[str]:
        return re.compile(self.pattern)

    def to_dict(self) -> dict[str, Any]:
        return {
            'pattern': self.pattern,
            'prefixes': dict(self.prefixes),
            'loop_digits': self.loop_digits,
            'description': self.description,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any] | None) -> TagConvention:
        data = dict(raw or {})
        prefixes = data.get('prefixes') or {}
        if not isinstance(prefixes, Mapping):
            raise PidError('tag convention prefixes must be a mapping')
        return cls(
            pattern=str(data.get('pattern') or DEFAULT_TAG_PATTERN),
            prefixes={str(k): str(v) for k, v in prefixes.items()},
            loop_digits=int(data.get('loop_digits') or 4),
            description=str(data.get('description') or cls.description),
        )


@dataclass
class PidProject:
    """One pass of a P&ID: live source, never generated output."""

    pass_id: str
    title: str
    tags: dict[str, Tag]
    connections: list[Connection]
    interlocks: list[Interlock]
    notes: list[Note]
    changelog: list[ChangelogRow]
    retired: list[RetiredTag]
    convention: TagConvention
    sheet: str = 'P-001'
    source_dir: Path | None = None

    def live_tags(self) -> Iterator[Tag]:
        for tag in self.tags.values():
            if tag.live:
                yield tag

    def tag(self, name: str) -> Tag | None:
        return self.tags.get(name)

    def process_connections(self) -> list[Connection]:
        return [edge for edge in self.connections if edge.process]

    def signal_connections(self) -> list[Connection]:
        return [edge for edge in self.connections if not edge.process]

    def copy(self) -> PidProject:
        return replace(
            self,
            tags={k: replace(v) for k, v in self.tags.items()},
            connections=list(self.connections),
            interlocks=list(self.interlocks),
            notes=list(self.notes),
            changelog=list(self.changelog),
            retired=list(self.retired),
            convention=replace(self.convention, prefixes=dict(self.convention.prefixes)),
        )


def _list_of(raw: Any, key: str) -> list[Any]:
    if raw is None:
        return []
    if isinstance(raw, Mapping) and not raw:
        return []  # optional file absent or empty
    if isinstance(raw, Mapping) and key in raw:
        raw = raw[key]
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise PidError(f'{key} must be a list')
    return raw


def source_dir_of(pass_dir: Path) -> Path:
    pass_dir = Path(pass_dir)
    nested = pass_dir / 'source'
    if nested.is_dir():
        return nested
    if (pass_dir / 'tags.yaml').is_file():
        return pass_dir
    raise PidError(f'no source/ (or tags.yaml) under {pass_dir}')


def generated_dir_of(pass_dir: Path) -> Path:
    return Path(pass_dir) / 'generated'


def load_project(pass_dir: Path) -> PidProject:
    """Load the source of truth for one pass folder."""
    pass_dir = Path(pass_dir)
    refuse_forbidden_dirname(pass_dir.name)
    source = source_dir_of(pass_dir)
    project_raw = load_yaml(source / 'project.yaml') if (source / 'project.yaml').is_file() else {}
    convention_raw = (
        load_yaml(source / 'convention.yaml') if (source / 'convention.yaml').is_file() else {}
    )
    tags_raw = _list_of(load_yaml(source / 'tags.yaml'), 'tags')
    conn_raw = _list_of(
        load_yaml(source / 'connections.yaml') if (source / 'connections.yaml').is_file() else {},
        'connections',
    )
    inter_raw = _list_of(
        load_yaml(source / 'interlocks.yaml') if (source / 'interlocks.yaml').is_file() else {},
        'interlocks',
    )
    notes_raw = _list_of(
        load_yaml(source / 'notes.yaml') if (source / 'notes.yaml').is_file() else {},
        'notes',
    )
    change_raw = _list_of(
        load_yaml(source / 'changelog.yaml') if (source / 'changelog.yaml').is_file() else {},
        'changelog',
    )
    retired_raw = _list_of(
        load_yaml(source / 'retired_tags.yaml') if (source / 'retired_tags.yaml').is_file() else {},
        'retired',
    )
    tags: dict[str, Tag] = {}
    for item in tags_raw:
        tag = Tag.from_dict(item)
        if tag.tag in tags:
            raise PidError(f'duplicate tag in register: {tag.tag}')
        tags[tag.tag] = tag
    pass_id = str(project_raw.get('pass_id') or pass_dir.name)
    title = str(project_raw.get('title') or pass_id)
    return PidProject(
        pass_id=pass_id,
        title=title,
        tags=tags,
        connections=[Connection.from_dict(item) for item in conn_raw],
        interlocks=[Interlock.from_dict(item) for item in inter_raw],
        notes=[Note.from_dict(item) for item in notes_raw],
        changelog=[ChangelogRow.from_dict(item) for item in change_raw],
        retired=[RetiredTag.from_dict(item) for item in retired_raw],
        convention=TagConvention.from_dict(convention_raw),
        sheet=str(project_raw.get('sheet') or 'P-001'),
        source_dir=source,
    )


def write_project(project: PidProject, source_dir: Path) -> None:
    """Write source files. Changelog writes go through changelog.write_changelog."""
    from kenforma.pid.changelog import write_changelog

    source_dir = Path(source_dir)
    source_dir.mkdir(parents=True, exist_ok=True)
    dump_yaml(source_dir / 'project.yaml', {
        'pass_id': project.pass_id,
        'title': project.title,
        'sheet': project.sheet,
    })
    dump_yaml(source_dir / 'convention.yaml', project.convention.to_dict())
    dump_yaml(source_dir / 'tags.yaml', {
        'tags': [tag.to_dict() for tag in project.tags.values()],
    })
    dump_yaml(source_dir / 'connections.yaml', {
        'connections': [edge.to_dict() for edge in project.connections],
    })
    dump_yaml(source_dir / 'interlocks.yaml', {
        'interlocks': [item.to_dict() for item in project.interlocks],
    })
    dump_yaml(source_dir / 'notes.yaml', {
        'notes': [note.to_dict() for note in project.notes],
    })
    dump_yaml(source_dir / 'retired_tags.yaml', {
        'retired': [item.to_dict() for item in project.retired],
    })
    write_changelog(source_dir / 'changelog.yaml', project.changelog)


def iter_named_note_tags(project: PidProject) -> Iterable[str]:
    for note in project.notes:
        yield from note.named_tags()
