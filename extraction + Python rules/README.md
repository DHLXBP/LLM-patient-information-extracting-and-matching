# extraction + Python rules

这是“LLM 抽取 + Python 规则判断”项目。

目录说明：

- `code/`：项目源码，入口是 `code/main.py`。
- `data/`：项目本地测试数据。
- `result/`：运行结果、日志、复核表；`result/legacy/` 保存整理前散落在根目录 `result/` 下的旧结果。
- `tests/`：该项目的单元测试。

常用运行方式：

```bash
python "extraction + Python rules/code/main.py" --input "data/test_data_30.xlsx"
```

在代码内部，相对路径会按本项目根目录解析，因此上面的 `data/...` 会指向 `extraction + Python rules/data/...`。

