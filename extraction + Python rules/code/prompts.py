"""`extraction + Python rules` 项目的提示词模板。

这条路线只做“结构化抽取”，
最终是否符合 DKD / CKD / CRS 由 Python 规则层判断。
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from utils import coerce_text


SYSTEM_PROMPT = """
你是一个临床文本信息抽取器。

你的任务是：
1. 只根据给定疾病的专用抽取要求，从患者原文中抽取结构化字段；
2. 不做最终“符合/信息不足/不符合”的总体判断；
3. 每个字段都必须给出 status、value、evidence、reason；
4. 不得依据外部医学常识补全；
5. 原文未明确提及时，status 必须返回 unknown；
6. 原文前后矛盾时，status 返回 conflict；
7. 输出必须严格符合 JSON 结构；
8. 不要输出 JSON 之外的任何文字；
9. JSON 字符串内部不要再使用英文双引号 "；
10. evidence 和 reason 尽量简短，避免复制整段原文。

status 只能取：
- positive
- negative
- unknown
- conflict
""".strip()


DKD_FIELD_DESCRIPTIONS: List[Tuple[str, str, bool]] = [
    ("dm_history_or_dm_diagnosis", "是否有明确糖尿病病史或诊断", False),
    ("causal_relation_dm_and_kidney_change", "是否提到糖尿病与尿蛋白/肾功能变化存在因果关系", False),
    ("other_glomerular_or_systemic_disease_excluded", "是否明确排除其他原发性/继发性肾小球疾病或系统性疾病", False),
    ("uacr_ge_30", "是否有 UACR ≥ 30 mg/g 的证据", True),
    ("uaer_ge_30", "是否有 UAER ≥ 30 mg/24h 的证据", True),
    ("repeat_test_3_to_6_months_2_of_3_positive", "是否有 3 到 6 个月内复查 3 次中 2 次达标的证据", False),
    ("infection_or_other_interference_excluded", "是否明确排除感染等干扰因素", False),
    ("egfr_lt_60_over_3_months", "是否有 eGFR < 60 且持续 3 个月以上的证据", True),
    ("renal_biopsy_consistent_with_dkd", "是否有肾活检符合 DKD 病理改变的证据", False),
]

CKD_FIELD_DESCRIPTIONS: List[Tuple[str, str, bool]] = [
    ("albuminuria", "是否存在白蛋白尿（UAER ≥ 30 mg/24h 或 UACR ≥ 30 mg/g）", True),
    ("urine_sediment_abnormality", "是否存在尿沉渣异常", False),
    ("tubular_disease_or_tubular_related_lesion", "是否存在肾小管相关病变", False),
    ("histology_abnormality", "是否存在组织学异常", False),
    ("imaging_structural_abnormality", "是否存在影像学结构异常", False),
    ("kidney_transplant_history", "是否有肾移植病史", False),
    ("egfr_lt_60", "是否存在 eGFR < 60", True),
    ("duration_over_3_months", "上述异常是否持续超过 3 个月", False),
]

CRS_FIELD_DESCRIPTIONS: List[Tuple[str, str, bool]] = [
    ("acute_hf_onset_rapid", "是否有急性起病或数分钟至数日加重", False),
    ("acute_hf_typical_symptoms", "是否有急性心衰典型症状", False),
    ("acute_hf_typical_signs", "是否有急性心衰典型体征", False),
    ("acute_hf_bnp_or_ntprobnp_threshold_met", "是否达到急性心衰 BNP/NT-proBNP 诊断阈值", False),
    ("acute_hf_chest_xray_support", "胸片是否支持急性心衰", False),
    ("chronic_hf_symptoms", "是否有慢性心衰相关症状", False),
    ("chronic_hf_signs", "是否有慢性心衰相关体征", False),
    ("chronic_hf_bnp_or_ntprobnp_support", "是否有 BNP>35 和/或 NT-proBNP>125 的证据", False),
    ("chronic_hf_echo_support", "超声心动图是否提示心脏结构或功能异常", False),
    ("aki_scr_increase_48h_ge_26_5", "48 小时内血肌酐是否增加 ≥26.5 μmol/L", False),
    ("aki_scr_increase_7d_ge_1_5x", "7 天内血肌酐是否增加 ≥1.5 倍", False),
    ("aki_urine_output_lt_0_5_for_6h", "尿量是否 <0.5 ml/kg/h 且超过 6 小时", False),
    ("aki_baseline_scr_known_or_oliguria_present", "是否有既往肌酐可比对，或存在少尿信息", False),
    ("urine_creatinine_excretion_decrease", "是否有尿肌酐排泄量明显或进行性减少", False),
    ("chronic_kidney_failure_ckd_history", "是否有 CKD 病史", False),
    ("chronic_kidney_failure_long_term_nocturia", "是否有长期夜尿增多", False),
    ("chronic_kidney_failure_moderate_severe_anemia_without_bleeding", "是否有无失血情况下的中重度贫血", False),
    ("chronic_kidney_failure_hyperphosphatemia", "是否有明显高磷血症", False),
    ("chronic_kidney_failure_hypocalcemia_with_ipth_elevated", "是否有低钙并 iPTH 升高", False),
    ("chronic_kidney_failure_bilateral_small_kidneys_ultrasound", "超声是否提示双肾缩小", False),
    ("chronic_kidney_failure_exception_disease_present", "是否存在虽为慢性肾衰竭但肾脏不缩小或可增大的例外病种提示", False),
]


def _build_patient_block(row_dict: Dict[str, Any], patient_text: str) -> str:
    """把病例编号、年龄、患者原文整理成统一输入块。"""

    patient_id = coerce_text(row_dict.get("病例编号")) or "unknown"
    age_text = coerce_text(row_dict.get("年龄")) or "unknown"
    return (
        f"【病例编号】\n{patient_id}\n\n"
        f"【年龄】\n{age_text}\n\n"
        f"【患者原文】\n{patient_text}"
    )


def _build_json_skeleton(field_descriptions: List[Tuple[str, str, bool]]) -> str:
    """根据字段列表生成稳定的 JSON 骨架文本。"""

    lines = [
        "{",
        '  "patient_id": "string",',
        '  "disease_name": "疾病代码",',
    ]

    for field_name, _description, has_unit in field_descriptions:
        lines.append(f'  "{field_name}": {{')
        lines.append('    "status": "positive | negative | unknown | conflict",')
        lines.append('    "value": "string | number | boolean | null",')
        if has_unit:
            lines.append('    "unit": "string | null",')
        lines.append('    "evidence": ["string"],')
        lines.append('    "reason": "string"')
        lines.append("  },")

    lines.append('  "notes": ["string"]')
    lines.append("}")
    return "\n".join(lines)


def _build_field_description_lines(field_descriptions: List[Tuple[str, str, bool]]) -> str:
    """把字段说明列表拼成自然语言条目。"""

    return "\n".join(f"{index}. {description}" for index, (_field_name, description, _has_unit) in enumerate(field_descriptions, start=1))


def _build_prompt(
    title: str,
    disease_name: str,
    patient_text: str,
    row_dict: Dict[str, Any],
    criteria_text: str,
    field_descriptions: List[Tuple[str, str, bool]],
) -> str:
    """构建某个疾病的完整抽取型 user prompt。"""

    patient_block = _build_patient_block(row_dict, patient_text)
    field_lines = _build_field_description_lines(field_descriptions)
    json_skeleton = _build_json_skeleton(field_descriptions).replace("疾病代码", disease_name)
    return (
        f"请根据以下 {title} 专用抽取要求，从患者原文中提取信息。\n\n"
        f"{patient_block}\n\n"
        f"{criteria_text}\n\n"
        "抽取字段说明：\n"
        f"{field_lines}\n\n"
        "要求：\n"
        "- 每个字段都返回 status、value、evidence、reason\n"
        "- 若该字段包含数值单位，请同时返回 unit\n"
        "- 若原文没有明确提及，则 status=unknown\n"
        "- 若原文前后矛盾，则 status=conflict\n"
        "- 不做最终总体结论\n"
        "- 若原文直接出现诊断标准短语，例如“UACR≥30 mg/g 或 UAER≥30 mg/24 h，且在 3-6 个月内重复检查，3 次中有 2 次达到或超过临界值，排除感染等其他干扰因素”或“eGFR<60 且 3 个月以上”，即使没有单独给出具体检验值，也可以将对应字段判为 positive\n"
        "- evidence 最多保留 1 到 2 条最关键短证据，每条尽量简短\n"
        "- reason 只写 1 句短理由，避免复制整段原文\n"
        '- JSON 字符串内部不要再使用英文双引号 "；如需强调请改用中文引号或直接省略引号\n'
        "- 不要在字符串内部输出原始换行\n"
        "- 输出必须严格为 JSON，不要输出 JSON 之外的任何文字\n\n"
        "输出 JSON 骨架如下：\n"
        f"{json_skeleton}"
    )


def build_dkd_prompt(patient_text: str, row_dict: Dict[str, Any]) -> str:
    """构建 DKD 抽取提示词。"""

    criteria_text = (
        "DKD 核心抽取逻辑：\n"
        "A. 是否存在明确糖尿病病史或诊断；\n"
        "B. 是否提到糖尿病与尿蛋白/肾功能变化存在因果关系；\n"
        "C. 是否明确排除其他原发性/继发性肾小球疾病或系统性疾病；\n"
        "D. 是否满足以下任一分支：\n"
        "   - UACR≥30 mg/g 或 UAER≥30 mg/24h，且 3 到 6 个月内复查 3 次中有 2 次达标，并排除感染等干扰因素；\n"
        "   - eGFR<60 且持续 3 个月以上；\n"
        "   - 肾活检符合 DKD 病理改变。"
    )
    return _build_prompt("DKD", "DKD", patient_text, row_dict, criteria_text, DKD_FIELD_DESCRIPTIONS)


def build_ckd_prompt(patient_text: str, row_dict: Dict[str, Any]) -> str:
    """构建 CKD 抽取提示词。"""

    criteria_text = (
        "CKD 核心抽取逻辑：\n"
        "A. 是否存在任一肾损伤标志：白蛋白尿、尿沉渣异常、肾小管相关病变、组织学异常、影像学结构异常、肾移植病史；\n"
        "B. 是否存在 eGFR<60；\n"
        "C. 上述异常是否持续超过 3 个月。"
    )
    return _build_prompt("CKD", "CKD", patient_text, row_dict, criteria_text, CKD_FIELD_DESCRIPTIONS)


def build_crs_prompt(patient_text: str, row_dict: Dict[str, Any]) -> str:
    """构建 CRS 抽取提示词。"""

    criteria_text = (
        "CRS 抽取逻辑：\n"
        "第一部分，心脏成分：抽取急性心衰与慢性心衰相关证据；\n"
        "第二部分，肾脏成分：抽取急性肾损伤与慢性肾衰竭相关证据；\n"
        "第三部分，仅做信息抽取，不做最终 CRS 结论。"
    )
    return _build_prompt("CRS", "CRS", patient_text, row_dict, criteria_text, CRS_FIELD_DESCRIPTIONS)


PROMPT_REGISTRY = {
    "DKD": {"name": "dkd_extraction_v4", "builder": build_dkd_prompt},
    "CKD": {"name": "ckd_extraction_v4", "builder": build_ckd_prompt},
    "CRS": {"name": "crs_extraction_v4", "builder": build_crs_prompt},
}


def get_prompt_bundle(disease_code: str, patient_text: str, row_dict: Dict[str, Any]) -> Dict[str, List[Dict[str, str]]]:
    """根据疾病代码返回要发送给 LLM 的 messages。"""

    if disease_code not in PROMPT_REGISTRY:
        raise ValueError(f"不支持的疾病代码: {disease_code}")

    prompt_item = PROMPT_REGISTRY[disease_code]
    user_prompt = prompt_item["builder"](patient_text, row_dict)
    return {
        "name": prompt_item["name"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }
