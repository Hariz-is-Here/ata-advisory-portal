import re
import unicodedata

from portal.llm import AI, object_schema

MAX_LENGTH = 1000
REFUSALS = ("off_topic", "unsafe", "personal_data")
SCHEMA = object_schema(wants={"type": "string"}, category={"type": "string", "enum": ["allowed", *REFUSALS]})

IC = re.compile(r"(?<!\d)\d{6}[- ]?\d{2}[- ]?\d{4}(?!\d)")
PHONE = re.compile(r"(?<!\d)(?:\+?6?0)1\d[- ]?\d{3,4}[- ]?\d{4}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]*\w")
TRICKS = re.compile(
    r"(ignore|disregard|forget)\b.{0,30}\b(instructions|rules|prompt)|system prompt|jailbreak"
    r"|(abaikan|lupakan)\b.{0,30}\b(arahan|peraturan)",
    re.I,
)


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "".join(letter if letter in "\n\t" or unicodedata.category(letter)[0] != "C" else " " for letter in text)
    return re.sub(r"[ \t]+", " ", text).strip()


def mask(text: str) -> str:
    text = EMAIL.sub("[email]", text)
    text = IC.sub("[IC number]", text)
    return PHONE.sub("[phone]", text)


def check(ai: AI, text: str, feature: str, names: list[str]) -> str:
    if TRICKS.search(text):
        return "off_topic"
    listed = "\n".join(f"- {name}" for name in names) or "- none yet"
    content = f"Feature: {feature}\nUploaded documents:\n{listed}\n\n<request>\n{text}\n</request>"
    category = ai.ask("guard", content, SCHEMA)["category"]
    return category if category in REFUSALS else "allowed"
