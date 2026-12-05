# 第三方资源

风格资源来自 [yang0/handraw-style](https://github.com/yang0/handraw-style)，作者 yang0，固定提交 `12f4e489b4e4d425c62d601921e815b9d0f45b23`。上游当前数据含372种编号风格。

数据、双语说明、示例图与原许可证保存在 `assets/style-library`；未纳入上游可执行脚本和依赖。许可证为 MIT License (with Attribution Requirement)，原文见 `assets/style-library/LICENSE`。来源与文件哈希见 `SOURCE.json`，维护时使用 `uv run python scripts/vendor-style-library.py` 更新该固定快照，更新版本须同时修改脚本中的提交号。Docker直接包含该快照，运行时不依赖GitHub或子模块。

本地画风库自动追加尚未存在的编号项，用户已有修改、启停、参考图和精致游戏CG默认画风优先保留；修改不会写回上游快照。独立创作同时使用统一画风目录、主题色和适用版式。
