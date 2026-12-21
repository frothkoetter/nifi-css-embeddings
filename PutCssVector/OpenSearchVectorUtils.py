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

"""OpenSearch connection properties and JSONL parsing.

Adapted from Apache NiFi OpenSearchVectorUtils.py at commit
7f29dc5b608b1b4f19866f4a63387d30878742d2. The host, index, and basic-auth
behavior is unchanged so the processor can target Cloudera Semantic Search.
"""

import json

from nifiapi.properties import (
    ExpressionLanguageScope,
    PropertyDescriptor,
    StandardValidators,
)

# Space types. Display value, OpenSearch space_type.
L2 = ("L2 (Euclidean distance)", "l2")
L1 = ("L1 (Manhattan distance)", "l1")
LINF = ("L-infinity (chessboard) distance", "linf")
COSINESIMIL = ("Cosine similarity", "cosinesimil")

HTTP_HOST = PropertyDescriptor(
    name="HTTP Host",
    description="URL where OpenSearch is hosted. Point this at Cloudera Semantic Search.",
    default_value="http://localhost:9200",
    required=True,
    validators=[StandardValidators.URL_VALIDATOR],
    expression_language_scope=ExpressionLanguageScope.FLOWFILE_ATTRIBUTES,
)
USERNAME = PropertyDescriptor(
    name="Username",
    description="The username to use for authenticating to OpenSearch server",
    required=False,
    validators=[StandardValidators.NON_EMPTY_VALIDATOR],
)
PASSWORD = PropertyDescriptor(
    name="Password",
    description="The password to use for authenticating to OpenSearch server",
    required=False,
    sensitive=True,
    validators=[StandardValidators.NON_EMPTY_VALIDATOR],
)
INDEX_NAME = PropertyDescriptor(
    name="Index Name",
    description="The name of the OpenSearch index.",
    sensitive=False,
    required=True,
    validators=[StandardValidators.NON_EMPTY_VALIDATOR],
    expression_language_scope=ExpressionLanguageScope.FLOWFILE_ATTRIBUTES,
)
VECTOR_FIELD = PropertyDescriptor(
    name="Vector Field Name",
    description="The name of field in the document where the embeddings are stored. This field need to be a 'knn_vector' typed field.",
    default_value="vector_field",
    required=True,
    validators=[StandardValidators.NON_EMPTY_VALIDATOR],
    expression_language_scope=ExpressionLanguageScope.FLOWFILE_ATTRIBUTES,
)
TEXT_FIELD = PropertyDescriptor(
    name="Text Field Name",
    description="The name of field in the document where the text is stored.",
    default_value="text",
    required=True,
    validators=[StandardValidators.NON_EMPTY_VALIDATOR],
    expression_language_scope=ExpressionLanguageScope.FLOWFILE_ATTRIBUTES,
)


def create_authentication_params(context):
    """Build the OpenSearch client auth kwargs used by PutOpenSearchVector."""
    username = context.getProperty(USERNAME).getValue()
    password = context.getProperty(PASSWORD).getValue()

    params = {"verify_certs": "true"}

    if username is not None and password is not None:
        params["http_auth"] = (username, password)

    return params


def parse_documents(json_lines, id_field_name, file_name):
    """Parse JSONL documents the same way PutOpenSearchVector does.

    Each non-empty line is a JSON object with a string ``text`` field and a
    ``metadata`` object. Blank lines are ignored. Null metadata values are
    dropped so they are not sent to the embedding or index request.
    """
    texts = []
    metadatas = []
    ids = []
    for i, line in enumerate(json_lines.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            doc = json.loads(line)
        except Exception as exc:
            raise ValueError(f"Could not parse line {i} as JSON") from exc

        if not isinstance(doc, dict):
            raise ValueError(f"Line {i} must be a JSON object")

        text = doc.get("text")
        metadata = doc.get("metadata")
        if not isinstance(text, str):
            raise ValueError(f"Line {i} is missing a string 'text' field")
        if not isinstance(metadata, dict):
            raise ValueError(f"Line {i} is missing a 'metadata' object")

        texts.append(text)
        filtered_metadata = {key: value for key, value in metadata.items() if value is not None}
        metadatas.append(filtered_metadata)

        doc_id = None
        if id_field_name is not None:
            doc_id = metadata.get(id_field_name)
        if doc_id is None:
            doc_id = file_name + "-" + str(i)
        ids.append(doc_id)

    return {"texts": texts, "metadatas": metadatas, "ids": ids}
