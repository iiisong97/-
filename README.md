# academic-slide-deck

把一篇论文（PDF/DOCX/Markdown/TeX）加一份 PowerPoint 模板，做成**可编辑、可追溯、带真实渲染预览**的学术汇报幻灯片。

A Skill that turns a paper plus a PowerPoint template into an editable academic deck, with page-level evidence locators, speaker notes, and a real rendered preview.

## 这个仓库是什么

- `SKILL.md` — Skill 主文件：用途、运行契约、调用方式、失败处理、自查清单。
- `scripts/deck.py` — 七个阶段：`inspect → digest → draft → build → render → verify → result`，可单独重跑。
- `scripts/decklib/` — 模板识别与版式打分、PDF 解析、字号拟合、构建、渲染、校验、结果汇总。
- `references/` — 工作流、排版规则、证据映射、渲染、数据结构、故障排查、方法说明。
- `examples/` — 合成样例生成器与自测脚本（数据为示意，不是真实研究结果）。

## 它解决什么

普通做法是把论文句子塞进文本框，再手工调字号。这里做的是：

1. **真正套模板**：在给定 `.pptx` 内部 `add_slide(layout)`，继承母版、版式、主题字体与颜色；版式按占位符签名选择，不用名字猜。
2. **一页一个主张**：标题写结论，方法/局限/结论页用「标签 + 论文原句」限定范围；被用作标题的句子不再重复为要点。
3. **页级证据**：每条要点带 `p.N · 章节` 定位，同时写入 `evidence_map.json` 与形状替代文字。
4. **可编辑 + 可核验**：原生占位符、文本框、图片；导出 PDF 后逐页比对标题文本，检查页数与空白页。
5. **失败可解释**：缺 python-pptx、缺模板、缺图、文本溢出、渲染器缺失，各有明确降级路径并写入 `result.json`。

## 快速开始

```bash
python scripts/deck.py doctor
python scripts/deck.py all \
  --case /input/case.json --input /input \
  --work /app/work --out /app/output
```

单独重跑某一阶段：

```bash
python scripts/deck.py build  --work /app/work --out /app/output
python scripts/deck.py render --work /app/work --out /app/output
python scripts/deck.py verify --work /app/work --out /app/output
python scripts/deck.py result --work /app/work --out /app/output
```

## 自测

```bash
python examples/regression.py      # 合成样例，16 项契约检查
```

样例论文里的数字（92%、4.2 h、p < 0.01 等）是为测试编造的，不能当作研究结论引用。

## 依赖

Python ≥ 3.9、python-pptx、Pillow；Poppler（`pdftotext`、`pdftoppm`）；渲染器为 LibreOffice（优先）或 Windows 上的 PowerPoint COM。`python scripts/deck.py doctor` 会列出本机实际可用的组件。

## 边界

- 章节与图注识别基于启发式规则；双栏 PDF、扫描件可能需要先导出文本。
- 不做 PDF 内嵌图提取，图需由案例提供；缺图时该页退化为图注页并在 `result.json` 记为偏差。
- 技术检查不证明科学结论正确。

## 许可

代码与文档按 MIT 许可提供；`examples/` 中的合成数据仅用于测试。
