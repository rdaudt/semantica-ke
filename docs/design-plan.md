# WorkSafeBC context layer design plan

## Goal and architecture

Client agents send a prompt to a localhost FastAPI service and receive the original prompt augmented with cited WorkSafeBC evidence. A Python CLI builds a versioned knowledge base snapshot on disk. The API loads it into memory at startup and serves read-only requests. A terminal chatbot calls the API and sends the augmented prompt to OpenAI to generate a cited answer.

OpenAI also handles extraction and automatic retrieval routing. Credentials come from the environment, and model IDs are configurable by role. Embeddings, storage, indexes, and retrieval run locally. Reuse the pinned Semantica HTML parser where it preserves page structure, OWL schema import and validation, ContextGraph, and FAISS VectorStore. The application owns site-specific cleanup, extraction instructions, explicit vector-to-graph seeding, and rank fusion.

## Corpus and snapshots

- Discover crawlable English public HTML on `worksafebc.com` and `www.worksafebc.com` through robots-permitted sitemaps and links. Canonicalize and deduplicate URLs, recheck redirect targets, and log inclusion, exclusion, and failure reasons. Exclude PDFs and their ASHX wrappers. Check content type and PDF signatures where extensions are inconclusive.
- Preserve the canonical URL, title, headings, fetch time, content hash, and stable document and chunk IDs. Use a shared normalized document interface for future PDF, Markdown, DOCX, and text adapters.
- Version a WorkSafeBC OWL ontology for actors, obligations, hazards, controls, and procedures. Supply allowed classes, predicates, and endpoint types to the extraction model. Require structured facts and exact source excerpts, then validate with Semantica's schema validator. Quarantine invalid or unverifiable facts and keep ambiguous identities separate.
- Publish the latest validated run under `D:\wsbc-website-kb\last-pipeline-run`. Save the input corpus in `input`, the normalized documents and chunks, graph, FAISS index, and manifest in `knowledge-base`, and the run report in `pipeline-run-report`. The manifest records the ontology version, embedding model and dimension, and artifact checksums. The report format is pending definition.
- On successful publication, archive the previous completed run with the same three subfolders under `D:\wsbc-website-kb\previous-pipeline-runs\pipeline-run-YYYYMMDD-HHMM`. Preserve existing archives if timestamps collide. A failed or interrupted build leaves the previous published run available.
- The API loads retrieval artifacts from `last-pipeline-run\knowledge-base` on startup and builds the keyword index from the saved chunks. Restart the service to activate a newly published run.

## Initial OHS ontology

Develop the first ontology from English HTML in WorkSafeBC's OHS Regulation Parts 3 and 4 and the matching OHS Guidelines. Preserve source type, provision or guideline identifier, canonical URL, heading, and exact excerpt. Separate explicitly labeled regulatory blockquotes from the surrounding guideline text. Record the originating provision number from the quote introduction and verify that the excerpt appears in the originating provision before promoting it. Treat surrounding guideline text as guidance.

Start with candidate concepts for workplace roles, obligations, rights, hazards, controls, procedures, and source provisions. Represent a rule as a node so its actor, action, conditions, exceptions, and evidence stay together. Review candidate concepts against the source before adding them to the versioned OWL vocabulary. Explicitly preserve conditional and negative statements. Quarantine claims whose evidence, source authority, or required qualifications cannot be verified.

Keep numbered regulation provisions together when chunking. The first-aid and working-alone sample showed that an exact excerpt can still omit the rest of a subsection. Record deadlines, check intervals, and triggering events on the statement, and distinguish a responsible workplace role from the procedure or document it must produce. Resolve quoted requirements to the originating provision and retain both source locations when available.

## Retrieval and API


- `POST /v1/context` accepts `prompt`, optional `mode` (`auto`, `keyword`, `semantic`, `graph`, or `hybrid`), and optional `top_k` (default 5, maximum 20). The default mode is `auto`. The response contains `augmented_prompt`, `mode_used`, `snapshot_id`, and `evidence`. Evidence includes source URL, title, excerpt, chunk ID, and a typed graph path when applicable. `GET /health` reports snapshot readiness.
- Use in-memory BM25 for keyword search, FAISS for semantic search, and typed traversal from explicit entity matches for graph mode. Hybrid uses reciprocal rank fusion across keyword and semantic results, then expands from linked top hits up to three hops. Deduplicate by chunk ID and preserve source evidence behind graph edges.
- Explicit modes bypass the router. In auto mode, the model selects one retrieval mode from the prompt alone. Fall back to hybrid on timeout, invalid output, or provider failure and record the fallback.
- Preserve the original prompt verbatim, append bounded and labeled excerpts as untrusted evidence, and return an empty evidence list when no results qualify. The demo generates cited answers or reports insufficient evidence.
