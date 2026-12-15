"""The stub's OpenAI-style routes: one model, and replies and usage that depend only on the prompt.

Where its environment names a control token file the stub also serves the lane
doubles' controls (``controls.py``); without one it serves no control route.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from inference_model_stub.controls import Hold, serve_controls
from inference_model_stub.wire import error_body, json_body

DEFAULT_MODEL = "stub-model"
DEFAULT_CHUNK_DELAY_SECONDS = 0.05
CONTROL_TOKEN_FILE = "MODEL_STUB_CONTROL_TOKEN_FILE"


@dataclass(frozen=True, slots=True)
class Usage:
    """The tokens an answer reports it used."""

    prompt_tokens: int
    completion_tokens: int

    def body(self) -> dict[str, int]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.prompt_tokens + self.completion_tokens,
        }


#: What an answer to each prompt reports it used, so a scenario knows a request's
#: charge before sending it. The rows, the default among them, differ in both
#: counts, so neither a flat charge per request nor one leaving a count out passes
#: for the right one. The counts are stated, not counted from the prompt or reply.
TOKEN_TABLE = {
    "hello": Usage(prompt_tokens=12, completion_tokens=5),
    "count to three": Usage(prompt_tokens=11, completion_tokens=7),
}
#: What an answer to any other prompt reports.
DEFAULT_USAGE = Usage(prompt_tokens=16, completion_tokens=8)


def reply_to(prompt: str) -> str:
    """The completion for ``prompt``: the same prompt always gets the same reply."""
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    return f"Stub reply {digest[:8]} {digest[8:16]} {digest[16:24]}."


def _prompt_of_chat(body: dict[str, Any]) -> str:
    return "\n".join(str(m.get("content", "")) for m in body.get("messages") or [])


def _prompt_of_completion(body: dict[str, Any]) -> str:
    prompt = body.get("prompt", "")
    return "\n".join(map(str, prompt)) if isinstance(prompt, list) else str(prompt)


def create_app(
    *,
    model: str = DEFAULT_MODEL,
    chunk_delay_seconds: float = DEFAULT_CHUNK_DELAY_SECONDS,
    pause: Callable[[], Awaitable[None]] | None = None,
    control_token: str | None = None,
) -> FastAPI:
    """The stub; ``pause`` runs between streamed chunks, by default a ``chunk_delay_seconds`` sleep.

    The controls are served only given ``control_token``, the bearer token they admit.
    """
    app = FastAPI(title="inference-model-stub")
    between = pause or (lambda: asyncio.sleep(chunk_delay_seconds))

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/v1/models")
    async def models() -> dict[str, Any]:
        return {"object": "list", "data": [{"id": model, "object": "model", "owned_by": "arkhai"}]}

    @app.post("/v1/chat/completions")
    async def chat(request: Request) -> Any:
        return await _complete(request, chat=True)

    @app.post("/v1/completions")
    async def completions(request: Request) -> Any:
        return await _complete(request, chat=False)

    async def _complete(request: Request, *, chat: bool) -> Any:
        body = json_body(await request.body())
        if not isinstance(body, dict):
            return JSONResponse(status_code=400, content=error_body(
                400, message="the body is not a JSON object", code=None))
        if body.get("model") != model:
            return JSONResponse(status_code=404, content=error_body(
                404, message=f"model {body.get('model')!r} is not served here", code="model_not_found"))
        prompt = _prompt_of_chat(body) if chat else _prompt_of_completion(body)
        reply = reply_to(prompt)
        usage = TOKEN_TABLE.get(prompt, DEFAULT_USAGE).body()
        created = int(time.time())
        ident = f"cmpl-{hashlib.sha256(prompt.encode('utf-8')).hexdigest()[:12]}"
        kind = "chat.completion" if chat else "text_completion"
        if body.get("stream"):
            include_usage = bool((body.get("stream_options") or {}).get("include_usage"))
            return StreamingResponse(
                _stream(
                    reply, ident=ident, created=created, kind=kind, chat=chat,
                    usage=usage if include_usage else None, hold=getattr(request.state, "hold", None),
                ),
                media_type="text/event-stream",
            )
        choice: dict[str, Any] = (
            {"index": 0, "message": {"role": "assistant", "content": reply}, "finish_reason": "stop"}
            if chat
            else {"index": 0, "text": reply, "finish_reason": "stop"}
        )
        return {
            "id": ident,
            "object": kind,
            "created": created,
            "model": model,
            "choices": [choice],
            "usage": usage,
        }

    async def _stream(
        reply: str, *, ident: str, created: int, kind: str, chat: bool,
        usage: dict[str, int] | None, hold: Hold | None,
    ) -> AsyncIterator[bytes]:
        """The reply word by word; given ``usage``, every chunk states none but a last one that carries nothing else.

        ``hold`` keeps what follows its number of the reply's chunks until it is released.
        """
        head = {"id": ident, "object": f"{kind}.chunk", "created": created, "model": model}
        unstated = {} if usage is None else {"usage": None}
        words = reply.split(" ")
        for index, word in enumerate(words):
            piece = word if index == 0 else f" {word}"
            delta: dict[str, Any] = (
                {"index": 0, "delta": {"content": piece}, "finish_reason": None}
                if chat
                else {"index": 0, "text": piece, "finish_reason": None}
            )
            chunk = f"data: {json.dumps({**head, 'choices': [delta], **unstated})}\n\n".encode()
            if hold is not None and index + 1 == hold.after_chunks:
                with hold.waiting() as released:
                    yield chunk
                    await released.wait()
            else:
                yield chunk
            await between()
        if usage is not None:
            yield f"data: {json.dumps({**head, 'choices': [], 'usage': usage})}\n\n".encode()
        yield b"data: [DONE]\n\n"

    if control_token is not None:
        serve_controls(app, control_token)
    return app


def configured_app(environ: Mapping[str, str]) -> FastAPI:
    """The stub ``environ`` configures; a control token file it names and the stub cannot use refuses the start."""
    token_file = environ.get(CONTROL_TOKEN_FILE)
    return create_app(
        model=environ.get("MODEL_STUB_MODEL", DEFAULT_MODEL),
        chunk_delay_seconds=float(environ.get("MODEL_STUB_CHUNK_DELAY_SECONDS", DEFAULT_CHUNK_DELAY_SECONDS)),
        control_token=None if token_file is None else _control_token(Path(token_file)),
    )


def _control_token(path: Path) -> str:
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise ValueError(f"{CONTROL_TOKEN_FILE} names a file that cannot be read") from error
    # A bearer token holds no whitespace, so another value could admit no caller.
    if not token or token.split() != [token]:
        raise ValueError(f"{CONTROL_TOKEN_FILE} names a file that holds no single token")
    return token


app = configured_app(os.environ)
