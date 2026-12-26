"""What the brain already knows: approved claims, and news proposals waiting for review.

Read from the router's clone of the skills repository, never written.
    approved  a line of skills/*/SKILL.md on main, "- <claim> Evidence: <kind>, <id>."
    pending   a news proposal on the proposals branch, or routed but not pushed yet
A proposal that reached main was reviewed: it is approved if a SKILL.md cites it, else refused.
One line is one claim, even if it cites several ids. Its first id names it.
"""

import json
import re
import subprocess
from pathlib import Path

MAX_KNOWN = 30          # claims in one prompt, the closest to the candidate first
MAX_CLAIM_CHARS = 1000  # per claim, conditions included
DECISIONS = "proposals/decisions.md"

MAIN, PROPOSALS = "origin/main", "origin/proposals"
PROPOSAL_FILE = re.compile(r"proposals/([0-9a-f]{12})\.json")
DECISION = re.compile(r"^\|\s*([0-9a-f]{12})\s*\|\s*(approved|refused|confirmed|updated|retired)"
                      r"\s*\|(.*)$", re.MULTILINE | re.IGNORECASE)


def git(repo, *args):
    """Return the output, or None if git fails, for example on a branch that does not exist."""
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def refresh(repo):
    """Get the latest reviews. Return False if the clone could not be updated."""
    return git(repo, "fetch", "--quiet", "--prune", "origin") is not None


def files(repo, ref, folder):
    return (git(repo, "ls-tree", "-r", "--name-only", ref, "--", folder) or "").splitlines()


def parse_skill(text, skill):
    """Return the claims of a SKILL.md. What follows "Evidence:" names people: only ids leave it."""
    claims = []
    for line in text.splitlines():
        claim, found, evidence = line.rpartition(" Evidence: ")
        ids = re.findall(r"\b[0-9a-f]{12}\b", evidence)
        if found and ids and claim.startswith("- "):
            claims.append({"id": ids[0], "ids": ids, "state": "approved", "skill": skill,
                           "kind": evidence.split(",")[0].strip().lower(),
                           "text": claim[2:].strip()})
    return claims


def parse_decisions(text):
    """Return the lines of decisions.md in order: (id, decision, date or "")."""
    return [(m[1], m[2].lower(), (re.findall(r"\d{4}-\d{2}-\d{2}", m[3]) or [""])[-1])
            for m in DECISION.finditer(text or "")]


def decisions(repo, ref=MAIN):
    return parse_decisions(git(repo, "show", f"{ref}:{DECISIONS}"))


def approved(repo):
    """Return the claims of every SKILL.md on main, those marked as retired included."""
    known = {}
    for path in files(repo, MAIN, "skills"):
        if path.endswith("/SKILL.md"):
            for claim in parse_skill(git(repo, "show", f"{MAIN}:{path}") or "", path.split("/")[1]):
                if claim["id"] in known:   # two lines with the same evidence
                    known[claim["id"]]["text"] += f" {claim['text']}"
                else:
                    known[claim["id"]] = claim
    return list(known.values())


def retired(repo):
    """Return the ids whose last decision on main is "retired"."""
    last = {cid: decision for cid, decision, _ in decisions(repo)}
    return {cid for cid, decision in last.items() if decision == "retired"}


def pending_claim(text):
    try:
        data = json.loads(text)
        if data["status"] != "to_review":
            return None
        answer = data["answer"]
        claim, conditions = answer["claim"].strip(), answer["conditions"].strip()
        return {"id": data["id"], "ids": [data["id"]], "state": "pending", "skill": answer["skill"],
                "text": f"{claim} Conditions: {conditions}" if conditions else claim}
    except (ValueError, KeyError, TypeError, AttributeError):
        return None   # a damaged file must not stop the router


def load(repo, proposals_dir):
    """Return every known claim, or None if the skills repository cannot be read."""
    if git(repo, "rev-parse", "--verify", "--quiet", MAIN) is None:
        return None
    claims, gone = approved(repo), retired(repo)
    cited = {i for claim in claims for i in claim["ids"]}
    known = [c for c in claims if not gone & set(c["ids"])]

    done = {m[1] for p in files(repo, MAIN, "proposals") if (m := PROPOSAL_FILE.fullmatch(p))}
    for ref in (MAIN, PROPOSALS):
        done |= {cid for cid, decision, _ in decisions(repo, ref) if decision == "refused"}
    waiting = {m[1]: git(repo, "show", f"{PROPOSALS}:{p}") or ""
               for p in files(repo, PROPOSALS, "proposals")
               if (m := PROPOSAL_FILE.fullmatch(p)) and m[1] not in done}
    for path in sorted(Path(proposals_dir).glob("*.json")):   # routed since the last push
        if re.fullmatch(r"[0-9a-f]{12}", path.stem) and path.stem not in done:
            waiting.setdefault(path.stem, path.read_text(encoding="utf-8"))
    for text in waiting.values():
        if (claim := pending_claim(text)) and claim["id"] not in cited:
            known.append(claim)
    return known


def words(text):
    return set(re.findall(r"[a-z0-9_]{4,}", text.lower()))


def closest(known, candidate, source, limit=MAX_KNOWN):
    """Keep the claims that share most words with the title, then with the page."""
    title, page = words(candidate["title"]), words(source)

    def score(claim):
        mine = words(claim["text"])
        return len(mine & title), len(mine & page) / max(len(mine), 1)
    return sorted(known, key=score, reverse=True)[:limit]


def as_prompt(claims):
    """One line per claim. Pending claims come from web pages, so they are untrusted too."""
    lines = []
    for c in claims:
        text = " ".join(re.sub(r"</?(known|source)>", "", c["text"]).split())
        lines.append(f"[{c['id']}] {c['skill']}, {c['state']}: {text[:MAX_CLAIM_CHARS]}")
    return "\n".join(lines) or "(none)"
