"""Web app: one search screen behind a shared access token."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import time
from collections import defaultdict, deque
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from openai import OpenAIError
from pydantic import BaseModel, ConfigDict, StringConstraints

from . import embeddings, llm
from .agent import answer
from .corpus import EVERYWHERE, Document, in_force
from .search import Hit, Search, open_folder

STATIC = Path(__file__).with_name("static")
COOKIE, SESSION_SECONDS, BODY_LIMIT, TOKEN_LENGTH = "policy_session", 8 * 3600, 4096, 16
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; "
    "form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
log = logging.getLogger("policy_search")


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]
    country: Annotated[str, StringConstraints(max_length=60)] | None = None
    on: date | None = None


class Limiter:
    """At most `count` calls a minute per client. Kept in memory, so it counts per process."""

    def __init__(self, count: int):
        self.count, self.calls = count, defaultdict(deque)

    def check(self, request: Request) -> None:
        now, calls = time.monotonic(), self.calls[request.client.host if request.client else ""]
        while calls and now - calls[0] > 60:
            calls.popleft()
        if len(calls) >= self.count:
            raise HTTPException(429, "Too many requests. Wait a minute and try again.")
        calls.append(now)


def sign(token: str, expires: int) -> str:
    """The cookie holds only an end time and its signature. A new token ends every session."""
    return f"{expires}.{hmac.new(token.encode(), str(expires).encode(), hashlib.sha256).hexdigest()}"


def valid(token: str, cookie: str) -> bool:
    expires = cookie.split(".")[0]
    return expires.isdigit() and hmac.compare_digest(cookie.encode(), sign(token, int(expires)).encode()) and int(expires) > time.time()


def reference(document: Document, page: int, start: int, end: int, marks: list[tuple[int, int]]) -> dict:
    """Where to look: a page, the passage on it, and the words to highlight, as positions in the page text."""
    offset, length = document.page_starts[page - 1], len(document.pages[page - 1])

    def on_page(a: int, b: int) -> list[int]:
        return [max(0, a - offset), min(length, b - offset)]

    inside = [on_page(a, b) for a, b in marks if a < offset + length and b > offset]
    return {
        "file": document.file,
        "policy": f"{document.number} {document.title}",
        "version": document.version,
        "page": page,
        "passage": on_page(start, end),
        "marks": inside,
    }


def show_hit(hit: Hit) -> dict:
    chunk = hit.chunk
    marks = [(chunk.start + a, chunk.start + b) for a, b in hit.marks]
    return reference(chunk.document, hit.page, chunk.start, chunk.end, marks) | {
        "section": chunk.heading.split(" > ")[-1],
        "text": chunk.text,
        "text_marks": hit.marks,
        "best": hit.best,
    }


def create_app(engine: Search, token: str, model=None) -> FastAPI:
    if len(token) < TOKEN_LENGTH:
        raise ValueError(f"APP_TOKEN must have at least {TOKEN_LENGTH} characters.")
    app = FastAPI(title="Policy search", docs_url=None, redoc_url=None, openapi_url=None)
    documents = {d.file: d for d in engine.documents}
    countries = sorted({c for d in engine.documents for c in d.applies if c != EVERYWHERE})
    logins, questions = Limiter(10), Limiter(30)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdigit() or int(length) > BODY_LIMIT:
                return JSONResponse({"detail": "The request is too large."}, 413, headers=HEADERS)
        response = await call_next(request)
        response.headers.update(HEADERS)
        return response

    def signed_in(request: Request) -> None:
        if not valid(token, request.cookies.get(COOKIE, "")):
            raise HTTPException(401, "Sign in first.")

    private = [Depends(signed_in)]

    @app.post("/api/login", status_code=204)
    def login(body: Login, request: Request, response: Response) -> None:
        logins.check(request)
        if not hmac.compare_digest(body.token.encode(), token.encode()):
            raise HTTPException(401, "That token is not correct.")
        response.set_cookie(
            COOKIE,
            sign(token, int(time.time()) + SESSION_SECONDS),
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
            secure=request.url.scheme == "https",
        )

    @app.post("/api/logout", status_code=204)
    def logout(response: Response) -> None:
        response.delete_cookie(COOKIE)

    @app.get("/api/policies", dependencies=private)
    def policies() -> dict:
        found = sorted(in_force(engine.documents), key=lambda d: d.number)
        return {
            "writes_answers": model is not None,
            "countries": countries,
            "policies": [
                {"file": d.file, "number": d.number, "title": d.title, "version": d.version, "applies": ", ".join(d.applies)} for d in found
            ],
        }

    @app.post("/api/ask", dependencies=private)
    def ask(body: Question, request: Request) -> dict:
        questions.check(request)
        if body.country and body.country not in countries:
            raise HTTPException(422, "Choose a country from the list.")
        results = engine.search(body.question, body.country, body.on)
        out = {"passages": [show_hit(h) for h in results.hits], "weak": results.weak, "answer": None, "notice": ""}
        if model:
            try:
                found = answer(engine, model, body.question, body.country, body.on)
            except OpenAIError:
                log.exception("The model call failed")
                return out | {"notice": "The AI model did not respond, so these are search results only."}
            out["answer"] = {
                "status": found.status,
                "reason": found.reason,
                "missing": found.missing,
                "claims": [
                    {"text": c.text, "quote": c.quote} | reference(c.document, c.page, c.start, c.end, [(c.start, c.end)])
                    for c in found.claims
                ],
            }
        return out

    @app.get("/api/page/{file}/{page}", dependencies=private)
    def page_text(file: str, page: int) -> dict:
        document = documents.get(file)  # a lookup among loaded files, so a path can never leave the folder
        if document is None or not 1 <= page <= len(document.pages):
            raise HTTPException(404, "There is no such page.")
        return {"text": document.pages[page - 1], "pages": len(document.pages)}

    @app.get("/healthz")
    def health() -> dict:
        return {"ok": True}

    @app.get("/")
    def home() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def from_env() -> FastAPI:
    engine = open_folder(Path(os.environ.get("POLICY_DIR") or "data/pdf"), embeddings.from_env())
    return create_app(engine, os.environ.get("APP_TOKEN", ""), llm.from_env())
