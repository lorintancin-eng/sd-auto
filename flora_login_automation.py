# -*- coding: utf-8 -*-
"""Flora email/password login automation.

Usage:
  python flora_login_automation.py --email user@example.com --password password
  python flora_login_automation.py --email user@example.com --password password --microsoft-login
  python flora_login_automation.py --email user@example.com --password password --auto-register
  python flora_login_automation.py --email user@example.com --password password --register-only
  python flora_login_automation.py --email user@example.com --password password --register-only --keep-open
  python flora_login_automation.py --count 5 --register-only --direct-signup

Credentials can also be provided through FLORA_EMAIL and FLORA_PASSWORD.
When no email is provided, accounts are read from registered_accounts_usa/accounts_pending.txt.
The script saves a Playwright storage state JSON after successful login.
"""

import argparse
import hashlib
import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


FLORA_APP_URL = "https://app.flora.ai/"
FLORA_MARKETING_URL = "https://flora.ai/"
FLORA_LOGIN_URL = "https://app.flora.ai/sign-in?redirect_url=https%3A%2F%2Fapp.flora.ai%2Fprojects"
FLORA_SIGNUP_URL = "https://app.flora.ai/sign-up?redirect_url=https%3A%2F%2Fapp.flora.ai%2Fprojects"
ACCOUNT_DIR = Path("registered_accounts_usa")
LOGIN_BROWSER_PROFILES_DIR = Path("login_browser_profiles") / "flora_cdp"
BUNDLED_BROWSERS_DIR = Path("browsers")


def now_slug():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def default_state_path(email):
    email_hash = hashlib.sha1(email.lower().encode("utf-8")).hexdigest()[:16]
    return Path("login_states") / f"flora_{email_hash}.json"


def parse_account_line(raw_line):
    line = str(raw_line or "").strip()
    if not line:
        return None

    parts = [part.strip() for part in line.split("----")]
    if len(parts) < 2:
        return None

    email = parts[0]
    password = parts[1]
    if not email or "@" not in email or not password:
        return None

    return {
        "email": email,
        "password": password,
        "raw_line": line,
    }


def read_account_lines(path):
    account_path = Path(path)
    if not account_path.exists():
        return []
    return [
        line.strip()
        for line in account_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        if line.strip()
    ]


def write_account_lines(path, lines):
    account_path = Path(path)
    account_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = account_path.with_suffix(account_path.suffix + ".tmp")
    normalized = [str(line).strip() for line in lines if str(line).strip()]
    content = "\n".join(normalized)
    if content:
        content += "\n"
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, account_path)


def default_pending_file():
    candidates = [
        Path("account_pending.txt"),
        ACCOUNT_DIR / "account_pending.txt",
        ACCOUNT_DIR / "accounts_pending.txt",
        Path("accounts_pending.txt"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return ACCOUNT_DIR / "accounts_pending.txt"


def default_used_file_for_pending(pending_file):
    pending_path = Path(pending_file)
    name_map = {
        "account_pending.txt": "account_used.txt",
        "accounts_pending.txt": "accounts_used.txt",
    }
    mapped_name = name_map.get(pending_path.name)
    if mapped_name:
        return pending_path.with_name(mapped_name)

    if pending_path.parent == ACCOUNT_DIR and (ACCOUNT_DIR / "accounts_used.txt").exists():
        return ACCOUNT_DIR / "accounts_used.txt"
    return pending_path.with_name("account_used.txt")


def load_pending_accounts(pending_file, used_file, limit=1):
    pending_lines = read_account_lines(pending_file)
    if not pending_lines:
        return []

    used_emails = set()
    for line in read_account_lines(used_file):
        parsed = parse_account_line(line)
        if parsed:
            used_emails.add(parsed["email"].lower())

    accounts = []
    seen = set()
    for raw_line in pending_lines:
        parsed = parse_account_line(raw_line)
        if not parsed:
            continue
        email_key = parsed["email"].lower()
        if email_key in used_emails or email_key in seen:
            continue
        seen.add(email_key)
        accounts.append(parsed)
        if limit and len(accounts) >= limit:
            break
    return accounts


def mark_account_used(account, pending_file, used_file):
    parsed = account if isinstance(account, dict) else parse_account_line(account)
    if not parsed:
        return False

    email_key = parsed["email"].lower()
    pending_lines = read_account_lines(pending_file)
    remaining = []
    used_line = parsed.get("raw_line") or f"{parsed['email']}----{parsed['password']}"
    for line in pending_lines:
        existing = parse_account_line(line)
        if existing and existing["email"].lower() == email_key:
            used_line = existing["raw_line"]
            continue
        remaining.append(line)

    if remaining != pending_lines:
        write_account_lines(pending_file, remaining)

    used_lines = read_account_lines(used_file)
    filtered_used = []
    for line in used_lines:
        existing = parse_account_line(line)
        if existing and existing["email"].lower() == email_key:
            continue
        filtered_used.append(line)
    filtered_used.append(used_line)
    write_account_lines(used_file, filtered_used)
    return True


def find_chromium_executable(playwright, requested_path=None):
    candidates = []
    if requested_path:
        candidates.append(Path(requested_path))

    candidates.extend(
        [
            Path(os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe")),
            Path(os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe")),
            Path(os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe")),
            Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
            Path(r"D:\Program Files\Google\Chrome\Application\chrome.exe"),
            Path(r"D:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        ]
    )

    def add_chromium_roots(root):
        try:
            root_path = Path(root)
        except Exception:
            return
        candidates.extend(
            [
                root_path / "chromium" / "chrome-win64" / "chrome.exe",
                root_path / "chromium" / "chrome-win" / "chrome.exe",
            ]
        )
        try:
            browser_dirs = sorted(root_path.glob("chromium-*"), reverse=True)
        except Exception:
            browser_dirs = []
        for browser_dir in browser_dirs:
            candidates.extend(
                [
                    browser_dir / "chrome-win64" / "chrome.exe",
                    browser_dir / "chrome-win" / "chrome.exe",
                ]
            )

    add_chromium_roots(BUNDLED_BROWSERS_DIR)
    add_chromium_roots(Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")))

    try:
        candidates.append(Path(playwright.chromium.executable_path))
    except Exception:
        pass

    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_file() and candidate.suffix.lower() == ".exe":
                return str(candidate.resolve())
        except Exception:
            continue

    return None


def get_free_tcp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_tcp_port(port, timeout_seconds=20):
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.25)
    return False


def goto_with_retry(page, url, timeout_ms, label, attempts=3):
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            return True
        except Exception as exc:
            last_error = exc
            print(f"[WARN] {label} navigation failed ({attempt}/{attempts}): {exc}", flush=True)
            time.sleep(2)
    raise last_error


def launch_detached_chromium(playwright, args, email):
    browser_executable = find_chromium_executable(playwright, args.chromium_path)
    if not browser_executable:
        raise RuntimeError("未找到 Chrome/Chromium 可执行文件，无法启动分离 CDP 浏览器")

    LOGIN_BROWSER_PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    email_hash = hashlib.sha1(email.lower().encode("utf-8")).hexdigest()[:12]
    profile_dir = LOGIN_BROWSER_PROFILES_DIR / f"{email_hash}_{now_slug()}"
    profile_dir.mkdir(parents=True, exist_ok=True)
    profile_dir_arg = str(profile_dir.resolve())

    debug_port = get_free_tcp_port()
    chrome_args = [
        browser_executable,
        f"--remote-debugging-port={debug_port}",
        "--remote-allow-origins=*",
        f"--user-data-dir={profile_dir_arg}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-popup-blocking",
        "--disable-notifications",
        "--disable-save-password-bubble",
        "--disable-password-generation",
        "--password-store=basic",
        "--disable-features=PasswordManagerOnboarding,PasswordLeakDetection,AutofillServerCommunication",
        "--new-window",
        "about:blank",
    ]
    if getattr(args, "incognito", False):
        chrome_args.insert(-1, "--incognito")
    if args.proxy:
        chrome_args.append(f"--proxy-server={args.proxy}")

    creation_flags = 0
    if os.name == "nt":
        creation_flags |= getattr(subprocess, "DETACHED_PROCESS", 0)
        creation_flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

    print(f"[INFO] launching detached Chromium via CDP: {browser_executable}", flush=True)
    print(f"[INFO] Chrome profile dir: {profile_dir_arg}", flush=True)
    print(f"[INFO] Incognito mode: {'enabled' if getattr(args, 'incognito', False) else 'disabled'}", flush=True)
    print(f"[INFO] CDP endpoint: http://127.0.0.1:{debug_port}", flush=True)
    process = subprocess.Popen(
        chrome_args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation_flags,
    )

    if not wait_for_tcp_port(debug_port, timeout_seconds=25):
        try:
            process.terminate()
        except Exception:
            pass
        raise RuntimeError("等待分离 Chromium CDP 端口超时")

    browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{debug_port}")
    context = browser.contexts[0] if browser.contexts else browser.new_context()
    page = context.pages[0] if context.pages else context.new_page()
    try:
        page.set_viewport_size({"width": 1440, "height": 1000})
    except Exception:
        pass
    return browser, context, page, process, profile_dir


def launch_playwright_browser(playwright, args, email):
    if not args.headless and not args.no_detached_cdp:
        return launch_detached_chromium(playwright, args, email)

    launch_options = {
        "headless": args.headless,
        "args": [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-blink-features=AutomationControlled",
            "--disable-infobars",
        ],
    }
    if args.proxy:
        launch_options["proxy"] = {"server": args.proxy}

    browser_executable = find_chromium_executable(playwright, args.chromium_path)
    if browser_executable:
        launch_options["executable_path"] = browser_executable

    browser = playwright.chromium.launch(**launch_options)
    context = browser.new_context(
        viewport={"width": 1440, "height": 1000},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
    )
    page = context.new_page()
    return browser, context, page, None, None


def click_first(page, selectors, label, timeout=10000):
    last_error = None
    deadline = time.time() + max(1, timeout / 1000)
    per_selector_timeout = min(max(int(timeout / max(len(selectors), 1) / 2), 500), 1500)

    while time.time() < deadline:
        for selector in selectors:
            try:
                locator = page.locator(selector).first
                if not locator.is_visible(timeout=per_selector_timeout):
                    continue
                try:
                    locator.click(timeout=3000)
                except Exception:
                    locator.click(timeout=3000, force=True)
                print(f"[OK] clicked {label}: {selector}", flush=True)
                return True
            except Exception as exc:
                last_error = exc
        time.sleep(0.25)
    print(f"[WARN] could not click {label}: {last_error}", flush=True)
    return False


def click_primary_action(page, label, button_texts=None, timeout=15000, fallback_enter=True):
    texts = button_texts or []
    selectors = []
    for text in texts:
        selectors.extend(
            [
                f"button:has-text('{text}')",
                f"[role='button']:has-text('{text}')",
                f"a:has-text('{text}')",
                f"input[type='submit'][value='{text}']",
                f"input[type='button'][value='{text}']",
            ]
        )
    selectors.extend(
        [
            "button#idSIButton9",
            "input#idSIButton9",
            "button[type='submit']",
            "input[type='submit']",
        ]
    )
    if click_first(page, selectors, label, timeout=timeout):
        return True

    try:
        clicked_text = page.evaluate(
            """(labels) => {
                const lowerLabels = labels.map((label) => String(label).toLowerCase());
                const nodes = Array.from(document.querySelectorAll("button,input[type=submit],input[type=button],[role=button],a"));
                const visible = (el) => {
                    const rect = el.getBoundingClientRect();
                    const style = window.getComputedStyle(el);
                    return rect.width > 10 && rect.height > 10 && style.display !== "none" && style.visibility !== "hidden";
                };
                for (const label of lowerLabels) {
                    const found = nodes.find((el) => {
                        const text = [
                            el.innerText || "",
                            el.textContent || "",
                            el.value || "",
                            el.getAttribute("aria-label") || "",
                        ].join(" ").trim().toLowerCase();
                        return text.includes(label) && visible(el) && !el.disabled && el.getAttribute("aria-disabled") !== "true";
                    });
                    if (found) {
                        found.scrollIntoView({ block: "center", inline: "center" });
                        found.click();
                        return (found.innerText || found.textContent || found.value || found.getAttribute("aria-label") || "").trim();
                    }
                }
                const primary = nodes.find((el) => visible(el) && !el.disabled && el.getAttribute("aria-disabled") !== "true");
                if (primary) {
                    primary.scrollIntoView({ block: "center", inline: "center" });
                    primary.click();
                    return (primary.innerText || primary.textContent || primary.value || primary.getAttribute("aria-label") || "").trim();
                }
                return "";
            }""",
            texts,
        )
        if clicked_text:
            print(f"[OK] clicked {label} via DOM fallback: {clicked_text[:80]}", flush=True)
            return True
    except Exception as exc:
        print(f"[WARN] DOM click fallback failed for {label}: {exc}", flush=True)

    if fallback_enter:
        try:
            page.keyboard.press("Enter")
            print(f"[OK] pressed Enter for {label}", flush=True)
            return True
        except Exception:
            pass
    return False


def click_labeled_action(page, label, button_texts, timeout=10000):
    selectors = []
    for text in button_texts:
        selectors.extend(
            [
                f"button:has-text('{text}')",
                f"[role='button']:has-text('{text}')",
                f"a:has-text('{text}')",
                f"input[type='submit'][value='{text}']",
                f"input[type='button'][value='{text}']",
            ]
        )
    if click_first(page, selectors, label, timeout=timeout):
        return True

    try:
        clicked_text = page.evaluate(
            """(labels) => {
                const normalized = labels.map((label) => String(label).trim().toLowerCase());
                const nodes = Array.from(document.querySelectorAll("button,input[type=submit],input[type=button],[role=button],a"));
                const visible = (el) => {
                    const rect = el.getBoundingClientRect();
                    const style = window.getComputedStyle(el);
                    return rect.width > 10 && rect.height > 10 && style.display !== "none" && style.visibility !== "hidden";
                };
                const textOf = (el) => [
                    el.innerText || "",
                    el.textContent || "",
                    el.value || "",
                    el.getAttribute("aria-label") || "",
                ].join(" ").replace(/\\s+/g, " ").trim();
                for (const label of normalized) {
                    const found = nodes.find((el) => {
                        const text = textOf(el).toLowerCase();
                        return visible(el)
                            && !el.disabled
                            && el.getAttribute("aria-disabled") !== "true"
                            && (text === label || text.includes(label));
                    });
                    if (found) {
                        found.scrollIntoView({ block: "center", inline: "center" });
                        found.click();
                        return textOf(found);
                    }
                }
                return "";
            }""",
            button_texts,
        )
        if clicked_text:
            print(f"[OK] clicked {label} via label fallback: {clicked_text[:80]}", flush=True)
            return True
    except Exception as exc:
        print(f"[WARN] label click fallback failed for {label}: {exc}", flush=True)
    return False


def fill_first(page, selectors, value, label, timeout=15000):
    last_error = None
    for selector in selectors:
        try:
            locator = page.locator(selector).first
            locator.wait_for(state="visible", timeout=timeout)
            locator.fill(value, timeout=timeout)
            actual = locator.input_value(timeout=timeout)
            if actual == value:
                print(f"[OK] filled {label}: {selector}", flush=True)
                return True
        except Exception as exc:
            last_error = exc
    print(f"[WARN] could not fill {label}: {last_error}", flush=True)
    return False


def fill_password_field(page, password, label="password", timeout=15000):
    selectors = [
        "input#i0118",
        "input[name='passwd']",
        "input[name='password']",
        "input[type='password']",
        "input[autocomplete='current-password']",
        "input[aria-label*='Password']",
        "input[aria-label*='密码']",
    ]
    last_error = None
    per_selector_timeout = min(max(int(timeout / 6), 1200), 3000)

    for selector in selectors:
        try:
            locator = page.locator(selector).first
            locator.wait_for(state="visible", timeout=per_selector_timeout)
            locator.scroll_into_view_if_needed(timeout=3000)
            locator.click(timeout=3000)
            locator.fill(password, timeout=8000)
            actual = locator.input_value(timeout=3000)
            if actual == password:
                print(f"[OK] filled {label}: {selector}", flush=True)
                return True
        except Exception as exc:
            last_error = exc

        try:
            locator = page.locator(selector).first
            locator.click(timeout=3000)
            page.keyboard.press("Control+A")
            page.keyboard.type(password, delay=20)
            actual = locator.input_value(timeout=3000)
            if actual == password:
                print(f"[OK] typed {label}: {selector}", flush=True)
                return True
        except Exception as exc:
            last_error = exc

    try:
        filled = page.evaluate(
            """(value) => {
                const inputs = Array.from(document.querySelectorAll("input"));
                const input = inputs.find((el) => {
                    const rect = el.getBoundingClientRect();
                    const style = window.getComputedStyle(el);
                    const label = [
                        el.name,
                        el.id,
                        el.type,
                        el.autocomplete,
                        el.getAttribute("aria-label") || "",
                        el.placeholder || "",
                    ].join(" ").toLowerCase();
                    return rect.width > 20
                        && rect.height > 20
                        && style.display !== "none"
                        && style.visibility !== "hidden"
                        && (el.type === "password" || /pass|pwd|密码/.test(label));
                });
                if (!input) return false;
                input.focus();
                input.value = value;
                input.dispatchEvent(new Event("input", { bubbles: true }));
                input.dispatchEvent(new Event("change", { bubbles: true }));
                return input.value === value;
            }""",
            password,
        )
        if filled:
            print(f"[OK] filled {label} via DOM fallback", flush=True)
            return True
    except Exception as exc:
        last_error = exc

    print(f"[WARN] could not fill {label}: {last_error}", flush=True)
    return False


def click_visible(page, selectors, label, timeout=1000):
    for selector in selectors:
        try:
            locator = page.locator(selector).first
            if locator.is_visible(timeout=timeout):
                locator.click(timeout=3000)
                print(f"[OK] clicked {label}: {selector}", flush=True)
                return True
        except Exception:
            continue
    return False


def wait_visible_any(page, selectors, timeout_seconds):
    deadline = time.time() + max(1, timeout_seconds)
    while time.time() < deadline:
        for selector in selectors:
            try:
                if page.locator(selector).first.is_visible(timeout=700):
                    return selector
            except Exception:
                continue
        time.sleep(0.5)
    return None


def wait_visible_any_page(context, fallback_page, selectors, timeout_seconds):
    deadline = time.time() + max(1, timeout_seconds)
    while time.time() < deadline:
        pages = []
        try:
            pages = list(context.pages)
        except Exception:
            pages = []
        if fallback_page not in pages:
            pages.append(fallback_page)

        for active_page in reversed(pages):
            for selector in selectors:
                try:
                    if active_page.locator(selector).first.is_visible(timeout=700):
                        return active_page, selector
                except Exception:
                    continue
        time.sleep(0.5)
    return fallback_page, None


def click_get_started_for_free(page, label, timeout=5000):
    try:
        page.bring_to_front()
    except Exception:
        pass

    try:
        deadline = time.time() + max(1, timeout / 1000)
        while time.time() < deadline:
            candidate = page.evaluate(
                """() => {
                    const nodes = Array.from(document.querySelectorAll("button,a,[role=button]"));
                    const visible = (el) => {
                        const rect = el.getBoundingClientRect();
                        const style = window.getComputedStyle(el);
                        return rect.width > 20
                            && rect.height > 20
                            && rect.bottom > 0
                            && rect.right > 0
                            && rect.top < window.innerHeight
                            && rect.left < window.innerWidth
                            && style.display !== "none"
                            && style.visibility !== "hidden"
                            && style.pointerEvents !== "none";
                    };
                    const candidates = nodes
                        .map((el) => {
                            const rect = el.getBoundingClientRect();
                            return {
                                text: (el.innerText || el.textContent || el.value || "").replace(/\\s+/g, " ").trim(),
                                x: rect.left + rect.width / 2,
                                y: rect.top + rect.height / 2,
                                top: rect.top,
                                left: rect.left,
                                tag: el.tagName,
                            };
                        })
                        .filter((item, index) => {
                            const el = nodes[index];
                            return item.text.includes("Get started for free") && visible(el);
                        })
                        .sort((a, b) => (a.top - b.top) || (b.left - a.left));
                    return candidates[0] || null;
                }"""
            )
            if candidate:
                page.mouse.move(candidate["x"], candidate["y"], steps=8)
                time.sleep(0.15)
                page.mouse.down()
                time.sleep(0.08)
                page.mouse.up()
                print(
                    f"[OK] clicked {label} by mouse at ({candidate['x']:.0f}, {candidate['y']:.0f}): {candidate['text'][:80]}",
                    flush=True,
                )
                return True
            time.sleep(0.25)
    except Exception as exc:
        print(f"[WARN] Get started mouse click failed: {exc}", flush=True)

    selectors = [
        "button:has-text('Get started for free')",
        "a:has-text('Get started for free')",
    ]
    if click_first(page, selectors, label, timeout=timeout):
        return True

    try:
        clicked_text = page.evaluate(
            """() => {
                const nodes = Array.from(document.querySelectorAll("button,a,[role=button]"));
                const visible = (el) => {
                    const rect = el.getBoundingClientRect();
                    const style = window.getComputedStyle(el);
                    return rect.width > 20
                        && rect.height > 20
                        && rect.bottom > 0
                        && rect.right > 0
                        && rect.top < window.innerHeight
                        && rect.left < window.innerWidth
                        && style.display !== "none"
                        && style.visibility !== "hidden";
                };
                const candidates = nodes
                    .map((el) => ({
                        el,
                        text: (el.innerText || el.textContent || el.value || "").replace(/\\s+/g, " ").trim(),
                        rect: el.getBoundingClientRect(),
                    }))
                    .filter((item) => item.text.includes("Get started for free") && visible(item.el))
                    .sort((a, b) => (a.rect.top - b.rect.top) || (b.rect.left - a.rect.left));
                if (!candidates.length) return "";
                const target = candidates[0].el;
                target.scrollIntoView({ block: "center", inline: "center" });
                target.click();
                return candidates[0].text;
            }"""
        )
        if clicked_text:
            print(f"[OK] clicked {label} via DOM fallback: {clicked_text[:80]}", flush=True)
            return True
    except Exception as exc:
        print(f"[WARN] Get started DOM click fallback failed: {exc}", flush=True)
    return False


def open_flora_auth_modal_from_main(context, page, timeout_seconds):
    """Open the Clerk auth modal from Flora's main page after the client is ready."""
    microsoft_selectors = [
        "button.cl-socialButtonsBlockButton__microsoft",
        "button:has-text('Microsoft')",
    ]
    deadline = time.time() + max(25, timeout_seconds)
    attempt = 0

    while time.time() < deadline:
        auth_page, auth_selector = wait_visible_any_page(context, page, microsoft_selectors, 1)
        if auth_selector:
            return auth_page, auth_selector

        attempt += 1
        if attempt == 1:
            try:
                page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
            time.sleep(3)

        if not click_get_started_for_free(
            page,
            f"Get started for free attempt {attempt}",
            timeout=6000,
        ):
            time.sleep(1)
            continue

        auth_page, auth_selector = wait_visible_any_page(context, page, microsoft_selectors, 5)
        if auth_selector:
            return auth_page, auth_selector

        print("[WARN] Get started click did not open the Microsoft auth modal yet; retrying after client warm-up.", flush=True)
        time.sleep(2)

    return page, None


def get_body_text(page):
    try:
        return page.evaluate("() => document.body ? document.body.innerText : ''") or ""
    except Exception:
        return ""


def get_searchable_page_text(page):
    parts = []
    try:
        url = page.url or ""
        parts.extend([url, unquote(url)])
    except Exception:
        pass
    try:
        parts.append(page.title() or "")
    except Exception:
        pass
    body_text = get_body_text(page)
    if body_text:
        parts.append(body_text)
    return "\n".join(str(part) for part in parts if part).lower()


def auth_inputs_visible(page):
    selectors = [
        "input[placeholder='Enter your email']",
        "input[type='email']",
        "input[type='password']",
        "input[name='password']",
    ]
    for selector in selectors:
        try:
            if page.locator(selector).first.is_visible(timeout=500):
                return True
        except Exception:
            continue
    return False


def has_flora_session_cookie(context):
    try:
        for cookie in context.cookies():
            domain = str(cookie.get("domain", "")).lower()
            name = str(cookie.get("name", "")).lower()
            if "flora.ai" in domain and "session" in name and cookie.get("value"):
                return True
    except Exception:
        pass
    return False


def is_flora_app_page(page):
    current_url = (page.url or "").lower()
    return (
        "app.flora.ai" in current_url
        and "/sign-in" not in current_url
        and "/sign-up" not in current_url
        and not auth_inputs_visible(page)
    )


def newest_page(context, fallback):
    try:
        pages = context.pages
        if pages:
            return pages[-1]
    except Exception:
        pass
    return fallback


def click_first_flora_onboarding_choice(page):
    try:
        clicked_text = page.evaluate(
            """() => {
                const blocked = /^(continue|skip|continue for free|google|microsoft|terms|privacy)$/i;
                const nodes = Array.from(document.querySelectorAll('button,[role="button"],a'));
                const visible = (el) => {
                    const rect = el.getBoundingClientRect();
                    const style = window.getComputedStyle(el);
                    return rect.width > 20 && rect.height > 20 && style.visibility !== 'hidden' && style.display !== 'none';
                };
                const candidates = nodes.filter((el) => {
                    const text = (el.innerText || el.textContent || '').trim();
                    if (!text || blocked.test(text)) return false;
                    if (/sign\\s*in|sign\\s*up|log\\s*in/i.test(text)) return false;
                    return visible(el);
                });
                if (!candidates.length) return '';
                candidates[0].click();
                return (candidates[0].innerText || candidates[0].textContent || '').trim();
            }"""
        )
        if clicked_text:
            print(f"[OK] selected first Flora onboarding choice: {clicked_text[:80]}", flush=True)
            return True
    except Exception:
        pass
    return False


def wait_for_microsoft_password_step(page, screenshot_dir, timeout_seconds):
    password_selectors = [
        "input#i0118",
        "input[name='passwd']",
        "input[type='password']",
    ]
    personal_account_selectors = [
        "div[role='button']:has-text('Personal account')",
        "button:has-text('Personal account')",
        "a:has-text('Personal account')",
        "text=Personal account",
        "div[role='button']:has-text('个人帐户')",
        "button:has-text('个人帐户')",
        "a:has-text('个人帐户')",
        "text=个人帐户",
        "div[role='button']:has-text('个人账户')",
        "button:has-text('个人账户')",
        "a:has-text('个人账户')",
        "text=个人账户",
    ]
    fail_keywords = (
        "that microsoft account doesn't exist",
        "we couldn't find an account",
        "enter a valid email address",
        "该 microsoft 帐户不存在",
        "找不到你的 microsoft 帐户",
    )
    account_picker_keywords = (
        "which account do you want to use",
        "personal account",
        "个人帐户",
        "个人账户",
    )

    deadline = time.time() + max(10, timeout_seconds)
    while time.time() < deadline:
        for selector in password_selectors:
            try:
                if page.locator(selector).first.is_visible(timeout=700):
                    return "password"
            except Exception:
                continue

        body_text = get_searchable_page_text(page)
        if any(keyword in body_text for keyword in fail_keywords):
            save_screenshot(page, screenshot_dir, "register_error_microsoft_account")
            print("[ERROR] Microsoft account lookup failed after email submit.", flush=True)
            return "failure"

        if any(keyword in body_text for keyword in account_picker_keywords):
            if click_visible(page, personal_account_selectors, "Microsoft personal account", timeout=700):
                time.sleep(2)
                continue

        time.sleep(1)

    save_screenshot(page, screenshot_dir, "register_error_microsoft_password_timeout")
    print("[ERROR] Timed out waiting for Microsoft password step.", flush=True)
    return "unknown"


def wait_for_microsoft_oauth_finish(page, context, screenshot_dir, timeout_seconds, password=None):
    verification_keywords = (
        "verify your identity",
        "approve sign in request",
        "enter code",
        "enter the code",
        "we sent a code",
        "text a code",
        "security info",
        "help us protect your account",
        "microsoft authenticator",
        "验证你的身份",
        "验证你的标识",
        "帮助我们保护你的帐户",
        "帮助我们保护你的账户",
        "输入代码",
        "发送了代码",
        "批准登录请求",
        "身份验证器",
        "安全信息",
    )
    fail_keywords = (
        "bad user credential",
        "bad username or password",
        "incorrect password",
        "password is incorrect",
        "that microsoft account doesn't exist",
        "we couldn't find an account",
        "sign-in is blocked",
        "account has been locked",
        "account is locked",
        "temporarily locked",
        "too many times",
        "too many sign in attempts",
        "too many signin attempts",
        "too many sign-in attempts",
        "verify password and retry later",
        "密码不正确",
        "密码错误",
        "帐户或密码不正确",
        "账户或密码不正确",
        "验证密码并稍后重试",
        "登录尝试次数过多",
        "登录次数过多",
        "请稍后重试",
    )
    no_selectors = [
        "input#idBtn_Back",
        "input[type='button'][value='No']",
        "input[type='submit'][value='No']",
        "input[type='button'][value='否']",
        "input[type='submit'][value='否']",
        "button:has-text('No')",
        "button:has-text('否')",
    ]
    accept_selectors = [
        "input[type='submit'][value='Accept']",
        "input[type='submit'][value='接受']",
        "button:has-text('Accept')",
        "button:has-text('接受')",
        "button:has-text('Submit')",
        "button:has-text('提交')",
    ]
    continue_selectors = [
        "button:has-text('继续')",
        "button:has-text('允许')",
        "button:has-text('跳过')",
        "a:has-text('跳过')",
        "input[type='submit'][value='Continue']",
        "button[type='submit']",
        "button:has-text('Next')",
        "button:has-text('Continue')",
        "button:has-text('Allow')",
        "button:has-text('Skip for now')",
        "a:has-text('Skip for now')",
    ]

    deadline = time.time() + max(30, timeout_seconds)
    password_retry_done = False
    while time.time() < deadline:
        active_page = newest_page(context, page)
        try:
            active_page.wait_for_load_state("domcontentloaded", timeout=3000)
        except Exception:
            pass

        if is_flora_app_page(active_page):
            return True, active_page

        body_text = get_searchable_page_text(active_page)
        if any(keyword in body_text for keyword in fail_keywords):
            save_screenshot(active_page, screenshot_dir, "microsoft_oauth_error")
            print("[ERROR] Microsoft OAuth returned a sign-in failure.", flush=True)
            return False, active_page

        if any(keyword in body_text for keyword in verification_keywords):
            save_screenshot(active_page, screenshot_dir, "microsoft_oauth_verification_required")
            print("[ERROR] Microsoft requires extra verification; finish it in a visible browser or provide mailbox/MFA access.", flush=True)
            return False, active_page

        clicked = False
        if "stay signed in" in body_text or "保持登录状态" in body_text:
            clicked = click_labeled_action(
                active_page,
                "Microsoft stay-signed-in No",
                ["否", "No"],
                timeout=10000,
            )
            if clicked:
                time.sleep(2)
                continue

        if not clicked and (
            "allow this app" in body_text
            or "permissions requested" in body_text
            or "是否允许此应用" in body_text
            or "访问你的信息" in body_text
        ):
            clicked = click_labeled_action(
                active_page,
                "Microsoft consent submit",
                ["提交", "接受", "允许", "继续", "Submit", "Accept", "Allow", "Continue"],
                timeout=10000,
            )
            if clicked:
                time.sleep(2)
                continue

        if "login.live.com" in (active_page.url or "").lower() and auth_inputs_visible(active_page):
            if password and not password_retry_done:
                password_retry_done = True
                print("[WARN] Microsoft returned to password page; retrying password submit once.", flush=True)
                if fill_password_field(active_page, password, "Microsoft password retry", timeout=10000):
                    click_primary_action(
                        active_page,
                        "Microsoft password retry submit",
                        button_texts=["下一步", "登录", "Sign in", "Next"],
                        timeout=10000,
                    )
                    time.sleep(3)
                    continue
            body_preview = " ".join(get_body_text(active_page).split())[:500]
            save_screenshot(active_page, screenshot_dir, "microsoft_oauth_password_page_still_visible")
            print(f"[ERROR] Microsoft stayed on the password page after submit. Page text: {body_preview}", flush=True)
            return False, active_page

        if not clicked:
            clicked = click_labeled_action(
                active_page,
                "Microsoft continuation",
                ["继续", "允许", "提交", "接受", "跳过", "暂时跳过", "Continue", "Allow", "Submit", "Accept", "Skip for now"],
                timeout=3000,
            )

        if not clicked:
            time.sleep(1)

    save_screenshot(newest_page(context, page), screenshot_dir, "microsoft_oauth_timeout")
    print("[ERROR] Timed out waiting for Microsoft OAuth to return to Flora.", flush=True)
    return False, newest_page(context, page)


def complete_flora_onboarding(page, screenshot_dir, timeout_seconds):
    """Click through Flora's first-run onboarding screens shown in the Word doc."""
    pick_first_selectors = [
        "text=Fashion editorial",
        "button:has-text('Fashion editorial')",
        "[role='button']:has-text('Fashion editorial')",
        "div:has-text('Fashion editorial')",
    ]
    continue_for_free_selectors = [
        "button:has-text('Continue for free')",
        "text=Continue for free",
    ]
    skip_selectors = [
        "button:has-text('Skip')",
        "text=Skip",
    ]
    continue_selectors = [
        "button:has-text('Continue')",
        "text=Continue",
    ]
    finish_keywords = (
        "new project",
        "projects",
        "canvas",
        "generate",
    )

    deadline = time.time() + max(30, timeout_seconds)
    step = 0
    while time.time() < deadline:
        step += 1
        try:
            page.wait_for_load_state("domcontentloaded", timeout=3000)
        except Exception:
            pass

        body_text = get_body_text(page)
        body_lower = body_text.lower()
        current_url = (page.url or "").lower()

        if "/sign-in" in current_url or "/sign-up" in current_url:
            time.sleep(1)
            continue

        clicked = False
        if "pick one of these" in body_lower or "fashion editorial" in body_lower:
            for selector in pick_first_selectors:
                try:
                    locator = page.locator(selector).first
                    if locator.is_visible(timeout=700):
                        locator.click(timeout=3000)
                        clicked = True
                        print(f"[OK] selected first Flora onboarding option: {selector}", flush=True)
                        break
                except Exception:
                    continue

        if not clicked and ("hey," in body_lower or "pick one" in body_lower):
            clicked = click_first_flora_onboarding_choice(page)

        if not clicked:
            for selector_group, label in (
                (continue_for_free_selectors, "Continue for free"),
                (skip_selectors, "Skip"),
                (continue_selectors, "Continue"),
            ):
                for selector in selector_group:
                    try:
                        locator = page.locator(selector).first
                        if locator.is_visible(timeout=700):
                            locator.click(timeout=3000)
                            clicked = True
                            print(f"[OK] clicked Flora onboarding {label}: {selector}", flush=True)
                            break
                    except Exception:
                        continue
                if clicked:
                    break

        if clicked:
            save_screenshot(page, screenshot_dir, f"flora_onboarding_step_{step:02d}")
            time.sleep(2)
            continue

        if (
            "app.flora.ai" in current_url
            and "/sign-in" not in current_url
            and "/sign-up" not in current_url
            and any(keyword in body_lower for keyword in finish_keywords)
        ):
            print("[OK] Flora onboarding appears complete.", flush=True)
            return True

        time.sleep(1)

    save_screenshot(page, screenshot_dir, "flora_onboarding_timeout")
    print("[WARN] Timed out while clicking Flora onboarding screens.", flush=True)
    return False


def run_microsoft_signup(page, context, email, password, args, screenshot_dir):
    print("[INFO] Starting Flora registration through Microsoft OAuth.", flush=True)
    if args.direct_signup:
        goto_with_retry(page, FLORA_SIGNUP_URL, args.timeout * 1000, "Flora sign-up")
        page.wait_for_selector("button:has-text('Microsoft')", timeout=args.timeout * 1000)
    else:
        goto_with_retry(page, FLORA_MARKETING_URL, args.timeout * 1000, "Flora marketing")
        page.wait_for_selector("text=Get started for free", timeout=args.timeout * 1000)
        save_screenshot(page, screenshot_dir, "register_01_marketing_page")
        if not click_first(
            page,
            [
                "button:has-text('Get started for free')",
                "a:has-text('Get started for free')",
                "text=Get started for free",
            ],
            "Get started for free",
            timeout=15000,
        ):
            save_screenshot(page, screenshot_dir, "register_error_get_started")
            return False, page
        page.wait_for_selector("button:has-text('Microsoft')", timeout=args.timeout * 1000)

    save_screenshot(page, screenshot_dir, "register_02_signup_options")

    page_count_before = len(context.pages)
    if not click_first(page, ["button:has-text('Microsoft')"], "Microsoft sign-up", timeout=15000):
        save_screenshot(page, screenshot_dir, "register_error_microsoft_button")
        return False, page

    time.sleep(3)
    auth_page = newest_page(context, page)
    if len(context.pages) == page_count_before:
        auth_page = page

    try:
        auth_page.wait_for_load_state("domcontentloaded", timeout=args.timeout * 1000)
    except Exception:
        pass
    save_screenshot(auth_page, screenshot_dir, "register_03_microsoft_email_page")

    if not fill_first(
        auth_page,
        [
            "input#i0116",
            "input[name='loginfmt']",
            "input[type='email']",
            "input[autocomplete*='username']",
        ],
        email,
        "Microsoft email",
        timeout=args.timeout * 1000,
    ):
        save_screenshot(auth_page, screenshot_dir, "register_error_microsoft_email")
        return False, auth_page

    if not click_primary_action(
        auth_page,
        "Microsoft Next",
        button_texts=["下一步", "Next"],
        timeout=15000,
    ):
        save_screenshot(auth_page, screenshot_dir, "register_error_microsoft_next")
        return False, auth_page

    time.sleep(2)
    password_step = wait_for_microsoft_password_step(auth_page, screenshot_dir, args.timeout)
    if password_step != "password":
        return False, auth_page

    if not fill_password_field(auth_page, password, "Microsoft password", timeout=args.timeout * 1000):
        save_screenshot(auth_page, screenshot_dir, "register_error_microsoft_password")
        return False, auth_page

    save_screenshot(auth_page, screenshot_dir, "register_04_microsoft_credentials_entered")
    if not click_primary_action(
        auth_page,
        "Microsoft Sign in",
        button_texts=["下一步", "登录", "Sign in", "Next"],
        timeout=15000,
    ):
        save_screenshot(auth_page, screenshot_dir, "register_error_microsoft_signin")
        return False, auth_page

    success, final_page = wait_for_microsoft_oauth_finish(
        auth_page,
        context,
        screenshot_dir,
        max(args.timeout * 2, 120),
        password=password,
    )
    if success:
        complete_flora_onboarding(final_page, screenshot_dir, max(args.timeout * 3, 180))
        save_screenshot(final_page, screenshot_dir, "register_05_flora_success")
        print("[OK] Flora registration/login through Microsoft completed.", flush=True)
    return success, final_page


def run_microsoft_signin_from_main(page, context, email, password, args, screenshot_dir):
    print("[INFO] Starting Flora Microsoft auth from https://app.flora.ai/ using documented flow.", flush=True)
    goto_with_retry(page, FLORA_APP_URL, args.timeout * 1000, "Flora app root")
    first_ready_selector = wait_visible_any(
        page,
        [
            "button:has-text('Get started for free')",
            "a:has-text('Get started for free')",
            "text=Get started for free",
            "button:has-text('Microsoft')",
        ],
        args.timeout,
    )
    if not first_ready_selector:
        save_screenshot(page, screenshot_dir, "main_error_home_not_ready")
        print("[ERROR] Flora home page did not show Get started or Microsoft auth options.", flush=True)
        return False, page

    save_screenshot(page, screenshot_dir, "main_01_home_page")
    microsoft_visible = False
    try:
        microsoft_visible = page.locator("button:has-text('Microsoft')").first.is_visible(timeout=700)
    except Exception:
        microsoft_visible = False
    if not microsoft_visible:
        auth_page, auth_selector = open_flora_auth_modal_from_main(context, page, min(args.timeout, 45))
        if not auth_selector:
            save_screenshot(page, screenshot_dir, "main_error_auth_options")
            print("[ERROR] Flora auth options did not show Microsoft after Get started.", flush=True)
            return False, page

        page = auth_page

    save_screenshot(page, screenshot_dir, "main_02_auth_options")

    page_count_before = len(context.pages)
    if not click_first(page, ["button:has-text('Microsoft')"], "Microsoft", timeout=15000):
        save_screenshot(page, screenshot_dir, "main_error_microsoft_button")
        return False, page

    time.sleep(3)
    auth_page = newest_page(context, page)
    if len(context.pages) == page_count_before:
        auth_page = page

    try:
        auth_page.wait_for_load_state("domcontentloaded", timeout=args.timeout * 1000)
    except Exception:
        pass
    save_screenshot(auth_page, screenshot_dir, "main_03_microsoft_email_page")

    if not fill_first(
        auth_page,
        [
            "input#i0116",
            "input[name='loginfmt']",
            "input[type='email']",
            "input[autocomplete*='username']",
        ],
        email,
        "Microsoft email",
        timeout=args.timeout * 1000,
    ):
        save_screenshot(auth_page, screenshot_dir, "main_error_microsoft_email")
        return False, auth_page

    if not click_primary_action(
        auth_page,
        "Microsoft Next",
        button_texts=["下一步", "Next"],
        timeout=15000,
    ):
        save_screenshot(auth_page, screenshot_dir, "main_error_microsoft_next")
        return False, auth_page

    time.sleep(2)
    password_step = wait_for_microsoft_password_step(auth_page, screenshot_dir, args.timeout)
    if password_step != "password":
        return False, auth_page

    if not fill_password_field(auth_page, password, "Microsoft password", timeout=args.timeout * 1000):
        save_screenshot(auth_page, screenshot_dir, "main_error_microsoft_password")
        return False, auth_page

    save_screenshot(auth_page, screenshot_dir, "main_04_microsoft_credentials_entered")
    if not click_primary_action(
        auth_page,
        "Microsoft Sign in",
        button_texts=["下一步", "登录", "Sign in", "Next"],
        timeout=15000,
    ):
        save_screenshot(auth_page, screenshot_dir, "main_error_microsoft_signin")
        return False, auth_page

    success, final_page = wait_for_microsoft_oauth_finish(
        auth_page,
        context,
        screenshot_dir,
        max(args.timeout * 2, 120),
        password=password,
    )
    if success:
        complete_flora_onboarding(final_page, screenshot_dir, max(args.timeout * 3, 180))
        save_screenshot(final_page, screenshot_dir, "main_05_flora_success")
        print("[OK] Flora Microsoft login from main page completed.", flush=True)
    return success, final_page


def wait_after_email_submit(page, timeout_seconds):
    password_selectors = [
        "input[type='password']",
        "input[name='password']",
        "input[autocomplete='current-password']",
        "input[placeholder*='Password']",
        "input[placeholder*='password']",
    ]
    missing_account_keywords = (
        "no account found",
        "account not found",
        "please sign up",
        "sign up to create one",
    )
    email_code_keywords = (
        "verification code",
        "verify your email",
        "check your email",
        "enter the code",
        "email code",
        "magic link",
    )

    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        current_url = (page.url or "").lower()
        if "app.flora.ai" in current_url and "/sign-in" not in current_url and "/sign-up" not in current_url:
            return "already_success"

        for selector in password_selectors:
            try:
                if page.locator(selector).first.is_visible(timeout=500):
                    return "password"
            except Exception:
                continue

        body_text = get_body_text(page).lower()
        if any(keyword in body_text for keyword in missing_account_keywords):
            return "missing_account"
        if any(keyword in body_text for keyword in email_code_keywords):
            return "email_code"

        time.sleep(1)

    return "unknown"


def wait_for_login_success(page, context, timeout_seconds):
    fail_keywords = (
        "incorrect",
        "invalid",
        "wrong password",
        "couldn't sign you in",
        "could not sign you in",
        "try again",
    )
    code_keywords = (
        "verification code",
        "verify your email",
        "check your email",
        "enter the code",
        "email code",
    )

    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        current_url = (page.url or "").lower()
        if (
            "app.flora.ai" in current_url
            and "/sign-in" not in current_url
            and "/sign-up" not in current_url
            and not auth_inputs_visible(page)
        ):
            return True

        body_text = get_body_text(page).lower()
        if any(keyword in body_text for keyword in fail_keywords):
            print("[ERROR] Flora returned a login failure message.", flush=True)
            return False
        if any(keyword in body_text for keyword in code_keywords):
            print("[ERROR] Flora requires an email verification code or magic link.", flush=True)
            return False

        if has_flora_session_cookie(context) and not auth_inputs_visible(page):
            return True

        time.sleep(2)

    return False


def save_screenshot(page, screenshot_dir, name):
    if not screenshot_dir:
        return
    screenshot_dir.mkdir(parents=True, exist_ok=True)
    path = screenshot_dir / f"{name}.png"
    try:
        page.screenshot(path=str(path), full_page=True)
        print(f"[OK] screenshot: {path}", flush=True)
    except Exception as exc:
        print(f"[WARN] screenshot failed: {exc}", flush=True)


def run_single_flora_flow(args, email, password, screenshot_root=None):
    if not email or "@" not in email:
        raise ValueError("Missing Flora login email.")
    if not password:
        raise ValueError("Missing Flora login password.")

    state_path = Path(args.storage_state or default_state_path(email))
    if screenshot_root:
        screenshot_dir = Path(screenshot_root) / email.replace("@", "_at_").replace(".", "_")
    elif args.no_screenshots:
        screenshot_dir = None
    else:
        screenshot_dir = Path(args.screenshot_dir or Path("screenshots_usa") / f"flora_login_{now_slug()}")
    state_path.parent.mkdir(parents=True, exist_ok=True)
    if screenshot_dir:
        screenshot_dir.mkdir(parents=True, exist_ok=True)

    print(f"[INFO] Flora login email: {email}", flush=True)
    print(f"[INFO] Login URL: {FLORA_LOGIN_URL}", flush=True)
    print(f"[INFO] Storage state path: {state_path}", flush=True)

    with sync_playwright() as p:
        browser = None
        context = None
        detached_process = None
        page = None

        try:
            browser, context, page, detached_process, _profile_dir = launch_playwright_browser(p, args, email)
            if args.microsoft_login:
                success, final_page = run_microsoft_signin_from_main(
                    page,
                    context,
                    email,
                    password,
                    args,
                    screenshot_dir,
                )
                if success:
                    context.storage_state(path=str(state_path))
                    save_screenshot(final_page, screenshot_dir, "03_login_success")
                    print("[OK] Flora storage state saved after Microsoft login.", flush=True)
                    return True
                return False

            if args.register_only:
                success, final_page = run_microsoft_signup(
                    page,
                    context,
                    email,
                    password,
                    args,
                    screenshot_dir,
                )
                if success:
                    context.storage_state(path=str(state_path))
                    save_screenshot(final_page, screenshot_dir, "03_login_success")
                    print("[OK] Flora storage state saved after registration.", flush=True)
                    return True
                return False

            goto_with_retry(page, FLORA_LOGIN_URL, args.timeout * 1000, "Flora email sign-in")
            page.wait_for_selector("input[type='email'], input[placeholder='Enter your email']", timeout=args.timeout * 1000)
            save_screenshot(page, screenshot_dir, "01_email_page_loaded")

            if not fill_first(
                page,
                [
                    "input[placeholder='Enter your email']",
                    "input[type='email']",
                    "input[name='identifier']",
                    "input[autocomplete='email']",
                ],
                email,
                "email",
            ):
                save_screenshot(page, screenshot_dir, "error_email_input")
                return False

            if not click_first(
                page,
                [
                    "button:has-text('Continue with email')",
                    "button[type='submit']",
                    "button:has-text('Continue')",
                ],
                "Continue with email",
            ):
                save_screenshot(page, screenshot_dir, "error_email_continue")
                return False

            next_step = wait_after_email_submit(page, args.timeout)
            if next_step == "missing_account":
                save_screenshot(page, screenshot_dir, "error_missing_account")
                if args.auto_register:
                    print("[INFO] Flora reports no account; switching to Microsoft registration.", flush=True)
                    success, final_page = run_microsoft_signup(
                        page,
                        context,
                        email,
                        password,
                        args,
                        screenshot_dir,
                    )
                    if success:
                        context.storage_state(path=str(state_path))
                        save_screenshot(final_page, screenshot_dir, "03_login_success")
                        print("[OK] Flora storage state saved after registration.", flush=True)
                        return True
                    return False
                print("[ERROR] Flora reports no account for this email.", flush=True)
                return False
            if next_step == "email_code":
                save_screenshot(page, screenshot_dir, "error_email_code_required")
                print("[ERROR] Flora asks for email verification; password-only login cannot finish.", flush=True)
                return False
            if next_step == "unknown":
                save_screenshot(page, screenshot_dir, "error_unknown_after_email")
                print("[ERROR] Could not identify Flora's next login step after email submit.", flush=True)
                return False

            if next_step == "password":
                if not fill_first(
                    page,
                    [
                        "input[type='password']",
                        "input[name='password']",
                        "input[autocomplete='current-password']",
                        "input[placeholder*='Password']",
                        "input[placeholder*='password']",
                    ],
                    password,
                    "password",
                ):
                    save_screenshot(page, screenshot_dir, "error_password_input")
                    return False

                save_screenshot(page, screenshot_dir, "02_credentials_entered")
                if not click_first(
                    page,
                    [
                        "button[type='submit']",
                        "button:has-text('Continue')",
                        "button:has-text('Sign in')",
                        "button:has-text('Sign In')",
                    ],
                    "password submit",
                ):
                    save_screenshot(page, screenshot_dir, "error_password_submit")
                    return False

            success = wait_for_login_success(page, context, args.timeout)
            if not success:
                save_screenshot(page, screenshot_dir, "error_login_failed")
                print("[ERROR] Flora login did not reach the app page.", flush=True)
                return False

            try:
                goto_with_retry(page, FLORA_APP_URL, args.timeout * 1000, "Flora app")
            except PlaywrightTimeoutError:
                pass

            context.storage_state(path=str(state_path))
            save_screenshot(page, screenshot_dir, "03_login_success")
            print("[OK] Flora login completed.", flush=True)
            return True
        finally:
            if args.keep_open:
                print("[INFO] Keeping browser open. Press Ctrl+C to exit.", flush=True)
                try:
                    while True:
                        time.sleep(60)
                except KeyboardInterrupt:
                    pass
            try:
                if context:
                    context.close()
            except Exception:
                pass
            try:
                if browser:
                    browser.close()
            except Exception:
                pass
            if detached_process is not None and not args.keep_open:
                try:
                    detached_process.terminate()
                except Exception:
                    pass


def run_login(args):
    email = (args.email or os.environ.get("FLORA_EMAIL") or "").strip()
    password = args.password or os.environ.get("FLORA_PASSWORD") or ""
    if email or password:
        return run_single_flora_flow(args, email, password)

    pending_file = Path(args.account_file) if args.account_file else default_pending_file()
    used_file = Path(args.used_file) if args.used_file else default_used_file_for_pending(pending_file)
    if not pending_file.exists():
        raise FileNotFoundError(f"未找到待登录账号文件: {pending_file}")

    accounts = load_pending_accounts(pending_file, used_file, limit=args.count)
    if not accounts:
        print(f"[ERROR] 待登录账号文件没有可用账号: {pending_file}", flush=True)
        return False

    screenshot_root = None if args.no_screenshots else Path(args.screenshot_dir or Path("screenshots_usa") / f"flora_login_batch_{now_slug()}")
    print(f"[INFO] pending file: {pending_file}", flush=True)
    print(f"[INFO] used file: {used_file}", flush=True)
    print(f"[INFO] loaded accounts: {len(accounts)}", flush=True)

    success_count = 0
    fail_count = 0
    for index, account in enumerate(accounts, 1):
        print("=" * 70, flush=True)
        print(f"[INFO] account {index}/{len(accounts)}: {account['email']}", flush=True)
        account_args = argparse.Namespace(**vars(args))
        account_args.storage_state = None
        ok = run_single_flora_flow(
            account_args,
            account["email"],
            account["password"],
            screenshot_root=screenshot_root,
        )
        if ok:
            success_count += 1
            mark_account_used(account, pending_file, used_file)
            print(f"[OK] moved account to used file: {account['email']}", flush=True)
        else:
            fail_count += 1
            print(f"[WARN] account login/register failed, kept in pending: {account['email']}", flush=True)

    print("=" * 70, flush=True)
    print(f"[INFO] batch finished, success={success_count}, fail={fail_count}", flush=True)
    return success_count > 0


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Automate Flora email/password login.")
    parser.add_argument("--email", default=None, help="Flora account email. Defaults to FLORA_EMAIL.")
    parser.add_argument("--password", default=None, help="Flora account password. Defaults to FLORA_PASSWORD.")
    parser.add_argument("--count", type=int, default=1, help="How many accounts to process from the account file when --email is not provided.")
    parser.add_argument("--account-file", default=None, help="Pending account file. Defaults to registered_accounts_usa/accounts_pending.txt when present.")
    parser.add_argument("--used-file", default=None, help="Used-account output file. Defaults next to the pending account file.")
    parser.add_argument("--storage-state", default=None, help="Path to save Playwright storage state JSON.")
    parser.add_argument("--screenshot-dir", default=None, help="Directory for step screenshots.")
    parser.add_argument("--no-screenshots", action="store_true", help="Do not save step screenshots.")
    parser.add_argument("--timeout", type=int, default=60, help="Timeout in seconds for each major wait.")
    parser.add_argument("--headless", action="store_true", help="Run browser in headless mode.")
    parser.add_argument("--no-detached-cdp", action="store_true", help="Use Playwright-managed Chromium instead of a detached visible CDP browser.")
    parser.add_argument("--chromium-path", default=None, help="Optional Chrome/Chromium executable path for the detached visible CDP browser.")
    parser.add_argument("--incognito", action="store_true", help="Open the visible detached Chrome window in incognito mode with an isolated temporary profile.")
    parser.add_argument("--keep-open", action="store_true", help="Keep the browser open after the run.")
    parser.add_argument("--proxy", default=None, help="Optional proxy server, e.g. http://host:port.")
    parser.add_argument("--microsoft-login", action="store_true", help="Open https://app.flora.ai/ and log in through the documented Microsoft flow.")
    parser.add_argument("--auto-register", action="store_true", help="If Flora email login says the account does not exist, register through Microsoft OAuth.")
    parser.add_argument("--register-only", action="store_true", help="Skip Flora email login and register/login through Microsoft OAuth directly.")
    parser.add_argument("--direct-signup", action="store_true", help="Open Flora's sign-up route directly instead of following the marketing-page Get started for free step.")
    args = parser.parse_args(argv)
    if args.count < 1:
        parser.error("--count must be >= 1")
    if args.timeout < 1:
        parser.error("--timeout must be >= 1")
    return args


def main(argv=None):
    args = parse_args(argv or sys.argv[1:])
    try:
        return 0 if run_login(args) else 1
    except Exception as exc:
        print(f"[ERROR] {exc}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
