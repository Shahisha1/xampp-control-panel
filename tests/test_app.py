#!/usr/bin/env python3
"""Small unit tests for the non-GUI helpers of the control panel."""

import importlib.util
import os
import sys
import unittest

APP = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "xampp_control_panel.py",
)

spec = importlib.util.spec_from_file_location("xampp_control_panel", APP)
panel = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = panel
spec.loader.exec_module(panel)


class HelperTests(unittest.TestCase):
    def test_version_is_semver_like(self):
        parts = panel.__version__.split(".")
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(part.isdigit() for part in parts))

    def test_code_is_split_into_a_package(self):
        folder = os.path.join(os.path.dirname(APP), "xampp_panel")
        for name in ("app", "config", "icons", "launchers", "modules",
                     "privileged", "settings", "system", "theme",
                     "widgets", "window"):
            self.assertTrue(
                os.path.isfile(os.path.join(folder, name + ".py")), name)
        with open(os.path.join(folder, "__init__.py"),
                  encoding="utf-8") as handle:
            self.assertIn(f'__version__ = "{panel.__version__}"',
                          handle.read())

    def test_clean_output_removes_ncurses_noise(self):
        raw = (
            "/bin/sh: /opt/lampp/lib/libncursesw.so.6: no version information "
            "available (required by /usr/lib/libreadline.so.8)\n"
            "egrep: warning: egrep is obsolescent; using grep -E\n"
            "XAMPP: Starting Apache...ok.\n"
        )
        cleaned = panel.clean_output(raw)
        self.assertIn("XAMPP: Starting Apache...ok.", cleaned)
        self.assertNotIn("no version information", cleaned)
        self.assertNotIn("egrep: warning", cleaned)

    def test_read_pids_finds_this_process(self):
        pids = panel.read_pids(sys.argv[0] or "python")
        self.assertIn(os.getpid(), pids)

    def test_primary_pid(self):
        self.assertEqual(panel.primary_pid([12, 5, 9]), 5)
        self.assertIsNone(panel.primary_pid([]))

    @unittest.skipUnless(os.path.isdir("/opt/lampp"), "XAMPP is not installed")
    def test_xampp_root(self):
        root = panel.detect_xampp_root()
        self.assertTrue(os.path.isdir(root))

    def test_modules(self):
        keys = [module.key for module in panel.MODULES]
        self.assertEqual(keys, ["apache", "mysql", "proftpd"])
        for module in panel.MODULES:
            self.assertTrue(module.ports)
            self.assertTrue(module.markers)

    def test_proftpd_marker_survives_process_title_rewrite(self):
        proftpd = next(m for m in panel.MODULES if m.key == "proftpd")
        self.assertIn("proftpd: (", proftpd.markers)

    def test_mysql_socket_is_absolute(self):
        self.assertTrue(panel.mysql_socket().startswith("/"))

    def test_mysql_console_uses_xampp_client_and_config(self):
        command = panel.mysql_console_command()
        self.assertIn(os.path.join(panel.XAMPP_ROOT, "bin", "mysql"), command)
        self.assertIn("--defaults-file=", command)
        self.assertIn("-u root", command)

    def test_mysql_wrapper_is_executable(self):
        wrapper = os.path.join(
            os.path.dirname(APP), "packaging", "xampp-mysql.sh")
        self.assertTrue(os.access(wrapper, os.X_OK))

    def test_updater_is_executable(self):
        updater = os.path.join(os.path.dirname(APP), "update.sh")
        self.assertTrue(os.access(updater, os.X_OK))

    def test_file_manager_rejects_missing_directory(self):
        self.assertFalse(panel.open_file_manager("/no/such/directory"))

    def test_int_setting_fallback(self):
        self.assertEqual(panel.int_setting("missing", "value", 42), 42)

    def test_human_duration(self):
        self.assertEqual(panel.human_duration(9), "9s")
        self.assertEqual(panel.human_duration(90), "1m")
        self.assertEqual(panel.human_duration(3660), "1h 01m")
        self.assertEqual(panel.human_duration(90000), "1d 1h")

    def test_pid_uptime_for_this_process(self):
        seconds = panel.pid_uptime(os.getpid())
        self.assertIsNotNone(seconds)
        self.assertGreaterEqual(seconds, 0)

    def test_greeting_is_not_empty(self):
        self.assertTrue(panel.greeting_text())

    def test_greeting_follows_the_hour(self):
        cases = {
            7: "Good morning",
            12: "Good afternoon",
            16: "Good afternoon",
            17: "Good evening",
            20: "Good evening",
            21: "Good night",
            2: "Good night",
        }
        for hour, part in cases.items():
            self.assertTrue(
                panel.greeting_text(hour).startswith(part), (hour, part))

    def test_page_margin_grows_with_the_window(self):
        self.assertEqual(panel.page_margin_for_width(400), 20)
        self.assertEqual(panel.page_margin_for_width(800), 32)
        self.assertEqual(panel.page_margin_for_width(1200), 44)
        self.assertEqual(panel.page_margin_for_width(1920), 64)

    def test_theme_palettes_differ(self):
        self.assertNotEqual(panel.build_css("light"), panel.build_css("dark"))

    def test_line_icons_exist_for_both_themes(self):
        for theme in ("light", "dark"):
            for name in ("netstat", "shell", "mysql", "phpmyadmin",
                         "explorer", "files", "copy", "refresh",
                         "check", "minus", "external", "chevron-down",
                         "chevron-up", "moon", "sun", "power"):
                self.assertIsNotNone(
                    panel.asset_icon(name, theme, 20), (theme, name))

    def test_palette_uses_the_design_values(self):
        css = panel.build_css("light")
        self.assertIn("#085dc7", css)
        self.assertIn("#f1f5fa", css)
        self.assertIn("rgba(23, 34, 50, 0.13)", css)

    def test_release_workflow_builds_the_archives(self):
        path = os.path.join(
            os.path.dirname(APP), ".github", "workflows", "main.yml")
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as handle:
            workflow = handle.read()
        self.assertIn("git archive", workflow)
        self.assertIn("softprops/action-gh-release", workflow)
        self.assertIn("__version__", workflow)

    def test_updater_uses_github_releases(self):
        with open(os.path.join(os.path.dirname(APP), "update.sh"),
                  encoding="utf-8") as handle:
            updater = handle.read()
        self.assertIn("releases/latest", updater)
        self.assertIn("gh release download", updater)
        self.assertIn("xampp-control-panel-$version.zip", updater)

    def test_bundled_fonts_exist(self):
        folder = os.path.join(os.path.dirname(APP), "assets", "fonts")
        self.assertTrue(os.path.isfile(
            os.path.join(folder, "IBMPlexSans-Regular.ttf")))
        self.assertTrue(os.path.isfile(
            os.path.join(folder, "IBMPlexMono-Regular.ttf")))


if __name__ == "__main__":
    unittest.main()
