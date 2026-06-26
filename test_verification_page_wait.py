# -*- coding: utf-8 -*-
import unittest

from dreamina_register_playwright_usa import DreaminaRegisterPlaywrightUSA


class VerificationPageWaitTests(unittest.TestCase):
    def test_code_sent_to_email_text_counts_as_verification_page(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")

        self.assertTrue(
            bot._looks_like_verification_page_text(
                "Enter the 6-digit code sent to your email address."
            )
        )

    def test_confirm_email_text_still_counts_as_verification_page(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")

        self.assertTrue(
            bot._looks_like_verification_page_text(
                "Confirm your email to continue."
            )
        )


if __name__ == "__main__":
    unittest.main()
