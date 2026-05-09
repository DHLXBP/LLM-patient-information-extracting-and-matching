# Real World Data Judgement v3

这个目录用于承载真实世界数据纳排判断 v3 流程。

v3 的核心变化是：LLM 不再只是按字段组做辅助抽取，而是逐条读取知识库中的 `criterion_code`，结合患者原文给出条款级判断；Python 负责结构校验、确定性校正、组级逻辑和最终纳排汇总。

当前内容包括：

- `code/`
  执行代码。入口为 `code/main.py`。
- `knowledge_base/v1/protocol_metadata.json`
  协议版本元数据。
- `knowledge_base/v1/criterion_groups.json`
  条款组与组级逻辑。
- `knowledge_base/v1/criteria.json`
  拆分后的原子条款清单，可逐条检索和判定。
- `knowledge_base/v1/reference_tables.json`
  文档中提到但当前未完整提取的表格参照项。
- `knowledge_base/v1/patient_evidence_view.json`
  统一患者证据视图字段定义。
- `excel_to_patient_evidence_view_mapping.md`
  Excel 数据如何整理并映射到统一患者证据视图。
- `judgment_strategy.md`
  真实世界数据如何与知识库结合进行判断的设计说明。

默认运行示例：

```powershell
python "E:\LLM patient information extracting and matching\Real world data judgement_v3\code\main.py" --max-rows 2
```

已知限制：

- `docx` 的段落文本没有带出表格，当前表格内容已通过单独读取文档表格后补录到知识库。
- 若后续原始 protocol 版本更新，需要同步更新 `reference_tables.json` 和相关条款。

知识库设计原则：

- 可检索：每条标准有唯一 `criterion_code`。
- 可版本化：当前版本存于 `knowledge_base/v1/`。
- 可逐条判定：v3 会把每条标准单独注入 LLM，并要求输出 `match / not_match / unknown / conflict`。
- 可解释：每条标准都可回填证据、理由、状态。
