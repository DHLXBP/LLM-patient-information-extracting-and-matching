"""规则层使用的数据结构。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List


@dataclass
class RuleDecision:
    """保存一条病例经过 Python 规则后的最终结论。"""

    final_label: str
    final_reason: str
    rule_trace: List[str] = field(default_factory=list)
    missing_items: List[str] = field(default_factory=list)
    conflict_items: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        """把 dataclass 转成字典，便于导出。"""

        return asdict(self)


@dataclass
class RowTiming:
    """保存一条病例各阶段的耗时。"""

    row_duration_seconds: float = 0.0
    llm_duration_seconds: float = 0.0
    parse_duration_seconds: float = 0.0
    rule_duration_seconds: float = 0.0

    def to_dict(self) -> Dict[str, float]:
        """把耗时结构转成普通字典。"""

        return asdict(self)
