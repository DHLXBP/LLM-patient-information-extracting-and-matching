from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


class KnowledgeBase:
    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir
        self.protocol_metadata = self._load_json("protocol_metadata.json")
        self.criterion_groups = self._load_json("criterion_groups.json")["groups"]
        self.criteria = self._load_json("criteria.json")["criteria"]
        self.reference_tables = self._load_json("reference_tables.json")["reference_tables"]
        self.patient_evidence_view = self._load_json("patient_evidence_view.json")

        self.criteria_by_code: Dict[str, Dict[str, Any]] = {
            item["criterion_code"]: item for item in self.criteria
        }
        self.groups_by_code: Dict[str, Dict[str, Any]] = {
            item["group_code"]: item for item in self.criterion_groups
        }
        self.criteria_by_group: Dict[str, List[Dict[str, Any]]] = {}
        for item in self.criteria:
            self.criteria_by_group.setdefault(item["group_code"], []).append(item)

    def _load_json(self, filename: str) -> Dict[str, Any]:
        path = self.root_dir / filename
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)

