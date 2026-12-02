# WorkSafeBC Context API

The Context API retrieves evidence from the published WorkSafeBC snapshot and appends it to a caller's prompt. It returns retrieved evidence and an augmented prompt. The terminal client uses that prompt to generate an answer separately.

## Start the local service

Run from the project directory using the project virtual environment:

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m uvicorn semantica_ke.context_api:app --host 127.0.0.1 --port 8000
```

While the service is running, use [Swagger UI](http://127.0.0.1:8000/docs) to try requests or get the [OpenAPI JSON](http://127.0.0.1:8000/openapi.json). The local API accepts requests without a client token. The OpenAI key, when configured, stays on the server.

At startup the API loads and checks the published snapshot under `D:\wsbc-website-kb\last-pipeline-run\knowledge-base`. Restart the service to activate a newly published snapshot.

| Environment setting | Purpose and default |
|---|---|
| `SEMANTICA_KB_ROOT` | Run store root. Defaults to `D:\wsbc-website-kb`. |
| `SEMANTICA_EMBEDDING_CACHE` | Local model cache. Defaults to `.venv/embedding-cache`. |
| `OPENAI_API_KEY` | Server-side credential for automatic routing. Explicit modes do not need it. |
| `OPENAI_ROUTER_MODEL` | Model used by automatic routing. Defaults to `gpt-4.1-mini`. |

## GET /health

Returns HTTP 200 after the snapshot has loaded.

```json
{"status":"ready","snapshot_id":"<loaded snapshot ID>"}
```

If snapshot loading fails, application startup fails. Check the server logs and the published snapshot before retrying.

## POST /v1/context

Send a JSON object with `Content-Type: application/json`.

| Field | Type | Rules |
|---|---|---|
| `prompt` | String | Required. 1–20,000 characters and cannot consist entirely of whitespace. |
| `mode` | String | Optional. One of `auto`, `keyword`, `semantic`, `graph`, or `hybrid`. Defaults to `auto`. |
| `top_k` | Integer | Optional. Maximum number of evidence chunks to return, from 1 to 20. Defaults to 5. |

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -c "import json, requests; response = requests.post('http://127.0.0.1:8000/v1/context', json={'prompt': 'What does section 4.21 say about working alone?', 'mode': 'keyword', 'top_k': 3}, timeout=30); response.raise_for_status(); print(json.dumps(response.json(), indent=2))"
```

### Retrieval modes

| Mode | Behavior |
|---|---|
| `keyword` | BM25 text search, useful for exact terms or provision numbers. |
| `semantic` | Local query embedding and Semantica FAISS search, useful for paraphrases. |
| `graph` | Semantica traversal from matched entity labels, up to three hops. |
| `hybrid` | Combines keyword and semantic rankings and expands from linked graph statements when available. |
| `auto` | Sends the prompt to OpenAI to choose one explicit mode. Missing credentials, invalid router output, or provider failure cause a fallback to hybrid. Explicit modes bypass routing. |

### Response

| Field | Type | Meaning |
|---|---|---|
| `augmented_prompt` | String | Original prompt verbatim, followed by labeled, numbered source excerpts when evidence is available. The appended excerpts are capped at 1,600 characters each and carry an `excerpt_truncated` flag. |
| `mode_used` | String | The explicit mode that ran, including when auto routing fell back to hybrid. |
| `snapshot_id` | String | The snapshot that served the request. |
| `evidence` | Array | Ranked evidence chunks. The order matches the one-based citation numbers in the augmented prompt. |

Each evidence item includes:

- `chunk_id`, `url`, and `title` identify the source.
- `excerpt` is the full saved chunk text.
- `section` and `source_type` identify the provision or guideline. The source type is `regulation` or `guideline`.
- `source_role` and `origin_section` are nullable. The role distinguishes labeled guidance and quoted regulation where ingestion recorded it. The origin section identifies the originating provision for a marked quotation.
- `graph_path` is an array of steps with `source`, `target`, `predicate`, and `direction` (`forward` or `reverse`). The array is empty when no graph path contributed to that evidence item.

HTTP 200 can include an empty `evidence` array. In that case `augmented_prompt` equals the input prompt. Retrieved excerpts can still be insufficient to answer a question, even when the array contains items. Invalid requests return HTTP 422 with a `detail` array describing validation errors. Unexpected retrieval failures return HTTP 500.

See [Pipeline run files](pipeline-run-files.md) for the source and provenance artifacts behind the response.
