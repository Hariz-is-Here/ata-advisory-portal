import csv
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from portal import documents, service, settings
from portal.db import open_pool
from portal.language import detect
from portal.llm import AI, ModelError


def is_right(row, document, page):
    return document.startswith(row["document"]) and str(page) in row["pages"].split()


def check_search(conn, ai, row):
    hits = documents.search(conn, ai, row["question"])
    places = [position for position, hit in enumerate(hits, start=1) if is_right(row, hit["document"], hit["page_no"])]
    shown = ", ".join(f"{hit['document'][:14]} p.{hit['page_no']}" for hit in hits)
    return bool(places), f"right page at {places or 'none'} of: {shown}"


def check_answer(conn, ai, row):
    language = detect(row["question"])
    result = service.answer_question(conn, ai, row["question"], language)
    if result["outcome"] != "answered":
        return not row["document"] and result["outcome"] in ("not_found", "refused"), f"{result['outcome']} {result.get('reason', '')}".strip()
    cited = [(source["document"], source["page"]) for source in result["sources"]]
    good = bool(row["document"]) and all(is_right(row, *place) for place in cited)
    good = good and bool(re.search(row["answer_has"], result["answer"], re.I)) and detect(result["answer"]) == language
    places = "; ".join(f"{document[:14]} p.{page}" for document, page in cited)
    return good, f"{result['answer']} [{places}]"


def main():
    config = settings.load()
    ai = AI(config)
    pool = open_pool(config.database_url)
    mode = sys.argv[1] if sys.argv[1:] else "answers"
    wanted = set(sys.argv[2:])
    with open(HERE / {"new": "new_questions.csv", "last": "last_questions.csv"}.get(mode, "questions.csv"), encoding="utf-8", newline="") as file:
        rows = [row for row in csv.DictReader(file) if not wanted or row["id"] in wanted]
    if mode == "search":
        rows = [row for row in rows if row["document"]]
    check = check_search if mode == "search" else check_answer

    def run(row):
        for wait in (30, 30, 0):
            started = time.perf_counter()
            try:
                with pool.connection() as conn:
                    good, got = check(conn, ai, row)
            except ModelError as error:
                good, got = False, str(error)
            if not got.startswith("RateLimitError"):
                break
            time.sleep(wait)
        return row, good, got, time.perf_counter() - started

    print(f"Model: {ai.model}, search: {ai.embedding_model}")
    results = []
    with ThreadPoolExecutor(1 if config.provider == "ollama" else 4) as workers:
        for row, good, got, seconds in workers.map(run, rows):
            results.append(good)
            print(f"{'ok  ' if good else 'MISS'} {row['id']} {seconds:5.1f}s {row['question']}\n       {got}", flush=True)
    print(f"{sum(results)} of {len(results)} as expected")
    pool.close()


if __name__ == "__main__":
    main()
