"""日志与运行统计输出模块。"""

from __future__ import annotations

import csv
import json
import logging
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple


def setup_run_logger(log_dir: Path, run_id: str) -> Tuple[logging.Logger, Path]:
    """初始化本次运行的主日志器。"""

    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"run_{run_id}.txt"

    logger = logging.getLogger(f"extraction_rules_{run_id}")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if logger.handlers:
        for handler in list(logger.handlers):
            logger.removeHandler(handler)

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger, log_path


def get_gpu_snapshot(timeout_seconds: int = 10) -> Dict[str, Any]:
    """尽量采集当前机器的 GPU 状态。

    如果机器上没有 `nvidia-smi`，这里不会抛错，
    只会返回“不可用”的说明信息。
    """

    nvidia_smi_path = shutil.which("nvidia-smi")
    if not nvidia_smi_path:
        return {"available": False, "message": "未找到 nvidia-smi。", "gpus": []}

    command = [
        nvidia_smi_path,
        "--query-gpu=index,name,utilization.gpu,memory.used,memory.total,temperature.gpu",
        "--format=csv,noheader,nounits",
    ]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=True,
        )
    except Exception as exc:
        return {"available": False, "message": f"调用 nvidia-smi 失败: {exc}", "gpus": []}

    gpus: List[Dict[str, Any]] = []
    for line in completed.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 6:
            continue
        gpus.append(
            {
                "index": parts[0],
                "name": parts[1],
                "utilization_gpu_percent": parts[2],
                "memory_used_mb": parts[3],
                "memory_total_mb": parts[4],
                "temperature_celsius": parts[5],
            }
        )

    if not gpus:
        return {"available": False, "message": "nvidia-smi 已执行，但未解析到 GPU 信息。", "gpus": []}

    return {"available": True, "message": "GPU 信息获取成功。", "gpus": gpus}


def format_gpu_snapshot(snapshot: Dict[str, Any]) -> str:
    """把结构化 GPU 快照拼成单行文本，方便写日志。"""

    if not snapshot.get("available"):
        return snapshot.get("message", "GPU 信息不可用。")

    parts = []
    for gpu in snapshot.get("gpus", []):
        parts.append(
            "GPU{index} {name}: 利用率 {utilization_gpu_percent}% | 显存 {memory_used_mb}/{memory_total_mb} MB | 温度 {temperature_celsius}C".format(
                **gpu
            )
        )
    return " ; ".join(parts)


def _stringify_value(value: Any) -> str:
    """把任意值转成适合落盘的文本。"""

    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2)
    return str(value)


def write_summary_json(summary: Dict[str, Any], summary_path: Path) -> None:
    """写出 JSON 版本的运行摘要。"""

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


def write_rows_csv(rows: Iterable[Dict[str, Any]], rows_csv_path: Path) -> None:
    """写出逐条病例明细 CSV。"""

    rows_list = list(rows)
    rows_csv_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames: List[str] = []
    for row in rows_list:
        for key in row.keys():
            if key not in fieldnames:
                fieldnames.append(key)

    with rows_csv_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows_list:
            writer.writerow(row)


def write_summary_txt(summary: Dict[str, Any], summary_path: Path) -> None:
    """额外保留一份纯文本 summary，便于直接打开查看。"""

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    with summary_path.open("w", encoding="utf-8") as file:
        file.write("运行摘要\n")
        file.write("=" * 80 + "\n")
        for key, value in summary.items():
            file.write(f"{key}: {_stringify_value(value)}\n")


def write_rows_txt(rows: Iterable[Dict[str, Any]], rows_txt_path: Path) -> None:
    """额外保留一份纯文本逐行明细。"""

    rows_txt_path.parent.mkdir(parents=True, exist_ok=True)
    with rows_txt_path.open("w", encoding="utf-8") as file:
        file.write("逐条病例明细\n")
        file.write("=" * 80 + "\n")
        for index, row in enumerate(rows, start=1):
            file.write(f"第 {index} 条病例\n")
            file.write("-" * 80 + "\n")
            for key, value in row.items():
                file.write(f"{key}: {_stringify_value(value)}\n")
            file.write("\n")


def close_logger(logger: logging.Logger) -> None:
    """关闭 logger，避免测试时文件句柄残留。"""

    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)
