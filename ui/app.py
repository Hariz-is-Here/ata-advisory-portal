import os
import time

import httpx
import streamlit as st
from wording import WORDS

API = os.environ.get("API_URL", "http://127.0.0.1:8600")
COLOURS = {"strong": "green", "partial": "orange", "weak": "red"}

st.set_page_config(page_title="ATA AI Advisory Portal", page_icon="🏛️", layout="centered")


def t(key: str) -> str:
    return WORDS[key][st.session_state.get("language", "en")]


def call(method: str, path: str, **options):
    session = st.session_state.get("session")
    headers = {"Authorization": f"Bearer {session['token']}"} if session else {}
    try:
        reply = httpx.request(method, API + path, headers=headers, timeout=400, **options)
    except httpx.HTTPError:
        st.error("The portal's API is not answering. Is it running?")
        return None
    if reply.status_code == 401 and session:
        st.session_state.clear()
        st.rerun()
    if reply.is_error:
        detail = reply.json().get("detail") if "json" in reply.headers.get("content-type", "") else None
        st.error(detail if isinstance(detail, str) else "That didn't work. Check what you typed and try again.")
        return None
    return reply.json() if reply.content else True


def sign_in_page():
    st.title("ATA AI Advisory Portal")
    st.write(t("tagline"))
    for tab, key, path in zip(st.tabs([t("sign_in"), t("sign_up")]), ("sign_in", "sign_up"), ("/login", "/signup")):
        with tab, st.form(key):
            username = st.text_input(t("username"))
            password = st.text_input(t("password"), type="password")
            if st.form_submit_button(t(key), type="primary"):
                session = call("POST", path, json={"username": username, "password": password})
                if session:
                    st.session_state.session = session
                    st.rerun()


def show_message(result: dict) -> None:
    show = {"error": st.error, "refused": st.warning, "not_found": st.info}.get(result["outcome"], st.write)
    show(result["answer"])


def ask_page():
    st.header(t("ask"))
    st.caption(t("ask_hint"))
    documents = call("GET", "/documents") or []
    ready = [document["name"] for document in documents if document["status"] == "ready"]
    with st.expander(t("available")):
        st.markdown("\n".join(f"- {name}" for name in ready) or t("none"))
    with st.form("ask"):
        question = st.text_area(t("question"), max_chars=1000)
        sent = st.form_submit_button(t("send"), type="primary")
    if sent and question.strip():
        with st.spinner(t("reading")):
            result = call("POST", "/ask", json={"question": question})
        st.session_state.answer = (question, result) if result else None
    if st.session_state.get("answer"):
        question, result = st.session_state.answer
        st.markdown("**" + t("question") + "**")
        st.text(question)
        show_message(result)
        if result["sources"]:
            st.subheader(t("sources"))
        for source in result["sources"]:
            with st.container(border=True):
                printed = source["printed_page"]
                extra = f" ({t('printed')} {printed})" if printed and printed != source["page"] else ""
                st.markdown(f"**{source['document']}**, {t('page')} {source['page']}{extra}")
                st.caption(f"“{source['quote']}”")


def show_pick(number: int, pick: dict) -> None:
    with st.container(border=True):
        st.markdown(f"### {number}. {pick['name']} :{COLOURS[pick['fit']]}-badge[{t(pick['fit'])}]")
        st.caption(f"{pick['id']} · {pick['category']} · {pick['setting']} · {pick['languages']}")
        st.write(pick["reason"])
        if pick["problems"]:
            st.markdown(f"**{t('check')}:** {', '.join(pick['problems'])}")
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
    with st.form("need", clear_on_submit=True):
        text = st.text_area(t("reply") if waiting else t("need"), max_chars=1000, key="reply_text" if waiting else "need_text")
        sent = st.form_submit_button(t("find"), type="primary")
    if waiting and st.button(t("again")):
        st.session_state.waiting = None
        st.rerun()
    if sent and text.strip():
        body = {**waiting, "reply": text} if waiting else {"need": text}
        with st.spinner(t("choosing")):
            result = call("POST", "/recommend", json=body)
        if result:
            clarify = result["outcome"] == "clarify"
            st.session_state.waiting = {"need": text, "asked": result["answer"]} if clarify else None
            st.session_state.picks = None if clarify else (f"{waiting['need']}\n{text}" if waiting else text, result)
            st.rerun()
    if st.session_state.get("picks") and not waiting:
        need, result = st.session_state.picks
        st.text(need)
        if result["outcome"] == "recommended":
            for number, pick in enumerate(result["picks"], start=1):
                show_pick(number, pick)
        else:
            show_message(result)


def documents_page():
    st.header(t("documents"))
    with st.form("upload", clear_on_submit=True):
        file = st.file_uploader("PDF", type="pdf")
        name = st.text_input("Name shown in citations", placeholder="Leave empty to use the file name")
        if st.form_submit_button("Upload", type="primary") and file:
            with st.spinner("Reading the PDF"):
                call("POST", "/documents", files={"file": (file.name, file.getvalue(), "application/pdf")}, data={"name": name})
    documents = call("GET", "/documents") or []
    if not documents:
        st.info(t("none"))
    for document in documents:
        with st.container(border=True):
            left, right = st.columns([4, 1])
            left.markdown(f"**{document['name']}**")
            left.caption(f"{document['page_count']} pages · {document['language'].upper()} · {document['status']} · uploaded by {document['uploaded_by']}")
            if document["empty_pages"]:
                left.caption(f"{document['empty_pages']} pages have no readable text, so they can't be searched.")
            if document["problem"]:
                left.error(document["problem"])
            if document["needs_reindex"] and right.button("Index again", key=f"index{document['id']}"):
                call("POST", f"/documents/{document['id']}/reindex")
                st.rerun()
            with right.popover("Delete"):
                st.write("This removes the document from all answers.")
                if st.button("Yes, delete", key=f"delete{document['id']}"):
                    call("DELETE", f"/documents/{document['id']}")
                    st.rerun()
    if any(document["status"] == "indexing" for document in documents):
        st.caption("Indexing. This page updates by itself.")
        time.sleep(3)
        st.rerun()


def log_page():
    st.header(t("log"))
    rows = call("GET", "/logs", params={"limit": 1000}) or []
    if not rows:
        st.info("Nothing has been asked yet.")
        return
    outcomes = st.multiselect("Outcome", sorted({row["outcome"] for row in rows}))
    table = [
        {
            "Time (UTC)": row["asked_at"][:19].replace("T", " "),
            "User": row["username"],
            "Feature": row["kind"],
            "Outcome": row["outcome"],
            "Question": row["question"],
            "Answer": row["answer"],
            "Sources": "; ".join(f"{source['document']} p.{source['page']}" if "document" in source else source["name"] for source in row["sources"]),
            "Model": row["model"],
            "Seconds": float(row["seconds"]),
        }
        for row in rows
        if not outcomes or row["outcome"] in outcomes
    ]
    st.dataframe(table, hide_index=True)


with st.sidebar:
    st.radio("Language", ["en", "ms"], format_func={"en": "English", "ms": "Bahasa Melayu"}.get, key="language", horizontal=True, label_visibility="collapsed")

session = st.session_state.get("session")
if not session:
    sign_in_page()
else:
    pages = {"ask": ask_page, "recommend": recommend_page}
    if session["role"] == "admin":
        pages |= {"documents": documents_page, "log": log_page}
    with st.sidebar:
        st.markdown(f"**{session['username']}** ({session['role']})")
        chosen = st.radio("Page", list(pages), format_func=t, label_visibility="collapsed")
        if st.button(t("sign_out")):
            call("POST", "/logout")
            st.session_state.clear()
            st.rerun()
    pages[chosen]()
