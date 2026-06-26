# -*- coding: utf-8 -*-
"""
即梦国际版自动注册脚本 - Playwright版本（Seedance 2.0 美区专用版）
功能：使用美区页面注册，获取有积分的账号
版本：6.0 - Seedance 2.0
更新内容：
  - 版本更名为Seedance 2.0
  - 临时邮箱只保留用户导入的 Outlook 邮箱池
  - 密码按规则随机生成
  - 邮箱按线程独立生成
"""

# 临时邮箱提供商配置
TEMP_EMAIL_PROVIDERS = [
    {
        'name': 'wryx.cc',
        'provider_type': 'wryx_outlook',
        'enabled': True,
        'buy_api_base_url': 'http://api.shankeyun.com',
        'buy_api_base_url_config': 'wryx_buy_api_base_url',
        'buy_api_base_url_envs': ['WRYX_BUY_API_BASE_URL', 'SHANKEYUN_API_BASE_URL'],
        'mail_api_base_url': 'https://oauth2.wryx.cc',
        'mail_api_base_url_config': 'wryx_mail_api_base_url',
        'mail_api_base_url_envs': ['WRYX_MAIL_API_BASE_URL'],
        'ms_token_url': 'https://login.microsoftonline.com/consumers/oauth2/v2.0/token',
        'ms_token_url_config': 'wryx_ms_token_url',
        'ms_token_url_envs': ['WRYX_MS_TOKEN_URL'],
        'graph_api_base_url': 'https://graph.microsoft.com/v1.0',
        'graph_api_base_url_config': 'wryx_graph_api_base_url',
        'graph_api_base_url_envs': ['WRYX_GRAPH_API_BASE_URL'],
        'graph_token_scope': 'none',
        'graph_token_scope_config': 'wryx_graph_token_scope',
        'graph_token_scope_envs': ['WRYX_GRAPH_TOKEN_SCOPE'],
        'card_config': 'wryx_card',
        'card_envs': ['WRYX_CARD', 'SHANKEYUN_CARD'],
        'account_type': 'outlook',
        'poll_attempts': 10,
        'poll_interval_seconds': 5,
        'mailboxes': ['All', 'INBOX', 'Junk'],
    }
]

DEFAULT_EMAIL_PROVIDER_WEIGHTS = {
    'wryx.cc': 1,
}

EMAIL_PROVIDER_WEIGHT_ALIASES = {
    'wryx': 'wryx.cc',
    'wryx.cc': 'wryx.cc',
    'shankeyun': 'wryx.cc',
    'outlook': 'wryx.cc',
    'outlook邮箱': 'wryx.cc',
    'outlook mail': 'wryx.cc',
    'outlook邮箱池': 'wryx.cc',
}

import asyncio
import base64
import ctypes
import csv
import html
import time
import random
import logging
import os
import re
import sys
import string
import urllib.request
import urllib.parse
import urllib.error
import json
from pathlib import Path
import hashlib
import locale
import builtins
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from playwright.async_api import async_playwright
from concurrent.futures import (
    ThreadPoolExecutor,
    CancelledError as FutureCancelledError,
    FIRST_COMPLETED,
    wait,
)
import threading
import subprocess
import shutil
import uuid
from ctypes import wintypes
from machine_code import (
    format_machine_code as shared_format_machine_code,
    get_machine_code_record as shared_get_machine_code_record,
    normalize_machine_code as shared_normalize_machine_code,
)
from license_client import (
    DEFAULT_LICENSE_SERVER_URL,
    OnlineLicenseClient,
    OnlineLicenseError,
    normalize_license_display,
)
from profile_cleanup import DEFAULT_PROFILE_MAX_AGE_SECONDS, cleanup_stale_profile_dirs
from runtime_flags import is_nolicense_mode

def get_application_base_dir():
    """获取程序运行目录。打包后使用 exe 所在目录，源码运行时使用脚本目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP_BASE_DIR = get_application_base_dir()
RESOURCE_BASE_DIR = Path(getattr(sys, "_MEIPASS", APP_BASE_DIR))
BROWSER_CONFIG_FILE = str(APP_BASE_DIR / "browser_config.json")
LOG_FILE_PATH = str(APP_BASE_DIR / "dreamina_register_usa.log")
SCREENSHOT_DIR = str(APP_BASE_DIR / "screenshots_usa")
ACCOUNTS_DIR_PATH = APP_BASE_DIR / "registered_accounts_usa"
ACCOUNTS_ALL_FILE_PATH = ACCOUNTS_DIR_PATH / "accounts_all.txt"
REGISTERED_ACCOUNTS_FILE_PATH = ACCOUNTS_DIR_PATH / "accounts_registered.txt"
PENDING_ACCOUNTS_FILE_PATH = ACCOUNTS_DIR_PATH / "accounts_pending.txt"
USED_ACCOUNTS_FILE_PATH = ACCOUNTS_DIR_PATH / "accounts_used.txt"
USER_MAIL_FILE_PATH = ACCOUNTS_DIR_PATH / "user_mail.txt"
MAIL_USED_FILE_PATH = ACCOUNTS_DIR_PATH / "mail_used.txt"
MAIL_FAILED_FILE_PATH = ACCOUNTS_DIR_PATH / "mail_failed.txt"
LOGIN_STATE_DIR = APP_BASE_DIR / "login_states"
LOGIN_BROWSER_PROFILES_DIR = APP_BASE_DIR / "login_browser_profiles"
LOGIN_BROWSER_PROFILE_MAX_AGE_SECONDS = DEFAULT_PROFILE_MAX_AGE_SECONDS
FLORA_APP_URL = "https://app.flora.ai/projects"
FLORA_LOGIN_URL = "https://app.flora.ai/sign-in?redirect_url=https%3A%2F%2Fapp.flora.ai%2Fprojects"
AUTO_LOGIN_EXTENSION_FOLDER_NAME = "国际即梦无水印下载插件_开发者版"
AUTO_LOGIN_EXTENSION_RUNTIME_DIR = APP_BASE_DIR / "runtime_extensions" / "dreamina_downloader_dev"
BUNDLED_PLAYWRIGHT_BROWSERS_DIR = APP_BASE_DIR / "browsers"
_LOGIN_BROWSER_PROFILE_CLEANUP_DONE = False
_LOGIN_BROWSER_PROFILE_CLEANUP_LOCK = threading.Lock()


def cleanup_stale_login_browser_profiles():
    return cleanup_stale_profile_dirs(
        LOGIN_BROWSER_PROFILES_DIR,
        max_age_seconds=LOGIN_BROWSER_PROFILE_MAX_AGE_SECONDS,
        logger=globals().get("logger"),
    )


def cleanup_stale_login_browser_profiles_once():
    global _LOGIN_BROWSER_PROFILE_CLEANUP_DONE
    with _LOGIN_BROWSER_PROFILE_CLEANUP_LOCK:
        if _LOGIN_BROWSER_PROFILE_CLEANUP_DONE:
            return None
        _LOGIN_BROWSER_PROFILE_CLEANUP_DONE = True
    return cleanup_stale_login_browser_profiles()


def resolve_auto_login_extension_dir():
    """Resolve the unpacked Chrome extension directory for auto-login display mode."""
    seen = set()
    candidates = []

    if RESOURCE_BASE_DIR:
        candidates.append(Path(RESOURCE_BASE_DIR) / AUTO_LOGIN_EXTENSION_FOLDER_NAME)
    candidates.append(APP_BASE_DIR / AUTO_LOGIN_EXTENSION_FOLDER_NAME)

    for candidate in candidates:
        normalized = str(candidate.resolve()) if candidate.exists() else str(candidate)
        if normalized in seen:
            continue
        seen.add(normalized)
        if candidate.is_dir() and (candidate / "manifest.json").exists():
            return candidate.resolve()
    return None


def prepare_auto_login_extension_runtime_dir():
    """Copy the extension to an ASCII-only runtime path for Chromium loading."""
    source_dir = resolve_auto_login_extension_dir()
    if source_dir is None:
        return None

    runtime_dir = AUTO_LOGIN_EXTENSION_RUNTIME_DIR
    runtime_dir.parent.mkdir(parents=True, exist_ok=True)

    try:
        source_manifest = source_dir / "manifest.json"
        runtime_manifest = runtime_dir / "manifest.json"
        should_refresh = True
        if runtime_manifest.exists():
            try:
                should_refresh = source_manifest.read_bytes() != runtime_manifest.read_bytes()
            except Exception:
                should_refresh = True

        if should_refresh:
            if runtime_dir.exists():
                shutil.rmtree(runtime_dir, ignore_errors=True)
            shutil.copytree(source_dir, runtime_dir)
    except Exception:
        return None

    if runtime_dir.is_dir() and (runtime_dir / "manifest.json").exists():
        return runtime_dir.resolve()
    return None


def resolve_extension_compatible_chromium_path(playwright=None, include_system_chrome=True):
    """Resolve a Chrome/Chromium executable path that supports unpacked extensions."""
    candidates = []
    seen = set()

    def add_candidate(path_value):
        if not path_value:
            return
        try:
            path_obj = Path(path_value)
        except Exception:
            return
        normalized = os.path.normcase(str(path_obj))
        if normalized in seen:
            return
        seen.add(normalized)
        candidates.append(path_obj)

    def add_chromium_root(root_value):
        if not root_value:
            return
        try:
            root_dir = Path(root_value)
        except Exception:
            return
        if not str(root_dir):
            return

        add_candidate(root_dir / "chromium" / "chrome-win64" / "chrome.exe")
        add_candidate(root_dir / "chromium" / "chrome-win" / "chrome.exe")

        local_browsers_dir = root_dir / ".local-browsers"
        if local_browsers_dir.exists():
            add_chromium_root(local_browsers_dir)

        try:
            browser_dirs = sorted(root_dir.glob("chromium-*"), reverse=True)
        except Exception:
            browser_dirs = []
        for browser_dir in browser_dirs:
            add_candidate(browser_dir / "chrome-win64" / "chrome.exe")
            add_candidate(browser_dir / "chrome-win" / "chrome.exe")

    if include_system_chrome:
        add_candidate(os.environ.get("SEEDANCE_CHROMIUM_PATH"))
    add_chromium_root(APP_BASE_DIR / "browsers")
    if RESOURCE_BASE_DIR != APP_BASE_DIR:
        add_chromium_root(RESOURCE_BASE_DIR / "browsers")
    add_chromium_root(APP_BASE_DIR / "playwright" / "driver" / "package" / ".local-browsers")
    if RESOURCE_BASE_DIR != APP_BASE_DIR:
        add_chromium_root(RESOURCE_BASE_DIR / "playwright" / "driver" / "package" / ".local-browsers")
    if include_system_chrome:
        add_candidate(globals().get("CHROME_PATH"))

    requested_revision = None
    if playwright is not None:
        playwright_path = getattr(playwright.chromium, "executable_path", None)
        add_candidate(playwright_path)
        if playwright_path:
            match = re.search(r"chromium-(\d+)", str(playwright_path))
            if match:
                requested_revision = match.group(1)

    playwright_browsers_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if playwright_browsers_path:
        add_chromium_root(Path(playwright_browsers_path).expanduser())

    local_app_data = Path(os.environ.get("LOCALAPPDATA", ""))
    if local_app_data:
        ms_playwright_dir = local_app_data / "ms-playwright"
        if requested_revision:
            add_candidate(ms_playwright_dir / f"chromium-{requested_revision}" / "chrome-win64" / "chrome.exe")
            add_candidate(ms_playwright_dir / f"chromium-{requested_revision}" / "chrome-win" / "chrome.exe")
        add_chromium_root(ms_playwright_dir)

    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_file():
                return str(candidate.resolve())
        except Exception:
            continue
    return None


def write_chromium_no_password_prompt_prefs(profile_dir):
    """Disable Chromium password-save prompts for a fresh user-data-dir profile."""
    try:
        preferences_path = Path(profile_dir) / "Default" / "Preferences"
        preferences_path.parent.mkdir(parents=True, exist_ok=True)
        preferences = {}
        if preferences_path.exists():
            try:
                preferences = json.loads(preferences_path.read_text(encoding="utf-8"))
            except Exception:
                preferences = {}
        if not isinstance(preferences, dict):
            preferences = {}

        preferences["credentials_enable_service"] = False
        preferences["credentials_enable_autosignin"] = False
        profile_prefs = preferences.setdefault("profile", {})
        if isinstance(profile_prefs, dict):
            profile_prefs["password_manager_enabled"] = False
            profile_prefs["password_manager_leak_detection"] = False
        autofill_prefs = preferences.setdefault("autofill", {})
        if isinstance(autofill_prefs, dict):
            autofill_prefs["profile_enabled"] = False
            autofill_prefs["credit_card_enabled"] = False

        preferences_path.write_text(
            json.dumps(preferences, ensure_ascii=True, separators=(",", ":")),
            encoding="utf-8",
        )
        return True
    except Exception:
        return False


def _sanitize_console_text(value, stream=None):
    """将控制台不支持的字符替换掉，避免 Windows 终端编码异常。"""
    text = str(value)
    target_stream = stream if stream is not None else sys.stdout
    encoding = (
        getattr(target_stream, "encoding", None)
        or locale.getpreferredencoding(False)
        or "utf-8"
    )

    try:
        text.encode(encoding)
        return text
    except Exception:
        try:
            return text.encode(encoding, errors="replace").decode(encoding, errors="replace")
        except Exception:
            return text.encode("ascii", errors="replace").decode("ascii")


def safe_print(*args, **kwargs):
    """安全输出到控制台，避免 emoji 等字符触发编码异常。"""
    target_stream = kwargs.get("file") or sys.stdout
    kwargs["sep"] = _sanitize_console_text(kwargs.get("sep", " "), target_stream)
    kwargs["end"] = _sanitize_console_text(kwargs.get("end", "\n"), target_stream)
    safe_args = [_sanitize_console_text(arg, target_stream) for arg in args]
    return builtins.print(*safe_args, **kwargs)


class SafeConsoleStreamHandler(logging.StreamHandler):
    """对控制台输出做编码兜底，防止日志写入 stderr 时崩溃。"""

    def emit(self, record):
        try:
            msg = self.format(record)
            stream = self.stream
            stream.write(_sanitize_console_text(msg, stream) + _sanitize_console_text(self.terminator, stream))
            self.flush()
        except RecursionError:
            raise
        except Exception:
            self.handleError(record)


print = safe_print


def get_free_tcp_port():
    """获取一个空闲的本地调试端口。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        return sock.getsockname()[1]


def wait_for_cdp_endpoint(port, timeout=20):
    """等待 Chrome 远程调试端口可用。"""
    end_time = time.time() + timeout
    target_url = f"http://127.0.0.1:{port}/json/version"
    while time.time() < end_time:
        try:
            with urllib.request.urlopen(target_url, timeout=2) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False

def get_ip_country():
    """获取当前IP和所属国家"""
    try:
        req = urllib.request.Request(
            'http://ip-api.com/json/?fields=country',
            headers={'User-Agent': 'Mozilla/5.0'}
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode('utf-8'))
            country = data.get('country', '')
            if country:
                logger.info(f"当前IP国家: {country}")
            return country
    except Exception as e:
        logger.warning(f"获取IP国家失败: {e}")
        return ""

def _is_valid_browser_executable(path):
    """Return True when path points to a usable browser executable."""
    try:
        if not path:
            return False
        if not os.path.exists(path) or not os.path.isfile(path):
            return False
        if not str(path).lower().endswith(".exe"):
            return False
        return os.path.getsize(path) > 1024 * 1024
    except Exception:
        return False


def find_chrome_browser():
    """自动检测本地Chrome浏览器路径"""
    chrome_paths = [
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"D:\Program Files\Google\Chrome\Application\chrome.exe",
        r"D:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]

    for path in chrome_paths:
        try:
            if _is_valid_browser_executable(path):
                file_size = os.path.getsize(path)
                print(f"✓✓✓ 找到本地Chrome浏览器: {path} (文件大小: {file_size / 1024 / 1024:.1f}MB)")
                return path
            if os.path.exists(path) and os.path.isfile(path):
                print(f"⚠️ 找到疑似Chrome但文件太小或格式无效: {path}")
        except Exception as e:
            print(f"⚠️ 检查路径 {path} 时出错: {e}")
            continue

    try:
        result = subprocess.run(
            ["where", "chrome"],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            chrome_path = result.stdout.strip().split('\n')[0]
            try:
                if _is_valid_browser_executable(chrome_path):
                    print(f"✓✓✓ 通过命令找到本地Chrome浏览器: {chrome_path}")
                    return chrome_path
            except Exception as e:
                print(f"⚠️ 检查命令路径 {chrome_path} 时出错: {e}")
    except Exception as e:
        print(f"⚠️ 通过命令查找Chrome失败: {e}")

    return None


def find_edge_browser():
    """自动检测本地 Microsoft Edge 浏览器路径。"""
    edge_paths = [
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"D:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"D:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    ]

    for path in edge_paths:
        try:
            if _is_valid_browser_executable(path):
                file_size = os.path.getsize(path)
                print(f"✓✓✓ 找到本地Edge浏览器: {path} (文件大小: {file_size / 1024 / 1024:.1f}MB)")
                return path
            if os.path.exists(path) and os.path.isfile(path):
                print(f"⚠️ 找到疑似Edge但文件太小或格式无效: {path}")
        except Exception as e:
            print(f"⚠️ 检查路径 {path} 时出错: {e}")
            continue

    try:
        result = subprocess.run(
            ["where", "msedge"],
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0:
            edge_path = result.stdout.strip().split('\n')[0]
            try:
                if _is_valid_browser_executable(edge_path):
                    print(f"✓✓✓ 通过命令找到本地Edge浏览器: {edge_path}")
                    return edge_path
            except Exception as e:
                print(f"⚠️ 检查命令路径 {edge_path} 时出错: {e}")
    except Exception as e:
        print(f"⚠️ 通过命令查找Edge失败: {e}")

    return None


def resolve_configured_browser_path(config=None):
    """Resolve browser_choice/browser_path to an executable path and display name."""
    config = config if isinstance(config, dict) else load_browser_config()
    browser_choice = str(config.get("browser_choice") or "").strip().lower()
    saved_path = str(config.get("browser_path") or "").strip().strip('"')

    if is_roxy_browser_choice(config):
        return None, "Roxy Browser"

    if browser_choice in {"edge", "msedge", "microsoft_edge", "microsoft edge"}:
        if _is_valid_browser_executable(saved_path):
            return str(Path(saved_path).resolve()), "Microsoft Edge"
        edge_auto = find_edge_browser()
        return edge_auto, "Microsoft Edge"

    if browser_choice == "chrome":
        if _is_valid_browser_executable(saved_path):
            return str(Path(saved_path).resolve()), "本地Chrome"
        chrome_auto = find_chrome_browser()
        return chrome_auto, "本地Chrome"

    if browser_choice and browser_choice != "chromium" and _is_valid_browser_executable(saved_path):
        return str(Path(saved_path).resolve()), "自定义浏览器"

    return None, "Playwright内置Chromium"


def is_edge_browser_path(browser_path=None, browser_name=None):
    """Return True when the configured Chromium-family browser is Microsoft Edge."""
    name_text = str(browser_name or "").strip().lower()
    path_text = str(browser_path or "").strip().lower()
    return "edge" in name_text or Path(path_text).name == "msedge.exe"


def build_private_browser_args(browser_path=None, browser_name=None):
    """Return browser-specific private browsing arguments."""
    if is_edge_browser_path(browser_path, browser_name):
        return ["--inprivate"]
    return []


def select_preferred_sessionid_cookie_value(cookies):
    """Pick sessionid from CDP cookies, preferring the shared .capcut.com domain."""
    session_cookies = [
        cookie for cookie in (cookies or [])
        if cookie.get("name") == "sessionid" and cookie.get("value")
    ]
    if not session_cookies:
        return None

    for cookie in session_cookies:
        if cookie.get("domain") == ".capcut.com":
            return str(cookie.get("value") or "")

    return str(session_cookies[0].get("value") or "")


def format_registration_cookie_result_line(email, password, sessionid=None):
    """Format the lightweight registration result as email----password----sessionid."""
    sessionid_str = str(sessionid or "").strip()
    return "----".join([str(email or ""), str(password or ""), sessionid_str])


def registration_continue_fixed_delay_seconds():
    """Return the fixed post-password delay before clicking Continue."""
    low, high = REGISTRATION_CONTINUE_CLICK_DELAY_SECONDS
    return random.uniform(float(low), float(high))


def get_registration_sign_in_entry_selectors():
    """Return selectors for the logged-out Sign in entry on Dreamina home."""
    return list(REGISTRATION_SIGN_IN_ENTRY_SELECTORS)

def load_browser_config():
    """加载保存的浏览器配置"""
    try:
        if os.path.exists(BROWSER_CONFIG_FILE):
            with open(BROWSER_CONFIG_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except:
        pass
    return {}

def save_browser_config(config, silent=False):
    """保存浏览器配置"""
    try:
        with open(BROWSER_CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, ensure_ascii=False, indent=2)
        if not silent:
            print(f"✓✓✓ 浏览器配置已保存")
    except Exception as e:
        if not silent:
            print(f"⚠️ 保存浏览器配置失败: {e}")


def resolve_bundled_chromium_executable_path():
    """Return the packaged Chromium chrome.exe path when available."""
    browser_roots = [BUNDLED_PLAYWRIGHT_BROWSERS_DIR]
    resource_browsers_dir = RESOURCE_BASE_DIR / "browsers"
    if resource_browsers_dir not in browser_roots:
        browser_roots.append(resource_browsers_dir)

    candidates = []
    for browsers_dir in browser_roots:
        candidates.extend(
            [
                browsers_dir / "chromium" / "chrome-win64" / "chrome.exe",
                browsers_dir / "chromium" / "chrome-win" / "chrome.exe",
            ]
        )

        try:
            chromium_dirs = sorted(browsers_dir.glob("chromium-*"), reverse=True)
        except Exception:
            chromium_dirs = []

        for browser_dir in chromium_dirs:
            candidates.append(browser_dir / "chrome-win64" / "chrome.exe")
            candidates.append(browser_dir / "chrome-win" / "chrome.exe")

    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_file():
                return str(candidate.resolve())
        except Exception:
            continue
    return None


def _config_list(value):
    """把配置里的列表、逗号字符串统一转成去重后的字符串列表。"""
    if value is None:
        return []
    if isinstance(value, str):
        raw_items = re.split(r"[,，;；|/]+", value)
    elif isinstance(value, (list, tuple, set)):
        raw_items = value
    else:
        raw_items = [value]

    items = []
    seen = set()
    for item in raw_items:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        items.append(text)
    return items


ROXY_BROWSER_CHOICES = {"roxy", "roxy_browser", "roxybrowser", "roxy browser"}
ROXY_BROWSER_DISPLAY_NAME = "Roxy Browser"
DEFAULT_ROXY_WINDOW_NAMES = ["LOR-1", "LOR-2", "LOR-3"]
DEFAULT_ROXY_API_HOST = "http://127.0.0.1:50000"
DEFAULT_ROXY_TIMEOUT_SECONDS = 30.0
ROXY_OPEN_BROWSER_LOCK = threading.RLock()


class RoxyApiError(RuntimeError):
    """Raised when the local Roxy OpenAPI call fails."""


@dataclass(frozen=True)
class RoxyWindowSpec:
    workspace_id: int
    dir_id: str
    window_name: str = ""


@dataclass(frozen=True)
class RoxyWindowLease:
    workspace_id: int
    dir_id: str
    window_name: str
    client: object
    force_open: bool = True
    keep_open_after_task: bool = True

    def to_spec(self):
        return RoxyWindowSpec(
            workspace_id=self.workspace_id,
            dir_id=self.dir_id,
            window_name=self.window_name,
        )


class RoxyOpenApiClient:
    def __init__(self, api_host, api_key, timeout_seconds=DEFAULT_ROXY_TIMEOUT_SECONDS, opener=None):
        self.api_host = str(api_host or DEFAULT_ROXY_API_HOST).strip().rstrip("/")
        self.api_key = str(api_key or "").strip()
        self.timeout_seconds = float(timeout_seconds or DEFAULT_ROXY_TIMEOUT_SECONDS)
        self.opener = opener or urllib.request.urlopen
        if not self.api_key:
            raise RoxyApiError("Roxy API Key 为空，请设置 ROXY_API_KEY 或 browser_config.json 的 roxy_api_key")

    def request(self, path, method="GET", body=None):
        path_text = str(path or "").strip()
        if not path_text.startswith("/"):
            path_text = "/" + path_text
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.api_host + path_text,
            data=data,
            method=method,
            headers={
                "Content-Type": "application/json",
                "token": self.api_key,
            },
        )
        try:
            with self.opener(request, timeout=self.timeout_seconds) as response:
                raw_body = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            try:
                error_body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                error_body = ""
            raise RoxyApiError(f"Roxy API HTTP {exc.code}: {error_body or exc.reason}") from exc
        except Exception as exc:
            raise RoxyApiError(f"Roxy API 请求失败: {exc}") from exc

        try:
            payload = json.loads(raw_body or "{}")
        except Exception as exc:
            raise RoxyApiError(f"Roxy API 返回不是 JSON: {raw_body[:200]}") from exc
        if not isinstance(payload, dict):
            raise RoxyApiError("Roxy API 返回格式无效")
        if payload.get("code", 0) != 0:
            raise RoxyApiError(str(payload.get("msg") or payload.get("message") or payload))
        return payload.get("data")

    def list_workspaces(self, page_index=1, page_size=100):
        query = urllib.parse.urlencode({
            "page_index": int(page_index),
            "page_size": int(page_size),
        })
        return self.request(f"/browser/workspace?{query}", method="GET")

    def list_browsers(self, workspace_id, window_name="", page_index=1, page_size=100):
        params = {
            "workspaceId": int(workspace_id),
            "page_index": int(page_index),
            "page_size": int(page_size),
        }
        if window_name:
            params["windowName"] = str(window_name)
        query = urllib.parse.urlencode(params)
        return self.request(f"/browser/list_v3?{query}", method="GET")

    def get_connection_info(self, dir_ids=None):
        ids = _config_list(dir_ids)
        if ids:
            query = urllib.parse.urlencode({"dirIds": ",".join(ids)})
            return self.request(f"/browser/connection_info?{query}", method="GET")
        return self.request("/browser/connection_info", method="GET")

    def open_browser(self, workspace_id, dir_id, force_open=True, args=None):
        body = {
            "workspaceId": int(workspace_id),
            "dirId": str(dir_id),
            "forceOpen": bool(force_open),
        }
        if args:
            body["args"] = list(args)
        with ROXY_OPEN_BROWSER_LOCK:
            return self.request("/browser/open", method="POST", body=body)


class RoxyWindowPool:
    def __init__(self, client, windows, force_open=True, keep_open_after_task=True):
        self.client = client
        self.force_open = bool(force_open)
        self.keep_open_after_task = bool(keep_open_after_task)
        self._windows = list(windows or [])
        if not self._windows:
            raise ValueError("Roxy 窗口池为空")
        self._available = list(self._windows)
        self._leased_dir_ids = set()
        self._condition = threading.Condition(threading.RLock())

    @property
    def window_count(self):
        return len(self._windows)

    @property
    def window_names(self):
        return [window.window_name or window.dir_id for window in self._windows]

    def acquire(self, thread_id=None, timeout=None):
        deadline = None
        if timeout is not None:
            deadline = time.time() + float(timeout)
        with self._condition:
            while not self._available:
                if deadline is not None:
                    remaining = deadline - time.time()
                    if remaining <= 0:
                        raise TimeoutError("等待 Roxy 空闲窗口超时")
                    self._condition.wait(min(0.3, remaining))
                else:
                    self._condition.wait(0.3)
                if "is_stop_requested" in globals() and is_stop_requested():
                    raise RuntimeError("任务已停止，取消等待 Roxy 窗口")

            spec = self._available.pop(0)
            self._leased_dir_ids.add(spec.dir_id)
            return RoxyWindowLease(
                workspace_id=spec.workspace_id,
                dir_id=spec.dir_id,
                window_name=spec.window_name,
                client=self.client,
                force_open=self.force_open,
                keep_open_after_task=self.keep_open_after_task,
            )

    def release(self, lease):
        if lease is None:
            return
        with self._condition:
            if lease.dir_id not in self._leased_dir_ids:
                return
            self._leased_dir_ids.remove(lease.dir_id)
            self._available.append(lease.to_spec())
            self._condition.notify()


CURRENT_ROXY_WINDOW_POOL = None
CURRENT_ROXY_WINDOW_POOL_LOCK = threading.RLock()


def is_roxy_browser_choice(config=None):
    config = config if isinstance(config, dict) else load_browser_config()
    return str(config.get("browser_choice") or "").strip().lower() in ROXY_BROWSER_CHOICES


def _coerce_roxy_timeout(value):
    try:
        timeout = float(value)
        if timeout > 0:
            return timeout
    except Exception:
        pass
    return DEFAULT_ROXY_TIMEOUT_SECONDS


def resolve_roxy_api_settings(config=None, environ=None):
    config = config if isinstance(config, dict) else load_browser_config()
    environ = environ if environ is not None else os.environ
    api_host = str(
        config.get("roxy_api_host")
        or environ.get("ROXY_API_HOST")
        or DEFAULT_ROXY_API_HOST
    ).strip().rstrip("/")
    api_key = str(config.get("roxy_api_key") or environ.get("ROXY_API_KEY") or "").strip()
    timeout_seconds = _coerce_roxy_timeout(
        environ.get("ROXY_TIMEOUT")
        or config.get("roxy_timeout_seconds")
        or DEFAULT_ROXY_TIMEOUT_SECONDS
    )
    return {
        "api_host": api_host or DEFAULT_ROXY_API_HOST,
        "api_key": api_key,
        "timeout_seconds": timeout_seconds,
    }


def _roxy_rows(data):
    if isinstance(data, dict):
        rows = data.get("rows")
        if isinstance(rows, list):
            return rows
        nested = data.get("data")
        if isinstance(nested, list):
            return nested
    if isinstance(data, list):
        return data
    return []


def _resolve_roxy_workspace_id(config, client):
    raw_workspace_id = config.get("roxy_workspace_id")
    if raw_workspace_id not in (None, ""):
        try:
            return int(raw_workspace_id)
        except Exception as exc:
            raise RoxyApiError(f"roxy_workspace_id 无效: {raw_workspace_id}") from exc

    rows = _roxy_rows(client.list_workspaces())
    if len(rows) == 1:
        return int(rows[0].get("id"))
    if not rows:
        raise RoxyApiError("Roxy 未返回任何 workspace，请确认 Roxy Browser 已运行且 API 已启用")

    workspace_text = ", ".join(
        f"{row.get('workspaceName') or row.get('name') or 'Unnamed'}(ID:{row.get('id')})"
        for row in rows
    )
    raise RoxyApiError(f"检测到多个 Roxy workspace，请在配置中填写 roxy_workspace_id。可用项: {workspace_text}")


def _normalize_roxy_window_identifier(value):
    return re.sub(r"\s+", "", str(value or "").strip()).lower()


def _roxy_window_identifier_values(row):
    values = []
    for key in ("windowName", "windowRemark", "dirId"):
        text = str(row.get(key) or "").strip()
        if text:
            values.append(text)

    sort_num = row.get("windowSortNum")
    if sort_num not in (None, ""):
        try:
            sort_int = int(sort_num)
            values.append(f"LOR-{sort_int}")
            values.append(str(sort_int))
        except Exception:
            values.append(f"LOR-{sort_num}")

    return values


def _find_roxy_browser_row(browser_rows, identifier):
    normalized_identifier = _normalize_roxy_window_identifier(identifier)
    matches = [
        row for row in browser_rows
        if normalized_identifier
        and any(
            _normalize_roxy_window_identifier(value) == normalized_identifier
            for value in _roxy_window_identifier_values(row)
        )
    ]
    return matches


def _resolve_roxy_window_specs(config, client):
    workspace_id = _resolve_roxy_workspace_id(config, client)
    window_names = _config_list(config.get("roxy_window_names"))
    dir_ids = _config_list(config.get("roxy_dir_ids"))
    if not window_names and not dir_ids:
        window_names = list(DEFAULT_ROXY_WINDOW_NAMES)
    if window_names:
        browser_rows = _roxy_rows(client.list_browsers(workspace_id, page_size=500))
        windows = []
        for window_name in window_names:
            exact_matches = _find_roxy_browser_row(browser_rows, window_name)
            if len(exact_matches) != 1:
                available_names = ", ".join(
                    str(row.get("windowName") or f"LOR-{row.get('windowSortNum')}" or row.get("dirId") or "Unnamed")
                    for row in browser_rows
                )
                raise RoxyApiError(
                    f"Roxy 窗口标识 {window_name!r} 匹配到 {len(exact_matches)} 个窗口，请检查配置；"
                    f"可用窗口: {available_names}"
                )
            row = exact_matches[0]
            dir_id = str(row.get("dirId") or "").strip()
            if not dir_id:
                raise RoxyApiError(f"Roxy 窗口 {window_name!r} 未返回 dirId")
            windows.append(RoxyWindowSpec(workspace_id=workspace_id, dir_id=dir_id, window_name=window_name))
        return windows

    if dir_ids:
        browser_rows = _roxy_rows(client.list_browsers(workspace_id, page_size=max(100, len(dir_ids))))
        name_by_dir = {
            str(row.get("dirId") or "").strip(): str(row.get("windowName") or "").strip()
            for row in browser_rows
        }
        return [
            RoxyWindowSpec(
                workspace_id=workspace_id,
                dir_id=dir_id,
                window_name=name_by_dir.get(dir_id, ""),
            )
            for dir_id in dir_ids
        ]

    raise RoxyApiError("Roxy 模式需要配置 roxy_window_names 或 roxy_dir_ids")


def create_roxy_window_pool_from_config(config=None, opener=None):
    config = config if isinstance(config, dict) else load_browser_config()
    settings = resolve_roxy_api_settings(config)
    client = RoxyOpenApiClient(
        settings["api_host"],
        settings["api_key"],
        timeout_seconds=settings["timeout_seconds"],
        opener=opener,
    )
    windows = _resolve_roxy_window_specs(config, client)
    return RoxyWindowPool(
        client=client,
        windows=windows,
        force_open=_coerce_bool(config.get("roxy_force_open"), True),
        keep_open_after_task=_coerce_bool(config.get("roxy_keep_open_after_task"), True),
    )


def set_current_roxy_window_pool(pool):
    global CURRENT_ROXY_WINDOW_POOL
    with CURRENT_ROXY_WINDOW_POOL_LOCK:
        CURRENT_ROXY_WINDOW_POOL = pool


def clear_current_roxy_window_pool(pool=None):
    global CURRENT_ROXY_WINDOW_POOL
    with CURRENT_ROXY_WINDOW_POOL_LOCK:
        if pool is None or CURRENT_ROXY_WINDOW_POOL is pool:
            CURRENT_ROXY_WINDOW_POOL = None


def acquire_current_roxy_window(thread_id=None):
    with CURRENT_ROXY_WINDOW_POOL_LOCK:
        pool = CURRENT_ROXY_WINDOW_POOL
    if pool is None:
        raise RoxyApiError("Roxy 窗口池尚未初始化")
    lease = pool.acquire(thread_id=thread_id)
    try:
        logger.info(
            f"[线程{thread_id}] 已领取 Roxy 窗口: {lease.window_name or lease.dir_id} ({lease.dir_id})"
        )
    except Exception:
        pass
    return lease


def release_current_roxy_window(lease, thread_id=None):
    with CURRENT_ROXY_WINDOW_POOL_LOCK:
        pool = CURRENT_ROXY_WINDOW_POOL
    if pool is None or lease is None:
        return
    pool.release(lease)
    try:
        logger.info(
            f"[线程{thread_id}] 已释放 Roxy 窗口: {lease.window_name or lease.dir_id} ({lease.dir_id})"
        )
    except Exception:
        pass


def _coerce_weight(value, default=0):
    try:
        text = str(value).strip().rstrip("%")
        if not text:
            return float(default or 0)
        return max(0.0, float(text))
    except Exception:
        return float(default or 0)


def _normalize_provider_weight_name(name):
    text = str(name or "").strip()
    if not text:
        return ""
    return EMAIL_PROVIDER_WEIGHT_ALIASES.get(text.lower(), text)


def get_email_provider_weights(config=None):
    """读取邮箱源权重；未配置时使用源码默认权重。"""
    config = config or load_browser_config()
    weights = dict(DEFAULT_EMAIL_PROVIDER_WEIGHTS)
    configured_weights = config.get("email_provider_weights")

    if isinstance(configured_weights, dict):
        for raw_name, raw_weight in configured_weights.items():
            name = _normalize_provider_weight_name(raw_name)
            if name:
                weights[name] = _coerce_weight(raw_weight, weights.get(name, 0))

    return weights


def order_mail_providers_by_weight(providers, config=None):
    """按权重生成候选邮箱源顺序；第一个源符合配置概率，后续作为失败回退。"""
    remaining = list(providers or [])
    ordered = []
    weights = get_email_provider_weights(config)

    while remaining:
        positive_items = [
            (index, max(0.0, _coerce_weight(weights.get(provider.get('name'), 1))))
            for index, provider in enumerate(remaining)
        ]
        total_weight = sum(weight for _, weight in positive_items)

        if total_weight <= 0:
            random.shuffle(remaining)
            ordered.extend(remaining)
            break

        pick = random.uniform(0, total_weight)
        cumulative = 0.0
        selected_index = len(remaining) - 1
        for index, weight in positive_items:
            cumulative += weight
            if pick <= cumulative:
                selected_index = index
                break

        ordered.append(remaining.pop(selected_index))

    return ordered


def get_source_mail_providers():
    """源码内可用邮箱源；运行时启用/禁用由配置进一步过滤。"""
    return [provider for provider in TEMP_EMAIL_PROVIDERS if provider.get('enabled', True)]


def get_configured_mail_providers(config=None):
    """根据 browser_config.json 返回随机候选邮箱源。"""
    config = config or load_browser_config()
    source_providers = get_source_mail_providers()
    source_by_name = {provider.get('name'): provider for provider in source_providers}

    enabled_names = [_normalize_provider_weight_name(name) for name in _config_list(config.get("email_enabled_providers"))]
    disabled_names = set(
        _normalize_provider_weight_name(name)
        for name in _config_list(config.get("email_disabled_providers"))
    )

    if enabled_names:
        providers = [source_by_name[name] for name in enabled_names if name in source_by_name]
    else:
        providers = list(source_providers)

    providers = [provider for provider in providers if provider.get('name') not in disabled_names]
    return providers


def get_configured_mail_provider_names(config=None):
    return [provider.get('name') for provider in get_configured_mail_providers(config)]


def _coerce_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on", "是", "启用"}


def _coerce_seconds(value, default, minimum=0.0, maximum=None):
    try:
        text = str(value).strip()
        if not text:
            result = float(default)
        else:
            result = float(text)
    except Exception:
        result = float(default)

    result = max(float(minimum), result)
    if maximum is not None:
        result = min(float(maximum), result)
    return result


def _read_url_text(url, method="GET", timeout=20):
    request = urllib.request.Request(str(url), method=str(method or "GET").upper())
    with urllib.request.urlopen(request, timeout=int(timeout or 20)) as response:
        return response.read().decode("utf-8", errors="ignore").strip()


def _normalize_http_base_url(value):
    url = str(value or "").strip()
    if not url:
        return ""
    if "://" not in url:
        url = "http://" + url
    return url.rstrip("/")


def _controller_request_json(base_url, path, secret="", method="GET", payload=None, timeout=15):
    base_url = _normalize_http_base_url(base_url)
    if not base_url:
        raise RuntimeError("未配置外部控制器监听地址")

    headers = {"Accept": "application/json"}
    if secret:
        headers["Authorization"] = f"Bearer {secret}"

    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"

    request = urllib.request.Request(
        base_url + path,
        data=body,
        headers=headers,
        method=str(method or "GET").upper(),
    )
    with urllib.request.urlopen(request, timeout=int(timeout or 15)) as response:
        raw = response.read().decode("utf-8", errors="ignore")
    if not raw.strip():
        return {}
    return json.loads(raw)


def _first_non_empty_line(text):
    for line in str(text or "").splitlines():
        line = line.strip()
        if line:
            return line
    return ""


def _extract_proxy_from_response(text):
    raw = str(text or "").strip()
    if not raw:
        return ""

    try:
        data = json.loads(raw)
    except Exception:
        return _first_non_empty_line(raw)

    if isinstance(data, str):
        return data.strip()
    if isinstance(data, list):
        for item in data:
            candidate = _extract_proxy_from_response(json.dumps(item, ensure_ascii=False))
            if candidate:
                return candidate
        return ""
    if not isinstance(data, dict):
        return ""

    for key in ("proxy", "server", "url", "proxy_url", "http", "https"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    nested = data.get("data")
    if nested is not None:
        return _extract_proxy_from_response(json.dumps(nested, ensure_ascii=False))
    return ""


def normalize_proxy_entry(entry):
    """将代理配置转换为 Playwright proxy 参数。"""
    if not entry:
        return None

    username = ""
    password = ""
    if isinstance(entry, dict):
        server = str(entry.get("server") or entry.get("proxy") or "").strip()
        username = str(entry.get("username") or "").strip()
        password = str(entry.get("password") or "").strip()
    else:
        server = str(entry).strip()

    if not server:
        return None

    if "://" not in server:
        server = "http://" + server

    parsed = urllib.parse.urlsplit(server)
    if not parsed.hostname:
        return None

    if parsed.username and not username:
        username = urllib.parse.unquote(parsed.username)
    if parsed.password and not password:
        password = urllib.parse.unquote(parsed.password)

    scheme = parsed.scheme or "http"
    port = f":{parsed.port}" if parsed.port else ""
    proxy_config = {"server": f"{scheme}://{parsed.hostname}{port}"}
    if username:
        proxy_config["username"] = username
    if password:
        proxy_config["password"] = password
    return proxy_config


def mask_proxy_config(proxy_config):
    if not proxy_config:
        return "未启用"
    server = proxy_config.get("server") or ""
    if proxy_config.get("username"):
        return f"{server} 用户:{proxy_config.get('username')[:3]}***"
    return server


def _split_config_text(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value or "")
    return [item.strip() for item in re.split(r"[\n,，;；]+", text) if item.strip()]


CONTROLLER_SWITCH_LOCK = threading.RLock()
CONTROLLER_PROXY_MODES = {"clash_controller", "mihomo_controller", "vpn_controller", "external_controller"}
CONTROLLER_SWITCH_STATE = {
    "config_key": "",
    "group_name": "",
    "current_node": "",
    "success_count": 0,
    "failure_count": 0,
    "switch_requested": True,
    "switch_reason": "初始化代理节点",
    "initialized": False,
}


def _positive_int_config(config, key, default=0):
    try:
        value = int(str(config.get(key, default)).strip())
    except Exception:
        return int(default or 0)
    return max(0, value)


def _controller_config_key(controller_url, group_name, config):
    parts = [
        _normalize_http_base_url(controller_url),
        str(group_name or "").strip(),
        str(config.get("vpn_controller_include_keywords") or "").strip(),
        str(config.get("vpn_controller_exclude_keywords") or "").strip(),
        str(config.get("vpn_controller_skip_nodes") or "").strip(),
        str(config.get("vpn_controller_allow_group_nodes") or "").strip(),
        str(config.get("vpn_controller_selection") or "").strip().lower(),
    ]
    return "|".join(parts)


def _choose_controller_node(candidates, current_node, config, thread_id=None):
    if not candidates:
        return ""
    selectable = list(candidates)
    if current_node and len(selectable) > 1:
        selectable = [node for node in selectable if node != current_node] or selectable

    selection = str(config.get("vpn_controller_selection") or "random").lower()
    if selection == "round_robin":
        try:
            return selectable[int(str(thread_id or 0)) % len(selectable)]
        except Exception:
            return random.choice(selectable)
    return random.choice(selectable)


def _choose_controller_group(proxies, configured_group=""):
    configured_group = str(configured_group or "").strip()
    if configured_group and configured_group in proxies:
        return configured_group

    preferred_names = [
        "GLOBAL",
        "Proxy",
        "PROXY",
        "🚀 节点选择",
        "节点选择",
        "代理",
        "国外流量",
    ]
    for name in preferred_names:
        item = proxies.get(name) or {}
        if item.get("all"):
            return name

    for name, item in proxies.items():
        if str(item.get("type") or "").lower() == "selector" and item.get("all"):
            return name
    for name, item in proxies.items():
        if item.get("all"):
            return name
    return ""


def _controller_node_candidates(proxies, group_name, config):
    group = proxies.get(group_name) or {}
    names = list(group.get("all") or [])
    default_skip = {
        "DIRECT",
        "REJECT",
        "REJECT-DROP",
        "GLOBAL",
        "Proxy",
        "PROXY",
        "自动选择",
        "故障转移",
        "负载均衡",
        "节点选择",
        "🚀 节点选择",
    }
    skip_names = default_skip | set(_split_config_text(config.get("vpn_controller_skip_nodes")))
    include_words = _split_config_text(config.get("vpn_controller_include_keywords"))
    exclude_words = _split_config_text(config.get("vpn_controller_exclude_keywords"))
    allow_groups = _coerce_bool(config.get("vpn_controller_allow_group_nodes"), False)
    filter_configured = bool(include_words or exclude_words)

    candidates = []
    for name in names:
        text_name = str(name or "").strip()
        if not text_name or text_name in skip_names:
            continue
        node = proxies.get(text_name) or {}
        node_type = str(node.get("type") or "").lower()
        if node_type in {"direct", "reject"}:
            continue
        if node.get("all") and not allow_groups:
            continue
        if include_words and not any(word in text_name for word in include_words):
            continue
        if exclude_words and any(word in text_name for word in exclude_words):
            continue
        candidates.append(text_name)

    if candidates:
        return candidates
    if filter_configured:
        return []

    return [
        str(name).strip()
        for name in names
        if str(name).strip() and str(name).strip() not in skip_names
    ]


def get_controller_playwright_proxy_config(config, thread_id=None):
    """通过 Clash/Mihomo 外部控制器获取节点池并可选切换节点。"""
    controller_url = (
        config.get("vpn_controller_url")
        or config.get("clash_controller_url")
        or config.get("external_controller_url")
        or "http://127.0.0.1:9097"
    )
    controller_secret = (
        config.get("vpn_controller_secret")
        or config.get("clash_controller_secret")
        or config.get("external_controller_secret")
        or ""
    )
    timeout = int(config.get("vpn_controller_timeout_seconds") or config.get("proxy_api_timeout_seconds") or 15)
    data = _controller_request_json(controller_url, "/proxies", controller_secret, timeout=timeout)
    proxies = data.get("proxies") or {}
    if not proxies:
        raise RuntimeError("外部控制器未返回可用代理列表")

    group_name = _choose_controller_group(proxies, config.get("vpn_controller_group") or "")
    if not group_name:
        raise RuntimeError("未找到可切换的代理组，请在 vpn_controller_group 指定组名")

    candidates = _controller_node_candidates(proxies, group_name, config)
    if not candidates:
        include_words = _split_config_text(config.get("vpn_controller_include_keywords"))
        exclude_words = _split_config_text(config.get("vpn_controller_exclude_keywords"))
        filter_hint = ""
        if include_words:
            filter_hint += f"，包含关键词: {', '.join(include_words)}"
        if exclude_words:
            filter_hint += f"，排除关键词: {', '.join(exclude_words)}"
        raise RuntimeError(f"代理组 {group_name} 没有匹配的可用节点{filter_hint}，请检查节点名称或筛选配置")

    selected_node = ""
    controller_key = _controller_config_key(controller_url, group_name, config)
    controller_current_node = str((proxies.get(group_name) or {}).get("now") or "").strip()
    batch_switching = _coerce_bool(config.get("vpn_controller_batch_switching"), True)
    switch_per_task = _coerce_bool(config.get("vpn_controller_switch_per_task"), False) and not batch_switching
    switch_on_start = _coerce_bool(config.get("vpn_controller_switch_on_start"), True)

    with CONTROLLER_SWITCH_LOCK:
        if CONTROLLER_SWITCH_STATE.get("config_key") != controller_key:
            CONTROLLER_SWITCH_STATE.update({
                "config_key": controller_key,
                "group_name": group_name,
                "current_node": controller_current_node if controller_current_node in candidates else "",
                "success_count": 0,
                "failure_count": 0,
                "switch_requested": True,
                "switch_reason": "代理配置变更或初始化",
                "initialized": False,
            })

        current_node = CONTROLLER_SWITCH_STATE.get("current_node") or controller_current_node
        current_node_allowed = current_node in candidates
        switch_needed = (
            switch_per_task
            or CONTROLLER_SWITCH_STATE.get("switch_requested")
            or not current_node_allowed
            or (switch_on_start and not CONTROLLER_SWITCH_STATE.get("initialized"))
        )

        if switch_needed:
            selected_node = _choose_controller_node(candidates, current_node, config, thread_id)
            encoded_group = urllib.parse.quote(group_name, safe="")
            _controller_request_json(
                controller_url,
                f"/proxies/{encoded_group}",
                controller_secret,
                method="PUT",
                payload={"name": selected_node},
                timeout=timeout,
            )
            CONTROLLER_SWITCH_STATE.update({
                "group_name": group_name,
                "current_node": selected_node,
                "success_count": 0,
                "failure_count": 0,
                "switch_requested": False,
                "switch_reason": "",
                "initialized": True,
            })
            wait_seconds = float(config.get("vpn_controller_switch_wait_seconds") or 0)
            if wait_seconds > 0:
                time.sleep(wait_seconds)
            logger.info(f"[代理控制器] ✓ 代理节点切换成功")
        else:
            selected_node = current_node
            CONTROLLER_SWITCH_STATE.update({
                "group_name": group_name,
                "current_node": selected_node,
                "initialized": True,
            })
            logger.debug(f"[代理控制器] 已沿用当前代理节点")

    proxy_server = (
        config.get("vpn_local_proxy_server")
        or config.get("clash_local_proxy_server")
        or "http://127.0.0.1:7890"
    )
    proxy_config = normalize_proxy_entry(proxy_server)
    if not proxy_config:
        raise RuntimeError("本地 VPN 代理端口配置无效，请检查 vpn_local_proxy_server")
    return proxy_config


def record_controller_task_result(success):
    """根据任务结果更新代理切换计数，达到阈值后请求下个任务前切换。"""
    config = load_browser_config()
    if not _coerce_bool(config.get("proxy_enabled"), False):
        return
    proxy_mode = str(config.get("proxy_mode") or "single").strip().lower()
    if proxy_mode not in CONTROLLER_PROXY_MODES:
        return

    success_threshold = _positive_int_config(config, "vpn_controller_success_switch_threshold", 0)
    failure_threshold = _positive_int_config(config, "vpn_controller_failure_switch_threshold", 0)
    if success_threshold <= 0 and failure_threshold <= 0:
        return

    with CONTROLLER_SWITCH_LOCK:
        if not CONTROLLER_SWITCH_STATE.get("initialized"):
            return

        if bool(success):
            CONTROLLER_SWITCH_STATE["success_count"] = int(CONTROLLER_SWITCH_STATE.get("success_count") or 0) + 1
            CONTROLLER_SWITCH_STATE["failure_count"] = 0
            if success_threshold > 0 and CONTROLLER_SWITCH_STATE["success_count"] >= success_threshold:
                already_requested = bool(CONTROLLER_SWITCH_STATE.get("switch_requested"))
                CONTROLLER_SWITCH_STATE["switch_requested"] = True
                CONTROLLER_SWITCH_STATE["switch_reason"] = "成功数量达到阈值"
                if not already_requested:
                    logger.info(f"[代理控制器] 成功数量达到阈值，下一任务前自动切换代理节点")
        else:
            CONTROLLER_SWITCH_STATE["failure_count"] = int(CONTROLLER_SWITCH_STATE.get("failure_count") or 0) + 1
            if failure_threshold > 0 and CONTROLLER_SWITCH_STATE["failure_count"] >= failure_threshold:
                already_requested = bool(CONTROLLER_SWITCH_STATE.get("switch_requested"))
                CONTROLLER_SWITCH_STATE["switch_requested"] = True
                CONTROLLER_SWITCH_STATE["switch_reason"] = "连续失败数量达到阈值"
                if not already_requested:
                    logger.info(f"[代理控制器] 连续失败数量达到阈值，下一任务前自动切换代理节点")


def get_playwright_proxy_config(config=None, thread_id=None):
    """从 browser_config.json 读取代理池配置，并生成 Playwright 可用的 proxy 参数。"""
    config = config or load_browser_config()
    if not _coerce_bool(config.get("proxy_enabled"), False):
        return None

    proxy_mode = str(config.get("proxy_mode") or "single").strip().lower()
    if proxy_mode in CONTROLLER_PROXY_MODES:
        return get_controller_playwright_proxy_config(config, thread_id)

    timeout = int(config.get("proxy_api_timeout_seconds") or 20)
    change_per_task = _coerce_bool(config.get("proxy_change_per_task"), True)

    rotate_url = str(config.get("proxy_rotate_url") or "").strip()
    if rotate_url and change_per_task:
        try:
            _read_url_text(
                rotate_url,
                method=config.get("proxy_rotate_method") or "GET",
                timeout=timeout,
            )
            wait_seconds = float(config.get("proxy_rotate_wait_seconds") or 0)
            if wait_seconds > 0:
                time.sleep(wait_seconds)
        except Exception as exc:
            raise RuntimeError(f"代理切换接口调用失败: {exc}") from exc

    proxy_entry = ""
    fetch_url = str(config.get("proxy_fetch_url") or "").strip()
    if fetch_url:
        response_text = _read_url_text(
            fetch_url,
            method=config.get("proxy_fetch_method") or "GET",
            timeout=timeout,
        )
        proxy_entry = _extract_proxy_from_response(response_text)
    else:
        proxy_list = config.get("proxy_list") or []
        if isinstance(proxy_list, str):
            proxy_list = [line.strip() for line in proxy_list.splitlines() if line.strip()]
        if proxy_list:
            selection = str(config.get("proxy_list_selection") or "random").lower()
            if selection == "round_robin":
                try:
                    index = int(str(thread_id or 0)) % len(proxy_list)
                except Exception:
                    index = random.randrange(len(proxy_list))
                proxy_entry = proxy_list[index]
            else:
                proxy_entry = random.choice(proxy_list)
        else:
            proxy_entry = config.get("proxy_server") or ""

    proxy_config = normalize_proxy_entry(proxy_entry)
    if not proxy_config:
        raise RuntimeError("已启用代理，但没有可用的代理地址")

    username = str(config.get("proxy_username") or "").strip()
    password = str(config.get("proxy_password") or "").strip()
    if username:
        proxy_config["username"] = username
    if password:
        proxy_config["password"] = password
    return proxy_config


def is_controller_proxy_mode_enabled(config=None):
    config = config or load_browser_config()
    if not _coerce_bool(config.get("proxy_enabled"), False):
        return False
    proxy_mode = str(config.get("proxy_mode") or "single").strip().lower()
    return proxy_mode in CONTROLLER_PROXY_MODES


def should_use_controller_batch_schedule(config=None):
    """控制器代理模式下默认按批次运行，避免并发任务运行中切换全局出口。"""
    config = config or load_browser_config()
    if is_roxy_browser_choice(config):
        return False
    if not is_controller_proxy_mode_enabled(config):
        return False
    return _coerce_bool(config.get("vpn_controller_batch_switching"), True)


DPAPI_SECRET_PREFIX = "dpapi:v1:"
DPAPI_SECRET_ENTROPY = b"seedance2-local-secret-v1"


class DPAPI_DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _dpapi_blob_from_bytes(data):
    buffer = ctypes.create_string_buffer(data)
    blob = DPAPI_DATA_BLOB(
        len(data),
        ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)),
    )
    return blob, buffer


def protect_local_secret(secret_text):
    """使用 Windows DPAPI 加密本机配置中的敏感值。"""
    secret_text = str(secret_text or "").strip()
    if not secret_text:
        return ""
    if secret_text.startswith(DPAPI_SECRET_PREFIX):
        return secret_text
    if os.name != "nt":
        raise RuntimeError("当前系统不支持 Windows DPAPI 本地加密")

    input_blob, input_buffer = _dpapi_blob_from_bytes(secret_text.encode("utf-8"))
    entropy_blob, entropy_buffer = _dpapi_blob_from_bytes(DPAPI_SECRET_ENTROPY)
    output_blob = DPAPI_DATA_BLOB()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(DPAPI_DATA_BLOB),
        ctypes.c_wchar_p,
        ctypes.POINTER(DPAPI_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DPAPI_DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    ok = crypt32.CryptProtectData(
        ctypes.byref(input_blob),
        None,
        ctypes.byref(entropy_blob),
        None,
        None,
        0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        ctypes.byref(output_blob),
    )
    _ = (input_buffer, entropy_buffer)
    if not ok:
        raise ctypes.WinError()

    try:
        encrypted = ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        kernel32.LocalFree(output_blob.pbData)

    return DPAPI_SECRET_PREFIX + base64.b64encode(encrypted).decode("ascii")


def unprotect_local_secret(protected_text):
    """解密 protect_local_secret 生成的本机密文。"""
    protected_text = str(protected_text or "").strip()
    if not protected_text:
        return ""
    if not protected_text.startswith(DPAPI_SECRET_PREFIX):
        return protected_text
    if os.name != "nt":
        raise RuntimeError("当前系统不支持 Windows DPAPI 本地解密")

    encrypted = base64.b64decode(protected_text[len(DPAPI_SECRET_PREFIX):])
    input_blob, input_buffer = _dpapi_blob_from_bytes(encrypted)
    entropy_blob, entropy_buffer = _dpapi_blob_from_bytes(DPAPI_SECRET_ENTROPY)
    output_blob = DPAPI_DATA_BLOB()

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DPAPI_DATA_BLOB),
        ctypes.POINTER(ctypes.c_wchar_p),
        ctypes.POINTER(DPAPI_DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DPAPI_DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p

    description = ctypes.c_wchar_p()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(input_blob),
        ctypes.byref(description),
        ctypes.byref(entropy_blob),
        None,
        None,
        0x01,  # CRYPTPROTECT_UI_FORBIDDEN
        ctypes.byref(output_blob),
    )
    _ = (input_buffer, entropy_buffer)
    if not ok:
        raise ctypes.WinError()

    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData).decode("utf-8")
    finally:
        kernel32.LocalFree(output_blob.pbData)
        if description:
            kernel32.LocalFree(description)


def get_protected_config_secret(config, plain_key, protected_key):
    """优先读取 DPAPI 密文字段；兼容旧明文字段并自动迁移。"""
    protected_value = str(config.get(protected_key) or "").strip()
    if protected_value:
        return unprotect_local_secret(protected_value)

    plain_value = str(config.get(plain_key) or "").strip()
    if plain_value:
        config[protected_key] = protect_local_secret(plain_value)
        config.pop(plain_key, None)
        save_browser_config(config, silent=True)
        return plain_value

    return ""


def get_chrome_path_interactive():
    """获取Chrome路径，支持用户自定义输入"""
    chrome_auto = find_chrome_browser()

    if chrome_auto:
        print(f"✓ 自动找到Chrome浏览器: {chrome_auto}")
        chrome_path = chrome_auto
    else:
        print("× 自动查找Chrome浏览器失败")

    return chrome_path

def select_browser_interactive():
    """让用户选择使用哪个浏览器"""
    print("=" * 60)
    print("请选择要使用的浏览器：")
    print("=" * 60)

    config = load_browser_config()
    chrome_auto = find_chrome_browser()

    browser_options = []

    if chrome_auto:
        print(f"  1 - 使用本地Chrome浏览器")
        print(f"      路径: {chrome_auto}")
        browser_options.append(("chrome", chrome_auto, "本地Chrome浏览器"))

    print(f"  2 - 使用Playwright内置Chromium（备用浏览器）")
    browser_options.append(("chromium", None, "Playwright内置Chromium"))

    if chrome_auto:
        print(f"  3 - 手动输入Chrome路径")
    print("=" * 60)

    saved_choice = config.get("browser_choice")
    saved_path = config.get("browser_path")

    if saved_choice and saved_path:
        print(f"上次选择的浏览器: {saved_choice} ({saved_path})")
        print("=" * 60)

    while True:
        if chrome_auto:
            choice = input("\n请输入选项 (1/2/3，输入q退出): ").strip()
        else:
            choice = input("\n请输入选项 (2/3，输入q退出): ").strip()

        if choice.lower() == 'q':
            print("已退出程序")
            sys.exit(0)

        if choice == '1' and chrome_auto:
            config["browser_choice"] = "chrome"
            config["browser_path"] = chrome_auto
            save_browser_config(config)
            return chrome_auto

        elif choice == '2':
            config["browser_choice"] = "chromium"
            config["browser_path"] = None
            save_browser_config(config)
            return None

        elif choice == '3':
            path = input("请输入chrome.exe的完整路径: ").strip().strip('"')
            if path and os.path.exists(path):
                config["browser_choice"] = "chrome"
                config["browser_path"] = path
                save_browser_config(config)
                print(f"✓ 已设置Chrome路径: {path}")
                return path
            else:
                print("× 路径无效，请重试")
        else:
            if chrome_auto:
                print("× 无效选项，请输入 1、2、3 或 q")
            else:
                print("× 无效选项，请输入 2、3 或 q")

CHROME_PATH = None
BROWSER_DISPLAY_NAME = None
REGISTRATION_CONTINUE_CLICK_DELAY_SECONDS = (1, 2)
REGISTRATION_SIGN_IN_READY_WAIT_SECONDS = 60
REGISTRATION_SIGN_IN_ENTRY_SELECTORS = [
    "button:has-text('Sign in')",
    "[role='button']:has-text('Sign in')",
    "div[class*='login-button']:has-text('Sign in')",
    "xpath=//button[normalize-space()='Sign in']",
    "text=Sign in",
]

# 配置日志
LOG_HANDLERS = [logging.FileHandler(LOG_FILE_PATH, encoding='utf-8')]
if sys.stderr is not None:
    LOG_HANDLERS.append(SafeConsoleStreamHandler())

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=LOG_HANDLERS
)
logger = logging.getLogger(__name__)

DEFAULT_LAUNCH_INTERVAL_SPEC = "2-4"


def normalize_runtime_limits(total_count, max_workers, max_total_count=None):
    """Normalize local runtime limits for both GUI and CLI callers."""
    try:
        total_count = int(total_count)
    except Exception as exc:
        raise ValueError("总执行数量必须是正整数") from exc
    try:
        max_workers = int(max_workers)
    except Exception:
        max_workers = 1

    if total_count <= 0:
        raise ValueError("总执行数量必须大于 0")
    if max_total_count is not None and total_count > max_total_count:
        raise ValueError(f"总执行数量最大只能是 {max_total_count}")
    max_workers = max(1, max_workers)
    return total_count, max_workers


def resolve_launch_interval_seconds(value, default=DEFAULT_LAUNCH_INTERVAL_SPEC):
    """Resolve 0 / fixed seconds / seconds-seconds into one launch interval value."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        parsed = int(value)
        if parsed < 0:
            raise ValueError("新线程启动间隔不能小于 0")
        return parsed

    raw_value = str(value or "").strip() or str(default or DEFAULT_LAUNCH_INTERVAL_SPEC)
    normalized = re.sub(r"\s*[-~\u2013\u2014\uFF0D\uFF5E]\s*", "-", raw_value)
    parts = [part.strip() for part in normalized.split("-", 1)]

    try:
        if len(parts) == 2:
            low = int(parts[0])
            high = int(parts[1])
            if low < 0 or high < 0:
                raise ValueError
            if high < low:
                low, high = high, low
            return random.randint(low, high)

        parsed = int(parts[0])
        if parsed < 0:
            raise ValueError
        return parsed
    except Exception as exc:
        raise ValueError("新线程启动间隔格式错误，请输入 0、固定秒数或 秒-秒，例如 0 / 3 / 2-4。") from exc


def _verbose_runtime_log_enabled():
    """默认只输出关键结果；设置 SEEDANCE_VERBOSE_LOG=1 可恢复过程日志。"""
    return str(os.environ.get("SEEDANCE_VERBOSE_LOG") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


class ConciseRuntimeInfoFilter(logging.Filter):
    """过滤常规运行过程日志，只保留结果、警告和错误。"""

    _allow_keywords = (
        "注册成功",
        "注册失败",
        "登录成功",
        "登录失败",
        "成功:",
        "失败:",
        "成功率",
        "程序结束",
        "登录程序结束",
        "脚本总运行时间",
        "总运行次数",
        "并发线程数",
        "计划登录数量",
        "实际尝试数量",
        "联网卡密",
        "授权",
    )
    _suppress_keywords = (
        "正在",
        "等待",
        "尝试",
        "检查",
        "提取",
        "点击",
        "已点击",
        "已打开",
        "刷新按钮",
        "当前",
        "准备",
        "开始检测",
        "开始获取",
        "检测阶段：",
        "截图已保存",
        "页面上有",
        "选择器",
        "选择月份",
        "选择日期",
        "普通浏览",
        "停留",
        "验证码:",
        "邮箱 ID",
        "使用邮箱提供商",
        "注册邮箱:",
        "注册密码:",
        "测试密码:",
        "Sessionid:",
        "浏览器路径",
        "创建新的浏览器",
        "本次独立文件",
        "注册URL:",
        "登录URL:",
        "错峰启动",
        "已启动第",
    )
    _suppress_prefixes = (
        "第",
        "  尝试",
        "  ✓ 找到",
        "  等待",
        "页面上有",
    )

    def filter(self, record):
        if _verbose_runtime_log_enabled() or record.levelno != logging.INFO:
            return True

        try:
            message = record.getMessage().strip()
        except Exception:
            return True

        if not message:
            return True
        if any(keyword in message for keyword in self._allow_keywords):
            return True
        if message.startswith(self._suppress_prefixes):
            return False
        if any(keyword in message for keyword in self._suppress_keywords):
            return False
        return True


logger.addFilter(ConciseRuntimeInfoFilter())


class CrossProcessAccountFilesLock:
    """Reentrant file lock for account files shared by register/login processes."""

    def __init__(self, lock_path):
        self.lock_path = Path(lock_path)
        self.thread_lock = threading.RLock()
        self.local = threading.local()
        self.handle = None

    def __enter__(self):
        self.thread_lock.acquire()
        depth = getattr(self.local, "depth", 0)
        if depth == 0:
            self.lock_path.parent.mkdir(exist_ok=True)
            self.handle = open(self.lock_path, "a+b")
            self.handle.seek(0)
            if not self.handle.read(1):
                self.handle.write(b"\0")
                self.handle.flush()
            self.handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX)
        self.local.depth = depth + 1
        return self

    def __exit__(self, exc_type, exc, tb):
        depth = max(getattr(self.local, "depth", 1) - 1, 0)
        self.local.depth = depth
        if depth == 0 and self.handle is not None:
            try:
                if os.name == "nt":
                    import msvcrt
                    self.handle.seek(0)
                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
            finally:
                self.handle.close()
                self.handle = None
        self.thread_lock.release()
        return False


STOP_EVENT = threading.Event()
RUNTIME_CONTROL_LOCK = threading.Lock()
ACTIVE_REGISTRATIONS = set()
CURRENT_EXECUTOR = None
ACCOUNT_FILES_LOCK = CrossProcessAccountFilesLock(ACCOUNTS_DIR_PATH / ".account_files.lock")
REQUIRED_CREDITS_STATS = {
    "zero": 0,
    "non_zero": 0,
    "unknown": 0,
}

LICENSE_KEY_PREFIX = "SEED20"
LICENSE_KEY_BODY_LENGTH = 20
LICENSE_MAX_INPUT_ATTEMPTS = 3


def reset_stop_state():
    """重置停止状态，供新一轮任务启动前调用。"""
    STOP_EVENT.clear()
    with RUNTIME_CONTROL_LOCK:
        global CURRENT_EXECUTOR
        CURRENT_EXECUTOR = None
    with ACCOUNT_FILES_LOCK:
        REQUIRED_CREDITS_STATS["zero"] = 0
        REQUIRED_CREDITS_STATS["non_zero"] = 0
        REQUIRED_CREDITS_STATS["unknown"] = 0


def is_stop_requested():
    """返回当前是否已收到停止请求。"""
    return STOP_EVENT.is_set()


def set_current_executor(executor):
    """记录当前线程池执行器。"""
    global CURRENT_EXECUTOR
    with RUNTIME_CONTROL_LOCK:
        CURRENT_EXECUTOR = executor


def clear_current_executor(executor=None):
    """清理当前线程池执行器引用。"""
    global CURRENT_EXECUTOR
    with RUNTIME_CONTROL_LOCK:
        if executor is None or CURRENT_EXECUTOR is executor:
            CURRENT_EXECUTOR = None


def register_active_registration(registration):
    """登记运行中的注册实例。"""
    with RUNTIME_CONTROL_LOCK:
        ACTIVE_REGISTRATIONS.add(registration)


def unregister_active_registration(registration):
    """移除运行中的注册实例。"""
    with RUNTIME_CONTROL_LOCK:
        ACTIVE_REGISTRATIONS.discard(registration)


def request_stop():
    """请求停止当前所有任务，并尝试中断已运行的浏览器。"""
    STOP_EVENT.set()

    with RUNTIME_CONTROL_LOCK:
        executor = CURRENT_EXECUTOR
        registrations = list(ACTIVE_REGISTRATIONS)

    if executor is not None:
        try:
            executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:
            executor.shutdown(wait=False)
        except Exception as e:
            logger.warning(f"停止任务时关闭线程池失败: {e}")

    for registration in registrations:
        try:
            registration.request_stop()
        except Exception as e:
            logger.warning(f"停止线程 {registration.thread_id} 失败: {e}")


def normalize_machine_code(machine_code):
    """标准化复合机器码。"""
    return shared_normalize_machine_code(machine_code)


def format_machine_code(machine_code):
    """格式化复合机器码。"""
    return shared_format_machine_code(machine_code)


def get_primary_machine_code_record():
    """获取当前设备推荐使用的复合机器码记录。"""
    record = shared_get_machine_code_record()
    if not record:
        return None
    return {
        "machine_code": record["machine_code"],
        "formatted_machine_code": record["formatted_machine_code"],
        "components": record["components"],
        "component_count": record["component_count"],
        "source_keys": record["source_keys"],
    }


def normalize_mac_address(machine_code):
    """兼容旧调用，实际使用复合机器码。"""
    return normalize_machine_code(machine_code)


def format_mac_address(machine_code):
    """兼容旧调用，实际使用复合机器码。"""
    return format_machine_code(machine_code)


def get_mac_records():
    """兼容旧调用，返回单条复合机器码记录。"""
    record = get_primary_machine_code_record()
    if not record:
        return []
    return [
        {
            "mac": record["machine_code"],
            "formatted_mac": record["formatted_machine_code"],
            "active": True,
            "virtual": False,
            "source": "machine_code",
            "connection_name": "composite-machine-code",
            "adapter_name": "composite-machine-code",
            "components": record["components"],
            "component_count": record["component_count"],
        }
    ]


def get_primary_mac_record():
    """兼容旧调用，实际返回当前设备复合机器码。"""
    records = get_mac_records()
    return records[0] if records else None


def normalize_license_key(license_key):
    """标准化卡密，仅保留大写字母和数字。"""
    return re.sub(r'[^A-Z0-9]', '', str(license_key or '').upper())


def format_license_key(license_key):
    """将卡密格式化为分组展示。"""
    normalized = normalize_license_key(license_key)
    prefix = normalize_license_key(LICENSE_KEY_PREFIX)
    if not normalized.startswith(prefix):
        return normalized

    body = normalized[len(prefix):]
    groups = [body[i:i + 5] for i in range(0, len(body), 5) if body[i:i + 5]]
    return f"{prefix}-" + "-".join(groups) if groups else prefix


def generate_license_key_for_machine_code(machine_code):
    """本地卡密生成已下线，统一改为服务端发卡。"""
    raise RuntimeError("本地卡密生成已下线，请使用授权服务端后台发卡")


def is_license_key_valid_for_machine_code(machine_code, license_key):
    """本地卡密校验已下线，统一改为客户端联网校验。"""
    return False


def generate_license_key_for_mac(machine_code):
    """兼容旧调用，实际按复合机器码生成卡密。"""
    return generate_license_key_for_machine_code(machine_code)


def is_license_key_valid_for_mac(machine_code, license_key):
    """兼容旧调用，实际校验复合机器码。"""
    return is_license_key_valid_for_machine_code(machine_code, license_key)


def parse_account_line(raw_line):
    """从账号清单中解析邮箱、密码和附加字段。"""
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
        "sessionid": parts[2] if len(parts) > 2 else "",
        "credits": parts[3] if len(parts) > 3 else "",
        "country": parts[4] if len(parts) > 4 else "",
        "required_credits": parts[5] if len(parts) > 5 else "",
        "raw_line": line,
    }


def _read_account_lines(file_path):
    path = Path(file_path)
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8", errors="ignore").splitlines() if str(line).strip()]


def _write_account_lines(file_path, lines):
    path = Path(file_path)
    path.parent.mkdir(exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    normalized_lines = [str(line).strip() for line in lines if str(line).strip()]
    content = "\n".join(normalized_lines)
    if content:
        content += "\n"
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, path)


def _append_account_record_locked(file_path, raw_line, dedupe_by_email=False):
    parsed = parse_account_line(raw_line)
    if not parsed:
        return False

    lines = _read_account_lines(file_path)
    if dedupe_by_email:
        email_key = parsed["email"].lower()
        filtered_lines = []
        for existing in lines:
            existing_parsed = parse_account_line(existing)
            if existing_parsed and existing_parsed["email"].lower() == email_key:
                continue
            filtered_lines.append(existing)
        lines = filtered_lines

    lines.append(parsed["raw_line"])
    _write_account_lines(file_path, lines)
    return True


def append_account_record(file_path, raw_line, dedupe_by_email=False):
    with ACCOUNT_FILES_LOCK:
        return _append_account_record_locked(file_path, raw_line, dedupe_by_email=dedupe_by_email)


def _remove_account_by_email_locked(file_path, email):
    """按邮箱从指定账号文件中移除记录。"""
    email_key = str(email or "").strip().lower()
    if not email_key:
        return False

    lines = _read_account_lines(file_path)
    filtered_lines = []
    removed = False
    for existing in lines:
        existing_parsed = parse_account_line(existing)
        if existing_parsed and existing_parsed["email"].lower() == email_key:
            removed = True
            continue
        filtered_lines.append(existing)

    if removed:
        _write_account_lines(file_path, filtered_lines)
    return removed


def classify_required_credits(required_credits):
    """将所需积分归类为 0 / 非0 / 未知。"""
    value = str(required_credits or "").strip()
    if value == "":
        return "unknown"
    if value == "0":
        return "zero"
    return "non_zero"


def record_required_credits_stat(required_credits):
    """记录所需积分统计。"""
    stat_key = classify_required_credits(required_credits)
    with ACCOUNT_FILES_LOCK:
        REQUIRED_CREDITS_STATS[stat_key] += 1
        return dict(REQUIRED_CREDITS_STATS)


def get_required_credits_stats():
    """返回所需积分统计快照。"""
    with ACCOUNT_FILES_LOCK:
        return dict(REQUIRED_CREDITS_STATS)


def ensure_pending_accounts_initialized():
    """首次切换到三文件结构时，用总表初始化待使用表。"""
    with ACCOUNT_FILES_LOCK:
        pending_lines = _read_account_lines(PENDING_ACCOUNTS_FILE_PATH)
        if pending_lines:
            return

        total_lines = _read_account_lines(ACCOUNTS_ALL_FILE_PATH)
        if not total_lines:
            return

        used_emails = set()
        for line in _read_account_lines(USED_ACCOUNTS_FILE_PATH):
            parsed = parse_account_line(line)
            if parsed:
                used_emails.add(parsed["email"].lower())

        selected_lines = []
        seen_emails = set(used_emails)
        for raw_line in reversed(total_lines):
            parsed = parse_account_line(raw_line)
            if not parsed:
                continue
            if not parsed["sessionid"].lower().startswith("sessionid="):
                continue
            if str(parsed.get("required_credits", "")).strip() != "0":
                continue

            email_key = parsed["email"].lower()
            if email_key in seen_emails:
                continue

            seen_emails.add(email_key)
            selected_lines.append(parsed["raw_line"])

        if selected_lines:
            selected_lines.reverse()
            _write_account_lines(PENDING_ACCOUNTS_FILE_PATH, selected_lines)
            logger.info(f"已根据总表初始化待使用账号文件: {PENDING_ACCOUNTS_FILE_PATH}")


def normalize_pending_accounts():
    """清理待使用账号文件，只保留未出现在已使用表中的可登录账号。"""
    with ACCOUNT_FILES_LOCK:
        pending_lines = _read_account_lines(PENDING_ACCOUNTS_FILE_PATH)
        if not pending_lines:
            return

        used_emails = set()
        for line in _read_account_lines(USED_ACCOUNTS_FILE_PATH):
            parsed = parse_account_line(line)
            if parsed:
                used_emails.add(parsed["email"].lower())

        normalized_lines = []
        seen_emails = set()
        for raw_line in reversed(pending_lines):
            parsed = parse_account_line(raw_line)
            if not parsed:
                continue
            if not parsed["sessionid"].lower().startswith("sessionid="):
                continue
            if str(parsed.get("required_credits", "")).strip() != "0":
                continue

            email_key = parsed["email"].lower()
            if email_key in used_emails or email_key in seen_emails:
                continue

            seen_emails.add(email_key)
            normalized_lines.append(parsed["raw_line"])

        normalized_lines.reverse()
        if normalized_lines != pending_lines:
            _write_account_lines(PENDING_ACCOUNTS_FILE_PATH, normalized_lines)
            logger.info(f"已清理待使用账号文件，当前可用数量: {len(normalized_lines)}")


def normalize_login_accounts(file_path=PENDING_ACCOUNTS_FILE_PATH):
    """清理自动登录账号文件，只保留未使用的邮箱密码记录。"""
    with ACCOUNT_FILES_LOCK:
        account_path = Path(file_path)
        account_lines = _read_account_lines(account_path)
        if not account_lines:
            return

        used_emails = set()
        for line in _read_account_lines(USED_ACCOUNTS_FILE_PATH):
            parsed = parse_account_line(line)
            if parsed:
                used_emails.add(parsed["email"].lower())

        normalized_lines = []
        seen_emails = set()
        for raw_line in reversed(account_lines):
            parsed = parse_account_line(raw_line)
            if not parsed:
                continue

            email_key = parsed["email"].lower()
            if email_key in used_emails or email_key in seen_emails:
                continue

            seen_emails.add(email_key)
            normalized_lines.append(parsed["raw_line"])

        normalized_lines.reverse()
        if normalized_lines != account_lines:
            _write_account_lines(account_path, normalized_lines)
            logger.info(f"已清理自动登录账号文件，当前可用数量: {len(normalized_lines)}")


def normalize_registered_accounts():
    """清理待检测账号文件，移除已经完成分流的账号并按邮箱去重。"""
    with ACCOUNT_FILES_LOCK:
        registered_lines = _read_account_lines(REGISTERED_ACCOUNTS_FILE_PATH)
        if not registered_lines:
            return

        finalized_emails = set()
        for file_path in (PENDING_ACCOUNTS_FILE_PATH, USED_ACCOUNTS_FILE_PATH):
            for line in _read_account_lines(file_path):
                parsed = parse_account_line(line)
                if parsed:
                    finalized_emails.add(parsed["email"].lower())

        normalized_lines = []
        seen_emails = set()
        for raw_line in reversed(registered_lines):
            parsed = parse_account_line(raw_line)
            if not parsed:
                continue

            email_key = parsed["email"].lower()
            if email_key in finalized_emails or email_key in seen_emails:
                continue

            seen_emails.add(email_key)
            normalized_lines.append(parsed["raw_line"])

        normalized_lines.reverse()
        if normalized_lines != registered_lines:
            _write_account_lines(REGISTERED_ACCOUNTS_FILE_PATH, normalized_lines)
            logger.info(f"已清理待检测账号文件，当前待检测数量: {len(normalized_lines)}")


def mark_account_as_used(account, source_file=None):
    """将账号从待使用文件移入已使用文件。"""
    parsed = account if isinstance(account, dict) else parse_account_line(account)
    if not parsed:
        return False

    source_path = Path(source_file) if source_file else PENDING_ACCOUNTS_FILE_PATH
    email_key = parsed["email"].lower()

    with ACCOUNT_FILES_LOCK:
        used_line = parsed["raw_line"]
        _remove_account_by_email_locked(REGISTERED_ACCOUNTS_FILE_PATH, email_key)
        pending_lines = _read_account_lines(PENDING_ACCOUNTS_FILE_PATH)
        pending_remaining_lines = []
        for existing in pending_lines:
            existing_parsed = parse_account_line(existing)
            if existing_parsed and existing_parsed["email"].lower() == email_key:
                used_line = existing_parsed["raw_line"]
                continue
            pending_remaining_lines.append(existing)

        if pending_remaining_lines != pending_lines:
            _write_account_lines(PENDING_ACCOUNTS_FILE_PATH, pending_remaining_lines)

        try:
            source_resolved = source_path.resolve()
        except Exception:
            source_resolved = source_path

        try:
            pending_resolved = PENDING_ACCOUNTS_FILE_PATH.resolve()
        except Exception:
            pending_resolved = PENDING_ACCOUNTS_FILE_PATH

        try:
            used_resolved = USED_ACCOUNTS_FILE_PATH.resolve()
        except Exception:
            used_resolved = USED_ACCOUNTS_FILE_PATH

        if source_resolved not in {pending_resolved, used_resolved}:
            source_lines = _read_account_lines(source_path)
            source_remaining_lines = []
            for existing in source_lines:
                existing_parsed = parse_account_line(existing)
                if existing_parsed and existing_parsed["email"].lower() == email_key:
                    used_line = existing_parsed["raw_line"]
                    continue
                source_remaining_lines.append(existing)
            if source_remaining_lines != source_lines:
                _write_account_lines(source_path, source_remaining_lines)

        _append_account_record_locked(USED_ACCOUNTS_FILE_PATH, used_line, dedupe_by_email=True)

    return True


def load_login_accounts(total_count, account_file=None):
    """读取自动登录账号；默认只读取 accounts_pending.txt。"""
    if account_file:
        file_path = Path(account_file)
    else:
        file_path = PENDING_ACCOUNTS_FILE_PATH

    try:
        require_ready_account = file_path.resolve() == PENDING_ACCOUNTS_FILE_PATH.resolve()
    except Exception:
        require_ready_account = file_path == PENDING_ACCOUNTS_FILE_PATH
    if require_ready_account:
        normalize_login_accounts(file_path)
    if not file_path.exists():
        raise FileNotFoundError(f"未找到账号清单文件: {file_path}")

    lines = file_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    accounts = []
    seen_emails = set()

    for raw_line in reversed(lines):
        parsed = parse_account_line(raw_line)
        if not parsed:
            continue

        email_key = parsed["email"].lower()
        if email_key in seen_emails:
            continue

        seen_emails.add(email_key)
        parsed["source_file"] = str(file_path)
        accounts.append(parsed)
        if len(accounts) >= total_count:
            break

    return accounts


def show_local_mac_addresses():
    """显示当前设备复合机器码。"""
    primary = get_primary_machine_code_record()
    if not primary:
        print("× 未能获取当前设备复合机器码")
        return False

    print("=" * 60)
    print("当前设备复合机器码")
    print("=" * 60)
    print(f"机器码: {primary['formatted_machine_code']}")
    print(f"组成字段数量: {primary['component_count']}")
    print("组成字段:")
    for key in primary["source_keys"]:
        print(f"- {key}: {primary['components'][key]}")
    print("=" * 60)
    return True


def save_license_binding(machine_code, license_key, server_url="", session_info=None):
    """保存已激活的卡密绑定。"""
    config = load_browser_config()
    config["license_key"] = normalize_license_display(license_key)
    config["license_machine_code"] = format_machine_code(machine_code)
    config["license_mac"] = format_machine_code(machine_code)
    config["license_binding_type"] = "online"
    config["license_activated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    config["license_server_url"] = server_url or config.get("license_server_url") or DEFAULT_LICENSE_SERVER_URL
    if session_info:
        config["license_session_expires_at"] = session_info.get("session_expires_at_text") or ""
    save_browser_config(config, silent=True)


def get_online_license_server_url(config=None):
    """读取联网授权服务器地址。"""
    config = config or load_browser_config()
    return (
        os.getenv("LICENSE_SERVER_URL")
        or config.get("license_server_url")
        or DEFAULT_LICENSE_SERVER_URL
    ).strip().rstrip("/")


def ensure_license_access(license_key=None, allow_prompt=True):
    """启动前通过授权服务器校验卡密。"""
    if is_nolicense_mode():
        logger.info("NOLICENSE mode enabled; skip license authorization")
        return True

    primary_machine_code = get_primary_machine_code_record()
    if not primary_machine_code:
        print("× 无法获取当前设备复合机器码，无法进行卡密校验")
        return False

    current_machine_code = primary_machine_code["formatted_machine_code"]
    config = load_browser_config()
    server_url = get_online_license_server_url(config)
    candidate_keys = []

    if license_key:
        candidate_keys.append(("命令行卡密", license_key))
    stored_key = (config.get("license_key") or "").strip()
    if stored_key:
        candidate_keys.append(("已保存卡密", stored_key))

    for source, candidate_key in candidate_keys:
        try:
            client = OnlineLicenseClient(server_url=server_url)
            result = client.validate(candidate_key, current_machine_code, machine_code=current_machine_code)
            logger.info(f"🔐 联网卡密校验通过 ({source})，绑定机器码: {current_machine_code}")
            save_license_binding(current_machine_code, candidate_key, server_url=server_url, session_info=result)
            return True
        except OnlineLicenseError as exc:
            logger.warning(f"联网卡密校验失败 ({source}) [{exc.code}]: {exc.message}")

    print("=" * 60)
    print("脚本已启用联网卡密授权")
    print("=" * 60)
    print(f"当前设备机器码: {current_machine_code}")
    print(f"授权服务器: {server_url}")
    print("请在服务端后台发卡后输入卡密")
    print("=" * 60)

    if not allow_prompt or not sys.stdin or not sys.stdin.isatty():
        print("× 当前环境无法交互输入卡密，请先在显示窗口模式下激活，或使用 --license-key 传入卡密")
        return False

    for attempt in range(1, LICENSE_MAX_INPUT_ATTEMPTS + 1):
        entered_key = input(f"请输入卡密 ({attempt}/{LICENSE_MAX_INPUT_ATTEMPTS}，输入q退出): ").strip()
        if entered_key.lower() == 'q':
            return False
        try:
            client = OnlineLicenseClient(server_url=server_url)
            result = client.activate(entered_key, current_machine_code, machine_code=current_machine_code)
            save_license_binding(current_machine_code, entered_key, server_url=server_url, session_info=result)
            logger.info(f"🔐 联网卡密激活成功，绑定机器码: {current_machine_code}")
            print("✓ 联网卡密验证成功，已绑定当前设备")
            return True
        except OnlineLicenseError as exc:
            print(f"× 联网卡密验证失败 [{exc.code}]: {exc.message}")

    print("× 卡密校验失败，脚本已退出")
    return False


class DreaminaRegisterPlaywrightUSA:
    """即梦国际版注册自动化类 - 美区专用版"""
    
    # 成功账号保存目录
    SUCCESS_DIR = str(APP_BASE_DIR / "registered_accounts_usa")

    # 本次运行独立文件名（用于时间戳文件）
    _timestamp_filename = None

    # 文件写入锁（类级别，所有实例共享）
    _file_lock = threading.RLock()

    # 用户导入 Outlook 邮箱预占锁，避免并发注册复用同一个邮箱
    _user_mail_lock = threading.RLock()
    
    # 指定使用的临时邮箱（类级别）
    _specified_email = None
    _forced_email_provider = None
    
    def __init__(
        self,
        headless=True,
        debug_mode=False,
        thread_id=None,
        specified_email=None,
        forced_email_provider=None,
    ):
        """初始化
        
        Args:
            headless: 是否使用无头模式（不显示浏览器窗口）
            debug_mode: 调试模式，会保存截图和更详细的日志
            thread_id: 线程ID（用于多线程隔离标识）
            specified_email: 指定使用的临时邮箱网站
        """
        self.headless = headless
        self.debug_mode = debug_mode
        self.thread_id = thread_id or threading.current_thread().ident  # 线程ID用于隔离标识
        self.temp_email = None
        self.temp_email_id = None
        self.temp_email_auth_token = None
        self.temp_email_fingerprint = None
        self.temp_email_client_id = None
        self.temp_email_refresh_token = None
        self.temp_email_mailbox_password = None
        self.temp_email_wryx_record = None
        self.temp_email_provider = None  # 当前使用的临时邮箱提供商
        self.verification_request_time = None
        self.last_verification_failure_reason = None
        self.password = None  # 密码按规则随机生成
        self.start_time = None
        self.event_loop = None
        self.main_task = None
        self.playwright_instance = None
        self.browser_instance = None
        self.context_instance = None
        self.detached_browser_process = None
        self.detached_browser_port = None
        self.detached_browser_profile_dir = None
        self.roxy_window_lease = None
        self.current_proxy_config = None
        self.runtime_task_kind = None
        self._stop_requested = False
        
        # 保存指定的邮箱（优先使用参数，其次使用类变量）
        self.specified_email = specified_email or DreaminaRegisterPlaywrightUSA._specified_email
        self.forced_email_provider = (
            forced_email_provider
            or DreaminaRegisterPlaywrightUSA._forced_email_provider
            or os.environ.get("SEEDANCE_FORCE_EMAIL_PROVIDER")
            or ""
        ).strip()
        
        # 创建成功账号保存目录（使用exist_ok避免多线程冲突）
        try:
            os.makedirs(self.SUCCESS_DIR, exist_ok=True)
            logger.info(f"创建账号保存目录: {self.SUCCESS_DIR}")
        except FileExistsError:
            pass  # 目录已存在，忽略
        
        # 创建截图目录（使用exist_ok避免多线程冲突）
        if debug_mode:
            self.screenshot_dir = SCREENSHOT_DIR
            try:
                os.makedirs(self.screenshot_dir, exist_ok=True)
                logger.info(f"创建截图目录: {self.screenshot_dir}")
            except FileExistsError:
                pass  # 目录已存在，忽略

    def attach_event_loop(self, loop):
        """绑定所属线程事件循环。"""
        self.event_loop = loop

    def _prepare_proxy_config(self):
        """每个任务启动浏览器前解析一次代理配置。"""
        config = load_browser_config()
        proxy_config = get_playwright_proxy_config(config, self.thread_id)
        self.current_proxy_config = proxy_config
        if proxy_config:
            logger.info(f"[线程{self.thread_id}] 已启用浏览器代理: {mask_proxy_config(proxy_config)}")
        return proxy_config

    async def _log_browser_exit_ip(self, context):
        """可选检测浏览器代理出口 IP，用于确认代理是否生效。"""
        config = load_browser_config()
        if not _coerce_bool(config.get("proxy_check_enabled"), True):
            return
        check_url = str(config.get("proxy_check_url") or "https://api.ipify.org").strip()
        if not check_url:
            return

        page = None
        try:
            page = await context.new_page()
            await page.goto(check_url, wait_until="domcontentloaded", timeout=20000)
            text = (await page.locator("body").inner_text(timeout=5000)).strip()
            text = re.sub(r"\s+", " ", text)
            logger.info(f"[线程{self.thread_id}] 当前浏览器出口IP: {text[:120]}")
        except Exception as exc:
            logger.warning(f"[线程{self.thread_id}] 代理出口IP检测失败: {exc}")
        finally:
            if page is not None:
                try:
                    await page.close()
                except Exception:
                    pass

    def generate_registration_password(self):
        """生成注册密码：7 位随机数字或字母组合。"""
        charset = string.ascii_letters + string.digits
        return "".join(random.choices(charset, k=7))

    def should_load_auto_login_extension(self):
        """Display-mode registration loads the local downloader extension."""
        return self.runtime_task_kind == "register" and not self.headless

    def get_auto_login_extension_dir(self, required=False):
        """Return the unpacked extension directory when display mode needs it."""
        if not self.should_load_auto_login_extension():
            return None

        extension_dir = prepare_auto_login_extension_runtime_dir()
        if extension_dir is None and required:
            raise RuntimeError(
                f"未找到或无法准备自动登录扩展目录，请确认 {AUTO_LOGIN_EXTENSION_FOLDER_NAME} 与程序位于同目录，且目录中包含 manifest.json"
            )
        return extension_dir

    async def verify_auto_login_extension_injected(self, page, max_checks=20):
        """Verify that the Dreamina downloader extension injected its main-world marker."""
        if not self.should_load_auto_login_extension():
            return True

        for check_index in range(max_checks):
            try:
                injected = await page.evaluate(
                    "() => Boolean(window.__dreaminaDownloaderInterceptorInstalled)"
                )
                if injected:
                    logger.info(f"[线程{self.thread_id}] ✓ 已检测到自动登录扩展注入标记")
                    return True
            except Exception:
                pass
            await asyncio.sleep(0.5)

        logger.error(f"[线程{self.thread_id}] ❌ 未检测到自动登录扩展注入标记")
        return False

    async def verify_auto_login_extension_loaded(self, browser, max_checks=20):
        """Verify that the extension background worker is loaded in the browser."""
        if not self.should_load_auto_login_extension():
            return True

        try:
            session = await browser.new_browser_cdp_session()
        except Exception as exc:
            logger.error(f"[线程{self.thread_id}] ❌ 无法创建浏览器 CDP 会话以检测扩展: {exc}")
            return False

        for _ in range(max_checks):
            try:
                targets = await session.send("Target.getTargets")
                for target in targets.get("targetInfos", []):
                    url = target.get("url") or ""
                    target_type = target.get("type") or ""
                    if url.startswith("chrome-extension://") and "/background.js" in url and target_type == "service_worker":
                        logger.info(f"[线程{self.thread_id}] ✓ 已检测到自动登录扩展后台服务: {url}")
                        return True
            except Exception:
                pass
            await asyncio.sleep(0.5)

        logger.error(f"[线程{self.thread_id}] ❌ 未检测到自动登录扩展后台服务")
        return False

    def update_runtime_handles(self, playwright=None, browser=None, context=None):
        """记录当前运行时资源，供停止逻辑关闭。"""
        if playwright is not None:
            self.playwright_instance = playwright
        if browser is not None:
            self.browser_instance = browser
        if context is not None:
            self.context_instance = context

    def request_stop(self):
        """停止当前线程的注册任务。"""
        if self._stop_requested:
            return

        self._stop_requested = True
        logger.warning(f"[线程{self.thread_id}] 收到停止请求，正在中断当前任务...")

        detached_process = self.detached_browser_process
        if detached_process is not None:
            try:
                if detached_process.poll() is None:
                    detached_process.terminate()
            except Exception:
                pass
            finally:
                self.detached_browser_process = None
                self.detached_browser_port = None
                self.detached_browser_profile_dir = None

        if not self.event_loop or not self.event_loop.is_running():
            return

        def _cancel_runtime():
            async def _close_runtime():
                try:
                    if self.context_instance:
                        await self.context_instance.close()
                except Exception:
                    pass

                try:
                    if self.browser_instance:
                        await self.browser_instance.close()
                except Exception:
                    pass

                try:
                    if self.playwright_instance:
                        await self.playwright_instance.stop()
                except Exception:
                    pass

            try:
                if self.main_task and not self.main_task.done():
                    self.main_task.cancel()
            except Exception:
                pass

            try:
                asyncio.create_task(_close_runtime())
            except Exception:
                pass

        try:
            self.event_loop.call_soon_threadsafe(_cancel_runtime)
        except Exception:
            pass
    
    async def save_screenshot(self, page, name):
        """保存截图"""
        if self.debug_mode:
            try:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"{self.screenshot_dir}/{timestamp}_{name}.png"
                await page.screenshot(path=filename)
                logger.info(f"📷 截图已保存: {filename}")
            except Exception as e:
                logger.warning(f"保存截图失败: {e}")
    
    def random_sleep(self, min_sec=1, max_sec=3):
        """随机等待时间"""
        sleep_time = self._random_delay_seconds(min_sec, max_sec)
        time.sleep(sleep_time)

    async def _playwright_pause(self, min_sec=0.2, max_sec=0.6):
        """短暂停顿，让页面状态和前端事件处理更稳定。"""
        await asyncio.sleep(self._random_delay_seconds(min_sec, max_sec))

    async def _wait_page_ready(self, page, label="页面", timeout=10000):
        """等待页面完成基础加载，不强依赖 networkidle。"""
        for state in ("domcontentloaded", "load"):
            try:
                await page.wait_for_load_state(state, timeout=timeout)
            except Exception:
                pass
        await self._playwright_pause(0.2, 0.5)
        logger.debug(f"[线程{self.thread_id}] {label} 已完成基础等待")

    async def _configure_playwright_context(self, context):
        """统一设置 Playwright 上下文超时和少量浏览器指纹兜底。"""
        try:
            context.set_default_timeout(30000)
            context.set_default_navigation_timeout(90000)
        except Exception:
            pass

        try:
            await context.add_init_script(
                """() => {
                    try {
                        Object.defineProperty(navigator, 'webdriver', {
                            get: () => undefined
                        });
                    } catch (error) {}
                }"""
            )
        except Exception:
            pass

    async def dismiss_browser_password_save_prompt(self, page):
        """Close Chromium's save-password bubble if it appears; harmless when absent."""
        if self.headless or page is None:
            return
        try:
            await page.keyboard.press("Escape")
            await asyncio.sleep(0.2)
            await page.keyboard.press("Escape")
            logger.info(f"[线程{self.thread_id}] 已尝试关闭浏览器保存密码提示（如存在）")
        except Exception as exc:
            logger.debug(f"[线程{self.thread_id}] 关闭浏览器保存密码提示失败，继续流程: {exc}")

    async def _click_locator_quality(self, locator, label, timeout=10000, allow_force=True):
        """更稳地点击 Locator：等待、滚动、hover、点击，必要时 force 兜底。"""
        try:
            target = locator.first
            await target.wait_for(state="visible", timeout=timeout)
            try:
                if not await target.is_enabled(timeout=1000):
                    logger.debug(f"[线程{self.thread_id}] {label} 当前不可用")
                    return False
            except Exception:
                pass

            try:
                await target.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                pass

            try:
                await target.hover(timeout=2000)
            except Exception:
                pass

            await self._playwright_pause(0.15, 0.45)
            try:
                await target.click(timeout=timeout)
            except Exception:
                if not allow_force:
                    raise
                await target.click(timeout=timeout, force=True)

            await self._playwright_pause(0.25, 0.6)
            logger.info(f"✓ 已点击{label}")
            return True
        except Exception as e:
            logger.debug(f"点击{label}失败: {e}")
            return False

    async def _click_element_quality(self, element, label, timeout=10000, allow_force=True):
        """更稳地点击 ElementHandle。"""
        try:
            try:
                await element.wait_for_element_state("visible", timeout=timeout)
            except Exception:
                pass
            try:
                await element.wait_for_element_state("enabled", timeout=3000)
            except Exception:
                pass
            try:
                await element.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                pass
            try:
                await element.hover(timeout=2000)
            except Exception:
                pass

            await self._playwright_pause(0.15, 0.45)
            try:
                await element.click(timeout=timeout)
            except Exception:
                if not allow_force:
                    raise
                try:
                    await element.click(timeout=timeout, force=True)
                except Exception:
                    await element.evaluate("(el) => el.click()")

            await self._playwright_pause(0.25, 0.6)
            logger.info(f"✓ 已点击{label}")
            return True
        except Exception as e:
            logger.debug(f"点击{label}失败: {e}")
            return False

    async def _click_first_selector_quality(self, page, selectors, label, timeout=10000):
        """从一组选择器中点击第一个可见可用元素。"""
        for selector in selectors:
            try:
                locator = page.locator(selector).first
                if await locator.count() == 0:
                    continue
                if not await locator.is_visible(timeout=1200):
                    continue
                clicked = await self._click_locator_quality(locator, label, timeout=timeout)
                if clicked:
                    return True
            except Exception as e:
                logger.debug(f"{label} 选择器失败 {selector}: {e}")
                continue
        return False

    async def _fill_input_quality(self, element, value, label, timeout=10000, verify=True):
        """输入并校验输入框值，失败时退回逐字输入。"""
        expected = "" if value is None else str(value)
        try:
            try:
                await element.wait_for_element_state("visible", timeout=timeout)
            except Exception:
                pass
            try:
                await element.wait_for_element_state("enabled", timeout=3000)
            except Exception:
                pass
            try:
                await element.scroll_into_view_if_needed(timeout=3000)
            except Exception:
                pass

            await element.click(timeout=timeout)
            await self._playwright_pause(0.1, 0.25)
            await element.fill(expected, timeout=timeout)
            await self._playwright_pause(0.25, 0.55)

            if verify:
                actual = await element.input_value()
                if actual != expected:
                    await element.click(timeout=timeout)
                    try:
                        await element.press("Control+A")
                    except Exception:
                        pass
                    await element.fill("", timeout=timeout)
                    await element.type(expected, delay=random.randint(35, 75), timeout=timeout)
                    await self._playwright_pause(0.25, 0.55)
                    actual = await element.input_value()

                if actual != expected:
                    logger.error(f"❌ {label}输入验证失败")
                    logger.error(f"   期望值: {expected}")
                    logger.error(f"   实际值: {actual}")
                    return False, actual

            logger.info(f"[线程{self.thread_id}] ✓ {label}输入成功")
            return True, expected
        except Exception as e:
            logger.error(f"❌ {label}输入失败: {e}")
            return False, ""

    async def _input_verification_code_quality(self, page, verification_code):
        """优先逐格填写验证码框，找不到时使用当前焦点键盘输入。"""
        code = (verification_code or "").strip().upper()
        if not code:
            return False

        otp_selectors = [
            "input[autocomplete='one-time-code']",
            "input[maxlength='1']",
            "input[inputmode='numeric']",
            "input[class*='code']",
            "input[class*='otp']",
            "input[class*='verify']",
        ]

        for selector in otp_selectors:
            try:
                locator = page.locator(selector)
                count = await locator.count()
                if count == 0:
                    continue

                visible_inputs = []
                for index in range(min(count, 12)):
                    item = locator.nth(index)
                    try:
                        if await item.is_visible(timeout=500) and await item.is_enabled(timeout=500):
                            visible_inputs.append(item)
                    except Exception:
                        continue

                if len(visible_inputs) >= len(code):
                    for index, char in enumerate(code):
                        field = visible_inputs[index]
                        await field.click(timeout=5000)
                        await self._playwright_pause(0.05, 0.15)
                        await field.fill(char, timeout=5000)
                    await self._playwright_pause(0.5, 0.9)
                    joined = ""
                    for field in visible_inputs[:len(code)]:
                        try:
                            joined += await field.input_value()
                        except Exception:
                            pass
                    if joined.upper() == code:
                        logger.info(f"[线程{self.thread_id}] ✓ 验证码输入成功")
                        return True

                if visible_inputs:
                    field = visible_inputs[0]
                    await field.click(timeout=5000)
                    await self._playwright_pause(0.1, 0.25)
                    await field.fill(code, timeout=5000)
                    await self._playwright_pause(0.5, 0.9)
                    try:
                        if (await field.input_value()).upper() == code:
                            logger.info(f"[线程{self.thread_id}] ✓ 验证码输入成功")
                            return True
                    except Exception:
                        pass
            except Exception as e:
                logger.debug(f"验证码选择器 {selector} 输入失败: {e}")
                continue

        await page.keyboard.type(code, delay=random.randint(80, 140))
        await self._playwright_pause(0.8, 1.2)
        logger.info(f"[线程{self.thread_id}] ✓ 验证码输入成功")
        return True

    def _looks_like_verification_page_text(self, text):
        normalized = re.sub(r"\s+", " ", str(text or "").lower()).strip()
        if not normalized:
            return False

        if "confirm" in normalized and "email" in normalized:
            return True

        verification_phrases = (
            "verification code",
            "verify your email",
            "verify email",
            "email verification",
            "sent to your email",
            "sent a code",
            "enter the code",
            "enter code",
            "6-digit code",
            "six digit code",
        )
        if any(phrase in normalized for phrase in verification_phrases):
            return "email" in normalized or "code" in normalized

        has_code_word = "code" in normalized or "otp" in normalized
        has_delivery_hint = any(
            hint in normalized
            for hint in ("email", "mailbox", "sent", "digit", "verification", "verify")
        )
        return has_code_word and has_delivery_hint

    def _get_registration_verification_page_wait_seconds(self):
        config = load_browser_config()
        value = (
            os.environ.get("SEEDANCE_VERIFICATION_PAGE_WAIT_SECONDS")
            or config.get("registration_verification_page_wait_seconds")
            or config.get("verification_page_wait_seconds")
        )
        return _coerce_seconds(value, default=45, minimum=10, maximum=180)

    def _get_registration_email_form_wait_seconds(self):
        config = load_browser_config()
        value = (
            os.environ.get("REGISTRATION_EMAIL_FORM_WAIT_SECONDS")
            or os.environ.get("SEEDANCE_EMAIL_FORM_WAIT_SECONDS")
            or config.get("registration_email_form_wait_seconds")
            or config.get("email_form_wait_seconds")
        )
        return _coerce_seconds(value, default=45, minimum=15, maximum=180)

    async def _get_visible_email_auth_input(self, page):
        selectors = [
            "input[placeholder='Enter email']",
            "input[type='email']",
        ]
        for selector in selectors:
            try:
                email_input = await page.query_selector(selector)
                if email_input and await email_input.is_visible():
                    return email_input
            except Exception:
                continue
        return None

    async def _wait_for_email_auth_form_visible(self, page):
        wait_seconds = self._get_registration_email_form_wait_seconds()
        start_time = time.monotonic()
        deadline = start_time + wait_seconds
        logger.info(f"等待邮箱注册页面加载，最长等待 {wait_seconds:.0f} 秒...")

        while time.monotonic() < deadline:
            email_input = await self._get_visible_email_auth_input(page)
            if email_input:
                elapsed = time.monotonic() - start_time
                logger.info(f"[线程{self.thread_id}] ✓ 邮箱注册页面加载成功，等待 {elapsed:.1f} 秒")
                return True
            await asyncio.sleep(1)

        return bool(await self._get_visible_email_auth_input(page))

    async def _has_visible_verification_code_input(self, page):
        selectors = [
            "input[autocomplete='one-time-code']",
            "input[maxlength='1']",
            "input[inputmode='numeric']",
            "input[class*='code']",
            "input[class*='otp']",
            "input[class*='verify']",
        ]

        for selector in selectors:
            try:
                locator = page.locator(selector)
                count = await locator.count()
                if count == 0:
                    continue

                visible_count = 0
                for index in range(min(count, 12)):
                    item = locator.nth(index)
                    try:
                        if await item.is_visible(timeout=300) and await item.is_enabled(timeout=300):
                            visible_count += 1
                    except Exception:
                        continue
                if visible_count > 0:
                    return True
            except Exception:
                continue

        return False

    async def _is_verification_page_loaded(self, page):
        try:
            if await self._has_visible_verification_code_input(page):
                return True
        except Exception:
            pass

        try:
            page_text = await page.evaluate("() => document.body ? document.body.innerText : ''")
        except Exception:
            page_text = ""
        return self._looks_like_verification_page_text(page_text)

    async def _wait_for_verification_page_loaded(self, page, continue_btn_selectors):
        wait_seconds = self._get_registration_verification_page_wait_seconds()
        retry_interval = min(10.0, max(5.0, wait_seconds / 4.0))
        max_retry_clicks = 2
        start_time = time.monotonic()
        deadline = start_time + wait_seconds
        next_retry_at = start_time + retry_interval
        retry_clicks = 0

        logger.info(f"等待页面跳转到验证码页面，最长等待 {wait_seconds:.0f} 秒...")
        while time.monotonic() < deadline:
            if await self._is_verification_page_loaded(page):
                elapsed = time.monotonic() - start_time
                logger.info(f"[线程{self.thread_id}] ✓ 验证码页面加载成功，等待 {elapsed:.1f} 秒")
                return True

            now = time.monotonic()
            if retry_clicks < max_retry_clicks and now >= next_retry_at:
                retry_clicks += 1
                elapsed = now - start_time
                logger.info(
                    f"⚠️ 等待 {elapsed:.1f} 秒仍未检测到验证码页面，重试点击 Continue "
                    f"({retry_clicks}/{max_retry_clicks})..."
                )
                await self._click_first_selector_quality(
                    page,
                    continue_btn_selectors,
                    "Continue按钮重试",
                    timeout=4000,
                )
                next_retry_at = time.monotonic() + retry_interval

            await asyncio.sleep(0.5)

        return await self._is_verification_page_loaded(page)
    
    def save_account_result(self, sessionid=None, credits=None, country=None, required_credits=None):
        """保存已完成权益检测的账号结果，并分流到待使用/已使用。"""
        try:
            sessionid_str = f"Sessionid={sessionid}" if sessionid else ""
            credits_str = str(credits) if credits is not None else ""
            country_str = country or ""
            required_credits_str = str(required_credits) if required_credits is not None else ""
            should_add_to_pending = bool(sessionid_str) and required_credits_str == "0" and self.headless
            line = (
                f"{self.temp_email}----{self.password}----{sessionid_str}"
                f"----{credits_str}----{country_str}----{required_credits_str}"
            )

            with ACCOUNT_FILES_LOCK:
                all_accounts_file = os.path.join(self.SUCCESS_DIR, "accounts_all.txt")
                _append_account_record_locked(all_accounts_file, line, dedupe_by_email=True)

                if DreaminaRegisterPlaywrightUSA._timestamp_filename:
                    run_file = os.path.join(
                        self.SUCCESS_DIR,
                        DreaminaRegisterPlaywrightUSA._timestamp_filename
                    )
                    with open(run_file, "a", encoding="utf-8") as f:
                        f.write(line + "\n")

                _remove_account_by_email_locked(REGISTERED_ACCOUNTS_FILE_PATH, self.temp_email)
                if should_add_to_pending:
                    _remove_account_by_email_locked(USED_ACCOUNTS_FILE_PATH, self.temp_email)
                    _append_account_record_locked(PENDING_ACCOUNTS_FILE_PATH, line, dedupe_by_email=True)
                else:
                    _remove_account_by_email_locked(PENDING_ACCOUNTS_FILE_PATH, self.temp_email)
                    _append_account_record_locked(USED_ACCOUNTS_FILE_PATH, line, dedupe_by_email=True)

            stats_snapshot = record_required_credits_stat(required_credits)

            logger.info(f"\u2713 \u8d26\u53f7\u7ed3\u679c\u5df2\u4fdd\u5b58: {self.temp_email}")
            logger.info(
                "账号分流结果: %s",
                "已写入待使用账号文件" if should_add_to_pending else "已写入已使用账号文件",
            )
            logger.info(
                "所需积分统计 - 0积分账号: %s 个, 非0积分账号: %s 个, 未读取: %s 个",
                stats_snapshot["zero"],
                stats_snapshot["non_zero"],
                stats_snapshot["unknown"],
            )
            return True
        except Exception as e:
            logger.error(f"\u4fdd\u5b58\u8d26\u53f7\u7ed3\u679c\u5931\u8d25: {e}", exc_info=True)
            return False

    def save_registered_account_result(self):
        """注册阶段只保存账号密码，后续由自动登录/权益检测阶段补齐结果。"""
        try:
            if not self.temp_email or not self.password:
                logger.error("保存待检测账号失败：邮箱或密码为空")
                return False

            line = "----".join([
                self.temp_email,
                str(self.password),
                "",
                "",
                "",
                "",
            ])

            with ACCOUNT_FILES_LOCK:
                all_accounts_file = os.path.join(self.SUCCESS_DIR, "accounts_all.txt")
                _append_account_record_locked(all_accounts_file, line, dedupe_by_email=True)
                _append_account_record_locked(REGISTERED_ACCOUNTS_FILE_PATH, line, dedupe_by_email=True)
                _remove_account_by_email_locked(PENDING_ACCOUNTS_FILE_PATH, self.temp_email)
                _remove_account_by_email_locked(USED_ACCOUNTS_FILE_PATH, self.temp_email)

                if DreaminaRegisterPlaywrightUSA._timestamp_filename:
                    run_file = os.path.join(
                        self.SUCCESS_DIR,
                        DreaminaRegisterPlaywrightUSA._timestamp_filename
                    )
                    with open(run_file, "a", encoding="utf-8") as f:
                        f.write(line + "\n")

            logger.info(f"✓ 注册账号已保存到待检测阶段: {self.temp_email}")
            logger.info(f"待检测账号文件: {REGISTERED_ACCOUNTS_FILE_PATH}")
            return True
        except Exception as e:
            logger.error(f"保存待检测账号失败: {e}", exc_info=True)
            return False

    def save_registration_cookie_result(self, sessionid=None):
        """注册成功后按轻量 Cookie 格式保存账号，不触发后续权益检测。"""
        try:
            if not self.temp_email or not self.password:
                logger.error("保存注册账号失败：邮箱或密码为空")
                return False

            line = format_registration_cookie_result_line(
                self.temp_email,
                self.password,
                sessionid,
            )

            with ACCOUNT_FILES_LOCK:
                all_accounts_file = os.path.join(self.SUCCESS_DIR, "accounts_all.txt")
                _append_account_record_locked(all_accounts_file, line, dedupe_by_email=True)

                if DreaminaRegisterPlaywrightUSA._timestamp_filename:
                    run_file = os.path.join(
                        self.SUCCESS_DIR,
                        DreaminaRegisterPlaywrightUSA._timestamp_filename
                    )
                    with open(run_file, "a", encoding="utf-8") as f:
                        f.write(line + "\n")

                _remove_account_by_email_locked(REGISTERED_ACCOUNTS_FILE_PATH, self.temp_email)
                _remove_account_by_email_locked(PENDING_ACCOUNTS_FILE_PATH, self.temp_email)
                _append_account_record_locked(USED_ACCOUNTS_FILE_PATH, line, dedupe_by_email=True)

            logger.info(
                f"✓ 注册账号已按轻量 Cookie 格式保存: {self.temp_email} "
                f"({'已获取sessionid' if sessionid else 'sessionid为空'})"
            )
            return True
        except Exception as e:
            logger.error(f"保存注册账号失败: {e}", exc_info=True)
            return False

    def _get_login_state_path(self, login_email=None):
        """返回当前登录账号对应的 storage state 文件路径。"""
        email = (login_email or self.temp_email or "").strip().lower()
        if not email:
            email = f"thread_{self.thread_id}"
        digest = hashlib.sha1(email.encode("utf-8")).hexdigest()[:16]
        return LOGIN_STATE_DIR / f"{digest}.json"

    async def save_login_state(self, context, login_email=None):
        """保存当前登录会话状态。"""
        try:
            LOGIN_STATE_DIR.mkdir(exist_ok=True)
            state_path = self._get_login_state_path(login_email)
            await context.storage_state(path=str(state_path))
            logger.info(f"[线程{self.thread_id}] 已保存登录状态: {state_path}")
            return state_path
        except Exception as e:
            logger.warning(f"[线程{self.thread_id}] 保存登录状态失败: {e}")
            return None

    async def keep_browser_open_after_login(self, browser):
        """显示模式登录成功后保持浏览器打开，直到用户手动关闭。"""
        if self.headless or browser is None:
            return

        logger.info(f"[线程{self.thread_id}] 登录成功后浏览器将保持打开，关闭浏览器窗口后本次任务结束")
        try:
            while browser.is_connected():
                if is_stop_requested() or self._stop_requested:
                    logger.info(f"[线程{self.thread_id}] 收到停止请求，准备关闭已登录浏览器")
                    break
                await asyncio.sleep(1)
        except Exception:
            pass

    def _random_delay_seconds(self, min_sec, max_sec):
        """返回带抖动的等待时间，避免所有线程固定节奏。"""
        low = max(0.0, float(min_sec))
        high = max(low, float(max_sec))
        delay = random.uniform(low, high)
        try:
            config = load_browser_config()
            scale_config = config.get("wait_time_scale", 0)
        except Exception:
            scale_config = 0

        scale = 0
        if isinstance(scale_config, str):
            text = scale_config.strip()
            range_match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*-\s*([0-9]+(?:\.[0-9]+)?)", text)
            if range_match:
                range_low = float(range_match.group(1))
                range_high = float(range_match.group(2))
                if range_high < range_low:
                    range_low, range_high = range_high, range_low
                scale = random.uniform(range_low, range_high)
            elif text:
                scale = float(text)
        else:
            scale = float(scale_config)

        if scale <= 0:
            return 0.0
        scale = min(4.0, scale)
        floor = 0.1 if high <= 1 else 0.5
        return max(floor, delay * scale)

    async def _natural_pause(self, label, min_sec=1.0, max_sec=3.0):
        delay = self._random_delay_seconds(min_sec, max_sec)
        if delay <= 0:
            logger.debug(f"[线程{self.thread_id}] {label}，已跳过额外停留")
            return
        logger.info(f"[线程{self.thread_id}] {label}，停留 {delay:.1f} 秒")
        await asyncio.sleep(delay)

    async def _simulate_page_reading(self, page, label="页面浏览", min_sec=4, max_sec=10):
        """在当前页面做轻量浏览动作：停留、滚动、鼠标移动。"""
        logger.debug(f"[线程{self.thread_id}] 已跳过{label}")
        return

    async def _collect_safe_internal_urls(self, page, limit=10):
        """收集当前页面可访问的站内普通链接，用于注册后的自然浏览。"""
        try:
            urls = await page.evaluate(
                """() => Array.from(document.querySelectorAll('a[href]'))
                    .map(a => a.href)
                    .filter(h => h && h.includes('dreamina.capcut.com/ai-tool/'))
                    .filter(h => !/login|signup|logout|privacy|terms/i.test(h))
                    .slice(0, 30)"""
            )
        except Exception:
            return []

        deduped = []
        seen = set()
        for url in urls or []:
            normalized = str(url).split("#", 1)[0]
            if normalized in seen:
                continue
            seen.add(normalized)
            deduped.append(normalized)
            if len(deduped) >= limit:
                break
        random.shuffle(deduped)
        return deduped

    async def _browse_before_registration(self, page):
        """注册前先做轻量首页浏览，避免每次进入后立即点注册入口。"""
        logger.debug(f"[线程{self.thread_id}] 已跳过注册前普通浏览")
        return

    async def _post_registration_user_path(self, page):
        """注册成功后执行普通用户浏览链路，不在首次会话读取权益。"""
        logger.debug(f"[线程{self.thread_id}] 已跳过注册后普通浏览")
        return

    async def _run_post_login_assessment(self, main_page, context, initial_sessionid=None):
        """执行权益/session 检测并返回结果，可用于注册收尾或自动登录阶段。"""
        credits = None
        sessionid = initial_sessionid
        required_credits = None
        country = None

        try:
            logger.info(f"[线程{self.thread_id}] 检测阶段：sessionid 已落地，直接读取权益")
            await self.close_popups(main_page, max_attempts=3)
            try:
                await main_page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass

            sessionid = await self._recover_login_state_if_needed(main_page, context)
            if sessionid:
                logger.info("✓ 权益检测前登录态有效")

            logger.info("检测阶段：获取账号积分")
            credits = await self.get_credits(main_page)

            if credits is not None:
                logger.info(f"✓ 账号积分: {credits}积分")
            else:
                logger.warning("未能获取积分信息")

            logger.info("检测阶段：获取IP国家并进入Generate页面")
            country = get_ip_country()
            DreaminaRegisterPlaywrightUSA._ip_country = country

            try:
                await main_page.goto("https://dreamina.capcut.com/ai-tool/generate", timeout=60000, wait_until="domcontentloaded")
                try:
                    await main_page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:
                    pass
                await self.close_popups(main_page, max_attempts=2)

                recovered_sessionid = await self._recover_login_state_if_needed(main_page, context)
                if recovered_sessionid:
                    sessionid = recovered_sessionid

                # 账号积分已在 get_credits() 阶段读取；Generate 页只用于读取 AI Video 所需积分。
                # 这里不再等待“积分元素已出现”，避免重复检测和额外耗时。
            except Exception as e:
                logger.warning(f"进入Generate页读取积分失败，继续尝试获取sessionid: {e}")

            logger.info("检测阶段：获取sessionid")
            if not sessionid:
                sessionid = await self.get_sessionid(context, max_wait_seconds=45)
            if sessionid:
                logger.info("✓ Sessionid获取成功")
            else:
                logger.warning("首次未能获取sessionid信息，继续尝试读取AI Video所需积分")

            if not sessionid and await self._is_logged_out_ui_visible(main_page):
                sessionid = await self._recover_login_state_if_needed(main_page, context)

            required_credits = await self.get_ai_video_required_credits(main_page)

            if not sessionid:
                logger.info("检测阶段：AI Video页面加载后再次获取sessionid")
                sessionid = await self.get_sessionid(context, max_wait_seconds=20)
                if sessionid:
                    logger.info("✓ Sessionid二次获取成功")
                else:
                    logger.warning("未能获取sessionid信息")

        except Exception as e:
            logger.error(f"后续权益检测阶段失败: {e}", exc_info=True)

        return {
            "credits": credits,
            "sessionid": sessionid,
            "country": country,
            "required_credits": required_credits,
        }

    async def get_temp_email(self, context):
        """获取临时邮箱，支持 API 和网页提供商。"""
        self.temp_email = None
        self.temp_email_id = None
        self.temp_email_auth_token = None
        self.temp_email_fingerprint = None
        self.temp_email_client_id = None
        self.temp_email_refresh_token = None
        self.temp_email_mailbox_password = None
        self.temp_email_wryx_record = None
        self.temp_email_provider = None
        self.verification_request_time = None
        self.last_verification_failure_reason = None

        provider_candidates = self._get_mail_provider_candidates()
        last_page = None

        for provider_index, provider in enumerate(provider_candidates, start=1):
            page = None
            try:
                provider_name = provider['name']
                provider_type = provider.get('provider_type', 'wryx_outlook')
                logger.debug(
                    f"[线程{self.thread_id}] 正在通过 {provider_name} 获取临时邮箱 "
                    f"({provider_index}/{len(provider_candidates)})"
                )

                if provider_type != 'wryx_outlook':
                    raise RuntimeError(f"当前版本只支持 Outlook 邮箱源，不支持 {provider_type}")
                email_value = await self._get_temp_email_from_wryx_outlook(provider)

                if not email_value or '@' not in email_value:
                    raise RuntimeError(f"{provider_name} 未返回有效邮箱地址")

                self.temp_email = email_value.strip()
                self.password = self.generate_registration_password()
                self.temp_email_provider = provider_name
                logger.info(f"[线程{self.thread_id}] ✓ 获取临时邮箱成功")
                if page:
                    await self.save_screenshot(page, "02_email_created")
                return page, True
            except Exception as e:
                provider_name = provider.get('name', 'unknown')
                logger.error(f"[线程{self.thread_id}] 获取临时邮箱失败: {e}", exc_info=True)
                if page:
                    await self.save_screenshot(page, f"error_temp_email_{provider_name.replace('.', '_')}")
                self.temp_email = None
                self.temp_email_id = None
                self.temp_email_auth_token = None
                self.temp_email_fingerprint = None
                self.temp_email_client_id = None
                self.temp_email_refresh_token = None
                self.temp_email_mailbox_password = None
                self.temp_email_wryx_record = None
                self.temp_email_provider = None
                self.last_verification_failure_reason = None
                if page and provider_index < len(provider_candidates):
                    try:
                        await page.close()
                    except Exception:
                        pass
                    last_page = None

        return last_page, False

    async def get_verification_code(self, email_page):
        """根据当前邮箱提供商获取 Dreamina 验证码。"""
        try:
            self.last_verification_failure_reason = None
            if not self.temp_email:
                logger.error("❌ 当前没有可用的临时邮箱，无法获取验证码")
                return None

            provider = self._get_mail_provider()
            provider_type = provider.get('provider_type', 'wryx_outlook')
            if provider_type == 'wryx_outlook':
                return await self._get_verification_code_from_wryx_outlook(provider)
            raise RuntimeError(f"当前版本只支持 Outlook 邮箱源，不支持 {provider_type}")

        except Exception as e:
            logger.error(f"❌ 获取验证码失败: {e}", exc_info=True)
            return None

    async def _run_blocking_io(self, func, *args, **kwargs):
        """兼容旧版 Python 的阻塞 IO 执行器，避免依赖 asyncio.to_thread。"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, lambda: func(*args, **kwargs))

    def _stringify_mail_message_value(self, value):
        if value is None:
            return ""
        if isinstance(value, dict):
            email_address = value.get("emailAddress") or value.get("EmailAddress")
            if isinstance(email_address, dict):
                return self._stringify_mail_message_value(email_address)
            parts = []
            for key in (
                "address", "Address", "email", "Email", "name", "Name",
                "text", "Text", "value", "Value", "content", "Content",
            ):
                item = value.get(key)
                if item:
                    parts.append(str(item))
            if parts:
                return " ".join(parts)
            return " ".join(str(item) for item in value.values() if item is not None)
        if isinstance(value, list):
            return " ".join(self._stringify_mail_message_value(item) for item in value)
        return str(value)
    def _get_wryx_api_base_url(self, provider, kind):
        config = load_browser_config()
        if kind == "buy":
            config_key = provider.get('buy_api_base_url_config') or 'wryx_buy_api_base_url'
            envs = provider.get('buy_api_base_url_envs') or []
            default_url = provider.get('buy_api_base_url') or 'http://api.shankeyun.com'
        else:
            config_key = provider.get('mail_api_base_url_config') or 'wryx_mail_api_base_url'
            envs = provider.get('mail_api_base_url_envs') or []
            default_url = provider.get('mail_api_base_url') or 'https://oauth2.wryx.cc'

        if isinstance(envs, str):
            envs = [envs]

        env_value = ""
        for env_name in envs:
            env_value = (os.environ.get(str(env_name or "").strip()) or "").strip()
            if env_value:
                break

        base_url = str(env_value or config.get(config_key) or default_url or "").strip().rstrip('/')
        if not base_url:
            raise RuntimeError(f"WRYX {kind} API 未配置 base_url")
        return base_url

    def _get_wryx_card(self, provider):
        envs = provider.get('card_envs') or ['WRYX_CARD', 'SHANKEYUN_CARD']
        if isinstance(envs, str):
            envs = [envs]

        for env_name in envs:
            env_value = (os.environ.get(str(env_name or "").strip()) or "").strip()
            if env_value:
                return env_value

        config = load_browser_config()
        config_key = provider.get('card_config') or 'wryx_card'
        try:
            card_value = get_protected_config_secret(config, config_key, f"{config_key}_protected")
        except Exception as e:
            logger.warning(f"读取 {config_key}_protected 失败，改用其它 WRYX 卡号来源: {e}")
            card_value = ""
        if card_value:
            return card_value

        provider_value = str(provider.get('card') or "").strip()
        if provider_value:
            return provider_value

        env_text = " 或 ".join(str(item) for item in envs if item)
        raise RuntimeError(
            f"未配置 WRYX/闪客云取号卡号，请设置环境变量 {env_text} "
            f"或 browser_config.json 的 {config_key}_protected"
        )

    def _wryx_buy_api_request(self, provider, params=None):
        base_url = self._get_wryx_api_base_url(provider, "buy")
        path = str(provider.get('buy_path') or '/api/buy').lstrip('/')
        url = f"{base_url}/{path}"
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"

        request = urllib.request.Request(
            url,
            headers={
                'Accept': '*/*',
                'User-Agent': 'Mozilla/5.0',
            },
            method='GET',
        )

        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read().decode('utf-8', errors='replace')
        except urllib.error.HTTPError as e:
            try:
                error_text = e.read().decode('utf-8', errors='replace')
            except Exception:
                error_text = str(e)
            raise RuntimeError(f"WRYX 取号 API 请求失败: HTTP {e.code} {error_text[:300]}")
        except urllib.error.URLError as e:
            raise RuntimeError(f"WRYX 取号 API 网络请求失败: {e}")

    def _wryx_mail_api_request(self, provider, endpoint, payload):
        base_url = self._get_wryx_api_base_url(provider, "mail")
        url = f"{base_url}/{str(endpoint).lstrip('/')}"
        body = urllib.parse.urlencode(payload).encode('utf-8')
        request = urllib.request.Request(
            url,
            data=body,
            headers={
                'Accept': 'application/json',
                'Content-Type': 'application/x-www-form-urlencoded',
                'User-Agent': 'Mozilla/5.0',
            },
            method='POST',
        )

        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                response_text = response.read().decode('utf-8', errors='replace')
        except urllib.error.HTTPError as e:
            try:
                error_text = e.read().decode('utf-8', errors='replace')
            except Exception:
                error_text = str(e)
            raise RuntimeError(f"WRYX 取件 API 请求失败: HTTP {e.code} {error_text[:300]}")
        except urllib.error.URLError as e:
            raise RuntimeError(f"WRYX 取件 API 网络请求失败: {e}")

        if not response_text.strip():
            return {}

        try:
            return json.loads(response_text)
        except json.JSONDecodeError:
            raise RuntimeError(f"WRYX 取件 API 返回非 JSON 内容: {response_text[:300]}")

    def _get_wryx_configured_value(self, provider, value_key, config_key_key, envs_key, default_value=""):
        envs = provider.get(envs_key) or []
        if isinstance(envs, str):
            envs = [envs]

        for env_name in envs:
            env_value = (os.environ.get(str(env_name or "").strip()) or "").strip()
            if env_value:
                return env_value

        config = load_browser_config()
        config_key = provider.get(config_key_key) or ""
        config_value = config.get(config_key) if config_key else None
        return str(config_value or provider.get(value_key) or default_value or "").strip()

    def _get_wryx_graph_http_proxy(self, provider):
        config = load_browser_config()
        http_proxy = (
            os.environ.get("WRYX_MAIL_HTTP_PROXY")
            or config.get("wryx_mail_http_proxy")
            or provider.get("http")
            or ""
        )
        socks5_proxy = (
            os.environ.get("WRYX_MAIL_SOCKS5_PROXY")
            or config.get("wryx_mail_socks5_proxy")
            or provider.get("socks5")
            or ""
        )

        http_proxy = str(http_proxy or "").strip()
        if str(socks5_proxy or "").strip() and not http_proxy:
            logger.warning(
                f"[线程{self.thread_id}] WRYX Graph 本地直连暂不支持 socks5 代理，"
                "请改用 http/https 代理或系统网络"
            )
        return http_proxy

    def _get_wryx_mail_request_timeout_seconds(self, provider):
        config = load_browser_config()
        return _coerce_seconds(
            os.environ.get("WRYX_MAIL_REQUEST_TIMEOUT_SECONDS")
            or config.get("wryx_mail_request_timeout_seconds")
            or provider.get("mail_request_timeout_seconds")
            or provider.get("graph_request_timeout_seconds"),
            default=20,
            minimum=5,
            maximum=90,
        )

    def _open_wryx_url(self, request, timeout=45, http_proxy=""):
        proxy = str(http_proxy or "").strip()
        if proxy:
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({
                    "http": proxy,
                    "https": proxy,
                })
            )
            return opener.open(request, timeout=timeout)
        return urllib.request.urlopen(request, timeout=timeout)

    def _wryx_token_scope_candidates(self, provider):
        scope = self._get_wryx_configured_value(
            provider,
            "graph_token_scope",
            "graph_token_scope_config",
            "graph_token_scope_envs",
            "none",
        )
        scope = str(scope or "").strip()
        no_scope_values = {"", "none", "null", "false", "off", "0", "original"}
        candidates = []
        if scope.lower() not in no_scope_values:
            candidates.append(scope)
        candidates.append("")

        ordered = []
        seen = set()
        for item in candidates:
            key = item.strip().lower()
            if key in seen:
                continue
            seen.add(key)
            ordered.append(item)
        return ordered

    def _is_wryx_scope_retryable_error(self, error_text):
        try:
            payload = json.loads(error_text)
        except Exception:
            payload = {}

        error = str(payload.get("error") or "").lower()
        description = str(payload.get("error_description") or error_text or "")
        error_codes = payload.get("error_codes") or []

        if error == "invalid_scope":
            return True
        if error == "invalid_grant" and 70000 in error_codes:
            return True
        if "AADSTS70000" in description and "scope" in description.lower():
            return True
        return False

    def _detect_wryx_mail_api_mode(self, token_data):
        scope = str(token_data.get("scope") or "").lower()
        access_token = str(token_data.get("access_token") or "")
        scope_parts = {
            part.strip().strip(",")
            for part in scope.replace(",", " ").split()
            if part.strip()
        }
        graph_mail_scopes = {
            "mail.read",
            "mail.readbasic",
            "mail.readbasic.all",
            "mail.readwrite",
            "mail.send",
            "mailboxsettings.read",
        }
        if "outlook.office.com" in scope:
            return "outlook_rest"
        if "graph.microsoft.com" in scope:
            return "graph"
        if graph_mail_scopes.intersection(scope_parts):
            return "graph"
        if access_token.count(".") >= 2:
            return "graph"
        return "outlook_rest"

    def _is_wryx_outlook_rest_auth_error(self, error):
        error_text = str(error or "").lower()
        return "http 401" in error_text or "invalid_token" in error_text

    def _wryx_microsoft_token_data_request(self, provider, client_id, refresh_token, http_proxy=""):
        token_url = self._get_wryx_configured_value(
            provider,
            "ms_token_url",
            "ms_token_url_config",
            "ms_token_url_envs",
            "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
        )
        if not token_url:
            raise RuntimeError("WRYX Microsoft token endpoint 未配置")

        last_error = None
        scope_candidates = self._wryx_token_scope_candidates(provider)
        for attempt_index, scope in enumerate(scope_candidates):
            payload = {
                "client_id": client_id,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
            if scope:
                payload["scope"] = scope

            request = urllib.request.Request(
                token_url,
                data=urllib.parse.urlencode(payload).encode("utf-8"),
                headers={
                    "Accept": "application/json",
                    "Content-Type": "application/x-www-form-urlencoded",
                    "User-Agent": "Mozilla/5.0",
                },
                method="POST",
            )

            try:
                with self._open_wryx_url(request, timeout=45, http_proxy=http_proxy) as response:
                    response_text = response.read().decode("utf-8", errors="replace")
            except urllib.error.HTTPError as e:
                try:
                    error_text = e.read().decode("utf-8", errors="replace")
                except Exception:
                    error_text = str(e)
                last_error = RuntimeError(
                    f"微软 token endpoint 换 access_token 失败: HTTP {e.code} {error_text[:300]}"
                )
                has_more_attempts = attempt_index < len(scope_candidates) - 1
                if has_more_attempts and self._is_wryx_scope_retryable_error(error_text):
                    logger.warning(
                        f"[线程{self.thread_id}] WRYX Outlook Graph scope 不匹配，"
                        "改用 refresh token 原始授权范围重试"
                    )
                    continue
                raise last_error
            except urllib.error.URLError as e:
                raise RuntimeError(f"微软 token endpoint 网络请求失败: {e}")

            try:
                token_data = json.loads(response_text)
            except json.JSONDecodeError:
                raise RuntimeError(f"微软 token endpoint 返回非 JSON 内容: {response_text[:300]}")

            access_token = str(token_data.get("access_token") or "").strip()
            if not access_token:
                error_detail = token_data.get("error_description") or token_data.get("error") or token_data
                raise RuntimeError(f"微软 token endpoint 未返回 access_token: {str(error_detail)[:300]}")
            token_data["mail_api_mode"] = self._detect_wryx_mail_api_mode(token_data)
            token_data["requested_scope"] = scope
            return token_data

        if last_error:
            raise last_error
        raise RuntimeError("微软 token endpoint 未返回 access_token")

    def _wryx_microsoft_token_request(self, provider, client_id, refresh_token, http_proxy=""):
        token_data = self._wryx_microsoft_token_data_request(
            provider,
            client_id,
            refresh_token,
            http_proxy=http_proxy,
        )
        return str(token_data.get("access_token") or "").strip()

    def _wryx_graph_api_request(self, provider, access_token, path, query=None, http_proxy="", timeout=None):
        base_url = self._get_wryx_configured_value(
            provider,
            "graph_api_base_url",
            "graph_api_base_url_config",
            "graph_api_base_url_envs",
            "https://graph.microsoft.com/v1.0",
        ).rstrip("/")
        if not base_url:
            raise RuntimeError("WRYX Graph API base_url 未配置")

        url = f"{base_url}/{str(path).lstrip('/')}"
        if query:
            url = f"{url}?{urllib.parse.urlencode(query)}"

        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {access_token}",
                "Prefer": 'outlook.body-content-type="text"',
                "User-Agent": "Mozilla/5.0",
            },
            method="GET",
        )

        request_timeout = _coerce_seconds(timeout, default=20, minimum=5, maximum=90)
        try:
            with self._open_wryx_url(request, timeout=request_timeout, http_proxy=http_proxy) as response:
                response_text = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            try:
                error_text = e.read().decode("utf-8", errors="replace")
            except Exception:
                error_text = str(e)
            raise RuntimeError(f"Graph 拉邮件失败: HTTP {e.code} {error_text[:300]}")
        except (TimeoutError, socket.timeout) as e:
            raise RuntimeError(f"Graph 拉邮件超时: {request_timeout:.0f}秒 {e}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"Graph 拉邮件网络请求失败: {e}")

        if not response_text.strip():
            return {}

        try:
            return json.loads(response_text)
        except json.JSONDecodeError:
            raise RuntimeError(f"Graph 拉邮件返回非 JSON 内容: {response_text[:300]}")

    def _wryx_outlook_rest_api_request(self, provider, access_token, path, query=None, http_proxy="", timeout=None):
        base_url = self._get_wryx_configured_value(
            provider,
            "outlook_rest_api_base_url",
            "outlook_rest_api_base_url_config",
            "outlook_rest_api_base_url_envs",
            "https://outlook.office.com/api/v2.0",
        ).rstrip("/")
        if not base_url:
            raise RuntimeError("WRYX Outlook REST API base_url 未配置")

        url = f"{base_url}/{str(path).lstrip('/')}"
        if query:
            url = f"{url}?{urllib.parse.urlencode(query)}"

        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {access_token}",
                "Prefer": 'outlook.body-content-type="text"',
                "User-Agent": "Mozilla/5.0",
            },
            method="GET",
        )

        request_timeout = _coerce_seconds(timeout, default=20, minimum=5, maximum=90)
        try:
            with self._open_wryx_url(request, timeout=request_timeout, http_proxy=http_proxy) as response:
                response_text = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            try:
                error_text = e.read().decode("utf-8", errors="replace")
            except Exception:
                error_text = str(e)
            raise RuntimeError(f"Outlook REST 拉邮件失败: HTTP {e.code} {error_text[:300]}")
        except (TimeoutError, socket.timeout) as e:
            raise RuntimeError(f"Outlook REST 拉邮件超时: {request_timeout:.0f}秒 {e}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"Outlook REST 拉邮件网络请求失败: {e}")

        if not response_text.strip():
            return {}

        try:
            return json.loads(response_text)
        except json.JSONDecodeError:
            raise RuntimeError(f"Outlook REST 拉邮件返回非 JSON 内容: {response_text[:300]}")

    def _normalize_wryx_graph_folder_id(self, mailbox):
        text = str(mailbox or "").strip()
        if not text:
            return "inbox"

        normalized = re.sub(r"[\s_-]+", "", text).lower()
        folder_aliases = {
            "in": "inbox",
            "inbox": "inbox",
            "收件箱": "inbox",
            "junk": "junkemail",
            "junkmail": "junkemail",
            "junkemail": "junkemail",
            "junkemailfolder": "junkemail",
            "spam": "junkemail",
            "垃圾箱": "junkemail",
            "垃圾邮件": "junkemail",
        }
        return folder_aliases.get(normalized, text)

    def _is_wryx_all_messages_mailbox(self, mailbox):
        normalized = re.sub(r"[\s_-]+", "", str(mailbox or "").strip()).lower()
        return normalized in {
            "all",
            "allmail",
            "allmessages",
            "messages",
            "memessages",
            "/memessages",
            "全部",
            "所有邮件",
        }

    def _fetch_wryx_graph_messages(self, provider, access_token, mailbox, http_proxy=""):
        try:
            top = int(provider.get("graph_mail_top") or 20)
        except Exception:
            top = 20
        top = min(max(top, 1), 50)
        request_timeout = self._get_wryx_mail_request_timeout_seconds(provider)

        if self._is_wryx_all_messages_mailbox(mailbox):
            payload = self._wryx_graph_api_request(
                provider,
                access_token,
                "/me/messages",
                {
                    "$top": top,
                    "$orderby": "receivedDateTime desc",
                    "$select": "subject,from,sender,bodyPreview,body,receivedDateTime",
                },
                http_proxy=http_proxy,
                timeout=request_timeout,
            )
            return self._normalize_wryx_messages_payload(payload)

        folder_id = self._normalize_wryx_graph_folder_id(mailbox)
        payload = self._wryx_graph_api_request(
            provider,
            access_token,
            f"/me/mailFolders/{urllib.parse.quote(folder_id, safe='')}/messages",
            {
                "$top": top,
                "$orderby": "receivedDateTime desc",
                "$select": "subject,from,sender,bodyPreview,body,receivedDateTime",
            },
            http_proxy=http_proxy,
            timeout=request_timeout,
        )
        return self._normalize_wryx_messages_payload(payload)

    def _fetch_wryx_outlook_rest_messages(self, provider, access_token, mailbox, http_proxy=""):
        try:
            top = int(provider.get("graph_mail_top") or 20)
        except Exception:
            top = 20
        top = min(max(top, 1), 50)
        request_timeout = self._get_wryx_mail_request_timeout_seconds(provider)

        if self._is_wryx_all_messages_mailbox(mailbox):
            payload = self._wryx_outlook_rest_api_request(
                provider,
                access_token,
                "/me/messages",
                {
                    "$top": top,
                    "$orderby": "ReceivedDateTime desc",
                    "$select": "Subject,From,Sender,BodyPreview,Body,ReceivedDateTime",
                },
                http_proxy=http_proxy,
                timeout=request_timeout,
            )
            return self._normalize_wryx_messages_payload(payload)

        folder_id = self._normalize_wryx_graph_folder_id(mailbox)
        payload = self._wryx_outlook_rest_api_request(
            provider,
            access_token,
            f"/me/mailfolders/{urllib.parse.quote(folder_id, safe='')}/messages",
            {
                "$top": top,
                "$orderby": "ReceivedDateTime desc",
                "$select": "Subject,From,Sender,BodyPreview,Body,ReceivedDateTime",
            },
            http_proxy=http_proxy,
            timeout=request_timeout,
        )
        return self._normalize_wryx_messages_payload(payload)

    def _normalize_wryx_text_response(self, text):
        value = html.unescape(str(text or ""))
        value = re.sub(r"<br\s*/?>", "\n", value, flags=re.IGNORECASE)
        value = re.sub(r"<[^>]+>", " ", value)
        return value.strip()

    def _looks_like_wryx_client_id(self, value):
        text = str(value or "").strip()
        if not text:
            return False
        if re.fullmatch(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", text):
            return True
        return bool("-" in text and re.fullmatch(r"[0-9a-fA-F-]{20,80}", text))

    def _parse_wryx_account_line(self, line):
        text = self._normalize_wryx_text_response(line)
        if not text:
            return None

        parts = [part.strip() for part in re.split(r"-{4,}", text) if part.strip()]
        if len(parts) < 4:
            return None

        email_index = None
        for index, part in enumerate(parts):
            if re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", part):
                email_index = index
                break

        if email_index is None or len(parts) - email_index < 4:
            return None

        email_value = parts[email_index]
        mailbox_password = parts[email_index + 1]
        third_value = parts[email_index + 2]
        fourth_value = parts[email_index + 3]

        if self._looks_like_wryx_client_id(third_value) and not self._looks_like_wryx_client_id(fourth_value):
            client_id = third_value
            refresh_token = fourth_value
        else:
            refresh_token = third_value
            client_id = fourth_value

        if not refresh_token or not client_id:
            return None

        return {
            "email": email_value,
            "password": mailbox_password,
            "refresh_token": refresh_token,
            "client_id": client_id,
            "raw_line": text,
        }

    def _parse_wryx_buy_response(self, response_text):
        normalized_text = self._normalize_wryx_text_response(response_text)
        if not normalized_text:
            raise RuntimeError("WRYX 取号接口返回空内容")

        try:
            data = json.loads(normalized_text)
        except Exception:
            data = None

        if isinstance(data, dict) and str(data.get("status")) == "0":
            raise RuntimeError(f"WRYX 取号失败: {data.get('msg') or data}")

        for line in normalized_text.splitlines():
            record = self._parse_wryx_account_line(line)
            if record:
                return record

        record = self._parse_wryx_account_line(normalized_text)
        if record:
            return record

        raise RuntimeError(f"WRYX 取号接口返回格式异常: {normalized_text[:300]}")

    def _format_wryx_account_record(self, record):
        return "----".join([
            str(record.get("email") or "").strip(),
            str(record.get("password") or "").strip(),
            str(record.get("client_id") or "").strip(),
            str(record.get("refresh_token") or "").strip(),
        ])

    def _reserve_imported_outlook_account(self):
        with DreaminaRegisterPlaywrightUSA._user_mail_lock:
            ACCOUNTS_DIR_PATH.mkdir(parents=True, exist_ok=True)
            if not USER_MAIL_FILE_PATH.exists():
                raise RuntimeError(f"未找到用户导入 Outlook 邮箱文件: {USER_MAIL_FILE_PATH}")

            try:
                raw_lines = USER_MAIL_FILE_PATH.read_text(
                    encoding="utf-8-sig",
                    errors="ignore",
                ).splitlines()
            except Exception as exc:
                raise RuntimeError(f"读取用户导入 Outlook 邮箱文件失败: {exc}") from exc

            selected_record = None
            remaining_lines = []
            seen_remaining_emails = set()

            for raw_line in raw_lines:
                record = self._parse_wryx_account_line(raw_line)
                if not record:
                    continue

                normalized_line = self._format_wryx_account_record(record)
                if selected_record is None:
                    selected_record = record
                    selected_record["raw_line"] = normalized_line
                    continue

                email_key = str(record.get("email") or "").strip().lower()
                if email_key in seen_remaining_emails:
                    continue
                seen_remaining_emails.add(email_key)
                remaining_lines.append(normalized_line)

            if selected_record is None:
                raise RuntimeError(f"{USER_MAIL_FILE_PATH} 中没有可用 Outlook 邮箱记录")

            try:
                USER_MAIL_FILE_PATH.write_text(
                    "".join(line + "\n" for line in remaining_lines),
                    encoding="utf-8",
                )
                with MAIL_USED_FILE_PATH.open("a", encoding="utf-8", newline="") as f:
                    f.write(selected_record["raw_line"] + "\n")
            except Exception as exc:
                raise RuntimeError(f"移动 Outlook 邮箱到 mail_used.txt 失败: {exc}") from exc

            return selected_record

    def _mark_imported_outlook_account_failed(self, record, reason):
        """把已预占但未完成注册的导入 Outlook 邮箱从已用池移到失败池。"""
        if not isinstance(record, dict):
            return False

        email = str(record.get("email") or "").strip().lower()
        if not email:
            return False

        normalized_line = str(record.get("raw_line") or "").strip()
        if not normalized_line:
            normalized_line = self._format_wryx_account_record(record)

        with DreaminaRegisterPlaywrightUSA._user_mail_lock:
            ACCOUNTS_DIR_PATH.mkdir(parents=True, exist_ok=True)

            used_lines = []
            if MAIL_USED_FILE_PATH.exists():
                try:
                    used_lines = MAIL_USED_FILE_PATH.read_text(
                        encoding="utf-8-sig",
                        errors="ignore",
                    ).splitlines()
                except Exception as exc:
                    raise RuntimeError(f"读取 mail_used.txt 失败: {exc}") from exc

            remaining_used_lines = []
            removed_from_used = False
            for raw_line in used_lines:
                used_record = self._parse_wryx_account_line(raw_line)
                used_email = str((used_record or {}).get("email") or "").strip().lower()
                if used_email == email:
                    removed_from_used = True
                    continue
                if raw_line.strip():
                    remaining_used_lines.append(raw_line.strip())

            failed_lines = []
            if MAIL_FAILED_FILE_PATH.exists():
                try:
                    failed_lines = MAIL_FAILED_FILE_PATH.read_text(
                        encoding="utf-8-sig",
                        errors="ignore",
                    ).splitlines()
                except Exception as exc:
                    raise RuntimeError(f"读取 mail_failed.txt 失败: {exc}") from exc

            failed_emails = set()
            normalized_failed_lines = []
            for raw_line in failed_lines:
                failed_record = self._parse_wryx_account_line(raw_line)
                failed_email = str((failed_record or {}).get("email") or "").strip().lower()
                if failed_email:
                    if failed_email in failed_emails:
                        continue
                    failed_emails.add(failed_email)
                if raw_line.strip():
                    normalized_failed_lines.append(raw_line.strip())

            if email not in failed_emails:
                normalized_failed_lines.append(normalized_line)

            try:
                MAIL_USED_FILE_PATH.write_text(
                    "".join(line + "\n" for line in remaining_used_lines),
                    encoding="utf-8",
                )
                MAIL_FAILED_FILE_PATH.write_text(
                    "".join(line + "\n" for line in normalized_failed_lines),
                    encoding="utf-8",
                )
            except Exception as exc:
                raise RuntimeError(f"移动 Outlook 邮箱到 mail_failed.txt 失败: {exc}") from exc

        if removed_from_used:
            logger.warning(
                f"[线程{self.thread_id}] Outlook 邮箱 {email} 未完成注册，已移入 mail_failed.txt，原因: {reason}"
            )
        else:
            logger.warning(
                f"[线程{self.thread_id}] Outlook 邮箱 {email} 标记失败但未在 mail_used.txt 中找到，原因: {reason}"
            )
        return True

    def _requeue_imported_outlook_account(self, record, reason):
        """把已预占但未进入收码阶段的 Outlook 邮箱放回可用池。"""
        if not isinstance(record, dict):
            return False

        email = str(record.get("email") or "").strip().lower()
        if not email:
            return False

        normalized_line = str(record.get("raw_line") or "").strip()
        if not normalized_line:
            normalized_line = self._format_wryx_account_record(record)

        with DreaminaRegisterPlaywrightUSA._user_mail_lock:
            ACCOUNTS_DIR_PATH.mkdir(parents=True, exist_ok=True)

            used_lines = []
            if MAIL_USED_FILE_PATH.exists():
                try:
                    used_lines = MAIL_USED_FILE_PATH.read_text(
                        encoding="utf-8-sig",
                        errors="ignore",
                    ).splitlines()
                except Exception as exc:
                    raise RuntimeError(f"读取 mail_used.txt 失败: {exc}") from exc

            remaining_used_lines = []
            removed_from_used = False
            for raw_line in used_lines:
                used_record = self._parse_wryx_account_line(raw_line)
                used_email = str((used_record or {}).get("email") or "").strip().lower()
                if used_email == email:
                    removed_from_used = True
                    continue
                if raw_line.strip():
                    remaining_used_lines.append(raw_line.strip())

            user_lines = []
            if USER_MAIL_FILE_PATH.exists():
                try:
                    user_lines = USER_MAIL_FILE_PATH.read_text(
                        encoding="utf-8-sig",
                        errors="ignore",
                    ).splitlines()
                except Exception as exc:
                    raise RuntimeError(f"读取 user_mail.txt 失败: {exc}") from exc

            user_emails = set()
            normalized_user_lines = []
            for raw_line in user_lines:
                user_record = self._parse_wryx_account_line(raw_line)
                user_email = str((user_record or {}).get("email") or "").strip().lower()
                if user_email:
                    if user_email in user_emails:
                        continue
                    user_emails.add(user_email)
                if raw_line.strip():
                    normalized_user_lines.append(raw_line.strip())

            if email not in user_emails:
                normalized_user_lines.append(normalized_line)

            try:
                MAIL_USED_FILE_PATH.write_text(
                    "".join(line + "\n" for line in remaining_used_lines),
                    encoding="utf-8",
                )
                USER_MAIL_FILE_PATH.write_text(
                    "".join(line + "\n" for line in normalized_user_lines),
                    encoding="utf-8",
                )
            except Exception as exc:
                raise RuntimeError(f"放回 Outlook 邮箱到 user_mail.txt 失败: {exc}") from exc

        if removed_from_used:
            logger.warning(
                f"[线程{self.thread_id}] Outlook 邮箱 {email} 未进入收码阶段，已放回 user_mail.txt，原因: {reason}"
            )
        else:
            logger.warning(
                f"[线程{self.thread_id}] Outlook 邮箱 {email} 放回 user_mail.txt 时未在 mail_used.txt 中找到，原因: {reason}"
            )
        return True

    def _is_wryx_no_stock_error(self, exc):
        text = str(exc or "").lower()
        no_stock_keywords = [
            "库存",
            "无号",
            "暂无",
            "没有",
            "不足",
            "售罄",
            "empty",
            "stock",
            "sold",
            "available",
        ]
        return any(keyword in text for keyword in no_stock_keywords)

    async def _buy_wryx_account_by_type(self, provider, account_type, card):
        response_text = await self._run_blocking_io(
            self._wryx_buy_api_request,
            provider,
            {
                "card": card,
                "type": account_type,
                "num": 1,
            },
        )
        return self._parse_wryx_buy_response(response_text)

    async def _get_temp_email_from_wryx_outlook(self, provider):
        """从用户导入的 Outlook 邮箱池预占一个邮箱。"""
        logger.debug(f"[线程{self.thread_id}] 正在从 user_mail.txt 预占 Outlook 邮箱")

        record = await self._run_blocking_io(self._reserve_imported_outlook_account)

        self.temp_email_id = record["client_id"]
        self.temp_email_client_id = record["client_id"]
        self.temp_email_refresh_token = record["refresh_token"]
        self.temp_email_auth_token = record["refresh_token"]
        self.temp_email_mailbox_password = record["password"]
        self.temp_email_fingerprint = "outlook-imported"
        self.temp_email_wryx_record = dict(record)

        logger.info(f"[线程{self.thread_id}] ✓ 已预占导入 Outlook 邮箱: {record['email']}")
        logger.debug(f"[线程{self.thread_id}] ✓ Outlook client_id: {self.temp_email_client_id}")
        return record["email"]

    def _get_wryx_mail_proxy_payload(self, provider):
        config = load_browser_config()
        socks5_proxy = (
            os.environ.get("WRYX_MAIL_SOCKS5_PROXY")
            or config.get("wryx_mail_socks5_proxy")
            or provider.get("socks5")
            or ""
        )
        http_proxy = (
            os.environ.get("WRYX_MAIL_HTTP_PROXY")
            or config.get("wryx_mail_http_proxy")
            or provider.get("http")
            or ""
        )

        payload = {}
        if str(socks5_proxy).strip():
            payload["socks5"] = str(socks5_proxy).strip()
        if str(http_proxy).strip():
            payload["http"] = str(http_proxy).strip()
        return payload

    def _normalize_wryx_messages_payload(self, payload):
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            value = payload.get("value")
            if isinstance(value, list):
                return value
            value = payload.get("data")
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                return [value]
            for key in ("messages", "items", "results"):
                value = payload.get(key)
                if isinstance(value, list):
                    return value
            if any(key in payload for key in ("subject", "send", "from", "html", "text", "body")):
                return [payload]
        return []

    def _wryx_message_to_email_item(self, message):
        if not isinstance(message, dict):
            return {
                "subject": "",
                "from_address": "",
                "content": str(message),
                "html_content": "",
            }

        subject = message.get("subject") or message.get("Subject") or message.get("title") or ""
        from_address = (
            message.get("send")
            or message.get("from_address")
            or message.get("fromEmail")
            or message.get("from_email")
            or message.get("sender")
            or message.get("Sender")
            or message.get("from")
            or message.get("From")
            or ""
        )
        if isinstance(from_address, dict):
            nested_address = from_address.get("emailAddress") or from_address.get("EmailAddress")
            if isinstance(nested_address, dict):
                from_address = nested_address
        graph_body = message.get("body") or message.get("Body") or ""
        graph_body_content = ""
        if isinstance(graph_body, dict):
            graph_body_content = graph_body.get("content") or graph_body.get("Content") or ""
        else:
            graph_body_content = graph_body
        content = (
            message.get("text")
            or message.get("content")
            or message.get("bodyPreview")
            or message.get("BodyPreview")
            or message.get("body_preview")
            or graph_body_content
            or message.get("bodyText")
            or message.get("BodyText")
            or message.get("body_text")
            or message.get("plain")
            or message.get("snippet")
            or message.get("preview")
            or ""
        )
        html_content = (
            message.get("html")
            or message.get("htmlContent")
            or message.get("HtmlContent")
            or message.get("html_content")
            or message.get("bodyHtml")
            or message.get("BodyHtml")
            or message.get("body_html")
            or graph_body_content
            or ""
        )

        return {
            "subject": self._stringify_mail_message_value(subject),
            "from_address": self._stringify_mail_message_value(from_address),
            "content": self._stringify_mail_message_value(content),
            "html_content": self._stringify_mail_message_value(html_content),
        }

    def _parse_wryx_message_received_time(self, message):
        if not isinstance(message, dict):
            return None

        for key in (
            "receivedDateTime",
            "ReceivedDateTime",
            "createdDateTime",
            "CreatedDateTime",
            "sentDateTime",
            "SentDateTime",
            "date",
            "Date",
            "time",
            "Time",
        ):
            value = message.get(key)
            if not value:
                continue

            text = str(value).strip()
            if not text:
                continue

            try:
                normalized = text.replace("Z", "+00:00")
                parsed = datetime.fromisoformat(normalized)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return parsed.timestamp()
            except Exception:
                pass

            try:
                return float(text)
            except Exception:
                continue

        return None

    def _is_wryx_message_after_verification_request(self, message, grace_seconds=120):
        if not self.verification_request_time:
            return True

        received_time = self._parse_wryx_message_received_time(message)
        if received_time is None:
            return True

        return received_time >= (float(self.verification_request_time) - grace_seconds)

    def _extract_verification_code_from_wryx_messages(self, messages):
        for message in messages[:30]:
            email_item = self._wryx_message_to_email_item(message)

            if not self._is_target_verification_email(email_item):
                loose_code = self._extract_verification_code_from_email(email_item)
                if loose_code:
                    logger.debug(
                        f"[线程{self.thread_id}] WRYX 忽略非 Dreamina/CapCut 邮件中的验证码候选 "
                        f"{loose_code}: {email_item.get('subject')}"
                    )
                continue

            if not self._is_wryx_message_after_verification_request(message):
                logger.debug(
                    f"[线程{self.thread_id}] WRYX 忽略早于本次请求的验证码邮件: {email_item.get('subject')}"
                )
                continue

            code = self._extract_verification_code_from_email(email_item, allow_loose=False)
            if code:
                return code

        return None

    async def _get_verification_code_from_wryx_outlook(self, provider):
        """通过 Microsoft 邮件 API 轮询 Outlook 收件箱和垃圾箱并提取验证码。"""
        client_id = self.temp_email_client_id or self.temp_email_id
        refresh_token = self.temp_email_refresh_token or self.temp_email_auth_token
        if not client_id or not refresh_token:
            raise RuntimeError("当前 WRYX Outlook 邮箱缺少 client_id 或 refresh_token，无法读取邮件")

        logger.debug(f"正在通过 WRYX Outlook API 获取验证码: {self.temp_email}")

        config = load_browser_config()
        max_attempts = int(_coerce_seconds(
            os.environ.get("WRYX_POLL_ATTEMPTS")
            or config.get("wryx_poll_attempts")
            or provider.get('poll_attempts')
            or 10,
            default=10,
            minimum=1,
            maximum=120,
        ))
        poll_interval = _coerce_seconds(
            os.environ.get("WRYX_POLL_INTERVAL_SECONDS")
            or config.get("wryx_poll_interval_seconds")
            or provider.get('poll_interval_seconds'),
            default=5,
            minimum=1,
            maximum=30,
        )
        mailboxes = _config_list(
            os.environ.get("WRYX_MAILBOXES")
            or config.get("wryx_mailboxes")
            or provider.get('mailboxes')
        ) or ['All', 'INBOX', 'Junk']
        http_proxy = self._get_wryx_graph_http_proxy(provider)
        last_error = None

        try:
            token_data = await self._run_blocking_io(
                self._wryx_microsoft_token_data_request,
                provider,
                client_id,
                refresh_token,
                http_proxy,
            )
            access_token = str(token_data.get("access_token") or "").strip()
            mail_api_mode = str(token_data.get("mail_api_mode") or "graph").strip().lower()
            if mail_api_mode == "outlook_rest":
                logger.info(f"[线程{self.thread_id}] WRYX Outlook 将使用 Outlook REST API 读取邮件")
            else:
                logger.info(f"[线程{self.thread_id}] WRYX Outlook 将使用 Microsoft Graph API 读取邮件")
        except Exception as e:
            self.last_verification_failure_reason = "wryx_outlook_token_error"
            logger.error(f"❌ WRYX Outlook 换取 access_token 失败: {e}")
            return None

        total_messages_seen = 0
        non_empty_mailboxes = set()
        for attempt in range(max_attempts):
            logger.debug(f"[尝试 {attempt + 1}/{max_attempts}] 检查 WRYX Outlook 验证码邮件...")

            for mailbox in mailboxes:
                try:
                    fetch_messages = (
                        self._fetch_wryx_outlook_rest_messages
                        if mail_api_mode == "outlook_rest"
                        else self._fetch_wryx_graph_messages
                    )
                    messages = await self._run_blocking_io(
                        fetch_messages,
                        provider,
                        access_token,
                        mailbox,
                        http_proxy,
                    )
                except Exception as e:
                    if mail_api_mode == "outlook_rest" and self._is_wryx_outlook_rest_auth_error(e):
                        last_error = e
                        logger.warning(
                            f"[线程{self.thread_id}] WRYX Outlook REST 拉取 {mailbox} 返回授权错误，"
                            f"自动切换 Microsoft Graph 重试: {e}"
                        )
                        mail_api_mode = "graph"
                        try:
                            messages = await self._run_blocking_io(
                                self._fetch_wryx_graph_messages,
                                provider,
                                access_token,
                                mailbox,
                                http_proxy,
                            )
                        except Exception as graph_error:
                            last_error = graph_error
                            logger.warning(
                                f"[线程{self.thread_id}] WRYX Outlook Graph 拉取 {mailbox} 失败，"
                                f"本轮继续等待: {graph_error}"
                            )
                            continue
                    else:
                        last_error = e
                        logger.warning(
                            f"[线程{self.thread_id}] WRYX Outlook 拉取 {mailbox} 失败，本轮继续等待: {e}"
                        )
                        continue

                if messages:
                    total_messages_seen += len(messages)
                    non_empty_mailboxes.add(str(mailbox))
                    logger.debug(f"[线程{self.thread_id}] WRYX Outlook {mailbox} 当前邮件数: {len(messages)}")
                    verification_code = self._extract_verification_code_from_wryx_messages(messages)
                    if verification_code:
                        logger.info(f"[线程{self.thread_id}] ✓ 获取验证码成功")
                        return verification_code

            if attempt < max_attempts - 1:
                await asyncio.sleep(poll_interval)

        if last_error:
            self.last_verification_failure_reason = "wryx_outlook_fetch_error"
            logger.error(f"❌ 已尝试 {max_attempts} 次仍未从 WRYX Outlook 收到验证码邮件，最后错误: {last_error}")
        else:
            self.last_verification_failure_reason = "wryx_outlook_no_code"
            if total_messages_seen:
                logger.error(
                    f"❌ 已尝试 {max_attempts} 次仍未从 WRYX Outlook 收到验证码邮件；"
                    f"期间读取到 {total_messages_seen} 封邮件，非空文件夹: {', '.join(sorted(non_empty_mailboxes))}"
                )
            else:
                logger.error(
                    f"❌ 已尝试 {max_attempts} 次仍未从 WRYX Outlook 收到验证码邮件；"
                    "Outlook REST/Graph 可读，但轮询范围内没有任何邮件"
                )
        return None

    def _get_mail_provider(self):
        """获取当前使用中的临时邮箱提供商。"""
        if self.temp_email_provider:
            provider = self._find_mail_provider_by_name(self.temp_email_provider)
            if provider and provider.get('enabled', True):
                return provider

        if self.forced_email_provider:
            provider = self._find_mail_provider_by_name(self.forced_email_provider)
            if provider and provider.get('enabled', True):
                return provider
            raise RuntimeError(f"强制邮箱源 {self.forced_email_provider} 不可用")

        if self.specified_email:
            provider = self._find_mail_provider_by_name(self.specified_email)
            if provider and provider.get('enabled', True):
                return provider
        active_providers = get_configured_mail_providers()
        if not active_providers:
            raise RuntimeError("browser_config.json 未配置可用的临时邮箱提供商")
        return active_providers[0]

    def _find_mail_provider_by_name(self, provider_name):
        normalized_name = _normalize_provider_weight_name(provider_name)
        for provider in TEMP_EMAIL_PROVIDERS:
            if provider.get('name') == normalized_name:
                return provider
        return None

    def _get_mail_provider_candidates(self):
        if self.forced_email_provider:
            provider = self._find_mail_provider_by_name(self.forced_email_provider)
            if provider and provider.get('enabled', True):
                return [provider]
            raise RuntimeError(f"强制邮箱源 {self.forced_email_provider} 不可用")

        if self.specified_email:
            active_provider_names = set(get_configured_mail_provider_names())
            provider = self._find_mail_provider_by_name(self.specified_email)
            if provider and provider.get('enabled', True) and provider.get('name') in active_provider_names:
                return [provider]
            logger.warning(f"指定临时邮箱 {self.specified_email} 当前不可用，回退到配置中的随机邮箱源")

        config = load_browser_config()
        active_providers = get_configured_mail_providers(config)
        if not active_providers:
            raise RuntimeError("没有可用的临时邮箱提供商，请检查 browser_config.json 的 email_enabled_providers/email_disabled_providers")

        return order_mail_providers_by_weight(active_providers, config)

    def _normalize_email_text(self, value):
        """将邮件文本和 HTML 统一转换为可匹配的纯文本。"""
        if value is None:
            return ""
        text = html.unescape(str(value))
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text)
        return text.strip()

    def _extract_verification_code_from_text(self, *values, allow_loose=True):
        """从一组文本中提取验证码。"""
        context_patterns = [
            r"your\s+verification\s+code\s*[:：]\s*([A-Z0-9]{6,8})",
            r"your\s+verification\s+code\s+is\s+([A-Z0-9]{6,8})",
            r"verification code\s*(?:is|[:：])?\s*([A-Z0-9]{6,8})",
            r"([A-Z0-9]{6,8})\s+is\s+your\s+verification\s+code",
            r"one[-\s]?time\s+(?:code|password|passcode)\s*(?:is|[:：])?\s*([A-Z0-9]{6,8})",
            r"(?:security|confirmation|confirm|login|sign[-\s]?up)\s+code\s*(?:is|[:：])?\s*([A-Z0-9]{6,8})",
            r"(?:code\s+(?:de|di|of|for)\s+(?:v[ée]rification|verification|confirmation|confirmaci[oó]n|verifica(?:ci[oó]n|ção)|verifica)|"
            r"c[oó]digo\s+de\s+verifica(?:ci[oó]n|ção)|"
            r"codice\s+di\s+verifica|"
            r"best[aä]tigungscode|verifizierungscode|"
            r"verificatiecode|"
            r"kod\s+weryfikacyjny|"
            r"code\s+de\s+s[ée]curit[ée])"
            r"\s*(?:is|est|es|[eéè]|[:：])?\s*([A-Z0-9]{6,8})",
            r"(?:votre|vos|su|seu|il\s+tuo|dein|uw)\s+"
            r"(?:code|c[oó]digo|codice|best[aä]tigungscode|verificatiecode)"
            r"\s*(?:(?:est|es|[eéè]|is)|[:：])\s*([A-Z0-9]{6,8})",
            r"验证码\s*(?:是|为|:)?\s*([A-Z0-9]{6,8})",
            r"code\s*(?:is|[:：])\s*([A-Z0-9]{6,8})",
        ]
        loose_patterns = [
            r"\b([A-Z0-9]{6})\b",
        ]
        patterns = context_patterns + (loose_patterns if allow_loose else [])

        for value in values:
            text = self._normalize_email_text(value)
            if not text:
                continue
            upper_text = text.upper()
            for pattern in patterns:
                match = re.search(pattern, upper_text, re.IGNORECASE)
                if match:
                    code = match.group(1).upper()
                    if self._is_plausible_verification_code(code):
                        return code
        return None

    def _is_plausible_verification_code(self, code):
        """过滤页面 UI 文案被宽松验证码正则误识别的情况。"""
        if not code:
            return False

        normalized = str(code).strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{6,8}", normalized):
            return False

        blocked_words = {
            "CREATE",
            "ACCOUNT",
            "EMAILS",
            "INBOX",
            "SELECT",
            "PUBLIC",
            "PRIVACY",
            "DREAMINA",
            "CAPCUT",
            "SEEDANCE",
            "WELCOME",
            "VERIFY",
            "BUTTON",
            "DOMAIN",
            "CUSTOM",
            "TEMPMAIL",
            "REFRESH",
            "MESSAGE",
            "MESSAGES",
            "CONTENT",
            "CONTENTS",
            "FEATURE",
            "FEATURES",
            "SERVICE",
            "PROTECT",
            "ADVANCED",
            "INVALID",
            "SUCCESS",
            "FAILURE",
            "LOADING",
            "EXAMPLE",
            "SIGNUP",
            "LOGIN",
            "LOGOUT",
            "SEARCH",
            "FILTER",
            "COMPTE",
            "NOUVEL",
            "DONNEES",
            "ACCESS",
            "MICROSOFT",
            "SECURITY",
            "WARNING",
            "NOTICE",
        }
        return normalized not in blocked_words

    def _is_target_verification_email(self, email_item):
        """判断邮件是否像 Dreamina/CapCut 的验证码邮件。"""
        combined_text = " ".join(
            self._normalize_email_text(email_item.get(key))
            for key in ("subject", "from_address", "content", "html_content")
        ).lower()
        if not combined_text:
            return False

        target_keywords = ("dreamina", "seedance", "capcut", "bytedance", "byteoversea")
        return any(keyword in combined_text for keyword in target_keywords)

    def _extract_verification_code_from_email(self, email_item, allow_loose=True):
        """从邮件对象中提取验证码。"""
        return self._extract_verification_code_from_text(
            email_item.get("subject"),
            email_item.get("content"),
            email_item.get("html_content"),
            email_item.get("from_address"),
            allow_loose=allow_loose,
        )

    async def close_popups(self, page, max_attempts=3):
        """关闭页面弹窗（尝试点击关闭按钮）
        
        Args:
            page: Playwright页面对象
            max_attempts: 最多尝试次数
        
        Returns:
            bool: 是否成功关闭所有弹窗
        """
        try:
            logger.info("开始检测并关闭弹窗...")
            
            for attempt in range(1, max_attempts + 1):
                logger.info(f"第 {attempt} 次检查弹窗...")
                
                # 优先查找关闭按钮（而不是弹窗容器）
                close_button_selectors = [
                    # 关闭按钮选择器（优先级从高到低）
                    "button[aria-label='Close']",
                    "button[aria-label='close']",
                    "button[class*='close-btn']",
                    "button[class*='close']",
                    "div[class*='close-icon']",
                    "div[class*='close-btn']",
                    "button:has-text('×')",
                    "button:has-text('✕')",
                    "*[class*='close-icon']",
                    # 查找明确的弹窗内关闭按钮
                    "div[role='dialog'] button[class*='close']",
                    "div[class*='modal'] button[class*='close']",
                    "div[class*='popup'] button[class*='close']"
                ]
                
                close_button_found = False
                
                for idx, selector in enumerate(close_button_selectors, 1):
                    try:
                        # 查找关闭按钮
                        close_button = await page.query_selector(selector)
                        if close_button:
                            is_visible = await close_button.is_visible()
                            if is_visible:
                                logger.info(f"✓ 发现关闭按钮（选择器{idx}）: {selector}")
                                try:
                                    # 尝试点击关闭按钮
                                    await close_button.click(timeout=3000)
                                    logger.info(f"✓ 成功点击关闭按钮")
                                    close_button_found = True
                                    await asyncio.sleep(1)  # 等待弹窗关闭动画
                                    await self.save_screenshot(page, f"13_popup_closed_attempt_{attempt}")
                                    break
                                except Exception as e:
                                    logger.debug(f"点击关闭按钮失败: {e}")
                                    continue
                    except Exception as e:
                        logger.debug(f"选择器{idx}失败: {e}")
                        continue
                
                if close_button_found:
                    # 关闭了一个弹窗，继续检查是否还有其他弹窗
                    logger.info("已关闭一个弹窗，继续检查...")
                    await asyncio.sleep(1)
                else:
                    # 没有找到关闭按钮，认为没有弹窗
                    logger.info(f"✓✓✓ 第 {attempt} 次检查：未发现弹窗，页面正常！")
                    return True
            
            # 达到最大尝试次数，不再继续
            logger.info(f"已尝试 {max_attempts} 次关闭弹窗，继续执行...")
            return True
            
        except Exception as e:
            logger.error(f"关闭弹窗过程出错: {e}")
            return True  # 即使出错也继续执行

    async def handle_dreamina_error_popup(self, page, context_label="页面", max_attempts=2):
        """处理 Dreamina 页面上的 'Something went wrong' 错误弹窗。"""
        try:
            for attempt in range(1, max_attempts + 1):
                popup_visible = False
                try:
                    popup_title = page.locator("text=\"Something went wrong\"").first
                    popup_message = page.locator("text=\"Refresh the page and try again\"").first
                    popup_visible = (
                        (await popup_title.count() > 0 and await popup_title.is_visible())
                        or (await popup_message.count() > 0 and await popup_message.is_visible())
                    )
                except Exception:
                    popup_visible = False

                if not popup_visible:
                    return False

                logger.warning(
                    f"[线程{self.thread_id}] {context_label}检测到 Something went wrong 弹窗，尝试恢复 ({attempt}/{max_attempts})"
                )

                refreshed = False
                refresh_selectors = [
                    "div[role='dialog'] button:has-text('Refresh')",
                    "button:has-text('Refresh')",
                    "text=\"Refresh\"",
                ]
                for selector in refresh_selectors:
                    try:
                        refresh_button = page.locator(selector).first
                        if await refresh_button.count() == 0 or not await refresh_button.is_visible():
                            continue
                        await refresh_button.click(timeout=5000, force=True)
                        refreshed = True
                        logger.info(f"[线程{self.thread_id}] 已点击错误弹窗 Refresh 按钮: {selector}")
                        break
                    except Exception:
                        continue

                if not refreshed:
                    try:
                        buttons = await page.query_selector_all("button")
                        for button in buttons:
                            try:
                                text = ((await button.inner_text()) or "").strip()
                                if "Refresh" not in text:
                                    continue
                                if not await button.is_visible():
                                    continue
                                await button.click(timeout=5000)
                                refreshed = True
                                logger.info(f"[线程{self.thread_id}] 已通过按钮文本匹配点击 Refresh")
                                break
                            except Exception:
                                continue
                    except Exception:
                        pass

                if not refreshed:
                    try:
                        refreshed = bool(await page.evaluate(
                            """() => {
                                const buttons = Array.from(document.querySelectorAll('button'));
                                const target = buttons.find((btn) => (btn.innerText || '').includes('Refresh'));
                                if (!target) {
                                    return false;
                                }
                                target.click();
                                return true;
                            }"""
                        ))
                        if refreshed:
                            logger.info(f"[线程{self.thread_id}] 已通过页面脚本文本匹配点击 Refresh")
                    except Exception:
                        pass

                if not refreshed:
                    logger.warning(f"[线程{self.thread_id}] 未找到 Refresh 按钮，改为直接刷新页面")
                    await page.reload(timeout=45000, wait_until="domcontentloaded")

                await asyncio.sleep(3)

            return True
        except Exception as e:
            logger.warning(f"[线程{self.thread_id}] 处理 Something went wrong 弹窗失败: {e}")
            return False
    
    async def get_credits(self, page):
        """获取账号积分数字
        
        Args:
            page: Playwright页面对象
        
        Returns:
            str: 积分数字，获取失败返回None
        """
        try:
            logger.info("开始获取账号积分...")
            
            # 使用多种选择器尝试获取积分
            credit_selectors = [
                # 用户指定的XPath
                "xpath=//div[contains(@class, 'credit-display-container')]//div[1]",
                # 备选方案
                "div.credit-display-container div:first-child",
                "div[class*='credit-display-container'] div:first-child",
                "*[class*='credit-display'] div:first-child",
                "*[class*='credit'] div:first-child",
                # 更多备选选择器
                "xpath=//*[contains(@class, 'credit')]",
                "xpath=//*[contains(text(), 'credit') or contains(text(), 'Credit')]",
                "xpath=//*[contains(text(), '积分')]",
            ]

            for round_index in range(1, 4):
                for idx, selector in enumerate(credit_selectors, 1):
                    try:
                        logger.info(f"  尝试积分选择器{idx}: {selector[:50]}...")

                        # 等待元素出现（最多5秒）
                        credit_elem = await page.wait_for_selector(selector, timeout=5000, state='visible')

                        if credit_elem:
                            # 获取文本内容
                            credit_text = await credit_elem.text_content()
                            credit_text = credit_text.strip() if credit_text else ""

                            # 提取数字
                            numbers = re.findall(r'\d+', credit_text)
                            if numbers:
                                credits = numbers[0]  # 取第一个数字
                                logger.info(f"✓✓✓ 成功获取积分: {credits}")
                                await self.save_screenshot(page, "14_credits_found")
                                return credits
                            else:
                                logger.debug(f"  元素文本中无数字: '{credit_text}'")

                    except Exception as e:
                        logger.debug(f"  选择器{idx}失败: {e}")
                        continue

                if round_index < 3:
                    try:
                        await page.wait_for_load_state("networkidle", timeout=8000)
                    except Exception:
                        pass
                    await asyncio.sleep(2)
            
            logger.warning("⚠️ 未能获取积分信息，将保存账号密码（不含积分）")
            await self.save_screenshot(page, "14_credits_not_found")
            return None
            
        except Exception as e:
            logger.error(f"获取积分失败: {e}")
            return None

    async def _click_explore_nav(self, page):
        """在 home 页确保左侧 Explore 入口处于当前视图。"""
        explore_selectors = [
            "[aria-label='Explore']",
            "div[role='menuitem']:has-text('Explore')",
            "button:has-text('Explore')",
            "a:has-text('Explore')",
            "div.lv-menu-item:has-text('Explore')",
            "text=\"Explore\"",
        ]
        clicked = await self._click_first_selector_quality(
            page,
            explore_selectors,
            "Explore入口",
            timeout=5000,
        )
        if clicked:
            await asyncio.sleep(1)
        else:
            logger.debug("未找到 Explore 入口，继续在当前 home 视图读取 AI Video 所需积分")
        return clicked

    async def _select_ai_video_mode(self, page):
        """切换到 AI Video 模式。"""
        combo_selectors = [
            "div.toolbar-R63iL0 [role='combobox']",
            "div.toolbar-R63iL0 div.lv-select[role='combobox']",
            "div[class*='toolbar'] [role='combobox']",
            "div.type-home-select-wZiQ9m div.home-type-select-option-LGlKrb.active-KVTEez",
            "div.type-home-select-wZiQ9m",
            "div[class*='type-home-select']",
            "div[class*='home-type-select']:has-text('AI Video')",
            "div:has-text('Start Creating With') [role='combobox']",
        ]
        option_selectors = [
            "li[role='option']:has-text('AI Video')",
            "div.type-home-select-dropdown-UN0zcD div.home-type-select-option-LGlKrb:has-text('AI Video')",
            "div[class*='type-home-select-dropdown'] div[class*='home-type-select-option']:has-text('AI Video')",
            "div[class*='home-type-select-option']:has-text('AI Video')",
            "[role='option']:has-text('AI Video')",
            "div.lv-select-popup [role='option']:has-text('AI Video')",
            "div.lv-select-dropdown div:has-text('AI Video')",
            "text=\"AI Video\"",
        ]

        combo_clicked = False
        for selector in combo_selectors:
            try:
                combo = page.locator(selector).first
                if await combo.count() == 0:
                    continue
                expanded = (await combo.get_attribute("aria-expanded") or "").lower() == "true"
                if not expanded:
                    try:
                        await combo.click(force=True, timeout=5000)
                    except Exception:
                        pass
                    expanded = (await combo.get_attribute("aria-expanded") or "").lower() == "true"

                if not expanded:
                    combo_handle = await combo.element_handle()
                    if combo_handle:
                        await page.evaluate("(el) => el.click()", combo_handle)
                        await asyncio.sleep(0.5)
                        expanded = (await combo.get_attribute("aria-expanded") or "").lower() == "true"

                combo_clicked = True
                logger.info(f"✓ 已点击 AI Agent/AI Video 选择框: {selector}")
                await asyncio.sleep(0.5)
                break
            except Exception as e:
                logger.debug(f"点击 AI Agent/AI Video 选择框失败 {selector}: {e}")

        option_clicked = False
        for selector in option_selectors:
            try:
                option = page.locator(selector).first
                if await option.count() == 0:
                    continue
                option_text = ((await option.inner_text()) or "").strip()
                if "AI Video" not in option_text:
                    continue
                option_handle = await option.element_handle()
                if option_handle:
                    await page.evaluate("(el) => el.click()", option_handle)
                else:
                    await option.click(force=True, timeout=5000)

                await asyncio.sleep(1)
                option_clicked = True

                current_label = ""
                try:
                    current_label = (
                        (await page.locator(
                            "div.toolbar-R63iL0 [role='combobox'], "
                            "div[class*='toolbar'] [role='combobox'], "
                            "div[class*='type-home-select']"
                        ).first.inner_text()) or ""
                    ).strip()
                except Exception:
                    current_label = ""

                logger.info(f"✓ 已选择 AI Video: {selector}")
                break
            except Exception as e:
                logger.debug(f"选择 AI Video 失败 {selector}: {e}")

        try:
            current_label = (
                (await page.locator(
                    "div.toolbar-R63iL0 [role='combobox'], "
                    "div[class*='toolbar'] [role='combobox'], "
                    "div[class*='type-home-select']"
                ).first.inner_text()) or ""
            ).strip()
            if "AI Video" in current_label:
                return True
        except Exception:
            pass

        if combo_clicked and not option_clicked:
            logger.info("AI Video 已处于当前模式，继续读取所需积分")

        return combo_clicked or option_clicked

    async def _read_ai_video_required_credits(self, page):
        """读取 AI Video 右侧闪光图标旁的所需积分。"""
        direct_selectors = [
            "div.toolbar-actions-VllhGj",
            "div.commercial-button-content-EG7fSq",
            "div[class*='toolbar']:has-text('AI Video')",
        ]
        for selector in direct_selectors:
            try:
                element = page.locator(selector).first
                if await element.count() == 0:
                    continue
                text = ((await element.inner_text()) or "").strip()
                numbers = re.findall(r"\d+", text)
                if numbers:
                    return numbers[-1]
            except Exception as e:
                logger.debug(f"读取所需积分失败 {selector}: {e}")

        try:
            extracted = await page.evaluate(
                """() => {
                    const toolbar = document.querySelector('.toolbar-R63iL0')
                        || Array.from(document.querySelectorAll('div[class*="toolbar"]'))
                            .find((el) => (el.innerText || '').includes('AI Video'));

                    const isVisible = (el) => {
                        const style = window.getComputedStyle(el);
                        const rect = el.getBoundingClientRect();
                        return style && style.visibility !== 'hidden' && style.display !== 'none' && rect.width > 0 && rect.height > 0;
                    };

                    if (toolbar) {
                        const toolbarText = (toolbar.innerText || '').trim();
                        const pureNumberLines = toolbarText
                            .split(/\\n+/)
                            .map((item) => item.trim())
                            .filter((item) => /^\\d+$/.test(item));
                        if (pureNumberLines.length) {
                            return pureNumberLines[pureNumberLines.length - 1];
                        }

                        const toolbarCandidates = Array.from(toolbar.querySelectorAll('div, span, button'))
                            .filter((el) => isVisible(el))
                            .map((el) => {
                                const text = (el.innerText || '').trim();
                                const rect = el.getBoundingClientRect();
                                return {
                                    text,
                                    x: rect.x,
                                    width: rect.width,
                                };
                            })
                            .filter((item) => /^\\d+$/.test(item.text) && item.x > window.innerWidth * 0.7)
                            .sort((a, b) => b.x - a.x);

                        if (toolbarCandidates.length) {
                            return toolbarCandidates[0].text;
                        }
                    }

                    const pageCandidates = Array.from(document.querySelectorAll('div, span, button'))
                        .filter((el) => isVisible(el))
                        .map((el) => {
                            const text = (el.innerText || '').trim();
                            const rect = el.getBoundingClientRect();
                            return {
                                text,
                                x: rect.x,
                                y: rect.y,
                                width: rect.width,
                            };
                        })
                        .filter((item) => /^\\d+$/.test(item.text) && item.x > window.innerWidth * 0.65 && item.y < window.innerHeight * 0.65)
                        .sort((a, b) => b.x - a.x);

                    return pageCandidates.length ? pageCandidates[0].text : '';
                }"""
            )
            numbers = re.findall(r"\d+", str(extracted or ""))
            if numbers:
                return numbers[-1]
        except Exception as e:
            logger.debug(f"通过页面脚本读取所需积分失败: {e}")

        return None

    async def _get_generate_toolbar_text(self, page):
        """获取 generate 页底部工具栏文本，用于调试当前模式与右侧积分值。"""
        toolbar_selectors = [
            "div.toolbar-R63iL0",
            "div[class*='toolbar']",
        ]
        for selector in toolbar_selectors:
            try:
                toolbar = page.locator(selector).first
                if await toolbar.count() == 0:
                    continue
                text = ((await toolbar.inner_text()) or "").strip()
                if text:
                    return text
            except Exception:
                continue
        return ""

    async def get_ai_video_required_credits(self, page):
        """在 home 页通过 Explore 的 AI Video 快速入口读取所需积分。"""
        try:
            logger.info("第十七步：获取 AI Video 所需积分")
            target_url = "https://dreamina.capcut.com/ai-tool/home?type=video&workspace=0"

            for attempt in range(1, 3):
                try:
                    current_url = page.url or ""
                    needs_navigation = (
                        "/ai-tool/home" not in current_url
                        or "type=video" not in current_url
                        or "workspace=0" not in current_url
                    )
                    if needs_navigation or attempt > 1:
                        logger.info(f"第十七步：第 {attempt} 次进入 Explore AI Video 所需积分页面")
                        try:
                            await page.goto(target_url, timeout=30000, wait_until="domcontentloaded")
                        except Exception as goto_error:
                            logger.warning(f"⚠️ 第 {attempt} 次跳转 home 页面较慢: {goto_error}")
                        await asyncio.sleep(3 if attempt == 1 else 2)

                    await self.close_popups(page, max_attempts=2)
                    await self._click_explore_nav(page)

                    try:
                        await page.wait_for_selector(
                            "div.toolbar-R63iL0, div[class*='toolbar'], div[class*='type-home-select']",
                            timeout=8000,
                        )
                    except Exception:
                        logger.warning(f"⚠️ 第 {attempt} 次未等到 AI Video 快速工具栏出现，继续尝试切换")

                    await self._select_ai_video_mode(page)
                    await asyncio.sleep(1)

                    required_credits = await self._read_ai_video_required_credits(page)
                    if required_credits is not None:
                        logger.info(f"✓ 读取到 AI Video 所需积分: {required_credits}")
                        await self.save_screenshot(page, "16_ai_video_required_credits")
                        return required_credits

                    toolbar_text = await self._get_generate_toolbar_text(page)
                    logger.warning(
                        f"⚠️ 第 {attempt} 次未读取到 AI Video 所需积分，当前URL: {page.url}，"
                        f"当前工具栏: {toolbar_text[:120] if toolbar_text else '空'}"
                    )

                    if attempt < 2:
                        try:
                            await page.reload(timeout=30000, wait_until="domcontentloaded")
                            await asyncio.sleep(2)
                        except Exception as reload_error:
                            logger.warning(f"⚠️ 第 {attempt} 次刷新 home 页面失败: {reload_error}")
                except Exception as attempt_error:
                    logger.warning(f"⚠️ 第 {attempt} 次获取 AI Video 所需积分失败: {attempt_error}")

            logger.warning("⚠️ 未读取到 AI Video 所需积分")
            await self.save_screenshot(page, "16_ai_video_required_credits_not_found")
            return None
        except Exception as e:
            logger.error(f"获取 AI Video 所需积分失败: {e}")
            return None

    async def get_sessionid(self, context, max_wait_seconds=30, poll_interval=2):
        """获取sessionid
        
        Args:
            context: Playwright浏览器上下文对象
            max_wait_seconds: 最长等待秒数
            poll_interval: 轮询间隔秒数
        
        Returns:
            str: sessionid字符串，获取失败返回None
        """
        try:
            logger.info("开始获取sessionid...")
            deadline = time.time() + max(0, float(max_wait_seconds or 0))
            last_cookie_count = 0

            while True:
                cookies = await context.cookies()
                last_cookie_count = len(cookies or [])

                for cookie in cookies or []:
                    if cookie.get('name', '').lower() == 'sessionid' and cookie.get('value'):
                        sessionid = cookie['value']
                        logger.info(f"✓✓✓ 成功获取sessionid: {sessionid}")
                        return sessionid

                if time.time() >= deadline:
                    break

                await asyncio.sleep(max(0.5, float(poll_interval or 2)))

            if last_cookie_count <= 0:
                logger.warning("⚠️ 未获取到Cookie")
            else:
                logger.warning("⚠️ 未找到sessionid")
            return None
            
        except Exception as e:
            logger.error(f"获取sessionid失败: {e}")
            return None

    async def _read_sessionid_cookie_with_cdp(self, page):
        """Read sessionid via current page CDP without navigating or refreshing."""
        cdp_session = None
        try:
            cdp_session = await page.context.new_cdp_session(page)
            try:
                payload = await cdp_session.send("Network.getAllCookies")
            except Exception:
                await cdp_session.send("Network.enable")
                payload = await cdp_session.send("Network.getAllCookies")

            return select_preferred_sessionid_cookie_value(payload.get("cookies") or [])
        except Exception as e:
            logger.debug(f"[线程{self.thread_id}] CDP 读取 sessionid 失败: {e}")
            return None
        finally:
            if cdp_session is not None:
                try:
                    await cdp_session.detach()
                except Exception:
                    pass

    async def wait_for_registration_sessionid_cookie(self, page, max_wait_seconds=15, poll_interval=1):
        """Wait briefly for registration sessionid using only current-page CDP cookies."""
        deadline = time.monotonic() + max(0.0, float(max_wait_seconds or 0))
        logger.info(
            f"[线程{self.thread_id}] 轻量 CDP Cookie 读取 sessionid，最多等待 {max_wait_seconds:.0f} 秒"
        )

        while True:
            sessionid = await self._read_sessionid_cookie_with_cdp(page)
            if sessionid:
                logger.info(f"[线程{self.thread_id}] ✓ CDP 已读取到 sessionid")
                return sessionid

            if time.monotonic() >= deadline:
                break

            await asyncio.sleep(max(0.5, float(poll_interval or 1)))

        logger.warning(f"[线程{self.thread_id}] 轻量 CDP Cookie 读取超时，sessionid 留空保存")
        return None
    
    async def check_network(self, context):
        """检测网络连接是否正常
        
        Args:
            context: Playwright浏览器上下文对象
        
        Returns:
            bool: 网络连接是否正常
        """
        try:
            logger.info("正在检测网络连接...")
            page = await context.new_page()
            
            # 测试访问目标网站
            try:
                await page.goto('https://dreamina.capcut.com', timeout=60000)
                logger.info("✓ 网络连接正常，可以访问目标网站")
                await page.close()
                return True
            except Exception as e:
                error_msg = str(e)
                logger.error("❌ 网络连接测试失败")
                
                if 'ERR_CONNECTION_CLOSED' in error_msg or 'ERR_CONNECTION_RESET' in error_msg:
                    logger.error("   原因：连接被关闭或重置")
                    logger.error("   可能需要：")
                    logger.error("     1. 使用VPN或代理")
                    logger.error("     2. 检查防火墙设置")
                    logger.error("     3. 检查网络是否稳定")
                elif 'ERR_NAME_NOT_RESOLVED' in error_msg:
                    logger.error("   原因：DNS解析失败")
                    logger.error("   建议：更换DNS服务器（如8.8.8.8或114.114.114.114）")
                elif 'timeout' in error_msg.lower():
                    logger.error("   原因：连接超时")
                    logger.error("   建议：检查网络速度，或使用VPN")
                else:
                    logger.error(f"   详细错误：{error_msg[:200]}")
                
                await page.close()
                return False
                
        except Exception as e:
            logger.error(f"网络检测过程出错: {e}")
            return False

    async def _launch_detached_chrome_and_connect(self, playwright):
        """显示模式下启动独立 Chromium 系浏览器，并通过 CDP 接管，便于线程结束后浏览器继续保留。"""
        browser_executable = CHROME_PATH
        browser_name = BROWSER_DISPLAY_NAME or "配置浏览器"
        extension_required = self.should_load_auto_login_extension()
        if extension_required:
            if not browser_executable:
                browser_executable = resolve_extension_compatible_chromium_path(
                    playwright,
                    include_system_chrome=True,
                )
                browser_name = "扩展兼容 Chromium"
        elif not browser_executable:
            browser_executable = resolve_extension_compatible_chromium_path(playwright)
            browser_name = "内置Playwright Chromium"

        if not browser_executable:
            raise RuntimeError("未找到可加载扩展的 Chromium 浏览器，无法使用分离浏览器模式")

        extension_dir = self.get_auto_login_extension_dir(required=extension_required)

        LOGIN_BROWSER_PROFILES_DIR.mkdir(exist_ok=True)
        profile_token = hashlib.md5(
            f"{self.thread_id}-{self.temp_email}-{time.time()}".encode("utf-8")
        ).hexdigest()[:12]
        profile_dir = LOGIN_BROWSER_PROFILES_DIR / profile_token
        profile_dir.mkdir(parents=True, exist_ok=True)
        if not write_chromium_no_password_prompt_prefs(profile_dir):
            logger.debug(f"[线程{self.thread_id}] 写入关闭保存密码提示配置失败，继续启动浏览器")

        debug_port = get_free_tcp_port()
        chrome_args = [
            browser_executable,
            f"--remote-debugging-port={debug_port}",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-popup-blocking",
            "--disable-notifications",
            "--disable-save-password-bubble",
            "--disable-password-generation",
            "--password-store=basic",
            "--disable-features=PasswordManagerOnboarding,PasswordLeakDetection,AutofillServerCommunication",
            "--new-window",
        ]
        chrome_args.extend(build_private_browser_args(browser_executable, browser_name))
        chrome_args.append("about:blank")

        if self.current_proxy_config:
            proxy_server = self.current_proxy_config.get("server")
            if proxy_server:
                chrome_args.append(f"--proxy-server={proxy_server}")
            if self.current_proxy_config.get("username") or self.current_proxy_config.get("password"):
                logger.warning(
                    f"[线程{self.thread_id}] 分离浏览器模式不支持自动注入代理账号密码，建议使用无认证代理或隐藏窗口模式"
                )

        if extension_dir:
            extension_path = str(extension_dir)
            chrome_args.extend(
                [
                    "--enable-extensions",
                    f"--disable-extensions-except={extension_path}",
                    f"--load-extension={extension_path}",
                ]
            )
            logger.info(f"[线程{self.thread_id}] 显示模式已启用无水印下载扩展: {extension_path}")

        creation_flags = 0
        if os.name == "nt":
            creation_flags |= getattr(subprocess, "DETACHED_PROCESS", 0)
            creation_flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

        logger.info(f"[线程{self.thread_id}] 正在启动分离{browser_name}窗口，调试端口: {debug_port}")
        detached_process = subprocess.Popen(
            chrome_args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )

        if not wait_for_cdp_endpoint(debug_port, timeout=20):
            try:
                detached_process.terminate()
            except Exception:
                pass
            raise RuntimeError(f"等待分离{browser_name}调试端口超时")

        browser = await playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{debug_port}")
        self.detached_browser_process = detached_process
        self.detached_browser_port = debug_port
        self.detached_browser_profile_dir = profile_dir
        self.update_runtime_handles(browser=browser)

        context = None
        for _ in range(20):
            if browser.contexts:
                context = browser.contexts[0]
                break
            await asyncio.sleep(0.5)

        if context is None:
            raise RuntimeError(f"未获取到分离{browser_name}上下文")

        self.update_runtime_handles(context=context)

        main_page = None
        for _ in range(20):
            if context.pages:
                for page in context.pages:
                    if "dreamina.capcut.com" in (page.url or ""):
                        main_page = page
                        break
                if main_page is None:
                    main_page = context.pages[0]
                if main_page is not None:
                    break
            await asyncio.sleep(0.5)

        if main_page is None:
            main_page = await context.new_page()

        try:
            await main_page.bring_to_front()
        except Exception:
            pass

        return browser, context, main_page

    def _extract_roxy_cdp_ws(self, data, dir_id):
        if isinstance(data, dict):
            ws = str(data.get("ws") or data.get("webSocketDebuggerUrl") or "").strip()
            if ws:
                return ws
        if isinstance(data, list):
            for item in data:
                if not isinstance(item, dict):
                    continue
                if str(item.get("dirId") or "").strip() != str(dir_id):
                    continue
                ws = str(item.get("ws") or item.get("webSocketDebuggerUrl") or "").strip()
                if ws:
                    return ws
        return ""

    async def _connect_roxy_browser(self, playwright, lease):
        """Open or attach a Roxy profile and return its existing context/page."""
        logger.info(
            f"[线程{self.thread_id}] 正在打开 Roxy 窗口: {lease.window_name or lease.dir_id} ({lease.dir_id})"
        )
        data = lease.client.open_browser(
            lease.workspace_id,
            lease.dir_id,
            force_open=lease.force_open,
        )
        cdp_ws = self._extract_roxy_cdp_ws(data, lease.dir_id)
        if not cdp_ws:
            connection_info = lease.client.get_connection_info([lease.dir_id])
            cdp_ws = self._extract_roxy_cdp_ws(connection_info, lease.dir_id)
        if not cdp_ws:
            raise RoxyApiError(f"Roxy 窗口 {lease.window_name or lease.dir_id} 未返回 CDP ws")

        browser = await playwright.chromium.connect_over_cdp(cdp_ws)
        self.update_runtime_handles(browser=browser)

        context = None
        for _ in range(20):
            if browser.contexts:
                context = browser.contexts[0]
                break
            await asyncio.sleep(0.5)
        if context is None:
            raise RoxyApiError(f"未获取到 Roxy 窗口上下文: {lease.window_name or lease.dir_id}")

        try:
            context.set_default_timeout(30000)
            context.set_default_navigation_timeout(90000)
        except Exception:
            pass

        self.update_runtime_handles(context=context)

        main_page = None
        for page in list(context.pages or []):
            if str(page.url or "").strip().lower() in {"", "about:blank"}:
                main_page = page
                break
        if main_page is None:
            main_page = await context.new_page()

        try:
            await main_page.bring_to_front()
        except Exception:
            pass

        logger.info(
            f"[线程{self.thread_id}] ✓ Roxy 窗口 CDP 连接成功: {lease.window_name or lease.dir_id}"
        )
        return browser, context, main_page

    async def _launch_browser_and_open_home_page(
        self,
        detach_browser=False,
        target_url='https://dreamina.capcut.com/ai-tool/home',
        target_label="美区home页面",
        key_elements=None,
        expected_url_fragment="dreamina.capcut.com",
    ):
        """启动浏览器并打开目标页面。"""
        playwright = None
        browser = None
        context = None
        main_page = None
        key_elements = key_elements or [
            'div[role="menu"]',
            'div[class*="login-button"]',
            'button:has-text("Sign in")',
            'a[href*="sign"]',
        ]
        is_dreamina_target = "dreamina.capcut.com" in str(expected_url_fragment or target_url)
        extension_required = self.should_load_auto_login_extension()
        extension_dir = self.get_auto_login_extension_dir(required=extension_required)
        preferred_browser_path = None
        preferred_browser_name = None

        if extension_required:
            preferred_browser_name = "扩展兼容 Chromium"
        elif CHROME_PATH:
            preferred_browser_path = CHROME_PATH
            preferred_browser_name = "本地Chrome"
        else:
            preferred_browser_path = resolve_extension_compatible_chromium_path()
            if preferred_browser_path:
                preferred_browser_name = "内置Playwright Chromium"

        if CHROME_PATH:
            logger.info(f"[线程{self.thread_id}] 正在启动本地Chrome浏览器...")
            logger.info(f"[线程{self.thread_id}] 浏览器路径: {CHROME_PATH}")
        else:
            logger.info(f"[线程{self.thread_id}] 正在启动Playwright内置Chromium浏览器...")
        logger.info(f"[线程{self.thread_id}] 创建新的浏览器...")

        playwright = await async_playwright().start()
        self.update_runtime_handles(playwright=playwright)
        proxy_config = self._prepare_proxy_config()

        if extension_required:
            preferred_browser_path = resolve_extension_compatible_chromium_path(playwright)
            logger.info(f"[线程{self.thread_id}] 自动登录显示模式将使用扩展兼容 Chromium: {preferred_browser_path}")

        if detach_browser and not self.headless and (CHROME_PATH or extension_required):
            try:
                browser, context, main_page = await self._launch_detached_chrome_and_connect(playwright)
            except Exception as e:
                logger.warning(f"[线程{self.thread_id}] 分离Chrome启动失败，回退到普通浏览器模式: {e}")
                browser = None
                context = None
                main_page = None

        launch_args = [
            '--no-sandbox',
            '--disable-dev-shm-usage',
            '--disable-blink-features=AutomationControlled',
            '--disable-infobars',
            '--disable-gpu',
            '--disable-web-security',
            '--disable-features=IsolateOrigins,site-per-process',
        ]

        if not extension_required:
            launch_args.append('--disable-extensions')

        if self.headless:
            launch_args.append('--headless=new')

        launch_args.extend(build_private_browser_args(CHROME_PATH, BROWSER_DISPLAY_NAME))

        use_custom_browser = preferred_browser_path is not None
        chrome_launch_args = list(launch_args)

        if extension_dir:
            extension_path = str(extension_dir)
            chrome_launch_args.extend(
                [
                    '--enable-extensions',
                    f'--disable-extensions-except={extension_path}',
                    f'--load-extension={extension_path}',
                ]
            )
            logger.info(f"[线程{self.thread_id}] 自动登录显示模式将加载扩展: {extension_path}")

        if browser is not None and context is not None and main_page is not None:
            use_custom_browser = False

        if browser is None and use_custom_browser:
            try:
                logger.info(f"[线程{self.thread_id}] 尝试启动{preferred_browser_name or '自定义浏览器'}...")
                browser = await playwright.chromium.launch(
                    executable_path=preferred_browser_path,
                    headless=self.headless,
                    args=chrome_launch_args,
                    proxy=proxy_config
                )
                self.update_runtime_handles(browser=browser)
                logger.info(f"[线程{self.thread_id}] ✓ {preferred_browser_name or '自定义浏览器'}启动成功")
            except Exception as e:
                logger.error(f"[线程{self.thread_id}] ❌ {preferred_browser_name or '自定义浏览器'}启动失败: {e}")
                if extension_required:
                    raise RuntimeError(f"自动登录显示模式加载扩展失败，无法继续: {e}") from e
                logger.warning(f"[线程{self.thread_id}] ⚠️ 回退到使用Playwright内置Chromium浏览器")
                use_custom_browser = False
                browser = None

        if browser is None and not use_custom_browser:
            if extension_required:
                raise RuntimeError("自动登录显示模式必须使用扩展兼容浏览器加载扩展，不能回退到无扩展浏览器")
            bundled_chromium_path = resolve_bundled_chromium_executable_path()
            if bundled_chromium_path:
                logger.info(f"[线程{self.thread_id}] 启动已打包Chromium: {bundled_chromium_path}")
            else:
                logger.info(f"[线程{self.thread_id}] 启动Playwright默认Chromium...")
            launch_kwargs = {
                "headless": self.headless,
                "args": launch_args,
                "proxy": proxy_config,
            }
            if bundled_chromium_path:
                launch_kwargs["executable_path"] = bundled_chromium_path
            browser = await playwright.chromium.launch(**launch_kwargs)
            self.update_runtime_handles(browser=browser)
            logger.info(f"[线程{self.thread_id}] ✓ Playwright内置Chromium浏览器启动成功")

        if extension_required:
            extension_loaded = await self.verify_auto_login_extension_loaded(browser)
            if not extension_loaded:
                raise RuntimeError("自动登录扩展后台未成功加载")

        if context is None:
            context = await browser.new_context(
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                viewport={'width': 1920, 'height': 1080},
                permissions=['clipboard-read', 'clipboard-write'],
                geolocation={'latitude': 37.7749, 'longitude': -122.4194}
            )
            self.update_runtime_handles(context=context)
            await self._configure_playwright_context(context)
            if proxy_config:
                await self._log_browser_exit_ip(context)

        if main_page is None:
            main_page = await context.new_page()
        logger.info(f"[线程{self.thread_id}] 打开{target_label}")

        max_retries = 5
        retry_count = 0
        page_loaded = False

        while retry_count < max_retries and not page_loaded:
            try:
                page_loaded = True

                if retry_count > 0:
                    logger.info(f"第 {retry_count + 1} 次尝试访问{target_label}...")

                await main_page.goto(target_url, timeout=60000)
                await self._wait_page_ready(main_page, target_label, timeout=15000)
                logger.info("✓ 页面已打开")

                logger.info("等待页面元素出现...")
                await asyncio.sleep(2)
                if is_dreamina_target:
                    await self.handle_dreamina_error_popup(main_page, context_label="home页", max_attempts=2)

                page_ready = False
                reload_count = 0
                max_reloads = 5
                max_checks_per_reload = 20

                while reload_count < max_reloads and not page_ready:
                    logger.info(f"[检测] 开始第 {reload_count + 1} 次检测 (每2秒检测，最多40秒)...")

                    for check_num in range(max_checks_per_reload):
                        if is_dreamina_target:
                            handled_error_popup = await self.handle_dreamina_error_popup(
                                main_page,
                                context_label="home页检测阶段",
                                max_attempts=1,
                            )
                            if handled_error_popup:
                                break

                        for element_selector in key_elements:
                            try:
                                element = await main_page.query_selector(element_selector)
                                if element and await element.is_visible():
                                    page_ready = True
                                    logger.info(f"✓ 页面元素已出现: {element_selector}")
                                    break
                            except Exception:
                                continue

                        if page_ready:
                            break

                        if check_num < max_checks_per_reload - 1:
                            await asyncio.sleep(2)

                    if page_ready:
                        break

                    reload_count += 1
                    if reload_count < max_reloads:
                        logger.warning("[检测] 40秒内未检测到关键元素，执行页面刷新...")
                        await main_page.reload()
                        await asyncio.sleep(2)

                if page_ready:
                    logger.info("[检测] ✓ 检测成功，进入下一步")
                else:
                    logger.warning("[检测] ⚠️ 未检测到关键元素，但继续执行")

                current_url = main_page.url
                if not expected_url_fragment or expected_url_fragment in current_url:
                    logger.info(f"✓✓✓ {target_label}已加载: {current_url}")
                else:
                    logger.error(f"❌ 页面URL不正确! 当前URL: {current_url}")
                    raise Exception("页面URL验证失败")

            except Exception as e:
                retry_count += 1
                error_msg = str(e)

                if 'ERR_CONNECTION_CLOSED' in error_msg or 'ERR_CONNECTION_RESET' in error_msg:
                    logger.warning(f"⚠️ 网络连接被关闭（尝试 {retry_count}/{max_retries}）")
                    if retry_count < max_retries:
                        logger.info("等待5秒后重试...")
                        await asyncio.sleep(5)
                    else:
                        raise Exception("网络连接失败，已达到最大重试次数")
                elif 'ERR_NAME_NOT_RESOLVED' in error_msg:
                    logger.error("❌ DNS解析失败，无法解析域名")
                    raise
                elif 'timeout' in error_msg.lower():
                    logger.warning(f"⚠️ 页面加载超时（尝试 {retry_count}/{max_retries}）")
                    if retry_count < max_retries:
                        logger.info("等待5秒后重试...")
                        await asyncio.sleep(5)
                    else:
                        raise Exception("页面加载超时")
                else:
                    logger.error(f"❌ 未知错误: {error_msg}")
                    raise

        await self.save_screenshot(main_page, "login_01_home_page_loaded")
        return playwright, browser, context, main_page

    async def _open_email_auth_page(self, main_page):
        """从 home 页面进入邮箱登录/注册弹窗。"""
        logger.info(f"[线程{self.thread_id}] 点击 Create 菜单项")
        email_option_clicked = False

        for attempt in range(1, 4):
            await self.handle_dreamina_error_popup(
                main_page,
                context_label="进入邮箱登录前",
                max_attempts=1,
            )

            create_clicked = await self._click_first_selector_quality(
                main_page,
                ['#AIGeneratedRecord', 'div.lv-menu-item:has-text("Create")'],
                "Create菜单项",
                timeout=10000,
            )

            if create_clicked:
                await asyncio.sleep(2)
                await self.save_screenshot(main_page, "login_01b_create_clicked")
            else:
                logger.warning(f"⚠️ 第 {attempt} 次未找到Create菜单项，尝试恢复页面后重试")
                await self.handle_dreamina_error_popup(
                    main_page,
                    context_label="Create按钮查找失败",
                    max_attempts=1,
                )
                await asyncio.sleep(2)
                continue

            logger.info(f"[线程{self.thread_id}] 等待弹窗出现...")
            await asyncio.sleep(3)
            await self.handle_dreamina_error_popup(
                main_page,
                context_label="登录弹窗阶段",
                max_attempts=1,
            )

            try:
                email_buttons = await main_page.query_selector_all('div.lv_new_third_part_sign_in_expand-button')
                for btn in email_buttons:
                    label_span = await btn.query_selector('span.lv_new_third_part_sign_in_expand-label')
                    if not label_span:
                        continue

                    label_text = await label_span.inner_text()
                    if 'Continue with email' in label_text and await btn.is_visible():
                        email_option_clicked = await self._click_element_quality(
                            btn,
                            "「Continue with email」按钮",
                            timeout=10000,
                        )
                        if email_option_clicked:
                            break
            except Exception as e:
                logger.debug(f"点击 Continue with email 失败: {e}")

            if email_option_clicked:
                break

            logger.warning(f"⚠️ 第 {attempt} 次未找到 Continue with email 按钮，准备重试")

        if not email_option_clicked:
            raise Exception("未找到 Continue with email 按钮")

        await asyncio.sleep(2)
        await self.save_screenshot(main_page, "login_01c_email_option_clicked")
        logger.info(f"[线程{self.thread_id}] 等待邮箱登录页面加载...")

        await asyncio.sleep(3)
        email_input_appeared = await self._wait_for_email_auth_form_visible(main_page)

        if not email_input_appeared:
            await self.save_screenshot(main_page, "login_error_email_page_not_found")
            raise Exception("点击 Continue with email 后邮箱登录页面未出现")

        await self.save_screenshot(main_page, "login_02_email_page_loaded")

    async def _ensure_sign_in_mode(self, main_page):
        """确保当前处于 Sign in 模式。"""
        try:
            toggle = await main_page.query_selector("span.new-forget-pwd-btn")
            if not toggle:
                return

            toggle_text = ((await toggle.inner_text()) or "").strip()
            if "Sign in" in toggle_text:
                await self._click_element_quality(toggle, "Sign in 模式切换按钮", timeout=10000)
                await asyncio.sleep(2)
            else:
                logger.info(f"当前登录页模式切换按钮文本: {toggle_text or '未识别'}")
        except Exception as e:
            logger.debug(f"确保 Sign in 模式失败: {e}")

    async def _wait_for_login_success(self, main_page, context):
        """等待登录成功。"""
        success_selectors = [
            '#AIGeneratedRecord',
            'div[role="menu"]',
            'div[class*="credit-display-container"]',
        ]
        auth_selectors = [
            "input[placeholder='Enter email']",
            "input[type='email']",
            "input[placeholder='Enter password']",
            "input[placeholder='Password']",
        ]
        error_keywords = (
            "incorrect",
            "invalid",
            "wrong password",
            "doesn't match",
        )

        for check_i in range(20):
            handled_error_popup = await self.handle_dreamina_error_popup(
                main_page,
                context_label="登录结果等待阶段",
                max_attempts=1,
            )
            if handled_error_popup:
                logger.info("检测到页面错误弹窗，已尝试恢复，继续等待登录结果")
                continue

            auth_inputs_visible = False
            for selector in auth_selectors:
                try:
                    element = await main_page.query_selector(selector)
                    if element and await element.is_visible():
                        auth_inputs_visible = True
                        break
                except Exception:
                    continue

            current_url = (main_page.url or "").lower()
            if (
                not auth_inputs_visible
                and "login" not in current_url
                and "signup" not in current_url
                and "dreamina.capcut.com" in current_url
            ):
                logger.info(f"✓ 页面已跳转到登录后地址: {main_page.url}")
                return True

            try:
                page_text = (await main_page.evaluate("() => document.body ? document.body.innerText : ''") or "").lower()
            except Exception:
                page_text = ""

            if any(keyword in page_text for keyword in error_keywords):
                logger.error("❌ 检测到登录失败提示")
                return False

            try:
                cookies = await context.cookies()
                has_sessionid = any(cookie.get("name") == "sessionid" for cookie in cookies)
                if has_sessionid and not auth_inputs_visible:
                    for selector in success_selectors:
                        try:
                            element = await main_page.query_selector(selector)
                            if element and await element.is_visible():
                                logger.info(f"✓ 检测到登录后页面元素: {selector}")
                                return True
                        except Exception:
                            continue
                    logger.info("✓ 检测到 sessionid 且登录表单已消失")
                    return True
            except Exception:
                pass

            await asyncio.sleep(2)
            logger.info(f"等待登录结果... ({check_i + 1}/20)")

        return False

    async def _read_sessionid_cookie_value(self, context):
        """静默读取 sessionid，避免恢复流程里反复打印未找到。"""
        try:
            cookies = await context.cookies()
            for cookie in cookies or []:
                if cookie.get("name", "").lower() == "sessionid" and cookie.get("value"):
                    return cookie.get("value")
        except Exception:
            pass
        return None

    async def _is_logged_out_ui_visible(self, page):
        """判断当前页面是否已掉到未登录态或登录弹窗。"""
        selectors = [
            "input[placeholder='Enter email']",
            "input[type='email']",
            "div.lv_new_third_part_sign_in_expand-button:has-text('Continue with email')",
            "button:has-text('Sign in')",
            "div[class*='login-button']:has-text('Sign in')",
            "text=Sign in",
        ]
        for selector in selectors:
            try:
                element = page.locator(selector).first
                if await element.count() > 0 and await element.is_visible(timeout=1000):
                    return True
            except Exception:
                continue
        return False

    async def _click_continue_with_email_if_visible(self, page):
        """点击登录弹窗里的 Continue with email。"""
        selectors = [
            "div.lv_new_third_part_sign_in_expand-button:has-text('Continue with email')",
            "button:has-text('Continue with email')",
            "text=Continue with email",
        ]
        for selector in selectors:
            try:
                locator = page.locator(selector).first
                if await locator.count() > 0 and await locator.is_visible(timeout=1000):
                    await locator.click(timeout=5000)
                    await asyncio.sleep(2)
                    return True
            except Exception:
                continue

        try:
            email_buttons = await page.query_selector_all('div.lv_new_third_part_sign_in_expand-button')
            for btn in email_buttons:
                label_span = await btn.query_selector('span.lv_new_third_part_sign_in_expand-label')
                if not label_span:
                    continue
                label_text = await label_span.inner_text()
                if 'Continue with email' in label_text and await btn.is_visible():
                    clicked = await self._click_element_quality(
                        btn,
                        "「Continue with email」按钮",
                        timeout=8000,
                    )
                    if clicked:
                        await asyncio.sleep(2)
                        return True
        except Exception:
            pass
        return False

    async def _click_registration_sign_in_entry_if_visible(self, page):
        """Click the logged-out Sign in entry before opening the email auth dialog."""
        return await self._click_first_selector_quality(
            page,
            get_registration_sign_in_entry_selectors(),
            "Sign in按钮",
            timeout=6000,
        )

    async def _wait_for_registration_sign_in_entry_ready(self, page, max_wait_seconds=None):
        """Wait until the logged-out Sign in entry is visible before clicking it."""
        wait_seconds = float(max_wait_seconds or REGISTRATION_SIGN_IN_READY_WAIT_SECONDS)
        deadline = time.monotonic() + max(0.0, wait_seconds)
        selectors = get_registration_sign_in_entry_selectors()

        for state in ("domcontentloaded", "load"):
            try:
                await page.wait_for_load_state(state, timeout=10000)
            except Exception:
                pass

        try:
            await page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            logger.debug(f"[线程{self.thread_id}] networkidle 未完成，继续等待 Sign in 入口")

        logger.info(f"[线程{self.thread_id}] 等待 Sign in 入口加载，最长 {wait_seconds:.0f} 秒")
        while time.monotonic() < deadline:
            try:
                if await self._get_visible_email_auth_input(page):
                    logger.info(f"[线程{self.thread_id}] 邮箱登录表单已出现，无需再点击 Sign in")
                    return True
            except Exception:
                pass

            for selector in selectors:
                try:
                    locator = page.locator(selector).first
                    if await locator.count() == 0:
                        continue
                    if not await locator.is_visible(timeout=800):
                        continue
                    try:
                        if not await locator.is_enabled(timeout=800):
                            continue
                    except Exception:
                        pass
                    logger.info(f"[线程{self.thread_id}] ✓ Sign in 入口已可点击: {selector}")
                    return True
                except Exception:
                    continue

            await asyncio.sleep(1)

        logger.warning(f"[线程{self.thread_id}] 等待 Sign in 入口超时，继续尝试点击现有入口")
        return False

    async def _ensure_email_login_form_visible(self, page):
        """确保当前页面已显示邮箱登录表单。"""
        for _ in range(3):
            try:
                email_input = await page.query_selector("input[placeholder='Enter email']")
                if not email_input:
                    email_input = await page.query_selector("input[type='email']")
                if email_input and await email_input.is_visible():
                    return True
            except Exception:
                pass

            if await self._click_continue_with_email_if_visible(page):
                await asyncio.sleep(2)
                continue

            clicked_sign_in = await self._click_first_selector_quality(
                page,
                [
                    "button:has-text('Sign in')",
                    "div[class*='login-button']:has-text('Sign in')",
                    "text=Sign in",
                ],
                "Sign in按钮",
                timeout=5000,
            )
            if clicked_sign_in:
                await asyncio.sleep(2)
                continue

            try:
                await self._open_email_auth_page(page)
                return True
            except Exception as e:
                logger.debug(f"恢复登录态时打开邮箱登录页失败: {e}")
                await asyncio.sleep(1)

        try:
            email_input = await page.query_selector("input[placeholder='Enter email']")
            if not email_input:
                email_input = await page.query_selector("input[type='email']")
            return bool(email_input and await email_input.is_visible())
        except Exception:
            return False

    async def _login_current_account_in_page(self, page, context):
        """使用当前注册邮箱和密码，在同一浏览器页面内恢复登录态。"""
        if not self.temp_email or "@" not in self.temp_email or not self.password:
            logger.warning("无法恢复登录态：当前注册邮箱或密码为空")
            return False

        try:
            logger.info(f"[线程{self.thread_id}] 检测到登录态丢失，尝试用当前账号重新登录")
            await self.close_popups(page, max_attempts=2)

            form_visible = await self._ensure_email_login_form_visible(page)
            if not form_visible:
                await self.save_screenshot(page, "recover_login_email_form_not_found")
                logger.warning("恢复登录态失败：未找到邮箱登录表单")
                return False

            await self._ensure_sign_in_mode(page)

            email_input = await page.query_selector("input[placeholder='Enter email']")
            if not email_input:
                email_input = await page.query_selector("input[type='email']")
            if not email_input:
                await self.save_screenshot(page, "recover_login_email_input_not_found")
                return False

            email_filled, _ = await self._fill_input_quality(
                email_input,
                self.temp_email,
                "恢复登录邮箱",
            )
            if not email_filled:
                await self.save_screenshot(page, "recover_login_email_input_failed")
                return False

            password_input = await page.query_selector("input[placeholder='Enter password']")
            if not password_input:
                password_input = await page.query_selector("input[placeholder='Password']")
            if not password_input:
                await self.save_screenshot(page, "recover_login_password_input_not_found")
                return False

            password_filled, _ = await self._fill_input_quality(
                password_input,
                self.password,
                "恢复登录密码",
            )
            if not password_filled:
                await self.save_screenshot(page, "recover_login_password_input_failed")
                return False

            continue_clicked = await self._click_first_selector_quality(
                page,
                [
                    "button:has-text('Continue')",
                    "button[class*='continue']",
                    "button[class*='lv-btn']:has-text('Continue')",
                    "xpath=//button[contains(text(), 'Continue')]",
                ],
                "恢复登录Continue按钮",
                timeout=10000,
            )
            if not continue_clicked:
                await self.save_screenshot(page, "recover_login_continue_not_found")
                return False

            login_success = await self._wait_for_login_success(page, context)
            if login_success:
                await self.save_login_state(context, login_email=self.temp_email)
                await self.save_screenshot(page, "recover_login_success")
                logger.info(f"[线程{self.thread_id}] ✓ 登录态恢复成功")
                return True

            await self.save_screenshot(page, "recover_login_failed")
            logger.warning("恢复登录态失败：登录后未检测到成功状态")
            return False
        except Exception as e:
            logger.warning(f"恢复登录态失败: {e}")
            try:
                await self.save_screenshot(page, "recover_login_exception")
            except Exception:
                pass
            return False

    async def _recover_login_state_if_needed(self, page, context):
        """如果注册后页面刷新为未登录态，则尝试重新登录并返回 sessionid。"""
        sessionid = await self._read_sessionid_cookie_value(context)
        if sessionid:
            return sessionid

        if not await self._is_logged_out_ui_visible(page):
            return None

        recovered = await self._login_current_account_in_page(page, context)
        if not recovered:
            return None

        return await self.get_sessionid(context, max_wait_seconds=20)

    async def _wait_for_registered_sessionid(self, page, context, max_wait_seconds=90):
        """注册提交成功后先等待登录 Cookie 落地，再允许进入后续流程。"""
        logger.info(f"[线程{self.thread_id}] 注册提交成功，等待登录态落地")
        await asyncio.sleep(random.uniform(2.0, 4.0))
        deadline = time.time() + max(5, float(max_wait_seconds or 90))
        last_recover_at = 0

        while time.time() < deadline:
            sessionid = await self._read_sessionid_cookie_value(context)
            if sessionid:
                logger.info(f"[线程{self.thread_id}] ✓ 注册后 sessionid 已落地")
                return sessionid

            try:
                if await self._is_logged_out_ui_visible(page):
                    now = time.time()
                    if now - last_recover_at >= 10:
                        last_recover_at = now
                        recovered_sessionid = await self._recover_login_state_if_needed(page, context)
                        if recovered_sessionid:
                            logger.info(f"[线程{self.thread_id}] ✓ 注册后登录态恢复成功")
                            return recovered_sessionid
            except Exception as e:
                logger.debug(f"等待注册后登录态时检测页面失败: {e}")

            await asyncio.sleep(2)

        logger.warning(f"[线程{self.thread_id}] 注册后等待登录态超时，未获取到 sessionid")
        return None

    async def _find_first_visible_element(self, page, selectors):
        for selector in selectors:
            try:
                element = await page.query_selector(selector)
                if element and await element.is_visible():
                    return element
            except Exception:
                continue
        return None

    async def _get_page_text_lower(self, page):
        try:
            page_text = await page.evaluate("() => document.body ? document.body.innerText : ''")
            return (page_text or "").lower()
        except Exception:
            return ""

    async def _open_flora_email_auth_page(self, main_page):
        """等待 Flora 邮箱登录表单加载完成。"""
        logger.info(f"[线程{self.thread_id}] 等待 Flora 邮箱登录页加载")
        email_selectors = [
            "input[placeholder='Enter your email']",
            "input[type='email']",
            "input[name='identifier']",
            "input[autocomplete='email']",
        ]

        for check_i in range(30):
            email_input = await self._find_first_visible_element(main_page, email_selectors)
            if email_input:
                logger.info(f"✓✓✓ Flora 邮箱登录页已加载 (等待{check_i + 1}秒)")
                await self.save_screenshot(main_page, "flora_login_01_email_page_loaded")
                return
            await asyncio.sleep(1)

        await self.save_screenshot(main_page, "flora_login_error_email_page_not_found")
        raise Exception("Flora 邮箱登录页未出现")

    async def _wait_for_flora_password_or_error(self, page, timeout_seconds=30):
        """提交邮箱后等待 Flora 返回密码页、验证码页或账号错误。"""
        password_selectors = [
            "input[type='password']",
            "input[name='password']",
            "input[autocomplete='current-password']",
            "input[placeholder*='Password']",
            "input[placeholder*='password']",
        ]
        email_code_keywords = (
            "verification code",
            "verify your email",
            "check your email",
            "enter the code",
            "email code",
            "magic link",
        )
        missing_account_keywords = (
            "no account found",
            "account not found",
            "please sign up",
            "sign up to create one",
        )

        deadline = time.time() + max(5, float(timeout_seconds or 30))
        while time.time() < deadline:
            current_url = (page.url or "").lower()
            if (
                "app.flora.ai" in current_url
                and "/sign-in" not in current_url
                and "/sign-up" not in current_url
            ):
                return "already_success"

            password_input = await self._find_first_visible_element(page, password_selectors)
            if password_input:
                return "password"

            page_text = await self._get_page_text_lower(page)
            if any(keyword in page_text for keyword in missing_account_keywords):
                return "missing_account"
            if any(keyword in page_text for keyword in email_code_keywords):
                return "email_code"

            await asyncio.sleep(1)

        return "unknown"

    async def _wait_for_flora_login_success(self, page, context, timeout_seconds=60):
        """等待 Flora 登录成功。"""
        auth_selectors = [
            "input[placeholder='Enter your email']",
            "input[type='email']",
            "input[type='password']",
            "input[name='password']",
        ]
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

        deadline = time.time() + max(10, float(timeout_seconds or 60))
        check_i = 0
        while time.time() < deadline:
            check_i += 1
            auth_inputs_visible = False
            for selector in auth_selectors:
                try:
                    element = await page.query_selector(selector)
                    if element and await element.is_visible():
                        auth_inputs_visible = True
                        break
                except Exception:
                    continue

            current_url = (page.url or "").lower()
            if (
                "app.flora.ai" in current_url
                and "/sign-in" not in current_url
                and "/sign-up" not in current_url
                and not auth_inputs_visible
            ):
                logger.info(f"✓ Flora 页面已跳转到登录后地址: {page.url}")
                return True

            page_text = await self._get_page_text_lower(page)
            if any(keyword in page_text for keyword in fail_keywords):
                logger.error("❌ Flora 检测到登录失败提示")
                return False
            if any(keyword in page_text for keyword in code_keywords):
                logger.error("❌ Flora 当前账号要求邮箱验证码/邮件链接，现有邮箱密码流程无法自动完成")
                return False

            try:
                cookies = await context.cookies()
                has_flora_session = any(
                    "flora.ai" in str(cookie.get("domain", "")).lower()
                    and "session" in str(cookie.get("name", "")).lower()
                    and cookie.get("value")
                    for cookie in cookies or []
                )
                if has_flora_session and not auth_inputs_visible:
                    logger.info("✓ 检测到 Flora 登录 Session 且登录表单已消失")
                    return True
            except Exception:
                pass

            await asyncio.sleep(2)
            logger.info(f"等待 Flora 登录结果... ({check_i})")

        return False

    async def login(self, login_email, login_password, raw_line=None, source_file=None):
        """使用已有账号密码执行登录。"""
        self.start_time = time.time()
        self.main_task = asyncio.current_task()
        self.runtime_task_kind = "login"
        self.temp_email = (login_email or "").strip()
        self.password = str(login_password or "").strip()
        keep_browser_open = False

        if is_stop_requested():
            logger.warning(f"[线程{self.thread_id}] 检测到停止信号，跳过未开始的登录任务")
            return None

        if not self.temp_email or "@" not in self.temp_email or not self.password:
            logger.error(f"[线程{self.thread_id}] 登录账号信息无效: {self.temp_email}")
            return False

        start_datetime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        logger.info(f"[线程{self.thread_id}] 开始时间: {start_datetime}")
        logger.info(f"[线程{self.thread_id}] ⭐ 账号自动登录模式 ⭐")
        logger.info(f"[线程{self.thread_id}] 登录账号: {self.temp_email}")

        playwright = None
        browser = None
        context = None
        main_page = None

        try:
            playwright, browser, context, main_page = await self._launch_browser_and_open_home_page(
                detach_browser=not self.headless,
                target_url=FLORA_LOGIN_URL,
                target_label="Flora 登录页",
                key_elements=[
                    "input[placeholder='Enter your email']",
                    "input[type='email']",
                    "button:has-text('Continue with email')",
                    "button:has-text('Google')",
                ],
                expected_url_fragment="app.flora.ai",
            )
            await self._open_flora_email_auth_page(main_page)

            logger.info(f"[线程{self.thread_id}] 输入 Flora 登录邮箱")
            email_input = await self._find_first_visible_element(
                main_page,
                [
                    "input[placeholder='Enter your email']",
                    "input[type='email']",
                    "input[name='identifier']",
                    "input[autocomplete='email']",
                ],
            )
            if not email_input:
                await self.save_screenshot(main_page, "flora_login_error_email_input_not_found")
                raise Exception("未找到 Flora 登录邮箱输入框")

            email_filled, _ = await self._fill_input_quality(
                email_input,
                self.temp_email,
                "Flora 登录邮箱",
            )
            if not email_filled:
                await self.save_screenshot(main_page, "flora_login_error_email_input_failed")
                raise Exception("Flora 登录邮箱输入验证失败")

            logger.info(f"[线程{self.thread_id}] 提交 Flora 邮箱")
            email_continue_clicked = await self._click_first_selector_quality(
                main_page,
                [
                    "button:has-text('Continue with email')",
                    "button[type='submit']",
                    "button:has-text('Continue')",
                    "xpath=//button[contains(., 'Continue with email')]",
                    "xpath=//button[contains(., 'Continue')]",
                ],
                "Flora Continue with email 按钮",
                timeout=10000,
            )
            if not email_continue_clicked:
                await self.save_screenshot(main_page, "flora_login_error_email_continue_button")
                raise Exception("未找到或无法点击 Flora Continue with email 按钮")

            next_step = await self._wait_for_flora_password_or_error(main_page, timeout_seconds=40)
            login_success = next_step == "already_success"

            if next_step == "missing_account":
                await self.save_screenshot(main_page, "flora_login_error_missing_account")
                logger.error("❌ Flora 登录失败：该邮箱未注册 Flora 账号")
                return False

            if next_step == "email_code":
                await self.save_screenshot(main_page, "flora_login_error_email_code_required")
                logger.error("❌ Flora 当前账号要求邮箱验证码/邮件链接，现有邮箱密码流程无法自动完成")
                return False

            if next_step == "unknown":
                await self.save_screenshot(main_page, "flora_login_error_next_step_unknown")
                logger.error("❌ Flora 登录失败：提交邮箱后未识别到密码页或成功状态")
                return False

            if next_step == "password":
                logger.info(f"[线程{self.thread_id}] 输入 Flora 登录密码")
                password_input = await self._find_first_visible_element(
                    main_page,
                    [
                        "input[type='password']",
                        "input[name='password']",
                        "input[autocomplete='current-password']",
                        "input[placeholder*='Password']",
                        "input[placeholder*='password']",
                    ],
                )
                if not password_input:
                    await self.save_screenshot(main_page, "flora_login_error_password_input_not_found")
                    raise Exception("未找到 Flora 登录密码输入框")

                password_filled, _ = await self._fill_input_quality(
                    password_input,
                    self.password,
                    "Flora 登录密码",
                )
                if not password_filled:
                    await self.save_screenshot(main_page, "flora_login_error_password_input_failed")
                    raise Exception("Flora 登录密码输入验证失败")

                await self.save_screenshot(main_page, "flora_login_03_credentials_entered")

                logger.info(f"[线程{self.thread_id}] 点击 Flora 登录 Continue 按钮")
                password_continue_clicked = await self._click_first_selector_quality(
                    main_page,
                    [
                        "button[type='submit']",
                        "button:has-text('Continue')",
                        "button:has-text('Sign in')",
                        "button:has-text('Sign In')",
                        "xpath=//button[contains(., 'Continue')]",
                        "xpath=//button[contains(., 'Sign in')]",
                    ],
                    "Flora 登录 Continue 按钮",
                    timeout=10000,
                )
                if not password_continue_clicked:
                    await self.save_screenshot(main_page, "flora_login_error_password_continue_button")
                    raise Exception("未找到或无法点击 Flora 登录 Continue 按钮")

                login_success = await self._wait_for_flora_login_success(main_page, context)

            if login_success:
                await self.save_screenshot(main_page, "flora_login_04_success")
                await self.save_login_state(context, login_email=self.temp_email)

                if raw_line:
                    mark_account_as_used(
                        {
                            "email": self.temp_email,
                            "password": self.password,
                            "raw_line": raw_line,
                        },
                        source_file=source_file,
                    )
                    logger.info(f"[线程{self.thread_id}] 已更新账号到已使用账号文件")
                else:
                    logger.info(f"[线程{self.thread_id}] Flora 登录态已保存")

                logger.info("=" * 60)
                logger.info("✅✅✅ Flora 登录成功！")
                logger.info("=" * 60)
                logger.info(f"登录账号: {self.temp_email}")
                keep_browser_open = (
                    not self.headless and self.detached_browser_process is not None
                )
                if keep_browser_open:
                    logger.info(
                        f"[线程{self.thread_id}] 登录成功后浏览器保持打开，当前任务线程将立即结束"
                    )
                elif not self.headless:
                    logger.info(
                        f"[线程{self.thread_id}] 当前浏览器不支持分离保活，本次任务结束后将关闭浏览器"
                    )
                return True

            await self.save_screenshot(main_page, "flora_login_error_failed")
            logger.error("❌❌❌ Flora 登录失败：页面未进入登录后状态")
            return False

        except asyncio.CancelledError:
            logger.warning(f"[线程{self.thread_id}] 登录任务已停止")
            return False

        except Exception as e:
            if is_stop_requested() or self._stop_requested:
                logger.warning(f"[线程{self.thread_id}] 登录任务因停止请求而中断")
                return False
            logger.error(f"登录过程发生错误: {e}", exc_info=True)
            return False

        finally:
            try:
                if browser and (not keep_browser_open or is_stop_requested() or self._stop_requested):
                    await browser.close()
                    logger.info("浏览器已关闭")
                if playwright:
                    await playwright.stop()
            except Exception as e:
                logger.error(f"关闭浏览器时出错: {e}")
            finally:
                if not keep_browser_open or is_stop_requested() or self._stop_requested:
                    self.detached_browser_process = None
                    self.detached_browser_port = None
                    self.detached_browser_profile_dir = None
                self.context_instance = None
                self.browser_instance = None
                self.playwright_instance = None
                self.main_task = None
    
    async def register(self):
        """执行注册流程（美区专用）"""
        self.start_time = time.time()
        self.main_task = asyncio.current_task()
        self.runtime_task_kind = "register"
        if is_stop_requested():
            logger.warning(f"[线程{self.thread_id}] 检测到停止信号，跳过未开始的任务")
            return None

        start_datetime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        logger.info(f"[线程{self.thread_id}] 开始时间: {start_datetime}")
        logger.info(f"[线程{self.thread_id}] ⭐ 美区注册模式 ⭐")
        use_roxy_browser = is_roxy_browser_choice()
        if use_roxy_browser:
            logger.info(f"[线程{self.thread_id}] 注册浏览器: 使用{ROXY_BROWSER_DISPLAY_NAME}")
        elif CHROME_PATH:
            logger.info(f"[线程{self.thread_id}] 注册浏览器: 使用{BROWSER_DISPLAY_NAME or '配置浏览器'}")
            logger.info(f"[线程{self.thread_id}] 浏览器路径: {CHROME_PATH}")
        else:
            logger.info(f"[线程{self.thread_id}] 注册浏览器: 使用内置Playwright Chromium")
        
        playwright = None
        browser = None
        context = None
        main_page = None
        email_page = None
        keep_browser_open = False

        try:
            if not self.headless:
                if use_roxy_browser:
                    logger.info(f"[线程{self.thread_id}] 显示注册模式将使用{ROXY_BROWSER_DISPLAY_NAME}")
                elif CHROME_PATH:
                    logger.info(f"[线程{self.thread_id}] 显示注册模式将使用{BROWSER_DISPLAY_NAME or '配置浏览器'}")
                else:
                    logger.info(f"[线程{self.thread_id}] 显示注册模式将使用内置Playwright Chromium加载无水印下载扩展")
            else:
                if use_roxy_browser:
                    logger.info(f"[线程{self.thread_id}] 正在连接{ROXY_BROWSER_DISPLAY_NAME}窗口...")
                elif CHROME_PATH:
                    logger.info(f"[线程{self.thread_id}] 正在启动{BROWSER_DISPLAY_NAME or '配置浏览器'}...")
                else:
                    logger.info(f"[线程{self.thread_id}] 正在启动Playwright内置Chromium浏览器...")
            logger.info(f"[线程{self.thread_id}] 创建新的浏览器...")

            playwright = await async_playwright().start()
            self.update_runtime_handles(playwright=playwright)
            proxy_config = None if use_roxy_browser else self._prepare_proxy_config()

            launch_args = [
                '--no-sandbox',
                '--disable-dev-shm-usage',
                '--disable-blink-features=AutomationControlled',
                '--disable-infobars',
                '--disable-gpu',
                '--disable-web-security',
                '--disable-features=IsolateOrigins,site-per-process',
                '--disable-save-password-bubble',
                '--disable-password-generation',
            ]

            if not self.should_load_auto_login_extension():
                launch_args.append('--disable-extensions')

            if self.headless:
                launch_args.append('--headless=new')

            launch_args.extend(build_private_browser_args(CHROME_PATH, BROWSER_DISPLAY_NAME))

            browser = None

            if use_roxy_browser:
                self.roxy_window_lease = acquire_current_roxy_window(self.thread_id)
                browser, context, main_page = await self._connect_roxy_browser(
                    playwright,
                    self.roxy_window_lease,
                )
                keep_browser_open = self.roxy_window_lease.keep_open_after_task
            elif not self.headless:
                try:
                    logger.info(f"[线程{self.thread_id}] 显示注册模式使用分离浏览器窗口")
                    browser, context, main_page = await self._launch_detached_chrome_and_connect(playwright)
                    keep_browser_open = True
                    logger.info(f"[线程{self.thread_id}] ✓ 分离{BROWSER_DISPLAY_NAME or '配置浏览器'}窗口启动成功")
                except Exception as e:
                    logger.warning(f"[线程{self.thread_id}] 分离浏览器启动失败: {e}")
                    if self.should_load_auto_login_extension():
                        raise RuntimeError("显示注册模式必须使用内置Playwright Chromium加载无水印下载扩展") from e
                    browser = None
                    context = None
                    main_page = None

            if browser is None:
                configured_browser_path = CHROME_PATH
                if configured_browser_path:
                    logger.info(f"[线程{self.thread_id}] 启动{BROWSER_DISPLAY_NAME or '配置浏览器'}: {configured_browser_path}")
                else:
                    bundled_chromium_path = resolve_bundled_chromium_executable_path()
                    if bundled_chromium_path:
                        logger.info(f"[线程{self.thread_id}] 启动已打包Chromium: {bundled_chromium_path}")
                    else:
                        logger.info(f"[线程{self.thread_id}] 启动Playwright默认Chromium...")
                launch_kwargs = {
                    "headless": self.headless,
                    "args": launch_args,
                    "proxy": proxy_config,
                }
                if configured_browser_path:
                    launch_kwargs["executable_path"] = configured_browser_path
                else:
                    if bundled_chromium_path:
                        launch_kwargs["executable_path"] = bundled_chromium_path
                try:
                    browser = await playwright.chromium.launch(**launch_kwargs)
                except Exception as launch_error:
                    if not configured_browser_path:
                        raise
                    logger.warning(
                        f"[线程{self.thread_id}] {BROWSER_DISPLAY_NAME or '配置浏览器'}启动失败，回退内置Chromium: {launch_error}"
                    )
                    bundled_chromium_path = resolve_bundled_chromium_executable_path()
                    fallback_kwargs = {
                        "headless": self.headless,
                        "args": launch_args,
                        "proxy": proxy_config,
                    }
                    if bundled_chromium_path:
                        logger.info(f"[线程{self.thread_id}] 启动已打包Chromium: {bundled_chromium_path}")
                        fallback_kwargs["executable_path"] = bundled_chromium_path
                    else:
                        logger.info(f"[线程{self.thread_id}] 启动Playwright默认Chromium...")
                    browser = await playwright.chromium.launch(**fallback_kwargs)
                self.update_runtime_handles(browser=browser)
                if configured_browser_path:
                    logger.info(f"[线程{self.thread_id}] ✓ {BROWSER_DISPLAY_NAME or '配置浏览器'}启动成功")
                else:
                    logger.info(f"[线程{self.thread_id}] ✓ Playwright内置Chromium浏览器启动成功")

            if context is None:
                context = await browser.new_context(
                    user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                    viewport={'width': 1920, 'height': 1080},
                    permissions=['clipboard-read', 'clipboard-write'],
                    geolocation={'latitude': 37.7749, 'longitude': -122.4194}
                )
                self.update_runtime_handles(context=context)
                await self._configure_playwright_context(context)
                if proxy_config:
                    await self._log_browser_exit_ip(context)
            else:
                self.update_runtime_handles(context=context)

            logger.info(f"[线程{self.thread_id}] 第一步：打开美区home页面")
            if main_page is None:
                main_page = await context.new_page()
            else:
                try:
                    await main_page.bring_to_front()
                except Exception:
                    pass

            max_retries = 5
            retry_count = 0
            page_loaded = False

            while retry_count < max_retries and not page_loaded:
                try:
                    page_loaded = True

                    if retry_count > 0:
                        logger.info(f"第 {retry_count + 1} 次尝试访问美区home页面...")

                    await main_page.goto('https://dreamina.capcut.com/ai-tool/home', timeout=60000)
                    await self._wait_page_ready(main_page, "美区home页面", timeout=15000)
                    logger.info("✓ 页面已打开")

                    logger.info("等待页面元素出现...")
                    await asyncio.sleep(2)

                    key_elements = [
                        'div[role="menu"]',
                        'div[class*="login-button"]',
                        'button:has-text("Sign in")',
                        'a[href*="sign"]',
                    ]

                    page_ready = False
                    reload_count = 0
                    max_reloads = 5
                    max_checks_per_reload = 20

                    while reload_count < max_reloads and not page_ready:
                        logger.info(f"[检测] 开始第 {reload_count + 1} 次检测 (每2秒检测，最多40秒)...")

                        for check_num in range(max_checks_per_reload):
                            for element_selector in key_elements:
                                try:
                                    element = await main_page.query_selector(element_selector)
                                    if element and await element.is_visible():
                                        page_ready = True
                                        logger.info(f"✓ 页面元素已出现: {element_selector}")
                                        break
                                except:
                                    continue

                            if page_ready:
                                break

                            if check_num < max_checks_per_reload - 1:
                                await asyncio.sleep(2)

                        if page_ready:
                            break

                        reload_count += 1
                        if reload_count < max_reloads:
                            logger.warning(f"[检测] 40秒内未检测到关键元素，执行页面刷新...")
                            await main_page.reload()
                            await asyncio.sleep(2)

                    if page_ready:
                        logger.info("[检测] ✓ 检测成功，进入下一步")
                    else:
                        logger.warning("[检测] ⚠️ 未检测到关键元素，但继续执行")

                    current_url = main_page.url
                    if 'dreamina.capcut.com' in current_url and 'home' in current_url:
                        logger.info(f"[线程{self.thread_id}] ✓ 美区首页加载成功")
                    else:
                        logger.error(f"❌ 页面URL不正确! 当前URL: {current_url}")
                        raise Exception("页面URL验证失败")

                except Exception as e:
                    retry_count += 1
                    error_msg = str(e)

                    if 'ERR_CONNECTION_CLOSED' in error_msg or 'ERR_CONNECTION_RESET' in error_msg:
                        logger.warning(f"⚠️ 网络连接被关闭（尝试 {retry_count}/{max_retries}）")
                        if retry_count < max_retries:
                            logger.info("等待5秒后重试...")
                            await asyncio.sleep(5)
                        else:
                            logger.error("❌ 网络连接失败，可能的原因：")
                            logger.error("   1. 网络不稳定或无法访问目标网站")
                            logger.error("   2. 需要使用VPN或代理")
                            logger.error("   3. 防火墙或安全软件拦截")
                            logger.error("   4. 目标网站限制访问")
                            raise Exception("网络连接失败，已达到最大重试次数")

                    elif 'ERR_NAME_NOT_RESOLVED' in error_msg:
                        logger.error("❌ DNS解析失败，无法解析域名")
                        logger.error("   建议：检查网络连接，或更换DNS服务器")
                        raise

                    elif 'timeout' in error_msg.lower():
                        logger.warning(f"⚠️ 页面加载超时（尝试 {retry_count}/{max_retries}）")
                        if retry_count < max_retries:
                            logger.info("等待5秒后重试...")
                            await asyncio.sleep(5)
                        else:
                            logger.error("❌ 页面加载超时，已达到最大重试次数")
                            raise Exception("页面加载超时")

                    else:
                        logger.error(f"❌ 未知错误: {error_msg}")
                        raise

            await self.save_screenshot(main_page, "01_home_page_loaded")
            await self._browse_before_registration(main_page)

            await self._wait_for_registration_sign_in_entry_ready(main_page)

            logger.info(f"[线程{self.thread_id}] 第二步：打开登录弹窗")

            sign_in_clicked = await self._click_registration_sign_in_entry_if_visible(main_page)

            if sign_in_clicked:
                logger.info(f"[线程{self.thread_id}] ✓ 已点击 Sign in 入口")
                await self._natural_pause("Sign in点击后等待弹窗", 1.0, 2.0)
                await self.save_screenshot(main_page, "01b_sign_in_clicked")
            else:
                logger.info(f"[线程{self.thread_id}] 未找到 Sign in 入口，尝试点击Create菜单项")
                create_clicked = await self._click_first_selector_quality(
                    main_page,
                    ['#AIGeneratedRecord', 'div.lv-menu-item:has-text("Create")'],
                    "Create菜单项",
                    timeout=10000,
                )

                if create_clicked:
                    await self._natural_pause("Create点击后等待弹窗", 1.5, 3.8)
                    await self.save_screenshot(main_page, "01b_create_clicked")
                else:
                    logger.warning("⚠️ 未找到 Sign in 入口或 Create 菜单项，继续尝试...")

            logger.info(f"[线程{self.thread_id}] 等待弹窗出现...")

            await self._natural_pause("等待登录/注册弹窗出现", 2.0, 5.0)

            email_option_clicked = False
            try:
                email_buttons = await main_page.query_selector_all('div.lv_new_third_part_sign_in_expand-button')
                for btn in email_buttons:
                    label_span = await btn.query_selector('span.lv_new_third_part_sign_in_expand-label')
                    if label_span:
                        label_text = await label_span.inner_text()
                        if 'Continue with email' in label_text and await btn.is_visible():
                            email_option_clicked = await self._click_element_quality(
                                btn,
                                "「Continue with email」按钮",
                                timeout=10000,
                            )
                            if email_option_clicked:
                                break
            except Exception as e:
                logger.debug(f"方法1失败: {e}")

            if email_option_clicked:
                await self._natural_pause("邮箱入口点击后等待", 1.5, 3.5)
                await self.save_screenshot(main_page, "01c_email_option_clicked")

            logger.info(f"[线程{self.thread_id}] 等待邮箱注册页面加载...")

            await self._natural_pause("等待邮箱注册页面加载", 2.0, 5.0)

            email_input_appeared = await self._wait_for_email_auth_form_visible(main_page)

            if not email_input_appeared:
                logger.error("❌ 点击「继续通过电子邮件」后，邮箱注册页面未出现")
                await self.save_screenshot(main_page, "error_email_page_not_found")
                return False

            await asyncio.sleep(self._random_delay_seconds(1, 2))
            await self.save_screenshot(main_page, "02_email_page_loaded")

            logger.info(f"[线程{self.thread_id}] 第三步：检查注册页面")

            password_input = await main_page.query_selector("input[placeholder='Enter password']")
            if not password_input:
                password_input = await main_page.query_selector("input[placeholder='Password']")

            if password_input:
                logger.info(f"[线程{self.thread_id}] ✓ 注册页面检查成功")
            else:
                logger.error("❌ 未检测到注册页面，密码输入框不存在")
                await self.save_screenshot(main_page, "error_not_on_signup_page")
                return False

            logger.info(f"[线程{self.thread_id}] 点击 Sign up 按钮...")
            signup_btn = await main_page.query_selector("span.new-forget-pwd-btn")
            if signup_btn:
                btn_text = await signup_btn.inner_text()
                if 'Sign up' in btn_text:
                    signup_clicked = await self._click_element_quality(
                        signup_btn,
                        "Sign up按钮",
                        timeout=10000,
                    )
                    if signup_clicked:
                        await self._natural_pause("Sign up切换后等待", 1.5, 3.8)
                        await self.save_screenshot(main_page, "03_signup_clicked")
                    else:
                        logger.warning("Sign up 按钮存在但点击失败，继续检测当前页面")
                else:
                    logger.warning(f"按钮文本不是 Sign up: {btn_text}")
            else:
                logger.warning("未找到 Sign up 按钮，继续执行...")

            await self.save_screenshot(main_page, "04_after_sign_up_clicked")

            password_input = await main_page.query_selector("input[placeholder='Enter password']")
            if not password_input:
                password_input = await main_page.query_selector("input[placeholder='Password']")

            if password_input:
                logger.info(f"[线程{self.thread_id}] ✓ 注册页面切换成功")
            else:
                logger.error("❌ 未检测到注册页面，密码输入框不存在")
                await self.save_screenshot(main_page, "error_not_on_signup_page")
                return False
            
            # 第五步：获取临时邮箱
            logger.info(f"[线程{self.thread_id}] 第五步：获取临时邮箱")
            email_page, success = await self.get_temp_email(context)
            if not success:
                logger.error("获取临时邮箱失败，注册终止")
                return False
            
            # 第六步：输入邮箱
            logger.info("第六步：输入邮箱")
            email_input = await main_page.query_selector("input[placeholder='Enter email']")
            if not email_input:
                email_input = await main_page.query_selector("input[type='email']")

            if not email_input:
                logger.error("❌ 未找到邮箱输入框")
                await self.save_screenshot(main_page, "error_email_input_not_found")
                return False

            await main_page.bring_to_front()
            email_filled, input_value = await self._fill_input_quality(
                email_input,
                self.temp_email or "",
                "邮箱",
            )
            if not email_filled:
                await self.save_screenshot(main_page, "error_email_input_failed")
                return False

            if input_value and '@' in input_value:
                self.temp_email = input_value.strip()

            await asyncio.sleep(self._random_delay_seconds(1, 2))
            await self.save_screenshot(main_page, "05_email_entered")
            
            # 第七步：输入密码
            logger.info("第七步：输入密码")
            password_input = await main_page.query_selector("input[placeholder='Enter password']")
            if not password_input:
                password_input = await main_page.query_selector("input[placeholder='Password']")
            
            if not password_input:
                logger.error("❌ 未找到密码输入框")
                await self.save_screenshot(main_page, "error_password_input_not_found")
                return False
            
            password_str = self.password if self.password else ""
            password_filled, _ = await self._fill_input_quality(
                password_input,
                password_str,
                "密码",
            )
            if not password_filled:
                await self.save_screenshot(main_page, "error_password_input_failed")
                return False
            
            continue_delay_min, continue_delay_max = REGISTRATION_CONTINUE_CLICK_DELAY_SECONDS
            logger.info(
                f"账号密码输入完成，等待 {continue_delay_min}-{continue_delay_max} 秒后点击 Continue..."
            )
            await asyncio.sleep(registration_continue_fixed_delay_seconds())
            await self.save_screenshot(main_page, "06_password_entered")
            
            # 第八步：点击Continue按钮
            logger.info("第八步：点击Continue按钮")
            
            # 查找Continue按钮
            continue_btn_selectors = [
                "button:has-text('Continue')",
                "button[class*='continue']",
                "button[class*='lv-btn']:has-text('Continue')",
                "xpath=//button[contains(text(), 'Continue')]",
            ]

            self.verification_request_time = time.time()
            continue_btn_clicked = await self._click_first_selector_quality(
                main_page,
                continue_btn_selectors,
                "Continue按钮",
                timeout=10000,
            )
            
            if not continue_btn_clicked:
                if provider_type == 'wryx_outlook' and self.temp_email_wryx_record:
                    await self._run_blocking_io(
                        self._requeue_imported_outlook_account,
                        self.temp_email_wryx_record,
                        "continue_button_not_clicked",
                    )
                logger.error("❌ 未找到或无法点击Continue按钮")
                await self.save_screenshot(main_page, "error_continue_button")
                return False

            code_page_loaded = await self._wait_for_verification_page_loaded(
                main_page,
                continue_btn_selectors,
            )

            if not code_page_loaded:
                if provider_type == 'wryx_outlook' and self.temp_email_wryx_record:
                    await self._run_blocking_io(
                        self._requeue_imported_outlook_account,
                        self.temp_email_wryx_record,
                        "verification_page_timeout",
                    )
                logger.error("❌ 验证码页面未加载")
                await self.save_screenshot(main_page, "error_code_page_not_loaded")
                return False
            
            # 第九步：获取验证码
            logger.info("第九步：获取验证码")
            verification_code = await self.get_verification_code(email_page)
            if not verification_code:
                if (
                    provider_type == 'wryx_outlook'
                    and self.last_verification_failure_reason == "wryx_outlook_no_code"
                    and self.temp_email_wryx_record
                ):
                    await self._run_blocking_io(
                        self._mark_imported_outlook_account_failed,
                        self.temp_email_wryx_record,
                        "no_verification_email",
                    )
                logger.error("获取验证码失败，注册终止")
                return False
            
            # 第十步：输入验证码
            logger.info("第十步：输入验证码")
            logger.info(f"验证码: {verification_code}")
            await self._natural_pause("验证码输入前等待页面稳定", 2.0, 5.0)
            
            code_input_ok = await self._input_verification_code_quality(main_page, verification_code)
            if code_input_ok:
                logger.info("✓ 验证码已输入，等待系统验证...")
                await asyncio.sleep(0.5)
            else:
                logger.error("❌ 验证码输入失败")
                await self.save_screenshot(main_page, "error_code_type_failed")
                return False
            
            # 等待验证码验证结果
            logger.info("等待验证码验证结果...")
            code_accepted = False
            max_wait_times = 15  # 最多等待15秒
            
            for check_i in range(max_wait_times):
                # 检查是否出现了生日选择界面（说明验证码正确）
                year_input = await main_page.query_selector("input[placeholder='Year']")
                if not year_input:
                    year_input = await main_page.query_selector("input[placeholder*='Year']")
                
                if year_input:
                    is_visible = await year_input.is_visible()
                    if is_visible:
                        code_accepted = True
                        logger.info(f"[线程{self.thread_id}] ✓ 验证码验证成功")
                        break
                await asyncio.sleep(1)
            
            if not code_accepted:
                logger.error("❌ 验证码验证失败，生日选择界面未出现")
                await self.save_screenshot(main_page, "error_code_rejected")
                return False
            
            await self.save_screenshot(main_page, "08_code_input")
            
            # 第十一步：填写出生日期（完全对齐Selenium成功逻辑）
            logger.info("第十一步：填写出生日期")

            # 输入年份
            year = random.randint(1990, 2000)
            try:
                # Selenium使用的选择器
                year_input = await main_page.query_selector("input[class*='gate_birthday-picker-input'][placeholder='Year']")
                if not year_input:
                    year_input = await main_page.query_selector("input[placeholder='Year']")
                if year_input:
                    year_filled, input_value = await self._fill_input_quality(
                        year_input,
                        str(year),
                        "年份",
                    )
                    if not year_filled:
                        await self.save_screenshot(main_page, "error_year_input_failed")
                        return False
                else:
                    logger.error("❌ 未找到年份输入框")

                    # 打印所有输入框用于诊断
                    try:
                        all_inputs = await main_page.query_selector_all('input')
                        logger.error(f"   页面上共有 {len(all_inputs)} 个input元素:")
                        for i, inp in enumerate(all_inputs[:5], 1):
                            placeholder = await inp.get_attribute('placeholder')
                            input_type = await inp.get_attribute('type')
                            logger.error(f"   输入框{i}: type='{input_type}', placeholder='{placeholder}'")
                    except:
                        pass

                    raise Exception("未找到年份输入框")
            except Exception as e:
                if "未找到年份输入框" not in str(e):
                    logger.error(f"❌ 输入年份异常: {str(e)}")
                await self.save_screenshot(main_page, "error_year_input_exception")
                return False
            await asyncio.sleep(self._random_delay_seconds(1, 2))

            # 选择月份（完全对齐Selenium）
            logger.info("选择月份...")
            month_select = None
            month_selectors = [
                # Selenium中的选择器（按顺序）
                "div.lv-select-view:has-text('Month')",  # 精准匹配
                "div[class*='lv-select-view']:has-text('Month')",  # 包含Month文本
                "div[placeholder='Month']",
                "div[class*='lv-select'] div:has-text('Month')",
                "div[class*='lv-select-view']"  # 第一个
            ]

            for idx, selector in enumerate(month_selectors, 1):
                try:
                    logger.info(f"  尝试月份选择器{idx}...")
                    month_elem = await main_page.query_selector(selector)
                    if month_elem:
                        is_visible = await month_elem.is_visible()
                        if is_visible:
                            month_select = month_elem
                            logger.info(f"  ✓ 找到月份选择器（方法{idx}）")
                            break
                except Exception as e:
                    logger.debug(f"  方法{idx}失败: {e}")
                    continue

            if not month_select:
                logger.error("未找到月份选择框，保存截图...")
                await self.save_screenshot(main_page, "error_month_not_found")
                return False

            month_dropdown_clicked = await self._click_element_quality(
                month_select,
                "月份下拉框",
                timeout=10000,
            )
            if not month_dropdown_clicked:
                await self.save_screenshot(main_page, "error_month_dropdown_click_failed")
                return False
            await asyncio.sleep(self._random_delay_seconds(1, 2))

            # 等待下拉选项加载
            logger.info("等待月份选项加载...")
            await asyncio.sleep(1)
            await self.save_screenshot(main_page, "11_month_dropdown_opened")

            # 随机选择一个月份（1-12）
            month_num = random.randint(1, 12)
            month_names = {
                1: "January", 2: "February", 3: "March", 4: "April",
                5: "May", 6: "June", 7: "July", 8: "August",
                9: "September", 10: "October", 11: "November", 12: "December"
            }
            month_name = month_names[month_num]
            logger.info(f"准备选择月份: {month_name} ({month_num})")

            # 多种方式尝试选择月份选项（对齐Selenium，等待最多10秒）
            month_option = None
            max_wait = 10

            for wait_i in range(max_wait):
                month_option_selectors = [
                    f"div.lv-select-option:text-is('{month_name}')",
                    f"div[class*='lv-select-option']:text-is('{month_name}')",
                    f"div[class*='lv-select-option']:has-text('{month_name}')",
                    f"li[class*='option']:text-is('{month_name}')",
                    f"*[class*='option']:text-is('{month_name}')"
                ]

                for idx, selector in enumerate(month_option_selectors, 1):
                    try:
                        month_elem = await main_page.query_selector(selector)
                        if month_elem:
                            is_visible = await month_elem.is_visible()
                            if is_visible:
                                month_option = month_elem
                                logger.info(f"  ✓ 找到月份选项（方法{idx}）")
                                break
                    except:
                        continue

                if month_option:
                    break

                if wait_i == 0:
                    logger.info(f"  等待选项出现... (1/{max_wait})")
                await asyncio.sleep(1)

            if not month_option:
                # 打印所有可见的选项用于调试
                logger.warning("未找到月份选项，打印所有可见选项...")
                try:
                    all_options = await main_page.query_selector_all("*[class*='option']")
                    logger.info(f"页面上有 {len(all_options)} 个option元素:")
                    for i, opt in enumerate(all_options[:20], 1):
                        try:
                            if await opt.is_visible():
                                text = await opt.text_content()
                                class_name = await opt.get_attribute('class')
                                logger.info(f"  选项{i}: {text} (class={class_name})")
                        except:
                            pass
                except:
                    pass
                await self.save_screenshot(main_page, "error_month_option_not_found")
                return False

            month_option_clicked = await self._click_element_quality(
                month_option,
                f"月份选项 {month_name}",
                timeout=10000,
            )
            if not month_option_clicked:
                await self.save_screenshot(main_page, "error_month_option_click_failed")
                return False
            logger.info(f"✓ 已选择月份: {month_name}")
            await asyncio.sleep(self._random_delay_seconds(1, 2))

            # 选择日期（完全对齐Selenium）
            logger.info("选择日期...")
            day_select = None
            day_selectors = [
                "div.lv-select-view:has-text('Day')",
                "div[class*='lv-select-view']:has-text('Day')",
                "div[placeholder='Day']",
                "div[class*='lv-select'] div:has-text('Day')"
            ]

            for idx, selector in enumerate(day_selectors, 1):
                try:
                    logger.info(f"  尝试日期选择器{idx}...")
                    day_elem = await main_page.query_selector(selector)
                    if day_elem:
                        is_visible = await day_elem.is_visible()
                        if is_visible:
                            day_select = day_elem
                            logger.info(f"  ✓ 找到日期选择器（方法{idx}）")
                            break
                except Exception as e:
                    logger.debug(f"  方法{idx}失败: {e}")
                    continue

            if not day_select:
                logger.error("未找到日期选择框")
                await self.save_screenshot(main_page, "error_day_not_found")
                return False

            day_dropdown_clicked = await self._click_element_quality(
                day_select,
                "日期下拉框",
                timeout=10000,
            )
            if not day_dropdown_clicked:
                await self.save_screenshot(main_page, "error_day_dropdown_click_failed")
                return False
            await asyncio.sleep(self._random_delay_seconds(1, 2))

            # 等待下拉选项加载
            logger.info("等待日期选项加载...")
            await asyncio.sleep(1)
            await self.save_screenshot(main_page, "11_day_dropdown_opened")

            # 根据月份确定最大天数
            max_day = 28 if month_num == 2 else (30 if month_num in [4, 6, 9, 11] else 31)
            day = random.randint(1, max_day)
            logger.info(f"准备选择日期: {day}")

            # 多种方式尝试选择日期选项（对齐Selenium）
            day_option = None
            for wait_i in range(max_wait):
                day_option_selectors = [
                    f"div.lv-select-option:text-is('{day}')",
                    f"div[class*='lv-select-option']:text-is('{day}')",
                    f"div[class*='lv-select-option']:has-text('{day}')",
                    f"li[class*='option']:text-is('{day}')",
                    f"*[class*='option']:text-is('{day}')"
                ]

                for idx, selector in enumerate(day_option_selectors, 1):
                    try:
                        day_elem = await main_page.query_selector(selector)
                        if day_elem:
                            is_visible = await day_elem.is_visible()
                            if is_visible:
                                day_option = day_elem
                                logger.info(f"  ✓ 找到日期选项（方法{idx}）")
                                break
                    except:
                        continue

                if day_option:
                    break

                if wait_i == 0:
                    logger.info(f"  等待日期选项出现...")
                await asyncio.sleep(1)

            if not day_option:
                logger.error("未找到日期选项")
                await self.save_screenshot(main_page, "error_day_option_not_found")
                return False

            day_option_clicked = await self._click_element_quality(
                day_option,
                f"日期选项 {day}",
                timeout=10000,
            )
            if not day_option_clicked:
                await self.save_screenshot(main_page, "error_day_option_click_failed")
                return False
            logger.info(f"✓ 已选择日期: {day}")
            await asyncio.sleep(self._random_delay_seconds(1, 2))
            await self.save_screenshot(main_page, "11_birthday_entered")
            logger.info(f"[线程{self.thread_id}] ✓ 出生日期填写成功")
            
            # 第十二步：点击Next完成注册
            logger.info("第十二步：点击Next完成注册")
            await self._natural_pause("出生日期填写完成后停留", 1.5, 4.0)
            
            next_btn = await main_page.query_selector("button:has-text('Next')")
            if not next_btn:
                next_btn = await main_page.query_selector("button[class*='next']")
            
            if next_btn:
                is_disabled = await next_btn.get_attribute('disabled')
                if is_disabled:
                    logger.error("❌ Next按钮被禁用")
                    await self.save_screenshot(main_page, "error_next_disabled")
                    return False

                next_clicked = await self._click_element_quality(
                    next_btn,
                    "Next按钮",
                    timeout=10000,
                )
                if not next_clicked:
                    await self.save_screenshot(main_page, "error_next_click_failed")
                    return False
            else:
                logger.error("❌ 未找到Next按钮")
                await self.save_screenshot(main_page, "error_next_not_found")
                return False

            # 等待页面跳转（如果5秒没反应就再次点击Next按钮）
            logger.info("等待页面跳转，判断注册是否成功...")
            registration_success = False
            max_retry = 10

            for retry in range(max_retry):
                await asyncio.sleep(0.5)

                current_url = main_page.url
                logger.info(f"当前URL: {current_url}")

                if 'login' not in current_url.lower() and 'signup' not in current_url.lower():
                    logger.info(f"[线程{self.thread_id}] ✓ 注册提交成功")
                    registration_success = True
                    break
                else:
                    logger.info(f"⚠️ 5秒内未跳转注册成功页面，重新点击Next按钮 ({retry + 1}/{max_retry})...")
                    next_btn = await main_page.query_selector("button:has-text('Next')")
                    if not next_btn:
                        next_btn = await main_page.query_selector("button[class*='next']")
                    if next_btn:
                        try:
                            is_disabled = await next_btn.get_attribute('disabled')
                            if not is_disabled:
                                await self._click_element_quality(
                                    next_btn,
                                    "Next按钮重试",
                                    timeout=5000,
                                )
                        except:
                            pass

            if registration_success:
                logger.info("第十三步：注册提交成功后轻量读取当前页面 Cookie")
                sessionid = await self.wait_for_registration_sessionid_cookie(
                    main_page,
                    max_wait_seconds=15,
                    poll_interval=1,
                )
                self.save_registration_cookie_result(sessionid=sessionid)
            else:
                logger.error("❌ 注册失败：页面仍在登录/注册页")
                registration_success = False
            
            await self.save_screenshot(main_page, "10_final_page")
            
            # 计算总耗时
            end_time = time.time()
            total_time = end_time - self.start_time
            minutes = int(total_time // 60)
            seconds = int(total_time % 60)
            end_datetime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # ????????????????
            if registration_success:
                logger.info("=" * 60)
                logger.info("✅✅✅ 注册成功！")
                logger.info("=" * 60)
                logger.info(f"注册邮箱: {self.temp_email}")
                logger.info(f"注册密码: {self.password}")
                logger.info(f"Sessionid状态: {'已获取' if sessionid else '未获取，已留空保存'}")
                # 使用已初始化的变量
                logger.info(f"出生日期: {year}-{month_name if month_name else 'unknown'}-{day if day else 'unknown'}")
                logger.info(f"开始时间: {datetime.fromtimestamp(self.start_time).strftime('%Y-%m-%d %H:%M:%S')}")
                logger.info(f"结束时间: {end_datetime}")
                logger.info(f"总耗时: {minutes}分{seconds}秒 ({total_time:.2f}秒)")
                logger.info("=" * 60)
                if self.roxy_window_lease is not None:
                    keep_browser_open = True
                    logger.info(
                        f"[线程{self.thread_id}] Roxy 窗口保持打开，当前任务线程将结束"
                    )
                elif not self.headless and self.detached_browser_process is not None:
                    keep_browser_open = True
                    logger.info(f"[线程{self.thread_id}] 显示窗口注册完成后浏览器保持打开，当前任务线程将结束")
                elif not self.headless:
                    logger.warning(f"[线程{self.thread_id}] 显示窗口未使用分离Chrome启动，任务结束时将关闭普通Playwright窗口")
            else:
                logger.info("=" * 60)
                logger.info("❌❌❌ 注册失败！")
                logger.info("=" * 60)
                logger.info(f"失败邮箱: {self.temp_email}")
                logger.info(f"测试密码: {self.password}")
                logger.info(f"总耗时: {minutes}分{seconds}秒 ({total_time:.2f}秒)")
                logger.info("失败的账号不会被保存")
                logger.info("=" * 60)
            
            return registration_success
            
        except asyncio.CancelledError:
            logger.warning(f"[线程{self.thread_id}] 任务已停止")
            return False

        except Exception as e:
            if is_stop_requested() or self._stop_requested:
                logger.warning(f"[线程{self.thread_id}] 任务因停止请求而中断")
                return False
            logger.error(f"注册过程发生错误: {e}", exc_info=True)
            if self.start_time:
                end_time = time.time()
                total_time = end_time - self.start_time
                minutes = int(total_time // 60)
                seconds = int(total_time % 60)
                logger.info(f"耗时: {minutes}分{seconds}秒")
            return False
        
        finally:
            # 关闭浏览器
            try:
                should_stop_runtime = is_stop_requested() or self._stop_requested
                has_detached_browser = self.detached_browser_process is not None
                has_roxy_browser = self.roxy_window_lease is not None
                if browser and not has_roxy_browser and (should_stop_runtime or not keep_browser_open):
                    await browser.close()
                    logger.info("浏览器已关闭")
                if playwright and (has_roxy_browser or should_stop_runtime or not keep_browser_open or has_detached_browser):
                    await playwright.stop()
            except Exception as e:
                logger.error(f"关闭浏览器时出错: {e}")
            finally:
                if self.roxy_window_lease is not None:
                    release_current_roxy_window(self.roxy_window_lease, self.thread_id)
                    self.roxy_window_lease = None
                if not keep_browser_open or is_stop_requested() or self._stop_requested:
                    self.detached_browser_process = None
                    self.detached_browser_port = None
                    self.detached_browser_profile_dir = None
                self.context_instance = None
                self.browser_instance = None
                self.playwright_instance = None
                self.main_task = None


def run_single_registration(
    thread_id,
    headless,
    debug_mode,
    total_count,
    specified_email=None,
    forced_email_provider=None,
):
    """单个线程执行注册任务
    
    Args:
        thread_id: 线程ID
        headless: 是否使用无头模式
        debug_mode: 是否开启调试模式
        total_count: 总任务数
        specified_email: 指定使用的临时邮箱网站
    
    Returns:
        bool: 是否成功
    """
    try:
        if is_stop_requested():
            logger.warning(f"[线程{thread_id}] 检测到停止信号，跳过未开始的任务")
            return None

        logger.info(f"[线程{thread_id}] 开始注册")
        
        # 为每个线程创建独立的事件循环
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
        async def _register():
            # 每个线程创建独立的注册实例，传入thread_id用于隔离标识
            register_bot = DreaminaRegisterPlaywrightUSA(
                headless=headless, 
                debug_mode=debug_mode,
                thread_id=thread_id,
                specified_email=specified_email,
                forced_email_provider=forced_email_provider,
            )
            register_bot.attach_event_loop(loop)
            register_active_registration(register_bot)
            try:
                return await register_bot.register()
            finally:
                unregister_active_registration(register_bot)
        
        success = loop.run_until_complete(_register())
        loop.close()

        if success is None:
            logger.info(f"[线程{thread_id}] ⏹ 任务已停止")
            return None

        logger.info(f"[线程{thread_id}] {'✅ 注册成功' if success else '❌ 注册失败'}")
        return success

    except asyncio.CancelledError:
        logger.warning(f"[线程{thread_id}] 任务已停止")
        return False

    except Exception as e:
        if is_stop_requested():
            logger.warning(f"[线程{thread_id}] 已因停止请求中断")
            return False
        logger.error(f"[线程{thread_id}] 执行出错: {e}", exc_info=True)
        return False


def run_single_login(thread_id, headless, debug_mode, account):
    """单个线程执行账号登录任务。"""
    try:
        if is_stop_requested():
            logger.warning(f"[线程{thread_id}] 检测到停止信号，跳过未开始的登录任务")
            return None

        login_email = (account or {}).get("email", "")
        logger.info(f"[线程{thread_id}] 开始登录: {login_email}")

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        async def _login():
            login_bot = DreaminaRegisterPlaywrightUSA(
                headless=headless,
                debug_mode=debug_mode,
                thread_id=thread_id,
                specified_email=None
            )
            login_bot.attach_event_loop(loop)
            register_active_registration(login_bot)
            try:
                return await login_bot.login(
                    login_email=account.get("email"),
                    login_password=account.get("password"),
                    raw_line=account.get("raw_line"),
                    source_file=account.get("source_file"),
                )
            finally:
                unregister_active_registration(login_bot)

        success = loop.run_until_complete(_login())
        loop.close()

        if success is None:
            logger.info(f"[线程{thread_id}] ⏹ 登录任务已停止")
            return None

        logger.info(f"[线程{thread_id}] {'✅ 登录成功' if success else '❌ 登录失败'}")
        return success

    except asyncio.CancelledError:
        logger.warning(f"[线程{thread_id}] 登录任务已停止")
        return False

    except Exception as e:
        if is_stop_requested():
            logger.warning(f"[线程{thread_id}] 登录任务已因停止请求中断")
            return False
        logger.error(f"[线程{thread_id}] 登录执行出错: {e}", exc_info=True)
        return False


def _collect_finished_futures(active_futures, results, task_prefix):
    """回收已完成 future 的结果。"""
    remaining = []
    for task_index, future in active_futures:
        if not future.done():
            remaining.append((task_index, future))
            continue

        try:
            success = future.result()
            if success is None:
                continue
            results.append(bool(success))
            record_controller_task_result(bool(success))
        except FutureCancelledError:
            logger.warning(f"[{task_prefix}{task_index}] 已取消，未计入成功/失败统计")
        except Exception as e:
            if is_stop_requested():
                logger.warning(f"[{task_prefix}{task_index}] 已因停止请求中断")
            else:
                logger.error(f"[{task_prefix}{task_index}] 获取结果失败: {e}")
            results.append(False)
            record_controller_task_result(False)
    return remaining


def _sleep_until_next_launch(last_submit_time, interval_seconds):
    if last_submit_time is None or interval_seconds <= 0:
        return
    while True:
        elapsed = time.time() - last_submit_time
        remaining_wait = interval_seconds - elapsed
        if remaining_wait <= 0 or is_stop_requested():
            break
        time.sleep(min(0.3, remaining_wait))


def _run_tasks_in_controller_batches(executor, task_items, submit_func, max_workers, launch_interval, task_prefix):
    """控制器代理模式：整批任务完成后才启动下一批，避免运行中切换全局代理节点。"""
    results = []
    items = list(task_items)
    total_tasks = len(items)
    max_parallel = max(1, int(max_workers))
    interval_seconds = max(0, int(launch_interval))
    next_index = 0
    batch_no = 0

    logger.info(
        f"[调度] 代理批次模式已启用：每批最多 {max_parallel} 个任务，"
        f"一批全部结束后才允许下一批启动和节点切换"
    )

    while next_index < total_tasks:
        if is_stop_requested():
            logger.warning(f"[调度] 检测到停止信号，剩余 {total_tasks - next_index} 个任务不再启动")
            break

        batch_no += 1
        batch_start = next_index
        batch_end = min(batch_start + max_parallel, total_tasks)
        batch_entries = [
            (task_index + 1, items[task_index])
            for task_index in range(batch_start, batch_end)
        ]
        next_index = batch_end
        active_futures = []
        last_submit_time = None

        logger.info(
            f"[调度] 启动第 {batch_no} 批任务："
            f"{batch_entries[0][0]}-{batch_entries[-1][0]}/{total_tasks}"
        )

        for task_index, task_item in batch_entries:
            if is_stop_requested():
                break

            _sleep_until_next_launch(last_submit_time, interval_seconds)
            if is_stop_requested():
                break

            future = submit_func(task_index, task_item)
            active_futures.append((task_index, future))
            last_submit_time = time.time()

            if interval_seconds > 0 and task_index < batch_entries[-1][0]:
                logger.info(
                    f"[调度] 已启动第 {task_index}/{total_tasks} 个任务，"
                    f"{interval_seconds} 秒后启动本批下一个任务"
                )
            else:
                logger.info(f"[调度] 已启动第 {task_index}/{total_tasks} 个任务")

        while active_futures:
            wait([future for _, future in active_futures], timeout=0.3, return_when=FIRST_COMPLETED)
            active_futures = _collect_finished_futures(active_futures, results, task_prefix)

        logger.info(f"[调度] 第 {batch_no} 批任务已结束")

    return results


def _run_tasks_with_launch_interval(executor, task_items, submit_func, max_workers, launch_interval, task_prefix):
    """按并发上限和启动间隔逐个启动任务。"""
    config = load_browser_config()
    if should_use_controller_batch_schedule(config):
        return _run_tasks_in_controller_batches(
            executor=executor,
            task_items=task_items,
            submit_func=submit_func,
            max_workers=max_workers,
            launch_interval=launch_interval,
            task_prefix=task_prefix,
        )

    results = []
    active_futures = []
    total_tasks = len(task_items)
    max_parallel = max(1, int(max_workers))
    interval_seconds = max(0, int(launch_interval))
    last_submit_time = None

    for task_index, task_item in enumerate(task_items, start=1):
        if is_stop_requested():
            logger.warning(f"[调度] 检测到停止信号，剩余 {total_tasks - task_index + 1} 个任务不再启动")
            break

        while len(active_futures) >= max_parallel:
            if is_stop_requested():
                break
            wait([future for _, future in active_futures], timeout=0.3, return_when=FIRST_COMPLETED)
            active_futures = _collect_finished_futures(active_futures, results, task_prefix)

        if is_stop_requested():
            break

        if last_submit_time is not None and interval_seconds > 0:
            while True:
                elapsed = time.time() - last_submit_time
                remaining_wait = interval_seconds - elapsed
                if remaining_wait <= 0:
                    break
                if is_stop_requested():
                    break

                if active_futures:
                    wait(
                        [future for _, future in active_futures],
                        timeout=min(0.3, remaining_wait),
                        return_when=FIRST_COMPLETED,
                    )
                    active_futures = _collect_finished_futures(active_futures, results, task_prefix)
                else:
                    time.sleep(min(0.3, remaining_wait))

            if is_stop_requested():
                break

        future = submit_func(task_index, task_item)
        active_futures.append((task_index, future))
        last_submit_time = time.time()

        if interval_seconds > 0 and task_index < total_tasks:
            logger.info(
                f"[调度] 已启动第 {task_index}/{total_tasks} 个任务，"
                f"{interval_seconds} 秒后再尝试启动下一个任务"
            )
        else:
            logger.info(f"[调度] 已启动第 {task_index}/{total_tasks} 个任务")

        active_futures = _collect_finished_futures(active_futures, results, task_prefix)

    while active_futures:
        wait([future for _, future in active_futures], timeout=0.3, return_when=FIRST_COMPLETED)
        active_futures = _collect_finished_futures(active_futures, results, task_prefix)

    return results


async def test_wryx_graph_mail_flow():
    """本地测试导入 Outlook 邮箱 + Microsoft Graph 取码链路。"""
    provider = None
    for candidate in get_source_mail_providers():
        if candidate.get("provider_type") == "wryx_outlook":
            provider = candidate
            break
    if not provider:
        logger.error("未找到 WRYX Outlook 邮箱提供商配置")
        return False

    register_bot = DreaminaRegisterPlaywrightUSA(
        headless=True,
        debug_mode=False,
        thread_id="wryx-test",
        forced_email_provider="outlook",
    )

    try:
        email_value = await register_bot._get_temp_email_from_wryx_outlook(provider)
        register_bot.temp_email = email_value
        register_bot.temp_email_provider = provider.get("name")
        logger.info(f"[WRYX测试] 已从 user_mail.txt 取出 Outlook 邮箱: {email_value}")

        verification_code = await register_bot._get_verification_code_from_wryx_outlook(provider)
        if verification_code:
            logger.info(f"[WRYX测试] Graph 提取验证码成功: {verification_code}")
            return True

        logger.warning("[WRYX测试] Graph 可请求但未提取到验证码")
        return False
    except Exception as e:
        logger.error(f"[WRYX测试] 失败: {e}", exc_info=True)
        return False


def main(
    headless=True,
    debug_mode=False,
    total_count=1,
    max_workers=3,
    specified_email=None,
    launch_interval=DEFAULT_LAUNCH_INTERVAL_SPEC,
    forced_email_provider=None,
):
    """主函数 - 多线程模式

    Args:
        headless: 是否使用无头模式（True=不显示窗口，False=显示窗口）
        debug_mode: 是否开启调试模式（保存截图）
        total_count: 总运行次数（默认1次）
        max_workers: 并发线程数（默认3个）
        specified_email: 指定使用的临时邮箱网站（可选）
        launch_interval: 新任务启动间隔（秒）
    """
    global CHROME_PATH, BROWSER_DISPLAY_NAME
    reset_stop_state()
    cleanup_stale_login_browser_profiles_once()
    total_count, max_workers = normalize_runtime_limits(
        total_count,
        max_workers,
    )
    launch_interval = resolve_launch_interval_seconds(launch_interval)

    script_start_time = time.time()
    script_start_datetime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 生成本次运行的时间戳文件名（格式：accounts_20260208_143025.txt）
    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    DreaminaRegisterPlaywrightUSA._timestamp_filename = f"accounts_{timestamp_str}.txt"

    logger.info("=" * 60)
    logger.info("即梦国际版自动注册脚本启动 v6.0 (Seedance 2.0 美区专用版)")
    logger.info(f"脚本启动时间: {script_start_datetime}")
    logger.info(f"总运行次数: {total_count} 次")
    logger.info(f"并发线程数: {max_workers} 个")
    logger.info(f"并发启动间隔: {launch_interval} 秒")
    logger.info(f"本次独立文件: {DreaminaRegisterPlaywrightUSA._timestamp_filename}")
    logger.info("注册流程已跳过普通浏览动作；只保留必要页面检测、验证码轮询和账号结果读取")
    logger.info("=" * 60)

    if headless:
        logger.info("🔇 无头模式已启用（浏览器在后台运行，不显示窗口）")
    else:
        logger.info("🖥️  显示浏览器窗口（可以看到完整过程）")

    if debug_mode:
        logger.info("📷 调试模式已启用（将保存截图）")

    if specified_email:
        logger.info(f"📧 指定使用临时邮箱: {specified_email}")
    if forced_email_provider:
        logger.info(f"📧 强制使用临时邮箱源: {forced_email_provider}")

    logger.info("=" * 60)
    logger.info("⭐ 美区注册模式 ⭐")
    logger.info("注册URL: https://dreamina.capcut.com/ai-tool/home")
    logger.info("=" * 60)
    if launch_interval > 0:
        logger.info(f"⚡ 错峰启动模式：每隔 {launch_interval} 秒尝试启动 1 个新线程")
    else:
        logger.info("⚡ 已关闭错峰启动额外等待，按并发上限立即补位启动")
    logger.info("=" * 60)

    # 保存指定的邮箱到类变量
    DreaminaRegisterPlaywrightUSA._specified_email = specified_email
    DreaminaRegisterPlaywrightUSA._forced_email_provider = forced_email_provider

    registration_config = load_browser_config()
    configured_browser_choice = str(registration_config.get("browser_choice") or "").strip().lower()
    CHROME_PATH, BROWSER_DISPLAY_NAME = resolve_configured_browser_path(registration_config)
    roxy_pool = None
    if is_roxy_browser_choice(registration_config):
        logger.info(f"[✓] 注册流程使用{ROXY_BROWSER_DISPLAY_NAME} 多窗口模式")
        roxy_pool = create_roxy_window_pool_from_config(registration_config)
        if max_workers > roxy_pool.window_count:
            logger.warning(
                f"[Roxy] 配置窗口数为 {roxy_pool.window_count}，并发数量从 {max_workers} 自动调整为 {roxy_pool.window_count}"
            )
            max_workers = roxy_pool.window_count
        logger.info(f"[Roxy] 可用窗口: {', '.join(roxy_pool.window_names)}")
    elif CHROME_PATH:
        logger.info(f"[✓] 注册流程使用{BROWSER_DISPLAY_NAME}: {CHROME_PATH}")
    else:
        if configured_browser_choice and configured_browser_choice != "chromium":
            logger.warning(
                f"[!] 注册流程配置为 {configured_browser_choice}，但未找到可用浏览器，将使用内置Playwright Chromium"
            )
        else:
            logger.info("[✓] 注册流程使用内置Playwright Chromium")

    # 临时邮箱选择：不再读取或保存配置里的旧默认邮箱源。
    email_config = registration_config
    active_email_names = get_configured_mail_provider_names(email_config)
    if forced_email_provider:
        selected_email = None
    else:
        selected_email = specified_email if specified_email in active_email_names else None

    if _verbose_runtime_log_enabled():
        print("=" * 60)
        print("当前临时邮箱提供商：")
        print("=" * 60)
        if selected_email:
            print(f"当前临时邮箱网站策略: 指定使用 {selected_email}")
        else:
            print("当前临时邮箱网站策略: 随机选择")
        print(f"候选项: {' / '.join(active_email_names)}")
        disabled_email_names = _config_list(email_config.get("email_disabled_providers"))
        if disabled_email_names:
            print(f"已禁用: {' / '.join(disabled_email_names)}")
        print("=" * 60)

    specified_email = selected_email

    # 使用线程池执行多线程注册
    executor = ThreadPoolExecutor(max_workers=max_workers)
    if roxy_pool is not None:
        set_current_roxy_window_pool(roxy_pool)
    set_current_executor(executor)
    try:
        with executor:
            results = _run_tasks_with_launch_interval(
                executor=executor,
                task_items=list(range(1, total_count + 1)),
                submit_func=lambda task_index, _: executor.submit(
                    run_single_registration,
                    thread_id=task_index,
                    headless=headless,
                    debug_mode=debug_mode,
                    total_count=total_count,
                    specified_email=specified_email,
                    forced_email_provider=forced_email_provider,
                ),
                max_workers=max_workers,
                launch_interval=launch_interval,
                task_prefix="任务",
            )
    finally:
        clear_current_executor(executor)
        if roxy_pool is not None:
            clear_current_roxy_window_pool(roxy_pool)
    
    # 统计结果
    success_count = sum(results)
    fail_count = len(results) - success_count
    stopped = is_stop_requested()
    
    # 计算脚本总运行时间
    script_end_time = time.time()
    script_end_datetime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    script_total_time = script_end_time - script_start_time
    script_minutes = int(script_total_time // 60)
    script_seconds = int(script_total_time % 60)
    
    logger.info("=" * 60)
    logger.info("程序结束 - 执行统计")
    logger.info(f"脚本启动时间: {script_start_datetime}")
    logger.info(f"脚本结束时间: {script_end_datetime}")
    logger.info(f"脚本总运行时间: {script_minutes}分{script_seconds}秒 ({script_total_time:.2f}秒)")
    logger.info(f"总运行次数: {total_count} 次")
    logger.info(f"并发线程数: {max_workers} 个")
    logger.info(f"并发启动间隔: {launch_interval} 秒")
    logger.info(f"成功: {success_count} 个")
    logger.info(f"失败: {fail_count} 个")
    logger.info("本轮注册使用轻量 Cookie 保存模式：未执行 IP、积分或 AI Video 检测")
    if len(results) > 0:
        logger.info(f"成功率: {success_count/len(results)*100:.1f}%")
    if stopped:
        logger.info("本次执行由用户手动停止")
    logger.info("=" * 60)

    return {
        "success_count": success_count,
        "fail_count": fail_count,
        "total_count": len(results),
        "start_time": script_start_datetime,
        "end_time": script_end_datetime,
        "duration_seconds": script_total_time,
        "stopped": stopped,
    }


def main_login(headless=True, debug_mode=False, total_count=1, max_workers=3, account_file=None, launch_interval=DEFAULT_LAUNCH_INTERVAL_SPEC):
    """主函数 - 多线程账号登录模式。"""
    global CHROME_PATH
    reset_stop_state()
    cleanup_stale_login_browser_profiles_once()
    total_count, max_workers = normalize_runtime_limits(total_count, max_workers)
    launch_interval = resolve_launch_interval_seconds(launch_interval)

    script_start_time = time.time()
    script_start_datetime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    logger.info("=" * 60)
    logger.info("Flora 账号自动登录脚本启动")
    logger.info(f"脚本启动时间: {script_start_datetime}")
    logger.info(f"计划登录数量: {total_count} 个")
    logger.info(f"并发线程数: {max_workers} 个")
    logger.info(f"并发启动间隔: {launch_interval} 秒")
    logger.info(f"登录账号文件: {account_file or '自动选择：读取 accounts_pending.txt 中的邮箱密码账号'}")
    logger.info("=" * 60)

    if headless:
        logger.info("🔇 无头模式已启用（浏览器在后台运行，不显示窗口）")
    else:
        logger.info("🖥️  显示浏览器窗口（可以看到完整过程）")

    if debug_mode:
        logger.info("📷 调试模式已启用（将保存截图）")

    logger.info("=" * 60)
    logger.info("⭐ 账号自动登录模式 ⭐")
    logger.info(f"登录URL: {FLORA_LOGIN_URL}")
    logger.info("默认读取 accounts_pending.txt 中的邮箱密码账号自动登录")
    if launch_interval > 0:
        logger.info(f"错峰启动：每隔 {launch_interval} 秒尝试启动 1 个新线程")
    else:
        logger.info("已关闭错峰启动额外等待，按并发上限立即补位启动")
    logger.info("=" * 60)

    chrome_auto = find_chrome_browser()
    if chrome_auto:
        logger.info(f"[✓] 自动使用本地Chrome浏览器: {chrome_auto}")
        CHROME_PATH = chrome_auto
    else:
        logger.warning("[!] 未检测到本地Chrome浏览器，将使用Playwright内置Chromium")
        CHROME_PATH = None

    try:
        accounts = load_login_accounts(total_count=total_count, account_file=account_file)
    except Exception as e:
        logger.error(f"读取账号清单失败: {e}")
        return {
            "success_count": 0,
            "fail_count": 0,
            "total_count": 0,
            "start_time": script_start_datetime,
            "end_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "duration_seconds": time.time() - script_start_time,
            "stopped": False,
        }

    if not accounts:
        logger.error("账号清单中没有可用邮箱密码记录")
        return {
            "success_count": 0,
            "fail_count": 0,
            "total_count": 0,
            "start_time": script_start_datetime,
            "end_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "duration_seconds": time.time() - script_start_time,
            "stopped": False,
        }

    logger.info(f"本次实际加载账号数量: {len(accounts)}")

    executor = ThreadPoolExecutor(max_workers=min(max_workers, len(accounts)))
    set_current_executor(executor)
    try:
        with executor:
            results = _run_tasks_with_launch_interval(
                executor=executor,
                task_items=accounts,
                submit_func=lambda task_index, account: executor.submit(
                    run_single_login,
                    thread_id=task_index,
                    headless=headless,
                    debug_mode=debug_mode,
                    account=account,
                ),
                max_workers=min(max_workers, len(accounts)),
                launch_interval=launch_interval,
                task_prefix="登录任务",
            )
    finally:
        clear_current_executor(executor)

    success_count = sum(results)
    fail_count = len(results) - success_count
    stopped = is_stop_requested()

    script_end_time = time.time()
    script_end_datetime = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    script_total_time = script_end_time - script_start_time
    script_minutes = int(script_total_time // 60)
    script_seconds = int(script_total_time % 60)

    logger.info("=" * 60)
    logger.info("登录程序结束 - 执行统计")
    logger.info(f"脚本启动时间: {script_start_datetime}")
    logger.info(f"脚本结束时间: {script_end_datetime}")
    logger.info(f"脚本总运行时间: {script_minutes}分{script_seconds}秒 ({script_total_time:.2f}秒)")
    logger.info(f"实际尝试数量: {len(results)} 个")
    logger.info(f"并发线程数: {min(max_workers, len(accounts))} 个")
    logger.info(f"并发启动间隔: {launch_interval} 秒")
    logger.info(f"成功: {success_count} 个")
    logger.info(f"失败: {fail_count} 个")
    if len(results) > 0:
        logger.info(f"成功率: {success_count/len(results)*100:.1f}%")
    if stopped:
        logger.info("本次登录执行由用户手动停止")
    logger.info("=" * 60)

    return {
        "success_count": success_count,
        "fail_count": fail_count,
        "total_count": len(results),
        "start_time": script_start_datetime,
        "end_time": script_end_datetime,
        "duration_seconds": script_total_time,
        "stopped": stopped,
    }


if __name__ == '__main__':
    import sys
    import argparse
    
    # 创建命令行参数解析器
    parser = argparse.ArgumentParser(description='即梦国际版自动注册脚本 - Seedance 2.0 美区专用版 v6.0')
    parser.add_argument('--show-browser', action='store_true', 
                       help='显示浏览器窗口')
    parser.add_argument('--headless', action='store_true', 
                       help='无头模式，不显示浏览器窗口（默认）')
    parser.add_argument('--debug', action='store_true', 
                       help='调试模式，保存截图')
    parser.add_argument('--count', type=int, default=1, 
                       help='总运行次数（默认1次）')
    parser.add_argument('--threads', type=int, default=3, 
                       help='并发线程数（默认3个）')
    parser.add_argument('--launch-interval', type=str, default=DEFAULT_LAUNCH_INTERVAL_SPEC,
                       help='新线程启动间隔，支持 0 / 固定秒数 / 秒-秒，默认 2-4')
    parser.add_argument('--email', type=str, default=None,
                       help='temporary email provider: outlook / wryx.cc')
    parser.add_argument('--show-machine-code', '--show-mac', dest='show_machine_code', action='store_true',
                       help='显示当前设备复合机器码并退出')
    parser.add_argument('--generate-key', action='store_true',
                       help='根据指定复合机器码生成唯一卡密并退出')
    parser.add_argument('--machine-code', '--mac', dest='machine_code', type=str, default=None,
                       help='与 --generate-key 搭配使用的复合机器码')
    parser.add_argument('--license-key', type=str, default=None,
                       help='运行前用于激活/验证的卡密')
    parser.add_argument('--login-mode', action='store_true',
                       help='使用账号清单执行自动登录，而不是注册')
    parser.add_argument('--account-file', type=str, default=None,
                       help='登录模式下使用的账号清单文件路径')
    parser.add_argument('--test-wryx-graph', action='store_true',
                       help='只测试导入 Outlook 邮箱 -> Microsoft Graph 拉 Inbox/Junk -> 提取验证码链路')
    
    args = parser.parse_args()

    if args.show_machine_code:
        sys.exit(0 if show_local_mac_addresses() else 1)

    if args.generate_key:
        if not args.machine_code:
            print("错误: --generate-key 需要配合 --machine-code 使用")
            sys.exit(1)
        try:
            normalized_machine_code = format_machine_code(args.machine_code)
            license_key = generate_license_key_for_machine_code(args.machine_code)
            print("=" * 60)
            print("卡密生成结果")
            print("=" * 60)
            print(f"绑定机器码: {normalized_machine_code}")
            print(f"唯一密钥: {license_key}")
            print("=" * 60)
            sys.exit(0)
        except Exception as e:
            print(f"错误: 生成卡密失败: {e}")
            sys.exit(1)
    
    # 验证邮箱参数
    if args.email:
        valid_emails = [p['name'] for p in get_source_mail_providers()]
        normalized_email_arg = _normalize_provider_weight_name(args.email)
        if normalized_email_arg not in valid_emails:
            print(f"错误: 无效的邮箱网站 '{args.email}'")
            print(f"有效的选项: {', '.join(valid_emails + ['outlook'])}")
            sys.exit(1)
        args.email = normalized_email_arg

    if not ensure_license_access(args.license_key):
        sys.exit(1)

    if args.test_wryx_graph:
        sys.exit(0 if asyncio.run(test_wryx_graph_mail_flow()) else 1)

    try:
        resolved_launch_interval = resolve_launch_interval_seconds(args.launch_interval)
    except ValueError as exc:
        parser.error(str(exc))
    
    # 确定是否使用无头模式
    if args.show_browser:
        headless = False
        logger.info("=" * 60)
        logger.info("⚙️  检测到 --show-browser 参数，将显示浏览器窗口")
        logger.info("=" * 60)
    else:
        headless = True  # 默认使用无头模式
    
    debug_mode = args.debug
    
    # 多线程模式运行
    if args.login_mode:
        main_login(
            headless=headless,
            debug_mode=debug_mode,
            total_count=args.count,
            max_workers=args.threads,
            account_file=args.account_file,
            launch_interval=resolved_launch_interval,
        )
    else:
        main(
            headless=headless,
            debug_mode=debug_mode,
            total_count=args.count,
            max_workers=args.threads,
            specified_email=args.email,
            launch_interval=resolved_launch_interval,
        )
                      


