# -*- coding: utf-8 -*-
"""seedance autoV6.0 启动器 GUI。"""

import json
import logging
import os
import queue
import re
import sys
import threading
import time
import traceback
import subprocess
import random
import csv
import urllib.error
import urllib.parse
import urllib.request
from decimal import Decimal, InvalidOperation
from datetime import datetime
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

from machine_code import get_primary_mac_record
from license_client import (
    DEFAULT_LICENSE_SERVER_URL,
    OnlineLicenseClient,
    OnlineLicenseError,
    is_v5_license_key,
    mask_license_key as mask_online_license_key,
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
CONFIG_PATH = APP_BASE_DIR / "browser_config.json"
ACCOUNTS_DIR = APP_BASE_DIR / "registered_accounts_usa"
USER_MAIL_FILE_PATH = ACCOUNTS_DIR / "user_mail.txt"
MAIL_USED_FILE_PATH = ACCOUNTS_DIR / "mail_used.txt"
LOG_FILE_PATH = APP_BASE_DIR / "dreamina_register_usa.log"
LAUNCHER_LOG_FILE = APP_BASE_DIR / "seedance_launcher_startup.log"
LOGIN_BROWSER_PROFILES_DIR = APP_BASE_DIR / "login_browser_profiles"
ICON_PATH = APP_BASE_DIR / "movie.ico"
APP_NAME = "seedance autoV6.0"
MAX_PARALLEL_COUNT = None
MIN_LAUNCH_INTERVAL_SECONDS = 2
MAX_LAUNCH_INTERVAL_SECONDS = 4
DEFAULT_LAUNCH_INTERVAL_SPEC = "2-4"
CHILD_STATS_PREFIX = "__VIDEO_AUTO_STATS__"
DEFAULT_REGISTER_EMAIL_SOURCE_MODE = "outlook"
SHOW_HEADLESS_MODE_BUTTON = False
DEFAULT_ROXY_WINDOW_NAMES = ["LOR-1", "LOR-2", "LOR-3"]
TASK_LABELS = {
    "register": "注册",
    "login": "登录",
}


def decode_child_output_line(raw_line):
    """Decode child-process output from either UTF-8 or Windows Chinese encodings."""
    if isinstance(raw_line, str):
        return raw_line.rstrip("\r\n")

    data = raw_line.rstrip(b"\r\n")
    for encoding_name in ("utf-8-sig", "utf-8", "gb18030", "cp936", "mbcs"):
        try:
            return data.decode(encoding_name)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", errors="replace")


os.chdir(APP_BASE_DIR)


BG_COLOR = "#081426"
CARD_COLOR = "#101d33"
CARD_ALT_COLOR = "#12213a"
TEXT_COLOR = "#f4f7fb"
MUTED_COLOR = "#9bb0c9"
ACCENT_COLOR = "#4e8cff"
SUCCESS_COLOR = "#4dd0a8"
FAIL_COLOR = "#ff8a80"
WARNING_COLOR = "#ffb74d"
ENTRY_BG = "#172640"
ENTRY_FG = "#f4f7fb"
PANEL_BORDER_COLOR = "#233855"
LOG_BG_COLOR = "#061123"
LICENSE_SESSION_CACHE_SECONDS = 12 * 60 * 60
LICENSE_HEARTBEAT_INTERVAL_MS = LICENSE_SESSION_CACHE_SECONDS * 1000
LICENSE_NETWORK_GRACE_SECONDS = 12 * 60 * 60
LICENSE_NETWORK_ERROR_CODES = {
    "NETWORK_ERROR",
    "NETWORK_TIMEOUT",
    "REQUEST_FAILED",
    "HEARTBEAT_FAILED",
}

DISCLAIMER_TEXT = """
免责声明

1. 本工具仅供学习、测试和流程验证使用，请确保你的使用场景合法、合规，并符合目标平台的服务条款。
2. 因账号、网络、代理、浏览器环境、第三方站点、验证码、风控策略变化等导致的失败、限制、封禁或数据损失，均需自行承担风险。
3. 卡密与当前设备复合机器码绑定，仅限授权设备使用。更换主机硬件或系统环境后，可能需要重新授权。
4. 运行过程中会在程序目录生成日志文件、配置文件以及账号结果文件，请自行妥善保管。
5. 使用本程序即表示你已知悉并接受以上说明。
""".strip()


def load_config():
    """读取本地配置。"""
    if not CONFIG_PATH.exists():
        return {}

    try:
        return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_config(config):
    """保存本地配置。"""
    CONFIG_PATH.write_text(
        json.dumps(config, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def parse_roxy_window_names_text(value):
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]

    parts = re.split(r"[,，;；\r\n\t]+", str(value or ""))
    return [part.strip() for part in parts if part.strip()]


def format_roxy_window_names_text(value):
    names = parse_roxy_window_names_text(value)
    if not names:
        names = list(DEFAULT_ROXY_WINDOW_NAMES)
    return ", ".join(names)


def apply_roxy_gui_settings(config, api_key_text, window_names_text):
    api_key = str(api_key_text or "").strip()
    if not api_key:
        raise ValueError("Roxy API Key不能为空")

    window_names = parse_roxy_window_names_text(window_names_text)
    if not window_names:
        raise ValueError("Roxy窗口名称不能为空")

    updated = dict(config or {})
    updated["roxy_api_key"] = api_key
    updated["roxy_window_names"] = window_names
    if not str(updated.get("browser_choice") or "").strip():
        updated["browser_choice"] = "roxy"
    return updated


def get_roxy_gui_initial_values(config=None):
    config = load_config() if config is None else dict(config or {})
    api_key = str(config.get("roxy_api_key") or "")
    window_names = config.get("roxy_window_names") or DEFAULT_ROXY_WINDOW_NAMES
    return api_key, format_roxy_window_names_text(window_names)


def get_wryx_buy_api_base_url():
    config = load_config()
    return str(config.get("wryx_buy_api_base_url") or "http://api.shankeyun.com").strip().rstrip("/")


def format_balance_value(balance):
    text = format(balance, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def query_wryx_balance(card):
    card = str(card or "").strip()
    if not card:
        raise ValueError("闪客云卡号不能为空")

    url = f"{get_wryx_buy_api_base_url()}/api/balance?{urllib.parse.urlencode({'card': card})}"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0",
        },
        method="GET",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            response_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        try:
            error_text = exc.read().decode("utf-8", errors="replace")
        except Exception:
            error_text = str(exc)
        raise RuntimeError(f"闪客云余额查询失败: HTTP {exc.code} {error_text[:200]}")
    except urllib.error.URLError as exc:
        raise RuntimeError(f"闪客云余额查询网络失败: {exc}")

    try:
        data = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"闪客云余额接口返回非 JSON 内容: {response_text[:200]}") from exc

    if isinstance(data, dict) and str(data.get("status")) == "0":
        raise RuntimeError(f"闪客云余额查询失败: {data.get('msg') or data}")
    if not isinstance(data, dict) or "balance" not in data:
        raise RuntimeError(f"闪客云余额接口缺少 balance 字段: {response_text[:200]}")

    try:
        return Decimal(str(data.get("balance")))
    except (InvalidOperation, ValueError) as exc:
        raise RuntimeError(f"闪客云余额字段格式异常: {data.get('balance')}") from exc


def normalize_user_mail_record(raw_value):
    text = str(raw_value or "").strip().strip("\ufeff")
    if not text:
        return None, "empty"

    parts = [part.strip() for part in re.split(r"-{4,}", text) if part.strip()]
    if len(parts) != 4:
        return None, "format"

    email, password, client_id, refresh_token = parts
    if not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email):
        return None, "email"
    if not password or not client_id or not refresh_token:
        return None, "missing"
    return "----".join([email, password, client_id, refresh_token]), ""


def read_user_mail_records(path=USER_MAIL_FILE_PATH):
    if not Path(path).exists():
        return []

    records = []
    seen_emails = set()
    try:
        for line in Path(path).read_text(encoding="utf-8-sig", errors="ignore").splitlines():
            record, _reason = normalize_user_mail_record(line)
            if not record:
                continue
            email_key = record.split("----", 1)[0].lower()
            if email_key in seen_emails:
                continue
            seen_emails.add(email_key)
            records.append(record)
    except Exception:
        return []
    return records


def read_user_mail_count(path=USER_MAIL_FILE_PATH):
    return len(read_user_mail_records(path))


def read_mail_used_count(path=MAIL_USED_FILE_PATH):
    return len(read_user_mail_records(path))


def iter_import_mail_candidates(file_path):
    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", errors="ignore", newline="") as f:
            reader = csv.reader(f)
            for row in reader:
                cells = [str(item or "").strip() for item in row]
                cells = [item for item in cells if item]
                if not cells:
                    continue
                lowered_cells = [item.lower() for item in cells[:4]]
                if lowered_cells == ["email", "password", "client_id", "refresh_token"]:
                    continue
                if len(cells) >= 4 and "----" not in cells[0]:
                    yield "----".join(cells[:4])
                else:
                    yield cells[0]
        return

    for line in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
        yield line


def save_license_binding(machine_code, license_key, server_url="", session_info=None):
    """保存激活后的卡密绑定。"""
    config = load_config()
    now_ts = int(time.time())
    config["license_key"] = normalize_license_display(license_key)
    config["license_machine_code"] = machine_code
    config["license_mac"] = machine_code
    config["license_binding_type"] = "online"
    config["license_activated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    config["license_last_verified_ts"] = now_ts
    config["license_server_url"] = server_url or config.get("license_server_url") or DEFAULT_LICENSE_SERVER_URL
    if session_info:
        session_expires_at = session_info.get("session_expires_at")
        if session_expires_at:
            try:
                config["license_session_expires_ts"] = int(session_expires_at)
            except Exception:
                pass
        config["license_session_expires_at"] = session_info.get("session_expires_at_text") or ""
    if not config.get("license_session_expires_ts"):
        config["license_session_expires_ts"] = now_ts + LICENSE_SESSION_CACHE_SECONDS
        config["license_session_expires_at"] = datetime.fromtimestamp(
            config["license_session_expires_ts"]
        ).strftime("%Y-%m-%d %H:%M:%S")
    save_config(config)


def mask_license_key(license_key):
    """脱敏展示卡密。"""
    return mask_online_license_key(license_key)


class QueueLoggingHandler(logging.Handler):
    """将 logging 输出转发到 UI 队列。"""

    def __init__(self, output_queue):
        super().__init__(level=logging.INFO)
        self.output_queue = output_queue

    def emit(self, record):
        try:
            message = self.format(record)
        except Exception:
            message = record.getMessage()
        self.output_queue.put(("log", message))


class QueueStream:
    """将 print/stdout/stderr 输出转发到 UI 队列。"""

    def __init__(self, output_queue):
        self.output_queue = output_queue
        self.buffer = ""

    def write(self, text):
        if not text:
            return 0

        self.buffer += str(text)
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            line = line.rstrip("\r")
            if line:
                self.output_queue.put(("log", line))
        return len(text)

    def flush(self):
        line = self.buffer.strip()
        if line:
            self.output_queue.put(("log", line))
        self.buffer = ""


class SeedanceLauncherApp:
    """seedance autoV6.0 桌面启动器。"""

    def __init__(self, root):
        self.root = root
        self.root.withdraw()
        self.root.title(APP_NAME)
        self.root.geometry("1180x820")
        self.root.minsize(1080, 760)
        self.root.configure(bg=BG_COLOR)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._apply_icon()
        self._write_launcher_log("启动器开始初始化")
        self._cleanup_login_browser_profiles_at_startup()

        self.output_queue = queue.Queue()
        self.running = False
        self.runner_thread = None
        self.task_states = {
            "register": self._new_task_state(),
            "login": self._new_task_state(),
        }
        self.thread_results = {}
        self.last_mode_name = "未运行"
        self.has_result = False
        self.runner_module = None
        self.stop_button = None
        self.stop_requested = False
        self.last_run_stopped = False

        self.current_mac_record = get_primary_mac_record()
        if not self.current_mac_record:
            self._show_fatal_error("无法获取当前设备复合机器码，程序无法继续。")
            self.root.destroy()
            return

        self.current_mac = self.current_mac_record["formatted_mac"]
        self.active_license_key = "NOLICENSE" if is_nolicense_mode() else ""
        self.license_client = None
        self.license_session = {}
        self.license_server_url = ""
        self.license_heartbeat_after_id = None
        self.last_license_error_code = ""
        self.last_license_error_message = ""

        self.count_var = tk.StringVar(value="1")
        self.threads_var = tk.StringVar(value="2")
        self.launch_interval_var = tk.StringVar(
            value=DEFAULT_LAUNCH_INTERVAL_SPEC
        )
        self.mac_var = tk.StringVar(value=self.current_mac)
        self.license_var = tk.StringVar(value="NOLICENSE" if is_nolicense_mode() else "未激活")
        self.status_var = tk.StringVar(value="就绪")
        self.success_var = tk.StringVar(value="0")
        self.fail_var = tk.StringVar(value="0")
        self.email_source_var = tk.StringVar(value=DEFAULT_REGISTER_EMAIL_SOURCE_MODE)
        self.wryx_card_var = tk.StringVar(value="")
        self.wryx_balance_var = tk.StringVar(value="未查询")
        self.user_mail_status_var = tk.StringVar(value="")
        roxy_api_key, roxy_window_names = get_roxy_gui_initial_values()
        self.roxy_api_key_var = tk.StringVar(value=roxy_api_key)
        self.roxy_window_names_var = tk.StringVar(value=roxy_window_names)
        self.wryx_balance_value = None
        self.wryx_balance_card = ""
        self.wryx_balance_refreshing = False
        self.wryx_card_var.trace_add("write", lambda *_args: self._invalidate_wryx_balance())

        self.show_button = None
        self.hide_button = None
        self.login_show_button = None
        self.login_hide_button = None
        self.open_accounts_button = None
        self.wryx_card_entry = None
        self.wryx_balance_button = None
        self.import_mail_button = None
        self.roxy_save_button = None
        self.clear_log_button = None
        self.log_text = None
        self.ui_ready = False
        self.last_action_name = "注册"

        self._set_buttons_enabled(False)
        self.root.after(50, self._startup_flow)
        self.root.after(120, self._drain_output_queue)

    def _apply_icon(self):
        if ICON_PATH.exists():
            try:
                self.root.iconbitmap(str(ICON_PATH))
            except Exception:
                pass

    def _build_layout(self):
        main = tk.Frame(self.root, bg=BG_COLOR, padx=12, pady=12)
        main.pack(fill="both", expand=True)

        header = tk.Frame(
            main,
            bg=CARD_ALT_COLOR,
            padx=24,
            pady=18,
            highlightthickness=1,
            highlightbackground=PANEL_BORDER_COLOR,
        )
        header.pack(fill="x")

        header_top = tk.Frame(header, bg=CARD_ALT_COLOR)
        header_top.pack(fill="x")

        logo_box = tk.Frame(
            header_top,
            bg="#102b5c",
            width=74,
            height=66,
            highlightthickness=1,
            highlightbackground="#2868d9",
        )
        logo_box.pack(side="left", padx=(0, 22))
        logo_box.pack_propagate(False)
        tk.Label(
            logo_box,
            text="▣",
            bg="#102b5c",
            fg="#5f9cff",
            font=("Microsoft YaHei UI", 34, "bold"),
        ).pack(expand=True)

        title_block = tk.Frame(header_top, bg=CARD_ALT_COLOR)
        title_block.pack(side="left", fill="y", expand=False)
        tk.Label(
            title_block,
            text=APP_NAME,
            bg=CARD_ALT_COLOR,
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 26, "bold"),
        ).pack(anchor="w")

        status_card = tk.Frame(
            header_top,
            bg="#172640",
            padx=18,
            pady=12,
            highlightthickness=1,
            highlightbackground=PANEL_BORDER_COLOR,
        )
        status_card.pack(side="right", anchor="ne")
        status_row = tk.Frame(status_card, bg="#172640")
        status_row.pack(anchor="w")
        tk.Label(
            status_row,
            text="●",
            bg="#172640",
            fg="#1683ff",
            font=("Microsoft YaHei UI", 13, "bold"),
        ).pack(side="left", padx=(0, 10))
        tk.Label(
            status_row,
            text="状态：",
            bg="#172640",
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 11, "bold"),
        ).pack(side="left")
        tk.Label(
            status_row,
            textvariable=self.status_var,
            bg="#172640",
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 11, "bold"),
        ).pack(side="left")
        tk.Label(
            status_card,
            text="准备就绪，可开始执行",
            bg="#172640",
            fg=MUTED_COLOR,
            font=("Microsoft YaHei UI", 9),
        ).pack(anchor="w", pady=(8, 0))

        header_actions = tk.Frame(header, bg=CARD_ALT_COLOR)
        header_actions.pack(fill="x", pady=(18, 0))

        self.stop_button = self._make_small_button(
            header_actions,
            text="■  停止执行",
            bg="#d93448",
            command=self.stop_task,
        )
        self.stop_button.pack(side="left", padx=(0, 14))

        self.open_accounts_button = self._make_small_button(
            header_actions,
            text="▣  打开账号文件",
            bg="#ea7024",
            command=self.open_accounts_dir,
        )
        self.open_accounts_button.pack(side="left", padx=(0, 14))

        self.show_button = self._make_small_button(
            header_actions,
            text="▶  一键启动(显示)",
            bg="#1768f2",
            command=lambda: self.start_task(headless=False, task_kind="register"),
        )
        self.show_button.pack(side="left")

        if SHOW_HEADLESS_MODE_BUTTON:
            self.hide_button = self._make_small_button(
                header_actions,
                text="▶  一键启动(隐藏)",
                bg="#00897b",
                command=lambda: self.start_task(headless=True, task_kind="register"),
            )
            self.hide_button.pack(side="left", padx=(14, 0))
        else:
            self.hide_button = None
        self.login_show_button = None
        self.login_hide_button = None

        content_row = tk.Frame(main, bg=BG_COLOR)
        content_row.pack(fill="both", expand=True, pady=(10, 0))

        left_panel = tk.Frame(content_row, bg=BG_COLOR, width=420)
        left_panel.pack(side="left", fill="y", padx=(0, 14))
        left_panel.pack_propagate(False)

        self._build_execution_panel(left_panel)
        self._build_mail_panel(left_panel)
        self._build_roxy_panel(left_panel)

        right_panel = self._make_panel(content_row, padx=16, pady=16)
        right_panel.pack(side="left", fill="both", expand=True)
        self._build_log_panel(right_panel)

    def _make_panel(self, parent, padx=18, pady=16):
        return tk.Frame(
            parent,
            bg=CARD_COLOR,
            padx=padx,
            pady=pady,
            highlightthickness=1,
            highlightbackground=PANEL_BORDER_COLOR,
        )

    def _add_panel_header(self, parent, title, icon_text):
        header = tk.Frame(parent, bg=CARD_COLOR)
        header.pack(fill="x", pady=(0, 12))
        tk.Label(
            header,
            text=icon_text,
            bg=CARD_COLOR,
            fg=ACCENT_COLOR,
            font=("Microsoft YaHei UI", 14, "bold"),
        ).pack(side="left", padx=(0, 10))
        tk.Label(
            header,
            text=title,
            bg=CARD_COLOR,
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 13, "bold"),
        ).pack(side="left")

    def _build_field_row(self, parent, label, hint, variable, font_size=11):
        row = tk.Frame(parent, bg=CARD_COLOR)
        row.pack(fill="x", pady=(0, 12))

        label_box = tk.Frame(row, bg=CARD_COLOR, width=170, height=58)
        label_box.pack(side="left", fill="y", padx=(0, 14))
        label_box.pack_propagate(False)
        tk.Label(
            label_box,
            text=label,
            bg=CARD_COLOR,
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(anchor="w")
        if hint:
            tk.Label(
                label_box,
                text=hint,
                bg=CARD_COLOR,
                fg=MUTED_COLOR,
                font=("Microsoft YaHei UI", 8),
                wraplength=160,
                justify="left",
            ).pack(anchor="w", pady=(2, 0))

        tk.Entry(
            row,
            textvariable=variable,
            bg=ENTRY_BG,
            fg=ENTRY_FG,
            relief="flat",
            bd=0,
            font=("Consolas", font_size),
            insertbackground=ENTRY_FG,
        ).pack(side="left", fill="x", expand=True, ipady=7)

    def _build_execution_panel(self, parent):
        panel = self._make_panel(parent)
        panel.pack(fill="x", pady=(0, 10))
        self._add_panel_header(panel, "执行参数", "⚙")
        self._build_field_row(panel, "执行数量", "本次执行的任务总数", self.count_var)
        self._build_field_row(panel, "并发数量", "并发执行，失败几率通常越高", self.threads_var)
        self._build_field_row(
            panel,
            "并发间隔(秒，自动)",
            "0 / fixed seconds / range seconds, e.g. 0 / 3 / 2-4.",
            self.launch_interval_var,
        )

    def _build_roxy_panel(self, parent):
        panel = self._make_panel(parent)
        panel.pack(fill="x", pady=(0, 10))
        self._add_panel_header(panel, "Roxy Browser配置", "◎")
        self._build_field_row(panel, "API Key", "Roxy Browser API Key", self.roxy_api_key_var, font_size=10)
        self._build_field_row(
            panel,
            "窗口名称",
            "用逗号分隔，例如 LOR-1,LOR-2,LOR-3",
            self.roxy_window_names_var,
            font_size=10,
        )

        action_row = tk.Frame(panel, bg=CARD_COLOR)
        action_row.pack(fill="x")
        self.roxy_save_button = self._make_small_button(
            action_row,
            text="▣  保存Roxy配置",
            bg="#1768f2",
            command=self.save_roxy_settings,
        )
        self.roxy_save_button.pack(side="right")

    def _build_mail_panel(self, parent):
        panel = self._make_panel(parent)
        panel.pack(fill="x")
        self._add_panel_header(panel, "邮箱源", "✉")

        self.email_source_var.set(DEFAULT_REGISTER_EMAIL_SOURCE_MODE)
        row = tk.Frame(panel, bg=CARD_COLOR)
        row.pack(fill="x", pady=(0, 12))
        label_box = tk.Frame(row, bg=CARD_COLOR, width=170, height=58)
        label_box.pack(side="left", fill="y", padx=(0, 14))
        label_box.pack_propagate(False)
        tk.Label(
            label_box,
            text="Outlook邮箱",
            bg=CARD_COLOR,
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(anchor="w")
        tk.Label(
            label_box,
            text="用于发送/接收邮件",
            bg=CARD_COLOR,
            fg=MUTED_COLOR,
            font=("Microsoft YaHei UI", 8),
        ).pack(anchor="w", pady=(2, 0))
        tk.Label(
            row,
            text="Outlook邮箱",
            bg=ENTRY_BG,
            fg=ENTRY_FG,
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=12,
            pady=8,
            anchor="w",
        ).pack(side="left", fill="x", expand=True)

        tk.Label(
            panel,
            textvariable=self.user_mail_status_var,
            bg=CARD_COLOR,
            fg=MUTED_COLOR,
            font=("Microsoft YaHei UI", 9),
        ).pack(anchor="w", pady=(0, 10))

        import_row = tk.Frame(panel, bg=CARD_COLOR)
        import_row.pack(fill="x")
        self.import_mail_button = self._make_small_button(
            import_row,
            text="⇩  邮箱导入",
            bg="#263a58",
            command=self.import_user_mail_file,
        )
        self.import_mail_button.pack(side="right")
        self.wryx_balance_button = self._make_small_button(
            import_row,
            text="⟳  刷新邮箱",
            bg="#263a58",
            command=self.refresh_wryx_balance,
        )
        self.wryx_balance_button.pack(side="right", padx=(0, 8))
        self.wryx_card_var.set(str(USER_MAIL_FILE_PATH))
        self._on_email_source_changed()

    def _build_log_panel(self, parent):
        top_bar = tk.Frame(parent, bg=CARD_COLOR)
        top_bar.pack(fill="x")

        left_title = tk.Frame(top_bar, bg=CARD_COLOR)
        left_title.pack(side="left")
        tk.Label(
            left_title,
            text="▻",
            bg=CARD_COLOR,
            fg=ACCENT_COLOR,
            font=("Microsoft YaHei UI", 14, "bold"),
        ).pack(side="left", padx=(0, 10))
        tk.Label(
            left_title,
            text="运行日志",
            bg=CARD_COLOR,
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 13, "bold"),
        ).pack(side="left")

        tk.Label(
            top_bar,
            text=f"日志文件:  {LOG_FILE_PATH.name}",
            bg=CARD_COLOR,
            fg=MUTED_COLOR,
            font=("Consolas", 10),
        ).pack(side="right")

        self.log_text = scrolledtext.ScrolledText(
            parent,
            bg=LOG_BG_COLOR,
            fg="#dfe8f3",
            relief="flat",
            bd=0,
            insertbackground=TEXT_COLOR,
            font=("Consolas", 10),
            wrap="word",
            height=20,
        )
        self.log_text.pack(fill="both", expand=True, pady=(14, 12))
        self.log_text.configure(state="disabled")

        bottom_bar = tk.Frame(parent, bg=CARD_COLOR)
        bottom_bar.pack(fill="x")
        tk.Label(
            bottom_bar,
            text="日志将实时记录程序运行信息，便于排查问题与回溯。",
            bg=CARD_COLOR,
            fg=MUTED_COLOR,
            font=("Microsoft YaHei UI", 9),
        ).pack(side="left")
        self.clear_log_button = self._make_small_button(
            bottom_bar,
            text="▥  清空日志",
            bg="#263a58",
            command=self.clear_log,
        )
        self.clear_log_button.pack(side="right")

    def _write_launcher_log(self, message):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(LAUNCHER_LOG_FILE, "a", encoding="utf-8") as file:
                file.write(f"{timestamp} - {message}\n")
        except Exception:
            pass

    def _cleanup_login_browser_profiles_at_startup(self):
        stats = cleanup_stale_profile_dirs(
            LOGIN_BROWSER_PROFILES_DIR,
            max_age_seconds=DEFAULT_PROFILE_MAX_AGE_SECONDS,
        )
        if stats.get("process_scan_failed"):
            self._write_launcher_log(f"profile cleanup skipped: {stats.get('process_scan_warning', '')}")
            return
        self._write_launcher_log(
            "profile cleanup: scanned={scanned}, deleted={deleted}, recent={skipped_recent}, "
            "in_use={skipped_in_use}, failed={failed}".format(**stats)
        )

    def _show_fatal_error(self, message):
        self._write_launcher_log(f"致命错误: {message}")
        try:
            messagebox.showerror(APP_NAME, message, parent=self.root)
        except Exception:
            pass

    def _center_window(self, window, width, height):
        window.update_idletasks()
        screen_width = window.winfo_screenwidth()
        screen_height = window.winfo_screenheight()
        x = max((screen_width - width) // 2, 0)
        y = max((screen_height - height) // 2, 0)
        window.geometry(f"{width}x{height}+{x}+{y}")

    def _build_stat_card(self, parent, title, value_var, color):
        card = tk.Frame(parent, bg=CARD_COLOR, padx=18, pady=18)

        tk.Label(
            card,
            text=title,
            bg=CARD_COLOR,
            fg=MUTED_COLOR,
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(anchor="w")

        tk.Label(
            card,
            textvariable=value_var,
            bg=CARD_COLOR,
            fg=color,
            font=("Microsoft YaHei UI", 22, "bold"),
            pady=6,
        ).pack(anchor="w")

        return card

    def _make_button(self, parent, text, bg, command):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg="#ffffff",
            activebackground=bg,
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 12, "bold"),
            padx=18,
            pady=12,
        )

    def _make_small_button(self, parent, text, bg, command):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=bg,
            fg="#ffffff",
            activebackground=bg,
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=18,
            pady=9,
        )

    def _startup_flow(self):
        try:
            self.root.withdraw()
            self._write_launcher_log(f"当前机器码: {self.current_mac}")

            if not self._show_disclaimer_dialog():
                self._write_launcher_log("用户未同意免责声明，启动结束")
                self.root.destroy()
                return

            if not self._ensure_license_authorized():
                self._write_launcher_log("卡密未通过验证，启动结束")
                self.root.destroy()
                return

            if not self.ui_ready:
                self._build_layout()
                self.root.update_idletasks()
                self._center_window(self.root, 1180, 820)
                self.ui_ready = True

            self._refresh_license_summary()
            self._schedule_license_heartbeat()
            self._append_log(
                f"{datetime.now():%Y-%m-%d %H:%M:%S} - 启动器初始化完成，当前机器码: {self.current_mac}"
            )
            self._set_buttons_enabled(True)
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
            self._write_launcher_log("启动器初始化完成")
        except Exception as exc:
            self._write_launcher_log(f"启动流程异常: {exc}")
            self._write_launcher_log(traceback.format_exc())
            self._show_fatal_error(f"启动流程异常：{exc}\n\n详细日志见：{LAUNCHER_LOG_FILE.name}")
            self.root.destroy()

    def _show_disclaimer_dialog(self):
        accepted = {"value": False}
        dialog = tk.Toplevel(self.root)
        dialog.title(f"{APP_NAME} - 免责声明")
        dialog.geometry("900x680")
        dialog.minsize(860, 640)
        dialog.configure(bg="#eef3f9")
        dialog.grab_set()
        dialog.attributes("-topmost", True)
        dialog.resizable(False, False)
        self._center_window(dialog, 900, 680)
        dialog.lift()
        dialog.focus_force()

        container = tk.Frame(dialog, bg="#eef3f9", padx=28, pady=28)
        container.pack(fill="both", expand=True)

        panel = tk.Frame(
            container,
            bg="#ffffff",
            padx=34,
            pady=34,
            highlightbackground="#d3ddea",
            highlightthickness=1,
        )
        panel.pack(fill="both", expand=True)

        tk.Label(
            panel,
            text="使用前确认",
            bg="#ffffff",
            fg="#3378ff",
            font=("Microsoft YaHei UI", 12, "bold"),
        ).pack(anchor="w")

        tk.Label(
            panel,
            text="免责声明与使用条款",
            bg="#ffffff",
            fg="#162235",
            font=("Microsoft YaHei UI", 24, "bold"),
        ).pack(anchor="w", pady=(16, 8))

        tk.Label(
            panel,
            text="请确认你将在合法授权和合规场景下使用本工具。",
            bg="#ffffff",
            fg="#5f738e",
            font=("Microsoft YaHei UI", 11),
        ).pack(anchor="w", pady=(0, 18))

        summary_card = tk.Frame(panel, bg="#f4f7fb", padx=22, pady=18)
        summary_card.pack(fill="x", pady=(0, 18))

        tk.Label(
            summary_card,
            text="仅限个人学习、技术交流与合规自动化测试",
            bg="#f4f7fb",
            fg="#162235",
            font=("Microsoft YaHei UI", 14, "bold"),
        ).pack(anchor="w")

        tk.Label(
            summary_card,
            text="若用于违规注册、批量牟利或破坏目标平台生态，风险和责任均由使用者自行承担。",
            bg="#f4f7fb",
            fg="#5f738e",
            font=("Microsoft YaHei UI", 11),
            wraplength=720,
            justify="left",
        ).pack(anchor="w", pady=(12, 0))

        terms_card = tk.Frame(
            panel,
            bg="#f8fbff",
            padx=20,
            pady=18,
            highlightbackground="#d3ddea",
            highlightthickness=1,
        )
        terms_card.pack(fill="x", pady=(0, 14))

        tk.Label(
            terms_card,
            text="条款内容",
            bg="#f8fbff",
            fg="#162235",
            font=("Microsoft YaHei UI", 13, "bold"),
        ).pack(anchor="w", pady=(0, 12))

        text = scrolledtext.ScrolledText(
            terms_card,
            bg="#f8fbff",
            fg="#1e2f45",
            relief="flat",
            bd=0,
            font=("Microsoft YaHei UI", 11),
            wrap="word",
            padx=4,
            pady=4,
            height=6,
            insertbackground="#1e2f45",
        )
        text.pack(fill="both", expand=True)
        text.insert("1.0", DISCLAIMER_TEXT)
        text.configure(state="disabled")

        buttons = tk.Frame(panel, bg="#ffffff")
        buttons.pack(fill="x", pady=(6, 0))

        def cancel():
            accepted["value"] = False
            dialog.destroy()

        def confirm():
            accepted["value"] = True
            dialog.destroy()

        tk.Button(
            buttons,
            text="我已阅读并同意",
            command=confirm,
            bg="#22c55e",
            fg="#ffffff",
            activebackground="#1fb657",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 13, "bold"),
            padx=30,
            pady=14,
            width=22,
        ).pack(side="left")

        tk.Button(
            buttons,
            text="拒绝并退出",
            command=cancel,
            bg="#ffffff",
            fg="#162235",
            activebackground="#f5f7fb",
            activeforeground="#162235",
            relief="flat",
            bd=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 13, "bold"),
            padx=30,
            pady=14,
            width=16,
            highlightbackground="#d3ddea",
            highlightthickness=1,
        ).pack(side="right")

        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.wait_window()
        return accepted["value"]

    def _ensure_license_authorized(self):
        if is_nolicense_mode():
            self.active_license_key = "NOLICENSE"
            self.license_client = None
            self.license_session = {}
            self.license_server_url = ""
            self.last_license_error_code = ""
            self.last_license_error_message = ""
            self._write_launcher_log("NOLICENSE mode enabled; skip license authorization")
            return True

        config = load_config()
        stored_key = (config.get("license_key") or "").strip()
        if stored_key and not is_v5_license_key(stored_key):
            self._write_launcher_log("检测到旧版卡密，本版本只支持 SD5 新卡密，请重新激活")
            stored_key = ""

        if stored_key and self._has_usable_cached_license_session(config):
            self._use_cached_license_session(stored_key, config, reason="12小时授权缓存有效")
            return True

        if stored_key and self._authorize_online_license(stored_key, mode="validate"):
            return True
        if stored_key and self._is_license_network_error(self.last_license_error_code):
            if self._has_valid_cached_license_session(config):
                self._use_cached_license_session(stored_key, config, reason="授权服务器暂不可用，使用本机缓存授权")
                return True
            if self._has_license_network_grace(config):
                self._use_cached_license_session(stored_key, config, reason="授权服务器暂不可用，进入网络异常宽限")
                return True

        return self._show_license_dialog()

    def _get_license_server_url(self):
        # Production clients ignore browser_config.json/env overrides to prevent
        # redirecting authorization to a fake server.
        return DEFAULT_LICENSE_SERVER_URL.strip().rstrip("/")

    def _is_license_network_error(self, code):
        code_text = str(code or "").upper()
        if code_text in LICENSE_NETWORK_ERROR_CODES:
            return True
        match = re.fullmatch(r"HTTP_(\d{3})", code_text)
        if not match:
            return False
        status_code = int(match.group(1))
        return 500 <= status_code <= 599

    def _get_cached_license_session_expiry_ts(self, config=None):
        config = config or load_config()
        raw_ts = config.get("license_session_expires_ts")
        try:
            return int(raw_ts or 0)
        except Exception:
            pass

        raw_text = str(config.get("license_session_expires_at") or "").strip()
        if not raw_text:
            return 0
        try:
            return int(datetime.strptime(raw_text, "%Y-%m-%d %H:%M:%S").timestamp())
        except Exception:
            return 0

    def _get_cached_license_session_expiry_text(self, config=None):
        config = config or load_config()
        raw_text = str(config.get("license_session_expires_at") or "").strip()
        if raw_text:
            return raw_text
        expires_ts = self._get_cached_license_session_expiry_ts(config)
        if not expires_ts:
            return "未知"
        return datetime.fromtimestamp(expires_ts).strftime("%Y-%m-%d %H:%M:%S")

    def _has_valid_cached_license_session(self, config=None):
        expires_ts = self._get_cached_license_session_expiry_ts(config)
        return bool(expires_ts and expires_ts > int(time.time()))

    def _is_cached_license_bound_to_current_machine(self, config=None):
        config = config or load_config()
        stored_machine = str(
            config.get("license_machine_code")
            or config.get("license_mac")
            or ""
        ).strip()
        return bool(stored_machine and stored_machine == self.current_mac)

    def _has_usable_cached_license_session(self, config=None):
        config = config or load_config()
        return (
            self._is_cached_license_bound_to_current_machine(config)
            and self._has_valid_cached_license_session(config)
        )

    def _get_license_last_verified_ts(self, config=None):
        config = config or load_config()
        try:
            return int(config.get("license_last_verified_ts") or 0)
        except Exception:
            return 0

    def _has_license_network_grace(self, config=None):
        config = config or load_config()
        if not self._is_cached_license_bound_to_current_machine(config):
            return False
        last_verified_ts = self._get_license_last_verified_ts(config)
        if not last_verified_ts:
            return False
        max_age = LICENSE_SESSION_CACHE_SECONDS + LICENSE_NETWORK_GRACE_SECONDS
        return int(time.time()) - last_verified_ts <= max_age

    def _get_license_network_grace_expiry_text(self, config=None):
        last_verified_ts = self._get_license_last_verified_ts(config)
        if not last_verified_ts:
            return "未知"
        return datetime.fromtimestamp(
            last_verified_ts + LICENSE_SESSION_CACHE_SECONDS + LICENSE_NETWORK_GRACE_SECONDS
        ).strftime("%Y-%m-%d %H:%M:%S")

    def _use_cached_license_session(self, stored_key, config, reason="授权缓存有效"):
        if not is_v5_license_key(stored_key):
            raise RuntimeError("当前 V5 客户端只支持 SD5 新卡密")
        formatted_key = normalize_license_display(stored_key)
        expires_text = self._get_cached_license_session_expiry_text(config)
        if not self._has_valid_cached_license_session(config):
            expires_text = self._get_license_network_grace_expiry_text(config)
        self.active_license_key = formatted_key
        self.license_client = None
        self.license_session = {
            "cached_grace": True,
            "session_expires_at": self._get_cached_license_session_expiry_ts(config),
            "session_expires_at_text": expires_text,
        }
        self.license_server_url = self._get_license_server_url()
        self._write_launcher_log(f"{reason}，有效至 {expires_text}")

    def _authorize_online_license(self, license_key, mode="activate", status_var=None):
        if not is_v5_license_key(license_key):
            self.last_license_error_code = "BAD_LICENSE_FORMAT"
            self.last_license_error_message = "V5 客户端只支持 SD5 新卡密，请使用 V5 后台生成的新卡密。"
            if status_var:
                status_var.set(self.last_license_error_message)
                self.root.update_idletasks()
            return False
        server_url = self._get_license_server_url()
        self.license_server_url = server_url
        client = OnlineLicenseClient(server_url=server_url)

        try:
            if status_var:
                status_var.set("正在连接授权服务器...")
                self.root.update_idletasks()
            if mode == "validate":
                result = client.validate(license_key, self.current_mac, machine_code=self.current_mac)
            else:
                result = client.activate(license_key, self.current_mac, machine_code=self.current_mac)
        except OnlineLicenseError as exc:
            self.last_license_error_code = exc.code
            self.last_license_error_message = exc.message
            self._write_launcher_log(f"联网授权失败 [{exc.code}]: {exc.message}")
            if status_var:
                status_var.set(f"联网授权失败：{exc.message}")
            return False

        formatted_key = normalize_license_display(license_key)
        save_license_binding(self.current_mac, formatted_key, server_url=server_url, session_info=result)
        self.last_license_error_code = ""
        self.last_license_error_message = ""
        self.active_license_key = formatted_key
        self.license_client = client
        self.license_session = result
        self._write_launcher_log(f"联网授权成功，服务器: {server_url}")
        if status_var:
            status_var.set("联网授权成功，正在进入主界面...")
        return True

    def _show_license_dialog(self):
        authorized = {"value": False}
        dialog = tk.Toplevel(self.root)
        dialog.title(f"{APP_NAME} - 卡密验证")
        dialog.geometry("620x320")
        dialog.minsize(600, 300)
        dialog.configure(bg=BG_COLOR)
        dialog.grab_set()
        dialog.attributes("-topmost", True)
        self._center_window(dialog, 620, 320)
        dialog.lift()
        dialog.focus_force()

        container = tk.Frame(dialog, bg=BG_COLOR, padx=22, pady=22)
        container.pack(fill="both", expand=True)

        tk.Label(
            container,
            text="设备未激活，请输入卡密",
            bg=BG_COLOR,
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 20, "bold"),
        ).pack(anchor="w")

        tk.Label(
            container,
            text="当前保存的卡密与本机机器码不匹配，输入正确卡密后才可进入功能主界面。",
            bg=BG_COLOR,
            fg=MUTED_COLOR,
            font=("Microsoft YaHei UI", 11),
        ).pack(anchor="w", pady=(8, 18))

        form = tk.Frame(container, bg=CARD_COLOR, padx=18, pady=18)
        form.pack(fill="both", expand=True)
        form.grid_columnconfigure(1, weight=1)

        tk.Label(
            form,
            text="当前机器码",
            bg=CARD_COLOR,
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 12, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=(0, 16))

        mac_entry = tk.Entry(
            form,
            bg=ENTRY_BG,
            fg=ENTRY_FG,
            relief="flat",
            bd=0,
            font=("Consolas", 14),
            readonlybackground=ENTRY_BG,
        )
        mac_entry.grid(row=0, column=1, sticky="ew", ipady=8, pady=(0, 16))
        mac_entry.insert(0, self.current_mac)
        mac_entry.configure(state="readonly")

        tk.Label(
            form,
            text="输入卡密",
            bg=CARD_COLOR,
            fg=TEXT_COLOR,
            font=("Microsoft YaHei UI", 12, "bold"),
        ).grid(row=1, column=0, sticky="w", padx=(0, 12))

        key_var = tk.StringVar(value="")
        key_entry = tk.Entry(
            form,
            textvariable=key_var,
            bg=ENTRY_BG,
            fg=ENTRY_FG,
            relief="flat",
            bd=0,
            font=("Consolas", 14),
            insertbackground=ENTRY_FG,
        )
        key_entry.grid(row=1, column=1, sticky="ew", ipady=8)

        status_var = tk.StringVar(value="请输入 V5 后台生成的 SD5 新卡密。")
        tk.Label(
            container,
            textvariable=status_var,
            bg=BG_COLOR,
            fg=WARNING_COLOR,
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(anchor="w", pady=(12, 0))

        buttons = tk.Frame(container, bg=BG_COLOR)
        buttons.pack(fill="x", pady=(18, 0))

        def copy_mac():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.current_mac)
            self.root.update_idletasks()
            status_var.set("当前机器码已复制到剪贴板。")

        def paste_license():
            try:
                key_var.set(self.root.clipboard_get().strip())
                key_entry.icursor("end")
                status_var.set("已从剪贴板粘贴卡密。")
            except tk.TclError:
                status_var.set("剪贴板为空，无法粘贴卡密。")

        def cancel():
            authorized["value"] = False
            dialog.destroy()

        def confirm():
            license_key = key_var.get().strip()
            if not license_key:
                messagebox.showwarning("卡密为空", "请输入卡密。", parent=dialog)
                return

            if not self._authorize_online_license(license_key, mode="activate", status_var=status_var):
                messagebox.showerror("验证失败", status_var.get(), parent=dialog)
                return

            authorized["value"] = True
            dialog.destroy()

        self._make_button(buttons, "复制机器码", "#6d4c41", copy_mac).pack(side="left")
        self._make_button(buttons, "粘贴卡密", "#455a64", paste_license).pack(side="left", padx=(10, 0))
        self._make_button(buttons, "退出", "#5c6b7a", cancel).pack(side="right")
        self._make_button(buttons, "验证并进入", "#ef6c00", confirm).pack(side="right", padx=(0, 10))

        key_entry.focus_set()
        key_entry.bind("<Return>", lambda _event: confirm())

        dialog.protocol("WM_DELETE_WINDOW", cancel)
        dialog.wait_window()
        return authorized["value"]

    def _refresh_license_summary(self):
        if is_nolicense_mode():
            self.license_var.set("NOLICENSE")
            return
        self.license_var.set(mask_license_key(self.active_license_key))

    def _schedule_license_heartbeat(self):
        if not self.license_client or not self.license_client.session_token:
            return
        if self.license_heartbeat_after_id:
            try:
                self.root.after_cancel(self.license_heartbeat_after_id)
            except Exception:
                pass
        self.license_heartbeat_after_id = self.root.after(
            LICENSE_HEARTBEAT_INTERVAL_MS,
            self._start_license_heartbeat,
        )

    def _start_license_heartbeat(self):
        self.license_heartbeat_after_id = None
        if not self.license_client or not self.license_client.session_token:
            return
        threading.Thread(target=self._run_license_heartbeat, daemon=True).start()

    def _run_license_heartbeat(self):
        try:
            result = self.license_client.heartbeat(self.current_mac)
        except OnlineLicenseError as exc:
            code, message = exc.code, exc.message
            self.root.after(0, lambda: self._handle_license_heartbeat_failed(code, message))
        except Exception as exc:
            message = str(exc)
            self.root.after(0, lambda: self._handle_license_heartbeat_failed("HEARTBEAT_FAILED", message))
        else:
            self.root.after(0, lambda: self._handle_license_heartbeat_success(result))

    def _handle_license_heartbeat_success(self, result):
        result = result or {}
        self.license_session.update(result)
        session_expires_at = result.get("session_expires_at")
        config = load_config()
        config["license_last_verified_ts"] = int(time.time())
        if session_expires_at:
            try:
                session_expires_ts = int(session_expires_at)
            except Exception:
                session_expires_ts = 0
            if session_expires_ts:
                config["license_session_expires_ts"] = session_expires_ts
                config["license_session_expires_at"] = (
                    result.get("session_expires_at_text")
                    or datetime.fromtimestamp(session_expires_ts).strftime("%Y-%m-%d %H:%M:%S")
                )
        save_config(config)
        self._schedule_license_heartbeat()

    def _handle_license_heartbeat_failed(self, code, message):
        self._write_launcher_log(f"联网授权心跳失败 [{code}]: {message}")
        if self._is_license_network_error(code):
            config = load_config()
            if self._has_valid_cached_license_session(config):
                expires_text = self._get_cached_license_session_expiry_text(config)
                self._write_launcher_log(
                    f"授权心跳网络异常，继续使用缓存授权宽限至 {expires_text}"
                )
                self._schedule_license_heartbeat()
                return
            if self._has_license_network_grace(config):
                expires_text = self._get_license_network_grace_expiry_text(config)
                self._write_launcher_log(
                    f"授权心跳服务器异常，进入网络异常宽限至 {expires_text}"
                )
                self._schedule_license_heartbeat()
                return

        if self.running and not self.stop_requested:
            self.stop_requested = True
            if self.runner_module and hasattr(self.runner_module, "request_stop"):
                try:
                    self.runner_module.request_stop()
                except Exception:
                    pass
        if self._is_license_network_error(code):
            messagebox.showerror("授权服务器异常", f"授权服务器暂不可用，且本机授权缓存/宽限已过期，程序将退出。\n\n{message}")
        else:
            messagebox.showerror("授权已失效", f"联网授权已失效，程序将退出。\n\n{message}")
        self.root.destroy()

    def start_task(self, headless, task_kind="register"):
        if self.running:
            messagebox.showinfo("任务运行中", "当前已有任务在执行，请等待本次执行完成。")
            return

        total_count = self._parse_positive_int(
            self.count_var.get().strip(), "执行数量"
        )
        max_workers = self._parse_positive_int(self.threads_var.get().strip(), "并发数量")
        launch_interval = self._next_launch_interval()
        if total_count is None or max_workers is None or launch_interval is None:
            return

        self.last_action_name = "登录" if task_kind == "login" else "注册"

        self.running = True
        self.has_result = False
        self.stop_requested = False
        self.last_run_stopped = False
        self.thread_results = {}
        self.success_var.set("0")
        self.fail_var.set("0")
        self.last_mode_name = "隐藏窗口" if headless else "显示窗口"
        self.status_var.set(f"{self.last_action_name}中（{self.last_mode_name}）")
        self._set_buttons_enabled(False)

        self._append_log("=" * 78)
        self._append_log(
            f"{datetime.now():%Y-%m-%d %H:%M:%S} - 启动{self.last_action_name}任务：{self.last_mode_name}，"
            f"执行数量={total_count}，并发数量={max_workers}，并发间隔={launch_interval}秒"
        )

        self.runner_thread = threading.Thread(
            target=self._run_login_task if task_kind == "login" else self._run_script_task,
            args=(headless, total_count, max_workers, launch_interval),
            daemon=True,
        )
        self.runner_thread.start()

    def _run_script_task(self, headless, total_count, max_workers, launch_interval):
        try:
            import dreamina_register_playwright_usa as runner
            self.runner_module = runner

            log_handler = QueueLoggingHandler(self.output_queue)
            log_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

            stdout_proxy = QueueStream(self.output_queue)
            stderr_proxy = QueueStream(self.output_queue)
            old_stdout, old_stderr = sys.stdout, sys.stderr

            runner.logger.addHandler(log_handler)
            try:
                sys.stdout = stdout_proxy
                sys.stderr = stderr_proxy
                stats = runner.main(
                    headless=headless,
                    debug_mode=False,
                    total_count=total_count,
                    max_workers=max_workers,
                    specified_email=None,
                    launch_interval=launch_interval,
                ) or {}
                self.output_queue.put(("result", stats))
            finally:
                stdout_proxy.flush()
                stderr_proxy.flush()
                sys.stdout = old_stdout
                sys.stderr = old_stderr
                runner.logger.removeHandler(log_handler)

        except Exception as exc:
            self.output_queue.put(("log", f"{datetime.now():%Y-%m-%d %H:%M:%S} - ERROR - 启动任务失败: {exc}"))
            for line in traceback.format_exc().rstrip().splitlines():
                self.output_queue.put(("log", line))
            self.output_queue.put(("result", {"success_count": 0, "fail_count": 0, "total_count": 0}))
        finally:
            self.runner_module = None
            self.output_queue.put(("done", None))

    def _run_login_task(self, headless, total_count, max_workers, launch_interval):
        try:
            import dreamina_register_playwright_usa as runner
            self.runner_module = runner

            log_handler = QueueLoggingHandler(self.output_queue)
            log_handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))

            stdout_proxy = QueueStream(self.output_queue)
            stderr_proxy = QueueStream(self.output_queue)
            old_stdout, old_stderr = sys.stdout, sys.stderr

            runner.logger.addHandler(log_handler)
            try:
                sys.stdout = stdout_proxy
                sys.stderr = stderr_proxy
                stats = runner.main_login(
                    headless=headless,
                    debug_mode=False,
                    total_count=total_count,
                    max_workers=max_workers,
                    account_file=None,
                    launch_interval=launch_interval,
                ) or {}
                self.output_queue.put(("result", stats))
            finally:
                stdout_proxy.flush()
                stderr_proxy.flush()
                sys.stdout = old_stdout
                sys.stderr = old_stderr
                runner.logger.removeHandler(log_handler)

        except Exception as exc:
            self.output_queue.put(("log", f"{datetime.now():%Y-%m-%d %H:%M:%S} - ERROR - 启动登录任务失败: {exc}"))
            for line in traceback.format_exc().rstrip().splitlines():
                self.output_queue.put(("log", line))
            self.output_queue.put(("result", {"success_count": 0, "fail_count": 0, "total_count": 0}))
        finally:
            self.runner_module = None
            self.output_queue.put(("done", None))

    def _drain_output_queue(self):
        while True:
            try:
                item_type, payload = self.output_queue.get_nowait()
            except queue.Empty:
                break

            if item_type == "log":
                self._append_log(payload)
                self._update_live_counts(payload)
            elif item_type == "result":
                self.has_result = True
                self._apply_result(payload)
            elif item_type == "done":
                self.running = False
                self.stop_requested = False
                self._set_buttons_enabled(True)
                if not self.has_result:
                    self.status_var.set("执行结束")

        self.root.after(120, self._drain_output_queue)

    def _update_live_counts(self, line):
        success_match = re.search(r"\[线程(\d+)\].*(注册成功|登录成功)", line)
        fail_match = re.search(r"\[线程(\d+)\].*(注册失败|登录失败)", line)

        if success_match:
            self.thread_results[int(success_match.group(1))] = True
        elif fail_match:
            self.thread_results[int(fail_match.group(1))] = False
        else:
            return

        success_count = sum(1 for value in self.thread_results.values() if value)
        fail_count = sum(1 for value in self.thread_results.values() if value is False)
        self.success_var.set(str(success_count))
        self.fail_var.set(str(fail_count))

    def _apply_result(self, stats):
        success_count = int(stats.get("success_count", 0) or 0)
        fail_count = int(stats.get("fail_count", 0) or 0)
        self.last_run_stopped = bool(stats.get("stopped"))
        self.success_var.set(str(success_count))
        self.fail_var.set(str(fail_count))

        if self.last_run_stopped:
            self.status_var.set(f"已停止（{self.last_action_name}：成功 {success_count} / 失败 {fail_count}）")
        elif fail_count == 0 and success_count > 0:
            self.status_var.set(f"{self.last_action_name}完成（{self.last_mode_name}）")
        elif fail_count > 0:
            self.status_var.set(f"{self.last_action_name}完成（成功 {success_count} / 失败 {fail_count}）")
        else:
            self.status_var.set(f"{self.last_action_name}结束")

        self._append_log(
            f"{datetime.now():%Y-%m-%d %H:%M:%S} - 本次{self.last_action_name}统计：成功 {success_count} 个，失败 {fail_count} 个"
        )
        if self.last_run_stopped:
            self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - 已按用户请求停止当前{self.last_action_name}任务")

    def _append_log(self, message):
        if not self.log_text:
            return

        text = str(message).rstrip()
        if not text:
            return

        self.log_text.configure(state="normal")
        self.log_text.insert("end", text + "\n")
        self.log_text.see("end")

        line_count = int(self.log_text.index("end-1c").split(".")[0])
        if line_count > 4000:
            self.log_text.delete("1.0", f"{line_count - 3000}.0")

        self.log_text.configure(state="disabled")

    def clear_log(self):
        if not self.log_text:
            return
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

    def _set_buttons_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        for button in (
            self.show_button,
            self.hide_button,
            self.login_show_button,
            self.login_hide_button,
            self.open_accounts_button,
        ):
            if button is not None:
                button.configure(state=state)
        if self.stop_button is not None:
            stop_state = "normal" if self.running and not self.stop_requested else "disabled"
            self.stop_button.configure(
                state=stop_state,
                text="停止中..." if self.stop_requested else "停止执行",
            )

    def stop_task(self):
        if not self.running:
            return
        if self.stop_requested:
            return

        self.stop_requested = True
        self.status_var.set("正在停止...")
        self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - 收到停止请求，正在中断运行中的任务...")
        self._set_buttons_enabled(False)

        if self.runner_module and hasattr(self.runner_module, "request_stop"):
            try:
                self.runner_module.request_stop()
            except Exception as exc:
                self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - 停止任务失败: {exc}")
        else:
            self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - 任务仍在初始化，停止请求未能立即发送")

    def _parse_positive_int(self, raw_value, field_name):
        try:
            value = int(raw_value)
        except ValueError:
            messagebox.showerror("输入错误", f"{field_name}必须是正整数。")
            return None

        if value <= 0:
            messagebox.showerror("输入错误", f"{field_name}必须大于 0。")
            return None

        return value

    def _parse_non_negative_int(self, raw_value, field_name):
        try:
            value = int(raw_value)
        except ValueError:
            messagebox.showerror("输入错误", f"{field_name}必须是非负整数。")
            return None

        if value < 0:
            messagebox.showerror("输入错误", f"{field_name}不能小于 0。")
            return None

        return value

    def open_accounts_dir(self):
        try:
            ACCOUNTS_DIR.mkdir(exist_ok=True)
            subprocess.Popen(
                ["explorer.exe", str(ACCOUNTS_DIR)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as exc:
            messagebox.showerror("打开失败", f"无法打开账号文件夹：{exc}")

    def on_close(self):
        if self.running:
            messagebox.showwarning("任务运行中", "当前任务仍在执行，请等待执行完成后再关闭窗口。")
            return
        if self.license_heartbeat_after_id:
            try:
                self.root.after_cancel(self.license_heartbeat_after_id)
            except Exception:
                pass
        self.root.destroy()


    # ---- Parallel register/login implementation. Later definitions override the
    # original single-task methods above while keeping the existing UI layout.

    def _new_task_state(self):
        return {
            "running": False,
            "process": None,
            "thread": None,
            "stop_requested": False,
            "has_result": False,
            "stats": None,
            "thread_results": {},
            "headless": True,
            "email_source_mode": DEFAULT_REGISTER_EMAIL_SOURCE_MODE,
            "wryx_card": "",
        }

    def _task_label(self, task_kind):
        return TASK_LABELS.get(task_kind, task_kind)

    def _parse_launch_interval_spec(self):
        raw_value = (self.launch_interval_var.get() or "").strip()
        if not raw_value:
            raw_value = DEFAULT_LAUNCH_INTERVAL_SPEC
            self.launch_interval_var.set(raw_value)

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

            value = int(parts[0])
            if value < 0:
                raise ValueError
            return value
        except Exception:
            messagebox.showerror(
                "Input Error",
                "Use 0, fixed seconds, or seconds-seconds, e.g. 0 / 3 / 2-4.",
            )
            return None

    def _next_launch_interval(self):
        return self._parse_launch_interval_spec()

    def _any_task_running(self):
        return any(state.get("running") for state in self.task_states.values())

    def save_roxy_settings(self):
        if self._any_task_running():
            messagebox.showwarning("任务运行中", "请等待当前任务结束后再保存Roxy配置。")
            return

        try:
            config = apply_roxy_gui_settings(
                load_config(),
                self.roxy_api_key_var.get(),
                self.roxy_window_names_var.get(),
            )
            save_config(config)
        except ValueError as exc:
            messagebox.showerror("输入错误", str(exc))
            return
        except Exception as exc:
            messagebox.showerror("保存失败", f"保存Roxy配置失败：{exc}")
            return

        self.roxy_api_key_var.set(str(config.get("roxy_api_key") or ""))
        self.roxy_window_names_var.set(
            format_roxy_window_names_text(config.get("roxy_window_names"))
        )
        self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - Roxy配置已保存到 browser_config.json")
        messagebox.showinfo("保存成功", "Roxy配置已保存到 browser_config.json")

    def _refresh_running_state(self):
        self.running = self._any_task_running()
        self.stop_requested = any(
            state.get("stop_requested") for state in self.task_states.values()
        )

    def _is_wryx_mail_mode(self):
        return self.email_source_var.get() in {"wryx", "outlook"}

    def _refresh_user_mail_status(self):
        available_count = read_user_mail_count()
        used_count = read_mail_used_count()
        self.user_mail_status_var.set(
            f"Outlook邮箱池：可用 {available_count}，已用 {used_count}"
        )
        return available_count

    def import_user_mail_file(self):
        if self._any_task_running():
            messagebox.showwarning("任务运行中", "请等待当前任务结束后再导入邮箱。")
            return

        file_path = filedialog.askopenfilename(
            title="选择邮箱文件",
            filetypes=[
                ("邮箱文件", "*.txt *.csv"),
                ("文本文件", "*.txt"),
                ("CSV 文件", "*.csv"),
                ("所有文件", "*.*"),
            ],
        )
        if not file_path:
            return

        existing_records = set(read_user_mail_records(USER_MAIL_FILE_PATH))
        used_records = set(read_user_mail_records(MAIL_USED_FILE_PATH))
        existing_emails = {record.split("----", 1)[0].lower() for record in existing_records}
        used_emails = {record.split("----", 1)[0].lower() for record in used_records}
        new_records = []
        new_emails = set()
        invalid_count = 0
        duplicate_count = 0

        try:
            for raw_record in iter_import_mail_candidates(file_path):
                record, _reason = normalize_user_mail_record(raw_record)
                if not record:
                    invalid_count += 1
                    continue
                email_key = record.split("----", 1)[0].lower()
                if (
                    record in existing_records
                    or record in used_records
                    or record in new_records
                    or email_key in existing_emails
                    or email_key in used_emails
                    or email_key in new_emails
                ):
                    duplicate_count += 1
                    continue
                new_records.append(record)
                new_emails.add(email_key)
        except Exception as exc:
            messagebox.showerror("导入失败", f"读取邮箱文件失败：{exc}")
            return

        try:
            ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
            if new_records:
                with USER_MAIL_FILE_PATH.open("a", encoding="utf-8", newline="") as f:
                    for record in new_records:
                        f.write(record + "\n")
        except Exception as exc:
            messagebox.showerror("导入失败", f"保存到 user_mail.txt 失败：{exc}")
            return

        available_count = self._refresh_user_mail_status()
        message = (
            f"导入成功 {len(new_records)} 条，"
            f"跳过重复 {duplicate_count} 条，"
            f"格式错误 {invalid_count} 条。\n"
            f"当前可用 Outlook 邮箱：{available_count} 条。"
        )
        self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - {message.replace(chr(10), ' ')}")
        messagebox.showinfo("导入完成", message)

    def _invalidate_wryx_balance(self):
        self.wryx_balance_value = None
        self.wryx_balance_card = ""
        if self._is_wryx_mail_mode():
            self._refresh_user_mail_status()

    def _set_wryx_balance_display(self):
        self._refresh_user_mail_status()

    def _on_email_source_changed(self):
        editable = not self._any_task_running()
        entry_state = "disabled"
        button_state = "normal" if editable else "disabled"
        import_state = "normal" if editable else "disabled"
        if self.wryx_card_entry is not None:
            self.wryx_card_entry.configure(state=entry_state)
        if self.wryx_balance_button is not None:
            self.wryx_balance_button.configure(state=button_state)
        if self.import_mail_button is not None:
            self.import_mail_button.configure(state=import_state)
        self._set_wryx_balance_display()

    def refresh_wryx_balance(self):
        available_count = self._refresh_user_mail_status()
        used_count = read_mail_used_count()
        self._append_log(
            f"{datetime.now():%Y-%m-%d %H:%M:%S} - Outlook邮箱池刷新：可用 {available_count}，已用 {used_count}"
        )

    def _refresh_wryx_balance_for_card(self, card):
        card = str(card or "").strip()
        if not card:
            return
        if self.wryx_balance_refreshing:
            return

        self.wryx_balance_refreshing = True
        if self._is_wryx_mail_mode() and self.wryx_card_var.get().strip() == card:
            self.wryx_balance_var.set("查询中...")
        self._on_email_source_changed()

        def worker():
            try:
                balance = query_wryx_balance(card)
                error = None
            except Exception as exc:
                balance = None
                error = exc
            self.root.after(0, lambda: self._finish_wryx_balance_refresh(card, balance, error))

        threading.Thread(target=worker, daemon=True).start()

    def _finish_wryx_balance_refresh(self, card, balance, error):
        self.wryx_balance_refreshing = False
        is_current_card = self.wryx_card_var.get().strip() == card
        if error is not None:
            if is_current_card:
                self.wryx_balance_value = None
                self.wryx_balance_card = ""
                self.wryx_balance_var.set(f"查询失败：{error}")
            self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - 闪客云余额查询失败：{error}")
        else:
            if is_current_card:
                self.wryx_balance_value = balance
                self.wryx_balance_card = card
                self._set_wryx_balance_display()
            self._append_log(
                f"{datetime.now():%Y-%m-%d %H:%M:%S} - 闪客云余额查询成功：{format_balance_value(balance)}"
            )
        self._on_email_source_changed()

    def _build_child_command(
        self,
        task_kind,
        headless,
        total_count,
        max_workers,
        launch_interval,
        email_source_mode=DEFAULT_REGISTER_EMAIL_SOURCE_MODE,
        wryx_card="",
    ):
        if getattr(sys, "frozen", False):
            command = [sys.executable]
        else:
            command = [sys.executable, str(Path(__file__).resolve())]

        command.extend([
            "--launcher-runner-task",
            task_kind,
            "--count",
            str(total_count),
            "--threads",
            str(max_workers),
            "--launch-interval",
            str(launch_interval),
        ])
        if not headless:
            command.append("--show-browser")
        if task_kind == "register" and email_source_mode in {"wryx", "outlook"}:
            command.extend(["--email-source", "outlook"])
        return command

    def start_task(self, headless, task_kind="register"):
        state = self.task_states[task_kind]
        label = self._task_label(task_kind)
        if state.get("running"):
            messagebox.showinfo("任务运行中", f"当前{label}任务正在执行，请等待本次执行完成。")
            return

        total_count = self._parse_positive_int(
            self.count_var.get().strip(), "执行数量"
        )
        max_workers = self._parse_positive_int(
            self.threads_var.get().strip(), "并发数量", max_value=MAX_PARALLEL_COUNT
        )
        launch_interval = self._next_launch_interval()
        if total_count is None or max_workers is None or launch_interval is None:
            return

        email_source_mode = DEFAULT_REGISTER_EMAIL_SOURCE_MODE
        wryx_card = ""
        if task_kind == "register" and self._is_wryx_mail_mode():
            email_source_mode = "outlook"
            available_mail_count = self._refresh_user_mail_status()
            if available_mail_count <= 0:
                messagebox.showerror("输入错误", "请先导入 Outlook 邮箱。")
                return
            if available_mail_count < total_count:
                messagebox.showerror(
                    "输入错误",
                    f"Outlook 可用邮箱只有 {available_mail_count} 条，少于本次执行数量 {total_count}。",
                )
                return

        self.last_action_name = label
        self.has_result = False
        self.last_run_stopped = False
        self.last_mode_name = "隐藏窗口" if headless else "显示窗口"

        state.update({
            "running": True,
            "process": None,
            "thread": None,
            "stop_requested": False,
            "has_result": False,
            "stats": None,
            "thread_results": {},
            "headless": headless,
            "email_source_mode": email_source_mode,
            "wryx_card": wryx_card,
        })
        self._refresh_running_state()
        self._refresh_status_summary()
        self._set_buttons_enabled(True)

        self._append_log("=" * 78)
        self._append_log(
            f"{datetime.now():%Y-%m-%d %H:%M:%S} - 启动{label}任务：{self.last_mode_name}，"
            f"执行数量={total_count}，并发数量={max_workers}，并发间隔={launch_interval}秒"
        )

        worker_thread = threading.Thread(
            target=self._run_child_task,
            args=(task_kind, headless, total_count, max_workers, launch_interval, email_source_mode, wryx_card),
            daemon=True,
        )
        state["thread"] = worker_thread
        self.runner_thread = worker_thread
        worker_thread.start()

    def _run_child_task(
        self,
        task_kind,
        headless,
        total_count,
        max_workers,
        launch_interval,
        email_source_mode=DEFAULT_REGISTER_EMAIL_SOURCE_MODE,
        wryx_card="",
    ):
        label = self._task_label(task_kind)
        state = self.task_states[task_kind]
        command = self._build_child_command(
            task_kind=task_kind,
            headless=headless,
            total_count=total_count,
            max_workers=max_workers,
            launch_interval=launch_interval,
            email_source_mode=email_source_mode,
            wryx_card=wryx_card,
        )
        stats_received = False
        process = None

        try:
            env = os.environ.copy()
            env["PYTHONUTF8"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            process = subprocess.Popen(
                command,
                cwd=str(APP_BASE_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                env=env,
                creationflags=creationflags,
            )
            state["process"] = process
            self.output_queue.put(("log", f"[{label}] 子进程已启动，PID={process.pid}"))

            if process.stdout is not None:
                for raw_line in process.stdout:
                    line = decode_child_output_line(raw_line)
                    if not line:
                        continue
                    if line.startswith(CHILD_STATS_PREFIX):
                        try:
                            stats = json.loads(line[len(CHILD_STATS_PREFIX):])
                        except Exception as exc:
                            self.output_queue.put(("log", f"[{label}] 解析统计结果失败: {exc}"))
                            continue
                        stats["_task_kind"] = task_kind
                        stats_received = True
                        self.output_queue.put(("result", stats))
                    else:
                        self.output_queue.put(("log", f"[{label}] {line}"))

            return_code = process.wait()
            if return_code != 0 and not state.get("stop_requested"):
                self.output_queue.put(("log", f"[{label}] 子进程异常退出，退出码={return_code}"))

            if not stats_received:
                self.output_queue.put((
                    "result",
                    {
                        "_task_kind": task_kind,
                        "success_count": 0,
                        "fail_count": 0 if state.get("stop_requested") else total_count,
                        "total_count": 0 if state.get("stop_requested") else total_count,
                        "stopped": bool(state.get("stop_requested")),
                    },
                ))
        except Exception as exc:
            self.output_queue.put(("log", f"[{label}] 启动子进程失败: {exc}"))
            for line in traceback.format_exc().rstrip().splitlines():
                self.output_queue.put(("log", f"[{label}] {line}"))
            self.output_queue.put((
                "result",
                {
                    "_task_kind": task_kind,
                    "success_count": 0,
                    "fail_count": total_count,
                    "total_count": total_count,
                    "stopped": False,
                },
            ))
        finally:
            state["process"] = None
            self.output_queue.put(("done", task_kind))

    def _terminate_process_tree(self, process):
        if process is None or process.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            else:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
        except Exception:
            try:
                process.kill()
            except Exception:
                pass

    def stop_task(self, task_kind=None):
        running_items = [
            (kind, state)
            for kind, state in self.task_states.items()
            if state.get("running") and (task_kind is None or kind == task_kind)
        ]
        if not running_items:
            return

        for kind, state in running_items:
            label = self._task_label(kind)
            state["stop_requested"] = True
            self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - 收到停止{label}任务请求")
            self._terminate_process_tree(state.get("process"))

        self._refresh_running_state()
        self._refresh_status_summary()
        self._set_buttons_enabled(True)

    def _drain_output_queue(self):
        while True:
            try:
                item_type, payload = self.output_queue.get_nowait()
            except queue.Empty:
                break

            if item_type == "log":
                self._append_log(payload)
                self._update_live_counts(payload)
            elif item_type == "result":
                self.has_result = True
                task_kind = payload.pop("_task_kind", None)
                self._apply_result(payload, task_kind=task_kind)
            elif item_type == "done":
                task_kind = payload
                if task_kind in self.task_states:
                    state = self.task_states[task_kind]
                    state["running"] = False
                    state["process"] = None
                    state["stop_requested"] = False
                    if not state.get("has_result"):
                        state["stats"] = {
                            "success_count": 0,
                            "fail_count": 0,
                            "total_count": 0,
                            "stopped": False,
                        }
                        if task_kind == "register" and state.get("email_source_mode") in {"wryx", "outlook"}:
                            wryx_card = state.get("wryx_card") or ""
                            if wryx_card:
                                self._append_log(
                                    f"{datetime.now():%Y-%m-%d %H:%M:%S} - 注册任务结束，自动刷新闪客云余额"
                                )
                                self._refresh_wryx_balance_for_card(wryx_card)
                self._refresh_running_state()
                self._refresh_counts_from_states()
                self._refresh_status_summary()
                self._set_buttons_enabled(True)

        self.root.after(120, self._drain_output_queue)

    def _update_live_counts(self, line):
        task_kind = None
        text = str(line)
        if text.startswith("[注册]"):
            task_kind = "register"
        elif text.startswith("[登录]"):
            task_kind = "login"

        success_match = re.search(r"\[线程(\d+)\].*(注册成功|登录成功)", text)
        fail_match = re.search(r"\[线程(\d+)\].*(注册失败|登录失败)", text)

        if success_match:
            key = int(success_match.group(1))
            self.task_states.get(task_kind or "register", self.task_states["register"])["thread_results"][key] = True
        elif fail_match:
            key = int(fail_match.group(1))
            self.task_states.get(task_kind or "register", self.task_states["register"])["thread_results"][key] = False
        else:
            return

        self._refresh_counts_from_states()

    def _apply_result(self, stats, task_kind=None):
        auto_refresh_wryx_card = ""
        if task_kind in self.task_states:
            state = self.task_states[task_kind]
            state["has_result"] = True
            state["stats"] = dict(stats)
            state["running"] = False
            state["process"] = None
            state["stop_requested"] = False
            if task_kind == "register" and state.get("email_source_mode") in {"wryx", "outlook"}:
                auto_refresh_wryx_card = state.get("wryx_card") or ""

        self.last_run_stopped = bool(stats.get("stopped"))
        self._refresh_running_state()
        self._refresh_counts_from_states()

        label = self._task_label(task_kind) if task_kind else self.last_action_name
        success_count = int(stats.get("success_count", 0) or 0)
        fail_count = int(stats.get("fail_count", 0) or 0)
        self._append_log(
            f"{datetime.now():%Y-%m-%d %H:%M:%S} - 本次{label}统计：成功 {success_count} 个，失败 {fail_count} 个"
        )
        if self.last_run_stopped:
            self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - 已停止{label}任务")

        self._refresh_status_summary()
        if auto_refresh_wryx_card:
            self._append_log(f"{datetime.now():%Y-%m-%d %H:%M:%S} - 注册任务结束，自动刷新闪客云余额")
            self._refresh_wryx_balance_for_card(auto_refresh_wryx_card)

    def _refresh_counts_from_states(self):
        success_count = 0
        fail_count = 0
        for state in self.task_states.values():
            stats = state.get("stats")
            if stats:
                success_count += int(stats.get("success_count", 0) or 0)
                fail_count += int(stats.get("fail_count", 0) or 0)
                continue
            for value in state.get("thread_results", {}).values():
                if value is True:
                    success_count += 1
                elif value is False:
                    fail_count += 1
        self.success_var.set(str(success_count))
        self.fail_var.set(str(fail_count))

    def _refresh_status_summary(self):
        running_labels = [
            self._task_label(kind)
            for kind, state in self.task_states.items()
            if state.get("running")
        ]
        if running_labels:
            self.status_var.set(" / ".join(running_labels) + "运行中")
            return

        latest = []
        for kind, state in self.task_states.items():
            stats = state.get("stats")
            if stats:
                latest.append(
                    f"{self._task_label(kind)} 成功{int(stats.get('success_count', 0) or 0)} / "
                    f"失败{int(stats.get('fail_count', 0) or 0)}"
                )
        if latest:
            self.status_var.set("；".join(latest))
        else:
            self.status_var.set("就绪")

    def _set_buttons_enabled(self, enabled):
        register_running = self.task_states.get("register", {}).get("running", False)
        login_running = self.task_states.get("login", {}).get("running", False)

        register_state = "normal" if enabled and not register_running else "disabled"
        login_state = "normal" if enabled and not login_running else "disabled"
        common_state = "normal" if enabled else "disabled"

        for button in (self.show_button, self.hide_button):
            if button is not None:
                button.configure(state=register_state)
        for button in (self.login_show_button, self.login_hide_button):
            if button is not None:
                button.configure(state=login_state)
        if self.open_accounts_button is not None:
            self.open_accounts_button.configure(state=common_state)
        if self.import_mail_button is not None:
            self.import_mail_button.configure(state=common_state)
        if self.roxy_save_button is not None:
            self.roxy_save_button.configure(state=common_state)
        if self.clear_log_button is not None:
            self.clear_log_button.configure(state=common_state)
        if self.stop_button is not None:
            any_running = register_running or login_running
            self.stop_button.configure(
                state="normal" if any_running else "disabled",
                text="停止执行",
            )
        self._on_email_source_changed()

    def _parse_positive_int(self, raw_value, field_name, max_value=None):
        try:
            value = int(raw_value)
        except ValueError:
            messagebox.showerror("输入错误", f"{field_name}必须是正整数。")
            return None

        if value <= 0:
            messagebox.showerror("输入错误", f"{field_name}必须大于 0。")
            return None

        if max_value is not None and value > max_value:
            messagebox.showerror("输入错误", f"{field_name}最大只能输入 {max_value}。")
            return None

        return value

    def on_close(self):
        if self._any_task_running():
            messagebox.showwarning("任务运行中", "当前仍有任务在执行，请先停止或等待执行完成后再关闭窗口。")
            return
        if self.license_heartbeat_after_id:
            try:
                self.root.after_cancel(self.license_heartbeat_after_id)
            except Exception:
                pass
        self.root.destroy()

def _ensure_child_runner_license():
    if is_nolicense_mode():
        return

    config = load_config()
    license_key = normalize_license_display(config.get("license_key") or "")
    machine_record = get_primary_mac_record()
    machine_code = machine_record["formatted_mac"] if machine_record else ""
    if license_key and not is_v5_license_key(license_key):
        raise RuntimeError("当前 V5 客户端只支持 SD5 新卡密，请重新激活")
    if not license_key or not machine_code:
        raise RuntimeError("缺少有效授权信息，无法启动任务子进程")

    cached_machine = normalize_license_display(
        config.get("license_machine_code") or config.get("license_mac") or ""
    )
    try:
        session_expires_ts = int(config.get("license_session_expires_ts") or 0)
    except Exception:
        session_expires_ts = 0
    if cached_machine == normalize_license_display(machine_code) and session_expires_ts > int(time.time()):
        return

    client = OnlineLicenseClient(config.get("license_server_url") or DEFAULT_LICENSE_SERVER_URL)
    client.validate(license_key, machine_code, machine_code=machine_code)


def _positive_int_arg(value):
    import argparse

    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("必须是正整数")
    if parsed <= 0:
        raise argparse.ArgumentTypeError("必须大于 0")
    return parsed


def _parse_launch_interval_arg(value):
    raw_value = str(value or "").strip()
    if not raw_value:
        raw_value = DEFAULT_LAUNCH_INTERVAL_SPEC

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
        raise ValueError("Use 0, fixed seconds, or seconds-seconds, e.g. 0 / 3 / 2-4.") from exc


def _run_launcher_child_from_cli(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="video auto launcher child runner")
    parser.add_argument("--launcher-runner-task", choices=("register", "login"), required=True)
    parser.add_argument("--count", type=_positive_int_arg, default=1)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--launch-interval", type=str, default=DEFAULT_LAUNCH_INTERVAL_SPEC)
    parser.add_argument("--show-browser", action="store_true")
    parser.add_argument("--email-source", choices=("wryx", "outlook"), default=DEFAULT_REGISTER_EMAIL_SOURCE_MODE)
    parser.add_argument("--wryx-card", type=str, default="")
    args = parser.parse_args(argv)

    total_count = args.count
    max_workers = max(args.threads, 1)
    try:
        launch_interval = _parse_launch_interval_arg(args.launch_interval)
    except ValueError as exc:
        parser.error(str(exc))
    headless = not args.show_browser

    _ensure_child_runner_license()

    import dreamina_register_playwright_usa as runner

    forced_email_provider = None
    if args.launcher_runner_task == "register" and args.email_source in {"wryx", "outlook"}:
        forced_email_provider = "outlook"

    if args.launcher_runner_task == "login":
        stats = runner.main_login(
            headless=headless,
            debug_mode=False,
            total_count=total_count,
            max_workers=max_workers,
            account_file=None,
            launch_interval=launch_interval,
        ) or {}
    else:
        stats = runner.main(
            headless=headless,
            debug_mode=False,
            total_count=total_count,
            max_workers=max_workers,
            specified_email=None,
            forced_email_provider=forced_email_provider,
            launch_interval=launch_interval,
        ) or {}

    print(CHILD_STATS_PREFIX + json.dumps(stats, ensure_ascii=False), flush=True)
    return 0


def main():
    if "--launcher-runner-task" in sys.argv:
        return _run_launcher_child_from_cli(sys.argv[1:])

    root = tk.Tk()
    root.withdraw()
    app = SeedanceLauncherApp(root)
    if root.winfo_exists():
        root.mainloop()
        return 0 if app else 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
