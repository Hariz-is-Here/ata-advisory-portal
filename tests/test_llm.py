import json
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


def test_empty_search_numbers_are_never_stored(local_ai):
    local_ai.search_client, calls = search_that_fails(0, [0.0] * llm.VECTOR_SIZE)
    with pytest.raises(llm.ModelError):
        local_ai.embed(["one"])
    assert len(calls) == 3


def test_cloud_bad_request_is_not_repeated(config):
    ai = llm.AI(replace(config, local_search=False))
    ai.search_client, calls = search_that_fails(9, [])
    with pytest.raises(llm.ModelError):
        ai.embed(["one"])
    assert len(calls) == 1


def ollama_that_answers(config, *responses):
    waiting = list(responses)
    sent = []

    def handle(request):
        sent.append(json.loads(request.content))
        reply = waiting.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    ai = llm.AI(replace(config, provider="ollama", base_url="http://127.0.0.1:11434/v1", model="small-model"))
    ai.client = httpx.Client(transport=httpx.MockTransport(handle))
    return ai, sent


GOOD = {"message": {"content": '{"wants": "facts", "category": "allowed"}'}}


def test_ollama_gets_a_fixed_reading_size_and_is_tried_again_after_a_crash(config, monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)
    ai, sent = ollama_that_answers(config, httpx.Response(500), httpx.Response(200, json=GOOD))
    schema = llm.object_schema(wants={"type": "string"}, category={"type": "string"})
    assert ai.ask("guard", "hello", schema)["category"] == "allowed"
    assert len(sent) == 2
    assert sent[0]["options"]["num_ctx"] == llm.OLLAMA_CONTEXT


@pytest.mark.parametrize("reply, advice", [(httpx.Response(404), "ollama pull small-model"), (httpx.ConnectError("refused"), "can't reach Ollama"), (httpx.ReadTimeout("slow"), "took too long")])
def test_ollama_setup_problems_say_what_to_do(config, reply, advice):
    ai, _ = ollama_that_answers(config, reply)
    with pytest.raises(llm.ModelError, match=advice):
        ai.ask("guard", "hello", llm.object_schema(category={"type": "string"}))


def test_only_an_admin_sees_the_model_problem(client, admin, public, ai):
    ai.replies["guard"] = llm.ModelError("The portal can't reach Ollama.")
    assert client.post("/ask", headers=admin, json={"question": "What are the rules?"}).json()["problem"] == "The portal can't reach Ollama."
    assert client.post("/ask", headers=public, json={"question": "What are the rules?"}).json()["problem"] == ""
