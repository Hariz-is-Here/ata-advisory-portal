from conftest import ADMIN, PUBLIC, make_pdf, sign_in


def test_wrong_password_is_refused(client):
    assert client.post("/login", json={"username": ADMIN[0], "password": "wrong"}).status_code == 401


def test_account_locks_after_five_wrong_passwords(client):
    for _ in range(5):
        client.post("/login", json={"username": PUBLIC[0], "password": "wrong"})
    assert client.post("/login", json={"username": PUBLIC[0], "password": PUBLIC[1]}).status_code == 401


def test_everything_needs_a_sign_in(client):
    assert client.get("/documents").status_code == 401
    assert client.get("/logs").status_code == 401
    assert client.post("/ask", json={"question": "What is AI?"}).status_code == 401
    assert client.post("/recommend", json={"need": "clean a hall"}).status_code == 401


def test_public_user_can_not_do_admin_work(client, public, guideline):
    pdf = {"file": ("x.pdf", make_pdf(["Some text that is long enough to read"]), "application/pdf")}
    assert client.post("/documents", headers=public, files=pdf).status_code == 403
    assert client.post(f"/documents/{guideline}/reindex", headers=public).status_code == 403
    assert client.delete(f"/documents/{guideline}", headers=public).status_code == 403
    assert client.get("/logs", headers=public).status_code == 403


def test_sign_up_always_makes_a_public_user(client):
    reply = client.post("/signup", json={"username": "new.person", "password": "long-enough-1", "role": "admin"})
    assert reply.status_code == 201
    assert reply.json()["role"] == "public"
    assert client.post("/signup", json={"username": "new.person", "password": "long-enough-1"}).status_code == 400


def test_logout_ends_the_session(client):
    headers = sign_in(client, PUBLIC)
    assert client.post("/logout", headers=headers).status_code == 204
    assert client.get("/documents", headers=headers).status_code == 401
