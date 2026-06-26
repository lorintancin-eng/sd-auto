# -*- coding: utf-8 -*-
import unittest
from unittest import mock

import dreamina_register_playwright_usa as register_module
from dreamina_register_playwright_usa import DreaminaRegisterPlaywrightUSA


class RegistrationEmailFormWaitTests(unittest.TestCase):
    def test_registration_email_form_wait_defaults_to_45_seconds(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")

        with mock.patch.object(register_module, "load_browser_config", return_value={}):
            self.assertEqual(45, bot._get_registration_email_form_wait_seconds())

    def test_registration_email_form_wait_can_be_configured(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")

        with mock.patch.object(
            register_module,
            "load_browser_config",
            return_value={"registration_email_form_wait_seconds": 60},
        ):
            self.assertEqual(60, bot._get_registration_email_form_wait_seconds())


if __name__ == "__main__":
    unittest.main()
