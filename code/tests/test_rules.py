"""测试 `extraction + Python rules` 子项目中的规则判断逻辑。"""

from __future__ import annotations

import unittest
from pathlib import Path

from project_loader import load_project_modules


CURRENT_FILE = Path(__file__).resolve()
CODE_DIR = CURRENT_FILE.parents[1]
EXTRACTION_PROJECT_DIR = CODE_DIR / "extraction + Python rules"

MODULES = load_project_modules(EXTRACTION_PROJECT_DIR, ["rules"])
judge_by_disease = MODULES["rules"].judge_by_disease


class TestDKDRules(unittest.TestCase):
    def test_dkd_match(self) -> None:
        extracted = {
            "dm_history_or_dm_diagnosis": {"status": "positive", "evidence": ["2 型糖尿病病史 8 年"]},
            "causal_relation_dm_and_kidney_change": {"status": "positive", "evidence": ["考虑糖尿病相关肾损害"]},
            "other_glomerular_or_systemic_disease_excluded": {"status": "positive", "evidence": ["已排除其他肾小球疾病"]},
            "uacr_ge_30": {"status": "positive", "value": 80, "unit": "mg/g", "evidence": ["UACR 80 mg/g"]},
            "uaer_ge_30": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "repeat_test_3_to_6_months_2_of_3_positive": {"status": "positive", "evidence": ["3 个月内复查 3 次中 2 次达标"]},
            "infection_or_other_interference_excluded": {"status": "positive", "evidence": ["排除感染"]},
            "egfr_lt_60_over_3_months": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "renal_biopsy_consistent_with_dkd": {"status": "unknown", "evidence": []},
        }
        result = judge_by_disease("DKD", extracted)
        self.assertEqual(result.final_label, "符合")

    def test_dkd_insufficient(self) -> None:
        extracted = {
            "dm_history_or_dm_diagnosis": {"status": "positive", "evidence": ["糖尿病病史"]},
            "causal_relation_dm_and_kidney_change": {"status": "unknown", "evidence": []},
            "other_glomerular_or_systemic_disease_excluded": {"status": "positive", "evidence": ["已排除其他疾病"]},
            "uacr_ge_30": {"status": "positive", "value": 45, "unit": "mg/g", "evidence": ["UACR 45 mg/g"]},
            "uaer_ge_30": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "repeat_test_3_to_6_months_2_of_3_positive": {"status": "unknown", "evidence": []},
            "infection_or_other_interference_excluded": {"status": "unknown", "evidence": []},
            "egfr_lt_60_over_3_months": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "renal_biopsy_consistent_with_dkd": {"status": "unknown", "evidence": []},
        }
        result = judge_by_disease("DKD", extracted)
        self.assertEqual(result.final_label, "信息不足")

    def test_dkd_no(self) -> None:
        extracted = {
            "dm_history_or_dm_diagnosis": {"status": "negative", "evidence": ["否认糖尿病"]},
            "causal_relation_dm_and_kidney_change": {"status": "negative", "evidence": ["未提示糖尿病相关性"]},
            "other_glomerular_or_systemic_disease_excluded": {"status": "negative", "evidence": ["考虑其他肾小球疾病"]},
            "uacr_ge_30": {"status": "negative", "value": 10, "unit": "mg/g", "evidence": ["UACR 10 mg/g"]},
            "uaer_ge_30": {"status": "negative", "value": 10, "unit": "mg/24h", "evidence": ["UAER 10 mg/24h"]},
            "repeat_test_3_to_6_months_2_of_3_positive": {"status": "negative", "evidence": []},
            "infection_or_other_interference_excluded": {"status": "unknown", "evidence": []},
            "egfr_lt_60_over_3_months": {"status": "negative", "value": 78, "unit": "mL/min/1.73m2", "evidence": ["eGFR 78"]},
            "renal_biopsy_consistent_with_dkd": {"status": "negative", "evidence": []},
        }
        result = judge_by_disease("DKD", extracted)
        self.assertEqual(result.final_label, "不符合")

    def test_dkd_text_clause_fallback(self) -> None:
        extracted = {
            "dm_history_or_dm_diagnosis": {"status": "unknown", "evidence": []},
            "causal_relation_dm_and_kidney_change": {"status": "unknown", "evidence": []},
            "other_glomerular_or_systemic_disease_excluded": {"status": "unknown", "evidence": []},
            "uacr_ge_30": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "uaer_ge_30": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "repeat_test_3_to_6_months_2_of_3_positive": {"status": "unknown", "evidence": []},
            "infection_or_other_interference_excluded": {"status": "unknown", "evidence": []},
            "egfr_lt_60_over_3_months": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "renal_biopsy_consistent_with_dkd": {"status": "unknown", "evidence": []},
        }
        patient_text = (
            "临床诊断: 糖尿病肾病：是（临床诊断：有明确的DM病史，同时与尿蛋白、肾功能变化存在因果关系，"
            "并排除其他原发性、继发性肾小球疾病与系统性疾病,UACR≥30 mg/g或UAER≥30 mg/24 h，"
            "且在3-6个月内重复检查，3次中有2次达到或超过临界值，排除感染等其他干扰因素）\n"
            "既往史: 糖尿病：类型: 2型糖尿病"
        )
        result = judge_by_disease("DKD", extracted, patient_text=patient_text)
        self.assertEqual(result.final_label, "符合")
        self.assertIn("白蛋白尿分支", result.final_reason)


class TestCKDRules(unittest.TestCase):
    def test_ckd_match(self) -> None:
        extracted = {
            "albuminuria": {"status": "positive", "value": 120, "unit": "mg/g", "evidence": ["UACR 120 mg/g"]},
            "urine_sediment_abnormality": {"status": "negative", "evidence": []},
            "tubular_disease_or_tubular_related_lesion": {"status": "negative", "evidence": []},
            "histology_abnormality": {"status": "negative", "evidence": []},
            "imaging_structural_abnormality": {"status": "negative", "evidence": []},
            "kidney_transplant_history": {"status": "negative", "evidence": []},
            "egfr_lt_60": {"status": "negative", "value": 80, "unit": "mL/min/1.73m2", "evidence": []},
            "duration_over_3_months": {"status": "positive", "evidence": ["持续半年"]},
        }
        result = judge_by_disease("CKD", extracted)
        self.assertEqual(result.final_label, "符合")

    def test_ckd_insufficient(self) -> None:
        extracted = {
            "albuminuria": {"status": "positive", "value": 35, "unit": "mg/g", "evidence": ["UACR 35 mg/g"]},
            "urine_sediment_abnormality": {"status": "unknown", "evidence": []},
            "tubular_disease_or_tubular_related_lesion": {"status": "unknown", "evidence": []},
            "histology_abnormality": {"status": "unknown", "evidence": []},
            "imaging_structural_abnormality": {"status": "unknown", "evidence": []},
            "kidney_transplant_history": {"status": "unknown", "evidence": []},
            "egfr_lt_60": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "duration_over_3_months": {"status": "unknown", "evidence": []},
        }
        result = judge_by_disease("CKD", extracted)
        self.assertEqual(result.final_label, "信息不足")

    def test_ckd_no(self) -> None:
        extracted = {
            "albuminuria": {"status": "negative", "value": 10, "unit": "mg/g", "evidence": ["UACR 10 mg/g"]},
            "urine_sediment_abnormality": {"status": "negative", "evidence": []},
            "tubular_disease_or_tubular_related_lesion": {"status": "negative", "evidence": []},
            "histology_abnormality": {"status": "negative", "evidence": []},
            "imaging_structural_abnormality": {"status": "negative", "evidence": []},
            "kidney_transplant_history": {"status": "negative", "evidence": []},
            "egfr_lt_60": {"status": "negative", "value": 90, "unit": "mL/min/1.73m2", "evidence": ["eGFR 90"]},
            "duration_over_3_months": {"status": "positive", "evidence": ["持续半年"]},
        }
        result = judge_by_disease("CKD", extracted)
        self.assertEqual(result.final_label, "不符合")

    def test_ckd_text_clause_fallback(self) -> None:
        extracted = {
            "albuminuria": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "urine_sediment_abnormality": {"status": "unknown", "evidence": []},
            "tubular_disease_or_tubular_related_lesion": {"status": "unknown", "evidence": []},
            "histology_abnormality": {"status": "unknown", "evidence": []},
            "imaging_structural_abnormality": {"status": "unknown", "evidence": []},
            "kidney_transplant_history": {"status": "unknown", "evidence": []},
            "egfr_lt_60": {"status": "unknown", "value": None, "unit": None, "evidence": []},
            "duration_over_3_months": {"status": "unknown", "evidence": []},
        }
        patient_text = (
            "临床诊断: 慢性肾脏病：是（病程：2年6月；临床诊断：eGFR＜60ml·min-1·(1.73m2)-1,尿沉渣异常）\n"
            "既往史: 高血压病史"
        )
        result = judge_by_disease("CKD", extracted, patient_text=patient_text)
        self.assertEqual(result.final_label, "符合")
        self.assertIn("尿沉渣异常", result.final_reason)


class TestCRSRules(unittest.TestCase):
    def test_crs_match(self) -> None:
        extracted = {
            "acute_hf_onset_rapid": {"status": "positive", "evidence": ["急性起病"]},
            "acute_hf_typical_symptoms": {"status": "positive", "evidence": ["端坐呼吸"]},
            "acute_hf_typical_signs": {"status": "positive", "evidence": ["两肺湿啰音"]},
            "acute_hf_bnp_or_ntprobnp_threshold_met": {"status": "positive", "evidence": ["NT-proBNP 3000"]},
            "acute_hf_chest_xray_support": {"status": "positive", "evidence": ["胸片支持肺淤血"]},
            "chronic_hf_symptoms": {"status": "unknown", "evidence": []},
            "chronic_hf_signs": {"status": "unknown", "evidence": []},
            "chronic_hf_bnp_or_ntprobnp_support": {"status": "unknown", "evidence": []},
            "chronic_hf_echo_support": {"status": "unknown", "evidence": []},
            "aki_scr_increase_48h_ge_26_5": {"status": "positive", "evidence": ["48h 内肌酐升高 30 μmol/L"]},
            "aki_scr_increase_7d_ge_1_5x": {"status": "unknown", "evidence": []},
            "aki_urine_output_lt_0_5_for_6h": {"status": "unknown", "evidence": []},
            "aki_baseline_scr_known_or_oliguria_present": {"status": "positive", "evidence": ["有基线肌酐"]},
            "urine_creatinine_excretion_decrease": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_ckd_history": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_long_term_nocturia": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_moderate_severe_anemia_without_bleeding": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_hyperphosphatemia": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_hypocalcemia_with_ipth_elevated": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_bilateral_small_kidneys_ultrasound": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_exception_disease_present": {"status": "unknown", "evidence": []},
        }
        result = judge_by_disease("CRS", extracted)
        self.assertEqual(result.final_label, "符合")

    def test_crs_insufficient(self) -> None:
        extracted = {
            "acute_hf_onset_rapid": {"status": "unknown", "evidence": []},
            "acute_hf_typical_symptoms": {"status": "positive", "evidence": ["呼吸困难"]},
            "acute_hf_typical_signs": {"status": "unknown", "evidence": []},
            "acute_hf_bnp_or_ntprobnp_threshold_met": {"status": "unknown", "evidence": []},
            "acute_hf_chest_xray_support": {"status": "unknown", "evidence": []},
            "chronic_hf_symptoms": {"status": "unknown", "evidence": []},
            "chronic_hf_signs": {"status": "unknown", "evidence": []},
            "chronic_hf_bnp_or_ntprobnp_support": {"status": "unknown", "evidence": []},
            "chronic_hf_echo_support": {"status": "unknown", "evidence": []},
            "aki_scr_increase_48h_ge_26_5": {"status": "unknown", "evidence": []},
            "aki_scr_increase_7d_ge_1_5x": {"status": "unknown", "evidence": []},
            "aki_urine_output_lt_0_5_for_6h": {"status": "unknown", "evidence": []},
            "aki_baseline_scr_known_or_oliguria_present": {"status": "unknown", "evidence": []},
            "urine_creatinine_excretion_decrease": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_ckd_history": {"status": "positive", "evidence": ["CKD 病史"]},
            "chronic_kidney_failure_long_term_nocturia": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_moderate_severe_anemia_without_bleeding": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_hyperphosphatemia": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_hypocalcemia_with_ipth_elevated": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_bilateral_small_kidneys_ultrasound": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_exception_disease_present": {"status": "unknown", "evidence": []},
        }
        result = judge_by_disease("CRS", extracted)
        self.assertEqual(result.final_label, "信息不足")

    def test_crs_no(self) -> None:
        extracted = {
            "acute_hf_onset_rapid": {"status": "negative", "evidence": []},
            "acute_hf_typical_symptoms": {"status": "negative", "evidence": []},
            "acute_hf_typical_signs": {"status": "negative", "evidence": []},
            "acute_hf_bnp_or_ntprobnp_threshold_met": {"status": "negative", "evidence": []},
            "acute_hf_chest_xray_support": {"status": "negative", "evidence": []},
            "chronic_hf_symptoms": {"status": "negative", "evidence": []},
            "chronic_hf_signs": {"status": "negative", "evidence": []},
            "chronic_hf_bnp_or_ntprobnp_support": {"status": "negative", "evidence": []},
            "chronic_hf_echo_support": {"status": "negative", "evidence": []},
            "aki_scr_increase_48h_ge_26_5": {"status": "positive", "evidence": ["48h 内肌酐升高 30 μmol/L"]},
            "aki_scr_increase_7d_ge_1_5x": {"status": "unknown", "evidence": []},
            "aki_urine_output_lt_0_5_for_6h": {"status": "unknown", "evidence": []},
            "aki_baseline_scr_known_or_oliguria_present": {"status": "positive", "evidence": ["有基线肌酐"]},
            "urine_creatinine_excretion_decrease": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_ckd_history": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_long_term_nocturia": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_moderate_severe_anemia_without_bleeding": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_hyperphosphatemia": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_hypocalcemia_with_ipth_elevated": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_bilateral_small_kidneys_ultrasound": {"status": "unknown", "evidence": []},
            "chronic_kidney_failure_exception_disease_present": {"status": "unknown", "evidence": []},
        }
        result = judge_by_disease("CRS", extracted)
        self.assertEqual(result.final_label, "不符合")


if __name__ == "__main__":
    unittest.main()
