#!/usr/bin/env python3
"""Send or store a Telegram job alert with action buttons and lookup metadata."""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from telegram_delivery import send_telegram

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("CAREER_OPS_DATA_DIR", ROOT / "data"))
TARGET = os.environ.get("CAREER_OPS_TELEGRAM_TARGET", "")
REGISTRY_PATH = DATA_DIR / "job-notification-registry.jsonl"
SENT_LOG_PATH = DATA_DIR / "job-email-sent.jsonl"
BOARD_HOSTS = {
    "ashbyhq.com",
    "boards-api.greenhouse.io",
    "boards.eu.greenhouse.io",
    "boards.greenhouse.io",
    "economictimes.indiatimes.com",
    "greenhouse.io",
    "indeed.com",
    "job-boards.eu.greenhouse.io",
    "job-boards.greenhouse.io",
    "jobs.lever.co",
    "lever.co",
    "wellfound.com",
    "www.wellfound.com",
    "yourstory.com",
}
BLOCKED_HOST_SUFFIXES = (
    "linkedin.com",
    "linkedin.cn",
    "lnkd.in",
)


def parse_args():
    parser = argparse.ArgumentParser(description="Send job alert to Telegram and store metadata")
    parser.add_argument("--meta", required=True, help="Path to JSON metadata file")
    parser.add_argument("--dry-run", action="store_true", help="Print payload without sending")
    parser.add_argument(
        "--store-only",
        action="store_true",
        help="Persist lookup metadata without sending an individual Telegram alert",
    )
    return parser.parse_args()


def load_meta(path: Path) -> dict:
    data = json.loads(path.read_text())
    data.setdefault("job_id", "")
    data.setdefault("company", "")
    data.setdefault("title", "")
    data.setdefault("location", "")
    data.setdefault("url", "")
    data.setdefault("reason", "")
    data.setdefault("jd", "")
    data.setdefault("domain", "")
    data.setdefault("recruiters", [])
    data.setdefault("generic", [])
    return data


def dedupe(seq):
    out = []
    seen = set()
    for item in seq:
        value = (item or "").strip()
        key = value.lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(value)
    return out


def load_registry():
    if not REGISTRY_PATH.exists():
        return []
    entries = []
    for line in REGISTRY_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def normalize_email(value: str) -> str:
    return (value or "").strip().lower()


def load_sent_emails():
    sent = set()
    if not SENT_LOG_PATH.exists():
        return sent
    for line in SENT_LOG_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not str(entry.get("status", "")).lower().startswith("sent"):
            continue
        email = normalize_email(entry.get("email", ""))
        if email:
            sent.add(email)
    return sent


def load_notified_emails():
    notified = set()
    for entry in load_registry():
        for email in entry.get("all_emails", []):
            normalized = normalize_email(email)
            if normalized:
                notified.add(normalized)
        for email in entry.get("generic", []):
            normalized = normalize_email(email)
            if normalized:
                notified.add(normalized)
        for recruiter in entry.get("recruiters", []):
            for email in recruiter.get("emails", []):
                normalized = normalize_email(email)
                if normalized:
                    notified.add(normalized)
    return notified


def normalize_token(value: str) -> str:
    return "".join(ch.lower() for ch in (value or "") if ch.isalnum())


def extract_host(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    candidate = text if "://" in text else f"https://{text}"
    parsed = urlparse(candidate)
    host = parsed.netloc or parsed.path.split("/")[0]
    host = host.lower().split("@")[-1].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def is_blocked_host(value: str) -> bool:
    host = extract_host(value)
    if not host:
        return False
    return any(host == suffix or host.endswith(f".{suffix}") for suffix in BLOCKED_HOST_SUFFIXES)


def canonicalize_url(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    parsed = urlparse(text if "://" in text else f"https://{text}")
    host = extract_host(parsed.netloc or text)
    path = re.sub(r"/+", "/", (parsed.path or "").strip())
    if path and path != "/":
        path = path.rstrip("/")
    elif path == "/":
        path = ""
    return f"{host}{path}"


def normalize_domain(meta: dict) -> str:
    domain = extract_host(meta.get("domain", ""))
    if domain:
        return domain
    host = extract_host(meta.get("url", ""))
    if host and host not in BOARD_HOSTS:
        return host
    return ""


def validate_meta(meta: dict):
    blocked_fields = [field for field in ("url", "domain") if is_blocked_host(meta.get(field, ""))]
    if blocked_fields:
        joined = ", ".join(blocked_fields)
        raise SystemExit(f"ERROR: LinkedIn-owned sources are blocked for job alerts ({joined}).")


def build_identity(meta: dict) -> dict:
    company = normalize_token(meta.get("company", ""))
    title = normalize_token(meta.get("title", ""))
    domain = normalize_domain(meta)
    return {
        "job_id": normalize_token(meta.get("job_id", "")),
        "url": canonicalize_url(meta.get("url", "")),
        "company": company,
        "title": title,
        "domain": domain,
        "company_title": f"{company}::{title}" if company and title else "",
        "domain_title": f"{domain}::{title}" if domain and title else "",
    }


def find_duplicate(meta: dict):
    incoming = build_identity(meta)
    if not any(incoming.values()):
        return None

    checks = (
        ("job_id", "job_id"),
        ("url", "url"),
        ("domain_title", "same domain + title"),
        ("company_title", "same company + title"),
        ("domain", "same company domain"),
        ("company", "same company"),
    )

    for entry in load_registry():
        existing = build_identity(entry)
        for key, label in checks:
            if incoming[key] and incoming[key] == existing[key]:
                return {
                    "matchType": label,
                    "matchedJobId": entry.get("job_id", ""),
                    "matchedMessageId": str(entry.get("telegram_message_id", "")),
                    "matchedCompany": entry.get("company", ""),
                    "matchedTitle": entry.get("title", ""),
                }
    return None


def filter_contact_emails(meta: dict) -> dict:
    blocked_emails = load_sent_emails() | load_notified_emails()
    if not blocked_emails:
        return meta

    filtered = dict(meta)
    recruiters = []
    removed = []

    for recruiter in meta.get("recruiters", []):
        emails = []
        for email in dedupe(recruiter.get("emails", [])):
            if normalize_email(email) in blocked_emails:
                removed.append(email)
                continue
            emails.append(email)
        if emails:
            recruiter_copy = dict(recruiter)
            recruiter_copy["emails"] = emails
            recruiters.append(recruiter_copy)

    generic = []
    for email in dedupe(meta.get("generic", [])):
        if normalize_email(email) in blocked_emails:
            removed.append(email)
            continue
        generic.append(email)

    filtered["recruiters"] = recruiters
    filtered["generic"] = generic
    filtered["skipped_sent_emails"] = dedupe(removed)
    return filtered


def build_message(meta: dict) -> str:
    lines = [
        f"🆕 *{meta['company']}* — {meta['title']}",
        f"🆔 `{meta['job_id']}`",
        f"📍 {meta['location']}",
        f"🔗 {meta['url']}",
        f"✅ APPLY — {meta['reason']}",
        "",
        f"📄 {meta['jd'] or 'No description available.'}",
        "",
        f"📧 Contacts ({meta['domain']})",
    ]

    has_contacts = False
    for idx, recruiter in enumerate(meta["recruiters"], start=1):
        emails = dedupe(recruiter.get("emails", []))
        if not emails:
            continue
        has_contacts = True
        lines.append(f"{idx}. *{recruiter.get('name', 'Unknown')}* — `{', '.join(emails[:10])}`")

    generic = dedupe(meta.get("generic", []))
    if generic:
        has_contacts = True
        lines.append(f"Generic: `{', '.join(generic[:24])}`")
    if not has_contacts:
        lines.append("No unsent contact emails remaining.")
    return "\n".join(lines)


def build_buttons(job_id: str) -> str:
    rows = [
        [{"text": "Preview exact email", "callback_data": f"jobpreview:{job_id}"}],
        [{"text": "Send this company", "callback_data": f"jobsend:{job_id}"}],
        [{"text": "Show all emails", "callback_data": f"jobemails:{job_id}"}],
    ]
    return json.dumps(rows, separators=(",", ":"))


def append_registry(meta: dict, message_id: str, notification_mode: str = "telegram"):
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    identity = build_identity(meta)
    entry = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "job_id": meta["job_id"],
        "telegram_message_id": message_id,
        "notification_mode": notification_mode,
        "company": meta["company"],
        "title": meta["title"],
        "location": meta["location"],
        "url": meta["url"],
        "reason": meta["reason"],
        "jd": meta["jd"],
        "domain": meta["domain"],
        "canonical_url": identity["url"],
        "company_key": identity["company"],
        "domain_key": identity["domain"],
        "recruiters": meta["recruiters"],
        "generic": meta["generic"],
        "excluded_sent_emails": meta.get("skipped_sent_emails", []),
        "all_emails": dedupe(
            [email for recruiter in meta["recruiters"] for email in recruiter.get("emails", [])]
            + meta.get("generic", [])
        ),
    }
    with REGISTRY_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def main():
    args = parse_args()
    meta = load_meta(Path(args.meta))
    validate_meta(meta)
    meta = filter_contact_emails(meta)
    duplicate = find_duplicate(meta)
    if duplicate:
        print(
            json.dumps(
                {
                    "ok": True,
                    "duplicate": True,
                    "jobId": meta["job_id"],
                    **duplicate,
                }
            )
        )
        return 0

    message = build_message(meta)
    buttons = json.loads(build_buttons(meta["job_id"]))
    payload = {
        "message": message,
        "buttons": buttons,
        "storeOnly": args.store_only,
    }
    if args.dry_run:
        print(json.dumps(payload, indent=2))
        return 0

    if args.store_only:
        append_registry(meta, "", notification_mode="batch_only")
        print(
            json.dumps(
                {
                    "ok": True,
                    "storedOnly": True,
                    "jobId": meta["job_id"],
                }
            )
        )
        return 0

    delivery = send_telegram(
        kind="job",
        key=meta["job_id"],
        target=TARGET,
        message=message,
        buttons=buttons,
        metadata={
            "job_id": meta["job_id"],
            "company": meta["company"],
            "title": meta["title"],
            "url": meta["url"],
        },
    )
    if not delivery.get("ok"):
        sys.stderr.write(json.dumps(delivery) + "\n")
        return 75

    message_id = delivery.get("messageId", "")
    append_registry(meta, message_id)
    print(
        json.dumps(
            {
                "ok": True,
                "messageId": message_id,
                "jobId": meta["job_id"],
                "deliveryId": delivery.get("deliveryId", ""),
                "alreadySent": delivery.get("alreadySent", False),
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
