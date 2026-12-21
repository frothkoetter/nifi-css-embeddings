#!/usr/bin/env bash
# POST one Azure embedding for "ping". Prints status and vector length only.
set -euo pipefail

exec python3 - << 'PY'
import json
import os
import sys
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit

key = os.environ.get("AZURE_OPENAI_API_KEY", "")
endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://cemea-demo.openai.azure.com/").rstrip("/")
deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "cemea-hol-text-embedding-3-large")
api_version = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")
host = urlsplit(endpoint).hostname or endpoint


def scrub(text):
    if key:
        text = text.replace(key, "[REDACTED]")
    return text


def emit(status, length):
    status_text = "" if status is None else str(status)
    length_text = "" if length is None else str(length)
    print(f"http_status={status_text}")
    print(f"vector_length={length_text}")


if not key:
    emit(None, None)
    sys.stderr.write("azure: missing AZURE_OPENAI_API_KEY\n")
    raise SystemExit(1)

url = (
    f"{endpoint}/openai/deployments/{quote(deployment, safe='')}/embeddings"
    f"?api-version={quote(api_version, safe='')}"
)
body = json.dumps({
    "input": "ping",
    "model": "text-embedding-3-large",
    "dimensions": 768,
}).encode()
request = urllib.request.Request(
    url,
    data=body,
    headers={"Content-Type": "application/json", "api-key": key},
    method="POST",
)

try:
    with urllib.request.urlopen(request, timeout=30) as response:
        status = response.status
        payload = json.loads(response.read().decode())
except urllib.error.HTTPError as exc:
    emit(exc.code, None)
    raise SystemExit(1)
except Exception as exc:
    emit(None, None)
    sys.stderr.write(scrub(f"azure: {type(exc).__name__}: {exc} host={host}\n"))
    raise SystemExit(1)

data = payload.get("data") or []
embedding = data[0].get("embedding") if data else None
length = len(embedding) if isinstance(embedding, list) else 0
emit(status, length)
if status != 200 or length != 768:
    raise SystemExit(1)
PY
