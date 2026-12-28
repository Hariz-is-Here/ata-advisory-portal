import csv
import io
import os
import time
from datetime import datetime, timedelta, timezone

import httpx
import streamlit as st
from wording import WORDS

API = os.environ.get("API_URL", "http://127.0.0.1:8600")
COLOURS = {"strong": "green", "partial": "orange", "weak": "red"}
NAMES = {"en": "English", "ms": "Bahasa Melayu"}
OUTCOMES = {"answered_count": ("answered", "recommended"), "not_found_count": ("not_found",), "refused_count": ("refused",)}
MALAYSIA = timezone(timedelta(hours=8))
EXAMPLES = {
    "ask": {
        "en": ["What are the seven AI principles in the AIGE guidelines?", "What share of GDP should the digital economy contribute under MyDIGITAL?"],
        "ms": ["Apakah tujuh prinsip etika AI untuk sektor awam?", "Bilakah semua agensi perlu menyediakan pembayaran tanpa tunai?"],
    },
    "need": {
        "en": ["We need to deliver medicine across 3 floors of a hospital.", "We have thousands of old scanned files and nobody can find anything."],
        "ms": ["Kami perlu mengurus giliran dan janji temu pelawat dengan SMS.", "Kami mahu gunakan robot."],
    },
}

st.set_page_config(page_title="ATA AI Advisory Portal", page_icon=":material/account_balance:", layout="centered")


def t(key: str) -> str:
    return WORDS[key][st.session_state.get("language", "en")]


def call(method: str, path: str, **options):
    session = st.session_state.get("session")
    headers = {"Authorization": f"Bearer {session['token']}"} if session else {}
    try:
        reply = httpx.request(method, API + path, headers=headers, timeout=900, **options)
    except httpx.HTTPError:
        st.error(t("no_api"))
        return None
    if reply.status_code == 401 and session:
        st.session_state.clear()
        st.rerun()
    if reply.is_error:
        detail = reply.json().get("detail") if "json" in reply.headers.get("content-type", "") else None
        st.error(detail if isinstance(detail, str) else t("did_not_work"))
        return None
    return reply.json() if reply.content else True


def show_examples(kind: str, key: str) -> None:
    def use(text: str) -> None:
        st.session_state[key] = text

    st.caption(t("examples"))
    for number, text in enumerate(EXAMPLES[kind][st.session_state.get("language", "en")]):
        st.button(text, key=f"{kind}{number}", on_click=use, args=(text,), icon=":material/lightbulb:")


def sign_in_page():
    st.caption("AGENSI TEKNOLOGI AWAM (ATA)")
    st.title("AI Advisory Portal")
    st.write(t("tagline"))
    for tab, key, path in zip(st.tabs([t("sign_in"), t("sign_up")]), ("sign_in", "sign_up"), ("/login", "/signup")):
        with tab, st.form(key):
            username = st.text_input(t("username"))
            password = st.text_input(t("password"), type="password")
            if st.form_submit_button(t(key), type="primary", width="stretch"):
                session = call("POST", path, json={"username": username, "password": password})
                if session:
                    st.session_state.session = session
                    st.rerun()


def local_time(text: str) -> str:
    return datetime.fromisoformat(text).astimezone(MALAYSIA).strftime("%d %b %Y, %H:%M")


def show_message(result: dict) -> None:
    show = {"error": st.error, "refused": st.warning, "not_found": st.info}.get(result["outcome"], st.write)
    show(result["answer"])
    if result.get("problem"):
        st.caption(result["problem"])


def ask_page():
    st.header(t("ask"))
    st.caption(t("ask_hint"))
    documents = call("GET", "/documents") or []
    ready = [document["name"] for document in documents if document["status"] == "ready"]
    with st.expander(t("available")):
        st.markdown("\n".join(f"- {name}" for name in ready) or t("none"))
    show_examples("ask", "question_text")
    with st.form("ask"):
        question = st.text_area(t("question"), max_chars=1000, key="question_text")
        sent = st.form_submit_button(t("send"), type="primary", icon=":material/search:")
    if sent and question.strip():
        with st.spinner(t("reading")):
            result = call("POST", "/ask", json={"question": question, "screen_language": st.session_state.get("language", "en")})
        st.session_state.answer = (question, result) if result else None
    if st.session_state.get("answer"):
        question, result = st.session_state.answer
        with st.chat_message("user"):
            st.text(question)
        with st.chat_message("assistant", avatar=":material/account_balance:"):
            show_message(result)
        if result["sources"]:
            st.subheader(t("sources"))
        for source in result["sources"]:
            with st.container(border=True):
                printed = source["printed_page"]
                extra = f" ({t('printed')} {printed})" if printed and printed != source["page"] else ""
                st.markdown(f":material/description: **{source['document']}**")
                st.markdown(f":primary-badge[{t('page')} {source['page']}{extra}]")
                st.caption(f"“{source['quote']}”")


def show_pick(number: int, pick: dict) -> None:
    with st.container(border=True):
        st.markdown(f"### {number}. {pick['name']} :{COLOURS[pick['fit']]}-badge[{t(pick['fit'])}]")
        st.caption(f"{pick['id']} · {pick['category']} · {pick['setting']} · {pick['languages']}")
        st.write(pick["reason"])
        if pick["problems"]:
            st.markdown(f"**{t('check')}:** {', '.join(pick['problems'])}")
        if pick["note"]:
            st.markdown(f":material/info: {pick['note']}")
        facts = [
            f"{t('price')}: RM {pick['price_rm']}",
            f"{t('lead')}: {pick['lead_weeks']} {t('weeks')}",
            f"{t('payload')}: {pick['payload_kg']:g} kg",
            f"{t('runtime')}: {pick['runtime_h']:g} h",
            f"{t('lift')}: {t('yes' if pick['lift'] else 'no')}",
        ]
        st.caption(" · ".join(facts))


def recommend_page():
    st.header(t("recommend"))
    st.caption(t("need_hint"))
    waiting = st.session_state.get("waiting")
    if waiting:
        st.text(waiting["need"])
        st.info(waiting["asked"])
    else:
        show_examples("need", "need_text")
    with st.form("need", clear_on_submit=True):
        text = st.text_area(t("reply") if waiting else t("need"), max_chars=1000, key="reply_text" if waiting else "need_text")
        sent = st.form_submit_button(t("find"), type="primary", icon=":material/search:")
    if waiting and st.button(t("again")):
        st.session_state.waiting = None
        st.rerun()
    if sent and text.strip():
        body = {**waiting, "reply": text} if waiting else {"need": text}
        body["screen_language"] = st.session_state.get("language", "en")
        with st.spinner(t("choosing")):
            result = call("POST", "/recommend", json=body)
        if result:
            clarify = result["outcome"] == "clarify"
            st.session_state.waiting = {"need": text, "asked": result["answer"]} if clarify else None
            st.session_state.picks = None if clarify else (f"{waiting['need']}\n{text}" if waiting else text, result)
            st.rerun()
    if st.session_state.get("picks") and not waiting:
        need, result = st.session_state.picks
        with st.chat_message("user"):
            st.text(need)
        if result["outcome"] == "recommended":
            for number, pick in enumerate(result["picks"], start=1):
                show_pick(number, pick)
        else:
            show_message(result)


def documents_page():
    st.header(t("documents"))
    st.caption(t("documents_hint"))
    with st.form("upload", clear_on_submit=True):
        file = st.file_uploader("PDF", type="pdf")
        name = st.text_input(t("shown_name"), placeholder=t("name_hint"))
        if st.form_submit_button(t("upload"), type="primary", icon=":material/upload:") and file:
            with st.spinner(t("reading_pdf")):
                call("POST", "/documents", files={"file": (file.name, file.getvalue(), "application/pdf")}, data={"name": name})
    documents = call("GET", "/documents") or []
    if not documents:
        st.info(t("none"))
    for document in documents:
        with st.container(border=True):
            left, right = st.columns([4, 1])
            left.markdown(f":material/description: **{document['name']}**")
            colour = {"ready": "green", "indexing": "orange", "failed": "red"}[document["status"]]
            left.markdown(f":{colour}-badge[{t(document['status'])}] :gray-badge[{document['page_count']} {t('pages')}] :gray-badge[{NAMES[document['language']]}]")
            left.caption(f"{t('uploaded_by')} {document['uploaded_by']}, {local_time(document['uploaded_at'])}")
            if document["empty_pages"]:
                left.caption(f"{t('no_text')}: {document['empty_pages']}")
            if document["problem"]:
                left.error(document["problem"])
            if document["needs_reindex"] and right.button(t("index_again"), key=f"index{document['id']}"):
                call("POST", f"/documents/{document['id']}/reindex")
                st.rerun()
            with right.popover(t("delete"), key=f"popover{document['id']}"):
                st.write(t("delete_warning"))
                if st.button(t("delete_yes"), key=f"delete{document['id']}"):
                    call("DELETE", f"/documents/{document['id']}")
                    st.rerun()
    if any(document["status"] == "indexing" for document in documents):
        st.caption(t("indexing_wait"))
        time.sleep(3)
        st.rerun()


def as_csv(table: list[dict]) -> bytes:
    file = io.StringIO()
    writer = csv.DictWriter(file, list(table[0]))
    writer.writeheader()
    safe = [{key: f"'{value}" if isinstance(value, str) and value[:1] in "=+-@" and value else value for key, value in row.items()} for row in table]
    writer.writerows(safe)
    return file.getvalue().encode("utf-8-sig")


def log_page():
    st.header(t("log"))
    st.caption(t("log_hint"))
    rows = call("GET", "/logs", params={"limit": 1000}) or []
    if not rows:
        st.info(t("log_empty"))
        return
    counts = [("total", len(rows))] + [(key, sum(row["outcome"] in outcomes for row in rows)) for key, outcomes in OUTCOMES.items()]
    for column, (key, count) in zip(st.columns(len(counts)), counts):
        column.metric(t(key), count, border=True)
    left, right = st.columns(2)
    outcomes = left.multiselect(t("outcome"), sorted({row["outcome"] for row in rows}), placeholder=t("all"))
    users = right.multiselect(t("user"), sorted({row["username"] for row in rows}), placeholder=t("all"))
    table = [
        {
            t("time"): local_time(row["asked_at"]),
            t("user"): row["username"],
            t("feature"): row["kind"],
            t("outcome"): row["outcome"],
            t("question_short"): row["question"],
            t("answer"): row["answer"],
            t("sources"): "; ".join(f"{source['document']} p.{source['page']}" if "document" in source else source["name"] for source in row["sources"]),
            t("model"): row["model"],
            t("seconds"): float(row["seconds"]),
        }
        for row in rows
        if (not outcomes or row["outcome"] in outcomes) and (not users or row["username"] in users)
    ]
    st.dataframe(table, hide_index=True)
    if table:
        st.download_button(t("download"), as_csv(table), "query-log.csv", "text/csv", icon=":material/download:")


with st.sidebar:
    st.markdown("### :material/account_balance: ATA AI Advisory Portal")
    st.radio("Language", ["en", "ms"], format_func=NAMES.get, key="language", horizontal=True, label_visibility="collapsed")

session = st.session_state.get("session")
if not session:
    sign_in_page()
else:
    pages = {"ask": ask_page, "recommend": recommend_page}
    if session["role"] == "admin":
        pages |= {"documents": documents_page, "log": log_page}
    with st.sidebar:
        st.markdown(f":material/person: **{session['username']}** :primary-badge[{t(session['role'])}]")
        chosen = st.radio("Page", list(pages), format_func=t, label_visibility="collapsed")
        if st.button(t("sign_out"), icon=":material/logout:"):
            call("POST", "/logout")
            st.session_state.clear()
            st.rerun()
    pages[chosen]()
