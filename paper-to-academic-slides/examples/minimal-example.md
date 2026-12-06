# 最小调用示例（示意，非正式案例结果）

> 本文件全部内容为 `EXAMPLE:` 示意数据，仅用于说明 Skill 的输入、调用方式与输出接口，**不冒充任何正式案例答案**。正式案例由平台提供。

## 1. 输入

`EXAMPLE:` 一个最小化 `case.json`：

```json
{
  "case_id": "example-case-000",
  "task_id": "example-task-ppt",
  "output_contract": {
    "required_artifacts": ["deck.pptx", "evidence-map.json", "result.json"],
    "slide_budget": 8
  },
  "materials": {
    "paper": "environment/reference/paper.pdf",
    "template": "environment/reference/template.pptx"
  }
}
```

`EXAMPLE:` 对应的 `task.md` 一句话：把论文转成 ≤8 页、面向 10 分钟组会的学术汇报，保留页级证据映射。

## 2. 调用方式

`EXAMPLE:` 在评测容器内按 `SKILL.md` 第 3 节执行：

```bash
# 生成 deck
python scripts/build_pptx.py \
  --outline work/outline.json \
  --template environment/reference/template.pptx \
  --inventory work/source-inventory.json \
  --out /app/output/deck.pptx \
  --report work/placement-report.json
# 渲染
bash scripts/render_deck.sh /app/output/deck.pptx /app/output
# 校验
python scripts/verify_deck.py \
  --outline work/outline.json --inventory work/source-inventory.json \
  --budgets assets/layout-budget.json --placement work/placement-report.json \
  --previews /app/output/previews --out work/verification-report.json
```

## 3. 示意输出

`EXAMPLE:` `outline.json` 片段（仅一页）：

```json
{
  "case_id": "example-case-000",
  "slide_budget": 8,
  "narrative": {
    "problem": "EXAMPLE: 现有方法在 X 条件下精度不足",
    "approach": "EXAMPLE: 提出 Y 方法",
    "conclusion": "EXAMPLE: Y 在 X 条件下精度提升 12%"
  },
  "pages": [
    {
      "index": 3,
      "role": "evidence",
      "claim": "EXAMPLE: Y 方法在数据集 A 上精度达到 94.2%",
      "bullets": ["EXAMPLE: 相比基线 +12.0%", "EXAMPLE: 单位: %"],
      "layout": "Title and Content",
      "evidence": [
        {
          "kind": "figure",
          "ref": "Fig. 3",
          "verbatim_anchor": "EXAMPLE: 94.2%",
          "location": "EXAMPLE: p.5, Section 3.2",
          "is_data": true,
          "confidence": "high"
        }
      ],
      "speaker_notes": {
        "transition": "EXAMPLE: 方法页之后，进入关键结果",
        "emphasis": "EXAMPLE: 强调 94.2% 与 +12.0% 的出处",
        "q_and_a": "EXAMPLE: 若被问及样本量，引用 Table 2"
      }
    }
  ]
}
```

`EXAMPLE:` `result.json` 片段：

```json
{
  "case_id": "example-case-000",
  "status": "success",
  "outputs": {
    "deck_pptx": "deck.pptx",
    "deck_pdf": "deck.pdf",
    "previews": ["previews/page-01.png"],
    "evidence_map": "evidence-map.json"
  },
  "summary": { "page_count": 8, "slide_budget": 8, "main_line": "EXAMPLE: problem→approach→evidence→conclusion" },
  "sources": [ { "path": "environment/reference/paper.pdf", "kind": "paper", "role": "primary" } ],
  "uncertainty": [],
  "change_log": [ { "time": "EXAMPLE", "action": "build", "reason": "initial", "artifact": "deck.pptx" } ]
}
```
