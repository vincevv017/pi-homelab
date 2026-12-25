import json
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parents[2] / "snowflake-notifier"))
import route_one  # noqa: E402
from candidate_export import candidate_id, export_candidates  # noqa: E402

SKILLS = {"acme-agents": "Agents."}
SOURCE = "Cortex Agents now support skills stored in a Git repository. " * 5
QUOTE = "Cortex Agents now support skills stored in a Git repository."
URL = "https://docs.snowflake.com/en/release-notes/2026/x"


def item(**kw):
    return {"title": "Agent skills", "url": URL, "source": "snowflake_release_notes",
            "published_at": datetime(2026, 12, 1, tzinfo=timezone.utc), "score": 3,
            "matched": ["cortex agent"], "raw_text": "", **kw}


def answer(**kw):
    return {"skill": "acme-agents", "claim": "Skills can live in Git.", "quote": QUOTE,
            "conditions": "", "reason": "About agents.", **kw}


@pytest.fixture
def brain(tmp_path, monkeypatch):
    monkeypatch.setattr(route_one, "INBOX_DIR", tmp_path / "inbox")
    monkeypatch.setattr(route_one, "PROPOSALS_DIR", tmp_path / "proposals")
    monkeypatch.setattr(route_one, "SKILLS_REPO", tmp_path / "no-repo")
    monkeypatch.setattr(route_one, "fetch_source", lambda url: SOURCE)
    skills = tmp_path / "skills.json"
    skills.write_text(json.dumps(SKILLS))
    monkeypatch.setattr(route_one, "SKILLS_FILE", skills)
    return tmp_path


def fake_cortex(folder, monkeypatch, output, code=0):
    script = folder / "cortex"
    script.write_text(f"#!{sys.executable}\nimport json, sys\n"
                      f"json.dump(sys.argv[1:], open({str(folder / 'args.json')!r}, 'w'))\n"
                      f"print({output!r})\nsys.exit({code})\n")
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(route_one, "CORTEX_BIN", str(script))


def test_export_is_idempotent(tmp_path):
    assert export_candidates([item()], tmp_path) == 1
    assert export_candidates([item()], tmp_path) == 0
    assert [p.name for p in tmp_path.iterdir()] == [f"{candidate_id(URL)}.json"]


def test_full_run_then_empty(brain, monkeypatch, capsys):
    export_candidates([item()], brain / "inbox")
    fake_cortex(brain, monkeypatch, "Here it is:\n```json\n" + json.dumps(answer()) + "\n```")
    assert route_one.main([]) == 0
    saved = json.loads((brain / "proposals" / f"{candidate_id(URL)}.json").read_text())
    assert saved["status"] == "to_review" and saved["problems"] == []
    args = json.loads((brain / "args.json").read_text())
    assert "--private" in args and args[-2] == "-p"
    assert {"bash", "sql_execute", "web_fetch", "task", "tgrep"} <= set(args)
    assert route_one.main([]) == 0
    assert "Inbox empty" in capsys.readouterr().out


def test_best_score_first(brain):
    export_candidates([item(score=1), item(url=URL + "2", score=6)], brain / "inbox")
    assert route_one.pick_candidate(None)["score"] == 6


@pytest.mark.parametrize("change, problem", [
    ({"quote": "This sentence is not in the source page."}, "quote not found"),
    ({"quote": "Cortex"}, "too short"),
    ({"skill": "invented"}, "unknown skill"),
    ({"claim": " "}, "empty claim"),
    ({"reason": None}, "missing or not text"),
])
def test_bad_answers_are_rejected(change, problem):
    assert problem in route_one.check_answer(answer(**change), SOURCE, SKILLS)[0]


def test_quote_survives_the_spacing_of_html_text():
    source = "Importing a model ( Preview ) is available . See CREATE SEMANTIC VIEW , then retry."
    tidy = "Importing a model (Preview) is available. See CREATE SEMANTIC VIEW, then retry."
    assert route_one.check_answer(answer(quote=tidy), source, SKILLS) == []
    assert route_one.check_answer(answer(quote=tidy.replace("retry", "stop")), source, SKILLS)


def test_missing_coco_is_a_route_error(monkeypatch):
    monkeypatch.setattr(route_one, "CORTEX_BIN", "/nonexistent/cortex")
    with pytest.raises(route_one.RouteError):
        route_one.ask_coco("hi")


def test_none_is_accepted():
    assert route_one.check_answer(answer(skill="none", claim="", quote=""), SOURCE, SKILLS) == []


@pytest.mark.parametrize("output, code", [("no json here", 0), ("boom", 2)])
def test_coco_failure_keeps_candidate_waiting(brain, monkeypatch, output, code):
    export_candidates([item()], brain / "inbox")
    fake_cortex(brain, monkeypatch, output, code)
    assert route_one.main([]) == 1
    assert route_one.pick_candidate(None) is not None


@pytest.mark.parametrize("url", ["http://docs.snowflake.com/x", "https://evil.example/x",
                                 "https://docs.snowflake.com.evil.example/x", "file:///etc/passwd"])
def test_unlisted_sources_are_refused(url):
    with pytest.raises(route_one.RouteError):
        route_one.fetch_source(url)


def test_id_cannot_leave_the_inbox(brain):
    with pytest.raises(route_one.RouteError):
        route_one.pick_candidate("../../etc/x")
