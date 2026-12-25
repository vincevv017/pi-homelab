#!/usr/bin/env python3
"""Demo: three fictitious consultants, invented findings, one shared brain.

    demo.py                a simulated CoCo gives a scripted answer
    demo.py --real-coco    the real CoCo CLI groups the findings (uses credits)

"BlueSync" does not exist: the findings are invented so nobody takes them for facts.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import route_findings
import route_one
from findings import FindingError, submit

LAB = {"reproduced_on": "2026-12-21", "account": "trial", "data": "generated",
       "script": "lab/bluesync.sql"}

FINDINGS = [
    ("ana", "BlueSync skips rows whose key is null.", "Default settings",
     "10 of 1000 generated rows had a null key; 990 arrived."),
    ("ben", "Rows without a key are silently dropped by BlueSync.", "Default settings",
     "A null key gave no error and no row in the target."),
    ("ana", "BlueSync retries a failed load 3 times.", "Default settings",
     "The log showed 3 retries, then a failure."),
    ("chloe", "BlueSync retries a failed load 5 times.", "Default settings",
     "The log showed 5 retries, then a failure."),
    ("chloe", "BlueSync dashboards refresh only when someone opens them.", "Preview version",
     "No refresh was logged overnight."),
]


def scripted_answer(prompt):
    """Stand-in for CoCo: pairs the findings above by their known wording."""
    ids = {}
    for line in prompt.splitlines():
        if line.startswith('{"id"'):
            finding = json.loads(line)
            ids[finding["claim"]] = finding["id"]
    a, b, c, d, e = (ids[f[1]] for f in FINDINGS)
    return json.dumps({"groups": [
        {"ids": [a, b], "skill": "acme-platform", "relation": "agree",
         "claim": "BlueSync silently drops rows whose key is null.",
         "reason": "Both saw rows with a null key disappear."},
        {"ids": [c, d], "skill": "acme-platform", "relation": "contradict", "claim": "",
         "reason": "3 retries against 5, under the same default settings."},
        {"ids": [e], "skill": "acme-platform", "relation": "single",
         "claim": "In preview, BlueSync dashboards refresh only when opened.",
         "reason": "Only one report."},
    ]})


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--real-coco", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        brain = Path(tmp)
        inbox = brain / "inbox" / "findings"
        signers = []
        for name in ("ana", "ben", "chloe"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name,
                            "-f", str(brain / name)], check=True)
            signers.append(f"{name} {(brain / f'{name}.pub').read_text().strip()}")
        (brain / "allowed_signers").write_text("\n".join(signers) + "\n")

        print("1. The consultants submit their findings")
        for author, claim, conditions, observed in FINDINGS:
            submit({"author": author, "claim": claim, "conditions": conditions,
                    "observed": observed, "lab": LAB}, brain / author, inbox)
            print(f"   {author}: {claim}")

        print("2. Ben tries to submit a finding he did not redo in the lab")
        try:
            submit({"author": "ben", "claim": "Seen at a client.", "conditions": "",
                    "observed": ""}, brain / "ben", inbox)
        except FindingError as exc:
            print(f"   refused: {exc}")

        print("3. Chloe's key signs a finding in Ana's name")
        submit({"author": "ana", "claim": "BlueSync never fails.", "conditions": "",
                "observed": "", "lab": LAB}, brain / "chloe", inbox)

        print("4. The router checks, groups and assigns", flush=True)
        route_findings.FINDINGS_DIR = inbox
        route_findings.ALLOWED_SIGNERS = brain / "allowed_signers"
        route_one.PROPOSALS_DIR = brain / "proposals"
        if not args.real_coco:
            print("   (simulated CoCo: the grouping below is scripted)", flush=True)
            route_one.ask_coco = scripted_answer
        return route_findings.main([])


if __name__ == "__main__":
    sys.exit(main())
