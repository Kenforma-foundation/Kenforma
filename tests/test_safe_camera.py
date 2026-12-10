"""
tests/test_safe_camera.py
=========================
Seat 5 bet #4: safe camera pack — Home / Fit recovery.

Pins the chrome contract — Home restores a known-good framing, Fit
reframes the model (or the selection), recovery strings, and the
shortcuts — so a buried-only camera cannot land quietly.
Decision 5: only the strings that promise a behaviour.

No Qt. The window paints what ``safe_camera`` names.

What is not in this slice
-------------------------
* The ViewCube widget (``kenforma.ui.viewcube``). This file pins the
  flag and the help line; hit-testing lives in ``tests/test_viewcube.py``.
* Named-face HUD (bet 5).
* DualBrep / CADFS / chat-exec AI / a rewrite of ``ui/gl/``.
"""

from kenforma.ui.safe_camera import (
    DEFAULT_AZIMUTH_DEG,
    DEFAULT_ELEVATION_DEG,
    DISTANCE_LOST_HI_M,
    DISTANCE_LOST_LO_M,
    DISTANCE_MAX_M,
    DISTANCE_MIN_M,
    ELEVATION_LOST_DEG,
    FIT_DONE,
    FIT_EMPTY,
    FIT_HINT,
    FIT_SELECTION_DONE,
    HOME_DONE,
    HOME_EMPTY,
    HOME_HINT,
    NO_VIEWPORT,
    RECOVERED_FIT,
    RECOVERED_HOME,
    SAFE_NAV_HELP,
    SHEET_FIT,
    SHEET_FIT_ROW,
    SHEET_HOME,
    SHEET_HOME_ROW,
    SHEET_RECOVERY,
    SHEET_SCOPE,
    SHEET_VIEWCUBE,
    STANDARD_VIEWS,
    STEM_FIT,
    STEM_HOME,
    VIEWCUBE_V1,
    CameraPose,
    apply_default_orientation,
    fit_message,
    home_message,
    is_lost,
    pack_for,
    read_orientation,
    read_pose,
    restore_orientation,
    world_aabb,
    write_pose,
)


def _pose(*, az=30.0, el=25.0, dist=0.35, target=(0.0, 0.0, 0.0)):
    return CameraPose(azimuth=az, elevation=el, distance=dist, target=target)


class _Cam:
    def __init__(self, *, az=30.0, el=25.0, dist=0.35,
                 target=None):
        self.azimuth = az
        self.elevation = el
        self.distance = dist
        self.target = list(target if target is not None else (0.0, 0.0, 0.0))


class TestDecision5Strings:
    """Behaviour promises, not every caption."""

    def test_home_and_fit_name_the_recovery(self):
        assert STEM_HOME == 'Home'
        assert STEM_FIT == 'Fit'
        assert 'home view' in HOME_DONE.lower()
        assert 'fitted' in FIT_DONE.lower()
        assert 'selection' in FIT_SELECTION_DONE.lower()
        assert 'F5' in HOME_EMPTY
        assert 'F5' in FIT_EMPTY
        assert '3D viewport' in NO_VIEWPORT

    def test_lost_camera_names_recovery(self):
        assert 'recovered' in RECOVERED_HOME.lower()
        assert 'home' in RECOVERED_HOME.lower()
        assert 'recovered' in RECOVERED_FIT.lower()
        assert 'fitted' in RECOVERED_FIT.lower()

    def test_hints_promise_the_two_verbs(self):
        assert STEM_HOME in HOME_HINT
        assert 'known-good' in HOME_HINT
        assert STEM_FIT in FIT_HINT
        assert 'selection' in FIT_HINT
        assert 'Orbit' in FIT_HINT

    def test_safe_nav_names_u2_gestures_and_recovery(self):
        assert STEM_HOME in SAFE_NAV_HELP
        assert STEM_FIT in SAFE_NAV_HELP
        assert 'Middle-drag' in SAFE_NAV_HELP
        assert 'Alt+left-drag' in SAFE_NAV_HELP
        assert 'trackpad' in SAFE_NAV_HELP
        assert 'orbits' in SAFE_NAV_HELP
        assert SHEET_RECOVERY.split(' recovers')[0] in SAFE_NAV_HELP
        assert 'ViewCube' in SAFE_NAV_HELP
        assert 'Front' in SAFE_NAV_HELP
        assert 'faces' in SAFE_NAV_HELP
        assert 'edges' in SAFE_NAV_HELP
        assert 'corners' in SAFE_NAV_HELP

    def test_the_shortcuts_are_viewport_scoped(self):
        assert SHEET_HOME == 'Home'
        assert SHEET_FIT == 'F'
        assert SHEET_SCOPE == '3D view'
        assert STEM_HOME in SHEET_HOME_ROW
        assert 'known-good' in SHEET_HOME_ROW
        assert STEM_FIT in SHEET_FIT_ROW
        assert 'selection' in SHEET_FIT_ROW
        assert STEM_HOME in SHEET_RECOVERY
        assert STEM_FIT in SHEET_RECOVERY

    def test_viewcube_is_on_by_default(self):
        assert VIEWCUBE_V1 is True
        assert STANDARD_VIEWS == ('Front', 'Top', 'Right')
        assert 'ViewCube' in SHEET_VIEWCUBE
        assert 'face' in SHEET_VIEWCUBE
        assert 'edge' in SHEET_VIEWCUBE
        assert 'corner' in SHEET_VIEWCUBE
        assert 'Front' in SHEET_VIEWCUBE

    def test_viewcube_sheet_action_is_the_click_half(self):
        """The sheet action is a literal. Import must not split this phrase."""
        from pathlib import Path

        from kenforma.ui.primary_chrome import VIEWCUBE_SHEET_ACTION

        assert VIEWCUBE_SHEET_ACTION == (
            'Click Front, Top, Right, or any face, edge, or corner'
        )
        assert SHEET_VIEWCUBE == (
            'ViewCube — ' + VIEWCUBE_SHEET_ACTION[:1].lower()
            + VIEWCUBE_SHEET_ACTION[1:]
        )
        source = Path(__file__).resolve().parents[1].joinpath(
            'kenforma', 'ui', 'primary_chrome.py').read_text(encoding='utf-8')
        assert 'SHEET_VIEWCUBE.split' not in source


class TestTheSheetSourceAgrees:
    """Ctrl+? HTML lives in mainwindow; pin it without importing Qt."""

    def test_the_sheet_names_home_fit_and_recovery(self):
        from kenforma.ui.primary_chrome import always_tier_sheet_html
        from kenforma.ui.shortcut_sheet import shortcut_sheet_rows

        always = always_tier_sheet_html()
        assert SHEET_HOME_ROW in always
        assert SHEET_FIT_ROW in always
        assert SHEET_SCOPE in always
        rows = dict(shortcut_sheet_rows())
        assert SHEET_HOME in rows
        assert SHEET_FIT in rows
        assert 'camera' in rows[SHEET_HOME].lower()
        assert 'fit' in rows[SHEET_FIT].lower()


class TestPoseRoundTrip:
    def test_read_write_preserves_the_vector(self):
        cam = _Cam(az=12.0, el=-8.0, dist=1.5, target=(0.1, 0.2, 0.3))
        pose = read_pose(cam)
        assert pose == _pose(az=12.0, el=-8.0, dist=1.5,
                             target=(0.1, 0.2, 0.3))
        other = _Cam()
        assert write_pose(other, pose) is True
        assert read_pose(other) == pose

    def test_missing_camera_is_none(self):
        assert read_pose(None) is None
        assert write_pose(None, _pose()) is False
        assert apply_default_orientation(None) is False

    def test_default_orientation_leaves_distance(self):
        cam = _Cam(az=270.0, el=-40.0, dist=2.0, target=(1.0, 2.0, 3.0))
        assert apply_default_orientation(cam) is True
        assert cam.azimuth == DEFAULT_AZIMUTH_DEG
        assert cam.elevation == DEFAULT_ELEVATION_DEG
        assert cam.distance == 2.0
        assert cam.target == [1.0, 2.0, 3.0]

    def test_fit_restores_azimuth_and_elevation_only(self):
        cam = _Cam(az=12.0, el=-8.0, dist=1.5, target=(0.1, 0.2, 0.3))
        saved = read_orientation(cam)
        assert saved == (12.0, -8.0)
        cam.azimuth = 5.0
        cam.elevation = -40.0
        cam.distance = 9.0
        cam.target = [4.0, 5.0, 6.0]
        assert restore_orientation(cam, saved) is True
        assert (cam.azimuth, cam.elevation) == (12.0, -8.0)
        assert cam.distance == 9.0
        assert cam.target == [4.0, 5.0, 6.0]
        assert read_orientation(None) is None
        assert restore_orientation(None, saved) is False
        assert restore_orientation(cam, None) is False


class TestLostCamera:
    def test_a_normal_pose_is_not_lost(self):
        assert is_lost(_pose()) is False
        assert is_lost(None) is False

    def test_near_the_pole_is_lost(self):
        assert is_lost(_pose(el=ELEVATION_LOST_DEG)) is True
        assert is_lost(_pose(el=-ELEVATION_LOST_DEG)) is True
        assert is_lost(_pose(el=25.0)) is False

    def test_a_snapped_top_or_bottom_is_not_lost(self):
        """Top / Bottom are a chosen view. Exact ±90° still is lost."""
        from kenforma.ui.viewcube import NAMED_POLE_ELEVATION_DEG

        assert is_lost(_pose(el=NAMED_POLE_ELEVATION_DEG)) is False
        assert is_lost(_pose(el=-NAMED_POLE_ELEVATION_DEG)) is False
        assert is_lost(_pose(el=90.0)) is True
        assert is_lost(_pose(el=-90.0)) is True
        assert is_lost(_pose(el=85.0)) is True
        # The exemption is the elevation only. A zoom clip still recovers.
        assert is_lost(_pose(
            el=NAMED_POLE_ELEVATION_DEG, dist=DISTANCE_LOST_HI_M)) is True

    def test_zoom_clips_are_lost(self):
        assert is_lost(_pose(dist=DISTANCE_LOST_LO_M)) is True
        assert is_lost(_pose(dist=DISTANCE_LOST_HI_M)) is True
        assert is_lost(_pose(dist=0.35)) is False
        assert DISTANCE_LOST_LO_M > DISTANCE_MIN_M
        assert DISTANCE_LOST_HI_M < DISTANCE_MAX_M

    def test_a_target_far_from_home_is_lost(self):
        home = _pose(dist=0.2, target=(0.0, 0.0, 0.0))
        assert is_lost(_pose(target=(1.0, 0.0, 0.0)), home) is True
        assert is_lost(_pose(target=(0.01, 0.0, 0.0)), home) is False


class TestPackAndMessages:
    def test_home_is_offered_when_fit_is(self):
        quiet = pack_for()
        assert not quiet.home_enabled
        assert not quiet.fit_enabled
        live = pack_for(can_fit=True)
        assert live.fit_enabled
        assert live.home_enabled
        snap = pack_for(has_home=True)
        assert snap.home_enabled
        assert not snap.fit_enabled

    def test_messages_name_recovery_only_when_lost(self):
        assert home_message(restored=True, was_lost=False) == HOME_DONE
        assert home_message(restored=True, was_lost=True) == RECOVERED_HOME
        assert home_message(restored=False, was_lost=True) == HOME_EMPTY
        assert fit_message(framed=True, was_lost=False) == FIT_DONE
        assert fit_message(framed=True, was_lost=False,
                           selection=True) == FIT_SELECTION_DONE
        assert fit_message(framed=True, was_lost=True) == RECOVERED_FIT
        assert fit_message(framed=False, was_lost=True) == FIT_EMPTY


class TestWorldAabb:
    def test_identity_is_the_input_box(self):
        assert world_aabb((0, 0, 0), (1, 2, 3)) == ((0.0, 0.0, 0.0),
                                                    (1.0, 2.0, 3.0))

    def test_a_translation_moves_the_box(self):
        t = (
            (1, 0, 0, 4),
            (0, 1, 0, 5),
            (0, 0, 1, 6),
            (0, 0, 0, 1),
        )
        lo, hi = world_aabb((0, 0, 0), (1, 1, 1), t)
        assert lo == (4.0, 5.0, 6.0)
        assert hi == (5.0, 6.0, 7.0)

    def test_a_bad_box_is_none(self):
        assert world_aabb((0, 0), (1, 1, 1)) is None
        assert world_aabb(None, (1, 1, 1)) is None
