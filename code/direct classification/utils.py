"""通用工具函数。

这个文件只放“所有模块都会反复用到的小函数”，
这样主流程文件里就不会夹杂太多零碎判断。
"""

from __future__ import annotations

import json
from typing import Any, Iterable, List, Optional


def is_blank(value: Any) -> bool:
    """判断一个值是否可以视为“空”。

    这里统一把 `None`、空字符串、只含空白字符的字符串、`nan` 文本
    都当作空值处理，便于后续拼接 patient_text 和导出结果。
    """

    if value is None:
        return True
    text = str(value).strip()
    return text == "" or text.lower() == "nan"


def coerce_text(value: Any) -> str:
    """把任意值安全转成字符串。

    如果值为空，就返回空字符串；
    如果值不为空，就去掉前后空白后返回。
    """

    if is_blank(value):
        return ""
    return str(value).strip()


def coerce_string_list(value: Any) -> List[str]:
    """把任意输入规整成字符串列表。

    这个函数主要用于处理：
    - LLM 返回的 evidence 数组
    - missing_items / conflict_items
    - review 导出时的可读列表
    """

    if value is None:
        return []
    if isinstance(value, list):
        return [coerce_text(item) for item in value if not is_blank(item)]
    if isinstance(value, tuple):
        return [coerce_text(item) for item in value if not is_blank(item)]
    if is_blank(value):
        return []
    return [coerce_text(value)]


def json_dumps(value: Any) -> str:
    """把 Python 对象转成中文可读 JSON 字符串。"""

    if value in (None, "", [], {}):
        return ""
    return json.dumps(value, ensure_ascii=False, indent=2)


def first_present_column(columns: Iterable[str], candidates: Iterable[str]) -> Optional[str]:
    """从候选列名里找到第一个真实存在的列名。"""

    column_set = set(columns)
    for candidate in candidates:
        if candidate in column_set:
            return candidate
    return None
