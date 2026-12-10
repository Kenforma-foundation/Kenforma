"""Streaming STEP AP214/AP242 Entity Indexer for Selective Product-Tree Browsing.

Pure-Python streaming ISO-10303-21 (STEP) parser & byte-offset entity indexer
designed for 500 MB+ assemblies without loading the entire file into memory:
- Single-pass streaming scan building an ``entity_id -> (byte_offset, byte_len)``
  random-access index plus entity-type histogram.
- Selective extraction of ``PRODUCT`` definitions and
  ``NEXT_ASSEMBLY_USAGE_OCCURRENCE`` (NAUO) assembly hierarchy links.
- O(1) seek-based ``read_entity_raw(entity_id)`` for on-demand inspection.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple


_ENTITY_RE = re.compile(rb"^\s*#(\d+)\s*=\s*([A-Z0-9_]+)\s*\(")
_PRODUCT_ARGS_RE = re.compile(r"PRODUCT\s*\(\s*'([^']*)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'")
_NAUO_ARGS_RE = re.compile(r"NEXT_ASSEMBLY_USAGE_OCCURRENCE\s*\(\s*'([^']*)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'\s*,\s*#(\d+)\s*,\s*#(\d+)")


@dataclass(frozen=True)
class StepProductNode:
    entity_id: int
    product_id: str
    name: str
    description: str


@dataclass(frozen=True)
class StepAssemblyLink:
    entity_id: int
    link_id: str
    name: str
    relating_id: int
    related_id: int


@dataclass(frozen=True)
class StepStreamIndex:
    file_path: Path
    file_size_bytes: int
    schema_name: str
    total_entities: int
    entity_offsets: Dict[int, Tuple[int, int]]  # id -> (offset, length)
    entity_types: Dict[int, str]
    type_counts: Dict[str, int]
    products: Tuple[StepProductNode, ...]
    assembly_links: Tuple[StepAssemblyLink, ...]

    def read_entity_raw(self, entity_id: int) -> str:
        """O(1) seek-read of a single STEP entity record from disk."""
        if entity_id not in self.entity_offsets:
            raise KeyError(f"STEP entity #{entity_id} not found in index")
        offset, length = self.entity_offsets[entity_id]
        with self.file_path.open("rb") as f:
            f.seek(offset)
            return f.read(length).decode("utf-8", errors="replace").strip()

    def entities_of_type(self, entity_type: str) -> Tuple[int, ...]:
        target = entity_type.strip().upper()
        return tuple(eid for eid, etype in self.entity_types.items() if etype == target)

    def summary_dict(self) -> Dict[str, object]:
        return {
            "file_size_bytes": self.file_size_bytes,
            "schema_name": self.schema_name,
            "total_entities": self.total_entities,
            "product_count": len(self.products),
            "assembly_link_count": len(self.assembly_links),
            "solid_count": self.type_counts.get("MANIFOLD_SOLID_BREP", 0),
            "face_count": self.type_counts.get("ADVANCED_FACE", 0),
        }


def _extract_schema(header_lines: List[bytes]) -> str:
    joined = b" ".join(header_lines).decode("utf-8", errors="replace")
    m = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']+)'", joined)
    return m.group(1) if m else "UNKNOWN"


def index_step_stream(step_path: str | Path) -> StepStreamIndex:
    """Stream-index an ISO-10303-21 STEP file without loading it fully into RAM."""
    path = Path(step_path)
    if not path.exists():
        raise FileNotFoundError(f"STEP file not found: {path}")

    file_size = path.stat().st_size
    offsets: Dict[int, Tuple[int, int]] = {}
    types: Dict[int, str] = {}
    counts: Dict[str, int] = {}
    products: List[StepProductNode] = []
    links: List[StepAssemblyLink] = []
    header_lines: List[bytes] = []
    in_header = False
    in_data = False

    with path.open("rb") as f:
        cur_id: Optional[int] = None
        cur_type: str = ""
        cur_start: int = 0
        cur_chunks: List[bytes] = []

        while True:
            pos = f.tell()
            line = f.readline()
            if not line:
                break

            stripped = line.strip()
            if stripped == b"HEADER;":
                in_header = True
                continue
            if stripped == b"DATA;":
                in_header = False
                in_data = True
                continue
            if stripped == b"ENDSEC;":
                in_header = False
                in_data = False
                continue

            if in_header:
                header_lines.append(stripped)
                continue
            if not in_data:
                continue

            if cur_id is None:
                m = _ENTITY_RE.match(line)
                if not m:
                    continue
                cur_id = int(m.group(1))
                cur_type = m.group(2).decode("ascii", errors="replace")
                cur_start = pos
                cur_chunks = [line]
            else:
                cur_chunks.append(line)

            if b";" in line:
                end_pos = f.tell()
                offsets[cur_id] = (cur_start, end_pos - cur_start)
                types[cur_id] = cur_type
                counts[cur_type] = counts.get(cur_type, 0) + 1

                if cur_type == "PRODUCT":
                    text = b"".join(cur_chunks).decode("utf-8", errors="replace")
                    pm = _PRODUCT_ARGS_RE.search(text)
                    if pm:
                        products.append(StepProductNode(cur_id, pm.group(1), pm.group(2), pm.group(3)))
                elif cur_type == "NEXT_ASSEMBLY_USAGE_OCCURRENCE":
                    text = b"".join(cur_chunks).decode("utf-8", errors="replace")
                    nm = _NAUO_ARGS_RE.search(text)
                    if nm:
                        links.append(StepAssemblyLink(cur_id, nm.group(1), nm.group(2), int(nm.group(4)), int(nm.group(5))))

                cur_id = None
                cur_type = ""
                cur_chunks = []

    return StepStreamIndex(
        file_path=path,
        file_size_bytes=file_size,
        schema_name=_extract_schema(header_lines),
        total_entities=len(offsets),
        entity_offsets=offsets,
        entity_types=types,
        type_counts=counts,
        products=tuple(products),
        assembly_links=tuple(links),
    )
