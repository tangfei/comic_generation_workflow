"""Optional ComfyUI websocket progress; image generation survives unavailable WS."""

import json
import threading
import time
import uuid


class ImageProgress:
    def __init__(self, host, timeout=600):
        self.client_id = uuid.uuid4().hex
        self.stop_event = threading.Event()
        self.socket = None
        import os

        self.deadline = (
            time.time() + timeout + float(os.environ.get("COMFY_QUEUE_WAIT_TIMEOUT", "86400"))
        )
        from comic_api import task_queue

        self.jid = task_queue.CURRENT.get()
        if not self.jid:
            return
        try:
            from websockets.sync.client import connect

            url = host.replace("https://", "wss://").replace("http://", "ws://")
            self.socket = connect(
                url + "/ws?clientId=" + self.client_id, open_timeout=3, close_timeout=1
            )
            threading.Thread(target=self.listen, daemon=True, name="comfy-progress").start()
        except Exception:
            self.socket = None

    def listen(self):
        from comic_api import task_queue

        while not self.stop_event.is_set() and time.time() < self.deadline:
            try:
                raw = self.socket.recv(timeout=1)
                if not isinstance(raw, str):
                    continue
                value = json.loads(raw)
                kind, data = value.get("type"), value.get("data", {})
                if kind not in ("progress", "executing", "execution_start", "execution_error"):
                    continue
                with task_queue.LOCK:
                    item = task_queue.ITEMS.get(self.jid)
                    if not item or item["state"] not in ("running", "cancelling"):
                        break
                    info = merge_progress_event(item.get("image_progress", {}), kind, data)
                    if info is None:
                        continue
                    item["image_progress"] = info
                    task_queue.persist(item)
            except TimeoutError:
                continue
            except Exception:
                break
        self.close()

    def close(self):
        self.stop_event.set()
        if self.socket:
            try:
                self.socket.close()
            except Exception:
                pass


def merge_progress_event(previous, kind, data):
    prompt_id = data.get("prompt_id")
    if not prompt_id:
        return None
    same_prompt = previous.get("prompt_id") == prompt_id
    if same_prompt and previous.get("stage") in ("finalizing", "error"):
        return None
    info = {**(previous if same_prompt else {}), "prompt_id": prompt_id, "queued": False}
    if kind == "progress":
        step, total = data.get("value"), data.get("max")
        if type(step) is not int or type(total) is not int or total <= 0:
            return None
        step = max(0, min(step, total))
        info.update(
            stage="sampling", message="采样中", node=data.get("node"), step=step, total=total
        )
        if step == total:
            info.update(stage="decoding", message="采样完成，正在处理图片")
    elif kind == "execution_error":
        info.update(
            stage="error", message=str(data.get("exception_message", "图像工作流失败"))[:500]
        )
    elif info.get("stage") not in ("sampling", "decoding"):
        info.update(stage="executing", message="正在准备图像节点")
    return info
