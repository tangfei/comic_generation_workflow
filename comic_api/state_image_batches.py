"""Select missing personal-state images without changing existing assets."""

from pathlib import Path


def has_image(asset):
    value = asset.get("image")
    return bool(value and Path(value).is_file())


def targets(project, library, character_id=""):
    return [
        (character.id, asset["id"])
        for character in project.characters
        if not character_id or character.id == character_id
        for asset in library.get("characters", {}).get(character.id, {}).get("states", [])
        if not asset.get("deleted_at") and not has_image(asset)
    ]
