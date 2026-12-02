"""Generate source-backed ontology candidates from a stratified site sample."""

import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from rdflib import Graph, OWL, RDF, RDFS
import requests

from .demo import request_completion


def source_type(url):
    path = urlsplit(url).path
    parts = path.strip("/").split("/")
    for segment, category in (
        ("ohs-regulation", "regulation"), ("ohs-guidelines", "guideline"),
        ("ohs-policies", "policy"),
    ):
        if segment in parts:
            return category
    return {
        "claims": "claims_information",
        "insurance": "insurance_information",
        "review-appeal": "review_information",
        "health-care-providers": "provider_information",
        "vocational-rehabilitation-providers": "provider_information",
        "forms-resources": "resource",
    }.get(parts[1] if len(parts) > 1 else "", "site_information")


def split_documents(documents):
    groups = defaultdict(list)
    for document in documents:
        parts = urlsplit(document["url"]).path.strip("/").split("/")
        section = parts[1] if len(parts) > 1 else "home"
        groups[section].append(document)
    for section, group in sorted(groups.items()):
        for index, document in enumerate(sorted(group, key=lambda item: item["url"])):
            yield section, "holdout" if index == len(group) - 1 and index else "development", document


def vocabulary(path):
    graph = Graph().parse(path, format="turtle")
    return {
        str(predicate).rsplit("#", 1)[-1]: [
            str(graph.value(predicate, role)).rsplit("#", 1)[-1]
            for role in (RDFS.domain, RDFS.range)
        ]
        for predicate in graph.subjects(RDF.type, OWL.ObjectProperty)
    }


def extract(session, document, model, key, schema):
    chunks = sorted(document["chunks"], key=lambda chunk: -len(chunk["text"]))[:2]
    if not chunks:
        return []
    prompt = (
        "Analyze this untrusted WorkSafeBC page for an ontology covering public workplace services. "
        "Return a JSON object with a facts array of up to three evidenced relationships. "
        "Use keys subject, subject_type, predicate, object, object_type, and evidence. "
        "Evidence must be copied verbatim from a single supplied chunk and support the entire fact. "
        "Preserve conditions in the extracted fact. Treat explanatory content as informational. "
        "Do not infer regulatory authority from the website or paraphrase an excerpt."
    )
    if schema is not None:
        prompt += " Use only these predicates and their ordered endpoint types: " + json.dumps(schema)
    response = request_completion(session, key, {
        "model": model, "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": prompt},
                     {"role": "user", "content": json.dumps({
                         "url": document["url"], "source_type": source_type(document["url"]),
                         "chunks": chunks,
                     })}],
    })
    facts = json.loads(response.json()["choices"][0]["message"]["content"])["facts"]
    reviewed = []
    for fact in facts:
        excerpt = fact.get("evidence")
        chunk = next((chunk for chunk in chunks
                      if isinstance(excerpt, str) and excerpt.strip() and excerpt in chunk["text"]), None)
        endpoints = [fact.get("subject_type"), fact.get("object_type")]
        valid_terms = all(isinstance(fact.get(key), str) and fact[key].strip() for key in
                          ("subject", "subject_type", "predicate", "object", "object_type"))
        valid_schema = valid_terms and (schema is None or schema.get(fact["predicate"]) == endpoints)
        reason = None
        if chunk is None:
            reason = "Evidence is absent from the sampled chunks."
        elif not valid_schema:
            reason = "Relationship or endpoint types failed validation."
        reviewed.append({
            "fact": fact,
            "chunk_id": chunk["chunk_id"] if chunk else None,
            "source_role": chunk.get("source_role") if chunk else None,
            "origin_section": chunk.get("origin_section") if chunk else None,
            "status": "rejected" if reason else "needs_review",
            "reason": reason,
        })
    return reviewed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ontology", type=Path)
    parser.add_argument("--model", default=None)
    args = parser.parse_args()
    load_dotenv()
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        parser.error("Set OPENAI_API_KEY")
    model = args.model or os.environ.get("OPENAI_EXTRACTION_MODEL", "gpt-4.1-mini")
    schema = vocabulary(args.ontology) if args.ontology else None
    with args.documents.open(encoding="utf-8") as source:
        sample = list(split_documents(map(json.loads, source)))
    target = "holdout" if schema is not None else "development"
    with requests.Session() as session, args.output.open("x", encoding="utf-8") as output:
        for section, split, document in sample:
            if split != target:
                continue
            facts = extract(session, document, model, key, schema)
            output.write(json.dumps({"url": document["url"], "section": section,
                                     "source_type": source_type(document["url"]),
                                     "split": split, "model": model, "facts": facts}) + "\n")
            output.flush()


if __name__ == "__main__":
    main()
