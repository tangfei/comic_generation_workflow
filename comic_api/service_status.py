"""Small cached, read-only service probes for the sidebar."""

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from comic_pipeline import settings

LOCK = threading.Lock()
CACHE = {}


def probe(force=False):
    signature = (
        settings.TEXT_API_BASE,
        settings.TEXT_MODEL,
        settings.COMFY_API_HOST,
        settings.IMAGE_FAMILY,
        os.environ.get("QWEN_IMAGE_MODEL", ""),
    )
    with LOCK:
        if (
            not force
            and CACHE.get("signature") == signature
            and time.monotonic() - CACHE.get("time", 0) < 15
        ):
            return CACHE["value"]

        def text():
            try:
                key = settings.text_api_key()
                response = requests.get(
                    settings.TEXT_API_BASE.rstrip("/") + "/models",
                    headers={"Authorization": "Bearer " + key} if key else {},
                    timeout=3,
                )
                data = response.json().get("data", []) if response.ok else []
                ready = response.ok and settings.TEXT_MODEL in [
                    str(row.get("id", "")) for row in data if isinstance(row, dict)
                ]
                return {
                    "ok": bool(ready),
                    "name": settings.TEXT_MODEL,
                    "message": "可用" if ready else "模型未就绪" if response.ok else "服务不可用",
                }
            except Exception:
                return {"ok": False, "name": settings.TEXT_MODEL, "message": "不可用"}

        def image():
            name = (
                os.environ.get("QWEN_IMAGE_MODEL", "qwen-image-2.1-UC-Q4_K_M.gguf")
                if settings.IMAGE_FAMILY == "qwen"
                else "Z-Image（工作流模型）"
            )
            if settings.IMAGE_FAMILY != "qwen":
                try:
                    from comic_pipeline.imageclient import ImageClient

                    files = ImageClient().template(for_reference=False).models
                    name = files.get("unet_name") or files.get("ckpt_name") or name
                except Exception:
                    pass
            try:
                key = settings.api_key()
                response = requests.get(
                    settings.COMFY_API_HOST.rstrip("/") + "/system_stats",
                    headers={"Authorization": "Bearer " + key} if key else {},
                    timeout=3,
                )
                ok = response.ok
            except Exception:
                ok = False
            return {
                "ok": ok,
                "name": name,
                "family": settings.IMAGE_FAMILY,
                "message": "服务可用" if ok else "服务不可用",
            }

        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = pool.submit(text), pool.submit(image)
            value = {"text": a.result(), "image": b.result(), "checked_at": time.time()}
        CACHE.update(signature=signature, time=time.monotonic(), value=value)
        return value
