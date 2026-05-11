#!/usr/bin/env python3
"""Retry queued Telegram notifications from the durable outbox."""

import argparse
import json
import sys

from telegram_delivery import pending_outbox_items, send_outbox_item


def parse_args():
    parser = argparse.ArgumentParser(description="Retry queued Telegram notifications")
    parser.add_argument("--kind", default="", help="Optional outbox kind filter, e.g. job or batch")
    parser.add_argument("--limit", type=int, default=25, help="Maximum queued messages to retry")
    parser.add_argument("--max-attempts", type=int, default=2, help="Attempts per queued message")
    parser.add_argument("--dry-run", action="store_true", help="Show pending messages without sending")
    return parser.parse_args()


def main():
    args = parse_args()
    items = pending_outbox_items(kind=args.kind, limit=args.limit)
    results = []
    for item in items:
        if args.dry_run:
            results.append(
                {
                    "ok": True,
                    "dryRun": True,
                    "deliveryId": item.get("delivery_id", ""),
                    "kind": item.get("kind", ""),
                    "key": item.get("key", ""),
                    "status": item.get("status", ""),
                    "attempts": item.get("attempts", 0),
                    "lastError": item.get("last_error", ""),
                }
            )
            continue
        results.append(send_outbox_item(item, max_attempts=args.max_attempts))

    failed = [result for result in results if not result.get("ok")]
    print(
        json.dumps(
            {
                "ok": not failed,
                "pendingBefore": len(items),
                "retried": 0 if args.dry_run else len(items),
                "failed": failed,
                "results": results,
            },
            indent=2,
        )
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
