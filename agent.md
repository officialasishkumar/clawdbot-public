# Clawdbot Agent Notes

This repository contains a public, sanitized copy of the reusable OpenClaw and career-ops workflow files.

## Local Setup

Create local, untracked config from the example files before running the workflows:

- `career-ops/config/profile.yml` from `career-ops/config/profile.example.yml`
- `career-ops/portals.yml` from `career-ops/templates/portals.example.yml`
- mailer credentials from `openclaw/workspace/career-mailer/.env.example`
- OpenClaw Telegram settings from `career-ops/templates/openclaw-telegram-config.template.json`

## Current Job Search Policy

- Search India, USA, Canada, EU/Europe, UK, Singapore, Australia, Japan, UAE, and credible global/worldwide remote roles.
- Alert on software-engineering roles at any seniority, including junior, mid-level, Senior, Staff, Principal, Lead, Software Engineer II/III, and SDE II/III.
- Prefer big companies and companies likely to be hiring: big tech, SaaS/cloud/security/data, AI infrastructure, HFT/quant, Indian unicorns, late-stage companies, and recently funded startups.
- Store each qualified lead through `notify-job.py --store-only`, then send one batch Telegram summary through `notify-job-batch.py`; do not send outreach emails during scans.
- Telegram delivery is durable: `notify-job.py` and `notify-job-batch.py` write to `career-ops/data/telegram-outbox/` before sending. If delivery fails, run `python3 career-ops/retry-telegram-outbox.py --limit 25 --max-attempts 2`.
- LinkedIn-owned sources are banned. Do not open, scan, cite, query, enrich from, or follow `linkedin.com`, `*.linkedin.com`, `linkedin.cn`, or `lnkd.in`.

## Public Repo Rules

- Do not commit `.env`, device identity files, OpenClaw auth profiles, SQLite runtime DBs, chat/session state, or generated job/outreach logs.
- Keep secrets in environment variables or local ignored files only.
