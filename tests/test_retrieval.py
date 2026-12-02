import unittest
from unittest.mock import Mock

from semantica.context import ContextGraph

from semantica_ke.retrieval import Retrieval


class RetrievalTest(unittest.TestCase):
    def test_hybrid_walks_from_vector_hit_to_different_source(self):
        graph = ContextGraph(advanced_analytics=False)
        graph.add_node("first", "Statement", "Record checks", chunk_id="one")
        graph.add_node("second", "Statement", "Prepare procedures", chunk_id="two")
        graph.add_node("employer", "WorkplaceRole", "Employer")
        graph.add_edge("first", "employer", "hasActor")
        graph.add_edge("second", "employer", "hasActor")
        chunks = [
            {"chunk_id": "one", "heading": "4.21", "text": "Record checks",
             "url": "https://example.org/one", "section": "4.21", "source_type": "regulation"},
            {"chunk_id": "two", "heading": "4.22", "text": "Prepare procedures",
             "url": "https://example.org/two", "section": "4.22", "source_type": "regulation"},
        ]
        vectors = Mock(search_vectors=Mock(return_value=[{"metadata": {"chunk_id": "one"}}]))
        retrieval = Retrieval({"snapshot_id": "s1"}, chunks, {}, graph, vectors, lambda _: [1, 0])
        self.assertEqual(retrieval.retrieve("4.21", "keyword", 2)[0]["chunk_id"], "one")
        self.assertEqual(retrieval.retrieve("unmatched", "keyword", 2), [])
        self.assertEqual([e["chunk_id"] for e in retrieval.retrieve("check-ins", "semantic", 2)], ["one"])
        hybrid = retrieval.retrieve("check-ins", "hybrid", 2)
        self.assertEqual([e["chunk_id"] for e in hybrid], ["one", "two"])
        self.assertEqual([edge["direction"] for edge in hybrid[1]["graph_path"]], ["forward", "reverse"])
        self.assertEqual({e["chunk_id"] for e in retrieval.retrieve("employer", "graph", 2)}, {"one", "two"})
