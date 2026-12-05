"""Scene-aware character state images, separate from neutral identity sheets."""

import uuid
from pathlib import Path

from . import prompts, settings
from .resolution import size_for
from .scene_planning import detail_summary, visual_text


def state_prompt(project, character, asset):
    identity = "；".join(
        str(value) for value in (character.name, character.gender, character.age) if value
    )
    features = {
        key: value
        for key, value in character.hard_features.items()
        if key not in ("outfit", "palette", "creative_identity")
    }
    planned = (asset.get("scene_plan") or {}).get("scene_details")
    labels = {
        "location": "位置",
        "pose": "姿势",
        "body_orientation": "身体朝向",
        "body_support": "躯干与支撑关系",
        "hands": "双手位置",
        "legs": "双腿位置",
        "gaze": "眼部与视线",
        "props": "个人物品",
        "camera": "景别视角",
        "lighting": "光线",
        "clothing_details": "服装层次与材质",
        "supporting_characters": "同框人物与位置",
    }
    # Raw prose is extraction evidence, not image instructions: it can contain
    # alternative actions, other people, narration and multiple time points.
    drawing = (asset.get("scene_plan") or {}).get("render_summary") or (
        "；".join(f"{label}：{planned[key]}" for key, label in labels.items() if planned.get(key))
        if planned
        else visual_text(asset["description"])
    )
    reviewed = (asset.get("scene_plan") or {}).get("consistency", {}).get("status") == "passed"
    if asset.get("scene_details_source") == "manual" and not reviewed:
        # Saved editor fields are authoritative, even for older cached plans.
        details = asset.get("scene_details_manual", asset.get("scene_details", {}))
        if details:
            drawing = detail_summary(planned or details)
            planned = None
    if planned and not reviewed:
        # A concise summary may omit required clothes or contact surfaces.
        # Keep these source-of-truth anchors explicit instead of letting the
        # reference image silently supply an unrelated outfit or chair.
        for key in ("location", "clothing_details", "supporting_characters"):
            if planned.get(key) and visual_text(planned[key]) not in drawing:
                drawing += "；本次确定的" + labels[key] + "：" + visual_text(planned[key])
    from .scene_composition import supporting_text

    support = supporting_text(
        (asset.get("scene_plan") or {}).get("scene_details")
        or asset.get("scene_details")
        or asset.get("scene_details_manual")
        or {}
    )
    if support:
        count = (asset.get("scene_plan") or {}).get("subject_count")
        composition = (
            f"画面共{count}个人。"
            if isinstance(count, int)
            else "主角与明确指定的同框人物同处一个画面。"
        )
        composition += "各人身份、位置和动作明确区分。"
    else:
        composition = "画面只有1个人：" + character.name + "，同一身体呈现一个确定姿势。"
    return (
        composition
        + "只生成一张完整的单镜头画面，同一机位、同一时刻。"
        + "参考图仅提供主角的脸部身份；本次服装、姿势和场景以以下画面描述为准。"
        + "画风："
        + prompts.style_brief(project, 180)
        + "。主角身份："
        + identity
        + "。稳定形貌："
        + str(features)
        + "。画面："
        + drawing
        + "。画面清晰，衣料边界自然，画面无文字、无水印。"
    )


def generate(project, character, asset):
    from .asset_storage import identity_reference

    reference, provenance = identity_reference(project, character)
    asset["_generation_reference"] = provenance
    prompt = state_prompt(project, character, asset)
    prompt += "。服装结构要求：裤子和非透明衣料完整覆盖应覆盖的区域，裤脚、裙摆、鞋口有清晰边界；布料保留一致材质和厚度，不与皮肤渐变融合；身体、手脚与道具位置符合动作和空间关系。"
    size = size_for(project, (768, 1024), "character")
    negative = "collage, contact sheet, four panels, split screen, before and after, storyboard grid, multiple views, duplicated person, transparent trousers, fading fabric, fabric blending into skin, inconsistent outfit, gray overlay, 四宫格, 多图拼接, 裤腿渐隐, 衣服与皮肤融合"
    if settings.IMAGE_FAMILY == "qwen":
        from .qwenedit import QwenEditClient

        client = QwenEditClient()
        image = client.generate(
            prompt,
            reference,
            negative=negative,
            size=size,
            seed=character.generation_seed(),
            steps=8,
        )
        asset["_generation_sampling"] = getattr(client, "last_sampling", {})
    else:
        from .imageclient import ImageClient

        image = (
            ImageClient()
            .generate(
                prompt,
                reference_paths=[reference],
                negative_prompt=negative,
                size=size,
                seed=character.generation_seed(),
            )
            .image
        )
    revision = uuid.uuid4().hex[:12]
    import hashlib

    folder = (
        Path(settings.CHARACTER_DIR)
        / "projects"
        / (project.book_id or project.id)
        / character.id
        / "states"
        / hashlib.sha256(str(asset["id"]).encode()).hexdigest()[:16]
    )
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (revision + ".png")
    image.save(path, "PNG")
    return str(path), revision
