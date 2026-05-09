"""测试辅助工具。

两个子项目内部都有同名模块，例如：
- config.py
- main.py
- parser.py

如果直接在同一个 Python 进程里普通 import，
后导入的项目很容易复用前一个项目残留在 `sys.modules` 里的模块。

因此这里提供一个小工具，专门给测试用：
1. 先清掉两个子项目常见的同名模块；
2. 临时把目标项目目录放到 `sys.path` 最前面；
3. 再导入需要的模块。
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Dict, Iterable


PROJECT_MODULE_NAMES = [
    "config",
    "main",
    "excel_io",
    "logger_utils",
    "llm_client",
    "parser",
    "postprocess",
    "prompts",
    "evaluation",
    "review_export",
    "sampling",
    "utils",
    "rules",
    "rule_models",
    "models",
    "extraction_route",
    "direct_classification_route",
]


def purge_project_modules() -> None:
    """清理两个子项目可能共用的模块名。"""

    for module_name in PROJECT_MODULE_NAMES:
        sys.modules.pop(module_name, None)


def load_project_modules(project_dir: Path, module_names: Iterable[str]) -> Dict[str, object]:
    """从指定项目目录中加载一组模块。

    参数:
    - project_dir: 子项目目录，例如 `code/direct classification`
    - module_names: 需要导入的模块名列表
    """

    purge_project_modules()
    resolved_dir = str(Path(project_dir).resolve())
    sys.path.insert(0, resolved_dir)
    try:
        return {module_name: importlib.import_module(module_name) for module_name in module_names}
    finally:
        if sys.path and sys.path[0] == resolved_dir:
            sys.path.pop(0)
