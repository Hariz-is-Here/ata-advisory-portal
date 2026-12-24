import hashlib
import re
from collections import Counter

import pypdfium2
from psycopg.errors import UniqueViolation

from portal.language import detect
from portal.llm import AI, ModelError

MAX_BYTES = 60 * 1024 * 1024
CHUNK_SIZE = 900
OVERLAP = 150
MIN_PAGE_TEXT = 20
CANDIDATES = 15
KEEP = 8
RRF_K = 60
SAME_LANGUAGE_BONUS = 0.002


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
        found = {int(line) for line in lines[:2] + lines[-2:] if re.fullmatch(r"\d{1,3}", line)}
        votes.update(value - number for value in found)
    if not votes:
        return None
    offset, count = votes.most_common(1)[0]
    return offset if count >= 3 and count >= len(pages) * 0.4 else None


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
        raise DocumentError("The file is larger than 60 MB.")
    if not data.startswith(b"%PDF-"):
        raise DocumentError("Only PDF files can be uploaded.")
    pages = read_pages(data)
    empty = sum(len(page) < MIN_PAGE_TEXT for page in pages)
    if empty == len(pages):
        raise DocumentError("No text could be read from this PDF. It looks like a scan, which this portal can't read yet.")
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


def search(conn, ai: AI, question: str, language: str) -> list[dict]:
    vector = ai.embed([question])[0]
    ready = "d.status = 'ready' and d.embedding_model = %(model)s"
    columns = "c.id, c.text, c.page_no, p.printed_no, d.name as document, d.language"
    tables = "chunks c join documents d on d.id = c.document_id join pages p on p.document_id = c.document_id and p.page_no = c.page_no"
    words = [word for word in re.findall(r"\w+", question.lower()) if len(word) > 2]
    values = {"vector": vector, "model": ai.embedding_model, "limit": CANDIDATES, "words": " | ".join(words)}
    by_meaning = conn.execute(
        f"select {columns} from {tables} where {ready} order by c.embedding <=> %(vector)s::vector limit %(limit)s", values
    ).fetchall()
    by_words = []
    if words:
        by_words = conn.execute(
            f"""select {columns} from {tables}, to_tsquery('simple', %(words)s) wanted
                where {ready} and c.words @@ wanted order by ts_rank_cd(c.words, wanted, 1) desc, c.id limit %(limit)s""",
            values,
        ).fetchall()
    scores, found = Counter(), {}
    for results in (by_meaning, by_words):
        for rank, row in enumerate(results, start=1):
            found[row["id"]] = row
            scores[row["id"]] += 1 / (RRF_K + rank)
    for row in found.values():
        if row["language"] == language:
            scores[row["id"]] += SAME_LANGUAGE_BONUS
    return [found[chunk_id] for chunk_id, _ in scores.most_common(KEEP)]
