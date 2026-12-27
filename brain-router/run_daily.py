#!/usr/bin/env python3
"""The morning run: route what is new, recheck what is old, push to Git, tell the owners.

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
from datetime import date, timedelta
from pathlib import Path

import requests

import known_claims
import recheck
import route_findings
import route_one
from route_one import RouteError

FINDINGS_REPO = Path(os.environ.get("FINDINGS_REPO", str(route_one.BRAIN_DIR / "findings-repo")))
SKILLS_REPO = route_one.SKILLS_REPO
MAX_CANDIDATES = int(os.environ.get("MAX_CANDIDATES", "3"))   # CoCo calls per run, at most
NTFY_URL = os.environ.get("NTFY_URL", "")
NTFY_TOKEN = os.environ.get("NTFY_TOKEN", "")
BRANCH = "proposals"
DECISIONS_HEADER = """# Decisions

One line per decision, added at the end by the owner. Always write the reason of a refusal or a
retirement. For a new proposal: approved or refused. For a recheck: confirmed, updated or retired.

| id | decision | reason | date (YYYY-MM-DD) |
|---|---|---|---|
"""
TABLE = "proposals/recheck.md"
TABLE_DAYS = 7   # confirmations alone are published at most this often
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
    if not known_claims.refresh(SKILLS_REPO):
        log(f"WARNING: could not update {SKILLS_REPO}, overlaps may be missed")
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
            proposal = route_one.route(candidate, source, kind, skills)
            route_one.save_proposal(proposal)   # the next candidate is compared with it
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


def recheck_claims():
    """Check the approved claims that are due. A bug here must not stop the other steps."""
    try:
        if not known_claims.refresh(SKILLS_REPO):
            log(f"WARNING: could not update {SKILLS_REPO}, decisions may be missed")
        state = recheck.load_state()
        try:
            return recheck.run(state, log=log)[0]
        finally:
            recheck.save_state(state)
    except RouteError:
        raise
    except Exception as exc:
        raise RouteError(f"recheck failed: {type(exc).__name__}: {exc}") from exc


def quoted(text):
    return " ".join(str(text).split())


def overlap_lines(overlap):
    """The router's note on what the brain already says. The owner decides."""
    if not overlap:   # routed before version 0.5
        return []
    if overlap["type"] == "not_checked":
        return ["- Overlap: not checked, the skills repository was not readable"]
    seen = f"compared with {overlap['compared_with']} of {overlap['known']} known claims"
    if overlap["type"] == "unusable":
        head = f"- Overlap: CoCo's answer is not usable ({quoted(overlap['problem'])}), {seen}"
    elif overlap["type"] == "none":
        return [f"- Overlap: none, {seen}"]
    else:
        head = f"- **Overlap: {overlap['type']}**, {seen}. {quoted(overlap['reason'])}"
    return [head] + [f"  - {c['id']} ({c['state']}, {c['skill']}): {quoted(c['text'])}"
                     for c in overlap["related"]]


def recheck_lines(item, owner):
    """One approved claim that waits for its owner."""
    entry = item["open"]
    title = "recheck due" if entry["kind"] == "due" else f"recheck: {entry['kind']}"
    lines = [f"## [{title}] {item['skill']}, for {owner}", "",
             f"{quoted(item['text'])} ({', '.join(item['ids'])})", ""]
    if entry["shown_on"]:
        lines.append(f"- Reminder: waiting since {entry['since']}")
    if entry["kind"] == "due":
        lines.append(f"- Lab last run on {entry['ran_on']}. "
                     f"Run it again: {quoted(entry['script'])}")
    if finding := entry.get("finding"):
        lines.append(f"- {finding['author']} ({finding['id']}, "
                     f"lab {finding['lab']['reproduced_on']}): {quoted(finding['claim'])} "
                     f"Conditions: {quoted(finding['conditions'])} "
                     f"Observed: {quoted(finding['observed'])}")
    if entry.get("news"):
        lines.append(f"- News {entry['news']}: {quoted(entry['news_claim'])}")
    for label, key in (("What changed", "reason"), ("Not usable", "problem"),
                       ("Old quote", "old_quote"), ("New quote", "new_quote"), ("Source", "url")):
        if entry.get(key):
            text = quoted(entry[key])
            lines.append(f"- {label}: " + (f'"{text}"' if "quote" in key else text))
    return lines + [f"- Answer in decisions.md: {item['id']}, confirmed, updated or retired", ""]


def review_page(new_candidates, findings, rechecks=()):
    """What the owners read. The JSON files next to it hold the details."""
    owners = json.loads(route_findings.OWNERS_FILE.read_text(encoding="utf-8"))
    lines = [f"# To review, {date.today().isoformat()}", ""]
    for item in rechecks:
        lines += recheck_lines(item, owners.get(item["skill"], "nobody"))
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
                  f"- Source: {p['url']} ({p['id']})", *overlap_lines(p.get("overlap")), ""]
    return "\n".join(lines)


def write_table(state, target, busy):
    """Write the table of last checks. Alone, it makes a commit at most once a week."""
    text = recheck.table(state)
    if not state["claims"] or (target.exists() and target.read_text(encoding="utf-8") == text):
        return False
    old = date.fromisoformat(state["table_on"]) if state["table_on"] else date.min
    if not busy and target.exists() and date.today() - old < timedelta(days=TABLE_DAYS):
        return False
    target.write_text(text, encoding="utf-8")
    return True


def publish():
    """Commit what is new on the proposals branch. Return how many entries need a review."""
    try:
        state = recheck.load_state()
    except RouteError as exc:   # the recheck step reports it, the proposals still go out
        log(f"WARNING: {exc}")
        state = {"claims": {}, "table_on": ""}
    rechecks = recheck.to_show(state)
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
    count = len(new) + len(findings) + len(rechecks)
    has_table = write_table(state, SKILLS_REPO / TABLE, busy=count > 0)
    if not count and not has_table:
        return 0
    if count:
        page = target / "review" / f"{date.today().isoformat()}.md"
        page.parent.mkdir(exist_ok=True)
        text = review_page(new, findings, rechecks)
        if page.exists():   # a second run on the same day
            text = page.read_text(encoding="utf-8") + "\n" + text
        page.write_text(text, encoding="utf-8")
    decisions = SKILLS_REPO / known_claims.DECISIONS
    if not decisions.exists():
        decisions.write_text(DECISIONS_HEADER, encoding="utf-8")
    git(SKILLS_REPO, "add", "proposals")
    git(SKILLS_REPO, "commit", "--quiet", "-m",
        f"Proposals {date.today()}: {count} to review" if count else "Last checks")
    git(SKILLS_REPO, "push", "--quiet", "origin", BRANCH)
    # Only now: after a failed push, the same entries are written again on the next run.
    for item in rechecks:
        item["open"]["shown_on"] = date.today().isoformat()
    if has_table:
        state["table_on"] = date.today().isoformat()
    if state["claims"]:
        recheck.save_state(state)
    return count


def notify(count):
    """Only a count is sent: the content stays in Git."""
    if not NTFY_URL:
        log("NTFY_URL is empty: no push sent.")
        return
    try:
        text = f"{count} item(s) to review on branch {BRANCH}"
        resp = requests.post(NTFY_URL, data=text.encode(),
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
    steps = [] if args.no_coco else [lambda: route_candidates(MAX_CANDIDATES), route_new_findings,
                                    recheck_claims]
    for step in steps:   # one source failing must not stop the other, nor the review
        try:
            errors += step()
        except RouteError as exc:
            log(f"ERROR: {exc}")
            errors += 1
    try:
        count = publish()
        log(f"{count} new item(s) to review.")
        if count:
            notify(count)
    except RouteError as exc:
        log(f"ERROR: {exc}")
        errors += 1
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
