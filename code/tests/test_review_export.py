"""测试人工复核导出。"""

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

MODULES = load_project_modules(DIRECT_PROJECT_DIR, ["review_export"])
export_review_files = MODULES["review_export"].export_review_files


class TestReviewExport(unittest.TestCase):
    def test_export_review_files(self) -> None:
        dataframe = pd.DataFrame(
            [
                {
                    "病例编号": "R001",
                    "疾病名称": "DKD",
                    "patient_text": "临床诊断: 糖尿病肾病\n既往史: 糖尿病 10 年",
                    "final_label": "符合",
                    "final_subtype": "",
                    "final_reason": "支持 DKD",
                    "evidence_summary": "糖尿病 10 年 | UACR 80 mg/g",
                    "criteria_review": "[]",
                    "missing_items": "",
                    "conflict_items": "",
                    "status": "success",
                },
                {
                    "病例编号": "R002",
                    "疾病名称": "CKD",
                    "patient_text": "临床诊断: 慢性肾脏病\n既往史: 病程不详",
                    "final_label": "信息不足",
                    "final_subtype": "",
                    "final_reason": "缺少持续时间",
                    "evidence_summary": "",
                    "criteria_review": "[]",
                    "missing_items": "[\"持续时间\"]",
                    "conflict_items": "",
                    "status": "success",
                },
                {
                    "病例编号": "R003",
                    "疾病名称": "CRS",
                    "patient_text": "临床诊断: 心肾综合征待排\n既往史: 信息缺失",
                    "final_label": "",
                    "final_subtype": "",
                    "final_reason": "",
                    "evidence_summary": "",
                    "criteria_review": "",
                    "missing_items": "",
                    "conflict_items": "",
                    "status": "error",
                },
            ]
        )

        with tempfile.TemporaryDirectory(dir=str(PROJECT_ROOT)) as temp_dir:
            review_dir = Path(temp_dir) / "review"
            paths = export_review_files(dataframe, review_dir=review_dir, run_id="review_test", sample_size=2)

            self.assertTrue(paths["review_sheet"].exists())
            self.assertTrue(paths["high_risk_cases"].exists())
            self.assertTrue(paths["error_cases"].exists())
            self.assertTrue(paths["sampled_cases"].exists())

            review_sheet = pd.read_excel(paths["review_sheet"])
            self.assertIn("manual_label", review_sheet.columns)
            self.assertIn("review_status", review_sheet.columns)
            self.assertIn("final_subtype", review_sheet.columns)
            self.assertEqual(review_sheet.loc[0, "review_status"], "未审核")


if __name__ == "__main__":
    unittest.main()
