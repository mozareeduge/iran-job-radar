# Contributing

Welcome: issues and pull requests in Persian or English.

**Add a company careers page:** edit `jobradar/data/companies.json` and add `name`, `name_fa`, `sector`, `url`. The URL must open (HTTP 200) on the day you add it. Put that date in the pull request.

**Add a job site:** open an issue first. Two ways in: (a) connect it through an MCP that already exists for it — add its id, names and rules to `jobradar/mcpsources.py` (`SPECS`), put the token in `workspace/mcp.json`, done; (b) write a crawler unit like the ones in `jobradar/collectors.py`. Either way, say whether the site's terms allow it and whether it needs a login. The radar never logs in to a site, never gets around a block, and asks for one page at a time with a pause between requests.

**Code:** run `python -m pytest -q` before you open a pull request. Every score must come with a reason a person can read, in both languages (`rank.py`).
