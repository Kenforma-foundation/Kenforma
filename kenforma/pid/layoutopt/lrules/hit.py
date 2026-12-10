# SPDX-License-Identifier: AGPL-3.0-only
"""One layout-rule finding. Frozen."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Hit:
    rule: str  # 'L1'..'L9'
    sheet: str
    kind: str  # rule-specific sub-kind, e.g. 'text-stroke'
    bbox: tuple[float, float, float, float]  # page pt, rounded to 0.1
    label: str  # text or element the hit is about (<= 80 chars)
    dist: float | None = None
    why: str = ''
    other: str = ''

    @property
    def key(self) -> str:
        """Stable identity across runs: sheet|label|rule|kind|other|x,y."""
        x, y = self.bbox[0], self.bbox[1]
        return f'{self.sheet}|{self.label[:60]}|{self.rule}|{self.kind}|{self.other[:40]}|{x:.0f},{y:.0f}'
