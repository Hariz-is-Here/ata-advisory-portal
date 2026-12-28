import json
import time

import openai
from openai import OpenAI

from portal.settings import ROOT, VECTOR_SIZE, Settings

PROMPTS = ROOT / "prompts"
BATCH = 16
CRASH_WAITS = (2, 5, 0)


class ModelError(RuntimeError):
    pass


def object_schema(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


class AI:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.model = settings.model
        self.embedding_model = settings.embedding_model
        local = settings.provider == "ollama"
        self.passages = 8 if local else 20
        self.client = OpenAI(base_url=settings.base_url, api_key=settings.api_key, timeout=180 if local else 20, max_retries=3)
        self.search_client = OpenAI(base_url=settings.search_url, api_key=settings.search_key, timeout=180, max_retries=3)

    def ask(self, prompt: str, content: str, schema: dict) -> dict:
        local = self.settings.provider == "ollama"
        options = {"temperature": 0, "presence_penalty": 0, "reasoning_effort": "none"} if local else {"reasoning_effort": "low"}
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": (PROMPTS / f"{prompt}.md").read_text(encoding="utf-8")},
                    {"role": "user", "content": content},
                ],
                response_format={"type": "json_schema", "json_schema": {"name": prompt, "strict": not local, "schema": schema}},
                max_completion_tokens=3000,
                **options,
            )
            data = json.loads(response.choices[0].message.content or "")
        except openai.OpenAIError as error:
            raise ModelError(f"{type(error).__name__} from {self.settings.provider}") from error
        except (ValueError, IndexError) as error:
            raise ModelError("The model did not return valid JSON") from error
        if not isinstance(data, dict) or any(key not in data for key in schema["required"]):
            raise ModelError("The model left out part of its answer")
        return data

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        options = {} if self.settings.local_search else {"dimensions": VECTOR_SIZE}
        for wait in CRASH_WAITS:
            try:
                reply = self.search_client.embeddings.create(model=self.embedding_model, input=texts, encoding_format="float", **options)
                return [item.embedding for item in reply.data]
            except openai.BadRequestError:
                if not self.settings.local_search or not wait:
                    raise
                time.sleep(wait)

    def embed(self, texts: list[str]) -> list[str]:
        place = "ollama" if self.settings.local_search else self.settings.provider
        vectors = []
        try:
            for start in range(0, len(texts), BATCH):
                vectors += self.embed_batch(texts[start : start + BATCH])
        except openai.OpenAIError as error:
            raise ModelError(f"{type(error).__name__} from {place}") from error
        if any(len(vector) != VECTOR_SIZE for vector in vectors):
            raise ModelError(f"The embedding model must give {VECTOR_SIZE} numbers per text")
        return ["[" + ",".join(f"{number:.6f}" for number in vector) + "]" for vector in vectors]
