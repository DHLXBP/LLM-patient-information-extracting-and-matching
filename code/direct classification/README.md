# direct classification

这个子项目负责“直接让 LLM 按诊断标准做最终判断”的路线。

它的核心思想是：

`Excel -> 拼接 patient_text -> 选择疾病专用 prompt -> 调用 LLM -> 解析结构化 JSON -> 写出结果 Excel / 日志 / 复核表`

和 `extraction + Python rules` 的区别是：

- 这里不做“先抽取字段，再用 Python 规则判断”
- 这里由 LLM 直接输出 `final_label`
- 这里更适合做 baseline、对照实验、快速预筛

## 这条路线会产出什么

LLM 会直接返回结构化结果，重点字段包括：

- `final_label`
- `final_reason`
- `criteria_review`
- `missing_items`
- `conflict_items`
- `evidence_summary`

如果疾病是 `CRS`，还会额外输出：

- `final_subtype`

## 运行方式

### 方式 1：命令行运行

在项目根目录运行：

```bash
python "code/direct classification/main.py" --input "data/测试数据集.xlsx"
```

如果还想指定输出文件：

```bash
python "code/direct classification/main.py" --input "data/测试数据集.xlsx" --output "result/direct classification/outputs/my_output.xlsx"
```

常用参数：

- `--input`：输入 Excel 路径
- `--output`：输出 Excel 路径
- `--model`：LM Studio 中加载的模型名称
- `--base-url`：LM Studio OpenAI 兼容接口地址
- `--timeout`：单次请求超时时间
- `--max-tokens`：单次生成长度上限
- `--seed`：随机种子

### 方式 2：PyCharm 直接运行

如果你主要在 PyCharm 里点运行按钮，可以直接打开 [main.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/main.py)，修改文件顶部这几项：

- `USE_PYCHARM_DIRECT_CONFIG = True`
- `PYCHARM_INPUT_EXCEL = r"data/测试数据集.xlsx"`
- `PYCHARM_OUTPUT_EXCEL = r"result/direct classification/outputs/my_output.xlsx"`
- `PYCHARM_MODEL = "你的模型名"`
- `PYCHARM_BASE_URL = "http://127.0.0.1:1234/v1"`
- `PYCHARM_TIMEOUT = 180`
- `PYCHARM_MAX_TOKENS = 2600`

改完以后，直接点击 PyCharm 的运行按钮即可。

如果你以后经常换输入文件、输出文件、模型名，那么这种方式会比每次改命令行参数更方便。

## 项目文件总览

下面是本目录每一个文件的具体作用。

### 入口与总流程

- [main.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/main.py)
  这是整个子项目的主入口。
  负责：
  1. 读取命令行参数或 PyCharm 直接配置
  2. 构建运行配置 `RuntimeConfig`
  3. 初始化 LLM 客户端
  4. 循环处理整张 Excel
  5. 写出 Excel、日志、复核表、评估结果

- [direct_classification_route.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/direct_classification_route.py)
  负责“单条病例怎么跑完 direct classification 流程”。
  也就是：
  1. 构建 `patient_text`
  2. 选择疾病专用 prompt
  3. 调用 LLM
  4. 解析 JSON
  5. 规范化结果
  6. 返回成功或错误输出行

如果以后你想看“单个病例到底是怎么走的”，优先看这个文件。

### 配置与路径

- [config.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/config.py)
  这个文件统一管理项目配置。
  包括：
  - 数据目录、结果目录、日志目录、复核目录
  - 默认模型参数
  - 输入必需列
  - 输出列
  - 疾病名称标准化映射
  - `RuntimeConfig` 这个运行配置对象

如果你想改默认输出目录、默认模型、默认列名，先看这里。

### Prompt 与 LLM 调用

- [prompts.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/prompts.py)
  这个文件负责所有 direct classification 的提示词。
  包括：
  - 通用 system prompt
  - DKD 专用 direct classification prompt
  - CKD 专用 direct classification prompt
  - CRS 专用 direct classification prompt
  - 根据疾病返回 prompt bundle 的函数

如果你想改模型的判定口径、补充提示词约束、优化输出 JSON 结构，就改这个文件。

- [llm_client.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/llm_client.py)
  这个文件负责真正向 LM Studio 发请求。
  它做的事包括：
  - 组织 OpenAI 兼容格式的请求
  - 尝试不同 payload 兼容方式
  - 返回模型文本结果

如果以后模型接口有变化，或者你要兼容别的本地服务，主要改这个文件。

### JSON 解析与结果标准化

- [parser.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/parser.py)
  这个文件负责把模型输出变成“程序稳定可用”的结果。
  它会做几件关键工作：
  - 去掉 ```json 代码块外壳
  - 从模型输出中尽量提取 JSON 主体
  - 解析 JSON
  - 统一 `final_label`
  - 补齐 `criteria_review`
  - 处理 CRS 的 `final_subtype`
  - 自动生成 `evidence_summary`

如果模型明明输出了内容，但程序报“JSON 不合法”，要优先看这个文件。

### 输入拼接与输出整理

- [postprocess.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/postprocess.py)
  这个文件主要做两类事情：
  1. 把输入行拼成 `patient_text`
  2. 把处理结果整理成最终 Excel 行

比如：
  - `临床诊断 + 既往史 + 年龄/现病史/...` 如何拼接
  - 输出 Excel 里有哪些列
  - `criteria_review`、`missing_items`、`conflict_items` 怎么落盘

如果你想改 `patient_text` 拼接规则，或者改输出列，主要看这里。

### Excel 读写

- [excel_io.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/excel_io.py)
  负责：
  - 读取输入 Excel
  - 检查必要列是否存在
  - 写出结果 Excel

如果程序一开始就报“缺少列”或者“Excel 无法写出”，看这个文件。

### 日志、统计与 GPU 信息

- [logger_utils.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/logger_utils.py)
  负责日志和运行统计输出。
  它会：
  - 创建主日志 `run_<run_id>.txt`
  - 写 summary.txt
  - 写 rows.txt
  - 采集并格式化 GPU 信息

如果你想改日志格式、日志文件名、summary 内容，主要看这里。

### 复核与抽样

- [review_export.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/review_export.py)
  负责生成人工复核文件：
  - `review_sheet.xlsx`
  - `high_risk_cases.xlsx`
  - `error_cases.xlsx`
  - `sampled_cases.xlsx`

如果你想调整复核表保留哪些列、哪些病例算高风险，就改这里。

- [sampling.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/sampling.py)
  一个很小的辅助文件，专门负责“从结果里抽样若干病例”。
  之所以单独放一个文件，是为了让抽样逻辑和复核导出逻辑解耦。

### 评估接口

- [evaluation.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/evaluation.py)
  负责未来的正式评估接口。
  它会自动检查结果表里有没有：
  - `manual_label`
  - `gold_label`
  - `人工最终判断`

如果有，就做基础评估；
如果没有，就跳过评估但不报错。

### 通用小工具

- [utils.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/utils.py)
  这里放的是一些通用小函数，例如：
  - 把任意值安全转成字符串
  - 把列表安全转成字符串列表
  - JSON 序列化
  - 找到第一个存在的列名

这些函数本身不复杂，但很多模块都会复用。

- [models.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/models.py)
  这个文件目前比较小，主要放轻量数据结构。
  现在主要是：
  - `RowTiming`

它用来记录每条病例的耗时，比如：
  - 整行耗时
  - LLM 耗时
  - JSON 解析耗时

- [README.md](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/README.md)
  就是你现在正在看的文件。
  它的作用是帮助你快速理解这个子项目的结构、运行方式和各文件职责。

## 建议阅读顺序

如果你是初学者，建议按这个顺序看：

1. [main.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/main.py)
   先看整个项目怎么启动
2. [direct_classification_route.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/direct_classification_route.py)
   看单条病例怎么流转
3. [prompts.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/prompts.py)
   看模型到底被要求做什么
4. [parser.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/parser.py)
   看模型输出怎么被程序接住
5. [postprocess.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/postprocess.py)
   看结果怎么写回 Excel

## 如果你想改某一类东西，应该看哪个文件

- 想改默认路径、默认模型：看 [config.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/config.py)
- 想改 prompt：看 [prompts.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/prompts.py)
- 想改模型接口请求：看 [llm_client.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/llm_client.py)
- 想改 JSON 解析修复逻辑：看 [parser.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/parser.py)
- 想改 `patient_text` 拼接：看 [postprocess.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/postprocess.py)
- 想改日志输出：看 [logger_utils.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/logger_utils.py)
- 想改复核表：看 [review_export.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/direct%20classification/review_export.py)

## 输出位置

本项目所有输出都会写到：

- `result/direct classification/outputs/`
- `result/direct classification/logs/`
- `result/direct classification/review/`

## 日志文件

日志目录现在统一输出为 `txt`：

- `run_<run_id>.txt`
- `run_<run_id>_summary.txt`
- `run_<run_id>_rows.txt`
- `run_<run_id>_evaluation.txt`

## 当前限制

- 这条路线更依赖 prompt 质量和模型稳定性
- 可解释性通常弱于 `extraction + Python rules`
- 如果模型没有严格遵守 JSON 结构，解析器会尽量修复，但仍可能出现单条报错

## 预设 B：直接判定“符合/信息不足/不符合”

适合 end-to-end 分类，但必须输出逐条审查结果

- 温度：0
- Top K：20
- Top P：0.8
- Min P：0
- 重复惩罚：1.03
- 存在惩罚：关
- 最大输出长度：300
- 结构化输出：开
- 上下文溢出：stopAtLimit
- Seed：固定
- 上下文长度：4096 或 8192
- Flash Attention：开
- Max Concurrent Predictions：1
- 投机解码：关