"""3-station rail-gap fallback for two-guide lofts.

``FeatureEvaluator`` mixes this in. The product path uses 3
stations; when that skin sits off a rail, rebuild at 9 (the
pre-speed-round count) instead of refusing (Lead 2 A1 / Kernel B1).
"""

from __future__ import annotations


class LoftRailGap:
    """Rebuild a two-guide loft at 9 stations when 3 miss the rail."""

    _LOFT_MULTI_GUIDE_LIMIT_MM = 1e-3
    _LOFT_MULTI_GUIDE_STATIONS = 3
    # When the 3-station skin sits off a rail, rebuild at the
    # pre-speed-round count instead of refusing (Lead 2 A1 / Kernel B1).
    _LOFT_MULTI_GUIDE_STATIONS_FALLBACK = 9

    def _multi_guide_station_count(self) -> int:
        """Stations the current loft / postcheck actually use."""
        override = getattr(self, '_loft_n_int', None)
        if override is not None:
            return int(override)
        return int(self._LOFT_MULTI_GUIDE_STATIONS)

    def _knee_station_count(self):
        """Station set the loft actually used, else the authoring k/10 grid.

        A 3-station attempt keeps k/10 so on-station knees (9/21, S-bend)
        are not a new refuse. After fallback the solid is 9-station and
        knee/postcheck share that set (Kernel B1).
        """
        override = getattr(self, '_loft_n_int', None)
        if override is not None:
            return int(override)
        return None

    def _is_rail_station_mismatch(self, exc) -> bool:
        text = str(exc)
        if "is off the solid" in text and "guide '" in text:
            return True
        return "knee off an arc-length station" in text

    def _retry_multi_guide_on_rail_gap(self, build):
        """Rebuild at 9 stations when the 3-station rail set refuses.

        The 3-station 'guide off the solid' sentence is a missing-station
        gap, not a real miss. Fallback swallows it; knee and postcheck
        then use the 9-station set the solid actually used (Kernel B1).
        """
        from kenforma.export.step import FeatureBuildError

        try:
            return build()
        except FeatureBuildError as exc:
            if not self._is_rail_station_mismatch(exc):
                raise
            if getattr(self, '_loft_n_int', None) is not None:
                raise
            current = self._multi_guide_station_count()
            fallback = int(self._LOFT_MULTI_GUIDE_STATIONS_FALLBACK)
            # Only the product 3-station path retries. A test that
            # monkeypatches `_LOFT_MULTI_GUIDE_STATIONS` keeps that count.
            if current != 3 or fallback <= current:
                raise
            self._loft_n_int = fallback
            try:
                return build()
            finally:
                self._loft_n_int = None
