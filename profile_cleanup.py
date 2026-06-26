# -*- coding: utf-8 -*-
"""Cleanup helpers for detached browser profile directories."""

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path


DEFAULT_PROFILE_MAX_AGE_SECONDS = 12 * 60 * 60
BROWSER_PROCESS_NAMES = ("chrome.exe", "chromium.exe", "msedge.exe")


def _normalize_path(path_value):
    try:
        return os.path.normcase(os.path.abspath(str(Path(path_value).expanduser())))
    except Exception:
        return os.path.normcase(os.path.abspath(str(path_value)))


def _extract_user_data_dir(command_line):
    if not command_line:
        return None

    match = re.search(
        r'--user-data-dir(?:=|\s+)(?:"([^"]+)"|([^\s"]+))',
        command_line,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    value = (match.group(1) or match.group(2) or "").strip().strip('"')
    return value or None


def _query_browser_process_rows(timeout_seconds=6):
    process_names = ",".join(f"'{name}'" for name in BROWSER_PROCESS_NAMES)
    command = (
        f"$names=@({process_names}); "
        "Get-CimInstance Win32_Process | "
        "Where-Object { $names -contains $_.Name } | "
        "Select-Object -Property Name,CommandLine | "
        "ConvertTo-Json -Compress"
    )
    try:
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                command,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=timeout_seconds,
        )
    except Exception as exc:
        return None, str(exc)

    if completed.returncode != 0:
        return None, (completed.stderr or completed.stdout or "").strip()

    payload = (completed.stdout or "").strip()
    if not payload:
        return [], ""

    try:
        parsed = json.loads(payload)
    except Exception as exc:
        return None, str(exc)

    if isinstance(parsed, dict):
        return [parsed], ""
    if isinstance(parsed, list):
        return parsed, ""
    return [], ""


def get_running_browser_user_data_dirs():
    rows, error = _query_browser_process_rows()
    if rows is None:
        return None, error

    user_data_dirs = set()
    unknown_command_line_count = 0
    for row in rows:
        command_line = ""
        if isinstance(row, dict):
            command_line = row.get("CommandLine") or ""
        if not command_line:
            unknown_command_line_count += 1
            continue

        user_data_dir = _extract_user_data_dir(command_line)
        if user_data_dir:
            user_data_dirs.add(_normalize_path(user_data_dir))

    return user_data_dirs, "" if unknown_command_line_count == 0 else f"{unknown_command_line_count} browser command lines unavailable"


def cleanup_stale_profile_dirs(profile_base_dir, max_age_seconds=DEFAULT_PROFILE_MAX_AGE_SECONDS, logger=None):
    """Delete old profile dirs that are not referenced by a running browser process."""
    stats = {
        "base_dir": str(profile_base_dir),
        "scanned": 0,
        "deleted": 0,
        "skipped_recent": 0,
        "skipped_in_use": 0,
        "skipped_unsafe": 0,
        "failed": 0,
        "process_scan_failed": False,
        "process_scan_warning": "",
        "errors": [],
    }

    base_dir = Path(profile_base_dir)
    if not base_dir.exists():
        return stats
    if not base_dir.is_dir():
        stats["skipped_unsafe"] += 1
        return stats

    in_use_dirs, process_warning = get_running_browser_user_data_dirs()
    if in_use_dirs is None:
        stats["process_scan_failed"] = True
        stats["process_scan_warning"] = process_warning or "browser process scan failed"
        _log(logger, "warning", f"skip profile cleanup because browser process scan failed: {stats['process_scan_warning']}")
        return stats
    stats["process_scan_warning"] = process_warning

    now = time.time()
    cutoff = now - max_age_seconds
    try:
        base_resolved = base_dir.resolve(strict=False)
    except Exception:
        base_resolved = base_dir.absolute()

    for profile_dir in base_dir.iterdir():
        if not profile_dir.is_dir():
            continue

        stats["scanned"] += 1
        try:
            profile_resolved = profile_dir.resolve(strict=False)
            profile_resolved.relative_to(base_resolved)
        except Exception:
            stats["skipped_unsafe"] += 1
            continue

        try:
            modified_at = profile_dir.stat().st_mtime
        except Exception as exc:
            stats["failed"] += 1
            stats["errors"].append(f"{profile_dir}: stat failed: {exc}")
            continue

        if modified_at >= cutoff:
            stats["skipped_recent"] += 1
            continue

        if _normalize_path(profile_resolved) in in_use_dirs:
            stats["skipped_in_use"] += 1
            continue

        try:
            shutil.rmtree(profile_dir)
            stats["deleted"] += 1
        except Exception as exc:
            stats["failed"] += 1
            stats["errors"].append(f"{profile_dir}: delete failed: {exc}")

    _log(
        logger,
        "info",
        "profile cleanup: scanned={scanned}, deleted={deleted}, "
        "recent={skipped_recent}, in_use={skipped_in_use}, failed={failed}".format(**stats),
    )
    return stats


def _log(logger, level, message):
    if logger is None:
        return
    try:
        getattr(logger, level)(message)
    except Exception:
        pass
