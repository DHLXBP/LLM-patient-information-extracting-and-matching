from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_BASE_DIR = BASE_DIR / "knowledge_base" / "v1"
DEFAULT_INPUT_PATH = BASE_DIR / "示例数据2.xlsx"
DEFAULT_OUTPUT_DIR = BASE_DIR / "result"
DEFAULT_BASE_URL = "http://127.0.0.1:1234/v1"
DEFAULT_MODEL = "gemma-4-e4b-it"
DEFAULT_API_KEY = "EMPTY"
DEFAULT_TIMEOUT_SECONDS = 180
DEFAULT_MAX_TOKENS = 2200
DEFAULT_SEED = 20260426
DEFAULT_LLM_RETRIES = 3
DEFAULT_SAVE_EVERY = 10
DEFAULT_SAMPLE_SEED = 20260428


def make_run_id() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


@dataclass
class RuntimeConfig:
    input_path: Path
    output_dir: Path
    model: str
    base_url: str
    api_key: str
    timeout_seconds: int
    max_tokens: int
    seed: int
    max_rows: int | None
    sample_rows: int | None
    sample_seed: int
    run_id: str
    llm_retries: int
    save_every: int
    resume: bool

    @property
    def run_dir(self) -> Path:
        return self.output_dir / f"run_{self.run_id}"

    @property
    def output_excel_path(self) -> Path:
        return self.run_dir / f"rwd_judgement_{self.run_id}.xlsx"

    @property
    def output_json_path(self) -> Path:
        return self.run_dir / f"rwd_judgement_{self.run_id}.json"

    @property
    def checkpoint_jsonl_path(self) -> Path:
        return self.run_dir / f"rwd_judgement_{self.run_id}_checkpoint.jsonl"

    @property
    def log_path(self) -> Path:
        return self.run_dir / f"rwd_judgement_{self.run_id}.log"

    @property
    def summary_path(self) -> Path:
        return self.run_dir / f"rwd_judgement_{self.run_id}_summary.json"
