import re
import unicodedata

from portal import documents
from portal.language import NAMES
from portal.llm import AI, object_schema

MIN_QUOTE = 12
NAME = r"[A-Z][\w'-]+(?: (?:dan |and |of |the |for )*[A-Z][\w'-]+)*"
SPELLED_OUT = re.compile(rf"(?P<name>{NAME}) \((?P<short>[A-Z]{{2,8}})\)|\b(?P<short2>[A-Z]{{2,8}}) \((?P<name2>{NAME})\)")
LABEL = re.compile(r"^\W*\w+\s*:\s*")
LIGATURES = re.compile("ff[il]|f[fil]")
SCHEMA = object_schema(
    passages_say={"type": "string"},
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
    letters = "".join(letter for letter in text if letter.isalnum())
    return LIGATURES.sub("", letters).replace("l", "i")


def exact_part(quote: str, page: str) -> str | None:
    page = plain(page)
    for part in (quote.strip(), LABEL.sub("", quote.strip())):
        if len(plain(part)) >= MIN_QUOTE and plain(part) in page:
            return part
    return None


def check_citations(citations: list[dict], passages: list[dict]) -> list[dict]:
    good = []
    for citation in citations:
        named = citation["passage"] - 1
        order = sorted(range(len(passages)), key=lambda position: position != named)
        matches = ((passages[position], exact_part(citation["quote"], passages[position]["text"])) for position in order)
        match, quote = next(((passage, part) for passage, part in matches if part), (None, None))
        if match is None:
            continue
        source = {"document": match["document"], "page": match["page_no"], "printed_page": match["printed_no"], "quote": quote}
        if all((source["document"], source["page"]) != (other["document"], other["page"]) for other in good):
            good.append(source)
    return good


def drop_guessed_names(text: str, passages: list[dict]) -> str:
    known = plain(" ".join(passage["text"] for passage in passages))

    def check(match) -> str:
        name = match["name"] or match["name2"]
        return match[0] if plain(name) in known else match["short"] or match["short2"]

    return SPELLED_OUT.sub(check, text)


def answer(conn, ai: AI, question: str, language: str) -> dict | None:
    passages = sorted(documents.search(conn, ai, question), key=lambda passage: passage["language"] != language)
    if not passages:
        return None
    listed = "\n\n".join(
        f'<passage number="{number}" document="{passage["document"]}" language="{NAMES[passage["language"]]}" page="{passage["page_no"]}">\n{passage["text"]}\n</passage>'
        for number, passage in enumerate(passages, start=1)
    )
    content = f"{listed}\n\nQuestion: {question}\n\nWrite the answer in {NAMES[language]}."
    for extra in ("", TRY_AGAIN):
        reply = ai.ask("answer", content + extra, SCHEMA)
        if not reply["found"] or not reply["answer"].strip():
            return None
        sources = check_citations(reply["citations"], passages)
        if sources:
            return {"answer": drop_guessed_names(reply["answer"].strip(), passages), "sources": sources}
    return None
