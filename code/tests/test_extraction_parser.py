"""测试 `extraction + Python rules` 项目的 JSON 修复与解析能力。"""

from __future__ import annotations

import unittest
from pathlib import Path

from project_loader import load_project_modules


CURRENT_FILE = Path(__file__).resolve()
CODE_DIR = CURRENT_FILE.parents[1]
EXTRACTION_PROJECT_DIR = CODE_DIR / "extraction + Python rules"

MODULES = load_project_modules(EXTRACTION_PROJECT_DIR, ["parser"])
parse_model_json = MODULES["parser"].parse_model_json
normalize_extraction_payload = MODULES["parser"].normalize_extraction_payload


class TestExtractionParserRepair(unittest.TestCase):
    def test_repair_unescaped_inner_quotes(self) -> None:
        raw_output = """
{
  "patient_id": "TCM003",
  "disease_name": "DKD",
  "dm_history_or_dm_diagnosis": {
    "status": "positive",
    "value": true,
    "evidence": [
      "临床诊断：糖尿病肾病",
      "既往史：2 型糖尿病"
    ],
    "reason": "原文明确提及“有明确的 DM 病史”，且既往史记录为"2 型糖尿病"。"
  },
  "causal_relation_dm_and_kidney_change": {
    "status": "positive",
    "value": true,
    "evidence": ["糖尿病与尿蛋白、肾功能变化存在因果关系"],
    "reason": "原文明确支持"
  }
}
"""
        parsed = parse_model_json(raw_output)
        normalized = normalize_extraction_payload(parsed, patient_id="TCM003", disease_name="DKD")

        self.assertEqual(normalized["patient_id"], "TCM003")
        self.assertEqual(normalized["disease_name"], "DKD")
        self.assertEqual(normalized["dm_history_or_dm_diagnosis"]["status"], "positive")
        self.assertIn("2 型糖尿病", normalized["dm_history_or_dm_diagnosis"]["reason"])
        self.assertEqual(normalized["other_glomerular_or_systemic_disease_excluded"]["status"], "unknown")

    def test_repair_truncated_tail_and_fill_missing_fields(self) -> None:
        raw_output = """
{
  "patient_id": "TCM006",
  "disease_name": "DKD",
  "dm_history_or_dm_diagnosis": {
    "status": "positive",
    "value": true,
    "evidence": ["明确糖尿病病史"],
    "reason": "原文明确提到糖尿病病史"
  },
  "causal_relation_dm_and_kidney_change": {
    "status": "positive",
    "value": true,
    "evidence": ["糖尿病与肾功能变化存在因果关系"],
    "reason": "原文明确支持"
  },
  "other_glomerular_or_systemic_disease_excluded":
"""
        parsed = parse_model_json(raw_output)
        normalized = normalize_extraction_payload(parsed, patient_id="TCM006", disease_name="DKD")

        self.assertEqual(normalized["patient_id"], "TCM006")
        self.assertEqual(normalized["dm_history_or_dm_diagnosis"]["status"], "positive")
        self.assertEqual(normalized["causal_relation_dm_and_kidney_change"]["status"], "positive")
        self.assertEqual(normalized["other_glomerular_or_systemic_disease_excluded"]["status"], "unknown")
        self.assertEqual(normalized["renal_biopsy_consistent_with_dkd"]["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
