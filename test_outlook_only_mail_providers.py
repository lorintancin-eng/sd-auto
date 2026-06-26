# -*- coding: utf-8 -*-
from pathlib import Path
import unittest

import dreamina_register_playwright_usa as register_module


PROJECT_ROOT = Path(__file__).resolve().parent


class OutlookOnlyMailProviderTests(unittest.TestCase):
    def test_runtime_mail_providers_are_outlook_only(self):
        provider_names = [provider["name"] for provider in register_module.TEMP_EMAIL_PROVIDERS]
        provider_types = {provider["provider_type"] for provider in register_module.TEMP_EMAIL_PROVIDERS}

        self.assertEqual(["wryx.cc"], provider_names)
        self.assertEqual({"wryx_outlook"}, provider_types)
        self.assertEqual({"wryx.cc": 1}, register_module.DEFAULT_EMAIL_PROVIDER_WEIGHTS)

    def test_removed_default_mail_source_identifiers_not_in_current_sources(self):
        source_files = [
            PROJECT_ROOT / "dreamina_register_playwright_usa.py",
            PROJECT_ROOT / "seedance_launcher_gui.py",
            PROJECT_ROOT / "browser_config.json",
            PROJECT_ROOT / "Seedance2_Launcher_nolicense.spec",
            PROJECT_ROOT / "pyi_rth_nolicense.py",
            PROJECT_ROOT / "runtime_flags.py",
        ]
        removed_identifiers = [
            "dax452x",
            "joyboy",
            "storebook",
            "froapi",
            "bmail",
            "gptmail",
            "chatgpt.org.uk",
            "boomlify",
            "EMBEDDED_",
            "DAX_EMAIL_API_KEY",
            "JOYBOY_MAIL_API_KEY",
            "STOREBOOK_MAIL_API_KEY",
            "FROAPI_MAIL_API_KEY",
            "BMAIL_MAIL_API_KEY",
        ]

        combined = "\n".join(path.read_text(encoding="utf-8", errors="ignore") for path in source_files)
        lowered = combined.lower()
        for identifier in removed_identifiers:
            self.assertNotIn(identifier.lower(), lowered)


if __name__ == "__main__":
    unittest.main()
