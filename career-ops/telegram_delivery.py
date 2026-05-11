#!/usr/bin/env python3
"""Durable Telegram delivery helpers for career-ops alerts."""

import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET = os.environ.get("CAREER_OPS_TELEGRAM_TARGET", "")
OPENCLAW_BIN = os.environ.get("OPENCLAW_BIN", "openclaw")
DATA_DIR = Path(os.environ.get("CAREER_OPS_DATA_DIR", ROOT / "data"))
OUTBOX_DIR = DATA_DIR / "telegram-outbox"
DELIVERY_LOG_PATH = DATA_DIR / "telegram-delivery-log.jsonl"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sanitize_delivery_id(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_.-]+", "-", value.strip())
    cleaned = cleaned.strip("-._")
    return cleaned[:180] or f"telegram-{int(time.time())}"


def atomic_write_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=True, indent=2, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def append_jsonl(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def extract_message_id(obj):
    if isinstance(obj, dict):
        for key in ("messageId", "message_id", "id"):
            value = obj.get(key)
            if value not in (None, ""):
                return str(value)
        for value in obj.values():
            nested = extract_message_id(value)
            if nested:
                return nested
    elif isinstance(obj, list):
        for item in obj:
            nested = extract_message_id(item)
            if nested:
                return nested
    return ""


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def outbox_path(delivery_id: str) -> Path:
    return OUTBOX_DIR / f"{sanitize_delivery_id(delivery_id)}.json"


def enqueue_telegram_message(
    *,
    kind: str,
    key: str,
    message: str,
    buttons: list,
    metadata: dict | None = None,
    target: str = TARGET,
) -> dict:
    delivery_id = sanitize_delivery_id(f"{kind}-{key}")
    path = outbox_path(delivery_id)
    existing = load_json(path)
    if existing.get("status") == "sent":
        return existing

    item = {
        **existing,
        "delivery_id": delivery_id,
        "kind": kind,
        "key": key,
        "target": target,
        "channel": "telegram",
        "message": message,
        "buttons": buttons,
        "metadata": metadata or {},
        "status": existing.get("status") or "queued",
        "attempts": int(existing.get("attempts") or 0),
        "created_at": existing.get("created_at") or now_iso(),
        "updated_at": now_iso(),
    }
    atomic_write_json(path, item)
    append_jsonl(
        DELIVERY_LOG_PATH,
        {
            "ts": now_iso(),
            "event": "queued",
            "delivery_id": delivery_id,
            "kind": kind,
            "key": key,
            "target": target,
        },
    )
    return item


def send_outbox_item(item: dict, *, max_attempts: int = 3, dry_run: bool = False) -> dict:
    delivery_id = item.get("delivery_id", "")
    if not delivery_id:
        return {"ok": False, "error": "missing delivery_id"}

    path = outbox_path(delivery_id)
    latest = load_json(path) or item
    if latest.get("status") == "sent":
        return {
            "ok": True,
            "alreadySent": True,
            "messageId": latest.get("telegram_message_id", ""),
            "deliveryId": delivery_id,
        }

    if dry_run:
        return {"ok": True, "dryRun": True, "deliveryId": delivery_id, "item": latest}

    attempts_to_run = max(1, max_attempts)
    last_error = ""
    for attempt_index in range(attempts_to_run):
        latest = load_json(path) or latest
        latest["status"] = "sending"
        latest["attempts"] = int(latest.get("attempts") or 0) + 1
        latest["last_attempt_at"] = now_iso()
        latest["updated_at"] = now_iso()
        atomic_write_json(path, latest)
        append_jsonl(
            DELIVERY_LOG_PATH,
            {
                "ts": now_iso(),
                "event": "attempt",
                "delivery_id": delivery_id,
                "attempt": latest["attempts"],
            },
        )

        result = subprocess.run(
            [
                OPENCLAW_BIN,
                "message",
                "send",
                "--channel",
                "telegram",
                "--target",
                latest["target"],
                "--message",
                latest["message"],
                "--buttons",
                json.dumps(latest.get("buttons", []), separators=(",", ":")),
                "--json",
            ],
            capture_output=True,
            text=True,
        )

        raw_output = (result.stdout or "").strip()
        raw_error = (result.stderr or "").strip()
        if result.returncode == 0:
            try:
                response = json.loads(raw_output) if raw_output else {}
            except json.JSONDecodeError:
                response = {"raw_stdout": raw_output}
            message_id = extract_message_id(response)
            latest.update(
                {
                    "status": "sent",
                    "sent_at": now_iso(),
                    "updated_at": now_iso(),
                    "telegram_message_id": message_id,
                    "response": response,
                    "last_error": "",
                }
            )
            atomic_write_json(path, latest)
            append_jsonl(
                DELIVERY_LOG_PATH,
                {
                    "ts": now_iso(),
                    "event": "sent",
                    "delivery_id": delivery_id,
                    "message_id": message_id,
                },
            )
            return {"ok": True, "messageId": message_id, "deliveryId": delivery_id}

        last_error = raw_error or raw_output or f"openclaw exited with code {result.returncode}"
        latest.update(
            {
                "status": "failed",
                "updated_at": now_iso(),
                "last_error": last_error,
                "last_returncode": result.returncode,
            }
        )
        atomic_write_json(path, latest)
        append_jsonl(
            DELIVERY_LOG_PATH,
            {
                "ts": now_iso(),
                "event": "failed_attempt",
                "delivery_id": delivery_id,
                "returncode": result.returncode,
                "error": last_error,
            },
        )
        if attempt_index < attempts_to_run - 1:
            time.sleep(min(2 ** attempt_index, 8))

    append_jsonl(
        DELIVERY_LOG_PATH,
        {
            "ts": now_iso(),
            "event": "queued_for_retry",
            "delivery_id": delivery_id,
            "error": last_error,
        },
    )
    return {"ok": False, "queued": True, "deliveryId": delivery_id, "error": last_error}


def send_telegram(
    *,
    kind: str,
    key: str,
    message: str,
    buttons: list,
    metadata: dict | None = None,
    target: str = TARGET,
    max_attempts: int = 3,
    dry_run: bool = False,
) -> dict:
    item = enqueue_telegram_message(
        kind=kind,
        key=key,
        message=message,
        buttons=buttons,
        metadata=metadata,
        target=target,
    )
    return send_outbox_item(item, max_attempts=max_attempts, dry_run=dry_run)


def pending_outbox_items(kind: str = "", limit: int = 0) -> list[dict]:
    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    items = []
    for path in sorted(OUTBOX_DIR.glob("*.json")):
        item = load_json(path)
        if not item or item.get("status") == "sent":
            continue
        if kind and item.get("kind") != kind:
            continue
        items.append(item)
        if limit and len(items) >= limit:
            break
    return items
