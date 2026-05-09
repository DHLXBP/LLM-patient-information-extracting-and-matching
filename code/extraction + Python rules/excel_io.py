"""Excel 输入输出模块。

把“读 Excel、校验列、写 Excel”单独拆出来后，
主流程会更清楚，也更方便以后排查输入文件问题。
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, List

import pandas as pd

from config import REQUIRED_INPUT_COLUMNS


def validate_required_columns(columns: Iterable[object], required_columns: Iterable[str] = REQUIRED_INPUT_COLUMNS) -> List[str]:
    """检查输入表是否缺少必要列。"""

    normalized_columns = [str(column).strip() for column in columns]
    return [column for column in required_columns if column not in normalized_columns]


def read_input_excel(input_path: Path) -> pd.DataFrame:
    """读取输入 Excel，并在入口处完成必要列校验。"""

    if not input_path.exists():
        sibling_excels = sorted(path.name for path in input_path.parent.glob("*.xlsx")) if input_path.parent.exists() else []
        if sibling_excels:
            raise FileNotFoundError(
                f"输入文件不存在: {input_path}\n当前目录可用的 Excel 文件: {sibling_excels}"
            )
        raise FileNotFoundError(f"输入文件不存在: {input_path}")

    dataframe = pd.read_excel(input_path, dtype=object)
    dataframe.columns = [str(column).strip() for column in dataframe.columns]

    missing_columns = validate_required_columns(dataframe.columns)
    if missing_columns:
        raise ValueError(f"输入 Excel 缺少必要列: {missing_columns}")

    return dataframe


def write_output_excel(dataframe: pd.DataFrame, output_path: Path) -> None:
    """把结果 DataFrame 写成 Excel 文件。"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    dataframe.to_excel(output_path, index=False, engine="openpyxl")
