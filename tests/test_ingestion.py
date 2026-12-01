import unittest
from unittest.mock import Mock

from semantica_ke.ingestion import Crawler, CrawlError, ROOT, canonical_url, parse_page


def response(body=b"", status=200, **headers):
    result = Mock(status_code=status, headers=headers)
    result.__enter__ = Mock(return_value=result)
    result.__exit__ = Mock(return_value=False)
    result.iter_content.return_value = [body]
    return result


class IngestionTest(unittest.TestCase):
    def test_guideline_keeps_regulatory_excerpt_separate_from_guidance(self):
        body = b"""<main><h6>G4.21 Working alone</h6>
          <p><strong>Regulatory excerpt</strong><br>Section 4.21 of the OHS Regulation states:</p>
          <blockquote><p>The employer must record checks.</p></blockquote>
          <p>Consider using a call-in system.</p></main>"""
        url = ROOT + "/en/ohs-guidelines/guidelines-part-04"
        document = parse_page(url, body, "now")
        quote, guidance = document.chunks
        self.assertEqual((quote.source_role, quote.origin_section), ("quoted_regulation", "4.21"))
        self.assertEqual(quote.text, "The employer must record checks.")
        self.assertEqual((guidance.source_role, guidance.origin_section), ("guidance", None))
    def test_ohs_provision_preserves_qualifications_beyond_normal_chunk_size(self):
        body = ("<main><h6>3.16 Basic requirements</h6><p>"
                + "condition " * 185 + "unless an exception applies.</p>"
                + "<h6>3.17 Next requirement</h6><p>Other rule.</p></main>")
        url = ROOT + "/en/ohs-regulation/part-03"
        document = parse_page(url, body.encode(), "now")
        self.assertEqual(len(document.chunks), 2)
        self.assertTrue(document.chunks[0].text.endswith("unless an exception applies."))
        self.assertEqual(document.chunks[1].heading, "3.17 Next requirement")

    def test_seeded_crawl_does_not_follow_links_or_sitemaps(self):
        session = Mock()
        session.get.side_effect = [
            response(b"User-agent: *\nSitemap: https://www.worksafebc.com/sitemap.xml\n"),
            response(b'<main><p>Sample</p><a href="/en/other">Other</a></main>',
                     **{"Content-Type": "text/html"}),
        ]
        documents, ledger = Crawler(session, delay=0).crawl(4, seeds=[ROOT + "/en/sample"])
        self.assertEqual([doc.url for doc in documents], [ROOT + "/en/sample"])
        self.assertEqual(len(ledger), 1)
        self.assertEqual(session.get.call_count, 2)

    def test_canonical_urls(self):
        self.assertEqual(
            canonical_url("http://worksafebc.com/en/claims?utm_source=x&section=2#top"),
            "https://www.worksafebc.com/en/claims?section=2",
        )
        for path in ("/fr/claims", "/en/guide.PDF", "/en/guide.ashx", "/en/x?file=a.pdf"):
            with self.subTest(path=path):
                self.assertIsNone(canonical_url("https://www.worksafebc.com" + path))
        self.assertIsNone(canonical_url("https://elsewhere.example/en/claims"))

    def test_parse_preserves_sections_and_stable_ids(self):
        page = b'<html lang="en"><title>Claims</title><nav>Menu</nav><main><h1>Claims</h1><p>Report an injury.'
        url = "https://www.worksafebc.com/en/claims"
        result = parse_page(url, page, "2026-12-01T12:00:00Z")
        again = parse_page(url, page, "2026-12-02T12:00:00Z")
        self.assertEqual(result.title, "Claims")
        self.assertEqual(result.chunks[0].heading, "Claims")
        self.assertEqual(result.chunks[0].text, "Report an injury.")
        self.assertEqual(result.chunks, again.chunks)
        self.assertIsNone(parse_page(url, b'<html lang="fr"><main>Texte</main>', "now"))

    def test_crawl_deduplicates_and_checks_robots_before_requesting(self):
        session = Mock()
        session.get.side_effect = [
            response(b"User-agent: *\nDisallow: /en/private\n"),
            response(b'<main><h1>Claims</h1><p>Report an injury.</p>'
                     b'<a href="/en/private">Excluded</a>'
                     b'<a href="/en?utm_source=test">Duplicate</a></main>',
                     **{"Content-Type": "text/html"}),
            response(b"<urlset><url><loc>https://www.worksafebc.com/en#top</loc></url></urlset>"),
        ]
        documents, ledger = Crawler(session, delay=0).crawl(limit=5)
        self.assertEqual([document.url for document in documents], [ROOT + "/en"])
        self.assertEqual(session.get.call_count, 3)
        self.assertIn(
            {"url": ROOT + "/en/private", "status": "excluded", "reason": "robots exclusion"},
            ledger,
        )

    def test_redirect_is_checked_before_following(self):
        session = Mock()
        session.get.return_value = response(status=302, Location="/en/wrapper.ashx")
        crawler = Crawler(session, delay=0)
        crawler.robots.parse(["User-agent: *", "Allow: /"])
        with self.assertRaisesRegex(CrawlError, "redirect outside scope"):
            crawler.fetch(ROOT + "/en/link")
        self.assertEqual(session.get.call_count, 1)

    def test_pdf_signature_overrides_html_content_type(self):
        session = Mock()
        session.get.return_value = response(b"%PDF-1.7", **{"Content-Type": "text/html"})
        crawler = Crawler(session, delay=0)
        crawler.robots.parse(["User-agent: *", "Allow: /"])
        with self.assertRaisesRegex(CrawlError, "excluded PDF signature"):
            crawler.fetch(ROOT + "/en/download")
