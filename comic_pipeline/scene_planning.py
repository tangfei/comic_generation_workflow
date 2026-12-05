"""Source-grounded, editable visual plans for one character state."""

import hashlib
import json
import re

from .textutil import chapter_markers, normalize_novel

FIELDS = {
    "location",
    "pose",
    "body_orientation",
    "body_support",
    "hands",
    "legs",
    "gaze",
    "props",
    "camera",
    "lighting",
    "clothing_details",
    "supporting_characters",
}


def visual_text(value):
    text = str(value or "")
    text = re.sub(
        r"脚趾(?:被)?染成金粉(?:色)?",
        "脚趾甲涂金粉色指甲油，仅趾甲表面着色，脚趾皮肤保持自然肤色",
        text,
    )
    return text.replace("尼料短裙", "呢料短裙")


def concrete_text(value):
    text = visual_text(value)
    # Keep factual contents, discard editorial bracket syntax and formatting.
    text = re.sub(r"[（）()【】\[\]{}]", "", text)
    return re.sub(r"\s+", " ", text).strip(" ；;。")


def ambiguous(value):
    value = re.sub(r"或许|(?:又|再|更|接着)或(?:者)?", "或者", value)
    value = re.sub(
        r"不(?:可|容|能)或缺|迷惑|困惑|疑惑|诱惑|疑问|或者说",
        lambda m: "或者" if m[0] == "或者说" else "",
        value,
    )
    return bool(
        re.search(
            r"或|二选一|可选|可能|似乎|仿佛|大概|随后|接着|然后|先.{1,30}再|\bor\b", value, re.I
        )
    )


def select_single_pose(value):
    """Resolve explicit alternatives without inventing a replacement pose."""
    text = concrete_text(value)
    text = re.sub(r"可能|似乎|仿佛|大概|可选", "", text)
    # A final action in a sequence defines the held frame; alternatives choose
    # the first stated option. Surrounding source remains available for audit.
    text = re.split(r"随后|接着|然后|再", text)[-1]
    text = re.split(r"或者|或是|或|\bor\b", text, flags=re.I)[0]
    return text.strip(" ，,；;。先")


def plan_issues(details, character, cast):
    errors = []
    if not details.get("pose") or not details.get("location"):
        errors.append("缺少单一姿势或明确位置")
    for key, value in details.items():
        limit = (
            240
            if key in ("clothing_details", "supporting_characters")
            else 60
            if key == "gaze"
            else 120
        )
        if len(value) > limit:
            errors.append(f"{key}过长，最多{limit}字，只保留必要可见特征")
        if ambiguous(value):
            errors.append(f"{key}含备选、推测或连续动作，必须确定一种可画状态")
        if re.search(r"旁白|内心|心想|独白|心理活动|画外音|镜头切换", value):
            errors.append(f"{key}混入旁白或心理描述，只保留可见事实")
    return errors


def source_context(project, asset):
    text = normalize_novel(project.novel_text)
    evidence = str(asset.get("evidence", "")).strip()
    start = text.find(evidence) if evidence else -1
    if start < 0:
        from comic_api.state_store import chapter_order

        wanted = chapter_order(asset.get("chapter", ""))
        for offset, heading in chapter_markers(text):
            if wanted[0] < 10**9 and chapter_order(heading) == wanted:
                start = offset
                break
    if start < 0:
        name = str(asset.get("name", ""))
        start = text.find(name) if name else -1
    if start < 0:
        return ""
    return text[max(0, start - 900) : min(len(text), start + 2100)]


def detail_summary(details):
    """Render validated fields once, without a second competing model summary."""
    labels = {
        "location": "位置",
        "pose": "姿势",
        "body_orientation": "身体朝向",
        "body_support": "接触关系",
        "hands": "手部",
        "legs": "腿脚",
        "gaze": "视线与表情",
        "props": "物品",
        "camera": "机位",
        "lighting": "光线",
        "clothing_details": "服装",
        "supporting_characters": "同框人物与位置",
    }
    return "；".join(
        f"{label}：{visual_text(details[key])}" for key, label in labels.items() if details.get(key)
    )


def compile_scene(project, character, asset, text_client, instruction=""):
    context = source_context(project, asset)
    manual = (
        asset.get("scene_details_manual", asset.get("scene_details", {}))
        if asset.get("scene_details_source") == "manual"
        else {}
    )
    signature = hashlib.sha256(
        json.dumps(
            {
                "planner_version": 11,
                "instruction": instruction,
                "description": asset["description"],
                "previous_clothing": asset.get("previous_clothing", ""),
                "chapter": asset.get("chapter"),
                "evidence": asset.get("evidence"),
                "context": context,
                "manual": manual,
                "model": str(getattr(text_client, "model", "")),
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode()
    ).hexdigest()
    cached = asset.get("scene_plan") or {}
    if cached.get("signature") == signature:
        return cached
    messages = [
        {
            "role": "system",
            "content": "你是以当前角色为主体的场景参考画面编排员。将原文或用户要求整理为一个明确时刻、一种姿势、一套服装的简洁画面。保留原文或用户明确要求的同框配角和背景人物，例如沙发另一端的同伴、出租车前排司机；没有依据时不添加人物。只返回JSON：render_summary:字符串（最多180字），scene_details:{location,pose,body_orientation,body_support,hands,legs,gaze,props,camera,lighting,clothing_details,supporting_characters},inferred_fields:[]。location与pose必须明确，其他字段按需要填写，允许空字符串，不要为了填满字段而推测细节。保留原文明示的外观、服装和动作；不添加剧情或改变年龄。先写人物在什么位置、保持什么姿势，再写必要物品和机位。侧卧只需明确左侧卧或右侧卧，不再重复肩髋承重、贴床面、骨盆和关节角度。hands、legs只在动作需要或用户明确要求时填写，否则留空。body_support仅在有必要接触物品时简短说明，例如背靠椅背，不写身体力学分析。人物左右、画面左右和摄影机方向不能混用；模糊的背部朝右不能擅自解释成背对镜头，没有明确机位要求时省略此项。每项只描述一个确定状态，不写或、可能、动作序列、心理、旁白和括号。render_summary整合必要信息，不能重复逐栏堆砌。服装细节保留款式和必要边界，指甲油描述甲面而非皮肤。手工明确事实必须保留，无法兼容时先整理成一种可同时成立的姿态。",
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "角色": {
                        "name": character.name,
                        "age": character.age,
                        "identity": character.identity,
                    },
                    "当前状态": {
                        k: asset.get(k, "") for k in ("name", "chapter", "description", "evidence")
                    },
                    "手工指定细节": manual,
                    "服装补缺参考": asset.get("previous_clothing", ""),
                    "当前描述优先": "当前已保存描述与本次要求优先于附近原文和服装补缺参考。原文的先前动作或脱去某件外衣只是背景，只画当前仍穿着的衣服和一个动作。不要把双腿并拢额外推断为屈膝抬脚。",
                    "附近原文": context,
                    "人数限制": "只有当前状态或本次要求明确需要的人物才同框；附近原文、回忆或关系中提到其他人，不据此添加人物。默认只画当前主角。",
                    "本次用户要求": instruction,
                    "要求优先级": "本次用户要求优先于当前动作和位置，保留未要求更改的角色外观；保留明确要求的同框人物，整个画面只呈现一个时刻",
                },
                ensure_ascii=False,
            ),
        },
    ]
    if instruction:
        messages[0]["content"] = (
            "你是角色场景画面编辑。当前不是从原文提取，而是按用户新要求重写草稿。"
            "本次用户要求优先于既有姿势、位置、视线和道具；旧描述只用于保留未要求改变的服装、发型和身份。"
            "不要因为旧描述写站立就拒绝新的坐姿。以当前角色为主体，保留用户明确要求的配角和背景人物，整个画面只写一个可同时成立的瞬间；不强制安排左右手脚，不需要的字段留空。"
            "只返回JSON：scene_details:{location,pose,body_orientation,body_support,hands,legs,gaze,props,camera,lighting,clothing_details,supporting_characters},"
            "render_summary:字符串,inferred_fields:[]。scene_details每项只写一个确定答案，最多60字，服装最多120字；"
            "render_summary用一段最多180字整合姿势、必要机位与衣着，不重复逐个部位。不写或/或者/可能等备选，不写先再等序列、旁白、心理和括号。"
            "用可见事实描述，服装选定一套，不提供搭配建议。每个人各有独立且完整的身体，动作和物品明确归属到人；不把不同人物的肢体归给同一个人。"
        )
        # Old narrative context must not override an explicit editing instruction.
        payload = json.loads(messages[1]["content"])
        payload["附近原文"] = ""
        messages[1]["content"] = json.dumps(payload, ensure_ascii=False)
    messages[0]["content"] += (
        "简洁且不冲突优先于细节数量。非关键字段可留空，不解释肩髋承重、骨盆方向或关节角度。"
        "保留明确姿势与必要接触关系，不重复同义约束，不用不同机位分别描述同一身体。"
        "如果原文没有明确机位，不补写背对镜头等会改变画面的朝向。"
    )
    messages[0]["content"] += (
        "supporting_characters记录明确同框人物的数量、姓名或身份、各自位置与动作；没有配角则留空。"
        "两人坐沙发时分别说明座位；出租车司机在前排驾驶位、主角在后排，按景别保留遮挡，不强行展示每个人全身。"
        "画面只有一个机位和时刻。未明确要求第二个人时，supporting_characters必须为空；同一角色的姓名、代词、转头、正面与背面都是同一个人，不能拆成配角。"
        "主角只有一个身体和一种姿势；转身、转头必须整合为同一个人的姿势，不将旧动作与新动作并列。"
    )
    resolutions = []
    summary = ""
    for attempt in range(3):
        result = text_client.chat_json(messages, expect="object", json_mode=True, max_tokens=2200)
        if not isinstance(result, dict) or not isinstance(result.get("scene_details"), dict):
            errors = ["未返回有效scene_details对象"]
            details = {}
        else:
            details = {
                key: concrete_text(value)
                for key, value in result["scene_details"].items()
                if key in FIELDS and isinstance(value, str) and value.strip()
            }
            details.update(
                {
                    key: concrete_text(value)
                    for key, value in manual.items()
                    if key in FIELDS
                    and isinstance(value, str)
                    and value.strip()
                    and not ambiguous(value)
                }
            )
            from .scene_composition import requested_support

            if not requested_support(project, character, asset, instruction):
                details.pop("supporting_characters", None)
            errors = plan_issues(details, character, project.characters)
            summary = concrete_text(result.get("render_summary", ""))
            if len(summary) > 600 or ambiguous(summary):
                if attempt < 2:
                    errors.append("画面摘要含歧义或超长，请只写一个时刻")
                elif not errors:
                    # The image review will produce a fresh compact summary.
                    summary = detail_summary(details)
        if not errors:
            break
        if attempt == 2:
            raise ValueError(
                "场景细节仍有歧义，自动整理未完成："
                + "；".join(errors)
                + "。已有状态和图片保留，可重试"
            )
        if attempt == 1:
            selections = {}
            for key in ("pose", "hands", "legs", "gaze", "body_orientation"):
                before = details.get(key, "")
                if ambiguous(before):
                    selected = select_single_pose(before)
                    if selected and not ambiguous(selected):
                        selections[key] = selected
                        resolutions.append({"field": key, "before": before, "selected": selected})
            if selections:
                errors.append(
                    "已选定以下备选，须以此为约束同步重写全部身体字段及render_summary，不能只改一栏："
                    + json.dumps(selections, ensure_ascii=False)
                )
        messages.append(
            {
                "role": "assistant",
                "content": json.dumps(
                    result if isinstance(result, dict) else {}, ensure_ascii=False
                ),
            }
        )
        messages.append(
            {
                "role": "user",
                "content": "只修正有问题的字段，其余明确事实保留。备选动作必须选定一种；连续动作只取最后可保持的瞬间，不能复述备选。重新返回完整JSON："
                + "；".join(errors),
            }
        )
    plan = {
        "signature": signature,
        "auto_resolutions": resolutions,
        "render_summary": detail_summary(details) if manual else summary,
        "scene_details": details,
        "inferred_fields": [
            key
            for key in (result.get("inferred_fields") or [])
            if isinstance(key, str) and key in FIELDS and key not in manual
        ],
    }
    if manual:
        asset["scene_details_manual"] = dict(manual)
    asset["scene_plan"] = plan
    asset["scene_details"] = details
    if not manual:
        asset["scene_details_source"] = "generated"
    return plan
