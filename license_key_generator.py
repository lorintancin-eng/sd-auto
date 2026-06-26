# -*- coding: utf-8 -*-
"""License key utilities based on a composite machine code."""

import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import uuid
from functools import lru_cache

LICENSE_KEY_PREFIX = "SEED20"
LICENSE_KEY_BODY_LENGTH = 20
LICENSE_SECRET = "Seedance2.0|MACHINE-CODE-LICENSE|2026|Dreamina-USA"
MACHINE_CODE_LENGTH = 32

INVALID_MACHINE_VALUES = {
    "",
    "0",
    "NONE",
    "UNKNOWN",
    "NOTAPPLICABLE",
    "NOTAVAILABLE",
    "DEFAULTSTRING",
    "SYSTEMSERIALNUMBER",
    "TOBEFILLEDBYOEM",
    "OEMSYSTEM",
    "OEMSERIAL",
}


def decode_subprocess_output(raw_output):
    """Decode subprocess output across common Windows encodings."""
    if isinstance(raw_output, str):
        return raw_output

    for encoding in ("utf-8", "gbk", "cp936", "latin-1"):
        try:
            return raw_output.decode(encoding)
        except Exception:
            continue
    return raw_output.decode("utf-8", errors="ignore")


def _normalize_hardware_value(value):
    """Normalize a hardware identifier and drop obvious placeholders."""
    normalized = re.sub(r"[^0-9A-Za-z]", "", str(value or "")).upper()
    if not normalized:
        return ""
    if normalized in INVALID_MACHINE_VALUES:
        return ""
    if re.fullmatch(r"0{6,}", normalized):
        return ""
    if re.fullmatch(r"F{6,}", normalized):
        return ""
    return normalized


def _run_powershell_json(script, timeout=20):
    """Run a PowerShell script and parse its JSON output."""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=False,
            timeout=timeout,
        )
    except Exception:
        return {}

    stdout_text = decode_subprocess_output(result.stdout or b"").strip()
    if result.returncode != 0 or not stdout_text:
        return {}

    try:
        data = json.loads(stdout_text)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


@lru_cache(maxsize=1)
def get_machine_code_components():
    """Collect relatively stable Windows hardware identifiers."""
    components = {}

    if os.name == "nt":
        script = r"""
$result = [ordered]@{}
try {
    $result.machine_guid = (Get-ItemPropertyValue -Path 'Registry::HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Cryptography' -Name 'MachineGuid' -ErrorAction Stop)
} catch {}
try {
    $result.system_uuid = (Get-CimInstance Win32_ComputerSystemProduct -ErrorAction Stop | Select-Object -ExpandProperty UUID)
} catch {}
try {
    $result.product_identifying_number = (Get-CimInstance Win32_ComputerSystemProduct -ErrorAction Stop | Select-Object -ExpandProperty IdentifyingNumber)
} catch {}
try {
    $result.baseboard_serial = (Get-CimInstance Win32_BaseBoard -ErrorAction Stop | Select-Object -ExpandProperty SerialNumber)
} catch {}
try {
    $result.bios_serial = (Get-CimInstance Win32_BIOS -ErrorAction Stop | Select-Object -ExpandProperty SerialNumber)
} catch {}
try {
    $result.cpu_id = (Get-CimInstance Win32_Processor -ErrorAction Stop | Select-Object -First 1 -ExpandProperty ProcessorId)
} catch {}
$result | ConvertTo-Json -Compress
"""
        raw_components = _run_powershell_json(script)
        for key, value in raw_components.items():
            normalized = _normalize_hardware_value(value)
            if normalized:
                components[key] = normalized

    if not components:
        fallback = _normalize_hardware_value(f"{uuid.getnode():012X}")
        if fallback:
            components["uuid_node"] = fallback

    return components


def normalize_machine_code(machine_code):
    """Normalize a machine code to a fixed-length uppercase hex string."""
    normalized = re.sub(r"[^0-9A-Fa-f]", "", str(machine_code or "")).upper()
    if len(normalized) != MACHINE_CODE_LENGTH:
        return ""
    return normalized


def format_machine_code(machine_code):
    """Format a machine code as XXXX-XXXX-XXXX-XXXX blocks."""
    normalized = normalize_machine_code(machine_code)
    if not normalized:
        return ""
    return "-".join(normalized[i:i + 8] for i in range(0, MACHINE_CODE_LENGTH, 8))


@lru_cache(maxsize=1)
def get_machine_code_record():
    """Return the current device composite machine code and its sources."""
    components = get_machine_code_components()
    if not components:
        return None

    payload = "|".join(f"{key}={components[key]}" for key in sorted(components))
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest().upper()
    machine_code = digest[:MACHINE_CODE_LENGTH]
    return {
        "machine_code": machine_code,
        "formatted_machine_code": format_machine_code(machine_code),
        "components": components,
        "component_count": len(components),
        "source_keys": list(sorted(components.keys())),
    }


def normalize_license_key(license_key):
    """Normalize a license key to uppercase letters and digits only."""
    return re.sub(r"[^A-Z0-9]", "", str(license_key or "").upper())


def format_license_key(license_key):
    """Format a license key into grouped display text."""
    normalized = normalize_license_key(license_key)
    prefix = normalize_license_key(LICENSE_KEY_PREFIX)
    if not normalized.startswith(prefix):
        return normalized

    body = normalized[len(prefix):]
    groups = [body[i:i + 5] for i in range(0, len(body), 5) if body[i:i + 5]]
    return f"{prefix}-" + "-".join(groups) if groups else prefix


def generate_license_key_for_machine_code(machine_code):
    """Generate a unique license key for a composite machine code."""
    normalized_machine_code = normalize_machine_code(machine_code)
    if not normalized_machine_code:
        raise ValueError("无效的复合机器码")

    payload = f"{LICENSE_KEY_PREFIX}|{normalized_machine_code}".encode("utf-8")
    digest = hmac.new(LICENSE_SECRET.encode("utf-8"), payload, hashlib.sha256).digest()
    encoded = base64.b32encode(digest).decode("ascii").rstrip("=")
    body = encoded[:LICENSE_KEY_BODY_LENGTH]
    return format_license_key(f"{LICENSE_KEY_PREFIX}{body}")


def is_license_key_valid_for_machine_code(machine_code, license_key):
    """Validate whether a license key matches a composite machine code."""
    normalized_machine_code = normalize_machine_code(machine_code)
    normalized_key = normalize_license_key(license_key)
    if not normalized_machine_code or not normalized_key:
        return False

    expected_key = normalize_license_key(generate_license_key_for_machine_code(normalized_machine_code))
    return hmac.compare_digest(expected_key, normalized_key)


def get_primary_mac_record():
    """Compatibility wrapper returning the current machine code record."""
    record = get_machine_code_record()
    if not record:
        return None
    return {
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


def get_mac_records():
    """Compatibility wrapper returning a single composite machine code item."""
    record = get_primary_mac_record()
    return [record] if record else []


def normalize_mac_address(value):
    """Compatibility wrapper for legacy imports."""
    return normalize_machine_code(value)


def format_mac_address(value):
    """Compatibility wrapper for legacy imports."""
    return format_machine_code(value)


def generate_license_key_for_mac(value):
    """Compatibility wrapper for legacy imports."""
    return generate_license_key_for_machine_code(value)


def is_license_key_valid_for_mac(value, license_key):
    """Compatibility wrapper for legacy imports."""
    return is_license_key_valid_for_machine_code(value, license_key)


def print_machine_code_record(record):
    """Print the current machine code and contributing components."""
    print("=" * 60)
    print("当前设备复合机器码")
    print("=" * 60)
    print(f"机器码: {record['formatted_machine_code']}")
    print(f"组成字段数量: {record['component_count']}")
    print("组成字段:")
    for key in record["source_keys"]:
        print(f"- {key}: {record['components'][key]}")
    print("=" * 60)


def print_generated_key(machine_code):
    """Print a generated license key for a machine code."""
    formatted_machine_code = format_machine_code(machine_code)
    license_key = generate_license_key_for_machine_code(machine_code)
    print("=" * 60)
    print("卡密生成结果")
    print("=" * 60)
    print(f"绑定机器码: {formatted_machine_code}")
    print(f"唯一密钥: {license_key}")
    print("=" * 60)


def main():
    parser = argparse.ArgumentParser(description="卡密生成器（复合机器码版）")
    parser.add_argument("--machine-code", "--mac", dest="machine_code", type=str, default=None, help="为指定复合机器码直接生成卡密")
    parser.add_argument("--show-machine-code", "--show-mac", "--show-macs", dest="show_machine_code", action="store_true", help="仅显示当前设备复合机器码后退出")
    parser.add_argument("--validate-key", type=str, default=None, help="校验指定卡密是否匹配复合机器码")
    args = parser.parse_args()

    current_record = get_machine_code_record()
    if not current_record and not args.machine_code:
        print("× 未能获取当前设备复合机器码")
        return 1

    if args.show_machine_code:
        if not current_record:
            print("× 未能获取当前设备复合机器码")
            return 1
        print_machine_code_record(current_record)
        return 0

    if args.machine_code:
        try:
            machine_code = format_machine_code(args.machine_code)
            if args.validate_key:
                print("=" * 60)
                print("卡密校验结果")
                print("=" * 60)
                print(f"绑定机器码: {machine_code}")
                print(f"输入卡密: {format_license_key(args.validate_key)}")
                print(
                    "校验结果: {}".format(
                        "有效" if is_license_key_valid_for_machine_code(args.machine_code, args.validate_key) else "无效"
                    )
                )
                print("=" * 60)
                return 0

            print_generated_key(args.machine_code)
            return 0
        except Exception as exc:
            print(f"× 生成或校验失败: {exc}")
            return 1

    print_machine_code_record(current_record)
    print_generated_key(current_record["machine_code"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
