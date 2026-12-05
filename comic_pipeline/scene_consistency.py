"""Review one shared scene, preserving the requested pose and separate people."""

import copy
import hashlib
import json
import re

from .scene_composition import composition_issues, expected_count, supporting_text
from .scene_planning import FIELDS, ambiguous, concrete_text, plan_issues


def pose_family(text):
    for family, pattern in (
        ("supine", r"仰卧|仰面(?:平)?躺|平躺.*朝上"),
        ("prone", r"俯卧|趴(?:着|卧)|脸朝下.*躺"),
        ("left_side", r"左侧卧"),
        ("right_side", r"右侧卧"),
    ):
        if re.search(pattern, text):
            return family
    return ""


def physical_issues(details):
    # Only the main subject's fields: a sitting passenger and standing companion
    # are not contradictory. Image-space head position is not body orientation.
    body = "；".join(
        str(details.get(k, ""))
        for k in ("pose", "body_orientation", "body_support", "hands", "legs")
    )
    errors = []
    if pose_family(str(details.get("pose", ""))) == "supine" and re.search(
        r"俯卧|趴着|面部贴(?:床|地)|脸(?:朝|贴)(?:床面|床垫|地面)|腹部贴(?:床|地)", body
    ):
        errors.append("主角仰卧与面部或腹部贴向承托面冲突")
    if pose_family(str(details.get("pose", ""))) == "prone" and re.search(
        r"仰卧|仰面平躺|背部贴(?:床|地)", body
    ):
        errors.append("主角俯卧与背部贴向承托面冲突")
    if re.search(r"双腿(?:抬起|悬空|翘起)", body) and re.search(
        r"双脚(?:着地|踩地|平放(?:在)?地面)", body
    ):
        errors.append("双腿抬起与双脚同时着地冲突")
    if re.search(r"(?:两个|两颗|三个|三颗)头|三条腿|四条腿|三只手|四只手", body):
        errors.append("主角身体数量异常，需明确肢体属于哪位人物")
    return errors


def signature(details, model):
    return hashlib.sha256(
        json.dumps([3, details, str(model)], ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def review_scene(project, character, asset, client):
    """Accept a checked plan or repair and recheck once; never alter saved photos."""
    plan = copy.deepcopy(asset.get("scene_plan") or {})
    details = copy.deepcopy(plan.get("scene_details") or {})
    original = copy.deepcopy(details)
    model = getattr(client, "model", "")
    previous = plan.get("consistency") or {}
    if (
        previous.get("signature") == signature(details, model)
        and previous.get("status") == "passed"
    ):
        return plan
    original_pose = str(
        (asset.get("scene_details_manual") or {}).get("pose") or details.get("pose", "")
    )
    anchor = "" if ambiguous(original_pose) else pose_family(original_pose)
    original_count = expected_count(original)

    def check(candidate):
        errors = plan_issues(candidate, character, project.characters) + physical_issues(candidate)
        if anchor and pose_family(str(candidate.get("pose", ""))) != anchor:
            errors.append("主角核心姿势已改变，须保留用户指定姿势")
        if bool(supporting_text(original)) != bool(supporting_text(candidate)):
            errors.append("须保留原有同框人物范围，不增减配角")
        if original_count is not None and expected_count(candidate) not in (None, original_count):
            errors.append(f"须保留原有的{original_count}人构图")
        return errors

    messages = [
        {
            "role": "system",
            "content": (
                "你是图像生成前的场景一致性审校员，审查同一机位、同一时刻的画面。简化复杂描述，只保留必要可见事实。"
                "核对主角姿势、身体朝向、手脚和接触面是否可同时成立；每人的头、躯干和肢体独立归属，物品不混用。"
                "仰卧应以背部贴承托面；不能同时面部贴床。双腿悬空不能同时双脚踩地。"
                "区分身体姿势、摄影机方向与画面坐标；头位于画面下方本身不等于头朝地面，不要误报正常俯拍和透视。"
                "保留用户明确的核心姿势、服装、必要人物和位置；发生冲突时优先删除或简化次要手脚细节，不把仰卧改成俯卧，不改成另一剧情。"
                "配角只需按景别呈现合理可见部分，不强行让所有人露出全身。两人同框不等于主角有两个头。"
                "只返回JSON对象：consistent:布尔值,issues:[字符串],scene_details:完整字段对象,subject_count:整数,render_summary:字符串。"
                "render_summary必须是一段可直接出图的自然描述，单人最多260字，多人最多400字，整合位置、唯一姿势、必要动作和服装；不要逐栏拼接身体部位。"
                "subject_count必须遵从当前明确人数；同框人物字段写有司机或同伴就属于已指定配角，不能只数主角姓名。"
                "没有指定配角时subject_count必须为1，摘要只描写一个人。姓名和代词、转头与转身、同一人的正背面均不能拆成两个角色。"
                "不同字段描述相互重复的动作时只写一次；不能把旧姿势和新姿势画成两个自己。指定配角时按真实人数描述各人的位置。"
                "consistent评价的是你返回的画面；改好后为true，无法确认时为false。"
                "pose、location和必要人物必须保留。可将难以确定且非关键的手势、视线和机位留空。"
                "允许的字段：" + ",".join(sorted(FIELDS))
            ),
        }
    ]
    repairs = []
    errors = []
    feedback = []
    for attempt in range(3):
        if attempt == 2:
            for key in ("hands", "legs", "gaze", "body_support", "body_orientation", "camera"):
                if ambiguous(details.get(key, "")):
                    details.pop(key)
                    repairs.append(key)
        errors = check(details)
        messages.append(
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "主角": character.name,
                        "当前明确人数": expected_count(details) or "至少两人，按同框人物字段核对",
                        "必要同框人物": supporting_text(details) or "无；只允许主角一个人",
                        "用户已保存的核心描述": asset.get("description", ""),
                        "用户已保存细节": asset.get("scene_details_manual") or original,
                        "待核对画面": details,
                        "程序检查": errors,
                        "上次格式与构图反馈": feedback,
                    },
                    ensure_ascii=False,
                ),
            }
        )
        result = client.chat_json(messages, expect="object", json_mode=True, max_tokens=2200)
        verdict = result.get("consistent") if isinstance(result, dict) else None
        revised = result.get("scene_details") if isinstance(result, dict) else None
        if type(verdict) is not bool or (revised is not None and not isinstance(revised, dict)):
            errors.append("审校响应缺少有效的布尔结论或场景细节对象")
        else:
            if isinstance(revised, dict):
                candidate = {
                    k: concrete_text(v)
                    for k, v in revised.items()
                    if k in FIELDS and isinstance(v, str) and v.strip()
                }
                repairs.extend(k for k in FIELDS if details.get(k) != candidate.get(k))
                details = candidate
                errors = check(details)
            if verdict:
                errors.extend(composition_issues(details, result, anchor))
                if original_count is not None and result.get("subject_count") != original_count:
                    errors.append(f"画面人数须保持为{original_count}人")
                if not errors:
                    plan.update(
                        scene_details=details,
                        subject_count=result["subject_count"],
                        render_summary=result["render_summary"].strip(),
                        consistency={
                            "status": "passed",
                            "signature": signature(details, model),
                            "repaired_fields": sorted(set(repairs)),
                        },
                    )
                    asset["scene_plan"] = plan
                    asset["scene_details"] = copy.deepcopy(details)
                    return plan
            else:
                issues = result.get("issues")
                if isinstance(issues, list):
                    errors.extend(
                        v.strip()[:200] for v in issues if isinstance(v, str) and v.strip()
                    )
                if not errors:
                    errors.append("审校尚未确认当前画面一致，请复核修正后的描述")
        feedback = list(errors)
        messages.append(
            {
                "role": "assistant",
                "content": json.dumps(
                    result if isinstance(result, dict) else {}, ensure_ascii=False
                ),
            }
        )
    raise ValueError("画面冲突自动整理未通过：" + "；".join(errors[:5]) + "。已有图片保留，可重试")
