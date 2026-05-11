#!/usr/bin/env python3
"""
check-experience-fit.py
Parse a JD text and determine if a software-engineering role should be alerted.

Usage:
  echo "JD text here" | python3 check-experience-fit.py
  python3 check-experience-fit.py --file /tmp/jd.txt
  python3 check-experience-fit.py --url "https://boards-api.greenhouse.io/v1/boards/gleanwork/jobs/4006731005"

Output: JSON with verdict and reasoning
  {"fit": true, "min_years": 1, "max_years": 1, "verdict": "APPLY", "reason": "All software-engineering seniority levels are alertable"}
  {"fit": true, "min_years": 5, "max_years": null, "verdict": "APPLY", "reason": "All software-engineering seniority levels are alertable"}

Rules:
- Software-engineering roles at any seniority → APPLY
- 0-1 years, 2+ years, senior, staff, principal, lead, and manager titles are alertable
- Internship roles → SKIP
"""

import json
import re
import sys
import urllib.request
from html.parser import HTMLParser


class HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.text = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip = True

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.skip = False
        if tag in ('p', 'li', 'br', 'div', 'h1', 'h2', 'h3', 'h4'):
            self.text.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.text.append(data)


def html_to_text(html: str) -> str:
    e = HTMLTextExtractor()
    e.feed(html)
    return ' '.join(e.text)


def extract_experience_years(text: str) -> list:
    """Extract experience year requirements from JD text.

    IMPORTANT: Be lenient. Only extract years that are clearly stated as
    MINIMUM requirements. Ignore "nice to have", "preferred", "ideal" years.
    Use the LOWEST number found in ranges (e.g., "2-5 years" → 2).
    """
    # Patterns ordered from most specific to most general
    patterns = [
        # Range: "2-5 years", "3 to 5 years", "2–4 years"
        # Use FIRST number (minimum) only
        r'(\d+)\s*[-–—to]+\s*\d+\s*\+?\s*(?:years?|yrs?)',
        # "5+ years experience" / "5+ yrs of exp"
        r'(\d+)\s*\+\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant\s+|professional\s+|hands[- ]on\s+|industry\s+|work\s+|software\s+|engineering\s+|development\s+|coding\s+|programming\s+)?(?:experience|exp)',
        # "minimum 3 years" / "min 3 yrs" / "at least 3 years"
        r'(?:minimum|min|at\s+least|atleast|require[sd]?)\s+(\d+)\s*\+?\s*(?:years?|yrs?)',
        # "experience: 3+ years" / "experience - 3 years"
        r'experience\s*[:=-]+\s*(\d+)\s*\+?\s*(?:years?|yrs?)',
        # "3 years of experience" / "3 yrs of relevant experience"
        r'(\d+)\s*\+?\s*(?:years?|yrs?)\s+of\s+(?:relevant\s+|professional\s+|hands[- ]on\s+|industry\s+|work\s+|software\s+|engineering\s+|development\s+|full[- ]time\s+|post[- ]graduation\s+)?(?:experience|exp)',
        # "3+ years in backend" / "3+ years with Go"
        r'(\d+)\s*\+\s*(?:years?|yrs?)\s+(?:in|with|of|working|building|developing|writing)',
        # "3+ years minimum" / "3 years minimum experience" (minimum AFTER years)
        r'(\d+)\s*\+?\s*(?:years?|yrs?)\s+(?:minimum|min)\s*(?:of\s+)?(?:relevant\s+|professional\s+)?(?:experience|exp)?',
        # "experience of 3+ years"
        r'experience\s+of\s+(\d+)\s*\+?\s*(?:years?|yrs?)',
        # "3 years experience" (no "of")
        r'(\d+)\s*\+?\s*(?:years?|yrs?)\s+(?:experience|exp)',
        # Hindi-English mix: "3 sal ka experience" (rare but seen in Indian JDs)
        r'(\d+)\s*(?:years?|yrs?|sal)\s+(?:ka\s+)?(?:experience|exp)',
    ]

    # Patterns for "preferred/ideal/bonus" — these should NOT count as requirements
    soft_prefixes = r'(?:prefer(?:red|ably)?|ideal(?:ly)?|nice\s+to\s+have|bonus|optional|desired|would\s+be\s+great)'

    years_found = []
    text_lower = text.lower()

    for pattern in patterns:
        matches = re.finditer(pattern, text_lower)
        for m in matches:
            # Check if this is a "preferred" requirement — skip if so
            start = max(0, m.start() - 60)
            context_before = text_lower[start:m.start()]
            if re.search(soft_prefixes, context_before):
                continue

            groups = m.groups()
            for g in groups:
                if g and g.isdigit():
                    val = int(g)
                    if 0 <= val <= 20:  # Sanity check
                        years_found.append(val)

    return years_found


def check_seniority_keywords(text: str) -> dict:
    """Check for seniority-related keywords in title and body.
    Be LENIENT — only flag truly senior roles. Many companies use "Senior"
    loosely, so don't auto-skip based on title alone.
    """
    text_lower = text.lower()
    # ONLY check title for seniority — first line only
    title_line = text_lower.split('\n')[0].strip()
    return {
        "has_senior_in_title": bool(re.search(r'\bsenior\b', title_line)),
        "has_senior": bool(re.search(r'\bsenior\b', text_lower)),
        "has_staff": bool(re.search(r'\bstaff\b', title_line)),
        "has_principal": bool(re.search(r'\bprincipal\b|\bdistinguished\b|\bfellow\b', title_line)),
        "has_lead": bool(re.search(r'\btech\s+lead\b|\bteam\s+lead\b|\bengineering\s+lead\b', title_line)),
        "has_manager": bool(re.search(r'\bengineering\s+manager\b|\bem\b', title_line)),
        # Entry-level signals — check full text
        "has_junior": bool(re.search(
            r'\bjunior\b|\bentry[- ]level\b|\bnew\s+grad\b|\bfresher\b|\bgraduate\b'
            r'|\bearly\s+career\b|\b0[- ]?\d\s+year|\brecent\s+grad',
            text_lower
        )),
        "has_intern": bool(re.search(r'\bintern\b|\binternship\b', title_line)),
        # SDE-1 / SWE-1 — ONLY check title line to avoid false positives
        "has_sde1": bool(re.search(
            r'\bsde[\s-]*[1i]\b|\bswe[\s-]*[1i]\b|\bl3\b|\bic[- ]?1\b'
            r'|\bsoftware\s+engineer\s+[1i]\b|\bse[\s-]*1\b'
            r'|\bsoftware\s+development\s+engineer\s+[1i]\b'
            r'|\btier[\s-]*1\b|\bgrade[\s-]*1\b|\blevel[\s-]*1\b',
            title_line
        )),
        # SDE-2 — ONLY check title line
        "has_sde2": bool(re.search(
            r'\bsde[\s-]*2\b|\bswe[\s-]*2\b|\bl4\b|\bic[- ]?2\b'
            r'|\bsoftware\s+engineer\s+2\b|\bse[\s-]*2\b'
            r'|\bmid[- ]?level\b',
            title_line
        )),
    }


def evaluate_fit(title: str, jd_text: str) -> dict:
    """Evaluate whether the JD should trigger an alert.

    Current alert policy is broad: notify for software-engineering roles at
    any seniority level. The caller's title filter is responsible for keeping
    non-engineering roles out of the scan.
    """
    full_text = f"{title}\n{jd_text}"
    years = extract_experience_years(full_text)
    seniority = check_seniority_keywords(full_text)

    min_years = min(years) if years else None
    max_years = max(years) if years else None

    if seniority["has_intern"]:
        return {"fit": False, "min_years": 0, "max_years": 0,
                "verdict": "SKIP", "reason": "Internship role, not full-time"}

    return {"fit": True, "min_years": min_years, "max_years": max_years,
            "verdict": "APPLY", "reason": "All software-engineering seniority levels are alertable"}


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", help="Path to JD text file")
    parser.add_argument("--url", help="Greenhouse API job URL (JSON endpoint)")
    parser.add_argument("--title", default="", help="Job title")
    args = parser.parse_args()

    jd_text = ""
    title = args.title

    if args.url:
        try:
            req = urllib.request.Request(args.url, headers={"User-Agent": "career-ops/1.0"})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read())
                title = title or data.get("title", "")
                content = data.get("content", "")
                jd_text = html_to_text(content)
        except Exception as e:
            jd_text = ""
    elif args.file:
        with open(args.file) as f:
            jd_text = f.read()
    else:
        jd_text = sys.stdin.read()

    result = evaluate_fit(title, jd_text)
    result["title"] = title
    print(json.dumps(result))


if __name__ == "__main__":
    main()
