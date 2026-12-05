# rules/ · 项目规则库（角色一致性 / 分镜 / 提示词 / 校验）

> 2026-11 起，**角色预设资产与分镜参考图路由**以 [`角色分镜一致性资料/`](../角色分镜一致性资料/) 为准；
> 本目录的 `08`、`09` 保留为 2026-10 历史方案，旧工程对照用。
>
> 这个目录是本项目**唯一的规则来源**：文档给人看，`data/*.json` 给程序读。
改规则只改这里，不需要改代码；代码里只保留"怎么执行"，不保留"规则内容"。

```
rules/
├── README.md                     ← 你在这里：索引 + 使用说明
├── 00_诊断报告.md                 ← 现状问题、证据、根因、修复清单
├── 01_角色一致性规则.md           ← 身份卡、辨识度、多人同框、升级路线
├── 02_分镜与镜头规则.md           ← 可拍性描述公式、人数政策、台词归属、节奏
├── 03_提示词工程规则.md           ← 拼装顺序、长度预算、正/负向、handraw 风格块、模板、反例
├── 04_校验与返修规则.md           ← 出图前/后门禁、负面条件、分页校验、返修措辞、已知限制
├── 09_主视图与姿态图.md          ← 历史方案（已被 角色分镜一致性资料/02、03 取代）
├── 06_物件格语义.md               ← 物证照/屏幕界面/环境细节 + 肤色自检
├── 07_风格与分镜版式.md           ← handraw-style 画风/主题色/阶调/触发词/版式/工作流
├── 08_角色参考工作流选型.md       ← 历史选型（Qwen 已接；新方案见 角色分镜一致性资料/03）
└── data/                         ← 机器可读（程序运行时加载）
    ├── identity_rules.json        角色身份卡 / 撞车判定 / 差异化词池
    ├── shot_prompt_rules.json     提示词顺序 / 预算 / 模板 / 禁用词
    ├── storyboard_rules.json      描述校验 / 人数政策 / 气泡锚点 / 阈值
    ├── tones_extended.json        扩展阶调 T-17–T-40（与 handraw 16 个合并）
    └── storyboard_layouts.json    漫画版式（SB-*/WB-*）格数/几何/适配度
```

---

## 一、给程序用（运行时会读）

`comic_pipeline/rules.py` 在启动时加载 `data/*.json`，并把内容提供给：

| 规则文件 | 读取方 | 作用 |
| --- | --- | --- |
| `identity_rules.json` | `models.Character.identity_card()`、`pipeline.ensure_character_distinctness()`、`director.validate()` | 生成/校验身份卡，检测角色撞车，追加唯一点缀 |
| `shot_prompt_rules.json` | `prompts.shot_image_prompt()`、`comic_pipeline.castguard` | 决定提示词段落顺序、长度预算、人数/角色/说话人措辞、镜头词表、禁用词替换；人数锁与角色隔离由 `castguard` 执行 |
| `storyboard_rules.json` | `director.normalize()`、`director.validate()`、`bubble.plan_layout()` | 清洗描述、人数政策、气泡锚点与尾巴方向、各类阈值 |
| `storyboard_layouts.json` | `stylelib`、`pagelayout` | 漫画版式目录：每个版式的格数、几何模板、适配度、强项标签 |
| `tones_extended.json` | `stylelib.tone_entries()` | 扩展阶调 T-17–T-40：明暗/反差/氛围/光线/色彩五类，界面可手选 |

- **缺文件不会崩**：`rules.py` 内置同结构缺省值，删掉 JSON 也能跑，只是规则回到默认。
- **改完立即生效**：加载器按文件 mtime 缓存，不需要重启（同一进程内下次读取即生效）。
- **运行期只读**：程序本身不会改写 `rules/`；界面里的「规则与工具」工作台在用户
  主动点击保存时会写回 `rules/`（保存前会自动留一份上次版本备份）。

### 校验规则文件

```powershell
env\Scripts\python.exe -c "from comic_pipeline import rules; print(rules.self_check())"
```

会检查：JSON 能否解析、必需键是否存在、词表是否为空、模板占位符是否完整。

### 把规则应用到已有工程

新流程（一键全流程 / 重新拆解）会自动使用这些规则；**旧工程**需要手动跑一次：

```powershell
env\Scripts\python.exe apply_rules.py <工程id>            # 预览，不写盘
env\Scripts\python.exe apply_rules.py <工程id> --apply    # 写回（自动备份）
```

它会做：导演层整理（描述/站位/气泡/物件格）→ 角色撞车检测与点缀 →
打印自检结果与提示词长度。加 `--rewrite` 才会调用文本模型重写人设，
`--invalidate-images` 会把改过角色的成品图标为待生成。

---

## 二、给人看（写新规则时按这个顺序）

1. **先看 [00_诊断报告.md](00_诊断报告.md)**：知道现在为什么错，避免"再写一条更长的提示词"这种反向操作。
2. **角色相关** → [01_角色一致性规则.md](01_角色一致性规则.md)（H1–H16，含手绘/主视图/姿态总图）
3. **分镜/台词/气泡** → [02_分镜与镜头规则.md](02_分镜与镜头规则.md)（P1–P15，含分页）
4. **提示词措辞** → [03_提示词工程规则.md](03_提示词工程规则.md)（D1–D6 + 模板 + 负向词）
5. **校验与返修** → [04_校验与返修规则.md](04_校验与返修规则.md)（G1–G4，含负面条件/分页）
6. **handraw 画风/阶调/触发词/版式** → [07_风格与分镜版式.md](07_风格与分镜版式.md)（S1–S10）
7. **角色参考工作流选型** → [08_角色参考工作流选型.md](08_角色参考工作流选型.md)（Flux Kontext / FLUX.2 Klein / 8GB）

平台级条漫/页漫规范（画布、转场配比、gutter、悬念位置、R1–R30）在
[../docs/条漫叙事与分镜规则.md](../docs/条漫叙事与分镜规则.md)；本文档不重复。

---

## 三、维护约定

- **一条规则必须可执行**：要么能写成提示词，要么能写成检查项；写不了的一律删掉。
- **规则要带"反例"**：只说"要具体"没用，要给「反例 → 正例」。
- **阈值只放 JSON**：文档里出现的数字必须和 `data/*.json` 一致，改一处要同步另一处。
- **新增角色特征词**：加到 `identity_rules.json` 的 `trait_patterns`，否则撞车检测认不出来。
- **新增禁用词**：加到 `shot_prompt_rules.json` 的 `forbidden.words` 与 `forbidden.replace`。
- **版本**：每个 JSON 都有 `version`；结构性改动（改键名/删键）请升版本并在本文件记录。

### 变更记录

| 日期 | 版本 | 改动 |
| --- | --- | --- |
| 2026-10-20 | 1.0.0 | 首版：诊断报告 + 4 份规则 + 3 份 JSON；落地身份卡、人数政策、气泡锚点、描述可拍性校验 |
| 2026-10-21 | 1.0.1 | 气泡改为**程序单源绘制**（`IMAGE_DRAW_BUBBLES=False`）；提示词只预留干净背景；模型自绘气泡按形状做调和填充 |
| 2026-10-22 | 1.1.0 | 接入 handraw-style：365 画风 + 36 主题色 + SB-*/WB-* 分镜版式；新增 `storyboard_layouts.json`、`comic_pipeline/stylelib.py`、`comic_pipeline/pagelayout.py`；复杂风格工作流（style_ref / style_img2img） |
| 2026-10-23 | 1.3.0 | 角色参考改为主视图 + 姿态总图；删除 LoRA 主路径（归档 archive/lora）；新增自定义骨架/真人姿态转骨架；Pose ControlNet 工作流；01/03/04/07/08 同步 |
| 2026-10-22 | 1.2.1 | 365 个风格新增中文显示名与作者中文名（`data/cache/style_zh.json` + `translate_styles.py`）；风格卡/风格库/下拉框统一中英文双语；新增 08 角色参考工作流选型（Flux Kontext / FLUX.2 Klein / 8GB） |
| 2026-10-22 | 1.2.2 | 风格切换保留阶调/主题色；显式主题色时关闭 ColorTransfer；新增图片清空 API/按钮、重排不自动套旧图、分格画幅从 `page.cells` 计算、逐格实时刷新；风格提示词改为“视觉语言+画风执行”开头；人设生成加画风优先段 |
| 2026-10-22 | 1.2.3 | 内置画风扩到 18 个（非韩漫为主）；阶调扩到 40（T-17–T-40）；触发词改为“家族+该风格 traits+阶调”，365 条唯一；新增 `style_trigger_custom` 防覆盖 |
| 2026-10-31 | 1.4.0 | 内置画风扩到 47 个，按 8 个家族分组（日系/国风与华语/欧美/欧洲/独立与实验/美术媒介/韩漫与条漫）；分析提示词去掉“默认韩漫”，改为按题材推荐；演示模式默认画风改为 `DEFAULT_STYLE` |

---

## 四点五、与 prompts/ 的分工

- `rules/` **管"怎么写"**：角色一致性、分镜、气泡、提示词的硬规则；
- `prompts/` **存"实际发了什么"**：
  - 模板/样例：`export_prompts.py` 从代码渲染到 `prompts/<阶段>/`；
  - 运行期：`comic_pipeline/prompt_trace.py` 把每次调用的 system/user、气泡计划与
    检测结果写到 `data/projects/<工程id>/prompts/<阶段>/`。
- 排查顺序：先看 `prompts/07_bubble` 的 plan/debug，再看 `06_image` 的坐标，
  最后回到 `rules/` 判断是规则没写细还是模型没执行。

---

## 四、和旧配置的关系

- 提示词里的**画风词表、镜头词表、气泡字号/颜色**仍在 `config.py`（它们是"配置"，不是"规则"）。
- 本文档管的是**怎么用这些配置**：顺序、预算、人数、绑定、校验。
- 如果两者冲突，以 `rules/` 为准；`config.py` 里的旧注释会逐步改为指向本目录。

