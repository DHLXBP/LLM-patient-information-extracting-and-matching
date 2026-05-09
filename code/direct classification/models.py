"""轻量数据模型。

目前 direct classification 不需要 Python 规则对象，
但仍然需要一个统一的耗时容器，方便主流程和输出整理复用。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RowTiming:
    """记录单条病例处理时各阶段的耗时。"""

    row_duration_seconds: float = 0.0
    llm_duration_seconds: float = 0.0
    parse_duration_seconds: float = 0.0
