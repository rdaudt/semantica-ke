"""Local retrieval over an in-memory OHS snapshot."""

from collections import Counter
import json
import math
import re

import numpy as np

from .snapshot import load_snapshot


def _tokens(text):
    return re.findall(r"\d+(?:\.\d+)+|\w+", text.casefold())


def _fuse(*rankings):
    scores = Counter()
    for ranking in rankings:
        for rank, item in enumerate(ranking, 1):
            scores[item] += 1 / (60 + rank)
    return sorted(scores, key=lambda item: (-scores[item], item))


class Retrieval:
    def __init__(self, manifest, chunks, titles, graph, vectors, embed_query):
        self.snapshot_id = manifest["snapshot_id"]
        self.chunks = {chunk["chunk_id"]: chunk for chunk in chunks}
        self.titles = titles
        self.graph = graph
        self.vectors = vectors
        self.embed_query = embed_query
        self.terms = {
            chunk_id: Counter(_tokens(f"{chunk['heading']} {chunk['text']}"))
            for chunk_id, chunk in self.chunks.items()
        }
        self.document_frequency = Counter(word for terms in self.terms.values() for word in terms)
        self.lengths = {chunk_id: terms.total() for chunk_id, terms in self.terms.items()}
        self.average_length = sum(self.lengths.values()) / max(1, len(self.chunks)) or 1

        serialized = graph.to_dict()
        self.nodes = {node["id"]: node for node in serialized["nodes"]}
        self.statement_chunks = {}
        for node in serialized["nodes"]:
            properties = {**node["properties"], **node["metadata"]}
            if node["type"] == "Statement" and properties.get("chunk_id") in self.chunks:
                self.statement_chunks.setdefault(properties["chunk_id"], []).append(node["id"])
        for edge in serialized["edges"]:
            source, target, predicate = edge["source"], edge["target"], edge["type"]
            graph.add_edge(target, source, f"inverse:{predicate}")

    def _keyword(self, prompt, limit):
        scores = Counter()
        for word in sorted(set(_tokens(prompt))):
            frequency = self.document_frequency[word]
            if not frequency:
                continue
            weight = math.log1p((len(self.chunks) - frequency + 0.5) / (frequency + 0.5))
            for chunk_id, terms in self.terms.items():
                count = terms[word]
                if count:
                    norm = 1.2 * (0.25 + 0.75 * self.lengths[chunk_id] / self.average_length)
                    scores[chunk_id] += weight * count * 2.2 / (count + norm)
        return sorted(scores, key=lambda item: (-scores[item], item))[:limit]

    def _semantic(self, prompt, limit):
        query = np.asarray(self.embed_query(prompt), dtype=np.float32)
        hits = self.vectors.search_vectors(query, k=limit)
        return list(dict.fromkeys(
            hit["metadata"]["chunk_id"] for hit in hits
            if hit["metadata"].get("chunk_id") in self.chunks
        ))

    def _entity_seeds(self, prompt):
        words = " " + " ".join(_tokens(prompt)) + " "
        matches = []
        for node in self.nodes.values():
            label = " ".join(_tokens(node["content"] or ""))
            if label and f" {label} " in words:
                matches.append((len(label), node["id"]))
        return [node for _, node in sorted(matches, reverse=True)[:10]]

    def _graph_evidence(self, seeds):
        paths = {}
        for seed in dict.fromkeys(seeds):
            neighbors = self.graph.get_neighbors(seed, hops=3, include_distance_metadata=True)
            incoming = {neighbor["id"]: neighbor["relationship"] for neighbor in neighbors}
            for neighbor in neighbors:
                node_path = neighbor["path_to_anchor"]
                chunk_id = neighbor["metadata"].get("chunk_id")
                if chunk_id not in self.chunks or chunk_id in paths:
                    continue
                paths[chunk_id] = [
                    {
                        "source": self.nodes[source]["content"],
                        "target": self.nodes[target]["content"],
                        "predicate": incoming[target].removeprefix("inverse:"),
                        "direction": "reverse" if incoming[target].startswith("inverse:") else "forward",
                    }
                    for source, target in zip(node_path, node_path[1:])
                ]
        return paths

    def retrieve(self, prompt, mode, top_k):
        paths = {}
        if mode == "keyword":
            ranking = self._keyword(prompt, top_k)
        elif mode == "semantic":
            ranking = self._semantic(prompt, top_k)
        elif mode == "graph":
            paths = self._graph_evidence(self._entity_seeds(prompt))
            ranking = list(paths)
        else:
            shortlist = max(10, top_k * 2)
            keyword = self._keyword(prompt, shortlist)
            semantic = self._semantic(prompt, shortlist)
            linked = [chunk_id for chunk_id in _fuse(keyword, semantic)
                      if chunk_id in self.statement_chunks]
            seeds = [node for chunk_id in linked[:top_k] for node in self.statement_chunks[chunk_id]]
            paths = self._graph_evidence(seeds)
            ranking = _fuse(keyword, semantic, paths)
        evidence = []
        for chunk_id in ranking[:top_k]:
            chunk = self.chunks[chunk_id]
            evidence.append({
                "chunk_id": chunk_id,
                "url": chunk["url"],
                "title": self.titles.get(chunk["url"], chunk["heading"]),
                "excerpt": chunk["text"],
                "section": chunk["section"],
                "source_type": chunk["source_type"],
                "source_role": chunk.get("source_role"),
                "origin_section": chunk.get("origin_section"),
                "graph_path": paths.get(chunk_id, []),
            })
        return evidence


def load_retrieval(store, embedding_cache):
    from fastembed import TextEmbedding

    with store.open_snapshot() as kb:
        manifest, graph, vectors = load_snapshot(kb)
        chunks = json.loads((kb / "chunks.json").read_text(encoding="utf-8"))
        with (kb.parent / "input" / "documents.jsonl").open(encoding="utf-8") as source:
            titles = {doc["url"]: doc["title"] for doc in map(json.loads, source)}
    embedder = TextEmbedding(manifest["embedding_model"], cache_dir=str(embedding_cache), threads=2)
    return Retrieval(manifest, chunks, titles, graph, vectors,
                     lambda prompt: next(embedder.query_embed(prompt)))
