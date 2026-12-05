"""Convert fused Qwen 2.1 gate_up LoRA keys into ComfyUI's two-half format.

适配非融合底座（img_mlp.gate_layer / img_mlp.proj）。
用法: python convert.py source.safetensors output.safetensors
"""

import argparse
from pathlib import Path


def split_weights(weights):
    result = dict(weights)
    count = 0
    suffix = ".img_mlp.gate_up.lora_A.weight"

    for key in list(weights):
        if not key.endswith(suffix):
            continue

        prefix = key[: -len(".lora_A.weight")]
        assert prefix.endswith(".gate_up"), f"Unexpected prefix: {prefix}"

        b_key = prefix + ".lora_B.weight"
        if b_key not in weights:
            raise KeyError(f"Missing paired lora_B for: {key}")

        a, b = weights[key], weights[b_key]

        # 标准 LoRA: a=[rank, in], b=[out, rank]
        if b.shape[0] % 2 != 0:
            raise ValueError(f"lora_B 行数不是偶数，无法均分: {b_key}, shape={tuple(b.shape)}")
        if a.shape[0] != b.shape[1]:
            raise ValueError(
                f"lora_A/lora_B rank 不匹配: {prefix}, "
                f"a={tuple(a.shape)}, b={tuple(b.shape)}"
            )

        base = prefix.removesuffix("gate_up")  # 保留末尾的点，例如 "...img_mlp."
        for name, half in zip(("gate_layer", "proj"), b.chunk(2, dim=0)):
            target = base + name
            result[target + ".lora_A.weight"] = a.clone().contiguous()
            result[target + ".lora_B.weight"] = half.clone().contiguous()
            alpha_key = prefix + ".alpha"
            if alpha_key in weights:
                result[target + ".alpha"] = weights[alpha_key].clone()

        # 移除原来的融合键
        for tail in (".lora_A.weight", ".lora_B.weight", ".alpha"):
            result.pop(prefix + tail, None)
        count += 1

    if not count:
        raise ValueError("未找到任何 img_mlp.gate_up.lora_A.weight，无需转换")
    return result, count


def main():
    from safetensors import safe_open
    from safetensors.torch import load_file, save_file

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    if args.source.resolve() == args.output.resolve() or args.output.exists():
        parser.error("输出必须是新文件；不会覆盖源文件")

    # 读取原 metadata，避免丢失 ss_base_model_version 等信息
    with safe_open(str(args.source), framework="pt") as f:
        orig_meta = f.metadata() or {}

    weights = load_file(str(args.source))
    before = len(weights)
    result, count = split_weights(weights)

    meta = {
        **orig_meta,
        "source": args.source.name,
        "conversion": "gate_up -> gate_layer + proj; exact B row split",
    }
    save_file(result, str(args.output), metadata=meta)
    args.output.chmod(0o644)

    print(f"拆分融合层数: {count}")
    print(f"张量数: {before} -> {len(result)}")
    print(f"已保存: {args.output}")


if __name__ == "__main__":
    main()
