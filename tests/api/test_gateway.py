import asyncio
import json

import pytest

from throvex.api import GatewayConfig
from throvex.backends import FakeBackend
from throvex.dispatch import Timeouts
from throvex.sdk import TokenEvent
from throvex.telemetry import read_trace

from .conftest import BODY, Rig, parse_sse


async def post(rig, body=None, headers=None):
    async with rig.client() as c:
        return await c.post("/v1/chat/completions", json=body or BODY, headers=headers)


# ---- happy paths ----------------------------------------------------------------------------


async def test_non_stream_response_shape_and_headers():
    rig = Rig()
    r = await post(rig, {**BODY, "max_tokens": 5})
    assert r.status_code == 200
    data = r.json()
    assert data["object"] == "chat.completion" and data["model"] == "throvex-model"
    choice = data["choices"][0]
    assert choice["message"] == {"role": "assistant", "content": "t0t1t2t3t4"}
    assert choice["finish_reason"] == "length"
    u = data["usage"]
    assert u["completion_tokens"] == 5 and u["total_tokens"] == u["prompt_tokens"] + 5
    assert r.headers["x-throvex-token-count"] == "approximate"
    assert r.headers["x-request-id"].startswith("thx-")
    assert data["id"] == f"chatcmpl-{r.headers['x-request-id']}"


async def test_request_ids_are_unique_and_default_max_tokens_applies():
    rig = Rig(config=GatewayConfig(default_max_tokens=7))
    a, b = await post(rig), await post(rig)
    assert a.headers["x-request-id"] != b.headers["x-request-id"]
    assert a.json()["usage"]["completion_tokens"] == 7


async def test_stream_chunk_sequence_and_done_marker():
    rig = Rig()
    r = await post(rig, {**BODY, "max_tokens": 3, "stream": True})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(r.text)
    assert events[-1] == "[DONE]"
    chunks = [json.loads(e) for e in events[:-1]]
    assert chunks[0]["choices"][0]["delta"] == {"role": "assistant"}
    assert [c["choices"][0]["delta"].get("content") for c in chunks[1:-1]] == ["t0", "t1", "t2"]
    assert chunks[-1]["choices"][0]["finish_reason"] == "length"
    assert all(c["object"] == "chat.completion.chunk" for c in chunks)


# ---- validation and unsupported parameters ---------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {"model": "m"},
        {"model": "m", "messages": []},
        {"model": "m", "messages": [{"role": "robot", "content": "x"}]},
        {"model": "m", "messages": [{"role": "user", "content": "x"}], "max_tokens": 0},
        {"model": "m", "messages": [{"role": "user", "content": "x", "extra": 1}]},
    ],
)
async def test_invalid_bodies_return_400_in_openai_error_shape(body):
    r = await post(Rig(), body)
    assert r.status_code == 400
    err = r.json()["error"]
    assert (
        err["type"] == "invalid_request_error"
        and err["code"] == "invalid_request"
        and err["message"]
    )


async def test_unsupported_parameters_are_rejected_not_silently_ignored():
    r = await post(Rig(), {**BODY, "temperature": 0.2, "top_p": 1})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "unsupported_parameter"
    assert "temperature" in r.json()["error"]["message"]


async def test_ignore_flag_accepts_but_reports_ignored_parameters():
    rig = Rig(config=GatewayConfig(ignore_unsupported_params=True))
    r = await post(rig, {**BODY, "temperature": 0.2, "max_tokens": 2})
    assert r.status_code == 200 and r.headers["x-throvex-ignored-params"] == "temperature"


async def test_n_equal_one_is_fine_but_more_is_unsupported():
    rig = Rig()
    assert (await post(rig, {**BODY, "n": 1, "max_tokens": 1})).status_code == 200
    assert (await post(rig, {**BODY, "n": 2})).status_code == 400


async def test_max_tokens_aliases():
    rig = Rig()
    ok = await post(rig, {**BODY, "max_tokens": 4, "max_completion_tokens": 4})
    assert ok.json()["usage"]["completion_tokens"] == 4
    bad = await post(rig, {**BODY, "max_tokens": 4, "max_completion_tokens": 5})
    assert bad.status_code == 400


# ---- extension headers -----------------------------------------------------------------------


async def test_extension_headers_reach_the_trace_and_body_overrides_header():
    rig = Rig()
    h = {"X-Throvex-Priority": "3", "X-Throvex-Deadline-Ms": "30000", "X-Throvex-Client-Id": "hdr"}
    assert (await post(rig, {**BODY, "max_tokens": 1}, h)).status_code == 200
    body = {**BODY, "max_tokens": 1, "throvex": {"priority": 7, "client_id": "body"}}
    assert (await post(rig, body, h)).status_code == 200
    a, b = read_trace(rig.trace_buf.getvalue().splitlines()).requests
    assert (a.priority, a.client_id) == (3, "hdr")
    assert (b.priority, b.client_id) == (7, "body")
    received = [
        json.loads(ln) for ln in rig.trace_buf.getvalue().splitlines() if '"received"' in ln
    ]
    assert received[0]["deadline_s"] == pytest.approx(30.0)


@pytest.mark.parametrize(
    "headers",
    [
        {"X-Throvex-Priority": "high"},
        {"X-Throvex-Deadline-Ms": "-5"},
        {"X-Throvex-Deadline-Ms": "x"},
    ],
)
async def test_bad_extension_headers_return_400(headers):
    r = await post(Rig(), BODY, headers)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_header"


async def test_prompt_text_is_never_written_to_trace_or_metrics():
    rig = Rig()
    secret = "super-secret-prompt-text-12345"
    await post(
        rig, {"model": "m", "messages": [{"role": "user", "content": secret}], "max_tokens": 1}
    )
    from prometheus_client import generate_latest

    assert secret not in rig.trace_buf.getvalue()
    assert secret.encode() not in generate_latest(rig.metrics.registry)


# ---- overload, rejection and timeout mapping -------------------------------------------------


async def test_overload_returns_429_with_retry_after_and_others_succeed():
    rig = Rig(slots=1, queue_max=1, decode=0.005, config=GatewayConfig(retry_after_s=3))
    body = {**BODY, "max_tokens": 20}
    async with rig.client() as c:
        rs = await asyncio.gather(*(c.post("/v1/chat/completions", json=body) for _ in range(5)))
    codes = sorted(r.status_code for r in rs)
    assert 429 in codes and 200 in codes and set(codes) <= {200, 429}
    rej = next(r for r in rs if r.status_code == 429)
    assert rej.headers["retry-after"] == "3"
    assert rej.json()["error"] == {
        "message": "request rejected: queue_full",
        "type": "rate_limit_error",
        "code": "queue_full",
    }


async def test_context_overflow_is_a_400_not_a_429():
    from throvex.admission import FeasibilityAdmission

    rig = Rig(ctx=50, admission=FeasibilityAdmission())
    r = await post(rig, {"model": "m", "messages": [{"role": "user", "content": "x" * 400}]})
    assert r.status_code == 400 and r.json()["error"]["code"] == "exceeds_slot_context"
    assert "retry-after" not in r.headers


@pytest.mark.parametrize("stream", [False, True])
async def test_queue_timeout_is_a_proper_504_even_for_streaming(stream):
    rig = Rig(slots=1, decode=0.01, timeouts=Timeouts(queue_s=0.05))
    body = {**BODY, "max_tokens": 1000, "stream": stream}
    async with rig.client() as c:
        holder = asyncio.create_task(c.post("/v1/chat/completions", json={**body, "stream": False}))
        await asyncio.sleep(0.02)
        r = await c.post("/v1/chat/completions", json={**body, "max_tokens": 3})
        rig.dispatcher.cancel(next(iter(rig.dispatcher._tasks)), "test cleanup")
        await holder
    assert r.status_code == 504
    assert (
        r.json()["error"]["type"] == "timeout_error"
        and r.json()["error"]["code"] == "queue_timeout"
    )


async def test_backend_failure_is_502_without_leaking_exception_text():
    class Exploding(FakeBackend):
        async def generate(self, req):
            raise RuntimeError("secret internal detail")
            yield  # pragma: no cover

    rig = Rig(backend=Exploding(slots=1))
    r = await post(rig)
    assert r.status_code == 502 and r.json()["error"]["code"] == "backend_error"
    assert "secret" not in r.text


async def test_failure_after_first_token_becomes_sse_error_event_not_a_status_code():
    class DiesMidStream(FakeBackend):
        async def generate(self, req):
            yield TokenEvent(req.request_id, 0, "hi", False)
            await asyncio.sleep(0)
            raise RuntimeError("boom")

    rig = Rig(backend=DiesMidStream(slots=1))
    r = await post(rig, {**BODY, "stream": True})
    assert r.status_code == 200
    events = parse_sse(r.text)
    assert events[-1] == "[DONE]" and "error" in json.loads(events[-2])


# ---- operational endpoints -------------------------------------------------------------------


async def test_health_ready_and_metrics_endpoints():
    rig = Rig()
    async with rig.client() as c:
        assert (await c.get("/healthz")).json() == {"status": "ok"}
        assert (await c.get("/readyz")).status_code == 503  # backend not started yet
        await rig.backend.start()
        assert (await c.get("/readyz")).status_code == 200
        await c.post("/v1/chat/completions", json={**BODY, "max_tokens": 2})
        m = await c.get("/metrics")
    assert m.status_code == 200 and 'throvex_requests_total{state="completed"} 1.0' in m.text
