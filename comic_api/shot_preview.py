"""Synchronous draft-only scene planning for the active project's shots."""

from fastapi import HTTPException


def install(app, state):
    @app.post("/api/shot/preview-details")
    def preview_details(payload: dict):
        from comic_pipeline.shot_editing import preview

        project = state.get_project()
        shot = project.shot_by_id(str(payload.get("shot_id", "")))
        instruction = str(payload.get("instruction", "")).strip()
        draft = payload.get("draft")
        if shot is None:
            raise HTTPException(404, "当前作品没有这个镜头")
        if not instruction or len(instruction) > 2000 or not isinstance(draft, dict):
            raise HTTPException(400, "请填写有效的镜头要求和草稿")
        try:
            return {"details": preview(shot, draft, instruction, state.pipeline().text)}
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
