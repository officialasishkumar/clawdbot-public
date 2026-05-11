# Clawdbot

Clawdbot is an OpenClaw and career-ops workflow snapshot for scheduled job-search scans, notification batching, and outreach helpers.

## Contents

- `openclaw/` - OpenClaw skills, shell completions, and reusable workspace helpers.
- `career-ops/` - Career search configs, notifier helpers, prompt templates, examples, and dashboard code.
- `agent.md` - Public agent handoff notes and source restrictions.

## Local Data

This public version intentionally excludes local runtime state, chat/session history, device identities, private OpenClaw settings, Telegram pairing data, mailer `.env` files, generated logs, job/outreach history, and personal profile files.

Use the checked-in examples and templates as starting points:

- `career-ops/config/profile.example.yml`
- `career-ops/templates/portals.example.yml`
- `career-ops/templates/openclaw-telegram-config.template.json`
- `openclaw/workspace/career-mailer/.env.example`

## Source Restriction

LinkedIn-owned sources remain blocked for all career workflows. Do not scan, open, cite, follow, or enrich from `linkedin.com`, `*.linkedin.com`, `linkedin.cn`, or `lnkd.in`.
