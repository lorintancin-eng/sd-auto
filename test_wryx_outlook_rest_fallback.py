# -*- coding: utf-8 -*-
import asyncio
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
import urllib.error
import urllib.parse

import dreamina_register_playwright_usa as register_module
from dreamina_register_playwright_usa import DreaminaRegisterPlaywrightUSA


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


class WryxOutlookRestFallbackTests(unittest.TestCase):
    def test_unqualified_mail_scope_uses_graph_api(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        token_data = {
            "access_token": "opaque-access-token",
            "scope": (
                "openid User.Read Mail.Read Mail.ReadWrite Mail.Send "
                "MailboxSettings.Read IMAP.AccessAsUser.All POP.AccessAsUser.All SMTP.Send"
            ),
        }

        self.assertEqual("graph", bot._detect_wryx_mail_api_mode(token_data))

    def test_outlook_resource_scope_uses_outlook_rest_api(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        token_data = {
            "access_token": "opaque-access-token",
            "scope": (
                "https://outlook.office.com/IMAP.AccessAsUser.All "
                "https://outlook.office.com/Mail.ReadWrite"
            ),
        }

        self.assertEqual("outlook_rest", bot._detect_wryx_mail_api_mode(token_data))

    def test_outlook_rest_401_falls_back_to_graph(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        bot.temp_email = "reader@outlook.com"
        bot.temp_email_client_id = "client-id"
        bot.temp_email_refresh_token = "refresh-token"
        rest_calls = []
        graph_calls = []

        def fake_token_request(provider, client_id, refresh_token, http_proxy=""):
            return {
                "access_token": "access-token",
                "mail_api_mode": "outlook_rest",
            }

        def fake_rest_fetch(provider, access_token, mailbox, http_proxy=""):
            rest_calls.append(mailbox)
            raise RuntimeError("Outlook REST 拉邮件失败: HTTP 401 invalid_token")

        def fake_graph_fetch(provider, access_token, mailbox, http_proxy=""):
            graph_calls.append(mailbox)
            return [
                {
                    "subject": "Welcome to Dreamina and your verification code is 91C2AB",
                    "from": {"emailAddress": {"address": "noreply@account.capcut.com"}},
                    "bodyPreview": "Your verification code is 91C2AB.",
                    "body": {"content": "Your verification code is 91C2AB."},
                }
            ]

        async def run_sync(func, *args, **kwargs):
            return func(*args, **kwargs)

        bot._wryx_microsoft_token_data_request = fake_token_request
        bot._fetch_wryx_outlook_rest_messages = fake_rest_fetch
        bot._fetch_wryx_graph_messages = fake_graph_fetch
        bot._run_blocking_io = run_sync

        original_attempts = os.environ.get("WRYX_POLL_ATTEMPTS")
        original_mailboxes = os.environ.get("WRYX_MAILBOXES")
        try:
            os.environ["WRYX_POLL_ATTEMPTS"] = "1"
            os.environ["WRYX_MAILBOXES"] = "INBOX"
            code = asyncio.run(bot._get_verification_code_from_wryx_outlook({}))
        finally:
            if original_attempts is None:
                os.environ.pop("WRYX_POLL_ATTEMPTS", None)
            else:
                os.environ["WRYX_POLL_ATTEMPTS"] = original_attempts
            if original_mailboxes is None:
                os.environ.pop("WRYX_MAILBOXES", None)
            else:
                os.environ["WRYX_MAILBOXES"] = original_mailboxes

        self.assertEqual("91C2AB", code)
        self.assertEqual(["INBOX"], rest_calls)
        self.assertEqual(["INBOX"], graph_calls)

    def test_token_request_retries_without_scope_when_graph_scope_is_unauthorized(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        provider = {
            "ms_token_url": "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
            "graph_token_scope": "https://graph.microsoft.com/Mail.Read offline_access",
        }
        attempts = []

        def fake_open(request, timeout=45, http_proxy=""):
            body = urllib.parse.parse_qs(request.data.decode("utf-8"))
            attempts.append(body)
            if "scope" in body:
                error_body = json.dumps(
                    {
                        "error": "invalid_grant",
                        "error_description": "AADSTS70000: unauthorized or expired scope",
                        "error_codes": [70000],
                    }
                ).encode("utf-8")
                raise urllib.error.HTTPError(
                    request.full_url,
                    400,
                    "Bad Request",
                    {},
                    io.BytesIO(error_body),
                )
            return _FakeResponse(
                {
                    "access_token": "outlook-token",
                    "scope": (
                        "https://outlook.office.com/IMAP.AccessAsUser.All "
                        "https://outlook.office.com/Mail.ReadWrite"
                    ),
                    "expires_in": 3599,
                }
            )

        bot._open_wryx_url = fake_open

        token_data = bot._wryx_microsoft_token_data_request(
            provider,
            "client-id",
            "refresh-token",
        )

        self.assertEqual("outlook-token", token_data["access_token"])
        self.assertEqual("outlook_rest", token_data["mail_api_mode"])
        self.assertIn("scope", attempts[0])
        self.assertNotIn("scope", attempts[1])

    def test_outlook_rest_message_shape_extracts_dreamina_code(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        messages = [
            {
                "Subject": "Welcome to Dreamina and your verification code is 82B2A7",
                "From": {"EmailAddress": {"Address": "noreply@account.capcut.com"}},
                "BodyPreview": "Your verification code is 82B2A7.",
                "Body": {"Content": "Your verification code is 82B2A7."},
                "ReceivedDateTime": "2026-06-14T05:27:23Z",
            }
        ]

        self.assertEqual("82B2A7", bot._extract_verification_code_from_wryx_messages(messages))

    def test_outlook_rest_all_mailbox_fetches_me_messages(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        seen_paths = []

        def fake_rest_request(provider, access_token, path, query=None, http_proxy="", timeout=None):
            seen_paths.append(path)
            return {"value": []}

        bot._wryx_outlook_rest_api_request = fake_rest_request

        messages = bot._fetch_wryx_outlook_rest_messages(
            {},
            "access-token",
            "All",
        )

        self.assertEqual([], messages)
        self.assertEqual(["/me/messages"], seen_paths)

    def test_graph_mail_fetch_uses_configured_request_timeout(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        seen_timeouts = []

        def fake_graph_request(provider, access_token, path, query=None, http_proxy="", timeout=None):
            seen_timeouts.append(timeout)
            return {"value": []}

        bot._wryx_graph_api_request = fake_graph_request

        original_timeout = os.environ.get("WRYX_MAIL_REQUEST_TIMEOUT_SECONDS")
        try:
            os.environ["WRYX_MAIL_REQUEST_TIMEOUT_SECONDS"] = "12"
            messages = bot._fetch_wryx_graph_messages(
                {},
                "access-token",
                "INBOX",
            )
        finally:
            if original_timeout is None:
                os.environ.pop("WRYX_MAIL_REQUEST_TIMEOUT_SECONDS", None)
            else:
                os.environ["WRYX_MAIL_REQUEST_TIMEOUT_SECONDS"] = original_timeout

        self.assertEqual([], messages)
        self.assertEqual([12.0], seen_timeouts)

    def test_outlook_rest_mail_fetch_uses_configured_request_timeout(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        seen_timeouts = []

        def fake_rest_request(provider, access_token, path, query=None, http_proxy="", timeout=None):
            seen_timeouts.append(timeout)
            return {"value": []}

        bot._wryx_outlook_rest_api_request = fake_rest_request

        original_timeout = os.environ.get("WRYX_MAIL_REQUEST_TIMEOUT_SECONDS")
        try:
            os.environ["WRYX_MAIL_REQUEST_TIMEOUT_SECONDS"] = "12"
            messages = bot._fetch_wryx_outlook_rest_messages(
                {},
                "access-token",
                "INBOX",
            )
        finally:
            if original_timeout is None:
                os.environ.pop("WRYX_MAIL_REQUEST_TIMEOUT_SECONDS", None)
            else:
                os.environ["WRYX_MAIL_REQUEST_TIMEOUT_SECONDS"] = original_timeout

        self.assertEqual([], messages)
        self.assertEqual([12.0], seen_timeouts)

    def test_wryx_outlook_poll_attempts_are_10(self):
        provider = next(
            item
            for item in register_module.TEMP_EMAIL_PROVIDERS
            if item.get("provider_type") == "wryx_outlook"
        )
        config = json.loads(Path("browser_config.json").read_text(encoding="utf-8"))

        self.assertEqual(10, provider.get("poll_attempts"))
        self.assertEqual(10, config.get("wryx_poll_attempts"))

    def test_no_code_imported_outlook_account_moves_from_used_to_failed(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        record = {
            "email": "missed-code@outlook.com",
            "password": "password1",
            "client_id": "8b4ba9dd-3ea5-4e5f-86f1-ddba2230dcf2",
            "refresh_token": "refresh-token",
            "raw_line": (
                "missed-code@outlook.com----password1----"
                "8b4ba9dd-3ea5-4e5f-86f1-ddba2230dcf2----refresh-token"
            ),
        }
        other_used = "other@outlook.com----p----client----refresh"

        with tempfile.TemporaryDirectory() as temp_dir:
            accounts_dir = Path(temp_dir)
            original_accounts_dir = register_module.ACCOUNTS_DIR_PATH
            original_user_mail = register_module.USER_MAIL_FILE_PATH
            original_mail_used = register_module.MAIL_USED_FILE_PATH
            original_mail_failed = register_module.MAIL_FAILED_FILE_PATH
            try:
                register_module.ACCOUNTS_DIR_PATH = accounts_dir
                register_module.USER_MAIL_FILE_PATH = accounts_dir / "user_mail.txt"
                register_module.MAIL_USED_FILE_PATH = accounts_dir / "mail_used.txt"
                register_module.MAIL_FAILED_FILE_PATH = accounts_dir / "mail_failed.txt"

                register_module.MAIL_USED_FILE_PATH.write_text(
                    record["raw_line"] + "\n" + other_used + "\n",
                    encoding="utf-8",
                )

                bot._mark_imported_outlook_account_failed(record, "no_verification_email")

                used_lines = register_module.MAIL_USED_FILE_PATH.read_text(encoding="utf-8").splitlines()
                failed_lines = register_module.MAIL_FAILED_FILE_PATH.read_text(encoding="utf-8").splitlines()

                self.assertEqual([other_used], used_lines)
                self.assertEqual([record["raw_line"]], failed_lines)
            finally:
                register_module.ACCOUNTS_DIR_PATH = original_accounts_dir
                register_module.USER_MAIL_FILE_PATH = original_user_mail
                register_module.MAIL_USED_FILE_PATH = original_mail_used
                register_module.MAIL_FAILED_FILE_PATH = original_mail_failed

    def test_transient_imported_outlook_failure_requeues_from_used_to_user_mail(self):
        bot = DreaminaRegisterPlaywrightUSA(headless=True, debug_mode=False, thread_id="test")
        record = {
            "email": "retry-me@outlook.com",
            "password": "password1",
            "client_id": "8b4ba9dd-3ea5-4e5f-86f1-ddba2230dcf2",
            "refresh_token": "refresh-token",
            "raw_line": (
                "retry-me@outlook.com----password1----"
                "8b4ba9dd-3ea5-4e5f-86f1-ddba2230dcf2----refresh-token"
            ),
        }
        other_used = "other@outlook.com----p----client----refresh"

        with tempfile.TemporaryDirectory() as temp_dir:
            accounts_dir = Path(temp_dir)
            original_accounts_dir = register_module.ACCOUNTS_DIR_PATH
            original_user_mail = register_module.USER_MAIL_FILE_PATH
            original_mail_used = register_module.MAIL_USED_FILE_PATH
            original_mail_failed = register_module.MAIL_FAILED_FILE_PATH
            try:
                register_module.ACCOUNTS_DIR_PATH = accounts_dir
                register_module.USER_MAIL_FILE_PATH = accounts_dir / "user_mail.txt"
                register_module.MAIL_USED_FILE_PATH = accounts_dir / "mail_used.txt"
                register_module.MAIL_FAILED_FILE_PATH = accounts_dir / "mail_failed.txt"

                register_module.USER_MAIL_FILE_PATH.write_text("", encoding="utf-8")
                register_module.MAIL_USED_FILE_PATH.write_text(
                    record["raw_line"] + "\n" + other_used + "\n",
                    encoding="utf-8",
                )

                bot._requeue_imported_outlook_account(record, "verification_page_timeout")

                user_lines = register_module.USER_MAIL_FILE_PATH.read_text(encoding="utf-8").splitlines()
                used_lines = register_module.MAIL_USED_FILE_PATH.read_text(encoding="utf-8").splitlines()
                failed_exists = register_module.MAIL_FAILED_FILE_PATH.exists()

                self.assertEqual([record["raw_line"]], user_lines)
                self.assertEqual([other_used], used_lines)
                self.assertFalse(failed_exists)
            finally:
                register_module.ACCOUNTS_DIR_PATH = original_accounts_dir
                register_module.USER_MAIL_FILE_PATH = original_user_mail
                register_module.MAIL_USED_FILE_PATH = original_mail_used
                register_module.MAIL_FAILED_FILE_PATH = original_mail_failed


if __name__ == "__main__":
    unittest.main()
