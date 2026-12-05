"""Convert fused Qwen 2.1 gate_up LoRA keys into ComfyUI's two-half format.

Run with ComfyUI Python (torch + safetensors). Original weights stay untouched.
"""

import argparse
from pathlib import Path


def split_weights(weights):
    result = dict(weights)
    count = 0
    for key in list(weights):
        suffix = ".img_mlp.gate_up.lora_A.weight"
        if not key.endswith(suffix):
            continue
        prefix = key[: -len(".lora_A.weight")]
        b_key = prefix + ".lora_B.weight"
        a, b = weights[key], weights[b_key]
        if b.shape[0] % 2 or a.shape[0] != b.shape[1]:
            raise ValueError("Unexpected fused LoRA dimensions: " + prefix)
        for name, half in zip(("gate_layer", "proj"), b.chunk(2, dim=0), strict=True):
            target = prefix.removesuffix("gate_up") + name
            result[target + ".lora_A.weight"] = a.clone().contiguous()
            result[target + ".lora_B.weight"] = half.clone().contiguous()
            if prefix + ".alpha" in weights:
                result[target + ".alpha"] = weights[prefix + ".alpha"].clone()
        for tail in (".lora_A.weight", ".lora_B.weight", ".alpha"):
            result.pop(prefix + tail, None)
        count += 1
    if not count:
        raise ValueError("No fused gate_up LoRA keys found; no conversion needed")
    return result, count


def main():
    from safetensors.torch import load_file, save_file

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve() or args.output.exists():
        parser.error("Output must be a new file; source is never overwritten")
    result, count = split_weights(load_file(str(args.source)))
    save_file(
        result,
        str(args.output),
        metadata={
            "source": args.source.name,
            "conversion": "gate_up to gate_layer+proj; exact B row split",
        },
    )
    # Public model weights must be readable by the unprivileged app container.
    args.output.chmod(0o644)
    print(f"Converted {count} fused layers: {args.output}")


if __name__ == "__main__":
    main()
