from pathlib import Path
import unittest

import numpy as np
from semantica.context import AgentContext, ContextGraph
from semantica.semantic_extract.schema import ExtractionSchema
from semantica.semantic_extract.schema_validator import SchemaValidator
from semantica.semantic_extract.types import Entity, Relation
from semantica.vector_store import VectorStore


ONTOLOGY = Path(__file__).with_name("fixtures") / "enterprise.ttl"
FACTS = (
    ("sap", "supports", "procurement", "A", "SAP supports procurement."),
    ("sap", "exposed_to", "risk", "B", "SAP is exposed to unauthorized access risk."),
    ("mfa", "mitigates", "risk", "C", "MFA mitigates unauthorized access risk."),
)
TRAVERSAL_TYPES = ["supported_by", "exposed_to", "mitigated_by"]
QUERY_VECTOR = np.array([1, 0, 0], dtype=np.float32)


class FixedEmbeddingStore(VectorStore):
    """Use FAISS with a known query vector and no embedding service."""

    def embed(self, text: str) -> np.ndarray:
        return QUERY_VECTOR.copy()


class SemanticaSmokeTest(unittest.TestCase):
    def setUp(self):
        self.entities = {
            "sap": Entity("SAP", "InformationSystem", 0, 3),
            "procurement": Entity("Procurement", "BusinessProcess", 0, 11),
            "risk": Entity("Unauthorized Access", "Risk", 0, 19),
            "mfa": Entity("MFA", "Control", 0, 3),
        }

    def test_owl_schema_accepts_facts_and_rejects_invalid_relations(self):
        validator = SchemaValidator(ExtractionSchema.from_owl(str(ONTOLOGY), format="turtle"))
        self.assertTrue(validator.validate_entities(list(self.entities.values())).valid)
        for subject, predicate, target, _, _ in FACTS:
            with self.subTest(predicate=predicate):
                relation = Relation(self.entities[subject], predicate, self.entities[target])
                self.assertTrue(validator.validate_relations([relation]).valid)

        for subject, predicate, target in (
            ("sap", "mitigates", "risk"),
            ("mfa", "mitigates", "procurement"),
            ("mfa", "unknown", "risk"),
        ):
            with self.subTest(subject=subject, predicate=predicate, target=target):
                relation = Relation(self.entities[subject], predicate, self.entities[target])
                self.assertFalse(validator.validate_relations([relation]).valid)

    def make_graph(self):
        graph = ContextGraph(advanced_analytics=False)
        for node_id, entity in self.entities.items():
            self.assertTrue(graph.add_node(node_id, entity.label, entity.text))
        for subject, predicate, target, document, _ in FACTS:
            self.assertTrue(graph.add_edge(subject, target, predicate, document_id=document))
        # ContextGraph walks outgoing edges. Materialize inverse lookup edges
        # under distinct types so traversal does not change the asserted facts.
        self.assertTrue(graph.add_edge("procurement", "sap", "supported_by", document_id="A"))
        self.assertTrue(graph.add_edge("risk", "mfa", "mitigated_by", document_id="C"))
        return graph

    def make_index(self):
        store = FixedEmbeddingStore(backend="faiss", dimension=3)
        store.store_vectors(
            list(np.eye(3, dtype=np.float32)),
            metadata=[
                {"node_id": seed, "document_id": document, "content": content}
                for seed, (_, _, _, document, content) in zip(
                    ("procurement", "sap", "mfa"), FACTS, strict=True
                )
            ],
        )
        return store

    def test_graph_traversal_from_explicit_seed(self):
        graph = self.make_graph()
        two_hops = graph.get_neighbors("procurement", hops=2, relationship_types=TRAVERSAL_TYPES)
        three_hops = graph.get_neighbors("procurement", hops=3, relationship_types=TRAVERSAL_TYPES)
        self.assertEqual({node["id"] for node in two_hops}, {"sap", "risk"})
        self.assertEqual({node["id"] for node in three_hops}, {"sap", "risk", "mfa"})

    def test_faiss_search_returns_procurement_evidence(self):
        store = self.make_index()
        hits = store.search_vectors(QUERY_VECTOR, k=1)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["metadata"]["document_id"], "A")
        self.assertEqual(hits[0]["metadata"]["node_id"], "procurement")

    def test_hybrid_vector_seed_expands_to_mfa(self):
        graph = self.make_graph()
        store = self.make_index()
        hits = store.search_vectors(QUERY_VECTOR, k=1)
        seed = hits[0]["metadata"]["node_id"]
        neighbors = graph.get_neighbors(
            seed, hops=3, relationship_types=TRAVERSAL_TYPES
        )
        self.assertEqual(
            [(node["id"], node["relationship"], node["hop"]) for node in neighbors],
            [("sap", "supported_by", 1), ("risk", "exposed_to", 2), ("mfa", "mitigated_by", 3)],
        )

    def test_agent_context_combines_vector_and_graph_sources(self):
        context = AgentContext(
            vector_store=self.make_index(),
            knowledge_graph=self.make_graph(),
            graph_expansion=True,
            max_expansion_hops=3,
            advanced_analytics=False,
        )
        results = context.retrieve("procurement", use_graph=True, deduplicate=False)
        sources = {result["source"].split(":")[0] for result in results}
        self.assertTrue({"vector", "graph"} <= sources, results)


if __name__ == "__main__":
    unittest.main()
