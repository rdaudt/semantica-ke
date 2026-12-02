import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from semantica_ke.context_api import create_app


class ContextApiTest(unittest.TestCase):
    def test_explicit_mode_bypasses_router_and_preserves_prompt(self):
        retrieve = Mock(return_value=[{
            "url": "https://example.org/ohs",
            "title": "WorkSafeBC",
            "excerpt": "Record checks.",
            "chunk_id": "one",
            "graph_path": [],
        }])
        engine = Mock(snapshot_id="s1", retrieve=retrieve)
        router = Mock(side_effect=AssertionError("explicit mode called the router"))
        with TestClient(create_app(loader=lambda: engine, router=router)) as client:
            self.assertEqual(client.get("/health").json()["snapshot_id"], "s1")
            response = client.post("/v1/context", json={"prompt": " Check? ", "mode": "keyword"})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json()["augmented_prompt"].startswith(" Check? "))
            self.assertEqual(response.json()["evidence"][0]["chunk_id"], "one")
        router.assert_not_called()
        retrieve.assert_called_once_with(" Check? ", "keyword", 5)

    def test_auto_falls_back_and_rejects_invalid_requests(self):
        engine = Mock(snapshot_id="s1", retrieve=Mock(return_value=[]))
        with TestClient(create_app(loader=lambda: engine, router=lambda _: "invalid")) as client:
            response = client.post("/v1/context", json={"prompt": "Check?"})
            self.assertEqual(response.json()["mode_used"], "hybrid")
            self.assertEqual(response.json()["augmented_prompt"], "Check?")
            self.assertEqual(client.post("/v1/context", json={"prompt": "  "}).status_code, 422)
            self.assertEqual(client.post("/v1/context", json={"prompt": "x", "top_k": 21}).status_code, 422)
