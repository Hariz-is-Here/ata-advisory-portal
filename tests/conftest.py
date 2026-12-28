import hashlib
import re
import sys
from dataclasses import replace
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from portal import settings
from portal.api import make_app

ADMIN = ("test.admin", "test-admin-password")
PUBLIC = ("test.public", "test-public-password")


def make_pdf(pages: list[str]) -> bytes:
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for text in pages:
        lines = " ".join(f"({line.replace('(', '').replace(')', '')}) Tj T*" for line in text.split("\n"))
        stream = f"BT /F1 11 Tf 14 TL 50 780 Td {lines} ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        content = len(objects)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {content} 0 R >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    body, places = "%PDF-1.4\n", []
    for number, item in enumerate(objects, start=1):
        places.append(len(body))
        body += f"{number} 0 obj\n{item}\nendobj\n"
    table = len(body)
    body += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n" + "".join(f"{place:010d} 00000 n \n" for place in places)
    body += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{table}\n%%EOF"
    return body.encode("latin-1")


class FakeAI:
    model = "fake"
    embedding_model = "fake-words"
    pages = 5
    room = 18000

    def __init__(self):
        self.replies = {}
        self.calls = []

    def ask(self, prompt, content, schema):
        self.calls.append((prompt, content))
        reply = self.replies.get(prompt, {"wants": "", "category": "allowed"} if prompt == "guard" else None)
        if isinstance(reply, list):
            reply = reply.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def embed(self, texts):
        vectors = []
        for text in texts:
            vector = [0.001] * settings.VECTOR_SIZE
            for word in re.findall(r"\w+", text.lower()):
                vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % settings.VECTOR_SIZE] += 1
            vectors.append(str(vector))
        return vectors


@pytest.fixture(scope="session")
def config():
    real = settings.load()
    with psycopg.connect(real.database_url, autocommit=True, connect_timeout=5) as conn:
        conn.execute("drop database if exists portal_test with (force)")
        conn.execute("create database portal_test")
    return replace(real, database_url=make_conninfo(real.database_url, dbname="portal_test"), admin=ADMIN, public=PUBLIC, api_key="none")


@pytest.fixture
def ai():
    return FakeAI()


@pytest.fixture
def client(config, ai):
    with TestClient(make_app(config, ai)) as client:
        with client.app.state.pool.connection() as conn:
            conn.execute("truncate documents, query_log, sessions restart identity cascade")
            conn.execute("update users set failed_logins = 0, locked_until = null")
            conn.execute("delete from users where username not in (%s, %s)", (ADMIN[0], PUBLIC[0]))
        yield client


def sign_in(client, account):
    reply = client.post("/login", json={"username": account[0], "password": account[1]})
    assert reply.status_code == 200
    return {"Authorization": f"Bearer {reply.json()['token']}"}


@pytest.fixture
def admin(client):
    return sign_in(client, ADMIN)


@pytest.fixture
def public(client):
    return sign_in(client, PUBLIC)


@pytest.fixture
def guideline(client, admin):
    pages = [
        "Guideline on artificial intelligence\nThis cover page has the title only",
        "Every agency must name one officer who is responsible for each AI system.\nThe officer reviews the system twice a year.",
        "Data about citizens must be stored inside Malaysia at all times.",
    ]
    reply = client.post("/documents", headers=admin, files={"file": ("Guideline.pdf", make_pdf(pages), "application/pdf")})
    assert reply.status_code == 202
    return reply.json()["id"]
