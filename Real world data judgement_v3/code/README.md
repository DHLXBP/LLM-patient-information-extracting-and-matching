# Real World Data Judgement Code

这套代码用于把 `示例数据2.xlsx` 跑通为：

- Excel 原始数据
- LLM 结合知识库逐条做 `criterion_code` 级判断
- Python 确定性校正、组级逻辑和最终纳排汇总
- 最终纳排结果输出
- 进度日志、断点续跑、失败重试、运行耗时统计

默认模型：

- `gemma-4-e4b-it`

默认输入：

- `..\示例数据2.xlsx`

命令示例：

```powershell
python "E:\LLM patient information extracting and matching\Real world data judgement_v3\code\main.py" --max-rows 2
```

整表运行：

```powershell
python "E:\LLM patient information extracting and matching\Real world data judgement_v3\code\main.py"
```

失败后断点续跑：

```powershell
python "E:\LLM patient information extracting and matching\Real world data judgement_v3\code\main.py" --run-id 20260426_030000 --resume
```

输出：

- `..\result\run_<run_id>\rwd_judgement_<run_id>.xlsx`
- `..\result\run_<run_id>\rwd_judgement_<run_id>.json`
- `..\result\run_<run_id>\rwd_judgement_<run_id>_checkpoint.jsonl`
- `..\result\run_<run_id>\rwd_judgement_<run_id>.log`
- `..\result\run_<run_id>\rwd_judgement_<run_id>_summary.json`
