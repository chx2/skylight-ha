"""Check the version is the same everywhere, and print its changelog notes.

python scripts/check_version.py                  check the files agree
python scripts/check_version.py v1.2.3           also check the tag matches
python scripts/check_version.py v1.2.3 --notes   print that version's notes
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
SEMVER = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")
HEADING = re.compile(r"^## \[(\d[^\]]*)\] - \d{4}-\d{2}-\d{2}$", re.M)


def main(args: list[str]) -> int:
    manifest = json.loads((ROOT / "custom_components/skylight/manifest.json").read_text(encoding="utf-8"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    newest = HEADING.search(changelog)
    version = manifest["version"]

    found = {
        "manifest.json": version,
        "pyproject.toml": project["project"]["version"],
        "CHANGELOG.md (newest entry)": newest.group(1) if newest else "missing",
    }
    tags = [a for a in args if not a.startswith("--")]
    if tags:
        found["tag"] = (
            tags[0].removeprefix("v") if tags[0].startswith("v") else f"{tags[0]} (needs a leading v)"
        )
    if not SEMVER.fullmatch(version) or len(set(found.values())) != 1:
        print("Versions must match and look like 1.2.3:", file=sys.stderr)
        for where, value in found.items():
            print(f"  {where}: {value}", file=sys.stderr)
        return 1

    if "--notes" in args:
        # Up to the next version heading, or the link list at the end of the file.
        rest = changelog[newest.end() :]
        print(re.split(r"^(?:## \[|\[[^\]]+\]: )", rest, maxsplit=1, flags=re.M)[0].strip())
    else:
        print(f"Version {version} is consistent")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
