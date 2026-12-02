"""Build and publish a reviewed OHS knowledge base."""

import argparse
from datetime import datetime, timezone
from hashlib import file_digest, sha256
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np
from semantica.context import ContextGraph
from semantica.semantic_extract.schema import ExtractionSchema
from semantica.vector_store import VectorStore

from .ohs_discovery import review_record, select_chunks
from .publication import DEFAULT_ROOT, RunStore


ONTOLOGY = Path(__file__).with_name("ohs_vocabulary.ttl")
MODEL = "BAAI/bge-small-en-v1.5"


def _read_rows(path):
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source]


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _checksum(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def _id(*fields):
    return sha256(json.dumps(fields, ensure_ascii=False).encode("utf-8")).hexdigest()


def build_run(run, source, review_path, embed, *, model=MODEL):
    """Create a candidate run from an explicit review of the extraction output."""
    review = json.loads(review_path.read_text(encoding="utf-8"))
    documents = _read_rows(source / "documents.jsonl")
    chunks = {
        chunk["chunk_id"]: chunk
        for holdout in (False, True)
        for chunk in select_chunks(documents, holdout=holdout)
    }
    regulations = {}
    for chunk in chunks.values():
        if chunk["source_type"] == "regulation":
            regulations.setdefault(chunk["section"], []).append(chunk["text"])
    schema = ExtractionSchema.from_owl(str(ONTOLOGY), format="turtle")
    approved = []
    expected = set()
    input_dir = run / "input"
    kb = run / "knowledge-base"
    report_dir = run / "pipeline-run-report"
    for directory in (input_dir, kb, report_dir):
        directory.mkdir(parents=True)
    for name in ("documents.jsonl", "crawl-ledger.jsonl"):
        copyfile(source / name, input_dir / name)
    for name, digest in review["source_checksums"].items():
        if Path(name).name != name or Path(name).suffix != ".jsonl":
            raise ValueError(f"Invalid candidate file name: {name}")
        candidate_path = source / name
        if _checksum(candidate_path) != digest:
            raise ValueError(f"Review does not match {name}")
        copyfile(candidate_path, report_dir / name)
        for line, row in enumerate(_read_rows(candidate_path), 1):
            if row["status"] != "needs_review":
                continue
            key = f"{name}:{line}"
            expected.add(key)
            decision = review["decisions"].get(key, {})
            if decision.get("status") not in ("approved", "rejected") or not decision.get("reason"):
                raise ValueError(f"Missing explicit review decision for {key}")
            if decision["status"] == "approved":
                chunk = chunks[row["chunk_id"]]
                validation = review_record(
                    chunk, row["candidate"], schema=schema, regulation_text=regulations
                )
                if validation["status"] != "needs_review":
                    raise ValueError(f"Approved candidate failed validation: {key}")
                approved.append({**validation, "status": "approved", "review_key": key})
    if expected != set(review["decisions"]) or not approved:
        raise ValueError("Review decisions must match candidates and approve at least one fact")

    graph = ContextGraph(advanced_analytics=False)
    statements_by_chunk = {}
    seen_nodes = set()
    for row in approved:
        fact = row["candidate"]
        statement_id = _id(row["chunk_id"], fact["evidence"], row["review_key"])
        statements_by_chunk.setdefault(row["chunk_id"], []).append(statement_id)
        provenance = {key: row[key] for key in ("chunk_id", "url", "section", "source_role", "origin_section")}
        provenance.update(evidence=fact["evidence"], modality=fact["modality"],
                          conditions=fact["conditions"], exceptions=fact["exceptions"])
        for edge in fact["relations"]:
            endpoints = []
            for side in ("subject", "object"):
                kind, label = edge[f"{side}_type"], edge[side]
                if kind == "Statement":
                    node_id = statement_id
                elif kind == "WorkplaceRole":
                    node_id = _id(kind, " ".join(label.casefold().split()))
                else:
                    node_id = _id(statement_id, kind, label)
                if node_id not in seen_nodes:
                    metadata = provenance if kind == "Statement" else {}
                    if not graph.add_node(node_id, kind, label, **metadata):
                        raise ValueError(f"Could not add graph node: {node_id}")
                    seen_nodes.add(node_id)
                endpoints.append(node_id)
            if not graph.add_edge(*endpoints, edge["predicate"], **provenance):
                raise ValueError(f"Could not add graph relation: {edge['predicate']}")

    indexed = list(chunks.values())
    matrix = np.asarray(list(embed([f"{c['heading']}\n{c['text']}" for c in indexed])), dtype=np.float32)
    if matrix.ndim != 2 or len(matrix) != len(indexed) or not matrix.shape[1] or not np.isfinite(matrix).all():
        raise ValueError("Embedding output must contain one finite vector per chunk")
    store = VectorStore(backend="faiss", dimension=matrix.shape[1])
    store.store_vectors(list(matrix), metadata=[
        {**chunk, "statement_ids": statements_by_chunk.get(chunk["chunk_id"], [])}
        for chunk in indexed
    ])
    store.save(str(kb / "vectors"))
    _write_json(kb / "graph.json", graph.to_dict())
    _write_json(kb / "chunks.json", indexed)
    copyfile(ONTOLOGY, kb / "ontology.ttl")
    copyfile(review_path, report_dir / "review.json")
    _write_json(report_dir / "summary.json", {
        "approved": len(approved), "rejected_in_review": len(expected) - len(approved),
        "indexed_chunks": len(indexed), "documents": len(documents), "reviewer": review["reviewer"],
    })
    _write_json(report_dir / "approved-facts.json", approved)
    checksums = {path.relative_to(kb).as_posix(): _checksum(path)
                 for path in sorted(kb.rglob("*")) if path.is_file()}
    _write_json(kb / "manifest.json", {
        "snapshot_id": _id(checksums, model),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "ontology_version": "0.1-draft",
        "embedding_model": model,
        "embedding_dimension": matrix.shape[1],
        "checksums": checksums,
    })
    _, restored_graph, restored_vectors = load_snapshot(kb)
    if len(restored_graph.nodes) != len(graph.nodes):
        raise ValueError("Graph round-trip lost nodes")
    if not restored_vectors.search_vectors(matrix[0], k=1):
        raise ValueError("FAISS round-trip returned no results")


def load_snapshot(kb):
    manifest = json.loads((kb / "manifest.json").read_text(encoding="utf-8"))
    expected = manifest["checksums"]
    for path in ("graph.json", "chunks.json", "ontology.ttl", "vectors/index.bin", "vectors/store_data.json"):
        if path not in expected:
            raise ValueError(f"Snapshot manifest is missing {path}")
    for name, digest in expected.items():
        artifact = (kb / name).resolve()
        if not artifact.is_relative_to(kb.resolve()) or _checksum(artifact) != digest:
            raise ValueError(f"Invalid snapshot artifact: {name}")
    graph = ContextGraph(advanced_analytics=False)
    graph.from_dict(json.loads((kb / "graph.json").read_text(encoding="utf-8")))
    vectors = VectorStore(backend="faiss", dimension=manifest["embedding_dimension"])
    vectors.load(str(kb / "vectors"))
    return manifest, graph, vectors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--embedding-cache", type=Path, required=True)
    args = parser.parse_args()
    from fastembed import TextEmbedding

    embedder = TextEmbedding(MODEL, cache_dir=str(args.embedding_cache), threads=2)
    store = RunStore(args.root)
    with TemporaryDirectory(prefix="semantica-ke-") as temp:
        candidate = Path(temp) / "run"
        build_run(candidate, args.source, args.review, embedder.embed)
        active = store.publish(candidate)
    print(f"Published reviewed snapshot to {active}")


if __name__ == "__main__":
    main()
