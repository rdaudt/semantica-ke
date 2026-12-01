# Semantica compatibility smoke tests

Work Package A uses Semantica 0.8.0 at commit `a71639c3b6456dce8fde70108970459f54cf42f7`. The dependency lock targets Windows x64 and was generated on CPython 3.12.10. Run these commands from the repository root with the project virtual environment in place.

```powershell
rtk proxy .\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.lock
rtk proxy .\.venv\Scripts\python.exe -m pip check
rtk proxy .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

- `ExtractionSchema.from_owl(..., format="turtle")` imports the local OWL fixture. `SchemaValidator` accepts the three expected facts and rejects an unknown predicate and incompatible domain or range classes.
- `ContextGraph.get_neighbors` traverses outgoing edges. The path from Procurement to MFA uses two inverse lookup edges with distinct types. MFA is three hops from Procurement, so a two-hop limit misses it.
- FAISS returns the indexed evidence metadata as dictionaries. Explicit hybrid retrieval uses document A's vector match to seed Procurement, then expands through the typed graph to MFA.
- Native `AgentContext.retrieve` returns both graph and vector results in the fixture. At this revision it collects them separately before ranking. With `ContextGraph`, graph candidates start with a keyword query, so vector-hit-to-node expansion is demonstrated explicitly in the separate hybrid test.

The fixtures supply pre-extracted facts and deterministic embeddings. The checks cover API behavior. They do not measure extraction quality, semantic ranking, or answer grounding. The optional embedding and Node2Vec backends can emit startup notices in this minimal environment.
