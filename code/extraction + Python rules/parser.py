"""模型输出解析与抽取结果规整。

这个模块负责两件事：
1. 尽量鲁棒地把 LLM 返回文本修复并解析成 JSON；
2. 把抽取结果补齐成规则层可以稳定消费的统一结构。
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from config import SUPPORTED_DISEASES
from utils import coerce_string_list, coerce_text


FIELD_STATUS_ALIASES = {
    "positive": "positive",
    "supported": "positive",
    "yes": "positive",
    "negative": "negative",
    "no": "negative",
    "unknown": "unknown",
    "uncertain": "unknown",
    "missing": "unknown",
    "conflict": "conflict",
    "contradictory": "conflict",
}

EXTRACTION_FIELD_SPECS: Dict[str, List[Tuple[str, bool]]] = {
    "DKD": [
        ("dm_history_or_dm_diagnosis", False),
        ("causal_relation_dm_and_kidney_change", False),
        ("other_glomerular_or_systemic_disease_excluded", False),
        ("uacr_ge_30", True),
        ("uaer_ge_30", True),
        ("repeat_test_3_to_6_months_2_of_3_positive", False),
        ("infection_or_other_interference_excluded", False),
        ("egfr_lt_60_over_3_months", True),
        ("renal_biopsy_consistent_with_dkd", False),
    ],
    "CKD": [
        ("albuminuria", True),
        ("urine_sediment_abnormality", False),
        ("tubular_disease_or_tubular_related_lesion", False),
        ("histology_abnormality", False),
        ("imaging_structural_abnormality", False),
        ("kidney_transplant_history", False),
        ("egfr_lt_60", True),
        ("duration_over_3_months", False),
    ],
    "CRS": [
        ("acute_hf_onset_rapid", False),
        ("acute_hf_typical_symptoms", False),
        ("acute_hf_typical_signs", False),
        ("acute_hf_bnp_or_ntprobnp_threshold_met", False),
        ("acute_hf_chest_xray_support", False),
        ("chronic_hf_symptoms", False),
        ("chronic_hf_signs", False),
        ("chronic_hf_bnp_or_ntprobnp_support", False),
        ("chronic_hf_echo_support", False),
        ("aki_scr_increase_48h_ge_26_5", False),
        ("aki_scr_increase_7d_ge_1_5x", False),
        ("aki_urine_output_lt_0_5_for_6h", False),
        ("aki_baseline_scr_known_or_oliguria_present", False),
        ("urine_creatinine_excretion_decrease", False),
        ("chronic_kidney_failure_ckd_history", False),
        ("chronic_kidney_failure_long_term_nocturia", False),
        ("chronic_kidney_failure_moderate_severe_anemia_without_bleeding", False),
        ("chronic_kidney_failure_hyperphosphatemia", False),
        ("chronic_kidney_failure_hypocalcemia_with_ipth_elevated", False),
        ("chronic_kidney_failure_bilateral_small_kidneys_ultrasound", False),
        ("chronic_kidney_failure_exception_disease_present", False),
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
    """向后查看下一个非空白字符。

    这个函数用于判断当前双引号是不是“真正的字符串结束符”。
    例如：
    - `"key"` 后面通常接 `:`，说明这里是结束引号；
    - `"2 型糖尿病"` 这种夹在字符串中的裸引号，后面往往接中文或数字，
      这类引号更像是“内容的一部分”，我们会优先把它转义。
    """

    for index in range(start_index, len(text)):
        if not text[index].isspace():
            return text[index]
    return None


def _extract_lenient_json_region(text: str) -> str:
    """尽量宽容地提取第一个 JSON 片段。

    与普通括号匹配不同，这里对字符串内部的裸双引号更宽容：
    如果双引号后面不是常见的 JSON 分隔符，就把它当作字符串内容，
    而不是字符串结束符。这样可以更稳定地从坏 JSON 里截出主体。
    """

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
    """修复常见的坏 JSON 字符串问题。

    当前重点修复两类问题：
    1. 字符串内部出现未转义的英文双引号；
    2. 字符串内部出现原始换行、回车、制表符。
    """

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
    """扫描文本当前的 JSON 状态。

    返回：
    - 尚未闭合的括号栈；
    - 是否仍在字符串内部；
    - 最后一个“安全截断点”。

    安全截断点通常是：
    - 一个逗号，表示当前成员已经完整结束；
    - 一个右括号，表示当前对象/数组已经完整结束。
    当输出被截断时，我们可以回退到这个位置再补齐闭合括号。
    """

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
    """把明显截断的尾巴裁掉，尽量保留前面完整的 JSON 成员。"""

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
    """为不完整 JSON 自动补齐缺失的引号、花括号和方括号。"""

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
    """按从保守到激进的顺序生成多个 JSON 候选文本。"""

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
    """用两种模式尝试解析 JSON。"""

    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        # strict=False 对控制字符更宽容，适合做最后一层轻度兜底。
        decoder = json.JSONDecoder(strict=False)
        return decoder.decode(candidate)


def parse_model_json(raw_text: str) -> Any:
    """尽量鲁棒地把模型输出文本解析成 Python 对象。"""

    cleaned_text = strip_code_fences(raw_text)
    parsing_errors: List[str] = []
    snippet = cleaned_text[:500].replace("\n", "\\n")

    try:
        candidates = list(_iter_json_candidates(cleaned_text))
    except Exception as exc:  # noqa: BLE001 - 这里统一包装错误信息
        raise ValueError(f"无法把模型输出解析为 JSON。原始错误: {exc}；输出片段: {snippet}") from exc

    for candidate in candidates:
        try:
            return _json_loads_lenient(candidate)
        except Exception as exc:  # noqa: BLE001 - 这里需要收集所有候选失败原因
            parsing_errors.append(str(exc))

    error_text = " | ".join(parsing_errors[:3]) if parsing_errors else "未生成任何可解析候选"
    raise ValueError(f"无法把模型输出解析为 JSON。原始错误: {error_text}；输出片段: {snippet}")


def normalize_field_status(status: Any) -> str:
    """把字段状态统一为 positive/negative/unknown/conflict。"""

    normalized = FIELD_STATUS_ALIASES.get(str(status or "").strip().lower())
    if normalized:
        return normalized
    return "unknown"


def build_default_field(has_unit: bool = False) -> Dict[str, Any]:
    """构造一个默认的“未知字段对象”。"""

    field_object: Dict[str, Any] = {
        "status": "unknown",
        "value": None,
        "evidence": [],
        "reason": "模型未明确返回该字段，已自动补为 unknown。",
    }
    if has_unit:
        field_object["unit"] = None
    return field_object


def normalize_field_object(field_value: Any, has_unit: bool = False) -> Dict[str, Any]:
    """把单个抽取字段规整成统一结构。"""

    default_field = build_default_field(has_unit=has_unit)

    if not isinstance(field_value, dict):
        return default_field

    normalized_field = {
        "status": normalize_field_status(field_value.get("status")),
        "value": field_value.get("value"),
        "evidence": coerce_string_list(field_value.get("evidence")),
        "reason": coerce_text(field_value.get("reason")) or "模型未提供 reason。",
    }
    if has_unit:
        normalized_field["unit"] = field_value.get("unit")
    return normalized_field


def normalize_extraction_payload(payload: Any, patient_id: str, disease_name: str) -> Dict[str, Any]:
    """把抽取结果修复成统一、完整、可供规则层使用的结构。"""

    if not isinstance(payload, dict):
        raise ValueError("抽取结果必须是 JSON 对象。")

    normalized_disease_name = coerce_text(payload.get("disease_name")) or disease_name
    if normalized_disease_name not in SUPPORTED_DISEASES:
        normalized_disease_name = disease_name
    if normalized_disease_name not in SUPPORTED_DISEASES:
        raise ValueError(f"disease_name 非法: {payload.get('disease_name')}")

    normalized_payload: Dict[str, Any] = {
        "patient_id": coerce_text(payload.get("patient_id")) or patient_id,
        "disease_name": normalized_disease_name,
        "notes": coerce_string_list(payload.get("notes")),
    }

    for field_name, has_unit in EXTRACTION_FIELD_SPECS[normalized_disease_name]:
        normalized_payload[field_name] = normalize_field_object(payload.get(field_name), has_unit=has_unit)

    return normalized_payload
