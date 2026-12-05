"""LoRA administration and durable image outpainting actions."""

import copy
import time
from pathlib import Path

import requests
from fastapi import HTTPException

from comic_api import database as db
from comic_api import lora_store, state_store
from comic_pipeline import chapters, outpaint, studio
from comic_pipeline.models import Project


def install(app, state, new_job, run_job, attach_job, update_job):
    @app.get("/api/loras")
    def listing(refresh: bool = False):
        files, warning = [], ""
        if refresh:
            try:
                files = lora_store.installed()
            except (requests.RequestException, ValueError) as error:
                warning = "无法读取ComfyUI权重列表：" + str(error)
        return {
            "items": lora_store.records(),
            "profiles": lora_store.profiles(),
            "files": files,
            "warning": warning,
        }

    @app.post("/api/loras/save")
    def save(payload: dict):
        try:
            return lora_store.save(payload)
        except (ValueError, requests.RequestException) as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/loras/profiles")
    def profiles(payload: dict):
        try:
            return {
                "message": "LoRA组合已保存，下次出图生效",
                "profiles": lora_store.save_profiles(payload),
            }
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/loras/delete")
    def delete(payload: dict):
        try:
            return {
                "message": "已删除",
                "deleted_at": lora_store.delete(str(payload.get("id", ""))),
            }
        except ValueError as error:
            raise HTTPException(404, str(error)) from error

    @app.get("/api/outpaint/info")
    def info(path: str):
        try:
            return outpaint.source_info(path)
        except (ValueError, OSError) as error:
            raise HTTPException(400, str(error)) from error

    def target_project(identifier):
        current = state.get_project()
        root = chapters.root_book(current)
        allowed = {
            root.id,
            current.id,
            *[r["project_id"] for r in root.chapters if not r.get("deleted_at")],
        }
        if identifier not in allowed:
            raise HTTPException(400, "图片所属作品与当前工作区不一致")
        if identifier == current.id:
            return current
        return Project.load(chapters.path_for(identifier))

    @app.post("/api/outpaint/start")
    def start(payload: dict):
        project = target_project(str(payload.get("asset_project_id") or state.get_project().id))
        try:
            selected = lora_store.resolve("outpaint", payload.get("loras"))
            outpaint.margins(outpaint.source_info(payload.get("source_path", "")), payload)
        except (ValueError, OSError) as error:
            raise HTTPException(400, str(error)) from error
        jid = new_job("outpaint", "扩展图片画布")
        pipe = state.pipeline()
        attach_job(pipe, jid)

        def work():
            result = outpaint.run(
                payload,
                project.id,
                selected,
                lambda message, progress: update_job(jid, message, progress),
            )
            result["created_at"] = time.time()
            db.save("outpaint:" + result["outpaint_id"], result)
            from comic_pipeline.export_results import artifact

            return {
                **result,
                "message": "扩图完成，原图保留",
                "downloads": [artifact(result["image_path"], "png")],
            }

        run_job(jid, work)
        return {"job_id": jid}

    @app.get("/api/outpaint/result/{identifier}")
    def result(identifier: str):
        value = db.get("outpaint:" + identifier)
        if not value:
            raise HTTPException(404, "扩图结果不存在")
        target_project(value["project_id"])
        return value

    @app.post("/api/outpaint/apply")
    def apply(payload: dict):
        value = db.get("outpaint:" + str(payload.get("outpaint_id", "")))
        if not value:
            raise HTTPException(404, "扩图结果不存在")
        project = target_project(value["project_id"])
        root = chapters.root_book(project)
        jid = new_job("outpaint_apply", "采用扩图版本")

        def work():
            if value.get("applied"):
                return {"message": "此扩图版本已采用", "image_path": value["image_path"]}
            source, output = value["source_path"], value["image_path"]
            if not Path(output).is_file():
                raise ValueError("扩图文件不存在")
            if outpaint.source_info(source)["source_version"] != value["source_version"]:
                raise ValueError("原图已被修改，未覆盖当前资产；扩图结果仍可单独下载")
            matched = 0
            # Uploaded face_source / pose_source are intentionally never replaced.
            for character in root.characters:
                for field in ("main_visual", "face_ref", "pose_sheet", "triple_view", "top_view"):
                    if getattr(character, field, "") == source:
                        setattr(character, field, output)
                        matched += 1
                for key, path in list(character.views.items()):
                    if path == source:
                        character.views[key] = output
                        matched += 1
                for look in character.extra_looks.values():
                    for key in ("main_visual", "face_ref", "pose_sheet", "triple_view", "top_view"):
                        if look.get(key) == source:
                            look[key] = output
                            matched += 1
            library = copy.deepcopy(db.get("library:" + root.id) or {"characters": {}})
            for row in library.get("characters", {}).values():
                for asset in row.get("states", []):
                    if not asset.get("deleted_at") and asset.get("image") == source:
                        asset.setdefault("versions", []).append(
                            {
                                "path": output,
                                "revision": value["outpaint_id"],
                                "description": asset.get("description", ""),
                                "style": root.style,
                                "operation": "outpaint",
                            }
                        )
                        asset["image"] = output
                        matched += 1
            for shot in project.shots:
                changed = False
                for field in ("image_path", "raw_image_path"):
                    if getattr(shot, field) == source:
                        setattr(shot, field, output)
                        matched += 1
                        changed = True
                if changed:
                    for page in project.pages:
                        if shot.id in page.shot_ids:
                            page.status = "待合成"
            # Independent creations keep their original metadata/file; the selected
            # image is an overlay in the database, so reference uploads stay intact.
            overrides = db.get("studio_outpaint") or {}
            for creation in studio.history(None):
                if creation.get("image") == source:
                    overrides[creation["id"]] = {
                        "image": output,
                        "source": source,
                        "outpaint_id": value["outpaint_id"],
                    }
                    matched += 1
            if matched:
                db.save("studio_outpaint", overrides)
            if not matched:
                raise ValueError("原图不再是当前作品引用的资产；未覆盖其他图片，扩图结果可单独下载")
            root.save()
            if project.id != root.id:
                project.save()
            state_store.save_library("library:" + root.id, library)
            if state.get_project().id == root.id:
                state.set_project(root)
            elif state.get_project().id == project.id:
                state.set_project(project)
            value.update(applied=True, applied_at=time.time())
            db.save("outpaint:" + value["outpaint_id"], value)
            return {"message": "已采用扩图版本，原始文件保留", "image_path": output}

        run_job(jid, work)
        return {"job_id": jid}
