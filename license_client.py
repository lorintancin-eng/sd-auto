# -*- coding: utf-8 -*-
"""Client-side helpers for the online license service."""

import json
import os
import base64
import hashlib
import hmac
import urllib.error
import urllib.request


DEFAULT_LICENSE_SERVER_URL = "http://13.220.184.136:8788"
DEFAULT_PRODUCT_CODE = "video-auto-v5"
CLIENT_VERSION = "5.0-online-license"
REQUEST_TIMEOUT_SECONDS = 10
LICENSE_PREFIX = "SD5"
LICENSE_TYPE_CODES = {"M", "P", "T"}
LICENSE_GROUP_LENGTH = 5
LICENSE_RANDOM_LENGTH = 20
LICENSE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
SIGNATURE_ALG = "RS256"
SIGNATURE_PUBLIC_KEY = {
    "key_id": "88851912485DFBDF",
    "n": int("27193266410888439034971689448852090417673106424268171254288252525034877519809580506985674061498675554741263327926362504420732298504337880638543227080887826604121262465041304495775581186061537467836176752485721633669957703984933281754214331816026722972248938888040866055003312606761660055445956646398748507076191470656863153473386859586221588987736125720987461610894385324543565079494472984612166673975301526807321993234564667072593080582234191000361991271734963187128959892004279280346827601063396495891582694530058250730668467853072949478134720971124986363829323238852727424274513108797965213315927090059596536681643"),
    "e": 65537,
}
RSA_SHA256_DIGESTINFO_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


class OnlineLicenseError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def normalize_server_url(value):
    # Production clients only trust the embedded license server.
    return DEFAULT_LICENSE_SERVER_URL.rstrip("/")


def normalize_license_key(value):
    return "".join(ch for ch in str(value or "").upper() if ch.isalnum())


def _license_checksum_char(value):
    digest = hashlib.sha256(str(value or "").encode("utf-8")).digest()
    return LICENSE_ALPHABET[int.from_bytes(digest[:2], "big") % len(LICENSE_ALPHABET)]


def validate_v5_license_key(value):
    text = normalize_license_key(value)
    expected_length = len(LICENSE_PREFIX) + 1 + LICENSE_RANDOM_LENGTH + 1
    if not text:
        return False, "请输入卡密。"
    if not text.startswith(LICENSE_PREFIX):
        return False, "V5 客户端只支持 SD5 新卡密，请使用 V5 后台生成的新卡密。"
    if len(text) != expected_length:
        return False, "SD5 新卡密长度不正确。"
    if text[len(LICENSE_PREFIX)] not in LICENSE_TYPE_CODES:
        return False, "SD5 新卡密类型不正确。"
    body_start = len(LICENSE_PREFIX) + 1
    body = text[body_start:body_start + LICENSE_RANDOM_LENGTH]
    if any(ch not in LICENSE_ALPHABET for ch in body):
        return False, "SD5 新卡密包含无效字符。"
    if text[-1] != _license_checksum_char(text[:-1]):
        return False, "SD5 新卡密校验位不正确。"
    return True, ""


def is_v5_license_key(value):
    return validate_v5_license_key(value)[0]


def require_v5_license_key(value):
    is_valid, message = validate_v5_license_key(value)
    if not is_valid:
        raise OnlineLicenseError("BAD_LICENSE_FORMAT", message)
    return normalize_license_display(value)


def normalize_license_display(value):
    text = normalize_license_key(value)
    if not text:
        return ""
    if text.startswith("SD5") and len(text) >= 25:
        license_type = text[3:4]
        body = text[4:-1]
        checksum = text[-1:]
        body_groups = [body[i:i + 5] for i in range(0, len(body), 5)]
        return "-".join(["SD5", license_type] + [group for group in body_groups if group] + [checksum])
    if text.startswith("VA3"):
        body = text[3:]
        body_groups = [body[i:i + 5] for i in range(0, len(body), 5)]
        return "VA3-" + "-".join(group for group in body_groups if group)
    groups = [text[i:i + 5] for i in range(0, len(text), 5)]
    return "-".join(groups)


def mask_license_key(value):
    formatted = normalize_license_display(value)
    if not formatted:
        return "未激活"
    groups = formatted.split("-")
    if groups and groups[0] == "SD5" and len(groups) >= 7:
        return "-".join([groups[0], groups[1], groups[2], "*****", groups[-1]])
    if len(groups) >= 4:
        return "-".join([groups[0], groups[1], "*****", groups[-1]])
    if len(formatted) <= 10:
        return formatted
    return f"{formatted[:8]}...{formatted[-4:]}"


def normalize_device_fingerprint(value):
    return str(value or "").strip().upper()


def hash_device_fingerprint(value):
    return hashlib.sha256(normalize_device_fingerprint(value).encode("utf-8")).hexdigest()


def canonical_json(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def b64url_decode(value):
    text = str(value or "").strip()
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + padding).encode("ascii"))


def rsa_pkcs1_v15_sha256_verify(message, signature):
    n = SIGNATURE_PUBLIC_KEY["n"]
    e = SIGNATURE_PUBLIC_KEY["e"]
    key_size = (n.bit_length() + 7) // 8
    if len(signature) != key_size:
        return False
    signature_int = int.from_bytes(signature, "big")
    encoded = pow(signature_int, e, n).to_bytes(key_size, "big")
    digest_info = RSA_SHA256_DIGESTINFO_PREFIX + hashlib.sha256(message).digest()
    if key_size < len(digest_info) + 11:
        return False
    expected = b"\x00\x01" + (b"\xff" * (key_size - len(digest_info) - 3)) + b"\x00" + digest_info
    return hmac.compare_digest(encoded, expected)


def verify_signed_response(data, endpoint, device_fingerprint):
    if not data.get("ok"):
        return

    if data.get("signature_alg") != SIGNATURE_ALG:
        raise OnlineLicenseError("SIGNATURE_INVALID", "授权响应签名算法无效")
    if data.get("signature_key_id") != SIGNATURE_PUBLIC_KEY["key_id"]:
        raise OnlineLicenseError("SIGNATURE_INVALID", "授权响应签名密钥无效")
    if data.get("signature_context") != endpoint:
        raise OnlineLicenseError("SIGNATURE_INVALID", "授权响应上下文无效")

    expected_device_hash = hash_device_fingerprint(device_fingerprint)
    response_device_hash = str(data.get("device_fingerprint_hash") or "").strip().lower()
    if response_device_hash and response_device_hash != expected_device_hash:
        raise OnlineLicenseError("SIGNATURE_INVALID", "授权响应设备不匹配")

    signature_text = data.get("signature")
    if not signature_text:
        raise OnlineLicenseError("SIGNATURE_MISSING", "授权响应缺少签名")
    try:
        signature = b64url_decode(signature_text)
    except Exception as exc:
        raise OnlineLicenseError("SIGNATURE_INVALID", f"授权响应签名格式无效: {exc}") from exc

    payload = dict(data)
    payload.pop("signature", None)
    if not rsa_pkcs1_v15_sha256_verify(canonical_json(payload), signature):
        raise OnlineLicenseError("SIGNATURE_INVALID", "授权响应签名校验失败")


def post_json(base_url, path, payload, timeout=REQUEST_TIMEOUT_SECONDS):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        normalize_server_url(base_url) + path,
        data=body,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="ignore")
        try:
            data = json.loads(raw or "{}")
        except Exception:
            data = {}
        raise OnlineLicenseError(
            data.get("code") or f"HTTP_{exc.code}",
            data.get("message") or f"授权服务器返回错误：HTTP {exc.code}",
        )
    except urllib.error.URLError as exc:
        raise OnlineLicenseError("NETWORK_ERROR", f"无法连接授权服务器：{exc.reason}")
    except TimeoutError:
        raise OnlineLicenseError("NETWORK_TIMEOUT", "连接授权服务器超时")
    except Exception as exc:
        raise OnlineLicenseError("REQUEST_FAILED", f"授权请求失败：{exc}")


class OnlineLicenseClient:
    def __init__(self, server_url=None, product_code=DEFAULT_PRODUCT_CODE):
        self.server_url = normalize_server_url(server_url)
        self.product_code = product_code or DEFAULT_PRODUCT_CODE
        self.session_token = ""

    def validate(self, license_key, device_fingerprint, machine_code=""):
        return self._authorize("/api/client/validate", license_key, device_fingerprint, machine_code)

    def activate(self, license_key, device_fingerprint, machine_code=""):
        return self._authorize("/api/client/activate", license_key, device_fingerprint, machine_code)

    def _authorize(self, path, license_key, device_fingerprint, machine_code):
        formatted_license_key = require_v5_license_key(license_key)
        payload = {
            "license_key": formatted_license_key,
            "device_fingerprint": device_fingerprint,
            "machine_code": machine_code,
            "client_version": CLIENT_VERSION,
            "product_code": self.product_code,
        }
        data = post_json(self.server_url, path, payload)
        if not data.get("ok"):
            raise OnlineLicenseError(data.get("code") or "LICENSE_FAILED", data.get("message") or "授权失败")
        verify_signed_response(data, path, device_fingerprint)
        self.session_token = data.get("session_token") or ""
        return data

    def heartbeat(self, device_fingerprint):
        if not self.session_token:
            raise OnlineLicenseError("SESSION_REQUIRED", "缺少授权会话")
        data = post_json(
            self.server_url,
            "/api/client/heartbeat",
            {
                "session_token": self.session_token,
                "device_fingerprint": device_fingerprint,
            },
        )
        if not data.get("ok"):
            raise OnlineLicenseError(data.get("code") or "HEARTBEAT_FAILED", data.get("message") or "授权心跳失败")
        verify_signed_response(data, "/api/client/heartbeat", device_fingerprint)
        return data
