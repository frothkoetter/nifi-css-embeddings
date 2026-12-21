# nifi-css-embeddings

Drop-in Apache NiFi Python processor that embeds text and writes it to Cloudera Semantic Search (OpenSearch).

The write path follows [PutOpenSearchVector](https://github.com/apache/nifi/blob/7f29dc5b608b1b4f19866f4a63387d30878742d2/nifi-python-extensions/nifi-text-embeddings-module/src/main/python/vectorstores/PutOpenSearchVector.py) at commit `7f29dc5b608b1b4f19866f4a63387d30878742d2`: same HTTP host, index name, username, and password. Embeddings are created with OpenAI or Azure OpenAI. The API key is a sensitive processor property and is not stored in this repository.

`PutCssVector.py` is one file and does not import other local modules, so Cloudera DataFlow can load it by itself. Keep `requirements.txt` in the same directory. Copy both into NiFi's Python extensions directory (for example `$NIFI_HOME/python/extensions/PutCssVector`) and refresh the processor list. Requires NiFi 2 Python (3.10 or 3.11).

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
| API Version | `2024-12-01-preview` | Azure `api_version` |
| HTTP Host | `http://localhost:9200` | CSS / OpenSearch URL |
| Username | | OpenSearch basic auth |
| Password | | Sensitive. OpenSearch basic auth |
| Index Name | | OpenSearch index |
| Document ID Field Name | | Metadata field used as the document id |
| Vector Field Name | `vector_field` | `knn_vector` field |
| Embedding Size | `768` | knn_vector dimension when the index is created |
| Text Field Name | `text` | Field that stores the text |
| New Index Strategy | `Default index mapping` | `Custom index mapping` exposes the knn settings below |
| Engine | `nmslib (Non-Metric Space Library)` | Custom mapping. CSS often needs `lucene` |
| NMSLIB Space Type | `L2 (Euclidean distance)` | Custom mapping and nmslib |
| FAISS Space Type | `L2 (Euclidean distance)` | Custom mapping and faiss |
| Lucene Space Type | `L2 (Euclidean distance)` | Custom mapping and lucene |
| EF Search | `512` | Custom mapping |
| EF Construction | `512` | Custom mapping |
| M | `16` | Custom mapping. Integer from 2 to 100 |

Point **HTTP Host** at the Cloudera Semantic Search OpenSearch endpoint and set **Username** and **Password** when that endpoint requires basic auth. Existing indexes are updated in place. A missing index is created. If creation fails because `nmslib` is not available, set **New Index Strategy** to `Custom index mapping` and **Engine** to `lucene`.

## Tests

```bash
python3 -m pytest
```

The tests stub NiFi and OpenSearch. They do not call OpenAI or Azure.
