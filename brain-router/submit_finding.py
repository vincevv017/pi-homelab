#!/usr/bin/env python3
"""Consultant side: check, sign and submit one finding.

    submit_finding.py finding.json --key ~/.ssh/id_ed25519 --inbox ~/brain/inbox/findings
"""

import argparse
import json
import sys
from pathlib import Path

from findings import FindingError, submit


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("finding", type=Path)
    parser.add_argument("--key", type=Path, required=True, help="your SSH private key")
    parser.add_argument("--inbox", type=Path, required=True)
    parser.add_argument("--denylist", type=Path, help="client names, one per line")
    args = parser.parse_args()
    try:
        words = []
        if args.denylist:
            lines = args.denylist.read_text(encoding="utf-8").splitlines()
            words = [line.strip() for line in lines if line.strip()]
        path = submit(json.loads(args.finding.read_text(encoding="utf-8")),
                      args.key.expanduser(), args.inbox.expanduser(), words)
    except (FindingError, OSError, ValueError) as exc:
        print(f"NOT SENT: {exc}", file=sys.stderr)
        return 1
    print(f"Sent: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
