"""模型输出解析与 direct classification 结果规整。"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from config import SUPPORTED_DISEASES
from utils import coerce_string_list, coerce_text


FINAL_LABEL_ALIASES = {
    "符合": "符合",
    "满足": "符合",
    "支持": "符合",
    "信息不足": "信息不足",
    "无法判断": "信息不足",
    "不确定": "信息不足",
    "不符合": "不符合",
    "不满足": "不符合",
    "不支持": "不符合",
}

JUDGMENT_ALIASES = dict(FINAL_LABEL_ALIASES)

CRS_SUBTYPE_VALUES = {
    "acute_cardiac_plus_acute_renal",
    "acute_cardiac_plus_chronic_renal",
    "chronic_cardiac_plus_acute_renal",
    "chronic_cardiac_plus_chronic_renal",
    "indeterminate",
}

EXPECTED_CRITERIA: Dict[str, List[Dict[str, str]]] = {
    "DKD": [
        {"criterion_id": "A_dm_history_or_diagnosis", "criterion_text": "是否有明确糖尿病病史或诊断"},
        {"criterion_id": "B_causal_relation", "criterion_text": "是否有糖尿病与肾损害存在因果关系的证据"},
        {"criterion_id": "C_exclusion_of_other_diseases", "criterion_text": "是否排除其他原发性/继发性肾小球疾病与系统性疾病"},
        {"criterion_id": "D1_albuminuria_branch", "criterion_text": "是否满足白蛋白尿分支"},
        {"criterion_id": "D2_egfr_branch", "criterion_text": "是否满足 eGFR<60 且持续超过 3 个月分支"},
        {"criterion_id": "D3_biopsy_branch", "criterion_text": "是否满足肾活检分支"},
    ],
    "CKD": [
        {"criterion_id": "A1_albuminuria", "criterion_text": "是否存在白蛋白尿"},
        {"criterion_id": "A2_urine_sediment_abnormality", "criterion_text": "是否存在尿沉渣异常"},
        {"criterion_id": "A3_tubular_related_lesion", "criterion_text": "是否存在肾小管相关病变"},
        {"criterion_id": "A4_histology_abnormality", "criterion_text": "是否存在组织学异常"},
        {"criterion_id": "A5_imaging_structural_abnormality", "criterion_text": "是否存在影像学结构异常"},
        {"criterion_id": "A6_kidney_transplant_history", "criterion_text": "是否存在肾移植病史"},
        {"criterion_id": "B_egfr_lt_60", "criterion_text": "是否存在 eGFR<60"},
        {"criterion_id": "C_duration_over_3_months", "criterion_text": "上述异常是否持续超过 3 个月"},
    ],
    "CRS": [
        {"criterion_id": "A1_acute_heart_failure", "criterion_text": "是否满足急性心衰成分"},
        {"criterion_id": "A2_chronic_heart_failure", "criterion_text": "是否满足慢性心衰成分"},
        {"criterion_id": "B1_acute_kidney_injury", "criterion_text": "是否满足急性肾损伤成分"},
        {"criterion_id": "B2_chronic_kidney_failure", "criterion_text": "是否满足慢性肾衰竭成分"},
        {"criterion_id": "C_cardiac_component_overall", "criterion_text": "心脏成分总体是否成立"},
        {"criterion_id": "D_renal_component_overall", "criterion_text": "肾脏成分总体是否成立"},
    ],
}

JSON_STRING_END_CHARS = {",", "}", "]", ":"}


def strip_code_fences(raw_text: str) -> str:
    """去掉常见的 Markdown ```json 包裹。"""

    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    return text


def _find_first_json_start(text: str) -> int:
    """找到第一个 JSON 对象或数组的起始位置。"""

    for index, char in enumerate(text):
        if char in "{[":
            return index
    raise ValueError("模型输出中没有找到 JSON 起始符号。")


def _next_non_whitespace_char(text: str, start_index: int) -> Optional[str]:
    """向后查看下一个非空白字符。"""

    for index in range(start_index, len(text)):
        if not text[index].isspace():
            return text[index]
    return None


def _extract_lenient_json_region(text: str) -> str:
    """宽容地提取第一个 JSON 主体。"""

    start_index = _find_first_json_start(text)
    opening_char = text[start_index]
    stack = [opening_char]
    in_string = False
    escape = False

    for index in range(start_index + 1, len(text)):
        char = text[index]

        if escape:
            escape = False
            continue

        if in_string:
            if char == "\\":
                escape = True
                continue
            if char == '"':
                next_char = _next_non_whitespace_char(text, index + 1)
                if next_char in JSON_STRING_END_CHARS or next_char is None:
                    in_string = False
                continue
            continue

        if char == '"':
            in_string = True
            continue

        if char in "{[":
            stack.append(char)
            continue

        if char in "}]":
            expected = "}" if stack[-1] == "{" else "]"
            if char == expected:
                stack.pop()
                if not stack:
                    return text[start_index : index + 1]

    raise ValueError("模型输出中没有找到完整、平衡的 JSON 对象。")


def find_first_json_object(text: str) -> str:
    """对外暴露的 JSON 提取函数。"""

    return _extract_lenient_json_region(text)


def _escape_unexpected_quotes_and_controls(text: str) -> str:
    """修复常见坏 JSON：未转义双引号、控制字符。"""

    result: List[str] = []
    in_string = False
    escape = False

    for index, char in enumerate(text):
        if escape:
            result.append(char)
            escape = False
            continue

        if in_string:
            if char == "\\":
                result.append(char)
                escape = True
                continue

            if char == '"':
                next_char = _next_non_whitespace_char(text, index + 1)
                if next_char in JSON_STRING_END_CHARS or next_char is None:
                    in_string = False
                    result.append(char)
                else:
                    result.append('\\"')
                continue

            if char == "\n":
                result.append("\\n")
                continue
            if char == "\r":
                continue
            if char == "\t":
                result.append(" ")
                continue

            result.append(char)
            continue

        if char == '"':
            in_string = True
            result.append(char)
            continue

        result.append(char)

    if in_string:
        result.append('"')

    return "".join(result)


def _scan_json_state(text: str) -> Tuple[List[str], bool, Optional[int]]:
    """扫描 JSON 当前状态。"""

    stack: List[str] = []
    in_string = False
    escape = False
    last_safe_cut: Optional[int] = None

    for index, char in enumerate(text):
        if escape:
            escape = False
            continue

        if in_string:
            if char == "\\":
                escape = True
                continue
            if char == '"':
                next_char = _next_non_whitespace_char(text, index + 1)
                if next_char in JSON_STRING_END_CHARS or next_char is None:
                    in_string = False
                continue
            continue

        if char == '"':
            in_string = True
            continue

        if char in "{[":
            stack.append(char)
            continue

        if char in "}]":
            if stack:
                expected = "}" if stack[-1] == "{" else "]"
                if char == expected:
                    stack.pop()
            last_safe_cut = index + 1
            continue

        if char == ",":
            last_safe_cut = index

    return stack, in_string, last_safe_cut


def _trim_to_safe_boundary(text: str) -> str:
    """裁掉明显截断的尾巴。"""

    trimmed = text.rstrip()
    if not trimmed:
        return trimmed

    while trimmed and trimmed[-1] in {":", ","}:
        trimmed = trimmed[:-1].rstrip()

    stack, in_string, last_safe_cut = _scan_json_state(trimmed)
    if not stack and not in_string:
        return trimmed

    if last_safe_cut is None:
        return trimmed

    safe_text = trimmed[:last_safe_cut].rstrip()
    if safe_text.endswith(","):
        safe_text = safe_text[:-1].rstrip()
    return safe_text


def _close_open_json_structures(text: str) -> str:
    """自动补齐未闭合的引号、花括号和方括号。"""

    repaired = text.rstrip()
    stack, in_string, _ = _scan_json_state(repaired)

    if in_string:
        repaired += '"'

    for opener in reversed(stack):
        repaired += "}" if opener == "{" else "]"

    repaired = re.sub(r",(\s*[}\]])", r"\1", repaired)
    return repaired


def _normalize_candidate_start(text: str) -> str:
    """把文本裁剪到第一个 JSON 起始符之后。"""

    start_index = _find_first_json_start(text)
    return text[start_index:].strip()


def _iter_json_candidates(cleaned_text: str) -> Iterable[str]:
    """按从保守到激进的顺序产出多个 JSON 候选。"""

    seen: set[str] = set()

    def push(candidate: str) -> Iterable[str]:
        normalized = candidate.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            yield normalized

    base_text = _normalize_candidate_start(cleaned_text)

    try:
        yield from push(_extract_lenient_json_region(base_text))
    except ValueError:
        pass

    first_brace = cleaned_text.find("{")
    last_brace = cleaned_text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        yield from push(cleaned_text[first_brace : last_brace + 1])

    repaired_text = _escape_unexpected_quotes_and_controls(base_text)
    repaired_text = re.sub(r",(\s*[}\]])", r"\1", repaired_text)

    try:
        yield from push(_extract_lenient_json_region(repaired_text))
    except ValueError:
        pass

    safe_trimmed = _trim_to_safe_boundary(repaired_text)
    yield from push(_close_open_json_structures(safe_trimmed))

    if safe_trimmed != repaired_text:
        yield from push(_close_open_json_structures(repaired_text))


def _json_loads_lenient(candidate: str) -> Any:
    """用标准模式和宽松模式尝试 JSON 解析。"""

    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        decoder = json.JSONDecoder(strict=False)
        return decoder.decode(candidate)


def parse_model_json(raw_text: str) -> Any:
    """尽量鲁棒地把模型输出解析成 Python 对象。"""

    cleaned_text = strip_code_fences(raw_text)
    parsing_errors: List[str] = []
    snippet = cleaned_text[:500].replace("\n", "\\n")

    try:
        candidates = list(_iter_json_candidates(cleaned_text))
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"无法把模型输出解析为 JSON。原始错误: {exc}；输出片段: {snippet}") from exc

    for candidate in candidates:
        try:
            return _json_loads_lenient(candidate)
        except Exception as exc:  # noqa: BLE001
            parsing_errors.append(str(exc))

    error_text = " | ".join(parsing_errors[:3]) if parsing_errors else "未生成任何可解析候选"
    raise ValueError(f"无法把模型输出解析为 JSON。原始错误: {error_text}；输出片段: {snippet}")


def normalize_final_label(value: Any) -> str:
    """把 final_label 统一规整为三分类之一。"""

    text = coerce_text(value)
    return FINAL_LABEL_ALIASES.get(text, "信息不足")


def normalize_judgment(value: Any) -> str:
    """把 criteria_review 中的 judgment 统一规整化。"""

    text = coerce_text(value)
    return JUDGMENT_ALIASES.get(text, "信息不足")


def build_default_criterion(criterion_id: str, criterion_text: str) -> Dict[str, Any]:
    """构建缺失时使用的默认条目。"""

    return {
        "criterion_id": criterion_id,
        "criterion_text": criterion_text,
        "judgment": "信息不足",
        "evidence": [],
        "reason": "模型未明确返回该条标准，已自动补为信息不足。",
    }


def normalize_criterion_item(item: Any, fallback_id: str, fallback_text: str) -> Dict[str, Any]:
    """把单个 criteria_review 条目修正成统一结构。"""

    if not isinstance(item, dict):
        return build_default_criterion(fallback_id, fallback_text)

    return {
        "criterion_id": coerce_text(item.get("criterion_id")) or fallback_id,
        "criterion_text": coerce_text(item.get("criterion_text")) or fallback_text,
        "judgment": normalize_judgment(item.get("judgment")),
        "evidence": coerce_string_list(item.get("evidence")),
        "reason": coerce_text(item.get("reason")) or "模型未给出原因说明。",
    }


def normalize_criteria_review(raw_review: Any, disease_name: str) -> List[Dict[str, Any]]:
    """按预期顺序补齐并规整化 criteria_review。"""

    expected_items = EXPECTED_CRITERIA[disease_name]
    raw_items = raw_review if isinstance(raw_review, list) else []
    raw_by_id = {}

    for item in raw_items:
        if isinstance(item, dict):
            criterion_id = coerce_text(item.get("criterion_id"))
            if criterion_id:
                raw_by_id[criterion_id] = item

    normalized_items: List[Dict[str, Any]] = []
    for expected in expected_items:
        criterion_id = expected["criterion_id"]
        criterion_text = expected["criterion_text"]
        normalized_items.append(
            normalize_criterion_item(
                raw_by_id.get(criterion_id),
                fallback_id=criterion_id,
                fallback_text=criterion_text,
            )
        )

    return normalized_items


def collect_evidence_summary(criteria_review: List[Dict[str, Any]], max_items: int = 6) -> str:
    """从 criteria_review 中聚合简短证据摘要。"""

    evidence_items: List[str] = []
    for item in criteria_review:
        for evidence_text in item.get("evidence", []):
            text = coerce_text(evidence_text)
            if text and text not in evidence_items:
                evidence_items.append(text)
    return " | ".join(evidence_items[:max_items])


def normalize_direct_classification_payload(payload: Any, patient_id: str, disease_name: str) -> Dict[str, Any]:
    """把 direct classification 输出修整成统一、稳定的结构。"""

    if not isinstance(payload, dict):
        raise ValueError("direct classification 结果必须是 JSON 对象。")

    normalized_disease_name = coerce_text(payload.get("disease_name")) or disease_name
    if normalized_disease_name not in SUPPORTED_DISEASES:
        normalized_disease_name = disease_name
    if normalized_disease_name not in SUPPORTED_DISEASES:
        raise ValueError(f"disease_name 非法: {payload.get('disease_name')}")

    criteria_review = normalize_criteria_review(payload.get("criteria_review"), normalized_disease_name)
    final_label = normalize_final_label(payload.get("final_label"))
    final_reason = coerce_text(payload.get("final_reason")) or "模型未给出 final_reason。"
    missing_items = coerce_string_list(payload.get("missing_items"))
    conflict_items = coerce_string_list(payload.get("conflict_items"))
    evidence_summary = coerce_text(payload.get("evidence_summary")) or collect_evidence_summary(criteria_review)

    normalized_payload: Dict[str, Any] = {
        "patient_id": coerce_text(payload.get("patient_id")) or patient_id,
        "disease_name": normalized_disease_name,
        "criteria_review": criteria_review,
        "final_label": final_label,
        "final_reason": final_reason,
        "missing_items": missing_items,
        "conflict_items": conflict_items,
        "evidence_summary": evidence_summary,
    }

    if normalized_disease_name == "CRS":
        final_subtype = coerce_text(payload.get("final_subtype"))
        normalized_payload["final_subtype"] = final_subtype if final_subtype in CRS_SUBTYPE_VALUES else "indeterminate"
    else:
        normalized_payload["final_subtype"] = ""

    return normalized_payload
