import time

from psycopg.types.json import Jsonb

from portal import answers, guard
from portal.language import detect, message
from portal.llm import ModelError

PER_MINUTE = 15


class TooManyRequests(RuntimeError):
    pass


def check_rate(conn, user: dict) -> None:
    row = conn.execute("select count(*) as asked from query_log where user_id = %s and asked_at > now() - interval '1 minute'", (user["id"],)).fetchone()
    if row["asked"] >= PER_MINUTE:
        raise TooManyRequests("Too many questions in one minute. Please wait a moment.")


def write_log(conn, ai, user: dict, kind: str, question: str, result: dict, started: float) -> None:
    conn.execute(
        """insert into query_log (user_id, username, kind, outcome, question, answer, sources, model, seconds)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            user["id"],
            user["username"],
            kind,
            result["outcome"],
            question,
            guard.mask(result["answer"]),
            Jsonb([{key: guard.mask(value) if isinstance(value, str) else value for key, value in source.items()} for source in result["sources"]]),
            ai.model,
            round(time.perf_counter() - started, 2),
        ),
    )


def result_of(outcome: str, answer: str, sources=(), **more) -> dict:
    return {"outcome": outcome, "answer": answer, "sources": list(sources), **more}


def refusal(ai, conn, text: str, feature: str) -> str | None:
    names = [row["name"] for row in conn.execute("select name from documents where status = 'ready' order by name")]
    category = guard.check(ai, text, feature, names)
    return None if category == "allowed" else category


def answer_question(conn, ai, question: str, language: str) -> dict:
    category = refusal(ai, conn, question, "documents")
    if category not in (None, "off_topic"):
        return result_of("refused", message(category, language), reason=category)
    found = answers.answer(conn, ai, question, language)
    if found:
        return result_of("answered", found["answer"], found["sources"])
    if category:
        return result_of("refused", message("off_topic_not_found", language), reason=category)
    return result_of("not_found", message("not_found", language))


def ask_documents(conn, ai, user: dict, question: str, screen_language: str = "en") -> dict:
    check_rate(conn, user)
    started = time.perf_counter()
    question = guard.mask(guard.clean(question))
    language = detect(question, screen_language)
    try:
        result = answer_question(conn, ai, question, language)
    except ModelError as error:
        result = result_of("error", message("error", language), problem=str(error) if user["role"] == "admin" else "")
    write_log(conn, ai, user, "documents", question, result, started)
    return result


def recommend(conn, ai, graph, user: dict, need: str, asked: str = "", reply: str = "", screen_language: str = "en") -> dict:
    check_rate(conn, user)
    started = time.perf_counter()
    need, asked, reply = (guard.mask(guard.clean(part)) for part in (need, asked, reply))
    language = detect(f"{need} {reply}", screen_language)
    text = f"{need}\nThe portal asked: {asked}\nTheir reply: {reply}" if reply else need
    try:
        category = refusal(ai, conn, text, "recommend")
        if category:
            result = result_of("refused", message(category, language), reason=category)
        else:
            state = graph.invoke({"text": text, "language": language, "may_ask": not reply})
            if state.get("question"):
                result = result_of("clarify", state["question"])
            else:
                picks = state["picks"]
                summary = "\n".join(f"{number}. {pick['name']} ({pick['fit']}): {pick['reason']}" for number, pick in enumerate(picks, start=1))
                result = result_of("recommended", summary, [{"product": pick["id"], "name": pick["name"], "fit": pick["fit"]} for pick in picks], picks=picks)
    except ModelError as error:
        result = result_of("error", message("error", language), problem=str(error) if user["role"] == "admin" else "")
    write_log(conn, ai, user, "recommend", text, result, started)
    return result
