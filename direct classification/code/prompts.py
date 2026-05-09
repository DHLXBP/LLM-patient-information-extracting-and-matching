"""direct classification 项目的提示词模板。

这个项目只做“直接三分类判断”，不做抽取，不走 Python 规则层。
因此这里的提示词全部围绕：
- 逐条审查 criteria_review
- 输出严格 JSON
- 最终给出 final_label / final_reason
展开。
"""

from __future__ import annotations

from typing import Any, Dict, List

from utils import coerce_text


SYSTEM_PROMPT = """
你是一个严格的临床标准审查器。

你的任务是：
1. 必须逐条审查给定疾病的专用判定条款；
2. 只能依据患者原文判断，不得引入外部医学常识补全；
3. 不得把“未提及”当作“阴性”；
4. 必须先逐条判断，再给出总体结论；
5. 总体结论只能是：
   - 符合
   - 信息不足
   - 不符合
6. 输出必须严格符合 JSON schema；
7. 不要输出 JSON 之外的任何文字。

逐条 judgment 只能取：
- 符合
- 信息不足
- 不符合
""".strip()


def _build_context_block(row_dict: Dict[str, Any], patient_text: str) -> str:
    """把病例编号、年龄、患者原文整理成统一上下文。"""

    patient_id = coerce_text(row_dict.get("病例编号")) or "unknown"
    age_text = coerce_text(row_dict.get("年龄")) or "unknown"
    return (
        f"【病例编号】\n{patient_id}\n\n"
        f"【年龄】\n{age_text}\n\n"
        f"【患者原文】\n{patient_text}"
    )


def _build_json_schema_hint(disease_code: str) -> str:
    """给模型一个清晰但不过分冗长的 JSON 结构提示。"""

    base_lines = [
        "{",
        '  "patient_id": "string",',
        f'  "disease_name": "{disease_code}",',
        '  "criteria_review": [',
        "    {",
        '      "criterion_id": "string",',
        '      "criterion_text": "string",',
        '      "judgment": "符合 | 信息不足 | 不符合",',
        '      "evidence": ["string"],',
        '      "reason": "string"',
        "    }",
        "  ],",
        '  "final_label": "符合 | 信息不足 | 不符合",',
    ]

    if disease_code == "CRS":
        base_lines.append(
            '  "final_subtype": "acute_cardiac_plus_acute_renal | acute_cardiac_plus_chronic_renal | chronic_cardiac_plus_acute_renal | chronic_cardiac_plus_chronic_renal | indeterminate",'
        )

    base_lines.extend(
        [
            '  "final_reason": "string",',
            '  "missing_items": ["string"],',
            '  "conflict_items": ["string"]',
            "}",
        ]
    )
    return "\n".join(base_lines)


def build_dkd_prompt(patient_text: str, row_dict: Dict[str, Any]) -> str:
    """构建 DKD 直接三分类 user prompt。"""

    context_block = _build_context_block(row_dict, patient_text)
    schema_hint = _build_json_schema_hint("DKD")
    return (
        "请根据以下 DKD 专用判定规则，对患者进行逐条审查，并给出最终结论。\n\n"
        f"{context_block}\n\n"
        "DKD 判定逻辑：\n"
        "A. 必须先看是否有明确糖尿病病史或诊断；\n"
        "B. 必须看是否存在“糖尿病与尿蛋白/肾功能变化存在因果关系”的证据；\n"
        "C. 必须看是否排除其他原发性/继发性肾小球疾病与系统性疾病；\n"
        "D. 在 A、B、C 基础上，再判断以下 3 个分支中是否满足至少 1 个：\n"
        "   D1. UACR≥30 mg/g 或 UAER≥30 mg/24h，且 3–6 个月内复查 3 次中 2 次达标，并排除感染等干扰因素；\n"
        "   D2. eGFR<60 且持续 3 个月以上；\n"
        "   D3. 肾活检符合 DKD 病理改变。\n\n"
        "总体结论规则：\n"
        "- 只有 A、B、C 有明确支持，且 D1/D2/D3 至少 1 个明确满足，才能判为“符合”；\n"
        "- 若存在明确反证，使其不满足关键条件，则判为“不符合”；\n"
        "- 若关键条件缺少必要信息，无法明确判断，则判为“信息不足”。\n\n"
        "criteria_review 必须按以下 criterion_id 输出：\n"
        '- "A_dm_history_or_diagnosis"\n'
        '- "B_causal_relation"\n'
        '- "C_exclusion_of_other_diseases"\n'
        '- "D1_albuminuria_branch"\n'
        '- "D2_egfr_branch"\n'
        '- "D3_biopsy_branch"\n\n'
        "输出必须严格符合下面的 JSON 结构，不允许输出 JSON 之外的任何文字：\n"
        f"{schema_hint}"
    )


def build_ckd_prompt(patient_text: str, row_dict: Dict[str, Any]) -> str:
    """构建 CKD 直接三分类 user prompt。"""

    context_block = _build_context_block(row_dict, patient_text)
    schema_hint = _build_json_schema_hint("CKD")
    return (
        "请根据以下 CKD 专用判定规则，对患者进行逐条审查，并给出最终结论。\n\n"
        f"{context_block}\n\n"
        "CKD 判定逻辑：\n"
        "A. 判断是否存在以下任一肾损伤标志：\n"
        "   A1. 白蛋白尿（UAER≥30 mg/24h 或 UACR≥30 mg/g）\n"
        "   A2. 尿沉渣异常\n"
        "   A3. 肾小管相关病变\n"
        "   A4. 组织学异常\n"
        "   A5. 影像学结构异常\n"
        "   A6. 肾移植病史\n"
        "B. 或者判断是否存在 eGFR<60\n"
        "C. 对 A 或 B 中成立的异常，必须进一步判断其是否持续超过 3 个月\n\n"
        "总体结论规则：\n"
        "- 若 A 或 B 至少 1 项明确满足，且有“持续超过 3 个月”的明确证据，则判为“符合”；\n"
        "- 若有明确反证表明不满足，且无其他满足项，则判为“不符合”；\n"
        "- 若存在异常线索，但缺少“持续超过 3 个月”的关键信息，或关键字段未提及，则判为“信息不足”。\n\n"
        "criteria_review 必须按以下 criterion_id 输出：\n"
        '- "A1_albuminuria"\n'
        '- "A2_urine_sediment_abnormality"\n'
        '- "A3_tubular_related_lesion"\n'
        '- "A4_histology_abnormality"\n'
        '- "A5_imaging_structural_abnormality"\n'
        '- "A6_kidney_transplant_history"\n'
        '- "B_egfr_lt_60"\n'
        '- "C_duration_over_3_months"\n\n'
        "输出必须严格符合下面的 JSON 结构，不允许输出 JSON 之外的任何文字：\n"
        f"{schema_hint}"
    )


def build_crs_prompt(patient_text: str, row_dict: Dict[str, Any]) -> str:
    """构建 CRS 直接三分类 user prompt。"""

    context_block = _build_context_block(row_dict, patient_text)
    schema_hint = _build_json_schema_hint("CRS")
    return (
        "请根据以下 CRS 专用判定规则，对患者进行逐条审查，并给出最终结论。\n\n"
        f"{context_block}\n\n"
        "CRS 操作化判定逻辑：\n\n"
        "第一步：判断是否存在“心脏成分”\n"
        "A1. 急性心衰：急性起病 + 典型症状 + 典型体征 + 急性心衰 BNP/NT-proBNP 阈值支持 + 胸片支持\n"
        "A2. 慢性心衰：相关症状 + 相关体征 + BNP>35 和/或 NT-proBNP>125（但单项生物标志物不能单独诊断）+ 超声心动图提示结构或功能异常\n\n"
        "第二步：判断是否存在“肾脏成分”\n"
        "B1. 急性肾损伤/急性肾衰竭：48h 内血肌酐增加≥26.5 μmol/L，或 7d 内血肌酐增加≥1.5 倍，或尿量<0.5 ml/kg/h 持续超过 6h；对于既往血肌酐未知且又不伴少尿者，不能仅凭该标准诊断\n"
        "B2. 慢性肾衰竭：CKD 病史、长期夜尿增多、无失血情况下中重度贫血、高磷低钙伴 iPTH 升高、双肾缩小等支持证据；但某些例外病种可不表现为双肾缩小\n\n"
        "第三步：汇总 CRS\n"
        "- 若心脏成分明确满足，且肾脏成分明确满足，则总体可判为“符合”；\n"
        "- 若存在明确反证，表明心脏成分或肾脏成分不成立，则总体倾向“不符合”；\n"
        "- 若仅有一侧成分成立，或另一侧关键证据缺失，则判为“信息不足”。\n\n"
        "这是项目内的操作化判断，不替代临床医生诊断。\n\n"
        "criteria_review 必须按以下 criterion_id 输出：\n"
        '- "A1_acute_heart_failure"\n'
        '- "A2_chronic_heart_failure"\n'
        '- "B1_acute_kidney_injury"\n'
        '- "B2_chronic_kidney_failure"\n'
        '- "C_cardiac_component_overall"\n'
        '- "D_renal_component_overall"\n\n'
        "请同时给出 final_subtype，可选值只有：\n"
        "- acute_cardiac_plus_acute_renal\n"
        "- acute_cardiac_plus_chronic_renal\n"
        "- chronic_cardiac_plus_acute_renal\n"
        "- chronic_cardiac_plus_chronic_renal\n"
        "- indeterminate\n\n"
        "输出必须严格符合下面的 JSON 结构，不允许输出 JSON 之外的任何文字：\n"
        f"{schema_hint}"
    )


PROMPT_REGISTRY: Dict[str, Dict[str, Any]] = {
    "DKD": {"name": "dkd_direct_classification_v2", "builder": build_dkd_prompt},
    "CKD": {"name": "ckd_direct_classification_v2", "builder": build_ckd_prompt},
    "CRS": {"name": "crs_direct_classification_v2", "builder": build_crs_prompt},
}


def get_prompt_bundle(disease_code: str, patient_text: str, row_dict: Dict[str, Any]) -> Dict[str, List[Dict[str, str]]]:
    """根据疾病代码返回 direct classification 所需的 messages。"""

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
