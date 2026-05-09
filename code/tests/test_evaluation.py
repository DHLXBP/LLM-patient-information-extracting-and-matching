"""测试评估接口。"""

from __future__ import annotations

import unittest
from pathlib import Path

import pandas as pd

from project_loader import load_project_modules


CURRENT_FILE = Path(__file__).resolve()
CODE_DIR = CURRENT_FILE.parents[1]
DIRECT_PROJECT_DIR = CODE_DIR / "direct classification"

MODULES = load_project_modules(DIRECT_PROJECT_DIR, ["evaluation"])
evaluate_predictions = MODULES["evaluation"].evaluate_predictions


class TestEvaluation(unittest.TestCase):
    def test_skip_when_no_manual_label_column(self) -> None:
        dataframe = pd.DataFrame([{"final_label": "符合"}])
        result = evaluate_predictions(dataframe)
        self.assertEqual(result["status"], "skipped")
        self.assertIn("未检测到人工标注列", result["message"])

    def test_evaluate_with_manual_label(self) -> None:
        dataframe = pd.DataFrame(
            [
                {"final_label": "符合", "manual_label": "符合"},
                {"final_label": "信息不足", "manual_label": "不符合"},
                {"final_label": "不符合", "manual_label": "不符合"},
            ]
        )
        result = evaluate_predictions(dataframe)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["evaluated_rows"], 3)
        self.assertAlmostEqual(result["accuracy"], 0.6667, places=4)


if __name__ == "__main__":
    unittest.main()
