# 项目目录索引

当前文件夹已经按实验路线整理为独立项目目录：

- `extraction + Python rules/`：先用 LLM 抽取结构化字段，再用 Python 规则做最终判断。
- `direct classification/`：直接让 LLM 输出最终分类判断。
- `Real world data judgement/`：真实世界数据判断第一版。
- `Real world data judgement_v2/`：真实世界数据判断第二版。
- `Real world data judgement_v3/`：真实世界数据判断第三版。

保留在根目录的内容：

- `data/`：原始共享测试数据，未删除；两个早期项目内也各复制了一份 `data/`，方便独立运行。
- `指南及protocol/`、`文献/`、`研究设计/`：跨项目参考资料。
- `integration tests/`：同时覆盖 `extraction + Python rules` 和 `direct classification` 的集成冒烟测试。
- `code/`、`result/`：原公共目录移动后留下的空壳或缓存残留，未按批量删除处理。

两个早期项目的新结构一致：

```text
<project>/
  code/      # Python 源码和原有代码 README
  data/      # 项目本地测试数据
  result/    # 项目输出结果；legacy/ 存放整理前散落的旧结果
  tests/     # 该项目自己的单元测试
```

