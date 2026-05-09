"""抽样模块。

复核导出时，我们通常不会把所有病例都人工复核，
这个模块负责稳定地随机抽一部分病例。
"""

from __future__ import annotations

from typing import Optional

import pandas as pd


def sample_cases(dataframe: pd.DataFrame, sample_size: int = 20, seed: Optional[int] = None) -> pd.DataFrame:
    """从 DataFrame 中抽取固定数量的样本。"""

    if dataframe.empty:
        return dataframe.copy()

    actual_size = min(sample_size, len(dataframe))
    if actual_size == len(dataframe):
        return dataframe.copy()

    random_state = seed if seed is not None else 42
    return dataframe.sample(n=actual_size, random_state=random_state).copy()
