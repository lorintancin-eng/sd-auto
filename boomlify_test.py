import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request


BASE_URL = "https://v1.boomlify.com"
DEFAULT_TIMEOUT_SECONDS = 120
DEFAULT_POLL_INTERVAL_SECONDS = 2
DEFAULT_TIME_VALUE = "1day"
OTP_PATTERNS = [
    r"verification\s+code\s*[:：]?\s*([A-Z0-9]{4,10})",
    r"code\s+is\s*[:：]?\s*([A-Z0-9]{4,10})",
    r"your\s+code\s*[:：]?\s*([A-Z0-9]{4,10})",
    r"otp\s*[:：]?\s*([A-Z0-9]{4,10})",
    r"验证码\s*[:：]?\s*([A-Z0-9]{4,10})",
    r"\b([A-Z0-9]{6})\b",
    r"\b(\d{4,8})\b",
]


def api_request(method, path, api_key, params=None, payload=None):
    url = f"{BASE_URL}{path}"
    if params:
        query_string = urllib.parse.urlencode(params)
        url = f"{url}?{query_string}"

    body = None
    headers = {
        "X-API-Key": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=30) as response:
        content = response.read().decode("utf-8", errors="replace")
        if not content.strip():
            return {}
        return json.loads(content)


def find_first_value(obj, preferred_keys):
    if isinstance(obj, dict):
        for key in preferred_keys:
            value = obj.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        for value in obj.values():
            result = find_first_value(value, preferred_keys)
            if result:
                return result
    elif isinstance(obj, list):
        for item in obj:
            result = find_first_value(item, preferred_keys)
            if result:
                return result
    return None


def extract_email_identity(create_payload):
    email_value = find_first_value(
        create_payload,
        ["email", "email_address", "address", "mail", "username"],
    )
    id_value = find_first_value(
        create_payload,
        ["id", "_id", "email_id", "mail_id"],
    )
    return id_value, email_value


def normalize_messages(messages_payload):
    if isinstance(messages_payload, list):
        return messages_payload
    if isinstance(messages_payload, dict):
        for key in ("messages", "data", "items", "results"):
            value = messages_payload.get(key)
            if isinstance(value, list):
                return value
        if any(key in messages_payload for key in ("subject", "from", "body", "html", "text")):
            return [messages_payload]
    return []


def collect_text_fragments(obj):
    fragments = []
    if isinstance(obj, str):
        if obj.strip():
            fragments.append(obj)
    elif isinstance(obj, dict):
        for value in obj.values():
            fragments.extend(collect_text_fragments(value))
    elif isinstance(obj, list):
        for item in obj:
            fragments.extend(collect_text_fragments(item))
    return fragments


def extract_verification_code(message_obj, custom_regex=None):
    text_fragments = collect_text_fragments(message_obj)
    if not text_fragments:
        return None

    combined_text = "\n".join(text_fragments)
    patterns = [custom_regex] if custom_regex else OTP_PATTERNS

    for pattern in patterns:
        match = re.search(pattern, combined_text, flags=re.IGNORECASE)
        if match:
            code = match.group(1).strip()
            return code.upper()
    return None


def build_message_fingerprint(message_obj):
    if isinstance(message_obj, dict):
        preferred = []
        for key in ("id", "_id", "message_id", "subject", "created_at", "date"):
            value = message_obj.get(key)
            if value:
                preferred.append(str(value))
        if preferred:
            return "|".join(preferred)
    return json.dumps(message_obj, ensure_ascii=False, sort_keys=True)


def poll_for_code(api_key, email_id, timeout_seconds, poll_interval_seconds, custom_regex=None):
    deadline = time.time() + timeout_seconds
    seen_fingerprints = set()

    while time.time() < deadline:
        payload = api_request("GET", f"/api/v1/emails/{email_id}/messages", api_key)
        messages = normalize_messages(payload)
        print(f"[poll] messages={len(messages)}")

        for message in messages:
            fingerprint = build_message_fingerprint(message)
            if fingerprint in seen_fingerprints:
                continue
            seen_fingerprints.add(fingerprint)

            sender = None
            subject = None
            if isinstance(message, dict):
                sender = message.get("from") or message.get("sender")
                subject = message.get("subject")

            if sender:
                print(f"[mail] from={sender}")
            if subject:
                print(f"[mail] subject={subject}")

            code = extract_verification_code(message, custom_regex=custom_regex)
            if code:
                return code, message

        time.sleep(poll_interval_seconds)

    return None, None


def main():
    parser = argparse.ArgumentParser(description="Boomlify minimal temp mail test script")
    parser.add_argument("--api-key", default=os.environ.get("BOOMLIFY_API_KEY"), help="Boomlify API key")
    parser.add_argument("--time", default=DEFAULT_TIME_VALUE, choices=["10min", "1hour", "1day", "permanent"])
    parser.add_argument("--domain", default=None, help="Verified custom domain")
    parser.add_argument("--timeout-seconds", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--poll-interval", type=int, default=DEFAULT_POLL_INTERVAL_SECONDS)
    parser.add_argument("--otp-regex", default=None, help="Custom regex with one capture group")
    parser.add_argument("--keep-email", action="store_true", help="Do not delete the email after test")
    args = parser.parse_args()

    if not args.api_key:
        print("FAIL: missing Boomlify API key. Use --api-key or BOOMLIFY_API_KEY.")
        return 2

    create_params = {"time": args.time}
    if args.domain:
        create_params["domain"] = args.domain

    try:
        create_payload = api_request("POST", "/api/v1/emails/create", args.api_key, params=create_params)
    except Exception as exc:
        print(f"FAIL: create email request failed: {exc}")
        return 1

    print("[create] payload=")
    print(json.dumps(create_payload, ensure_ascii=False, indent=2))

    email_id, email_address = extract_email_identity(create_payload)
    if not email_id or not email_address:
        print("FAIL: unable to parse email id or email address from create response")
        return 1

    print(f"EMAIL_ID={email_id}")
    print(f"EMAIL={email_address}")
    print(f"STATUS=WAITING_FOR_CODE timeout={args.timeout_seconds}s interval={args.poll_interval}s")

    try:
        code, matched_message = poll_for_code(
            args.api_key,
            email_id,
            timeout_seconds=args.timeout_seconds,
            poll_interval_seconds=args.poll_interval,
            custom_regex=args.otp_regex,
        )
    except Exception as exc:
        print(f"FAIL: polling inbox failed: {exc}")
        return 1
    finally:
        if not args.keep_email:
            try:
                api_request("DELETE", f"/api/v1/emails/{email_id}", args.api_key)
                print("CLEANUP=DELETED")
            except Exception as exc:
                print(f"CLEANUP=FAILED {exc}")

    if not code:
        print("RESULT=FAIL")
        print("REASON=verification code not found before timeout")
        return 1

    print("RESULT=SUCCESS")
    print(f"CODE={code}")
    print("MATCHED_MESSAGE=")
    print(json.dumps(matched_message, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
