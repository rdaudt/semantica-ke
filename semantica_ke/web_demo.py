"""Loopback-only browser companion to the WorkSafeBC Context API."""

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import Field
import requests
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .context_api import ContextRequest
from .demo import answer_without_context, render_html, request_context, synthesize_answer
from .publication import DEFAULT_ROOT, RunStore

load_dotenv()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


class DemoQuestion(ContextRequest):
    model: str | None = Field(default=None, max_length=200)
    compare: bool = False


@lru_cache(maxsize=1)
def published_graph():
    root = Path(os.environ.get("SEMANTICA_KB_ROOT", str(DEFAULT_ROOT)))
    with RunStore(root).open_snapshot() as folder:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        data = (folder / "graph.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest["checksums"]["graph.json"]:
        raise ValueError("Graph checksum mismatch")
    graph = json.loads(data)
    return {"snapshot_id": manifest["snapshot_id"], "nodes": graph["nodes"], "edges": graph["edges"]}


def resolve_path(nodes, edges, steps, chunk_id):
    if not steps:
        return []
    by_id = {node["id"]: node for node in nodes}
    candidates = [(node["id"], ()) for node in nodes]
    for step in steps:
        outgoing = {}
        for edge in edges:
            source, target = edge["source"], edge["target"]
            if step["direction"] == "reverse":
                source, target = target, source
            if (edge["type"] == step["predicate"]
                    and by_id[source]["content"] == step["source"]
                    and by_id[target]["content"] == step["target"]):
                outgoing.setdefault(source, []).append((target, edge["id"]))
        candidates = [(target, path + (edge_id,)) for source, path in candidates
                      for target, edge_id in outgoing.get(source, ())]

    def evidence_chunk(node_id):
        node = by_id[node_id]
        return {**node.get("properties", {}), **node.get("metadata", {})}.get("chunk_id")

    matching = [candidate for candidate in candidates if evidence_chunk(candidate[0]) == chunk_id]
    paths = {path for _, path in matching or candidates}
    return list(paths.pop()) if len(paths) == 1 else []


@app.get("/demo/graph")
def graph_data():
    try:
        return published_graph()
    except (OSError, ValueError, KeyError):
        raise HTTPException(503, "Could not load the published graph. Check the snapshot and restart.") from None


@app.post("/demo/ask")
def ask(question: DemoQuestion):
    base_url = os.environ.get("SEMANTICA_CONTEXT_URL", "http://127.0.0.1:8000")
    key = os.environ.get("OPENAI_API_KEY")
    model = (question.model or "").strip() or os.environ.get("OPENAI_DEMO_MODEL", "gpt-4.1-mini")
    with requests.Session() as session:
        try:
            context = request_context(session, base_url, question.prompt, question.mode, question.top_k)
        except (requests.RequestException, ValueError):
            raise HTTPException(502, "Retrieval failed. Check the Context API and try again.") from None
        citation_evidence = {}
        try:
            result = synthesize_answer(session, context, key, model, citation_evidence=citation_evidence)
        except (requests.RequestException, ValueError):
            result = {"answer": "Answer generation failed. Check the OpenAI configuration.",
                      "sources": [], "mode_used": context["mode_used"]}
        comparison = None
        if question.compare:
            try:
                comparison = answer_without_context(session, question.prompt, key, model)
            except (requests.RequestException, ValueError):
                comparison = "Comparison failed. Check the OpenAI configuration."

    try:
        graph = published_graph()
    except (OSError, ValueError, KeyError):
        graph = None
    matching = graph is not None and graph["snapshot_id"] == context["snapshot_id"]
    evidence = context["evidence"]
    for item in evidence:
        item["edge_ids"] = (
            resolve_path(graph["nodes"], graph["edges"], item["graph_path"], item["chunk_id"])
            if matching and context["mode_used"] in {"graph", "hybrid"} else []
        )
    return {**result, "evidence": evidence, "citation_evidence": citation_evidence,
            "snapshot_id": context["snapshot_id"], "comparison": comparison,
            "html": render_html(question.prompt, result, comparison)}


app.mount("/", StaticFiles(directory=Path(__file__).with_name("web"), html=True))
