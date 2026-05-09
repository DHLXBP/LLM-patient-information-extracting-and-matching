"""`direct classification` 项目的独立入口。

这条路线不走 Python 规则层，而是由 LLM 直接给出结构化三分类结果。

如果你在命令行里运行，可以传 `--input`、`--model` 等参数。
如果你在 PyCharm 里运行，也可以直接把参数写在本文件顶部的
`PYCHARM_*` 配置里，然后点击运行按钮。
"""

from __future__ import annotations

import argparse
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from config import (
    DEFAULT_API_KEY,
    DEFAULT_BASE_URL,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_SEED,
    DEFAULT_TIMEOUT_SECONDS,
    RuntimeConfig,
    build_default_output_path,
    discover_default_input_file,
    ensure_runtime_directories,
    make_run_id,
    resolve_user_path,
)
from direct_classification_route import process_row
from evaluation import evaluate_predictions
from excel_io import read_input_excel, write_output_excel
from llm_client import OpenAICompatibleClient
from logger_utils import (
    close_logger,
    format_gpu_snapshot,
    get_gpu_snapshot,
    setup_run_logger,
    write_rows_txt,
    write_summary_txt,
)
from postprocess import build_row_log_record, prepare_output_dataframe
from review_export import export_review_files


# PyCharm 直接运行配置。
# 如果你想在 PyCharm 里“打开 main.py 直接点运行”，
# 就把下面的开关改成 True，然后填写路径和模型参数。
USE_PYCHARM_DIRECT_CONFIG = True
PYCHARM_INPUT_EXCEL = r"data/test_data_30.xlsx"
PYCHARM_OUTPUT_EXCEL = r""
PYCHARM_MODEL = "unsloth/qwen3.5-9b" #DEFAULT_MODEL
PYCHARM_BASE_URL = DEFAULT_BASE_URL
PYCHARM_API_KEY = DEFAULT_API_KEY
PYCHARM_TIMEOUT = DEFAULT_TIMEOUT_SECONDS
PYCHARM_MAX_TOKENS = DEFAULT_MAX_TOKENS
PYCHARM_SEED = DEFAULT_SEED


def parse_args() -> argparse.Namespace:
    """解析命令行参数。"""

    parser = argparse.ArgumentParser(description="运行 direct classification 批处理流程")
    parser.add_argument("--input", help='输入 Excel 路径，例如 "data/test_data_30.xlsx"')
    parser.add_argument("--output", help='输出 Excel 路径，例如 "result/direct classification/outputs/output.xlsx"')
    parser.add_argument("--model", default=DEFAULT_MODEL, help="LM Studio 中加载的模型名称")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="LM Studio OpenAI 兼容接口地址")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="单次 LLM 请求超时时间（秒）")
    parser.add_argument("--api-key", default=DEFAULT_API_KEY, help="OpenAI 兼容接口 API Key")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS, help="单次请求 max_tokens")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="LLM 随机种子")
    return parser.parse_args()


def build_pycharm_direct_args() -> argparse.Namespace:
    """为 PyCharm 直接运行构建参数对象。"""

    if not PYCHARM_INPUT_EXCEL.strip():
        raise ValueError("USE_PYCHARM_DIRECT_CONFIG=True 时，必须填写 PYCHARM_INPUT_EXCEL")

    return argparse.Namespace(
        input=PYCHARM_INPUT_EXCEL,
        output=PYCHARM_OUTPUT_EXCEL or None,
        model=PYCHARM_MODEL,
        base_url=PYCHARM_BASE_URL,
        timeout=PYCHARM_TIMEOUT,
        api_key=PYCHARM_API_KEY,
        max_tokens=PYCHARM_MAX_TOKENS,
        seed=PYCHARM_SEED,
    )


def build_runtime_config(args: argparse.Namespace) -> RuntimeConfig:
    """把参数整理成统一的运行配置对象。"""

    input_path = resolve_user_path(args.input) if args.input else discover_default_input_file()
    run_id = make_run_id()
    output_path = resolve_user_path(args.output) if args.output else build_default_output_path(run_id=run_id, input_path=input_path)

    return RuntimeConfig(
        input_path=input_path,
        output_path=output_path,
        model=args.model,
        base_url=args.base_url,
        run_id=run_id,
        timeout_seconds=args.timeout,
        api_key=args.api_key,
        max_tokens=args.max_tokens,
        seed=args.seed,
    )


def create_llm_client(runtime_config: RuntimeConfig) -> OpenAICompatibleClient:
    """根据运行配置创建 LLM 客户端。"""

    return OpenAICompatibleClient(
        base_url=runtime_config.base_url,
        timeout_seconds=runtime_config.timeout_seconds,
        api_key=runtime_config.api_key,
        sampling_config=runtime_config.sampling_config,
        max_tokens=runtime_config.max_tokens,
        seed=runtime_config.seed,
        payload_variant_labels=runtime_config.payload_variant_labels,
    )


def write_evaluation_artifact(runtime_config: RuntimeConfig, evaluation_result: Dict[str, Any]) -> Path:
    """把评估结果写成 txt。"""

    evaluation_path = runtime_config.log_dir / f"run_{runtime_config.run_id}_evaluation.txt"
    write_summary_txt(evaluation_result, evaluation_path)
    return evaluation_path


def run_pipeline(runtime_config: RuntimeConfig, llm_client: Optional[Any] = None) -> Dict[str, Any]:
    """执行整批 direct classification 流程。"""

    ensure_runtime_directories([runtime_config.output_dir, runtime_config.log_dir, runtime_config.review_dir])

    run_start_time = datetime.now()
    logger, log_path = setup_run_logger(runtime_config.log_dir, runtime_config.run_id)
    summary_path = runtime_config.log_dir / f"run_{runtime_config.run_id}_summary.txt"
    rows_path = runtime_config.log_dir / f"run_{runtime_config.run_id}_rows.txt"

    output_rows = []
    row_logs = []
    evaluation_path: Optional[Path] = None
    review_paths: Dict[str, str] = {}
    gpu_start_snapshot = get_gpu_snapshot()

    try:
        logger.info("任务开始 | run_id=%s", runtime_config.run_id)
        logger.info("输入文件: %s", runtime_config.input_path)
        logger.info("输出文件: %s", runtime_config.output_path)
        logger.info("启动时 GPU: %s", format_gpu_snapshot(gpu_start_snapshot))
        logger.info(
            "模型=%s | base_url=%s | max_tokens=%s | seed=%s",
            runtime_config.model,
            runtime_config.base_url,
            runtime_config.max_tokens,
            runtime_config.seed,
        )

        input_dataframe = read_input_excel(runtime_config.input_path)
        logger.info("读取输入成功，总条数=%s", len(input_dataframe))

        active_client = llm_client or create_llm_client(runtime_config)

        for _, row in input_dataframe.iterrows():
            row_dict = {column: row[column] for column in input_dataframe.columns}
            output_row = process_row(
                row_dict=row_dict,
                runtime_config=runtime_config,
                llm_client=active_client,
                logger=logger,
            )
            output_rows.append(output_row)
            row_logs.append(build_row_log_record(output_row))

        output_dataframe = prepare_output_dataframe(output_rows, input_dataframe.columns)
        write_output_excel(output_dataframe, runtime_config.output_path)

        review_export_paths = export_review_files(
            output_dataframe,
            review_dir=runtime_config.review_dir,
            run_id=runtime_config.run_id,
            sample_size=20,
        )
        review_paths = {key: str(value) for key, value in review_export_paths.items()}

        evaluation_result = evaluate_predictions(output_dataframe)
        evaluation_path = write_evaluation_artifact(runtime_config, evaluation_result)
        logger.info(evaluation_result["message"])

        success_count = sum(1 for row in output_rows if row.get("status") == "success")
        error_count = sum(1 for row in output_rows if row.get("status") == "error")
        run_end_time = datetime.now()
        total_duration_seconds = (run_end_time - run_start_time).total_seconds()
        gpu_end_snapshot = get_gpu_snapshot()

        summary = {
            "project_name": "direct classification",
            "run_id": runtime_config.run_id,
            "start_time": run_start_time.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": run_end_time.strftime("%Y-%m-%d %H:%M:%S"),
            "total_duration_seconds": round(total_duration_seconds, 4),
            "total_rows": len(output_rows),
            "success_rows": success_count,
            "error_rows": error_count,
            "input_file": str(runtime_config.input_path),
            "output_file": str(runtime_config.output_path),
            "mode": runtime_config.mode,
            "log_file": str(log_path),
            "summary_file": str(summary_path),
            "rows_file": str(rows_path),
            "evaluation_file": str(evaluation_path) if evaluation_path else "",
            "review_files": review_paths,
            "model": runtime_config.model,
            "base_url": runtime_config.base_url,
            "max_tokens": runtime_config.max_tokens,
            "seed": runtime_config.seed,
            "gpu_start_snapshot": gpu_start_snapshot,
            "gpu_end_snapshot": gpu_end_snapshot,
            "evaluation": evaluation_result,
        }

        write_summary_txt(summary, summary_path)
        write_rows_txt(row_logs, rows_path)

        logger.info("结果 Excel 已写出: %s", runtime_config.output_path)
        logger.info("summary.txt 已写出: %s", summary_path)
        logger.info("rows.txt 已写出: %s", rows_path)
        logger.info("复核目录: %s", runtime_config.review_dir / runtime_config.run_id)
        logger.info("结束时 GPU: %s", format_gpu_snapshot(gpu_end_snapshot))
        logger.info("任务结束 | success=%s | error=%s | duration=%.4fs", success_count, error_count, total_duration_seconds)

        return {
            "summary": summary,
            "output_path": runtime_config.output_path,
            "log_path": log_path,
            "summary_path": summary_path,
            "rows_path": rows_path,
            "evaluation_path": evaluation_path,
            "review_paths": review_export_paths,
        }

    except Exception as exc:
        logger.error("运行失败: %s\n%s", exc, traceback.format_exc())
        run_end_time = datetime.now()
        summary = {
            "project_name": "direct classification",
            "run_id": runtime_config.run_id,
            "start_time": run_start_time.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": run_end_time.strftime("%Y-%m-%d %H:%M:%S"),
            "total_duration_seconds": round((run_end_time - run_start_time).total_seconds(), 4),
            "total_rows": len(output_rows),
            "success_rows": sum(1 for row in output_rows if row.get("status") == "success"),
            "error_rows": sum(1 for row in output_rows if row.get("status") == "error"),
            "input_file": str(runtime_config.input_path),
            "output_file": str(runtime_config.output_path),
            "mode": runtime_config.mode,
            "status": "error",
            "error_message": str(exc),
        }
        write_summary_txt(summary, summary_path)
        if row_logs:
            write_rows_txt(row_logs, rows_path)
        raise
    finally:
        close_logger(logger)


def main() -> None:
    """命令行入口。"""

    if USE_PYCHARM_DIRECT_CONFIG and len(sys.argv) == 1:
        args = build_pycharm_direct_args()
    else:
        args = parse_args()

    runtime_config = build_runtime_config(args)
    run_pipeline(runtime_config=runtime_config)


if __name__ == "__main__":
    main()
