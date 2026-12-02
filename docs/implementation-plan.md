# WorkSafeBC context layer implementation plan

The [design plan](design-plan.md) defines the service and its interfaces. MVP1 includes HTML ingestion, ontology-driven extraction, local graph and vector storage, four retrieval modes, automatic routing, the context API, and a demo chatbot. MVP1 is accepted on a representative corpus. Full eligible-site ingestion follows immediately.

| Stage | Deliverable | Verification gate |
|---|---|---|
| **0. Establish the baseline** | Save both plans. Retain the Windows Python 3.12 environment and the existing Semantica pin. | Check local and remote branches for unmerged work before creating a feature branch. Verify the five baseline smoke tests and `pip check`. |
| **1. Discover and parse HTML** | Implement crawl discovery, a crawl ledger, the normalized HTML adapter, and deterministic chunking. | Test robots exclusions, redirects, duplicates, English filtering, PDF and ASHX exclusions, and malformed HTML. Confirm readable text and preserved headings in a bounded live sample. |
| **2. Extract facts and publish snapshots** | Implement the pilot OWL ontology, OpenAI extraction, schema and evidence validation, and local embeddings. Publish the input corpus, knowledge base artifacts, and run report under `D:\wsbc-website-kb\last-pipeline-run`, and archive the previous run under `previous-pipeline-runs`. Define the report format separately. | Reject invalid predicates, incompatible endpoints, and absent excerpts. Verify first publication, archival on a second successful run, and recovery from interrupted publication. Verify that the API loads from `last-pipeline-run\knowledge-base` on restart. |
| **3. Serve retrieval** | Implement keyword, semantic, graph, and hybrid modes, automatic routing, evidence assembly, and FastAPI endpoints. | Verify exact lookup, paraphrase, multi-hop retrieval, empty results, explicit mode bypass, router fallback, and stable citations. Verify that a semantic hit leads to additional evidence through graph expansion. |
| **4. Demo and accept MVP1** | Add the terminal chatbot. Evaluate 30–50 English pages across regulations or policy, claims guidance, and prevention. Manually review 100–200 representative facts and 30–50 lookup, paraphrase, multi-hop, and insufficient-evidence questions. | Report per-mode evidence recall@5, latency, router decisions, and representative misses. Require accepted facts to pass schema validation and resolve to source excerpts. Demonstrate a cited chatbot answer after a fresh snapshot load. |
| **5. Ingest the full eligible site** | Run the pipeline across the discoverable English main-site corpus and publish an expanded snapshot. | Account for every discovered URL. Report fetch and parse failures separately from intentional exclusions. Verify restart, memory use, and retrieval on the expanded snapshot. |

## Stage 2A — Develop the OHS ontology

1. Add a seeded ingestion mode for the four canonical English HTML pages covering OHS Regulation Parts 3 and 4 and their matching guidelines. Keep the crawl ledger and existing PDF and ASHX exclusions. Preserve section identifiers and subsection boundaries. Select Part 3 passages on refusal of unsafe work and first aid, and Part 4 passages on working alone and ergonomics. Hold out ergonomics passages and their matching guidance during ontology development.
2. Run a discovery pass with OpenAI on the development passages. Request structured candidate concepts and relationships with evidence excerpts and source identifiers. Save this output as review material. Review it against the source and use the recurring, evidenced concepts to define the first OWL vocabulary.
3. Re-run extraction with the OWL vocabulary in the prompt. Use Semantica's schema validator for allowed types and relationships. Validate excerpt membership, source type, modality, and recorded qualifications before promotion. Keep rejected and ambiguous candidates with a reason. Resolve cross-references only where the target is known and preserve references to provisions outside the sample.
4. Verify the vocabulary and extraction on the held-out passages. Review 20–30 candidate facts across the two source types, including conditions, exceptions, and repeated regulatory quotations. Require each accepted fact to resolve to its source excerpt. Report acceptance, rejection, and schema gaps. Include fixtures for wrong actor, omitted exception, invented excerpt, and a guideline incorrectly promoted to an obligation.
5. Use the reviewed ontology and validated output as inputs to Stage 2 snapshot generation. Keep exploratory outputs in a separate local working directory until a complete run is ready to publish.

## Run a bounded HTML crawl

For the OHS sample, pass `--seed` once per regulation or guideline URL. Seeded runs fetch only the supplied pages and check robots rules before fetching. To generate a bounded discovery review file from the four-page output:

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.ohs_discovery --documents .venv/ohs-sample/documents.jsonl --output .venv/ohs-sample/discovery.jsonl --model gpt-4.1-mini --limit 4
```

Discovery reads the local OpenAI key, submits selected development chunks only, and labels exact matches as needing review. Use a new output filename for each run. The draft vocabulary is in `semantica_ke/ohs_vocabulary.ttl`.

Pass `--ontology semantica_ke/ohs_vocabulary.ttl` to enable constrained extraction. Use repeated `--section` arguments to select provisions. Add `--holdout` for ergonomics evaluation against the same ontology. The output records exact excerpt checks, schema violations, and authority checks. A quoted regulation must resolve to the originating provision in the selected corpus split. Records that pass these checks still require review for actor attribution and omitted qualifications.

The first constrained runs used development sections 3.16 and 4.21 and ergonomics sections 4.47 and 4.48. Once results from those ergonomics sections inform a prompt change, treat the rerun as a regression check. Use fresh ergonomics passages for the next independent evaluation.

Re-crawl the seed pages before running quote-aware validation. The crawler records `source_role` and `origin_section` on labeled quote chunks. Extraction retains the model's proposed label for review and uses the HTML-derived label for validation. The quote-aware run uses 3.16 and 4.21 for development and 4.49 and 4.50 for the fresh ergonomics sample.

```powershell
rtk proxy .\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.lock
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.ingestion --limit 10 --output .venv/worksafebc-sample
```

The output directory receives `documents.jsonl` and `crawl-ledger.jsonl`. The limit counts page fetch attempts. Sitemap discovery continues so the ledger can record eligible pages deferred by the limit. For this adapter, English pages are discovered under `/en`. All ASHX URLs are excluded before fetching.

## Build and publish the reviewed OHS snapshot

See [Pipeline run files](pipeline-run-files.md) for the published layout, file schemas, and provenance joins.

Create a review JSON with a reviewer label, SHA-256 checksums of the candidate JSONL files, and one reasoned decision per `needs_review` row keyed by filename and one-based line number. The publisher rechecks approved facts against the saved corpus and ontology. The first report contains the review decisions, approved facts, candidate files, and counts. This is the pilot report format.

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.snapshot --source .venv/ohs-quote-aware --review .venv/ohs-quote-aware/review.json --embedding-cache .venv/embedding-cache
```

The snapshot uses local BGE small embeddings, Semantica ContextGraph, and FAISS. It includes normalized development and ergonomics chunks for retrieval, with graph edges limited to approved facts. The command verifies graph and index reload before publication. Use `--root` to run against an isolated directory when testing archival.

## Run the local context API

See the [Context API reference](context-api.md) for endpoint schemas, examples, and configuration.

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m uvicorn semantica_ke.context_api:app --host 127.0.0.1 --port 8000
```

`GET /health` returns readiness and the loaded snapshot ID. `POST /v1/context` accepts a JSON object containing `prompt`, optional `mode`, and optional `top_k`. For example:

```json
{"prompt":"What does section 4.21 say about working alone?","mode":"keyword","top_k":3}
```

The response contains the original prompt with cited excerpts appended, the selected mode, the snapshot ID, and structured evidence. Graph paths identify the predicate and traversal direction for each hop. `auto` sends the prompt to OpenAI and falls back to hybrid on routing failure. Set `OPENAI_ROUTER_MODEL` to override the default `gpt-4.1-mini`. Explicit modes run locally. Set `SEMANTICA_KB_ROOT` to serve a different published run root. Restart the server after publishing a new snapshot.

## Run the terminal demo and pilot evaluation

With the local API running:

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.demo --mode keyword "What written procedure does OHS Regulation section 4.21 require for working alone?"
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.evaluate --cases tests/fixtures/ohs-pilot-evaluation.json --output .venv/ohs-stage4/pilot.json
```

Omit the question to start an interactive session. The demo uses `OPENAI_API_KEY` and defaults to `gpt-4.1-mini`. Set `OPENAI_DEMO_MODEL` or pass `--model` to override it. The demo sends the augmented prompt to OpenAI and resolves returned citation numbers against the context API's evidence. It reports insufficient evidence when the API returns no excerpts or the model returns no valid citations.

Add `--compare` to show a second answer for each question. The demo prints the grounded response first, then sends the original question directly to the same OpenAI model and prints the reply under **Without retrieved context**.

Use `--format html` with a single question to write a self-contained report to stdout. Text is the default and supports interactive sessions. The HTML report also supports `--compare`.

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.demo --format html --compare "What does WorkSafeBC require for working alone?" > answer.html
```

The six-question pilot set covers lookup, paraphrase, a comparison requiring two passages, and a question outside the corpus. It matches expected provisions and excerpt phrases against five retrieved chunks. It reports per-case misses, latency, routing, and graph hops. The outside-corpus case is excluded from recall and is tracked separately. This pilot uses the current four-page snapshot. Stage 4 acceptance requires the larger reviewed corpus and evaluation set in the stage table.

### Four-page pilot results

The run used snapshot `83ba8258a02c` and five answerable questions for recall. Latency is the mean client-observed time for all six requests per mode, including the router call in auto mode. It excludes answer generation.

| Mode | Mean evidence recall@5 | Mean latency |
|---|---:|---:|
| Keyword | 0.70 | 6.3 ms |
| Semantic | 0.70 | 23.8 ms |
| Graph | 0.40 | 3.7 ms |
| Hybrid | 0.80 | 25.4 ms |
| Auto | 0.90 | 1,263 ms |

Auto chose keyword five times and semantic once, for the unsafe-work paraphrase. Keyword missed that paraphrase when forced. Semantic and hybrid missed the ergonomics control passage. Graph retrieved both passages for the employer-duty comparison but missed the working-alone lookup, the unsafe-work paraphrase, and the ergonomics control question. Keyword, semantic, hybrid, and auto returned excerpts for the outside-corpus question.

## Later releases

- **Temporal retrieval.** Add effective and superseded dates with source provenance and an optional as-of query. Test historical, current, and unknown-date cases. Record fetch time separately.
- **Incremental maintenance.** Detect new, changed, and removed sources, reuse unchanged extraction and embeddings, and reconcile affected graph evidence. Compare incremental output against a clean rebuild of the same input.
- **Feedback and learning.** Capture evidence judgments against the prompt, retrieval mode, and snapshot. Use reviewed feedback to tune ranking and routing and verify changes on held-out questions before promotion.
- **Additional file formats.** Add PDF, Markdown, DOCX, and text adapters to the shared ingestion interface. Test each format separately and keep the WorkSafeBC web corpus exclusions in place.
