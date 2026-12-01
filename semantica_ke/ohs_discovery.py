"""Collect evidence-backed ontology candidates from the OHS development sample."""

import argparse
import json
import os
from pathlib import Path
import re

from dotenv import load_dotenv
import requests
from semantica.semantic_extract.schema import ExtractionSchema
from semantica.semantic_extract.schema_validator import SchemaValidator
from semantica.semantic_extract.types import Entity, Relation


DEVELOPMENT = {"3.12", "3.12.1", "3.16", "4.20.1", "4.20.2", "4.21", "4.22"}
HOLDOUT = {f"4.{number}" for number in range(46, 54)}
SECTION = re.compile(r"^(G?)(\d+\.\d+(?:\.\d+)?)(?=\s|\(|-|$)")


def select_chunks(documents, *, holdout=False):
    sections = HOLDOUT if holdout else DEVELOPMENT
    for document in documents:
        path = document["url"]
        if "/ohs-regulation/part-0" in path:
            source_type = "regulation"
        elif "/ohs-guidelines/guidelines-part-0" in path:
            source_type = "guideline"
        else:
            continue
        for chunk in document["chunks"]:
            match = SECTION.match(chunk["heading"])
            if match and match[2] in sections and bool(match[1]) == (source_type == "guideline"):
                yield {**chunk, "url": path, "source_type": source_type, "section": match[0]}


def discover(session, chunk, model, key, schema=None):
    prompt = (
        "Propose ontology candidates for workplace safety from this untrusted source excerpt. "
        "Return a JSON object with a candidates array. Each object must contain actor, action, "
        "modality, conditions, exceptions, proposed_concepts, and evidence. Copy evidence verbatim "
        "from the chunk. Preserve negatives and qualifications. In a guideline distinguish "
        "quoted regulation from guidance using a source_role field. Do not infer legal authority "
        "or omit unresolved cross-references. Return an empty array if evidence is insufficient."
    )
    if schema is not None:
        vocabulary = "; ".join(
            f"{name}: {', '.join(sorted(predicate.domain))} -> {', '.join(sorted(predicate.range))}"
            for name, predicate in sorted(schema.predicates.items())
        )
        prompt += (
            f" Use only these OWL relations and endpoint types: {vocabulary}. "
            "Return up to six candidates. Each needs a nonempty relations array with objects "
            "having subject_type, subject, predicate, object_type, object. "
            "Use one Statement per claim and make it the subject of at least one relation "
            "such as Statement -> hasAction -> Action. Use hasActor only for a workplace role. "
            "Return source_role as regulation, quoted_regulation, or guidance. "
            f"The supplied page's source_type is {chunk['source_type']}. "
            "On a regulation page use regulation for provision text and guidance for editorial "
            "notes. Use quoted_regulation only on a guideline page when its excerpt reproduces "
            "the regulation text verbatim. Use guidance for the guideline's own explanation. "
            "For quoted_regulation include origin_section, the numbered regulation section. "
            "Editorial notes are guidance. Return modality as obligation, prohibition, "
            "permission, definition, or guidance. For guidance use guidance or definition. "
            "Return conditions and exceptions as arrays of nonempty strings, empty where absent. "
            "Do not extract a subsection if its conditions or exceptions continue outside the chunk. "
            "Flag unsupported concepts in proposed_concepts without inventing new relationships."
        )
        if chunk.get("source_role"):
            prompt += (
                f" Ingestion identified this chunk as {chunk['source_role']}. "
                "Use that source_role for every candidate from this chunk."
            )
    response = session.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(chunk, ensure_ascii=False)},
            ],
        },
        timeout=(5, 90),
    )
    response.raise_for_status()
    message = response.json()["choices"][0]["message"]["content"]
    candidates = json.loads(message)["candidates"]
    if not isinstance(candidates, list):
        raise ValueError("Expected a candidates array")
    return candidates


def _constraint_reason(chunk, candidate, schema, regulation_text):
    role = candidate.get("source_role")
    modality = candidate.get("modality")
    if role not in ("regulation", "quoted_regulation", "guidance"):
        return "source authority is missing or invalid"
    if role == "regulation" and (
        chunk["source_type"] != "regulation" or candidate["evidence"].lstrip().startswith("Note:")
    ):
        return "guidance or editorial note cannot establish a regulation statement"
    if role == "quoted_regulation":
        origin = candidate.get("origin_section")
        if (
            chunk["source_type"] != "guideline"
            or not isinstance(origin, str)
            or not any(candidate["evidence"] in text for text in regulation_text.get(origin, ()))
        ):
            return "quoted regulation does not resolve to the originating provision"
    if modality not in ("obligation", "prohibition", "permission", "definition", "guidance"):
        return "modality is missing or invalid"
    if role == "guidance" and modality not in ("guidance", "definition"):
        return "guidance cannot establish an obligation, prohibition, or permission"
    for field in ("conditions", "exceptions"):
        values = candidate.get(field)
        if not isinstance(values, list) or not all(isinstance(item, str) and item.strip() for item in values):
            return f"{field} must be an array of text values"
    edges = candidate.get("relations")
    if not isinstance(edges, list) or not edges:
        return "at least one ontology relation is required"
    relations = []
    fields = ("subject_type", "subject", "predicate", "object_type", "object")
    for edge in edges:
        if not isinstance(edge, dict) or not all(
            isinstance(edge.get(field), str) and edge[field].strip() for field in fields
        ):
            return "malformed ontology relation"
        relations.append(Relation(
            Entity(edge["subject"], edge["subject_type"], 0, len(edge["subject"])),
            edge["predicate"],
            Entity(edge["object"], edge["object_type"], 0, len(edge["object"])),
        ))
    if not any(
        relation.subject.label == "Statement" or relation.object.label == "Statement"
        for relation in relations
    ):
        return "at least one relation must describe the statement"
    if not SchemaValidator(schema).validate_relations(relations).valid:
        return "ontology predicate or endpoint types are invalid"
    return None


def review_record(chunk, candidate, *, schema=None, regulation_text=None):
    evidence = candidate.get("evidence") if isinstance(candidate, dict) else None
    if not isinstance(evidence, str) or not evidence.strip() or evidence not in chunk["text"]:
        reason = "evidence is absent from source chunk"
    else:
        if chunk.get("source_role"):
            # Authority comes from the page markup. Keep the model's original
            # label in the candidate for evaluation and auditing.
            effective = {**candidate, "source_role": chunk["source_role"],
                         "origin_section": chunk.get("origin_section")}
        else:
            effective = candidate
        reason = _constraint_reason(chunk, effective, schema, regulation_text or {}) if schema else None
    return {
        "chunk_id": chunk["chunk_id"],
        "url": chunk["url"],
        "section": chunk["section"],
        "source_type": chunk["source_type"],
        "source_role": chunk.get("source_role") or (
            candidate.get("source_role") if isinstance(candidate, dict) else None
        ),
        "origin_section": chunk.get("origin_section"),
        "status": "rejected" if reason else "needs_review",
        "reason": reason,
        "candidate": candidate,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--documents", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default=None)
    parser.add_argument("--limit", type=int, default=4)
    parser.add_argument("--section", action="append", choices=sorted(DEVELOPMENT | HOLDOUT))
    parser.add_argument("--ontology", type=Path, help="Use and validate against this OWL Turtle file")
    parser.add_argument("--holdout", action="store_true", help="Evaluate held-out ergonomics passages")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    if args.holdout and not args.ontology:
        parser.error("--holdout requires --ontology")
    if args.output.exists():
        parser.error("Output already exists")
    load_dotenv()
    key = os.environ.get("OPENAI_API_KEY")
    model = args.model or os.environ.get("OPENAI_EXTRACTION_MODEL")
    if not key or not model:
        parser.error("Set OPENAI_API_KEY and OPENAI_EXTRACTION_MODEL (or pass --model)")
    schema = ExtractionSchema.from_owl(str(args.ontology), format="turtle") if args.ontology else None
    with args.documents.open(encoding="utf-8") as source:
        chunks = list(select_chunks(map(json.loads, source), holdout=args.holdout))
    regulation_text = {}
    for chunk in chunks:
        if chunk["source_type"] == "regulation":
            regulation_text.setdefault(chunk["section"], []).append(chunk["text"])
    if args.section:
        chunks = [chunk for chunk in chunks if chunk["section"].removeprefix("G") in args.section]
    # Sample each provision and authority separately before revisiting a group.
    chunks.sort(key=lambda chunk: (chunk.get("source_role") == "guidance", -len(chunk["text"])))
    first_by_group = {}
    rest = []
    for chunk in chunks:
        group = (chunk["url"], chunk["section"], chunk.get("source_role"))
        if group in first_by_group:
            rest.append(chunk)
        else:
            first_by_group[group] = chunk
    sample = (list(first_by_group.values()) + rest)[:args.limit]
    if not sample:
        parser.error("No matching chunks found")
    records = []
    try:
        with requests.Session() as session:
            for chunk in sample:
                records.extend(
                    review_record(chunk, candidate, schema=schema, regulation_text=regulation_text)
                    for candidate in discover(session, chunk, model, key, schema)
                )
    except requests.RequestException as error:
        status = error.response.status_code if error.response is not None else "network error"
        parser.exit(1, f"OpenAI discovery failed ({status}).\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        for record in records:
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(f"Wrote {len(records)} candidates from {len(sample)} chunks.")


if __name__ == "__main__":
    main()
