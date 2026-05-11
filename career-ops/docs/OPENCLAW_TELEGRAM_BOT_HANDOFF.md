# OpenClaw Telegram Bot Handoff

Use this when someone wants to recreate the OpenClaw Telegram bot setup with their own bot, token, chat, and machine.

Do not share an existing Telegram bot token, OpenClaw auth token, API key, `.env` file, `~/.openclaw/openclaw.json`, or private run history. Share this guide and the template files instead.

## What They Need

- OpenClaw installed on their machine.
- Their own Telegram bot token from BotFather.
- Their own Telegram chat ID, group ID, or channel username.
- Their own model/search API keys if their scheduled jobs use web search or external models.
- A cloned copy of this repo if they want the career-ops job behavior.

## Create A Telegram Bot

1. Open Telegram and message `@BotFather`.
2. Run `/newbot`.
3. Pick a display name and a username ending in `bot`.
4. Copy the token BotFather gives them. It looks like `<digits>:<long-secret>`.
5. Message the new bot once with `/start`.
6. For a group, add the bot to the group. If the group is private, send at least one message mentioning the bot.

## Configure Telegram In OpenClaw

Use a token file instead of putting the token directly in shared shell history:

```bash
mkdir -p ~/.config/openclaw-secrets
chmod 700 ~/.config/openclaw-secrets
printf '%s' '<TELEGRAM_BOT_TOKEN_FROM_BOTFATHER>' > ~/.config/openclaw-secrets/telegram-bot-token
chmod 600 ~/.config/openclaw-secrets/telegram-bot-token

openclaw channels add --channel telegram --token-file ~/.config/openclaw-secrets/telegram-bot-token
openclaw config set channels.telegram.enabled true --strict-json
openclaw config set channels.telegram.capabilities.inlineButtons '"all"' --strict-json
openclaw config set 'channels.telegram.groups.*.requireMention' true --strict-json
openclaw config validate
```

Restart or start the gateway:

```bash
openclaw gateway --force
```

If they install OpenClaw as a service, enable it through their OpenClaw/systemd setup so it starts at boot.

## Find The Chat ID

For a direct message:

```bash
openclaw directory peers list --channel telegram --json
```

For a group:

```bash
openclaw directory groups list --channel telegram --json
```

They can also test with a username or chat ID:

```bash
openclaw message send --channel telegram --target '<TELEGRAM_CHAT_ID_OR_USERNAME>' --message 'OpenClaw Telegram test'
```

Use the destination that works as the `--to` value for cron delivery.

## Add A Telegram-Announced Cron Job

Minimal example:

```bash
openclaw cron add \
  --name 'daily-telegram-test' \
  --every 1d \
  --session isolated \
  --wake now \
  --message 'Send a short daily status message.' \
  --announce \
  --channel telegram \
  --to '<TELEGRAM_CHAT_ID>' \
  --timeout-seconds 1800 \
  --tools exec,read,write,web_search
```

For this career-ops repo, copy the message from your desired job template or existing sanitized config, then replace any user-specific paths, names, Telegram target, and secrets.

## Verify

```bash
openclaw channels status --probe
openclaw cron list
openclaw cron run '<JOB_ID_OR_NAME>'
openclaw cron runs '<JOB_ID_OR_NAME>'
```

Expected result: the cron run finishes successfully and Telegram receives the announced summary.

## Settings Mirrored From This Setup

The non-secret Telegram settings are:

```json
{
  "channels": {
    "telegram": {
      "enabled": true,
      "capabilities": {
        "inlineButtons": "all"
      },
      "groups": {
        "*": {
          "requireMention": true
        }
      },
      "botToken": "<TELEGRAM_BOT_TOKEN_FROM_BOTFATHER>"
    }
  }
}
```

The cron delivery shape is:

```json
{
  "delivery": {
    "mode": "announce",
    "channel": "telegram",
    "to": "<TELEGRAM_CHAT_ID>"
  }
}
```

## What Not To Share

- The current bot token.
- The current chat ID unless intentionally inviting them into that exact chat.
- `~/.openclaw/openclaw.json`.
- `~/.openclaw/cron/runs/*.jsonl`.
- Any `.env` files.
- `data/job-email-sent.jsonl` and other private outreach history.
- OpenClaw gateway auth tokens.
- Model provider API keys.
