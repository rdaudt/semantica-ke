import unittest
from unittest.mock import patch

from semantica_ke.evaluate import evaluate


class EvaluationTest(unittest.TestCase):
    def test_partial_recall_and_missing_evidence_are_reported_separately(self):
        cases = [
            {"id": "comparison", "category": "multi-hop", "prompt": "Compare",
             "expected": [{"section": "3.16", "text": "assessment"},
                          {"section": "4.21", "text": "checks"}]},
            {"id": "outside", "category": "insufficient-evidence", "prompt": "Outside", "expected": []},
        ]
        evidence = [{
            "chunk_id": "one", "section": "G3.16", "excerpt": "Written assessment",
            "url": "https://example.org/ohs", "graph_path": [],
        }]
        with patch("semantica_ke.evaluate.request_context", return_value={
            "snapshot_id": "s1", "mode_used": "keyword", "evidence": evidence,
        }):
            result = evaluate(None, "http://localhost", cases, ["auto"])
        self.assertEqual(result["runs"][0]["recall_at_5"], 0.5)
        self.assertEqual(result["runs"][0]["missing"], cases[0]["expected"][1:])
        self.assertEqual(result["summary"]["auto"]["modes_used"], {"keyword": 2})
        self.assertEqual(result["summary"]["auto"]["no_evidence_cases_returning_excerpts"], 1)
