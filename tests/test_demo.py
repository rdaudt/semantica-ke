from contextlib import redirect_stdout
from io import StringIO
import unittest
from unittest.mock import Mock, patch

from semantica_ke.demo import answer_question, INSUFFICIENT, main


class DemoTest(unittest.TestCase):
    def test_html_report_escapes_text_and_links_web_sources(self):
        result = {
            "answer": "Grounded <answer> [1] [2]",
            "mode_used": "keyword",
            "sources": [
                {"citation": 1, "title": "Safety & health", "section": "4.21",
                 "url": "https://example.org/?a=1&b=2"},
                {"citation": 2, "title": "Unsafe URL", "section": None,
                 "url": "javascript:alert(1)"},
            ],
        }
        output = StringIO()
        with (
            patch("sys.argv", ["demo", "--format", "html", "--compare", "<question>"]),
            patch("semantica_ke.demo.answer_question", return_value=result),
            patch("semantica_ke.demo.answer_without_context", return_value="Direct <answer>"),
            redirect_stdout(output),
        ):
            main()

        report = output.getvalue()
        self.assertTrue(report.startswith("<!doctype html>"))
        self.assertIn("&lt;question&gt;", report)
        self.assertIn("Grounded &lt;answer&gt; [1] [2]", report)
        self.assertIn("Direct &lt;answer&gt;", report)
        self.assertIn("keyword", report)
        self.assertIn('href="https://example.org/?a=1&amp;b=2"', report)
        self.assertIn("Safety &amp; health", report)
        self.assertNotIn('href="javascript:', report)

    def test_html_requires_a_question(self):
        with (
            patch("sys.argv", ["demo", "--format", "html"]),
            patch("sys.stderr", new_callable=StringIO) as errors,
            self.assertRaises(SystemExit) as exit_status,
        ):
            main()
        self.assertEqual(exit_status.exception.code, 2)
        self.assertIn("--format html requires a question", errors.getvalue())

    def test_compare_sends_original_question_to_same_model(self):
        for compare in (False, True):
            with self.subTest(compare=compare):
                question = "What does WorkSafeBC require?"
                argv = ["demo", "--model", "test-model", question]
                if compare:
                    argv.append("--compare")
                output = StringIO()
                with (
                    patch("sys.argv", argv),
                    patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}),
                    patch("semantica_ke.demo.requests.Session") as session_factory,
                    redirect_stdout(output),
                ):
                    post = session_factory.return_value.__enter__.return_value.post
                    context, grounded, direct = Mock(), Mock(), Mock()
                    context.json.return_value = {
                        "evidence": [{"title": "WorkSafeBC", "url": "https://example.org"}],
                        "mode_used": "keyword",
                        "augmented_prompt": "Question with retrieved evidence",
                    }
                    grounded.json.return_value = {"choices": [{"message": {"content":
                        '{"claims":[{"text":"Grounded answer.","citations":[1]}]}'
                    }}]}
                    direct.json.return_value = {
                        "choices": [{"message": {"content": "Direct answer."}}]
                    }
                    post.side_effect = [context, grounded, direct]
                    main()

                displayed = output.getvalue()
                self.assertIn("Grounded answer. [1]", displayed)
                self.assertIn("[1] WorkSafeBC", displayed)
                self.assertIn("Retrieval: keyword", displayed)
                self.assertEqual(post.call_count, 3 if compare else 2)
                if compare:
                    _, grounded_call, direct_call = post.call_args_list
                    self.assertEqual(direct_call.args, grounded_call.args)
                    self.assertEqual(direct_call.kwargs["json"], {
                        "model": "test-model",
                        "messages": [{"role": "user", "content": question}],
                    })
                    self.assertLess(displayed.index("Grounded answer."), displayed.index("Direct answer."))
                    self.assertIn("Without retrieved context", displayed)
                else:
                    self.assertNotIn("Direct answer.", displayed)

    def test_same_page_and_section_share_a_display_citation(self):
        session = Mock()
        context, model = Mock(), Mock()
        page = {"title": "WorkSafeBC", "url": "https://example.org/ohs"}
        context.json.return_value = {
            "evidence": [{**page, "section": section} for section in ("4.21", "4.21", "4.22")],
            "mode_used": "keyword",
            "augmented_prompt": "enriched",
        }
        model.json.return_value = {"choices": [{"message": {"content":
            '{"claims":[{"text":"First claim.","citations":[2,1]},'
            '{"text":"Second claim.","citations":[1,3]}]}'
        }}]}
        session.post.side_effect = [context, model]
        result = answer_question(session, "http://localhost:8000", "test", "keyword", 5, "key", "model")
        self.assertEqual(result["answer"], "First claim. [1]\nSecond claim. [1] [2]")
        self.assertEqual([(s["citation"], s["section"]) for s in result["sources"]], [(1, "4.21"), (2, "4.22")])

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
