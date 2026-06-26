# -*- coding: utf-8 -*-
"""Machine-code collection helpers without license-generation secrets."""

import hashlib
import json
import os
import re
import subprocess
import uuid
from functools import lru_cache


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
    normalized = re.sub(r"[^0-9A-Fa-f]", "", str(machine_code or "")).upper()
    if len(normalized) != MACHINE_CODE_LENGTH:
        return ""
    return normalized


def format_machine_code(machine_code):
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


def get_primary_mac_record():
    """Compatibility wrapper returning the current machine-code record."""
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
