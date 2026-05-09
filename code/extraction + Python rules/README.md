# extraction + Python rules

这个子项目负责传统主路线：

`Excel -> 拼接 patient_text -> LLM 抽取结构化字段 -> Python 规则判定 -> 写出结果 Excel / 日志 / 复核表`

它和 `direct classification` 的最大区别是：

- 这里的 LLM 只负责“抽取信息”
- 这里最终的“符合 / 信息不足 / 不符合”由 Python 规则层给出
- 这里通常更适合做可解释性更强的主实验路线

## 这条路线的核心思想

先把患者原文变成结构化字段，例如：

- 是否有糖尿病病史
- 是否有 UACR≥30 的证据
- 是否有 eGFR<60 且持续超过 3 个月

然后再由 `rules.py` 根据这些字段做最终判断。

所以这条路线比 direct classification 多了一层“规则层”。

## 运行方式

### 方式 1：命令行运行

在项目根目录运行：

```bash
python "code/extraction + Python rules/main.py" --input "data/测试数据集.xlsx"
```

也可以指定输出文件：

```bash
python "code/extraction + Python rules/main.py" --input "data/测试数据集.xlsx" --output "result/extraction + Python rules/outputs/my_output.xlsx"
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

如果你想在 PyCharm 里直接点运行按钮，可以打开 [main.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/main.py)，修改顶部这些变量：

- `USE_PYCHARM_DIRECT_CONFIG = True`
- `PYCHARM_INPUT_EXCEL = r"data/测试数据集.xlsx"`
- `PYCHARM_OUTPUT_EXCEL = r"result/extraction + Python rules/outputs/my_output.xlsx"`
- `PYCHARM_MODEL = "你的模型名"`
- `PYCHARM_BASE_URL = "http://127.0.0.1:1234/v1"`
- `PYCHARM_TIMEOUT = 180`
- `PYCHARM_MAX_TOKENS = 2200`

然后直接在 PyCharm 里点运行即可。

## 项目文件总览

下面是本目录每一个文件的具体作用。

### 入口与总流程

- [main.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/main.py)
  这是整个子项目的总入口。
  负责：
  1. 读取命令行参数或 PyCharm 直接配置
  2. 构建运行配置
  3. 初始化 LLM 客户端
  4. 逐条处理 Excel 病例
  5. 汇总写出 Excel、日志、复核表、评估结果

- [extraction_route.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/extraction_route.py)
  负责“单条病例怎么完成抽取 + 规则判定”。
  它做的事情是：
  1. 拼接 `patient_text`
  2. 选择疾病专用抽取 prompt
  3. 调用 LLM
  4. 解析并规范化抽取结果
  5. 调用规则层
  6. 返回最终输出行

如果你想看一条病例在这条路线里怎么走，先看这个文件。

### 配置与路径

- [config.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/config.py)
  这是整个项目的配置中心。
  它管理：
  - 输入/输出/日志/复核目录
  - 默认模型参数
  - 必需输入列
  - 输出列
  - 疾病名称标准化映射
  - `RuntimeConfig`

如果你想改默认模型、输出目录、列名，优先看这里。

### Prompt 与 LLM 调用

- [prompts.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/prompts.py)
  这里放的是抽取型 prompt，不做最终总体判断。
  包括：
  - 通用抽取 system prompt
  - DKD 抽取 prompt
  - CKD 抽取 prompt
  - CRS 抽取 prompt

如果你想改“模型应该抽哪些字段、怎么抽”，就看这个文件。

- [llm_client.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/llm_client.py)
  这个文件负责真正向 LM Studio 发请求。
  包括：
  - 请求 payload 组织
  - 兼容不同 payload 形式
  - 返回模型文本结果

如果以后要接别的本地模型服务，主要改这里。

### JSON 解析与抽取结果标准化

- [parser.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/parser.py)
  这个文件负责把模型输出的抽取 JSON 变成“规则层可稳定消费”的结构。
  主要工作包括：
  - 提取 JSON 主体
  - 解析 JSON
  - 统一字段状态值
  - 自动补齐缺失字段
  - 保证 DKD / CKD / CRS 抽取结果结构稳定

如果你发现模型有时漏字段、状态值不统一，要先看这里。

### Python 规则层

- [rules.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/rules.py)
  这是这条路线最核心的文件之一。
  它负责：
  - 根据抽取结果做最终判断
  - 生成 `final_label`
  - 生成 `final_reason`
  - 生成 `rule_trace`
  - 统计 `missing_items`
  - 统计 `conflict_items`

如果你想改最终判断逻辑，例如 DKD 到底什么时候算“符合”，主要改这个文件。

- [rule_models.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/rule_models.py)
  这个文件放规则层使用的数据结构，主要有：
  - `RuleDecision`
  - `RowTiming`

也就是说，它不是“业务规则”，而是“规则层的数据容器”。

### 输入拼接与输出整理

- [postprocess.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/postprocess.py)
  这个文件做两类工作：
  1. 把输入行拼接成 `patient_text`
  2. 把抽取结果和规则结果整理成最终 Excel 行

比如：
  - `临床诊断 + 既往史 + 其他字段` 怎么拼
  - `rule_trace` 怎么写回 Excel
  - 出错时怎么写错误行

如果你想改 `patient_text` 或 Excel 输出列，就看这里。

### Excel 读写

- [excel_io.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/excel_io.py)
  负责：
  - 读取输入 Excel
  - 校验必要列
  - 写出结果 Excel

如果程序一开始就因为 Excel 报错，先看这个文件。

### 日志、统计与 GPU 信息

- [logger_utils.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/logger_utils.py)
  负责日志和运行统计输出。
  会生成：
  - 主日志 `run_<run_id>.txt`
  - `summary.txt`
  - `rows.txt`
  - GPU 信息格式化

如果你想改日志文件名、summary 内容、GPU 记录方式，改这里。

### 复核与抽样

- [review_export.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/review_export.py)
  负责生成人工复核文件：
  - `review_sheet.xlsx`
  - `high_risk_cases.xlsx`
  - `error_cases.xlsx`
  - `sampled_cases.xlsx`

如果你想改复核表字段、挑选高风险病例的规则，看这里。

- [sampling.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/sampling.py)
  这个文件很小，专门负责从结果中抽样若干病例。
  单独拆出来是为了让“抽样逻辑”和“复核导出逻辑”分开。

### 评估接口

- [evaluation.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/evaluation.py)
  负责未来的正式评估接口。
  它会自动检查有没有人工标注列：
  - `manual_label`
  - `gold_label`
  - `人工最终判断`

如果存在，就做基础评估；
如果不存在，就跳过但不报错。

### 通用小工具

- [utils.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/utils.py)
  放的是很多模块都会用到的小函数，例如：
  - 把任意值安全转成字符串
  - JSON 序列化
  - 处理字符串列表
  - 查找存在的列名

这些函数看起来小，但很多模块都会依赖。

- [README.md](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/README.md)
  就是你现在正在看的文件。
  用来帮助你快速理解这个子项目的结构和各文件职责。

## 建议阅读顺序

如果你想从头理解这条路线，建议按这个顺序看：

1. [main.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/main.py)
   先看整个项目怎么启动
2. [extraction_route.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/extraction_route.py)
   看单条病例怎么流转
3. [prompts.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/prompts.py)
   看模型抽取任务怎么定义
4. [parser.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/parser.py)
   看抽取结果如何标准化
5. [rules.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/rules.py)
   看最终判断逻辑
6. [postprocess.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/postprocess.py)
   看结果怎么写回 Excel

## 如果你想改某一类东西，应该看哪个文件

- 想改默认路径、默认模型：看 [config.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/config.py)
- 想改 prompt：看 [prompts.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/prompts.py)
- 想改模型接口请求：看 [llm_client.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/llm_client.py)
- 想改抽取 JSON 解析修复逻辑：看 [parser.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/parser.py)
- 想改最终规则判断：看 [rules.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/rules.py)
- 想改 `patient_text` 拼接或结果列：看 [postprocess.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/postprocess.py)
- 想改日志：看 [logger_utils.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/logger_utils.py)
- 想改复核表：看 [review_export.py](/E:/LLM%20patient%20information%20extracting%20and%20matching/code/extraction%20+%20Python%20rules/review_export.py)

## 输出位置

本项目所有输出都会写到：

- `result/extraction + Python rules/outputs/`
- `result/extraction + Python rules/logs/`
- `result/extraction + Python rules/review/`

## 日志文件

日志目录现在统一输出为 `txt`：

- `run_<run_id>.txt`
- `run_<run_id>_summary.txt`
- `run_<run_id>_rows.txt`
- `run_<run_id>_evaluation.txt`

## 当前限制

- 这条路线依赖 LLM 先把字段抽取得足够稳定
- Python 规则虽然更可解释，但维护成本也更高
- 如果指南口径变化，需要同步改 prompt 和规则代码


## 预设 A：文本抽取 + Python 规则判断

适合字段抽取、证据定位、后续程序判定

- 温度：0.1
- Top K：20
- Top P：0.85
- Min P：0
- 重复惩罚：1.05
- 存在惩罚：关
- 最大输出长度：500
- 结构化输出：开
- 上下文溢出：stopAtLimit
- Seed：固定
- 上下文长度：4096 或 8192
- Flash Attention：开
- Max Concurrent Predictions：1
- 投机解码：关