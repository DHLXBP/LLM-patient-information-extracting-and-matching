from __future__ import annotations

import json
import logging
import math
import re
import time
import traceback
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

import pandas as pd

from config import KNOWLEDGE_BASE_DIR, RuntimeConfig
from knowledge_base import KnowledgeBase
from llm_client import OpenAICompatibleClient


PATIENT_TEXT_COLUMNS = [
    "Unnamed: 0",
    "姓名",
    "性别",
    "年龄",
    "入院时间",
    "出院时间",
    "家族史",
    "既往史",
    "现病史",
    "刻下症",
    "中医望闻切诊",
    "舌",
    "脉象",
    "西医诊断",
    "中医诊断",
    "证型",
    "北中医疾病类型",
    "病位",
    "病性病机",
    "西医治疗思路",
    "西药用药",
]

CRITERION_FIELD_HINTS = {
    "IN_GENERAL_001_EDEMA_DISEASE": {
        "fields": ["刻下症", "现病史", "中医诊断", "中医望闻切诊", "北中医疾病类型"],
        "focus": "查找水肿、浮肿、可凹陷性水肿、双下肢水肿、全身水肿等直接表述。",
    },
    "IN_GENERAL_002_YANG_DEFICIENCY": {
        "fields": ["中医诊断", "证型", "病性病机", "刻下症", "中医望闻切诊", "舌", "脉象"],
        "focus": "优先看阳虚直接表述；没有直接表述时，再看畏寒、肢冷、小便清长、脉弱等支持证据。",
    },
    "IN_GENERAL_003_GOOD_ADHERENCE": {
        "fields": ["既往史", "现病史", "西药用药", "西医治疗思路"],
        "focus": "查找规律用药、病情控制稳定等正向证据；未规律服药、控制不佳、间断治疗应偏向不符合。",
    },
    "IN_GENERAL_004_AGE_18_TO_80": {
        "fields": ["年龄"],
        "focus": "该条由 Python 根据年龄数值稳定判断。",
    },
    "IN_DKD_001_DKD_GROUP": {
        "fields": ["西医诊断", "既往史", "现病史", "西医治疗思路"],
        "focus": "优先看糖尿病肾病、糖尿病肾脏病、糖尿病性肾病、DKD 等直接诊断。",
    },
    "IN_CKD_001_CKD_GROUP_1_TO_4": {
        "fields": ["西医诊断", "现病史"],
        "focus": "优先看慢性肾脏病/CKD 1-4 期直接分期；CKD5 不能满足本条。",
    },
    "IN_CKD_002_EXCLUDE_DKD_AND_CRS": {
        "fields": ["西医诊断", "既往史", "现病史", "西医治疗思路"],
        "focus": "若原文支持 DKD 或 CRS，则 CKD 路径本条不符合；只有可视为单纯 CKD 时才符合。",
    },
    "IN_CRS_001_CRS_GROUP_1_TO_5": {
        "fields": ["西医诊断", "现病史", "既往史"],
        "focus": "优先看心肾综合征、CRS、CRS 1-5 型等直接诊断或分型。",
    },
    "IN_CRS_002_EXCLUDE_PURE_CKD_AND_DKD": {
        "fields": ["西医诊断", "既往史", "现病史", "西医治疗思路"],
        "focus": "若更像单纯 CKD 或 DKD，则 CRS 路径本条不符合。",
    },
    "EX_001_OTHER_CAUSE_OF_EDEMA": {
        "fields": ["现病史", "既往史", "西医诊断", "刻下症"],
        "focus": "只有明确存在其他原因导致水肿时才判 match；不要仅凭水肿症状推测其他病因。",
    },
    "EX_002_HEMODIALYSIS_OR_CKD5": {
        "fields": ["西医诊断", "现病史", "既往史"],
        "focus": "查找血液透析、维持性透析、CKD5 期、慢性肾脏病5期等直接表述。",
    },
    "EX_003_STUDY_DRUG_ALLERGY": {
        "fields": ["既往史", "现病史"],
        "focus": "明确药物过敏才判 match；否认药物过敏史、否认磺胺过敏等必须判 not_match。",
    },
    "EX_004_PREGNANCY_OR_LACTATION": {
        "fields": ["性别", "既往史", "现病史", "西医诊断"],
        "focus": "查找妊娠、哺乳直接证据；男性患者通常不触发该排除标准。",
    },
    "EX_005_PSYCHIATRIC_OR_COGNITIVE_DISORDER": {
        "fields": ["既往史", "西医诊断", "现病史", "刻下症"],
        "focus": "查找精神疾病、智力障碍、认知障碍等明确诊断或病史。",
    },
}

STATUS_MAP = {
    "match": "match",
    "符合": "match",
    "yes": "match",
    "true": "match",
    "not_match": "not_match",
    "不符合": "not_match",
    "no": "not_match",
    "false": "not_match",
    "unknown": "unknown",
    "信息不足": "unknown",
    "未提及": "unknown",
    "conflict": "conflict",
    "冲突": "conflict",
}

NEGATION_MARKERS = ["否认", "无", "未见", "未诉", "未发现", "并无", "除外", "排除"]
ALLERGY_NEGATION_KEYWORDS = ["药物过敏", "药物及食物过敏", "过敏史", "食物过敏", "磺胺过敏"]
ALLERGY_POSITIVE_KEYWORDS = ["药物过敏", "食物过敏", "青霉素过敏", "头孢过敏", "磺胺过敏", "莫西沙星过敏"]
CRITERION_MAX_TOKENS = 520
CRITERION_PARSE_RETRIES = 2
ROW_DECISION_TIME_COLUMN = "判断该条所用时间（秒）"


@dataclass
class CriterionDecision:
    criterion_code: str
    status: str
    evidence: List[str]
    reason: str
    review_needed: bool = False
    confidence: float | None = None
    source: str = "llm"
    raw_output: str = ""
    parsed_payload: Dict[str, Any] | None = None
    correction_notes: List[str] | None = None


def read_input_excel(
    path: Path,
    max_rows: int | None = None,
    sample_rows: int | None = None,
    sample_seed: int = 20260428,
) -> pd.DataFrame:
    dataframe = pd.read_excel(path)
    dataframe = dataframe.copy()
    dataframe["__source_row_index"] = dataframe.index
    if sample_rows is not None:
        sample_size = min(sample_rows, len(dataframe))
        dataframe = dataframe.sample(n=sample_size, random_state=sample_seed).copy()
    if max_rows is not None:
        dataframe = dataframe.head(max_rows).copy()
    return dataframe


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).strip()
    if text.lower() == "nan":
        return ""
    return re.sub(r"\s+", " ", text.replace("\n", " ").replace("\r", " ")).strip()


def normalize_status(value: Any) -> str:
    return STATUS_MAP.get(clean_text(value).lower(), "unknown")


def normalize_sex(value: Any) -> str:
    text = clean_text(value)
    if text in {"1", "男", "male", "Male"}:
        return "male"
    if text in {"2", "女", "female", "Female"}:
        return "female"
    return "unknown"


def parse_json_object(raw_text: str) -> Dict[str, Any]:
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.S)
    if fence_match:
        text = fence_match.group(1)
    else:
        start = text.find("{")
        if start >= 0:
            text = text[start:]

    candidate = extract_balanced_json_object(text)
    try:
        return json.loads(candidate)
    except json.JSONDecodeError:
        repaired = candidate.replace("\t", " ")
        repaired = re.sub(r",(\s*[}\]])", r"\1", repaired)
        return json.loads(repaired)


def extract_balanced_json_object(text: str) -> str:
    start = text.find("{")
    if start < 0:
        raise json.JSONDecodeError("No JSON object found", text, 0)

    depth = 0
    in_string = False
    escape = False
    end_index = -1

    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                end_index = index + 1
                break

    if end_index == -1:
        raise json.JSONDecodeError("Unbalanced JSON object", text, start)
    return text[start:end_index]


def build_patient_id(row: Dict[str, Any], index: int) -> str:
    for key in ["patient_id", "患者编号", "病例编号", "Unnamed: 0", "姓名"]:
        value = clean_text(row.get(key))
        if value:
            return value
    return f"ROW_{index + 1:04d}"


def build_patient_text(row: Dict[str, Any], patient_id: str) -> str:
    parts = [f"patient_id: {patient_id}"]
    for key in PATIENT_TEXT_COLUMNS:
        if key not in row:
            continue
        text = clean_text(row.get(key))
        if text:
            parts.append(f"{key}: {text}")
    return "\n".join(parts)


def contains_any(text: str, patterns: Iterable[str]) -> bool:
    return any(pattern in text for pattern in patterns)


def has_negated_keyword(text: str, keywords: Iterable[str]) -> bool:
    clauses = [segment for segment in re.split(r"[，,。；;\n]", clean_text(text)) if segment]
    for clause in clauses:
        if not contains_any(clause, NEGATION_MARKERS):
            continue
        if contains_any(clause, keywords):
            return True
    return False


def has_explicit_positive_keyword(text: str, keywords: Iterable[str]) -> bool:
    clauses = [segment for segment in re.split(r"[，,。；;\n]", clean_text(text)) if segment]
    for clause in clauses:
        if contains_any(clause, NEGATION_MARKERS):
            continue
        if contains_any(clause, keywords):
            return True
    return False


def append_reason_suffix(reason: str, suffix: str) -> str:
    base = clean_text(reason)
    if not base:
        return suffix
    if suffix in base:
        return base
    return f"{base}；{suffix}"


def field_text(raw_row: Dict[str, Any], field_name: str) -> str:
    return clean_text(raw_row.get(field_name))


def collect_field_texts(raw_row: Dict[str, Any], fields: Iterable[str]) -> str:
    lines: List[str] = []
    for field_name in fields:
        text = field_text(raw_row, field_name)
        if text:
            lines.append(f"{field_name}: {text}")
    return "\n".join(lines)


def build_system_prompt() -> str:
    return (
        "你是临床试验真实世界数据筛查助手。"
        "你必须结合给定知识库条款和患者原文做单条标准判断。"
        "你只根据原文判断，不补充原文没有的信息。"
        "输出必须是合法 JSON。"
    )


def build_criterion_prompt(
    criterion: Dict[str, Any],
    patient_text: str,
    raw_row: Dict[str, Any],
) -> List[Dict[str, str]]:
    code = criterion["criterion_code"]
    hint = CRITERION_FIELD_HINTS.get(code, {"fields": [], "focus": "按条款原文和患者原文判断。"})
    priority_text = collect_field_texts(raw_row, hint["fields"])
    priority_block = priority_text or "无高优先级字段内容。"
    user_prompt = (
        "请只判断下面这一条知识库纳排标准，不要判断其他条款。\n\n"
        "【知识库条款】\n"
        f"criterion_code: {code}\n"
        f"title: {clean_text(criterion.get('title'))}\n"
        f"group_code: {clean_text(criterion.get('group_code'))}\n"
        f"criterion_class: {clean_text(criterion.get('criterion_class'))}\n"
        f"applies_to: {clean_text(criterion.get('applies_to'))}\n"
        f"raw_text: {clean_text(criterion.get('raw_text'))}\n\n"
        "【本条判断重点】\n"
        f"{hint['focus']}\n\n"
        "【高优先级患者字段】\n"
        f"{priority_block}\n\n"
        "【完整患者原文】\n"
        f"{patient_text}\n\n"
        "【判断要求】\n"
        "1. status 只能是 match、not_match、unknown、conflict。\n"
        "2. inclusion 条款中，match 表示该纳入条款满足；not_match 表示该纳入条款明确不满足。\n"
        "3. exclusion 条款中，match 表示触发该排除标准；not_match 表示未触发该排除标准。\n"
        "4. 原文没有足够证据时必须输出 unknown，不要臆测。\n"
        "5. 原文前后矛盾时输出 conflict。\n"
        "6. evidence 必须尽量带原始列名，例如“西医诊断: 慢性肾脏病3期”。\n"
        "7. 若 status 为 match 或 not_match，evidence 不能为空；否则 review_needed 应为 true。\n"
        "8. 只输出 JSON，不要输出解释性正文。\n\n"
        "【输出 JSON】\n"
        "{\n"
        f"  \"criterion_code\": \"{code}\",\n"
        "  \"status\": \"match|not_match|unknown|conflict\",\n"
        "  \"evidence\": [\"字段名: 原文片段\"],\n"
        "  \"reason\": \"简短理由\",\n"
        "  \"review_needed\": false,\n"
        "  \"confidence\": 0.0\n"
        "}"
    )
    return [
        {"role": "system", "content": build_system_prompt()},
        {"role": "user", "content": user_prompt},
    ]


def coerce_string_list(value: Any) -> List[str]:
    if isinstance(value, list):
        return [clean_text(item) for item in value if clean_text(item)]
    text = clean_text(value)
    return [text] if text else []


def coerce_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = clean_text(value).lower()
    return text in {"true", "1", "yes", "是", "需要", "需复核"}


def coerce_confidence(value: Any) -> float | None:
    try:
        confidence = float(value)
    except Exception:  # noqa: BLE001
        return None
    return max(0.0, min(1.0, confidence))


def normalize_criterion_payload(
    criterion: Dict[str, Any],
    raw_output: str,
    payload: Dict[str, Any],
) -> CriterionDecision:
    expected_code = criterion["criterion_code"]
    code = clean_text(payload.get("criterion_code")) or expected_code
    status = normalize_status(payload.get("status"))
    evidence = coerce_string_list(payload.get("evidence"))
    reason = clean_text(payload.get("reason"))
    review_needed = coerce_bool(payload.get("review_needed"))
    confidence = coerce_confidence(payload.get("confidence"))
    notes: List[str] = []

    if code != expected_code:
        notes.append(f"LLM 返回 criterion_code={code}，已按当前条款 {expected_code} 归档。")
    if status in {"match", "not_match"} and not evidence:
        review_needed = True
        notes.append("LLM 给出明确状态但 evidence 为空。")
    if not reason:
        review_needed = True
        notes.append("LLM reason 为空。")

    return CriterionDecision(
        criterion_code=expected_code,
        status=status,
        evidence=evidence,
        reason=reason or "LLM 未给出理由。",
        review_needed=review_needed,
        confidence=confidence,
        source="llm",
        raw_output=raw_output,
        parsed_payload=payload,
        correction_notes=notes,
    )


def unknown_decision(
    criterion: Dict[str, Any],
    reason: str,
    raw_output: str = "",
    parsed_payload: Dict[str, Any] | None = None,
) -> CriterionDecision:
    return CriterionDecision(
        criterion_code=criterion["criterion_code"],
        status="unknown",
        evidence=[],
        reason=reason,
        review_needed=True,
        confidence=None,
        source="llm_error",
        raw_output=raw_output,
        parsed_payload=parsed_payload,
        correction_notes=[],
    )


def request_criterion_decision(
    criterion: Dict[str, Any],
    row: Dict[str, Any],
    patient_text: str,
    llm_client: OpenAICompatibleClient,
    model: str,
) -> CriterionDecision:
    last_raw = ""
    last_error = ""
    messages = build_criterion_prompt(criterion, patient_text, row)
    for _ in range(max(CRITERION_PARSE_RETRIES, 1)):
        try:
            raw_output = llm_client.chat_completion(
                messages=messages,
                model=model,
                max_tokens=CRITERION_MAX_TOKENS,
            )
            last_raw = raw_output
            payload = parse_json_object(raw_output)
            return normalize_criterion_payload(criterion, raw_output, payload)
        except Exception as exc:  # noqa: BLE001
            last_error = f"{type(exc).__name__}: {exc}"
            continue
    return unknown_decision(criterion, f"LLM 请求或 JSON 解析失败：{last_error}", raw_output=last_raw)


def evaluate_age_criterion(criterion: Dict[str, Any], row: Dict[str, Any]) -> CriterionDecision:
    try:
        age = float(row.get("年龄"))
    except Exception:  # noqa: BLE001
        return CriterionDecision(
            criterion_code=criterion["criterion_code"],
            status="unknown",
            evidence=[],
            reason="缺少可解析的年龄信息。",
            review_needed=True,
            confidence=1.0,
            source="python_deterministic",
            raw_output="",
            parsed_payload=None,
            correction_notes=["年龄条款由 Python 根据结构化年龄字段判断。"],
        )

    evidence = [f"年龄: {age:g} 岁"]
    if 18 <= age <= 80:
        status = "match"
        reason = "年龄在 18-80 岁范围内。"
    else:
        status = "not_match"
        reason = "年龄不在 18-80 岁范围内。"
    return CriterionDecision(
        criterion_code=criterion["criterion_code"],
        status=status,
        evidence=evidence,
        reason=reason,
        review_needed=False,
        confidence=1.0,
        source="python_deterministic",
        raw_output="",
        parsed_payload=None,
        correction_notes=["年龄条款由 Python 根据结构化年龄字段判断。"],
    )


def apply_deterministic_corrections(
    decisions: Dict[str, CriterionDecision],
    row: Dict[str, Any],
) -> None:
    sex = normalize_sex(row.get("性别"))

    pregnancy_code = "EX_004_PREGNANCY_OR_LACTATION"
    if sex == "male" and pregnancy_code in decisions and decisions[pregnancy_code].status in {"unknown", "conflict"}:
        item = decisions[pregnancy_code]
        item.status = "not_match"
        item.reason = append_reason_suffix(item.reason, "男性患者，默认不属于妊娠或哺乳期。")
        item.review_needed = False
        item.source = "llm_with_python_correction"
        item.correction_notes = (item.correction_notes or []) + ["男性患者妊娠/哺乳排除项由 Python 校正为 not_match。"]

    allergy_code = "EX_003_STUDY_DRUG_ALLERGY"
    if allergy_code in decisions:
        item = decisions[allergy_code]
        allergy_text = " ".join(
            [
                field_text(row, "既往史"),
                field_text(row, "现病史"),
                " ".join(item.evidence),
                item.reason,
            ]
        )
        if has_negated_keyword(allergy_text, ALLERGY_NEGATION_KEYWORDS):
            item.status = "not_match"
            item.reason = append_reason_suffix(item.reason, "原文包含明确否认过敏史表述。")
            item.review_needed = False
            item.source = "llm_with_python_correction"
            item.correction_notes = (item.correction_notes or []) + ["明确否认过敏史，由 Python 校正为 not_match。"]
            if not item.evidence:
                item.evidence = collect_allergy_evidence(row)
        elif has_explicit_positive_keyword(allergy_text, ALLERGY_POSITIVE_KEYWORDS):
            item.status = "match"
            item.reason = append_reason_suffix(item.reason, "原文包含明确药物过敏表述。")
            item.source = "llm_with_python_correction"
            item.correction_notes = (item.correction_notes or []) + ["明确药物过敏表述，由 Python 校正为 match。"]
            if not item.evidence:
                item.evidence = collect_allergy_evidence(row)


def collect_allergy_evidence(row: Dict[str, Any]) -> List[str]:
    evidence: List[str] = []
    for field_name in ["既往史", "现病史"]:
        text = field_text(row, field_name)
        if text and ("过敏" in text):
            evidence.append(f"{field_name}: {text}")
    return dedupe_preserve_order(evidence)[:2]


def extract_criterion_decisions(
    row: Dict[str, Any],
    index: int,
    kb: KnowledgeBase,
    llm_client: OpenAICompatibleClient,
    model: str,
) -> Tuple[Dict[str, CriterionDecision], str]:
    patient_id = build_patient_id(row, index)
    patient_text = build_patient_text(row, patient_id)
    decisions: Dict[str, CriterionDecision] = {}

    for criterion in kb.criteria:
        code = criterion["criterion_code"]
        if code == "IN_GENERAL_004_AGE_18_TO_80":
            decisions[code] = evaluate_age_criterion(criterion, row)
        else:
            decisions[code] = request_criterion_decision(
                criterion=criterion,
                row=row,
                patient_text=patient_text,
                llm_client=llm_client,
                model=model,
            )

    apply_deterministic_corrections(decisions, row)
    return decisions, patient_text


def status_to_chinese(status: str) -> str:
    return {
        "match": "符合",
        "not_match": "不符合",
        "unknown": "信息不足",
        "conflict": "冲突",
    }.get(status, status)


def dedupe_preserve_order(items: List[str]) -> List[str]:
    seen: set[str] = set()
    output: List[str] = []
    for item in items:
        text = clean_text(item)
        if not text or text in seen:
            continue
        seen.add(text)
        output.append(text)
    return output


def join_brief_texts(items: List[str], limit: int = 2) -> str:
    cleaned = dedupe_preserve_order(items)
    if not cleaned:
        return ""
    brief = cleaned[:limit]
    text = "；".join(brief)
    if len(cleaned) > limit:
        text += "；等"
    return text


class RuleEngine:
    def __init__(self, knowledge_base: KnowledgeBase) -> None:
        self.kb = knowledge_base

    def evaluate_all(self, criteria_results: Dict[str, CriterionDecision]) -> Dict[str, Any]:
        group_results = self.evaluate_groups(criteria_results)
        final_result = self.summarize_trial(criteria_results, group_results)
        return {
            "criteria_results": {
                code: {
                    "status": item.status,
                    "evidence": item.evidence,
                    "reason": item.reason,
                    "review_needed": item.review_needed,
                    "confidence": item.confidence,
                    "source": item.source,
                    "correction_notes": item.correction_notes or [],
                }
                for code, item in criteria_results.items()
            },
            "group_results": group_results,
            "final_result": final_result,
        }

    def evaluate_groups(self, criteria_results: Dict[str, CriterionDecision]) -> Dict[str, Dict[str, Any]]:
        output: Dict[str, Dict[str, Any]] = {}
        for group in self.kb.criterion_groups:
            group_code = group["group_code"]
            statuses = {
                item["criterion_code"]: criteria_results[item["criterion_code"]].status
                for item in self.kb.criteria_by_group[group_code]
            }
            output[group_code] = {
                "status": self.evaluate_group_status(group_code, statuses),
                "criteria_statuses": statuses,
            }
        return output

    def evaluate_group_status(self, group_code: str, statuses: Dict[str, str]) -> str:
        values = list(statuses.values())
        if group_code == "EX_GENERAL":
            if any(value == "match" for value in values):
                return "match"
            if all(value == "not_match" for value in values):
                return "not_match"
            return "unknown"
        if all(value == "match" for value in values):
            return "match"
        if any(value == "not_match" for value in values):
            return "not_match"
        return "unknown"

    def summarize_trial(
        self,
        criteria_results: Dict[str, CriterionDecision],
        group_results: Dict[str, Dict[str, Any]],
    ) -> Dict[str, Any]:
        exclusion_status = group_results["EX_GENERAL"]["status"]
        general_status = group_results["IN_GENERAL"]["status"]

        disease_paths: Dict[str, Dict[str, str]] = {}
        disease_specs = {
            "DKD": ["IN_DKD_001_DKD_GROUP"],
            "CKD": ["IN_CKD_001_CKD_GROUP_1_TO_4", "IN_CKD_002_EXCLUDE_DKD_AND_CRS"],
            "CRS": ["IN_CRS_001_CRS_GROUP_1_TO_5", "IN_CRS_002_EXCLUDE_PURE_CKD_AND_DKD"],
        }
        for disease_code, criterion_codes in disease_specs.items():
            statuses = [criteria_results[code].status for code in criterion_codes]
            if exclusion_status == "match":
                final_status = "not_match"
                reason = "命中排除标准。"
            elif general_status == "match" and all(status == "match" for status in statuses):
                final_status = "match"
                reason = "总纳入满足，且病种纳入满足。"
            elif general_status == "not_match" or any(status == "not_match" for status in statuses):
                final_status = "not_match"
                reason = "总纳入或病种纳入不满足。"
            else:
                final_status = "unknown"
                reason = "总纳入或病种纳入信息不足。"
            disease_paths[disease_code] = {
                "final_status": final_status,
                "reason": reason,
            }

        eligible_groups = [group for group, item in disease_paths.items() if item["final_status"] == "match"]
        if exclusion_status == "match":
            triggered = [code for code, item in criteria_results.items() if code.startswith("EX_") and item.status == "match"]
            overall_label = "不符合"
            overall_reason = "触发排除标准: " + ", ".join(triggered)
        elif eligible_groups:
            overall_label = "符合"
            overall_reason = "可归入病种组: " + ", ".join(eligible_groups)
        elif any(item["final_status"] == "unknown" for item in disease_paths.values()):
            overall_label = "信息不足"
            overall_reason = "病种分组或纳排信息不足。"
        else:
            overall_label = "不符合"
            overall_reason = "没有病种路径满足纳入条件。"

        return {
            "overall_label": overall_label,
            "overall_reason": overall_reason,
            "eligible_groups": eligible_groups,
            "disease_paths": disease_paths,
        }


def build_criterion_basis(decision: Dict[str, Any]) -> str:
    evidence_text = join_brief_texts(decision.get("evidence", []), limit=2)
    if evidence_text:
        return evidence_text
    return clean_text(decision.get("reason")) or ""


def build_criterion_name(criterion: Dict[str, Any]) -> str:
    title = clean_text(criterion.get("title"))
    if title:
        return title
    raw_text = clean_text(criterion.get("raw_text"))
    if raw_text:
        return raw_text
    return criterion["criterion_code"]


def decision_audit_payload(decisions: Dict[str, CriterionDecision]) -> Dict[str, Any]:
    return {
        code: {
            **asdict(item),
            "correction_notes": item.correction_notes or [],
        }
        for code, item in decisions.items()
    }


def setup_logger(log_path: Path) -> logging.Logger:
    logger = logging.getLogger(f"rwd_judgement.{log_path.stem}")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)
    return logger


def close_logger(logger: logging.Logger) -> None:
    handlers = list(logger.handlers)
    for handler in handlers:
        handler.close()
        logger.removeHandler(handler)


def make_record_id(row_index: int, patient_id: str) -> str:
    return f"{row_index}::{patient_id}"


def load_checkpoint(checkpoint_path: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], set[str]]:
    output_rows: List[Dict[str, Any]] = []
    json_rows: List[Dict[str, Any]] = []
    processed_record_ids: set[str] = set()

    if not checkpoint_path.exists():
        return output_rows, json_rows, processed_record_ids

    with checkpoint_path.open("r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line:
                continue
            item = json.loads(line)
            processed_record_ids.add(item["record_id"])
            output_rows.append(item["output_row"])
            json_rows.append(item["json_row"])
    return output_rows, json_rows, processed_record_ids


def append_checkpoint_record(
    checkpoint_path: Path,
    record_id: str,
    output_row: Dict[str, Any],
    json_row: Dict[str, Any],
) -> None:
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    line = {
        "record_id": record_id,
        "output_row": output_row,
        "json_row": json_row,
    }
    with checkpoint_path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(line, ensure_ascii=False) + "\n")


def save_artifacts(
    runtime_config: RuntimeConfig,
    output_rows: List[Dict[str, Any]],
    json_rows: List[Dict[str, Any]],
    summary: Dict[str, Any],
) -> None:
    runtime_config.run_dir.mkdir(parents=True, exist_ok=True)
    build_output_dataframe(output_rows).to_excel(runtime_config.output_excel_path, index=False, engine="openpyxl")
    runtime_config.output_json_path.write_text(json.dumps(json_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    runtime_config.summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def build_output_dataframe(output_rows: List[Dict[str, Any]]) -> pd.DataFrame:
    dataframe = pd.DataFrame(output_rows)
    if dataframe.empty:
        return dataframe
    if "row_duration_seconds" in dataframe.columns:
        dataframe[ROW_DECISION_TIME_COLUMN] = dataframe["row_duration_seconds"]
        ordered_columns = [column for column in dataframe.columns if column != ROW_DECISION_TIME_COLUMN]
        ordered_columns.append(ROW_DECISION_TIME_COLUMN)
        dataframe = dataframe[ordered_columns]
    return dataframe


def build_progress_message(processed: int, total: int, elapsed_seconds: float) -> str:
    avg = elapsed_seconds / processed if processed else 0.0
    remaining = total - processed
    eta = avg * remaining if processed else 0.0
    return f"progress={processed}/{total} | elapsed={elapsed_seconds:.1f}s | avg_per_row={avg:.2f}s | eta={eta:.1f}s"


def run_pipeline(runtime_config: RuntimeConfig) -> Dict[str, Any]:
    runtime_config.run_dir.mkdir(parents=True, exist_ok=True)
    logger = setup_logger(runtime_config.log_path)
    run_start = time.perf_counter()

    kb = KnowledgeBase(KNOWLEDGE_BASE_DIR)
    llm_client = OpenAICompatibleClient(
        base_url=runtime_config.base_url,
        timeout_seconds=runtime_config.timeout_seconds,
        api_key=runtime_config.api_key,
        max_tokens=runtime_config.max_tokens,
        seed=runtime_config.seed,
    )
    rule_engine = RuleEngine(kb)
    dataframe = read_input_excel(
        runtime_config.input_path,
        max_rows=runtime_config.max_rows,
        sample_rows=runtime_config.sample_rows,
        sample_seed=runtime_config.sample_seed,
    )

    if runtime_config.resume:
        output_rows, json_rows, processed_record_ids = load_checkpoint(runtime_config.checkpoint_jsonl_path)
        logger.info("断点续跑已启用 | 已恢复 %s 条记录 | checkpoint=%s", len(processed_record_ids), runtime_config.checkpoint_jsonl_path)
    else:
        output_rows, json_rows, processed_record_ids = [], [], set()
        if runtime_config.checkpoint_jsonl_path.exists():
            runtime_config.checkpoint_jsonl_path.unlink()

    total_rows = len(dataframe)
    logger.info(
        "任务开始 | input=%s | total_rows=%s | model=%s | run_id=%s | criterion_level_llm=true | retries=%s | save_every=%s",
        runtime_config.input_path,
        total_rows,
        runtime_config.model,
        runtime_config.run_id,
        runtime_config.llm_retries,
        runtime_config.save_every,
    )

    success_count = sum(1 for row in output_rows if row.get("row_status") == "success")
    error_count = sum(1 for row in output_rows if row.get("row_status") == "error")

    try:
        for row_index, (_, row) in enumerate(dataframe.iterrows()):
            row_dict = row.to_dict()
            source_row_index = row_dict.get("__source_row_index")
            patient_id = build_patient_id(row_dict, row_index)
            record_id = make_record_id(row_index, patient_id)

            if record_id in processed_record_ids:
                logger.info("跳过已完成记录 | row_index=%s | patient_id=%s", row_index, patient_id)
                continue

            row_start = time.perf_counter()
            logger.info("开始处理 | row_index=%s | patient_id=%s", row_index, patient_id)
            last_exception: Exception | None = None
            last_traceback = ""
            output_row: Dict[str, Any] | None = None
            json_row: Dict[str, Any] | None = None

            for attempt in range(1, runtime_config.llm_retries + 1):
                llm_start = time.perf_counter()
                try:
                    criteria_results, patient_text = extract_criterion_decisions(
                        row=row_dict,
                        index=row_index,
                        kb=kb,
                        llm_client=llm_client,
                        model=runtime_config.model,
                    )
                    llm_duration_seconds = time.perf_counter() - llm_start
                    judged = rule_engine.evaluate_all(criteria_results)
                    row_duration_seconds = time.perf_counter() - row_start

                    output_row = {
                        "patient_id": patient_id,
                        "name": clean_text(row_dict.get("姓名")),
                        "row_index": row_index,
                        "source_row_index": source_row_index,
                        "row_status": "success",
                        "attempts_used": attempt,
                        "row_duration_seconds": round(row_duration_seconds, 4),
                        "llm_duration_seconds": round(llm_duration_seconds, 4),
                        "overall_label": judged["final_result"]["overall_label"],
                        "overall_reason": judged["final_result"]["overall_reason"],
                        "eligible_groups": ",".join(judged["final_result"]["eligible_groups"]),
                        "DKD_path_status": judged["final_result"]["disease_paths"]["DKD"]["final_status"],
                        "CKD_path_status": judged["final_result"]["disease_paths"]["CKD"]["final_status"],
                        "CRS_path_status": judged["final_result"]["disease_paths"]["CRS"]["final_status"],
                    }

                    for criterion in kb.criteria:
                        code = criterion["criterion_code"]
                        decision = judged["criteria_results"][code]
                        output_row[f"{code}_name"] = build_criterion_name(criterion)
                        output_row[f"{code}_status"] = status_to_chinese(decision["status"])
                        output_row[f"{code}_basis"] = build_criterion_basis(decision)

                    json_row = {
                        "patient_id": patient_id,
                        "row_index": row_index,
                        "source_row_index": source_row_index,
                        "row_status": "success",
                        "attempts_used": attempt,
                        "row_duration_seconds": round(row_duration_seconds, 4),
                        "llm_duration_seconds": round(llm_duration_seconds, 4),
                        "input_row": {k: clean_text(v) for k, v in row_dict.items()},
                        "patient_text": patient_text,
                        "criterion_llm_results": decision_audit_payload(criteria_results),
                        "judgement": judged,
                    }
                    success_count += 1
                    logger.info(
                        "处理成功 | row_index=%s | patient_id=%s | attempt=%s | row_duration=%.2fs | llm_duration=%.2fs",
                        row_index,
                        patient_id,
                        attempt,
                        row_duration_seconds,
                        llm_duration_seconds,
                    )
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exception = exc
                    last_traceback = traceback.format_exc()
                    logger.warning(
                        "处理失败，准备重试 | row_index=%s | patient_id=%s | attempt=%s/%s | error=%s",
                        row_index,
                        patient_id,
                        attempt,
                        runtime_config.llm_retries,
                        exc,
                    )
                    if attempt < runtime_config.llm_retries:
                        time.sleep(min(2 * attempt, 10))

            if output_row is None or json_row is None:
                row_duration_seconds = time.perf_counter() - row_start
                error_count += 1
                error_message = f"{type(last_exception).__name__}: {last_exception}" if last_exception else "unknown error"
                output_row = {
                    "patient_id": patient_id,
                    "name": clean_text(row_dict.get("姓名")),
                    "row_index": row_index,
                    "source_row_index": source_row_index,
                    "row_status": "error",
                    "attempts_used": runtime_config.llm_retries,
                    "row_duration_seconds": round(row_duration_seconds, 4),
                    "llm_duration_seconds": "",
                    "overall_label": "信息不足",
                    "overall_reason": "该行处理失败，请人工复核。",
                    "eligible_groups": "",
                    "DKD_path_status": "",
                    "CKD_path_status": "",
                    "CRS_path_status": "",
                    "error_message": error_message,
                }
                for criterion in kb.criteria:
                    code = criterion["criterion_code"]
                    output_row[f"{code}_name"] = build_criterion_name(criterion)
                    output_row[f"{code}_status"] = "信息不足"
                    output_row[f"{code}_basis"] = ""

                json_row = {
                    "patient_id": patient_id,
                    "row_index": row_index,
                    "source_row_index": source_row_index,
                    "row_status": "error",
                    "attempts_used": runtime_config.llm_retries,
                    "row_duration_seconds": round(row_duration_seconds, 4),
                    "error_message": error_message,
                    "traceback": last_traceback,
                    "input_row": {k: clean_text(v) for k, v in row_dict.items()},
                }
                logger.error("处理失败并记为 error | row_index=%s | patient_id=%s | error=%s", row_index, patient_id, error_message)

            output_rows.append(output_row)
            json_rows.append(json_row)
            processed_record_ids.add(record_id)
            append_checkpoint_record(runtime_config.checkpoint_jsonl_path, record_id, output_row, json_row)

            processed_count = len(output_rows)
            elapsed_seconds = time.perf_counter() - run_start
            logger.info(build_progress_message(processed_count, total_rows, elapsed_seconds))

            if processed_count % max(runtime_config.save_every, 1) == 0 or processed_count == total_rows:
                summary = {
                    "run_id": runtime_config.run_id,
                    "input_path": str(runtime_config.input_path),
                    "output_dir": str(runtime_config.run_dir),
                    "model": runtime_config.model,
                    "base_url": runtime_config.base_url,
                    "pipeline_mode": "criterion_level_llm",
                    "sample_rows": runtime_config.sample_rows,
                    "sample_seed": runtime_config.sample_seed,
                    "total_rows_in_input": total_rows,
                    "processed_rows": processed_count,
                    "success_rows": success_count,
                    "error_rows": error_count,
                    "resume": runtime_config.resume,
                    "llm_retries": runtime_config.llm_retries,
                    "save_every": runtime_config.save_every,
                    "elapsed_seconds": round(elapsed_seconds, 4),
                    "average_seconds_per_row": round(elapsed_seconds / processed_count, 4) if processed_count else 0.0,
                    "status": "running",
                }
                save_artifacts(runtime_config, output_rows, json_rows, summary)
                logger.info("已刷新中间结果 | processed_rows=%s", processed_count)

        total_duration_seconds = time.perf_counter() - run_start
        final_summary = {
            "run_id": runtime_config.run_id,
            "input_path": str(runtime_config.input_path),
            "output_dir": str(runtime_config.run_dir),
            "model": runtime_config.model,
            "base_url": runtime_config.base_url,
            "pipeline_mode": "criterion_level_llm",
            "sample_rows": runtime_config.sample_rows,
            "sample_seed": runtime_config.sample_seed,
            "total_rows_in_input": total_rows,
            "processed_rows": len(output_rows),
            "success_rows": success_count,
            "error_rows": error_count,
            "resume": runtime_config.resume,
            "llm_retries": runtime_config.llm_retries,
            "save_every": runtime_config.save_every,
            "elapsed_seconds": round(total_duration_seconds, 4),
            "average_seconds_per_row": round(total_duration_seconds / len(output_rows), 4) if output_rows else 0.0,
            "status": "completed",
        }
        save_artifacts(runtime_config, output_rows, json_rows, final_summary)
        logger.info("任务完成 | success=%s | error=%s | elapsed=%.2fs", success_count, error_count, total_duration_seconds)
        return {
            "output_excel_path": str(runtime_config.output_excel_path),
            "output_json_path": str(runtime_config.output_json_path),
            "checkpoint_jsonl_path": str(runtime_config.checkpoint_jsonl_path),
            "log_path": str(runtime_config.log_path),
            "summary_path": str(runtime_config.summary_path),
            "rows": len(output_rows),
        }
    finally:
        close_logger(logger)
