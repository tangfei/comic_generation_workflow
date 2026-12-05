"""Read safetensors headers only; never deserialize tensors or modify weights."""

import json
import os
import struct
from pathlib import Path


def inspect(filename):
    root = Path(os.environ.get("COMIC_LORA_DIR", "/opt/comic-loras")).resolve()
    path = (root / filename).resolve()
    if not path.is_relative_to(root):
        return {"compatible": False, "message": "权重路径越界"}
    if not root.is_dir():
        return {"compatible": None, "message": "未挂载权重目录，尚未核验文件结构"}
    if not path.is_file():
        return {"compatible": False, "message": "只读权重目录中未找到此文件"}
    try:
        with path.open("rb") as stream:
            length = struct.unpack("<Q", stream.read(8))[0]
            if not 2 <= length <= 16 * 1024 * 1024:
                raise ValueError("文件头长度无效")
            header = json.loads(stream.read(length))
        if not isinstance(header, dict) or not isinstance(header.get("__metadata__", {}), dict):
            raise ValueError("文件头结构无效")
        base = header.get("__metadata__", {}).get("ss_base_model_version", "")
        widths = {
            value["shape"][-1]
            for key, value in header.items()
            if key.endswith(".attn.to_q.lora_A.weight")
            and isinstance(value, dict)
            and value.get("shape")
        }
        if base == "qwen_image" or (widths and widths != {4096}):
            return {
                "compatible": False,
                "message": f"基座结构不匹配（{base or '未知基座'}，注意力输入维度{sorted(widths)}；当前需要Qwen Image 2.1 / 4096维）",
            }
        fused = any(".img_mlp.gate_up.lora_A.weight" in key for key in header)
        if base == "qwen_image_2" or widths == {4096}:
            return {
                "compatible": True,
                "needs_conversion": fused,
                "message": "结构匹配；含融合gate_up，请确认ComfyUI支持或先转换格式"
                if fused
                else "Qwen Image 2.1权重结构匹配",
            }
        return {"compatible": None, "message": "文件头无法确认基座，请核对作者说明后测试"}
    except (OSError, ValueError, TypeError, KeyError, struct.error) as error:
        return {"compatible": False, "message": "无法读取权重文件头：" + str(error)}
