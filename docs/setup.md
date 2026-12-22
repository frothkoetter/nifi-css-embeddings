# Triton RAG setup

The flow definition is [flows/triton-rag.json](../flows/triton-rag.json). Import that process group, then set the parameter context `nato_rag`. Sensitive values are parameter references, not literals stored in the flow:

| Parameter | Used for |
| --- | --- |
| `Knox Token` | PutCssVector **Knox Token** |
| `API Key` | PutCssVector **API Key** |
| `Kerberos Password` | `KerberosPasswordUserService` |
| `AWS Access Key ID` | `AWSCredentialsProviderControllerService` |
| `AWS Secret Access Key` | `AWSCredentialsProviderControllerService` |
| `nato.rag.opensearch.password` | OpenSearch basic auth, unused when Knox Token is set |
| `nato.rag.openai.api.key` | OpenAI key parameter |
| `nato.rag.embedding.huggingface.api.key` | Hugging Face embeddings key parameter |

`Kerberos Principal` is already `frothkoetter`.

## S3 buckets

The flow uses one bucket, `goes-se-sandbox`, and two prefixes.

| Role | Bucket | Prefix |
| --- | --- | --- |
| Manifest | `goes-se-sandbox` | `data/user/frothkoetter/rag/manifest/` |
| Raw PDFs | `goes-se-sandbox` | `data/user/frothkoetter/rag/raw/` |

`nato.rag.manifest.s3.prefix` is `s3a://goes-se-sandbox/data/user/frothkoetter/rag/manifest/`. `FetchRepoFile` reads extra files from that prefix plus `${fetch.repo_path}`.

`nato.rag.raw.s3.prefix` is `s3a://goes-se-sandbox/data/user/frothkoetter/rag/raw/`. `FetchStagedPdf` reads from that prefix. `ArchiveRawPdf` writes into the same place: storage location `s3a://goes-se-sandbox`, directory `/data/user/frothkoetter/rag/raw/`.

## Manifest upload

`FetchCDPObjectStore` reads the manifest from bucket `goes-se-sandbox` with object key `/data/user/frothkoetter/rag/manifest/sources.manifest.json`.

Upload the manifest to:

```text
s3a://goes-se-sandbox/data/user/frothkoetter/rag/manifest/sources.manifest.json
```

The filename in the flow is `sources.manifest.json`.

## OpenSearch index

Create `triton-nato-embeddings` on the Knox token gateway before running `PutCssVector`. The index has one shard, one replica, and `index.knn` enabled. `text` is a text field. `embedding` is a `knn_vector` of dimension 768, using HNSW, `cosinesimil`, and the Lucene engine.

The flow's PutCssVector **Vector Field Name** is `vector_field` and **Text Field Name** is `text`. Set **Vector Field Name** to `embedding` so indexed documents use the field created below. **HTTP Host** is `https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/` and **Index Name** is `triton-nato-embeddings`.

```bash
curl -sS --max-time 30 \
  -H "Authorization: Bearer ${CSS_TOKEN}" \
  -H "Content-Type: application/json" \
  -X PUT \
  "https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/triton-nato-embeddings" \
  -d '{
    "settings": {
      "index": {
        "knn": true,
        "number_of_shards": 1,
        "number_of_replicas": 1
      }
    },
    "mappings": {
      "properties": {
        "text": {"type": "text"},
        "embedding": {
          "type": "knn_vector",
          "dimension": 768,
          "method": {
            "name": "hnsw",
            "space_type": "cosinesimil",
            "engine": "lucene"
          }
        }
      }
    }
  }'
```

`CSS_TOKEN` is the Knox JWT. Do not commit it.
