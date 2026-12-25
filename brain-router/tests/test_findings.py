import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import route_findings  # noqa: E402
import route_one  # noqa: E402
from findings import FindingError, check_finding, load, submit  # noqa: E402

SKILLS = {"s1": "One.", "s2": "Two."}
FINDING = {"author": "ana", "claim": "X drops null keys.", "conditions": "", "observed": "Seen.",
           "lab": {"reproduced_on": "2026-01-02", "account": "trial", "data": "generated",
                   "script": "x.sql"}}


def make(author="ana", claim="X drops null keys."):
    return {**copy.deepcopy(FINDING), "author": author, "claim": claim}


def group(ids, relation="agree", claim="A claim.", skill="s1"):
    return {"ids": ids, "skill": skill, "relation": relation, "claim": claim, "reason": "Why."}


@pytest.fixture
def brain(tmp_path, monkeypatch):
    lines = []
    for name in ("ana", "ben"):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / name)],
                       check=True)
        lines.append(f"{name} {(tmp_path / f'{name}.pub').read_text().strip()}")
    (tmp_path / "signers").write_text("\n".join(lines) + "\n")
    (tmp_path / "skills.json").write_text(json.dumps(SKILLS))
    (tmp_path / "owners.json").write_text(json.dumps({"s1": "ana", "s2": "ben"}))
    monkeypatch.setattr(route_findings, "FINDINGS_DIR", tmp_path / "in")
    monkeypatch.setattr(route_findings, "ALLOWED_SIGNERS", tmp_path / "signers")
    monkeypatch.setattr(route_findings, "OWNERS_FILE", tmp_path / "owners.json")
    monkeypatch.setattr(route_one, "SKILLS_FILE", tmp_path / "skills.json")
    monkeypatch.setattr(route_one, "PROPOSALS_DIR", tmp_path / "proposals")
    return tmp_path


def run(brain, monkeypatch, answer):
    monkeypatch.setattr(route_one, "ask_coco", lambda prompt: json.dumps({"groups": answer}))
    code = route_findings.main([])
    target = brain / "proposals" / "findings.json"
    return code, json.loads(target.read_text()) if target.exists() else None


@pytest.mark.parametrize("change", [
    {"lab": None}, {"claim": " "}, {"author": "../ana"}, {"observed": 3},
    {"lab": {**FINDING["lab"], "account": "client"}}, {"lab": {**FINDING["lab"], "data": "real"}},
    {"lab": {**FINDING["lab"], "script": ""}}, {"lab": {**FINDING["lab"], "reproduced_on": "soon"}},
    {"lab": {**FINDING["lab"], "reproduced_on": "2999-01-01"}},
])
def test_lab_gate(change):
    with pytest.raises(FindingError):
        check_finding({**FINDING, **change})


def test_denylist_matches_whole_names(brain):
    with pytest.raises(FindingError):
        submit(make(claim="Seen at Globex, twice."), brain / "ana", brain / "in", ["globex"])
    assert submit(make(claim="Globexian is fine."), brain / "ana", brain / "in", ["globex"])


def test_valid_signature(brain):
    path = submit(make(), brain / "ana", brain / "in")
    assert load(path, brain / "signers")["author"] == "ana"


def test_forged_edited_and_unsigned_are_refused(brain):
    submit(make("ana", "Forged."), brain / "ben", brain / "in")
    edited = submit(make("ana", "Edited."), brain / "ana", brain / "in")
    edited.write_text(edited.read_text().replace("Edited", "Changed"))
    unsigned = submit(make("ana", "Unsigned."), brain / "ana", brain / "in")
    Path(f"{unsigned}.sig").unlink()
    valid, refused = route_findings.load_findings()
    assert valid == [] and len(refused) == 3


def test_two_authors_corroborate(brain, monkeypatch):
    a = submit(make("ana"), brain / "ana", brain / "in").stem
    b = submit(make("ben"), brain / "ben", brain / "in").stem
    code, saved = run(brain, monkeypatch, [group([a, b])])
    assert code == 0
    assert saved["proposals"][0]["status"] == "corroborated"
    assert saved["proposals"][0]["owner"] == "ana"


def test_same_author_twice_is_not_corroboration(brain, monkeypatch):
    a = submit(make("ana", "One."), brain / "ana", brain / "in").stem
    b = submit(make("ana", "Two."), brain / "ana", brain / "in").stem
    _, saved = run(brain, monkeypatch, [group([a, b])])
    assert saved["proposals"][0]["status"] == "single_author"


def test_contradiction_has_no_claim(brain, monkeypatch):
    a = submit(make("ana", "3."), brain / "ana", brain / "in").stem
    b = submit(make("ben", "5."), brain / "ben", brain / "in").stem
    assert run(brain, monkeypatch, [group([a, b], "contradict", "It is 3.")]) == (1, None)
    _, saved = run(brain, monkeypatch, [group([a, b], "contradict", "")])
    assert saved["proposals"][0]["status"] == "contradiction"


@pytest.mark.parametrize("answer", [
    [], [group(["a"], "single")], [group(["a", "b", "zzz"])], [group(["a", "a", "b"])],
    [group(["a", "b"], "single")], [group(["a", "b"], skill="nope")], [group([])], ["x"], "x",
])
def test_bad_grouping_is_refused(answer):
    with pytest.raises(route_one.RouteError):
        route_findings.check_groups(answer, [{"id": "a"}, {"id": "b"}], SKILLS)


def test_author_names_are_not_sent():
    prompt = route_findings.build_prompt([{**make("ana"), "id": "a"}], SKILLS)
    assert '"ana"' not in prompt and "X drops null keys." in prompt
