# 姿势库

角色状态编辑器（新建和编辑）、章节镜头详情、分镜编辑和独立创作支持“从姿势库选择”和“AI推荐姿势”。搜索名称、分类和机位，预览后选择一个姿势，只填写当前要求；可继续补充，再手动点击生成细节，系统统一整理整组内容，不向旧动作追加第二套姿势。确认保存后再生成图片。推荐只在导入目录中选择有效编号，没有合适姿势时保持草稿。图库白模只供动作预览，当前接入为文字构图建议，不将白模作为人物身份图，也不声称具有ControlNet动作锁定效果。

数据源：[anhao/ai-pose-gallery-zh](https://github.com/anhao/ai-pose-gallery-zh)，固定版本8b6243fb8d5329f4ed12efa1b1f1137908d49c92，导入365个标准单人姿势。原图和元数据保存在运行数据卷，不放入核心代码仓库；预览按需缓存。

Spark手动导入：

```bash
cd ~/projects/comic_generation_workflow
python3 scripts/tools/import_pose_gallery.py --output data/pose_gallery
```

自定义COMIC_RUNTIME时应将输出目录改为实际运行数据卷的data/pose_gallery。无需安装上游React页面或替换现有ComfyUI。

[上游许可](https://github.com/anhao/ai-pose-gallery-zh/blob/main/LICENSE)的MIT仅覆盖代码；图片和原始数据另有限制，不允许商用。导入器保留LICENSE.upstream.txt和来源版本，不将第三方图片重新打包到代码仓库；商业使用须另行取得素材授权。

角色状态的姿势入口位于弹窗顶部。多人镜头先选择目标角色，再重新整理整组镜头草稿；独立创作的新姿势会替换已有姿势参考行，不连续追加多套动作。选择姿势仅修改草稿，保存或提交生成后才生效。

手动选姿势及AI推荐返回结果均不会自动调用细节规划。角色状态、章节镜头和分镜编辑中，用户确认要求后才点击生成细节；独立创作仅填写补充要求，提交前不调用生图。
