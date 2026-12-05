"""Local optional catalog adapter; original pose pictures are not identity inputs."""

import json
import math
import re
from pathlib import Path

import requests
from fastapi import HTTPException, Query
from fastapi.responses import FileResponse
from PIL import Image

from comic_pipeline import settings

REVISION = "8b6243fb8d5329f4ed12efa1b1f1137908d49c92"
SOURCE = "https://raw.githubusercontent.com/anhao/ai-pose-gallery-zh/" + REVISION + "/"


def root():
    return Path(settings.DATA_DIR) / "pose_gallery"


def catalog():
    path = root() / "catalog.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []


def install(app, state):
    @app.get("/api/pose-gallery")
    def listing(
        q: str = "",
        category: str = "",
        page: int = Query(1, ge=1),
        page_size: int = Query(12, ge=1, le=48),
    ):
        all_rows = catalog()
        rows = [
            r
            for r in all_rows
            if (not category or r["category"] == category)
            and all(
                t in (r["name"] + r["category"] + r["angle"] + r["id"]).lower()
                for t in q.lower().split()
            )
        ]
        pages = max(1, math.ceil(len(rows) / page_size))
        page = min(page, pages)
        return {
            "items": rows[(page - 1) * page_size : page * page_size],
            "total": len(rows),
            "pages": pages,
            "page": page,
            "categories": sorted({r["category"] for r in all_rows}),
            "source": "anhao/ai-pose-gallery-zh",
            "revision": REVISION,
            "mode": "text_reference",
            "available": bool(all_rows),
        }

    @app.get("/api/pose-gallery/{pose_id}/image")
    def preview(pose_id: str):
        row = next((r for r in catalog() if r["id"] == pose_id), None)
        if not row or not re.fullmatch(r"full_single_[A-Za-z0-9_]+", pose_id):
            raise HTTPException(404, "姿势不存在")
        target = root() / "thumbnails" / (pose_id + ".png")
        if not target.is_file():
            response = requests.get(SOURCE + "thumbs/" + pose_id + ".jpg", timeout=25)
            if not response.ok or len(response.content) > 4 * 1024 * 1024:
                raise HTTPException(502, "姿势预览暂不可用，文字选择仍可使用")
            import io

            try:
                image = Image.open(io.BytesIO(response.content))
                if image.width * image.height > 16_000_000:
                    raise ValueError("图片过大")
                target.parent.mkdir(parents=True, exist_ok=True)
                image.convert("RGB").save(target, "PNG")
            except (OSError, ValueError) as error:
                raise HTTPException(502, "姿势预览格式无效") from error
        return FileResponse(target, headers={"Cache-Control": "private, max-age=86400"})

    @app.post("/api/pose-gallery/recommend")
    def recommend(payload: dict):
        text = str(payload.get("text", "")).strip()[:3000]
        rows = catalog()
        if not rows:
            raise HTTPException(400, "姿势库尚未导入")
        if not text:
            raise HTTPException(400, "请先描述当前场景或动作")
        terms = {text[i : i + 2] for i in range(max(0, len(text) - 1))}
        ranked = sorted(
            rows,
            key=lambda r: sum(t in r["name"] + r["category"] + r["angle"] for t in terms),
            reverse=True,
        )
        candidates = ranked[:50]
        result = state.pipeline().text.chat_json(
            [
                {
                    "role": "system",
                    "content": "根据用户场景选择一个最匹配的单人姿势。核心动作与机位必须相符，不选多个姿势叠加；没有合适候选则pose_id为空。只返回JSON：pose_id:字符串,reason:字符串。姿势库仅提供动作建议，不能改变人物身份、衣服或场景。",
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "场景": text,
                            "候选": [
                                {"id": r["id"], "name": r["name"], "angle": r["angle"]}
                                for r in candidates
                            ],
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            expect="object",
            json_mode=True,
            max_tokens=300,
        )
        selected = (
            next((r for r in candidates if r["id"] == result.get("pose_id")), None)
            if isinstance(result, dict)
            else None
        )
        return {
            "pose": selected,
            "message": str(result.get("reason", "未找到适合的姿势"))[:300]
            if isinstance(result, dict)
            else "未找到适合的姿势",
        }
