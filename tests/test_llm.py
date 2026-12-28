from dataclasses import replace
from types import SimpleNamespace

import httpx
import openai
import pytest

from portal import llm


def search_that_fails(times, vector):
    calls = []

    def create(**options):
        calls.append(options)
        if len(calls) <= times:
            request = httpx.Request("POST", "http://127.0.0.1")
            raise openai.BadRequestError("crashed", response=httpx.Response(400, request=request), body=None)
        return SimpleNamespace(data=[SimpleNamespace(embedding=vector) for _ in options["input"]])

    return SimpleNamespace(embeddings=SimpleNamespace(create=create)), calls


@pytest.fixture
def local_ai(config, monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)
    return llm.AI(replace(config, local_search=True))


def test_search_model_that_crashes_once_is_tried_again(local_ai):
    local_ai.search_client, calls = search_that_fails(1, [0.5] * llm.VECTOR_SIZE)
    assert len(local_ai.embed(["one", "two"])) == 2
    assert len(calls) == 2


def test_search_model_that_keeps_crashing_gives_a_model_error(local_ai):
    local_ai.search_client, calls = search_that_fails(9, [])
    with pytest.raises(llm.ModelError):
        local_ai.embed(["one"])
    assert len(calls) == 3


def test_cloud_bad_request_is_not_repeated(config):
    ai = llm.AI(replace(config, local_search=False))
    ai.search_client, calls = search_that_fails(9, [])
    with pytest.raises(llm.ModelError):
        ai.embed(["one"])
    assert len(calls) == 1
