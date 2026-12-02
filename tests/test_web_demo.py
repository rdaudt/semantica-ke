import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from semantica_ke.web_demo import app, resolve_path


class EvidencePathsTest(unittest.TestCase):
    def test_direction_and_duplicate_labels(self):
        nodes = [
            {"id": "a", "content": "Employer"},
            {"id": "b", "content": "Statement", "metadata": {"chunk_id": "one"}},
            {"id": "c", "content": "Statement", "metadata": {"chunk_id": "two"}},
        ]
        edges = [
            {"id": "ab", "source": "b", "target": "a", "type": "actor"},
            {"id": "ac", "source": "c", "target": "a", "type": "actor"},
        ]
        path = [{"source": "Employer", "target": "Statement",
                 "predicate": "actor", "direction": "reverse"}]
        self.assertEqual(resolve_path(nodes, edges, path, "one"), ["ab"])
        self.assertEqual(resolve_path(nodes, edges, path, "unknown"), [])
        self.assertEqual(resolve_path(nodes, edges, [], "one"), [])
        forward = [{"source": "Statement", "target": "Employer",
                    "predicate": "actor", "direction": "forward"}]
        self.assertEqual(resolve_path(nodes[:2], edges[:1], forward, "one"), ["ab"])
        self.assertEqual(resolve_path(nodes, edges, [{**path[0], "predicate": "missing"}], "one"), [])

    def test_snapshot_mismatch_and_completion_failure_preserve_evidence(self):
        evidence = {"chunk_id": "one", "graph_path": [{"direction": "forward"}]}
        context = {"snapshot_id": "old", "mode_used": "hybrid", "evidence": [evidence]}
        with (
            patch("semantica_ke.web_demo.request_context", return_value=context) as retrieve,
            patch("semantica_ke.web_demo.published_graph", return_value={"snapshot_id": "new"}),
            patch("semantica_ke.web_demo.synthesize_answer", side_effect=ValueError),
            patch("semantica_ke.web_demo.answer_without_context", return_value="Comparison answer"),
        ):
            response = TestClient(app, base_url="http://localhost").post(
                "/demo/ask", json={"prompt": "Question", "compare": True},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["snapshot_id"], "old")
        self.assertEqual(response.json()["evidence"], [{**evidence, "edge_ids": []}])
        self.assertIn("Answer generation failed", response.json()["answer"])
        self.assertEqual(response.json()["comparison"], "Comparison answer")
        retrieve.assert_called_once()
