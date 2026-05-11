#!/usr/bin/env python3
"""Send an email via Gmail SMTP using the exact contents of career-ops/email.txt.

Usage:
    python3 send_email.py \
        --to "recruiter@company.com"

Reads GMAIL_ADDRESS and GMAIL_APP_PASSWORD from environment or a local .env file.
"""

import argparse
import os
import smtplib
from email.mime.text import MIMEText
from pathlib import Path

ENV_FILE = Path(__file__).parent / ".env"
EMAIL_PATH = Path(os.environ.get("CAREER_OPS_EMAIL_TEMPLATE", Path.cwd() / "email.txt"))


def load_env():
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, val = line.split("=", 1)
                os.environ.setdefault(key.strip(), val.strip())


def main():
    load_env()

    parser = argparse.ArgumentParser(description="Send exact outreach email from career-ops/email.txt")
    parser.add_argument("--to", required=True, help="Recipient email")
    parser.add_argument("--recruiter-name")
    parser.add_argument("--company")
    parser.add_argument("--job-title")
    parser.add_argument("--job-link")
    args = parser.parse_args()

    gmail_address = os.environ.get("GMAIL_ADDRESS")
    gmail_password = os.environ.get("GMAIL_APP_PASSWORD")

    if not gmail_address or not gmail_password:
        print("ERROR: Set GMAIL_ADDRESS and GMAIL_APP_PASSWORD in environment or .env file")
        return 1

    content = EMAIL_PATH.read_text()
    lines = content.splitlines()
    if not lines or not lines[0].startswith("Subject:"):
        print(f"ERROR: {EMAIL_PATH} must start with 'Subject:'")
        return 1

    subject = lines[0].replace("Subject:", "", 1).strip()
    body = "\n".join(content.splitlines()[1:]).lstrip("\n")

    msg = MIMEText(body, "plain")
    msg["From"] = gmail_address
    msg["To"] = args.to
    msg["Subject"] = subject

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(gmail_address, gmail_password)
            server.send_message(msg)
        print(f"OK: Email sent to {args.to}")
        return 0
    except Exception as e:
        print(f"FAILED: {e}")
        return 1


if __name__ == "__main__":
    exit(main())
