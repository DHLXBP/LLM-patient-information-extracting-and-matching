"""`extraction + Python rules` 路线的输入输出整理模块。

这个模块专门负责两件事：
1. 根据原始 Excel 行构造统一的 `patient_text`；
2. 把单行处理结果整理成最终写回 Excel 的结构。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

import pandas as pd

from config import OUTPUT_EXTRA_COLUMNS, PATIENT_TEXT_EXTRA_COLUMNS
from rule_models import RowTiming, RuleDecision
from utils import coerce_text, json_dumps


def normalize_cell_value(value: Any) -> Any:
    """把 DataFrame 里的空值统一转成空字符串。"""

    if pd.isna(value):
        return ""
    return value


def build_patient_text(row_dict: Dict[str, Any]) -> str:
    """根据一行病例数据构造发送给 LLM 的患者文本。"""

    clinical_diagnosis = coerce_text(normalize_cell_value(row_dict.get("临床诊断")))
    history = coerce_text(normalize_cell_value(row_dict.get("既往史")))

    lines = [
        f"临床诊断: {clinical_diagnosis}",
        f"既往史: {history}",
    ]

    for column in PATIENT_TEXT_EXTRA_COLUMNS:
        value = coerce_text(normalize_cell_value(row_dict.get(column)))
        if value:
            lines.append(f"{column}: {value}")

    return "\n".join(lines).strip()


def patient_text_warning(patient_text: str) -> str:
    """检查 patient_text 是否为空或过短。"""

    stripped = patient_text.strip()
    if not stripped:
        return "patient_text 为空，无法完成抽取。"
    if len(stripped) < 20:
        return "patient_text 过短，结果可能不稳定。"
    return ""


def collect_evidence_summary(parsed_json: Any, max_items: int = 6) -> str:
    """从抽取结果里尽量提炼简短证据摘要。"""

    evidence_items: List[str] = []

    if not isinstance(parsed_json, dict):
        return ""

    for value in parsed_json.values():
        if not isinstance(value, dict):
            continue
        for evidence_text in value.get("evidence", []):
            text = coerce_text(evidence_text)
            if text and text not in evidence_items:
                evidence_items.append(text)

    return " | ".join(evidence_items[:max_items])


def _build_base_output_row(original_row: Dict[str, Any]) -> Dict[str, Any]:
    """先复制原始输入列，再补齐本项目的输出列。"""

    output_row = {key: normalize_cell_value(value) for key, value in original_row.items()}
    for column in OUTPUT_EXTRA_COLUMNS:
        output_row[column] = ""
    return output_row


def build_extraction_success_output_row(
    original_row: Dict[str, Any],
    patient_text: str,
    prompt_name: str,
    model_name: str,
    llm_raw_output: str,
    parsed_json: Dict[str, Any],
    rule_decision: RuleDecision,
    timing: RowTiming,
    run_id: str,
) -> Dict[str, Any]:
    """构建抽取 + Python 规则路线的成功输出。"""

    output_row = _build_base_output_row(original_row)
    output_row["patient_text"] = patient_text
    output_row["mode"] = "extraction_rules"
    output_row["llm_prompt_name"] = prompt_name
    output_row["llm_model_name"] = model_name
    output_row["llm_raw_output"] = llm_raw_output
    output_row["parsed_json"] = json_dumps(parsed_json)
    output_row["final_label"] = rule_decision.final_label
    output_row["final_reason"] = rule_decision.final_reason
    output_row["evidence_summary"] = collect_evidence_summary(parsed_json)
    output_row["criteria_review"] = ""
    output_row["rule_trace"] = json_dumps(rule_decision.rule_trace)
    output_row["missing_items"] = json_dumps(rule_decision.missing_items)
    output_row["conflict_items"] = json_dumps(rule_decision.conflict_items)
    output_row["status"] = "success"
    output_row["error_message"] = ""
    output_row["row_duration_seconds"] = round(timing.row_duration_seconds, 4)
    output_row["llm_duration_seconds"] = round(timing.llm_duration_seconds, 4)
    output_row["parse_duration_seconds"] = round(timing.parse_duration_seconds, 4)
    output_row["rule_duration_seconds"] = round(timing.rule_duration_seconds, 4)
    output_row["run_id"] = run_id
    return output_row


def build_error_output_row(
    original_row: Dict[str, Any],
    patient_text: str,
    prompt_name: str,
    model_name: str,
    llm_raw_output: str,
    parsed_json: Optional[Dict[str, Any]],
    timing: RowTiming,
    run_id: str,
    error_message: str,
) -> Dict[str, Any]:
    """构建单条病例失败时的输出行。"""

    output_row = _build_base_output_row(original_row)
    output_row["patient_text"] = patient_text
    output_row["mode"] = "extraction_rules"
    output_row["llm_prompt_name"] = prompt_name
    output_row["llm_model_name"] = model_name
    output_row["llm_raw_output"] = llm_raw_output
    output_row["parsed_json"] = json_dumps(parsed_json) if parsed_json else ""
    output_row["final_label"] = ""
    output_row["final_reason"] = ""
    output_row["evidence_summary"] = collect_evidence_summary(parsed_json) if parsed_json else ""
    output_row["criteria_review"] = ""
    output_row["rule_trace"] = ""
    output_row["missing_items"] = ""
    output_row["conflict_items"] = ""
    output_row["status"] = "error"
    output_row["error_message"] = error_message
    output_row["row_duration_seconds"] = round(timing.row_duration_seconds, 4)
    output_row["llm_duration_seconds"] = round(timing.llm_duration_seconds, 4)
    output_row["parse_duration_seconds"] = round(timing.parse_duration_seconds, 4)
    output_row["rule_duration_seconds"] = round(timing.rule_duration_seconds, 4)
    output_row["run_id"] = run_id
    return output_row


def prepare_output_dataframe(rows: List[Dict[str, Any]], original_columns: Iterable[str]) -> pd.DataFrame:
    """按固定列顺序整理输出 DataFrame。"""

    dataframe = pd.DataFrame(rows)
    ordered_columns = list(original_columns) + OUTPUT_EXTRA_COLUMNS
    existing_columns = [column for column in ordered_columns if column in dataframe.columns]
    return dataframe[existing_columns]


def build_row_log_record(output_row: Dict[str, Any]) -> Dict[str, Any]:
    """从输出行提取适合写入行级日志的字段。"""

    return {
        "case_id": coerce_text(output_row.get("病例编号")),
        "disease_name": coerce_text(output_row.get("疾病名称")),
        "row_status": coerce_text(output_row.get("status")),
        "final_label": coerce_text(output_row.get("final_label")),
        "row_duration_seconds": output_row.get("row_duration_seconds", ""),
        "llm_duration_seconds": output_row.get("llm_duration_seconds", ""),
        "parse_duration_seconds": output_row.get("parse_duration_seconds", ""),
        "rule_duration_seconds": output_row.get("rule_duration_seconds", ""),
        "error_message": coerce_text(output_row.get("error_message")),
        "run_id": coerce_text(output_row.get("run_id")),
        "prompt_name": coerce_text(output_row.get("llm_prompt_name")),
        "model_name": coerce_text(output_row.get("llm_model_name")),
        "payload_variant": coerce_text(output_row.get("_payload_variant")),
        "gpu_before": coerce_text(output_row.get("_gpu_before")),
        "gpu_after": coerce_text(output_row.get("_gpu_after")),
    }
