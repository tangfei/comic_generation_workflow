"""Local administrator login with revocable opaque sessions."""

import hashlib
import os
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select
from starlette.concurrency import run_in_threadpool

from comic_api import database as db

HASHER = PasswordHasher()
ATTEMPTS = defaultdict(deque)
COOKIE = "comic_session"
TTL = 12 * 3600


def bootstrap():
    from comic_pipeline import settings

    with db.session() as s:
        if s.scalar(select(db.User).limit(1)):
            return
        password = os.environ.get("COMIC_ADMIN_PASSWORD") or secrets.token_urlsafe(20)
        name = os.environ.get("COMIC_ADMIN_USER", "admin")
        # Create privately before committing account; never print credentials.
        target = Path(settings.DATA_DIR) / "admin-initial-password.txt"
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"username: {name}\npassword: {password}\n")
        s.add(db.User(name=name, password=HASHER.hash(password)))


def identity(request):
    token = request.cookies.get(COOKIE, "")
    if not token:
        return None
    with db.session() as s:
        row = s.get(db.LoginSession, hashlib.sha256(token.encode()).hexdigest())
        return row.username if row and row.expires > time.time() else None


def install(app, queue_busy, queued_paths):
    @app.middleware("http")
    async def guard(request, call_next):
        path = request.url.path
        if path.startswith("/api/") and path not in ("/api/auth/login", "/api/health"):
            if not await run_in_threadpool(identity, request):
                return JSONResponse({"detail": "请先登录"}, status_code=401)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and urlsplit(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "跨站请求被拒绝"}, status_code=403)
            allowed = (
                (path.startswith("/api/project/") and path.endswith("/settings"))
                or path in queued_paths
                or path.startswith(("/api/jobs", "/api/job/", "/api/auth/"))
                or path
                in (
                    "/api/project/load",
                    "/api/project/new",
                    "/api/project/delete",
                    "/api/system/generation",
                    "/api/system/models",
                    "/api/styles",
                    "/api/styles/reference",
                    "/api/book/open",
                    "/api/book/chapter/delete",
                    "/api/studio/delete",
                    "/api/character/state/delete",
                    "/api/export/delete",
                    "/api/loras/save",
                    "/api/loras/profiles",
                    "/api/loras/delete",
                    "/api/character/state",
                    "/api/character/state/preview-details",
                    "/api/pose-gallery/recommend",
                    "/api/shot/preview-details",
                    "/api/book/chapter/shot/preview-details",
                    "/api/book/chapter/open",
                    "/api/generate/pause",
                    "/api/generate/resume",
                    "/api/generate/cancel",
                )
            )
            if queue_busy() and path.startswith("/api/") and not allowed:
                return JSONResponse(
                    {"detail": "工作台有待执行任务，请完成或取消后再修改项目"}, status_code=409
                )
        return await call_next(request)

    @app.post("/api/auth/login")
    def login(payload: dict, request: Request, response: Response):
        key = request.client.host if request.client else "local"
        attempts = ATTEMPTS[key]
        now = time.time()
        while attempts and attempts[0] < now - 300:
            attempts.popleft()
        if len(attempts) >= 10:
            raise HTTPException(429, "尝试次数过多，请五分钟后重试")
        attempts.append(now)
        name = str(payload.get("username", ""))[:80]
        password = str(payload.get("password", ""))[:1024]
        with db.session() as s:
            user = s.get(db.User, name)
            try:
                HASHER.verify(user.password if user else HASHER.hash("invalid"), password)
                if not user:
                    raise HTTPException(401, "用户名或密码错误")
            except VerificationError as exc:
                raise HTTPException(401, "用户名或密码错误") from exc
            token = secrets.token_urlsafe(32)
            s.execute(delete(db.LoginSession).where(db.LoginSession.expires < now))
            s.add(
                db.LoginSession(
                    digest=hashlib.sha256(token.encode()).hexdigest(),
                    username=name,
                    expires=now + TTL,
                )
            )
        response.set_cookie(
            COOKIE,
            token,
            max_age=TTL,
            httponly=True,
            samesite="strict",
            secure=os.environ.get("COMIC_COOKIE_SECURE", "false").lower() == "true",
        )
        return {"username": name}

    @app.get("/api/auth/me")
    def me(request: Request):
        return {"username": identity(request)}

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response):
        token = request.cookies.get(COOKIE, "")
        with db.session() as s:
            row = s.get(db.LoginSession, hashlib.sha256(token.encode()).hexdigest())
            if row:
                s.delete(row)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.post("/api/auth/password")
    def change(payload: dict, request: Request):
        password = str(payload.get("password", ""))
        if not 12 <= len(password) <= 1024:
            raise HTTPException(400, "新密码须为12至1024字符")
        with db.session() as s:
            user = s.get(db.User, identity(request))
            try:
                HASHER.verify(user.password, str(payload.get("current_password", "")))
            except VerificationError as exc:
                raise HTTPException(400, "当前密码错误") from exc
            user.password = HASHER.hash(password)
            s.execute(delete(db.LoginSession).where(db.LoginSession.username == user.name))
        return {"ok": True}
