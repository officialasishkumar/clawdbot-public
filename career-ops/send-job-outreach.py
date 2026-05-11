#!/usr/bin/env python3
"""Preview or send the exact outreach email for a stored job notification."""

import argparse
import json
import os
import smtplib
from datetime import datetime, timezone
from email.mime.text import MIMEText
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("CAREER_OPS_DATA_DIR", ROOT / "data"))
REGISTRY_PATH = DATA_DIR / "job-notification-registry.jsonl"
SENT_LOG_PATH = DATA_DIR / "job-email-sent.jsonl"
EMAIL_TEMPLATE_PATH = Path(os.environ.get("CAREER_OPS_EMAIL_TEMPLATE", ROOT / "email.txt"))
ENV_FILE = Path(os.environ.get("CAREER_OPS_MAILER_ENV", ROOT / ".env"))
BLOCKED_HOST_SUFFIXES = (
    "linkedin.com",
    "linkedin.cn",
    "lnkd.in",
)


def parse_args():
    parser = argparse.ArgumentParser(description="Preview or send the stored outreach email")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--job-id")
    group.add_argument("--telegram-message-id")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def load_env():
    if not ENV_FILE.exists():
        return
    for line in ENV_FILE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        os.environ.setdefault(key.strip(), val.strip())


def load_registry():
    if not REGISTRY_PATH.exists():
        return []
    entries = []
    for line in REGISTRY_PATH.read_text().splitlines():
        line = line.strip()
        if not line:
            continue
        entries.append(json.loads(line))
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


def resolve_entry(args):
    entries = load_registry()
    if args.job_id:
        matches = [entry for entry in entries if entry.get("job_id") == args.job_id]
    else:
        matches = [entry for entry in entries if str(entry.get("telegram_message_id", "")) == args.telegram_message_id]
    if not matches:
        raise SystemExit("ERROR: job notification not found in registry")
    return matches[-1]


def load_template():
    content = EMAIL_TEMPLATE_PATH.read_text()
    lines = content.splitlines()
    if not lines or not lines[0].startswith("Subject:"):
        raise SystemExit("ERROR: email.txt must start with 'Subject:'")
    subject = lines[0].replace("Subject:", "", 1).strip()
    body = "\n".join(content.splitlines()[1:]).lstrip("\n")
    return subject, body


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


def extract_host(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return ""
    parsed = urlparse(text if "://" in text else f"https://{text}")
    host = (parsed.netloc or parsed.path.split("/")[0]).lower().split("@")[-1].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def is_blocked_host(value: str) -> bool:
    host = extract_host(value)
    if not host:
        return False
    return any(host == suffix or host.endswith(f".{suffix}") for suffix in BLOCKED_HOST_SUFFIXES)


def validate_entry(entry: dict):
    blocked_fields = [field for field in ("url", "domain") if is_blocked_host(entry.get(field, ""))]
    if blocked_fields:
        joined = ", ".join(blocked_fields)
        raise SystemExit(f"ERROR: LinkedIn-owned sources are blocked for outreach ({joined}).")


def log_sent(job_id: str, email: str, subject: str, status: str):
    SENT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "job_id": job_id,
        "email": normalize_email(email),
        "subject": subject,
        "status": status,
    }
    with SENT_LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def send_email(from_addr: str, password: str, to_addr: str, subject: str, body: str):
    msg = MIMEText(body, "plain")
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg["Subject"] = subject
    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(from_addr, password)
        server.send_message(msg)


def main():
    args = parse_args()
    load_env()
    entry = resolve_entry(args)
    validate_entry(entry)
    subject, body = load_template()
    sent_emails = load_sent_emails()
    recipients = []
    skipped_already_sent = []
    for recipient in dedupe(entry.get("all_emails", [])):
        if normalize_email(recipient) in sent_emails:
            skipped_already_sent.append(recipient)
            continue
        recipients.append(recipient)

    output = {
        "job_id": entry.get("job_id"),
        "company": entry.get("company"),
        "title": entry.get("title"),
        "url": entry.get("url"),
        "subject": subject,
        "body": body,
        "recipients": recipients,
        "skipped_already_sent": skipped_already_sent,
    }

    if args.dry_run:
        print(json.dumps(output, indent=2))
        return 0

    if not recipients:
        print(json.dumps({"ok": True, "sent": [], "skipped_already_sent": skipped_already_sent, "failed": []}, indent=2))
        return 0

    gmail_address = os.environ.get("GMAIL_ADDRESS")
    gmail_password = os.environ.get("GMAIL_APP_PASSWORD")
    if not gmail_address or not gmail_password:
        raise SystemExit("ERROR: missing GMAIL_ADDRESS or GMAIL_APP_PASSWORD in environment or career-mailer/.env")

    sent = []
    failed = []
    for recipient in recipients:
        try:
            send_email(gmail_address, gmail_password, recipient, subject, body)
            log_sent(entry.get("job_id", ""), recipient, subject, "sent")
            sent_emails.add(normalize_email(recipient))
            sent.append(recipient)
        except Exception as exc:
            log_sent(entry.get("job_id", ""), recipient, subject, f"failed:{exc}")
            failed.append({"email": recipient, "error": str(exc)})

    print(
        json.dumps(
            {
                "ok": len(failed) == 0,
                "sent": sent,
                "skipped_already_sent": skipped_already_sent,
                "failed": failed,
            },
            indent=2,
        )
    )
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
