"""人工复核导出模块。"""

from __future__ import annotations

from pathlib import Path
from typing import Dict

import pandas as pd

from config import REVIEW_EXPORT_COLUMNS
from sampling import sample_cases


def _build_review_sheet(dataframe: pd.DataFrame) -> pd.DataFrame:
    """把结果表整理成人工复核表。"""

    review_dataframe = dataframe.copy()
    review_dataframe["manual_label"] = ""
    review_dataframe["manual_reason"] = ""
    review_dataframe["manual_evidence"] = ""
    review_dataframe["review_status"] = "未审核"
    review_dataframe["reviewer"] = ""
    review_dataframe["review_time"] = ""

    for column in REVIEW_EXPORT_COLUMNS:
        if column not in review_dataframe.columns:
            review_dataframe[column] = ""

    return review_dataframe[REVIEW_EXPORT_COLUMNS].copy()


def export_review_files(dataframe: pd.DataFrame, review_dir: Path, run_id: str, sample_size: int = 20) -> Dict[str, Path]:
    """导出 review_sheet / high_risk / error / sampled 四类文件。"""

    run_review_dir = review_dir / run_id
    run_review_dir.mkdir(parents=True, exist_ok=True)

    review_sheet = _build_review_sheet(dataframe)

    high_risk_mask = (
        (dataframe.get("status", "") == "error")
        | (dataframe.get("final_label", "") == "信息不足")
        | (dataframe.get("missing_items", "").astype(str).str.strip() != "")
        | (dataframe.get("conflict_items", "").astype(str).str.strip() != "")
    )

    high_risk_cases = _build_review_sheet(dataframe[high_risk_mask].copy())
    error_cases = _build_review_sheet(dataframe[dataframe.get("status", "") == "error"].copy())
    sampled_cases = _build_review_sheet(sample_cases(review_sheet, sample_size=sample_size, seed=42))

    paths = {
        "review_sheet": run_review_dir / "review_sheet.xlsx",
        "high_risk_cases": run_review_dir / "high_risk_cases.xlsx",
        "error_cases": run_review_dir / "error_cases.xlsx",
        "sampled_cases": run_review_dir / "sampled_cases.xlsx",
    }

    review_sheet.to_excel(paths["review_sheet"], index=False, engine="openpyxl")
    high_risk_cases.to_excel(paths["high_risk_cases"], index=False, engine="openpyxl")
    error_cases.to_excel(paths["error_cases"], index=False, engine="openpyxl")
    sampled_cases.to_excel(paths["sampled_cases"], index=False, engine="openpyxl")

    return paths
