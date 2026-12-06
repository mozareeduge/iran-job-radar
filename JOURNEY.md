# User journey: walkthrough findings

**Status:** every row below is fixed: the report in PR #2, and the first run, terminal and role matching in the follow-up PR. The walkthrough was re-run in Persian after the fixes.

How this was tested (2026-11-30, v0.2.0):
- A first-time Persian-speaking user ran `start` in a real terminal with a fresh workspace, answering the setup questions in Persian.
- The sites could not be reached from the test machine. This is the same situation as a user whose VPN is on (Iranian job sites often block foreign IPs) or whose internet is down.
- A second workspace with six realistic seeded jobs was rendered on desktop and on an iPhone 13 viewport.

The person: a junior QA tester in Tehran, not a programmer. They downloaded a ZIP and double-click `start.bat`, and they think in Persian dates and Persian job titles.

| Stage | What they do | What they hit today | Fix | Stream |
|---|---|---|---|---|
| 1. Install | Double-click `start.bat` / `sh start.sh` | Works. pip output is hidden, so a slow first install looks frozen | Say "this takes 1–2 minutes once" | J2 |
| 2. Questions | Answer the setup questions | Their settings summary shows `سطح: junior` in English. Their English role "QA engineer" never gets the Persian titles that most Iranian ads use; there is only a generic tip. Nothing mentions that Jobinja and JobVision (the two biggest boards) need a free MCP token | Persian labels everywhere. Offer matching titles (QA engineer → کنترل کیفیت، تست نرم‌افزار) with one yes/no. Add an optional step to connect Jobinja/JobVision that explains where the token comes from | J2 + J3 |
| 3. Search | Wait | Persian screen prints `BLOCKED network error: ConnectionError`. No cause or next step. The run still ends as if fine | Plain Persian/English reasons with an action: "check your internet; if a VPN is on, turn it off, because Iranian sites often block foreign IPs". When every source fails, say so clearly and point to `doctor` | J2 |
| 4. Report, nothing found | Report opens | Says "no matches, add more titles" when the real cause is that nothing could be reached (wrong advice). The red error banner mixes Persian and English so the text runs in jumbled directions. A "0 new" badge and filters show over zero results. The one working route, the manual search links, is at the bottom | Diagnose the empty state (blocked vs. truly no match). When blocked, put the manual links first. Hide the badge and filters when there are zero jobs. Isolate each error reason's text direction | J1 |
| 5. Report, jobs found | Read the ranking | The coverage table sits above the jobs. Dates are Gregorian ISO (`2026-11-28`) in a Persian page. On a phone the coverage table overflows sideways and pushes the jobs off-screen | Jobs first; coverage collapses into one line when all is well. Jalali dates plus relative age ("۲ روز پیش"). Responsive tables | J1 |
| 6. Relevance | Judge the list | "Senior QA Automation Lead" and «کارشناس تست نرم افزار» score as "no role found" for a QA engineer (short acronyms like QA, UI, HR and BI are ignored; there are no fa↔en role synonyms) | Short acronym matching. A role-synonym table so a Persian title matches an English role and vice versa, with a "synonym of" reason | J3 |
| 7. Act | Save / hide / note | The static report has no buttons. To act they must open a terminal and type `python -m jobradar serve` | `start` ends by opening the interactive panel (the window stays open; Ctrl+C or closing it stops the panel). `--static` keeps the old behaviour | J2 |
| 8. Come back | Double-click again next week | Works. A power user's `jobradar start --workspace X` fails because the flag must come before the command name | Accept `--workspace` after the command too | J2 |
| 9. MCP connect | Follow the README | "MCP" and "token" are unexplained jargon in the report | Plain explanation and the exact page/command next to each "not connected" source | J1 (report) / J2 (wizard) |

Success = a non-technical user goes from double-click to a useful, correctly ranked Persian list, or, when sites are unreachable, to a clear reason plus working manual links, without typing a command.
