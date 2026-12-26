import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import recheck  # noqa: E402
import route_findings  # noqa: E402
import route_one  # noqa: E402
import run_daily  # noqa: E402
from findings import submit  # noqa: E402
from route_one import RouteError  # noqa: E402
from test_findings import FINDING  # noqa: E402

SKILLS = {"s1": "One.", "s2": "Two."}
SOURCE = "A long enough passage about X, which now drops null keys by default."


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def make_repo(root, name, first_file):
    """A bare repo with one commit on main, and a clone of it."""
    bare, clone = root / f"{name}.git", root / name
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    subprocess.run(["git", "clone", "-q", str(bare), str(clone)], check=True, capture_output=True)
    git(clone, "config", "user.name", "test")
    git(clone, "config", "user.email", "test@localhost")
    git(clone, "switch", "-q", "-C", "main")
    (clone / first_file).parent.mkdir(parents=True, exist_ok=True)
    (clone / first_file).write_text("start\n")
    git(clone, "add", ".")
    git(clone, "commit", "-q", "-m", "start")
    git(clone, "push", "-q", "-u", "origin", "main")
    return clone


def candidate(cid, score):
    return {"id": cid, "title": f"T {cid}", "url": f"https://docs.snowflake.com/{cid}",
            "published_at": "2026-01-01", "score": score, "excerpt": ""}


@pytest.fixture
def brain(tmp_path, monkeypatch):
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / "ana")],
                   check=True)
    (tmp_path / "signers").write_text(f"ana {(tmp_path / 'ana.pub').read_text()}")
    (tmp_path / "skills.json").write_text(json.dumps(SKILLS))
    (tmp_path / "owners.json").write_text(json.dumps({"s1": "ana", "s2": "ben"}))
    (tmp_path / "inbox").mkdir()
    findings = make_repo(tmp_path, "findings-repo", "findings/.gitkeep")
    skills = make_repo(tmp_path, "skills-repo", "skills/s1/SKILL.md")
    monkeypatch.setattr(route_one, "INBOX_DIR", tmp_path / "inbox")
    monkeypatch.setattr(route_one, "PROPOSALS_DIR", tmp_path / "proposals")
    monkeypatch.setattr(route_one, "SKILLS_FILE", tmp_path / "skills.json")
    monkeypatch.setattr(route_one, "SKILLS_REPO", skills)
    monkeypatch.setattr(route_one, "get_source", lambda c: (SOURCE, "page"))
    monkeypatch.setattr(route_findings, "FINDINGS_DIR", findings / "findings")
    monkeypatch.setattr(route_findings, "ALLOWED_SIGNERS", tmp_path / "signers")
    monkeypatch.setattr(route_findings, "OWNERS_FILE", tmp_path / "owners.json")
    monkeypatch.setattr(recheck, "STATE_FILE", tmp_path / "recheck.json")
    monkeypatch.setattr(run_daily, "FINDINGS_REPO", findings)
    monkeypatch.setattr(run_daily, "SKILLS_REPO", skills)
    monkeypatch.setattr(run_daily, "LAST_FINDINGS", tmp_path / ".last")
    sent, calls = [], []
    monkeypatch.setattr(run_daily, "notify", sent.append)

    def coco(prompt):
        calls.append(prompt)
        ids = [json.loads(line)["id"] for line in prompt.splitlines() if line.startswith('{"id"')]
        if ids:
            return json.dumps({"groups": [{"ids": [i], "skill": "s1", "relation": "single",
                                           "claim": "C.", "reason": "R."} for i in ids]})
        return json.dumps({"skill": "s2", "claim": "X drops null keys.",
                           "quote": "X, which now drops null keys", "conditions": "", "reason": "R"})
    monkeypatch.setattr(route_one, "ask_coco", coco)
    return SimpleNamespace(root=tmp_path, sent=sent, calls=calls)


def add_candidate(brain, cid, score=1):
    (brain.root / "inbox" / f"{cid}.json").write_text(json.dumps(candidate(cid, score)))


def add_finding(brain, claim="X drops null keys."):
    repo = brain.root / "findings-repo"
    submit({**FINDING, "claim": claim}, brain.root / "ana", repo / "findings")
    git(repo, "add", "findings")
    git(repo, "commit", "-q", "-m", "finding")
    git(repo, "push", "-q")


def branch_files(brain):
    return git(brain.root / "skills-repo.git", "ls-tree", "-r", "--name-only", "proposals").splitlines()


def test_both_sources_reach_one_branch(brain):
    add_candidate(brain, "a" * 12)
    add_finding(brain)
    assert run_daily.main([]) == 0
    files = branch_files(brain)
    assert f"proposals/{'a' * 12}.json" in files and "proposals/findings.json" in files
    page = next(f for f in files if f.startswith("proposals/review/"))
    text = git(brain.root / "skills-repo.git", "show", f"proposals:{page}")
    assert "[single_author] s1, for ana" in text and "[documented] s2, for ben" in text
    assert git(brain.root / "skills-repo.git", "ls-tree", "-r", "--name-only", "main") \
        == "skills/s1/SKILL.md"
    assert brain.sent == [2]


def test_second_run_costs_nothing_and_sends_nothing(brain):
    add_candidate(brain, "a" * 12)
    add_finding(brain)
    run_daily.main([])
    calls = len(brain.calls)
    assert run_daily.main([]) == 0
    assert len(brain.calls) == calls and brain.sent == [2]


def test_unreadable_page_does_not_block_and_limit_holds(brain, monkeypatch):
    for i, score in enumerate((9, 8, 7, 6)):
        add_candidate(brain, str(i) * 12, score)

    def get_source(c):
        if c["score"] == 9:
            raise RouteError("no text")
        return SOURCE, "page"
    monkeypatch.setattr(route_one, "get_source", get_source)
    assert run_daily.route_candidates(2) == 0
    assert sorted(p.stem[0] for p in (brain.root / "proposals").glob("*.json")) == ["1", "2"]


def test_coco_failure_is_reported_and_retried(brain, monkeypatch):
    add_candidate(brain, "a" * 12)
    good = route_one.ask_coco

    def down(prompt):
        raise RouteError("CoCo failed")
    monkeypatch.setattr(route_one, "ask_coco", down)
    assert run_daily.main([]) == 1 and brain.sent == []
    monkeypatch.setattr(route_one, "ask_coco", good)
    assert run_daily.main([]) == 0 and brain.sent == [1]


def test_merged_branch_restarts_from_main_and_owner_commits_survive(brain, tmp_path):
    add_candidate(brain, "a" * 12)
    run_daily.main([])
    owner = tmp_path / "owner"
    subprocess.run(["git", "clone", "-q", str(brain.root / "skills-repo.git"), str(owner)], check=True)
    git(owner, "config", "user.name", "o")
    git(owner, "config", "user.email", "o@localhost")
    git(owner, "switch", "-q", "proposals")
    (owner / "skills/s1/SKILL.md").write_text("approved\n")
    git(owner, "commit", "-qam", "approve")
    git(owner, "push", "-q")
    add_candidate(brain, "b" * 12)      # not merged yet: the router adds to the branch
    assert run_daily.main([]) == 0
    assert git(brain.root / "skills-repo.git", "show", "proposals:skills/s1/SKILL.md") == "approved"
    git(owner, "pull", "-q")
    git(owner, "switch", "-q", "main")
    git(owner, "merge", "-q", "--no-ff", "--no-edit", "proposals")
    git(owner, "push", "-q")
    add_candidate(brain, "c" * 12)      # merged: the router starts again from main
    assert run_daily.main([]) == 0
    assert git(brain.root / "skills-repo.git", "rev-list", "--count", "main..proposals") == "1"


def test_decisions_file_is_created_once_and_kept(brain, tmp_path):
    add_candidate(brain, "a" * 12)
    run_daily.main([])
    assert "proposals/decisions.md" in branch_files(brain)
    owner = tmp_path / "owner"
    subprocess.run(["git", "clone", "-q", "-b", "proposals", str(brain.root / "skills-repo.git"),
                    str(owner)], check=True)
    git(owner, "config", "user.name", "o")
    git(owner, "config", "user.email", "o@localhost")
    with (owner / "proposals/decisions.md").open("a") as f:
        f.write(f"| {'a' * 12} | refused | Too vague. | 2026-12-26 |\n")
    git(owner, "commit", "-qam", "refuse")
    git(owner, "push", "-q")
    add_candidate(brain, "b" * 12)
    run_daily.main([])
    text = git(brain.root / "skills-repo.git", "show", "proposals:proposals/decisions.md")
    assert "Too vague." in text and text.count("# Decisions") == 1
    assert "a" * 12 not in brain.calls[-1]      # refused: no longer a known claim


def test_second_candidate_of_a_run_is_compared_with_the_first(brain, monkeypatch):
    add_candidate(brain, "a" * 12, 2)
    add_candidate(brain, "b" * 12, 1)
    first = route_one.ask_coco

    def coco(prompt):
        answer = json.loads(first(prompt))
        seen = f"[{'a' * 12}]" in prompt      # its own URL holds the bare id
        return json.dumps({**answer, "overlap": "duplicate" if seen else "none",
                           "related": ["a" * 12] if seen else [], "overlap_reason": "Same fact."})
    monkeypatch.setattr(route_one, "ask_coco", coco)
    assert run_daily.main([]) == 0 and brain.sent == [2]     # flagged, not dropped
    page = next(f for f in branch_files(brain) if f.startswith("proposals/review/"))
    text = git(brain.root / "skills-repo.git", "show", f"proposals:{page}")
    assert "- Overlap: none, compared with 0 of 0 known claims" in text
    assert "- **Overlap: duplicate**, compared with 1 of 1 known claims. Same fact." in text
    assert f"  - {'a' * 12} (pending, s2): X drops null keys." in text


def test_failed_push_is_retried(brain, monkeypatch):
    add_candidate(brain, "a" * 12)
    real = run_daily.git

    def broken(repo, *args, **kw):
        if args[0] == "commit":
            raise RouteError("no identity")
        return real(repo, *args, **kw)
    monkeypatch.setattr(run_daily, "git", broken)
    assert run_daily.main([]) == 1
    monkeypatch.setattr(run_daily, "git", real)
    assert run_daily.main([]) == 0 and brain.sent == [1]
