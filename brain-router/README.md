# Brain router

A small "company brain" for a consulting firm, on two Raspberry Pis and Snowflake. Public release notes and signed lab findings go in, CoCo sorts them, a person approves, and versioned skills come out.

**Status: prototype.** It ran end to end on the two Pis on 25 December 2026, with the real CoCo CLI. The overlap check came after that run, and was tried on Pi 2 with one known duplicate. The recheck of approved claims was forced once on Pi 2, and retirement was staged on a temporary copy. It has not run unattended for long yet. Follow [guide.md](./guide.md) to install it.

| File | Role |
|---|---|
| [`candidate_export.py`](../snowflake-notifier/candidate_export.py), in the notifier folder | Notifier: export the news to the inbox |
| `route_one.py` | Route one news item: fetch the page, ask CoCo, check the quote |
| `known_claims.py` | List the approved claims and pending proposals, to flag overlaps |
| `findings.py`, `submit_finding.py` | Consultant: lab gate, signature, denylist |
| `route_findings.py` | Group the findings, count the authors, show contradictions |
| `recheck.py`, `pages.py` | Check the approved claims again, and ask the owner to confirm, update or retire them |
| `run_daily.py` | The morning run: all of the above, then Git branch and ntfy |
| `seed_skills.py`, `build_zips.sh` | Create the first skills, build the zips |
| `skills.json`, `owners.json` | Skills and owners, with fictitious names |
| `systemd/`, `brain-router.env.example` | Units and configuration for Pi 2 |
| `demo.py`, `demo_recheck.py`, `tests/` | Ana, Ben and Chloe with invented findings, two staged outdated claims, and the tests |

Findings, proposals, skills, zips and tokens never belong in this public repository.
