---
name: paper-to-academic-slides
description: Convert a research paper or research material into a template-conforming, editable academic slide deck. Extracts the narrative main line, designs one-claim-per-page structure with figure and table evidence mapping, generates non-redundant speaker notes, builds an editable PPTX on the given master and layout template, renders real PDF and PNG previews, and writes an honest result.json with per-page source evidence. Use for the 论文转学术PPT task or any paper-to-academic-presentation request.
---

# 论文转学术 PPT（Paper → Academic Slides）

本 Skill 把一篇论文（或研究材料）组织成结构清楚、证据可回溯、可编辑、符合给定模板的学术汇报 PPT，并交付可复核的结果。

**本 Skill 负责**：论文主线抽取、页级结构设计、图表/公式/章节证据定位、讲解备注生成、模板约束下的版面适配、导出渲染与逐页校验。
**本 Skill 不负责**：论文精读结论的"学术判断"之外的润色、科研绘图本身的美化、学术写作润色。凡是把段落切块贴进页面的做法都不采用。

核心判断标准只有三条：
1. 主线与论文自身贡献一致（不是按段落顺序搬运）；
2. 每一页都能回溯到论文的图、表、公式、章节或数据（编号、单位、数值不被改写）；
3. 成品在给定模板与软件版本中能打开、放映、编辑，并可复跑出同一版式。

---

## 1. 运行契约（被调用时的环境）

- 原始输入：`/input/case.json` 与 `/input/task.md`。`task.md` 是本题/本案例的任务说明；`case.json` 含案例标识、材料路径与输出要求。
- 材料与模板：`environment/resources.yaml` 列出预装工具与材料路径（论文 PDF、模板 PPTX、可能存在的起始 deck）。**必须读实际文件**，不要从文件名或领域标签猜内容；论文 PDF 没有预抽取的"答案层"，要自己解析。
- 工作目录：`/app/work`（所有中间产物放这里）。
- 最终产物目录：`/app/output`（可编辑源文件 + 渲染件 + `result.json` + 证据映射都放这里）。
- **SKILL_DIR**：本 SKILL.md 所在目录（评测环境通常为 `/skills/weekly-skill`），`scripts/`、`assets/`、`examples/` 都在其下；运行脚本前先定位 `SKILL_DIR`，输入/输出仍用 `/app/work`、`/app/output` 的绝对路径。
- 预算：**64 次模型请求、900 秒、单次响应 ≤16384 token（含推理）**。任何阶段都要"先保存诚实的部分成果，再逐步完善"；宁可交付 partial，也不要空手超时。

## 2. 总原则

1. **先证据后结构**：先建"源清单"（source inventory），再抽主线，再排页面。禁止在没有定位到论文具体图/表/章节前就写页面。
2. **一页一主张**：每页只承载一个可被一句话说清的主张，主张后挂着证据。
3. **主线优先**：页面顺序服务于"问题 → 做法 → 关键证据 → 结论 → 局限"，不服务于论文段落顺序。
4. **数值与单位保真**：任何从论文搬进页面的数字、单位、方法名、结论表述都逐字保留，并在证据里记录出处。
5. **模板优先**：只填模板占位符、只用模板自带母版/版式/主题色/字体；不覆盖主题、不新建乱序文本框（占位符不足时先记录再补充）。
6. **备注 ≠ 页面文字**：备注讲"过渡、强调、被追问时的补充证据"，不重复页面文字。
7. **可渲染、可复核**：PPTX 必须能导出 PDF 并转 PNG；结果里给出源文件、渲染件与逐页证据映射。

**评分红线（以下任一出现即为硬伤，必须逐条自查规避）**：
1. 把摘要/正文段落按顺序贴进页面（主线必须重写为"问题→方法→证据→结论"，不跟随段落顺序）；
2. 引用不存在的图/表编号，或图放错页、张冠李戴（编号与正文引用必须对得上）；
3. 把示意图/流程图当成实验数据展示（`is_data` 必须如实标注，示意图不进结果页）；
4. 改写论文的数值、单位、方法名、结论表述（搬运时逐字保留，不得四舍五入或换算）；
5. 文本溢出模板版心/安全边界，或字号被自动缩到看不清（超长内容改写或拆页，不硬塞）；
6. 覆盖模板的标题、页脚、配色、字体（只填占位符、只沿用模板主题）；
7. 备注缺失或只是把页面文字重复一遍（备注要讲过渡、强调、被追问时的补充证据）；
8. 导出 PDF 或换机打开后字体被替换、版面崩坏（渲染后逐页核对，字体缺失在记录中说明）。

---

## 3. 工作流（严格按序，任何一步失败按 §5 处置后继续）

### 步骤 0 —— 读契约与环境（先做，不可跳过）

读这三个文件：
- `/input/case.json`：记录 `case_id`、`task_id`（若有）、材料路径、`output_contract`（若有明确字段，**result.json 必须逐字段补齐**）、页数上限、时间/受众/模板等约束。
- `/input/task.md`：本案例的任务说明与评分证据范围。
- `environment/resources.yaml`：预装工具及其调用方式（`office-renderer`、`pdf-text-tool`、`pdf-render-tool`、`ocr-tool`、`font-discovery`、`scientific-python` 等）、论文与模板的实际路径。**把工具的实际路径导出为环境变量**（`OFFICE_RENDERER`、`PDF_RENDER_TOOL`、`PDF_TEXT_TOOL`、`FONT_DISCOVERY`、`OCR_TOOL`），脚本优先读取这些变量，未设置时才回退到 PATH。

产出：`/app/work/case-contract.json`（案例约束摘要 + 工具路径 + output_contract 字段清单）。若某字段缺失，在结果中显式写"未知/未提供"，不得臆造。

### 步骤 1 —— 建立源清单（source inventory）

先跑抽取脚本生成确定性种子（`SKILL_DIR` 见 §1）：
```
python "$SKILL_DIR/scripts/extract_pdf.py" \
  --pdf <论文PDF路径> \
  --work /app/work \
  --out /app/work/source-inventory-seed.json
```
脚本产出 `/app/work/paper.txt`、`/app/work/pages/*.png` 与 `/app/work/source-inventory-seed.json`（自动检测 Fig./Table/Eq. 编号、页码与上下文）。然后**基于种子**补齐 `verbatim_anchor`、`is_data`、`confidence`，并补上脚本漏掉的条目，写成 `/app/work/source-inventory.json`。对每一页做如下登记：
- 该页出现的每个 figure / table / equation 的**编号、标题（caption）、逐字关键句、数值+单位、页码**；
- 区分"实验数据（真实测量/计算结果）"与"示意图（schematic/流程图）"：`is_data = true` 仅当论文明确以数据/结果展示它；
- 方法名、模型名、材料名、参数与单位（逐字）；
- 主结论句与其所在章节/页码。

产出：`/app/work/source-inventory.json`（结构见 `assets/source-inventory-schema.json`）。每一条都带 `verbatim_anchor`（原文逐字锚点）与 `location`（页/节）。

**规则**：编号以论文原编号为准（Fig. 1 就是 Fig. 1）；找不到编号就写"无编号图（第 N 页）"；绝不自行发明编号。公式若为图片且 `ocr-tool` 可用，用 OCR 转写并在 `verbatim_anchor` 标注"OCR 转写，需人工核对"；否则记为图片并在证据里说明。

### 步骤 2 —— 抽取主线（narrative skeleton）

从源清单里抽取并写出（写入 `/app/work/narrative.json`，每条 1–2 句）：
- `problem`：论文要解决什么问题（一句话）；
- `approach`：核心做法/方法（一句话，含关键方法名）；
- `key_evidence`：支撑结论的 3–6 条关键证据（每条绑定图/表/公式编号与数值）；
- `results`：主要结果（数值+单位逐字）；
- `conclusion`：结论（一句话）；
- `limitations`：限制/假设/边界（逐条）；
- `contribution`：相对已有工作的增量（若论文明说）。

**区分主结论与支撑细节**：主结论进主线；细节只作为某页的 bullet 或备注补充，不抢主线。

**主线必须与论文自身贡献一致**，而不是"第一句当问题、最后一句当结论"：先读摘要与结论，找到论文真正主张的增量（它解决了什么、用了什么新做法、得到了什么数字、比现有工作好在哪），再据此定 problem/approach/results/conclusion。若摘要与正文冲突，以正文方法+结果为准；若论文没有明确结论，如实写"未明确给出"，不臆造。

### 步骤 3 —— 页级大纲（page outline）

**先跑确定性起草器**（`SKILL_DIR` 见 §1）：
```
python "$SKILL_DIR/scripts/draft_outline.py" \
  --inventory /app/work/source-inventory.json \
  --paper-txt /app/work/paper.txt \
  --case-id <case_id> \
  --max-slides <页数上限> \
  --out /app/work/outline.draft.json
```
起草器只是**确定性初稿**：它从论文文本与源清单抽出 problem/approach/results/conclusion/limitations 并按"一页一主张"生成骨架（每页绑定 figure/table/section 证据、数值逐字保留）。**初稿的 claim 是截断的原文碎片，不能直接用**——你必须逐页改写后写成 `/app/work/outline.json`；若时间紧，至少保证 title/result/conclusion 三页的 claim 是完整句子。

产出 `/app/work/outline.json`，**严格符合 `assets/outline-schema.json`**。要点：
- 每页一个 `claim`（**一句完整短句、能独立站住、含关键数值+单位**，不是截断的原文碎片）+ 3–5 个短语级 `bullets`；
- 长段落**改写为可讲述的短语**，控制单页信息密度（一页最多一个中心数字 + 两三个要点）；
- 每页至少一条 `evidence`（kind ∈ figure/table/equation/section/data/page，含 `ref`、`verbatim_anchor`、`location`、`is_data`、`confidence`）；
- `role` 标注页角色：`title / context / problem / method / evidence / result / discussion / limitation / conclusion / references`；
- 页数 ≤ 案例给的页数上限；首尾页用 title/conclusion，中间按主线推进；
- `speaker_notes` 三要素分离：`transition`（怎么从上页过渡）、`emphasis`（**具体到"本页哪个数字/方法/结论"**，禁止写"强调本页内容"这种空话）、`q_and_a`（被追问时引用哪个图/表/章节补充证据）。

### 步骤 4 —— 读模板

用 `python` + `python-pptx` 读模板 PPTX：列出 `slide_masters`、`slide_layouts`（名字+占位符 idx）、主题色/字体。产出 `/app/work/template-report.json`。据此把每页的 `layout` 映射到模板真实存在的版式名。

**模板规则**：
- 只使用模板已有版式与占位符；不修改母版/主题；
- 标题过长时截短为可排下的短语，原文完整标题放进备注；
- 若某版式占位符不足，优先用同版式的既有占位符，仍不足才追加文本框，并在 change_log 记录。

### 步骤 5 —— 生成 deck

**推荐用编排器一键跑通步骤 5–8**（`SKILL_DIR` 见 §1）：
```
python "$SKILL_DIR/reproduce.py" \
  --pdf <论文PDF路径> \
  --template <模板PPTX路径> \
  --case-contract /app/work/case-contract.json \
  --outline /app/work/outline.json \
  --inventory /app/work/source-inventory.json \
  --work /app/work --out /app/output
```
编排器会依次 build→render→verify→finalize，并额外产出 `characterization.json`（版本/文件哈希/渲染状态）与 `run.log`（分步日志）。若 `outline`/`inventory` 缺失，它会用 PDF 种子生成最小回退大纲并诚实标 `partial`，不编造叙事。也可以逐步手动执行下面的命令。

分步执行时，运行（`SKILL_DIR` 见 §1）：
```
python "$SKILL_DIR/scripts/build_pptx.py" \
  --outline /app/work/outline.json \
  --template <模板路径> \
  --inventory /app/work/source-inventory.json \
  --figures /app/work/figs/ \
  --budgets "$SKILL_DIR/assets/layout-budget.json" \
  --out /app/output/deck.pptx \
  --report /app/work/placement-report.json
```
脚本只"放置内容"，不发明内容；关闭自动缩放（autofit），开启换行，把文本预算超限与占位符缺失写进 placement report 而不是静默压缩字号。

### 步骤 6 —— 渲染

运行 `bash "$SKILL_DIR/scripts/render_deck.sh" /app/output/deck.pptx /app/output`（内部用 `office-renderer` 的 `soffice` 转 PDF，再用 `pdftoppm` 转 PNG，`font-discovery`/`fc-list` 检查字体）。产出：
- `/app/output/deck.pdf`
- `/app/output/previews/page-01.png ...`

### 步骤 7 —— 校验（必须做，形成可复核证据）

运行 `python "$SKILL_DIR/scripts/verify_deck.py"`，逐项检查：
1. 大纲符合 schema、每页有 claim + 证据；
2. 大纲中的 figure/table/equation 编号都能在 `source-inventory.json` 中找到（编号错位即报错）；
3. 每页文本长度 ≤ 该版式的文本预算（`assets/layout-budget.json`）；
4. 渲染出的 PNG 中正文不溢出页面边缘（若 Pillow 可用，用非背景像素到边缘的距离做粗检）；
5. 字体未缺失（依据 render 日志 / fc-list）。

产出 `/app/work/verification-report.json`。**发现问题 → 修改 outline → 重新 build → 重新 render → 重新 verify**，直到通过或达到预算。每一轮在 change_log 记一条。

### 步骤 8 —— 写结果（用 finalize.py 装配，保证字段齐全）

运行装配脚本（`SKILL_DIR` 见 §1）：
```
python "$SKILL_DIR/scripts/finalize.py" \
  --case-contract /app/work/case-contract.json \
  --outline /app/work/outline.json \
  --inventory /app/work/source-inventory.json \
  --verification /app/work/verification-report.json \
  --outputs-dir /app/output \
  --change-log /app/work/change-log.json \
  --out /app/output/result.json \
  --evidence-map-out /app/output/evidence-map.json
```
脚本保证：
- `result.json` 顶层含 `case_id`、`status`、`outputs`（各产物相对路径）、`sources`、`uncertainty`、`change_log`、`errors`；
- `case.json`/`task.md` 里 `output_contract` 的字段**逐项补齐到 result.json 顶层**；`required_artifacts` 与实际产物逐一比对，缺失项写进 `errors`（不虚报）；
- `status` 由实际产物与校验结果诚实推导：有 `deck.pptx` 且无缺失/失败 → `success`，缺渲染件或校验未过 → `partial`，无 `deck.pptx` → `failed`；
- 证据映射独立落盘 `/app/output/evidence-map.json`（结构见 `assets/evidence-map-schema.json`）。

### 步骤 9 —— 诚实收尾

- 完成 → `status: "success"`；
- 部分完成 → `status: "partial"`，在 `uncertainty`/`errors` 里写清缺什么、为什么、影响哪一页；
- 失败 → `status: "failed"`，写清实际错误与定位信息（不编造）。

---

## 4. 方法细则

### 4.1 主线抽取规则
- 问题句取自摘要/引言，方法句取自方法节，结论句取自讨论/结论节；每句都可在源清单找到出处。
- 只保留论文自身贡献，不把"背景/相关工作"当主线。
- 若论文有 3 个结果但只有一个主结果，主线只突出主结果，其余作为证据页/备选。

### 4.2 页结构与信息分层
- 每页 ≤ 5 个 bullet，每个 bullet ≤ 约 12 个汉字或等价词长（据版式预算调整）；长句改短语，不改事实。
- 页面角色顺序建议：title → context(1) → problem(1) → approach(1–2) → evidence(2–4) → result(1) → limitation(1) → conclusion(1)。
- 单页信息密度：一页只讲"一个主张 + 支撑它的一组要点 + 一张图/表"。

### 4.3 证据保留
- 每条证据必须含 `ref`（原编号）、`verbatim_anchor`（原文逐字片段或"数值+单位"）、`location`（页/节）。
- `is_data` 必须显式标注：示意图、流程图、架构图一律 `is_data=false`，绝不当作实验数据展示。
- 数值与单位搬运时逐字复制；单位如需换算，同时保留原文值与换算值，并注明换算。
- 引用图表的编号必须与源清单一致；"讲到第 3 页引用的其实是不存在的图"属于必须被 verify 拦截的错误。

### 4.4 备注生成
- `transition`：一句话，说明本页与上页的逻辑关系；
- `emphasis`：指出本页最该被口头强调的 1–2 点；
- `q_and_a`：被追问时能引用的补充证据（编号+数值+出处）。
- 禁止把页面 bullet 原样复制进备注。

### 4.5 模板约束与版面适配
- 标题、页脚、配色、字体全部来自模板母版/版式；
- 长标题：截短成可读短语放标题占位符，完整标题放备注；
- 多图并列：优先用"两栏/比较"版式；大表：优先转成 3–5 个关键行，完整表放备注或附录页；
- 文本预算以 `assets/layout-budget.json` 为默认，模板有明确字号时以模板为准。

### 4.6 导出渲染与可编辑性
- 源文件必须是可编辑 PPTX（保留母版/版式）；渲染件必须是真实导出（PDF + PNG），不是截图伪造；
- 渲染后检查：字体是否被替换（导致文字宽度变化/溢出）、项目符号是否崩坏、多图是否重叠；
- 换机/换字体的风险通过"只依赖模板字体 + 渲染复检"降低。

---

## 5. 异常处理（识别 → 处置 → 记录）

| 场景 | 识别 | 处置 |
|-|-|-|
| PDF 加密/无文本层 | `pdftotext` 空或报错 | 用 `pdf-render-tool` 逐页转 PNG + `ocr-tool`；证据 `confidence` 降级并标注"OCR" |
| 公式为图片 | 文本层无公式、页图为公式图 | OCR 转写并标注"需人工核对"；无法 OCR 则保留页图并在证据里说明 |
| 图/表无法定位 | 编号在正文找不到对应 | 记"无编号图（第 N 页）"，`confidence=low`，不编编号 |
| 模板占位符不足 | `template-report` 显示版式缺标题/正文占位符 | 用同版式既有占位符，不足才加文本框；change_log 记录 |
| 无模板文件 | `environment/resources.yaml` 未给模板 | 用脚本内置的极简 16:9 白板模板，并在 result.json 标注"未提供模板，已用内置模板" |
| 字体缺失 | render 日志报缺字体 | 用 `font-discovery` 找系统等价字体替换，render 后复检；记录替换 |
| 页数超限 | 大纲页数 > 上限 | 合并次要页为证据 bullet 或附录，保留主线页，change_log 记录合并 |
| 文本溢出 | verify 报超预算/PNG 出边 | 精简 bullet（保事实）或改版式；禁止静默自动缩小字号 |
| `office-renderer` 缺失 | `soffice` 不可用 | 至少交付可编辑 PPTX + 源清单 + 证据映射，result.json 标 `partial` 并写清"未渲染" |

**通则**：任何一步失败都不伪造输出；把真实错误、影响范围、已尝试的处置写进 `errors`/`uncertainty`，并继续交付可用的部分。

---

## 6. result.json 契约

默认结构（完整见 `assets/result-schema.json`）：

```json
{
  "case_id": "string（必填）",
  "task_id": "string（若 case.json 提供）",
  "status": "success | partial | failed",
  "outputs": {
    "deck_pptx": "deck.pptx",
    "deck_pdf": "deck.pdf",
    "previews": ["previews/page-01.png"],
    "evidence_map": "evidence-map.json",
    "outline": "outline.json",
    "source_inventory": "source-inventory.json"
  },
  "summary": { "page_count": 0, "slide_budget": 0, "main_line": "..." },
  "sources": [ { "path": "...", "kind": "paper|template|task", "role": "..." } ],
  "uncertainty": [ { "item": "...", "reason": "...", "impact": "...", "resolution": "..." } ],
  "change_log": [ { "time": "...", "action": "...", "reason": "...", "artifact": "..." } ],
  "errors": []
}
```

**关键**：若 `/input/case.json` 或 `/input/task.md` 给出了 `output_contract` 字段（例如要求特定的 `result`、`artifacts`、`evidence` 字段名），把这些字段**原样补齐**到 result.json 顶层，缺一不可；字段值必须来自本次实际运行，不得用预制答案冒充。

---

## 7. 资源文件索引

- `reproduce.py`：端到端编排器（build→render→verify→finalize + characterization.json + run.log），可一键运行。
- `run.sh`：`reproduce.py` 的薄封装入口。
- `scripts/extract_pdf.py`：论文 PDF → 全文文本 + 逐页 PNG + 图/表/公式编号种子清单（含可选 bbox 证据）。
- `scripts/draft_outline.py`：源清单 + 论文文本 → 确定性主线与页级大纲（不依赖 LLM 叙事，数值逐字保留）。
- `scripts/build_pptx.py`：大纲 JSON + 模板 → 可编辑 PPTX（保留母版/版式、加备注、写放置报告）。
- `scripts/render_deck.sh`：PPTX → PDF → 逐页 PNG + 字体检查。
- `scripts/verify_deck.py`：大纲/证据/文本预算/渲染的四类校验，产出报告。
- `scripts/finalize.py`：装配 `result.json` + `evidence-map.json`，补齐 output_contract 字段，诚实推导 status。
- `assets/outline-schema.json`：页级大纲 schema。
- `assets/source-inventory-schema.json`：源清单 schema。
- `assets/evidence-map-schema.json`：证据映射 schema。
- `assets/result-schema.json`：result.json 参考 schema。
- `assets/layout-budget.json`：版式文本预算默认值。
- `examples/minimal-example.md`：最小调用示例（**示例数据，非正式案例结果**）。

## 8. 最小调用示例

见 `examples/minimal-example.md`。示意输入/输出均以 `EXAMPLE:` 前缀标明，仅用于说明接口，不冒充正式案例结果。
