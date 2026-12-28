from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from portal import auth, documents, guard, service, settings
from portal.db import create_tables, open_pool
from portal.llm import AI
from portal.recommender import build_graph, load_catalogue

router = APIRouter()


def make_app(config: settings.Settings | None = None, ai=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        used = config or settings.load()
        app.state.ai = ai or AI(used)
        app.state.graph = build_graph(app.state.ai, load_catalogue())
        app.state.pool = open_pool(used.database_url)
        create_tables(app.state.pool)
        with app.state.pool.connection() as conn:
            auth.create_first_users(conn, used)
            conn.execute("update documents set status = 'failed', problem = 'The portal restarted during indexing' where status = 'indexing'")
        yield
        app.state.pool.close()

    app = FastAPI(title="ATA AI Advisory Portal", lifespan=lifespan)
    app.include_router(router)
    return app


def connection(request: Request):
    with request.app.state.pool.connection() as conn:
        yield conn


Conn = Annotated[object, Depends(connection, scope="function")]
Token = Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))]


def signed_in(conn: Conn, token: Token) -> dict:
    user = auth.user_for(conn, token.credentials) if token else None
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


User = Annotated[dict, Depends(signed_in)]


def admin_only(user: User) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Only an admin can do this.")
    return user


Admin = Annotated[dict, Depends(admin_only)]


class Login(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


class Question(BaseModel):
    question: str = Field(min_length=2, max_length=guard.MAX_LENGTH)
    screen_language: Literal["en", "ms"] = "en"


class Need(BaseModel):
    need: str = Field(min_length=2, max_length=guard.MAX_LENGTH)
    asked: str = Field(default="", max_length=guard.MAX_LENGTH)
    reply: str = Field(default="", max_length=guard.MAX_LENGTH)
    screen_language: Literal["en", "ms"] = "en"


@router.get("/health")
def health(request: Request, conn: Conn):
    conn.execute("select 1")
    return {"status": "ok", "model": request.app.state.ai.model}


@router.post("/login")
def login(body: Login, conn: Conn):
    session = auth.login(conn, body.username, body.password)
    if session is None:
        conn.commit()
        raise HTTPException(401, "Wrong username or password, or the account is locked for 15 minutes.")
    return session


@router.post("/signup", status_code=201)
def signup(body: Login, conn: Conn):
    try:
        auth.create_user(conn, body.username, body.password, "public")
    except auth.AuthError as error:
        raise HTTPException(400, str(error)) from error
    return auth.login(conn, body.username, body.password)


@router.post("/logout", status_code=204)
def logout(user: User, token: Token, conn: Conn):
    auth.logout(conn, token.credentials)


@router.post("/ask")
def ask(body: Question, request: Request, user: User, conn: Conn):
    try:
        return service.ask_documents(conn, request.app.state.ai, user, body.question, body.screen_language)
    except service.TooManyRequests as error:
        raise HTTPException(429, str(error)) from error


@router.post("/recommend")
def recommend(body: Need, request: Request, user: User, conn: Conn):
    try:
        return service.recommend(conn, request.app.state.ai, request.app.state.graph, user, body.need, body.asked, body.reply, body.screen_language)
    except service.TooManyRequests as error:
        raise HTTPException(429, str(error)) from error


@router.get("/documents")
def list_documents(request: Request, user: User, conn: Conn):
    rows = documents.list_documents(conn)
    for row in rows:
        row["needs_reindex"] = row["status"] == "failed" or (row["status"] == "ready" and row["embedding_model"] != request.app.state.ai.embedding_model)
    if user["role"] == "admin":
        return rows
    return [{key: row[key] for key in ("id", "name", "language", "page_count", "status")} for row in rows]


@router.post("/documents", status_code=202)
def upload(request: Request, user: Admin, conn: Conn, tasks: BackgroundTasks, file: Annotated[UploadFile, File()], name: Annotated[str, Form(max_length=200)] = ""):
    data = file.file.read(documents.MAX_BYTES + 1)
    try:
        document_id = documents.add_document(conn, name or file.filename or "", data, user["username"])
    except documents.DocumentError as error:
        raise HTTPException(400, str(error)) from error
    tasks.add_task(documents.index_document, request.app.state.pool, request.app.state.ai, document_id)
    return {"id": document_id}


@router.post("/documents/{document_id}/reindex", status_code=202)
def reindex(document_id: int, request: Request, user: Admin, conn: Conn, tasks: BackgroundTasks):
    changed = conn.execute(
        "update documents set status = 'indexing', problem = '' where id = %s and status <> 'indexing' returning id", (document_id,)
    ).fetchone()
    if changed is None:
        raise HTTPException(404, "No such document, or it is being indexed already.")
    tasks.add_task(documents.index_document, request.app.state.pool, request.app.state.ai, document_id)
    return {"id": document_id}


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: int, user: Admin, conn: Conn):
    if conn.execute("delete from documents where id = %s returning id", (document_id,)).fetchone() is None:
        raise HTTPException(404, "No such document.")


@router.get("/logs")
def logs(user: Admin, conn: Conn, limit: int = 200):
    return conn.execute(
        """select id, asked_at, username, kind, outcome, question, answer, sources, model, seconds
           from query_log order by asked_at desc, id desc limit %s""",
        (max(1, min(limit, 1000)),),
    ).fetchall()


app = make_app()
