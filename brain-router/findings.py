"""Signed findings: what a consultant sends to the shared inbox.

A finding is two files: <id>.json and <id>.json.sig, an SSH signature of the exact bytes.
"""

import hashlib
import json
import re
import subprocess
from datetime import date
from pathlib import Path

NAMESPACE = "brain-finding"
TEXT_FIELDS = ("author", "claim", "conditions", "observed")
LAB_FIELDS = ("reproduced_on", "account", "data", "script")


class FindingError(Exception):
    """The finding cannot enter the router."""


def check_finding(finding):
    """The lab gate. Raise FindingError unless the finding says it was redone in the lab."""
    if not isinstance(finding, dict):
        raise FindingError("not a JSON object")
    bad = [f for f in TEXT_FIELDS if not isinstance(finding.get(f), str)]
    if bad:
        raise FindingError(f"missing or not text: {', '.join(bad)}")
    if not re.fullmatch(r"[a-z][a-z0-9._-]{0,63}", finding["author"]):
        raise FindingError("author must be a lowercase short name")
    if not finding["claim"].strip():
        raise FindingError("empty claim")
    lab = finding.get("lab")
    if not isinstance(lab, dict) or any(not isinstance(lab.get(f), str) or not lab[f].strip()
                                        for f in LAB_FIELDS):
        raise FindingError(f"no lab evidence: lab needs {', '.join(LAB_FIELDS)}")
    if lab["account"] != "trial" or lab["data"] != "generated":
        raise FindingError("lab must use a trial account and generated data")
    try:
        day = date.fromisoformat(lab["reproduced_on"])
    except ValueError:
        raise FindingError("reproduced_on must be a date, YYYY-MM-DD") from None
    if day > date.today():
        raise FindingError("reproduced_on is in the future")
    if "rechecks" in finding:   # this lab was run again for a claim already approved
        old = finding["rechecks"]
        if (not isinstance(old, dict) or not re.fullmatch(r"[0-9a-f]{12}", str(old.get("id")))
                or old.get("result") not in ("confirms", "contradicts")):
            raise FindingError('rechecks needs an "id" and a "result": confirms or contradicts')


def check_denylist(finding, words):
    """Refuse client names. This catches only the names listed, nothing else."""
    text = json.dumps(finding, ensure_ascii=False).lower()
    hits = [w for w in words if re.search(rf"(?<!\w){re.escape(w.lower())}(?!\w)", text)]
    if hits:
        raise FindingError(f"{len(hits)} denylisted name(s) in the finding")


def submit(finding, key, inbox, denylist=()):
    """Check, sign and drop a finding in the inbox. Return its path."""
    check_finding(finding)
    check_denylist(finding, denylist)
    data = json.dumps(finding, indent=2, ensure_ascii=False, sort_keys=True).encode()
    inbox = Path(inbox)
    inbox.mkdir(parents=True, exist_ok=True)
    path = inbox / f"{hashlib.sha256(data).hexdigest()[:12]}.json"
    signed = subprocess.run(["ssh-keygen", "-Y", "sign", "-n", NAMESPACE, "-f", str(key)],
                            input=data, capture_output=True)
    if signed.returncode != 0:
        raise FindingError(f"cannot sign: {signed.stderr.decode(errors='replace').strip()}")
    # Signature first: the router looks for .json files, so it never sees an unsigned one.
    Path(f"{path}.sig").write_bytes(signed.stdout)
    path.write_bytes(data)
    return path


def load(path, allowed_signers):
    """Return a finding whose name, signature and lab evidence are all valid."""
    path = Path(path)
    data = path.read_bytes()
    if path.stem != hashlib.sha256(data).hexdigest()[:12]:
        raise FindingError("content does not match its id")
    try:
        finding = json.loads(data)
    except ValueError:
        raise FindingError("not valid JSON") from None
    check_finding(finding)
    sig = Path(f"{path}.sig")
    if not sig.exists():
        raise FindingError("no signature")
    verified = subprocess.run(
        ["ssh-keygen", "-Y", "verify", "-f", str(allowed_signers), "-I", finding["author"],
         "-n", NAMESPACE, "-s", str(sig)], input=data, capture_output=True)
    if verified.returncode != 0:
        raise FindingError(f"signature is not from {finding['author']}")
    return {**finding, "id": path.stem}
