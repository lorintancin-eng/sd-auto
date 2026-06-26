# -*- coding: utf-8 -*-
"""Online license server for the Seedance launcher.

This module intentionally uses only the Python standard library so it can run
in the existing portable Python environment.
"""

import argparse
import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import sqlite3
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


APP_BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = APP_BASE_DIR / "license_server_v5.db"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8788
DEFAULT_PRODUCT_CODE = "video-auto-v5"
DEFAULT_ADMIN_TOKEN = "Ltq8642."
ADMIN_PATH = "/adminltq-v5"
SESSION_TTL_SECONDS = 12 * 60 * 60
LICENSE_PREFIX = "SD5"
LEGACY_LICENSE_PREFIX = "VA3"
LICENSE_TYPE_CODES = {
    "M": "月卡",
    "P": "永久",
    "T": "测试",
}
LICENSE_RANDOM_GROUPS = 4
LICENSE_GROUP_LENGTH = 5
LICENSE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
SIGNATURE_ALG = "RS256"
SIGNATURE_PRIVATE_KEY_PATH = APP_BASE_DIR / ".server_secrets" / "license_signing_private.json"
RSA_SHA256_DIGESTINFO_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def now_ts():
    return int(time.time())


def iso_ts(value):
    if not value:
        return ""
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(value)))


def parse_date_ts(value, end_of_day=False):
    value = str(value or "").strip()
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d", "%Y/%m/%d %H:%M:%S"):
        try:
            parsed = time.strptime(value, fmt)
            ts = int(time.mktime(parsed))
            if end_of_day and fmt in ("%Y-%m-%d", "%Y/%m/%d"):
                ts += 86399
            return ts
        except ValueError:
            pass
    try:
        return int(value)
    except Exception:
        return None


def normalize_license_key(value):
    return "".join(ch for ch in str(value or "").upper() if ch.isalnum())


def normalize_license_type(value):
    code = str(value or "").strip().upper()[:1]
    return code if code in LICENSE_TYPE_CODES else ""


def infer_license_type(expires_days):
    try:
        days = int(expires_days or 0)
    except Exception:
        days = 0
    if days <= 0:
        return "P"
    if days <= 7:
        return "T"
    return "M"


def license_checksum_char(value):
    digest = hashlib.sha256(str(value or "").encode("utf-8")).digest()
    return LICENSE_ALPHABET[int.from_bytes(digest[:2], "big") % len(LICENSE_ALPHABET)]


def validate_v5_license_key(value):
    normalized = normalize_license_key(value)
    expected_length = len(LICENSE_PREFIX) + 1 + LICENSE_RANDOM_GROUPS * LICENSE_GROUP_LENGTH + 1
    if not normalized.startswith(LICENSE_PREFIX):
        return False, "V5 server only accepts SD5 license keys."
    if len(normalized) != expected_length:
        return False, "V5 license key length is invalid."
    if normalize_license_type(normalized[len(LICENSE_PREFIX)]) == "":
        return False, "V5 license key type is invalid."
    body_start = len(LICENSE_PREFIX) + 1
    body_end = body_start + LICENSE_RANDOM_GROUPS * LICENSE_GROUP_LENGTH
    body = normalized[body_start:body_end]
    if any(ch not in LICENSE_ALPHABET for ch in body):
        return False, "V5 license key body contains invalid characters."
    expected = license_checksum_char(normalized[:-1])
    if normalized[-1] != expected:
        return False, "V5 license key checksum is invalid."
    return True, ""


def format_license_key(value):
    normalized = normalize_license_key(value)
    if not normalized:
        return ""
    if normalized.startswith(LICENSE_PREFIX):
        license_type = normalized[len(LICENSE_PREFIX):len(LICENSE_PREFIX) + 1]
        body_start = len(LICENSE_PREFIX) + 1
        body_end = body_start + LICENSE_RANDOM_GROUPS * LICENSE_GROUP_LENGTH
        body = normalized[body_start:body_end]
        checksum = normalized[body_end:body_end + 1]
        groups = [body[i:i + LICENSE_GROUP_LENGTH] for i in range(0, len(body), LICENSE_GROUP_LENGTH)]
        parts = [LICENSE_PREFIX]
        if license_type:
            parts.append(license_type)
        parts.extend(group for group in groups if group)
        if checksum:
            parts.append(checksum)
        return "-".join(parts)
    if normalized.startswith(LEGACY_LICENSE_PREFIX):
        body = normalized[len(LEGACY_LICENSE_PREFIX):]
        groups = [body[i:i + LICENSE_GROUP_LENGTH] for i in range(0, len(body), LICENSE_GROUP_LENGTH)]
        return LEGACY_LICENSE_PREFIX + "-" + "-".join(group for group in groups if group)
    groups = [normalized[i:i + LICENSE_GROUP_LENGTH] for i in range(0, len(normalized), LICENSE_GROUP_LENGTH)]
    return "-".join(group for group in groups if group)


def mask_license_key(value):
    formatted = format_license_key(value)
    if not formatted:
        return ""
    groups = formatted.split("-")
    if groups and groups[0] == LICENSE_PREFIX and len(groups) >= 7:
        return "-".join([groups[0], groups[1], groups[2], "*****", groups[-1]])
    if len(groups) >= 4:
        return "-".join([groups[0], groups[1], "*****", groups[-1]])
    if len(formatted) <= 10:
        return formatted
    return f"{formatted[:8]}...{formatted[-4:]}"


def hash_value(value):
    normalized = str(value or "").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def hash_license_key(value):
    normalized = normalize_license_key(value)
    return hash_value(normalized)


def normalize_device_fingerprint(value):
    value = str(value or "").strip()
    return value.upper()


def hash_device_fingerprint(value):
    normalized = normalize_device_fingerprint(value)
    return hash_value(normalized)


def generate_license_key(license_type=""):
    license_type = normalize_license_type(license_type) or "M"
    body = "".join(
        secrets.choice(LICENSE_ALPHABET)
        for _ in range(LICENSE_RANDOM_GROUPS * LICENSE_GROUP_LENGTH)
    )
    raw_without_checksum = f"{LICENSE_PREFIX}{license_type}{body}"
    return format_license_key(raw_without_checksum + license_checksum_char(raw_without_checksum))


def json_dumps(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def canonical_json(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def b64url_encode(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def load_signing_private_key():
    raw = os.getenv("LICENSE_SIGNING_PRIVATE_KEY_JSON", "").strip()
    if raw:
        return json.loads(raw)
    path = Path(os.getenv("LICENSE_SIGNING_PRIVATE_KEY_PATH", str(SIGNATURE_PRIVATE_KEY_PATH)))
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def rsa_pkcs1_v15_sha256_sign(message, private_key):
    n = int(private_key["n"])
    d = int(private_key["d"])
    digest = hashlib.sha256(message).digest()
    digest_info = RSA_SHA256_DIGESTINFO_PREFIX + digest
    key_size = (n.bit_length() + 7) // 8
    if key_size < len(digest_info) + 11:
        raise ValueError("RSA key is too short for SHA256 signature")
    encoded = b"\x00\x01" + (b"\xff" * (key_size - len(digest_info) - 3)) + b"\x00" + digest_info
    signature_int = pow(int.from_bytes(encoded, "big"), d, n)
    return signature_int.to_bytes(key_size, "big")


def sign_client_response(data, endpoint):
    if not data.get("ok"):
        return data

    private_key = load_signing_private_key()
    if not private_key:
        signed = dict(data)
        signed["ok"] = False
        signed["code"] = "SIGNING_KEY_MISSING"
        signed["message"] = "License signing key is not configured."
        signed["http_status"] = 500
        return signed

    signed = dict(data)
    signed["signature_alg"] = SIGNATURE_ALG
    signed["signature_key_id"] = str(private_key.get("key_id") or "")
    signed["signature_context"] = endpoint
    signed["signed_at"] = now_ts()
    signature_payload = dict(signed)
    signature_payload.pop("signature", None)
    signed["signature"] = b64url_encode(
        rsa_pkcs1_v15_sha256_sign(canonical_json(signature_payload), private_key)
    )
    return signed


def read_json(handler):
    length = int(handler.headers.get("Content-Length") or "0")
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


def make_error(code, message, status=400):
    return {"ok": False, "code": code, "message": message, "http_status": status}


class LicenseStore:
    def __init__(self, db_path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    def connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def init_db(self):
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS licenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_key_hash TEXT NOT NULL UNIQUE,
                    license_key_mask TEXT NOT NULL,
                    license_key_full TEXT NOT NULL DEFAULT '',
                    license_type TEXT NOT NULL DEFAULT '',
                    product_code TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    expires_at INTEGER,
                    max_devices INTEGER NOT NULL DEFAULT 1,
                    allowed_device_fingerprint_hash TEXT NOT NULL DEFAULT '',
                    allowed_device_short TEXT NOT NULL DEFAULT '',
                    allowed_machine_code TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS license_bindings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_id INTEGER NOT NULL,
                    device_fingerprint_hash TEXT NOT NULL,
                    device_short TEXT NOT NULL,
                    machine_code TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    first_seen_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    client_version TEXT NOT NULL DEFAULT '',
                    last_ip TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (license_id) REFERENCES licenses(id),
                    UNIQUE (license_id, device_fingerprint_hash)
                );

                CREATE TABLE IF NOT EXISTS license_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    license_id INTEGER NOT NULL,
                    device_fingerprint_hash TEXT NOT NULL,
                    session_token_hash TEXT NOT NULL UNIQUE,
                    issued_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    last_heartbeat_at INTEGER NOT NULL,
                    revoked_at INTEGER,
                    FOREIGN KEY (license_id) REFERENCES licenses(id)
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_type TEXT NOT NULL,
                    actor_id TEXT NOT NULL DEFAULT '',
                    action TEXT NOT NULL,
                    target_type TEXT NOT NULL DEFAULT '',
                    target_id TEXT NOT NULL DEFAULT '',
                    ip TEXT NOT NULL DEFAULT '',
                    detail_json TEXT NOT NULL DEFAULT '{}',
                    created_at INTEGER NOT NULL
                );
                """
            )
            self.ensure_license_columns(conn)

    def ensure_license_columns(self, conn):
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(licenses)").fetchall()}
        additions = {
            "license_key_full": "TEXT NOT NULL DEFAULT ''",
            "license_type": "TEXT NOT NULL DEFAULT ''",
            "allowed_device_fingerprint_hash": "TEXT NOT NULL DEFAULT ''",
            "allowed_device_short": "TEXT NOT NULL DEFAULT ''",
            "allowed_machine_code": "TEXT NOT NULL DEFAULT ''",
        }
        for name, definition in additions.items():
            if name not in columns:
                conn.execute(f"ALTER TABLE licenses ADD COLUMN {name} {definition}")

    def expire_due_licenses(self, conn):
        current = now_ts()
        rows = conn.execute(
            """
            SELECT id
            FROM licenses
            WHERE status = 'active'
              AND expires_at IS NOT NULL
              AND expires_at > 0
              AND expires_at < ?
            """,
            (current,),
        ).fetchall()
        if not rows:
            return 0

        license_ids = [row["id"] for row in rows]
        placeholders = ",".join("?" for _ in license_ids)
        conn.execute(
            f"UPDATE licenses SET status = 'expired', updated_at = ? WHERE id IN ({placeholders})",
            [current] + license_ids,
        )
        conn.execute(
            f"""
            UPDATE license_sessions
            SET revoked_at = ?
            WHERE revoked_at IS NULL
              AND license_id IN ({placeholders})
            """,
            [current] + license_ids,
        )
        for license_id in license_ids:
            self.audit(
                conn,
                "system",
                "license.expire",
                "license",
                license_id,
                "",
                {"expired_at": current},
            )
        return len(license_ids)

    def audit(self, conn, actor_type, action, target_type="", target_id="", ip="", detail=None, actor_id=""):
        conn.execute(
            """
            INSERT INTO audit_logs
                (actor_type, actor_id, action, target_type, target_id, ip, detail_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                actor_type,
                actor_id,
                action,
                target_type,
                str(target_id or ""),
                ip,
                json.dumps(detail or {}, ensure_ascii=False),
                now_ts(),
            ),
        )

    def create_license(self, product_code, expires_days, max_devices, note, ip="", machine_code="", license_type=""):
        current = now_ts()
        expires_days = int(expires_days or 0)
        license_type = normalize_license_type(license_type) or infer_license_type(expires_days)
        license_key = generate_license_key(license_type)
        max_devices = max(1, int(max_devices or 1))
        expires_at = None
        if expires_days > 0:
            expires_at = current + expires_days * 86400
        allowed_machine_code = normalize_device_fingerprint(machine_code)
        allowed_device_hash = hash_device_fingerprint(allowed_machine_code) if allowed_machine_code else ""
        allowed_device_short = allowed_device_hash[:12].upper() if allowed_device_hash else ""

        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO licenses
                    (license_key_hash, license_key_mask, license_key_full, license_type, product_code, status, expires_at,
                     max_devices, allowed_device_fingerprint_hash, allowed_device_short,
                     allowed_machine_code, note, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    hash_license_key(license_key),
                    mask_license_key(license_key),
                    license_key,
                    license_type,
                    product_code or DEFAULT_PRODUCT_CODE,
                    expires_at,
                    max_devices,
                    allowed_device_hash,
                    allowed_device_short,
                    allowed_machine_code,
                    note or "",
                    current,
                    current,
                ),
            )
            license_id = cursor.lastrowid
            self.audit(
                conn,
                "admin",
                "license.create",
                "license",
                license_id,
                ip,
                {
                    "product_code": product_code,
                    "license_type": license_type,
                    "expires_at": expires_at,
                    "max_devices": max_devices,
                    "allowed_device_short": allowed_device_short,
                },
            )
            conn.commit()

        return {
            "id": license_id,
            "license_key": license_key,
            "license_key_mask": mask_license_key(license_key),
            "license_type": license_type,
            "license_type_text": LICENSE_TYPE_CODES.get(license_type, license_type),
            "product_code": product_code or DEFAULT_PRODUCT_CODE,
            "status": "active",
            "expires_at": expires_at,
            "expires_at_text": iso_ts(expires_at),
            "max_devices": max_devices,
            "allowed_device_short": allowed_device_short,
            "allowed_machine_code": allowed_machine_code,
            "note": note or "",
        }

    def list_licenses(
        self,
        limit=100,
        status="",
        product_code="",
        machine_code="",
        license_query="",
        date_field="",
        date_from="",
        date_to="",
    ):
        limit = min(max(int(limit or 100), 1), 500)
        where = []
        params = []
        if status:
            where.append("l.status = ?")
            params.append(status)
        if product_code:
            where.append("l.product_code = ?")
            params.append(product_code)
        machine_code = normalize_device_fingerprint(machine_code)
        if machine_code:
            where.append(
                """
                (
                    l.allowed_machine_code LIKE ?
                    OR l.allowed_device_short LIKE ?
                    OR EXISTS (
                        SELECT 1
                        FROM license_bindings bx
                        WHERE bx.license_id = l.id
                          AND (
                              bx.machine_code LIKE ?
                              OR bx.device_short LIKE ?
                          )
                    )
                )
                """
            )
            like_machine = f"%{machine_code}%"
            params.extend([like_machine, like_machine, like_machine, like_machine])

        license_query = str(license_query or "").strip()
        if license_query:
            normalized_query = normalize_license_key(license_query)
            clauses = [
                "l.license_key_full LIKE ?",
                "l.license_key_mask LIKE ?",
            ]
            like_raw = f"%{license_query}%"
            query_params = [like_raw, like_raw]
            if normalized_query:
                clauses.extend(
                    [
                        "l.license_key_hash = ?",
                        "REPLACE(l.license_key_full, '-', '') LIKE ?",
                        "REPLACE(l.license_key_mask, '-', '') LIKE ?",
                    ]
                )
                like_normalized = f"%{normalized_query}%"
                query_params.extend([hash_license_key(normalized_query), like_normalized, like_normalized])
            where.append("(" + " OR ".join(clauses) + ")")
            params.extend(query_params)

        date_column = "l.expires_at" if date_field == "expires_at" else "l.created_at"
        date_from_ts = parse_date_ts(date_from)
        date_to_ts = parse_date_ts(date_to, end_of_day=True)
        if date_from_ts is not None:
            where.append(f"{date_column} IS NOT NULL AND {date_column} >= ?")
            params.append(date_from_ts)
        if date_to_ts is not None:
            where.append(f"{date_column} IS NOT NULL AND {date_column} <= ?")
            params.append(date_to_ts)

        where_sql = "WHERE " + " AND ".join(where) if where else ""
        with self.connect() as conn:
            if self.expire_due_licenses(conn):
                conn.commit()
            rows = conn.execute(
                f"""
                SELECT
                    l.*,
                    COUNT(CASE WHEN b.status = 'active' THEN 1 END) AS active_devices,
                    GROUP_CONCAT(
                        CASE
                            WHEN b.status = 'active' AND b.machine_code != '' THEN b.machine_code
                        END,
                        '\n'
                    ) AS bound_machine_codes,
                    GROUP_CONCAT(
                        CASE
                            WHEN b.status = 'active' AND b.device_short != '' THEN b.device_short
                        END,
                        '\n'
                    ) AS bound_device_shorts
                FROM licenses l
                LEFT JOIN license_bindings b ON b.license_id = l.id
                {where_sql}
                GROUP BY l.id
                ORDER BY l.id DESC
                LIMIT ?
                """,
                params + [limit],
            ).fetchall()
        return [self.serialize_license(row) for row in rows]

    def serialize_license(self, row):
        return {
            "id": row["id"],
            "license_key_mask": row["license_key_mask"],
            "has_full_license_key": bool(row["license_key_full"]) if "license_key_full" in row.keys() else False,
            "license_type": row["license_type"] if "license_type" in row.keys() else "",
            "license_type_text": LICENSE_TYPE_CODES.get(row["license_type"], row["license_type"]) if "license_type" in row.keys() else "",
            "product_code": row["product_code"],
            "status": row["status"],
            "expires_at": row["expires_at"],
            "expires_at_text": iso_ts(row["expires_at"]),
            "max_devices": row["max_devices"],
            "allowed_device_short": row["allowed_device_short"] if "allowed_device_short" in row.keys() else "",
            "allowed_machine_code": row["allowed_machine_code"] if "allowed_machine_code" in row.keys() else "",
            "bound_machine_codes": row["bound_machine_codes"] if "bound_machine_codes" in row.keys() else "",
            "bound_device_shorts": row["bound_device_shorts"] if "bound_device_shorts" in row.keys() else "",
            "active_devices": row["active_devices"] if "active_devices" in row.keys() else None,
            "note": row["note"],
            "created_at": row["created_at"],
            "created_at_text": iso_ts(row["created_at"]),
            "updated_at": row["updated_at"],
            "updated_at_text": iso_ts(row["updated_at"]),
        }

    def get_license_by_key(self, conn, license_key):
        return conn.execute(
            "SELECT * FROM licenses WHERE license_key_hash = ?",
            (hash_license_key(license_key),),
        ).fetchone()

    def get_full_license_key(self, license_id, ip=""):
        try:
            license_id = int(license_id)
        except Exception:
            return make_error("BAD_LICENSE_ID", "License id is invalid.", 400)
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM licenses WHERE id = ?", (license_id,)).fetchone()
            if not row:
                return make_error("LICENSE_NOT_FOUND", "License not found.", 404)
            full_key = row["license_key_full"] if "license_key_full" in row.keys() else ""
            if not full_key:
                return make_error(
                    "LICENSE_KEY_NOT_STORED",
                    "Full license key was not stored for this old license.",
                    404,
                )
            self.audit(conn, "admin", "license.view_full_key", "license", row["id"], ip)
            conn.commit()
        return {"ok": True, "id": row["id"], "license_key": full_key}

    def revoke_license(self, license_key, license_id=None, reason="", ip=""):
        with self.connect() as conn:
            if license_id:
                row = conn.execute("SELECT * FROM licenses WHERE id = ?", (int(license_id),)).fetchone()
            else:
                row = self.get_license_by_key(conn, license_key)
            if not row:
                return make_error("LICENSE_NOT_FOUND", "License not found.", 404)
            conn.execute(
                "UPDATE licenses SET status = 'revoked', updated_at = ? WHERE id = ?",
                (now_ts(), row["id"]),
            )
            conn.execute(
                "UPDATE license_sessions SET revoked_at = ? WHERE license_id = ? AND revoked_at IS NULL",
                (now_ts(), row["id"]),
            )
            self.audit(conn, "admin", "license.revoke", "license", row["id"], ip, {"reason": reason})
            conn.commit()
        return {"ok": True, "id": row["id"]}

    def revoke_expired_licenses(self, ip=""):
        current = now_ts()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id
                FROM licenses
                WHERE status != 'revoked'
                  AND expires_at IS NOT NULL
                  AND expires_at > 0
                  AND expires_at <= ?
                """,
                (current,),
            ).fetchall()
            if not rows:
                return {"ok": True, "affected": 0, "ids": []}

            license_ids = [row["id"] for row in rows]
            placeholders = ",".join("?" for _ in license_ids)
            conn.execute(
                f"UPDATE licenses SET status = 'revoked', updated_at = ? WHERE id IN ({placeholders})",
                [current] + license_ids,
            )
            conn.execute(
                f"""
                UPDATE license_sessions
                SET revoked_at = ?
                WHERE revoked_at IS NULL
                  AND license_id IN ({placeholders})
                """,
                [current] + license_ids,
            )
            for license_id in license_ids:
                self.audit(
                    conn,
                    "admin",
                    "license.revoke_expired_bulk",
                    "license",
                    license_id,
                    ip,
                    {"revoked_at": current, "reason": "expired"},
                )
            conn.commit()
        return {"ok": True, "affected": len(license_ids), "ids": license_ids}

    def delete_revoked_license(self, license_id, ip=""):
        try:
            license_id = int(license_id)
        except Exception:
            return make_error("BAD_LICENSE_ID", "License id is invalid.", 400)
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM licenses WHERE id = ?", (license_id,)).fetchone()
            if not row:
                return make_error("LICENSE_NOT_FOUND", "License not found.", 404)
            if row["status"] != "revoked":
                return make_error("LICENSE_NOT_REVOKED", "Only revoked licenses can be deleted.", 400)
            current = now_ts()
            conn.execute("DELETE FROM license_sessions WHERE license_id = ?", (row["id"],))
            conn.execute("DELETE FROM license_bindings WHERE license_id = ?", (row["id"],))
            conn.execute("DELETE FROM licenses WHERE id = ?", (row["id"],))
            self.audit(
                conn,
                "admin",
                "license.delete_revoked",
                "license",
                row["id"],
                ip,
                {"deleted_at": current, "license_key_mask": row["license_key_mask"]},
            )
            conn.commit()
        return {"ok": True, "id": row["id"]}

    def unbind_device(self, license_key, device_fingerprint="", device_hash="", ip=""):
        with self.connect() as conn:
            row = self.get_license_by_key(conn, license_key)
            if not row:
                return make_error("LICENSE_NOT_FOUND", "License not found.", 404)
            target_hash = device_hash or hash_device_fingerprint(device_fingerprint)
            cursor = conn.execute(
                """
                UPDATE license_bindings
                SET status = 'unbound'
                WHERE license_id = ? AND device_fingerprint_hash = ? AND status = 'active'
                """,
                (row["id"], target_hash),
            )
            conn.execute(
                """
                UPDATE license_sessions
                SET revoked_at = ?
                WHERE license_id = ? AND device_fingerprint_hash = ? AND revoked_at IS NULL
                """,
                (now_ts(), row["id"], target_hash),
            )
            self.audit(
                conn,
                "admin",
                "license.unbind",
                "license",
                row["id"],
                ip,
                {"device_hash": target_hash, "affected": cursor.rowcount},
            )
            conn.commit()
        return {"ok": True, "affected": cursor.rowcount}

    def authorize(self, license_key, device_fingerprint, machine_code, client_version, product_code, ip, action):
        normalized_key = normalize_license_key(license_key)
        normalized_device = normalize_device_fingerprint(device_fingerprint)
        if not normalized_key:
            return make_error("LICENSE_REQUIRED", "License key is required.", 400)
        is_valid_format, format_error = validate_v5_license_key(normalized_key)
        if not is_valid_format:
            return make_error("BAD_LICENSE_FORMAT", format_error, 400)
        if not normalized_device:
            return make_error("DEVICE_REQUIRED", "Device fingerprint is required.", 400)

        device_hash = hash_device_fingerprint(normalized_device)
        device_short = device_hash[:12].upper()
        current = now_ts()

        with self.connect() as conn:
            if self.expire_due_licenses(conn):
                conn.commit()
            license_row = self.get_license_by_key(conn, normalized_key)
            if not license_row:
                self.audit(conn, "client", "license.reject", "license", "", ip, {"code": "LICENSE_NOT_FOUND"})
                conn.commit()
                return make_error("LICENSE_NOT_FOUND", "License key is invalid.", 403)

            if product_code and license_row["product_code"] not in (product_code, "*"):
                self.audit(
                    conn,
                    "client",
                    "license.reject",
                    "license",
                    license_row["id"],
                    ip,
                    {"code": "PRODUCT_MISMATCH", "client_product": product_code},
                )
                conn.commit()
                return make_error("PRODUCT_MISMATCH", "License does not match this product.", 403)

            if license_row["status"] == "expired":
                self.audit(conn, "client", "license.reject", "license", license_row["id"], ip, {"code": "EXPIRED"})
                conn.commit()
                return make_error("LICENSE_EXPIRED", "License has expired.", 403)

            if license_row["status"] != "active":
                self.audit(conn, "client", "license.reject", "license", license_row["id"], ip, {"code": "REVOKED"})
                conn.commit()
                return make_error("LICENSE_REVOKED", "License is not active.", 403)

            allowed_device_hash = license_row["allowed_device_fingerprint_hash"] if "allowed_device_fingerprint_hash" in license_row.keys() else ""
            if allowed_device_hash and allowed_device_hash != device_hash:
                self.audit(
                    conn,
                    "client",
                    "license.reject",
                    "license",
                    license_row["id"],
                    ip,
                    {
                        "code": "DEVICE_MISMATCH",
                        "device_short": device_short,
                        "allowed_device_short": license_row["allowed_device_short"],
                    },
                )
                conn.commit()
                return make_error("DEVICE_MISMATCH", "License is bound to another device.", 403)

            if license_row["expires_at"] and int(license_row["expires_at"]) < current:
                self.audit(conn, "client", "license.reject", "license", license_row["id"], ip, {"code": "EXPIRED"})
                conn.commit()
                return make_error("LICENSE_EXPIRED", "License has expired.", 403)

            binding = conn.execute(
                """
                SELECT * FROM license_bindings
                WHERE license_id = ? AND device_fingerprint_hash = ? AND status = 'active'
                """,
                (license_row["id"], device_hash),
            ).fetchone()

            if not binding:
                active_count = conn.execute(
                    """
                    SELECT COUNT(*) AS count
                    FROM license_bindings
                    WHERE license_id = ? AND status = 'active'
                    """,
                    (license_row["id"],),
                ).fetchone()["count"]
                if active_count >= int(license_row["max_devices"]):
                    self.audit(
                        conn,
                        "client",
                        "license.reject",
                        "license",
                        license_row["id"],
                        ip,
                        {"code": "DEVICE_LIMIT", "active_count": active_count},
                    )
                    conn.commit()
                    return make_error("DEVICE_LIMIT", "Device limit reached.", 403)

                conn.execute(
                    """
                    INSERT INTO license_bindings
                        (license_id, device_fingerprint_hash, device_short, machine_code,
                         status, first_seen_at, last_seen_at, client_version, last_ip)
                    VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)
                    """,
                    (
                        license_row["id"],
                        device_hash,
                        device_short,
                        str(machine_code or "")[:128],
                        current,
                        current,
                        str(client_version or "")[:64],
                        ip,
                    ),
                )
                self.audit(
                    conn,
                    "client",
                    "license.bind",
                    "license",
                    license_row["id"],
                    ip,
                    {"device_short": device_short, "client_version": client_version},
                )
            else:
                conn.execute(
                    """
                    UPDATE license_bindings
                    SET last_seen_at = ?, client_version = ?, last_ip = ?
                    WHERE id = ?
                    """,
                    (current, str(client_version or "")[:64], ip, binding["id"]),
                )

            session_token = secrets.token_urlsafe(32)
            expires_at = current + SESSION_TTL_SECONDS
            conn.execute(
                """
                INSERT INTO license_sessions
                    (license_id, device_fingerprint_hash, session_token_hash,
                     issued_at, expires_at, last_heartbeat_at, revoked_at)
                VALUES (?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    license_row["id"],
                    device_hash,
                    hash_value(session_token),
                    current,
                    expires_at,
                    current,
                ),
            )
            self.audit(
                conn,
                "client",
                action,
                "license",
                license_row["id"],
                ip,
                {"device_short": device_short},
            )
            conn.commit()

        return {
            "ok": True,
            "session_token": session_token,
            "session_expires_at": expires_at,
            "session_expires_at_text": iso_ts(expires_at),
            "license": {
                "license_key_mask": license_row["license_key_mask"],
                "license_type": license_row["license_type"] if "license_type" in license_row.keys() else "",
                "product_code": license_row["product_code"],
                "expires_at": license_row["expires_at"],
                "expires_at_text": iso_ts(license_row["expires_at"]),
                "max_devices": license_row["max_devices"],
            },
            "device_short": device_short,
            "device_fingerprint_hash": device_hash,
        }

    def heartbeat(self, session_token, device_fingerprint, ip=""):
        if not session_token:
            return make_error("SESSION_REQUIRED", "Session token is required.", 401)
        device_hash = hash_device_fingerprint(device_fingerprint)
        current = now_ts()
        with self.connect() as conn:
            if self.expire_due_licenses(conn):
                conn.commit()
            row = conn.execute(
                """
                SELECT s.*, l.status AS license_status, l.expires_at AS license_expires_at
                FROM license_sessions s
                JOIN licenses l ON l.id = s.license_id
                WHERE s.session_token_hash = ?
                """,
                (hash_value(session_token),),
            ).fetchone()
            if not row or row["device_fingerprint_hash"] != device_hash:
                return make_error("SESSION_INVALID", "Session is invalid.", 401)
            if row["revoked_at"]:
                return make_error("SESSION_REVOKED", "Session is revoked.", 401)
            if row["expires_at"] < current:
                return make_error("SESSION_EXPIRED", "Session has expired.", 401)
            if row["license_status"] == "expired":
                return make_error("LICENSE_EXPIRED", "License has expired.", 403)
            if row["license_status"] != "active":
                return make_error("LICENSE_REVOKED", "License is not active.", 403)
            if row["license_expires_at"] and int(row["license_expires_at"]) < current:
                return make_error("LICENSE_EXPIRED", "License has expired.", 403)

            expires_at = current + SESSION_TTL_SECONDS
            conn.execute(
                """
                UPDATE license_sessions
                SET last_heartbeat_at = ?, expires_at = ?
                WHERE id = ?
                """,
                (current, expires_at, row["id"]),
            )
            conn.commit()
        return {
            "ok": True,
            "session_expires_at": expires_at,
            "session_expires_at_text": iso_ts(expires_at),
            "device_fingerprint_hash": device_hash,
        }


ADMIN_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>V5 授权后台</title>
  <style>
    body { margin: 0; font-family: "Microsoft YaHei UI", Arial, sans-serif; background: #f4f7fb; color: #162235; }
    main { max-width: 1080px; margin: 28px auto; padding: 0 18px; }
    section { background: #fff; border: 1px solid #d8e1ee; border-radius: 8px; padding: 18px; margin-bottom: 18px; }
    h1 { margin: 0 0 18px; font-size: 26px; }
    h2 { margin: 0 0 14px; font-size: 18px; }
    label { display: block; font-weight: 700; margin: 10px 0 6px; }
    input, textarea, select { box-sizing: border-box; width: 100%; padding: 10px; border: 1px solid #cfd9e7; border-radius: 6px; font-size: 14px; }
    textarea { min-height: 70px; resize: vertical; }
    button { border: 0; border-radius: 6px; padding: 10px 16px; font-weight: 700; color: #fff; background: #2563eb; cursor: pointer; }
    button.secondary { background: #455a64; }
    button.success { background: #059669; }
    button.danger { background: #dc2626; padding: 7px 12px; }
    button.warn { background: #f97316; padding: 7px 12px; }
    button.inline { padding: 4px 8px; font-size: 12px; margin-left: 6px; }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { border-bottom: 1px solid #e4ebf5; padding: 8px; text-align: left; vertical-align: top; }
    code { background: #eef3f9; padding: 2px 4px; border-radius: 4px; }
    .row { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
    .button-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 12px; }
    .wide { grid-column: 1 / -1; }
    .result { white-space: pre-wrap; background: #101722; color: #e6f2ff; padding: 12px; border-radius: 6px; margin-top: 12px; }
  </style>
</head>
<body>
<main>
  <h1>在线授权后台 V5</h1>
  <section>
    <h2>管理员令牌</h2>
    <input id="token" placeholder="请输入后台管理 Token">
  </section>
  <section>
    <h2>生成卡密</h2>
    <div class="row">
      <div><label>卡密类型</label><select id="licenseType"><option value="M">月卡 M</option><option value="P">永久 P</option><option value="T">测试 T</option></select></div>
      <div><label>产品代码</label><input id="product" value="video-auto-v5"></div>
      <div><label>有效天数</label><input id="days" type="number" value="30"></div>
      <div><label>可绑定设备数</label><input id="devices" type="number" value="1"></div>
      <div><label>&nbsp;</label><button onclick="createLicense()">生成卡密</button></div>
      <div class="wide"><label>指定机器码（可选，填写后只允许该机器激活）</label><input id="machine" placeholder="例如：81C2BE13-B5C3631A-FF40ABCA-D4CA394D"></div>
    </div>
    <label>备注</label><textarea id="note" placeholder="例如：客户姓名、订单号、套餐说明"></textarea>
    <div class="button-row">
      <button class="success" onclick="createQuickLicense(1, 'T')">一键生成日卡</button>
      <button class="success" onclick="createQuickLicense(7, 'T')">一键生成周卡</button>
      <button class="success" onclick="createQuickLicense(30, 'M')">一键生成月卡</button>
      <button id="copyCreatedKey" class="secondary" onclick="copyCreatedLicenseKey()" disabled>复制最新卡密</button>
    </div>
    <div id="createResult" class="result">格式：SD5-M-XXXXX-XXXXX-XXXXX-XXXXX-C</div>
  </section>
  <section>
    <h2>卡密列表</h2>
    <div class="row">
      <div class="wide"><label>卡密查询</label><input id="keyQuery" placeholder="输入完整卡密、部分卡密或当前显示的卡密片段"></div>
      <div class="wide"><label>按指定机器码查询</label><input id="machineQuery" placeholder="输入完整机器码、部分机器码或短设备码"></div>
      <div><label>日期类型</label><select id="dateField"><option value="created_at">创建时间</option><option value="expires_at">到期时间</option></select></div>
      <div><label>开始日期</label><input id="dateFrom" type="date"></div>
      <div><label>结束日期</label><input id="dateTo" type="date"></div>
    </div>
    <button class="secondary" onclick="loadLicenses()">查询 / 刷新</button>
    <button class="secondary" onclick="clearLicenseSearch()">清空查询</button>
    <button class="danger" onclick="revokeExpiredLicenses()">一键吊销到期卡密</button>
    <table>
      <thead><tr><th>ID</th><th>卡密</th><th>状态</th><th>类型</th><th>产品</th><th>设备</th><th>指定机器</th><th>到期时间</th><th>备注</th><th>操作</th></tr></thead>
      <tbody id="licenseRows"></tbody>
    </table>
  </section>
</main>
<script>
function token() { return document.getElementById('token').value.trim(); }
let latestCreatedLicenseKey = '';
function setLatestCreatedLicenseKey(value) {
  latestCreatedLicenseKey = value || '';
  const copyButton = document.getElementById('copyCreatedKey');
  if (copyButton) {
    copyButton.disabled = !latestCreatedLicenseKey;
    copyButton.textContent = '复制最新卡密';
  }
}
async function copyText(value) {
  const text = String(value || '');
  if (!text) throw new Error('没有可复制的内容');
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const temp = document.createElement('textarea');
  temp.value = text;
  temp.style.position = 'fixed';
  temp.style.left = '-9999px';
  document.body.appendChild(temp);
  temp.focus();
  temp.select();
  const copied = document.execCommand('copy');
  document.body.removeChild(temp);
  if (!copied) throw new Error('复制失败，请手动复制');
}
async function copyCreatedLicenseKey() {
  try {
    await copyText(latestCreatedLicenseKey);
    const copyButton = document.getElementById('copyCreatedKey');
    if (copyButton) {
      copyButton.textContent = '已复制';
      setTimeout(() => { copyButton.textContent = '复制最新卡密'; }, 1200);
    }
  } catch (e) {
    alert(e.message);
  }
}
function statusText(value) {
  const map = {active: '有效', revoked: '已吊销', expired: '已过期'};
  return map[value] || value || '';
}
function formatMachineInfo(item) {
  const allowed = item.allowed_machine_code || item.allowed_device_short || '首次激活绑定';
  const bound = item.bound_machine_codes || item.bound_device_shorts || '';
  if (!bound) return allowed;
  const boundHtml = String(bound).replace(/\n/g, '<br>');
  return `${allowed}<br><small>已绑定：${boundHtml}</small>`;
}
async function api(path, options) {
  options = options || {};
  options.headers = Object.assign({'Content-Type':'application/json','X-Admin-Token': token()}, options.headers || {});
  const res = await fetch(path, options);
  const data = await res.json();
  if (!res.ok || data.ok === false) throw new Error(data.message || data.code || '请求失败');
  return data;
}
async function createLicense() {
  const payload = {
    license_type: document.getElementById('licenseType').value,
    product_code: document.getElementById('product').value.trim(),
    expires_days: Number(document.getElementById('days').value || 0),
    max_devices: Number(document.getElementById('devices').value || 1),
    machine_code: document.getElementById('machine').value.trim(),
    note: document.getElementById('note').value
  };
  try {
    const data = await api('/api/admin/licenses/create', {method:'POST', body: JSON.stringify(payload)});
    const item = data.license || {};
    setLatestCreatedLicenseKey(item.license_key || '');
    document.getElementById('createResult').textContent =
      `生成成功\n卡密：${item.license_key || ''}\n类型：${item.license_type || ''} ${item.license_type_text || ''}\n产品：${item.product_code || ''}\n可绑定设备数：${item.max_devices || ''}\n指定机器：${item.allowed_machine_code || item.allowed_device_short || '首次激活绑定'}\n到期时间：${item.expires_at_text || '永久'}`;
    loadLicenses();
  } catch (e) {
    document.getElementById('createResult').textContent = e.message;
  }
}
async function createQuickLicense(days, licenseType) {
  document.getElementById('days').value = String(days);
  document.getElementById('licenseType').value = licenseType;
  await createLicense();
}
async function loadLicenses() {
  try {
    const params = new URLSearchParams({limit: '100'});
    const keyQuery = document.getElementById('keyQuery').value.trim();
    const machineCode = document.getElementById('machineQuery').value.trim();
    const dateField = document.getElementById('dateField').value;
    const dateFrom = document.getElementById('dateFrom').value;
    const dateTo = document.getElementById('dateTo').value;
    if (keyQuery) params.set('license_key', keyQuery);
    if (machineCode) params.set('machine_code', machineCode);
    if (dateField) params.set('date_field', dateField);
    if (dateFrom) params.set('date_from', dateFrom);
    if (dateTo) params.set('date_to', dateTo);
    const data = await api(`/api/admin/licenses?${params.toString()}`);
    document.getElementById('licenseRows').innerHTML = data.licenses.map(item => `
      <tr>
        <td>${item.id}</td>
        <td>
          <code id="license-key-${item.id}">${item.license_key_mask}</code>
          <button class="secondary inline" onclick="viewLicenseKey(${item.id})">查看</button>
          <button class="secondary inline" onclick="copyLicenseKey(${item.id})">复制</button>
        </td>
        <td>${statusText(item.status)}</td>
        <td>${item.license_type || ''}</td>
        <td>${item.product_code}</td>
        <td>${item.active_devices}/${item.max_devices}</td>
        <td>${formatMachineInfo(item)}</td>
        <td>${item.expires_at_text || '永久'}</td>
        <td>${item.note || ''}</td>
        <td>
          <button class="danger" onclick="revokeLicense(${item.id})" ${item.status !== 'active' ? 'disabled' : ''}>吊销</button>
          <button class="warn" onclick="deleteLicense(${item.id})" ${item.status !== 'revoked' ? 'disabled' : ''}>删除</button>
        </td>
      </tr>`).join('');
  } catch (e) {
    document.getElementById('licenseRows').innerHTML = `<tr><td colspan="10">${e.message}</td></tr>`;
  }
}
function clearLicenseSearch() {
  document.getElementById('keyQuery').value = '';
  document.getElementById('machineQuery').value = '';
  document.getElementById('dateField').value = 'created_at';
  document.getElementById('dateFrom').value = '';
  document.getElementById('dateTo').value = '';
  loadLicenses();
}
async function viewLicenseKey(id) {
  try {
    const data = await api(`/api/admin/licenses/full?license_id=${encodeURIComponent(id)}`);
    const target = document.getElementById(`license-key-${id}`);
    if (target) target.textContent = data.license_key || '';
  } catch (e) {
    alert(e.message);
  }
}
async function copyLicenseKey(id) {
  try {
    const data = await api(`/api/admin/licenses/full?license_id=${encodeURIComponent(id)}`);
    const target = document.getElementById(`license-key-${id}`);
    if (target) target.textContent = data.license_key || '';
    await copyText(data.license_key || '');
  } catch (e) {
    alert(e.message);
  }
}
async function revokeExpiredLicenses() {
  if (!confirm('确认将所有到期卡密的状态改成吊销？')) return;
  try {
    const data = await api('/api/admin/licenses/revoke-expired', {
      method: 'POST',
      body: JSON.stringify({})
    });
    alert(`已吊销 ${data.affected || 0} 个到期卡密`);
    loadLicenses();
  } catch (e) {
    alert(e.message);
  }
}
async function revokeLicense(id) {
  if (!confirm(`确认吊销 ID ${id} 的卡密？吊销后该卡密不能再通过联网授权。`)) return;
  try {
    await api('/api/admin/licenses/revoke', {
      method: 'POST',
      body: JSON.stringify({license_id: id, reason: '后台手动吊销'})
    });
    loadLicenses();
  } catch (e) {
    alert(e.message);
  }
}
async function deleteLicense(id) {
  if (!confirm(`确认删除 ID ${id} 的吊销卡密信息？删除后后台列表不再显示该记录。`)) return;
  try {
    await api('/api/admin/licenses/delete', {
      method: 'POST',
      body: JSON.stringify({license_id: id})
    });
    loadLicenses();
  } catch (e) {
    alert(e.message);
  }
}
</script>
</body>
</html>"""


class LicenseRequestHandler(BaseHTTPRequestHandler):
    server_version = "SeedanceLicenseServer/5.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    @property
    def store(self):
        return self.server.store

    @property
    def admin_token(self):
        return self.server.admin_token

    def client_ip(self):
        forwarded = self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
        return forwarded or self.client_address[0]

    def send_json(self, data, status=200):
        if isinstance(data, dict) and data.get("http_status"):
            status = int(data.pop("http_status"))
        raw = json_dumps(data)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def send_html(self, text, status=200):
        raw = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def require_admin(self):
        query = parse_qs(urlparse(self.path).query)
        provided = self.headers.get("X-Admin-Token") or (query.get("admin_token", [""])[0])
        if not self.admin_token or not hmac.compare_digest(str(provided), str(self.admin_token)):
            self.send_json(make_error("UNAUTHORIZED", "Admin token is invalid.", 401))
            return False
        return True

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self.send_json({"ok": True, "time": now_ts(), "time_text": iso_ts(now_ts())})
            return
        if parsed.path == ADMIN_PATH:
            self.send_html(ADMIN_HTML)
            return
        if parsed.path == "/api/admin/licenses":
            if not self.require_admin():
                return
            query = parse_qs(parsed.query)
            result = self.store.list_licenses(
                limit=query.get("limit", ["100"])[0],
                status=query.get("status", [""])[0],
                product_code=query.get("product_code", [""])[0],
                machine_code=query.get("machine_code", [""])[0],
                license_query=query.get("license_key", query.get("license_query", [""]))[0],
                date_field=query.get("date_field", [""])[0],
                date_from=query.get("date_from", [""])[0],
                date_to=query.get("date_to", [""])[0],
            )
            self.send_json({"ok": True, "licenses": result})
            return
        if parsed.path == "/api/admin/licenses/full":
            if not self.require_admin():
                return
            query = parse_qs(parsed.query)
            result = self.store.get_full_license_key(
                license_id=query.get("license_id", ["0"])[0],
                ip=self.client_ip(),
            )
            self.send_json(result)
            return
        self.send_json(make_error("NOT_FOUND", "Not found.", 404))

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            payload = read_json(self)
        except Exception as exc:
            self.send_json(make_error("BAD_JSON", f"Invalid JSON: {exc}", 400))
            return

        if parsed.path == "/api/admin/licenses/create":
            if not self.require_admin():
                return
            result = self.store.create_license(
                product_code=payload.get("product_code") or DEFAULT_PRODUCT_CODE,
                expires_days=payload.get("expires_days") or payload.get("days"),
                max_devices=payload.get("max_devices") or 1,
                note=payload.get("note") or "",
                machine_code=payload.get("machine_code") or payload.get("device_fingerprint") or "",
                license_type=payload.get("license_type") or payload.get("type") or "",
                ip=self.client_ip(),
            )
            self.send_json({"ok": True, "license": result})
            return

        if parsed.path == "/api/admin/licenses/revoke":
            if not self.require_admin():
                return
            result = self.store.revoke_license(
                license_key=payload.get("license_key") or "",
                license_id=payload.get("license_id"),
                reason=payload.get("reason") or "",
                ip=self.client_ip(),
            )
            self.send_json(result)
            return

        if parsed.path == "/api/admin/licenses/revoke-expired":
            if not self.require_admin():
                return
            result = self.store.revoke_expired_licenses(
                ip=self.client_ip(),
            )
            self.send_json(result)
            return

        if parsed.path == "/api/admin/licenses/delete":
            if not self.require_admin():
                return
            result = self.store.delete_revoked_license(
                license_id=payload.get("license_id") or 0,
                ip=self.client_ip(),
            )
            self.send_json(result)
            return

        if parsed.path == "/api/admin/licenses/unbind":
            if not self.require_admin():
                return
            result = self.store.unbind_device(
                license_key=payload.get("license_key") or "",
                device_fingerprint=payload.get("device_fingerprint") or "",
                device_hash=payload.get("device_hash") or "",
                ip=self.client_ip(),
            )
            self.send_json(result)
            return

        if parsed.path in ("/api/client/activate", "/api/client/validate"):
            result = self.store.authorize(
                license_key=payload.get("license_key") or "",
                device_fingerprint=payload.get("device_fingerprint") or "",
                machine_code=payload.get("machine_code") or "",
                client_version=payload.get("client_version") or "",
                product_code=payload.get("product_code") or DEFAULT_PRODUCT_CODE,
                ip=self.client_ip(),
                action="license.activate" if parsed.path.endswith("activate") else "license.validate",
            )
            result = sign_client_response(result, parsed.path)
            self.send_json(result)
            return

        if parsed.path == "/api/client/heartbeat":
            result = self.store.heartbeat(
                session_token=payload.get("session_token") or "",
                device_fingerprint=payload.get("device_fingerprint") or "",
                ip=self.client_ip(),
            )
            result = sign_client_response(result, parsed.path)
            self.send_json(result)
            return

        self.send_json(make_error("NOT_FOUND", "Not found.", 404))


def run_server(host, port, db_path, admin_token):
    store = LicenseStore(db_path)
    server = ThreadingHTTPServer((host, int(port)), LicenseRequestHandler)
    server.store = store
    server.admin_token = admin_token
    print(f"License server listening on http://{host}:{port}")
    print(f"Admin page: http://{host}:{port}{ADMIN_PATH}")
    print(f"Database: {Path(db_path).resolve()}")
    if admin_token == "dev-admin-token":
        print("WARNING: using default admin token. Set LICENSE_ADMIN_TOKEN in production.")
    server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description="Seedance online license server")
    parser.add_argument("--host", default=os.getenv("LICENSE_SERVER_HOST", DEFAULT_HOST))
    parser.add_argument("--port", type=int, default=int(os.getenv("LICENSE_SERVER_PORT", DEFAULT_PORT)))
    parser.add_argument("--db", default=os.getenv("LICENSE_SERVER_DB", str(DEFAULT_DB_PATH)))
    parser.add_argument("--admin-token", default=os.getenv("LICENSE_ADMIN_TOKEN", DEFAULT_ADMIN_TOKEN))
    args = parser.parse_args()
    run_server(args.host, args.port, args.db, args.admin_token)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
