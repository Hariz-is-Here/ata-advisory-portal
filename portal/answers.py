import unicodedata

from portal import documents
from portal.language import NAMES
from portal.llm import AI, object_schema

MIN_QUOTE = 15
SCHEMA = object_schema(
    found={"type": "boolean"},
    answer={"type": "string"},
    citations={
        "type": "array",
        "items": object_schema(passage={"type": "integer"}, quote={"type": "string"}),
    },
)
TRY_AGAIN = (
    "\n\nYour last answer had no quote that matches the passages word for word. "
    "Copy each quote exactly from one passage, or set found to false if the passages do not answer the question."
)


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(letter for letter in text if letter.isalnum())


def check_citations(citations: list[dict], passages: list[dict]) -> list[dict]:
    good = []
    for citation in citations:
        quote = plain(citation["quote"])
        if len(quote) < MIN_QUOTE:
            continue
        named = citation["passage"] - 1
        order = sorted(range(len(passages)), key=lambda position: position != named)
        match = next((passages[position] for position in order if quote in plain(passages[position]["text"])), None)
        if match is None:
            continue
        source = {"document": match["document"], "page": match["page_no"], "printed_page": match["printed_no"], "quote": citation["quote"].strip()}
        if all((source["document"], source["page"]) != (other["document"], other["page"]) for other in good):
            good.append(source)
    return good


def answer(conn, ai: AI, question: str, language: str) -> dict | None:
    passages = documents.search(conn, ai, question, language)
    if not passages:
        return None
    listed = "\n\n".join(
        f'<passage number="{number}" document="{passage["document"]}" page="{passage["page_no"]}">\n{passage["text"]}\n</passage>'
        for number, passage in enumerate(passages, start=1)
    )
    content = f"{listed}\n\nQuestion: {question}\n\nWrite the answer in {NAMES[language]}."
    for extra in ("", TRY_AGAIN):
        reply = ai.ask("answer", content + extra, SCHEMA)
        if not reply["found"] or not reply["answer"].strip():
            return None
        sources = check_citations(reply["citations"], passages)
        if sources:
            return {"answer": reply["answer"].strip(), "sources": sources}
    return None
