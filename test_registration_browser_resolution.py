# -*- coding: utf-8 -*-
import json
from pathlib import Path
import tempfile
import unittest

import dreamina_register_playwright_usa as register_module
from dreamina_register_playwright_usa import resolve_bundled_chromium_executable_path


class RegistrationBrowserResolutionTests(unittest.TestCase):
    def test_tls_policy_api_has_been_removed(self):
        removed_names = [
            "REGISTER_TLS_CLIENTHELLO_POLICY_CONFIG_KEY",
            "REGISTER_TLS_CLIENTHELLO_POLICY_BUNDLED_CHROMIUM",
            "REGISTER_TLS_CLIENTHELLO_POLICY_SYSTEM_CHROME",
            "normalize_registration_tls_clienthello_policy",
            "should_force_bundled_chromium_for_registration",
            "resolve_registration_browser_path",
            "build_registration_browser_policy_message",
        ]

        for name in removed_names:
            with self.subTest(name=name):
                self.assertFalse(hasattr(register_module, name))

    def test_browser_config_no_longer_contains_tls_policy(self):
        config_path = Path(register_module.BROWSER_CONFIG_FILE)
        config = json.loads(config_path.read_text(encoding="utf-8"))

        self.assertNotIn("register_tls_clienthello_policy", config)

    def test_configured_edge_browser_path_is_resolved(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            edge_path = Path(temp_dir) / "msedge.exe"
            edge_path.write_bytes(b"0" * (1024 * 1024 + 1))

            resolved_path, browser_name = register_module.resolve_configured_browser_path(
                {"browser_choice": "edge", "browser_path": str(edge_path)}
            )

            self.assertEqual(str(edge_path.resolve()), resolved_path)
            self.assertEqual("Microsoft Edge", browser_name)

    def test_edge_browser_uses_inprivate_launch_arg(self):
        self.assertEqual(
            ["--inprivate"],
            register_module.build_private_browser_args(
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                "Microsoft Edge",
            ),
        )

    def test_preferred_sessionid_cookie_uses_capcut_domain(self):
        cookies = [
            {"name": "sessionid", "domain": ".dreamina.capcut.com", "value": "wrong"},
            {"name": "sessionid", "domain": ".capcut.com", "value": "right"},
            {"name": "other", "domain": ".capcut.com", "value": "ignored"},
        ]

        self.assertEqual(
            "right",
            register_module.select_preferred_sessionid_cookie_value(cookies),
        )

    def test_registration_cookie_result_line_has_three_fields(self):
        self.assertEqual(
            "user@example.com----pass123----abc",
            register_module.format_registration_cookie_result_line(
                "user@example.com",
                "pass123",
                "abc",
            ),
        )
        self.assertEqual(
            "user@example.com----pass123----",
            register_module.format_registration_cookie_result_line(
                "user@example.com",
                "pass123",
                "",
            ),
        )

    def test_registration_continue_click_delay_is_one_to_two_seconds(self):
        self.assertEqual(
            (1, 2),
            register_module.REGISTRATION_CONTINUE_CLICK_DELAY_SECONDS,
        )

    def test_registration_continue_fixed_delay_ignores_wait_scale(self):
        for _ in range(10):
            delay = register_module.registration_continue_fixed_delay_seconds()
            self.assertGreaterEqual(delay, 1)
            self.assertLessEqual(delay, 2)

    def test_registration_sign_in_entry_selectors_cover_left_sidebar_button(self):
        selectors = register_module.get_registration_sign_in_entry_selectors()

        self.assertIn("button:has-text('Sign in')", selectors)
        self.assertIn("[role='button']:has-text('Sign in')", selectors)
        self.assertIn("div[class*='login-button']:has-text('Sign in')", selectors)

    def test_registration_sign_in_ready_wait_is_long_enough_for_slow_us_nodes(self):
        self.assertGreaterEqual(
            register_module.REGISTRATION_SIGN_IN_READY_WAIT_SECONDS,
            60,
        )


    def test_bundled_chromium_path_uses_packaged_chrome_exe(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            original_browsers_dir = register_module.BUNDLED_PLAYWRIGHT_BROWSERS_DIR
            try:
                browsers_dir = Path(temp_dir) / "browsers"
                chrome_path = browsers_dir / "chromium-1208" / "chrome-win64" / "chrome.exe"
                chrome_path.parent.mkdir(parents=True)
                chrome_path.write_bytes(b"fake exe")
                register_module.BUNDLED_PLAYWRIGHT_BROWSERS_DIR = browsers_dir

                self.assertEqual(
                    str(chrome_path.resolve()),
                    resolve_bundled_chromium_executable_path(),
                )
            finally:
                register_module.BUNDLED_PLAYWRIGHT_BROWSERS_DIR = original_browsers_dir

    def test_bundled_chromium_path_uses_pyinstaller_resource_browsers(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            original_browsers_dir = register_module.BUNDLED_PLAYWRIGHT_BROWSERS_DIR
            original_resource_base_dir = register_module.RESOURCE_BASE_DIR
            try:
                missing_app_browsers_dir = Path(temp_dir) / "app" / "browsers"
                resource_base_dir = Path(temp_dir) / "_MEI123456"
                chrome_path = (
                    resource_base_dir
                    / "browsers"
                    / "chromium-1217"
                    / "chrome-win64"
                    / "chrome.exe"
                )
                chrome_path.parent.mkdir(parents=True)
                chrome_path.write_bytes(b"fake exe")
                register_module.BUNDLED_PLAYWRIGHT_BROWSERS_DIR = missing_app_browsers_dir
                register_module.RESOURCE_BASE_DIR = resource_base_dir

                self.assertEqual(
                    str(chrome_path.resolve()),
                    resolve_bundled_chromium_executable_path(),
                )
            finally:
                register_module.BUNDLED_PLAYWRIGHT_BROWSERS_DIR = original_browsers_dir
                register_module.RESOURCE_BASE_DIR = original_resource_base_dir


if __name__ == "__main__":
    unittest.main()
