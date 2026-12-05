"""Explicit cast and one coherent frame instead of accumulated pose clauses."""

import re

from .scene_planning import ambiguous


def supporting_text(details):
    text = str(details.get("supporting_characters") or "").strip()
    if re.fullmatch(
        r"(?:无|没有|无人|无配角|无其他人|无其他人物|只有主角|仅主角|本人|独自一人|none|null|n/a)[。.!！\s]*",
        text,
        re.I,
    ):
        return ""
    return text


def composition_issues(details, result, anchor=""):
    from .scene_consistency import pose_family

    errors = []
    support = supporting_text(details)
    count = result.get("subject_count")
    if type(count) is not int or count < 1 or count > 20:
        errors.append("subject_count必须是1至20的整数")
    elif not support and count != 1:
        errors.append("未指定配角，必须只有1个人；同一角色的正面、背面和不同动作不是不同人物")
    elif support and count < 2:
        errors.append("已指定必要同框人物，须核对人数并分别说明位置")
    required = expected_count(details)
    if required is not None and count != required:
        errors.append(f"当前画面明确要求共{required}个人，subject_count须与之相等")
    summary = result.get("render_summary")
    if not isinstance(summary, str) or not summary.strip():
        errors.append("缺少整合后的render_summary，须返回一段完整的单镜头画面描述")
    else:
        if len(summary) > (400 if support else 260) or summary.count("：") >= 4 or "\n" in summary:
            errors.append("render_summary必须简洁整合，不能逐栏罗列身体部位或多个机位")
        if "司机" in support and not any(word in summary for word in ("司机", "驾驶员")):
            errors.append("画面摘要遗漏当前明确需要的前排司机")
        if ambiguous(summary):
            errors.append("画面摘要含备选或动作序列，须选择一个确定瞬间")
        if not support and re.search(
            r"两个人|两名|共[二两2]人|第二个自己|另一个自己|两个相同", summary
        ):
            errors.append("单人画面摘要不应复制主角")
        if not support and anchor and pose_family(summary) != anchor:
            errors.append("画面摘要遗漏或改变了用户明确的核心姿势")
    return errors


def requested_support(project, character, asset, instruction=""):
    """Narrative context alone never authorizes additional visible people."""
    manual = asset.get("scene_details_manual") or {}
    if asset.get("scene_details_source") == "manual" and "supporting_characters" in manual:
        return bool(supporting_text(manual))
    if supporting_text(manual):
        return True
    text = instruction + "；" + str(asset.get("description", ""))
    if re.search(
        r"两人|二人|两个人|另一人|司机|同伴|乘客|旁人|路人|其他人物|另一个角色|多人|一起|并肩", text
    ):
        return True
    return any(
        c.id != character.id and any(n and len(n) > 1 and n in text for n in [c.name, *c.aliases])
        for c in project.characters
    )


def expected_count(details):
    text = supporting_text(details)
    if not text:
        return 1
    match = re.search(r"(?:共|总共|一共)([1-9一二两三四五六七八九十]+)(?:个)?人", text)
    if match:
        digits = {
            "一": 1,
            "二": 2,
            "两": 2,
            "三": 3,
            "四": 4,
            "五": 5,
            "六": 6,
            "七": 7,
            "八": 8,
            "九": 9,
            "十": 10,
        }
        value = int(match[1]) if match[1].isdigit() else digits.get(match[1])
        return value if value and value > 1 else None
    return None
