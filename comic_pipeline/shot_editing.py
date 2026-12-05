"""Explicit multi-character shot edits, without changing reference ownership."""

import json

TEXT_FIELDS = {
    "scene",
    "description",
    "shot_type",
    "camera",
    "composition",
    "lighting",
    "focus",
    "expression",
    "action",
    "gaze",
    "time_of_day",
    "mood",
    "caption",
}


def preview(shot, draft, instruction, client):
    result = client.chat_json(
        [
            {
                "role": "system",
                "content": "你是漫画分镜编辑。按本次一句话完善当前镜头，本次要求优先于旧画面；保留已引用人物，不能新增或删除人物ID。只输出JSON对象，字段为scene,description,shot_type,camera,composition,lighting,focus,expression,action,gaze,time_of_day,mood,caption,character_actions:{姓名:动作},char_positions:{姓名:站位},character_outfits:{姓名:本镜实际穿着},props:[]。每个人只有一个头部、躯干和一组四肢；接触关系须双方对应，给出单一瞬间，不把动作序列或不同机位拼在同一格。caption用于独立图下旁白，只补原文支持且无法由画面和对白充分表达的时空、因果或必要叙述，最多160字，无必要则为空；不添加剧情、不扩写身体感官。description中不包含旁白和对白。场景常识要落到逐人衣着、道具和接触面：游泳明确泳装和水面、室外明确地面和天气；原文没说时只做必要合理补充，不扩展为新情节。手机画面与人物动作无法同机位表达时，不硬拼，保留本镜头的一个焦点，并在description中明确当前只画哪一个；拆镜由重新展开分镜完成。",
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "本次要求": instruction,
                        "引用人物": shot.characters,
                        "旧草稿": {
                            k: v
                            for k, v in draft.items()
                            if k in TEXT_FIELDS
                            or k
                            in ("character_actions", "char_positions", "character_outfits", "props")
                        },
                        "原文依据": shot.source_text or shot.source_quote,
                    },
                    ensure_ascii=False,
                ),
            },
        ],
        max_tokens=3500,
    )
    if not isinstance(result, dict):
        raise ValueError("未返回有效镜头草稿")
    details = {
        k: v.strip()
        for k, v in result.items()
        if k in TEXT_FIELDS and isinstance(v, str) and len(v) <= 4000
    }
    if not details.get("description") or not details.get("action"):
        raise ValueError("镜头草稿缺少画面或定格动作")
    for key in ("character_actions", "char_positions", "character_outfits"):
        mapping = result.get(key, {})
        if not isinstance(mapping, dict) or any(
            k not in shot.characters or not isinstance(v, str) or len(v) > 1200
            for k, v in mapping.items()
        ):
            raise ValueError("角色动作必须对应已引用人物")
        details[key] = mapping
    props = result.get("props", [])
    if not isinstance(props, list) or any(not isinstance(v, str) for v in props):
        raise ValueError("道具格式错误")
    details["props"] = props[:50]
    details["caption"] = details.get("caption", "")[:160]
    return details
