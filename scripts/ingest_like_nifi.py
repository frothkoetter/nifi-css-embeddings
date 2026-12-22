#!/usr/bin/env python3
"""Ingest rag/raw PDFs the way flows/triton-rag.json and PutCssVector 1.2.6 do.

Processor order for a PDF already stored under the raw prefix:
FetchStagedPdf, PartitionPdf (strategy fast, one partition per page),
ChunkData (Chunk By Partition, Max Characters By Chunk), SplitJson,
JoltTransformJSON, PutCssVector. Each fragment gets one Azure embeddings
call and one Knox bulk write.

The exported flow still records API Version 2024-02-01. PutCssVector 1.2.6
sends 2024-12-01-preview, and this script does too. Dimensions come from
the flow's Embedding Size property.
"""

import datetime
import hashlib
import hmac
import json
import os
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as xml_tree
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
FLOW_PATH = ROOT / "flows" / "triton-rag.json"
API_VERSION = "2024-12-01-preview"


def _normalize_secret(value):
    token = (value or "").strip()
    if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
        token = token[1:-1].strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    return token


def _processor(flow, name):
    for processor in flow["flowContents"]["processors"]:
        if processor.get("name") == name:
            return processor
    raise SystemExit(f"flow is missing processor {name}")


def _parameter(flow, name):
    for item in flow["parameterContexts"]["nato_rag"]["parameters"]:
        if item.get("name") == name:
            return item.get("value") or ""
    return ""


def _service_property(flow, name, key):
    for service in flow["flowContents"]["controllerServices"]:
        if service.get("name") == name:
            return (service.get("properties") or {}).get(key) or ""
    return ""


def load_flow(path=FLOW_PATH):
    flow = json.loads(Path(path).read_text())
    put = (_processor(flow, "PutCssVector").get("properties") or {})
    chunk = (_processor(flow, "ChunkData").get("properties") or {})
    partition = (_processor(flow, "PartitionPdf").get("properties") or {})
    raw_prefix = _parameter(flow, "nato.rag.raw.s3.prefix")
    if not raw_prefix.startswith("s3a://"):
        raise SystemExit(f"nato.rag.raw.s3.prefix is not an s3a URL: {raw_prefix}")
    without_scheme = raw_prefix[len("s3a://"):]
    bucket, _, prefix = without_scheme.partition("/")
    max_chars = int(str(chunk.get("Max Characters By Chunk", "10000")).split()[0])
    http_host = (put.get("HTTP Host") or "").rstrip("/") + "/"
    return {
        "index": put.get("Index Name") or "",
        "vector_field": put.get("Vector Field Name") or "vector_field",
        "text_field": put.get("Text Field Name") or "text",
        "dimensions": int(put.get("Embedding Size") or "768"),
        "deployment": put.get("Deployment") or "",
        "azure_endpoint": (put.get("Azure OpenAI Endpoint") or "").rstrip("/"),
        "http_host": http_host,
        "api_version": API_VERSION,
        "chunk_by": chunk.get("Chunk By") or "Partition",
        "max_chars": max_chars,
        "partition_strategy": partition.get("Strategy") or "fast",
        "bucket": bucket,
        "prefix": prefix,
        "region": (
            os.environ.get("AWS_REGION")
            or os.environ.get("AWS_DEFAULT_REGION")
            or _service_property(flow, "AWSCredentialsProviderControllerService", "Assume Role STS Region")
            or "us-west-2"
        ),
    }


def split_max_chars(text, max_chars):
    """ChunkData max size. Partitions are not merged; a long one is split."""
    if max_chars < 1:
        raise ValueError("Max Characters By Chunk must be positive")
    remaining = text.strip()
    pieces = []
    while remaining:
        if len(remaining) <= max_chars:
            pieces.append(remaining)
            break
        window = remaining[:max_chars]
        break_at = window.rfind(" ")
        if break_at < int(max_chars * 0.8):
            break_at = max_chars
        pieces.append(remaining[:break_at].strip())
        remaining = remaining[break_at:].strip()
    return [piece for piece in pieces if piece]


def fragments_for_pages(pages, max_chars):
    """PartitionPdf fast yields one partition per page. Chunk By Partition keeps them apart."""
    fragments = []
    for page_number, page_text in enumerate(pages, start=1):
        for section, text in enumerate(split_max_chars(page_text or "", max_chars), start=1):
            fragments.append({
                "text": text,
                "metadata": {
                    "partition_id": str(page_number),
                    "partition_sectionID": str(section),
                },
            })
    return fragments


def pdf_pages(data):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise SystemExit("pypdf is required to read PDFs: python3 -m pip install pypdf")
    import io
    reader = PdfReader(io.BytesIO(data))
    return [page.extract_text() or "" for page in reader.pages]


def bulk_body(index, doc_id, text_field, vector_field, text, vector, metadata):
    meta = {"index": {"_index": index, "_id": doc_id}}
    source = {text_field: text, vector_field: vector, "metadata": metadata}
    payload = (
        json.dumps(meta, ensure_ascii=False, separators=(",", ":"))
        + "\n"
        + json.dumps(source, ensure_ascii=False, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")
    if not payload.endswith(b"\n"):
        payload += b"\n"
    return payload


def _scrub(text, secrets):
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return text


def _request(url, data, headers, timeout, secrets):
    request = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        body = exc.read()
        detail = _scrub(body.decode("utf-8", "replace")[:500], secrets)
        raise SystemExit(f"http_status={exc.code} url={url.split('?')[0]} body={detail}")


def embed_one(config, text, api_key, secrets):
    url = (
        f"{config['azure_endpoint']}/openai/deployments/{quote(config['deployment'], safe='')}"
        f"/embeddings?api-version={quote(config['api_version'], safe='')}"
    )
    payload = json.dumps({"input": text, "dimensions": config["dimensions"]}).encode("utf-8")
    status, body, _headers = _request(
        url,
        payload,
        {"Content-Type": "application/json", "api-key": api_key},
        60,
        secrets,
    )
    if status != 200:
        raise SystemExit(f"embeddings http_status={status}")
    data = json.loads(body.decode("utf-8"))
    vector = (data.get("data") or [{}])[0].get("embedding")
    if not isinstance(vector, list) or len(vector) != config["dimensions"]:
        length = len(vector) if isinstance(vector, list) else 0
        raise SystemExit(f"embeddings vector_length={length} expected={config['dimensions']}")
    return vector


def bulk_one(config, doc_id, text, vector, metadata, token, secrets):
    payload = bulk_body(
        config["index"],
        doc_id,
        config["text_field"],
        config["vector_field"],
        text,
        vector,
        metadata,
    )
    url = config["http_host"] + "_bulk"
    status, body, _headers = _request(
        url,
        payload,
        {
            "Authorization": "Bearer " + token,
            "Content-Type": "application/x-ndjson",
            "Content-Length": str(len(payload)),
        },
        60,
        secrets,
    )
    parsed = json.loads(body.decode("utf-8"))
    if status != 200 or parsed.get("errors"):
        raise SystemExit(f"bulk http_status={status} errors={parsed.get('errors')}")
    return status, len(vector)


def _sign(secret, date_stamp, region, string_to_sign):
    key = ("AWS4" + secret).encode("utf-8")
    for piece in (date_stamp, region, "s3", "aws4_request"):
        key = hmac.new(key, piece.encode("utf-8"), hashlib.sha256).digest()
    return hmac.new(key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()


def _aws_call(method, bucket, region, canonical_uri, query, access_key, secret_key, session_token, secrets):
    host = f"{bucket}.s3.{region}.amazonaws.com"
    now = datetime.datetime.now(datetime.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = amz_date[:8]
    payload_hash = hashlib.sha256(b"").hexdigest()
    pairs = sorted((key, value) for key, value in query.items() if value is not None)
    canonical_query = "&".join(
        quote(key, safe="-_.~") + "=" + quote(value, safe="-_.~") for key, value in pairs
    )
    headers = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if session_token:
        headers["x-amz-security-token"] = session_token
    signed = ";".join(sorted(headers))
    canonical_headers = "".join(f"{name}:{headers[name]}\n" for name in sorted(headers))
    canonical_request = "\n".join([
        method, canonical_uri, canonical_query, canonical_headers, signed, payload_hash,
    ])
    scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join([
        "AWS4-HMAC-SHA256",
        amz_date,
        scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ])
    signature = _sign(secret_key, date_stamp, region, string_to_sign)
    request_headers = {
        "Host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
        "Authorization": (
            f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
            f"SignedHeaders={signed}, Signature={signature}"
        ),
    }
    if session_token:
        request_headers["x-amz-security-token"] = session_token
    url = f"https://{host}{canonical_uri}"
    if canonical_query:
        url += "?" + canonical_query
    request = urllib.request.Request(url, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        body = exc.read()
        header_region = exc.headers.get("x-amz-bucket-region")
        if exc.code in (301, 400, 403) and header_region and header_region != region:
            return _aws_call(
                method, bucket, header_region, canonical_uri, query,
                access_key, secret_key, session_token, secrets,
            )
        detail = _scrub(body.decode("utf-8", "replace")[:300], secrets)
        raise SystemExit(f"s3 http_status={exc.code} bucket={bucket} body={detail}")


def list_pdfs(config, access_key, secret_key, session_token, secrets):
    keys = []
    token = None
    while True:
        query = {"list-type": "2", "prefix": config["prefix"]}
        if token:
            query["continuation-token"] = token
        _status, body, _headers = _aws_call(
            "GET", config["bucket"], config["region"], "/", query,
            access_key, secret_key, session_token, secrets,
        )
        root = xml_tree.fromstring(body)
        namespace = ""
        if root.tag.startswith("{"):
            namespace = root.tag.split("}")[0] + "}"
        for node in root.findall(f"{namespace}Contents"):
            key = (node.findtext(f"{namespace}Key") or "")
            if key.lower().endswith(".pdf"):
                keys.append(key)
        if (root.findtext(f"{namespace}IsTruncated") or "").lower() != "true":
            break
        token = root.findtext(f"{namespace}NextContinuationToken")
        if not token:
            break
    return keys


def get_pdf(config, key, access_key, secret_key, session_token, secrets):
    quoted = "/" + "/".join(quote(part, safe="-_.~") for part in key.split("/"))
    _status, body, _headers = _aws_call(
        "GET", config["bucket"], config["region"], quoted, {},
        access_key, secret_key, session_token, secrets,
    )
    return body


def main():
    config = load_flow()
    api_key = _normalize_secret(os.environ.get("AZURE_OPENAI_API_KEY", ""))
    token = _normalize_secret(os.environ.get("CSS_TOKEN", ""))
    access_key = _normalize_secret(os.environ.get("AWS_ACCESS_KEY_ID", ""))
    secret_key = _normalize_secret(os.environ.get("AWS_SECRET_ACCESS_KEY", ""))
    session_token = _normalize_secret(os.environ.get("AWS_SESSION_TOKEN", ""))
    print(f"AZURE_OPENAI_API_KEY={'yes' if api_key else 'no'}")
    print(f"CSS_TOKEN={'yes' if token else 'no'}")
    print(f"AWS_ACCESS_KEY_ID={'yes' if access_key else 'no'}")
    print(f"AWS_SECRET_ACCESS_KEY={'yes' if secret_key else 'no'}")
    missing = [
        name for name, present in (
            ("AZURE_OPENAI_API_KEY", api_key),
            ("CSS_TOKEN", token),
            ("AWS_ACCESS_KEY_ID", access_key),
            ("AWS_SECRET_ACCESS_KEY", secret_key),
        ) if not present
    ]
    if missing:
        raise SystemExit("missing " + ", ".join(missing))
    for label, value in (
        ("index", config["index"]),
        ("vector_field", config["vector_field"]),
        ("text_field", config["text_field"]),
        ("dimensions", config["dimensions"]),
        ("api_version", config["api_version"]),
        ("chunk_by", config["chunk_by"]),
        ("max_chars", config["max_chars"]),
        ("partition_strategy", config["partition_strategy"]),
        ("s3", f"s3a://{config['bucket']}/{config['prefix']}"),
        ("http_host", config["http_host"]),
    ):
        print(f"{label}={value}")
    secrets = (api_key, token, access_key, secret_key, session_token)
    keys = list_pdfs(config, access_key, secret_key, session_token, secrets)
    print(f"pdfs={len(keys)}")
    if not keys:
        raise SystemExit("no PDFs under the raw prefix")
    wrote = 0
    for key in keys:
        pages = pdf_pages(get_pdf(config, key, access_key, secret_key, session_token, secrets))
        pieces = fragments_for_pages(pages, config["max_chars"])
        print(f"pdf={key} fragments={len(pieces)}")
        basename = key.rstrip("/").split("/")[-1]
        for number, fragment in enumerate(pieces, start=1):
            vector = embed_one(config, fragment["text"], api_key, secrets)
            doc_id = f"{basename}-{number}"
            status, length = bulk_one(
                config, doc_id, fragment["text"], vector, fragment["metadata"], token, secrets,
            )
            print(f"fragment={number} doc_id={doc_id} vector_length={length} bulk_status={status}")
            wrote += 1
    print(f"wrote={wrote}")
    if wrote == 0:
        raise SystemExit("no text fragments")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        sys.stderr.write(f"{type(exc).__name__}: {exc}\n")
        raise SystemExit(1)
