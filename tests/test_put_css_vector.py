import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROCESSOR_DIR = ROOT / "PutCssVector"
sys.path.insert(0, str(PROCESSOR_DIR))

from PutCssVector import (  # noqa: E402
    AZURE_OPENAI,
    OPENAI,
    PutCssVector,
    create_authentication_params,
    create_embedding_service,
    ensure_bulk_newline,
    parse_documents,
)

FakeOpenAI = sys.modules["openai"].OpenAI
FakeAzure = sys.modules["openai"].AzureOpenAI
AzureKeyCredential = sys.modules["azure.core.credentials"].AzureKeyCredential
OpenSearchVectorSearch = sys.modules["langchain.vectorstores"].OpenSearchVectorSearch


AZURE_VALUES = {
    "Embeddings Provider": AZURE_OPENAI,
    "API Key": "azure-secret",
    "Model": "text-embedding-3-large",
    "Azure OpenAI Endpoint": "https://cemea-demo.openai.azure.com/",
    "Deployment": "cemea-hol-text-embedding-3-large",
    "API Version": "2024-12-01-preview",
    "HTTP Host": "https://css.example:9200",
    "Username": "css-user",
    "Password": "css-secret",
    "Knox Token": None,
    "Index Name": "docs",
    "Document ID Field Name": "id",
    "Vector Field Name": "vector_field",
    "Embedding Size": "768",
    "Text Field Name": "text",
    "New Index Strategy": "Default index mapping",
}

OPENAI_VALUES = dict(AZURE_VALUES, **{
    "Embeddings Provider": OPENAI,
    "API Key": "openai-secret",
    "Model": "text-embedding-3-large",
})


class FakeValue:
    def __init__(self, value):
        self._value = value

    def getValue(self):
        return self._value

    def evaluateAttributeExpressions(self, flowfile=None):
        return self

    def asInteger(self):
        return int(self._value)


class FakeContext:
    def __init__(self, values):
        self.values = values

    def getProperty(self, descriptor):
        name = descriptor.name
        if name not in self.values:
            raise AssertionError(f"missing property {name}")
        return FakeValue(self.values[name])


class FakeFlowFile:
    def __init__(self, content, filename="notes.jsonl"):
        self.content = content
        self.filename = filename

    def getContentsAsBytes(self):
        return self.content.encode()

    def getAttribute(self, name):
        if name == "filename":
            return self.filename
        return None


@pytest.fixture(autouse=True)
def reset_recorders():
    FakeOpenAI.created.clear()
    FakeAzure.created.clear()
    AzureKeyCredential.created.clear()
    OpenSearchVectorSearch.instances.clear()
    yield


def descriptor_map():
    return {item.name: item for item in PutCssVector().getPropertyDescriptors()}


def test_property_names_defaults_and_sensitivity():
    props = descriptor_map()
    assert props["Embeddings Provider"].default_value == "azureopenai"
    assert list(props["Embeddings Provider"].allowable_values) == ["openai", "azureopenai"]
    assert props["API Key"].sensitive is True
    assert getattr(props["API Key"], "default_value", None) is None
    assert props["Model"].default_value == "text-embedding-3-large"
    assert props["Deployment"].default_value == "cemea-hol-text-embedding-3-large"
    assert props["API Version"].default_value == "2024-12-01-preview"
    assert getattr(props["Azure OpenAI Endpoint"], "default_value", None) is None
    assert "https://cemea-demo.openai.azure.com/" in props["Azure OpenAI Endpoint"].description
    assert props["Password"].sensitive is True
    assert props["Knox Token"].sensitive is True
    assert getattr(props["Knox Token"], "default_value", None) is None
    assert props["HTTP Host"].default_value == "http://localhost:9200"
    assert "https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/" in props["HTTP Host"].description
    assert "https://triton-css-gateway.se-sandb.a465-9q4k.cloudera.site/triton-css/cdp-proxy-token/opensearch/" in props["Knox Token"].description
    assert props["Vector Field Name"].default_value == "vector_field"
    assert props["Embedding Size"].default_value == "768"
    assert props["Text Field Name"].default_value == "text"
    assert props["New Index Strategy"].default_value == "Default index mapping"
    assert props["M"].default_value == "16"
    assert props["M"].validators == [
        sys.modules["nifiapi.properties"].StandardValidators.POSITIVE_INTEGER_VALIDATOR
    ]

    for azure_only in ("Azure OpenAI Endpoint", "Deployment", "API Version"):
        assert props[azure_only].dependencies[0].value == "azureopenai"
    assert props["Model"].dependencies[0].value == "openai"


def test_every_property_is_a_class_attribute():
    import PutCssVector as processor_module

    descriptors = PutCssVector().getPropertyDescriptors()
    class_values = list(vars(PutCssVector).values())
    missing = [item.name for item in descriptors if item not in class_values]
    assert missing == []
    module_descriptors = [
        name for name, value in vars(processor_module).items()
        if type(value).__name__ == "PropertyDescriptor"
    ]
    assert module_descriptors == []


def test_source_has_no_hardcoded_secret():
    source = "\n".join(
        path.read_text()
        for path in PROCESSOR_DIR.glob("*.py")
    )
    assert "api_key=\"" not in source
    assert "sk-" not in source
    assert "AzureKeyCredential(" in source
    assert "AzureOpenAI(" in source
    assert "OpenAI(" in source
    processor_source = (PROCESSOR_DIR / "PutCssVector.py").read_text()
    assert "import EmbeddingProvider" not in processor_source
    assert "import OpenSearchVectorUtils" not in processor_source
    assert list(PROCESSOR_DIR.glob("*.py")) == [PROCESSOR_DIR / "PutCssVector.py"]


def test_azure_provider_uses_azure_openai_and_key_credential():
    service = create_embedding_service(FakeContext(AZURE_VALUES))

    assert service.provider == "azureopenai"
    assert service.model == "cemea-hol-text-embedding-3-large"
    assert AzureKeyCredential.created == ["azure-secret"]
    assert len(FakeAzure.created) == 1
    assert FakeOpenAI.created == []
    client = FakeAzure.created[0]
    assert client.kwargs["azure_endpoint"] == "https://cemea-demo.openai.azure.com"
    assert client.kwargs["api_version"] == "2024-12-01-preview"
    assert client.kwargs["api_key"] == "credential:azure-secret"

    vectors = service.embed_documents(["one", "two"])
    assert vectors == [[0.0, 0.25], [1.0, 0.25]]
    assert client.calls == [{
        "model": "cemea-hol-text-embedding-3-large",
        "input": ["one", "two"],
        "dimensions": 768,
    }]


def test_openai_provider_keeps_the_openai_client():
    service = create_embedding_service(FakeContext(OPENAI_VALUES))

    assert service.provider == "openai"
    assert service.model == "text-embedding-3-large"
    assert AzureKeyCredential.created == []
    assert FakeAzure.created == []
    assert len(FakeOpenAI.created) == 1
    assert FakeOpenAI.created[0].kwargs == {"api_key": "openai-secret"}
    assert service.embed_query("hello") == [0.0, 0.25]
    assert FakeOpenAI.created[0].calls[0]["model"] == "text-embedding-3-large"
    assert FakeOpenAI.created[0].calls[0]["dimensions"] == 768


def test_embeddings_create_receives_embedding_size_as_dimensions():
    service = create_embedding_service(FakeContext(AZURE_VALUES))
    service.embed_documents(["ping"])
    assert FakeAzure.created[-1].calls[-1]["dimensions"] == 768

    custom = dict(AZURE_VALUES, **{"Embedding Size": "256"})
    service = create_embedding_service(FakeContext(custom))
    service.embed_documents(["ping"])
    assert FakeAzure.created[-1].calls[-1]["dimensions"] == 256


def test_embedding_errors_redact_the_api_key():
    service = create_embedding_service(FakeContext(AZURE_VALUES))

    def explode(**kwargs):
        raise RuntimeError(f"rejected key azure-secret for model {kwargs['model']}")

    FakeAzure.created[0].embeddings.create = explode
    with pytest.raises(RuntimeError) as caught:
        service.embed_documents(["hello"])
    assert "azure-secret" not in str(caught.value)
    assert "***" in str(caught.value)


def test_authentication_params_match_put_opensearch_vector():
    params = create_authentication_params(FakeContext(AZURE_VALUES))
    assert params == {"verify_certs": "true", "http_auth": ("css-user", "css-secret")}

    without_password = dict(AZURE_VALUES, Password=None)
    assert create_authentication_params(FakeContext(without_password)) == {"verify_certs": "true"}


def test_parse_documents_uses_metadata_id_and_filename_fallback():
    payload = "\n".join([
        json.dumps({"text": "alpha", "metadata": {"id": "a-1", "empty": None, "source": "n"}}),
        "",
        json.dumps({"text": "beta", "metadata": {"source": "n"}}),
    ])
    parsed = parse_documents(payload, "id", "notes.jsonl")
    assert parsed["texts"] == ["alpha", "beta"]
    assert parsed["metadatas"] == [{"id": "a-1", "source": "n"}, {"source": "n"}]
    assert parsed["ids"] == ["a-1", "notes.jsonl-3"]


def test_transform_writes_embeddings_to_opensearch():
    processor = PutCssVector()
    context = FakeContext(AZURE_VALUES)
    processor.onScheduled(context)
    flowfile = FakeFlowFile(
        json.dumps({"text": "alpha", "metadata": {"id": "a-1", "source": "n"}}) + "\n"
    )

    result = processor.transform(context, flowfile)

    assert result.relationship == "success"
    assert len(OpenSearchVectorSearch.instances) == 1
    store = OpenSearchVectorSearch.instances[0]
    assert store.kwargs["opensearch_url"] == "https://css.example:9200"
    assert store.kwargs["index_name"] == "docs"
    assert store.kwargs["http_auth"] == ("css-user", "css-secret")
    assert store.kwargs["verify_certs"] == "true"
    assert store.kwargs["vector_field"] == "vector_field"
    assert store.kwargs["text_field"] == "text"
    assert store.kwargs["embedding_function"] is processor.embeddings
    assert store.added["texts"] == ["alpha"]
    assert store.added["metadatas"] == [{"id": "a-1", "source": "n"}]
    assert store.added["ids"] == ["a-1"]
    assert store.added["bulk_size"] == 1
    assert store.added["http_auth"] == ("css-user", "css-secret")


def test_knox_token_configures_bearer_and_keeps_proxy_token_path():
    knox_url = "https://css.example/triton-css/cdp-proxy-token/opensearch/"
    values = dict(AZURE_VALUES, **{
        "HTTP Host": knox_url,
        "Knox Token": "knox-token-sample",
    })
    params = create_authentication_params(FakeContext(values))
    assert "http_auth" in params
    assert not isinstance(params["http_auth"], tuple)
    assert params["http_auth"]("GET", knox_url, None) == {
        "Authorization": "Bearer knox-token-sample"
    }

    processor = PutCssVector()
    context = FakeContext(values)
    processor.onScheduled(context)
    flowfile = FakeFlowFile(json.dumps({"text": "alpha", "metadata": {"id": "a-1"}}))
    processor.transform(context, flowfile)

    kwargs = OpenSearchVectorSearch.instances[0].kwargs
    assert kwargs["opensearch_url"] == knox_url
    assert "cdp-proxy-token/opensearch/" in kwargs["opensearch_url"]
    assert kwargs["http_auth"]("GET", knox_url, None) == {
        "Authorization": "Bearer knox-token-sample"
    }
    assert ("css-user", "css-secret") not in kwargs.values()
    assert OpenSearchVectorSearch.instances[0].added["http_auth"]("PUT", knox_url, None) == {
        "Authorization": "Bearer knox-token-sample"
    }

    original = OpenSearchVectorSearch.add_texts

    def explode(self, **kwargs):
        raise RuntimeError("rejected knox-token-sample")

    OpenSearchVectorSearch.add_texts = explode
    try:
        with pytest.raises(RuntimeError) as caught:
            processor.transform(context, flowfile)
    finally:
        OpenSearchVectorSearch.add_texts = original
    assert "knox-token-sample" not in str(caught.value)


def test_bulk_payload_ends_with_newline():
    assert ensure_bulk_newline('{"index":{}}\n{"text":"ping"}') == b'{"index":{}}\n{"text":"ping"}\n'
    assert ensure_bulk_newline('{"index":{}}\n{"text":"ping"}\n') == b'{"index":{}}\n{"text":"ping"}\n'
    assert ensure_bulk_newline(b'{"index":{}}') == b'{"index":{}}\n'

    processor = PutCssVector()
    context = FakeContext(AZURE_VALUES)
    processor.onScheduled(context)
    flowfile = FakeFlowFile(json.dumps({"text": "alpha", "metadata": {"id": "a-1"}}))
    processor.transform(context, flowfile)

    call = OpenSearchVectorSearch.instances[0].client.calls[0]
    assert call["body"].endswith(b"\n")
    assert not call["body"].endswith(b"\n\n")
    assert call["headers"]["content-type"] == "application/x-ndjson"


class _OneShotBody:
    def __init__(self, payload):
        self.payload = payload
        self.reads = 0

    def read(self):
        self.reads += 1
        if self.reads > 1:
            raise AssertionError("body stream was read twice")
        return self.payload


def test_bulk_body_is_repeatable_bytes():
    stream = _OneShotBody(b'{"index":{}}\n{"text":"ping"}')
    payload = ensure_bulk_newline(stream)
    assert stream.reads == 1
    assert isinstance(payload, bytes)
    assert not hasattr(payload, "read")
    assert payload == b'{"index":{}}\n{"text":"ping"}\n'
    assert payload == b'{"index":{}}\n{"text":"ping"}\n'

    processor = PutCssVector()
    context = FakeContext(AZURE_VALUES)
    processor.onScheduled(context)
    flowfile = FakeFlowFile(json.dumps({"text": "alpha", "metadata": {"id": "a-1"}}))
    processor.transform(context, flowfile)

    call = OpenSearchVectorSearch.instances[0].client.calls[0]
    body = call["body"]
    assert isinstance(body, bytes)
    assert body.endswith(b"\n")
    assert call["headers"]["content-length"] == str(len(body))
    assert "transfer-encoding" not in {name.lower() for name in call["headers"]}


def test_http_host_path_prefix_is_passed_to_opensearch():
    knox_url = "https://css.example/triton-css/cdp-proxy-api/opensearch/"
    processor = PutCssVector()
    context = FakeContext(dict(AZURE_VALUES, **{"HTTP Host": knox_url}))
    processor.onScheduled(context)
    flowfile = FakeFlowFile(json.dumps({"text": "alpha", "metadata": {"id": "a-1"}}))

    processor.transform(context, flowfile)

    assert OpenSearchVectorSearch.instances[0].kwargs["opensearch_url"] == knox_url


def test_custom_index_mapping_passes_lucene_settings():
    values = dict(AZURE_VALUES, **{
        "New Index Strategy": "Custom index mapping",
        "Engine": "lucene",
        "Lucene Space Type": "Cosine similarity",
        "EF Search": "256",
        "EF Construction": "128",
        "M": "8",
    })
    processor = PutCssVector()
    context = FakeContext(values)
    processor.onScheduled(context)
    flowfile = FakeFlowFile(json.dumps({"text": "alpha", "metadata": {"id": "a-1"}}))

    processor.transform(context, flowfile)

    added = OpenSearchVectorSearch.instances[0].added
    assert added["engine"] == "lucene"
    assert added["space_type"] == "cosinesimil"
    assert added["ef_search"] == 256
    assert added["ef_construction"] == 128
    assert added["m"] == 8


@pytest.mark.parametrize("m_value", ["1", "101"])
def test_m_outside_2_to_100_is_rejected(m_value):
    values = dict(AZURE_VALUES, **{
        "New Index Strategy": "Custom index mapping",
        "Engine": "lucene",
        "Lucene Space Type": "Cosine similarity",
        "EF Search": "256",
        "EF Construction": "128",
        "M": m_value,
    })
    processor = PutCssVector()
    context = FakeContext(values)
    processor.onScheduled(context)
    flowfile = FakeFlowFile(json.dumps({"text": "alpha", "metadata": {"id": "a-1"}}))
    with pytest.raises(RuntimeError, match="M must be an integer from 2 to 100"):
        processor.transform(context, flowfile)


def test_transform_redacts_opensearch_password():
    processor = PutCssVector()
    context = FakeContext(AZURE_VALUES)
    processor.onScheduled(context)
    original = OpenSearchVectorSearch.add_texts

    def explode(self, **kwargs):
        raise RuntimeError("auth failed for css-secret and azure-secret")

    OpenSearchVectorSearch.add_texts = explode
    flowfile = FakeFlowFile(json.dumps({"text": "alpha", "metadata": {"id": "a-1"}}))
    try:
        with pytest.raises(RuntimeError) as caught:
            processor.transform(context, flowfile)
    finally:
        OpenSearchVectorSearch.add_texts = original
    message = str(caught.value)
    assert "css-secret" not in message
    assert "azure-secret" not in message
    assert "***" in message


def test_embeddings_connection_error_names_azure_host():
    processor = PutCssVector()
    context = FakeContext(AZURE_VALUES)
    processor.onScheduled(context)

    def explode(**kwargs):
        raise ConnectionError("RemoteDisconnected")

    FakeAzure.created[0].embeddings.create = explode
    flowfile = FakeFlowFile(json.dumps({"text": "ping", "metadata": {"id": "a-1"}}) + "\n")
    with pytest.raises(RuntimeError) as caught:
        processor.transform(context, flowfile)
    message = str(caught.value)
    assert message.startswith("embeddings")
    assert "cemea-demo.openai.azure.com" in message
    assert "azure-secret" not in message
    assert OpenSearchVectorSearch.instances == []


def test_opensearch_connection_error_names_http_host():
    processor = PutCssVector()
    context = FakeContext(AZURE_VALUES)
    processor.onScheduled(context)
    original = OpenSearchVectorSearch.add_texts

    def explode(self, **kwargs):
        raise ConnectionError("RemoteDisconnected")

    OpenSearchVectorSearch.add_texts = explode
    flowfile = FakeFlowFile(json.dumps({"text": "ping", "metadata": {"id": "a-1"}}) + "\n")
    try:
        with pytest.raises(RuntimeError) as caught:
            processor.transform(context, flowfile)
    finally:
        OpenSearchVectorSearch.add_texts = original
    message = str(caught.value)
    assert message.startswith("opensearch")
    assert "https://css.example:9200" in message
    assert "docs" in message
    assert "css-secret" not in message
    assert "azure-secret" not in message


def test_empty_flowfile_does_not_call_opensearch():
    processor = PutCssVector()
    context = FakeContext(AZURE_VALUES)
    processor.onScheduled(context)
    result = processor.transform(context, FakeFlowFile("\n\n"))
    assert result.relationship == "success"
    assert OpenSearchVectorSearch.instances == []


