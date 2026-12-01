# WorkSafeBC context layer implementation plan

The [design plan](design-plan.md) defines the service and its interfaces. MVP1 includes HTML ingestion, ontology-driven extraction, local graph and vector storage, four retrieval modes, automatic routing, the context API, and a demo chatbot. MVP1 is accepted on a representative corpus. Full eligible-site ingestion follows immediately.

| Stage | Deliverable | Verification gate |
|---|---|---|
| **0. Establish the baseline** | Save both plans. Retain the Windows Python 3.12 environment and the existing Semantica pin. | Check local and remote branches for unmerged work before creating a feature branch. Verify the five baseline smoke tests and `pip check`. |
| **1. Discover and parse HTML** | Implement crawl discovery, a crawl ledger, the normalized HTML adapter, and deterministic chunking. | Test robots exclusions, redirects, duplicates, English filtering, PDF and ASHX exclusions, and malformed HTML. Confirm readable text and preserved headings in a bounded live sample. |
| **2. Extract facts and publish snapshots** | Implement the pilot OWL ontology, OpenAI extraction, schema and evidence validation, local embeddings, and graph and FAISS persistence. | Reject invalid predicates, incompatible endpoints, and absent excerpts. Round-trip a snapshot through service restart. An interrupted build leaves the prior snapshot usable. |
| **3. Serve retrieval** | Implement keyword, semantic, graph, and hybrid modes, automatic routing, evidence assembly, and FastAPI endpoints. | Verify exact lookup, paraphrase, multi-hop retrieval, empty results, explicit mode bypass, router fallback, and stable citations. Verify that a semantic hit leads to additional evidence through graph expansion. |
| **4. Demo and accept MVP1** | Add the terminal chatbot. Evaluate 30–50 English pages across regulations or policy, claims guidance, and prevention. Manually review 100–200 representative facts and 30–50 lookup, paraphrase, multi-hop, and insufficient-evidence questions. | Report per-mode evidence recall@5, latency, router decisions, and representative misses. Require accepted facts to pass schema validation and resolve to source excerpts. Demonstrate a cited chatbot answer after a fresh snapshot load. |
| **5. Ingest the full eligible site** | Run the pipeline across the discoverable English main-site corpus and publish an expanded snapshot. | Account for every discovered URL. Report fetch and parse failures separately from intentional exclusions. Verify restart, memory use, and retrieval on the expanded snapshot. |

## Later releases

- **Temporal retrieval.** Add effective and superseded dates with source provenance and an optional as-of query. Test historical, current, and unknown-date cases. Record fetch time separately.
- **Incremental maintenance.** Detect new, changed, and removed sources, reuse unchanged extraction and embeddings, and reconcile affected graph evidence. Compare incremental output against a clean rebuild of the same input.
- **Feedback and learning.** Capture evidence judgments against the prompt, retrieval mode, and snapshot. Use reviewed feedback to tune ranking and routing and verify changes on held-out questions before promotion.
- **Additional file formats.** Add PDF, Markdown, DOCX, and text adapters to the shared ingestion interface. Test each format separately and keep the WorkSafeBC web corpus exclusions in place.
