"""Selective generation that preserves finished character assets."""

from pathlib import Path

from comic_pipeline import settings


def exists(path):
    return bool(path and Path(path).is_file())


def missing(character):
    return not all(
        exists(p)
        for p in (
            character.main_visual,
            character.face_ref,
            character.pose_sheet,
            character.triple_view,
        )
    )


def fill_missing(pipe, project, character):
    if pipe._check_stop():
        return
    if not character.design:
        pipe.generate_character_design(project, character)
    if not exists(character.main_visual):
        pipe.generate_character_main_visual(project, character)
        pipe.publish_character_asset(project, character)
    if pipe._check_stop():
        return
    if not exists(character.pose_sheet):
        pipe.generate_character_pose_sheet(project, character)
        pipe.publish_character_asset(project, character)
    if pipe._check_stop():
        return
    if not exists(character.triple_view):
        pipe.generate_character_three_view(project, character)
    if not exists(character.face_ref):
        regenerate_face(pipe, project, character)
    character.image_status = "已完成"
    pipe.publish_character_asset(project, character)


def regenerate_face(pipe, project, character):
    if not exists(character.main_visual):
        raise ValueError("请先生成主视图")
    from comic_pipeline.qwenedit import QwenEditClient
    from comic_pipeline.resolution import size_for

    prompt = (
        pipe._character_style_base(project, character)
        + "；参考图同一人物的面部特写，头肩构图，保留脸型、五官比例、年龄感和发型，不改变人物身份，背景简洁，无文字"
    )
    image = QwenEditClient().generate(
        prompt,
        character.main_visual,
        size=size_for(project, (768, 1024), "character"),
        seed=character.generation_seed(),
        steps=8,
    )
    import uuid

    folder = Path(settings.CHARACTER_DIR) / character.id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("face_" + uuid.uuid4().hex[:12] + ".png")
    image.save(path, "PNG")
    character.face_ref = str(path)
    pipe.publish_character_asset(project, character)


def creative_identity(character):
    """Repeatable art direction for unspecified appearance; never rewrites source facts."""
    if character.appearance or character.hard_features.get("creative_identity"):
        return
    import random

    rng = random.Random(character.generation_seed())
    choices = {
        "face": [
            "长椭圆脸，窄颧骨，圆润下巴",
            "柔和方脸，略宽下颌，短下巴",
            "菱形脸，突出颧骨，收窄下颌",
            "圆脸，饱满面颊，短而圆的下巴",
            "长方脸，明显下颌角，宽额头",
        ],
        "eyes": [
            "偏窄杏眼，眼距稍宽",
            "深眼窝，平直眼尾",
            "圆杏眼，微微下垂的眼尾",
            "细长眼型，平缓眉弓",
        ],
        "nose": [
            "较宽鼻翼，圆润鼻尖",
            "高直鼻梁，略钝鼻尖",
            "低缓鼻梁，窄鼻翼",
            "微弯鼻梁，清晰鼻尖",
        ],
        "lips": ["较厚下唇，平缓唇峰", "薄上唇，清晰唇峰", "饱满双唇，宽嘴角", "窄唇形，圆润唇峰"],
    }
    character.hard_features["creative_identity"] = {
        key: rng.choice(values) for key, values in choices.items()
    }
