# Pipeline run files

The pipeline publishes a complete run to `D:\wsbc-website-kb\last-pipeline-run`. The next successful publication moves that run to `previous-pipeline-runs\pipeline-run-YYYYMMDD-HHMM` under the same root. A numeric suffix protects archives with the same timestamp. Each run keeps the same three directories. The input and report make the run auditable, and the knowledge base contains the files needed for retrieval.

JSON and JSONL files use UTF-8. JSONL contains one JSON object per line. Schemas below describe the current OHS pilot. Optional fields can be absent or null as indicated, and Semantica can add fields to its serialized graph or vector files.

## Input corpus

| File | Format | Role and contents |
|---|---|---|
| `input/documents.jsonl` | JSONL | One normalized document per fetched page. Preserves the text used for extraction and embedding. The crawler saves parsed text and links. The original HTML response is not stored. |
| `input/crawl-ledger.jsonl` | JSONL | One outcome per processed crawl entry. Records the fetched or discovered URL, exclusions, deferred requests, and failures. |

**Document record.** `document_id` is a hash of the canonical `url`. The remaining fields are `title`, `fetched_at` (ISO 8601 UTC), `content_hash` (SHA-256 of the normalized title and chunks), `chunks` (array of chunk objects), and `links` (array of resolved URL strings).

**Chunk object.** `chunk_id` is a hash derived from the document ID, chunk position, heading, text, and source annotations. `heading` preserves the source section heading, and `text` contains normalized whitespace. `source_role` is `guidance`, `quoted_regulation`, or null at ingestion. `origin_section` is the cited regulation section number for a recognized guideline quotation, otherwise null.

**Crawl record.** `url` and `status` are strings. Status is `included`, `duplicate`, `discovered` (sitemap), `excluded`, `deferred`, or `failed`. Successful outcomes include `final_url`. Exclusions, deferrals, and failures include a `reason`.

## Knowledge base

| File | Format | Role and schema |
|---|---|---|
| `knowledge-base/manifest.json` | JSON object | Snapshot identity and integrity. Fields are `snapshot_id`, `created_at` (ISO 8601 UTC), `ontology_version`, `embedding_model`, `embedding_dimension` (integer), and `checksums` (relative artifact path to SHA-256). Checksums cover the knowledge-base artifacts. The manifest itself, input, and report are outside that checksum map. |
| `knowledge-base/chunks.json` | JSON array | The source chunks selected for indexing. Each entry adds `url`, `section`, and `source_type` (`regulation` or `guideline`) to the input chunk schema. Some chunks have no approved fact and still support text retrieval. |
| `knowledge-base/ontology.ttl` | RDF Turtle | Copy of the OWL vocabulary used for extraction and validation. Declares the ontology version, classes such as `Statement` and `WorkplaceRole`, and object properties with domain and range constraints. Individual reviewed statements live in the graph. |
| `knowledge-base/graph.json` | JSON object | Semantica ContextGraph serialization of approved facts. Top-level fields include `nodes`, `edges`, and `statistics`. |
| `knowledge-base/vectors/index.bin` | FAISS binary | Native similarity index containing one embedding per indexed chunk. Load it with the Semantica snapshot loader and use the embedding model recorded in the manifest for queries. |
| `knowledge-base/vectors/index.bin.meta.json` | JSON object | FAISS sidecar. `vector_ids` is an ordered array mapping FAISS result positions to vector IDs. `metadata` maps IDs to chunk metadata. `dimension`, `index_type`, and `next_id` describe the saved index. |
| `knowledge-base/vectors/store_data.json` | JSON object | Semantica VectorStore state. `vectors` maps IDs to numeric arrays, `metadata` maps IDs to chunk metadata, and `config`, `backend`, `dimension`, and `next_id` allow the store to reload. |

**Graph records.** Nodes have `id`, `type`, `content`, `properties`, and `metadata`. Edges have `id`, `familyId`, `source` and `target` node IDs, `type` (ontology predicate), `weight`, and `metadata`. Statistics include node and edge counts. Statement nodes and edges carry provenance including `chunk_id`, `url`, `section`, `source_role`, `origin_section`, `evidence`, `modality`, `conditions`, and `exceptions`.

**Retrieval joins.** Vector metadata carries the indexed chunk fields plus `statement_ids`, an array of graph node IDs. Join a vector hit to the saved text by `chunk_id` and to reviewed facts by `statement_ids`. An empty array means the text is indexed without a linked approved statement. Graph provenance points back to the supporting chunk. For a quoted regulation, `origin_section` identifies the originating provision while `url` identifies the page from which the excerpt was extracted.

## Pipeline run report

| File | Format | Role and schema |
|---|---|---|
| `pipeline-run-report/development.jsonl` and `holdout.jsonl` | JSONL | Copies of the development and held-out extraction outputs for the OHS pilot. The names come from the review file and may differ between runs. Contains candidates that passed automated checks and candidates that were rejected. |
| `pipeline-run-report/review.json` | JSON object | Explicit adjudication. `reviewer` is a label, `source_checksums` maps candidate filenames to SHA-256 hashes, and `decisions` maps `filename:line` (one-based) to an object containing `status` (`approved` or `rejected`) and a text `reason`. Each candidate marked `needs_review` requires exactly one decision. |
| `pipeline-run-report/approved-facts.json` | JSON array | Candidates approved during review and revalidated during snapshot build. Uses the candidate record schema with `status: "approved"`, plus a `review_key` linking to the review decision and the original candidate line. |
| `pipeline-run-report/summary.json` | JSON object | Pilot run totals. Integer fields are `approved`, `rejected_in_review`, `indexed_chunks`, and `documents`. `reviewer` identifies who adjudicated the candidates. The review rejection count excludes automated extraction rejections, which remain in the candidate files. |

**Candidate record.** Each row carries `chunk_id`, `url`, `section`, `source_type`, nullable `source_role` and `origin_section`, `status` (`needs_review` or `rejected`), nullable `reason`, and the original model output in `candidate`. A constrained candidate contains an exact `evidence` excerpt, `modality`, `conditions` and `exceptions` arrays, and `relations`. Each relation has `subject_type`, `subject`, `predicate`, `object_type`, and `object`. The model may also supply descriptive fields such as `actor`, `action`, and `proposed_concepts`. Rejected rows can contain incomplete output. When HTML identifies a quote or guidance, the outer authority fields reflect that classification and can differ from the model's fields inside `candidate`.

## Publication and verification

Keep all artifacts from a snapshot together. The loader verifies the manifest checksums before opening the graph and FAISS store. The report lets a reviewer trace a graph statement to its approved fact, original candidate line, source chunk, and review reason. The root-level `.publication.lock` coordinates publication and snapshot loading. It is outside the run directories and is never archived with them.

See the [implementation plan](implementation-plan.md) for the build and publish command.
