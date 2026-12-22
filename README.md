# nifi-css-embeddings

Drop-in Apache NiFi Python processor that embeds text and writes it to Cloudera Semantic Search (OpenSearch).

The write path follows [PutOpenSearchVector](https://github.com/apache/nifi/blob/7f29dc5b608b1b4f19866f4a63387d30878742d2/nifi-python-extensions/nifi-text-embeddings-module/src/main/python/vectorstores/PutOpenSearchVector.py) at commit `7f29dc5b608b1b4f19866f4a63387d30878742d2`: same HTTP host, index name, username, and password. Embeddings are created with OpenAI or Azure OpenAI. The API key is a sensitive processor property and is not stored in this repository.

`PutCssVector.py` is one file and does not import other local modules, so Cloudera DataFlow can load it by itself. Keep `requirements.txt` in the same directory. Copy both into NiFi's Python extensions directory (for example `$NIFI_HOME/python/extensions/PutCssVector`) and refresh the processor list. Requires NiFi 2 Python (3.10 or 3.11).

The Triton RAG flow is [flows/triton-rag.json](flows/triton-rag.json). Bucket paths, the manifest object, and the OpenSearch index are in [docs/setup.md](docs/setup.md). `python3 scripts/ingest_like_nifi.py` lists those `rag/raw` PDFs and writes one Azure embedding and one Knox bulk request per fragment, using `AZURE_OPENAI_API_KEY`, `CSS_TOKEN`, `AWS_ACCESS_KEY_ID`, and `AWS_SECRET_ACCESS_KEY` from the environment.

## FlowFile format

JSON Lines. Each line is one document:

```json
{"text": "quarterly revenue grew", "metadata": {"id": "doc-1", "source": "notes"}}
```

`text` is a string. `metadata` is an object. Null metadata values are dropped. Set **Document ID Field Name** to a metadata field (here, `id`) to reuse that value as the OpenSearch document id. If it is empty, the id is the FlowFile filename plus the line number.

## Azure vs OpenAI

Set **Embeddings Provider** to `azureopenai` or `openai`.

**azureopenai** uses `AzureOpenAI` and `AzureKeyCredential`. The key is the **API Key** property. The embeddings request uses **Deployment** as the model name.

| Property | Default |
| --- | --- |
| Azure OpenAI Endpoint | none; example `https://cemea-demo.openai.azure.com/` |
| Deployment | `cemea-hol-text-embedding-3-large` |
| API Version | `2024-12-01-preview` |

**openai** uses the public OpenAI embeddings API (`OpenAI`) and **Model**.

| Property | Default |
| --- | --- |
| Model | `text-embedding-3-large` |

**API Key** is required for both providers. It is sensitive. Do not put it in a flow definition that you commit.

## Properties

| Property | Default | Notes |
| --- | --- | --- |
| Embeddings Provider | `azureopenai` | `openai` or `azureopenai` |
| API Key | | Sensitive. OpenAI or Azure OpenAI key |
| Model | `text-embedding-3-large` | Used when provider is `openai` |
| Azure OpenAI Endpoint | | Used when provider is `azureopenai` |
| Deployment | `cemea-hol-text-embedding-3-large` | Used when provider is `azureopenai` |
| API Version | `2024-12-01-preview` | Azure `api_version`. `2023-05-15` ignores `dimensions`. `2024-02-01` still supports `dimensions` |
| HTTP Host | `http://localhost:9200` | CSS / OpenSearch URL. The path is kept. For Knox, set `https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/` |
| Username | | OpenSearch basic auth. Not sent when Knox Token is set |
| Password | | Sensitive. OpenSearch basic auth. Not sent when Knox Token is set |
| Knox Token | | Sensitive. When set, OpenSearch uses `Authorization: Bearer` and basic auth is not sent |
| Index Name | | OpenSearch index |
| Document ID Field Name | | Metadata field used as the document id |
| Vector Field Name | `vector_field` | `knn_vector` field |
| Embedding Size | `768` | Sent as `dimensions` on `embeddings.create`, and used as the knn_vector dimension |
| Text Field Name | `text` | Field that stores the text |
| New Index Strategy | `Default index mapping` | `Custom index mapping` exposes the knn settings below |
| Engine | `nmslib (Non-Metric Space Library)` | Custom mapping. CSS often needs `lucene` |
| NMSLIB Space Type | `L2 (Euclidean distance)` | Custom mapping and nmslib |
| FAISS Space Type | `L2 (Euclidean distance)` | Custom mapping and faiss |
| Lucene Space Type | `L2 (Euclidean distance)` | Custom mapping and lucene |
| EF Search | `512` | Custom mapping |
| EF Construction | `512` | Custom mapping |
| M | `16` | Custom mapping. Integer from 2 to 100 |

Point **HTTP Host** at the Cloudera Semantic Search OpenSearch endpoint. Port 9200 on the CSS master is VPC-only. Basic auth on `cdp-proxy-api` returns 401. From a Mac or NiFi, set **HTTP Host** to `https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/` and set **Knox Token** to the Knox JWT. The processor passes that URL through, including the path, and sends `Authorization: Bearer`. Username and Password are not sent when Knox Token is set. Bulk writes are bytes ending with a newline, with `Content-Length` and `Content-Type: application/x-ndjson`. Knox drops the trailing newline from an `application/json` body, and it cannot retry a chunked one-shot stream. Leave Knox Token empty and set Username and Password only for a basic-auth endpoint. Existing indexes are updated in place. A missing index is created. If creation fails because `nmslib` is not available, set **New Index Strategy** to `Custom index mapping` and **Engine** to `lucene`.

## Tests

```bash
python3 -m pytest
```

The tests stub NiFi and OpenSearch. They do not call OpenAI or Azure.

## Local checks

Scripts in `scripts/` read secrets from the environment. They take no secret arguments and do not store tokens or keys in the repo.

| Variable | Default |
| --- | --- |
| `USERNAME` | none. Basic auth |
| `PASSWORD` | none. Basic auth |
| `CSS_TOKEN` | none. Knox bearer token. Not stored in the repo |
| `CSS_URL` | basic auth: `https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-api/opensearch/`. With `CSS_TOKEN`, this is used only when it contains `cdp-proxy-token`. Otherwise the token default is `https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/` |
| `CSS_HOST` | none. Optional hostname only. Used only when `CSS_URL` is unset, as `https://${CSS_HOST}:9200/` |
| `AZURE_OPENAI_ENDPOINT` | `https://cemea-demo.openai.azure.com/` |
| `AZURE_OPENAI_API_KEY` | none |
| `AZURE_OPENAI_DEPLOYMENT` | `cemea-hol-text-embedding-3-large` |
| `AZURE_OPENAI_API_VERSION` | `2024-12-01-preview` |
| `CSS_INDEX` | `css-embed-test` |

`AZURE_OPENAI_API_VERSION` applies to `scripts/test-azure-embeddings.sh` and `scripts/test-embed-and-index.sh`. The processor property **API Version** defaults to `2024-12-01-preview`. Azure API version `2023-05-15` ignores `dimensions` and returns the model's full vector, 3072 for `text-embedding-3-large`. `2024-02-01` still supports `dimensions`.

From the repository root. Use double quotes so the shell expands the variables:

```bash
export USERNAME="your-user"
export PASSWORD="your-password"
export CSS_TOKEN="your-token"
export AZURE_OPENAI_API_KEY="your-key"
./scripts/test-css-token.sh
./scripts/test-css.sh
./scripts/test-azure-embeddings.sh
./scripts/test-embed-and-index.sh
./scripts/test-all.sh
./scripts/test-nifi-processor.sh
```

Port 9200 on the CSS master is VPC-only, so a direct `:9200` request from a Mac times out. Basic auth to `cdp-proxy-api` returns 401. The working Knox path is the token API: `https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/`.

`test-css-token.sh` reads `CSS_TOKEN` from the environment, trims whitespace and wrapping quotes, and prints `url_source=CSS_URL` or `url_source=default`. An exported `CSS_URL` is used only when it contains `cdp-proxy-token`. Any other `CSS_URL`, including `cdp-proxy-api`, is ignored. The default is `https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/`. It calls that URL with `curl -sS --max-time 20 -H "Authorization: Bearer [REDACTED]"`. It prints `token_set`, `token_len`, the URL with the token removed, and `WWW-Authenticate`. A 401 retries once with the documented form `curl -sS --max-time 20 -u "Token:[REDACTED]"`. The script does not put the token in the query string. A 401 prints `the token was rejected`. The token is not printed.

`test-css.sh` still uses basic auth. It defaults `CSS_URL` to `https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-api/opensearch/`. It runs `curl -vk --max-time 20 -u "${USERNAME}:${PASSWORD}" "${CSS_URL}"` and `"${CSS_URL}_cat/indices?v"`, with one slash before `_cat`. It prints `reachable+auth`, `401`, or `timeout`, and exits non-zero on failure. Set `CSS_HOST` only for the private VPC path; the script then uses `"https://${CSS_HOST}:9200/"`.

`test-azure-embeddings.sh` posts one embedding for the input `ping` with `dimensions` 768 and prints the HTTP status and vector length. It exits non-zero unless the length is 768. It does not print the key or the vector.

`test-embed-and-index.sh` does that Azure call, then stores the vector in the Knox CSS index `CSS_INDEX`. It prints `url_source=CSS_URL` or `url_source=default`. When `CSS_TOKEN` is set, an exported `CSS_URL` is used only when it contains `cdp-proxy-token`; otherwise the token default above is used. It sends `Authorization: Bearer ${CSS_TOKEN}` to that URL. When `CSS_TOKEN` is unset it keeps basic auth and prints `basic auth is in use`. It creates the index with a `knn_vector` of dimension 768 when the index is missing, writes one document, reads it back, and prints the stored vector length. It exits non-zero unless the Azure length is 768 and the CSS read returns HTTP 200.

`test-all.sh` runs the CSS reachability check and `test-embed-and-index.sh`, then prints a summary.

`test-nifi-processor.sh` creates `.venv` when it is missing, installs `PutCssVector/requirements.txt` and pytest, and runs `tests/test_nifi_load.py` and `tests/test_put_css_vector.py`. It prints `pass` or `fail` and the `ProcessorDetails.version` loaded from `PutCssVector/PutCssVector.py`. It does not call Azure or CSS and does not need API keys. `python3 -m venv` needs the `python3-venv` package on Debian and Ubuntu.
