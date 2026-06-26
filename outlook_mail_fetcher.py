# -*- coding: utf-8 -*-
"""
Small Outlook mail fetcher for imported WRYX/Microsoft OAuth accounts.

Default input record format:
    email----password----client_id----refresh_token

It also accepts the older order:
    email----password----refresh_token----client_id

Examples:
    python outlook_mail_fetcher.py --account-file registered_accounts_usa/user_mail.txt
    python outlook_mail_fetcher.py --mode list --account-line "a@outlook.com----pass----client_id----refresh_token"
    python outlook_mail_fetcher.py --email a@outlook.com --client-id xxx --refresh-token yyy --mode code
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


APP_BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG_FILE = APP_BASE_DIR / "browser_config.json"
DEFAULT_ACCOUNT_FILE = APP_BASE_DIR / "registered_accounts_usa" / "user_mail.txt"
DEFAULT_USED_FILE = APP_BASE_DIR / "registered_accounts_usa" / "mail_used.txt"

DEFAULT_TOKEN_URL = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
DEFAULT_GRAPH_BASE_URL = "https://graph.microsoft.com/v1.0"
DEFAULT_SCOPE = "https://graph.microsoft.com/Mail.Read offline_access"
DEFAULT_MAILBOXES = "INBOX,Junk"
DEFAULT_KEYWORDS = "dreamina,seedance,capcut,bytedance,byteoversea"
DEFAULT_TLS_IMPERSONATE = "chrome120"


@dataclass
class OutlookAccount:
    email: str
    password: str
    client_id: str
    refresh_token: str
    raw_line: str = ""


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
    except Exception as exc:
        print(f"[WARN] Could not load config {path}: {exc}", file=sys.stderr)
        return {}


def config_value(config: dict[str, Any], key: str, default: str = "") -> str:
    value = config.get(key)
    if value is None:
        return default
    return str(value).strip() or default


def split_csv(value: str | list[str] | tuple[str, ...] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    return [item.strip() for item in str(value).split(",") if item.strip()]


def normalize_text_response(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    return text.strip()


def looks_like_client_id(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    guid_pattern = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    if re.fullmatch(guid_pattern, text):
        return True
    return bool("-" in text and re.fullmatch(r"[0-9a-fA-F-]{20,80}", text))


def parse_account_line(line: str) -> OutlookAccount | None:
    text = normalize_text_response(line)
    if not text:
        return None

    parts = [part.strip() for part in re.split(r"-{4,}", text) if part.strip()]
    if len(parts) < 4:
        return None

    email_index = None
    email_pattern = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    for index, part in enumerate(parts):
        if re.fullmatch(email_pattern, part):
            email_index = index
            break

    if email_index is None or len(parts) - email_index < 4:
        return None

    email_value = parts[email_index]
    password = parts[email_index + 1]
    third_value = parts[email_index + 2]
    fourth_value = parts[email_index + 3]

    if looks_like_client_id(third_value) and not looks_like_client_id(fourth_value):
        client_id = third_value
        refresh_token = fourth_value
    else:
        refresh_token = third_value
        client_id = fourth_value

    if not client_id or not refresh_token:
        return None

    return OutlookAccount(
        email=email_value,
        password=password,
        client_id=client_id,
        refresh_token=refresh_token,
        raw_line=format_account_record(email_value, password, client_id, refresh_token),
    )


def format_account_record(email_value: str, password: str, client_id: str, refresh_token: str) -> str:
    return "----".join([
        str(email_value or "").strip(),
        str(password or "").strip(),
        str(client_id or "").strip(),
        str(refresh_token or "").strip(),
    ])


def read_account_records(path: Path) -> list[tuple[int, str, OutlookAccount]]:
    if not path.exists():
        raise RuntimeError(f"Account file not found: {path}")

    raw_lines = path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    records: list[tuple[int, str, OutlookAccount]] = []
    for index, raw_line in enumerate(raw_lines):
        record = parse_account_line(raw_line)
        if record:
            records.append((index, raw_line, record))
    return records


def select_account_from_file(path: Path, email_filter: str = "") -> tuple[int, str, OutlookAccount]:
    records = read_account_records(path)
    if not records:
        raise RuntimeError(f"No usable Outlook account records in: {path}")

    wanted = email_filter.strip().lower()
    if wanted:
        for item in records:
            if item[2].email.lower() == wanted:
                return item
        raise RuntimeError(f"Email not found in account file: {email_filter}")

    return records[0]


def reserve_account(path: Path, used_path: Path, selected_index: int, selected: OutlookAccount) -> None:
    raw_lines = path.read_text(encoding="utf-8-sig", errors="ignore").splitlines()
    remaining_lines = [line for index, line in enumerate(raw_lines) if index != selected_index]
    path.write_text("".join(line + "\n" for line in remaining_lines), encoding="utf-8")

    used_path.parent.mkdir(parents=True, exist_ok=True)
    with used_path.open("a", encoding="utf-8", newline="") as handle:
        handle.write(selected.raw_line + "\n")


def build_opener(http_proxy: str = ""):
    proxy = str(http_proxy or "").strip()
    if not proxy:
        return urllib.request.urlopen

    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({
            "http": proxy,
            "https": proxy,
        })
    )
    return opener.open


def normalize_tls_impersonate(value: str | None) -> str:
    text = str(value or "").strip()
    if text.lower() in {"", "none", "false", "off", "0", "urllib", "stdlib"}:
        return ""
    return text


def read_url_with_curl_cffi(
    request: urllib.request.Request,
    timeout: int = 45,
    http_proxy: str = "",
    tls_impersonate: str = DEFAULT_TLS_IMPERSONATE,
) -> str:
    try:
        from curl_cffi import requests as curl_requests
    except Exception as exc:
        raise RuntimeError(
            "TLS ClientHello fingerprint requires curl_cffi. "
            "Install it with: pip install curl_cffi; or pass --tls-impersonate none."
        ) from exc

    proxies = None
    proxy = str(http_proxy or "").strip()
    if proxy:
        proxies = {
            "http": proxy,
            "https": proxy,
        }

    try:
        response = curl_requests.request(
            request.get_method(),
            request.full_url,
            data=request.data,
            headers=dict(request.header_items()),
            timeout=timeout,
            proxies=proxies,
            impersonate=tls_impersonate,
        )
    except Exception as exc:
        raise RuntimeError(f"curl_cffi request failed: {exc}") from exc

    if response.status_code >= 400:
        raise RuntimeError(f"HTTP {response.status_code}: {response.text[:500]}")
    return response.text


def read_url(
    request: urllib.request.Request,
    timeout: int = 45,
    http_proxy: str = "",
    tls_impersonate: str = "",
) -> str:
    tls_impersonate = normalize_tls_impersonate(tls_impersonate)
    if tls_impersonate:
        return read_url_with_curl_cffi(
            request,
            timeout=timeout,
            http_proxy=http_proxy,
            tls_impersonate=tls_impersonate,
        )

    opener = build_opener(http_proxy)
    try:
        with opener(request, timeout=timeout) as response:
            return response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8", errors="replace")
        except Exception:
            detail = str(exc)
        raise RuntimeError(f"HTTP {exc.code}: {detail[:500]}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error: {exc}") from exc


def request_access_token(
    token_url: str,
    client_id: str,
    refresh_token: str,
    scope: str = DEFAULT_SCOPE,
    http_proxy: str = "",
    tls_impersonate: str = "",
) -> str:
    payload = {
        "client_id": client_id,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    if scope and scope.lower() not in {"none", "null", "false"}:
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

    response_text = read_url(
        request,
        timeout=45,
        http_proxy=http_proxy,
        tls_impersonate=tls_impersonate,
    )
    try:
        data = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Token endpoint returned non-JSON: {response_text[:500]}") from exc

    access_token = str(data.get("access_token") or "").strip()
    if not access_token:
        detail = data.get("error_description") or data.get("error") or data
        raise RuntimeError(f"Token endpoint did not return access_token: {str(detail)[:500]}")
    return access_token


def graph_api_request(
    graph_base_url: str,
    access_token: str,
    path: str,
    query: dict[str, Any] | None = None,
    http_proxy: str = "",
    tls_impersonate: str = "",
) -> dict[str, Any]:
    base_url = graph_base_url.rstrip("/")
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

    response_text = read_url(
        request,
        timeout=45,
        http_proxy=http_proxy,
        tls_impersonate=tls_impersonate,
    )
    if not response_text.strip():
        return {}

    try:
        return json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Graph returned non-JSON: {response_text[:500]}") from exc


def normalize_folder_id(mailbox: str) -> str:
    text = str(mailbox or "").strip()
    if not text:
        return "inbox"

    normalized = re.sub(r"[\s_-]+", "", text).lower()
    aliases = {
        "in": "inbox",
        "inbox": "inbox",
        "junk": "junkemail",
        "junkmail": "junkemail",
        "junkemail": "junkemail",
        "junkemailfolder": "junkemail",
        "spam": "junkemail",
    }
    return aliases.get(normalized, text)


def normalize_messages_payload(payload: Any) -> list[Any]:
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


def fetch_graph_messages(
    graph_base_url: str,
    access_token: str,
    mailbox: str,
    top: int = 20,
    http_proxy: str = "",
    tls_impersonate: str = "",
) -> list[Any]:
    folder_id = normalize_folder_id(mailbox)
    top = min(max(int(top or 20), 1), 50)

    payload = graph_api_request(
        graph_base_url,
        access_token,
        f"/me/mailFolders/{urllib.parse.quote(folder_id, safe='')}/messages",
        {
            "$top": top,
            "$orderby": "receivedDateTime desc",
            "$select": "subject,from,sender,bodyPreview,body,receivedDateTime",
        },
        http_proxy=http_proxy,
        tls_impersonate=tls_impersonate,
    )
    return normalize_messages_payload(payload)


def stringify_message_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        if isinstance(value.get("emailAddress"), dict):
            return stringify_message_value(value.get("emailAddress"))
        for key in ("address", "name", "content"):
            if value.get(key):
                return str(value.get(key))
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return ", ".join(stringify_message_value(item) for item in value)
    return str(value)


def message_to_email_item(message: Any) -> dict[str, str]:
    if not isinstance(message, dict):
        return {
            "subject": "",
            "from_address": "",
            "content": str(message),
            "html_content": "",
            "received": "",
        }

    subject = message.get("subject") or message.get("title") or ""
    from_address = (
        message.get("send")
        or message.get("from_address")
        or message.get("fromEmail")
        or message.get("from_email")
        or message.get("sender")
        or message.get("from")
        or ""
    )
    graph_body = message.get("body") or ""
    graph_body_content = graph_body.get("content") if isinstance(graph_body, dict) else graph_body
    content = (
        message.get("text")
        or message.get("content")
        or message.get("bodyPreview")
        or message.get("body_preview")
        or graph_body_content
        or message.get("bodyText")
        or message.get("body_text")
        or message.get("plain")
        or message.get("snippet")
        or message.get("preview")
        or ""
    )
    html_content = (
        message.get("html")
        or message.get("htmlContent")
        or message.get("html_content")
        or message.get("bodyHtml")
        or message.get("body_html")
        or graph_body_content
        or ""
    )

    return {
        "subject": stringify_message_value(subject),
        "from_address": stringify_message_value(from_address),
        "content": stringify_message_value(content),
        "html_content": stringify_message_value(html_content),
        "received": stringify_message_value(message.get("receivedDateTime") or ""),
    }


def normalize_email_text(value: Any) -> str:
    if value is None:
        return ""
    text = html.unescape(str(value))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def is_plausible_verification_code(code: str) -> bool:
    normalized = str(code or "").strip().upper()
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
        "BOOMLIFY",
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
        "ACCESS",
        "MICROSOFT",
        "SECURITY",
        "WARNING",
        "NOTICE",
    }
    return normalized not in blocked_words


def extract_verification_code_from_text(*values: Any, allow_loose: bool = True) -> str | None:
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
    loose_patterns = [r"\b([A-Z0-9]{6})\b"]
    patterns = context_patterns + (loose_patterns if allow_loose else [])

    for value in values:
        text = normalize_email_text(value)
        if not text:
            continue
        upper_text = text.upper()
        for pattern in patterns:
            match = re.search(pattern, upper_text, re.IGNORECASE)
            if match:
                code = match.group(1).upper()
                if is_plausible_verification_code(code):
                    return code
    return None


def is_target_email(email_item: dict[str, str], keywords: list[str]) -> bool:
    if not keywords:
        return True
    combined_text = " ".join(
        normalize_email_text(email_item.get(key))
        for key in ("subject", "from_address", "content", "html_content")
    ).lower()
    return any(keyword.lower() in combined_text for keyword in keywords)


def parse_message_timestamp(message: Any) -> float | None:
    if not isinstance(message, dict):
        return None

    for key in ("receivedDateTime", "createdDateTime", "sentDateTime", "date", "time"):
        value = message.get(key)
        if not value:
            continue
        text = str(value).strip()
        if not text:
            continue
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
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


def message_is_after(message: Any, after_ts: float | None, grace_seconds: int) -> bool:
    if not after_ts:
        return True
    received_ts = parse_message_timestamp(message)
    if received_ts is None:
        return True
    return received_ts >= (after_ts - grace_seconds)


def extract_code_from_messages(
    messages: list[Any],
    keywords: list[str],
    any_code: bool = False,
    after_ts: float | None = None,
    grace_seconds: int = 120,
) -> str | None:
    for message in messages[:30]:
        email_item = message_to_email_item(message)
        if not any_code and not is_target_email(email_item, keywords):
            continue
        if not message_is_after(message, after_ts, grace_seconds):
            continue

        code = extract_verification_code_from_text(
            email_item.get("subject"),
            email_item.get("content"),
            email_item.get("html_content"),
            email_item.get("from_address"),
            allow_loose=any_code,
        )
        if code:
            return code
    return None


def print_messages(mailbox: str, messages: list[Any]) -> None:
    print(f"\n[{mailbox}] {len(messages)} message(s)")
    for index, message in enumerate(messages, start=1):
        item = message_to_email_item(message)
        preview = normalize_email_text(item.get("content"))[:220]
        print(f"{index}. received={item.get('received')}")
        print(f"   from={item.get('from_address')}")
        print(f"   subject={item.get('subject')}")
        if preview:
            print(f"   preview={preview}")


def resolve_account(args: argparse.Namespace) -> OutlookAccount:
    if args.account_line:
        record = parse_account_line(args.account_line)
        if not record:
            raise RuntimeError("--account-line is not a usable account record")
        return record

    if args.client_id and args.refresh_token:
        return OutlookAccount(
            email=args.email or "(direct)",
            password=args.password or "",
            client_id=args.client_id.strip(),
            refresh_token=args.refresh_token.strip(),
            raw_line=format_account_record(args.email or "", args.password or "", args.client_id, args.refresh_token),
        )

    account_file = Path(args.account_file)
    selected_index, _raw_line, record = select_account_from_file(account_file, args.email or "")
    if args.reserve:
        reserve_account(account_file, Path(args.used_file), selected_index, record)
        print(f"[INFO] Reserved account and moved it to: {args.used_file}")
    return record


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Fetch Outlook mail through Microsoft Graph with client_id + refresh_token.",
    )
    parser.add_argument("--mode", choices=["code", "list"], default="code", help="code: poll and extract code; list: print recent messages")
    parser.add_argument("--account-file", default=str(DEFAULT_ACCOUNT_FILE), help="Account pool file")
    parser.add_argument("--used-file", default=str(DEFAULT_USED_FILE), help="Where --reserve appends the selected account")
    parser.add_argument("--account-line", default="", help="One account record: email----password----client_id----refresh_token")
    parser.add_argument("--email", default="", help="Select this email from --account-file, or label direct credentials")
    parser.add_argument("--password", default="", help="Optional mailbox password label for direct credentials")
    parser.add_argument("--client-id", default=os.environ.get("OUTLOOK_CLIENT_ID", ""), help="Microsoft OAuth client_id")
    parser.add_argument("--refresh-token", default=os.environ.get("OUTLOOK_REFRESH_TOKEN", ""), help="Microsoft OAuth refresh_token")
    parser.add_argument("--reserve", action="store_true", help="Remove selected account from account file and append to used file")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_FILE), help="Optional browser_config.json path")
    parser.add_argument("--token-url", default=os.environ.get("WRYX_MS_TOKEN_URL", ""), help="Override Microsoft token endpoint")
    parser.add_argument("--graph-url", default=os.environ.get("WRYX_GRAPH_API_BASE_URL", ""), help="Override Graph API base URL")
    parser.add_argument("--scope", default=os.environ.get("WRYX_GRAPH_TOKEN_SCOPE", ""), help="Override token scope")
    parser.add_argument("--http-proxy", default=os.environ.get("WRYX_MAIL_HTTP_PROXY", ""), help="HTTP/HTTPS proxy, e.g. http://127.0.0.1:7890")
    parser.add_argument(
        "--tls-impersonate",
        default=os.environ.get("OUTLOOK_TLS_IMPERSONATE") or os.environ.get("WRYX_TLS_IMPERSONATE") or "",
        help=(
            "curl_cffi TLS ClientHello/browser fingerprint. Default: chrome120. "
            "Examples: chrome120, chrome124, edge101, safari184, firefox135. "
            "Use none to disable and fall back to urllib."
        ),
    )
    parser.add_argument("--mailboxes", default=DEFAULT_MAILBOXES, help="Comma-separated folders, e.g. INBOX,Junk")
    parser.add_argument("--top", type=int, default=20, help="Messages to fetch per mailbox, 1-50")
    parser.add_argument("--attempts", type=int, default=20, help="Polling attempts in code mode")
    parser.add_argument("--interval", type=float, default=3.0, help="Polling interval seconds in code mode")
    parser.add_argument("--keywords", default=DEFAULT_KEYWORDS, help="Target mail keywords for code mode; empty means all mail")
    parser.add_argument("--any-code", action="store_true", help="Extract code from any mail and enable loose 6-char matching")
    parser.add_argument("--since-start", action="store_true", help="Ignore messages older than this script start time")
    parser.add_argument("--grace-seconds", type=int, default=120, help="Time grace when --since-start is used")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    config = load_config(Path(args.config))
    token_url = args.token_url or config_value(config, "wryx_ms_token_url", DEFAULT_TOKEN_URL)
    graph_url = args.graph_url or config_value(config, "wryx_graph_api_base_url", DEFAULT_GRAPH_BASE_URL)
    scope = args.scope or config_value(config, "wryx_graph_token_scope", DEFAULT_SCOPE)
    http_proxy = args.http_proxy or config_value(config, "wryx_mail_http_proxy", "")
    tls_impersonate = (
        args.tls_impersonate
        or config_value(
            config,
            "outlook_tls_impersonate",
            config_value(config, "wryx_tls_impersonate", DEFAULT_TLS_IMPERSONATE),
        )
    )
    tls_impersonate = normalize_tls_impersonate(tls_impersonate)
    mailboxes = split_csv(args.mailboxes) or split_csv(DEFAULT_MAILBOXES)
    keywords = split_csv(args.keywords)
    after_ts = time.time() if args.since_start else None

    socks_proxy = os.environ.get("WRYX_MAIL_SOCKS5_PROXY") or config_value(config, "wryx_mail_socks5_proxy", "")
    if socks_proxy and not http_proxy:
        print("[WARN] SOCKS5 proxy is not supported by this stdlib script; use --http-proxy instead.", file=sys.stderr)

    try:
        account = resolve_account(args)
        print(f"[INFO] Outlook account: {account.email}")
        if tls_impersonate:
            print(f"[INFO] TLS ClientHello impersonate: {tls_impersonate}")
        else:
            print("[INFO] TLS ClientHello impersonate: disabled")
        print("[INFO] Requesting Microsoft Graph access token...")
        access_token = request_access_token(
            token_url=token_url,
            client_id=account.client_id,
            refresh_token=account.refresh_token,
            scope=scope,
            http_proxy=http_proxy,
            tls_impersonate=tls_impersonate,
        )

        if args.mode == "list":
            for mailbox in mailboxes:
                messages = fetch_graph_messages(
                    graph_url,
                    access_token,
                    mailbox,
                    args.top,
                    http_proxy,
                    tls_impersonate=tls_impersonate,
                )
                print_messages(mailbox, messages)
            return 0

        for attempt in range(1, max(args.attempts, 1) + 1):
            print(f"[INFO] Poll attempt {attempt}/{args.attempts}")
            for mailbox in mailboxes:
                messages = fetch_graph_messages(
                    graph_url,
                    access_token,
                    mailbox,
                    args.top,
                    http_proxy,
                    tls_impersonate=tls_impersonate,
                )
                print(f"[INFO] {mailbox}: {len(messages)} message(s)")
                code = extract_code_from_messages(
                    messages,
                    keywords=keywords,
                    any_code=args.any_code,
                    after_ts=after_ts,
                    grace_seconds=args.grace_seconds,
                )
                if code:
                    print(f"CODE={code}")
                    return 0

            if attempt < args.attempts:
                time.sleep(max(args.interval, 0))

        print("[ERROR] No verification code found.")
        return 2
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
