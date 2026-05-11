#!/usr/bin/env python3
"""
generate-recruiter-emails.py
Given company domain + recruiter names, generate likely email addresses.
Uses DNS/SMTP verification when possible, falls back to pattern ranking.

Usage:
  python3 generate-recruiter-emails.py --domain zomato.com --names "Priya Sharma,Rahul Verma"
  python3 generate-recruiter-emails.py --domain razorpay.com --names "Ankit Singh" --no-verify
"""

import argparse
import json
import re
import smtplib
import socket
import sys
import time
import unicodedata
from urllib.parse import urlparse

# Try DNS verification
try:
    import dns.resolver
    HAS_DNS = True
except ImportError:
    HAS_DNS = False


# Email patterns ranked by prevalence (most common first)
# Source: industry data — first.last covers ~60% of companies
PATTERNS = [
    ("first.last",    lambda f, l: f"{f}.{l}"),
    ("flast",         lambda f, l: f"{f[0]}{l}"),
    ("first",         lambda f, l: f"{f}"),
    ("firstlast",     lambda f, l: f"{f}{l}"),
    ("first-last",    lambda f, l: f"{f}-{l}"),
    ("first_last",    lambda f, l: f"{f}_{l}"),
    ("last.first",    lambda f, l: f"{l}.{f}"),
    ("last_first",    lambda f, l: f"{l}_{f}"),
    ("f.last",        lambda f, l: f"{f[0]}.{l}"),
    ("f_last",        lambda f, l: f"{f[0]}_{l}"),
    ("firstl",        lambda f, l: f"{f}{l[0]}"),
    ("lastf",         lambda f, l: f"{l}{f[0]}"),
    ("first.l",       lambda f, l: f"{f}.{l[0]}"),
    ("first_l",       lambda f, l: f"{f}_{l[0]}"),
    ("first-l",       lambda f, l: f"{f}-{l[0]}"),
    ("last.f",        lambda f, l: f"{l}.{f[0]}"),
    ("last_f",        lambda f, l: f"{l}_{f[0]}"),
    ("last-first",    lambda f, l: f"{l}-{f}"),
    ("lastfirst",     lambda f, l: f"{l}{f}"),
    ("lfirst",        lambda f, l: f"{l[0]}{f}"),
    ("f.l",           lambda f, l: f"{f[0]}.{l[0]}"),
    ("f_l",           lambda f, l: f"{f[0]}_{l[0]}"),
    ("fl",            lambda f, l: f"{f[0]}{l[0]}"),
    ("last",          lambda f, l: f"{l}"),
]

MIDDLE_PATTERNS = [
    ("first.middle.last",      lambda f, m, mi, l: f"{f}.{m}.{l}"),
    ("first.m.last",          lambda f, m, mi, l: f"{f}.{mi}.{l}"),
    ("firstmiddlelast",       lambda f, m, mi, l: f"{f}{m}{l}"),
    ("firstmlast",            lambda f, m, mi, l: f"{f}{mi}{l}"),
    ("fmiddlelast",           lambda f, m, mi, l: f"{f[0]}{m}{l}"),
    ("fmlast",                lambda f, m, mi, l: f"{f[0]}{mi}{l}"),
    ("f.m.last",              lambda f, m, mi, l: f"{f[0]}.{mi}.{l}"),
    ("first_middle_last",     lambda f, m, mi, l: f"{f}_{m}_{l}"),
    ("first-m-last",          lambda f, m, mi, l: f"{f}-{mi}-{l}"),
    ("first.last.m",          lambda f, m, mi, l: f"{f}.{l}.{mi}"),
]

FULL_NAME_PATTERNS = [
    ("full",          lambda parts: "".join(parts)),
    ("full.dotted",   lambda parts: ".".join(parts)),
    ("full_underscore", lambda parts: "_".join(parts)),
    ("full-hyphen",   lambda parts: "-".join(parts)),
]

# Generic recruiter emails to try
GENERIC_EMAILS = [
    "careers@{domain}",
    "career@{domain}",
    "jobs@{domain}",
    "hiring@{domain}",
    "hr@{domain}",
    "recruiting@{domain}",
    "recruiter@{domain}",
    "recruit@{domain}",
    "talent@{domain}",
    "people@{domain}",
    "peopleops@{domain}",
    "people-team@{domain}",
    "join@{domain}",
    "joinus@{domain}",
    "apply@{domain}",
    "applications@{domain}",
    "founders@{domain}",
    "founder@{domain}",
    "hello@{domain}",
    "contact@{domain}",
    "team@{domain}",
    "openings@{domain}",
    "opportunities@{domain}",
    "jobs-team@{domain}",
    "jobsteam@{domain}",
    "careers-team@{domain}",
    "careersteam@{domain}",
    "hiring-team@{domain}",
    "hiringteam@{domain}",
    "hrteam@{domain}",
    "hr-team@{domain}",
    "recruiters@{domain}",
    "recruitment@{domain}",
    "recruitment-team@{domain}",
    "recruitmentteam@{domain}",
    "recruitingteam@{domain}",
    "recruiting-team@{domain}",
    "recruiting.ops@{domain}",
    "recruiting_ops@{domain}",
    "hrrecruiting@{domain}",
    "hr-recruiting@{domain}",
    "technicalrecruiting@{domain}",
    "technical-recruiting@{domain}",
    "techrecruiting@{domain}",
    "tech-recruiting@{domain}",
    "techrecruiter@{domain}",
    "tech-recruiter@{domain}",
    "talents@{domain}",
    "talentacquisition@{domain}",
    "talent-acquisition@{domain}",
    "talent.acquisition@{domain}",
    "talent_acquisition@{domain}",
    "talentteam@{domain}",
    "talent-team@{domain}",
    "talentpartner@{domain}",
    "talent-partner@{domain}",
    "talentpartners@{domain}",
    "talent-partners@{domain}",
    "talentops@{domain}",
    "talent-ops@{domain}",
    "ta@{domain}",
    "ta-team@{domain}",
    "people-ops@{domain}",
    "people.ops@{domain}",
    "people_ops@{domain}",
    "peopleoperations@{domain}",
    "people.operations@{domain}",
    "peopleteam@{domain}",
    "people_team@{domain}",
    "peopleandculture@{domain}",
    "people-and-culture@{domain}",
    "people.culture@{domain}",
    "people_culture@{domain}",
    "culture@{domain}",
    "join-us@{domain}",
    "work@{domain}",
    "workwithus@{domain}",
    "work-with-us@{domain}",
    "job@{domain}",
    "employment@{domain}",
    "staffing@{domain}",
    "sourcing@{domain}",
    "campus@{domain}",
    "campusrecruiting@{domain}",
    "campus-recruiting@{domain}",
    "university@{domain}",
    "universityrecruiting@{domain}",
    "university-recruiting@{domain}",
    "earlycareers@{domain}",
    "early-careers@{domain}",
    "earlytalent@{domain}",
    "early-talent@{domain}",
    "graduates@{domain}",
    "grads@{domain}",
    "graduate@{domain}",
    "newgrads@{domain}",
    "new-grads@{domain}",
    "newgrad@{domain}",
    "new-grad@{domain}",
    "internships@{domain}",
    "techcareers@{domain}",
    "engineering@{domain}",
    "eng@{domain}",
    "engrecruiting@{domain}",
    "eng-recruiting@{domain}",
    "engineeringrecruiting@{domain}",
    "engineering-recruiting@{domain}",
    "engineering.recruiting@{domain}",
    "engineeringcareers@{domain}",
    "engineering-careers@{domain}",
    "engineering-hiring@{domain}",
    "eng-hiring@{domain}",
    "engineeringjobs@{domain}",
    "engineering-jobs@{domain}",
    "engjobs@{domain}",
    "eng-jobs@{domain}",
    "devjobs@{domain}",
    "dev-jobs@{domain}",
    "softwarejobs@{domain}",
    "software-jobs@{domain}",
    "software-hiring@{domain}",
    "swe-hiring@{domain}",
    "backend-hiring@{domain}",
    "backend-recruiting@{domain}",
    "platform-hiring@{domain}",
    "platform-recruiting@{domain}",
    "infra-hiring@{domain}",
    "infra-recruiting@{domain}",
    "infrastructure-hiring@{domain}",
    "infrastructure-recruiting@{domain}",
    "sre-hiring@{domain}",
    "sre-recruiting@{domain}",
    "devtools-hiring@{domain}",
    "devtools-recruiting@{domain}",
    "cloud-hiring@{domain}",
    "cloud-recruiting@{domain}",
    "developers@{domain}",
    "devrel@{domain}",
    "dev-rel@{domain}",
    "developer-relations@{domain}",
    "opensource@{domain}",
    "open-source@{domain}",
    "oss@{domain}",
    "community@{domain}",
    "referrals@{domain}",
    "employee-referrals@{domain}",
    "india-careers@{domain}",
    "careers-india@{domain}",
    "india-jobs@{domain}",
    "jobs-india@{domain}",
    "india-hiring@{domain}",
    "hiring-india@{domain}",
    "india-recruiting@{domain}",
    "recruiting-india@{domain}",
    "india-talent@{domain}",
    "talent-india@{domain}",
    "ta-india@{domain}",
    "apac-careers@{domain}",
    "apac-jobs@{domain}",
    "apac-hiring@{domain}",
    "apac-recruiting@{domain}",
    "emea-careers@{domain}",
    "emea-jobs@{domain}",
    "emea-hiring@{domain}",
    "emea-recruiting@{domain}",
    "eu-careers@{domain}",
    "eu-jobs@{domain}",
    "eu-hiring@{domain}",
    "eu-recruiting@{domain}",
    "canada-careers@{domain}",
    "canada-jobs@{domain}",
    "canada-hiring@{domain}",
    "canada-recruiting@{domain}",
    "us-careers@{domain}",
    "us-jobs@{domain}",
    "us-hiring@{domain}",
    "us-recruiting@{domain}",
    "info@{domain}",
]


def extract_domain(url_or_domain: str) -> str:
    """Extract clean domain from URL or domain string."""
    if "://" in url_or_domain:
        parsed = urlparse(url_or_domain)
        domain = parsed.hostname or ""
    else:
        domain = url_or_domain.strip()
    # Remove www.
    if domain.startswith("www."):
        domain = domain[4:]
    return domain.lower()


def normalize_name_part(value: str) -> str:
    """Convert a name token into a safe ASCII email local-part fragment."""
    normalized = unicodedata.normalize("NFKD", value or "")
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", ascii_text.lower())


def dedupe_email_patterns(items: list) -> list:
    """Dedupe generated (email, pattern) tuples while preserving rank order."""
    out = []
    seen = set()
    for email, pattern in items:
        key = email.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append((email, pattern))
    return out


def get_mx_records(domain: str) -> list:
    """Get MX records for domain."""
    if not HAS_DNS:
        return []
    try:
        answers = dns.resolver.resolve(domain, "MX")
        return sorted([(r.preference, str(r.exchange).rstrip(".")) for r in answers])
    except Exception:
        return []


def detect_provider(mx_records: list) -> str:
    """Detect email provider from MX records."""
    mx_str = " ".join([m[1].lower() for m in mx_records])
    if "google" in mx_str or "gmail" in mx_str:
        return "google"
    elif "outlook" in mx_str or "microsoft" in mx_str:
        return "microsoft"
    elif "zoho" in mx_str:
        return "zoho"
    elif "protonmail" in mx_str:
        return "proton"
    return "unknown"


def smtp_verify(email: str, mx_host: str, timeout: int = 5) -> str:
    """
    Verify email via SMTP RCPT TO.
    Returns: 'valid', 'invalid', 'catch-all', 'error'
    """
    try:
        with smtplib.SMTP(mx_host, 25, timeout=timeout) as smtp:
            smtp.ehlo("verify.local")
            smtp.mail("verify@verify.local")
            code, _ = smtp.rcpt(email)
            if code == 250:
                return "valid"
            elif code == 550:
                return "invalid"
            else:
                return "unknown"
    except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError,
            socket.timeout, socket.gaierror, ConnectionRefusedError, OSError):
        return "error"


def check_catch_all(domain: str, mx_host: str) -> bool:
    """Check if domain is catch-all (accepts any email)."""
    fake = f"zxqw9999nonexist@{domain}"
    result = smtp_verify(fake, mx_host)
    return result == "valid"


def generate_emails_for_name(first: str, last: str, domain: str) -> list:
    """Generate all pattern emails for a name+domain."""
    f = normalize_name_part(first)
    l = normalize_name_part(last)
    emails = []
    if not f or not l:
        return emails
    for pattern_name, fn in PATTERNS:
        try:
            local = fn(f, l)
            email = f"{local}@{domain}"
            if local:
                emails.append((email, pattern_name))
        except (IndexError, ValueError):
            continue
    return dedupe_email_patterns(emails)


def generate_emails_for_name_parts(parts: list, domain: str) -> list:
    """Generate ranked email candidates for two-part and multi-part names."""
    normalized_parts = [normalize_name_part(part) for part in parts]
    normalized_parts = [part for part in normalized_parts if part]
    if not normalized_parts:
        return []
    if len(normalized_parts) == 1:
        first = normalized_parts[0]
        return [(f"{first}@{domain}", "first")]

    first = normalized_parts[0]
    last = normalized_parts[-1]
    base_emails = generate_emails_for_name(first, last, domain)
    emails = base_emails[:10]

    if len(normalized_parts) >= 3:
        middle = "".join(normalized_parts[1:-1])
        middle_initials = "".join(part[0] for part in normalized_parts[1:-1] if part)
        for pattern_name, fn in MIDDLE_PATTERNS:
            try:
                local = fn(first, middle, middle_initials, last)
                if local:
                    emails.append((f"{local}@{domain}", pattern_name))
            except (IndexError, ValueError):
                continue

        for pattern_name, fn in FULL_NAME_PATTERNS:
            local = fn(normalized_parts)
            if local:
                emails.append((f"{local}@{domain}", pattern_name))

    emails.extend(base_emails[10:])
    return dedupe_email_patterns(emails)


def format_for_telegram(domain: str, provider: str, recruiter_results: list, generic_results: list) -> str:
    """Format results for copy-friendly Telegram output."""
    lines = []
    lines.append(f"📧 *Recruiter emails* ({domain})")
    if provider != "unknown":
        lines.append(f"Provider: {provider.title()}")
    lines.append("")

    for name, emails in recruiter_results:
        # Show top likely patterns, comma-separated for easy copy.
        top_emails = [e[0] for e in emails[:8]]
        lines.append(f"*{name}*")
        lines.append(f"`{', '.join(top_emails)}`")
        lines.append("")

    if generic_results:
        generic_str = ", ".join(generic_results[:20])
        lines.append(f"Generic: `{generic_str}`")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Generate recruiter email addresses")
    parser.add_argument("--domain", required=True, help="Company domain (e.g., zomato.com)")
    parser.add_argument("--names", required=True, help="Comma-separated recruiter names")
    parser.add_argument("--no-verify", action="store_true", help="Skip SMTP verification")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of Telegram format")
    parser.add_argument("--top", type=int, default=5, help="Top N emails per person (default: 5)")
    parser.add_argument("--generic-top", type=int, default=200, help="Top N generic aliases (default: 200)")
    args = parser.parse_args()

    domain = extract_domain(args.domain)
    names = [n.strip() for n in args.names.split(",") if n.strip()]

    # Step 1: DNS lookup
    mx_records = get_mx_records(domain)
    provider = detect_provider(mx_records) if mx_records else "unknown"
    mx_host = mx_records[0][1] if mx_records else None

    # Step 2: Check catch-all
    is_catch_all = False
    if mx_host and not args.no_verify:
        is_catch_all = check_catch_all(domain, mx_host)

    # Step 3: Generate and optionally verify emails for each name
    recruiter_results = []
    for name in names:
        parts = name.strip().split()
        emails = generate_emails_for_name_parts(parts, domain)

        if mx_host and not args.no_verify and not is_catch_all:
            # SMTP verify top patterns
            verified = []
            for email, pattern in emails[:8]:  # Verify top 8
                result = smtp_verify(email, mx_host)
                verified.append((email, pattern, result))
                time.sleep(0.5)  # Rate limit

            # Sort: valid first, then unknown, then invalid
            priority = {"valid": 0, "unknown": 1, "error": 2, "invalid": 3}
            verified.sort(key=lambda x: priority.get(x[2], 2))
            emails = [(e, p) for e, p, r in verified if r != "invalid"]
        elif is_catch_all:
            # Catch-all: can't verify, rank by common pattern prevalence
            pass  # Already ordered by prevalence

        recruiter_results.append((name.strip(), emails[:args.top]))

    # Step 4: Generic emails
    generic_limit = max(0, min(args.generic_top, len(GENERIC_EMAILS)))
    generic = [tpl.format(domain=domain) for tpl in GENERIC_EMAILS[:generic_limit]]

    # Output
    if args.json:
        output = {
            "domain": domain,
            "provider": provider,
            "catch_all": is_catch_all,
            "mx": [m[1] for m in mx_records],
            "recruiters": [
                {
                    "name": name,
                    "emails": [{"email": e, "pattern": p} for e, p in emails]
                }
                for name, emails in recruiter_results
            ],
            "generic": generic
        }
        print(json.dumps(output, indent=2))
    else:
        print(format_for_telegram(domain, provider, recruiter_results, generic))


if __name__ == "__main__":
    main()
