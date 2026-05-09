from __future__ import annotations

import argparse
from pathlib import Path

from config import (
    DEFAULT_API_KEY,
    DEFAULT_BASE_URL,
    DEFAULT_INPUT_PATH,
    DEFAULT_LLM_RETRIES,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_SAVE_EVERY,
    DEFAULT_SAMPLE_SEED,
    DEFAULT_SEED,
    DEFAULT_TIMEOUT_SECONDS,
    RuntimeConfig,
    make_run_id,
)
from pipeline import run_pipeline


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="真实世界数据纳排判断流程（示例数据2）")
    parser.add_argument("--input", default=str(DEFAULT_INPUT_PATH), help="输入 Excel 路径")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="输出目录")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="LM Studio 模型 ID")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="LM Studio OpenAI 兼容接口地址")
    parser.add_argument("--api-key", default=DEFAULT_API_KEY, help="OpenAI 兼容接口 API key")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS, help="单次请求超时秒数")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS, help="单次请求 max_tokens")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="随机种子")
    parser.add_argument("--max-rows", type=int, default=None, help="仅运行前 N 行，用于试跑")
    parser.add_argument("--sample-rows", type=int, default=None, help="从输入 Excel 随机抽样 N 行")
    parser.add_argument("--sample-seed", type=int, default=DEFAULT_SAMPLE_SEED, help="随机抽样时使用的种子")
    parser.add_argument("--run-id", default=None, help="手动指定 run_id；断点续跑时建议显式指定")
    parser.add_argument("--resume", action="store_true", help="从已有 checkpoint 断点续跑")
    parser.add_argument("--llm-retries", type=int, default=DEFAULT_LLM_RETRIES, help="单行 LLM/解析失败后的重试次数")
    parser.add_argument("--save-every", type=int, default=DEFAULT_SAVE_EVERY, help="每处理多少行刷新一次 Excel/JSON/summary")
    return parser.parse_args()


def build_runtime_config(args: argparse.Namespace) -> RuntimeConfig:
    if args.resume and not args.run_id:
        raise ValueError("使用 --resume 时请同时传 --run-id，确保能定位到原来的 checkpoint。")
    run_id = args.run_id or make_run_id()
    return RuntimeConfig(
        input_path=Path(args.input),
        output_dir=Path(args.output_dir),
        model=args.model,
        base_url=args.base_url,
        api_key=args.api_key,
        timeout_seconds=args.timeout,
        max_tokens=args.max_tokens,
        seed=args.seed,
        max_rows=args.max_rows,
        sample_rows=args.sample_rows,
        sample_seed=args.sample_seed,
        run_id=run_id,
        llm_retries=args.llm_retries,
        save_every=args.save_every,
        resume=args.resume,
    )


def main() -> None:
    args = parse_args()
    runtime_config = build_runtime_config(args)
    result = run_pipeline(runtime_config)
    print("运行完成")
    print(f"输出 Excel: {result['output_excel_path']}")
    print(f"输出 JSON: {result['output_json_path']}")
    print(f"checkpoint: {result['checkpoint_jsonl_path']}")
    print(f"log: {result['log_path']}")
    print(f"summary: {result['summary_path']}")
    print(f"处理行数: {result['rows']}")


if __name__ == "__main__":
    main()
