import hashlib
import re
import textwrap
from collections import Counter

import pypdfium2
from psycopg.errors import UniqueViolation

from portal.language import COMMON_WORDS, detect
from portal.llm import AI, ModelError

MAX_BYTES = 300 * 1024 * 1024
CHUNK_SIZE = 600
OVERLAP = 100
MIN_PAGE_TEXT = 20
CANDIDATES = 30
BY_RARE_WORDS = """
with weights as (
    select word, ln((select count(*) from chunks)::float / count(*)) as weight
    from unnest(%(words)s::text[]) as word join chunks c on c.words @@ word::tsquery
    group by word
)
select c.id, c.document_id, c.page_no
from chunks c join documents d on d.id = c.document_id join weights w on c.words @@ w.word::tsquery
where d.status = 'ready' and d.embedding_model = %(model)s
group by c.id
order by sum(w.weight) desc, c.id
limit %(limit)s
"""
PAGE = """
select p.text, p.page_no, p.printed_no, d.name as document, d.language
from pages p join documents d on d.id = p.document_id
where p.document_id = %s and p.page_no = %s
"""
CODE_NAME = re.compile(r"[0-9a-f-]{16,}", re.I)
RRF_K = 60


class DocumentError(ValueError):
    pass


def tidy(text: str) -> str:
    text = text.replace("\x00", "").replace("\ufffe", "-").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def read_pages(data: bytes) -> list[str]:
    try:
        pdf = pypdfium2.PdfDocument(data)
        try:
            return [tidy(page.get_textpage().get_text_bounded()) for page in pdf]
        finally:
            pdf.close()
    except pypdfium2.PdfiumError as error:
        raise DocumentError("This PDF can't be opened. It may be damaged or locked with a password.") from error


def printed_offset(pages: list[str]) -> int | None:
    votes = Counter()
    for number, text in enumerate(pages, start=1):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        found = {int(number) for line in lines[:2] + lines[-2:] for number in re.findall(r"^\d{1,3}(?=\s|$)|(?<=\s)\d{1,3}$", line)}
        votes.update(value - number for value in found)
    if not votes:
        return None
    offset, count = votes.most_common(1)[0]
    return offset if count >= 3 and count >= len(pages) * 0.4 else None


def title_from(pages: list[str]) -> str:
    first = next(page for page in pages if len(page) >= MIN_PAGE_TEXT)
    return textwrap.shorten(" ".join(first.split()), 80, placeholder="")


def split_page(text: str) -> list[str]:
    pieces = []
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        if end < len(text):
            breaks = [match.end() for match in re.finditer(r"[.;:!?]\s|\n", text[start:end])]
            good = [position for position in breaks if position > CHUNK_SIZE // 2]
            end = start + (good[-1] if good else CHUNK_SIZE)
        pieces.append(text[start:end].strip())
        if end >= len(text):
            break
        start = end - OVERLAP
        space = text.find(" ", start, end)
        start = space + 1 if space != -1 else start
    return [piece for piece in pieces if len(piece) >= MIN_PAGE_TEXT]


def add_document(conn, name: str, data: bytes, username: str) -> int:
    name = re.sub(r"\.pdf$", "", re.sub(r"\s+", " ", name).strip(), flags=re.I)[:200]
    if not name:
        raise DocumentError("The document needs a name.")
    if len(data) > MAX_BYTES:
        raise DocumentError("The file is larger than 300 MB.")
    if not data.startswith(b"%PDF-"):
        raise DocumentError("Only PDF files can be uploaded.")
    pages = read_pages(data)
    empty = sum(len(page) < MIN_PAGE_TEXT for page in pages)
    if empty == len(pages):
        raise DocumentError("No text could be read from this PDF. It looks like a scan, which this portal can't read yet.")
    if CODE_NAME.fullmatch(name):
        name = title_from(pages)
    offset = printed_offset(pages)
    try:
        with conn.transaction():
            document_id = conn.execute(
                """insert into documents (name, sha256, language, page_count, empty_pages, uploaded_by)
                   values (%s, %s, %s, %s, %s, %s) returning id""",
                (name, hashlib.sha256(data).hexdigest(), detect(" ".join(pages)), len(pages), empty, username),
            ).fetchone()["id"]
            for number, text in enumerate(pages, start=1):
                printed = number + offset if offset is not None and number + offset > 0 else None
                conn.execute("insert into pages (document_id, page_no, printed_no, text) values (%s, %s, %s, %s)", (document_id, number, printed, text))
    except UniqueViolation as error:
        raise DocumentError("This document, or another one with the same name, is already uploaded.") from error
    return document_id


def index_document(pool, ai: AI, document_id: int) -> None:
    with pool.connection() as conn:
        document = conn.execute("select name from documents where id = %s", (document_id,)).fetchone()
        pages = conn.execute("select page_no, text from pages where document_id = %s order by page_no", (document_id,)).fetchall()
    if document is None:
        return
    pieces = [(page["page_no"], piece) for page in pages for piece in split_page(page["text"])]
    status, problem, vectors = "ready", "", []
    try:
        vectors = ai.embed([f"{document['name']}\n{piece}" for _, piece in pieces])
    except ModelError as error:
        status, problem = "failed", str(error)
    with pool.connection() as conn:
        if not conn.execute("select 1 from documents where id = %s for update", (document_id,)).fetchone():
            return
        if status == "ready":
            conn.execute("delete from chunks where document_id = %s", (document_id,))
            with conn.cursor() as cursor:
                cursor.executemany(
                    "insert into chunks (document_id, page_no, text, embedding) values (%s, %s, %s, %s::vector)",
                    [(document_id, page_no, piece, vector) for (page_no, piece), vector in zip(pieces, vectors)],
                )
        conn.execute("update documents set status = %s, problem = %s, embedding_model = %s where id = %s", (status, problem, ai.embedding_model, document_id))


def list_documents(conn) -> list[dict]:
    return conn.execute(
        """select id, name, language, page_count, empty_pages, status, problem, embedding_model, uploaded_by, uploaded_at
           from documents order by name"""
    ).fetchall()


def named_documents(conn, words: list[str], model: str) -> list[int]:
    rows = conn.execute("select id, name from documents where status = 'ready' and embedding_model = %s", (model,)).fetchall()
    names = {row["id"]: set(re.findall(r"\w+", row["name"].lower())) for row in rows}
    counts = Counter(word for name in names.values() for word in name)
    special = {word for word in words if 0 < counts[word] <= max(1, len(names) // 2)}
    return [document_id for document_id, name in names.items() if name & special]


def search(conn, ai: AI, question: str) -> list[dict]:
    words = [word for word in dict.fromkeys(re.findall(r"\w+", question.lower())) if len(word) > 2 and word not in COMMON_WORDS]
    values = {
        "vector": ai.embed([question])[0],
        "model": ai.embedding_model,
        "limit": CANDIDATES,
        "words": words,
        "named": named_documents(conn, words, ai.embedding_model),
    }
    pieces = """select c.id, c.document_id, c.page_no from chunks c join documents d on d.id = c.document_id
                where d.status = 'ready' and d.embedding_model = %(model)s"""
    by_meaning = "order by c.embedding <=> %(vector)s::vector limit %(limit)s"
    lists = [conn.execute(f"{pieces} and d.language = '{language}' {by_meaning}", values).fetchall() for language in ("en", "ms")]
    if values["named"]:
        lists.append(conn.execute(f"{pieces} and d.id = any(%(named)s) {by_meaning}", values).fetchall())
    lists.append(conn.execute(BY_RARE_WORDS, values).fetchall())
    scores, page_of = Counter(), {}
    for results in lists:
        for rank, row in enumerate(results, start=1):
            page_of[row["id"]] = (row["document_id"], row["page_no"])
            scores[row["id"]] += 1 / (RRF_K + rank)
    best_pages = list(dict.fromkeys(page_of[piece] for piece, _ in scores.most_common()))[: ai.pages]
    return pages_that_fit(conn, best_pages, ai.room)


def pages_that_fit(conn, places: list[tuple], room: int) -> list[dict]:
    chosen, used = [], 0
    for place in places:
        page = conn.execute(PAGE, place).fetchone()
        if page is None:
            continue
        used += len(page["text"])
        if chosen and used > room:
            break
        chosen.append(page)
    return chosen
