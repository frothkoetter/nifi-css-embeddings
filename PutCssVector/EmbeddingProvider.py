# Licensed to the Apache Software Foundation (ASF) under one or more
# contributor license agreements.  See the NOTICE file distributed with
# this work for additional information regarding copyright ownership.
# The ASF licenses this file to You under the Apache License, Version 2.0
# (the "License"); you may not use this file except in compliance with
# the License.  You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Embeddings providers for PutCssVector.

``openai`` calls the public OpenAI embeddings API.
``azureopenai`` calls Azure OpenAI with AzureOpenAI and AzureKeyCredential.
The API key always comes from a sensitive processor property.
"""

from nifiapi.properties import PropertyDependency, PropertyDescriptor, StandardValidators

OPENAI = "openai"
AZURE_OPENAI = "azureopenai"

EMBEDDINGS_PROVIDER = PropertyDescriptor(
    name="Embeddings Provider",
    description="Which service creates embeddings. 'openai' uses the public OpenAI API. 'azureopenai' uses Azure OpenAI.",
    allowable_values=[OPENAI, AZURE_OPENAI],
    default_value=AZURE_OPENAI,
    required=True,
)
API_KEY = PropertyDescriptor(
    name="API Key",
    description="API key for the selected embeddings provider. Sensitive. It is never hardcoded or written to logs by this processor.",
    required=True,
    sensitive=True,
    validators=[StandardValidators.NON_EMPTY_VALIDATOR],
)
MODEL = PropertyDescriptor(
    name="Model",
    description="OpenAI embeddings model. Used when Embeddings Provider is openai.",
    default_value="text-embedding-3-large",
    required=True,
    validators=[StandardValidators.NON_EMPTY_VALIDATOR],
    dependencies=[PropertyDependency(EMBEDDINGS_PROVIDER, OPENAI)],
)
AZURE_OPENAI_ENDPOINT = PropertyDescriptor(
    name="Azure OpenAI Endpoint",
    description="Azure OpenAI resource endpoint, for example https://cemea-demo.openai.azure.com/",
    required=True,
    validators=[StandardValidators.URL_VALIDATOR],
    dependencies=[PropertyDependency(EMBEDDINGS_PROVIDER, AZURE_OPENAI)],
)
DEPLOYMENT = PropertyDescriptor(
    name="Deployment",
    description="Azure OpenAI embeddings deployment name. Sent as the embeddings model when Embeddings Provider is azureopenai.",
    default_value="cemea-hol-text-embedding-3-large",
    required=True,
    validators=[StandardValidators.NON_EMPTY_VALIDATOR],
    dependencies=[PropertyDependency(EMBEDDINGS_PROVIDER, AZURE_OPENAI)],
)
API_VERSION = PropertyDescriptor(
    name="API Version",
    description="Azure OpenAI api_version query parameter.",
    default_value="2024-12-01-preview",
    required=True,
    validators=[StandardValidators.NON_EMPTY_VALIDATOR],
    dependencies=[PropertyDependency(EMBEDDINGS_PROVIDER, AZURE_OPENAI)],
)

# Stay under the embeddings request size limit.
EMBEDDING_BATCH_SIZE = 128


class ProviderEmbeddings:
    """LangChain-compatible embeddings object (embed_documents / embed_query)."""

    def __init__(self, provider, client, model, api_key):
        self.provider = provider
        self._client = client
        self.model = model
        self._api_key = api_key

    def __repr__(self):
        return f"ProviderEmbeddings(provider={self.provider!r}, model={self.model!r})"

    def embed_documents(self, texts):
        vectors = []
        documents = list(texts)
        try:
            for start in range(0, len(documents), EMBEDDING_BATCH_SIZE):
                chunk = documents[start:start + EMBEDDING_BATCH_SIZE]
                if not chunk:
                    continue
                response = self._client.embeddings.create(model=self.model, input=chunk)
                ordered = sorted(response.data, key=lambda item: item.index)
                vectors.extend(item.embedding for item in ordered)
        except Exception as exc:
            raise RuntimeError(_redact(str(exc), self._api_key)) from None
        return vectors

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def create_embedding_service(context):
    """Build the embeddings client selected by Embeddings Provider."""
    provider = context.getProperty(EMBEDDINGS_PROVIDER).getValue()
    api_key = context.getProperty(API_KEY).getValue()
    if not api_key:
        raise ValueError("API Key is required")

    if provider == OPENAI:
        model = context.getProperty(MODEL).getValue()
        if not model:
            raise ValueError("Model is required when Embeddings Provider is openai")
        return ProviderEmbeddings(OPENAI, _openai_client(api_key), model, api_key)

    if provider == AZURE_OPENAI:
        endpoint = context.getProperty(AZURE_OPENAI_ENDPOINT).getValue()
        deployment = context.getProperty(DEPLOYMENT).getValue()
        api_version = context.getProperty(API_VERSION).getValue()
        if not endpoint:
            raise ValueError("Azure OpenAI Endpoint is required when Embeddings Provider is azureopenai")
        if not deployment:
            raise ValueError("Deployment is required when Embeddings Provider is azureopenai")
        if not api_version:
            raise ValueError("API Version is required when Embeddings Provider is azureopenai")
        client = _azure_client(api_key, endpoint, api_version)
        return ProviderEmbeddings(AZURE_OPENAI, client, deployment, api_key)

    raise ValueError(f"Unsupported Embeddings Provider: {provider}")


def _openai_client(api_key):
    from openai import OpenAI

    return OpenAI(api_key=api_key)


def _azure_client(api_key, azure_endpoint, api_version):
    from azure.core.credentials import AzureKeyCredential
    from openai import AzureOpenAI

    credential = AzureKeyCredential(api_key)
    return AzureOpenAI(
        azure_endpoint=azure_endpoint.rstrip("/"),
        api_key=credential.key,
        api_version=api_version,
    )


def _redact(message, secret):
    if secret:
        return message.replace(secret, "***")
    return message
