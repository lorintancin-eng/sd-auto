# -*- coding: utf-8 -*-
import asyncio
import json
import os
import threading
import time
import unittest
from unittest import mock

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


class RoxyBrowserIntegrationTests(unittest.TestCase):
    def test_roxy_browser_choice_does_not_resolve_local_executable(self):
        resolved_path, browser_name = register_module.resolve_configured_browser_path(
            {
                "browser_choice": "roxy",
                "browser_path": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            }
        )

        self.assertIsNone(resolved_path)
        self.assertEqual("Roxy Browser", browser_name)

    def test_roxy_api_settings_prefer_config_over_environment(self):
        with mock.patch.dict(
            os.environ,
            {
                "ROXY_API_HOST": "http://127.0.0.1:50099",
                "ROXY_API_KEY": "env-key",
            },
            clear=False,
        ):
            settings = register_module.resolve_roxy_api_settings(
                {
                    "roxy_api_host": "http://config-host:50000",
                    "roxy_api_key": "config-key",
                    "roxy_timeout_seconds": 12,
                }
            )

        self.assertEqual("http://config-host:50000", settings["api_host"])
        self.assertEqual("config-key", settings["api_key"])
        self.assertEqual(12.0, settings["timeout_seconds"])

    def test_roxy_client_sends_token_header_and_timeout(self):
        seen = {}

        def fake_open(request, timeout=None):
            seen["url"] = request.full_url
            seen["headers"] = dict(request.header_items())
            seen["timeout"] = timeout
            return _FakeResponse({"code": 0, "data": {"rows": []}})

        client = register_module.RoxyOpenApiClient(
            "http://127.0.0.1:50000/",
            "secret-token",
            timeout_seconds=7,
            opener=fake_open,
        )

        self.assertEqual({"rows": []}, client.request("/browser/workspace?page_index=1"))
        self.assertEqual(
            "http://127.0.0.1:50000/browser/workspace?page_index=1",
            seen["url"],
        )
        self.assertEqual("secret-token", seen["headers"].get("Token"))
        self.assertEqual(7.0, seen["timeout"])

    def test_roxy_client_raises_when_api_returns_error_code(self):
        def fake_open(request, timeout=None):
            return _FakeResponse({"code": 101, "msg": "quota exhausted"})

        client = register_module.RoxyOpenApiClient(
            "http://127.0.0.1:50000",
            "secret-token",
            opener=fake_open,
        )

        with self.assertRaisesRegex(register_module.RoxyApiError, "quota exhausted"):
            client.request("/browser/workspace")

    def test_roxy_open_browser_calls_are_serialized(self):
        active_requests = 0
        max_active_requests = 0
        counter_lock = threading.Lock()
        start_barrier = threading.Barrier(2)
        errors = []

        def fake_open(request, timeout=None):
            nonlocal active_requests, max_active_requests
            with counter_lock:
                active_requests += 1
                max_active_requests = max(max_active_requests, active_requests)
            time.sleep(0.05)
            with counter_lock:
                active_requests -= 1
            return _FakeResponse({"code": 0, "data": {"ws": "ws://127.0.0.1/devtools/browser/abc"}})

        client = register_module.RoxyOpenApiClient(
            "http://127.0.0.1:50000",
            "secret-token",
            timeout_seconds=7,
            opener=fake_open,
        )

        def worker(dir_id):
            try:
                start_barrier.wait(timeout=2)
                client.open_browser(1, dir_id)
            except BaseException as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=("dir-a",)),
            threading.Thread(target=worker, args=("dir-b",)),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=3)

        if errors:
            raise errors[0]
        self.assertEqual(1, max_active_requests)

    def test_roxy_window_pool_assigns_unique_windows_until_release(self):
        windows = [
            register_module.RoxyWindowSpec(workspace_id=1, dir_id="dir-a", window_name="LOR-1"),
            register_module.RoxyWindowSpec(workspace_id=1, dir_id="dir-b", window_name="LOR-2"),
        ]
        pool = register_module.RoxyWindowPool(client=object(), windows=windows)

        lease_a = pool.acquire(thread_id=1)
        lease_b = pool.acquire(thread_id=2)

        self.assertNotEqual(lease_a.dir_id, lease_b.dir_id)

        acquired = []

        def wait_for_window():
            acquired.append(pool.acquire(thread_id=3, timeout=2))

        thread = threading.Thread(target=wait_for_window)
        thread.start()
        self.assertTrue(thread.is_alive())

        pool.release(lease_a)
        thread.join(timeout=3)

        self.assertEqual(1, len(acquired))
        self.assertEqual("dir-a", acquired[0].dir_id)

        pool.release(lease_b)
        pool.release(acquired[0])

    def test_roxy_window_names_default_to_lor_1_through_lor_3_when_missing(self):
        class FakeClient:
            def __init__(self):
                self.window_name_calls = []

            def list_browsers(self, workspace_id, window_name="", page_index=1, page_size=100):
                self.window_name_calls.append(window_name)
                return {
                    "rows": [
                        {
                            "windowName": "Japan",
                            "windowSortNum": 1,
                            "dirId": "dir-lor-1",
                        },
                        {
                            "windowName": "United Kingdom",
                            "windowSortNum": 2,
                            "dirId": "dir-lor-2",
                        },
                        {
                            "windowName": "United States",
                            "windowSortNum": 3,
                            "dirId": "dir-lor-3",
                        }
                    ]
                }

        client = FakeClient()
        specs = register_module._resolve_roxy_window_specs(
            {"roxy_workspace_id": 1},
            client,
        )

        self.assertEqual([""], client.window_name_calls)
        self.assertEqual(["LOR-1", "LOR-2", "LOR-3"], [spec.window_name for spec in specs])

    def test_roxy_window_identifier_lor_number_matches_window_sort_num(self):
        class FakeClient:
            def list_browsers(self, workspace_id, window_name="", page_index=1, page_size=100):
                return {
                    "rows": [
                        {"windowName": "", "windowSortNum": 4, "dirId": "dir-lor-4"},
                        {"windowName": "United States", "windowSortNum": 3, "dirId": "dir-lor-3"},
                    ]
                }

        specs = register_module._resolve_roxy_window_specs(
            {
                "roxy_workspace_id": 1,
                "roxy_window_names": ["LOR-4"],
            },
            FakeClient(),
        )

        self.assertEqual(1, len(specs))
        self.assertEqual("dir-lor-4", specs[0].dir_id)
        self.assertEqual("LOR-4", specs[0].window_name)

    def test_roxy_connect_uses_cdp_and_existing_context_without_launch(self):
        class FakePage:
            url = "about:blank"

        class FakeContext:
            def __init__(self):
                self.pages = [FakePage()]
                self.default_timeout = None
                self.default_navigation_timeout = None

            def set_default_timeout(self, timeout):
                self.default_timeout = timeout

            def set_default_navigation_timeout(self, timeout):
                self.default_navigation_timeout = timeout

        class FakeBrowser:
            def __init__(self):
                self.context = FakeContext()
                self.contexts = [self.context]

            async def new_context(self, *args, **kwargs):
                raise AssertionError("Roxy mode must not create a new context")

        class FakeChromium:
            def __init__(self):
                self.connected = []
                self.launched = False
                self.browser = FakeBrowser()

            async def connect_over_cdp(self, endpoint):
                self.connected.append(endpoint)
                return self.browser

            async def launch(self, *args, **kwargs):
                self.launched = True
                raise AssertionError("Roxy mode must not launch Chromium")

        class FakePlaywright:
            def __init__(self):
                self.chromium = FakeChromium()

        class FakeRoxyClient:
            def open_browser(self, workspace_id, dir_id, force_open=True, args=None):
                return {"ws": "ws://127.0.0.1:5555/devtools/browser/abc"}

        playwright = FakePlaywright()
        lease = register_module.RoxyWindowLease(
            workspace_id=1,
            dir_id="dir-a",
            window_name="LOR-1",
            client=FakeRoxyClient(),
            force_open=True,
        )
        bot = DreaminaRegisterPlaywrightUSA(headless=False, debug_mode=False, thread_id="test")

        browser, context, page = asyncio.run(bot._connect_roxy_browser(playwright, lease))

        self.assertIs(browser, playwright.chromium.browser)
        self.assertIs(context, browser.context)
        self.assertIs(page, browser.context.pages[0])
        self.assertEqual(
            ["ws://127.0.0.1:5555/devtools/browser/abc"],
            playwright.chromium.connected,
        )
        self.assertFalse(playwright.chromium.launched)
        self.assertEqual(30000, context.default_timeout)
        self.assertEqual(90000, context.default_navigation_timeout)


if __name__ == "__main__":
    unittest.main()
