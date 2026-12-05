"""Bind each browser request to its project instead of a process-wide last tab."""

import re
from pathlib import Path

from fastapi.responses import JSONResponse

from comic_api import task_queue
from comic_pipeline import settings
from comic_pipeline.models import Project


def install(app):
    @app.middleware("http")
    async def scoped_project(request, call_next):
        pid = request.headers.get("x-project-id", "")
        path = request.url.path
        if (
            not pid
            or not path.startswith("/api/")
            or path in ("/api/project/load", "/api/project/new")
            or path.startswith("/api/auth/")
        ):
            return await call_next(request)
        # Authentication middleware remains responsible for unauthenticated requests.
        from comic_api.auth import identity

        if not identity(request):
            return await call_next(request)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", pid):
            return JSONResponse({"detail": "无效的作品编号"}, status_code=400)
        try:
            project = Project.load(Path(settings.PROJECT_DIR) / (pid + ".json"))
            if project.book_id:
                from comic_pipeline.chapters import refresh_assets, root_book

                refresh_assets(project, root_book(project))
        except (OSError, ValueError):
            return JSONResponse({"detail": "作品不存在或已删除，请重新选择"}, status_code=404)
        batch = next(
            (
                live.get("batch")
                for live in list(task_queue.SCOPES.values())
                if live.get("project") is not None and live["project"].id == project.id
            ),
            None,
        )
        token = task_queue.SCOPE.set({"project": project, "pipe": None, "batch": batch})
        try:
            return await call_next(request)
        finally:
            task_queue.SCOPE.reset(token)
