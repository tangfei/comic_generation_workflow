"""Character-scoped source extraction; independent of image generation."""

import copy
import hashlib
import json

from comic_api import state_store
from comic_pipeline import long_novel
from comic_pipeline.scene_planning import FIELDS, compile_scene, source_context
from comic_pipeline.state_policy import EXTRACTION_RULE, VERSION, personal_state
from comic_pipeline.textutil import chapter_markers, chunk_with_offsets, normalize_novel


def prune_interactions(data, character, cast):
    """Soft-delete automatic interaction rows only after successful extraction."""
    from comic_api import database as db

    removed = 0
    for asset in data.get("characters", {}).get(character.id, {}).get("states", []):
        if (
            asset.get("deleted_at")
            or asset.get("manually_edited")
            or asset.get("source") != "extracted"
        ):
            continue
        if not personal_state(asset, character, cast):
            asset["deleted_at"] = db.archive("character-state", asset["id"], copy.deepcopy(asset))
            asset["excluded_reason"] = "多人互动归入分镜，非个人参考状态"
            removed += 1
    return removed


def refresh_scene(project, character, asset, client):
    if not source_context(project, asset):
        raise ValueError("未找到对应场景原文，请先补充原文依据或章节")
    candidate = copy.deepcopy(asset)
    candidate["scene_plan"] = {}
    compile_scene(project, character, candidate, client)
    for key in ("scene_plan", "scene_details", "scene_details_source", "scene_details_manual"):
        if key in candidate:
            asset[key] = candidate[key]
    if asset.get("image"):
        asset["needs_regeneration"] = True


def extract(project, character, data, client, save, report, check_stop):
    source = normalize_novel(project.novel_text)
    if not source.strip():
        raise ValueError("请先保存小说原文")
    names = [character.name] + [
        a for a in character.aliases if len(a) >= 2 and a not in ("他们", "她们", "自己")
    ]
    spans = [
        (o, s) for o, s in chunk_with_offsets(source, 5000, 400) if any(n and n in s for n in names)
    ]
    if not spans:
        raise ValueError("原文中未找到该角色姓名或别名，请先核对人物档案")
    row = data.setdefault("characters", {}).setdefault(character.id, {"states": []})
    run = row.setdefault("extraction", {})
    signature = hashlib.sha256(
        json.dumps([source, names, str(client.model), VERSION], ensure_ascii=False).encode()
    ).hexdigest()
    # Successful runs can be requested afresh; interrupted runs reuse completed spans.
    if run.get("signature") != signature or run.get("complete"):
        run.clear()
        run.update(signature=signature, completed=[], complete=False)
    completed = set(run["completed"])
    markers = chapter_markers(source)
    accepted = 0

    def process(offset, chunk):
        nonlocal accepted
        if check_stop():
            from comic_api.task_queue import Cancelled

            raise Cancelled("用户取消")
        token = str(offset) + ":" + str(len(chunk))
        if token in completed:
            return
        result = client.chat_json(
            [
                {
                    "role": "system",
                    "content": "仅从原文提取指定人物的服装与场景状态。返回JSON对象states:[{name,description,evidence,chapter,scene_details:{location,pose,body_orientation,hands,legs,gaze,props,camera,lighting,clothing_details,supporting_characters}}]。每条只写同一场景的一个时刻，明确服装层次、材质、位置、姿势、手脚接触对象和道具；同一服装与外观不要因动作变化重复记录，不做四宫格。只记录原文支持的信息，未知项留空。不新增人物、不改写原文，evidence逐字复制原文10至100字连续引文。没出现明确状态则states为空。仅提取指定人物，勿把其他人的衣服或动作归给此人。"
                    + EXTRACTION_RULE,
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {"人物": character.name, "别名": names[1:], "原文": chunk},
                        ensure_ascii=False,
                    ),
                },
            ],
            max_tokens=4000,
        )
        if (
            not isinstance(result, dict)
            or not isinstance(result.get("states"), list)
            or any(not isinstance(v, dict) for v in result["states"])
        ):
            if len(chunk) > 1200:
                midpoint = len(chunk) // 2
                process(offset, chunk[:midpoint])
                process(offset + midpoint, chunk[midpoint:])
                completed.add(token)
                run["completed"] = sorted(completed)
                save(data)
                return
            raise ValueError(
                f"{offset}:{offset + len(chunk)}未返回有效状态JSON；已保留提取进度，可重试"
            )
        for value in result["states"]:
            if not personal_state(value, character, project.characters):
                continue
            evidence = str(value.get("evidence", ""))
            located = long_novel.locate_evidence(chunk, evidence)
            if located is None or not str(value.get("description", "")).strip():
                continue
            value = dict(value)
            absolute = offset + located[0]
            headings = [title for pos, title in markers if pos <= absolute]
            if headings:
                value["chapter"] = headings[-1]
            value["scene_details"] = (
                {
                    k: v[:1200]
                    for k, v in (value.get("scene_details") or {}).items()
                    if k in FIELDS and isinstance(v, str)
                }
                if isinstance(value.get("scene_details"), dict)
                else {}
            )
            evidence = chunk[located[0] : located[1]]
            state_store.upsert_extracted(row["states"], character.id, value, evidence, absolute)
            accepted += 1
        completed.add(token)
        run["completed"] = sorted(completed)
        save(data)

    for index, (offset, chunk) in enumerate(spans):
        report(
            f"重新提取 {character.name} 服装与状态：{index + 1}/{len(spans)}", index / len(spans)
        )
        process(offset, chunk)
    removed = prune_interactions(data, character, project.characters)
    run["complete"] = True
    save(data)
    return {
        "message": "服装与状态提取完成；已有图片保留，可单独重新生成",
        "accepted": accepted,
        "removed_interactions": removed,
    }
