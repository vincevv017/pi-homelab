#!/usr/bin/env python3
"""The morning run: route what is new, push the proposals to Git, tell the owners.

    run_daily.py            full run, uses CoCo credits
    run_daily.py --no-coco  only publish the proposals that already exist

Nothing is merged here. Exit code 1 means that something needs a look.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import requests

import route_findings
import route_one
from route_one import RouteError

FINDINGS_REPO = Path(os.environ.get("FINDINGS_REPO", str(route_one.BRAIN_DIR / "findings-repo")))
SKILLS_REPO = Path(os.environ.get("SKILLS_REPO", str(route_one.BRAIN_DIR / "skills-repo")))
MAX_CANDIDATES = int(os.environ.get("MAX_CANDIDATES", "3"))   # CoCo calls per run, at most
NTFY_URL = os.environ.get("NTFY_URL", "")
NTFY_TOKEN = os.environ.get("NTFY_TOKEN", "")
BRANCH = "proposals"
LAST_FINDINGS = route_one.BRAIN_DIR / ".last_findings_commit"


def log(text):
    print(text, file=sys.stderr)


def git(repo, *args, check=True):
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and done.returncode != 0:
        raise RouteError(f"git {args[0]} failed in {repo}: {done.stderr.strip()[-300:]}")
    return done.stdout.strip() if check else done.returncode == 0


def route_candidates(limit):
    """Route the best candidates. Return the number of errors that need a look."""
    skills = json.loads(route_one.SKILLS_FILE.read_text(encoding="utf-8"))
    waiting = [json.loads(p.read_text(encoding="utf-8"))
               for p in route_one.INBOX_DIR.glob("*.json")
               if not (route_one.PROPOSALS_DIR / p.name).exists()]
    waiting.sort(key=lambda c: (c["score"], c["published_at"]), reverse=True)
    asked = errors = 0
    for candidate in waiting:
        if asked == limit:
            break
        try:
            source, kind = route_one.get_source(candidate)
        except RouteError as exc:   # an unreadable page must not block the others
            log(f"SKIPPED {candidate['id']}: {exc}")
            continue
        asked += 1
        try:
            prompt = route_one.build_prompt(candidate, source, skills)
            answer = route_one.parse_answer(route_one.ask_coco(prompt))
            problems = route_one.check_answer(answer, source, skills)
            proposal, _ = route_one.save_proposal(candidate, answer, problems, kind)
            log(f"{proposal['status']} {candidate['id']}: {candidate['title']}")
        except RouteError as exc:
            log(f"ERROR {candidate['id']}: {exc}")
            errors += 1
    return errors


def route_new_findings():
    """Regroup the findings only if somebody pushed since the last good run."""
    git(FINDINGS_REPO, "pull", "--ff-only", "--quiet")
    head = git(FINDINGS_REPO, "rev-parse", "HEAD")
    if LAST_FINDINGS.exists() and LAST_FINDINGS.read_text().strip() == head:
        log("No new finding.")
        return 0
    if route_findings.main([]) != 0:
        return 1
    LAST_FINDINGS.write_text(head)
    return 0


def quoted(text):
    return " ".join(str(text).split())


def review_page(new_candidates, findings):
    """What the owners read. The JSON files next to it hold the details."""
    owners = json.loads(route_findings.OWNERS_FILE.read_text(encoding="utf-8"))
    lines = [f"# To review, {date.today().isoformat()}", ""]
    for p in findings:
        lines += [f"## [{p['status']}] {p['skill']}, for {p['owner']}", "",
                  quoted(p["claim"] or "Findings disagree: the owner decides."), "",
                  f"- Why: {quoted(p['reason'])}"]
        lines += [f"- {f['author']} ({f['id']}, lab {f['lab']['reproduced_on']}): "
                  f"{quoted(f['claim'])} Conditions: {quoted(f['conditions'])}"
                  for f in p["findings"]]
        lines.append("")
    for p in new_candidates:
        answer = p["answer"]
        lines += [f"## [documented] {answer['skill']}, for {owners[answer['skill']]}", "",
                  quoted(answer["claim"]), "",
                  f"- Quote: \"{quoted(answer['quote'])}\"",
                  f"- Conditions: {quoted(answer['conditions']) or 'none stated'}",
                  f"- Source: {p['url']} ({p['id']})", ""]
    return "\n".join(lines)


def publish():
    """Commit the new proposals on the proposals branch. Return how many need a review."""
    git(SKILLS_REPO, "fetch", "--quiet", "--prune", "origin")
    base = "origin/main"
    remote = f"origin/{BRANCH}"
    # Keep adding to the branch until its owner merges it, then start again from main.
    if (git(SKILLS_REPO, "rev-parse", "--verify", "--quiet", remote, check=False)
            and not git(SKILLS_REPO, "merge-base", "--is-ancestor", remote, base, check=False)):
        base = remote
    git(SKILLS_REPO, "switch", "--quiet", "--discard-changes", "-C", BRANCH, base)
    git(SKILLS_REPO, "clean", "-fdq", "proposals")   # leftovers of a run that failed

    target = SKILLS_REPO / "proposals"
    target.mkdir(exist_ok=True)
    new, findings = [], []
    for path in sorted(route_one.PROPOSALS_DIR.glob("*.json")):
        copy = target / path.name
        if copy.exists() and copy.read_bytes() == path.read_bytes():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if path.name == "findings.json":
            findings = data["proposals"]
        elif data["status"] == "to_review":
            new.append(data)
        else:
            continue   # rejected and nothing_to_keep stay on the router
        shutil.copyfile(path, copy)
    if not new and not findings:
        return 0
    page = target / "review" / f"{date.today().isoformat()}.md"
    page.parent.mkdir(exist_ok=True)
    text = review_page(new, findings)
    if page.exists():   # a second run on the same day
        text = page.read_text(encoding="utf-8") + "\n" + text
    page.write_text(text, encoding="utf-8")
    count = len(new) + len(findings)
    git(SKILLS_REPO, "add", "proposals")
    git(SKILLS_REPO, "commit", "--quiet", "-m", f"Proposals {date.today()}: {count} to review")
    git(SKILLS_REPO, "push", "--quiet", "origin", BRANCH)
    return count


def notify(count):
    """Only a count is sent: the content stays in Git."""
    if not NTFY_URL:
        log("NTFY_URL is empty: no push sent.")
        return
    try:
        resp = requests.post(NTFY_URL, data=f"{count} proposal(s) on branch {BRANCH}".encode(),
                             headers={"Authorization": f"Bearer {NTFY_TOKEN}",
                                      "Title": "Brain: review needed", "Tags": "brain"},
                             timeout=15)
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise RouteError(f"ntfy push failed: {exc}") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-coco", action="store_true", help="publish only, no CoCo call")
    args = parser.parse_args(argv)
    errors = 0
    steps = [] if args.no_coco else [lambda: route_candidates(MAX_CANDIDATES), route_new_findings]
    for step in steps:   # one source failing must not stop the other, nor the review
        try:
            errors += step()
        except RouteError as exc:
            log(f"ERROR: {exc}")
            errors += 1
    try:
        count = publish()
        log(f"{count} new proposal(s) to review.")
        if count:
            notify(count)
    except RouteError as exc:
        log(f"ERROR: {exc}")
        errors += 1
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
