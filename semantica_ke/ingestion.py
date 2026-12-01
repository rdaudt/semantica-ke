"""Discover and normalize public English WorkSafeBC HTML."""

import argparse
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

from bs4 import BeautifulSoup
import requests
from semantica.parse.html_parser import HTMLParser


ROOT = "https://www.worksafebc.com"
HOSTS = {"worksafebc.com", "www.worksafebc.com"}
USER_AGENT = "SemanticaKE"
MAX_BYTES = 12_000_000
REDIRECTS = {301, 302, 303, 307, 308}


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    heading: str
    text: str
    source_role: str | None = None
    origin_section: str | None = None


@dataclass(frozen=True)
class Document:
    document_id: str
    url: str
    title: str
    fetched_at: str
    content_hash: str
    chunks: tuple[Chunk, ...]
    links: tuple[str, ...]


def _digest(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def canonical_url(url: str, *, sitemap: bool = False) -> str | None:
    try:
        parts = urlsplit(url)
        if (
            parts.scheme not in {"http", "https"}
            or parts.hostname not in HOSTS
            or parts.username is not None
            or parts.port not in {None, 80 if parts.scheme == "http" else 443}
        ):
            return None
    except ValueError:
        return None
    path = parts.path or "/"
    decoded = unquote(path).lower()
    if "\\" in decoded or any(piece in {".", ".."} for piece in decoded.split("/")):
        return None
    if not sitemap and decoded != "/" and decoded.split("/")[1] != "en":
        return None
    if decoded.endswith((".pdf", ".ashx")):
        return None
    parameters = parse_qsl(parts.query, keep_blank_values=True)
    if any(unquote(value).lower().split("?", 1)[0].endswith((".pdf", ".ashx")) for _, value in parameters):
        return None
    query = urlencode(sorted((k, v) for k, v in parameters if not k.lower().startswith("utm_")))
    return ROOT + path + ("?" + query if query else "")


def parse_page(url: str, body: bytes, fetched_at: str) -> Document | None:
    soup = BeautifulSoup(body, "lxml")
    language = str(soup.html.get("lang", "")) if soup.html else ""
    if language and language.lower().split("-")[0] != "en":
        return None
    title = soup.title.get_text(" ", strip=True) if soup.title else url
    links = tuple(dict.fromkeys(urljoin(url, anchor["href"]) for anchor in soup.select("a[href]")))
    main = soup.select_one(".ohs_content") or soup.select_one("main, [role=main], article") or soup.body or soup
    for element in main.select("nav, footer, script, style, aside, [hidden]"):
        element.decompose()
    document_id = _digest(url)
    path = urlsplit(url).path
    guideline = "/ohs-guidelines/" in path
    default_role = "guidance" if guideline else None
    sections = []
    heading = title
    paragraphs = []
    for element in main.select("h1,h2,h3,h4,h5,h6,p,li,tr,pre,blockquote"):
        if element.name.startswith("h"):
            sections.append((heading, " ".join(paragraphs), default_role, None))
            heading = element.get_text(" ", strip=True)
            paragraphs = []
        elif not element.find_parent(["p", "li", "tr", "pre", "blockquote"]):
            if guideline and element.name == "blockquote" and paragraphs:
                introduction = paragraphs[-1]
                references = re.findall(r"\b\d+\.\d+(?:\.\d+)?\b", introduction)
                if introduction.casefold().startswith("regulatory excerpt") and len(set(references)) == 1:
                    paragraphs.pop()
                    sections.append((heading, " ".join(paragraphs), default_role, None))
                    sections.append((heading, element.get_text(" ", strip=True),
                                     "quoted_regulation", references[0]))
                    paragraphs = []
                    continue
            paragraphs.append(element.get_text(" ", strip=True))
    sections.append((heading, " ".join(paragraphs), default_role, None))
    if not any(text.strip() for _, text, _, _ in sections):
        sections = [(heading, HTMLParser().extract_text(str(main)), default_role, None)]
    chunks = []
    for section_heading, text, role, origin in sections:
        words = text.split()
        # Keep a regulation provision and all its nested qualifications together.
        provision = "/ohs-regulation/" in path and re.match(r"^\d+\.\d+", section_heading)
        size = max(1, len(words)) if provision or origin else 180
        for offset in range(0, len(words), size):
            chunk_text = " ".join(words[offset:offset + size])
            chunk_id = _digest(json.dumps([document_id, len(chunks), section_heading, chunk_text, role, origin]))
            chunks.append(Chunk(chunk_id, section_heading, chunk_text, role, origin))
    if not chunks:
        return None
    content_hash = _digest(json.dumps([title, [asdict(chunk) for chunk in chunks]]))
    return Document(document_id, url, title, fetched_at, content_hash, tuple(chunks), links)


class CrawlError(Exception):
    pass


class Crawler:
    def __init__(self, session: requests.Session, delay: float = 1.0):
        self.session = session
        self.delay = delay
        self.last_request = None
        self.robots = RobotFileParser()

    def fetch(self, url: str, *, sitemap: bool = False, robots: bool = False):
        visited = set()
        for _ in range(6):
            if url in visited:
                raise CrawlError("redirect loop")
            visited.add(url)
            if not robots and not self.robots.can_fetch(USER_AGENT, url):
                raise CrawlError("robots exclusion")
            if self.last_request is not None:
                time.sleep(max(0.0, self.delay - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            with self.session.get(
                url, headers={"User-Agent": USER_AGENT}, timeout=(5, 20),
                allow_redirects=False, stream=True,
            ) as response:
                if response.status_code in REDIRECTS:
                    location = response.headers.get("Location")
                    target = canonical_url(urljoin(url, location), sitemap=sitemap) if location else None
                    if not target or robots:
                        raise CrawlError("redirect outside scope")
                    url = target
                    continue
                response.raise_for_status()
                content_type = response.headers.get("Content-Type", "").split(";")[0].lower()
                if not (robots or sitemap) and content_type not in {"text/html", "application/xhtml+xml"}:
                    raise CrawlError(f"excluded media type: {content_type}")
                body = bytearray()
                for block in response.iter_content(65536):
                    body.extend(block)
                    if len(body) > MAX_BYTES:
                        raise CrawlError("response exceeds size limit")
                if b"%PDF-" in body[:1024]:
                    raise CrawlError("excluded PDF signature")
                return url, bytes(body)
        raise CrawlError("too many redirects")

    def crawl(self, limit: int, *, seeds: list[str] | None = None):
        _, body = self.fetch(ROOT + "/robots.txt", robots=True)
        self.robots.parse(body.decode("utf-8", errors="replace").splitlines())
        queue = deque((url, False) for url in (seeds if seeds is not None else [ROOT + "/en"]))
        if seeds is None:
            queue.extend((url, True) for url in self.robots.site_maps() or [ROOT + "/sitemap.xml"])
        seen = set()
        documents = {}
        ledger = []
        fetched_pages = 0
        while queue:
            candidate, sitemap = queue.popleft()
            url = canonical_url(candidate, sitemap=sitemap)
            if not url:
                ledger.append({"url": candidate, "status": "excluded", "reason": "outside corpus scope"})
                continue
            key = (url, sitemap)
            if key in seen:
                continue
            seen.add(key)
            if not self.robots.can_fetch(USER_AGENT, url):
                ledger.append({"url": url, "status": "excluded", "reason": "robots exclusion"})
                continue
            if not sitemap and fetched_pages >= limit:
                ledger.append({"url": url, "status": "deferred", "reason": "page limit"})
                continue
            try:
                if not sitemap:
                    fetched_pages += 1
                final_url, body = self.fetch(url, sitemap=sitemap)
                if sitemap:
                    root = ElementTree.fromstring(body)
                    kind = root.tag.rsplit("}", 1)[-1]
                    if kind not in {"urlset", "sitemapindex"}:
                        raise CrawlError("invalid sitemap root")
                    queue.extend((item.text.strip(), kind == "sitemapindex")
                                 for item in root.findall("./*/{*}loc") if item.text)
                    ledger.append({"url": url, "status": "discovered", "final_url": final_url})
                    continue
                document = parse_page(final_url, body, datetime.now(timezone.utc).isoformat())
                if document is None:
                    ledger.append({"url": url, "status": "excluded", "reason": "no English content"})
                    continue
                if seeds is None:
                    queue.extend((link, False) for link in document.links)
                status = "duplicate" if final_url in documents else "included"
                documents.setdefault(final_url, document)
                ledger.append({"url": url, "status": status, "final_url": final_url})
            except (CrawlError, requests.RequestException, ElementTree.ParseError) as error:
                reason = str(error)
                status = "excluded" if reason.startswith(("excluded", "redirect outside", "robots")) else "failed"
                ledger.append({"url": url, "status": status, "reason": reason})
        return list(documents.values()), ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=10, help="Maximum page fetch attempts")
    parser.add_argument("--seed", action="append", help="Fetch only these URLs, without following links")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    with requests.Session() as session:
        documents, ledger = Crawler(session).crawl(args.limit, seeds=args.seed)
    args.output.mkdir(parents=True, exist_ok=True)
    for name, records in (("documents", map(asdict, documents)), ("crawl-ledger", ledger)):
        with (args.output / (name + ".jsonl")).open("w", encoding="utf-8") as output:
            for record in records:
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"Saved {len(documents)} documents and {len(ledger)} crawl records.")


if __name__ == "__main__":
    main()
