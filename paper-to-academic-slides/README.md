# paper-to-academic-slides — 使用与方法说明

把一篇论文（PDF）或研究材料转成可编辑、可放映、证据可回溯的学术 PPT。本仓库是参赛提交目录：`SKILL.md` 为 Skill 本体，`scripts/` 为运行必需脚本，`assets/` 为可复用模板与 schema，`examples/` 为最小调用示例。

## 1. 用途与适用条件

**适用**：给定一篇论文（或研究材料）+ 一个可编辑 PPT 模板（master/layout 版式）+ 明确受众/时长/页数上限，需要产出学术汇报 deck。

**不适用**：科研绘图本身的美化、学术写作润色、论文精读结论的生成。本 Skill 只负责"论文内容如何变成可讲、可核验、可编辑的学术 PPT"。

**核心价值**（相对"把段落贴进页面"的基线）：
1. 先建"源清单"再排页面——数字、单位、方法名、结论表述逐字保真；
2. 一页一主张，每页证据可回溯到论文图/表/公式/章节/页码；
3. 页面文字与讲解备注分离生成；
4. 只填模板占位符，保留母版/版式/主题；
5. 真实导出 PDF/PNG 并逐页校验（编号错位、文本溢出、字体缺失）。

## 2. 调用步骤

运行时（评测环境）目录约定：
- 输入：`/input/case.json`、`/input/task.md`；材料与工具见 `environment/resources.yaml`。
- 工作：`/app/work`；输出：`/app/output`。

按 `SKILL.md` 第 3 节顺序执行，命令摘要：

```bash
# 1) 抽取源清单种子（自动检测图/表/公式编号 + 逐页渲染）
python scripts/extract_pdf.py \
  --pdf <paper.pdf> --work /app/work --out /app/work/source-inventory-seed.json
# 基于种子补齐 source-inventory.json、outline.json（结构见 assets/*-schema.json）

# 2) 生成 deck（只填占位符，保留模板）
python scripts/build_pptx.py \
  --outline work/outline.json \
  --template <template.pptx> \
  --inventory work/source-inventory.json \
  --figures work/figs/ \
  --budgets assets/layout-budget.json \
  --out /app/output/deck.pptx \
  --report work/placement-report.json

# 3) 渲染
bash scripts/render_deck.sh /app/output/deck.pptx /app/output

# 4) 校验
python scripts/verify_deck.py \
  --outline work/outline.json \
  --inventory work/source-inventory.json \
  --budgets assets/layout-budget.json \
  --placement work/placement-report.json \
  --previews /app/output/previews \
  --out work/verification-report.json

# 5) 装配 result.json 与 evidence-map.json（补齐 output_contract 字段，诚实推导 status）
python scripts/finalize.py \
  --case-contract work/case-contract.json \
  --outline work/outline.json \
  --inventory work/source-inventory.json \
  --verification work/verification-report.json \
  --outputs-dir /app/output \
  --change-log work/change-log.json \
  --out /app/output/result.json \
  --evidence-map-out /app/output/evidence-map.json
```

## 3. 关键方法

- **主线抽取**：问题(摘要/引言)→做法(方法节)→关键证据(结果节)→结论(讨论/结论)→局限，每条绑定出处；主结论与支撑细节分离。
- **页结构**：一页一主张 + ≤5 个短语级 bullet + 一张图/表；角色序 title→context→problem→approach→evidence×n→result→limitation→conclusion。
- **证据保留**：`ref`(原编号) + `verbatim_anchor`(原文逐字/数值+单位) + `location`(页/节) + `is_data`(区分数据与示意图) + `confidence`。
- **备注**：transition / emphasis / q_and_a 三段，不与页面文字重复。
- **模板适配**：只填母版/版式既有占位符，不覆盖主题；autofit 关闭使溢出可见。
- **渲染校验**：soffice→PDF→pdftoppm→PNG，verify 做编号交叉、文本预算、PNG 出边检查。

## 4. 依赖与版本

- 运行脚本：`python >= 3.9`、`python-pptx`（deck 生成）、`Pillow`（可选，PNG 出边检查）。
- 渲染：`libreoffice`/`soffice`（office-renderer）、`pdftoppm`（pdf-render-tool）、`fc-list`（font-discovery）。
- PDF 抽取：`pdftotext`（pdf-text-tool）、OCR 工具（`ocr-tool`，公式/扫描页用）。

评测环境的实际工具名与路径以 `environment/resources.yaml` 为准；脚本支持用环境变量 `OFFICE_RENDERER`/`PDF_RENDER_TOOL`/`FONT_DISCOVERY` 覆盖。

## 5. 限制与已知边界

- 本 Skill 不做科研绘图美化与结论润色；页面结论是否正确以论文为唯一事实依据。
- 公式为图片、扫描 PDF、无文本层 PDF 依赖 OCR，`confidence` 会降级并标注。
- 内置文本预算是默认值，模板字号更小时可能仍需人工精简。
- 无法渲染（无 office-renderer）时只能交付可编辑 PPTX + 证据映射，result 标 `partial`。

## 6. 自查清单（提交前）

1. `SKILL.md` 有合法 `name`/`description` YAML frontmatter；
2. 全部为 UTF-8 文本文件，无 symlink，数量 ≤50、单文件 ≤500KB、总量 ≤2MB；
3. 示例输出均以 `EXAMPLE:` 标注，无正式案例答案；
4. 脚本可独立运行，路径为相对路径（以 `scripts/`、`assets/` 开头）。

## 7. 维护

版本：0.1.0。改进方向：按具体模板细化文本预算、支持多图版式的自动裁剪、增加公式 OCR 的后校验。
