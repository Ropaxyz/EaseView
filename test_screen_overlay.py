"""Tests for EaseView. Run with: python -m unittest test_screen_overlay -v"""

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import screen_overlay as so


class TestUpdateChecker(unittest.TestCase):

    def test_parse_version(self):
        self.assertEqual(so.UpdateChecker.parse_version("3.0"),    ((3, 0, 0), ""))
        self.assertEqual(so.UpdateChecker.parse_version("v3.1.0"), ((3, 1, 0), ""))
        self.assertEqual(so.UpdateChecker.parse_version("V3.1"),   ((3, 1, 0), ""))
        self.assertEqual(so.UpdateChecker.parse_version("3.2.0-rc1"),
                         ((3, 2, 0), "rc1"))
        self.assertIsNone(so.UpdateChecker.parse_version("notaversion"))
        self.assertIsNone(so.UpdateChecker.parse_version(""))

    def test_is_newer(self):
        self.assertTrue(so.UpdateChecker.is_newer("V3.1",   "3.0"))
        self.assertTrue(so.UpdateChecker.is_newer("v3.1.0", "3.0.9"))
        self.assertTrue(so.UpdateChecker.is_newer("4.0.0",  "3.99.99"))
        self.assertFalse(so.UpdateChecker.is_newer("3.0",    "3.0"))
        self.assertFalse(so.UpdateChecker.is_newer("2.9",    "3.0"))
        self.assertFalse(so.UpdateChecker.is_newer("bogus",  "3.0"))
        # pre-release sorts older than release at the same numeric version
        self.assertTrue(so.UpdateChecker.is_newer("3.0.0",  "3.0.0-rc1"))
        self.assertFalse(so.UpdateChecker.is_newer("3.0.0-rc1", "3.0.0"))

    def test_check_no_network(self):
        with mock.patch.object(so.UpdateChecker, "fetch_latest", return_value=None):
            self.assertIsNone(so.UpdateChecker.check("3.0"))

    def test_check_returns_available(self):
        with mock.patch.object(
                so.UpdateChecker, "fetch_latest",
                return_value={"tag_name": "V9.9", "html_url": "http://example",
                              "body": "notes", "prerelease": False, "assets": []}):
            result = so.UpdateChecker.check("3.0")
            self.assertTrue(result["available"])
            self.assertEqual(result["latest_version"], "9.9")
            self.assertEqual(result["current_version"], "3.0")


class TestHotkeyManager(unittest.TestCase):

    def test_tk_to_keyboard(self):
        self.assertEqual(so.HotkeyManager.tk_to_keyboard("Control+Shift+O"),
                         "ctrl+shift+o")
        self.assertEqual(so.HotkeyManager.tk_to_keyboard("ctrl+alt+up"),
                         "ctrl+alt+up")
        self.assertEqual(so.HotkeyManager.tk_to_keyboard("Super+Space"),
                         "windows+space")
        self.assertEqual(so.HotkeyManager.tk_to_keyboard("ESC"), "esc")
        self.assertEqual(so.HotkeyManager.tk_to_keyboard(""), "")

    def test_dispatcher_runs_callback(self):
        # The wrapped callback must always go through the dispatcher,
        # otherwise the keyboard library would call Tk from its own thread.
        dispatched = []
        ran = []
        hm = so.HotkeyManager(
            callbacks={"toggle": lambda: ran.append("ran")},
            dispatch=lambda fn: (dispatched.append("d"), fn()))
        hm._wrap_for_main_thread("toggle", lambda: ran.append("ran"))()
        self.assertEqual(dispatched, ["d"])
        self.assertEqual(ran, ["ran"])

    def test_dispatcher_swallows_exceptions(self):
        def boom():
            raise RuntimeError("kaboom")
        hm = so.HotkeyManager(callbacks={"x": boom}, dispatch=lambda fn: fn())
        hm._wrap_for_main_thread("x", boom)()  # must not raise


class TestScheduleRange(unittest.TestCase):

    def test_normal_range(self):
        from datetime import time as t
        self.assertTrue (so.ScheduleManager._in_range(t(10, 0), t(9, 0),  t(17, 0)))
        self.assertFalse(so.ScheduleManager._in_range(t(8, 0),  t(9, 0),  t(17, 0)))
        self.assertFalse(so.ScheduleManager._in_range(t(18, 0), t(9, 0),  t(17, 0)))

    def test_overnight_range(self):
        from datetime import time as t
        self.assertTrue (so.ScheduleManager._in_range(t(23, 0), t(22, 0), t(6, 0)))
        self.assertTrue (so.ScheduleManager._in_range(t(2, 0),  t(22, 0), t(6, 0)))
        self.assertFalse(so.ScheduleManager._in_range(t(12, 0), t(22, 0), t(6, 0)))

    def test_zero_range(self):
        from datetime import time as t
        self.assertFalse(so.ScheduleManager._in_range(t(12, 0), t(12, 0), t(12, 0)))


class TestSettingsManager(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="easeview_test_")
        self.path = os.path.join(self.tmp, "settings.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_defaults(self):
        m = so.SettingsManager(settings_file=self.path)
        self.assertGreaterEqual(m.get("opacity"), 0.1)
        self.assertLessEqual(m.get("opacity"), 0.6)
        self.assertGreaterEqual(m.get("density"), 0.5)
        self.assertLessEqual(m.get("density"), 1.5)

    def test_validation_clamps(self):
        with open(self.path, "w") as fh:
            json.dump({"opacity": 99.0, "density": -5.0,
                       "custom_color": "not_a_hex"}, fh)
        m = so.SettingsManager(settings_file=self.path)
        self.assertLessEqual(m.get("opacity"), 0.6)
        self.assertGreaterEqual(m.get("density"), 0.5)
        self.assertIsNone(m.get("custom_color"))

    def test_save_and_reload(self):
        m = so.SettingsManager(settings_file=self.path)
        m.set("opacity", 0.42)
        m.set("custom_color", "#abcdef")
        m2 = so.SettingsManager(settings_file=self.path)
        self.assertAlmostEqual(m2.get("opacity"), 0.42, places=3)
        self.assertEqual(m2.get("custom_color"), "#abcdef")

    def test_corrupt_file_is_recovered(self):
        with open(self.path, "w") as fh:
            fh.write("this is not json {{{")
        m = so.SettingsManager(settings_file=self.path)
        self.assertIsNotNone(m.get("opacity"))
        backups = [f for f in os.listdir(self.tmp)
                   if f.startswith("settings.json.corrupt")]
        self.assertTrue(backups)

    def test_save_writes_valid_json(self):
        m = so.SettingsManager(settings_file=self.path)
        m.set("opacity", 0.5)
        with open(self.path, "rb") as fh:
            data = fh.read()
        self.assertGreater(len(data), 10)
        json.loads(data.decode("utf-8"))

    def test_hotkey_migration_normalises_format(self):
        with open(self.path, "w") as fh:
            json.dump({"version": 4,
                       "hotkeys": {"toggle": "Control+Shift+O"}}, fh)
        m = so.SettingsManager(settings_file=self.path)
        self.assertEqual(m.get("hotkeys")["toggle"], "ctrl+shift+o")

    def test_profile_save_and_list(self):
        m = so.SettingsManager(settings_file=self.path)
        original = so.PROFILES_DIR
        so.PROFILES_DIR = os.path.join(self.tmp, "profiles")
        os.makedirs(so.PROFILES_DIR, exist_ok=True)
        try:
            self.assertTrue(m.save_profile("test profile"))
            self.assertIn("test profile", m.list_profiles())
            self.assertTrue(m.delete_profile("test profile"))
            self.assertNotIn("test profile", m.list_profiles())
        finally:
            so.PROFILES_DIR = original

    def test_invalid_profile_name_rejected(self):
        m = so.SettingsManager(settings_file=self.path)
        self.assertFalse(m.save_profile(""))
        self.assertFalse(m.save_profile("../escape"))

    def test_bad_nested_values_do_not_abort_load(self):
        with open(self.path, "w") as fh:
            json.dump({"opacity": 0.5,
                       "schedule": {"location": {"latitude": "abc"}},
                       "accessibility": {"font_scale": "big"}}, fh)
        m = so.SettingsManager(settings_file=self.path)
        self.assertAlmostEqual(m.get("opacity"), 0.5)
        self.assertEqual(m.get("accessibility")["font_scale"], 1.0)
        self.assertEqual(m.get("schedule")["location"]["latitude"], 55.9533)

    def test_non_object_file_is_recovered(self):
        with open(self.path, "w") as fh:
            json.dump([1, 2, 3], fh)
        m = so.SettingsManager(settings_file=self.path)
        self.assertEqual(m.get("opacity"), 0.3)

    def test_profile_stores_only_appearance(self):
        m = so.SettingsManager(settings_file=self.path)
        original = so.PROFILES_DIR
        so.PROFILES_DIR = os.path.join(self.tmp, "profiles")
        os.makedirs(so.PROFILES_DIR, exist_ok=True)
        try:
            m.set("opacity", 0.45)
            m.set("custom_color", "#123456")
            self.assertTrue(m.save_profile("Evening"))
            m.set("opacity", 0.2)
            m.set("auto_startup", True)
            self.assertTrue(m.load_profile("Evening"))
            self.assertAlmostEqual(m.get("opacity"), 0.45)
            self.assertEqual(m.get("custom_color"), "#123456")
            self.assertTrue(m.get("auto_startup"))  # machine setting untouched
            self.assertEqual(m.get("current_profile"), "Evening")
        finally:
            so.PROFILES_DIR = original

    def test_profile_names_cannot_escape_folder(self):
        m = so.SettingsManager(settings_file=self.path)
        self.assertFalse(m.load_profile("../settings"))
        self.assertFalse(m.delete_profile("..\\settings"))

    def test_global_hotkeys_default_off(self):
        self.assertFalse(
            so.SettingsManager.DEFAULT_SETTINGS["enable_global_hotkeys"])


class TestHotkeyRegistration(unittest.TestCase):

    def test_register_all_reports_failures(self):
        hm = so.HotkeyManager(callbacks={"a": lambda: None, "b": lambda: None})
        with mock.patch.object(hm, "register", side_effect=[True, False]):
            self.assertEqual(hm.register_all({"a": "ctrl+a", "b": "bad"}), ["b"])


class TestSunsetSchedule(unittest.TestCase):

    @unittest.skipUnless(so.ASTRAL_AVAILABLE, "astral not installed")
    def test_sunset_times_are_local_not_utc(self):
        from datetime import datetime, timezone
        app = mock.Mock()
        app.settings.get.return_value = {
            "mode": "sunset",
            "location": {"latitude": 55.46, "longitude": -4.63}}
        sunset = datetime(2026, 6, 21, 21, 4, tzinfo=timezone.utc)
        sunrise = datetime(2026, 6, 21, 3, 30, tzinfo=timezone.utc)
        with mock.patch.object(so, "sun", return_value={"sunset": sunset,
                                                        "sunrise": sunrise}):
            start, end = so.ScheduleManager(app)._resolve_range()
        self.assertEqual(start, sunset.astimezone().time())
        self.assertEqual(end, sunrise.astimezone().time())


class TestAsyncLogger(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="easeview_log_")
        self.log = os.path.join(self.tmp, "log.txt")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_logs_and_stops_cleanly(self):
        lg = so.AsyncLogger(log_file=self.log)
        lg.info("hello")
        lg.warning("warn")
        lg.error("err")
        lg.stop()
        self.assertTrue(os.path.exists(self.log))
        with open(self.log, "r", encoding="utf-8") as fh:
            content = fh.read()
        self.assertIn("hello", content)
        self.assertIn("warn",  content)
        self.assertIn("err",   content)


class TestMonitorDetector(unittest.TestCase):

    def test_returns_at_least_one(self):
        ms = so.MonitorDetector.get_monitors()
        self.assertGreaterEqual(len(ms), 1)
        for k in ("x", "y", "width", "height", "work_x", "work_y",
                  "work_width", "work_height"):
            self.assertIn(k, ms[0])

    def test_primary_returns_a_monitor(self):
        self.assertIn("width", so.MonitorDetector.primary())


class TestOverlayDensity(unittest.TestCase):

    def test_unchanged_at_1(self):
        self.assertEqual(
            so.OverlayManager._apply_density("#FFD54F", 1.0).lower(),
            "#ffd54f")

    def test_lightens_below_1(self):
        out = so.OverlayManager._apply_density("#000000", 0.5)
        self.assertGreater(int(out[1:3], 16), 100)

    def test_invalid_hex_returns_original(self):
        self.assertEqual(so.OverlayManager._apply_density("garbage", 1.2),
                         "garbage")


class TestOverlayTiming(unittest.TestCase):
    def setUp(self):
        self.root = mock.Mock()
        self.root.after.return_value = "fade"
        self.overlay = so.OverlayManager(self.root)
        window = mock.Mock()
        window.attributes.return_value = 0.3
        self.overlay.overlay_windows = [window]

    def test_toggle_reverses_pending_fade(self):
        self.assertTrue(self.overlay.toggle())
        self.assertFalse(self.overlay.toggle())
        self.root.after_cancel.assert_called_once_with("fade")

    def test_pause_stops_fade(self):
        self.overlay.show()
        self.overlay.hide(use_fade=False)
        self.root.after_cancel.assert_called_once_with("fade")
        self.assertFalse(self.overlay.is_active)

    def test_destroy_stops_fade(self):
        self.overlay.show()
        self.overlay.destroy()
        self.root.after_cancel.assert_called_once_with("fade")

    def test_schedule_respects_pause_until_end(self):
        app = so.EaseViewApp.__new__(so.EaseViewApp)
        app.overlay = self.overlay
        app.root = self.root
        app.settings = mock.Mock()
        app.tray = mock.Mock()
        app.toggle_button = None
        app._current_color_hex = mock.Mock()
        app.toggle_overlay = mock.Mock()
        app._pause_after_id = "resume"
        app.apply_schedule_state(True)
        app.toggle_overlay.assert_not_called()
        app.apply_schedule_state(False)
        self.root.after_cancel.assert_called_once_with("resume")
        self.assertIsNone(app._pause_after_id)
        app.settings.set.assert_called_once_with("overlay_enabled", False, save_immediately=False)


class TestSchoolDeployment(unittest.TestCase):
    def test_defaults_and_saved_choices(self):
        policy = dict(DefaultColour="#123abc", DefaultOpacity=42, DefaultEnabled=1, DefaultDensity=120)
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(so, "school_policy", return_value=policy):
            path = os.path.join(folder, "settings.json")
            manager = so.SettingsManager(path)
            self.assertEqual(manager.get("custom_color"), "#123abc")
            self.assertEqual(manager.get("opacity"), .42)
            self.assertEqual(manager.get("density"), 1.2)
            self.assertTrue(manager.get("overlay_enabled"))
            manager.set("opacity", .25)
            manager.set("overlay_enabled", False)
            saved = so.SettingsManager(path)
            self.assertEqual(saved.get("opacity"), .25)
            self.assertFalse(saved.get("overlay_enabled"))

    def test_policy_validation(self):
        self.assertEqual(so.school_defaults(dict(DefaultColour="bad", DefaultOpacity=90,
                                                 DefaultDensity="40")), {})
        self.assertEqual(so.school_defaults(dict(DefaultEnabled=1))["custom_color"], "#FFF8E1")

    def test_installer_marker_and_policy_override(self):
        with mock.patch.object(os.path, "isfile", return_value=True):
            self.assertTrue(so.managed_updates({}))
            self.assertFalse(so.managed_updates(dict(ManagedUpdates=0)))
        with mock.patch.object(os.path, "isfile", return_value=False):
            self.assertFalse(so.managed_updates({}))
            self.assertTrue(so.managed_updates(dict(ManagedUpdates=1)))

    def test_managed_check_stays_offline(self):
        app = so.EaseViewApp.__new__(so.EaseViewApp)
        app.managed_updates = True
        with mock.patch.object(so.threading, "Thread") as thread:
            app.check_updates_async(False)
            thread.assert_not_called()


class TestScreens(unittest.TestCase):
    def test_screen_settings_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "settings.json")
            good = dict(colour="#123456", opacity=.2)
            so.SettingsManager(path).set("displays", {"A": good, "B": dict(colour="bad", opacity=2)})
            self.assertEqual(so.SettingsManager(path).get("displays"), {"A": good})

    def test_independent_colour_strength_and_fade(self):
        overlay = so.OverlayManager(mock.Mock())
        a, b = mock.Mock(display_key="A"), mock.Mock(display_key="B")
        overlay.overlay_windows = [a, b]
        overlay.displays = {"B": dict(colour="#112233", opacity=.2)}
        overlay.is_active = True
        self.assertTrue(overlay.recolour("#ffffff", .4, 1))
        a.configure.assert_called_with(bg="#ffffff")
        b.configure.assert_called_with(bg="#112233")
        overlay.update_opacity(.5)
        a.attributes.assert_called_with("-alpha", .5)
        b.attributes.assert_called_with("-alpha", .2)
        overlay._animate_fade(hide_at_end=False, duration=0)
        a.attributes.assert_called_with("-alpha", .5)
        b.attributes.assert_called_with("-alpha", .2)
        overlay.displays.clear()
        overlay.recolour("#ffffff", .4, 1)
        b.configure.assert_called_with(bg="#ffffff")
        b.attributes.assert_called_with("-alpha", .4)

    def test_pause_deadline_and_resume(self):
        app = so.EaseViewApp.__new__(so.EaseViewApp)
        app.root = mock.Mock()
        app.toggle_button = mock.Mock()
        app.pause_button = mock.Mock()
        app.tray = mock.Mock()
        app.settings = mock.Mock()
        app._current_color_hex = mock.Mock()
        app.overlay = mock.Mock(is_active=False)
        app._pause_until = 180
        with mock.patch.object(so.time, "monotonic", return_value=115):
            app._pause_tick()
            self.assertIn("1:05", app.toggle_button.label.configure.call_args.kwargs["text"])
        with mock.patch.object(so.time, "monotonic", return_value=181):
            app._pause_tick()
            app.overlay.show.assert_called_once()
            self.assertIsNone(app._pause_after_id)


if __name__ == "__main__":
    unittest.main()
