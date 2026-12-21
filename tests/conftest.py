"""Stubs for nifiapi and the OpenAI SDK so processor tests do not call the network."""

import sys
import types
from types import SimpleNamespace


class PropertyDescriptor:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class PropertyDependency:
    def __init__(self, prop, value):
        self.prop = prop
        self.value = value


class StandardValidators:
    NON_EMPTY_VALIDATOR = "non-empty"
    URL_VALIDATOR = "url"
    NON_NEGATIVE_INTEGER_VALIDATOR = "non-negative-int"
    POSITIVE_INTEGER_VALIDATOR = "positive-int"


class ExpressionLanguageScope:
    FLOWFILE_ATTRIBUTES = "flowfile-attributes"


class FlowFileTransform:
    pass


class FlowFileTransformResult:
    def __init__(self, relationship, contents=None, attributes=None):
        self.relationship = relationship
        self.contents = contents
        self.attributes = attributes


def use_case(**kwargs):
    def decorator(cls):
        cls.use_case = kwargs
        return cls
    return decorator


def _module(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


nifiapi = _module("nifiapi")
nifiapi.properties = _module(
    "nifiapi.properties",
    PropertyDescriptor=PropertyDescriptor,
    PropertyDependency=PropertyDependency,
    StandardValidators=StandardValidators,
    ExpressionLanguageScope=ExpressionLanguageScope,
)
nifiapi.flowfiletransform = _module(
    "nifiapi.flowfiletransform",
    FlowFileTransform=FlowFileTransform,
    FlowFileTransformResult=FlowFileTransformResult,
)
nifiapi.documentation = _module("nifiapi.documentation", use_case=use_case)
sys.modules["nifiapi"] = nifiapi
sys.modules["nifiapi.properties"] = nifiapi.properties
sys.modules["nifiapi.flowfiletransform"] = nifiapi.flowfiletransform
sys.modules["nifiapi.documentation"] = nifiapi.documentation


class EmbeddingsAPI:
    def __init__(self, owner):
        self.owner = owner

    def create(self, **kwargs):
        self.owner.calls.append(kwargs)
        items = [
            SimpleNamespace(index=index, embedding=[float(index), 0.25])
            for index, _text in enumerate(kwargs["input"])
        ]
        # Reverse the payload so the processor must sort by index.
        return SimpleNamespace(data=list(reversed(items)))


class _Client:
    created = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.calls = []
        self.embeddings = EmbeddingsAPI(self)
        type(self).created.append(self)


class OpenAI(_Client):
    created = []


class AzureOpenAI(_Client):
    created = []


class AzureKeyCredential:
    created = []

    def __init__(self, key):
        self.key = f"credential:{key}"
        AzureKeyCredential.created.append(key)


openai = _module("openai", OpenAI=OpenAI, AzureOpenAI=AzureOpenAI)
azure = _module("azure")
azure_core = _module("azure.core")
azure_credentials = _module("azure.core.credentials", AzureKeyCredential=AzureKeyCredential)
sys.modules["openai"] = openai
sys.modules["azure"] = azure
sys.modules["azure.core"] = azure_core
sys.modules["azure.core.credentials"] = azure_credentials


class BulkClient:
    def __init__(self):
        self.calls = []

    def bulk(self, body, *args, **kwargs):
        self.calls.append({"body": body, "headers": kwargs.get("headers")})
        return {"errors": False}


class OpenSearchVectorSearch:
    instances = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.added = None
        self.client = BulkClient()
        OpenSearchVectorSearch.instances.append(self)

    def add_texts(self, **kwargs):
        self.added = kwargs
        texts = list(kwargs.get("texts") or [])
        metadatas = list(kwargs.get("metadatas") or [])
        ids = list(kwargs.get("ids") or [])
        lines = []
        for index, text in enumerate(texts):
            doc_id = ids[index] if index < len(ids) else str(index)
            metadata = metadatas[index] if index < len(metadatas) else {}
            lines.append('{"index":{"_id":"%s"}}' % doc_id)
            lines.append('{"text":"%s","metadata":%s}' % (text, metadata))
        # The helper under test must add the newline this body omits.
        self.client.bulk("\n".join(lines))
        return kwargs.get("ids")


langchain = _module("langchain")
vectorstores = _module("langchain.vectorstores", OpenSearchVectorSearch=OpenSearchVectorSearch)
sys.modules["langchain"] = langchain
sys.modules["langchain.vectorstores"] = vectorstores
