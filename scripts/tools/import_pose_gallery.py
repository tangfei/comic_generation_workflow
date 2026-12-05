"""Import the standard single-person catalog for local noncommercial reference.

Upstream image/data license differs from its MIT code license. See docs/pose-gallery.md.
"""

import argparse
import json
from pathlib import Path

import requests

REVISION = "8b6243fb8d5329f4ed12efa1b1f1137908d49c92"
SOURCE = "https://raw.githubusercontent.com/anhao/ai-pose-gallery-zh/" + REVISION + "/"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    response = requests.get(SOURCE + "data/pose-zh.json", timeout=60)
    response.raise_for_status()
    rows = [
        {
            "id": r["id"],
            "name": r["姿势名称"],
            "category": r["分类"],
            "angle": r["角度"],
            "person_count": 1,
        }
        for r in response.json()
        if r.get("id", "").startswith("full_single_")
    ]
    if not rows:
        raise ValueError("No standard poses found; source format may have changed")
    args.output.mkdir(parents=True, exist_ok=True)
    license_response = requests.get(SOURCE + "LICENSE", timeout=30)
    license_response.raise_for_status()
    (args.output / "LICENSE.upstream.txt").write_text(license_response.text, encoding="utf-8")
    (args.output / "catalog.json").write_text(
        json.dumps(rows, ensure_ascii=False), encoding="utf-8"
    )
    (args.output / "source.json").write_text(
        json.dumps(
            {
                "repository": "https://github.com/anhao/ai-pose-gallery-zh",
                "revision": REVISION,
                "subset": "standard single-person",
                "commercial_use": False,
            }
        ),
        encoding="utf-8",
    )
    print("Imported", len(rows), "standard poses")


if __name__ == "__main__":
    main()
