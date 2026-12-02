import unittest
from unittest.mock import Mock

from semantica_ke.demo import answer_question, INSUFFICIENT


class DemoTest(unittest.TestCase):
    def test_empty_evidence_does_not_call_openai(self):
        session = Mock()
        session.post.return_value.json.return_value = {"evidence": [], "mode_used": "keyword"}
        result = answer_question(session, "http://localhost:8000", "test", "keyword", 5, "key", "model")
        self.assertEqual(result["answer"], INSUFFICIENT)
        self.assertEqual(session.post.call_count, 1)

    def test_invalid_citation_abstains_and_valid_citation_resolves(self):
        for number, expected in ((2, INSUFFICIENT), (1, "Record checks. [1]")):
            with self.subTest(number=number):
                session = Mock()
                context = Mock()
                context.json.return_value = {
                    "evidence": [{"title": "WorkSafeBC", "url": "https://example.org", "section": "4.21"}],
                    "mode_used": "semantic",
                    "augmented_prompt": "enriched",
                }
                model = Mock()
                model.json.return_value = {"choices": [{"message": {"content":
                    '{"claims":[{"text":"Record checks.","citations":[' + str(number) + ']}]}'
                }}]}
                session.post.side_effect = [context, model]
                result = answer_question(session, "http://localhost:8000", "test", "semantic", 5, "key", "model")
                self.assertEqual(result["answer"], expected)
                if number == 1:
                    self.assertEqual(result["sources"][0]["url"], "https://example.org")
