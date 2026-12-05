"""Wait for one ComfyUI prompt without interfering with other clients."""

import os
import time

import requests


def wait_for_prompt(session, host, prompt_id, execution_timeout, headers=None, interval=1.5):
    from comic_api import task_queue

    submitted = time.monotonic()
    began = None
    last_report = 0.0
    queue_limit = float(os.environ.get("COMFY_QUEUE_WAIT_TIMEOUT", "86400"))
    failures = 0
    missing_since = None
    missing_limit = max(5.0, float(os.environ.get("COMFY_MISSING_PROMPT_TIMEOUT", "30")))
    while True:
        now = time.monotonic()
        try:
            response = session.get(
                host.rstrip("/") + "/history/" + prompt_id, headers=headers or {}, timeout=30
            )
            response.raise_for_status()
            entry = response.json().get(prompt_id)
            if entry:
                if task_queue.cancellation_requested():
                    raise task_queue.Cancelled("已取消当前图像任务")
                if entry.get("status", {}).get("status_str") == "success":
                    publish_prompt_progress(
                        prompt_id,
                        {
                            "stage": "finalizing",
                            "queued": False,
                            "message": "图像执行完成，正在读取结果",
                        },
                    )
                return entry
            response = session.get(host.rstrip("/") + "/queue", headers=headers or {}, timeout=15)
            response.raise_for_status()
            queue = response.json()
            pending = [str(row[1]) for row in queue.get("queue_pending", []) if len(row) > 1]
            running = [str(row[1]) for row in queue.get("queue_running", []) if len(row) > 1]
            failures = 0
        except requests.RequestException:
            if task_queue.cancellation_requested():
                raise task_queue.Cancelled("已取消；ComfyUI连接中断，未中断其他客户端任务")
            failures += 1
            if failures >= 10:
                raise
            time.sleep(interval)
            continue
        queued = prompt_id in pending
        if not queued and prompt_id not in running:
            if task_queue.cancellation_requested():
                raise task_queue.Cancelled("已取消；本次请求已不在ComfyUI队列中")
            if missing_since is None:
                missing_since = now
            elif now - missing_since >= missing_limit:
                raise RuntimeError(
                    f"ComfyUI请求已从队列及历史中消失 [{prompt_id}]，可能服务重启或请求被清除；请重试"
                )
        else:
            missing_since = None
        if queued:
            if task_queue.cancellation_requested():
                session.post(
                    host.rstrip("/") + "/queue",
                    json={"delete": [prompt_id]},
                    headers=headers or {},
                    timeout=10,
                )
                raise task_queue.Cancelled("已取消等待中的图像任务")
            if now - submitted > queue_limit:
                session.post(
                    host.rstrip("/") + "/queue",
                    json={"delete": [prompt_id]},
                    headers=headers or {},
                    timeout=10,
                )
                raise TimeoutError("ComfyUI排队等待超过配置上限，已移除本次请求")
            message = f"等待ComfyUI队列 · 前方 {len(running) + pending.index(prompt_id)} 个任务"
        else:
            if began is None:
                began = now
            if now - began > execution_timeout:
                raise TimeoutError(
                    f"ComfyUI图像执行超过{execution_timeout:g}秒 [{prompt_id}]；未中断其他客户端任务"
                )
            message = (
                "ComfyUI正在执行图像任务" if prompt_id in running else "等待ComfyUI返回本次结果"
            )
        if now - last_report > 4:
            publish_prompt_progress(prompt_id, {"queued": queued, "message": message})
            last_report = now
        time.sleep(interval)


def publish_prompt_progress(prompt_id, updates):
    from comic_api import task_queue

    with task_queue.LOCK:
        item = task_queue.ITEMS.get(task_queue.CURRENT.get())
        if not item or item["state"] not in ("running", "cancelling"):
            return
        previous = item.get("image_progress", {})
        current = previous if previous.get("prompt_id") == prompt_id else {}
        updates = dict(updates)
        if current.get("stage") and not updates.get("queued") and "stage" not in updates:
            updates.pop("message", None)
        item["image_progress"] = {**current, **updates, "prompt_id": prompt_id}
        task_queue.persist(item)
