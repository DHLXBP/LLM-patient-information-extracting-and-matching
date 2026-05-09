"""评估模块。

这个模块的目标不是做复杂统计，
而是提供一个稳定的“未来可接人工标注评估”的接口。
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Optional

import pandas as pd

from config import EVALUATION_LABEL_COLUMNS
from utils import coerce_text, first_present_column


VALID_FINAL_LABELS = {"符合", "信息不足", "不符合"}


def _normalize_label(value: Any) -> str:
    """把标签文本规整成统一格式。"""

    text = coerce_text(value)
    return text if text in VALID_FINAL_LABELS else text


def detect_reference_label_column(dataframe: pd.DataFrame) -> Optional[str]:
    """自动寻找人工标注列。"""

    return first_present_column(dataframe.columns, EVALUATION_LABEL_COLUMNS)


def evaluate_predictions(dataframe: pd.DataFrame, prediction_column: str = "final_label") -> Dict[str, Any]:
    """在存在人工标注列时计算基础准确率与混淆信息。"""

    label_column = detect_reference_label_column(dataframe)
    if label_column is None:
        return {
            "status": "skipped",
            "message": "未检测到人工标注列，跳过正式评估",
            "label_column": None,
            "evaluated_rows": 0,
        }

    working_dataframe = dataframe.copy()
    working_dataframe["_pred"] = working_dataframe[prediction_column].map(_normalize_label)
    working_dataframe["_gold"] = working_dataframe[label_column].map(_normalize_label)
    working_dataframe = working_dataframe[(working_dataframe["_pred"] != "") & (working_dataframe["_gold"] != "")]

    if working_dataframe.empty:
        return {
            "status": "skipped",
            "message": "检测到人工标注列，但没有可用于评估的非空标签对",
            "label_column": label_column,
            "evaluated_rows": 0,
        }

    matches = (working_dataframe["_pred"] == working_dataframe["_gold"]).sum()
    total = len(working_dataframe)

    confusion_counter: Counter[tuple[str, str]] = Counter(zip(working_dataframe["_gold"], working_dataframe["_pred"]))
    confusion_matrix = [
        {"gold_label": gold, "pred_label": pred, "count": count}
        for (gold, pred), count in sorted(confusion_counter.items())
    ]

    return {
        "status": "completed",
        "message": "已完成正式评估",
        "label_column": label_column,
        "evaluated_rows": total,
        "accuracy": round(matches / total, 4),
        "confusion_matrix": confusion_matrix,
    }
