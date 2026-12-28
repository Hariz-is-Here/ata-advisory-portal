import json
import time

import httpx
import openai
from openai import OpenAI

from portal.settings import ROOT, VECTOR_SIZE, Settings

PROMPTS = ROOT / "prompts"
BATCH = 16
CRASH_WAITS = (2, 5, 0)
OLLAMA_CONTEXT = 8192
MAX_ANSWER = 1500


class ModelError(RuntimeError):
    pass


def explain(error: Exception, place: str, model: str) -> str:
    if place == "ollama":
        status = getattr(getattr(error, "response", None), "status_code", None)
        if status == 404:
            return f"Ollama doesn't have the model {model} yet. Run this on the computer with Ollama: ollama pull {model}"
        if isinstance(error, httpx.ConnectError) or type(error) is openai.APIConnectionError:
            return "The portal can't reach Ollama. Check that Ollama is running. The README has the fix for Linux."
        if isinstance(error, (httpx.TimeoutException, openai.APITimeoutError)):
            return "Ollama took too long. The computer may be too small for this model or busy with something else."
    return f"{type(error).__name__} from {place}"


def object_schema(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


class AI:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.model
        self.embedding_model = settings.embedding_model
        self.local = settings.provider == "ollama"
        self.pages, self.room = (6, 18000) if self.local else (10, 50000)
        self.client = httpx.Client(timeout=300) if self.local else OpenAI(base_url=settings.base_url, api_key=settings.api_key, timeout=20, max_retries=3)
        self.search_client = OpenAI(base_url=settings.search_url, api_key=settings.search_key, timeout=180, max_retries=3)

    def ask(self, prompt: str, content: str, schema: dict) -> dict:
        messages = [
            {"role": "system", "content": (PROMPTS / f"{prompt}.md").read_text(encoding="utf-8")},
            {"role": "user", "content": content},
        ]
        try:
            text = self.ask_ollama(messages, schema) if self.local else self.ask_cloud(prompt, messages, schema)
            data = json.loads(text or "")
        except (openai.OpenAIError, httpx.HTTPError) as error:
            raise ModelError(explain(error, self.settings.provider, self.model)) from error
        except (ValueError, IndexError, KeyError) as error:
            raise ModelError("The model did not return valid JSON") from error
        if not isinstance(data, dict) or any(key not in data for key in schema["required"]):
            raise ModelError("The model left out part of its answer")
        return data

    def ask_cloud(self, prompt: str, messages: list[dict], schema: dict) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=messages,
            response_format={"type": "json_schema", "json_schema": {"name": prompt, "strict": True, "schema": schema}},
            max_completion_tokens=3000,
            reasoning_effort="low",
        )
        return response.choices[0].message.content

    def ask_ollama(self, messages: list[dict], schema: dict) -> str:
        body = {
            "model": self.model,
            "messages": messages,
            "format": schema,
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "presence_penalty": 0, "num_ctx": OLLAMA_CONTEXT, "num_predict": MAX_ANSWER},
        }
        for wait in CRASH_WAITS:
            response = self.client.post(self.settings.base_url.removesuffix("/v1") + "/api/chat", json=body)
            if response.status_code < 500 or not wait:
                break
            time.sleep(wait)
        response.raise_for_status()
        return response.json()["message"]["content"]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        options = {} if self.settings.local_search else {"dimensions": VECTOR_SIZE}
        for wait in CRASH_WAITS:
            try:
                reply = self.search_client.embeddings.create(model=self.embedding_model, input=texts, encoding_format="float", **options)
                vectors = [item.embedding for item in reply.data]
                if all(any(vector) for vector in vectors):
                    return vectors
            except openai.BadRequestError:
                if not self.settings.local_search or not wait:
                    raise
            time.sleep(wait)
        raise ModelError("The search model gave empty results. Please index the document again.")

    def embed(self, texts: list[str]) -> list[str]:
        place = "ollama" if self.settings.local_search else self.settings.provider
        vectors = []
        try:
            for start in range(0, len(texts), BATCH):
                vectors += self.embed_batch(texts[start : start + BATCH])
        except openai.OpenAIError as error:
            raise ModelError(explain(error, place, self.embedding_model)) from error
        if any(len(vector) != VECTOR_SIZE for vector in vectors):
            raise ModelError(f"The embedding model must give {VECTOR_SIZE} numbers per text")
        return ["[" + ",".join(f"{number:.6f}" for number in vector) + "]" for vector in vectors]
