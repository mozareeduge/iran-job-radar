# Iran Job Radar: audit and prioritized backlog

**Status (v0.2.0):** items 1–24 are done; see the merged workstream commits. Open: P3.

Audit of v0.1.0 (commit 3efdaa2). Every P0/P1 item below was checked against the code; the "evidence" column is what was run or read.
Priority: **P0** = wrong or unsafe today, **P1** = large quality/effectiveness gain, **P2** = valuable polish, **P3** = later.
Workstream letters say which parallel agent owns the files.

## P0: wrong or unsafe today

| # | Item | Evidence | Stream |
|---|---|---|---|
| 1 | Local server accepts cross-site writes: any web page can `POST http://127.0.0.1:8765/api/state` (no Origin/Host check, body parsed as JSON regardless of Content-Type), and DNS rebinding reaches it | `report.make_handler.do_POST` | A |
| 2 | Script injection in the workspace page: the job key goes into `onclick="setState('…')"`; `html.escape` turns `'` into `&#x27;`, which the browser decodes back to `'` inside the JS string. Keys come from remote data (MCP ids) | `report.card` | A |
| 3 | CSV export allows formula injection (`=HYPERLINK(...)` in a title runs in Excel) | `report.export` | A |
| 4 | Privacy claim broken: the "offline" report loads the Vazirmatn font from cdn.jsdelivr.net, so opening it tells a third party your IP | `report.CSS` | A |
| 5 | Persian seniority false positives: «تولید» contains «لید» → every production/content job is "senior"; `intern` matches International/Internal → "junior" | `rank.level_of("کارشناس تولید محتوا") == "senior"` | B |
| 6 | Persian text is not normalized before matching: half-space (ZWNJ) «نرم‌افزار» ≠ «نرم افزار», Arabic «ك/ي» ≠ Persian, Persian digits ignored. Many real Persian ads score −20 "no role found" | `term_re("تست نرم افزار")` misses «تست نرم‌افزار» | B |
| 7 | Skill extraction false positives: "go" (the verb), "git" in "get", "qa", "sketch", "express", "spring" as plain words inflate scores | `extract_skills("you will go to the office")` → `['go', …]` | B |
| 8 | Stored ads never refresh: rows already in the DB are skipped, so `last_seen`, `live`, closing dates never update; a closed ad keeps ranking as open forever | `runner.run` filters `fresh`, `store.upsert` only for new keys | C |
| 9 | Test suite is red: a test hardcodes a 2026-11-26 stamp but asserts `date.today()` | `test_hub_jobvision_fields_as_they_really_arrive` | D |
| 10 | MCP tokens are written world-readable | `mcpsources.save` (no chmod 0600) | D |

## P1: large gains in quality and effectiveness

| # | Item | Stream |
|---|---|---|
| 11 | City matching is substring-only and language-blind (`Tehran` ≠ `تهران`, `کرج` vs `Karaj`); add fa↔en city aliases and match on location field before falling back to the description | B |
| 12 | Cross-source dedupe only merges exact company+title; Persian vs English company names and near-identical titles stay duplicated. Use normalized names + token similarity | B |
| 13 | No retry/backoff: one 429/5xx/timeout blocks the whole source for the run. Add bounded retry with `Retry-After` and jitter | C |
| 14 | "What's new since my last run" is invisible: first_seen is stored but not surfaced. Add a "new" badge/section in the report and a `jobradar new` CLI command | A + E |
| 15 | Report has no filtering: 100 cards, no search box, no filter by source / work mode / saved, no "hide excluded" toggle | A |
| 16 | No CI: nothing runs the tests on push or on Windows (start.bat is a primary entry point) | D |
| 17 | Machine output for agents: `run`/`rank` should offer `--json` with stable fields | E |
| 18 | SQLite has no indexes and no WAL; `known_keys` loads every key once per unit | C |
| 19 | Version string duplicated in 3 places (`__init__`, pyproject, mcpclient CLIENT_INFO) | D |

## P2: polish

| # | Item | Stream |
|---|---|---|
| 20 | Salary is free text; parse to a numeric monthly range (million Toman) so it can rank/filter | B (parse) |
| 21 | Wizard accepts Persian digits for level but not elsewhere; normalize all input digits | E |
| 22 | Ad-language heuristic counts Arabic-script digits as Persian letters | B |
| 23 | Updater ignores pre-release tags and has no opt-out env var | D |
| 24 | Lint/format config (ruff) and type hints on public functions | D |

## P3: later

- Scheduled runs with desktop notification for new high-score jobs.
- Optional local embedding model for semantic role matching (must stay offline and optional).
- More sources via MCP as the hub adds them.
