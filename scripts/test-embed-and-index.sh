#!/usr/bin/env bash
# Embed "ping" at 768 dimensions and store that vector in CSS. Prints lengths only.
set -euo pipefail

exec python3 - << 'PY'
import base64
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit, urlunsplit

print(f"USERNAME={'yes' if os.environ.get('USERNAME') else 'no'}")
print(f"PASSWORD={'yes' if os.environ.get('PASSWORD') else 'no'}")
print(f"CSS_URL={'yes' if os.environ.get('CSS_URL') else 'no'}")
def _normalize_token(value):
    token = (value or "").strip()
    if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
        token = token[1:-1].strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    return token

key = os.environ.get("AZURE_OPENAI_API_KEY", "")
endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://cemea-demo.openai.azure.com/").rstrip("/")
deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "cemea-hol-text-embedding-3-large")
api_version = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")
username = os.environ.get("USERNAME", "")
password = os.environ.get("PASSWORD", "")
css_token = _normalize_token(os.environ.get("CSS_TOKEN", ""))
print(f"CSS_TOKEN={'yes' if css_token else 'no'}")
print(f"token_len={len(css_token)}")
basic_css_url = "https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-api/opensearch/"
token_css_url = "https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/"
exported_css_url = os.environ.get("CSS_URL", "")
if css_token:
    if "cdp-proxy-token" in exported_css_url:
        css_url = exported_css_url
        url_source = "CSS_URL"
    else:
        css_url = token_css_url
        url_source = "default"
elif exported_css_url:
    css_url = exported_css_url
    url_source = "CSS_URL"
else:
    css_url = basic_css_url
    url_source = "default"
if css_token:
    print("auth=bearer")
else:
    print("auth=basic")
    print("basic auth is in use")
index_name = os.environ.get("CSS_INDEX", "css-embed-test")
host = urlsplit(endpoint).hostname or endpoint
dimensions = 768
context = ssl._create_unverified_context()


def scrub(text):
    for secret in (key, password, css_token):
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return text


def redact_vectors(text):
    def replace(match):
        if match.group(1).count(",") >= 8:
            return "[vector redacted]"
        return match.group(0)

    return re.sub(r"\[([^\[\]]*)\]", replace, text)


def public_url(url):
    parts = urlsplit(url)
    host_text = parts.hostname or ""
    if parts.port:
        host_text = f"{host_text}:{parts.port}"
    return urlunsplit((parts.scheme, host_text, parts.path, "", ""))


print(f"url_source={url_source}")
print(f"url={scrub(public_url(css_url))}")


def response_body(raw):
    return redact_vectors(scrub(raw or ""))[:500]


def report_css(step, url, status, raw, www=""):
    print(f"step={step}")
    print(f"url={public_url(url)}")
    print(f"css_status={'' if status is None else status}")
    print(f"WWW-Authenticate={scrub(www or '')}")
    print(f"body={response_body(raw)}")
    if status == 401:
        if css_token:
            print("the token was rejected")
        else:
            print("basic auth was rejected by Knox")


def emit_azure(status, length):
    status_text = "" if status is None else str(status)
    length_text = "" if length is None else str(length)
    print(f"http_status={status_text}")
    print(f"vector_length={length_text}")


def emit_css(status, length):
    status_text = "" if status is None else str(status)
    length_text = "" if length is None else str(length)
    print(f"css_status={status_text}")
    print(f"css_vector_length={length_text}")


def request_once(url, method, body, timeout, authorization):
    headers = {"Content-Type": "application/json", "Authorization": authorization}
    data = None if body is None else json.dumps(body).encode()
    # Auth stays in the header. Userinfo in the URL is not sent or printed.
    req = urllib.request.Request(public_url(url), data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context))
    try:
        with opener.open(req, timeout=timeout) as response:
            return response.status, response.read().decode(), response.headers.get("WWW-Authenticate", "")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        www = exc.headers.get("WWW-Authenticate", "") if exc.headers else ""
        return exc.code, raw, www
    except urllib.error.URLError as exc:
        reason = exc.reason if getattr(exc, "reason", None) else exc
        return None, scrub(f"{type(reason).__name__}: {reason}"), ""


def request(url, method, body=None, timeout=20):
    if css_token:
        status, raw, www = request_once(url, method, body, timeout, f"Bearer {css_token}")
        if status == 401:
            basic = base64.b64encode(f"Token:{css_token}".encode()).decode()
            status, raw, www = request_once(url, method, body, timeout, f"Basic {basic}")
        return status, raw, www
    basic = base64.b64encode(f"{username}:{password}".encode()).decode()
    status, raw, _www = request_once(url, method, body, timeout, f"Basic {basic}")
    return status, raw, ""


if not key:
    emit_azure(None, None)
    sys.stderr.write("azure: missing AZURE_OPENAI_API_KEY\n")
    raise SystemExit(1)
if not css_token and (not username or not password):
    emit_azure(None, None)
    sys.stderr.write("css: missing USERNAME or PASSWORD\n")
    raise SystemExit(1)

azure_url = (
    f"{endpoint}/openai/deployments/{quote(deployment, safe='')}/embeddings"
    f"?api-version={quote(api_version, safe='')}"
)
azure_body = json.dumps({
    "input": "ping",
    "model": "text-embedding-3-large",
    "dimensions": dimensions,
}).encode()
azure_request = urllib.request.Request(
    azure_url,
    data=azure_body,
    headers={"Content-Type": "application/json", "api-key": key},
    method="POST",
)
try:
    with urllib.request.urlopen(azure_request, timeout=30, context=context) as response:
        azure_status = response.status
        payload = json.loads(response.read().decode())
except urllib.error.HTTPError as exc:
    emit_azure(exc.code, None)
    raise SystemExit(1)
except Exception as exc:
    emit_azure(None, None)
    sys.stderr.write(scrub(f"azure: {type(exc).__name__}: {exc} host={host}\n"))
    raise SystemExit(1)

data = payload.get("data") or []
embedding = data[0].get("embedding") if data else None
length = len(embedding) if isinstance(embedding, list) else 0
emit_azure(azure_status, length)
if azure_status != 200 or length != dimensions:
    raise SystemExit(1)

index_url = f"{css_url.rstrip('/')}/{quote(index_name, safe='')}"
doc_url = f"{index_url}/_doc/ping"
exists, exists_body, exists_www = request(index_url, "GET")
if exists != 200:
    report_css("index exists", index_url, exists, exists_body, exists_www)
if exists == 404:
    mapping = {
        "settings": {"index": {"knn": True}},
        "mappings": {
            "properties": {
                "text": {"type": "text"},
                "vector_field": {
                    "type": "knn_vector",
                    "dimension": dimensions,
                    "method": {
                        "name": "hnsw",
                        "space_type": "l2",
                        "engine": "lucene",
                    },
                },
            }
        },
    }
    created, created_body, created_www = request(index_url, "PUT", mapping)
    if created != 200:
        report_css("create index", index_url, created, created_body, created_www)
        print("css_vector_length=")
        raise SystemExit(1)
elif exists != 200:
    print("css_vector_length=")
    raise SystemExit(1)

written, written_body, written_www = request(
    doc_url,
    "PUT",
    {"text": "ping", "vector_field": embedding},
)
if written != 200:
    report_css("index doc", doc_url, written, written_body, written_www)
if written not in (200, 201):
    print("css_vector_length=")
    raise SystemExit(1)

read_status, read_body, read_www = request(doc_url, "GET")
stored_length = None
if read_status != 200:
    report_css("get doc", doc_url, read_status, read_body, read_www)
if read_status == 200:
    try:
        stored = json.loads(read_body).get("_source", {}).get("vector_field")
        stored_length = len(stored) if isinstance(stored, list) else 0
    except json.JSONDecodeError:
        stored_length = None
    emit_css(read_status, stored_length)
else:
    print("css_vector_length=")
if read_status != 200 or stored_length != dimensions:
    raise SystemExit(1)
PY
