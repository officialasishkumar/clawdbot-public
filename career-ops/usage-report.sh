#!/bin/bash
# usage-report.sh — Calculate OpenClaw API usage and costs, send daily report to Telegram
set -euo pipefail

CRON_RUNS_DIR="$HOME/.openclaw/cron/runs"
TODAY=$(date +%Y-%m-%d)
WEEK_AGO=$(date -d "7 days ago" +%Y-%m-%d 2>/dev/null || date -v-7d +%Y-%m-%d 2>/dev/null || echo "")

# Gemini 3 Flash Preview pricing
INPUT_COST_PER_M=0.50   # $/1M input tokens
OUTPUT_COST_PER_M=3.00   # $/1M output tokens

# Count cron runs from JSONL logs
count_runs() {
  local period="$1"  # "today" or "week"
  local total=0
  local success=0
  local error=0

  for f in "$CRON_RUNS_DIR"/*.jsonl; do
    [ -f "$f" ] || continue
    while IFS= read -r line; do
      local ts action status
      ts=$(echo "$line" | python3 -c "import sys,json; print(json.load(sys.stdin).get('ts',0))" 2>/dev/null || echo 0)
      action=$(echo "$line" | python3 -c "import sys,json; print(json.load(sys.stdin).get('action',''))" 2>/dev/null || echo "")
      status=$(echo "$line" | python3 -c "import sys,json; print(json.load(sys.stdin).get('status',''))" 2>/dev/null || echo "")

      [ "$action" != "finished" ] && continue

      local run_date
      run_date=$(date -d "@$((ts / 1000))" +%Y-%m-%d 2>/dev/null || echo "")

      if [ "$period" = "today" ] && [ "$run_date" = "$TODAY" ]; then
        total=$((total + 1))
        [ "$status" = "ok" ] && success=$((success + 1))
        [ "$status" = "error" ] && error=$((error + 1))
      elif [ "$period" = "week" ] && [ -n "$WEEK_AGO" ] && [[ "$run_date" > "$WEEK_AGO" || "$run_date" = "$WEEK_AGO" ]]; then
        total=$((total + 1))
        [ "$status" = "ok" ] && success=$((success + 1))
        [ "$status" = "error" ] && error=$((error + 1))
      fi
    done < "$f"
  done
  echo "$total $success $error"
}

# Estimate tokens per cron run (conservative estimates based on prompt sizes)
# API scan: ~2K input + ~1K output per run
# Deep scan: ~3K input + ~2K output per run
# Usage report: ~500 input + ~500 output per run
API_SCAN_INPUT=2000
API_SCAN_OUTPUT=1000
DEEP_SCAN_INPUT=3000
DEEP_SCAN_OUTPUT=2000
REPORT_INPUT=500
REPORT_OUTPUT=500

# Count runs
read -r today_total today_ok today_err <<< "$(count_runs today)"
read -r week_total week_ok week_err <<< "$(count_runs week)"

# Estimate tokens (rough: each run uses ~3K avg tokens)
today_input_tokens=$((today_total * 2500))
today_output_tokens=$((today_total * 1500))
week_input_tokens=$((week_total * 2500))
week_output_tokens=$((week_total * 1500))

# Calculate costs
today_cost=$(python3 -c "
i = $today_input_tokens * $INPUT_COST_PER_M / 1_000_000
o = $today_output_tokens * $OUTPUT_COST_PER_M / 1_000_000
print(f'{i + o:.4f}')
")

week_cost=$(python3 -c "
i = $week_input_tokens * $INPUT_COST_PER_M / 1_000_000
o = $week_output_tokens * $OUTPUT_COST_PER_M / 1_000_000
print(f'{i + o:.4f}')
")

# Count jobs found today and this week from scan-history.
CAREER_OPS_DATA_DIR="${CAREER_OPS_DATA_DIR:-$(pwd)/data}"
HISTORY="${CAREER_OPS_DATA_DIR}/scan-history.tsv"
today_jobs=0
week_jobs=0
if [ -f "$HISTORY" ]; then
  today_jobs=$(grep -c "^${TODAY}" "$HISTORY" 2>/dev/null || echo 0)
  if [ -n "$WEEK_AGO" ]; then
    week_jobs=$(awk -v start="$WEEK_AGO" '$1 >= start' "$HISTORY" 2>/dev/null | wc -l || echo 0)
  fi
fi

# Build report
MSG="📊 *Career-ops Daily Report*
🕙 $(date '+%d %b %Y, %I:%M %p IST')

*Today:*
├ Cron runs: ${today_total} (✅ ${today_ok} / ❌ ${today_err})
├ Jobs found: ${today_jobs}
├ Est. tokens: ~${today_input_tokens} in / ~${today_output_tokens} out
└ Est. cost: \$${today_cost}

*This week:*
├ Cron runs: ${week_total} (✅ ${week_ok} / ❌ ${week_err})
├ Jobs found: ${week_jobs}
├ Est. tokens: ~${week_input_tokens} in / ~${week_output_tokens} out
└ Est. cost: \$${week_cost}

*Model:* Gemini 3 Flash Preview
*Pricing:* \$0.50/1M input, \$3.00/1M output
_Note: If using Google AI Studio free tier, actual cost = \$0_"

echo "$MSG"

openclaw message send \
  --channel telegram \
  --target "${CAREER_OPS_TELEGRAM_TARGET:?Set CAREER_OPS_TELEGRAM_TARGET}" \
  --message "$MSG" \
  2>/dev/null || echo "Failed to send usage report"
