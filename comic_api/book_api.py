"""Chapter production API, keeping the selected workspace stable during jobs."""

from pathlib import Path

from fastapi import HTTPException

from comic_pipeline import chapters, workflow_state
from comic_pipeline.models import Project


def install(app, state, new_job, run_job, attach_job):
    def book():
        return chapters.root_book(state.get_project())

    def shot_data(project, shot):
        value = shot.to_dict()
        value["status"] = workflow_state.shot_status(project, shot)
        stamps = []
        for path in (shot.image_path, shot.raw_image_path):
            try:
                if path:
                    stamps.append(Path(path).stat().st_mtime_ns)
            except OSError:
                pass
        value["image_version"] = str(max(stamps, default=0))
        if "模型未展开" in shot.review_note:
            value["status"] = "待完善"
        return value

    def response(root):
        return {
            "id": root.id,
            "title": root.title,
            "prepared": root.project_kind == "book",
            "source_chars": len(chapters.normalize_novel(root.novel_text)),
            "chapters": chapters.chapter_list(root),
            "cast_conflicts": list(
                {
                    (r.get("name", ""), r.get("reason", "")): r
                    for r in root.settings.get("cast_conflicts", [])
                }.values()
            ),
            "split_warning": root.settings.get("chapter_split_warning", ""),
        }

    @app.get("/api/book")
    def overview():
        return response(book())

    @app.get("/api/book/chapter/{chapter_id}")
    def detail(chapter_id: str):
        root = book()
        row = next(
            (r for r in root.chapters if r["id"] == chapter_id and not r.get("deleted_at")), None
        )
        if row is None:
            raise HTTPException(404, "章节不存在")
        child = chapters.child_for(root, row)
        return {
            "id": child.id,
            "title": row["title"],
            "refine_status": child.refine_status,
            "core_task": child.core_task,
            "digest": child.refine_digest,
            "cells": child.continuous_cells,
            "shots": [shot_data(child, shot) for shot in child.shots],
            "storyboard_outdated": bool(child.settings.get("storyboard_outdated")),
            "characters": [
                {"id": c.id, "name": c.name, "image": c.main_visual} for c in child.characters
            ],
            "warnings": child.refine_meta.get("warnings", []),
        }

    @app.post("/api/book/chapter/shot/generate")
    def generate_shot(payload: dict):
        """单独生成章节中的一个镜头"""
        from comic_api import task_queue
        from comic_pipeline import imggen, pagelayout
        from comic_pipeline import settings as config

        root = book()
        row = next(
            (
                r
                for r in root.chapters
                if r["id"] == payload.get("chapter_id") and not r.get("deleted_at")
            ),
            None,
        )
        if row is None:
            raise HTTPException(404, "章节不存在")
        child = chapters.child_for(root, row)
        shot = child.shot_by_id(str(payload.get("shot_id", "")))
        if shot is None:
            raise HTTPException(404, "镜头不存在")
        if child.settings.get("storyboard_outdated"):
            raise HTTPException(409, "故事板已更新，请先重新展开本章分镜")
        jid = new_job("chapter_single_shot", f"生成「{row['title']}」第{shot.index}镜")
        pipe = state.pipeline()
        attach_job(pipe, jid)

        def work():
            batch = imggen.ShotBatchGenerator(pipe)
            scope = task_queue.SCOPE.get()
            if scope is not None:
                scope["batch"] = batch
            batch.progress = lambda message, progress: task_queue.update(jid, message, progress)
            try:
                batch.run(
                    child,
                    shot_ids=[shot.id],
                    skip_done=False,
                    bubbles_enabled=bool(payload.get("bubbles", config.BUBBLE_ENABLED_BY_DEFAULT)),
                    bubble_position=config.BUBBLE_DEFAULT_POSITION,
                )
                if task_queue.cancellation_requested():
                    raise task_queue.Cancelled("用户取消")
                if shot.status != "已完成":
                    raise RuntimeError(shot.error or "该镜头未完成出图，请查看任务详情")
                page = child.page_for_shot(shot.id)
                if page is not None and config.PAGE_COMPOSE_ON_GENERATE:
                    pagelayout.compose_page(child, page)
                child.save()
                if state.get_project().id == child.id:
                    state.set_project(child)
                return {
                    "message": f"第{shot.index}镜已生成",
                    "shot_id": shot.id,
                    "image_path": shot.image_path,
                }
            finally:
                if scope is not None:
                    scope["batch"] = None

        run_job(jid, work)
        return {"job_id": jid}

    @app.post("/api/book/chapter/shot/preview-details")
    def preview_shot(payload: dict):
        from comic_pipeline.shot_editing import preview

        root = book()
        row = next(
            (
                r
                for r in root.chapters
                if r["id"] == payload.get("chapter_id") and not r.get("deleted_at")
            ),
            None,
        )
        if row is None:
            raise HTTPException(404, "章节不存在")
        child = chapters.child_for(root, row)
        shot = child.shot_by_id(str(payload.get("shot_id", "")))
        if shot is None:
            raise HTTPException(404, "镜头不存在")
        instruction = str(payload.get("instruction", "")).strip()
        if not instruction or len(instruction) > 2000 or not isinstance(payload.get("draft"), dict):
            raise HTTPException(400, "请填写一句话要求，最多2000字")
        try:
            return {"details": preview(shot, payload["draft"], instruction, state.pipeline().text)}
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.post("/api/book/chapter/shot/extract")
    def extract_shots(payload: dict):
        """从原文提取章节镜头动作过程与定格细节"""
        import json

        root = book()
        row = next(
            (
                r
                for r in root.chapters
                if r["id"] == payload.get("chapter_id") and not r.get("deleted_at")
            ),
            None,
        )
        if row is None:
            raise HTTPException(404, "章节不存在")
        child = chapters.child_for(root, row)
        shots = [s for s in child.shots if not payload.get("shot_id") or s.id == payload["shot_id"]]
        if not shots:
            raise HTTPException(404, "没有可提取的镜头")
        jid = new_job("chapter_shot_details", "提取章节镜头动作与细节")
        pipe = state.pipeline()
        attach_job(pipe, jid)

        def work():
            from comic_api.task_queue import Cancelled, update

            for index, shot in enumerate(shots):
                if pipe._check_stop():
                    raise Cancelled("用户取消")
                update(jid, f"提取镜头细节 {index + 1}/{len(shots)}", index / len(shots))
                source = shot.source_text or shot.source_quote
                if not source.strip():
                    raise ValueError(f"第{shot.index}镜缺少原文依据，请先补充分镜原文")
                result = pipe.text.chat_json(
                    [
                        {
                            "role": "system",
                            "content": "你是多人漫画分镜导演。仅根据给定镜头原文和已引用人物提取细节。完整保留原文的动作顺序、参与者、接触部位、道具、位置和环境，不只概括开头；不编造缺失情节。action_beats为按原文顺序逐项记录的全部可见动作与细节字符串列表，每项标明参与人物。action只选其中一个明确可画瞬间；前后动作留在action_beats，不叠加成多重肢体。多人互动允许，character_actions和char_positions用已引用人物姓名作键，分别明确每人这一帧的动作、朝向、手脚接触对象及相对位置；同一帧的接触和支撑关系必须可同时成立。输出JSON对象：character_outfits:{姓名:本镜实际穿着，优先原文并满足场景常识},caption:字符串（原文支持且画面对话无法充分传达时的简短图外旁白，否则为空）,action_beats:[],scene,description,action,character_actions:{},char_positions:{},props:[],camera,composition,lighting,gaze,expression,focus,time_of_day,mood。description只写当前定格的可见画面，环境可补充合理光线但不改剧情。备选姿态选定一种；不写旁白、心理活动和括号。不得替换或删除人物引用。",
                        },
                        {
                            "role": "user",
                            "content": json.dumps(
                                {
                                    "原文": source,
                                    "已引用人物": shot.characters,
                                    "当前镜头": shot.description,
                                    "原始章节": row["title"],
                                },
                                ensure_ascii=False,
                            ),
                        },
                    ],
                    max_tokens=5000,
                )
                if (
                    not isinstance(result, dict)
                    or not isinstance(result.get("action_beats"), list)
                    or not result["action_beats"]
                    or any(not isinstance(v, str) for v in result["action_beats"])
                ):
                    raise ValueError(f"第{shot.index}镜动作提取结构无效，已保存前序镜头，可重试")
                # Reuse the validated, reference-preserving save path.
                save_shot({"chapter_id": row["id"], "shot_id": shot.id, "details": result})
            return {"message": "动作过程与定格细节已提取，请核对后重新出图", "count": len(shots)}

        run_job(jid, work)
        return {"job_id": jid}

    @app.post("/api/book/chapter/shot/save")
    def save_shot(payload: dict):
        """保存章节镜头画面与多人动作细节"""
        root = book()
        row = next(
            (
                r
                for r in root.chapters
                if r["id"] == payload.get("chapter_id") and not r.get("deleted_at")
            ),
            None,
        )
        if row is None:
            raise HTTPException(404, "章节不存在")
        child = chapters.child_for(root, row)
        shot = child.shot_by_id(str(payload.get("shot_id", "")))
        if shot is None:
            raise HTTPException(404, "镜头不存在")
        patch = payload.get("details")
        if not isinstance(patch, dict):
            raise HTTPException(400, "镜头细节格式错误")
        fields = {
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
        updates = {}
        for key in fields & patch.keys():
            if not isinstance(patch[key], str) or len(patch[key]) > 4000:
                raise HTTPException(400, "镜头文字须为字符串且不超过4000字")
            updates[key] = patch[key].strip()
        for key in ("character_actions", "char_positions", "character_outfits"):
            if key in patch:
                value = patch[key]
                if not isinstance(value, dict) or any(
                    name not in shot.characters or not isinstance(text, str) or len(text) > 1200
                    for name, text in value.items()
                ):
                    raise HTTPException(400, "角色动作与站位必须引用本镜头已有角色")
                updates[key] = value
        if "props" in patch:
            if not isinstance(patch["props"], list) or any(
                not isinstance(p, str) or len(p) > 200 for p in patch["props"]
            ):
                raise HTTPException(400, "道具格式错误")
            updates["props"] = patch["props"][:50]
        if "action_beats" in patch:
            if not isinstance(patch["action_beats"], list) or any(
                not isinstance(v, str) or len(v) > 4000 for v in patch["action_beats"]
            ):
                raise HTTPException(400, "动作过程格式错误")
            updates["action_beats"] = patch["action_beats"]
        visual_changed = any(
            key != "caption" and getattr(shot, key) != value for key, value in updates.items()
        )
        for key, value in updates.items():
            setattr(shot, key, value)
        if visual_changed:
            if shot.image_path or shot.raw_image_path:
                shot.status = "待重新生成"
            shot.review_note = "镜头细节已修改；已有图片保留，重新出图后应用"
        elif payload.get("confirm_beat") is True and "模型未展开" in shot.review_note:
            shot.review_note = "故事板节拍已核对"
        for page in child.pages:
            if shot.id in page.shot_ids:
                page.status = "待合成"
                if page.captions:
                    page.caption_texts = [s.caption for s in child.pages_shots(page)]
        child.save()
        if state.get_project().id == child.id:
            state.set_project(child)
        return {"message": "镜头细节已保存", "shot_id": shot.id}

    @app.post("/api/book/prepare")
    def prepare(payload: dict | None = None):
        """识别原文章节并创建逐章制作清单"""
        root = book()
        pipe = state.pipeline()
        jid = new_job("book_prepare", "全书章节拆分")
        attach_job(pipe, jid)

        def work():
            chapters.prepare(root, pipe)
            return response(root)

        run_job(jid, work)
        return {"job_id": jid}

    def execute(payload, stage):
        root = book()
        pipe = state.pipeline()
        data = payload or {}
        titles = {"refine": "逐章精修故事板", "storyboard": "逐章展开分镜", "auto": "生成样章"}
        jid = new_job("book_" + stage, titles[stage])
        attach_job(pipe, jid)

        def work():
            ids = [str(data["chapter_id"])] if data.get("chapter_id") else data.get("chapter_ids")
            result = chapters.process(
                root,
                pipe,
                stage,
                ids,
                bool(data.get("force", False)),
                export=stage != "auto",
                collect_failures=True,
            )
            current = state.get_project()
            if current.book_id == root.id and chapters.path_for(current.id).exists():
                state.set_project(Project.load(chapters.path_for(current.id)))
            return result

        run_job(jid, work)
        return {"job_id": jid}

    @app.post("/api/book/refine")
    def refine(payload: dict | None = None):
        """逐章生成动态故事板，保留各章全部节拍"""
        return execute(payload, "refine")

    @app.post("/api/book/storyboard")
    def storyboard(payload: dict | None = None):
        """逐章将故事板展开为镜头并保存对应关系"""
        return execute(payload, "storyboard")

    @app.post("/api/book/sample")
    def sample(payload: dict):
        """按完整流程制作指定样章，并保留为可继续编辑的预览。"""
        if not payload.get("chapter_id"):
            raise HTTPException(400, "请选择用于样章预览的章节")
        return execute(payload, "auto")

    @app.post("/api/book/chapter/delete")
    def delete_chapter(payload: dict):
        from comic_api import database as db
        from comic_api import task_queue

        root = book()
        with task_queue.LOCK:
            if task_queue.busy(root.id):
                raise HTTPException(409, "作品有未结束任务，请结束后再删除章节")
            row = next(
                (
                    r
                    for r in root.chapters
                    if r["id"] == payload.get("chapter_id") and not r.get("deleted_at")
                ),
                None,
            )
            if row is None:
                raise HTTPException(404, "章节不存在")
            deleted_at = db.archive("chapter", row["id"], dict(row))
            row["deleted_at"] = deleted_at
            path = chapters.path_for(row["project_id"])
            if path.exists():
                child = Project.load(path)
                child.deleted_at = deleted_at
                child.project_kind = "deleted_chapter"
                child.save()
                db.delete_document("project:" + child.id)
            root.save()
            state.set_project(root)
        return {"message": "章节已删除", "deleted_at": deleted_at}

    @app.post("/api/book/chapter/open")
    def open_chapter(payload: dict):
        root = book()
        row = next(
            (
                r
                for r in root.chapters
                if r["id"] == payload.get("chapter_id") and not r.get("deleted_at")
            ),
            None,
        )
        if row is None:
            raise HTTPException(404, "章节不存在")
        child = chapters.child_for(root, row)
        child.save()
        state.set_project(child)
        return {
            "project_id": child.id,
            "title": child.title,
            "message": "已打开章节，可单独出图、管理气泡与导出",
        }

    @app.post("/api/book/open")
    def open_book():
        root = book()
        state.set_project(root)
        return {"project_id": root.id, "title": root.title, "message": "已返回全书工作台"}
