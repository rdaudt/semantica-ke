# Semantica KE

Semantica KE is a proof of concept for answering occupational health and safety (OHS) questions with evidence from WorkSafeBC regulations and guidelines. It builds a versioned knowledge base from WorkSafeBC HTML pages and serves relevant excerpts through a local API. The terminal client uses those excerpts to generate answers with citations and can show how the same model answers without retrieved context.

The documented pilot covers four pages from Parts 3 and 4 of the OHS Regulation and their accompanying guidelines. The coverage of a running instance depends on its published snapshot.

## Technology stack

| Component | Technology |
| --- | --- |
| Runtime and API | Python 3.12, FastAPI, Uvicorn |
| Web ingestion | Requests and Beautiful Soup |
| Ontology and graph | OWL vocabulary in Turtle, RDFLib, Semantica ContextGraph |
| Retrieval | BM25 keyword search, local BGE Small English embeddings, FAISS vector search, and graph traversal |
| Model calls | OpenAI Chat Completions for candidate fact extraction, automatic routing, and terminal answers |

## Installation

Run these commands in PowerShell from the repository root. Install Python 3.12 with the Windows Python launcher, Git, and RTK first. The dependency lockfile targets Windows and Python 3.12 and pins Semantica to a Git commit.

```powershell
rtk proxy py -3.12 -m venv .venv
rtk proxy .\.venv\Scripts\python.exe -m pip install -r requirements-win-py312.lock
rtk proxy .\.venv\Scripts\python.exe -m pip check
```

## Configure and start the API

Set `OPENAI_API_KEY` in your environment or in a local `.env` file for terminal answer generation, automatic routing, and fact extraction. The model defaults to `gpt-4.1-mini` for routing and terminal answers. Set `OPENAI_ROUTER_MODEL` and `OPENAI_DEMO_MODEL` to override those defaults.

The service needs a published knowledge base under `D:\wsbc-website-kb\last-pipeline-run\knowledge-base`. Set `SEMANTICA_KB_ROOT` to the run store root if you use a different location. To build a snapshot, follow the [ingestion, extraction, and publication workflow](docs/implementation-plan.md#run-a-bounded-html-crawl).

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m uvicorn semantica_ke.context_api:app --host 127.0.0.1 --port 8000
```

`GET /health` reports readiness and the loaded snapshot ID. `POST /v1/context` accepts a prompt, retrieval mode, and result limit. It returns the retrieved excerpts and an augmented prompt. See the [Context API reference](docs/context-api.md) for request examples, response fields, and configuration.

## Run the browser demo

Start the Context API and the browser companion in separate PowerShell windows
from the project root. Both use the same `SEMANTICA_KB_ROOT` and the existing
`OPENAI_API_KEY` configuration.

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m uvicorn semantica_ke.context_api:app --host 127.0.0.1 --port 8000
```

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m uvicorn semantica_ke.web_demo:app --host 127.0.0.1 --port 8001
```

Open [the local demo](http://127.0.0.1:8001). If the Context API runs on a
different port, set `SEMANTICA_CONTEXT_URL` before starting the companion.
Restart both services after publishing a new snapshot.

- **Graph, top-k 5:** “What does the employer need to do when workers work alone?”
- **Hybrid, top-k 20:** “In addition to checks at regular intervals, a check at the end of the work shift must be done.”

Click a citation to open its supporting excerpts, or search the graph for
“employer” or “G4.21”. Evidence paths reflect the paths returned with the
ranked excerpts. When a path cannot be uniquely placed on the graph, its
steps remain available in the evidence card.

The browser bundles Cytoscape.js 3.33.1 under its included MIT license.

## Use the terminal client

With the API running, ask a question from a second PowerShell session in the repository root.

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.demo "What does OHS Regulation section 4.21 say about working alone?"
```

Omit the question for interactive text mode. The client prints the answer, source citations, and retrieval mode. The options work with single questions unless noted otherwise.

| Option | Behavior |
| --- | --- |
| `--mode {auto,keyword,semantic,graph,hybrid}` | Defaults to `auto`. The router selects a mode and falls back to hybrid on failure. An explicit mode bypasses routing. |
| `--top-k N` | Limits retrieval to 1–20 evidence chunks. Defaults to 5. |
| `--compare` | Prints the grounded answer first, then asks the same model the original question directly. |
| `--format {text,html}` | Defaults to text. HTML requires a single question and writes a self-contained report to stdout. |
| `--url URL` | Sets the Context API base URL. Defaults to `http://127.0.0.1:8000`. |
| `--model MODEL` | Overrides the terminal client's OpenAI model. |

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.demo --format html --compare "What does WorkSafeBC require for working alone?" > answer.html
```

Open `answer.html` in a browser to view the two answers and clickable sources.

## Run tests and evaluate retrieval

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m unittest discover -s tests
```

With the Context API running, use the pilot fixture to compare evidence recall, latency, and routing decisions across retrieval modes.

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m semantica_ke.evaluate --cases tests/fixtures/ohs-pilot-evaluation.json --output .venv/pilot.json
```

## Project documentation

- [Design plan](docs/design-plan.md) describes the architecture and scope.
- [Implementation plan](docs/implementation-plan.md) covers the pipeline and pilot results.
- [Pipeline run files](docs/pipeline-run-files.md) describes the published snapshot, review inputs, and source provenance.
