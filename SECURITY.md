# Privacy and safety

- Everything stays on your computer: your profile, the jobs found, your notes and your saved/hidden marks. They are kept in the `workspace/` folder (SQLite and JSON). Nothing is uploaded.
- The radar contacts only the job sites listed in the README, plus a font from jsDelivr when you open the report plus the MCP endpoints you connected yourself (`workspace/mcp.json`: one URL and one token per source). Tokens are stored only there, never committed to git, and shown masked in the terminal. To an MCP endpoint the radar sends one thing only: your job-title search phrase (and, for the same source, the ids of postings it reads for their full text).
- Connecting a source is optional and reversible: `python -m jobradar mcp <source> --clear`. A source that is not connected is reported as "not connected" and never contacted.
- `serve` listens on 127.0.0.1 only.
- The radar never applies for a job, never logs in, and never writes to any of these services: MCP tools are called read-only (search, read, count).

To report a problem, open a GitHub issue. Do not post personal data in it.
