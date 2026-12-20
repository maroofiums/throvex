"""FastAPI gateway: OpenAI-compatible chat completions over the THROVEX dispatcher.

Status: implemented (tested in-process and against a real uvicorn server, FakeBackend only).
Spec: docs/spec/api.md.

Key behaviors:
- Errors use an OpenAI-style body: {"error": {"message", "type", "code"}}.
- Overload rejections map to 429 with Retry-After (a fixed hint, not a prediction).
- For streaming, HTTP headers are sent only once the first token or a terminal outcome is
  known, so queue timeouts and similar failures still produce a proper status code. Failures
  after the first token become an SSE error event, because the status line is already sent.
- Client disconnect cancels the request and frees its slot (streaming and non-streaming).
- Prompt text is passed to the backend and never logged or traced.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI
from fastapi import Request as HttpRequest
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from throvex.api.schemas import ChatCompletionIn
from throvex.api.tokens import ApproxTokenCounter, TokenCounter
from throvex.core.request import Request, RequestState
from throvex.dispatch import Dispatcher, Ticket
from throvex.sdk.protocols import InferenceBackend
from throvex.sdk.types import ChatMessage, HealthStatus, TokenEvent
from throvex.telemetry import MetricsObserver

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class GatewayConfig:
    """Settings of the HTTP gateway (built from ``[server]`` by the runtime).

    Attributes:
        model_name: Model name echoed in responses.
        default_max_tokens: ``max_tokens`` when the client sends none.
        retry_after_s: ``Retry-After`` value on 429 responses.
        disconnect_poll_s: Polling interval for client-disconnect detection.
        ignore_unsupported_params: Accept and drop unsupported parameters instead of 400.
    """

    model_name: str = "throvex-model"
    default_max_tokens: int = 256
    retry_after_s: int = 1
    disconnect_poll_s: float = 0.1
    ignore_unsupported_params: bool = False


_REJECTION_HTTP: dict[str, tuple[int, str]] = {
    "queue_full": (429, "rate_limit_error"),
    "backlog_budget": (429, "rate_limit_error"),
    "deadline_unreachable": (429, "rate_limit_error"),
    "exceeds_slot_context": (400, "invalid_request_error"),
}


def _error(
    status: int, message: str, type_: str, code: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    return JSONResponse(
        {"error": {"message": message, "type": type_, "code": code}},
        status_code=status,
        headers=headers,
    )


def _sse(obj: dict[str, Any]) -> bytes:
    return b"data: " + json.dumps(obj, separators=(",", ":")).encode() + b"\n\n"


def create_app(
    dispatcher: Dispatcher,
    backend: InferenceBackend,
    *,
    config: GatewayConfig | None = None,
    token_counter: TokenCounter | None = None,
    metrics: MetricsObserver | None = None,
    on_startup: Callable[[], Awaitable[None]] | None = None,
    on_shutdown: Callable[[], Awaitable[None]] | None = None,
) -> FastAPI:
    """Build the FastAPI application that fronts a dispatcher.

    Routes: ``POST /v1/chat/completions``, ``GET /healthz``, ``GET /readyz`` and
    ``GET /metrics``. See the HTTP API reference for fields, errors and headers.

    Args:
        dispatcher: Dispatcher that owns queueing and slots.
        backend: Backend, used only for the readiness probe.
        config: Gateway settings.
        token_counter: Prompt token counter. Defaults to :class:`ApproxTokenCounter`.
        metrics: Prometheus observer served on ``/metrics``. Without it the route answers 404.
        on_startup: Awaited when the app starts (the runtime uses it to start the backend).
        on_shutdown: Awaited after the dispatcher has been shut down.

    Returns:
        The application. Serve it with uvicorn.
    """
    cfg = config or GatewayConfig()
    counter: TokenCounter = token_counter or ApproxTokenCounter()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if on_startup is not None:
            await on_startup()
        yield
        await dispatcher.shutdown()
        if on_shutdown is not None:
            await on_shutdown()

    app = FastAPI(title="THROVEX", lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: HttpRequest, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        return _error(
            400,
            f"{where}: {first.get('msg', 'invalid request')}",
            "invalid_request_error",
            "invalid_request",
        )

    # ---- helpers ---------------------------------------------------------------------------

    def retry_headers() -> dict[str, str]:
        return {"Retry-After": str(cfg.retry_after_s)}

    def terminal_error(ticket: Ticket) -> JSONResponse:
        rec = ticket.record
        reason = rec.reason or "unspecified"
        rid = {"X-Request-Id": ticket.request_id}
        if rec.state is RequestState.REJECTED:
            status, type_ = _REJECTION_HTTP.get(reason, (503, "server_error"))
            headers = {**rid, **(retry_headers() if status == 429 else {})}
            return _error(status, f"request rejected: {reason}", type_, reason, headers)
        if rec.state is RequestState.TIMED_OUT:
            return _error(504, f"request timed out: {reason}", "timeout_error", reason, rid)
        if rec.state is RequestState.FAILED:
            logger.error("request %s failed: %s", ticket.request_id, reason)
            return _error(502, "the inference backend failed", "server_error", "backend_error", rid)
        return _error(503, f"request cancelled: {reason}", "server_error", "cancelled", rid)

    def parse_extensions(
        http: HttpRequest, body: ChatCompletionIn
    ) -> tuple[int, float | None, str] | JSONResponse:
        priority: int | None = None
        deadline_ms: float | None = None
        client_id: str | None = None
        try:
            if (v := http.headers.get("x-throvex-priority")) is not None:
                priority = int(v)
            if (v := http.headers.get("x-throvex-deadline-ms")) is not None:
                deadline_ms = float(v)
                if not deadline_ms > 0:
                    raise ValueError("deadline must be > 0")
        except ValueError:
            return _error(
                400,
                "invalid X-Throvex-Priority or X-Throvex-Deadline-Ms header",
                "invalid_request_error",
                "invalid_header",
            )
        client_id = http.headers.get("x-throvex-client-id")
        if client_id is not None and not 1 <= len(client_id) <= 128:
            return _error(
                400, "invalid X-Throvex-Client-Id header", "invalid_request_error", "invalid_header"
            )
        ext = body.throvex  # explicit body fields win over headers
        if ext is not None:
            priority = ext.priority if ext.priority is not None else priority
            deadline_ms = ext.deadline_ms if ext.deadline_ms is not None else deadline_ms
            client_id = ext.client_id if ext.client_id is not None else client_id
        return (
            priority if priority is not None else 0,
            None if deadline_ms is None else deadline_ms / 1000.0,
            client_id or "anonymous",
        )

    def chunk(rid: str, created: int, delta: dict[str, Any], finish: str | None) -> dict[str, Any]:
        return {
            "id": f"chatcmpl-{rid}",
            "object": "chat.completion.chunk",
            "created": created,
            "model": cfg.model_name,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }

    def finish_reason(ticket: Ticket) -> str:
        max_tokens = ticket.record.effective_max_tokens or ticket.record.request.max_tokens
        return "length" if len(ticket.record.token_times) >= max_tokens else "stop"

    def cancel_if_active(ticket: Ticket, reason: str) -> None:
        if not ticket.record.is_terminal:
            dispatcher.cancel(ticket.request_id, reason)

    # ---- endpoints -------------------------------------------------------------------------

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> JSONResponse:
        status = await backend.health()
        ok = status is HealthStatus.HEALTHY
        return JSONResponse({"status": status.value}, status_code=200 if ok else 503)

    @app.get("/metrics")
    async def metrics_endpoint() -> Response:
        if metrics is None:
            return _error(404, "metrics are not enabled", "invalid_request_error", "no_metrics")
        return Response(generate_latest(metrics.registry), media_type=CONTENT_TYPE_LATEST)

    @app.post("/v1/chat/completions", response_model=None)
    async def chat_completions(http: HttpRequest, body: ChatCompletionIn) -> Response:
        ignored: list[str] = []
        unsupported = body.unsupported_fields()
        if unsupported:
            if not cfg.ignore_unsupported_params:
                return _error(
                    400,
                    f"unsupported parameter(s): {', '.join(unsupported)}",
                    "invalid_request_error",
                    "unsupported_parameter",
                )
            ignored = unsupported
        if (
            body.max_tokens is not None
            and body.max_completion_tokens is not None
            and body.max_tokens != body.max_completion_tokens
        ):
            return _error(
                400,
                "max_tokens and max_completion_tokens disagree",
                "invalid_request_error",
                "invalid_request",
            )
        ext = parse_extensions(http, body)
        if isinstance(ext, JSONResponse):
            return ext
        priority, deadline_s, client_id = ext

        messages = tuple(ChatMessage(m.role, m.content) for m in body.messages)
        prompt_tokens, token_kind = counter.count(messages)
        max_tokens = body.max_tokens or body.max_completion_tokens or cfg.default_max_tokens
        request_id = "thx-" + uuid.uuid4().hex[:16]
        info_headers = {"X-Request-Id": request_id, "X-Throvex-Token-Count": token_kind}
        if ignored:
            info_headers["X-Throvex-Ignored-Params"] = ",".join(ignored)

        ticket = dispatcher.submit(
            Request(
                request_id=request_id,
                prompt_tokens=prompt_tokens,
                max_tokens=max_tokens,
                client_id=client_id,
                priority=priority,
                deadline_s=deadline_s,
                messages=messages,
            )
        )
        if ticket.record.state is RequestState.REJECTED:
            return terminal_error(ticket)

        created = int(time.time())
        if body.stream:
            return await stream_response(ticket, created, info_headers)
        return await plain_response(http, ticket, created, info_headers, prompt_tokens)

    async def plain_response(
        http: HttpRequest, ticket: Ticket, created: int, headers: dict[str, str], prompt_tokens: int
    ) -> Response:
        events: list[TokenEvent] = []

        async def collect() -> None:
            async for ev in ticket.stream():
                events.append(ev)

        collector = asyncio.ensure_future(collect())
        try:
            while True:
                done, _ = await asyncio.wait({collector}, timeout=cfg.disconnect_poll_s)
                if done:
                    break
                if await http.is_disconnected():
                    cancel_if_active(ticket, "client_disconnect")
                    break
            await asyncio.wait_for(asyncio.shield(collector), timeout=5)
        except BaseException:
            cancel_if_active(ticket, "client_disconnect")
            raise
        finally:
            if not collector.done():
                collector.cancel()
        if ticket.record.state is not RequestState.COMPLETED:
            return terminal_error(ticket)
        completion = len(events)
        return JSONResponse(
            {
                "id": f"chatcmpl-{ticket.request_id}",
                "object": "chat.completion",
                "created": created,
                "model": cfg.model_name,
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "".join(e.text for e in events),
                        },
                        "finish_reason": finish_reason(ticket),
                    }
                ],
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion,
                    "total_tokens": prompt_tokens + completion,
                },
            },
            headers=headers,
        )

    async def stream_response(ticket: Ticket, created: int, headers: dict[str, str]) -> Response:
        rid = ticket.request_id
        source = ticket.stream()
        try:
            first = await anext(source, None)  # wait for first token or a terminal outcome
        except BaseException:
            cancel_if_active(ticket, "client_disconnect")
            raise
        if first is None:
            return terminal_error(ticket)

        async def body() -> AsyncIterator[bytes]:
            try:
                yield _sse(chunk(rid, created, {"role": "assistant"}, None))
                yield _sse(chunk(rid, created, {"content": first.text}, None))
                async for ev in source:
                    yield _sse(chunk(rid, created, {"content": ev.text}, None))
                await ticket.wait()
                if ticket.record.state is RequestState.COMPLETED:
                    yield _sse(chunk(rid, created, {}, finish_reason(ticket)))
                else:
                    reason = ticket.record.reason or "unspecified"
                    yield _sse(
                        {
                            "error": {
                                "message": f"stream ended early: {reason}",
                                "type": "server_error",
                                "code": reason,
                            }
                        }
                    )
                yield b"data: [DONE]\n\n"
            finally:
                cancel_if_active(ticket, "client_disconnect")

        return StreamingResponse(
            body(), media_type="text/event-stream", headers={**headers, "Cache-Control": "no-cache"}
        )

    return app
