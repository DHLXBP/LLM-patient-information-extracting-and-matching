"""`direct classification` 项目的集中配置。

这个项目和 `extraction + Python rules` 完全独立：
- 独立入口
- 独立 prompt
- 独立结果目录
- 独立默认参数

因此所有和 direct classification 有关的路径、输出列、默认模型参数，
都统一放在这里管理。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Optional


PROJECT_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = PROJECT_DIR.parents[1]
DATA_DIR = WORKSPACE_ROOT / "data"
RESULT_ROOT = WORKSPACE_ROOT / "result" / "direct classification"
OUTPUT_DIR = RESULT_ROOT / "outputs"
LOG_DIR = RESULT_ROOT / "logs"
REVIEW_DIR = RESULT_ROOT / "review"

PROJECT_NAME = "direct classification"
PIPELINE_MODE = "direct_classification"

REQUIRED_INPUT_COLUMNS = ["病例编号", "临床诊断", "既往史", "疾病名称"]
OPTIONAL_INPUT_COLUMNS = ["年龄", "现病史", "辅助检查", "病理结果", "备注"]
PATIENT_TEXT_EXTRA_COLUMNS = ["年龄", "现病史", "辅助检查", "病理结果", "备注"]
SUPPORTED_DISEASES = ("DKD", "CKD", "CRS")

OUTPUT_EXTRA_COLUMNS = [
    "patient_text",
    "mode",
    "llm_prompt_name",
    "llm_model_name",
    "llm_raw_output",
    "parsed_json",
    "final_label",
    "final_subtype",
    "final_reason",
    "evidence_summary",
    "criteria_review",
    "missing_items",
    "conflict_items",
    "status",
    "error_message",
    "row_duration_seconds",
    "llm_duration_seconds",
    "parse_duration_seconds",
    "run_id",
]

REVIEW_EXPORT_COLUMNS = [
    "病例编号",
    "疾病名称",
    "patient_text",
    "final_label",
    "final_subtype",
    "final_reason",
    "evidence_summary",
    "criteria_review",
    "missing_items",
    "conflict_items",
    "manual_label",
    "manual_reason",
    "manual_evidence",
    "review_status",
    "reviewer",
    "review_time",
]

EVALUATION_LABEL_COLUMNS = ["manual_label", "gold_label", "人工最终判断"]

DEFAULT_BASE_URL = "http://127.0.0.1:1234/v1"
DEFAULT_MODEL = "unsloth/qwen3.5-9b"
DEFAULT_TIMEOUT_SECONDS = 180
DEFAULT_API_KEY = "EMPTY"
DEFAULT_MAX_TOKENS = 2600
DEFAULT_SEED = 20260410

LLM_SAMPLING_CONFIG = {
    "temperature": 0.0,
    "top_p": 0.8,
    "top_k": 20,
    "presence_penalty": 0.0,
    "repeat_penalty": 1.03,
}

PAYLOAD_VARIANT_LABELS = {
    "default_payload": "默认 payload + json_object",
    "compat_minimal": "兼容模式 payload",
}

DISEASE_ALIASES = {
    "DKD": "DKD",
    "dkd": "DKD",
    "糖尿病肾病": "DKD",
    "糖尿病肾脏病": "DKD",
    "diabetic kidney disease": "DKD",
    "CKD": "CKD",
    "ckd": "CKD",
    "慢性肾脏病": "CKD",
    "chronic kidney disease": "CKD",
    "CRS": "CRS",
    "crs": "CRS",
    "心肾综合征": "CRS",
    "cardiorenal syndrome": "CRS",
}


@dataclass
class RuntimeConfig:
    """保存一次 direct classification 运行所需的全部参数。"""

    input_path: Path
    output_path: Path
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    run_id: str = ""
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    api_key: str = DEFAULT_API_KEY
    max_tokens: int = DEFAULT_MAX_TOKENS
    seed: int = DEFAULT_SEED
    sampling_config: Dict[str, Any] = field(default_factory=lambda: dict(LLM_SAMPLING_CONFIG))
    payload_variant_labels: Dict[str, str] = field(default_factory=lambda: dict(PAYLOAD_VARIANT_LABELS))
    mode: str = PIPELINE_MODE
    result_root: Path = RESULT_ROOT
    output_dir: Path = OUTPUT_DIR
    log_dir: Path = LOG_DIR
    review_dir: Path = REVIEW_DIR


def resolve_user_path(path_text: str) -> Path:
    """把用户输入路径解析成绝对路径。"""

    path = Path(path_text)
    if path.is_absolute():
        return path
    return (WORKSPACE_ROOT / path).resolve()


def normalize_disease_name(raw_name: object) -> Optional[str]:
    """把原始疾病名称统一映射为 DKD / CKD / CRS。"""

    if raw_name is None:
        return None

    text = str(raw_name).strip()
    if not text:
        return None

    if text in DISEASE_ALIASES:
        return DISEASE_ALIASES[text]

    lowered = text.lower()
    for alias, canonical_name in DISEASE_ALIASES.items():
        if lowered == alias.lower():
            return canonical_name
    return None


def discover_default_input_file(data_dir: Path = DATA_DIR) -> Path:
    """在 `data/` 中自动寻找默认输入 Excel。"""

    excel_files = sorted(path for path in data_dir.glob("*.xlsx") if path.is_file())
    if not excel_files:
        raise FileNotFoundError(f"在 {data_dir} 中未找到 Excel 输入文件")

    for path in excel_files:
        if "测试" in path.stem:
            return path
    return excel_files[0]


def make_run_id(now: Optional[datetime] = None) -> str:
    """生成本次运行的唯一编号。"""

    return (now or datetime.now()).strftime("%Y%m%d_%H%M%S")


def build_default_output_path(run_id: str, input_path: Path, output_dir: Path = OUTPUT_DIR) -> Path:
    """生成默认输出 Excel 路径。"""

    file_name = f"{input_path.stem}_{run_id}_output.xlsx"
    return output_dir / file_name


def ensure_runtime_directories(paths: Iterable[Path]) -> None:
    """确保运行时需要的目录已经存在。"""

    for path in paths:
        path.mkdir(parents=True, exist_ok=True)
