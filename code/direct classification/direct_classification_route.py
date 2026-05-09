"""单条病例的 direct classification 处理入口。"""

from __future__ import annotations

import traceback
from time import perf_counter
from typing import Any, Dict

from config import normalize_disease_name
from logger_utils import format_gpu_snapshot, get_gpu_snapshot
from models import RowTiming
from parser import normalize_direct_classification_payload, parse_model_json
from postprocess import (
    build_direct_success_output_row,
    build_error_output_row,
    build_patient_text,
    patient_text_warning,
)
from prompts import get_prompt_bundle
from utils import coerce_text


def process_row(
    row_dict: Dict[str, Any],
    runtime_config: Any,
    llm_client: Any,
    logger: Any,
) -> Dict[str, Any]:
    """处理单条病例的直接三分类流程。"""

    patient_text = build_patient_text(row_dict)
    prompt_name = ""
    llm_raw_output = ""
    raw_payload = None
    timing = RowTiming()
    row_start = perf_counter()
    gpu_before_text = format_gpu_snapshot(get_gpu_snapshot())

    try:
        case_id = coerce_text(row_dict.get("病例编号"))
        disease_code = normalize_disease_name(row_dict.get("疾病名称"))
        if not disease_code:
            raise ValueError(f"无法识别疾病名称: {row_dict.get('疾病名称')}")

        warning_message = patient_text_warning(patient_text)
        if warning_message == "patient_text 为空，无法完成直接判定":
            raise ValueError(warning_message)
        if warning_message:
            logger.warning("病例编号=%s | %s", case_id, warning_message)

        prompt_bundle = get_prompt_bundle(
            disease_code=disease_code,
            patient_text=patient_text,
            row_dict=row_dict,
        )
        prompt_name = prompt_bundle["name"]

        llm_start = perf_counter()
        llm_raw_output = llm_client.chat_completion(
            prompt_bundle["messages"],
            runtime_config.model,
        )
        timing.llm_duration_seconds = perf_counter() - llm_start

        parse_start = perf_counter()
        raw_payload = parse_model_json(llm_raw_output)
        normalized_result = normalize_direct_classification_payload(
            payload=raw_payload,
            patient_id=case_id or "unknown",
            disease_name=disease_code,
        )
        timing.parse_duration_seconds = perf_counter() - parse_start
        timing.row_duration_seconds = perf_counter() - row_start

        output_row = build_direct_success_output_row(
            original_row=row_dict,
            patient_text=patient_text,
            prompt_name=prompt_name,
            model_name=runtime_config.model,
            llm_raw_output=llm_raw_output,
            parsed_json=raw_payload,
            normalized_result=normalized_result,
            timing=timing,
            run_id=runtime_config.run_id,
        )
        output_row["_payload_variant"] = getattr(llm_client, "last_payload_variant", "")
        output_row["_gpu_before"] = gpu_before_text
        output_row["_gpu_after"] = format_gpu_snapshot(get_gpu_snapshot())
        return output_row

    except Exception as exc:
        timing.row_duration_seconds = perf_counter() - row_start
        logger.error(
            "单条病例处理失败 | 病例编号=%s | 疾病=%s | 错误=%s\n%s",
            row_dict.get("病例编号", ""),
            row_dict.get("疾病名称", ""),
            exc,
            traceback.format_exc(),
        )
        output_row = build_error_output_row(
            original_row=row_dict,
            patient_text=patient_text,
            prompt_name=prompt_name,
            model_name=runtime_config.model,
            llm_raw_output=llm_raw_output,
            parsed_json=raw_payload,
            timing=timing,
            run_id=runtime_config.run_id,
            error_message=str(exc),
        )
        output_row["_payload_variant"] = getattr(llm_client, "last_payload_variant", "")
        output_row["_gpu_before"] = gpu_before_text
        output_row["_gpu_after"] = format_gpu_snapshot(get_gpu_snapshot())
        return output_row
