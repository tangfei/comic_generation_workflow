# 本轮清理记录

> 历史记录。当前使用与部署说明见[文档索引](README.md)。

## 依赖与目录

- 删除 requirements.txt、requirements-dev.txt，Ruff 迁入 pyproject.toml 的 dev 依赖组，更新 uv.lock。
- OpenCV 使用 opencv-contrib-python 单一提供者。
- third_party 的许可副本迁至 docs/licenses，保留 LICENSE、NOTICE 和扩展许可。
- 根目录 tools 撤销，可保留诊断工具归 scripts/diagnostics，并同步界面资源索引。
- 移除特定旧小说封面的多轮脚本、硬编码章节提取工具、旧镜像推送脚本和历史试验报告。删除前已保存 Git 历史备份，可通过历史提交恢复。
- 当前说明归档到 docs/，根 README 作为唯一文档入口。

## 代码

- 使用 Ruff 统一 Python 格式、导入顺序与未使用导入；第三方扩展保持原样。
- 删除被后续同名方法覆盖的旧 generate_character_top_view 实现，保留实际生效版本。
- 清理未使用赋值，保留有潜在副作用的函数调用。
- CG 提示词统一为可配置来源，避免客户端和配置文件出现多份不同默认值。
- DOCX 读取拆为可复用函数，CLI 使用明确输入与输出参数，导入时不再读取固定小说。

## 范围

未删除用户的小说、照片、角色图、工程记录、模型权重和 Spark 持久化输出。`rules/`、`prompts/`、`comfyui_workflows/` 和内置骨架资源属于运行流程及其配套资料，继续保留。

本轮最初清理或迁移的旧文件路径数量：94。验证结果在提交说明中记录；这不是对每个生成质量问题都已修复的承诺。
