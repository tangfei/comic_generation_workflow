"""Version and readiness checks for chapter production artifacts."""

from pathlib import Path

from .long_novel import fingerprint


def file_revision(path):
    if not path:
        return None
    try:
        stat = Path(path).stat()
        return [str(path), stat.st_size, stat.st_mtime_ns] if Path(path).is_file() else None
    except OSError:
        return None


def shot_revision(project, shot):
    from . import settings

    shot_fields = (
        "description",
        "scene",
        "camera",
        "composition",
        "lighting",
        "shot_type",
        "characters",
        "character_ids",
        "character_actions",
        "character_outfits",
        "char_positions",
        "char_sides",
        "props",
        "action",
        "expression",
        "focus",
        "pose_gallery_id",
        "panel_w",
        "panel_h",
        "panel_scale",
        "time_of_day",
        "object_mode",
        "look_override",
        "mood",
        "panel_orientation",
    )
    roles = []
    for name in shot.characters:
        character = project.find_character(name)
        if character is None:
            continue
        look = character.extra_looks.get(shot.look_override.get(name) or character.active_look, {})
        roles.append(
            {
                "id": character.id,
                "design": character.design,
                "appearance": character.appearance,
                "features": character.hard_features,
                "keywords": character.keywords,
                "look": look.get("design"),
                "references": [
                    file_revision(look.get("main_visual") or character.main_visual),
                    file_revision(look.get("face_ref") or character.face_ref),
                    {key: file_revision(path) for key, path in character.views.items()},
                ],
            }
        )
    return fingerprint(
        {
            "shot": {field: getattr(shot, field, None) for field in shot_fields},
            "roles": roles,
            "assets": [
                file_revision(path)
                for path in (shot.pose_image, shot.pose_skeleton, shot.prop_image)
            ],
            "style": [
                project.style_id,
                project.style,
                project.style_detail,
                project.style_color_ids,
                project.style_trigger,
                project.style_tone,
            ],
            "profile": {
                key: project.settings.get(key)
                for key in ("generation_resolution", "workflow_bindings")
            },
            "image_family": settings.IMAGE_FAMILY,
            "shot_prompt_overrides": {
                key: value
                for key, value in project.prompt_overrides.items()
                if key in ("image.shot_prompt", f"shot:{shot.id}")
            },
        }
    )


def shot_status(project, shot):
    if shot.skip:
        return "跳过"
    if shot.status != "已完成":
        return shot.status
    if not file_revision(shot.image_path or shot.raw_image_path):
        return "待生成"
    if shot.image_revision and shot.image_revision != shot_revision(project, shot):
        return "待重新生成"
    return shot.status


def export_revision(project):
    return fingerprint(
        {
            "shots": [
                [
                    shot.id,
                    shot.caption,
                    shot.skip,
                    file_revision(shot.image_path or shot.raw_image_path),
                ]
                for shot in project.shots
            ],
            "pages": [
                [page.id, page.mode, page.shot_ids, page.caption_texts] for page in project.pages
            ],
            "source_hash": project.source_hash,
            "style": project.style_id or project.style,
        }
    )


def export_blockers(project):
    blockers = []
    if project.settings.get("storyboard_outdated"):
        blockers.append("故事板已更新，请先重新展开本章分镜")
    active = [shot for shot in project.shots if not shot.skip]
    if not active:
        blockers.append("没有可导出的分镜")
    pending = [str(s.index) for s in active if shot_status(project, s) != "已完成"]
    review = [str(s.index) for s in active if "模型未展开" in s.review_note]
    if pending:
        blockers.append(f"{len(pending)} 镜缺图或待更新（第 {'、'.join(pending[:12])} 镜）")
    if review:
        blockers.append(f"{len(review)} 镜待确认故事板节拍（第 {'、'.join(review[:12])} 镜）")
    return blockers
