#!/bin/bash
# scan-notify.sh — Scan Greenhouse APIs for new jobs, fetch JDs, notify via OpenClaw Telegram
# Called by OpenClaw cron or manually: bash scan-notify.sh

set -euo pipefail
CAREER_OPS_DIR="$(cd "$(dirname "$0")" && pwd)"
HISTORY_FILE="$CAREER_OPS_DIR/data/scan-history.tsv"
RESULTS_DIR="/tmp/career-ops-scan-$$"
mkdir -p "$RESULTS_DIR"
RESULTS_FILE="$RESULTS_DIR/results.txt"
JSON_OUTPUT=false
NO_SEND=false

while [ $# -gt 0 ]; do
  case "$1" in
    --json)
      JSON_OUTPUT=true
      ;;
    --no-send)
      NO_SEND=true
      ;;
    *)
      echo "Unknown arg: $1" >&2
      exit 1
      ;;
  esac
  shift
done

# Ensure history file exists
touch "$HISTORY_FILE"

# Title filter keywords (positive match, case-insensitive)
# BROAD: better to show too many than miss a good one. Seniority is no longer
# a suppression signal; all software-engineering levels should be alerted.
POSITIVE="software engineer|backend|site reliability|sre|platform engineer|devops|dev ops|systems engineer|go engineer|golang|infrastructure|cloud engineer|production engineer|reliability engineer|software develop|api engineer|server.?side|distributed systems|microservice|data engineer|ml engineer|machine learning engineer|software"
NEGATIVE="front.?end|full.?stack|react|angular|vue|ui.?ux|ux designer|ios|android|mobile|php|wordpress|drupal|magento|ruby|rails|\.net developer|embedded|firmware|fpga|werkstudent|working student|student|apprentice|trainee|intern |internship|marketing|content writer|sales engineer|recruiter|human resource|graphic design|product designer|qa manual|quality assurance|test analyst"

# Rate limit: sleep between API calls to be respectful
RATE_LIMIT_MS=500

is_blocked_url() {
  local url_lower="${1,,}"
  [[ "$url_lower" == *"linkedin.com"* || "$url_lower" == *"linkedin.cn"* || "$url_lower" == *"lnkd.in"* ]]
}

process_job_rows() {
  local name="$1"
  local rows_file="$2"
  local fit_url_template="${3:-}"
  local source_note="${4:-}"

  while IFS=$'\t' read -r jid title loc url row_company; do
    [ -z "$title" ] && continue

    local company="$name"
    if [ -n "${row_company:-}" ]; then
      company="$row_company"
    fi

    if is_blocked_url "$url"; then
      echo "  SKIP: $company - $title (blocked LinkedIn URL)"
      echo -e "$(date +%Y-%m-%d)\t${company}|${title}|${url}\tBLOCKED_LINKEDIN" >> "$HISTORY_FILE"
      continue
    fi

    # Title filter
    title_lower=$(echo "$title" | tr '[:upper:]' '[:lower:]')
    if ! echo "$title_lower" | grep -qiE "$POSITIVE"; then continue; fi
    if echo "$title_lower" | grep -qiE "$NEGATIVE"; then continue; fi

    # Dedup
    dedup_key="${company}|${title}|${url}"
    if grep -qF "$dedup_key" "$HISTORY_FILE" 2>/dev/null; then continue; fi

    # Experience fit check. Greenhouse uses a JSON API endpoint; other sources
    # may pass a job page URL and fall back to title-only evaluation.
    local fit_url="$fit_url_template"
    if [ -n "$fit_url" ]; then
      fit_url="${fit_url/\{jid\}/$jid}"
    else
      fit_url="$url"
    fi

    local fit_json
    fit_json=$(python3 "$CAREER_OPS_DIR/check-experience-fit.py" --url "$fit_url" --title "$title" 2>/dev/null || echo '{"verdict":"APPLY"}')
    local verdict
    verdict=$(echo "$fit_json" | python3 -c "import sys,json; print(json.load(sys.stdin).get('verdict','APPLY'))" 2>/dev/null || echo "APPLY")
    local fit_reason
    fit_reason=$(echo "$fit_json" | python3 -c "import sys,json; print(json.load(sys.stdin).get('reason',''))" 2>/dev/null || echo "")
    if [ -n "$source_note" ]; then
      fit_reason="${fit_reason}${fit_reason:+ }Source: ${source_note}."
    fi

    # The helper only skips internships; seniority and years are alertable.
    if [ "$verdict" = "SKIP" ]; then
      echo "  SKIP: $company - $title ($fit_reason)"
      # Still record in history so we don't re-check
      echo -e "$(date +%Y-%m-%d)\t${dedup_key}\tSKIP" >> "$HISTORY_FILE"
      continue
    fi

    # Fetch JD snippet for the Telegram message
    local jd_snippet=""
    if [ -n "$url" ]; then
      jd_snippet=$(fetch_jd "$url")
      sleep "0.${RATE_LIMIT_MS}"
    fi

    # Save match with JD + experience verdict
    {
      echo "MATCH_START"
      echo "DATE=$(date +%Y-%m-%d)"
      echo "COMPANY=$company"
      echo "TITLE=$title"
      echo "LOCATION=$loc"
      echo "URL=$url"
      echo "SOURCE=$source_note"
      echo "VERDICT=$verdict"
      echo "FIT_REASON=$fit_reason"
      echo "JD=$jd_snippet"
      echo "MATCH_END"
    } >> "$RESULTS_FILE"

    # Record in history
    echo -e "$(date +%Y-%m-%d)\t${dedup_key}\t${verdict}" >> "$HISTORY_FILE"

  done < "$rows_file" 2>/dev/null || true
}

fetch_jd() {
  # Fetch job description from Greenhouse individual job endpoint
  local job_url="$1"
  local jd=""
  # Greenhouse job URLs have the ID at the end; the API endpoint is /jobs/{id}
  # But we can also just fetch the absolute_url with ?format=json or the content field
  # The individual job API: https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{id}
  # We already have the absolute_url, try fetching it and extracting text
  jd=$(curl -sf --max-time 10 "${job_url}" 2>/dev/null | python3 -c "
import sys, re
from html.parser import HTMLParser

class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.skip = False
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'): self.skip = True
    def handle_endtag(self, tag):
        if tag in ('script', 'style'): self.skip = False
        if tag in ('p', 'li', 'br', 'div', 'h1', 'h2', 'h3', 'h4'): self.text.append('\n')
    def handle_data(self, data):
        if not self.skip: self.text.append(data.strip())

html = sys.stdin.read()
e = TextExtractor()
e.feed(html)
text = ' '.join(e.text)
# Clean up
text = re.sub(r'\s+', ' ', text)
text = re.sub(r'\n\s*\n', '\n', text)
# Truncate to ~800 chars for Telegram readability
if len(text) > 800:
    text = text[:800] + '...'
print(text)
" 2>/dev/null || echo "")
  echo "$jd"
}

check_greenhouse_api() {
  local name="$1"
  local api_url="$2"
  local jobs_json

  jobs_json=$(curl -sf --max-time 15 "$api_url" 2>/dev/null || echo "")
  if [ -z "$jobs_json" ]; then return; fi

  # Extract board name from API URL for per-job API calls
  local board_slug
  board_slug=$(echo "$api_url" | grep -oP 'boards/\K[^/]+')

  # Parse and filter jobs, output to temp file
  echo "$jobs_json" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    jobs = data.get('jobs', data) if isinstance(data, dict) else data
    for job in jobs:
        title = job.get('title', '')
        loc = ''
        if 'location' in job:
            loc = job['location'].get('name', '') if isinstance(job['location'], dict) else str(job['location'])
        url = job.get('absolute_url', job.get('url', ''))
        jid = str(job.get('id', ''))
        # Global tech-market filter. Keep India plus USA, Canada, EU/Europe,
        # UK, and other major software-engineering hubs.
        loc_lower = loc.lower()
        loc_norm = f' {loc_lower} '
        allowed_locations = [
            'india', 'bangalore', 'bengaluru', 'delhi', 'hyderabad', 'pune', 'mumbai',
            'chennai', 'gurgaon', 'gurugram', 'noida', 'remote', 'worldwide', 'global',
            'usa', 'united states', 'u.s.', 'us ', 'america', 'americas', 'north america',
            'namer', 'latam', 'latin america', 'new york', 'san francisco',
            'bay area', 'seattle', 'austin', 'boston', 'chicago', 'denver', 'atlanta',
            'canada', 'toronto', 'vancouver', 'montreal', 'ottawa',
            'europe', 'eu ', 'emea', 'united kingdom', 'uk ', 'london', 'ireland', 'dublin',
            'germany', 'berlin', 'munich', 'france', 'paris', 'netherlands', 'amsterdam',
            'sweden', 'stockholm', 'switzerland', 'zurich', 'poland', 'warsaw', 'spain',
            'madrid', 'barcelona', 'portugal', 'lisbon', 'italy', 'milan',
            'austria', 'vienna', 'czech', 'prague', 'estonia', 'latvia', 'lithuania',
            'romania', 'bulgaria', 'croatia', 'serbia', 'slovakia', 'slovenia',
            'asia', 'apac', 'singapore', 'japan', 'tokyo', 'australia', 'sydney',
            'melbourne', 'new zealand', 'uae', 'dubai'
        ]
        if not any(w in loc_norm for w in allowed_locations):
            continue
        print(f'{jid}\t{title}\t{loc}\t{url}')
except:
    pass
" 2>/dev/null > "$RESULTS_DIR/jobs_${name// /_}.tmp" || true

  process_job_rows "$name" "$RESULTS_DIR/jobs_${name// /_}.tmp" "https://boards-api.greenhouse.io/v1/boards/${board_slug}/jobs/{jid}" ""
}

check_ashby_api() {
  local name="$1"
  local board_slug="$2"
  local api_url="https://api.ashbyhq.com/posting-api/job-board/${board_slug}?includeCompensation=true"
  local jobs_json

  jobs_json=$(curl -sf --max-time 15 "$api_url" 2>/dev/null || echo "")
  if [ -z "$jobs_json" ]; then return; fi

  echo "$jobs_json" | python3 -c "
import sys, json, re

def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip().replace('\t', ' ')

def location_text(job):
    parts = []
    for key in ('location', 'workplaceType'):
        value = clean(job.get(key, ''))
        if value:
            parts.append(value)
    if job.get('isRemote'):
        parts.append('Remote')
    for loc in job.get('secondaryLocations') or []:
        if isinstance(loc, dict):
            value = clean(loc.get('location', ''))
            if not value:
                addr = loc.get('address') or {}
                postal = addr.get('postalAddress') if isinstance(addr, dict) else {}
                value = clean((postal or {}).get('addressCountry', ''))
            if value:
                parts.append(value)
    seen = set()
    unique = []
    for part in parts:
        key = part.lower()
        if key not in seen:
            seen.add(key)
            unique.append(part)
    return ' / '.join(unique[:8]) or 'Remote'

try:
    data = json.load(sys.stdin)
    jobs = data.get('jobs', []) if isinstance(data, dict) else data
    allowed = (
        'india','bangalore','bengaluru','delhi','hyderabad','pune','mumbai','remote',
        'worldwide','global','usa','united states','u.s.','us ','america','americas',
        'north america','namer','latam','canada','europe','emea','united kingdom',
        'uk ','ireland','germany','france','netherlands','sweden','switzerland',
        'poland','spain','portugal','italy','austria','czech','estonia','latvia',
        'lithuania','romania','bulgaria','croatia','serbia','slovakia','slovenia',
        'apac','asia','singapore','japan','australia','new zealand','uae','dubai'
    )
    for job in jobs:
        if job.get('isListed') is False:
            continue
        title = clean(job.get('title', ''))
        loc = location_text(job)
        loc_norm = f' {loc.lower()} '
        if not any(word in loc_norm for word in allowed):
            continue
        url = clean(job.get('jobUrl', ''))
        jid = clean(job.get('id', ''))
        if title and url:
            print(f'{jid}\t{title}\t{loc}\t{url}')
except Exception:
    pass
" 2>/dev/null > "$RESULTS_DIR/jobs_${name// /_}.tmp" || true

  process_job_rows "$name" "$RESULTS_DIR/jobs_${name// /_}.tmp" "" ""
}

check_lever_api() {
  local name="$1"
  local site_slug="$2"
  local api_url="https://api.lever.co/v0/postings/${site_slug}?mode=json"
  local jobs_json

  jobs_json=$(curl -sf --max-time 15 "$api_url" 2>/dev/null || echo "")
  if [ -z "$jobs_json" ]; then return; fi

  echo "$jobs_json" | python3 -c "
import sys, json, re

def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip().replace('\t', ' ')

try:
    jobs = json.load(sys.stdin)
    allowed = (
        'india','bangalore','bengaluru','delhi','hyderabad','pune','mumbai','remote',
        'worldwide','global','usa','united states','u.s.','us ','america','americas',
        'north america','namer','latam','canada','europe','emea','united kingdom',
        'uk ','ireland','germany','france','netherlands','sweden','switzerland',
        'poland','spain','portugal','italy','austria','czech','estonia','latvia',
        'lithuania','romania','bulgaria','croatia','serbia','slovakia','slovenia',
        'apac','asia','singapore','japan','australia','new zealand','uae','dubai'
    )
    for job in jobs if isinstance(jobs, list) else []:
        title = clean(job.get('text') or job.get('title', ''))
        categories = job.get('categories') or {}
        locs = []
        if categories.get('location'):
            locs.append(clean(categories.get('location')))
        for loc in categories.get('allLocations') or []:
            locs.append(clean(loc))
        loc = ' / '.join([x for x in locs if x]) or 'Remote'
        loc_norm = f' {loc.lower()} '
        if not any(word in loc_norm for word in allowed):
            continue
        url = clean(job.get('hostedUrl') or job.get('applyUrl') or '')
        jid = clean(job.get('id', ''))
        if title and url:
            print(f'{jid}\t{title}\t{loc}\t{url}')
except Exception:
    pass
" 2>/dev/null > "$RESULTS_DIR/jobs_${name// /_}.tmp" || true

  process_job_rows "$name" "$RESULTS_DIR/jobs_${name// /_}.tmp" "" ""
}

check_remotive_api() {
  local name="$1"
  local api_url="$2"
  local jobs_json

  jobs_json=$(curl -sf --max-time 15 "$api_url" 2>/dev/null || echo "")
  if [ -z "$jobs_json" ]; then return; fi

  echo "$jobs_json" | python3 -c "
import sys, json, re

def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip().replace('\t', ' ')

try:
    data = json.load(sys.stdin)
    jobs = data.get('jobs', []) if isinstance(data, dict) else []
    for job in jobs:
        title = clean(job.get('title', ''))
        loc = clean(job.get('candidate_required_location') or 'Remote')
        url = clean(job.get('url', ''))
        jid = clean(job.get('id', ''))
        company = clean(job.get('company_name', ''))
        if title and url and company:
            print(f'{jid}\t{title}\t{loc}\t{url}\t{company}')
except Exception:
    pass
" 2>/dev/null > "$RESULTS_DIR/jobs_${name// /_}.tmp" || true

  process_job_rows "$name" "$RESULTS_DIR/jobs_${name// /_}.tmp" "" "Remotive public API; verify official company/ATS link before outreach"
}

check_arbeitnow_api() {
  local name="$1"
  local api_url="$2"
  local jobs_json

  jobs_json=$(curl -sf --max-time 15 "$api_url" 2>/dev/null || echo "")
  if [ -z "$jobs_json" ]; then return; fi

  echo "$jobs_json" | python3 -c "
import sys, json, re

def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip().replace('\t', ' ')

try:
    data = json.load(sys.stdin)
    jobs = data.get('data', []) if isinstance(data, dict) else []
    for job in jobs:
        title = clean(job.get('title', ''))
        remote = job.get('remote')
        loc = clean(job.get('location') or ('Remote' if remote else 'Europe'))
        if remote and 'remote' not in loc.lower():
            loc = f'{loc} / Remote' if loc else 'Remote'
        url = clean(job.get('url', ''))
        jid = clean(job.get('slug') or job.get('id', ''))
        company = clean(job.get('company_name', ''))
        if title and url and company:
            print(f'{jid}\t{title}\t{loc}\t{url}\t{company}')
except Exception:
    pass
" 2>/dev/null > "$RESULTS_DIR/jobs_${name// /_}.tmp" || true

  process_job_rows "$name" "$RESULTS_DIR/jobs_${name// /_}.tmp" "" "Arbeitnow public API; verify official company/ATS link before outreach"
}

check_remoteok_api() {
  local name="$1"
  local api_url="$2"
  local jobs_json

  jobs_json=$(curl -A 'career-ops/1.0' -sf --max-time 15 "$api_url" 2>/dev/null || echo "")
  if [ -z "$jobs_json" ]; then return; fi

  echo "$jobs_json" | python3 -c "
import sys, json, re

def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip().replace('\t', ' ')

try:
    data = json.load(sys.stdin)
    jobs = data if isinstance(data, list) else []
    for job in jobs:
        if not isinstance(job, dict) or not job.get('id'):
            continue
        title = clean(job.get('position', ''))
        loc = clean(job.get('location') or 'Remote')
        if 'remote' not in loc.lower():
            loc = f'{loc} / Remote' if loc else 'Remote'
        url = clean(job.get('url') or job.get('apply_url') or '')
        jid = clean(job.get('id', ''))
        company = clean(job.get('company', ''))
        if title and url and company:
            print(f'{jid}\t{title}\t{loc}\t{url}\t{company}')
except Exception:
    pass
" 2>/dev/null > "$RESULTS_DIR/jobs_${name// /_}.tmp" || true

  process_job_rows "$name" "$RESULTS_DIR/jobs_${name// /_}.tmp" "" "Remote OK public API; verify official company/ATS link before outreach"
}

load_portal_api_entries() {
  local portals_file="$CAREER_OPS_DIR/portals.yml"
  [ -f "$portals_file" ] || return 0
  python3 - "$portals_file" <<'PY'
import re
import sys
from urllib.parse import urlparse

path = sys.argv[1]

def clean(value):
    value = (value or "").strip()
    if "#" in value and not value.startswith(("http://", "https://")):
        value = value.split("#", 1)[0].strip()
    return value.strip("'\"")

def emit(entry):
    if not entry or str(entry.get("enabled", "true")).lower() == "false":
        return
    name = clean(entry.get("name", ""))
    api = clean(entry.get("api", ""))
    careers = clean(entry.get("careers_url", ""))
    if not name:
        return
    if api and "boards-api.greenhouse.io" in api:
        print(f"greenhouse\t{name}\t{api}")
        return
    if not careers:
        return
    parsed = urlparse(careers if "://" in careers else f"https://{careers}")
    host = (parsed.netloc or "").lower()
    path_parts = [part for part in parsed.path.split("/") if part]
    if not path_parts:
        return
    slug = path_parts[0]
    if host in {"jobs.ashbyhq.com"}:
        print(f"ashby\t{name}\t{slug}")
    elif host in {"jobs.lever.co"}:
        print(f"lever\t{name}\t{slug}")
    elif host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"}:
        print(f"greenhouse\t{name}\thttps://boards-api.greenhouse.io/v1/boards/{slug}/jobs")

entry = None
with open(path, encoding="utf-8") as fh:
    for raw in fh:
        match = re.match(r"^\s*-\s+name:\s*(.+?)\s*$", raw)
        if match:
            emit(entry)
            entry = {"name": clean(match.group(1))}
            continue
        if entry is None:
            continue
        match = re.match(r"^\s+(careers_url|api|enabled):\s*(.+?)\s*$", raw)
        if match:
            entry[match.group(1)] = clean(match.group(2))
emit(entry)
PY
}

if [ "$JSON_OUTPUT" != true ]; then
  echo "Career-ops scan starting at $(date '+%Y-%m-%d %H:%M IST')..."
fi

# Structured public sources. The ATS list is derived from portals.yml so adding
# Ashby, Lever, or Greenhouse companies there immediately expands this scan.
declare -A SEEN_SOURCE_KEYS=()
while IFS=$'\t' read -r kind name value; do
  [ -z "${kind:-}" ] && continue
  source_key="${kind}|${value}"
  if [ -n "${SEEN_SOURCE_KEYS[$source_key]:-}" ]; then
    continue
  fi
  SEEN_SOURCE_KEYS[$source_key]=1

  case "$kind" in
    greenhouse)
      check_greenhouse_api "$name" "$value"
      ;;
    ashby)
      check_ashby_api "$name" "$value"
      ;;
    lever)
      check_lever_api "$name" "$value"
      ;;
  esac
  sleep 0.5
done < <(load_portal_api_entries || true)

# Remote/global job APIs are secondary discovery sources. They are kept in the
# JSON result stream for agent verification and include source notes in direct
# Telegram sends.
check_remotive_api "Remotive Software Development" "https://remotive.com/api/remote-jobs?category=software-dev"
sleep 0.5
check_remotive_api "Remotive DevOps" "https://remotive.com/api/remote-jobs?category=devops"
sleep 0.5
check_arbeitnow_api "Arbeitnow Remote" "https://www.arbeitnow.com/api/job-board-api?remote=true"
sleep 0.5
check_remoteok_api "Remote OK" "https://remoteok.com/api"

if [ "$JSON_OUTPUT" = true ]; then
  python3 - "$RESULTS_FILE" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
matches = []
current = None

if path.exists():
    for raw in path.read_text().splitlines():
        line = raw.rstrip("\n")
        if line == "MATCH_START":
            current = {}
        elif line == "MATCH_END":
            if current:
                matches.append(current)
            current = None
        elif current is not None and "=" in line:
            key, value = line.split("=", 1)
            current[key.lower()] = value

print(json.dumps(matches))
PY
elif [ "$NO_SEND" = true ]; then
  if [ -f "$RESULTS_FILE" ] && [ -s "$RESULTS_FILE" ]; then
    TOTAL=$(grep -c "MATCH_START" "$RESULTS_FILE" || echo 0)
    echo "Found $TOTAL new job(s); notification suppressed."
  else
    echo "No new matches found this scan."
  fi
elif [ -f "$RESULTS_FILE" ] && [ -s "$RESULTS_FILE" ]; then
  TOTAL=$(grep -c "MATCH_START" "$RESULTS_FILE" || echo 0)

  # Send one Telegram message per job (with JD)
  SENT=0
  while IFS= read -r line; do
    case "$line" in
      MATCH_START)
        m_date="" m_company="" m_title="" m_loc="" m_url="" m_source="" m_jd="" m_verdict="" m_fit_reason=""
        ;;
      DATE=*) m_date="${line#DATE=}" ;;
      COMPANY=*) m_company="${line#COMPANY=}" ;;
      TITLE=*) m_title="${line#TITLE=}" ;;
      LOCATION=*) m_loc="${line#LOCATION=}" ;;
      URL=*) m_url="${line#URL=}" ;;
      SOURCE=*) m_source="${line#SOURCE=}" ;;
      VERDICT=*) m_verdict="${line#VERDICT=}" ;;
      FIT_REASON=*) m_fit_reason="${line#FIT_REASON=}" ;;
      JD=*) m_jd="${line#JD=}" ;;
      MATCH_END)
        # Truncate JD for Telegram (max ~800 chars)
        if [ ${#m_jd} -gt 800 ]; then
          m_jd="${m_jd:0:800}..."
        fi

        MSG="🆕 *${m_company}* — ${m_title}
📍 ${m_loc}
🔗 ${m_url}
✅ APPLY — ${m_fit_reason}

📄 ${m_jd:-No description available}"

        openclaw message send \
          --channel telegram \
          --target "${CAREER_OPS_TELEGRAM_TARGET:?Set CAREER_OPS_TELEGRAM_TARGET}" \
          --message "$MSG" \
          2>/dev/null || echo "Failed to send: $m_company - $m_title"

        SENT=$((SENT + 1))
        sleep 0.3  # Don't flood Telegram
        ;;
    esac
  done < "$RESULTS_FILE"

  echo "Sent $SENT new job(s) to Telegram."
else
  echo "No new matches found this scan."
fi

# Cleanup
rm -rf "$RESULTS_DIR"
