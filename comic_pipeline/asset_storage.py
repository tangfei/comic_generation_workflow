"""Project-owned character asset locations and reference provenance."""

import hashlib
import re
from pathlib import Path

from . import settings


def owner_id(project):
    return project.book_id or project.id


def component(value):
    value = re.sub(r"[^\w\-一-龥]", "_", str(value)).strip("._")
    if not value:
        raise ValueError("素材归属标识不能为空")
    return value


def character_dir(project, character, look="默认造型"):
    return (
        Path(settings.CHARACTER_DIR)
        / "projects"
        / component(owner_id(project))
        / component(character.id)
        / component(look or "默认造型")
    )


def check_owner(project, character, path):
    path = Path(path).resolve()
    for base in (Path(settings.CHARACTER_DIR), Path(settings.UPLOAD_DIR)):
        try:
            parts = path.relative_to(base.resolve()).parts
        except ValueError:
            continue
        if (
            parts
            and parts[0] == "projects"
            and (
                len(parts) < 3
                or parts[1:3] != (component(owner_id(project)), component(character.id))
            )
        ):
            raise ValueError("参考图不属于当前作品和角色，请重新上传本角色参考图")


def identity_reference(project, character):
    if not any(c.id == character.id for c in project.characters):
        raise ValueError("参考角色不属于当前作品")
    for field in ("face_source", "face_ref", "main_visual"):
        value = getattr(character, field, "")
        if value and Path(value).is_file():
            check_owner(project, character, value)
            raw = Path(value).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            snapshot = character_dir(project, character, "_references") / (
                digest + Path(value).suffix
            )
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            if not snapshot.is_file():
                snapshot.write_bytes(raw)
            return str(snapshot), {
                "project_id": owner_id(project),
                "character_id": character.id,
                "source": field,
                "path": str(snapshot),
                "source_path": str(value),
                "sha256": digest,
            }
    raise ValueError("请先上传该角色的脸部参考，或生成默认预设主视图")
