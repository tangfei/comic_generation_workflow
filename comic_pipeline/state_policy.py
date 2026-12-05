"""Personal reference assets are distinct from multi-character story beats."""

import re

VERSION = 3
EXTRACTION_RULE = (
    "角色states是个人参考素材，不是剧情事件或分镜列表。仅保留本人明确的服装、发型、配饰、妆容、伤势或年龄阶段等可见外观变化。"
    "同一套穿着和外观在同一章节反复出现应合并；不要因为说话、移动、表情、普通姿势变化或换地点就新增状态。"
    "可保留用于展示服装的简单姿态和必要场景，允许原文明示的同框同伴及司机等背景人物，但不展开剧情。description主要描述本人的外观，"
    "场景配角的位置、身份与动作记录到supporting_characters，动作和衣物明确归属到人；拥抱、搀扶、争执、推开对方等互动留给events和后续分镜。"
    "原文引文可以提到其他人；若包含明确穿着，只投影提取本人外观，移除互动描述；若仅为互动事件则不产生state。"
    "description最多200字，scene_details每项只写一个确定、简短的可见事实；不用或/或者等备选，不写括号、旁白、心理活动和连续动作序列。"
    "states中增加scope:'personal'，没有独立个人外观信息时返回空states。"
)


def personal_state(value, character, cast):
    if value.get("scope") in ("interaction", "event", "multi_character", "storyboard"):
        return False
    details = value.get("scene_details") or {}
    text = (
        "；".join([str(value.get("description", ""))] + [str(v) for v in details.values()])
        if isinstance(details, dict)
        else str(value.get("description", ""))
    )
    # Evidence is deliberately excluded: source quotes may mention other people.
    # Co-presence and named background people are valid context.
    return not re.search(
        r"拥抱|相拥|搂着|搂住|搀扶|推开对方|拿开.{0,8}(?:手|胳膊)|(?:他人|另一人|对方|男人|女人|男子|女子|男孩|女孩)的(?:手|腿|肩|胳膊|怀)|(?:两人|二人|双方)争执",
        text,
    )
