"""Parallel Per-Solid ISO 10303-21 STEP Writer with Deterministic ID-Offset Stitching.

Pure-Python + ThreadPoolExecutor STEP exporter that serializes independent
solids concurrently into local 1-based entity blocks, computes deterministic
prefix-sum ID offsets, renumbers all ``#id`` definitions and ``#ref`` pointers
without collisions, and stitches a valid ISO 10303-21 STEP file. Includes
lazy-imported OCC helper ``export_occ_solids_parallel_step``.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import re
import tempfile
from typing import Any, Callable, List, Sequence, Tuple


_HASH_ID_RE = re.compile(r"#(\d+)")
_DEF_ID_RE = re.compile(r"^\s*#(\d+)\s*=")


@dataclass(frozen=True)
class StepSolidBlock:
    solid_name: str
    entity_lines: Tuple[str, ...]
    max_local_id: int


@dataclass(frozen=True)
class ParallelStepWriteResult:
    step_text: str
    solid_count: int
    total_entities: int
    id_offsets: Tuple[int, ...]
    worker_count: int


def renumber_step_block(lines: Sequence[str], id_offset: int) -> Tuple[str, ...]:
    """Shift every ``#k`` entity ID and reference in ``lines`` by ``id_offset``."""
    if id_offset < 0:
        raise ValueError("id_offset must be non-negative")
    if id_offset == 0:
        return tuple(lines)

    def _shift(match: re.Match[str]) -> str:
        return f"#{int(match.group(1)) + id_offset}"

    return tuple(_HASH_ID_RE.sub(_shift, ln) for ln in lines)


def extract_data_entity_lines(step_text: str) -> Tuple[Tuple[str, ...], int]:
    """Extract normalized ``#id = ...;`` lines and max local ID from STEP text."""
    data_idx = step_text.find("DATA;")
    if data_idx < 0:
        raise ValueError("STEP text missing DATA; section")
    end_idx = step_text.find("ENDSEC;", data_idx)
    body = step_text[data_idx + 5 : end_idx if end_idx >= 0 else len(step_text)]

    lines: List[str] = []
    max_id = 0
    buf: List[str] = []
    for raw in body.splitlines():
        s = raw.strip()
        if not s:
            continue
        buf.append(s)
        if ";" in s:
            stmt = " ".join(buf)
            buf.clear()
            m = _DEF_ID_RE.match(stmt)
            if m:
                eid = int(m.group(1))
                if eid > max_id:
                    max_id = eid
                lines.append(stmt)
    return tuple(lines), max_id


def stitch_parallel_step_blocks(
    items: Sequence[Any],
    serializer: Callable[[Any], StepSolidBlock],
    *,
    assembly_name: str = "KenformaAssembly",
    schema: str = "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF",
    max_workers: int = 4,
) -> ParallelStepWriteResult:
    """Serialize solids in parallel and stitch deterministically with shifted IDs."""
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1")
    if not items:
        header = (
            "ISO-10303-21;\nHEADER;\n"
            f"FILE_DESCRIPTION(('{assembly_name}'),'2;1');\n"
            f"FILE_NAME('{assembly_name}.step','2026-12-09',('Kenforma'),('Kenforma'),'','','');\n"
            f"FILE_SCHEMA(('{schema}'));\n"
            "ENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
        )
        return ParallelStepWriteResult(header, 0, 0, (), 1)

    workers = min(int(max_workers), len(items))
    if workers == 1:
        blocks = [serializer(it) for it in items]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            blocks = list(pool.map(serializer, items))

    # Deterministic prefix-sum ID offsets in input order
    offsets: List[int] = []
    cursor = 0
    for blk in blocks:
        offsets.append(cursor)
        cursor += max(blk.max_local_id, len(blk.entity_lines))

    # Parallel renumbering pass
    def _shift_pair(pair: Tuple[StepSolidBlock, int]) -> Tuple[str, ...]:
        return renumber_step_block(pair[0].entity_lines, pair[1])

    if workers == 1:
        shifted_groups = [_shift_pair((b, off)) for b, off in zip(blocks, offsets)]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            shifted_groups = list(pool.map(_shift_pair, zip(blocks, offsets)))

    out_lines: List[str] = [
        "ISO-10303-21;",
        "HEADER;",
        f"FILE_DESCRIPTION(('{assembly_name}'),'2;1');",
        f"FILE_NAME('{assembly_name}.step','2026-12-09',('Kenforma'),('Kenforma'),'','','');",
        f"FILE_SCHEMA(('{schema}'));",
        "ENDSEC;",
        "DATA;",
    ]
    total_ents = 0
    for grp in shifted_groups:
        out_lines.extend(grp)
        total_ents += len(grp)
    out_lines.extend(["ENDSEC;", "END-ISO-10303-21;"])

    return ParallelStepWriteResult(
        step_text="\n".join(out_lines) + "\n",
        solid_count=len(blocks),
        total_entities=total_ents,
        id_offsets=tuple(offsets),
        worker_count=workers,
    )


def export_occ_solids_parallel_step(
    solids: Sequence[Any],
    out_path: str | Path,
    *,
    assembly_name: str = "KenformaAssembly",
    max_workers: int = 4,
) -> ParallelStepWriteResult:
    """Serialize multiple OCC solids in parallel into a stitched STEP file."""
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    def _ser_occ(idx_shape: Tuple[int, Any]) -> StepSolidBlock:
        idx, shape = idx_shape
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / f"solid_{idx}.step"
            writer = STEPControl_Writer()
            writer.Transfer(shape, STEPControl_AsIs)
            writer.Write(str(p))
            lines, max_id = extract_data_entity_lines(p.read_text(encoding="utf-8", errors="replace"))
        return StepSolidBlock(f"Solid_{idx}", lines, max_id)

    indexed = list(enumerate(solids))
    res = stitch_parallel_step_blocks(indexed, _ser_occ, assembly_name=assembly_name, max_workers=max_workers)
    Path(out_path).write_text(res.step_text, encoding="utf-8")
    return res
