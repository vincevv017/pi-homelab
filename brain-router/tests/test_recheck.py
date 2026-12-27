import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).parents[1]))
import known_claims  # noqa: E402
import pages  # noqa: E402
import recheck  # noqa: E402
import route_findings  # noqa: E402
import route_one  # noqa: E402
import run_daily  # noqa: E402
from findings import FindingError, check_finding, submit  # noqa: E402
from test_findings import FINDING  # noqa: E402
from test_run_daily import add_candidate, brain, git  # noqa: E402, F401

NEWS, SECOND, TODAY = "a" * 12, "b" * 12, date(2026, 6, 1)
NOTE = "https://docs.snowflake.com/en/release-notes/2026/other/x-preview"
DOC = "https://docs.snowflake.com/en/user-guide/x"
QUOTE = "X is now available in public preview."
OTHER = "X is now generally available in all regions."
FILLER = "Nothing to see in this sentence about other things. " * 6


def html(text, banner=False):
    mark = "<p>Preview Feature — Open</p>" if banner else ""
    return f"<article><h1>X</h1>{mark}<p>{text}</p><p>{FILLER}</p></article>"


@pytest.fixture
def world(brain, monkeypatch):  # noqa: F811
    """One documented claim, approved long ago. Pages, the date and CoCo are simulated."""
    brain.pages, brain.answers, brain.prompts, brain.day = {}, [], [], TODAY
    monkeypatch.setattr(recheck, "today", lambda: brain.day)

    def fetch(url):
        value = brain.pages.get(url)
        if value is None:
            raise pages.RouteError(f"cannot read {url}")
        return BeautifulSoup(value, "html.parser").find("article")
    monkeypatch.setattr(pages, "fetch_page", fetch)

    def coco(prompt):
        brain.prompts.append(prompt)
        return json.dumps(brain.answers.pop(0))
    monkeypatch.setattr(route_one, "ask_coco", coco)
    brain.pages[NOTE] = html(QUOTE)
    approve(brain, NEWS)
    return brain


def commit(brain, changes):  # noqa: F811
    """What the owner does on main. A value of None removes the file."""
    repo = brain.root / "skills-repo"
    git(repo, "fetch", "-q")
    git(repo, "switch", "-q", "-C", "main", "origin/main")
    for name, text in changes.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "review")
    git(repo, "push", "-q", "origin", "main")


def approve(brain, cid, text="X works. Conditions: none.", **proposal):  # noqa: F811
    skill = git(brain.root / "skills-repo.git", "show", "main:skills/s1/SKILL.md")
    data = {"id": cid, "status": "to_review", "url": NOTE, "source_text": "page",
            "routed_at": "2026-01-01T08:30:00+00:00", "answer": {"quote": QUOTE}, **proposal}
    commit(brain, {"skills/s1/SKILL.md": f"{skill}\n- {text} Evidence: documented, {cid}.\n",
                   f"proposals/{cid}.json": json.dumps(data)})


def decide(brain, *lines):  # noqa: F811
    old = known_claims.git(brain.root / "skills-repo.git", "show", "main:proposals/decisions.md")
    rows = "".join(f"| {cid} | {word} | Because. | {day} |\n" for cid, word, day in lines)
    commit(brain, {"proposals/decisions.md": (old or run_daily.DECISIONS_HEADER) + rows})


def check(brain):  # noqa: F811
    """One recheck step. Return the state of the claims."""
    run_daily.recheck_claims()
    return recheck.load_state()["claims"]


def verdict(word, quote="", reason="The page says something else."):
    return {"verdict": word, "quote": quote, "reason": reason}


def page_text(brain):  # noqa: F811
    bare = brain.root / "skills-repo.git"
    return git(bare, "show", f"proposals:proposals/review/{date.today().isoformat()}.md")


# Documented claims

def test_a_quote_still_there_is_confirmed_without_coco_and_without_a_message(world):
    item = check(world)[NEWS]
    assert item["checked_on"] == "2026-06-01" and item["by"] == "note" and not item["open"]
    assert world.prompts == [] and recheck.to_show(recheck.load_state()) == []


def test_a_claim_checked_recently_is_left_alone(world):
    world.day = date(2026, 1, 20)
    assert check(world)[NEWS]["checked_on"] == "2026-01-01"


def test_a_quote_pushed_far_down_is_still_found(world):
    world.pages[NOTE] = html("New entry. " * 3000 + QUOTE)
    assert check(world)[NEWS]["by"] == "note" and world.prompts == []


@pytest.mark.parametrize("word, quote, opened", [
    ("still_supported", OTHER, None), ("changed", OTHER, "changed"), ("gone", "", "gone")])
def test_a_missing_quote_is_judged_by_coco(world, word, quote, opened):
    world.pages[NOTE] = html(OTHER)
    world.answers = [verdict(word, quote)]
    item = check(world)[NEWS]
    assert (item["open"] or {}).get("kind") == opened and len(world.prompts) == 1
    if not opened:
        assert item["by"] == "coco" and item["quote"] == OTHER
        world.day += timedelta(days=30)     # the new quote is enough from now on
        assert check(world)[NEWS]["by"] == "note" and len(world.prompts) == 1


@pytest.mark.parametrize("answer", [
    verdict("changed", "This sentence is not on the page at all."), verdict("changed", "X"),
    verdict("still_supported"), verdict("maybe", OTHER), {"verdict": "gone", "quote": None}])
def test_an_unusable_answer_goes_to_the_owner_and_confirms_nothing(world, answer):
    world.pages[NOTE] = html(OTHER)
    world.answers = [answer]
    item = check(world)[NEWS]
    assert item["open"]["kind"] == "unclear" and item["checked_on"] == "2026-01-01"


def test_three_failed_runs_in_a_row_are_reported_and_one_is_not(world):
    del world.pages[NOTE]
    assert not check(world)[NEWS]["open"] and not check(world)[NEWS]["open"]
    world.pages[NOTE] = html(QUOTE)
    assert check(world)[NEWS]["fails"] == 0
    world.day += timedelta(days=30)
    world.pages[NOTE] = "<article><h1>X</h1><p>Loading</p></article>"   # nearly empty
    check(world), check(world)
    entry = check(world)[NEWS]["open"]
    assert entry["kind"] == "page unreadable" and "characters" in entry["reason"]
    assert world.prompts == []


@pytest.mark.parametrize("cid, change, why", [
    (SECOND, {"source_text": "feed excerpt"}, "feed excerpt"), (SECOND, {"url": ""}, "missing")])
def test_what_cannot_be_checked_is_reported_once(world, cid, change, why):
    approve(world, cid, **change)
    entry = check(world)[cid]["open"]
    assert why in entry["reason"]
    assert run_daily.publish() == 1 and "cannot be checked automatically" in page_text(world)
    world.day += timedelta(days=300)
    check(world)
    assert SECOND not in [i["id"] for i in recheck.to_show(recheck.load_state())]


def test_coco_down_is_an_error_and_the_claim_stays_due(world, monkeypatch):
    world.pages[NOTE] = html(OTHER)

    def down(prompt):
        raise pages.RouteError("CoCo failed")
    monkeypatch.setattr(route_one, "ask_coco", down)
    assert run_daily.recheck_claims() == 1
    item = recheck.load_state()["claims"][NEWS]
    assert not item["open"] and item["checked_on"] == "2026-01-01" and item["fails"] == 0


def test_the_two_caps_and_the_oldest_first(world, monkeypatch):
    ids = [f"{i:012x}" for i in range(1, 7)]
    for n, cid in enumerate(ids):
        approve(world, cid, routed_at=f"2025-0{n + 1}-01T08:30:00+00:00")
    world.pages[NOTE] = html(OTHER)
    world.answers = [verdict("gone"), verdict("gone")]
    fetched = []
    real = pages.fetch_page
    monkeypatch.setattr(pages, "fetch_page", lambda url: fetched.append(url) or real(url))
    items = check(world)
    assert len(fetched) == recheck.MAX_RECHECKS and len(world.prompts) == 2
    assert [c for c in items if items[c]["open"]] == ids[:2]


# Preview banner

def test_the_documentation_page_is_checked_instead_of_the_note(world):
    approve(world, SECOND, "X works. Conditions: Preview.", doc_url=DOC)
    world.pages[DOC] = html("How to use X.", banner=True)
    assert check(world)[SECOND]["by"] == "banner"
    world.day += timedelta(days=30)
    world.pages[DOC] = html(OTHER)          # the note itself still says preview
    world.answers = [verdict("still_supported", OTHER)]
    entry = check(world)[SECOND]["open"]    # always for the owner, whatever CoCo thinks
    assert entry["kind"] == "preview banner gone" and "still supported" in entry["reason"]
    decide(world, (SECOND, "updated", "2026-07-02"))
    item = check(world)[SECOND]
    assert (item["url"], item["quote"], item["doc_url"]) == (DOC, OTHER, "") and not item["open"]
    world.day += timedelta(days=60)
    assert check(world)[SECOND]["by"] == "quote" and len(world.prompts) == 1


def test_an_older_claim_gets_its_documentation_page_before_it_is_due(world):
    link = f"<a href='/en/user-guide/y'>y</a> <a href='{DOC}#part'>x</a>"
    world.pages[NOTE] = html(QUOTE + link)
    world.pages["https://docs.snowflake.com/en/user-guide/y"] = html("Another feature.")
    world.pages[DOC] = ("<article><h1>All</h1><p>Text.</p><span id='part'></span><h2>X</h2>"
                        "<p>Preview Feature</p></article>")
    approve(world, SECOND, "X works. Conditions: Preview.")
    world.day = date(2026, 1, 5)
    item = check(world)[SECOND]
    assert item["doc_url"] == f"{DOC}#part" and item["by"] == "approved"


@pytest.mark.parametrize("body, fragment, expected", [
    ("<h1>A</h1><p>Preview Feature — Open</p><h2 id='b'>B</h2><p>Text.</p>", "b", True),
    ("<h1>A</h1><p>Text.</p><h2 id='b'>B</h2><p>Preview Feature</p>", "b", True),
    ("<h1>A</h1><p>Text.</p><h2 id='b'>B</h2><p>Preview Feature</p>", "", False),
    ("<h1>A</h1><h2>C</h2><p>Preview Feature</p><h2 id='b'>B</h2><p>Text.</p>", "b", False),
    ("<h1>A</h1><p>Text.</p>", "b", None),
])
def test_banner(body, fragment, expected):
    assert pages.has_banner(BeautifulSoup(body, "html.parser"), fragment) is expected


def test_routing_a_preview_keeps_its_documentation_page(monkeypatch):
    monkeypatch.setattr(pages, "find_preview_doc", lambda url: DOC)
    assert route_one.preview_doc(NOTE, {"claim": "X.", "conditions": "Preview"}) == DOC
    assert route_one.preview_doc(NOTE, {"claim": "X.", "conditions": ""}) == ""


# News

def add_news(world, kind, cid=SECOND, routed="2026-06-01"):
    route_one.PROPOSALS_DIR.mkdir(exist_ok=True)
    (route_one.PROPOSALS_DIR / f"{cid}.json").write_text(json.dumps({
        "id": cid, "status": "to_review", "url": f"{NOTE}-ga", "routed_at": routed, "doc_url": "",
        "answer": {"skill": "s1", "claim": "X is GA.", "quote": OTHER, "conditions": ""},
        "overlap": {"type": kind, "related": [{"id": NEWS, "state": "approved", "skill": "s1",
                                               "text": "X works."}],
                    "reason": "X left preview.", "problem": "", "compared_with": 1, "known": 1}}))


@pytest.mark.parametrize("kind, raised", [("supersedes", True), ("contradicts", True),
                                          ("extends", False), ("duplicate", False)])
def test_news_that_replaces_a_claim_reopens_it_before_it_is_due(world, kind, raised):
    world.day = date(2026, 1, 5)
    add_news(world, kind)
    entry = check(world)[NEWS]["open"]
    assert bool(entry) is raised and world.prompts == []
    if raised:
        assert entry["kind"] == f"news {kind}" and entry["news"] == SECOND


@pytest.mark.parametrize("word, quote", [("updated", OTHER), ("confirmed", None)])
def test_the_same_news_is_raised_once(world, word, quote):
    add_news(world, "supersedes")
    check(world)
    decide(world, (NEWS, word, "2026-06-01"))
    item = check(world)[NEWS]
    assert not item["open"] and item.get("quote") == quote and not check(world)[NEWS]["open"]


# Lab claims

def lab_claim(world, **change):
    """A signed finding, approved in a skill. Return its id."""
    path = submit({**FINDING, **change}, world.root / "ana", route_findings.FINDINGS_DIR)
    skill = git(world.root / "skills-repo.git", "show", "main:skills/s1/SKILL.md")
    line = f"- X drops null keys. Evidence: lab, ana 2026-01-02, {path.stem}."
    commit(world, {"skills/s1/SKILL.md": f"{skill}\n{line}\n"})
    return path.stem


def test_an_old_lab_is_due_and_names_its_script(world):
    cid = lab_claim(world)
    assert not check(world)[cid]["open"]            # 150 days
    world.day = date(2026, 7, 2)
    assert check(world)[cid]["open"]["kind"] == "due"
    run_daily.publish()
    text = page_text(world)
    assert "## [recheck due] s1, for ana" in text and "Run it again: x.sql" in text
    assert world.prompts == []                      # never sent to CoCo


def test_a_lab_claim_without_its_finding_is_reported_once(world):
    cid = lab_claim(world)
    (route_findings.FINDINGS_DIR / f"{cid}.json").unlink()
    assert "finding is missing" in check(world)[cid]["open"]["reason"]
    decide(world, (cid, "confirmed", "2026-06-01"))
    assert not check(world)[cid]["open"] and not check(world)[cid]["open"]


@pytest.mark.parametrize("result", ["confirms", "contradicts"])
def test_a_new_lab_run_is_shown_and_its_id_in_the_line_restarts_the_clock(world, result):
    cid = lab_claim(world)
    world.day = date(2026, 7, 2)
    check(world)
    new = submit({**FINDING, "lab": {**FINDING["lab"], "reproduced_on": "2026-07-01"},
                  "rechecks": {"id": cid, "result": result}},
                 world.root / "ana", route_findings.FINDINGS_DIR).stem
    assert check(world)[cid]["open"]["kind"] == f"lab {result}"
    run_daily.publish()
    assert f"## [recheck: lab {result}] s1, for ana" in page_text(world)
    skill = git(world.root / "skills-repo.git", "show", "main:skills/s1/SKILL.md")
    commit(world, {"skills/s1/SKILL.md": skill.replace(f"{cid}.", f"{cid}, {new}.") + "\n"})
    item = check(world)[cid]
    assert item["checked_on"] == "2026-07-01" and item["by"] == "lab" and not item["open"]
    known = known_claims.load(route_one.SKILLS_REPO, route_one.PROPOSALS_DIR)
    assert [c["id"] for c in known] == [NEWS, cid]  # still one claim, not two


def test_a_recheck_finding_is_not_grouped_by_coco(world):
    submit({**FINDING, "rechecks": {"id": "c" * 12, "result": "confirms"}},
           world.root / "ana", route_findings.FINDINGS_DIR)
    assert route_findings.main([]) == 0 and world.prompts == []


@pytest.mark.parametrize("value", ["c" * 12, {"id": "x", "result": "confirms"},
                                   {"id": "c" * 12, "result": "maybe"}, None])
def test_the_gate_checks_the_recheck_field(value):
    with pytest.raises(FindingError):
        check_finding({**FINDING, "rechecks": value})


# The owner

def outdated(world):
    world.pages[NOTE] = html(OTHER)
    world.answers = [verdict("changed", OTHER)]
    assert check(world)[NEWS]["open"]


def test_the_entry_on_the_page_the_reminder_and_no_second_check(world, monkeypatch):
    outdated(world)
    assert run_daily.publish() == 1
    text = page_text(world)
    for part in ("## [recheck: changed] s1, for ana", f'- Old quote: "{QUOTE}"',
                 f'- New quote: "{OTHER}"', "- What changed: The page says something else.", NOTE):
        assert part in text
    check(world)
    assert run_daily.publish() == 0 and len(world.prompts) == 1
    state = recheck.load_state()
    state["claims"][NEWS]["open"]["shown_on"] = "2026-05-18"      # 14 days before
    recheck.save_state(state)
    assert run_daily.publish() == 1 and "- Reminder: waiting since 2026-06-01" in page_text(world)


def test_a_failed_push_does_not_lose_the_entry(world, monkeypatch):
    outdated(world)
    real = run_daily.git

    def broken(repo, *args, **kw):
        if args[0] == "push":
            raise pages.RouteError("no network")
        return real(repo, *args, **kw)
    monkeypatch.setattr(run_daily, "git", broken)
    with pytest.raises(pages.RouteError):
        run_daily.publish()
    monkeypatch.setattr(run_daily, "git", real)
    assert run_daily.publish() == 1


@pytest.mark.parametrize("word", ["confirmed", "updated"])
def test_a_decision_restarts_the_clock_and_keeps_the_new_quote(world, word):
    outdated(world)
    world.day = date(2026, 6, 5)
    decide(world, (NEWS, "approved", "2026-01-02"), (NEWS, word, "2026-06-03"))
    item = check(world)[NEWS]
    assert item["checked_on"] == "2026-06-03" and item["by"] == "owner"
    assert item["quote"] == OTHER and not item["open"]
    world.day = date(2026, 7, 3)
    assert check(world)[NEWS]["checked_on"] == "2026-07-03"       # the old line is not used twice


def test_a_retired_claim_disappears_everywhere(world):
    outdated(world)
    decide(world, (NEWS, "retired", "2026-06-02"))
    assert check(world)[NEWS]["open"]["kind"] == "retired, still in SKILL.md"
    assert known_claims.load(route_one.SKILLS_REPO, route_one.PROPOSALS_DIR) == []
    commit(world, {"skills/s1/SKILL.md": "start\n"})
    add_news(world, "supersedes")
    world.day += timedelta(days=60)
    assert check(world) == {} and len(world.prompts) == 1


def test_old_and_new_lines_of_the_decisions_file():
    text = (f"| {NEWS} | approved | | 2026-01-02 |\n| {NEWS} | Refused | a | b | 2026-01-03 |\n"
            f"| {SECOND} | refused | no date |\n| {SECOND} | removed | x | 2026-01-03 |\n")
    assert known_claims.parse_decisions(text) == [
        (NEWS, "approved", "2026-01-02"), (NEWS, "refused", "2026-01-03"), (SECOND, "refused", "")]


def test_the_table_is_published_alone_at_most_once_a_week(world):
    check(world)
    assert run_daily.publish() == 0
    bare = world.root / "skills-repo.git"
    text = git(bare, "show", "proposals:proposals/recheck.md")
    assert f"| s1 | {NEWS} | 2026-06-01 | announcement unchanged" in text
    commits = git(bare, "rev-list", "--count", "proposals")
    world.day += timedelta(days=30)
    check(world)
    run_daily.publish()
    assert git(bare, "rev-list", "--count", "proposals") == commits
    state = recheck.load_state()
    state["table_on"] = (date.today() - timedelta(days=7)).isoformat()
    recheck.save_state(state)
    run_daily.publish()
    assert git(bare, "rev-list", "--count", "proposals") != commits


def test_a_bug_or_a_damaged_state_does_not_stop_the_morning_run(world, monkeypatch):
    add_candidate(world, SECOND)
    recheck.STATE_FILE.write_text("{")
    world.answers = [{"skill": "s2", "claim": "X drops null keys.", "conditions": "", "reason": "R",
                      "quote": "X, which now drops null keys"}]
    assert run_daily.main([]) == 1 and world.sent == [1]


def test_force_checks_what_is_not_due_and_no_save_keeps_nothing(world, capsys):
    world.day = date(2026, 1, 2)
    assert recheck.main(["--force", "--no-save"]) == 0
    assert f"recheck {NEWS} (s1): confirmed" in capsys.readouterr().out
    assert not recheck.STATE_FILE.exists()


def test_the_demo_retires_one_claim_and_updates_the_other(tmp_path):
    script = Path(__file__).parents[1] / "demo_recheck.py"
    done = subprocess.run([sys.executable, str(script)], cwd=tmp_path, capture_output=True,
                          text=True)
    assert done.returncode == 0, done.stdout + done.stderr
    assert "[recheck: preview banner gone]" in done.stdout
    assert "[recheck: news supersedes]" in done.stdout
