import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from semantica_ke.site_ontology import extract, source_type, split_documents, vocabulary


class SiteOntologyTest(unittest.TestCase):
    def test_draft_keeps_pilot_relationship_types_and_adds_site_topics(self):
        folder = Path(__file__).resolve().parents[1] / "semantica_ke"
        pilot = vocabulary(folder / "ohs_vocabulary.ttl")
        draft = vocabulary(folder / "site_vocabulary.ttl")
        self.assertEqual({name: draft[name] for name in pilot}, pilot)
        self.assertEqual(draft["hasPremium"], ["Coverage", "Premium"])
        self.assertEqual(draft["concernsClaim"], ["Decision", "Claim"])

    def test_source_type_keeps_authority_distinct(self):
        base = "https://www.worksafebc.com/en/"
        self.assertEqual(source_type(base + "claims/return-to-work"), "claims_information")
        self.assertEqual(source_type(base + "law-policy/ohs-regulation/part-04"), "regulation")
        self.assertEqual(source_type(base + "law-policy/ohs-guidelines/guidelines-part-04"), "guideline")
        self.assertEqual(source_type(base + "law-policy/ohs-policies/policies-part-04"), "policy")

    def test_split_reserves_one_page_per_section(self):
        base = "https://www.worksafebc.com/en/"
        documents = [{"url": base + path} for path in ("claims/z", "insurance/a", "claims/a")]
        self.assertEqual(
            [(section, split) for section, split, _ in split_documents(documents)],
            [("claims", "development"), ("claims", "holdout"), ("insurance", "development")],
        )

    def test_checks_excerpts_and_endpoint_types(self):
        document = {"url": "https://www.worksafebc.com/en/claims/example", "chunks": [
            {"chunk_id": "c1", "text": "Workers can report an injury."},
        ]}
        fact = {"subject": "Workers", "subject_type": "WorkplaceRole", "predicate": "canUse",
                "object": "report an injury", "object_type": "Service",
                "evidence": "Workers can report an injury."}
        response = Mock()
        response.json.return_value = {"choices": [{"message": {"content": json.dumps({"facts": [
            fact, {**fact, "object_type": "Hazard"}, {**fact, "evidence": "An invented quotation."},
        ]})}}]}
        with patch("semantica_ke.site_ontology.request_completion", return_value=response):
            results = extract(None, document, "test-model", "test-key",
                              {"canUse": ["WorkplaceRole", "Service"]})
        self.assertEqual([item["status"] for item in results], ["needs_review", "rejected", "rejected"])
        self.assertEqual(results[0]["chunk_id"], "c1")
