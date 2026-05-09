"""`direct classification` 路线的输入输出整理模块。"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

import pandas as pd

from config import OUTPUT_EXTRA_COLUMNS, PATIENT_TEXT_EXTRA_COLUMNS
from models import RowTiming
from utils import coerce_text, json_dumps


DKD_DIRECT_BRANCH_LABELS = {
    "D1_albuminuria_branch": "白蛋白尿分支",
    "D2_egfr_branch": "eGFR 分支",
    "D3_biopsy_branch": "肾活检分支",
}

CKD_DIRECT_SOURCE_LABELS = {
    "A1_albuminuria": "白蛋白尿",
    "A2_urine_sediment_abnormality": "尿沉渣异常",
    "A3_tubular_related_lesion": "肾小管相关病变",
    "A4_histology_abnormality": "组织学异常",
    "A5_imaging_structural_abnormality": "影像学结构异常",
    "A6_kidney_transplant_history": "肾移植病史",
    "B_egfr_lt_60": "eGFR 分支",
}

CRS_SUBTYPE_LABELS = {
    "acute_cardiac_plus_acute_renal": "急性心脏 + 急性肾脏",
    "acute_cardiac_plus_chronic_renal": "急性心脏 + 慢性肾脏",
    "chronic_cardiac_plus_acute_renal": "慢性心脏 + 急性肾脏",
    "chronic_cardiac_plus_chronic_renal": "慢性心脏 + 慢性肾脏",
    "indeterminate": "未定型",
}


def normalize_cell_value(value: Any) -> Any:
    """把 Excel 空值统一转换为空字符串。"""

    if pd.isna(value):
        return ""
    return value


def build_patient_text(row_dict: Dict[str, Any]) -> str:
    """根据病例行构建 patient_text。"""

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
    """返回 patient_text 的告警信息。"""

    stripped = patient_text.strip()
    if not stripped:
        return "patient_text 为空，无法完成直接判定。"
    if len(stripped) < 20:
        return "patient_text 过短，结果可能不稳定。"
    return ""


def collect_evidence_summary(normalized_result: Dict[str, Any], max_items: int = 6) -> str:
    """从 direct classification 结果中提炼证据摘要。"""

    summary_text = coerce_text(normalized_result.get("evidence_summary"))
    if summary_text:
        return summary_text

    evidence_items: List[str] = []
    for item in normalized_result.get("criteria_review", []):
        if not isinstance(item, dict):
            continue
        for evidence_text in item.get("evidence", []):
            text = coerce_text(evidence_text)
            if text and text not in evidence_items:
                evidence_items.append(text)

    return " | ".join(evidence_items[:max_items])


def _criteria_map(normalized_result: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """把 criteria_review 转成便于按 criterion_id 查询的字典。"""

    result: Dict[str, Dict[str, Any]] = {}
    for item in normalized_result.get("criteria_review", []):
        if isinstance(item, dict):
            criterion_id = coerce_text(item.get("criterion_id"))
            if criterion_id:
                result[criterion_id] = item
    return result


def _join_labels(labels: List[str]) -> str:
    """按参考输出风格拼接条目名称。"""

    return ", ".join(labels)


def _format_dkd_final_reason(normalized_result: Dict[str, Any]) -> str:
    """把 DKD direct 结果整理成简洁 final_reason。"""

    criteria_map = _criteria_map(normalized_result)
    final_label = normalized_result.get("final_label")

    if final_label == "符合":
        matched_branches = [
            label
            for criterion_id, label in DKD_DIRECT_BRANCH_LABELS.items()
            if coerce_text(criteria_map.get(criterion_id, {}).get("judgment")) == "符合"
        ]
        if matched_branches:
            return f"DKD 必要前提满足，且 {_join_labels(matched_branches)} 成立。"
        return "DKD 必要前提满足，且至少 1 条 DKD 分支成立。"

    if final_label == "不符合":
        negative_prerequisites = []
        if coerce_text(criteria_map.get("A_dm_history_or_diagnosis", {}).get("judgment")) == "不符合":
            negative_prerequisites.append("DM 病史/诊断")
        if coerce_text(criteria_map.get("B_causal_relation", {}).get("judgment")) == "不符合":
            negative_prerequisites.append("因果关系")
        if coerce_text(criteria_map.get("C_exclusion_of_other_diseases", {}).get("judgment")) == "不符合":
            negative_prerequisites.append("排除其他疾病")
        if negative_prerequisites:
            return f"DKD 关键前提不满足：{_join_labels(negative_prerequisites)}。"
        return "DKD 关键分支存在明确反证，因此判定为不符合。"

    return "DKD 相关信息不完整，暂时只能判定为信息不足。"


def _format_ckd_final_reason(normalized_result: Dict[str, Any]) -> str:
    """把 CKD direct 结果整理成简洁 final_reason。"""

    criteria_map = _criteria_map(normalized_result)
    final_label = normalized_result.get("final_label")

    if final_label == "符合":
        matched_sources = [
            label
            for criterion_id, label in CKD_DIRECT_SOURCE_LABELS.items()
            if coerce_text(criteria_map.get(criterion_id, {}).get("judgment")) == "符合"
        ]
        if matched_sources:
            return f"满足 CKD 标准，成立来源：{_join_labels(matched_sources)}。"
        return "满足 CKD 标准，存在明确肾损伤证据或 eGFR 分支成立。"

    if final_label == "不符合":
        duration_judgment = coerce_text(criteria_map.get("C_duration_over_3_months", {}).get("judgment"))
        matched_sources = [
            label
            for criterion_id, label in CKD_DIRECT_SOURCE_LABELS.items()
            if coerce_text(criteria_map.get(criterion_id, {}).get("judgment")) == "符合"
        ]
        if matched_sources and duration_judgment == "不符合":
            return f"CKD 不符合：虽有 {_join_labels(matched_sources)}，但持续时间不满足 3 个月。"
        return "不满足 CKD 标准，未见明确肾损伤标志，且 eGFR 分支不成立。"

    return "CKD 证据存在缺口，尤其是持续时间或关键检查结果不足。"


def _format_crs_final_reason(normalized_result: Dict[str, Any]) -> str:
    """把 CRS direct 结果整理成简洁 final_reason。"""

    final_label = normalized_result.get("final_label")
    final_subtype = coerce_text(normalized_result.get("final_subtype"))
    subtype_label = CRS_SUBTYPE_LABELS.get(final_subtype, "未定型")

    if final_label == "符合":
        return f"满足 CRS 标准，成立来源：心脏成分、肾脏成分均成立（{subtype_label}）。"
    if final_label == "不符合":
        return "CRS 不符合：心脏成分或肾脏成分存在明确反证。"
    return "CRS 证据存在缺口，心脏成分或肾脏成分尚不能完全确认。"


def build_structured_final_reason(normalized_result: Dict[str, Any]) -> str:
    """把 direct classification 的 final_reason 统一整理为简洁格式。"""

    disease_name = coerce_text(normalized_result.get("disease_name"))
    if disease_name == "DKD":
        return _format_dkd_final_reason(normalized_result)
    if disease_name == "CKD":
        return _format_ckd_final_reason(normalized_result)
    if disease_name == "CRS":
        return _format_crs_final_reason(normalized_result)
    return coerce_text(normalized_result.get("final_reason"))


def _build_base_output_row(original_row: Dict[str, Any]) -> Dict[str, Any]:
    """先复制原始输入列，再补齐 direct classification 输出列。"""

    output_row = {key: normalize_cell_value(value) for key, value in original_row.items()}
    for column in OUTPUT_EXTRA_COLUMNS:
        output_row[column] = ""
    return output_row


def build_direct_success_output_row(
    original_row: Dict[str, Any],
    patient_text: str,
    prompt_name: str,
    model_name: str,
    llm_raw_output: str,
    parsed_json: Dict[str, Any],
    normalized_result: Dict[str, Any],
    timing: RowTiming,
    run_id: str,
) -> Dict[str, Any]:
    """构建 direct classification 成功输出。"""

    output_row = _build_base_output_row(original_row)
    output_row["patient_text"] = patient_text
    output_row["mode"] = "direct_classification"
    output_row["llm_prompt_name"] = prompt_name
    output_row["llm_model_name"] = model_name
    output_row["llm_raw_output"] = llm_raw_output
    output_row["parsed_json"] = json_dumps(parsed_json)
    output_row["final_label"] = normalized_result["final_label"]
    output_row["final_subtype"] = normalized_result.get("final_subtype", "")
    output_row["final_reason"] = build_structured_final_reason(normalized_result)
    output_row["evidence_summary"] = collect_evidence_summary(normalized_result)
    output_row["criteria_review"] = json_dumps(normalized_result.get("criteria_review", []))
    output_row["missing_items"] = json_dumps(normalized_result.get("missing_items", []))
    output_row["conflict_items"] = json_dumps(normalized_result.get("conflict_items", []))
    output_row["status"] = "success"
    output_row["error_message"] = ""
    output_row["row_duration_seconds"] = round(timing.row_duration_seconds, 4)
    output_row["llm_duration_seconds"] = round(timing.llm_duration_seconds, 4)
    output_row["parse_duration_seconds"] = round(timing.parse_duration_seconds, 4)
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
    """构建单条病例失败时的输出。"""

    output_row = _build_base_output_row(original_row)
    output_row["patient_text"] = patient_text
    output_row["mode"] = "direct_classification"
    output_row["llm_prompt_name"] = prompt_name
    output_row["llm_model_name"] = model_name
    output_row["llm_raw_output"] = llm_raw_output
    output_row["parsed_json"] = json_dumps(parsed_json) if parsed_json else ""
    output_row["final_label"] = ""
    output_row["final_subtype"] = ""
    output_row["final_reason"] = ""
    output_row["evidence_summary"] = ""
    output_row["criteria_review"] = ""
    output_row["missing_items"] = ""
    output_row["conflict_items"] = ""
    output_row["status"] = "error"
    output_row["error_message"] = error_message
    output_row["row_duration_seconds"] = round(timing.row_duration_seconds, 4)
    output_row["llm_duration_seconds"] = round(timing.llm_duration_seconds, 4)
    output_row["parse_duration_seconds"] = round(timing.parse_duration_seconds, 4)
    output_row["run_id"] = run_id
    return output_row


def prepare_output_dataframe(rows: List[Dict[str, Any]], original_columns: Iterable[str]) -> pd.DataFrame:
    """按固定顺序整理输出 DataFrame。"""

    dataframe = pd.DataFrame(rows)
    ordered_columns = list(original_columns) + OUTPUT_EXTRA_COLUMNS
    existing_columns = [column for column in ordered_columns if column in dataframe.columns]
    return dataframe[existing_columns]


def build_row_log_record(output_row: Dict[str, Any]) -> Dict[str, Any]:
    """从输出行提取适合写入行级日志的核心字段。"""

    return {
        "case_id": coerce_text(output_row.get("病例编号")),
        "disease_name": coerce_text(output_row.get("疾病名称")),
        "row_status": coerce_text(output_row.get("status")),
        "final_label": coerce_text(output_row.get("final_label")),
        "row_duration_seconds": output_row.get("row_duration_seconds", ""),
        "llm_duration_seconds": output_row.get("llm_duration_seconds", ""),
        "parse_duration_seconds": output_row.get("parse_duration_seconds", ""),
        "error_message": coerce_text(output_row.get("error_message")),
        "run_id": coerce_text(output_row.get("run_id")),
        "prompt_name": coerce_text(output_row.get("llm_prompt_name")),
        "model_name": coerce_text(output_row.get("llm_model_name")),
        "payload_variant": coerce_text(output_row.get("_payload_variant")),
        "gpu_before": coerce_text(output_row.get("_gpu_before")),
        "gpu_after": coerce_text(output_row.get("_gpu_after")),
    }
