"""Durable resource lanes with isolated task state and per-book write exclusion.

Replay serializable API commands, never pickle closures. Interrupted work is
explicitly failed on restart, so costly image generation is not replayed silently.
"""

import contextvars
import copy
import inspect
import os
import threading
import time
import uuid

from fastapi import HTTPException, Query

from comic_api import database as db

CURRENT = contextvars.ContextVar("task", default=None)
LOCK = threading.RLock()
WAKE = threading.Event()
STOP = threading.Event()
HANDLERS = {}
TITLE = {}
ITEMS = {}
THREAD = None
LEASE = None
SCOPE = contextvars.ContextVar("task_scope", default=None)
SCOPES = {}
RUNNING = {}
DRAIN = threading.Event()


def resources_for(path, payload=None):
    if path in ("/api/book/sample", "/api/book/chapter/shot/generate"):
        return ["text", "image"]
    if path in ("/api/generate/start", "/api/generate/single"):
        return ["image"]
    if path == "/api/book/chapter/shot/extract":
        return ["text"]
    if path == "/api/outpaint/start":
        return ["image"]
    if path == "/api/outpaint/apply":
        return ["io"]
    if path == "/api/service/load-image-model":
        return ["image"]
    if path in ("/api/service/load-text-model", "/api/studio/rewrite-preview"):
        return ["text"]
    if path in (
        "/api/export",
        "/api/export/strip",
        "/api/character/state",
        "/api/book/chapter/shot/save",
    ):
        return ["io"]
    if path in ("/api/character/states/extract", "/api/character/state/preview-details"):
        return ["text"]
    if path == "/api/character/state/generate":
        return ["text", "image"]
    if path == "/api/styles/preview":
        return ["image"]
    if path.startswith(("/api/generate/", "/api/character/", "/api/studio/")) or path in (
        "/api/auto/start",
        "/api/storyboard/grid25",
        "/api/storyboard/poses25",
    ):
        return ["text", "image"]
    return ["text"]


def capacities():
    return {
        name: max(
            1, min(8, int(os.environ.get("COMIC_" + name.upper() + "_CONCURRENCY", str(default))))
        )
        for name, default in (("text", 1), ("image", 1), ("io", 2))
    }


def group(item):
    return item.get("group_id") or item["project_id"]


def requirements(item):
    return item.get("resources") or resources_for(item["path"], item.get("payload"))


def waiting_reason(item, running, limits=None):
    limits = limits or capacities()
    for other in running:
        if (
            group(item) == group(other)
            and item["path"]
            not in ("/api/studio/generate", "/api/studio/rewrite-preview", "/api/styles/preview")
            and other["path"]
            not in ("/api/studio/generate", "/api/studio/rewrite-preview", "/api/styles/preview")
        ):
            return "等待同一作品的数据依赖完成 · " + other["id"]
    for resource in requirements(item):
        if sum(resource in requirements(other) for other in running) >= limits[resource]:
            return (
                "等待"
                + {"text": "文字模型", "image": "图像模型", "io": "导出资源"}[resource]
                + "空闲"
            )
    return ""


class Cancelled(RuntimeError):
    pass


def persist(item):
    db.task_save(copy.deepcopy(item))


def busy(project_id=None):
    with LOCK:
        return any(
            i["state"] in ("queued", "running", "cancelling")
            and (project_id is None or group(i) == project_id)
            for i in ITEMS.values()
        )


def enqueue(path, payload, project_id, retry_of=None, group_id=None):
    with LOCK:
        duplicate = next(
            (
                i
                for i in ITEMS.values()
                if i["state"] in ("queued", "running", "cancelling")
                and i["path"] == path
                and i["project_id"] == project_id
                and i["payload"] == payload
            ),
            None,
        )
        if duplicate:
            return duplicate["id"]
        if sum(i["state"] == "queued" for i in ITEMS.values()) >= 100:
            raise HTTPException(429, "队列已满，请稍后重试")
        item = dict(
            id=uuid.uuid4().hex[:12],
            path=path,
            payload=payload,
            project_id=project_id,
            group_id=group_id or project_id,
            resources=resources_for(path, payload),
            kind=path.rsplit("/", 1)[-1],
            title=TITLE.get(path, path),
            state="queued",
            progress=0.0,
            message="等待执行",
            error="",
            result=None,
            created=time.time(),
            queued_at=time.time(),
            started=None,
            ended=None,
            cancel_requested=False,
            retry_of=retry_of,
        )
        persist(item)
        ITEMS[item["id"]] = item
    WAKE.set()
    return item["id"]


def register(kind, title):
    jid = CURRENT.get()
    if not jid:
        raise RuntimeError("生成任务必须通过持久化队列提交")
    with LOCK:
        item = ITEMS[jid]
        item.update(kind=kind, title=title)
        persist(item)
    return jid


def checkpoint(name):
    with LOCK:
        item = ITEMS.get(CURRENT.get())
        return copy.deepcopy(item.get("checkpoints", {}).get(name)) if item else None


def save_checkpoint(name, value):
    with LOCK:
        item = ITEMS.get(CURRENT.get())
        if item:
            item.setdefault("checkpoints", {})[name] = copy.deepcopy(value)
            persist(item)


def clear_image_progress(jid):
    with LOCK:
        item = ITEMS.get(jid)
        if item and item.pop("image_progress", None):
            persist(item)


def update(jid, message="", progress=None):
    with LOCK:
        item = ITEMS[jid]
        if item["cancel_requested"]:
            raise Cancelled("用户取消")
        if message:
            item["message"] = message
        if progress is not None:
            item["progress"] = max(0.0, min(1.0, float(progress)))
        persist(item)


def finish(jid, result=None, error=""):
    with LOCK:
        item = ITEMS[jid]
        batch_failed = isinstance(result, dict) and bool(result.get("failed_items"))
        if item["cancel_requested"]:
            state = "cancelled"
        elif batch_failed:
            state = "partial" if result.get("batch_counts", {}).get("completed") else "failed"
        else:
            state = "failed" if error else "done"
        item.update(
            state=state,
            result=result,
            error=error,
            ended=time.time(),
            message=error or ("已取消" if state == "cancelled" else "已完成"),
        )
        item.pop("image_progress", None)
        if batch_failed and state in ("partial", "failed"):
            item["message"] = result["message"]
            item["progress"] = 1.0
        if state == "done":
            item["progress"] = 1.0
            if isinstance(result, dict) and result.get("batch_counts") is not None:
                item["message"] = result.get("message", "已完成")
            if isinstance(result, dict) and result.get("status") == "partial":
                item["message"] = "导出部分完成，请查看下载文件与提醒"
            if isinstance(result, dict) and result.get("status") == "skipped":
                item["message"] = result.get("message", "此步骤无需执行，已跳过")
        persist(item)


def run(jid, fn):
    # Called in the task execution thread with its own context and reporter.
    result = fn()
    finish(jid, result)


def payload(item, include_result=True):
    value = {
        k: copy.deepcopy(v)
        for k, v in item.items()
        if k not in ("payload", "result", "checkpoints")
    }
    if value.get("state") not in ("running", "cancelling", "queued"):
        value.pop("image_progress", None)
    if include_result:
        value["result"] = copy.deepcopy(item.get("result"))
    elif isinstance(item.get("result"), dict):
        result = item["result"]
        value["result"] = {
            key: result[key]
            for key in (
                "message",
                "scene_details",
                "outpaint_id",
                "image_path",
                "prompt",
                "negative",
                "meta",
                "status",
                "downloads",
                "warnings",
                "omitted",
                "pdf_path",
                "zip_path",
                "output_dir",
                "counts",
                "coverage",
                "chunks",
                "batch_counts",
                "book_id",
                "failed_items",
            )
            if key in result
        }
    value["resources"] = requirements(item)
    value["elapsed"] = round((item["ended"] or time.time()) - (item["started"] or time.time()), 1)
    queued = [
        i["id"]
        for i in sorted(ITEMS.values(), key=lambda value: value.get("queued_at", value["created"]))
        if i["state"] == "queued"
    ]
    value["queue_position"] = queued.index(item["id"]) + 1 if item["id"] in queued else 0
    return value


def execute(item, state):
    from pathlib import Path

    from comic_pipeline import settings
    from comic_pipeline.models import Project

    token = CURRENT.set(item["id"])
    scope = {"project": None, "pipe": None, "batch": None}
    scoped_token = None
    try:
        path = Path(settings.PROJECT_DIR) / (item["project_id"] + ".json")
        if path.exists():
            scope["project"] = Project.load(path)
        elif state.get_project().id == item["project_id"]:
            scope["project"] = Project.from_dict(state.get_project().to_dict())
        else:
            raise RuntimeError("任务所属项目不存在")
        if scope["project"].book_id:
            from comic_pipeline.chapters import refresh_assets, root_book

            refresh_assets(scope["project"], root_book(scope["project"]))
        SCOPES[item["id"]] = scope
        scoped_token = SCOPE.set(scope)
        handler = HANDLERS[item["path"]]
        result = handler(item["payload"]) if inspect.signature(handler).parameters else handler()
        if item["state"] in ("running", "cancelling"):
            finish(item["id"], result)
    except Cancelled:
        finish(item["id"])
    except Exception as exc:
        finish(item["id"], error=str(exc)[:2000])
    finally:
        if scoped_token is not None:
            SCOPE.reset(scoped_token)
        with state.lock:
            if (
                scope["project"] is not None
                and state.project is not None
                and state.project.id == item["project_id"]
                and item["path"] != "/api/studio/generate"
            ):
                state.project = scope["project"]
        SCOPES.pop(item["id"], None)
        CURRENT.reset(token)
        with LOCK:
            RUNNING.pop(item["id"], None)
        WAKE.set()


def worker(state):
    while not STOP.is_set():
        if not DRAIN.is_set():
            with LOCK:
                running = [ITEMS[jid] for jid in RUNNING]
                for item in sorted(
                    ITEMS.values(), key=lambda value: value.get("queued_at", value["created"])
                ):
                    if item["state"] != "queued":
                        continue
                    reason = waiting_reason(item, running)
                    if reason:
                        if item["message"] != reason:
                            item["message"] = reason
                            persist(item)
                        continue
                    item.update(state="running", started=time.time(), message="正在执行")
                    persist(item)
                    thread = threading.Thread(
                        target=execute,
                        args=(item, state),
                        daemon=True,
                        name="comic-task-" + item["id"],
                    )
                    RUNNING[item["id"]] = thread
                    running.append(item)
                    thread.start()
        WAKE.wait(1)
        WAKE.clear()


def start(state):
    global THREAD, LEASE
    # Fail fast if a second web process is accidentally configured against this DB.
    LEASE = db.engine().connect()
    if db.engine().dialect.name == "postgresql":
        from sqlalchemy import text

        if not LEASE.execute(text("SELECT pg_try_advisory_lock(78703201)")).scalar():
            raise RuntimeError("漫画工作流已有运行实例；请使用单个应用进程")
    for item in db.tasks():
        document = db.get("project:" + item["project_id"]) or {}
        item.setdefault("group_id", document.get("book_id") or item["project_id"])
        item.setdefault("resources", resources_for(item["path"], item.get("payload")))
        if item["state"] in ("running", "cancelling"):
            item.update(
                state="failed",
                error="服务重启中断了任务；可重试并继续处理未完成的工作",
                ended=time.time(),
            )
            persist(item)
        ITEMS[item["id"]] = item
    STOP.clear()
    DRAIN.clear()
    THREAD = threading.Thread(target=worker, args=(state,), daemon=True, name="model-queue")
    THREAD.start()


def stop():
    STOP.set()
    WAKE.set()
    if THREAD:
        THREAD.join(timeout=3)
    if LEASE and not RUNNING and not (THREAD and THREAD.is_alive()):
        LEASE.close()


def install(app, state):
    paths = {
        "/api/book/prepare",
        "/api/outpaint/start",
        "/api/outpaint/apply",
        "/api/book/chapter/shot/save",
        "/api/book/chapter/shot/generate",
        "/api/book/refine",
        "/api/book/storyboard",
        "/api/book/sample",
        "/api/analyze",
        "/api/refine/start",
        "/api/auto/start",
        "/api/character/design",
        "/api/character/images",
        "/api/character/all-images",
        "/api/character/all-assets",
        "/api/character/regenerate",
        "/api/character/top-generate",
        "/api/character/add-look",
        "/api/storyboard/decompose",
        "/api/storyboard/grid25",
        "/api/storyboard/poses25",
        "/api/storyboard/enhance",
        "/api/storyboard/director",
        "/api/generate/start",
        "/api/generate/single",
        "/api/export",
        "/api/export/strip",
        "/api/layout/plan",
        "/api/studio/generate",
        "/api/styles/preview",
        "/api/studio/rewrite-preview",
        "/api/service/load-text-model",
        "/api/service/load-image-model",
        "/api/style/recommend",
        "/api/novel/index",
        "/api/character/state/generate",
        "/api/character/states/extract",
        "/api/character/states/generate-all",
        "/api/character/states/fill-missing",
    }
    # Replace API route registration while retaining original typed handlers internally.
    for route in list(app.routes):
        if getattr(route, "path", "") not in paths:
            if getattr(route, "path", "") in (
                "/api/character/state",
                "/api/character/state/preview-details",
            ):
                HANDLERS[route.path] = route.endpoint
            continue
        path, handler = route.path, route.endpoint
        HANDLERS[path] = handler
        TITLE[path] = (handler.__doc__ or path).strip().split("\n")[0]
        app.routes.remove(route)

        def factory(command):
            def submit(payload: dict | None = None):
                project = state.get_project()
                request = dict(payload or {})
                if command == "/api/character/state/generate":
                    from comic_api.state_store import find

                    data = db.get("library:" + (project.book_id or project.id)) or {}
                    asset = find(
                        data.get("characters", {})
                        .get(str(request.get("character_id")), {})
                        .get("states", []),
                        str(request.get("state_id")),
                    )
                    # Same saved revision is deduplicated; a subsequent edit gets
                    # its own follow-up job instead of reusing the old model call.
                    request["state_revision"] = asset.get("edited_at", 0) if asset else 0
                jid = enqueue(command, request, project.id, group_id=project.book_id or project.id)
                return {"job_id": jid, "state": "queued"}

            return submit

        app.add_api_route(path, factory(path), methods=["POST"], status_code=202)

    @app.get("/api/jobs")
    def listing(
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=200),
        status: str = "",
        project_id: str = "",
        q: str = "",
        active_only: bool = False,
    ):
        with LOCK:
            rows = sorted(ITEMS.values(), key=lambda i: i["created"], reverse=True)
            active = [i for i in rows if i["state"] in ("queued", "running", "cancelling")]
            counts = {
                name: sum(i["state"] == name for i in rows)
                for name in (
                    "queued",
                    "running",
                    "cancelling",
                    "done",
                    "partial",
                    "failed",
                    "cancelled",
                )
            }
            if active_only:
                rows = active
            if status:
                rows = [i for i in rows if i["state"] == status]
            if project_id:
                rows = [i for i in rows if i["project_id"] == project_id]
            if q:
                rows = [i for i in rows if q.casefold() in (i["title"] + " " + i["id"]).casefold()]
            total = len(rows)
            pages = max(1, (total + page_size - 1) // page_size)
            page = min(page, pages)
            return {
                "jobs": [
                    payload(i, include_result=False)
                    for i in rows[(page - 1) * page_size : page * page_size]
                ],
                "total": total,
                "page": page,
                "pages": pages,
                "page_size": page_size,
                "active_count": len(active),
                "draining": DRAIN.is_set(),
                "capacities": capacities(),
                "counts": counts,
            }

    @app.get("/api/jobs/{jid}/detail")
    def detail(jid: str):
        with LOCK:
            if jid not in ITEMS:
                raise HTTPException(404, "任务不存在")
            return payload(ITEMS[jid], include_result=False)

    @app.post("/api/jobs/drain")
    def draining(payload: dict):
        if payload.get("enabled", True):
            DRAIN.set()
        else:
            DRAIN.clear()
            WAKE.set()
        return {"draining": DRAIN.is_set(), "running": len(RUNNING)}

    @app.post("/api/jobs/{jid}/delete")
    def delete_record(jid: str):
        with LOCK:
            item = ITEMS.get(jid)
            if not item:
                raise HTTPException(404, "任务不存在")
            if item["state"] not in ("done", "partial", "failed", "cancelled"):
                raise HTTPException(409, "只能删除已结束的任务；请先取消并等待结束")
            db.task_delete(jid)
            ITEMS.pop(jid)
            return {"message": "任务记录已删除，小说与生成资产保留"}

    @app.post("/api/jobs/{jid}/retry", status_code=202)
    def retry(jid: str):
        with LOCK:
            item = ITEMS.get(jid)
            if not item:
                raise HTTPException(404, "任务不存在")
            if item["state"] not in ("partial", "failed", "cancelled"):
                raise HTTPException(409, "只能重试尚未全部完成的任务")
            # Legacy interrupted runs may have cleared the project already.
            if item["path"] == "/api/auto/start" and item.get("started"):
                if item.get("payload", {}).get("reset_generated"):
                    item.setdefault("checkpoints", {})["project_reset"] = True
            item.setdefault("attempts", []).append(
                {
                    "started": item.get("started"),
                    "ended": item.get("ended"),
                    "state": item["state"],
                    "error": item.get("error", ""),
                }
            )
            item.pop("image_progress", None)
            item.update(
                state="queued",
                progress=0.0,
                message="等待重试",
                queued_at=time.time(),
                error="",
                result=None,
                started=None,
                ended=None,
                cancel_requested=False,
                retry_count=int(item.get("retry_count", 0)) + 1,
            )
            persist(item)
            WAKE.set()
            return {"job_id": jid, "message": "任务已重试", "retry_count": item["retry_count"]}

    return paths


def cancel(jid, state):
    with LOCK:
        item = ITEMS.get(jid)
        if not item:
            raise HTTPException(404, "任务不存在")
        if item["state"] not in ("queued", "running", "cancelling"):
            return {"message": "任务已结束"}
        item["cancel_requested"] = True
        if item["state"] == "queued":
            item.update(state="cancelled", ended=time.time(), message="已取消排队")
        else:
            item.update(state="cancelling", message="等待当前模型调用返回后停止")
            batch = SCOPES.get(jid, {}).get("batch")
            if batch:
                batch.cancel()
        persist(item)
        return {"message": item["message"]}


def cancellation_requested():
    jid = CURRENT.get()
    with LOCK:
        return bool(jid and ITEMS.get(jid, {}).get("cancel_requested"))
