#!/usr/bin/env python3
"""Send exact outreach for a stored batch, one stored job at a time."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("CAREER_OPS_DATA_DIR", ROOT / "data"))
BATCH_PATH = DATA_DIR / "job-notification-batches.jsonl"
SEND_SCRIPT = ROOT / "send-job-outreach.py"


def parse_args():
    parser = argparse.ArgumentParser(description="Send outreach for a batch of stored job notifications")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--batch-id")
    group.add_argument("--job-ids", nargs="+")
    parser.add_argument("--dry-run", action="store_true")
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


def resolve_job_ids(args):
    if args.job_ids:
        return "", dedupe(args.job_ids)
    matches = [entry for entry in load_batches() if entry.get("batch_id") == args.batch_id]
    if not matches:
        raise SystemExit("ERROR: batch not found in job-notification-batches.jsonl")
    entry = matches[-1]
    return entry.get("batch_id", ""), dedupe(entry.get("job_ids", []))


def run_outreach(job_id: str, dry_run: bool) -> tuple[int, dict]:
    cmd = [sys.executable, str(SEND_SCRIPT), "--job-id", job_id]
    if dry_run:
        cmd.append("--dry-run")
    result = subprocess.run(cmd, capture_output=True, text=True)
    try:
        payload = json.loads(result.stdout) if result.stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if not payload:
        payload = {"job_id": job_id}
    payload.setdefault("job_id", job_id)
    if result.returncode != 0:
        payload.setdefault("error", (result.stderr or result.stdout or "").strip())
    return result.returncode, payload


def main():
    args = parse_args()
    batch_id, job_ids = resolve_job_ids(args)
    if not job_ids:
        raise SystemExit("ERROR: no job IDs to send")

    companies = []
    total_sent = 0
    total_would_send = 0
    failed_jobs = []

    for job_id in job_ids:
        preview_code, preview = run_outreach(job_id, dry_run=True)
        recipients = preview.get("recipients", [])
        company_record = {
            "job_id": job_id,
            "company": preview.get("company", ""),
            "title": preview.get("title", ""),
            "skipped_already_sent": preview.get("skipped_already_sent", []),
        }

        if preview_code != 0:
            company_record["ok"] = False
            company_record["error"] = preview.get("error", "preview failed")
            companies.append(company_record)
            failed_jobs.append(job_id)
            continue

        if args.dry_run:
            company_record["ok"] = True
            company_record["would_send"] = recipients
            total_would_send += len(recipients)
            companies.append(company_record)
            continue

        if not recipients:
            company_record["ok"] = True
            company_record["sent"] = []
            company_record["failed"] = []
            company_record["skipped_reason"] = "no_unsent_recipients"
            companies.append(company_record)
            continue

        send_code, sent_payload = run_outreach(job_id, dry_run=False)
        company_record["ok"] = send_code == 0 and sent_payload.get("ok", False)
        company_record["sent"] = sent_payload.get("sent", [])
        company_record["skipped_already_sent"] = sent_payload.get("skipped_already_sent", [])
        company_record["failed"] = sent_payload.get("failed", [])
        if not company_record["ok"]:
            company_record["error"] = sent_payload.get("error", "")
            failed_jobs.append(job_id)
        total_sent += len(company_record["sent"])
        companies.append(company_record)

    output = {
        "ok": not failed_jobs,
        "batch_id": batch_id,
        "job_ids": job_ids,
        "mode": "dry_run" if args.dry_run else "send",
        "companies": companies,
        "total_would_send": total_would_send,
        "total_sent": total_sent,
        "failed_jobs": failed_jobs,
    }
    print(json.dumps(output, indent=2))
    return 0 if not failed_jobs else 1


if __name__ == "__main__":
    raise SystemExit(main())
