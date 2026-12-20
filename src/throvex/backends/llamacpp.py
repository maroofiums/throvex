"""llama.cpp backend adapter: supervises ``llama-server`` and streams over HTTP/SSE (ADR 0004).

Status: IMPLEMENTED BUT UNVERIFIED AGAINST REAL llama.cpp. It is tested only against a stub
(tests/stubs/fake_llama_server.py) that imitates the API as I understand it. Run
scripts/verify_llamacpp.py against your pinned build before trusting any assumption below.

Assumptions to verify (spec section 10):
- ``/health`` returns 200 when ready and 503 while loading; ``/props`` reports total_slots.
- Total context (-c) is divided evenly across slots (-np): ctx_per_slot = ctx_total // slots.
- ``/v1/chat/completions`` streams SSE chunks, one token per ``delta.content`` chunk, and
  includes ``usage`` when ``stream_options.include_usage`` is set.
- Closing the HTTP connection aborts generation and frees the slot.
- Extra body fields such as ``cache_prompt`` and ``ignore_eos`` are honored.

THROVEX never queues inside llama-server: slot-gated dispatch keeps in-flight requests at or
below the slot count (ADR 0005), so llama-server's internal queue stays empty.
"""

from __future__ import annotations

import asyncio
import collections
import hashlib
import json
import logging
import os
import socket
import time
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx

from throvex.sdk.types import (
    BackendCapacity,
    BackendRequest,
    HealthStatus,
    ResourceReport,
    TokenEvent,
)

logger = logging.getLogger(__name__)


class BackendError(Exception):
    """The backend failed or is unavailable. Message text is logged, never shown to clients.

    ``retryable`` is True only for a transport failure before response headers arrived, where
    nothing was generated and trying again cannot duplicate work.
    """

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class LlamaCppBackend:
    """Backend that drives ``llama-server`` over HTTP and SSE (registered as ``llamacpp``).

    Two modes. *Spawned*: give ``binary`` and ``model_path`` and THROVEX starts, supervises and
    restarts the process. *External*: give ``base_url`` and THROVEX attaches to a server you run
    yourself (no supervision, no restarts).

    Args:
        binary: Path to the ``llama-server`` executable (spawned mode).
        model_path: Path to the GGUF model (spawned mode).
        base_url: URL of a running server (external mode). Cannot be combined with
            ``binary`` or ``model_path``.
        slots: Parallel sequences, passed as ``-np``. The server's own report overrides it.
        ctx_total: Total context, passed as ``-c``. Assumed to be split evenly across slots.
        threads: CPU threads, passed as ``-t``. Leave one core free for THROVEX.
        host: Address the spawned server binds.
        port: Port for the spawned server. 0 picks a free port.
        extra_args: Extra command-line arguments. ``--kv-unified`` is rejected because it breaks
            the per-slot context assumption.
        startup_timeout_s: How long to wait for the model to load.
        restart: Restart a crashed spawned server.
        max_restarts: Consecutive failed restarts before giving up (``health`` then reports
            ``UNHEALTHY``).
        restart_backoff_s: Base delay between restarts, doubled after each failure.
        restart_wait_s: How long a request waits for a restarting server before failing.
        cache_prompt: Value of ``cache_prompt`` sent with every request.
        request_overrides: Extra JSON fields merged into every request body, for example
            ``{"temperature": 0, "ignore_eos": true}`` for deterministic benchmarks.
        hash_model: Record the model's SHA-256 in the manifest (slow once for large models).

    Raises:
        ValueError: If neither ``base_url`` nor both ``binary`` and ``model_path`` are given, if
            they are mixed, if ``slots`` or ``ctx_total`` are invalid, or if ``extra_args``
            contains ``--kv-unified``.

    Attributes:
        restarts: Number of restarts performed so far.

    Note:
        Several assumptions in this adapter are unverified against real llama.cpp until you run
        ``scripts/verify_llamacpp.py`` on your build. See the how-to guide
        "Verify a llama.cpp build".
    """

    name = "llamacpp"
    _CONNECT_RETRIES = 3

    def __init__(
        self,
        *,
        binary: str | None = None,
        model_path: str | None = None,
        base_url: str | None = None,
        slots: int = 1,
        ctx_total: int = 4096,
        threads: int | None = None,
        host: str = "127.0.0.1",
        port: int = 0,
        extra_args: list[str] | None = None,
        startup_timeout_s: float = 120.0,
        restart: bool = True,
        max_restarts: int = 3,
        restart_backoff_s: float = 0.5,
        restart_wait_s: float = 30.0,
        cache_prompt: bool = True,
        request_overrides: dict[str, Any] | None = None,
        hash_model: bool = False,
    ) -> None:
        if base_url is None and not (binary and model_path):
            raise ValueError(
                "set base_url (attach to a running server) or both binary and model_path"
            )
        if base_url is not None and (binary or model_path):
            raise ValueError("base_url cannot be combined with binary/model_path")
        if slots < 1 or ctx_total < slots:
            raise ValueError("require slots >= 1 and ctx_total >= slots")
        if startup_timeout_s <= 0 or restart_wait_s <= 0 or max_restarts < 0:
            raise ValueError("invalid timeout or restart settings")
        if any(a in ("--kv-unified", "-kvu") for a in (extra_args or [])):
            raise ValueError(
                "a unified KV cache (--kv-unified / -kvu) removes the fixed per-slot context this "
                "adapter's feasibility check assumes; it is not supported in V1"
            )
        self._binary, self._model = binary, model_path
        self._external_url = base_url
        self._slots, self._ctx_total, self._threads = slots, ctx_total, threads
        self._host, self._port = host, port
        self._extra_args = list(extra_args or [])
        self._startup_timeout = startup_timeout_s
        self._restart, self._max_restarts = restart, max_restarts
        self._backoff, self._restart_wait = restart_backoff_s, restart_wait_s
        self._cache_prompt = cache_prompt
        self._overrides = dict(request_overrides or {})
        self._hash_model = hash_model

        self._base_url: str | None = base_url
        self._proc: asyncio.subprocess.Process | None = None
        self._client: httpx.AsyncClient | None = None
        self._ready = asyncio.Event()
        self._started = False
        self._stopping = False
        self._failed = False
        self._supervisor: asyncio.Task[None] | None = None
        self._drains: list[asyncio.Task[None]] = []
        self._logs: collections.deque[str] = collections.deque(maxlen=40)
        self._cmd: list[str] = []
        self._props: dict[str, Any] = {}
        self._model_sha256: str | None = None
        self._usage: collections.OrderedDict[str, dict[str, Any]] = collections.OrderedDict()
        self.restarts = 0  # total restarts performed (observable by tests and operators)
        self._consecutive_failures = 0
        self._capacity = BackendCapacity(slots=slots, ctx_per_slot=ctx_total // slots)

    # ---- lifecycle -------------------------------------------------------------------------

    def _build_cmd(self, port: int) -> list[str]:
        assert self._binary and self._model
        cmd = [
            self._binary, "-m", self._model, "--host", self._host, "--port", str(port),
            "-np", str(self._slots), "-c", str(self._ctx_total),
        ]  # fmt: skip
        if self._threads:
            cmd += ["-t", str(self._threads)]
        return cmd + self._extra_args

    async def _drain(self, stream: asyncio.StreamReader | None) -> None:
        if stream is None:
            return
        async for raw in stream:
            self._logs.append(raw.decode(errors="replace").rstrip())

    async def _spawn(self) -> None:
        port = self._port or _free_port()
        self._cmd = self._build_cmd(port)
        self._base_url = f"http://{self._host}:{port}"
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *self._cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                stdin=asyncio.subprocess.DEVNULL,
            )
        except OSError as exc:
            raise BackendError(f"cannot start {self._binary}: {exc}") from exc
        self._drains = [asyncio.create_task(self._drain(self._proc.stdout))]
        if self._client is not None:
            await self._client.aclose()
        self._client = self._new_client()

    def _new_client(self) -> httpx.AsyncClient:
        assert self._base_url
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=httpx.Timeout(connect=2.0, read=None, write=10.0, pool=None),
            limits=httpx.Limits(max_connections=max(8, self._slots * 4)),
        )

    async def _wait_ready(self) -> None:
        assert self._client is not None
        deadline = time.monotonic() + self._startup_timeout
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.returncode is not None:
                if self._drains:
                    await asyncio.wait(self._drains, timeout=1.0)  # let the last output arrive
                raise BackendError(
                    f"backend exited with code {self._proc.returncode} during startup; "
                    f"last output: {list(self._logs)[-5:]}"
                )
            try:
                r = await self._client.get("/health", timeout=2.0)
                if r.status_code == 200:
                    await self._read_props()
                    self._ready.set()
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.1)
        raise BackendError(f"backend not ready after {self._startup_timeout}s")

    async def _read_props(self) -> None:
        assert self._client is not None
        try:
            r = await self._client.get("/props", timeout=5.0)
            self._props = r.json() if r.status_code == 200 else {}
        except (httpx.HTTPError, ValueError):
            self._props = {}
        total = self._props.get("total_slots")
        if isinstance(total, int) and total >= 1:
            if total != self._slots:
                logger.warning(
                    "backend reports %s slots, config says %s; using %s", total, self._slots, total
                )
            self._capacity = BackendCapacity(slots=total, ctx_per_slot=self._ctx_total // total)
        reported = (self._props.get("default_generation_settings") or {}).get("n_ctx")
        if isinstance(reported, int) and reported not in (
            self._capacity.ctx_per_slot,
            self._ctx_total,
        ):
            logger.warning(
                "backend n_ctx=%s matches neither ctx_total//slots=%s nor ctx_total=%s; "
                "check the slot context split assumption",
                reported, self._capacity.ctx_per_slot, self._ctx_total,
            )  # fmt: skip

    async def start(self) -> None:
        """Spawn (or attach to) the server and wait until it is ready.

        Reads ``/props`` for the real slot count and starts the restart supervisor when the
        process is spawned. Does nothing if already started.

        Raises:
            BackendError: If the binary cannot run, the process exits during startup, or the
                server is not ready within ``startup_timeout_s``.
        """
        if self._started:
            return
        self._stopping = False
        if self._external_url is None:
            await self._spawn()
        else:
            self._client = self._new_client()
        try:
            await self._wait_ready()
        except BaseException:
            await self._terminate()
            raise
        if self._hash_model and self._model:
            self._model_sha256 = await asyncio.get_running_loop().run_in_executor(
                None, _sha256_file, self._model
            )
        self._started = True
        if self._external_url is None and self._restart:
            self._supervisor = asyncio.create_task(self._supervise())

    async def _supervise(self) -> None:
        while not self._stopping:
            proc = self._proc
            if proc is None:
                return
            await proc.wait()
            if self._stopping:
                return
            self._ready.clear()
            logger.error(
                "llama-server exited with code %s; last output: %s",
                proc.returncode,
                list(self._logs)[-5:],
            )
            while not self._stopping:
                if self._consecutive_failures >= self._max_restarts:
                    self._failed = True
                    logger.error("giving up after %s failed restarts", self._consecutive_failures)
                    return
                await asyncio.sleep(self._backoff * (2**self._consecutive_failures))
                try:
                    await self._spawn()
                    await self._wait_ready()
                except BackendError as exc:
                    self._consecutive_failures += 1
                    logger.error("restart failed: %s", exc)
                    continue
                self.restarts += 1
                self._consecutive_failures = 0
                break

    async def _terminate(self) -> None:
        proc = self._proc
        if proc is not None and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 10)
            except TimeoutError:
                proc.kill()
                await proc.wait()
        for t in self._drains:
            t.cancel()
        self._drains = []
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def stop(self) -> None:
        """Stop supervising, terminate the spawned process (kill after 10 s) and close HTTP."""
        self._stopping = True
        self._ready.clear()
        if self._supervisor is not None:
            self._supervisor.cancel()
            await asyncio.gather(self._supervisor, return_exceptions=True)
            self._supervisor = None
        await self._terminate()
        self._started = False

    # ---- protocol -------------------------------------------------------------------------------

    async def health(self) -> HealthStatus:
        """Probe ``/health``.

        Returns:
            ``HEALTHY`` on 200, ``STARTING`` on 503 or before start, otherwise ``UNHEALTHY``
            (process dead, unreachable, or restart limit reached).
        """
        if self._failed:
            return HealthStatus.UNHEALTHY
        if not self._started:
            return HealthStatus.STARTING
        if self._proc is not None and self._proc.returncode is not None:
            return HealthStatus.UNHEALTHY
        if self._client is None:
            return HealthStatus.UNHEALTHY
        try:
            r = await self._client.get("/health", timeout=2.0)
        except httpx.HTTPError:
            return HealthStatus.UNHEALTHY
        if r.status_code == 200:
            return HealthStatus.HEALTHY
        return HealthStatus.STARTING if r.status_code == 503 else HealthStatus.UNHEALTHY

    def capacity(self) -> BackendCapacity:
        """Return slots and ``ctx_total // slots`` (the even split is an unverified assumption)."""
        return self._capacity

    def describe(self) -> dict[str, str]:
        """Return manifest facts: mode, binary, model, build info, command line, flags, hash."""
        info = {
            "kind": "llamacpp",
            "mode": "external" if self._external_url else "spawned",
            "binary": self._binary or "",
            "model_path": self._model or "",
            "build_info": str(self._props.get("build_info", "unknown")),
            "command": " ".join(self._cmd),
            "slots": str(self._capacity.slots),
            "ctx_total": str(self._ctx_total),
            "ctx_per_slot_assumption": "ctx_total // slots (unverified; run verify_llamacpp.py)",
            "threads": str(self._threads or ""),
            "cache_prompt": str(self._cache_prompt),
            "request_overrides": json.dumps(self._overrides, sort_keys=True),
            "model_sha256": self._model_sha256 or "not computed (set hash_model = true)",
            "restarts": str(self.restarts),
        }
        if self._model and os.path.exists(self._model):
            info["model_size_bytes"] = str(os.path.getsize(self._model))
        return info

    def take_usage(self, request_id: str) -> dict[str, Any] | None:
        """Server-reported usage for a finished request (exact token counts), if provided."""
        return self._usage.pop(request_id, None)

    async def _await_ready(self) -> None:
        if self._failed:
            raise BackendError("backend failed permanently (restart limit reached)")
        try:
            await asyncio.wait_for(self._ready.wait(), self._restart_wait)
        except TimeoutError as exc:
            raise BackendError("backend unavailable (not ready)") from exc

    async def generate(self, req: BackendRequest) -> AsyncIterator[TokenEvent]:
        """Stream one chat completion from the server.

        Closing the iteration closes the HTTP stream, which is how a request is aborted. A
        transport failure before response headers is retried up to three times (nothing was
        generated, so a retry cannot duplicate work).

        Args:
            req: The request. Empty ``messages`` produce a synthetic prompt of about
                ``prompt_tokens`` tokens.

        Yields:
            Token events. The final event has ``is_last=True``.

        Raises:
            BackendError: If the server is unavailable, answers with a non-200 status, or the
                stream breaks.
        """
        # A request can arrive just after a crash but before the supervisor notices it. A transport
        # failure before response headers is retried (nothing was generated, so it is safe).
        for attempt in range(self._CONNECT_RETRIES + 1):
            await self._await_ready()
            started = False
            try:
                async for event in self._stream_once(req):
                    started = True
                    yield event
                return
            except BackendError as exc:
                if started or not exc.retryable or attempt == self._CONNECT_RETRIES:
                    raise
                await asyncio.sleep(0.1)

    async def _stream_once(self, req: BackendRequest) -> AsyncIterator[TokenEvent]:
        assert self._client is not None
        body: dict[str, Any] = {
            "messages": [{"role": m.role, "content": m.content} for m in req.messages]
            or [{"role": "user", "content": " ".join(["token"] * max(1, req.prompt_tokens))}],
            "max_tokens": req.max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
            "cache_prompt": self._cache_prompt,
            **self._overrides,
        }
        pending: TokenEvent | None = None
        index = 0
        got_headers = False
        try:
            async with self._client.stream("POST", "/v1/chat/completions", json=body) as resp:
                got_headers = True
                if resp.status_code != 200:
                    raise BackendError(f"backend returned HTTP {resp.status_code}")
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        break
                    obj = json.loads(payload)
                    if obj.get("usage"):
                        self._usage[req.request_id] = obj["usage"]
                        while len(self._usage) > 1024:
                            self._usage.popitem(last=False)
                    choices = obj.get("choices") or []
                    delta = (choices[0].get("delta") or {}) if choices else {}
                    if delta.get("content") is not None:
                        if pending is not None:
                            yield pending
                        pending = TokenEvent(req.request_id, index, delta["content"], False)
                        index += 1
        except (httpx.TransportError, json.JSONDecodeError) as exc:
            # Before response headers nothing was generated for us (refused connection, or a
            # stale pooled connection to a server that just died), so a retry is safe.
            raise BackendError(
                f"stream failed: {type(exc).__name__}: {exc}", retryable=not got_headers
            ) from exc
        if pending is not None:
            yield replace(pending, is_last=True)

    async def cancel(self, request_id: str) -> None:
        """Do nothing: closing the stream is the abort path for this adapter."""
        return None  # closing the stream is the abort path

    async def resource_usage(self) -> ResourceReport:
        """Return an empty report (process metrics are not collected yet)."""
        return ResourceReport()


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()
