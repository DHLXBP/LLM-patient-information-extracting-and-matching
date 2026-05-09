"""烟雾测试。

这里验证两件事：
1. 两个子项目都可以独立跑起来；
2. 在 mock LLM 的情况下，能完整产出 Excel、日志、summary.txt、rows.txt、review_sheet。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from project_loader import load_project_modules


CURRENT_FILE = Path(__file__).resolve()
CODE_DIR = CURRENT_FILE.parents[1]
PROJECT_ROOT = CURRENT_FILE.parents[2]
EXTRACTION_PROJECT_DIR = CODE_DIR / "extraction + Python rules"
DIRECT_PROJECT_DIR = CODE_DIR / "direct classification"


class MockExtractionLLMClient:
    """为抽取路线返回稳定的结构化 JSON。"""

    last_payload_variant = "mock_extraction"

    def chat_completion(self, messages, model):
        user_content = messages[-1]["content"]
        if "EX001" in user_content:
            return """
{
  "patient_id": "EX001",
  "disease_name": "DKD",
  "dm_history_or_dm_diagnosis": {"status": "positive", "value": true, "evidence": ["2 型糖尿病病史 8 年"], "reason": "原文明确记载"},
  "causal_relation_dm_and_kidney_change": {"status": "positive", "value": true, "evidence": ["考虑糖尿病相关肾损害"], "reason": "原文存在相关描述"},
  "other_glomerular_or_systemic_disease_excluded": {"status": "positive", "value": true, "evidence": ["已排除其他肾小球疾病"], "reason": "原文明确排除"},
  "uacr_ge_30": {"status": "positive", "value": 80, "unit": "mg/g", "evidence": ["UACR 80 mg/g"], "reason": "达到阈值"},
  "uaer_ge_30": {"status": "unknown", "value": null, "unit": null, "evidence": [], "reason": "原文未提及"},
  "repeat_test_3_to_6_months_2_of_3_positive": {"status": "positive", "value": true, "evidence": ["3 个月内复查 3 次中 2 次达标"], "reason": "满足复查要求"},
  "infection_or_other_interference_excluded": {"status": "positive", "value": true, "evidence": ["排除感染"], "reason": "原文明确排除"},
  "egfr_lt_60_over_3_months": {"status": "unknown", "value": null, "unit": null, "evidence": [], "reason": "原文未提及"},
  "renal_biopsy_consistent_with_dkd": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "notes": []
}
"""

        if "EX002" in user_content:
            return """
{
  "patient_id": "EX002",
  "disease_name": "CKD",
  "albuminuria": {"status": "positive", "value": 120, "unit": "mg/g", "evidence": ["UACR 120 mg/g"], "reason": "存在白蛋白尿"},
  "urine_sediment_abnormality": {"status": "negative", "value": false, "evidence": [], "reason": "未见尿沉渣异常"},
  "tubular_disease_or_tubular_related_lesion": {"status": "negative", "value": false, "evidence": [], "reason": "未提及"},
  "histology_abnormality": {"status": "negative", "value": false, "evidence": [], "reason": "未提及"},
  "imaging_structural_abnormality": {"status": "negative", "value": false, "evidence": [], "reason": "未提及"},
  "kidney_transplant_history": {"status": "negative", "value": false, "evidence": [], "reason": "未提及"},
  "egfr_lt_60": {"status": "negative", "value": 85, "unit": "mL/min/1.73m2", "evidence": ["eGFR 85"], "reason": "不低于阈值"},
  "duration_over_3_months": {"status": "unknown", "value": null, "evidence": [], "reason": "持续时间不明"},
  "notes": []
}
"""

        if "EX003" in user_content:
            return """
{
  "patient_id": "EX003",
  "disease_name": "CRS",
  "acute_hf_onset_rapid": {"status": "positive", "value": true, "evidence": ["急性起病"], "reason": "原文明确提及"},
  "acute_hf_typical_symptoms": {"status": "positive", "value": true, "evidence": ["端坐呼吸"], "reason": "有典型症状"},
  "acute_hf_typical_signs": {"status": "positive", "value": true, "evidence": ["两肺湿啰音"], "reason": "有典型体征"},
  "acute_hf_bnp_or_ntprobnp_threshold_met": {"status": "positive", "value": "NT-proBNP 3000", "evidence": ["NT-proBNP 3000"], "reason": "达到阈值"},
  "acute_hf_chest_xray_support": {"status": "positive", "value": true, "evidence": ["胸片支持肺淤血"], "reason": "影像支持"},
  "chronic_hf_symptoms": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_hf_signs": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_hf_bnp_or_ntprobnp_support": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_hf_echo_support": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "aki_scr_increase_48h_ge_26_5": {"status": "positive", "value": 30, "evidence": ["48h 内肌酐升高 30 μmol/L"], "reason": "达到 AKI 标准"},
  "aki_scr_increase_7d_ge_1_5x": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "aki_urine_output_lt_0_5_for_6h": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "aki_baseline_scr_known_or_oliguria_present": {"status": "positive", "value": true, "evidence": ["有基线肌酐"], "reason": "可比对"},
  "urine_creatinine_excretion_decrease": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_kidney_failure_ckd_history": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_kidney_failure_long_term_nocturia": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_kidney_failure_moderate_severe_anemia_without_bleeding": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_kidney_failure_hyperphosphatemia": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_kidney_failure_hypocalcemia_with_ipth_elevated": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_kidney_failure_bilateral_small_kidneys_ultrasound": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "chronic_kidney_failure_exception_disease_present": {"status": "unknown", "value": null, "evidence": [], "reason": "原文未提及"},
  "notes": []
}
"""

        raise AssertionError(f"未识别的抽取 prompt: {user_content[:120]}")


class MockDirectLLMClient:
    """为 direct classification 返回稳定的结构化 JSON。"""

    last_payload_variant = "mock_direct"

    def chat_completion(self, messages, model):
        user_content = messages[-1]["content"]
        if "DC001" in user_content:
            return """
{
  "patient_id": "DC001",
  "disease_name": "DKD",
  "criteria_review": [
    {"criterion_id": "A_dm_history_or_diagnosis", "criterion_text": "是否有明确糖尿病病史或诊断", "judgment": "符合", "evidence": ["2 型糖尿病病史 8 年"], "reason": "有明确糖尿病病史"},
    {"criterion_id": "B_causal_relation", "criterion_text": "是否有糖尿病与肾损害存在因果关系的证据", "judgment": "符合", "evidence": ["考虑糖尿病相关肾损害"], "reason": "存在相关描述"},
    {"criterion_id": "C_exclusion_of_other_diseases", "criterion_text": "是否排除其他疾病", "judgment": "符合", "evidence": ["排除其他肾小球疾病"], "reason": "已排除"},
    {"criterion_id": "D1_albuminuria_branch", "criterion_text": "是否满足白蛋白尿分支", "judgment": "符合", "evidence": ["UACR 80 mg/g"], "reason": "满足分支"},
    {"criterion_id": "D2_egfr_branch", "criterion_text": "是否满足 eGFR 分支", "judgment": "信息不足", "evidence": [], "reason": "原文未提及"},
    {"criterion_id": "D3_biopsy_branch", "criterion_text": "是否满足肾活检分支", "judgment": "信息不足", "evidence": [], "reason": "原文未提及"}
  ],
  "final_label": "符合",
  "final_reason": "关键前提成立且白蛋白尿分支成立",
  "missing_items": [],
  "conflict_items": []
}
"""

        if "DC002" in user_content:
            return """
{
  "patient_id": "DC002",
  "disease_name": "CKD",
  "criteria_review": [
    {"criterion_id": "A1_albuminuria", "criterion_text": "是否存在白蛋白尿", "judgment": "符合", "evidence": ["UACR 120 mg/g"], "reason": "存在白蛋白尿"},
    {"criterion_id": "C_duration_over_3_months", "criterion_text": "上述异常是否持续超过 3 个月", "judgment": "信息不足", "evidence": [], "reason": "持续时间不明"}
  ],
  "final_label": "信息不足",
  "final_reason": "有异常线索，但持续时间不足",
  "missing_items": ["持续超过 3 个月的证据"],
  "conflict_items": []
}
"""

        if "DC003" in user_content:
            return """
{
  "patient_id": "DC003",
  "disease_name": "CRS",
  "criteria_review": [
    {"criterion_id": "A1_acute_heart_failure", "criterion_text": "是否满足急性心衰成分", "judgment": "符合", "evidence": ["NT-proBNP 3000", "端坐呼吸"], "reason": "急性心衰支持"},
    {"criterion_id": "B1_acute_kidney_injury", "criterion_text": "是否满足急性肾损伤成分", "judgment": "符合", "evidence": ["48h 内肌酐升高 30 μmol/L"], "reason": "AKI 支持"},
    {"criterion_id": "C_cardiac_component_overall", "criterion_text": "心脏成分总体是否成立", "judgment": "符合", "evidence": ["NT-proBNP 3000"], "reason": "心脏成分成立"},
    {"criterion_id": "D_renal_component_overall", "criterion_text": "肾脏成分总体是否成立", "judgment": "符合", "evidence": ["48h 内肌酐升高 30 μmol/L"], "reason": "肾脏成分成立"}
  ],
  "final_label": "符合",
  "final_subtype": "acute_cardiac_plus_acute_renal",
  "final_reason": "心脏与肾脏成分均成立",
  "missing_items": [],
  "conflict_items": []
}
"""

        raise AssertionError(f"未识别的直接判定 prompt: {user_content[:120]}")


class SmokeTest(unittest.TestCase):
    def test_extraction_pipeline_generates_outputs(self) -> None:
        modules = load_project_modules(EXTRACTION_PROJECT_DIR, ["config", "main"])
        RuntimeConfig = modules["config"].RuntimeConfig
        run_pipeline = modules["main"].run_pipeline

        with tempfile.TemporaryDirectory(dir=str(PROJECT_ROOT)) as temp_dir:
            temp_path = Path(temp_dir)
            input_path = temp_path / "extraction_input.xlsx"
            result_root = temp_path / "result"
            output_dir = result_root / "outputs"
            output_path = output_dir / "extraction_output.xlsx"

            input_dataframe = pd.DataFrame(
                [
                    {"病例编号": "EX001", "临床诊断": "糖尿病肾病，UACR 80 mg/g", "既往史": "2 型糖尿病病史 8 年", "疾病名称": "DKD"},
                    {"病例编号": "EX002", "临床诊断": "慢性肾脏病，UACR 120 mg/g", "既往史": "病程记录不完整", "疾病名称": "CKD"},
                    {"病例编号": "EX003", "临床诊断": "急性心衰合并急性肾损伤", "既往史": "NT-proBNP 3000，48h 内肌酐升高 30 μmol/L", "疾病名称": "CRS", "年龄": 68},
                    {"病例编号": "EX004", "临床诊断": "文本存在但疾病名称非法", "既往史": "无", "疾病名称": "ABC"},
                ]
            )
            input_dataframe.to_excel(input_path, index=False)

            runtime_config = RuntimeConfig(
                input_path=input_path,
                output_path=output_path,
                model="mock-model",
                base_url="http://127.0.0.1:1234/v1",
                run_id="20260410_050000_extraction_smoke",
                result_root=result_root,
                output_dir=output_dir,
                log_dir=result_root / "logs",
                review_dir=result_root / "review",
            )

            result = run_pipeline(runtime_config=runtime_config, llm_client=MockExtractionLLMClient())

            self.assertTrue(result["output_path"].exists())
            self.assertTrue(result["log_path"].exists())
            self.assertTrue(result["summary_path"].exists())
            self.assertTrue(result["rows_path"].exists())
            self.assertTrue(result["review_paths"]["review_sheet"].exists())

            output_dataframe = pd.read_excel(result["output_path"])
            self.assertEqual(len(output_dataframe), 4)
            self.assertIn("rule_trace", output_dataframe.columns)
            self.assertIn("llm_model_name", output_dataframe.columns)
            self.assertEqual((output_dataframe["status"] == "success").sum(), 3)
            self.assertEqual((output_dataframe["status"] == "error").sum(), 1)
            self.assertEqual(output_dataframe.loc[0, "llm_model_name"], "mock-model")
            self.assertIn("白蛋白尿分支", str(output_dataframe.loc[0, "final_reason"]))

            summary_text = result["summary_path"].read_text(encoding="utf-8")
            self.assertIn("error_rows: 1", summary_text)
            self.assertIn("success_rows: 3", summary_text)

            rows_text = result["rows_path"].read_text(encoding="utf-8")
            self.assertIn("row_status", rows_text)
            self.assertIn("EX001", rows_text)

            review_sheet = pd.read_excel(result["review_paths"]["review_sheet"])
            self.assertIn("manual_label", review_sheet.columns)
            self.assertIn("review_status", review_sheet.columns)

    def test_direct_classification_pipeline_generates_outputs(self) -> None:
        modules = load_project_modules(DIRECT_PROJECT_DIR, ["config", "main"])
        RuntimeConfig = modules["config"].RuntimeConfig
        run_pipeline = modules["main"].run_pipeline

        with tempfile.TemporaryDirectory(dir=str(PROJECT_ROOT)) as temp_dir:
            temp_path = Path(temp_dir)
            input_path = temp_path / "direct_input.xlsx"
            result_root = temp_path / "result"
            output_dir = result_root / "outputs"
            output_path = output_dir / "direct_output.xlsx"

            input_dataframe = pd.DataFrame(
                [
                    {"病例编号": "DC001", "临床诊断": "糖尿病肾病，UACR 80 mg/g", "既往史": "2 型糖尿病病史 8 年", "疾病名称": "DKD"},
                    {"病例编号": "DC002", "临床诊断": "慢性肾脏病，UACR 120 mg/g", "既往史": "病程记录不完整", "疾病名称": "CKD"},
                    {"病例编号": "DC003", "临床诊断": "急性心衰合并急性肾损伤", "既往史": "NT-proBNP 3000，48h 内肌酐升高 30 μmol/L", "疾病名称": "CRS", "年龄": 68},
                    {"病例编号": "DC004", "临床诊断": "文本存在但疾病名称非法", "既往史": "无", "疾病名称": "XYZ"},
                ]
            )
            input_dataframe.to_excel(input_path, index=False)

            runtime_config = RuntimeConfig(
                input_path=input_path,
                output_path=output_path,
                model="mock-model",
                base_url="http://127.0.0.1:1234/v1",
                run_id="20260410_050100_direct_smoke",
                result_root=result_root,
                output_dir=output_dir,
                log_dir=result_root / "logs",
                review_dir=result_root / "review",
            )

            result = run_pipeline(runtime_config=runtime_config, llm_client=MockDirectLLMClient())

            self.assertTrue(result["output_path"].exists())
            self.assertTrue(result["log_path"].exists())
            self.assertTrue(result["summary_path"].exists())
            self.assertTrue(result["rows_path"].exists())
            self.assertTrue(result["review_paths"]["review_sheet"].exists())

            output_dataframe = pd.read_excel(result["output_path"])
            self.assertEqual(len(output_dataframe), 4)
            self.assertIn("criteria_review", output_dataframe.columns)
            self.assertIn("final_subtype", output_dataframe.columns)
            self.assertIn("llm_model_name", output_dataframe.columns)
            self.assertEqual((output_dataframe["status"] == "success").sum(), 3)
            self.assertEqual((output_dataframe["status"] == "error").sum(), 1)
            self.assertEqual(output_dataframe.loc[0, "llm_model_name"], "mock-model")
            self.assertIn("DKD 必要前提满足", str(output_dataframe.loc[0, "final_reason"]))

            summary_text = result["summary_path"].read_text(encoding="utf-8")
            self.assertIn("error_rows: 1", summary_text)
            self.assertIn("success_rows: 3", summary_text)

            rows_text = result["rows_path"].read_text(encoding="utf-8")
            self.assertIn("row_status", rows_text)
            self.assertIn("DC001", rows_text)

            review_sheet = pd.read_excel(result["review_paths"]["review_sheet"])
            self.assertIn("manual_label", review_sheet.columns)
            self.assertIn("review_status", review_sheet.columns)


if __name__ == "__main__":
    unittest.main()
