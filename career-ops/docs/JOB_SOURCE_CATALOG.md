# Job Source Catalog

Operational source list for the OpenClaw career-ops scans. All sources are public, non-authenticated, and must pass the blocked-source checks in `notify-job.py`, `send-job-outreach.py`, and `scan-notify.sh`.

Never search, open, cite, or use LinkedIn, LinkedIn shortlinks, or LinkedIn-derived snippets for job leads or contact enrichment. Do not include LinkedIn terms in web-search queries, including negative/exclusion terms.

## Structured Public APIs

- Greenhouse Job Board API: `https://boards-api.greenhouse.io/v1/boards/{board}/jobs`
- Ashby public postings API: `https://api.ashbyhq.com/posting-api/job-board/{board}`
- Lever public postings API: `https://api.lever.co/v0/postings/{site}?mode=json`
- Remotive remote jobs API: `https://remotive.com/api/remote-jobs`
- Arbeitnow remote/EU jobs API: `https://www.arbeitnow.com/api/job-board-api`
- Remote OK public API: `https://remoteok.com/api`

## ATS And Career Hosts

- `jobs.ashbyhq.com`
- `boards.greenhouse.io`
- `job-boards.greenhouse.io`
- `jobs.lever.co`
- `myworkdayjobs.com`
- `wd1.myworkdaysite.com`
- `jobs.smartrecruiters.com`
- `apply.workable.com`
- `jobs.jobvite.com`
- `icims.com`
- `oraclecloud.com`
- `successfactors.com`
- `teamtailor.com`
- `recruitee.com`
- `comeet.com`
- `personio.com`
- `bamboohr.com`
- `freshteam.com`
- `pinpointhq.com`
- `breezy.hr`
- `applytojob.com`

## Remote And Startup Boards

- `https://remotive.com`
- `https://remoteok.com`
- `https://www.arbeitnow.com`
- `https://weworkremotely.com`
- `https://remote.co`
- `https://www.workingnomads.com`
- `https://justremote.co`
- `https://nodesk.co`
- `https://www.remoterocketship.com`
- `https://www.remotebackendjobs.com`
- `https://devjobs.pro`
- `https://nofluffjobs.com`
- `https://hiring.cafe`
- `https://www.levels.fyi/jobs`
- `https://builtin.com/jobs`
- `https://wellfound.com`
- `https://www.ycombinator.com/companies`
- `https://www.workatastartup.com`
- `https://startup.jobs`

## Forums And Public Hiring Threads

- Hacker News current month "Who is hiring": for April 2026, `https://news.ycombinator.com/item?id=47601859`
- HNHIRING index/search: `https://hnhiring.com` and `https://hnhiring.com/search`
- HN Algolia search: `https://hn.algolia.com`
- Company GitHub Discussions and public community forums when the post links back to an official company, careers page, or ATS post.
- Public Reddit/Indie Hackers hiring posts only as discovery; confirm against official company/careers/ATS pages before alerting.

## Contact Discovery Sources

- Company careers, people, leadership, recruiting, candidate-resource, newsroom, press, and engineering-blog pages.
- Company talent communities, university/campus recruiting pages, early-career pages, referral pages, events pages, webinar pages, and "meet the team" pages.
- The Org company/team pages, especially Talent Acquisition, People, Engineering, Platform, Infrastructure, SRE, Cloud, Developer Experience, DevTools, AI Infrastructure, and leadership teams.
- Job posting metadata, ATS recruiter bylines, JSON-LD/job schema, hiring-team notes, and recruiter/coordinator names embedded in Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable, Jobvite, iCIMS, Teamtailor, Recruitee, Comeet, Personio, BambooHR, and Freshteam pages.
- GitHub organization members, CODEOWNERS, maintainers, and public engineering managers when clearly company-affiliated.
- GitLab, SourceHut, npm, PyPI, crates.io, Maven, Docker Hub, Terraform Registry, CNCF Landscape, OpenSSF, Apache Foundation, Linux Foundation, Kubernetes SIG, and project maintainer pages when the person is clearly affiliated with the company.
- Conference/event pages, speaker bios, podcasts, YouTube talks, public papers, webinars, meetup pages, Luma/Eventbrite event pages, and company-hosted workshop pages when they identify engineering or recruiting people.
- Engineering blogs on company domains plus Medium, Dev.to, Hashnode, Substack, and Ghost publications when authors are clearly company-affiliated.
- Public docs, changelogs, release notes, security advisories, RFCs, public roadmaps, API docs, status pages, and support/community pages that identify maintainers, engineering leads, developer advocates, or hiring contacts.
- Press releases, funding announcements, investor portfolio pages, founder announcements, acquisition/team announcements, public SEC/Companies House/MCA records, and company podcast/interview pages for founders and executives.
- HN direct-hiring posts when a company employee/founder/recruiter provides an email or official job link.
- Company X/Twitter, GitHub, personal websites, conference profiles, and portfolio pages only when they are public and corroborate current company affiliation. Do not use them if the affiliation is stale or ambiguous.

## Verification Rules

- Prefer official company or ATS URLs for final alerts.
- Treat remote boards and forum posts as discovery unless the listing itself is official and current.
- Determine email domains from the company site, not ATS hosts.
- Do not use paid contact databases, auth-bypassing, hidden emails, or blocked-source-derived contact pages.
