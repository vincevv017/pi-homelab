#!/usr/bin/env python3
"""Create the first, empty version of each skill listed in skills.json.

    seed_skills.py <skills repo>     existing skills are left alone
"""

import json
import sys
from pathlib import Path

SKILL = """---
name: {name}
description: {quoted}
---

# When to use

{description}

# Claims

Each claim gives its conditions, its evidence (documented or lab) and its proposal id.
"""


def main():
    root = Path(sys.argv[1]) / "skills"
    skills = json.loads(Path(__file__).with_name("skills.json").read_text(encoding="utf-8"))
    for name, description in skills.items():
        path = root / name / "SKILL.md"
        if path.exists():
            continue
        path.parent.mkdir(parents=True)
        # JSON quoting is valid YAML, and safe if a description contains a colon.
        path.write_text(SKILL.format(name=name, description=description,
                                     quoted=json.dumps(description)), encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
