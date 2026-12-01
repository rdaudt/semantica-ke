import unittest
from pathlib import Path

from semantica.semantic_extract.schema import ExtractionSchema

from semantica_ke.ohs_discovery import review_record, select_chunks


class OhsDiscoveryTest(unittest.TestCase):
    def test_constrained_extraction_checks_authority_and_endpoint_types(self):
        path = Path(__file__).resolve().parents[1] / "semantica_ke" / "ohs_vocabulary.ttl"
        schema = ExtractionSchema.from_owl(str(path), format="turtle")
        chunk = {
            "url": "https://www.worksafebc.com/example",
            "section": "G4.21",
            "source_type": "guideline",
            "chunk_id": "one",
            "text": "Check on the worker.",
        }
        edge = {
            "subject_type": "Statement", "subject": "Check on the worker",
            "predicate": "hasActor", "object_type": "WorkplaceRole", "object": "employer",
        }
        candidate = {
            "source_role": "quoted_regulation", "origin_section": "4.21", "modality": "obligation",
            "conditions": [], "exceptions": [], "evidence": chunk["text"], "relations": [edge],
        }
        regulations = {"4.21": [chunk["text"]]}
        def check(**overrides):
            return review_record(
                chunk, {**candidate, **overrides}, schema=schema, regulation_text=regulations
            )

        self.assertEqual(check()["status"], "needs_review")
        self.assertIn("source authority", check(source_role=None)["reason"])
        self.assertIn("cannot establish", check(source_role="regulation")["reason"])
        self.assertIn("originating provision", check(origin_section="4.22")["reason"])
        self.assertIn("cannot establish", check(source_role="guidance")["reason"])
        self.assertIn("endpoint", check(relations=[{**edge, "object_type": "Procedure"}])["reason"])
        self.assertIn("describe the statement", check(relations=[{
            **edge, "subject_type": "Action", "predicate": "partOfProcedure",
            "object_type": "Procedure",
        }])["reason"])
        self.assertIn("exceptions", check(exceptions=None)["reason"])

        quoted = {**chunk, "source_role": "quoted_regulation", "origin_section": "4.21"}
        row = review_record(
            quoted, {**candidate, "source_role": None, "origin_section": "4.22"},
            schema=schema, regulation_text=regulations,
        )
        self.assertEqual(row["status"], "needs_review")
        self.assertEqual((row["source_role"], row["origin_section"]), ("quoted_regulation", "4.21"))
        self.assertIsNone(row["candidate"]["source_role"])
        explanation = {**chunk, "source_role": "guidance"}
        self.assertIn("cannot establish", review_record(
            explanation, candidate, schema=schema, regulation_text=regulations
        )["reason"])

    def test_draft_ontology_imports_with_directional_constraints(self):
        path = Path(__file__).resolve().parents[1] / "semantica_ke" / "ohs_vocabulary.ttl"
        schema = ExtractionSchema.from_owl(str(path), format="turtle")
        self.assertTrue(schema.has_concept("Statement"))
        self.assertTrue(schema.has_predicate("hasActor"))

    def test_development_and_holdout_are_disjoint(self):
        documents = [{
            "url": "https://www.worksafebc.com/en/ohs-guidelines/guidelines-part-04",
            "chunks": [
                {"heading": "G4.21 Working alone", "chunk_id": "development", "text": "A"},
                {"heading": "G4.47 Risk identification", "chunk_id": "holdout", "text": "B"},
                {"heading": "4.22 Quoted heading", "chunk_id": "wrong-type", "text": "C"},
            ],
        }]
        self.assertEqual([row["chunk_id"] for row in select_chunks(documents)], ["development"])
        self.assertEqual([row["chunk_id"] for row in select_chunks(documents, holdout=True)], ["holdout"])

    def test_candidate_evidence_is_checked_against_exact_chunk_text(self):
        chunk = {
            "url": "https://www.worksafebc.com/example",
            "section": "G4.21",
            "source_type": "guideline",
            "chunk_id": "one",
            "text": "Check on the worker.",
        }
        self.assertEqual(review_record(chunk, {"evidence": "Check on the worker."})["status"], "needs_review")
        self.assertEqual(review_record(chunk, {"evidence": "Call every hour."})["status"], "rejected")
