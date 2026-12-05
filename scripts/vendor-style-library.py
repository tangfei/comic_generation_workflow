"""Vendor only handraw-style data, examples and license at an audited commit."""

import argparse
import hashlib
import json
import tarfile
import tempfile
import urllib.request
from pathlib import Path

REVISION = "12f4e489b4e4d425c62d601921e815b9d0f45b23"
SOURCE = "https://github.com/yang0/handraw-style"


def vendor(archive, destination):
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    files = {}
    with tarfile.open(archive) as bundle:
        for member in bundle:
            if not member.isfile():
                continue
            relative = Path(*Path(member.name).parts[1:])
            posix = relative.as_posix()
            selected = (
                posix
                in {
                    "LICENSE",
                    "STYLES.md",
                    "STYLES_en.md",
                    "COLORS.md",
                    "COLORS_en.md",
                    "LAYOUTS.md",
                    "LAYOUTS_en.md",
                }
                or posix.startswith("skills/handdraw-style-prompter/references/")
                or posix.startswith(("images/individual/", "images/colors/", "images/layouts/"))
            )
            if not selected:
                continue
            target = (destination / relative).resolve()
            if not target.is_relative_to(destination):
                raise ValueError("Invalid archive path")
            content = bundle.extractfile(member).read()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            files[posix] = hashlib.sha256(content).hexdigest()
    metadata = {
        "source": SOURCE,
        "author": "yang0",
        "revision": REVISION,
        "archive_sha256": hashlib.sha256(Path(archive).read_bytes()).hexdigest(),
        "files": files,
    }
    (destination / "SOURCE.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    data = json.loads(
        (destination / "skills/handdraw-style-prompter/references/styles.json").read_text(
            encoding="utf-8"
        )
    )
    print(
        json.dumps(
            {"files": len(files), "styles": len(data), "keys": list(data[0]), "example": data[0]},
            ensure_ascii=False,
        )[:1800]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    parser.add_argument(
        "--destination",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "assets/style-library",
    )
    args = parser.parse_args()
    if args.archive:
        vendor(args.archive, args.destination)
    else:
        with tempfile.TemporaryDirectory() as temporary:
            archive = Path(temporary) / "upstream.tar.gz"
            with urllib.request.urlopen(
                f"https://codeload.github.com/yang0/handraw-style/tar.gz/{REVISION}", timeout=60
            ) as response:
                archive.write_bytes(response.read())
            vendor(archive, args.destination)
