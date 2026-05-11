#!/usr/bin/env python3
"""Send a Telegram summary for a batch of stored job notifications."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("CAREER_OPS_DATA_DIR", ROOT / "data"))
TARGET = os.environ.get("CAREER_OPS_TELEGRAM_TARGET", "")
SEND_SCRIPT = ROOT / "send-job-outreach.py"
BATCH_PATH = DATA_DIR / "job-notification-batches.jsonl"

from telegram_delivery import send_telegram


def parse_args():
    parser = argparse.ArgumentParser(description="Send a batch outreach summary with one send-all button")
    parser.add_argument("--job-ids", nargs="+", required=True, help="Stored job IDs to include in the batch")
    parser.add_argument("--label", default="", help="Optional scan label")
    parser.add_argument("--dry-run", action="store_true", help="Print payload without sending")
    return parser.parse_args()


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


def load_batches():
    if not BATCH_PATH.exists():
        return []
    entries = []
    for line in BATCH_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def run_preview(job_id: str) -> dict:
    result = subprocess.run(
        [sys.executable, str(SEND_SCRIPT), "--job-id", job_id, "--dry-run"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return {
            "job_id": job_id,
            "ok": False,
            "error": (result.stderr or result.stdout or "").strip(),
            "recipients": [],
        }
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return {
            "job_id": job_id,
            "ok": False,
            "error": "send-job-outreach.py returned invalid JSON",
            "recipients": [],
        }
    payload["ok"] = True
    return payload


def build_batch_id(job_ids):
    now = datetime.now(timezone.utc)
    digest = hashlib.sha1("|".join(sorted(job_ids)).encode("utf-8")).hexdigest()[:6]
    return f"jobbatch-{now:%Y%m%d-%H%M%S}-{digest}"


def find_duplicate_today(job_ids):
    today = datetime.now(timezone.utc).date().isoformat()
    wanted = sorted(job_ids)
    for entry in reversed(load_batches()):
        if entry.get("batch_date") != today:
            continue
        if sorted(entry.get("job_ids", [])) == wanted:
            return entry
    return None


def build_buttons(batch_id: str) -> str:
    rows = [
        [{"text": "Send all separately", "callback_data": f"jobbatchsend:{batch_id}"}],
    ]
    return json.dumps(rows, separators=(",", ":"))


def build_message(batch_id: str, items: list[dict], skipped: list[dict], label: str) -> str:
    total_recipients = sum(len(item.get("recipients", [])) for item in items)
    title = "Batch outreach ready"
    if label:
        title = f"{title}: {label}"

    lines = [
        f"*{title}*",
        f"Batch: `{batch_id}`",
        "",
        "These will be sent as separate outreach runs per company:",
    ]
    for idx, item in enumerate(items, start=1):
        company = item.get("company") or item.get("job_id")
        role = item.get("title") or "Stored job lead"
        count = len(item.get("recipients", []))
        lines.append(f"{idx}. *{company}* — {role} (`{count}` emails)")

    lines.extend(
        [
            "",
            f"Total: `{len(items)}` companies, `{total_recipients}` emails.",
        ]
    )

    if skipped:
        lines.append("")
        lines.append("Skipped from batch because no unsent emails remain:")
        for item in skipped[:8]:
            lines.append(f"- {item.get('company') or item.get('job_id')}")
        if len(skipped) > 8:
            lines.append(f"- plus {len(skipped) - 8} more")

    return "\n".join(lines)


def append_batch(entry: dict):
    BATCH_PATH.parent.mkdir(parents=True, exist_ok=True)
    with BATCH_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def main():
    args = parse_args()
    job_ids = dedupe(args.job_ids)
    if not job_ids:
        raise SystemExit("ERROR: no job IDs provided")

    existing = find_duplicate_today(job_ids)
    if existing:
        print(
            json.dumps(
                {
                    "ok": True,
                    "duplicate": True,
                    "batchId": existing.get("batch_id", ""),
                    "messageId": existing.get("telegram_message_id", ""),
                    "jobIds": existing.get("job_ids", []),
                }
            )
        )
        return 0

    items = []
    skipped = []
    errors = []
    for job_id in job_ids:
        preview = run_preview(job_id)
        if not preview.get("ok"):
            errors.append(preview)
            continue
        recipients = dedupe(preview.get("recipients", []))
        item = {
            "job_id": job_id,
            "company": preview.get("company", ""),
            "title": preview.get("title", ""),
            "url": preview.get("url", ""),
            "recipients": recipients,
            "skipped_already_sent": preview.get("skipped_already_sent", []),
        }
        if recipients:
            items.append(item)
        else:
            skipped.append(item)

    if not items:
        print(
            json.dumps(
                {
                    "ok": True,
                    "sent": False,
                    "reason": "no_unsent_recipients",
                    "skipped": skipped,
                    "errors": errors,
                },
                indent=2,
            )
        )
        return 0

    batch_id = build_batch_id([item["job_id"] for item in items])
    message = build_message(batch_id, items, skipped, args.label)
    payload = {
        "message": message,
        "buttons": json.loads(build_buttons(batch_id)),
        "batch_id": batch_id,
        "items": items,
        "skipped": skipped,
        "errors": errors,
    }

    if args.dry_run:
        print(json.dumps(payload, indent=2))
        return 0

    delivery = send_telegram(
        kind="batch",
        key=batch_id,
        target=TARGET,
        message=message,
        buttons=json.loads(build_buttons(batch_id)),
        metadata={
            "batch_id": batch_id,
            "label": args.label,
            "job_ids": [item["job_id"] for item in items],
        },
    )
    if not delivery.get("ok"):
        sys.stderr.write(json.dumps(delivery) + "\n")
        return 75

    message_id = delivery.get("messageId", "")
    entry = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "batch_date": datetime.now(timezone.utc).date().isoformat(),
        "batch_id": batch_id,
        "telegram_message_id": message_id,
        "label": args.label,
        "job_ids": [item["job_id"] for item in items],
        "items": items,
        "skipped": skipped,
        "errors": errors,
    }
    append_batch(entry)
    print(
        json.dumps(
            {
                "ok": True,
                "messageId": message_id,
                "batchId": batch_id,
                "deliveryId": delivery.get("deliveryId", ""),
                "jobIds": entry["job_ids"],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
