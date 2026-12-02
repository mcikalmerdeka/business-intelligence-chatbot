"""Shared test doubles."""

from __future__ import annotations

import pytest
from langchain_core.embeddings import Embeddings
from langchain_core.messages import AIMessage


class FakeChatModel:
    """Return scripted responses and record every invocation."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return AIMessage(content=response)


class FakeEmbeddings(Embeddings):
    """Deterministic embeddings that never touch a provider."""

    def __init__(self):
        self.calls = 0

    def embed_documents(self, texts):
        self.calls += 1
        return [[float(len(text) % 7), 1.0, 0.5, 0.25] for text in texts]

    def embed_query(self, text):
        self.calls += 1
        return [float(len(text) % 7), 1.0, 0.5, 0.25]


@pytest.fixture
def fake_chat_model():
    return FakeChatModel
