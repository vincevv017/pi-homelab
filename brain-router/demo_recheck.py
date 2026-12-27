#!/usr/bin/env python3
"""Demo: two outdated claims, from the check to the zips, on a temporary skills repository.

    demo_recheck.py                                       simulated CoCo and simulated pages
    demo_recheck.py --real                                real pages, real CoCo (2 calls)
    demo_recheck.py --real --copy ~/brain/skills-repo     on a copy of your real skills

Staged: the claims are added by this script as if they had been approved earlier, and the
owner's answers are scripted. The facts are public: both features were in preview, then became
generally available. The first claim is given its documentation page, as if that page had the
preview banner on the day it was approved. Nothing outside the temporary folder is written.
"""

import argparse
import json
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

import known_claims
import pages
import recheck
import route_findings
import route_one
import run_daily

DOCS = "https://docs.snowflake.com/en"
TOOL, SDK, SDK_GA = "00000000de01", "00000000de02", "00000000de03"
SKILL = "acme-agents"

TOOL_QUOTE = "The Cortex Agent code execution tool is now in public preview."
TOOL_URL = f"{DOCS}/release-notes/2026/other/2026-08-20-cortex-agents-code-execution-tool-preview"
TOOL_DOC = f"{DOCS}/user-guide/snowflake-cortex/cortex-agents-code-execution-tool"
SDK_QUOTE = "The Cortex Agent SDK is now available in Public Preview for Python and TypeScript."
SDK_URL = f"{DOCS}/release-notes/2026/other/2026-10-13-cortex-agent-sdk-preview"
SDK_GA_URL = f"{DOCS}/release-notes/2026/other/2026-11-18-cortex-agent-sdk-ga"

CLAIMS = [
    (TOOL, TOOL_URL, TOOL_DOC, TOOL_QUOTE,
     "The Cortex Agent code execution tool is in public preview. Conditions: Preview."),
    (SDK, SDK_URL, "", SDK_QUOTE,
     "The Cortex Agent SDK is in public preview for Python and TypeScript. Conditions: Preview."),
]
NEWS = {"id": SDK_GA, "title": "Nov 18, 2026: Cortex Agent SDK (General availability)",
        "url": SDK_GA_URL, "published_at": "2026-11-18", "score": 9, "excerpt": ""}
NEW_LINE = ("- The Cortex Agent SDK is generally available for Python and TypeScript. "
            f"Evidence: documented, {SDK}.\n")

FAKE_PAGES = {
    TOOL_URL: TOOL_QUOTE,
    TOOL_DOC: "The code execution tool runs Python in a sandbox. It is generally available.",
    SDK_URL: SDK_QUOTE,
    SDK_GA_URL: "The Cortex Agent SDK is now generally available for Python and TypeScript."}


def fake_page(url):
    if url not in FAKE_PAGES:   # a real claim of a copy: left alone
        raise pages.RouteError(f"not simulated: {url}")
    text = FAKE_PAGES[url] + " Some more text to fill this simulated page." * 6
    return BeautifulSoup(f"<article><h1>Page</h1><p>{text}</p></article>", "html.parser")


def fake_coco(prompt):
    if "KNOWN CLAIMS" not in prompt:
        return json.dumps({"verdict": "changed", "quote": "It is generally available.",
                           "reason": "The page no longer says preview."})
    return json.dumps({"skill": SKILL, "claim": "The Cortex Agent SDK is generally available.",
                       "quote": FAKE_PAGES[SDK_GA_URL], "conditions": "", "reason": "Agents.",
                       "overlap": "supersedes", "related": [SDK],
                       "overlap_reason": "It left preview."})


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=demo",
                           "-c", "user.email=demo@localhost", *args],
                          check=True, capture_output=True, text=True).stdout


def owner(clone, message, changes):
    """Commit on main and push, as the owner does on the laptop."""
    git(clone, "fetch", "-q", "origin")
    git(clone, "switch", "-q", "--discard-changes", "-C", "main", "origin/main")
    for name, change in changes.items():
        path = clone / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(change(path.read_text(encoding="utf-8") if path.exists() else ""),
                        encoding="utf-8")
    git(clone, "add", ".")
    git(clone, "commit", "-q", "-m", message)
    git(clone, "push", "-q", "origin", "main")


def zip_text(brain, name):
    """Build the zips as in step G.2, and return the skill inside the newest one."""
    git(route_one.SKILLS_REPO, "fetch", "-q", "origin")
    out = brain / name
    subprocess.run(["bash", str(Path(__file__).with_name("build_zips.sh")),
                    str(route_one.SKILLS_REPO), str(out)], check=True, capture_output=True)
    with zipfile.ZipFile(next(out.glob(f"{SKILL}-*.zip"))) as archive:
        return archive.read(f"{SKILL}/SKILL.md").decode()


def setup(brain, copy):
    bare, clone = brain / "skills.git", brain / "owner"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    if copy:   # only main, read from the clone's last fetch
        git(copy, "push", "-q", str(bare), "refs/remotes/origin/main:refs/heads/main")
    subprocess.run(["git", "clone", "-q", str(bare), str(clone)], check=True, capture_output=True)
    if not copy:
        git(clone, "switch", "-q", "-C", "main")
        (clone / "README.md").write_text("Demo\n")
        git(clone, "add", ".")
        git(clone, "commit", "-q", "-m", "start")
        git(clone, "push", "-q", "-u", "origin", "main")
    lines = "".join(f"- {text} Evidence: documented, {cid}.\n" for cid, *_, text in CLAIMS)
    changes = {f"skills/{SKILL}/SKILL.md": lambda old: f"{old.rstrip()}\n{lines}".lstrip()}
    for cid, url, doc, quote, _ in CLAIMS:
        data = {"id": cid, "status": "to_review", "url": url, "source_text": "page", "doc_url": doc,
                "routed_at": "2026-10-20T08:30:00+00:00", "answer": {"quote": quote}}
        changes[f"proposals/{cid}.json"] = lambda old, data=data: json.dumps(data, indent=2)
    owner(clone, "Staged: two claims approved in the past", changes)
    subprocess.run(["git", "clone", "-q", str(bare), str(brain / "skills-repo")], check=True)
    for key, value in (("user.name", "demo-router"), ("user.email", "demo@localhost")):
        git(brain / "skills-repo", "config", key, value)
    (brain / "inbox").mkdir()
    (brain / "inbox" / f"{SDK_GA}.json").write_text(json.dumps(NEWS))
    route_one.BRAIN_DIR, route_one.INBOX_DIR = brain, brain / "inbox"
    route_one.PROPOSALS_DIR = brain / "proposals"
    route_one.SKILLS_REPO = run_daily.SKILLS_REPO = brain / "skills-repo"
    if not copy:   # a copy has lab claims, and their findings are only read
        route_findings.FINDINGS_DIR = brain / "findings"
    recheck.STATE_FILE = brain / "recheck.json"
    return clone


def morning(label):
    print(f"\n{label}", flush=True)
    start = time.monotonic()
    # The real claims of a copy are not due: only the staged ones are old enough.
    errors = run_daily.route_candidates(1) + run_daily.recheck_claims()
    count = run_daily.publish()
    print(f"   {count} item(s) to review, {errors} error(s), {time.monotonic() - start:.1f} s")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--real", action="store_true",
                        help="real pages and real CoCo, uses credits")
    parser.add_argument("--copy", type=Path, help="start from a copy of this skills repository")
    args = parser.parse_args()
    run_daily.log = lambda text: print(f"   {text}", flush=True)
    if not args.real:
        print("(simulated CoCo and pages: the answers are scripted)")
        pages.fetch_page, route_one.ask_coco = fake_page, fake_coco
        route_one.fetch_source = lambda url: pages.text_of(fake_page(url))
    with tempfile.TemporaryDirectory() as tmp:
        brain = Path(tmp)
        clone = setup(brain, args.copy and args.copy.expanduser().resolve())
        skills_repo = route_one.SKILLS_REPO
        before = zip_text(brain, "zips-before")
        print(f"1. Two staged claims are in the zip: {before.count('00000000de0') == 2}")

        errors = morning("2. The morning run: one news item, then the claims that are due")
        page = f"origin/proposals:proposals/review/{date.today().isoformat()}.md"
        git(skills_repo, "fetch", "-q", "origin")
        print("\n3. What the owner reads\n")
        print(git(skills_repo, "show", page))

        print("4. The owner merges, retires the first claim and updates the second (scripted)")
        git(clone, "fetch", "-q", "origin")
        git(clone, "merge", "-q", "--no-ff", "--no-edit", "origin/proposals")
        git(clone, "push", "-q", "origin", "main")
        today = date.today().isoformat()
        owner(clone, "Review: retire one claim, update one", {
            f"skills/{SKILL}/SKILL.md": lambda old: "".join(
                line for line in old.splitlines(keepends=True)
                if TOOL not in line and SDK not in line) + NEW_LINE,
            known_claims.DECISIONS: lambda old: old
            + f"| {TOOL} | retired | The tool left preview | {today} |\n"
            + f"| {SDK} | updated | {SDK_GA}: now generally available | {today} |\n"})

        errors += morning("5. The next morning run: the decisions are applied")
        after = zip_text(brain, "zips-after")
        known = known_claims.load(skills_repo, route_one.PROPOSALS_DIR)
        gone = TOOL not in after and TOOL not in [c["id"] for c in known]
        updated = NEW_LINE.strip() in after
        waiting = [i["id"] for i in recheck.load_state()["claims"].values()
                   if i["open"] and i["id"] in (TOOL, SDK)]
        print(f"\n6. Retired claim gone from the new zip and from CoCo's prompt: {gone}")
        print(f"   Updated claim in the new zip: {updated}")
        print(f"   Staged claims still waiting for the owner: {len(waiting)}")
        print(f"   The zip built before still has the retired claim: {TOOL in before}")
        return 0 if gone and updated and not waiting and not errors else 1


if __name__ == "__main__":
    sys.exit(main())
