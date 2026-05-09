from __future__ import annotations

import json
import logging
import math
import re
import time
import traceback
from dataclasses import dataclass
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

LLM_FIELD_GROUPS = {
    "western_grouping": [
        "dkd_group",
        "ckd_group_1_to_4",
        "crs_group_1_to_5",
        "pure_ckd_without_crs",
    ],
    "tcm_and_general": [
        "edema_disease",
        "yang_deficiency_pattern",
        "good_adherence",
        "other_cause_of_edema",
    ],
    "exclusion_screening": [
        "hemodialysis",
        "ckd5",
        "study_drug_allergy",
        "pregnancy",
        "lactation",
        "psychiatric_disorder",
        "cognitive_impairment",
    ],
}

LLM_GROUP_NOTES = {
    "western_grouping": (
        "根据既往史、现病史和西医诊断，判断患者可以被划入 DKD、CKD1-4 期、CRS1-5 型中的哪些组。"
        "这里是疾病分组任务，不要再按旧版诊断标准逐条核实。"
        "如果西医诊断中已经明确出现“糖尿病肾病”“糖尿病肾脏病”“DKD”“慢性肾脏病3期”“CKD3期”“心肾综合征”等直接诊断表述，"
        "请优先用这些直接诊断作为 evidence，不要错引到别的病名。"
        "如果原文同时出现糖尿病史、肾脏病诊断，并且有“除外原发性肾脏病/免疫相关肾脏病”这类表述，这是一组强支持 DKD 的证据。"
        "如果原文同时支持多种疾病分组，可以多项同时为 match。"
        "如果原文只支持单纯 CKD 而不支持 CRS，请把 pure_ckd_without_crs 判为 match。"
    ),
    "tcm_and_general": (
        "根据现病史、刻下症、中医诊断、证型和望闻切诊判断是否符合水肿病、阳虚证，"
        "并结合既往史、现病史中的用药连续性和病情控制情况判断依从性是否良好。"
        "阳虚证优先看“阳虚”明确表述；如果没有明确表述，再结合畏寒、肢冷、脚跟凉、小便清长、脉弱等症状体征判断。"
        "不要仅因为出现“气虚血瘀证”等其他证型就直接判成阳虚证。"
        "“依从性良好”只有在原文有明确正向证据时才判 match；"
        "如果原文反映长期控制差、未规律用药、未控制饮食等，可判 not_match。"
    ),
    "exclusion_screening": (
        "根据原文判断排除项。"
        "对研究用药过敏只在原文出现明确过敏史时判 match；"
        "“否认药物过敏史”“否认磺胺过敏”这类否定句必须判 not_match。"
        "hemodialysis 和 ckd5 只根据原文中的透析或 CKD5 期表达来判断。"
    ),
}

GROUP_MAX_TOKENS = {
    "western_grouping": 700,
    "tcm_and_general": 650,
    "exclusion_screening": 650,
}

SEGMENT_PARSE_RETRIES = 2
ROW_DECISION_TIME_COLUMN = "判断该条所用时间（秒）"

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
WESTERN_GROUP_COLUMNS = ["西医诊断", "既往史", "现病史", "西医治疗思路"]
TCM_GROUP_COLUMNS = ["中医诊断", "证型", "刻下症", "中医望闻切诊", "舌", "脉象", "病位", "病性病机", "北中医疾病类型"]
DM_HISTORY_KEYWORDS = ["糖尿病病史", "2型糖尿病", "1型糖尿病", "T2DM", "T1DM"]
DKD_KEYWORDS = ["糖尿病肾病", "糖尿病肾脏病", "糖尿病性肾病", "DKD"]
PRIMARY_RENAL_EXCLUSION_KEYWORDS = ["除外原发性肾脏病", "除外原发性肾病", "除外免疫相关肾脏病", "除外免疫相关肾病", "排除原发性肾脏病", "排除免疫相关肾脏病"]
CKD_KEYWORDS = ["慢性肾脏病", "CKD", "慢性肾衰", "慢性肾功能不全"]
CRS_KEYWORDS = ["心肾综合征", "CRS"]
EDEMA_KEYWORDS = ["水肿", "浮肿", "可凹陷性水肿", "双下肢水肿", "全身水肿", "颜面浮肿"]
YANG_DEFICIENCY_KEYWORDS = ["阳虚"]
YANG_DEFICIENCY_SYMPTOM_KEYWORDS = ["畏寒", "肢冷", "脚后跟凉", "足跟凉", "小便清长", "脉弱", "脉沉细", "脉细弱", "神疲乏力", "乏力"]
CKD_STAGE_PATTERNS = [
    r"(慢性肾脏病[^，,。；;\n]*?[1-4]期)",
    r"(慢性肾脏病[^，,。；;\n]*?[ⅠⅡⅢⅣ]期)",
    r"(CKD[^，,。；;\n]*?[1-4]期?)",
    r"(CKD[^，,。；;\n]*?[ⅠⅡⅢⅣ]期?)",
]


@dataclass
class CriterionDecision:
    criterion_code: str
    status: str
    evidence: List[str]
    reason: str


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


def build_system_prompt() -> str:
    return (
        "你是临床试验真实世界数据筛查助手。"
        "你只根据原文抽取和判断，不补充原文没有的信息。"
        "输出必须是合法 JSON。"
    )


def build_group_prompt(group_name: str, patient_text: str, field_names: List[str]) -> List[Dict[str, str]]:
    field_text = ", ".join(field_names)
    note = LLM_GROUP_NOTES[group_name]
    extra_rule = ""
    if group_name == "western_grouping":
        extra_rule = "6. 如果西医诊断中已有直接病名或分期，请优先引用“西医诊断”作为 evidence，例如“西医诊断: 2型糖尿病性肾病”“西医诊断: 慢性肾脏病，3期”。\n"
    elif group_name == "tcm_and_general":
        extra_rule = "6. 不要仅因为出现其他证型名称就直接判阳虚证；优先引用“中医诊断”“证型”“病性病机”中的直接表述。\n"
    user_prompt = (
        f"请针对字段组 {group_name} 进行判断。\n\n"
        f"任务说明：{note}\n\n"
        "要求：\n"
        "1. 只输出下列允许字段。\n"
        "2. 每个字段格式必须是 {\"status\": \"match|not_match|unknown|conflict\", \"evidence\": [\"字段名: 原文片段\"], \"reason\": \"简短理由\"}。\n"
        "3. evidence 请尽量保留原始列名定位，例如“既往史: 否认药物过敏史”“西医诊断: 慢性肾脏病3期”。\n"
        "4. 如果原文没有足够证据，请输出 unknown，不要臆测。\n"
        "5. 只输出 JSON，不要输出解释性正文。\n\n"
        f"{extra_rule}"
        f"允许字段: {field_text}\n\n"
        f"患者原文：\n{patient_text}\n\n"
        "输出 JSON 结构：\n"
        "{\n"
        "  \"judgments\": {\n"
        "    \"field_name\": {\"status\": \"match|not_match|unknown|conflict\", \"evidence\": [\"字段名: 原文片段\"], \"reason\": \"...\"}\n"
        "  }\n"
        "}"
    )
    return [
        {"role": "system", "content": build_system_prompt()},
        {"role": "user", "content": user_prompt},
    ]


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


def row_contains_keywords(raw_row: Dict[str, Any], field_names: Iterable[str], keywords: Iterable[str]) -> bool:
    keywords_list = list(keywords)
    for field_name in field_names:
        text = field_text(raw_row, field_name)
        if text and contains_any(text, keywords_list):
            return True
    return False


def collect_field_evidence(
    raw_row: Dict[str, Any],
    field_names: Iterable[str],
    keywords: Iterable[str] | None = None,
    limit: int = 3,
) -> List[str]:
    output: List[str] = []
    keyword_list = list(keywords) if keywords is not None else None
    for field_name in field_names:
        text = field_text(raw_row, field_name)
        if not text:
            continue
        if keyword_list is None:
            output.append(f"{field_name}: {text}")
            continue
        if contains_any(text, keyword_list):
            output.append(f"{field_name}: {text}")
    return dedupe_preserve_order(output)[:limit]


def ckd_stage_from_western_diagnosis(raw_row: Dict[str, Any]) -> str:
    text = " ".join(field_text(raw_row, field_name) for field_name in ["西医诊断", "现病史"] if field_text(raw_row, field_name))
    patterns = [
        r"慢性肾脏病[，,、\s]*([1-5])期",
        r"CKD[，,\s]*([1-5])期",
        r"CKD\s*([1-5])",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            return match.group(1)
    return ""


def extract_explicit_ckd_stage_evidence(raw_row: Dict[str, Any]) -> List[str]:
    evidence: List[str] = []
    for field_name in ["西医诊断", "现病史", "既往史"]:
        text = field_text(raw_row, field_name)
        if not text:
            continue
        for pattern in CKD_STAGE_PATTERNS:
            if re.search(pattern, text, flags=re.I):
                evidence.append(f"{field_name}: {text}")
                break
    return dedupe_preserve_order(evidence)


def set_judgment(
    judgments: Dict[str, Dict[str, Any]],
    field_name: str,
    status: str,
    evidence: List[str],
    reason: str,
) -> None:
    judgments[field_name] = {
        "status": status,
        "evidence": dedupe_preserve_order(evidence),
        "reason": clean_text(reason),
    }


def apply_grouping_overrides(evidence: Dict[str, Any]) -> None:
    judgments = evidence["judgments"]
    raw_row = evidence["raw_row"]

    has_dm_history = row_contains_keywords(raw_row, ["既往史", "西医诊断"], DM_HISTORY_KEYWORDS)
    has_explicit_dkd = row_contains_keywords(raw_row, ["西医诊断", "现病史", "既往史"], DKD_KEYWORDS)
    has_primary_renal_exclusion = row_contains_keywords(raw_row, ["现病史", "既往史", "西医诊断"], PRIMARY_RENAL_EXCLUSION_KEYWORDS)
    has_ckd_text = row_contains_keywords(raw_row, ["西医诊断", "现病史"], CKD_KEYWORDS)
    has_crs_text = row_contains_keywords(raw_row, ["西医诊断", "现病史"], CRS_KEYWORDS)

    dkd_evidence: List[str] = []
    if has_explicit_dkd:
        dkd_evidence.extend(collect_field_evidence(raw_row, ["西医诊断", "现病史", "既往史"], DKD_KEYWORDS, limit=2))
    if has_dm_history:
        dkd_evidence.extend(collect_field_evidence(raw_row, ["既往史", "西医诊断"], DM_HISTORY_KEYWORDS, limit=1))
    if has_primary_renal_exclusion:
        dkd_evidence.extend(collect_field_evidence(raw_row, ["现病史", "既往史"], PRIMARY_RENAL_EXCLUSION_KEYWORDS, limit=1))

    if has_explicit_dkd:
        set_judgment(
            judgments,
            "dkd_group",
            "match",
            dkd_evidence,
            "西医诊断或病史中已明确支持糖尿病肾病/糖尿病肾脏病，可归入 DKD 组。",
        )
    elif has_dm_history and has_ckd_text and has_primary_renal_exclusion:
        set_judgment(
            judgments,
            "dkd_group",
            "match",
            dkd_evidence,
            "原文同时存在糖尿病史、肾脏病诊断，且已除外原发性或免疫相关肾脏病，强支持归入 DKD 组。",
        )

    stage = ckd_stage_from_western_diagnosis(raw_row)
    ckd_stage_evidence = extract_explicit_ckd_stage_evidence(raw_row)
    if stage in {"1", "2", "3", "4"} and ckd_stage_evidence:
        ckd_evidence = ckd_stage_evidence or collect_field_evidence(raw_row, ["西医诊断", "现病史"], CKD_KEYWORDS, limit=2)
        set_judgment(
            judgments,
            "ckd_group_1_to_4",
            "match",
            ckd_evidence,
            f"西医诊断可直接定位到 CKD {stage} 期，可归入 CKD1-4 组。",
        )
    elif has_explicit_dkd and not has_ckd_text:
        ckd_negative_evidence = collect_field_evidence(raw_row, ["西医诊断", "现病史", "既往史"], DKD_KEYWORDS, limit=2)
        set_judgment(
            judgments,
            "ckd_group_1_to_4",
            "not_match",
            ckd_negative_evidence,
            "原文是糖尿病肾病/DKD 的诊断或分期，不能直接当作 CKD1-4 期证据。",
        )
    else:
        ckd_item = judgments["ckd_group_1_to_4"]
        ckd_item_text = " ".join(ckd_item.get("evidence", [])) + " " + clean_text(ckd_item.get("reason"))
        if (
            ckd_item.get("status") == "match"
            and contains_any(ckd_item_text, DKD_KEYWORDS)
            and not contains_any(ckd_item_text, CKD_KEYWORDS)
            and not ckd_stage_evidence
        ):
            ckd_negative_evidence = ckd_item.get("evidence") or collect_field_evidence(raw_row, ["西医诊断", "现病史", "既往史"], DKD_KEYWORDS, limit=2)
            set_judgment(
                judgments,
                "ckd_group_1_to_4",
                "not_match",
                ckd_negative_evidence,
                "当前证据仅支持 DKD 分期，不足以证明符合 CKD1-4 期这条纳入标准。",
            )

    if has_crs_text:
        crs_evidence = collect_field_evidence(raw_row, ["西医诊断", "现病史"], CRS_KEYWORDS, limit=2)
        set_judgment(
            judgments,
            "crs_group_1_to_5",
            "match",
            crs_evidence,
            "原文存在心肾综合征/CRS 的直接诊断表述，可归入 CRS 组。",
        )

    if judgments["dkd_group"]["status"] == "match":
        set_judgment(
            judgments,
            "pure_ckd_without_crs",
            "not_match",
            judgments["dkd_group"]["evidence"],
            "原文已支持 DKD，不能再视为单纯 CKD。",
        )
    elif judgments["ckd_group_1_to_4"]["status"] == "match" and judgments["crs_group_1_to_5"]["status"] != "match":
        pure_ckd_evidence = judgments["ckd_group_1_to_4"]["evidence"] or collect_field_evidence(raw_row, ["西医诊断", "现病史"], CKD_KEYWORDS, limit=2)
        set_judgment(
            judgments,
            "pure_ckd_without_crs",
            "match",
            pure_ckd_evidence,
            "原文支持 CKD，且未见 CRS 直接证据，可视为单纯 CKD。",
        )

    if row_contains_keywords(raw_row, ["刻下症", "现病史", "中医诊断"], EDEMA_KEYWORDS):
        edema_evidence = collect_field_evidence(raw_row, ["刻下症", "现病史", "中医诊断"], EDEMA_KEYWORDS, limit=3)
        set_judgment(
            judgments,
            "edema_disease",
            "match",
            edema_evidence,
            "原文存在水肿/浮肿相关直接描述，可支持水肿病分组。",
        )

    if row_contains_keywords(raw_row, ["中医诊断", "证型", "病性病机"], YANG_DEFICIENCY_KEYWORDS):
        yang_evidence = collect_field_evidence(raw_row, ["中医诊断", "证型", "病性病机"], YANG_DEFICIENCY_KEYWORDS, limit=2)
        set_judgment(
            judgments,
            "yang_deficiency_pattern",
            "match",
            yang_evidence,
            "中医诊断/证型中存在阳虚的直接表述，可支持阳虚证。",
        )
    elif judgments["yang_deficiency_pattern"]["status"] == "match":
        symptom_hits = collect_field_evidence(raw_row, TCM_GROUP_COLUMNS, YANG_DEFICIENCY_SYMPTOM_KEYWORDS, limit=3)
        if len(symptom_hits) < 2:
            set_judgment(
                judgments,
                "yang_deficiency_pattern",
                "unknown",
                symptom_hits,
                "缺少阳虚的直接表述，且症状体征支撑不足，暂记为信息不足。",
            )


def apply_post_corrections(evidence: Dict[str, Any]) -> None:
    judgments = evidence["judgments"]

    if evidence["sex"] == "male":
        for field in ["pregnancy", "lactation"]:
            item = judgments[field]
            if item["status"] == "unknown":
                item["status"] = "not_match"
                item["reason"] = append_reason_suffix(item["reason"], "男性患者，默认不属于妊娠或哺乳期")

    allergy_item = judgments["study_drug_allergy"]
    allergy_text = " ".join(allergy_item["evidence"]) or allergy_item["reason"]
    if has_negated_keyword(allergy_text, ALLERGY_NEGATION_KEYWORDS):
        allergy_item["status"] = "not_match"
        allergy_item["reason"] = append_reason_suffix(allergy_item["reason"], "原文包含明确否认过敏史表述")
    elif has_explicit_positive_keyword(allergy_text, ALLERGY_POSITIVE_KEYWORDS):
        allergy_item["status"] = "match"
        allergy_item["reason"] = append_reason_suffix(allergy_item["reason"], "原文包含明确药物过敏表述")


def merge_llm_payloads(row: Dict[str, Any], index: int, payloads: List[Dict[str, Any]]) -> Dict[str, Any]:
    judgments: Dict[str, Dict[str, Any]] = {}
    for payload in payloads:
        group_judgments = payload.get("judgments", {}) if isinstance(payload, dict) else {}
        if not isinstance(group_judgments, dict):
            continue
        for field_name, item in group_judgments.items():
            if not isinstance(item, dict):
                continue
            judgments[field_name] = {
                "status": normalize_status(item.get("status")),
                "evidence": [clean_text(x) for x in item.get("evidence", []) if clean_text(x)],
                "reason": clean_text(item.get("reason")),
            }

    all_fields = {field for fields in LLM_FIELD_GROUPS.values() for field in fields}
    normalized_judgments: Dict[str, Dict[str, Any]] = {}
    for field in all_fields:
        item = judgments.get(field, {})
        normalized_judgments[field] = {
            "status": normalize_status(item.get("status")),
            "evidence": [clean_text(x) for x in item.get("evidence", []) if clean_text(x)],
            "reason": clean_text(item.get("reason")),
        }

    evidence = {
        "patient_id": build_patient_id(row, index),
        "age": row.get("年龄"),
        "sex": normalize_sex(row.get("性别")),
        "raw_row": {str(k): clean_text(v) for k, v in row.items() if clean_text(v)},
        "judgments": normalized_judgments,
    }
    apply_post_corrections(evidence)
    apply_grouping_overrides(evidence)
    return evidence


def request_json_payload(
    llm_client: OpenAICompatibleClient,
    messages: List[Dict[str, str]],
    model: str,
    max_tokens: int,
    retries: int,
) -> Tuple[str, Dict[str, Any]]:
    last_raw = ""
    for _ in range(max(retries, 1)):
        raw_output = llm_client.chat_completion(messages=messages, model=model, max_tokens=max_tokens)
        last_raw = raw_output
        try:
            return raw_output, parse_json_object(raw_output)
        except Exception:  # noqa: BLE001
            continue
    return last_raw, {"judgments": {}, "_parse_failed": True}


def extract_patient_evidence(
    row: Dict[str, Any],
    index: int,
    llm_client: OpenAICompatibleClient,
    model: str,
) -> Tuple[Dict[str, Any], str, str]:
    patient_id = build_patient_id(row, index)
    patient_text = build_patient_text(row, patient_id)
    raw_sections: List[str] = []
    payloads: List[Dict[str, Any]] = []

    for group_name, fields in LLM_FIELD_GROUPS.items():
        raw_output, payload = request_json_payload(
            llm_client=llm_client,
            messages=build_group_prompt(group_name, patient_text, fields),
            model=model,
            max_tokens=GROUP_MAX_TOKENS[group_name],
            retries=SEGMENT_PARSE_RETRIES,
        )
        raw_sections.append(f"=== {group_name} ===\n{raw_output}")
        payloads.append(payload)

    evidence = merge_llm_payloads(row=row, index=index, payloads=payloads)
    return evidence, "\n\n".join(raw_sections), patient_text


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

    def evaluate_all(self, evidence: Dict[str, Any]) -> Dict[str, Any]:
        criteria_results: Dict[str, CriterionDecision] = {}
        for criterion in self.kb.criteria:
            decision = self.evaluate_criterion(criterion["criterion_code"], evidence)
            criteria_results[criterion["criterion_code"]] = decision

        group_results = self.evaluate_groups(criteria_results)
        final_result = self.summarize_trial(criteria_results, group_results)
        return {
            "criteria_results": {
                code: {
                    "status": item.status,
                    "evidence": item.evidence,
                    "reason": item.reason,
                }
                for code, item in criteria_results.items()
            },
            "group_results": group_results,
            "final_result": final_result,
        }

    def evaluate_criterion(self, code: str, evidence: Dict[str, Any]) -> CriterionDecision:
        judgments = evidence["judgments"]
        age = self.safe_float(evidence.get("age"))

        if code == "IN_GENERAL_001_EDEMA_DISEASE":
            return self.from_field(code, judgments["edema_disease"])
        if code == "IN_GENERAL_002_YANG_DEFICIENCY":
            return self.from_field(code, judgments["yang_deficiency_pattern"])
        if code == "IN_GENERAL_003_GOOD_ADHERENCE":
            return self.from_field(code, judgments["good_adherence"])
        if code == "IN_GENERAL_004_AGE_18_TO_80":
            if age is None:
                return CriterionDecision(code, "unknown", [], "缺少年龄信息。")
            evidence_text = [f"年龄: {age:g} 岁"]
            if 18 <= age <= 80:
                return CriterionDecision(code, "match", evidence_text, "年龄在 18-80 岁范围内。")
            return CriterionDecision(code, "not_match", evidence_text, "年龄不在 18-80 岁范围内。")

        if code == "IN_DKD_001_DKD_GROUP":
            return self.from_field(code, judgments["dkd_group"])
        if code == "IN_CKD_001_CKD_GROUP_1_TO_4":
            return self.from_field(code, judgments["ckd_group_1_to_4"])
        if code == "IN_CKD_002_EXCLUDE_DKD_AND_CRS":
            dkd_status = judgments["dkd_group"]["status"]
            crs_status = judgments["crs_group_1_to_5"]["status"]
            evidence_text = judgments["dkd_group"]["evidence"] + judgments["crs_group_1_to_5"]["evidence"]
            if dkd_status == "match" or crs_status == "match":
                return CriterionDecision(code, "not_match", evidence_text, "原文支持 DKD 或 CRS，不能归入单纯 CKD 组。")
            if dkd_status == "not_match" and crs_status == "not_match":
                return CriterionDecision(code, "match", evidence_text, "原文未支持 DKD 和 CRS，可保留 CKD 组。")
            return CriterionDecision(code, "unknown", evidence_text, "DKD/CRS 排除信息不足。")
        if code == "IN_CRS_001_CRS_GROUP_1_TO_5":
            return self.from_field(code, judgments["crs_group_1_to_5"])
        if code == "IN_CRS_002_EXCLUDE_PURE_CKD_AND_DKD":
            pure_ckd_status = judgments["pure_ckd_without_crs"]["status"]
            dkd_status = judgments["dkd_group"]["status"]
            evidence_text = judgments["pure_ckd_without_crs"]["evidence"] + judgments["dkd_group"]["evidence"]
            if pure_ckd_status == "match" or dkd_status == "match":
                return CriterionDecision(code, "not_match", evidence_text, "原文支持单纯 CKD 或 DKD，不能归入 CRS 组。")
            if pure_ckd_status == "not_match" and dkd_status == "not_match":
                return CriterionDecision(code, "match", evidence_text, "原文未支持单纯 CKD 和 DKD，可保留 CRS 组。")
            return CriterionDecision(code, "unknown", evidence_text, "单纯 CKD/DKD 排除信息不足。")

        if code == "EX_001_OTHER_CAUSE_OF_EDEMA":
            return self.from_field(code, judgments["other_cause_of_edema"])
        if code == "EX_002_HEMODIALYSIS_OR_CKD5":
            hemodialysis = judgments["hemodialysis"]
            ckd5 = judgments["ckd5"]
            evidence_text = hemodialysis["evidence"] + ckd5["evidence"]
            if hemodialysis["status"] == "match" or ckd5["status"] == "match":
                return CriterionDecision(code, "match", evidence_text, "原文提示血透或 CKD5 期。")
            if hemodialysis["status"] == "not_match" and ckd5["status"] == "not_match":
                return CriterionDecision(code, "not_match", evidence_text, "原文未提示血透或 CKD5 期。")
            return CriterionDecision(code, "unknown", evidence_text, "血透或 CKD5 期信息不足。")
        if code == "EX_003_STUDY_DRUG_ALLERGY":
            return self.from_field(code, judgments["study_drug_allergy"])
        if code == "EX_004_PREGNANCY_OR_LACTATION":
            preg = judgments["pregnancy"]
            lact = judgments["lactation"]
            evidence_text = preg["evidence"] + lact["evidence"]
            if preg["status"] == "match" or lact["status"] == "match":
                return CriterionDecision(code, "match", evidence_text, "原文提示妊娠期或哺乳期。")
            if preg["status"] == "not_match" and lact["status"] == "not_match":
                return CriterionDecision(code, "not_match", evidence_text, "原文未提示妊娠期或哺乳期。")
            return CriterionDecision(code, "unknown", evidence_text, "妊娠或哺乳信息不足。")
        if code == "EX_005_PSYCHIATRIC_OR_COGNITIVE_DISORDER":
            psych = judgments["psychiatric_disorder"]
            cog = judgments["cognitive_impairment"]
            evidence_text = psych["evidence"] + cog["evidence"]
            if psych["status"] == "match" or cog["status"] == "match":
                return CriterionDecision(code, "match", evidence_text, "原文提示精神疾病或智力/认知障碍。")
            if psych["status"] == "not_match" and cog["status"] == "not_match":
                return CriterionDecision(code, "not_match", evidence_text, "原文未提示精神疾病或智力/认知障碍。")
            return CriterionDecision(code, "unknown", evidence_text, "精神疾病或智力/认知障碍信息不足。")

        return CriterionDecision(code, "unknown", [], "未实现该条款。")

    @staticmethod
    def from_field(code: str, field_item: Dict[str, Any]) -> CriterionDecision:
        return CriterionDecision(
            criterion_code=code,
            status=field_item.get("status", "unknown"),
            evidence=field_item.get("evidence", []),
            reason=field_item.get("reason", ""),
        )

    @staticmethod
    def safe_float(value: Any) -> float | None:
        try:
            if value is None or value == "":
                return None
            return float(value)
        except Exception:  # noqa: BLE001
            return None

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
        "任务开始 | input=%s | total_rows=%s | model=%s | run_id=%s | retries=%s | save_every=%s",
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
                    evidence, llm_raw_output, patient_text = extract_patient_evidence(
                        row=row_dict,
                        index=row_index,
                        llm_client=llm_client,
                        model=runtime_config.model,
                    )
                    llm_duration_seconds = time.perf_counter() - llm_start
                    judged = rule_engine.evaluate_all(evidence)
                    row_duration_seconds = time.perf_counter() - row_start

                    output_row = {
                        "patient_id": evidence["patient_id"],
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
                        "patient_id": evidence["patient_id"],
                        "row_index": row_index,
                        "source_row_index": source_row_index,
                        "row_status": "success",
                        "attempts_used": attempt,
                        "row_duration_seconds": round(row_duration_seconds, 4),
                        "llm_duration_seconds": round(llm_duration_seconds, 4),
                        "input_row": {k: clean_text(v) for k, v in row_dict.items()},
                        "patient_text": patient_text,
                        "patient_evidence": evidence,
                        "judgement": judged,
                        "llm_raw_output": llm_raw_output,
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
