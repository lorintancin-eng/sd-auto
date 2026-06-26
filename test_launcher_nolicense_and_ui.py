# -*- coding: utf-8 -*-
import os
import unittest
from unittest import mock

import dreamina_register_playwright_usa as register_module
import seedance_launcher_gui as launcher


class LauncherNolicenseAndUiTests(unittest.TestCase):
    def test_nolicense_env_skips_gui_child_license_check(self):
        with mock.patch.dict(os.environ, {"SEEDANCE_NOLICENSE": "1"}, clear=False):
            with mock.patch(
                "seedance_launcher_gui.load_config",
                side_effect=AssertionError("license config should not be read"),
            ):
                launcher._ensure_child_runner_license()

    def test_nolicense_env_skips_registration_license_check(self):
        with mock.patch.dict(os.environ, {"SEEDANCE_NOLICENSE": "1"}, clear=False):
            with mock.patch(
                "dreamina_register_playwright_usa.load_browser_config",
                side_effect=AssertionError("license config should not be read"),
            ):
                self.assertTrue(register_module.ensure_license_access())

    def test_launcher_register_defaults_to_outlook_email_source(self):
        self.assertEqual("outlook", launcher.DEFAULT_REGISTER_EMAIL_SOURCE_MODE)

        app = object.__new__(launcher.SeedanceLauncherApp)
        command = app._build_child_command(
            task_kind="register",
            headless=False,
            total_count=1,
            max_workers=2,
            launch_interval=3,
        )

        self.assertIn("--email-source", command)
        index = command.index("--email-source")
        self.assertEqual("outlook", command[index + 1])

    def test_launcher_headless_button_is_hidden_by_default(self):
        self.assertFalse(launcher.SHOW_HEADLESS_MODE_BUTTON)

    def test_launcher_no_longer_contains_flora_login_button(self):
        source = launcher.Path(launcher.__file__).read_text(encoding="utf-8")
        self.assertNotIn("Flora登录", source)

    def test_launcher_uses_seedance_v6_name_without_header_disclaimer(self):
        self.assertEqual("seedance autoV6.0", launcher.APP_NAME)
        source = launcher.Path(launcher.__file__).read_text(encoding="utf-8")
        self.assertNotIn("启动前先确认免责声明并校验卡密", source)
        self.assertNotIn("video autoV5.0", source)

    def test_mail_panel_is_above_roxy_panel(self):
        source = launcher.Path(launcher.__file__).read_text(encoding="utf-8")
        mail_call = source.index("self._build_mail_panel(left_panel)")
        roxy_call = source.index("self._build_roxy_panel(left_panel)")
        self.assertLess(mail_call, roxy_call)

    def test_roxy_window_names_text_accepts_common_separators(self):
        self.assertEqual(
            ["LOR-1", "LOR-2", "LOR-3", "LOR-4"],
            launcher.parse_roxy_window_names_text(" LOR-1, LOR-2\nLOR-3；LOR-4 "),
        )

    def test_roxy_gui_settings_are_saved_to_browser_config(self):
        config = {
            "browser_choice": "roxy",
            "roxy_api_key": "old-key",
            "roxy_window_names": ["LOR-1"],
            "proxy_enabled": False,
        }

        updated = launcher.apply_roxy_gui_settings(
            config,
            api_key_text="  new-key  ",
            window_names_text="LOR-4, LOR-5",
        )

        self.assertEqual("roxy", updated["browser_choice"])
        self.assertEqual("new-key", updated["roxy_api_key"])
        self.assertEqual(["LOR-4", "LOR-5"], updated["roxy_window_names"])
        self.assertFalse(updated["proxy_enabled"])

    def test_roxy_gui_settings_require_key_and_window_names(self):
        with self.assertRaisesRegex(ValueError, "Roxy API Key"):
            launcher.apply_roxy_gui_settings({}, api_key_text=" ", window_names_text="LOR-1")

        with self.assertRaisesRegex(ValueError, "Roxy窗口名称"):
            launcher.apply_roxy_gui_settings({}, api_key_text="key", window_names_text=" ")


if __name__ == "__main__":
    unittest.main()
