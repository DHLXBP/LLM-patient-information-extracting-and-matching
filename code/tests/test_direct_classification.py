"""测试 `direct classification` 子项目。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from project_loader import load_project_modules


CURRENT_FILE = Path(__file__).resolve()
CODE_DIR = CURRENT_FILE.parents[1]
PROJECT_ROOT = CURRENT_FILE.parents[2]
DIRECT_PROJECT_DIR = CODE_DIR / "direct classification"

MODULES = load_project_modules(DIRECT_PROJECT_DIR, ["config", "main", "parser"])
RuntimeConfig = MODULES["config"].RuntimeConfig
run_pipeline = MODULES["main"].run_pipeline
parse_model_json = MODULES["parser"].parse_model_json
normalize_direct_classification_payload = MODULES["parser"].normalize_direct_classification_payload


class BadLLMClient:
    """故意返回非法 JSON，用来测试错误处理。"""

    last_payload_variant = "mock_bad"

    def chat_completion(self, messages, model):
        return "this is not json"


class TestDirectClassificationParsing(unittest.TestCase):
    def test_dkd_direct_classification_parse(self) -> None:
        raw_output = """
前缀说明
```json
{
  "patient_id": "DKD-001",
  "disease_name": "DKD",
  "criteria_review": [
    {
      "criterion_id": "A_dm_history_or_diagnosis",
      "criterion_text": "是否有明确糖尿病病史或诊断",
      "judgment": "符合",
      "evidence": ["2 型糖尿病病史 10 年"],
      "reason": "原文明确记载糖尿病病史"
    },
    {
      "criterion_id": "D1_albuminuria_branch",
      "criterion_text": "是否满足白蛋白尿分支",
      "judgment": "符合",
      "evidence": ["UACR 80 mg/g", "3 个月内复查 3 次中 2 次达标"],
      "reason": "满足白蛋白尿分支"
    }
  ],
  "final_label": "符合",
  "final_reason": "关键前提和至少一个分支成立",
  "missing_items": [],
  "conflict_items": []
}
```"""
        parsed = parse_model_json(raw_output)
        normalized = normalize_direct_classification_payload(parsed, patient_id="DKD-001", disease_name="DKD")
        self.assertEqual(normalized["final_label"], "符合")
        self.assertEqual(len(normalized["criteria_review"]), 6)
        criterion_map = {item["criterion_id"]: item for item in normalized["criteria_review"]}
        self.assertEqual(criterion_map["A_dm_history_or_diagnosis"]["judgment"], "符合")
        self.assertEqual(criterion_map["B_causal_relation"]["judgment"], "信息不足")

    def test_ckd_direct_classification_parse(self) -> None:
        raw_output = """
{
  "patient_id": "CKD-001",
  "disease_name": "CKD",
  "criteria_review": [
    {
      "criterion_id": "A1_albuminuria",
      "criterion_text": "是否存在白蛋白尿",
      "judgment": "符合",
      "evidence": ["UACR 120 mg/g"],
      "reason": "存在白蛋白尿"
    },
    {
      "criterion_id": "C_duration_over_3_months",
      "criterion_text": "上述异常是否持续超过 3 个月",
      "judgment": "信息不足",
      "evidence": [],
      "reason": "未见明确持续时间"
    }
  ],
  "final_label": "信息不足",
  "final_reason": "存在肾损伤线索，但持续时间不足",
  "missing_items": ["持续超过 3 个月的证据"],
  "conflict_items": []
}
"""
        parsed = parse_model_json(raw_output)
        normalized = normalize_direct_classification_payload(parsed, patient_id="CKD-001", disease_name="CKD")
        criterion_map = {item["criterion_id"]: item for item in normalized["criteria_review"]}
        self.assertEqual(normalized["final_label"], "信息不足")
        self.assertEqual(len(normalized["criteria_review"]), 8)
        self.assertEqual(criterion_map["A1_albuminuria"]["judgment"], "符合")
        self.assertEqual(criterion_map["C_duration_over_3_months"]["judgment"], "信息不足")

    def test_crs_direct_classification_parse(self) -> None:
        raw_output = """
{
  "patient_id": "CRS-001",
  "disease_name": "CRS",
  "criteria_review": [
    {
      "criterion_id": "A1_acute_heart_failure",
      "criterion_text": "是否满足急性心衰成分",
      "judgment": "符合",
      "evidence": ["NT-proBNP 3000", "端坐呼吸"],
      "reason": "支持急性心衰"
    },
    {
      "criterion_id": "B1_acute_kidney_injury",
      "criterion_text": "是否满足急性肾损伤成分",
      "judgment": "符合",
      "evidence": ["48h 内肌酐升高 30 μmol/L"],
      "reason": "支持 AKI"
    },
    {
      "criterion_id": "C_cardiac_component_overall",
      "criterion_text": "心脏成分总体是否成立",
      "judgment": "符合",
      "evidence": ["NT-proBNP 3000"],
      "reason": "心脏成分成立"
    },
    {
      "criterion_id": "D_renal_component_overall",
      "criterion_text": "肾脏成分总体是否成立",
      "judgment": "符合",
      "evidence": ["48h 内肌酐升高 30 μmol/L"],
      "reason": "肾脏成分成立"
    }
  ],
  "final_label": "符合",
  "final_subtype": "acute_cardiac_plus_acute_renal",
  "final_reason": "心脏与肾脏成分均成立",
  "missing_items": [],
  "conflict_items": []
}
"""
        parsed = parse_model_json(raw_output)
        normalized = normalize_direct_classification_payload(parsed, patient_id="CRS-001", disease_name="CRS")
        self.assertEqual(normalized["final_label"], "符合")
        self.assertEqual(normalized["final_subtype"], "acute_cardiac_plus_acute_renal")
        self.assertIn("NT-proBNP 3000", normalized["evidence_summary"])


class TestDirectClassificationErrorHandling(unittest.TestCase):
    def test_invalid_json_is_marked_error(self) -> None:
        with tempfile.TemporaryDirectory(dir=str(PROJECT_ROOT)) as temp_dir:
            temp_path = Path(temp_dir)
            input_path = temp_path / "direct_input.xlsx"
            result_root = temp_path / "result"
            output_dir = result_root / "outputs"
            output_path = output_dir / "direct_output.xlsx"

            dataframe = pd.DataFrame(
                [
                    {
                        "病例编号": "ERR-001",
                        "临床诊断": "慢性肾脏病待排",
                        "既往史": "既往糖尿病病史",
                        "疾病名称": "CKD",
                    }
                ]
            )
            dataframe.to_excel(input_path, index=False)

            runtime_config = RuntimeConfig(
                input_path=input_path,
                output_path=output_path,
                model="mock-model",
                base_url="http://127.0.0.1:1234/v1",
                run_id="20260410_020000_direct_error",
                result_root=result_root,
                output_dir=output_dir,
                log_dir=result_root / "logs",
                review_dir=result_root / "review",
            )

            result = run_pipeline(runtime_config=runtime_config, llm_client=BadLLMClient())
            output_dataframe = pd.read_excel(result["output_path"])

            self.assertEqual(output_dataframe.loc[0, "status"], "error")
            self.assertIn("无法把模型输出解析为 JSON", str(output_dataframe.loc[0, "error_message"]))


if __name__ == "__main__":
    unittest.main()
