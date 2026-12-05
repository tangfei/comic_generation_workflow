"""Source-grounded novel index and independently generated character states."""

import copy
import hashlib
import json
import time
import uuid

from fastapi import HTTPException

from comic_api import database as db
from comic_api import state_store
from comic_pipeline import long_novel
from comic_pipeline.models import Character
from comic_pipeline.state_policy import EXTRACTION_RULE, personal_state
from comic_pipeline.textutil import normalize_novel


def install(app, state, new_job, run_job, attach_job, update_job):
    def key():
        return "library:" + (state.get_project().book_id or state.get_project().id)

    def read():
        data = db.get(key()) or {"characters": {}, "chunks": [], "conflicts": [], "coverage": 0}
        diagnostics, threads = [], list(data.get("plot_threads", []))
        for value in data.get("conflicts", []):
            if any(
                word in str(value) for word in ("引文", "缺少本段依据", "姓名/别名", "身份信息冲突")
            ):
                diagnostics.append(str(value))
            else:
                threads.append(str(value))
        data["conflicts"] = list(dict.fromkeys(diagnostics))
        data["plot_threads"] = list(dict.fromkeys(threads))
        return state_store.normalize(data)

    @app.get("/api/library")
    def library():
        data = copy.deepcopy(read())
        for row in data.get("characters", {}).values():
            row["states"] = [
                asset for asset in row.get("states", []) if not asset.get("deleted_at")
            ]
        return data

    @app.post("/api/character/state")
    @state_store.locked
    def save_state(payload: dict):
        project = state.get_project()
        cid = str(payload.get("character_id", ""))
        if not any(c.id == cid for c in project.characters):
            raise HTTPException(404, "角色不存在")
        name = str(payload.get("name", "")).strip()
        description = str(payload.get("description", "")).strip()
        if not name or not description or len(description) > 6000:
            raise HTTPException(400, "请填写状态名称和描述（最多6000字）")
        from comic_pipeline.scene_planning import FIELDS

        details = payload.get("scene_details", {})
        if not isinstance(details, dict) or any(
            key not in FIELDS or not isinstance(value, str) for key, value in details.items()
        ):
            raise HTTPException(400, "无效的场景细节")
        data = read()
        row = data["characters"].setdefault(cid, {"states": []})
        supplied = str(payload.get("id") or "")
        old = (
            state_store.find(row["states"], supplied)
            if supplied
            else next(
                (
                    r
                    for r in row["states"]
                    if state_store.state_key(r)
                    == state_store.state_key(
                        {
                            "name": name,
                            "description": description,
                            "chapter": payload.get("chapter", ""),
                        }
                    )
                ),
                None,
            )
        )
        if supplied and old is None:
            raise HTTPException(404, "状态已不存在，请刷新后重新编辑")
        sid = old["id"] if old else uuid.uuid4().hex[:12]
        old = old or {}
        details = {k: v.strip()[:1200] for k, v in details.items() if v.strip()}
        description_changed = bool(old and old.get("description") != description)
        if description_changed:
            previous_details = old.get("scene_details") or {}
            # Unchanged editor fields belong to the previous description, not
            # a second set of explicit instructions for the new pose.
            details = {k: v for k, v in details.items() if v != previous_details.get(k)}
        value = {
            **old,
            "id": sid,
            "name": name[:100],
            "description": description,
            "chapter": str(payload.get("chapter", ""))[:200],
            "evidence": str(payload.get("evidence", ""))[:1000],
            "source": str(payload.get("source", "manual"))[:30],
            "deleted_at": None,
            "manually_edited": True,
            "edited_at": time.time(),
            "scene_details": {
                key: value.strip()[:1200] for key, value in details.items() if value.strip()
            },
            "scene_details_source": "manual" if details else "generated",
            "previous_clothing": (old.get("scene_details") or {}).get("clothing_details", "")
            if description_changed
            else old.get("previous_clothing", ""),
            "scene_details_manual": {
                key: value.strip()[:1200] for key, value in details.items() if value.strip()
            },
            "scene_plan": {},
            "pose_gallery_id": str(payload.get("pose_gallery_id") or "")[:120],
            "pose_gallery_hint": str(payload.get("pose_gallery_hint") or "")[:300]
            if payload.get("pose_gallery_id")
            else "",
            "needs_regeneration": bool(old.get("image")),
        }
        row["states"] = [r for r in row["states"] if r["id"] != sid] + [value]
        state_store.save_library(key(), state_store.normalize(data))
        return value

    @app.post("/api/character/state/delete")
    def delete_state(payload: dict):
        from comic_api import task_queue

        project = state.get_project()
        cid, sid = str(payload.get("character_id", "")), str(payload.get("state_id", ""))
        if not any(c.id == cid for c in project.characters):
            raise HTTPException(404, "角色不存在")
        with task_queue.LOCK:
            if task_queue.busy(project.book_id or project.id):
                raise HTTPException(409, "作品有任务执行或排队，请结束后删除状态")
            data = read()
            asset = state_store.find(data.get("characters", {}).get(cid, {}).get("states", []), sid)
            if asset is None:
                raise HTTPException(404, "状态不存在或已删除")
            asset["deleted_at"] = db.archive("character-state", asset["id"], copy.deepcopy(asset))
            state_store.save_library(key(), data)
        return {"message": "已删除", "deleted_at": asset["deleted_at"]}

    @app.post("/api/character/state/preview-details")
    def preview_details(payload: dict):
        """按一句话生成角色场景细节草稿"""
        from comic_pipeline.chapters import root_book
        from comic_pipeline.scene_planning import compile_scene

        project = root_book(state.get_project())
        character = next(
            (c for c in project.characters if c.id == str(payload.get("character_id", ""))), None
        )
        instruction = str(payload.get("instruction", "")).strip()
        draft = payload.get("draft")
        if character is None:
            raise HTTPException(404, "角色不存在")
        if not instruction or len(instruction) > 2000 or not isinstance(draft, dict):
            raise HTTPException(400, "请输入一句要求（最多2000字）")
        asset = {
            key: str(draft.get(key, ""))[:6000]
            for key in ("name", "description", "chapter", "evidence")
        }
        asset["description"] = asset["description"] or instruction
        pipe = state.pipeline()
        try:
            plan = compile_scene(project, character, asset, pipe.text, instruction=instruction)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        return {
            "scene_details": plan["scene_details"],
            "description": plan.get("render_summary", ""),
            "inferred_fields": plan.get("inferred_fields", []),
            "message": "细节草稿已生成，请确认后保存",
        }

    @app.post("/api/character/states/extract")
    def extract_states(payload: dict):
        """从原文重新提取角色服装与场景状态"""
        from comic_api import state_extraction
        from comic_pipeline.chapters import root_book

        project = root_book(state.get_project())
        cid = str(payload.get("character_id", ""))
        character = next((c for c in project.characters if c.id == cid), None)
        if character is None:
            raise HTTPException(404, "角色不存在")
        data = read()
        sid = str(payload.get("state_id") or "")
        asset = (
            state_store.find(data.get("characters", {}).get(cid, {}).get("states", []), sid)
            if sid
            else None
        )
        if sid and asset is None:
            raise HTTPException(404, "状态不存在或已删除")
        jid = new_job("state_extraction", f"重新提取「{character.name}」服装与状态")
        pipe = state.pipeline()
        attach_job(pipe, jid)

        def persist(value):
            state_store.save_library("library:" + project.id, state_store.normalize(value))

        def work():
            if asset is not None:
                update_job(jid, "结合对应场景原文重新提取动作与服装细节", 0.1)
                state_extraction.refresh_scene(project, character, asset, pipe.text)
                persist(data)
                return {"message": "场景细节已重新提取，已有图片保留", "state_id": asset["id"]}
            return state_extraction.extract(
                project,
                character,
                data,
                pipe.text,
                persist,
                lambda message, progress: update_job(jid, message, progress),
                pipe._check_stop,
            )

        run_job(jid, work)
        return {"job_id": jid}

    @app.post("/api/character/all-assets")
    def regenerate_everything(payload: dict | None = None):
        """重新生成全部角色默认预设及服装状态图片"""
        from comic_api import task_queue

        project = state.get_project()
        if not project.characters:
            raise HTTPException(400, "暂无角色")
        jid = new_job("all_character_assets", "重新生成全部角色图片")
        pipe = state.pipeline()
        attach_job(pipe, jid, 0.01, 0.5)

        def work():
            pipe.generate_all_characters(project)
            targets = [
                (c.id, a["id"])
                for c in project.characters
                for a in read().get("characters", {}).get(c.id, {}).get("states", [])
                if not a.get("deleted_at")
            ]
            failed = []
            for index, (cid, sid) in enumerate(targets):
                task_queue.clear_image_progress(jid)
                update_job(
                    jid,
                    f"服装状态图片 {index + 1}/{len(targets)}",
                    0.5 + 0.5 * index / max(1, len(targets)),
                )
                try:
                    generate({"character_id": cid, "state_id": sid, "_within_batch": True})
                except task_queue.Cancelled:
                    raise
                except Exception as error:
                    failed.append(f"{sid}：{error}")
            if failed:
                raise ValueError("部分状态图失败，已完成资产保留：" + "；".join(failed))
            return {
                "message": "全部角色图片已重新生成",
                "characters": len(project.characters),
                "states": len(targets),
            }

        run_job(jid, work)
        return {"job_id": jid}

    @app.post("/api/character/states/fill-missing")
    def fill_missing_states(payload: dict | None = None):
        """补齐角色缺少的状态图片，保留已有图片"""
        from comic_api import state_image_batches, task_queue

        project = state.get_project()
        cid = str((payload or {}).get("character_id") or "")
        if cid and not any(c.id == cid for c in project.characters):
            raise HTTPException(404, "角色不存在")
        jid = new_job(
            "missing_state_images", "补齐所有状态图片" if not cid else "补齐当前角色状态图片"
        )

        def work():
            saved = task_queue.checkpoint("missing_state_images")
            if saved is None:
                saved = {
                    "targets": state_image_batches.targets(project, read(), cid),
                    "completed": [],
                    "skipped": [],
                }
                task_queue.save_checkpoint("missing_state_images", saved)
            completed, skipped, failures = saved["completed"], saved["skipped"], []
            settled = set(completed) | set(skipped)
            targets = [
                (character_id, state_id)
                for character_id, state_id in saved["targets"]
                if state_id not in settled
            ]
            for index, (character_id, state_id) in enumerate(targets):
                task_queue.clear_image_progress(jid)
                update_job(
                    jid, f"补齐状态图片 {index + 1}/{len(targets)}", index / max(1, len(targets))
                )
                # Another queued task or manual edit may have filled/deleted it.
                current = state_store.find(
                    read().get("characters", {}).get(character_id, {}).get("states", []), state_id
                )
                if (
                    current is None
                    or current.get("deleted_at")
                    or state_image_batches.has_image(current)
                ):
                    skipped.append(state_id)
                    task_queue.save_checkpoint("missing_state_images", saved)
                    continue
                try:
                    generate(
                        {"character_id": character_id, "state_id": state_id, "_within_batch": True}
                    )
                    completed.append(state_id)
                    task_queue.save_checkpoint("missing_state_images", saved)
                except task_queue.Cancelled:
                    raise
                except Exception as error:
                    failures.append(
                        {
                            "state_id": state_id,
                            "name": current.get("name", state_id),
                            "error": str(error)[:500],
                        }
                    )
            return {
                "message": (
                    f"已补齐 {len(completed)} 张，跳过 {len(skipped)} 张，失败 {len(failures)} 张"
                    if saved["targets"]
                    else "所有状态均已有图片，无需补齐"
                ),
                "state_ids": completed,
                "skipped": skipped,
                "failed_items": failures,
                "batch_counts": {
                    "completed": len(completed),
                    "skipped": len(skipped),
                    "failed": len(failures),
                },
            }

        run_job(jid, work)
        return {"job_id": jid}

    @app.post("/api/character/states/generate-all")
    def generate_all_states(payload: dict):
        """重新生成当前角色的全部状态图片"""
        from comic_api import task_queue

        project = state.get_project()
        cid = str(payload.get("character_id", ""))
        character = next((c for c in project.characters if c.id == cid), None)
        if character is None:
            raise HTTPException(404, "角色不存在")
        rows = [
            a
            for a in read().get("characters", {}).get(cid, {}).get("states", [])
            if not a.get("deleted_at")
        ]
        if not rows:
            raise HTTPException(400, "暂无可生成的状态，请先提取或新增状态")
        jid = new_job("all_state_images", f"重新生成「{character.name}」全部状态图片")

        def work():
            saved = task_queue.checkpoint("character_states")
            if saved is None:
                saved = {"targets": [asset["id"] for asset in rows], "completed": []}
                task_queue.save_checkpoint("character_states", saved)
            completed, failures = saved["completed"], []
            pending = set(saved["targets"]) - set(completed)
            remaining = [asset for asset in rows if asset["id"] in pending]
            for index, asset in enumerate(remaining):
                task_queue.clear_image_progress(jid)
                update_job(
                    jid,
                    f"状态图 {index + 1}/{len(remaining)} · {asset['name']}",
                    index / len(remaining),
                )
                try:
                    generate({"character_id": cid, "state_id": asset["id"], "_within_batch": True})
                    completed.append(asset["id"])
                    task_queue.save_checkpoint("character_states", saved)
                except task_queue.Cancelled:
                    raise
                except Exception as error:
                    failures.append(
                        {"state_id": asset["id"], "name": asset["name"], "error": str(error)[:1000]}
                    )
            skipped = len(set(saved["targets"]) - set(completed)) - len(failures)
            return {
                "message": f"已重新生成 {len(completed)} 张，跳过 {skipped} 张，失败 {len(failures)} 张",
                "state_ids": completed,
                "failed_items": failures,
                "batch_counts": {
                    "completed": len(completed),
                    "skipped": skipped,
                    "failed": len(failures),
                },
            }

        run_job(jid, work)
        return {"job_id": jid}

    @app.post("/api/character/state/generate")
    def generate(payload: dict):
        """生成角色的单个状态资产"""
        project = state.get_project()
        cid, sid = str(payload.get("character_id")), str(payload.get("state_id"))
        character = next((c for c in project.characters if c.id == cid), None)
        data = read()
        asset = state_store.find(data["characters"].get(cid, {}).get("states", []), sid)
        if character is None or asset is None:
            raise HTTPException(404, "角色或状态不存在")
        from comic_api import task_queue

        inline = bool(payload.get("_within_batch") and task_queue.CURRENT.get())
        jid = (
            task_queue.CURRENT.get()
            if inline
            else new_job("character_state", f"生成「{character.name}」·{asset['name']}")
        )
        pipe = state.pipeline()
        if not inline:
            attach_job(pipe, jid)

        def report(message, progress):
            if inline:
                if task_queue.cancellation_requested():
                    raise task_queue.Cancelled("用户取消")
            else:
                update_job(jid, message, progress)

        def work():
            from comic_pipeline import state_assets

            # Queue waiting and synchronous edits may have changed this state.
            data = read()
            asset = state_store.find(data.get("characters", {}).get(cid, {}).get("states", []), sid)
            if asset is None:
                raise ValueError("状态已删除，请刷新后重试")
            from comic_pipeline.scene_planning import compile_scene

            report("结合原文规划位置、姿势与服装细节", 0.05)
            compile_scene(project, character, asset, pipe.text)
            from comic_pipeline.scene_consistency import review_scene

            report("检查姿势、人物位置与接触关系，自动整理冲突", 0.15)
            review_scene(project, character, asset, pipe.text)
            state_store.save_library(key(), data)
            report("按场景与动作生成单张状态图", 0.2)
            image_path, revision = state_assets.generate(project, character, asset)
            report("正在保存状态图", 0.97)
            asset.setdefault("versions", []).append(
                {
                    "path": image_path,
                    "revision": revision,
                    "reference": asset.pop("_generation_reference", {}),
                    "sampling": asset.pop("_generation_sampling", {}),
                    "description": asset["description"],
                    "style": project.style,
                    "edited_at": asset.get("edited_at"),
                    "consistency": copy.deepcopy(
                        (asset.get("scene_plan") or {}).get("consistency", {})
                    ),
                    "scene_details": copy.deepcopy(asset.get("scene_details", {})),
                    "render_summary": (asset.get("scene_plan") or {}).get("render_summary", ""),
                    "prompt_sha256": hashlib.sha256(
                        state_assets.state_prompt(project, character, asset).encode()
                    ).hexdigest(),
                }
            )
            asset["image"] = image_path
            asset["needs_regeneration"] = False
            character.extra_looks["state:" + asset["id"]] = {
                "main_visual": image_path,
                "description": asset["description"],
                "state_name": asset["name"],
            }
            project.save()
            state_store.save_library(key(), state_store.normalize(data))
            return asset

        if inline:
            return work()
        run_job(jid, work)
        return {"job_id": jid}

    @app.post("/api/shot/state")
    def bind_state(payload: dict):
        project = state.get_project()
        shot = project.shot_by_id(str(payload.get("shot_id", "")))
        character = next(
            (c for c in project.characters if c.id == payload.get("character_id")), None
        )
        if shot is None or character is None or character.name not in shot.characters:
            raise HTTPException(400, "分镜角色不存在")
        sid = str(payload.get("state_id", ""))
        if sid:
            look = "state:" + sid
            if not character.extra_looks.get(look, {}).get("main_visual"):
                raise HTTPException(400, "请先生成此状态的参考图")
            shot.look_override[character.name] = look
        else:
            shot.look_override.pop(character.name, None)
        project.save()
        return {"look_override": shot.look_override}

    @app.post("/api/novel/index")
    def index(payload: dict | None = None):
        """整本小说人物与连续性索引"""
        project = state.get_project()
        if project.book_id:
            from comic_pipeline.chapters import root_book

            project = root_book(project)
        text = normalize_novel(project.novel_text)
        if not text.strip():
            raise HTTPException(400, "请先上传并保存小说")
        from comic_api import task_queue

        inline = bool((payload or {}).get("_within_auto") and task_queue.CURRENT.get())
        jid = (
            task_queue.CURRENT.get()
            if inline
            else new_job("novel_index", "整本小说人物与连续性索引")
        )
        pipe = state.pipeline()
        if not inline:
            attach_job(pipe, jid)

        def work():
            digest = hashlib.sha256(text.encode()).hexdigest()
            data = read()
            if data.get("text_hash") != digest or data.get("index_version") != long_novel.VERSION:
                # Retain manual state assets; invalidate only cached text analysis.
                for row in data["characters"].values():
                    for asset in row.get("states", []):
                        if asset.get("source") == "extracted":
                            asset["stale"] = True
                data.update(
                    chunks=[],
                    coverage=0,
                    conflicts=[],
                    text_hash=digest,
                    index_version=long_novel.VERSION,
                )
            if data.get("text_hash") == digest and data.get("coverage", 0) >= 1:
                state_store.save_library(key(), state_store.normalize(data))
                return {
                    "message": "全文索引已完成，复用现有人物和状态",
                    "coverage": 1,
                    "chunks": len(data["chunks"]),
                    "characters": len(project.characters),
                }
            completed = {(r["offset"], r["end"]) for r in data["chunks"]}
            runner = long_novel.Runner(
                project,
                pipe.text,
                "index",
                progress=lambda message, value: update_job(
                    jid, message, 0.01 + value * 0.18 if inline else value
                ),
                cancelled=pipe._check_stop,
            )

            def make_messages(chunk, index, total, prior):
                names = long_novel.roster(runner.initial_characters, chunk)
                return [
                    {
                        "role": "system",
                        "content": "你是小说连续性档案员。仅根据原文，输出JSON对象：characters:[{name,aliases:[],gender,age,identity,appearance,states:[{name,description,evidence,chapter,scene_details:{location,pose,body_orientation,hands,legs,gaze,props,camera,lighting,clothing_details,supporting_characters}}]}],events:[{summary,evidence}],conflicts:[字符串],continuity_summary:字符串（结合前文摘要更新人物去向、关键物品、时间与伤势，最多1500字）。evidence必须是原文连续短引文，状态记录服装、发型、伤势、年龄阶段等；不要凭空补充。姓名规范化，使用已知角色的规范姓名，服装、阶段、职业描述或参考图变化不创建新人物。只有身份确实不同才报冲突；剧情矛盾、感情纠葛不是人物身份冲突。仅输出本段实际出现的人物。evidence逐字复制本段10至60字，不可改写、不可用省略号；没有明确服装状态就返回空states。代词不能作为姓名。"
                        + EXTRACTION_RULE,
                    },
                    {
                        "role": "user",
                        "content": "前文连续性摘要："
                        + prior
                        + "\n已知角色："
                        + json.dumps(names, ensure_ascii=False)
                        + "\n原文："
                        + chunk,
                    },
                ]

            for number, record in enumerate(runner.iterate(make_messages)):
                offset = record["start"]
                chunk = text[offset : record["end"]]
                if (offset, record["end"]) in completed:
                    continue
                result = record["result"]
                if not isinstance(result, dict):
                    raise ValueError("索引结果必须是JSON对象")
                for found in result.get("characters", []):
                    name = str(found.get("name", "")).strip()
                    if not name or name in ("他", "她", "它", "我", "你"):
                        continue
                    aliases = [str(a) for a in found.get("aliases", []) if str(a)]
                    if name not in chunk and not any(a in chunk for a in aliases):
                        data["conflicts"].append(f"角色名缺少本段依据，已忽略：{name}")
                        continue
                    candidates = [
                        c
                        for c in project.characters
                        if name == c.name or name in c.aliases or c.name in aliases
                    ]
                    if len(candidates) > 1:
                        data["conflicts"].append(f"姓名/别名冲突需确认：{name}")
                        continue
                    if len(candidates) == 1:
                        from comic_pipeline.cast_registry import compatible

                        if not compatible(candidates[0].to_dict(), found):
                            data["conflicts"].append(f"人物 {name} 的身份信息冲突，未自动合并")
                            continue
                    character = (
                        candidates[0]
                        if candidates
                        else Character(name=name, first_appearance=str(offset))
                    )
                    if not candidates:
                        project.characters.append(character)
                    for attr in ("gender", "age", "identity", "appearance"):
                        if not getattr(character, attr) and found.get(attr):
                            setattr(character, attr, str(found[attr])[:300])
                    character.aliases = list(dict.fromkeys(character.aliases + aliases))
                    row = data["characters"].setdefault(character.id, {"states": []})
                    for value in found.get("states", []):
                        if not personal_state(value, character, project.characters):
                            continue
                        evidence = str(value.get("evidence", "")).strip()
                        located = long_novel.locate_evidence(chunk, evidence)
                        if located is not None:
                            evidence = chunk[located[0] : located[1]]
                        if located is None:
                            data["conflicts"].append(f"{name}：未找到可核验状态引文，已忽略")
                            continue
                        state_store.upsert_extracted(
                            row["states"],
                            character.id,
                            value,
                            evidence,
                            offset + chunk.find(evidence),
                        )
                events = [
                    v
                    for v in result.get("events", [])
                    if isinstance(v, dict) and v.get("evidence") and str(v["evidence"]) in chunk
                ]
                data["continuity_summary"] = str(
                    result.get("continuity_summary", data.get("continuity_summary", ""))
                )[:4000]
                data["chunks"].append(
                    {
                        "offset": offset,
                        "end": offset + len(chunk),
                        "events": events,
                        "number": number + 1,
                    }
                )
                data.setdefault("plot_threads", []).extend(
                    str(v) for v in result.get("conflicts", [])
                )
                data["conflicts"] = list(dict.fromkeys(data["conflicts"]))
                data["plot_threads"] = list(dict.fromkeys(data["plot_threads"]))
                data["coverage"] = long_novel.covered_chars(
                    [{"start": r["offset"], "end": r["end"]} for r in data["chunks"]]
                ) / max(1, len(text))
                data["source_length"] = len(text)
                project.save()
                state_store.save_library(key(), state_store.normalize(data))
            from comic_api.state_extraction import prune_interactions

            for character in project.characters:
                prune_interactions(data, character, project.characters)
            state_store.save_library(key(), state_store.normalize(data))
            project.settings["global_cast_source_hash"] = digest
            project.save()
            current = state.get_project()
            if current.book_id == project.id:
                from comic_pipeline.chapters import refresh_assets

                refresh_assets(current, project)
                current.save()
            return {
                "coverage": data["coverage"],
                "chunks": len(runner.records),
                "characters": len(project.characters),
            }

        if inline:
            return work()
        run_job(jid, work)
        return {"job_id": jid}
