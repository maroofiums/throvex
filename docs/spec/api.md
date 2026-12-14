# HTTP API (V1)

Status: implemented and tested against `FakeBackend` only (in-process and a real uvicorn server).
Source: `src/throvex/api/`. Decision record: ADR 0012.

## Endpoints

| Method and path | Purpose |
|---|---|
| `POST /v1/chat/completions` | OpenAI-compatible chat completion, streaming or not |
| `GET /healthz` | Process liveness. Always 200 while the process runs |
| `GET /readyz` | 200 if the backend reports healthy, otherwise 503 |
| `GET /metrics` | Prometheus text format. 404 if no metrics observer is configured |

## Supported request fields

`model` (any string; the response reports the configured model name), `messages` (roles
`system`, `user`, `assistant`; string content only), `max_tokens` or `max_completion_tokens`
(must agree if both are sent; the server default applies if neither is), `stream`, `n` (only 1),
and the optional `throvex` object.

Anything else, for example `temperature`, `top_p`, `stop`, `seed` or `tools`, is rejected with
400 `unsupported_parameter`. THROVEX does not yet apply sampling parameters, and accepting
them silently would change results without telling the caller. A deployment can set
`ignore_unsupported_params` to accept and drop them; the ignored names are then listed in the
`X-Throvex-Ignored-Params` response header.

## THROVEX extensions

| Meaning | Header | Body (`throvex` object) |
|---|---|---|
| Scheduling priority (integer, lower is served first) | `X-Throvex-Priority` | `priority` |
| Total time budget from receipt, milliseconds | `X-Throvex-Deadline-Ms` | `deadline_ms` |
| Client identity for fairness and reporting (1 to 128 chars) | `X-Throvex-Client-Id` | `client_id` |

If both are given the body value wins. Invalid values return 400 `invalid_header`.

## Responses

Success bodies follow the OpenAI chat completion shapes (`chat.completion`, and
`chat.completion.chunk` for streams ending in `data: [DONE]`). Every response carries:

- `X-Request-Id`: server-generated, `thx-` plus 16 hex characters (also the trace request id).
- `X-Throvex-Token-Count`: `approximate` or `exact`. V1 counts prompt tokens approximately
  (about 4 characters per token) until a backend supplies an exact counter, so `usage.prompt_tokens`
  and feasibility checks are approximate and the header says so.

`finish_reason` is `length` when the number of generated tokens reached the effective
`max_tokens`, otherwise `stop`. The backend does not report the real reason yet.

## Errors

Body shape: `{"error": {"message", "type", "code"}}`.

| Condition | Status | type | code |
|---|---|---|---|
| Malformed body or fields | 400 | invalid_request_error | invalid_request |
| Unsupported parameter | 400 | invalid_request_error | unsupported_parameter |
| Bad THROVEX header | 400 | invalid_request_error | invalid_header |
| Prompt plus max_tokens exceeds slot context | 400 | invalid_request_error | exceeds_slot_context |
| Queue full, backlog budget, unreachable deadline | 429 + `Retry-After` | rate_limit_error | queue_full, backlog_budget, deadline_unreachable |
| Queue timeout, execution timeout, deadline exceeded | 504 | timeout_error | queue_timeout, execution_timeout, deadline_exceeded |
| Backend failure | 502 | server_error | backend_error |
| Cancelled by the server (for example shutdown) | 503 | server_error | cancelled |

`Retry-After` is a fixed configured hint, not a prediction of when capacity frees up. Backend
exception text is logged server-side and never returned to clients.

## Streaming behavior

HTTP headers are sent only after the first token or a terminal outcome is known. A request that
times out in the queue therefore gets a real 504, not a 200 with an error inside the stream. A
failure after the first token cannot change the status line, so it is sent as a final SSE
`{"error": ...}` event followed by `[DONE]`.

## Client disconnect and slow clients

- If the client disconnects, the request is cancelled and its slot freed, whether it was queued
  or running, streaming or not (reason `client_disconnect`). Non-streaming requests detect this
  by polling every `disconnect_poll_s` (default 0.1 s).
- With a dispatcher `stream_buffer` set, a consumer that falls that many tokens behind has its
  request cancelled (reason `slow_client`). The default is unbounded; set it in production.

## Privacy

Message contents are handed to the backend and never written to traces, metrics or logs.
A test asserts this for the trace and the Prometheus output.

## Known limitations (V1)

- No authentication, TLS, CORS, or per-client limits. `X-Throvex-Priority` is client-controlled,
  so exposing it publicly lets any caller jump the queue.
- No request body size limit beyond the server's defaults.
- Single configured model; `GET /v1/models` is not provided.
- Prompt token counts are approximate until the llama.cpp adapter provides exact ones.
- Streaming through HTTP proxies that buffer responses will not stream incrementally.
