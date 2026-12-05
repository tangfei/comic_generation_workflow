"""Apply an ordered Qwen LoRA stack to ComfyUI API graphs."""

import copy
import math


def inject(graph, selected=None, purpose="generation"):
    from comic_api import lora_store

    is_qwen = any(node.get("class_type") == "TextEncodeQwenImage21" for node in graph.values())
    if not is_qwen and selected is None:
        return graph
    choices = lora_store.resolve(purpose) if selected is None else selected
    if not choices:
        return graph
    if any(str(key).startswith("comic_lora_") for key in graph):
        return graph
    result = copy.deepcopy(graph)
    qwen = any(node.get("class_type") == "TextEncodeQwenImage21" for node in result.values())
    if not qwen:
        raise ValueError("已选择Qwen LoRA，但当前工作流不是Qwen Image 2.1")
    models = [
        key
        for key, node in result.items()
        if node.get("class_type") in ("UNETLoader", "UnetLoaderGGUF", "UnetLoaderGGUFAdvanced")
    ]
    if len(models) != 1:
        raise ValueError("LoRA叠加需要一个明确的Qwen模型加载节点")
    source = str(models[0])
    previous = source
    nodes = {}
    filenames = set()
    for index, row in enumerate(choices):
        name = lora_store.filename(row["filename"])
        strength = float(row.get("strength", 1))
        if name in filenames or not math.isfinite(strength) or not -2 <= strength <= 2:
            raise ValueError("LoRA重复或强度无效")
        filenames.add(name)
        if strength == 0:
            continue
        key = f"comic_lora_{index}"
        nodes[key] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"model": [previous, 0], "lora_name": name, "strength_model": strength},
        }
        previous = key
    if previous == source:
        return graph

    def replace(value):
        if isinstance(value, list):
            if value == [source, 0]:
                return [previous, 0]
            return [replace(v) for v in value]
        if isinstance(value, dict):
            return {key: replace(v) for key, v in value.items()}
        return value

    for node in result.values():
        node["inputs"] = replace(node.get("inputs", {}))
    result.update(nodes)
    return result
