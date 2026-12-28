from conftest import make_pdf

from portal.answers import check_citations, drop_guessed_names
from portal.documents import printed_offset, split_page
from portal.llm import ModelError

QUOTE = "Data about citizens must be stored inside Malaysia"


def reply(quote=QUOTE, passage=1, found=True):
    return {"found": found, "answer": "It must stay in Malaysia." if found else "", "citations": [{"passage": passage, "quote": quote}] if found else []}


def test_answer_has_document_and_page(client, public, ai, guideline):
    ai.replies["answer"] = reply()
    result = client.post("/ask", headers=public, json={"question": "Where must data about citizens be stored?"}).json()
    assert result["outcome"] == "answered"
    assert result["sources"] == [{"document": "Guideline", "page": 3, "printed_page": None, "quote": QUOTE}]


def test_page_comes_from_the_quote_when_the_model_names_the_wrong_passage(client, public, ai, guideline):
    for passage in (1, 2, 3, 99, 0, -4):
        ai.replies["answer"] = reply(passage=passage)
        result = client.post("/ask", headers=public, json={"question": "Where must data about citizens be stored?"}).json()
        assert result["sources"][0]["page"] == 3


def test_made_up_quote_is_never_shown(client, public, ai, guideline):
    ai.replies["answer"] = reply(quote="Data may be stored in any country the agency likes")
    result = client.post("/ask", headers=public, json={"question": "Where must data be stored?"}).json()
    assert result["outcome"] == "not_found"
    assert result["sources"] == []
    assert "Malaysia" not in result["answer"]
    assert [name for name, _ in ai.calls].count("answer") == 2


def test_not_found_is_said_in_the_language_of_the_question(client, public, ai, guideline):
    ai.replies["answer"] = reply(found=False)
    english = client.post("/ask", headers=public, json={"question": "What is the budget for the project?"}).json()
    malay = client.post("/ask", headers=public, json={"question": "Berapakah bajet untuk projek ini?"}).json()
    assert english["answer"].startswith("I could not find")
    assert malay["answer"].startswith("Saya tidak menemui")


def test_no_documents_means_not_found_without_asking_the_model(client, public, ai):
    result = client.post("/ask", headers=public, json={"question": "Where must data be stored?"}).json()
    assert result["outcome"] == "not_found"
    assert "answer" not in [name for name, _ in ai.calls]


def test_bad_uploads_are_refused(client, admin, guideline):
    def send(name, data):
        return client.post("/documents", headers=admin, files={"file": (name, data, "application/pdf")})

    assert "Only PDF" in send("notes.pdf", b"hello").json()["detail"]
    assert "can't be opened" in send("broken.pdf", b"%PDF-1.4 nothing here").json()["detail"]
    assert "scan" in send("scan.pdf", make_pdf(["", ""])).json()["detail"]
    assert "already uploaded" in send("Guideline.pdf", make_pdf(["Another text that is long enough"])).json()["detail"]


def test_deleted_document_is_no_longer_used(client, admin, public, ai, guideline):
    assert client.delete(f"/documents/{guideline}", headers=admin).status_code == 204
    ai.replies["answer"] = reply()
    result = client.post("/ask", headers=public, json={"question": "Where must data about citizens be stored?"}).json()
    assert result["outcome"] == "not_found"


def test_failed_indexing_is_shown_and_can_be_repeated(client, admin, ai):
    good = ai.embed
    ai.embed = lambda texts: (_ for _ in ()).throw(ModelError("offline"))
    made = client.post("/documents", headers=admin, files={"file": ("A.pdf", make_pdf(["Enough text to be read here"]), "application/pdf")}).json()
    row = client.get("/documents", headers=admin).json()[0]
    assert (row["status"], row["needs_reindex"]) == ("failed", True)
    ai.embed = good
    client.post(f"/documents/{made['id']}/reindex", headers=admin)
    assert client.get("/documents", headers=admin).json()[0]["status"] == "ready"


def test_printed_page_numbers():
    pages = ["Cover", "Contents"] + [f"Text of the page\n{number}" for number in range(1, 9)]
    assert printed_offset(pages) == -2
    assert printed_offset(["one", "two", "three"]) is None
    footers = ["Cover"] + [f"Text of the page\nCHAPTER NAME {number}\nGuideline" for number in range(1, 9)]
    assert printed_offset(footers) == -1


def test_long_page_is_split_without_losing_text():
    text = " ".join(f"Sentence number {number} is here." for number in range(200))
    pieces = split_page(text)
    assert all(len(piece) <= 900 for piece in pieces)
    assert all(any(f"number {number} is" in piece for piece in pieces) for number in range(200))


def test_quote_matches_a_pdf_that_lost_its_joined_letters():
    passage = {"document": "A", "page_no": 19, "printed_no": 18, "text": "Articial Narrow Intelligence is dened as a system for specic tasks"}
    quote = "Artificial Narrow Intelligence is defined as a system for specific tasks"
    assert check_citations([{"passage": 1, "quote": quote}], [passage])[0]["page"] == 19
    assert check_citations([{"passage": 1, "quote": quote.replace("specific", "general")}], [passage]) == []


def test_file_named_with_a_code_is_shown_with_its_title(client, admin):
    pdf = make_pdf(["", "National Data Rules\nFor Public Agencies", "Data must stay in Malaysia."])
    client.post("/documents", headers=admin, files={"file": ("1974dc043923c87497e040acd0a23d38.pdf", pdf, "application/pdf")})
    client.post("/documents", headers=admin, files={"file": ("Data-Rules_2025.pdf", make_pdf(["Rules about storing data in 2025"]), "application/pdf")})
    assert {row["name"] for row in client.get("/documents", headers=admin).json()} == {"National Data Rules For Public Agencies", "Data-Rules_2025"}


def test_model_gets_whole_pages_and_never_more_than_fits(client, admin, public, ai):
    long_page = "\n".join(f"Drones rule number {number} is about safe flying." for number in range(40))
    upload = {"file": ("Drones.pdf", make_pdf([long_page, "Drones need a permit.", long_page]), "application/pdf")}
    client.post("/documents", headers=admin, files=upload)
    ai.replies["answer"] = {"found": False, "answer": "", "citations": []}
    ai.room = 2000
    client.post("/ask", headers=public, json={"question": "Which drones rule number is about flying?"})
    content = ai.calls[-1][1]
    assert content.count("<passage ") == 1
    assert "number 0 " in content and "number 39 " in content


def test_quote_matches_a_pdf_that_writes_ai_with_a_small_l():
    passage = {"document": "A", "page_no": 84, "printed_no": 83, "text": "Contohnya: Pemimpin perlu memahami manfaat Al dahulu, termasuk 500 risiko Al"}
    found = check_citations([{"passage": 1, "quote": "Contoh: Pemimpin perlu memahami manfaat AI dahulu"}], [passage])
    assert (found[0]["page"], found[0]["quote"]) == (84, "Pemimpin perlu memahami manfaat AI dahulu")
    for changed in ("Contoh: Pemimpin tidak perlu memahami manfaat AI dahulu", "manfaat AI dahulu, termasuk 900 risiko AI"):
        assert check_citations([{"passage": 1, "quote": changed}], [passage]) == []


def test_full_names_that_are_not_in_the_document_are_dropped():
    passages = [{"text": "MOF dan KSM\nPENERAJU SASARAN"}, {"text": "National Institute \nof Public Administration (INTAN)"}]
    guessed = "Diketuai oleh Kementerian Kewangan (MOF) dan KSM (Kumpulan Simpanan Pekerja)."
    assert drop_guessed_names(guessed, passages) == "Diketuai oleh MOF dan KSM."
    real = "The cluster is at the National Institute of Public Administration (INTAN)."
    assert drop_guessed_names(real, passages) == real
