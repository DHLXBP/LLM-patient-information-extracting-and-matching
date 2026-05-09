"""`extraction + Python rules` 路线的最终规则层。

这层是项目里真正做最终判定的地方：
1. LLM 只负责抽取结构化字段；
2. 这里根据抽取结果和必要的原文兜底规则给出最终标签；
3. 所有关键判断都会写入 `rule_trace`，便于人工复核。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Tuple

from rule_models import RuleDecision
from utils import coerce_string_list, coerce_text


LABEL_MATCH = "符合"
LABEL_INSUFFICIENT = "信息不足"
LABEL_NO = "不符合"

STATUS_POSITIVE = "positive"
STATUS_NEGATIVE = "negative"
STATUS_UNKNOWN = "unknown"
STATUS_CONFLICT = "conflict"

DKD_BRANCH_LABELS = {
    "D1_albuminuria_branch": "白蛋白尿分支",
    "D2_egfr_branch": "eGFR 分支",
    "D3_biopsy_branch": "肾活检分支",
}

CKD_SOURCE_LABELS = {
    "albuminuria": "白蛋白尿",
    "urine_sediment_abnormality": "尿沉渣异常",
    "tubular_disease_or_tubular_related_lesion": "肾小管相关病变",
    "histology_abnormality": "组织学异常",
    "imaging_structural_abnormality": "影像学结构异常",
    "kidney_transplant_history": "肾移植病史",
    "egfr_lt_60": "eGFR 分支",
}

ALBUMINURIA_CLAUSE_PATTERN = re.compile(
    r"uacr.*?[≥>=]\s*30\s*mg/g.*?uaer.*?[≥>=]\s*30\s*mg/24h.*?3[-~—–至到]\s*6个月.*?3次中有?2次.*?排除感染"
)
EGFR_OVER_3_MONTHS_PATTERN = re.compile(r"egfr.*?[<≤]\s*60.*?3个月以上")
EGFR_LOW_PATTERN = re.compile(r"egfr.*?[<≤]\s*60")


def normalize_field_status(field_value: Any) -> str:
    """从字段对象中取出统一后的状态。"""

    if isinstance(field_value, dict):
        status = str(field_value.get("status", "")).strip().lower()
        if status in {STATUS_POSITIVE, STATUS_NEGATIVE, STATUS_UNKNOWN, STATUS_CONFLICT}:
            return status
    return STATUS_UNKNOWN


def extract_field_evidence(field_value: Any) -> List[str]:
    """从字段对象中取出证据列表。"""

    if isinstance(field_value, dict):
        return coerce_string_list(field_value.get("evidence"))
    return []


def unique_items(items: List[str]) -> List[str]:
    """列表去重，同时保留原顺序。"""

    result: List[str] = []
    seen = set()
    for item in items:
        text = coerce_text(item)
        if text and text not in seen:
            seen.add(text)
            result.append(text)
    return result


def get_field(data: Dict[str, Any], field_name: str) -> Dict[str, Any]:
    """安全获取某个字段对象。"""

    value = data.get(field_name)
    if isinstance(value, dict):
        return value
    return {
        "status": STATUS_UNKNOWN,
        "value": None,
        "evidence": [],
        "reason": "字段缺失。",
    }


def clone_field(field_value: Dict[str, Any]) -> Dict[str, Any]:
    """复制字段对象，避免直接修改原始抽取结果。"""

    cloned = dict(field_value)
    cloned["evidence"] = list(field_value.get("evidence", []))
    return cloned


def summarize_field(field_name: str, field_value: Dict[str, Any]) -> str:
    """把单个字段压缩成适合写入 trace 的描述。"""

    status = normalize_field_status(field_value)
    evidence = extract_field_evidence(field_value)
    reason = coerce_text(field_value.get("reason"))
    evidence_text = " | ".join(evidence[:2]) if evidence else "无证据片段"
    return f"{field_name}: status={status}; evidence={evidence_text}; reason={reason}"


def mark_missing_or_conflict(
    field_name: str,
    field_value: Dict[str, Any],
    missing_items: List[str],
    conflict_items: List[str],
) -> None:
    """根据字段状态记录缺失项和冲突项。"""

    status = normalize_field_status(field_value)
    if status == STATUS_UNKNOWN:
        missing_items.append(field_name)
    elif status == STATUS_CONFLICT:
        conflict_items.append(field_name)


def _join_labels(labels: List[str]) -> str:
    """按参考输出风格拼接多个标签。"""

    return ", ".join(labels)


def normalize_matching_text(text: str) -> str:
    """把文本规整成更适合做规则匹配的形式。"""

    normalized = unicodedata.normalize("NFKC", coerce_text(text)).lower()
    normalized = normalized.replace(" ", "").replace("\n", "")
    return normalized


def extract_clinical_diagnosis_text(patient_text: str) -> str:
    """从统一的 patient_text 中取出临床诊断部分。"""

    for line in patient_text.splitlines():
        if line.startswith("临床诊断:"):
            return line.split(":", 1)[1].strip()
    return ""


def _build_positive_text_field(original_field: Dict[str, Any], evidence_text: str, reason: str) -> Dict[str, Any]:
    """基于原文字面短语，把字段提升为 positive。"""

    updated_field = clone_field(original_field)
    updated_field["status"] = STATUS_POSITIVE
    if evidence_text and evidence_text not in updated_field["evidence"]:
        updated_field["evidence"].append(evidence_text)
    if updated_field.get("value") in {None, ""}:
        updated_field["value"] = "文本直接给出标准已满足"
    if "unit" in updated_field and updated_field.get("unit") in {None, ""}:
        updated_field["unit"] = None
    updated_field["reason"] = reason
    return updated_field


def _apply_field_fallback(
    data: Dict[str, Any],
    field_name: str,
    should_set_positive: bool,
    evidence_text: str,
    reason: str,
    trace: List[str],
) -> None:
    """如果命中字面短语兜底规则，就把指定字段改为 positive。"""

    if not should_set_positive:
        return

    current_field = get_field(data, field_name)
    current_status = normalize_field_status(current_field)
    if current_status in {STATUS_POSITIVE, STATUS_CONFLICT}:
        return

    data[field_name] = _build_positive_text_field(current_field, evidence_text=evidence_text, reason=reason)
    trace.append(f"{field_name}: 启用原文字面短语兜底规则。")


def _clinical_duration_months(clinical_diagnosis: str) -> int:
    """尝试从临床诊断中的“病程”解析出月份数。

    这里只看临床诊断部分，是为了尽量避免把既往史里其他疾病的病程误认为本病病程。
    """

    normalized = unicodedata.normalize("NFKC", clinical_diagnosis)
    match = re.search(r"病程[:：]\s*(?:(\d+)年)?\s*(?:(\d+)月)?", normalized)
    if not match:
        return 0

    years = int(match.group(1) or 0)
    months = int(match.group(2) or 0)
    return years * 12 + months


def _has_dkd_dm_history_phrase(normalized_text: str) -> bool:
    return "明确的dm病史" in normalized_text or "糖尿病:类型:2型糖尿病" in normalized_text or "糖尿病：类型:2型糖尿病" in normalized_text


def _has_dkd_causal_phrase(normalized_text: str) -> bool:
    return bool(re.search(r"与尿蛋白.*?肾功能变化存在因果关系", normalized_text))


def _has_dkd_exclusion_phrase(normalized_text: str) -> bool:
    return "排除其他原发性、继发性肾小球疾病与系统性疾病" in normalized_text


def _has_dkd_albuminuria_clause(normalized_text: str) -> bool:
    return bool(ALBUMINURIA_CLAUSE_PATTERN.search(normalized_text))


def _has_egfr_over_3_months_clause(normalized_text: str) -> bool:
    return bool(EGFR_OVER_3_MONTHS_PATTERN.search(normalized_text))


def _has_ckd_albuminuria_phrase(normalized_text: str) -> bool:
    return "uacr" in normalized_text and "30mg/g" in normalized_text or "uaer" in normalized_text and "30mg/24h" in normalized_text


def _has_ckd_duration_phrase(clinical_diagnosis: str) -> bool:
    normalized = normalize_matching_text(clinical_diagnosis)
    if "3个月以上" in normalized:
        return True
    return _clinical_duration_months(clinical_diagnosis) >= 4


def _apply_dkd_text_fallbacks(data: Dict[str, Any], patient_text: str, trace: List[str]) -> Dict[str, Any]:
    """对 DKD 抽取结果应用原文短语兜底规则。"""

    effective_data = {key: clone_field(value) if isinstance(value, dict) else value for key, value in data.items()}
    normalized_text = normalize_matching_text(patient_text)
    clinical_diagnosis = extract_clinical_diagnosis_text(patient_text)

    _apply_field_fallback(
        effective_data,
        "dm_history_or_dm_diagnosis",
        _has_dkd_dm_history_phrase(normalized_text),
        evidence_text="原文直接出现“有明确的 DM 病史/糖尿病类型”表述",
        reason="根据原文中的明确糖尿病病史表述，按字面兜底判为 positive。",
        trace=trace,
    )
    _apply_field_fallback(
        effective_data,
        "causal_relation_dm_and_kidney_change",
        _has_dkd_causal_phrase(normalized_text),
        evidence_text="原文直接出现“与尿蛋白、肾功能变化存在因果关系”表述",
        reason="根据原文中的因果关系表述，按字面兜底判为 positive。",
        trace=trace,
    )
    _apply_field_fallback(
        effective_data,
        "other_glomerular_or_systemic_disease_excluded",
        _has_dkd_exclusion_phrase(normalized_text),
        evidence_text="原文直接出现“排除其他原发性、继发性肾小球疾病与系统性疾病”表述",
        reason="根据原文中的排除表述，按字面兜底判为 positive。",
        trace=trace,
    )

    albuminuria_clause_hit = _has_dkd_albuminuria_clause(normalize_matching_text(clinical_diagnosis))
    for field_name, evidence_text, reason in [
        ("uacr_ge_30", "原文直接出现“UACR≥30 mg/g 或 UAER≥30 mg/24 h”标准短语", "根据 DKD 诊断条款原文，按字面兜底视为白蛋白尿分支阳性。"),
        ("uaer_ge_30", "原文直接出现“UACR≥30 mg/g 或 UAER≥30 mg/24 h”标准短语", "根据 DKD 诊断条款原文，按字面兜底视为白蛋白尿分支阳性。"),
        ("repeat_test_3_to_6_months_2_of_3_positive", "原文直接出现“3-6 个月内重复检查，3 次中有 2 次达标”表述", "根据 DKD 诊断条款原文，按字面兜底视为复查条件满足。"),
        ("infection_or_other_interference_excluded", "原文直接出现“排除感染等其他干扰因素”表述", "根据 DKD 诊断条款原文，按字面兜底视为已排除干扰因素。"),
    ]:
        _apply_field_fallback(
            effective_data,
            field_name,
            albuminuria_clause_hit,
            evidence_text=evidence_text,
            reason=reason,
            trace=trace,
        )

    _apply_field_fallback(
        effective_data,
        "egfr_lt_60_over_3_months",
        _has_egfr_over_3_months_clause(normalize_matching_text(clinical_diagnosis)),
        evidence_text="原文直接出现“eGFR<60 且 3 个月以上”标准短语",
        reason="根据 DKD 诊断条款原文，按字面兜底视为 eGFR 分支满足。",
        trace=trace,
    )

    return effective_data


def _apply_ckd_text_fallbacks(data: Dict[str, Any], patient_text: str, trace: List[str]) -> Dict[str, Any]:
    """对 CKD 抽取结果应用原文短语兜底规则。"""

    effective_data = {key: clone_field(value) if isinstance(value, dict) else value for key, value in data.items()}
    clinical_diagnosis = extract_clinical_diagnosis_text(patient_text)
    normalized_clinical = normalize_matching_text(clinical_diagnosis)

    _apply_field_fallback(
        effective_data,
        "albuminuria",
        _has_ckd_albuminuria_phrase(normalized_clinical),
        evidence_text="原文直接出现“UACR≥30 mg/g 或 UAER≥30 mg/24 h”标准短语",
        reason="根据 CKD 相关阈值表述，按字面兜底视为白蛋白尿阳性。",
        trace=trace,
    )
    _apply_field_fallback(
        effective_data,
        "egfr_lt_60",
        bool(EGFR_LOW_PATTERN.search(normalized_clinical)),
        evidence_text="原文直接出现“eGFR<60”表述",
        reason="根据临床诊断中的 eGFR 阈值表述，按字面兜底判为 positive。",
        trace=trace,
    )
    _apply_field_fallback(
        effective_data,
        "urine_sediment_abnormality",
        "尿沉渣异常" in clinical_diagnosis,
        evidence_text="原文直接出现“尿沉渣异常”表述",
        reason="根据临床诊断中的尿沉渣异常表述，按字面兜底判为 positive。",
        trace=trace,
    )
    _apply_field_fallback(
        effective_data,
        "duration_over_3_months",
        _has_ckd_duration_phrase(clinical_diagnosis),
        evidence_text="原文临床诊断中直接给出病程或“3个月以上”表述",
        reason="根据临床诊断中的病程信息，按字面兜底视为持续时间超过 3 个月。",
        trace=trace,
    )

    return effective_data


def apply_text_fallbacks(disease_code: str, extracted_data: Dict[str, Any], patient_text: str) -> Tuple[Dict[str, Any], List[str]]:
    """按疾病类型应用原文短语兜底规则。"""

    fallback_trace: List[str] = []
    if not patient_text.strip():
        return extracted_data, fallback_trace

    if disease_code == "DKD":
        return _apply_dkd_text_fallbacks(extracted_data, patient_text, fallback_trace), fallback_trace
    if disease_code == "CKD":
        return _apply_ckd_text_fallbacks(extracted_data, patient_text, fallback_trace), fallback_trace
    return extracted_data, fallback_trace


def evaluate_dkd_albuminuria_branch(
    data: Dict[str, Any],
    missing_items: List[str],
    conflict_items: List[str],
) -> Tuple[str, str]:
    """判断 DKD 的白蛋白尿分支是否成立。"""

    uacr = get_field(data, "uacr_ge_30")
    uaer = get_field(data, "uaer_ge_30")
    repeat_test = get_field(data, "repeat_test_3_to_6_months_2_of_3_positive")
    interference = get_field(data, "infection_or_other_interference_excluded")

    for field_name, field_value in [
        ("uacr_ge_30", uacr),
        ("uaer_ge_30", uaer),
        ("repeat_test_3_to_6_months_2_of_3_positive", repeat_test),
        ("infection_or_other_interference_excluded", interference),
    ]:
        mark_missing_or_conflict(field_name, field_value, missing_items, conflict_items)

    has_albuminuria = normalize_field_status(uacr) == STATUS_POSITIVE or normalize_field_status(uaer) == STATUS_POSITIVE
    albuminuria_refuted = normalize_field_status(uacr) == STATUS_NEGATIVE and normalize_field_status(uaer) == STATUS_NEGATIVE
    repeat_positive = normalize_field_status(repeat_test) == STATUS_POSITIVE
    repeat_negative = normalize_field_status(repeat_test) == STATUS_NEGATIVE
    interference_positive = normalize_field_status(interference) == STATUS_POSITIVE
    interference_negative = normalize_field_status(interference) == STATUS_NEGATIVE

    if has_albuminuria and repeat_positive and interference_positive:
        return STATUS_POSITIVE, "白蛋白尿分支满足。"
    if albuminuria_refuted or repeat_negative or interference_negative:
        return STATUS_NEGATIVE, "白蛋白尿分支存在明确反证。"
    if STATUS_CONFLICT in {
        normalize_field_status(uacr),
        normalize_field_status(uaer),
        normalize_field_status(repeat_test),
        normalize_field_status(interference),
    }:
        return STATUS_CONFLICT, "白蛋白尿分支存在冲突信息。"
    return STATUS_UNKNOWN, "白蛋白尿分支信息不足。"


def _format_dkd_reason(
    final_label: str,
    positive_branches: List[str],
    negative_prerequisites: List[str],
) -> str:
    """把 DKD 规则结果整理成简洁 final_reason。"""

    if final_label == LABEL_MATCH:
        if positive_branches:
            return f"DKD 必要前提满足，且 {_join_labels(positive_branches)} 成立。"
        return "DKD 必要前提满足，且至少 1 条 DKD 分支成立。"
    if final_label == LABEL_NO:
        if negative_prerequisites:
            return f"DKD 关键前提不满足：{_join_labels(negative_prerequisites)}。"
        return "DKD 必要前提满足，但白蛋白尿分支, eGFR 分支, 肾活检分支均不成立。"
    return "DKD 相关信息不完整，暂时只能判定为信息不足。"


def judge_dkd(data: Dict[str, Any], patient_text: str = "") -> RuleDecision:
    """根据 DKD 规则做最终判定。"""

    trace: List[str] = []
    missing_items: List[str] = []
    conflict_items: List[str] = []

    effective_data, fallback_trace = apply_text_fallbacks("DKD", data, patient_text)
    trace.extend(fallback_trace)

    dm_history = get_field(effective_data, "dm_history_or_dm_diagnosis")
    causal_relation = get_field(effective_data, "causal_relation_dm_and_kidney_change")
    exclusion = get_field(effective_data, "other_glomerular_or_systemic_disease_excluded")
    egfr_branch = get_field(effective_data, "egfr_lt_60_over_3_months")
    biopsy_branch = get_field(effective_data, "renal_biopsy_consistent_with_dkd")

    for field_name, field_value in [
        ("dm_history_or_dm_diagnosis", dm_history),
        ("causal_relation_dm_and_kidney_change", causal_relation),
        ("other_glomerular_or_systemic_disease_excluded", exclusion),
        ("egfr_lt_60_over_3_months", egfr_branch),
        ("renal_biopsy_consistent_with_dkd", biopsy_branch),
    ]:
        mark_missing_or_conflict(field_name, field_value, missing_items, conflict_items)
        trace.append(summarize_field(field_name, field_value))

    albuminuria_status, albuminuria_reason = evaluate_dkd_albuminuria_branch(effective_data, missing_items, conflict_items)
    trace.append(f"D1_albuminuria_branch: status={albuminuria_status}; reason={albuminuria_reason}")

    dm_positive = normalize_field_status(dm_history) == STATUS_POSITIVE
    causal_positive = normalize_field_status(causal_relation) == STATUS_POSITIVE
    exclusion_positive = normalize_field_status(exclusion) == STATUS_POSITIVE

    negative_prerequisites: List[str] = []
    if normalize_field_status(dm_history) == STATUS_NEGATIVE:
        negative_prerequisites.append("DM 病史/诊断")
    if normalize_field_status(causal_relation) == STATUS_NEGATIVE:
        negative_prerequisites.append("因果关系")
    if normalize_field_status(exclusion) == STATUS_NEGATIVE:
        negative_prerequisites.append("排除其他疾病")

    branch_positive_map = {
        "D1_albuminuria_branch": albuminuria_status == STATUS_POSITIVE,
        "D2_egfr_branch": normalize_field_status(egfr_branch) == STATUS_POSITIVE,
        "D3_biopsy_branch": normalize_field_status(biopsy_branch) == STATUS_POSITIVE,
    }
    positive_branches = [label for branch_id, label in DKD_BRANCH_LABELS.items() if branch_positive_map[branch_id]]

    branch_all_negative = (
        albuminuria_status == STATUS_NEGATIVE
        and normalize_field_status(egfr_branch) == STATUS_NEGATIVE
        and normalize_field_status(biopsy_branch) == STATUS_NEGATIVE
    )

    if dm_positive and causal_positive and exclusion_positive and positive_branches:
        return RuleDecision(
            final_label=LABEL_MATCH,
            final_reason=_format_dkd_reason(LABEL_MATCH, positive_branches, negative_prerequisites),
            rule_trace=trace,
            missing_items=unique_items(missing_items),
            conflict_items=unique_items(conflict_items),
        )

    if negative_prerequisites:
        return RuleDecision(
            final_label=LABEL_NO,
            final_reason=_format_dkd_reason(LABEL_NO, positive_branches, negative_prerequisites),
            rule_trace=trace,
            missing_items=unique_items(missing_items),
            conflict_items=unique_items(conflict_items),
        )

    if dm_positive and causal_positive and exclusion_positive and branch_all_negative:
        return RuleDecision(
            final_label=LABEL_NO,
            final_reason=_format_dkd_reason(LABEL_NO, positive_branches, negative_prerequisites),
            rule_trace=trace,
            missing_items=unique_items(missing_items),
            conflict_items=unique_items(conflict_items),
        )

    return RuleDecision(
        final_label=LABEL_INSUFFICIENT,
        final_reason=_format_dkd_reason(LABEL_INSUFFICIENT, positive_branches, negative_prerequisites),
        rule_trace=trace,
        missing_items=unique_items(missing_items),
        conflict_items=unique_items(conflict_items),
    )


def _format_ckd_reason(
    final_label: str,
    positive_sources: List[str],
    duration_negative: bool,
) -> str:
    """把 CKD 规则结果整理成简洁 final_reason。"""

    if final_label == LABEL_MATCH:
        if positive_sources:
            return f"满足 CKD 标准，成立来源：{_join_labels(positive_sources)}。"
        return "满足 CKD 标准，存在明确肾损伤证据或 eGFR 分支成立。"
    if final_label == LABEL_NO:
        if positive_sources and duration_negative:
            return f"CKD 不符合：虽有 {_join_labels(positive_sources)}，但持续时间不满足 3 个月。"
        return "不满足 CKD 标准，未见明确肾损伤标志，且 eGFR 分支不成立。"
    return "CKD 证据存在缺口，尤其是持续时间或关键检查结果不足。"


def judge_ckd(data: Dict[str, Any], patient_text: str = "") -> RuleDecision:
    """根据 CKD 规则做最终判定。"""

    trace: List[str] = []
    missing_items: List[str] = []
    conflict_items: List[str] = []

    effective_data, fallback_trace = apply_text_fallbacks("CKD", data, patient_text)
    trace.extend(fallback_trace)

    abnormal_fields = [
        "albuminuria",
        "urine_sediment_abnormality",
        "tubular_disease_or_tubular_related_lesion",
        "histology_abnormality",
        "imaging_structural_abnormality",
        "kidney_transplant_history",
        "egfr_lt_60",
    ]

    abnormal_statuses: List[str] = []
    positive_sources: List[str] = []
    for field_name in abnormal_fields:
        field_value = get_field(effective_data, field_name)
        field_status = normalize_field_status(field_value)
        abnormal_statuses.append(field_status)
        if field_status == STATUS_POSITIVE:
            positive_sources.append(CKD_SOURCE_LABELS[field_name])
        mark_missing_or_conflict(field_name, field_value, missing_items, conflict_items)
        trace.append(summarize_field(field_name, field_value))

    duration_field = get_field(effective_data, "duration_over_3_months")
    duration_status = normalize_field_status(duration_field)
    mark_missing_or_conflict("duration_over_3_months", duration_field, missing_items, conflict_items)
    trace.append(summarize_field("duration_over_3_months", duration_field))

    has_abnormality = any(status == STATUS_POSITIVE for status in abnormal_statuses)
    all_abnormality_negative = all(status == STATUS_NEGATIVE for status in abnormal_statuses)

    if has_abnormality and duration_status == STATUS_POSITIVE:
        return RuleDecision(
            final_label=LABEL_MATCH,
            final_reason=_format_ckd_reason(LABEL_MATCH, positive_sources, duration_negative=False),
            rule_trace=trace,
            missing_items=unique_items(missing_items),
            conflict_items=unique_items(conflict_items),
        )

    if has_abnormality and duration_status == STATUS_NEGATIVE:
        return RuleDecision(
            final_label=LABEL_NO,
            final_reason=_format_ckd_reason(LABEL_NO, positive_sources, duration_negative=True),
            rule_trace=trace,
            missing_items=unique_items(missing_items),
            conflict_items=unique_items(conflict_items),
        )

    if all_abnormality_negative:
        return RuleDecision(
            final_label=LABEL_NO,
            final_reason=_format_ckd_reason(LABEL_NO, positive_sources, duration_negative=False),
            rule_trace=trace,
            missing_items=unique_items(missing_items),
            conflict_items=unique_items(conflict_items),
        )

    return RuleDecision(
        final_label=LABEL_INSUFFICIENT,
        final_reason=_format_ckd_reason(LABEL_INSUFFICIENT, positive_sources, duration_negative=False),
        rule_trace=trace,
        missing_items=unique_items(missing_items),
        conflict_items=unique_items(conflict_items),
    )


def evaluate_acute_heart_failure(
    data: Dict[str, Any],
    missing_items: List[str],
    conflict_items: List[str],
    trace: List[str],
) -> str:
    """判断急性心衰成分。"""

    required_fields = [
        "acute_hf_onset_rapid",
        "acute_hf_typical_symptoms",
        "acute_hf_typical_signs",
        "acute_hf_bnp_or_ntprobnp_threshold_met",
        "acute_hf_chest_xray_support",
    ]
    statuses: List[str] = []
    for field_name in required_fields:
        field_value = get_field(data, field_name)
        status = normalize_field_status(field_value)
        statuses.append(status)
        mark_missing_or_conflict(field_name, field_value, missing_items, conflict_items)
        trace.append(summarize_field(field_name, field_value))

    if all(status == STATUS_POSITIVE for status in statuses):
        return STATUS_POSITIVE
    if all(status == STATUS_NEGATIVE for status in statuses):
        return STATUS_NEGATIVE
    if STATUS_CONFLICT in statuses:
        return STATUS_CONFLICT
    return STATUS_UNKNOWN


def evaluate_chronic_heart_failure(
    data: Dict[str, Any],
    missing_items: List[str],
    conflict_items: List[str],
    trace: List[str],
) -> str:
    """判断慢性心衰成分。"""

    required_fields = [
        "chronic_hf_symptoms",
        "chronic_hf_signs",
        "chronic_hf_bnp_or_ntprobnp_support",
        "chronic_hf_echo_support",
    ]
    statuses: List[str] = []
    for field_name in required_fields:
        field_value = get_field(data, field_name)
        status = normalize_field_status(field_value)
        statuses.append(status)
        mark_missing_or_conflict(field_name, field_value, missing_items, conflict_items)
        trace.append(summarize_field(field_name, field_value))

    if all(status == STATUS_POSITIVE for status in statuses):
        return STATUS_POSITIVE
    if all(status == STATUS_NEGATIVE for status in statuses):
        return STATUS_NEGATIVE
    if STATUS_CONFLICT in statuses:
        return STATUS_CONFLICT
    return STATUS_UNKNOWN


def evaluate_acute_kidney_injury(
    data: Dict[str, Any],
    missing_items: List[str],
    conflict_items: List[str],
    trace: List[str],
) -> str:
    """判断 AKI 成分。"""

    scr_48h = get_field(data, "aki_scr_increase_48h_ge_26_5")
    scr_7d = get_field(data, "aki_scr_increase_7d_ge_1_5x")
    urine_output = get_field(data, "aki_urine_output_lt_0_5_for_6h")
    baseline_or_oliguria = get_field(data, "aki_baseline_scr_known_or_oliguria_present")
    urine_creatinine = get_field(data, "urine_creatinine_excretion_decrease")

    for field_name, field_value in [
        ("aki_scr_increase_48h_ge_26_5", scr_48h),
        ("aki_scr_increase_7d_ge_1_5x", scr_7d),
        ("aki_urine_output_lt_0_5_for_6h", urine_output),
        ("aki_baseline_scr_known_or_oliguria_present", baseline_or_oliguria),
        ("urine_creatinine_excretion_decrease", urine_creatinine),
    ]:
        mark_missing_or_conflict(field_name, field_value, missing_items, conflict_items)
        trace.append(summarize_field(field_name, field_value))

    if normalize_field_status(urine_output) == STATUS_POSITIVE:
        return STATUS_POSITIVE

    has_scr_positive = normalize_field_status(scr_48h) == STATUS_POSITIVE or normalize_field_status(scr_7d) == STATUS_POSITIVE
    if has_scr_positive and normalize_field_status(baseline_or_oliguria) == STATUS_POSITIVE:
        return STATUS_POSITIVE
    if has_scr_positive and normalize_field_status(baseline_or_oliguria) == STATUS_NEGATIVE:
        return STATUS_NEGATIVE
    if STATUS_CONFLICT in {
        normalize_field_status(scr_48h),
        normalize_field_status(scr_7d),
        normalize_field_status(urine_output),
        normalize_field_status(baseline_or_oliguria),
    }:
        return STATUS_CONFLICT
    if (
        normalize_field_status(scr_48h) == STATUS_NEGATIVE
        and normalize_field_status(scr_7d) == STATUS_NEGATIVE
        and normalize_field_status(urine_output) == STATUS_NEGATIVE
        and normalize_field_status(urine_creatinine) != STATUS_POSITIVE
    ):
        return STATUS_NEGATIVE
    return STATUS_UNKNOWN


def evaluate_chronic_kidney_failure(
    data: Dict[str, Any],
    missing_items: List[str],
    conflict_items: List[str],
    trace: List[str],
) -> str:
    """判断慢性肾衰竭成分。"""

    ckd_history = get_field(data, "chronic_kidney_failure_ckd_history")
    supportive_fields = [
        "chronic_kidney_failure_long_term_nocturia",
        "chronic_kidney_failure_moderate_severe_anemia_without_bleeding",
        "chronic_kidney_failure_hyperphosphatemia",
        "chronic_kidney_failure_hypocalcemia_with_ipth_elevated",
        "chronic_kidney_failure_bilateral_small_kidneys_ultrasound",
        "chronic_kidney_failure_exception_disease_present",
    ]

    mark_missing_or_conflict("chronic_kidney_failure_ckd_history", ckd_history, missing_items, conflict_items)
    trace.append(summarize_field("chronic_kidney_failure_ckd_history", ckd_history))

    supportive_statuses: List[str] = []
    for field_name in supportive_fields:
        field_value = get_field(data, field_name)
        field_status = normalize_field_status(field_value)
        supportive_statuses.append(field_status)
        mark_missing_or_conflict(field_name, field_value, missing_items, conflict_items)
        trace.append(summarize_field(field_name, field_value))

    if normalize_field_status(ckd_history) == STATUS_POSITIVE and any(status == STATUS_POSITIVE for status in supportive_statuses):
        return STATUS_POSITIVE
    if normalize_field_status(ckd_history) == STATUS_NEGATIVE and all(status == STATUS_NEGATIVE for status in supportive_statuses):
        return STATUS_NEGATIVE
    if STATUS_CONFLICT in [normalize_field_status(ckd_history), *supportive_statuses]:
        return STATUS_CONFLICT
    return STATUS_UNKNOWN


def _format_crs_reason(final_label: str, cardiac_source: str, renal_source: str) -> str:
    """把 CRS 规则结果整理成简洁 final_reason。"""

    if final_label == LABEL_MATCH:
        return f"满足 CRS 标准，成立来源：{cardiac_source} + {renal_source}。"
    if final_label == LABEL_NO:
        return "CRS 不符合：心脏成分或肾脏成分存在明确反证。"
    return "CRS 证据存在缺口，心脏成分或肾脏成分尚不能完全确认。"


def judge_crs(data: Dict[str, Any]) -> RuleDecision:
    """根据 CRS 操作化规则做最终判定。"""

    trace: List[str] = []
    missing_items: List[str] = []
    conflict_items: List[str] = []

    acute_hf_status = evaluate_acute_heart_failure(data, missing_items, conflict_items, trace)
    chronic_hf_status = evaluate_chronic_heart_failure(data, missing_items, conflict_items, trace)
    cardiac_status = (
        STATUS_POSITIVE
        if STATUS_POSITIVE in {acute_hf_status, chronic_hf_status}
        else STATUS_NEGATIVE
        if acute_hf_status == STATUS_NEGATIVE and chronic_hf_status == STATUS_NEGATIVE
        else STATUS_CONFLICT
        if STATUS_CONFLICT in {acute_hf_status, chronic_hf_status}
        else STATUS_UNKNOWN
    )
    trace.append(f"cardiac_component_overall: status={cardiac_status}")

    aki_status = evaluate_acute_kidney_injury(data, missing_items, conflict_items, trace)
    chronic_kidney_status = evaluate_chronic_kidney_failure(data, missing_items, conflict_items, trace)
    renal_status = (
        STATUS_POSITIVE
        if STATUS_POSITIVE in {aki_status, chronic_kidney_status}
        else STATUS_NEGATIVE
        if aki_status == STATUS_NEGATIVE and chronic_kidney_status == STATUS_NEGATIVE
        else STATUS_CONFLICT
        if STATUS_CONFLICT in {aki_status, chronic_kidney_status}
        else STATUS_UNKNOWN
    )
    trace.append(f"renal_component_overall: status={renal_status}")

    cardiac_source = "急性心衰" if acute_hf_status == STATUS_POSITIVE else "慢性心衰" if chronic_hf_status == STATUS_POSITIVE else "心脏成分"
    renal_source = "急性肾损伤" if aki_status == STATUS_POSITIVE else "慢性肾衰竭" if chronic_kidney_status == STATUS_POSITIVE else "肾脏成分"

    if cardiac_status == STATUS_POSITIVE and renal_status == STATUS_POSITIVE:
        return RuleDecision(
            final_label=LABEL_MATCH,
            final_reason=_format_crs_reason(LABEL_MATCH, cardiac_source, renal_source),
            rule_trace=trace,
            missing_items=unique_items(missing_items),
            conflict_items=unique_items(conflict_items),
        )

    if cardiac_status == STATUS_NEGATIVE or renal_status == STATUS_NEGATIVE:
        return RuleDecision(
            final_label=LABEL_NO,
            final_reason=_format_crs_reason(LABEL_NO, cardiac_source, renal_source),
            rule_trace=trace,
            missing_items=unique_items(missing_items),
            conflict_items=unique_items(conflict_items),
        )

    return RuleDecision(
        final_label=LABEL_INSUFFICIENT,
        final_reason=_format_crs_reason(LABEL_INSUFFICIENT, cardiac_source, renal_source),
        rule_trace=trace,
        missing_items=unique_items(missing_items),
        conflict_items=unique_items(conflict_items),
    )


def judge_by_disease(disease_code: str, extracted_data: Dict[str, Any], patient_text: str = "") -> RuleDecision:
    """根据疾病代码，把抽取结果分发到对应规则函数。"""

    disease_code = coerce_text(disease_code).upper()
    if disease_code == "DKD":
        return judge_dkd(extracted_data, patient_text=patient_text)
    if disease_code == "CKD":
        return judge_ckd(extracted_data, patient_text=patient_text)
    if disease_code == "CRS":
        return judge_crs(extracted_data)
    raise ValueError(f"不支持的疾病代码: {disease_code}")
